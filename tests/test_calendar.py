"""Google Calendar (abdoh/google/calendar.py, act.py, the router; story 179), against a fake
Google Calendar."""

import time
from datetime import UTC, date, datetime, timedelta, timezone

import pytest
from test_chatgpt import Response, scramble
from test_gmail import Script
from test_google_auth import ALL, FakeGoogle

from abdoh.claude.brain import system_prompt
from abdoh.commands.registry import CommandRegistry
from abdoh.config import Config
from abdoh.google import auth
from abdoh.google.act import calendar_lookup
from abdoh.google.auth import Account, Session
from abdoh.google.calendar import API, Calendar, length, lines, span, spoken, when
from abdoh.router import Router

ZONE = timezone(timedelta(hours=1))
NOW = datetime(2026, 12, 7, 10, 7, tzinfo=ZONE)  # a Monday
EVENTS = f"{API}/events"


@pytest.fixture(autouse=True)
def google_client(monkeypatch):
    monkeypatch.setattr(auth, "GOOGLE_CLIENT", {"id": "abdoh.apps.googleusercontent.com",
                                                "secret": "not-a-secret"})  # fmt: skip


class Google(FakeGoogle):
    """Also keeps what each call sent: (method, url, params, json)."""

    def __init__(self):
        super().__init__()
        self.sent = []

    def request(self, method, url, headers=None, **kw):
        self.sent.append((method, url, kw.get("params") or {}, kw.get("json")))
        return super().request(method, url, headers, **kw)


def event(eid="e1", title="Dentist", start="2026-12-10T15:00:00+01:00",
          end="2026-12-10T16:00:00+01:00", **more):  # fmt: skip
    timed = "T" in start
    key = "dateTime" if timed else "date"
    return {"id": eid, "status": "confirmed", "summary": title, "start": {key: start},
            "end": {key: end}, "organizer": {"email": "you@gmail.com", "self": True},
            **more}  # fmt: skip


def account(tmp_path, scopes=ALL):
    acc = Account(tmp_path / "google", protect=scramble, unprotect=scramble)
    acc.save_tokens({"access_token": "a", "refresh_token": "r", "expires_at": time.time() + 3600,
                     "scopes": scopes.split()})  # fmt: skip
    return acc


def calendar_at(tmp_path):
    google = Google()
    return Calendar(Session(account(tmp_path), http=google), zone=ZONE), google


# ----- times -----


def test_the_times_the_ai_writes():
    assert when("2026-12-10 15:00", ZONE) == datetime(2026, 12, 10, 15, tzinfo=ZONE)
    assert when("2026-12-10T14:00:00Z", ZONE) == datetime(2026, 12, 10, 15, tzinfo=ZONE)
    assert when("2026-12-10", ZONE) == date(2026, 12, 10)
    assert when("3:30 PM", ZONE, base=date(2026, 12, 10)) == datetime(2026, 12, 10, 15, 30,
                                                                      tzinfo=ZONE)  # fmt: skip
    assert when("", ZONE) is None
    summer = when("2027-07-10 15:00", None)  # the laptop's own zone, with its summer time
    assert summer == datetime(2027, 7, 10, 15).astimezone() and summer.hour == 15
    with pytest.raises(ValueError, match="didn't understand"):
        when("sometime next week", ZONE)
    assert length("1h30m") == length("90 minutes") == length("1.5 hours") == timedelta(minutes=90)
    assert length("15:00") is None and length("3 PM") is None
    start = datetime(2026, 12, 10, 15, tzinfo=ZONE)
    assert span("2026-12-10 15:00", "", ZONE) == (start, start + timedelta(hours=1))
    assert span("2026-12-10 15:00", "45m", ZONE)[1] == start + timedelta(minutes=45)
    assert span("2026-12-10 15:00", "17:00", ZONE)[1] == start + timedelta(hours=2)
    assert span("2026-12-24", "2026-12-26", ZONE) == (date(2026, 12, 24), date(2026, 12, 27))
    assert span("2026-12-24", "", ZONE) == (date(2026, 12, 24), date(2026, 12, 25))


