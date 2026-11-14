"""Command-line interface: fm2md convert | tags | info."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from fm2md import __version__
from fm2md.config import ConfigError, load_style_map
from fm2md.markdown import FLAVORS
from fm2md.reader import NotImplementedYetError, UnsupportedFileError, read_document
from fm2md.signature import NotFrameMakerError, read_signature

log = logging.getLogger("fm2md")

# Exit codes
OK, FAILED, USAGE = 0, 1, 2


def _inputs(path: Path) -> list[Path]:
    """Expand an input path into the .fm files to process, in order."""
    sig = read_signature(path)
    if sig.kind == "book":
        raise NotImplementedYetError(
            f"{path}: FrameMaker {sig.version} book recognised, but book parsing is not implemented yet"
        )
    return [path]


def cmd_convert(args: argparse.Namespace) -> int:
    try:
        styles = load_style_map(args.config)
    except (ConfigError, OSError) as e:
        log.error("config: %s", e)
        return USAGE
    renderer = FLAVORS[args.flavor](styles)
    out_dir = Path(args.output)
    status = OK
    for src in _inputs(Path(args.input)):
        try:
            doc = read_document(src)
        except (NotFrameMakerError, UnsupportedFileError, NotImplementedYetError) as e:
            log.error("%s", e)
            status = FAILED
            continue
        out_dir.mkdir(parents=True, exist_ok=True)
        dest = out_dir / (src.stem + ".md")
        dest.write_text(renderer.render(doc), encoding="utf-8")
        log.info("wrote %s", dest)
    return status


def cmd_tags(args: argparse.Namespace) -> int:
    status = OK
    for src in _inputs(Path(args.input)):
        try:
            doc = read_document(src)
        except (NotFrameMakerError, UnsupportedFileError, NotImplementedYetError) as e:
            log.error("%s", e)
            status = FAILED
            continue
        print(f"# {src}")
        print("paragraph tags:")
        for t in sorted(doc.paragraph_tags()):
            print(f"  {t}")
        print("character tags:")
        for t in sorted(doc.char_tags()):
            print(f"  {t}")
    return status


def cmd_info(args: argparse.Namespace) -> int:
    path = Path(args.input)
    sig = read_signature(path)
    print(f"file:      {path}")
    print(f"size:      {path.stat().st_size} bytes")
    print(f"signature: <{sig.keyword} {sig.version}> ({sig.length} bytes)")
    print(f"kind:      {sig.kind}")
    print(f"version:   {sig.version} (major {sig.major_version})")
    return OK


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fm2md", description="Convert FrameMaker .fm/.book files to Markdown.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("-v", "--verbose", action="store_true", help="show progress and debug messages")
    sub = p.add_subparsers(dest="command", required=True)

    c = sub.add_parser("convert", help="convert a .fm or .book file to Markdown")
    c.add_argument("input", help="a .fm file or a .book file")
    c.add_argument("-o", "--output", required=True, help="output directory")
    c.add_argument("--config", help="style mapping file (.json or .toml)")
    c.add_argument("--flavor", choices=sorted(FLAVORS), default="plain", help="Markdown flavor (default: plain)")
    c.set_defaults(func=cmd_convert)

    t = sub.add_parser("tags", help="list paragraph and character tags used in a file or book")
    t.add_argument("input")
    t.set_defaults(func=cmd_tags)

    i = sub.add_parser("info", help="show the version and basic structure of a file")
    i.add_argument("input")
    i.set_defaults(func=cmd_info)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO if args.command == "convert" else logging.WARNING,
        format="fm2md: %(levelname)s: %(message)s",
    )
    try:
        return args.func(args)
    except FileNotFoundError as e:
        log.error("%s: %s", e.filename, e.strerror)
        return FAILED
    except (NotFrameMakerError, NotImplementedYetError, UnsupportedFileError) as e:
        log.error("%s", e)
        return FAILED


if __name__ == "__main__":
    sys.exit(main())
