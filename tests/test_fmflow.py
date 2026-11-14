import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import fmflow  # noqa: E402


def segment(seq: int, *paras: bytes) -> bytes:
    """A synthetic main-flow segment: object record, segment header, then line records."""
    out = b"\x00\x00\x19\x05\x00\x11" + b"\x00" * 8
    out += b"\x00" + bytes([0, 0, 0x0D, seq]) + b"\x01\x00\x00\x00\x00"
    first = True
    for text in paras:
        hdr = b"\x17\x03\x20\x05\x05" if first else b"\x01\x04"
        first = False
        out += hdr + b"\x40\x01\x02\x60" + bytes([len(text)]) + text
    return out + b"\x00" * 100  # gap before the next segment


class FlowTests(unittest.TestCase):
    def test_segments_sorted_by_sequence(self):
        data = (
            b"<MakerFile 10.0>\r\n\x1a\x00"
            + b"\x00" * 40
            + segment(2, b"Second.\n", b"Third with \x1b\x02p\x18\x1bcode\x1b\x02p \x1b.\n")
            + segment(1, b"First.\n")
        )
        self.assertEqual(fmflow.paragraphs(data), ["First.\n", "Second.\n", "Third with code.\n"])
        self.assertEqual([s["seq"] for s in fmflow.main_flow(data)], [1, 2])

    def test_read_int(self):
        self.assertEqual(fmflow.read_int(b"\x05", 0), (5, 1))
        self.assertEqual(fmflow.read_int(b"\x84\x0f", 0), (0x40F, 2))

    def test_score_counts_longest_ordered_run(self):
        answer = "aaaaaaaaaaaaaaaaaaaaaaaaa one bbbbbbbbbbbbbbbbbbbbbbbbb two ccccccccccccccccccccccccc"
        paras = ["a" * 25, "c" * 25, "b" * 25, "z" * 25]
        self.assertEqual(fmflow.score(paras, answer), (4, 2, 1, 1))


if __name__ == "__main__":
    unittest.main()
