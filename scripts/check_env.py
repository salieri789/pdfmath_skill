#!/usr/bin/env python3
"""Check that everything the skill needs is installed.

    python scripts/check_env.py

Exits non-zero when a required piece is missing (poppler, pypdf). Node and the
KaTeX packages are reported as optional: without them you can still convert,
but the formula validation step cannot run.
"""
import importlib.util
import os
import shutil
import subprocess
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

POPPLER_TOOLS = ("pdftotext", "pdftoppm", "pdffonts", "pdfimages", "pdfinfo")
NODE_PACKAGES = ("katex", "markdown-it")


def report(label, detail=""):
    print(f"[ok]   {label:<10} {detail}".rstrip())


def problem(label, hint):
    print(f"[miss] {label:<10} {hint}".rstrip())


def main():
    failures = []

    version = sys.version_info
    if version >= (3, 8):
        report("python", f"{version.major}.{version.minor}.{version.micro}")
    else:
        problem("python", f"found {version.major}.{version.minor}; 3.8+ required")
        failures.append("python")

    if importlib.util.find_spec("pypdf") is not None:
        import pypdf
        report("pypdf", getattr(pypdf, "__version__", "installed"))
    else:
        problem("pypdf", "pip install -r requirements.txt")
        failures.append("pypdf")

    for tool in POPPLER_TOOLS:
        path = shutil.which(tool)
        if path:
            report(tool, path)
        else:
            problem(tool, "install poppler-utils (apt / brew / scoop)")
            failures.append(tool)

    node = shutil.which("node")
    if not node:
        problem("node", "optional: install Node 18+ to validate formulas")
    else:
        probe = subprocess.run([node, "--version"], capture_output=True, text=True)
        report("node", probe.stdout.strip())
        repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for pkg in NODE_PACKAGES:
            probe = subprocess.run(
                [node, "-e", f"console.log(require('{pkg}/package.json').version)"],
                cwd=repo, capture_output=True, text=True)
            if probe.returncode == 0:
                report(pkg, probe.stdout.strip())
            else:
                problem(pkg, "optional: npm install")

    print()
    if failures:
        print("missing required component(s): " + ", ".join(failures))
        return 1
    print("environment ready")
    return 0


if __name__ == "__main__":
    sys.exit(main())
