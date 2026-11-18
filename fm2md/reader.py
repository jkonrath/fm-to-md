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
import re
from dataclasses import replace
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


# A page number at the end of a cross-reference's text ("on page 12", ", page iv", "page 3-4").
PAGE_REF_RE = re.compile(
    r"[\s,;(]*\b(?:on\s+)?pages?\s*(?:[ivxlcdm]+|[\w.\-\u2013]*\d[\w.\-\u2013]*)\)?(?=[\s.,;:)]*$)", re.I
)


def xref_spans(rp: fmtext.RawParagraph, table: list[tuple[int, int]], sources: dict[int, str]) -> list[tuple[int, int, str]]:
    """Cross-references in a paragraph as (start, end, source text) in text positions.

    A cross-reference's text sits between two anchors: the anchor table says
    which start and end belong to cross-reference n, and ``sources`` gives its
    target. Anchors past the end of the table (some FM 7 to 10 files) count
    when the text between them ends in a page number; their target is unknown ("").
    """
    out: list[tuple[int, int, str]] = []
    anchors = sorted(rp.anchors)
    k = 0
    while k + 1 < len(anchors):
        (a, ia), (b, ib) = anchors[k], anchors[k + 1]
        ta = table[ia] if ia < len(table) else None
        tb = table[ib] if ib < len(table) else None
        if ta and ta[0] == fmtext.ANCHOR_XREF_START and tb == (fmtext.ANCHOR_XREF_END, ta[1]):
            out.append((a, b, sources.get(ta[1], "")))
            k += 2
        elif ta is None and tb is None and b > a and PAGE_REF_RE.search(rp.text[a:b]):
            out.append((a, b, ""))
            k += 2
        else:
            k += 1
    return out


def _mark_xrefs(runs: list[Run], spans: list[tuple[int, int, str]]) -> list[Run]:
    """Split runs at cross-reference boundaries and set Run.xref inside them."""
    for start, end, src in spans:
        out: list[Run] = []
        at = 0
        for r in runs:
            lo, hi = at, at + len(r.text)
            at = hi
            cuts = sorted({lo, hi} | {p for p in (start, end) if lo < p < hi})
            for x, y in zip(cuts, cuts[1:]):
                piece = replace(r, text=r.text[x - lo : y - lo])
                if start <= x and y <= end:
                    piece.xref = src
                out.append(piece)
            if lo == hi:
                out.append(r)
        runs = out
    return runs


def font_tag(font: int | None) -> str:
    return "font-none" if font is None else UNKNOWN_TAG.format(font=font)


def read_document(
    path: str | Path, variables: dict[str, str] | None = None, refresh_insets: bool = False, _seen: frozenset = frozenset()
) -> Document:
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
    doc = decode(data, str(path), sig.version, variables, split_insets=refresh_insets)
    if refresh_insets:
        _refresh_insets(doc, data, path, variables, _seen | {path.resolve()})
    return doc


def _refresh_insets(doc: Document, data: bytes, path: Path, variables, seen: frozenset) -> None:
    """Replace each text inset's stored copy with its source file's current text.

    The reader marks each inset's stored copy as (start block, end block)
    in ``doc.insets``; source paths come from the inset records, in order.
    An inset whose source can't be read keeps its stored copy (with a warning).
    """
    from fm2md.book import decode_path

    sources = fmtext.text_insets(data)
    for n, (first, last) in sorted(doc.insets.items(), reverse=True):
        if n - 1 >= len(sources):
            log.warning("%s: text inset %d: source not found; the stored copy is kept", path, n)
            continue
        src = path.parent / decode_path(sources[n - 1])
        if src.resolve() in seen:
            log.warning("%s: text inset %s includes itself; the stored copy is kept", path, src)
            continue
        try:
            inner = read_document(src, variables, True, seen)
        except (OSError, NotFrameMakerError, UnsupportedFileError, NotImplementedYetError) as e:
            log.warning("%s: text inset %s can't be read (%s); the stored copy is kept", path, src, e)
            continue
        blocks = list(inner.blocks)
        host = doc.blocks[first]
        if isinstance(host, Paragraph) and host.text.strip() and blocks and isinstance(blocks[0], Paragraph):
            host.runs += blocks.pop(0).runs  # the inset starts mid-paragraph: its first paragraph joins the host's
        doc.blocks[first + 1 : last] = blocks
        log.info("%s: text inset refreshed from %s", path, src)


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


def _slice(rp: fmtext.RawParagraph, a: int, b: int | None = None) -> fmtext.RawParagraph:
    """The part of a raw paragraph from text position ``a`` to ``b``."""
    b = len(rp.text) if b is None else b
    out = fmtext.RawParagraph(rp.para_id, hidden=rp.hidden, run_in=rp.run_in and a == 0)
    at = 0
    for text, f in rp.runs:
        piece = text[max(0, a - at) : max(0, b - at)]
        if piece:
            out.runs.append((piece, f))
        at += len(text)

    def keep(xs):
        return [(p - a, *rest) for p, *rest in xs if a <= p < b or (p == b and b == len(rp.text))]

    out.marks, out.refs, out.anchors = keep(rp.marks), keep(rp.refs), keep(rp.anchors)
    out.inserts, out.footnotes = keep(rp.inserts), keep(rp.footnotes)
    return out


