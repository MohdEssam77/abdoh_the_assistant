"""Codoh's agents (story 169): one model list, "@sonnet ..." in a message, a session per
agent, and chats from before agents."""

import json

import pytest
from test_codoh_manager import World, items

from abdoh_core.ai.agents import agent_for
from abdoh_core.ai.agents.models import find, mention, norm
from codoh.engine.manager import BUSY, UNKNOWN_MODEL
from codoh.engine.store import CodohStore

GROUPS = [
    {"account": "claude", "agent": "claude", "models": [
        {"id": "opus", "name": "Opus 5.5"}, {"id": "sonnet", "name": "Sonnet 5.5"},
        {"id": "claude-haiku-5-5", "name": "Haiku 5.5"}]},
    {"account": "chatgpt", "agent": "codex", "models": [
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


def test_a_name_on_a_line_of_its_own():
    found, rest, name = mention("@opus 5.5\nfix the bug\n\nand the docs", GROUPS)
    assert [m["model"] for m in found] == ["opus"] and name == "opus 5.5"
    assert rest == "fix the bug\n\nand the docs"
    assert mention("@opus\n\n> 5 steps", GROUPS)[1] == "> 5 steps"
    assert mention("@", GROUPS) == ([], "@", "")


def test_an_agent_for_each_account():
    assert agent_for("claude") == "claude" and agent_for("chatgpt") == "codex"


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
    assert engine.agent == "codex" and engine.settings["model"] == "gpt-6.2"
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
    world.codex_models = [
        {"id": "gpt-6.2", "name": "GPT-6.2", "line": ""},
        {"id": "gpt-6.2-mini", "name": "GPT-6.2 mini", "line": ""},
    ]
    result = codoh.send(chat_id, "@gpt fix it")
    assert not result["ok"] and result["error"].startswith("Which one: GPT-6.2 (ChatGPT) or")
    assert [c["model"] for c in result["choices"]] == ["gpt-6.2", "gpt-6.2-mini"]
    assert world.engines == [] and items(codoh, chat_id, "user") == []  # nothing sent
    other = world.chat()  # a name that's no model (or file) is plain text now (epic 17)
    result = codoh.send(other, "@sam fix it")
    assert result["ok"] and items(codoh, other, "user")[-1]["text"] == "@sam fix it"


def test_a_model_of_an_account_that_isnt_there_isnt_offered(tmp_path):
    world = World(tmp_path, chatgpt=False)
    _wait_for_models(world)
    chat_id = world.chat()
    assert not world.codoh.send(chat_id, "@gpt-6.2 hi")["ok"]


def test_a_chat_from_before_agents(tmp_path):
    """A chat of Codoh's own ChatGPT agent (gone in story 170) goes on with Codex."""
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
    assert (listed["agent"], listed["account"]) == ("codex", "chatgpt")
    assert "engine" not in listed
    chat = store.load("c1")
    assert (chat["agent"], chat["account"]) == ("codex", "chatgpt") and "engine" not in chat
    assert chat["sessions"] == {"claude:claude": {"session": "s-9"}}
    assert chat["items"][1]["by"] == {"agent": "claude", "account": "claude", "model": "opus"}
    assert "claude_session" not in chat and "openai_items" not in chat
    assert store.load("c1") == chat  # read again: the same


def test_an_old_chatgpt_chat_goes_on_with_codex_told_what_happened(world):
    root = world.codoh.store.root
    (root / "chats").mkdir(parents=True, exist_ok=True)
    old = {
        "id": "c1", "title": "Old", "folder": str(world.folder), "engine": "chatgpt",
        "model": "gpt-6.2", "openai_items": [{"role": "user"}],
        "items": [{"id": "a", "kind": "user", "text": "What does calc.py do?"},
                  {"id": "b", "kind": "assistant", "text": "It adds.", "engine": "chatgpt",
                   "model": "gpt-6.2"}],
    }  # fmt: skip
    (root / "chats" / "c1.json").write_text(json.dumps(old), encoding="utf-8")
    assert world.codoh.send("c1", "Now add tests")["ok"]
    [codex] = world.engines
    assert codex.agent == "codex" and codex.settings["session_id"] == ""
    told = codex.sent[0]
    assert told.startswith("(This chat started with another coding assistant, ChatGPT (gpt-6.2")
    assert "User: What does calc.py do?" in told and "ChatGPT (gpt-6.2): It adds." in told
    assert told.endswith("Now add tests") and told.count("Now add tests") == 1
    codex.on_event({"type": "session", "id": "th-1"})
    codex.on_event({"type": "done", "ok": True})
    world.codoh.send("c1", "and the docs")
    assert codex.sent[1] == "and the docs"  # once is enough


def test_a_first_message_that_failed_isnt_a_past(tmp_path):
    world = World(tmp_path, chatgpt=False)
    chat_id = world.chat(account="chatgpt")
    assert not world.codoh.send(chat_id, "hi")["ok"]  # Codex isn't signed in
    world.chatgpt = True
    assert world.codoh.send(chat_id, "hello again")["ok"]
    assert world.engines[0].sent == ["hello again"]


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
    assert chatgpt.agent == "codex" and chatgpt.sent[0].endswith("and the docs")
    assert "@gpt-6.2" not in chatgpt.sent[0]
    assert items(codoh, chat_id, "user")[-1]["text"] == "@gpt-6.2 and the docs"
