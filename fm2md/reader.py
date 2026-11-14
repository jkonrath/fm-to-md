"""Read a binary FrameMaker document into the intermediate model.

Only the signature is understood so far. Text extraction (Phase 2) will be
filled in here as FORMAT_NOTES.md records how text runs and tags are stored.
"""

from __future__ import annotations

from pathlib import Path

from fm2md.model import Document
from fm2md.signature import NotFrameMakerError, parse_signature


class UnsupportedFileError(Exception):
    pass


class NotImplementedYetError(Exception):
    """The file is valid but the reader can't decode it yet."""


def read_document(path: str | Path) -> Document:
    path = Path(path)
    data = path.read_bytes()
    sig = parse_signature(data)
    if sig.kind == "mif" or sig.kind == "mif-book":
        raise UnsupportedFileError(f"{path}: MIF input is not supported; this tool reads binary .fm files")
    if sig.kind == "book":
        raise UnsupportedFileError(f"{path}: this is a book file; pass it to 'convert' as a book")
    if sig.kind != "document":
        raise NotFrameMakerError(f"{path}: unrecognised signature <{sig.keyword} {sig.version}>")
    raise NotImplementedYetError(
        f"{path}: FrameMaker {sig.version} document recognised, "
        "but text extraction is not implemented yet (see FORMAT_NOTES.md)"
    )
