# AGENTS.md

Guidance for AI coding agents (Claude Code and others) working in this repository.
Read this file before making changes, and keep it current as you work.

## Project status

Proof of concept, between Phase 1 (format exploration) and Phase 2 (text
extraction). The CLI, style-mapping config, Markdown renderer, book parsing
and test suite exist. `convert` reads books (chapter order works on all
sample books) but cannot extract a document's text yet: a research
prototype in `tools/fmflow.py` recovers reading order for about 84% of
paragraphs in FM10 samples, but paragraph tags are not decoded. See
FORMAT_NOTES.md. The plan, constraints and phases come from Jon's handoff
doc ("FrameMaker to Markdown Converter: Handoff").

## Purpose

A converter from Adobe FrameMaker documents (`fm`) to Markdown (`md`).

- **Input format:** binary FrameMaker `.fm` documents and `.book` files,
  versions 6 to 12, read directly. FrameMaker is not available and MIF
  exports are not used; MIF input is detected and rejected with a message.
- **Output flavor:** plain Markdown, one `.md` per `.fm`. For a book, also a
  simple index linking the chapters in order (not built yet). Keep the
  renderer easy to extend with other flavors later.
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

Pipeline: `signature.py` (classify file, read version) → `reader.py` (binary
→ IR) → `model.Document` → `markdown.py` (render), with `config.py`
supplying the tag → Markdown mapping. Details and rationale:
[.claude/docs/architecture.md](.claude/docs/architecture.md).

- **Intermediate representation:** `Document` holds `Paragraph`s (raw
  paragraph tag + `Run`s with raw character tags) and `Placeholder`s for
  unconverted objects. Tags stay raw so `fm2md tags` can list them.
- **Entry points:** `python3 -m fm2md` / the `fm2md` console script, with
  `convert`, `tags` and `info` subcommands (`fm2md/cli.py`).
- **Books:** `fm2md/book.py` reads the component list in book order.
  `convert` skips generated components (TOC, index, lists), converts the
  rest one `.md` per `.fm` (deduplicating file names), keeps going when one
  chapter fails, and writes `index.md` linking the chapters in order.
  `info` on a book lists its components.
- **Mapping rules:** `fm2md/config.py`. Paragraph kinds: `h1`..`h6`, `p`,
  `ul`, `ol`, `code`, `quote`, `skip`. Character kinds: `bold`, `italic`,
  `bold-italic`, `code`, `plain`. A JSON or TOML file merges over
  `DEFAULT_CONFIG`; unmapped tags are logged once and rendered as plain.
- **Format knowledge:** everything learned about the binary format goes in
  [FORMAT_NOTES.md](FORMAT_NOTES.md) at the repo root, the project's main
  record. Update it with every finding, naming the samples it was checked on.
- **Directory layout:**
  - `fm2md/`: the converter package (shipped).
  - `tools/`: research scripts, not shipped: `fmexplore.py` (hex dumps,
    strings, diffs, text lines) and `fmflow.py` (reading-order prototype
    with an `eval` command that scores against PDF text).
  - `tests/`: unittest suite.
  - `samples/`: local sample `.fm`/`.book`/PDF files, git-ignored.
    **Jon's rule: never commit sample files**, and never copy their content
    (text, excerpts) into tests, fixtures or docs. Tests use synthetic bytes.

## Tools and dependencies

- **Python 3.13+** (the handoff says to target the current release; 3.13 is
  what the dev environment has). `tomllib` needs 3.11+.
- **No runtime dependencies.** Packaging is `pyproject.toml` with setuptools;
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
