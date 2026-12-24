"""The look of the window: its own colors and shapes, the same with every GTK theme."""

from __future__ import annotations

from pathlib import Path

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
APP_ICON = ASSETS_DIR / "lutris-game-importer.svg"
SETTINGS_ICON = ASSETS_DIR / "settings-symbolic.svg"

# The class of the window, so that other windows, e.g. dialogs, keep the look of the theme
WINDOW_CLASS = "importer"

LIGHT = {
    "surface": "#fcfcfd",
    "card": "#f1f2f4",
    "popover": "#ffffff",
    "text": "#1d2026",
    "dim": "#5f6672",
    "line": "#e4e6ea",
    "outline": "#8e95a2",
    "hover": "rgba(0, 0, 0, 0.045)",
    "pressed": "rgba(0, 0, 0, 0.09)",
    "accent": "#c9420c",
    "on_accent": "#ffffff",
    "success": "#1b7f45",
    "warning": "#8a5a00",
    "error": "#bf2330",
}
DARK = {
    "surface": "#1e2024",
    "card": "#292c32",
    "popover": "#2d3037",
    "text": "#eff1f4",
    "dim": "#a5abb6",
    "line": "#33373e",
    "outline": "#7b8391",
    "hover": "rgba(255, 255, 255, 0.055)",
    "pressed": "rgba(255, 255, 255, 0.11)",
    "accent": "#ff8f45",
    "on_accent": "#2b1203",
    "success": "#5ccb8b",
    "warning": "#f0b849",
    "error": "#ff8a8f",
}

