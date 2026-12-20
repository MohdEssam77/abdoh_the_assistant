"""Entry point for the built Codoh.exe (see scripts/build_codoh_app.py)."""

import os
import sys

from codoh.cli import main

# Windowed PyInstaller apps have sys.stdout/stderr set to None; avoid library write crashes.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115

args = sys.argv[1:]
if not args and getattr(sys, "frozen", False):
    args = ["run", "--show"]

sys.exit(main(args))
