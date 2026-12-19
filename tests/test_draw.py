"""Drawing on the screen the AI sees (ABDOH_EPIC_20.md, story 267): the ACTION draw lines, the
router letting the AI draw only after a look, and the daemon putting marks on that screen."""

import time

import pytest
from test_watch import make_daemon, make_router

from abdoh.claude import screen
from abdoh.claude.brain import system_prompt
from abdoh.claude.screen import Seen
from abdoh.config import Config
from abdoh.overlay import Overlay
from abdoh.overlay.ink import COLORS
from abdoh.overlay.marks import DrawError, parse

# The picture was 1568 x 882 of a 3840 x 2160 screen left of the main one.
SEEN = Seen((-3840, 0, 3840, 2160), (1568, 882))
SCALE = 3840 / 1568


def draw(line, elements=None):
    return parse(line, SEEN.to_screen, (elements or {}).get, SCALE)


def test_a_point_lands_on_the_screen_where_it_was_in_the_picture():
    (mark,) = draw("point 784,441 | Click Save")
    assert mark.kind == "point" and mark.label == "Click Save"
    assert mark.points == [(-3840 + 1920, 1080)]
    assert mark.color == COLORS["ink"]


@pytest.mark.parametrize(
    "line, kind, count",
    [
        ("circle 100,100 20 | This one", "circle", 1),
        ("box 10,10,200,80 | Results", "box", 2),
        ("box (10, 10) (200, 80)", "box", 2),
        ("arrow 300,700 812,440 | Drag it", "arrow", 2),
        ("underline 200,510 640,510", "underline", 2),
        ("highlight 200,490,640,520 | Read this", "highlight", 2),
        ("step 2 812,440 | Then this", "step", 1),
        ("text 900,120 | A short note", "text", 1),
        ("path 10,10 40,30 80,20 120,60", "path", 4),
        ("rectangle 10,10,200,80", "box", 2),
        ("ring 100,100", "circle", 1),
    ],
)
def test_every_shape(line, kind, count):
    (mark,) = draw(line)
    assert mark.kind == kind and len(mark.points) == count


def test_a_circle_radius_is_in_the_screens_pixels():
    (mark,) = draw("circle 100,100 20")
    assert mark.size == pytest.approx(20 * SCALE)


def test_a_step_keeps_its_number():
    assert draw("step 3 100,100 | Third")[0].step == "3"
    assert draw("step 100,100")[0].step == "1"


def test_a_colour_word_first():
    assert draw("amber circle 100,100 | Careful")[0].color == COLORS["amber"]
    assert draw("red box 1,1,50,50")[0].color == COLORS["red"]


def test_elements_are_their_exact_boxes():
    elements = {12: (-3000, 200, -2800, 240)}
    (point,) = draw("point #12 | Save", elements)
    assert point.points == [(-2900, 220)]
    (box,) = draw("box #12", elements)
    assert box.points == [(-3000, 200), (-2800, 240)]
    (circle,) = draw("circle #12", elements)
    assert circle.points == [(-2900, 220)] and circle.size > 100
    (step,) = draw("step 2 #12 | Next", elements)
    assert step.step == "2" and step.points == [(-2900, 220)]
    with pytest.raises(DrawError):
        draw("point #99", elements)


def test_clear_and_nonsense():
    assert draw("clear") is None
    for line in ("", "sparkles 1,1", "box 10,10", "amber"):
        with pytest.raises(DrawError):
            draw(line)


# ----- the router -----


def test_the_ai_draws_after_looking(tmp_path, monkeypatch):
    router, brain, shots, _ = make_router(
        tmp_path,
        "ACTION look: the settings",
        "ACTION draw: point 100,200 | Click here\nACTION draw: circle 300,300 | And this\n"
        "Click the gear first.",
    )
    drawn, looked = [], []
    router.on_draw = lambda arg, first: drawn.append((arg, first))
    router.on_looked = lambda: looked.append(True)
    router.picture_note = lambda: "\n(The picture is 1568 x 882 pixels.)"
    reply = " ".join(router.handle("where do I change the language?"))
    assert reply == "Click the gear first."
    assert drawn == [("point 100,200 | Click here", True), ("circle 300,300 | And this", False)]
    assert looked == [True] and shots
    assert "1568 x 882" in brain.asked[1][0]  # the picture's size went with it


