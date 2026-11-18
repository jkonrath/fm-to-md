"""Style mapping config: FrameMaker tag names -> Markdown structures.

Tag names in FrameMaker are user-defined, so the mapping is data, not code.
A config file is JSON (.json) or TOML (.toml) with two tables:

    [paragraph]
    Heading1 = "h1"
    Body = "p"
    CodeBlock = "code"

    [character]
    Emphasis = "italic"
    Code = "code"

Config entries are merged over DEFAULT_CONFIG, so a user file only needs the
tags that differ from the defaults.
"""

from __future__ import annotations

import json
import logging
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

PARAGRAPH_KINDS = {"h1", "h2", "h3", "h4", "h5", "h6", "p", "ul", "ol", "code", "quote", "skip"}
CHARACTER_KINDS = {"bold", "italic", "bold-italic", "code", "sup", "sub", "strike", "plain"}

# Defaults use tag names common in FrameMaker templates. Users extend these.
DEFAULT_CONFIG: dict[str, dict[str, str]] = {
    "paragraph": {
        "Title": "h1",
        "ChapterTitle": "h1",
        "Heading1": "h1",
        "Heading2": "h2",
        "Heading3": "h3",
        "Heading4": "h4",
        "Body": "p",
        "Bulleted": "ul",
        "Bullet": "ul",
        "Numbered": "ol",
        "Numbered1": "ol",
        "Code": "code",
        "CodeBlock": "code",
        "CodeExample": "code",
        "Quote": "quote",
        "Footer": "skip",
        "Header": "skip",
    },
    "character": {
        "Bold": "bold",
        "BoldItalic": "bold-italic",
        "Emphasis": "italic",
        "Italic": "italic",
        "Code": "code",
        "Literal": "code",
        "Courier": "code",
        "Superscript": "sup",
        "Subscript": "sub",
        "Strikethrough": "strike",
        "Strike": "strike",
        "Underline": "plain",
        "Underlined": "plain",
    },
}


class ConfigError(ValueError):
    pass


@dataclass
class StyleMap:
    paragraph: dict[str, str] = field(default_factory=dict)
    character: dict[str, str] = field(default_factory=dict)
    unmapped_paragraph: set[str] = field(default_factory=set)
    unmapped_character: set[str] = field(default_factory=set)

    def paragraph_kind(self, tag: str) -> str:
        kind = self.paragraph.get(tag)
        if kind is None:
            if tag not in self.unmapped_paragraph:
                log.warning("unmapped paragraph tag %r (treated as a plain paragraph)", tag)
                self.unmapped_paragraph.add(tag)
            return "p"
        return kind

    def character_kind(self, tag: str | None) -> str:
        if not tag:
            return "plain"
        kind = self.character.get(tag)
        if kind is None:
            if tag not in self.unmapped_character:
                log.warning("unmapped character tag %r (treated as plain text)", tag)
                self.unmapped_character.add(tag)
            return "plain"
        return kind


def _validate(data: dict, origin: str) -> dict[str, dict[str, str]]:
    if not isinstance(data, dict):
        raise ConfigError(f"{origin}: top level must be a table/object")
    unknown = set(data) - {"paragraph", "character"}
    if unknown:
        raise ConfigError(f"{origin}: unknown section(s): {', '.join(sorted(unknown))}")
    out: dict[str, dict[str, str]] = {}
    for section, allowed in (("paragraph", PARAGRAPH_KINDS), ("character", CHARACTER_KINDS)):
        table = data.get(section, {})
        if not isinstance(table, dict):
            raise ConfigError(f"{origin}: [{section}] must be a table/object")
        for tag, kind in table.items():
            if kind not in allowed:
                raise ConfigError(
                    f"{origin}: {section} tag {tag!r} maps to {kind!r}; "
                    f"expected one of {', '.join(sorted(allowed))}"
                )
        out[section] = dict(table)
    return out


def load_style_map(path: str | Path | None = None) -> StyleMap:
    """Return the default mapping, with the file at ``path`` merged over it."""
    paragraph = dict(DEFAULT_CONFIG["paragraph"])
    character = dict(DEFAULT_CONFIG["character"])
    if path is not None:
        path = Path(path)
        raw = path.read_bytes()
        try:
            if path.suffix.lower() == ".toml":
                data = tomllib.loads(raw.decode("utf-8"))
            else:
                data = json.loads(raw)
        except (tomllib.TOMLDecodeError, json.JSONDecodeError, UnicodeDecodeError) as e:
            raise ConfigError(f"{path}: {e}") from e
        user = _validate(data, str(path))
        paragraph.update(user["paragraph"])
        character.update(user["character"])
    return StyleMap(paragraph=paragraph, character=character)
