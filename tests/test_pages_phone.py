"""Your pages on the phone (ABDOH_EPIC_29.md): what it may do with them, and what it hears."""

from test_phone import call, make_app, paired

from abdoh.pages.live import LivePages
from abdoh.pages.store import Pages
from abdoh.phone.hub import MAX_EVENTS
from abdoh.phone.server import FRAMES, MAX_FRAME


def phone_with_pages(tmp_path):
    bus, hub, phones, app = make_app(tmp_path)
    live = LivePages(Pages(tmp_path / "pages"))
    live.connect(hub.take)
    app.pages = (live, lambda: True)
    sent = []
    bus.request = lambda kind, value=None: sent.append((kind, value))
    return app, hub, live, paired(app, phones), sent


def do(app, key, what, *args):
    return call(app, "POST", "/api/pages", key, {"do": what, "args": list(args)})[1]


def types(hub):
    return [e["type"] for e in hub.events(0, wait=0)["events"]]


def test_the_phone_reads_and_changes_them(tmp_path):
    app, hub, live, key, _ = phone_with_pages(tmp_path)
    page = do(app, key, "make", "todo")["page"]
    assert do(app, key, "all")["cards"][0]["id"] == page["id"]
    done = do(app, key, "change", page["id"], [{"op": "page", "set": {"title": "Mine"}}])
    assert done["ok"] and done["can"]["undo"]
    assert live.store.get(page["id"])["by"] == "phone"
    assert do(app, key, "undo", page["id"], done["step"])["ok"]
    for bad in (("add_file", "C:/x.png"), ("get",), ("run", "get"), ("_about", page["id"])):
        assert do(app, key, *bad)["ok"] is False, bad
    assert call(app, "POST", "/api/pages", None, {"do": "all"})[0].status == 401


def test_asking_from_a_page_comes_from_that_phone(tmp_path):
    app, hub, live, key, sent = phone_with_pages(tmp_path)
    page = do(app, key, "make", "todo")["page"]
    assert do(app, key, "ask", "what's next?", page["id"])["ok"]
    kind, request = sent[-1]
    assert kind == "phone" and request["text"] == "what's next?" and request["phone"]
    assert live.opened("phone") == page["id"] and live.opened("window") == ""


def test_a_page_abdoh_opens_or_writes_shows_on_the_phone_that_asked(tmp_path):
    app, hub, live, key, _ = phone_with_pages(tmp_path)
    hub.take("page_open", {"id": "p1", "where": "window"})
    hub.take("page_open", {"id": "p1", "where": "phone"})  # no phone asked
    assert types(hub) == []
    hub.ask("open my goals", phone="ph1")
    hub.take("page_open", {"id": "p1", "where": "phone"})
    assert hub.events(0, wait=0)["events"][-1]["for"] == "ph1"


def test_a_page_being_written_doesnt_push_the_rest_out(tmp_path):
    app, hub, live, key, _ = phone_with_pages(tmp_path)
    hub.ask("make a page", phone="ph1")
    for n in range(50):
        hub.take("page_draft", {"title": "T", "page": {"n": n}, "show": True, "where": "phone"})
    hub.take("page_draft", {"title": "T", "over": True, "id": "p1", "where": "phone"})
    drafts = [e for e in hub.events(0, wait=0)["events"] if e["type"] == "page_draft"]
    assert [d.get("page") for d in drafts] == [{"n": 49}, None]
    for n in range(MAX_EVENTS + 5):  # also when the old one has gone from the list
        hub.take("status", str(n))
    hub.take("page_draft", {"title": "T", "page": {}, "show": True, "where": "phone"})
    newest = hub.events(hub.state()["seq"] - 1, wait=0)["events"]
    assert [e["type"] for e in newest] == ["page_draft"] and hub.events(0, wait=0)["reset"]


def test_which_page_it_changed_is_in_the_conversation(tmp_path):
    app, hub, live, key, _ = phone_with_pages(tmp_path)
    hub.take("history", "You (phone): tick dune")
    for step in ("s1", "s2"):  # twice in one answer: one line
        hub.take("page_did", {"id": "p1", "what": "changed", "title": "Books", "icon": "",
                              "colour": "", "step": step})  # fmt: skip
    kept = hub.state()["media"]
    assert [(m["type"], m["id"], m["step"]) for m in kept] == [("page", "p1", "s2")]


def test_an_app_of_a_page_runs_apart(tmp_path):
    app, hub, live, key, _ = phone_with_pages(tmp_path)
    src = do(app, key, "frame", "<b>hi</b>")["src"]
    assert do(app, key, "frame", "<b>hi</b>")["src"] == src
    response = call(app, "GET", src)[0]
    policy = response.headers["Content-Security-Policy"]
    assert response.body == b"<b>hi</b>" and policy.startswith("sandbox allow-scripts;")
    assert "connect-src" not in policy and "default-src 'none'" in policy
    assert call(app, "GET", "/page-app/" + "0" * 32)[0].status == 404
    assert call(app, "POST", "/api/pages", key,
                {"do": "frame", "args": ["x" * (MAX_FRAME + 1)]})[0].status == 400  # fmt: skip
    for n in range(FRAMES):
        do(app, key, "frame", f"<i>{n}</i>")
    assert call(app, "GET", src)[0].status == 404  # the oldest one made way


def test_a_shortcut_may_not_touch_them(tmp_path):
    app, hub, live, key, _ = phone_with_pages(tmp_path)
    made = call(app, "POST", "/api/shortcut", key)[1]["key"]
    assert call(app, "POST", "/api/pages", made, {"do": "all"})[0].status == 403
