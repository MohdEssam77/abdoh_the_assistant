"""Abdoh's browser does everything on a site, and asks before anything that others see or that
can't be undone. No Playwright, no network (scripts/check_browser.py does it in real Edge)."""

import pytest
from browser_fakes import FakeBackend, FakeBrain

from abdoh.browser.agent import BrowserAgent, found_in, page_text
from abdoh.browser.engine import BrowserManager, PageSnapshot
from abdoh.browser.page import same_element
from abdoh.browser.policy import action_verdict, check_request, detect_login_wall, same_site
from abdoh.browser.vault import SiteVault
from abdoh.claude.brain import system_prompt
from abdoh.config import Config

HOME = "https://www.linkedin.com/feed/"


def verdict(label="", action="click", read_only=False, key=None, **element):
    command = {"action": action, "id": 1} | ({"key": key} if key else {})
    element = {"tag": "button", "label": label, "written": False, **element}
    return action_verdict(command, element, read_only)[0]


@pytest.mark.parametrize("label", [
    "Post", "Send", "Senden", "Delete", "Löschen", "Repost", "Share", "Teilen", "Like",
    "React Like", "Follow", "Connect", "Buy now", "Apply now", "Join", "Accept", "Unsubscribe",
    "Save changes", "Report", "Invite Anna Berg to connect", "Archive", "Log out", "حذف",
])  # fmt: skip
def test_what_others_see_or_cant_be_undone_asks_and_read_only_refuses(label):
    written = {"written": True}
    assert verdict(label, **written) == "approval"
    assert verdict(label, read_only=True, **written) == "blocked"


@pytest.mark.parametrize("label", [
    "Next", "Show more", "Search", "Filter", "Messages", "Accept all", "Reject all",
    "Accept cookies", "Only necessary", "Close", "Load more comments", "All posts",
])  # fmt: skip
def test_looking_around_never_asks(label):
    kind = {"tag": "a", "href": "https://x.com/a"} if label == "All posts" else {}
    assert verdict(label, **kind) == "ok"


def test_a_box_to_write_in_opens_freely_and_sending_what_it_holds_asks():
    for label in ("Comment", "Reply", "Start a post", "Kommentieren"):
        assert verdict(label) == "ok"
        assert verdict(label, written=True) == "approval"
        assert action_verdict({"action": "click"}, {"tag": "button", "label": label}, False)[0] == (
            "approval"  # not known whether something is written: as if
        )
    assert verdict("Repost instantly") == "approval"


def test_buttons_of_forms_switches_menus_and_links():
    assert verdict("Continue", submit=True) == "approval"
    assert verdict("Go", submit=True, search=True) == "ok"
    assert verdict("Notifications", role="switch") == "approval"
    assert verdict("Save", popup=True) == "ok"  # opens a menu
    assert verdict("Delete", popup=True) == "approval"
    link = {"tag": "a", "href": "https://www.linkedin.com/x"}
    assert verdict("Follow the money: a story", **link) == "ok"
    assert verdict("Follow", role="button", **link) == "approval"
    assert verdict("Unsubscribe", **link) == "approval"


def test_keys_that_send_ask_and_shortcuts_too():
    box = {"tag": "div", "editor": True}
    for key in ("Enter", "Control+Enter", "Meta+Enter", "Alt+S"):
        assert verdict("Message", "press", key=key, **box) == "approval"
    assert verdict("Message", "press", key="Shift+Enter", **box) == "ok"
    assert verdict("Search", "press", key="Enter", tag="input", search=True) == "ok"
    assert action_verdict({"action": "press", "key": "e"}, None, False)[0] == "approval"
    assert action_verdict({"action": "press", "key": "Escape"}, None, False)[0] == "ok"
    assert verdict("Post", "press", key="Space") == "approval"


def test_the_ai_can_say_that_it_changes_something_but_not_that_it_doesnt():
    element = {"tag": "button", "label": "Next"}
    assert action_verdict({"action": "click", "changes": True}, element, False)[0] == "approval"
    element = {"tag": "button", "label": "Delete"}
    assert action_verdict({"action": "click", "changes": False}, element, False)[0] == "approval"


