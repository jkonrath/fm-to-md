import unittest

from fm2md import metadata
from fm2md.config import load_style_map
from fm2md.markdown import MarkdownRenderer
from fm2md.reader import decode
from tests.synth import HEADER, HEADER7, document, line, segment


def info_record(*pairs: tuple[str, str], encoding: str = "utf-8") -> bytes:
    """The File Info record: 00 00 00 00, a string count, key/value strings, 00."""
    out = b"\x00\x00\x00\x00" + bytes([2 * len(pairs)])
    for key, value in pairs:
        for s in (key.encode("ascii"), value.encode(encoding)):
            n = len(s)
            out += (bytes([n]) if n < 0x80 else bytes([0x80 | n >> 8, n & 0xFF])) + s
    return out + b"\x00"


def xmp(dc: str = "", attrs: bool = True) -> bytes:
    """An XMP packet: FM 7 to 9 write the dates as xap: attributes, FM 10 and later as xmp: elements."""
    if attrs:
        dates = (
            "<rdf:Description about='' xmlns:xap='http://ns.adobe.com/xap/1.0/' "
            "xap:CreateDate='2001-02-03T04:05:06.0Z' xap:ModifyDate='2002-03-04T05:06:07.0Z'></rdf:Description>"
        )
    else:
        dates = (
            "<rdf:Description rdf:about='' xmlns:xmp='http://ns.adobe.com/xap/1.0/'>"
            "<xmp:CreateDate>2001-02-03T04:05:06.0Z</xmp:CreateDate>"
            "<xmp:ModifyDate>2002-03-04T05:06:07.0Z</xmp:ModifyDate></rdf:Description>"
        )
    body = (
        "<?xpacket begin='﻿' id='W5M0MpCehiHzreSzNTczkc9d'?>\n"
        "<x:xmpmeta xmlns:x='adobe:ns:meta/'><rdf:RDF xmlns:rdf='http://www.w3.org/1999/02/22-rdf-syntax-ns#'>"
        "<rdf:Description about='' xmlns:pdf='http://ns.adobe.com/pdf/1.3/' pdf:CreatorTool='Made Up 1.0'></rdf:Description>"
        + dates
        + (f"<rdf:Description about='' xmlns:dc='http://purl.org/dc/elements/1.1/'>{dc}</rdf:Description>" if dc else "")
        + "</rdf:RDF></x:xmpmeta>" + " " * 200 + "\n<?xpacket end='w'?>"
    )
    return body.encode("utf-8")


DC = (
    "<dc:title><rdf:Alt><rdf:li xml:lang='x-default'>Packet title</rdf:li></rdf:Alt></dc:title>"
    "<dc:creator><rdf:Seq><rdf:li>A. Writer</rdf:li><rdf:li>B. Editor</rdf:li></rdf:Seq></dc:creator>"
    "<dc:rights><rdf:Alt><rdf:li xml:lang='x-default'>2001 Example</rdf:li></rdf:Alt></dc:rights>"
)


def doc_bytes(record: bytes, packet: bytes, header: bytes = HEADER) -> bytes:
    body = segment(1, line(b"Some text\n", para=1, font=2))
    return document(b"\x00" * 190 + record + b"\xff" * 16, body, b"\x00" * 64 + packet, header=header)


class InfoTests(unittest.TestCase):
    def test_dates_only(self):
        info = metadata.document_info(doc_bytes(info_record(), xmp(attrs=False)))
        self.assertEqual(info, {"created": "2001-02-03T04:05:06.0Z", "modified": "2002-03-04T05:06:07.0Z"})

    def test_packet_fields(self):
        info = metadata.document_info(doc_bytes(info_record(), xmp(DC)))
        self.assertEqual(info["title"], "Packet title")
        self.assertEqual(info["author"], "A. Writer; B. Editor")
        self.assertEqual(info["copyright"], "2001 Example")
        self.assertEqual(list(info), ["title", "author", "copyright", "created", "modified"])

    def test_record_wins_and_keeps_custom_fields(self):
        long_subject = "x" * 200  # over 127 bytes: a two-byte length
        record = info_record(("Title", "Record title"), ("Subject", long_subject), ("Product Line", "Widgets"))
        info = metadata.document_info(doc_bytes(record, xmp(DC)))
        self.assertEqual(info["title"], "Record title")
        self.assertEqual(info["subject"], long_subject)
        self.assertEqual(info["product_line"], "Widgets")
        self.assertEqual(list(info)[-1], "product_line")

    def test_fm7_record_is_frameroman(self):
        record = info_record(("Title", "Café"), encoding="mac_roman")
        self.assertEqual(metadata.document_info(doc_bytes(record, xmp(), HEADER7))["title"], "Café")

    def test_record_far_into_the_file_is_ignored(self):
        data = HEADER + b"\x00" * 700 + info_record(("Title", "Not info")) + xmp()
        self.assertNotIn("title", metadata.document_info(data))

    def test_no_packet_no_record(self):
        self.assertEqual(metadata.document_info(HEADER + b"\x00" * 64), {})

    def test_fm2017_years_since_1900(self):
        packet = xmp(attrs=False).replace(b"2001-02-03", b"0117-02-03")
        self.assertEqual(metadata.document_info(HEADER + packet)["created"], "2017-02-03T04:05:06.0Z")

    def test_entities_are_refused(self):
        bad = xmp(DC).replace(b"<x:xmpmeta", b"<!DOCTYPE x [<!ENTITY a 'b'>]><x:xmpmeta")
        self.assertEqual(metadata.document_info(HEADER + bad), {})


class FrontMatterTests(unittest.TestCase):
    def test_yaml(self):
        text = metadata.front_matter({"title": 'Say "hi"\\', "created": "2001-02-03T04:05:06.0Z", "modified": "soon"})
        self.assertEqual(
            text,
            '---\ntitle: "Say \\"hi\\"\\\\"\ncreated: 2001-02-03T04:05:06.0Z\nmodified: "soon"\n---\n\n',
        )

    def test_empty(self):
        self.assertEqual(metadata.front_matter({}), "")

    def test_rendered_at_the_top(self):
        doc = decode(doc_bytes(info_record(("Title", "T")), xmp()))
        out = MarkdownRenderer(load_style_map()).render(doc)
        self.assertTrue(out.startswith('---\ntitle: "T"\ncreated: 2001-02-03T04:05:06.0Z\n'))
        self.assertTrue(out.endswith("---\n\nSome text\n"))


if __name__ == "__main__":
    unittest.main()
