"""Render the intermediate Document as Markdown.

MarkdownRenderer writes plain Markdown. To add a flavor (GFM, a static-site
dialect), subclass it and override the small hook methods; the block loop and
list handling stay shared.
"""

from __future__ import annotations

import re

from fm2md import metadata
from fm2md.config import StyleMap
from fm2md.model import Document, Paragraph, Placeholder, Run, Table, TableCell

_INLINE_ESCAPE_RE = re.compile(r"([\\`*_\[\]<>])")
_LINE_START_RE = re.compile(r"^(\s*)([#>+-]|(\d+)([.)]))(\s|$)")


class MarkdownRenderer:
    # Joins the paragraphs of a table cell, which must stay on one line.
    cell_break = "<br>"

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

    def comment_text(self, text: str) -> str:
        """Text made safe to sit inside an HTML comment: "--" would end it early."""
        text = text.replace("--", "&#45;&#45;")
        return text + " " if text.endswith("-") else text

    def condition_open(self, name: str, hidden: bool) -> str:
        label = f'condition="{name}"' if name else "condition"
        return f"<!-- {label} hidden" if hidden else f"<!-- {label} -->"

    def condition_block(self, name: str, hidden: bool, body: str) -> str:
        """A paragraph (or run of paragraphs) of conditional text."""
        if hidden:
            return f"{self.condition_open(name, True)}\n{self.comment_text(body)}\n-->"
        return f"{self.condition_open(name, False)}\n{body}\n<!-- /condition -->"

    def condition_inline(self, name: str, hidden: bool, text: str) -> str:
        if hidden:
            return f"{self.condition_open(name, True)}: {self.comment_text(text)} -->"
        return f"{self.condition_open(name, False)}{text}<!-- /condition -->"

    def placeholder(self, block: Placeholder) -> str:
        if block.kind == "note":
            return f"<!-- fm2md: {block.detail} -->"
        detail = f": {block.detail}" if block.detail else ""
        return f"<!-- fm2md: {block.kind} not converted{detail} -->"

    def front_matter(self, info: dict[str, str]) -> str:
        """YAML front matter for the document's properties, or "" when there are none."""
        return metadata.front_matter(info)

    def footnote_ref(self, number: int) -> str:
        return f"[^{number}]"

    def footnote(self, number: int, text: str) -> str:
        """A footnote's text, at the end of the document (GFM footnote syntax)."""
        return f"[^{number}]: {text}"

    def line_break(self) -> str:
        """A forced line break inside a paragraph (CommonMark's backslash form)."""
        return "\\\n"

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
        return self.cell_break.join(t for t in parts if t).replace("|", "\\|")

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
        out: list[str] = []
        k = 0
        while k < len(runs):
            r = runs[k]
            if r.note is not None:
                out.append(self.footnote_ref(r.note))
                k += 1
                continue
            if r.condition is None:
                out.append(self.inline(self.styles.character_kind(r.char_tag), r.text))
                k += 1
                continue
            j = k
            while j < len(runs) and (runs[j].condition, runs[j].hidden) == (r.condition, r.hidden):
                j += 1
            group = runs[k:j]
            if r.hidden:
                out.append(self.condition_inline(r.condition, True, "".join(x.text for x in group)))
            else:
                body = "".join(self.inline(self.styles.character_kind(x.char_tag), x.text) for x in group)
                out.append(self.condition_inline(r.condition, False, body))
            k = j
        return "".join(out)

    def render(self, doc: Document) -> str:
        out: list[str] = []
        # The last conditional block: (its index in out, condition, hidden, body), so a
        # neighbour with the same condition joins it.
        last: tuple[int, str, bool, str] | None = None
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
            if block.condition is not None:
                flush_code()
                list_kind = None
                if block.hidden:
                    body = block.text.strip()
                else:
                    plain = Paragraph(block.tag, block.runs)
                    body = self.render(Document(doc.source, doc.version, [plain])).strip()
                if not body:
                    continue
                if last and last[0] == len(out) - 1 and last[1:3] == (block.condition, block.hidden):
                    body = f"{last[3]}\n\n{body}"
                    out[-1] = self.condition_block(block.condition, block.hidden, body)
                else:
                    out.append(self.condition_block(block.condition, block.hidden, body))
                last = (len(out) - 1, block.condition, block.hidden, body)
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
                text = _one_line(self.runs(block.runs))
                if list_kind == kind and out:
                    out[-1] += f"\n{bullet} {text}"  # same list, no blank line
                else:
                    out.append(f"{bullet} {text}")
                list_kind = kind
                continue
            list_kind = None
            text = self.runs(block.runs)
            if kind.startswith("h") and kind[1:].isdigit():
                out.append(self.heading(int(kind[1:]), _one_line(text)))
            elif kind == "quote":
                out.append("> " + _one_line(text))
            else:
                if not text.strip():
                    continue
                # Each line after a forced break could also read as a heading or list item.
                lines = [self.escape_line_start(t) for t in text.strip("\n").split("\n")]
                out.append(self.line_break().join(lines))
        flush_code()
        for number, paras in doc.footnotes:
            text = self.cell_break.join(_one_line(self.runs(p.runs)) for p in paras if p.text.strip())
            out.append(self.footnote(number, text))
        body = "\n\n".join(out) + "\n" if out else ""
        return self.front_matter(doc.metadata) + body


