"""What Codoh says on a call: quick answers without an AI, and the AI's ACTION lines."""

from codoh.engine import calls, voice
from codoh.engine.calls import CallBrain


class Manager:
    def __init__(self, chats=()):
        self.chats = list(chats)

    def state(self):
        return {"chats": self.chats}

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


def test_unknown_actions_are_ignored_and_failures_are_spoken(monkeypatch):
    acted = []
    b = brain(answer="Fine.\nACTION: delete_everything", acted=acted, monkeypatch=monkeypatch)
    assert b.respond("hmm").text == "Fine."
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
