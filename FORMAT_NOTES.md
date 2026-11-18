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
| C | controlled reference: one small document made by Jon, with its PDF | 7.0H (saved by FM 7.0) |
| K | four newsletter issues with PDFs (the PDFs made by FrameMaker 7.0 from these files); text read by fm2md/fm4.py | 4.0K |
| J | one book (12 documents) of a scripting-language reference, with the Word document the book was made from (not FrameMaker output; no PDF) | 9.0H |
| I | one structured (XML-based) book: an API reference built from Doxygen XML (10 documents), with the book's PDF, plus the EDD, read/write rules and templates | 8.0H |
| G | one book (52 documents) of a product manual, no PDF | 8.0H |
| E | 3 more books (two product guides and release notes) with their PDFs, the shared chapters, and the 9.0H templates | documents: mostly 10.0, the templates 9.0H, a few 7.0H |
| F | one fiction anthology (a book of 56 documents: stories, story covers, front and back matter) with its PDF | 7.0H |
| H | about 30 books of developer guides and API references, with XHTML output (an older text version) for some books; no PDF or MIF; several use conditional text | 7.0H |
| L | 11 controlled FM 7.2 test files (k01 to k11: conditional text, character formats, frame and image, footnotes, tables, cross-references, markers, lists, special characters, paragraph overrides, a long flow), made in FM 7.2 from MIFs written for the project, each with the input MIF and a PDF | 7.0H (saved by FM 7.2) |
| M | one short document with the MIF and an RTF export (Mif2Go) saved from it; uses conditional text (one condition shown, one hidden) | 8.0H (MIF from FM 8.0p277) |
| N | three chapters of a medical-topic manual (FrameMaker 2017), each with its PDF | 14.0 |
| O | FrameMaker course exercises: a book of 20 exercise files with its PDF, and a German book (environment topics, 9 documents, one PDF, a text export), a Word import with its PDF and an HTML export | 7.0H |
| P | the same 11 test files (k01 to k11) opened in FM 10 and saved as Document 10.0, each with a PDF (the `.mif` in the set is the 7.0 input, not a 10.0 save) | 10.0 (saved by FM 10) |
| Q | 18 generated test files (c00 to c17) built from scratch to isolate character formats and conditions (0 to 3 and 150 character formats, catalog and text order swapped, overrides, partial formats, conditions shown and hidden, two conditions on one run, conditions on character formats, 12 conditions), opened in FM 10 by a script and saved as Document 10.0 with the MIF 10.0 FrameMaker wrote back and a PDF; c04 and c14 also reopened and saved again | 10.0 (saved by FM 10.0.2) |
| D | controlled variants: a three-paragraph base and 13 one-change copies (heading, bullet, emphasis, bold, moved, added, long, table, frame, variable, variable changed, cross-reference, text inset), a book and the inset source, each with the MIF and PDF FrameMaker saved alongside | 7.0H (saved by FM 7.2) |

Set B includes the same chapter as sample A saved in 10.0, which makes
10.0 vs 12.0 comparisons possible. No samples yet from 6, 11 or 13.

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
- **Compact integers:** one byte below 0x80; otherwise two bytes. There
  are two two-byte forms:
  - Object IDs, links and sequence numbers: `((b0 & 0x3f) << 8) | b1`.
    Seen up to about 0x900. Reading these the other way breaks reading
    order on set B (one book drops from 1420 to 1386 paragraphs in order),
    so this form stands for them.
  - Paragraph IDs (line header field 0x01) and format slots:
    `10xxxxxx 0yyyyyyy`, value `0x80 + (x << 7 | y)`; the second byte never
    has its high bit set (`read_index`). Read the first way, IDs seem to
    skip every value whose low byte is 0x80 or more, and agree with it only
    from 0x100 to 0x17f. Checked on set B's one long FM7 file: its
    paragraph table lines up with the fonts and the tags make sense only
    under this reading. Set B's FM10 files agree too (paragraph format
    fonts match line fonts far more often).
  - Values that need more bytes not seen yet.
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

- `P1 P2` is `40 01` in 10.0 and 12.0, `40 00` in 8.0 and 9.0 (and in some
  10.0 files), and `00 00` in 7.0. FM8 files follow the FM9 layout
  throughout (set G).
- `<len>` is a compact index: one byte up to 127, else two bytes
  (`10xxxxxx 0yyyyyyy`, 0x80 + (x << 7 | y)). Lines with many escapes pass
  127 bytes; reading one byte cut them short and lost the next line.
- Binary data elsewhere in the file can look like a line record. A
  candidate whose text holds a NUL byte (outside escapes) is not a line, in
  every version.
  FM 14 (set N) writes most lines `40 01 02 ...` but some, among them
  each chapter's first page, `40 00 00 ...`, the 9.0 form. Files whose
  prefix is `40 01` also accept `40 00` lines, checked as strictly as FM7
  ones (a line header right before it, no bytes below 0x08 but `06` in the
  text) and searched for without consuming bytes: `40 00` also occurs in
  FM 10 binary data, where a false match there hid the real line that
  overlapped it. Over the 498 older samples this adds text in 21 files
  (cover pages, variable tables, a roadmap) and loses none; set N gets its
  first pages back.
  `P2` can also have bit `0x10` set (`40 11`); generated TOC entries all
  do. Missing that form dropped every line of a generated list.
  `P2` can also have bit `0x80` set, in every version (`00 80` in FM7,
  `40 80` in FM8, `40 81` in FM 10 and 12, also with `0x10`). Most such
  lines are long (over 127 bytes) or hold a hypertext link; what the bit
  means is not known. Missing that form dropped those lines: table
  heading rows, URLs, the last paragraph of a story, and in set I most
  function signatures. Allowing it changed output in 43 of 486 sample
  files, each by adding text (some table rows gain their cells), and set
  D still matches its MIF.
