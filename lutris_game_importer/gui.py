"""The window: choose a folder, check what was found, install."""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

# Use the desktop's own folder dialog, e.g. that of KDE
os.environ.setdefault("GTK_USE_PORTAL", "1")

import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango  # noqa: E402

from . import APP_ID, APP_NAME, i18n, icons, presentation, system  # noqa: E402
from .i18n import t  # noqa: E402
from .scanner import Executable, GameCandidate, find_games  # noqa: E402
from .settings import Settings  # noqa: E402
from .settings_page import SettingsPage  # noqa: E402
from .widgets import Dropdown, choose_folder, usable_folder  # noqa: E402

logger = logging.getLogger(__name__)

# Based on the theme's colors, so that it suits light and dark ones
CSS = b"""
.game-row {
    padding: 0;
    border-bottom: 1px solid alpha(@theme_fg_color, 0.12);
}
.select-all check {
    margin-left: 0;  /* aligns it with those in the rows, which have no label */
}
.status-badge {
    border-radius: 999px;
    padding: 2px 10px;
    font-size: smaller;
    font-weight: bold;
}
.status-badge.neutral {
    background-color: alpha(@theme_fg_color, 0.1);
}
/* White on these is easy to read in light and dark themes alike */
.status-badge.success {
    background-color: #26a269;
    color: #ffffff;
}
.status-badge.error {
    background-color: #c01c28;
    color: #ffffff;
}
/* The result's own color in every theme; some draw all kinds of messages alike, others color
   the buttons too, which then don't look like buttons. So the bar is of the kind OTHER. */
.result-bar > revealer > box {
    color: @theme_fg_color;
    border-radius: 6px;
}
.result-bar.result-success > revealer > box {
    background-color: mix(@theme_base_color, #2ec27e, 0.18);
    box-shadow: inset 4px 0 #2ec27e;
}
.result-bar.result-warning > revealer > box {
    background-color: mix(@theme_base_color, #e5a50a, 0.2);
    box-shadow: inset 4px 0 #e5a50a;
}
.result-bar.result-error > revealer > box {
    background-color: mix(@theme_base_color, #e01b24, 0.18);
    box-shadow: inset 4px 0 #e01b24;
}
.result-bar.result-success .result-icon {
    color: #26a269;
}
.result-bar.result-warning .result-icon {
    color: #c88800;
}
.result-bar.result-error .result-icon {
    color: #e01b24;
}
.install-button {
    padding-left: 16px;
    padding-right: 16px;
}
.rename-button {
    padding: 0 4px;  /* as high as the name next to it, so that the row keeps its height */
    min-height: 0;
    min-width: 0;
}
"""

# The pages of the window
GAMES_PAGE = "games"
SETTINGS_PAGE = "settings"

# The buttons of the message shown after adding games
RESPONSE_OPEN_LUTRIS = 1
RESPONSE_RETRY = 2

# The kinds of badges that show what became of a game
NEUTRAL = "neutral"
SUCCESS = "success"
ERROR = "error"
STATUS_KINDS = (NEUTRAL, SUCCESS, ERROR)

# The style and icon of the message shown after adding games
RESULT_STYLES = {
    presentation.INFO: ("result-success", "object-select-symbolic"),
    presentation.WARNING: ("result-warning", "dialog-warning-symbolic"),
    presentation.ERROR: ("result-error", "dialog-error-symbolic"),
}


def run_async(work: Callable, on_done: Callable, finish: bool = False) -> None:
    """Run work() in a thread, then on_done(result, error) in the GUI's thread. With 'finish',
    the app waits for the work when it quits, e.g. so that what it writes isn't cut short;
    otherwise the work is dropped."""

    def target() -> None:
        result, error = None, None
        try:
            result = work()
        except Exception as ex:  # pylint: disable=broad-except
            logger.exception("Background task failed")
            error = ex
        GLib.idle_add(lambda: on_done(result, error) and False)

    threading.Thread(target=target, daemon=not finish).start()


@dataclass
class RowState:
    """What a row shows, to show it again after the window is rebuilt in another language."""

    game: GameCandidate
    installed_executable: Path | None
    selected: bool
    executable_choice: str | None  # of the dropdown, if there is one
    added: bool  # by this app since the folder was scanned
    missing: str  # see GameRow.mark_installed
    details: str
    error: str  # why the game couldn't be added, if it couldn't


