"""Translations of the user interface.

Every language is a file in 'locales', named after its language code. To add one, copy
en.json and translate it; the app offers every language it finds there."""

from __future__ import annotations

import json
import locale
import os
from functools import cache
from pathlib import Path

LOCALES_DIR = Path(__file__).parent / "locales"
DEFAULT_LANGUAGE = "en"

_current_language = DEFAULT_LANGUAGE


@cache
def _load(language: str) -> dict[str, str]:
    return json.loads((LOCALES_DIR / f"{language}.json").read_text(encoding="utf-8"))


def available_languages() -> dict[str, str]:
    """Map the code of each language to what the language calls itself."""
    return {path.stem: _load(path.stem)["language_name"] for path in sorted(LOCALES_DIR.glob("*.json"))}


def system_language() -> str:
    """Return the language of the desktop, or English if there is no translation for it."""
    preferred = os.environ.get("LANGUAGE", "").split(":")
    for variable in ("LC_ALL", "LC_MESSAGES", "LANG"):
        if os.environ.get(variable):
            preferred.append(os.environ[variable])
            break
    languages = available_languages()
    for name in filter(None, preferred):
        code = locale.normalize(name).split(".")[0].split("@")[0]
        for candidate in (code, code.split("_")[0]):
            if candidate in languages:
                return candidate
    return DEFAULT_LANGUAGE


def current_language() -> str:
    return _current_language


def set_language(language: str | None) -> None:
    """Switch to a language, or to that of the desktop if it isn't available."""
    global _current_language
    _current_language = language if language in available_languages() else system_language()


def t(key: str, **values: object) -> str:
    """Return a text in the current language, or in English if it isn't translated yet."""
    text = _load(_current_language).get(key) or _load(DEFAULT_LANGUAGE)[key]
    return text.format(**values)
