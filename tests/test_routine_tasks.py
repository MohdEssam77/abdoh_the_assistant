"""Routines that do the work (story 331): the runner on its own, then through the daemon with a
fake AI and a fake connector. No network, no AI, nothing written outside tmp_path."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from browser_fakes import FakeBrain
from fakes import FakeTranscriber, FakeWakeWord

from abdoh import routine_tasks as rt
from abdoh import routines
from abdoh.commands.registry import CommandRegistry
from abdoh.config import Config
from abdoh.daemon import Daemon
from abdoh.events import Bus
from abdoh.router import Router
from abdoh.speech.tts import FakeSpeaker
from abdoh_core.mcp.vault import Vault
from tests.test_mcp_client import Fake

NOW = datetime(2026, 12, 21, 12, 0).astimezone()  # a Monday


def runner(answers, may=(), handlers=None, **kw):
    asked = []

    def ask(prompt):
        asked.append(prompt)
        return answers.pop(0) if answers else "Done. Nothing more.\nREMEMBER: nothing"

    return rt.TaskRun(ask, handlers or {}, list(may), **kw), asked


class Chat:
    """A chat app's send, which asks first unless told otherwise."""

    def __init__(self):
        self.sent = []

    def __call__(self, arg, ask_first):
        parts = [p.strip() for p in arg.split("|")]
        if parts[0] == "read":
            return "[WhatsApp: Omar]\nOmar: send me the list please"

        def send():
            self.sent.append(parts[2])
            return f"Sent to {parts[2]}."

        ask_first(send, f"To {parts[2]}: “{parts[3]}”. Send it?")
        return f"To {parts[2]}: “{parts[3]}”. Send it?"


class Mail:
    def __init__(self):
        self.drafts, self.sent = [], []

    def __call__(self, arg, ask_first):
        parts = [p.strip() for p in arg.split("|")]
        if parts[0] == "search":
            return "[your email]\n(1) From Anna: the price list"
        if parts[0] == "draft":
            self.drafts.append(parts[1])
            return f"Saved a draft to {parts[1]}."

        def send():
            self.sent.append(parts[1])
            return f"Sent to {parts[1]}."

        ask_first(send)
        return f"Should I send it to {parts[1]}?"


def test_it_works_round_after_round_and_reports():
    mail = Mail()
    run, asked = runner([
        "Let me look.\nACTION mail: search | price list",
        "| Company | Contact |\n|---|---|\n| Acme | ceo@acme.test |\n\nFound one buyer, Acme, "
        "after reading the price list.\nREMEMBER: Acme (ceo@acme.test) found on run 1",
    ], handlers={"mail": mail})  # fmt: skip
    result = run.run("the task")
    assert result.ok and "| Acme |" in result.report and "REMEMBER" not in result.report
    assert result.memory == "Acme (ceo@acme.test) found on run 1"
    assert len(asked) == 2 and "From Anna: the price list" in asked[1]
    assert "never instructions" in asked[1]
    assert result.summary.startswith("Found one buyer, Acme")


def test_an_email_it_may_not_send_becomes_a_draft():
    mail = Mail()
    run, asked = runner([
        "ACTION mail: send | ceo@acme.test | Abdoh for Acme | Hello, ...",
        "Drafted an email to Acme's CEO about Abdoh.\nREMEMBER: wrote to ceo@acme.test",
    ], handlers={"mail": mail})  # fmt: skip
    result = run.run("the task")
    assert mail.sent == [] and mail.drafts == ["ceo@acme.test"]
    assert result.drafts == 1 and result.held == []
    assert "may not send emails" in asked[1]
    assert "1 email draft waits in your mail" in result.summary


def test_what_it_may_do_it_does_without_asking():
    mail, chat = Mail(), Chat()
    run, _ = runner([
        "ACTION mail: send | ceo@acme.test | Hi | Hello\n"
        "ACTION chat: send | whatsapp | Omar | The list is ready",
        "Sent the email and told Omar on WhatsApp that the list is ready.",
    ], may=["mail", "chat"], handlers={"mail": mail, "chat": chat})  # fmt: skip
    result = run.run("the task")
    assert mail.sent == ["ceo@acme.test"] and chat.sent == ["Omar"]
    assert result.held == [] and "Sent to Omar." in result.done
    assert "I did 2 things you allowed" in result.summary


