"""On a voice call the chat's own agent answers: a copy of its session (engine/call_agent.py)."""

import threading
from pathlib import Path

import pytest

from abdoh_core.ai.agents.claude import ClaudeChat
from codoh.engine import call_agent, voice
from codoh.engine.calls import CallBrain
from tests.codoh._helpers import codoh_world  # noqa: F401  (the "world" fixture)


@pytest.fixture
def call(world):
    """A chat whose Claude Code works in session s1, and a call about it."""
    cid = world.new_chat()
    world.codoh.configure(cid, {"model": "claude:opus", "mode": "full", "effort": "max"})
    world.codoh.send(cid, "Add a dark mode")
    world.agent = world.engines[-1]
    world.agent.on_event({"type": "session", "id": "s1"})
    world.asked = []

    def quick(prompt, seconds=0):
        world.asked.append(prompt)
        return "The quick AI's answer."

    world.showing = cid
    brain = CallBrain(world.codoh, quick, chat=lambda: world.showing)
    yield brain
    brain.close()


def says(engine, *pieces, **over):
    for piece in pieces:
        engine.on_event({"type": "text", "delta": piece})
    engine.on_event({"type": "done", "ok": True, **over})


def test_a_copy_of_the_agent_answers_while_the_agent_works_on(world, call):
    reply = call.respond("What are you doing?")
    copy = world.engines[-1]
    assert copy is not world.agent and copy.fork and copy.aside
    assert copy.settings["session_id"] == "s1" and copy.settings["model"] == "opus"
    assert copy.settings["mode"] == "ask" and copy.settings["effort"] == "low"  # a quick answer
    assert "The user says: What are you doing?" in copy.sent[0]
    assert "ACTION: <verb>" in copy.sent[0]  # and what it can do
    sentences = iter(reply.sentences)
    copy.on_event({"type": "text", "delta": "I'm on the **dark mode**. Next"})
    assert next(sentences) == "I'm on the dark mode."  # said while the rest is being written
    says(copy, " come the tests")
    assert list(sentences) == ["Next come the tests."]
    assert world.agent.sent == ["Add a dark mode"] and not world.agent.interrupted
    assert world.asked == [] and world.codoh._chat(world.showing).running
    assert call.turns[-1] == ("Codoh", "I'm on the dark mode. Next come the tests.")


def test_the_next_question_goes_to_the_same_copy_with_what_happened_since(world, call):
    first = call.respond("Hi")
    copy = world.engines[-1]
    says(copy, "Hello.")
    assert list(first.sentences) == ["Hello."]
    world.agent.on_event({"type": "text", "delta": "The switch is in the top bar."})
    second = call.respond("Where is the switch?")
    assert world.engines[-1] is copy and "The switch is in the top bar." in copy.sent[1]
    assert "ACTION: <verb>" not in copy.sent[1]  # it was told once
    says(copy, "In the top bar.")
    assert list(second.sentences) == ["In the top bar."]


def test_its_action_lines_are_done_and_never_said(world, call):
    reply = call.respond("Ask me first from now on, and add tests")
    says(world.engines[-1], "Okay, I'll ask first.\nACT", "ION: set | ask first\n",
         "`ACTION: send | Add tests for the dark mode`\nACTION: rm | everything")  # fmt: skip
    assert list(reply.sentences) == ["Okay, I'll ask first.", voice.QUEUED, voice.UNKNOWN]
    chat = world.codoh._chat(world.showing)
    assert chat.data["mode"] == "ask"
    assert [q["text"] for q in chat.queue] == ["Add tests for the dark mode"]


def test_an_action_line_right_after_the_words(world, call):
    reply = call.respond("Think harder and ask me first")
    says(world.engines[-1], "I'll do that. ACTION: set | high effort\nACTION: set | ask first")
    assert list(reply.sentences) == ["I'll do that."]
    data = world.codoh._chat(world.showing).data
    assert (data["mode"], data["effort"]) == ("ask", "high")


def test_an_answer_that_only_acts_is_confirmed_and_a_failure_is_said(world, call):
    reply = call.respond("Make it think harder")
    says(world.engines[-1], "ACTION: set | high effort")
    assert list(reply.sentences) == ["Done."]
    reply = call.respond("And be faster")
    says(world.engines[-1], "Switching.\nACTION: set | faster")
    assert list(reply.sentences)[1].startswith("Codoh has no model")


def test_it_may_look_but_not_change_anything(world, call):
    call.respond("Fix it yourself")
    copy = world.engines[-1]
    for n, (tool, data) in enumerate([
        ("Read", {"file_path": "app.py"}), ("Bash", {"command": "git log -3"}),
        ("Bash", {"command": "rm app.py"}), ("Edit", {"file_path": "app.py"}),
        (voice.QUESTION, {"questions": []}),
    ]):  # fmt: skip
        copy.on_event({"type": "approval", "id": str(n), "tool": tool, "input": data})
    assert [allowed for _, allowed, _, _ in copy.answers] == [True, True, False, False, False]


