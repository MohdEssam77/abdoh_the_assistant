"""A message's photos and files go with it wherever it goes again: another plan, Try again,
Edit from here, every step of a plan."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from codoh.engine import attachments
from tests.codoh._helpers import codoh_world, items_of  # noqa: F401

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40


def with_files(world, cid: str) -> list[dict]:
    """A pasted photo and a project file, as the page attaches them."""
    (world.project / "notes.md").write_text("# Notes", encoding="utf-8")
    photo = attachments.save_bytes(world.codoh.store.root, cid, "screen.png", PNG, "image/png")
    return [photo, world.codoh.attach_project_file(cid, "notes.md")["attachment"]]


def got(sent) -> tuple[str, list[str]]:
    """What an agent was sent: (its words, the names of its images)."""
    text, images = sent if isinstance(sent, tuple) else (sent, [])
    return text, [i["name"] for i in images]


def test_the_next_plan_gets_the_files_too_when_a_limit_is_reached(world):
    world.chatgpt = True
    cid = world.new_chat()
    assert world.codoh.send(cid, "@opus match this design", attachments=with_files(world, cid))[
        "ok"
    ]
    claude = world.engines[-1]
    claude.on_event({"type": "done", "error": "You hit your limit.", "limit": True,
                     "resets_at": world.clock.now + 3600})  # fmt: skip
    codex = world.engines[-1]
    assert codex.agent == "codex"
    text, images = got(codex.sent[-1])
    told = text.split("\n\n")
    assert "match this design" in told  # the words themselves, without the model's name
    assert "notes.md" in told[-1] and images == ["screen.png"]


def test_a_sent_messages_files_are_found_again(world):
    cid = world.new_chat()
    files = with_files(world, cid)
    world.codoh.send(cid, "look at these", attachments=files)
    agent = world.engines[-1]
    agent.on_event({"type": "done", "error": "It broke."})
    kept = items_of(world.codoh, cid, "user")[-1]["attachments"]  # what the page has of them
    assert [sorted(a) for a in kept] == [["id", "kind", "name", "rel", "size"]] * 2

    assert world.codoh.send(cid, "look at these", attachments=kept)["ok"]  # Try again
    text, images = got(agent.sent[-1])
    assert images == ["screen.png"] and "notes.md" in text
    agent.on_event({"type": "done"})

    Path(files[0]["path"]).unlink()  # one is gone: the others still go
    assert world.codoh.send(cid, "and again", attachments=kept)["ok"]
    text, images = got(agent.sent[-1])
    assert images == [] and "notes.md" in text and "screen.png" not in text


def test_only_the_chats_own_files_are_found(world, tmp_path):
    cid = world.new_chat()
    secret = tmp_path / "secret.txt"
    secret.write_text("no", encoding="utf-8")
    asked = [{"id": "../../secret", "name": "x"}, {"id": "", "rel": "../secret.txt"}, "x", {}]
    assert attachments.normalize(attachments.located(
        world.codoh.store.root, cid, world.project, asked)) == []  # fmt: skip


def test_every_step_gets_the_files(world):
    world.chatgpt = True
    world.cfg.steps_at_once = True
    claude = {"account": "claude", "agent": "claude", "model": "opus"}
    codex = {"account": "chatgpt", "agent": "codex", "model": "gpt-6.2-codex"}
    world.codoh.plan_with_ai = lambda prompt: json.dumps({"mode": "steps", "steps": [
        {**claude, "kind": "plan", "task": "Plan the page", "stage": 1},
        {**codex, "kind": "build", "task": "Build it", "stage": 2},
    ]})  # fmt: skip
    cid = world.new_chat()
    words = "Have Opus plan the page in this photo, then have Codex build it."
    assert world.codoh.send(cid, words, attachments=with_files(world, cid))["ok"]
    first = world.engines[-1]
    assert got(first.sent[-1])[1] == ["screen.png"]
    first.on_event({"type": "text", "delta": "Two columns."})
    first.on_event({"type": "done"})
    second = world.engines[-1]
    text, images = got(second.sent[-1])
    assert second.agent == "codex" and "Two columns." in text
    assert images == ["screen.png"] and "notes.md" in text


@pytest.mark.parametrize("ended_first", [False, True])
def test_stop_and_send_brings_the_files(world, monkeypatch, ended_first):
    codoh = world.codoh
    cid = world.new_chat()
    codoh.send(cid, "build the parser")
    agent, work = world.engines[-1], []
    files = with_files(world, cid)
    monkeypatch.setattr(codoh, "_background", work.append)
    if ended_first:  # the reply ends by itself just before
        route = codoh._route

        def late(chat, item, *how):
            chat.running = False
            return route(chat, item, *how)

        monkeypatch.setattr(codoh, "_route", late)
    assert codoh.send(cid, "do it like this", attachments=files, route="stop")["ok"]
    work.pop()()
    if not ended_first:
        assert agent.interrupted
        agent.on_event({"type": "done", "stopped": True})
    text, images = got(agent.sent[-1])
    assert text.startswith("do it like this") and "notes.md" in text and images == ["screen.png"]
