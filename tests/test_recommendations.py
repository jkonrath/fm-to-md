"""Tests for the 16 output decisions of 2026-11-18 (cross-references, tables, conditions...)."""

import unittest

from fm2md import fmtext
from fm2md.catalog import FontRecord, character_tag
from fm2md.cli import _drop_toc_entries, _names
from fm2md.config import load_style_map
from fm2md.markdown import MarkdownRenderer, MdxRenderer
from fm2md.model import Document, Paragraph, Run, Table, TableCell
from fm2md.reader import PAGE_REF_RE, _mark_xrefs, select_conditions, xref_spans


def render(blocks, renderer=MarkdownRenderer, **kw):
    doc = Document("t.fm", "10.0", blocks, **kw)
    return renderer(load_style_map(None)).render(doc)


def cell(text, tag="Body", **kw):
    return TableCell([Paragraph(tag, [Run(text)])], **kw)


class CrossReferenceTests(unittest.TestCase):
    def test_page_reference_forms(self):
        for text, kept in [
            ("“Setup” on page 12", "“Setup”"),
            ("Setup, page 3-4", "Setup"),
            ("page 7", ""),
            ("Intro on page iv.", "Intro"),
            ("Table 3", "Table 3"),
        ]:
            m = PAGE_REF_RE.search(text)
            self.assertEqual(text[: m.start()] if m else text, kept, text)

    def test_anchor_table(self):
        data = b"<MakerFile 10.0>" + b"\x00" * 8 + b"3.0a\x00\x00" + b"\x00\x01\x02\x03\x04\x00"
        data += b"\x00\x01\x02\x04\x02\x01" + b"\x00\x01\x02\x05\x03\x01" + b"\x00\x01\x02\x06\x04\x01"
        data += b"\x00\x01\x02\x07\x08\x01\x09\x01" + b"\x00\x01\x02\x08\x08\x02" + b"\xff" * 8
        self.assertEqual(fmtext.anchor_table(data), [(0, 0), (2, 1), (3, 1), (4, 1), (8, 1)])

    def test_xref_source_and_marker_records(self):
        src = b"11111: Heading1: Target"
        data = b"<MakerFile 10.0>" + b"\x00" * 8 + b"\x00\x08\x0a\x00" + bytes([len(src)]) + src + b"\x00"
        data += b"\x00jfake12\x01\x11\x00\x00\x02\x00" + bytes([len(src)]) + src + b"\x00\x00"
        self.assertEqual(fmtext.xref_markers(data), {8: src.decode()})
        self.assertEqual(fmtext.xref_sources(data), {1: src.decode()})

    def test_spans_from_anchor_table(self):
        rp = fmtext.RawParagraph(1, [("See Setup on page 2 now.", None)], anchors=[(4, 2), (21, 3)])
        table = [(0, 0), (2, 1), (3, 5), (4, 5)]
        self.assertEqual(xref_spans(rp, table, {5: "1: H1: Setup"}), [(4, 21, "1: H1: Setup")])
        runs = _mark_xrefs([Run(rp.text)], [(4, 21, "1: H1: Setup")])
        self.assertEqual([r.xref for r in runs], [None, "1: H1: Setup", None])

    def test_link_to_heading_and_paragraph(self):
        blocks = [
            Paragraph("Heading1", [Run("Getting Started")], targets=["1: Heading1: Getting Started"]),
            Paragraph("Body", [Run("A note.")], targets=["2: Body: A note."]),
            Paragraph("Body", [Run("See "), Run("“Getting Started” on page 1", xref="1: Heading1: Getting Started"),
                               Run(" and "), Run("page 2", xref="2: Body: A note."), Run(".")]),
        ]
        text = render(blocks)
        self.assertIn("# Getting Started", text)
        self.assertIn('<a id="xref-2"></a>A note.', text)
        self.assertIn("See [“Getting Started”](#getting-started) and [A note.](#xref-2).", text)

    def test_unknown_target_keeps_text_without_page(self):
        text = render([Paragraph("Body", [Run("See "), Run("Elsewhere on page 9", xref=""), Run(".")])])
        self.assertIn("See Elsewhere.", text)

    def test_link_into_another_chapter(self):
        r = MarkdownRenderer(load_style_map(None))
        r.external = {"9: Heading1: Far": "other.md#far"}
        doc = Document("t.fm", "10.0", [Paragraph("Body", [Run("Far on page 3", xref="9: Heading1: Far")])])
        self.assertIn("[Far](other.md#far)", r.render(doc))


