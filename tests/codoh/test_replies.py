"""A message that replies to parts of an answer: Codoh reads the user's own words, not the
agent's quoted ones (codoh/engine/replies.py)."""

from __future__ import annotations

import pytest
from test_codoh_manager import World, items

from codoh.engine import mentions, replies, steps, triage, where

QUOTED = "> Opus 5.5 plans it, then GPT-6.2 reviews the whole project in parallel."
TWO = f"{QUOTED}\n\nWhy two?\n\n> Then I commit and push.\n\nNot yet."


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def test_the_users_own_words():
    assert replies.own_words(TWO) == "Why two?\nNot yet."
    assert replies.own_words("plain text\n> not a part") == "plain text\n> not a part"
    assert replies.own_words("> only a part") == "> only a part"
    assert replies.own_words("") == "" and replies.own_words(None) == ""


def test_a_part_of_a_file_isnt_your_words():
    text = "> From the file src/a.ts, lines 4-5:\n> // then commit and push\n> f();\n\nWhy this?"
    assert replies.own_words(text) == "Why this?"
    assert triage.rules("> From the file a.py, line 3:\n> stop\n\nthanks!") == "noted"
    assert "of a file" in steps.QUOTES


def test_places_in_the_text_stay_where_they_are():
    blank = replies.blanked(TWO)
    assert len(blank) == len(TWO) and "Opus" not in blank and "commit" not in blank
    assert blank.index("Not yet.") == TWO.index("Not yet.")


def test_the_parts_it_begins_with():
    assert replies.lead("> a\n\n> b\n\n@opus why?") == ("> a\n\n> b\n", "\n@opus why?")
    assert replies.lead("so:\n\n> a") == ("", "so:\n\n> a")
    assert replies.lead("plain") == ("", "plain")


def test_long_parts_are_cut_for_a_short_look():
    text = replies.short("> " + "x" * 500 + "\n\nfix it")
    assert len(text) < 200 and text.endswith("…\n\nfix it")
    assert replies.short("plain " * 200) == "plain " * 200


def test_a_quoted_model_isnt_asked_to_do_anything():
    groups = [
        {"account": "claude", "agent": "claude", "models": [{"id": "opus", "name": "Opus 5.5"}]},
        {"account": "chatgpt", "agent": "codex", "models": [{"id": "gpt-6.2", "name": "GPT-6.2"}]},
    ]
    assert not steps.needs_planner(TWO, groups) and steps.parse(TWO, groups) is None
    asked = f"{QUOTED}\n\nPlan it with Opus 5.5, then review it with GPT-6.2"
    assert steps.needs_planner(asked, groups)
    found = steps.parse(asked, groups)
    assert [s["model"]["name"] for s in found] == ["Opus 5.5", "GPT-6.2"]
    assert all("whole project" not in s["task"] for s in found)
    prompt = steps.planner_prompt(asked, groups)
    assert "parts of an earlier answer" in prompt and QUOTED in prompt
    assert "parts of an earlier answer" not in steps.planner_prompt("fix it", groups)


def test_where_it_runs_and_where_it_goes_are_judged_by_your_words():
    assert where.judge(f"{QUOTED}\n\nok") == ("local", "")
    assert where.judge("> a\n\nRewrite the whole project in Rust")[0] == "cloud"
    assert triage.rules(f"{QUOTED}\n\nthanks!") == "noted"
    assert triage.rules(f"{QUOTED}\n\nstop") == "stop"
    asked = []
    triage.decide("> " + "x" * 3000 + "\n\nuse tabs", lambda p, s: asked.append(p) or "")
    assert "use tabs" in asked[0]  # the quote didn't take all the room


def test_files_in_a_quote_arent_pointed_at(tmp_path):
    (tmp_path / "a.py").write_text("", encoding="utf-8")
    (tmp_path / "b.py").write_text("", encoding="utf-8")
    text = "> look at @a.py\n\nand @b.py too"
    found = mentions.find(tmp_path, text)
    assert [m["path"] for m in found] == ["b.py"]
    assert text[found[0]["at"] :].startswith("@b.py")


def test_a_model_named_under_a_part_gets_the_message(world):
    codoh = world.codoh
    codoh.models()
    chat = world.chat()
    codoh.send(chat, "build it")
    world.engines[0].on_event({"type": "done", "ok": True})
    said = "> the first part\n\n@gpt-6.2 is this right?\n\n> another\n\nand this?"
    assert codoh.send(chat, said)["ok"]
    engine = world.engines[-1]
    assert engine.agent == "codex"
    assert "> the first part\n\nis this right?\n\n> another\n\nand this?" in engine.sent[0]
    assert items(codoh, chat, "user")[-1]["text"] == said


def test_the_agent_gets_every_part(world):
    codoh = world.codoh
    chat = world.chat()
    codoh.send(chat, TWO)
    assert world.engines[0].sent[0].startswith(TWO)
    assert codoh.state()["chats"][0]["title"].startswith("Why two")
