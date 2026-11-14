"""Decode the text of a binary FrameMaker document (FM 7 to 12).

Standard library only. Everything here is learned from sample files and is
documented in FORMAT_NOTES.md; read that first. In short:

* Text is stored one laid-out line at a time (:func:`iter_lines`). A small
  delta-coded header before each line carries the paragraph ID and the font
  index at the start of the line.
* Lines are grouped in segments; the main flow's segments carry a sequence
  number that gives reading order (:func:`segments`, :func:`main_flow`).
* Inline escapes switch the font (``1b 02 70 XX 1b``) or mark anchors.
* Paragraph format records name each format and its default font
  (:func:`paragraph_formats`). How a paragraph points at its format is not
  decoded yet, so :func:`guess_tag` matches the paragraph's main font against
  the formats' fonts. That guess is provisional.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

# Line-record prefix by major version: P1, P2. P2 can also carry bit 0x10.
_PREFIX = {7: (0x00, 0x00), 8: (0x00, 0x00), 9: (0x40, 0x00), 10: (0x40, 0x01), 11: (0x40, 0x01), 12: (0x40, 0x01)}
_P2_EXTRA = 0x10
_FLAGS_HI = b"\x00\x02\x20\x22\x40\x42"

PARA_START = 0x20
PARA_END = 0x40

OBJ_BODY = 0x11  # object type before main-flow segments
OBJ_CELL = 0x12  # object type before table cells and other small flows
OBJ_TEXT7 = 0x03  # FM7: one object type before body segments and table cells alike

# Object record: 4-byte unique ID (high byte 0), a 0 byte, then the object type.
_OBJ_TYPES = rb"\x02\x06\x07\x08\x0e\x11\x12\x1b"
_OBJ_RE = re.compile(rb"\x00[\x00-\x3f](?!\x00\x00)..\x00([" + _OBJ_TYPES + rb"])", re.S)
_OBJ_RE7 = re.compile(rb"\x00[\x00-\x3f](?!\x00\x00)..\x00([\x03" + _OBJ_TYPES + rb"])", re.S)
_INT = rb"(?:[\x80-\xbf].|[\x00-\x7f])"
# Table cell segment header: 05 10|14 <table> <n> 00 [<row> <column>]
_CELL_RE = re.compile(rb"\x05[\x10\x14](" + _INT + rb")" + _INT + rb"\x00", re.S)

# Paragraph and character format records start with this block.
_FORMAT_RE = re.compile(rb"\x06[\x05\x06\x09][\x00-\x0f]\x00\x00\x00\x00[\x00\x01]\x00\x00[\x00-\x0f]\x00\x00\x00\x00", re.S)
# FM7 has one zero byte fewer at the end of the block.
_FORMAT_RE7 = re.compile(rb"\x06[\x05\x06\x09][\x00-\x0f]\x00\x00\x00\x00[\x00\x01]\x00\x00[\x00-\x0f]\x00\x00\x00", re.S)

# Names FrameMaker uses on its own reference pages and for table cells.
_REFERENCE_PREFIXES = ("Mapping Table",)
_CELL_PREFIXES = ("Cell", "Table")


class FormatError(ValueError):
    """The data is not a binary FrameMaker document this module can read."""


def major_version(data: bytes) -> int:
    m = re.match(rb"<MakerFile (\d+)", data)
    if not m:
        raise FormatError("not a binary FrameMaker document")
    return int(m.group(1))


def text_encoding(major: int) -> str:
    """UTF-8 from FM8 on (seen in 9.0 and 10.0 samples; FM8 added Unicode).

    FM7 and older are 8-bit FrameRoman, which is close to Mac Roman (hypothesis:
    the FM7 samples so far hold no non-ASCII text).
    """
    return "utf-8" if major >= 8 else "mac_roman"


def read_int(b: bytes, i: int) -> tuple[int, int] | None:
    """Compact integer: one byte below 0x80, else two bytes ((b0 & 0x3f) << 8 | b1)."""
    if i >= len(b):
        return None
    x = b[i]
    if x < 0x80:
        return x, i + 1
    if x < 0xC0 and i + 1 < len(b):
        return ((x & 0x3F) << 8) | b[i + 1], i + 2
    return None


def read_measure(b: bytes, i: int) -> int | None:
    """Skip a packed measurement; returns the index after it."""
    if i >= len(b):
        return None
    x = b[i]
    return i + (1 if x < 0x80 else 3 if x < 0xC0 else 4 if x < 0xFF else 5)


_FIELDS = ((0x01, "para"), (0x02, "font"), (0x04, None), (0x08, None), (0x10, None), (0x20, None))


def parse_line_header(h: bytes) -> dict[str, int] | None:
    """Decode a delta-coded line header, or None if ``h`` isn't exactly one.

    Mask bits: 0x01 paragraph ID, 0x02 font index (compact integers);
    0x04, 0x08, 0x10, 0x20 measurements; 0x40 a flag with no data.
    """
    if not h:
        return None
    mask, i = h[0], 1
    out: dict[str, int] = {}
    for bit, name in _FIELDS:
        if not mask & bit:
            continue
        if name:
            r = read_int(h, i)
            if r is None:
                return None
            out[name], i = r
        else:
            j = read_measure(h, i)
            if j is None:
                return None
            i = j
    return out if i == len(h) else None


def line_header_len(gap: bytes) -> int:
    """Length of the line header at the end of ``gap`` (0 if none).

    The longest reading that parses wins, unless a shorter one leaves a
    segment header right before it: the integer lists that end a segment
    header can otherwise be mistaken for header fields.
    """
    ks = [k for k in range(1, min(len(gap), 16) + 1) if parse_line_header(gap[-k:]) is not None]
    if not ks:
        return 0
    if len(gap) > 20 and len(ks) > 1:
        for k in reversed(ks):
            if segment_header(gap[: len(gap) - k]) is not None:
                return k
    return ks[-1]


def _tail_ok(pre: bytes, i: int) -> bool:
    """True if ``pre[i:]`` is a segment-header tail: one small byte, then three counted lists of integers."""
    if i >= len(pre) or pre[i] > 0x0F:
        return False
    i += 1
    for _ in range(3):
        if i >= len(pre) or pre[i] > 0x7F:
            return False
        n = pre[i]
        i += 1
        for _ in range(n):
            r = read_int(pre, i)
            if r is None:
                return False
            i = r[1]
    return i == len(pre)


def segment_header(pre: bytes) -> tuple[int, int] | None:
    """(frame, seq) from the bytes before a segment's first line, if present.

    Layout: ``00 <link1> <link2> <frame> <seq> 01 <tail>``. The tail is one
    small byte and three counted lists of integers (often all empty).
    """
    for end in range(len(pre) - 5, max(4, len(pre) - 400), -1):
        if pre[end] != 0x01 or not _tail_ok(pre, end + 1):
            continue
        for k in range(4, 9):
            st = end - k
            if st < 1:
                break
            vals, i = [], st
            for _ in range(4):
                r = read_int(pre, i)
                if r is None:
                    break
                vals.append(r[0])
                i = r[1]
            links_zero = vals[:2] == [0, 0] if len(vals) == 4 else False
            if len(vals) == 4 and i == end and (pre[st - 1] == 0 or links_zero) and vals[2] > 0 and vals[3] > 0:
                return vals[2], vals[3]
    return None


@dataclass
class Line:
    offset: int
    flags: int
    raw: bytes
    para: int | None = None  # paragraph ID, when the header sets it
    font: int | None = None  # font index at line start, when the header sets it

    @property
    def starts_paragraph(self) -> bool:
        return bool(self.flags & PARA_START)


_CELL_END_RE = re.compile(rb"\x05[\x10\x14]" + _INT + _INT + rb"\x00" + _INT + _INT + rb"$", re.S)


def _plausible_start(pre: bytes) -> bool:
    """FM7/8 check: a line follows the previous line directly, a segment header, or a cell header."""
    return not pre or segment_header(pre) is not None or _CELL_END_RE.search(pre) is not None


def iter_lines(data: bytes):
    """Yield (Line, gap before it) for each text-line record, in storage order."""
    major = major_version(data)
    p1, p2 = _PREFIX.get(major, _PREFIX[12])
    pat = re.compile(
        re.escape(bytes([p1])) + b"[" + re.escape(bytes([p2, p2 | _P2_EXTRA])) + b"]"
        b"([" + re.escape(_FLAGS_HI) + b"])(.)(.)",
        re.S,
    )
    # FM7/8 records start 00 00, which also matches runs of zero padding. There a
    # candidate only counts when a line header sits right before it, and the
    # search must not consume bytes, so a rejected zero run can't hide a real line.
    strict = p1 == 0
    if strict:
        pat = re.compile(b"(?=" + pat.pattern + b")", re.S)
    prev_end = 0
    for m in pat.finditer(data):
        if m.start() < prev_end:
            continue
        flags, n = m.group(2)[0], m.group(3)[0]
        end = m.start() + 5
        raw = data[end : end + n]
        gap = data[prev_end : m.start()]
        k = line_header_len(gap)
        if strict and (not k or not gap[-k] or flags & 0x80 or not _plausible_start(gap[: len(gap) - k])):
            continue
        hdr = parse_line_header(gap[len(gap) - k :]) if k else {}
        prev_end = end + n
        yield Line(m.start(), flags, raw, hdr.get("para"), hdr.get("font")), gap[: len(gap) - k]


@dataclass
class Segment:
    offset: int
    frame: int | None = None
    seq: int | None = None
    obj_type: int | None = None
    table: int | None = None  # table ID when this is a table cell
    lines: list[Line] = field(default_factory=list)

    @property
    def is_main_flow(self) -> bool:
        return self.seq is not None and self.table is None and (self.obj_type in (OBJ_BODY, OBJ_TEXT7) or self.seq > 1)


def segments(data: bytes) -> list[Segment]:
    """Group lines into segments in storage order."""
    obj_re = _OBJ_RE7 if major_version(data) < 9 else _OBJ_RE
    segs: list[Segment] = []
    cur: Segment | None = None
    for line, pre in iter_lines(data):
        obj = None
        if len(pre) > 20:
            for obj in obj_re.finditer(pre):
                pass
        hdr = segment_header(pre)
        if hdr or obj or cur is None or len(pre) > 96:
            cur = Segment(line.offset, obj_type=obj.group(1)[0] if obj else None)
            if hdr:
                cur.frame, cur.seq = hdr
            if obj:
                cell = None
                for cell in _CELL_RE.finditer(pre, obj.end()):
                    pass
                if cell and obj.group(1)[0] in (OBJ_CELL, OBJ_TEXT7):
                    cur.table = read_int(cell.group(1), 0)[0]
            segs.append(cur)
        cur.lines.append(line)
    return segs


SEQ_WRAP = 127  # sequence numbers run 1..127 and then start again at 1


def main_flow(segs: list[Segment]) -> list[Segment]:
    """Main-flow segments in reading order.

    Segments are numbered 1, 2, 3... along the flow, but the number wraps
    after 127, so long documents reuse numbers. The walk follows the numbers
    and uses the text frame to pick between segments with the same number:
    a frame's segments are consecutive, and a new frame starts where the
    previous one stopped. The longest chain comes first.
    """
    todo = [s for s in segs if s.is_main_flow]
    by_seq: dict[int, list[Segment]] = {}
    for s in todo:
        by_seq.setdefault(s.seq, []).append(s)
    frame_seqs: dict[int | None, set[int]] = {}
    for s in todo:
        frame_seqs.setdefault(s.frame, set()).add(s.seq)

    def prev_seq(n: int) -> int:
        return SEQ_WRAP if n == 1 else n - 1

    def starts_frame(s: Segment) -> bool:
        return prev_seq(s.seq) not in frame_seqs.get(s.frame, ())

    used: set[int] = set()

    def pick(cur: Segment) -> Segment | None:
        # Look a few numbers ahead to tolerate segments whose header wasn't
        # recognised: first within the same frame, then at the start of another.
        # Gaps can be long: a page filled by a table has a segment with no text lines.
        for same_frame in (True, False):
            n = cur.seq
            for _ in range(4 if same_frame else 30):
                n = n % SEQ_WRAP + 1
                cands = [c for c in by_seq.get(n, ()) if id(c) not in used]
                if same_frame:
                    cands = [c for c in cands if c.frame == cur.frame]
                else:
                    cands = [c for c in cands if starts_frame(c)]
                if cands:
                    later = [c for c in cands if (c.frame or 0) > (cur.frame or 0)]
                    return min(later or cands, key=lambda c: c.frame or 0)
        return None

    chains: list[list[Segment]] = []
    starts = sorted(todo, key=lambda s: (not (s.seq == 1 and starts_frame(s)), s.seq, s.offset))
    for start in starts:
        if id(start) in used:
            continue
        chain, cur = [], start
        while cur is not None:
            used.add(id(cur))
            chain.append(cur)
            cur = pick(cur)
        chains.append(chain)
    chains.sort(key=len, reverse=True)
    return [s for chain in chains for s in chain]


# ----- inline text ---------------------------------------------------------

_DROP = {0x0A, 0x0B, 0x0D}  # end of paragraph, end of cell/flow, soft line break or hyphen (hypothesis)
_MAP = {0x08: "\t", 0x09: "\t", 0x11: " "}  # tab, tab, hard space


def decode_runs(raw: bytes, font: int | None, encoding: str) -> tuple[list[tuple[str, int | None]], int | None]:
    """Split one line into (text, font) runs. Returns the runs and the font at the end of the line.

    ``1b 02 70 XX 1b`` switches to font XX. Other escapes (anchors, object
    references, ``1b 00 XX YY 1b``) are dropped for now.
    """
    runs: list[tuple[str, int | None]] = []
    buf = bytearray()

    def flush() -> None:
        if buf:
            text = buf.decode(encoding, "replace")
            if runs and runs[-1][1] == font:
                runs[-1] = (runs[-1][0] + text, font)
            else:
                runs.append((text, font))
            buf.clear()

    i = 0
    while i < len(raw):
        b = raw[i]
        if b in (0x1B, 0x1C) and i + 1 < len(raw) and raw[i + 1] <= 0x04:
            end = next((e for e in (i + 4, i + 3) if e < len(raw) and raw[e] == b), None)
            if end is not None:
                payload = raw[i + 1 : end]
                if b == 0x1B and payload[:2] == b"\x02\x70":
                    flush()
                    if len(payload) == 3:
                        font = payload[2]
                i = end + 1
                continue
        if b in _DROP:
            i += 1
            continue
        if b in _MAP:
            buf += _MAP[b].encode(encoding, "replace")
        elif b >= 0x20:
            buf.append(b)
        i += 1
    flush()
    return runs, font


@dataclass
class RawParagraph:
    para_id: int | None
    runs: list[tuple[str, int | None]] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "".join(t for t, _ in self.runs)

    def main_font(self) -> int | None:
        """The font that covers most of the text: the paragraph's own font, most likely."""
        count: Counter[int | None] = Counter()
        for t, f in self.runs:
            count[f] += len(t.strip())
        if not count:
            return None
        return count.most_common(1)[0][0]


