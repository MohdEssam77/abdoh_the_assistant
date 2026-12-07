"""Find my phone (abdoh/phone/find.py, story 176): ring it, where it was last, forgetting."""

from test_phone import call, make_app, make_hub, paired
from test_phone_push import FakePush, away_hub

from abdoh.phone import find
from abdoh.phone.devices import Phones, clean_where
from abdoh.phone.find import FIND_MY, LOOKING, NO_PHONE, NO_PLACE, PHONE_OFF, Finder, Places

NOW = 1_800_000_000.0


class Clock:
    def __init__(self, now=NOW):
        self.now = now

    def __call__(self):
        return self.now


def two_phones(tmp_path, clock=None):
    """An iPhone (paired first), an Android phone, and the iPhone's Shortcuts."""
    clock = clock or Clock()
    phones = Phones(tmp_path / "phones.json", clock=clock)
    for name in ("iPhone", "Android phone"):
        phones.pair(phones.new_code(), name)
        clock.now += 1
    ids = {p["name"]: p["id"] for p in phones.own()}
    phones.pair_shortcuts(ids["iPhone"])
    return phones, ids, clock


class Hub:
    """The phone hub, faked: which phones have the app open, which get notifications."""

    def __init__(self, open_=(), notified=()):
        self.open, self.notified = set(open_), set(notified)
        self.rang = []

    def ring(self, phone, seconds, text):
        self.rang.append((phone, seconds, text))
        return "ringing" if phone in self.open else "notified" if phone in self.notified else ""

    def here(self, phone):
        return phone in self.open


class Names(Places):
    def __init__(self, answer=None):
        self.asked = []
        answer = answer or {"address": {"road": "Baker Street", "suburb": "Marylebone",
                                        "city": "London"}}  # fmt: skip

        def fetch(url):
            self.asked.append(url)
            return answer

        super().__init__(fetch)


# ----- where it was, kept -----


def test_only_the_latest_place_is_kept_and_forgotten(tmp_path):
    phones, ids, clock = two_phones(tmp_path)
    iphone = ids["iPhone"]
    assert phones.set_where(iphone, {"lat": 51.5237, "lon": -0.1585, "accuracy": 25})
    clock.now += 60
    assert phones.set_where(iphone, {"lat": 51.5, "lon": -0.12, "accuracy": 12.4})
    again = Phones(tmp_path / "phones.json")
    where = next(p for p in again.own() if p["id"] == iphone)["where"]
    assert where == {"lat": 51.5, "lon": -0.12, "accuracy": 12, "at": NOW + 62}
    assert next(p for p in again.list() if p["id"] == iphone)["located"] == NOW + 62
    assert phones.set_where(iphone, None)
    assert next(p for p in phones.own() if p["id"] == iphone)["where"] is None
    assert "where" not in (tmp_path / "phones.json").read_text()


def test_not_a_place_and_not_a_phone(tmp_path):
    phones, ids, _ = two_phones(tmp_path)
    assert not phones.set_where(ids["iPhone"], {"lat": 95, "lon": 0})
    assert not phones.set_where(ids["iPhone"], {"lat": "x", "lon": 0})
    assert not phones.set_where(ids["iPhone"], {"lat": float("nan"), "lon": 0})
    assert not phones.set_where("nobody", {"lat": 1, "lon": 1})
    shortcuts = next(p["id"] for p in phones.list() if p["name"].startswith("Shortcuts"))
    assert not phones.set_where(shortcuts, {"lat": 1, "lon": 1})
    assert clean_where({"lat": 1, "lon": 2, "at": 3}) == {"lat": 1.0, "lon": 2.0,
                                                           "accuracy": 0, "at": 3.0}  # fmt: skip


def test_unpairing_forgets_it_too(tmp_path):
    phones, ids, _ = two_phones(tmp_path)
    phones.set_where(ids["iPhone"], {"lat": 1, "lon": 1})
    phones.remove(ids["iPhone"])
    assert "where" not in (tmp_path / "phones.json").read_text()


