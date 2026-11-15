"""Document properties (File > File Info) and dates, for YAML front matter.

Two places in a binary .fm file hold them (see FORMAT_NOTES.md, "Document
properties"):

- An XMP packet (``<?xpacket begin ... <?xpacket end ...?>``), which every
  FM 7 to 12 sample has. It always holds the creation and modification
  dates, and the Dublin Core fields once File Info is filled in.
- A key/value record near the start of the file (MIF's PDFDocInfo): a
  count, then that many length-prefixed strings, key and value in turn,
  then ``00``. It is empty when File Info is, and it is the only place
  custom fields can come from.

The record wins where both have a field.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from fm2md import fmtext

# Front-matter key for each File Info field, in output order.
FIELDS = {"Title": "title", "Author": "author", "Subject": "subject", "Keywords": "keywords", "Copyright": "copyright"}
DATES = ("created", "modified")

_PACKET_RE = re.compile(rb"<\?xpacket begin.*?<\?xpacket end[^>]*\?>", re.S)
_NS = {
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "dc": "http://purl.org/dc/elements/1.1/",
    "xmp": "http://ns.adobe.com/xap/1.0/",  # written as xap: by FM 7 to 9, xmp: by FM 10 and later
    "pdf": "http://ns.adobe.com/pdf/1.3/",
}

# The record starts with four zero bytes and the string count. In the samples
# it sits 249 to 257 bytes in; anything past RECORD_LIMIT is another structure
# (a TOC file has a run of element names in the same shape at 666).
RECORD_LIMIT = 600
_RECORD_RE = re.compile(rb"(?=\x00\x00\x00\x00[\x02-\x40])")
_KEY_RE = re.compile(rb"[A-Za-z][A-Za-z0-9 _.-]{0,62}\Z")


def document_info(data: bytes) -> dict[str, str]:
    """Front-matter fields for a binary .fm file, in output order, empty fields left out."""
    try:
        encoding = fmtext.text_encoding(fmtext.major_version(data))
    except fmtext.FormatError:
        return {}
    xmp = _from_xmp(data)
    record = info_record(data, encoding)
    out: dict[str, str] = {}
    for key, name in FIELDS.items():
        value = record.pop(key, None) or xmp.get(name)
        if value:
            out[name] = value
    for name in DATES:
        if xmp.get(name):
            out[name] = xmp[name]
    for key, value in record.items():  # custom fields, as File Info names them
        name = _custom_name(key)
        if value and name not in out:
            out[name] = value
    return out


def info_record(data: bytes, encoding: str = "utf-8") -> dict[str, str]:
    """The File Info key/value record, or {} when there is none or it is empty."""
    for m in _RECORD_RE.finditer(data, 0, RECORD_LIMIT):
        pairs = _read_record(data, m.start() + 4)
        if pairs is not None:
            return {k.decode("ascii"): v.decode(encoding, "replace").strip() for k, v in pairs}
    return {}


def _read_record(data: bytes, i: int) -> list[tuple[bytes, bytes]] | None:
    n = data[i]
    if n % 2:
        return None
    i += 1
    strings: list[bytes] = []
    for j in range(n):
        r = fmtext.read_int(data, i)
        if r is None:
            return None
        length, i = r
        s = data[i : i + length]
        if len(s) != length or (j % 2 == 0 and not _KEY_RE.match(s)) or (j % 2 == 1 and b"\x00" in s):
            return None
        strings.append(s)
        i += length
    if i >= len(data) or data[i] != 0:
        return None
    return list(zip(strings[0::2], strings[1::2]))


def _from_xmp(data: bytes) -> dict[str, str]:
    m = _PACKET_RE.search(data)
    if not m or b"<!DOCTYPE" in m.group() or b"<!ENTITY" in m.group():
        return {}
    body = re.sub(rb"<\?xpacket[^>]*\?>", b"", m.group())
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return {}
    out: dict[str, str] = {}

    def value(ns: str, local: str) -> str:
        """An attribute or element value; a list (rdf:Seq, rdf:Bag, rdf:Alt) gives its items."""
        tag = f"{{{_NS[ns]}}}{local}"
        for desc in root.iter(f"{{{_NS['rdf']}}}Description"):
            if desc.get(tag):
                return desc.get(tag).strip()
            el = desc.find(tag)
            if el is not None:
                items = [li.text.strip() for li in el.iter(f"{{{_NS['rdf']}}}li") if li.text and li.text.strip()]
                if items:
                    return "; ".join(dict.fromkeys(items)) if local != "title" else items[0]
                if el.text and el.text.strip():
                    return el.text.strip()
        return ""

    out["title"] = value("dc", "title")
    out["author"] = value("dc", "creator")
    out["subject"] = value("dc", "description")
    out["keywords"] = value("pdf", "Keywords") or value("dc", "subject").replace("; ", ", ")
    out["copyright"] = value("dc", "rights")
    out["created"] = _fix_year(value("xmp", "CreateDate"))
    out["modified"] = _fix_year(value("xmp", "ModifyDate"))
    return {k: v for k, v in out.items() if v}


def _fix_year(date: str) -> str:
    """FrameMaker 2017 (14.0) writes the year as years since 1900: 0117-03-18 is 2017-03-18."""
    m = re.match(r"(\d{4})(-.*)", date, re.S)
    if m and int(m.group(1)) < 1000:
        return f"{int(m.group(1)) + 1900:04d}{m.group(2)}"
    return date


def _custom_name(key: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", key.lower()).strip("_") or "field"


_TIMESTAMP_RE = re.compile(r"\d{4}-\d\d-\d\d(T\d\d:\d\d(:\d\d(\.\d+)?)?(Z|[+-]\d\d:\d\d)?)?\Z")


def front_matter(info: dict[str, str]) -> str:
    """YAML front matter for ``info``, or "" when it is empty.

    Strings are double-quoted (JSON escapes are valid there); dates stay
    bare so that site generators read them as timestamps.
    """
    if not info:
        return ""
    lines = ["---"]
    for name, value in info.items():
        if name in DATES and _TIMESTAMP_RE.match(value):
            lines.append(f"{name}: {value}")
        else:
            lines.append(f"{name}: {_quote(value)}")
    lines.append("---")
    return "\n".join(lines) + "\n\n"


def _quote(s: str) -> str:
    out = ['"']
    for ch in s:
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append(f"\\x{ord(ch):02x}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)
