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
