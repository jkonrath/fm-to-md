#!/usr/bin/env python3
"""Exploration helpers for reverse-engineering the binary .fm format (Phase 1).

Standard library only. These are research tools, not part of the converter.

    fmexplore.py hexdump FILE [--start N] [--length N]
    fmexplore.py strings FILE [--min N] [--utf16]
    fmexplore.py diff FILE_A FILE_B [--context N]
    fmexplore.py find FILE TEXT          # find ASCII/UTF-16/UTF-16BE occurrences
    fmexplore.py common FILE...          # strings present in every file
    fmexplore.py lines FILE [--cells]    # FM12 text-line records (see FORMAT_NOTES.md)

Offsets are printed in hex. Numbers on the command line accept 0x prefixes.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path


def _int(s: str) -> int:
    return int(s, 0)


def hexdump(data: bytes, start: int = 0, length: int | None = None, width: int = 16) -> str:
    end = len(data) if length is None else min(len(data), start + length)
    lines = []
    for off in range(start - start % width, end, width):
        chunk = data[max(off, start) : min(off + width, end)]
        pad = max(off, start) - off
        hexpart = "   " * pad + " ".join(f"{b:02x}" for b in chunk)
        asc = " " * pad + "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append(f"{off:08x}  {hexpart:<{width * 3}} |{asc:<{width}}|")
    return "\n".join(lines)


def ascii_strings(data: bytes, min_len: int = 4) -> list[tuple[int, str]]:
    pat = re.compile(rb"[\x20-\x7e\t]{%d,}" % min_len)
    return [(m.start(), m.group().decode("ascii")) for m in pat.finditer(data)]


def utf16_strings(data: bytes, min_len: int = 4) -> list[tuple[int, str, str]]:
    found = []
    for enc, pat in (
        ("le", re.compile(rb"(?:[\x20-\x7e]\x00){%d,}" % min_len)),
        ("be", re.compile(rb"(?:\x00[\x20-\x7e]){%d,}" % min_len)),
    ):
        for m in pat.finditer(data):
            found.append((m.start(), enc, m.group().decode("utf-16-" + enc)))
    return sorted(found)


def diff_regions(a: bytes, b: bytes) -> list[tuple[int, int]]:
    """Byte ranges [start, end) where a and b differ (compared position by position)."""
    regions = []
    n = min(len(a), len(b))
    i = 0
    while i < n:
        if a[i] != b[i]:
            j = i
            while j < n and a[j] != b[j]:
                j += 1
            regions.append((i, j))
            i = j
        else:
            i += 1
    if len(a) != len(b):
        regions.append((n, max(len(a), len(b))))
    return regions


def find_text(data: bytes, text: str) -> list[tuple[int, str]]:
    hits = []
    for label, enc in (("ascii", "latin-1"), ("utf-16le", "utf-16-le"), ("utf-16be", "utf-16-be")):
        needle = text.encode(enc, "replace")
        start = 0
        while (k := data.find(needle, start)) != -1:
            hits.append((k, label))
            start = k + 1
    return sorted(hits)


# A text line record, as seen in FrameMaker 12 samples (see FORMAT_NOTES.md):
#   40 01 02 <flags> <length> <length bytes of UTF-8 text with inline escapes>
LINE_RE = re.compile(rb"\x40\x01\x02(.)(.)", re.S)
LINE_PARA_START = 0x20
LINE_PARA_END = 0x40
LINE_IN_CELL = 0x04


def text_lines(data: bytes, include_cells: bool = False) -> list[tuple[int, int, bytes]]:
    """(offset, flags, raw text) for each candidate text-line record."""
    out = []
    for m in LINE_RE.finditer(data):
        flags, length = m.group(1)[0], m.group(2)[0]
        if flags & LINE_IN_CELL and not include_cells:
            continue
        out.append((m.start(), flags, data[m.end() : m.end() + length]))
    return out


def show_escapes(raw: bytes) -> str:
    """Decode line text, showing inline escapes (ESC len payload ESC) as {1b:70 18}."""
    out = bytearray()
    i = 0
    while i < len(raw):
        b = raw[i]
        if b in (0x1B, 0x1C) and i + 1 < len(raw):
            n = raw[i + 1]
            end = i + 2 + n
            if end < len(raw) and raw[end] == b:
                out += ("{%02x:%s}" % (b, raw[i + 2 : end].hex(" "))).encode()
                i = end + 1
                continue
        out.append(b)
        i += 1
    text = out.decode("utf-8", "backslashreplace")
    return text.replace("\n", "\u00b6").replace("\t", "\u2192").replace("\x11", "\u21e5")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    h = sub.add_parser("hexdump")
    h.add_argument("file")
    h.add_argument("--start", type=_int, default=0)
    h.add_argument("--length", type=_int, default=256)
    s = sub.add_parser("strings")
    s.add_argument("file")
    s.add_argument("--min", type=int, default=4)
    s.add_argument("--utf16", action="store_true", help="also look for UTF-16 strings")
    d = sub.add_parser("diff")
    d.add_argument("a")
    d.add_argument("b")
    d.add_argument("--context", type=int, default=16)
    d.add_argument("--max", type=int, default=50, help="max regions to show")
    f = sub.add_parser("find")
    f.add_argument("file")
    f.add_argument("text")
    c = sub.add_parser("common")
    c.add_argument("files", nargs="+")
    c.add_argument("--min", type=int, default=4)
    ln = sub.add_parser("lines")
    ln.add_argument("file")
    ln.add_argument("--cells", action="store_true", help="include table-cell lines")
    args = p.parse_args(argv)

    if args.cmd == "hexdump":
        print(hexdump(Path(args.file).read_bytes(), args.start, args.length))
    elif args.cmd == "strings":
        data = Path(args.file).read_bytes()
        for off, text in ascii_strings(data, args.min):
            print(f"{off:08x} a  {text}")
        if args.utf16:
            for off, enc, text in utf16_strings(data, args.min):
                print(f"{off:08x} {enc} {text}")
    elif args.cmd == "diff":
        a, b = Path(args.a).read_bytes(), Path(args.b).read_bytes()
        print(f"sizes: {len(a)} vs {len(b)} (delta {len(b) - len(a):+d})")
        regions = diff_regions(a, b)
        print(f"{len(regions)} differing region(s)")
        for start, end in regions[: args.max]:
            lo = max(0, start - args.context)
            print(f"\n--- {start:08x}..{end:08x} ({end - start} bytes)")
            print("A:\n" + hexdump(a, lo, end - lo + args.context))
            print("B:\n" + hexdump(b, lo, end - lo + args.context))
    elif args.cmd == "find":
        for off, label in find_text(Path(args.file).read_bytes(), args.text):
            print(f"{off:08x} {label}")
    elif args.cmd == "common":
        sets = [{t for _, t in ascii_strings(Path(fn).read_bytes(), args.min)} for fn in args.files]
        for t in sorted(set.intersection(*sets)):
            print(t)
    elif args.cmd == "lines":
        for off, flags, raw in text_lines(Path(args.file).read_bytes(), args.cells):
            mark = ("[" if flags & LINE_PARA_START else " ") + ("]" if flags & LINE_PARA_END else " ")
            print(f"{off:08x} {flags:02x} {mark} {show_escapes(raw)}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:  # e.g. piped into head
        sys.exit(0)
