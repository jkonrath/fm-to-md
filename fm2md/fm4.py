"""Read FrameMaker 4 (``<MakerFile 4.0K>``) documents: text only.

FM4 is a different binary family from FM 7 to 12 (see FORMAT_NOTES.md, "FM4"):
integers are fixed-width little-endian, not compact integers. Each line of
text is one record:

    <y fixed32> <ascent fixed32> <descent fixed32> <flags u16> <paragraph u16>
    <font u16> <x? u16> <length u16> <text>

Fixed-point values are 16.16, fraction first. ``flags`` uses the same bits as
later versions for the first (0x20) and last (0x40) line of a paragraph.
Lines are stored in reading order within a text flow, and mostly in reading
order overall, so the reader keeps storage order.

Paragraph tags are not decoded: the format records are found, but nothing
yet links a line to one (the u16 after the paragraph number is the line's
starting font, 0x800 plus the index that ``1b 08 XX 1b`` escapes use). Tags are guessed from text size
(see guess_tags). Inline font
changes (``1b 08 XX 1b``) become character runs named by font index.
"""

from __future__ import annotations

import re
import struct
from collections import Counter
from dataclasses import dataclass, field

_LINE_RE = re.compile(
    rb"(?=(....)(..)([\x02-\x48])\x00(..)([\x00-\x24])\x00(..)(..)(..)..(..))",
    re.S,
)
_HEADER = 22  # bytes from the y value to the text
_FLAG_BITS = 0x86E7  # flag bits seen on real lines; anything else is a false match
PARA_START = 0x20
PARA_END = 0x40
_NO_PARA = 0xFFFF
_ESCAPE_RE = re.compile(rb"\x1b([^\x1b]{1,2})\x1b")
_DROP = {0x01, 0x05, 0x06, 0x0A, 0x0B, 0x0D}  # 06: discretionary hyphen where a word breaks
_MAP = {0x08: "\t", 0x09: "\t"}
ENCODING = "mac_roman"  # FrameRoman, as in FM7
HEADING_TAGS = ("Heading1", "Heading2", "Heading3")


@dataclass
class Line:
    offset: int
    y: float
    size: int  # ascent, whole points: a stand-in for the font size
    flags: int
    para: int
    font: int
    raw: bytes


@dataclass
class Paragraph:
    para: int
    size: int
    runs: list[tuple[str, int | None]] = field(default_factory=list)
    lines: int = 0

    @property
    def text(self) -> str:
        return "".join(t for t, _ in self.runs)

    def main_font(self) -> int | None:
        """The font that covers most of the text."""
        weight: Counter[int | None] = Counter()
        for t, f in self.runs:
            weight[f] += len(t)
        return weight.most_common(1)[0][0] if weight else None


def is_fm4(data: bytes) -> bool:
    return data.startswith(b"<MakerFile 4.")


def lines(data: bytes) -> list[Line]:
    """Text-line records in storage order."""
    out: list[Line] = []
    end = 0
    for m in _LINE_RE.finditer(data):
        if m.start() < end:
            continue
        y = struct.unpack("<i", m.group(1))[0] / 65536
        asc, desc = m.group(3)[0], m.group(5)[0]
        flags, para, fmt, n = (struct.unpack("<H", m.group(k))[0] for k in (6, 7, 8, 9))
        if not 0 <= y <= 2000 or desc > asc or flags & ~_FLAG_BITS or para == _NO_PARA or not 1 <= n <= 1000:
            continue
        start = m.start() + _HEADER
        raw = data[start : start + n]
        if len(raw) < n or b"\x00" in raw:
            continue
        out.append(Line(m.start(), y, asc, flags, para, fmt & 0xFF, raw))
        end = start + n
    return out


def decode_runs(raw: bytes, font: int | None = None) -> tuple[list[tuple[str, int | None]], int | None]:
    """Text runs of one line, with the font index each is in; returns the font at the end too."""
    runs: list[tuple[str, int | None]] = []
    buf: list[str] = []

    def flush() -> None:
        if buf:
            runs.append(("".join(buf), font))
            buf.clear()

    i = 0
    while i < len(raw):
        m = _ESCAPE_RE.match(raw, i)
        if m:
            payload = m.group(1)
            if payload[0] == 0x08 and len(payload) == 2:
                flush()
                font = payload[1]
            i = m.end()
            continue
        b = raw[i]
        if b < 0x20:
            if b in _MAP:
                buf.append(_MAP[b])
            elif b not in _DROP and b != 0x1B:
                buf.append(" ")
        else:
            buf.append(bytes([b]).decode(ENCODING))
        i += 1
    flush()
    return runs, font


def paragraphs(data: bytes) -> list[Paragraph]:
    """Paragraphs in storage order: consecutive lines with the same paragraph number."""
    out: list[Paragraph] = []
    cur: Paragraph | None = None
    for line in lines(data):
        if cur is None or line.para != cur.para or line.flags & PARA_START:
            cur = Paragraph(line.para, line.size)
            out.append(cur)
        runs, _ = decode_runs(line.raw, line.font)  # each line records the font it starts in
        cur.runs.extend(runs)
        cur.lines += 1
    return [p for p in out if p.text.strip()]


HEADING_MAX = 80  # characters: a heading guess needs a short one-line paragraph


def guess_tags(paras: list[Paragraph]) -> list[str]:
    """A tag for each paragraph, from its text size.

    Short one-line paragraphs set at least half again as large as the body
    text are headings, the largest size Heading1; everything else is Body. The body size is the
    one with most text in paragraphs of more than one line.
    """
    weight: Counter[int] = Counter()
    for p in paras:
        if p.lines > 1:
            weight[p.size] += len(p.text)
    if not weight:
        return ["Body"] * len(paras)
    body = weight.most_common(1)[0][0]

    def heading(p: Paragraph) -> bool:
        text = p.text.strip()
        return p.size * 2 >= body * 3 and p.lines == 1 and len(text) <= HEADING_MAX and sum(c.isalpha() for c in text) >= 3

    rank = {s: HEADING_TAGS[min(n, len(HEADING_TAGS) - 1)]
            for n, s in enumerate(sorted({p.size for p in paras if heading(p)}, reverse=True))}
    return [rank[p.size] if heading(p) else "Body" for p in paras]
