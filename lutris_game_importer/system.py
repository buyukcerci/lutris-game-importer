"""How this Linux system installs packages, and whether Lutris is a Flatpak. Knows nothing
about GTK or Lutris' own modules, and imports nothing from this package, so that
install.sh can run it before anything else is installed:

    python3 -m lutris_game_importer.system lutris-hint
"""

from __future__ import annotations

import os
import re
import shlex
import sys
from pathlib import Path

# The oldest Lutris whose modules have everything that backend.py uses
MIN_LUTRIS_VERSION = "0.5.23"
LUTRIS_FLATPAK = "net.lutris.Lutris"
FLATPAK_INSTALL = f"flatpak install flathub {LUTRIS_FLATPAK}"

OS_RELEASE_FILES = ("/etc/os-release", "/usr/lib/os-release")

# Package managers by the 'ID' and 'ID_LIKE' of os-release, with the command that
# installs Lutris natively. None means that the distribution's Lutris is too old, so the
# Flatpak is suggested instead: Debian 13 and Ubuntu ship Lutris 0.5.19 and 0.5.22.
PACKAGE_MANAGERS = {
    "arch": ("pacman", "sudo pacman -S --needed lutris umu-launcher"),
    "fedora": ("dnf", "sudo dnf install lutris"),
    "suse": ("zypper", "sudo zypper install lutris"),
    "opensuse": ("zypper", "sudo zypper install lutris"),
    "debian": ("apt", None),
    "ubuntu": ("apt", None),
}


def in_flatpak() -> bool:
    """True if this runs inside a Flatpak sandbox, i.e. inside Lutris' Flatpak."""
    return os.path.exists("/.flatpak-info")


def read_os_release(paths: tuple[str, ...] = OS_RELEASE_FILES) -> dict[str, str]:
    """Return the fields of the distribution's os-release file, or {} without one. Inside
    a Flatpak this describes the Flatpak's runtime; /run/host/os-release is the host's."""
    if in_flatpak():
        paths = ("/run/host/os-release", *paths)
    for path in paths:
        try:
            text = Path(path).read_text(encoding="utf-8")
        except OSError:
            continue
        fields = {}
        for line in text.splitlines():
            match = re.fullmatch(r"\s*([A-Z0-9_]+)=(.*?)\s*", line)
            if match:
                key, value = match.groups()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                    value = re.sub(r"\\(.)", r"\1", value[1:-1])
                fields[key] = value
        return fields
    return {}


def _family(os_release: dict[str, str]) -> str | None:
    """The first of ID and ID_LIKE that has a known package manager."""
    ids = [os_release.get("ID", ""), *os_release.get("ID_LIKE", "").split()]
    for distro_id in (part.lower() for part in ids):
        if distro_id in PACKAGE_MANAGERS:
            return distro_id
        if distro_id.startswith("opensuse"):
            return "opensuse"
    return None


def package_manager(os_release: dict[str, str]) -> str | None:
    """'pacman', 'apt', 'dnf' or 'zypper', or None if the distribution isn't known."""
    family = _family(os_release)
    return PACKAGE_MANAGERS[family][0] if family else None


def is_cachyos(os_release: dict[str, str]) -> bool:
    return os_release.get("ID", "").lower() == "cachyos"


def lutris_install_command(os_release: dict[str, str]) -> str:
    """The command that installs a recent enough Lutris here: the distribution's own
    package where that is new enough, its Flatpak otherwise."""
    family = _family(os_release)
    command = PACKAGE_MANAGERS[family][1] if family else None
    return command or FLATPAK_INSTALL


def lutris_hint(os_release: dict[str, str] | None = None) -> str:
    """The command that gets the user a Lutris this app can use."""
    if in_flatpak():
        return f"flatpak update {LUTRIS_FLATPAK}"
    return lutris_install_command(read_os_release() if os_release is None else os_release)


def flatpak_alternative(hint: str) -> str | None:
    """The Flatpak's install command when the hint installs the distribution's Lutris, or
    None. For a Lutris that is installed but too old: the distribution's may still be too
    old on some releases and derivatives, e.g. Fedora before 44, while the Flatpak isn't."""
    if in_flatpak() or hint == FLATPAK_INSTALL:
        return None
    return FLATPAK_INSTALL


def proton_cachyos_command(os_release: dict[str, str] | None = None) -> str | None:
    """The command that installs Proton-CachyOS where it is packaged, or None. A Flatpak
    can't use a Proton from the system's /usr, so the package doesn't help there."""
    if in_flatpak():
        return None
    if is_cachyos(read_os_release() if os_release is None else os_release):
        return "sudo pacman -S proton-cachyos-slr"
    return None


def version_tuple(version: str) -> tuple[int, ...]:
    """'0.5.23' -> (0, 5, 23); anything after the numbers, e.g. '~beta', is ignored."""
    match = re.match(r"\d+(?:\.\d+)*", version.strip())
    return tuple(int(part) for part in match.group().split(".")) if match else ()


def is_supported_lutris(version: str) -> bool:
    return version_tuple(version) >= version_tuple(MIN_LUTRIS_VERSION)


def config_home() -> Path:
    """The user's config folder. Inside a Flatpak, XDG_CONFIG_HOME points into ~/.var/app,
    so the host's is used: the settings stay the same with either Lutris."""
    variable = "HOST_XDG_CONFIG_HOME" if in_flatpak() else "XDG_CONFIG_HOME"
    return Path(os.environ.get(variable) or Path.home() / ".config")


def menu_folder() -> Path:
    """The folder of the application menu's shortcuts. Lutris' Flatpak writes them to the
    host's ~/.local/share/applications, as its own XDG_DATA_HOME is inside ~/.var/app."""
    if in_flatpak():
        return Path.home() / ".local" / "share" / "applications"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share", "applications")


def is_portal_path(path: Path | str) -> bool:
    """True for a path from the document portal, which is how a Flatpak gets a folder that
    it has no access to. Games added from there would only run while the portal lasts."""
    parts = Path(path).parts
    return (
        len(parts) > 4 and parts[:3] == ("/", "run", "user") and parts[4] == "doc"
    ) or Path(path).is_relative_to("/run/flatpak/doc")


def share_folder_command(folder: Path | str) -> str:
    """The command that gives Lutris' Flatpak access to a folder."""
    return f"flatpak override --user --filesystem={shlex.quote(str(folder))} {LUTRIS_FLATPAK}"


def main(argv: list[str]) -> int:
    if argv[1:] == ["lutris-hint"]:
        print(lutris_hint())
        return 0
    if argv[1:2] == ["supported-lutris"] and len(argv) == 3:
        return 0 if is_supported_lutris(argv[2]) else 1
    print(f"Usage: {argv[0]} lutris-hint | supported-lutris VERSION", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
