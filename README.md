<img src="assets/lutris-game-importer.svg" width="80" align="right" alt="">

# Lutris Game Importer

[![Tests](https://github.com/buyukcerci/lutris-game-importer/actions/workflows/tests.yml/badge.svg)](https://github.com/buyukcerci/lutris-game-importer/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

You have a drive full of Windows games you already installed: GOG offline installers, Epic games from
Heroic, itch.io downloads, old DRM-free folders. Lutris can run all of them, but adding them means going
through "Add locally installed game" once per game and picking the `.exe`, prefix and runner by hand.

This app does that for a whole folder at once. Point it at the folder, deselect anything you don't want,
click Add. Each game ends up in Lutris with its own Wine prefix, Proton, an icon and a desktop shortcut.

<!-- TODO: screenshot of the main window with a few games found, saved as assets/screenshot.png -->

## What it handles

- **GOG:** reads `goggame-*.info`, so the game starts the way GOG Galaxy would start it, arguments
  included (DOSBox and ScummVM games need them).
- **Epic:** reads what Legendary or Heroic recorded, the `.egstore` folder the Epic Games Launcher leaves
  in each game, and the launcher's own list when the game sits in the launcher's Wine prefix.
- **itch.io:** reads the itch app's receipt and the developer's `.itch.toml`.
- **Everything else:** guesses the `.exe` from its name, folder and size. Installers, redistributables
  and crash reporters are skipped, and launchers or config tools go below the game. If a game has several
  `.exe` files, you can pick another one.
- Games that are already in Lutris are listed separately and not selected, so they aren't added twice.
  Select one to give it another Proton version.

Games are added through Lutris' own code, so they look exactly like games you added by hand.

## Requirements

- **Lutris 0.5.23 or newer**, either your distribution's package or the Flatpak:

  | Distribution | Command |
  | --- | --- |
  | Arch, CachyOS, Manjaro | `sudo pacman -S --needed lutris umu-launcher` |
  | Fedora 44 or newer | `sudo dnf install lutris` |
  | openSUSE Tumbleweed | `sudo zypper install lutris` |
  | Debian, Ubuntu, Mint and others | `flatpak install flathub net.lutris.Lutris` |

  Debian and Ubuntu ship an older Lutris, hence the Flatpak. Lutris runs Proton through
  [umu-launcher](https://github.com/Open-Wine-Components/umu-launcher); the Flatpak already includes it.
- **A Proton build Lutris can use.** By default the app picks the newest Proton-CachyOS
  (`proton-cachyos-slr` on CachyOS). GE-Proton, which Lutris can download, or a Proton from Steam works
  too; choose it in the settings.

## Install

```sh
git clone https://github.com/buyukcerci/lutris-game-importer.git
cd lutris-game-importer
./install.sh
```

There is nothing to build. `install.sh` adds a launcher to the application menu and the desktop. It uses
your system's Lutris if it's new enough and the Flatpak otherwise; if you have both,
`./install.sh --native` or `./install.sh --flatpak` picks one. If Lutris is missing or too old, it tells
you what to install.

The launcher points at this folder, so run `./install.sh` again if you move it. To update, `git pull`.

### With the Lutris Flatpak

The app runs inside Lutris' Flatpak and sees what Lutris sees:

- Your home folder, `/media` and `/run/media` work out of the box. For a folder elsewhere, give Lutris
  access first, e.g. `flatpak override --user --filesystem=/mnt/games net.lutris.Lutris`. The app tells
  you when a folder needs this.
- Proton installed system-wide (`/usr/share/steam/compatibilitytools.d`, which includes the
  `proton-cachyos-slr` package) is out of the Flatpak's reach. Proton in Steam's library or in
  `~/.local/share/Steam/compatibilitytools.d` works, and so does GE-Proton downloaded by Lutris.
- The Flatpak keeps its games in `~/.var/app/net.lutris.Lutris`, separate from a system Lutris.

## Usage

1. **Choose folder** and pick the folder your games are in, or a single game's folder. Dropping the
   folder on the window works too. Later, the folder's name in the top left picks another one, and F5
   scans it again.
2. Look over the list. Click a game to select or deselect it. The pencil next to its name renames it,
   and if the game has several `.exe` files, the one under its name is a button to pick another.
   The Proton version next to a game is a button as well, for a game that needs another one.
3. **Add to Lutris.** **Stop** finishes the current game first, and **Try again** retries only the games
   that failed.

If Lutris is open, restart it to see the new games.

Each game gets its own prefix in `~/Games/Prefixes/<game>`; that's also where most save games end up.
The Proton version at the bottom left is the default: games you don't choose another one for get it. The
other settings are behind the button in the top right: prefix folder, cover art from lutris.net, whether
to create desktop and menu shortcuts, and language.

## Uninstall

```sh
./install.sh --uninstall
```

Then delete the folder. Games you added stay in Lutris.

## Something went wrong?

Start the app from a terminal to see its output. From the app's folder:

```sh
python3 main.py                                                                  # system Lutris
flatpak run --command=python3 --filesystem="$PWD:ro" net.lutris.Lutris main.py  # Lutris Flatpak
```

Then [open an issue](https://github.com/buyukcerci/lutris-game-importer/issues) with that output, your
distribution and the game.

## Translations

English and Turkish are included. The app follows your desktop's language unless you pick one in the
settings. To add a language, copy `lutris_game_importer/locales/en.json` to e.g. `de.json` and translate
the values; no code changes are needed, and the tests catch missing texts.

## Development

```sh
python3 -m unittest
```

The tests need neither Lutris nor GTK, and GitHub runs them on every push. `scanner.py` finds the games,
`backend.py` adds them to Lutris and `gui.py` is the window, with its colors and shapes in `style.py`.

## License

[MIT](LICENSE)