class GameRow(Gtk.ListBoxRow):
    """A found game, with a choice of executables if there are several."""

    # As wide as the choice of executables, so that those of all rows line up
    EXECUTABLE_WIDTH_CHARS = 36
    ICON_SIZE = 32
    FALLBACK_ICON = "application-x-executable"

    def __init__(
        self,
        game: GameCandidate,
        installed_executable: Path | None,
        on_toggled: Callable[[], None],
        executable_size_group: Gtk.SizeGroup | None = None,
    ) -> None:
        """'installed_executable' is what the game runs in Lutris, if it's there already. The
        executables of the rows in 'executable_size_group' get the same height, whether they
        can be chosen or not, so that all rows are as high."""
        super().__init__(activatable=False, selectable=False)
        self.get_style_context().add_class("game-row")
        self.game = game
        self.installed_executable = installed_executable
        self.is_installed = is_installed = installed_executable is not None
        self.added = False
        self.missing = ""
        self.details = ""
        self.error = ""

        box = Gtk.Box(spacing=12, margin=10)
        self.check = Gtk.CheckButton(active=not is_installed, valign=Gtk.Align.CENTER)
        self.check.connect("toggled", lambda _check: on_toggled())
        box.pack_start(self.check, False, False, 0)
        self.icon = Gtk.Image(icon_name=self.FALLBACK_ICON, pixel_size=self.ICON_SIZE, valign=Gtk.Align.CENTER)
        box.pack_start(self.icon, False, False, 0)

        details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        details.pack_start(self._build_title(), False, False, 0)

        # Not necessarily the first of the executables found, as another one may have been chosen
        paths = [installed_executable] if installed_executable else [exe.path for exe in game.executables]
        labels = [str(path.relative_to(game.directory)) for path in paths]
        self.dropdown: Dropdown | None = None
        if len(labels) > 1:
            self.dropdown = Dropdown(
                {str(index): label for index, label in enumerate(labels)},
                "0",
                on_selected=lambda _choice: self.load_icon(),
                width_chars=self.EXECUTABLE_WIDTH_CHARS,
            )
            self.dropdown.set_halign(Gtk.Align.START)
            self.dropdown.set_tooltip_text(t("executable_tooltip"))
            executable = self.dropdown
        else:
            executable = Gtk.Label(label=labels[0], xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE)
            executable.get_style_context().add_class("dim-label")
        if executable_size_group:
            executable_size_group.add_widget(executable)
        details.pack_start(executable, False, False, 0)
        details.set_tooltip_text(str(game.directory))
        box.pack_start(details, True, True, 0)

        # One line, so that the row keeps its height: an error is cut short, and shown whole by hovering
        self.status = Gtk.Label(
            no_show_all=True, ellipsize=Pango.EllipsizeMode.END, max_width_chars=28, valign=Gtk.Align.CENTER
        )
        self.status.get_style_context().add_class("status-badge")
        box.pack_end(self.status, False, False, 0)
        if is_installed:
            self.set_status(NEUTRAL, t("already_in_lutris"))
        self.add(box)

    def load_icon(self) -> None:
        """Show the icon of the game, or of the executable chosen, once it has been read."""
        game, path = self.game, self.executable_path

        def on_done(data: bytes | None, _error: Exception | None) -> None:
            if self.get_parent() and path == self.executable_path:  # not scanned or chosen again meanwhile
                self.show_icon(data)

        run_async(lambda: icons.game_icon(game, path), on_done)

    def show_icon(self, data: bytes | None) -> None:
        scale = self.get_scale_factor()
        pixbuf = self._read_icon(data, scale) if data else None
        if pixbuf and scale > 1:
            try:
                # Sharp on a HiDPI screen, if PyGObject can pass cairo's surfaces
                self.icon.set_from_surface(Gdk.cairo_surface_create_from_pixbuf(pixbuf, scale, None))
                return
            except TypeError:
                pixbuf = self._read_icon(data, 1)
        if pixbuf:
            self.icon.set_from_pixbuf(pixbuf)
        else:
            self.icon.set_from_icon_name(self.FALLBACK_ICON, Gtk.IconSize.DIALOG)
            self.icon.set_pixel_size(self.ICON_SIZE)

    def _read_icon(self, data: bytes, scale: int) -> GdkPixbuf.Pixbuf | None:
        try:
            loader = GdkPixbuf.PixbufLoader()
            loader.set_size(self.ICON_SIZE * scale, self.ICON_SIZE * scale)
            loader.write(data)
            loader.close()
            return loader.get_pixbuf()
        except GLib.Error:
            return None

    def set_status(self, kind: str | None, text: str = "", details: str | None = None) -> None:
        """Show a badge of a kind in STATUS_KINDS, or none."""
        style = self.status.get_style_context()
        for other_kind in STATUS_KINDS:
            style.remove_class(other_kind)
        if kind:
            style.add_class(kind)
        self.status.set_text(text)
        self.status.set_tooltip_text(details or text or None)
        self.status.set_visible(bool(kind))

    def _build_title(self) -> Gtk.Widget:
        """The game's name, which can be changed until the game is in Lutris."""
        self.title = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        self.name_entry = Gtk.Entry(width_chars=32)
        self.name_entry.connect("activate", lambda _entry: self.finish_renaming(True))
        self.name_entry.connect("focus-out-event", lambda _entry, _event: self.finish_renaming(True) and False)
        self.name_entry.connect("key-press-event", self._on_name_key_pressed)
        self.title_stack = Gtk.Stack(hhomogeneous=False, vhomogeneous=False)
        self.title_stack.add_named(self.title, "label")
        self.title_stack.add_named(self.name_entry, "entry")
        self._show_name()

        self.rename_button = Gtk.Button.new_from_icon_name("document-edit-symbolic", Gtk.IconSize.MENU)
        self.rename_button.set_relief(Gtk.ReliefStyle.NONE)
        self.rename_button.get_style_context().add_class("rename-button")
        self.rename_button.set_valign(Gtk.Align.CENTER)
        self.rename_button.set_tooltip_text(t("rename"))
        self.rename_button.set_no_show_all(self.is_installed)  # its name in Lutris stays as it is
        self.rename_button.connect("clicked", lambda _button: self.start_renaming())

        box = Gtk.Box(spacing=2)
        box.pack_start(self.title_stack, False, True, 0)
        box.pack_start(self.rename_button, False, False, 0)
        return box

    def _show_name(self) -> None:
        self.title.set_markup(f"<b>{GLib.markup_escape_text(self.game.name)}</b>")

    def start_renaming(self) -> None:
        self.name_entry.set_text(self.game.name)
        self.title_stack.set_visible_child_name("entry")
        self.rename_button.hide()
        self.name_entry.grab_focus()

    def finish_renaming(self, keep: bool) -> None:
        if self.title_stack.get_visible_child_name() != "entry":
            return  # already done, e.g. by Enter before the entry lost the focus
        if keep:
            self.game = replace(self.game, name=presentation.game_name(self.name_entry.get_text(), self.game.name))
            self._show_name()
        self.title_stack.set_visible_child_name("label")
        if not self.is_installed:
            self.rename_button.show()

    def _on_name_key_pressed(self, _entry: Gtk.Entry, event: Gdk.EventKey) -> bool:
        if event.keyval == Gdk.KEY_Escape:
            self.finish_renaming(False)
            return True  # or the window would handle it as well
        return False

    def mark_installed(self, missing: str = "", details: str = "") -> None:
        """'missing' is "icon" or "shortcuts" if the game was added without them, and 'details' says why."""
        self.is_installed = True
        self.added = True
        self.missing, self.details, self.error = missing, details, ""
        self.rename_button.hide()
        if missing == "shortcuts":
            self.set_status(SUCCESS, t("game_installed_no_shortcuts"), details=details)
        elif missing:
            self.set_status(SUCCESS, t("game_installed_no_icon"), details=details)
        else:
            self.set_status(SUCCESS, t("game_installed"))
        self.check.set_active(False)
        if self.dropdown:
            self.dropdown.set_sensitive(False)  # adding the game again doesn't change its executable

    def mark_failed(self, error: str) -> None:
        self.error = error
        self.set_status(ERROR, t("game_failed", error=error), details=error)

    def state(self) -> RowState:
        return RowState(
            self.game,
            self.installed_executable,
            self.check.get_active(),
            self.dropdown.active_id if self.dropdown else None,
            self.added,
            self.missing,
            self.details,
            self.error,
        )

    def restore(self, state: RowState) -> None:
        """Show what the row with this state showed. The game and the executable it runs in
        Lutris are given to __init__."""
        if self.dropdown and state.executable_choice is not None:
            self.dropdown.select(state.executable_choice)
        if state.added:
            self.mark_installed(state.missing, state.details)
        elif state.error:
            self.mark_failed(state.error)
        self.check.set_active(state.selected)

    @property
    def executable(self) -> Executable:
        return self.game.executables[int(self.dropdown.active_id) if self.dropdown else 0]

    @property
    def executable_path(self) -> Path:
        """What the game runs, or would run once added."""
        return self.installed_executable or self.executable.path


