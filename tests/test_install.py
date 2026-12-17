import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

INSTALL_SCRIPT = Path(__file__).parent.parent / "install.sh"

STRING_ESCAPES = {"s": " ", "n": "\n", "t": "\t", "r": "\r", "\\": "\\"}


def desktop_string(value):
    """Read a value of the kind string from a .desktop file, as the desktop does."""
    result, chars = "", iter(value)
    for char in chars:
        result += STRING_ESCAPES[next(chars)] if char == "\\" else char
    return result


def exec_args(value):
    """Split the Exec key of a .desktop file into the program and its arguments, following
    the Desktop Entry Specification. Fails on what the specification doesn't allow."""
    args, current, quoted, in_arg = [], "", False, False
    chars = iter(desktop_string(value))
    for char in chars:
        if quoted:
            if char == '"':
                quoted = False
            elif char == "\\":
                escaped = next(chars)
                if escaped not in '"`$\\':
                    raise ValueError(f"\\{escaped} in quotes")
                current += escaped
            elif char in "`$":
                raise ValueError(f"unescaped {char} in quotes")
            elif char == "%":
                if next(chars) != "%":
                    raise ValueError("field code in quotes")
                current += "%"
            else:
                current += char
        elif char == " ":
            if in_arg:
                args.append(current)
            current, in_arg = "", False
        elif char == '"':
            quoted = in_arg = True
        elif char == "%":
            if next(chars) != "%":
                raise ValueError("field code")
            current, in_arg = current + "%", True
        elif char in '\\`$\'><~|&;*?#()':
            raise ValueError(f"reserved {char} outside of quotes")
        else:
            current, in_arg = current + char, True
    if quoted:
        raise ValueError("unfinished quotes")
    if in_arg:
        args.append(current)
    return args


@unittest.skipUnless(os.path.exists("/usr/bin/python3"), "install.sh runs /usr/bin/python3")
class InstallScriptTest(unittest.TestCase):
    """Runs install.sh with stand-ins for Lutris' modules and the flatpak command."""

    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.root = Path(temp_dir.name)
        self.home = self.root / "home"
        self.modules = self.root / "modules"
        self.bin = self.root / "bin"
        for folder in (self.home, self.modules, self.bin):
            folder.mkdir()
        # Keeps out a Lutris that is really installed, both the system's and the Flatpak
        (self.modules / "lutris.py").write_text("raise ImportError\n", encoding="utf-8")
        for tool in ("cat", "chmod", "cp", "dirname", "mkdir", "python3", "rm"):
            path = next(f"{folder}/{tool}" for folder in ("/usr/bin", "/bin") if os.path.exists(f"{folder}/{tool}"))
            (self.bin / tool).symlink_to(path)

    def add_native_lutris(self, version):
        for name in ("gi", "PIL"):
            (self.modules / f"{name}.py").touch()
        (self.modules / "lutris.py").write_text(f"__version__ = {version!r}\n", encoding="utf-8")

    def add_flatpak_lutris(self):
        flatpak = self.bin / "flatpak"
        flatpak.write_text('#!/bin/sh\n[ "$1 $2" = "info net.lutris.Lutris" ]\n', encoding="utf-8")
        flatpak.chmod(0o755)

    def run_script(self, *args, script=INSTALL_SCRIPT):
        environment = {
            "HOME": str(self.home),
            "PATH": str(self.bin),
            "PYTHONPATH": str(self.modules),
        }
        return subprocess.run(
            ["/bin/sh", str(script), *args], env=environment, capture_output=True, text=True, check=False
        )

    def launcher(self):
        return (self.home / ".local/share/applications/lutris-game-importer.desktop").read_text(encoding="utf-8")

    def launcher_key(self, key):
        return next(line.split("=", 1)[1] for line in self.launcher().splitlines() if line.startswith(f"{key}="))

    def copy_app(self, folder_name):
        """Copy what install.sh needs to a folder with this name, and return its install.sh."""
        app_dir = self.root / folder_name
        app_dir.mkdir()
        shutil.copy(INSTALL_SCRIPT, app_dir)
        shutil.copytree(INSTALL_SCRIPT.parent / "lutris_game_importer", app_dir / "lutris_game_importer")
        return app_dir / "install.sh"

    def test_native(self):
        self.add_native_lutris("0.5.23")
        self.add_flatpak_lutris()
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f'Exec=/usr/bin/python3 "{INSTALL_SCRIPT.parent}/main.py"', self.launcher())
        self.assertTrue((self.home / "Desktop/lutris-game-importer.desktop").exists())

    def test_flatpak(self):
        self.add_flatpak_lutris()
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        app_dir = INSTALL_SCRIPT.parent
        self.assertIn(
            f'Exec=flatpak run --command=python3 "--filesystem={app_dir}:ro" net.lutris.Lutris "{app_dir}/main.py"',
            self.launcher(),
        )

    def test_special_characters_in_folder(self):
        """Characters that the .desktop file gives a meaning, in the app's folder."""
        script = self.copy_app('Apps 100% "new" `x` $HOME \\ ş')
        app_dir = str(script.parent)
        self.add_native_lutris("0.5.23")
        self.add_flatpak_lutris()
        for option, expected in (
            ("--native", ["/usr/bin/python3", f"{app_dir}/main.py"]),
            (
                "--flatpak",
                ["flatpak", "run", "--command=python3", f"--filesystem={app_dir}:ro", "net.lutris.Lutris", f"{app_dir}/main.py"],
            ),
        ):
            with self.subTest(option=option):
                result = self.run_script(option, script=script)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(exec_args(self.launcher_key("Exec")), expected)
                self.assertEqual(desktop_string(self.launcher_key("Icon")), f"{app_dir}/assets/lutris-game-importer.svg")

    def test_old_native_lutris_falls_back_to_flatpak(self):
        self.add_native_lutris("0.5.22")
        self.add_flatpak_lutris()
        self.assertEqual(self.run_script().returncode, 0)
        self.assertIn("Exec=flatpak run", self.launcher())

    def test_choose_flatpak(self):
        self.add_native_lutris("0.5.23")
        self.add_flatpak_lutris()
        self.assertEqual(self.run_script("--flatpak").returncode, 0)
        self.assertIn("Exec=flatpak run", self.launcher())

    def test_old_native_lutris(self):
        self.add_native_lutris("0.5.19")
        result = self.run_script()
        self.assertEqual(result.returncode, 1)
        self.assertIn("Lutris 0.5.19 is too old", result.stderr)
        # Offered whatever the distribution, in case its package is too old as well
        self.assertIn("flatpak install flathub net.lutris.Lutris", result.stderr)

    def test_no_lutris(self):
        result = self.run_script()
        self.assertEqual(result.returncode, 1)
        self.assertIn("Lutris was not found", result.stderr)
        self.assertFalse((self.home / ".local/share/applications").exists())

    def test_missing_flatpak(self):
        self.add_native_lutris("0.5.23")
        result = self.run_script("--flatpak")
        self.assertEqual(result.returncode, 1)
        self.assertIn("flatpak install flathub net.lutris.Lutris", result.stderr)

    def test_uninstall(self):
        self.add_flatpak_lutris()
        self.assertEqual(self.run_script().returncode, 0)
        result = self.run_script("--uninstall")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.home / ".local/share/applications/lutris-game-importer.desktop").exists())
        self.assertFalse((self.home / "Desktop/lutris-game-importer.desktop").exists())
        # Nothing to remove is fine as well
        self.assertEqual(self.run_script("--uninstall").returncode, 0)

    def test_unknown_option(self):
        self.assertEqual(self.run_script("--both").returncode, 2)