def _one_line(text: str) -> str:
    """Forced line breaks as spaces, for blocks that must stay on one line."""
    return " ".join(t for t in text.split("\n") if t.strip()) if "\n" in text else text


_MDX_ESCAPE_RE = re.compile(r"([\\`*_\[\]<>{}])")
_ESM_START_RE = re.compile(r"^(\s*)([ie])(mport|xport)\b")


class MdxRenderer(MarkdownRenderer):
    """MDX, as Fern Docs and other MDX sites read it.

    MDX is stricter than Markdown: HTML comments are a syntax error, so
    comments become JSX comments (``{/* ... */}``); braces start JavaScript
    expressions and are escaped; void HTML tags must be self-closed; and a
    paragraph starting with ``import`` or ``export`` would be read as code.
    """

    cell_break = "<br />"

    def escape(self, text: str) -> str:
        return _MDX_ESCAPE_RE.sub(r"\\\1", text)

    def escape_line_start(self, line: str) -> str:
        line = super().escape_line_start(line)
        # A character reference keeps the word as text without changing how it reads.
        return _ESM_START_RE.sub(lambda m: f"{m.group(1)}&#{ord(m.group(2))};{m.group(3)}", line, count=1)

    def comment_text(self, text: str) -> str:
        """Text made safe inside a JSX comment: only "*/" would end it early."""
        return text.replace("*/", "* /")

    def comment(self, text: str) -> str:
        return "{/* " + self.comment_text(text) + " */}"

    def condition_block(self, name: str, hidden: bool, body: str) -> str:
        label = f'condition="{name}"' if name else "condition"
        if hidden:
            return "{/* " + label + " hidden\n" + self.comment_text(body) + "\n*/}"
        return "{/* " + label + " */}\n" + body + "\n{/* /condition */}"

    def condition_inline(self, name: str, hidden: bool, text: str) -> str:
        label = f'condition="{name}"' if name else "condition"
        if hidden:
            return self.comment(f"{label} hidden: {text}")
        return self.comment(label) + text + self.comment("/condition")

    def placeholder(self, block: Placeholder) -> str:
        if block.kind == "note":
            return self.comment(f"fm2md: {block.detail}")
        detail = f": {block.detail}" if block.detail else ""
        return self.comment(f"fm2md: {block.kind} not converted{detail}")


FLAVORS: dict[str, type[MarkdownRenderer]] = {"plain": MarkdownRenderer, "mdx": MdxRenderer}
