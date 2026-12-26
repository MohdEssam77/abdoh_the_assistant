"""Abdoh from your phone (ABDOH_EPIC_10.md): paired phones, the hub, the page's API, and the
daemon answering the phone. No sockets: PhoneApp.handle is called directly."""

import json
import threading
from datetime import date

import pytest
from fakes import FakeTranscriber
from test_daemon import StubRouter, make_daemon

from abdoh.config import Config
from abdoh.events import Bus
from abdoh.phone.devices import (
    CODE_LETTERS,
    CODE_SECONDS,
    WRONG_CODES,
    Phones,
    clean_code,
    phone_name,
)
from abdoh.phone.hub import MAX_EVENTS, PhoneError, PhoneHub
from abdoh.phone.server import NOT_PAIRED, PhoneApp, PhoneService
from abdoh.system_skills import Question


class Clock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now


# ----- paired phones -----


def test_a_code_pairs_one_phone_once(tmp_path):
    clock = Clock()
    phones = Phones(tmp_path / "phones.json", clock=clock)
    code = phones.new_code()
    key = phones.pair(code, "iPhone")
    assert key and len(key) > 30
    assert phones.pair(code, "Another") is None  # once
    assert phones.check(key)["name"] == "iPhone"
    assert key not in (tmp_path / "phones.json").read_text()  # only its hash is kept
    again = Phones(tmp_path / "phones.json", clock=clock)  # after a restart
    assert again.check(key)["name"] == "iPhone"
    assert again.list()[0].keys() == {"id", "name", "added", "seen"}


def test_a_code_stops_working_after_30_minutes(tmp_path):
    clock = Clock()
    phones = Phones(tmp_path / "phones.json", clock=clock)
    code = phones.new_code()
    clock.now += CODE_SECONDS - 5
    assert phones.code_left() == 5
    clock.now += 10
    assert phones.code_left() == 0
    assert phones.pair(code) is None


def test_wrong_codes_and_a_new_code(tmp_path):
    phones = Phones(tmp_path / "phones.json")
    old = phones.new_code()
    new = phones.new_code()
    assert phones.pair(old) is None  # the one before stops working
    for _ in range(WRONG_CODES - 1):
        assert phones.pair("guess") is None
    assert phones.pair(new) is None  # too many wrong codes: this one stopped working too
    assert phones.pair("anything") is None


def test_keys_that_dont_work(tmp_path):
    phones = Phones(tmp_path / "phones.json")
    key = phones.pair(phones.new_code())
    assert phones.check(None) is None
    assert phones.check("") is None
    assert phones.check(key + "x") is None
    assert phones.remove(phones.list()[0]["id"]) is True
    assert phones.check(key) is None
    assert phones.remove("nobody") is False


def test_a_broken_file_means_no_phones(tmp_path):
    path = tmp_path / "phones.json"
    path.write_text("{not json")
    assert Phones(path).list() == []
    path.write_text(json.dumps({"phones": [{"name": "no key"}, 3]}))
    assert Phones(path).list() == []


def test_codes_can_be_typed(tmp_path):
    phones = Phones(tmp_path / "phones.json")
    code = phones.new_code()
    assert len(code) == 9 and code[4] == "-"
    assert set(code.replace("-", "")) <= set(CODE_LETTERS)
    assert phones.pair(code.lower().replace("-", " ")) is not None  # as typed on the phone
    assert clean_code("k7mx2q9p") == "K7MX-2Q9P"
    assert clean_code("") == ""


def test_phone_names():
    assert phone_name("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)") == "iPhone"
    assert phone_name("Mozilla/5.0 (Linux; Android 15; Pixel 9)") == "Android phone"
    assert phone_name("") == "Phone"


# ----- the hub -----


def make_hub(**kw):
    bus = Bus(ui_attached=False)
    return bus, PhoneHub(bus, clock=kw.pop("clock", Clock()), **kw)


