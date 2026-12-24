"""How much of each plan is used: what the AIs say, kept for Codoh's Usage panel (story 293)."""

import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest

from abdoh_core.ai import usage
from tests.codoh._helpers import World, codoh_world  # noqa: F401

# as Claude Code 2.1.353 sends it with each reply
CLAUDE = {
    "status": "allowed", "resetsAt": 1797863400, "rateLimitType": "five_hour",
    "unifiedWindows": {
        "seven_day": {"utilization": 0.5, "resetsAt": 1798369200, "status": "allowed"},
        "five_hour": {"utilization": 0.34, "resetsAt": 1797863400, "status": "allowed"},
    },
}  # fmt: skip


# as `agy usage --json` (Antigravity 1.6.1) answers, descriptions shortened
AGY = {
    "conversation_id": "", "status": "SUCCESS", "response": "Gemini Models\tWeekly...",
    "command": {"name": "usage", "data": {"description": "Within each group...", "groups": [
        {"name": "Gemini Models", "buckets": [
            {"id": "gemini-weekly", "name": "Weekly Limit Remaining", "window": "weekly",
             "remaining_fraction": 0, "reset_time": "2026-12-22T23:41:45Z"},
            {"id": "gemini-5h", "name": "Five Hour Limit Remaining", "window": "5h",
             "disabled": True, "remaining_fraction": 0.972,
             "description": "You have hit your weekly limit, the 5-hour limit does not apply."},
        ]},
        {"name": "Claude and GPT models", "buckets": [
            {"id": "3p-weekly", "name": "Weekly Limit Remaining", "window": "weekly",
             "remaining_fraction": 0.25, "reset_time": "2026-12-27T09:38:26Z"},
        ]},
    ]}},
}  # fmt: skip


@pytest.fixture(autouse=True)
def fresh():
    usage.clear_all()
    yield
    usage.clear_all()


def test_claudes_windows_from_its_rate_limit_event():
    windows = usage.claude_windows(CLAUDE)
    assert [(w["key"], w["label"], w["used"]) for w in windows] == [
        ("five_hour", "5-hour", 0.34), ("seven_day", "Weekly", 0.5)]  # fmt: skip
    # an older Claude Code: only the window it's about, and its status
    old = usage.claude_windows({"status": "allowed_warning", "rateLimitType": "seven_day",
                                "resetsAt": 5})  # fmt: skip
    assert old == [{"key": "seven_day", "label": "Weekly", "used": None, "resets_at": 5.0,
                    "status": "warning"}]  # fmt: skip
    assert usage.claude_windows("nonsense") == []


def test_codex_windows_and_what_is_kept():
    windows = usage.codex_windows({
        "primary": {"usedPercent": 91, "windowDurationMins": 300, "resetsAt": 10},
        "secondary": {"usedPercent": 37, "windowDurationMins": 10080, "resetsAt": 20},
    })  # fmt: skip
    assert [(w["label"], w["used"]) for w in windows] == [("5-hour", 0.91), ("Weekly", 0.37)]
    usage.note("chatgpt", windows, now=lambda: 100.0)
    usage.note("chatgpt", windows[:1] and [{**windows[0], "used": 0.95}], now=lambda: 200.0)
    seen = usage.seen("chatgpt")
    assert seen["at"] == 200.0 and [w["used"] for w in seen["windows"]] == [0.95, 0.37]
    cards = [
        {"account": "chatgpt", "name": "ChatGPT", "windows": seen["windows"]},
        {"account": "claude", "name": "Claude", "windows": usage.claude_windows(CLAUDE)},
    ]
    assert usage.top(cards) == {"account": "chatgpt", "name": "ChatGPT", "label": "5-hour",
                                "used": 0.95}  # fmt: skip


def test_asking_claude_code_reads_the_event_of_one_tiny_reply(tmp_path: Path):
    asked = []

    def run(args, **kw):
        asked.append(args)
        lines = [{"type": "system", "subtype": "init"},
                 {"type": "rate_limit_event", "rate_limit_info": CLAUDE},
                 {"type": "result", "subtype": "success", "result": "ok"}]  # fmt: skip
        return subprocess.CompletedProcess(args, 0, "\n".join(map(json.dumps, lines)), "")

    assert usage.ping_claude(tmp_path / "claude.exe", run=run, folder=tmp_path)
    assert "haiku" in asked[0] and "--no-session-persistence" in asked[0]
    assert usage.seen("claude")["windows"][0]["used"] == 0.34

    def broken(args, **kw):
        raise subprocess.TimeoutExpired(args, 60)

    usage.clear_all()
    assert not usage.ping_claude(tmp_path / "claude.exe", run=broken)
    assert usage.seen("claude") is None


def test_the_usage_panel_has_every_connected_plan(world: World, monkeypatch):
    world.gemini = True
    pinged = []
    monkeypatch.setattr(usage, "ping_claude", lambda exe, **kw: pinged.append(exe) or True)
    usage.note_claude(CLAUDE)
    found = world.codoh.usage()
    names = [p["name"] for p in found["plans"]]
    assert "Claude" in names and "Gemini" in names and "ChatGPT" not in names  # not signed in
    claude = next(p for p in found["plans"] if p["account"] == "claude")
    assert claude["windows"][0]["used"] == 0.34
    gemini = next(p for p in found["plans"] if p["account"] == "gemini")
    assert gemini["windows"] == []  # Antigravity not asked yet
    assert found["top"]["name"] == "Claude" and found["top"]["used"] == 0.5
    assert world.codoh.state()["usage_top"]["used"] == 0.5
    # it was said just now: Claude Code isn't asked again
    world.codoh.usage(refresh=True)
    assert pinged == []