def paragraphs(data: bytes) -> list[RawParagraph]:
    """Main-flow paragraphs in reading order, with font runs."""
    enc = text_encoding(major_version(data))
    segs = segments(data)
    # Line headers are delta-coded against the previous line's header in storage
    # order: a missing font field means "same font as the last header said",
    # regardless of font changes inside the previous line's text.
    font_at: dict[int, int | None] = {}
    font = None
    for seg in segs:
        for line in seg.lines:
            if line.font is not None:
                font = line.font
            font_at[line.offset] = font
    out: list[RawParagraph] = []
    for seg in main_flow(segs):
        for line in seg.lines:
            if line.starts_paragraph or not out:
                out.append(RawParagraph(line.para))
            runs, _ = decode_runs(line.raw, font_at[line.offset], enc)
            para = out[-1]
            for text, f in runs:
                if para.runs and para.runs[-1][1] == f:
                    para.runs[-1] = (para.runs[-1][0] + text, f)
                else:
                    para.runs.append((text, f))
    return out


def table_cell_count(data: bytes) -> int:
    """Number of table-cell segments (tables aren't converted yet)."""
    return sum(1 for s in segments(data) if s.table is not None)


# ----- formats ---------------------------------------------------------------


@dataclass
class Format:
    offset: int
    name: str
    font: int | None


