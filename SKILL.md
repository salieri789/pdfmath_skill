---
name: pdf-math-to-markdown
version: 0.2.0
description: Convert math-heavy PDFs (lecture notes, problem sets, papers) into Markdown with LaTeX that renders correctly. Use when the user asks to turn a PDF containing mathematical formulas into text or Markdown, insists that formulas must not be wrong, or wants to check whether formula recognition works before committing. Provides character-level PDF parsing, page-by-page image proofreading, semantic formula transcription, and KaTeX plus Markdown double validation.
---

# PDF Math to Markdown + LaTeX

## Overview

Turn LaTeX-compiled or text-layer PDFs into Markdown with `$...$` / `$$...$$` math. The core judgement: **never linearise a whole page into plain text.** Lost symbols, scrambled reading order and ambiguous sub/superscripts all originate there. Instead, split each page into a text layer and a formula layer, and transcribe formulas from two independent kinds of evidence: character-level data and a rendered image.

## When to use

- The user supplies a PDF containing math and asks for txt / Markdown / LaTeX.
- The user wants a "is formula recognition working" check before deciding whether to convert.
- The user stresses accuracy and requires formulas not to be wrong.

## Hard rules (non-negotiable)

1. **Do not OCR formulas.** General OCR reads `x` as `α`, `∞` as `+8`, `(f′)′(a)` as `(f')(a)`. Consider it only when there is no text layer and the user explicitly accepts the error rate.
2. **Never claim "fully guaranteed" without sufficient verification.** Absence of U+FFFD only proves the text is not mojibake; it does not prove the character mapping is correct. Cross-tool comparison and image proofreading are mandatory.
3. **No literal `|` in the output.** A Markdown previewer treats it as a table separator, splits the formula across lines and shows red source. Use `\lvert x\rvert`, `\left\lvert…\right\rvert`, and `\Big\rvert_x` for evaluation bars. Put a space after `\lvert` when a letter follows, or KaTeX parses it as an unknown command.
4. **No `\tag`, no `\label`.** Previewers often split `$$` into two `$`, raising `\tag works only in display equations`. Number with `\qquad (10.17)`.
5. **A display `$$...$$` must stay on one line.** A multi-line `$$` block makes the previewer treat everything after it as red source. Keep `cases` structure with `\\` and `&`, but flatten the whole block onto one line.
6. **No self-doubt, TODOs or debug text in the deliverable.** Mark uncertainty with `<!-- CHECK: ... -->` instead of silently picking one reading.
7. **Sample first, then scale.** By default pilot on the most formula-dense page and batch-convert only after it checks out. If the user has already asked for the full conversion in one go, batch directly and state which pages the sample covered in the delivery.
8. **Do not transcribe images.** QR codes, figures, stamps and other non-text/non-formula images are neither parsed nor described; write one line such as "(QR code present, see the original PDF)" in the output.
9. **Text layer first for non-scanned PDFs.** When the text layer is trustworthy, transcribe text-only pages with `pdftotext -layout` alone: no rendering, no image inspection. Only pages containing math go through the Plan A 200/400 dpi flow.
10. **Write item numbers as `**1.**`.** A bare `1)` on its own line renders as an empty list item and detaches the number from the formula below it.

## Workflow

### Step 1: Feasibility check (do not skip)