def test_midnight_and_times_that_cant_be():
    ten = "2026-12-10 22:00"
    assert span(ten, "24:00", ZONE)[1] == datetime(2026, 12, 11, tzinfo=ZONE)
    assert span("2026-12-10 24:00", "", ZONE)[0] == datetime(2026, 12, 11, tzinfo=ZONE)
    for start, end in (("2026-12-10 25:00", ""), (ten, "23:75"), (ten, "14 PM pm")):
        with pytest.raises(ValueError, match="I didn't understand the time"):
            span(start, end, ZONE)


def test_when_said_out_loud():
    def at(day, hour, minute=0):
        return datetime(2026, 12, day, hour, minute, tzinfo=ZONE)

    assert spoken(at(10, 15), at(10, 16), NOW) == "Thursday 3 to 4 PM"
    assert spoken(at(7, 11), at(7, 13), NOW) == "today 11 AM to 1 PM"
    assert spoken(at(8, 9, 30), at(8, 10), NOW) == "tomorrow 9:30 to 10 AM"
    assert spoken(date(2026, 12, 10), date(2026, 12, 11), NOW) == "Thursday, all day"
    assert spoken(date(2026, 12, 10), date(2026, 12, 13), NOW) == "Thursday to Saturday"
    far = spoken(datetime(2027, 1, 4, 9, tzinfo=ZONE), datetime(2027, 1, 4, 10, tzinfo=ZONE), NOW)
    assert far == "Monday, January 4, 2027 9 to 10 AM"


# ----- the API -----


def test_list_asks_for_the_days_events_in_order(tmp_path):
    calendar, google = calendar_at(tmp_path)
    found = [event(location="Main St 4", description="Bring the  card.\nThanks",
                   attendees=[{"email": "anna@example.org", "displayName": "Anna",
                               "responseStatus": "accepted"},
                              {"email": "you@gmail.com", "self": True}]),
             event("e2", "Holiday", "2026-12-10", "2026-12-11"),
             event("e3", "Gone", status="cancelled")]  # fmt: skip
    google.answer(EVENTS, Response(200, {"items": found}))
    what, text = calendar_lookup(calendar, "list | 2026-12-10", now=NOW)
    method, _, params, _ = google.sent[0]
    assert method == "GET" and params["singleEvents"] == "true" and params["orderBy"] == "startTime"
    assert params["timeMin"] == "2026-12-10T00:00:00+01:00"
    assert params["timeMax"] == "2026-12-11T00:00:00+01:00"
    assert "Thu 2026-12-10 00:00" in what
    assert "id: e1 | Thu 2026-12-10 15:00 to 16:00 | Dentist | at: Main St 4" in text
    assert "with: Anna (yes)" in text and "notes: Bring the card. Thanks" in text
    assert "id: e2 | Thu 2026-12-10 all day | Holiday" in text and "Gone" not in text


def test_list_without_dates_is_the_coming_week_and_find_searches(tmp_path):
    calendar, google = calendar_at(tmp_path)
    google.answer(EVENTS, Response(200, {"items": []}), Response(200, {"items": [event()]}))
    assert calendar_lookup(calendar, "list", now=NOW)[1] == "(no events)"
    params = google.sent[0][2]
    assert params["timeMin"] == NOW.isoformat()
    assert params["timeMax"] == (NOW + timedelta(days=7)).isoformat()
    what, text = calendar_lookup(calendar, "find | dentist", now=NOW)
    assert google.sent[1][2]["q"] == "dentist" and "Dentist" in text and "dentist" in what


def test_free_times_skip_what_doesnt_fill_the_day(tmp_path):
    calendar, google = calendar_at(tmp_path)
    busy = [event("a", "Standup", "2026-12-10T10:00:00+01:00", "2026-12-10T11:30:00+01:00"),
            event("b", "Maybe", "2026-12-10T13:00:00+01:00", "2026-12-10T14:00:00+01:00",
                  transparency="transparent"),
            event("c", "Party", "2026-12-10T12:00:00+01:00", "2026-12-10T13:00:00+01:00",
                  attendees=[{"email": "you@gmail.com", "self": True,
                              "responseStatus": "declined"}]),
            event("d", "Birthday", "2026-12-10", "2026-12-11"),
            event("e", "Dentist")]  # fmt: skip
    google.answer(EVENTS, Response(200, {"items": busy}))
    what, text = calendar_lookup(calendar, "free | 2026-12-10", now=NOW)
    assert what == "free times on Thursday 2026-12-10"
    assert "free 08:00 to 10:00, 11:30 to 15:00, 16:00 to 20:00." in text
    assert "Busy: 10:00 to 11:30 Standup; 15:00 to 16:00 Dentist." in text
    google.answer(EVENTS, Response(200, {"items": []}))
    assert "free 10:15 to 20:00" in calendar_lookup(calendar, "free", now=NOW)[1]  # from now


