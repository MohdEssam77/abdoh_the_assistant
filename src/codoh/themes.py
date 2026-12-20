"""Codoh's colour themes: which there are, and what the window's frame needs of each.

The colours themselves are in abdoh_core/web/themes.js, used by the window and the phone app.
"""

from __future__ import annotations

from abdoh_core.webview_util import is_dark_theme

SYSTEM = "system"  # follows Windows: Indigo Day or Indigo Night

# id -> (is it dark, its background: the window's colour while the page loads)
THEMES: dict[str, tuple[bool, str]] = {
    "dark": (True, "#0f1117"),
    "abdoh-dark": (True, "#0c1311"),
    "neon": (True, "#170f2e"),
    "ocean": (True, "#061923"),
    "ember": (True, "#1b110d"),
    "light": (False, "#f4f5f8"),
    "abdoh-light": (False, "#eef6f2"),
    "blossom": (False, "#fdf0f5"),
    "citrus": (False, "#fdf6e3"),
    "lagoon": (False, "#e8f6f8"),
}
NAMES = (SYSTEM, *THEMES)


def is_dark(theme: str) -> bool:
    """Whether the window's title bar should be dark."""
    return THEMES[theme][0] if theme in THEMES else is_dark_theme(SYSTEM)


def background(theme: str) -> str:
    if theme not in THEMES:
        theme = "dark" if is_dark(theme) else "light"
    return THEMES[theme][1]
