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
| Soft hyphen in mid-line | 7, 10 | Dropped, though the PDF shows a hyphen. Byte `06` is almost always a word broken at a line end, where dropping it is right. | k09 |
| Symbol-font characters | all | Written as the FrameRoman character for the same code, for example an arrow in Symbol comes out as "Æ". The font isn't used to pick the character. | set O |
| Markers | all | Index entries and hypertext links aren't output. Only the text around them is kept. | k07 |
| Autonumbers | all | Prefixes such as "Chapter 1", "Step 3", "Figure 2:" or "Table 1:" aren't in the stored text, so they're lost. Ordered lists are renumbered by Markdown. | sets I, N |
| Run-in heads | all | Written as a separate paragraph, not joined to the paragraph after it. | k08 |
| Character format names | 8, real 9+ documents | FM 8: runs are named `font-XX`. FM 9+: the numbering is solved (set Q) and names are right in the test files, but records in real documents have fields the reader doesn't parse yet, so their runs keep `font-XX` (FORMAT_NOTES "Next steps" 6). | sets A, B, E, J, N |
| Italics in set F | 7 | Some italic runs come out plain: their font indexes are past the end of the font list the reader finds. | set F |
| Paragraph tags | 8 (large files) | Guessed from fonts in files with more than 128 formats. | set G |
| Paragraph tags | 9 to 12 | About 2% of paragraphs, mostly on covers, keep a font guess. | sets A, B, E |
| Paragraph tags | 14 | Guessed from fonts, so headings and bullets come out as plain paragraphs. The format numbering is partly worked out in FORMAT_NOTES.md; an FM 14 MIF of one chapter would settle it. | set N |
| Paragraph tags | 7 (some files) | The format numbering sometimes shifts a tag, for example a Head1 read as Body. | set H |
| Reference pages in the output | 7 to 14 | Index and TOC set-up flows from the reference pages can appear after the main text. | set N, 25 older samples |
| Generated TOC with authored text | all | A book's TOC file is skipped as generated, even when it holds real intro text. | set O |
| Conditional text, FM7 | 7 | Named correctly, but hidden text goes at the end of the file, not back in place. | k01 |
| Conditional text, FM 9+ | real 9+ documents | Named from condition sets (set Q) when the font list parses; in real documents it doesn't yet, so shown text isn't marked and hidden text is marked `condition` with no name. FM 9's set table hasn't been seen. | k01, set Q |
| Hidden text inside a character format, FM 10 | 10 | Placed after the paragraph instead of at its place in the line. | c16 (set Q) |
| Conditional text, two conditions | 7, 8 | Text tagged with two conditions at once gets only one name. | none yet |
| Conditional text, FM8 | 8 | Shown text is marked only when its condition can be told apart. | set M |
| Structured (XML) documents | 8 and later | Elements aren't decoded. Element boundaries are dropped, and EDD prefixes aren't in the text. | set I |
| Cross-reference formats (`--importFormats` `c`) | all | Not applied. Each cross-reference keeps the text stored in the document. | none |
| Condition settings (`--importFormats` `x`) | all | Not applied. | none |
| Paragraph, character and table formats (`--importFormats` `p`, `f`, `t`) | all | Imported, but Markdown has no place for them, so nothing changes. Jon wants them to override the document's formats, and later perhaps to generate CSS. | none |
| Text insets | all | The stored copy is used. A stale inset can't be refreshed from its source file. | set B |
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
| Cross-references | The resolved text as plain words, page numbers included ("see Installing on page 12"). There's no link and no anchor on the target. | Cross-reference sources are stored as `<id>: <tag>: <text>`, so the targets can be found. `fmtext.py`, `markdown.py` |
| Variables | The resolved text as plain words. `--importFormats=v=` swaps in fresh definitions when the text matches. | `fmtext.py` |
| Text insets | The stored copy, flattened into the flow. | `fmtext.py` |
| Unmapped paragraph tags | A plain paragraph. The tag name is lost unless it's mapped in a config file. | Config `[paragraph]`, or a run of `fm2md tags` |
| Unmapped character tags | Plain text. | Config `[character]` |
| FM 8 and later character runs | Plain text, unless `font-XX` is mapped in the config. | Config `[character]` |
| Properties Markdown can't express | Plain text: underline, size, font family, color, superscript, subscript and strikethrough. | Inline HTML (`<u>`, `<sup>`) or the stylesheet idea from `--importFormats` |
| Tabs | Literal tab characters in the text. In table cells they collapse to one space. | `fmtext.py` (`_MAP`) |
| Forced line breaks | A Markdown hard break (backslash at the line end). In headings, list items and table cells, a space. | `markdown.py` (`line_break`) |
| Footnotes | GFM footnotes: `[^1]` at the reference, the text at the end of the file. Several paragraphs in one footnote are joined with `<br>`. | `markdown.py` (`footnote`) |
| Hard space | An ordinary space, so the line can break there. | `_MAP`: write `&nbsp;` or U+00A0 |
| Typographic characters | Unicode as FrameRoman or UTF-8 gives it: curly quotes, dashes, symbols and accents. | Only if ASCII output is wanted |
| Conditional text | HTML comments around the text, which Markdown viewers hide. Hidden text sits inside a comment. With `--fern`, MDX `{/* */}` comments instead. | `markdown.py` (`condition_*` hooks) |
| Code paragraphs | Each paragraph is one line in a fenced block, with no language name. Neighbouring code paragraphs share a block. | Config, or `markdown.py` (`code_block`) |
| Table title | A leading row with one cell spanning the table becomes a bold line above it. | `markdown.py` (`table`) |
| Table heading rows | The first heading row becomes the header. A table with none gets an empty header row, since pipe tables need one. | `markdown.py` (`table`) |
| Straddled cells | The covered cells are written empty, since pipe tables have no spans. | HTML tables |
| Several paragraphs in one cell | Joined with `<br>`. Lists in a cell lose their bullets. | `markdown.py` (`cell`) |
| Unplaced tables | Written at the end of the file, after a comment. | FM 7 and 8 table anchors |
| Images | Saved in `<name>-images/` with `--images`. A comment gives the count, and nothing is placed in the text. | Fixed by decoding anchors |
| Books | One `.md` per chapter plus `index.md`. Generated files (TOC, index, lists) are skipped. | `cli.py`, `book.py` |
