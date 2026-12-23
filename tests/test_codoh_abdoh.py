"""Abdoh knows every agent; Codoh reaches you when you're away (ABDOH_EPIC_13.md, story 175)."""

from test_codoh_manager import items
from test_codoh_steps import GOAL, TALK, card, finish, steps_world

from abdoh import away
from codoh.engine import steps
from codoh.engine.report import report
from codoh.engine.voice import act


def running_run(tmp_path, by_voice=False):
    """GOAL's run, its first step (Opus) done: GPT-6.2 is checking the plan."""
    world = steps_world(tmp_path)
    codoh, chat_id = world.codoh, world.chat()
    if by_voice:
        codoh.viewing = chat_id
        act(codoh, f"send | {GOAL}")
    else:
        codoh.send(chat_id, GOAL)
        codoh.steps_action(chat_id, "run")
    finish(world.engines[0], "Change a - b to a + b in calc.py.")
    return world, codoh, chat_id


# ----- what Abdoh is told -----


def test_the_report_tells_the_steps_and_who_said_what(tmp_path):
    world, codoh, chat_id = running_run(tmp_path)
    text = report(codoh, "what did Opus say?", now=world.clock.now)
    assert "Now: step 2 of 3, GPT-6.2 is checking; then Sonnet 5.5 makes the changes." in text
    assert "Step 1 of 3 (plan, done): Opus 5.5, asked to: Plan the fix" in text
    assert "What it said: Change a - b to a + b in calc.py." in text
    assert "Step 3 of 3 (change, not started yet): Sonnet 5.5" in text
    assert "Opus 5.5: Change a - b to a + b in calc.py." in text  # labeled by its model
    assert "labeled with the model or agent" in text
    brief = codoh.brief(chat_id)
    assert "Now: step 2 of 3, GPT-6.2 is checking" in brief
    assert 'The latest words, by Opus 5.5: "Change a - b' in brief


def test_the_report_tells_a_discussion_turn_by_turn(tmp_path):
    world = steps_world(tmp_path)
    codoh, chat_id = world.codoh, world.chat()
    codoh.send(chat_id, TALK)
    codoh.steps_action(chat_id, "run")
    finish(world.engines[0], "Plan A: check the token first.")
    text = report(codoh, "what did GPT say?", now=world.clock.now)
    assert "Opus 5.5 & GPT-6.2 are discussing, round 1 of 3, GPT-6.2's turn" in text
    assert "\n  Opus 5.5: Plan A: check the token first." in text
    assert "then Sonnet 5.5 makes the changes" in text


def test_a_plan_written_and_a_finished_run(tmp_path):
    world, codoh, chat_id = running_run(tmp_path)
    finish(world.engines[1], "The plan is right.")
    finish(world.engines[2], "Done: calc.py adds now.")
    text = report(codoh, "is it done?", now=world.clock.now)
    assert "the run is done." in text and "Now: step" not in text
    assert "GPT-6.2: The plan is right." in text and "Sonnet 5.5: Done: calc.py" in text


def test_the_step_running_now_in_words():
    step = {"model": {"name": "Opus 5.5"}, "kind": "plan", "task": "Plan", "state": "running"}
    run = {"state": "running", "current": 0, "steps": [step]}
    assert "Now: step 1 of 1, Opus 5.5 is planning." in steps.describe(run)


# ----- the new verbs -----


def test_skip_by_voice_goes_on_with_the_next_step(tmp_path):
    world, codoh, chat_id = running_run(tmp_path, by_voice=True)
    codex = world.engines[1]
    assert not act(codoh, "skip").said and codex.interrupted
    codex.on_event({"type": "done", "ok": True, "stopped": True})
    run = card(codoh, chat_id)
    assert [s["state"] for s in run["steps"]] == ["done", "skipped", "running"]
    assert items(codoh, chat_id, "step")[1]["state"] == "skipped"
    assert "Skipped step 2." in [n["text"] for n in items(codoh, chat_id, "note")]
    sonnet = world.engines[-1]
    assert "step 3 of 3" in sonnet.sent[-1]
    finish(sonnet, "Done.")
    assert card(codoh, chat_id)["state"] == "done"


def test_skip_without_steps_says_so(tmp_path):
    world = steps_world(tmp_path)
    codoh, chat_id = world.codoh, world.chat()
    codoh.viewing = chat_id
    assert "nothing to skip" in act(codoh, "skip").said