class MainWindow(Gtk.ApplicationWindow):
    def __init__(self, application: Gtk.Application, backend, settings: Settings) -> None:
        super().__init__(application=application, title=APP_NAME, default_width=680, default_height=640)
        self.set_icon_name(APP_ID)
        self.backend = backend
        self.settings = settings
        self.proton_version = None
        self.folder: Path | None = None
        self.busy = False
        self.installing = False
        self.stop_requested = False
        self.close_requested = False
        self.failed_rows: list[GameRow] = []
        self.incomplete_rows: list[GameRow] = []  # added without their icon or shortcuts

        self.header = Gtk.HeaderBar(show_close_button=True)
        self.back_button = Gtk.Button.new_from_icon_name("go-previous-symbolic", Gtk.IconSize.BUTTON)
        self.back_button.connect("clicked", lambda _button: self.show_page(GAMES_PAGE))
        gear = Gtk.Image(icon_name="emblem-system-symbolic", pixel_size=20, margin_end=4)
        self.settings_button = Gtk.Button(image=gear, always_show_image=True)
        self.settings_button.connect("clicked", lambda _button: self.show_page(SETTINGS_PAGE))
        # Shows one button at a time, but is as high as the highest, so that the header
        # keeps its height when switching pages
        self.header_buttons = Gtk.Stack(hhomogeneous=False, vhomogeneous=True)
        self.header_buttons.add_named(self.settings_button, GAMES_PAGE)
        self.header_buttons.add_named(self.back_button, SETTINGS_PAGE)
        self.header.pack_start(self.header_buttons)
        self.set_titlebar(self.header)
        self.connect("key-press-event", self.on_key_pressed)
        self.connect("delete-event", self.on_delete_event)
        # A folder, or a file in it, can be dropped on the window
        self.drag_dest_set(Gtk.DestDefaults.ALL, [], Gdk.DragAction.COPY)
        self.drag_dest_add_uri_targets()
        self.connect("drag-data-received", self.on_drag_data_received)

        self.build(GAMES_PAGE)

    def build(self, page: str) -> None:
        """Create the contents of the window, replacing those in another language. The games
        found stay as they are, e.g. with the names they were given."""
        states = []
        if self.get_child():
            states = [(row.state(), row in self.failed_rows) for row in self.rows]
            self.get_child().destroy()
        self.stack = Gtk.Stack()
        self.stack.add_named(self.build_games_page(), GAMES_PAGE)
        self.stack.add_named(self.build_settings_page(), SETTINGS_PAGE)
        self.add(self.stack)
        self.back_button.set_tooltip_text(t("back"))
        self.settings_button.set_label(t("settings"))
        self.show_all()
        self.show_page(page)
        # Only now, so that the page doesn't slide in again when the language changes
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)

        self.refresh_proton()
        if states:
            self.show_rows(states)
        else:
            self.open_last_folder()

    def show_rows(self, states: list[tuple[RowState, bool]]) -> None:
        """Show the games found again, after the window was rebuilt."""
        self.folder_label.set_text(str(self.folder))
        self.folder_label.set_tooltip_text(str(self.folder))
        self.failed_rows = []
        executable_size_group = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.VERTICAL)
        for state, failed in states:
            row = GameRow(state.game, state.installed_executable, self.update_sensitivity, executable_size_group)
            self.list_box.add(row)
            row.restore(state)
            if failed:
                self.failed_rows.append(row)  # for Try Again, should it be shown later
        self.list_box.show_all()
        self.update_sensitivity()
        self.load_icons()

    def build_games_page(self) -> Gtk.Widget:
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=16)

        # Shown once a folder was chosen. Until then, the list offers to choose one.
        self.folder_box = Gtk.Box(spacing=8)
        self.folder_box.pack_start(Gtk.Image(icon_name="folder-symbolic"), False, False, 0)
        self.folder_label = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.START, selectable=True)
        self.folder_label.set_can_focus(False)
        self.folder_box.pack_start(self.folder_label, True, True, 0)
        self.browse_button = Gtk.Button(label=t("choose_folder"))
        self.browse_button.connect("clicked", self.on_browse_clicked)
        self.folder_box.pack_start(self.browse_button, False, False, 0)
        self.rescan_button = Gtk.Button.new_from_icon_name("view-refresh-symbolic", Gtk.IconSize.BUTTON)
        self.rescan_button.set_tooltip_text(t("rescan"))
        self.rescan_button.connect("clicked", lambda _button: self.rescan())
        self.folder_box.pack_start(self.rescan_button, False, False, 0)
        content.pack_start(self.folder_box, False, False, 0)

        self.list_box = Gtk.ListBox()
        self.list_box.set_placeholder(self.build_placeholder())
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroller.add(self.list_box)

        # Above the list rather than in it, so that it stays in view. The margin is that of the rows.
        self.select_all = Gtk.CheckButton(label=t("select_all"), margin=10, halign=Gtk.Align.START)
        self.select_all.get_style_context().add_class("select-all")
        self.select_all.get_child().set_margin_start(8)
        self.select_all_handler = self.select_all.connect("toggled", self.on_select_all_toggled)
        self.select_all_separator = Gtk.Separator()
        games_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        games_box.pack_start(self.select_all, False, False, 0)
        games_box.pack_start(self.select_all_separator, False, False, 0)
        games_box.pack_start(scroller, True, True, 0)
        frame = Gtk.Frame()
        frame.add(games_box)
        content.pack_start(frame, True, True, 0)

        # What came of adding the games, until the next scan
        self.result_bar = Gtk.InfoBar(
            show_close_button=True, revealed=False, no_show_all=True, message_type=Gtk.MessageType.OTHER
        )
        self.result_bar.get_style_context().add_class("result-bar")
        self.result_icon = Gtk.Image(pixel_size=20, valign=Gtk.Align.CENTER, margin_start=4)
        self.result_icon.get_style_context().add_class("result-icon")
        self.result_label = Gtk.Label(xalign=0, wrap=True)
        content_area = self.result_bar.get_content_area()
        content_area.set_spacing(10)
        content_area.add(self.result_icon)
        content_area.add(self.result_label)
        content_area.show_all()
        self.retry_button = self.result_bar.add_button(t("retry"), RESPONSE_RETRY)
        self.open_lutris_button = self.result_bar.add_button(t("open_lutris"), RESPONSE_OPEN_LUTRIS)
        self.result_bar.connect("response", self.on_result_response)
        content.pack_start(self.result_bar, False, False, 0)

        # The Proton version or what is going on, with the button that acts on the games next to it
        bottom_bar = Gtk.Box(spacing=12)
        self.status = Gtk.Label(xalign=0, wrap=True, max_width_chars=60, valign=Gtk.Align.CENTER)
        bottom_bar.pack_start(self.status, True, True, 0)
        self.install_button = Gtk.Button(label=t("install"), sensitive=False, valign=Gtk.Align.CENTER)
        self.install_action: str | None = None
        self.install_button.get_style_context().add_class("suggested-action")
        self.install_button.get_style_context().add_class("install-button")
        self.install_button.connect("clicked", self.on_install_clicked)
        bottom_bar.pack_end(self.install_button, False, False, 0)
        content.pack_start(bottom_bar, False, False, 0)
        return content

    def build_placeholder(self) -> Gtk.Widget:
        """What the list shows without games: how to start, that it is looking, or why it found none."""
        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=32, valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER
        )
        self.placeholder_icon = Gtk.Image(pixel_size=64)
        self.placeholder_icon.get_style_context().add_class("dim-label")
        self.placeholder_spinner = Gtk.Spinner(width_request=32, height_request=32, active=True, no_show_all=True)
        self.placeholder_title = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER, max_width_chars=50)
        self.placeholder_text = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER, max_width_chars=50)
        self.placeholder_text.get_style_context().add_class("dim-label")
        self.placeholder_button = Gtk.Button(label=t("choose_folder"), halign=Gtk.Align.CENTER, margin_top=8)
        self.placeholder_button.get_style_context().add_class("suggested-action")
        self.placeholder_button.get_style_context().add_class("install-button")
        self.placeholder_button.connect("clicked", self.on_browse_clicked)
        for widget in (
            self.placeholder_icon,
            self.placeholder_spinner,
            self.placeholder_title,
            self.placeholder_text,
            self.placeholder_button,
        ):
            box.pack_start(widget, False, False, 0)
        box.show_all()
        self.show_placeholder("folder-symbolic", t("welcome_title"), t("choose_folder_first"), can_choose=True)
        return box

    def show_placeholder(self, icon: str | None, title: str, text: str = "", can_choose: bool = False) -> None:
        """Without an icon, a spinner shows that something is going on."""
        if icon:
            self.placeholder_icon.set_from_icon_name(icon, Gtk.IconSize.DIALOG)
            self.placeholder_icon.set_pixel_size(64)
        self.placeholder_icon.set_visible(bool(icon))
        self.placeholder_spinner.set_visible(not icon)
        self.placeholder_title.set_markup(f"<span size='large' weight='bold'>{GLib.markup_escape_text(title)}</span>")
        self.placeholder_text.set_text(text)
        self.placeholder_text.set_visible(bool(text))
        self.placeholder_button.set_visible(can_choose)

    def build_settings_page(self) -> Gtk.Widget:
        self.settings_page = SettingsPage(
            self.settings,
            self.backend,
            on_language_changed=self.on_language_changed,
            on_proton_changed=self.refresh_proton,
        )
        return self.settings_page

    def show_page(self, page: str) -> None:
        self.stack.set_visible_child_name(page)
        self.header_buttons.set_visible_child_name(page)
        self.header.set_title(t("settings") if page == SETTINGS_PAGE else APP_NAME)

    def on_key_pressed(self, _window: Gtk.Window, event: Gdk.EventKey) -> bool:
        if event.keyval == Gdk.KEY_Escape and self.stack.get_visible_child_name() == SETTINGS_PAGE:
            self.show_page(GAMES_PAGE)
            return True
        if event.keyval == Gdk.KEY_F5 and self.stack.get_visible_child_name() == GAMES_PAGE:
            self.rescan()
            return True
        return False

    def on_delete_event(self, _window: Gtk.Window, _event: Gdk.Event) -> bool:
        """Closing while games are added stops after the current one, and closes then: quitting
        at once could leave a game half-written to Lutris, e.g. its config without its entry."""
        if not self.installing:
            return False
        self.stop_requested = True
        self.close_requested = True
        self.update_sensitivity()
        self.status.set_text(t("closing_after_game"))
        return True

    def on_language_changed(self) -> None:
        i18n.set_language(self.settings.language)
        # Not right away, as this destroys the dropdown that is still handling the click
        GLib.idle_add(lambda: self.build(SETTINGS_PAGE) and False)

    @property
    def rows(self) -> list[GameRow]:
        return self.list_box.get_children()

    def refresh_proton(self) -> None:
        self.proton_version = self.backend.find_proton(self.settings.proton)
        # Dim unless something is wrong
        style = self.status.get_style_context()
        if self.proton_version:
            self.status.set_text(t("runner", name=self.proton_version.label))
            style.add_class("dim-label")
        else:
            style.remove_class("dim-label")
            command = system.proton_cachyos_command()
            self.status.set_text(t("proton_missing", command=command) if command else t("proton_missing_choose"))
        self.update_sensitivity()

    def update_sensitivity(self) -> None:
        selected = sum(row.check.get_active() for row in self.rows)
        button = presentation.install_button(selected, bool(self.proton_version), self.installing, self.stop_requested)
        self.install_button.set_label(button.label)
        self.install_action = button.action
        # Only stopping can be done while busy, and that only while adding games
        self.install_button.set_sensitive(button.action is not None and (self.installing or not self.busy))
        style = self.install_button.get_style_context()
        if self.installing:
            style.remove_class("suggested-action")
        else:
            style.add_class("suggested-action")
        self.browse_button.set_sensitive(not self.busy)
        self.placeholder_button.set_sensitive(not self.busy)
        self.folder_box.set_visible(self.folder is not None)
        self.rescan_button.set_sensitive(not self.busy and self.folder is not None)
        self.list_box.set_sensitive(not self.busy)
        self.settings_page.language_dropdown.set_sensitive(not self.busy)
        self.update_select_all()

    @property
    def new_rows(self) -> list[GameRow]:
        """The games that aren't in Lutris yet."""
        return [row for row in self.rows if not row.is_installed]

    def update_select_all(self) -> None:
        """Show whether all, some or none of the new games are selected."""
        selected = [row.check.get_active() for row in self.new_rows]
        with self.select_all.handler_block(self.select_all_handler):
            self.select_all.set_active(bool(selected) and all(selected))
            self.select_all.set_inconsistent(any(selected) and not all(selected))
        self.select_all.set_sensitive(bool(selected) and not self.busy)
        # Useless without games
        self.select_all.set_visible(bool(self.rows))
        self.select_all_separator.set_visible(bool(self.rows))

    def on_select_all_toggled(self, _check: Gtk.CheckButton) -> None:
        # Leaves out games that are in Lutris already, as adding those changes their Proton version
        active = self.select_all.get_active()
        for row in self.new_rows:
            row.check.set_active(active)

    def set_busy(self, busy: bool) -> None:
        self.busy = busy
        self.update_sensitivity()

    # --- Choosing a folder ---

    def open_last_folder(self) -> None:
        folder = self.settings.last_folder
        if folder and Path(folder).is_dir():
            self.scan(Path(folder))

    def on_browse_clicked(self, _button: Gtk.Button) -> None:
        folder = choose_folder(self, t("choose_folder_title"), self.folder or Path.home() / "Games")
        if folder:
            self.open_folder(folder)

    def on_drag_data_received(self, _window, _context, _x, _y, data: Gtk.SelectionData, _info, _time) -> None:
        folder = presentation.folder_from_uris(data.get_uris() or [])
        if folder and not self.busy:
            # A folder dropped on Lutris' Flatpak may come through the document portal, as a chosen one can
            folder = usable_folder(self, folder)
        if folder and not self.busy:
            self.show_page(GAMES_PAGE)
            self.open_folder(folder)

    def open_folder(self, folder: Path) -> None:
        """Scan a folder the user chose, and open it again next time."""
        self.settings.last_folder = str(folder)
        self.settings.save()
        self.scan(folder)

    def rescan(self) -> None:
        """Look again, e.g. after installing another game in the folder."""
        if self.folder and not self.busy:
            self.scan(self.folder)

    def scan(self, folder: Path) -> None:
        self.folder = folder
        self.folder_label.set_text(str(folder))
        self.folder_label.set_tooltip_text(str(folder))
        for row in self.rows:
            row.destroy()
        self.failed_rows = []
        self.hide_result()
        self.show_placeholder(None, t("scanning"))
        self.set_busy(True)

        def work() -> list[tuple[GameCandidate, Path | None]]:
            found = []
            lutris_executables = self.backend.installed_executables()
            for game in find_games(folder):
                existing_game = self.backend.find_existing_game(game, lutris_executables)
                found.append((game, existing_game.executable if existing_game else None))
            return found

        run_async(work, self.on_scan_done)

    def on_scan_done(self, found: list[tuple[GameCandidate, Path | None]] | None, error: Exception | None) -> None:
        if error:
            self.show_placeholder("dialog-error-symbolic", t("scan_failed"), str(error), can_choose=True)
        else:
            self.show_placeholder("edit-find-symbolic", t("no_games_found"), t("no_games_found_hint"), can_choose=True)
        executable_size_group = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.VERTICAL)
        for game, installed_executable in found or []:
            self.list_box.add(GameRow(game, installed_executable, self.update_sensitivity, executable_size_group))
        self.list_box.show_all()
        self.set_busy(False)
        self.load_icons()

    def load_icons(self) -> None:
        """Show the games' icons once they have been read, one game after the other."""
        wanted = [(row, row.game, row.executable_path) for row in self.rows]

        def on_done(found: list[bytes | None] | None, _error: Exception | None) -> None:
            for (row, _game, path), data in zip(wanted, found or []):
                if row.get_parent() and path == row.executable_path:  # not scanned or chosen again meanwhile
                    row.show_icon(data)

        run_async(lambda: [icons.game_icon(game, path) for _row, game, path in wanted], on_done)

    # --- Installing ---

    def on_install_clicked(self, _button: Gtk.Button) -> None:
        if self.install_action == presentation.CHOOSE_PROTON:
            self.show_page(SETTINGS_PAGE)
            self.settings_page.proton_dropdown.grab_focus()
            return
        if self.install_action == presentation.STOP:
            self.stop_requested = True  # once the game being added is done
            self.update_sensitivity()
            return
        self.refresh_proton()
        rows = [row for row in self.rows if row.check.get_active()]
        if not self.proton_version or not rows:
            self.update_sensitivity()
            return
        self.hide_result()
        self.installing = True
        self.stop_requested = False
        self.failed_rows = []
        self.incomplete_rows = []
        self.set_busy(True)
        self.status.set_text(t("installing"))
        # Keep to the current settings, even if they are changed meanwhile
        self.install_next(rows, self.proton_version, replace(self.settings), [])

    def install_next(self, rows: list[GameRow], proton_version, settings: Settings, installed: list) -> None:
        if not rows or self.stop_requested:
            self.on_install_done(settings, installed, stopped=len(rows))
            return
        row, *remaining = rows
        row.set_status(NEUTRAL, t("game_installing"))
        # Widgets may only be used in this thread, so get the choice first
        executable = row.executable

        def on_done(result, error: Exception | None) -> None:
            if error:
                row.mark_failed(str(error))
                self.failed_rows.append(row)
            else:
                row.mark_installed(result.missing, result.details)
                installed.append(result.game)
                if result.missing:
                    self.incomplete_rows.append(row)
            self.install_next(remaining, proton_version, settings, installed)

        run_async(
            lambda: self.backend.install_game(row.game, executable, proton_version, settings), on_done, finish=True
        )

    def on_install_done(self, settings: Settings, installed: list, stopped: int) -> None:
        self.installing = False
        self.stop_requested = False
        lutris_running = bool(installed) and self.backend.is_lutris_running()
        summary = presentation.install_summary(
            len(installed),
            len(self.failed_rows),
            settings.desktop_shortcuts,
            lutris_running,
            stopped,
            len(self.incomplete_rows),
        )
        self.show_result(summary, can_open_lutris=bool(installed) and not lutris_running)
        self.refresh_proton()  # shows the Proton version again in place of "Adding to Lutris…"
        self.set_busy(False)
        if installed and settings.download_artwork:
            # Just decoration, so there's no need to wait for it or to report a failure. Images that
            # are being saved are finished, though, if the window is closed meanwhile.
            run_async(lambda: self.backend.download_artwork(installed), lambda _result, _error: None, finish=True)
        if self.close_requested:
            self.close()

    # --- The result ---

    def show_result(self, summary: presentation.Summary, can_open_lutris: bool) -> None:
        style_class, icon = RESULT_STYLES[summary.kind]
        style = self.result_bar.get_style_context()
        for other_class, _icon in RESULT_STYLES.values():
            style.remove_class(other_class)
        style.add_class(style_class)
        self.result_icon.set_from_icon_name(icon, Gtk.IconSize.LARGE_TOOLBAR)
        self.result_icon.set_pixel_size(20)
        self.result_label.set_text(summary.text)
        self.open_lutris_button.set_visible(can_open_lutris and self.backend.can_open_lutris())
        self.retry_button.set_visible(bool(self.failed_rows))
        self.result_bar.show()
        self.result_bar.set_revealed(True)

    def hide_result(self) -> None:
        self.result_bar.set_revealed(False)
        self.result_bar.hide()

    def on_result_response(self, _bar: Gtk.InfoBar, response: int) -> None:
        self.hide_result()
        if response == RESPONSE_OPEN_LUTRIS:
            if not self.backend.open_lutris():
                logger.warning("Lutris couldn't be opened")
        elif response == RESPONSE_RETRY:
            # Just the games that failed, not others that were ticked again meanwhile
            for row in self.rows:
                row.check.set_active(row in self.failed_rows)
            self.on_install_clicked(self.install_button)