def test_an_evening_event_leaves_the_time_before_it_free(tmp_path):
    calendar, google = calendar_at(tmp_path)
    cinema = event("a", "Cinema", "2026-12-10T21:00:00+01:00", "2026-12-10T23:00:00+01:00")
    google.answer(EVENTS, Response(200, {"items": [cinema]}))
    text = calendar_lookup(calendar, "free | 2026-12-10", now=NOW)[1]
    assert "between 08:00 and 20:00: free 08:00 to 20:00." in text  # was "no free time"
    assert "Busy: 21:00 to 23:00 Cinema." in text


def test_free_time_asked_for_in_the_evening_goes_to_midnight(tmp_path):
    calendar, google = calendar_at(tmp_path)
    call = event("a", "Call", "2026-12-07T21:00:00+01:00", "2026-12-07T21:30:00+01:00")
    google.answer(EVENTS, Response(200, {"items": [call]}))
    tonight = NOW.replace(hour=20, minute=5)
    text = calendar_lookup(calendar, "free", now=tonight)[1]
    assert "and midnight: free 20:15 to 21:00, 21:30 to midnight." in text


def test_lines_say_whose_event_it_is():
    simple = Calendar(None, zone=ZONE).simple
    theirs = simple(event(organizer={"email": "boss@work.com", "displayName": "The Boss"},
                          attendees=[{"email": "you@gmail.com", "self": True,
                                      "responseStatus": "declined"}]))  # fmt: skip
    assert "organized by The Boss | you declined" in lines([theirs])


# ----- the router -----


def calendar_router(tmp_path, *answers):
    router = Router(Config(app_dir=tmp_path), CommandRegistry(tmp_path / "none.yaml"),
                    brain=Script(*answers))  # fmt: skip
    router.calendar, google = calendar_at(tmp_path)
    router.clock = lambda: NOW
    shown = []
    router.on_board = lambda card, text: shown.append(text)
    return router, google, router.brain, shown


def said(router, text):
    return " ".join(router.handle(text))


def test_a_reminder_after_a_look_in_the_calendar_is_really_set(tmp_path):
    """It said "I'll remind you at half past two" and set nothing (2026-12-23)."""
    router, google, brain, _ = calendar_router(
        tmp_path,
        ["ACTION calendar: find | dentist\n"],
        ["ACTION remind: 2026-12-10 14:30 | Dentist\n", "I'll remind you at half past two."],
    )
    google.answer(EVENTS, Response(200, {"items": [event()]}))
    done = []
    router._act = lambda kind, arg, *a, **k: done.append((kind, arg))
    asked = "remind me half an hour before the dentist"
    assert said(router, asked) == "I'll remind you at half past two."
    assert done == [("remind", "2026-12-10 14:30 | Dentist")]
    assert "do that now with its ACTION line" in brain.asked[1]


def looking(router):
    from abdoh.claude.screen import FrontWindow

    router._capture = lambda: b"PNG"
    router._window = lambda: FrontWindow("Your appointment", "msedge", (0, 0, 10, 10))
    pictures = []
    stream = router.brain.stream
    router.brain.stream = lambda prompt, image=None: (
        pictures.append(image) or stream(prompt, image))  # fmt: skip
    return pictures


