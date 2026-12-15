#!/usr/bin/python3
"""Start the app. Uses the system's Python, since that's where Lutris is installed."""

import sys

from lutris_game_importer.gui import main

if __name__ == "__main__":
    sys.exit(main())
