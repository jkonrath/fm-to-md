# FrameMaker binary format notes

The project's main record of what we know about the binary `.fm` and `.book`
formats. There is no public specification, so everything here is learned from
sample files. This is clean-room work: no Adobe code, SDKs, FDK headers or
third-party FrameMaker parsers are consulted or used.

For each finding, note **which sample set and versions** it was checked
against, and mark anything not yet confirmed as **(hypothesis)**.

Per Jon, sample files must not be committed. This file records structure
only: never paste document text or other content from a sample here.

## Samples examined

| Set | What | Versions |
| --- | --- | --- |
| A | one document, no PDF | 12.0 |
| B | 11 books (114 documents) with a PDF for each book, plus build scripts | documents: 97 × 10.0, 13 × 9.0H, 4 × 7.0H; books: 10 × 10.0, 1 × 9.0H |
| C | controlled reference: one small document made by Jon, with its PDF; one-change variants of it to follow | 7.0H (saved by FM 7.2) |

Set B includes the same chapter as sample A saved in 10.0, which makes
10.0 vs 12.0 comparisons possible. No samples yet from 6, 8 or 11.

## How to explore

Standard-library tools in `tools/`:

```sh
python3 tools/fmexplore.py hexdump sample.fm --start 0 --length 0x200
python3 tools/fmexplore.py strings sample.fm --utf16   # offsets in hex
python3 tools/fmexplore.py find sample.fm "Some body text"
python3 tools/fmexplore.py diff before.fm after.fm     # byte regions that differ
python3 tools/fmexplore.py common a.fm b.fm c.fm       # strings in every file
python3 tools/fmexplore.py lines sample.fm             # FM10/12 text-line records
python3 tools/fmflow.py paras sample.fm                # main flow in reading order, with guessed tags
python3 tools/fmflow.py segments sample.fm             # segments: frame, sequence number, table cells
python3 tools/fmflow.py eval book.txt *.fm             # score order against PDF text
python3 -m fm2md info sample.fm                        # signature, version, book components
```

For `fmflow.py eval`, extract the PDF's text with any tool (for example
`pdftotext book.pdf book.txt`); it is only an answer key and never ships.

Most useful technique: two files that differ by one edit (one word typed,
one paragraph tag changed, one character tag applied). `diff` then points at
where that thing is stored.

Keep sample files outside the repo, or under `samples/` (git-ignored).

## Signature (header line)

Confirmed by: sets A and B (7.0H, 9.0H, 10.0, 12.0).

- A binary document starts with ASCII `<MakerFile X.Y>`; a binary book with
  `<BookFile X.Y>`. The version text can carry a letter suffix, such as
  `9.0H` and `7.0H`.
- The signature is followed by `0d 0a 1a 00` (CR LF, Ctrl-Z, NUL) and then
  `00 08 09 0a 0d 1a 41 61 7f ff`, the same in every version seen. It looks
  like a byte-order and line-ending check. (hypothesis)
- MIF (text) starts with `<MIFFile X.YY>` and MIF books with `<Book X.YY>`.
  The tool recognises these only to reject them with a clear message.
- `fm2md/signature.py` parses `<Keyword version>` from the first 64 bytes.

## Overall layout (sample A, 12.0)

Rough map by offset, from where readable strings cluster. Not compressed.

| Region (approx.) | Contents |
| --- | --- |
| 0x0000 to 0x0200 | header after the signature; packed numeric fields |
| 0x0200 to 0x1a00 | small string tables: footnote tag names, spelling exceptions, cross-reference formats, variable definitions, cross-file paths |
| 0x1a00 to 0x4100 | generated-list and reference-page items, marker text |
| 0x4100 to 0x2d500 | embedded images, each between `=TIFF` and `=EndInset` |
| 0x2d500 to 0x39f00 | text-line records (body, master and reference pages, table cells) |
| 0x3a000 to 0x3d000 | paragraph formats |
| 0x3d000 to 0x3e600 | character formats ("fonts"), some with a character tag name |
| 0x3e600 to 0x40c00 | table formats, conditions, colors |
| 0x40c00 to end | color names, marker types, condition names, font name mappings, XMP metadata |

FM9 and FM10 files in set B follow the same broad order.

## Encodings and primitives

- **Length-prefixed strings:** one length byte, then that many bytes, no
  terminator. Used for names, paths, cross-reference formats and text lines.
