"""Unit tests for learn-once site recipes, zero-token hash gate, and multi-AI browser agent
(Story 227)."""

from contextlib import contextmanager

from test_browser_engine import FakeBrowserBackend

from abdoh.browser.agent import BrowserAgent
from abdoh.browser.engine import BrowserManager, PageSnapshot
from abdoh.browser.recipes import SiteRecipe, content_hash, normalize_content, run_recipe


class FakeBrain:
    def __init__(self, replies: list[str]):
        self.replies = list(replies)
        self.prompts: list[str] = []
        self.apart_calls = 0

    @contextmanager
    def apart(self, timeout: float = 60.0):
        self.apart_calls += 1
        yield

    def stream(self, prompt: str):
        self.prompts.append(prompt)
        yield self.replies.pop(0) if self.replies else '{"action":"done","summary":"ok"}'


def test_normalize_content_strips_volatile_timestamps_and_tokens():
    a = "Sheet 1 due Friday\nUpdated 12:34:56\ncsrf=abcdef1234567890"
    b = "Sheet 1 due Friday\nUpdated 19:01:02\ncsrf=zzzzzz9999999999"
    assert normalize_content(a) == normalize_content(b)
    assert content_hash(a) == content_hash(b)


def test_recipe_zero_token_hash_gate_and_diff(tmp_path):
    url = "https://cms.sic.saarland/ml26"
    backend = FakeBrowserBackend(
        {url: PageSnapshot(url=url, title="ML26", text="Sheet 1 due 15.12.\nClock 10:00:01")}
    )
    mgr = BrowserManager(tmp_path, backend=backend)
    site = mgr.vault.register(url, name="ML26")
    recipe = SiteRecipe(urls=[url])

    # Run 1: initial content -> changed=True, ai_needed=True
    r1 = run_recipe(mgr, site, recipe)
    assert r1["ok"] is True and r1["changed"] is True and r1["ai_needed"] is True
    assert "<untrusted_page_content" in r1["fenced"]

    # Run 2: only ticking clock changed -> hash identical -> 0 AI calls!
    backend.responses[url] = PageSnapshot(
        url=url, title="ML26", text="Sheet 1 due 15.12.\nClock 10:05:44"
    )
    r2 = run_recipe(mgr, site, recipe)
    assert r2["ok"] is True and r2["changed"] is False and r2["ai_needed"] is False

    # Run 3: new sheet added -> changed=True with compact diff
    backend.responses[url] = PageSnapshot(
        url=url, title="ML26", text="Sheet 1 due 15.12.\nSheet 2 due 22.12."
    )
    r3 = run_recipe(mgr, site, recipe)
    assert r3["ok"] is True and r3["changed"] is True and "+Sheet 2 due 22.12." in r3["diff"]


def test_browser_agent_uses_single_apart_saves_recipe_and_enforces_gates(tmp_path):
    url1 = "https://cms.sic.saarland/"
    url2 = "https://cms.sic.saarland/ml26"
    backend = FakeBrowserBackend(
        {
            url1: PageSnapshot(
                url=url1,
                title="CMS Home",
                text="Your courses: ML26",
                elements=[{"id": 1, "tag": "a", "label": "ML26", "href": url2}],
            ),
            url2: PageSnapshot(
                url=url2,
                title="ML26",
                text="Exercise Sheet 3 due 20.12.",
                elements=[{"id": 1, "tag": "button", "label": "Submit Solution"}],
            ),
        }
    )
    mgr = BrowserManager(tmp_path, backend=backend)
    brain = FakeBrain(
        [
            '{"action": "click", "id": 1, "label": "ML26"}',
            '{"action": "done", "summary": "Sheet 3 is due 20.12.", "recipe_urls": ["https://cms.sic.saarland/ml26"]}',
        ]
    )
    agent = BrowserAgent(mgr, brain)
    res = agent.run_task("Check my ML26 deadlines", url1, read_only=True)
    assert res["ok"] is True
    assert "Sheet 3" in res["summary"]
    assert brain.apart_calls == 1  # single apart() session for the entire multi-step loop!
    saved_site = mgr.vault.get(url1)
    assert saved_site.recipe["urls"] == [url2]

    # Read-only blocks mutating click
    brain_ro = FakeBrain(['{"action": "click", "id": 1, "label": "Submit Solution"}'])
    blocked = BrowserAgent(mgr, brain_ro).run_task("Submit it", url2, read_only=True)
    assert blocked["ok"] is False and "read-only" in blocked["error"].lower()

    # ask_first pauses for explicit user approval with action summary
    mgr.vault.set_trust(saved_site.id, "ask_first")
    brain_af = FakeBrain(['{"action": "click", "id": 1, "label": "Submit Solution"}'])
    paused = BrowserAgent(mgr, brain_af).run_task("Submit it", url2, read_only=False)
    assert paused["ok"] is False and paused["needs_approval"] is True
    assert paused["action"]["label"] == "Submit Solution"
