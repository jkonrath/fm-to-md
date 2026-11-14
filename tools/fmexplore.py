#!/usr/bin/env python3
"""Exploration helpers for reverse-engineering the binary .fm format (Phase 1).

Standard library only. These are research tools, not part of the converter.

    fmexplore.py hexdump FILE [--start N] [--length N]
    fmexplore.py strings FILE [--min N] [--utf16]
    fmexplore.py diff FILE_A FILE_B [--context N]
    fmexplore.py find FILE TEXT          # find ASCII/UTF-16/UTF-16BE occurrences
    fmexplore.py common FILE...          # strings present in every file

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
    return 0


if __name__ == "__main__":
    sys.exit(main())
