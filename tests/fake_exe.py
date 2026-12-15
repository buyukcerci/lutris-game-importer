"""Small Windows executables with icons, for tests."""

import struct
import zlib

RESOURCES_ADDRESS = 0x1000
RESOURCES_OFFSET = 0x200


def png(width, height, rgba=(200, 60, 40, 255)):
    """A PNG of one color."""

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(b"\0" + bytes(rgba) * width for _row in range(height))
    header = struct.pack(">2I5B", width, height, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def exe_with_icon(images):
    """A PE file whose one icon has these PNG images, given as {size: data}."""
    group = struct.pack("<3H", 0, 1, len(images))
    icons = {}
    for icon_id, (size, data) in enumerate(images.items(), start=1):
        group += struct.pack("<4B2HIH", size % 256, size % 256, 0, 0, 1, 32, len(data), icon_id)
        icons[icon_id] = data
    return exe_with_resources({3: icons, 14: {1: group}})


def exe_with_resources(types):
    """A PE file with resources, given as {type: {ID: data}}."""
    names = [(type_id, name_id) for type_id in sorted(types) for name_id in sorted(types[type_id])]
    directories = 16 + 8 * len(types) + sum(16 + 8 * len(types[type_id]) for type_id in types)
    languages = directories
    entries = languages + 24 * len(names)
    data_start = entries + 16 * len(names)

    tree = bytearray(struct.pack("<12x2H", 0, len(types)))
    type_offset = 16 + 8 * len(types)
    for type_id in sorted(types):
        tree += struct.pack("<2I", type_id, 0x80000000 | type_offset)
        type_offset += 16 + 8 * len(types[type_id])
    index = 0
    for type_id in sorted(types):
        tree += struct.pack("<12x2H", 0, len(types[type_id]))
        for name_id in sorted(types[type_id]):
            tree += struct.pack("<2I", name_id, 0x80000000 | (languages + 24 * index))
            index += 1
    blobs = b""
    for index, (type_id, name_id) in enumerate(names):
        tree += struct.pack("<12x2H", 0, 1) + struct.pack("<2I", 0x409, entries + 16 * index)
    for type_id, name_id in names:
        data = types[type_id][name_id]
        tree += struct.pack("<4I", RESOURCES_ADDRESS + data_start + len(blobs), len(data), 0, 0)
        blobs += data + b"\0" * (-len(data) % 4)
    assert len(tree) == data_start
    section = bytes(tree) + blobs

    dos = bytearray(64)
    dos[:2] = b"MZ"
    struct.pack_into("<I", dos, 0x3C, 64)
    coff = b"PE\0\0" + struct.pack("<2H3I2H", 0x14C, 1, 0, 0, 0, 224, 0x102)
    optional = bytearray(224)
    struct.pack_into("<H", optional, 0, 0x10B)
    struct.pack_into("<2I", optional, 96 + 8 * 2, RESOURCES_ADDRESS, len(section))
    section_header = struct.pack("<8s4I12x", b".rsrc", len(section), RESOURCES_ADDRESS, len(section), RESOURCES_OFFSET)
    headers = bytes(dos) + coff + bytes(optional) + section_header
    return headers + b"\0" * (RESOURCES_OFFSET - len(headers)) + section