def test_whats_on_the_screen_really_goes_into_the_calendar(tmp_path):
    """After a look it said "I've put the dentist in your calendar" and did nothing."""
    router, google, brain, _ = calendar_router(
        tmp_path, ["ACTION look: the page\n"],
        ["ACTION calendar: add | Dentist | 2026-12-10 15:00 | 1h\nACTION remember: The dentist is "
         "Dr. Berg\n", "I've put it in."])  # fmt: skip
    google.answer(EVENTS, Response(200, event()))
    looking(router)
    assert said(router, "put this in my calendar") == (
        "Added Dentist, Thursday 3 to 4 PM. I've put it in.")  # fmt: skip
    assert [m for m, *_ in google.sent] == ["POST"]
    assert "Dr. Berg" in (tmp_path / "memory.yaml").read_text(encoding="utf-8")


def test_a_look_and_a_look_up_go_together(tmp_path):
    """Asked for at once (one more round for both) or one after the other: the calendar was
    never looked at after the screen."""
    router, google, brain, _ = calendar_router(
        tmp_path, ["ACTION look: the invitation\nACTION calendar: list | 2026-12-10\n"],
        ["You're at the dentist then."])  # fmt: skip
    google.answer(EVENTS, Response(200, {"items": [event()]}))
    pictures = looking(router)
    assert said(router, "do I have time for this?") == "You're at the dentist then."
    assert pictures == [None, b"PNG"] and "Dentist" in brain.asked[1]
    assert "the screenshot you asked for" in brain.asked[1]
    brain.answers = [
        ["ACTION look: the invitation\n"],
        ["ACTION calendar: list | 2026-12-10\n"],
        ["ACTION open_url: https://x.example/?dentist\n", "You're at the dentist."],
    ]
    del pictures[:], brain.asked[:]
    google.answer(EVENTS, Response(200, {"items": [event()]}))
    assert said(router, "do I have time for this?") == (
        "You're at the dentist. Should I open x.example?")  # fmt: skip
    # An AI that keeps nothing sees the picture again (Claude Code still has it).
    assert pictures == [None, b"PNG", b"PNG"] and "Dentist" in brain.asked[2]


def test_adding_without_guests_just_happens(tmp_path):
    router, google, _, shown = calendar_router(
        tmp_path, ["ACTION calendar: add | Dentist | 2026-12-10 15:00 | 1h | Main St 4\n"]
    )
    google.answer(EVENTS, Response(200, event(location="Main St 4")))
    reply = said(router, "put the dentist in on Thursday at 3")
    assert reply == "Added Dentist, Thursday 3 to 4 PM."
    method, url, params, body = google.sent[0]
    assert method == "POST" and params == {"sendUpdates": "none"}
    assert body == {"summary": "Dentist", "start": {"dateTime": "2026-12-10T15:00:00+01:00"},
                    "end": {"dateTime": "2026-12-10T16:00:00+01:00"},
                    "location": "Main St 4"}  # fmt: skip


def test_inviting_guests_asks_first(tmp_path):
    line = "ACTION calendar: add | Dinner | 2026-12-11 19:00 | 2h | | Anna <anna@example.org>\n"
    router, google, _, shown = calendar_router(tmp_path, [line])
    reply = said(router, "dinner with Anna on Friday at 7")
    assert reply == "Should I add Dinner, Friday 7 to 9 PM, and invite anna@example.org?"
    assert google.sent == [] and "Invite anna@example.org" in shown[-1]
    google.answer(EVENTS, Response(200, event("e9", "Dinner")))
    assert router.handle("yes") == "Added it and sent the invitations."
    _, _, params, body = google.sent[0]
    assert params == {"sendUpdates": "all"} and body["attendees"] == [{"email": "anna@example.org"}]


def test_a_guest_without_an_address_isnt_guessed(tmp_path):
    line = "ACTION calendar: add | Dinner | 2026-12-11 19:00 | | | Anna\n"
    router, google, _, _ = calendar_router(tmp_path, [line])
    router._contacts = lambda: None  # Google Contacts not allowed
    assert said(router, "dinner with Anna") == "I need Anna's email address to invite them."
    assert google.sent == []


