"""Helpers for both pages of the window."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from pathlib import Path

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango  # noqa: E402

from . import system  # noqa: E402
from .i18n import t  # noqa: E402

logger = logging.getLogger(__name__)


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


def add_classes(widget: Gtk.Widget, *classes: str) -> Gtk.Widget:
    """Add style classes, see style.py, and return the widget."""
    for name in classes:
        widget.get_style_context().add_class(name)
    return widget


def set_class(widget: Gtk.Widget, name: str, wanted: bool) -> None:
    style = widget.get_style_context()
    if wanted:
        style.add_class(name)
    else:
        style.remove_class(name)


def text_button(label: str, *classes: str) -> Gtk.Button:
    return add_classes(Gtk.Button(label=label, valign=Gtk.Align.CENTER), *classes)


def icon_button(icon: str | Path) -> Gtk.Button:
    """A button with an icon of the desktop, given by its name, or one from a file."""
    if isinstance(icon, Path):
        image = Gtk.Image(gicon=Gio.FileIcon.new(Gio.File.new_for_path(str(icon))), pixel_size=16)
    else:
        image = Gtk.Image(icon_name=icon, pixel_size=16)
    return add_classes(Gtk.Button(image=image, valign=Gtk.Align.CENTER), "icon-button")


def show_picture(image: Gtk.Image, read: Callable[[int], GdkPixbuf.Pixbuf | None]) -> bool:
    """Show what read(scale) returns for the scale of the screen, and return whether there is
    a picture."""
    scale = image.get_scale_factor()
    pixbuf = read(scale)
    if pixbuf and scale > 1:
        try:
            # Sharp on a HiDPI screen, if PyGObject can pass cairo's surfaces
            image.set_from_surface(Gdk.cairo_surface_create_from_pixbuf(pixbuf, scale, None))
            return True
        except TypeError:
            pixbuf = read(1)
    if pixbuf:
        image.set_from_pixbuf(pixbuf)
    return bool(pixbuf)


class Clamp(Gtk.Bin):
    """Keeps its contents in the middle of a wide window, no wider than they are easy to read."""

    def __init__(self, max_width: int) -> None:
        super().__init__()
        self.max_width = max_width

    def do_get_preferred_height_for_width(self, width: int) -> tuple[int, int]:
        child = self.get_child()
        return child.get_preferred_height_for_width(min(width, self.max_width)) if child else (0, 0)

    def do_size_allocate(self, allocation: Gdk.Rectangle) -> None:
        self.set_allocation(allocation)
        child = self.get_child()
        if child and child.get_visible():
            inner = Gdk.Rectangle()
            inner.width = min(allocation.width, self.max_width)
            inner.height = allocation.height
            inner.x = allocation.x + (allocation.width - inner.width) // 2
            inner.y = allocation.y
            child.size_allocate(inner)


class Dropdown(Gtk.MenuButton):
    """A button that opens a list of choices.

    Gtk.ComboBox opens a menu instead, which tends to be too small for its choices at first
    and hides them behind scroll buttons. It also changes its choice when the mouse wheel is
    used to scroll the page."""

    MAX_LIST_HEIGHT = 320

    def __init__(
        self,
        choices: dict[str, str],
        active_id: str | None = None,
        on_selected: Callable[[str], None] | None = None,
        short_labels: dict[str, str] | None = None,
        title: str | None = None,
        upwards: bool = False,
        footer: Gtk.Widget | None = None,
    ) -> None:
        """'choices' maps the ID of each choice to its label in the list. The button shows that
        of the active one, or what 'short_labels' has for it, or always the 'title'. 'footer'
        is shown below the list."""
        super().__init__(valign=Gtk.Align.CENTER)
        self.on_selected = on_selected
        self.title = title

        box = Gtk.Box(spacing=6)
        self.label = Gtk.Label(xalign=0)
        box.pack_start(self.label, True, True, 0)
        if title is None:
            self.label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            self.label.set_max_width_chars(44)
            arrow = "pan-up-symbolic" if upwards else "pan-down-symbolic"
            box.pack_end(Gtk.Image(icon_name=arrow, pixel_size=12), False, False, 0)
        self.add(box)

        self.list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.list_box.connect("row-activated", self._on_row_activated)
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
        contents = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        contents.add(scroller)
        if footer:
            contents.add(footer)
        contents.show()
        popover = Gtk.Popover(position=Gtk.PositionType.TOP if upwards else Gtk.PositionType.BOTTOM)
        popover.add(contents)
        popover.connect("map", lambda _popover: self._focus_active_row())
        popover.connect("hide", lambda _popover: self.grab_focus())  # to go on from here with the keyboard
        self.set_popover(popover)
        self.set_choices(choices, active_id, short_labels)

    def set_choices(
        self, choices: dict[str, str], active_id: str | None, short_labels: dict[str, str] | None = None
    ) -> None:
        """Offer other choices, without calling on_selected."""
        self.choices = choices
        self.active_id = active_id
        self.short_labels = short_labels or {}
        self.check_marks: dict[str, Gtk.Image] = {}
        for row in self.list_box.get_children():
            row.destroy()
        self._update()

    def do_toggled(self) -> None:
        # The list is only filled once it is opened, as there can be a dropdown for each of many games
        if self.get_active() and not self.check_marks:
            for choice_id, label in self.choices.items():
                self.list_box.add(self._create_row(choice_id, label))
            self.list_box.show_all()
            self._update()
        Gtk.MenuButton.do_toggled(self)

    def show_choice(self, active_id: str | None, title: str | None = None) -> None:
        """Show that this is chosen, or nothing, without calling on_selected."""
        self.active_id, self.title = active_id, title
        self._update()

    def _create_row(self, choice_id: str, label: str) -> Gtk.ListBoxRow:
        box = Gtk.Box(spacing=12, margin=8, margin_start=10, margin_end=10)
        text = Gtk.Label(label=label, xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=64)
        box.pack_start(text, True, True, 0)
        self.check_marks[choice_id] = Gtk.Image(icon_name="object-select-symbolic", pixel_size=16)
        box.pack_end(self.check_marks[choice_id], False, False, 0)
        row = Gtk.ListBoxRow()
        row.add(box)
        return row

    def _update(self) -> None:
        text = self.choices.get(self.active_id, "")
        self.label.set_text(self.title or self.short_labels.get(self.active_id) or text)
        for choice_id, check_mark in self.check_marks.items():
            check_mark.set_opacity(choice_id == self.active_id)

    def _focus_active_row(self) -> None:
        index = list(self.choices).index(self.active_id) if self.active_id in self.choices else 0
        row = self.list_box.get_row_at_index(index)
        if row:
            row.grab_focus()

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
    if not (accepted and filename):
        return None
    return usable_folder(parent, Path(filename))


def usable_folder(parent: Gtk.Window, folder: Path) -> Path | None:
    """The folder, chosen or dropped on a window, or None after telling the user how to give
    Lutris' Flatpak access to it."""
    if not system.is_portal_path(folder):
        return folder
    # Lutris' Flatpak has no access to the folder, so the desktop lent it through the
    # document portal. Games and prefixes there would break once that ends.
    host_folder = _host_path(folder) or Path("/path/to/folder")
    message = Gtk.MessageDialog(
        transient_for=parent, modal=True, message_type=Gtk.MessageType.ERROR,
        buttons=Gtk.ButtonsType.CLOSE, text=t("folder_not_shared"),
    )  # fmt: skip
    message.format_secondary_text(t("folder_not_shared_details", command=system.share_folder_command(host_folder)))
    message.run()
    message.destroy()
    return None


def _host_path(path: Path) -> Path | None:
    """Where a path from the document portal is outside the Flatpak, if the portal says."""
    parts = path.parts
    index = parts.index("doc") + 1  # /run/user/<uid>/doc/<id>/<name>/...
    if len(parts) <= index:
        return None
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        reply = bus.call_sync(
            "org.freedesktop.portal.Documents", "/org/freedesktop/portal/documents",
            "org.freedesktop.portal.Documents", "GetHostPaths", GLib.Variant("(as)", ([parts[index]],)),
            GLib.VariantType("(a{say})"), Gio.DBusCallFlags.NONE, 1000,
        )  # fmt: skip
        host = reply.unpack()[0].get(parts[index])
    except GLib.Error:
        return None
    if not host:
        return None
    # The document is the chosen folder itself, below which the rest of the path lies
    return Path(bytes(host).rstrip(b"\0").decode("utf-8", "surrogateescape"), *parts[index + 2 :])
