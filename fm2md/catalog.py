"""Exact paragraph tags (FM 7 to 12; FM 8 when checked) and character formats (FM 7).

Standard library only; see FORMAT_NOTES.md ("Paragraph table", "Format IDs",
"Font records", "Catalog and overrides"). The FM 7 rules were learned from a
controlled FM 7.2 set and checked against the MIF FrameMaker saved alongside
it; FM 9, 10 and 12 use the same scheme with different record tails, checked
against the PDFs built from the same books.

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

The format records are of two kinds. Records with no font index are the
paragraph catalog (the formats a writer picks from). Records with a font index
are the formats paragraphs actually use: FrameMaker keeps one per distinct set
of properties, so a paragraph with an override gets its own record under the
same tag name. Paragraphs point at the second kind (99.8% of paragraphs in the
sample books).

FM 9 and later font records are numbered from 1 with skips (:func:`font_records9`),
and conditional fonts there name a condition set (:func:`condition_sets`); the
list is used only when it parses to its end. FM 8 font records are not decoded;
character runs there keep a font-XX name.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from fm2md.fmtext import Format, major_version, paragraph_formats, read_index, read_int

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


def _record_skip(data: bytes, tail: int, limit: int, major: int) -> int | None:
    """IDs skipped after a format record whose name ends at ``tail``.

    The tail is one byte, six length-prefixed strings (the first names the
    frame above, the last is the run-in punctuation), an optional
    ``<x> <skip>`` pair, then measures and the property block:

    * FM 7 and 9: five measures, one byte whose successor is 0x80 to 0xbf,
      and the property block within 14 bytes (``fits``).
    * FM 10 and 12: six measures, then measure, byte, measure, byte, ending
      exactly at the property block (``lands``). FM 12 has one more byte
      before the pair.
    """
    anchor = data.find(_PROPS_ANCHOR, tail, limit)
    if anchor < 0:
        return None
    i = tail + 1
    for _ in range(6):
        if i >= anchor:
            return None
        i += 1 + data[i]
    if major >= 12:
        i += 1

    def fits(j: int, ff: int) -> bool:
        e = _five_measures(data, j, ff)
        return e is not None and e < anchor and anchor - e <= 14 and 0x80 <= data[e + 1] < 0xC0

    def lands(j: int, ff: int) -> bool:
        for _ in range(7):
            if j >= anchor:
                return False
            j = _measure(data, j, ff)
        j += 1
        if j >= anchor:
            return False
        return _measure(data, j, ff) + 1 == anchor

    rules = (lands, fits) if major >= 10 else (fits, lands)
    for rule in rules:
        for ff in (5, 4):  # a measure that starts with 0xff is 4 or 5 bytes
            if rule(i, ff):
                return 0
            if i + 1 < anchor and rule(i + 2, ff):
                return data[i + 1]
    return None


def format_ids(data: bytes) -> dict[int, Format]:
    """Paragraph format ID to format record (tag name and default font). IDs start at 1.

    Numbering stops at the first record whose tail doesn't parse, since every
    later ID depends on it.
    """
    out: dict[int, Format] = {}
    major = major_version(data)
    formats: list[Format] = []
    for f in paragraph_formats(data):
        if formats and f.offset < formats[-1].end:
            continue  # a format block inside the previous record's tail, not a record
        formats.append(f)
    cur = 0
    for k, f in enumerate(formats):
        if k == 0:
            cur = 1
        else:
            skip = _record_skip(data, formats[k - 1].end, f.offset, major)
            if skip is None:
                break  # the IDs from here on are unknown; those paragraphs keep the font guess
            cur += 1 + skip
        out.setdefault(cur, f)
    return out


# ----- paragraph table ----------------------------------------------------------

# The slot is a compact index: two bytes once a file has 128 or more formats.
_ENTRY_PROBE = re.compile(rb"(?=\x00[\x00-\x3f]..\x80?\x04[\x00\x01](?:[\x01-\x7f]|[\x80-\xbf][\x00-\x7f])\x00\x00\x00\x00)", re.S)


def _entry(data: bytes, i: int) -> tuple[int, int] | None:
    """One paragraph-table entry at ``i``: (format slot, end).

    ``00 <unique ID: 3 bytes> [80] <type> <flag> <slot> <b1> <n> <n bytes>
    <string> <b3>``; the slot is a compact index. Types 04, 06, 0c, 1c, 1e and
    44 seen; 04 is by far the most common.
    """
    if i + 8 >= len(data) or data[i] != 0 or data[i + 1] >= 0x40:
        return None
    j = i + 4
    if data[j] == 0x80:
        j += 1
    if not 0 < data[j] < 0x80 or j + 4 >= len(data):
        return None
    r = read_index(data, j + 2)
    if r is None:
        return None
    slot = r[0]
    b1 = read_int(data, r[1])  # a compact integer too: 80 xx occurs
    if b1 is None:
        return None
    j = b1[1]
    if j >= len(data) or data[j] > 8:
        return None
    j += 1 + data[j]
    if j >= len(data):
        return None
    j += 1 + data[j] + 1
    return (slot, j) if j <= len(data) else None


def _walk(data: bytes, start: int) -> tuple[dict[int, int], int]:
    """Paragraph ID to format slot, reading entries from ``start``; also the end offset.

    Entries come in blocks; a 1-4 byte block header between them ends in the
    number of IDs to skip.
    """
    out: dict[int, int] = {}
    i, pid = start, 1
    while True:
        e = _entry(data, i)
        if e is None:
            for k in (1, 2, 3, 4):
                if data[i + k : i + k + 1] == b"\x00" and _entry(data, i + k):
                    pid += data[i + k - 1]
                    i += k
                    break
            else:
                return out, i
            continue
        out[pid] = e[0]
        pid += 1
        i = e[1]


def _back_up(data: bytes, i: int) -> int:
    """Step back from entry ``i`` over entries that end right before it.

    The probe only finds entries of type 04, so a table that starts with
    another type would otherwise be read from its first type-04 entry.
    """
    while True:
        for j in range(i - 6, max(i - 64, -1), -1):
            e = _entry(data, j)
            if e is not None and e[1] == i:
                i = j
                break
        else:
            return i


def paragraph_table(data: bytes) -> dict[int, int]:
    """Paragraph ID (line header field 0x01) to format slot; empty if not found.

    The longest run of entries wins.
    """
    best: dict[int, int] = {}
    pos = 0
    while (m := _ENTRY_PROBE.search(data, pos)) is not None:
        table, end = _walk(data, _back_up(data, m.start()))
        if len(table) > len(best):
            best = table
        pos = max(end, m.start() + 1)
    return best


FM8_MIN_AGREEMENT = 0.6  # share of non-empty paragraphs whose format's font is the text's main font


def paragraph_tags(data: bytes) -> dict[int, Format]:
    """Paragraph ID to its paragraph format (FM 7 to 12). Empty if either list isn't found.

    FM 8 is checked first: in one sample book (over 128 formats) the slots
    don't line up with the format numbering, while a smaller FM 8 file matches
    its MIF exactly. A wrong exact tag is worse than a guess, so FM 8 tags are
    used only when the formats' fonts agree with the text's fonts. Across 41
    FM 8 samples the misaligned files agree on 15% of paragraphs or fewer and
    the rest on 89% or more (font overrides account for the gap).
    """
    ids = format_ids(data)
    tags = {pid: ids[slot] for pid, slot in paragraph_table(data).items() if slot in ids}
    if major_version(data) == 8 and not _fonts_agree(data, tags):
        return {}
    return tags


def _fonts_agree(data: bytes, tags: dict[int, Format]) -> bool:
    from fm2md.fmtext import paragraphs  # here, not at the top: fmtext is large and this is FM 8 only

    agree = total = 0
    for p in paragraphs(data):
        fmt = tags.get(p.para_id) if p.para_id is not None else None
        if fmt is None or fmt.font is None or not p.text.strip():
            continue  # an empty paragraph has no text font to compare
        total += 1
        agree += fmt.font == p.main_font()
    return total > 0 and agree >= FM8_MIN_AGREEMENT * total


# ----- font records ---------------------------------------------------------------

FONT_INDEX_BASE = 3

# 00 01 <family> <n> ... for fonts in use; 00 00 <family> 00 ... for character catalog
# records, which FM 7.2 puts at the start of the list (a paragraph format has 00 00 <family> <n>).
_FONT_LEAD = re.compile(rb"\x00(?:\x01[\x01-\x7f][\x01-\x0f]|\x00[\x01-\x7f]\x00)(?:\x81\x00|\x00)\x06([\x00-\x0f])([\x00-\x0f])", re.S)
_FONT_NAME = re.compile(rb"\x00{2,}\x01\x00\x00\x01\x00\x00([\x01-\x3f])", re.S)
_REGULAR_WEIGHT = 0x06
_REGULAR_ANGLE = 0x01


@dataclass(frozen=True)
class FontRecord:
    name: str | None  # character tag, when the text uses a named character format
    bold: bool
    italic: bool
    condition: int = 0  # condition number (FM 9+: condition set) of text in this font; 0 for none
    catalog: bool = False  # FM 9+: a character catalog record, not a font text uses
    position: int = 0  # 1 superscript, 2 subscript (the byte after the lead's two zeros)


def _font_name(data: bytes, i: int, end: int) -> str | None:
    m = _FONT_NAME.match(data, i, end)
    if not m:
        return None
    n = m.group(1)[0]
    name = data[m.end() : m.end() + n]
    if len(name) < n or not all(0x20 <= c < 0x7F for c in name) or not chr(name[0]).isalpha():
        return None
    return name.decode("ascii")


def _condition_byte(data: bytes, i: int) -> int:
    """The condition number in a font record whose lead ends at ``i`` (0 for none)."""
    return data[i + 6] if data[i : i + 6] == b"\x00\x00\x00\x00\x01\x00" and i + 6 < len(data) else 0


def _position_byte(data: bytes, i: int) -> int:
    """Superscript (1) or subscript (2) in a font record whose lead ends at ``i``; 0 for normal.

    After the lead come ``00 00 <position> <underline> 01 00`` (set L k02:
    superscript 01, underline 01 in the next byte)."""
    if data[i : i + 2] != b"\x00\x00" or i + 6 > len(data) or data[i + 4] != 0x01:
        return 0
    return data[i + 2] if data[i + 2] in (1, 2) else 0


def _chains(matches: list[re.Match[bytes]]) -> list[list[re.Match[bytes]]]:
    chains: list[list[re.Match[bytes]]] = []
    for m in matches:
        if chains and m.start() - chains[-1][-1].start() <= 0x60:
            chains[-1].append(m)
        else:
            chains.append([m])
    return chains


def _text_fonts(data: bytes) -> set[int]:
    from fm2md.fmtext import paragraphs  # here: only needed for files saved by FM 7.2

    return {f for p in paragraphs(data) for _, f in p.runs if f is not None}


def font_records(data: bytes) -> dict[int, FontRecord]:
    """Font index to font record (FM 7, and FM 9 and later). Empty if the list isn't found.

    FM 9 and later: see :func:`font_records9`. FM 8 is not decoded (empty).

    The list is the longest run of records less than 0x60 bytes apart. Files
    that FM 7.2 made from MIF store the character catalog records first, but
    number them after the fonts that existed when the catalog was read: the
    catalog takes the last place among the fonts in use that no line of
    text is set in (set L).
    """
    major = major_version(data)
    if major >= 9:
        return font_records9(data)
    if major == 8:
        return {}
    chains = _chains(list(_FONT_LEAD.finditer(data)))
    if not chains:
        return {}
    chain = max(chains, key=len)
    if len(chain) < 3:
        return {}
    ends = {id(m): (chain[k + 1].start() if k + 1 < len(chain) else m.end() + 0x60) for k, m in enumerate(chain)}
    catalog = []
    while len(catalog) < len(chain) and data[chain[len(catalog)].start() + 1] == 0:
        catalog.append(chain[len(catalog)])
    in_use = chain[len(catalog) :]
    split = len(in_use)
    if catalog:
        used = _text_fonts(data)
        while split > 0 and used & set(range(split + FONT_INDEX_BASE, split + FONT_INDEX_BASE + len(catalog))):
            split -= 1
    order = in_use[:split] + catalog + in_use[split:]
    out: dict[int, FontRecord] = {}
    for k, m in enumerate(order):
        weight, angle = m.group(1)[0], m.group(2)[0]
        out[k + FONT_INDEX_BASE] = FontRecord(
            _font_name(data, m.end(), ends[id(m)]),
            weight > _REGULAR_WEIGHT + 1,
            angle != _REGULAR_ANGLE,
            _condition_byte(data, m.end()),
            position=_position_byte(data, m.end()),
        )
    return out


# FM 9 and later: 00 <family> <variant> [81] 00 06 <weight> <angle>, family and variant compact.
_FONT_LEAD9 = re.compile(rb"\x00(?:[\x01-\x7f]|[\x80-\xbf].)(?:[\x00-\x7f]|[\x80-\xbf].)\x81?\x00\x06([\x00-\x0f])([\x00-\x0f])", re.S)
_FIRST_FONT_WITHIN = 0x100  # the list starts this close after the last paragraph format
_NEXT_FONT_WITHIN = 0x80  # records follow one another; a larger gap ends the list
_LAST_FONT_TAIL = b"\x00\x06\x00\x01"  # where the size would be, in the list's last record


def _font_record9(data: bytes, m: re.Match[bytes]) -> tuple[FontRecord, int] | None:
    """The record whose lead is ``m``, and how many indexes to skip after it; None if it doesn't parse.

    After the lead: <catalog?> three property flags (underline, superscript...)
    <01|00> 00 <condition set> <01|00> 00 00, a length-prefixed string that is
    ``<None>`` (then nine more bytes) in conditional fonts, the length-prefixed
    character tag, an optional ``<x> <skip>`` pair, the size, and 00 00 00.
    The list's last record ends ``00 06 00 01`` instead (skip -1).
    """
    i = m.end()
    if i + 12 > len(data) or data[i + 4] > 1 or data[i + 5] != 0:
        return None
    r = read_int(data, i + 6)
    if r is None:
        return None
    cond, j = r
    if j + 4 > len(data) or data[j] > 1 or data[j + 1 : j + 3] != b"\x00\x00":
        return None
    j += 3
    s = data[j]
    j += 1 + s + (9 if s else 0)
    if j >= len(data):
        return None
    n = data[j]
    raw = data[j + 1 : j + 1 + n]
    if len(raw) < n or not all(0x20 <= c < 0x7F for c in raw):
        return None
    j += 1 + n
    skip = 0
    e = _measure(data, j, 5) if j < len(data) else len(data)
    if data[j : j + 4] == _LAST_FONT_TAIL:
        skip = -1  # the last record: the next table follows directly
    elif data[e : e + 3] != b"\x00\x00\x00":
        e = _measure(data, j + 2, 5) if j + 2 < len(data) else len(data)
        if data[e : e + 3] != b"\x00\x00\x00":
            return None
        skip = data[j + 1]
    weight, angle = m.group(1)[0], m.group(2)[0]
    name = raw.decode("ascii") if n else None
    position = data[i + 2] if data[i + 2] in (1, 2) else 0  # as in FM 7 (k02 in FM 10: superscript 01)
    return FontRecord(name, weight > _REGULAR_WEIGHT + 1, angle != _REGULAR_ANGLE, cond, bool(data[i]), position), skip


def font_records9(data: bytes) -> dict[int, FontRecord]:
    """Font index to font record (FM 9 and later); empty if the list isn't found.

    The list follows the paragraph formats. Indexes start at 1 and go up by one
    per record, plus the ``<skip>`` of a record that has the ``<x> <skip>``
    pair: FrameMaker leaves gaps for fonts it made and dropped (for example a
    format applied and then changed again before any text was typed), as in
    the paragraph format numbering. The character catalog records come first
    (marked ``catalog``); text uses the in-use records after them. Checked on
    the generated FM 10 set Q (c00 to c17), whose MIF 10 saves give each run's
    format, and on k01 to k11 (set P).
    """
    formats = paragraph_formats(data)
    if not formats:
        return {}
    start = max(f.end for f in formats)
    out: dict[int, FontRecord] = {}
    index, prev, complete = 1, start, False
    for m in _FONT_LEAD9.finditer(data, start):
        if m.start() - prev > (_FIRST_FONT_WITHIN if not out else _NEXT_FONT_WITHIN):
            break
        rec = _font_record9(data, m)
        if rec is None:
            if out and m.start() - prev >= 0x20:
                break  # a record we can't read: the numbering after it is unknown
            continue  # before the list, or inside the previous record (its tag or trailing bytes)
        out[index] = rec[0]
        if rec[1] < 0:
            complete = True
            break
        index += 1 + rec[1]
        prev = m.start()
    # Every record must parse up to the last one: one unread record would shift the rest.
    return out if complete and len(out) >= 3 else {}


# FM 8 font records in use: 00 <00|01> <family> <n> (81 00 | 00) 06 <weight> <angle>. Catalog
# records (n = 0) sit among them but are numbered elsewhere, so they are left out.
_FONT_LEAD8 = re.compile(rb"\x00[\x00\x01](?:[\x01-\x7f]|[\x80-\xbf].)[\x01-\x0f](?:\x81\x00|\x00)\x06([\x00-\x0f])([\x00-\x0f])", re.S)


def font_conditions(data: bytes) -> dict[int, int]:
    """Font index to condition number, for fonts that carry one (FM 7 and later).

    FM 8 font records are not decoded otherwise: the list is the longest run
    of records that aren't paragraph formats, numbered from 3 as in FM 7
    (checked on one FM 8 file, whose conditional text uses the two
    conditional fonts the list holds).
    """
    major = major_version(data)
    if major < 8 or major >= 9:
        # FM 9 and later: the number is a condition set (see condition_sets)
        return {k: f.condition for k, f in font_records(data).items() if f.condition}
    formats = {f.offset for f in paragraph_formats(data)}
    leads = [m for m in _FONT_LEAD8.finditer(data) if not any(m.start() <= o < m.start() + 8 for o in formats)]
    chains = _chains(leads)
    if not chains:
        return {}
    chain = max(chains, key=len)
    out = {}
    for k, m in enumerate(chain):
        c = _condition_byte(data, m.end())
        if c:
            out[k + FONT_INDEX_BASE] = c
    # A number past the end of the catalog means the list is misread (one sample
    # book, the one whose paragraph slots are misaligned too).
    if out and max(out.values()) >= len(conditions(data)):
        return {}
    return out


# ----- conditions ---------------------------------------------------------------


@dataclass(frozen=True)
class Condition:
    name: str
    shown: bool
    system: bool  # FrameMaker's own (track changes and the like), not one a writer made


# <shown> <style> <color + 1> <?> <04 | 05 for FrameMaker's own> 00 [00 in FM 10] <name length> <name>
_CONDITION_RE = re.compile(rb"([\x00\x01])[\x00-\x07].[\x00-\x0f]([\x04\x05])\x00\x00?([\x01-\x3f])", re.S)


def _condition_catalog(data: bytes) -> tuple[list[Condition], int]:
    """The condition catalog and the offset just past it; ([], -1) if not found."""
    start = data.find(b"\x00\x07Comment")
    if start < 6:
        return [], -1
    out: list[Condition] = []
    # FM 10 has one more 00 before each name length, so the first record starts a byte earlier.
    i = start - 6 if data[start - 1] == 0 and data[start - 2] in (4, 5) else start - 5
    while True:
        for skip in (0, 1, 2):
            m = _CONDITION_RE.match(data, i + skip)
            if m:
                n = m.group(3)[0]
                name = data[m.end() : m.end() + n]
                if len(name) == n and all(0x20 <= c < 0x7F for c in name):
                    break
        else:
            return out, i
        tag = name.decode("ascii")
        out.append(Condition(tag, m.group(1)[0] == 1, m.group(2)[0] == 5 or tag.startswith("FM8_")))
        i = m.end() + n


def conditions(data: bytes) -> list[Condition]:
    """The condition catalog in file order; empty if not found.

    The catalog starts with FrameMaker's default condition, Comment. Records
    follow one another, sometimes with two bytes between them.
    """
    return _condition_catalog(data)[0]


def condition_sets(data: bytes) -> list[tuple[int, ...]]:
    """FM 10: the condition sets that conditional fonts refer to, in order (set 1 first).

    A font record's condition number names a *set* of conditions, numbered in
    the order the document first used each combination, not a catalog position.
    The sets follow the condition catalog: ``00 <count> 00``, then per set four
    bytes (indicator style; the first is 01 when shown), a length, and one byte
    per catalog condition in catalog order, 01 when the set includes it. Each
    set is returned as the catalog positions it includes. Empty when the table
    isn't found (FM 9 and older, or a layout not seen yet).
    """
    conds, i = _condition_catalog(data)
    if not conds or i < 0 or i + 3 > len(data) or data[i] != 0 or data[i + 2] != 0:
        return []
    count, j = data[i + 1], i + 3
    out: list[tuple[int, ...]] = []
    for _ in range(count):
        if j + 5 > len(data):
            return []
        n = data[j + 4]
        bits = data[j + 5 : j + 5 + n]
        if n < len(conds) or len(bits) < n or any(b > 2 for b in bits):
            return []
        members = tuple(k for k in range(len(conds)) if bits[k] == 1)
        if not members:
            return []
        out.append(members)
        j += 5 + n
    return out


def condition_name(number: int, conds: list[Condition], major: int, hidden: bool) -> str | None:
    """The name of condition ``number`` as a font record gives it.

    FM 7 numbers conditions by catalog position from 0 (Comment), checked
    on set L. FM 8 sorts its catalog by name, so the numbers there can't be
    read from it; the name is used only when one condition a writer made
    has the right state (hidden for hidden text), not counting Comment.
    """
    if major < 8:
        return conds[number].name if 0 < number < len(conds) else None
    cands = [c for c in conds if not c.system and c.shown != hidden and c.name != "Comment"]
    return cands[0].name if len(cands) == 1 else None


def character_tag(font: FontRecord | None, base: FontRecord | None) -> str | None:
    """Character tag for text in ``font`` inside a paragraph whose own font is ``base``.

    A named character format gives its name. An unnamed font is a manual
    override, named after what it changes: Bold, Italic, BoldItalic,
    Superscript or Subscript (or a combination, such as BoldSuperscript).
    """
    if font is None:
        return None
    if font.name:
        return font.name
    bold = font.bold and not (base and base.bold)
    italic = font.italic and not (base and base.italic)
    position = {1: "Superscript", 2: "Subscript"}.get(font.position, "") if not (base and base.position) else ""
    return ("Bold" if bold else "") + ("Italic" if italic else "") + position or None