def test_events_after_a_number():
    bus, hub = make_hub()
    hub.take("history", "You: hi")
    hub.take("history", "Abdoh: Hello.")
    hub.take("status", "Ready")
    hub.take("windows", "ignored")
    got = hub.events(1, wait=0)
    assert [e["seq"] for e in got["events"]] == [2, 3]
    assert got["events"][0] == {"seq": 2, "type": "history", "line": "Abdoh: Hello."}
    assert hub.state()["history"] == ["You: hi", "Abdoh: Hello."]
    assert hub.state()["status"] == "Ready"


def test_the_page_waits_for_a_new_event():
    bus, hub = make_hub(clock=__import__("time").monotonic)
    found = []
    waiter = threading.Thread(target=lambda: found.append(hub.events(0, wait=5)))
    waiter.start()
    hub.take("status", "Thinking...")
    waiter.join(5)
    assert found and found[0]["events"][0]["text"] == "Thinking..."
    assert hub.events(1, wait=0)["events"] == []  # nothing new: back empty after the wait


def test_a_page_that_missed_events_starts_over():
    bus, hub = make_hub()
    for i in range(MAX_EVENTS + 5):
        hub.take("status", str(i))
    assert hub.events(1, wait=0)["reset"] is True  # its next events are gone
    assert hub.events(10_000, wait=0)["reset"] is True  # numbers from before a restart
    assert "reset" not in hub.events(MAX_EVENTS, wait=0)


def test_a_new_day_clears_the_conversation():
    day = [date(2026, 11, 27)]
    bus, hub = make_hub(today=lambda: day[0])
    hub.take("history", "You: hi")
    day[0] = date(2026, 11, 28)
    hub.take("history", "You: morning")
    assert hub.state()["history"] == ["You: morning"]
    assert [e["type"] for e in hub.events(1, wait=0)["events"]] == ["clear", "history"]


def test_the_ai_and_the_mode():
    bus, hub = make_hub()
    hub.take("claude", {"name": "ChatGPT", "label": "ChatGPT", "status": "your plan"})
    hub.take("claude", "API key")  # an older event: only the status
    hub.take("mode", "Movie")
    state = hub.state()
    assert state["ai"] == {"name": "Claude", "label": "Claude", "status": "API key"}
    assert state["mode"] == "Movie"


def test_asking_from_the_phone():
    bus, hub = make_hub()
    assert hub.ask("  what's   the time ") == "what's the time"
    assert bus.next_request(0) == ("phone", {"text": "what's the time", "phone": ""})
    with pytest.raises(PhoneError):
        hub.ask("   ")
    hub.stop()
    assert bus.next_request(0) == ("stop_speaking", None)


def test_talking_from_the_phone():
    heard = FakeTranscriber(["turn on the lamp", ""])
    bus, hub = make_hub(hear=heard.transcribe)
    assert hub.hear(b"\x00\x01" * 100) == "turn on the lamp"
    assert bus.next_request(0) == ("phone", {"text": "turn on the lamp", "spoken": True,
                                             "phone": ""})  # fmt: skip
    assert hub.hear(b"\x00\x01" * 100) == ""  # nothing understood: nothing asked
    assert bus.next_request(0) is None
    with pytest.raises(PhoneError):
        hub.hear(b"\x00\x01\x02")  # not 16-bit audio
    _, deaf = make_hub()
    with pytest.raises(PhoneError):
        deaf.hear(b"\x00\x01")


def test_reply_sentences_with_and_without_audio():
    clock = Clock()
    made = []

    def voice(text):
        made.append(text)
        return b"RIFF" + text.encode()

    bus, hub = make_hub(voice=voice, clock=clock)
    hub.ask("hi", speak=False, phone="p1")
    hub.take("phone_say", "Hello there.")
    assert hub.events(0, wait=0)["events"][-1] == {
        "seq": 1, "type": "say", "text": "Hello there.", "audio": None, "for": "p1"}  # fmt: skip
    assert made == []  # not spoken: no audio made
    hub.ask("hi", speak=True, phone="p2")
    hub.take("phone_say", "Hello again.")
    said = hub.events(1, wait=0)["events"][-1]
    assert said["for"] == "p2"  # only the phone that asked speaks it
    audio = said["audio"]
    assert hub.audio(audio) == b"RIFFHello again."
    clock.now += 601
    assert hub.audio(audio) is None  # kept ten minutes


