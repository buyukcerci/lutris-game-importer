"""The Proton version of a single game: the default, which is chosen below the list, or one of
its own. Knows nothing about GTK, so that it can be tested."""

from __future__ import annotations

from dataclasses import dataclass, field

from .i18n import t


@dataclass
class GameProton:
    """Versions are given as in the backend: they have a 'name' and a 'label'."""

    in_lutris: bool = False  # already, before anything is added
    current: str = ""  # the name of the version it has there, if that is known
    own: str = ""  # the name of the version chosen for this game, or empty for the default
    removed: str = ""  # what was chosen, if that isn't installed any more: the default replaced it
    version: object = None  # what the game will be added with, or was
    default: object = None  # None if there is no Proton to use
    versions: list = field(default_factory=list)
    short_labels: dict[str, str] = field(default_factory=dict)

    def refresh(self, versions: list, default: object, short_labels: dict[str, str]) -> None:
        """Go by the versions that are installed now, and the default that is chosen now.
        'short_labels' says what to call each on a button, by name."""
        if self.own and self.own not in [version.name for version in versions]:
            self.removed = self.short_label(self.own)
            self.own = ""
        self.versions, self.default, self.short_labels = versions, default, short_labels
        self._find_version()

    def choose(self, name: str) -> None:
        """Use the version with this name, or the default if the name is empty."""
        self.own = name
        self.removed = ""
        self._find_version()

    def _find_version(self) -> None:
        self.version = next((version for version in self.versions if version.name == self.own), self.default)

    @property
    def is_different(self) -> bool:
        """Whether the game doesn't get the default. Its own version may be the default by now."""
        return bool(self.version and self.default) and self.version.name != self.default.name

    def choices(self) -> dict[str, str]:
        """What to choose from, by name: the default, and the versions other than that."""
        if not self.default:
            return {}
        others = {version.name: version.label for version in self.versions if version.name != self.default.name}
        return {"": t("proton_default", name=self.short_label(self.default.name)), **others}

    @property
    def choice(self) -> str:
        """The one of the choices that is chosen."""
        return self.own if self.is_different else ""

    def short_label(self, name: str) -> str:
        return self.short_labels.get(name) or name

    def text(self, selected: bool) -> str:
        """The version to show: what the game gets or, if it's in Lutris and stays as it is, what
        it has. Empty if that isn't known."""
        if self.in_lutris and not selected:
            return self.short_label(self.current) if self.current else ""
        return self.short_label(self.version.name) if self.version else ""

    def update_text(self, done: bool = False) -> str:
        """What adding a game that is in Lutris already means for its version, or has meant."""
        if not self.current:
            return t("proton_updated") if done else t("proton_will_be_updated")
        if self.version and self.version.name == self.current:
            return t("proton_same")
        return t("proton_replaces", current=self.short_label(self.current))