def test_someone_elses_words_in_an_editor_arent_replaced_without_asking():
    box = {"tag": "div", "editor": True, "label": "Page", "value": "Old text"}
    replace = {"action": "type", "id": 1, "text": "New", "replace": True}
    assert action_verdict(replace, box, False)[0] == "approval"
    assert action_verdict(replace, {**box, "mine": True}, False)[0] == "ok"
    assert action_verdict({**replace, "replace": False}, box, False)[0] == "ok"
    secret = {"tag": "input", "input_type": "password", "label": "Password"}
    assert action_verdict(replace, secret, False)[0] == "blocked"


def test_a_click_by_position_on_something_unknown_asks():
    at = {"action": "click_at", "x": 5, "y": 5, "what": "the heart"}
    assert action_verdict(at, None, False)[0] == "approval"
    assert action_verdict(at, {"tag": "canvas", "label": "", "known": False}, False)[0] == (
        "approval"
    )
    assert action_verdict(at, {"tag": "button", "label": "Next", "known": True}, False)[0] == "ok"


def test_a_site_works_with_its_other_parts_and_the_page_never_leaves_it():
    ours = ["https://www.linkedin.com"]
    assert same_site("https://api.linkedin.com/x", ours)
    assert not same_site("http://api.linkedin.com/x", ours)  # less secure
    assert not same_site("https://linkedin.com.evil.com/", ours)
    assert not same_site("https://b.co.uk/", ["https://a.co.uk"])
    assert not same_site("https://you.github.io/", ["https://me.github.io"])

    def may(url, method="GET", navigation=False, in_frame=False, read_only=False):
        return check_request(url, method, is_navigation=navigation, resource_type="xhr",
                             allowed_origins=ours, read_only=read_only,
                             in_frame=in_frame)[0]  # fmt: skip

    assert may("https://api.linkedin.com/comment", "POST")
    assert may("https://editor.example.com/", navigation=True, in_frame=True)
    assert not may("https://evil.example.com/", navigation=True)
    assert not may("https://evil.example.com/", "POST", navigation=True)
    assert not may("https://www.linkedin.com/comment", "POST", read_only=True)


def test_a_long_page_that_talks_about_captchas_isnt_one():
    talk = "How a CAPTCHA works: verify you are human. " + "More words. " * 400
    assert detect_login_wall(HOME, title="Feed", text=talk) is None
    assert detect_login_wall(HOME, title="", text="Verify you are human") == "captcha"


def test_the_same_button_is_found_again_and_never_another_rows():
    def delete(n, near):
        return {"id": n, "tag": "button", "label": "Delete", "near": near}

    was = delete(2, "Ben Koch: lunch on Friday?")
    now = [delete(1, "Carla: hi there, are you in"), delete(2, "Anna Berg: the invoice for May"),
           delete(3, "Ben Koch: lunch on Friday? 2h")]  # fmt: skip
    assert same_element(now, was)["id"] == 3
    assert same_element(now[:2], was) is None  # Ben's is gone


def test_a_page_is_read_on_and_searched():
    snap = PageSnapshot(url=HOME, text="a" * 9000 + "Needle here", rest="In a frame")
    assert "20 more characters" not in page_text(snap) and "more characters" in page_text(snap)
    assert page_text(snap, 9000) == "Needle here\n\nIn a frame"
    assert "Needle here" in found_in(snap, "needle")
    assert "isn't in the text" in found_in(snap, "thread")
    assert page_text(PageSnapshot(url=HOME, text="x", front="Sure?")).startswith("In front")


def linkedin(tmp_path, writing="Well said!"):
    post = [
        {"id": 1, "tag": "div", "editor": True, "label": "Add a comment", "written": True},
        {"id": 2, "tag": "button", "label": "Comment", "near": "Anna Berg", "written": True},
    ]
    backend = FakeBackend({HOME: PageSnapshot(url=HOME, title="Feed", text="Anna Berg: my new job",
                                              writing=writing, elements=post)})  # fmt: skip
    mgr = BrowserManager(tmp_path, backend=backend)
    return backend, mgr, mgr.vault.register(HOME)


