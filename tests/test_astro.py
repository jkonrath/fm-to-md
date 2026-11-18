"""--astro: an Astro Starlight site whose sidebar follows the book."""

import json
import tempfile
import unittest
from pathlib import Path

from fm2md import astro
from fm2md.cli import OK, USAGE, _link_book, main
from fm2md.config import load_style_map
from fm2md.markdown import MarkdownRenderer
from fm2md.model import Document, Paragraph, Run
from tests.test_fern import book
from tests.test_fmtext import sample


def P(tag, *runs, **kw):
    return Paragraph(tag, [Run(r) if isinstance(r, str) else r for r in runs], **kw)


class ConfigTests(unittest.TestCase):
    def test_nested_sidebar(self):
        nav = [
            astro.Group(
                "Guide",
                [
                    astro.Page('Intro "here"', "intro"),
                    astro.Group("Part 2", [astro.Page("Setup", "setup"), astro.Page("Setup", "setup-2")]),
                    astro.Group("Empty", []),
                ],
            )
        ]
        cfg = astro.astro_config("Guide", nav)
        self.assertIn("import starlight from '@astrojs/starlight';", cfg)
        self.assertIn(
            '\t\t\ttitle: "Guide",\n'
            "\t\t\tsidebar: [\n"
            "\t\t\t\t{\n"
            '\t\t\t\t\tlabel: "Guide",\n'
            "\t\t\t\t\titems: [\n"
            '\t\t\t\t\t\t{ label: "Intro \\"here\\"", slug: "intro" },\n'
            "\t\t\t\t\t\t{\n"
            '\t\t\t\t\t\t\tlabel: "Part 2",\n'
            "\t\t\t\t\t\t\titems: [\n"
            '\t\t\t\t\t\t\t\t{ label: "Setup", slug: "setup" },\n'
            '\t\t\t\t\t\t\t\t{ label: "Setup", slug: "setup-2" },\n'
            "\t\t\t\t\t\t\t],\n"
            "\t\t\t\t\t\t},\n"
            "\t\t\t\t\t],\n"
            "\t\t\t\t},\n"
            "\t\t\t],\n",
            cfg,
        )
        self.assertNotIn("Empty", cfg)
        self.assertEqual(
            astro.index_md("Guide", nav),
            '---\ntitle: "Guide"\n---\n\n1. [Intro "here"](intro/)\n1. Part 2\n   1. [Setup](setup/)\n   1. [Setup](setup-2/)\n',
        )

    def test_page_slug(self):
        self.assertEqual(astro.page_slug("_Ch 1.Intro"), "ch-1intro")
        self.assertEqual(astro.page_slug("__"), "page")

    def test_package_json(self):
        data = json.loads(astro.package_json("guide"))
        self.assertEqual(data["name"], "guide")
        self.assertEqual(set(data["dependencies"]), {"astro", "@astrojs/starlight", "sharp"})


class TitleTests(unittest.TestCase):
    def render(self, doc, referenced=None):
        r = MarkdownRenderer(load_style_map())
        r.title_in_front_matter = True
        r.referenced = referenced
        return r.render(doc)

    def test_title_heading_moves_to_front_matter(self):
        doc = Document("a.fm", "12.0", [P("Heading1", "The Title"), P("Body", "x")], metadata={"title": "The Title"})
        self.assertEqual(self.render(doc), '---\ntitle: "The Title"\n---\n\nx\n')

    def test_linked_title_keeps_an_anchor(self):
        doc = Document("a.fm", "12.0", [P("Heading1", "The Title", targets=["1: H: The Title"]), P("Body", "x")],
                       metadata={"title": "The Title"})
        self.assertEqual(self.render(doc, {"1: H: The Title"}), '---\ntitle: "The Title"\n---\n\n<a id="the-title"></a>\n\nx\n')

    def test_other_headings_stay(self):
        doc = Document("a.fm", "12.0", [P("Body", "x"), P("Heading1", "The Title")], metadata={"title": "The Title"})
        self.assertIn("# The Title", self.render(doc))


class LinkTests(unittest.TestCase):
    def test_links_go_to_page_urls(self):
        r = MarkdownRenderer(load_style_map())
        target = Document("b.fm", "12.0", [P("Heading1", "Far", targets=["9: Heading1: Far"])])
        _link_book(r, [(target, Path("src/content/docs/other.md"))], site=True)
        self.assertEqual(r.external, {"9: Heading1: Far": "../other/#far"})
        _link_book(r, [(target, Path("other.md"))])
        self.assertEqual(r.external, {"9: Heading1: Far": "other.md#far"})


class CliAstroTests(unittest.TestCase):
    def test_book_with_nested_book(self):
        d = Path(tempfile.mkdtemp())
        (d / "_one.fm").write_bytes(sample())
        (d / "part").mkdir()
        (d / "part" / "Two.fm").write_bytes(sample())
        (d / "part" / "index.fm").write_bytes(sample())
        (d / "part" / "part.book").write_bytes(book(b"<c>Two.fm", b"<c>index.fm"))
        (d / "guide.book").write_bytes(book(b"<c>_one.fm", b"<c>part<c>part.book"))
        out = d / "out"
        with self.assertLogs("fm2md", "INFO"):
            self.assertEqual(main(["convert", str(d / "guide.book"), "-o", str(out), "--astro"]), OK)
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["astro"])
        site = out / "astro"
        docs = site / "src" / "content" / "docs"
        self.assertEqual(sorted(p.name for p in docs.iterdir()), ["index-2.md", "index.md", "one.md", "two.md"])
        self.assertTrue((docs / "one.md").read_text().startswith('---\ntitle: "_one"\n'))
        self.assertIn("docsLoader()", (site / "src" / "content.config.ts").read_text())
        self.assertEqual(json.loads((site / "package.json").read_text())["name"], "guide")
        cfg = (site / "astro.config.mjs").read_text()
        self.assertIn(
            '\t\t\t\t\tlabel: "guide",\n\t\t\t\t\titems: [\n'
            '\t\t\t\t\t\t{ label: "_one", slug: "one" },\n'
            '\t\t\t\t\t\t{\n\t\t\t\t\t\t\tlabel: "part",\n\t\t\t\t\t\t\titems: [\n'
            '\t\t\t\t\t\t\t\t{ label: "Two", slug: "two" },\n'
            '\t\t\t\t\t\t\t\t{ label: "index", slug: "index-2" },\n',
            cfg,
        )
        self.assertEqual(
            (docs / "index.md").read_text(),
            '---\ntitle: "guide"\n---\n\n1. [\\_one](one/)\n1. part\n   1. [Two](two/)\n   1. [index](index-2/)\n',
        )

    def test_rejects_other_flavors(self):
        d = Path(tempfile.mkdtemp())
        (d / "one.fm").write_bytes(sample())
        with self.assertLogs("fm2md", "ERROR"):
            self.assertEqual(main(["convert", str(d / "one.fm"), "-o", str(d / "o"), "--astro", "--fern"]), USAGE)
        with self.assertLogs("fm2md", "ERROR"):
            self.assertEqual(main(["convert", str(d / "one.fm"), "-o", str(d / "o"), "--astro", "--flavor", "mdx"]), USAGE)


if __name__ == "__main__":
    unittest.main()
