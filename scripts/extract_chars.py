#!/usr/bin/env python3
"""Dump character-level font, size and position data from a PDF using pypdf."""
import argparse
import sys
from pathlib import Path

# Windows consoles default to a legacy code page; math symbols would raise
# UnicodeEncodeError on print. Force UTF-8 so the dump is byte-stable anywhere.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pdfmath_lib as lib  # noqa: E402


def parse_pages(spec, total):
    """0-based page indices for pypdf; empty spec means every page."""
    if not spec:
        return list(range(total))
    return [page - 1 for page in lib.parse_pages(spec, total)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--pages", default="", help="e.g. 1-3 or 1,5,9")
    args = ap.parse_args()

    try:
        reader = lib.open_pdf(args.pdf)
    except lib.PdfError as exc:
        sys.exit(str(exc))

    for pi in parse_pages(args.pages, len(reader.pages)):
        print(f"\n========== PAGE {pi + 1} ==========")
        rows = lib.char_rows(reader.pages[pi])
        for y, x, size, font, text in rows:
            print(f"y={y:7} x={x:7} sz={size:5} {font:26} {text!r}")


if __name__ == "__main__":
    main()
