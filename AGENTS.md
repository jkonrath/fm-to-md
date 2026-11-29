# AGENTS.md

Guidance for AI coding agents (Claude Code and others) working in this repository.
Read this file before making changes, and keep it current as you work.

## Project status

Proof of concept, in Phase 2 (text extraction). `convert` writes Markdown
for FM 7 to 12 documents and books: main-flow text in reading order (about
99% of paragraphs in order on the FM10 samples), with character-format runs,
tables as pipe tables (most at their place in the text, the rest at the
end of the file; HTML tables when cells straddle), footnotes as Markdown
footnotes, forced line breaks as Markdown hard breaks, cross-references as
links to their targets (across a book's chapters), and run-in heads joined
to their paragraph. `--importFormats` (DZBatcher's key letters) imports
definitions from other files; only variables (`v`, also `--variables`)
change the output so far. `--images` saves embedded images and lists links
to them at the end of the file. `--tag-comments`, `--refresh-insets` and
`--show`/`--hide` (build one version of conditional text) are opt-in. `--fern`
writes a Fern Docs project (`.mdx` pages and a `docs.yml` navigation that
follows the book; `fm2md/fern.py`). `--astro` writes an Astro Starlight
site (`.md` pages in `src/content/docs` and an `astro.config.mjs` sidebar
that follows the book; `fm2md/astro.py`).
Each Markdown file starts with YAML front matter from File Info and the
document dates (`fm2md/metadata.py`; `--no-metadata` turns it off).
FM 14 (FrameMaker 2017) text and tables are read; its paragraph tags are
guessed. Reference-page flows (index and TOC set-up) can appear after the
main text.
Paragraph tags are **exact** for FM 7 and 9 to 12 (`fm2md/catalog.py`;
FM7 checked against MIF on Jon's controlled FM 7.2 set, FM 9 to 12 against
the PDFs; about 98% of FM 9 to 12 paragraphs, the rest keep a font guess).
FM8 text is read; FM8 tags are exact when the format fonts agree with the
text's fonts (checked against one FM8 MIF), and guessed otherwise (set G).
Conditional text is kept as HTML comments naming the condition (hidden text
commented out, put back in place for FM8; FM7 hidden-flow text goes at the end),
unless `--show`/`--hide` pick one version.
FM4 text is read by a separate reader (`fm2md/fm4.py`), with headings guessed
from text size.
Character formats are exact for FM7, and for FM 9+ files whose font list
parses completely (the FM 10 test files; not real documents yet, see
FORMAT_NOTES "Next steps" 6); other FM 8 to 12 runs are named `font-XX`.
FM 10 conditions are named from condition sets (`catalog.condition_sets`). Anchored frames are skipped and
images are not placed in the text. See FORMAT_NOTES.md. The plan, constraints and phases
come from Jon's handoff doc ("FrameMaker to Markdown Converter: Handoff").

## Purpose

A converter from Adobe FrameMaker documents (`fm`) to Markdown (`md`).

- **Input format:** binary FrameMaker `.fm` documents and `.book` files,
  versions 6 to 12, read directly. FrameMaker is not available and MIF
  exports are not used; MIF input is detected and rejected with a message.
- **Output flavor:** plain Markdown, one `.md` per `.fm`. For a book, also a
  simple index linking the chapters in order. Keep the
  renderer easy to extend with other flavors. Second flavor: MDX
  (`--flavor mdx`), used by `--fern` for Fern Docs projects. `--astro`
  wraps plain Markdown in an Astro Starlight site.
- **Proof-of-concept scope:** body text in order, paragraph tags, character
  tags (bold, italic, code-like), headings. Tables, anchored frames and
  images, footnotes, conditional text and markers are out of scope: skip
  them cleanly or leave a visible placeholder comment, and never crash.
- **Design direction from Jon (2026-11-14), which widens the handoff scope:**
  - Resolve **variables** to their text. Book builds import variable
    definitions from shared variable files, so read those too.
  - Resolve **cross-references** to their text.
  - **Text insets** (files imported into files): import and flatten them.
  - Drop **presentation-layer** content (master pages, page layout), which
    has no Markdown equivalent.

## Hard constraints

- **Clean room.** No Adobe code, libraries, SDKs, FDK or headers. No
  third-party FrameMaker parsers or reverse-engineering projects, used or
  copied. The parser is written from our own study of sample files.
- **Standard library only** in the shipped tool. Any third-party package must
  be flagged to Jon before it is added.
- **Test-only dependencies** (for example `pypdf` to extract PDF text as an
  answer key) are allowed in tests only, never imported by `fm2md/`.
- **unittest**, not pytest, unless Jon approves pytest.

## Design and architecture

Pipeline: `signature.py` (classify file, read version) → `fmtext.py`
(decode lines, segments, fonts and formats) → `reader.py` (build the IR,
name tags) → `model.Document` → `markdown.py` (render), with `config.py`
supplying the tag → Markdown mapping. Details and rationale:
[.claude/docs/architecture.md](.claude/docs/architecture.md).

- **Decoding:** `fm2md/fmtext.py` holds all binary text decoding: line
  records and their delta-coded headers, segment headers and reading order
  (`flow_chains`), tables (`table_rows`, `flow_items`), variable
  definitions and replacement, embedded images, inline escapes and font
  runs, and paragraph format records. Each rule there is described in
  FORMAT_NOTES.md; keep the two in step.
- **Tag naming:** for FM 7 and 8, `fm2md/catalog.py` reads the paragraph
  table (paragraph ID to format slot), numbers the format records, and
  reads the font records; `reader.py` uses the exact tag and names
  character runs after their font record (format name, or Bold, Italic,
  BoldItalic); FM 9+ font records are read by `font_records9` when the
  list parses to its end. Where that fails (or a format whose ID is unknown),
  `TagGuesser` matches the paragraph's main font against the formats'
  default fonts; with no match the tag is `font-XX`, and FM 9+ character
  runs are `font-XX`. `Document.tag_notes` records guesses, and
  `fm2md tags` prints them.

- **Intermediate representation:** `Document` holds `Paragraph`s (raw
  paragraph tag + `Run`s with raw character tags) and `Placeholder`s for
  unconverted objects. Tags stay raw so `fm2md tags` can list them.
- **Entry points:** `python3 -m fm2md` / the `fm2md` console script, with
  `convert`, `tags` and `info` subcommands (`fm2md/cli.py`).
- **Imports:** `fm2md/imports.py` parses `convert --importFormats
  [LETTERS=]FILE` (DZBatcher's `ImportFormats` letters `BcfklmOprtvx`, none
  meaning all) and `--variables FILE` (= `v=FILE`), kept in command-line
  order, and returns what the reader uses (variables so far). Each letter is
  `applied` (`v`), `not yet` (`c`, `x`: warn when named) or `no effect`
  (presentation; and `p`/`f`/`t`, which force a template's format
  properties onto the document, as for a book, but plain Markdown has
  nowhere to put them: Jon plans a later stylesheet output, such as
  `.css`, for that). When
  the decoder learns cross-reference formats or condition settings, move
  `c` or `x` to applied in `FLAGS` and return the data from `run`.
- **Books:** `fm2md/book.py` reads the component list in book order.
  `convert` skips generated components (index, lists), converts the
  rest one `.md` per `.fm` (deduplicating file names), keeps going when one
  chapter fails, and writes `index.md` linking the chapters in order. A
  generated TOC is read too and kept only for the text before its first
  entry (`cli._drop_toc_entries`). `convert` reads every file before
  writing any (`_read_one`, then `_link_book`, then `_write_one`), so a
  cross-reference can link into another chapter: the renderer's
  `anchors(doc)` gives each target's anchor, and `external` maps a
  target's source text to `file.md#anchor`. A
  book listed inside a book is expanded in place (`cli._book_tree`; flat
  for `index.md`, a nested section for `--fern`, a nested sidebar group
  for `--astro`).
- **Fern output:** `convert --fern` renders with `MdxRenderer` (the `mdx`
  flavor: JSX comments `{/* */}` instead of HTML comments, braces escaped,
  `<br />`, `import`/`export` at a paragraph start neutralised) into
  `OUTPUT/fern/pages/*.mdx`, and `fm2md/fern.py` writes `fern/docs.yml`
  (a commented-out `instances:` placeholder at the top, then one section per
  book, pages in book order, page title from the first `h1`) and
  `fern/fern.config.json` (fixed placeholder text Jon gave). No
  `index.md`. Any new raw HTML or comment in the renderer needs an MDX
  form in `MdxRenderer` too.
- **Astro output:** `convert --astro` renders plain Markdown into
  `OUTPUT/astro/src/content/docs/<slug>.md` (`astro.page_slug`: the stem as
  Astro slugs it, leading `_` removed because Astro's loader skips those
  files; `index.md` is reserved for the home page). The page title (same
  rule as Fern's) goes first in the front matter, and
  `renderer.title_in_front_matter` drops a first `h1` with that text
  (keeping an `<a id>` if it is linked). Links between chapters are
  `../<slug>/#anchor` (`cli._link_book(site=True)`). `fm2md/astro.py`
  writes `astro.config.mjs` (Starlight `sidebar`: one group per book,
  pages by `slug`), `src/content.config.ts`, `package.json` (Astro
  ^7.4.12, Starlight ^0.43.1, sharp) and the home page `index.md`.
  `info` on a book lists its components.
- **Cross-references:** `fmtext.anchor_table` (anchor ID to type and n),
  `xref_sources` (n to the target's `<id>: <tag>: <text>`) and
  `xref_markers` (marker anchor ID to that text) are decoded per file;
  `reader.xref_spans` sets `Run.xref` on a cross-reference's text and
  `Paragraph.targets` on its target. `MarkdownRenderer.xref` drops the
  page number (`reader.PAGE_REF_RE`) and links to a heading's slug or an
  `<a id="xref-<id>">` anchor (`target_anchor`). See FORMAT_NOTES "Anchor
  table and cross-references".
- **Opt-in transforms:** `reader.select_conditions` (`--show`/`--hide`)
  makes conditional text plain or drops it before rendering;
  `read_document(refresh_insets=True)` splits paragraphs at text-inset
  anchors (`Document.insets`) and swaps in the source file's text;
  `renderer.tag_comments` writes `<!-- tag: Name -->` for unmapped tags.
- **Mapping rules:** `fm2md/config.py`. Paragraph kinds: `h1`..`h6`, `p`,
  `ul`, `ol`, `code`, `quote`, `skip`. Character kinds: `bold`, `italic`,
  `bold-italic`, `code`, `sup`, `sub`, `strike`, `plain` (Superscript,
  Subscript, Strikethrough and Underline have defaults). A JSON or TOML file merges over
  `DEFAULT_CONFIG`; unmapped tags are logged once and rendered as plain.
- **Format knowledge:** everything learned about the binary format goes in
  [FORMAT_NOTES.md](FORMAT_NOTES.md) at the repo root, the project's main
  record. Update it with every finding, naming the samples it was checked on.
- **Directory layout:**
  - `fm2md/`: the converter package (shipped).
  - `tools/`: research scripts, not shipped: `fmexplore.py` (hex dumps,
    strings, diffs, text lines) and `fmflow.py` (views over `fm2md.fmtext`:
    paragraphs with guessed tags, segments, and an `eval` command that
    scores reading order against PDF text).
  - `tests/`: unittest suite. `tests/synth.py` builds synthetic
    FrameMaker-like bytes (segments, lines, cells, format records).
  - `samples/`: local sample `.fm`/`.book`/PDF files, git-ignored.
    **Jon's rule: never commit sample files**, and never copy their content
    (text, excerpts) into tests, fixtures or docs. Tests use synthetic bytes.

## Tools and dependencies

- **Python 3.13+** (the handoff says to target the current release; 3.13 is
  what the dev environment has). `tomllib` needs 3.11+.
- **No runtime dependencies.** Packaging is `pyproject.toml` with setuptools
  (77+, for the SPDX `license = "MIT"` field);
  there is no lockfile because there is nothing to lock.
- **Run:** `python3 -m fm2md info|tags|convert …`, or `pip install .` then
  `fm2md …`.
- **Explore:** `python3 tools/fmexplore.py hexdump|strings|diff|find|common|lines …`
  and `python3 tools/fmflow.py paras|segments|eval …`. PDF text for `eval`
  comes from any external PDF-to-text tool and is never committed.
  (see FORMAT_NOTES.md).
- **Test:** `python3 -m unittest discover -s tests -t .`
- No linter or formatter is configured yet.

## Documenting your changes (required)

Every agent that changes this repository must document the change here, in the
same commit or pull request as the change itself:

1. **Update the relevant section above** whenever you change the architecture,
   add or remove a dependency or tool, add a command, or change how things are
   built, run or tested. This file should always describe the code as it is now,
   not as it was.
2. **Add an entry to the change log below** for any non-trivial change. Keep it
   short: the date, what changed, and why. Newest entries go first.
3. **Remove what is no longer true.** Delete or rewrite outdated statements
   rather than leaving them alongside the new ones.
4. **Update [TODO.md](TODO.md).** It lists what doesn't work yet and what
   passes into the Markdown unconverted. When you fix an item, remove it or
   narrow it; when you find a new gap or pass-through, add it. Do this in
   the same commit or pull request as the change.

If a change needs more explanation than fits comfortably here (a design
rationale, a format mapping table, a tricky edge case, research notes on the
source format), write it up as a Markdown file under `.claude/docs/` and link to
it from this file. Create new files there as needed; use short, descriptive,
kebab-case names such as `.claude/docs/table-conversion.md`.

## Additional documentation

Detailed docs live in `.claude/docs/`. Index them here as they are added:

- [architecture.md](.claude/docs/architecture.md): pipeline, modules, IR,
  how to add a Markdown flavor, error handling.

## Change log

- **2026-11-29 (MIT license):** Jon chose the MIT license before making
  the repository public. Added `LICENSE` (copyright 2026 Jon Konrath), a
  License section in README.md, and `license = "MIT"` with
  `license-files` in `pyproject.toml` (build requirement raised to
  setuptools 77, the first release that reads the SPDX form).

- **2026-11-18 (--astro, Astro Starlight output):** Jon asked for an
  option that turns a book into an Astro Starlight site. `--astro` writes
  `astro/src/content/docs/*.md` (plain Markdown, `title` first in the front
  matter, file names made URL slugs), `astro.config.mjs` whose Starlight
  sidebar follows the book (nested books become nested groups), a home
  page listing the chapters, `src/content.config.ts` and `package.json`.
  A first `h1` equal to the title is dropped, since Starlight prints the
  title as the heading. Cross-chapter links point at page URLs. Checked by
  building every sample book with `--astro --images` using Astro 7.4.12
  and Starlight 0.43.1 (38 sites build; 4,166 links in page content, 5
  broken, all to one target the converter already doesn't anchor; TIFF
  images don't render, see TODO.md). Tests in `tests/test_astro.py`.

- **2026-11-18 (16 output decisions):** Jon approved 16 recommendations on
  how content should come out. Done: cross-references become links
  (heading slug, `<a id>` anchor, or another chapter's file) without "on
  page N", from the newly decoded anchor table, cross-reference records
  and target markers (5,426 of 5,437 found sources point at a marker in
  the same file); `<sup>`/`<sub>` from FM 7 font records' position byte and
  `~~ ~~` for formats named Strikethrough, underline dropped; run-in heads
  (line flag 0x80) joined as `**Head.** text`; `--tag-comments`; HTML tables
  for tables with straddles (row spans now read); bullets and numbers kept
  in cells; image links at the end of the file with `--images`; mid-line
  soft hyphens as U+00AD (hard spaces were already U+00A0); footnote
  paragraphs indented; a book's generated TOC kept for the text before its
  entries; `--refresh-insets`; `--show`/`--hide`. Unchanged by decision:
  the empty header row for tables with no heading row, unplaced tables at
  the end, resolved variable text, stored inset copies by default, and
  condition comments by default. Over the 580 readable samples, 298 outputs
  change (184 gain HTML tables, 111 links, 22 run-in joins); the only words
  lost are page numbers. Tests in `tests/test_recommendations.py`.

- **2026-11-17 (FM 10 test files, set P):** Jon saved the k01 to k11 test
  files in FM 10. Fixes, each checked against the k files and the 555
  older samples (no text lost anywhere): the text-frame object class is
  the file's own number, so it is now taken from the file (k03's body was
  empty); lines in the `40 00` form may hold `04`, a discretionary hyphen
  (k09 lost its last three paragraphs); byte `09` is a forced line break,
  not a tab (FM 7.2 and 10); FM 9+ tables are placed from table records
  and their anchors (k05; 73 more tables placed in the older samples);
  footnote text is read and written as Markdown footnotes (k04, FM 7.2
  and 10). New hooks `footnote_ref`, `footnote` and `line_break` in
  `markdown.py`; `Run.note` and `Document.footnotes` in the model. FM 9+
  character formats and conditions are still not named: the font records
  are found but the numbering has gaps that can't be predicted yet
  (FORMAT_NOTES "Next steps" 6). Tests in `tests/test_fm10_tests.py`.

- **2026-11-16 (TODO.md):** Jon asked for the gaps-and-pass-through list
  to live in the repo. `TODO.md` at the root has both tables (what doesn't
  work yet; what is passed through unconverted), brought up to date with
  PRs 17 to 22. Agents must keep it current (rule 4 above).

- **2026-11-16 (--fern layout):** Jon's follow-up: `--fern` now writes into
  a `fern/` folder in the output folder (`pages/` and `docs.yml` side by
  side), puts a commented-out `instances:` / `url:` placeholder at the top
  of `docs.yml`, and writes `fern.config.json` with a placeholder
  organization and Fern CLI version 5.216.0.

- **2026-11-15 (--fern, Fern Docs output):** Jon asked for an option that
  turns a book into a Fern Docs project. `--fern` writes each chapter as
  `pages/<name>.mdx` through a new `mdx` flavor and a `docs.yml` whose
  navigation follows the book (books inside books become nested sections;
  they were not expanded before, now also flattened into `index.md`).
  MDX rejects HTML comments, so conditional text and placeholders become
  `{/* */}` comments. Checked by compiling every page from Jon's sample
  books and single files with `@mdx-js/mdx` 3.1 (969 pages, none fail)
  and parsing each `docs.yml` as YAML. Tests in `tests/test_fern.py`.
  
- **2026-11-15 (FM7 course exercises, set O):** 37 FM 7.0 files, many in
  German. Umlauts, ß and German quotes („“) all decode right (FrameRoman),
  checked against a Windows text export of one chapter (127 of 132
  paragraphs match; the rest are headers and footers) and a German PDF
  (every line). Fixed: FM7 lines with flags-hi bit 0x04 (`06`, `46`) were
  rejected, and the lines after them with them; one exercise lost 45
  words. FM7 only, since FM 8 data matches those forms too. Also
  corrected the note on XMP years: every FM 10 and later file writes
  years since 1900, not only FM 14. Open: a generated TOC file that holds
  authored text is skipped in books; text in graphics (callouts) is not
  read; symbol-font characters come out as their Roman letter (an arrow
  in Symbol shows as Æ).

- **2026-11-15 (FrameMaker 14, set N):** Jon's first FM 14 files (three
  chapters with PDFs). Each chapter's first page was missing: FM 14 writes
  those lines with the 9.0 prefix `40 00` in a `40 01` file. The reader
  now accepts that form when the file's prefix is `40 01`, checked
  strictly and without consuming bytes. That also brings back text in 21
  older samples (cover pages, variable tables, a roadmap that had come out
  as master-page text) and loses none. The XMP dates in FM 2017 have
  years since 1900 (0117); the year is corrected. With that, every body
  line of the three PDFs is in the Markdown; table captions lose their
  autonumber ("Table 1:"). Still open: FM 14 paragraph tags (guessed; the
  format numbering is partly worked out in FORMAT_NOTES.md) and
  reference-page flows printed after the text (also in 25 older samples).

- **2026-11-15 (document properties as YAML front matter):** Jon asked for
  the document's metadata. Every FM 7 to 12 file holds an XMP packet (the
  dates always, Dublin Core fields once File Info is filled in), and FM 8
  and 9 files with File Info also have a key/value record near the start
  (MIF's PDFDocInfo), which can hold custom fields. `fm2md/metadata.py`
  reads both, the record winning, and the renderer writes `title`,
  `author`, `subject`, `keywords`, `copyright`, custom fields, `created`
  and `modified` as YAML front matter, leaving out empty fields.
  `--no-metadata` turns it off. Over the 498 samples: 485 get only the
  dates, 12 the author too, 1 title, author, subject and copyright; the
  record and the packet never disagree. Synthetic tests in
  `tests/test_metadata.py`.

- **2026-11-15 (FM7 lines with footnote references and flag 0x80):** From
  Jon's FM 7.2 outputs (set L). k04 lost all its body text after the title
  because lines holding a footnote reference have flags-hi `10`, which the
  reader didn't accept; k08 lost the paragraph after a run-in head because
  its line has flag bit 0x80, which the FM7/8 strict check rejected. Both
  are accepted now (`_FLAGS_HI`, `iter_lines`), with a synthetic test. Over
  the 498 older samples this recovers text in 26 files (mostly table cells
  and conditional text in set H) and loses none. Footnote text itself is
  still not output.

- **2026-11-15 (conditional text as HTML comments, sets L and M):** Jon
  asked for conditional text to be kept and marked, not dropped. The
  converter now reads the condition catalog and the condition number in
  font records, and writes shown conditional text between
  `<!-- condition="Name" -->` and `<!-- /condition -->`, hidden text inside
  a comment. FM8 hidden text goes back where FrameMaker took it out (its
  `+N` marker); FM7's goes at the end. Found along the way, from k01 and
  k02: the font-change escape code differs per file (any `1b <1-4><x0> XX
  1b`), and FM 7.2 numbers character catalog fonts after the fonts in use,
  so k02's character formats are now all right. Set M's missing first page
  (object type 0x1b) is back via the text-flow list. 151 of 498 sample
  outputs change, nearly all by gaining comments; set D still matches its
  MIFs and set M now matches 37 paragraphs (17 before).

- **2026-11-15 (--importFormats):** Jon asked for an option like DZBatcher's
  `ImportFormats`. `convert --importFormats [LETTERS=]FILE` accepts all
  twelve key letters, no letters meaning all; `--variables FILE` is now an
  alias for `v=FILE`. Only `v` changes the output: `c` and `x` need
  decoding that isn't done yet and warn when named; `p`, `f` and `t`
  (template formats) wait for a future stylesheet output; the rest are
  presentation and are accepted and ignored. New `fm2md/imports.py` and `tests/test_imports.py`; README has
  the letter table.

- **2026-11-15 (FM8 tags and hidden text, set M):** Jon's FM 8.0 document
  with its MIF. FM8 paragraph tags from the table and format records match
  the MIF on every paragraph, so `catalog.paragraph_tags` now returns them
  for FM8 when the formats' default fonts agree with the text's fonts on
  at least 60% of non-empty paragraphs (set G, whose slots are misaligned,
  agrees on 15% or fewer and keeps the guess; sets I and M pass). The MIF
  also showed where hidden conditional text goes: a flow tagged HIDDEN,
  listed in the binary's text-flow list. `fmtext.hidden_frames` finds it
  and its segments are no longer main flow. 30 of 498 sample outputs
  change (2 from tags, 28 from hidden text); set D still matches its MIF.

- **2026-11-15 (FM4, set K):** Jon chose to have FM4 text extraction built.
  `fm2md/fm4.py` reads FM4's line records (16.16 fixed-point positions and
  sizes, little-endian u16 flags, paragraph number, starting font and
  length), groups them into paragraphs, and keeps storage order. Against
  the four PDFs, 99.9% of PDF lines are in the output and 96% of adjacent
  paragraphs are in order. Tags are guessed: short one-line paragraphs
  set at least 1.5 times the body size are headings. Format records are
  found but not linked to lines yet. `read_document` sends FM4 here; FM 5
  and 6 are still refused.

- **2026-11-15 (FM9, set J):** Jon's FM 9.0 reference book, checked
  against the Word document it was made from (98% of that text is now
  found, up from 95%; the tags line up with its styles). Chapters there
  keep their first page under object type 0x02, which master- and
  reference-page frames share. The reading-order walk now takes 0x02
  segments, stops a flow at a segment that ends in 0b, drops non-main
  one-segment 0x02 flows, and ranks building-block reference pages last.
  This changes 181 of 498 sample files (first pages back, generated
  TOCs instead of reference pages, set I's first section back); against
  the PDFs, more text is found and less unknown text added. Set D still
  matches its MIF.

- **2026-11-15 (FM8 structured, set I):** First structured sample, an
  FM8 API reference with its PDF. Line records whose prefix has bit 0x80
  set (all versions) are now read; they were dropped, which lost table
  heading rows, links and, in this set, most function signatures (43 of
  486 sample files gain text). In FM8 files where object type
  0x03 (before a segment header) outnumbers 0x11, it is main flow, so the
  structured documents give their text (several were empty); no other
  sample file changes. Open: the long document's first
  section is still missing (reading-order start; see FORMAT_NOTES).
  Set D still matches its MIF.

- **2026-11-15 (FM7, set H):** Jon's large FM7 developer-docs set, checked
  against its XHTML output. Three fixes: object type 0x01 (a chapter's
  first text frame in some files) counts as main flow, so those chapters
  keep their first page; a second FM7 font escape `1b 01 90 XX 1b` (font
  XX, no offset) is decoded, which doubles bold/italic agreement with the
  XHTML (20 to 42 of 326 runs); format records with more than 32 tab stops
  are no longer skipped. First conditional-text sample: both variants are
  still output; see FORMAT_NOTES "Next steps". Set D still matches its MIF.

- **2026-11-15 (FM8):** First FM8 sample (set G, a 52-document book).
  FM8 uses the FM9 line layout (`40 00` prefix, FM9 object records) and its
  own font escape `1b 03 e0 XX 1b`; it was read as FM7 and gave almost no
  text. Also for all versions: line lengths over 127 bytes are two-byte
  compact indexes (they cut long lines short before), and candidates
  holding NUL bytes are rejected (binary data read as text). FM 9 to 12
  output loses 142 garbage characters and gains the text of long lines;
  FM10 reading order and tags are unchanged; set D still matches its MIF.
  FM8 tags stay guessed: the slot numbering doesn't line up yet.

- **2026-11-15 (FM7 text):** FM7 continuation lines with no header were
  dropped, so every wrapped paragraph lost its later lines (about half the
  text of real FM7 documents; Jon spotted it in the 07-long output). They
  are now read. Set D tags still match the MIF, and set F's recovered text
  matches the book PDF.

- **2026-11-15 (fiction set):** Jon's FM7 fiction anthology (set F) showed
  the format block match was too strict: display weights (0a, 0c) and
  nonzero block bytes 4 and 5 hid records and shifted every later format
  ID, so story text came out as reference-page tags. Loosened the match;
  set F tags now line up with their fonts, set D still matches its MIF,
  and one FM10 chapter's code and list paragraphs are corrected. Set F
  also confirms the catalog/in-use split in FM7. Open: some FM7 italic
  runs use fonts past the font list the reader finds (FORMAT_NOTES.md,
  "Next steps").

- **2026-11-15 (later):** Exact paragraph tags for FM 9, 10 and 12, from
  Jon's third sample set (FM10 books with PDFs). Same paragraph table and
  format numbering as FM7; the format record tail differs (FM10 and 12:
  one byte, six strings, seven measures; FM12 one more byte; FM9 uses the
  FM7 block) and table entries vary more (any unique-ID high byte, other
  types, two-byte values). Found how the file stores the catalog versus
  overrides: catalog records have no font index, and paragraphs point at
  separate in-use records, one per distinct set of properties, so an
  override is a second record under the same tag (FORMAT_NOTES.md,
  "Catalog and overrides"). FM 9+ character runs still `font-XX`: the font
  list is found but the index rule is not settled. Set D still matches its
  MIF and FM10 reading order is unchanged.

- **2026-11-15:** Exact FM7 tags and character formats, from Jon's
  controlled FM 7.2 set (13 one-change variants with MIF). New
  `fm2md/catalog.py`: paragraph table, format IDs, font records. The FM7
  font escape `1b 00 09 XX 1b` is decoded (font XX - 0xc4); unnamed fonts
  become Bold, Italic or BoldItalic (new default mapping). Paragraph IDs
  use a different two-byte integer form from object IDs (`read_index`),
  which fixes the paragraph link in long files. FM7 candidates holding NUL
  bytes are rejected (a false line in format data), and reference-page
  mapping tables are left out when their tags are known. All set D files
  match their MIF; FM10 reading order is unchanged. Anchors, variables,
  cross-references and insets already matched the MIF. FM 9+ tags are
  still guessed (the table reading agrees only half the time there). No
  conditional-text sample yet.

- **2026-11-14:** Tables, variables, images, insets and reading order,
  from the existing samples. Segment sequence numbers wrap at 127, so the
  flow is now walked (`flow_chains`) instead of sorted; the segment header
  is parsed in general form (three integer lists); a line-header length
  that leaves a header before it is preferred. Reading order on the FM10
  samples: 99.1% (the scorer also handles repeated text now). Tables: row
  records and cell headers decoded, rendered as pipe tables with title row
  and heading rows; placed from the row IDs in body segment headers (129
  of 164 in set B), otherwise appended with a note. Variables: definitions
  decoded, `convert --variables` replaces stale text. Images:
  `convert --images` saves embedded TIFF/PNG. Text insets need no code:
  the stored copy is complete. Still open: anchor-to-object lookup, the
  paragraph-to-format link, FM7 inline fonts.

- **2026-11-14:** FM7 support, from Jon's controlled reference document.
  FM7 line records start `00 00`, so `iter_lines` now checks FM7/8
  candidates against the surrounding structure instead of taking every
  match; FM7 object type 0x03; the 14-byte FM7 paragraph format block.
  FM7 text, formats and tag guesses now work; inline font changes
  (`1b 00 HH LL`) are not mapped yet. FM10 reading order unchanged
  (92.7%). Synthetic FM7 tests added. Sample content stays out of git.

- **2026-11-14:** Third format pass, and `convert` now writes Markdown.
  Moved decoding into `fm2md/fmtext.py` (`tools/fmflow.py` now wraps it).
  Findings: line field 0x02 is the font index, delta-coded against the
  previous header; `40 11` line prefixes (generated lists); a third
  segment-header tail; object records are a 4-byte unique ID plus type;
  table-cell segments and their header; escapes are
  `ESC <kind> <1-2 bytes> ESC`; FM9 text is UTF-8; paragraph format
  records parsed to name and default font. Reading order on the FM10
  samples went from 84% to 92.7% in order, mostly by keeping table cells
  out of the main flow. The paragraph-to-format link is still unknown, so
  tags are guessed from fonts; FORMAT_NOTES.md lists what was ruled out.

- **2026-11-14:** Second format pass on 11 sample books with PDFs (FM 7, 9,
  10). Added `fm2md/book.py` and book support in `convert` and `info`
  (chapter order, generated components skipped, `index.md`). Added the
  `tools/fmflow.py` reading-order prototype and its PDF-based scoring.
  FORMAT_NOTES.md now covers delta-coded records, segment sequence numbers,
  book structure, versions, and first notes on variables, cross-references
  and insets. Recorded Jon's design direction in Purpose.
- **2026-11-14:** Explored the first FrameMaker 12 sample. Recorded the file
  layout, UTF-8 text, length-prefixed strings and the per-line text record
  (`40 01 02 flags len text`) in FORMAT_NOTES.md. Added `fmexplore.py lines`.
  Reading order and tag references are still unknown.
- **2026-11-14:** Started the converter from Jon's handoff doc: CLI
  (`convert`, `tags`, `info`), signature detection, IR, JSON/TOML style
  mapping, plain Markdown renderer, `tools/fmexplore.py`, unittest suite,
  `FORMAT_NOTES.md` and `.claude/docs/architecture.md`. Recorded the input
  format (binary .fm/.book, not MIF), output flavor (plain Markdown) and the
  clean-room and stdlib-only constraints. Text extraction waits on samples.
- **2026-11-14:** Stated that `fm` means Adobe FrameMaker in the Purpose
  section.
- **2026-11-14:** Added this AGENTS.md and the `.claude/docs/` folder for
  agent-maintained documentation.