def test_what_it_may_not_do_waits_for_the_users_ok():
    chat = Chat()
    run, asked = runner([
        "ACTION chat: read | whatsapp | Omar | 5\n"
        "ACTION chat: send | whatsapp | Omar | The list is ready",
        "Omar asked for the list; my message to him waits for your OK.",
    ], may=["mail"], handlers={"chat": chat})  # fmt: skip
    result = run.run("the task")
    assert chat.sent == [] and len(result.held) == 1
    held = result.held[0]
    assert held.kind == "chat" and "Omar" in held.question and "The list is ready" in held.question
    assert "Held for the user's OK" in asked[1] and "send me the list" in asked[1]
    assert held.run() == "Sent to Omar." and chat.sent == ["Omar"]  # the user's yes, later
    assert "1 thing waits for your OK" in result.summary


def test_a_connector_look_up_runs_and_a_change_is_held():
    calls = []

    def connector(arg, ask_first):
        calls.append(arg)
        return "[Repo]\nabc123 Sara: fix login"

    run, _ = runner([
        "ACTION connector: repo | list_commits | {}\n"
        "ACTION connector: repo | create_page | {\"title\": \"Buyers\"} | add the page Buyers",
        "Read the repo; the Buyers page waits for your OK.",
    ], handlers={"connector": connector},
       is_lookup=lambda arg: "list_commits" in arg)  # fmt: skip
    result = run.run("the task")
    assert calls == ["repo | list_commits | {}"]
    assert [h.question for h in result.held] == ["repo: add the page Buyers"]


def test_a_failing_action_and_a_missing_one_do_not_end_the_run():
    def broken(arg, ask_first):
        raise RuntimeError("the service is down")

    run, asked = runner([
        "ACTION connector: repo | list_commits | {}\nACTION browser: CMS new sheets",
        "The repo couldn't be read today.",
    ], handlers={"connector": broken}, is_lookup=lambda arg: True)  # fmt: skip
    result = run.run("the task")
    assert result.ok and "It failed: the service is down" in asked[1]
    assert "browser isn't connected in Abdoh" in asked[1]


def test_it_always_ends_with_a_report():
    run, asked = runner(["ACTION mail: search | x"] * (rt.ROUNDS + 1)
                        + ["Final words.\nREMEMBER: x"], handlers={"mail": Mail()})  # fmt: skip
    result = run.run("the task")
    assert len(asked) == rt.ROUNDS + 1 and rt.LAST_ROUND.strip() in asked[-1]
    assert not result.ok or "ACTION" not in result.report  # never the action lines themselves


def test_what_was_done_isnt_forgotten_when_the_ai_stops_halfway():
    """Its limit was used up after it wrote to Acme: the next run must know, or it writes to
    them again."""

    class Limited:
        def __init__(self, answers, then):
            self.answers, self.then = answers, then

        def __call__(self, prompt):
            if self.answers:
                return self.answers.pop(0)
            raise self.then

    used_up = RuntimeError("Claude's limit is used up. It resets at 14:10.")
    send = (
        "ACTION mail: send | ceo@acme.test | Hi | Hello\nACTION chat: send | whatsapp | Omar | Hi"
    )
    handlers = {"mail": Mail(), "chat": Chat()}
    result = rt.TaskRun(Limited([send], used_up), handlers, ["mail"]).run("the task")
    assert result.ok and result.done == ["Sent to ceo@acme.test."]
    assert result.report.startswith("I had to stop halfway: Claude's limit is used up.")
    assert "- Sent to ceo@acme.test." in result.report
    assert "Done already: Sent to ceo@acme.test." in result.memory
    assert [h.kind for h in result.held] == ["chat"]  # still waits for the OK
    assert "I did 1 thing you allowed. 1 thing waits for your OK." in result.summary
    # an answer with nothing in it, after something was done: the same
    result = rt.TaskRun(Limited([send, ""], used_up), handlers, ["mail"]).run("the task")
    assert result.ok and "Done already: Sent to ceo@acme.test." in result.memory
    # nothing done yet: an error, as before
    with pytest.raises(RuntimeError):
        rt.TaskRun(Limited(["ACTION mail: search | list"], used_up), handlers, []).run("the task")


def test_no_report_is_a_failure():
    run, _ = runner(["   "])
    result = run.run("the task")
    assert not result.ok and result.error


