"""Decode the text of a binary FrameMaker document (FM 7 to 12).

Standard library only. Everything here is learned from sample files and is
documented in FORMAT_NOTES.md; read that first. In short:

* Text is stored one laid-out line at a time (:func:`iter_lines`). A small
  delta-coded header before each line carries the paragraph ID and the font
  index at the start of the line.
* Lines are grouped in segments; the main flow's segments carry a sequence
  number that gives reading order (:func:`segments`, :func:`main_flow`).
* Inline escapes switch the font (``1b 02 70 XX 1b``; FM7 ``1b 00 09 XX 1b``)
  or mark anchors.
* Paragraph format records name each format and its default font
  (:func:`paragraph_formats`). fm2md.catalog links each paragraph to its
  exact format (FM 7, 9 to 12). Where that link is missing (FM 8, and a
  few paragraphs elsewhere), :class:`TagGuesser` matches the paragraph's
  main font against the formats' fonts. That guess is provisional.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

# Line-record prefix by major version: P1, P2. P2 can also carry bit 0x10.
_PREFIX = {7: (0x00, 0x00), 8: (0x40, 0x00), 9: (0x40, 0x00), 10: (0x40, 0x01), 11: (0x40, 0x01), 12: (0x40, 0x01)}
_P2_EXTRA = 0x10
_P2_EXTRA8 = 0x80  # seen in FM8 files (structured ones most), mostly on lines over 127 bytes
_ALT_CONTROL_RE = re.compile(rb"[\x00-\x03\x05\x07]")  # text bytes no real line holds (04 and 06 are hyphens)
_FLAGS_HI = b"\x00\x02\x10\x12\x20\x22\x40\x42"
_FLAGS_HI7 = bytes(sorted({b | x for b in _FLAGS_HI for x in (0, 0x04)}))  # FM7 also sets bit 0x04

PARA_START = 0x20
PARA_END = 0x40
RUN_IN = 0x80  # a paragraph's first line has this flag when it follows a run-in head (set L k08)

OBJ_BODY = 0x11  # object type before main-flow segments
OBJ_CELL = 0x12  # object type before table cells and other small flows
OBJ_TEXT7 = 0x03  # FM7: one object type before body segments and table cells alike
OBJ_TEXT7_FIRST = 0x01  # FM7: a chapter's first text frame (seen with conditional text)
OBJ_FIRST = 0x02  # FM9: a chapter's first text frame, in some files

# Object record: 4-byte unique ID (high byte 0), a 0 byte, then the object type.
_OBJ_TYPES = rb"\x02\x06\x07\x08\x0e\x11\x12\x1b"
_OBJ_RE = re.compile(rb"\x00[\x00-\x3f](?!\x00\x00)..\x00([" + _OBJ_TYPES + rb"])", re.S)
_OBJ_RE7 = re.compile(rb"\x00[\x00-\x3f](?!\x00\x00)..\x00([\x01\x03" + _OBJ_TYPES + rb"])", re.S)
_INT = rb"(?:[\x80-\xbf].|[\x00-\x7f])"
# FM9+ text frame record, ending right before its segment header: <ID> 00 <class> <int> 00 00 00 00 00.
# The class number is the file's own (02 in most small FM10 files, 03 in one, 0x11 in others).
_FRAME_RE9 = re.compile(rb"\x00[\x00-\x3f](?!\x00\x00)..\x00([\x01-\x3f])" + _INT + rb"\x00\x00\x00\x00\x00", re.S)
# Table cell segment header: 05 10|14 <table> <n> 00 [<row> <column>]
_CELL_END_RE = re.compile(rb"\x05[\x10\x14](" + _INT + rb")" + _INT + rb"\x00(" + _INT + rb")(.)$", re.S)
# Footnote text segment header: 01 10 <footnote frame> <anchor ID> 00 <number from 0> 00
# (FM 7.2 and FM 10, set L and the FM10 k04).
_FOOTNOTE_END_RE = re.compile(rb"\x01[\x10\x14](?:" + _INT + rb")(" + _INT + rb")\x00([\x00-\x7f])\x00$", re.S)

# Paragraph and character format records start with this block.
_FORMAT_RE = re.compile(rb"\x06[\x01-\x0f][\x00-\x0f]\x00[\x00-\x0f]{2}\x00[\x00\x01]\x00\x00.\x00\x00\x00\x00", re.S)
# FM7 has one zero byte fewer at the end of the block.
_FORMAT_RE7 = re.compile(rb"\x06[\x01-\x0f][\x00-\x0f]\x00[\x00-\x0f]{2}\x00[\x00\x01]\x00\x00.\x00\x00\x00", re.S)

# Names FrameMaker uses on its own reference pages and for table cells.
REFERENCE_PREFIXES = ("Mapping Table",)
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
    """Compact integer (object IDs, links, sequence numbers): one byte below
    0x80, else two bytes ((b0 & 0x3f) << 8 | b1)."""
    if i >= len(b):
        return None
    x = b[i]
    if x < 0x80:
        return x, i + 1
    if x < 0xC0 and i + 1 < len(b):
        return ((x & 0x3F) << 8) | b[i + 1], i + 2
    return None


def read_index(b: bytes, i: int) -> tuple[int, int] | None:
    """Compact index (paragraph IDs, format slots): one byte below 0x80, else
    two bytes ``10xxxxxx 0yyyyyyy`` for 0x80 + (x << 7 | y)."""
    if i >= len(b):
        return None
    x = b[i]
    if x < 0x80:
        return x, i + 1
    if x < 0xC0 and i + 1 < len(b) and b[i + 1] < 0x80:
        return 0x80 + (((x & 0x3F) << 7) | b[i + 1]), i + 2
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
            r = read_index(h, i)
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
    segment or table-cell header right before it: the last bytes of those
    headers can otherwise be mistaken for header fields.
    """
    ks = [k for k in range(1, min(len(gap), 16) + 1) if parse_line_header(gap[-k:]) is not None]
    if not ks:
        return 0
    if len(gap) > 20 and len(ks) > 1:
        for k in reversed(ks):
            rest = gap[: len(gap) - k]
            if _CELL_END_RE.search(rest) is not None or _FOOTNOTE_END_RE.search(rest) is not None or parse_segment_header(rest) is not None:
                return k
    return ks[-1]


@dataclass
class SegHeader:
    """A segment header: ``00 <link1> <link2> <frame> <seq> 01 <kind> <list> <list> <list>``."""

    links: tuple[int, int]
    frame: int
    seq: int
    kind: int
    lists: list[list[int]]


