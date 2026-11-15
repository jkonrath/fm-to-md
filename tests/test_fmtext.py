import unittest

from fm2md import fmtext
from fm2md.reader import decode
from fm2md.model import Paragraph, Table
from tests.synth import HEADER7, PREFIX7, cell, document, image, line, pgf_format, pgf_format7, segment, segment7, table_row, user_variable

ESC_FONT = b"\x1b\x02\x70"  # 1b 02 70 XX 1b switches to font XX


ANCHOR = b"\x1c\x02\xc0\x05\x1c"


def sample() -> bytes:
    """Two main-flow segments stored out of order, a 2x2 table anchored in one, three formats."""
    return document(
        segment(
            2,
            line(b"Body one." + ANCHOR + b"\n", para=3, font=0x20),
            line(b"Body " + ESC_FONT + b"\x31\x1b" + b"bold" + ESC_FONT + b"\x20\x1b" + b" text.\n", para=4),
            listed=(0x50, 0x52),
        ),
        # Cells stored in a mixed order; the row records put them right.
        cell(0x40, line(b"b2\x0b", para=8, font=0x20), row=2, col=1),
        cell(0x40, line(b"Name\x0b", para=5, font=0x20), row=1, col=0),
        cell(0x40, line(b"Value\x0b", para=6, font=0x20), row=1, col=1),
        cell(0x40, line(b"a|2\x0b", para=7, font=0x20), row=2, col=0),
        segment(1, line(b"A heading\n", para=1, font=0x30)),
        table_row(1, 0x40, 2, 1, 0, [0x52, 0x53]),
        table_row(1, 0x40, 1, 0, 2, [0x50, 0x51], heading=True),
        pgf_format("Heading", 0x30),
        pgf_format("Body", 0x20),
        pgf_format("TableBody", 0x20),
    )


