import struct
import tempfile
import unittest
from pathlib import Path

from lutris_game_importer import icons
from lutris_game_importer.scanner import Executable, GameCandidate

from .fake_exe import exe_with_icon, exe_with_resources, png


def ico(images):
    """An .ico file with these images, given as (size, bits, data)."""
    data = struct.pack("<3H", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    for size, bits, image in images:
        data += struct.pack("<4B2H2I", size % 256, size % 256, 0, 0, 1, bits, len(image), offset)
        offset += len(image)
    return data + b"".join(image for _size, _bits, image in images)


def ico_image(data):
    """The size and image of the one image in .ico data."""
    reserved, kind, count = struct.unpack_from("<3H", data)
    width, _height, _colors, _reserved, _planes, _bits, size, offset = struct.unpack_from("<4B2H2I", data, 6)
    assert (reserved, kind, count) == (0, 1, 1)
    return width or 256, data[offset : offset + size]


class IconsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)

    def write(self, name, data):
        path = self.directory / name
        path.write_bytes(data)
        return path

    def test_largest_image(self):
        images = {16: png(16, 16), 256: png(4, 4, (1, 2, 3, 255)), 48: png(48, 48)}
        exe = self.write("game.exe", exe_with_icon(images))
        self.assertEqual(icons.executable_icon(exe), images[256])  # a PNG file as it is

    def test_bitmap_image(self):
        bitmap = struct.pack("<I", 40) + b"bitmap"
        self.assertEqual(ico_image(icons.largest_image(ico([(32, 8, b"small"), (32, 32, bitmap)]))), (32, bitmap))
        self.assertIsNone(icons.largest_image(ico([(32, 32, bitmap)])[:-1]))  # cut short

    def test_no_icon(self):
        for data in (
            exe_with_resources({16: {1: b"version"}}),
            exe_with_resources({}),
            b"MZ" + b"\0" * 100,
            b"#!/bin/sh\n",
            b"",
            exe_with_icon({32: png(32, 32)})[:0x220],  # cut short
        ):
            with self.subTest(data=data[:20]):
                self.assertIsNone(icons.executable_icon(self.write("game.exe", data)))

    def test_missing_file(self):
        self.assertIsNone(icons.executable_icon(self.directory / "missing.exe"))

    def test_gog_icon_first(self):
        exe = self.write("game.exe", exe_with_icon({32: png(32, 32)}))
        game = GameCandidate(name="Game", directory=self.directory, executables=[Executable(exe)], gog_id="123")
        self.assertEqual(icons.game_icon(game, exe), icons.executable_icon(exe))  # GOG's own is missing
        self.write("goggame-123.ico", b"damaged")
        self.assertEqual(icons.game_icon(game, exe), icons.executable_icon(exe))
        self.write("goggame-123.ico", ico([(48, 32, png(48, 48, (9, 9, 9, 255)))]))
        self.assertEqual(icons.game_icon(game, exe), png(48, 48, (9, 9, 9, 255)))
        game = GameCandidate(name="Game", directory=self.directory, executables=[Executable(exe)])
        self.assertEqual(icons.game_icon(game, exe), icons.executable_icon(exe))


if __name__ == "__main__":
    unittest.main()
