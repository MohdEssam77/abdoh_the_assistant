"""Tests for stateful routines engine (Epic 16, Story 228)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from abdoh.routines import (
    RoutineCheckResult,
    RoutinesStore,
    TrackedItem,
    compute_next_at,
    in_quiet_hours,
    parse_due_date,
)

TZ = timezone(timedelta(hours=2))


def test_parse_due_date_iso_and_german():
    now = datetime(2026, 5, 10, 12, 0, tzinfo=TZ)

    iso = parse_due_date("2026-05-15T23:59:00+02:00", now=now)
    assert iso is not None and iso.day == 15 and iso.hour == 23

    de_full = parse_due_date("20.05.2026 14:00", now=now)
    assert de_full is not None and de_full.year == 2026 and de_full.day == 20 and de_full.hour == 14

    de_short = parse_due_date("18.05.", now=now)
    assert (
        de_short is not None
        and de_short.year == 2026
        and de_short.month == 5
        and de_short.day == 18
    )

    # Past short date rolls over to next year
    de_next = parse_due_date("15.01.", now=now)
    assert de_next is not None and de_next.year == 2027 and de_next.month == 1


def test_in_quiet_hours_midnight_wrap():
    late = datetime(2026, 5, 10, 23, 30, tzinfo=TZ)
    early = datetime(2026, 5, 11, 6, 15, tzinfo=TZ)
    day = datetime(2026, 5, 11, 14, 0, tzinfo=TZ)

    assert in_quiet_hours(late, "23:00-07:30") is True
    assert in_quiet_hours(early, "23:00-07:30") is True
    assert in_quiet_hours(day, "23:00-07:30") is False
    assert in_quiet_hours(late, "") is False


def test_compute_next_at_interval_and_clock():
    ref = datetime(2026, 5, 10, 10, 0, tzinfo=TZ).timestamp()
    nxt_2h = compute_next_at("every 2h", now_ts=ref)
    assert abs((nxt_2h - ref) - 7200) < 2

    nxt_daily = compute_next_at("daily 08:00", now_ts=ref)
    assert nxt_daily > ref


def test_watching_json_migration(tmp_path):
    legacy = [
        {"id": "w1", "what": "RTX 5070 under 500", "every": 3600, "next_at": 1000.0, "added": 500.0}
    ]
    (tmp_path / "watching.json").write_text(json.dumps(legacy), "utf-8")

    store = RoutinesStore(tmp_path)
    routines = store.list_routines()
    assert len(routines) == 1
    assert routines[0].id == "w1"
    assert routines[0].mode == "once"
    assert (tmp_path / "routines.yaml").exists()


def test_routine_new_moved_and_lead_time_deduplication(tmp_path):
    now = datetime(2026, 5, 10, 12, 0, tzinfo=TZ)
    store = RoutinesStore(tmp_path, now=lambda: now.timestamp())
    r = store.add("Check CMS courses", schedule="every 2h", sources=["browser:cms"])

    # Run 1: new item due in 36h -> triggers "new" + "48h"
    due_36h = (now + timedelta(hours=36)).isoformat()
    alerts1 = store.run_routine(
        r.id,
        lambda _r, _s: RoutineCheckResult(
            ok=True,
            items=[TrackedItem(id="sheet-1", course="ML", title="Sheet 1", due_at=due_36h)],
        ),
        now=now,
    )
    kinds1 = {a.kind for a in alerts1}
    assert "new" in kinds1 and "due_48h" in kinds1

    # Run 2: same item 1h later -> 0 duplicate alerts
    alerts2 = store.run_routine(
        r.id,
        lambda _r, _s: RoutineCheckResult(
            ok=True,
            items=[TrackedItem(id="sheet-1", course="ML", title="Sheet 1", due_at=due_36h)],
        ),
        now=now + timedelta(hours=1),
    )
    assert alerts2 == []

    # Run 3: deadline moved closer (4h from now) -> triggers "moved" + "due_6h"
    later = now + timedelta(hours=2)
    due_4h = (later + timedelta(hours=4)).isoformat()
    alerts3 = store.run_routine(
        r.id,
        lambda _r, _s: RoutineCheckResult(
            ok=True,
            items=[TrackedItem(id="sheet-1", course="ML", title="Sheet 1", due_at=due_4h)],
        ),
        now=later,
    )
    kinds3 = {a.kind for a in alerts3}
    assert "moved" in kinds3 and "due_6h" in kinds3

    # Upcoming deadlines list includes sheet-1
    deadlines = store.all_upcoming_deadlines(now=later)
    assert len(deadlines) == 1
    assert deadlines[0]["title"] == "Sheet 1"


def test_needs_login_pauses_and_sleep_catchup_digests(tmp_path):
    now = datetime(2026, 5, 10, 12, 0, tzinfo=TZ)
    store = RoutinesStore(tmp_path, now=lambda: now.timestamp() - 10)
    r1 = store.add("CMS", schedule="every 2h", sources=["browser:cms"])
    r2 = store.add("Moodle", schedule="every 2h", sources=["browser:moodle"])
    # Force both due
    r1.next_at = now.timestamp() - 5
    r2.next_at = now.timestamp() - 5
    store._save()

    delivered = []

    def check(r, _s):
        if r.id == r1.id:
            return RoutineCheckResult(
                ok=False, needs_login=True, site_url="https://cms.sic.saarland/"
            )
        return RoutineCheckResult(
            ok=True,
            items=[
                TrackedItem(
                    id="hw-2",
                    course="Algo",
                    title="HW 2",
                    due_at=(now + timedelta(days=3)).isoformat(),
                )
            ],
        )

    store.run_due(check, delivered.append, now=now, slept=True, quiet_hours="23:00-07:30")
    # Consolidated into a single catch-up digest
    assert len(delivered) == 1
    assert delivered[0].kind == "digest"
    assert store.get(r1.id).status == "needs_login"
    # Running due again does NOT re-run r1 (paused for login)
    assert all(r.id != r1.id for r in store.due_routines(now.timestamp()))
