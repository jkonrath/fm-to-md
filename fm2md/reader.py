"""Read a binary FrameMaker document into the intermediate model.

The decoding is in fm2md.fmtext (see FORMAT_NOTES.md). This module turns its
paragraphs and font runs into model.Paragraph and model.Run.

Paragraph tags are exact, read from the paragraph table (fm2md.catalog),
for FM 7 and 9 to 12. For FM 8, and paragraphs the table misses, the tag is
guessed from the paragraph's main font. FM7 character runs get the
character format's name, or Bold, Italic or BoldItalic for an unnamed
override; FM 8 and later runs are named by font index (``font-19``). Map those names in the config
file like any other tag. FM4 files go through fm2md.fm4: text only, tags guessed from text size.
"""

from __future__ import annotations

import logging
from pathlib import Path

from fm2md import catalog, fm4, fmtext, metadata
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
    if sig.major_version == 4:
        return decode_fm4(data, str(path), sig.version)
    if sig.major_version is None or sig.major_version < 7:
        raise NotImplementedYetError(f"{path}: FrameMaker {sig.version} files are not supported yet")
    return decode(data, str(path), sig.version, variables)


def decode_fm4(data: bytes, source: str = "<data>", version: str = "4.0") -> Document:
    """Build a Document from an FM4 file: text in storage order, tags guessed from text size."""
    paras = fm4.paragraphs(data)
    doc = Document(source=source, version=version)
    for p, tag in zip(paras, fm4.guess_tags(paras)):
        doc.tag_notes.setdefault(tag, "FM4: guessed from text size")
        main = p.main_font()
        runs = []
        for text, f in p.runs:
            char = None if f == main else font_tag(f)
            if char:
                doc.tag_notes.setdefault(char, "FM4 character font, name not decoded yet")
            runs.append(Run(text, char))
        doc.blocks.append(Paragraph(tag, runs))
    return doc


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
        exact = catalog.paragraph_tags(data)
        fonts = catalog.font_records(data)
        conds = catalog.conditions(data)
        font_conds = catalog.font_conditions(data) if conds else {}
        major = fmtext.major_version(data)
        sets = catalog.condition_sets(data) if major >= 9 and font_conds else []
    except fmtext.FormatError as e:
        raise NotFrameMakerError(f"{source}: {e}") from e
    doc = Document(source=source, version=version)

    def condition(font: int | None, hidden: bool) -> tuple[str | None, bool]:
        """(condition name, hidden) for text set in ``font``; the name is "" when not known."""
        number = font_conds.get(font) if font is not None else None
        if number is None:
            return ("", True) if hidden else (None, False)
        if major < 8 and number < len(conds):
            return conds[number].name, hidden or not conds[number].shown
        if major >= 9:
            if not 0 < number <= len(sets):
                return ("", True) if hidden else (None, False)
            members = [conds[k] for k in sets[number - 1] if k < len(conds)]
            # Text in several conditions is hidden only when all of them are hidden.
            return ",".join(c.name for c in members), hidden or not any(c.shown for c in members)
        name = catalog.condition_name(number, conds, major, hidden)
        if name is None and not hidden:
            return None, False  # FM 8: can't tell which condition, so don't mark shown text
        return name or "", hidden

    def paragraph(rp: fmtext.RawParagraph) -> Paragraph:
        fmt = exact.get(rp.para_id) if rp.para_id is not None else None
        if fmt and fmt.name.startswith(fmtext.REFERENCE_PREFIXES):
            fmt = None  # a reference-page format outside a reference table: not trusted
        font = fmt.font if fmt and fmt.font is not None else rp.main_font()
        tag = fmt.name if fmt else None
        if tag is None:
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
            if f == font:
                char = None
            elif fonts and (f in fonts or major < 9):
                char = catalog.character_tag(fonts.get(f), fonts.get(font))
            else:
                char = font_tag(f)
                doc.tag_notes.setdefault(char, "character font, name not decoded yet")
            name, hidden = condition(f, rp.hidden)
            runs.append(Run(text, char, name, hidden))
        for pos, _ in sorted(rp.footnotes, key=lambda x: -x[0]):
            # a footnote reference: an empty run at pos, numbered below in reading order
            at = 0
            for k, r in enumerate(runs):
                if at + len(r.text) >= pos:
                    cut = pos - at
                    parts = [Run(r.text[:cut], r.char_tag, r.condition, r.hidden), Run("", note=0),
                             Run(r.text[cut:], r.char_tag, r.condition, r.hidden)]
                    runs[k : k + 1] = [x for x in parts if x.text or x.note is not None]
                    break
                at += len(r.text)
            else:
                runs.append(Run("", note=0))
        refs = [r for r in runs if r.note is not None]
        for r, (_, paras) in zip(refs, sorted(rp.footnotes, key=lambda x: x[0])):
            doc.footnotes.append((len(doc.footnotes) + 1, [paragraph(p) for p in paras]))
            r.note = len(doc.footnotes)
        for pos, paras in sorted(rp.inserts, key=lambda x: -x[0]):
            # hidden text that belongs inside this paragraph: split the run at pos
            text = " ".join(p.text.strip() for p in paras)
            name = next((n for p in paras for _, f in p.runs if (n := condition(f, True)[0])), "")
            at = 0
            for k, r in enumerate(runs):
                if at + len(r.text) >= pos:
                    cut = pos - at
                    parts = [Run(r.text[:cut], r.char_tag, r.condition, r.hidden), Run(text, None, name, True),
                             Run(r.text[cut:], r.char_tag, r.condition, r.hidden)]
                    runs[k : k + 1] = [x for x in parts if x.text]
                    break
                at += len(r.text)
            else:
                runs.append(Run(text, None, name, True))
        para = Paragraph(tag, runs)
        keys = {(r.condition, r.hidden) for r in runs if r.text.strip()}
        if len(keys) == 1:
            key = keys.pop()
            if key[0] is not None:
                para.condition, para.hidden = key
                for r in runs:
                    r.condition, r.hidden = None, False
        return para

    def is_reference(rp: fmtext.RawParagraph) -> bool:
        """A paragraph in a format FrameMaker keeps for its reference pages."""
        fmt = exact.get(rp.para_id) if rp.para_id is not None else None
        return fmt is not None and fmt.name.startswith(fmtext.REFERENCE_PREFIXES)

    tables = unplaced = 0
    for item in items:
        if isinstance(item, fmtext.RawTable):
            cell_paras = [p for row in item.rows for c in row for p in c.paragraphs if p.text.strip()]
            if cell_paras and all(is_reference(p) for p in cell_paras):
                continue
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
    doc.metadata = metadata.document_info(data)
    if tables:
        log.info("%s: %d tables converted", source, tables)
    if unplaced:
        log.warning("%s: %d tables put at the end (their place in the text is unknown)", source, unplaced)
    return doc
