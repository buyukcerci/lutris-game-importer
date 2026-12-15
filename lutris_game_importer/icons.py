"""Read a game's icon before it is in Lutris. Knows nothing about Lutris or GTK.

Lutris extracts the icon from the executable only when adding the game, so this reads the
icon resource of a Windows executable itself, without loading the whole file."""

from __future__ import annotations

import struct
from pathlib import Path
from typing import BinaryIO

from .scanner import GameCandidate

RT_ICON = 3
RT_GROUP_ICON = 14
RESOURCE_DIRECTORY = 2  # the index of the resources in the data directories of a PE file

# Enough for any icon; more would only come from a damaged or hostile file
MAX_ICON_SIZE = 4 * 1024 * 1024
MAX_ENTRIES = 4096


PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def game_icon(game: GameCandidate, executable: Path) -> bytes | None:
    """The largest image of the game's icon, as the data of a .png or .ico file, or None."""
    # GOG ships an icon with its games, which beats that of e.g. DOSBox
    if game.gog_id:
        gog_icon = game.directory / f"goggame-{game.gog_id}.ico"
        try:
            if gog_icon.is_file() and gog_icon.stat().st_size <= MAX_ICON_SIZE:
                image = largest_image(gog_icon.read_bytes())
                if image:
                    return image
        except (OSError, ValueError, struct.error):
            pass
    return executable_icon(executable)


def executable_icon(path: Path) -> bytes | None:
    """The largest image of the first icon in a Windows executable, as the data of a .png or
    .ico file."""
    try:
        with open(path, "rb") as file:
            return _read_icon(file)
    except (OSError, ValueError, struct.error):
        return None


def largest_image(ico: bytes) -> bytes | None:
    """The largest image of an .ico file, as the data of a .png or .ico file."""
    _reserved, kind, count = struct.unpack_from("<3H", ico)
    if kind != 1 or not count:
        return None
    entries = [struct.unpack_from("<4B2H2I", ico, 6 + index * 16) for index in range(min(count, MAX_ENTRIES))]
    *header, size, offset = _largest(entries)
    image = ico[offset : offset + size]
    return _image_file(header, image) if len(image) == size else None


def _largest(entries: list[tuple]) -> tuple:
    """The largest image, then the one with the most colors. A width of 0 stands for 256 pixels."""
    return max(entries, key=lambda entry: (entry[0] or 256, entry[5]))


def _image_file(header: list[int], image: bytes) -> bytes:
    """An image of an icon as a file that GdkPixbuf can read. Since Windows Vista, large ones are
    PNG files, which its loader of .ico files doesn't read."""
    if image.startswith(PNG_SIGNATURE):
        return image
    return struct.pack("<3H", 0, 1, 1) + struct.pack("<4B2H2I", *header, len(image), 6 + 16) + image


def _read_icon(file: BinaryIO) -> bytes | None:
    resources = _Resources.open(file)
    if not resources:
        return None
    groups = resources.entries(resources.root, RT_GROUP_ICON)
    icons = resources.entries(resources.root, RT_ICON)
    if not groups or not icons:
        return None
    group = resources.data(resources.first_data(groups[0][1]))
    _reserved, kind, count = struct.unpack_from("<3H", group)
    if kind != 1 or not count:
        return None
    images = [struct.unpack_from("<4B2HIH", group, 6 + index * 14) for index in range(min(count, MAX_ENTRIES))]
    *header, _size, icon_id = _largest(images)
    icon_ids = dict(icons)
    if icon_id not in icon_ids:
        return None
    return _image_file(header, resources.data(resources.first_data(icon_ids[icon_id])))


class _Resources:
    """The resource section of a PE file."""

    def __init__(self, file: BinaryIO, sections: list[tuple[int, int, int]], root: int) -> None:
        self.file = file
        self.sections = sections  # (address in memory, size, offset in the file)
        self.root = root  # the file offset of the resource directory, to which its offsets are relative

    @classmethod
    def open(cls, file: BinaryIO) -> _Resources | None:
        dos_header = file.read(64)
        if len(dos_header) < 64 or dos_header[:2] != b"MZ":
            return None
        (pe_offset,) = struct.unpack_from("<I", dos_header, 0x3C)
        file.seek(pe_offset)
        headers = file.read(24 + 240)
        if headers[:4] != b"PE\0\0":
            return None
        section_count, optional_size = struct.unpack_from("<H12xH", headers, 6)
        (magic,) = struct.unpack_from("<H", headers, 24)
        directories = {0x10B: 96, 0x20B: 112}.get(magic)  # PE32 and PE32+
        if directories is None or optional_size < directories + 8 * (RESOURCE_DIRECTORY + 1):
            return None
        resource_address, resource_size = struct.unpack_from("<2I", headers, 24 + directories + 8 * RESOURCE_DIRECTORY)
        if not resource_address or not resource_size:
            return None
        file.seek(pe_offset + 24 + optional_size)
        section_table = file.read(40 * section_count)
        sections = []
        for index in range(len(section_table) // 40):
            virtual_size, address, raw_size, raw_offset = struct.unpack_from("<4I", section_table, index * 40 + 8)
            sections.append((address, max(virtual_size, raw_size), raw_offset))
        resources = cls(file, sections, 0)
        resources.root = resources.offset(resource_address)
        return resources

    def offset(self, address: int) -> int:
        """Where something at a memory address is in the file."""
        for start, size, raw_offset in self.sections:
            if start <= address < start + size:
                return raw_offset + address - start
        raise ValueError(f"No section at {address:#x}")

    def read(self, offset: int, size: int) -> bytes:
        self.file.seek(offset)
        data = self.file.read(size)
        if len(data) != size:
            raise ValueError("The file ends too soon")
        return data

    def entries(self, directory: int, wanted_id: int | None = None) -> list[tuple[int, int]]:
        """The (ID, offset) of the entries of a directory with IDs, or the one with the ID
        wanted, if a directory. Offsets of subdirectories are marked by their highest bit."""
        named, numbered = struct.unpack("<12x2H", self.read(directory, 16))
        count = min(named + numbered, MAX_ENTRIES)
        data = self.read(directory + 16, 8 * count)
        entries = []
        for index in range(named, count):  # those with names come first
            entry_id, offset = struct.unpack_from("<2I", data, index * 8)
            entries.append((entry_id, offset))
        if wanted_id is None:
            return entries
        for entry_id, offset in entries:
            if entry_id == wanted_id and offset & 0x80000000:
                return self.entries(self.root + (offset & 0x7FFFFFFF))
        return []

    def first_data(self, offset: int) -> int:
        """The first data below an entry, e.g. that of the first language."""
        for _depth in range(4):
            if not offset & 0x80000000:
                return self.root + offset
            entries = self.entries(self.root + (offset & 0x7FFFFFFF))
            if not entries:
                break
            offset = entries[0][1]
        raise ValueError("No data in the resource")

    def data(self, data_entry: int) -> bytes:
        address, size = struct.unpack("<2I", self.read(data_entry, 8))
        if size > MAX_ICON_SIZE:
            raise ValueError("The icon is too big")
        return self.read(self.offset(address), size)
