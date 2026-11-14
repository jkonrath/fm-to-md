"""Read the ordered chapter list from a binary FrameMaker .book file.

Findings behind this (see FORMAT_NOTES.md, "Book files"):

- Paths are stored in FrameMaker's device-independent form: ``<c>`` starts a
  path component, ``<u>`` means the parent directory, ``<r>`` the root and
  ``<v>`` a volume. Each path is a one-byte length followed by the text.
- A book holds two groups of paths. The first is a table of every file the
  book has ever referred to (including stale ones), packed together near the
  start. The second group comes later, one path per component record, in
  book order. That second group is the chapter list.
- A generated component (TOC, index, lists) has a short length-prefixed type
  name such as ``TOC`` right after its path; ordinary chapters have a 0 byte.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from fm2md.signature import NotFrameMakerError, parse_signature

_PATH_RE = re.compile(rb"([\x04-\x7f])(<[cuvr]>)")
_SUFFIXES = (b".fm", b".book", b".mif")
# Paths further apart than this are no longer part of the packed path table.
_TABLE_GAP = 40


@dataclass(frozen=True)
class Component:
    path: str  # relative POSIX path, e.g. "chapter1.fm" or "../common/preface.fm"
    generated: str | None = None  # e.g. "TOC" for a generated file, else None

    @property
    def is_generated(self) -> bool:
        return self.generated is not None


def decode_path(raw: str) -> str:
    """Turn ``<u><c>common<c>preface.fm`` into ``../common/preface.fm``."""
    parts: list[str] = []
    absolute = False
    for token, value in re.findall(r"<([cuvr])>([^<]*)", raw):
        if token == "u":
            parts.append("..")
        elif token == "c":
            parts.append(value)
        elif token in ("r", "v"):
            absolute = True
            if value:
                parts.append(value)
    path = "/".join(parts)
    return "/" + path if absolute else path


def _length_prefixed_paths(data: bytes) -> list[tuple[int, int, str]]:
    """(offset, end, raw path) for each length-prefixed FrameMaker path."""
    out = []
    for m in _PATH_RE.finditer(data):
        n = m.group(1)[0]
        start = m.start() + 1
        raw = data[start : start + n]
        if len(raw) == n and raw.endswith(_SUFFIXES) and all(32 <= c < 127 for c in raw):
            out.append((m.start(), start + n, raw.decode("ascii")))
    return out


def _generated_type(data: bytes, end: int) -> str | None:
    n = data[end] if end < len(data) else 0
    if 1 <= n <= 8:
        name = data[end + 1 : end + 1 + n]
        if len(name) == n and name.isalpha() and name.isupper():
            return name.decode("ascii")
    return None


def parse_book(data: bytes) -> list[Component]:
    sig = parse_signature(data)
    if sig.kind != "book":
        raise NotFrameMakerError(f"not a binary book file (signature <{sig.keyword} {sig.version}>)")
    paths = _length_prefixed_paths(data)
    if not paths:
        return []
    # Skip the packed path table at the front.
    i = 1
    while i < len(paths) and paths[i][0] - paths[i - 1][1] <= _TABLE_GAP:
        i += 1
    components = []
    for _, end, raw in paths[i:]:
        components.append(Component(decode_path(raw), _generated_type(data, end)))
    return components


def read_book(path: str | Path) -> list[Component]:
    return parse_book(Path(path).read_bytes())


def resolve(book_path: str | Path, component: Component) -> Path:
    """Filesystem path of a component, relative to the book's directory."""
    return Path(book_path).parent / PurePosixPath(component.path)
