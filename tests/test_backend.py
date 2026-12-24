"""Tests of backend.py with stand-ins for Lutris' modules (see fake_lutris.py)."""

import tempfile
import unittest
from pathlib import Path

from lutris_game_importer import i18n
from lutris_game_importer.scanner import Executable, GameCandidate
from lutris_game_importer.settings import Settings

from .fake_lutris import FakeLutris


class BackendTest(unittest.TestCase):
    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.root = Path(temp_dir.name).resolve()
        self.games_dir = self.root / "Games"
        self.lutris = FakeLutris(self.root / "lutris")
        self.addCleanup(i18n.set_language, i18n.current_language())
        i18n.set_language("en")

    def backend(self):
        return self.lutris.import_backend(self)

    def candidate(self, name, exe="game.exe"):
        directory = self.games_dir / name
        (directory / exe).parent.mkdir(parents=True, exist_ok=True)
        (directory / exe).touch()
        return GameCandidate(name, directory, [Executable(directory / exe)])

    def options(self):
        return Settings(prefixes_folder=str(self.root / "Prefixes"), desktop_shortcuts=True, menu_shortcuts=False)

    # --- Which Lutris can be used ---

    def test_supported_lutris(self):
        self.backend().initialize()

    def test_old_lutris(self):
        self.lutris.version = "0.5.19"
        backend = self.backend()
        with self.assertRaises(backend.LutrisTooOld):
            backend.initialize()

    def test_very_old_lutris_without_modules(self):
        """Lutris 0.5.10 of Ubuntu 22.04 has no proton module. That it is too old is what to say."""
        self.lutris.version = "0.5.10"
        self.lutris.missing_modules = {"lutris.util.wine.proton"}
        backend = self.backend()
        with self.assertRaises(backend.LutrisTooOld):
            backend.initialize()

    def test_supported_lutris_without_modules(self):
        self.lutris.missing_modules = {"lutris.util.wine.proton"}
        backend = self.backend()
        with self.assertRaises(ImportError):
            backend.initialize()

    # --- Games in Lutris already ---

    def test_find_existing_game(self):
        game = self.candidate("Hades", "x64/Hades.exe")
        self.lutris.add_game("Other", self.games_dir / "Other/other.exe")
        game_id = self.lutris.add_game("Hades", game.directory / "x64/Hades.exe")
        existing = self.backend().find_existing_game(game)
        self.assertEqual(existing.id, game_id)
        self.assertEqual(existing.executable, game.directory / "x64/Hades.exe")

    def test_find_existing_game_by_relative_exe(self):
        game = self.candidate("Hades")
        game_id = self.lutris.add_game("Hades", "game.exe", directory=str(game.directory))
        self.assertEqual(self.backend().find_existing_game(game).id, game_id)

    def test_proton_version_of_existing_games(self):
        games = [self.candidate(name) for name in ("Hades", "Celeste", "Doom")]
        self.lutris.add_game("Hades", games[0].directory / "game.exe", version="GE-Proton11-3")
        self.lutris.add_game("Celeste", games[1].directory / "game.exe")
        self.lutris.add_game("Doom", games[2].directory / "game.exe", runner="linux", version="1.0")
        backend = self.backend()
        self.assertEqual([backend.find_existing_game(game).proton for game in games], ["GE-Proton11-3", "", ""])

    def test_uninstalled_and_unknown_games_are_not_found(self):
        game = self.candidate("Hades")
        self.lutris.add_game("Hades", game.directory / "game.exe", installed=False)
        self.lutris.add_game("Hades 2", self.games_dir / "Hades 2/game.exe")
        self.lutris.add_game("No exe", "")
        self.assertIsNone(self.backend().find_existing_game(game))

    def test_scan_reads_lutris_once(self):
        """Each game's config is a file, which was read again for every game found."""
        games = [self.candidate(f"Game {number}") for number in range(5)]
        for number in range(20):
            self.lutris.add_game(f"Lutris {number}", self.root / f"elsewhere/{number}/game.exe")
        game_id = self.lutris.add_game("Game 3", games[3].directory / "game.exe")
        backend = self.backend()
        executables = backend.installed_executables()
        found = [backend.find_existing_game(game, executables) for game in games]
        self.assertEqual([game and game.id for game in found], [None, None, None, game_id, None])
        self.assertEqual(self.lutris.config_reads, 21)

    # --- Adding games ---

    def test_install_game(self):
        game = self.candidate("Hades")
        backend = self.backend()
        installed = backend.install_game(game, game.executables[0], backend.ProtonVersion("proton", "", ()), self.options())
        self.assertEqual(installed.missing, "")
        self.assertEqual(self.lutris.games[0]["name"], "Hades")
        self.assertEqual(backend.find_existing_game(game).id, installed.game.id)
        self.assertEqual(backend.find_existing_game(game).proton, "proton")
        self.assertTrue(Path(self.lutris.data_dir / "Desktop" / f"net.lutris.hades-{installed.game.id}.desktop").exists())

    def test_game_in_lutris_despite_failed_shortcuts(self):
        """Once the game is saved, a failed shortcut must not make it look as if it wasn't added."""
        game = self.candidate("Hades")
        self.lutris.shortcut_error = PermissionError("Desktop is read-only")
        backend = self.backend()
        with self.assertLogs("lutris_game_importer.backend", level="WARNING"):
            installed = backend.install_game(
                game, game.executables[0], backend.ProtonVersion("proton", "", ()), self.options()
            )
        self.assertEqual(installed.missing, backend.SHORTCUTS)
        self.assertIn("read-only", installed.details)
        self.assertEqual(len(self.lutris.games), 1)

    def test_game_in_lutris_despite_failed_icon(self):
        game = self.candidate("Hades")
        self.lutris.icon_error = OSError("damaged executable")
        backend = self.backend()
        with self.assertLogs("lutris_game_importer.backend", level="WARNING"):
            installed = backend.install_game(
                game, game.executables[0], backend.ProtonVersion("proton", "", ()), self.options()
            )
        self.assertEqual(installed.missing, backend.ICON)
        self.assertEqual(installed.details, "damaged executable")

    def test_game_with_other_runner_is_not_changed(self):
        game = self.candidate("Hades")
        self.lutris.add_game("Hades", game.directory / "game.exe", runner="linux")
        backend = self.backend()
        with self.assertRaises(backend.BackendError):
            backend.install_game(game, game.executables[0], backend.ProtonVersion("proton", "", ()), self.options())

    def test_proton_labels(self):
        proton_version = self.backend().ProtonVersion
        version = proton_version("proton-cachyos-slr", "11.0-20261015", ())
        self.assertEqual(version.label, "proton-cachyos-slr (11.0-20261015)")
        self.assertEqual(version.short_label, "Proton-CachyOS 11.0")
        # Others go by their name, as does a Proton-CachyOS whose build is unknown
        self.assertEqual(proton_version("GE-Proton11-3", "", ()).short_label, "GE-Proton11-3")
        self.assertEqual(proton_version("proton-cachyos-slr", "", ()).short_label, "proton-cachyos-slr")

    def test_lutris_without_a_launcher(self):
        backend = self.backend()
        self.assertTrue(backend.can_open_lutris())
        backend.Gio.DesktopAppInfo.new.side_effect = TypeError("constructor returned NULL")
        self.assertFalse(backend.can_open_lutris())
        self.assertFalse(backend.open_lutris())

    def test_unique_slug(self):
        self.lutris.add_game("Hades", "", slug="hades")
        self.lutris.add_game("Hades", "", slug="hades-2")
        self.lutris.add_game("Celeste", "", slug="celeste", installed=False)
        backend = self.backend()
        self.assertEqual(backend._unique_slug("Hades"), "hades-3")
        # Lutris takes over a game that was uninstalled, rather than adding it again
        self.assertEqual(backend._unique_slug("Celeste"), "celeste")


if __name__ == "__main__":
    unittest.main()
