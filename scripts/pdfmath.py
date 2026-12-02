#!/usr/bin/env python3
"""Deterministic preflight and validation for PDF -> Markdown conversion.

    python scripts/pdfmath.py inspect  input.pdf
    python scripts/pdfmath.py prepare  input.pdf -o work/
    python scripts/pdfmath.py crop     input.pdf --page 3 \
        --region 300,900,800,120 --dpi 400 -o work/
    python scripts/pdfmath.py check    output.md

`prepare` never transcribes anything: it only extracts text, character data
and page images, then writes a manifest and NEXT_STEPS.md. The semantic
transcription remains an agent or human task.
"""
import argparse
import datetime
import json
import shutil
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import check_markdown  # noqa: E402
import pdfmath_lib as lib  # noqa: E402

VERSION = "0.2.0"

EXIT_OK = 0
EXIT_ISSUES = 1
EXIT_USAGE = 2
EXIT_ENV = 3
EXIT_PARTIAL = 4


def _require_tools(tools):
    missing = lib.missing_tools(tools)
    if missing:
        raise lib.MissingToolError(
            "missing required tool(s): " + ", ".join(missing)
            + "; install poppler-utils (apt / brew / scoop)")


def _read_manifest(workdir):
    path = Path(workdir) / "manifest.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _page_list(pages):
    return ", ".join(str(page) for page in pages) or "none"


def _error(message):
    print(f"error: {message}", file=sys.stderr)
    return EXIT_USAGE


