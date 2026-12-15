import os
import subprocess
import tempfile
import unittest
from pathlib import Path

INSTALL_SCRIPT = Path(__file__).parent.parent / "install.sh"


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

    def run_script(self, *args):
        environment = {
            "HOME": str(self.home),
            "PATH": str(self.bin),
            "PYTHONPATH": str(self.modules),
        }
        return subprocess.run(
            ["/bin/sh", str(INSTALL_SCRIPT), *args], env=environment, capture_output=True, text=True, check=False
        )

    def launcher(self):
        return (self.home / ".local/share/applications/lutris-game-importer.desktop").read_text(encoding="utf-8")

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