def _inset_ranges(items: list, table: list[tuple[int, int]]) -> dict[int, tuple[int, int, int, int]]:
    """Text insets' stored copies: n -> (start item, start position, end item, end position).

    An inset runs from an anchor of type 03 to one of type 04 with the same n
    in a later paragraph (a cross-reference's two anchors are in one paragraph).
    """
    starts: dict[int, tuple[int, int]] = {}
    out: dict[int, tuple[int, int, int, int]] = {}
    for idx, item in enumerate(items):
        if not isinstance(item, fmtext.RawParagraph):
            continue
        for pos, aid in sorted(item.anchors):
            t = table[aid] if aid < len(table) else None
            if t and t[0] == fmtext.ANCHOR_XREF_START:
                starts[t[1]] = (idx, pos)
            elif t and t[0] == fmtext.ANCHOR_XREF_END and t[1] in starts and starts[t[1]][0] < idx:
                out[t[1]] = (*starts.pop(t[1]), idx, pos)
    return out


def decode(
    data: bytes,
    source: str = "<data>",
    version: str = "",
    variables: dict[str, str] | None = None,
    split_insets: bool = False,
) -> Document:
    """Build a Document from the bytes of a binary .fm file.

    ``variables`` (name to text) override the variable text stored in the file.
    With ``split_insets``, paragraphs where a text inset starts or ends are
    split there and ``Document.insets`` records the inset's blocks.
    """
    try:
        items = fmtext.flow_items(data, variables)
        guesser = fmtext.TagGuesser.from_data(data)
        exact = catalog.paragraph_tags(data)
        fonts = catalog.font_records(data)
        conds = catalog.conditions(data)
        font_conds = catalog.font_conditions(data) if conds else {}
        major = fmtext.major_version(data)
        anchor_table = fmtext.anchor_table(data)
        xref_sources = fmtext.xref_sources(data)
        xref_markers = fmtext.xref_markers(data)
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
        runs = _mark_xrefs(runs, xref_spans(rp, anchor_table, xref_sources))
        for pos, _ in sorted(rp.footnotes, key=lambda x: -x[0]):
            # a footnote reference: an empty run at pos, numbered below in reading order
            at = 0
            for k, r in enumerate(runs):
                if at + len(r.text) >= pos:
                    cut = pos - at
                    parts = [replace(r, text=r.text[:cut]), Run("", note=0), replace(r, text=r.text[cut:])]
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
                    parts = [replace(r, text=r.text[:cut]), Run(text, None, name, True), replace(r, text=r.text[cut:])]
                    runs[k : k + 1] = [x for x in parts if x.text]
                    break
                at += len(r.text)
            else:
                runs.append(Run(text, None, name, True))
        para = Paragraph(tag, runs, run_in=rp.run_in)
        para.targets = [xref_markers[i] for _, i in rp.anchors if i in xref_markers]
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
    cuts: dict[int, list[tuple[str, int, int]]] = {}  # item index -> ("start" | "end", n, position)
    if split_insets and fmtext.text_insets(data):
        for n, (ia, pa, ib, pb) in _inset_ranges(items, anchor_table).items():
            cuts.setdefault(ia, []).append(("start", n, pa))
            cuts.setdefault(ib, []).append(("end", n, pb))
    open_insets: dict[int, int] = {}
    for idx, item in enumerate(items):
        if idx in cuts and isinstance(item, fmtext.RawParagraph):
            at = 0
            for what, n, pos in sorted(cuts[idx], key=lambda c: c[2]) + [("rest", 0, len(item.text))]:
                doc.blocks.append(paragraph(_slice(item, at, pos)))
                at = pos
                if what == "start":
                    open_insets[n] = len(doc.blocks) - 1
                elif what == "end" and n in open_insets:
                    doc.insets[n] = (open_insets.pop(n), len(doc.blocks))
            continue
        if isinstance(item, fmtext.RawTable):
            cell_paras = [p for row in item.rows for c in row for p in c.paragraphs if p.text.strip()]
            if cell_paras and all(is_reference(p) for p in cell_paras):
                continue
            rows = [
                [TableCell([paragraph(p) for p in c.paragraphs], c.colspan, c.hidden, c.rowspan) for c in row]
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


def select_conditions(doc: Document, show: set[str], hide: set[str]) -> None:
    """Build one version of ``doc``: conditional text becomes plain text or is dropped.

    Text in a condition named in ``hide`` is dropped and text in one named
    in ``show`` is kept; other conditional text follows its saved show/hide
    state. No condition marks are left, so the renderer writes no comments.
    """

    def visible(name: str | None, hidden: bool) -> bool:
        if name in hide:
            return False
        if name in show:
            return True
        return not hidden

    def runs(rs: list[Run]) -> list[Run]:
        out = []
        for r in rs:
            if r.condition is not None:
                if not visible(r.condition, r.hidden):
                    continue
                r.condition, r.hidden = None, False
            out.append(r)
        return out

    def paras(ps: list[Paragraph]) -> list[Paragraph]:
        out = []
        for p in ps:
            if p.condition is not None:
                if not visible(p.condition, p.hidden):
                    continue
                p.condition, p.hidden = None, False
            p.runs = runs(p.runs)
            out.append(p)
        return out

    blocks: list = []
    for b in doc.blocks:
        if isinstance(b, Paragraph):
            blocks += paras([b])
        else:
            if isinstance(b, Table):
                for row in b.rows:
                    for cell in row:
                        cell.paragraphs = paras(cell.paragraphs)
            blocks.append(b)
    doc.blocks = blocks
    doc.footnotes = [(n, paras(ps)) for n, ps in doc.footnotes]

