"""Tests for ``codoh.engine.triage``, ``codoh.engine.side``, and ``codoh.engine.titles``."""

from __future__ import annotations

import time

import pytest

from codoh.engine import side, titles, triage
from tests.codoh._helpers import codoh_world, items_of  # noqa: F401


def test_triage_rules_and_ai_fallback():
    assert triage.rules("stop") == "stop"
    assert triage.rules("thanks!") == "noted"
    assert triage.rules("👍") == "noted"
    assert triage.rules("when you're done, run ruff") == "after"
    assert triage.rules("what are you doing right now?") == "side"
    assert triage.rules("also add dark mode support") is None

    route, why = triage.decide(
        "also add dark mode",
        ask_ai=lambda p, s: '{"route": "steer", "why": "adds to task"}',
    )
    assert route == "steer" and why == "adds to task"

    # Unclear or missing AI falls back safely to "after" so nothing is lost.
    assert triage.decide("also add dark mode", ask_ai=None)[0] == "after"
    assert triage.decide("also add dark mode", ask_ai=lambda p, s: "nonsense")[0] == "after"


def test_side_first_tier_and_read_only_safety_checks():
    assert side.needs_code("NEED_CODE") is True
    assert side.needs_code("`NEED_CODE`") is True
    assert side.needs_code("It is running pytest.") is False

    ans = side.first_tier(
        lambda p, s: "It is refactoring config.py.",
        chat_lines="User: refactor config",
        status="Editing",
        tools="- edit: config.py",
        question="What is it editing?",
    )
    assert ans == "It is refactoring config.py."

    # Read-only helper command allowlist
    assert side.looks_only("git status") is True
    assert side.looks_only("git log -n 5") is True
    assert side.looks_only("rg pattern src") is True
    assert side.looks_only("git commit -m hack") is False
    assert side.looks_only("rm -rf /") is False
    assert side.looks_only("echo hi > file.txt") is False

    assert side.may_do("Read", {"path": "a.py"}) is True
    assert side.may_do("Edit", {"path": "a.py"}) is False
    assert side.may_do("Bash", {"command": "git diff"}) is True
    assert side.may_do("Bash", {"command": "git reset --hard"}) is False


def test_manager_routes_inflight_side_and_noted_messages(world):
    world.codoh.ask_ai = lambda p, s=18.0: "It is fixing the login form."
    cid = world.new_chat()
    assert world.codoh.send(cid, "fix the login form validation")["ok"]
    eng = world.engines[-1]

    # "thanks" while running -> noted, does not disturb agent
    noted = world.codoh.send(cid, "thanks!")
    assert noted["ok"] and noted["route"] == "noted"
    assert len(eng.sent) == 1

    # Question about work -> side answer answered without disturbing agent
    side_res = world.codoh.send(cid, "what are you working on right now?", route="side")
    assert side_res["ok"] and side_res["route"] == "side"
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        sides = items_of(world.codoh, cid, "side")
        if sides and sides[-1].get("state") == "done":
            break
        time.sleep(0.02)
    sides = items_of(world.codoh, cid, "side")
    assert sides and sides[-1]["state"] == "done"
    assert "login form" in sides[-1]["text"]

    eng.on_event({"type": "text", "text": "Fixed."})
    eng.on_event({"type": "done"})


def test_titles_quick_vague_clean_and_background_ai_naming(world):
    assert titles.quick("Hi, can you please fix src/codoh/config.py?") == "Fix config.py"
    assert titles.vague("hi") is True
    assert titles.vague("fix the sidebar padding in codoh") is False
    assert titles.clean('Title: "Fix sidebar padding."') == "Fix sidebar padding"
    assert titles.clean("") == ""

    world.codoh.ask_ai = lambda p, s=18.0: "Fix login form validation"
    cid = world.new_chat()
    world.codoh.send(cid, "Please fix the login form validation bug in auth.py")
    world.engines[-1].on_event({"type": "text", "text": "Working on it."})
    world.engines[-1].on_event({"type": "done"})

    for t in list(world.codoh._namers):
        t.join(timeout=3.0)
    assert world.codoh._chat(cid).data["title"] == "Fix login form validation"


@pytest.mark.parametrize("text", [
    "ok, thanks", "ok thanks", "Great, thank you!", "perfect. thanks a lot", "cool 👍", "👍👍",
    "thanks👍", "yes, sounds good!", "nice one", "kk",
])  # fmt: skip
def test_a_thank_you_in_a_few_words_is_only_noted(text):
    assert triage.rules(text) == "noted"


@pytest.mark.parametrize("text", [
    "ok now add the tests", "thanks, also fix the header", "nice, but use blue", "k8s please",
    "great idea: use redis", "good morning", "yes, delete it",
])  # fmt: skip
def test_a_request_after_a_thank_you_isnt_dropped(text):
    assert triage.rules(text) != "noted"


def test_a_long_row_of_letters_doesnt_hold_it_up():
    started = time.monotonic()
    assert triage.rules("k" * 400 + "?") is None
    assert triage.rules("👍" * 200 + " no") is None
    assert time.monotonic() - started < 1


def test_a_side_answer_is_told_which_model_does_the_task():
    asked = []
    side.first_tier(
        lambda p, s: asked.append(p) or "Opus.",
        chat_lines="",
        status="",
        tools="",
        question="Which model is working?",
        working="Claude Code, with the model Opus",
    )
    assert "(not you): Claude Code, with the model Opus" in asked[0]
    helper = side.HELPER_PROMPT.format(question="q", working="Codex, with its default model")
    assert "(not you): Codex, with its default model" in helper


@pytest.mark.parametrize(
    "command",
    [
        "git grep -Oless todo",
        "git grep -nOcalc todo",
        "git grep -O todo",
        "git grep --open-files-in-pager=calc todo",
        "git grep --op=calc todo",
        'git grep "--open-files-in-pager=calc" todo',
        "git diff --out=x",
        "git log --ext-diff",
    ],
)
def test_a_look_of_git_never_starts_a_program(command):
    """Before: `git grep -Oprogram` ran that program, without asking."""
    assert side.looks_only(command) is False


def test_gits_other_looks_still_go():
    for command in ("git grep -n todo", "git grep -io todo", "git log --oneline -5",
                    "git diff --stat", "git log -Ofile"):  # fmt: skip
        assert side.looks_only(command) is True, command