class LineTests(unittest.TestCase):
    def test_read_int(self):
        self.assertEqual(fmtext.read_int(b"\x05", 0), (5, 1))
        self.assertEqual(fmtext.read_int(b"\x84\x0f", 0), (0x40F, 2))

    def test_read_index(self):
        # Paragraph IDs: the second byte holds 7 bits, so 0x81 0x7d is followed by 0x82 0x00.
        self.assertEqual(fmtext.read_index(b"\x05", 0), (5, 1))
        self.assertEqual(fmtext.read_index(b"\x80\x00", 0), (128, 2))
        self.assertEqual(fmtext.read_index(b"\x81\x7d", 0), (381, 2))
        self.assertEqual(fmtext.read_index(b"\x82\x00", 0), (384, 2))
        self.assertIsNone(fmtext.read_index(b"\x81\x80", 0))

    def test_line_header(self):
        self.assertEqual(fmtext.parse_line_header(b"\x13\x84\x12\x0e\x98\xaa\xa9"), {"para": 0x80 + (4 << 7 | 0x12), "font": 0x0E})
        self.assertEqual(fmtext.parse_line_header(b"\x10\x92\xaa\xa9"), {})
        self.assertIsNone(fmtext.parse_line_header(b"\x13\x84"))

    def test_prefix_with_extra_bit(self):
        data = document(segment(1, line(b"x\n", para=1, font=2).replace(b"\x40\x01\x02", b"\x40\x11\x00")))
        self.assertEqual([ln.raw for ln, _ in fmtext.iter_lines(data)], [b"x\n"])

    def test_fm7_line_with_footnote_byte_and_flag_0x80(self):
        # FM7 lines holding a footnote reference have byte 0x10 after the 00 00
        # prefix; a line after a run-in head carries flag 0x80. Both are text.
        foot = line(b"Has a note.\n", para=2, font=3, prefix=PREFIX7).replace(b"\x00\x00\x00\x60", b"\x00\x00\x10\x60")
        runin = line(b"After the head.\n", para=3, font=3, prefix=PREFIX7).replace(b"\x00\x00\x00\x60", b"\x00\x00\x00\xe0")
        data = document(segment7(1, line(b"Title\n", para=1, font=3, prefix=PREFIX7), foot, runin), header=HEADER7)
        self.assertEqual([ln.raw for ln, _ in fmtext.iter_lines(data)], [b"Title\n", b"Has a note.\n", b"After the head.\n"])

    def test_fm14_mixes_in_lines_with_the_9_0_prefix(self):
        # FM 14 writes most lines 40 01 02 ..., but some (a chapter's first page) 40 00 00 ...
        header = b"<MakerFile 14.0>\r\n\x1a\x00" + b"\x00" * 40
        old = line(b"First page.\n", para=1, font=2, prefix=b"\x40\x00")
        data = document(segment(1, old, line(b"Second.\n", para=2, font=2), line(b"Third.\n", para=2, font=2)), header=header)
        self.assertEqual([p.text for p in fmtext.paragraphs(data)], ["First page.", "Second.", "Third."])

    def test_other_prefix_needs_a_line_header(self):
        # 40 00 02 40 01 inside binary data is not a line; nor does it hide the real line it overlaps.
        real = line(b"Kept.\n", para=1, font=2)
        fake = b"\x10\xff\xff\x40\x00\x02"
        data = document(segment(1, line(b"Start.\n", para=1, font=2), fake + real[len(b"\x13\x01\x02\x05"):]))
        self.assertEqual([p.text for p in fmtext.paragraphs(data)], ["Start.", "Kept."])

    def test_fm7_flags_hi_with_bit_0x04(self):
        # FM7 also writes flags-hi 06 and 46; rejecting them lost the line and the ones after it.
        odd = line(b"Odd flags.\n", para=2, font=3, prefix=PREFIX7).replace(b"\x00\x00\x00\x60", b"\x00\x00\x46\x60")
        data = document(segment7(1, line(b"Title\n", para=1, font=3, prefix=PREFIX7), odd, line(b"After.\n", para=3, font=3, prefix=PREFIX7)), header=HEADER7)
        self.assertEqual([ln.raw for ln, _ in fmtext.iter_lines(data)], [b"Title\n", b"Odd flags.\n", b"After.\n"])

    def test_prefix_follows_the_file_not_the_signature(self):
        # Signature says 10.0, lines use the 9.0 prefix (seen in files saved by mixed versions).
        data = document(segment(1, line(b"old prefix\n", para=1, font=2, prefix=b"\x40\x00")))
        self.assertEqual(fmtext.line_prefix(data), (0x40, 0x00))
        self.assertEqual([p.text for p in fmtext.paragraphs(data)], ["old prefix"])

    def test_version_check(self):
        with self.assertRaises(fmtext.FormatError):
            fmtext.major_version(b"<MIFFile 10.0>")
        self.assertEqual(fmtext.text_encoding(9), "utf-8")
        self.assertEqual(fmtext.text_encoding(7), "mac_roman")


class FlowTests(unittest.TestCase):
    def test_reading_order_and_cells(self):
        segs = fmtext.segments(sample())
        self.assertEqual([s.seq for s in fmtext.main_flow(segs)], [1, 2])
        self.assertEqual({s.table for s in segs if s.table is not None}, {0x40})
        self.assertEqual(fmtext.table_cell_count(sample()), 4)

    def test_sequence_numbers_wrap(self):
        # 127 is followed by 1 again; the frame tells the two "1" segments apart.
        data = document(
            segment(1, line(b"late\n", para=9), frame=0x21),
            segment(127, line(b"middle\n", para=8), frame=0x21),
            segment(1, line(b"first\n", para=1), frame=0x20),
            *[segment(n, line(b"x\n", para=2), frame=0x20) for n in range(2, 127)],
        )
        texts = [p.text for p in fmtext.paragraphs(data)]
        self.assertEqual((texts[0], texts[-2], texts[-1]), ("first", "middle", "late"))

    def test_header_bytes_not_taken_for_line_header(self):
        # Row 0x1F, column 0 looks like the start of a line header; the cell header wins.
        data = document(cell(0x40, line(b"x\x0b", para=5, font=0x20), row=0x1F, col=0))
        seg = fmtext.segments(data)[0]
        self.assertEqual((seg.table, seg.row, seg.col), (0x40, 0x1F, 0))


