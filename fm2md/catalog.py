"""Exact paragraph tags and character formats for FM 7 and 8 files.

Standard library only; see FORMAT_NOTES.md ("Paragraph table", "Format IDs",
"Font records"). Everything here was learned from a controlled FM 7.2 set and
checked against the MIF that FrameMaker saved alongside it.

* Every paragraph has an entry in the *paragraph table*. A line's paragraph ID
  (line header field 0x01) is the entry's 1-based position, counting the gaps
  that block headers in the table add. The entry holds the paragraph's
  format slot (:func:`paragraph_table`).
* Paragraph format records are numbered: each record's tail says how many IDs
  to skip before the next one (:func:`format_ids`). The slot is that number.
* Font records follow the character catalog. A font index (line header field
  0x02, or the FM7 inline escape ``1b 00 09 XX 1b``) is the record's position
  plus 3. A record carries the weight and angle, and the character tag name
  when the text uses a named character format (:func:`font_records`).

FM 9 and later number paragraphs differently; the reader keeps guessing their
tags from fonts (fmtext.TagGuesser).
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from fm2md.fmtext import Format, major_version, paragraph_formats, read_index

# ----- format IDs ---------------------------------------------------------------

# Fixed property block that follows the five indent and spacing measures.
_PROPS_ANCHOR = b"\x80\x40\x00\x80\x80\x00\x00\x00\x80\x19\x99"


def _measure(b: bytes, i: int, ff: int) -> int:
    x = b[i]
    if x < 0x80:
        return i + 1
    if x < 0xC0:
        return i + 3
    if x < 0xFF:
        return i + 4
    return i + ff


def _five_measures(b: bytes, i: int, ff: int) -> int | None:
    for _ in range(5):
        if i >= len(b):
            return None
        i = _measure(b, i, ff)
    return i


def _record_skip(data: bytes, tail: int, limit: int) -> int | None:
    """IDs skipped after a format record whose name ends at ``tail``.

    The tail is two bytes, five length-prefixed strings (text above and below,
    numbering, next tag, run-in punctuation), an optional ``<x> <skip>`` pair,
    then five measures and the property block.
    """
    anchor = data.find(_PROPS_ANCHOR, tail, limit)
    if anchor < 0:
        return None
    i = tail + 2
    for _ in range(5):
        if i >= anchor:
            return None
        i += 1 + data[i]

    def fits(e: int | None) -> bool:
        return e is not None and e < anchor and anchor - e <= 14 and 0x80 <= data[e + 1] < 0xC0

    for ff in (5, 4):  # a measure that starts with 0xff is 4 or 5 bytes
        if fits(_five_measures(data, i, ff)):
            return 0
        if i + 1 < anchor and fits(_five_measures(data, i + 2, ff)):
            return data[i + 1]
    return None


def format_ids(data: bytes) -> dict[int, Format]:
    """Paragraph format ID to format record (tag name and default font). IDs start at 1.

    Numbering stops at the first record whose tail doesn't parse, since every
    later ID depends on it.
    """
    out: dict[int, Format] = {}
    formats = paragraph_formats(data)
    cur = 0
    for k, f in enumerate(formats):
        if k == 0:
            cur = 1
        else:
            prev = formats[k - 1]
            tail = data.find(prev.name.encode("ascii"), prev.offset) + len(prev.name)
            skip = _record_skip(data, tail, f.offset)
            if skip is None:
                break  # the IDs from here on are unknown; those paragraphs keep the font guess
            cur += 1 + skip
        out.setdefault(cur, f)
    return out


# ----- paragraph table ----------------------------------------------------------

_ENTRY_PROBE = re.compile(rb"(?=\x00(.)..\x80?\x04\x00[\x01-\x7f]\x00\x00\x00\x00)", re.S)


def _entry(data: bytes, i: int, hi: int) -> tuple[int, int] | None:
    """One paragraph-table entry at ``i``: (format slot, end).

    ``00 <uid:3> [80] <type> <flag> <slot> <b1> <n> <n bytes> <string> <b3>``;
    the slot is a compact integer.
    """
    if i + 8 >= len(data) or data[i] != 0 or data[i + 1] != hi:
        return None
    j = i + 4
    if data[j] == 0x80:
        j += 1
    if j + 4 >= len(data):
        return None
    r = read_index(data, j + 2)
    if r is None:
        return None
    slot, j = r[0], r[1] + 1
    n = data[j]
    if n > 8:
        return None
    j += 1 + n
    if j >= len(data):
        return None
    j += 1 + data[j] + 1
    return (slot, j) if j <= len(data) else None


def _walk(data: bytes, start: int, hi: int) -> dict[int, int]:
    """Paragraph ID to format slot, reading entries from ``start``.

    Entries come in blocks; a 1-4 byte block header between them ends in the
    number of IDs to skip.
    """
    out: dict[int, int] = {}
    i, pid = start, 1
    while True:
        e = _entry(data, i, hi)
        if e is None:
            for k in (1, 2, 3, 4):
                if data[i + k : i + k + 1] == b"\x00" and _entry(data, i + k, hi):
                    pid += data[i + k - 1]
                    i += k
                    break
            else:
                return out
            continue
        out[pid] = e[0]
        pid += 1
        i = e[1]


def paragraph_table(data: bytes) -> dict[int, int]:
    """Paragraph ID (line header field 0x01) to format slot; empty if not found."""
    probe = Counter(m.group(1) for m in _ENTRY_PROBE.finditer(data, 0, 0x200000))
    if not probe:
        return {}
    hi = probe.most_common(1)[0][0][0]
    starts = re.finditer(rb"(?=\x00" + re.escape(bytes([hi])) + rb"..\x80?\x04[\x00-\x0f])", data, re.S)
    best: dict[int, int] = {}
    seen: set[int] = set()
    for m in starts:
        s = m.start()
        if s in seen:
            continue
        table = _walk(data, s, hi)
        seen.add(s)
        if len(table) > len(best):
            best = table
    return best


def paragraph_tags(data: bytes) -> dict[int, Format]:
    """Paragraph ID to its paragraph format, for FM 7 and 8. Empty for other versions."""
    if major_version(data) >= 9:
        return {}
    ids = format_ids(data)
    return {pid: ids[slot] for pid, slot in paragraph_table(data).items() if slot in ids}


# ----- font records ---------------------------------------------------------------

FONT_INDEX_BASE = 3

# 00 01 <family> <n> (81 00 | 00) 06 <weight> <angle>
_FONT_LEAD = re.compile(rb"\x00\x01[\x01-\x7f][\x01-\x0f](?:\x81\x00|\x00)\x06([\x00-\x0f])([\x00-\x0f])", re.S)
_FONT_NAME = re.compile(rb"\x00{2,}\x01\x00\x00\x01\x00\x00([\x01-\x3f])", re.S)
_REGULAR_WEIGHT = 0x06
_REGULAR_ANGLE = 0x01


@dataclass(frozen=True)
class FontRecord:
    name: str | None  # character tag, when the text uses a named character format
    bold: bool
    italic: bool


def _font_name(data: bytes, i: int, end: int) -> str | None:
    m = _FONT_NAME.match(data, i, end)
    if not m:
        return None
    n = m.group(1)[0]
    name = data[m.end() : m.end() + n]
    if len(name) < n or not all(0x20 <= c < 0x7F for c in name) or not chr(name[0]).isalpha():
        return None
    return name.decode("ascii")


def font_records(data: bytes) -> dict[int, FontRecord]:
    """Font index to font record (FM 7 and 8). Empty if the list isn't found.

    The list is the longest run of records less than 0x60 bytes apart.
    """
    if major_version(data) >= 9:
        return {}
    chains: list[list[re.Match[bytes]]] = []
    for m in _FONT_LEAD.finditer(data):
        if chains and m.start() - chains[-1][-1].start() <= 0x60:
            chains[-1].append(m)
        else:
            chains.append([m])
    if not chains:
        return {}
    chain = max(chains, key=len)
    if len(chain) < 3:
        return {}
    out: dict[int, FontRecord] = {}
    for k, m in enumerate(chain):
        end = chain[k + 1].start() if k + 1 < len(chain) else m.end() + 0x60
        weight, angle = m.group(1)[0], m.group(2)[0]
        out[k + FONT_INDEX_BASE] = FontRecord(
            _font_name(data, m.end(), end), weight > _REGULAR_WEIGHT + 1, angle != _REGULAR_ANGLE
        )
    return out


def character_tag(font: FontRecord | None, base: FontRecord | None) -> str | None:
    """Character tag for text in ``font`` inside a paragraph whose own font is ``base``.

    A named character format gives its name. An unnamed font is a manual
    override, named after what it changes: Bold, Italic or BoldItalic.
    """
    if font is None:
        return None
    if font.name:
        return font.name
    bold = font.bold and not (base and base.bold)
    italic = font.italic and not (base and base.italic)
    return ("Bold" if bold else "") + ("Italic" if italic else "") or None
