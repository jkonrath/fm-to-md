"""Command-line interface: fm2md convert | tags | info."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from fm2md import __version__
from fm2md.book import read_book, resolve
from fm2md import fern, imports
from fm2md.config import ConfigError, load_style_map
from fm2md.markdown import FLAVORS
from fm2md.model import Placeholder
from fm2md.reader import NotImplementedYetError, UnsupportedFileError, read_document
from fm2md.signature import NotFrameMakerError, read_signature

log = logging.getLogger("fm2md")

# Exit codes
OK, FAILED, USAGE = 0, 1, 2


def _book_tree(path: Path, seen: frozenset[Path] = frozenset()) -> list[Path | tuple[Path, list]]:
    """A book's chapters in book order; a book inside the book is (its path, its own tree).

    Generated components (TOC, index, lists) are skipped: the output gets
    its own index or navigation instead.
    """
    seen = seen | {path.resolve()}
    tree: list[Path | tuple[Path, list]] = []
    for comp in read_book(path):
        if comp.is_generated:
            log.debug("skipping generated component %s (%s)", comp.path, comp.generated)
            continue
        sub = resolve(path, comp)
        if sub.suffix.lower() == ".book" and sub.exists() and read_signature(sub).kind == "book":
            if sub.resolve() in seen:
                log.warning("%s includes itself; skipped", sub)
                continue
            tree.append((sub, _book_tree(sub, seen)))
        else:
            tree.append(sub)
    return tree


def _flatten(tree: list) -> list[Path]:
    out: list[Path] = []
    for item in tree:
        out.extend(_flatten(item[1]) if isinstance(item, tuple) else [item])
    return out


def _inputs(path: Path) -> list[Path]:
    """Expand an input path into the .fm files to process, in book order."""
    if read_signature(path).kind == "book":
        return _flatten(_book_tree(path))
    return [path]


def _md_name(src: Path, used: set[str], ext: str = ".md") -> str:
    """Output file name for a chapter; book chapters from different folders may share a stem."""
    name = src.stem + ext
    n = 2
    while name in used:
        name = f"{src.stem}-{n}{ext}"
        n += 1
    used.add(name)
    return name


def write_index(out_dir: Path, title: str, chapters: list[tuple[str, str]]) -> Path:
    """Write index.md linking the converted chapters in book order."""
    lines = [f"# {title}", ""]
    lines += [f"1. [{label}]({fname})" for label, fname in chapters]
    dest = out_dir / "index.md"
    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return dest


def _convert_one(src: Path, args: argparse.Namespace, renderer, variables, dest_dir: Path, used: set[str], ext: str):
    """Convert one .fm file; returns (Document, output path), or None when it failed."""
    try:
        doc = read_document(src, variables)
        if args.no_metadata:
            doc.metadata = {}
    except (NotFrameMakerError, UnsupportedFileError, NotImplementedYetError, OSError) as e:
        log.error("%s", e)
        return None
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / _md_name(src, used, ext)
    text = renderer.render(doc)
    if args.images and doc.images:
        image_dir = dest_dir / (dest.stem + "-images")
        image_dir.mkdir(exist_ok=True)
        for n, (ext_, blob) in enumerate(doc.images, 1):
            (image_dir / f"image-{n}.{ext_}").write_bytes(blob)
        count = len(doc.images)
        note = (
            f"{count} embedded image{'' if count == 1 else 's'} saved in {image_dir.name}/; "
            "their place in the text is not decoded yet"
        )
        text += "\n" + renderer.placeholder(Placeholder("note", note)) + "\n"
    dest.write_text(text, encoding="utf-8")
    log.info("wrote %s", dest)
    return doc, dest


def cmd_convert(args: argparse.Namespace) -> int:
    try:
        styles = load_style_map(args.config)
    except (ConfigError, OSError) as e:
        log.error("config: %s", e)
        return USAGE
    if args.fern and args.flavor not in ("plain", "mdx"):
        log.error("--fern writes MDX; it can't be combined with --flavor %s", args.flavor)
        return USAGE
    renderer = FLAVORS["mdx" if args.fern else args.flavor](styles)
    try:
        variables = imports.run(args.imports or []).variables
    except (NotFrameMakerError, OSError) as e:
        log.error("import: %s", e)
        return USAGE
    out_dir = Path(args.output)
    src_path = Path(args.input)
    is_book = read_signature(src_path).kind == "book"
    tree: list = _book_tree(src_path) if is_book else [src_path]
    status = OK
    used: set[str] = set()

    if args.fern:
        fern_dir = out_dir / fern.FERN_DIR
        pages_dir = fern_dir / fern.PAGES_DIR

        def walk(items: list) -> list:
            nonlocal status
            nav: list = []
            for item in items:
                if isinstance(item, tuple):
                    nav.append(fern.Section(item[0].stem, walk(item[1])))
                    continue
                done = _convert_one(item, args, renderer, variables, pages_dir, used, ".mdx")
                if done is None:
                    status = FAILED
                    continue
                doc, dest = done
                title = fern.page_title(doc, styles, item.stem)
                nav.append(fern.Page(title, f"{fern.PAGES_DIR}/{dest.name}"))
            return nav

        nav = walk(tree)
        if nav:
            if is_book:
                nav = [fern.Section(src_path.stem, nav)]
            for name, text in (("docs.yml", fern.docs_yml(src_path.stem, nav)), ("fern.config.json", fern.CONFIG_JSON)):
                dest = fern_dir / name
                dest.write_text(text, encoding="utf-8")
                log.info("wrote %s", dest)
        return status

    chapters: list[tuple[str, str]] = []
    for src in _flatten(tree):
        done = _convert_one(src, args, renderer, variables, out_dir, used, ".md")
        if done is None:
            status = FAILED
            continue
        chapters.append((src.stem, done[1].name))
    if is_book and chapters:
        log.info("wrote %s", write_index(out_dir, src_path.stem, chapters))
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
            note = doc.tag_notes.get(t)
            print(f"  {t}" + (f"  ({note})" if note else ""))
        print("character tags:")
        for t in sorted(doc.char_tags()):
            note = doc.tag_notes.get(t)
            print(f"  {t}" + (f"  ({note})" if note else ""))
    return status


def cmd_info(args: argparse.Namespace) -> int:
    path = Path(args.input)
    sig = read_signature(path)
    print(f"file:      {path}")
    print(f"size:      {path.stat().st_size} bytes")
    print(f"signature: <{sig.keyword} {sig.version}> ({sig.length} bytes)")
    print(f"kind:      {sig.kind}")
    print(f"version:   {sig.version} (major {sig.major_version})")
    if sig.kind == "book":
        print("components (book order):")
        for comp in read_book(path):
            note = f"  [generated: {comp.generated}]" if comp.generated else ""
            print(f"  {comp.path}{note}")
    return OK


class _ImportAction(argparse.Action):
    """Collect --importFormats and --variables in command-line order."""

    def __call__(self, parser, namespace, value, option_string=None):
        try:
            spec = imports.parse_spec(value) if option_string == "--importFormats" else imports.ImportSpec(Path(value), "v", True)
        except imports.ImportSpecError as e:
            parser.error(f"{option_string}: {e}")
        items = list(getattr(namespace, self.dest, None) or [])
        setattr(namespace, self.dest, items + [spec])


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fm2md", description="Convert FrameMaker .fm/.book files to Markdown.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("-v", "--verbose", action="store_true", help="show progress and debug messages")
    sub = p.add_subparsers(dest="command", required=True)

    c = sub.add_parser("convert", help="convert a .fm or .book file to Markdown")
    c.add_argument("input", help="a .fm file or a .book file")
    c.add_argument("-o", "--output", required=True, help="output directory")
    c.add_argument("--config", help="style mapping file (.json or .toml)")
    c.add_argument(
        "--importFormats",
        action=_ImportAction,
        dest="imports",
        metavar="[LETTERS=]FILE.fm",
        help=(
            "import definitions from this FrameMaker file before converting, like DZBatcher's ImportFormats "
            f"(key letters {imports.ALL}; none means all; repeatable, later files win). "
            "Only v (variables) changes the output so far; see README"
        ),
    )
    c.add_argument(
        "--variables",
        action=_ImportAction,
        dest="imports",
        metavar="FILE.fm",
        help="same as --importFormats v=FILE.fm",
    )
    c.add_argument(
        "--no-metadata",
        action="store_true",
        help="leave out the YAML front matter (title, author, dates and other File Info fields)",
    )
    c.add_argument("--images", action="store_true", help="save embedded images next to each Markdown file")
    c.add_argument("--flavor", choices=sorted(FLAVORS), default="plain", help="Markdown flavor (default: plain)")
    c.add_argument(
        "--fern",
        action="store_true",
        help="write a Fern Docs project in OUTPUT/fern/: pages/*.mdx, a docs.yml whose navigation follows the book, and fern.config.json",
    )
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
