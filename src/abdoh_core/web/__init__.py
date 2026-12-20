"""Shared frontend scripts and vendored libraries (KaTeX, Mermaid, Viz) for Abdoh and Codoh."""

from __future__ import annotations

from pathlib import Path

SHARED_WEB_DIR = Path(__file__).resolve().parent
SHARED_SCRIPTS = ("markdown.js", "mentions.js", "graph.js", "logos.js", "split.js", "themes.js")

__all__ = ["SHARED_SCRIPTS", "SHARED_WEB_DIR"]
