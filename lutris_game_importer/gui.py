"""The window: choose a folder, check what was found, add it to Lutris."""

from __future__ import annotations

import logging
import os
from dataclasses import replace
from pathlib import Path

# Use the desktop's own folder dialog, e.g. that of KDE
os.environ.setdefault("GTK_USE_PORTAL", "1")

import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango  # noqa: E402

from . import APP_ID, APP_NAME, i18n, icons, presentation, system  # noqa: E402
from .game_proton import GameProton  # noqa: E402
from .game_row import GameRow, RowState  # noqa: E402
from .i18n import t  # noqa: E402
from .presentation import Result  # noqa: E402
from .scanner import GameCandidate, find_games  # noqa: E402
from .settings import Settings  # noqa: E402
from .settings_page import SettingsPage  # noqa: E402
from .style import APP_ICON, SETTINGS_ICON, Style  # noqa: E402
from .widgets import (  # noqa: E402
    Clamp,
    Dropdown,
    add_classes,
    choose_folder,
    icon_button,
    run_async,
    show_picture,
    text_button,
    usable_folder,
)

logger = logging.getLogger(__name__)

# The pages of the window
GAMES_PAGE = "games"
SETTINGS_PAGE = "settings"

# What the page with the games shows
MESSAGE = "message"  # how to start, or why there are no games
SCANNING = "scanning"
GAMES = "games"