def test_claude_is_asked_when_it_said_nothing_for_a_while(world: World, monkeypatch):
    import threading

    done = threading.Event()

    def ping(exe, **kw):
        usage.note_claude(CLAUDE)
        done.set()
        return True

    monkeypatch.setattr(usage, "ping_claude", ping)
    first = world.codoh.usage(refresh=True)
    claude = next(p for p in first["plans"] if p["account"] == "claude")
    assert claude["note"] and claude["windows"] == []
    assert done.wait(5)
    claude = next(p for p in world.codoh.usage()["plans"] if p["account"] == "claude")
    assert claude["windows"] and not claude["checking"]


# ----- Antigravity (story 305) -----


def test_antigravitys_windows_from_agy_usage_json():
    windows = usage.antigravity_windows(AGY)
    assert [w["label"] for w in windows] == [
        "Gemini models · Weekly", "Gemini models · 5-hour", "Claude and GPT models · Weekly",
    ]  # fmt: skip
    weekly, five, other = windows
    assert weekly["used"] == 1.0 and weekly["status"] == "rejected"
    when = datetime(2026, 12, 22, 23, 41, 45, tzinfo=UTC).timestamp()
    assert weekly["resets_at"] == when
    assert five["status"] == "off" and five["used"] is None and "weekly limit" in five["note"]
    assert other["used"] == 0.75 and other["status"] == "allowed"
    card = {"account": "gemini", "name": "Gemini", "windows": windows}
    assert usage.top([card])["used"] == 1.0  # a limit not in use isn't the closest one


def test_antigravity_is_asked_with_agy_usage_json(tmp_path: Path):
    asked = []

    def run(args, **kw):
        asked.append(args)
        return subprocess.CompletedProcess(args, 0, stdout="note: hi\n" + json.dumps(AGY) + "\n")

    assert usage.ask_antigravity(tmp_path / "agy.exe", run=run)
    assert asked[0][1:] == ["usage", "--json"]  # not `-p "/usage"`: that goes to the model
    assert len(usage.seen("gemini")["windows"]) == 3

    def broken(args, **kw):
        raise subprocess.TimeoutExpired(args, 15)

    def nonsense(args, **kw):
        return subprocess.CompletedProcess(args, 1, stdout="Error: not signed in\n")

    usage.clear_all()
    assert not usage.ask_antigravity(tmp_path / "agy.exe", run=broken)
    assert not usage.ask_antigravity(tmp_path / "agy.exe", run=nonsense)
    assert usage.seen("gemini") is None


def test_the_usage_panel_asks_antigravity_at_most_once_a_minute(world: World, monkeypatch):
    world.gemini = True
    asked = []

    def ask(exe, **kw):
        asked.append(exe)
        usage.note("gemini", usage.antigravity_windows(AGY))
        return True

    monkeypatch.setattr(usage, "ask_antigravity", ask)
    world.codoh.usage(refresh=True)
    deadline = __import__("time").monotonic() + 5
    while (not asked or world.codoh._agy_asking) and __import__("time").monotonic() < deadline:
        __import__("time").sleep(0.02)
    gemini = next(p for p in world.codoh.usage()["plans"] if p["account"] == "gemini")
    assert [w["label"] for w in gemini["windows"]][0] == "Gemini models · Weekly"
    assert gemini["note"] == ""
    world.codoh.usage(refresh=True)  # within the minute: not asked again
    assert len(asked) == 1


def _wait_agy(world: World) -> None:
    deadline = __import__("time").monotonic() + 5
    while world.codoh._agy_asking and __import__("time").monotonic() < deadline:
        __import__("time").sleep(0.02)


def test_usage_is_asked_ahead_and_soon_again_when_agy_couldnt_say(world: World, monkeypatch):
    world.gemini = True
    clock = [1000.0]
    world.codoh._now = lambda: clock[0]
    said = [False]
    asked = []

    def ask(exe, **kw):
        asked.append(exe)
        return said[0]

    monkeypatch.setattr(usage, "ask_antigravity", ask)
    world.gemini = False
    world.codoh.tidy()  # the first seconds: not known yet who's signed in
    assert not asked
    world.gemini = True
    world.codoh.tidy()  # asked before the panel opens
    _wait_agy(world)
    assert len(asked) == 1
    world.codoh.tidy()  # kept fresh every few minutes, not on every look
    _wait_agy(world)
    assert len(asked) == 1
    clock[0] += 16  # it couldn't say (a slow first start): asked again within seconds
    world.codoh.usage(refresh=True)
    _wait_agy(world)
    assert len(asked) == 2
    said[0] = True
    clock[0] += 16
    world.codoh.usage(refresh=True)
    _wait_agy(world)
    clock[0] += 16  # it said: then once a minute
    world.codoh.usage(refresh=True)
    assert len(asked) == 3
    clock[0] += 300  # and kept up to date in the background
    world.codoh.tidy()
    _wait_agy(world)
    assert len(asked) == 4