def _tail(pre: bytes, i: int) -> tuple[int, list[list[int]]] | None:
    """Parse a segment-header tail at ``pre[i:]``: one small byte, then three counted lists of integers."""
    if i >= len(pre) or pre[i] > 0x0F:
        return None
    kind = pre[i]
    i += 1
    lists: list[list[int]] = []
    for _ in range(3):
        if i >= len(pre) or pre[i] > 0x7F:
            return None
        n = pre[i]
        i += 1
        items = []
        for _ in range(n):
            r = read_int(pre, i)
            if r is None:
                return None
            items.append(r[0])
            i = r[1]
        lists.append(items)
    return (kind, lists) if i == len(pre) else None


def parse_segment_header(pre: bytes) -> SegHeader | None:
    """The segment header at the end of ``pre`` (the bytes before a segment's first line), if present.

    The three lists are often empty. In a body segment the second and third
    hold the first-cell IDs of the table rows anchored in the segment.
    """
    for end in range(len(pre) - 5, max(4, len(pre) - 400), -1):
        if pre[end] != 0x01:
            continue
        tail = _tail(pre, end + 1)
        if tail is None:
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
            # Two equal integers come before the links (usually 00 00).
            pair = pre[st - 1] == 0 or (st >= 4 and pre[st - 4] >= 0x80 and pre[st - 4 : st - 2] == pre[st - 2 : st])
            pair = pair or (st >= 2 and pre[st - 2] == pre[st - 1] < 0x80)
            if len(vals) == 4 and i == end and (pair or links_zero) and vals[2] > 0 and vals[3] > 0:
                return SegHeader((vals[0], vals[1]), vals[2], vals[3], tail[0], tail[1])
    return None


def segment_header(pre: bytes) -> tuple[int, int] | None:
    """(frame, seq) from the bytes before a segment's first line, if present."""
    h = parse_segment_header(pre)
    return (h.frame, h.seq) if h else None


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




# Inline escapes (font changes, anchors), and the NUL byte that text never holds
# outside them: used to reject FM7/8 candidates that are really format data.
_ESCAPE_RE = re.compile(rb"([\x1b\x1c])[\x00-\x04].{1,2}\1", re.S)
_CONTROL_RE = re.compile(rb"\x00")


def _plausible_start(pre: bytes) -> bool:
    """FM7/8 check: a line follows the previous line directly, a segment header, or a cell header."""
    return (
        not pre
        or parse_segment_header(pre) is not None
        or _CELL_END_RE.search(pre) is not None
        or _FOOTNOTE_END_RE.search(pre) is not None
    )


def line_prefix(data: bytes) -> tuple[int, int]:
    """The two bytes that start this file's line records.

    They follow the version, but not strictly: some files whose signature
    says 10.0 use the 9.0 prefix. For FM9+ the more common of the two wins.
    """
    major = major_version(data)
    default = _PREFIX.get(major, _PREFIX[12])
    if default[0] == 0:
        return default
    counts = {
        p: len(re.findall(re.escape(bytes(p)) + b"[" + re.escape(_FLAGS_HI) + b"][\x20-\x6f]", data))
        for p in {default, _PREFIX[9], _PREFIX[12]}
    }
    best = max(counts, key=lambda p: counts[p])
    return best if counts[best] > 2 * counts[default] else default


def iter_lines(data: bytes):
    """Yield (Line, gap before it) for each text-line record, in storage order."""
    p1, p2 = line_prefix(data)
    p2s = [p2, p2 | _P2_EXTRA, p2 | _P2_EXTRA8, p2 | _P2_EXTRA | _P2_EXTRA8]
    if p2 & 0x01:  # FM 14 (and maybe 13) mixes in some 9.0-style lines (40 00 ...)
        p2s += [x & ~0x01 for x in p2s]
    pat = re.compile(
        re.escape(bytes([p1])) + b"[" + re.escape(bytes(p2s)) + b"]"
        b"([" + re.escape(_FLAGS_HI7 if p1 == 0 else _FLAGS_HI) + b"])(.)(.)",
        re.S,
    )
    # FM7/8 records start 00 00, which also matches runs of zero padding. There a
    # candidate only counts when a line header sits right before it, and the
    # search must not consume bytes, so a rejected zero run can't hide a real line.
    strict = p1 == 0
    if strict or p2 & 0x01:
        pat = re.compile(b"(?=" + pat.pattern + b")", re.S)
    prev_end = 0
    prev_open = False  # the last line yielded continues its paragraph
    for m in pat.finditer(data):
        if m.start() < prev_end:
            continue
        flags, n = m.group(2)[0], m.group(3)[0]
        end = m.start() + 5
        if n >= 0x80:  # a line over 127 bytes: the length is a two-byte compact index
            r = read_index(data, m.start() + 4)
            if r is None:
                continue
            n, end = r
        raw = data[end : end + n]
        gap = data[prev_end : m.start()]
        k = line_header_len(gap)
        # An FM7/8 line that continues a paragraph can have an empty header:
        # nothing changes from the line before, so it follows that line directly.
        continuation = not gap and prev_open and not flags & 0x20
        # The other-prefix lines of FM 14 are checked as strictly as FM7/8 ones:
        # on their own, 40 00 also matches inside FM 10 binary data.
        alt = (data[m.start() + 1] ^ p2) & 0x01
        if (strict or alt) and (
            (not continuation and (not k or not gap[-k]))
            or (_ALT_CONTROL_RE if alt else _CONTROL_RE).search(_ESCAPE_RE.sub(b"", raw))
            or not _plausible_start(gap[: len(gap) - k])
        ):
            continue
        if not strict and _CONTROL_RE.search(_ESCAPE_RE.sub(b"", raw)):
            continue  # text never holds a NUL byte: binary data that looks like a line record
        hdr = parse_line_header(gap[len(gap) - k :]) if k else {}
        prev_end = end + n
        prev_open = not flags & 0x40
        yield Line(m.start(), flags, raw, hdr.get("para"), hdr.get("font")), gap[: len(gap) - k]


@dataclass
class Segment:
    offset: int
    frame: int | None = None
    seq: int | None = None
    obj_type: int | None = None
    table: int | None = None  # table (page chunk) ID when this is a table cell
    row: int | None = None  # row ID, for a table cell
    col: int | None = None  # column index, for a table cell
    listed: list[int] = field(default_factory=list)  # IDs from the header's first link and lists (anchored table rows)
    lines: list[Line] = field(default_factory=list)
    hidden: bool = False  # in the HIDDEN flow: conditional text that is hidden
    flow_start: bool = False  # first frame of a flow whose last frame is main flow (any object type)
    footnote: int | None = None  # anchor ID of the footnote this segment holds the text of

    @property
    def is_main_flow(self) -> bool:
        return self.seq is not None and self.table is None and self.footnote is None and not self.hidden and (
            self.obj_type in (OBJ_BODY, OBJ_TEXT7, OBJ_TEXT7_FIRST, OBJ_FIRST) or self.seq > 1 or self.flow_start
        )


