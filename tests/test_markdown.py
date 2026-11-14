import unittest

from fm2md.config import load_style_map
from fm2md.markdown import MarkdownRenderer
from fm2md.model import Document, Paragraph, Placeholder, Run, Table, TableCell



def P(tag, *parts):
    runs = [Run(p) if isinstance(p, str) else Run(*p) for p in parts]
    return Paragraph(tag, runs)


class RendererTests(unittest.TestCase):
    def render(self, *blocks):
        return MarkdownRenderer(load_style_map()).render(Document("t.fm", "12.0", list(blocks)))

    def test_headings_and_body(self):
        md = self.render(P("Heading1", "Intro"), P("Body", "Hello world."), P("Heading2", "More"))
        self.assertEqual(md, "# Intro\n\nHello world.\n\n## More\n")

    def test_inline_styles(self):
        md = self.render(P("Body", "Use ", ("ls", "Code"), " for ", ("lists", "Emphasis"), " and ", ("this ", "Bold"), "now."))
        self.assertEqual(md, "Use `ls` for *lists* and **this** now.\n")

    def test_escaping(self):
        md = self.render(P("Body", "# not a heading *really*"), P("Body", "1. not a list"))
        self.assertEqual(md, "\\# not a heading \\*really\\*\n\n1\\. not a list\n")

    def test_code_blocks_merge_consecutive_paragraphs(self):
        md = self.render(P("CodeBlock", "a = 1"), P("CodeBlock", "b = `x`"), P("Body", "done"))
        self.assertEqual(md, "```\na = 1\nb = `x`\n```\n\ndone\n")

    def test_lists(self):
        md = self.render(P("Bulleted", "one"), P("Bulleted", "two"), P("Numbered", "first"), P("Numbered", "second"))
        self.assertEqual(md, "- one\n- two\n\n1. first\n2. second\n")

    def test_placeholder_and_skip(self):
        md = self.render(P("Header", "Running head"), Placeholder("table", "Table 3"), P("Body", "x"))
        self.assertEqual(md, "<!-- fm2md: table not converted: Table 3 -->\n\nx\n")

    def test_table_with_title_row_and_heading(self):
        def cell(*paras, hidden=False):
            return TableCell([P("CellBody", x) if isinstance(x, str) else x for x in paras], 1, hidden)

        table = Table(
            [
                [cell("Limits"), cell(hidden=True)],  # one cell across the table: its title
                [cell("Name"), cell("Value")],
                [cell("a|b", "second para"), cell(P("CellBody", ("big", "Bold")))],
                [cell(), cell()],  # empty rows are dropped
            ],
            heading_rows=2,
        )
        md = self.render(table)
        self.assertEqual(md, "**Limits**\n\n| Name | Value |\n| --- | --- |\n| a\\|b<br>second para | **big** |\n")

    def test_table_without_heading_gets_an_empty_header(self):
        table = Table([[TableCell([P("CellBody", "x")]), TableCell([P("CellBody", "y")])]])
        self.assertEqual(self.render(table), "|  |  |\n| --- | --- |\n| x | y |\n")

    def test_note_placeholder(self):
        self.assertEqual(self.render(Placeholder("note", "something to know")), "<!-- fm2md: something to know -->\n")

    def test_inline_code_containing_backticks(self):
        md = self.render(P("Body", ("a`b", "Code")))
        self.assertEqual(md, "``a`b``\n")


if __name__ == "__main__":
    unittest.main()
