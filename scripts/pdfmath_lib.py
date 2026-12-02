#!/usr/bin/env python3
"""Shared helpers for the pdf-math-to-markdown scripts.

Page parsing, scan detection, character extraction and single-page rendering
live here so the standalone scripts and the `pdfmath` CLI cannot drift apart.
Only the standard library and pypdf are required; poppler is called through
subprocess.
"""
import hashlib
import shutil
import subprocess
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

POPPLER_TOOLS = ("pdftotext", "pdftoppm", "pdffonts", "pdfimages", "pdfinfo")

# Substrings that identify a math or symbol face. Anything not listed here is
# assumed to be body text, so the list errs on the side of inclusion: a page
# rendered by mistake costs one PNG, a missed math page loses formulas.
MATH_MARKERS = (
    "CMMI", "CMSY", "CMEX", "MSAM", "MSBM",   # Computer Modern / AMS
    "EULER", "EUSM", "EUFM",                  # Euler
    "STIX", "XITS", "CAMBRIA",                # STIX, XITS, Cambria Math
    "TEXGYRE", "ASANA", "LIBERTINUS",         # OpenType math families
    "MATH",                                   # LMMath*, *Math*, MathType
    "MTEXTRA", "SYMBOL",                      # symbol fonts
)

# The four rules copied into every generated NEXT_STEPS.md. `anchors` are the
# tokens that must also appear in SKILL.md's "Hard rules" section; the test
# suite compares them so the two documents cannot drift silently.
NEXT_STEP_RULES = (
    {
        "anchors": ("\\lvert", "|"),
        "text": "Never emit a literal `|`. Write `\\lvert x\\rvert`, "
                "`\\left\\lvert...\\right\\rvert`, or `\\Big\\rvert_x` for "
                "evaluation bars.",
    },
    {
        "anchors": ("\\tag", "\\label"),
        "text": "Never use `\\tag` or `\\label`. Number equations with "
                "`\\qquad (1.2)`.",
    },
    {
        "anchors": ("$$", "line"),
        "text": "Keep every `$$...$$` display block on a single line.",
    },
    {
        "anchors": ("**1.**",),
        "text": "Write item numbers as `**1.**`, never a bare `1)` on its own "
                "line.",
    },
)


class PdfError(Exception):
    """A user-facing failure: bad input, encryption, or a missing tool."""


class MissingToolError(PdfError):
    """A required poppler/CLI tool is not installed."""


def which(tool):
    return shutil.which(tool)


def missing_tools(tools=POPPLER_TOOLS):
    return [tool for tool in tools if shutil.which(tool) is None]


def parse_pages(spec, total=None):
    """Parse '1-3,5,9' into [1, 2, 3, 5, 9] (1-based, sorted).

    When `total` is given, pages outside 1..total are dropped.
    """
    pages = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            pages.update(range(int(a), int(b) + 1))
        else:
            pages.add(int(part))
    out = sorted(pages)
    if total is not None:
        out = [page for page in out if 1 <= page <= total]
    return out


def contiguous_runs(pages):
    """[1, 2, 3, 5] -> [(1, 3), (5, 5)]: one pdftoppm -f/-l pair per run."""
    runs = []
    for number in pages:
        if runs and number == runs[-1][1] + 1:
            runs[-1][1] = number
        else:
            runs.append([number, number])
    return [(first, last) for first, last in runs]


def run(cmd, **kwargs):
    """Run a poppler command with UTF-8 capture and an actionable error."""
    try:
        return subprocess.run(cmd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", **kwargs)
    except FileNotFoundError:
        raise MissingToolError(f"{cmd[0]} not found; install poppler-utils")


def pdf_page_count(pdf):
    """Read the page count with pdfinfo; None if it cannot be determined."""
    proc = run(["pdfinfo", str(pdf)])
    for line in proc.stdout.splitlines():
        if line.startswith("Pages:"):
            return int(line.split()[1])
    return None


def open_pdf(pdf):
    """Open a PDF, unlocking an empty password; refuse password-protected ones."""
    try:
        from pypdf import PdfReader
    except ImportError:
        raise PdfError("pypdf is required: python -m pip install pypdf")

    try:
        reader = PdfReader(str(pdf))
    except Exception as exc:
        raise PdfError(f"cannot read PDF: {exc}")
    if reader.is_encrypted:
        try:
            unlocked = reader.decrypt("")
        except Exception:
            unlocked = 0
        if not unlocked:
            raise PdfError(
                "PDF is encrypted and needs a password; decrypt it first, "
                "e.g. qpdf --decrypt in.pdf out.pdf")
    return reader


def sha256(path, chunk=1 << 20):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(chunk), b""):
            digest.update(block)
    return digest.hexdigest()