def paragraph_formats(data: bytes) -> list[Format]:
    """Paragraph format records: name and default font index.

    A record starts with the block matched by ``_FORMAT_RE``, then an optional
    font index, a tab-stop count, the tab stops (measure, type, leader flag,
    leader char, length-prefixed string), and the length-prefixed name. When
    the font is absent the first byte is the tab count; both readings are
    tried and the one that ends in a printable name wins.
    """
    out: list[Format] = []
    fmt_re = _FORMAT_RE7 if major_version(data) < 8 else _FORMAT_RE
    for m in fmt_re.finditer(data):
        for has_font in (True, False):
            fmt = _parse_format(data, m.end(), has_font)
            if fmt:
                out.append(Format(m.start(), fmt[1], fmt[0]))
                break
    return out


def _parse_format(data: bytes, i: int, has_font: bool) -> tuple[int | None, str] | None:
    font = None
    if has_font:
        r = read_int(data, i)
        if r is None:
            return None
        font, i = r
    if i >= len(data):
        return None
    ntabs = data[i]
    i += 1
    if ntabs > 32:
        return None
    for _ in range(ntabs):
        j = read_measure(data, i)
        if j is None or j + 3 >= len(data):
            return None
        i = j + 3
        i += 1 + data[i]
    if i >= len(data):
        return None
    n = data[i]
    name = data[i + 1 : i + 1 + n]
    if n < 1 or len(name) < n or not all(0x20 <= c < 0x7F for c in name) or not chr(name[0]).isalnum():
        return None
    return font, name.decode("ascii")


@dataclass
class TagGuesser:
    """Guess a paragraph's tag from its main font (provisional; see module doc)."""

    by_font: dict[int, list[str]]
    weight: Counter[str]

    @classmethod
    def from_data(cls, data: bytes) -> TagGuesser:
        by_font: dict[int, list[str]] = {}
        weight: Counter[str] = Counter()
        for f in paragraph_formats(data):
            weight[f.name] += 1
            if f.font is not None and f.name not in by_font.setdefault(f.font, []):
                by_font[f.font].append(f.name)
        return cls(by_font, weight)

    def candidates(self, font: int | None) -> list[str]:
        if font is None:
            return []
        names = self.by_font.get(font, [])
        for prefixes in (_REFERENCE_PREFIXES, _CELL_PREFIXES):
            kept = [n for n in names if not n.startswith(prefixes)]
            if kept:
                names = kept
        return names

    def guess(self, font: int | None) -> str | None:
        names = self.candidates(font)
        if not names:
            return None
        return max(names, key=lambda n: (self.weight[n], -names.index(n)))
