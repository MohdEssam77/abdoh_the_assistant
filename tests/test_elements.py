"""The things you can click and exactly where they are (ABDOH_EPIC_20.md, story 268): the
list that goes with a picture, #n in ACTION draw, and magnetic ink."""

import queue

from abdoh.claude.screen import Seen
from abdoh.overlay import elements
from abdoh.overlay.elements import Element, Elements, pick
from abdoh.overlay.marks import parse

MONITOR = (-1920, 0, 1920, 1080)
SEEN = Seen(MONITOR, (1568, 882))
RAW = [
    (50000, "Start", (-1408, 1032, -1368, 1080)),
    (50000, "Google Chrome pinned", (-776, 1032, -736, 1080)),
    (50004, "", (-1500, 300, -1000, 340)),  # a field without a name: kept
    (50000, "", (-900, 300, -880, 320)),  # a button without a name: not
    (50033, "Pane", (-1920, 0, 0, 1080)),  # not a kind worth pointing at
    (50000, "Tiny", (-10, 10, -8, 12)),  # too small
    (50000, "Elsewhere", (100, 100, 140, 140)),  # on another monitor
    (50000, "Clock 1:46 AM ‎12/‎18/‎2026", (-160, 1032, -40, 1080)),
]


def test_the_list_keeps_what_you_can_click_on_that_screen():
    found = pick(RAW, MONITOR)
    names = [(e.kind, e.name) for e in found.items]
    assert names == [("field", ""), ("button", "Start"), ("button", "Google Chrome pinned"),
                     ("button", "Clock 1:46 AM 12/18/2026")]  # fmt: skip
    assert [e.number for e in found.items] == [1, 2, 3, 4]


def test_the_note_gives_places_in_the_picture():
    found = pick(RAW, MONITOR)
    note = found.note(SEEN.to_picture)
    assert '#2 button "Start" at ' in note and "#1 field at" in note
    x, y = SEEN.to_picture(-1388, 1056)
    assert f'"Start" at {x},{y}' in note
    assert Elements([]).note(SEEN.to_picture) == ""


def test_draw_with_an_element_number():
    found = pick(RAW, MONITOR)
    (mark,) = parse("box #2 | Start", SEEN.to_screen, found.box, 1920 / 1568)
    assert mark.points == [(-1408, 1032), (-1368, 1080)]


def test_magnetic_ink_snaps_a_near_guess_to_the_element():
    found = pick(RAW, MONITOR)
    gx, gy = SEEN.to_picture(-770, 1040)  # a guess inside Chrome's button, off its middle
    (point,) = parse(f"point {gx},{gy} | Chrome", SEEN.to_screen, found.box, 1.22, found)
    assert point.points == [(-756, 1056)]  # the button's middle
    (circle,) = parse(f"circle {gx},{gy} 5", SEEN.to_screen, found.box, 1.22, found)
    assert circle.points == [(-756, 1056)] and circle.size >= 30
    x0, y0 = SEEN.to_picture(-780, 1030)
    x1, y1 = SEEN.to_picture(-734, 1078)
    (box,) = parse(f"box {x0},{y0},{x1},{y1}", SEEN.to_screen, found.box, 1.22, found)
    assert box.points == [(-776, 1032), (-736, 1080)]  # exactly the button


def test_no_snapping_off_elements_or_onto_big_ones():
    found = Elements([Element(1, "list item", "A whole row", (-1900, 100, -100, 140))])
    (point,) = parse("point 500,100", SEEN.to_screen, found.box, 1.22, found)
    assert point.points == [SEEN.to_screen(500, 100)]  # the row is too wide to snap to
    (box,) = parse("box 10,10,60,60", SEEN.to_screen, found.box, 1.22, found)
    assert box.points == [SEEN.to_screen(10, 10), SEEN.to_screen(60, 60)]


def test_a_slow_read_doesnt_hold_the_picture_up():
    slow = queue.Queue()
    assert elements.collect(slow, MONITOR, deadline=0.01).items == []
    ready = queue.Queue()
    ready.put(RAW)
    assert len(elements.collect(ready, MONITOR).items) == 4
    assert elements.collect(None, MONITOR).items == []


def test_vertical_band_selection_keeps_bottom_tabs_even_with_heavy_top_chrome():
    # 120 toolbar/bookmark buttons at the top (y=20..80) plus bottom Excel sheet tabs (y=980).
    raw = [
        (
            50000,
            f"Bookmark {i}",
            (
                -1900 + (i % 20) * 80,
                20 + (i // 20) * 12,
                -1840 + (i % 20) * 80,
                30 + (i // 20) * 12,
            ),
        )
        for i in range(120)
    ]
    raw.append((50019, "Dezember", (-620, 980, -540, 1010)))
    raw.append((50000, "Add to basket", (-900, 820, -780, 855)))
    found = pick(raw, MONITOR, most=60)
    names = {e.name for e in found.items}
    assert len(found.items) == 60
    assert "Dezember" in names
    assert "Add to basket" in names
