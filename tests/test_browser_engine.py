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
    assert opened["site"]["trust"] == "ask_first"  # it can do everything there, with a yes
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


def test_an_apps_page_that_didnt_come_leaves_no_browser_open(tmp_path):
    online, made = {"now": False}, []

    class Ctx:
        def __init__(self):
            self.closed, self.page = False, SimpleNamespace(url="about:blank", goto=self.goto)
            self.pages = [self.page]
            made.append(self)

        def goto(self, url, **kwargs):
            if not online["now"]:
                raise RuntimeError("net::ERR_INTERNET_DISCONNECTED")
            self.page.url = url

        def expose_binding(self, name, callback):
            pass

        def cookies(self):
            return []

        def close(self):
            self.closed = True

    backend = PlaywrightBackend(tmp_path / "chromium")
    backend._launch = lambda profile, headless: Ctx()
    with pytest.raises(RuntimeError, match="DISCONNECTED"):
        backend.open_app(tmp_path / "wa", "https://web.whatsapp.com/", lambda: None)
    assert made[0].closed and backend._contexts == {}
    online["now"] = True
    tab = backend.open_app(tmp_path / "wa", "https://web.whatsapp.com/", lambda: None)
    assert tab.run(lambda page: page.url) == "https://web.whatsapp.com/" and len(made) == 2
    backend.close()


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


# ----- signing in by itself, with the password Edge keeps -----

MAIL = "https://mail.example.org"


class SignInPage:
    """A site that sends a background tab to its sign-in page until it's signed in. Edge fills
    the form in when `filled` (the password was saved); `right`: the password still works;
    `code`: the site then asks for a code (two-factor)."""

    def __init__(self, filled=True, right=True, code=False):
        self.filled, self.right, self.code = filled, right, code
        self.url, self.signed_in, self.presses = "about:blank", False, 0

    def goto(self, url, **kwargs):
        self.url = url if self.signed_in else f"{MAIL}/login"

    def wait_for_load_state(self, *args, **kwargs):
        pass

    def wait_for_timeout(self, ms):
        pass

    def evaluate(self, js):
        login = not self.signed_in
        if js is engine._SIGN_IN_JS:
            asks_code = login and self.code and self.presses > 0
            filled = login and self.filled and not asks_code
            return {"password": login and not asks_code, "filled": filled, "user": filled,
                    "code": asks_code, "press": "click" if filled else ""}  # fmt: skip
        password = login and not (self.code and self.presses)
        return {"title": "Sign in" if login else "Inbox", "text": "" if login else "3 new mails",
                "elements": [], "hasPassword": password}  # fmt: skip

    def locator(self, selector):
        assert selector == "[data-abdoh-signin]"
        first = SimpleNamespace(click=lambda timeout: self.press(),
                                press=lambda key, timeout: self.press())  # fmt: skip
        return SimpleNamespace(first=first)

    def press(self):
        self.presses += 1
        if self.right and not self.code:
            self.signed_in, self.url = True, f"{MAIL}/inbox"


def signing_backend(tmp_path, page, background=True):
    backend = PlaywrightBackend(tmp_path / "chromium")
    backend._sessions["a"] = engine._Session("key", page, [MAIL], True, None,
                                             can_sign_in=background)  # fmt: skip
    return backend


def test_a_background_read_signs_in_with_the_password_edge_keeps(tmp_path):
    page = SignInPage()
    backend = signing_backend(tmp_path, page)
    try:
        snap = backend.goto("a", f"{MAIL}/inbox")
    finally:
        backend.close()
    assert page.presses == 1 and snap.login_wall is None
    assert (snap.url, snap.text) == (f"{MAIL}/inbox", "3 new mails")
    assert backend._sessions["a"].signing_in == 0.0  # its sign-in pages are let through no more


def test_it_never_signs_in_without_a_saved_password_a_code_or_in_the_users_window(tmp_path):
    for page, background in ((SignInPage(filled=False), True),
                             (SignInPage(code=True), True),
                             (SignInPage(), False)):  # fmt: skip
        backend = signing_backend(tmp_path, page, background)
        try:
            snap = backend.goto("a", f"{MAIL}/inbox")
        finally:
            backend.close()
        assert snap.login_wall == "needs_login"
        assert page.presses == (1 if page.code else 0)  # a code: the user types it in
        if page.code:  # and each try would send them one: not again
            backend._sessions["a"] = engine._Session("key", page, [MAIL], True, None,
                                                     can_sign_in=True)  # fmt: skip
            assert not backend._may_sign_in(backend._sessions["a"], f"{MAIL}/inbox")


