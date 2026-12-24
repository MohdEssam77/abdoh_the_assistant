"""What Codoh says on a call: quick answers without an AI, and the AI's ACTION lines."""

import pytest

from codoh.engine import calls, voice
from codoh.engine.calls import CallBrain
from tests.codoh._helpers import codoh_world  # noqa: F401  (the "world" fixture)


class Manager:
    viewing = asked_aloud = ""

    def __init__(self, chats=()):
        self.chats = list(chats)

    def state(self):
        return {"chats": self.chats}

    def asking(self):
        return {c.get("id", ""): {} for c in self.chats if c.get("waiting")}

    def brief_for_abdoh(self):
        return "BRIEF"


def brain(chats=(), answer="", acted=None, monkeypatch=None):
    asked = []

    def ask(prompt, seconds=0):
        asked.append(prompt)
        return answer

    b = CallBrain(Manager(chats), ask)
    b.asked = asked
    if monkeypatch is not None:
        monkeypatch.setattr(
            voice, "act", lambda m, arg, *a, **k: acted.append(arg) or voice.Result()
        )
    return b


def test_hanging_up_and_status_never_ask_the_ai():
    b = brain([{"title": "Fix login", "running": True}])
    assert b.respond("Okay, goodbye!").hang_up
    status = b.respond("what's it doing?")
    assert "Fix login" in status.text and not status.hang_up
    assert b.asked == []


def test_yes_only_means_allow_when_something_is_waiting(monkeypatch):
    acted = []
    b = brain(
        [{"title": "A", "running": True, "waiting": True}], acted=acted, monkeypatch=monkeypatch
    )
    assert b.respond("yes").text == "Allowed."
    assert acted == ["allow"] and b.asked == []
    acted.clear()
    idle = brain([], answer="Sure.", acted=acted, monkeypatch=monkeypatch)
    idle.respond("yes")
    assert acted == [] and idle.asked  # nothing waiting: it is a normal sentence for the AI


def wants_to_run(world, title, command):
    """A chat whose agent asks to run a command."""
    cid = world.new_chat()
    world.codoh.rename(cid, title)
    world.codoh.send(cid, "go")
    engine = world.engines[-1]
    engine.on_event(
        {"type": "approval", "id": title, "tool": "Bash", "input": {"command": command}}
    )
    return cid, engine


def test_allow_it_reaches_the_chat_that_waits_not_the_one_on_the_page(world):
    waits, engine = wants_to_run(world, "Fix login", "pytest")
    here = world.new_chat()
    world.codoh.viewing = here
    b = CallBrain(world.codoh, lambda prompt, seconds=0: "Sure.", chat=lambda: here)
    assert b.respond("allow it").text == 'Allowed in "Fix login".'
    assert engine.answers == [("Fix login", True, {"command": "pytest"}, None)]
    assert b.respond("allow it").text == "Sure."  # nothing waits any more: an ordinary sentence


def test_a_yes_never_allows_what_another_chat_asked_unless_it_was_asked_out_loud(world):
    world.codoh._speaks_up = lambda chat: False  # nothing was said about it
    waits, engine = wants_to_run(world, "Fix login", "rm -rf build")
    here = world.new_chat()
    b = CallBrain(world.codoh, lambda prompt, seconds=0: "Then I'll add tests.", chat=lambda: here)
    assert b.respond("yes").text == "Then I'll add tests." and engine.answers == []
    world.codoh._speaks_up = lambda chat: True
    other, engine = wants_to_run(world, "Colours", "npm test")
    assert world.codoh.asked_aloud == other  # "Codoh wants to run a command: npm test. Allow it?"
    assert b.respond("no").text == 'Okay, I said no in "Colours".'
    assert engine.answers[0][:2] == ("Colours", False)


def test_a_yes_answers_the_agents_question(world):
    cid = world.new_chat()
    world.codoh.send(cid, "go")
    engine = world.engines[-1]
    asks = {"questions": [{"question": "Delete the old one too?", "options": []}]}
    engine.on_event({"type": "approval", "id": "q", "tool": voice.QUESTION, "input": asks})
    b = CallBrain(world.codoh, lambda prompt, seconds=0: "", chat=lambda: cid)
    assert b.respond("Yes.").text == "Okay, I told it."
    assert engine.answers[0][2]["answers"] == {"Delete the old one too?": "yes."}


def test_a_phone_calls_wishes_go_to_the_phones_chat(world):
    on_the_computer, on_the_phone = world.new_chat(), world.new_chat()
    world.codoh.viewing = on_the_computer
    answers = iter(["Okay.\nACTION: set | full access, high effort", "Yes.\nACTION: send | Hi"])
    b = CallBrain(
        world.codoh, lambda p, seconds=0: next(answers), chat=lambda: on_the_phone, by_phone=True
    )
    b.respond("give it full access and high effort")
    b.respond("say hi to it")
    chat = world.codoh._chat(on_the_phone)
    assert (chat.data["mode"], chat.data["effort"]) == ("full", "high")
    assert world.codoh._chat(on_the_computer).data["mode"] == "ask"
    assert world.engines[-1].sent == ["Hi"] and chat.phone and not chat.voice


