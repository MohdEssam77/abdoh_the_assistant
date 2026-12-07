"""Codoh's agents (story 169): one model list, "@sonnet ..." in a message, a session per
agent, and chats from before agents."""

import json

import pytest
from test_codoh_manager import World, items

from abdoh.codoh.agents import agent_for
from abdoh.codoh.agents.models import find, mention, norm
from abdoh.codoh.manager import BUSY, UNKNOWN_MODEL
from abdoh.codoh.store import CodohStore

GROUPS = [
    {"account": "claude", "agent": "claude", "models": [
        {"id": "opus", "name": "Opus 5.5"}, {"id": "sonnet", "name": "Sonnet 5.5"},
        {"id": "claude-haiku-5-5", "name": "Haiku 5.5"}]},
    {"account": "chatgpt", "agent": "chatgpt", "models": [
        {"id": "gpt-6.2", "name": "GPT-6.2"}, {"id": "gpt-6.2-mini", "name": "GPT-6.2 mini"}]},
]  # fmt: skip


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def test_names_are_matched_loosely():
    assert norm("claude-opus-5-5") == "opus55" and norm("GPT 6.2") == "gpt62"
    assert norm("anthropic/claude-sonnet") == "sonnet"
    assert [m["model"] for m in find("opus 5.5", GROUPS)] == ["opus"]
    assert [m["model"] for m in find("Opus", GROUPS)] == ["opus"]
    assert [m["model"] for m in find("son", GROUPS)] == ["sonnet"]
    assert [m["model"] for m in find("haiku", GROUPS)] == ["claude-haiku-5-5"]
    assert [m["model"] for m in find("gpt 6.2", GROUPS)] == ["gpt-6.2"]  # exact beats a prefix
    assert [m["model"] for m in find("gpt", GROUPS)] == ["gpt-6.2", "gpt-6.2-mini"]
    assert find("astra 6.2", GROUPS) == [] and find("", GROUPS) == []
    assert find("op", GROUPS) == []  # too short to mean anything


def test_a_mention_and_the_rest_of_the_message():
    found, rest, name = mention("@opus 5.5 fix the bug", GROUPS)
    assert [m["model"] for m in found] == ["opus"] and rest == "fix the bug"
    assert found[0] == {"account": "claude", "agent": "claude", "model": "opus",
                        "name": "Opus 5.5"}  # fmt: skip
    found, rest, _ = mention("  @sonnet", GROUPS)
    assert [m["model"] for m in found] == ["sonnet"] and rest == ""
    assert mention("fix @opus's bug", GROUPS) == (None, "fix @opus's bug", "")
    assert mention("@astra fix it", GROUPS) == ([], "@astra fix it", "astra")


def test_an_agent_for_each_account():
    assert agent_for("claude") == "claude" and agent_for("chatgpt") == "chatgpt"


def _wait_for_models(world):
    import time

    world.codoh.models()
    deadline = time.monotonic() + 3
    while not world.codoh.claude_models and time.monotonic() < deadline:
        time.sleep(0.01)


def test_at_a_model_sends_the_message_to_it(world):
    _wait_for_models(world)
    codoh = world.codoh
    chat_id = world.chat()
    assert codoh.send(chat_id, "@gpt-6.2 add the tests")["ok"]
    [engine] = world.engines
    assert engine.agent == "chatgpt" and engine.settings["model"] == "gpt-6.2"
    assert engine.sent == ["add the tests"]  # the mention isn't part of what it's told
    said = items(codoh, chat_id, "user")[-1]
    assert said["text"] == "@gpt-6.2 add the tests"  # the chat shows what was typed
    assert codoh.chat(chat_id)["chat"]["account"] == "chatgpt"


def test_at_a_model_alone_only_switches(world):
    _wait_for_models(world)
    codoh = world.codoh
    chat_id = world.chat()
    result = codoh.send(chat_id, "@opus")
    assert result["ok"] and result["chat"]["model"] == "opus" and world.engines == []
    assert items(codoh, chat_id, "note")[-1]["text"] == "Now with Opus 5.5."
    assert items(codoh, chat_id, "user") == []