def test_a_voice_that_fails_sends_the_text_only():
    def voice(text):
        raise RuntimeError("no voice")

    bus, hub = make_hub(voice=voice)
    hub.ask("hi", speak=True)
    hub.take("phone_say", "Hello.")
    assert hub.events(0, wait=0)["events"][-1]["audio"] is None


def test_the_hub_listens_to_the_bus_in_order():
    bus, hub = make_hub(clock=__import__("time").monotonic)
    hub.start()
    try:
        bus.emit("phone_say", "One.")
        bus.emit("history", "Abdoh: One.")
        bus.emit("phone_aside", "One moment.")
        bus.emit("phone_question", "Shut down the computer?")
        bus.emit("phone_done", None)
        got = []
        while len(got) < 5:
            got += hub.events(got[-1]["seq"] if got else 0, wait=2)["events"]
        assert [e["type"] for e in got] == ["say", "history", "aside", "question", "done"]
    finally:
        hub.close()
    bus.emit("status", "after")  # no longer listening
    assert hub.events(5, wait=0)["events"] == []


def test_done_tells_the_phone_that_asked():
    """A call on the phone listens again once its request is answered (story 145)."""
    bus, hub = make_hub()
    hub.ask("hi", speak=True, phone="p1")
    hub.take("phone_say", "Hello.")
    hub.take("phone_done", None)
    events = hub.events(0, wait=0)["events"]
    assert [(e["type"], e["for"]) for e in events] == [("say", "p1"), ("done", "p1")]


# ----- the page's API -----


def make_app(tmp_path, **hub_kw):
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<!doctype html><title>Abdoh</title>")
    (web / "phone.js").write_text("'use strict';")
    (web / "notes.txt").write_text("not served")
    bus, hub = make_hub(**hub_kw)
    phones = Phones(tmp_path / "phones.json")
    return bus, hub, phones, PhoneApp(hub, phones, web=web)


def call(app, method, path, key=None, body=b"", **headers):
    if key:
        headers["authorization"] = f"Bearer {key}"
    if isinstance(body, dict):
        body = json.dumps(body).encode()
    response = app.handle(method, path, headers, body)
    data = json.loads(response.body) if response.type.startswith("application/json") else None
    return response, data


def paired(app, phones):
    code = phones.new_code()
    response, data = call(app, "POST", "/api/pair", body={"code": code},
                          **{"user-agent": "Mozilla/5.0 (iPhone)"})  # fmt: skip
    assert response.status == 200
    return data["key"]


def test_the_page_itself(tmp_path):
    bus, hub, phones, app = make_app(tmp_path)
    response, _ = call(app, "GET", "/")
    assert response.status == 200 and response.type.startswith("text/html")
    assert call(app, "GET", "/phone.js")[0].type.startswith("text/javascript")
    for bad in ("/notes.txt", "/../phones.json", "/%2e%2e/phones.json", "/web/index.html",
                "/.hidden", "/nothing.js"):  # fmt: skip
        assert call(app, "GET", bad)[0].status == 404, bad
    assert call(app, "POST", "/")[0].status == 405


def test_pairing_through_the_page(tmp_path):
    bus, hub, phones, app = make_app(tmp_path)
    key = paired(app, phones)
    assert phones.list()[0]["name"] == "iPhone"
    response, data = call(app, "POST", "/api/pair", body={"code": "guess"})
    assert response.status == 403 and "Settings → Phone" in data["error"]
    assert call(app, "GET", "/api/pair")[0].status == 405
    assert call(app, "POST", "/api/pair", body=b"[1]")[0].status == 400
    response, data = call(app, "GET", "/api/state", key=key)
    assert response.status == 200 and data["phone"] == "iPhone"
    assert data["phone_id"] == phones.list()[0]["id"]
    assert response.headers["Cache-Control"] == "no-store"