def segments(data: bytes) -> list[Segment]:
    """Group lines into segments in storage order."""
    major = major_version(data)
    obj_re = _OBJ_RE7 if major < 8 else _OBJ_RE
    segs: list[Segment] = []
    fm7_typed: list[Segment] = []  # FM8 segments that have FM7's body object type
    frame_class: dict[int, int] = {}  # FM9+: id(segment) -> class from its text-frame record
    cur: Segment | None = None
    for line, pre in iter_lines(data):
        obj = None
        if len(pre) > 20:
            for obj in obj_re.finditer(pre):
                pass
        hdr = parse_segment_header(pre)
        alt = None
        if major == 8 and hdr and not obj:
            # Structured FM8 files use FM7's object type 0x03 for body text. Looked for
            # only before a segment header: elsewhere the pattern also matches inside text.
            for alt in _OBJ_RE7.finditer(pre):
                pass
        note = _FOOTNOTE_END_RE.search(pre)
        if hdr or obj or cur is None or len(pre) > 96 or _CELL_END_RE.search(pre) or note:
            cur = Segment(line.offset, obj_type=obj.group(1)[0] if obj else None)
            if alt and alt.group(1)[0] == OBJ_TEXT7:
                fm7_typed.append(cur)
            if hdr:
                cur.frame, cur.seq = hdr.frame, hdr.seq
                if major >= 9 and cur.obj_type is None:
                    k = None
                    for k in _FRAME_RE9.finditer(pre):
                        pass
                    if k:
                        frame_class[id(cur)] = k.group(1)[0]
                first = [hdr.links[0]] if hdr.links[0] else []
                cur.listed = list(dict.fromkeys(first + hdr.lists[0] + hdr.lists[1] + hdr.lists[2]))
            if note and not hdr:
                cur.footnote = read_int(note.group(1), 0)[0]
            cell = _CELL_END_RE.search(pre)
            if cell:  # the object type before a cell varies, so the cell header decides
                cur.table = read_int(cell.group(1), 0)[0]
                cur.row, cur.col = read_int(cell.group(2), 0)[0], cell.group(3)[0]
            segs.append(cur)
        cur.lines.append(line)
    # Only where 0x03 is the main body type: in unstructured FM8 files a few other
    # flows have it too, and taking them puts reference-page lists in the text.
    if len(fm7_typed) > sum(s.obj_type == OBJ_BODY for s in segs):
        for s in fm7_typed:
            s.obj_type = OBJ_TEXT7
    # FM9+ object class numbers are the file's own. The class most text frames have
    # (master-page frames included) is the text-frame class: its segments are treated
    # like 0x02 ones, so a one-frame body flow (k03 in FM 10) is found.
    if frame_class:
        top, n = Counter(frame_class.values()).most_common(1)[0]
        if n >= 2 and top not in (OBJ_CELL,):
            for s in segs:
                if frame_class.get(id(s)) == top and s.table is None:
                    s.obj_type = OBJ_FIRST
    flows = text_flows(data)
    hidden = {f for fl in flows if fl.tag == HIDDEN_FLOW for f in (fl.first, fl.last)}
    for s in segs:
        s.hidden = s.frame in hidden
    # A flow's first frame can have an object type of its own (0x1b in one FM8 file);
    # the flow list says which frame starts the flow that the main-flow segments end.
    main_frames = {s.frame for s in segs if s.is_main_flow}
    starts = {fl.first for fl in flows if fl.tag != HIDDEN_FLOW and fl.last in main_frames and fl.first != fl.last}
    for s in segs:
        if s.frame in starts and s.seq == 1 and s.table is None and not s.hidden:
            s.flow_start = True
    return segs


# A conditional-text marker (MIF type 10): <ID> 0b 00 <length> <+|-|=><number> 00.
# FrameMaker leaves +N where hidden text was taken out, and -N and =N at the
# start and end of that text in the HIDDEN flow.
_COND_MARKER_RE = re.compile(rb"\x0b\x00([\x02-\x10])([+\-=]\d+)\x00")


def conditional_markers(data: bytes) -> dict[int, str]:
    """Marker ID to the text of each conditional-text marker (``+N``, ``-N``, ``=N``)."""
    out: dict[int, str] = {}
    for m in _COND_MARKER_RE.finditer(data):
        if m.group(1)[0] != len(m.group(2)):
            continue
        i = m.start()
        if i >= 2 and data[i - 2] == 0:
            mid = data[i - 1]
        elif i >= 3 and data[i - 3] == 0 and 0x80 <= data[i - 2] < 0xC0:
            mid = (data[i - 2] & 0x3F) << 8 | data[i - 1]
        else:
            continue
        out[mid] = m.group(2).decode("ascii")
    return out


# ----- anchors and cross-references -------------------------------------------
#
# Near the start of the file, after the string ``3.0a``, is the anchor table:
# a header ``00 <3 bytes> <count> 00`` and then one entry per anchor,
# ``00 <3 bytes> <type> <n>`` (type and n compact integers). An anchor
# ``1c <k> <b1> <b2> 1c`` in the text is entry number (b1 & 0x0f) << 8 | b2,
# counting the header as 0. Types: 02 marker, 03 start and 04 end of a
# cross-reference, 06 footnote, 08 variable (and table, FM 7 and 8), 01 frame.
# For a cross-reference, n is its number in the cross-reference list.

ANCHOR_MARKER, ANCHOR_XREF_START, ANCHOR_XREF_END = 0x02, 0x03, 0x04


def anchor_table(data: bytes) -> list[tuple[int, int]]:
    """Anchor ID to (type, n); index 0 is the header. Empty when the table isn't found."""
    i = data.find(b"3.0a", 0, 0x4000)
    if i < 0:
        return []
    k = i + 6
    r = read_int(data, k + 4) if k < len(data) and data[k] == 0 else None
    if r is None or r[1] >= len(data) or data[r[1]] != 0:
        return []
    count, k = r[0], r[1] + 1
    out: list[tuple[int, int]] = [(0, 0)]
    while len(out) <= count and k + 6 <= len(data):
        if data[k] != 0:
            k += 2  # some entries (variables, frames) carry two more bytes
        if k + 6 > len(data) or data[k] != 0:
            break
        t = read_int(data, k + 4)
        v = read_int(data, t[1]) if t else None
        if v is None:
            break
        out.append((t[0], v[0]))
        k = v[1]
    return out


