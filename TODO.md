# TODO

What the converter doesn't do yet, and what it passes into the Markdown
without converting. Keep this file current: when you fix an item, remove
it (or narrow it); when you find a new gap, add it. See AGENTS.md.

Sample names in "Seen in" (sets A to Q, k01 to k11, c00 to c17) refer to Jon's sample
list, which is kept outside the repo. k01 to k11 are the test files Jon
saved in FM 7.2 (set L) and FM 10 (set P); c00 to c17 are the generated
FM 10 character format and condition tests (set Q).

## What doesn't work yet

Content that is dropped, misplaced or guessed.

| Area | Versions | What happens now | Seen in |
|---|---|---|---|
| Anchored frames | all | Skipped. Images can be saved with `--images` but aren't placed. | k03 |
| Text in graphics (callouts) | all | Text lines drawn inside a graphic aren't read, including the text line in k03's anchored frame. | set O, k03 |
| Footnotes in table cells | all | Table footnotes aren't attached; their text is dropped. Footnotes in body text are output as Markdown footnotes. | none yet |
| Table placement | 7, 8, some 9 to 12 | A table whose anchor can't be matched goes at the end of the file, after a comment. FM 9+ tables are placed from table records and anchors; FM 7 and 8 anchors share IDs with variables and cross-references, so they aren't used (FM 7.2 k05 still puts its tables last). | k05 (7.2), 211 notes in older samples |
| Symbol-font characters | all | Written as the FrameRoman character for the same code, for example an arrow in Symbol comes out as "Æ". The font isn't used to pick the character. | set O |
| Markers | all | Index entries and hypertext links aren't output. Only the text around them is kept. | k07 |
| Autonumbers | all | Prefixes such as "Chapter 1", "Step 3", "Figure 2:" or "Table 1:" aren't in the stored text, so they're lost. Ordered lists are renumbered by Markdown. | sets I, N |
| Run-in heads | all | Joined to the paragraph after them as `**Head.**`, found by line flag 0x80. The format's run-in punctuation isn't decoded, so a head without its own punctuation gets a period. | k08 |
| Cross-reference targets | 7 to 10 | Some files use anchor numbers past the end of their anchor table, and some FM 7 cross-references have no source record (set H), so the target isn't known: the text is kept without its page number and without a link. A target in a file outside the book being converted isn't linked either. | sets E, H |
| Strikethrough and other overrides | all | Superscript and subscript overrides are read from FM 7 and FM 9+ font records (FM 9+ only where the font list parses); strikethrough is only known from a character format's name (Strikethrough, Strike). FM 8 overrides wait on the font numbering. | k02 |
| Character format names | 8, real 9+ documents | FM 8: runs are named `font-XX`. FM 9+: the numbering is solved (set Q) and names are right in the test files, but records in real documents have fields the reader doesn't parse yet, so their runs keep `font-XX` (FORMAT_NOTES "Next steps" 6). | sets A, B, E, J, N |
| Italics in set F | 7 | Some italic runs come out plain: their font indexes are past the end of the font list the reader finds. | set F |
| Paragraph tags | 8 (large files) | Guessed from fonts in files with more than 128 formats. | set G |
| Paragraph tags | 9 to 12 | About 2% of paragraphs, mostly on covers, keep a font guess. | sets A, B, E |
| Paragraph tags | 14 | Guessed from fonts, so headings and bullets come out as plain paragraphs. The format numbering is partly worked out in FORMAT_NOTES.md; an FM 14 MIF of one chapter would settle it. | set N |
| Paragraph tags | 7 (some files) | The format numbering sometimes shifts a tag, for example a Head1 read as Body. | set H |
| Reference pages in the output | 7 to 14 | Index and TOC set-up flows from the reference pages can appear after the main text. | set N, 25 older samples |
| Generated TOC with authored text | all | Text before the first TOC entry is kept; text after the entries is dropped with them. Entries are found by their `...TOC` tag or a tab and page number at the end, so an odd entry format can leave the TOC out entirely. | set O |
| Conditional text, FM7 | 7 | Named correctly, but hidden text goes at the end of the file, not back in place. | k01 |
| Conditional text, FM 9+ | real 9+ documents | Named from condition sets (set Q) when the font list parses; in real documents it doesn't yet, so shown text isn't marked and hidden text is marked `condition` with no name. `--show` and `--hide` can't name such text, so it follows its saved state. FM 9's set table hasn't been seen. | k01, set Q |
| Hidden text inside a character format, FM 10 | 10 | Placed after the paragraph instead of at its place in the line. | c16 (set Q) |
| Conditional text, two conditions | 7, 8 | Text tagged with two conditions at once gets only one name. | none yet |
| Conditional text, FM8 | 8 | Shown text is marked only when its condition can be told apart. | set M |
| Structured (XML) documents | 8 and later | Elements aren't decoded. Element boundaries are dropped, and EDD prefixes aren't in the text. | set I |
| Cross-reference formats (`--importFormats` `c`) | all | Not applied. Each cross-reference keeps the text stored in the document. | none |
| Condition settings (`--importFormats` `x`) | all | Not applied. | none |
| Paragraph, character and table formats (`--importFormats` `p`, `f`, `t`) | all | Imported, but Markdown has no place for them, so nothing changes. Jon wants them to override the document's formats, and later perhaps to generate CSS. | none |
| Text insets | all | The stored copy is used unless `--refresh-insets` is given. Refreshing was checked on one FM 7 inset (set D); in set B's FM 10 title pages the inset's anchors aren't in the text read, so those keep the stored copy. | sets B, D |
| Format overrides | all | What an override changed isn't decoded. | k10 |
| Reading order | 7 to 12 | About 1% of paragraphs are out of order: missed segment headers and some duplicates. | sets B, E |
| FrameMaker 4 | 4 | Text only, in stored order, with headings guessed from text size. Tables, frames, variables and character formats aren't decoded. | set K |
| FrameMaker 6, 11, 13 and 15+ | 6, 11, 13, 15+ | No sample has been seen, so these versions are untested. | none |
| Equations | all | Not examined. No sample with an equation has been checked. | none |

