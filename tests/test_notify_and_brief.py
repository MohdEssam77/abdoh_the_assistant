"""How a routine's news reaches the user, and deadlines in the Morning Brief (story 229)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from abdoh.brief import Brief
from abdoh.notify import Notifier
from abdoh.routines import RoutineAlert

TZ = timezone(timedelta(hours=2))
DAY = datetime(2026, 5, 10, 14, 0, tzinfo=TZ)
NIGHT = datetime(2026, 5, 10, 23, 45, tzinfo=TZ)
MORNING = datetime(2026, 5, 11, 8, 0, tzinfo=TZ)

NEW = RoutineAlert("r1", "CMS", "new", "New: Sheet 3", "New in CMS: ML: Sheet 3.")
SIGN_IN = RoutineAlert("r1", "CMS", "needs_login", "Sign in again: CMS", "I paused “CMS”.",
                       "urgent", "https://cms.sic.saarland/")  # fmt: skip


class Out:
    """Where the notifier's words went."""

    def __init__(self, away=False, voice=True, phone=True):
        self.away, self.voice, self.phone = away, voice, phone
        self.spoken, self.pushed, self.cards = [], [], []

    def notifier(self, folder=None):
        return Notifier(
            is_away=lambda: self.away,
            say_later=lambda text, sound="": self.spoken.append((text, sound)),
            to_phones=lambda text, title, tag="", force=False: self.pushed.append((title, force)),
            show_card=self.cards.append,
            quiet_hours=lambda: "23:00-07:30",
            allow_phone=lambda: self.phone,
            voice_on=lambda: self.voice,
            folder=folder,
        )


def test_at_the_laptop_abdoh_says_it_and_the_phone_hears_it_too():
    out = Out()
    assert out.notifier().deliver(NEW, now=DAY) == "laptop"
    assert out.spoken == [("New in CMS: ML: Sheet 3.", "notice")]
    assert out.cards == []  # say_later shows it in the chat already
    assert out.pushed == [("New: Sheet 3", True)]  # story 246: maybe they aren't at the laptop
    out = Out(phone=False)
    out.notifier().deliver(NEW, now=DAY)
    assert out.pushed == [] and out.spoken  # routines_to_phone off: only said


def test_away_it_goes_to_the_phone_and_waits_in_the_chat():
    out = Out(away=True)
    assert out.notifier().deliver(NEW, now=DAY) == "phone"
    assert out.pushed == [("New: Sheet 3", True)]  # past the phone's own quiet setting
    assert "**New: Sheet 3**" in out.cards[0]["text"] and out.spoken == []
    out = Out(away=True, phone=False)
    out.notifier().deliver(NEW, now=DAY)
    assert out.pushed == [] and out.cards  # routines_to_phone off: only the chat


def test_with_the_voice_off_the_phone_hears_it_too():
    out = Out(voice=False)
    assert out.notifier().deliver(NEW, now=DAY) == "laptop"
    assert out.pushed == [("New: Sheet 3", True)]


def test_quiet_hours_keep_it_for_the_morning_even_across_a_restart(tmp_path):
    out = Out()
    night = out.notifier(tmp_path)
    assert night.deliver(NEW, now=NIGHT) == "later"
    assert night.deliver(NEW, now=NIGHT) == "later"
    assert out.spoken == [] and night.flush(now=NIGHT) == ""  # still quiet
    morning = out.notifier(tmp_path)  # Abdoh restarted overnight
    assert morning.waiting() == 2
    assert morning.flush(now=MORNING) == "laptop"
    assert out.spoken == [("2 updates from your routines while it was quiet", "notice")]
    assert out.cards[0]["kind"] == "digest" and out.cards[0]["text"].count("- New in CMS") == 2
    assert morning.waiting() == 0 and out.notifier(tmp_path).waiting() == 0


def test_an_urgent_one_comes_at_night_with_how_to_fix_it():
    out = Out()
    assert out.notifier().deliver(SIGN_IN, now=NIGHT) == "laptop"
    assert out.spoken == [("I paused “CMS”.", "notice")]
    assert "press **Sign in again**" in out.cards[0]["text"]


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
