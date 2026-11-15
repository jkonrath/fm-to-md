"""Synthetic FrameMaker-like bytes for tests. No sample content: everything here is made up.

The layouts follow FORMAT_NOTES.md: object record, segment header, delta-coded
line headers, then line records ``40 01 <flags-hi> <flags> <len> <text>``.
"""

from __future__ import annotations

HEADER = b"<MakerFile 10.0>\r\n\x1a\x00" + b"\x00" * 40
HEADER7 = b"<MakerFile 7.0H>\r\n\x1a\x00" + b"\x00" * 40
PREFIX = b"\x40\x01"
PREFIX7 = b"\x00\x00"  # FM7 line records start 00 00, like zero padding


def line(
    text: bytes,
    *,
    start: bool = True,
    end: bool = True,
    para: int | None = None,
    font: int | None = None,
    prefix: bytes = PREFIX,
) -> bytes:
    """One line record with its delta-coded header (paragraph ID and font only)."""
    mask, fields = 0x10, b""
    if para is not None:
        mask |= 0x01
        fields += bytes([para])
    if font is not None:
        mask |= 0x02
        fields += bytes([font])
    fields += b"\x05"  # the 0x10 measurement (a baseline position)
    flags = (0x20 if start else 0) | (0x40 if end else 0)
    hi = b"\x02" if prefix == PREFIX else b"\x00"
    return bytes([mask]) + fields + prefix + hi + bytes([flags, len(text)]) + text


def segment(seq: int, *lines: bytes, obj_type: int = 0x11, frame: int = 0x0D, listed: tuple[int, ...] = ()) -> bytes:
    """A main-flow segment: object record, segment header with its sequence number, then lines.

    ``listed`` are the first-cell IDs of table rows anchored in the segment.
    """
    out = b"\x00\x00\x19\x05\x00" + bytes([obj_type]) + b"\x00" * 8
    ids = bytes([len(listed), *listed])
    out += b"\x00" + bytes([0, 0, frame, seq]) + b"\x01\x00\x00" + ids + ids
    return out + b"".join(lines) + b"\x00" * 100


def segment7(seq: int, *lines: bytes, frame: int = 0x0D, obj_type: int = 0x03) -> bytes:
    """An FM7 text segment: object type 0x03 (0x01 for some first frames), then the same segment header."""
    out = b"\x00\x00\x0f\x3b\x00" + bytes([obj_type]) + b"\x00" * 8
    out += b"\x00" + bytes([0, 0, frame, seq]) + b"\x01\x00\x00\x00\x00"
    return out + b"".join(lines) + b"\x00" * 100


def pgf_format7(name: str, font: int) -> bytes:
    """An FM7 paragraph format record: the block has one zero byte fewer."""
    block = b"\x06\x06\x01\x00\x00\x00\x00\x01\x00\x00\x01\x00\x00\x00"
    return b"\x00\x00" + block + bytes([font, 0, len(name)]) + name.encode() + b"\x00" * 30


def cell(table: int, *lines: bytes, row: int = 1, col: int = 0) -> bytes:
    """A table-cell segment (object type 0x12, cell header instead of a sequence number)."""
    out = b"\x00\x00\x19\x07\x00\x12" + b"\x00" * 12
    out += b"\x05\x14" + bytes([table, 0x03]) + b"\x00" + bytes([row, col])
    return out + b"".join(lines) + b"\x00" * 100


def table_row(group: int, table: int, row: int, prev: int, nxt: int, cell_ids: list[int], *, heading: bool = False) -> bytes:
    """A table row record: links to the previous and next row, then one entry per cell."""
    out = b"\x01" + bytes([group, prev, nxt, table]) + b"\x00\x00\x00\x87\x00\x00"
    out += bytes([0 if heading else 1, len(cell_ids)]) + b"\x00"
    for col, cell_id in enumerate(cell_ids):
        out += b"\x02" + bytes([cell_id, row]) + b"\x01\x00\x00" + bytes([col, 1])
    return b"\x24\x24" + out + b"\x24" * 8


def pgf_format(name: str, font: int) -> bytes:
    """A paragraph format record: common block, font index, no tab stops, name."""
    block = b"\x06\x06\x01\x00\x00\x00\x00\x01\x00\x00\x01\x00\x00\x00\x00"
    return b"\x00\x00" + block + bytes([font, 0, len(name)]) + name.encode() + b"\x00" * 30


def user_variable(name: str, definition: str) -> bytes:
    """A user variable definition record: 00 01 00, then name and definition, both length-prefixed."""
    n, d = name.encode(), definition.encode()
    return b"\x00\x01\x00" + bytes([len(n)]) + n + bytes([len(d)]) + d + b"\x00\x09"


def image(kind: bytes, blob: bytes) -> bytes:
    """An embedded image block: =TIFF or =PNG, a length, the bytes, =EndInset."""
    return b"\x00\n=" + kind + b"\n#%v" + len(blob).to_bytes(4, "big") + blob + b"\n=EndInset\n"


def document(*parts: bytes, header: bytes = HEADER) -> bytes:
    return header + b"".join(parts)
