"""Run with: python3 -m unittest"""

import gzip
import hashlib
import json
import shlex
import struct
import tempfile
import textwrap
import unittest
import zlib
from pathlib import Path
from unittest import mock

from lutris_game_importer import scanner
from lutris_game_importer.scanner import clean_name, find_games, read_epic_manifest, windows_args_to_posix


def fstring(text):
    """A string as Unreal Engine stores it."""
    if not text:
        return struct.pack("<i", 0)
    if text.isascii():
        return struct.pack("<i", len(text) + 1) + text.encode("ascii") + b"\0"
    return struct.pack("<i", -(len(text) + 1)) + text.encode("utf-16-le") + b"\0\0"


def epic_manifest(launch_exe, launch_command="", compressed=True):
    """A binary Epic manifest like the Epic Games Launcher keeps in a game's .egstore folder, with the
    metadata and none of the lists of chunks and files that follow it."""
    meta = struct.pack("<BIBI", 0, 18, 0, 0) + fstring("Fixture") + fstring("1.0.0-Windows")
    meta += fstring(launch_exe) + fstring(launch_command) + struct.pack("<I", 0) + fstring("") * 3
    body = struct.pack("<I", 4 + len(meta)) + meta + bytes(16)
    stored = zlib.compress(body) if compressed else body
    header = struct.pack("<4I", 0x44BEC00C, 41, len(body), len(stored)) + hashlib.sha1(body).digest()
    return header + struct.pack("<BI", int(compressed), 18) + stored


