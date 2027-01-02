"""Core CodohManager tests: folders, chats, streaming, approvals, fallback, and OpenRouter."""

from __future__ import annotations

import json
import threading

from abdoh_core.ai import health, openrouter_api
from codoh.engine.manager import CODEX_WHY, GEMINI_WHY, NEW_CHAT, summary
from tests.codoh._helpers import codoh_world, items_of  # noqa: F401


def test_folders_chats_persistence_and_remove_project(world):
    res = world.codoh.open_folder(str(world.project))
    assert res["ok"]
    cid = world.new_chat()
    assert world.codoh.state()["chats"][0]["title"] == NEW_CHAT

    assert world.codoh.send(cid, "fix the sidebar layout")["ok"]
    eng = world.engines[-1]
    assert eng.sent == ["fix the sidebar layout"]
    eng.on_event({"type": "text", "delta": "Fixed it."})
    eng.on_event({"type": "done"})

    # Reload from disk in a fresh manager instance.
    reloaded = world.make_manager()
    loaded = reloaded.chat(cid, since=0, look=False)
    assert loaded["ok"]
    assert any(i.get("text") == "Fixed it." for i in loaded["items"])
    assert reloaded.state()["folders"][0]["exists"] is True

    removed = reloaded.remove_project(str(world.project))
    assert removed.pop("undo")
    assert removed == {"ok": True, "chats": 1, "stopped": 0}
    assert reloaded.state()["chats"] == []
    assert [f["name"] for f in reloaded.state()["folders"]] == ["No project"]  # always there
    assert world.project.is_dir()  # never touches disk
    reloaded.close_all()


def test_tool_cards_approvals_and_ask_user_question(world):
    cid = world.new_chat()
    assert world.codoh.send(cid, "update readme")["ok"]
    eng = world.engines[-1]

    eng.on_event(
        {
            "type": "tool",
            "id": "t1",
            "name": "Edit",
            "input": {"file_path": "README.md", "old_string": "old", "new_string": "new"},
        }
    )
    eng.on_event(
        {
            "type": "approval",
            "id": "req-1",
            "tool": "Bash",
            "input": {"command": "pytest"},
            "description": "Run tests",
        }
    )
    waiting = items_of(world.codoh, cid, "approval")
    assert len(waiting) == 1 and waiting[0]["state"] == "waiting"

    ans = world.codoh.answer(cid, waiting[0]["id"], "allow")
    assert ans["ok"]
    assert eng.answers[-1][:2] == ("req-1", True)

    question = {
        "question": "Which theme?",
        "options": [{"label": "Dark"}, {"label": "Light"}],
    }
    eng.on_event(
        {
            "type": "approval",
            "id": "req-2",
            "tool": "AskUserQuestion",
            "input": {"questions": [question]},
        }
    )
    q_card = items_of(world.codoh, cid, "approval")[-1]
    assert world.codoh.answer(cid, q_card["id"], "allow", {"Which theme?": "Dark"})["ok"]
    assert eng.answers[-1][2] == {"questions": [question], "answers": {"Which theme?": "Dark"}}

    eng.on_event({"type": "tool_result", "id": "t1", "ok": True, "output": "ok"})
    eng.on_event({"type": "done"})
    assert world.codoh.chat(cid, since=0, look=False)["running"] is False


def test_account_fallback_on_limit_and_health_sharing(world):
    world.chatgpt = True
    cid = world.new_chat(account="claude")
    assert world.codoh.send(cid, "refactor parser")["ok"]
    claude_eng = world.engines[-1]
    claude_eng.on_event(
        {
            "type": "done",
            "limit": True,
            "error": "You hit your Claude limit.",
            "resets_at": world.clock() + 3600,
        }
    )
    # Claude is now resting in shared health, and Codoh moved the chat to ChatGPT/Codex!
    assert health.resting(health.CODE, world.clock) is not None
    assert len(world.engines) == 2
    codex_eng = world.engines[-1]
    assert codex_eng.agent == "codex"
    codex_eng.on_event({"type": "text", "delta": "Continued on Codex."})
    codex_eng.on_event({"type": "done"})

    notes = items_of(world.codoh, cid, "note")
    assert any("continues this chat" in n.get("text", "") for n in notes)


def test_setup_hints_point_to_codoh_settings(world):
    accounts = world.codoh.accounts()
    assert accounts["chatgpt"]["ready"] is False
    assert "Settings → AI" in accounts["chatgpt"]["why"]
    assert "Coding in Codoh" not in CODEX_WHY["missing"]
    assert "Settings → AI" in GEMINI_WHY["missing"]


def test_openrouter_fallback_to_opencode_and_credit_check(world, monkeypatch):
    world.claude_ok = False
    world.cfg.openrouter_api_key = "sk-or-test"
    monkeypatch.setattr(openrouter_api, "known_credit", lambda key: 0.25)

    cid = world.new_chat(account="openrouter", model="qwen/qwen3-coder")
    assert world.codoh.send(cid, "explain this function")["ok"]
    eng = world.engines[-1]
    assert eng.agent == "opencode"
    notes = items_of(world.codoh, cid, "note")
    assert any("credit is low" in n.get("text", "") for n in notes)
    eng.on_event({"type": "text", "delta": "Done."})
    eng.on_event({"type": "done"})


