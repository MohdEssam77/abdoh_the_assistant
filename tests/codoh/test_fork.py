"""Fork a chat (story 310): /fork and Fork from here, each agent's own copy of its session, and
a summary when it has none."""

from __future__ import annotations

from pathlib import Path

from abdoh_core.ai.agents.acp import AcpAgent
from abdoh_core.ai.agents.antigravity import AntigravityChat
from abdoh_core.ai.agents.claude import ClaudeChat
from abdoh_core.ai.agents.codex import CodexChat
from codoh.phone import views
from tests.codoh._helpers import codoh_world, items_of  # noqa: F401


def reply(world, cid, text, uuid="", session="s-1"):
    assert world.codoh.send(cid, text)["ok"]
    eng = world.engines[-1]
    eng.on_event({"type": "session", "id": session})
    eng.on_event({"type": "text", "delta": f"Did: {text}"})
    eng.on_event({"type": "done", "ok": True, "uuid": uuid})
    return eng


def texts(world, cid):
    return [u["text"] for u in items_of(world.codoh, cid, "user")]


def sessions(world, cid):
    return world.codoh._chat(cid).data["sessions"]


def test_fork_from_the_end_goes_on_in_a_copy_of_claude_codes_session(world):
    cid = world.new_chat()
    reply(world, cid, "make it blue", uuid="u-1")
    reply(world, cid, "add a footer", uuid="u-2")
    done = world.codoh.fork(cid)
    assert done["ok"]
    fid = done["chat"]["id"]
    assert done["chat"]["title"].startswith("Fork of ")
    assert done["chat"]["folder"] == str(world.project) and done["chat"]["agent"] == "claude"
    assert texts(world, fid) == ["make it blue", "add a footer"]
    assert "Forked from" in items_of(world.codoh, fid, "note")[-1]["text"]
    assert sessions(world, fid) == {"claude:claude": {"session": "s-1", "cut": {"fork": True}}}
    assert "handoff" not in world.codoh._chat(fid).data

    eng = reply(world, fid, "now red", session="s-copy")
    assert eng.fork and eng.sent == ["now red"]  # its own copy: no summary needed
    assert sessions(world, fid)["claude:claude"]["session"] == "s-copy"
    assert sessions(world, cid)["claude:claude"]["session"] == "s-1"  # the first goes on as it was
    assert texts(world, cid) == ["make it blue", "add a footer"]


def test_fork_from_an_earlier_message_keeps_up_to_its_reply(world):
    cid = world.new_chat()
    reply(world, cid, "make it blue", uuid="u-1")
    reply(world, cid, "add a footer", uuid="u-2")
    first = items_of(world.codoh, cid, "user")[0]["id"]
    fid = world.codoh.fork(cid, first)["chat"]["id"]
    assert texts(world, fid) == ["make it blue"]
    assert any(i["text"] == "Did: make it blue" for i in items_of(world.codoh, fid, "assistant"))
    assert sessions(world, fid) == {
        "claude:claude": {"session": "s-1", "cut": {"fork": True, "at": "u-1"}}}  # fmt: skip
    done = items_of(world.codoh, cid, "done")[0]  # Fork from here on the reply's Done line
    assert world.codoh.fork(cid, done["id"])["ok"]


def test_the_phone_forks_from_an_answer(world):
    cid = world.new_chat()
    reply(world, cid, "make it blue", uuid="u-1")
    reply(world, cid, "add a footer", uuid="u-2")
    first = items_of(world.codoh, cid, "assistant")[0]["id"]
    done = views.post(world.codoh, "/api/codoh/fork", {"id": cid, "item": first}, False)
    assert texts(world, done["chat"]["id"]) == ["make it blue"]


def test_codex_forks_its_thread_and_rolls_back_the_later_turns(world):
    world.chatgpt = True
    cid = world.new_chat(account="chatgpt", model="gpt-6.2-codex")
    for text in ("one", "two", "three"):
        reply(world, cid, text, session="t-1")
    first = items_of(world.codoh, cid, "user")[0]["id"]
    fid = world.codoh.fork(cid, first)["chat"]["id"]
    assert texts(world, fid) == ["one"]
    assert sessions(world, fid) == {
        "codex:chatgpt": {"session": "t-1", "cut": {"fork": True, "turns": 2}}}  # fmt: skip


def test_antigravity_forks_from_the_end_and_gets_a_summary_from_earlier(world):
    world.gemini = True
    cid = world.new_chat(account="gemini", model="gemini-4-neon-high")
    reply(world, cid, "first", session="g-1")
    reply(world, cid, "second", session="g-1")
    whole = world.codoh.fork(cid)["chat"]["id"]
    assert sessions(world, whole) == {"antigravity:gemini": {"session": "g-1",
                                                             "cut": {"fork": True}}}  # fmt: skip
    first = items_of(world.codoh, cid, "user")[0]["id"]
    part = world.codoh.fork(cid, first)["chat"]["id"]
    data = world.codoh._chat(part).data
    assert data["sessions"] == {} and "first" in data["handoff"]  # no way to cut: a summary
    assert "second" not in data["handoff"]
    eng = reply(world, part, "third", session="g-2")
    assert eng.sent[0].startswith("(This chat goes on in a new session of yours")
    assert "User: first" in eng.sent[0] and "third" in eng.sent[0]


