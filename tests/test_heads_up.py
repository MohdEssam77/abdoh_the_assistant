"""Abdoh speaks up before calendar events (abdoh/heads_up.py, ABDOH_EPIC_14.md story 186)."""

from datetime import datetime, timedelta, timezone

from test_daemon import StubRouter, make_daemon
from test_phone import Recorder

from abdoh.events import Bus
from abdoh.google.calendar import Calendar, meeting_link
from abdoh.heads_up import HeadsUp, heads_up_text

ZONE = timezone(timedelta(hours=1))
NOW = datetime(2026, 12, 8, 9, 0, tzinfo=ZONE)


def ev(eid, title, start_minutes, length=30, **more):
    start = NOW + timedelta(minutes=start_minutes)
    return {"id": eid, "title": title, "start": start, "end": start + timedelta(minutes=length),
            "timed": True, "declined": False, "free": False, "place": "", "link": "",
            **more}  # fmt: skip


class FakeCalendar:
    def __init__(self, events):
        self.list = events
        self.reads = 0

    def events(self, start, end):
        self.reads += 1
        return [e for e in self.list if start <= e["start"] <= end]


def make(events, minutes=10):
    clock = [NOW]
    told = []
    calendar = FakeCalendar(events)
    setting = [minutes]
    heads_up = HeadsUp(lambda: calendar, lambda: setting[0], lambda text, e: told.append(text),
                       now=lambda: clock[0])  # fmt: skip
    return heads_up, clock, told, calendar, setting


def test_an_event_is_told_its_minutes_before_and_once():
    heads_up, clock, told, _, _ = make([ev("a", "Team sync", 30)])
    assert heads_up.check() == []
    clock[0] = NOW + timedelta(minutes=20)
    assert heads_up.check() == ["Heads up: Team sync starts in 10 minutes."]
    clock[0] += timedelta(minutes=2)
    assert heads_up.check() == [] and len(told) == 1


def test_the_calendar_is_read_every_few_minutes_not_every_check():
    heads_up, clock, _, calendar, _ = make([ev("a", "Team sync", 120)])
    heads_up.check()
    clock[0] += timedelta(seconds=30)
    heads_up.check()
    assert calendar.reads == 1
    clock[0] += timedelta(minutes=5)
    heads_up.check()
    assert calendar.reads == 2


def test_an_event_added_later_is_told_too():
    heads_up, clock, told, calendar, _ = make([])
    heads_up.check()
    calendar.list.append(ev("b", "Call with Anna", 12))
    clock[0] += timedelta(minutes=5)  # read again: 7 minutes left
    assert heads_up.check() == ["Heads up: Call with Anna starts in 7 minutes."]


def test_a_moved_event_is_told_again_for_its_new_time():
    event = ev("a", "Team sync", 5)
    heads_up, clock, told, calendar, _ = make([event])
    heads_up.check()
    calendar.list[0] = ev("a", "Team sync", 60)
    clock[0] += timedelta(minutes=50)
    heads_up.check()
    assert told == ["Heads up: Team sync starts in 5 minutes.",
                    "Heads up: Team sync starts in 10 minutes."]  # fmt: skip


def test_whole_day_declined_and_free_events_are_left_out():
    events = [ev("a", "Holiday", 5, timed=False), ev("b", "Not going", 5, declined=True),
              ev("c", "Focus time", 5, free=True)]  # fmt: skip
    heads_up, _, told, _, _ = make(events)
    assert heads_up.check() == []


def test_an_event_that_started_while_the_laptop_slept_isnt_told():
    heads_up, clock, told, _, _ = make([ev("a", "Team sync", -5)])
    assert heads_up.check() == []
    heads_up2, _, _, _, _ = make([ev("a", "Team sync", 0)])
    assert heads_up2.check() == ["Heads up: Team sync starts now."]


def test_off_tells_nothing_and_a_new_setting_is_used_at_once():
    heads_up, clock, told, calendar, setting = make([ev("a", "Team sync", 25)], minutes=0)
    assert heads_up.check() == [] and calendar.reads == 0
    setting[0] = 30
    heads_up.again()
    assert heads_up.check() == ["Heads up: Team sync starts in 25 minutes."]


def test_no_calendar_or_one_that_fails_is_quiet():
    told = []
    quiet = HeadsUp(lambda: None, lambda: 10, lambda t, e: told.append(t), now=lambda: NOW)
    assert quiet.check() == []

    class Broken:
        def events(self, start, end):
            raise OSError("offline")

    broken = HeadsUp(lambda: Broken(), lambda: 10, lambda t, e: told.append(t), now=lambda: NOW)
    assert broken.check() == [] and told == []


def test_what_is_said_has_the_place_the_overlap_and_the_link():
    a = ev("a", "Team sync", 10, place="Room 4", link="https://meet.google.com/abc-defg-hij")
    b = ev("b", "Lunch with Sam", 20)
    text = heads_up_text(a, NOW, [a, b])
    assert text == ("Heads up: Team sync starts in 10 minutes, at Room 4. It overlaps with Lunch "
                    "with Sam. The link is in the chat.")  # fmt: skip
    assert "at https" not in heads_up_text(ev("c", "Call", 90, place="https://zoom.us/j/1"), NOW)
    assert heads_up_text(ev("d", "Flight", 120), NOW) == "Heads up: Flight starts in 2 hours."
    assert heads_up_text(ev("e", "Train", 150), NOW).endswith("in 2 hours and 30 minutes.")


def test_the_meeting_link_is_found():
    assert meeting_link({"hangoutLink": "https://meet.google.com/x"}) == "https://meet.google.com/x"
    teams = {"entryPointType": "video", "uri": "https://teams.microsoft.com/l/1"}
    video = {
        "conferenceData": {"entryPoints": [{"entryPointType": "phone", "uri": "tel:1"}, teams]}
    }
    assert meeting_link(video) == "https://teams.microsoft.com/l/1"
    notes = {"description": "Join: https://us02web.zoom.us/j/123?pwd=abc. Thanks"}
    assert meeting_link(notes) == "https://us02web.zoom.us/j/123?pwd=abc."
    assert meeting_link({"location": "Room 4"}) == ""
    raw = {"id": "e", "summary": "S", "hangoutLink": "https://m",
           "start": {"dateTime": "2026-12-08T10:00:00+01:00"},
           "end": {"dateTime": "2026-12-08T11:00:00+01:00"}}  # fmt: skip
    simple = Calendar(None, ZONE).simple(raw)
    assert simple["link"] == "https://m"


def test_the_daemon_says_it_when_free_and_sends_it_to_the_phones():
    bus = Bus(ui_attached=False)
    daemon = make_daemon(StubRouter([]), bus=bus)
    later = []
    seen = Recorder(bus)

    def say_later(text, still=None, sound=""):
        later.append((text, sound, still()))

    daemon.say_later = say_later
    daemon.phone = object()  # the phone page is on
    start = datetime.now().astimezone() + timedelta(minutes=10)
    event = {"id": "a", "title": "Team sync", "start": start, "link": "https://meet.google.com/x"}
    daemon._event_soon("Heads up: Team sync starts in 10 minutes.", event)
    assert later == [("Heads up: Team sync starts in 10 minutes.", "notice", True)]
    text = "Heads up: Team sync starts in 10 minutes."
    assert seen.of("phone_reminder") == [{"text": text, "title": "Calendar", "tag": "event-a"}]
    assert seen.of("history") == ["Abdoh: Team sync: https://meet.google.com/x"]