- `flags-hi` is usually `02`; `00`, `20`, `22`, `40` and `42` also occur.
  FM7 also sets bit `0x04` (`06`, `46` seen, set O): such lines were
  dropped, and with them the lines after them, until a clean line header
  came. FM 8 binary data matches `04`/`06` forms too (set G: garbage cells),
  so they are accepted for FM7 (prefix `00 00`) only.
  FM7 also has `10` (and so `12`) on lines that hold a footnote reference
  (set L, k04).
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
| `11` | hard space (MIF `HardSpace`, k09); written as U+00A0. Runs of them indent code lines |
| `08` | tab (set P: MIF `Tab`; FM 7.2 and FM 10 alike) |
| `09` | forced line break (MIF `HardReturn`, set L and P k09); written as a Markdown hard break. It was read as a tab before. |
| `04` | discretionary hyphen (MIF `DiscHyphen`, k09); dropped |
| `06` | hyphen where FrameMaker broke a word at a line end (1,140 such lines in the samples, all at the line end); dropped there. MIF `SoftHyphen` in mid-line (k09) is stored the same way; with text after it in the line it is written as U+00AD |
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
| `1c 02 c0 XX 1c` | ~3,200 | anchor: marker, table anchor, or one end of a variable or cross-reference |
| `1c 00 XX YY 1c` | ~1,300 | object reference, for example each generated TOC entry's hypertext link |
| `1c 03 c0 XX 1c`, `1c 04 b0 XX 1c` | ~1,200 | not decoded |

Longer runs between two `1c` bytes are payload bytes, not escapes.

**The anchor code is the file's own (set P).** Every anchor in a file uses
one code: `1c <k> <b1> <b2> 1c` with `k` 1 to 4 and the high nibble of
`b1` varying (`02 c0` in most FM 10 files, `02 b0`, `04 90`, `02 70`,
`01 a0` in the k files; `03 e0`, `01 90` in FM 7.2). `(b1 & 0x0f) << 8 | b2`
is the anchored object's ID. Font escapes vary the same way.

## Reading order

Paragraphs are not stored in reading order, but they are stored in
**segments**, and each segment carries a sequence number.

- A segment starts with a header just before its first line record:

  ```
  <p> <p> <link1> <link2> <frame> <seq> 01 <kind> <list> <list> <list>
  ```

  All compact integers. `<p> <p>` is one value twice, usually `00 00`.
  Each `<list>` is a count followed by that many integers; all three are
  often empty, which gives the short tails seen first (`01 05 00 00 00`).
  `<kind>` is `00` for ordinary text and `05` for one-paragraph pieces such
  as headings.
- `<frame>` is shared by the segments on one page (probably the text frame);
  `<seq>` numbers the segments of the main flow 1, 2, 3, … in reading order.
- **The text-frame record's class number is the file's own (set P).** The
  record before a segment header is `<4-byte ID> 00 <class> <int> 00 00
  00 00 00`. In most small FM 10 files every text frame (master pages
  included) has class 02, but k03 (which also holds an imported image)
  has 03, and larger files use 0x11, 0x09, 0x12 and others. So the class
  most text frames share is taken as the text-frame class, and those
  segments are treated like 0x02 ones (main flow, but a one-segment flow
  numbered 1 is kept only when it is the largest). Before this, k03's
  one-page body (class 03) was dropped and the output was empty; across
  the older samples it also brings back the text of the variable files
  in sets B and E (files holding only variable tables and a note) and a licence page, and
  drops master-page headers that covers printed (20 files change).
- **`<seq>` wraps: after 127 comes 1 again.** A long chapter reuses the
  numbers several times, so sorting by `seq` interleaves its parts. The
  converter walks the numbers instead and uses `<frame>` to choose between
  segments with the same number: a frame's segments are consecutive, and
  the next frame starts where the last one stopped (`flow_chains`).
- **Numbers can be missing.** A table's rows take segment numbers too, and
  a page filled by a table has a segment with no text lines, so the walk
  tolerates gaps (up to 30 when it moves to another frame).
- **The end of a header can look like a line header.** The integer lists,
  and a cell header's row and column bytes, can parse as line-header
  fields (row 0x1F reads as a mask). When several line-header lengths
  parse, the one that leaves a segment or cell header before it wins.
- Lines inside a segment are already in order.
- **The line prefix follows the file, not the signature.** One 10.0 file in
  set B uses the 9.0 prefix `40 00` throughout; `line_prefix` counts both
  and takes the common one.
- **Table cells** have, instead of a sequence number, a cell header
  `05 10|14 <chunk> <int> 00 <row> <column>` right before the first line.
  The object type before a cell varies (0x06, 0x07, 0x08, 0x12 seen), so
  the cell header alone identifies a cell. See Tables.
- Reference-page tables (for example FrameMaker's HTML mapping table) are
  stored as cells too.
- A file with a single short flow can have a text frame with another object
  type; when no segment passes the main-flow test, any segment with a
  sequence number is used.
- **Object type 0x02 can hold a chapter's first text frame** (FM 9 and
  12, set J and others; seq 1, with the rest of the flow under 0x11). The
  same type holds master- and reference-page frames: running headers,
  footers, TOC and index specifications. Those are one-segment flows
  numbered 1, and the walk tells them apart in three ways:
  - a segment whose last line ends in `0b` (end of flow) is not followed
    by another one, so a header can't take the body's place at seq 1;
  - a one-segment 0x02 flow is kept only when it is the main flow;
  - a one-segment flow holding building blocks (`<$`) is ranked below
    the others, as it is a reference page.
  The change touches 181 of 498 sample files, mostly by bringing back a
  first page (the body had started at seq 2) or a generated TOC that a
  reference page had replaced. Against the PDFs (sets B, E, F, I): 6,300 more characters
  found, 1,200 fewer not in the PDF, adjacent paragraphs in order 88.0%
  instead of 87.7%. The same rule fixes set I's missing first section.

Results with `tools/fmflow.py eval` against PDF text, set B, 10.0 files
(9 books):

| Date | Checked | In order | Misplaced | Not in PDF |
| --- | --- | --- | --- | --- |
| 2026-11-14, first pass | 4,564 | 84% | 12% | 4% |
| 2026-11-14, second pass | 4,055 | 92.7% | 6.5% | 0.9% |
| 2026-11-14, third pass | 4,178 | 99.1% | 0.1% | 0.7% |

The second pass checks fewer paragraphs because table-cell text no longer
leaks into the main flow. The third pass adds the wrapped sequence numbers,
the general header tail and the header/line-header ambiguity. It also
changes the scorer: text that occurs more than once in the PDF (code lines,
repeated headings) is matched to the first occurrence after the previous
paragraph, not the first in the book. Most of the earlier "misplaced"
count was that scoring artifact.

Known gaps:

