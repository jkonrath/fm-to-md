# fm-to-md

`fm2md` converts Adobe FrameMaker binary documents (`.fm`) and books (`.book`)
to Markdown. It reads the binary format directly, so FrameMaker is not needed.
It can also export a FrameMaker book into a Fern or Astro Starlight website.

This is an attempt at a clean-room implementation without using any Adobe documentation or IP, or any third-party tools that have already reverse-engineered FrameMaker.

## Status

This is an early proof of concept. 

* `convert` writes the main text flow of
FrameMaker 7 to 12 documents and books in reading order, with character
formatting and tables. 
* Paragraph tags are read exactly for FrameMaker 7
and 9 to 12 (a few paragraphs, mostly on covers, fall back to a guess from
their font); FrameMaker 8 tags are exact in smaller files and guessed in
files where they can't be checked.
* Conditional text is marked with HTML
comments that name the condition; hidden text is kept inside a comment. 
* Character formats (named
ones, plus Bold, Italic, BoldItalic, Superscript and Subscript for manual overrides) are read
exactly for 7; for 8 to 12 they are named `font-XX`.
* Some tables can't be placed yet and
are written at the end of the file after a comment. 
* Limited testing was done with FrameMaker 4 and 14.
FrameMaker 4 files get their text only: paragraphs in stored order, with headings guessed from
text size. 
* Anchored frames are
skipped; embedded images can be saved but are not placed in the text. 
* See [FORMAT_NOTES.md](FORMAT_NOTES.md) and [TODO.md](TODO.md) for more details.

## Usage

Requires Python 3.13 or later.

```sh
python3 -m fm2md info chapter1.fm                 # version and basic structure
python3 -m fm2md tags chapter1.fm                 # paragraph and character tags used
python3 -m fm2md convert chapter1.fm -o out/      # writes out/chapter1.md
python3 -m fm2md convert manual.book -o out/ --config styles.toml
python3 -m fm2md info manual.book                 # chapters in book order
python3 -m fm2md convert manual.book -o out/ --importFormats vars.fm    # import definitions from another file
python3 -m fm2md convert manual.book -o out/ --importFormats=v=vars.fm  # variables only (same as --variables vars.fm)
python3 -m fm2md convert chapter1.fm -o out/ --images             # also save embedded images
python3 -m fm2md convert manual.book -o out/ --fern               # a Fern Docs project in out/fern/
python3 -m fm2md convert manual.book -o out/ --astro              # an Astro Starlight site in out/astro/
```

`--importFormats [LETTERS=]FILE.fm` imports definitions from another
FrameMaker file before converting, like DZBatcher's `ImportFormats
[-pflcvrtxkmBO] fromfile`. With no letters it imports everything. Put the
letters before an `=`, with or without DZBatcher's leading dash
(`--importFormats=-vx=vars.fm`; write it with `=` after the option, since
a value that starts with `-` would be read as an option). The option can be
repeated, and a later file wins. `--variables FILE.fm` is kept and means
`--importFormats=v=FILE.fm`.

| Letter | Imports | In the Markdown output |
| --- | --- | --- |
| `v` | variable definitions | applied: stale variable text is replaced, as FrameMaker's "import variables" does before a book is printed |
| `c` | cross-reference formats | not supported yet (cross-references keep the text stored in the document); warns when named |
| `x` | conditional text settings | not supported yet (show/hide settings are not decoded); warns when named |
| `p` | paragraph formats | no effect yet: see below |
| `f` | character formats | no effect yet: see below |
| `t` | table formats | no effect yet: see below |
| `B` | manual page breaks | no effect: presentation |
| `k` | color definitions | no effect: presentation |
| `l` | page and column layouts | no effect: presentation |
| `m` | math definitions | no effect: presentation |
| `O` | format overrides | no effect: presentation |
| `r` | reference pages | no effect: presentation |

Run with `-v` to see which letters were skipped and why.

`p`, `f` and `t` force a template's formats onto the document, as
FrameMaker does to keep every chapter of a book alike: if the document's
Head1 is italic Helvetica and the template's is bold Calibri, the
template's wins. Tag names don't change, and plain Markdown has no place
for fonts or spacing, so these letters change nothing yet. A later version
may write the imported formats out as a stylesheet (for example `.css`)
next to the Markdown.
`--images` writes embedded TIFF and PNG images to `<name>-images/` and
lists links to them at the end of the Markdown file (their place in the
text isn't decoded yet).

`--tag-comments` puts `<!-- tag: Name -->` on the line before each
paragraph whose tag isn't mapped (see Style mapping), so the tag isn't lost.

`--refresh-insets` reads each text inset from its source file, the way
FrameMaker updates an inset, instead of using the copy stored in the
document (the default). A source that can't be read keeps the stored copy.

`--show A,B` and `--hide C` build one version of conditional text, like
FrameMaker's Show/Hide: text in a shown condition comes out as plain text,
text in a hidden one is left out, and other conditions keep the state they
were saved in. Both options can be repeated. Without them, conditional text
is kept with HTML comments that name the condition.

`--fern` writes a [Fern Docs](https://buildwithfern.com/learn/docs) project
instead of plain Markdown, in a `fern/` folder inside the output folder:
each chapter becomes `fern/pages/<name>.mdx`, `fern/docs.yml` holds the
left-nav navigation in book order, and `fern/fern.config.json` names a
placeholder organization (`your-org-here`) and Fern CLI version. The book is one
section; a book inside the book becomes a nested section. A page's title is
its first paragraph mapped to `h1` (see Style mapping), else the File Info
title, else the file name. Pages with the same title in one section get a
`slug` from their file name. The output is MDX, so comments (conditional
text, placeholders) are written as `{/* ... */}` instead of HTML comments,
`{` and `}` in text are escaped, table cell breaks are `<br />`, and a
paragraph that starts with the word "import" or "export" gets a character
reference so MDX doesn't read it as code. `index.md` is not written. Before publishing, set your
organization in `fern.config.json` and uncomment the `instances:` entry at
the top of `docs.yml`, with your docs URL.
`--flavor mdx` gives the same MDX pages without the Fern project around them.

`--astro` writes an [Astro Starlight](https://starlight.astro.build/) site
in an `astro/` folder inside the output folder:

- each chapter becomes `astro/src/content/docs/<slug>.md`, plain Markdown.
  The file name is the chapter's file name as a URL slug (lower case,
  punctuation dropped, spaces to hyphens, no leading `_`, which Astro would
  skip), so the page is served at `/<slug>/`;
- `astro/astro.config.mjs` sets up Starlight with the book's name as the
  site title and a `sidebar` in book order: the book is one group, and a
  book inside the book becomes a nested group;
- `astro/src/content/docs/index.md` is the home page, listing the chapters;
- `astro/src/content.config.ts` and `astro/package.json` complete the
  project, so `cd out/astro && npm install && npm run build` (or
  `npm run dev`) builds it.

Each page's front matter starts with `title` (Starlight requires one),
chosen as for `--fern`. Starlight shows the title as the page heading, so a
first `h1` with the same text is left out of the body. Cross-references
between chapters link to page URLs (`../<slug>/#anchor`). `--astro` can't
be combined with `--fern` or `--flavor mdx`.

