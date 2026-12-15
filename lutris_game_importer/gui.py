"""The window: choose a folder, check what was found, install."""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Callable
from pathlib import Path

# Use the desktop's own folder dialog, e.g. that of KDE
os.environ.setdefault("GTK_USE_PORTAL", "1")

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango  # noqa: E402

from . import APP_ID, APP_NAME, i18n  # noqa: E402
from .i18n import t  # noqa: E402
from .scanner import Executable, GameCandidate, find_games  # noqa: E402

logger = logging.getLogger(__name__)

CONFIG_DIR = Path(GLib.get_user_config_dir(), APP_ID)
LAST_FOLDER = "last-folder"
LANGUAGE = "language"


def read_setting(name: str) -> str:
    try:
        return (CONFIG_DIR / name).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def write_setting(name: str, value: str) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    (CONFIG_DIR / name).write_text(value, encoding="utf-8")


def run_async(work: Callable, on_done: Callable) -> None:
    """Run work() in a thread, then on_done(result, error) in the GUI's thread."""

    def target() -> None:
        result, error = None, None
        try:
            result = work()
        except Exception as ex:  # pylint: disable=broad-except
            logger.exception("Background task failed")
            error = ex
        GLib.idle_add(lambda: on_done(result, error) and False)

    threading.Thread(target=target, daemon=True).start()


class GameRow(Gtk.ListBoxRow):
    """A found game, with a choice of executables if there are several."""

    def __init__(self, game: GameCandidate, is_installed: bool, on_toggled: Callable[[], None]) -> None:
        super().__init__(activatable=False, selectable=False)
        self.game = game

        box = Gtk.Box(spacing=12, margin=10)
        self.check = Gtk.CheckButton(active=not is_installed, valign=Gtk.Align.CENTER)
        self.check.connect("toggled", lambda _check: on_toggled())
        box.pack_start(self.check, False, False, 0)

        details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        title = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        title.set_markup(f"<b>{GLib.markup_escape_text(game.name)}</b>")
        details.pack_start(title, False, False, 0)

        labels = [self._describe(executable) for executable in game.executables]
        self.combo: Gtk.ComboBoxText | None = None
        if len(labels) > 1 and not is_installed:
            self.combo = Gtk.ComboBoxText(halign=Gtk.Align.START, tooltip_text=t("executable_tooltip"))
            for label in labels:
                self.combo.append_text(label)
            self.combo.get_cells()[0].set_properties(ellipsize=Pango.EllipsizeMode.MIDDLE, width_chars=48)
            self.combo.set_active(0)
            details.pack_start(self.combo, False, False, 0)
        else:
            exe_label = Gtk.Label(label=labels[0], xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE)
            exe_label.get_style_context().add_class("dim-label")
            details.pack_start(exe_label, False, False, 0)
        details.set_tooltip_text(str(game.directory))
        box.pack_start(details, True, True, 0)

        status = t("already_in_lutris") if is_installed else ""
        self.status = Gtk.Label(label=status, wrap=True, max_width_chars=28)
        box.pack_end(self.status, False, False, 0)
        self.add(box)

    def _describe(self, executable: Executable) -> str:
        return str(executable.path.relative_to(self.game.directory))

    @property
    def executable(self) -> Executable:
        return self.game.executables[self.combo.get_active() if self.combo else 0]


