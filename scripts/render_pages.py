#!/usr/bin/env python3
"""Render PDF pages to PNG with pdftoppm for visual proofreading."""
import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pdfmath_lib import (  # noqa: E402,F401  (re-exported for tests)
    PdfError,
    contiguous_runs,
    parse_pages,
    pdf_page_count,
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--out", default=".tmp_render")
    ap.add_argument("--pages", default="", help="e.g. 1-3 or 1,5,9 or 1-2,7")
    ap.add_argument("--crop", default="",
                    help="crop x,y,w,h in pixels at --crop-dpi basis (default 300)")
    ap.add_argument("--crop-dpi", type=int, default=300,
                    help="dpi basis for --crop coordinates; auto-scaled to --dpi")
    ap.add_argument("--prefix", default="",
                    help="output filename prefix; defaults to 'p' for full pages "
                         "and a crop-specific name for crops")
    args = ap.parse_args()

    pages = parse_pages(args.pages) if args.pages else []
    if pages:
        # pdftoppm aborts on an out-of-range page, so drop those first.
        try:
            total = pdf_page_count(args.pdf)
        except PdfError as exc:
            sys.exit(str(exc))
        outside = [p for p in pages if p < 1 or (total and p > total)]
        if outside:
            print(f"skipping out-of-range page(s) {outside} "
                  f"(PDF has {total} page(s))", file=sys.stderr)
            pages = [p for p in pages if p not in outside]
        if not pages:
            sys.exit("no valid page left in --pages")
    runs = contiguous_runs(pages) if pages else [(None, None)]

    crop_box = None
    prefix = args.prefix
    if args.crop:
        try:
            crop_box = [int(v.strip()) for v in args.crop.split(",")]
            if len(crop_box) != 4:
                raise ValueError
        except ValueError:
            sys.exit("--crop must be four integers: x,y,w,h")
        if not prefix:
            # Region + dpi in the name: repeated crops never overwrite each other.
            x, y, w, h = crop_box
            prefix = f"crop-{x}_{y}_{w}_{h}-{args.dpi}dpi"
    if not prefix:
        prefix = "p"

    os.makedirs(args.out, exist_ok=True)
    scale = args.dpi / args.crop_dpi

    for first, last in runs:
        cmd = ["pdftoppm", "-r", str(args.dpi), "-png"]
        if first is not None:
            cmd += ["-f", str(first), "-l", str(last)]
        if crop_box:
            x, y, w, h = crop_box
            cmd += ["-x", str(round(x * scale)), "-y", str(round(y * scale)),
                    "-W", str(round(w * scale)), "-H", str(round(h * scale))]
        cmd += [args.pdf, os.path.join(args.out, prefix)]
        try:
            subprocess.run(cmd, check=True)
        except FileNotFoundError:
            sys.exit("pdftoppm not found; install poppler-utils")
        except subprocess.CalledProcessError as exc:
            sys.exit(f"pdftoppm failed with code {exc.returncode}")

    # pdftoppm zero-pads the page number to the width of the last page, so
    # match any padding instead of guessing it.
    pattern = re.compile(rf"^{re.escape(prefix)}-0*(\d+)\.png$")
    found = []
    for fname in os.listdir(args.out):
        match = pattern.match(fname)
        if not match:
            continue
        number = int(match.group(1))
        if pages and number not in pages:
            continue
        found.append((number, fname))
    for _, fname in sorted(found):
        print(os.path.join(args.out, fname))
    print(f"{len(found)} page image(s) rendered at {args.dpi} dpi")


if __name__ == "__main__":
    main()
