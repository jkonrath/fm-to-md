"""FM 9+ font records, character formats and condition sets, as learned from the
generated FM 10 test set (set Q, c00 to c17). Synthetic bytes only."""

import unittest

from fm2md import catalog, fmtext
from fm2md.config import load_style_map
from fm2md.markdown import MarkdownRenderer
from fm2md.reader import decode
from tests.synth import document, line, pgf_format, segment

LAST = b"\x00\x06\x00\x01\x00\x06\x00\x0f"  # where the size would be, in the list's last record


def font10(weight: int = 0x06, angle: int = 0x01, name: str = "", *, cond: int = 0,
           catalog_record: bool = False, skip: int = 0, last: bool = False) -> bytes:
    """An FM 10 font record: lead, flags, condition set, <None> for conditional
    fonts, tag name, an optional <x> <skip> pair, the size and trailing bytes."""
    out = b"\x00\x13\x01\x00\x06" + bytes([weight, angle])
    out += bytes([1 if catalog_record else 0, 0, 0, 0, 1, 0, cond, 1, 0, 0])
    out += b"\x06<None>" + b"\x00" * 9 if cond else b"\x00"
    out += bytes([len(name)]) + name.encode()
    if last:
        return out + LAST + b"\x00" * 12
    if skip:
        out += bytes([0x08, skip])
    return out + b"\x0c\x00\x00\x00\x01" + b"\x00" * 12


def condition10(name: str, shown: bool = True) -> bytes:
    """An FM 10 condition catalog record: one more 00 before the name length than FM 9."""
    return bytes([1 if shown else 0, 3, 5, 1, 4, 0, 0, len(name)]) + name.encode()


def condition_sets(n_conds: int, *sets: tuple[int, ...]) -> bytes:
    """The set table: 00 <count> 00, then per set 01 04 05 03 <length> and one byte per condition."""
    out = b"\x00" + bytes([len(sets)]) + b"\x00"
    for s in sets:
        out += b"\x01\x04\x05\x03\x10" + bytes(1 if k in s else 0 for k in range(16))
    return out


def esc(font: int) -> bytes:
    return b"\x1b\x02\x70" + bytes([font]) + b"\x1b"


class FontRecordTests(unittest.TestCase):
    def fonts(self, *, complete: bool = True) -> bytes:
        return (
            font10(angle=0x05, name="Emph", catalog_record=True)  # 1: the character catalog
            + font10(0x09)  # 2
            + font10(skip=1)  # 3, then FrameMaker left 4 unused
            + font10(angle=0x05, name="Emph")  # 5
            + font10(0x09)  # 6
            + (font10(last=True) if complete else font10())  # 7
        )

    def doc(self, *, complete: bool = True) -> bytes:
        text = line(b"Plain " + esc(5) + b"named" + esc(3) + b" and " + esc(6) + b"bold" + esc(3) + b".\n", para=1, font=3)
        return document(segment(1, text), b"\xff" * 8, pgf_format("Body", 3), self.fonts(complete=complete), b"\xff" * 64)

    def test_indexes_start_at_one_and_skip_where_a_record_says(self):
        recs = catalog.font_records(self.doc())
        self.assertEqual(sorted(recs), [1, 2, 3, 5, 6, 7])
        self.assertTrue(recs[1].catalog)
        self.assertEqual((recs[5].name, recs[5].italic), ("Emph", True))
        self.assertTrue(recs[6].bold)

    def test_character_tags(self):
        doc = decode(self.doc())
        self.assertEqual([(r.text, r.char_tag) for p in doc.paragraphs() for r in p.runs],
                         [("Plain ", None), ("named", "Emph"), (" and ", None), ("bold", "Bold"), (".", None)])
        self.assertIn("**bold**", MarkdownRenderer(load_style_map()).render(doc))

    def test_a_list_that_does_not_end_cleanly_is_not_used(self):
        # One unread record would shift every index after it, so nothing is named.
        self.assertEqual(catalog.font_records(self.doc(complete=False)), {})
        doc = decode(self.doc(complete=False))
        self.assertIn("font-6", {r.char_tag for p in doc.paragraphs() for r in p.runs})

    def test_font_index_past_255(self):
        runs, _ = fmtext.decode_runs(b"a \x1b\x04\xf1\x01\x1bb\x1b\x04\xf0\x05\x1b c", 5, "utf-8")
        self.assertEqual(runs, [("a ", 5), ("b", 257), (" c", 5)])


class ConditionSetTests(unittest.TestCase):
    def doc(self) -> bytes:
        text = line(
            b"Plain " + esc(4) + b"alpha" + esc(3) + b" and " + esc(5) + b"both" + esc(3) + b".\n", para=1, font=3
        )
        fonts = font10(0x09) + font10() + font10() + font10(cond=1) + font10(cond=2) + font10(last=True)
        conds = b"\x00\x03\x00" + condition10("Comment") + condition10("CondZulu") + condition10("CondAlpha")
        sets = condition_sets(3, (2,), (1, 2))  # set 1: CondAlpha; set 2: CondZulu and CondAlpha
        return document(segment(1, text), b"\xff" * 8, pgf_format("Body", 3), fonts, b"\xff" * 16, conds, sets, b"\xff" * 16)

    def test_catalog_with_the_fm10_name_length(self):
        self.assertEqual([c.name for c in catalog.conditions(self.doc())], ["Comment", "CondZulu", "CondAlpha"])

    def test_sets_are_numbered_in_table_order(self):
        self.assertEqual(catalog.condition_sets(self.doc()), [(2,), (1, 2)])
        self.assertEqual(catalog.font_conditions(self.doc()), {4: 1, 5: 2})

    def test_conditions_in_markdown(self):
        out = MarkdownRenderer(load_style_map()).render(decode(self.doc()))
        self.assertIn('<!-- condition="CondAlpha" -->alpha<!-- /condition -->', out)
        self.assertIn('<!-- condition="CondZulu,CondAlpha" -->both<!-- /condition -->', out)


if __name__ == "__main__":
    unittest.main()
