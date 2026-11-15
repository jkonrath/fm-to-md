import tempfile
import unittest
from pathlib import Path

from fm2md import imports
from fm2md.cli import OK, USAGE, build_parser, main


class ParseSpecTests(unittest.TestCase):
    def test_file_alone_means_all_letters(self):
        spec = imports.parse_spec("vars.fm")
        self.assertEqual((spec.path, spec.letters, spec.explicit), (Path("vars.fm"), imports.ALL, False))

    def test_letters_before_equals(self):
        for text in ("vx=vars.fm", "-vx=vars.fm", "vxv=vars.fm"):
            spec = imports.parse_spec(text)
            self.assertEqual((spec.path, spec.letters, spec.explicit), (Path("vars.fm"), "vx", True), text)

    def test_prefix_that_is_not_letters_is_part_of_the_path(self):
        self.assertEqual(imports.parse_spec("a=b.fm").path, Path("a=b.fm"))
        self.assertEqual(imports.parse_spec(r"c:\vars.fm").path, Path(r"c:\vars.fm"))

    def test_bad_letters_after_dash_and_missing_file(self):
        with self.assertRaises(imports.ImportSpecError):
            imports.parse_spec("-vq=vars.fm")
        with self.assertRaises(imports.ImportSpecError):
            imports.parse_spec("v=")

    def test_every_dzbatcher_letter_is_known(self):
        self.assertEqual(sorted(imports.ALL), sorted("BcfklmOprtvx"))


class RunTests(unittest.TestCase):
    def setUp(self):
        from tests.synth import document, user_variable

        self.dir = Path(tempfile.mkdtemp())
        self.one = self.dir / "one.fm"
        self.two = self.dir / "two.fm"
        self.one.write_bytes(document(user_variable("Version", "1.0")))
        self.two.write_bytes(document(user_variable("Version", "2.5")))

    def test_variables_only_with_v(self):
        self.assertEqual(imports.run([imports.parse_spec(f"pf={self.one}")]).variables, {})
        with self.assertLogs("fm2md", "DEBUG"):
            self.assertEqual(imports.run([imports.parse_spec(str(self.one))]).variables, {"Version": "1.0"})

    def test_later_file_wins(self):
        specs = [imports.parse_spec(f"v={self.one}"), imports.parse_spec(str(self.two))]
        self.assertEqual(imports.run(specs).variables, {"Version": "2.5"})

    def test_named_unsupported_letter_warns(self):
        with self.assertLogs("fm2md", "WARNING") as logs:
            imports.run([imports.parse_spec(f"cx={self.one}")])
        self.assertEqual(len(logs.records), 2)

    def test_all_letters_do_not_warn(self):
        with self.assertLogs("fm2md", "DEBUG") as logs:
            imports.run([imports.parse_spec(str(self.one))])
        self.assertFalse([r for r in logs.records if r.levelname == "WARNING"])

    def test_cli_keeps_order_of_variables_and_import_formats(self):
        args = build_parser().parse_args(
            ["convert", "a.fm", "-o", "out", f"--importFormats=pv={self.two}", "--variables", str(self.one)]
        )
        self.assertEqual([(s.path, s.letters) for s in args.imports], [(self.two, "pv"), (self.one, "v")])
        self.assertEqual(imports.run(args.imports).variables, {"Version": "1.0"})

    def test_cli_rejects_unknown_letters(self):
        with self.assertRaises(SystemExit) as cm, open("/dev/null", "w") as devnull:
            import contextlib

            with contextlib.redirect_stderr(devnull):
                build_parser().parse_args(["convert", "a.fm", "-o", "out", f"--importFormats=-z={self.one}"])
        self.assertEqual(cm.exception.code, USAGE)

    def test_convert_with_import_formats(self):
        from tests.synth import document, line, segment, user_variable

        anchor = b"\x1c\x02\xc0\x05\x1c"
        (self.dir / "a.fm").write_bytes(
            document(user_variable("Version", "1.0"), segment(1, line(b"Use " + anchor + b"1.0" + anchor + b".\n", para=1, font=2)))
        )
        out = self.dir / "out"
        with self.assertLogs("fm2md", "INFO"):
            self.assertEqual(main(["convert", str(self.dir / "a.fm"), "-o", str(out), "--importFormats", str(self.two)]), OK)
        self.assertTrue((out / "a.md").read_text().startswith("Use 2.5.\n"))


if __name__ == "__main__":
    unittest.main()
