"""Abdoh's own browser: the manager, sessions and the Playwright worker's own parts
(ABDOH_EPIC_16.md,
story 226). No Playwright, no network: a fake browser (browser_fakes.py) and fake routes."""

import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from browser_fakes import FakeBackend

from abdoh.browser import engine
from abdoh.browser.engine import BrowserManager, PageSnapshot, PlaywrightBackend, ProfileBusy

CMS = "https://cms.sic.saarland/ml26"


def test_opening_registers_the_site_without_claiming_a_sign_in(tmp_path):
    backend = FakeBackend()
    events = []
    mgr = BrowserManager(tmp_path, backend=backend, on_change=lambda k, v: events.append(k))
    opened = mgr.open_interactive("cms.sic.saarland/ml26")
    assert opened["ok"] and opened["site"]["url"] == CMS
    assert opened["site"]["login_status"] == "unknown"  # opening isn't signing in
    assert opened["site"]["trust"] == "read_only"
    assert backend.opened[0][0] == (tmp_path / "browser" / "profiles" / "general").resolve()
    assert mgr.status()["interactive_open"] is True
    assert "browser_status" in events


def test_a_background_read_waits_while_the_window_has_the_profile(tmp_path):
    backend = FakeBackend({CMS: PageSnapshot(url=CMS, title="ML26", text="Sheet 1 due Fri")})
    mgr = BrowserManager(tmp_path, backend=backend)
    mgr.open_interactive(CMS)
    site = mgr.vault.get(CMS)
    assert mgr.read_pages(site)["deferred"] is True
    with pytest.raises(ProfileBusy):
        with mgr.session(site):
            pass
    # Something the user asked for may use a tab of their window
    with mgr.session(site, use_interactive=True) as s:
        assert s.goto(CMS).title == "ML26"
    backend.close_interactive()
    res = mgr.read_pages(site)
    assert res["ok"] and res["pages"][0].text == "Sheet 1 due Fri"
    assert mgr.vault.get(CMS).login_status == "ok"  # read fine: signed in


def test_many_pages_one_browser_start(tmp_path):
    backend = FakeBackend()
    mgr = BrowserManager(tmp_path, backend=backend)
    site = mgr.vault.register("https://cms.sic.saarland/")
    urls = [f"https://cms.sic.saarland/course{i}" for i in range(4)]
    res = mgr.read_pages(site, urls)
    assert res["ok"] and len(res["pages"]) == 4
    assert backend.launches == 1 and backend.sessions == {}  # closed after


def test_a_login_wall_marks_the_site_and_a_blocked_site_is_never_read(tmp_path):
    backend = FakeBackend()
    mgr = BrowserManager(tmp_path, backend=backend)
    site = mgr.vault.register(CMS)
    backend.pages[CMS] = PageSnapshot(url="https://idp.uni-saarland.de/login",
                                      login_wall="needs_login")  # fmt: skip
    walled = mgr.read_pages(site)
    assert walled["needs_login"] is True and walled["ok"] is False
    assert mgr.vault.get(CMS).login_status == "needs_login"
    mgr.vault.set_trust(site.id, "blocked")
    before = backend.launches
    assert "blocked" in mgr.read_pages(mgr.vault.get(CMS))["error"]
    assert backend.launches == before
    assert mgr.open_interactive(CMS)["ok"] is False


def test_a_session_never_leaves_the_sites_addresses(tmp_path):
    backend = FakeBackend()
    mgr = BrowserManager(tmp_path, backend=backend)
    site = mgr.vault.register(CMS)
    with mgr.session(site) as s:
        snap = s.goto("https://evil.example.com/steal")
    assert "isn't part of" in snap.error
    assert backend.visits == []


def test_signing_out_closes_the_window_first(tmp_path):
    backend = FakeBackend()
    mgr = BrowserManager(tmp_path, backend=backend)
    mgr.open_interactive(CMS)
    site = mgr.vault.get(CMS)
    (tmp_path / "browser" / "profiles" / "general" / "Cookies").write_text("x")
    assert mgr.clear_session(site.id) is True
    assert backend.interactive == set()
    assert not (tmp_path / "browser" / "profiles" / "general" / "Cookies").exists()


def test_the_window_closing_is_told_on_a_thread_of_its_own(tmp_path):
    backend = FakeBackend()
    done = threading.Event()
    told = []
    closed = lambda profile, ids: (told.append((profile, ids)), done.set())  # noqa: E731
    mgr = BrowserManager(tmp_path, backend=backend, on_window_closed=closed)
    mgr.open_interactive(CMS)
    backend.user_closes_window(tmp_path / "browser" / "profiles" / "general")
    assert done.wait(5) and told == [("general", [])]


