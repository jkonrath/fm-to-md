"""Conditional text: the condition catalog, conditional fonts, hidden text and its
HTML-comment rendering. Synthetic bytes only."""

from __future__ import annotations

import unittest

from fm2md import catalog, fmtext
from fm2md.config import load_style_map
from fm2md.markdown import MarkdownRenderer
from fm2md.model import Document, Paragraph, Run
from fm2md.reader import decode
from tests.synth import HEADER7, PREFIX7, document, line, segment, segment7

HEADER8 = b"<MakerFile 8.0H>\r\n\x1a\x00" + b"\x00" * 40


def cond_record(name: str, shown: bool, system: bool = False) -> bytes:
    """A condition catalog record: <shown> <style> <color+1> 01 <04|05> 00 <name>."""
    return bytes([1 if shown else 0, 3, 3, 1, 5 if system else 4, 0, len(name)]) + name.encode()


def cond_catalog(*records: bytes) -> bytes:
    return b"\x00\x03\x00" + b"".join(records) + b"\x00\x02\x00\x01\x04"


def font7(weight: int = 0x06, angle: int = 0x01, condition: int = 0, catalog_record: bool = False) -> bytes:
    """An FM7 font record; a character catalog record when ``catalog_record``."""
    lead = b"\x00\x00\x13\x00\x81\x00" if catalog_record else b"\x00\x01\x13\x01\x81\x00"
    body = bytes([0x06, weight, angle, 0, 0, 0, 0, 1, 0, condition, 1, 0, 0, 0, 0x0C])
    return lead + body + b"\x00" * 20


def flows(hidden_frame: int) -> bytes:
    """The text-flow list: a main flow in frame 0x0d and the HIDDEN flow."""
    return b"\x00\x02\x06\x0d\x0d\x00\x11\x00\x01A\x00\x00\x02\x06" + bytes([hidden_frame] * 2) + b"\x00\x50\x00\x06HIDDEN\x00\x00"


def marker(mid: int, text: str) -> bytes:
    """A conditional-text marker record: <ID> 0b 00 <length> <text> 00."""
    return b"\x00" + bytes([mid, 0x0B, 0, len(text)]) + text.encode() + b"\x00"


class CatalogTest(unittest.TestCase):
    def test_condition_catalog(self):
        data = HEADER7 + b"\xff" * 8 + cond_catalog(
            cond_record("Comment", False), cond_record("ShowMe", True), cond_record("FM8_TRACK", True, True)
        ) + b"\xff" * 8
        conds = catalog.conditions(data)
        self.assertEqual([(c.name, c.shown, c.system) for c in conds],
                         [("Comment", False, False), ("ShowMe", True, False), ("FM8_TRACK", True, True)])

    def test_fm8_names_only_when_one_condition_fits(self):
        conds = [catalog.Condition("Comment", False, False), catalog.Condition("A", False, False),
                 catalog.Condition("B", True, False), catalog.Condition("C", True, False)]
        self.assertEqual(catalog.condition_name(2, conds, 8, hidden=True), "A")
        self.assertIsNone(catalog.condition_name(2, conds, 8, hidden=False))  # B or C
        self.assertEqual(catalog.condition_name(2, conds, 7, hidden=False), "B")  # FM7: by position

    def test_fm72_numbers_catalog_records_after_the_fonts_in_use_before_it(self):
        # Stored: two catalog records, then fonts in use. Text uses 3, 4 and 7, so the
        # catalog takes 5 and 6 and the third font in use becomes 7.
        fonts = font7(catalog_record=True) + font7(catalog_record=True)
        fonts += font7(0x09) + font7() + font7(angle=0x05, condition=1)
        text = segment7(1, line(b"a \x1b\x04\x80\x03\x1bbold\x1b\x04\x80\x04\x1b \x1b\x04\x80\x07\x1bshown\x1b\x04\x80\x04\x1b\n", para=1, font=4, prefix=PREFIX7))
        data = HEADER7 + b"\x00" * 64 + text + b"\xff" * 8 + fonts + b"\xff" * 8
        recs = catalog.font_records(data)
        self.assertTrue(recs[3].bold)
        self.assertFalse(recs[4].bold)
        self.assertEqual((recs[7].italic, recs[7].condition), (True, 1))
        self.assertEqual(catalog.font_conditions(data), {7: 1})


class EscapeTest(unittest.TestCase):
    def test_each_file_has_its_own_font_escape_code(self):
        for code in (b"\x02\xa0", b"\x04\x80", b"\x01\x40", b"\x02\x70"):
            runs, _ = fmtext.decode_runs(b"a \x1b" + code + b"\x12\x1bb\x1b" + code + b"\x04\x1b c", 4, "utf-8")
            self.assertEqual(runs, [("a ", 4), ("b", 0x12), (" c", 4)])


