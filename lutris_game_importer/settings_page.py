"""The page with the settings. Changes are saved right away."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango  # noqa: E402

from . import APP_NAME, PROJECT_URL, __version__, i18n  # noqa: E402
from .i18n import t  # noqa: E402
from .settings import Settings  # noqa: E402
from .widgets import Dropdown, choose_folder  # noqa: E402


class SettingsPage(Gtk.ScrolledWindow):
    """Calls on_language_changed and on_proton_changed for what matters to the rest of the window."""

    def __init__(
        self,
        settings: Settings,
        backend,
        on_language_changed: Callable[[], None],
        on_proton_changed: Callable[[], None],
    ) -> None:
        super().__init__(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.settings = settings
        self.backend = backend
        self.on_language_changed = on_language_changed
        self.on_proton_changed = on_proton_changed

        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin=16)
        self.add(self.content)

        general = self._add_section(t("section_general"))
        self.language_dropdown = Dropdown(
            i18n.available_languages(), i18n.current_language(), self._on_language_selected
        )
        self._add_row(general, t("language"), self.language_dropdown)

        games = self._add_section(t("section_games"))
        self.proton_dropdown = Dropdown(*self._proton_choices(), self._on_proton_selected)
        self._add_row(games, t("proton"), self.proton_dropdown, t("proton_details"))
        self.prefixes_button = Gtk.Button(label=t("change"), valign=Gtk.Align.CENTER)
        self.prefixes_button.connect("clicked", self._on_prefixes_clicked)
        self.prefixes_label = self._add_row(
            games, t("prefixes_folder"), self.prefixes_button, self.settings.prefixes_folder
        )
        self.prefixes_label.set_tooltip_text(t("prefixes_folder_details"))
        self.artwork_switch = self._create_switch("download_artwork")
        self._add_row(games, t("download_artwork"), self.artwork_switch, t("download_artwork_details"))

        shortcuts = self._add_section(t("section_shortcuts"))
        self.desktop_switch = self._create_switch("desktop_shortcuts")
        self._add_row(shortcuts, t("desktop_shortcuts"), self.desktop_switch)
        self.menu_switch = self._create_switch("menu_shortcuts")
        self._add_row(shortcuts, t("menu_shortcuts"), self.menu_switch)

        about = self._add_section(t("section_about"))
        link = Gtk.LinkButton(uri=PROJECT_URL, label="GitHub", valign=Gtk.Align.CENTER)
        self._add_row(about, f"{APP_NAME} {__version__}", link, t("about_details"))

    # --- Building blocks ---

    def _add_section(self, title: str) -> Gtk.ListBox:
        label = Gtk.Label(xalign=0, margin_top=10 if self.content.get_children() else 0)
        label.set_markup(f"<b>{GLib.markup_escape_text(title)}</b>")
        self.content.pack_start(label, False, False, 0)
        rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        rows.set_header_func(lambda row, before: row.set_header(Gtk.Separator() if before else None))
        frame = Gtk.Frame()
        frame.add(rows)
        self.content.pack_start(frame, False, False, 0)
        return rows

    @staticmethod
    def _add_row(section: Gtk.ListBox, title: str, widget: Gtk.Widget, details: str = "") -> Gtk.Label:
        """Add a setting and return the label with its details."""
        box = Gtk.Box(spacing=12, margin=10)
        labels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER)
        labels.pack_start(Gtk.Label(label=title, xalign=0, wrap=True), False, False, 0)
        details_label = Gtk.Label(label=details, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR)
        details_label.get_style_context().add_class("dim-label")
        if details:
            labels.pack_start(details_label, False, False, 0)
        box.pack_start(labels, True, True, 0)
        box.pack_end(widget, False, False, 0)
        row = Gtk.ListBoxRow(activatable=False)
        row.add(box)
        section.add(row)
        return details_label

    def _create_switch(self, setting: str) -> Gtk.Switch:
        switch = Gtk.Switch(active=getattr(self.settings, setting), valign=Gtk.Align.CENTER)

        def on_changed(_switch: Gtk.Switch, _property) -> None:
            setattr(self.settings, setting, switch.get_active())
            self.settings.save()

        switch.connect("notify::active", on_changed)
        return switch

    # --- Settings ---

    def _on_language_selected(self, language: str) -> None:
        self.settings.language = language
        self.settings.save()
        self.on_language_changed()

    def _proton_choices(self) -> tuple[dict[str, str], str]:
        """Return the labels of the Proton versions and the one to select."""
        versions = self.backend.list_proton_versions()
        latest = self.backend.find_proton("")
        # Without a build, e.g. if its version file says none, the name tells which one it is
        choices = {"": t("proton_latest", build=latest.build or latest.name) if latest else t("proton_latest_missing")}
        choices |= {version.name: version.label for version in versions}
        # A version that was removed is replaced by the latest Proton-CachyOS
        return choices, self.settings.proton if self.settings.proton in choices else ""

    def _on_proton_selected(self, name: str) -> None:
        self.settings.proton = name
        self.settings.save()
        self.on_proton_changed()

    def _on_prefixes_clicked(self, _button: Gtk.Button) -> None:
        folder = choose_folder(self.get_toplevel(), t("prefixes_folder"), Path(self.settings.prefixes_folder))
        if folder:
            self.settings.prefixes_folder = str(folder)
            self.settings.save()
            self.prefixes_label.set_text(str(folder))
