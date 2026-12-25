"""Timers and reminders set from the phone ring on the phone (ABDOH_EPIC_12.md story 159):
the phone is kept with them (a reminder's across a restart), they ring there (the laptop only
shows them), on the laptop when the phone can't be reached, and they can be cancelled."""

import json
from datetime import datetime, timedelta

from test_computer import FakeTimer
from test_daemon import StubRouter, make_daemon
from test_desk import FakeTimer as DeskTimer
from test_phone import Clock, Recorder, call, make_app, make_hub, paired

from abdoh.computer import Timers
from abdoh.desk import Reminders
from abdoh.events import Bus
from abdoh.phone.hub import AWAY_SECONDS, PhoneError

NOW = datetime(2026, 11, 28, 17, 0)


class Rang:
    """announce(text) or announce(text, phone)."""

    def __init__(self):
        self.calls = []

    def __call__(self, text, *phone):
        self.calls.append((text, *phone))


def test_a_timer_keeps_the_phone_it_was_set_from():
    FakeTimer.started = []
    rang = Rang()
    asking = {"phone": "p1"}
    timers = Timers(announce=rang, start_timer=FakeTimer, phone_now=lambda: asking["phone"])
    timers.start("5 minutes")
    asking["phone"] = ""  # the next one is the laptop's
    timers.start("10 minutes")
    timers.start("1 minute", phone="p2")  # said who it's for
    for timer in FakeTimer.started:
        timer.fire()
    assert rang.calls == [
        ("Your 5 minute timer is done.", "p1"),
        ("Your 10 minute timer is done.",),
        ("Your 1 minute timer is done.", "p2"),
    ]


def test_timers_are_listed_and_cancelled_one_at_a_time():
    FakeTimer.started = []
    timers = Timers(announce=Rang(), start_timer=FakeTimer, clock=lambda: 1000.0)
    timers.start("5 minutes", phone="p1")
    timers.start("an hour")
    first, second = timers.items()
    assert first == {"id": first["id"], "kind": "timer", "text": "5 minute timer", "at": 1300.0,
                     "phone": "p1"}  # fmt: skip
    assert second["text"] == "1 hour timer" and second["phone"] == ""
    assert timers.cancel(first["id"]) is True
    assert FakeTimer.started[0].cancelled and not FakeTimer.started[1].cancelled
    assert [t["id"] for t in timers.items()] == [second["id"]]
    assert timers.cancel(first["id"]) is False  # already gone
    FakeTimer.started[1].fire()
    assert timers.items() == []


def make_reminders(path, now=NOW, phone=""):
    DeskTimer.made.clear()
    rang = Rang()
    reminders = Reminders(path, rang, DeskTimer, now=lambda: now, phone_now=lambda: phone)
    return reminders, rang


def test_a_reminder_keeps_its_phone_across_a_restart(tmp_path):
    path = tmp_path / "reminders.json"
    reminders, rang = make_reminders(path, phone="p1")
    reminders.add(NOW + timedelta(minutes=20), "call your mother")
    reminders.add(NOW + timedelta(minutes=30), "stretch", phone="")  # asked on the laptop
    saved = json.loads(path.read_text())
    assert saved[0] == {"at": "2026-11-28T17:20:00", "text": "call your mother", "for": "p1"}
    assert "for" not in saved[1]
    again, rang = make_reminders(path)  # Abdoh restarted
    assert [(r["text"], r["phone"]) for r in again.items()] == [("call your mother", "p1"),
                                                                ("stretch", "")]  # fmt: skip
    for timer in DeskTimer.made:
        timer.fire()
    assert rang.calls == [("Reminder: call your mother.", "p1"), ("Reminder: stretch.",)]
    assert json.loads(path.read_text()) == []


def test_a_reminder_is_cancelled_by_itself(tmp_path):
    reminders, rang = make_reminders(tmp_path / "reminders.json")
    reminders.add(NOW + timedelta(minutes=20), "call your mother")
    reminders.add(NOW + timedelta(minutes=30), "stretch")
    first, second = reminders.items()
    assert first["kind"] == "reminder" and first["at"] == (NOW + timedelta(minutes=20)).timestamp()
    assert reminders.cancel(first["id"]) is True and DeskTimer.made[0].cancelled
    assert reminders.pending() == [(NOW + timedelta(minutes=30), "stretch")]
    assert reminders.cancel("nothing") is False
    again, _ = make_reminders(tmp_path / "reminders.json")
    assert [r["text"] for r in again.items()] == ["stretch"]  # the cancel was saved


# ----- ringing -----


class FakePush:
    def __init__(self, on=()):
        self.on = set(on)
        self.sent = []

    def has(self, phone):
        return phone in self.on

    def send(self, phone, message, urgency="normal"):
        self.sent.append((phone, message, urgency))
        return phone in self.on


