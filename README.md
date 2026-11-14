# fm-to-md

`fm2md` converts Adobe FrameMaker binary documents (`.fm`) and books (`.book`)
to Markdown. It reads the binary format directly, so FrameMaker is not needed.
It uses only the Python standard library.

**Status:** early proof of concept. `convert` writes the main text flow of
FrameMaker 8 to 12 documents and books in reading order, with character
formatting. Paragraph tags are guessed from fonts for now, character formats
are named `font-XX`, and tables, frames and images are skipped. See
[FORMAT_NOTES.md](FORMAT_NOTES.md).

## Usage

Requires Python 3.13 or later.

```sh
python3 -m fm2md info chapter1.fm                 # version and basic structure
python3 -m fm2md tags chapter1.fm                 # paragraph and character tags used
python3 -m fm2md convert chapter1.fm -o out/      # writes out/chapter1.md
python3 -m fm2md convert manual.book -o out/ --config styles.toml
python3 -m fm2md info manual.book                 # chapters in book order
```

For a book, `convert` writes one `.md` per chapter plus `index.md` linking
them in order. Generated files (table of contents, index, lists) are skipped.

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

[character]          # bold, italic, bold-italic, code, plain
Emphasis = "italic"
Command = "code"
```

Tags with no mapping are logged as warnings and written as plain text.

Until the converter can read every tag name, run `fm2md tags` first. It
shows each paragraph tag with how it was found (for example "guessed from
font 32"), and names character formats and unmatched paragraphs by font
index. Map those names like any other tag:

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
