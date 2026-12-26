"""Shared frontend scripts and vendored libraries (KaTeX, Mermaid, Viz) for Abdoh and Codoh."""

from __future__ import annotations

from pathlib import Path

SHARED_WEB_DIR = Path(__file__).resolve().parent
SHARED_SCRIPTS = ("markdown.js", "mentions.js", "replies.js", "graph.js", "logos.js", "split.js",
                  "spending.js", "arrange.js", "wakeup.js", "timerange.js", "timepick.js",
                  "themes.js", "kept_page.js", "back.js")  # fmt: skip

__all__ = ["SHARED_SCRIPTS", "SHARED_WEB_DIR"]
