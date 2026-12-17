"""What the window shows in each situation. Knows nothing about GTK, so that it can be tested."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlparse

from .i18n import t
from .scanner import LAYOUT_DIRS

# Kinds of message, from good to bad news
INFO = "info"
WARNING = "warning"
ERROR = "error"


@dataclass
class Summary:
    """What to tell the user once the games are added."""

    kind: str
    text: str


# What the Install button does
INSTALL = "install"
CHOOSE_PROTON = "choose_proton"
STOP = "stop"


@dataclass
class InstallButton:
    label: str
    action: str | None  # None if it can't be clicked


def install_button(
    selected: int, has_proton: bool, installing: bool = False, stopping: bool = False
) -> InstallButton:
    """Say how many games will be added, or what is missing before any can be. While games
    are added, the button stops after the current one."""
    if installing:
        return InstallButton(t("stopping"), None) if stopping else InstallButton(t("stop"), STOP)
    if not has_proton:
        return InstallButton(t("choose_proton"), CHOOSE_PROTON)
    if selected == 0:
        return InstallButton(t("install"), None)
    if selected == 1:
        return InstallButton(t("install_one"), INSTALL)
    return InstallButton(t("install_many", count=selected), INSTALL)


def folder_from_uris(uris: list[str]) -> Path | None:
    """The folder that was dropped on the window, or the game folder of a file that was. Only
    local files count, as the games have to be on this computer."""
    for uri in uris:
        parsed = urlparse(uri)
        if parsed.scheme != "file" or parsed.netloc not in ("", "localhost"):
            continue
        path = Path(unquote(parsed.path))
        if path.is_file():
            path = path.parent
            # e.g. the game's folder rather than its bin/x64 for an executable in there
            while path.name.lower() in LAYOUT_DIRS and path.parent != path:
                path = path.parent
        if path.is_dir():
            return path
    return None


def game_name(text: str, current: str) -> str:
    """The name typed for a game, tidied up, or the current one if nothing was typed."""
    return " ".join(text.split()) or current


def install_summary(
    added: int, failed: int, desktop_shortcuts: bool, lutris_running: bool, stopped: int = 0, incomplete: int = 0
) -> Summary:
    """'stopped' counts the games that weren't added because the user stopped, and 'incomplete'
    those of the games added whose icon or shortcuts couldn't be created."""
    parts = [t("installed_count", count=added)] if added else []
    if added > incomplete and desktop_shortcuts:
        parts.append(t("shortcuts_on_desktop"))
    if incomplete:
        parts.append(t("incomplete_count", count=incomplete))
    if failed:
        parts.append(t("failed_count", count=failed))
    if stopped:
        parts.append(t("stopped_count", count=stopped))
    if added and lutris_running:
        parts.append(t("restart_lutris"))
    if failed and not added:
        kind = ERROR
    elif failed or stopped or incomplete:
        kind = WARNING
    else:
        kind = INFO
    return Summary(kind, " ".join(parts))