# Sizes of text are relative to the desktop's font, so that a bigger one makes all of it bigger.
# Themes style buttons, lists and the like in many ways, hence the resets.
CSS = """
window.importer {
    background: none;
    color: @importer_text;
    border-color: @theme_bg_color;  /* there's no border, but this way the window notices another theme */
}
window.importer decoration { border-radius: 12px; }
.importer headerbar {
    min-height: 52px;
    padding: 0 8px;
    border: none;
    border-radius: 12px 12px 0 0;
    box-shadow: none;
    background: @importer_surface;
    color: @importer_text;
}
.importer .page { background: @importer_surface; border-radius: 0 0 12px 12px; }
/* Without room for a shadow, or without transparency, the corners are square */
window.importer.maximized decoration, window.importer.fullscreen decoration,
window.importer.tiled decoration, window.importer.solid-csd decoration,
.importer.maximized headerbar, .importer.fullscreen headerbar,
.importer.tiled headerbar, .importer.solid-csd headerbar,
.importer.maximized .page, .importer.fullscreen .page,
.importer.tiled .page, .importer.solid-csd .page { border-radius: 0; }

.importer scrolledwindow, .importer viewport, .importer list, .importer row {
    border: none;
    box-shadow: none;
    background: none;
    color: inherit;
}
.importer scrolledwindow undershoot, .importer scrolledwindow overshoot { background: none; box-shadow: none; }
/* Drawn around what has the focus, once the keyboard is used */
.importer * {
    outline: 2px solid @importer_accent;
    outline-offset: -2px;
    -gtk-outline-radius: 8px;
}

/* Text */
.importer .title { font-size: 1.75em; font-weight: bold; }
.importer .strong { font-weight: 600; }
.importer .name { font-size: 1.1em; font-weight: 600; }
.importer .small { font-size: 0.95em; }
.importer .dim { color: @importer_dim; }
/* Not named success, warning and error, as themes give those a background */
.importer .good { color: @importer_success; }
.importer .caution { color: @importer_warning; }
.importer .bad { color: @importer_error; }
.importer .code {
    padding: 1px 5px;
    border-radius: 5px;
    background: @importer_card;
    font-family: monospace;
    font-size: 0.95em;
}

/* Buttons */
.importer button:not(.titlebutton) {
    min-width: 0;
    min-height: 0;
    padding: 0;
    border: none;
    border-radius: 8px;
    box-shadow: none;
    background: none;
    color: inherit;
    text-shadow: none;
    -gtk-icon-shadow: none;
}
.importer button.flat-button { min-height: 36px; padding: 0 10px; }
.importer button.icon-button { min-width: 36px; min-height: 36px; }
.importer button.flat-button:hover, .importer button.icon-button:hover,
.importer button.flat-button:checked { background: @importer_hover; }
.importer button.flat-button:active, .importer button.icon-button:active { background: @importer_pressed; }
.importer button.dim { color: @importer_dim; }
.importer button.link { color: @importer_accent; font-weight: 600; }
.importer button.main-button, .importer button.second-button {
    min-height: 44px;
    padding: 0 22px;
    border-radius: 11px;
    font-size: 1.1em;
    font-weight: 600;
}
.importer button.main-button {
    background: @importer_accent;
    color: @importer_on_accent;
    outline-color: @importer_on_accent;
    outline-offset: -5px;
}
.importer button.main-button:hover { background: shade(@importer_accent, 1.08); }
.importer button.main-button:active { background: shade(@importer_accent, 0.92); }
.importer button.second-button { background: @importer_card; }
.importer button.second-button:hover { background: shade(@importer_card, 0.96); }
.importer button.main-button:disabled, .importer button.second-button:disabled {
    background: @importer_card;
    color: @importer_dim;
}
.importer button:not(.titlebutton) label, .importer button:not(.titlebutton) image { color: inherit; }

/* The games */
.importer row { padding: 0; border-radius: 12px; -gtk-outline-radius: 12px; }
.importer row.selectable:hover { background: @importer_hover; }
.importer row.failed, .importer row.failed:hover { background: alpha(@importer_error, 0.08); }
.importer row.unselected .name { color: @importer_dim; font-weight: 500; }
.importer row.unselected .picture { opacity: 0.45; }
.importer .letter {
    min-width: 44px;
    min-height: 44px;
    border-radius: 11px;
    background: @importer_card;
    color: @importer_dim;
    font-size: 1.5em;
    font-weight: 600;
}
.importer .executable { min-height: 20px; color: @importer_dim; font-size: 0.95em; }
.importer button.executable { padding: 0 6px; border-radius: 6px; color: @importer_dim; }
.importer button.executable:hover, .importer button.executable:checked {
    background: @importer_pressed;
    color: @importer_text;
}
/* The Proton version of a game: only one that isn't the default stands out */
.importer .proton { color: @importer_dim; font-size: 0.95em; }
.importer button.proton { min-height: 28px; padding: 0 7px; border-radius: 7px; color: @importer_dim; }
.importer label.proton { padding: 0 7px; }
.importer row.narrow button.proton { min-height: 20px; border-radius: 6px; }
.importer button.proton:hover, .importer button.proton:checked { background: @importer_pressed; color: @importer_text; }
.importer .proton.different { color: @importer_text; font-weight: 600; }
.importer row.unselected .proton.different { color: @importer_dim; }
.importer button.rename { min-width: 24px; min-height: 22px; color: @importer_dim; opacity: 0; }
.importer row:hover button.rename, .importer button.rename:focus { opacity: 1; }
.importer button.rename:hover { background: @importer_pressed; color: @importer_text; }
.importer entry.name {
    min-height: 22px;
    padding: 0 6px;
    border: none;
    border-radius: 6px;
    box-shadow: inset 0 0 0 1px @importer_accent;
    background: @importer_surface;
    color: @importer_text;
}
.importer checkbutton.pick { padding: 0; }
.importer checkbutton.pick check {
    min-width: 24px;
    min-height: 24px;
    margin: 0;
    border: none;
    border-radius: 12px;
    box-shadow: inset 0 0 0 2px @importer_outline;
    background: none;
    color: transparent;
    -gtk-icon-source: none;
    -gtk-icon-shadow: none;
}
.importer checkbutton.pick check:checked {
    box-shadow: none;
    background: @importer_accent;
    color: @importer_on_accent;
    -gtk-icon-source: -gtk-icontheme("object-select-symbolic");
    -gtk-icon-transform: scale(0.65);
}
.importer .waiting { min-width: 6px; min-height: 6px; border-radius: 3px; background: @importer_outline; }
@keyframes importer-turn { to { -gtk-icon-transform: rotate(1turn); } }
.importer spinner { opacity: 1; color: @importer_accent; -gtk-icon-source: -gtk-recolor(url("%(spinner)s")); }
.importer spinner:checked { animation: importer-turn 1s linear infinite; }

/* Stand-ins for the games while the folder is scanned */
@keyframes importer-pulse { to { opacity: 0.45; } }
.importer .stand-in { animation: importer-pulse 1.4s ease-in-out infinite alternate; }
.importer .stand-in .line { border-radius: 6px; background: @importer_card; }
.importer .stand-in .picture { border-radius: 11px; background: @importer_card; }

/* The bar at the bottom */
.importer .bottom-bar { border-top: 1px solid @importer_line; }
.importer progressbar trough, .importer progressbar progress {
    min-height: 6px;
    border: none;
    border-radius: 3px;
    box-shadow: none;
    background: @importer_card;
}
.importer progressbar progress { background: @importer_accent; }

/* A message in place of the games */
.importer .round {
    min-width: 76px;
    min-height: 76px;
    border-radius: 38px;
    background: @importer_card;
    color: @importer_dim;
}

/* Settings */
.importer .card { border-radius: 14px; background: @importer_card; }
.importer switch {
    min-width: 42px;
    min-height: 24px;
    border: none;
    border-radius: 12px;
    box-shadow: none;
    background: @importer_outline;
    font-size: 0;
    color: transparent;
}
.importer switch:checked { background: @importer_accent; }
.importer switch slider {
    min-width: 18px;
    min-height: 18px;
    margin: 3px;
    border: none;
    border-radius: 9px;
    box-shadow: none;
    background: #ffffff;
}
.importer switch image { color: transparent; -gtk-icon-source: none; }

.importer popover.background {
    padding: 6px;
    border: 1px solid @importer_line;
    border-radius: 12px;
    background: @importer_popover;
    color: @importer_text;
}
.importer popover row { border-radius: 8px; -gtk-outline-radius: 8px; }
.importer popover row:hover { background: @importer_hover; }
.importer popover image { color: @importer_accent; }
"""


