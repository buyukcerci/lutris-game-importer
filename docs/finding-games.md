# How games are found

[Lutris Game Importer](../README.md) · [Installation](install.md) · [Usage](../README.md#usage) · **Finding games** · [Troubleshooting](troubleshooting.md) · [Development](development.md)

The app uses what the store recorded about a game. If there is nothing, it guesses.

## GOG

It reads `goggame-*.info`, so the game starts the way GOG Galaxy would start it, arguments included
(DOSBox and ScummVM games need them).

## Epic

It reads:

- what Legendary or Heroic recorded
- the `.egstore` folder that the Epic Games Launcher leaves in each game
- the launcher's own list, when the game sits in the launcher's Wine prefix

## itch.io

It reads:

- the itch app's receipt
- the developer's `.itch.toml`

## Everything else

It guesses the `.exe` from its name, folder and size:

- Installers, redistributables and crash reporters are skipped.
- Launchers and config tools go below the game.

If a game has several `.exe` files, you can pick another one in the list.