class InlineTests(unittest.TestCase):
    def test_sup_sub_strike(self):
        r = MarkdownRenderer(load_style_map(None))
        self.assertEqual(r.inline("sup", "2"), "<sup>2</sup>")
        self.assertEqual(r.inline("sub", "x"), "<sub>x</sub>")
        self.assertEqual(r.inline("strike", " old "), " ~~old~~ ")

    def test_superscript_override_named(self):
        base = FontRecord(None, False, False)
        self.assertEqual(character_tag(FontRecord(None, False, False, position=1), base), "Superscript")
        self.assertEqual(character_tag(FontRecord(None, False, False, position=2), base), "Subscript")

    def test_soft_hyphen_mid_line_and_line_end(self):
        runs, _ = fmtext.decode_runs(b"soft\x06hyphen and bro\x06", None, "utf-8")
        self.assertEqual(runs, [("soft­hyphen and bro", None)])

    def test_hard_space(self):
        runs, _ = fmtext.decode_runs(b"a\x11b", None, "mac_roman")
        self.assertEqual(runs[0][0], "a b")

    def test_run_in_head(self):
        blocks = [Paragraph("Heading2", [Run("Note")]), Paragraph("Body", [Run("Text after.")], run_in=True)]
        self.assertEqual(render(blocks).strip(), "**Note.** Text after.")
        blocks = [Paragraph("Heading2", [Run("Note:")]), Paragraph("Body", [Run("Text.")], run_in=True)]
        self.assertEqual(render(blocks).strip(), "**Note:** Text.")


class TableTests(unittest.TestCase):
    def test_straddles_make_html(self):
        rows = [
            [cell("A"), cell("B")],
            [cell("wide", colspan=2), TableCell(hidden=True)],
            [cell("tall", rowspan=2), cell("x")],
            [TableCell(hidden=True), cell("y < z")],
        ]
        text = render([Table(rows, heading_rows=1)])
        self.assertIn("<thead>\n<tr><th>A</th><th>B</th></tr>\n</thead>", text)
        self.assertIn('<td colspan="2">wide</td>', text)
        self.assertIn('<td rowspan="2">tall</td>', text)
        self.assertIn("<tr><td>y &lt; z</td></tr>", text)

    def test_title_row_alone_is_not_a_straddle(self):
        rows = [[cell("Title", colspan=2), TableCell(hidden=True)], [cell("a"), cell("b")]]
        text = render([Table(rows, heading_rows=2)])
        self.assertIn("**Title**", text)
        self.assertIn("| a | b |", text)

    def test_lists_in_cells_keep_markers(self):
        c = TableCell([Paragraph("Bulleted", [Run("one")]), Paragraph("Bulleted", [Run("two")]),
                       Paragraph("Numbered", [Run("first")]), Paragraph("Numbered", [Run("second")])])
        text = render([Table([[cell("H")], [c]], heading_rows=1)])
        self.assertIn("| • one<br>• two<br>1. first<br>2. second |", text)

    def test_no_heading_row_keeps_empty_header(self):
        text = render([Table([[cell("a"), cell("b")]])])
        self.assertTrue(text.startswith("|  |  |\n| --- | --- |\n| a | b |"))

    def test_mdx_html_table_escapes_braces(self):
        rows = [[cell("a"), cell("b")], [cell("{x}", colspan=2), TableCell(hidden=True)]]
        text = render([Table(rows, heading_rows=1)], MdxRenderer)
        self.assertIn("&#123;x&#125;", text)


class OtherTests(unittest.TestCase):
    def test_footnote_paragraphs_indented(self):
        doc_kw = {"footnotes": [(1, [Paragraph("Footnote", [Run("First.")]), Paragraph("Footnote", [Run("Second.")])])]}
        text = render([Paragraph("Body", [Run("x"), Run("", note=1)])], **doc_kw)
        self.assertIn("[^1]: First.\n\n    Second.", text)

    def test_tag_comments(self):
        r = MarkdownRenderer(load_style_map(None))
        r.tag_comments = True
        doc = Document("t.fm", "10.0", [Paragraph("Odd", [Run("x")]), Paragraph("Body", [Run("y")])])
        self.assertEqual(r.render(doc), "<!-- tag: Odd -->\nx\n\ny\n")

    def test_images_section(self):
        r = MarkdownRenderer(load_style_map(None))
        text = r.images_section(["a-images/image-1.png", "a-images/image-2.tif"])
        self.assertIn("![Image 1](a-images/image-1.png)\n\n![Image 2](a-images/image-2.tif)", text)

    def test_select_conditions(self):
        doc = Document("t.fm", "7.0", [
            Paragraph("Body", [Run("shown")], condition="Print"),
            Paragraph("Body", [Run("hidden")], condition="Web", hidden=True),
            Paragraph("Body", [Run("a "), Run("b", condition="Print"), Run("c", condition="Web", hidden=True)]),
        ])
        select_conditions(doc, show={"Web"}, hide={"Print"})
        self.assertEqual(render(doc.blocks).strip(), "hidden\n\na c")

    def test_condition_names_from_flags(self):
        self.assertEqual(_names(["A,B", " C "]), {"A", "B", "C"})

    def test_toc_keeps_text_before_entries(self):
        doc = Document("TOC.fm", "10.0", [
            Paragraph("Body", [Run("How to read this book.")]),
            Paragraph("Heading1TOC", [Run("Intro\t1")]),
            Paragraph("Body", [Run("reference page text")]),
        ])
        self.assertTrue(_drop_toc_entries(doc))
        self.assertEqual([b.text for b in doc.blocks], ["How to read this book."])
        only = Document("TOC.fm", "10.0", [Paragraph("Body", [Run("Contents")]), Paragraph("x", [Run("A\t3")])])
        self.assertFalse(_drop_toc_entries(only))


if __name__ == "__main__":
    unittest.main()
