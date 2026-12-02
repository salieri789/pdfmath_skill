#!/usr/bin/env python3
"""List pages that contain math fonts (non-scanned PDF fast path, Plan A).

Usage:
    python select_math_pages.py file.pdf
    python select_math_pages.py file.pdf --math-only
    python select_math_pages.py file.pdf --json
    python select_math_pages.py file.pdf --all-pages

`--math-only` prints a comma-separated page list suitable for --pages.
`--all-pages` treats every page as math, for PDFs that use a math font this
tool does not recognise.
"""
import argparse
import json
import sys
from pathlib import Path

# Windows consoles default to a legacy code page; font names and mathtext are
# not guaranteed to be encodable there.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pdfmath_lib import (  # noqa: E402,F401  (re-exported for compatibility)
    MATH_MARKERS,
    PdfError,
    deref,
    fonts_for,
    is_math_font,
    open_pdf,
    resources_for,
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--math-only", action="store_true",
                    help="print comma-separated math page numbers only")
    ap.add_argument("--json", action="store_true", help="print JSON summary")
    ap.add_argument("--all-pages", action="store_true",
                    help="treat every page as math (unknown math font)")
    args = ap.parse_args()

    try:
        reader = open_pdf(args.pdf)
    except PdfError as exc:
        sys.exit(str(exc))

    rows = []
    math_pages = []
    for i, page in enumerate(reader.pages, 1):
        fonts = fonts_for(page)
        names = [base or name for name, base, _ in fonts]
        math = args.all_pages or any(
            is_math_font(base, subtype) for _, base, subtype in fonts)
        rows.append({"page": i, "math": math, "fonts": names})
        if math:
            math_pages.append(i)

    if args.json:
        print(json.dumps({"math_pages": math_pages, "pages": rows},
                         ensure_ascii=False, indent=2))
    elif args.math_only:
        print(",".join(str(p) for p in math_pages))
    else:
        for row in rows:
            flag = "MATH" if row["math"] else "TEXT"
            print(f"{row['page']}\t{flag}\t{','.join(row['fonts'])}")
        print(f"MATH_PAGES={','.join(str(p) for p in math_pages) or 'NONE'}")
        if not math_pages:
            print("# no math font recognised; if the PDF does contain formulas,\n"
                  "# rerun with --all-pages or pass --pages explicitly",
                  file=sys.stderr)


if __name__ == "__main__":
    main()
