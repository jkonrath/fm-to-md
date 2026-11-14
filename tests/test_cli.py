import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from fm2md.cli import FAILED, OK, main, write_index
from tests.test_book import fake_book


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

    def test_convert_reports_not_implemented_without_crashing(self):
        p = self.fake("a.fm", b"<MakerFile 12.0>")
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
        # title, preface, a, b attempted (TOC skipped): missing files and unreadable ones both logged
        self.assertEqual(len(cm.output), 4)

    def test_write_index(self):
        dest = write_index(self.dir, "guide", [("intro", "intro.md"), ("usage", "usage.md")])
        self.assertEqual(dest.read_text(), "# guide\n\n1. [intro](intro.md)\n1. [usage](usage.md)\n")

    def test_missing_file(self):
        with self.assertLogs("fm2md", "ERROR"):
            self.assertEqual(main(["info", str(self.dir / "nope.fm")]), FAILED)


if __name__ == "__main__":
    unittest.main()