def test_everything_else_needs_a_paired_phone(tmp_path):
    bus, hub, phones, app = make_app(tmp_path)
    key = paired(app, phones)
    for method, path in (("GET", "/api/state"), ("GET", "/api/events?after=0"),
                         ("POST", "/api/text"), ("POST", "/api/voice"), ("POST", "/api/stop"),
                         ("POST", "/api/forget"), ("GET", "/api/audio/x")):  # fmt: skip
        for wrong in (None, "nope", key[:-1]):
            response, data = call(app, method, path, key=wrong, body={"text": "hi"})
            assert response.status == 401 and data["error"] == NOT_PAIRED, (method, path)
    assert bus.next_request(0) is None  # nothing reached Abdoh
    response, _ = call(app, "POST", "/api/forget", key=key)
    assert response.status == 200
    assert call(app, "GET", "/api/state", key=key)[0].status == 401  # unpaired


def test_asking_through_the_page(tmp_path):
    heard = FakeTranscriber(["play some jazz"])
    bus, hub, phones, app = make_app(tmp_path, hear=heard.transcribe)
    key = paired(app, phones)
    response, data = call(app, "POST", "/api/text", key=key, body={"text": "hi", "speak": True})
    assert data == {"ok": True, "text": "hi", "quiet": False}
    assert bus.next_request(0) == ("phone", {"text": "hi", "phone": phones.list()[0]["id"]})
    assert hub._asker == phones.list()[0]["id"] and hub._speak is True
    response, data = call(app, "POST", "/api/text", key=key, body={"text": " "})
    assert response.status == 400 and data["error"]
    response, data = call(app, "POST", "/api/voice?speak=1", key=key, body=b"\x00\x01" * 800)
    assert data == {"ok": True, "text": "play some jazz"}
    assert heard.calls == [b"\x00\x01" * 800]
    response, data = call(app, "POST", "/api/voice", key=key, body=b"\x00" * (60 * 32000 + 2))
    assert response.status == 400 and "minute" in data["error"]
    call(app, "POST", "/api/stop", key=key)
    assert [bus.next_request(0)[0] for _ in range(2)] == ["phone", "stop_speaking"]
    assert call(app, "GET", "/api/text", key=key)[0].status == 405
    assert call(app, "POST", "/api/nothing", key=key)[0].status == 404


@pytest.mark.parametrize(
    ("heard", "kind", "how", "requests"),
    [
        ("", "go_on", "nothing", []),  # a noise
        ("okay", "go_on", "backchannel", []),  # listening along: Abdoh goes on
        ("so aglio e olio works", "go_on", "echo", []),  # Abdoh's own voice, back in the phone
        ("wait", "stop", "stop", ["stop_speaking"]),
        ("stop listening", "end", "stop_listening", ["stop_speaking"]),  # the call ends
        ("actually make it vegetarian", "request", "request", ["stop_speaking", "phone"]),
    ],
)
def test_talking_over_the_answer_on_a_call(tmp_path, heard, kind, how, requests):
    """Story 146: what you said over Abdoh's answer, sorted on the computer."""
    bus, hub, phones, app = make_app(tmp_path, hear=FakeTranscriber([heard]).transcribe)
    key = paired(app, phones)
    hub.take("phone_say", "You have spaghetti and garlic, so aglio e olio works.")
    response, data = call(app, "POST", "/api/voice?speak=1&over=1", key=key, body=b"\x00\x01" * 800)
    assert data == {"ok": True, "text": heard, "kind": kind, "heard": how}
    asked = []
    while (request := bus.next_request(0)) is not None:
        asked.append(request)
    assert [name for name, _ in asked] == requests
    if kind == "request":
        assert asked[1][1] == {"text": heard, "spoken": True, "phone": phones.list()[0]["id"]}
        assert hub._speak is True and hub._asker == phones.list()[0]["id"]


def test_abdohs_old_words_dont_count_as_its_voice():
    clock = Clock()
    bus, hub = make_hub(hear=FakeTranscriber(["so aglio e olio works"] * 2).transcribe, clock=clock)
    hub.take("phone_say", "You have spaghetti and garlic, so aglio e olio works.")
    assert hub.hear_over(b"\x00\x01")["heard"] == "echo"
    clock.now += 121  # said two minutes ago: you saying it now is you
    assert hub.hear_over(b"\x00\x01")["heard"] == "request"