def test_summary_builds_handoff_and_rejoin_context():
    items = [
        {"kind": "user", "text": "Add caching"},
        {"kind": "tool", "kind_of": "edit", "title": "cache.py", "ok": True},
        {
            "kind": "assistant",
            "text": "Added LRU cache.",
            "by": {"agent": "claude", "account": "claude", "model": "opus"},
        },
    ]
    handoff = summary(items, before="Claude Code")
    assert "Add caching" in handoff
    assert "edited cache.py" in handoff
    assert "Added LRU cache." in handoff

    rejoin = summary(items, before="Codex", rejoin=True)
    assert "worked on this chat before" in rejoin


def test_brief_describes_active_chat(world):
    cid = world.new_chat()
    world.codoh.page_open = True
    world.codoh.viewing = cid
    world.codoh.send(cid, "audit authentication")
    world.engines[-1].on_event({"type": "text", "delta": "Checking tokens."})
    brief = world.codoh.brief()
    assert "audit authentication" in brief
    assert "Checking tokens." in brief
    assert "Abdoh's coding page" not in brief


def test_two_chats_can_be_on_screen_and_one_is_in_front(world):
    one, two, three = world.new_chat(), world.new_chat(), world.new_chat()
    world.codoh.page_open = True
    world.codoh.window_open = lambda: True
    world.codoh.show([one, two], two)
    assert world.codoh.viewing == two
    assert [world.codoh.seen(c) for c in (one, two, three)] == [True, True, False]

    # each asks for its own news: that doesn't change which one you use
    world.codoh.chat(one)
    assert world.codoh.viewing == two
    world.codoh.show([one, two], one)
    world.codoh.chat(two)
    assert world.codoh.viewing == one

    # a chat just opened is on screen before the page told so
    world.codoh.chat(three)
    assert world.codoh.viewing == three
    assert [world.codoh.seen(c) for c in (one, two, three)] == [False, True, True]
    world.codoh.chat(one, look=False)  # the phone reads it
    assert world.codoh.viewing == three

    # one on another computer, or none: nothing here is seen, "this chat" stays the last one
    world.codoh.show(["pc:abc"], "pc:abc")
    assert world.codoh.viewing == three and not world.codoh.seen(three)
    world.codoh.show([], "")
    assert world.codoh.viewing == three


def test_a_wait_that_ends_late_doesnt_take_the_front_back(world):
    one, two = world.new_chat(), world.new_chat()
    rev = world.codoh.chat(one)["rev"]
    waiting = threading.Thread(target=world.codoh.chat, args=(one, rev), kwargs={"wait": 0.3})
    waiting.start()
    world.codoh.show([two], two)
    waiting.join()
    assert world.codoh.viewing == two and not world.codoh.seen(one)


def test_a_reply_from_before_the_limit_doesnt_wake_the_used_up_plan(world):
    world.chatgpt = True
    chats = [world.new_chat(), world.new_chat()]
    for cid in chats:
        assert world.codoh.send(cid, "build it")["ok"]
    first, second = world.engines
    world.clock.now += 60
    resets = world.clock.now + 7200
    first.on_event({"type": "done", "limit": True, "error": "limit", "resets_at": resets})
    world.clock.now += 5
    second.on_event({"type": "done"})  # its last answer was already on its way
    assert world.codoh.state()["limited_until"] == resets
    world.codoh.send(world.new_chat(), "fix the typo")
    assert world.engines[-1].agent == "codex"

    codex = world.engines[-1]
    codex.on_event({"type": "done"})
    chat = world.new_chat(account="claude")
    world.clock.now = resets + 1  # and a reply that began later does
    world.codoh.send(chat, "again")
    world.engines[-1].on_event({"type": "done"})
    assert world.codoh.state()["limited_until"] == 0


def test_half_an_emoji_never_loses_a_reply(world):
    """A tool's long output, cut in the middle of an emoji: the chat is saved all the same, and
    a message the page cut so is sent."""
    half = json.loads('"All tests pass \\ud83d"')
    cid = world.new_chat()
    assert world.codoh.send(cid, f"run the tests {half}")["ok"]
    agent = world.engines[-1]
    assert agent.sent == ["run the tests All tests pass \ufffd"]
    card = {"kind": "command", "title": "npm test"}
    agent.on_event({"type": "tool", "id": "t1", "card": card})
    agent.on_event({"type": "tool_result", "id": "t1", "output": half, "ok": True})
    agent.on_event({"type": "text", "delta": f"Done. {half}"})
    agent.on_event({"type": "done"})
    saved = world.codoh.store.load(cid)["items"]
    assert [i["kind"] for i in saved] == ["user", "tool", "assistant", "done"]
    assert saved[2]["text"] == "Done. All tests pass \ufffd"
