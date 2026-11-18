"""Astro Starlight output: a site project for a converted book.

``convert --astro`` writes an ``astro/`` folder in the output folder:

- ``src/content/docs/<slug>.md``: each chapter as plain Markdown, with
  front matter that starts with Starlight's required ``title``. File names
  are already URL slugs, so a chapter's slug is its file name without
  ``.md``.
- ``src/content/docs/index.md``: the site's home page, linking the
  chapters in book order (nested books as nested lists).
- ``astro.config.mjs``: the Starlight integration, with a ``sidebar`` that
  follows the book (one group named after the book, its chapters in book
  order, a book included in the book as a nested group).
- ``src/content.config.ts`` and ``package.json``: the rest of a minimal
  Starlight project, so ``npm install && npm run build`` works.

Sidebar syntax: https://starlight.astro.build/guides/sidebar/
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from fm2md.markdown import _slug

ASTRO_DIR = "astro"
DOCS_DIR = "src/content/docs"
INDEX = "index.md"

# Versions the generated package.json asks for (checked with a build on 2026-11-18).
ASTRO_VERSION = "^7.4.12"
STARLIGHT_VERSION = "^0.43.1"
SHARP_VERSION = "^0.35.5"

CONTENT_CONFIG = """\
import { defineCollection } from 'astro:content';
import { docsLoader } from '@astrojs/starlight/loaders';
import { docsSchema } from '@astrojs/starlight/schema';

export const collections = {
\tdocs: defineCollection({ loader: docsLoader(), schema: docsSchema() }),
};
"""


@dataclass
class Page:
    title: str
    slug: str  # the page's file name in src/content/docs, without ".md"


@dataclass
class Group:
    label: str
    items: list["Page | Group"] = field(default_factory=list)


def page_slug(stem: str) -> str:
    """A chapter's file name (and so URL slug): its stem as Astro slugs it.

    Astro's content loader skips files whose names start with "_", so those go.
    """
    return _slug(stem).lstrip("_") or "page"


def _js(s: str) -> str:
    """A JavaScript string literal (a JSON string is one)."""
    return json.dumps(s, ensure_ascii=False)


def _items(entries: list[Page | Group], indent: int) -> list[str]:
    pad = "\t" * indent
    lines: list[str] = []
    for e in entries:
        if isinstance(e, Page):
            lines.append(f"{pad}{{ label: {_js(e.title)}, slug: {_js(e.slug)} }},")
        elif e.items:
            lines.append(f"{pad}{{")
            lines.append(f"{pad}\tlabel: {_js(e.label)},")
            lines.append(f"{pad}\titems: [")
            lines.extend(_items(e.items, indent + 2))
            lines.append(f"{pad}\t],")
            lines.append(f"{pad}}},")
    return lines


def astro_config(title: str, sidebar: list[Page | Group]) -> str:
    """astro.config.mjs: Starlight with the site title and a sidebar that follows the book."""
    lines = [
        "// @ts-check",
        "// Written by fm2md. Starlight configuration: https://starlight.astro.build/reference/configuration/",
        "import { defineConfig } from 'astro/config';",
        "import starlight from '@astrojs/starlight';",
        "",
        "export default defineConfig({",
        "\tintegrations: [",
        "\t\tstarlight({",
        f"\t\t\ttitle: {_js(title)},",
        "\t\t\tsidebar: [",
    ]
    lines.extend(_items(sidebar, 4))
    lines += ["\t\t\t],", "\t\t}),", "\t],", "});"]
    return "\n".join(lines) + "\n"


def package_json(name: str) -> str:
    """package.json for the site: Astro, Starlight and sharp (image optimization)."""
    data = {
        "name": name or "docs",
        "type": "module",
        "version": "0.0.1",
        "private": True,
        "scripts": {"dev": "astro dev", "start": "astro dev", "build": "astro build", "preview": "astro preview"},
        "dependencies": {
            "@astrojs/starlight": STARLIGHT_VERSION,
            "astro": ASTRO_VERSION,
            "sharp": SHARP_VERSION,
        },
    }
    return json.dumps(data, indent=2) + "\n"


def _list(entries: list[Page | Group], depth: int) -> list[str]:
    pad = "   " * depth
    lines: list[str] = []
    for e in entries:
        if isinstance(e, Page):
            lines.append(f"{pad}1. [{_md_text(e.title)}]({e.slug}/)")
        elif e.items:
            lines.append(f"{pad}1. {_md_text(e.label)}")
            lines.extend(_list(e.items, depth + 1))
    return lines


def _md_text(s: str) -> str:
    return "".join("\\" + c if c in "\\[]*_`<>" else c for c in s)


def index_md(title: str, sidebar: list[Page | Group]) -> str:
    """The home page (src/content/docs/index.md): the chapters as links, in book order."""
    # A single top-level group named after the book would only repeat the page title.
    if len(sidebar) == 1 and isinstance(sidebar[0], Group):
        sidebar = sidebar[0].items
    return "---\ntitle: " + _js(title) + "\n---\n\n" + "\n".join(_list(sidebar, 0)) + "\n"
