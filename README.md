# Lutris Game Importer

Import installed Windows games (GOG, Epic, itch.io, DRM-free) from a folder into Lutris in one click, with
Proton set up and desktop shortcuts created.

## Install

The app needs Lutris 0.5.23 or newer, either your distribution's package or the Flatpak. Install one:

| Distribution | Command |
| --- | --- |
| Arch, CachyOS, Manjaro | `sudo pacman -S --needed lutris umu-launcher` |
| Fedora 44 or newer | `sudo dnf install lutris` |
| openSUSE Tumbleweed | `sudo zypper install lutris` |
| Debian, Ubuntu, Linux Mint and others | `flatpak install flathub net.lutris.Lutris` |

Debian and Ubuntu ship an older Lutris, so use the Flatpak there. Lutris needs
[umu-launcher](https://github.com/Open-Wine-Components/umu-launcher) to run Proton; the Flatpak includes it, and
your distribution may have a package for it.

Then run:

```sh
./install.sh
```

This adds a launcher to the desktop and the application menu. Run `install.sh` again if you move this folder.
It uses the system's Lutris if it is recent enough, and the Flatpak otherwise; with both, `./install.sh --native`
or `./install.sh --flatpak` picks one. If Lutris is missing or too old, it tells you the command to install it,
and offers the Flatpak too when your distribution's Lutris is too old.

You also need a Proton version that Lutris can use, such as Proton-CachyOS (`proton-cachyos-slr` in the CachyOS
repositories), GE-Proton, which Lutris can download, or one installed by Steam. The app uses the latest
Proton-CachyOS unless you choose another version in its settings; without Proton-CachyOS, choose one there
before adding games.

### With Lutris' Flatpak

The app then runs inside Lutris' Flatpak, so it sees what Lutris sees:

- Games and Wine prefixes in your home folder, `~/Games`, `/media` and `/run/media` work as they are. For a
  folder elsewhere, such as `/mnt/games`, give Lutris access first:
  `flatpak override --user --filesystem=/mnt/games net.lutris.Lutris`. The app tells you if a folder needs this.
- Proton versions installed for the whole system, in `/usr/share/steam/compatibilitytools.d`, are out of the
  Flatpak's reach, including the `proton-cachyos-slr` package. Those in Steam's library or in
  `~/.local/share/Steam/compatibilitytools.d` work, and Lutris can download GE-Proton.
- Lutris keeps its games in `~/.var/app/net.lutris.Lutris`, apart from those of a system Lutris.

## Use

1. Click **Choose Folder…** and pick the folder your games are in, or the folder of a single game. You can
   also drop the folder on the window. The button next to it, or F5, looks for games in it again.
2. Check the list. The pencil next to a name changes the name the game gets in Lutris, and if a game has
   several `.exe` files, you can pick the right one from its menu.
3. Click **Install … to Lutris**, which says how many games you selected. While games are added, the same
   button stops after the current one. If some couldn't be added, **Try Again** tries just those.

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

`scanner.py` finds the games, `icons.py` reads their icons and `backend.py` adds them to Lutris. `system.py` knows the distributions and
whether Lutris is a Flatpak; `install.sh` uses it too. `gui.py` is the window, with the settings in
`settings_page.py` and shared widgets in `widgets.py`. `settings.py` stores the settings and `i18n.py` loads the
translations. Run the tests with `python3 -m unittest`; GitHub runs them too, on every push and pull
request.
