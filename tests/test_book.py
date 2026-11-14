import unittest

from fm2md.book import Component, decode_path, parse_book
from fm2md.signature import NotFrameMakerError


def lp(s: bytes) -> bytes:
    return bytes([len(s)]) + s


def fake_book() -> bytes:
    # Header, then a packed path table (flag, 01, length, path), then filler,
    # then component records carrying the paths in book order.
    table = b"\x00\x03" + b"".join(b"\x03\x01" + lp(p) for p in (b"<c>old.fm", b"<c>b.fm", b"<c>a.fm"))
    filler = b"\x00" * 64
    comps = (
        b"\x00\x10\x01" + lp(b"<c>title.fm") + b"\x00\x00\x02" + b"\x00" * 50
        + b"\x00\x04\x01" + lp(b"<c>TOC.fm") + lp(b"TOC") + b"\x08" + b"\x00" * 50
        + b"\x00\x10\x01" + lp(b"<u><c>common<c>preface.fm") + b"\x00" * 50
        + b"\x00\x10\x01" + lp(b"<c>a.fm") + b"\x00" * 50
        + b"\x00\x10\x01" + lp(b"<c>b.fm") + b"\x00"
    )
    return b"<BookFile 10.0>\r\n\x1a\x00" + b"\x00" * 32 + table + filler + comps


class BookTests(unittest.TestCase):
    def test_decode_path(self):
        self.assertEqual(decode_path("<c>a.fm"), "a.fm")
        self.assertEqual(decode_path("<u><c>common<c>preface.fm"), "../common/preface.fm")
        self.assertEqual(decode_path("<u><u><c>x<c>y.fm"), "../../x/y.fm")
        self.assertEqual(decode_path("<r><c>docs<c>a.fm"), "/docs/a.fm")

    def test_components_in_book_order(self):
        comps = parse_book(fake_book())
        self.assertEqual(
            comps,
            [
                Component("title.fm"),
                Component("TOC.fm", "TOC"),
                Component("../common/preface.fm"),
                Component("a.fm"),
                Component("b.fm"),
            ],
        )
        self.assertTrue(comps[1].is_generated)

    def test_rejects_documents(self):
        with self.assertRaises(NotFrameMakerError):
            parse_book(b"<MakerFile 10.0>" + b"\x00" * 40)


if __name__ == "__main__":
    unittest.main()
