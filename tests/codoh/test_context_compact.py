"""How full the context is, and Compact, for every agent (ABDOH_EPIC_24.md, story 307)."""

from __future__ import annotations

import io
import json
from pathlib import Path

from abdoh_core.ai.agents import context
from abdoh_core.ai.agents.antigravity import AntigravityChat
from abdoh_core.ai.agents.claude import ClaudeChat
from abdoh_core.ai.agents.codex import CodexChat
from tests.codoh._helpers import codoh_world, items_of  # noqa: F401

CLAUDE = {"categories": [
    {"id": "system_prompt", "name": "System prompt", "tokens": 3866, "kind": "used"},
    {"id": "system_tools_deferred", "name": "System tools (deferred)", "tokens": 20720,
     "isDeferred": True, "kind": "deferred"},
    {"id": "messages", "name": "Messages", "tokens": 34000, "kind": "used"},
    {"id": "autocompact_buffer", "name": "Autocompact buffer", "tokens": 33000, "kind": "buffer"},
    {"id": "free_space", "name": "Free space", "tokens": 929134, "kind": "free"}],
    "totalTokens": 37866, "maxTokens": 1000000, "percentage": 4,
    "autoCompactThreshold": 967000, "isAutoCompactEnabled": True,
    "skills": {"skillFrontmatter": [{"name": "pdf", "source": "userSettings", "tokens": 80,
                                     "path": "C:/u/.claude/skills/pdf/SKILL.md"}]}}  # fmt: skip


def test_three_agents_answers_have_one_shape():
    claude = context.from_claude(CLAUDE)
    assert claude == {"used": 37866, "size": 1000000, "percent": 4, "auto_at": 97, "parts": [
        {"name": "System prompt", "tokens": 3866, "kind": "used"},
        {"name": "Messages", "tokens": 34000, "kind": "used"},
        {"name": "Autocompact buffer", "tokens": 33000, "kind": "buffer"},
        {"name": "Free space", "tokens": 929134, "kind": "free"}]}  # fmt: skip
    assert context.skills_of_claude(CLAUDE)[0]["name"] == "pdf"
    acp = context.from_acp({"sessionUpdate": "usage_update", "used": 90000, "size": 100000})
    assert acp == {"used": 90000, "size": 100000, "percent": 90, "parts": [], "auto_at": None}
    codex = context.from_codex({"tokenUsage": {"total": {"totalTokens": 900000},
                                               "last": {"totalTokens": 69000},
                                               "modelContextWindow": 100000}})  # fmt: skip
    assert codex["percent"] == 69 and codex["used"] == 69000
    assert context.from_acp({"used": 5}) is None  # no size: nothing to show
    assert [context.tokens(n) for n in (950, 38400, 1_000_000, 1_250_000)] == [
        "950", "38k", "1M", "1.2M"]  # fmt: skip


class Pipe(io.StringIO):
    def flush(self):
        pass


class Proc:
    def __init__(self):
        self.stdin = Pipe()

    def poll(self):
        return None


def test_claude_code_reports_its_context_after_each_reply_and_when_it_compacts(tmp_path):
    said = []
    chat = ClaudeChat(Path("claude"), tmp_path, said.append)
    chat._proc = Proc()
    chat._handle({"type": "result", "subtype": "success", "result": "ok"})
    asked = [json.loads(line) for line in chat._proc.stdin.getvalue().splitlines()]
    assert asked[-1]["request"] == {"subtype": "get_context_usage"}
    chat._handle({"type": "control_response", "response": {"subtype": "success",
                                                           "response": CLAUDE}})  # fmt: skip
    chat._handle({"type": "system", "subtype": "status", "status": "compacting"})
    chat._handle({"type": "system", "subtype": "compact_boundary",
                  "compact_metadata": {"trigger": "manual", "pre_tokens": 410000,
                                       "post_tokens": 31000}})  # fmt: skip
    kinds = [e["type"] for e in said]
    assert kinds == ["done", "context", "status", "compacted"]
    assert said[1]["context"]["percent"] == 4 and said[2]["text"] == "Compacting"
    assert said[3] == {"type": "compacted", "before": 410000, "after": 31000}


def test_antigravity_and_codex_report_theirs_and_codex_compacts_its_own_way(tmp_path):
    said = []
    agy = AntigravityChat(Path("agy"), tmp_path, said.append)
    agy._on_update("", {"sessionUpdate": "usage_update", "used": 72000, "size": 100000})
    assert said == [{"type": "context", "context": context.from_acp({"used": 72000,
                                                                     "size": 100000})}]  # fmt: skip

    said.clear()
    codex = CodexChat(Path("codex"), tmp_path, said.append)
    codex._on_message({"method": "thread/tokenUsage/updated", "params": {"tokenUsage": {
        "last": {"totalTokens": 50}, "modelContextWindow": 100}}})  # fmt: skip
    codex._completed({"type": "contextCompaction", "id": "c1"})
    assert [e["type"] for e in said] == ["context", "compacted"]

    calls = []

    class Server:
        def request(self, method, params):
            calls.append((method, params))
            return {"turn": {"id": "t1"}}

    codex._ready = True
    codex.session_id = "thread-1"
    codex.busy = True
    codex._run_turn(Server(), "/compact keep the API notes")
    assert calls == [("thread/compact/start", {"threadId": "thread-1"})]
    codex._run_turn(Server(), "/compacted is a word")
    assert calls[-1][0] == "turn/start"


def test_the_chat_keeps_its_context_and_shows_a_divider_when_compacted(world):
    cid = world.new_chat()
    assert world.codoh.send(cid, "/compact")["ok"]
    eng = world.engines[-1]
    assert eng.sent == ["/compact"]  # Claude Code and Antigravity run it from the prompt
    eng.on_event({"type": "context", "context": context.from_claude(CLAUDE), "skills": []})
    eng.on_event({"type": "compacted", "before": 410000, "after": 31000})
    eng.on_event({"type": "done", "ok": True})
    shown = world.codoh.chat(cid, since=0, look=False)
    assert shown["context"]["percent"] == 4
    note = items_of(world.codoh, cid, "note")[-1]
    assert note["compacted"] and note["text"] == "Compacted: 410k → 31k"
    again = world.make_manager()  # kept: a reopened chat shows it at once
    assert again.chat(cid, since=0, look=False)["context"]["used"] == 37866
    assert again.context(cid)["context"]["size"] == 1000000
    again.close_all()