# A cross-reference: <n> <format> 00 00 02 00 <length> <source text> 00, where the
# source text is the target marker's ``<id>: <tag>: <text>``. Cross-references
# whose source isn't stored (some FM 7 files: <n> <format> 00 01 00) have no record here.
_XREF_RE = re.compile(rb"(?<=[\x00-\xff]{8})(" + _INT + rb")(?:" + _INT + rb")\x00\x00\x02\x00(" + _INT + rb")(\d+: )", re.S)
# A cross-reference target marker (MIF type 9): <anchor ID> 0a 00 <length> <id>: <tag>: <text> 00.
_XREF_MARKER_RE = re.compile(rb"\x0a\x00(" + _INT + rb")(\d+: )", re.S)


def _counted_string(data: bytes, len_at: int, enc: str) -> tuple[str, int] | None:
    r = read_int(data, len_at)
    if r is None:
        return None
    n, j = r
    raw = data[j : j + n]
    if len(raw) != n or b"\x00" in raw or j + n >= len(data) or data[j + n] != 0:
        return None
    return raw.decode(enc, "replace").replace("\x11", " "), j + n


def xref_sources(data: bytes) -> dict[int, str]:
    """Cross-reference number (n in the anchor table) to its source text ``<id>: <tag>: <text>``."""
    enc = text_encoding(major_version(data))
    out: dict[int, str] = {}
    for m in _XREF_RE.finditer(data):
        n = read_int(data, m.start(1))
        s = _counted_string(data, m.start(2), enc)
        if n and s:
            out.setdefault(n[0], s[0])
    return out


def xref_markers(data: bytes) -> dict[int, str]:
    """Anchor ID of each cross-reference target marker to its text ``<id>: <tag>: <text>``."""
    enc = text_encoding(major_version(data))
    out: dict[int, str] = {}
    for m in _XREF_MARKER_RE.finditer(data):
        i = m.start()
        if i >= 2 and data[i - 2] == 0:
            mid = data[i - 1]
        elif i >= 3 and data[i - 3] == 0 and 0x80 <= data[i - 2] < 0xC0:
            mid = (data[i - 2] & 0x3F) << 8 | data[i - 1]
        else:
            continue
        s = _counted_string(data, m.start(1), enc)
        if s:
            out.setdefault(mid, s[0])
    return out


# A text inset (a file imported by reference): 00 01 <x> 04 02 <length> <source path> 00,
# the path in FrameMaker's <c>/<u> form (set D 13-inset, FM 7; the same records in
# set B's FM 10 title pages). In the text, the inset's stored copy runs from an
# anchor of type 03 to one of type 04 with the same n, in a later paragraph.
_INSET_RE = re.compile(rb"\x00\x01[\x00-\x7f]\x04\x02([\x01-\x7f])((?:<[cuvr]>[^\x00<]*)+)\x00", re.S)


def text_insets(data: bytes) -> list[str]:
    """Source paths of the document's text insets (``<u><c>common<c>a.fm`` form), in record order."""
    enc = text_encoding(major_version(data))
    return [m.group(2).decode(enc, "replace") for m in _INSET_RE.finditer(data) if m.group(1)[0] == len(m.group(2))]


def _place_hidden(
    data: bytes, segs: list[Segment], font_at: dict[int, int | None], enc: str, out: list
) -> None:
    """Put the HIDDEN flow's paragraphs back where FrameMaker took them out.

    Each piece of hidden text starts with a ``-N`` marker; the main text has a
    ``+N`` marker where it was. A piece whose place is at the start of a
    paragraph goes in as paragraphs before it; one in the middle goes into
    that paragraph. Pieces whose place isn't found go at the end. Marker IDs
    are read this way only from FM 8 on; in FM 7 the anchors are numbered
    differently, so FM 7's hidden text all goes at the end.
    """
    hidden: list[RawParagraph] = []
    last: RawParagraph | None = None
    for seg in segs:
        if not seg.hidden:
            continue
        for line in seg.lines:
            paras = [last] if last is not None else []
            para = _add_line(paras, line, font_at[line.offset], enc)
            if para is not last:
                para.hidden = True
                hidden.append(para)
                last = para
    hidden = [p for p in hidden if p.text.strip()]
    if not hidden:
        return
    markers = conditional_markers(data) if major_version(data) >= 8 else {}
    # Split into pieces, one per -N marker.
    pieces: list[tuple[str | None, list[RawParagraph]]] = []
    for p in hidden:
        start = next((markers[i][1:] for _, i in p.refs if markers.get(i, "").startswith("-")), None)
        if start is not None or not pieces:
            pieces.append((start, [p]))
        else:
            pieces[-1][1].append(p)
    where: dict[str, tuple[RawParagraph, int]] = {}
    for item in out:
        if isinstance(item, RawParagraph):
            for pos, i in item.refs:
                t = markers.get(i, "")
                if t.startswith("+"):
                    where.setdefault(t[1:], (item, pos))
    for number, paras in pieces:
        host = where.get(number) if number is not None else None
        if host is None:
            out.extend(paras)
            continue
        para, pos = host
        if para.text[:pos].strip():
            para.inserts.append((pos, paras))
        else:
            at = next(k for k, item in enumerate(out) if item is para)
            out[at:at] = paras


HIDDEN_FLOW = "HIDDEN"  # FrameMaker keeps hidden conditional text in a flow with this tag


@dataclass
class TextFlow:
    first: int  # first and last text frame
    last: int
    flags: int
    tag: str


# A text-flow list entry: 02 06 <first frame> <last frame> 00 <flags> 00 <tag length> <tag>.
_FLOW_RE = re.compile(rb"\x02\x06([\x00-\x7f]|[\x80-\xbf].)([\x00-\x7f]|[\x80-\xbf].)\x00(.)\x00([\x00-\x3f])", re.S)


def text_flows(data: bytes) -> list[TextFlow]:
    """Entries of the text-flow list. The HIDDEN entry (flags 0x40 or 0x50) is always
    found; other entries are taken only next to it, since the pattern is short."""
    m = re.search(rb"\x02\x06([\x00-\x7f]|[\x80-\xbf].)([\x00-\x7f]|[\x80-\xbf].)\x00.\x00\x06HIDDEN", data, re.S)
    if m is None:
        return []
    lo, hi = max(0, m.start() - 600), m.end() + 64
    out: list[TextFlow] = []
    for f in _FLOW_RE.finditer(data, lo, hi):
        n = f.group(4)[0]
        tag = data[f.end() : f.end() + n]
        if len(tag) < n or not all(0x20 <= c < 0x7F for c in tag):
            continue
        out.append(TextFlow(read_int(f.group(1), 0)[0], read_int(f.group(2), 0)[0], f.group(3)[0], tag.decode("ascii")))
    return out


