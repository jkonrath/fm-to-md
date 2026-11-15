"""--importFormats: take definitions from another FrameMaker file before converting.

Modelled on DZBatcher's ``ImportFormats [-pflcvrtxkmBO] fromfile``: each key
letter names one kind of definition, and no letters means all of them.

Markdown keeps only what changes the text and the tag names, so most kinds
have nothing to do here. Each letter is in one of three groups:

- **applied**: imported and used (``v``, variables).
- **not yet**: would change the output, but the decoder can't apply it yet
  (``c``, cross-reference formats; ``x``, conditional text settings).
  Skipped with a warning when asked for by letter.
- **no effect**: accepted and ignored. Presentation (page layouts,
  reference pages, colours, math, page breaks, overrides) is dropped from
  the output by design. Paragraph, character and table formats (``p``,
  ``f``, ``t``) are a template's look forced onto every document, as in a
  book: a template's Head1 in bold Calibri replaces the document's italic
  Helvetica Head1. Tag names stay the same, and plain Markdown has nowhere
  to put font or spacing, so nothing changes yet. Jon plans a later output
  for this, such as a generated .css.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from fm2md.reader import read_variables

log = logging.getLogger("fm2md")

APPLIED, NOT_YET, NO_EFFECT = "applied", "not yet", "no effect"

# letter -> (what it imports, group, why it has no effect or isn't applied)
FLAGS: dict[str, tuple[str, str, str]] = {
    "B": ("manual page breaks", NO_EFFECT, "Markdown has no pages"),
    "c": ("cross-reference formats", NOT_YET, "cross-references keep the text stored in the document"),
    "f": ("character formats", NO_EFFECT, "the template's format properties replace the document's; Markdown has no styling to put them in yet (a stylesheet output is planned)"),
    "k": ("color definitions", NO_EFFECT, "presentation, dropped from the output"),
    "l": ("page and column layouts", NO_EFFECT, "presentation, dropped from the output"),
    "m": ("math definitions", NO_EFFECT, "presentation, dropped from the output"),
    "O": ("format overrides", NO_EFFECT, "presentation, dropped from the output"),
    "p": ("paragraph formats", NO_EFFECT, "the template's format properties replace the document's; Markdown has no styling to put them in yet (a stylesheet output is planned)"),
    "r": ("reference pages", NO_EFFECT, "presentation, dropped from the output"),
    "t": ("table formats", NO_EFFECT, "the template's format properties replace the document's; Markdown has no styling to put them in yet (a stylesheet output is planned)"),
    "v": ("variable definitions", APPLIED, ""),
    "x": ("conditional text settings", NOT_YET, "show/hide settings are not decoded yet"),
}
ALL = "".join(FLAGS)


class ImportSpecError(ValueError):
    pass


@dataclass(frozen=True)
class ImportSpec:
    """One import: the key letters (all of them unless given) and the file to read."""

    path: Path
    letters: str = ALL
    explicit: bool = False  # letters were named, rather than "all"


def parse_spec(text: str) -> ImportSpec:
    """Parse ``FILE``, ``LETTERS=FILE`` or ``-LETTERS=FILE``.

    A prefix before the first ``=`` counts as letters only when every
    character is a key letter; otherwise the whole value is the path.
    """
    head, sep, tail = text.partition("=")
    letters = head.lstrip("-")
    if sep and letters and all(ch in FLAGS for ch in letters):
        if not tail:
            raise ImportSpecError(f"{text!r}: no file after '='")
        return ImportSpec(Path(tail), "".join(dict.fromkeys(letters)), True)
    if sep and head.startswith("-"):
        bad = "".join(sorted({ch for ch in letters if ch not in FLAGS}))
        raise ImportSpecError(f"{text!r}: unknown key letter(s) {bad!r}; use any of {ALL}")
    return ImportSpec(Path(text))


@dataclass
class Imported:
    """What the imports give the reader."""

    variables: dict[str, str]


def run(specs: list[ImportSpec]) -> Imported:
    """Read the imports in order (a later file wins) and report skipped kinds once each."""
    variable_files: list[Path] = []
    reported: set[str] = set()
    for spec in specs:
        for ch in spec.letters:
            what, group, why = FLAGS[ch]
            if group == APPLIED:
                if ch == "v":
                    variable_files.append(spec.path)
                continue
            if ch in reported:
                continue
            reported.add(ch)
            if group == NOT_YET and spec.explicit:
                log.warning("import %s (%s): not supported yet, skipped: %s", ch, what, why)
            else:
                log.debug("import %s (%s): no effect on Markdown: %s", ch, what, why)
    return Imported(variables=read_variables(variable_files))