def test_talking_over_it_stops_that_answer_and_what_it_wanted_to_do(world, call):
    first = call.respond("Give it full access")
    copy = world.engines[-1]
    copy.interrupt = lambda: says(copy, stopped=True)
    copy.on_event({"type": "text", "delta": "Okay. Full access.\nACTION: set | ask first"})
    assert next(iter(first.sentences)) == "Okay."
    second = call.respond("No, wait")
    assert world.codoh._chat(world.showing).data["mode"] == "full"  # it was cut off before that
    says(copy, "Nothing changed.")
    assert list(second.sentences) == ["Nothing changed."]


def test_the_quick_ai_answers_when_the_copy_fails_or_there_is_none(world, call):
    reply = call.respond("Hi")
    copy = world.engines[-1]
    copy.on_event({"type": "done", "ok": False, "error": "Claude's limit is used up."})
    assert list(reply.sentences) == ["The quick AI's answer."] and copy.closed
    made = len(world.engines)
    assert call.respond("Again?").text == "The quick AI's answer."  # it isn't tried again
    world.showing = world.new_chat()  # a new chat has no session yet
    assert call.respond("And here?").text.endswith("The quick AI's answer.")
    assert len(world.engines) == made
    world.cfg.call_agent = False
    assert world.codoh.call_agent(world.showing) is None


def test_a_newer_copy_follows_when_the_agent_did_a_lot_since(world, call):
    reply = call.respond("Hi")
    old = world.engines[-1]
    says(old, "Hello.")
    list(reply.sentences)
    chat = world.codoh._chat(world.showing)
    for n in range(call_agent.STALE + 1):
        chat.add("tool", title=f"Read {n}.py", status="done")
    started = threading.Event()
    start = call._start
    call._start = lambda chat_id: (start(chat_id), started.set())[0]
    says(old, "") if call.respond("Still there?") else None
    assert started.wait(5) and world.engines[-1] is not old
    for _ in range(100):  # it's put in place a moment later
        if call._newer is not None:
            break
        threading.Event().wait(0.02)
    call.respond("And now?")
    newer = world.engines[-1]
    assert old.closed and "Codoh: Hello." in newer.sent[0]  # it knows the call so far


def test_a_call_that_ends_closes_the_copy(world, call):
    reply = call.respond("Hi")
    copy = world.engines[-1]
    call.close()
    assert copy.closed and list(reply.sentences) == [] and world.asked == []


def test_claude_codes_copy_asks_before_every_change_and_leaves_no_file():
    copy = ClaudeChat(Path("claude.exe"), Path("."), lambda event: None, mode="ask")
    copy.session_id, copy.fork, copy.aside = "s1", True, True
    args = copy.command()
    assert "--fork-session" in args and "--no-session-persistence" in args
    rules = args[args.index("--settings") + 1]
    assert all(f'"{tool}"' in rules for tool in ("Bash", "Edit", "Write"))


def test_after_a_notice_the_copy_knows_it_and_may_ignore_what_it_hears(world, call):
    notice = "Codoh is done: The dark mode works."
    heard = CallBrain(world.codoh, call.ask, chat=lambda: world.showing, after=notice)
    reply = heard.respond("Did you feed the cat?")
    copy = world.engines[-1]
    assert f"Codoh: {notice}" in copy.sent[0] and "answer exactly IGNORE" in copy.sent[0]
    says(copy, "IGN", "ORE")
    assert list(reply.sentences) == [] and world.asked == []
    assert heard.turns[-1] == ("Codoh", notice)  # as if it was never said
    reply = heard.respond("Great, now commit it")
    says(copy, "ACTION: send | Commit the dark mode")
    assert list(reply.sentences) == [voice.QUEUED]
    heard.close()


def test_news_said_on_the_call_is_known_to_the_copy(world, call):
    first = call.respond("Hi")
    copy = world.engines[-1]
    says(copy, "Hello.")
    assert list(first.sentences) == ["Hello."]
    call.told('Codoh is done: "Colours" has a new palette.')
    call.respond("Nice, which colours?")
    assert "has a new palette" in copy.sent[1] and "IGNORE" not in copy.sent[1]
    says(copy, "Blue and green.")
    call.respond("And?")
    assert "has a new palette" not in copy.sent[2]  # told once


def test_hanging_up_while_a_copy_starts_leaves_none_running(world, call):
    """Before: a copy that was still starting when you hung up stayed there for good."""
    made = []
    start = call._start

    def slow(chat_id):
        agent = start(chat_id)
        made.append(agent)
        call.close()  # you hang up now
        return agent

    call._start = slow
    call._renew()
    assert made and not made[0].alive() and call._newer is None
    call._start = start
    before = len(world.engines)
    assert call._ready() is None and len(world.engines) == before