def hidden_frames(data: bytes) -> set[int]:
    """Text frames of the HIDDEN flow, which holds conditional text whose condition is hidden."""
    return {f for fl in text_flows(data) if fl.tag == HIDDEN_FLOW for f in (fl.first, fl.last)}


SEQ_WRAP = 127  # sequence numbers run 1..127 and then start again at 1


def main_flow(segs: list[Segment]) -> list[Segment]:
    """Main-flow segments in reading order (all chains, the main one first)."""
    return [s for chain in flow_chains(segs) for s in chain]


def flow_chains(segs: list[Segment]) -> list[list[Segment]]:
    """Chains of main-flow segments, each in reading order; the one with most text first.

    Segments are numbered 1, 2, 3... along the flow, but the number wraps
    after 127, so long documents reuse numbers. The walk follows the numbers
    and uses the text frame to pick between segments with the same number:
    a frame's segments are consecutive, and a new frame starts where the
    previous one stopped. Other chains are other flows (reference pages) or
    pieces the walk could not join.
    """
    todo = [s for s in segs if s.is_main_flow]
    if not todo:  # e.g. a one-page file whose only text frame has another object type
        todo = [s for s in segs if s.seq is not None and s.table is None]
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

    def ends_flow(s: Segment) -> bool:
        # A flow's last line ends in 0b: nothing follows it (headers, footers, one-page flows).
        return bool(s.lines) and _ESCAPE_RE.sub(b"", s.lines[-1].raw).endswith(b"\x0b")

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
            cur = None if ends_flow(cur) else pick(cur)
        chains.append(chain)
    def rank(chain: list[Segment]) -> tuple[bool, int]:
        # A one-segment flow of building blocks (<$pagenum>...) is a reference page
        # (TOC or index specification), whatever its size.
        size = sum(len(line.raw) for s in chain for line in s.lines)
        return len(chain) == 1 and any(b"<$" in line.raw for line in chain[0].lines), -size

    chains.sort(key=rank)
    # Object type 0x02 also holds master- and reference-page text frames, each a
    # one-segment flow numbered 1: keep those only when they are the main flow.
    return chains[:1] + [c for c in chains[1:] if not all(s.obj_type == OBJ_FIRST and s.seq == 1 for s in c)]


# ----- inline text ---------------------------------------------------------

FM7_FONT_ESCAPE = 0xC4  # FM7 font escape 1b 00 09 XX 1b: font index is XX - 0xc4
_DROP = {0x0A, 0x0B, 0x0D}  # end of paragraph, end of cell/flow, soft line break or hyphen (hypothesis)
_MAP = {0x08: "\t", 0x09: "\n", 0x11: " "}  # tab, forced line break (MIF HardReturn), hard space
SOFT_HYPHEN = 0x06  # a word broken at a line end (dropped), or a soft hyphen in mid-line (U+00AD)


