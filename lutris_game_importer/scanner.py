"""Find installed Windows games below a folder. Knows nothing about Lutris or GTK."""

from __future__ import annotations

import gzip
import json
import math
import os
import re
import shlex
import struct
import zlib
from collections.abc import Iterator
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

try:
    import tomllib
except ImportError:  # Python older than 3.11
    tomllib = None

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

# Wine's and Proton's own folders in drive_c, and those of store launchers installed there.
# Only skipped when the folder chosen is a Wine prefix: elsewhere a library may well have
# e.g. a folder called "Windows" for Windows games.
WINE_DIRS = {
    "windows", "users", "programdata", "internet explorer", "windows media player", "windows nt", "common files",
    "steam", "gog galaxy",
}  # fmt: skip

# Executables that are never the game.
JUNK_EXE = re.compile(
    r"^(unins|uninst|(auto)?setup|install|vc_?redist|dxsetup|dxwebsetup|dotnet|ndp\d|oalinst|physx|touchup$|cleanup$"
    r"|easyanticheat|eac(_|$|launcher)|battleye|be_?service|ue\d?prereq|cef(sharp|process|_|$)|qtwebengine|7za?$|unrar$"
    r"|pythonw?$|ffmpeg|ffprobe|galaxy|epicgameslauncher|epiconlineservices|epicwebhelper|steamcmd|notification_helper"
    r"|createdump|dowser$)"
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

# Where the Epic Games Launcher lists the games it installed, inside the drive_c of its Wine prefix.
EGL_MANIFESTS = "ProgramData/Epic/EpicGamesLauncher/Data/Manifests"
EPIC_MANIFEST_MAGIC = 0x44BEC00C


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
    store: str = ""  # "gog", "epic" or "itch" if the store's own records were found


def find_games(source: str | os.PathLike[str]) -> list[GameCandidate]:
    """Return the games installed in 'source', which may be a folder of games or one game's folder."""
    root = Path(source).expanduser().resolve()
    games: list[GameCandidate] = []
    legendary = read_legendary_games()
    drive_c = _drive_c(root)
    if drive_c:
        # A Wine prefix, e.g. that of a store's launcher. Its games are in 'Program Files' or
        # in folders of their own such as 'GOG Games', next to Wine's own.
        visited = {root, drive_c.resolve()}
        for folder in _subdirs(drive_c):
            name = folder.name.lower()
            if name.startswith("program files"):
                _collect_library(folder, 1, games, visited, legendary, skip=WINE_DIRS)
            elif name not in WINE_DIRS | JUNK_DIRS:
                _collect_games(folder, 1, games, visited, legendary)
    else:
        _collect_games(root, 0, games, set(), legendary)
    return sorted(games, key=lambda game: game.name.casefold())


def _drive_c(root: Path) -> Path | None:
    """The drive_c of the Wine prefix that 'root' is, or is the drive_c of."""
    if root.name.lower() == "drive_c" and root.is_dir():
        return root
    return root / "drive_c" if _is_wine_prefix(root) else None


def _collect_games(
    directory: Path, depth: int, games: list[GameCandidate], visited: set[Path], legendary: dict[str, dict]
) -> None:
    real_path = directory.resolve()
    if real_path in visited or _is_wine_prefix(directory):
        return
    visited.add(real_path)

    if not (depth == 0 and _is_library(directory, legendary)):
        game = detect_game(directory, legendary)
        if game:
            games.append(game)
            return

    _collect_library(directory, depth, games, visited, legendary)


def _collect_library(
    directory: Path,
    depth: int,
    games: list[GameCandidate],
    visited: set[Path],
    legendary: dict[str, dict],
    skip: set[str] | frozenset[str] = frozenset(),
) -> None:
    """Look for games in the folders of 'directory', which isn't a game itself."""
    visited.add(directory.resolve())
    if depth < MAX_GAME_DEPTH:
        for child in _subdirs(directory):
            if child.name.lower() not in JUNK_DIRS | skip:
                _collect_games(child, depth + 1, games, visited, legendary)


def detect_game(directory: Path, legendary: dict[str, dict] | None = None) -> GameCandidate | None:
    """Return the game whose top folder is 'directory', or None if it isn't a game's folder. The name
    and executables come from the store's records if there are any, and are guessed otherwise.
    'legendary' is what read_legendary_games() returns, which is read again if it isn't given."""
    if legendary is None:
        legendary = read_legendary_games()
    store_game = _read_gog_game(directory) or _read_epic_game(directory, legendary) or _read_itch_game(directory)
    if not store_game and not _has_game_layout(directory):
        return None

    game = store_game or GameCandidate(clean_name(directory.name), directory)
    known = {executable.path for executable in game.executables}
    game.executables += [Executable(path) for path in _rank_executables(directory, game.name) if path not in known]
    return game if game.executables else None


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
            name = _title(info.get("name")) or clean_name(directory.name)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue  # damaged file; the folder may still be recognized by its layout
        if executables:
            return GameCandidate(name, directory, executables, gog_id, "gog")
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


# --- Epic ----------------------------------------------------------------------


def legendary_installed_files() -> list[Path]:
    """Where Legendary, and Heroic which uses it, list the Epic games they installed."""
    home = Path.home()
    config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    folders = [
        config / "legendary",
        config / "heroic/legendaryConfig/legendary",
        home / ".var/app/com.heroicgameslauncher.hgl/config/heroic/legendaryConfig/legendary",  # Flatpak
    ]
    if os.environ.get("LEGENDARY_CONFIG_PATH"):
        folders.insert(0, Path(os.environ["LEGENDARY_CONFIG_PATH"]))
    return [folder / "installed.json" for folder in folders]


def read_legendary_games() -> dict[str, dict]:
    """Map the real paths of the Windows games that Legendary or Heroic installed to what they know
    about them. DLC is left out: it's installed into its game's folder."""
    games: dict[str, dict] = {}
    for path in legendary_installed_files():
        try:
            records = list(json.loads(path.read_text(encoding="utf-8")).values())
        except (OSError, ValueError, AttributeError):
            continue
        for record in records:
            if not isinstance(record, dict) or record.get("is_dlc") or not isinstance(record.get("install_path"), str):
                continue
            if str(record.get("platform") or "Windows").lower().startswith("win"):
                games.setdefault(os.path.realpath(record["install_path"]), record)
    return games


def _read_epic_game(directory: Path, legendary: dict[str, dict]) -> GameCandidate | None:
    """Read what Legendary or Heroic recorded about an Epic game, and what the Epic Games Launcher
    keeps in the '.egstore' folder of every game it installs and in its own list of games."""
    record = legendary.get(os.path.realpath(directory))
    egstore = directory / ".egstore"
    if not record and not egstore.is_dir():
        return None

    names: list[str] = []
    executables: list[Executable | None] = []
    if record:
        names.append(_title(record.get("title")))
        executables.append(_store_executable(directory, record.get("executable"), record.get("launch_parameters")))
    if egstore.is_dir():
        files = [Path(entry.path) for entry in _entries(egstore) if entry.is_file()]
        guids = {path.stem.lower() for path in files if path.suffix.lower() in (".manifest", ".mancpn")}
        for item in _read_egl_items(directory, guids):
            names.append(_title(item.get("DisplayName")))
            executables.append(_store_executable(directory, item.get("LaunchExecutable"), item.get("LaunchCommand")))
        # The game's own manifest is the largest; those of its DLC usually don't say how to start anything.
        for path in sorted(files, key=_file_size, reverse=True):
            if path.suffix.lower() == ".manifest":
                try:
                    executables.append(_store_executable(directory, *read_epic_manifest(path.read_bytes())))
                except (OSError, ValueError, IndexError, struct.error, zlib.error):
                    pass  # damaged file

    unique: dict[Path, Executable] = {}
    for executable in filter(None, executables):
        unique.setdefault(executable.path, executable)
    name = next(filter(None, names), "") or clean_name(directory.name)
    return GameCandidate(name, directory, list(unique.values()), store="epic")


def _read_egl_items(directory: Path, guids: set[str]) -> list[dict]:
    """Return the Epic Games Launcher's records of the installs whose files are in '.egstore', if the
    game is in the same Wine prefix as the launcher."""
    drive_c = next((parent for parent in directory.parents if parent.name.lower() == "drive_c"), None)
    folder = drive_c and resolve_windows_path(drive_c, EGL_MANIFESTS)
    items = []
    for entry in _entries(folder) if folder else []:
        if not entry.name.lower().endswith(".item"):
            continue
        try:
            item = json.loads(Path(entry.path).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if not isinstance(item, dict) or str(item.get("InstallationGuid") or "").lower() not in guids:
            continue
        main_game = item.get("MainGameAppName")  # empty or missing for a base game in some records
        if item.get("bIsIncompleteInstall") or (main_game and main_game != item.get("AppName")):
            continue  # unfinished, or DLC
        items.append(item)
    return items


def read_epic_manifest(data: bytes) -> tuple[str, str]:
    """Return the executable and arguments that start a game from its Epic manifest, which is JSON
    for some old games and a zlib-compressed binary file for all others."""
    if data[:1] == b"{":
        manifest = json.loads(data)
        return str(manifest.get("LaunchExeString") or ""), str(manifest.get("LaunchCommand") or "")

    magic, header_size = struct.unpack_from("<2I", data)
    if magic != EPIC_MANIFEST_MAGIC:
        raise ValueError("not an Epic manifest")
    stored_as = data[36]  # after the magic, three sizes and a SHA-1 hash
    body = data[header_size:]
    if stored_as & 1:
        body = zlib.decompressobj().decompress(body, 1 << 16)  # what we need is at the start

    # The metadata: its size, data version, feature level, is-file-data flag, app id and then strings.
    offset = 14
    _, offset = _read_fstring(body, offset)  # app name
    _, offset = _read_fstring(body, offset)  # build version
    launch_exe, offset = _read_fstring(body, offset)
    launch_command, _ = _read_fstring(body, offset)
    return launch_exe, launch_command


def _read_fstring(data: bytes, offset: int) -> tuple[str, int]:
    """Read a string as Unreal Engine stores it: its length with a null terminator, then the text,
    in UTF-16 if the length is negative. Return the string and the offset after it."""
    (length,) = struct.unpack_from("<i", data, offset)
    offset += 4
    if length < 0:
        end = offset - 2 * length
        return data[offset : end - 2].decode("utf-16-le"), end
    end = offset + length
    return data[offset : max(end - 1, offset)].decode("utf-8"), end


# --- itch.io -------------------------------------------------------------------


def _read_itch_game(directory: Path) -> GameCandidate | None:
    """Read the receipt that the itch app keeps in '.itch' in the top folder of every game it installs,
    and the '.itch.toml' file in which developers can say how to start their game."""
    receipt = _read_itch_receipt(directory)
    executables = _read_itch_actions(directory)
    if receipt is None and not executables:
        return None
    game = receipt.get("game") if receipt else None
    name = _title(game.get("title")) if isinstance(game, dict) else ""
    return GameCandidate(name or clean_name(directory.name), directory, executables, store="itch")


def _read_itch_receipt(directory: Path) -> dict | None:
    try:
        with gzip.open(directory / ".itch" / "receipt.json.gz", "rt", encoding="utf-8") as file:
            receipt = json.load(file)
    except (OSError, EOFError, ValueError):
        return None
    return receipt if isinstance(receipt, dict) else None


def _read_itch_actions(directory: Path) -> list[Executable]:
    """Return the Windows executables of the actions in '.itch.toml', the one called "play" first.
    Other actions can be web pages, documents or programs for other systems."""
    if tomllib is None:
        return []
    try:
        actions = tomllib.loads((directory / ".itch.toml").read_text(encoding="utf-8")).get("actions")
    except (OSError, ValueError):
        return []
    if not isinstance(actions, list):
        return []
    actions = [action for action in actions if isinstance(action, dict)]
    actions = [action for action in actions if str(action.get("platform") or "windows").lower() == "windows"]
    actions.sort(key=lambda action: action.get("name") != "play")
    executables = []
    for action in actions:
        args = action.get("args")
        executable = _store_executable(directory, action.get("path"))
        if executable:
            executable.args = shlex.join(map(str, args)) if isinstance(args, list) else ""
            executables.append(executable)
    return executables


def _store_executable(directory: Path, windows_path: object, arguments: object = "") -> Executable | None:
    """Return the executable that a store's records give, with the arguments for it in a Windows command line."""
    path = resolve_windows_path(directory, str(windows_path or ""))
    if not path or not path.is_file() or path.suffix.lower() != ".exe":
        return None
    return Executable(path, windows_args_to_posix(str(arguments or "")))


def _has_store_records(directory: Path, legendary: dict[str, dict]) -> bool:
    return bool(
        _gog_info_files(directory)
        or (directory / ".egstore").is_dir()
        or (directory / ".itch").is_dir()
        or (directory / ".itch.toml").is_file()
        or os.path.realpath(directory) in legendary
    )


# --- Games from anywhere else --------------------------------------------------


def _has_game_layout(directory: Path) -> bool:
    """True if there are game executables in this folder or where games commonly put them,
    such as 'bin/x64', or '<project>/Binaries/Win64' for Unreal Engine."""
    if _game_exes(directory):
        return True
    for child in _subdirs(directory):
        child_name = child.name.lower()
        # A linked folder may lead back up, e.g. bin/game -> .., and round in circles
        if child_name in LAYOUT_DIRS and not child.is_symlink() and _has_game_layout(child):
            return True
        if child_name not in JUNK_DIRS:
            binaries = resolve_windows_path(child, "Binaries")
            if binaries and any(_game_exes(platform_dir) for platform_dir in _subdirs(binaries)):
                return True
    return False


def _is_library(directory: Path, legendary: dict[str, dict]) -> bool:
    """True if the source folder holds several games, even if a stray .exe lies next to them."""
    if _has_store_records(directory, legendary):
        return False
    if any((directory / f"{exe.stem}_Data").is_dir() for exe in _game_exes(directory)):
        return False  # a Unity game
    games = 0
    for child in _subdirs(directory):
        if _has_store_records(child, legendary):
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
    return [Path(entry.path) for entry in _entries(directory) if not entry.name.startswith(".") and _is_dir(entry)]


def _game_exes(directory: Path) -> list[Path]:
    paths = [Path(entry.path) for entry in _entries(directory) if _is_file(entry)]
    return [path for path in paths if path.suffix.lower() == ".exe" and not JUNK_EXE.search(path.stem)]


# A link that can't be followed, e.g. one in a loop of links, is left out rather than stopping the scan
def _is_dir(entry: os.DirEntry[str]) -> bool:
    try:
        return entry.is_dir()
    except OSError:
        return False


def _is_file(entry: os.DirEntry[str]) -> bool:
    try:
        return entry.is_file()
    except OSError:
        return False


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


def _title(text: object) -> str:
    """A store's name of a game, without trademark signs."""
    return _squeeze(re.sub("[™®©]", "", str(text or "")))


def _file_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0