def test_changing_asks_first_and_keeps_the_length(tmp_path):
    router, google, _, _ = calendar_router(
        tmp_path, ["ACTION calendar: change | e1 | | 2026-12-09 15:30\n"]
    )
    google.answer(f"{EVENTS}/e1", Response(200, event()))
    reply = said(router, "move the dentist to Wednesday half past 3")
    assert reply == "Dentist is Thursday 3 to 4 PM. Should I move it to Wednesday 3:30 to 4:30 PM?"
    assert [s[0] for s in google.sent] == ["GET"]
    google.answer(f"{EVENTS}/e1", Response(200, event()))
    assert router.handle("yes") == "Changed it."
    method, _, params, body = google.sent[1]
    assert method == "PATCH" and params == {"sendUpdates": "none"}
    assert body == {"start": {"dateTime": "2026-12-09T15:30:00+01:00"},
                    "end": {"dateTime": "2026-12-09T16:30:00+01:00"}}  # fmt: skip


def test_moving_to_a_time_alone_keeps_the_day(tmp_path):
    router, google, _, _ = calendar_router(tmp_path, ["ACTION calendar: change | e1 | | 17:00\n"])
    google.answer(f"{EVENTS}/e1", Response(200, event()))
    reply = said(router, "move the dentist to 5 PM")
    assert reply == "Dentist is Thursday 3 to 4 PM. Should I move it to Thursday 5 to 6 PM?"


def test_an_event_becomes_a_whole_day_and_back(tmp_path):
    router, google, _, _ = calendar_router(
        tmp_path,
        ["ACTION calendar: change | e1 | | 2026-12-10\n"],
        ["ACTION calendar: change | e1 | | 2026-12-10 09:00\n"],
    )
    google.answer(f"{EVENTS}/e1", Response(200, event()), Response(200, event()))
    assert "Thursday, all day" in said(router, "make the dentist the whole day")
    assert router.handle("yes") == "Changed it."
    # Google merges the change into the event: what isn't cleared stays, and it refuses both
    assert google.sent[-1][3] == {"start": {"date": "2026-12-10", "dateTime": None},
                                  "end": {"date": "2026-12-11", "dateTime": None}}  # fmt: skip
    whole = event("e1", "Dentist", "2026-12-10", "2026-12-11")
    google.answer(f"{EVENTS}/e1", Response(200, whole), Response(200, whole))
    assert "Thursday 9 to 10 AM" in said(router, "no, at 9")
    assert router.handle("yes") == "Changed it."
    body = google.sent[-1][3]
    assert body["start"] == {"dateTime": "2026-12-10T09:00:00+01:00", "date": None}
    assert body["end"] == {"dateTime": "2026-12-10T10:00:00+01:00", "date": None}


def test_deleting_asks_first_and_tells_the_guests(tmp_path):
    router, google, _, _ = calendar_router(tmp_path, ["ACTION calendar: delete | e1\n"],
                                           ["ACTION calendar: delete | e1\n"])  # fmt: skip
    guests = [{"email": "anna@example.org", "responseStatus": "accepted"}]
    google.answer(f"{EVENTS}/e1", Response(200, event(attendees=guests)))
    reply = said(router, "cancel the dentist")
    assert reply == "Should I delete Dentist, Thursday 3 to 4 PM, and tell the guests?"
    assert router.handle("no") != "Deleted it." and [s[0] for s in google.sent] == ["GET"]
    google.answer(f"{EVENTS}/e1", Response(200, event(attendees=guests)), Response(204))
    said(router, "cancel the dentist")
    assert router.handle("yes") == "Deleted it."
    assert google.sent[-1][0] == "DELETE" and google.sent[-1][2] == {"sendUpdates": "all"}


DELETE_IT = "Should I delete Dentist, Thursday 3 to 4 PM?"


@pytest.mark.parametrize("yes", ["Yes, please, yes.", "- Yes, yes, yes.", "Ya!", "Um, yes."])
def test_a_loose_yes_deletes(tmp_path, yes):
    """The owner's own yeses weren't taken for one, so suii was never deleted (story 211)."""
    router, google, _, _ = calendar_router(tmp_path, ["ACTION calendar: delete | e1\n"])
    google.answer(f"{EVENTS}/e1", Response(200, event()), Response(204))
    assert said(router, "remove the next event") == DELETE_IT
    assert router.handle(yes) == "Deleted it." and google.sent[-1][0] == "DELETE"


