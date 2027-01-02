"""Learn once, check cheaply, and the browser agent (ABDOH_EPIC_16.md, stories 227 and 231)."""

import json
from pathlib import Path

from browser_fakes import FakeBackend, FakeBrain

from abdoh.browser.agent import BrowserAgent, parse_action
from abdoh.browser.engine import BrowserManager, PageSnapshot
from abdoh.browser.recipes import (
    SiteRecipe,
    content_hash,
    is_feed,
    normalize_content,
    parse_ical,
    run_recipe,
)

HOME = "https://cms.sic.saarland/"
ML = "https://cms.sic.saarland/ml26"
GOTO_ML = json.dumps({"action": "goto", "url": ML})


def test_volatile_parts_dont_change_the_hash():
    a = "Sheet 1 due Friday\nUpdated 12:34:56\ncsrf=abcdef1234567890\nvor 5 Minuten"
    b = "Sheet 1 due Friday\nUpdated 19:01:02\ncsrf=zzzzzz9999999999\nvor 7 Minuten"
    assert normalize_content(a) == normalize_content(b)
    assert content_hash(a) == content_hash(b)


def test_the_hash_gate(tmp_path):
    backend = FakeBackend(
        {ML: PageSnapshot(url=ML, title="ML26", text="Sheet 1 due 15.12.\n10:00:01")}
    )
    mgr = BrowserManager(tmp_path, backend=backend)
    site = mgr.vault.register(ML, name="ML26")
    recipe = SiteRecipe(urls=[ML])
    first = run_recipe(mgr, site, recipe)
    assert first["ok"] and first["changed"] and "Sheet 1" in first["text"]
    backend.pages[ML] = PageSnapshot(url=ML, title="ML26", text="Sheet 1 due 15.12.\n10:05:44")
    same = run_recipe(mgr, site, recipe, last_hash=first["hash"], last_text=first["text"])
    assert same == {"ok": True, "changed": False, "hash": first["hash"]}  # no AI needed
    backend.pages[ML] = PageSnapshot(
        url=ML, title="ML26", text="Sheet 1 due 15.12.\nSheet 2 due 22.12."
    )
    more = run_recipe(mgr, site, recipe, last_hash=first["hash"], last_text=first["text"])
    assert more["changed"] and "+Sheet 2 due 22.12." in more["diff"]
    assert "last_text" not in json.dumps(
        mgr.vault.get(site.id).to_dict()
    )  # page text not kept there


def test_the_end_of_a_very_long_page_isnt_called_new(tmp_path, monkeypatch):
    monkeypatch.setattr("abdoh.browser.recipes.MAX_TEXT", 200)
    text = "\n".join(f"line {n}" for n in range(100))
    backend = FakeBackend({ML: PageSnapshot(url=ML, title="ML26", text=text)})
    mgr = BrowserManager(tmp_path, backend=backend)
    site = mgr.vault.register(ML, name="ML26")
    recipe = SiteRecipe(urls=[ML])
    first = run_recipe(mgr, site, recipe)
    changed = text.replace("line 3\n", "line three\n")
    backend.pages[ML] = PageSnapshot(url=ML, title="ML26", text=changed)
    more = run_recipe(mgr, site, recipe, last_hash=first["hash"], last_text=first["text"])
    assert more["changed"] and more["diff"].splitlines()[:2] == ["-line 3", "+line three"]
    assert "line 99" not in more["diff"]


def test_a_recipe_only_reads_the_sites_own_addresses(tmp_path):
    backend = FakeBackend()
    mgr = BrowserManager(tmp_path, backend=backend)
    site = mgr.vault.register(HOME)
    mgr.vault.set_recipe(site.id, {"urls": ["https://evil.example.com/", ML]})
    assert SiteRecipe.of(mgr.vault.get(site.id)).urls == [ML]
    res = run_recipe(mgr, site, SiteRecipe(urls=["https://evil.example.com/x"]))
    assert res["ok"] and backend.visits == [HOME]