def test_the_phone_sends_where_it_is_and_forgets(tmp_path):
    bus, hub, phones, app = make_app(tmp_path)
    key = paired(app, phones)
    response, data = call(app, "POST", "/api/where", key=key,
                          body={"lat": 48.8584, "lon": 2.2945, "accuracy": 30})  # fmt: skip
    assert response.status == 200 and data["ok"]
    assert phones.own()[0]["where"]["lat"] == 48.8584
    assert call(app, "POST", "/api/where", key=key, body={"lat": 400, "lon": 0})[0].status == 400
    call(app, "POST", "/api/where", key=key, body={"forget": True})
    assert phones.own()[0]["where"] is None
    assert call(app, "POST", "/api/where", body={"lat": 1, "lon": 1})[0].status == 401


# ----- ringing -----


def test_an_open_app_rings_and_find_my_isnt_needed(tmp_path):
    phones, ids, _ = two_phones(tmp_path)
    hub, opened = Hub(open_=ids.values()), []
    said = Finder(phones, hub, opened.append, Names()).ring()
    assert said == "Ringing your Android phone. Ringing your iPhone."
    assert opened == [] and {p for p, *_ in hub.rang} == set(ids.values())  # not the Shortcuts
    assert hub.rang[0][1:] == (find.RING_SECONDS, LOOKING)


def test_a_closed_app_gets_a_notification_and_find_my_opens(tmp_path):
    phones, ids, _ = two_phones(tmp_path)
    phones.remove(ids["Android phone"])
    opened = []
    said = Finder(phones, Hub(notified=[ids["iPhone"]]), opened.append, Names()).ring()
    assert said == ("Abdoh isn't open on your iPhone, so I sent it a notification. I opened Find "
                    "My: it can ring the phone even on silent.")  # fmt: skip
    assert opened == [FIND_MY]
    said = Finder(phones, Hub(), opened.append, Names()).ring()
    assert said.startswith("Abdoh isn't open on your iPhone, and its notifications are off.")


def test_an_android_phone_gets_googles_find_my_device(tmp_path):
    phones, ids, _ = two_phones(tmp_path)
    phones.remove(ids["iPhone"])
    opened = []
    said = Finder(phones, Hub(), opened.append, Names()).ring()
    assert opened == [find.FIND_ANDROID] and "Google's Find My Device" in said


def test_no_phone_or_the_phone_page_off(tmp_path):
    empty = Phones(tmp_path / "phones.json")
    assert Finder(empty, Hub(), print, Names()).ring() == NO_PHONE
    assert Finder(None, None, print, Names()).ring() == PHONE_OFF
    assert Finder(None, None, print, Names()).locate() == PHONE_OFF


def test_the_hub_rings_an_open_app_or_notifies():
    bus, hub = make_hub()
    hub.events(0, wait=0, phone="p1")  # its app is open
    assert hub.ring("p1", 120, LOOKING) == "ringing"
    event = hub.events(0, wait=0)["events"][-1]
    assert (event["type"], event["for"], event["seconds"]) == ("ring", "p1", 120)
    bus, hub, push, clock = away_hub()  # p1's app is closed
    assert hub.ring("p1", 120, LOOKING) == "notified"
    assert push.sent[-1][1] == {"title": "Abdoh", "body": LOOKING, "tag": "find", "open": "find"}
    bus, hub = make_hub()
    assert hub.ring("p9", 120, LOOKING) == ""  # no app, no notifications
    assert FakePush  # (the push fake the hub uses)


# ----- where it is -----


