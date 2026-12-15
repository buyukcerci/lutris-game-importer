"""What the window shows in each situation. Knows nothing about GTK, so that it can be tested."""

from __future__ import annotations

from dataclasses import dataclass

from .i18n import t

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


@dataclass
class InstallButton:
    label: str
    action: str | None  # None if it can't be clicked


def install_button(selected: int, has_proton: bool) -> InstallButton:
    """Say how many games will be added, or what is missing before any can be."""
    if not has_proton:
        return InstallButton(t("choose_proton"), CHOOSE_PROTON)
    if selected == 0:
        return InstallButton(t("install"), None)
    if selected == 1:
        return InstallButton(t("install_one"), INSTALL)
    return InstallButton(t("install_many", count=selected), INSTALL)


def game_name(text: str, current: str) -> str:
    """The name typed for a game, tidied up, or the current one if nothing was typed."""
    return " ".join(text.split()) or current


def install_summary(added: int, failed: int, desktop_shortcuts: bool, lutris_running: bool) -> Summary:
    parts = [t("installed_count", count=added)] if added else []
    if added and desktop_shortcuts:
        parts.append(t("shortcuts_on_desktop"))
    if failed:
        parts.append(t("failed_count", count=failed))
    if added and lutris_running:
        parts.append(t("restart_lutris"))
    if failed:
        kind = WARNING if added else ERROR
    else:
        kind = INFO
    return Summary(kind, " ".join(parts))
