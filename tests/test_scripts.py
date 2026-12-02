#!/usr/bin/env python3
"""Regression tests for the pdf-math-to-markdown scripts.

Run from the repository root:

    python -m unittest discover -s tests -v
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import check_markdown  # noqa: E402
import pdfmath_lib as lib  # noqa: E402
import render_pages  # noqa: E402
import select_math_pages  # noqa: E402


def have(tool):
    return shutil.which(tool) is not None


POPPLER = all(have(tool) for tool in
              ("pdfinfo", "pdftotext", "pdftoppm", "pdffonts", "pdfimages"))


def run_cli(*args):
    return subprocess.run(
        [sys.executable, str(SCRIPTS / "pdfmath.py"), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace")


class TestPageParsing(unittest.TestCase):
    def test_comma_list_is_not_a_range(self):
        # Regression: "1,5,9" became -f 1 -l 9 and rendered every page between.
        self.assertEqual(render_pages.parse_pages("1,5,9"), [1, 5, 9])

    def test_ranges_and_mixed_spec(self):
        self.assertEqual(render_pages.parse_pages("1-3,7-8"), [1, 2, 3, 7, 8])

    def test_runs_split_on_gaps(self):
        self.assertEqual(render_pages.contiguous_runs([1, 2, 3, 5, 6]),
                         [(1, 3), (5, 6)])


class TestCheckMarkdown(unittest.TestCase):
    def issues_for(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "case.md"
            path.write_text(text, encoding="utf-8")
            return check_markdown.check(str(path))

    def test_ordinary_prose_is_not_flagged(self):
        # Regression: substring matching flagged "latest", "greatest", "protest".
        text = "The latest bound is the greatest one; the ratio test applies.\n"
        self.assertEqual(self.issues_for(text), [])

    def test_leftover_commentary_is_caught(self):
        issues = self.issues_for("TODO: rewrite this\nWait, the sign is wrong\n")
        self.assertEqual(len(issues), 2)
        joined = " ".join(issues)
        self.assertIn("TODO", joined)
        self.assertIn("Wait", joined)

    def test_pipe_and_multiline_display_are_caught(self):
        issues = self.issues_for("a | b\n$$\nx\n$$\n")
        joined = " ".join(issues)
        self.assertIn("literal '|'", joined)
        self.assertIn("multi-line $$", joined)


class TestRenderPages(unittest.TestCase):
    @unittest.skipUnless(have("pdftoppm") and have("pdfinfo"),
                         "poppler is not installed")
    def test_page_list_and_crop_names(self):
        from pypdf import PdfWriter

        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "six.pdf"
            writer = PdfWriter()
            for _ in range(6):
                writer.add_blank_page(width=200, height=200)
            writer.write(str(pdf))

            out = Path(tmp) / "out"

            def render(*extra):
                subprocess.run(
                    [sys.executable, str(SCRIPTS / "render_pages.py"), str(pdf),
                     "--dpi", "40", "--out", str(out), *extra],
                    check=True, capture_output=True, text=True)

            render("--pages", "1,5,6")
            self.assertEqual(sorted(p.name for p in out.glob("p-*.png")),
                             ["p-1.png", "p-5.png", "p-6.png"])

            # Two crops of different regions must not overwrite each other.
            render("--crop", "10,10,20,20", "--pages", "1")
            render("--crop", "40,40,20,20", "--pages", "1")
            crops = sorted(p.name for p in out.glob("crop-*.png"))
            self.assertEqual(len(crops), 2, crops)


class TestMathFontDetection(unittest.TestCase):
    def test_common_math_faces_are_detected(self):
        # Regression: only pdfTeX-era names were recognised, so Latin Modern,
        # Cambria Math and XITS PDFs were classified as text-only pages.
        for name in ("LMMathItalic10-Regular", "LatinModernMath", "CambriaMath",
                     "XITSMath-Regular", "TeXGyreTermesMath", "Asana-Math",
                     "LibertinusMath"):
            self.assertTrue(select_math_pages.is_math_font(name, "/Type0"), name)

    def test_body_faces_are_not_flagged(self):
        for name in ("LMRoman12-Regular", "Times-Roman", "Arial-BoldMT"):
            self.assertFalse(select_math_pages.is_math_font(name, "/TrueType"),
                             name)

    def test_type3_always_needs_rendering(self):
        self.assertTrue(select_math_pages.is_math_font("ABCDEF+Bitmap",
                                                       "/Type3"))


class TestEncryptedPdf(unittest.TestCase):
    def test_password_protected_pdf_is_rejected_clearly(self):
        from pypdf import PdfWriter

        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "locked.pdf"
            writer = PdfWriter()
            writer.add_blank_page(width=200, height=200)
            writer.encrypt("secret")
            writer.write(str(pdf))

            proc = subprocess.run(
                [sys.executable, str(SCRIPTS / "select_math_pages.py"),
                 str(pdf)], capture_output=True, text=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("encrypted", (proc.stdout + proc.stderr).lower())

    def test_all_pages_flag_marks_every_page(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS / "select_math_pages.py"),
             str(ROOT / "examples" / "sample.pdf"), "--all-pages", "--math-only"],
            capture_output=True, text=True, check=True)
        self.assertEqual(proc.stdout.strip(), "1")


class TestExample(unittest.TestCase):
    def test_sample_output_is_clean(self):
        issues = check_markdown.check(str(ROOT / "examples" / "sample.md"))
        self.assertEqual(issues, [])


class TestPageSelectionTotal(unittest.TestCase):
    def test_out_of_range_pages_are_dropped(self):
        self.assertEqual(lib.parse_pages("1,5,9", total=6), [1, 5])


class TestCandidatePage(unittest.TestCase):
    def test_densest_math_page_wins(self):
        stats = [
            {"page": 1, "math": True, "math_chars": 10},
            {"page": 2, "math": True, "math_chars": 90},
            {"page": 3, "math": False, "math_chars": 0},
        ]
        self.assertEqual(lib.candidate_sample_page(stats, "text")["page"], 2)

    def test_scanned_pdf_has_no_candidate(self):
        stats = [{"page": 1, "math": True, "math_chars": 90}]
        self.assertIsNone(lib.candidate_sample_page(stats, "scan"))

    def test_no_countable_math_means_no_candidate(self):
        stats = [{"page": 1, "math": True, "math_chars": 0}]
        self.assertIsNone(lib.candidate_sample_page(stats, "text"))


class TestNextStepRules(unittest.TestCase):
    def test_four_rules_match_skill_md_anchors(self):
        # The generated handoff copies four rules; the anchors must still be
        # present in SKILL.md's hard-rule section. Anchors, not whole strings,
        # so the two documents may word the rule differently.
        doc = lib.next_steps_markdown("x.pdf", 1, "text", [], [1], None)
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        section = skill.split("## Hard rules", 1)[1].split("## Workflow", 1)[0]
        self.assertEqual(len(lib.NEXT_STEP_RULES), 4)
        for rule in lib.NEXT_STEP_RULES:
            for anchor in rule["anchors"]:
                self.assertIn(anchor, doc, anchor)
                self.assertIn(anchor, section, anchor)

    def test_scanned_steps_do_not_point_at_chars(self):
        doc = lib.next_steps_markdown("x.pdf", 1, "scan",
                                      ["embedded JBIG2 images"], [], None)
        self.assertIn("from `img/", doc)
        self.assertNotIn("`chars/page", doc)
        self.assertIn("choose a representative page", doc)


@unittest.skipUnless(POPPLER, "poppler is not installed")
class TestCliWorkspace(unittest.TestCase):
    def test_inspect_json(self):
        proc = run_cli("inspect", str(ROOT / "examples" / "sample.pdf"),
                       "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        summary = json.loads(proc.stdout)
        self.assertEqual(summary["mode"], "text")
        self.assertEqual(summary["math_pages"], [1])
        self.assertEqual(summary["candidate_sample_page"]["page"], 1)

    def test_prepare_builds_workspace_and_reuses_images(self):
        pdf = str(ROOT / "examples" / "sample.pdf")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "work"
            first = run_cli("prepare", pdf, "-o", str(out))
            self.assertEqual(first.returncode, 0, first.stderr)
            for name in ("manifest.json", "NEXT_STEPS.md",
                         "text/page-001.txt", "chars/page-001.txt",
                         "img/page-001.png"):
                self.assertTrue((out / name).is_file(), name)

            manifest = json.loads(
                (out / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["source"]["pages"], 1)
            self.assertEqual(manifest["render_pages"], [1])
            self.assertEqual(manifest["failed_pages"], [])
            steps = (out / "NEXT_STEPS.md").read_text(encoding="utf-8")
            self.assertIn("Candidate sample page: **1**", steps)
            self.assertIn("**1.**", steps)

            second = run_cli("prepare", pdf, "-o", str(out))
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertIn("1 reused", second.stdout)

    def test_crop_writes_named_region(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = run_cli("crop", str(ROOT / "examples" / "sample.pdf"),
                           "--page", "1", "--region", "10,10,50,50",
                           "--dpi", "100", "-o", tmp)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue((Path(tmp) /
                             "crop-10_10_50_50-100dpi-p1.png").is_file())

    def test_encrypted_pdf_is_rejected(self):
        from pypdf import PdfWriter

        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "locked.pdf"
            writer = PdfWriter()
            writer.add_blank_page(width=200, height=200)
            writer.encrypt("secret")
            writer.write(str(pdf))
            proc = run_cli("inspect", str(pdf))
            self.assertEqual(proc.returncode, 2)
            self.assertIn("encrypted", proc.stderr.lower())


class TestCliCheck(unittest.TestCase):
    def test_static_issue_sets_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.md"
            bad.write_text("a | b\n", encoding="utf-8")
            proc = run_cli("check", str(bad))
            self.assertEqual(proc.returncode, 1)
            self.assertIn("literal '|'", proc.stdout)

    @unittest.skipUnless(have("node"), "node is not installed")
    def test_sample_passes_all_checks(self):
        proc = run_cli("check", str(ROOT / "examples" / "sample.md"))
        if proc.returncode == 3:
            self.skipTest("node packages are not installed")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
