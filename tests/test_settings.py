import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lutris_game_importer.settings import Settings, settings_path


class SettingsTest(unittest.TestCase):
    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        environment = patch.dict("os.environ", {"XDG_CONFIG_HOME": temp_dir.name})
        environment.start()
        self.addCleanup(environment.stop)

    def write(self, text):
        settings_path().parent.mkdir(parents=True)
        settings_path().write_text(text, encoding="utf-8")

    def test_defaults(self):
        self.assertEqual(Settings.load(), Settings())
        self.assertFalse(settings_path().exists())

    def test_round_trip(self):
        settings = Settings(language="tr", last_folder="/oyunlar/ışık", menu_shortcuts=True)
        settings.save()
        self.assertEqual(Settings.load(), settings)
        self.assertEqual([path.name for path in Path(settings_path().parent).iterdir()], ["settings.json"])

    def test_damaged_file(self):
        for text in ("", "{", "[]", "null"):
            with self.subTest(text=text), self.assertNoLogs(level="ERROR"):
                settings_path().unlink(missing_ok=True)
                settings_path().parent.mkdir(parents=True, exist_ok=True)
                settings_path().write_text(text, encoding="utf-8")
                self.assertEqual(Settings.load(), Settings())

    def test_wrong_types_and_unknown_settings(self):
        self.write('{"desktop_shortcuts": "no", "menu_shortcuts": true, "proton": null, "other": 1}')
        self.assertEqual(Settings.load(), Settings(menu_shortcuts=True))


if __name__ == "__main__":
    unittest.main()