def test_events_and_audio_through_the_page(tmp_path):
    bus, hub, phones, app = make_app(tmp_path, voice=lambda text: b"RIFF....WAVE")
    key = paired(app, phones)
    hub.ask("hi", speak=True)
    hub.take("phone_say", "Hello.")
    _, data = call(app, "GET", "/api/events?after=0", key=key)
    audio = data["events"][0]["audio"]
    response, _ = call(app, "GET", f"/api/audio/{audio}", key=key)
    assert response.status == 200 and response.type == "audio/wav"
    assert response.body == b"RIFF....WAVE"
    assert call(app, "GET", "/api/audio/gone", key=key)[0].status == 404
    _, data = call(app, "POST", "/api/sound", key=key, body={"text": "Hello."})  # said again
    assert call(app, "GET", f"/api/audio/{data['audio']}", key=key)[0].status == 200
    assert call(app, "POST", "/api/sound", key=key, body={"text": " "})[1]["audio"] is None
    _, data = call(app, "GET", "/api/events?after=junk", key=key)  # read as 0
    assert len(data["events"]) == 1


# ----- the daemon answering the phone -----


class Recorder:
    def __init__(self, bus):
        self.events = []
        bus.listen(lambda kind, value: self.events.append((kind, value)))

    def of(self, kind):
        return [v for k, v in self.events if k == kind]


def test_a_phone_request_is_answered_on_the_phone():
    bus = Bus(ui_attached=False)
    seen = Recorder(bus)
    daemon = make_daemon(StubRouter(["It's sunny."]), bus=bus)
    daemon.handle_request("phone", {"text": "weather?"})
    assert daemon.speaker.said == []  # nothing on the laptop's speakers
    assert seen.of("phone_say") == ["It's sunny."]
    assert "You (phone): weather?" in seen.of("history")
    assert "Abdoh: It's sunny." in seen.of("history")
    assert daemon._phone_turn is False  # the next request is the laptop's again


def test_the_phone_hears_when_its_request_is_answered():
    """After the last sentence: "done", so a call on the phone listens again (story 145)."""
    bus = Bus(ui_attached=False)
    seen = Recorder(bus)
    daemon = make_daemon(StubRouter([iter(["First.", "Second."]), "Hi."]), bus=bus)
    daemon.handle_request("phone", {"text": "tell me"})
    kinds = [k for k, _ in seen.events if k in ("phone_say", "phone_done")]
    assert kinds == ["phone_say", "phone_say", "phone_done"]
    daemon.handle_text("hello")  # from the laptop: nothing for the phone to wait for
    assert len(seen.of("phone_done")) == 1


def test_a_request_said_into_the_phone_is_kept_as_spoken(tmp_path):
    from abdoh.conversations import FOLDER, Conversations

    bus = Bus(ui_attached=False)
    daemon = make_daemon(StubRouter(["Sunny.", "Rainy."]), cfg=Config(app_dir=tmp_path), bus=bus)
    daemon.handle_request("phone", {"text": "weather today?", "spoken": True})
    daemon.handle_request("phone", {"text": "and tomorrow?"})
    found = Conversations(tmp_path / FOLDER).exchanges()
    assert [(e.you, e.typed) for e in found] == [("weather today?", False), ("and tomorrow?", True)]
    assert daemon._awaiting_answer is False  # the laptop doesn't listen afterwards


def test_a_streamed_reply_goes_to_the_phone_sentence_by_sentence():
    bus = Bus(ui_attached=False)
    seen = Recorder(bus)
    daemon = make_daemon(StubRouter([iter(["First.", "Second."])]), bus=bus)
    daemon.handle_request("phone", {"text": "tell me"})
    assert daemon.speaker.said == []
    assert seen.of("phone_say") == ["First.", "Second."]
    assert seen.of("history")[-1] == "Abdoh: First. Second."


def test_a_question_to_the_phone_gets_yes_and_no():
    bus = Bus(ui_attached=False)
    seen = Recorder(bus)
    daemon = make_daemon(StubRouter([Question("Shut down the computer?")]), bus=bus)
    daemon.handle_request("phone", {"text": "shut down"})
    assert seen.of("phone_question") == ["Shut down the computer?"]
    assert daemon._awaiting_answer is False  # the laptop doesn't listen for the answer


