"""Render the intermediate Document as Markdown.

MarkdownRenderer writes plain Markdown. To add a flavor (GFM, a static-site
dialect), subclass it and override the small hook methods; the block loop and
list handling stay shared.
"""

from __future__ import annotations

import re

from fm2md.config import StyleMap
from fm2md.model import Document, Paragraph, Placeholder, Run, Table, TableCell

_INLINE_ESCAPE_RE = re.compile(r"([\\`*_\[\]<>])")
_LINE_START_RE = re.compile(r"^(\s*)([#>+-]|(\d+)([.)]))(\s|$)")


class MarkdownRenderer:
    def __init__(self, style_map: StyleMap):
        self.styles = style_map

    # ----- hooks a flavor may override -------------------------------------

    def escape(self, text: str) -> str:
        return _INLINE_ESCAPE_RE.sub(r"\\\1", text)

    def escape_line_start(self, line: str) -> str:
        """Stop a paragraph from accidentally becoming a heading/list/quote."""
        def fix(m: re.Match) -> str:
            if m.group(3):  # "1." -> "1\\." so it isn't an ordered list
                return m.group(1) + m.group(3) + "\\" + m.group(4) + m.group(5)
            return m.group(1) + "\\" + m.group(2) + m.group(5)

        return _LINE_START_RE.sub(fix, line, count=1)

    def inline(self, kind: str, text: str) -> str:
        if kind == "code":
            fence = "`" * (max((len(s) for s in re.findall(r"`+", text)), default=0) + 1)
            pad = " " if text.startswith("`") or text.endswith("`") else ""
            return f"{fence}{pad}{text}{pad}{fence}"
        text = self.escape(text)
        if not text.strip():
            return text
        # Keep surrounding spaces outside the markers so emphasis still parses.
        lead = text[: len(text) - len(text.lstrip())]
        trail = text[len(text.rstrip()) :]
        core = text.strip()
        marker = {"bold": "**", "italic": "*", "bold-italic": "***"}.get(kind)
        return f"{lead}{marker}{core}{marker}{trail}" if marker else text

    def placeholder(self, block: Placeholder) -> str:
        if block.kind == "note":
            return f"<!-- fm2md: {block.detail} -->"
        detail = f": {block.detail}" if block.detail else ""
        return f"<!-- fm2md: {block.kind} not converted{detail} -->"

    def heading(self, level: int, text: str) -> str:
        return "#" * level + " " + text

    def code_block(self, lines: list[str]) -> str:
        body = "\n".join(lines)
        fence = "```"
        while fence in body:
            fence += "`"
        return f"{fence}\n{body}\n{fence}"

    def cell(self, cell: TableCell) -> str:
        """One table cell on one line: paragraphs joined with <br>, pipes escaped."""
        parts = []
        for p in cell.paragraphs:
            kind = self.styles.paragraph_kind(p.tag)
            if kind == "skip":
                continue
            text = self.inline("code", p.text) if kind == "code" and p.text.strip() else self.runs(p.runs)
            parts.append(" ".join(text.split()))
        return "<br>".join(t for t in parts if t).replace("|", "\\|")

    def table(self, table: Table) -> str:
        """A pipe table. A leading row with a single cell across the table is its title."""
        rows = list(table.rows)
        heading_rows = table.heading_rows
        out: list[str] = []
        while rows and heading_rows and len(rows[0]) > 1 and sum(1 for c in rows[0] if not c.hidden) == 1:
            title = self.cell(next(c for c in rows[0] if not c.hidden))
            if title:
                out.append(f"**{title}**")
            rows, heading_rows = rows[1:], heading_rows - 1
        rows = [r for r in rows if any(self.cell(c) for c in r)]
        if not rows:
            return "\n\n".join(out)
        width = max(len(r) for r in rows)
        lines = [[self.cell(c) for c in r] + [""] * (width - len(r)) for r in rows]
        if not heading_rows:
            lines.insert(0, [""] * width)
        lines.insert(1, ["---"] * width)
        out.append("\n".join("| " + " | ".join(line) + " |" for line in lines))
        return "\n\n".join(out)

    # ----- shared machinery ------------------------------------------------

    def runs(self, runs: list[Run]) -> str:
        return "".join(self.inline(self.styles.character_kind(r.char_tag), r.text) for r in runs)

    def render(self, doc: Document) -> str:
        out: list[str] = []
        pending_code: list[str] = []
        list_kind: str | None = None
        ol_counter = 0

        def flush_code() -> None:
            if pending_code:
                out.append(self.code_block(pending_code))
                pending_code.clear()

        for block in doc.blocks:
            if isinstance(block, Placeholder):
                flush_code()
                list_kind = None
                out.append(self.placeholder(block))
                continue
            if isinstance(block, Table):
                flush_code()
                list_kind = None
                text = self.table(block)
                if text:
                    out.append(text)
                continue
            assert isinstance(block, Paragraph)
            kind = self.styles.paragraph_kind(block.tag)
            if kind == "skip":
                continue
            if kind == "code":
                list_kind = None
                pending_code.append(block.text)
                continue
            flush_code()
            if kind in ("ul", "ol"):
                if list_kind != kind:
                    ol_counter = 0
                ol_counter += 1
                bullet = "-" if kind == "ul" else f"{ol_counter}."
                text = self.runs(block.runs)
                if list_kind == kind and out:
                    out[-1] += f"\n{bullet} {text}"  # same list, no blank line
                else:
                    out.append(f"{bullet} {text}")
                list_kind = kind
                continue
            list_kind = None
            text = self.runs(block.runs)
            if kind.startswith("h") and kind[1:].isdigit():
                out.append(self.heading(int(kind[1:]), text))
            elif kind == "quote":
                out.append("> " + text)
            else:
                if not text.strip():
                    continue
                out.append(self.escape_line_start(text))
        flush_code()
        return "\n\n".join(out) + "\n" if out else ""


FLAVORS: dict[str, type[MarkdownRenderer]] = {"plain": MarkdownRenderer}
