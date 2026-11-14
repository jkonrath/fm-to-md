#!/usr/bin/env python3
"""Research prototype: recover a FrameMaker document's main text flow in order.

Standard library only. Not part of the converter yet; the heuristics here are
described in FORMAT_NOTES.md ("Reading order") and are expected to change.

    fmflow.py paras FILE.fm               # main-flow paragraphs in reading order
    fmflow.py segments FILE.fm            # stored segments with frame and sequence numbers
    fmflow.py eval ANSWER.txt FILE.fm...  # score order against text extracted from the PDF

For `eval`, make ANSWER.txt with any PDF-to-text tool (for example
`pdftotext book.pdf book.txt`). It is only used as an answer key.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# Text-line record prefix by version. FM10/12: 40 01, FM9: 40 00, FM7: 00 00.
# The prefix is followed by a 2-byte flags field, a length byte and the text.
_PREFIX = {"7": b"\x00\x00", "9": b"\x40\x00", "10": b"\x40\x01", "11": b"\x40\x01", "12": b"\x40\x01"}
_FLAGS_HI = b"\x00\x02\x22\x42"  # high flag bytes seen in samples
PARA_START = 0x20
PARA_END = 0x40

_OBJ_RE = re.compile(rb"\x00\x00\x19(?:[\x80-\xbf].|[\x00-\x7f])\x00(.)", re.S)
_TAILS = [
    re.compile(rb"\x01[\x00-\x0f]\x00\x00\x00$"),
    re.compile(rb"\x01\x00\x00\x01(?:[\x80-\xbf].|[\x00-\x7f])\x00$", re.S),
]
OBJ_BODY = 0x11  # object type seen before main-flow segments (0x12: table cells and other flows)


def major_version(data: bytes) -> str:
    m = re.match(rb"<MakerFile (\d+)", data)
    if not m:
        raise ValueError("not a binary FrameMaker document")
    return m.group(1).decode()


def read_int(b: bytes, i: int) -> tuple[int, int] | None:
    """Compact integer: one byte below 0x80, else two bytes ((b0 & 0x3f) << 8 | b1)."""
    if i >= len(b):
        return None
    x = b[i]
    if x < 0x80:
        return x, i + 1
    if x < 0xC0 and i + 1 < len(b):
        return ((x & 0x3F) << 8) | b[i + 1], i + 2
    return None


def read_measure(b: bytes, i: int) -> int | None:
    """Skip a packed measurement; returns the index after it."""
    if i >= len(b):
        return None
    x = b[i]
    return i + (1 if x < 0x80 else 3 if x < 0xC0 else 4 if x < 0xFF else 5)


def line_header_len(gap: bytes) -> int:
    """Length of the delta-coded line header at the end of ``gap`` (0 if none).

    Header = mask byte, then fields present per mask bit: 0x01 int, 0x02 int,
    0x04 measure, 0x08 measure, 0x10 measure, 0x20 measure; 0x40 is a flag.
    """
    best = 0
    for k in range(1, min(len(gap), 16) + 1):
        h = gap[-k:]
        mask, i = h[0], 1
        ok = True
        for bit, kind in ((1, "i"), (2, "i"), (4, "m"), (8, "m"), (0x10, "m"), (0x20, "m")):
            if mask & bit:
                if kind == "i":
                    r = read_int(h, i)
                    i = r[1] if r else None
                else:
                    i = read_measure(h, i)
                if i is None:
                    ok = False
                    break
        if ok and i == len(h):
            best = k
    return best


def segment_header(pre: bytes) -> list[int] | None:
    """[link1, link2, frame, seq] from the bytes before a segment's first line."""
    for tail in _TAILS:
        m = tail.search(pre)
        if not m:
            continue
        end = m.start()
        for k in range(4, 9):
            st = end - k
            if st < 1:
                break
            vals, i = [], st
            for _ in range(4):
                r = read_int(pre, i)
                if r is None:
                    break
                vals.append(r[0])
                i = r[1]
            if len(vals) == 4 and i == end and pre[st - 1] == 0 and vals[2] > 0 and vals[3] > 0:
                return vals
    return None


def lines(data: bytes):
    """(offset, flags, raw text) for each text-line record."""
    prefix = _PREFIX[major_version(data)]
    pat = re.compile(re.escape(prefix) + b"([" + re.escape(_FLAGS_HI) + b"])(.)(.)", re.S)
    for m in pat.finditer(data):
        flags, n = m.group(2)[0], m.group(3)[0]
        yield m.start(), flags, data[m.end() : m.end() + n]


