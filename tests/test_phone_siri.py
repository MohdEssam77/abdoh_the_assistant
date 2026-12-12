"""Siri and the share sheet (ABDOH_EPIC_12.md story 163): /api/ask waiting for the whole answer
and its time limit, the Shortcuts device's key, and sharing (files kept quietly, links and text
asked about). No phone, no Siri: the Shortcut's requests are made here."""

import io
import json
import re
import threading

import pytest
from test_phone import Clock, call, make_app, make_hub, paired

from abdoh.phone.devices import SHORTCUTS, Phones
from abdoh.phone.files import FileProblem, save_form
from abdoh.phone.hub import STILL_WORKING, PhoneError
from abdoh.phone.server import ONLY_ASKS, SHORTCUT_GONE


def answer_turns(bus, hub, replies, stop):
    """Abdoh on the computer, faked: each phone request gets its turn and an answer."""

    def run():
        while not stop.is_set():
            request = bus.next_request(timeout=0.05)
            if request is None:
                continue
            _, value = request
            reply = replies.pop(0) if replies else "Okay."
            if reply is None:  # takes too long: no answer in time
                continue
            hub.take("history", f"You (phone): {value['text']}")
            hub.take("history", f"Abdoh: {reply}")
            hub.take("phone_done", None)
            replied.append(value)

    replied = []
    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return replied


class FakePush:
    def __init__(self):
        self.sent = []

    def has(self, phone):
        return True

    def send(self, phone, message, urgency="normal"):
        self.sent.append((phone, message))
        return True


def test_ask_waits_for_the_whole_answer():
    bus, hub = make_hub()
    stop = threading.Event()
    replied = answer_turns(bus, hub, ["It's 4 degrees in Berlin."], stop)
    try:
        got = hub.ask_wait("weather in berlin", "s1", owner="p1", wait=5)
    finally:
        stop.set()
    assert got == {"ok": True, "text": "It's 4 degrees in Berlin."}
    assert replied[0]["phone"] == "p1"  # a timer it sets rings on the phone, not the Shortcut


def test_too_long_and_the_answer_comes_to_the_phone():
    clock = Clock()
    push = FakePush()
    bus, hub = make_hub(push=push, clock=clock)
    got = hub.ask_wait("write me a long poem", "s1", owner="p1", wait=0.05)
    assert got == {"ok": True, "text": STILL_WORKING, "later": True}
    hub.take("history", "You (phone): write me a long poem")  # later, Abdoh answers
    hub.take("history", "Abdoh: Roses are red. And so on.")
    hub.take("phone_done", None)
    assert push.sent == [("p1", {"title": "Abdoh", "body": "Roses are red.", "tag": "answer",
                                 "open": "chat"})]  # fmt: skip


def test_an_answer_in_time_isnt_notified():
    push = FakePush()
    bus, hub = make_hub(push=push)
    stop = threading.Event()
    answer_turns(bus, hub, ["Done."], stop)
    try:
        hub.ask_wait("lights off", "s1", owner="p1", wait=5)
    finally:
        stop.set()
    assert push.sent == []  # Siri said it


def test_the_shortcuts_key(tmp_path):
    phones = Phones(tmp_path / "phones.json")
    phone_key = phones.pair(phones.new_code(), "iPhone")
    phone = phones.check(phone_key)
    key = phones.pair_shortcuts(phone["id"])
    device = phones.check(key)
    assert device["kind"] == SHORTCUTS and device["owner"] == phone["id"]
    assert device["name"] == "Shortcuts on iPhone"
    assert phones.has_shortcuts(phone["id"])
    again = phones.pair_shortcuts(phone["id"])  # a new key: the one before stops working
    assert phones.check(key) is None and phones.check(again)["owner"] == phone["id"]
    assert len(phones.list()) == 2  # listed with the phones (removable)
    assert Phones(tmp_path / "phones.json").check(again)["kind"] == SHORTCUTS  # after a restart
    with pytest.raises(ValueError):
        phones.pair_shortcuts(phones.check(again)["id"])  # a Shortcut can't make keys
    phones.remove(phone["id"])  # unpaired: its Shortcuts go too
    assert phones.list() == [] and phones.check(again) is None