Each Markdown file starts with YAML front matter from the document's
properties: `title`, `author`, `subject`, `keywords` and `copyright` from
File > File Info, any custom File Info fields (names lowercased, spaces as
`_`), and the `created` and `modified` dates. Empty fields are left out.
FrameMaker 4 files have none. `--no-metadata` leaves the front matter out.

```yaml
---
title: "Installation Guide"
author: "A. Writer"
created: 2013-05-17T12:09:56.0Z
modified: 2013-05-17T17:48:06.0Z
---
```

For a book, `convert` writes one `.md` per chapter plus `index.md` linking
them in order. Generated files (index, lists) are skipped. A generated
table of contents is skipped too, unless it holds text before its entries
(an introduction); then that text is kept and the entries are dropped.

### How content comes out

- **Cross-references** become links to their target, without the page
  number: `see [“Installing”](#installing)`. A heading target is linked by
  its slug (as GitHub makes it); any other paragraph gets an anchor
  `<a id="xref-<marker id>"></a>`. Targets in other chapters of a book link
  to that chapter's file. Where the target isn't known, the text is kept
  without the page number and without a link.
- **Superscript, subscript, strikethrough:** `<sup>`, `<sub>` and `~~ ~~`.
  Underline is dropped (the text stays).
- **Run-in heads** join the paragraph after them: `**Note.** Text...`.
- **Tables** are pipe tables. A table with straddled cells is written as an
  HTML table, with `colspan` and `rowspan`. A table with no heading row gets
  an empty header row. Lists inside a cell keep a bullet (•) or their number.
  Tables whose place in the text isn't known go at the end of the file.
- **Footnotes** are GFM footnotes; a footnote's later paragraphs are indented.
- **Hard spaces** are U+00A0 and soft hyphens in mid-line U+00AD.
- **Variables** and text insets keep the text stored in the document.

Or `pip install .` and run `fm2md …`.

## Style mapping

FrameMaker tag names are custom, so a config file maps them to Markdown. It
is TOML or JSON and only needs the tags that differ from the built-in defaults
(see `fm2md/config.py`):

```toml
[paragraph]          # h1..h6, p, ul, ol, code, quote, skip
ChapterTitle = "h1"
Step = "ol"
Example = "code"

[character]          # bold, italic, bold-italic, code, sup, sub, strike, plain
Emphasis = "italic"
Command = "code"
```

Tags with no mapping are logged as warnings and written as plain text.

Run `fm2md tags` first. For FrameMaker 9 to 12 files it shows each
paragraph tag with how it was found (for example "guessed from font 32"),
and names character formats and unmatched paragraphs by font index. Map
those names like any other tag:

```toml
[paragraph]
SectionHead = "h2"
"font-4" = "h1"

[character]
"font-19" = "italic"
"font-14" = "bold"
```

## Tests

```sh
python3 -m unittest discover -s tests -t .
```

## License

fm2md is released under the [MIT License](LICENSE). Copyright (c) 2026 Jon
Konrath.