class TableTests(unittest.TestCase):
    def test_rows(self):
        rows = fmtext.table_rows(sample())
        self.assertEqual([(r.group, r.row, r.prev, r.next, r.heading) for r in rows], [(1, 2, 1, 0, False), (1, 1, 0, 2, True)])

    def test_table_follows_its_anchor(self):
        items = fmtext.flow_items(sample())
        kinds = [type(i).__name__ for i in items]
        self.assertEqual(kinds, ["RawParagraph", "RawParagraph", "RawTable", "RawParagraph"])
        table = items[2]
        self.assertEqual(table.heading_rows, 1)
        self.assertEqual([[c.paragraphs[0].text for c in row] for row in table.rows], [["Name", "Value"], ["a|2", "b2"]])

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

    def test_first_frame_with_object_type_01_is_main_flow(self):
        data = document(
            b"\x00" * 64,
            segment7(1, line(b"Chapter opening\n", para=1, font=0x08, prefix=PREFIX7), obj_type=0x01),
            segment7(2, line(b"Next page\n", para=2, font=0x08, prefix=PREFIX7)),
            header=HEADER7,
        )
        self.assertEqual([p.text for p in fmtext.paragraphs(data)], ["Chapter opening", "Next page"])

    def test_format_with_many_tab_stops(self):
        tabs = b"".join(bytes([0x10 + k, 0x00, 0x01, 0x00, 0x00]) for k in range(45))
        rec = b"\x00\x00\x06\x06\x01\x00\x00\x00\x00\x00\x00\x00\x01\x00\x00\x00" + bytes([0x2D, 45]) + tabs + b"\x06Normal" + b"\x00" * 30
        self.assertEqual([(f.name, f.font) for f in fmtext.paragraph_formats(HEADER7 + rec)], [("Normal", 0x2D)])

    def test_continuation_lines_without_a_header(self):
        # When nothing changes from the line before, an FM7 continuation line
        # has no header at all: the record follows the previous line directly.
        def bare(text: bytes, flags: int) -> bytes:
            return PREFIX7 + bytes([0x00, flags, len(text)]) + text

        data = document(
            b"\x00" * 64,
            segment7(
                1,
                line(b"One ", end=False, para=1, font=0x08, prefix=PREFIX7),
                bare(b"two ", 0x00),
                bare(b"three.\n", 0x40),
                line(b"Next\n", para=2, font=0x08, prefix=PREFIX7),
            ),
            header=HEADER7,
        )
        self.assertEqual([p.text for p in fmtext.paragraphs(data)], ["One two three.", "Next"])

    def test_rejects_candidates_holding_nul_bytes(self):
        # Format data can look like a line record; real text never holds a NUL byte.
        data = document(
            b"\x00" * 64,
            segment7(
                1,
                line(b"Real text\n", para=1, font=0x08, prefix=PREFIX7),
                line(b"\x00\x01\x05\x00H", para=2, font=0x04, prefix=PREFIX7),
            ),
            header=HEADER7,
        )
        self.assertEqual([p.text for p in fmtext.paragraphs(data)], ["Real text"])

    def test_formats_and_guess(self):
        data = self.sample7()
        self.assertEqual([(f.name, f.font) for f in fmtext.paragraph_formats(data)], [("Heading", 8), ("Body", 13)])
        self.assertEqual([b.tag for b in decode(data).blocks], ["Heading", "Body"])