## Passed straight through

Content that reaches the Markdown as FrameMaker stored it, with no mapping
to a Markdown construct. Raw tag names never appear in the output: an
unmapped tag falls back to a plain paragraph or plain text, and the
converter logs a warning. The last column shows where a workaround could go.

| Content | What the Markdown gets | Where a workaround could go |
|---|---|---|
| Cross-references | A link to the target without the page number: a heading's slug, or an `<a id="xref-N">` anchor on another paragraph, or the other chapter's file in a book. The link text is the stored (resolved) text, which can be stale. | `reader.py` (`xref_spans`), `markdown.py` (`xref`) |
| Unmapped paragraph tags | A plain paragraph. With `--tag-comments`, a `<!-- tag: Name -->` line before it keeps the name. | Config `[paragraph]`, or a run of `fm2md tags` |
| Unmapped character tags | Plain text. | Config `[character]` |
| FM 8 and later character runs | Plain text, unless `font-XX` is mapped in the config. | Config `[character]` |
| Properties Markdown can't express | Superscript and subscript as `<sup>` and `<sub>`, strikethrough as `~~ ~~`. Underline, size, font family and color are dropped (plain text). | The stylesheet idea from `--importFormats` |
| Tabs | Literal tab characters in the text. In table cells they collapse to one space. | `fmtext.py` (`_MAP`) |
| Forced line breaks | A Markdown hard break (backslash at the line end). In headings, list items and table cells, a space. | `markdown.py` (`line_break`) |
| Footnotes | GFM footnotes: `[^1]` at the reference, the text at the end of the file. A footnote's later paragraphs are indented under it. | `markdown.py` (`footnote`) |
| Hard space, soft hyphen | U+00A0 for a hard space; U+00AD for a soft hyphen in mid-line (a word broken at a line end loses its hyphen). | `fmtext.py` (`_MAP`, `SOFT_HYPHEN`) |
| Typographic characters | Unicode as FrameRoman or UTF-8 gives it: curly quotes, dashes, symbols and accents. | Only if ASCII output is wanted |
| Conditional text | HTML comments around the text, which Markdown viewers hide. Hidden text sits inside a comment. With `--fern`, MDX `{/* */}` comments instead. `--show` and `--hide` build one version instead, with no comments. | `markdown.py` (`condition_*` hooks), `reader.py` (`select_conditions`) |
| Code paragraphs | Each paragraph is one line in a fenced block, with no language name. Neighbouring code paragraphs share a block. | Config, or `markdown.py` (`code_block`) |
| Table title | A leading row with one cell spanning the table becomes a bold line above it. | `markdown.py` (`table`) |
| Table heading rows | The first heading row becomes the header. A table with none gets an empty header row, since pipe tables need one. | `markdown.py` (`table`) |
| Straddled cells | The whole table is written as an HTML table with `colspan` and `rowspan` (only tables with straddles; a title row doesn't count). | `markdown.py` (`html_table`) |
| Several paragraphs in one cell | Joined with `<br>`. List items keep a bullet (•) or their number. | `markdown.py` (`cell`) |
| Unplaced tables | Written at the end of the file, after a comment. | FM 7 and 8 table anchors |
| Images | Saved in `<name>-images/` with `--images`, with image links listed at the end of the file. Nothing is placed in the text. | Fixed by decoding anchors |
| Variables, text insets | The text stored in the document (resolved), flattened into the flow. | `--importFormats v=`, `--refresh-insets` |
| Astro site (`--astro`) | Starlight pages and sidebar; the page title is the first `h1`, else File Info's title, else the file name (many sample chapters fall back to the file name). Other File Info fields stay in the front matter, where Starlight ignores them. With `--images`, PNG images go through Astro's image pipeline (served as WebP), but TIFF images, most of what the samples hold, don't: the build leaves an unrendered `<img __ASTRO_IMAGE_>` tag. Converting TIFF needs an image library (not stdlib). | `astro.py`, `cli.py` |
| Books | One `.md` per chapter plus `index.md`. Generated index and lists are skipped; a generated TOC is kept only for text before its entries. | `cli.py`, `book.py` |
