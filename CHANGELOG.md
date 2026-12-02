# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [0.2.0] - 2026-12-02

Level-one CLI: deterministic preprocessing and validation, no model calls.

### Added

- `scripts/pdfmath.py` with four subcommands: `inspect` (route, math pages and
  a candidate sample page), `prepare` (workspace with `text/`, `chars/`,
  `img/`, `manifest.json` and `NEXT_STEPS.md`), `crop` (region zoom) and
  `check` (static, KaTeX and preview validation with CI-friendly exit codes).
- `scripts/pdfmath_lib.py`: page parsing, scan detection, character extraction
  and single-page rendering shared by the CLI and the standalone scripts.
- `NEXT_STEPS.md` handoff generated per workspace. It copies the four rules
  that most often break rendering and points back to `SKILL.md` for the rest;
  a test verifies the anchors stay present in both documents.
- Candidate sample page in `manifest.json`: the densest math page in text
  mode, always a suggestion, overridable with `--sample-page`, and absent for
  scanned PDFs where density cannot be measured.
- Tests for CLI inspect/prepare/crop/check, candidate selection and the
  rule-copy consistency check (25 tests total).

### Changed

- `select_math_pages.py`, `extract_chars.py` and `render_pages.py` import the
  shared library; their flags and output are unchanged.
- `SKILL.md` hard rules gained item 10 (write item numbers as `**1.**`),
  matching `check_markdown.py` and the README output conventions.

## [0.1.0] - 2026-12-02

First public release.

### Added

- `SKILL.md` workflow: feasibility check, text-layer-first fast path, scanned
  fallback, page-by-page visual proofreading, static checks and KaTeX
  validation.
- `scripts/check_env.py`: one-shot environment check for Python, pypdf, the
  five poppler tools, Node and the KaTeX packages.
- `scripts/select_math_pages.py`, `extract_chars.py`, `render_pages.py`,
  `check_markdown.py`, `validate_formulas.js`, `simulate_markdown.js`.
- `references/pipeline.md`: command reference, character-field semantics and a
  list of real pitfalls.
- `examples/`: self-contained `sample.tex` / `sample.pdf` / `sample.md`.
- `tests/`: regression tests for page-list parsing, crop naming and checker
  false positives.
- CI workflow running the tests plus the three validators on the example.

### Changed

- The feasibility report no longer blocks on user confirmation: if the user has
  already asked for the full conversion, the agent reports its findings and
  continues. Sample-first behaviour remains the default otherwise.
- Documentation is free of private corpora references and vendor-specific
  terminology, so the workflow can be followed with only the files in this
  repository.
- `select_math_pages.py` recognises far more math faces: Computer Modern /
  AMS, STIX, XITS, Cambria Math, TeX Gyre, Asana, Libertinus and any font whose
  name contains `Math`. Previously only pdfTeX-era names matched, so Latin
  Modern, Cambria Math and XITS PDFs were classified as text-only and their
  formulas were skipped. `--all-pages` is available as an escape hatch for
  fonts that are still unknown.
- That script now states explicitly that every Type 3 font counts as
  "needs rendering" (scanned OCR layers and bitmap symbol faces), matching the
  wording in the docs instead of contradicting it.
- Validation instructions no longer assume `/tmp/mdcheck`. Dependencies come
  from the repository's `package.json`, and Node resolves `node_modules`
  upward from the script, so `NODE_PATH` is not needed.
- Documentation is English-primary: `SKILL.md` and `README.md` are English,
  with full Chinese mirrors in `SKILL.zh.md` and `README.zh-CN.md`.
  `references/pipeline.md` keeps Chinese prose but gains bilingual headings.

### Fixed

- `render_pages.py`: `--pages 1,5,9` used to be passed to pdftoppm as
  `-f 1 -l 9` and rendered every page in between. Comma lists, ranges and
  mixed specs are now parsed into contiguous runs, with out-of-range pages
  reported and skipped instead of aborting the whole render.
- `render_pages.py`: crops of two different regions both wrote `crop-N.png`
  and overwrote each other. Output names now include the crop rectangle and
  dpi (`crop-<x>_<y>_<w>_<h>-<dpi>dpi-<page>.png`), and `--prefix` allows a
  custom name.
- `check_markdown.py`: the leftover-commentary check matched `test` as a
  substring, so ordinary prose such as "latest", "greatest" or "protest" was
  reported. Matching is now whole-word (`Wait`, `TODO`, `FIXME`) plus
  unambiguous phrases; `test` was dropped because "ratio test" is legitimate
  mathematical prose.
- All Python scripts force UTF-8 on stdout. On Windows consoles with a legacy
  code page, dumping math symbols raised `UnicodeEncodeError`.
- `references/pipeline.md`: replaced a machine-specific script path with
  `./scripts`.
- `select_math_pages.py` and `extract_chars.py` now reject password-protected
  PDFs with an actionable message instead of a raw pypdf traceback.
