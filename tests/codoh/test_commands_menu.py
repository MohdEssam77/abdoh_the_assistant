"""The / menu: each agent's own commands and skills, and /clear (ABDOH_EPIC_24.md, story 306)."""

from __future__ import annotations

import time
from pathlib import Path

from abdoh_core.ai.agents import commands
from abdoh_core.ai.agents.antigravity import AntigravityChat
from abdoh_core.ai.agents.appserver import AppServerError
from abdoh_core.ai.agents.claude import ClaudeChat
from abdoh_core.ai.agents.codex import CodexChat
from tests.codoh._helpers import codoh_world, items_of  # noqa: F401

INIT = {"models": [], "account": {}, "commands": [
    {"name": "compact", "description": "Free up context", "builtin": True},  # Codoh's own
    {"name": "usage", "description": "Show usage", "aliases": ["cost"], "builtin": True},
    {"name": "config", "description": "Set a setting", "builtin": True},  # its terminal only
    {"name": "agents", "description": "(removed) Ask Claude", "builtin": True},
    {"name": "__remote-workflow", "description": "Server only", "builtin": True},
    {"name": "init", "description": "Initialize a new CLAUDE.md file with codebase documentation",
     "argumentHint": "", "builtin": True},
    {"name": "review", "description": "Review a pull request. Then more words.",
     "argumentHint": "[pr]", "builtin": True},
    {"name": "ship-notes", "description": "Write the release notes", "source": "project"},
    {"name": "commit-tidy", "description": "Tidy commits", "source": "user"},
    {"name": "docs:write", "description": "Write docs", "source": "synced"},
    {"name": "pdf", "description": "PDF files"},
    {"name": "init", "description": "A second init is left out", "builtin": True},
]}  # fmt: skip


def names(found):
    return [(c["group"], c["name"]) for c in found]


def test_claude_codes_commands_are_grouped_and_its_terminal_ones_left_out():
    found = commands.from_claude(INIT)
    assert names(found) == [
        ("Built in", "init"), ("Built in", "review"), ("This project", "ship-notes"),
        ("Your skills", "commit-tidy"), ("Plugins", "docs:write"), ("Skills", "pdf"),
    ]  # fmt: skip
    review = found[1]
    assert review == {"name": "review", "about": "Review a pull request.", "group": "Built in",
                      "hint": "[pr]", "insert": "/review "}  # fmt: skip


def test_antigravitys_and_codexs_lists():
    acp = commands.from_acp({"sessionUpdate": "available_commands_update", "availableCommands": [
        {"name": "compact", "description": "Codoh's own"},
        {"name": "plan", "description": "Make a plan first", "input": {"hint": "what to plan"}},
        {"name": "plan", "description": "twice"}]})  # fmt: skip
    assert acp == [{"name": "plan", "about": "Make a plan first", "group": "Built in",
                    "hint": "what to plan", "insert": "/plan "}]  # fmt: skip
    codex = commands.from_codex({"data": [{"cwd": "x", "skills": [
        {"name": "deploy", "description": "Deploy it", "scope": "repo"},
        {"name": "mine", "shortDescription": "Short", "description": "Long", "scope": "user"},
        {"name": "off", "description": "Turned off", "enabled": False}]}]})  # fmt: skip
    assert names(codex) == [("This project", "deploy"), ("Your skills", "mine")]
    assert codex[1]["about"] == "Short" and codex[0]["insert"] == "$deploy "


def test_each_agent_says_its_commands(tmp_path):
    said = []
    claude = ClaudeChat(Path("claude"), tmp_path, said.append)
    claude._handle({"type": "control_response", "response": {"subtype": "success",
                                                              "response": INIT}})  # fmt: skip
    assert [e["type"] for e in said] == ["ready", "commands"]
    assert said[1]["commands"][0]["name"] == "init"

    said.clear()
    agy = AntigravityChat(Path("agy"), tmp_path, said.append)
    agy._loading = True  # even while a session loads
    plan = [{"name": "plan", "description": "Plan"}]
    agy._on_update("", {"sessionUpdate": "available_commands_update", "availableCommands": plan})
    listed = commands.from_acp({"availableCommands": plan})
    assert said == [{"type": "commands", "commands": listed}]

    class Server:
        def __init__(self, answer):
            self.answer = answer

        def request(self, method, params):
            assert method == "skills/list" and params == {"cwds": [str(tmp_path)]}
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer

    said.clear()
    codex = CodexChat(Path("codex"), tmp_path, said.append)
    codex._skills(Server({"data": [{"skills": [{"name": "deploy", "description": "D"}]}]}))
    assert said[0]["commands"][0]["insert"] == "$deploy "
    said.clear()
    codex._skills(Server(AppServerError("unknown method")))  # an older Codex
    assert said == []


def test_the_manager_keeps_them_per_folder_and_asks_claude_code_ahead(world):
    cid = world.new_chat()
    asked = []

    def probe(exe, folder):
        asked.append(folder)
        return {"models": [], "plan": "", "commands": [{"name": "init", "group": "Built in"}]}

    world.codoh._probe = probe
    first = world.codoh.commands(cid)
    assert first["agent"] == "claude"
    for _ in range(100):
        if world.codoh.commands(cid)["known"]:
            break
        time.sleep(0.02)
    got = world.codoh.commands(cid)
    assert got["known"] and got["items"] == [{"name": "init", "group": "Built in"}]
    assert asked == [world.project]  # in the chat's folder, once
    assert world.codoh.send(cid, "hi")["ok"]
    world.engines[-1].on_event({"type": "commands", "commands": [{"name": "review"}]})
    assert world.codoh.commands(cid)["items"] == [{"name": "review"}]  # what it says wins
    assert world.codoh.commands("nope") == {"agent": "", "items": [], "known": False,
                                            "loading": False}  # fmt: skip


def test_clear_starts_a_fresh_session_and_nothing_before_is_handed_over(world):
    cid = world.new_chat()
    assert world.codoh.send(cid, "make the sidebar blue")["ok"]
    eng = world.engines[-1]
    eng.on_event({"type": "session", "id": "s-1"})
    eng.on_event({"type": "text", "delta": "Done: it's blue."})
    eng.on_event({"type": "done", "ok": True})
    assert world.codoh.clear(cid) == {"ok": True}
    assert eng.closed
    assert "A fresh start" in items_of(world.codoh, cid, "note")[-1]["text"]
    assert world.codoh.send(cid, "now add a footer")["ok"]
    fresh = world.engines[-1]
    assert fresh is not eng and fresh.settings.get("session_id", "") == ""
    assert fresh.sent == ["now add a footer"]  # no summary of what came before
    fresh.on_event({"type": "text", "delta": "…"})  # running: /clear waits
    assert not world.codoh.clear(cid)["ok"]