class FakeService:
    """The phone service, as the daemon sees it: a hub and notifications."""

    def __init__(self, bus, here=(), push_on=()):
        self.push = FakePush(push_on)
        self.clock = Clock()
        _, self.hub = make_hub(clock=self.clock, push=self.push)
        self.hub.bus = bus
        for phone in here:
            self.hub.events(0, wait=0, phone=phone)  # its page is open


def ringing(here=(), push_on=()):
    bus = Bus(ui_attached=False)
    seen = Recorder(bus)
    daemon = make_daemon(StubRouter([]), bus=bus)
    daemon.ALARM_SECONDS = 0
    sounds = []
    daemon.earcons.play = sounds.append
    daemon.phone = FakeService(bus, here, push_on)
    return daemon, seen, sounds


def test_it_rings_on_the_phone_whose_page_is_open():
    daemon, seen, sounds = ringing(here=["p1"])
    daemon.announce("Your 5 minute timer is done.", "p1")
    assert seen.of("phone_alarm") == [{"text": "Your 5 minute timer is done.", "for": "p1"}]
    assert "Abdoh: Your 5 minute timer is done." in seen.of("history")  # shown on the laptop
    assert sounds == [] and daemon.speaker.said == []  # ... but quiet there


def test_it_rings_on_a_closed_phone_through_its_notifications():
    daemon, seen, sounds = ringing(push_on=["p1"])
    daemon.announce("Reminder: call your mother.", "p1")
    assert seen.of("phone_alarm") == [{"text": "Reminder: call your mother.", "for": "p1"}]
    assert sounds == [] and daemon.speaker.said == []


def test_a_phone_that_cant_be_reached_rings_on_the_laptop():
    daemon, seen, sounds = ringing(here=["p2"], push_on=["p3"])  # other phones only
    daemon.announce("Your 5 minute timer is done.", "p1")
    assert seen.of("phone_alarm") == []
    assert sounds == ["alarm"] and daemon.speaker.said == ["Your 5 minute timer is done."]
    daemon.phone = None  # the phone page is off
    daemon.announce("Reminder: stretch.", "p1")
    assert daemon.speaker.said[-1] == "Reminder: stretch."
    daemon.announce("Your 1 minute timer is done.")  # set on the laptop
    assert daemon.speaker.said[-1] == "Your 1 minute timer is done."


def test_the_alarm_goes_to_that_phone_and_its_notifications():
    push = FakePush(on=["p1"])
    clock = Clock()
    bus, hub = make_hub(clock=clock, push=push)
    hub.events(0, wait=0, phone="p1")
    hub.take("phone_alarm", {"text": "Your 5 minute timer is done.", "for": "p1"})
    event = hub.events(0, wait=0)["events"][-1]
    assert {k: event[k] for k in ("type", "text", "for")} == {
        "type": "alarm", "text": "Your 5 minute timer is done.", "for": "p1"}  # fmt: skip
    assert push.sent == [] and event["notified"] is False  # the app is open: it rings there
    clock.now += AWAY_SECONDS + 1
    hub.take("phone_alarm", {"text": "Reminder: stretch.", "for": "p1"})
    assert push.sent == [("p1", {"title": "Reminder", "body": "Reminder: stretch.", "tag": "alarm",
                                 "open": "alarm"}, "high")]  # fmt: skip
    hub.take("phone_alarm", {"text": "Your 5 minute timer is done.", "for": "p1"})
    assert push.sent[-1][1]["title"] == "Timer"
    assert hub.events(0, wait=0)["events"][-1]["notified"] is True  # a page coming back: quiet


def test_a_phone_request_knows_its_phone():
    """The phone's id reaches the daemon with its request: what's set then is for it."""
    bus = Bus(ui_attached=False)
    asked = []

    class Router(StubRouter):
        def handle(self, text, aside=False, woken=False):
            asked.append(daemon.phone_now())
            return "Okay."

    daemon = make_daemon(Router([]), bus=bus)
    _, hub = make_hub()
    hub.bus = bus
    hub.ask("set a timer for 5 minutes", phone="p1")
    kind, value = bus.next_request(timeout=1)
    daemon.handle_request(kind, value)
    daemon.handle_text("set a timer for 5 minutes")  # on the laptop
    assert asked == ["p1", ""]
    assert daemon.phone_now() == ""


# ----- the phone's list, with Cancel -----