def test_a_message_for_the_agent_working_now(tmp_path):
    world, codoh, chat_id = running_run(tmp_path, by_voice=True)
    assert not act(codoh, "to | gpt 6.2 | also check the tests").said
    codex = world.engines[1]
    finish(codex, "The plan is right.")
    assert codex.sent[-1] == "also check the tests"  # the same step gets it
    assert card(codoh, chat_id)["steps"][1]["state"] == "running"


def test_a_message_for_a_step_still_to_come(tmp_path):
    world, codoh, chat_id = running_run(tmp_path, by_voice=True)
    assert not act(codoh, "to | Sonnet | use small commits").said
    step = card(codoh, chat_id)["steps"][2]
    assert step["task"].endswith("The user adds: use small commits")
    finish(world.engines[1], "The plan is right.")
    assert "The user adds: use small commits" in world.engines[-1].sent[-1]


def test_a_message_for_an_agent_that_isnt_there(tmp_path):
    world, codoh, chat_id = running_run(tmp_path, by_voice=True)
    assert act(codoh, "to | Haiku | hi").said == "Haiku isn't working in this chat."
    plain = world.chat()
    codoh.viewing = plain
    assert act(codoh, "to | claude | add tests").said == ""  # the chat's own agent
    assert world.engines[-1].sent[-1] == "add tests"
    assert "isn't working" in act(codoh, "to | codex | add tests").said


def test_a_message_for_one_in_a_discussion(tmp_path):
    world = steps_world(tmp_path)
    codoh, chat_id = world.codoh, world.chat()
    codoh.viewing = chat_id
    act(codoh, f"send | {TALK}")
    act(codoh, "to | GPT-6.2 | think about the cache")
    finish(world.engines[0], "Plan A.")
    assert "The user: (For GPT-6.2) think about the cache" in world.engines[1].sent[0]


def test_stop_by_voice_stops_a_discussion_and_a_failed_run(tmp_path):
    world = steps_world(tmp_path)
    codoh, chat_id = world.codoh, world.chat()
    codoh.viewing = chat_id
    act(codoh, f"send | {TALK}")
    act(codoh, "stop")
    assert world.engines[0].interrupted
    world.engines[0].on_event({"type": "done", "ok": True, "stopped": True})
    assert card(codoh, chat_id)["state"] == "stopped"
    (tmp_path / "2").mkdir()
    world, codoh, chat_id = running_run(tmp_path / "2", by_voice=True)
    world.engines[1].on_event({"type": "done", "ok": False, "error": "It broke."})
    assert card(codoh, chat_id)["state"] == "failed"
    act(codoh, "stop")
    assert card(codoh, chat_id)["state"] == "stopped"
    planned = world.chat()
    codoh.send(planned, GOAL)
    codoh.viewing = planned
    act(codoh, "stop")
    assert card(codoh, planned)["state"] == "cancelled"


# ----- away from the laptop -----


def test_away_after_five_minutes_or_locked():
    idle, locked = [0.0], [False]
    presence = away.Presence(idle=lambda: idle[0], locked=lambda: locked[0])
    assert not presence.away()
    idle[0] = 299.0
    assert not presence.away()
    idle[0] = 300.0
    assert presence.away()
    idle[0], locked[0] = 0.0, True
    assert presence.away()

    def broken():
        raise OSError("no desktop")

    assert not away.Presence(idle=broken, locked=lambda: False).away()


def test_idle_time_from_ticks_that_wrap():
    assert away.idle_from(1_000, 61_000) == 60.0
    assert away.idle_from(2**32 - 1_000, 4_000) == 5.0  # the tick count wrapped


def watched(tmp_path, gone):
    """A chat typed on the page, the user looking at it (or away): what's told where."""
    world = steps_world(tmp_path)
    codoh, chat_id = world.codoh, world.chat()
    said, phoned = [], []
    codoh.on_notice = lambda text, still=None, chat="": said.append(text)
    codoh.on_phone_notice = lambda chat, text, everyone=False: phoned.append((chat, text, everyone))
    codoh.page_open, codoh.viewing = True, chat_id
    codoh.window_open = lambda: True
    codoh.away = lambda: gone[0]
    return world, codoh, chat_id, said, phoned