class LongLineAndFm8Tests(unittest.TestCase):
    def test_line_over_127_bytes_has_a_two_byte_length(self):
        text = b"x" * 200 + b"\n"
        rec = bytes([0x11, 0x01, 0x05]) + b"\x40\x01\x02\x60"  # header (para 1), prefix, flags
        n = len(text) - 0x80
        rec += bytes([0x80 | (n >> 7), n & 0x7F]) + text
        data = document(segment(1, rec, line(b"Next\n", para=2)))
        self.assertEqual([p.text for p in fmtext.paragraphs(data)], ["x" * 200, "Next"])

    def test_candidates_holding_nul_bytes_are_not_lines(self):
        junk = bytes([0x11, 0x03, 0x05]) + b"\x40\x01\x02\x60\x06\x00\x01\x02\x03\x00\x0a"
        data = document(segment(1, line(b"Real\n", para=1), junk, line(b"Also real\n", para=2)))
        self.assertEqual([p.text for p in fmtext.paragraphs(data)], ["Real", "Also real"])

    def test_fm8_uses_the_fm9_line_prefix_and_its_own_font_escape(self):
        header = b"<MakerFile 8.0H>\r\n\x1a\x00" + b"\x00" * 40
        self.assertEqual(fmtext.line_prefix(header), (0x40, 0x00))
        runs, _ = fmtext.decode_runs(b"a \x1b\x03\xe0\x5c\x1bword\x1b\x03\xe0\x06\x1b b", 6, "utf-8")
        self.assertEqual(runs, [("a ", 6), ("word", 0x5C), (" b", 6)])

    def test_line_prefix_can_carry_bit_0x80(self):
        # 40 81 (FM 10+), 40 80 (FM8), 00 80 (FM7): seen on long lines and lines with
        # links; such lines were dropped before.
        data = document(segment(1, line(b"One\n", para=1), line(b"Two\n", para=2, prefix=b"\x40\x81"), line(b"Three\n", para=3)))
        self.assertEqual([p.text for p in fmtext.paragraphs(data)], ["One", "Two", "Three"])

    def test_hidden_flow_text_is_dropped(self):
        # Hidden conditional text lives in a flow tagged HIDDEN: 02 06 <first> <last> 00 <flags> 00 <tag>.
        flows = b"\x00\x02\x06\x0d\x0d\x00\x11\x00\x01A\x00\x00\x02\x06\x29\x29\x00\x50\x00\x06HIDDEN\x00\x00"
        data = document(
            flows,
            segment(1, line(b"Shown\n", para=1), frame=0x0D),
            segment(1, line(b"Hidden\n", para=2), frame=0x29),
        )
        self.assertEqual(fmtext.hidden_frames(data), {0x29})
        self.assertEqual([p.text for p in fmtext.paragraphs(data)], ["Shown"])

    def test_structured_fm8_body_segments_use_object_type_03(self):
        header = b"<MakerFile 8.0H>\r\n\x1a\x00" + b"\x00" * 40
        p8 = b"\x40\x00"
        data = document(
            segment(1, line(b"First page\n", para=1, prefix=p8), obj_type=0x03),
            segment(2, line(b"Second page\n", para=2, prefix=p8), obj_type=0x03),
            header=header,
        )
        self.assertTrue(all(s.is_main_flow for s in fmtext.segments(data)))
        self.assertEqual([p.text for p in fmtext.paragraphs(data)], ["First page", "Second page"])

    def test_first_frame_with_object_type_02_and_flow_ends(self):
        # FM9+: a chapter's first text frame can have object type 0x02, which master-
        # and reference-page frames also have. Those are one-segment flows numbered 1
        # that end in 0b, so they can't continue into the body or be kept beside it.
        data = document(
            segment(1, line(b"Running header\x0b", para=9), obj_type=0x02, frame=0x05),
            segment(1, line(b"openObjectId <$relfilename> <$ObjectId> and more building blocks\x0b", para=8), obj_type=0x02, frame=0x07),
            segment(1, line(b"First page\n", para=1), obj_type=0x02, frame=0x0A),
            segment(2, line(b"Second page\n", para=2), frame=0x0C),
        )
        self.assertEqual([p.text for p in fmtext.paragraphs(data)], ["First page", "Second page"])

    def test_one_page_flow_of_type_02_beats_a_reference_page(self):
        data = document(
            segment(1, line(b"openObjectId <$relfilename>:<$ObjectType> <$ObjectId> <$paratext>\x0b", para=8), obj_type=0x02, frame=0x07),
            segment(1, line(b"Contents\n", para=1), line(b"Chapter one\x0b", para=2), obj_type=0x02, frame=0x0A),
        )
        self.assertEqual([p.text for p in fmtext.paragraphs(data)][0], "Contents")


