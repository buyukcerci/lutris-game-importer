# Lutris Game Importer

Import installed Windows games (GOG, Epic, itch.io, DRM-free) from a folder into Lutris in one click, with
Proton set up and desktop shortcuts created.

## Install

```sh
sudo pacman -S --needed lutris umu-launcher
./install.sh
```

This adds a launcher to the desktop and the application menu. Run `install.sh` again if you move this folder.

You also need a Proton version that Lutris can use, such as Proton-CachyOS (`proton-cachyos-slr` in the CachyOS
repositories), GE-Proton or one installed by Steam. The app uses the latest Proton-CachyOS unless you choose
another version in its settings; without Proton-CachyOS, choose one there before adding games.

## Use

1. Click **Choose Folder…** and pick the folder your games are in, or the folder of a single game.
2. Check the list. If a game has several `.exe` files, you can pick the right one from its menu.
3. Click **Install to Lutris**.

## Good to know

- The name, `.exe` and arguments of a game are read from what its store recorded when it was installed:
  - **GOG:** the `goggame-*.info` file in the game's folder.
  - **Epic:** the list of Legendary or Heroic, the `.egstore` folder that the Epic Games Launcher keeps in the
    game's folder, and the launcher's own list if the game is in the same Wine prefix as the launcher.
  - **itch.io:** the receipt that the itch app keeps in the game's `.itch` folder, and the game's `.itch.toml`
    file if its developer made one.

  For other games, or if a store's records don't say, the `.exe` is guessed from its name, location and size.
- Every game has its own Wine prefix, in `~/Games/Prefixes/<game>` by default. Save games are usually in there.
- With the `proton-cachyos-slr` package, games use new Proton versions as your system is updated.
- A game that is already in Lutris isn't added twice. If you tick it anyway, only its Proton version and
  shortcuts are updated.

## Settings

Click the gear in the top left corner to choose the language, the Proton version, the folder for Wine
prefixes, whether to download cover art, and whether games get a shortcut on the desktop and in the
application menu. They apply to the games you add from then on.

## Languages

The app is available in English and Turkish. It follows the desktop's language until you pick one in the
settings (the gear in the top left corner). To add a language, copy `lutris_game_importer/locales/en.json`
to e.g. `de.json` and translate the texts; no code needs to change. The tests check that no text is missing.

## Development

`scanner.py` finds the games and `backend.py` adds them to Lutris. `gui.py` is the window, with the settings in
`settings_page.py` and shared widgets in `widgets.py`. `settings.py` stores the settings and `i18n.py` loads the
translations. Run the tests with `python3 -m unittest`; GitHub runs them too, on every push and pull
request.
