# pdf-math-to-markdown

English · [简体中文](README.zh-CN.md)

An agent skill that converts math-heavy PDFs (lecture notes, problem sets, papers) into Markdown + LaTeX with a verification loop. Works with LaTeX-produced PDFs that have a text layer, and with scanned documents through a pure-image path.

## Why not just "PDF to text"

Linearising a page into plain text loses three things at once: the structure of fractions, which script a sub/superscript belongs to, and marks that exist only in the image (a `?` above an equals sign, the bars over liminf). This project splits each page into a document layer and a formula layer:

- **Trustworthy text layer**: transcribe with `pdftotext -layout`; no rendering, no image inspection.
- **Pages with math**: character-level coordinates (font, size, x/y) plus a 200 dpi page image and 400 dpi crops, cross-checking each other.
- **Scanned documents**: skip the character layer (OCR coordinates are unreliable) and use the 300 / 500 dpi image path.
- **Output**: strict KaTeX validation, which must show 0 failures and 0 warnings before the job is done.

## Install

### 1. poppler (required)

Provides `pdftotext` / `pdftoppm` / `pdffonts` / `pdfimages` / `pdfinfo`.

| Platform | Command |
|---|---|
| Debian / Ubuntu | `sudo apt install poppler-utils` |
| macOS | `brew install poppler` |
| Windows | `scoop install poppler`, or download poppler-windows and add its `bin` to `PATH` |

### 2. Python 3.8+

```bash
pip install -r requirements.txt
```

### 3. Node 18+ (formula validation only)

```bash
npm install
```

### 4. Self-check

```bash
python scripts/check_env.py
```

It reports python / pypdf / the five poppler tools / node / katex one by one, with an install hint for anything missing.

## Quick start

```bash
# 0. self-check (missing dependencies otherwise fail later in confusing ways)
python scripts/check_env.py

# 1. find the pages that contain math (text-only pages need no rendering)
python scripts/select_math_pages.py file.pdf

# 2. character dump and 200 dpi render for those pages only
python scripts/extract_chars.py file.pdf --pages 1,4,7
python scripts/render_pages.py file.pdf --dpi 200 --pages 1,4,7 --out tmp

# 3. zoom into anything unclear (crop coordinates use the 200 dpi pixel basis)
python scripts/render_pages.py file.pdf --dpi 400 --crop-dpi 200 \
    --crop 300,900,800,120 --pages 1 --out tmp

# 4. validate the output (all three must report 0)
python scripts/check_markdown.py out.md
node scripts/validate_formulas.js out.md
node scripts/simulate_markdown.js out.md
```

The full decision flow (scanned path, rendering budget, per-page proofreading requirements) is in [SKILL.md](SKILL.md) and [references/pipeline.md](references/pipeline.md). A Chinese mirror of the skill is available as [SKILL.zh.md](SKILL.zh.md).

### Optional: one-command preflight

`scripts/pdfmath.py` wraps the mechanical part of steps 1-3 and the validation in step 4. It never calls a model: the semantic transcription is still done by the agent or by you.

```bash
python scripts/pdfmath.py inspect file.pdf            # mode, math pages, candidate sample page
python scripts/pdfmath.py prepare file.pdf -o work/   # text/, chars/, img/, manifest.json, NEXT_STEPS.md
python scripts/pdfmath.py crop file.pdf --page 3 --region 300,900,800,120 --dpi 400 -o work/
python scripts/pdfmath.py check out.md                # static + KaTeX + preview
```

`prepare` is idempotent and `--force` re-renders. The candidate sample page is a suggestion, not a gate: it never blocks the batch, and `--sample-page` overrides it. Exit codes: 0 ok, 1 validation issues, 2 bad input, 3 missing dependency, 4 partial render failure.

## Example

`examples/` is self-contained: `sample.tex` compiles to `sample.pdf`, and `sample.md` is the converted result.

```bash
python scripts/check_markdown.py examples/sample.md
node scripts/validate_formulas.js examples/sample.md
```

The sample PDF is built from the repository's own `.tex` file, so no third-party copyright is involved.

## Layout

```
SKILL.md               English skill entry: workflow, hard rules, branches
SKILL.zh.md            Chinese mirror of the same content
references/pipeline.md full commands, field semantics, pitfalls
scripts/
  check_env.py         environment check (poppler / pypdf / node / KaTeX)
  select_math_pages.py flag pages that contain math fonts
  extract_chars.py     character-level font/size/coordinate dump
  render_pages.py      full-page and cropped rendering
  check_markdown.py    Markdown static safety checks (no dependencies)
  validate_formulas.js strict KaTeX validation
  simulate_markdown.js preview simulation that catches red formulas
  pdfmath.py           deterministic CLI: inspect / prepare / crop / check
  pdfmath_lib.py       shared page parsing, scan detection, extraction,
                       single-page rendering
examples/              sample PDF with its source, plus reference output
tests/                 regressions: page parsing, crop naming, false
                       positives, font detection, encrypted PDFs, CLI
```

## Output conventions (every restriction has a reason)

| Convention | Reason |
|---|---|
| No literal vertical bar; use `\lvert ... \rvert` | Previewers read it as a table separator and split the formula across lines |
| No `\tag` | When a previewer splits `$$` into two `$`, `\tag` errors out; number with `\qquad (0.1)` |
| `$$...$$` must stay on one line | A multi-line block turns everything after it into red source |
| Write item numbers as `**1.**` | A bare `1)` on its own line renders as an empty list item, detached from the formula below |
| No TODO / debug text in the output | `check_markdown.py` rejects it |

## Tests

```bash
python -m unittest discover -s tests -v
```

The suite pins several real regressions: `--pages 1,5,9` being treated as a 1–9 range, crops of different regions overwriting each other, ordinary words like `latest` being flagged, Latin Modern / Cambria Math being missed, and encrypted PDFs failing without a message. It also covers CLI workspace generation, candidate-page selection, and a consistency check that the four rules copied into `NEXT_STEPS.md` still exist in `SKILL.md`. CI additionally runs the three validators on `examples/sample.md`.

## Known limitations

- **No `.tex` source means no zero-error guarantee.** Any automatic transcription has an error rate; uncertain spots are marked with `<!-- CHECK: ... -->`.
- `select_math_pages.py` decides by font name. The list covers Computer Modern / AMS, STIX, XITS, Cambria Math, TeX Gyre, Asana, Libertinus and any font whose name contains `Math`; rare unlisted fonts can still be missed, in which case use `--all-pages` or pass `--pages`.
- Table structure is not preserved; text and formulas are transcribed in reading order.
- The scanned path relies on a vision model reading page images, so it is noticeably slower than the text-layer path.

## License

MIT, see [LICENSE](LICENSE).