def test_a_shortcut_may_only_ask(tmp_path):
    bus, hub, phones, app = make_app(tmp_path)
    key = paired(app, phones)
    response, data = call(app, "POST", "/api/shortcut", key)
    shortcut = data["key"]
    assert call(app, "GET", "/api/shortcut", key)[1]["made"] is True
    for method, route in (("GET", "/api/state"), ("POST", "/api/shortcut"),
                          ("POST", "/api/forget"), ("GET", "/api/clipboard")):  # fmt: skip
        response, data = call(app, method, route, shortcut)
        assert response.status == 403 and data["error"] == ONLY_ASKS, route
    assert len(phones.list()) == 2  # it didn't unpair anything


def test_siri_says_what_went_wrong(tmp_path):
    bus, hub, phones, app = make_app(tmp_path)
    response, data = call(app, "POST", "/api/ask", "not-a-key", {"text": "hi"})
    assert response.status == 401 and data["text"] == SHORTCUT_GONE
    key = paired(app, phones)
    response, data = call(app, "POST", "/api/ask", key, {"text": "   "})
    assert response.status == 400 and data["text"] == "Type something to ask Abdoh."


def test_ask_through_the_page(tmp_path):
    bus, hub, phones, app = make_app(tmp_path)
    key = paired(app, phones)
    shortcut = call(app, "POST", "/api/shortcut", key)[1]["key"]
    stop = threading.Event()
    replied = answer_turns(bus, hub, ["The desk lamp is off."], stop)
    try:
        response, data = call(app, "POST", "/api/ask", shortcut, {"text": "desk lamp off"})
    finally:
        stop.set()
    assert data == {"ok": True, "text": "The desk lamp is off."}
    assert replied[0]["phone"] == phones.check(key)["id"]  # the phone that made the Shortcut


# ----- the share sheet -----


def form(boundary, parts):
    body = b""
    for name, value, filename in parts:
        disposition = f'form-data; name="{name}"' + (f'; filename="{filename}"' if filename else "")
        body += f"--{boundary}\r\nContent-Disposition: {disposition}\r\n".encode()
        if filename:
            body += b"Content-Type: image/jpeg\r\n"
        body += b"\r\n" + (value if isinstance(value, bytes) else value.encode()) + b"\r\n"
    return body + f"--{boundary}--\r\n".encode()


def test_a_form_with_a_file_and_words(tmp_path):
    photo = bytes(range(256)) * 4000  # a megabyte, with every byte value (and \r\n) in it
    body = form("XyZ", [("question", "what plant is this?", None), ("item", photo, "IMG 1.jpg"),
                        ("link", "IMG 1.jpg", None)])  # fmt: skip
    fields, files = save_form(tmp_path, io.BytesIO(body), len(body),
                              "multipart/form-data; boundary=XyZ", limit=10_000_000)  # fmt: skip
    assert fields == {"question": "what plant is this?", "link": "IMG 1.jpg"}
    assert [f.name for f in files] == ["IMG 1.jpg"] and files[0].read_bytes() == photo
    assert sorted(p.name for p in tmp_path.iterdir()) == ["IMG 1.jpg"]  # nothing else left


def test_forms_that_dont_work(tmp_path):
    body = form("XyZ", [("question", "hi", None)])
    with pytest.raises(FileProblem):
        save_form(tmp_path, io.BytesIO(body), len(body), "application/json")
    with pytest.raises(FileProblem):  # cut short
        save_form(tmp_path, io.BytesIO(body[:40]), len(body), "multipart/form-data; boundary=XyZ")
    with pytest.raises(FileProblem):  # too big
        save_form(tmp_path, io.BytesIO(b""), 10**9, "multipart/form-data; boundary=XyZ")
    with pytest.raises(FileProblem):  # non-latin-1 boundary
        save_form(tmp_path, io.BytesIO(body), len(body), "multipart/form-data; boundary=🔥")
    assert list(tmp_path.iterdir()) == []