def test_no_drawing_without_a_picture(tmp_path, monkeypatch):
    monkeypatch.setattr(screen, "_seen", None)
    router, _, _, _ = make_router(tmp_path, "ACTION draw: point 1,1 | Here\nHello.")
    drawn = []
    router.on_draw = lambda arg, first: drawn.append(arg)
    assert " ".join(router.handle("hi there")) == "Hello."
    assert drawn == []


def test_no_drawing_when_it_is_off(tmp_path):
    router, _, _, _ = make_router(
        tmp_path, "ACTION look: it", "ACTION draw: point 1,1 | Here\nThere."
    )
    router.cfg.draw_on_screen = False
    drawn = []
    router.on_draw = lambda arg, first: drawn.append(arg)
    " ".join(router.handle("what's this button?"))
    assert drawn == []
    assert "ACTION draw" not in system_prompt(router.cfg)


def test_the_instructions_teach_drawing():
    cfg = Config()
    text = system_prompt(cfg)
    assert "ACTION draw: point X,Y" in text and "#12" in text
    cfg.claude.allow_screen = False
    assert "ACTION draw" not in system_prompt(cfg)


def test_a_watch_frame_can_draw(tmp_path):
    router, _, _, _ = make_router(
        tmp_path,
        "ACTION watch: setting up the router\nOk.",
        "ACTION draw: point 50,60 | Not this one\nThat's the guest network, take the other.",
    )
    drawn = []
    router.on_draw = lambda arg, first: drawn.append((arg, first))
    " ".join(router.handle("watch me set this up"))
    said = " ".join(router.watch_frame(b"JPG", "Router", "chrome"))
    assert said == "That's the guest network, take the other."
    assert drawn == [("point 50,60 | Not this one", True)]


# ----- the daemon -----


def test_the_daemon_puts_marks_on_the_screen_it_saw(tmp_path, monkeypatch):
    daemon, router, _, _ = make_daemon(tmp_path)
    monkeypatch.setattr(screen, "_seen", SEEN)
    monkeypatch.setattr(screen, "mouse_point", lambda: (-100, 900))
    daemon.cfg.ink_color = "violet"
    daemon.cfg.ink_seconds = 9
    overlay = daemon._ink = Overlay(threaded=False)  # the test runs its frames
    daemon._draw_on_screen("point 784,441 | Here", True)
    daemon._draw_on_screen("amber box 10,10,100,50 | And here", False)
    overlay.tick()
    point, box = overlay.marks()
    assert point.color == COLORS["violet"] and box.color == COLORS["amber"]
    assert point.life == 9 and point.start is not None
    daemon._draw_on_screen("clear", True)
    overlay.tick()
    assert overlay.marks() == []
    overlay.close()


def test_the_picture_note_says_its_size(tmp_path, monkeypatch):
    daemon, _, _, _ = make_daemon(tmp_path)
    monkeypatch.setattr(screen, "_seen", SEEN)
    assert "1568 x 882" in daemon._picture_note()
    daemon.cfg.draw_on_screen = False
    assert "1568 x 882" in daemon._picture_note()  # the mouse and keyboard need it too
    daemon.cfg.claude.allow_control = False
    assert daemon._picture_note() == ""


def test_gemini_uses_native_normalized_0_to_1000_coordinates(tmp_path, monkeypatch):
    from abdoh.control import Controller
    from abdoh.control.hands import FakeHands

    daemon, _, _, _ = make_daemon(tmp_path)
    overlay = daemon._ink = Overlay(threaded=False)

    class GeminiStub:
        def ai(self):
            return "Gemini"

    daemon.router.brain = GeminiStub()
    mon = (0, 0, 1920, 1080)
    seen = Seen(mon, (1568, 882))
    monkeypatch.setattr(screen, "_seen", seen)

    note = daemon._picture_note()
    assert "normalized 0 to 1000" in note
    assert "1568 x 882" not in note

    # Exact Amazon box from live log: 500,305,645,870 maps cleanly onto 50%..64.5% x 30.5%..87%.
    daemon._draw_on_screen("box 500,305,645,870 | 8.39€", True)
    overlay.tick()
    (box,) = overlay.marks()
    assert box.points == [(960, 329), (1238, 940)]

    # Exact Excel Dezember click: 688,920 maps cleanly onto 68.8% x 92.0% of the monitor.
    hands = FakeHands()
    daemon._hands = Controller(hands=hands, sleep=lambda _: None)
    daemon._hands.start()
    outcome = daemon._control_step("click 688,920 | Dezember tab", True)
    assert outcome.kind == "done"
    assert hands.done == [("click", 1321, 994, "left", 1)]
    overlay.close()


