"""Tests for presence-aware notification delivery and Morning Brief deadlines (Story 229)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from abdoh.brief import Brief
from abdoh.notify import Notifier
from abdoh.routines import RoutineAlert

TZ = timezone(timedelta(hours=2))


def test_notifier_routes_laptop_vs_phone_and_quiet_hours():
    spoken = []
    pushed = []
    cards = []
    away_flag = [False]

    notifier = Notifier(
        is_away=lambda: away_flag[0],
        say_later=lambda text, sound="", board="": spoken.append((text, sound, board)),
        to_phones=lambda text, title, tag="", force=False: pushed.append((text, title, tag, force)),
        emit_card=cards.append,
        quiet_hours=lambda: "23:00-07:30",
        allow_phone=lambda: True,
    )

    day = datetime(2026, 5, 10, 14, 0, tzinfo=TZ)
    night = datetime(2026, 5, 10, 23, 45, tzinfo=TZ)

    normal = RoutineAlert(
        routine_id="r1",
        routine_name="CMS",
        kind="new",
        title="New: Sheet 3",
        message="New item in CMS: Sheet 3.",
        urgency="normal",
    )
    urgent = RoutineAlert(
        routine_id="r1",
        routine_name="CMS",
        kind="needs_login",
        title="Sign in required: CMS",
        message="CMS was paused because the site needs sign-in again.",
        urgency="urgent",
        site_url="https://cms.sic.saarland/",
    )

    # 1. Active at laptop during day -> say_later with board
    assert notifier.deliver(normal, now=day) == "laptop"
    assert len(spoken) == 1 and spoken[0][1] == "notice" and "Sheet 3" in spoken[0][2]
    assert len(pushed) == 0

    # 2. Normal alert during quiet hours -> deferred
    assert notifier.deliver(normal, now=night) == "quiet"
    assert len(spoken) == 1

    # 3. Urgent alert during quiet hours while away -> phone push with force=True
    away_flag[0] = True
    assert notifier.deliver(urgent, now=night) == "phone"
    assert len(pushed) == 1 and pushed[0][3] is True
    assert "Sign in again" in cards[-1]["board"]


def test_brief_includes_upcoming_deadlines(tmp_path):
    brief = Brief(lambda: "08:00", tmp_path)
    text = brief.note(
        reminders=["10:00 Dentist"],
        mail=False,
        calendar=False,
        today=date(2026, 5, 10),
        deadlines=["ML Sheet 3 (due tomorrow 23:59)"],
    )
    assert "Upcoming tracked deadlines: ML Sheet 3 (due tomorrow 23:59)" in text
    assert "10:00 Dentist" in text
