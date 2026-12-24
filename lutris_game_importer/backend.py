"""Add games to Lutris, using Lutris' own modules so that the result is the same as
with its 'Add locally installed game' dialog. With Lutris' Flatpak, the whole app runs
inside the Flatpak (see install.sh), so these are the Flatpak's modules and folders."""

from __future__ import annotations

import logging
import os
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")

# Lutris locates its data files relative to the first entry of sys.path, so it has to be
# the one that the 'lutris' command puts there. Nothing is imported from this folder.
_lutris_bin = os.path.dirname(os.path.realpath(shutil.which("lutris") or "/usr/bin/lutris"))
sys.path.insert(0, os.path.normpath(os.path.join(_lutris_bin, "../lib/lutris")))

from gi.repository import Gio, GLib  # noqa: E402
import lutris  # noqa: E402

# An old Lutris lacks some of these, e.g. Lutris 0.5.10 of Ubuntu 22.04 has no proton
# module. initialize() then says that it is too old, which the window explains.
try:
    from lutris import settings  # noqa: E402
    from lutris.config import LutrisConfig, make_game_config_id  # noqa: E402
    from lutris.database import games as games_db  # noqa: E402
    from lutris.database.schema import syncdb  # noqa: E402
    from lutris.game import Game  # noqa: E402
    from lutris.services.lutris import sync_media  # noqa: E402
    from lutris.startup import init_dirs  # noqa: E402
    from lutris.util import xdgshortcuts  # noqa: E402
    from lutris.util.resources import get_icon_path  # noqa: E402
    from lutris.util.strings import slugify  # noqa: E402
    from lutris.util.wine import proton  # noqa: E402
    from lutris.util.wine.wine import clear_wine_version_cache  # noqa: E402
except ImportError as _ex:
    _lutris_import_error: ImportError | None = _ex
else:
    _lutris_import_error = None
from PIL import Image  # noqa: E402

from . import system  # noqa: E402
from .i18n import t  # noqa: E402
from .scanner import Executable, GameCandidate  # noqa: E402
from .settings import Settings  # noqa: E402

logger = logging.getLogger(__name__)


class BackendError(Exception):
    """A problem to show to the user."""


class LutrisTooOld(BackendError):
    """The installed Lutris is older than MIN_LUTRIS_VERSION."""


@dataclass
class ProtonVersion:
    name: str  # as Lutris knows it
    build: str  # e.g. 11.0-20261015, or empty if the name says it all
    sort_key: tuple  # sorts newer versions of the same kind of Proton last

    @property
    def is_cachyos(self) -> bool:
        return "cachyos" in self.name.lower()

    @property
    def label(self) -> str:
        return f"{self.name} ({self.build})" if self.build else self.name

    @property
    def short_label(self) -> str:
        """For a button, where the package's name and the build's date would be too much."""
        if self.is_cachyos and self.build:
            return f"Proton-CachyOS {self.build.split('-')[0]}"
        return self.name


@dataclass
class ExistingGame:
    """A game that is in Lutris already."""

    id: str
    executable: Path
    proton: str = ""  # the name of its Proton version, if its config says


# What can be missing from a game that was added
ICON = "icon"
SHORTCUTS = "shortcuts"


@dataclass
class Installed:
    """A game that is in Lutris now. 'missing' is ICON or SHORTCUTS if that couldn't be
    created, and 'details' says why."""

    game: Game
    missing: str = ""
    details: str = ""


def initialize() -> None:
    """Create Lutris' folders and database if Lutris has never been started."""
    version = getattr(lutris, "__version__", "0")
    if not system.is_supported_lutris(version):
        raise LutrisTooOld(t("lutris_too_old", version=version))
    if _lutris_import_error:
        raise _lutris_import_error
    if not os.path.exists(settings.DB_PATH):
        init_dirs()
        syncdb()
    for directory in (settings.GAME_CONFIG_DIR, settings.ICON_PATH, settings.CACHE_DIR):
        os.makedirs(directory, exist_ok=True)


def list_proton_versions() -> list[ProtonVersion]:
    """Return the Proton versions that Lutris can use, in its own order."""
    clear_wine_version_cache()
    paths = proton.get_proton_versions()
    return [
        _read_proton_version(name, paths[name])
        for name in proton.list_proton_versions()
        if proton.get_proton_wine_files_dir(name)
    ]


