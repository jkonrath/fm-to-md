"""Fern Docs output: the docs.yml navigation for a converted book.

``convert --fern`` writes a ``fern/`` folder in the output folder: each
chapter as ``pages/<name>.mdx`` (through the ``mdx`` flavor), a
``docs.yml`` whose navigation follows the book (one section named after the
book, its chapters as pages in book order, and a book included in the book
as a nested section), and a placeholder ``fern.config.json``. Navigation syntax:
https://buildwithfern.com/learn/docs/configuration/navigation
"""

from __future__ import annotations

from dataclasses import dataclass, field

from fm2md.config import StyleMap
from fm2md.model import Document, Paragraph

SCHEMA = "https://schema.buildwithfern.dev/docs-yml.json"
FERN_DIR = "fern"
PAGES_DIR = "pages"
# Fern's project config, with placeholders for the user to fill in (Jon's text, 2026-11-16).
CONFIG_JSON = """{
  "organization": "your-org-here",
  "version": "5.216.0"
}
"""


@dataclass
class Page:
    title: str
    path: str  # relative to docs.yml, e.g. "pages/intro.mdx"


@dataclass
class Section:
    title: str
    contents: list["Page | Section"] = field(default_factory=list)


def page_title(doc: Document, styles: StyleMap, fallback: str) -> str:
    """A chapter's title for the left nav: its first top-level heading, else File Info's title, else the file name."""
    for block in doc.blocks:
        if isinstance(block, Paragraph) and block.condition is None:
            if styles.paragraph_kind(block.tag) == "h1" and block.text.strip():
                return " ".join(block.text.split())
    return doc.metadata.get("title", "").strip() or fallback


def _quote(s: str) -> str:
    """A YAML double-quoted scalar (JSON string escapes are valid YAML)."""
    out = s.replace("\\", "\\\\").replace('"', '\\"')
    out = "".join(c if ord(c) >= 0x20 else f"\\x{ord(c):02x}" for c in out)
    return f'"{out}"'


def _items(entries: list[Page | Section], indent: int) -> list[str]:
    pad = " " * indent
    lines: list[str] = []
    # Fern makes a page's URL from its title; two pages in one section with the
    # same title would collide, so those get a slug from their file name.
    titles = [e.title for e in entries if isinstance(e, Page)]
    for e in entries:
        if isinstance(e, Page):
            lines.append(f"{pad}- page: {_quote(e.title)}")
            lines.append(f"{pad}  path: {e.path}")
            if titles.count(e.title) > 1:
                slug = e.path.rsplit("/", 1)[-1].removesuffix(".mdx")
                lines.append(f"{pad}  slug: {_quote(slug)}")
        else:
            if not e.contents:
                continue
            lines.append(f"{pad}- section: {_quote(e.title)}")
            lines.append(f"{pad}  contents:")
            lines.extend(_items(e.contents, indent + 4))
    return lines


def docs_yml(title: str, navigation: list[Page | Section]) -> str:
    """A minimal docs.yml: the site title and the navigation."""
    lines = [
        f"# yaml-language-server: $schema={SCHEMA}",
        "# Written by fm2md. Before publishing, uncomment instances and set the",
        "# url; see https://buildwithfern.com/learn/docs",
        "# instances:",
        "#   - url: https://your-fern-instance.docs.buildwithfern.com",
        f"title: {_quote(title)}",
        "navigation:",
    ]
    lines.extend(_items(navigation, 2))
    return "\n".join(lines) + "\n"