class HiddenTextTest(unittest.TestCase):
    def test_fm8_hidden_text_goes_back_to_its_marker(self):
        p8 = b"\x40\x00"
        main = segment(1, line(b"First\n", para=1, prefix=p8), line(b"\x1c\x02\x50\x09\x1cShown text\n", para=2, prefix=p8), frame=0x0D)
        hidden = segment(1, line(b"\x1c\x02\x50\x0a\x1cHidden text\x1c\x02\x50\x0b\x1c\n", para=3, prefix=p8), frame=0x29)
        marks = b"\x00\x03\x00" + marker(9, "+654") + marker(10, "-654") + marker(11, "=654")
        data = document(flows(0x29), marks, main, hidden, header=HEADER8)
        items = [i for i in fmtext.flow_items(data) if isinstance(i, fmtext.RawParagraph)]
        self.assertEqual([(i.text, i.hidden) for i in items], [("First", False), ("Hidden text", True), ("Shown text", False)])
        self.assertEqual([p.text for p in fmtext.paragraphs(data)], ["First", "Shown text"])

    def test_hidden_text_without_a_marker_goes_at_the_end(self):
        data = document(flows(0x29), segment(1, line(b"Shown\n", para=1), frame=0x0D), segment(1, line(b"Hidden\n", para=2), frame=0x29))
        blocks = decode(data).blocks
        self.assertEqual([(b.text, b.hidden) for b in blocks], [("Shown", False), ("Hidden", True)])

    def test_flow_list_names_a_first_frame_of_another_object_type(self):
        p8 = b"\x40\x00"
        flow = b"\x00\x02\x06\x1e\x80\x75\x00\x11\x00\x01A\x00\x00\x02\x06\x29\x29\x00\x50\x00\x06HIDDEN\x00\x00"
        first = segment(1, line(b"Page one\n", para=1, prefix=p8), frame=0x1E, obj_type=0x1B)
        second = segment(2, line(b"Page two\n", para=2, prefix=p8), frame=0x75, obj_type=0x03)
        # 0x03 is FM8's structured body type: taken because it is the only kind here
        data = document(flow, first, second, header=HEADER8)
        self.assertEqual([p.text for p in fmtext.paragraphs(data)], ["Page one", "Page two"])


class RenderTest(unittest.TestCase):
    def render(self, *blocks: Paragraph) -> str:
        return MarkdownRenderer(load_style_map(None)).render(Document("t", "7.0", list(blocks)))

    def test_inline_conditions(self):
        p = Paragraph("Body", [Run("a "), Run("shown", condition="Show"), Run(" b "), Run("x--y-", condition="Hide", hidden=True)])
        self.assertEqual(self.render(p),
                         'a <!-- condition="Show" -->shown<!-- /condition --> b <!-- condition="Hide" hidden: x&#45;&#45;y-  -->\n')

    def test_whole_paragraphs_merge_into_one_block(self):
        out = self.render(
            Paragraph("Body", [Run("one")], condition="Hide", hidden=True),
            Paragraph("Body", [Run("two")], condition="Hide", hidden=True),
            Paragraph("Body", [Run("three")], condition="Show"),
            Paragraph("Body", [Run("plain")]),
        )
        self.assertEqual(out, '<!-- condition="Hide" hidden\none\n\ntwo\n-->\n\n<!-- condition="Show" -->\nthree\n<!-- /condition -->\n\nplain\n')


class ReaderTest(unittest.TestCase):
    def test_fm7_conditional_runs_and_paragraphs(self):
        conds = cond_catalog(cond_record("Comment", True), cond_record("ShowMe", True), cond_record("HideMe", False))
        fonts = font7() + font7() + font7(condition=1) + font7(condition=2)  # 3, 4, 5 (ShowMe), 6 (HideMe)
        text = segment7(
            1,
            line(b"a \x1b\x02\xa0\x05\x1bshown\x1b\x02\xa0\x03\x1b b \x1b\x02\xa0\x06\x1bhidden\x1b\x02\xa0\x03\x1b\n", para=1, font=3, prefix=PREFIX7),
            line(b"whole\n", para=2, font=6, prefix=PREFIX7),
        )
        data = HEADER7 + b"\x00" * 64 + text + b"\xff" * 8 + conds + b"\xff" * 8 + fonts + b"\xff" * 8
        first, second = decode(data).blocks
        self.assertEqual([(r.text, r.condition, r.hidden) for r in first.runs],
                         [("a ", None, False), ("shown", "ShowMe", False), (" b ", None, False), ("hidden", "HideMe", True)])
        self.assertEqual((second.condition, second.hidden), ("HideMe", True))


if __name__ == "__main__":
    unittest.main()