def decode_runs(
    raw: bytes,
    font: int | None,
    encoding: str,
    marks: list[tuple[int, int]] | None = None,
    refs: list[tuple[int, int]] | None = None,
    anchors: list[tuple[int, int]] | None = None,
) -> tuple[list[tuple[str, int | None]], int | None]:
    """Split one line into (text, font) runs. Returns the runs and the font at the end of the line.

    ``1b 02 70 XX 1b`` switches to font XX; in FM7, ``1b 00 09 XX 1b`` switches
    to font XX - 0xc4. Other escapes (anchors, object references) are dropped; when ``marks`` is given, each
    anchor ``1c <k> c0 XX 1c`` is recorded there as (position in the line's text, XX).
    When ``refs`` is given, other three-byte anchors ``1c <k> <b1> <b2> 1c`` are
    recorded there as (position, (b1 & 0x0f) << 8 | b2): in FM 8 and later that
    number is a marker's ID (see conditional_markers).
    When ``anchors`` is given, every anchor ``1c <k> <b1> <b2> 1c`` (k 1 to 4) is
    recorded there as (position, (b1 & 0x0f) << 8 | b2), its index in the anchor
    table (see anchor_table).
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
                if b == 0x1C and anchors is not None and len(payload) == 3 and 1 <= payload[0] <= 4:
                    flush()
                    anchors.append((sum(len(t) for t, _ in runs), (payload[1] & 0x0F) << 8 | payload[2]))
                if b == 0x1B and len(payload) == 3 and 1 <= payload[0] <= 4 and payload[1] & 0x0F <= 3:
                    # 1b <code> XX 1b: font XX. The two code bytes differ from file to
                    # file (02 70 in most FM 10 files, 03 e0, 01 90, 04 80...), but a
                    # file uses only one. The second byte's low bits carry the font's
                    # high bits: 04 f1 01 is font 257 (set Q, c12).
                    flush()
                    font = (payload[1] & 0x0F) << 8 | payload[2]
                elif b == 0x1B and payload[:2] in (b"\x02\x70", b"\x03\xe0"):
                    flush()  # a two-byte form: no font given
                elif b == 0x1B and len(payload) == 3 and payload[:2] == b"\x00\x09" and payload[2] >= FM7_FONT_ESCAPE:
                    flush()
                    font = payload[2] - FM7_FONT_ESCAPE
                elif b == 0x1C and marks is not None and len(payload) == 3 and payload[1] == 0xC0:
                    flush()
                    marks.append((sum(len(t) for t, _ in runs), payload[2]))
                elif b == 0x1C and refs is not None and len(payload) == 3:
                    flush()
                    refs.append((sum(len(t) for t, _ in runs), (payload[1] & 0x0F) << 8 | payload[2]))
                i = end + 1
                continue
        if b in _DROP:
            i += 1
            continue
        if b == SOFT_HYPHEN and any(c >= 0x20 for c in raw[i + 1 :]):
            flush()  # U+00AD has no FrameRoman code, so it goes in as text
            if runs and runs[-1][1] == font:
                runs[-1] = (runs[-1][0] + "\u00ad", font)
            else:
                runs.append(("\u00ad", font))
        elif b in _MAP:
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
    marks: list[tuple[int, int]] = field(default_factory=list)  # (position in text, anchor number)
    refs: list[tuple[int, int]] = field(default_factory=list)  # (position in text, marker ID), other anchors
    anchors: list[tuple[int, int]] = field(default_factory=list)  # (position in text, anchor ID), every anchor
    hidden: bool = False  # hidden conditional text (from the HIDDEN flow)
    run_in: bool = False  # starts on the line of the paragraph before it, a run-in head (line flag 0x80)
    # Hidden conditional text that belongs inside this paragraph: (position in text, paragraphs).
    inserts: list[tuple[int, list["RawParagraph"]]] = field(default_factory=list)
    # Footnotes referenced in this paragraph: (position in text, the footnote's paragraphs).
    footnotes: list[tuple[int, list["RawParagraph"]]] = field(default_factory=list)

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


def _font_at(segs: list[Segment]) -> dict[int, int | None]:
    """Font at the start of each line (keyed by line offset).

    Line headers are delta-coded against the previous line's header in storage
    order: a missing font field means "same font as the last header said",
    regardless of font changes inside the previous line's text.
    """
    font_at: dict[int, int | None] = {}
    font = None
    for seg in segs:
        for line in seg.lines:
            if line.font is not None:
                font = line.font
            font_at[line.offset] = font
    return font_at


def _add_line(out: list[RawParagraph], line: Line, font: int | None, enc: str) -> RawParagraph:
    if line.starts_paragraph or not out:
        out.append(RawParagraph(line.para, run_in=bool(line.starts_paragraph and line.flags & RUN_IN)))
    marks: list[tuple[int, int]] = []
    refs: list[tuple[int, int]] = []
    anchors: list[tuple[int, int]] = []
    runs, _ = decode_runs(line.raw, font, enc, marks, refs, anchors)
    para = out[-1]
    base = len(para.text)
    para.marks += [(base + pos, n) for pos, n in marks]
    para.refs += [(base + pos, n) for pos, n in refs]
    para.anchors += [(base + pos, n) for pos, n in anchors]
    for text, f in runs:
        if para.runs and para.runs[-1][1] == f:
            para.runs[-1] = (para.runs[-1][0] + text, f)
        else:
            para.runs.append((text, f))
    return para


def paragraphs(data: bytes) -> list[RawParagraph]:
    """Main-flow paragraphs in reading order, with font runs (tables and hidden text left out)."""
    return [item for item in flow_items(data) if isinstance(item, RawParagraph) and not item.hidden]


def table_cell_count(data: bytes) -> int:
    """Number of table-cell segments."""
    return sum(1 for s in segments(data) if s.table is not None)


# ----- variables ---------------------------------------------------------------
#
# A variable's text is stored in the line, already resolved, between two
# anchors. User variable definitions are records ``00 01 00 <name> <definition>``
# (both length-prefixed) in the string tables near the start of the file.

_VARIABLE_TABLE_END = 0x4000
_FORMAT_BLOCK_RE = re.compile(r"<(?!\$)[^<>]*>")  # <Emphasis>, <Default ¶ Font>: character formats


def user_variables(data: bytes) -> dict[str, str]:
    """User variable names and their text (character-format building blocks removed).

    Variables built from system building blocks (``<$...>``) are left out:
    their text depends on where they are used.
    """
    enc = text_encoding(major_version(data))
    out: dict[str, str] = {}
    for m in re.finditer(rb"\x00\x01\x00", data[:_VARIABLE_TABLE_END]):
        i = m.end()
        n = data[i]
        name = data[i + 1 : i + 1 + n]
        j = i + 1 + n
        if not 1 <= n <= 64 or len(name) != n or not all(0x20 <= c < 0x7F for c in name) or j >= len(data):
            continue
        value = data[j + 1 : j + 1 + data[j]]
        if not value or any(c < 0x09 for c in value):
            continue
        text = _FORMAT_BLOCK_RE.sub("", value.decode(enc, "replace").replace("\x11", " "))
        if text and "<$" not in text:
            out[name.decode("ascii")] = text
    return out


def substitute_variables(para: RawParagraph, own: dict[str, str], new: dict[str, str]) -> int:
    """Replace stale variable text in ``para``; returns how many were replaced.

    A span between two neighbouring anchors is a variable when its text equals
    this document's definition of exactly one variable. It is replaced when
    ``new`` (definitions from a shared variable file) says something else.
    """
    by_text: dict[str, list[str]] = {}
    for name, text in own.items():
        by_text.setdefault(text, []).append(name)
    count = 0
    marks = sorted(para.marks)
    for (a, _), (b, _) in reversed(list(zip(marks, marks[1:]))):
        names = by_text.get(para.text[a:b], [])
        if len(names) != 1 or new.get(names[0], para.text[a:b]) == para.text[a:b]:
            continue
        runs: list[tuple[str, int | None]] = []
        pos, done = 0, False
        for text, font in para.runs:
            end = pos + len(text)
            before, after = text[: max(0, a - pos)], text[max(0, b - pos) :]
            if not done and end > a:  # the run the variable starts in gives the new text its font
                before += new[names[0]]
                done = True
            pos = end
            for piece in (before, after):
                if piece and runs and runs[-1][1] == font:
                    runs[-1] = (runs[-1][0] + piece, font)
                elif piece:
                    runs.append((piece, font))
        delta = len(new[names[0]]) - (b - a)
        para.runs = runs
        para.marks = [(p + delta if p >= b else p, n) for p, n in para.marks]
        count += 1
    return count


# ----- tables ------------------------------------------------------------------
#
# A table's rows are records in a linked list. Each row names its cells; a
# cell's text is a small segment whose header gives (table chunk, row, column).
# The "table" number in a cell header is one page's piece of the table, so a
# table that runs over a page break has several; the row record's group number
# is the same for the whole table.

_ROW_RE = re.compile(
    rb"\x01(" + _INT + rb")(" + _INT + rb")(" + _INT + rb")(" + _INT + rb")\x00\x00\x00..\x00(.)(.)\x00(?=[\x01-\x07])",
    re.S,
)
_ROW_CELL_RE = re.compile(rb"[\x01-\x07](" + _INT + rb")(" + _INT + rb")(.)\x00(.)(.)(.)", re.S)
_ANCHOR_RE = re.compile(rb"\x1c[\x02\x03]\xc0(.)\x1c", re.S)
# Any anchor: 1c <k> <b1> <b2> 1c. The code (k, high nibble of b1) is the file's own
# (02 c0 in most FM 10 files, 02 b0, 04 90...); (b1 & 0x0f) << 8 | b2 is the object's ID.
_ANCHOR_ANY_RE = re.compile(rb"\x1c[\x01-\x04](.)(.)\x1c", re.S)
# Table record: <class> <table ID> <first row> <last row> 02 <columns> 00 00 00 00 00 00.
# The class number is the file's own (04, 05, 0x15, 0x21...).
_TABLE_REC_RE = re.compile(
    rb"[\x01-\x3f](" + _INT + rb")(" + _INT + rb")(" + _INT + rb")\x02[\x01-\x50]\x00\x00\x00\x00\x00\x00", re.S
)


REFERENCE_TABLE_TITLES = {
    "HTML Mapping Table",
    "HTML Options Table",
    "System Macros",
    "Cross-Reference Macros",
    "General Macros",
    "Character Macros",
    "Headings Table",
}


@dataclass
class RowCell:
    cell_id: int
    col: int
    colspan: int
    hidden: bool  # covered by a neighbouring cell that spans rows or columns
    rowspan: int = 1


@dataclass
class RowRecord:
    group: int  # the table this row belongs to
    row: int
    prev: int
    next: int
    table: int  # the page chunk, as in the cell headers
    heading: bool
    cells: list[RowCell]
    offset: int = 0


def table_rows(data: bytes) -> list[RowRecord]:
    """Table row records, in storage order."""
    out: list[RowRecord] = []
    for m in _ROW_RE.finditer(data):
        n = m.group(6)[0]
        if not 1 <= n <= 80:
            continue
        i, cells, rows = m.end(), [], set()
        for _ in range(n):
            e = _ROW_CELL_RE.match(data, i)
            if not e:
                break
            rows.add(read_int(e.group(2), 0)[0])
            cells.append(RowCell(read_int(e.group(1), 0)[0], e.group(5)[0], e.group(6)[0], bool(e.group(4)[0]),
                                 max(1, e.group(3)[0])))
            i = e.end()
        if len(cells) != n or len(rows) != 1 or [c.col for c in cells] != list(range(n)):
            continue
        group, prev, nxt, table = (read_int(m.group(k), 0)[0] for k in (1, 2, 3, 4))
        out.append(RowRecord(group, rows.pop(), prev, nxt, table, m.group(5)[0] == 0, cells, m.start()))
    return out


def table_ids(data: bytes, rows: list[RowRecord] | None = None) -> dict[int, int]:
    """Table ID (the number in its anchor) to row group, from the table records.

    A table record names the table's first and last row; it counts only when
    exactly one group's row chain starts and ends with those rows.
    """
    rows = table_rows(data) if rows is None else rows
    by_group: dict[int, list[RowRecord]] = {}
    for r in rows:
        by_group.setdefault(r.group, []).append(r)
    ends: dict[tuple[int, int], list[int]] = {}
    for g, rs in by_group.items():
        chain = _chain(rs)
        ends.setdefault((chain[0].row, chain[-1].row), []).append(g)
    found: dict[int, set[int]] = {}
    for m in _TABLE_REC_RE.finditer(data):
        tid, first, last = (read_int(m.group(k), 0)[0] for k in (1, 2, 3))
        groups = ends.get((first, last), [])
        if len(groups) == 1:
            found.setdefault(tid, set()).add(groups[0])
    return {tid: gs.pop() for tid, gs in found.items() if len(gs) == 1}


def anchor_ids(raw: bytes) -> list[int]:
    """IDs of the objects anchored in a line (FM 8 and later numbering)."""
    return [(m.group(1)[0] & 0x0F) << 8 | m.group(2)[0] for m in _ANCHOR_ANY_RE.finditer(raw)]


def table_anchors(raw: bytes) -> list[int]:
    """Anchor IDs in a line that can be tables: not one of a consecutive pair, since
    cross-references and variables are anchored at both ends of their text."""
    ids = anchor_ids(raw)
    return [a for a in ids if a - 1 not in ids and a + 1 not in ids]


@dataclass
class RawCell:
    paragraphs: list[RawParagraph]
    colspan: int = 1
    hidden: bool = False
    rowspan: int = 1


@dataclass
class RawTable:
    group: int
    rows: list[list[RawCell]] = field(default_factory=list)
    heading_rows: int = 0  # how many leading rows are heading (or title) rows
    anchored: bool = True  # False when its place in the text wasn't found (it goes last)

    def title(self) -> str:
        """Text of the first cell that has any."""
        return next((c.paragraphs[0].text for row in self.rows for c in row if c.paragraphs), "")


def _chain(rows: list[RowRecord]) -> list[RowRecord]:
    """One table's rows in order: follow the next links from the row with no previous row."""
    by_row = {r.row: r for r in rows}
    heads = [r for r in rows if r.prev not in by_row]
    if len(by_row) != len(rows) or len(heads) != 1:
        return rows  # links don't resolve: keep storage order
    out, seen, cur = [], set(), heads[0]
    while cur is not None and cur.row not in seen:
        seen.add(cur.row)
        out.append(cur)
        cur = by_row.get(cur.next)
    return out if len(out) == len(rows) else rows


