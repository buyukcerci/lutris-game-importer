import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lutris_game_importer import system

ARCH = {"ID": "arch"}
CACHYOS = {"ID": "cachyos", "ID_LIKE": "arch"}
UBUNTU = {"ID": "ubuntu", "ID_LIKE": "debian"}
MINT = {"ID": "linuxmint", "ID_LIKE": "ubuntu debian"}
FEDORA = {"ID": "fedora"}
NOBARA = {"ID": "nobara", "ID_LIKE": "rhel centos fedora"}
TUMBLEWEED = {"ID": "opensuse-tumbleweed", "ID_LIKE": "opensuse suse"}
NIXOS = {"ID": "nixos"}
HOME = Path("/home/x")


class OsReleaseTest(unittest.TestCase):
    def test_read(self):
        with tempfile.NamedTemporaryFile("w", suffix="os-release", encoding="utf-8") as file:
            file.write(
                '# a comment\nNAME="Linux Mint"\nID=linuxmint\nID_LIKE="ubuntu debian"\n'
                "PRETTY_NAME='Mint \\'22\\''\nVERSION_ID=22\n\n"
            )
            file.flush()
            with patch.object(system, "in_flatpak", return_value=False):
                fields = system.read_os_release(("/nonexistent/os-release", file.name))
        self.assertEqual(
            fields,
            {"NAME": "Linux Mint", "ID": "linuxmint", "ID_LIKE": "ubuntu debian", "PRETTY_NAME": "Mint '22'",
             "VERSION_ID": "22"},
        )  # fmt: skip

    def test_missing(self):
        with patch.object(system, "in_flatpak", return_value=False):
            self.assertEqual(system.read_os_release(("/nonexistent/os-release",)), {})


class DistributionTest(unittest.TestCase):
    def test_package_manager(self):
        for os_release, expected in (
            (ARCH, "pacman"),
            (CACHYOS, "pacman"),
            (UBUNTU, "apt"),
            (MINT, "apt"),
            (FEDORA, "dnf"),
            (NOBARA, "dnf"),
            (TUMBLEWEED, "zypper"),
            ({"ID": "opensuse-leap"}, "zypper"),
            (NIXOS, None),
            ({}, None),
        ):
            with self.subTest(os_release=os_release):
                self.assertEqual(system.package_manager(os_release), expected)

    def test_lutris_install_command(self):
        for os_release, expected in (
            (CACHYOS, "sudo pacman -S --needed lutris umu-launcher"),
            (NOBARA, "sudo dnf install lutris"),
            (TUMBLEWEED, "sudo zypper install lutris"),
            # Their Lutris is too old, and so is that of unknown distributions, maybe
            (MINT, "flatpak install flathub net.lutris.Lutris"),
            (NIXOS, "flatpak install flathub net.lutris.Lutris"),
        ):
            with self.subTest(os_release=os_release):
                self.assertEqual(system.lutris_install_command(os_release), expected)

    def test_lutris_hint(self):
        with patch.object(system, "in_flatpak", return_value=False):
            self.assertEqual(system.lutris_hint(FEDORA), "sudo dnf install lutris")
        with patch.object(system, "in_flatpak", return_value=True):
            self.assertEqual(system.lutris_hint(FEDORA), "flatpak update net.lutris.Lutris")

    def test_flatpak_alternative(self):
        with patch.object(system, "in_flatpak", return_value=False):
            self.assertEqual(system.flatpak_alternative("sudo dnf install lutris"), system.FLATPAK_INSTALL)
            self.assertIsNone(system.flatpak_alternative(system.FLATPAK_INSTALL))
        with patch.object(system, "in_flatpak", return_value=True):
            self.assertIsNone(system.flatpak_alternative("flatpak update net.lutris.Lutris"))

    def test_proton_cachyos_command(self):
        with patch.object(system, "in_flatpak", return_value=False):
            self.assertEqual(system.proton_cachyos_command(CACHYOS), "sudo pacman -S proton-cachyos-slr")
            self.assertIsNone(system.proton_cachyos_command(ARCH))
            self.assertIsNone(system.proton_cachyos_command(FEDORA))
        with patch.object(system, "in_flatpak", return_value=True):
            self.assertIsNone(system.proton_cachyos_command(CACHYOS))


class LutrisVersionTest(unittest.TestCase):
    def test_supported(self):
        for version, expected in (
            ("0.5.23", True),
            ("0.5.24", True),
            ("0.6", True),
            ("0.5.23~beta1", True),
            ("0.5.22", False),
            ("0.5.9", False),
            ("0.5", False),
            ("", False),
        ):
            with self.subTest(version=version):
                self.assertEqual(system.is_supported_lutris(version), expected)

    def test_command_line(self):
        self.assertEqual(system.main(["system", "supported-lutris", "0.5.23"]), 0)
        self.assertEqual(system.main(["system", "supported-lutris", "0.5.19"]), 1)
        with patch("sys.stderr"):
            self.assertEqual(system.main(["system"]), 2)


class FoldersTest(unittest.TestCase):
    def test_config_home(self):
        environment = {"XDG_CONFIG_HOME": "/xdg/config", "HOST_XDG_CONFIG_HOME": "/host/config"}
        with patch.dict("os.environ", environment), patch.object(system, "in_flatpak", return_value=False):
            self.assertEqual(system.config_home(), Path("/xdg/config"))
        with patch.dict("os.environ", environment), patch.object(system, "in_flatpak", return_value=True):
            self.assertEqual(system.config_home(), Path("/host/config"))
        with patch.dict("os.environ", {"XDG_CONFIG_HOME": "/home/x/.var/app/net.lutris.Lutris/config"}, clear=True):
            with patch.object(system, "in_flatpak", return_value=True), patch.object(Path, "home", return_value=HOME):
                self.assertEqual(system.config_home(), Path("/home/x/.config"))

    def test_menu_folder(self):
        with patch.dict("os.environ", {"XDG_DATA_HOME": "/home/x/.var/app/net.lutris.Lutris/data"}):
            with patch.object(system, "in_flatpak", return_value=True), patch.object(Path, "home", return_value=HOME):
                self.assertEqual(system.menu_folder(), Path("/home/x/.local/share/applications"))
        with patch.dict("os.environ", {"XDG_DATA_HOME": "/data"}):
            with patch.object(system, "in_flatpak", return_value=False):
                self.assertEqual(system.menu_folder(), Path("/data/applications"))

    def test_portal_path(self):
        self.assertTrue(system.is_portal_path("/run/user/1000/doc/a1b2c3d4/Games"))
        self.assertTrue(system.is_portal_path(Path("/run/flatpak/doc/a1b2c3d4/Games/Hades")))
        self.assertFalse(system.is_portal_path("/run/user/1000/gvfs/Games"))
        self.assertFalse(system.is_portal_path("/home/x/run/user/1000/doc/Games"))
        self.assertFalse(system.is_portal_path("/mnt/games"))

    def test_share_folder_command(self):
        self.assertEqual(
            system.share_folder_command(Path("/mnt/games")),
            "flatpak override --user --filesystem=/mnt/games net.lutris.Lutris",
        )
        self.assertIn("--filesystem='/mnt/my games' ", system.share_folder_command("/mnt/my games"))


if __name__ == "__main__":
    unittest.main()
