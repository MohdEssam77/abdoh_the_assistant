"""Screen capture and screen-skill parsing (no display, no network)."""

import io

import pytest
from PIL import Image

from abdoh.claude.screen import FrontWindow, ScreenCaptureError, capture_screen, pick_monitor
from abdoh.claude.skills import (
    is_summarize_request,
    is_translate_request,
    parse_target_language,
)


def fake_screenshot(color="white", size=(3200, 1800)):
    return lambda which="active": Image.new("RGB", size, color)


def test_capture_is_a_jpeg_the_size_the_ai_reads():
    """Story 265: 1568 px (Claude's own limit), a JPEG: quicker to make, send and read."""
    data = capture_screen(grab=fake_screenshot())
    img = Image.open(io.BytesIO(data))
    assert img.format == "JPEG"
    assert img.size == (1568, 882)


def test_the_pointer_is_in_the_picture_and_its_place_is_kept():
    from abdoh.claude.screen import last_seen

    def grab(which="active"):
        image = Image.new("RGB", (3840, 2160), "gray")
        image.info["monitor"] = (-3840, 0, 3840, 2160)  # the screen left of the main one
        image.info["pointer"] = (1920, 1080)
        return image

    img = Image.open(io.BytesIO(capture_screen(grab=grab))).convert("L")
    assert img.getpixel((786, 450)) > 200  # the pointer (white), drawn where the mouse is
    assert img.getpixel((700, 450)) < 160  # the grey screen
    seen = last_seen()
    assert seen.size == img.size and seen.monitor == (-3840, 0, 3840, 2160)
    assert seen.to_screen(784, 441) == (-3840 + 1920, 1080)  # the picture's middle
    assert seen.to_picture(-1920, 1080) == (784, 441)


def test_capture_asks_for_the_screen_you_want():
    asked = []

    def grab(which):
        asked.append(which)
        return Image.new("RGB", (100, 100), "white")

    capture_screen(grab=grab)
    capture_screen(grab=grab, which="all")
    assert asked == ["active", "all"]


# The owner's three monitors, as mss lists them (the big one is the primary, at 0,0).
LAPTOP = {"left": -3840, "top": 0, "width": 1920, "height": 1080}
HP = {"left": -1920, "top": 0, "width": 1920, "height": 1080}
WIDE = {"left": 0, "top": 0, "width": 3440, "height": 1440}


def test_the_screen_with_the_window_in_front_is_the_one_you_use():
    monitors = [WIDE, LAPTOP, HP]
    assert pick_monitor(monitors, (-1000, 500)) is HP
    assert pick_monitor(monitors, (-3000, 200)) is LAPTOP
    assert pick_monitor(monitors, (1700, 700)) is WIDE
    assert pick_monitor(monitors, (-1000, 1300)) is HP  # below the HP's bottom edge: nearest
    assert pick_monitor(monitors, None) is WIDE  # no window: the primary


def test_a_window_knows_its_middle():
    assert FrontWindow("Inbox", "chrome", (-1920, 0, 0, 1080)).center == (-960, 540)
    assert FrontWindow().center is None


def test_small_screens_are_not_enlarged():
    img = Image.open(io.BytesIO(capture_screen(grab=fake_screenshot(size=(800, 600)))))
    assert img.size == (800, 600)


def test_black_capture_is_reported():
    with pytest.raises(ScreenCaptureError, match="black"):
        capture_screen(grab=fake_screenshot("black"))


def test_capture_failure_is_reported():
    def broken(which):
        raise OSError("no display")

    with pytest.raises(ScreenCaptureError, match="couldn't capture"):
        capture_screen(grab=broken)


@pytest.mark.parametrize(
    "request_text, target",
    [
        ("translate my screen to arabic", "Arabic"),
        ("translate whats on my screen into french", "French"),
        ("translate whats on my screen", None),
        ("translate my screen", None),
    ],
)
def test_parse_target_language(request_text, target):
    assert parse_target_language(request_text) == target


def test_screen_skill_keywords():
    assert is_translate_request({"translate", "my", "screen"})
    assert not is_translate_request({"translate", "hello"})
    assert is_summarize_request({"summarise", "the", "screen"})
    assert not is_summarize_request({"summarize", "this", "article"})


def test_wants_screen_detects_explicit_look_draw_and_recent_followups():
    from abdoh.claude.skills import wants_screen

    # Explicit screen/page/draw requests attach on Turn 1.
    assert wants_screen("point at me what should i do in this page to merge the pull request")
    assert wants_screen("what is on my screen right now")
    assert wants_screen("look at my screen and tell me the error")
    assert wants_screen("draw an arrow to the merge button", can_draw=True)
    assert wants_screen("circle the submit button", can_draw=True)
    assert wants_screen("show me where to click to export", can_draw=True)

    # Recent-look follow-ups attach on Turn 1 only when recent_screen=True.
    assert not wants_screen("okay im already down can you check it now", recent_screen=False)
    assert wants_screen("okay im already down can you check it now", recent_screen=True)
    assert wants_screen("how about now", recent_screen=True)

    # Watch-mode setup, AI picture drawing, and normal questions stay text-only.
    assert not wants_screen("look at my screen while i shop and suggest better options")
    assert not wants_screen("watch my screen while i fill this form")
    assert not wants_screen("draw a picture of a cool coffee mug")
    assert not wants_screen("what does this error mean")
    assert not wants_screen("what is the capital of japan")
