# Architecture

How a file moves through `fm2md`, and why it is split this way.

```
.fm bytes ──► signature.py ──► reader.py ──► model.Document ──► markdown.py ──► .md
                (version)       (binary       (format-neutral    (flavor
                                 decoding)      IR)                renderer)
                                                     ▲
                                  config.py (StyleMap: tag → Markdown kind)
```

## Modules

- `fm2md/signature.py`: reads the leading `<Keyword version>` and classifies the
  file (binary document, binary book, MIF, unknown). Every entry point starts
  here so version-specific decoding can branch on `Signature.major_version`.
- `fm2md/fmtext.py`: binary text decoding (FORMAT_NOTES.md explains each
  rule). `iter_lines` finds line records and decodes their delta-coded
  headers; `segments` groups lines and marks table cells and the HIDDEN
  flow (`text_flows`, hidden conditional text, put back at its markers by
  `flow_items`); `flow_chains`
  walks body segments in reading order (sequence numbers wrap, so they
  can't be sorted); `table_rows` reads table row records; `flow_items`
  yields paragraphs and tables in order, with variable replacement;
  `embedded_images` extracts images; `decode_runs` turns a line into
  `(text, font)` runs; `paragraph_formats` and `TagGuesser` read format
  records and guess a paragraph's tag from its font. Version differences
  (line prefix, text encoding) are keyed on the major version here.
- `fm2md/fm4.py`: FrameMaker 4 text, a separate binary family (fixed-width
  little-endian fields). `lines` finds line records, `paragraphs` groups
  them by paragraph number in storage order, `decode_runs` handles the
  `1b 08 XX 1b` font escapes, and `guess_tags` picks headings by text size.
  `reader.decode_fm4` builds the Document; FM 5 and 6 are still refused.
- `fm2md/catalog.py`: exact paragraph tags (FM 7 and 9 to 12) and
  character formats (FM 7). `paragraph_table` maps
  paragraph IDs to format slots, `format_ids` numbers the paragraph format
  records, `paragraph_tags` joins the two, and `font_records` and
  `character_tag` name character runs (format name, or Bold, Italic,
  BoldItalic for overrides). The format record tail differs by version
  (`_record_skip` takes the major version); `font_records` returns empty
  for FM 8 and later; `conditions`, `font_conditions` and `condition_name`
  read the condition catalog and which fonts carry a condition. `paragraph_tags` checks FM 8 results against the
  text's fonts and returns empty when they disagree.
- `fm2md/reader.py`: binary `.fm` → `Document`, on top of `fmtext` and
  `catalog`. Names paragraphs with the exact tag when `catalog` has one,
  else the guessed tag (or `font-XX`), and character runs from the font
  records, else `font-XX`; records guesses in `Document.tag_notes`, leaves
  out reference-page mapping tables, builds `Table` blocks,
  and reads shared variable files (`read_variables`). Rejects MIF, books and versions before 7.
- `fm2md/metadata.py`: document properties for YAML front matter.
  `document_info` merges the File Info key/value record near the start of
  the file (`info_record`, which also carries custom fields) with the XMP
  packet (Dublin Core fields and the creation and modification dates);
  `front_matter` writes the YAML. `reader.decode` stores the result in
  `Document.metadata`, and `MarkdownRenderer.front_matter` writes it first.
- `fm2md/imports.py`: `--importFormats` / `--variables`. Parses the key
  letters (`parse_spec`), and `run` reads the files in order and returns
  what the reader uses (variables so far), logging the letters it skips.
- `fm2md/model.py`: the IR. `Document` → `blocks` (each a `Paragraph` with a
  paragraph tag and `Run`s with optional character tags, a `Table` of
  `TableCell`s, or a `Placeholder` for notes and out-of-scope objects), plus
  `footnotes` (number and paragraphs; a `Run` with `note` set marks the
  reference), and `insets` (with `--refresh-insets`). A `Run` with `xref`
  set is a cross-reference's text; `Paragraph.targets` lists the
  cross-reference targets in it, and `Paragraph.run_in` marks the paragraph
  after a run-in head. Tag names are
  kept raw; mapping happens at render time so `fm2md tags` can list them.
- `fm2md/config.py`: `StyleMap`, built from `DEFAULT_CONFIG` with an optional
  JSON/TOML file merged over it. Unknown tags fall back to `p`/`plain` and are
  logged once each.
- `fm2md/markdown.py`: `MarkdownRenderer` (plain Markdown; conditional text as
  HTML comments through the `condition_*` hooks). Flavors subclass it
  and override hooks (`escape`, `inline`, `heading`, `code_block`, `front_matter`,
  `placeholder`, `comment`, `line_break`, `footnote_ref`, `footnote`, `link`,
  `target_anchor`, `run_in_head`, `images_section`, `html_table`); register them in `FLAVORS` so `--flavor` picks them up.
  Inside `html_table`, `_html` is set and `escape`, `inline` and `link`
  write HTML instead of Markdown. `anchors(doc)` names each
  cross-reference target's anchor; `external` and `referenced` are set by
  `convert` for links between a book's chapters.
  Consecutive code paragraphs become one fenced block; consecutive list
  paragraphs of the same kind become one list.
- `fm2md/markdown.py` also has `MdxRenderer` (flavor `mdx`), which keeps
  the Markdown but writes comments as `{/* */}`, escapes braces and
  self-closes `<br />` so the output compiles as MDX.
- `fm2md/fern.py`: `Page`/`Section` navigation entries, `page_title`, and
  `docs_yml`, which writes Fern's `docs.yml`, and `CONFIG_JSON` for `fern.config.json`; both go in `OUTPUT/fern/`. `cli.cmd_convert --fern` walks
  the book tree (`_book_tree`) after all files are read, building the
  navigation.
- `fm2md/astro.py`: `Page`/`Group` sidebar entries, `page_slug` (file
  name as Astro slugs it), `astro_config` (`astro.config.mjs`),
  `index_md`, `package_json` and `CONTENT_CONFIG`; all go in
  `OUTPUT/astro/`. `cli.cmd_convert --astro` renders plain Markdown into
  `astro/src/content/docs/`, puts the page title first in each document's
  front matter, sets `renderer.title_in_front_matter` (a first `h1` equal
  to the title is dropped), and calls `_link_book(..., site=True)` so
  links between chapters go to `../<slug>/#anchor`.
- `fm2md/book.py`: binary `.book` → ordered `Component` list (path plus
  generated type, if any). Paths come from FrameMaker's `<c>`/`<u>` form
  and are resolved relative to the book's folder.
- `fm2md/cli.py`: `convert`, `tags`, `info`. `_inputs` expands a book into
  its non-generated chapters; `convert` reads every chapter first
  (`_read_one`, which also applies `--show`/`--hide`), links
  cross-references across them (`_link_book`), then writes one `.md` per
  chapter (`_write_one`) and an `index.md` in book order. A generated TOC
  is kept only for text before its entries (`_drop_toc_entries`).
- `tools/fmexplore.py`: research helpers for Phase 1 (hex dump, strings, diff,
  find, common strings, text lines). Not part of the shipped tool.
- `tools/fmflow.py`: research views over `fmtext` (paragraphs with guessed
  tags, segments) and `eval`, which scores reading order against text
  extracted from a PDF.

## Error handling

Out-of-scope content must never crash conversion. Where the reader knows
the position of something it can't convert, it emits a `Placeholder` and the
renderer writes `<!-- fm2md: <kind> not converted -->`. A table whose
place in the text is unknown is written at the end of the document after a
note comment, so its content is kept.
Per-file failures are logged and the exit code is 1; other files in a book
still convert.
