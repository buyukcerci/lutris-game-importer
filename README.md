<img src="assets/lutris-game-importer.svg" width="80" align="right" alt="">

# Lutris Game Importer

**[Installation](docs/install.md) · [Usage](#usage) · [Finding games](docs/finding-games.md) · [Troubleshooting](docs/troubleshooting.md) · [Development](docs/development.md)**

[![Tests](https://github.com/buyukcerci/lutris-game-importer/actions/workflows/tests.yml/badge.svg)](https://github.com/buyukcerci/lutris-game-importer/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

You have a drive full of Windows games you already installed: GOG offline installers, Epic games from
Heroic, itch.io downloads, old DRM-free folders. Lutris can run all of them, but adding them means going
through "Add locally installed game" once per game and picking the `.exe`, prefix and runner by hand.

This app does that for a whole folder at once. Point it at the folder, deselect anything you don't want,
click Add. Each game ends up in Lutris with its own Wine prefix, Proton, an icon and a desktop shortcut.

<!-- TODO: screenshot of the main window with a few games found, saved as assets/screenshot.png -->

## What it handles

- **GOG, Epic, itch.io:** uses what the store's own files say about a game, such as how to start it.
- **Everything else:** guesses the `.exe`, and you can pick another one.
- Games that are already in Lutris are listed separately and not selected, so they aren't added twice.

Games are added through Lutris' own code, so they look exactly like games you added by hand.
[How games are found](docs/finding-games.md) has the details.

## Install

You need Lutris 0.5.23 or newer and a Proton version. [Installation](docs/install.md) has the command for your
distribution. Then:

```sh
git clone https://github.com/buyukcerci/lutris-game-importer.git
cd lutris-game-importer
./install.sh
```

There is nothing to build. `install.sh` adds a launcher to the application menu and the desktop.

## Usage

1. **Choose folder** and pick the folder your games are in, or a single game's folder. Dropping the
   folder on the window works too. Later, the folder's name in the top left picks another one, and F5
   scans it again.
2. Look over the list. Click a game to select or deselect it. The pencil next to its name renames it,
   and if the game has several `.exe` files, the one under its name is a button to pick another.
3. **Add to Lutris.** **Stop** finishes the current game first, and **Try again** retries only the games
   that failed.

If Lutris is open, restart it to see the new games.

Each game gets its own prefix in `~/Games/Prefixes/<game>`; that's also where most save games end up.
The Proton version is at the bottom left. The other settings are behind the button in the top right:
prefix folder, cover art from lutris.net, whether to create desktop and menu shortcuts, and language.

## More

- [Installation](docs/install.md): Lutris, Proton, the Lutris Flatpak, updating and uninstalling
- [How games are found](docs/finding-games.md): GOG, Epic, itch.io and everything else
- [Troubleshooting](docs/troubleshooting.md): seeing the app's output and reporting a problem
- [Translating and developing](docs/development.md): adding a language and running the tests

## License

[MIT](LICENSE)
