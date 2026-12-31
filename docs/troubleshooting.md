# Troubleshooting

[Lutris Game Importer](../README.md) · [Installation](install.md) · [Usage](../README.md#usage) · [Finding games](finding-games.md) · **Troubleshooting** · [Development](development.md)

With the Lutris Flatpak, a folder or a Proton version can be out of the app's reach.
[Installation](install.md#with-the-lutris-flatpak) says which ones, and what to do about it.

## Seeing the app's output

Start the app from a terminal, in the app's folder.

With your distribution's Lutris:

```sh
python3 main.py
```

With the Lutris Flatpak:

```sh
flatpak run --command=python3 --filesystem="$PWD:ro" net.lutris.Lutris main.py
```

## Reporting a problem

[Open an issue](https://github.com/buyukcerci/lutris-game-importer/issues) with that output, your
distribution and the game.
