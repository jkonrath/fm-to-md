"""Exact FM7 paragraph tags and character formats (fm2md.catalog). Synthetic bytes only."""

from __future__ import annotations

import unittest

from fm2md import catalog, fmtext
from fm2md.reader import decode
from tests.synth import HEADER, HEADER7, PREFIX7, line, segment, segment7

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


_BLOCK10 = _BLOCK7 + b"\x00"


def pgf_record10(name: str, font: int, skip: int | None = None, extra: bool = False) -> bytes:
    """An FM 10 paragraph format record. The tail is one byte, six empty strings,
    (FM 12: one more byte,) an optional ``<x> <skip>`` pair, seven one-byte
    measures, a byte, a measure and a byte, ending at the property block."""
    out = b"\x00\x00" + _BLOCK10 + bytes([font, 0, len(name)]) + name.encode()
    out += b"\x00" + b"\x00" * 6 + (b"\x00" if extra else b"")
    if skip is not None:
        out += bytes([0x01, skip])
    out += b"\x00" * 7 + b"\x00\x00\x00" + catalog._PROPS_ANCHOR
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


    def test_fm10_tail(self):
        data = HEADER + pgf_record10("Head", 4) + pgf_record10("Para", 5, skip=3) + pgf_record10("Note", 6)
        self.assertEqual({k: f.name for k, f in catalog.format_ids(data).items()}, {1: "Head", 2: "Para", 6: "Note"})

    def test_fm12_tail_has_one_more_byte(self):
        header = b"<MakerFile 12.0>\r\n\x1a\x00" + b"\x00" * 40
        recs = [pgf_record10("Head", 4, extra=True), pgf_record10("Para", 5, skip=1, extra=True), pgf_record10("Note", 6, extra=True)]
        self.assertEqual({k: f.name for k, f in catalog.format_ids(header + b"".join(recs)).items()}, {1: "Head", 2: "Para", 4: "Note"})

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

    def test_fm10_tags(self):
        formats = pgf_record10("Head", 4) + pgf_record10("Para", 5, skip=2) + pgf_record10("Note", 6)
        table = entry(0x0A0001, 5) + entry(0x0A0002, 1)
        data = HEADER + formats + b"\xff" * 8 + table + b"\xff" * 16
        self.assertEqual({k: f.name for k, f in catalog.paragraph_tags(data).items()}, {1: "Note", 2: "Head"})

    def test_entries_of_other_types_mixed_unique_ids_and_long_values(self):
        # type 1c with b1 = 80 90, then a type 04 entry with another unique-ID high
        # byte, then one whose slot is the two-byte index 80 01 (0x81).
        first = b"\x00\x19\x00\x01\x1c\x00\x02\x80\x90\x00\x00\x00"
        last = b"\x00\x08\x00\x03\x04\x00\x80\x01\x00\x00\x00\x00"
        table = first + entry(0x080002, 1) + last
        data = HEADER + b"\xff" * 16 + table + b"\xff" * 16
        self.assertEqual(catalog.paragraph_table(data), {1: 2, 2: 1, 3: 0x81})

    def test_zero_padding_is_not_an_entry(self):
        data = HEADER + b"\x00" * 64 + entry(0x0A0001, 1) + entry(0x0A0002, 2) + b"\xff" * 16
        self.assertEqual(catalog.paragraph_table(data), {1: 1, 2: 2})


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


class Fm10ReaderTest(unittest.TestCase):
    def test_exact_tags(self):
        # Same font for both, so guessing from fonts couldn't tell them apart.
        lines = segment(1, line(b"Overview\n", para=1, font=0x03), line(b"Some text\n", para=2, font=0x03))
        formats = pgf_record10("Heading", 3) + pgf_record10("Body", 3)
        table = entry(0x0A0001, 1) + entry(0x0A0002, 2)
        data = HEADER + b"\x00" * 64 + lines + formats + b"\xff" * 8 + table + b"\xff" * 8
        self.assertEqual([b.tag for b in decode(data).blocks], ["Heading", "Body"])


class Fm8GateTest(unittest.TestCase):
    """FM 8 tags are used only when the formats' fonts match the text's fonts."""

    HEADER8 = b"<MakerFile 8.0H>\r\n\x1a\x00" + b"\x00" * 40

    def data(self, heading_font: int, body_font: int) -> bytes:
        p8 = b"\x40\x00"
        lines = segment(
            1,
            line(b"Overview\n", para=1, font=heading_font, prefix=p8),
            line(b"Some text\n", para=2, font=body_font, prefix=p8),
            line(b"More text\n", para=3, font=body_font, prefix=p8),
        )
        formats = pgf_record("Heading", 4) + pgf_record("Body", 3)
        table = entry(0x0A0001, 1) + entry(0x0A0002, 2) + entry(0x0A0003, 2)
        return self.HEADER8 + b"\x00" * 64 + lines + formats + b"\xff" * 8 + table + b"\xff" * 8

    def test_tags_used_when_fonts_agree(self):
        tags = catalog.paragraph_tags(self.data(4, 3))
        self.assertEqual({k: f.name for k, f in tags.items()}, {1: "Heading", 2: "Body", 3: "Body"})

    def test_no_tags_when_fonts_disagree(self):
        # Slots that point at the wrong formats: the fonts give it away.
        self.assertEqual(catalog.paragraph_tags(self.data(7, 8)), {})


class Fm7FontEscapeTest(unittest.TestCase):
    def test_second_escape_form_names_the_font_directly(self):
        raw = b"one \x1b\x01\x90\x34\x1btwo\x1b\x01\x90\x03\x1b three"
        runs, _ = fmtext.decode_runs(raw, 3, "cp1252")
        self.assertEqual(runs, [("one ", 3), ("two", 0x34), (" three", 3)])

    def test_escape_switches_font(self):
        raw = b"one \x1b\x00\x09\xd2\x1btwo\x1b\x00\x09\xd1\x1b three"
        runs, end = fmtext.decode_runs(raw, 13, "cp1252")
        self.assertEqual(runs, [("one ", 13), ("two", 14), (" three", 13)])
        self.assertEqual(end, 13)


if __name__ == "__main__":
    unittest.main()