- Run `scripts/check_env.py` first to confirm poppler and pypdf are present; missing dependencies otherwise fail later in confusing ways.
- **Decide whether the PDF is scanned**: `pdfimages -list <pdf>`. Embedded 1-bit jbig2/stencil images, or a font containing `HiddenHorzOCR`, mean it is scanned: the "text layer" is low-quality OCR, unusable, and character coordinates cannot be trusted. Transcribe 100% from images and go straight to the scanned fast path in Step 3, skipping Step 2.
- Not scanned: confirm a text layer exists (`pdftotext -layout <pdf> -`), inspect fonts (`pdffonts`; Type 3 with `uni: no` is a bitmap symbol face that turns into control characters), look for `.tex`/`.typ` sources in the same and parent directories (only with source can you reach zero error), and compare the character sets produced by `pdftotext` and `pypdf`; every difference is a risk point.
- If the text layer is trustworthy (no Type 3 `uni: no`, no control characters, identical character sets from both extractors), take the **text-first fast path (Plan A)**: run `scripts/select_math_pages.py <pdf>` to list pages with math fonts; transcribe text-only pages with `pdftotext -layout` alone, without rendering or looking at images; only math pages proceed to Steps 2 and 3. That script treats every page with a Type 3 font as "needs rendering" (scanned OCR layers and bitmap symbol faces both qualify). If it prints `MATH_PAGES=NONE` while formulas are plainly visible, use `--all-pages` or pass `--pages` explicitly.
- Report the findings to the user, naming which routes are unavailable and why. By default wait for confirmation before converting; if the user has already asked for the conversion explicitly, report and continue.

### Step 2: Collect character-level data (math pages of non-scanned PDFs only)

Run `scripts/extract_chars.py <pdf> --pages <math-pages>`, covering only the pages flagged by `select_math_pages.py`; skip text-only pages. You get the `y`, `x`, font size, font name and text of every fragment.

Fonts are structural clues: `CMR`/`CMTI` are mostly body text, `CMMI`/`CMSY`/`CMEX` are mostly math symbols.
Sub/superscripts are decided by y offset plus reduced font size: in `b_1^x` the subscript and superscript differ by 7.3pt in y and shrink to size 8.
Fractions are decided by numerator and denominator sharing an x centre while separated in y.

### Step 3: Render page images

**Non-scanned (Plan A, text first)**: render only math pages, at 200 dpi:

```bash
scripts/render_pages.py <pdf> --dpi 200 --pages <math-pages> --out tmp
```

Visual proofreading covers only those pages; for anything blurry, crop at 400 dpi with `--crop` coordinates based on 200 dpi:

```bash
scripts/render_pages.py <pdf> --dpi 400 --crop-dpi 200 --crop x,y,w,h --pages <page> --out tmp
```

Text-only pages are neither rendered nor inspected; use the `pdftotext -layout` transcription directly.

**Scanned fast path** (keep 300/500 dpi, minimise vision calls, never re-render a whole page):

1. One 300 dpi pass over full pages: `scripts/render_pages.py <pdf> --dpi 300 --out tmp`
2. One full-page visual transcription; note the coordinates $(x,y,w,h)$ of unreadable formula regions (300 dpi pixel coordinates).
3. Re-render only those regions at high resolution:
   `scripts/render_pages.py <pdf> --dpi 500 --crop x,y,w,h --out tmp`
   `--crop` coordinates default to a 300 dpi basis; the script rescales by the `--crop-dpi`/`--dpi` ratio and writes `crop-*.png` without overwriting full-page images.
4. Confirm the details on the crops, then finish the transcription.

Keep vision calls to one full-page read plus at most two crops; do not re-render a whole page at 500 dpi for a single formula.

### Step 4: Page-by-page proofreading and semantic transcription

- For every rendered page (math pages of non-scanned PDFs; all pages of scanned ones), read the image with a vision tool and transcribe item by item. Text-only pages come straight from `pdftotext -layout`.
- Images capture what plain text always loses: `\stackrel{?}{=}`, the bars over liminf/limsup (`\varliminf`/`\varlimsup`), fraction structure, accents, Type 3 symbols.
- Rules handle structure (`\frac{}{}`, `^{}`, `_{}`, `\lim_{}`); resolve semantic ambiguity (is `h2` a `h^2` or an `h_2`?) from mathematical context.
- Low-resolution full pages often invert subscripts (e.g. $A_i$ and $A_j$ following "produces" and "requires"). Any sub/superscript that changes meaning must be confirmed on a zoomed crop, never guessed from a thumbnail.
- Preserve the original structure: numbering, bullets, piecewise definitions, theorem/proof layout. Reproduce obvious typos in the source faithfully; do not silently correct them.