class MainWindow(Gtk.ApplicationWindow):
    def __init__(self, application: Gtk.Application, backend) -> None:
        super().__init__(application=application, title=APP_NAME, default_width=680, default_height=520)
        self.set_icon_name(APP_ID)
        self.backend = backend
        self.proton_version = None
        self.folder: Path | None = None
        self.busy = False
        self.build()

    def build(self) -> None:
        """Create the contents of the window, replacing those in another language."""
        if self.get_child():
            self.get_child().destroy()
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=16)
        self.add(content)

        folder_box = Gtk.Box(spacing=8)
        folder_box.pack_start(Gtk.Label(label=t("source_folder")), False, False, 0)
        self.folder_entry = Gtk.Entry(editable=False, can_focus=False, placeholder_text=t("source_folder_hint"))
        folder_box.pack_start(self.folder_entry, True, True, 0)
        self.browse_button = Gtk.Button(label=t("choose_folder"))
        self.browse_button.connect("clicked", self.on_browse_clicked)
        folder_box.pack_start(self.browse_button, False, False, 0)
        content.pack_start(folder_box, False, False, 0)

        self.list_box = Gtk.ListBox()
        self.placeholder = Gtk.Label(margin=24, wrap=True, justify=Gtk.Justification.CENTER)
        self.placeholder.set_text(t("choose_folder_first"))
        self.placeholder.show()
        self.list_box.set_placeholder(self.placeholder)
        scroller = Gtk.ScrolledWindow(shadow_type=Gtk.ShadowType.IN, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroller.add(self.list_box)
        content.pack_start(scroller, True, True, 0)

        self.install_button = Gtk.Button(label=t("install"), sensitive=False)
        self.install_button.set_size_request(-1, 44)
        self.install_button.get_style_context().add_class("suggested-action")
        self.install_button.connect("clicked", self.on_install_clicked)
        content.pack_start(self.install_button, False, False, 0)

        bottom_box = Gtk.Box(spacing=12)
        self.status = Gtk.Label(xalign=0, wrap=True)
        bottom_box.pack_start(self.status, True, True, 0)
        self.language_combo = Gtk.ComboBoxText(valign=Gtk.Align.CENTER)
        for code, name in i18n.available_languages().items():
            self.language_combo.append(code, name)
        self.language_combo.set_active_id(i18n.current_language())
        self.language_combo.connect("changed", self.on_language_changed)
        bottom_box.pack_end(self.language_combo, False, False, 0)
        content.pack_start(bottom_box, False, False, 0)

        self.show_all()
        self.refresh_proton()
        self.open_last_folder()

    def on_language_changed(self, combo: Gtk.ComboBoxText) -> None:
        i18n.set_language(combo.get_active_id())
        write_setting(LANGUAGE, i18n.current_language())
        # Not right away, as this destroys the combo box that is still handling the click
        GLib.idle_add(lambda: self.build() and False)

    @property
    def rows(self) -> list[GameRow]:
        return self.list_box.get_children()

    def refresh_proton(self) -> None:
        self.proton_version = self.backend.find_latest_cachyos_proton()
        if self.proton_version:
            self.status.set_text(t("runner", name=self.proton_version.name, build=self.proton_version.build))
        else:
            self.status.set_text(t("proton_missing", command="sudo pacman -S proton-cachyos-slr"))

    def update_sensitivity(self) -> None:
        has_selection = any(row.check.get_active() for row in self.rows)
        self.install_button.set_sensitive(bool(not self.busy and has_selection and self.proton_version))
        self.browse_button.set_sensitive(not self.busy)
        self.list_box.set_sensitive(not self.busy)
        self.language_combo.set_sensitive(not self.busy)

    def set_busy(self, busy: bool) -> None:
        self.busy = busy
        self.update_sensitivity()

    # --- Choosing a folder ---

    def open_last_folder(self) -> None:
        folder = read_setting(LAST_FOLDER)
        if folder and Path(folder).is_dir():
            self.scan(Path(folder))

    def on_browse_clicked(self, _button: Gtk.Button) -> None:
        dialog = Gtk.FileChooserNative.new(
            t("choose_folder_title"), self, Gtk.FileChooserAction.SELECT_FOLDER, t("choose"), t("cancel")
        )
        start = self.folder or Path.home() / "Games"
        dialog.set_current_folder(str(start if start.is_dir() else Path.home()))
        if dialog.run() == Gtk.ResponseType.ACCEPT and dialog.get_filename():
            folder = Path(dialog.get_filename())
            write_setting(LAST_FOLDER, str(folder))
            self.scan(folder)
        dialog.destroy()

    def scan(self, folder: Path) -> None:
        self.folder = folder
        self.folder_entry.set_text(str(folder))
        for row in self.rows:
            row.destroy()
        self.placeholder.set_text(t("scanning"))
        self.set_busy(True)

        def work() -> list[tuple[GameCandidate, bool]]:
            return [(game, bool(self.backend.find_existing_game(game))) for game in find_games(folder)]

        run_async(work, self.on_scan_done)

    def on_scan_done(self, found: list[tuple[GameCandidate, bool]] | None, error: Exception | None) -> None:
        self.placeholder.set_text(t("scan_failed", error=error) if error else t("no_games_found"))
        for game, is_installed in found or []:
            self.list_box.add(GameRow(game, is_installed, self.update_sensitivity))
        self.list_box.show_all()
        self.set_busy(False)

    # --- Installing ---

    def on_install_clicked(self, _button: Gtk.Button) -> None:
        self.refresh_proton()
        rows = [row for row in self.rows if row.check.get_active()]
        if not self.proton_version or not rows:
            self.update_sensitivity()
            return
        self.set_busy(True)
        self.status.set_text(t("installing"))
        self.install_next(rows, [], 0)

    def install_next(self, rows: list[GameRow], installed: list, failures: int) -> None:
        if not rows:
            self.on_install_done(installed, failures)
            return
        row, *remaining = rows
        row.status.set_text(t("game_installing"))
        # Widgets may only be used in this thread, so get the choice first
        executable = row.executable

        def on_done(game, error: Exception | None) -> None:
            if error:
                row.status.set_text(t("game_failed", error=error))
            else:
                row.status.set_text(t("game_installed"))
                row.check.set_active(False)
                installed.append(game)
            self.install_next(remaining, installed, failures + bool(error))

        run_async(lambda: self.backend.install_game(row.game, executable, self.proton_version), on_done)

    def on_install_done(self, installed: list, failures: int) -> None:
        parts = [t("installed_count", count=len(installed))] if installed else []
        if failures:
            parts.append(t("failed_count", count=failures))
        if installed and self.backend.is_lutris_running():
            parts.append(t("restart_lutris"))
        self.status.set_text(" ".join(parts))
        self.set_busy(False)
        if installed:
            # Just decoration, so there's no need to wait for it or to report a failure
            run_async(lambda: self.backend.download_artwork(installed), lambda _result, _error: None)


class App(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(application_id="io.github.lutris_game_importer")
        self.window: MainWindow | None = None

    def do_activate(self) -> None:
        if not self.window:
            try:
                from . import backend  # pylint: disable=import-outside-toplevel

                backend.initialize()
            except Exception as ex:  # pylint: disable=broad-except
                logger.exception("Lutris is not usable")
                details = t("lutris_unusable_details", command="sudo pacman -S lutris")
                self.show_error(t("lutris_unusable"), f"{details}\n\n{ex}")
                return
            self.window = MainWindow(self, backend)
        self.window.present()

    def show_error(self, title: str, text: str) -> None:
        dialog = Gtk.MessageDialog(message_type=Gtk.MessageType.ERROR, buttons=Gtk.ButtonsType.CLOSE, text=title)
        dialog.format_secondary_text(text)
        dialog.run()
        dialog.destroy()


def main() -> int:
    logging.basicConfig(level=logging.INFO)
    i18n.set_language(read_setting(LANGUAGE))
    GLib.set_prgname(APP_ID)  # lets the desktop match the window with its launcher
    return App().run(None)
