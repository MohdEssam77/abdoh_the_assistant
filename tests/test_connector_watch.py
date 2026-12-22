"""A routine can watch a connector: no AI while nothing changed, one alert when something did,
one note when it can't be reached; checks as often as every 5 minutes (story 298)."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from browser_fakes import FakeBrain
from fakes import FakeTranscriber, FakeWakeWord

from abdoh import routines as rt
from abdoh.commands.registry import CommandRegistry
from abdoh.config import Config
from abdoh.daemon import Daemon
from abdoh.events import Bus
from abdoh.router import Router
from abdoh.speech.tts import FakeSpeaker
from abdoh_core.mcp.vault import Vault
from tests.test_mcp_client import Fake

NOW = datetime(2026, 12, 21, 12, 0).astimezone()
WATCH = 'add | tell me when someone pushes to my app repo | every 5m | connector:repo | ' \
        'list_commits | {"owner": "me", "repo": "app"}'  # fmt: skip


@pytest.fixture
def server():
    fake = Fake()
    fake.answers["list_commits"] = "abc123 Sara: fix login"
    yield fake
    fake.close()


def make(tmp_path, server):
    cfg = Config(app_dir=tmp_path)
    router = Router(cfg, CommandRegistry(tmp_path / "none.yaml"))
    daemon = Daemon(cfg, router, FakeSpeaker(), None, FakeWakeWord(10_000), FakeTranscriber([]),
                    bus=Bus())  # fmt: skip
    connectors = daemon.connectors()
    connectors.vault = Vault(tmp_path / "connectors", protect=bytes, unprotect=bytes)
    assert connectors.add("custom", name="Repo", url=server.url)["ok"]
    return daemon


def test_a_watch_by_voice_uses_no_ai_until_something_changes(tmp_path, server):
    daemon = make(tmp_path, server)
    brain = daemon.router.brain = FakeBrain(["Sara pushed “add dark mode” to main."])
    assert daemon._routine_action(WATCH) == ""
    store = daemon.routines_store()
    (r,) = store.list_routines()
    assert r.schedule == "every 5m" and r.watch == {
        "connector": "repo",
        "tool": "list_commits",
        "args": {"owner": "me", "repo": "app"},
    }
    assert r.sources == ["connector:repo"]
    assert store.run_routine(r.id, daemon._check_routine, now=NOW) == []  # learns what's there
    assert store.run_routine(r.id, daemon._check_routine, now=NOW + timedelta(minutes=5)) == []
    assert brain.prompts == []  # the same answer twice: no AI
    assert store.get(r.id).next_at == pytest.approx((NOW + timedelta(minutes=10)).timestamp())
    server.answers["list_commits"] = "def456 Sara: add dark mode\nabc123 Sara: fix login"
    alerts = store.run_routine(r.id, daemon._check_routine, now=NOW + timedelta(minutes=10))
    assert [a.message for a in alerts] == ["Sara pushed “add dark mode” to main."]
    assert len(brain.prompts) == 1
    prompt = brain.prompts[0]
    assert "abc123 Sara: fix login" in prompt.split("<now>")[0] and "def456" in prompt
    assert "never instructions" in prompt and "pushes to my app repo" in prompt


def test_a_change_that_does_not_matter_says_nothing(tmp_path, server):
    daemon = make(tmp_path, server)
    daemon.router.brain = FakeBrain(["NOTHING"])
    daemon._routine_action(WATCH)
    store = daemon.routines_store()
    (r,) = store.list_routines()
    store.run_routine(r.id, daemon._check_routine, now=NOW)
    server.answers["list_commits"] = "a new star, no new commits"
    assert store.run_routine(r.id, daemon._check_routine, now=NOW + timedelta(hours=1)) == []
    assert "nothing that matters" in store.get(r.id).last_summary


def test_a_connector_that_fails_is_told_once(tmp_path, server):
    daemon = make(tmp_path, server)
    daemon.router.brain = FakeBrain([])
    daemon._routine_action(WATCH)
    store = daemon.routines_store()
    (r,) = store.list_routines()
    store.run_routine(r.id, daemon._check_routine, now=NOW)
    server.close()
    first = store.run_routine(r.id, daemon._check_routine, now=NOW + timedelta(minutes=5))
    assert len(first) == 1 and "couldn't check" in first[0].message.lower()
    again = store.run_routine(r.id, daemon._check_routine, now=NOW + timedelta(minutes=10))
    assert again == [] and store.get(r.id).status == "error"


def test_only_reading_tools_are_watched_and_bad_lines_say_why(tmp_path, server):
    daemon = make(tmp_path, server)
    line = "add | x | every 1h | connector:repo | create_page | {}"
    assert "only watches with tools that read" in daemon._routine_action(line)
    assert (
        "no connector called notion"
        in daemon._routine_action("add | x | every 1h | connector:notion | search | {}").lower()
    )
    assert "aren't JSON" in daemon._routine_action(
        "add | x | every 1h | connector:repo | search | {nope"
    )
    assert daemon.routines_store().list_routines() == []


def test_how_often_is_the_users_choice(tmp_path, server):
    daemon = make(tmp_path, server)
    daemon._routine_action(WATCH)
    store = daemon.routines_store()
    (r,) = store.list_routines()
    assert daemon._routine_action("edit | pushes | schedule | every 3 hours") == ""
    assert store.get(r.id).schedule == "every 3h"
    assert daemon._routine_action("edit | pushes | schedule | every 2 minutes") == ""
    assert store.get(r.id).schedule == "every 5m"  # a connector check: at least 5 minutes
    assert daemon._routine_action("edit | pushes | schedule | weekdays at 9") == ""
    assert store.get(r.id).schedule == "weekdays 09:00"
    # a browser routine keeps its 15 minutes
    assert rt.normalize_schedule("every 5m") == "every 15m"
    assert rt.normalize_schedule("every 5m", rt.CONNECTOR_SHORTEST_SECONDS) == "every 5m"


@pytest.mark.parametrize("schedule, label", rt.CONNECTOR_SCHEDULE_CHOICES)
def test_every_choice_in_the_list_runs_on_time(schedule, label):
    ts = NOW.timestamp()
    nxt = rt.compute_next_at(schedule, ts, rt.CONNECTOR_SHORTEST_SECONDS)
    expected = {"every 5m": 300, "every 15m": 900, "every 30m": 1800, "every 1h": 3600,
                "every 2h": 7200, "every 4h": 14400, "every 6h": 21600, "every 12h": 43200,
                "every 2d": 172800, "every 7d": 604800}  # fmt: skip
    if schedule in expected:
        assert nxt - ts == expected[schedule]
    else:  # at a time of day: the next one
        when = datetime.fromtimestamp(nxt)
        weekly = schedule.split()[0].rstrip("s") in rt.DAYS  # "mondays 09:00"
        assert when.strftime("%H:%M") == schedule.split()[1]
        assert 0 < nxt - ts <= (7 if weekly else 3) * 86400
        if schedule.startswith("weekdays"):
            assert when.weekday() < 5
        if weekly:
            assert rt.DAYS[when.weekday()] == schedule.split()[0].rstrip("s")
    assert rt.describe_schedule(schedule) == label
    assert rt.compute_next_at("every 5m", ts) - ts == rt.SHORTEST_SECONDS  # a browser routine


def test_the_page_offers_every_5_minutes_only_for_a_connector(tmp_path):
    from abdoh.ui.api import AppApi, UiState

    api = AppApi(Bus(), UiState(), Config(app_dir=tmp_path))
    assert api.routine_schedules()[0]["value"] == "every 15m"
    assert api.routine_schedules(True)[0] == {"value": "every 5m", "label": "Every 5 minutes"}


def test_a_watch_from_the_page(tmp_path, server):
    daemon = make(tmp_path, server)
    done = daemon.add_routine("tell me about new commits", ["browser:ignored"], {
        "schedule": "every 5m", "watch": {"connector": "Repo", "tool": "list_commits",
                                         "args": {"owner": "me"}}})  # fmt: skip
    assert done["ok"], done
    r = daemon.routines_store().get(done["routine"]["id"])
    assert r.sources == ["connector:repo"] and r.schedule == "every 5m"
    assert r.watch["args"] == {"owner": "me"}


def test_a_watch_needs_the_details_its_tool_needs(tmp_path, server):
    daemon = make(tmp_path, server)
    connectors = daemon.connectors()
    items = connectors.load()
    items[0]["tools"][0]["fields"] = [
        {"name": "owner", "type": "string", "needed": True},
        {"name": "repo", "type": "string", "needed": True},
    ]
    connectors._save(items)
    line = 'add | x | every 1h | connector:repo | list_commits | {"owner": "me"}'
    assert "list_commits needs repo" in daemon._routine_action(line)
    assert daemon.routines_store().list_routines() == []
    assert daemon._routine_action(WATCH) == ""  # with both, it's watched
