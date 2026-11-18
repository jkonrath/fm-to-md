"""Render the intermediate Document as Markdown.

MarkdownRenderer writes plain Markdown. To add a flavor (GFM, a static-site
dialect), subclass it and override the small hook methods; the block loop and
list handling stay shared.
"""

from __future__ import annotations

import html
import re

from fm2md import metadata
from fm2md.config import StyleMap
from fm2md.model import Document, Paragraph, Placeholder, Run, Table, TableCell
from fm2md.reader import PAGE_REF_RE

_INLINE_ESCAPE_RE = re.compile(r"([\\`*_\[\]<>])")
_LINE_START_RE = re.compile(r"^(\s*)([#>+-]|(\d+)([.)]))(\s|$)")


class MarkdownRenderer:
    # Joins the paragraphs of a table cell, which must stay on one line.
    cell_break = "<br>"

    def __init__(self, style_map: StyleMap):
        self.styles = style_map
        # Cross-reference targets in other files of a book: source text -> "file.md#anchor".
        self.external: dict[str, str] = {}
        # Source texts that something in the book links to (None: only this document's own links).
        self.referenced: set[str] | None = None
        self._local: dict[str, str] = {}
        self._wanted: set[str] = set()
        self._html = False  # inside an HTML table: inline formatting as HTML tags
        self.tag_comments = False  # put <!-- tag: Name --> before paragraphs whose tag isn't mapped
        # The site shows front matter's title as the page heading (Starlight): a first
        # h1 with the same text is left out, keeping an anchor if something links to it.
        self.title_in_front_matter = False

    # ----- hooks a flavor may override -------------------------------------

    def escape(self, text: str) -> str:
        if self._html:
            return html.escape(text, quote=False)
        return _INLINE_ESCAPE_RE.sub(r"\\\1", text)

    def escape_line_start(self, line: str) -> str:
        """Stop a paragraph from accidentally becoming a heading/list/quote."""
        def fix(m: re.Match) -> str:
            if m.group(3):  # "1." -> "1\\." so it isn't an ordered list
                return m.group(1) + m.group(3) + "\\" + m.group(4) + m.group(5)
            return m.group(1) + "\\" + m.group(2) + m.group(5)

        return _LINE_START_RE.sub(fix, line, count=1)

    def inline(self, kind: str, text: str) -> str:
        if self._html:
            text = self.escape(text)
            if not text.strip():
                return text
            tags = {"bold": ["strong"], "italic": ["em"], "bold-italic": ["strong", "em"], "code": ["code"],
                    "sup": ["sup"], "sub": ["sub"], "strike": ["del"]}.get(kind, [])
            return "".join(f"<{t}>" for t in tags) + text + "".join(f"</{t}>" for t in reversed(tags))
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
        if kind in ("sup", "sub"):
            return f"<{kind}>{text}</{kind}>"
        marker = {"bold": "**", "italic": "*", "bold-italic": "***", "strike": "~~"}.get(kind)
        return f"{lead}{marker}{core}{marker}{trail}" if marker else text

    def comment_text(self, text: str) -> str:
        """Text made safe to sit inside an HTML comment: "--" would end it early."""
        text = text.replace("--", "&#45;&#45;")
        return text + " " if text.endswith("-") else text

    def comment(self, text: str) -> str:
        return "<!-- " + self.comment_text(text) + " -->"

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

    def images_section(self, paths: list[str]) -> str:
        """Links to the saved images, for the end of the file: their place in the text isn't decoded."""
        count = len(paths)
        note = Placeholder(
            "note", f"{count} embedded image{'' if count == 1 else 's'}; their place in the text is not decoded yet"
        )
        links = [f"![Image {n}]({path})" for n, path in enumerate(paths, 1)]
        return "\n\n".join([self.placeholder(note)] + links)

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

    def link(self, text: str, url: str) -> str:
        if self._html:
            return f'<a href="{html.escape(url)}">{text}</a>'
        return f"[{text}]({url})"

    def target_anchor(self, name: str) -> str:
        """An anchor for a cross-reference target that isn't a heading."""
        return f'<a id="{name}"></a>'

    def run_in_head(self, block: Paragraph) -> str:
        """A run-in head joined to the start of the paragraph after it: **Head.**"""
        text = _one_line(self.runs(block.runs)).strip()
        if not text.endswith((".", ":", ";", "!", "?", "\u2014")):
            text += "."
        return f"**{text}**"

    def heading(self, level: int, text: str) -> str:
        return "#" * level + " " + text

    def code_block(self, lines: list[str]) -> str:
        body = "\n".join(lines)
        fence = "```"
        while fence in body:
            fence += "`"
        return f"{fence}\n{body}\n{fence}"

    def cell(self, cell: TableCell) -> str:
        """One table cell on one line: paragraphs joined with <br>, pipes escaped.

        List paragraphs keep a bullet ("•") or their number, since a cell can't hold a Markdown list.
        """
        parts = []
        numbers: dict[str, int] = {}
        for p in cell.paragraphs:
            kind = self.styles.paragraph_kind(p.tag)
            if kind == "skip":
                continue
            text = self.inline("code", p.text) if kind == "code" and p.text.strip() and not self._html else self.runs(p.runs)
            text = " ".join(text.split())
            if kind == "ol":
                numbers["ol"] = numbers.get("ol", 0) + 1
                text = f"{numbers['ol']}. {text}"
            else:
                numbers.pop("ol", None)
                if kind == "ul":
                    text = "\u2022 " + text
            parts.append(text)
        joined = self.cell_break.join(t for t in parts if t)
        return joined if self._html else joined.replace("|", "\\|")

    def html_table(self, rows: list[list[TableCell]], heading_rows: int) -> str:
        """A table with straddled cells, as HTML: pipe tables have no spans."""
        self._html = True
        try:
            lines = ["<table>"]
            for n, row in enumerate(rows):
                if n == 0 and heading_rows:
                    lines.append("<thead>")
                if n == heading_rows:
                    lines.append("<tbody>")
                tag = "th" if n < heading_rows else "td"
                cells = []
                for c in row:
                    if c.hidden:
                        continue
                    attrs = (f' colspan="{c.colspan}"' if c.colspan > 1 else "") + (
                        f' rowspan="{c.rowspan}"' if c.rowspan > 1 else "")
                    cells.append(f"<{tag}{attrs}>{self.cell(c)}</{tag}>")
                lines.append("<tr>" + "".join(cells) + "</tr>")
                if n == heading_rows - 1:
                    lines.append("</thead>")
            if len(rows) > heading_rows:
                lines.append("</tbody>")
            lines.append("</table>")
            return "\n".join(lines)
        finally:
            self._html = False

    def table(self, table: Table) -> str:
        """A pipe table. A leading row with a single cell across the table is its title.

        A table with straddled cells (other than the title) is written as HTML.
        A table with no heading row gets an empty header row, which pipe tables need.
        """
        rows = list(table.rows)
        heading_rows = table.heading_rows
        out: list[str] = []
        while rows and heading_rows and len(rows[0]) > 1 and sum(1 for c in rows[0] if not c.hidden) == 1:
            title = self.cell(next(c for c in rows[0] if not c.hidden))
            if title:
                out.append(f"**{title}**")
            rows, heading_rows = rows[1:], heading_rows - 1
        spans = any(c.colspan > 1 or c.rowspan > 1 for r in rows for c in r if not c.hidden and self.cell(c))
        if not any(c.rowspan > 1 for r in rows for c in r):
            kept = [r for r in rows if any(self.cell(c) for c in r)]
            heading_rows -= sum(1 for r in rows[:heading_rows] if r not in kept)
            rows = kept
        if not rows:
            return "\n\n".join(out)
        if spans:
            out.append(self.html_table(rows, heading_rows))
            return "\n\n".join(out)
        width = max(len(r) for r in rows)
        lines = [[self.cell(c) for c in r] + [""] * (width - len(r)) for r in rows]
        if not heading_rows:
            lines.insert(0, [""] * width)
        lines.insert(1, ["---"] * width)
        out.append("\n".join("| " + " | ".join(line) + " |" for line in lines))
        return "\n\n".join(out)

    # ----- shared machinery ------------------------------------------------

    def xref(self, runs: list[Run]) -> str:
        """A cross-reference: its text without the page number, linked to its target when known."""
        text = "".join(r.text for r in runs)
        m = PAGE_REF_RE.search(text)
        keep = m.start() if m else len(text)
        kept: list[Run] = []
        for r in runs:
            if keep <= 0:
                break
            kept.append(Run(r.text[:keep], r.char_tag))
            keep -= len(r.text)
        src = runs[0].xref or ""
        body = "".join(self.inline(self.styles.character_kind(r.char_tag), r.text) for r in kept)
        if not body.strip(" \u00a0\u201c\u201d\"'"):
            body = self.escape(_xref_target_text(src))
        if m and text[m.end():].strip() == "" and body.endswith((" ", "\u00a0")):
            body = body.rstrip(" \u00a0")
        url = None
        if src in self._local:
            url = "#" + self._local[src]
        elif src:
            url = self.external.get(src)
        return self.link(body, url) if url and body.strip() else body

    def runs(self, runs: list[Run]) -> str:
        out: list[str] = []
        k = 0
        while k < len(runs):
            r = runs[k]
            if r.xref is not None:
                j = k
                while j < len(runs) and runs[j].xref == r.xref and runs[j].note is None and (
                    runs[j].condition, runs[j].hidden) == (r.condition, r.hidden):
                    j += 1
                text = self.xref(runs[k:j])
                if r.condition is not None:
                    text = self.condition_inline(r.condition, r.hidden, text)
                out.append(text)
                k = j
                continue
            if r.note is not None:
                out.append(self.footnote_ref(r.note))
                k += 1
                continue
            if r.condition is None:
                out.append(self.inline(self.styles.character_kind(r.char_tag), r.text))
                k += 1
                continue
            j = k
            while j < len(runs) and (runs[j].condition, runs[j].hidden) == (r.condition, r.hidden) and runs[j].xref is None:
                j += 1
            group = runs[k:j]
            if r.hidden:
                out.append(self.condition_inline(r.condition, True, "".join(x.text for x in group)))
            else:
                body = "".join(self.inline(self.styles.character_kind(x.char_tag), x.text) for x in group)
                out.append(self.condition_inline(r.condition, False, body))
            k = j
        return "".join(out)

    def anchors(self, doc: Document) -> dict[str, str]:
        """Each cross-reference target in ``doc`` (marker source text) to its anchor name.

        A heading's anchor is its slug, as GitHub and most site generators make
        it; any other paragraph gets an explicit anchor ``xref-<marker id>``.
        """
        out: dict[str, str] = {}
        used: dict[str, int] = {}
        for block in doc.blocks:
            if not isinstance(block, Paragraph) or block.hidden:
                continue
            kind = self.styles.paragraph_kind(block.tag)
            if kind.startswith("h") and kind[1:].isdigit():
                slug = _slug(_one_line(block.text))
                n = used.get(slug, 0)
                used[slug] = n + 1
                name = f"{slug}-{n}" if n else slug
            else:
                name = None
            for src in block.targets:
                out.setdefault(src, name or "xref-" + src.split(":", 1)[0])
        return out

    def render(self, doc: Document) -> str:
        self._local = self.anchors(doc)
        own = {r.xref for p in doc.paragraphs() for r in p.runs if r.xref}
        self._wanted = own | (self.referenced or set())
        return self._render(doc)

    def _is_page_title(self, doc: Document, block: Paragraph) -> bool:
        title = doc.metadata.get("title")
        return self.title_in_front_matter and bool(title) and " ".join(block.text.split()) == title

    def _target_prefix(self, block: Paragraph) -> str:
        names = dict.fromkeys(self._local[s] for s in block.targets if s in self._wanted and self._local.get(s, "").startswith("xref-"))
        return "".join(self.target_anchor(n) for n in names)

    def _render(self, doc: Document) -> str:
        out: list[str] = []
        # The last conditional block: (its index in out, condition, hidden, body), so a
        # neighbour with the same condition joins it.
        last: tuple[int, str, bool, str] | None = None
        pending_code: list[str] = []
        list_kind: str | None = None
        head: tuple[int, Paragraph] | None = None  # the last plain paragraph or heading: (index in out, block)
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
                    plain = Paragraph(block.tag, block.runs, targets=block.targets)
                    body = self._render(Document(doc.source, doc.version, [plain])).strip()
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
                text = self._target_prefix(block) + _one_line(self.runs(block.runs))
                if list_kind == kind and out:
                    out[-1] += f"\n{bullet} {text}"  # same list, no blank line
                else:
                    out.append(f"{bullet} {text}")
                list_kind = kind
                continue
            list_kind = None
            text = self.runs(block.runs)
            if not (kind.startswith("h") and kind[1:].isdigit()):
                text = self._target_prefix(block) + text
            if block.run_in and head is not None and head[0] == len(out) - 1 and kind not in ("code", "quote"):
                out.pop()
                text = self.run_in_head(head[1]) + " " + text.lstrip()
                if kind.startswith("h"):
                    kind = "p"
            head = None
            if kind.startswith("h") and kind[1:].isdigit():
                if kind == "h1" and not out and self._is_page_title(doc, block):
                    names = dict.fromkeys(self._local[s] for s in block.targets if s in self._wanted and s in self._local)
                    if names:
                        out.append("".join(self.target_anchor(n) for n in names))
                    continue
                head = (len(out), block)
                out.append(self.heading(int(kind[1:]), _one_line(text)))
            elif kind == "quote":
                out.append("> " + _one_line(text))
            else:
                if not text.strip():
                    continue
                head = (len(out), block)
                # Each line after a forced break could also read as a heading or list item.
                lines = [self.escape_line_start(t) for t in text.strip("\n").split("\n")]
                text = self.line_break().join(lines)
                if self.tag_comments and block.tag not in self.styles.paragraph:
                    text = self.comment(f"tag: {block.tag}") + "\n" + text
                out.append(text)
        flush_code()
        for number, paras in doc.footnotes:
            texts = [_one_line(self.runs(p.runs)) for p in paras if p.text.strip()]
            # Later paragraphs of a footnote are indented, as GFM footnotes continue.
            out.append(self.footnote(number, "\n\n".join(texts[:1] + ["    " + t for t in texts[1:]])))
        body = "\n\n".join(out) + "\n" if out else ""
        return self.front_matter(doc.metadata) + body


def _xref_target_text(src: str) -> str:
    """The target's text from a cross-reference source "<id>: <tag>: <text>"."""
    parts = src.split(": ", 2)
    return " ".join(parts[-1].split()) if len(parts) == 3 else ""


def _slug(text: str) -> str:
    """A heading's anchor as GitHub makes it: lower case, punctuation removed, spaces to hyphens."""
    text = re.sub(r"[^\w\- ]", "", text.strip().lower().replace("\u00a0", " "))
    return text.replace(" ", "-")


def _one_line(text: str) -> str:
    """Forced line breaks as spaces, for blocks that must stay on one line."""
    return " ".join(t for t in text.split("\n") if t.strip()) if "\n" in text else text


_MDX_HTML_ESCAPE_RE = re.compile(r"[{}*_`\[\]\\~]")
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
        if self._html:  # inside JSX, braces start expressions and backslashes don't escape
            # MDX also reads Markdown inside JSX, so emphasis and code markers become references too.
            return _MDX_HTML_ESCAPE_RE.sub(lambda m: f"&#{ord(m.group())};", html.escape(text, quote=False))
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
