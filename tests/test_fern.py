"""--fern: the MDX flavor and docs.yml navigation."""

import tempfile
import unittest
from pathlib import Path

from fm2md import fern
from fm2md.cli import OK, main
from fm2md.config import load_style_map
from fm2md.markdown import MdxRenderer
from fm2md.model import Document, Paragraph, Placeholder, Run, Table, TableCell
from tests.test_book import lp
from tests.test_fmtext import sample


def book(*paths: bytes) -> bytes:
    """A book whose component records list these FrameMaker paths in order."""
    table = b"\x00\x03" + b"\x03\x01" + lp(b"<c>unused.fm")
    comps = b"".join(b"\x00\x10\x01" + lp(p) + b"\x00" * 50 for p in paths)
    return b"<BookFile 10.0>\r\n\x1a\x00" + b"\x00" * 32 + table + b"\x00" * 64 + comps


def P(tag, *runs, **kw):
    return Paragraph(tag, [Run(r) if isinstance(r, str) else r for r in runs], **kw)


class MdxTests(unittest.TestCase):
    def render(self, *blocks):
        return MdxRenderer(load_style_map()).render(Document("t.fm", "12.0", list(blocks)))

    def test_braces_and_esm_words_are_escaped(self):
        md = self.render(P("Body", "Set {name} to <x>."), P("Body", "import the file"), P("Body", "export it"))
        self.assertEqual(md, "Set \\{name\\} to \\<x\\>.\n\n&#105;mport the file\n\n&#101;xport it\n")

    def test_code_is_not_escaped(self):
        md = self.render(P("CodeBlock", "if (x) { y(); }"), P("Body", Run("{a}", "Code")))
        self.assertEqual(md, "```\nif (x) { y(); }\n```\n\n`{a}`\n")

    def test_comments_are_jsx(self):
        md = self.render(
            P("Body", "a ", Run("shown", condition="Web"), " b ", Run("x */ y", condition="Print", hidden=True)),
            P("Body", "Hidden para", condition="Print", hidden=True),
            P("Body", "Shown para", condition="Web"),
            Placeholder("frame"),
        )
        self.assertEqual(
            md,
            'a {/* condition="Web" */}shown{/* /condition */} b {/* condition="Print" hidden: x * / y */}\n\n'
            '{/* condition="Print" hidden\nHidden para\n*/}\n\n'
            '{/* condition="Web" */}\nShown para\n{/* /condition */}\n\n'
            "{/* fm2md: frame not converted */}\n",
        )
        self.assertNotIn("<!--", md)

    def test_table_cell_breaks_self_close(self):
        cell = TableCell([P("CellBody", "one"), P("CellBody", "two")])
        self.assertIn("one<br />two", self.render(Table([[cell]])))


class DocsYmlTests(unittest.TestCase):
    def test_nested_navigation(self):
        nav = [
            fern.Section(
                "Guide",
                [
                    fern.Page('Intro "here"', "pages/intro.mdx"),
                    fern.Section("Part 2", [fern.Page("Setup", "pages/setup.mdx"), fern.Page("Setup", "pages/setup-2.mdx")]),
                    fern.Section("Empty", []),
                ],
            )
        ]
        self.assertEqual(
            fern.docs_yml("Guide", nav).split("\n", 5)[5],
            'title: "Guide"\n'
            "navigation:\n"
            '  - section: "Guide"\n'
            "    contents:\n"
            '      - page: "Intro \\"here\\""\n'
            "        path: pages/intro.mdx\n"
            '      - section: "Part 2"\n'
            "        contents:\n"
            '          - page: "Setup"\n'
            "            path: pages/setup.mdx\n"
            '            slug: "setup"\n'
            '          - page: "Setup"\n'
            "            path: pages/setup-2.mdx\n"
            '            slug: "setup-2"\n',
        )

    def test_page_title(self):
        styles = load_style_map()
        doc = Document("a.fm", "12.0", [P("Body", "x"), P("Heading1", "  The   Title ")], metadata={"title": "Meta"})
        self.assertEqual(fern.page_title(doc, styles, "a"), "The Title")
        self.assertEqual(fern.page_title(Document("a.fm", "12.0", metadata={"title": "Meta"}), styles, "a"), "Meta")
        self.assertEqual(fern.page_title(Document("a.fm", "12.0"), styles, "a"), "a")


class CliFernTests(unittest.TestCase):
    def test_book_with_nested_book(self):
        d = Path(tempfile.mkdtemp())
        (d / "one.fm").write_bytes(sample())
        (d / "part").mkdir()
        (d / "part" / "two.fm").write_bytes(sample())
        (d / "part" / "part.book").write_bytes(book(b"<c>two.fm"))
        (d / "guide.book").write_bytes(book(b"<c>one.fm", b"<c>part<c>part.book"))
        out = d / "out"
        with self.assertLogs("fm2md", "INFO"):
            self.assertEqual(main(["convert", str(d / "guide.book"), "-o", str(out), "--fern"]), OK)
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["fern"])
        fd = out / "fern"
        self.assertTrue((fd / "pages" / "one.mdx").exists())
        self.assertTrue((fd / "pages" / "two.mdx").exists())
        self.assertFalse((fd / "index.md").exists())
        self.assertEqual(
            (fd / "fern.config.json").read_text(),
            '{\n  "organization": "your-org-here",\n  "version": "5.216.0"\n}\n',
        )
        yml = (fd / "docs.yml").read_text()
        self.assertIn("\n# instances:\n#   - url: https://your-fern-instance.docs.buildwithfern.com\ntitle:", yml)
        self.assertIn(
            'navigation:\n  - section: "guide"\n    contents:\n'
            '      - page: "one"\n        path: pages/one.mdx\n'
            '      - section: "part"\n        contents:\n'
            '          - page: "two"\n            path: pages/two.mdx\n',
            yml,
        )

    def test_plain_output_flattens_nested_books(self):
        d = Path(tempfile.mkdtemp())
        (d / "one.fm").write_bytes(sample())
        (d / "two.fm").write_bytes(sample())
        (d / "part.book").write_bytes(book(b"<c>two.fm"))
        (d / "guide.book").write_bytes(book(b"<c>one.fm", b"<c>part.book"))
        out = d / "out"
        with self.assertLogs("fm2md", "INFO"):
            self.assertEqual(main(["convert", str(d / "guide.book"), "-o", str(out)]), OK)
        self.assertEqual((out / "index.md").read_text(), "# guide\n\n1. [one](one.md)\n1. [two](two.md)\n")


if __name__ == "__main__":
    unittest.main()