def cmd_inspect(args):
    try:
        _require_tools(("pdffonts", "pdfimages"))
        reader = lib.open_pdf(args.pdf)
        stats = lib.page_stats(reader)
        scanned, reasons = lib.detect_scan(args.pdf)
    except lib.MissingToolError as exc:
        return _missing(exc)
    except lib.PdfError as exc:
        return _error(str(exc))

    mode = "scan" if scanned else "text"
    candidate = lib.candidate_sample_page(stats, mode)
    math_pages = [row["page"] for row in stats if row["math"]]
    summary = {
        "source": str(Path(args.pdf).resolve()),
        "pages": len(stats),
        "mode": mode,
        "mode_reasons": reasons,
        "math_pages": math_pages,
        "candidate_sample_page": candidate,
        "page_stats": stats,
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return EXIT_OK

    print(f"source : {summary['source']}")
    print(f"pages  : {len(stats)}")
    detail = "; ".join(reasons) if reasons else "no scanned-image signals"
    print(f"mode   : {mode} ({detail})")
    print(f"math   : {_page_list(math_pages)}")
    if candidate:
        print(f"sample : page {candidate['page']} (candidate) - "
              f"{candidate['reason']}")
    else:
        print("sample : none (scanned PDF or no math characters to rank)")
    print()
    print("page  kind  math-chars  fonts")
    for row in stats:
        kind = "MATH" if row["math"] else "TEXT"
        fonts = ", ".join(row["fonts"]) or "-"
        print(f"{row['page']:>4}  {kind:<4}  {row['math_chars']:>10}  {fonts}")
    return EXIT_OK


def _missing(exc):
    print(f"error: {exc}", file=sys.stderr)
    return EXIT_ENV


def cmd_prepare(args):
    try:
        _require_tools(("pdfinfo", "pdftotext", "pdffonts", "pdfimages",
                        "pdftoppm"))
        reader = lib.open_pdf(args.pdf)
        total = len(reader.pages)
        scanned, scan_reasons = lib.detect_scan(args.pdf)
        stats = lib.page_stats(reader)
    except lib.MissingToolError as exc:
        return _missing(exc)
    except lib.PdfError as exc:
        return _error(str(exc))

    mode = "scan" if scanned else "text"
    reasons = list(scan_reasons)
    if args.mode != "auto":
        mode = args.mode
        reasons = [f"forced by --mode {mode}"] + (
            scan_reasons if mode == "scan" else [])

    dpi = args.dpi or (300 if mode == "scan" else 200)
    if dpi <= 0:
        return _error("--dpi must be positive")

    math_pages = [row["page"] for row in stats if row["math"]]
    if args.pages and args.all_pages:
        return _error("--pages and --all-pages are mutually exclusive")

    if args.pages:
        try:
            requested = lib.parse_pages(args.pages)
        except ValueError:
            return _error("--pages must look like 1-3,5,9")
        outside = [page for page in requested
                   if page < 1 or page > total]
        if outside:
            print(f"warning: skipping out-of-range page(s) {outside} "
                  f"(PDF has {total} page(s))", file=sys.stderr)
        render_pages = [page for page in requested if 1 <= page <= total]
        if not render_pages:
            return _error("no valid page left in --pages")
    elif args.all_pages:
        render_pages = list(range(1, total + 1))
    elif mode == "scan":
        render_pages = list(range(1, total + 1))
    else:
        render_pages = math_pages
        if not render_pages:
            print("warning: no math font recognised; text files are still "
                  "written. Use --pages or --all-pages if formulas are "
                  "visible.", file=sys.stderr)

    if args.sample_page is not None:
        if not 1 <= args.sample_page <= total:
            return _error(f"--sample-page must be between 1 and {total}")
        candidate = {"page": args.sample_page, "reason": "user override"}
    else:
        candidate = lib.candidate_sample_page(stats, mode)

    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "text").mkdir(exist_ok=True)
    if mode == "text":
        (outdir / "chars").mkdir(exist_ok=True)
    (outdir / "img").mkdir(exist_ok=True)

    digest = lib.sha256(args.pdf)
    previous = _read_manifest(outdir)
    reuse_images = bool(
        previous
        and not args.force
        and previous.get("source", {}).get("sha256") == digest
        and previous.get("mode") == mode
        and previous.get("settings", {}).get("dpi") == dpi
    )

    texts = []
    if mode == "text":
        try:
            texts = lib.layout_pages(args.pdf)
        except lib.PdfError as exc:
            return _error(str(exc))
        if len(texts) < total:
            print(f"warning: pdftotext returned {len(texts)} page(s) for a "
                  f"{total}-page PDF", file=sys.stderr)
        texts = (texts + [""] * total)[:total]

    for page in range(1, total + 1):
        target = outdir / "text" / f"page-{page:03d}.txt"
        target.write_text(texts[page - 1] if texts else "", encoding="utf-8")

    math_set = set(math_pages)
    entries = []
    failures = []
    for page in range(1, total + 1):
        stats_row = stats[page - 1]
        entries.append({
            "page": page,
            "kind": "math" if page in math_set else "text",
            "math_chars": stats_row["math_chars"],
            "text": f"text/page-{page:03d}.txt" if mode == "text" else None,
            "chars": None,
            "image": None,
            "status": "ok",
            "error": None,
        })

    by_page = {entry["page"]: entry for entry in entries}
    rendered = 0
    reused = 0
    for page in render_pages:
        entry = by_page[page]
        image_path = outdir / "img" / f"page-{page:03d}.png"

        if reuse_images and image_path.is_file():
            entry["image"] = f"img/page-{page:03d}.png"
            reused += 1
        else:
            try:
                lib.render_page(args.pdf, page, dpi,
                                outdir / "img" / f"page-{page:03d}")
                entry["image"] = f"img/page-{page:03d}.png"
                rendered += 1
            except lib.PdfError as exc:
                entry["status"] = "failed"
                entry["error"] = str(exc)
                failures.append((page, str(exc)))

        if mode == "text":
            chars_path = outdir / "chars" / f"page-{page:03d}.txt"
            try:
                rows = lib.char_rows(reader.pages[page - 1])
                with open(chars_path, "w", encoding="utf-8", newline="\n") as fh:
                    for y, x, size, font, text in rows:
                        fh.write(f"y={y:7} x={x:7} sz={size:5} "
                                 f"{font:26} {text!r}\n")
                entry["chars"] = f"chars/page-{page:03d}.txt"
            except Exception as exc:
                print(f"warning: page {page}: character extraction failed: "
                      f"{exc}", file=sys.stderr)

    manifest = {
        "schema": 1,
        "generator": f"pdfmath {VERSION}",
        "generated_at": datetime.datetime.now(datetime.timezone.utc)
                        .replace(microsecond=0).isoformat(),
        "source": {
            "path": str(Path(args.pdf).resolve()),
            "sha256": digest,
            "pages": total,
        },
        "mode": mode,
        "mode_reasons": reasons,
        "math_pages": math_pages,
        "render_pages": render_pages,
        "candidate_sample_page": candidate,
        "settings": {"dpi": dpi},
        "pages": entries,
        "failed_pages": [{"page": page, "error": error}
                         for page, error in failures],
    }
    (outdir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    (outdir / "NEXT_STEPS.md").write_text(
        lib.next_steps_markdown(
            str(Path(args.pdf).resolve()), total, mode, reasons, math_pages,
            candidate),
        encoding="utf-8")

    print(f"workspace : {outdir.resolve()}")
    print(f"mode      : {mode}")
    print(f"math pages: {_page_list(math_pages)}")
    if candidate:
        print(f"sample    : page {candidate['page']} (candidate, not a "
              f"decision) - {candidate['reason']}")
    else:
        print("sample    : none")
    print(f"images    : {rendered} rendered, {reused} reused at {dpi} dpi")
    if failures:
        print(f"failed    : {len(failures)} page(s): "
              + ", ".join(str(page) for page, _ in failures))
        print("next      : retry the failed page(s), then re-run prepare")
        return EXIT_PARTIAL
    print(f"next      : read {outdir / 'NEXT_STEPS.md'}, write output.md, "
          f"then run `python scripts/pdfmath.py check`")
    return EXIT_OK


def cmd_crop(args):
    try:
        _require_tools(("pdfinfo", "pdftoppm"))
        total = lib.pdf_page_count(args.pdf)
    except lib.MissingToolError as exc:
        return _missing(exc)
    except lib.PdfError as exc:
        return _error(str(exc))

    if total is not None and not 1 <= args.page <= total:
        return _error(f"--page must be between 1 and {total}")
    if args.dpi <= 0:
        return _error("--dpi must be positive")
    try:
        box = [int(value.strip()) for value in args.region.split(",")]
        if len(box) != 4 or any(value <= 0 for value in box):
            raise ValueError
    except ValueError:
        return _error("--region must be four positive integers: x,y,w,h")

    crop_dpi = args.crop_dpi
    if crop_dpi is None:
        manifest = _read_manifest(args.out)
        crop_dpi = 300 if (manifest and manifest.get("mode") == "scan") else 200
    if crop_dpi <= 0:
        return _error("--crop-dpi must be positive")

    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    x, y, w, h = box
    prefix = outdir / f"crop-{x}_{y}_{w}_{h}-{args.dpi}dpi-p{args.page}"
    try:
        path = lib.render_crop(args.pdf, args.page, box, args.dpi, crop_dpi,
                               prefix)
    except lib.PdfError as exc:
        return _error(str(exc))
    print(path)
    return EXIT_OK


def cmd_check(args):
    root = ROOT
    failures = 0

    for path in args.files:
        if not Path(path).is_file():
            return _error(f"{path}: not found")
        try:
            issues = check_markdown.check(path)
        except (OSError, UnicodeDecodeError) as exc:
            print(f"static    : {path}: cannot read ({exc})")
            failures += 1
            continue
        print(f"static    : {path}: {len(issues)} issue(s)")
        for issue in issues:
            print("  " + issue)
        failures += len(issues)

    node = shutil.which("node")
    if not node:
        print("skip      : node not found; KaTeX and preview checks not run")
        return EXIT_ENV if failures == 0 else EXIT_ISSUES

    missing = []
    for package in ("katex", "markdown-it"):
        probe = subprocess.run([node, "-e", f"require('{package}')"],
                               cwd=root, capture_output=True, text=True,
                               encoding="utf-8", errors="replace")
        if probe.returncode != 0:
            missing.append(package)
    if missing:
        print("skip      : missing node package(s) " + ", ".join(missing)
              + "; run npm install")
        return EXIT_ENV if failures == 0 else EXIT_ISSUES

    for script in ("validate_formulas.js", "simulate_markdown.js"):
        for path in args.files:
            proc = subprocess.run([node, str(HERE / script), path], cwd=root,
                                  capture_output=True, text=True,
                                  encoding="utf-8", errors="replace")
            output = proc.stdout.strip()
            if output:
                print(output)
            if proc.stderr.strip():
                print(proc.stderr.strip(), file=sys.stderr)
            if proc.returncode != 0:
                failures += 1

    if failures:
        return EXIT_ISSUES
    print(f"ok        : {len(args.files)} file(s) passed static, KaTeX and "
          f"preview checks")
    return EXIT_OK


def build_parser():
    parser = argparse.ArgumentParser(
        prog="pdfmath",
        description="Deterministic preflight and validation for "
                    "PDF -> Markdown with LaTeX.")
    parser.add_argument("--version", action="version",
                        version=f"pdfmath {VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)

    inspect = sub.add_parser(
        "inspect", help="report mode, math pages and a candidate sample page")
    inspect.add_argument("pdf")
    inspect.add_argument("--json", action="store_true",
                         help="machine-readable output")
    inspect.set_defaults(func=cmd_inspect)

    prepare = sub.add_parser(
        "prepare", help="build a text/image workspace for transcription")
    prepare.add_argument("pdf")
    prepare.add_argument("-o", "--out", required=True,
                         help="workspace directory")
    prepare.add_argument("--mode", choices=("auto", "text", "scan"),
                         default="auto", help="override scan detection")
    prepare.add_argument("--pages", default="",
                         help="render these pages instead of auto-selection")
    prepare.add_argument("--all-pages", action="store_true",
                         help="render every page")
    prepare.add_argument("--sample-page", type=int, default=None,
                         help="override the candidate sample page")
    prepare.add_argument("--dpi", type=int, default=None,
                         help="override 200 (text) / 300 (scan)")
    prepare.add_argument("--force", action="store_true",
                         help="re-render images that already exist")
    prepare.set_defaults(func=cmd_prepare)

    crop = sub.add_parser(
        "crop", help="render one region at higher resolution")
    crop.add_argument("pdf")
    crop.add_argument("--page", type=int, required=True)
    crop.add_argument("--region", required=True,
                      help="x,y,w,h in pixels at --crop-dpi")
    crop.add_argument("--dpi", type=int, default=400)
    crop.add_argument("--crop-dpi", type=int, default=None,
                      help="basis dpi for --region (default 200, or 300 when "
                           "the output directory holds a scanned manifest)")
    crop.add_argument("-o", "--out", default=".",
                      help="output directory")
    crop.set_defaults(func=cmd_crop)

    check = sub.add_parser(
        "check", help="run static, KaTeX and preview validation")
    check.add_argument("files", nargs="+")
    check.set_defaults(func=cmd_check)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
