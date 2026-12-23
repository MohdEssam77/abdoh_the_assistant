"""Routines: standing orders that remember what they saw (ABDOH_EPIC_16.md, story 228)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

from abdoh.routines import (
    RoutineCheckResult,
    RoutinesStore,
    TrackedItem,
    ask_with_lookups,
    compute_next_at,
    extract_prompt,
    in_quiet_hours,
    item_key,
    parse_due_date,
    parse_items,
    valid_quiet_hours,
)

TZ = timezone(timedelta(hours=2))


def local(*args) -> datetime:
    """A wall-clock time on this computer (whatever its time zone): what Abdoh reads dates as."""
    return datetime(*args).astimezone()


NOW = local(2026, 5, 10, 12, 0)


def test_german_dates_are_day_then_month():
    assert parse_due_date("05.06.2026 14:00", now=NOW) == local(2026, 6, 5, 14, 0)
    assert parse_due_date("05.06.", now=NOW) == local(2026, 6, 5, 23, 59)
    assert parse_due_date("Fr, 05.06. um 9:30 Uhr", now=NOW).hour == 9
    assert parse_due_date("15.01.", now=NOW).year == 2027  # past: the next one
    assert parse_due_date("08.05.", now=NOW).year == 2026  # two days ago: still this one
    assert parse_due_date("2026-05-15", now=NOW) == local(2026, 5, 15, 23, 59)
    assert parse_due_date("2026-05-15T10:00:00Z", now=NOW) == datetime(2026, 5, 15, 10, 0,
                                                                       tzinfo=UTC)  # fmt: skip
    assert parse_due_date("31.02.2026", now=NOW) is None
    assert parse_due_date("soon", now=NOW) is None


def test_a_deadline_across_the_summer_time_change_keeps_its_hour():
    # Read in March (winter time) a deadline in April (summer time): 14:00 there, not 15:00
    due = parse_due_date("05.04. 14:00", now=local(2026, 3, 20, 12, 0))
    assert due == local(2026, 4, 5, 14, 0) and due.hour == 14
    # "daily 08:00" the night the clocks change still comes at 08:00
    sunday = datetime.fromtimestamp(
        compute_next_at("daily 08:00", local(2026, 3, 28, 12).timestamp())
    )
    assert (sunday.day, sunday.hour) == (29, 8)


def test_quiet_hours():
    assert in_quiet_hours(datetime(2026, 5, 10, 23, 30, tzinfo=TZ), "23:00-07:30")
    assert in_quiet_hours(datetime(2026, 5, 11, 6, 15, tzinfo=TZ), "23:00-07:30")
    assert not in_quiet_hours(datetime(2026, 5, 11, 14, 0, tzinfo=TZ), "23:00-07:30")
    assert not in_quiet_hours(NOW, "")
    assert valid_quiet_hours("") and valid_quiet_hours("22:00-06:00")
    assert not valid_quiet_hours("late") and not valid_quiet_hours("25:00-07:00")


def test_schedules():
    ref = NOW.timestamp()
    assert compute_next_at("every 2h", ref) - ref == 7200
    assert compute_next_at("every 5m", ref) - ref == 15 * 60  # at most every 15 minutes
    daily = datetime.fromtimestamp(compute_next_at("daily 08:00", ref)).astimezone()
    assert (daily.hour, daily.minute) == (8, 0) and daily.timestamp() > ref
    friday = datetime(2026, 5, 15, 20, 0).astimezone().timestamp()
    monday = datetime.fromtimestamp(compute_next_at("weekdays 19:00", friday))
    assert monday.weekday() == 0


def item(title="Sheet 1", due=None, course="ML"):
    return TrackedItem(id=item_key(course, title), title=title, course=course,
                       due_at=due.isoformat() if due else "")  # fmt: skip


def check(*items):
    return lambda _r, _s: RoutineCheckResult(ok=True, items=list(items))


def test_the_first_check_learns_then_news_comes_once(tmp_path):
    store = RoutinesStore(tmp_path, now=lambda: NOW.timestamp())
    r = store.add("CMS deadlines", sources=["browser:cms"])
    far = NOW + timedelta(days=10)
    assert store.run_routine(r.id, check(item("Sheet 1", far)), now=NOW) == []  # learned
    assert "Tracking 1 item" in store.get(r.id).last_summary
    later = NOW + timedelta(hours=2)
    alerts = store.run_routine(r.id, check(item("Sheet 1", far), item("Sheet 2", far)), now=later)
    assert [a.kind for a in alerts] == ["new"]
    assert (
        store.run_routine(r.id, check(item("Sheet 1", far), item("Sheet 2", far)), now=later) == []
    )


def test_lead_times_and_a_moved_deadline(tmp_path):
    store = RoutinesStore(tmp_path, now=lambda: NOW.timestamp())
    r = store.add("CMS deadlines")
    due = NOW + timedelta(hours=36)
    first = store.run_routine(r.id, check(item(due=due)), now=NOW)
    assert [a.kind for a in first] == ["due_48h"]  # even on the first check
    # The page didn't change (no items read): the 6-hour alert still comes, once
    unchanged = lambda _r, _s: RoutineCheckResult(ok=True, content_hash="same")  # noqa: E731
    at = due - timedelta(hours=5)
    assert [a.kind for a in store.run_routine(r.id, unchanged, now=at)] == ["due_6h"]
    assert store.run_routine(r.id, unchanged, now=at + timedelta(minutes=30)) == []
    # The same deadline written differently isn't a move; a real one is (and re-arms)
    same = (due.astimezone(UTC)).isoformat()
    assert store.run_routine(r.id, check(item(due=datetime.fromisoformat(same))), now=at) == []
    moved = due + timedelta(days=3)
    kinds = [a.kind for a in store.run_routine(r.id, check(item(due=moved)), now=at)]
    assert kinds == ["moved"]
    soon = at + timedelta(days=2)
    assert [a.kind for a in store.run_routine(r.id, unchanged, now=soon)] == ["due_48h"]


def test_an_item_missing_once_isnt_new_when_it_comes_back(tmp_path):
    store = RoutinesStore(tmp_path, now=lambda: NOW.timestamp())
    r = store.add("CMS")
    far = NOW + timedelta(days=10)
    store.run_routine(r.id, check(item("A", far), item("B", far)), now=NOW)
    assert store.run_routine(r.id, check(item("A", far)), now=NOW + timedelta(hours=2)) == []
    assert store.run_routine(r.id, check(item("A", far), item("B", far)),
                             now=NOW + timedelta(hours=4)) == []  # fmt: skip
    deadlines = store.all_upcoming_deadlines(now=NOW)
    assert [d["title"] for d in deadlines] == ["A", "B"]
    # Long past due: forgotten
    store.run_routine(r.id, check(), now=far + timedelta(days=15))
    assert store.load_state(r.id).known_items == []


def test_a_failed_check_is_tried_again_and_a_waiting_one_soon(tmp_path):
    clock = [NOW.timestamp()]
    store = RoutinesStore(tmp_path, now=lambda: clock[0])
    r = store.add("CMS")

    def boom(_r, _s):
        raise OSError("no network")

    store.run_routine(r.id, boom, now=NOW)
    assert store.get(r.id).status == "error"
    clock[0] += 3 * 3600
    assert [x.id for x in store.due_routines()] == [r.id]  # not stuck
    store.run_routine(r.id, lambda _r, _s: RoutineCheckResult(deferred=True), now=NOW)
    assert store.get(r.id).next_at - NOW.timestamp() == 600
    store.run_routine(r.id, check(), now=NOW)
    assert store.get(r.id).status == "active"


def test_a_daily_check_that_couldnt_run_is_tried_again_soon(tmp_path):
    """No internet at 8:00: the next try is in half an hour, not tomorrow."""
    clock = [NOW.timestamp()]
    store = RoutinesStore(tmp_path, now=lambda: clock[0])
    r = store.add("the exam office's mail", schedule="daily 08:00")

    def boom(_r, _s):
        raise OSError("no network")

    waits = []
    for _ in range(3):
        assert store.run_routine(r.id, boom, now=datetime.fromtimestamp(clock[0])) == []
        waits.append(store.get(r.id).next_at - clock[0])
        clock[0] = store.get(r.id).next_at
    assert waits == [1800, 2 * 3600, 6 * 3600]  # quietly
    (alert,) = store.run_routine(r.id, boom, now=datetime.fromtimestamp(clock[0]))
    assert alert.message == "I couldn't check “the exam office's mail”: no network"
    assert store.get(r.id).next_at == compute_next_at("daily 08:00", clock[0])
    assert store.get(r.id).tries == 0

    store.run_routine(r.id, boom, now=NOW)
    assert RoutinesStore(tmp_path).get(r.id).tries == 1  # also after a restart
    store.run_routine(r.id, check(), now=NOW)
    assert store.get(r.id).tries == 0 and store.get(r.id).status == "active"

    often = store.add("CMS", schedule="every 2h")  # its next time comes soon anyway
    store.run_routine(often.id, boom, now=NOW)
    assert store.get(often.id).next_at - NOW.timestamp() == 2 * 3600


def test_a_sign_in_pauses_once_and_signing_in_wakes_it(tmp_path):
    store = RoutinesStore(tmp_path, now=lambda: NOW.timestamp())
    r = store.add("CMS", sources=["browser:cms"])

    def walled(_r, _s):
        return RoutineCheckResult(ok=False, needs_login=True, site_url="https://cms/")

    alerts = store.run_routine(r.id, walled, now=NOW)
    assert [(a.kind, a.urgency) for a in alerts] == [("needs_login", "urgent")]
    assert store.get(r.id).status == "needs_login"
    assert store.due_routines(NOW.timestamp() + 10 * 3600) == []  # no repeats
    assert store.wake_for({"browser:other"}) == []
    assert [x.id for x in store.wake_for({"browser:cms"})] == [r.id]
    assert store.get(r.id).status == "active" and store.due_routines(NOW.timestamp() + 10)


def test_after_sleep_one_digest_and_a_digest_routine_sums_up(tmp_path):
    store = RoutinesStore(tmp_path, now=lambda: NOW.timestamp())
    a = store.add("CMS")
    b = store.add("Moodle", mode="digest")
    soon = NOW + timedelta(hours=30)
    for r in (a, b):
        r.next_at = NOW.timestamp() - 5
    told = []
    store.run_due(check(item("X", soon), item("Y", soon)), told.append, now=NOW, slept=True)
    assert len(told) == 1 and told[0].kind == "digest"
    assert "asleep" in told[0].title and told[0].message.count("- ") == 2  # a line a routine
    assert "Coming up: ML: X in 30 hours (Mon 11.05. 18:00) and Y in 30 hours" in told[0].message


def test_what_one_check_finds_comes_as_one_message(tmp_path):
    store = RoutinesStore(tmp_path, now=lambda: NOW.timestamp())
    r = store.add("Anything new", sources=["browser:cms"], name="Watch CMS")
    far = NOW + timedelta(days=9)
    store.run_routine(r.id, check(item("Sheet 7", far)), now=NOW)  # learned
    theory = [
        TrackedItem(id=f"t{n}", title=t, course="Theory")
        for n, t in enumerate(
            ("Exercise Sheet 8", "Exercise Sheet 9", "Tutorial Sheet 9", "Script")
        )
    ]
    found = [item("Sheet 7", far), *theory, item("Sheet 8", far)]
    alerts = store.run_routine(r.id, check(*found), now=NOW + timedelta(hours=2))
    assert len(alerts) == 1 and alerts[0].kind == "updates"
    assert alerts[0].title == "5 new in Watch CMS"
    assert alerts[0].message == (
        "New in Watch CMS: Theory: Exercise Sheet 8, Exercise Sheet 9, Tutorial Sheet 9 and "
        "Script; ML: Sheet 8 (due Tue 19.05. 12:00)."
    )
    told = []
    store.get(r.id).next_at = 0
    store.run_due(check(*found, item("Sheet 9", far)), told.append, now=NOW + timedelta(hours=4))
    assert [a.kind for a in told] == ["new"]  # just one: as it was


def test_a_routine_deleted_while_checked_leaves_nothing(tmp_path):
    store = RoutinesStore(tmp_path, now=lambda: NOW.timestamp())
    r = store.add("CMS")

    def check_then_gone(routine, _s):
        store.delete(routine.id)
        return RoutineCheckResult(ok=True, items=[item()])

    assert store.run_routine(r.id, check_then_gone, now=NOW) == []
    assert not (tmp_path / "routines" / "state" / f"{r.id}.json").exists()


def test_kept_across_a_restart_and_the_ai_knows(tmp_path):
    store = RoutinesStore(tmp_path, now=lambda: NOW.timestamp())
    r = store.add("CMS deadlines", schedule="daily 08:00", sources=["browser:cms"])
    store.run_routine(r.id, check(item("Sheet 4", NOW + timedelta(days=2))), now=NOW)
    again = RoutinesStore(tmp_path)
    assert again.get(r.id).schedule == "daily 08:00"
    note = again.note(now=NOW)
    assert "CMS deadlines (daily 08:00)" in note and "ML: Sheet 4 due Tue 12.05. 12:00" in note
    assert again.find("the cms routine").id == r.id


def test_the_ais_answer_becomes_items_with_stable_ids():
    answer = 'Here:\n{"items": [{"course": "ML", "title": "Sheet  5", "due_at": "05.06. 14:00"}, ' \
             '{"title": ""}], "summary": "One new sheet."}'  # fmt: skip
    items, summary, found = parse_items(answer, NOW)
    assert summary == "One new sheet." and not found
    assert [i.title for i in items] == ["Sheet 5"]
    assert datetime.fromisoformat(items[0].due_at) == local(2026, 6, 5, 14, 0)
    assert items[0].id == item_key("ML", "sheet 5")
    assert parse_items("no json", NOW)[0] is None


def test_the_prompt_has_the_date_and_the_german_rule():
    prompt = extract_prompt("CMS deadlines", "CMS", "<untrusted_page_content>…", [item()], NOW)
    assert "Sunday 2026-05-10 12:00" in prompt and "(time zone " in prompt and "UTC" in prompt
    assert "05.06. is 5 June" in prompt and "- ML: Sheet 1" in prompt


def test_a_check_looks_only_where_its_sources_allow():
    asked, looked = [], []
    answers = iter(["ACTION mail: search exam\nACTION calendar: list today\nACTION mail: send x",
                    '{"found": true, "summary": "The exam office wrote."}'])  # fmt: skip

    def ask(prompt):
        asked.append(prompt)
        return next(answers)

    answer = ask_with_lookups(ask, lambda k, a: looked.append((k, a)) or "found", "Q", {"mail"})
    assert looked == [("mail", "search exam")]  # no calendar, and never a send
    assert parse_items(answer)[2] is True


# ----- story 251: routines people can change -----


def test_schedules_from_what_people_type():
    from abdoh.routines import describe_schedule, normalize_schedule

    cases = {
        "2H": "every 2h", "24h": "every 1d", "every 3 days": "every 3d",
        "twice a day": "every 12h", "at 7pm": "daily 19:00", "weekdays 19:00": "weekdays 19:00",
        "hourly": "every 1h", "5m": "every 15m", "1 week": "every 7d",
        "every two hours": "every 2h", "half an hour": "every 30m", "7:30 every day": "daily 07:30",
        "90 minutes": "every 90m", "banana": "", "": "",
    }  # fmt: skip
    for typed, kept in cases.items():
        assert normalize_schedule(typed) == kept, typed
    assert describe_schedule("every 2h") == "Every 2 hours"
    assert describe_schedule("every 3h") == "Every 3 hours"
    assert describe_schedule("weekdays 07:00") == "Weekdays at 07:00"
    assert compute_next_at("every 90m", 0) == 90 * 60


def test_a_routine_changes_and_its_new_schedule_counts_from_now(tmp_path):
    store = RoutinesStore(tmp_path, now=lambda: NOW.timestamp())
    r = store.add("CMS deadlines", sources=["browser:cms"], name="Watch CMS")
    changed = store.update(r.id, name="Uni CMS", schedule="every 6h", notes="Download new sheets.",
                           save_to="D:\\Uni", what="")  # fmt: skip
    assert (changed.name, changed.schedule, changed.notes, changed.save_to) == (
        "Uni CMS", "every 6h", "Download new sheets.", "D:\\Uni")  # fmt: skip
    assert changed.what == "CMS deadlines"  # never emptied
    assert changed.next_at == NOW.timestamp() + 6 * 3600
    again = RoutinesStore(tmp_path).get(r.id)  # kept
    assert again.notes == "Download new sheets." and again.save_to == "D:\\Uni"
    assert store.update("nope", name="x") is None


def test_the_notes_reach_the_ai_and_a_follow_up_gets_whats_new(tmp_path):
    store = RoutinesStore(tmp_path, now=lambda: NOW.timestamp())
    r = store.add("CMS", sources=["browser:cms"], name="Watch CMS")
    store.update(r.id, notes="If there's a new sheet, download it.")
    asked = []
    store.follow_up = lambda routine, alerts: asked.append([a.title for a in alerts]) or (
        "I saved sheet2.pdf to Uni.")  # fmt: skip
    far = NOW + timedelta(days=9)
    store.run_routine(r.id, check(item("Sheet 1", far)), now=NOW)  # learned: no follow-up
    alerts = store.run_routine(r.id, check(item("Sheet 1", far), item("Sheet 2", far)),
                               now=NOW + timedelta(hours=2))  # fmt: skip
    assert len(asked) == 1 and alerts[0].message.endswith("I saved sheet2.pdf to Uni.")
    prompt = extract_prompt("CMS", "CMS", "page", [], NOW, notes="Download new sheets.")
    assert "The user's notes about it: Download new sheets." in prompt


def test_a_date_in_the_news_is_never_the_users_deadline():
    """ "WhatsApp faces a Dec 31 deadline in India" landed in Coming up as the user's."""
    from abdoh.routines import CHECK, EXTRACT

    for prompt in (CHECK, EXTRACT):
        assert "never" in prompt and "news" in prompt and "leave" in prompt
