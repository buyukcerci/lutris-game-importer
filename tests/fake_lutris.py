"""Stand-ins for GTK's and Lutris' modules, so that backend.py can be tested without them.
They do just what backend.py needs: Lutris' database is a list of dicts, and the config of
each game a dict."""

from __future__ import annotations

import importlib
import sys
import types
from pathlib import Path
from unittest import mock


class FakeLutris:
    """What a Lutris installation holds: its games, their configs, and what was done to it."""

    def __init__(self, data_dir: Path, version: str = "0.5.23") -> None:
        self.data_dir = data_dir
        self.version = version
        self.games: list[dict] = []  # rows of Lutris' games table
        self.configs: dict[str, dict] = {}  # by config ID, as in the YAML files
        self.config_reads = 0
        self.icon_error: Exception | None = None
        self.shortcut_error: Exception | None = None
        self.missing_modules: set[str] = set()

    def add_game(self, name, exe, installed=True, runner="wine", directory="", slug=None, version=""):
        game_id = str(len(self.games) + 1)
        config_id = f"{slug or name.lower()}-{game_id}"
        self.games.append(
            {
                "id": game_id,
                "name": name,
                "slug": slug or name.lower(),
                "runner": runner,
                "installed": 1 if installed else 0,
                "configpath": config_id,
                "directory": directory,
            }
        )
        self.configs[config_id] = {"game": {"exe": str(exe)}} if exe else {"game": {}}
        if version:
            self.configs[config_id][runner] = {"version": version}
        return game_id

    def modules(self) -> dict[str, types.ModuleType | None]:
        """The modules to put in sys.modules, by name."""
        fake = self

        def module(name, **attributes):
            result = types.ModuleType(name)
            result.__dict__.update(attributes)
            return result

        class LutrisConfig:
            def __init__(self, runner_slug="", game_config_id=""):
                self.game_config_id = game_config_id
                self.raw_game_config: dict = {}
                self.raw_runner_config: dict = {}
                if game_config_id in fake.configs:
                    fake.config_reads += 1
                self.game_level = fake.configs.get(game_config_id, {})

            def save(self):
                fake.configs[self.game_config_id] = {
                    "game": dict(self.raw_game_config), "wine": dict(self.raw_runner_config)
                }  # fmt: skip

        class Runner:
            def extract_icon(self, slug):
                if fake.icon_error:
                    raise fake.icon_error

        class Game:
            def __init__(self, game_id=None):
                row = next((game for game in fake.games if game["id"] == game_id), {})
                self.id = game_id
                self.name = row.get("name", "")
                self.slug = row.get("slug", "")
                self.runner_name = row.get("runner", "")
                self.is_installed = bool(row.get("installed"))
                self.config = LutrisConfig(game_config_id=row.get("configpath", ""))
                self.runner = Runner()

            def save(self):
                row = next((game for game in fake.games if game["id"] == self.id), None)
                if row is None:
                    self.id = str(len(fake.games) + 1)
                    row = {"id": self.id, "directory": ""}
                    fake.games.append(row)
                row.update(
                    name=self.name,
                    slug=self.slug,
                    runner=self.runner_name,
                    installed=1 if self.is_installed else 0,
                    configpath=self.config.game_config_id,
                )
                self.config.save()

        def get_games(filters=None):
            return [game for game in fake.games if all(game.get(key) == value for key, value in (filters or {}).items())]

        def create_launcher(slug, game_id, name, desktop=False, menu=False):
            if fake.shortcut_error:
                raise fake.shortcut_error
            for path in [launcher_path(slug, game_id)] * desktop + [menu_launcher_path(slug, game_id)] * menu:
                Path(path).parent.mkdir(parents=True, exist_ok=True)
                Path(path).write_text(f"[Desktop Entry]\nName={name}\nIcon=lutris_{slug}\n", encoding="utf-8")

        def launcher_path(slug, game_id):
            return str(fake.data_dir / "Desktop" / f"net.lutris.{slug}-{game_id}.desktop")

        def menu_launcher_path(slug, game_id):
            return str(fake.data_dir / "applications" / f"net.lutris.{slug}-{game_id}.desktop")

        gi = module("gi", require_version=lambda *_args: None)
        repository = module("gi.repository", Gio=mock.MagicMock(), GLib=mock.MagicMock())
        gi.repository = repository
        modules = {
            "gi": gi,
            "gi.repository": repository,
            "PIL": module("PIL", Image=mock.MagicMock()),
            "lutris": module("lutris", __version__=self.version),
            "lutris.settings": module(
                "lutris.settings",
                DB_PATH=str(self.data_dir / "pga.db"),
                GAME_CONFIG_DIR=str(self.data_dir / "games"),
                ICON_PATH=str(self.data_dir / "icons"),
                CACHE_DIR=str(self.data_dir / "cache"),
            ),
            "lutris.config": module(
                "lutris.config", LutrisConfig=LutrisConfig, make_game_config_id=lambda slug: f"{slug}-1700000000"
            ),
            "lutris.database": module("lutris.database"),
            "lutris.database.games": module(
                "lutris.database.games",
                get_games=get_games,
                get_games_by_slug=lambda slug: [game for game in fake.games if game["slug"] == slug],
            ),
            "lutris.database.schema": module("lutris.database.schema", syncdb=lambda: None),
            "lutris.game": module("lutris.game", Game=Game),
            "lutris.services": module("lutris.services"),
            "lutris.services.lutris": module("lutris.services.lutris", sync_media=lambda slugs: None),
            "lutris.startup": module("lutris.startup", init_dirs=lambda: None),
            "lutris.util": module("lutris.util"),
            "lutris.util.xdgshortcuts": module(
                "lutris.util.xdgshortcuts",
                create_launcher=create_launcher,
                get_launcher_path=launcher_path,
                get_menu_launcher_path=menu_launcher_path,
                get_xdg_basename=lambda slug, game_id: f"net.lutris.{slug}-{game_id}.desktop",
            ),
            "lutris.util.resources": module(
                "lutris.util.resources", get_icon_path=lambda slug: str(fake.data_dir / "icons" / f"{slug}.png")
            ),
            "lutris.util.strings": module("lutris.util.strings", slugify=lambda name: "-".join(name.lower().split())),
            "lutris.util.wine": module("lutris.util.wine"),
            "lutris.util.wine.proton": module("lutris.util.wine.proton"),
            "lutris.util.wine.wine": module("lutris.util.wine.wine", clear_wine_version_cache=lambda: None),
        }
        for name in self.missing_modules:
            del modules[name]  # importing it fails, as these modules aren't packages
        return modules

    def import_backend(self, test) -> types.ModuleType:
        """Import backend.py afresh with these modules, until the test ends."""
        patches = [
            mock.patch.dict(sys.modules, self.modules()),
            mock.patch.object(sys, "path", list(sys.path)),  # backend.py adds Lutris' folder
        ]
        for patch in patches:
            patch.start()
            test.addCleanup(patch.stop)
        sys.modules.pop("lutris_game_importer.backend", None)
        backend = importlib.import_module("lutris_game_importer.backend")
        package = sys.modules["lutris_game_importer"]
        test.addCleanup(lambda: package.__dict__.pop("backend", None))
        return backend