def strip_escapes(raw: bytes) -> bytes:
    """Remove inline escapes of the form ESC <n> <n bytes> ESC (ESC = 1b or 1c)."""
    out, i = bytearray(), 0
    while i < len(raw):
        b = raw[i]
        if b in (0x1B, 0x1C) and i + 1 < len(raw):
            end = i + 2 + raw[i + 1]
            if end < len(raw) and raw[end] == b:
                i = end + 1
                continue
        out.append(b)
        i += 1
    return bytes(out)


def segments(data: bytes) -> list[dict]:
    segs: list[dict] = []
    cur = None
    prev_end = 0
    for off, flags, raw in lines(data):
        gap = data[prev_end:off]
        prev_end = off + 5 + len(raw)
        pre = gap[: len(gap) - line_header_len(gap)]
        hdr = segment_header(pre)
        if hdr:
            objs = list(_OBJ_RE.finditer(data, max(0, off - 160), off))
            cur = {
                "off": off,
                "links": hdr[:2],
                "frame": hdr[2],
                "seq": hdr[3],
                "type": objs[-1].group(1)[0] if objs else None,
                "lines": [],
            }
            segs.append(cur)
        elif cur is None or len(gap) > 96:
            cur = {"off": off, "links": None, "frame": None, "seq": None, "type": None, "lines": []}
            segs.append(cur)
        cur["lines"].append((flags, raw))
    return segs


def main_flow(data: bytes) -> list[dict]:
    """Segments of the main text flow, sorted into reading order."""
    segs = [s for s in segments(data) if s["seq"] is not None and (s["type"] == OBJ_BODY or s["seq"] > 1)]
    return sorted(segs, key=lambda s: s["seq"])


def paragraphs(data: bytes, encoding: str = "utf-8") -> list[str]:
    paras: list[str] = []
    for seg in main_flow(data):
        for flags, raw in seg["lines"]:
            text = strip_escapes(raw).decode(encoding, "replace")
            if flags & PARA_START or not paras:
                paras.append(text)
            else:
                paras[-1] += text
    return paras


def _norm(s: str) -> str:
    s = re.sub(r"[\x00-\x08\x0b-\x1f]", " ", s)
    s = s.replace("’", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", s).strip()


def _lis_len(xs: list[int]) -> int:
    import bisect

    tails: list[int] = []
    for x in xs:
        i = bisect.bisect_left(tails, x)
        tails[i : i + 1] = [x]
    return len(tails)


def score(paras: list[str], answer: str) -> tuple[int, int, int, int]:
    """(paragraphs checked, in order, out of order, not found) against answer text.

    "In order" is the longest run of paragraphs whose positions in the answer
    text increase (a longest increasing subsequence), so one misplaced
    paragraph costs one, not everything after it.
    """
    keys = [k for k in (_norm(p)[:60] for p in paras) if len(k) >= 25]
    if not keys:
        return 0, 0, 0, 0
    # Anchor past the table of contents: first spot where two leading paragraphs sit close together.
    anchor = 0
    for j in range(min(3, len(keys) - 1)):
        for m in re.finditer(re.escape(keys[j]), answer):
            if 0 <= answer.find(keys[j + 1], m.start()) - m.start() < 6000:
                anchor = m.start()
                break
        if anchor:
            break
    pos, miss = [], 0
    for k in keys:
        i = answer.find(k, anchor)
        if i < 0:
            i = answer.find(k)
        if i < 0:
            miss += 1
        else:
            pos.append(i)
    ok = _lis_len(pos)
    return len(keys), ok, len(pos) - ok, miss


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("paras")
    a.add_argument("file")
    b = sub.add_parser("segments")
    b.add_argument("file")
    e = sub.add_parser("eval")
    e.add_argument("answer")
    e.add_argument("files", nargs="+")
    args = p.parse_args(argv)

    if args.cmd == "paras":
        for text in paragraphs(Path(args.file).read_bytes()):
            print(text.rstrip("\n").replace("\n", " "))
    elif args.cmd == "segments":
        for s in segments(Path(args.file).read_bytes()):
            print(f"{s['off']:08x} frame={s['frame']} seq={s['seq']} type={s['type']} lines={len(s['lines'])}")
    elif args.cmd == "eval":
        answer = _norm(Path(args.answer).read_text(encoding="utf-8", errors="replace"))
        totals = [0, 0, 0, 0]
        for fn in args.files:
            try:
                r = score(paragraphs(Path(fn).read_bytes()), answer)
            except (ValueError, KeyError) as err:
                print(f"{Path(fn).name}: skipped ({err})")
                continue
            totals = [t + v for t, v in zip(totals, r)]
            print(f"{Path(fn).name:32} checked={r[0]:4d} in-order={r[1]:4d} out-of-order={r[2]:3d} not-found={r[3]:3d}")
        print(f"{'TOTAL':32} checked={totals[0]:4d} in-order={totals[1]:4d} out-of-order={totals[2]:3d} not-found={totals[3]:3d}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:
        sys.exit(0)
