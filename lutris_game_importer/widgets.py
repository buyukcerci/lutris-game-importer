"""Helpers for both pages of the window."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Pango  # noqa: E402

from .i18n import t  # noqa: E402


class Dropdown(Gtk.MenuButton):
    """A button that opens a list of choices below it.

    Gtk.ComboBox opens a menu instead, which tends to be too small for its choices at first
    and hides them behind scroll buttons. It also changes its choice when the mouse wheel is
    used to scroll the page."""

    MAX_LIST_HEIGHT = 320

    def __init__(
        self,
        choices: dict[str, str],
        active_id: str,
        on_selected: Callable[[str], None] | None = None,
        max_width_chars: int = 44,
    ) -> None:
        """'choices' maps the ID of each choice to its label."""
        super().__init__(valign=Gtk.Align.CENTER)
        self.choices = choices
        self.active_id = active_id
        self.on_selected = on_selected

        box = Gtk.Box(spacing=8)
        self.label = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=max_width_chars)
        box.pack_start(self.label, True, True, 0)
        box.pack_end(Gtk.Image.new_from_icon_name("pan-down-symbolic", Gtk.IconSize.BUTTON), False, False, 0)
        self.add(box)

        self.list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.list_box.connect("row-activated", self._on_row_activated)
        self.check_marks: dict[str, Gtk.Image] = {}
        for choice_id, label in choices.items():
            self.list_box.add(self._create_row(choice_id, label))

        # Takes the height of its contents, and gets a scroll bar only beyond the maximum
        scroller = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            propagate_natural_height=True,
            propagate_natural_width=True,
            max_content_height=self.MAX_LIST_HEIGHT,
            overlay_scrolling=False,  # show that there is more
        )
        scroller.add(self.list_box)
        scroller.show_all()
        popover = Gtk.Popover(position=Gtk.PositionType.BOTTOM)
        popover.add(scroller)
        popover.connect("map", lambda _popover: self._focus_active_row())
        self.set_popover(popover)
        self._update()

    def _create_row(self, choice_id: str, label: str) -> Gtk.ListBoxRow:
        box = Gtk.Box(spacing=12, margin=8)
        text = Gtk.Label(label=label, xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=64)
        box.pack_start(text, True, True, 0)
        self.check_marks[choice_id] = Gtk.Image.new_from_icon_name("object-select-symbolic", Gtk.IconSize.BUTTON)
        box.pack_end(self.check_marks[choice_id], False, False, 0)
        row = Gtk.ListBoxRow()
        row.add(box)
        return row

    def _update(self) -> None:
        text = self.choices[self.active_id]
        self.label.set_text(text)
        # Reserve the space, or a long label next to the button would squeeze this one
        self.label.set_width_chars(min(len(text), self.label.get_max_width_chars()))
        for choice_id, check_mark in self.check_marks.items():
            check_mark.set_opacity(choice_id == self.active_id)

    def _focus_active_row(self) -> None:
        self.list_box.get_row_at_index(list(self.choices).index(self.active_id)).grab_focus()

    def _on_row_activated(self, _list_box: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        self.get_popover().popdown()
        self.select(list(self.choices)[row.get_index()])

    def select(self, choice_id: str) -> None:
        if choice_id == self.active_id:
            return
        self.active_id = choice_id
        self._update()
        if self.on_selected:
            self.on_selected(choice_id)


def choose_folder(parent: Gtk.Window, title: str, start: Path) -> Path | None:
    """Ask for a folder with the desktop's own dialog."""
    dialog = Gtk.FileChooserNative.new(title, parent, Gtk.FileChooserAction.SELECT_FOLDER, t("choose"), t("cancel"))
    # A folder that doesn't exist yet can't be opened, but maybe one above it
    start = next((folder for folder in (start, *start.parents) if folder.is_dir()), Path.home())
    dialog.set_current_folder(str(start))
    accepted = dialog.run() == Gtk.ResponseType.ACCEPT
    filename = dialog.get_filename()
    dialog.destroy()
    return Path(filename) if accepted and filename else None
