# fm-to-md

`fm2md` converts Adobe FrameMaker binary documents (`.fm`) and books (`.book`)
to Markdown. It reads the binary format directly, so FrameMaker is not needed.
It uses only the Python standard library.

**Status:** early proof of concept. `convert` writes the main text flow of
FrameMaker 7 to 12 documents and books in reading order, with character
formatting and tables. Paragraph tags are read exactly for FrameMaker 7
and 9 to 12 (a few paragraphs, mostly on covers, fall back to a guess from
their font); FrameMaker 8 tags are exact in smaller files and guessed in
files where they can't be checked. Hidden conditional text is left out. Character formats (named
ones, plus Bold, Italic and BoldItalic for manual overrides) are read
exactly for 7; for 8 to 12 they are named `font-XX`. Some tables can't be placed yet and
are written at the end of the file after a comment. FrameMaker 4 files
get their text only: paragraphs in stored order, with headings guessed from
text size. Anchored frames are
skipped; embedded images can be saved but are not placed in the text. See
[FORMAT_NOTES.md](FORMAT_NOTES.md).

## Usage

Requires Python 3.13 or later.

```sh
python3 -m fm2md info chapter1.fm                 # version and basic structure
python3 -m fm2md tags chapter1.fm                 # paragraph and character tags used
python3 -m fm2md convert chapter1.fm -o out/      # writes out/chapter1.md
python3 -m fm2md convert manual.book -o out/ --config styles.toml
python3 -m fm2md info manual.book                 # chapters in book order
python3 -m fm2md convert manual.book -o out/ --variables vars.fm   # use a shared variable file's values
python3 -m fm2md convert chapter1.fm -o out/ --images             # also save embedded images
```

`--variables` can be repeated; a later file wins. It replaces variable text
that is out of date in the document with the definition from the variable
file, as FrameMaker's "import variables" does before a book is printed.
`--images` writes embedded TIFF and PNG images to `<name>-images/`.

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
