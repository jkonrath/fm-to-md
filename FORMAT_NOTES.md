# FrameMaker binary format notes

The project's main record of what we know about the binary `.fm` and `.book`
formats. There is no public specification, so everything here is learned from
sample files. This is clean-room work: no Adobe code, SDKs, FDK headers or
third-party FrameMaker parsers are consulted or used.

For each finding, note **which sample files and versions** it was checked
against, and mark anything not yet confirmed as **(hypothesis)**.

Status (2026-11-14): one FrameMaker 12.0 document examined (call it
sample A, about 270 KB; Jon's file, kept out of git). No PDF for it yet, and
no samples from versions 6 to 11.

Per Jon, sample files must not be committed. This file records structure
only: never paste document text or other content from a sample here.

## How to explore

`tools/fmexplore.py` (standard library only) has the basic tools:

```sh
python3 tools/fmexplore.py hexdump sample.fm --start 0 --length 0x200
python3 tools/fmexplore.py strings sample.fm --utf16   # offsets in hex
python3 tools/fmexplore.py find sample.fm "Some body text"
python3 tools/fmexplore.py diff before.fm after.fm     # byte regions that differ
python3 tools/fmexplore.py common a.fm b.fm c.fm       # strings in every file
python3 tools/fmexplore.py lines sample.fm             # FM12 text-line records
python3 -m fm2md info sample.fm                        # signature and version
```

Most useful technique: two files that differ by one edit (one word typed,
one paragraph tag changed, one character tag applied). `diff` then points at
where that thing is stored.

Put sample files under `samples/` (git-ignored, since they may be
proprietary). Name them so the version is obvious, e.g. `samples/fm12/…`.

## Signature (header line)

Confirmed by: sample A (12.0).

- A binary document starts with ASCII `<MakerFile 12.0>` (16 bytes).
  Versions 6 to 11 not yet checked.
- It is followed by `0d 0a 1a 00` (CR LF, Ctrl-Z, NUL), the classic trick
  that stops `type`/`cat` at the header. Then `00 08 09 0a 0d 1a 41 61 7f ff`,
  which looks like a byte-order/line-ending check sequence (tab, LF, CR,
  Ctrl-Z, "Aa", 0x7fff). (hypothesis)
- A binary book is expected to start with `<BookFile X.Y>`. (hypothesis)
- MIF (text) starts with `<MIFFile X.YY>` and MIF books with `<Book X.YY>`.
  The tool recognises these only to reject them with a clear message.
- `fm2md/signature.py` parses `<Keyword version>` from the first 64 bytes.

## Overall layout (sample A)

Rough map by offset, from where readable strings cluster. The file is not
compressed: names and text are plain bytes.

| Region (approx.) | Contents |
| --- | --- |
| 0x0000 to 0x0200 | header after the signature; packed numeric fields |
| 0x0200 to 0x1a00 | small string tables: footnote/table-footnote tag names, the spelling-exception word list, cross-reference formats, variable definitions |
| 0x1a00 to 0x4100 | generated-list and reference-page items, marker text |
| 0x4100 to 0x2d500 | embedded TIFF images, each between `=TIFF` and `=EndInset` |
| 0x2d500 to 0x39f00 | text-line records (body, master and reference pages, table cells) |
| 0x3a000 to 0x3d000 | paragraph format catalog (tag names plus properties, including autonumber strings) |
| 0x3d000 to 0x3e600 | character formats ("fonts"), some with a character tag name |
| 0x3e600 to 0x40c00 | table formats, conditions, colors |
| 0x40c00 to end | color names, marker types, condition names, font name mappings |

## Encodings and primitives

- **Length-prefixed strings:** many strings are one length byte followed by
  that many bytes, with no terminator. Confirmed for cross-reference format
  entries and text lines in sample A.
- **Text is UTF-8** in 12.0 (curly apostrophe stored as `e2 80 99`). Font
  records still name the `FrameRoman` encoding, so older versions may store
  8-bit FrameRoman text. (to check against 6 to 11 samples)
- **Variable-length integers (hypothesis):** IDs appear as one byte when
  below 0x80, or as two bytes `8x yy` meaning `((8x & 0x7f) << 8) | yy`
  (sequential lines in a code block carry `84 0f`, `84 10`, `84 11`, …).
- **Packed numbers:** byte runs such as `86 aa aa`, `c0 90 00 00`, `ff fe`
  recur near text lines; they look like compressed fixed-point
  measurements (positions, widths). Not decoded.

## Text runs

Text is stored **one laid-out line at a time**, not one paragraph at a time.
Each line record contains:

```
40 01 02 <flags> <len> <len bytes of UTF-8 text with inline escapes>
```

Seen on about 256 records with readable text in sample A (other matches are
empty table cells or chance hits); `fmexplore.py lines` lists
them. `<len>` was never above 0x7f in sample A, so how long lines encode their
length is unknown.

Flag bits seen (values 00, 20, 25, 40, 45, 60, 64, 65, 68, 6c):

| Bit | Meaning |
| --- | --- |
| 0x20 | first line of a paragraph |
| 0x40 | last line of a paragraph (text then ends with `0a`) |
| 0x04 | line is in a table cell (text ends with `0b`) |
| 0x08 | line contains `1c` escapes (markers / cross-reference sources?) (hypothesis) |
| 0x01 | unknown; set on most table-cell lines |

Special characters inside line text:

| Byte | Meaning |
| --- | --- |
| `0a` | end of paragraph |
| `0b` | end of cell / end of flow (hypothesis) |
| `11` | tab (hypothesis; seen as leading indentation in code paragraphs) |
| `1b <n> <n bytes> 1b` | inline escape. `1b 02 70 XX 1b` switches the character format to number XX; the same few values (for example 0x20 after a code-like run) recur, so 0x20 may mean "back to default" |
| `1c <n> <n bytes> 1c` | inline object anchor. `1c 02 c0 XX 1c` seen at the start of headings and xref text; probably a marker or cross-reference reference |

**Order is a problem.** Lines of one paragraph are stored together, but
paragraphs are not stored in reading order: sections appear out of sequence.
Reading order must come from IDs or links that are not decoded yet. Each
line record is preceded by a short field block (a mask byte, then values);
paragraph-start lines carry `57 XX` (`W` plus an index?) and
`17 <id> 20 …`. Decoding these is the next step.

## Paragraph and character tags

- The paragraph format catalog (about 0x3a000) holds length-prefixed tag
  names with properties and autonumber strings such as `T:Table <n+>`.
- Character formats (about 0x3d000) are records of roughly 36 bytes. Records
  with a character tag carry the name as `05 00 00 00 <len> <name> 0a`.
  Records without a name are presumably ad-hoc formatting.
- How a line refers to its paragraph tag is unknown. The inline `1b 02 70 XX`
  escape probably indexes the character format list.

## Book files

Unknown. No .book sample yet.

## Differences between versions

| Version | Signature seen | Notes |
| --- | --- | --- |
| 12.0 | `<MakerFile 12.0>` | sample A; UTF-8 text |
| 6 to 11 | not yet | no samples examined |

## Next steps

1. Decode the field block before each line record to recover paragraph IDs,
   paragraph-tag references and links, and so reading order.
2. Get the matching PDF for sample A to check order and completeness.
3. Pairs of near-identical files would make (1) much faster: for example the
   same document saved with one paragraph moved, one tag changed, or one
   character tag applied.