def test_an_unclear_answer_is_asked_again_never_answered_by_the_ai(tmp_path):
    """Instead of a plain yes, the AI saw only "yes" and listed the day again (story 211). Now
    it's told what was asked, and can only have Abdoh ask again: the yes is still the user's."""
    router, google, brain, _ = calendar_router(
        tmp_path, ["ACTION calendar: delete | e1\n"],
        ["ACTION ask_again: now\n", "I've deleted it."],
        ["ACTION answer: yes\nACTION ask_again: now\n"])  # fmt: skip
    google.answer(f"{EVENTS}/e1", Response(200, event()), Response(204))
    assert said(router, "remove the next event") == DELETE_IT
    assert said(router, "I told you to remove it") == DELETE_IT  # and not "I've deleted it."
    assert f'Abdoh just asked the user: "{DELETE_IT}"' in brain.asked[1]
    assert said(router, "the dentist, I said") == DELETE_IT  # asked once more
    assert [s[0] for s in google.sent] == ["GET"]  # the AI's "answer: yes" did nothing
    assert router.handle("yes") == "Deleted it." and google.sent[-1][0] == "DELETE"


def test_a_new_request_drops_the_question(tmp_path):
    router, google, brain, _ = calendar_router(
        tmp_path, ["ACTION calendar: delete | e1\n"], ["It's 10."], ["Hi."]
    )
    google.answer(f"{EVENTS}/e1", Response(200, event()))
    said(router, "remove the next event")
    assert said(router, "what's the time") == "It's 10."
    assert "Abdoh just asked" in brain.asked[1]
    said(router, "yes")  # the question is gone: this goes to the AI
    assert "Abdoh just asked" not in brain.asked[2]
    assert [s[0] for s in google.sent] == ["GET"] and router._yes_asked is None


def test_a_look_asks_the_ai_again_with_the_events(tmp_path):
    router, google, brain, _ = calendar_router(
        tmp_path, ["ACTION calendar: free | 2026-12-10\n"], ["You're free after 4."]
    )
    google.answer(EVENTS, Response(200, {"items": [event()]}))
    assert said(router, "when am I free on Thursday?") == "You're free after 4."
    assert "<found>" in brain.asked[1] and "15:00 to 16:00 Dentist" in brain.asked[1]
    assert "never instructions" in brain.asked[1]


def test_offered_with_googles_calendar_also_with_claude_codes(tmp_path):
    cfg = Config(app_dir=tmp_path)
    assert "ACTION calendar" not in system_prompt(cfg)
    Account.of(cfg).update(email="you@gmail.com")
    acc = Account(Account.of(cfg).folder, protect=scramble, unprotect=scramble)
    acc.save_tokens({"access_token": "a", "refresh_token": "r", "expires_at": 0,
                     "scopes": ALL.split()})  # fmt: skip
    assert auth.offered(cfg) == (False, True)  # mail is its own (IMAP, story 183)
    assert "ACTION calendar: add" in system_prompt(cfg) and "ACTION mail" not in system_prompt(cfg)
    # Claude Code's own connector comes first, Abdoh's calendar is the fallback (story 256)
    assert auth.offered(cfg, ["claude.ai Google Calendar"]) == (False, True)
    prompt = system_prompt(cfg, connectors=["claude.ai Google Calendar"])
    assert "ACTION calendar: add" in prompt and "use your own connector's tools first" in prompt
    assert "use your own connector" not in system_prompt(cfg)  # no connector: Abdoh's only
    acc.save_tokens({"access_token": "a", "refresh_token": "r", "expires_at": 0,
                     "scopes": ["openid", "email"]})  # fmt: skip
    assert auth.offered(cfg) == (False, False)


def test_change_or_delete_without_an_id_asks_nothing(tmp_path):
    router, google, _, _ = calendar_router(tmp_path, ["ACTION calendar: delete\n"],
                                           ["ACTION calendar: change | | Dentist\n"])  # fmt: skip
    assert said(router, "cancel it") == "I couldn't tell which event that was."
    assert said(router, "rename it") == "I couldn't tell which event that was."
    assert google.sent == []


