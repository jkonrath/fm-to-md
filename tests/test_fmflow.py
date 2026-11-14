import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import fmflow  # noqa: E402


class FlowTests(unittest.TestCase):
    def test_paragraph_texts(self):
        from tests.test_fmtext import sample

        self.assertEqual(fmflow.paragraphs(sample()), ["A heading", "Body one.", "Body bold text."])

    def test_score_counts_longest_ordered_run(self):
        answer = "aaaaaaaaaaaaaaaaaaaaaaaaa one bbbbbbbbbbbbbbbbbbbbbbbbb two ccccccccccccccccccccccccc"
        paras = ["a" * 25, "c" * 25, "b" * 25, "z" * 25]
        self.assertEqual(fmflow.score(paras, answer), (4, 2, 1, 1))


if __name__ == "__main__":
    unittest.main()
