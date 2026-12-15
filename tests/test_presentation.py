import unittest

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

    def test_without_proton_leads_to_the_settings(self):
        for selected in (0, 3):
            button = presentation.install_button(selected, has_proton=False)
            self.assertEqual(button.action, presentation.CHOOSE_PROTON)
            self.assertEqual(button.label, "Choose a Proton Version…")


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

    def test_all_failed(self):
        summary = presentation.install_summary(0, 2, desktop_shortcuts=True, lutris_running=True)
        self.assertEqual(summary.kind, ERROR)
        # Nothing was added, so there is nothing to see in Lutris or on the desktop
        self.assertEqual(summary.text, "Games that couldn't be added: 2.")


if __name__ == "__main__":
    unittest.main()
