"""The page with the settings. Changes are saved right away."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Pango  # noqa: E402

from . import APP_NAME, PROJECT_URL, __version__, i18n, presentation  # noqa: E402
from .i18n import t  # noqa: E402
from .settings import Settings  # noqa: E402
from .widgets import Clamp, Dropdown, add_classes, choose_folder, text_button  # noqa: E402


class SettingsPage(Gtk.ScrolledWindow):
    """Calls on_language_changed and on_proton_changed for what matters to the rest of the window."""

    MAX_WIDTH = 600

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

        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin=20, margin_top=10)
        clamp = Clamp(self.MAX_WIDTH)
        clamp.add(self.content)
        self.add(clamp)

        games = self._add_section(t("section_games"))
        self.proton_dropdown = Dropdown({}, on_selected=self._on_proton_selected)
        self.show_proton()
        self._add_row(games, t("proton"), self.proton_dropdown, t("proton_details"))
        self.prefixes_button = text_button(t("change"), "link")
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

        general = self._add_section(t("section_general"))
        self.language_dropdown = Dropdown(
            i18n.available_languages(), i18n.current_language(), self._on_language_selected
        )
        self._add_row(general, t("language"), self.language_dropdown)

        about = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, margin_top=16)
        text = Gtk.Label(label=f"{APP_NAME} {__version__} · " + t("about_details"), wrap=True)
        text.set_justify(Gtk.Justification.CENTER)
        about.add(add_classes(text, "small", "dim"))
        link = Gtk.LinkButton(uri=PROJECT_URL, label="GitHub", halign=Gtk.Align.CENTER)
        about.add(add_classes(link, "flat-button"))
        self.content.pack_start(about, False, False, 0)

    # --- Building blocks ---

    def _add_section(self, title: str) -> Gtk.Box:
        label = Gtk.Label(label=title, xalign=0, margin_start=8, margin_top=14 if self.content.get_children() else 0)
        self.content.pack_start(add_classes(label, "small", "dim", "strong"), False, False, 0)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.content.pack_start(add_classes(card, "card"), False, False, 0)
        return card

    @staticmethod
    def _add_row(section: Gtk.Box, title: str, widget: Gtk.Widget, details: str = "") -> Gtk.Label:
        """Add a setting and return the label with its details."""
        row = Gtk.Box(spacing=14, margin=10, margin_start=16)
        labels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1, valign=Gtk.Align.CENTER)
        labels.pack_start(Gtk.Label(label=title, xalign=0, wrap=True), False, False, 0)
        details_label = Gtk.Label(label=details, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR)
        add_classes(details_label, "small", "dim")
        if details:
            labels.pack_start(details_label, False, False, 0)
        row.pack_start(labels, True, True, 0)
        if not isinstance(widget, Gtk.Switch):
            add_classes(widget, "flat-button")
        row.pack_end(widget, False, False, 0)
        row.set_size_request(-1, 38)
        section.add(row)
        return details_label

    def _create_switch(self, setting: str) -> Gtk.Switch:
        switch = Gtk.Switch(active=getattr(self.settings, setting), valign=Gtk.Align.CENTER, margin_end=6)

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

    def show_proton(self) -> None:
        """Offer the Proton versions there are, and show the one that is chosen."""
        choices, chosen, short_labels = presentation.proton_choices(
            self.backend.list_proton_versions(), self.backend.find_proton(""), self.settings.proton
        )
        self.proton_dropdown.set_choices(choices, chosen, short_labels)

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
