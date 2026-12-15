"""Run with: python3 -m unittest"""

import json
import shlex
import tempfile
import unittest
from pathlib import Path

from lutris_game_importer.scanner import clean_name, find_games, windows_args_to_posix


class ScannerTest(unittest.TestCase):
    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.root = Path(temp_dir.name).resolve()

    def add(self, *paths, size=1000):
        for path in paths:
            file = self.root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b"\0" * size)

    def add_gog(self, folder, game_id, name, tasks, root_id=None, encoding="utf-8"):
        info = {"gameId": game_id, "rootGameId": root_id or game_id, "name": name, "playTasks": tasks}
        path = self.root / folder / f"goggame-{game_id}.info"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(info), encoding=encoding)

    def found(self, source=""):
        """Map the names of the games found to their preferred executable."""
        return {
            game.name: str(game.executables[0].path.relative_to(self.root)) for game in find_games(self.root / source)
        }

    def test_gog_primary_task(self):
        self.add("Witcher/bin/x64/witcher3.exe", "Witcher/Launcher.exe", "Witcher/unins000.exe")
        tasks = [
            {"type": "URLTask", "link": "http://example.com"},
            {"type": "FileTask", "category": "launcher", "path": "Launcher.exe"},
            # Windows ignores case, Linux doesn't
            {"type": "FileTask", "category": "game", "isPrimary": True, "path": "BIN\\X64\\Witcher3.exe"},
        ]
        self.add_gog("Witcher", "1", "The Witcher® 3: Wild Hunt", tasks, encoding="utf-8-sig")
        self.add_gog("Witcher", "0", "Some DLC", [], root_id="1")
        self.assertEqual(self.found(), {"The Witcher 3: Wild Hunt": "Witcher/bin/x64/witcher3.exe"})
        self.assertEqual(len(find_games(self.root)[0].executables), 2)

    def test_gog_dosbox_arguments(self):
        self.add("Rayman/DOSBOX/dosbox.exe", "Rayman/dosboxRayman.conf")
        arguments = '-conf "..\\dosbox Rayman.conf" -noconsole'
        task = {"type": "FileTask", "isPrimary": True, "path": "DOSBOX\\dosbox.exe", "arguments": arguments}
        self.add_gog("Rayman", "2", "Rayman", [task | {"workingDir": "."}])
        executable = find_games(self.root)[0].executables[0]
        self.assertEqual(shlex.split(executable.args), ["-conf", "..\\dosbox Rayman.conf", "-noconsole"])

    def test_gog_damaged_info(self):
        self.add("Game A/goggame-3.info", "Game A/GameA.exe")
        self.assertEqual(self.found(), {"Game A": "Game A/GameA.exe"})

    def test_gog_task_outside_of_game(self):
        self.add("evil.exe", "Game/Game.exe")
        self.add_gog("Game", "4", "Game", [{"type": "FileTask", "isPrimary": True, "path": "..\\evil.exe"}])
        self.assertEqual(self.found(), {"Game": "Game/Game.exe"})

    def test_unity(self):
        self.add("Hollow Knight/hollow_knight.exe", "Hollow Knight/hollow_knight_Data/x")
        self.add("Hollow Knight/UnityCrashHandler64.exe", size=2_000_000)
        self.assertEqual(self.found(), {"Hollow Knight": "Hollow Knight/hollow_knight.exe"})

    def test_unreal(self):
        self.add("Deep Game/Engine/Binaries/ThirdParty/x.exe", "Deep Game/Engine/Extras/Redist/UE4PrereqSetup_x64.exe")
        self.add("Deep Game/DG/Binaries/Win64/DG-Win64-Shipping.exe", size=90_000)
        self.assertEqual(self.found(), {"Deep Game": "Deep Game/DG/Binaries/Win64/DG-Win64-Shipping.exe"})

    def test_nested_binary_prefers_64_bit(self):
        self.add("Some Game/bin/x86/SomeGame.exe", "Some Game/bin/x64/SomeGame.exe")
        self.assertEqual(self.found(), {"Some Game": "Some Game/bin/x64/SomeGame.exe"})

    def test_helpers_lose_even_if_larger(self):
        self.add("Celeste/Celeste.exe")
        self.add("Celeste/Launcher.exe", "Celeste/CelesteConfig.exe", "Celeste/DedicatedServer.exe", size=5_000_000)
        self.assertEqual(self.found(), {"Celeste": "Celeste/Celeste.exe"})

    def test_extras_are_not_the_game(self):
        self.add("Robot Core VI/Extras/RC Digital Artbook and Soundtrack.exe", size=600_000)
        self.add("Robot Core VI/Extras/RC Digital Artbook and Soundtrack_Data/x")  # made with Unity
        self.add("Robot Core VI/Game/robotcore6.exe")
        self.assertEqual(self.found(), {"Robot Core VI": "Robot Core VI/Game/robotcore6.exe"})

    def test_ost_within_a_word_is_not_an_extra(self):
        self.add("Frontier/LostGhost.exe", size=9000)
        self.add("Frontier/Frontier OST.exe", size=900_000)
        self.assertEqual(self.found(), {"Frontier": "Frontier/LostGhost.exe"})

    def test_unlikely_word_in_title(self):
        self.add("Map Editor Story/MapEditorStory.exe", "Map Editor Story/other.exe")
        self.assertEqual(self.found(), {"Map Editor Story": "Map Editor Story/MapEditorStory.exe"})

    def test_crash_bandicoot_is_not_a_crash_handler(self):
        self.add("Crash Bandicoot/CrashBandicootNSaneTrilogy.exe")
        self.assertIn("Crash Bandicoot", self.found())

    def test_library_with_stray_files(self):
        self.add("setup_game_1.0.exe", "stray.exe", "A/a.exe", "Store/B/b.exe", "C/c.exe", "Docs/readme.txt")
        self.assertEqual(set(self.found()), {"A", "B", "C"})

    def test_source_is_a_game(self):
        self.add("My Game/MyGame.exe", "My Game/bin/helper.exe")
        self.assertEqual(self.found("My Game"), {"My Game": "My Game/MyGame.exe"})

    def test_skips_prefixes_installers_and_link_loops(self):
        self.add("Prefixes/x/drive_c/windows/notepad.exe", "Redist/vcredist_x64.exe", "Old/setup.exe", "A/a.exe")
        (self.root / "loop").symlink_to(self.root)
        self.assertEqual(set(self.found()), {"A"})

    def test_empty(self):
        self.assertEqual(self.found(), {})

    def test_clean_name(self):
        self.assertEqual(clean_name("Hollow-Knight-Silksong"), "Hollow Knight Silksong")
        self.assertEqual(clean_name("Some_Game v1.2.3"), "Some Game")
        self.assertEqual(clean_name("Spider-Man 2 (GOG)"), "Spider-Man 2")

    def test_windows_args(self):
        self.assertEqual(shlex.split(windows_args_to_posix('-a="C:\\x y" b\\c')), ["-a=C:\\x y", "b\\c"])
        self.assertEqual(windows_args_to_posix(""), "")


if __name__ == "__main__":
    unittest.main()
