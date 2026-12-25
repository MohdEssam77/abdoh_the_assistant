"""Codoh's colour themes: which there are, and what the window's frame needs of each.

The colours themselves are in abdoh_core/web/themes.js, used by the window and the phone app.
The ones the user makes are in codoh/custom_themes.py.
"""

from __future__ import annotations

from abdoh_core.webview_util import is_dark_theme
from codoh import custom_themes

SYSTEM = "system"  # follows Windows: Indigo Day or Indigo Night

# id -> (is it dark, its background: the window's colour while the page loads)
THEMES: dict[str, tuple[bool, str]] = {
    "dark": (True, "#100f1c"),
    "abdoh-dark": (True, "#0a1512"),
    "neon": (True, "#170f2e"),
    "ocean": (True, "#061923"),
    "ember": (True, "#1b110d"),
    "light": (False, "#f8f7fe"),
    "abdoh-light": (False, "#f5faf7"),
    "blossom": (False, "#fdf0f5"),
    "citrus": (False, "#fdf6e3"),
    "lagoon": (False, "#e8f6f8"),
}
NAMES = (SYSTEM, *THEMES)

# Its accent: the frame around the panes has a little of it
ACCENTS = {
    "dark": "#8f80ff",
    "abdoh-dark": "#3fe0a5",
    "neon": "#ff6ec7",
    "ocean": "#22d3ee",
    "ember": "#ff8f4d",
    "light": "#5a3df0",
    "abdoh-light": "#0a8560",
    "blossom": "#c2256b",
    "citrus": "#b4470c",
    "lagoon": "#0b7285",
}


def _custom(theme: str, app_dir) -> dict | None:
    if app_dir is None or not custom_themes.is_custom(theme):
        return None
    return custom_themes.load(app_dir, theme)


def is_dark(theme: str, app_dir=None) -> bool:
    """Whether the window's title bar should be dark."""
    custom = _custom(theme, app_dir)
    if custom is not None:
        return custom["dark"]
    return THEMES[theme][0] if theme in THEMES else is_dark_theme(SYSTEM)


def background(theme: str, app_dir=None) -> str:
    custom = _custom(theme, app_dir)
    if custom is not None:
        return custom["bg"][:7]
    if theme not in THEMES:
        theme = "dark" if is_dark(theme) else "light"
    return THEMES[theme][1]


def _mix(one: str, two: str, part: float) -> str:
    """``part`` of the first colour, the rest of the second (CSS's color-mix in srgb)."""
    pairs = [(int(one[i : i + 2], 16), int(two[i : i + 2], 16)) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(a * part + b * (1 - part)):02x}" for a, b in pairs)


def frame(theme: str, app_dir=None) -> str:
    """The colour around the panes (--frame in ui/web/app.css): the window's title bar has it."""
    custom = _custom(theme, app_dir)
    if custom is not None:
        dark, accent = custom["dark"], custom["accent"][:7]
    else:
        if theme not in THEMES:
            theme = "dark" if is_dark(theme) else "light"
        dark, accent = THEMES[theme][0], ACCENTS[theme]
    back = background(theme, app_dir)
    return _mix(accent, _mix(back, "#000000", 0.7), 0.18) if dark else _mix(accent, back, 0.1)