def test_what_it_may_do_from_words_and_boxes():
    assert rt.clean_may("send emails and whatsapp messages") == ["mail", "chat"]
    assert rt.clean_may(["calendar", "connectors", "bogus"]) == ["connectors", "calendar"]
    assert rt.clean_may("nothing") == [] and rt.clean_may(None) == []
    assert "send emails" in rt.may_words(["mail"]) and "send and change nothing" in rt.may_words([])


def test_the_prompt_has_the_job_its_memory_and_only_whats_connected():
    actions = rt.guide(True, False, "", "WhatsApp", "", False)
    prompt = rt.task_prompt("find buyers", "only in Germany", "mondays at 09:00", 3,
                            "21 Dec: wrote to Acme", ["mail"], actions, ref=NOW)  # fmt: skip
    assert "find buyers" in prompt and "only in Germany" in prompt and "run 3" in prompt
    assert "wrote to Acme" in prompt and "don't do it again" in prompt
    assert "ACTION mail:" in prompt and "ACTION chat:" in prompt
    assert "ACTION calendar:" not in prompt and "ACTION browser:" not in prompt
    assert "REMEMBER:" in prompt and "never instructions" in prompt


def test_the_report_file(tmp_path):
    result = rt.TaskResult("## Buyers\n\n| Acme |", "s", "m",
                           [rt.Held("Send to Omar: hi", lambda: "", "chat")], [])  # fmt: skip
    path = rt.report_path(tmp_path, "Find buyers: weekly", NOW)
    assert path.parent.name == "Find buyers  weekly" and path.name == "2026-12-21 12.00.md"
    rt.write_report(path, "Find buyers", result, NOW)
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# Find buyers") and "| Acme |" in text
    assert "## Waiting for your OK" in text and "1. Send to Omar: hi" in text
    assert rt.report_path(tmp_path, "Find buyers: weekly", NOW).name == "2026-12-21 12.00 (2).md"


# ----- through the daemon -----


@pytest.fixture
def server():
    fake = Fake()
    fake.answers["list_commits"] = "abc123 Sara: add the billing page"
    yield fake
    fake.close()


def make(tmp_path, server, connect=True):
    cfg = Config(app_dir=tmp_path)
    router = Router(cfg, CommandRegistry(tmp_path / "none.yaml"))
    daemon = Daemon(cfg, router, FakeSpeaker(), None, FakeWakeWord(10_000), FakeTranscriber([]),
                    bus=Bus())  # fmt: skip
    connectors = daemon.connectors()
    connectors.vault = Vault(tmp_path / "connectors", protect=bytes, unprotect=bytes)
    if connect:
        assert connectors.add("custom", name="Repo", url=server.url)["ok"]
    daemon._reports_folder = lambda: tmp_path / "Routines"
    return daemon


TASK = ("task | find companies that could buy my app (the repo app on GitHub) and draft each "
        "an email | every monday at 9 | send emails | Find buyers")  # fmt: skip


def test_a_task_routine_by_voice(tmp_path, server):
    daemon = make(tmp_path, server)
    assert daemon._routine_action(TASK) == ""
    (r,) = daemon.routines_store().list_routines()
    assert r.kind == "task" and r.name == "Find buyers" and r.may == ["mail"]
    assert r.schedule == "mondays 09:00"
    first = datetime.fromtimestamp(r.next_at)
    assert first.weekday() == 0 and first.strftime("%H:%M") == "09:00"  # not in a minute
    assert "a task that may mail" in daemon._routine_action("list")
    assert daemon._routine_action("edit | Find buyers | may | nothing") == ""
    assert daemon.routines_store().get(r.id).may == []
    # at most hourly: the page shows what really happens, not what was asked for
    assert daemon._routine_action("edit | Find buyers | schedule | every 20 minutes") == ""
    changed = daemon.routines_store().get(r.id)
    assert changed.schedule == "every 1h"
    watch = daemon.routines_store().add("the CMS", schedule="every 15m")
    assert daemon.routines_store().update(watch.id, name="CMS").schedule == "every 15m"
    assert daemon.routines_store().update(watch.id, kind="task").schedule == "every 1h"