def test_when_a_chat_cant_be_forked(world):
    cid = world.new_chat()
    assert not world.codoh.fork(cid)["ok"]  # nothing to fork yet
    assert not world.codoh.fork("gone")["ok"]
    reply(world, cid, "one", uuid="u-1")
    assert world.codoh.send(cid, "two")["ok"]
    world.engines[-1].on_event({"type": "text", "delta": "…"})
    refused = world.codoh.fork(cid)
    assert not refused["ok"] and "earlier" in refused["error"]  # not mid-reply from the end
    first = items_of(world.codoh, cid, "user")[0]["id"]
    assert texts(world, world.codoh.fork(cid, first)["chat"]["id"]) == ["one"]


def test_each_agent_asks_for_its_own_fork(tmp_path):
    claude = ClaudeChat(Path("claude"), tmp_path, lambda e: None, session_id="s-1")
    claude.fork = True
    args = claude.command()
    assert args[args.index("--resume") :][:3] == ["--resume", "s-1", "--fork-session"]
    assert "--resume-session-at" not in args
    claude.resume_at = "u-1"
    args = claude.command()
    assert args.count("--fork-session") == 1 and "--resume-session-at" in args

    calls = []

    class Server:
        def request(self, method, params):
            calls.append((method, params))
            return {"thread": {"id": "t-2"}} if method == "thread/fork" else {}

        def notify(self, method):
            pass

    events = []
    codex = CodexChat(Path("codex"), tmp_path, events.append, session_id="t-1")
    codex._windows_sandbox = False
    codex.fork, codex.rollback_turns = True, 1
    codex._prepare(Server())
    assert calls[1][0] == "thread/fork" and calls[1][1]["threadId"] == "t-1"
    assert ("thread/rollback", {"threadId": "t-2", "numTurns": 1}) in calls  # on the copy
    assert codex.session_id == "t-2" and {"type": "session", "id": "t-2"} in events

    class Acp:
        info = {"agentCapabilities": {"sessionCapabilities": {"fork": {}}}}
        forked: list = []

        def hello(self):
            return self.info

        def can_fork(self):
            return AcpAgent.can_fork(self)

        def fork_session(self, session_id, cwd):
            self.forked.append(session_id)
            return {"sessionId": "g-2", "models": {}, "modes": {}}

    events.clear()
    agy = AntigravityChat(Path("agy"), tmp_path, events.append, session_id="g-1")
    agy.fork = True
    agy._prepare(Acp())
    assert Acp.forked == ["g-1"] and agy.session_id == "g-2" and not agy.fork
    assert {"type": "session", "id": "g-2"} in events


def test_going_back_to_before_a_clear_the_agent_knows_the_past_again(world):
    world.gemini = True
    cid = world.new_chat(account="gemini")  # it can't cut its session: it gets a summary
    reply(world, cid, "make it blue")
    reply(world, cid, "add a footer")
    assert world.codoh.clear(cid)["ok"]
    assert "Did:" not in reply(world, cid, "now the header").sent[-1]  # /clear: nothing before
    footer = items_of(world.codoh, cid, "user")[1]["id"]
    back = world.codoh.rewind(cid, footer)
    assert back["ok"]
    assert world.codoh.rewind_undo(cid, back["undo"])["ok"]
    assert world.codoh._chat(cid).data["fresh_at"] > 0  # cleared again, as it was
    assert world.codoh.rewind(cid, footer)["ok"]
    told = reply(world, cid, "add a menu").sent[-1]
    assert "Did: make it blue" in told and "footer" not in told


def test_a_fork_starts_after_the_last_clear_in_it(world):
    world.gemini = True
    cid = world.new_chat(account="gemini")
    reply(world, cid, "make it blue")
    world.codoh.clear(cid)
    reply(world, cid, "add a footer")
    world.codoh.clear(cid)
    reply(world, cid, "now the header")
    footer = items_of(world.codoh, cid, "user")[1]["id"]
    fid = world.codoh.fork(cid, footer)["chat"]["id"]
    fork = world.codoh._chat(fid)
    assert fork.items[fork.data["fresh_at"]].get("cleared")
    world.codoh._chat(fid).data["sessions"] = {}
    fork.data.pop("handoff", None)
    told = reply(world, fid, "add a menu").sent[-1]
    assert "Did: add a footer" in told and "make it blue" not in told