def _read_proton_version(name: str, path: str) -> ProtonVersion:
    try:
        text = Path(path, "version").read_text(encoding="utf-8")
    except OSError:
        text = ""
    # Many builds are named after their date: "1792530497 cachyos-11.0-20261015-slr"
    match = re.search(r"(\d+(?:\.\d+)*)-(\d{8})", text) or re.search(r"(\d+(?:\.\d+)*)-(\d{8})", name)
    base, date = match.groups() if match else ("0", "0")
    # The package from the repositories has a fixed name, so games using it follow its updates
    is_package = name == "proton-cachyos-slr"
    sort_key = (int(date), [int(part) for part in base.split(".")], is_package)
    return ProtonVersion(name, f"{base}-{date}" if match else "", sort_key)


def find_proton(name: str) -> ProtonVersion | None:
    """Return the Proton version with this name. If there is none, or the name is empty,
    this is the latest Proton-CachyOS, or None without any."""
    versions = list_proton_versions()
    for version in versions:
        if version.name == name:
            return version
    return max((v for v in versions if v.is_cachyos), key=lambda v: v.sort_key, default=None)


def installed_executables() -> list[tuple[str, Path, str]]:
    """Return the ID, the real path of the executable and the name of the Proton version of each
    installed game in Lutris. The name is empty if the game's config doesn't have one.
    This reads the config file of every game, so a scan does it once for all games found."""
    executables = []
    for db_game in games_db.get_games(filters={"installed": 1}):
        if not db_game.get("configpath"):
            continue
        config = LutrisConfig(runner_slug=db_game["runner"], game_config_id=db_game["configpath"])
        exe = config.game_level.get("game", {}).get("exe")
        if not exe:
            continue
        exe_path = Path(db_game.get("directory") or "", exe).expanduser()
        if exe_path.is_absolute():
            wine_config = config.game_level.get("wine") if db_game["runner"] == "wine" else None
            version = (wine_config or {}).get("version") or ""
            executables.append((db_game["id"], exe_path.resolve(), str(version)))
    return executables


def find_existing_game(
    candidate: GameCandidate, executables: list[tuple[str, Path, str]] | None = None
) -> ExistingGame | None:
    """Return the installed game in Lutris that runs from the candidate's folder. 'executables'
    is what installed_executables() returns, which is read again if it isn't given."""
    directory = candidate.directory.resolve()
    if executables is None:
        executables = installed_executables()
    for game_id, exe_path, version in executables:
        if exe_path.is_relative_to(directory):
            return ExistingGame(game_id, candidate.directory / exe_path.relative_to(directory), version)
    return None


def install_game(
    candidate: GameCandidate, executable: Executable, proton_version: ProtonVersion, options: Settings
) -> Installed:
    """Add a game to Lutris and create its shortcuts. If the game is there already, only
    its Proton version is updated and missing shortcuts are restored. Once the game is
    saved, a missing icon or shortcut is only a warning: the game is in Lutris."""
    existing_game = find_existing_game(candidate)
    if existing_game:
        game = Game(existing_game.id)
        if game.runner_name != "wine":
            raise BackendError(t("other_runner", runner=game.runner_name))
        game.config.raw_runner_config["version"] = proton_version.name
        game.save()
    else:
        game = _add_game(candidate, executable, proton_version, Path(options.prefixes_folder))

    installed = Installed(game)
    try:
        _save_icon(game, candidate)
    except Exception as ex:  # pylint: disable=broad-except
        logger.warning("The icon of %s couldn't be saved", game.name, exc_info=True)
        installed = Installed(game, ICON, str(ex))
    try:
        create_shortcuts(game, desktop=options.desktop_shortcuts, menu=options.menu_shortcuts)
    except Exception as ex:  # pylint: disable=broad-except
        logger.warning("The shortcuts of %s couldn't be created", game.name, exc_info=True)
        details = "\n".join(filter(None, (installed.details, str(ex))))
        installed = Installed(game, SHORTCUTS, details)
    return installed


def _add_game(
    candidate: GameCandidate, executable: Executable, proton_version: ProtonVersion, prefixes_folder: Path
) -> Game:
    slug = _unique_slug(candidate.name)
    prefixes_folder.mkdir(parents=True, exist_ok=True)  # Lutris only creates the prefix itself
    config = LutrisConfig(runner_slug="wine", game_config_id=_unique_config_id(slug))
    config.raw_game_config["exe"] = str(executable.path)
    config.raw_game_config["prefix"] = str(prefixes_folder / slug)
    if executable.args:
        config.raw_game_config["args"] = executable.args
    if executable.working_dir:
        config.raw_game_config["working_dir"] = str(executable.working_dir)
    config.raw_runner_config["version"] = proton_version.name

    game = Game()
    game.name = candidate.name
    game.slug = slug
    game.runner_name = "wine"
    game.is_installed = True
    game.config = config
    game.save()
    return game