def deref(obj):
    if obj is None:
        return None
    if hasattr(obj, "get_object"):
        try:
            return obj.get_object()
        except Exception:
            return obj
    return obj


def resources_for(page):
    node = page
    for _ in range(10):
        res = deref(node.get("/Resources"))
        if res is not None:
            return res
        parent = deref(node.get("/Parent"))
        if parent is None:
            break
        node = parent
    return {}


def fonts_for(page):
    """List (resource name, BaseFont, Subtype) for every font on a page."""
    res = resources_for(page)
    fonts = deref(res.get("/Font")) if res else None
    if not fonts:
        return []
    out = []
    for name in fonts.keys():
        font = deref(fonts.get(name))
        if not font:
            continue
        base = str(font.get("/BaseFont", ""))
        subtype = str(font.get("/Subtype", ""))
        out.append((str(name), base, subtype))
    return out


def is_math_font(base, subtype=""):
    upper = (base or "").upper()
    if any(key in upper for key in MATH_MARKERS):
        return True
    # Type 3 fonts are bitmap glyphs: scanned OCR layers and old symbol faces.
    # Both need image-based transcription, so the page must be rendered.
    if "TYPE3" in (subtype or "").upper():
        return True
    return False


def char_rows(page):
    """Character-level fragments of one page: (y, x, size, font, text)."""
    rows = []

    def visitor(text, cm, tm, font_dict, font_size):
        if not text or not text.strip():
            return
        try:
            name = font_dict.get("/BaseFont", "?") if font_dict else "?"
        except Exception:
            name = "?"
        rows.append((round(tm[5], 1), round(tm[4], 1), round(font_size, 1),
                     str(name), text))

    page.extract_text(visitor_text=visitor)
    return rows


def page_stats(reader):
    """Per-page font list and math-character count (1-based page numbers)."""
    stats = []
    for number, page in enumerate(reader.pages, 1):
        try:
            fonts = fonts_for(page)
        except Exception:
            fonts = []
        names = [base or name for name, base, _ in fonts]
        math_fonts = [base for _, base, subtype in fonts
                      if is_math_font(base, subtype)]
        try:
            rows = char_rows(page)
            math_chars = sum(len(text.strip()) for _, _, _, base, text in rows
                             if is_math_font(base))
            char_error = None
        except Exception as exc:  # a broken page should not abort the report
            math_chars = 0
            char_error = str(exc)
        stats.append({
            "page": number,
            "math": bool(math_fonts),
            "math_chars": math_chars,
            "fonts": names,
            "char_error": char_error,
        })
    return stats


def detect_scan(pdf):
    """Return (is_scanned, reasons). Only strong signals count as scanned."""
    reasons = []
    fonts = run(["pdffonts", str(pdf)]).stdout.lower()
    if "hiddenhorzocr" in fonts:
        reasons.append("font name contains HiddenHorzOCR")
    images = run(["pdfimages", "-list", str(pdf)]).stdout.lower()
    if "jbig2" in images:
        reasons.append("embedded JBIG2 images")
    if "ccitt" in images:
        reasons.append("embedded CCITT images")
    return bool(reasons), reasons


def layout_pages(pdf):
    """Per-page text from `pdftotext -layout`, split on form feeds."""
    proc = run(["pdftotext", "-layout", str(pdf), "-"])
    if proc.returncode != 0:
        raise PdfError(proc.stderr.strip() or "pdftotext failed")
    pages = proc.stdout.split("\f")
    while pages and not pages[-1].strip():
        pages.pop()
    return pages


def render_page(pdf, page, dpi, out_prefix):
    """Render one page; pdftoppm writes <out_prefix>.png."""
    cmd = ["pdftoppm", "-f", str(page), "-l", str(page), "-singlefile",
           "-r", str(dpi), "-png", str(pdf), str(out_prefix)]
    proc = run(cmd)
    if proc.returncode != 0:
        raise PdfError(proc.stderr.strip() or f"pdftoppm failed on page {page}")
    return f"{out_prefix}.png"


