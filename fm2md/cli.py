"""Command-line interface: fm2md convert | tags | info."""

from __future__ import annotations

import argparse
import logging
import re
import sys
from pathlib import Path

from fm2md import __version__
from fm2md.book import read_book, resolve
from fm2md import astro, fern, imports
from fm2md.config import ConfigError, load_style_map
from fm2md.markdown import FLAVORS
from fm2md.model import Paragraph
from fm2md.reader import NotImplementedYetError, UnsupportedFileError, read_document, select_conditions
from fm2md.signature import NotFrameMakerError, read_signature

log = logging.getLogger("fm2md")

# Exit codes
OK, FAILED, USAGE = 0, 1, 2


_TOC_FILES: set[Path] = set()  # a book's generated TOC files met by _book_tree


def _drop_toc_entries(doc) -> bool:
    """Keep only the paragraphs of a generated TOC that aren't its entries; False when none are left.

    FrameMaker names the formats of generated entries after their source with
    "TOC" added (Heading1TOC); where the tag isn't known, an entry is a
    paragraph ending in a tab and a page number. The reference-page entry
    formats (``<$paratext>``) and a bare "Contents" title count as entries.
    What comes before the first entry is kept; the entries and everything
    after them (reference pages) go. A TOC with no entry found is dropped.
    """
    def entry(b) -> bool:
        if not isinstance(b, Paragraph):
            return False
        text = b.text.strip()
        return (
            b.tag.lower().endswith("toc")
            or "<$" in text  # the entry formats on the reference page
            or bool(_TOC_ENTRY_RE.search(b.text))
            or text.lower() in _TOC_TITLES
        )

    first = next((k for k, b in enumerate(doc.blocks) if entry(b)), 0)
    doc.blocks = [b for b in doc.blocks[:first] if isinstance(b, Paragraph)]
    return any(b.text.strip() for b in doc.blocks)


# A TOC entry ends in a tab and its page number ("Installing\t12", "Setup\t3-4").
_TOC_ENTRY_RE = re.compile(r"\t\s*[\divxlcIVXLC][\w.\-\u2013]*\s*$")
_TOC_TITLES = {"contents", "table of contents", "inhalt", "inhaltsverzeichnis", "sommaire", "table des matières"}


def _book_tree(path: Path, seen: frozenset[Path] = frozenset()) -> list[Path | tuple[Path, list]]:
    """A book's chapters in book order; a book inside the book is (its path, its own tree).

    Generated components (index, lists) are skipped: the output gets its own
    index or navigation instead. A generated TOC is listed, and convert keeps
    only what isn't a TOC entry (some TOC files hold written text too).
    """
    seen = seen | {path.resolve()}
    tree: list[Path | tuple[Path, list]] = []
    for comp in read_book(path):
        if comp.is_generated and comp.generated != "TOC":
            log.debug("skipping generated component %s (%s)", comp.path, comp.generated)
            continue
        sub = resolve(path, comp)
        if comp.generated == "TOC":
            _TOC_FILES.add(sub)  # kept only for paragraphs that aren't TOC entries (see _drop_toc_entries)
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
        return [p for p in _flatten(_book_tree(path)) if p not in _TOC_FILES]
    return [path]


def _names(values: list[str] | None) -> set[str]:
    """Condition names from repeated, comma-separated --show/--hide values."""
    return {n.strip() for v in values or () for n in v.split(",") if n.strip()}


def _md_name(src: Path, used: set[str], ext: str = ".md", stem: str | None = None) -> str:
    """Output file name for a chapter; book chapters from different folders may share a stem."""
    stem = stem or src.stem
    name = stem + ext
    n = 2
    while name in used:
        name = f"{stem}-{n}{ext}"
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


def _read_one(src: Path, args: argparse.Namespace, variables):
    """Read one .fm file; None when it failed (the error is logged)."""
    if src in _TOC_FILES and not src.exists():
        log.debug("generated TOC %s not found; skipped", src)
        return None
    try:
        doc = read_document(src, variables, refresh_insets=args.refresh_insets)
        if args.no_metadata:
            doc.metadata = {}
        if args.show or args.hide:
            select_conditions(doc, _names(args.show), _names(args.hide))
        return doc
    except (NotFrameMakerError, UnsupportedFileError, NotImplementedYetError, OSError) as e:
        log.error("%s", e)
        return None


