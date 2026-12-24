import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from lutris_game_importer import i18n, presentation
from lutris_game_importer.presentation import Result


class EnglishTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(i18n.set_language, i18n.current_language())
        i18n.set_language("en")


class BottomBarTest(unittest.TestCase):
    def test_before_adding(self):
        self.assertEqual(presentation.bottom_bar(3, has_proton=True), presentation.INSTALL)
        self.assertEqual(presentation.bottom_bar(0, has_proton=True), presentation.INSTALL)
        for selected in (0, 3):
            self.assertEqual(presentation.bottom_bar(selected, has_proton=False), presentation.NO_PROTON)

    def test_while_adding(self):
        # Even if Proton is removed meanwhile, or there is the result of the last time
        self.assertEqual(
            presentation.bottom_bar(3, has_proton=False, installing=True, has_result=True), presentation.PROGRESS
        )

    def test_result_stays_until_other_games_are_selected(self):
        self.assertEqual(presentation.bottom_bar(0, has_proton=True, has_result=True), presentation.RESULT)
        self.assertEqual(presentation.bottom_bar(1, has_proton=True, has_result=True), presentation.INSTALL)


class TextsTest(EnglishTest):
    def test_install_label_counts_the_selected_games(self):
        self.assertEqual(presentation.install_label(0), "Add to Lutris")
        self.assertEqual(presentation.install_label(1), "Add 1 game to Lutris")
        self.assertEqual(presentation.install_label(5), "Add 5 games to Lutris")

    def test_found(self):
        self.assertEqual(presentation.found_title(1), "1 game found")
        self.assertEqual(presentation.found_title(8), "8 games found")

    def test_selection(self):
        self.assertEqual(presentation.selection_text(1, new=4), "1 game selected")
        self.assertEqual(presentation.selection_text(4, new=4), "4 games selected")
        self.assertEqual(presentation.selection_text(0, new=4), "Select those you want to add")
        # Nothing to do, though the games can be selected to update their Proton version
        self.assertEqual(presentation.selection_text(0, new=0), "All of them are in Lutris already")
        self.assertEqual(presentation.selection_text(2, new=0), "2 games selected")

    def test_selection_with_other_proton_versions(self):
        self.assertEqual(presentation.selection_text(4, new=4, different=1), "4 games selected · 1 with another Proton")
        self.assertEqual(presentation.selection_text(0, new=4, different=0), "Select those you want to add")

    def test_initial(self):
        self.assertEqual(presentation.initial("hades"), "H")
        self.assertEqual(presentation.initial("[prototype]"), "P")
        self.assertEqual(presentation.initial("1954"), "1")
        self.assertEqual(presentation.initial("***"), "?")

    def test_error_text(self):
        error = OSError(28, "No space left on device", "/games/x")
        self.assertEqual(presentation.error_text(error), "No space left on device")
        self.assertEqual(presentation.error_text(ValueError("Something else")), "Something else")
        self.assertEqual(presentation.error_text(KeyError()), "KeyError")


class ProtonChoicesTest(EnglishTest):
    CACHYOS = SimpleNamespace(
        name="proton-cachyos-slr",
        build="11.0-20261015",
        label="proton-cachyos-slr (11.0-20261015)",
        short_label="Proton-CachyOS 11.0",
    )
    GE = SimpleNamespace(name="GE-Proton11-3", build="", label="GE-Proton11-3", short_label="GE-Proton11-3")

    def test_latest_comes_first(self):
        choices, chosen, short_labels = presentation.proton_choices([self.CACHYOS, self.GE], self.CACHYOS, "")
        self.assertEqual(
            list(choices.items()),
            [
                ("", "Latest Proton-CachyOS (11.0-20261015)"),
                ("proton-cachyos-slr", "proton-cachyos-slr (11.0-20261015)"),
                ("GE-Proton11-3", "GE-Proton11-3"),
            ],
        )
        self.assertEqual(chosen, "")
        self.assertEqual(short_labels[""], "Proton-CachyOS 11.0")

    def test_chosen_version(self):
        _choices, chosen, _labels = presentation.proton_choices([self.CACHYOS, self.GE], self.CACHYOS, self.GE.name)
        self.assertEqual(chosen, self.GE.name)

    def test_removed_version_is_replaced_by_the_latest(self):
        self.assertEqual(presentation.proton_choices([self.CACHYOS], self.CACHYOS, "GE-Proton11-3")[1], "")

    def test_without_proton_cachyos(self):
        choices, chosen, short_labels = presentation.proton_choices([self.GE], None, "")
        self.assertEqual(choices[""], "Latest Proton-CachyOS (not installed)")
        self.assertEqual(chosen, "")
        self.assertNotIn("", short_labels)

    def test_builds_of_the_same_version_can_be_told_apart(self):
        other = SimpleNamespace(**{**vars(self.CACHYOS), "name": "proton-cachyos-slr-v3"})
        self.assertEqual(
            presentation.short_proton_labels([self.CACHYOS, other, self.GE], self.CACHYOS),
            {
                "proton-cachyos-slr": "Proton-CachyOS 11.0",
                "proton-cachyos-slr-v3": "proton-cachyos-slr-v3",
                "GE-Proton11-3": "GE-Proton11-3",
            },
        )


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


class InstallSummaryTest(EnglishTest):
    def test_all_added(self):
        summary = presentation.install_summary(Result(added=3, desktop_shortcuts=True))
        self.assertEqual(summary.title, "3 games added to Lutris")
        self.assertEqual(summary.text, "Their icons are on the desktop.")
        self.assertEqual(presentation.install_summary(Result(added=1)).title, "1 game added to Lutris")

    def test_nothing_to_add_to_the_title(self):
        self.assertEqual(presentation.install_summary(Result(added=3)).text, "")

    def test_some_failed(self):
        summary = presentation.install_summary(Result(added=2, failed=1, lutris_running=True))
        self.assertEqual(summary.title, "2 games added to Lutris")
        self.assertIn("couldn't be added: 1", summary.text)
        self.assertIn("restart it", summary.text)
        self.assertNotIn("desktop", summary.text)

    def test_some_without_shortcuts(self):
        summary = presentation.install_summary(Result(added=3, incomplete=1, desktop_shortcuts=True))
        self.assertEqual(
            summary.text, "Their icons are on the desktop. Games added without their icon or shortcuts: 1."
        )
        summary = presentation.install_summary(Result(added=1, incomplete=1, desktop_shortcuts=True))
        self.assertNotIn("on the desktop", summary.text)

    def test_stopped(self):
        summary = presentation.install_summary(Result(added=1, stopped=4))
        self.assertEqual(summary.text, "Games not added because you stopped: 4.")

    def test_all_failed(self):
        summary = presentation.install_summary(Result(added=0, failed=2, desktop_shortcuts=True, lutris_running=True))
        self.assertEqual(summary.title, "No games were added")
        # Nothing was added, so there is nothing to see in Lutris or on the desktop
        self.assertEqual(summary.text, "Games that couldn't be added: 2.")


if __name__ == "__main__":
    unittest.main()