def approval(engine):
    data = {"command": "npm test", "description": "Run the tests"}
    engine.on_event({"type": "tool", "id": "t1", "name": "Bash", "input": data})
    engine.on_event({"type": "approval", "id": "r1", "tool": "Bash", "input": data,
                     "tool_use_id": "t1"})  # fmt: skip


def test_while_there_nothing_goes_to_the_phone(tmp_path):
    world, codoh, chat_id, said, phoned = watched(tmp_path, [False])
    codoh.send(chat_id, "run the tests")
    approval(world.engines[0])
    assert said == [] and phoned == []  # the card shows it


def test_away_codoh_needs_go_to_every_phone_and_are_said(tmp_path):
    world, codoh, chat_id, said, phoned = watched(tmp_path, [True])
    codoh.send(chat_id, "run the tests")
    approval(world.engines[0])
    assert phoned == [(chat_id, "Codoh wants to run a command: Run the tests. Allow it?", True)]
    assert said == ["Codoh wants to run a command: Run the tests. Allow it?"]
    codoh.answer(chat_id, items(codoh, chat_id, "approval")[-1]["id"], "allow")
    finish(world.engines[0], "All tests pass.")
    assert phoned[-1] == (chat_id, "Codoh is done: All tests pass.", True)


def test_away_each_step_and_the_run_go_to_the_phone(tmp_path):
    gone = [True]
    world, codoh, chat_id, said, phoned = watched(tmp_path, gone)
    codoh.send(chat_id, GOAL)
    codoh.steps_action(chat_id, "run")
    finish(world.engines[0], "The plan.")
    assert phoned[-1] == (chat_id, "Step 1 of 3 is done (Opus 5.5). Now GPT-6.2 is checking.",
                          True)  # fmt: skip
    gone[0] = False  # back: a step done isn't told
    finish(world.engines[1], "Right.")
    assert len(phoned) == 1
    gone[0] = True
    world.engines[-1].on_event({"type": "done", "ok": False, "error": "It broke."})
    assert phoned[-1][1] == "Codoh stopped: It broke." and phoned[-1][2]


class Phones:
    def __init__(self, ids):
        self.ids = ids

    def list(self):
        return [{"id": i, "name": i} for i in self.ids]


class Push:
    def __init__(self, ids, subscribed):
        self.phones = Phones(ids)
        self.subscribed = subscribed
        self.sent = []

    def has(self, phone):
        return phone in self.subscribed

    def send(self, phone, message, urgency="normal"):
        self.sent.append((phone, message["body"], message["chat"]))
        return True


def test_away_notices_reach_every_phone_with_notifications():
    from codoh.phone.hub import CodohPhoneHub

    push = Push(["p1", "p2", "shortcut"], {"p1", "p2"})
    hub = CodohPhoneHub(phones=push.phones, push=push)
    hub.notify("c1", "Codoh is done.", away=True)
    assert push.sent == [("p1", "Codoh is done.", "c1"), ("p2", "Codoh is done.", "c1")]
    events = [e for e in hub.events(0, wait=0)["events"] if e["type"] == "codoh"]
    assert [e["for"] for e in events] == ["p1", "p2"]  # the app shows it, if it's open


# ----- Story 217: proactive Codoh alerts when user switches away from the app -----


def test_unfocused_window_triggers_proactive_codoh_notice_by_default(tmp_path):
    """Abdoh's window is open behind another app (focused=False): Codoh speaks up by default
    when it needs approval or finishes, without the user asking Abdoh to watch it."""
    world, codoh, chat_id, said, phoned = watched(tmp_path, [False])
    codoh.window_focused = lambda: False  # user switched to Chrome/VS Code
    codoh.send(chat_id, "run the tests")
    approval(world.engines[0])
    assert said == ["Codoh wants to run a command: Run the tests. Allow it?"]
    codoh.answer(chat_id, items(codoh, chat_id, "approval")[-1]["id"], "allow")
    finish(world.engines[0], "Done. Added the tests and all 12 pass.")
    assert said[-1] == "Codoh is done: Done. Added the tests and all 12 pass."
    assert phoned == []  # user is at the laptop, just in another app


def test_codoh_notify_off_stays_quiet_when_unfocused(tmp_path):
    world, codoh, chat_id, said, phoned = watched(tmp_path, [False])
    codoh.cfg.codoh_notify = False
    codoh.window_focused = lambda: False
    codoh.send(chat_id, "run the tests")
    finish(world.engines[0], "All tests pass.")
    assert said == []


