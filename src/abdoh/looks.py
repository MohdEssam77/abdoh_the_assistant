"""Abdoh's looks, as far as the app itself needs them: their names (for the voice) and the colour
of each one's frame (for the title bar). The colours are worked out by the page, in
abdoh_core/web/looks.js; a test compares the two.

A look is the place "look" of the layout (layout.json): options `colours` (a look, or "own"),
`own` ("#3a6cf0"), `corners` and `text`.
"""

from __future__ import annotations

import re
from pathlib import Path

from abdoh_core.layout import LayoutStore
from abdoh_core.webview_util import is_dark_theme

PLACE = "look"
OWN = "own"
USUAL = "abdoh"
# id -> (what it's called, its frame in dark, in light)
LOOKS = {
    "abdoh": ("Abdoh", "#0b2e23", "#0b3d2e"),
    "ocean": ("Ocean", "#142840", "#193555"),
    "twilight": ("Twilight", "#2a203f", "#372b54"),
    "raspberry": ("Raspberry", "#3a1d23", "#4d252f"),
    "ember": ("Ember", "#382014", "#4b2a1b"),
    "honey": ("Honey", "#30250e", "#403110"),
    "graphite": ("Graphite", "#25272b", "#313439"),
}
CORNERS = (("square", "Square"), ("soft", "Soft"), ("round", "Round"))
TEXT = (("small", "Small"), ("normal", "Normal"), ("large", "Large"), ("larger", "Larger"))
COLOUR = re.compile(r"#[0-9a-fA-F]{6}")


def frame_colour(theme: str, look: str = USUAL) -> str:
    """The frame around the page: the title bar and the window while the page loads. Your own
    colour's frame is only known to the page, which tells the window (AppApi.frame_colour)."""
    _, dark, light = LOOKS.get(look, LOOKS[USUAL])
    return dark if is_dark_theme(theme) else light


def worn(app_dir: Path) -> dict:
    """The look's options as they are now; {}: Abdoh's own."""
    options = LayoutStore.of(app_dir).place(PLACE).get("options", {})
    return {k: v for k, v in options.items() if isinstance(v, str)}