def test_fillers_go_to_the_phone():
    bus = Bus(ui_attached=False)
    seen = Recorder(bus)
    daemon = make_daemon(StubRouter([]), bus=bus)
    daemon._phone_turn = True
    daemon._say_aside("One moment.")
    daemon._activity("Searching the web")
    assert seen.of("phone_aside") == ["One moment."]
    assert daemon.speaker.said == []


def test_a_laptop_request_is_still_spoken_on_the_laptop():
    bus = Bus(ui_attached=False)
    seen = Recorder(bus)
    daemon = make_daemon(StubRouter(["Hi."]), bus=bus)
    daemon.handle_text("hello")
    assert daemon.speaker.said == ["Hi."]
    assert seen.of("phone_say") == []
    assert "You: hello" in seen.of("history")


def test_empty_phone_requests_are_ignored():
    daemon = make_daemon(StubRouter([]))
    daemon.handle_request("phone", {"text": "  "})
    daemon.handle_request("phone", None)


class FakeServer:
    started = []

    def __init__(self, app, port):
        self.port = port
        self.running = False

    def start(self):
        if self.port == 1:
            raise OSError("taken")
        self.running = True
        FakeServer.started.append(self)

    def stop(self):
        self.running = False


def test_the_phone_switch_starts_and_stops_the_page(tmp_path, monkeypatch):
    import abdoh.phone.server as server

    monkeypatch.setattr(server, "PhoneServer", FakeServer)
    bus = Bus(ui_attached=False)
    seen = Recorder(bus)
    cfg = Config(app_dir=tmp_path)
    daemon = make_daemon(StubRouter([]), cfg=cfg, bus=bus)
    daemon._phone_switch()
    assert daemon.phone is None  # off until you turn it on
    cfg.phone = True
    daemon._phone_switch()
    first = daemon.phone
    assert isinstance(first, PhoneService) and first.server.running
    daemon._phone_switch()
    assert daemon.phone is first  # already on
    cfg.phone_port = 47900
    daemon._phone_switch()
    assert not first.server.running and daemon.phone.port == 47900  # a new port: again
    cfg.phone_port = 1
    daemon._phone_switch()
    assert daemon.phone is None and "port 1 is taken" in seen.of("phone")[-1]["error"]
    cfg.phone_port = 47811
    daemon._phone_switch()
    daemon.stop()
    assert daemon.phone is None and not FakeServer.started[-1].running


def test_the_phone_hears_with_the_daemons_speech_recognition():
    daemon = make_daemon(StubRouter([]), transcriber=FakeTranscriber(["hello"]))
    assert daemon._phone_hear(b"\x00\x01") == "hello"
    assert daemon._phone_voice("Hi.") is None  # the fake voice can't make audio


# ----- the page's files -----


