#!/usr/bin/env python3
"""Static safety checks for Markdown+LaTeX output. No third-party dependencies."""
import argparse
import re
import sys

# Windows consoles default to a legacy code page; a reported line can contain
# math symbols that the code page cannot encode.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# Phrases are matched as plain substrings: they are unambiguous leftovers.
BAD_PHRASES = ["will divide", "我写错"]
# Whole words only: substring matching flagged "latest", "greatest", "protest".
# "test" is deliberately absent -- it is legitimate math prose ("ratio test",
# "comparison test"), so any automatic match would be a false positive.
BAD_WORDS = re.compile(r"\b(?:Wait|TODO|FIXME)\b")


def check(path):
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    lines = text.splitlines()
    issues = []

    for i, line in enumerate(lines, 1):
        if "|" in line:
            issues.append(f"line {i}: literal '|' (use \\lvert / \\rvert): {line[:120]}")
        if re.search(r"\\(tag|label)\b", line):
            issues.append(f"line {i}: display-only command \\tag/\\label: {line[:120]}")
        for phrase in BAD_PHRASES:
            if phrase in line:
                issues.append(f"line {i}: leftover commentary '{phrase}': {line[:120]}")
        match = BAD_WORDS.search(line)
        if match:
            issues.append(
                f"line {i}: leftover commentary '{match.group(0)}': {line[:120]}")
        # A question number on its OWN line (e.g. bare "1)") becomes an empty
        # <ol><li>, detaching the number from the formula on the next line.
        # "1. Content..." on one line is a normal list and is fine.
        if re.match(r"^\s*\d+\)\s*$", line):
            issues.append(
                f"line {i}: bare question number on its own line (use **1)**): {line[:120]}")

    # A display math block must start and end on the same line.
    open_line = None
    for i, line in enumerate(lines, 1):
        n = line.count("$$")
        if open_line is None:
            if n % 2 == 1:
                open_line = i
        else:
            if n % 2 == 1:
                issues.append(f"lines {open_line}-{i}: multi-line $$ block (flatten it)")
                open_line = None
    if open_line is not None:
        issues.append(f"line {open_line}: unclosed $$")

    for i, line in enumerate(lines, 1):
        ctrl = [c for c in line if ord(c) < 32 and c not in "\n\t\r\f"]
        if ctrl:
            codes = sorted({f"U+{ord(c):04X}" for c in ctrl})
            issues.append(f"line {i}: control characters {codes}: {line[:120]}")

    return issues


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    args = ap.parse_args()
    total = 0
    for path in args.files:
        issues = check(path)
        total += len(issues)
        print(f"{path}: {len(issues)} issue(s)")
        for issue in issues:
            print("  " + issue)
    sys.exit(1 if total else 0)


if __name__ == "__main__":
    main()