# ----- teaching step by step (story 270) -----


def test_a_click_on_a_mark_tells_the_watch(tmp_path):
    router, brain, _, _ = make_router(
        tmp_path,
        "ACTION watch: making a folder\nOk.",
        "ACTION draw: point 9,9 | Name it\nNow name it.",
    )
    router.on_draw = lambda arg, first: None
    " ".join(router.handle("teach me to make a folder"))
    router.watch.clicked("New folder")
    said = " ".join(router.watch_frame(b"JPG", "Files", "explorer"))
    assert said == "Now name it."
    assert 'They just clicked where you marked ("New folder")' in brain.asked[-1][0]
    assert router.watch.take_clicked() == ""  # told once


def test_after_a_look_a_click_shows_the_next_step(tmp_path):
    router, brain, _, _ = make_router(
        tmp_path, "ACTION draw: point 40,50 | Then Save\nNow click Save."
    )
    drawn = []
    router.on_draw = lambda arg, first: drawn.append((arg, first))
    said = " ".join(router.step_done(b"JPG", "File menu", "Notepad", "notepad"))
    assert said == "Now click Save."
    prompt, image = brain.asked[-1]
    assert '("File menu")' in prompt and "Notepad" in prompt and image == b"JPG"
    assert drawn == [("point 40,50 | Then Save", True)]  # the new step replaces the last


def test_the_daemon_moves_on_when_you_click_a_mark(tmp_path, monkeypatch):
    from abdoh.overlay.ink import Mark

    daemon, router, speaker, _ = make_daemon(tmp_path, "Now click Save.")
    steps = []
    monkeypatch.setattr(daemon, "_next_step", lambda label: steps.append(label))
    daemon._mark_done(Mark("point", [(1, 1)], "File"))
    daemon._mark_done(Mark("step", [(1, 1)], "", step=2))
    deadline = time.monotonic() + 2
    while len(steps) < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert sorted(steps) == ["File", "step 2"]


def test_the_next_step_is_spoken(tmp_path, monkeypatch):
    from abdoh import watch as watching

    daemon, router, speaker, _ = make_daemon(tmp_path, "Now click Save.")
    monkeypatch.setattr(watching, "wait_still", lambda: True)
    monkeypatch.setattr(screen, "capture_screen", lambda: b"JPG")
    daemon._next_step("File")
    assert speaker.said[-1] == "Now click Save."


def test_escape_twice_stops_the_watch(tmp_path):
    daemon, router, _, _ = make_daemon(tmp_path, "ACTION watch: the form\nOk.")
    daemon.handle_text("watch me fill this in")
    assert router.watching
    daemon._marks_cleared()
    assert not router.watching


def test_waiting_for_the_screen_to_settle():
    import numpy as np

    from abdoh.watch import wait_still

    now = [0.0]
    frames = iter([0, 50, 100, 100, 100, 100, 100, 100])

    def sketch():
        return np.full((36, 64), next(frames), np.float32)

    def sleep(seconds):
        now[0] += seconds

    assert wait_still(3.0, sketch, lambda: now[0], sleep) is True
    assert 0.6 < now[0] < 1.2  # still for SETTLE seconds after the last change
    assert wait_still(1.0, lambda: None, lambda: now[0], sleep) is False


# ----- Settings: Show me (story 271) -----


def test_show_me_draws_on_the_screen_in_use(tmp_path, monkeypatch):
    from abdoh.overlay.ink import Mark

    daemon, _, _, _ = make_daemon(tmp_path)
    monkeypatch.setattr(screen, "grab_place", lambda: (-1920, 0, 1920, 1080))
    monkeypatch.setattr(screen, "mouse_point", lambda: (-100, 900))
    daemon.cfg.ink_color = "amber"
    overlay = daemon._ink = Overlay(threaded=False)
    assert daemon.show_drawing() is True
    overlay.tick()
    marks = overlay.marks()
    assert {m.kind for m in marks} >= {"text", "circle", "arrow", "point", "step"}
    assert all(-1920 <= x < 0 and 0 <= y < 1080 for m in marks for x, y in m.points)
    assert COLORS["amber"] in {m.color for m in marks}
    steps = []
    daemon._next_step = steps.append
    daemon._mark_done(next(m for m in marks if m.kind == "point"))
    daemon._mark_done(Mark("point", [(1, 1)], "A lesson's"))
    time.sleep(0.05)
    assert steps == ["A lesson's"]  # a click on the demo isn't a lesson's step
    overlay.close()
