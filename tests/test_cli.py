import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from fm2md.cli import FAILED, OK, main, write_index
from tests.test_book import fake_book
from tests.test_fmtext import sample


class CliTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def fake(self, name, header):
        p = self.dir / name
        p.write_bytes(header + b"\x00" * 64)
        return p

    def test_info(self):
        p = self.fake("a.fm", b"<MakerFile 9.0>")
        buf = StringIO()
        with redirect_stdout(buf):
            self.assertEqual(main(["info", str(p)]), OK)
        self.assertIn("kind:      document", buf.getvalue())
        self.assertIn("major 9", buf.getvalue())

    def test_convert_writes_markdown(self):
        p = self.dir / "a.fm"
        p.write_bytes(sample())
        cfg = self.dir / "styles.json"
        cfg.write_text('{"paragraph": {"Heading": "h1"}, "character": {"font-49": "bold"}}')
        out = self.dir / "out"
        with self.assertLogs("fm2md", "INFO"):
            self.assertEqual(main(["convert", str(p), "-o", str(out), "--config", str(cfg)]), OK)
        self.assertEqual(
            (out / "a.md").read_text(),
            (
                "# A heading\n\nBody one.\n\n"
                "| Name | Value |\n| --- | --- |\n| a\\|2 | b2 |\n\n"
                "Body **bold** text.\n"
            ),
        )

    def test_convert_with_images_and_variables(self):
        from tests.synth import document, image, line, segment, user_variable

        anchor = b"\x1c\x02\xc0\x05\x1c"
        (self.dir / "a.fm").write_bytes(
            document(
                user_variable("Version", "1.0"),
                image(b"PNG", b"\x89PNGdata"),
                segment(1, line(b"Use " + anchor + b"1.0" + anchor + b".\n", para=1, font=2)),
            )
        )
        (self.dir / "vars.fm").write_bytes(document(user_variable("Version", "2.5")))
        out = self.dir / "out"
        args = ["convert", str(self.dir / "a.fm"), "-o", str(out), "--images", "--variables", str(self.dir / "vars.fm")]
        with self.assertLogs("fm2md", "INFO"):
            self.assertEqual(main(args), OK)
        text = (out / "a.md").read_text()
        self.assertTrue(text.startswith("Use 2.5.\n"))
        self.assertIn("1 embedded image saved in a-images/", text)
        self.assertEqual((out / "a-images" / "image-1.png").read_bytes(), b"\x89PNGdata")

    def test_convert_writes_front_matter_unless_told_not_to(self):
        from tests.test_metadata import doc_bytes, info_record, xmp

        p = self.dir / "m.fm"
        p.write_bytes(doc_bytes(info_record(("Title", "T")), xmp()))
        with self.assertLogs("fm2md", "INFO"):
            self.assertEqual(main(["convert", str(p), "-o", str(self.dir / "a")]), OK)
            self.assertEqual(main(["convert", str(p), "-o", str(self.dir / "b"), "--no-metadata"]), OK)
        self.assertTrue((self.dir / "a" / "m.md").read_text().startswith('---\ntitle: "T"\n'))
        self.assertEqual((self.dir / "b" / "m.md").read_text(), "Some text\n")

    def test_tags_shows_how_tags_were_found(self):
        p = self.dir / "a.fm"
        p.write_bytes(sample())
        buf = StringIO()
        with redirect_stdout(buf):
            self.assertEqual(main(["tags", str(p)]), OK)
        self.assertIn("Heading  (guessed from font 48)", buf.getvalue())
        self.assertIn("font-49  (character font", buf.getvalue())

    def test_convert_reports_unsupported_version_without_crashing(self):
        p = self.fake("a.fm", b"<MakerFile 6.0>")
        with self.assertLogs("fm2md", "ERROR"):
            self.assertEqual(main(["convert", str(p), "-o", str(self.dir / "out")]), FAILED)

    def test_mif_rejected(self):
        p = self.fake("a.mif", b"<MIFFile 12.00>")
        with self.assertLogs("fm2md", "ERROR") as cm:
            self.assertEqual(main(["convert", str(p), "-o", str(self.dir / "out")]), FAILED)
        self.assertIn("MIF", cm.output[0])

    def test_info_lists_book_components(self):
        p = self.dir / "b.book"
        p.write_bytes(fake_book())
        buf = StringIO()
        with redirect_stdout(buf):
            self.assertEqual(main(["info", str(p)]), OK)
        out = buf.getvalue()
        self.assertIn("../common/preface.fm", out)
        self.assertIn("TOC.fm  [generated: TOC]", out)

    def test_convert_book_continues_past_failures(self):
        p = self.dir / "b.book"
        p.write_bytes(fake_book())
        (self.dir / "a.fm").write_bytes(b"<MakerFile 10.0>" + b"\x00" * 32)
        with self.assertLogs("fm2md", "ERROR") as cm:
            self.assertEqual(main(["convert", str(p), "-o", str(self.dir / "out")]), FAILED)
        # title, preface, a, b attempted (TOC skipped): the three missing files are logged
        self.assertEqual(len(cm.output), 3)
        self.assertTrue((self.dir / "out" / "index.md").exists())

    def test_write_index(self):
        dest = write_index(self.dir, "guide", [("intro", "intro.md"), ("usage", "usage.md")])
        self.assertEqual(dest.read_text(), "# guide\n\n1. [intro](intro.md)\n1. [usage](usage.md)\n")

    def test_missing_file(self):
        with self.assertLogs("fm2md", "ERROR"):
            self.assertEqual(main(["info", str(self.dir / "nope.fm")]), FAILED)


if __name__ == "__main__":
    unittest.main()