def test_a_password_that_stopped_working_is_not_tried_again_for_hours(tmp_path):
    page = SignInPage(right=False)
    backend = signing_backend(tmp_path, page)
    try:
        assert backend.goto("a", f"{MAIL}/inbox").login_wall == "needs_login"
        assert backend.goto("a", f"{MAIL}/inbox").login_wall == "needs_login"
        assert page.presses == 1  # not again: the account might lock
        # The user signs in in Abdoh's window (and saves the new password): Abdoh may try again
        backend._contexts["key"] = engine._Context(SimpleNamespace(), headless=False,
                                                   profile_dir=tmp_path)  # fmt: skip
        backend._window_closed("key")
        page.right = True
        assert backend.goto("a", f"{MAIL}/inbox").login_wall is None
    finally:
        backend.close()
    assert page.presses == 2


def test_only_signing_in_lets_the_sign_in_service_and_its_forms_through():
    s = session(allowed=("https://cms.sic.saarland",))
    idp = "https://idp.uni-saarland.de/idp/profile/SAML2/Redirect/SSO?x=1"
    s.signing_in = engine.time.monotonic() + 60
    cases = [
        (Route(idp, navigation=True), "continued"),
        (Route("https://idp.uni-saarland.de/idp/profile/SAML2/POST", "POST", True), "continued"),
        (Route("https://cms.sic.saarland/Shibboleth.sso/SAML2/POST", "POST", True), "continued"),
        (Route("https://evil.example.com/", navigation=True), "aborted"),
    ]
    for route, outcome in cases:
        PlaywrightBackend._check(s, route)
        assert route.done == outcome, route.request.url
    assert s.login_origins == ["https://idp.uni-saarland.de"]
    s.signing_in = 0.0
    after = Route(idp, navigation=True)
    PlaywrightBackend._check(s, after)
    assert after.done == "aborted" and s.login_hits == [idp]


# ----- a site that shows its pages signed out too (the CMS's course list) -----

COURSES = "https://cms.sic.saarland/system/courses"
SIGNED_IN = PageSnapshot(url=COURSES, title="Courses", text="Your courses: ML26",
                         sign_in=False, sign_out=True)  # fmt: skip
SIGNED_OUT = PageSnapshot(url=COURSES, title="Courses", text="Course list",
                          sign_in=True, sign_out=False)  # fmt: skip


def cms(tmp_path):
    backend = FakeBackend({COURSES: SIGNED_IN})
    mgr = BrowserManager(tmp_path, backend=backend)
    site = mgr.vault.register(COURSES, name="CMS")
    assert mgr.read_pages(site)["ok"]  # signed in: what that looks like is learned
    assert mgr.vault.get(site.id).account
    backend.pages[COURSES] = SIGNED_OUT
    backend.signed_in[COURSES] = SIGNED_IN
    return backend, mgr, mgr.vault.get(site.id)


def test_signed_out_on_a_page_that_shows_anyway_it_signs_in_again(tmp_path):
    backend, mgr, site = cms(tmp_path)
    backend.way_in[COURSES] = None  # Abdoh's code finds the Login menu's page
    res = mgr.read_pages(site)
    assert res["ok"] and res["pages"][0].text == "Your courses: ML26"
    assert backend.sign_ins == [(COURSES, None)]
    assert mgr.vault.get(site.id).login_status == "ok"


def test_when_the_code_finds_no_way_the_ai_points_at_it(tmp_path):
    backend, mgr, site = cms(tmp_path)
    backend.way_in[COURSES] = 7  # only the AI sees that element 7 opens the sign-in
    asked = []
    mgr.find_sign_in = lambda s, snap: asked.append(s.name) or 7
    res = mgr.read_pages(site)
    assert res["ok"] and asked == ["CMS"]
    assert backend.sign_ins == [(COURSES, None), (COURSES, 7)]
    # A task's own session (the AI is already at work there) doesn't ask: it says so
    backend.pages[COURSES] = SIGNED_OUT
    with mgr.session(site) as s:
        assert s.goto(COURSES).login_wall == "needs_login"
    assert asked == ["CMS"]


def test_still_signed_out_it_wants_you(tmp_path):
    backend, mgr, site = cms(tmp_path)
    mgr.find_sign_in = lambda s, snap: None
    res = mgr.read_pages(site)
    assert res["needs_login"] and mgr.vault.get(site.id).login_status == "needs_login"


def test_a_login_link_is_signed_out_only_where_you_have_an_account(tmp_path):
    backend = FakeBackend({COURSES: SIGNED_OUT})
    mgr = BrowserManager(tmp_path, backend=backend)
    site = mgr.vault.register(COURSES, name="CMS")
    assert mgr.read_pages(site)["ok"] and backend.sign_ins == []  # no account here, it seems
    # The user signs in there in Abdoh's window (then signs out again before closing it): they
    # have an account, so the page with only a way in is signed out
    backend.user_closes_window(mgr.vault.profile_dir("general"),
                               [[("nav", COURSES), ("post", "https://cms.sic.saarland/system/"
                                 "users/login"), ("nav", COURSES)]])  # fmt: skip
    assert mgr.vault.get(site.id).account
    backend.way_in[COURSES] = None
    backend.signed_in[COURSES] = SIGNED_IN
    res = mgr.read_pages(mgr.vault.get(site.id))
    assert res["ok"] and res["pages"][0].text == "Your courses: ML26"


