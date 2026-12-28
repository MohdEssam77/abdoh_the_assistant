"""Small jobs get small requests (ABDOH_EPIC_28.md, story 382): what a check carries along."""

from pathlib import Path

import pytest

from abdoh.claude.brain import CHECKING, RAW_SYSTEM, READ, SEEK, raw_system
from abdoh.config import ClaudeConfig, Config
from abdoh.memory import Memory
from tests.test_claude_code import FakePopen, make_brain

REPLY = ['{"type": "result", "subtype": "success", "result": "NO"}']


def started(tmp_path, raw, **claude):
    """(what Claude Code was started with, its instructions) for a question asked apart."""
    popen = FakePopen(REPLY)
    brain = make_brain(tmp_path, popen, **claude)
    with brain.apart(30.0, raw=raw):
        assert "".join(brain.stream("Did Anna reply?")) == "NO"
    args = popen.calls[0][0]
    told = Path(args[args.index("--system-prompt-file") + 1]).read_text(encoding="utf-8")
    return args, told, popen.procs[0].stdin.lines[0]


def option(args, name):
    return args[args.index(name) + 1]


def test_a_check_that_only_reads_has_no_tools(tmp_path):
    args, told, sent = started(tmp_path, READ, connectors=["Gmail"])
    assert option(args, "--tools") == option(args, "--allowedTools") == ""
    assert "--safe-mode" in args and "--strict-mcp-config" in args  # no connectors either
    assert told.startswith(CHECKING) and len(told) < 2000 and "ACTION" not in told
    assert "Did Anna reply?" in sent


def test_a_check_that_looks_things_up_gets_only_those_tools(tmp_path):
    args, told, _ = started(tmp_path, SEEK, connectors=["Gmail"])
    assert option(args, "--tools") == "WebSearch,WebFetch,ToolSearch"
    assert option(args, "--allowedTools") == "WebSearch,WebFetch,ToolSearch,mcp__claude_ai_Gmail"
    assert "--strict-mcp-config" not in args  # the connector loads
    assert "--add-dir" not in args  # none of your files
    assert "ACTION mail: search" in told and "in the user's Gmail with your tools" in told
    assert len(told) < 3000


def test_no_web_for_a_check_when_you_turned_it_off(tmp_path):
    args, told, _ = started(tmp_path, SEEK, allow_web=False, connectors=[])
    assert option(args, "--tools") == "" and "--safe-mode" in args


def test_the_browsers_agent_is_told_as_little_as_before(tmp_path):
    _, told, _ = started(tmp_path, True, connectors=["Gmail"])
    assert told == RAW_SYSTEM


def test_a_check_knows_who_your_sister_is_and_what_you_asked_for(tmp_path):
    cfg = Config(app_dir=tmp_path, claude=ClaudeConfig(instructions="Answer in German."))
    Memory(tmp_path / "memory.yaml").add("Their sister is called Lina.")
    told = raw_system(cfg, READ)
    assert "Their sister is called Lina." in told and "Answer in German." in told
    cfg.memory = False
    assert "Lina" not in raw_system(cfg, READ)


@pytest.mark.parametrize("raw, web", [(READ, False), (SEEK, True), (True, False)])
def test_gemini_may_read_the_web_only_for_a_check_that_needs_it(tmp_path, raw, web):
    from abdoh.claude.gemini import GeminiPlanBrain

    brain = GeminiPlanBrain(Config(app_dir=tmp_path))
    chosen = []

    class Agent:
        def new_session(self, folder, seconds):
            return {"sessionId": "s"}

        def choose(self, request, option):
            chosen.append(option)

    brain._agent = Agent()
    options = [{"optionId": "yes", "kind": "allow_once"}, {"optionId": "no", "kind": "reject_once"}]
    with brain.apart(30.0, raw=raw):
        brain._new_session(brain._agent, tmp_path, raw=True)
        for call in ({"kind": "fetch", "rawInput": {"query": "x"}},
                     {"kind": "execute", "title": "Bash"}):  # fmt: skip
            brain._approve(1, {"sessionId": "s", "toolCall": call, "options": options})
        text = brain.blocks("Did Anna reply?", None, True)[0]["text"]
    assert chosen == ["yes" if web else "no", "no"]
    assert text.endswith("Did Anna reply?") and text.startswith(CHECKING) == (raw is not True)