class FormatTests(unittest.TestCase):
    def test_paragraph_formats(self):
        names = [(f.name, f.font) for f in fmtext.paragraph_formats(sample())]
        self.assertEqual(names, [("Heading", 0x30), ("Body", 0x20), ("TableBody", 0x20)])

    def test_format_blocks_with_other_weights_and_flags(self):
        # Display faces have weights besides 05, 06 and 09, and block bytes 4
        # and 5 are not always zero (header and footer formats).
        blocks = [
            b"\x06\x0a\x01\x00\x00\x00\x00\x01\x00\x00\x01\x00\x00\x00",
            b"\x06\x06\x05\x00\x00\x02\x00\x01\x00\x00\x02\x00\x00\x00",
            b"\x06\x06\x01\x00\x01\x00\x00\x01\x00\x00\x01\x00\x00\x00",
        ]
        data = HEADER7 + b"".join(
            b"\x00\x00" + blk + bytes([font, 0, len(name)]) + name.encode() + b"\x00" * 30
            for blk, font, name in zip(blocks, (2, 13, 23), ("Chapter Title", "subtitle", "Footer-R"))
        )
        got = [(f.name, f.font) for f in fmtext.paragraph_formats(data)]
        self.assertEqual(got, [("Chapter Title", 2), ("subtitle", 13), ("Footer-R", 23)])

    def test_guess_prefers_non_table_names(self):
        g = fmtext.TagGuesser.from_data(sample())
        self.assertEqual(g.candidates(0x20), ["Body"])
        self.assertEqual(g.guess(0x30), "Heading")
        self.assertIsNone(g.guess(0x99))


class VariableTests(unittest.TestCase):
    def doc(self, version: str) -> bytes:
        text = b"Use " + ANCHOR + ESC_FONT + b"\x31\x1b" + version.encode() + ESC_FONT + b"\x20\x1b" + ANCHOR + b" now.\n"
        return document(
            user_variable("Version", "<Bold>" + version + "<Default \xb6 Font>"),
            user_variable("Page", "<$curpagenum>"),
            segment(1, line(text, para=1, font=0x20)),
        )

    def test_definitions(self):
        self.assertEqual(fmtext.user_variables(self.doc("1.0")), {"Version": "1.0"})

    def test_stale_text_is_replaced(self):
        shared = fmtext.user_variables(self.doc("2.5"))
        para = fmtext.flow_items(self.doc("1.0"), shared)[0]
        self.assertEqual(para.text, "Use 2.5 now.")
        self.assertEqual(para.runs, [("Use ", 0x20), ("2.5", 0x31), (" now.", 0x20)])

    def test_same_text_is_left_alone(self):
        para = fmtext.flow_items(self.doc("1.0"), {"Version": "1.0", "Other": "x"})[0]
        self.assertEqual(para.text, "Use 1.0 now.")


class ImageTests(unittest.TestCase):
    def test_embedded_images_without_duplicates(self):
        data = document(image(b"TIFF", b"II*\x00abc"), image(b"PNG", b"\x89PNGxyz"), image(b"TIFF", b"II*\x00abc"))
        self.assertEqual(fmtext.embedded_images(data), [("tif", b"II*\x00abc"), ("png", b"\x89PNGxyz")])


class DecodeTests(unittest.TestCase):
    def test_document(self):
        with self.assertLogs("fm2md", "INFO") as cm:
            doc = decode(sample())
        self.assertIn("1 tables converted", cm.output[0])
        self.assertEqual([type(b) for b in doc.blocks], [Paragraph, Paragraph, Table, Paragraph])
        paras = [b for b in doc.blocks if isinstance(b, Paragraph)]
        self.assertEqual([p.tag for p in paras], ["Heading", "Body", "Body"])
        self.assertEqual([r.char_tag for r in paras[2].runs], [None, "font-49", None])
        self.assertIn("guessed from font 32", doc.tag_notes["Body"])
        self.assertEqual(doc.char_tags(), {"font-49"})


if __name__ == "__main__":
    unittest.main()