def _unique_slug(name: str) -> str:
    """The slug names the game's icon and prefix, so two games must not share one. A game
    that was uninstalled in Lutris but is still in its library is taken over, however."""
    base = slug = slugify(name)
    number = 2
    while any(game["installed"] for game in games_db.get_games_by_slug(slug)):
        slug = f"{base}-{number}"
        number += 1
    return slug


def _unique_config_id(slug: str) -> str:
    config_id = make_game_config_id(slug)
    name, timestamp = config_id.rsplit("-", 1)
    while os.path.exists(os.path.join(settings.GAME_CONFIG_DIR, f"{config_id}.yml")):
        timestamp = str(int(timestamp) + 1)
        config_id = f"{name}-{timestamp}"
    return config_id


def _save_icon(game: Game, candidate: GameCandidate) -> None:
    """Save the game's icon where Lutris looks for it, unless it has one."""
    icon_path = get_icon_path(game.slug)
    if os.path.exists(icon_path):
        return
    # GOG ships an icon with its games, which beats that of e.g. DOSBox
    gog_icon = candidate.directory / f"goggame-{candidate.gog_id}.ico"
    if candidate.gog_id and gog_icon.is_file():
        try:
            with Image.open(gog_icon) as image:
                image.convert("RGBA").resize((128, 128), Image.Resampling.LANCZOS).save(icon_path)
            return
        except (OSError, ValueError):
            Path(icon_path).unlink(missing_ok=True)
    game.runner.extract_icon(game.slug)


def create_shortcuts(game: Game, desktop: bool, menu: bool) -> None:
    """Create the same shortcuts that Lutris would, but ready to be used in Plasma."""
    if not desktop and not menu:
        return
    xdgshortcuts.create_launcher(game.slug, game.id, game.name, desktop=desktop, menu=menu)
    if desktop:
        _improve_shortcut(game, Path(xdgshortcuts.get_launcher_path(game.slug, game.id)))
    if menu:
        _improve_shortcut(game, _menu_launcher_path(game))


def _menu_launcher_path(game: Game) -> Path:
    if system.in_flatpak():
        # Lutris' Flatpak writes it to the host's menu folder, but looks for it in its own
        return system.menu_folder() / xdgshortcuts.get_xdg_basename(game.slug, game.id)
    return Path(xdgshortcuts.get_menu_launcher_path(game.slug, game.id))


def _improve_shortcut(game: Game, path: Path) -> None:
    # Lutris refers to the icon by name, which desktops may not find until their icon
    # cache is refreshed. Games without an icon would get a blank one.
    icon_path = get_icon_path(game.slug)
    icon = icon_path if os.path.exists(icon_path) else "net.lutris.Lutris"
    content = path.read_text(encoding="utf-8")
    content = re.sub(r"^Icon=.*$", lambda _match: f"Icon={icon}", content, count=1, flags=re.MULTILINE)
    path.write_text(content.lstrip(), encoding="utf-8")

    path.chmod(0o755)  # Plasma asks for confirmation on every start otherwise


def download_artwork(games: list[Game]) -> None:
    """Fetch missing banners and covers from lutris.net, as Lutris does for games added by hand."""
    sync_media({game.slug for game in games})


# The name of Lutris' launcher, both as a package and as a Flatpak
LUTRIS_DESKTOP_ID = "net.lutris.Lutris.desktop"


def _lutris_launcher() -> Gio.DesktopAppInfo | None:
    try:
        return Gio.DesktopAppInfo.new(LUTRIS_DESKTOP_ID)
    except TypeError:  # what PyGObject raises if there is no such launcher
        return None


def can_open_lutris() -> bool:
    return _lutris_launcher() is not None


def open_lutris() -> bool:
    """Start Lutris as its launcher does, and return whether that worked."""
    app_info = _lutris_launcher()
    try:
        return bool(app_info and app_info.launch([], None))
    except GLib.Error:
        return False


def is_lutris_running() -> bool:
    """True if Lutris is open; it won't show the new games until it is restarted."""
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        reply = bus.call_sync(
            "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner",
            GLib.Variant("(s)", ("net.lutris.Lutris",)), None, Gio.DBusCallFlags.NONE, 1000,
        )  # fmt: skip
        return reply.unpack()[0]
    except GLib.Error:
        return False