def test_a_site_found_by_searching_and_signed_in_to_becomes_one_of_yours(tmp_path):
    backend = FakeBackend()
    done = threading.Event()
    told = []
    closed = lambda profile, ids: (told.append(ids), done.set())  # noqa: E731
    mgr = BrowserManager(tmp_path, backend=backend, on_window_closed=closed)
    mgr.open_interactive()  # an empty window
    tab = [("nav", "https://www.google.com/search?q=cms+saarland"),
           ("nav", "https://cms.sic.saarland/"),
           ("nav", "https://idp.uni-saarland.de/idp/profile/SAML2/Redirect/SSO"),
           ("post", "https://cms.sic.saarland/Shibboleth.sso/SAML2/POST"),
           ("nav", "https://cms.sic.saarland/dashboard?ticket=ST-1")]  # fmt: skip
    just_looking = [("nav", "https://www.youtube.com/"), ("nav", "https://www.youtube.com/x")]
    backend.user_closes_window(tmp_path / "browser" / "profiles" / "general", [tab, just_looking])
    assert done.wait(5)
    [site] = mgr.vault.list_sites()  # not Google, not the sign-in service, not YouTube
    assert (site.name, site.url) == ("CMS", "https://cms.sic.saarland/dashboard")
    assert told == [[site.id]]


def test_closing_abdoh_closes_the_browser(tmp_path):
    backend = FakeBackend()
    BrowserManager(tmp_path, backend=backend).close()
    assert backend.closed


# ----- the Playwright backend's own parts (no Playwright needed) -----


def test_the_worker_runs_everything_on_one_thread_and_stops(tmp_path):
    backend = PlaywrightBackend(tmp_path / "chromium")
    names = {backend._call(lambda: threading.current_thread().name) for _ in range(3)}
    assert names == {"abdoh-browser-worker"}
    assert backend._call(lambda: backend._call(lambda: 7)) == 7  # from the worker: no deadlock
    with pytest.raises(ValueError):
        backend._call(lambda: int("x"))
    thread = backend._thread
    backend.close()
    assert not thread.is_alive()
    with pytest.raises(RuntimeError):
        backend._call(lambda: 1)


class Route:
    def __init__(self, url, method="GET", navigation=False, kind="document", page=None):
        frame = SimpleNamespace(page=page)
        self.request = SimpleNamespace(url=url, method=method, resource_type=kind, frame=frame,
                                       is_navigation_request=lambda: navigation)  # fmt: skip
        self.done = ""

    def continue_(self):
        self.done = "continued"

    def abort(self):
        self.done = "aborted"


def session(page="page", allowed=("https://cms.sic.saarland",), read_only=True):
    return engine._Session("key", page, list(allowed), read_only, None)


def test_requests_follow_the_sites_rules():
    s = session()
    cases = [
        (Route("https://cms.sic.saarland/ml", navigation=True), "continued"),
        (Route("https://cdn.example.com/app.js", kind="script"), "continued"),  # CDNs work
        (Route("https://evil.example.com/", navigation=True), "aborted"),
        (Route("https://tracker.example.com/beacon", kind="xhr"), "aborted"),
        (Route("https://cms.sic.saarland/submit", "POST", kind="xhr"), "aborted"),  # read-only
        (Route("https://login.microsoftonline.com/x", navigation=True), "aborted"),
    ]
    for route, outcome in cases:
        PlaywrightBackend._check(s, route)
        assert route.done == outcome, route.request.url
    assert s.login_hits == ["https://login.microsoftonline.com/x"]
    assert any("evil.example.com" in b for b in s.blocked)


def test_a_tab_nobody_opened_gets_nothing(tmp_path):
    backend = PlaywrightBackend(tmp_path)
    backend._sessions["a"] = session(page="mine")
    ours, popup = (
        Route("https://cms.sic.saarland/", page="mine"),
        Route("https://x.com/", page="popup"),
    )
    backend._route("key", ours)
    backend._route("key", popup)
    assert (ours.done, popup.done) == ("continued", "aborted")


def test_downloads_from_the_window_go_to_downloads_with_free_names(tmp_path, monkeypatch):
    monkeypatch.setattr(engine, "user_downloads", lambda: tmp_path)
    (tmp_path / "sheet.pdf").write_text("old")
    saved = []

    class Download:
        suggested_filename = "../sheet.pdf"

        def save_as(self, path):
            saved.append(Path(path).name)

    backend = PlaywrightBackend(tmp_path / "chromium")
    closed = []
    backend.on_interactive_closed = lambda profile, tabs: closed.append(profile)
    backend._user_downloads.append(Download())
    backend._closed_windows.append((tmp_path / "general", []))
    backend._after_events()
    assert saved == ["sheet (2).pdf"]
    assert closed == [tmp_path / "general"]


def test_the_installed_edge_or_chrome_is_preferred(tmp_path, monkeypatch):
    monkeypatch.setattr(engine.sys, "platform", "win32")
    monkeypatch.setenv("PROGRAMFILES", str(tmp_path))
    monkeypatch.setenv("PROGRAMFILES(X86)", str(tmp_path / "x86"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    assert engine.detect_system_channel() == ""
    chrome = tmp_path / "local" / "Google/Chrome/Application/chrome.exe"
    chrome.parent.mkdir(parents=True)
    chrome.write_text("")
    assert engine.detect_system_channel() == "chrome"
    edge = tmp_path / "Microsoft/Edge/Application/msedge.exe"
    edge.parent.mkdir(parents=True)
    edge.write_text("")
    assert engine.detect_system_channel() == "msedge"
