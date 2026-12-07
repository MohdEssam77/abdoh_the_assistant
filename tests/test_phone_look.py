""" "Abdoh, look" (ABDOH_EPIC_13.md, story 180): a Shortcut on Back Tap sends a screenshot of
the phone and a question to /api/look, and says the whole answer. No phone, no Shortcut: its
requests are made here."""

import io
import json
import threading
import time

from test_phone import make_app, paired
from test_phone_siri import answer_turns, form

from abdoh.commands.registry import CommandRegistry
from abdoh.config import Config
from abdoh.phone.server import SHORTCUT_GONE, SHORTCUT_ROUTES
from abdoh.router import CAMERA_NOTE, SCREEN_NOTE, Router

PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 40


def look_app(tmp_path):
    folder = tmp_path / "phone_camera"
    bus, hub, phones, app = make_app(tmp_path, camera_to=lambda: folder)
    key = paired(app, phones)
    shortcut = app.handle("POST", "/api/shortcut", {"authorization": f"Bearer {key}"}, b"")
    return bus, hub, app, json.loads(shortcut.body)["key"], folder


def look(app, key, parts):
    body = form("b0und", parts)
    headers = {"authorization": f"Bearer {key}",
               "content-type": "multipart/form-data; boundary=b0und"}  # fmt: skip
    response = app.look(headers, io.BytesIO(body), len(body))
    return response, json.loads(response.body)


def test_a_screenshot_and_a_question_get_the_whole_answer(tmp_path):
    bus, hub, app, shortcut, folder = look_app(tmp_path)
    stop = threading.Event()
    replied = answer_turns(bus, hub, ["The cheaper one is the 500 g pack."], stop)
    try:
        parts = [("screen", PNG, "Screenshot.png"), ("question", "which one is cheaper?", None)]
        response, data = look(app, shortcut, parts)
    finally:
        stop.set()
    assert response.status == 200 and data == {
        "ok": True,
        "text": "The cheaper one is the 500 g pack.",
    }
    request = replied[0]
    assert request["text"] == "which one is cheaper?" and request["screen"] is True
    kept = list(folder.glob("screen-*.png"))
    assert request["camera"] == str(kept[0]) and kept[0].read_bytes() == PNG
    assert not list(folder.glob("*.form")) and len(list(folder.iterdir())) == 1


def test_no_question_asks_about_the_screen(tmp_path):
    bus, hub, app, shortcut, folder = look_app(tmp_path)
    stop = threading.Event()
    replied = answer_turns(bus, hub, ["A form for your address."], stop)
    try:
        look(
            app, shortcut, [("screen", PNG, "Screenshot.png"), ("question", "Dictated Text", None)]
        )
    finally:
        stop.set()
    assert replied[0]["text"] == "What's on my screen? Help me with it."


def test_no_screenshot_or_no_key_is_said(tmp_path):
    bus, hub, app, shortcut, folder = look_app(tmp_path)
    response, data = look(
        app, shortcut, [("screen", b"not a picture", "x.txt"), ("question", "hi", None)]
    )
    assert response.status == 400 and "No screenshot came" in data["text"]
    assert list(folder.iterdir()) == [] and bus.next_request(0) is None
    response, data = look(app, "wrong-key", [("screen", PNG, "Screenshot.png")])
    assert response.status == 401 and data["text"] == SHORTCUT_GONE


def test_the_shortcuts_key_may_look(tmp_path):
    assert "/api/look" in SHORTCUT_ROUTES
    bus, hub, app, shortcut, folder = look_app(tmp_path)
    response = app.handle("POST", "/api/look", {"authorization": f"Bearer {shortcut}"}, b"{}")
    assert response.status == 400 and "as a form" in json.loads(response.body)["text"]


def test_screenshots_are_kept_an_hour(tmp_path):
    bus, hub, app, shortcut, folder = look_app(tmp_path)
    folder.mkdir()
    old = folder / "screen-20261201-100000-abcd.png"
    old.write_bytes(PNG)
    an_hour_ago = time.time() - 3700
    import os

    os.utime(old, (an_hour_ago, an_hour_ago))
    hub.prune_camera(force=True)
    assert not old.exists()


def test_the_ai_is_told_its_the_phones_screen(tmp_path):
    router = Router(Config(app_dir=tmp_path), CommandRegistry(tmp_path / "none.yaml"))
    router.phone, router.phone_camera = True, str(tmp_path / "screen-1.png")
    assert router._camera_note() == CAMERA_NOTE.format(path=router.phone_camera)
    router.phone_screen = True
    note = router._camera_note()
    assert note == SCREEN_NOTE.format(path=router.phone_camera) and "phone's screen" in note
