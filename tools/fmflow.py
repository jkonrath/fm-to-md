#!/usr/bin/env python3
"""Research prototype: recover a FrameMaker document's main text flow in order.

Standard library only. The decoding lives in fm2md/fmtext.py; this tool adds
views for research and an accuracy check against PDF text (FORMAT_NOTES.md).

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

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fm2md import fmtext  # noqa: E402


def paragraphs(data: bytes) -> list[str]:
    """Main-flow paragraph texts in reading order."""
    return [p.text for p in fmtext.paragraphs(data)]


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
    # Repeated text (code lines, common headings) occurs more than once in the
    # answer: take the first occurrence after the previous paragraph's position.
    pos, miss, last = [], 0, anchor
    for k in keys:
        i = answer.find(k, last)
        if i < 0:
            i = answer.find(k, anchor)
        if i < 0:
            i = answer.find(k)
        if i < 0:
            miss += 1
        else:
            pos.append(i)
            if i >= last or answer.count(k) == 1:
                last = i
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
        data = Path(args.file).read_bytes()
        guesser = fmtext.TagGuesser.from_data(data)
        for p in fmtext.paragraphs(data):
            font = p.main_font()
            print(f"[{guesser.guess(font) or '?'} font={font}] {p.text}")
    elif args.cmd == "segments":
        for s in fmtext.segments(Path(args.file).read_bytes()):
            kind = f"table={s.table}" if s.table is not None else f"type={s.obj_type}"
            print(f"{s.offset:08x} frame={s.frame} seq={s.seq} {kind} lines={len(s.lines)}")
    elif args.cmd == "eval":
        answer = _norm(Path(args.answer).read_text(encoding="utf-8", errors="replace"))
        totals = [0, 0, 0, 0]
        for fn in args.files:
            try:
                r = score(paragraphs(Path(fn).read_bytes()), answer)
            except fmtext.FormatError as err:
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