def test_the_phone_page_has_everything_it_names():
    import re

    from abdoh.phone.server import _NAME, SHARED, SHARED_DIR, TYPES, UI_WEB_DIR, WEB_DIR

    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    named = re.findall(r'(?:src|href)="([^"#:]+)"', html)
    worker = (WEB_DIR / "sw.js").read_text(encoding="utf-8")
    page = json.loads(re.search(r"const PAGE = (\[.*?\]);", worker).group(1))
    # one that's missing would leave the phone on an old page for good
    assert {name for name in named if name.endswith((".js", ".css"))} <= set(page)
    manifest = json.loads((WEB_DIR / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert "start_url" not in manifest  # the app opens the link it was added from (its code)
    icons = [icon["src"] for icon in manifest["icons"]]
    for name in {*named, *page, *icons, "demo.js"} - {"./"}:
        if name == "board.js":
            path = UI_WEB_DIR / name
        elif name in SHARED:
            path = SHARED_DIR / name
        else:
            path = WEB_DIR / name
        assert path.is_file(), name
        assert _NAME.fullmatch(name) and path.suffix in TYPES, name  # the server serves it


def test_the_phone_script_uses_only_the_pages_elements():
    """Every #id phone.js looks up is on the page (a renamed one would break a button)."""
    import re

    from abdoh.phone.server import WEB_DIR

    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    script = (WEB_DIR / "phone.js").read_text(encoding="utf-8")
    ids = set(re.findall(r'id="([\w-]+)"', html))
    used = set(re.findall(r'\$\("#([\w-]+)"\)', script))
    assert {"call", "call-button", "orb", "hang-up", "call-mute"} <= used
    assert used - ids == {"typing"}  # the typing dots: made by the script


def test_a_phone_that_hangs_up_is_only_logged(caplog):
    import logging

    from abdoh.phone.server import _Server

    server = _Server.__new__(_Server)  # no socket
    with caplog.at_level(logging.DEBUG, logger="abdoh.phone.server"):
        try:
            raise ConnectionAbortedError("gone")
        except ConnectionAbortedError:
            server.handle_error(None, ("127.0.0.1", 1))
        try:
            raise ValueError("broken")
        except ValueError:
            server.handle_error(None, ("127.0.0.1", 1))
    levels = [(r.levelname, r.getMessage()) for r in caplog.records]
    assert levels[0][0] == "DEBUG" and "hung up" in levels[0][1]
    assert levels[1][0] == "ERROR"


# ----- quick controls -----


def test_the_controls_list_the_modes():
    bus, hub = make_hub(modes=lambda: ["Work", "Movie night"])
    hub.take("mode", "Work")
    assert hub.controls() == {"modes": ["Work", "Movie night"], "mode": "Work", "alarms": [],
                              "starts": []}  # fmt: skip

    def broken():
        raise RuntimeError("modes.yaml is broken")

    _, sad = make_hub(modes=broken)
    assert sad.controls()["modes"] == []


def test_the_controls_ask_abdoh():
    bus, hub = make_hub(modes=lambda: ["Work"])
    hub.control("media", "next", speak=True, phone="p1")
    assert bus.next_request(0) == (
        "phone_control", {"kind": "media", "value": "next", "phone": "p1"}
    )  # fmt: skip
    hub.control("mode", "")
    hub.control("mode", "Work")
    hub.control("lock")
    assert [bus.next_request(0)[1]["kind"] for _ in range(3)] == ["mode", "mode", "lock"]
    for kind, value in (("media", "format_c"), ("mode", "Gone"), ("shutdown", "")):
        with pytest.raises(PhoneError):
            hub.control(kind, value)
    assert bus.next_request(0) is None


def test_the_controls_through_the_page(tmp_path):
    bus, hub, phones, app = make_app(tmp_path, modes=lambda: ["Work"])
    key = paired(app, phones)
    _, data = call(app, "GET", "/api/controls", key=key)
    assert data == {"modes": ["Work"], "mode": "", "alarms": [], "starts": []}
    response, data = call(app, "POST", "/api/control", key=key, body={"kind": "lock"})
    assert data == {"ok": True}
    kind, value = bus.next_request(0)
    assert kind == "phone_control" and value["kind"] == "lock" and value["phone"]
    response, data = call(app, "POST", "/api/control", key=key, body={"kind": "nope"})
    assert response.status == 400
    assert call(app, "GET", "/api/controls")[0].status == 401


class FakeComputer:
    def __init__(self):
        self.did = []

    def media(self, key):
        self.did.append(("media", key))

    def lock(self):
        self.did.append(("lock", ""))


class FakeModes:
    def __init__(self, reply="Work mode is on."):
        self.reply = reply
        self.switched = []

    def activate(self, name):
        self.switched.append(name)
        return self.reply

    def deactivate(self):
        self.switched.append("")
        return "Back to normal."

    def names(self):
        return ["Work"]


def test_the_daemon_does_what_the_controls_ask():
    bus = Bus(ui_attached=False)
    seen = Recorder(bus)
    router = StubRouter([])
    router.computer = FakeComputer()
    daemon = make_daemon(router, bus=bus)
    daemon.modes = FakeModes()
    daemon.handle_request("phone_control", {"kind": "media", "value": "play_pause"})
    daemon.handle_request("phone_control", {"kind": "lock"})
    daemon.handle_request("phone_control", {"kind": "mode", "value": "Work"})
    daemon.handle_request("phone_control", {"kind": "mode", "value": ""})
    assert router.computer.did == [("media", "play_pause"), ("lock", "")]
    assert daemon.modes.switched == ["Work", ""]
    assert "Abdoh: Work mode is on." in seen.of("history")
    assert daemon.speaker.said == [] and daemon._phone_turn is False


def test_a_modes_question_goes_to_the_phone():
    bus = Bus(ui_attached=False)
    seen = Recorder(bus)
    daemon = make_daemon(StubRouter([]), bus=bus)
    daemon.modes = FakeModes(Question("Movie night wants the TV. Use this screen instead?"))
    daemon.handle_request("phone_control", {"kind": "mode", "value": "Movie night"})
    assert seen.of("phone_question") == ["Movie night wants the TV. Use this screen instead?"]
    assert seen.of("phone_say") == ["Movie night wants the TV. Use this screen instead?"]
    assert daemon.speaker.said == []
    assert not daemon._take_listen_now()  # the laptop doesn't start listening


def test_a_control_that_fails_says_why():
    from abdoh.commands.actions import ActionError

    class Broken(FakeComputer):
        def media(self, key):
            raise ActionError("Media keys only work on Windows for now.")

    bus = Bus(ui_attached=False)
    seen = Recorder(bus)
    router = StubRouter([])
    router.computer = Broken()
    daemon = make_daemon(router, bus=bus)
    daemon.handle_request("phone_control", {"kind": "media", "value": "next"})
    assert seen.of("history") == ["Abdoh: Media keys only work on Windows for now."]


def test_real_wav_is_compressed_to_mp3_and_rendered_without_blocking_events(tmp_path):
    import io
    import time
    import wave

    import numpy as np

    pytest.importorskip("lameenc")
    sr = 22050
    pcm = (np.sin(np.linspace(0, 60, sr, dtype=np.float32)) * 8000).astype(np.int16).tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm)
    wav_bytes = buf.getvalue()

    def slow_voice(text):
        time.sleep(0.15)
        return wav_bytes

    bus, hub, phones, app = make_app(tmp_path, voice=slow_voice)
    key = paired(app, phones)
    hub._speak = True
    hub.start()
    try:
        t0 = time.perf_counter()
        bus.emit("phone_say", "Hello from your laptop.")
        bus.emit("board", {"id": 1, "text": "# Quick board"})
        events = []
        after = 0
        deadline = time.perf_counter() + 2.0
        while len(events) < 2 and time.perf_counter() < deadline:
            batch = hub.events(after, wait=0.02)["events"]
            for e in batch:
                events.append(e)
                after = e["seq"]
        elapsed = time.perf_counter() - t0
        # Board and say events arrive immediately without waiting 150ms for TTS synthesis!
        assert elapsed < 0.12
        audio_id = next(e["audio"] for e in events if e["type"] == "say")
        resp, _ = call(app, "GET", f"/api/audio/{audio_id}", key=key)
        assert resp.status == 200 and resp.type == "audio/mpeg"
        assert len(resp.body) < len(wav_bytes) // 3
    finally:
        hub.close()


def test_the_controls_come_in_the_order_chosen_on_the_computer(tmp_path):
    from abdoh_core.layout import LayoutStore

    class Lamps:
        def states(self):
            return [{"mac": "aa", "name": "Desk"}, {"mac": "bb", "name": "Hall"}]

    service = PhoneService(Config(app_dir=tmp_path), Bus(ui_attached=False),
                           modes=lambda: ["work", "sleep", "gaming"], lamps=Lamps,
                           server_class=lambda app, port: None)  # fmt: skip
    layout = LayoutStore.of(tmp_path)
    assert service.hub.controls()["modes"] == ["work", "sleep", "gaming"]
    layout.save("list.modes", {"order": ["gaming", "gone", "work"]})
    layout.save("list.lamps", {"order": ["bb", "aa"]})
    assert service.hub.controls()["modes"] == ["gaming", "work", "sleep"]  # a new one: last
    assert [lamp["id"] for lamp in service.hub.lamps()["lamps"]] == ["bb", "aa"]