def test_the_ai_answers_briefly_and_its_action_is_run(monkeypatch):
    acted = []
    b = brain(
        answer="On it, I'm telling the agent.\nACTION: send | add a test",
        acted=acted,
        monkeypatch=monkeypatch,
    )
    reply = b.respond("add a test please")
    assert list(reply.sentences) == ["On it, I'm telling the agent."]
    assert acted == ["send | add a test"]
    assert "BRIEF" in b.asked[0] and "add a test please" in b.asked[0]


@pytest.mark.parametrize(
    ("line", "verb"),
    [
        ("allow", "allow"),
        ("allow, always | run the tests, and don't ask again", "always"),
        ("allow | always", "always"),
        ("allow | always, run the tests", "always"),
        ("Always allow", "always"),
        ("allow | run the tests", "allow"),
        ("allow | it can always run them", "allow"),
        ("deny, always", "deny"),
        ("set | full access", "set"),
        ("stop", "stop"),
        ("**set** | ask first", "set"),
        ("delete everything", "delete_everything"),
        ("", ""),
    ],
)
def test_the_verb_of_an_action_line(line, verb):
    assert voice.the_verb(line) == verb


def test_unknown_actions_and_failures_are_spoken(monkeypatch):
    acted = []
    b = brain(answer="Fine.\nACTION: delete_everything", acted=acted, monkeypatch=monkeypatch)
    assert b.respond("hmm").text == f"Fine. {voice.UNKNOWN}"  # its words said it's done
    assert acted == []
    monkeypatch.setattr(voice, "act", lambda *a, **k: voice.Result("It isn't waiting."))
    b2 = brain(answer="Allowing.\nACTION: allow")
    assert "isn't waiting" in b2.respond("let it").text


def test_no_answer_is_said_out_loud_and_the_talk_is_remembered():
    b = brain(answer="")
    assert "didn't get an answer" in b.respond("anything").text
    b.ask = lambda p, seconds=0: "Hello there."
    b.respond("second")
    assert ("You", "second") in b.turns and ("Codoh", "Hello there.") in b.turns


def test_status_words():
    assert calls.status_words({"chats": []}).startswith("Nothing")
    said = calls.status_words(
        {
            "chats": [
                {"title": "A", "running": True},
                {"title": "B", "running": True, "waiting": True},
            ]
        }
    )
    assert '"A"' in said and "waiting for you" in said


def test_a_task_that_only_mentions_status_goes_to_the_ai():
    b = brain(answer="On it.")
    for said in ("add a status bar", "what's going on with the login bug?", "fix what is left"):
        assert b.respond(said).text == "On it."
    assert len(b.asked) == 3
    for said in ("What's the status?", "Okay, what are you working on right now?"):
        assert b.respond(said).text.startswith("Nothing is running")
    assert len(b.asked) == 3


# ----- what you answer after a spoken notice (no call) -----


def answering(world, notice, ai=""):
    cid, engine = wants_to_run(world, "Fix login", "pytest")
    asked = []
    b = CallBrain(
        world.codoh, lambda p, seconds=0: asked.append(p) or ai, chat=lambda: cid, after=notice
    )
    b.asked = asked
    return b, engine


def test_thanks_is_the_end_of_it_but_okay_to_a_question_allows(world):
    b, engine = answering(world, "Codoh wants to run a command: pytest. Allow it?")
    first = b.respond("Okay.")
    assert first.text == "Allowed." and not first.hang_up and engine.answers
    for words in ("Okay, thanks.", "Great, thank you Codoh!", "Not now", "Got it, that's all."):
        reply = b.respond(words)
        assert reply.hang_up and list(reply.sentences) == [], words
    assert b.asked == []


def test_talk_that_is_not_for_codoh_is_not_answered_or_remembered(world):
    b, engine = answering(world, "Codoh is done: The login works.", ai="IGNORE.")
    reply = b.respond("Mom, what's for dinner?")
    assert list(reply.sentences) == [] and not reply.hang_up
    assert "answer exactly IGNORE" in b.asked[0] and "Codoh is done: The login works." in b.asked[0]
    on_a_call = CallBrain(world.codoh, lambda p, seconds=0: b.asked.append(p) or "", chat=b.chat)
    assert on_a_call.respond("Is it done?").text  # on a call every word is meant for it
    assert "IGNORE" not in b.asked[-1]
