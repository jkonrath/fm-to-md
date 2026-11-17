"""Rules learned from Jon's FM 10 saves of the k01-k11 test files (set P). Synthetic bytes only."""

import unittest

from fm2md import fmtext
from fm2md.config import load_style_map
from fm2md.markdown import MarkdownRenderer, MdxRenderer
from fm2md.model import Document, Paragraph, Run
from fm2md.reader import decode
from tests.synth import cell, document, line, segment, table_row


def frame_segment(seq: int, *lines: bytes, cls: int, frame: int) -> bytes:
    """A segment whose text-frame record carries a class number of the file's own (not 0x11 or 0x02)."""
    out = b"\x00\x00\x19\x05\x00" + bytes([cls]) + b"\x01" + b"\x00" * 5 + b"\x48\x48"
    out += b"\x00" + bytes([0, 0, frame, seq]) + b"\x01\x00\x00\x00\x00"
    return out + b"".join(lines) + b"\x00" * 100


def table_record(table_id: int, first_row: int, last_row: int, cols: int, cls: int = 0x05) -> bytes:
    """A table record: <class> <table ID> <first row> <last row> 02 <columns>, then six zero bytes."""
    return b"\x13\x13" + bytes([cls, table_id, first_row, last_row, 0x02, cols]) + b"\x00" * 6 + b"\x13"


def footnote(anchor_id: int, number: int, *lines: bytes) -> bytes:
    """A footnote's text: header 01 10 <frame> <anchor ID> 00 <number> 00, then its lines."""
    return b"\x13\x13\x01\x10\x30" + bytes([anchor_id, 0, number, 0]) + b"".join(lines) + b"\x00" * 60


class FrameClassTests(unittest.TestCase):
    def test_one_frame_body_with_the_files_own_class(self):
        # k03 in FM 10: every text frame has class 03, and the body is one frame (sequence 1).
        data = document(
            frame_segment(1, line(b"Left header\x0b", para=9), cls=0x03, frame=0x05),
            frame_segment(1, line(b"Right header\x0b", para=9), cls=0x03, frame=0x06),
            frame_segment(1, line(b"Title\n", para=1), line(b"Body text.\x0b", para=2), cls=0x03, frame=0x0A),
        )
        self.assertEqual([p.text for p in fmtext.paragraphs(data)], ["Title", "Body text."])


class LineTests(unittest.TestCase):
    def test_other_prefix_line_with_a_discretionary_hyphen(self):
        # k09 in FM 10: lines written 40 00 in a 40 01 file can hold 04 (discretionary hyphen).
        old = line(b"discre\x04tionary\n", para=2, font=2, prefix=b"\x40\x00")
        data = document(segment(1, line(b"First.\n", para=1, font=2), old, line(b"Last.\n", para=3, font=2)))
        self.assertEqual([p.text for p in fmtext.paragraphs(data)], ["First.", "discretionary", "Last."])

    def test_forced_line_break(self):
        runs, _ = fmtext.decode_runs(b"forced\x09line break.\n", 1, "utf-8")
        self.assertEqual(runs, [("forced\nline break.", 1)])

    def test_forced_line_break_rendering(self):
        doc = Document("x", "10.0", [Paragraph("Body", [Run("one\n# two")]), Paragraph("Heading1", [Run("a\nb")])])
        out = MarkdownRenderer(load_style_map()).render(doc)
        self.assertIn("one\\\n\\# two", out)
        self.assertIn("# a b", out)


class TableAnchorTests(unittest.TestCase):
    def doc(self, *, listed: tuple[int, ...] = ()) -> bytes:
        # Two tables anchored in one segment that lists neither (k05 in FM 10).
        return document(
            segment(
                1,
                line(b"Before.\n", para=1, font=2),
                line(b"Holds one.\x1c\x02\xb0\x08\x1c\n", para=2, font=2),
                line(b"Between.\n", para=3, font=2),
                line(b"Holds two.\x1c\x02\xb0\x09\x1c\n", para=4, font=2),
                line(b"After.\x0b", para=5, font=2),
                obj_type=0x02,
                listed=listed,
            ),
            cell(0x40, line(b"one\x0b", para=6, font=2), row=1, col=0),
            cell(0x40, line(b"two\x0b", para=7, font=2), row=2, col=0),
            table_record(0x08, 1, 1, 1),
            table_record(0x09, 2, 2, 1),
            table_row(1, 0x40, 1, 0, 0, [0x50]),
            table_row(2, 0x40, 2, 0, 0, [0x52]),
        )

    def test_table_records(self):
        self.assertEqual(fmtext.table_ids(self.doc()), {8: 1, 9: 2})

    def test_tables_follow_their_anchors(self):
        items = fmtext.flow_items(self.doc())
        shape = [i.text if isinstance(i, fmtext.RawParagraph) else f"table {i.group}" for i in items]
        self.assertEqual(shape, ["Before.", "Holds one.", "table 1", "Between.", "Holds two.", "table 2", "After."])

    def test_anchor_pairs_are_not_tables(self):
        # Cross-references and variables are anchored at both ends, with consecutive IDs.
        self.assertEqual(fmtext.table_anchors(b"see \x1c\x02\xb0\x08\x1cthis\x1c\x02\xb0\x09\x1c here"), [])
        self.assertEqual(fmtext.table_anchors(b"table\x1c\x02\xb0\x08\x1c"), [8])


class FootnoteTests(unittest.TestCase):
    def doc(self) -> bytes:
        return document(
            segment(
                1,
                line(b"A note\x1c\x02\x70\x08\x1c here.\n", para=1, font=2),
                line(b"Second\x1c\x02\x70\x09\x1c.\x0b", para=2, font=2),
                obj_type=0x02,
            ),
            footnote(0x08, 0, line(b"First note.\x0b", para=3, font=2)),
            footnote(0x09, 1, line(b"Second note.\x0b", para=3, font=2)),
        )

    def test_footnote_text_is_not_main_flow(self):
        notes = {s.footnote: s.lines[0].raw for s in fmtext.segments(self.doc()) if s.footnote is not None}
        self.assertEqual(notes, {8: b"First note.\x0b", 9: b"Second note.\x0b"})
        self.assertEqual([p.text for p in fmtext.paragraphs(self.doc())], ["A note here.", "Second."])

    def test_footnotes_in_markdown(self):
        doc = decode(self.doc())
        out = MarkdownRenderer(load_style_map()).render(doc)
        self.assertIn("A note[^1] here.", out)
        self.assertIn("Second[^2].", out)
        self.assertTrue(out.rstrip().endswith("[^1]: First note.\n\n[^2]: Second note."))
        self.assertIn("[^2]: Second note.", MdxRenderer(load_style_map()).render(doc))


if __name__ == "__main__":
    unittest.main()