def share_app(tmp_path):
    folder = tmp_path / "From your phone"
    bus, hub, phones, app = make_app(tmp_path, uploads_to=lambda: folder)
    key = paired(app, phones)
    shortcut = call(app, "POST", "/api/shortcut", key)[1]["key"]
    return bus, hub, app, phones, shortcut, folder


def share(app, key, parts):
    body = form("b0und", parts)
    headers = {"authorization": f"Bearer {key}",
               "content-type": "multipart/form-data; boundary=b0und"}  # fmt: skip
    response = app.share(headers, io.BytesIO(body), len(body))
    return response, json.loads(response.body)


def test_a_photo_shared_without_words_is_only_kept(tmp_path):
    bus, hub, app, phones, shortcut, folder = share_app(tmp_path)
    response, data = share(app, shortcut, [("item", b"\xff\xd8photo", "IMG_1.jpg"),
                                           ("question", "", None)])  # fmt: skip
    assert data == {"ok": True, "text": f"Saved on your computer, in {tmp_path.name} › "
                    "From your phone."}  # fmt: skip
    assert (folder / "IMG_1.jpg").read_bytes() == b"\xff\xd8photo"
    assert bus.next_request(0) is None  # nothing asked: quiet


def test_a_photo_with_a_question_is_asked_about(tmp_path):
    bus, hub, app, phones, shortcut, folder = share_app(tmp_path)
    stop = threading.Event()
    replied = answer_turns(bus, hub, ["It's a monstera."], stop)
    try:
        parts = [("item", b"\xff\xd8photo", "IMG_2.jpg"), ("question", "what plant is this?", None)]
        response, data = share(app, shortcut, parts)
    finally:
        stop.set()
    assert data == {"ok": True, "text": "It's a monstera."}
    assert replied[0]["text"] == "what plant is this? [sent IMG_2.jpg]"
    assert replied[0]["files"] == [str(folder / "IMG_2.jpg")]


def test_a_link_opened_on_the_laptop(tmp_path):
    bus, hub, app, phones, shortcut, folder = share_app(tmp_path)
    stop = threading.Event()
    replied = answer_turns(bus, hub, ["Opened it."], stop)
    try:
        response, data = share(
            app,
            shortcut,
            [
                ("link", "https://example.com/recipe", None),
                ("question", "open this on my laptop", None),
            ],
        )
    finally:
        stop.set()
    assert replied[0]["text"] == "open this on my laptop https://example.com/recipe"


def test_a_link_or_text_without_words_is_kept_in_the_conversation():
    bus, hub = make_hub()
    seen = []
    bus.listen(lambda kind, value: seen.append((kind, value)))
    got = hub.share({"link": "https://example.com/a", "question": ""}, [], "s1", "p1")
    assert got["text"] == "Kept in your conversation with Abdoh."
    assert ("history", "You (phone): [shared https://example.com/a]") in seen
    with pytest.raises(PhoneError, match="Nothing came"):
        hub.share({"question": "what is this?"}, [], "s1", "p1")


def test_some_text_with_a_question():
    bus, hub = make_hub()
    hub.ask_wait = lambda text, phone, owner, **kw: {"ok": True, "text": text}
    got = hub.share({"text": "Meeting moved to 3", "question": "remind me at 2:45"}, [], "s1", "p1")
    assert got["text"] == "remind me at 2:45: “Meeting moved to 3”"


def test_sharing_needs_a_key(tmp_path):
    bus, hub, app, phones, shortcut, folder = share_app(tmp_path)
    response, data = share(app, "wrong", [("link", "https://example.com", None)])
    assert response.status == 401 and data["text"] == SHORTCUT_GONE
    assert not folder.exists() or list(folder.iterdir()) == []


