import json
import tempfile
import unittest
from pathlib import Path

from fm2md.config import ConfigError, load_style_map


class ConfigTests(unittest.TestCase):
    def write(self, name, text):
        d = Path(tempfile.mkdtemp())
        p = d / name
        p.write_text(text, encoding="utf-8")
        return p

    def test_defaults(self):
        m = load_style_map()
        self.assertEqual(m.paragraph_kind("Heading1"), "h1")
        self.assertEqual(m.character_kind("Emphasis"), "italic")
        self.assertEqual(m.character_kind(None), "plain")

    def test_toml_merges_over_defaults(self):
        p = self.write("m.toml", '[paragraph]\nH1 = "h1"\nBody = "quote"\n[character]\nMono = "code"\n')
        m = load_style_map(p)
        self.assertEqual(m.paragraph_kind("H1"), "h1")
        self.assertEqual(m.paragraph_kind("Body"), "quote")
        self.assertEqual(m.paragraph_kind("Heading2"), "h2")
        self.assertEqual(m.character_kind("Mono"), "code")

    def test_json(self):
        p = self.write("m.json", json.dumps({"paragraph": {"Step": "ol"}}))
        self.assertEqual(load_style_map(p).paragraph_kind("Step"), "ol")

    def test_bad_kind_rejected(self):
        p = self.write("m.json", json.dumps({"paragraph": {"X": "h9"}}))
        with self.assertRaises(ConfigError):
            load_style_map(p)

    def test_unmapped_tags_are_logged_once(self):
        m = load_style_map()
        with self.assertLogs("fm2md.config", "WARNING") as cm:
            self.assertEqual(m.paragraph_kind("Mystery"), "p")
            m.paragraph_kind("Mystery")
            self.assertEqual(m.character_kind("Odd"), "plain")
        self.assertEqual(len(cm.output), 2)
        self.assertEqual(m.unmapped_paragraph, {"Mystery"})


if __name__ == "__main__":
    unittest.main()