def test_daemon_tracks_window_focus_for_codoh(tmp_path):
    from test_own_settings import daemon_with

    daemon, _ = daemon_with(tmp_path)
    daemon.handle_request("window_open", True)
    daemon.handle_request("window_focused", True)
    assert daemon._is_window_focused() is True
    daemon.handle_request("window_focused", False)
    assert daemon._is_window_focused() is False
    daemon.handle_request("window_focused", True)
    daemon._foreground_check = lambda: False  # OS says another app is foreground
    assert daemon._is_window_focused() is False


def test_a_phone_chat_is_said_on_the_computer_while_you_sit_at_it(tmp_path):
    gone = [False]
    world, codoh, chat_id, said, phoned = watched(tmp_path, gone)
    codoh.page_open = False  # Abdoh's window is in front, on another page
    codoh.window_focused = lambda: True
    codoh.send(chat_id, "run the tests", by_phone=True)
    approval(world.engines[0])
    assert phoned == [] and said == ["Codoh wants to run a command: Run the tests. Allow it?"]
    codoh.window_focused = lambda: False  # another app in front: the phone that sent it
    codoh.answer(chat_id, items(codoh, chat_id, "approval")[-1]["id"], "allow")
    finish(world.engines[0], "All tests pass.")
    assert phoned == [(chat_id, "Codoh is done: All tests pass.", False)]
    assert len(said) == 1


# ----- Story 245: a done notice is a summary, never a path or half a sentence -----


LONG_REPLY = (
    "Here is the updated full bug table based on the real data now in "
    "[dosoo.accdb](file:///C:/PCC/dosoo.accdb) (422 persons, 144 contacts, 375 addresses), "
    "followed by the list of fixes:\n\n| Bug | Fix |\n|---|---|\n| a | b |\n"
)


def test_a_long_reply_is_summed_up_by_ai_for_the_notice(tmp_path):
    world, codoh, chat_id, said, phoned = watched(tmp_path, [False])
    codoh.window_focused = lambda: False
    asked = []

    def ask_ai(prompt, seconds):
        asked.append(prompt)
        return "Summary: It rebuilt the bug table from the real database and listed the fixes."

    codoh.ask_ai = ask_ai
    codoh.send(chat_id, "update the bug table")
    finish(world.engines[0], LONG_REPLY)
    for thread in codoh._namers:
        thread.join(5)
    summary = [p for p in asked if "A coding agent just finished" in p]
    assert summary and "dosoo.accdb" in summary[0] and "update the bug table" in summary[0]
    assert said[-1] == (
        "Codoh is done: It rebuilt the bug table from the real database and listed the fixes."
    )


def test_without_ai_the_notice_is_whole_sentences_without_paths(tmp_path):
    world, codoh, chat_id, said, phoned = watched(tmp_path, [False])
    codoh.window_focused = lambda: False
    codoh.ask_ai = lambda prompt, seconds: (_ for _ in ()).throw(TimeoutError())
    codoh.send(chat_id, "update the bug table")
    finish(world.engines[0], LONG_REPLY)
    for thread in codoh._namers:
        thread.join(5)
    text = said[-1]
    assert text.startswith("Codoh is done: Here is the updated full bug table")
    assert "file:" not in text and "C:/PCC" not in text and "dosoo.accdb" in text
    assert text.endswith("followed by the list of fixes.") and "|" not in text


def test_spoken_text_keeps_file_names_and_drops_paths():
    from codoh.engine.voice import notice, spoken, wants_summary

    said = notice("done", "", text=(
        "Done. I changed `src/abdoh/codoh/voice.py` and C:\\codex\\abdoh\\tests\\test_x.py:42. "
        "See https://example.com/x for more."))  # fmt: skip
    assert said == ("Codoh is done: Done. I changed voice.py and test_x.py. See the link for more.")
    assert spoken("**Summary**\n\n- Added tests\n- Ran ./scripts/build.ps1") == (
        "Summary. Added tests. Ran build.ps1."
    )
    assert spoken("I fixed it in the src/abdoh/ui/web folder, and/or 1/2.") == (
        "I fixed it in the folder, and/or 1/2."
    )
    long = "word " * 200
    assert len(spoken(long)) < 500 and spoken(long).endswith(".")
    assert not wants_summary("Built.") and wants_summary(LONG_REPLY)
