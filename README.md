# Lutris Game Importer

Import installed Windows games (GOG, Epic, itch.io, DRM-free) from a folder into Lutris in one click, with
Proton set up and desktop shortcuts created.

## Install

```sh
sudo pacman -S --needed lutris umu-launcher proton-cachyos-slr
./install.sh
```

This adds a launcher to the desktop and the application menu. Run `install.sh` again if you move this folder.

## Use

1. Click **Choose Folder…** and pick the folder your games are in, or the folder of a single game.
2. Check the list. If a game has several `.exe` files, you can pick the right one from its menu.
3. Click **Install to Lutris**.

## Good to know

- The name, `.exe` and arguments of GOG games are read from their `goggame-*.info` file. For other games,
  the `.exe` is guessed from its name, location and size.
- Every game has its own Wine prefix in `~/Games/Prefixes/<game>`. Save games are usually in there.
- Games follow the `proton-cachyos-slr` package, so they use new versions as your system is updated.
- A game that is already in Lutris isn't added twice. If you tick it anyway, only its Proton version and
  desktop icon are updated.

## Languages

The app is available in English and Turkish. It follows the desktop's language until you pick one in the
bottom right corner. To add a language, copy `lutris_game_importer/locales/en.json` to e.g. `de.json` and
translate the texts; no code needs to change. The tests check that no text is missing.

## Development

`scanner.py` finds the games, `backend.py` adds them to Lutris, `gui.py` is the window and `i18n.py` loads
the translations. Run the tests with `python3 -m unittest`.
