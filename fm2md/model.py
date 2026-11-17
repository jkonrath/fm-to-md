"""Intermediate representation between the binary reader and the renderers.

The reader produces a Document; renderers consume it. Keeping this layer small
and format-neutral means new Markdown flavors only need a new renderer, and
reader changes for new FrameMaker versions don't touch rendering.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Run:
    """A stretch of text with one character tag (or none)."""

    text: str
    char_tag: str | None = None
    condition: str | None = None  # conditional text: the condition's name ("" when not known)
    hidden: bool = False  # conditional text whose condition is hidden
    note: int | None = None  # a footnote reference (the footnote's number); the run's text is empty


@dataclass
class Paragraph:
    """One FrameMaker paragraph: its paragraph tag and its text runs in order."""

    tag: str
    runs: list[Run] = field(default_factory=list)
    condition: str | None = None  # the whole paragraph is conditional text ("" when the name isn't known)
    hidden: bool = False  # ... and its condition is hidden

    @property
    def text(self) -> str:
        return "".join(r.text for r in self.runs)


@dataclass
class Placeholder:
    """Something we found but don't convert yet (table, anchored frame, etc.).

    Renderers emit a visible comment so nothing disappears silently.
    """

    kind: str
    detail: str = ""


@dataclass
class TableCell:
    """One table cell: its paragraphs, and how many columns it spans."""

    paragraphs: list[Paragraph] = field(default_factory=list)
    colspan: int = 1
    hidden: bool = False  # covered by a neighbouring cell that spans rows or columns


@dataclass
class Table:
    """A table: rows of cells. The first ``heading_rows`` rows are heading (or title) rows."""

    rows: list[list[TableCell]] = field(default_factory=list)
    heading_rows: int = 0


Block = Paragraph | Placeholder | Table


@dataclass
class Document:
    source: str
    version: str
    blocks: list[Block] = field(default_factory=list)
    # How each tag name was arrived at, for `fm2md tags` (e.g. "guessed from font 32").
    tag_notes: dict[str, str] = field(default_factory=dict)
    # Embedded images as (file extension, bytes). Their place in the text isn't decoded yet.
    images: list[tuple[str, bytes]] = field(default_factory=list)
    # Document properties (File > File Info) and dates, for front matter; empty fields left out.
    metadata: dict[str, str] = field(default_factory=dict)
    # Footnotes as (number, paragraphs), numbered in the order they are referenced.
    footnotes: list[tuple[int, list[Paragraph]]] = field(default_factory=list)

    def paragraphs(self) -> list[Paragraph]:
        """Every paragraph, including those inside table cells."""
        out: list[Paragraph] = []
        for b in self.blocks:
            if isinstance(b, Paragraph):
                out.append(b)
            elif isinstance(b, Table):
                out.extend(p for row in b.rows for cell in row for p in cell.paragraphs)
        return out

    def paragraph_tags(self) -> set[str]:
        return {p.tag for p in self.paragraphs()}

    def char_tags(self) -> set[str]:
        return {r.char_tag for p in self.paragraphs() for r in p.runs if r.char_tag}