- A few segments' headers are still missed (15 of about 2,000 body
  segments in set B).
- A few paragraphs appear twice (probably hidden conditional text or
  leftover copies); conditions are not decoded yet.
- Some chapters were edited after their PDF was made, so a few "not in PDF"
  paragraphs are real text, not errors.
- 9.0 files parse (templates only, no PDF to check against).

## Tables

Checked on set B (10.0) and set C (7.0).

- **Row records.** Each table row is a record:

  ```
  01 <group> <prev row> <next row> <chunk> 00 00 00 <b> <b> 00 <body> <n> 00
     then n cell entries:  <type> <cell ID> <row> <rowspan> 00 <hidden> <column> <colspan>
  ```

  `<group>` numbers the table within the document. `<chunk>` is the piece
  of the table on one page, the same number as in the cell headers; a
  table that crosses a page break has several chunks but one group.
  `<body>` is 0 for heading rows and 1 for body rows. `<type>` is 1 to 3.
  `<hidden>` is 1 for a cell covered by a neighbour that spans rows or
  columns. Row order comes from the prev/next links, not from storage
  order or row numbers.
- **Row numbers and cell IDs are not unique in a document.** Rows are
  keyed by (group, row); a cell's text by (chunk, row, column). Small
  values are sometimes written in the two-byte integer form (`80 54`).
- **Title row.** A first heading row with one visible cell across the
  whole table is the table's title (FM7 set C; reference-page tables in
  set B). It is written as a bold line before the table.
- **Where a table sits (FM9+).** A body segment's header names rows of the
  tables anchored in it: its first link and its lists hold the IDs of the
  rows' first cells. The converter puts such a table after the paragraph
  in that segment that holds an anchor (`1c 02 c0 XX 1c`), or at the end
  of the segment. Because IDs repeat, a hit counts only if the ID belongs
  to one table, is a table's first row, or a second row of the same table
  is named too. This places 129 of 164 non-reference tables in set B.
