"""/goal: Codoh sends the next message itself until the goal is reached (codoh/engine/goals.py)."""

import sys

import pytest

from codoh.engine import goals
from codoh.engine import questions as codoh_questions
from tests.codoh._helpers import codoh_world, items_of  # noqa: F401


@pytest.fixture
def goal(world, monkeypatch):  # noqa: F811
    world.checks = []  # what each check says: True, False
    world.todo = []
    world.codoh._background = world.todo.append

    def check(goal, folder):
        worked = world.checks.pop(0)
        return worked, "" if worked else "1 failed"

    monkeypatch.setattr(goals, "check", check)

    def reply(cid, text="Tried something.", **done):
        proc = world.codoh._chat(cid).proc
        proc.on_event({"type": "text", "delta": text})
        proc.on_event({"type": "done", **done})
        while world.todo:
            world.todo.pop(0)()

    world.reply = reply
    world.goal = lambda cid: world.codoh.chat(cid, look=False)["chat"]["goal"]
    world.sent = lambda cid: world.codoh._chat(cid).proc.sent
    return world


@pytest.mark.parametrize(
    ("text", "objective", "verify", "turns"),
    [
        ('/goal Fix auth --max-turns 4 --verify "pytest -q"', "Fix auth", "pytest -q", 4),
        ("/goal Fix auth --verify pytest", "Fix auth", "pytest", 5),
        ("/goal --turns=3 Fix auth", "Fix auth", "", 3),
        ("/goal stop", "stop", "", 5),
        ("/goal", "", "", 5),
    ],
)
def test_what_a_goal_says(text, objective, verify, turns):
    found = {"objective": objective, "verify": verify, "max_turns": turns}
    assert goals.parse(text) == found


def test_other_messages_are_no_goal():
    assert goals.parse("/goals are fun") is None and goals.parse("my /goal is this") is None


def test_it_goes_on_until_the_agent_says_its_done_and_the_check_works(goal):
    cid = goal.new_chat()
    assert goal.codoh.send(cid, '/goal Fix the tests --verify "pytest -q"')["ok"]
    assert goal.sent(cid)[0].startswith("Fix the tests\n") and "`pytest -q`" in goal.sent(cid)[0]
    assert items_of(goal.codoh, cid, "user")[0]["text"].startswith("/goal Fix the tests")
    goal.checks = [False, True, True]
    goal.reply(cid, f"All done. {goals.DONE}")  # it isn't: the check says so
    assert goal.goal(cid)["turn"] == 2 and "1 failed" in goal.sent(cid)[1]
    goal.reply(cid, "Fixed one more.")  # the check works, but it isn't finished
    assert goal.goal(cid)["turn"] == 3 and "succeeds now" in goal.sent(cid)[2]
    goal.reply(cid, f"Now it's done. {goals.DONE}")
    assert goal.goal(cid)["state"] == "done" and len(goal.sent(cid)) == 3
    said = [i["text"] for i in items_of(goal.codoh, cid, "assistant")]
    assert said == ["All done.", "Fixed one more.", "Now it's done."]
    assert [i.get("goal_turn") for i in items_of(goal.codoh, cid, "user")] == [None, 2, 3]


def test_it_ends_when_its_replies_are_used_up_and_can_go_on(goal):
    cid = goal.new_chat()
    goal.codoh.send(cid, "/goal Fix it --turns 2")
    goal.reply(cid)
    goal.reply(cid)
    assert goal.goal(cid)["state"] == "used_up" and len(goal.sent(cid)) == 2
    assert "isn't reached after 2 replies" in items_of(goal.codoh, cid, "note")[-1]["text"]
    assert goal.codoh.goal_go_on(cid)["ok"]
    goal.todo.pop(0)()
    assert goal.goal(cid)["turn"] == 3 and len(goal.sent(cid)) == 3


def test_stop_ends_it(goal):
    cid = goal.new_chat()
    goal.codoh.send(cid, "/goal Fix it")
    goal.codoh.stop(cid)
    goal.reply(cid, stopped=True)
    assert goal.goal(cid)["state"] == "stopped" and len(goal.sent(cid)) == 1


def test_stop_while_its_check_runs(goal):
    cid = goal.new_chat()
    goal.codoh.send(cid, "/goal Fix it")
    proc = goal.codoh._chat(cid).proc
    proc.on_event({"type": "done"})
    assert goal.goal(cid)["state"] == "checking"
    assert goal.codoh.send(cid, "/goal stop")["ok"]
    goal.todo.pop(0)()
    assert goal.goal(cid)["state"] == "stopped" and len(proc.sent) == 1


def test_an_error_ends_it_and_a_question_waits(goal):
    cid = goal.new_chat()
    goal.codoh.send(cid, "/goal Fix it")
    goal.reply(cid, error="No network")
    assert goal.goal(cid)["state"] == "failed"

    goal.gemini = True
    other = goal.new_chat(account="gemini")
    goal.codoh.send(other, "/goal Fix it")
    block = codoh_questions.EXAMPLE
    goal.reply(other, block)
    assert any(i["state"] == "waiting" for i in items_of(goal.codoh, other, "approval"))
    assert goal.goal(other)["state"] == "active" and len(goal.sent(other)) == 1


def test_your_own_message_goes_first(goal):
    cid = goal.new_chat()
    goal.codoh.send(cid, "/goal Fix it")
    goal.codoh.send(cid, "Also the docs", route="after")
    goal.reply(cid)
    assert goal.sent(cid)[1].startswith("Also the docs") and goal.goal(cid)["turn"] == 1
    goal.reply(cid)
    assert "Go on with the goal" in goal.sent(cid)[2]


def test_a_check_only_from_the_window(goal):
    cid = goal.new_chat()
    for how in ({"by_voice": True}, {"by_phone": True}):
        refused = goal.codoh.send(cid, "/goal Fix it --verify pytest", **how)
        assert not refused["ok"] and "--verify" in refused["error"]
    assert not goal.codoh.send(cid, "/goal")["ok"]
    assert goal.codoh.send(cid, "/goal Fix it", by_phone=True)["ok"]
    assert not goal.codoh.send(cid, "/goal Another")["ok"]  # while it works


def test_the_check_is_really_run(tmp_path):
    script = tmp_path / "check.py"
    script.write_text("import sys; print('Zoë'); sys.exit(len(sys.argv) - 1)", encoding="utf-8")
    run = f"& '{sys.executable}' -X utf8 check.py" if sys.platform == "win32" else (
        f"'{sys.executable}' check.py")  # fmt: skip
    assert goals.check(goals.new("x", run), tmp_path)[0] is True
    worked, said = goals.check(goals.new("x", f"{run} no"), tmp_path)
    assert worked is False and "Zo" in said
