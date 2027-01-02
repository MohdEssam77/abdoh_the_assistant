"""How Abdoh uses its browser and its routines (ABDOH_EPIC_16.md): the ACTIONs, a task in the
background waiting for the user's OK, a routine's check, and signing in again."""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
import yaml
from browser_fakes import FakeBackend, FakeBrain
from fakes import FakeTranscriber, FakeWakeWord

from abdoh.browser.engine import BrowserManager, PageSnapshot
from abdoh.commands.registry import CommandRegistry
from abdoh.config import Config
from abdoh.daemon import Daemon
from abdoh.events import Bus
from abdoh.router import Router
from abdoh.routines import RoutineCheckResult
from abdoh.speech.tts import FakeSpeaker

CMS = "https://cms.sic.saarland/"
ML = "https://cms.sic.saarland/ml26"
NOW = datetime(2026, 5, 10, 12, 0).astimezone()


def until(test, seconds: float = 5.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if test():
            return True
        time.sleep(0.01)
    return False


def make(tmp_path, pages=None, allow=True):
    cfg = Config(app_dir=tmp_path)
    cfg.claude.allow_browser = allow
    router = Router(cfg, CommandRegistry(tmp_path / "none.yaml"))
    bus = Bus()
    daemon = Daemon(cfg, router, FakeSpeaker(), None, FakeWakeWord(10_000), FakeTranscriber([]),
                    bus=bus)  # fmt: skip
    backend = FakeBackend(pages)
    daemon._browser = BrowserManager(tmp_path, backend=backend,
                                     on_window_closed=daemon._browser_window_closed,
                                     on_change=bus.emit)  # fmt: skip
    events, said, done = [], [], []
    bus.listen(lambda kind, value: events.append((kind, value)))
    daemon.say_later = lambda text, still=None, sound="": said.append(text)
    daemon._job_done = lambda job, answer, failed: done.append((answer, failed))
    site = daemon._browser.vault.register(CMS, name="CMS")
    return daemon, backend, site, events, said, done


def test_open_your_browser_opens_the_site_and_turns_it_on(tmp_path):
    daemon, backend, site, *_ = make(tmp_path, allow=False)
    assert daemon._browser_action("open | the cms") == ""
    assert backend.opened[-1][1] == CMS
    assert daemon.cfg.claude.allow_browser
    saved = yaml.safe_load((tmp_path / "config.yaml").read_text("utf-8"))
    assert saved["claude"]["allow_browser"] is True


def test_a_task_runs_in_the_background_and_waits_for_the_ok(tmp_path):
    submit = {"id": 1, "tag": "button", "label": "Submit solution"}
    pages = {ML: PageSnapshot(url=ML, title="ML26", text="Sheet 3", elements=[submit])}
    daemon, backend, site, events, said, done = make(tmp_path, pages)
    daemon._browser.vault.set_trust(site.id, "ask_first")
    goto = json.dumps({"action": "goto", "url": ML})
    daemon.router.brain = FakeBrain([goto, '{"action": "click", "id": 1}'])
    assert daemon._browser_action("submit my ML solution on the CMS") == ""
    assert until(lambda: daemon.browser_waiting() is not None)
    assert daemon.browser_waiting()["summary"].startswith("click “Submit solution”")
    assert any(kind == "browser_approval" and value for kind, value in events)
    assert until(lambda: said)  # said right after it waits
    assert "I need your OK" in said[-1] and "Waiting for your OK" in str(daemon.jobs.items())
    assert "waits for the user's OK" in daemon._routines_note()
    assert backend.acts == []
    daemon.router.brain.replies = ['{"action": "done", "summary": "Submitted."}']
    assert daemon._browser_action("yes") == ""
    assert until(lambda: done)
    assert done == [("Submitted.", False)]
    assert backend.acts[0]["approved"] is True and daemon.browser_waiting() is None


def test_a_stopped_task_asks_nothing_any_more(tmp_path):
    submit = {"id": 1, "tag": "button", "label": "Submit solution"}
    pages = {CMS: PageSnapshot(url=CMS, title="CMS", elements=[submit])}
    daemon, backend, site, events, said, done = make(tmp_path, pages)
    daemon._browser.vault.set_trust(site.id, "ask_first")
    click = '{"action": "click", "id": 1}'
    daemon.router.brain = FakeBrain([click])
    daemon._browser_action("submit my ML solution on the CMS")
    assert until(lambda: daemon.browser_waiting() is not None)
    assert "Stopped" in daemon.stop_jobs("ML solution")
    assert daemon.browser_waiting() is None
    assert [value for kind, value in events if kind == "browser_approval"][-1] is None
    assert backend.sessions == {} and "Nothing" in daemon._browser_action("yes")
    assert backend.acts == []

    # another task's question takes the place of the first one's, whose job ends
    daemon.router.brain = FakeBrain([click, click])
    daemon._browser_action("submit my ML solution on the CMS")
    assert until(lambda: daemon.browser_waiting() is not None)
    first = daemon.browser_waiting()
    daemon._browser_action("submit my algebra solution on the CMS")
    assert until(lambda: len(said) == 3 and len(daemon.jobs.running()) == 1)
    assert [j.title for j in daemon.jobs.running()] == ["submit my algebra solution on the CMS"]
    assert daemon.browser_waiting() == first  # the same button, for the other task
    assert len(backend.sessions) == 1


def test_no_task_while_the_browser_is_off(tmp_path):
    daemon, *_ = make(tmp_path, allow=False)
    daemon.router.brain = FakeBrain([])
    assert "browser is off" in daemon._browser_action("what's due on the CMS")
    assert "Nothing" in daemon._browser_action("yes")


def test_routines_by_voice(tmp_path):
    daemon, _, site, *_ = make(tmp_path)
    assert (
        daemon._routine_action("add | keep checking my CMS courses for deadlines | every 3h") == ""
    )
    r = daemon.routines_store().list_routines()[0]
    assert r.sources == [f"browser:{site.id}"] and r.schedule == "every 3h"
    assert "don't know the site nope" in daemon._routine_action("add | x | every 2h | browser:nope")
    assert "CMS courses" in daemon._routine_action("list")
    assert daemon._routine_action("pause | the cms one") == ""
    assert daemon.routines_store().get(r.id).status == "paused"
    assert daemon._routine_action("stop | cms") == ""
    assert daemon.routines_store().list_routines() == []


def test_a_site_routine_asks_the_ai_only_when_the_page_changed(tmp_path):
    daemon, backend, site, *_ = make(tmp_path, {CMS: PageSnapshot(url=CMS, text="Sheet 1")})
    brain = daemon.router.brain = FakeBrain([
        '{"items": [{"course": "ML", "title": "Sheet 1", "due_at": "2026-05-20T23:59"}]}',
        '{"items": [{"course": "ML", "title": "Sheet 1", "due_at": "2026-05-20T23:59"}, '
        '{"course": "ML", "title": "Sheet 2", "due_at": "2026-05-27T23:59"}]}',
    ])  # fmt: skip
    store = daemon.routines_store()
    r = store.add("CMS deadlines", sources=[f"browser:{site.id}"])
    assert store.run_routine(r.id, daemon._check_routine, now=NOW) == []  # learned
    assert len(brain.prompts) == 1 and "<untrusted_page_content" in brain.prompts[0]
    assert store.run_routine(r.id, daemon._check_routine, now=NOW + timedelta(hours=2)) == []
    assert len(brain.prompts) == 1  # the same page: no AI
    backend.pages[CMS] = PageSnapshot(url=CMS, text="Sheet 1\nSheet 2")
    alerts = store.run_routine(r.id, daemon._check_routine, now=NOW + timedelta(hours=4))
    assert [a.title for a in alerts] == ["New: ML: Sheet 2"] and len(brain.prompts) == 2
    assert "- ML: Sheet 1" in brain.prompts[1]  # it knows what it knows


def test_looking_for_a_sites_pages_again_only_reads(tmp_path):
    """A check whose pages can't be read any more has the AI find them again: never more than
    reading, also on a site set to ask first."""
    button = {"id": 1, "tag": "button", "label": "Submit solution"}
    daemon, backend, site, *_ = make(tmp_path, {CMS: PageSnapshot(url=CMS, error="Not found")})
    daemon._browser.vault.set_trust(site.id, "ask_first")
    store = daemon.routines_store()
    r = store.add("submit what's due", sources=[f"browser:{site.id}"])
    store.run_routine(r.id, daemon._check_routine, now=NOW)
    backend.pages[CMS] = PageSnapshot(url=CMS, error="Not found", elements=[button])
    brain = daemon.router.brain = FakeBrain(['{"action": "click", "id": 1}'])
    store.run_routine(r.id, daemon._check_routine, now=NOW + timedelta(hours=2))
    assert "Not allowed" in brain.prompts[1]  # refused, not asked about
    assert backend.acts == [] and backend.sessions == {} and daemon.browser_waiting() is None
    assert not daemon._browser.status()["busy"]


def test_signing_in_and_closing_the_window_wakes_the_routine(tmp_path):
    walled = PageSnapshot(url="https://idp.example/", login_wall="needs_login")
    daemon, backend, site, *_ = make(tmp_path, {CMS: walled})
    store = daemon.routines_store()
    r = store.add("CMS deadlines", sources=[f"browser:{site.id}"])
    store.run_routine(r.id, daemon._check_routine, now=NOW)
    assert store.get(r.id).status == "needs_login"
    daemon.open_browser(CMS)  # Sign in again
    assert store.run_routine(r.id, lambda *_: RoutineCheckResult(deferred=True), now=NOW) == []
    backend.pages[CMS] = PageSnapshot(url=CMS, text="Your courses")  # signed in
    backend.user_closes_window(daemon._browser.vault.profile_dir(site.profile))
    assert until(lambda: store.get(r.id).status == "active")
    assert store.due_routines(time.time() + 10)
    assert len(store.list_routines()) == 1  # it had one: no second


def test_a_site_you_sign_in_to_is_watched_until_you_say_stop(tmp_path):
    walled = PageSnapshot(url="https://idp.example/", login_wall="needs_login")
    daemon, backend, site, events, said, _ = make(tmp_path, {CMS: walled})
    store, vault = daemon.routines_store(), daemon._browser.vault

    def open_and_close():
        before = sum(kind == "routines" for kind, _ in events)
        daemon.open_browser(CMS)
        backend.user_closes_window(vault.profile_dir(site.profile))
        assert until(lambda: sum(kind == "routines" for kind, _ in events) > before)

    open_and_close()  # closed without signing in
    assert store.list_routines() == [] and said == []
    backend.pages[CMS] = PageSnapshot(url=CMS, text="Your courses")
    open_and_close()  # signed in
    [r] = store.list_routines()
    assert r.name == "Watch CMS" and r.sources == [f"browser:{site.id}"]
    assert "keep an eye on CMS" in said[-1] and vault.get(site.id).watch == "on"
    open_and_close()
    assert len(store.list_routines()) == 1 and len(said) == 1  # once
    assert daemon._routine_action("stop | watching CMS") == ""
    assert store.list_routines() == [] and vault.get(site.id).watch == "off"
    open_and_close()
    assert store.list_routines() == []  # stopped for good


def test_a_site_found_by_searching_and_signed_in_to_is_watched_too(tmp_path):
    moodle = "https://moodle.uni-saarland.de/my/"
    daemon, backend, _, events, said, _ = make(tmp_path, {moodle: PageSnapshot(url=moodle)})
    daemon.open_browser("")  # an empty window: they search for it there
    tab = [("nav", "https://www.bing.com/search?q=moodle+uds"),
           ("nav", "https://moodle.uni-saarland.de/login/index.php"),
           ("post", "https://moodle.uni-saarland.de/login/index.php"),
           ("nav", moodle)]  # fmt: skip
    backend.user_closes_window(daemon._browser.vault.profile_dir("general"), [tab])
    assert until(lambda: any(kind == "routines" for kind, _ in events))
    [r] = daemon.routines_store().list_routines()
    assert r.name == "Watch Moodle" and "keep an eye on Moodle" in said[-1]


def test_renaming_a_site_renames_its_watch(tmp_path):
    daemon, _, site, *_ = make(tmp_path)
    store = daemon.routines_store()
    daemon._watch_site(site)
    old = store.add("Anything new on cms.sic.saarland: new posts", name="Watch cms.sic.saarland",
                    sources=[f"browser:{site.id}"])  # fmt: skip
    mine = store.add("ML deadlines", sources=[f"browser:{site.id}"])
    assert daemon._browser_action("rename | the cms | Uni CMS") == ""
    assert daemon._browser.vault.get(site.id).name == "Uni CMS"
    names = {r.id: r.name for r in store.list_routines()}
    assert names[old.id] == "Watch Uni CMS" and names[mine.id] == "ML deadlines"
    assert store.get(old.id).what.startswith("Anything new on Uni CMS:")
    assert "Give the site a name" in daemon.rename_site(site.id, " ")["error"]


def test_the_site_settings_by_voice(tmp_path):
    daemon, _, site, events, *_ = make(tmp_path)
    vault = daemon._browser.vault
    assert daemon._browser_action("trust | CMS | ask first") == ""
    assert vault.get(site.id).trust == "ask_first"
    assert daemon._browser_action("trust | the cms | Read-only") == ""
    assert vault.get(site.id).trust == "read_only"
    assert "read only, ask first, full access or blocked" in daemon._browser_action(
        "trust | cms | maybe"
    )
    assert ("browser_sites", None) in events  # the Browser page shows it at once
    r = daemon.routines_store().add("CMS deadlines", sources=[f"browser:{site.id}"])
    assert daemon._browser_action("remove | cms") == ""
    assert vault.list_sites() == [] and daemon.routines_store().get(r.id).status == "paused"


def test_a_download_is_told_where_it_really_is(tmp_path):
    from abdoh.browser.engine import user_downloads

    daemon, backend, site, _, _, done = make(tmp_path)
    backend.files[(CMS, 1)] = "Exercise_Sheet_01.pdf"
    backend.pages[CMS] = PageSnapshot(url=CMS, elements=[{"id": 1, "tag": "a", "label": "Sheet 1"}])
    daemon.router.brain = FakeBrain(['{"action": "download", "id": 1}',
                                     '{"action": "done", "summary": "Got it."}'])  # fmt: skip
    daemon._browser_action("download the first sheet from the CMS")
    assert until(lambda: done)
    assert done == [("Got it. Saved in your Downloads folder: Exercise_Sheet_01.pdf.", False)]
    assert daemon._browser.downloads_dir == user_downloads()


def test_after_a_task_abdoh_says_the_answer_once(tmp_path):
    daemon, backend, site, _, said, done = make(tmp_path)
    backend.files[(CMS, 1)] = "Exercise_Set_1.pdf"
    backend.pages[CMS] = PageSnapshot(url=CMS, elements=[{"id": 1, "tag": "a", "label": "Sheet 1"}])
    finished = json.dumps({"action": "done", "summary": "Saved Exercise_Set_1.pdf."})
    daemon.router.brain = FakeBrain(['{"action": "download", "id": 1}', finished])
    daemon._browser_action("On cms.sic.saarland, open the course and download the first sheet")
    assert until(lambda: done)
    assert done == [("Saved Exercise_Set_1.pdf.", False)]  # the file named once
    job = daemon.jobs.add("On cms.sic.saarland, open the course and download the first sheet")
    job.named = job.answer_only = True
    Daemon._job_done(daemon, job, "Saved Exercise_Set_1.pdf.", False)
    assert said[-1] == "Saved Exercise_Set_1.pdf."  # not "Done with On cms.sic.saarland, ..."


def test_a_watched_site_that_signs_you_out_is_read_often_enough(tmp_path):
    daemon, backend, site, *_ = make(tmp_path, {CMS: PageSnapshot(url=CMS, text="Inbox")})
    vault = daemon._browser.vault
    store = daemon.routines_store()
    store.add("Anything new", sources=[f"browser:{site.id}"])
    vault.set_login_status(site.id, "ok")
    now = time.time()
    daemon._keep_sites_signed_in(now + 3600)
    assert backend.visits == []  # it never signed anyone out: nothing to do
    vault._sites[site.id].keep_alive = 10
    daemon._keep_sites_signed_in(now + 5 * 60)
    assert backend.visits == []  # read 5 minutes ago
    daemon._keep_sites_signed_in(now + 11 * 60)
    assert until(lambda: backend.visits == [CMS])
    daemon._keep_alive_thread.join(5)
    assert vault.get(site.id).last_ok >= now  # read signed in: the next one in 10 minutes
    for r in store.list_routines():  # not watched any more: not kept awake either
        store.delete(r.id)
    daemon._keep_sites_signed_in(now + 3600)
    assert backend.visits == [CMS]


def test_the_ai_only_points_at_what_opens_the_sign_in(tmp_path):
    daemon, backend, site, *_ = make(tmp_path)
    elements = [{"id": 1, "tag": "a", "label": "Course list"},
                {"id": 4, "tag": "button", "label": "Konto"},
                {"id": 5, "tag": "input", "input_type": "password", "label": ""}]  # fmt: skip
    snap = PageSnapshot(url=CMS, title="Courses", elements=elements, sign_in=True)
    asked = []

    def answers(said):  # a small question to the cheapest model, never the whole conversation
        daemon.ask_quick = lambda prompt, seconds: asked.append(prompt) or said

    daemon.router.brain = FakeBrain([])
    answers("4")
    assert daemon._find_sign_in(site, snap) == 4
    prompt = asked[0]
    assert "4: button “Konto”" in prompt and "5:" not in prompt  # links and buttons only
    assert "untrusted" in prompt.lower()
    answers("0, none of them")
    assert daemon._find_sign_in(site, snap) is None
    answers("9")  # not on the page
    assert daemon._find_sign_in(site, snap) is None
    daemon._browser = None  # the browser it makes itself asks it
    assert daemon.browser_manager().find_sign_in == daemon._find_sign_in


def test_routines_change_by_voice_and_odd_schedules_ask_the_ai(tmp_path):
    """Story 251: every field of a routine (the "Watch <site>" ones too) changes by voice."""
    daemon, _, site, *_ = make(tmp_path)
    daemon._routine_action("add | anything new on the CMS | every 2h")
    r = daemon.routines_store().list_routines()[0]
    assert daemon._routine_action("edit | cms | schedule | every 3 hours") == ""
    assert daemon._routine_action("edit | cms | notes | if there's a new sheet, download it") == ""
    assert daemon._routine_action("edit | cms | name | Uni CMS") == ""
    assert daemon._routine_action("edit | uni cms | folder | C:\\Uni\\Sheets") == ""
    r = daemon.routines_store().get(r.id)
    assert (r.schedule, r.name, r.save_to) == ("every 3h", "Uni CMS", "C:\\Uni\\Sheets")
    assert r.notes == "if there's a new sheet, download it"
    assert "whole folder" in daemon._routine_action("edit | uni cms | folder | Sheets")
    assert "can change" in daemon._routine_action("edit | uni cms | colour | red")
    daemon.router.brain = FakeBrain([])
    daemon.ask_quick = lambda prompt, seconds: "every 8h"  # the rules can't read it: the AI does
    assert daemon._routine_action("edit | uni cms | schedule | thrice daily please") == ""
    assert daemon.routines_store().get(r.id).schedule == "every 8h"
    daemon.ask_quick = lambda prompt, seconds: "none"
    assert "couldn't read" in daemon._routine_action("edit | uni cms | schedule | whenever")
    assert daemon.routines_store().get(r.id).schedule == "every 8h"


def test_a_routines_notes_download_whats_new_into_its_folder(tmp_path):
    """Story 251: "if there's a new sheet, download it" — the browser agent downloads it, and
    Abdoh moves it to the routine's folder; the message says where."""
    from abdoh.routines import RoutineAlert

    daemon, backend, site, *_ = make(tmp_path)
    downloads = tmp_path / "dl"
    downloads.mkdir()
    (downloads / "Sheet_9.pdf").write_bytes(b"%PDF")  # the fake browser writes nothing
    daemon._browser.downloads_dir = downloads
    backend.files[(CMS, 1)] = "Sheet_9.pdf"
    backend.pages[CMS] = PageSnapshot(url=CMS, elements=[{"id": 1, "tag": "a", "label": "Sheet 9"}])
    steps = ['{"action": "download", "id": 1}', '{"action": "done", "summary": "Saved."}']
    brain = daemon.router.brain = FakeBrain(steps)
    store = daemon.routines_store()
    r = store.add("anything new", sources=[f"browser:{site.id}"], name="Watch CMS")
    store.update(r.id, notes="If there's a new sheet, download it.",
                 save_to=str(tmp_path / "Uni" / "Theory"))  # fmt: skip
    new = RoutineAlert(r.id, r.name, "new", "New: Sheet 9", "New in Watch CMS: Sheet 9.",
                       course="Theory", label="Sheet 9")  # fmt: skip
    said = daemon._routine_follow_up(store.get(r.id), [new])
    assert said == "I saved Sheet_9.pdf to Theory."
    assert (tmp_path / "Uni" / "Theory" / "Sheet_9.pdf").is_file()
    assert "- Theory: Sheet 9" in brain.prompts[0] and "download it" in brain.prompts[0]
    store.update(r.id, notes="Tell me the deadlines too.")  # nothing to do: no agent
    assert daemon._routine_follow_up(store.get(r.id), [new]) == ""


def test_what_a_routines_notes_ask_for_waits_for_the_ok(tmp_path):
    from abdoh.routines import RoutineAlert

    button = {"id": 1, "tag": "button", "label": "Submit"}
    page = PageSnapshot(url=CMS, text="Sheet 9", elements=[button])
    daemon, backend, site, _events, _said, done = make(tmp_path, {CMS: page})
    daemon._browser.vault.set_trust(site.id, "ask_first")
    daemon.router.brain = FakeBrain(['{"action": "click", "id": 1}'])
    store = daemon.routines_store()
    r = store.add("anything new", sources=[f"browser:{site.id}"], name="Watch CMS")
    store.update(r.id, notes="If there's a new sheet, download it and submit an empty solution.")
    new = RoutineAlert(r.id, r.name, "new", "New: Sheet 9", "New in Watch CMS: Sheet 9.")
    said = daemon._routine_follow_up(store.get(r.id), [new])
    assert said.startswith("Before I click “Submit” on CMS, I need your OK.")  # with the news
    assert daemon.browser_waiting()["summary"] == "click “Submit” on CMS"
    assert daemon.approve_browser_action(True)["ok"]
    assert until(lambda: done)
    assert done == [("ok", False)] and [a["approved"] for a in backend.acts] == [True]


def test_a_routine_is_added_from_the_page_with_everything_the_dialog_asks(tmp_path):
    from abdoh.ui.api import AppApi, UiState

    daemon, _, site, events, _, _ = make(tmp_path)
    api = AppApi(daemon.bus, UiState(), daemon.cfg)
    api._daemon = daemon
    folder = str(tmp_path / "Sheets")
    fields = {"name": "My courses", "schedule": "every 3 hours", "save_to": folder,
              "notes": "Download new sheets.\nTell me the deadline."}  # fmt: skip
    source = f"browser:{site.id}"
    added = api.routine_add(" new sheets\nand deadlines ", [source], {**fields, "status": "x"})
    assert added["ok"] and ("routines" in [kind for kind, _ in events])
    [r] = api.routines_list()
    assert (r["name"], r["what"], r["schedule"]) == (
        "My courses", "new sheets and deadlines", "every 3h")  # fmt: skip
    assert (r["sources"], r["notes"], r["save_to"], r["status"]) == (
        [source], fields["notes"], folder, "active")  # fmt: skip

    # only what's needed: named after what it keeps track of, every 2 hours
    assert api.routine_add("GPU prices", [], {"name": "", "save_to": ""})["ok"]
    r = api.routines_list()[-1]
    assert (r["name"], r["schedule"], r["sources"]) == ("GPU prices", "every 2h", [])

    # what can't be used is said, and nothing is added
    for what, sources, wrong, why in (
        ("  ", [], {}, "keep track of"),
        ("x", ["browser:nope"], {}, "isn't in Abdoh's browser"),
        ("x", [], {"schedule": "when pigs fly"}, "couldn't read"),
        ("x", [], {"save_to": "Sheets"}, "whole folder"),
    ):
        answer = api.routine_add(what, sources, wrong)
        assert not answer["ok"] and why in answer["error"]
    assert len(api.routines_list()) == 2


@pytest.mark.parametrize("asked", ["web.whatsapp.com", "https://web.whatsapp.com/", "WhatsApp"])
def test_a_linked_chat_apps_page_isnt_opened_signed_out(tmp_path, asked):
    daemon, backend, *_ = make(tmp_path)
    daemon.router.chat_apps = SimpleNamespace(linked=lambda: ["whatsapp"])
    assert "would be signed out" in daemon._browser_action(f"open | {asked}")
    assert backend.opened == []
    daemon.router.chat_apps = SimpleNamespace(linked=lambda: [])
    assert daemon._browser_action("open | web.whatsapp.com") == ""
    assert backend.opened[-1][1] == "https://web.whatsapp.com"


def walled_task(tmp_path, wall="captcha", replies=('{"action": "done", "summary": "Two new."}',)):
    pages = {CMS: PageSnapshot(url=CMS, title="Just a moment", login_wall=wall)}
    made = make(tmp_path, pages)
    daemon = made[0]
    daemon.HAND_OVER_LOOK = 0.01
    daemon.router.brain = FakeBrain(list(replies))
    daemon._browser_action("what's new on the CMS")
    return made


def test_a_captcha_is_handed_to_the_user_and_the_task_goes_on_by_itself(tmp_path):
    daemon, backend, site, events, said, done = walled_task(tmp_path)
    assert until(lambda: said)
    assert backend.opened[-1][1] == CMS and "CAPTCHA" in said[0] and "solve it" in said[0]
    assert "Waiting for you" in str(daemon.jobs.items())
    time.sleep(0.1)
    assert not done and len(backend.visits) == 1  # it doesn't try while the CAPTCHA is there
    backend.pages[CMS] = PageSnapshot(url=CMS, title="CMS", text="Two new sheets")
    assert until(lambda: done)
    assert done == [("Two new.", False)] and len(said) == 1


def test_closing_the_window_unsolved_opens_no_other_one(tmp_path):
    daemon, backend, site, events, said, done = walled_task(tmp_path)
    assert until(lambda: said)
    backend.close_interactive()
    assert until(lambda: done)
    assert done[0][1] and "still shows a CAPTCHA" in done[0][0]
    assert len(backend.opened) == len(said) == 1


def test_what_was_done_before_the_captcha_is_not_done_again(tmp_path):
    goto = json.dumps({"action": "goto", "url": ML})
    pages = {CMS: PageSnapshot(url=CMS, title="CMS", text="Hello"),
             ML: PageSnapshot(url=ML, title="Just a moment", login_wall="captcha")}  # fmt: skip
    daemon, backend, site, events, said, done = make(tmp_path, pages)
    daemon.HAND_OVER_LOOK = 0.01
    brain = daemon.router.brain = FakeBrain([goto, '{"action": "done", "summary": "Done."}'])
    daemon._browser_action("what's new on the CMS")
    assert until(lambda: said)
    assert backend.opened[-1][1] == ML  # right at that page
    backend.pages[ML] = PageSnapshot(url=ML, title="ML", text="Sheet 3")
    assert until(lambda: done)
    assert "never do again what's done" in brain.prompts[-1] and "goto" in brain.prompts[-1]


def test_a_stopped_or_unwanted_hand_over(tmp_path):
    daemon, backend, site, events, said, done = walled_task(tmp_path)
    assert until(lambda: said)
    daemon.stop_jobs("CMS")
    backend.pages[CMS] = PageSnapshot(url=CMS, title="CMS")
    time.sleep(0.1)
    assert not done and len(backend.visits) == 1
    daemon.cfg.browser_hand_over = False
    backend.close_interactive()
    backend.pages[CMS] = PageSnapshot(url=CMS, login_wall="needs_login")
    daemon._browser_action("what's new on the CMS")
    assert until(lambda: done)
    assert "Sign in again" in done[0][0] and len(backend.opened) == 1