COMMENT = ['{"action": "type", "id": 1, "text": "Well said!"}', '{"action": "click", "id": 2}',
           '{"action": "done", "summary": "Commented."}']  # fmt: skip


def test_the_question_says_what_would_be_sent(tmp_path):
    backend, mgr, site = linkedin(tmp_path)
    agent = BrowserAgent(mgr, FakeBrain(COMMENT))
    paused = agent.run(site, "Comment on Anna's post")["paused"]
    assert paused.summary == "click “Comment” on Linkedin, with: “Well said!”"
    assert [a["action"] for a in backend.acts] == ["type"]
    assert agent.resume(paused, True)["summary"] == "Commented."
    assert backend.acts[-1]["near"] == "Anna Berg"


def test_a_late_yes_counts_for_the_very_same_words_only(tmp_path):
    _backend, mgr, site = linkedin(tmp_path)
    granted = {"action": "click", "label": "Comment", "url": HOME, "writing": "Well said!"}
    res = BrowserAgent(mgr, FakeBrain(COMMENT)).run(site, "Comment", granted=granted)
    assert res["summary"] == "Commented."
    other = {**granted, "writing": "Congratulations!"}
    res = BrowserAgent(mgr, FakeBrain(COMMENT)).run(site, "Comment", granted=other)
    assert "paused" in res


def test_the_ai_gets_a_picture_when_it_looks_or_something_fails(tmp_path):
    _backend, mgr, site = linkedin(tmp_path)
    seen = []

    class Brain(FakeBrain):
        def stream(self, prompt, image=None):
            seen.append(image)
            return super().stream(prompt, image)

    brain = Brain(['{"action": "look"}', '{"action": "find", "text": "job"}',
                   '{"action": "done", "summary": "ok"}'])  # fmt: skip
    BrowserAgent(mgr, brain).run(site, "What's new?")
    assert seen == [None, b"shot", None]
    assert "“job” is there 1 times" in brain.prompts[2]
    assert "same as before" in brain.prompts[1]  # the page isn't sent again


def test_a_read_only_site_says_how_to_allow_it(tmp_path):
    _backend, mgr, site = linkedin(tmp_path)
    mgr.vault.set_trust(site.id, "read_only")
    brain = FakeBrain(COMMENT)
    BrowserAgent(mgr, brain).run(mgr.vault.get(site.id), "Comment on it")
    assert "switch it to “Ask first”" in brain.prompts[0]


def test_a_task_names_a_site_or_gives_an_address(tmp_path):
    vault = SiteVault(tmp_path)
    vault.register(HOME)
    assert vault.for_task("comment on Anna's linkedin post").url == HOME
    assert vault.for_task("read https://www.linkedin.com/in/anna.").url == HOME
    other = vault.for_task("sign the guest book on https://example.org/linkedin, please")
    assert other.url == "https://example.org/linkedin" and other.trust == "ask_first"
    assert len(vault.list_sites()) == 1  # nothing kept


def test_the_ai_knows_the_signed_in_sites_and_uses_them_first(tmp_path):
    cfg = Config(app_dir=tmp_path)
    cfg.claude.allow_browser = True
    vault = SiteVault(tmp_path)
    assert "Their sites in Abdoh's browser:" not in system_prompt(cfg)
    vault.set_login_status(vault.register(HOME).id, "ok")
    vault.set_trust(vault.register("https://cms.example.org/").id, "read_only")
    vault.set_trust(vault.register("https://bank.example.org/").id, "blocked")
    prompt = system_prompt(cfg)
    assert "Their sites in Abdoh's browser: Linkedin (www.linkedin.com)" in prompt
    assert "cms.example.org, set to read only" in prompt and "bank.example.org" not in prompt
    assert "Use open_url or the user's own screen for it only when" in prompt
    assert "{sites}" not in prompt