class CmsPage:
    """The CMS: its course list shows signed out too, with the sign-in form in a menu (its
    page: /system/users/login). Edge fills that form in; Login signs in."""

    LOGIN = "https://cms.sic.saarland/system/users/login"

    def __init__(self, way=True):
        self.way, self.url, self.signed_in, self.presses = way, "about:blank", False, 0

    def goto(self, url, **kwargs):
        self.url = url

    def wait_for_load_state(self, *args, **kwargs):
        pass

    def wait_for_timeout(self, ms):
        pass

    def evaluate(self, js):
        on_login = self.url == self.LOGIN and not self.signed_in
        if js is engine._WAY_IN_JS:
            return {"href": self.LOGIN} if self.way else {}
        if js is engine._SIGN_IN_JS:
            return {"password": on_login, "filled": on_login, "user": on_login, "code": False,
                    "press": "click" if on_login else ""}  # fmt: skip
        return {"title": "Login" if on_login else "Courses",
                "text": "Your courses: ML26" if self.signed_in else "Course list",
                "elements": [], "hasPassword": on_login,
                "signIn": not self.signed_in, "signOut": self.signed_in}  # fmt: skip

    def locator(self, selector):
        first = SimpleNamespace(click=lambda timeout: self.press(), press=lambda key, timeout: 0)
        return SimpleNamespace(first=first)

    def press(self):
        self.presses += 1
        self.signed_in, self.url = True, COURSES


def test_from_the_course_list_signed_out_to_its_sign_in_page_and_back(tmp_path):
    page = CmsPage()
    backend = PlaywrightBackend(tmp_path / "chromium")
    backend._sessions["a"] = engine._Session("key", page, ["https://cms.sic.saarland"], True,
                                             None, can_sign_in=True)  # fmt: skip
    try:
        before = backend.goto("a", COURSES)
        assert (before.login_wall, before.sign_in, before.sign_out) == (None, True, False)
        after = backend.sign_in("a", COURSES)
    finally:
        backend.close()
    assert page.presses == 1 and after.text == "Your courses: ML26" and after.sign_out
    nowhere = CmsPage(way=False)
    backend = PlaywrightBackend(tmp_path / "chromium")
    backend._sessions["a"] = engine._Session("key", nowhere, ["https://cms.sic.saarland"], True,
                                             None, can_sign_in=True)  # fmt: skip
    try:
        backend.goto("a", COURSES)
        lost = backend.sign_in("a", COURSES)
    finally:
        backend.close()
    assert lost.login_wall == "needs_login" and lost.no_way_in and nowhere.presses == 0


def test_headless_context_stays_warm_until_idle_ttl_and_blocks_heavy_resources(tmp_path):
    closed_ctx = []

    class FakeCtx:
        def __init__(self):
            self.pages = [SimpleNamespace(close=lambda: None)]

        def cookies(self):
            return []

        def close(self):
            closed_ctx.append(True)

    backend = PlaywrightBackend(tmp_path / "chromium")
    ctx = FakeCtx()
    c = engine._Context(ctx, headless=True, profile_dir=tmp_path)
    c.sessions.add("s1")
    backend._contexts["k"] = c
    backend._sessions["s1"] = engine._Session(
        "k", ctx.pages[0], [MAIL], True, None, can_sign_in=True
    )

    # Closing the session keeps the headless context warm (no cold browser reboot next time).
    backend._close_session_now("s1")
    assert "k" in backend._contexts and closed_ctx == [] and c.idle_since > 0

    # Once HEADLESS_IDLE_SECONDS pass, _pump closes the idle headless context cleanly.
    c.idle_since -= engine.HEADLESS_IDLE_SECONDS + 1.0
    backend._pump()
    assert "k" not in backend._contexts and closed_ctx == [True]

    # Headless read-only sessions skip images/media/fonts cleanly without marking blocked.
    actions = []

    class FakeRoute:
        def __init__(self, rtype, url=f"{MAIL}/logo.png"):
            self.request = SimpleNamespace(
                url=url,
                method="GET",
                resource_type=rtype,
                is_navigation_request=lambda: False,
            )

        def abort(self):
            actions.append("abort")

        def continue_(self):
            actions.append("continue")

    ro = engine._Session("k", None, [MAIL], read_only=True, download_dir=None, can_sign_in=True)
    PlaywrightBackend._check(ro, FakeRoute("image"))
    PlaywrightBackend._check(ro, FakeRoute("font"))
    PlaywrightBackend._check(ro, FakeRoute("script", f"{MAIL}/app.js"))
    assert actions == ["abort", "abort", "continue"] and ro.blocked == []

    # Ask-first sessions keep images so approval screenshots stay intact.
    actions.clear()
    af = engine._Session("k", None, [MAIL], read_only=False, download_dir=None, can_sign_in=True)
    PlaywrightBackend._check(af, FakeRoute("image"))
    assert actions == ["continue"]