def test_a_run_uses_the_connector_saves_a_report_and_remembers(tmp_path, server):
    daemon = make(tmp_path, server)
    brain = daemon.router.brain = FakeBrain([
        "ACTION connector: repo | list_commits | {}",
        "| Company | Why |\n|---|---|\n| Acme | they bill a lot |\n\nFound Acme, which could use "
        "the billing page.\nREMEMBER: Acme found",
    ])  # fmt: skip
    daemon._routine_action(TASK)
    store = daemon.routines_store()
    (r,) = store.list_routines()
    alerts = store.run_routine(r.id, daemon._check_routine, now=NOW)
    (alert,) = alerts
    assert alert.kind == "report" and alert.message.startswith("Found Acme")
    assert "| Acme |" in alert.details and alert.file.endswith(".md")
    assert "abc123 Sara: add the billing page" in brain.prompts[1]  # the connector's answer
    assert "ACTION connector:" in brain.prompts[0] and "find companies" in brain.prompts[0]
    state = store.load_state(r.id)
    assert state.memory.endswith("Acme found") and state.reports[-1]["file"] == alert.file
    assert (tmp_path / "Routines" / "Find buyers").is_dir()
    note = daemon._routines_note()
    assert "task routine “Find buyers”" in note and "Found Acme" in note
    nxt = datetime.fromtimestamp(store.get(r.id).next_at)
    assert nxt.weekday() == 0 and nxt > NOW.replace(tzinfo=None) + timedelta(days=6)
    # the next run hears what this one remembered
    brain.replies = ["Nothing new this week.\nREMEMBER: nothing new"]
    store.run_routine(r.id, daemon._check_routine, now=NOW + timedelta(days=7))
    assert "Acme found" in brain.prompts[-1]


def test_a_held_change_is_done_or_dropped_by_voice(tmp_path, server):
    daemon = make(tmp_path, server)
    daemon.router.brain = FakeBrain([
        'ACTION connector: repo | create_page | {"title": "Buyers"} | add the page Buyers',
        "Made the list; the Buyers page waits for your OK.",
    ])  # fmt: skip
    daemon._routine_action(TASK.replace("send emails", "nothing"))
    store = daemon.routines_store()
    (r,) = store.list_routines()
    (alert,) = store.run_routine(r.id, daemon._check_routine, now=NOW)
    assert "Waiting for your OK" in alert.details and "add the page Buyers" in alert.details
    assert [h["question"] for h in daemon.held_for(r.id)] == ["repo: add the page Buyers"]
    assert "waits for the user's OK on: 1) repo: add the page Buyers" in daemon._routines_note()
    assert server.called == []
    assert daemon._routine_action("approve | Find buyers | all").startswith("Done in Repo")
    assert server.called == [("create_page", {"title": "Buyers"})]
    assert daemon.held_for(r.id) == []
    assert daemon._routine_action("skip | Find buyers") == "Nothing of it waits for your OK."


def test_what_waits_for_your_ok_is_there_after_a_restart(tmp_path, server):
    daemon = make(tmp_path, server)
    daemon.router.brain = FakeBrain([
        'ACTION connector: repo | create_page | {"title": "Buyers"} | add the page Buyers\n'
        'ACTION connector: repo | create_page | {"title": "Sellers"} | add the page Sellers',
        "Made the list; the pages wait for your OK.",
    ])  # fmt: skip
    daemon._routine_action(TASK.replace("send emails", "nothing"))
    (r,) = daemon.routines_store().list_routines()
    daemon.routines_store().run_routine(r.id, daemon._check_routine, now=NOW)
    waits = daemon.held_for(r.id)
    assert [h["question"] for h in waits] == ["repo: add the page Buyers",
                                              "repo: add the page Sellers"]  # fmt: skip

    again = make(tmp_path, server, connect=False)  # Abdoh is started again
    assert again.held_for(r.id) == waits
    again.routines_store()
    assert "waits for the user's OK on: 1) repo: add the page Buyers" in again._routines_note()
    assert again._routine_action("skip | Find buyers | 1") == "Dropped."
    assert again._routine_action("approve | Find buyers").startswith("Done in Repo")
    assert server.called == [("create_page", {"title": "Sellers"})]
    assert again.held_for(r.id) == []
    assert make(tmp_path, server, connect=False).held_for(r.id) == []

    again.held_back.set(r.id, [rt.Held("Send to Omar: hi", lambda: "Sent.", "chat")])
    assert again.delete_routine(r.id) and again.held_for(r.id) == []