def flow_items(data: bytes, variables: dict[str, str] | None = None) -> list[RawParagraph | RawTable]:
    """Main-flow paragraphs and tables in reading order.

    FM9+: a body segment's header lists the rows of the tables anchored in
    it, so a table goes after the paragraph in that segment that holds an
    anchor (or at the end of the segment). FM7: the anchor's number is the
    table's group number (hypothesis, one sample).
    """
    major = major_version(data)
    enc = text_encoding(major)
    segs = segments(data)
    font_at = _font_at(segs)

    groups: dict[int, list[RowRecord]] = {}
    owners: dict[int, list[int]] = {}  # first-cell ID -> groups (IDs can repeat between tables)
    for r in table_rows(data):
        groups.setdefault(r.group, []).append(r)
        owners.setdefault(r.cells[0].cell_id, []).append(r.group)
    heads = {_chain(rows)[0].cells[0].cell_id: g for g, rows in groups.items()}  # first cell of each table
    by_id = table_ids(data, [r for rows in groups.values() for r in rows])
    cells: dict[tuple[int, int, int], Segment] = {}
    for seg in segs:
        if seg.table is not None and seg.row is not None:
            cells.setdefault((seg.table, seg.row, seg.col), seg)

    def build(group: int) -> RawTable:
        table = RawTable(group)
        heading = True
        chunks = sorted({r.table for r in groups[group]})
        for r in _chain(groups[group]):
            row = []
            for c in r.cells:
                paras: list[RawParagraph] = []
                seg = cells.get((r.table, r.row, c.col))
                if seg is None:  # the row moved to another page's piece of the table
                    seg = next((cells[k] for t in chunks if (k := (t, r.row, c.col)) in cells), None)
                for line in seg.lines if seg else ():
                    _add_line(paras, line, font_at[line.offset], enc)
                row.append(RawCell([p for p in paras if p.text.strip()], c.colspan, c.hidden, c.rowspan))
            heading = heading and r.heading
            if heading:
                table.heading_rows += 1
            table.rows.append(row)
        return table

    def listed_groups(seg: Segment) -> list[int]:
        votes: Counter[int] = Counter(g for i in seg.listed for g in owners.get(i, ()))
        out = []
        for i in seg.listed:
            cands = owners.get(i)
            if cands:
                g = max(cands, key=lambda g: votes[g])
                # An ID that two tables share needs more support: a second hit, or being a first row.
                if g not in out and (len(set(cands)) == 1 or votes[g] >= 2 or heads.get(i) == g):
                    out.append(g)
        return out

    out: list[RawParagraph | RawTable] = []
    placed: set[int] = set()
    last_para: RawParagraph | None = None
    chains = flow_chains(segs)
    # Tables anchored in small side flows are FrameMaker's reference-page tables: leave them out.
    with_tables = {id(s) for n, chain in enumerate(chains) if n == 0 or len(chain) >= 3 for s in chain}
    # Anchor IDs and table IDs can collide with other objects' IDs (a cross-reference
    # numbered like a table), so a table that a segment header names is placed only there.
    listed_any = {g for chain in chains for s in chain if id(s) in with_tables for g in listed_groups(s)}
    for seg in (s for chain in chains for s in chain):
        pending = [g for g in listed_groups(seg) if g not in placed] if id(seg) in with_tables else []
        after: RawParagraph | None = None  # last paragraph of this segment with an anchor
        for line in seg.lines:
            paras = [last_para] if last_para is not None else []
            para = _add_line(paras, line, font_at[line.offset], enc)
            if para is not last_para:
                out.append(para)
                last_para = para
            # FM9+: a table whose anchor is in this line goes right after this paragraph.
            if major >= 9 and id(seg) in with_tables:
                here = [g for a in table_anchors(line.raw) if (g := by_id.get(a)) is not None and g not in placed
                        and (g in pending or g not in listed_any)]
                if here:
                    placed.update(here)
                    pending = [g for g in pending if g not in here]
                    out.extend(build(g) for g in dict.fromkeys(here))
            anchors = [m.group(1)[0] for m in _ANCHOR_RE.finditer(line.raw)]
            if anchors:
                after = para
                if major < 8 and id(seg) in with_tables:
                    pending += [a for a in anchors if a in groups and a not in placed and a not in pending]
        if pending:
            placed.update(pending)
            tables = [build(g) for g in pending]
            at = next((i for i, item in enumerate(out) if item is after), len(out) - 1) + 1 if after else len(out)
            out[at:at] = tables
    # Tables no segment points at: keep the content, at the end. FrameMaker's own
    # reference-page tables are recognised by their standard titles and dropped.
    for g in sorted(groups):
        if g not in placed:
            table = build(g)
            if table.title().strip() and table.title().strip() not in REFERENCE_TABLE_TITLES:
                table.anchored = False
                out.append(table)
    _place_hidden(data, segs, font_at, enc, out)
    _attach_footnotes(segs, font_at, enc, out)
    if variables:
        own = user_variables(data)
        for item in out:
            paras = [item] if isinstance(item, RawParagraph) else [p for row in item.rows for c in row for p in c.paragraphs]
            for para in paras:
                substitute_variables(para, own, variables)
    return out


