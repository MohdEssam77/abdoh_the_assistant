"""Your own agents (abdoh_core/ai/agents/custom.py): any program that speaks ACP."""

import sys
import time

import pytest

from abdoh_core.ai.agents.custom import CustomAgents, CustomChat
from codoh.engine import manager as manager_module
from tests.codoh._helpers import codoh_world, items_of  # noqa: F401

# A small agent: it remembers its session, asks before it "runs" something, and says its mode
AGENT = """
import json, sys
mode = "agent"
def out(m): print(json.dumps({"jsonrpc": "2.0", **m}), flush=True)
def say(t): out({"method": "session/update", "params": {"sessionId": "s1", "update": {
    "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": t}}}})
MODES = {"currentModeId": "x#agent", "availableModes": [{"id": "x#agent", "name": "Agent"},
         {"id": "ask", "name": "Ask"}, {"id": "x#plan", "name": "Plan"}]}
for line in sys.stdin:
    m = json.loads(line)
    method, i = m.get("method"), m.get("id")
    if method == "initialize":
        out({"id": i, "result": {"protocolVersion": 1, "agentCapabilities": {"loadSession": True}}})
    elif method == "session/new": out({"id": i, "result": {"sessionId": "s1", "modes": MODES}})
    elif method == "session/load": say("old"); out({"id": i, "result": {"modes": MODES}})
    elif method == "session/set_mode": mode = m["params"]["modeId"]; out({"id": i, "result": {}})
    elif method == "session/prompt":
        turn = i
        out({"id": "p1", "method": "session/request_permission", "params": {"sessionId": "s1",
             "toolCall": {"toolCallId": "t1", "title": "make test", "kind": "execute"},
             "options": [{"optionId": "yes", "kind": "allow_once"}, {"optionId": "no",
             "kind": "reject_once"}]}})
    elif i == "p1":
        say(m["result"]["outcome"].get("optionId", "") + " in " + mode)
        out({"id": turn, "result": {"stopReason": "end_turn"}})
"""


@pytest.fixture
def mine(world):  # noqa: F811
    script = world.tmp_path / "agent.py"
    script.write_text(AGENT, encoding="utf-8")
    saved = world.codoh.own_agents.save(
        {"name": "My Agent", "command": sys.executable, "args": ["-u", str(script)]}
    )
    assert saved["ok"]
    return world


def wait(check, seconds=20.0):
    end = time.monotonic() + seconds
    while not (found := check()):
        assert time.monotonic() < end, "it never came"
        time.sleep(0.02)
    return found


def test_a_chat_with_one_asks_answers_and_goes_on(mine):
    codoh = mine.codoh
    group = codoh.models()["accounts"][-1]
    assert group["account"] == "custom" and group["models"][0]["id"] == "my-agent"
    cid = mine.new_chat(account="custom", model="my-agent")
    assert codoh.send(cid, "Test it")["ok"]
    card = wait(lambda: items_of(codoh, cid, "approval"))[0]
    assert card["detail"] == "make test" or "make test" in str(card)
    codoh.answer(cid, card["id"], "allow")
    wait(lambda: items_of(codoh, cid, "done"))
    said = items_of(codoh, cid, "assistant")[0]
    assert said["text"] == "yes in x#agent"  # not in its "ask", which may only answer questions
    assert said["by"]["name"] == "My Agent" and manager_module.who(said["by"]) == "My Agent"
    assert codoh._chat(cid).data["sessions"]["custom:my-agent"]["session"] == "s1"
    # full access: Codoh says yes by itself; and a new program goes on in the old session
    codoh._chat(cid).proc.close()
    codoh.configure(cid, {"mode": "full"})
    codoh.send(cid, "Again")
    wait(lambda: len(items_of(codoh, cid, "done")) == 2)
    assert [i["text"] for i in items_of(codoh, cid, "assistant")][1:] == ["yes in x#agent"]
    assert len(items_of(codoh, cid, "approval")) == 1


def test_moving_to_it_and_back(mine):
    codoh, cid = mine.codoh, mine.new_chat()
    codoh.send(cid, "Hi")
    mine.engines[-1].on_event({"type": "text", "delta": "Hello"})
    mine.engines[-1].on_event({"type": "done"})
    chat = codoh.configure(cid, {"model": "custom:my-agent"})["chat"]
    assert (chat["agent"], chat["model"], chat["agent_name"]) == ("custom", "my-agent", "My Agent")
    assert "Now with My Agent" in items_of(codoh, cid, "note")[-1]["text"]
    back = codoh.configure(cid, {"model": "claude:opus"})["chat"]
    assert back["agent"] == "claude" and back["agent_name"] is None


def test_it_is_never_picked_by_itself(mine):
    codoh = mine.codoh
    mine.claude_ok = False
    assert codoh.default_account() != "custom" and codoh._next_account("claude") is None


def test_one_that_is_gone_says_so(mine):
    codoh = mine.codoh
    cid = mine.new_chat(account="custom", model="my-agent")
    codoh.own_agents.delete("my-agent")
    assert "isn't in your list" in codoh.send(cid, "Hi")["error"]
    assert not codoh.new_chat(str(mine.project), account="custom", model="my-agent")["ok"]
    assert "custom" not in codoh.accounts()


def test_the_list(tmp_path):
    there = {"copilot": r"C:\Microsoft VS Code\bin\copilot-shim\copilot.exe", "kimi": "C:/k.exe"}
    agents = CustomAgents(tmp_path, which=there.get)
    known = {p["id"]: p["installed"] for p in agents.listed()["presets"]}
    assert known["kimi"] and not known["copilot"]  # VS Code's only offers to install it
    assert agents.add_preset("kimi")["ok"] and not agents.add_preset("cursor")["ok"]
    assert "kimi" not in [p["id"] for p in agents.listed()["presets"]]
    made = agents.save({"name": "Mine", "command": '"C:/a b/x.exe"', "args": 'run "--dir=a b"'})
    assert made["agent"]["command"] == "C:/a b/x.exe"
    assert made["agent"]["args"] == ["run", "--dir=a b"]
    assert not agents.save({"name": "mine", "command": "y"})["ok"]


def test_its_modes():
    chat = CustomChat("x", ".", print, {"id": "a", "name": "A", "command": "x", "args": []})
    modes = {"modes": {"currentModeId": "plan", "availableModes": [
        {"id": m} for m in ("plan", "ask", "default")]}}  # fmt: skip
    assert chat.wanted_mode(modes) == "default"  # an old session that was left in its plan mode
    chat.set_mode("plan")
    assert chat.wanted_mode(modes) == "plan" and chat.wanted_mode({}) == ""
    assert "sign in" in chat.problem(RuntimeError("Please log in first"))[0]