def test_the_controls_list_timers_and_reminders_with_cancel(tmp_path):
    items = [
        {"id": "t1", "kind": "timer", "text": "5 minute timer", "at": 1300.0, "phone": "p1"},
        {"id": "r1", "kind": "reminder", "text": "stretch", "at": 2000.0, "phone": ""},
    ]
    cancelled = []

    def cancel(item_id):
        cancelled.append(item_id)
        return item_id == "t1"

    def more(item_id):
        return item_id == "t1" and not cancelled.append(f"more {item_id}")

    bus, hub, phones, app = make_app(tmp_path, alarms=lambda: items, cancel_alarm=cancel,
                                     more_time=more)  # fmt: skip
    key = paired(app, phones)
    data = call(app, "GET", "/api/controls", key)[1]
    assert data["alarms"] == items
    response, data = call(app, "POST", "/api/control", key, {"kind": "cancel", "value": "t1"})
    assert response.status == 200 and cancelled == ["t1"]
    response, data = call(app, "POST", "/api/control", key, {"kind": "more", "value": "t1"})
    assert response.status == 200 and cancelled == ["t1", "more t1"]
    response, data = call(app, "POST", "/api/control", key, {"kind": "more", "value": "gone"})
    assert response.status == 400 and "already rang" in data["error"]
    response, data = call(app, "POST", "/api/control", key, {"kind": "cancel", "value": "gone"})
    assert response.status == 400 and "already" in data["error"]


def test_no_timers_here():
    bus, hub = make_hub()
    assert hub.controls()["alarms"] == []
    try:
        hub.control("cancel", "t1")
    except PhoneError as e:
        assert "already" in str(e)


def test_the_daemon_lists_and_cancels_both(tmp_path):
    from abdoh.computer import Computer

    FakeTimer.started = []
    DeskTimer.made.clear()
    daemon = make_daemon(StubRouter([]))
    timers = Timers(announce=Rang(), start_timer=FakeTimer, clock=lambda: 1000.0)
    reminders = Reminders(tmp_path / "r.json", Rang(), DeskTimer, now=lambda: NOW)
    daemon.router.computer = Computer(timers=timers, reminders=reminders)
    timers.start("5 minutes", phone="p1")
    reminders.add(NOW + timedelta(minutes=20), "stretch")
    listed = daemon.alarms()
    assert [a["text"] for a in listed] == ["5 minute timer", "stretch"]
    assert daemon.more_time(listed[0]["id"]) and daemon.more_time(listed[1]["id"])
    later = daemon.alarms()
    assert [a["id"] for a in later] == [a["id"] for a in listed]  # the same ones, just later
    assert [b["at"] - a["at"] for a, b in zip(listed, later, strict=True)] == [300, 600]
    kept = Reminders(tmp_path / "r.json", Rang(), DeskTimer, now=lambda: NOW)  # after a restart
    assert kept.items()[0]["at"] == later[1]["at"]
    assert not daemon.more_time("x")
    assert daemon.cancel_alarm(listed[1]["id"]) and reminders.items() == []
    assert daemon.cancel_alarm(listed[0]["id"]) and timers.items() == []
    assert daemon.cancel_alarm("x") is False


# ----- reminders set on the laptop come to the phones too (ABDOH_EPIC_14.md, story 185) -----


def test_a_laptop_reminder_is_said_here_and_sent_to_the_phones():
    daemon, seen, sounds = ringing(push_on=["p1"])
    daemon.remind("Reminder: call your sister.")
    assert seen.of("phone_reminder") == [{"text": "Reminder: call your sister.",
                                          "title": "Reminder", "tag": "alarm"}]  # fmt: skip
    assert sounds == ["alarm"] and daemon.speaker.said == ["Reminder: call your sister."]


def test_a_phones_own_reminder_only_rings_there():
    daemon, seen, _ = ringing(push_on=["p1"])
    daemon.remind("Reminder: stretch.", "p1")
    assert seen.of("phone_reminder") == [] and len(seen.of("phone_alarm")) == 1


def test_reminders_stay_on_the_laptop_when_the_owner_says_so():
    daemon, seen, _ = ringing(push_on=["p1"])
    daemon.cfg.reminders_to_phone = False
    daemon.remind("Reminder: call your sister.")
    assert seen.of("phone_reminder") == []
    assert daemon.speaker.said == ["Reminder: call your sister."]


class Phones:
    def __init__(self, ids):
        self.ids = ids

    def list(self):
        return [{"id": i} for i in self.ids]


def test_every_phone_gets_the_laptops_reminder():
    push = FakePush(on=["p1", "p2"])
    push.phones = Phones(["p1", "p2", "p3"])  # p3: no notifications, page closed
    clock = Clock()
    _, hub = make_hub(clock=clock, push=push)
    hub.take("phone_reminder", {"text": "Reminder: call your sister.", "title": "Reminder"})
    assert [(p, m["title"], m["body"]) for p, m, _ in push.sent] == [
        ("p1", "Reminder", "Reminder: call your sister."),
        ("p2", "Reminder", "Reminder: call your sister."),
    ]
    alarms = [e for e in hub.events(0, wait=0)["events"] if e["type"] == "alarm"]
    assert [(e["for"], e["notified"]) for e in alarms] == [("p1", True), ("p2", True)]
