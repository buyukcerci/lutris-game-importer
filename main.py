#!/usr/bin/python3
"""Start the app. Uses the Python that Lutris runs with: the system's, or that of Lutris'
Flatpak (see install.sh)."""

import sys

from lutris_game_importer.gui import main

if __name__ == "__main__":
    sys.exit(main())