- **Text encoding:** UTF-8 in 9.0, 10.0 and 12.0 (curly quotes are
  multi-byte; checked on set B's 9.0H template files). FrameMaker 8 added
  Unicode, so 8.0 is probably UTF-8 too. 7.0 text is probably 8-bit
  FrameRoman, decoded as Mac Roman for now (hypothesis: the 7.0H samples
  hold no non-ASCII text).
- **Compact integers:** one byte below 0x80; otherwise two bytes, value
  `((b0 & 0x3f) << 8) | b1`. Seen for object IDs and sequence numbers up to
  about 0x900. Values that need more bytes not seen yet.
- **Packed measurements:** a first byte below 0x80 is one byte; 0x80 to 0xbf
  starts 3 bytes; 0xc0 to 0xfe starts 4; 0xff starts 5 (hypothesis, fits all
  line headers seen). Not decoded into points yet.
- **Delta coding:** many records start with a mask byte, and only the fields
  whose bits are set follow. A field is omitted when it has the same value
  as in the previous record. This is why consecutive lines often have only
  1 to 3 header bytes.
- **Object records** look like `<4-byte unique ID> 00 <type> …`; the ID's
  high byte is 0. Type `0x11` comes before main-flow text segments, type
  `0x12` before table cells and other small flows; `0x02`, `0x06`, `0x07`,
  `0x08`, `0x0e` and `0x1b` also occur. (Earlier notes read the ID as
  `00 00 19 <id>`; that only matched IDs that happened to start `00 19`.)

## Text lines

Text is stored **one laid-out line at a time**. Each line record is:

```
<mask> <fields…>  <P1 P2> <flags-hi> <flags> <len> <len bytes of text>
```

- `P1 P2` is `40 01` in 10.0 and 12.0, `40 00` in 9.0, and `00 00` in 7.0.
  `P2` can also have bit `0x10` set (`40 11`); generated TOC entries all
  do. Missing that form dropped every line of a generated list.
- `flags-hi` is usually `02`; `00`, `20`, `22`, `40` and `42` also occur.
- `flags` bit 0x20 = first line of a paragraph; bit 0x40 = last line (the
  text then ends in `0a`). Table-cell lines end in `0b`. Other bits are
  unknown.
- `<mask>` fields (per bit): 0x01 int, 0x02 int, 0x04 measure, 0x08 measure,
  0x10 measure, 0x20 measure; 0x40 is a flag with no data.
  - Field 0x01 is the **paragraph ID**. IDs are numbered across the whole
    document (body, master and reference pages) in creation order; each
    table cell's paragraph gets the next ID.
  - Field 0x02 is the **font index** in effect at the start of the line.
    It changes mid-paragraph when a line starts inside a character-formatted
    run. A paragraph format record stores its default font in the same index
    space (see Paragraph and character formats).
  - Field 0x10 is the line's baseline position; it grows down the page.
    No field holds the line's horizontal position, so indents come from the
    paragraph format, not from the line.
- **Delta coding is against the previous line header in storage order.** A
  missing field keeps the value the last header gave it, even if the
  previous line's text changed the font with an escape. Reading the font
  from the text state instead lost the bold lead-in of some list items.

Special bytes inside text:

| Byte | Meaning |
| --- | --- |
| `0a` | end of paragraph |
| `0b` | end of cell / end of flow |
| `11` | probably a non-breaking (hard) space; runs of them indent code lines |
| `08` | tab (also `09`) |
| `0d` | probably a soft hyphen or optional break; dropped |
| `1b <kind> <1–2 bytes> 1b` | inline escape (5 or 4 bytes in all) |
| `1c <kind> <1–2 bytes> 1c` | inline anchor or object reference |

The second byte is a kind (0 to 4), not a length. Forms counted across all
set B text lines:

| Form | Count | Meaning |
| --- | --- | --- |
| `1b 02 70 XX 1b` | ~8,000 | switch to font index XX (same index space as line field 0x02) |
| `1b 02 70 1b` | ~400 | back to the paragraph's default font (hypothesis) |
| `1b 00 XX YY 1b` | ~1,500 | font change with a 2-byte value in another index space; not decoded |
| `1b 03 c0 XX 1b` | ~400 | not decoded |
| `1c 02 c0 XX 1c` | ~3,200 | anchor at heading starts (markers or xref targets) |
| `1c 00 XX YY 1c` | ~1,300 | object reference, for example each generated TOC entry's hypertext link |
| `1c 03 c0 XX 1c`, `1c 04 b0 XX 1c` | ~1,200 | not decoded |

Longer runs between two `1c` bytes are payload bytes, not escapes.

## Reading order

Paragraphs are not stored in reading order, but they are stored in
**segments**, and each segment carries a sequence number.

- A segment starts with a header just before its first line record:
  `00 <link1> <link2> <frame> <seq> 01 <x> 00 00 00` (compact integers;
  `link1` and `link2` are usually 0), or with the tail
  `01 00 00 01 <int> 00` instead of `01 <x> 00 00 00`.
- `<frame>` is shared by the segments on one page (probably the text frame);
  `<seq>` numbers the segments of the main flow 1, 2, 3, … in reading order.
- Table cells and other small flows have their own segments with `seq` 1.
- **Sorting main-flow segments by `seq` gives reading order.** Lines inside
  a segment are already in order.

- Header tails seen after `01`: `<x> 00 00 00`, `00 00 01 <int> 00`, and
  `00 00 01 <int> 01 <int>`. When `link1` and `link2` are 0 the byte
  before them need not be 0.
- **Table cells** start with an object record of type `0x12` and, instead
  of a sequence number, a cell header `05 10|14 <table ID> <int> 00 …`
  (probably followed by row and column). They are not part of the main
  flow. Any gap that holds an object record starts a new segment, which
  keeps cell text out of the paragraph stored before it.
- Reference-page tables (for example FrameMaker's HTML mapping table) are
  stored as cells too.

Results with `tools/fmflow.py eval` against PDF text, set B, 10.0 files
(9 books):

| Date | Checked | In order | Misplaced | Not in PDF |
| --- | --- | --- | --- | --- |
| 2026-11-14, first pass | 4,564 | 84% | 12% | 4% |
| 2026-11-14, second pass | 4,055 | 92.7% | 6.5% | 0.9% |

The second pass checks fewer paragraphs because table-cell text no longer
leaks into the main flow. It also recognises `40 11` lines, the third
header tail, generalised object records and 5-byte escapes.

Known gaps:

- Some segments' headers are still missed.
- Table position: a table's anchor in the body text is not found yet, so
  tables are skipped (the converter logs how many cells it skipped).
- A few paragraphs appear twice (probably hidden conditional text or
  leftover copies); conditions are not decoded yet.
- Some chapters were edited after their PDF was made, so a few "not in PDF"
  paragraphs are real text, not errors.
- 9.0 files parse (templates only, no PDF to check against); 7.0 samples
  are covers with no body text.

## Paragraph and character formats

- Format records share a common block:
  `06 05|06|09 <b> 00 00 00 00 00|01 00 00 0x 00 00 00 00`.
- A **paragraph format record** continues with: the default font index
  (compact integer; sometimes absent, see below), a tab-stop count, the tab
  stops, then the length-prefixed format name, the next-paragraph tag,
  numbering string and other properties. Each tab stop is a measurement,
  a type byte, a leader flag, a leader character and a length-prefixed
  string. `fm2md/fmtext.py` (`paragraph_formats`) parses this far.
- The font field is missing from some records, and the common block reads
  the same with or without it, so the presence flag is somewhere not yet
  found. The parser tries both readings and keeps the one that ends in a
  printable name.
- Names repeat. Besides the catalog there is one record per distinct set of
  paragraph properties in use. For example a reference-page table whose
  cells each use a different font has one `Mapping Table Cell` record per
  font, with that font index.
- **Not solved yet: how a paragraph points to its format.** Checked and
  ruled out on set B (10.0):
  - The line header holds only the paragraph ID, the font and positions.
    In a generated TOC, first- and second-level entries have byte-identical
    line records apart from the ID, yet different formats (indents).
  - No table keyed by paragraph ID was found: the IDs don't occur as
    compact or fixed-width integers outside line headers and table rows,
    and no fixed-stride or ordered run of IDs matches the TOC's level
    pattern.
  - The table at the start of the file that maps unique IDs to
    `(type, ID)` pairs (type 2 = paragraph) holds no format reference.
  This needs a pair of files that differ by one paragraph's tag (see Next
  steps).
- **Provisional tag guess:** the converter matches a paragraph's main font
  (the font covering most of its text) against the formats' default fonts.
  Names starting `Mapping Table` (reference pages) and `Cell` or `Table` are
  set aside when another candidate exists; ties go to the name with the
  most records. On set B this finds headings reliably where the heading
  font is unique, but cannot tell body text from list items that share a
  font. `fm2md tags` shows each guess and the other candidates.
- **Character formats:** `1b 02 70 XX 1b` switches to font index XX, the
  same index space as line field 0x02. Named character formats (records
  after the paragraph formats) exist, but the link from a font index to a
  name is not decoded. The converter names character runs `font-XX` so the
  config can map them.

## Book files

Confirmed on all 11 books in set B (10.0 and 9.0H); chapter order matches
the PDFs.

- Paths use FrameMaker's device-independent form: `<c>` before each path
  component, `<u>` for the parent directory (`<r>` root and `<v>` volume
  are expected but not seen). Each path is length-prefixed.
- Near the start is a packed **path table**: a 2-byte count, then entries of
  `<flags> 01 <len> <path>`. It lists every file the book has referred to,
  including stale ones, so it is not the chapter list.
- Further on, each **component record** carries its path, in book order.
  This is the chapter list.
- A generated component (TOC, index, lists) has a short length-prefixed
  type name, such as `TOC`, right after its path. Ordinary chapters have a
  0 byte there.
- `fm2md/book.py` implements this.

## Variables, cross-references and text insets

Early findings, for the design direction (resolve variables and
cross-references, flatten text insets):

- **Variable definitions** are stored as length-prefixed strings of the form
  `Name<building blocks or text>` in the early string tables. How a
  variable is referenced from body text is not decoded yet (probably one of
  the `1c` escape forms).
- **Book builds import variables.** The build scripts in set B import
  variable definitions from shared variable files into each book before
  printing. A document's stored variable values can be stale, so the
  converter should read those variable files too.
- **Cross-reference sources** are stored as strings `<id>: <tag>: <text>`,
  which already contain the target paragraph's tag and text. Cross-file
  references store the target file's path (`<c>` form).
- **Text insets:** a title page in set B points at a shared file by path,
  and its main flow already holds a copy of the imported text. So
  flattening an inset may only need the cached copy. The inset's own
  record isn't decoded yet.
- Images are embedded between `=TIFF` and `=EndInset` markers.

## FM7 (7.0H) layout

Checked against set C. The structures are the FM10 ones with these changes:

- **Line record prefix is `00 00`**, so `00 00 <flags-hi> <flags> <len>`
  also matches zero padding, and a false match there can swallow the real
  line that follows. For FM7/8 a candidate counts only when (a) a line
  header with a non-zero mask sits right before it, (b) the flags byte has
  no 0x80 bit, and (c) the bytes before the header are empty (the line
  follows the previous line directly), end in a segment header, or end in
  a table-cell header. The search must not consume bytes, so rejected
  candidates can't hide real ones.
- **Line headers can omit the 0x10 measure** (masks 0x01 and 0x41 seen),
  so a header without a baseline is still a header.
- **Object type 0x03** comes before both body segments and table cells.
  Segment and cell headers look like FM10's; the cell header decides.
- **Paragraph format block is one byte shorter**: 14 bytes, ending in three
  zero bytes instead of four. Font, tabs and name follow as in FM10. In set
  C the guessed tags match the PDF except a bulleted paragraph, whose format
  shares its default font with Body.
- **Inline font changes use `1b 00 HH LL 1b`**, not `1b 02 70 XX 1b`. In
  set C three values appear: one around a manually bolded word, one around
  an emphasized word, and one that seems to mean "back to the paragraph
  font" (it also brackets cross-reference text). How these values map to
  fonts or character formats is unknown; the planned one-change variants
  should settle it. They are dropped for now, so FM7 output has no
  character formatting.
- **Variables and cross-references** are stored with their resolved text in
  the line, bracketed by `1c 03 c0 XX 1c` markers: one pair of values
  around variable text, another pair around cross-reference text. The
  cross-reference source string (`<id>: <tag>: <text>`) names the target's
  paragraph tag, which agrees with the tag guessed from fonts.
- Text is FrameRoman (decoded as mac_roman): curly quotes decode correctly.

## Differences between versions

| Version | Line prefix | Text | Notes |
| --- | --- | --- | --- |
| 12.0 | `40 01` | UTF-8 | sample A |
| 10.0 | `40 01` | UTF-8 | set B; reading order tested |
| 9.0H | `40 00` | UTF-8 | set B; books and text parse (templates only) |
| 7.0H | `00 00` | FrameRoman | sets B and C; text, formats and tag guesses work (set C) |
| 6, 8, 11 | not seen | | |

## Next steps

1. **Paragraph-to-format link.** Fastest route: a tiny document saved
   twice, identical except one paragraph's tag (for example Body changed to
   Heading1); `fmexplore.py diff` then shows where the reference lives.
   Similar pairs would settle character format names (one word given a
   character tag), variable references, and table anchors.
2. Font index to character format name.
3. Table position in the body text, then table conversion.
4. Remaining reading-order gaps: missed segment headers, duplicates.
5. Variable references and the `1b 00` / `1c 00` escape forms.
6. FM7 inline font values (`1b 00 HH LL`) and the `1c 03` marker values,
   from the set C variants.