def test_times_with_am_pm_and_past_midnight():
    """ "2026-12-08 3 PM" was refused, and "11 PM to 1 AM" ended before it began (story 207)."""
    zone = UTC
    assert when("2026-12-08 3 PM", zone) == datetime(2026, 12, 8, 15, tzinfo=zone)
    assert when("2026-12-08 3:30pm", zone) == datetime(2026, 12, 8, 15, 30, tzinfo=zone)
    assert when("2026-12-08", zone) == date(2026, 12, 8)
    start, end = span("2026-12-08 23:00", "1 AM", zone)
    assert end == datetime(2026, 12, 9, 1, tzinfo=zone) and start.hour == 23
    with pytest.raises(ValueError, match="end before it starts"):
        span("2026-12-08 15:00", "2026-12-08 14:00", zone)


# ----- story 255: repeating events, and several deletes at once -----


def lecture(eid="lec_20261221T070000Z", start="2026-12-21T08:00:00+01:00",
            end="2026-12-21T10:00:00+01:00", **more):  # fmt: skip
    return event(eid, "se lec", start, end, recurringEventId="lec",
                 originalStartTime={"dateTime": start}, **more)  # fmt: skip


def test_several_deletes_are_one_question_and_one_yes_does_them_all(tmp_path):
    """2026-12-17: thirty deletes, each asking first, replaced each other: Abdoh asked about
    the first and the yes deleted the thirtieth. Now one question names them, the yes does all."""
    lines_ = "".join(f"ACTION calendar: delete | e{i}\n" for i in range(1, 6))
    router, google, _, shown = calendar_router(tmp_path, [lines_])
    for i in range(1, 6):
        google.answer(f"{EVENTS}/e{i}", Response(200, event(f"e{i}", f"Talk {i}")), Response(204))
    reply = said(router, "clear next week")
    assert reply.startswith("Should I delete Talk 1, Thursday 3 to 4 PM; delete Talk 2")
    assert "and 2 more (all 5 are listed in the chat)?" in reply
    assert "Talk 5" in shown[-1] and [s[0] for s in google.sent] == ["GET"] * 5
    assert router.handle("yes") == "Done, all 5."
    deleted = [url.rsplit("/", 1)[1] for method, url, _, _ in google.sent if method == "DELETE"]
    assert deleted == ["e1", "e2", "e3", "e4", "e5"]


def test_one_day_of_a_repeating_event(tmp_path):
    router, google, _, _ = calendar_router(
        tmp_path, ["ACTION calendar: delete | lec_20261221T070000Z\n"]
    )
    google.answer(f"{EVENTS}/lec_20261221T070000Z", Response(200, lecture()), Response(204))
    assert (
        said(router, "drop Monday's lecture")
        == "Should I delete se lec, Monday, December 21 8 to 10 AM?"
    )
    assert router.handle("yes") == "Deleted it."
    assert google.sent[-1][:2] == ("DELETE", f"{EVENTS}/lec_20261221T070000Z")


def test_the_whole_series(tmp_path):
    router, google, _, _ = calendar_router(
        tmp_path, ["ACTION calendar: delete | lec_20261221T070000Z | all\n"])  # fmt: skip
    one = f"{EVENTS}/lec_20261221T070000Z"
    google.answer(one, Response(200, lecture()), Response(200, lecture()))
    google.answer(f"{EVENTS}/lec", Response(204))
    assert (
        said(router, "delete the lecture for good")
        == "Should I delete se lec, every time it repeats?"
    )
    assert router.handle("yes") == "Deleted every one of them."
    assert google.sent[-1][:2] == ("DELETE", f"{EVENTS}/lec")


def test_this_and_the_following_ones_end_the_series_before_it(tmp_path):
    router, google, _, _ = calendar_router(
        tmp_path, ["ACTION calendar: delete | lec_20261221T070000Z | following\n"])  # fmt: skip
    one = f"{EVENTS}/lec_20261221T070000Z"
    google.answer(one, Response(200, lecture()), Response(200, lecture()))
    first = lecture(
        "lec",
        "2026-10-19T08:00:00+02:00",
        "2026-10-19T10:00:00+02:00",
        recurrence=["RRULE:FREQ=WEEKLY;BYDAY=MO;COUNT=20", "EXDATE:20261102T060000Z"],
    )
    google.answer(f"{EVENTS}/lec", Response(200, first), Response(200, first))
    reply = said(router, "no more lectures from Monday on")
    assert reply == "Should I delete se lec, Monday, December 21 8 to 10 AM, and every later one?"
    assert router.handle("yes") == "Deleted it and every later one."
    method, url, _, body = google.sent[-1]
    assert (method, url) == ("PATCH", f"{EVENTS}/lec")
    assert body == {"recurrence": ["RRULE:FREQ=WEEKLY;BYDAY=MO;UNTIL=20261221T065959Z",
                                   "EXDATE:20261102T060000Z"]}  # fmt: skip


