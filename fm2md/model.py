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
    # A cross-reference's text: the target marker's "<id>: <tag>: <text>", or "" when the target isn't known.
    xref: str | None = None


@dataclass
class Paragraph:
    """One FrameMaker paragraph: its paragraph tag and its text runs in order."""

    tag: str
    runs: list[Run] = field(default_factory=list)
    condition: str | None = None  # the whole paragraph is conditional text ("" when the name isn't known)
    hidden: bool = False  # ... and its condition is hidden
    run_in: bool = False  # follows a run-in head: the paragraph before it is that head
    # Cross-reference targets in this paragraph: each marker's "<id>: <tag>: <text>".
    targets: list[str] = field(default_factory=list)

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
    rowspan: int = 1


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
    # Text insets: inset number -> (index of the block it starts in, index of the block it ends in).
    # The stored copy is blocks[first] from the start anchor on, the blocks between, and blocks[last] up to the end anchor.
    insets: dict[int, tuple[int, int]] = field(default_factory=dict)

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