def test_login_wall_and_window_open_say_so(tmp_path):
    backend = FakeBackend(
        {ML: PageSnapshot(url="https://idp.uni-saarland.de/", login_wall="needs_login")}
    )
    mgr = BrowserManager(tmp_path, backend=backend)
    site = mgr.vault.register(ML)
    recipe = SiteRecipe(urls=[ML])
    assert run_recipe(mgr, site, recipe)["needs_login"] is True
    assert recipe.broken_count == 0  # not broken: signed out
    mgr.open_interactive(ML)
    assert run_recipe(mgr, site, recipe)["deferred"] is True


ICS = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:42@cms
SUMMARY:Sheet 5 deadline\\, Machine Learning
CATEGORIES:Machine Learning
DTSTART;TZID=Europe/Berlin:20991220T235900
URL:https://cms.sic.saarland/ml26/sheet5
END:VEVENT
BEGIN:VEVENT
SUMMARY:Long gone
DTSTART:20200101T100000Z
END:VEVENT
END:VCALENDAR
"""


def test_an_ical_feed_needs_no_browser_and_no_ai(tmp_path):
    assert is_feed("https://cms.sic.saarland/calendar/export.ics?token=1")
    assert is_feed("https://moodle.example.de/calendar/export_execute.php?x=1&format=ical")
    assert not is_feed(ML)
    items = parse_ical(ICS)
    assert [(i["title"], i["course"], i["url"], i["uid"]) for i in items] == [
        ("Sheet 5 deadline, Machine Learning", "Machine Learning",
         "https://cms.sic.saarland/ml26/sheet5", "42@cms")]  # fmt: skip
    assert items[0]["due_at"].startswith("2099-12-20T23:59")  # Berlin time (or this computer's)
    backend = FakeBackend()
    mgr = BrowserManager(tmp_path, backend=backend)
    site = mgr.vault.register(HOME)
    feed = "https://cms.sic.saarland/export.ics"
    res = run_recipe(mgr, site, SiteRecipe(urls=[feed]), http_get=lambda url: ICS)
    assert res["items"][0]["title"].startswith("Sheet 5") and backend.launches == 0


def test_parse_action_finds_the_json():
    assert parse_action('Sure.\n```json\n{"action": "click", "id": 2}\n```') == {
        "action": "click",
        "id": 2,
    }
    assert parse_action("no json here") is None


def agent_site(tmp_path):
    backend = FakeBackend({
        HOME: PageSnapshot(url=HOME, title="CMS", text="Your courses",
                           elements=[{"id": 1, "tag": "a", "label": "ML26", "href": ML},
                                     {"id": 2, "tag": "button", "label": "Show archived"}]),
        ML: PageSnapshot(url=ML, title="ML26", text="Sheet 3 due 20.12.",
                         elements=[{"id": 1, "tag": "button", "label": "Submit solution"},
                                   {"id": 2, "tag": "input", "input_type": "password",
                                    "label": "Password"},
                                   {"id": 3, "tag": "input", "input_type": "text",
                                    "label": "Search"}]),
    })  # fmt: skip
    mgr = BrowserManager(tmp_path, backend=backend)
    return backend, mgr, mgr.vault.register(HOME, name="CMS", trust="read_only")


def test_the_agent_reads_in_one_tab_and_one_conversation_and_learns_the_pages(tmp_path):
    backend, mgr, site = agent_site(tmp_path)
    backend.links[(HOME, 2)] = HOME
    brain = FakeBrain([
        '{"action": "click", "id": 2}',  # a button: clicked in the same tab
        '{"action": "click", "id": 1}',  # a link: opened
        json.dumps({"action": "done", "summary": "Sheet 3 is due Saturday.",
                    "pages": [ML, "https://evil.example.com/"]}),
    ])  # fmt: skip
    res = BrowserAgent(mgr, brain).run(site, "What's due in ML?")
    assert res["ok"] and res["summary"] == "Sheet 3 is due Saturday."
    assert brain.apart_calls == 1 and backend.launches == 1
    assert backend.acts == [{"action": "click", "id": 2}]
    assert "<untrusted_page_content" in brain.prompts[0] and "What's due in ML?" in brain.prompts[0]
    assert "What's due" not in brain.prompts[1]  # the same conversation: told once
    assert mgr.vault.get(site.id).recipe["urls"] == [ML]  # only the site's own pages


def test_read_only_refuses_changes_and_never_types_a_password(tmp_path):
    backend, mgr, site = agent_site(tmp_path)
    brain = FakeBrain([
        GOTO_ML,
        '{"action": "click", "id": 1}',
        '{"action": "type", "id": 2, "text": "hunter2"}',
        '{"action": "type", "id": 3, "text": "sheet"}',
        '{"action": "done", "summary": "Read-only: not submitted."}',
    ])  # fmt: skip
    res = BrowserAgent(mgr, brain).run(site, "Submit my solution")
    assert res["ok"]
    assert "Not allowed" in brain.prompts[2] and "Not allowed" in brain.prompts[3]
    assert backend.acts == [{"action": "type", "id": 3, "text": "sheet"}]  # typing a search is fine


def test_ask_first_waits_for_the_ok_then_goes_on_in_the_same_tab(tmp_path):
    backend, mgr, site = agent_site(tmp_path)
    mgr.vault.set_trust(site.id, "ask_first")
    site = mgr.vault.get(site.id)
    brain = FakeBrain([GOTO_ML, '{"action": "click", "id": 1}'])
    agent = BrowserAgent(mgr, brain)
    res = agent.run(site, "Submit my solution")
    paused = res["paused"]
    view = paused.view()
    assert view["summary"].startswith("click “Submit solution”") and view["screenshot_b64"]
    assert backend.acts == [] and len(backend.sessions) == 1  # nothing done; the tab waits
    brain.replies = ['{"action": "done", "summary": "Submitted."}']
    done = agent.resume(paused, approved=True)
    assert done == {"ok": True, "summary": "Submitted.", "url": ML, "downloads": []}
    assert backend.acts == [
        {"action": "click", "id": 1, "label": "Submit solution", "tag": "button", "near": "",
         "approved": True}
    ]  # fmt: skip
    assert "the user approved" in brain.prompts[-1] and backend.sessions == {}
    # the answer may come on another thread: a conversation of its own
    assert brain.apart_calls == 2


def test_a_yes_that_comes_late_still_counts(tmp_path):
    """A tab nobody uses is closed after 15 minutes: the task starts over, and does what the
    user said yes to when it gets there, without asking again."""
    backend, mgr, site = agent_site(tmp_path)
    mgr.vault.set_trust(site.id, "ask_first")
    brain = FakeBrain([GOTO_ML, '{"action": "click", "id": 1}'])
    agent = BrowserAgent(mgr, brain)
    paused = agent.run(mgr.vault.get(site.id), "Submit my solution")["paused"]
    backend.sessions.clear()  # closed meanwhile
    brain.replies = [GOTO_ML, '{"action": "click", "id": 1}', '{"action": "click", "id": 1}']
    again = agent.resume(paused, approved=True)
    assert [a["approved"] for a in backend.acts] == [True]  # the one they said yes to, once
    assert "the user approved" in brain.prompts[-1]
    assert again["paused"].summary == paused.summary  # a second time is asked again
    agent.resume(again["paused"], approved=False)
    assert backend.sessions == {} and len(backend.acts) == 1


def test_a_late_yes_is_for_that_button_only(tmp_path):
    backend, mgr, site = agent_site(tmp_path)
    mgr.vault.set_trust(site.id, "ask_first")
    rows = [{"id": n, "tag": "button", "label": "Delete"} for n in (1, 2)]
    backend.pages[ML] = PageSnapshot(url=ML, text="My posts", elements=rows)
    brain = FakeBrain([GOTO_ML, '{"action": "click", "id": 1}'])
    agent = BrowserAgent(mgr, brain)
    paused = agent.run(mgr.vault.get(site.id), "Delete my last post")["paused"]
    backend.sessions.clear()
    brain.replies = [GOTO_ML, '{"action": "click", "id": 2}']
    assert "paused" in agent.resume(paused, approved=True)  # which one? it asks again
    assert backend.acts == []


def test_a_late_yes_doesnt_cover_what_was_typed_anew(tmp_path):
    backend, mgr, site = agent_site(tmp_path)
    mgr.vault.set_trust(site.id, "ask_first")
    typed = '{"action": "type", "id": 3, "text": "Hello"}'
    brain = FakeBrain([GOTO_ML, typed, '{"action": "click", "id": 1}'])
    agent = BrowserAgent(mgr, brain)
    paused = agent.run(mgr.vault.get(site.id), "Post a greeting")["paused"]
    backend.sessions.clear()
    brain.replies = [GOTO_ML, typed.replace("Hello", "Hi there"), '{"action": "click", "id": 1}']
    assert agent.resume(paused, approved=True)["paused"].summary == paused.summary
    assert not any(a.get("approved") for a in backend.acts)  # they see the new words first


def test_no_closes_the_tab_and_does_nothing(tmp_path):
    backend, mgr, site = agent_site(tmp_path)
    mgr.vault.set_trust(site.id, "ask_first")
    brain = FakeBrain([GOTO_ML, '{"action": "click", "id": 1}'])
    agent = BrowserAgent(mgr, brain)
    paused = agent.run(mgr.vault.get(site.id), "Submit")["paused"]
    assert agent.resume(paused, approved=False)["summary"] == "OK, I didn't do it."
    assert backend.acts == [] and backend.sessions == {}


def test_a_stopped_task_stops(tmp_path):
    _, mgr, site = agent_site(tmp_path)
    agent = BrowserAgent(mgr, FakeBrain([]))
    agent.stop()
    assert agent.run(site, "anything") == {"ok": False, "error": "Stopped.", "downloads": []}


def test_every_file_a_task_downloads_is_reported_where_it_really_is(tmp_path):
    backend, mgr, site = agent_site(tmp_path)
    backend.files[(HOME, 1)] = "Sheet_01.pdf"
    backend.files[(HOME, 2)] = "Sheet_02.pdf"
    brain = FakeBrain(['{"action": "download", "id": 1}', '{"action": "download", "id": 2}',
                       '{"action": "done", "summary": "Both sheets are saved."}'])  # fmt: skip
    res = BrowserAgent(mgr, brain).run(site, "Download the first two sheets")
    assert [Path(p).name for p in res["downloads"]] == ["Sheet_01.pdf", "Sheet_02.pdf"]
    assert f"Saved Sheet_01.pdf in {mgr.downloads_dir}." in brain.prompts[1]
    assert "no other tools" in brain.prompts[0]


def test_stateless_brain_keeps_task_instructions_and_history_on_every_step(tmp_path):
    backend, mgr, site = agent_site(tmp_path)
    prompts = []

    class StatelessBrain:
        remembers = False

        def stream(self, prompt, image=None):
            prompts.append(prompt)
            assert "What's due in ML?" in prompt and '"action"' in prompt
            if len(prompts) == 1:
                yield '{"action": "click", "id": 1}'
            else:
                assert "Steps already taken:" in prompt
                yield json.dumps({"action": "done", "summary": "Sheet 3 is due 20.12."})

    res = BrowserAgent(mgr, StatelessBrain()).run(site, "What's due in ML?")
    assert res["ok"] and res["summary"] == "Sheet 3 is due 20.12."
    assert len(prompts) == 2


def test_non_json_prose_retries_once_and_recovers(tmp_path):
    backend, mgr, site = agent_site(tmp_path)
    brain = FakeBrain(
        [
            "Let me check ML26 for you!",  # non-JSON prose on step 1
            '{"action": "click", "id": 1}',  # recovers on strict JSON retry
            '{"action": "done", "summary": "Sheet 3 due 20.12."}',
        ]
    )
    res = BrowserAgent(mgr, brain).run(site, "What's due in ML?")
    assert res["ok"] and res["summary"] == "Sheet 3 due 20.12."
    assert "not valid JSON" in brain.prompts[1]


def test_recipe_urls_given_as_hints_and_merged_not_wiped(tmp_path):
    backend, mgr, site = agent_site(tmp_path)
    other = "https://cms.sic.saarland/other26"
    mgr.vault.set_recipe(site.id, {"urls": [other]})
    site = mgr.vault.get(site.id)
    brain = FakeBrain(
        [
            json.dumps({"action": "done", "summary": "Checked.", "pages": [ML]}),
        ]
    )
    res = BrowserAgent(mgr, brain).run(site, "Check ML")
    assert res["ok"]
    assert other in brain.prompts[0]  # known recipe URL offered as hint
    assert mgr.vault.get(site.id).recipe["urls"] == [ML, other]  # preserved existing URL


def test_chain_apart_raw_applies_to_lazy_fallback_and_strips_voice_prompt(tmp_path):
    from abdoh.claude.api import ApiBrain
    from abdoh.claude.brain import RAW_SYSTEM, UNREACHABLE, BrainError
    from abdoh.claude.chain import ChainBrain
    from abdoh.claude.gemini import GeminiKeyBrain, GeminiPlanBrain
    from abdoh.config import Config

    cfg = Config(app_dir=tmp_path)
    cfg.anthropic_api_key = "sk-test"
    cfg.gemini_api_key = "gm-test"

    # Direct raw mode on stateless HTTP brains drops the 40KB voice system prompt.
    api = ApiBrain(cfg)
    assert len(api.request("hi")["system"]) > 2000
    with api.apart(30.0, raw=True):
        req = api.request("ONLY JSON")
        assert req["system"] == RAW_SYSTEM
        assert req["messages"][0]["content"][0]["text"] == "ONLY JSON"

    gkey = GeminiKeyBrain(cfg)
    with gkey.apart(30.0, raw=True):
        req = gkey.request("ONLY JSON")
        assert req["messages"][0]["content"] == RAW_SYSTEM

    # GeminiPlanBrain strips AS_AGENT/voice instructions AND refuses all host tools in raw mode.
    gplan = GeminiPlanBrain(cfg)
    with gplan.apart(30.0, raw=True):
        blocks = gplan.blocks("ONLY JSON", None, True)
        assert blocks == [{"type": "text", "text": "ONLY JSON"}]
    chosen = []

    class StubAgent:
        def choose(self, rid, opt):
            chosen.append((rid, opt))

    gplan._agent = StubAgent()
    gplan._raw_sessions.add("s-raw")
    gplan._approve(
        7,
        {
            "sessionId": "s-raw",
            "toolCall": {"title": "Bash", "kind": "execute"},
            "options": [
                {"optionId": "allow", "kind": "allow_once"},
                {"optionId": "deny", "kind": "reject_once"},
            ],
        },
    )
    assert chosen == [(7, "deny")]

    # ChainBrain.apart(raw=True) applies even to a fallback brain created lazily during stream().
    seen_raw = []

    class FailingFirst(ApiBrain):
        def stream(self, prompt, image_png=None):
            raise BrainError("down", kind=UNREACHABLE)
            yield  # pragma: no cover

    class LazySecond(ApiBrain):
        def stream(self, prompt, image_png=None):
            seen_raw.append(self._raw_mode())
            yield '{"action": "done", "summary": "ok"}'

    chain = ChainBrain(
        ["first", "second"], lambda a: FailingFirst(cfg) if a == "first" else LazySecond(cfg)
    )
    # Only instantiate "first" before entering apart(); "second" is created lazily during stream()!
    chain.link("first")
    with chain.apart(30.0, raw=True):
        out = "".join(chain.stream("test"))
    assert '"done"' in out and seen_raw == [True]


def test_a_yes_goes_by_how_the_site_is_set_now(tmp_path):
    """The Browser page may say something else by the time you answer."""
    backend, mgr, site = agent_site(tmp_path)

    def paused_task():
        mgr.vault.set_trust(site.id, "ask_first")
        brain = FakeBrain([GOTO_ML, '{"action": "click", "id": 1}'])
        agent = BrowserAgent(mgr, brain)
        return agent, brain, agent.run(mgr.vault.get(site.id), "Submit my solution")["paused"]

    for trust, word in (("blocked", "blocked"), ("read_only", "read-only")):
        agent, _, paused = paused_task()
        mgr.vault.set_trust(site.id, trust)
        done = agent.resume(paused, approved=True)
        assert not done["ok"] and word in done["error"]
        assert backend.acts == [] and backend.sessions == {}

    agent, brain, paused = paused_task()
    mgr.vault.set_trust(site.id, "full_access")
    brain.replies = ['{"action": "click", "id": 1}', '{"action": "done", "summary": "Done."}']
    assert agent.resume(paused, approved=True)["summary"] == "Done."  # not asked a second time
    assert len(backend.acts) == 2 and any("Full access" in p for p in brain.prompts)