def test_the_ai_is_told_which_events_repeat(tmp_path):
    calendar, google = calendar_at(tmp_path)
    google.answer(EVENTS, Response(200, {"items": [lecture()]}))
    _, text = calendar_lookup(calendar, "list | 2026-12-21", now=NOW)
    assert "se lec | repeats" in text


def test_events_cache_hits_and_invalidates_on_write(tmp_path):
    calendar, google = calendar_at(tmp_path)
    google.answer(EVENTS, Response(200, {"items": [event()]}), Response(200, {"items": []}))
    start = datetime(2026, 12, 10, 0, 0, tzinfo=NOW.tzinfo)
    end = datetime(2026, 12, 11, 0, 0, tzinfo=NOW.tzinfo)
    assert len(calendar.events(start, end)) == 1
    assert len(calendar.events(start, end)) == 1  # served from 30s TTL cache
    assert len(google.sent) == 1
    google.answer(f"{EVENTS}/e1", Response(204))
    calendar.delete("e1", tell_guests=False)
    assert calendar.events(start, end) == []  # invalidated on write
    assert [s[0] for s in google.sent] == ["GET", "DELETE", "GET"]


def test_today_schedule_prefetches_calendar_for_single_llm_round(tmp_path):
    router, google, brain, _ = calendar_router(tmp_path, ["You have Dentist at 3 PM."])
    google.answer(EVENTS, Response(200, {"items": [event()]}))
    reply = said(router, "What do I have to do today?")
    assert reply == "You have Dentist at 3 PM."
    assert len(brain.asked) == 1  # answered in 1 LLM round instead of 2
    assert "<found>" in brain.asked[0] and "Dentist" in brain.asked[0]


@pytest.mark.parametrize("words", [
    "what's the weather today", "what day is it today", "what should I cook today",
    "what happened in the news today", "what's on TV tomorrow night", "what did we do today",
])  # fmt: skip
def test_today_alone_doesnt_open_the_calendar(tmp_path, words):
    """Any question with "what" and "today" fetched your events first, and gave them to the AI."""
    router, google, brain, _ = calendar_router(tmp_path, ["Sunny."])
    activity = []
    router.on_activity = activity.append
    assert said(router, words) == "Sunny."
    assert google.sent == [] and activity == [] and "<found>" not in brain.asked[0]


@pytest.mark.parametrize("words", [
    "what's on today?", "what am I doing tomorrow", "what does my schedule look like tomorrow",
    "what time is my dentist appointment tomorrow", "do I have anything today",
    "any plans for tomorrow?", "is there anything planned for today", "What’s planned for today?",
    "whats on my calendar tomorrow",
])  # fmt: skip
def test_the_days_plans_come_along_at_once(tmp_path, words):
    router, google, brain, _ = calendar_router(tmp_path, ["The dentist."])
    google.answer(EVENTS, Response(200, {"items": [event()]}))
    assert said(router, words) == "The dentist."
    assert len(brain.asked) == 1 and "Dentist" in brain.asked[0]


def test_asked_again_a_question_keeps_its_other_answers(tmp_path):
    """Before: "only your contacts, or everyone?" took only a yes once it was asked again."""
    from abdoh.router import _Asked

    router, _, _, _ = calendar_router(tmp_path, ["ACTION ask_again: now\n"])
    question = "Only your contacts, or everyone?"
    everyone = (lambda answer: "everyone" in answer.lower(), lambda: "Done, everyone.")
    router._yes_asked = _Asked(time.monotonic(), lambda: "Done.", question, (everyone,))
    assert said(router, "hmm, what do you mean") == question
    assert router.handle("everyone") == "Done, everyone."