class MainWindow(Gtk.ApplicationWindow):
    MAX_WIDTH = 900  # of the games in a wide window
    NARROW_WIDTH = 600  # below which a game's Proton version doesn't fit next to its name

    def __init__(self, application: Gtk.Application, backend, settings: Settings) -> None:
        super().__init__(application=application, title=APP_NAME, default_width=680, default_height=640)
        self.set_icon_name(APP_ID)
        self.style = Style(self)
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
        self.result: Result | None = None  # of adding games, until the next scan
        self.can_open_lutris = False  # and see the games that were added
        self.selecting = False  # several games at once
        self.narrow = False
        self.status_width = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)  # the same for all games
        self.progress = (0, 0, "")  # the number of the game being added, of how many, and its name

        self.set_titlebar(self.build_header())
        self.connect("key-press-event", self.on_key_pressed)
        self.connect("delete-event", self.on_delete_event)
        # A folder, or a file in it, can be dropped on the window
        self.drag_dest_set(Gtk.DestDefaults.ALL, [], Gdk.DragAction.COPY)
        self.drag_dest_add_uri_targets()
        self.connect("drag-data-received", self.on_drag_data_received)

        self.build(GAMES_PAGE)

    # --- Building the window ---

    def build_header(self) -> Gtk.HeaderBar:
        header = Gtk.HeaderBar(title=APP_NAME, show_close_button=True)  # its title is also the window's
        header.set_custom_title(Gtk.Box())  # shown on the left instead, where the folder is later
        self.app_name = add_classes(Gtk.Label(label=APP_NAME, margin_start=8), "name")
        folder = Gtk.Box(spacing=9)
        folder.pack_start(Gtk.Image(icon_name="folder-symbolic", pixel_size=16), False, False, 0)
        self.folder_label = Gtk.Label(ellipsize=Pango.EllipsizeMode.START)
        folder.pack_start(self.folder_label, True, True, 0)
        self.folder_arrow = Gtk.Image(icon_name="pan-down-symbolic", pixel_size=12)
        folder.pack_start(self.folder_arrow, False, False, 0)
        self.folder_button = add_classes(Gtk.Button(valign=Gtk.Align.CENTER), "flat-button")
        self.folder_button.add(folder)
        self.folder_button.connect("clicked", self.on_browse_clicked)
        games_start = Gtk.Box()
        games_start.pack_start(self.app_name, False, False, 0)
        games_start.pack_start(self.folder_button, False, True, 0)

        self.back_button = icon_button("go-previous-symbolic")
        self.back_button.connect("clicked", lambda _button: self.show_page(GAMES_PAGE))
        self.settings_title = add_classes(Gtk.Label(), "name")
        settings_start = Gtk.Box(spacing=4)
        settings_start.pack_start(self.back_button, False, False, 0)
        settings_start.pack_start(self.settings_title, False, False, 0)

        # One of them at a time, but as high as the highest, so that the header keeps its height
        self.header_start = Gtk.Stack(hhomogeneous=False)
        self.header_start.add_named(games_start, GAMES_PAGE)
        self.header_start.add_named(settings_start, SETTINGS_PAGE)
        header.pack_start(self.header_start)

        self.settings_button = icon_button(SETTINGS_ICON)
        self.settings_button.connect("clicked", lambda _button: self.show_page(SETTINGS_PAGE))
        header.pack_end(self.settings_button)
        self.rescan_button = icon_button("view-refresh-symbolic")
        self.rescan_button.connect("clicked", lambda _button: self.rescan())
        header.pack_end(self.rescan_button)
        return header

    def build(self, page: str) -> None:
        """Create the contents of the window, replacing those in another language. The games
        found stay as they are, e.g. with the names they were given."""
        states = []
        if self.get_child():
            states = [(row.state(), row in self.failed_rows) for row in self.rows]
            self.get_child().destroy()
        self.stack = add_classes(Gtk.Stack(), "page")
        self.stack.add_named(self.build_games_page(), GAMES_PAGE)
        self.stack.add_named(self.build_settings_page(), SETTINGS_PAGE)
        self.add(self.stack)
        self.back_button.set_tooltip_text(t("back"))
        self.settings_title.set_text(t("settings"))
        self.settings_button.set_tooltip_text(t("settings"))
        self.rescan_button.set_tooltip_text(t("rescan"))
        self.show_all()
        self.show_page(page)
        # Only now, so that the page doesn't slide in again when the language changes
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)

        self.show_message("app", t("welcome_title"), t("choose_folder_first"), t("choose_folder"))
        self.refresh_proton()
        if states:
            self.show_rows(states)
        else:
            self.open_last_folder()

    def show_rows(self, states: list[tuple[RowState, bool]]) -> None:
        """Show the games found again, after the window was rebuilt."""
        self.failed_rows = []
        for state, failed in states:
            row = self.add_row(state.game, state.installed_executable, state.proton)
            row.restore(state)
            if failed:
                self.failed_rows.append(row)  # for Try Again
        self.view.set_visible_child_name(GAMES)
        self.refresh_proton()
        self.load_icons()

    def add_row(self, game: GameCandidate, installed_executable: Path | None, proton: GameProton) -> GameRow:
        row = GameRow(game, installed_executable, proton, self.on_row_changed)
        row.set_narrow(self.narrow)
        self.status_width.add_widget(row.status)
        self.list_box.add(row)
        return row

    def build_games_page(self) -> Gtk.Widget:
        self.view = Gtk.Stack()
        self.view.add_named(self.build_message(), MESSAGE)
        self.view.add_named(self.build_stand_ins(), SCANNING)
        games = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        games.pack_start(self.build_games_title(), False, False, 0)
        games.pack_start(self.build_list(), True, True, 0)
        games.pack_start(self.build_bottom_bar(), False, False, 0)
        self.view.add_named(games, GAMES)
        self.view.connect("size-allocate", self.on_view_resized)
        return self.view

    @staticmethod
    def build_title(title: Gtk.Label, text: Gtk.Label, end: Gtk.Widget) -> Gtk.Widget:
        """What is above the list, and stays in view."""
        for label in (title, text):
            label.set_xalign(0)
            label.set_line_wrap(True)
        labels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        labels.add(add_classes(title, "title"))
        labels.add(add_classes(text, "dim"))
        box = Gtk.Box(spacing=12, margin_top=16, margin_bottom=10, margin_start=28, margin_end=20)
        box.pack_start(labels, True, True, 0)
        box.pack_end(end, False, False, 0)
        return box

    def build_games_title(self) -> Gtk.Widget:
        self.games_title = Gtk.Label()
        self.games_text = Gtk.Label()
        self.select_button = text_button("", "flat-button", "link")
        self.select_button.set_valign(Gtk.Align.END)
        self.select_button.set_no_show_all(True)
        self.select_button.connect("clicked", self.on_select_clicked)
        clamp = Clamp(self.MAX_WIDTH)
        clamp.add(self.build_title(self.games_title, self.games_text, self.select_button))
        return clamp

    def build_list(self) -> Gtk.Widget:
        self.list_box = Gtk.ListBox(
            selection_mode=Gtk.SelectionMode.NONE, margin_start=20, margin_end=20, margin_bottom=16
        )
        self.list_box.set_header_func(self.update_row_header)
        self.list_box.connect("row-activated", self.on_row_activated)
        clamp = Clamp(self.MAX_WIDTH)
        clamp.add(self.list_box)
        self.scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.scroller.add(clamp)
        return self.scroller

    @staticmethod
    def update_row_header(row: GameRow, before: GameRow | None) -> None:
        """Set the games that were in Lutris already apart from the others."""
        first = row.installed_executable and not (before and before.installed_executable)
        if first and not row.get_header():
            label = Gtk.Label(label=t("already_in_lutris"), xalign=0, margin=8, margin_top=16 if before else 4)
            label.show()
            row.set_header(add_classes(label, "small", "dim", "strong"))
        elif not first:
            row.set_header(None)

    def build_stand_ins(self) -> Gtk.Widget:
        """Shown while the folder is scanned: the shape of what is to come."""
        spinner = Gtk.Spinner(active=True, width_request=22, height_request=22, margin_end=10, valign=Gtk.Align.CENTER)
        rows = add_classes(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_start=20), "stand-in")
        for _index in range(8):
            row = Gtk.Box(spacing=14, margin=8)
            row.pack_start(add_classes(Gtk.Box(width_request=44, height_request=44), "picture"), False, False, 0)
            lines = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, valign=Gtk.Align.CENTER)
            for width, height in ((190, 11), (120, 9)):
                line = Gtk.Box(width_request=width, height_request=height, halign=Gtk.Align.START)
                lines.add(add_classes(line, "line"))
            row.pack_start(lines, False, False, 0)
            rows.add(row)
        # Cuts off those that don't fit
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vscrollbar_policy=Gtk.PolicyType.EXTERNAL)
        scroller.add(rows)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        title, text = Gtk.Label(label=t("scanning")), Gtk.Label(label=t("scanning_details"))
        box.pack_start(self.build_title(title, text, spinner), False, False, 0)
        box.pack_start(scroller, True, True, 0)
        clamp = Clamp(self.MAX_WIDTH)
        clamp.add(box)
        return clamp

    def build_message(self) -> Gtk.Widget:
        """What is shown without games: how to start, or why there are none."""
        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, margin=24, margin_bottom=64
        )
        self.message_picture = Gtk.Image(halign=Gtk.Align.CENTER)
        icon = Gtk.Box(halign=Gtk.Align.CENTER)
        self.message_icon = Gtk.Image(pixel_size=32)
        icon.pack_start(self.message_icon, True, True, 0)
        self.message_round = add_classes(icon, "round")
        self.message_title = Gtk.Label(wrap=True, max_width_chars=30, margin_top=20, margin_bottom=6)
        self.message_text = Gtk.Label(wrap=True, max_width_chars=42)
        self.message_text.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.message_button = text_button("", "main-button")
        self.message_button.set_halign(Gtk.Align.CENTER)
        self.message_button.set_margin_top(22)
        self.message_button.connect("clicked", self.on_browse_clicked)
        self.message_rescan = text_button(t("rescan_button"), "flat-button", "link")
        self.message_rescan.set_halign(Gtk.Align.CENTER)
        self.message_rescan.set_margin_top(6)
        self.message_rescan.connect("clicked", lambda _button: self.rescan())
        drop_hint = Gtk.Label(label=t("drop_hint"), wrap=True, margin_top=12)
        for widget, classes in (
            (self.message_picture, ()),
            (self.message_round, ()),
            (self.message_title, ("title",)),
            (self.message_text, ("dim",)),
            (self.message_button, ()),
            (self.message_rescan, ()),
            (drop_hint, ("small", "dim")),
        ):
            if isinstance(widget, Gtk.Label):
                widget.set_justify(Gtk.Justification.CENTER)
            box.pack_start(add_classes(widget, *classes), False, False, 0)
        return box

    def show_message(self, icon: str, title: str, text: str, button: str) -> None:
        """Show this in place of the games. The icon "app" is that of the app itself, for the start."""
        is_start = icon == "app" and show_picture(self.message_picture, self.read_app_icon)
        self.message_picture.set_visible(is_start)
        self.message_round.set_visible(not is_start)
        self.message_icon.set_from_icon_name("folder-symbolic" if icon == "app" else icon, Gtk.IconSize.DIALOG)
        self.message_title.set_text(title)
        self.message_text.set_text(text)
        self.message_button.set_label(button)
        self.message_rescan.set_visible(icon != "app")
        self.view.set_visible_child_name(MESSAGE)

    @staticmethod
    def read_app_icon(scale: int) -> GdkPixbuf.Pixbuf | None:
        try:
            return GdkPixbuf.Pixbuf.new_from_file_at_size(str(APP_ICON), 92 * scale, 92 * scale)
        except GLib.Error:
            return None  # e.g. without support for .svg files

    def build_bottom_bar(self) -> Gtk.Widget:
        """What can be done next, see presentation.bottom_bar()."""
        self.bottom_bar = Gtk.Stack(vhomogeneous=False, hhomogeneous=False)

        bar = self.add_bar(presentation.INSTALL, margin_start=10)
        self.proton_dropdown = Dropdown(
            {}, on_selected=self.on_proton_selected, upwards=True, footer=self.build_proton_reset()
        )
        bar.pack_start(add_classes(self.proton_dropdown, "flat-button", "dim"), False, True, 0)
        self.install_button = text_button("", "main-button")
        self.install_button.connect("clicked", lambda _button: self.install())
        bar.pack_end(self.install_button, False, False, 0)

        bar = self.add_bar(presentation.NO_PROTON)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER)
        texts.add(add_classes(Gtk.Label(label=t("proton_missing"), xalign=0, wrap=True), "strong"))
        self.no_proton_text = Gtk.Label(xalign=0, wrap=True, width_chars=20)
        texts.add(add_classes(self.no_proton_text, "small", "dim"))
        self.no_proton_command = Gtk.Label(xalign=0, wrap=True, selectable=True, halign=Gtk.Align.START)
        self.no_proton_command.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.no_proton_command.set_can_focus(False)
        texts.add(add_classes(self.no_proton_command, "code"))
        bar.pack_start(texts, True, True, 0)
        self.choose_proton_button = Dropdown(
            {}, on_selected=self.on_proton_selected, title=t("choose_proton"), upwards=True
        )
        bar.pack_end(add_classes(self.choose_proton_button, "main-button"), False, False, 0)

        bar = self.add_bar(presentation.PROGRESS)
        progress = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7, valign=Gtk.Align.CENTER)
        line = Gtk.Box(spacing=8)
        self.progress_count = Gtk.Label()
        self.progress_name = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        line.pack_start(add_classes(self.progress_count, "strong"), False, False, 0)
        line.pack_start(add_classes(self.progress_name, "dim"), True, True, 0)
        progress.add(line)
        self.progress_bar = Gtk.ProgressBar()
        progress.add(self.progress_bar)
        bar.pack_start(progress, True, True, 0)
        self.stop_button = text_button(t("stop"), "second-button")
        self.stop_button.connect("clicked", self.on_stop_clicked)
        bar.pack_end(self.stop_button, False, False, 0)

        bar = self.add_bar(presentation.RESULT, margin_start=10)
        self.other_folder_button = text_button(t("choose_other_folder"), "flat-button", "dim")
        self.other_folder_button.get_child().set_ellipsize(Pango.EllipsizeMode.END)
        self.other_folder_button.connect("clicked", self.on_browse_clicked)
        bar.pack_start(self.other_folder_button, False, True, 0)
        self.open_lutris_button = text_button(t("open_lutris"), "main-button")
        self.open_lutris_button.connect("clicked", self.on_open_lutris_clicked)
        bar.pack_end(self.open_lutris_button, False, False, 0)
        self.retry_button = text_button(t("retry"), "second-button")
        self.retry_button.connect("clicked", self.on_retry_clicked)
        bar.pack_end(self.retry_button, False, False, 0)
        return add_classes(self.bottom_bar, "bottom-bar")

    def build_proton_reset(self) -> Gtk.Widget:
        """Below the default Proton version: how many games have another one, and a way back."""
        self.proton_own_label = Gtk.Label(xalign=0)
        button = text_button(t("proton_reset"), "flat-button", "link")
        button.connect("clicked", lambda _button: self.reset_proton())
        self.proton_reset = Gtk.Box(spacing=12, margin_start=10, margin_top=4)
        self.proton_reset.pack_start(add_classes(self.proton_own_label, "small", "dim"), True, True, 0)
        self.proton_reset.pack_end(button, False, False, 0)
        self.proton_reset.show_all()
        return self.proton_reset

    def add_bar(self, name: str, margin_start: int = 20) -> Gtk.Box:
        """The margin is smaller for a flat button, whose text has a margin of its own."""
        bar = Gtk.Box(spacing=14, margin=12, margin_start=margin_start, margin_end=20)
        self.bottom_bar.add_named(bar, name)
        return bar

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
        self.header_start.set_visible_child_name(page)
        self.update_header()

    # --- Keeping the window up to date ---

    def update(self) -> None:
        """Show what is selected, what can be done, or what is going on."""
        self.update_header()
        self.settings_page.language_dropdown.set_sensitive(not self.busy)
        selected = sum(row.check.get_active() for row in self.rows)
        new = self.new_rows

        if self.installing:
            title = t("installing")
            if self.close_requested:
                text = t("closing_after_game")
            else:
                text = t("stopping") if self.stop_requested else t("installing_details")
            number, count, name = self.progress
            self.progress_count.set_text(f"{number} / {count}")
            self.progress_name.set_text(name)
            self.progress_bar.set_fraction((number - 0.5) / count if count else 0)
        elif self.result:
            summary = presentation.install_summary(self.result)
            title, text = summary.title, summary.text
        else:
            title = presentation.found_title(len(self.rows))
            different = sum(row.check.get_active() and row.proton.is_different for row in self.rows)
            text = presentation.selection_text(selected, len(new), different)
        self.games_title.set_text(title)
        self.games_text.set_text(text)
        self.games_text.set_visible(bool(text))

        # Of little use with a single game
        self.select_button.set_visible(len(new) > 1 and not self.installing)
        self.select_button.set_label(t("select_none") if self.all_selected else t("select_all"))

        self.bottom_bar.set_visible_child_name(
            presentation.bottom_bar(selected, bool(self.proton_version), self.installing, self.result is not None)
        )
        own = sum(row.proton.is_different and not row.added for row in self.rows)
        self.proton_reset.set_visible(own > 0)
        self.proton_own_label.set_text(t("proton_own_count", count=own))
        self.install_button.set_label(presentation.install_label(selected))
        self.install_button.set_sensitive(selected > 0)
        self.stop_button.set_sensitive(not self.stop_requested)
        self.open_lutris_button.set_visible(self.can_open_lutris)
        self.retry_button.set_visible(bool(self.failed_rows))

    def update_header(self) -> None:
        on_games_page = self.stack.get_visible_child_name() == GAMES_PAGE
        self.app_name.set_visible(self.folder is None)
        self.folder_button.set_visible(self.folder is not None)
        self.folder_button.set_sensitive(not self.busy)
        self.folder_arrow.set_visible(not self.busy)
        self.folder_label.set_text(str(self.folder or ""))
        self.folder_button.set_tooltip_text(f"{self.folder}\n" + t("choose_other_folder"))
        self.rescan_button.set_visible(on_games_page and self.folder is not None and not self.busy)
        self.settings_button.set_visible(on_games_page)

    def refresh_proton(self) -> None:
        """Look which Proton versions there are, and show the one that games will use, unless they
        have one of their own."""
        self.proton_version = self.backend.find_proton(self.settings.proton)
        versions = self.backend.list_proton_versions()
        choices, chosen, short_labels = presentation.proton_choices(
            versions, self.backend.find_proton(""), self.settings.proton
        )
        self.proton_dropdown.set_choices(choices, chosen, short_labels)
        self.proton_dropdown.set_tooltip_text(t("proton") + f": {choices[chosen]}")
        self.settings_page.show_proton()
        if not self.installing:  # games being added keep to the version they had at the start
            for row in self.rows:
                row.refresh_proton(versions, self.proton_version, short_labels)

        self.choose_proton_button.set_choices({version.name: version.label for version in versions}, None)
        self.choose_proton_button.set_visible(bool(versions))
        command = system.proton_cachyos_command()
        if command:
            self.no_proton_text.set_text(t("proton_missing_install"))
        else:
            self.no_proton_text.set_text(t("proton_missing_choose") if versions else t("proton_missing_download"))
        self.no_proton_command.set_text(command or "")
        self.no_proton_command.set_visible(bool(command))
        self.update()

    def on_proton_selected(self, name: str) -> None:
        self.settings.proton = name
        self.settings.save()
        # Not right away, as this replaces the choices of the dropdown that is still handling the click
        GLib.idle_add(lambda: self.refresh_proton() and False)

    def reset_proton(self) -> None:
        self.proton_dropdown.get_popover().popdown()
        for row in self.rows:
            row.reset_proton()
        self.update()

    def on_view_resized(self, _view: Gtk.Widget, allocation: Gdk.Rectangle) -> None:
        narrow = allocation.width < self.NARROW_WIDTH
        if narrow != self.narrow:
            self.narrow = narrow
            # Not right away, as this is in the middle of laying out the window
            GLib.idle_add(lambda: [row.set_narrow(self.narrow) for row in self.rows] and False)

    def on_language_changed(self) -> None:
        i18n.set_language(self.settings.language)
        # Not right away, as this destroys the dropdown that is still handling the click
        GLib.idle_add(lambda: self.build(SETTINGS_PAGE) and False)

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
        self.update()
        return True

    # --- Selecting games ---

    @property
    def rows(self) -> list[GameRow]:
        return self.list_box.get_children()

    @property
    def new_rows(self) -> list[GameRow]:
        """The games that aren't in Lutris yet."""
        return [row for row in self.rows if not row.is_installed]

    @property
    def all_selected(self) -> bool:
        return all(row.check.get_active() for row in self.new_rows)

    def on_row_activated(self, _list_box: Gtk.ListBox, row: GameRow) -> None:
        # A click next to a name that is being changed only ends that
        renaming = [other for other in self.rows if other.renaming]
        for other in renaming:
            other.finish_renaming(True)
        just_renamed = any(GLib.get_monotonic_time() - other.renamed_at < 200_000 for other in self.rows)
        if not renaming and not just_renamed:
            row.toggle()

    def on_row_changed(self) -> None:
        if not self.selecting:
            self.update()

    def select(self, rows: list[GameRow], selected: bool) -> None:
        self.selecting = True  # updating the window once is enough
        for row in rows:
            row.check.set_active(selected)
        self.selecting = False
        self.update()

    def on_select_clicked(self, _button: Gtk.Button) -> None:
        if self.all_selected:
            self.select(self.rows, False)
        else:
            # Leaves out games that are in Lutris already, as adding those changes their Proton version
            self.select(self.new_rows, True)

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
        for row in self.rows:
            row.destroy()
        self.failed_rows = []
        self.result = None
        self.busy = True
        self.view.set_visible_child_name(SCANNING)
        self.update()

        def work() -> list[tuple[GameCandidate, Path | None, GameProton]]:
            found = []
            lutris_executables = self.backend.installed_executables()
            for game in find_games(folder):
                existing_game = self.backend.find_existing_game(game, lutris_executables)
                if existing_game:
                    found.append((game, existing_game.executable, GameProton(in_lutris=True, current=existing_game.proton)))
                else:
                    found.append((game, None, GameProton()))
            return found

        run_async(work, self.on_scan_done)

    def on_scan_done(
        self, found: list[tuple[GameCandidate, Path | None, GameProton]] | None, error: Exception | None
    ) -> None:
        self.busy = False
        if error:
            self.show_message("dialog-warning-symbolic", t("scan_failed"), str(error), t("choose_other_folder"))
        elif not found:
            self.show_message(
                "edit-find-symbolic", t("no_games_found"), t("no_games_found_hint"), t("choose_other_folder")
            )
        else:
            # Those that are in Lutris already come last
            for game, installed_executable, proton in sorted(found, key=lambda item: item[1] is not None):
                self.add_row(game, installed_executable, proton)
            self.view.set_visible_child_name(GAMES)
            self.scroller.get_vadjustment().set_value(0)
        self.refresh_proton()  # another version may have been installed since the last time
        self.load_icons()

    def load_icons(self) -> None:
        """Show the games' icons once they have been read, one game after the other."""
        wanted = [(row, row.game, row.executable_path) for row in self.rows]

        def on_done(found: list[bytes | None] | None, _error: Exception | None) -> None:
            for (row, _game, path), data in zip(wanted, found or []):
                if row.get_parent() and path == row.executable_path:  # not scanned or chosen again meanwhile
                    row.show_icon(data)

        run_async(lambda: [icons.game_icon(game, path) for _row, game, path in wanted], on_done)

    # --- Adding games ---

    def install(self) -> None:
        for row in self.rows:
            row.finish_renaming(True)
        rows = [row for row in self.rows if row.check.get_active()]
        noticed = [row for row in rows if row.proton.removed]
        self.refresh_proton()
        if not self.proton_version or not rows:
            return
        removed = [row for row in rows if row.proton.removed and row not in noticed]
        if removed:
            self.scroll_to(removed[0])  # it says that it would get another version than the one chosen
            return
        self.result = None
        self.installing = self.busy = True
        self.stop_requested = False
        self.failed_rows = []
        self.incomplete_rows = []
        for row in self.rows:
            row.lock(True)
        # Keep to the current settings, even if they are changed meanwhile
        self.install_next(rows, len(rows), replace(self.settings), [])

    def install_next(self, rows: list[GameRow], count: int, settings: Settings, installed: list) -> None:
        if not rows or self.stop_requested:
            self.on_install_done(settings, installed, stopped=len(rows))
            return
        row, *remaining = rows
        row.mark_adding()
        self.progress = (count - len(remaining), count, row.game.name)
        self.update()
        self.scroll_to(row)
        # Widgets may only be used in this thread, so get the choice first
        executable, proton_version = row.executable, row.proton.version

        def on_done(result, error: Exception | None) -> None:
            if error:
                row.mark_failed(presentation.error_text(error), str(error))
                self.failed_rows.append(row)
            else:
                row.mark_installed(result.missing, result.details)
                installed.append(result.game)
                if result.missing:
                    self.incomplete_rows.append(row)
            self.install_next(remaining, count, settings, installed)

        run_async(
            lambda: self.backend.install_game(row.game, executable, proton_version, settings), on_done, finish=True
        )

    def scroll_to(self, row: GameRow) -> None:
        """Keep the game that is being added in view."""
        area = row.get_allocation()
        self.scroller.get_vadjustment().clamp_page(area.y, area.y + area.height)

    def on_stop_clicked(self, _button: Gtk.Button) -> None:
        self.stop_requested = True  # once the game being added is done
        self.update()

    def on_install_done(self, settings: Settings, installed: list, stopped: int) -> None:
        self.installing = self.busy = False
        self.stop_requested = False
        self.result = Result(
            added=len(installed),
            failed=len(self.failed_rows),
            stopped=stopped,
            incomplete=len(self.incomplete_rows),
            desktop_shortcuts=settings.desktop_shortcuts,
            lutris_running=bool(installed) and self.backend.is_lutris_running(),
        )
        self.can_open_lutris = (
            bool(installed) and not self.result.lutris_running and self.backend.can_open_lutris()
        )
        for row in self.rows:
            row.lock(False)
        if self.failed_rows:
            self.scroll_to(self.failed_rows[0])
        self.refresh_proton()  # the default may have been changed meanwhile
        for button in (self.open_lutris_button, self.retry_button):
            if button.get_visible() and self.bottom_bar.get_visible_child_name() == presentation.RESULT:
                button.grab_focus()
                break
        if installed and settings.download_artwork:
            # Just decoration, so there's no need to wait for it or to report a failure. Images that
            # are being saved are finished, though, if the window is closed meanwhile.
            run_async(lambda: self.backend.download_artwork(installed), lambda _result, _error: None, finish=True)
        if self.close_requested:
            self.close()

    def on_open_lutris_clicked(self, _button: Gtk.Button) -> None:
        if not self.backend.open_lutris():
            logger.warning("Lutris couldn't be opened")

    def on_retry_clicked(self, _button: Gtk.Button) -> None:
        # Just the games that failed, not others that were ticked again meanwhile
        self.select(self.rows, False)
        self.select(self.failed_rows, True)
        self.install()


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
