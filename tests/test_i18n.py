import re
import unittest
from pathlib import Path
from string import Formatter
from unittest.mock import patch

from lutris_game_importer import i18n


def placeholders(text):
    return {field for _literal, field, _spec, _conversion in Formatter().parse(text) if field is not None}


class I18nTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(i18n.set_language, i18n.current_language())

    def test_languages_are_complete(self):
        english = i18n._load("en")
        for language in i18n.available_languages():
            with self.subTest(language=language):
                texts = i18n._load(language)
                self.assertEqual(texts.keys(), english.keys())
                for key, text in texts.items():
                    self.assertTrue(text)
                    self.assertEqual(placeholders(text), placeholders(english[key]), key)

    def test_texts_match_those_used(self):
        sources = [path.read_text(encoding="utf-8") for path in Path(i18n.__file__).parent.glob("*.py")]
        used = set(re.findall(r'\bt\(\s*"(\w+)"', "\n".join(sources)))
        self.assertEqual(used | {"language_name"}, set(i18n._load("en")))

    def test_system_language(self):
        for environment, expected in (
            ({"LANG": "tr_TR.UTF-8"}, "tr"),
            ({"LANG": "tr_TR.UTF-8", "LC_MESSAGES": "en_US.UTF-8"}, "en"),
            ({"LANG": "en_US.UTF-8", "LANGUAGE": "xx:tr"}, "tr"),
            ({"LANG": "xx_XX.UTF-8"}, "en"),
            ({"LANG": "C.UTF-8"}, "en"),
            ({}, "en"),
        ):
            with self.subTest(environment=environment), patch.dict("os.environ", environment, clear=True):
                self.assertEqual(i18n.system_language(), expected)

    def test_unknown_language_follows_system(self):
        with patch.dict("os.environ", {"LANG": "tr_TR.UTF-8"}, clear=True):
            i18n.set_language("xx")
        self.assertEqual(i18n.current_language(), "tr")


if __name__ == "__main__":
    unittest.main()
