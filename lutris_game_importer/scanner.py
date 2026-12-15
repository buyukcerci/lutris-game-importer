"""Find installed Windows games below a folder. Knows nothing about Lutris or GTK."""

from __future__ import annotations

import json
import math
import os
import re
import shlex
from collections.abc import Iterator
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

# How deep below the source folder a game folder may be, and how deep inside a
# game folder its executable may be.
MAX_GAME_DEPTH = 4
MAX_EXE_DEPTH = 5

# Folders that only hold installers, runtimes and other things that aren't the game.
JUNK_DIRS = {
    "_commonredist", "commonredist", "_redist", "__redist", "redist", "redistributable", "redistributables",
    "directx", "dotnet", "vcredist", "prereqs", "prerequisites", "support", "__support", "_installer", "__installer",
    "installer", "installers", "easyanticheat", "battleye", "crashreporter", "crashreportclient", "tools", "sdk",
    "engine", "monobleedingedge", "__macosx", "$recycle.bin",
}  # fmt: skip

# Folders that are part of a game's layout, so never a game's own folder.
LAYOUT_DIRS = {
    "bin", "bin32", "bin64", "binaries", "win32", "win64", "winnt", "x64", "x86", "x86_64", "exe", "game", "app",
    "release", "retail", "shipping", "system", "system32", "program", "build", "windows", "windowsnoeditor",
    "wingdk", "dx11", "dx12",
}  # fmt: skip

# Executables that are never the game.
JUNK_EXE = re.compile(
    r"^(unins|uninst|(auto)?setup|install|vc_?redist|dxsetup|dxwebsetup|dotnet|ndp\d|oalinst|physx|touchup$|cleanup$"
    r"|easyanticheat|eac(_|$|launcher)|battleye|be_?service|ue\d?prereq|cef(sharp|process|_|$)|qtwebengine|7za?$|unrar$"
    r"|pythonw?$|ffmpeg|ffprobe|galaxy|epicwebhelper|steamcmd|notification_helper|createdump|dowser$)"
    r"|crash_?(handler|report|send|pad|dump|client|upload)|(bug|error)_?report|send_?dmp|redist|webhelper|subprocess",
    re.IGNORECASE,
)

# Executables that belong to a game but usually aren't how it should be started.
UNLIKELY_WORDS = (
    "launcher", "config", "settings", "editor", "server", "dedicated", "benchmark", "tool", "modkit", "updater",
    "patcher", "update", "language", "register", "readme",
)  # fmt: skip

# Extras that come with a game. These can be programs of their own, in folders of their own.
EXTRAS = re.compile(r"soundtrack|art[ _-]?book|wallpaper|(?<![a-z])ost(?![a-z])", re.IGNORECASE)


@dataclass
class Executable:
    """One way to start a game."""

    path: Path
    args: str = ""
    working_dir: Path | None = None


@dataclass
class GameCandidate:
    """A game folder, with the executables that could start it, best first."""

    name: str
    directory: Path
    executables: list[Executable] = field(default_factory=list)
    gog_id: str = ""


def find_games(source: str | os.PathLike[str]) -> list[GameCandidate]:
    """Return the games installed in 'source', which may be a folder of games or one game's folder."""
    root = Path(source).expanduser().resolve()
    games: list[GameCandidate] = []
    _collect_games(root, 0, games, set())
    return sorted(games, key=lambda game: game.name.casefold())


def _collect_games(directory: Path, depth: int, games: list[GameCandidate], visited: set[Path]) -> None:
    real_path = directory.resolve()
    if real_path in visited or _is_wine_prefix(directory):
        return
    visited.add(real_path)

    if not (depth == 0 and _is_library(directory)):
        game = detect_game(directory)
        if game:
            games.append(game)
            return

    if depth < MAX_GAME_DEPTH:
        for child in _subdirs(directory):
            if child.name.lower() not in JUNK_DIRS:
                _collect_games(child, depth + 1, games, visited)