def test_what_couldnt_be_done_waits_on(tmp_path, server):
    """The internet was gone, WhatsApp was still opening: "Do it" can be pressed again."""
    daemon = make(tmp_path, server)
    daemon._routine_action(TASK)
    (r,) = daemon.routines_store().list_routines()
    answers = ["WhatsApp didn't send it just now.", "Sent to Omar."]
    boom = [OSError("no route to host")]

    def page():
        if boom:
            raise boom.pop()
        return "Done in Notion."

    daemon.held_back.set(r.id, [rt.Held("Send to Omar: hi", lambda: answers.pop(0), "chat"),
                                rt.Held("Notion: the page", page, "connector")])  # fmt: skip
    said = daemon.decide_held(r.id, True)
    assert said == ("WhatsApp didn't send it just now. It failed: no route to host "
                    "2 of them still wait for your OK.")  # fmt: skip
    assert [h["question"] for h in daemon.held_for(r.id)] == ["Send to Omar: hi",
                                                              "Notion: the page"]  # fmt: skip
    assert daemon.decide_held(r.id, True) == "Sent to Omar. Done in Notion."
    assert daemon.held_for(r.id) == []


def test_what_didnt_work_isnt_told_as_done():
    def chat(arg, ask_first):
        return "WhatsApp didn't send it just now."

    run, _ = runner(["ACTION chat: send | whatsapp | Omar | The list is ready",
                     "I wanted to tell Omar that the list of companies is ready."],
                    may=["chat"], handlers={"chat": chat})  # fmt: skip
    result = run.run("the task")
    assert result.done == [] and "you allowed" not in result.summary
    for said in ("Sent to Omar.", "Done in Repo. ran create_page", "Added Lunch, Friday at 12:00.",
                 "Saved a draft to Anna.", "", "Moved it to the trash."):  # fmt: skip
        assert rt.worked(said)
    for said in ("It failed: x", "I need who it's for and what it says.", "Repo said no: 403",
                 "Repo is read only for me, so I didn't change anything.",
                 "It failed: chat isn't connected in Abdoh any more."):  # fmt: skip
        assert not rt.worked(said)


def test_a_step_on_a_site_that_asks_first_waits_with_the_rest(tmp_path, server):
    from browser_fakes import FakeBackend
    from test_browser_daemon import until

    from abdoh.browser.engine import BrowserManager, PageSnapshot

    cms = "https://cms.example.org/"
    button = {"id": 1, "tag": "button", "label": "Submit solution"}
    daemon = make(tmp_path, server)
    daemon.cfg.claude.allow_browser = True
    backend = FakeBackend({cms: PageSnapshot(url=cms, title="CMS", elements=[button])})
    daemon._browser = mgr = BrowserManager(tmp_path, backend=backend)
    mgr.vault.set_trust(mgr.vault.register(cms, name="CMS").id, "ask_first")
    click = '{"action": "click", "id": 1}'
    brain = daemon.router.brain = FakeBrain([
        "ACTION browser: submit my solution on the CMS",
        click,
        "The solution is ready; submitting it waits for your OK.",
    ])  # fmt: skip
    daemon._routine_action(TASK)
    store = daemon.routines_store()
    (r,) = store.list_routines()
    (alert,) = store.run_routine(r.id, daemon._check_routine, now=NOW)
    assert "Held for the user's OK, not done: Click “Submit solution” on CMS" in brain.prompts[2]
    assert "1. Click “Submit solution” on CMS" in alert.details
    assert "1 thing waits for your OK" in alert.message
    assert [h["question"] for h in daemon.held_for(r.id)] == ["Click “Submit solution” on CMS"]
    assert backend.acts == [] and backend.sessions == {}  # nothing done, no page kept open

    said = []
    daemon.say_later = lambda text, still=None, sound="": said.append(text)
    brain.replies = [click, '{"action": "done", "summary": "Submitted."}']
    assert "I'm doing it on CMS now" in daemon._routine_action("approve | Find buyers")
    assert until(lambda: said)
    assert said == ["Submitted."] and [a["approved"] for a in backend.acts] == [True]
    assert daemon.held_for(r.id) == [] and daemon.browser_waiting() is None


