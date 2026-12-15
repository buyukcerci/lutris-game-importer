import unittest

from lutris_game_importer import i18n, presentation
from lutris_game_importer.presentation import ERROR, INFO, WARNING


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
