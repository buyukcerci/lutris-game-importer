# Installation

[Lutris Game Importer](../README.md) · **Installation** · [Usage](../README.md#usage) · [Finding games](finding-games.md) · [Troubleshooting](troubleshooting.md) · [Development](development.md)

You need three things: [Lutris](#lutris), a [Proton version](#proton) and [the app](#the-app) itself.

## Lutris

Lutris 0.5.23 or newer, either your distribution's package or the Flatpak:

| Distribution | Command |
| --- | --- |
| Arch, CachyOS, Manjaro | `sudo pacman -S --needed lutris umu-launcher` |
| Fedora 44 or newer | `sudo dnf install lutris` |
| openSUSE Tumbleweed | `sudo zypper install lutris` |
| Debian, Ubuntu, Mint and others | `flatpak install flathub net.lutris.Lutris` |

The current Debian and Ubuntu releases ship an older Lutris, hence the Flatpak.

Lutris runs Proton through [umu-launcher](https://github.com/Open-Wine-Components/umu-launcher). With the
Flatpak you don't install it yourself, but open Lutris once before you use this app: it downloads what it
needs to run games.

## Proton

By default the app picks the newest Proton-CachyOS (`proton-cachyos-slr` on CachyOS). GE-Proton, which
Lutris can download, or a Proton from Steam works too; choose it in the app's settings.

## The app

```sh
git clone https://github.com/buyukcerci/lutris-game-importer.git
cd lutris-game-importer
./install.sh
```

`install.sh` adds a launcher to the application menu and the desktop. It uses your system's Lutris if it's
new enough and the Flatpak otherwise. If you have both, `./install.sh --native` or `./install.sh --flatpak`
picks one. If Lutris is missing or too old, it tells you what to install.

## With the Lutris Flatpak

The app runs inside Lutris' Flatpak and sees what Lutris sees:

- **Folders:** your home folder, `/media` and `/run/media` work out of the box. For a folder elsewhere,
  e.g. `/mnt/games`, give Lutris access first. The app tells you when a folder needs this.

  ```sh
  flatpak override --user --filesystem=/mnt/games net.lutris.Lutris
  ```
- **Proton:** a version in Steam's library or in `~/.local/share/Steam/compatibilitytools.d` works, and so
  does GE-Proton downloaded by Lutris. Proton installed system-wide is out of reach. That's anything in
  `/usr/share/steam/compatibilitytools.d`, including the `proton-cachyos-slr` package.
- **Games:** the Flatpak keeps them in `~/.var/app/net.lutris.Lutris`, separate from a system Lutris.

## Updating or moving the app

To update, run `git pull` in the app's folder.

The launcher points at that folder, so run `./install.sh` again if you move it.

## Uninstalling

```sh
./install.sh --uninstall
```

Then delete the folder. Games you added stay in Lutris.
