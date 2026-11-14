import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import fmexplore  # noqa: E402


class ExploreTests(unittest.TestCase):
    def test_strings(self):
        data = b"\x00\x01Heading1\x00\x01\x01B\x00o\x00d\x00y\x00"
        self.assertEqual(fmexplore.ascii_strings(data), [(2, "Heading1")])
        self.assertIn((13, "le", "Body"), fmexplore.utf16_strings(data))
        # BE and LE overlap by one byte, so both readings are reported.
        self.assertIn((14, "be", "ody"), fmexplore.utf16_strings(data, 3))

    def test_diff_regions(self):
        self.assertEqual(fmexplore.diff_regions(b"abcdef", b"abXdeY"), [(2, 3), (5, 6)])
        self.assertEqual(fmexplore.diff_regions(b"abc", b"abcde"), [(3, 5)])

    def test_find(self):
        data = b"xxHi\x01H\x00i\x00"
        self.assertEqual(fmexplore.find_text(data, "Hi"), [(2, "ascii"), (5, "utf-16le")])

    def test_hexdump(self):
        self.assertTrue(fmexplore.hexdump(b"ABC").startswith("00000000  41 42 43"))


if __name__ == "__main__":
    unittest.main()
