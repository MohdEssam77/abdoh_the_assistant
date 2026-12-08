"""Story 190: a brief of the day, by itself (abdoh/brief.py and the daemon)."""

import threading
from datetime import date, datetime, time, timedelta

import pytest
from test_keep_listening import make_daemon

from abdoh.brief import ASK, Brief, due_today, parse_time
from abdoh.settings import SettingsError, save_settings

MORNING = datetime(2026, 12, 8, 7, 30)
LATER = datetime(2026, 12, 8, 9, 15)
TOMORROW = datetime(2026, 12, 9, 8, 5)


def test_times():
    assert parse_time("08:00") == time(8) and parse_time("7") == time(7)
    assert parse_time(" 18:45 ") == time(18, 45)
    assert parse_time("") is None and parse_time("25:00") is None and parse_time("soon") is None


def test_once_a_day_after_its_time(tmp_path):
    brief = Brief(lambda: "08:00", tmp_path)
    assert not brief.due(MORNING)  # not yet
    assert brief.due(LATER)
    brief.given(LATER)
    assert not brief.due(LATER)
    assert not Brief(lambda: "08:00", tmp_path).due(LATER)  # a restart: still given today
    assert brief.due(TOMORROW)


def test_off_is_never_due(tmp_path):
    assert not Brief(lambda: "", tmp_path).due(LATER)


def test_what_claude_is_told(tmp_path):
    brief = Brief(lambda: "08:00", tmp_path)
    note = brief.note(["14:30 call the bank"], mail=True, calendar=True, today=date(2026, 12, 8))
    assert "ACTION calendar: list | 2026-12-08" in note
    assert "ACTION mail: search | is:unread newer_than:1d" in note
    assert "14:30 call the bank" in note and "08:00" in note
    alone = brief.note([], mail=False, calendar=False, today=date(2026, 12, 8))
    assert "ACTION" not in alone and "aren't connected" in alone and "none" in alone


def test_reminders_due_today():
    pending = [
        (datetime(2026, 12, 8, 14, 30), "call the bank"),
        (datetime(2026, 12, 8, 8, 0), "gone already"),
        (datetime(2026, 12, 17, 10, 0), "call my sister"),
        (datetime(2026, 12, 8, 11, 0), "water the plants"),
    ]
    assert due_today(pending, LATER) == ["11:00 water the plants", "14:30 call the bank"]


def test_the_setting_takes_a_time_or_nothing(tmp_path):
    assert save_settings(tmp_path, {"morning_brief": "7:05"}).morning_brief == "07:05"
    assert save_settings(tmp_path, {"morning_brief": ""}).morning_brief == ""
    with pytest.raises(SettingsError):
        save_settings(tmp_path, {"morning_brief": "early"})


# ----- the daemon -----


def test_the_first_request_after_the_time_brings_the_brief(tmp_path, monkeypatch):
    daemon, _ = make_daemon(tmp_path)
    daemon.cfg.morning_brief = "00:00"
    monkeypatch.setattr("abdoh.brief.WINDOW", timedelta(hours=25))  # any time of day
    told = []
    monkeypatch.setattr(daemon.router, "note_next", told.append)
    daemon.router.handle = lambda text, **kw: "Okay."
    daemon.handle_text("good morning")
    daemon.handle_text("and the weather?")
    assert len(told) == 1 and "morning brief" in told[0]


def test_not_from_the_phone(tmp_path, monkeypatch):
    daemon, _ = make_daemon(tmp_path)
    daemon.cfg.morning_brief = "00:00"
    monkeypatch.setattr("abdoh.brief.WINDOW", timedelta(hours=25))  # any time of day
    told = []
    monkeypatch.setattr(daemon.router, "note_next", told.append)
    daemon.router.handle = lambda text, **kw: "Okay."
    daemon.handle_text("hi", phone=True)
    assert told == []


def test_spoken_at_the_time_only_when_free(tmp_path, monkeypatch):
    daemon, _ = make_daemon(tmp_path)
    daemon.cfg.morning_brief = "00:00"
    monkeypatch.setattr("abdoh.brief.WINDOW", timedelta(hours=25))  # any time of day
    asked = []
    monkeypatch.setattr(daemon, "handle_text", lambda text: asked.append(text))
    daemon._brief_by_itself()
    assert asked == []  # morning_brief_spoken is off
    daemon.cfg.morning_brief_spoken = True
    with daemon._handle_lock:
        daemon._brief_by_itself()  # busy answering
    daemon._brief_by_itself()
    for thread in threading.enumerate():
        if thread.name == "morning-brief":
            thread.join(5)
    assert asked == [ASK]


def test_not_late_at_night(tmp_path):
    brief = Brief(lambda: "08:00", tmp_path)
    assert brief.due(datetime(2026, 12, 8, 19, 59))
    assert not brief.due(datetime(2026, 12, 8, 20, 0))
