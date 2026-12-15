"""The user's settings, kept in ~/.config/lutris-game-importer/settings.json."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from . import APP_ID

logger = logging.getLogger(__name__)


def settings_path() -> Path:
    config_home = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(config_home, APP_ID, "settings.json")


@dataclass
class Settings:
    language: str = ""  # that of the desktop if empty
    last_folder: str = ""
    proton: str = ""  # a version's name in Lutris, or the latest Proton-CachyOS if empty
    # Every game gets its own Wine prefix in here; this is where Windows save games end up
    prefixes_folder: str = str(Path.home() / "Games" / "Prefixes")
    desktop_shortcuts: bool = True
    menu_shortcuts: bool = False
    download_artwork: bool = True

    @classmethod
    def load(cls) -> Settings:
        """Read the settings, using the default of any that is missing or damaged."""
        settings = cls()
        try:
            stored = json.loads(settings_path().read_text(encoding="utf-8"))
        except FileNotFoundError:
            return settings
        except (OSError, ValueError) as ex:
            logger.warning("The settings can't be read: %s", ex)
            return settings
        if isinstance(stored, dict):
            for field in fields(cls):
                value = stored.get(field.name)
                if type(value) is type(getattr(settings, field.name)):
                    setattr(settings, field.name, value)
        return settings

    def save(self) -> None:
        path = settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        # Replace the file at once, so that it's never left half-written
        temp_path = path.with_suffix(".tmp")
        temp_path.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        temp_path.replace(path)
