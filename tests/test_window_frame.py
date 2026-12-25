"""The window's title bar has the colour of the page's own frame."""

import re

from abdoh.ui.app import FRAME_DARK, FRAME_LIGHT, WEB_DIR, frame_colour
from abdoh_core.webview_util import colour_ref


def test_the_title_bar_has_the_colour_of_the_pages_frame():
    css = (WEB_DIR / "app.css").read_text(encoding="utf-8")
    light, *dark = re.findall(r"--frame: (#[0-9a-f]{6});", css)
    assert light == FRAME_LIGHT and dark == [FRAME_DARK, FRAME_DARK]  # by Windows, and chosen
    assert (frame_colour("light"), frame_colour("dark")) == (FRAME_LIGHT, FRAME_DARK)


def test_a_colour_the_way_windows_writes_it():
    assert colour_ref("#0b3d2e") == 0x2E3D0B