def test_an_unknown_or_unclear_model_asks(world):
    _wait_for_models(world)
    codoh = world.codoh
    chat_id = world.chat()
    result = codoh.send(chat_id, "@astra fix it")
    assert not result["ok"] and result["error"] == UNKNOWN_MODEL.format(name="astra")
    world.codoh._chatgpt_list = [
        {"id": "gpt-6.2", "name": "GPT-6.2", "line": ""},
        {"id": "gpt-6.2-mini", "name": "GPT-6.2 mini", "line": ""},
    ]
    world.codoh._chatgpt_at = world.clock.now
    result = codoh.send(chat_id, "@gpt fix it")
    assert not result["ok"] and result["error"].startswith("Which one: GPT-6.2 (ChatGPT) or")
    assert [c["model"] for c in result["choices"]] == ["gpt-6.2", "gpt-6.2-mini"]
    assert world.engines == [] and items(codoh, chat_id, "user") == []  # nothing sent


def test_a_model_of_an_account_that_isnt_there_isnt_offered(tmp_path):
    world = World(tmp_path, chatgpt=False)
    _wait_for_models(world)
    chat_id = world.chat()
    assert not world.codoh.send(chat_id, "@gpt-6.2 hi")["ok"]


def test_a_chat_from_before_agents(tmp_path):
    root = tmp_path / "codoh"
    (root / "chats").mkdir(parents=True)
    old = {
        "id": "c1", "title": "Old", "folder": str(tmp_path), "engine": "chatgpt",
        "model": "gpt-6.2", "claude_session": "s-9", "openai_items": [{"role": "user"}],
        "items": [{"id": "a", "kind": "user", "text": "hi"},
                  {"id": "b", "kind": "assistant", "text": "Hello", "engine": "claude",
                   "model": "opus"}],
    }  # fmt: skip
    (root / "chats" / "c1.json").write_text(json.dumps(old), encoding="utf-8")
    (root / "index.json").write_text(
        json.dumps({"c1": {"id": "c1", "title": "Old", "engine": "chatgpt"}}), encoding="utf-8"
    )
    store = CodohStore(root)
    [listed] = store.chats()
    assert listed["agent"] == listed["account"] == "chatgpt" and "engine" not in listed
    chat = store.load("c1")
    assert chat["agent"] == chat["account"] == "chatgpt" and "engine" not in chat
    assert chat["sessions"] == {"claude:claude": {"session": "s-9"},
                                "chatgpt:chatgpt": {"items": [{"role": "user"}]}}  # fmt: skip
    assert chat["items"][1]["by"] == {"agent": "claude", "account": "claude", "model": "opus"}
    assert "claude_session" not in chat and "openai_items" not in chat
    assert store.load("c1") == chat  # read again: the same


def test_the_same_model_on_two_accounts_isnt_a_question():
    twice = [
        {"account": "claude", "agent": "claude", "models": [{"id": "opus", "name": "Opus"}]},
        {"account": "other", "agent": "claude", "models": [{"id": "x/opus", "name": "Opus"}]},
    ]
    assert [m["account"] for m in find("opus", twice)] == ["claude"]  # the first group's
    assert [m["account"] for m in find("opus", twice[::-1])] == ["other"]


def test_a_mention_while_it_works_waits_its_turn(world):
    _wait_for_models(world)
    codoh = world.codoh
    chat_id = world.chat()
    codoh.send(chat_id, "build it")
    claude = world.engines[0]
    assert codoh.send(chat_id, "@opus")["error"] == BUSY  # a switch waits for the end
    assert codoh.send(chat_id, "@astra and the docs")["error"].startswith("I don't know a model")
    assert codoh.send(chat_id, "@gpt-6.2 and the docs")["queued"]
    assert codoh.chat(chat_id)["queued"] == ["@gpt-6.2 and the docs"]
    claude.on_event({"type": "done", "ok": True})
    chatgpt = world.engines[1]
    assert chatgpt.agent == "chatgpt" and chatgpt.sent[0].endswith("and the docs")
    assert "@gpt-6.2" not in chatgpt.sent[0]
    assert items(codoh, chat_id, "user")[-1]["text"] == "@gpt-6.2 and the docs"