def test_android_share_without_the_service_worker(tmp_path):
    bus, hub, phones, app = make_app(tmp_path)
    response = app.handle("POST", "/share", {}, b"")
    assert response.status == 303 and response.headers["Location"] == "/?shared=0"


def test_the_page_has_the_links_and_android_shares_to_it():
    from pathlib import Path

    web = Path(__file__).resolve().parents[1] / "src" / "abdoh" / "phone" / "web"
    manifest = json.loads((web / "manifest.webmanifest").read_text(encoding="utf-8"))
    target = manifest["share_target"]
    assert target["action"] == "share" and target["method"] == "POST"
    assert target["params"]["files"][0]["name"] == "file"
    pattern = r"const SIRI_LINKS = \{ ask: \"(.*?)\", share: \"(.*?)\", look: \"(.*?)\" \};"
    links = re.search(pattern, (web / "phone.js").read_text("utf-8"))
    # only links checked to hold no address or key (the owner's first Ask Abdoh had both)
    assert links.group(1) == "https://www.icloud.com/shortcuts/a9677389d8204000ba521c9a4476684c"
    assert links.group(2) == "https://www.icloud.com/shortcuts/a73292ece7464196b0ea3ec571911436"
    assert links.group(3) == "" or links.group(3).startswith("https://www.icloud.com/shortcuts/")
    worker = (web / "sw.js").read_text(encoding="utf-8")
    assert 'url.pathname === "/share"' in worker and "k !== SHARED" in worker


def test_a_shortcut_cant_use_the_upload_route(tmp_path):
    bus, hub, app, phones, shortcut, folder = share_app(tmp_path)
    headers = {"authorization": f"Bearer {shortcut}"}
    response = app.upload(headers, "/api/upload?name=x.txt", io.BytesIO(b"hello"), 5)
    assert response.status == 403 and not folder.exists()


def test_a_variables_name_typed_into_the_shortcut_is_explained():
    """The owner's first try: "Dictated Text" typed into the field, not the variable."""
    bus, hub = make_hub()
    got = hub.ask_wait("Dictated Text", "s1", owner="p1", wait=0.05)
    assert got["ok"] is False and "coloured bubble" in got["text"]
    assert bus.next_request(0) is None  # not asked


def test_a_page_from_safari_is_its_link_not_a_file(tmp_path):
    """The owner's try: Safari shared the page as an .html file, and "open this on my laptop"
    was asked about the file ("I can only open web links"). The link field wins, and Safari's
    copy of the page is dropped."""
    bus, hub = make_hub()
    asked = []
    hub.ask_wait = lambda text, phone, owner, **kw: asked.append((text, kw)) or {"ok": True}
    page = tmp_path / "Main Page.html"
    page.write_text("<html><title>Main Page</title></html>")
    shared = {"link": "https://ti.forum.mi.uni-saarland.de/", "question": "open this on my laptop"}
    hub.share(shared, [page], "s1", "p1")
    assert asked == [("open this on my laptop https://ti.forum.mi.uni-saarland.de/", {})]
    assert not page.exists()


def test_a_saved_page_that_says_its_address(tmp_path):
    bus, hub = make_hub()
    asked = []
    hub.ask_wait = lambda text, phone, owner, **kw: asked.append(text) or {"ok": True}
    page = tmp_path / "HIZ Webmail Login UdS.html"
    page.write_text('<html><head><meta property="og:url" content="https://webmail.hiz-saarland.de">'
                    "</head></html>")  # fmt: skip
    hub.share({"link": "HIZ Webmail Login UdS", "question": "open this on my laptop"}, [page],
              "s1", "p1")  # fmt: skip
    assert asked == ["open this on my laptop https://webmail.hiz-saarland.de"]
    photo = tmp_path / "IMG_1.jpg"  # a photo is still a photo
    photo.write_bytes(b"\xff\xd8")
    asked.clear()
    hub.share({"link": "IMG_1.jpg", "question": "what is this?"}, [photo], "s1", "p1")
    assert asked == ["what is this?"] and photo.exists()
