# Translating and developing

[Lutris Game Importer](../README.md) · [Installation](install.md) · [Usage](../README.md#usage) · [Finding games](finding-games.md) · [Troubleshooting](troubleshooting.md) · **Development**

## Adding a language

English and Turkish are included. The app follows your desktop's language unless you pick one in the
settings.

1. Copy `lutris_game_importer/locales/en.json` to e.g. `de.json` in the same folder.
2. Translate the values.

No code changes are needed, and the tests catch missing texts.

## Running the tests

```sh
python3 -m unittest
```

They need neither Lutris nor GTK, and GitHub runs them on every push.

## Where things are

In `lutris_game_importer/`:

- `scanner.py` finds the games.
- `backend.py` adds them to Lutris.
- `gui.py` is the window, with its colors and shapes in `style.py`.