def detect_game(directory: Path) -> GameCandidate | None:
    """Return the game whose top folder is 'directory', or None if it isn't a game's folder."""
    gog_game = _read_gog_game(directory)
    if not gog_game and not _has_game_layout(directory):
        return None

    name = gog_game.name if gog_game else clean_name(directory.name)
    executables = gog_game.executables if gog_game else []
    known = {executable.path for executable in executables}
    scanned = [Executable(path) for path in _rank_executables(directory, name) if path not in known]
    executables = [*executables, *scanned]
    if not executables:
        return None
    return GameCandidate(name, directory, executables, gog_game.gog_id if gog_game else "")


def clean_name(folder_name: str) -> str:
    """Turn a folder name into a presentable game title."""
    name = folder_name.replace("_", " ")
    if " " not in name:
        name = name.replace("-", " ")
    name = re.sub(r"\s*[\[(](gog|windows|win|pc|x64|v?\d+(\.\d+)+)[^\])]*[\])]", "", name, flags=re.IGNORECASE)
    name = re.sub(r"\s+v\d+(\.\d+)+\w*$", "", name, flags=re.IGNORECASE)
    return _squeeze(name) or folder_name


def windows_args_to_posix(arguments: str) -> str:
    """Requote a Windows command line for Lutris, which splits arguments like a POSIX
    shell does and would otherwise swallow the backslashes of Windows paths."""
    args = []
    for match in re.finditer(r'(?:[^\s"]|"[^"]*"?)+', arguments):
        args.append(match.group().replace('"', ""))
    return shlex.join(args)


# --- GOG ---------------------------------------------------------------------


def _read_gog_game(directory: Path) -> GameCandidate | None:
    """Read the goggame-<id>.info file that every GOG game has in its top folder. Each
    installed DLC has one as well, but with no way to start it or another root game."""
    for info_path in _gog_info_files(directory):
        try:
            info = json.loads(info_path.read_text(encoding="utf-8-sig"))
            gog_id = str(info["gameId"])
            if str(info.get("rootGameId") or gog_id) != gog_id:
                continue
            tasks = [task for task in info.get("playTasks") or [] if task.get("type") == "FileTask"]
            tasks = [task for task in tasks if task.get("category", "game") in ("game", "launcher")]
            tasks.sort(key=lambda task: not task.get("isPrimary"))
            executables = [exe for exe in (_read_gog_task(directory, task) for task in tasks) if exe]
            name = _squeeze(re.sub("[™®©]", "", str(info.get("name") or ""))) or clean_name(directory.name)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue  # damaged file; the folder may still be recognized by its layout
        if executables:
            return GameCandidate(name, directory, executables, gog_id)
    return None


def _read_gog_task(directory: Path, task: dict) -> Executable | None:
    path = resolve_windows_path(directory, task.get("path") or "")
    if not path or not path.is_file() or path.suffix.lower() != ".exe":
        return None
    working_dir = resolve_windows_path(directory, task.get("workingDir") or "")
    if working_dir == path.parent:
        working_dir = None  # this is what Lutris uses anyway
    return Executable(path, windows_args_to_posix(task.get("arguments") or ""), working_dir)


def resolve_windows_path(directory: Path, windows_path: str) -> Path | None:
    """Find a relative Windows path below 'directory', ignoring case as Windows does.
    Returns None if it doesn't exist or lies outside of the directory."""
    if not windows_path.strip():
        return None
    current = directory
    for part in windows_path.replace("\\", "/").split("/"):
        if part in ("", "."):
            continue
        if part == ".." or ":" in part:
            return None
        if not (current / part).exists():
            matches = [entry for entry in _entries(current) if entry.name.lower() == part.lower()]
            if not matches:
                return None
            part = matches[0].name
        current = current / part
    return current


def _gog_info_files(directory: Path) -> list[Path]:
    return [
        Path(entry.path)
        for entry in _entries(directory)
        if entry.name.lower().startswith("goggame-") and entry.name.lower().endswith(".info")
    ]


# --- Games from anywhere else --------------------------------------------------


def _has_game_layout(directory: Path) -> bool:
    """True if there are game executables in this folder or where games commonly put them,
    such as 'bin/x64', or '<project>/Binaries/Win64' for Unreal Engine."""
    if _game_exes(directory):
        return True
    for child in _subdirs(directory):
        child_name = child.name.lower()
        if child_name in LAYOUT_DIRS and _has_game_layout(child):
            return True
        if child_name not in JUNK_DIRS:
            binaries = resolve_windows_path(child, "Binaries")
            if binaries and any(_game_exes(platform_dir) for platform_dir in _subdirs(binaries)):
                return True
    return False


