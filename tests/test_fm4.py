"""FM4 reader tests, on synthetic bytes only (layout in FORMAT_NOTES.md, "FM4")."""

import struct
import unittest

from fm2md import fm4, reader

HEADER4 = b"<MakerFile 4.0K>\r\n\x1a\x00" + b"\x00" * 40


def fixed(v: float) -> bytes:
    return struct.pack("<i", int(v * 65536))


def line4(text: bytes, *, para: int, y: float = 100, size: int = 8, flags: int = 0x60, font: int = 0x35) -> bytes:
    """One FM4 line record: y, ascent, descent, flags, paragraph, font, x, length, text."""
    return (
        fixed(y) + fixed(size) + fixed(size / 2)
        + struct.pack("<HHHHH", flags, para, 0x800 | font, 0, len(text)) + text
    )


def doc4(*lines: bytes) -> bytes:
    return HEADER4 + b"\x00" * 64 + b"\x00\x00".join(lines) + b"\x00" * 64


class Fm4Tests(unittest.TestCase):
    def test_lines_group_into_paragraphs(self):
        data = doc4(
            line4(b"First line of a para", para=0xA01, flags=0x20),
            line4(b"graph that wraps.\n", para=0xA01, flags=0x40, y=114),
            line4(b"Next one.\n", para=0xA02, y=128),
        )
        self.assertEqual([p.text for p in fm4.paragraphs(data)], ["First line of a paragraph that wraps.", "Next one."])

    def test_discretionary_hyphen_joins_the_word(self):
        data = doc4(line4(b"addi\x06", para=0xA01, flags=0x20), line4(b"tion\n", para=0xA01, flags=0x40))
        self.assertEqual(fm4.paragraphs(data)[0].text, "addition")

    def test_font_escape_and_frameroman(self):
        p = fm4.paragraphs(doc4(line4(b"I\xd5m in \x1b\x08L\x1bTitle\x1b\x085\x1b now\n", para=0xA01)))[0]
        self.assertEqual(p.runs, [("I’m in ", 0x35), ("Title", 0x4C), (" now", 0x35)])

    def test_false_records_are_rejected(self):
        bad = fixed(30000) + fixed(8) + fixed(4) + struct.pack("<HHHHH", 0x60, 0xA05, 0x835, 0, 4) + b"junk"
        self.assertEqual([p.text for p in fm4.paragraphs(doc4(bad, line4(b"Real\n", para=0xA01)))], ["Real"])

    def test_large_short_paragraphs_become_headings(self):
        body = [line4(b"Body text that runs on ", para=0xA00 + k, flags=0x20) + b"\x00\x00"
                + line4(b"over two lines.\n", para=0xA00 + k, flags=0x40) for k in range(3)]
        data = doc4(line4(b"Big Title\n", para=0xA10, size=16), *body)
        doc = reader.decode_fm4(data)
        self.assertEqual([b.tag for b in doc.blocks], ["Heading1", "Body", "Body", "Body"])
        self.assertEqual(doc.blocks[0].text, "Big Title")


if __name__ == "__main__":
    unittest.main()
