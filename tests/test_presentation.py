import tempfile
import unittest
from pathlib import Path

from lutris_game_importer import i18n, presentation
from lutris_game_importer.presentation import ERROR, INFO, WARNING


class InstallButtonTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(i18n.set_language, i18n.current_language())
        i18n.set_language("en")

    def test_counts_the_selected_games(self):
        self.assertEqual(
            presentation.install_button(1, has_proton=True),
            presentation.InstallButton("Install 1 Game to Lutris", presentation.INSTALL),
        )
        self.assertEqual(presentation.install_button(5, has_proton=True).label, "Install 5 Games to Lutris")

    def test_nothing_selected(self):
        self.assertIsNone(presentation.install_button(0, has_proton=True).action)

    def test_stops_while_adding(self):
        self.assertEqual(
            presentation.install_button(3, has_proton=True, installing=True),
            presentation.InstallButton("Stop", presentation.STOP),
        )
        # Waits for the game being added, and can't be clicked meanwhile
        self.assertIsNone(presentation.install_button(3, has_proton=True, installing=True, stopping=True).action)

    def test_without_proton_leads_to_the_settings(self):
        for selected in (0, 3):
            button = presentation.install_button(selected, has_proton=False)
            self.assertEqual(button.action, presentation.CHOOSE_PROTON)
            self.assertEqual(button.label, "Choose a Proton Version…")


class FolderFromUrisTest(unittest.TestCase):
    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.folder = Path(temp_dir.name, "My Games")
        (self.folder / "Hades").mkdir(parents=True)
        (self.folder / "Hades" / "Hades.exe").touch()

    def test_folder(self):
        uri = (self.folder / "Hades").as_uri()
        self.assertEqual(presentation.folder_from_uris([uri]), self.folder / "Hades")

    def test_file_gives_its_folder(self):
        uri = (self.folder / "Hades" / "Hades.exe").as_uri()
        self.assertEqual(presentation.folder_from_uris([uri]), self.folder / "Hades")

    def test_file_in_a_layout_folder_gives_the_game_folder(self):
        (self.folder / "Hades" / "x64").mkdir()
        (self.folder / "Hades" / "x64" / "Hades.exe").touch()
        uri = (self.folder / "Hades" / "x64" / "Hades.exe").as_uri()
        self.assertEqual(presentation.folder_from_uris([uri]), self.folder / "Hades")

    def test_spaces_and_localhost(self):
        uri = "file://localhost" + self.folder.as_uri().removeprefix("file://")
        self.assertIn("%20", uri)
        self.assertEqual(presentation.folder_from_uris([uri]), self.folder)

    def test_skips_what_isnt_a_local_folder(self):
        uris = ["https://example.com/game", "file://server/share", (self.folder / "missing").as_uri()]
        self.assertIsNone(presentation.folder_from_uris(uris))
        self.assertEqual(presentation.folder_from_uris([*uris, self.folder.as_uri()]), self.folder)


class GameNameTest(unittest.TestCase):
    def test_tidies_the_name(self):
        self.assertEqual(presentation.game_name("  The Witcher 3:\tWild  Hunt ", "Witcher"), "The Witcher 3: Wild Hunt")

    def test_keeps_the_current_name_if_none_is_typed(self):
        self.assertEqual(presentation.game_name("   ", "Hades"), "Hades")


class InstallSummaryTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(i18n.set_language, i18n.current_language())
        i18n.set_language("en")

    def test_all_added(self):
        summary = presentation.install_summary(3, 0, desktop_shortcuts=True, lutris_running=False)
        self.assertEqual(summary.kind, INFO)
        self.assertEqual(summary.text, "Games added to Lutris: 3. Their icons are on the desktop.")

    def test_some_failed(self):
        summary = presentation.install_summary(2, 1, desktop_shortcuts=False, lutris_running=True)
        self.assertEqual(summary.kind, WARNING)
        self.assertIn("couldn't be added: 1", summary.text)
        self.assertIn("restart it", summary.text)
        self.assertNotIn("desktop", summary.text)

    def test_some_without_shortcuts(self):
        summary = presentation.install_summary(3, 0, desktop_shortcuts=True, lutris_running=False, incomplete=1)
        self.assertEqual(summary.kind, WARNING)
        self.assertEqual(
            summary.text,
            "Games added to Lutris: 3. Their icons are on the desktop. Games added without their icon or shortcuts: 1.",
        )
        summary = presentation.install_summary(1, 0, desktop_shortcuts=True, lutris_running=False, incomplete=1)
        self.assertNotIn("on the desktop", summary.text)

    def test_stopped(self):
        summary = presentation.install_summary(1, 0, desktop_shortcuts=False, lutris_running=False, stopped=4)
        self.assertEqual(summary.kind, WARNING)
        self.assertEqual(summary.text, "Games added to Lutris: 1. Games not added because you stopped: 4.")

    def test_all_failed(self):
        summary = presentation.install_summary(0, 2, desktop_shortcuts=True, lutris_running=True)
        self.assertEqual(summary.kind, ERROR)
        # Nothing was added, so there is nothing to see in Lutris or on the desktop
        self.assertEqual(summary.text, "Games that couldn't be added: 2.")


if __name__ == "__main__":
    unittest.main()