def render_crop(pdf, page, box, dpi, crop_dpi, out_prefix):
    """Render x,y,w,h (given at crop_dpi) scaled to dpi; writes <prefix>.png."""
    scale = dpi / crop_dpi
    x, y, w, h = box
    cmd = ["pdftoppm", "-f", str(page), "-l", str(page), "-singlefile",
           "-r", str(dpi), "-png",
           "-x", str(round(x * scale)), "-y", str(round(y * scale)),
           "-W", str(round(w * scale)), "-H", str(round(h * scale)),
           str(pdf), str(out_prefix)]
    proc = run(cmd)
    if proc.returncode != 0:
        raise PdfError(proc.stderr.strip() or f"pdftoppm failed on page {page}")
    return f"{out_prefix}.png"


def candidate_sample_page(stats, mode):
    """Pick the densest math page as a *candidate*; None when it cannot rank."""
    if mode != "text":
        return None
    scored = [row for row in stats if row["math"] and row["math_chars"] > 0]
    if not scored:
        return None
    best = max(scored, key=lambda row: (row["math_chars"], -row["page"]))
    return {
        "page": best["page"],
        "reason": (f"highest math-character count ({best['math_chars']} "
                   f"characters); override with --sample-page"),
    }


def next_steps_markdown(source, page_count, mode, reasons, math_pages,
                        candidate):
    """Human/agent handoff generated next to manifest.json."""
    lines = ["# Next steps", ""]
    page_word = "page" if page_count == 1 else "pages"
    lines.append(f"- Source: `{source}` ({page_count} {page_word})")
    if mode == "scan":
        detail = "; ".join(reasons) if reasons else "scanned-image signals"
        lines.append(f"- Mode: **scanned** ({detail}). The text layer is not "
                     "trusted; transcribe every page from images.")
    else:
        lines.append("- Mode: **text layer**. Text-only pages come from "
                     "`text/`; only math pages need images.")
    pages = ", ".join(str(page) for page in math_pages) or "none detected"
    lines.append(f"- Math pages: {pages}")

    if candidate:
        lines.append(f"- Candidate sample page: **{candidate['page']}** - "
                     f"{candidate['reason']}.")
        lines.append("  This is a candidate, not a decision: check that page "
                     "first, then continue or override with `--sample-page`.")
    elif mode == "scan":
        lines.append("- Candidate sample page: none - math density cannot be "
                     "measured on a scanned PDF; choose a representative page "
                     "yourself.")
    else:
        lines.append("- Candidate sample page: none - no page had countable "
                     "math characters; choose one yourself or re-run with "
                     "`--sample-page`.")
    lines.append("")

    lines.append("## Workspace")
    lines.append("")
    lines.append("- `text/page-NNN.txt` - `pdftotext -layout` output per page"
                 + (" (scanned OCR layer, not trusted)" if mode == "scan" else ""))
    if mode == "text":
        lines.append("- `chars/page-NNN.txt` - character-level font/size/position "
                     "data for math pages")
    lines.append("- `img/page-NNN.png` - page images"
                 + (" at 300 dpi" if mode == "scan"
                    else " at 200 dpi for math pages"))
    lines.append("- `manifest.json` - machine-readable state; re-running "
                 "`prepare` reuses unchanged output")
    lines.append("")

    lines.append("## Before writing output")
    lines.append("")
    lines.append("1. Read `NEXT_STEPS.md` (this file) and `manifest.json` for "
                 "the page list.")
    if mode == "scan":
        lines.append("2. Transcribe every page from `img/page-NNN.png`; the OCR "
                     "text layer is not trusted.")
        lines.append("3. Zoom ambiguous regions with `pdfmath crop`.")
    else:
        lines.append("2. Transcribe text-only pages from `text/`; no image "
                     "needed.")
        lines.append("3. For each math page, read `img/page-NNN.png` together "
                     "with `chars/page-NNN.txt`; zoom ambiguous regions with "
                     "`pdfmath crop`.")
    lines.append("4. Write the result to `output.md` in this directory.")
    lines.append("")

    lines.append("## Hard rules (copied from SKILL.md)")
    lines.append("")
    for number, rule in enumerate(NEXT_STEP_RULES, 1):
        lines.append(f"{number}. {rule['text']}")
    lines.append("")
    lines.append("The remaining rules (no OCR, no image transcription, "
                 "sample-first, uncertainty markers) and the full workflow are "
                 "in `SKILL.md`, sections \"Hard rules\" and \"Workflow\".")
    lines.append("")

    lines.append("## Validate before delivery")
    lines.append("")
    lines.append("```bash")
    lines.append("python scripts/pdfmath.py check output.md")
    lines.append("```")
    lines.append("")
    lines.append("Exit code 0 means static checks, strict KaTeX and the preview "
                 "simulation all passed. It does not prove the mathematics is "
                 "semantically correct.")
    lines.append("")
    return "\n".join(lines)