def _is_library(directory: Path) -> bool:
    """True if the source folder holds several games, even if a stray .exe lies next to them."""
    if _gog_info_files(directory):
        return False
    if any((directory / f"{exe.stem}_Data").is_dir() for exe in _game_exes(directory)):
        return False  # a Unity game
    games = 0
    for child in _subdirs(directory):
        if _gog_info_files(child):
            return True
        if child.name.lower() not in JUNK_DIRS | LAYOUT_DIRS and _game_exes(child):
            games += 1
    return games >= 2


def _rank_executables(directory: Path, name: str) -> list[Path]:
    """Return all executables that might be the game, the most likely one first."""
    exes = list(_walk_exes(directory, 0))
    names = {directory.name, name}
    return sorted(exes, key=lambda exe: (-_score(exe, directory, names), str(exe).lower()))


def _score(exe: Path, directory: Path, names: set[str]) -> float:
    stem = exe.stem.lower()
    parents = [part.lower() for part in exe.relative_to(directory).parts[:-1]]
    score = -6.0 * len(parents)

    # A name like the game's. Suffixes such as '-Win64-Shipping' say nothing about that.
    title = _normalize(re.sub(r"[-_ ]?(win(32|64|gdk)|shipping|x64|x86|64bit|dx1[12]|vulkan)", "", stem))
    score += max(_similarity(title, name) for name in names)

    if (exe.parent / f"{exe.stem}_Data").is_dir():
        score += 50  # Unity
    # "Server.exe" is unlikely to be the game, unless the game is called "Server Tycoon"
    if any(word in stem and not any(word in name.lower() for name in names) for word in UNLIKELY_WORDS):
        score -= 40
    if EXTRAS.search(str(exe.relative_to(directory).with_suffix(""))) and not any(map(EXTRAS.search, names)):
        score -= 100
    if any(part in ("x86", "win32", "bin32") for part in parents) or stem.endswith(("32", "x86")):
        score -= 8  # prefer the 64-bit build if there are both
    try:
        score += 4 * math.log10(max(exe.stat().st_size, 1))
    except OSError:
        pass
    return score


def _similarity(title: str, name: str) -> float:
    """Rate from 0 to 60 how much an executable's name resembles the game's."""
    target = _normalize(name)
    if not title or not target:
        return 0
    score = 40 * SequenceMatcher(None, title, target).ratio()
    initials = "".join(word[0] for word in re.findall(r"[a-z]+|\d+", name.lower()))
    if title == target or (len(title) > 3 and (title in target or target in title)):
        score += 20
    elif len(initials) > 1 and title == initials:
        score += 30
    return score


# --- File system helpers -------------------------------------------------------


def _entries(directory: Path) -> list[os.DirEntry[str]]:
    try:
        with os.scandir(directory) as entries:
            return sorted(entries, key=lambda entry: entry.name.lower())
    except OSError:
        return []  # unreadable folders are treated as empty


def _subdirs(directory: Path) -> list[Path]:
    return [Path(entry.path) for entry in _entries(directory) if not entry.name.startswith(".") and entry.is_dir()]


def _game_exes(directory: Path) -> list[Path]:
    paths = [Path(entry.path) for entry in _entries(directory) if entry.is_file()]
    return [path for path in paths if path.suffix.lower() == ".exe" and not JUNK_EXE.search(path.stem)]


def _walk_exes(directory: Path, depth: int) -> Iterator[Path]:
    yield from _game_exes(directory)
    if depth < MAX_EXE_DEPTH:
        for child in _subdirs(directory):
            if child.name.lower() not in JUNK_DIRS and not child.is_symlink():
                yield from _walk_exes(child, depth + 1)


def _is_wine_prefix(directory: Path) -> bool:
    return (directory / "drive_c").is_dir()


def _normalize(text: str) -> str:
    return re.sub(r"[\W_]+", "", text.lower())


def _squeeze(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()
