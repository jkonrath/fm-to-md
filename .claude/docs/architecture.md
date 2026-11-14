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
- `fm2md/reader.py`: binary `.fm` → `Document`. Currently stops after the
  signature with `NotImplementedYetError`. Phase 2 work goes here; if
  versions differ a lot, split per-version decoders into a `fm2md/formats/`
  package and dispatch on the major version.
- `fm2md/model.py`: the IR. `Document` → `blocks` (each a `Paragraph` with a
  paragraph tag and `Run`s with optional character tags, or a `Placeholder`
  for out-of-scope objects such as tables and anchored frames). Tag names are
  kept raw; mapping happens at render time so `fm2md tags` can list them.
- `fm2md/config.py`: `StyleMap`, built from `DEFAULT_CONFIG` with an optional
  JSON/TOML file merged over it. Unknown tags fall back to `p`/`plain` and are
  logged once each.
- `fm2md/markdown.py`: `MarkdownRenderer` (plain Markdown). Flavors subclass it
  and override hooks (`escape`, `inline`, `heading`, `code_block`,
  `placeholder`); register them in `FLAVORS` so `--flavor` picks them up.
  Consecutive code paragraphs become one fenced block; consecutive list
  paragraphs of the same kind become one list.
- `fm2md/book.py`: binary `.book` → ordered `Component` list (path plus
  generated type, if any). Paths come from FrameMaker's `<c>`/`<u>` form
  and are resolved relative to the book's folder.
- `fm2md/cli.py`: `convert`, `tags`, `info`. `_inputs` expands a book into
  its non-generated chapters; `convert` writes one `.md` per chapter and an
  `index.md` in book order.
- `tools/fmexplore.py`: research helpers for Phase 1 (hex dump, strings, diff,
  find, common strings, text lines). Not part of the shipped tool.
- `tools/fmflow.py`: reading-order prototype (segments sorted by sequence
  number) with a PDF-text scoring command. Once paragraph tags are decoded,
  its logic moves into `reader.py`.

## Error handling

Out-of-scope content must never crash conversion: the reader emits a
`Placeholder` and the renderer writes `<!-- fm2md: <kind> not converted -->`.
Per-file failures are logged and the exit code is 1; other files in a book
still convert.
