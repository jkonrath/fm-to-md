"""Exact FM7 paragraph tags and character formats (fm2md.catalog). Synthetic bytes only."""

from __future__ import annotations

import unittest

from fm2md import catalog, fmtext
from fm2md.reader import decode
from tests.synth import HEADER7, PREFIX7, line, segment7

_BLOCK7 = b"\x06\x06\x01\x00\x00\x00\x00\x01\x00\x00\x01\x00\x00\x00"


def pgf_record(name: str, font: int, skip: int | None = None) -> bytes:
    """An FM7 paragraph format record with its tail: two bytes, five empty strings,
    an optional ``<x> <skip>`` pair, five one-byte measures, then the property block."""
    out = b"\x00\x00" + _BLOCK7 + bytes([font, 0, len(name)]) + name.encode()
    out += b"\x00\x00" + b"\x00" * 5
    if skip is not None:
        out += bytes([0x01, skip])
    out += b"\x00" * 5 + b"\x00\x81\x00" + catalog._PROPS_ANCHOR
    return out + b"\x00" * 8


def entry(uid: int, slot: int) -> bytes:
    """A paragraph-table entry: 00 <uid:3> 04 00 <slot> 00 00 <empty string> 00."""
    return b"\x00" + uid.to_bytes(3, "big") + bytes([0x04, 0x00, slot, 0x00, 0x00, 0x00, 0x00])


def font_record(family: int, weight: int, angle: int, name: str = "") -> bytes:
    body = bytes([family, 0x01, 0x81, 0x00, 0x06, weight, angle]) + b"\x00\x00\x00\x00\x01\x00\x00\x01\x00\x00"
    body += bytes([len(name)]) + name.encode() if name else b"\x00\x0c"
    return b"\x00\x00\x01" + body + b"\x00" * 12


class FormatIdTest(unittest.TestCase):
    def test_ids_count_skips(self):
        data = HEADER7 + pgf_record("Head", 4) + pgf_record("Para", 5, skip=2) + pgf_record("Note", 6)
        ids = catalog.format_ids(data)
        self.assertEqual({k: f.name for k, f in ids.items()}, {1: "Head", 2: "Para", 5: "Note"})
        self.assertEqual(ids[5].font, 6)


    def test_numbering_stops_at_an_unreadable_tail(self):
        broken = pgf_record("Para", 5).replace(catalog._PROPS_ANCHOR, b"\x00" * len(catalog._PROPS_ANCHOR))
        data = HEADER7 + pgf_record("Head", 4) + broken + pgf_record("Note", 6)
        self.assertEqual({k: f.name for k, f in catalog.format_ids(data).items()}, {1: "Head", 2: "Para"})


class ParagraphTableTest(unittest.TestCase):
    def test_ids_are_positions_plus_block_skips(self):
        table = entry(0x0A0001, 1) + entry(0x0A0002, 2) + entry(0x0A0003, 1)
        table += b"\x05\x01"  # block header: skip one ID
        table += entry(0x0A0004, 5) + entry(0x0A0005, 2)
        data = HEADER7 + b"\x00" * 16 + table + b"\xff" * 16
        self.assertEqual(catalog.paragraph_table(data), {1: 1, 2: 2, 3: 1, 5: 5, 6: 2})

    def test_paragraph_tags_join_table_and_formats(self):
        formats = pgf_record("Head", 4) + pgf_record("Para", 5, skip=2) + pgf_record("Note", 6)
        table = entry(0x0A0001, 1) + entry(0x0A0002, 5) + entry(0x0A0003, 2)
        data = HEADER7 + formats + b"\xff" * 8 + table + b"\xff" * 16
        tags = catalog.paragraph_tags(data)
        self.assertEqual({k: f.name for k, f in tags.items()}, {1: "Head", 2: "Note", 3: "Para"})

    def test_not_used_for_fm9_and_later(self):
        data = b"<MakerFile 10.0>\r\n\x1a\x00" + b"\x00" * 40 + entry(0x0A0001, 1) * 3
        self.assertEqual(catalog.paragraph_tags(data), {})


class FontRecordTest(unittest.TestCase):
    def setUp(self):
        records = [
            font_record(0x13, 0x06, 0x01),
            font_record(0x13, 0x09, 0x01),
            font_record(0x13, 0x06, 0x05, "Emphasis"),
            font_record(0x13, 0x09, 0x05),
        ]
        self.fonts = catalog.font_records(HEADER7 + b"\xff" * 8 + b"".join(records) + b"\xff" * 8)

    def test_index_is_position_plus_three(self):
        self.assertEqual(sorted(self.fonts), [3, 4, 5, 6])
        self.assertEqual(self.fonts[5], catalog.FontRecord("Emphasis", False, True))
        self.assertEqual(self.fonts[4], catalog.FontRecord(None, True, False))

    def test_character_tags(self):
        plain, bold, emph, both = (self.fonts[i] for i in (3, 4, 5, 6))
        self.assertEqual(catalog.character_tag(emph, plain), "Emphasis")
        self.assertEqual(catalog.character_tag(bold, plain), "Bold")
        self.assertEqual(catalog.character_tag(both, plain), "BoldItalic")
        self.assertEqual(catalog.character_tag(both, bold), "Italic")
        self.assertIsNone(catalog.character_tag(plain, plain))
        self.assertIsNone(catalog.character_tag(None, plain))


class ReaderTest(unittest.TestCase):
    def test_exact_tags_and_character_formats(self):
        lines = segment7(
            1,
            line(b"Title text\n", para=1, font=0x04, prefix=PREFIX7),
            line(b"Some \x1b\x00\x09\xc9\x1bstress\x1b\x00\x09\xc7\x1b and \x1b\x00\x09\xc8\x1bweight\x1b\x00\x09\xc7\x1b\n", para=2, font=0x03, prefix=PREFIX7),
        )
        formats = pgf_record("Heading", 4) + pgf_record("Body", 3)
        table = entry(0x0A0001, 1) + entry(0x0A0002, 2)
        fonts = font_record(0x13, 0x06, 0x01) + font_record(0x13, 0x09, 0x01) + font_record(0x13, 0x06, 0x05, "Emphasis")
        data = HEADER7 + b"\x00" * 64 + lines + formats + b"\xff" * 8 + table + b"\xff" * 8 + fonts + b"\xff" * 8
        heading, body = decode(data).blocks
        self.assertEqual(heading.tag, "Heading")
        self.assertEqual(body.tag, "Body")
        runs = [(r.text, r.char_tag) for r in body.runs]
        self.assertEqual(runs, [("Some ", None), ("stress", "Emphasis"), (" and ", None), ("weight", "Bold")])


class Fm7FontEscapeTest(unittest.TestCase):
    def test_escape_switches_font(self):
        raw = b"one \x1b\x00\x09\xd2\x1btwo\x1b\x00\x09\xd1\x1b three"
        runs, end = fmtext.decode_runs(raw, 13, "cp1252")
        self.assertEqual(runs, [("one ", 13), ("two", 14), (" three", 13)])
        self.assertEqual(end, 13)


if __name__ == "__main__":
    unittest.main()
