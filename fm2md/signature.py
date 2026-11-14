"""Detect what kind of FrameMaker file we have from its leading signature.

Binary FrameMaker files begin with a readable ASCII signature such as
``<MakerFile 12.0>`` (documents) or ``<BookFile 12.0>`` (books). MIF, the text
interchange format, begins with ``<MIFFile 12.00>``. This module only reads the
signature; everything after it is format-specific and lives in other modules.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

# How many leading bytes to examine. Signatures seen so far are well under 64.
SIGNATURE_WINDOW = 64

_SIGNATURE_RE = re.compile(rb"^<(?P<kind>[A-Za-z]+)\s+(?P<version>[0-9][0-9A-Za-z.]*)\s*>")

# Signature keyword -> our name for the file kind.
KINDS = {
    b"MakerFile": "document",
    b"BookFile": "book",
    b"MIFFile": "mif",
    b"Book": "mif-book",  # MIF books start with <Book x.y>
}


class NotFrameMakerError(ValueError):
    """Raised when a file does not start with a recognised FrameMaker signature."""


@dataclass(frozen=True)
class Signature:
    kind: str  # "document", "book", "mif", "mif-book", or "unknown:<Keyword>"
    keyword: str  # the raw keyword, e.g. "MakerFile"
    version: str  # the version text as written, e.g. "12.0"
    length: int  # number of bytes the signature occupies, including '>'

    @property
    def major_version(self) -> int | None:
        m = re.match(r"\d+", self.version)
        return int(m.group()) if m else None

    @property
    def is_binary(self) -> bool:
        return self.kind in ("document", "book")


def parse_signature(data: bytes) -> Signature:
    """Parse the signature at the start of ``data``.

    Raises NotFrameMakerError if no ``<Keyword version>`` signature is present.
    """
    m = _SIGNATURE_RE.match(data[:SIGNATURE_WINDOW])
    if not m:
        preview = data[:16]
        raise NotFrameMakerError(f"no FrameMaker signature found (file starts with {preview!r})")
    keyword = m.group("kind")
    kind = KINDS.get(keyword, "unknown:" + keyword.decode("ascii", "replace"))
    return Signature(
        kind=kind,
        keyword=keyword.decode("ascii"),
        version=m.group("version").decode("ascii"),
        length=m.end(),
    )


def read_signature(path: str | Path) -> Signature:
    with open(path, "rb") as f:
        return parse_signature(f.read(SIGNATURE_WINDOW))