def _write_one(doc, renderer, args: argparse.Namespace, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    text = renderer.render(doc)
    if args.images and doc.images:
        image_dir = dest.parent / (dest.stem + "-images")
        image_dir.mkdir(exist_ok=True)
        names = []
        for n, (ext_, blob) in enumerate(doc.images, 1):
            (image_dir / f"image-{n}.{ext_}").write_bytes(blob)
            names.append(f"{image_dir.name}/image-{n}.{ext_}")
        text += "\n" + renderer.images_section(names) + "\n"
    dest.write_text(text, encoding="utf-8")
    log.info("wrote %s", dest)


def _link_book(renderer, docs: list[tuple[object, Path]], site: bool = False) -> None:
    """Point cross-references at their targets in the other files being converted.

    With ``site`` (Astro), links go to the target's page URL (``../slug/``),
    since the site serves each page at its slug, not at its file name.
    """
    external: dict[str, str] = {}
    referenced: set[str] = set()
    for doc, dest in docs:
        page = f"../{dest.stem}/" if site else dest.name
        for src, name in renderer.anchors(doc).items():
            external.setdefault(src, f"{page}#{name}")
        referenced |= {r.xref for p in doc.paragraphs() for r in p.runs if r.xref}
    renderer.external = external
    renderer.referenced = referenced


def cmd_convert(args: argparse.Namespace) -> int:
    try:
        styles = load_style_map(args.config)
    except (ConfigError, OSError) as e:
        log.error("config: %s", e)
        return USAGE
    if args.fern and args.flavor not in ("plain", "mdx"):
        log.error("--fern writes MDX; it can't be combined with --flavor %s", args.flavor)
        return USAGE
    if args.astro and (args.fern or args.flavor != "plain"):
        log.error("--astro writes plain Markdown; it can't be combined with %s", "--fern" if args.fern else f"--flavor {args.flavor}")
        return USAGE
    renderer = FLAVORS["mdx" if args.fern else args.flavor](styles)
    renderer.tag_comments = args.tag_comments
    renderer.title_in_front_matter = args.astro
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
    ext = ".mdx" if args.fern else ".md"
    dest_dir = out_dir / fern.FERN_DIR / fern.PAGES_DIR if args.fern else out_dir
    if args.astro:
        dest_dir = out_dir / astro.ASTRO_DIR / astro.DOCS_DIR
        used.add(astro.INDEX)  # the site's home page

    # Read every file first, so cross-references can point into the other chapters.
    done: dict[Path, tuple] = {}
    for src in _flatten(tree):
        doc = _read_one(src, args, variables)
        if doc is None:
            if src not in _TOC_FILES:  # a generated TOC that can't be read is only skipped
                status = FAILED
            continue
        if src in _TOC_FILES and not _drop_toc_entries(doc):
            log.debug("skipping generated TOC %s: it holds only TOC entries", src)
            continue
        if args.astro:
            # Starlight needs a title; file names are made URL slugs so links can name the page.
            title = fern.page_title(doc, styles, src.stem)
            doc.metadata = {"title": title} | {k: v for k, v in doc.metadata.items() if k != "title"}
            name = _md_name(src, used, ext, astro.page_slug(src.stem))
        else:
            name = _md_name(src, used, ext)
        done[src] = (doc, dest_dir / name)
    _link_book(renderer, list(done.values()), site=args.astro)
    for doc, dest in done.values():
        _write_one(doc, renderer, args, dest)

    if args.fern:
        fern_dir = out_dir / fern.FERN_DIR

        def walk(items: list) -> list:
            nav: list = []
            for item in items:
                if isinstance(item, tuple):
                    nav.append(fern.Section(item[0].stem, walk(item[1])))
                    continue
                if item not in done:
                    continue
                doc, dest = done[item]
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

    if args.astro:
        site_dir = out_dir / astro.ASTRO_DIR

        def walk_astro(items: list) -> list:
            nav: list = []
            for item in items:
                if isinstance(item, tuple):
                    nav.append(astro.Group(item[0].stem, walk_astro(item[1])))
                elif item in done:
                    doc, dest = done[item]
                    nav.append(astro.Page(doc.metadata["title"], dest.stem))
            return nav

        nav = walk_astro(tree)
        if nav:
            if is_book:
                nav = [astro.Group(src_path.stem, nav)]
            files = (
                ("astro.config.mjs", astro.astro_config(src_path.stem, nav)),
                ("package.json", astro.package_json(astro.page_slug(src_path.stem))),
                ("src/content.config.ts", astro.CONTENT_CONFIG),
                (f"{astro.DOCS_DIR}/{astro.INDEX}", astro.index_md(src_path.stem, nav)),
            )
            for name, text in files:
                dest = site_dir / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(text, encoding="utf-8")
                log.info("wrote %s", dest)
        return status

    chapters = [(src.stem, dest.name) for src, (_, dest) in done.items()]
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
    c.add_argument(
        "--images",
        action="store_true",
        help="save embedded images next to each Markdown file, with links to them at the end of the file",
    )
    c.add_argument(
        "--tag-comments",
        action="store_true",
        help="put <!-- tag: Name --> before each paragraph whose tag isn't mapped in the config",
    )
    c.add_argument(
        "--refresh-insets",
        action="store_true",
        help="read each text inset from its source file instead of using the copy stored in the document",
    )
    c.add_argument(
        "--show",
        action="append",
        metavar="CONDITION[,CONDITION...]",
        help="build one version: show text in these conditions, as plain text (repeatable)",
    )
    c.add_argument(
        "--hide",
        action="append",
        metavar="CONDITION[,CONDITION...]",
        help="build one version: leave out text in these conditions (repeatable). "
        "With --show or --hide, other conditions keep their saved show/hide state and no condition comments are written",
    )
    c.add_argument("--flavor", choices=sorted(FLAVORS), default="plain", help="Markdown flavor (default: plain)")
    c.add_argument(
        "--fern",
        action="store_true",
        help="write a Fern Docs project in OUTPUT/fern/: pages/*.mdx, a docs.yml whose navigation follows the book, and fern.config.json",
    )
    c.add_argument(
        "--astro",
        action="store_true",
        help="write an Astro Starlight site in OUTPUT/astro/: src/content/docs/*.md, an astro.config.mjs whose sidebar "
        "follows the book, src/content.config.ts and package.json",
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
