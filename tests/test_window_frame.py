"""The window's title bar has the colour of the page's own frame."""

import re

from abdoh.looks import LOOKS, frame_colour
from abdoh.ui.app import WEB_DIR
from abdoh_core.webview_util import colour_ref


def test_the_title_bar_has_the_colour_of_the_pages_frame():
    css = (WEB_DIR / "app.css").read_text(encoding="utf-8")
    light, *dark = re.findall(r"--frame: (#[0-9a-f]{6});", css)
    _, in_dark, in_light = LOOKS["abdoh"]
    assert light == in_light and dark == [in_dark, in_dark]  # by Windows, and chosen
    assert (frame_colour("light"), frame_colour("dark")) == (in_light, in_dark)
    assert frame_colour("dark", "own") == in_dark  # until the page says which


def test_a_colour_the_way_windows_writes_it():
    assert colour_ref("#0b3d2e") == 0x2E3D0B