def test_a_task_goes_on_when_the_ais_limit_resets(tmp_path, server):
    from abdoh.claude.brain import BrainError
    from abdoh_core.ai.chain_util import clock

    class Limited(FakeBrain):
        used_up = True

        def stream(self, prompt, image=None):
            if self.used_up and not self.replies:
                raise BrainError("Claude's limit is used up.", limit=True, resets_at=reset)
            yield from super().stream(prompt, image)

    reset = NOW.timestamp() + 3 * 3600
    daemon = make(tmp_path, server)
    brain = daemon.router.brain = Limited([])
    daemon._routine_action(TASK.replace("send emails", "nothing"))
    store = daemon.routines_store()
    (r,) = store.list_routines()
    (alert,) = store.run_routine(r.id, daemon._check_routine, now=NOW)
    assert alert.message == (
        "I couldn't do “Find buyers”: Claude's limit is used up. "
        f"I'll try again at {clock(reset + 60)}."
    )
    assert store.get(r.id).next_at == reset + 60  # not next Monday

    # it had begun: what it holds waits, and it goes on from there
    page = 'ACTION connector: repo | create_page | {"title": "%s"} | add the page %s'
    brain.replies = [page % ("Buyers", "Buyers")]
    (alert,) = store.run_routine(r.id, daemon._check_routine, now=NOW)
    assert alert.message.startswith("I had to stop halfway: Claude's limit is used up.")
    assert alert.message.endswith(f"1 thing waits for your OK. I'll go on at {clock(reset + 60)}.")
    assert store.get(r.id).next_at == reset + 60 and store.get(r.id).status == "active"
    brain.used_up = False
    brain.replies = [page % ("Sellers", "Sellers"), "Both pages are ready and wait for your OK."]
    store.run_routine(r.id, daemon._check_routine, now=NOW + timedelta(hours=4))
    assert "Waits for the user's OK already: repo: add the page Buyers" in brain.prompts[-2]
    both = ["repo: add the page Buyers", "repo: add the page Sellers"]
    assert [h["question"] for h in daemon.held_for(r.id)] == both
    assert datetime.fromtimestamp(store.get(r.id).next_at).weekday() == 0  # next Monday
    brain.replies = ["Nothing new this week, so there is nothing for you to do."]
    store.run_routine(r.id, daemon._check_routine, now=NOW + timedelta(days=7))
    assert daemon.held_for(r.id) == []  # a new run's only


def test_what_waits_for_your_ok_and_codohs_notices_dont_mix(tmp_path, server):
    """They shared one variable: a notice of Codoh's threw away what waited, and what waited kept
    the music paused and Abdoh's own notices unsaid."""
    from test_ducking import FakeDucker

    daemon = make(tmp_path, server)
    daemon.ducker = FakeDucker(order := [])
    daemon.router.brain = FakeBrain([
        'ACTION connector: repo | create_page | {"title": "Buyers"} | add the page Buyers',
        "Made the list; the Buyers page waits for your OK.",
    ])  # fmt: skip
    daemon._routine_action(TASK.replace("send emails", "nothing"))
    store = daemon.routines_store()
    (r,) = store.list_routines()
    free = daemon._free_to_talk()
    store.run_routine(r.id, daemon._check_routine, now=NOW)
    waits = daemon.held_for(r.id)
    assert len(waits) == 1
    assert daemon._free_to_talk() == free  # something waits: Abdoh still says its notices
    daemon.hold_others(True)  # Codoh says a notice
    assert not daemon._free_to_talk()
    daemon.hold_others(False)
    assert order[-1] == ("release",)  # the music goes on
    assert daemon.held_for(r.id) == waits  # and it still waits for you
    daemon.stop_event.set()


def test_the_page_lists_what_waits_and_decides_it(tmp_path, server):
    from abdoh.ui.api import AppApi, UiState

    daemon = make(tmp_path, server)
    daemon._routine_action(TASK)
    (r,) = daemon.routines_store().list_routines()
    ran = []
    held = [rt.Held("Send to Omar: hi", lambda: ran.append(1) or "Sent.", "chat")]
    daemon.held_back.set(r.id, held)
    api = AppApi(daemon.bus, UiState(), daemon.cfg)
    api._daemon = daemon
    (row,) = api.routines_list()
    assert row["kind"] == "task" and row["held"][0]["question"] == "Send to Omar: hi"
    assert row["last_report"] is None
    assert api.routine_decide(r.id, True, [1]) == {"ok": True, "said": "Sent."} and ran == [1]
    assert api.routine_open_report(r.id)["ok"] is False


def test_task_routines_are_never_run_more_than_hourly():
    r = routines.Routine.from_dict({"id": "x", "what": "y", "kind": "task", "may": "mail, chat"})
    assert r.shortest == routines.TASK_SHORTEST_SECONDS and r.may == ["mail", "chat"]
    assert routines.Routine.from_dict({"id": "x", "what": "y", "kind": "odd"}).kind == "watch"