def is_dark(widget: Gtk.Widget) -> bool:
    """Whether the desktop's theme is a dark one. Its colors tell, as its name needn't: Plasma
    has Breeze for both, with the colors chosen in its settings."""
    found, color = widget.get_style_context().lookup_color("theme_bg_color")
    if not found:
        return Gtk.Settings.get_default().get_property("gtk-application-prefer-dark-theme")
    return 0.2126 * color.red + 0.7152 * color.green + 0.0722 * color.blue < 0.5


def css(dark: bool) -> str:
    colors = DARK if dark else LIGHT
    definitions = "".join(f"@define-color importer_{name} {value};\n" for name, value in colors.items())
    return definitions + CSS % {"spinner": (ASSETS_DIR / "spinner-symbolic.svg").as_uri()}


class Style:
    """Gives a window the look, in light or dark like the desktop, also when that changes."""

    def __init__(self, window: Gtk.Window) -> None:
        self.dark: bool | None = None
        self.provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), self.provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        window.get_style_context().add_class(WINDOW_CLASS)
        window.connect("style-updated", self.update)
        self.update(window)

    def update(self, window: Gtk.Window) -> None:
        dark = is_dark(window)
        if dark != self.dark:  # loading the style updates it as well
            self.dark = dark
            self.provider.load_from_data(css(dark).encode())