- **Table records and anchors (FM 9+, set P).** Each table has a record
  `<class> <table ID> <first row> <last row> 02 <columns> 00 00 00 00 00 00`
  (class a number of the file's own: 04, 05, 0x15, 0x21 seen). It counts
  when exactly one row group's chain starts and ends with those rows
  (1,920 of 1,986 tables in the samples). An anchor whose ID is a table ID
  is where the table sits: k05's two tables, which no segment header
  names, are anchored `1c 02 b0 08 1c` and `1c 02 b0 09 1c`. IDs are not
  one space for all objects, though: in an FM 8 file a cross-reference
  anchor has ID 512 and so does a table. So the converter uses an anchor
  only in FM 9 and later, only when it stands alone (cross-references and
  variables are anchored at both ends with consecutive IDs), and never
  against a segment header that names the table elsewhere. Checked on the
  older FM 9+ samples: of anchors that a segment header also places, 324
  agree and 2 disagree. 73 more tables (284 to 211 placement notes) are
  now placed, after the paragraph that holds the anchor. FM 7 files are
  left as they were: variable anchors there share IDs with tables.
- **Tables no segment names** (35 in set B, 18 of them in one
  release-notes file) are written at the end of the document after a
  comment, so their content is kept. FrameMaker's own reference-page
  tables are recognised by their standard titles and dropped. What links
  an anchor's number `XX` to its table is still unknown in FM10.
- **FM7 (set C, one sample):** segment headers list nothing, but the
  anchor's number equals the table's group number **(hypothesis)**.
- Tables anchored in small side flows (reference pages) are left out.

## Variables

- **Definitions.** User variables are records `00 01 00 <name> <definition>`
  (both length-prefixed) in the string tables near the start of the file.
  System variables are `00 01 <id> 00 <definition>` and cross-reference
  formats `00 02 00 <name> <definition>`. A definition can contain
  character-format building blocks (`<Emphasis>`, `<Default ¶ Font>`) and
  system building blocks (`<$curpagenum>`).
- **Use in text.** The line holds the variable's resolved text between two
  anchors (`1c 02 c0 XX 1c` in FM10, `1c 03 c0 XX 1c` in FM7).
  Cross-references are stored the same way, with their resolved text. So
  plain conversion already yields resolved variables and cross-references.
- **Stale values.** Set B's build scripts import definitions from shared
  variable files before printing. `convert --variables FILE.fm` does the
  same: a span between two neighbouring anchors whose text equals this
  document's definition of exactly one user variable is replaced by the
  shared file's definition. The match is by text because the link from an
  anchor to its variable is not decoded.

## Footnotes

Set L and set P (k04), FM 7.2 and FM 10 alike: a footnote's text is a small
segment with header `01 10 <frame> <anchor ID> 00 <n> 00` (`n` counts the
footnotes from 0) instead of a segment header, and its lines have flags
`65`. The reference in the text is an anchor with the same ID. The
converter reads these segments (keeping them out of the main flow), puts a
Markdown footnote reference `[^n]` at the anchor and the text at the end of
the file. Before this the footnote lines weren't read at all. Footnotes in
table cells aren't attached yet.

## Document properties

Two structures hold File > File Info and the document dates.

- **XMP packet.** Every FM 7 to 12 sample (498 files) has one
  `<?xpacket begin ... <?xpacket end='w'?>` packet, padded with spaces,
  in the tail of the file. It is the same packet MIF writes as hex in
  `<DocFileInfo>` (checked on set L and set M). FM 7 to 9 write
  `<x:xapmeta>` with the dates as `xap:CreateDate`, `xap:ModifyDate` and
  `xap:MetadataDate` attributes; FM 10 and 12 write `<x:xmpmeta>` with
  `xmp:` elements (same namespace URI, `http://ns.adobe.com/xap/1.0/`).
  `pdf:CreatorTool` is always there. Once File Info is filled in, a Dublin
  Core description follows: `dc:title` (rdf:Alt), `dc:creator` (rdf:Seq),
  `dc:description` (Subject, rdf:Alt), `dc:rights` (Copyright, rdf:Alt).
  13 samples (FM 8 and 9) have Author; one has Title, Subject and Copyright
  too. Keywords would be `pdf:Keywords`; no sample has them.
- **Key/value record** (MIF's `<PDFDocInfo>`). Near the start of the
  file, 249 to 257 bytes in on the samples that have one:
  `00 00 00 00 <count> (<len> <key> <len> <value>)... 00`, with compact
  integer lengths and the keys as File Info names them (`Author`, `Title`,
  `Subject`, `Copyright`, and custom keys). Values were UTF-8 in FM 8 and 9;
  FM 7 is read as FrameRoman (not seen filled). When File Info is empty
  the count is 0. It agreed with the XMP packet on all 13 samples. The
  same shape occurs elsewhere (a TOC file has element names in it 666
  bytes in), so only a record in the first 600 bytes counts.
- FM 10 and later write the XMP year as years since 1900
  (`0117-03-18T13:36:53-04:00` in set N, `0099` and `0114` in set B): all
  134 FM 10 and 12 samples and all 3 FM 14 ones do, no FM 7 to 9 sample
  does. A year below 1000 gets 1900 added. (PR 18 wrote these years as
  stored; the fix came with set N.)
- The dates change on every save, so a .fm file and a MIF saved from it
  at another time differ there (set L, set M).

## Embedded images

`=TIFF\n#%v <4-byte big-endian length> <data>\n=EndInset` (also `=PNG`;
`=FrameVector` is skipped). `convert --images` saves them, without
duplicates. Which anchored frame an image belongs to, and where that frame
is anchored, is not decoded, so the Markdown only notes how many were saved.

## Text insets

A title page in set B imports a shared file by path. Its main flow holds
all 20 long paragraphs of that file, in order, so plain conversion already
flattens the inset from the stored copy. See "Text inset records" for
the record and `--refresh-insets`.

## Paragraph and character formats

- Format records share a common block:
  `06 <weight> <angle> 00 <b4> <b5> 00 00|01 00 00 0x 00 00 00 00`.
  Weights besides 05, 06 and 09 occur (0a and 0c in display faces), and
  bytes 4 and 5 are not always zero (header and footer formats in set F).
  Missing any record shifts every later format ID, so the match is kept
  loose.
- A **paragraph format record** continues with: the default font index
  (compact integer; sometimes absent, see below), a tab-stop count, the tab
  stops, then the length-prefixed format name, the next-paragraph tag,
  numbering string and other properties. Each tab stop is a measurement,
  a type byte, a leader flag, a leader character and a length-prefixed
  string. `fm2md/fmtext.py` (`paragraph_formats`) parses this far.
  Counts of 39 and 45 tab stops occur (set H); a count byte of 0x80 or
  more is taken as not a count.
- The font field is missing from some records, and the common block reads
  the same with or without it, so the presence flag is somewhere not yet
  found. The parser tries both readings and keeps the one that ends in a
  printable name.
- Names repeat: see "Catalog and overrides" below.
- **FM 7 and 8: paragraph to format (solved, set D).** Implemented in
  `fm2md/catalog.py`; checked against the MIF of every set D file, with no
  mismatches.
  - The **paragraph table** has one entry per paragraph:
    `00 <unique ID: 3 bytes> [80] <type> <flag> <slot> <b1> <n> <n bytes>
    <length-prefixed string> <b3>`. The unique ID is the MIF `<Unique>`;
    the slot is a compact integer. Types 04, 44, 1c and 06 seen.
  - A line's paragraph ID (line header field 0x01) is the 1-based position
    of its entry. Entries come in blocks; a 1 to 4 byte block header between
    blocks ends in the number of IDs to skip.
  - The **slot** is a paragraph format ID. Format records are stored in ID
    order with gaps: after a record's name come two bytes, five
    length-prefixed strings (text above and below, numbering, next tag,
    run-in punctuation), an optional `<x> <skip>` pair, five measures
    (indents and spacing), then a fixed property block
    (`80 40 00 80 80 00 00 00 80 19 99`). The next record's ID is this
    one's plus 1 plus skip. Table formats agree: each column stores
    `48 <heading slot> <body slot> <footing slot>`, and the table title's
    slot follows `03`.
  - The format the slot names gives the exact tag and the paragraph's own
    font (used as the base when naming character runs).
- **FM 9, 10 and 12: paragraph to format (solved, sets A, B and E).** The
  same scheme as FM7; only the record tails and the table entries differ.
  - Paragraph IDs and slots are compact *indexes* (second byte 7-bit,
    `fmtext.read_index`), not the 8-bit form used for object IDs.
  - Paragraph table entries: the unique ID's high byte varies within one
    table (0x08 and 0x19 both seen), types 0c, 1c and 1e occur as well as
    04, and b1 can be the two-byte `80 xx`. A table may start with a type
    other than 04, so the reader steps back from the first 04 entry it finds.
  - FM9 format records use the 14-byte FM7 block; FM10 and 12 add a zero
    byte. The reader takes whichever layout finds more records.
  - Record tail: one byte and six length-prefixed strings (FM7: two bytes
    and five), the optional `<x> <skip>` pair, then in FM10 and 12 seven
    measures, a byte, a measure and a byte, ending exactly at the property
    block. FM 12 has one more byte before the pair. FM9 follows the FM7
    measure rule.
  - Checked against the PDFs (bullets, numbered steps and headings), and
    the FM10 and FM12 copies of the same chapter agree on every paragraph.
    Across the samples 98% of FM 9 to 12 paragraphs get an exact tag; the
    rest (mostly covers, and one chapter whose table stops early) keep the
    font guess.
  - FM 8 uses the FM7 tail rule. Set M's tags match its MIF (17 of 17
    paragraphs with text in both). In set G (over 128 formats, two-byte
    slots) the slots don't line up with the numbering, so FM 8 tags are
    used only when the formats' default fonts match the fonts the text
    is set in, for at least 60% of non-empty paragraphs
    (`catalog.FM8_MIN_AGREEMENT`). Across the 41 FM 8 samples with a table,
    the misaligned files agree on 15% or fewer and the others on 89% or
    more; set M, set I and a few small files pass, set G keeps the font
    guess.
  - The cross-reference strings `<id>: <tag>: <text>` are not a reliable
    check: mini-TOC entries share their heading's text.
- **Provisional tag guess (fallback):** for paragraphs without a table
  entry or format ID, the converter matches a
  paragraph's main font (the font covering most of its text) against the
  formats' default fonts. Names starting `Mapping Table` (reference pages)
  and `Cell` or `Table` are set aside when another candidate exists; ties
  go to the name with the most records. On set B this finds headings
  reliably where the heading font is unique, but cannot tell body text
  from list items that share a font. `fm2md tags` shows each guess and the
  other candidates.
- **Superscript and subscript (set L k02, FM 7.2):** after a font
  record's lead come `00 00 <position> <underline> 01 00`: position 01 is
  superscript (k02's "india" override; 02 for subscript is a hypothesis,
  since no sample has one),
  and the underline override has 01 in the next byte. FM 10 records (k02
  saved in FM 10) hold the same two bytes in the same place.
- **Font records (FM 7 and 8, set D):** after the character catalog comes
  one record per font in use, starting
  `00 01 <family> <n> (81 00 | 00) 06 <weight> <angle>`. Weight 06 is
  regular and 09 bold; angle 01 is regular and 05 italic. A record made for
  a named character format holds its name a few bytes later; a manual
  override has none. A **font index** (line header field 0x02, and the
  inline escapes) is the record's position in the list plus 3. Checked on
  set C (emphasis 12, bold 14, body 13) and set D (emphasis 8).
- **Font records (FM 9 and later; set Q, checked on every run of c00 to
  c17 and k01 to k11 against the MIF 10 saves):** the list follows the
  paragraph formats. Records are
  `00 <family> <variant> [81] 00 06 <weight> <angle>` (family and variant
  compact integers), then `<catalog 00|01> <three property flags>
  <01|00> 00 <condition set> <01|00> 00 00`, a length-prefixed string
  (`<None>` and nine more bytes in conditional fonts, else empty), the
  length-prefixed character tag, an optional `<x> <skip>` pair, the size
  and `00 00 00`. The list's last record has `00 06 00 01` where the size
  would be. **Font indexes start at 1 and go up by one per record, plus
  the skip of a record that has the pair**: FrameMaker leaves a gap for a
  font it made and dropped while the file was open (c16: `CfBravo` applied
  and then made conditional at once leaves index 9 unused, and the record
  before it carries `08 01`), the same `<x> <skip>` rule as the paragraph
  format numbering. The gaps survive reopening and saving (c04, c14). The
  character catalog records come first (indexes 1 to n, marked by the
  first byte after the angle), then the fonts in use, in the order they
  were made. Text never points at a catalog record. The earlier reading
  ("numbered from 3, some indexes left out") came from a lead pattern
  that missed records with the property flags or a `80`-prefixed family.
  Real documents (sets B, E, J) have records with more fields (measures
  after the flags, colours after the size) that `catalog.font_records9`
  doesn't parse yet; since one unread record shifts every later index,
  the list is used only when every record parses up to the last one, and
  otherwise runs keep `font-XX`.
- **Character formats:** a font change is `1b <code> XX 1b` (font index
  XX), where the two code bytes differ from file to file: `02 70` in most
  FM 10 files, `03 e0`, `01 90`, `02 a0`, `04 80` and about 40 others,
  always a first byte of 1 to 4 and a second ending in 0 (for fonts past
  255 the second byte's low bits carry the high bits: `04 f1 01` is font
  257, set Q's c12). Across all 513
  samples a file uses only one code, so any such code is read as a font
  change (before set L only three were known, so FM8 and FM 7.2 files lost
  their character runs). FM7 also uses `1b 00 09 XX 1b`
  (font index XX - 0xc4). For FM 9 and later the converter names runs
  from the font list when it parses completely, and `font-XX` otherwise. For FM 7 and 8 the converter names a run after
  its font record: the character format name, or Bold, Italic or
  BoldItalic for an unnamed override (only what differs from the
  paragraph's own font counts).
- **Font numbering in files FM 7.2 made from MIF (set L).** The list
  starts with the character catalog records (lead `00 00 <family> 00`),
  then the fonts in use (`00 01 <family> <n>`), but the numbering puts the
  catalog after the fonts that existed when FrameMaker read the catalog:
  in k01 and k02, the first 13 fonts in use are 3 to 15, the two catalog
  records 16 and 17, and the rest 18 on. Paragraph formats point at the
  catalog numbers too (17), but no line of text does, so the reader puts
  the catalog at the last place where none of its numbers is a text font.
  Checked on k02 (named Emphasis, bold, italic, bold italic and Emphasis
  plus bold all correct); sets C and D have no catalog records in the
  list and are unchanged.
- Numbering stops at the first record whose tail doesn't parse, since
  every later ID depends on it; paragraphs in later formats keep the font
  guess. Set B's four FM7 files each have 3 to 7 such records (some are
  false records found inside other format data), set C and D none.
- Tables whose cells all use `Mapping Table` formats are FrameMaker's
  reference-page HTML mapping tables and are left out. A paragraph outside
  them that resolves to a `Mapping Table` format is not trusted and keeps
  the font guess.

## Catalog and overrides

Set F (FM7) shows the same split: every paragraph in its 56 files points at
an in-use record, and each tag a story uses appears twice, once with a
font index and once without.

FrameMaker stores the catalog in the document; it does not rebuild it on
open. Every format record, paragraph or character, is one of two kinds:

- **Catalog records** carry no font index: the field is absent and the
  tab count follows the common block directly. In a paragraph list they form one run, in the template's order,
  and a chapter built from the shared template has the same 60 of them.
  These are what the Paragraph Catalog shows.
- **In-use records** carry a font index. FrameMaker writes one for each
  distinct set of properties that paragraphs actually have. Paragraphs
  point at these, never at the catalog (99.8% of the 91,000 paragraphs in
  sets A to E; the rest are on covers).

So an override is not stored on the paragraph. It is a second in-use
record under the same tag name with different properties. Sample A's
chapter has four `Body` records: the catalog one, an in-use one matching
it, and two in-use ones with a different font family (one of them also with
different spacing) that some paragraphs point at. A tag can also survive
without a catalog record: `Mapping Table Cell` has 10 in-use records and no catalog entry.
Most FM10 chapters have 6 to 15 tag names with more than one in-use
record. Which bytes of a record are properties, and which are links, is
not yet worked out, so the converter cannot yet say what an override
changed; a one-change pair (one Body paragraph given a different space
above) would show it.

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

## Cross-reference sources

Cross-reference sources are stored as strings `<id>: <tag>: <text>`, which
already contain the target paragraph's tag and text. Cross-file references
store the target file's path (`<c>` form). The resolved text sits in the
line (see Variables).

## Anchor table and cross-references (set L k06, checked on all samples)

- **Anchor table.** Right after the string `3.0a` near the start of the
  file (two bytes later: `00 00` in FM 7, `02 00` or `00 00` in FM 10) is
  a header `00 <3 bytes> <count> 00` and then `count` entries
  `00 <3 bytes> <type> <n>`, type and n compact integers. Some entries
  (variables, frames) carry two more bytes after n, which start with a
  non-zero byte. An inline anchor `1c <k> <b1> <b2> 1c` points at entry
  number `(b1 & 0x0f) << 8 | b2`, the header being 0. Types seen: `02`
  marker, `03` and `04` the start and end of a cross-reference (or of a
  text inset's stored copy), `06` footnote, `08` variable (FM 7 and 8
  tables too), `01` anchored frame. For a cross-reference, n is its
  number; the start and end anchors have the same n. In k06 (FM 7.2 and
  10) entries 8 and 9 are the two cross-reference markers, 10/11 and 12/13
  the two cross-references.
- **Cross-reference records:** `<8 bytes> <n> <x> 00 00 02 00 <length>
  <source text> 00`, the source text being the target marker's
  `<id>: <tag>: <text>`; n matches the anchor table (not record order:
  a set E chapter lists 01, 05, 07, 0f, 06, 02). The 8 bytes are zero for some
  cross-file references. Some FM 7 files (set H) keep records
  `<n> <x> 00 01 00` with no source text, so their targets aren't known.
- **Target markers** (MIF `Cross-Ref`, type 9): `<anchor ID> 0a 00
  <length> <id>: <tag>: <text> 00`, in the marker list after the anchor
  table; the anchor ID is the inline anchor in the target paragraph.
- **Check:** over all samples, 5,426 cross-references whose source is
  found point at a marker in the same file and 1 at a marker in another
  file of the folder; 10 point at nothing (stale or deleted targets).
  Stale text is common: in a set E release-notes chapter, cross-reference
  1's stored text is the heading's current wording while its source still
  holds the heading's old wording, so a target is matched by the whole
  source string, never by the text.
- **Past the table.** Many FM 7 to 10 files use anchor numbers past the
  table's end (a set H chapter: 52 entries, anchors up to 102), with nothing
  found yet that describes them. The converter treats two such anchors
  around text ending in a page number as a cross-reference with an unknown
  target.

## Text inset records (sets B and D)

`00 01 <x> 04 02 <length> <path> 00`, the path in `<u><c>dir<c>file.fm`
form, near the start of the file. In set D's 13-inset (FM 7) the stored
copy runs from an anchor of type `03` (n 1) in the paragraph that holds
the inset to a type `04` anchor (n 1) at the start of the next paragraph,
so an inset is a `03`/`04` pair in different paragraphs. Set B's FM 10
title pages have the records and a `03`/`04` pair in the anchor table,
but neither anchor is in the text read, and the source file isn't among
the samples. `--refresh-insets` replaces the stored copy with the source
file's text; the inset's first paragraph joins the paragraph that holds
the inset, as FrameMaker shows it.

## Run-in heads (set L k08)

The first line of the paragraph after a run-in head has line flag 0x80
(`e0` where a normal one-line paragraph has `60`), in FM 7.2 and 10 alike.
Over all samples, 161 paragraph-starting lines have it; the ones with
text follow run-in heads (set O, and procedure heads in set G). The run-in punctuation is a format
property (MIF `PgfRunInDefaultPunct`) that isn't decoded.

## FM7 (7.0H) layout

Checked against set C. The structures are the FM10 ones with these changes:

- **Line record prefix is `00 00`**, so `00 00 <flags-hi> <flags> <len>`
  also matches zero padding, and a false match there can swallow the real
  line that follows. For FM7/8 a candidate counts only when (a) a line
  header with a non-zero mask sits right before it, and (b) the bytes
  before the header are empty (the line
  follows the previous line directly), end in a segment header, or end in
  a table-cell header. The search must not consume bytes, so rejected
  candidates can't hide real ones. An earlier rule also rejected flags
  with the 0x80 bit, but real FM7 lines have it (the paragraph after a
  run-in head, set L k08), so it was dropped.
- **A continuation line can have no header at all.** When nothing changes
  from the line before (same paragraph, font and measures), the record
  follows the previous line directly with no mask byte. Such a line is
  accepted when the previous line didn't end its paragraph and the new one
  doesn't start one. Before this was known, every wrapped paragraph lost
  its later lines: set F and set B's FM7 files came out with about half
  their text (270,000 of 498,000 characters). Set D's long-paragraph
  variant shows it with a three-line paragraph.
- **Line headers can omit the 0x10 measure** (masks 0x01 and 0x41 seen),
  so a header without a baseline is still a header.
- **Object type 0x03** comes before both body segments and table cells.
  Segment and cell headers look like FM10's; the cell header decides.
- **Paragraph format block is one byte shorter**: 14 bytes, ending in three
  zero bytes instead of four. Font, tabs and name follow as in FM10. In set
  C the guessed tags match the PDF except a bulleted paragraph, whose format
  shares its default font with Body.
- **Inline font changes use `1b 00 09 XX 1b`**, not `1b 02 70 XX 1b`; the
  font index is XX - 0xc4 (see Font records). A line can also start in the
  character font through its header, as in set D's emphasis and bold
  variants.
- **Format data can look like a line record.** One false line in the table
  format catalog held NUL bytes; FM7/8 candidates whose text (escapes
  removed) holds a NUL are rejected.
- **Anchors** are `1c 03 c0 XX 1c`. In set D the anchored table's XX is
  its MIF table ID, and the anchored frame uses the same position. Around
  variable text, cross-reference text and the start of an inset the values
  08, 09 and 0a recur in every file, so there they look like kinds of
  marker rather than object numbers (hypothesis). The converter keeps the
  resolved text in all three cases, which matches the MIF: variable text
  inline, cross-reference text after the cross-reference marker, and the
  inset's first paragraph merged into the paragraph that holds the inset
  (the inset uses the enclosing paragraph's formatting).
- **Object type 0x01** holds a chapter's first text frame in some set H
  files (frame 601, segment 1, in documents with conditional text); it is
  main flow like 0x03. Before this was known those chapters lost their
  first page. In 4 of about 2,950 such segments it is the HIDDEN flow
  instead (see Conditional text), which is now dropped.
- **A second inline font escape, `1b 01 90 XX 1b`**, appears in set H
  files. Here XX is the font index itself, with no 0xc4 offset; the line
  headers that start in the same font carry the same index. Other escape
  kinds in those files (`01 10`, `01 30`, `02 30`, `02 60`, `03 b0`,
  `04 40`, `04 60`) are not decoded and are dropped.
- **Conditional text (set H).** The condition names are in the file
  (four in one book). Conditional runs use font indexes
  of their own, and font records there carry what looks like a condition
  byte (`06 w a 00 00 00 00 01 00 <03|05> ...`, hypothesis). Shown text
  in several conditions is output as it stands; hidden text is dropped
  (see "Conditional text").
- Text is FrameRoman (decoded as mac_roman): curly quotes decode correctly.

## Conditional text

Learned from set M (FM8, with its MIF) and set L's k01 (FM 7.2, made from a
MIF that says which words carry which condition):

- **Condition catalog.** Records follow one another, starting with
  FrameMaker's default condition, Comment:
  `<shown 00|01> <style> <color + 1> <?> <04 | 05> 00 <name length> <name>`,
  sometimes with two bytes between records. 05 marks FrameMaker's own
  conditions (FM8 track changes); `FM8_SYSTEM_HIDEELEMENT` has a record of
  another shape and is not read. FM 8 sorts the catalog by name; FM 7
  keeps creation order (`catalog.conditions`).
- **Which text is conditional.** Conditional text is set in a font of its
  own, and the font record carries the condition's number:
  `06 <weight> <angle> 00 00 00 00 01 00 <number> 01 ...` (0 for none). In
  FM 7 the number is the condition's catalog position counting Comment as
  0 (k01: ShowMe 1, HideMe 2). In FM 8 the numbers don't follow the sorted
  catalog (set M: 2 and 3 for the 4th and 5th records), so a name is used
  only when exactly one writer-made condition other than Comment has the
  right state; shown text whose condition can't be named is not marked.
  In set G the numbers run past the catalog, so FM 8 numbers are not
  trusted when any does (`catalog.font_conditions`).
- **Hidden text.** When a condition is hidden with Show/Hide, FrameMaker
  moves its text out of the flow into a text flow tagged `HIDDEN`, on a
  page of type HiddenPage. Where the text was, a conditional-text marker
  (MIF type 10, stored as type `0b`) holds `+<n>`; the hidden copy starts
  with `-<n>` and ends with `=<n>`. Marker records are
  `<ID> 0b 00 <length> <text> 00`. In the text, `1c <k> <b1> <b2> 1c` is
  a marker anchor; from FM 8 on, `(b1 & 0x0f) << 8 | b2` is the marker
  ID. FM7 anchors are `1c 01 1x yy 1c` and don't match the IDs that way,
  so FM7's hidden text can't be placed yet and goes at the end.
  Text whose condition is hidden in the catalog but that was never moved
  (k01: FrameMaker opened the MIF without applying Show/Hide, so the PDF
  shows it) stays in the flow; the converter still treats it as hidden.
- **Text-flow list**, one entry per flow:
  `02 06 <first frame> <last frame> 00 <flags> 00 <tag>`, frame IDs as
  compact integers (the numbers in segment headers), the tag
  length-prefixed. HIDDEN has flags `0x40` or `0x50`, the others `0x10`
  or `0x11` (`fmtext.text_flows`). The list also names a flow's first
  frame: set M's first page is a segment of object type 0x1b, which the
  reading order now takes because the flow list says it starts the flow
  whose last frame is main flow.
- **Output.** Conditional text becomes HTML comments. Shown text:
  `<!-- condition="Name" -->text<!-- /condition -->`, on lines of their
  own around whole paragraphs. Hidden text: `<!-- condition="Name" hidden: text -->`
  inline, or `<!-- condition="Name" hidden` ... `-->` around whole
  paragraphs, so it is kept but doesn't render. Neighbouring paragraphs
  with the same condition share one comment. `--` inside hidden text is
  written `&#45;&#45;` so it can't end the comment. When the condition's
  name isn't known the comment says just `condition`.
- 118 of 499 samples (FM 7 to 10) have a HIDDEN flow; across all samples
  151 outputs change, nearly all by gaining comments.
- Not decoded: text in two conditions at once in FM 7 and 8 (k01 has
  none), and the condition numbering in FM 8.
- **FM 10 (set Q).** Catalog records have one more `00` before the name
  length, and keep file (MIF) order. A conditional font's number is not
  a catalog position but a **condition set**: sets are numbered in the
  order the document first used each combination (c15: CondAlpha 1,
  CondMike 2, CondZulu 3, CondAlpha with CondZulu 4, while the catalog
  order is CondZulu, CondAlpha, CondMike). The set table follows the
  catalog: `00 <count> 00`, then per set four bytes (indicator style; the
  first is 01 when shown, 00 when hidden), a length (0x10) and one byte
  per catalog condition, 01 when the set includes it
  (`catalog.condition_sets`). Text in several conditions gets
  `condition="A,B"` and is hidden only when all of them are hidden.
  Hidden text is in the HIDDEN flow as in FM 8.

## FM4 (4.0K)

Set K only; `fm2md/fm4.py` reads the text. The signature line is the
same (`<MakerFile 4.0K>`), but the binary layout is a different family:

- **Fixed-width little-endian integers**, not compact integers. A line of
  text is one 22-byte header and its text:
  `<y> <ascent> <descent> <flags u16> <paragraph u16> <font u16> <u16> <length u16>`.
  y, ascent and descent are 16.16 fixed point, fraction first (`fc ff 92 00`
  is 146.99). The u16 before
  the length is not decoded (it varies like left-over bytes).
- **Flags** use the later versions' bits: 0x20 first line of a paragraph,
  0x40 last line; 0x06, 0x200, 0x400 and 0x8000 also occur. Lines of one
  paragraph share the paragraph number.
- **Font** is 0x800 plus the index that inline escapes use: `1b 08 XX 1b`
  switches to font XX mid-line (`1b 08 35 1b` back to the body font 0x835
  in set K). `06` ends a line broken inside a word (discretionary hyphen),
  `08` and `09` are tabs, `0a` ends a paragraph, `0b` a flow.
- **Format records** are about 140 bytes each, start `00 00 6d 07`, and hold
  the length-prefixed format name about 22 bytes in (catalog and in-use
  records, as in later versions). Nothing found yet links a line or
  paragraph number to one, so tags are guessed from text size.
- **Reading order**: storage order is reading order within a flow and mostly
  across flows (96% of adjacent paragraphs in set K). No segment numbering
  like FM 7+ was found; multi-column pages and side flows (letters in a
  newsletter's margin) are where storage and page order differ.
- Text is FrameRoman, like FM7, with lines stored one by one in storage
  order, so paragraphs would be rebuilt from line records as in later
  versions.
- False matches are rejected by range: y within 0 to 2000 points, ascent
  2 to 72, descent no larger than ascent, only known flag bits, a real
  paragraph number (not ffff), and no NUL byte in the text. With that, the
  reader covers 99.9% of the PDF lines in set K.
- Tables, anchored frames and variables in FM4 are not decoded.

## Differences between versions

| Version | Line prefix | Text | Notes |
| --- | --- | --- | --- |
| 14.0 | `40 01`, some lines `40 00` | UTF-8 | set N (FrameMaker 2017); text and tables; paragraph tags guessed (see Next steps) |
| 12.0 | `40 01` | UTF-8 | sample A; exact paragraph tags |
| 10.0 | `40 01`, some lines `40 00` | UTF-8 | sets B, E and P; reading order tested; exact paragraph tags; k09 in set P has its last lines in the `40 00` form, one holding a `04` (discretionary hyphen), which the strict check for that form rejected along with every line after it |
| 9.0H | `40 00` | UTF-8 | sets B, E (templates) and J; exact paragraph tags |
| 7.0H | `00 00` | FrameRoman | sets B, C, D, F and H; exact paragraph tags and character formats (sets C and D) |
| 8.0H | `40 00` | UTF-8 | sets G, I and M; text and tables; exact paragraph tags when checked (set M against its MIF), else guessed; font escape `1b 03 e0 XX 1b` |
| 4.0K | none (fixed-width LE records) | FrameRoman | set K; text only, separate reader (see FM4) |
| 6, 11, 13 | not seen | | |

## Next steps

1. **FM 14 paragraph tags (set N).** The format records' tails parse as
   FM 12's with two more bytes before the measures, and the first record
   is ID 3 (the low slots then agree with the text fonts: 24 of 25
   paragraphs), but the `<x> <skip>` pairs don't add up past the first
   few records: body text lands on a catalog record. Tags stay guessed
   from fonts until an FM 14 file with its MIF settles the numbering.
2. **Reference pages in the output.** Index and TOC set-up flows
   (`<$pagenum>`, `Level1IX`, the sort order string) and the master-page
   mapping table come out after the main text, in set N and in 25 older
   samples: their segments have the body object type (0x11), and the
   text-flow list doesn't name them. Telling reference pages from body
   pages needs the page records.
3. **Structured FM8 (set I).** Body segments there use FM7's object type
   0x03 (`0f 3b XX 00 03`), not 0x11; the converter now takes 0x03 in FM8
   before a segment header (elsewhere the pattern also matches inside
   text), and only when such segments outnumber 0x11 ones: set G has a
   few 0x03 segments too, and taking them spliced reference-page lists
   into the text. Text carries element boundaries as `1c 03 <id> 1c` pairs, where
   `<id>` is a two-byte compact integer (`c0 e1` ... `c0 e0`), in the same
   form as FM7 anchors; they are dropped from the text, and elements are
   not decoded. Inline fonts use FM7's `1b 00 09 XX 1b` in this set.
   The long document's first section was missing because a one-line
   reference-page frame took the place of the first page; the end-of-flow
   rule (Reading order) fixed it.
   Prefixes from the EDD or autonumbers (`#define`) are not in the text.
   The PDF is tagged, and its role map names the paragraph tags in use,
   but the page content is marked as spans, so it can't check tags
   paragraph by paragraph.
4. **FM8 paragraph tags in set G.** Set M settled FM8 tags for small
   files (exact, checked against its MIF). Set G's files have over 128
   formats and two-byte slots, and its slots don't line up with the format
   numbering, so the font check keeps the guess there. No constant offset
   fixes it (the best lines up 38 of 229). An FM8 file with more than 128
   formats and its MIF would settle it.
5. **FM7 font list in set F.** Italic runs that the PDF shows in an
   italic face use font indexes past the end of the list the reader finds
   (for example 26, 31, 35), so they come out plain. The list there has
   two-byte family values (`80 39`) and leads starting `00 00`, which the
   FM7 lead pattern rejects, and the catalog sits between in-use records.
6. **Font records in real FM 9+ documents.** Set Q settled the numbering
   (see Font records), but records in real documents carry fields the
   test files don't: measures after the flags (`fe fe fe fe 7f`), colour
   or tracking bytes after the size (`00 00 ff ff ff fa e2`), flags in the
   byte before `00 00`. The list there doesn't parse to its end, so no
   real FM 9+ file gets names yet (0 of 173). A real chapter saved as MIF
   10.0 next to its .fm would show which fields those are.
7. **What an override changed.** Diff an in-use record against the
   catalog record of the same name; needs the property layout of a record.
8. **Anchor number to object.** FM 9+ tables now use table records (see
   Tables); footnotes use their own header. Still open: FM 7 and 8 table
   anchors (IDs shared with variables and cross-references), and anchored
   frames and images. k03's frame holds a graphic text line (`00 09 <len>
   <text>` among the frame's objects), not a text frame, so it is part of
   "text in graphics".
9. Conditional text: hidden text is now dropped (see "Conditional
   text"). Still open: the condition catalog and which condition a shown
   run carries, which a "show all" option would need. Also in set H: the tail skip rule in format numbering ("fits") misreads
   some skips as 18, so some tags shift (for example a Head1 read as
   Body); trying "lands" first for FM7 fixed some files and broke more
   (XHTML tag agreement fell from 425 to 373 paragraphs), so it stays.
10. Remaining reading-order gaps: missed segment headers, duplicates.
11. Row straddles are read from the cell entries (`<rowspan>`, set L
   k05), so tables with straddles are written as HTML tables; lists in
   cells are lines joined with `<br>`, with a bullet or number.
