import unittest

from fm2md import fmtext
from fm2md.reader import decode
from tests.synth import HEADER7, PREFIX7, cell, document, line, pgf_format, pgf_format7, segment, segment7

ESC_FONT = b"\x1b\x02\x70"  # 1b 02 70 XX 1b switches to font XX


def sample() -> bytes:
    """Two main-flow segments stored out of order, one table cell, two formats."""
    return document(
        segment(
            2,
            line(b"Body one.\n", para=3, font=0x20),
            line(b"Body " + ESC_FONT + b"\x31\x1b" + b"bold" + ESC_FONT + b"\x20\x1b" + b" text.\n", para=4),
        ),
        cell(0x40, line(b"Cell text\x0b", para=5, font=0x20)),
        segment(1, line(b"A heading\n", para=1, font=0x30)),
        pgf_format("Heading", 0x30),
        pgf_format("Body", 0x20),
        pgf_format("TableBody", 0x20),
    )


class LineTests(unittest.TestCase):
    def test_read_int(self):
        self.assertEqual(fmtext.read_int(b"\x05", 0), (5, 1))
        self.assertEqual(fmtext.read_int(b"\x84\x0f", 0), (0x40F, 2))

    def test_line_header(self):
        self.assertEqual(fmtext.parse_line_header(b"\x13\x84\x12\x0e\x98\xaa\xa9"), {"para": 0x412, "font": 0x0E})
        self.assertEqual(fmtext.parse_line_header(b"\x10\x92\xaa\xa9"), {})
        self.assertIsNone(fmtext.parse_line_header(b"\x13\x84"))

    def test_prefix_with_extra_bit(self):
        data = document(segment(1, line(b"x\n", para=1, font=2).replace(b"\x40\x01\x02", b"\x40\x11\x00")))
        self.assertEqual([ln.raw for ln, _ in fmtext.iter_lines(data)], [b"x\n"])

    def test_version_check(self):
        with self.assertRaises(fmtext.FormatError):
            fmtext.major_version(b"<MIFFile 10.0>")
        self.assertEqual(fmtext.text_encoding(9), "utf-8")
        self.assertEqual(fmtext.text_encoding(7), "mac_roman")


class FlowTests(unittest.TestCase):
    def test_reading_order_and_cells(self):
        segs = fmtext.segments(sample())
        self.assertEqual([s.seq for s in fmtext.main_flow(segs)], [1, 2])
        self.assertEqual([s.table for s in segs if s.table is not None], [0x40])
        self.assertEqual(fmtext.table_cell_count(sample()), 1)

    def test_paragraph_runs(self):
        paras = fmtext.paragraphs(sample())
        self.assertEqual([p.text for p in paras], ["A heading", "Body one.", "Body bold text."])
        self.assertEqual(paras[2].runs, [("Body ", 0x20), ("bold", 0x31), (" text.", 0x20)])
        self.assertEqual(paras[2].main_font(), 0x20)

    def test_font_delta_ignores_inline_changes(self):
        # The second line has no font field: it starts in the last *header* font (0x31),
        # even though the first line's text switched back to 0x20.
        data = document(
            segment(
                1,
                line(b"Lead" + ESC_FONT + b"\x20\x1b rest.\n", para=1, font=0x31),
                line(b"Next\n", para=2),
            )
        )
        self.assertEqual(fmtext.paragraphs(data)[1].runs, [("Next", 0x31)])

    def test_special_characters(self):
        runs, _ = fmtext.decode_runs(b"a\x08b\x11c\x1c\x02\xc0\x05\x1cd\x0a", 1, "utf-8")
        self.assertEqual(runs, [("a\tb cd", 1)])


class FM7Tests(unittest.TestCase):
    def sample7(self) -> bytes:
        # Zero padding before the segment would match a 00 00 line prefix on its own.
        return document(
            b"\x00" * 64,
            segment7(
                1,
                line(b"First line ", end=False, para=1, font=0x08, prefix=PREFIX7),
                line(b"continues.\n", start=False, prefix=PREFIX7),
                line(b"Body text\n", para=2, font=0x0D, prefix=PREFIX7),
            ),
            pgf_format7("Heading", 0x08),
            pgf_format7("Body", 0x0D),
            header=HEADER7,
        )

    def test_lines_and_paragraphs(self):
        paras = fmtext.paragraphs(self.sample7())
        self.assertEqual([p.text for p in paras], ["First line continues.", "Body text"])

    def test_formats_and_guess(self):
        data = self.sample7()
        self.assertEqual([(f.name, f.font) for f in fmtext.paragraph_formats(data)], [("Heading", 8), ("Body", 13)])
        self.assertEqual([b.tag for b in decode(data).blocks], ["Heading", "Body"])


class FormatTests(unittest.TestCase):
    def test_paragraph_formats(self):
        names = [(f.name, f.font) for f in fmtext.paragraph_formats(sample())]
        self.assertEqual(names, [("Heading", 0x30), ("Body", 0x20), ("TableBody", 0x20)])

    def test_guess_prefers_non_table_names(self):
        g = fmtext.TagGuesser.from_data(sample())
        self.assertEqual(g.candidates(0x20), ["Body"])
        self.assertEqual(g.guess(0x30), "Heading")
        self.assertIsNone(g.guess(0x99))


class DecodeTests(unittest.TestCase):
    def test_document(self):
        with self.assertLogs("fm2md", "INFO") as cm:
            doc = decode(sample())
        self.assertIn("1 table cells skipped", cm.output[0])
        self.assertEqual([b.tag for b in doc.blocks], ["Heading", "Body", "Body"])
        self.assertEqual([r.char_tag for r in doc.blocks[2].runs], [None, "font-49", None])
        self.assertIn("guessed from font 32", doc.tag_notes["Body"])
        self.assertEqual(doc.char_tags(), {"font-49"})


if __name__ == "__main__":
    unittest.main()