def test_where_it_was_last_and_the_map(tmp_path):
    phones, ids, clock = two_phones(tmp_path)
    phones.remove(ids["Android phone"])
    phones.set_where(ids["iPhone"], {"lat": 51.5237, "lon": -0.1585, "accuracy": 25})
    clock.now += 7200
    names, opened = Names(), []
    finder = Finder(phones, Hub(), opened.append, names, clock=clock)
    said = finder.locate()
    assert said.startswith("Your iPhone was last seen 2 hours ago near Baker Street, Marylebone.")
    assert said.endswith("Abdoh was last open on it 2 hours ago.")
    assert opened == [find.MAP.format(lat=51.5237, lon=-0.1585)]
    assert "openstreetmap.org/?mlat=51.52370&mlon=-0.15850" in opened[0]
    finder.locate()
    assert len(names.asked) == 1  # the place's name is cached
    assert "lat=51.52370" in names.asked[0] and "zoom=17" in names.asked[0]
    finder.hub = Hub(open_=[ids["iPhone"]])
    assert finder.locate().endswith("Abdoh is open on it right now.")


def test_a_rough_place_or_none_found(tmp_path):
    phones, ids, clock = two_phones(tmp_path)
    phones.remove(ids["Android phone"])
    phones.set_where(ids["iPhone"], {"lat": 10, "lon": 10, "accuracy": 2000})
    names = Names({"address": {"town": "Cairo"}})
    assert "just now around Cairo." in Finder(phones, Hub(), print, names, clock).locate()

    def broken(url):
        raise OSError("offline")

    said = Finder(phones, Hub(), print, Places(broken), clock).locate()
    assert "where the map shows" in said


def test_without_location_on(tmp_path):
    phones, ids, _ = two_phones(tmp_path)
    assert Finder(phones, Hub(), print, Names()).locate() == NO_PLACE


def test_find_rings_and_says_where(tmp_path):
    phones, ids, clock = two_phones(tmp_path)
    phones.remove(ids["Android phone"])
    phones.set_where(ids["iPhone"], {"lat": 51.5237, "lon": -0.1585})
    opened = []
    finder = Finder(phones, Hub(open_=[ids["iPhone"]]), opened.append, Names(), clock)
    said = finder.act("find")
    assert said.startswith("Ringing your iPhone. Your iPhone was last seen just now near Baker")
    assert opened == []  # it rings: no map, no Find My
    assert finder.act("locate").startswith("Your iPhone was last seen")
    assert finder.act("ring") == "Ringing your iPhone."


def test_the_place_names():
    assert find.place_name({"address": {"pedestrian": "Strøget", "city": "Copenhagen"}}) == (
        "Strøget, Copenhagen")  # fmt: skip
    assert find.place_name({"name": "Somewhere", "address": {}}) == "Somewhere"
    assert find.place_name({}) == ""


# ----- Claude's action -----


def test_claude_rings_the_phone(tmp_path):
    from test_router import FakeBrain

    from abdoh.claude.brain import system_prompt
    from abdoh.commands.registry import CommandRegistry
    from abdoh.config import Config
    from abdoh.router import Router

    cfg = Config(app_dir=tmp_path / "abdoh")
    brain = FakeBrain(["ACTION phone: locate\n"])
    router = Router(cfg, CommandRegistry(tmp_path / "none.yaml"), brain=brain)
    assert " ".join(router.handle("where did I put my phone")) == PHONE_OFF
    asked = []
    router.find_phone = lambda what: asked.append(what) or "Your iPhone was last seen just now."
    brain.chunks = ["ACTION phone: locate\n"]
    assert " ".join(router.handle("where did I put my phone")) == (
        "Your iPhone was last seen just now.")  # fmt: skip
    assert asked == ["locate"]
    assert "ACTION phone: ring" in system_prompt(cfg)


# ----- by voice, without an AI -----


def test_by_voice_it_rings_or_says_where(tmp_path):
    from test_daemon import make_daemon, real_router

    cfg, router = real_router(tmp_path)
    daemon = make_daemon(router, cfg=cfg)
    assert router.builtin_name("Abdoh, ring my phone") == "ring_phone"
    assert router.builtin_name("where's my phone") == "where_phone"
    assert router.builtin_name("Hey Abdoh, find my phone") == "find_phone"
    assert router.builtin_name("where is my car") is None
    assert daemon.handle_text("Abdoh, ring my phone") == PHONE_OFF  # the phone page is off