def _attach_footnotes(segs: list[Segment], font_at: dict[int, int | None], enc: str, out: list) -> None:
    """Attach each footnote's text to the paragraph whose anchor has the footnote's ID.

    A footnote's text is a small segment with header ``01 10 <frame> <anchor ID> 00 <n> 00``;
    the reference in the text is an anchor ``1c <k> <b1> <b2> 1c`` with that ID.
    """
    notes: dict[int, list[RawParagraph]] = {}
    for s in segs:
        if s.footnote is not None and s.footnote not in notes:
            paras: list[RawParagraph] = []
            for line in s.lines:
                _add_line(paras, line, font_at[line.offset], enc)
            notes[s.footnote] = [p for p in paras if p.text.strip()]
    if not notes:
        return
    for item in out:
        if not isinstance(item, RawParagraph):
            continue
        for pos, n in sorted(item.marks + item.refs):
            if n in notes:
                item.footnotes.append((pos, notes.pop(n)))


# ----- embedded images -----------------------------------------------------------
#
# ``=TIFF\n#%v <4-byte big-endian length> <data>\n=EndInset``; also ``=PNG``.

_IMAGE_RE = re.compile(rb"=(TIFF|PNG)\n#%v(....)", re.S)
_IMAGE_EXT = {b"TIFF": "tif", b"PNG": "png"}


def embedded_images(data: bytes) -> list[tuple[str, bytes]]:
    """Embedded TIFF and PNG images as (file extension, bytes), in storage order, duplicates dropped."""
    out: list[tuple[str, bytes]] = []
    seen: set[bytes] = set()
    for m in _IMAGE_RE.finditer(data):
        n = int.from_bytes(m.group(2), "big")
        blob = data[m.end() : m.end() + n]
        if len(blob) != n or data[m.end() + n : m.end() + n + 10] != b"\n=EndInset" or blob in seen:
            continue
        seen.add(blob)
        out.append((_IMAGE_EXT[m.group(1)], blob))
    return out


# ----- formats ---------------------------------------------------------------


@dataclass
class Format:
    offset: int
    name: str
    font: int | None
    end: int = 0  # offset just past the name


def paragraph_formats(data: bytes) -> list[Format]:
    """Paragraph format records: name and default font index.

    A record starts with the block matched by ``_FORMAT_RE``, then an optional
    font index, a tab-stop count, the tab stops (measure, type, leader flag,
    leader char, length-prefixed string), and the length-prefixed name. When
    the font is absent the first byte is the tab count; both readings are
    tried and, of those that end in a printable name, the shorter wins.
    """
    # FM 7 and 9 use the 14-byte block, FM 10 and later the 15-byte one; read with
    # both and keep the one that finds more records.
    return max((_scan_formats(data, r) for r in (_FORMAT_RE7, _FORMAT_RE)), key=len)


def _scan_formats(data: bytes, fmt_re: re.Pattern[bytes]) -> list[Format]:
    out: list[Format] = []
    pos = 0
    while (m := fmt_re.search(data, pos)) is not None:
        pos = m.start() + 1  # a block that isn't a record must not hide one that overlaps it
        readings = [r for r in (_parse_format(data, m.end(), True), _parse_format(data, m.end(), False)) if r]
        if readings:
            # The reading that reaches a name soonest: a misread font byte can send the
            # tab-stop loop far ahead, into a later record's name.
            fmt = min(readings, key=lambda r: r[2])
            out.append(Format(m.start(), fmt[1], fmt[0], fmt[2]))
            pos = fmt[2]
    return out


def _parse_format(data: bytes, i: int, has_font: bool) -> tuple[int | None, str, int] | None:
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
    if ntabs >= 0x80:  # 39 and 45 tab stops seen; a larger byte is not a count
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
    return font, name.decode("ascii"), i + 1 + n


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
        for prefixes in (REFERENCE_PREFIXES, _CELL_PREFIXES):
            kept = [n for n in names if not n.startswith(prefixes)]
            if kept:
                names = kept
        return names

    def guess(self, font: int | None) -> str | None:
        names = self.candidates(font)
        if not names:
            return None
        return max(names, key=lambda n: (self.weight[n], -names.index(n)))
