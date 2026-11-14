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


@dataclass
class Paragraph:
    """One FrameMaker paragraph: its paragraph tag and its text runs in order."""

    tag: str
    runs: list[Run] = field(default_factory=list)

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


Block = Paragraph | Placeholder


@dataclass
class Document:
    source: str
    version: str
    blocks: list[Block] = field(default_factory=list)
    # How each tag name was arrived at, for `fm2md tags` (e.g. "guessed from font 32").
    tag_notes: dict[str, str] = field(default_factory=dict)

    def paragraph_tags(self) -> set[str]:
        return {b.tag for b in self.blocks if isinstance(b, Paragraph)}

    def char_tags(self) -> set[str]:
        return {
            r.char_tag
            for b in self.blocks
            if isinstance(b, Paragraph)
            for r in b.runs
            if r.char_tag
        }