class App(Gtk.Application):
    def __init__(self, settings: Settings) -> None:
        # A Flatpak may only own D-Bus names below its own ID, so inside Lutris' Flatpak the
        # app takes one of those; with any other, it couldn't start
        if system.in_flatpak():
            application_id = f"{system.LUTRIS_FLATPAK}.GameImporter"
        else:
            application_id = "io.github.lutris_game_importer"
        super().__init__(application_id=application_id)
        self.settings = settings
        self.window: MainWindow | None = None

    def do_activate(self) -> None:
        if not self.window:
            backend = None
            try:
                from . import backend  # pylint: disable=import-outside-toplevel

                backend.initialize()
            except Exception as ex:  # pylint: disable=broad-except
                logger.exception("Lutris is not usable")
                hint = system.lutris_hint()
                details = t("lutris_unusable_details", required=system.MIN_LUTRIS_VERSION, command=hint)
                alternative = system.flatpak_alternative(hint)
                if alternative and backend and isinstance(ex, backend.LutrisTooOld):
                    details += "\n" + t("lutris_flatpak_alternative", command=alternative)
                self.show_error(t("lutris_unusable"), f"{details}\n\n{ex}")
                return
            provider = Gtk.CssProvider()
            provider.load_from_data(CSS)
            Gtk.StyleContext.add_provider_for_screen(
                Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
            self.window = MainWindow(self, backend, self.settings)
        self.window.present()

    def show_error(self, title: str, text: str) -> None:
        dialog = Gtk.MessageDialog(message_type=Gtk.MessageType.ERROR, buttons=Gtk.ButtonsType.CLOSE, text=title)
        dialog.format_secondary_text(text)
        dialog.run()
        dialog.destroy()


def main() -> int:
    logging.basicConfig(level=logging.INFO)
    settings = Settings.load()
    i18n.set_language(settings.language)
    GLib.set_prgname(APP_ID)  # lets the desktop match the window with its launcher
    return App(settings).run(None)
