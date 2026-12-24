import unittest
from types import SimpleNamespace

from lutris_game_importer import i18n
from lutris_game_importer.game_proton import GameProton
from lutris_game_importer.presentation import short_proton_labels


def version(name, short_label=None, build=""):
    label = f"{name} ({build})" if build else name
    return SimpleNamespace(name=name, build=build, label=label, short_label=short_label or name)


CACHYOS = version("proton-cachyos-slr", "Proton-CachyOS 11.0", "11.0-20261015")
CACHYOS_V3 = version("proton-cachyos-slr-v3", "Proton-CachyOS 11.0", "11.0-20261015")
GE = version("GE-Proton11-3")
OLD_GE = version("GE-Proton10-34")
VERSIONS = [CACHYOS, CACHYOS_V3, GE, OLD_GE]


class GameProtonTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(i18n.set_language, i18n.current_language())
        i18n.set_language("en")

    def refresh(self, proton, default=CACHYOS, versions=VERSIONS):
        proton.refresh(versions, default, short_proton_labels(versions, CACHYOS))
        return proton

    def test_default(self):
        proton = self.refresh(GameProton())
        self.assertIs(proton.version, CACHYOS)
        self.assertFalse(proton.is_different)
        self.assertEqual(proton.text(selected=True), "Proton-CachyOS 11.0")

    def test_default_changes(self):
        """A game follows the default, unless it has a version of its own."""
        follows, own = self.refresh(GameProton()), self.refresh(GameProton())
        own.choose(OLD_GE.name)
        for proton in (follows, own):
            self.refresh(proton, default=GE)
        self.assertIs(follows.version, GE)
        self.assertIs(own.version, OLD_GE)
        self.assertTrue(own.is_different)

    def test_own_version_becomes_the_default(self):
        """It's no exception then, but still the one chosen for this game if the default changes again."""
        proton = self.refresh(GameProton())
        proton.choose(GE.name)
        self.refresh(proton, default=GE)
        self.assertFalse(proton.is_different)
        self.assertEqual(proton.choice, "")
        self.refresh(proton, default=CACHYOS)
        self.assertIs(proton.version, GE)
        self.assertTrue(proton.is_different)
        self.assertEqual(proton.choice, GE.name)

    def test_back_to_the_default(self):
        proton = self.refresh(GameProton())
        proton.choose(GE.name)
        proton.choose("")
        self.assertIs(proton.version, CACHYOS)
        self.assertIs(self.refresh(proton, default=OLD_GE).version, OLD_GE)

    def test_choices(self):
        """The default comes first, and isn't listed a second time under its own name."""
        self.assertEqual(
            list(self.refresh(GameProton()).choices().items()),
            [
                ("", "Default (Proton-CachyOS 11.0)"),
                ("proton-cachyos-slr-v3", "proton-cachyos-slr-v3 (11.0-20261015)"),
                ("GE-Proton11-3", "GE-Proton11-3"),
                ("GE-Proton10-34", "GE-Proton10-34"),
            ],
        )

    def test_removed_version(self):
        proton = self.refresh(GameProton())
        proton.choose(GE.name)
        self.refresh(proton, versions=[CACHYOS, OLD_GE])
        self.assertIs(proton.version, CACHYOS)
        self.assertEqual(proton.removed, "GE-Proton11-3")
        # Still worth saying after the next look, until another choice is made
        self.refresh(proton, versions=[CACHYOS, OLD_GE])
        self.assertEqual(proton.removed, "GE-Proton11-3")
        proton.choose(OLD_GE.name)
        self.assertEqual(proton.removed, "")

    def test_without_a_default(self):
        proton = self.refresh(GameProton(), default=None, versions=[GE])
        self.assertIsNone(proton.version)
        self.assertFalse(proton.is_different)
        self.assertEqual(proton.choices(), {})
        self.assertEqual(proton.text(selected=True), "")

    def test_game_in_lutris(self):
        """It shows the version it has until it is selected, which gives it another one."""
        proton = self.refresh(GameProton(in_lutris=True, current=CACHYOS_V3.name))
        self.assertEqual(proton.text(selected=False), "proton-cachyos-slr-v3")
        self.assertEqual(proton.text(selected=True), "Proton-CachyOS 11.0")
        self.assertEqual(proton.update_text(), "Instead of proton-cachyos-slr-v3")
        proton.choose(CACHYOS_V3.name)
        self.assertEqual(proton.update_text(), "Has this version already")

    def test_game_in_lutris_with_a_version_that_is_not_installed(self):
        proton = self.refresh(GameProton(in_lutris=True, current="GE-Proton9-1"))
        self.assertEqual(proton.text(selected=False), "GE-Proton9-1")

    def test_game_in_lutris_without_a_known_version(self):
        proton = self.refresh(GameProton(in_lutris=True))
        self.assertEqual(proton.text(selected=False), "")
        self.assertEqual(proton.text(selected=True), "Proton-CachyOS 11.0")
        self.assertEqual(proton.update_text(), "Its Proton version will be updated")
        self.assertEqual(proton.update_text(done=True), "Its Proton version was updated")


if __name__ == "__main__":
    unittest.main()
