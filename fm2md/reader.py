"""Read a binary FrameMaker document into the intermediate model.

The decoding is in fm2md.fmtext (see FORMAT_NOTES.md). This module turns its
paragraphs and font runs into model.Paragraph and model.Run.

Tag names are provisional. How a paragraph points at its paragraph format is
not decoded yet, so the paragraph tag is guessed from the paragraph's main
font. Character formats are named by font index (``font-19``) until their
names are decoded; map those names in the config file like any other tag.
"""

from __future__ import annotations

import logging
from pathlib import Path

from fm2md import fmtext
from fm2md.model import Document, Paragraph, Placeholder, Run, Table, TableCell
from fm2md.signature import NotFrameMakerError, parse_signature

log = logging.getLogger(__name__)

UNKNOWN_TAG = "font-{font}"


class UnsupportedFileError(Exception):
    pass


class NotImplementedYetError(Exception):
    """The file is valid but the reader can't decode it yet."""


def font_tag(font: int | None) -> str:
    return "font-none" if font is None else UNKNOWN_TAG.format(font=font)


def read_document(path: str | Path, variables: dict[str, str] | None = None) -> Document:
    path = Path(path)
    data = path.read_bytes()
    sig = parse_signature(data)
    if sig.kind == "mif" or sig.kind == "mif-book":
        raise UnsupportedFileError(f"{path}: MIF input is not supported; this tool reads binary .fm files")
    if sig.kind == "book":
        raise UnsupportedFileError(f"{path}: this is a book file; pass it to 'convert' as a book")
    if sig.kind != "document":
        raise NotFrameMakerError(f"{path}: unrecognised signature <{sig.keyword} {sig.version}>")
    if sig.major_version is None or sig.major_version < 7:
        raise NotImplementedYetError(f"{path}: FrameMaker {sig.version} files are not supported yet")
    return decode(data, str(path), sig.version, variables)


def read_variables(paths: list[str | Path]) -> dict[str, str]:
    """User variable definitions from shared variable files; later files win."""
    out: dict[str, str] = {}
    for path in paths:
        try:
            out.update(fmtext.user_variables(Path(path).read_bytes()))
        except fmtext.FormatError as e:
            raise NotFrameMakerError(f"{path}: {e}") from e
    return out


def decode(data: bytes, source: str = "<data>", version: str = "", variables: dict[str, str] | None = None) -> Document:
    """Build a Document from the bytes of a binary .fm file.

    ``variables`` (name to text) override the variable text stored in the file.
    """
    try:
        items = fmtext.flow_items(data, variables)
        guesser = fmtext.TagGuesser.from_data(data)
    except fmtext.FormatError as e:
        raise NotFrameMakerError(f"{source}: {e}") from e
    doc = Document(source=source, version=version)

    def paragraph(rp: fmtext.RawParagraph) -> Paragraph:
        font = rp.main_font()
        tag = guesser.guess(font)
        if tag:
            others = [n for n in guesser.candidates(font) if n != tag]
            note = f"guessed from font {font}"
            if others:
                note += "; same font as " + ", ".join(others)
        else:
            tag = font_tag(font)
            note = "no paragraph format with this font"
        doc.tag_notes.setdefault(tag, note)
        runs = []
        for text, f in rp.runs:
            char = None if f == font else font_tag(f)
            if char:
                doc.tag_notes.setdefault(char, "character font, name not decoded yet")
            runs.append(Run(text, char))
        return Paragraph(tag, runs)

    tables = unplaced = 0
    for item in items:
        if isinstance(item, fmtext.RawTable):
            rows = [
                [TableCell([paragraph(p) for p in c.paragraphs], c.colspan, c.hidden) for c in row]
                for row in item.rows
            ]
            if any(c.paragraphs for row in rows for c in row):
                if not item.anchored:
                    unplaced += 1
                    doc.blocks.append(Placeholder("note", "the place of the next table in the text is unknown"))
                doc.blocks.append(Table(rows, item.heading_rows))
                tables += 1
        elif item.text.strip():
            doc.blocks.append(paragraph(item))
    doc.images = fmtext.embedded_images(data)
    if tables:
        log.info("%s: %d tables converted", source, tables)
    if unplaced:
        log.warning("%s: %d tables put at the end (their place in the text is unknown)", source, unplaced)
    return doc