class ScannerTest(unittest.TestCase):
    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.root = Path(temp_dir.name).resolve()
        # Legendary and Heroic list their games outside of the folder that is scanned.
        config_dir = tempfile.TemporaryDirectory()
        self.addCleanup(config_dir.cleanup)
        self.legendary_file = Path(config_dir.name) / "installed.json"
        patcher = mock.patch.object(scanner, "legendary_installed_files", return_value=[self.legendary_file])
        patcher.start()
        self.addCleanup(patcher.stop)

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

    def write(self, path, data):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, bytes):
            file.write_bytes(data)
        else:
            file.write_text(data, encoding="utf-8")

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

    def test_epic_binary_manifest(self):
        self.add("HogwartsLegacy/HogwartsLegacy.exe", size=300_000)  # only starts the real game
        self.add("HogwartsLegacy/Phoenix/Binaries/Win64/HogwartsLegacy.exe", size=1000)
        manifest_exe = "Phoenix/Binaries/Win64/HogwartsLegacy.exe"
        self.write("HogwartsLegacy/.egstore/0A1B2C3D.manifest", epic_manifest(manifest_exe, "-SaveToUserDir"))
        self.write("HogwartsLegacy/.egstore/0A1B2C3D.mancpn", '{"AppName": "fa4240e57a3c46b39f169041b7811293"}')
        game = find_games(self.root)[0]
        self.assertEqual((game.name, game.store), ("HogwartsLegacy", "epic"))
        self.assertEqual(game.executables[0].path.relative_to(self.root / "HogwartsLegacy"), Path(manifest_exe))
        self.assertEqual(game.executables[0].args, "-SaveToUserDir")
        self.assertEqual(len(game.executables), 2)

    def test_epic_utf16_uncompressed_manifest_and_dlc(self):
        self.add("Game/Bin/Game.exe", "Game/Other.exe")
        self.write("Game/.egstore/AAAA.manifest", epic_manifest("BIN\\game.exe", '-lang=Türkçe "-name=A B"', False))
        self.write("Game/.egstore/BBBB.manifest", b"")  # a DLC's, which is smaller
        executable = find_games(self.root)[0].executables[0]
        self.assertEqual(executable.path, self.root / "Game/Bin/Game.exe")
        self.assertEqual(shlex.split(executable.args), ["-lang=Türkçe", "-name=A B"])

    def test_epic_json_manifest(self):
        manifest = {"AppNameString": "Old", "LaunchExeString": "x/Start.exe", "LaunchCommand": ""}
        self.write("Old Game/.egstore/C.manifest", json.dumps(manifest))
        self.add("Old Game/x/Start.exe", "Old Game/OldGame.exe")
        self.assertEqual(self.found(), {"Old Game": "Old Game/x/Start.exe"})

    def test_epic_damaged_manifest(self):
        self.write("Game/.egstore/D.manifest", b"\x0c\xc0\xbe\x44 not a manifest")
        self.add("Game/a/b/c/Game.exe")  # too deep to be recognized by its layout
        self.assertEqual(self.found(), {"Game": "Game/a/b/c/Game.exe"})

    def test_epic_games_launcher_list(self):
        games = "prefix/drive_c/Program Files/Epic Games"
        self.add(f"{games}/Min/x64/Hades.exe", f"{games}/Min/Hades.exe", f"{games}/Other/Other.exe")
        self.add(f"{games}/Wing/Bin/Wingspan.exe", f"{games}/Wing/Bin/Launcher.exe", f"{games}/Wing/Bin/Updater.exe")
        self.write(f"{games}/Min/.egstore/GUID1.mancpn", "{}")
        self.write(f"{games}/Wing/.egstore/GUID3.mancpn", "{}")
        self.write(f"{games}/Other/.egstore/GUID2.manifest", epic_manifest("Other.exe"))
        items = "prefix/drive_c/ProgramData/Epic/EpicGamesLauncher/Data/Manifests"
        item = {"AppName": "Min", "MainGameAppName": "Min", "InstallationGuid": "guid1", "DisplayName": "Hades®"}
        self.write(f"{items}/GUID1.item", json.dumps(item | {"LaunchExecutable": "x64\\Hades.exe"}))
        dlc = {"AppName": "Dlc", "MainGameAppName": "Min", "InstallationGuid": "GUID2", "DisplayName": "A DLC"}
        self.write(f"{items}/GUID2.item", json.dumps(dlc))
        # Some records leave the main game's name empty for the main game itself.
        base = {"AppName": "Wing", "MainGameAppName": "", "InstallationGuid": "GUID3", "DisplayName": "Wingspan",
                "LaunchExecutable": "Bin/Wingspan.exe"}
        self.write(f"{items}/GUID3.item", json.dumps(base))
        found = {
            "Hades": f"{games}/Min/x64/Hades.exe",
            "Other": f"{games}/Other/Other.exe",
            "Wingspan": f"{games}/Wing/Bin/Wingspan.exe",
        }
        self.assertEqual(self.found(games), found)

    def test_legendary_and_heroic(self):
        self.add("Heroic/Celeste/Bin/Celeste.exe", "Heroic/Celeste/Launcher.exe", "Heroic/Mac Game/Game.exe")
        installed = {
            "Salt": {"install_path": str(self.root / "Heroic/Celeste"), "title": "Celeste™", "is_dlc": False,
                     "executable": "Bin/Celeste.exe", "launch_parameters": "-windowed", "platform": "Windows"},
            "SaltDlc": {"install_path": str(self.root / "Heroic/Celeste"), "title": "Farewell", "is_dlc": True},
            "Mac": {"install_path": str(self.root / "Heroic/Mac Game"), "title": "On a Mac", "platform": "Mac"},
        }  # fmt: skip
        self.legendary_file.write_text(json.dumps(installed), encoding="utf-8")
        games = {game.name: game for game in find_games(self.root / "Heroic")}
        self.assertEqual(set(games), {"Celeste", "Mac Game"})
        self.assertEqual(games["Celeste"].executables[0].path, self.root / "Heroic/Celeste/Bin/Celeste.exe")
        self.assertEqual(games["Celeste"].executables[0].args, "-windowed")

    def test_damaged_legendary_list(self):
        self.legendary_file.write_text("[1, 2", encoding="utf-8")
        self.add("A/a.exe")
        self.assertEqual(self.found(), {"A": "A/a.exe"})

    def test_itch(self):
        self.add("celeste-classic/bin/game.exe", "celeste-classic/config.exe", size=1000)
        self.add("celeste-classic/game.exe", size=9000)  # a bigger one, where it would be guessed
        receipt = {"game": {"id": 1, "title": "Celeste Classic"}, "upload": {}, "files": ["bin/game.exe"]}
        self.write("celeste-classic/.itch/receipt.json.gz", gzip.compress(json.dumps(receipt).encode()))
        itch_toml = """
            [[actions]]
            name = "Website"
            path = "https://example.itch.io/celeste-classic"
            [[actions]]
            name = "Settings"
            path = "config.exe"
            [[actions]]
            name = "play"
            path = "bin\\\\game.exe"
            args = ["--fullscreen", "a b"]
            [[actions]]
            name = "play"
            path = "game.x86_64"
            platform = "linux"
        """
        self.write("celeste-classic/.itch.toml", textwrap.dedent(itch_toml))
        game = find_games(self.root)[0]
        self.assertEqual((game.name, game.store), ("Celeste Classic", "itch"))
        self.assertEqual([exe.path.name for exe in game.executables], ["game.exe", "config.exe", "game.exe"])
        self.assertEqual(game.executables[0].path, self.root / "celeste-classic/bin/game.exe")
        self.assertEqual(shlex.split(game.executables[0].args), ["--fullscreen", "a b"])

    def test_itch_receipt_only(self):
        self.add("some-game/SomeGame.exe")
        receipt = {"game": {"title": "Some Game™: Deluxe"}}
        self.write("some-game/.itch/receipt.json.gz", gzip.compress(json.dumps(receipt).encode()))
        self.write("some-game/.itch.toml", "this isn't [toml")
        self.assertEqual(self.found(), {"Some Game: Deluxe": "some-game/SomeGame.exe"})

    def test_read_epic_manifest(self):
        self.assertEqual(read_epic_manifest(epic_manifest("a.exe", "-x")), ("a.exe", "-x"))
        self.assertEqual(read_epic_manifest(epic_manifest("", "", compressed=False)), ("", ""))
        with self.assertRaises(ValueError):
            read_epic_manifest(bytes(64))

    def test_unity(self):
        self.add("Hollow Knight/hollow_knight.exe", "Hollow Knight/hollow_knight_Data/x")
        self.add("Hollow Knight/UnityCrashHandler64.exe", size=2_000_000)
        self.assertEqual(self.found(), {"Hollow Knight": "Hollow Knight/hollow_knight.exe"})

    def test_unreal(self):
        self.add("Deep Game/Engine/Binaries/ThirdParty/x.exe", "Deep Game/Engine/Extras/Redist/UE4PrereqSetup_x64.exe")
        self.add("Deep Game/DG/Binaries/Win64/DG-Win64-Shipping.exe", size=90_000)
        self.assertEqual(self.found(), {"Deep Game": "Deep Game/DG/Binaries/Win64/DG-Win64-Shipping.exe"})

    def test_links_in_loops(self):
        """Links that lead back up, or to themselves, must not stop the scan."""
        self.add("A/a.exe", "B/b.exe", "Game/x64/game.exe", "Broken/x64/broken.exe")
        (self.root / "Game/bin").mkdir()
        (self.root / "Game/bin/game").symlink_to("..")
        (self.root / "Broken/x64/loop").symlink_to("loop")
        found = {"A": "A/a.exe", "B": "B/b.exe", "Game": "Game/x64/game.exe", "Broken": "Broken/x64/broken.exe"}
        self.assertEqual(self.found(), found)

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

    def test_source_is_a_wine_prefix(self):
        """A store's launcher in Wine installs its games inside its prefix, next to Wine's own programs."""
        drive_c = "prefix/drive_c"
        self.add(
            f"{drive_c}/Program Files/Epic Games/Hades/x64/Hades.exe",
            f"{drive_c}/Program Files (x86)/Epic Games/Launcher/Portal/Binaries/Win64/EpicGamesLauncher.exe",
            f"{drive_c}/Program Files (x86)/GOG Galaxy/GOG Galaxy Notifications Renderer.exe",
            f"{drive_c}/Program Files (x86)/Steam/steam.exe",
            f"{drive_c}/Program Files/Internet Explorer/iexplore.exe",
            f"{drive_c}/Program Files/Windows NT/Accessories/wordpad.exe",
            f"{drive_c}/GOG Games/Celeste/Celeste.exe",
            f"{drive_c}/windows/notepad.exe",
            f"{drive_c}/windows/system32/cmd.exe",
        )
        found = {
            "Celeste": f"{drive_c}/GOG Games/Celeste/Celeste.exe",
            "Hades": f"{drive_c}/Program Files/Epic Games/Hades/x64/Hades.exe",
        }
        self.assertEqual(self.found("prefix"), found)
        self.assertEqual(self.found(drive_c), found)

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
