"""What the window shows in each situation. Knows nothing about GTK, so that it can be tested."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlparse

from .i18n import t
from .scanner import LAYOUT_DIRS

# What the bar at the bottom of the window offers
INSTALL = "install"
PROGRESS = "progress"
RESULT = "result"
NO_PROTON = "no_proton"


def bottom_bar(selected: int, has_proton: bool, installing: bool = False, has_result: bool = False) -> str:
    """Once games were added, what to do next is shown until other games are selected."""
    if installing:
        return PROGRESS
    if has_result and not selected:
        return RESULT
    return INSTALL if has_proton else NO_PROTON


def install_label(selected: int) -> str:
    """Say how many games will be added."""
    if selected == 0:
        return t("install")
    return t("install_one") if selected == 1 else t("install_many", count=selected)


def found_title(count: int) -> str:
    return t("found_one") if count == 1 else t("found_many", count=count)


def selection_text(selected: int, new: int, different: int = 0) -> str:
    """Below the title: how many of the games found are selected. 'new' counts those that
    aren't in Lutris yet, and 'different' those selected that don't get the default Proton version."""
    if selected == 0:
        return t("selected_none") if new else t("all_in_lutris")
    text = t("selected_one") if selected == 1 else t("selected_many", count=selected)
    return f"{text} · " + t("proton_different", count=different) if different else text


def short_proton_labels(versions: list, latest) -> dict[str, str]:
    """What a button calls each Proton version, by name. Builds of the same version, e.g. for
    other processors, go by their name instead, except for the latest Proton-CachyOS."""
    labels = {version.name: version.short_label for version in versions}
    if latest:
        for name, label in labels.items():
            if label == latest.short_label and name != latest.name:
                labels[name] = name
    return labels


def proton_choices(versions: list, latest, wanted: str) -> tuple[dict[str, str], str, dict[str, str]]:
    """The Proton versions to choose from, by name, with the latest Proton-CachyOS under an
    empty name; the one that is chosen; and what a button calls each. 'latest' is None if
    there is no Proton-CachyOS."""
    # Without a build, e.g. if its version file says none, the name tells which one it is
    choices = {"": t("proton_latest", build=latest.build or latest.name) if latest else t("proton_latest_missing")}
    choices |= {version.name: version.label for version in versions}
    short_labels = short_proton_labels(versions, latest)
    if latest:
        short_labels[""] = latest.short_label
    # A version that was removed is replaced by the latest Proton-CachyOS
    return choices, wanted if wanted in choices else "", short_labels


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


def initial(name: str) -> str:
    """The letter that stands for a game without an icon."""
    return next((character.upper() for character in name if character.isalnum()), "?")


def error_text(error: Exception) -> str:
    """Why a game couldn't be added, in words: without the number that errors of the system
    start with, and the path they end with."""
    if isinstance(error, OSError) and error.strerror:
        return error.strerror
    return str(error) or type(error).__name__


@dataclass
class Result:
    """What came of adding games."""

    added: int
    failed: int = 0
    stopped: int = 0  # not added because the user stopped
    incomplete: int = 0  # of those added, without their icon or shortcuts
    desktop_shortcuts: bool = False
    lutris_running: bool = False


@dataclass
class Summary:
    """What to tell the user once the games are added."""

    title: str
    text: str


def install_summary(result: Result) -> Summary:
    if result.added == 0:
        title = t("installed_none")
    elif result.added == 1:
        title = t("installed_one")
    else:
        title = t("installed_many", count=result.added)
    parts = []
    if result.added > result.incomplete and result.desktop_shortcuts:
        parts.append(t("shortcuts_on_desktop"))
    if result.incomplete:
        parts.append(t("incomplete_count", count=result.incomplete))
    if result.failed:
        parts.append(t("failed_count", count=result.failed))
    if result.stopped:
        parts.append(t("stopped_count", count=result.stopped))
    if result.added and result.lutris_running:
        parts.append(t("restart_lutris"))
    return Summary(title, " ".join(parts))
