"""A game in the list: its icon, name and executable, and what becomes of it."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango  # noqa: E402

from . import icons, presentation  # noqa: E402
from .game_proton import GameProton  # noqa: E402
from .i18n import t  # noqa: E402
from .scanner import Executable, GameCandidate  # noqa: E402
from .widgets import Dropdown, add_classes, icon_button, run_async, set_class, show_picture  # noqa: E402


@dataclass
class RowState:
    """What a row shows, to show it again after the window is rebuilt in another language."""

    game: GameCandidate
    installed_executable: Path | None
    proton: GameProton
    selected: bool
    has_status: bool
    executable_choice: str | None  # of the dropdown, if there is one
    added: bool  # by this app since the folder was scanned
    missing: str  # see GameRow.mark_installed
    details: str
    error: str  # why the game couldn't be added, if it couldn't
    error_details: str


class GameRow(Gtk.ListBoxRow):
    """A found game. Clicking it selects it; its right end shows whether it is selected, and
    then what becomes of it."""

    ICON_SIZE = 44
    SMALL_ICON_SIZE = 32  # for icons that would get blurry
    TEXT_MARGIN = 6  # that of the button to choose an executable, so that all texts line up
    PROTON_WIDTH = 20  # of the longest version that is shown whole, in characters

    def __init__(
        self,
        game: GameCandidate,
        installed_executable: Path | None,
        proton: GameProton,
        on_changed: Callable[[], None],
    ) -> None:
        """'installed_executable' is what the game runs in Lutris, if it's there already. Calls
        on_changed once the game is selected or not, or gets another Proton version."""
        super().__init__(selectable=False)
        self.game = game
        self.installed_executable = installed_executable
        self.proton = proton
        self.on_changed = on_changed
        self.narrow = False
        self.is_installed = installed_executable is not None
        self.locked = False  # while games are added
        self.has_status = False  # since games were added
        self.waiting = False
        self.adding = False
        self.added = False
        self.missing = ""
        self.details = ""
        self.error = ""
        self.error_details = ""
        self.renamed_at = 0

        box = Gtk.Box(spacing=8, margin=8, margin_end=10)
        box.pack_start(self._build_picture(), False, False, 0)
        title, executable = self._build_title(), self._build_executable()
        # Whole, and below the executable, as another one may be what helps
        self.error_label = Gtk.Label(xalign=0, wrap=True, lines=3, ellipsize=Pango.EllipsizeMode.END, no_show_all=True)
        self.error_label.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.error_label.set_margin_start(self.TEXT_MARGIN)
        self.removed_label = Gtk.Label(xalign=0, wrap=True, margin_start=self.TEXT_MARGIN, no_show_all=True)
        # One below the other, with the Proton version to the right of them, see set_narrow()
        self.texts = Gtk.Grid(column_spacing=8, valign=Gtk.Align.CENTER)
        self.lines = (
            title,
            executable,
            add_classes(self.error_label, "small", "bad"),
            add_classes(self.removed_label, "small", "caution"),
        )
        for index, line in enumerate(self.lines):
            line.set_hexpand(True)
            self.texts.attach(line, 0, index, 1, 1)
        self.texts.attach(self._build_proton(), 1, 0, 1, len(self.lines))
        self.texts.set_tooltip_text(str(game.directory))
        box.pack_start(self.texts, True, True, 0)

        self.check = add_classes(Gtk.CheckButton(active=not self.is_installed, valign=Gtk.Align.CENTER), "pick")
        self.check.set_can_focus(False)  # the row has the focus, and the space bar selects it
        self.check.connect("toggled", lambda _check: (self.update(), on_changed()))
        box.pack_end(self._build_mark(), False, False, 0)
        self.status = add_classes(Gtk.Label(xalign=1, no_show_all=True), "small")
        box.pack_end(self.status, False, False, 0)
        self.add(box)
        self.show_all()
        self.update()

    # --- Building blocks ---

    def _build_picture(self) -> Gtk.Widget:
        self.letter = add_classes(Gtk.Label(label=presentation.initial(self.game.name)), "letter")
        self.icon = Gtk.Image()
        self.picture = Gtk.Stack(valign=Gtk.Align.CENTER)
        self.picture.add_named(self.letter, "letter")
        self.picture.add_named(self.icon, "icon")
        return add_classes(self.picture, "picture")

    def _build_title(self) -> Gtk.Widget:
        """The game's name, which can be changed until the game is in Lutris."""
        self.title = add_classes(Gtk.Label(label=self.game.name, xalign=0, ellipsize=Pango.EllipsizeMode.END), "name")
        self.name_entry = add_classes(Gtk.Entry(width_chars=16, max_width_chars=36), "name")
        self.name_entry.connect("activate", lambda _entry: (self.finish_renaming(True), self.grab_focus()))
        self.name_entry.connect("focus-out-event", lambda _entry, _event: self.finish_renaming(True))
        self.name_entry.connect("key-press-event", self._on_name_key_pressed)
        self.title_stack = Gtk.Stack(hhomogeneous=False)
        self.title_stack.add_named(self.title, "label")
        self.title_stack.add_named(self.name_entry, "entry")

        self.rename_button = add_classes(icon_button("document-edit-symbolic"), "rename")
        self.rename_button.set_tooltip_text(t("rename"))
        self.rename_button.set_no_show_all(True)
        self.rename_button.get_image().show()
        self.rename_button.connect("clicked", lambda _button: self.start_renaming())

        box = Gtk.Box(spacing=4, margin_start=self.TEXT_MARGIN)
        box.pack_start(self.title_stack, False, True, 0)
        box.pack_start(self.rename_button, False, False, 0)
        return box

    def _build_executable(self) -> Gtk.Widget:
        """The executable the game runs, as a button if there are others to choose from."""
        # Not necessarily the first of the executables found, as another one may have been chosen
        installed = self.installed_executable
        paths = [installed] if installed else [exe.path for exe in self.game.executables]
        self.executable_names = [str(path.relative_to(self.game.directory)) for path in paths]
        self.executable_label = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE)
        self.executable_label.set_margin_start(self.TEXT_MARGIN)
        self.executable_stack = Gtk.Stack(hhomogeneous=False)
        self.executable_stack.add_named(add_classes(self.executable_label, "executable"), "label")
        self.dropdown: Dropdown | None = None
        if len(paths) > 1:
            self.dropdown = Dropdown(
                {str(index): name for index, name in enumerate(self.executable_names)},
                "0",
                on_selected=lambda _choice: (self.update(), self.load_icon()),
            )
            self.dropdown.set_halign(Gtk.Align.START)
            self.dropdown.set_tooltip_text(t("executable_tooltip"))
            self.executable_stack.add_named(add_classes(self.dropdown, "executable"), "dropdown")
        return self.executable_stack

    def _build_proton(self) -> Gtk.Widget:
        """The game's Proton version, as a button to choose another one until the game is added."""
        self.proton_dropdown = Dropdown({}, on_selected=self._on_proton_selected)
        self.proton_dropdown.label.set_max_width_chars(self.PROTON_WIDTH)
        self.proton_label = Gtk.Label(ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=self.PROTON_WIDTH)
        self.proton_stack = Gtk.Stack(hhomogeneous=False, valign=Gtk.Align.CENTER, no_show_all=True)
        for name, widget in (("dropdown", self.proton_dropdown), ("label", self.proton_label)):
            widget.set_halign(Gtk.Align.END)
            widget.show_all()
            self.proton_stack.add_named(add_classes(widget, "proton"), name)
        return self.proton_stack

    def set_narrow(self, narrow: bool) -> None:
        """In a narrow window, the Proton version is next to the executable only, as the game's name
        needs all of the width."""
        if narrow == self.narrow:
            return
        self.narrow = narrow
        set_class(self, "narrow", narrow)
        for line in (self.lines[0], *self.lines[2:]):
            self.texts.child_set_property(line, "width", 2 if narrow else 1)
        self.texts.child_set_property(self.proton_stack, "top-attach", 1 if narrow else 0)
        self.texts.child_set_property(self.proton_stack, "height", 1 if narrow else len(self.lines))
        self.update()

    def _build_mark(self) -> Gtk.Widget:
        self.mark = Gtk.Stack(valign=Gtk.Align.CENTER)
        self.mark.add_named(Gtk.Box(), "nothing")
        self.mark.add_named(self.check, "check")
        waiting = Gtk.Box(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.mark.add_named(add_classes(waiting, "waiting"), "waiting")
        self.spinner = Gtk.Spinner(width_request=22, height_request=22)
        self.spinner.set_halign(Gtk.Align.CENTER)
        self.mark.add_named(self.spinner, "adding")
        for name, icon, style in (
            ("added", "object-select-symbolic", "good"),
            ("failed", "dialog-warning-symbolic", "bad"),
        ):
            self.mark.add_named(add_classes(Gtk.Image(icon_name=icon, pixel_size=18), style), name)
        return self.mark

    # --- What the row shows ---

    def update(self) -> None:
        """Show the state the row is in."""
        selectable = not self.locked and not self.added
        selected = self.check.get_active()
        self.set_activatable(selectable)
        set_class(self, "selectable", selectable)
        set_class(self, "failed", bool(self.error))
        in_progress = self.added or self.adding or self.waiting or bool(self.error)
        set_class(self, "unselected", not selected and not in_progress)

        if self.added:
            mark = "added"
        elif self.adding:
            mark = "adding"
        elif self.waiting:
            mark = "waiting"
        elif self.locked:
            mark = "failed" if self.error else "nothing"
        else:
            mark = "check"
        self.mark.set_visible_child_name(mark)
        self.spinner.set_property("active", self.adding)

        if self.adding:
            status = t("game_installing")
        elif self.added:
            status = t("game_updated") if self.installed_executable else t("game_installed")
        else:
            status = ""
        self.status.set_text(status)
        # Without a text as well, so that the Proton versions of all games line up. In a narrow
        # window, the mark next to it has to do.
        self.status.set_visible(self.has_status and not self.narrow)
        set_class(self.status, "good", self.added)
        set_class(self.status, "dim", self.adding)

        can_choose = self.dropdown is not None and selectable
        self.executable_stack.set_visible_child_name("dropdown" if can_choose else "label")
        note = self._note(selected or in_progress)
        self.executable_label.set_text(note or self.executable_names[self._executable_index])
        self.executable_label.set_tooltip_text(self.details or None)
        set_class(self.executable_label, "caution", bool(self.missing))
        self.rename_button.set_visible(
            selectable and not self.is_installed and self.title_stack.get_visible_child_name() == "label"
        )

        self._update_proton(selectable, selected or in_progress)
        self.error_label.set_text(t("game_failed", error=self.error) if self.error else "")
        self.error_label.set_tooltip_text(self.error_details or None)
        self.error_label.set_visible(bool(self.error))

    def _note(self, chosen: bool) -> str:
        """What is worth more than the executable's name, if anything is."""
        if self.missing:
            return t("shortcuts_missing") if self.missing == "shortcuts" else t("icon_missing")
        if self.installed_executable and chosen:
            return self.proton.update_text(self.added)
        return ""

    # --- Its Proton version ---

    def refresh_proton(self, versions: list, default: object, short_labels: dict[str, str]) -> None:
        """Go by the versions there are now, unless the game was added: it keeps showing what it got."""
        if self.added:
            return
        self.proton.refresh(versions, default, short_labels)
        self.proton_dropdown.set_choices(self.proton.choices(), None)
        self.update()

    def reset_proton(self) -> None:
        if not self.added:
            self.proton.choose("")
            self.update()

    def _on_proton_selected(self, name: str) -> None:
        self.proton.choose(name)
        if self.installed_executable:
            self.check.set_active(True)  # or the choice would come to nothing
        self.update()
        self.on_changed()

    def _update_proton(self, selectable: bool, chosen: bool) -> None:
        text = self.proton.text(chosen)
        self.proton_stack.set_visible(bool(self.proton.default))
        self.proton_stack.set_visible_child_name("dropdown" if selectable else "label")
        # A game that stays as it is in Lutris has none of the choices
        stays = self.proton.in_lutris and not chosen
        self.proton_dropdown.show_choice(None if stays else self.proton.choice, text or t("proton"))
        self.proton_dropdown.set_tooltip_text(t("proton_of_game", name=text) if text else None)
        self.proton_label.set_text(text)
        # The executable next to it in a narrow window is shortened instead, as its name matters less
        whole = len(text) <= self.PROTON_WIDTH
        for label in (self.proton_dropdown.label, self.proton_label):
            label.set_ellipsize(Pango.EllipsizeMode.NONE if whole else Pango.EllipsizeMode.MIDDLE)
        for widget in (self.proton_dropdown, self.proton_label):
            set_class(widget, "different", self.proton.is_different and not stays)
        self.removed_label.set_text(t("proton_removed", name=self.proton.removed) if self.proton.removed else "")
        self.removed_label.set_visible(bool(self.proton.removed))

    def load_icon(self) -> None:
        """Show the icon of the game, or of the executable chosen, once it has been read."""
        game, path = self.game, self.executable_path

        def on_done(data: bytes | None, _error: Exception | None) -> None:
            if self.get_parent() and path == self.executable_path:  # not scanned or chosen again meanwhile
                self.show_icon(data)

        run_async(lambda: icons.game_icon(game, path), on_done)

    def show_icon(self, data: bytes | None) -> None:
        shown = bool(data) and show_picture(self.icon, lambda scale: self._read_icon(data, scale))
        self.picture.set_visible_child_name("icon" if shown else "letter")

    def _read_icon(self, data: bytes, scale: int) -> GdkPixbuf.Pixbuf | None:
        def on_size_prepared(loader: GdkPixbuf.PixbufLoader, width: int, height: int) -> None:
            size = self.ICON_SIZE if min(width, height) >= self.ICON_SIZE else self.SMALL_ICON_SIZE
            loader.set_size(size * scale, size * scale)

        try:
            loader = GdkPixbuf.PixbufLoader()
            loader.connect("size-prepared", on_size_prepared)
            loader.write(data)
            loader.close()
            return loader.get_pixbuf()
        except GLib.Error:
            return None

    # --- Changing the name ---

    @property
    def renaming(self) -> bool:
        return self.title_stack.get_visible_child_name() == "entry"

    def start_renaming(self) -> None:
        self.name_entry.set_text(self.game.name)
        self.title_stack.set_visible_child_name("entry")
        self.rename_button.hide()
        self.name_entry.grab_focus()

    def finish_renaming(self, keep: bool) -> bool:
        """Returns False, so that signals this is connected to go on."""
        if not self.renaming:
            return False  # already done, e.g. by Enter before the entry lost the focus
        if keep:
            self.game = replace(self.game, name=presentation.game_name(self.name_entry.get_text(), self.game.name))
            self.title.set_text(self.game.name)
            self.letter.set_text(presentation.initial(self.game.name))
        self.title_stack.set_visible_child_name("label")
        self.renamed_at = GLib.get_monotonic_time()
        self.update()
        return False

    def _on_name_key_pressed(self, _entry: Gtk.Entry, event: Gdk.EventKey) -> bool:
        if event.keyval == Gdk.KEY_Escape:
            self.finish_renaming(False)
            self.grab_focus()
            return True  # or the window would handle it as well
        return False

    # --- Adding the game ---

    def toggle(self) -> None:
        self.check.set_active(not self.check.get_active())

    def lock(self, locked: bool) -> None:
        """While games are added, the row can't be changed. Unlocking it ends the waiting, too."""
        self.locked = locked
        self.has_status = True
        self.waiting = locked and self.check.get_active()
        if self.waiting:
            self.error = self.error_details = self.proton.removed = ""
        self.update()

    def mark_adding(self) -> None:
        self.waiting, self.adding = False, True
        self.update()

    def mark_installed(self, missing: str = "", details: str = "") -> None:
        """'missing' is "icon" or "shortcuts" if the game was added without them, and 'details' says why."""
        self.waiting = self.adding = False
        self.is_installed = self.added = True
        self.missing, self.details = missing, details
        self.error = self.error_details = ""
        self.check.set_active(False)
        self.update()

    def mark_failed(self, error: str, details: str) -> None:
        """The game is no longer selected, but can be, e.g. with another executable."""
        self.waiting = self.adding = False
        self.error, self.error_details = error, details
        self.check.set_active(False)
        self.update()

    # --- For when the window is rebuilt ---

    def state(self) -> RowState:
        return RowState(
            self.game,
            self.installed_executable,
            self.proton,
            self.check.get_active(),
            self.has_status,
            self.dropdown.active_id if self.dropdown else None,
            self.added,
            self.missing,
            self.details,
            self.error,
            self.error_details,
        )

    def restore(self, state: RowState) -> None:
        """Show what the row with this state showed. The game, the executable it runs in Lutris
        and its Proton version are given to __init__."""
        self.has_status = state.has_status
        if self.dropdown and state.executable_choice is not None:
            self.dropdown.select(state.executable_choice)
        if state.added:
            self.mark_installed(state.missing, state.details)
        elif state.error:
            self.mark_failed(state.error, state.error_details)
        self.check.set_active(state.selected)

    @property
    def _executable_index(self) -> int:
        return int(self.dropdown.active_id) if self.dropdown else 0

    @property
    def executable(self) -> Executable:
        return self.game.executables[self._executable_index]

    @property
    def executable_path(self) -> Path:
        """What the game runs, or would run once added."""
        return self.installed_executable or self.executable.path