### Step 5: Static check

Run `scripts/check_markdown.py <file.md>`. It flags literal `|`, `\tag`/`\label`, multi-line `$$`, control characters and leftover debug words. Fix everything it reports.

### Step 6: Formula validation

KaTeX / markdown-it are version-pinned by the repository's root `package.json`; one `npm install` is reused across tasks. Node resolves `node_modules` upward from the script, so `NODE_PATH` is not needed (set `NODE_PATH=<dir>/node_modules` only if the dependencies live elsewhere). Run `scripts/validate_formulas.js <file.md>`.
There must be 0 failures and 0 warnings; fix and re-run until clean. Also run the markdown-it render simulation to confirm no red formula errors.

### Step 7: Delivery

- Clean up only this PDF's own render directory (200/400 dpi for non-scanned, 300/500 dpi for scanned) and its sample images; keep the shared npm dependency directory.
- The "deleting a pile of files" step is expected because intermediates are numerous: at least one full-page image per page plus up to two crops, and early versions even installed `node_modules` into each temp directory. None of them are deliverables; deliver only the `.md`.
- Report page count, formula count, validation results, and any problems fixed along the way.
- Do not promise "zero error"; state which verifications were done and which limitations remain.

## Optional: deterministic CLI

`scripts/pdfmath.py` packages the mechanical half of Steps 1-3 and 5-6 into four subcommands. It never calls a model: `prepare` builds a workspace, and the semantic transcription in Step 4 stays with the agent or the user.

```bash
python scripts/pdfmath.py inspect input.pdf           # mode, math pages, candidate sample page
python scripts/pdfmath.py prepare input.pdf -o work/  # text/, chars/, img/, manifest.json, NEXT_STEPS.md
python scripts/pdfmath.py crop input.pdf --page 3 --region 300,900,800,120 --dpi 400 -o work/
python scripts/pdfmath.py check output.md             # static + KaTeX + preview, CI-friendly exit code
```

`prepare` is idempotent: an unchanged source with unchanged settings reuses existing images, and `--force` re-renders. The candidate sample page in `manifest.json` is a suggestion only; it never blocks the batch and `--sample-page` overrides it. Exit codes: 0 ok, 1 validation issues, 2 bad input, 3 missing dependency, 4 partial render failure.

The individual scripts below remain the reference implementation; the CLI only orchestrates them.

## Scripts

- `scripts/check_env.py` — verify poppler, pypdf, node and the KaTeX packages.
- `scripts/select_math_pages.py` — count fonts per page with pypdf and list pages containing math fonts (Plan A).
- `scripts/extract_chars.py` — dump character-level font/size/coordinate data with pypdf.
- `scripts/render_pages.py` — batch-render pages to PNG with pdftoppm.
- `scripts/check_markdown.py` — output safety checks for Markdown (static analysis, no third-party dependencies).
- `scripts/validate_formulas.js` — strict KaTeX validation of every display/inline formula (needs `npm i katex`).
- `scripts/simulate_markdown.js` — markdown-it render simulation that catches red formula errors (needs `npm i katex markdown-it`).
- `scripts/pdfmath.py` — deterministic CLI: `inspect`, `prepare`, `crop`, `check` (see above).
- `scripts/pdfmath_lib.py` — shared page parsing, scan detection, character extraction and rendering used by the CLI and the standalone scripts.

Full commands, failure cases and tool comparisons live in `references/pipeline.md`.

## About "fully guaranteed"

The only truly zero-error path is an authoritative source (`.tex`). Any automatic recognition or model transcription has an error rate. When the user asks for a guarantee, explain this first, then let them choose: supply the source / accept best effort with explicit `CHECK` markers / retry on a tool or platform with structured parsing. Do not skip that decision and start converting.
