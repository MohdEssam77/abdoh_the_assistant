"""Abdoh's own browser: Playwright on one dedicated thread (ABDOH_EPIC_16.md, story 226).

Playwright's sync API belongs to the thread that started it (greenlets), and Abdoh asks from the
window, the voice daemon and the housekeeping tick. So every Playwright call runs on ONE worker
thread behind a queue and a Future (`PlaywrightBackend._call`).

On Windows it drives the Edge (or Chrome) already installed, never the user's own profile: each
profile is its own user-data-dir, `<app_dir>/browser/profiles/<profile>/`, kept between runs
(cookies, IndexedDB, device trust: no 2FA every time). Without Edge or Chrome, Playwright's
Chromium is downloaded once into `<app_dir>/browser/chromium/`.

A *session* is one tab Abdoh reads in (headless; or, for something the user asked for while
Abdoh's window is open on that profile, a tab in that window). Sessions on one profile share its
browser: Chromium can't open one profile twice. A background check never takes over the user's
window: it waits until the window closes (`ProfileBusy`).

While the window is open the worker wakes twice a second so Playwright can deliver its events: a
closed window is noticed at once, and what the user downloads there is saved to their Downloads
folder (Playwright would otherwise delete it with the browser).

A background tab that meets a sign-in page signs in by itself when Edge fills the form in with a
password the user let it save in Abdoh's window: Abdoh's code presses Sign in, never the AI, and
the password never leaves Edge (`_sign_in`). A CAPTCHA or a code stops it: the user signs in.
"""

from __future__ import annotations

import asyncio
import base64
import concurrent.futures
import logging
import os
import queue
import re
import secrets
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from abdoh.browser import page as page_tools
from abdoh.browser.policy import (
    action_verdict,
    check_request,
    detect_login_wall,
    is_login_url,
    normalize_origin,
    origin_allowed,
    redact_snapshot,
    same_site,
    signed_in_pages,
)
from abdoh.browser.vault import Site, SiteVault

log = logging.getLogger(__name__)

# What tells a page that wants the user (a CAPTCHA, a sign-in) from the site itself.
_WALL_JS = """() => [document.title, (document.body ? document.body.innerText : "").slice(0, 4000),
  [...document.querySelectorAll('input[type="password"]')].some((n) => n.offsetParent !== null)]"""

PUMP_SECONDS = 0.5  # how often the worker lets Playwright deliver events while a window is open
SESSION_IDLE_SECONDS = 15 * 60  # a session nobody used for this long is closed
HEADLESS_IDLE_SECONDS = 120.0  # keep a headless browser warm between tasks for instant follow-ups
HEADLESS_SKIP_RESOURCES = frozenset({"image", "media", "font"})
NAV_TIMEOUT_MS = 30_000
MAX_ELEMENTS = 160
MAX_TABS = 6  # that a site may open next to the one Abdoh works in
MAX_TAB_STEPS = 200  # where one tab of the user's window went, the latest
COOKIE_SECONDS = 15.0  # how often the window's sign-ins are noted (and after each page)
FILL_WAIT_SECONDS = 4.0  # how long Edge may take to fill in a sign-in form it knows
SIGN_IN_STEPS = 3  # forms in a row (name, then password, say) Abdoh presses Sign in or Next on
SIGN_IN_SECONDS = 60.0  # the most signing in may take
SIGN_IN_RETRY_SECONDS = 6 * 3600  # after it failed: not again so soon (or the account locks)


def _session_only(cookies: list) -> list:
    """The cookies that would die with the browser (no expiry): the profile keeps the rest."""
    return [c for c in cookies or [] if float(c.get("expires", -1) or -1) < 0]


# Numbers the page's links, buttons and fields (data-abdoh-id, so an action can find them again),
# and reads its text (browser/page.py). Password values never leave the page.
_SNAPSHOT_JS = page_tools.snapshot_js(0, MAX_ELEMENTS)

# The way to a site's sign-in from a page that shows it signed out: a link to its sign-in page,
# the page of a sign-in form kept in a menu (the CMS's Login menu), or a button that opens it
# (marked data-abdoh-signin, to click).
_WAY_IN_JS = """() => {
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    const s = window.getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none';
  };
  document.querySelectorAll('[data-abdoh-signin]').forEach((el) => {
    el.removeAttribute('data-abdoh-signin');
  });
  const said = (el) => String(el.textContent || el.value || el.getAttribute('aria-label') || '')
    .replace(/\\s+/g, ' ').trim().slice(0, 60);
  const IN = /^\\W*(?:log ?in|sign ?in|anmelden|einloggen)\\b/i;
  const IN_PATH = /\\/(?:log-?in|sign-?in|anmelden)\\b/i;
  const buttons = [];
  for (const a of document.querySelectorAll('a[href]')) {
    const raw = a.getAttribute('href') || '';
    if (raw.startsWith('#') || raw.toLowerCase().startsWith('javascript:')) {
      buttons.push(a);
      continue;
    }
    let url;
    try { url = new URL(raw, location.href); } catch (e) { continue; }
    if (IN_PATH.test(url.pathname) || IN.test(said(a))) return { href: url.href };
  }
  for (const pw of document.querySelectorAll('input[type="password"]')) {
    const form = pw.form || pw.closest('form');
    if (form && form.getAttribute('action')) return { href: form.action };
  }
  buttons.push(...document.querySelectorAll('button, [role="button"], [role="menuitem"]'));
  const button = buttons.find((el) => visible(el) && IN.test(said(el)));
  if (button) {
    button.setAttribute('data-abdoh-signin', '1');
    return { click: true };
  }
  return {};
}"""

# A sign-in form Edge filled in with the password it keeps for the site: whether it did, and
# what to press (marked data-abdoh-signin: the form's Sign in or Next button, else the field, for
# Enter). Only yes/no leave the page: never what's in the fields.
_SIGN_IN_JS = """() => {
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    const s = window.getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none';
  };
  const filled = (el) => {
    for (const sel of [':autofill', ':-webkit-autofill']) {
      try { if (el.matches(sel)) return true; } catch (e) {}
    }
    return String(el.value || '').length > 0;
  };
  document.querySelectorAll('[data-abdoh-signin]').forEach((el) => {
    el.removeAttribute('data-abdoh-signin');
  });
  const inputs = [...document.querySelectorAll('input')].filter(visible);
  const kind = (el) => (el.getAttribute('type') || 'text').toLowerCase();
  const words = (el) => [el.name, el.id, el.getAttribute('autocomplete')].join(' ');
  const passwords = inputs.filter((el) => kind(el) === 'password');
  const users = inputs.filter((el) => ['text', 'email', 'tel'].includes(kind(el)) &&
    /user|mail|login|account|name|ident/i.test(words(el)));
  const code = inputs.some((el) => el.getAttribute('autocomplete') === 'one-time-code' ||
    /otp|totp|one.?time|passcode|verification|2fa|mfa/i.test(words(el)));
  const password = passwords.find(filled);
  const user = users.find(filled);
  const field = password || (passwords.length ? null : user);
  let press = '';
  if (field) {
    const form = field.form || field.closest('form');
    const remember = form ? [...form.querySelectorAll('input[type="checkbox"]')].find((box) => {
      const label = box.id ? document.querySelector(`label[for="${CSS.escape(box.id)}"]`) : null;
      const around = box.closest('label');
      return /remember|persist|stay signed|keep me|angemeldet bleiben|merken/i.test([box.name,
        box.id, label ? label.textContent : '', around ? around.textContent : ''].join(' '));
    }) : null;
    if (remember && !remember.checked) remember.click();  // stays signed in for longer
    const buttons = form ? [...form.querySelectorAll('button, input[type="submit"]')]
      .filter(visible)
      .filter((b) => ['submit', ''].includes((b.getAttribute('type') || '').toLowerCase()) ||
        kind(b) === 'submit') : [];
    (buttons[0] || field).setAttribute('data-abdoh-signin', '1');
    press = buttons[0] ? 'click' : 'enter';
  }
  return { password: passwords.length > 0, filled: !!password, user: !!user, code, press };
}"""


class SessionEnded(RuntimeError):
    """A session's tab is closed: nobody used it for SESSION_IDLE_SECONDS, or the user opened
    Abdoh's window on its profile."""


class ProfileBusy(RuntimeError):
    """Abdoh's browser window has this profile open, and the work may not use it."""


# Some sites load more with the kind of request that also changes things (LinkedIn's feed does)
NO_MORE_READING = (
    "Nothing new came. This site may only load more with a kind of request that isn't let through "
    "while only reading: say so if the user needs more. With “Ask first” for this site (on "
    "Abdoh's Browser page) it can."
)


@dataclass
class PageSnapshot:
    url: str
    title: str = ""
    text: str = ""
    elements: list[dict] = field(default_factory=list)
    login_wall: str | None = None  # "needs_login" | "captcha" | None
    screenshot_b64: str = ""
    downloads: list[str] = field(default_factory=list)
    deferred: bool = False
    error: str = ""
    sign_in: bool = False  # the page shows a way to sign in (a Login link, menu or form)
    sign_out: bool = False  # ... and a way to sign out (so it's signed in)
    no_way_in: bool = False  # signing in again found no way to the site's sign-in
    # For a task, not for checks (they compare `text`): what's below the text's first part and
    # in the page's frames; the dialog or menu in front; what's written in a box and not sent;
    # how many more elements there are; what the page said (a message box, a tab that closed)
    rest: str = ""
    front: str = ""
    writing: str = ""
    more: int = 0
    said: str = ""


class BrowserBackend:
    """What the rest of Abdoh needs from a browser (PlaywrightBackend; a fake in tests)."""

    # The user closed the window on a profile; what its tabs went through ("nav"/"post", url),
    # for signed_in_pages. Called on the worker thread.
    on_interactive_closed: Callable[[Path, list], None] | None = None
    # Sign-ins that last "until the browser closes" (session cookies) kept between windows, so a
    # background read after the window closed is still signed in: load(profile_dir) -> cookies,
    # save(profile_dir, cookies). Set by BrowserManager (kept encrypted in the vault).
    load_session_cookies: Callable[[Path], list] | None = None
    save_session_cookies: Callable[[Path, list], None] | None = None

    def available(self) -> dict:
        raise NotImplementedError

    def open_interactive(self, profile_dir: Path, url: str = "") -> dict:
        raise NotImplementedError

    def close_interactive(self, profile_dir: Path | None = None) -> None:
        raise NotImplementedError

    def is_interactive_open(self, profile_dir: Path) -> bool:
        raise NotImplementedError

    def window_pages(self, profile_dir: Path) -> list[tuple[str, str | None]] | None:
        """(address, "captcha", "needs_login" or None) of each tab in the user's window; None
        when it's closed."""
        raise NotImplementedError

    def open_session(self, profile_dir: Path, *, allowed_origins: list[str] = (),
                     read_only: bool = True, use_interactive: bool = False,
                     download_dir: Path | None = None) -> str:  # fmt: skip
        """A new tab to read in; its id. Raises ProfileBusy."""
        raise NotImplementedError

    def goto(self, sid: str, url: str, wait_ms: int = 1200) -> PageSnapshot:
        raise NotImplementedError

    def act(self, sid: str, action: dict, wait_ms: int = 350) -> PageSnapshot:
        """Do one action ({"action": "click", "id": 3}, type, select, press, scroll, download...)
        on the element numbered in the last snapshot; the page after it."""
        raise NotImplementedError

    def element_for(self, sid: str, action: dict) -> dict | None:
        """What an action without a number is about: the thing at its point (x, y), or the
        field the cursor is in."""
        return None

    def snapshot(self, sid: str, screenshot: bool = False) -> PageSnapshot:
        raise NotImplementedError

    def sign_in(self, sid: str, url: str, element_id: int | None = None) -> PageSnapshot:
        """The page shows the site signed out (the CMS's course list with its Login menu): go
        to its sign-in (the way found by code, or the element numbered `element_id`) and sign
        in with what Edge keeps. Then `url`, signed in; or why not (needs_login; `no_way_in`
        when no way to the sign-in was found)."""
        raise NotImplementedError

    def close_session(self, sid: str) -> None:
        raise NotImplementedError

    def install_chromium(self, on_progress: Callable[[str], None] | None = None) -> dict:
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError

    def fetch_page(self, profile_dir: Path, url: str, *, allowed_origins: list[str] = (),
                   read_only: bool = True, screenshot: bool = False) -> PageSnapshot:  # fmt: skip
        """One page, read in a session of its own."""
        try:
            sid = self.open_session(profile_dir, allowed_origins=allowed_origins,
                                    read_only=read_only)  # fmt: skip
        except ProfileBusy as e:
            return PageSnapshot(url=url, deferred=True, error=str(e))
        try:
            snap = self.goto(sid, url)
            if screenshot and not snap.error and not snap.login_wall:
                snap = self.snapshot(sid, screenshot=True)
            return snap
        finally:
            self.close_session(sid)


def detect_system_channel() -> str:
    """'msedge' or 'chrome' when installed (Windows), else '' (Playwright's own Chromium)."""
    if sys.platform != "win32":
        return ""
    roots = [os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
             os.environ.get("PROGRAMFILES", r"C:\Program Files"),
             os.environ.get("LOCALAPPDATA", "")]  # fmt: skip
    for channel, rel in (("msedge", "Microsoft/Edge/Application/msedge.exe"),
                         ("chrome", "Google/Chrome/Application/chrome.exe")):  # fmt: skip
        if any(root and (Path(root) / rel).is_file() for root in roots):
            return channel
    return ""


def _unique(folder: Path, name: str) -> Path:
    """A free file name in `folder` ("sheet.pdf", then "sheet (2).pdf")."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", Path(name or "download").name).strip(". ")
    name = name or "download"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    stem, suffix, n = target.stem, target.suffix, 2
    while target.exists():
        target = folder / f"{stem} ({n}){suffix}"
        n += 1
    return target


def user_downloads() -> Path:
    """The user's Downloads folder, wherever Windows keeps it."""
    try:
        from abdoh.claude.code import user_folders

        return user_folders()["Downloads"]
    except Exception:
        return Path.home() / "Downloads"


@dataclass
class _Context:
    ctx: Any
    headless: bool
    profile_dir: Path
    sessions: set[str] = field(default_factory=set)
    visits: dict[int, list[tuple[str, str]]] = field(default_factory=dict)  # the user's tabs
    session_cookies: list | None = None  # the window's, as last seen (it can't be asked on close)
    cookies_seen: float = 0.0
    navigated: bool = False  # since session_cookies were last taken
    idle_since: float = (
        0.0  # when a headless context became idle (closed after HEADLESS_IDLE_SECONDS)
    )
    app: bool = False  # an app's own tab (a chat app's web page): kept open, its own rules


class AppTab:
    """A page Abdoh keeps open for an app (WhatsApp Web, Telegram Web: chat_apps/web.py), in
    its own headless browser on its own profile. The site is the app itself, so its requests
    aren't filtered like a browsing session's. Every call runs on the browser's worker."""

    def __init__(self, backend: PlaywrightBackend, key: str, url: str = ""):
        self._backend = backend
        self.key = key
        self.url = url

    def run(self, fn: Callable[[Any], Any], timeout: float = 60.0) -> Any:
        """`fn(page)` on the worker: what it returns."""

        def work():
            c = self._backend._contexts.get(self.key)
            if c is None or not c.app:
                raise RuntimeError("The app's page is closed.")
            pages = c.ctx.pages
            if pages:
                return fn(pages[0])
            page = c.ctx.new_page()  # its page was closed (it crashed): the app again
            if self.url:
                page.goto(self.url, wait_until="domcontentloaded", timeout=60_000)
            return fn(page)

        return self._backend._call(work, timeout=timeout)

    def close(self) -> None:
        try:
            self._backend._call(lambda: self._backend._close_context(self.key), timeout=30.0)
        except Exception:
            log.debug("Couldn't close an app's page", exc_info=True)


@dataclass
class _Session:
    key: str  # its profile
    page: Any
    allowed: list[str]
    read_only: bool
    download_dir: Path | None
    elements: list[dict] = field(default_factory=list)
    login_hits: list[str] = field(default_factory=list)
    blocked: list[str] = field(default_factory=list)
    downloads: list[Any] = field(default_factory=list)  # Playwright Download objects
    used: float = field(default_factory=time.monotonic)
    can_sign_in: bool = False  # a background tab: Abdoh may sign in with what Edge keeps
    signing_in: float = 0.0  # until when its sign-in pages (and their forms) are let through
    login_origins: list[str] = field(default_factory=list)  # the sign-in pages it went to
    pages: list[Any] = field(default_factory=list)  # its tabs: `page`, and those behind it
    where: dict[int, Any] = field(default_factory=dict)  # element number -> its frame
    typed: list[str] = field(default_factory=list)  # what Abdoh wrote, without spaces
    said: list[str] = field(default_factory=list)  # what the page said meanwhile
    held_back: bool = False  # the page asked for something in a way that reading isn't allowed
    words: str = ""  # the page's text as it was read last
    acting: bool = False  # doing something the AI chose
    approved: bool = False  # ... that the user said yes to

    def __post_init__(self) -> None:
        self.pages = self.pages or [self.page]


class PlaywrightBackend(BrowserBackend):
    """Every Playwright call on one daemon thread (`abdoh-browser-worker`)."""

    def __init__(self, browsers_dir: Path):
        self._browsers_dir = Path(browsers_dir)
        self._queue: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._start_lock = threading.Lock()
        self._pw: Any = None
        self._contexts: dict[str, _Context] = {}  # profile dir -> its open browser
        self._sessions: dict[str, _Session] = {}
        self._user_downloads: list[Any] = []  # from the window, to save to Downloads
        self._closed_windows: list[tuple[Path, list]] = []
        self._sign_in_failed: dict[tuple[str, str], float] = {}  # (profile, site) -> when
        self._asks_code: set[tuple[str, str]] = set()  # sites that want a code after it
        self._closed = False
        self.on_interactive_closed = None

    # ----- the worker -----

    def _ensure_worker(self) -> None:
        with self._start_lock:
            if self._closed:
                raise RuntimeError("Abdoh's browser is shut down.")
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._loop, name="abdoh-browser-worker",
                                                daemon=True)  # fmt: skip
                self._thread.start()

    def _busy(self) -> bool:
        """Something open that needs Playwright events (a window) or idle tidying."""
        return bool(self._contexts) or bool(self._sessions)

    def _loop(self) -> None:
        while True:
            try:
                job = self._queue.get(timeout=PUMP_SECONDS if self._busy() else None)
            except queue.Empty:
                self._pump()
                continue
            if job is None:
                break
            fn, fut = job
            if fut.set_running_or_notify_cancel():
                try:
                    fut.set_result(fn())
                except BaseException as exc:  # noqa: BLE001 - handed to the caller
                    fut.set_exception(exc)
            self._after_events()
        self._shutdown_on_worker()

    def _call(self, fn: Callable[[], Any], timeout: float = 90.0) -> Any:
        if threading.current_thread() is self._thread:
            return fn()  # already on the worker (an event handler)
        self._ensure_worker()
        fut: concurrent.futures.Future = concurrent.futures.Future()
        self._queue.put((fn, fut))
        return fut.result(timeout=timeout)

    def _pump(self) -> None:
        """Let Playwright deliver what happened meanwhile (a closed window, a download)."""
        if self._pw is not None:
            try:
                self._pw._sync(asyncio.sleep(0.02))  # runs Playwright's loop: its events fire
            except Exception:
                log.debug("Couldn't let the browser's events through", exc_info=True)
        now = time.monotonic()
        for c in list(self._contexts.values()):  # the window's sign-ins, for when it closes
            if not c.headless and (c.navigated or now - c.cookies_seen > COOKIE_SECONDS):
                c.navigated, c.cookies_seen = False, now
                try:
                    c.session_cookies = _session_only(c.ctx.cookies())
                except Exception:
                    log.debug("Couldn't read the window's cookies", exc_info=True)
        for sid, s in list(self._sessions.items()):
            if now - s.used > SESSION_IDLE_SECONDS:
                log.info("Closed a browser session nobody used for a while")
                self._close_session_now(sid)
        for key, c in list(self._contexts.items()):
            if (
                c.headless
                and not c.app
                and not c.sessions
                and c.idle_since
                and now - c.idle_since > HEADLESS_IDLE_SECONDS
            ):
                log.debug("Closing idle headless browser context after %.0fs", now - c.idle_since)
                self._close_context(key)
        self._after_events()

    def _after_events(self) -> None:
        while self._user_downloads:
            download = self._user_downloads.pop(0)
            try:
                target = _unique(user_downloads(), download.suggested_filename)
                download.save_as(str(target))
                log.info("Saved a download from Abdoh's browser: %s", target.name)
            except Exception:
                log.warning("Couldn't save a download from Abdoh's browser", exc_info=True)
        while self._closed_windows:
            profile_dir, tabs = self._closed_windows.pop(0)
            callback = self.on_interactive_closed
            if callback is not None:
                try:
                    callback(profile_dir, tabs)
                except Exception:
                    log.warning("Couldn't handle Abdoh's browser window closing", exc_info=True)

    def _shutdown_on_worker(self) -> None:
        for key in list(self._contexts):
            self._close_context(key)
        if self._pw is not None:
            try:
                self._pw.stop()
            except Exception:
                pass
            self._pw = None

    def _playwright(self):
        if self._pw is None:
            from playwright.sync_api import sync_playwright

            if not detect_system_channel():
                os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(self._browsers_dir)
            self._pw = sync_playwright().start()
        return self._pw

    def _launch(self, profile_dir: Path, headless: bool):
        kwargs: dict[str, Any] = {"headless": headless, "accept_downloads": True}
        channel = detect_system_channel()
        if channel:
            kwargs["channel"] = channel
        if headless:
            kwargs["viewport"] = {"width": 1280, "height": 900}
        else:  # a normal window: its own size, and no "controlled by automated software" bar
            kwargs["no_viewport"] = True
            kwargs["ignore_default_args"] = ["--enable-automation"]
            kwargs["args"] = ["--disable-blink-features=AutomationControlled"]
        ctx = self._playwright().chromium.launch_persistent_context(str(profile_dir), **kwargs)
        load = self.load_session_cookies
        try:
            kept = load(Path(profile_dir)) if load is not None else []
            if kept:
                ctx.add_cookies(kept)  # still signed in where that lasts "until it closes"
        except Exception:
            log.warning("Couldn't bring back the sign-ins of Abdoh's browser", exc_info=True)
        return ctx

    def _keep_session_cookies(self, c: _Context, cookies: list | None) -> None:
        save = self.save_session_cookies
        if save is None or cookies is None:
            return
        try:
            save(c.profile_dir, cookies)
        except Exception:
            log.warning("Couldn't keep the sign-ins of Abdoh's browser", exc_info=True)

    def _close_context(self, key: str) -> None:
        c = self._contexts.pop(key, None)
        if c is None:
            return
        for sid in list(c.sessions):
            self._sessions.pop(sid, None)
        try:  # what a read refreshed (or the window's, when Abdoh closes it)
            self._keep_session_cookies(c, _session_only(c.ctx.cookies()))
        except Exception:
            self._keep_session_cookies(c, c.session_cookies)
        try:
            c.ctx.close()
        except Exception:
            pass

    # ----- what's available -----

    def available(self) -> dict:
        channel = detect_system_channel()
        try:
            import playwright  # noqa: F401

            installed = True
        except ImportError:
            installed = False
        bundled = self._browsers_dir.is_dir() and any(self._browsers_dir.glob("chromium*"))
        return {
            "playwright": installed,
            "channel": channel or ("chromium" if bundled else ""),
            "ready": installed and bool(channel or bundled),
            "needs_download": installed and not (channel or bundled),
        }

    # ----- the user's window -----

    def is_interactive_open(self, profile_dir: Path) -> bool:
        c = self._contexts.get(str(Path(profile_dir).resolve()))
        return c is not None and not c.headless

    def open_interactive(self, profile_dir: Path, url: str = "") -> dict:
        key = str(Path(profile_dir).resolve())

        def work() -> dict:
            c = self._contexts.get(key)
            if c is not None and not c.headless:
                try:
                    pages = c.ctx.pages
                    page = c.ctx.new_page() if url or not pages else pages[-1]
                    if url:
                        page.goto(url, wait_until="domcontentloaded", timeout=NAV_TIMEOUT_MS)
                    page.bring_to_front()
                    return {"ok": True, "url": page.url, "reused": True}
                except Exception:
                    log.info("Abdoh's browser window had closed: opening it again")
                    self._close_context(key)
            if c is not None:  # Abdoh was reading in the background: the user comes first
                self._close_context(key)
            ctx = self._launch(Path(key), headless=False)
            self._contexts[key] = _Context(ctx, headless=False, profile_dir=Path(key))
            ctx.on("close", lambda _ctx: self._window_closed(key))
            ctx.on("page", lambda page: self._watch_page(key, page))
            for page in ctx.pages:
                self._watch_page(key, page)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            if url:
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=NAV_TIMEOUT_MS)
                except Exception as exc:  # the window is open: the user sees what went wrong
                    log.info("Abdoh's browser couldn't load %s: %s", url, exc)
            page.bring_to_front()
            return {"ok": True, "url": page.url, "reused": False}

        return self._call(work, timeout=90.0)

    def window_pages(self, profile_dir: Path) -> list[tuple[str, str | None]] | None:
        key = str(Path(profile_dir).resolve())

        def work() -> list[tuple[str, str | None]] | None:
            c = self._contexts.get(key)
            if c is None or c.headless:
                return None
            found = []
            for page in list(c.ctx.pages):
                try:
                    title, text, password = page.evaluate(_WALL_JS)
                except Exception:  # on its way to another page: not past it yet
                    found.append((page.url, "captcha"))
                    continue
                wall = detect_login_wall(page.url, title, text, password)
                found.append((page.url, wall))
            return found

        return self._call(work, timeout=30.0)

    def _watch_page(self, key: str, page) -> None:
        """A tab of the user's window: its downloads go to their Downloads, and where it goes is
        noted (a site they sign in to there becomes one of theirs when the window closes)."""
        page.on("download", self._user_downloads.append)
        tab = id(page)

        def note(kind: str, url: str) -> None:
            c = self._contexts.get(key)
            if c is None or any(s.page is page for s in self._sessions.values()):
                return  # the window is gone, or it's a tab Abdoh reads in
            c.navigated = True
            steps = c.visits.setdefault(tab, [])
            if not steps or steps[-1] != (kind, url):
                steps.append((kind, url))
                del steps[:-MAX_TAB_STEPS]

        def navigated(frame) -> None:
            if frame.parent_frame is None:
                note("nav", frame.url)

        def requested(request) -> None:  # a form sent (a sign-in, most often)
            try:
                main = request.frame.parent_frame is None
            except Exception:  # a service worker's request: no page
                return
            if main and request.method == "POST" and request.is_navigation_request():
                note("post", request.url)

        page.on("framenavigated", navigated)
        page.on("request", requested)

    def _window_closed(self, key: str) -> None:
        c = self._contexts.get(key)
        if c is not None and not c.headless:
            self._contexts.pop(key, None)
            for sid in list(c.sessions):
                self._sessions.pop(sid, None)
            log.info("Abdoh's browser window was closed")
            self._keep_session_cookies(c, c.session_cookies)
            for failed in [f for f in self._sign_in_failed if f[0] == key]:
                del self._sign_in_failed[failed]  # they may have signed in (or saved it) there
            self._closed_windows.append((Path(key), list(c.visits.values())))

    def close_interactive(self, profile_dir: Path | None = None) -> None:
        if self._thread is None or not self._thread.is_alive():
            return

        def work() -> None:
            keys = (
                [str(Path(profile_dir).resolve())]
                if profile_dir is not None
                else list(self._contexts)
            )
            for key in keys:
                c = self._contexts.get(key)
                if c is not None and not c.headless:
                    self._close_context(key)

        try:
            self._call(work, timeout=20.0)
        except Exception:
            log.debug("Couldn't close Abdoh's browser window", exc_info=True)

    # ----- sessions: reading -----

    def open_app(self, profile_dir: Path, url: str, on_change: Callable[[], None]) -> AppTab:
        """An app's page (chat_apps/web.py), opened at `url` and kept open; the page calls
        `window.abdohChanged()` when something in it changed, and `on_change()` runs (on the
        worker: it should only note it)."""
        key = str(Path(profile_dir).resolve())

        def work() -> AppTab:
            c = self._contexts.get(key)
            if c is None:
                Path(key).mkdir(parents=True, exist_ok=True)
                ctx = self._launch(Path(key), headless=True)
                c = self._contexts[key] = _Context(ctx, headless=True, profile_dir=Path(key),
                                                   app=True)  # fmt: skip
                ctx.expose_binding("abdohChanged", lambda source, *args: on_change())
            try:
                page = c.ctx.pages[0] if c.ctx.pages else c.ctx.new_page()
                if not page.url.startswith(url):
                    page.goto(url, wait_until="domcontentloaded", timeout=60_000)
            except Exception:  # (no internet) no browser stays open behind a page that didn't come
                self._close_context(key)
                raise
            return AppTab(self, key, url)

        return self._call(work, timeout=90.0)

    def open_session(self, profile_dir: Path, *, allowed_origins: list[str] = (),
                     read_only: bool = True, use_interactive: bool = False,
                     download_dir: Path | None = None) -> str:  # fmt: skip
        key = str(Path(profile_dir).resolve())

        def work() -> str:
            c = self._contexts.get(key)
            if c is not None and c.app:
                raise ProfileBusy("That profile is an app's own page.")
            if c is not None and not c.headless and not use_interactive:
                raise ProfileBusy("Abdoh's browser window is open on this profile.")
            if c is None:
                ctx = self._launch(Path(key), headless=True)
                c = self._contexts[key] = _Context(ctx, headless=True, profile_dir=Path(key))
                # Every request of a headless browser goes through its session's rules; a tab
                # nobody opened (a link with target=_blank) gets nothing.
                ctx.route("**/*", lambda route: self._route(key, route))
            else:
                c.idle_since = 0.0
            reuse = c.headless and not c.sessions and c.ctx.pages
            page = c.ctx.pages[0] if reuse else c.ctx.new_page()
            sid = secrets.token_hex(6)
            s = _Session(key, page, list(allowed_origins), read_only, download_dir,
                         can_sign_in=c.headless)  # fmt: skip
            if not c.headless:  # a tab in the user's window: only this tab is Abdoh's
                page.route("**/*", lambda route: self._check(s, route))
            c.sessions.add(sid)
            self._sessions[sid] = s
            self._watch_tab(sid, s, page)
            return sid

        return self._call(work, timeout=90.0)

    def _watch_tab(self, sid: str, s: _Session, page) -> None:
        """A tab of a session: its downloads, message boxes, and the tabs it opens (they become
        the one Abdoh works in, until they close)."""

        def ours() -> bool:  # (a headless browser's tab is used again by the next session)
            return self._sessions.get(sid) is s

        def dialog(box) -> None:
            if not ours():
                return
            yes = box.type in ("beforeunload", "alert") or (s.approved and box.type == "confirm")
            if box.type != "beforeunload":
                answer = "" if box.type == "alert" else " (answered yes)" if yes else (
                    " (answered no: that needs the user's OK)")  # fmt: skip
                s.said.append(f"The page said “{str(box.message)[:300]}”{answer}.")
            box.accept() if yes else box.dismiss()

        def closed(gone) -> None:
            if gone in s.pages:
                s.pages.remove(gone)
            if ours() and s.page == gone and s.pages:
                s.page = s.pages[-1]
                s.said.append("The tab closed; this is the one before it.")

        def opened(tab) -> None:
            if not ours():
                return
            if len(s.pages) >= MAX_TABS:
                tab.close()
                return
            c = self._contexts.get(s.key)
            if c is None or not c.headless:  # in the user's window: under Abdoh's rules too
                tab.route("**/*", lambda route: self._check(s, route))
            s.pages.append(tab)
            s.page = tab
            self._watch_tab(sid, s, tab)

        page.on("download", lambda d: s.downloads.append(d) if ours() else None)
        page.on("dialog", dialog)
        page.on("popup", opened)
        page.on("close", closed)

    def _route(self, key: str, route) -> None:
        mine = [s for s in self._sessions.values() if s.key == key]
        try:
            page = route.request.frame.page
        except Exception:  # a service worker's request, or a tab that's only just opening
            page = None
        s = next((s for s in mine if page is not None and page in s.pages), None)
        if s is None:  # a tab that what Abdoh just did opens (it may hide who opened it)
            s = next((s for s in mine if s.acting), None)
        if s is None:
            route.abort()
            return
        self._check(s, route)

    @staticmethod
    def _check(s: _Session, route) -> None:
        req = route.request
        navigation = req.is_navigation_request()
        if (
            s.can_sign_in
            and s.read_only
            and not navigation
            and req.resource_type in HEADLESS_SKIP_RESOURCES
        ):
            route.abort()
            return
        allowed, read_only = s.allowed, s.read_only
        if s.signing_in > time.monotonic():  # Abdoh's own code signs in: the site's sign-in
            origin = normalize_origin(req.url)  # pages, and the forms sent there and back
            if (navigation and is_login_url(req.url) and origin not in s.allowed
                    and origin not in s.login_origins):  # fmt: skip
                s.login_origins.append(origin)
            allowed, read_only = [*s.allowed, *s.login_origins], False
        try:
            in_frame = getattr(req.frame, "parent_frame", None) is not None
        except Exception:
            in_frame = False
        ok, reason = check_request(req.url, req.method, is_navigation=navigation,
                                   resource_type=req.resource_type, allowed_origins=allowed,
                                   read_only=read_only, in_frame=in_frame)  # fmt: skip
        if ok:
            route.continue_()
            return
        if reason == "needs_login":
            s.login_hits.append(req.url)
        elif navigation or req.method.upper() != "GET":
            if reason == "read_only_blocked" and req.resource_type in ("fetch", "xhr"):
                s.held_back = True
            s.blocked.append(f"{reason}: {req.method} {req.url[:120]}")
        if navigation and s.acting:
            route.abort("aborted")  # (stays on the page it's on, not on an error page)
        else:
            route.abort()

    def _session(self, sid: str) -> _Session:
        s = self._sessions.get(sid)
        if s is None:
            raise SessionEnded("That browser session has ended (the window may have opened).")
        s.used = time.monotonic()
        return s

    def _read(self, s: _Session, screenshot: bool = False) -> PageSnapshot:
        page = s.page
        saved = self._save_downloads(s)
        raw = None
        for attempt in (1, 2):
            try:
                raw = page.evaluate(_SNAPSHOT_JS)
                break
            except Exception as exc:  # it navigated while being read: once more when loaded
                if attempt == 2:
                    return PageSnapshot(url=page.url, downloads=saved,
                                        error=f"Couldn't read the page: {exc}")  # fmt: skip
                try:
                    page.wait_for_load_state("domcontentloaded", timeout=10_000)
                except Exception:
                    pass
        elements, whole = redact_snapshot(raw.get("elements") or [], raw.get("text") or "")
        text, rest = whole[: page_tools.TEXT_CHARS], whole[page_tools.TEXT_CHARS :]
        s.where = {e["id"]: page for e in elements if e.get("id")}
        parts = [rest, str(raw.get("shadow") or "")]
        front, writing = str(raw.get("front") or ""), str(raw.get("writing") or "")
        more = int(raw.get("more") or 0)
        for frame, _box in page_tools.frames(page):
            if len(elements) >= MAX_ELEMENTS:
                break
            try:
                inside = frame.evaluate(page_tools.snapshot_js(len(elements), MAX_ELEMENTS))
            except Exception:  # gone, or still loading
                continue
            found, words = redact_snapshot(inside.get("elements") or [], inside.get("text") or "")
            s.where.update({e["id"]: frame for e in found if e.get("id")})
            elements += found
            parts += [words, str(inside.get("shadow") or "")]
            front = front or str(inside.get("front") or "")
            writing = writing or str(inside.get("writing") or "")
            more += int(inside.get("more") or 0)
        rest = redact_snapshot([], "\n\n".join(p for p in parts if p.strip()))[1]
        for e in elements:
            e["written"] = bool(writing)
            value = page_tools.squash(e.get("value") or "")
            e["mine"] = bool(value) and any(value in typed for typed in s.typed)
        s.elements = elements
        said, s.said = " ".join(s.said), []
        title = str(raw.get("title") or "")
        wall = (
            "needs_login"
            if s.login_hits
            else detect_login_wall(
                page.url, title=title, text=text, has_password_input=bool(raw.get("hasPassword"))
            )
        )
        shot = ""
        if screenshot:
            try:
                shot = base64.b64encode(page.screenshot(type="png", scale="css")).decode("ascii")
            except Exception:
                log.debug("Couldn't take the browser's picture", exc_info=True)
        return PageSnapshot(url=page.url, title=title, text=text, elements=elements,
                            login_wall=wall, screenshot_b64=shot, downloads=saved,
                            sign_in=bool(raw.get("signIn")),
                            sign_out=bool(raw.get("signOut")), rest=rest, front=front,
                            writing=writing, more=more, said=said)  # fmt: skip

    def _save_downloads(self, s: _Session) -> list[str]:
        saved: list[str] = []
        while s.downloads:
            download = s.downloads.pop(0)
            if s.download_dir is None:
                download.cancel()
                continue
            try:
                target = _unique(s.download_dir, download.suggested_filename)
                download.save_as(str(target))
                saved.append(str(target))
            except Exception:
                log.warning("Couldn't save a download", exc_info=True)
        return saved

    @staticmethod
    def _open(s: _Session, url: str) -> Exception | None:
        """page.goto; once more when another navigation cut in: Chromium's own error page,
        which a blocked navigation leaves loading after it, or the page's own redirect (then
        what it went to is read). The error, or None."""
        for attempt in (1, 2):
            try:
                s.page.goto(url, wait_until="domcontentloaded", timeout=NAV_TIMEOUT_MS)
                return None
            except Exception as exc:
                cut_in = "interrupted by another navigation" in str(exc)
                if attempt == 2 or not cut_in or s.login_hits or s.blocked:
                    return exc
                try:
                    s.page.wait_for_load_state("domcontentloaded", timeout=5000)
                except Exception:
                    pass
                if not s.page.url.startswith("chrome-error:"):
                    return None  # it went on by itself: read where it is
        return None

    def _visit(self, s: _Session, url: str, wait_ms: int) -> PageSnapshot:
        s.login_hits.clear()
        s.blocked.clear()
        exc = self._open(s, url)
        if exc is not None:
            if s.login_hits:
                return PageSnapshot(url=s.login_hits[0], login_wall="needs_login")
            saved = self._save_downloads(s)  # a file link: Chromium downloads it
            if saved:
                return PageSnapshot(
                    url=url,
                    title="Downloaded",
                    downloads=saved,
                    text="Downloaded: " + ", ".join(Path(p).name for p in saved),
                )
            if s.blocked:
                return PageSnapshot(url=url, error=f"Not allowed: {s.blocked[0]}")
            return PageSnapshot(url=url, error=f"Couldn't open {url}: {exc}")
        if wait_ms > 0:
            try:
                s.page.wait_for_load_state("networkidle", timeout=min(wait_ms * 2, 2500))
            except Exception:
                pass  # pages that keep talking: read what's there
        if not s.read_only:  # a page to work on: wait until it has drawn itself
            page_tools.settle(s.page, 400, 4000)
        return self._read(s)

    def goto(self, sid: str, url: str, wait_ms: int = 1200) -> PageSnapshot:
        def work() -> PageSnapshot:
            s = self._session(sid)
            snap = self._visit(s, url, wait_ms)
            if snap.login_wall == "needs_login" and self._may_sign_in(s, url):
                if self._sign_in(s, url) == "ok":
                    snap = self._visit(s, url, wait_ms)
            return snap

        return self._call(work, timeout=NAV_TIMEOUT_MS / 1000 * 2 + SIGN_IN_SECONDS + 30)

    def sign_in(self, sid: str, url: str, element_id: int | None = None) -> PageSnapshot:
        def work() -> PageSnapshot:
            s = self._session(sid)
            outcome = "no"
            if self._may_sign_in(s, url):
                outcome = self._sign_in(s, url, find_way=True, element_id=element_id)
            if outcome == "ok":
                return self._visit(s, url, 1200)
            snap = self._read(s)
            return replace(snap, login_wall=snap.login_wall or "needs_login",
                           no_way_in=outcome == "noway")  # fmt: skip

        return self._call(work, timeout=NAV_TIMEOUT_MS / 1000 * 2 + SIGN_IN_SECONDS + 30)

    # ----- signing in with the password Edge keeps -----

    def _may_sign_in(self, s: _Session, url: str) -> bool:
        if not s.can_sign_in:
            return False  # the user's window: they're there
        site = (s.key, normalize_origin(url))
        failed = self._sign_in_failed.get(site, 0.0)
        return site not in self._asks_code and time.time() - failed > SIGN_IN_RETRY_SECONDS

    def _sign_in(self, s: _Session, url: str, find_way: bool = False,
                 element_id: int | None = None) -> str:  # fmt: skip
        """A background tab met a sign-in page. When Edge fills it in with the password it keeps
        for the site (the user let it save it in Abdoh's window), Abdoh's code presses Sign in
        (or Next, then Sign in): never the AI, and the password never leaves Edge. It stops at a
        CAPTCHA, a code (two-factor) or a form Edge didn't fill in. `find_way`: the page shows
        the site signed out, its sign-in is to be found first (`element_id`: the AI's pick).
        "ok" (signed in now), "no", "noway", "failed" or "code". A password that didn't work
        isn't tried again for hours (the account might lock), nor a way the AI picked; a site
        that asks for a code after it, not again at all (each try would send one)."""
        site = (s.key, normalize_origin(url))
        s.signing_in = time.monotonic() + SIGN_IN_SECONDS
        s.login_origins.clear()
        pressed: list[bool] = []
        try:
            outcome = self._press_sign_in(s, url, pressed, find_way, element_id)
        except Exception as exc:
            log.info("Couldn't sign in to %s by itself: %s", site[1], exc)
            outcome = "failed" if pressed else "no"
        finally:
            s.signing_in = 0.0
            s.login_hits.clear()
            s.blocked.clear()
        if outcome == "ok":
            log.info("Signed in to %s with the password Edge keeps", site[1])
        elif outcome == "code":
            log.info("%s asks for a code after the password: the user signs in there", site[1])
            self._asks_code.add(site)
        elif outcome == "failed" or element_id is not None:
            log.info("Signing in to %s by itself didn't work: the user signs in", site[1])
            self._sign_in_failed[site] = time.time()
        return outcome

    def _press_sign_in(self, s: _Session, url: str, pressed: list[bool], find_way: bool = False,
                       element_id: int | None = None) -> str:  # fmt: skip
        """How it went: "ok" (signed in), "no" (nothing pressed), "noway" (no way to the
        sign-in found), "failed" or "code" (it asks for one)."""
        page = s.page
        if s.login_hits:  # the sign-in page is another site's (the university's): go again
            s.login_hits.clear()
            s.blocked.clear()
            if self._open(s, url) is not None:
                return "no"
        elif find_way and not self._go_to_sign_in(s, element_id):
            return "noway"
        for _ in range(SIGN_IN_STEPS):
            form = self._filled_form(page)
            if not form.get("press") or form.get("code"):
                return "failed" if pressed else "no"  # nothing Edge filled in, or a code
            if self._read(s).login_wall == "captcha":
                return "failed" if pressed else "no"
            target = page.locator("[data-abdoh-signin]").first
            if form["press"] == "click":
                target.click(timeout=10_000)
            else:
                target.press("Enter", timeout=10_000)
            pressed.append(True)
            try:  # the form goes, and (signing in elsewhere) comes back to the site
                page.wait_for_timeout(1500)
                page.wait_for_load_state("domcontentloaded", timeout=NAV_TIMEOUT_MS)
                page.wait_for_load_state("networkidle", timeout=8000)
            except Exception:
                pass
            snap = self._read(s)
            if (not snap.login_wall and not snap.error and origin_allowed(snap.url, s.allowed)
                    and (snap.sign_out or not snap.sign_in)):  # fmt: skip
                return "ok"  # (not a page that still shows it signed out)
            if form.get("filled") or snap.login_wall == "captcha" or snap.error:
                try:  # the password didn't do it: once only
                    after = page.evaluate(_SIGN_IN_JS) or {}
                except Exception:
                    after = {}
                return "code" if after.get("code") else "failed"
        return "failed"

    def _go_to_sign_in(self, s: _Session, element_id: int | None) -> bool:
        """From a page showing the site signed out to its sign-in form: the element the AI
        picked, or what _WAY_IN_JS finds (the sign-in page, or the button opening its menu).
        Whether there was a way."""
        page = s.page
        if element_id is not None:
            if not any(e.get("id") == element_id for e in s.elements):
                return False
            page.locator(f'[data-abdoh-id="{element_id}"]').first.click(timeout=10_000)
        else:
            try:
                way = page.evaluate(_WAY_IN_JS) or {}
            except Exception:
                way = {}
            href = str(way.get("href") or "")
            if href and (origin_allowed(href, s.allowed) or is_login_url(href)):
                return self._open(s, href) is None
            if not way.get("click"):
                return False
            page.locator("[data-abdoh-signin]").first.click(timeout=10_000)
        try:
            page.wait_for_load_state("domcontentloaded", timeout=NAV_TIMEOUT_MS)
            page.wait_for_timeout(800)
        except Exception:
            pass
        return True

    @staticmethod
    def _filled_form(page) -> dict:
        """What _SIGN_IN_JS finds once Edge filled the form in (it takes a moment), or as it is
        after FILL_WAIT_SECONDS."""
        form: dict = {}
        for _ in range(int(FILL_WAIT_SECONDS / 0.4)):
            try:
                form = page.evaluate(_SIGN_IN_JS) or {}
            except Exception:  # still on its way to the sign-in page
                form = {}
            if form.get("filled"):
                break
            page.wait_for_timeout(400)
        return form

    def element_for(self, sid: str, action: dict) -> dict | None:
        return self._call(lambda: self._element_for(self._session(sid), action))

    @staticmethod
    def _element_for(s: _Session, action: dict) -> dict | None:
        if action.get("id") is not None:
            return next((e for e in s.elements if e.get("id") == action["id"]), None)
        try:
            if str(action.get("action") or "").lower() == "click_at":
                return page_tools.element_at(s.page, float(action["x"]), float(action["y"]))
            return page_tools.focused(s.page)
        except Exception:
            log.debug("Couldn't see what an action is about", exc_info=True)
            return None

    def _element_to_act_on(self, s: _Session, action: dict) -> dict | None:
        """The element, and after the user's yes the very one they said yes to: the page may have
        changed while they thought about it. Raises LookupError when it isn't there."""
        if not action.get("approved") or not action.get("label"):
            return self._element_for(s, action)
        if action.get("id") is not None:
            self._read(s)
            element = page_tools.same_element(s.elements, action)
        else:
            element = self._element_for(s, action)
            if (element or {}).get("label") != action["label"]:
                element = None
        if element is None:
            raise LookupError(f"“{action['label']}” isn't there as it was: the page changed.")
        return element

    def act(self, sid: str, action: dict, wait_ms: int = 350) -> PageSnapshot:
        def work() -> PageSnapshot:
            s = self._session(sid)
            kind = str(action.get("action") or "").lower()
            try:
                element = self._element_to_act_on(s, action)
            except LookupError as exc:
                return replace(self._read(s), error=str(exc))
            verdict, why = action_verdict(action, element, s.read_only)
            if verdict == "blocked" or (verdict == "approval" and not action.get("approved")):
                return PageSnapshot(url=s.page.url, elements=s.elements,
                                    error=why or "Not allowed without your OK.")  # fmt: skip
            s.login_hits.clear()
            s.blocked.clear()
            s.acting, s.approved = True, bool(action.get("approved"))
            error = ""
            try:
                self._do(s, kind, action, element)
                self._let_it_finish(s, wait_ms)
            except Exception as exc:
                if not s.login_hits:
                    error = f"Couldn't {kind}: {str(exc).split('Call log:')[0].strip()[:600]}"
            finally:
                s.acting = s.approved = False
            if s.login_hits:
                return PageSnapshot(url=s.login_hits[0], login_wall="needs_login")
            self._leave_empty_tab(s)
            elsewhere = next((b for b in s.blocked if ": GET" in b), "")
            if not error and elsewhere and not s.read_only:
                error = f"It leads to another website, which isn't opened here ({elsewhere})."
            before, snap = s.words, self._read(s)
            s.words = snap.text + snap.rest
            if (kind == "scroll" and not action.get("up") and not error
                    and s.read_only and s.held_back and s.words == before):  # fmt: skip
                snap = replace(snap, said=f"{snap.said} {NO_MORE_READING}".strip())
            return replace(snap, error=error or snap.error)

        return self._call(work, timeout=150.0)

    @staticmethod
    def _let_it_finish(s: _Session, wait_ms: int) -> None:
        for _ in range(2):  # (twice when the tab closed meanwhile, or another opened)
            page = s.page
            page_tools.settle(page, 250, 2500)
            try:
                page.wait_for_timeout(min(max(wait_ms, 0), 4000))
            except Exception:
                pass
            if s.page == page:
                return

    @staticmethod
    def _leave_empty_tab(s: _Session) -> None:
        """A tab that opened and wasn't allowed to go anywhere closes again."""
        if len(s.pages) > 1 and s.page.url in ("", "about:blank"):
            empty = s.pages.pop()
            s.page = s.pages[-1]
            try:
                empty.close()
            except Exception:
                pass

    def _do(self, s: _Session, kind: str, action: dict, element: dict | None) -> None:
        """One action on the page, already allowed."""
        page = s.page
        text = str(action.get("text") or "")
        if kind == "wait":
            page.wait_for_timeout(min(int(action.get("ms") or 1500), 8000))
            return
        if kind == "click_at":
            page.mouse.click(float(action["x"]), float(action["y"]))
            return
        numbered = action.get("id") is not None
        if element is None and (numbered or kind not in ("scroll", "press")):
            if kind in ("type", "fill") and not numbered:
                raise LookupError("the cursor isn't in a field: click into it first.")
            raise LookupError(f"there's no element {action.get('id')} on the page.")
        target = None
        if numbered:
            frame = s.where.get(element["id"], page)
            target = frame.locator(f'[data-abdoh-id="{element["id"]}"]').first
        if kind == "scroll":
            far = abs(int(action.get("dy") or 700))
            if target is not None:
                target.scroll_into_view_if_needed(timeout=5000)
                target.hover(timeout=5000)
            else:
                page.mouse.move(*page.evaluate(page_tools.MIDDLE_JS))
            up = action.get("up") or int(action.get("dy") or 1) < 0
            page.mouse.wheel(0, -far if up else far)
        elif kind in ("type", "fill"):
            s.typed.append(page_tools.squash(text))
            if target is not None:
                page_tools.put_text(page, target, element, text, bool(action.get("replace")))
                return
            if action.get("replace"):
                page.keyboard.press("ControlOrMeta+A")
            page_tools.type_keys(page, text)
        elif kind == "select":
            if element.get("tag") != "select":
                raise LookupError("it isn't a plain list: click it, then the option.")
            try:
                target.select_option(label=text, timeout=5000)
            except Exception:
                target.select_option(value=text, timeout=3000)
        elif kind == "press":
            key = str(action.get("key") or "Enter")
            target.press(key, timeout=10_000) if target is not None else page.keyboard.press(key)
        elif kind == "hover":
            target.hover(timeout=8000)
        elif kind == "upload":
            path = Path(str(action.get("path") or "")).expanduser()
            if not path.is_file():
                raise LookupError(f"there's no file {path}.")
            if element.get("tag") == "input" and element.get("input_type") == "file":
                target.set_input_files(str(path), timeout=10_000)
            else:
                with page.expect_file_chooser(timeout=8000) as chooser:
                    page_tools.click(target)
                chooser.value.set_files(str(path))
        elif kind == "download":
            with page.expect_download(timeout=30_000) as info:
                page_tools.click(target)
            if info.value not in s.downloads:  # the page's listener has it already
                s.downloads.append(info.value)
        elif kind in ("click", "submit", "check", "uncheck"):
            page_tools.click(target)
        else:
            raise LookupError("there's no such action.")

    def snapshot(self, sid: str, screenshot: bool = False) -> PageSnapshot:
        return self._call(lambda: self._read(self._session(sid), screenshot=screenshot))

    def _close_session_now(self, sid: str) -> None:
        s = self._sessions.pop(sid, None)
        if s is None:
            return
        c = self._contexts.get(s.key)
        if c is not None:
            c.sessions.discard(sid)
        try:
            if c is not None and c.headless and not c.sessions:
                # Keep the headless browser warm for fast follow-ups (closed on idle TTL or when
                # open_interactive opens the user's window). Persist refreshed session cookies now.
                try:
                    self._keep_session_cookies(c, _session_only(c.ctx.cookies()))
                except Exception:
                    pass
                pages = list(getattr(c.ctx, "pages", ()) or ())
                for extra in pages[1:]:
                    try:
                        extra.close()
                    except Exception:
                        pass
                c.idle_since = time.monotonic()
            else:
                for page in list(s.pages):
                    page.close()
        except Exception:
            pass

    def close_session(self, sid: str) -> None:
        if self._thread is None or not self._thread.is_alive():
            return
        try:
            self._call(lambda: self._close_session_now(sid), timeout=20.0)
        except Exception:
            log.debug("Couldn't close a browser session", exc_info=True)

    # ----- Chromium, when there's no Edge or Chrome -----

    def install_chromium(self, on_progress: Callable[[str], None] | None = None) -> dict:
        """Download Chromium with Playwright's own driver (works in the built app, which can't
        run pip or `python -m playwright`)."""
        try:
            from playwright._impl._driver import compute_driver_executable, get_driver_env
        except ImportError:
            return {"ok": False, "error": "Playwright isn't installed."}
        try:
            node, cli = compute_driver_executable()
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        env = get_driver_env()
        env["PLAYWRIGHT_BROWSERS_PATH"] = str(self._browsers_dir)
        self._browsers_dir.mkdir(parents=True, exist_ok=True)
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            proc = subprocess.Popen([node, cli, "install", "chromium"], stdout=subprocess.PIPE,  # noqa: S603
                                    stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                    errors="replace", env=env, creationflags=flags)  # fmt: skip
        except OSError as exc:
            return {"ok": False, "error": str(exc)}
        last = ""
        for line in proc.stdout or []:
            line = line.strip()
            if line:
                last = line
                if on_progress is not None:
                    on_progress(line)
        code = proc.wait()
        return {"ok": True} if code == 0 else {"ok": False, "error": last or f"exit {code}"}

    def close(self) -> None:
        with self._start_lock:
            if self._closed:
                return
            self._closed = True
            thread = self._thread
        if thread is not None and thread.is_alive():
            self._queue.put(None)
            thread.join(timeout=15.0)


# ----- what the rest of Abdoh uses -----


class BrowserSession:
    """One tab Abdoh reads in for a site (`BrowserManager.session`). Keeps the site's sign-in
    status up to date, and never leaves the site's own addresses."""

    def __init__(self, manager: BrowserManager, site: Site, sid: str, read_only: bool):
        self.manager = manager
        self.site = site
        self.sid = sid
        self.read_only = read_only
        self.last: PageSnapshot | None = None
        now = manager.vault.get(site.id)  # (signed in in the window since `site` was read)
        self.account = site.account or bool(now and now.account)
        self.ai_may_help = False  # a background read: the AI may point at a site's Log in

    def _seen(self, snap: PageSnapshot) -> PageSnapshot:
        vault = self.manager.vault
        if snap.login_wall:
            vault.set_login_status(self.site.id, "needs_login")
        elif not snap.error and snap.url.startswith("http"):
            vault.set_login_status(self.site.id, "ok")
            if snap.sign_out and not self.account:  # signed in: what that looks like here
                vault.set_account(self.site.id)
                self.account = True
        self.last = snap
        return snap

    def _signed_out(self, snap: PageSnapshot) -> bool:
        """The page came, but signed out: it shows a way to sign in and none to sign out, on a
        site the user has an account on (the CMS's course list, signed out)."""
        return (self.account and not snap.login_wall and not snap.error and snap.sign_in
                and not snap.sign_out)  # fmt: skip

    def _sign_in_again(self, url: str) -> PageSnapshot:
        """Signed out on a page that shows anyway: Abdoh's code finds the way to the sign-in
        and signs in with what Edge keeps; when it finds no way, the AI may point at it (only
        that: it never sees a password). Still signed out: needs_login."""
        backend = self.manager.backend
        snap = backend.sign_in(self.sid, url)
        pick = self.manager.find_sign_in
        if snap.no_way_in and self.ai_may_help and pick is not None:
            try:
                choice = pick(self.site, snap)
            except Exception:
                log.warning("Couldn't ask where %s's sign-in is", self.site.name, exc_info=True)
                choice = None
            if choice:
                snap = backend.sign_in(self.sid, url, element_id=choice)
        if self._signed_out(snap):
            snap = replace(snap, login_wall="needs_login")
        return snap

    def goto(self, url: str) -> PageSnapshot:
        url = str(url or "").strip() or self.site.url
        ours = origin_allowed if self.read_only else same_site
        if not ours(url, self.site.allowed_origins):
            return PageSnapshot(url=url, error=f"{url} isn't part of {self.site.name}.")
        snap = self.manager.backend.goto(self.sid, url)
        if self._signed_out(snap):
            log.info("%s shows you signed out: signing in again", self.site.name)
            snap = self._sign_in_again(url)
        return self._seen(snap)

    def act(self, action: dict) -> PageSnapshot:
        return self._seen(self.manager.backend.act(self.sid, action))

    def element_for(self, action: dict) -> dict | None:
        return self.manager.backend.element_for(self.sid, action)

    def snapshot(self, screenshot: bool = False) -> PageSnapshot:
        return self._seen(self.manager.backend.snapshot(self.sid, screenshot=screenshot))

    def close(self) -> None:
        self.manager.backend.close_session(self.sid)


class BrowserManager:
    """The sites (SiteVault), the browser (BrowserBackend), and where downloads go.

    `on_change(kind, value)`: tell the window ("browser_status" when a window opens or closes).
    `on_window_closed(profile, site ids)`: the user closed Abdoh's window on that profile, having
    signed in to those sites there (a thread of its own: it may use the browser).
    `find_sign_in(site, snapshot)`: the number of the element that opens the site's sign-in on
    a page showing it signed out, or None (the AI, when the code found no way)."""

    def __init__(self, app_dir: Path, backend: BrowserBackend | None = None,
                 on_window_closed: Callable[[str, list[str]], None] | None = None,
                 on_change: Callable[[str, Any], None] | None = None):  # fmt: skip
        self.app_dir = Path(app_dir)
        self.vault = SiteVault(self.app_dir)
        self.downloads_dir = user_downloads()  # what a task downloads goes where theirs do
        self.backend = backend or PlaywrightBackend(self.app_dir / "browser" / "chromium")
        self.backend.on_interactive_closed = self._window_closed
        self.backend.load_session_cookies = self._load_cookies
        self.backend.save_session_cookies = self._save_cookies
        self.on_window_closed = on_window_closed
        self.on_change = on_change or (lambda kind, value: None)
        self.find_sign_in: Callable[[Site, PageSnapshot], int | None] | None = None
        self._active: dict[str, str] = {}  # what Abdoh reads now, by session
        self._lock = threading.Lock()

    # ----- the window -----

    def status(self) -> dict:
        profiles = {s.profile for s in self.vault.list_sites()} | {"general"}
        open_now = any(self.backend.is_interactive_open(self.vault.profiles_root / p)
                       for p in profiles)  # fmt: skip
        with self._lock:
            active = next(iter(self._active.values()), "")
        return {**self.backend.available(), "interactive_open": open_now, "busy": bool(active),
                "active_task": active, "sites_count": len(self.vault.list_sites())}  # fmt: skip

    def open_interactive(self, url: str = "", profile: str = "") -> dict:
        """Open (or bring up) Abdoh's window, at `url` when given. A new address becomes one
        of the sites ("Ask first"); whether it's signed in shows at the next check."""
        target = str(url or "").strip()
        site: Site | None = None
        if target:
            if "://" not in target:
                target = "https://" + target
            site = self.vault.get(target) or self.vault.register(
                target, profile=profile or "general"
            )
            if site.trust == "blocked":
                return {"ok": False, "error": f"{site.name} is blocked in Abdoh's browser."}
        avail = self.backend.available()
        if not avail.get("playwright"):
            return {"ok": False, "error": "Playwright isn't installed: run pip install -e ."}
        if not avail.get("ready"):
            return {
                "ok": False,
                "needs_download": True,
                "error": "Abdoh's browser needs Chromium: install it on the Browser page.",
            }
        pdir = self.vault.profile_dir(profile or (site.profile if site else "general"))
        res = self.backend.open_interactive(pdir, url=target)
        self.on_change("browser_status", self.status())
        return {**res, "site": site.to_dict() if site else None}

    def hand_over(self, site: Site, url: str) -> dict:
        """Open the window at the page that wants the user (else at the site)."""
        known = self.vault.get(url) if url else None
        here = known is not None and known.id == site.id
        return self.open_interactive(url if here else site.url, site.profile)

    def past_it(self, site: Site, signing_in: bool = False) -> bool | None:
        """Whether the window shows the site again, without a CAPTCHA or a sign-in (None: the
        user closed it). A sign-in may be on an address of its own (Google, a university's)."""
        pages = self.backend.window_pages(self.vault.profile_dir(site.profile))
        if pages is None:
            return None
        mine = [wall for url, wall in pages
                if same_site(url, [site.url]) or (signing_in and wall)]  # fmt: skip
        return bool(mine) and not any(mine)

    def _load_cookies(self, profile_dir: Path) -> list:
        state = self.vault.load_encrypted_state(Path(profile_dir).name) or {}
        cookies = state.get("cookies")
        return cookies if isinstance(cookies, list) else []

    def _save_cookies(self, profile_dir: Path, cookies: list) -> None:
        self.vault.save_encrypted_state(Path(profile_dir).name, {"cookies": cookies})

    def _window_closed(self, profile_dir: Path, tabs: list | None = None) -> None:
        """The user closed the window. A site they signed in to there (searched for it, signed
        in) becomes one of theirs, if it wasn't; `on_window_closed(profile, those sites' ids)`."""
        name = Path(profile_dir).name
        signed_in: list[str] = []
        for url in signed_in_pages(tabs or []):
            try:
                site = self.vault.get(url) or self.vault.register(url, profile=name)
            except ValueError:
                continue
            if site.profile == name and site.trust != "blocked" and site.id not in signed_in:
                signed_in.append(site.id)
                self.vault.set_account(site.id)
        if signed_in:
            log.info("Signed in to %s in Abdoh's window", ", ".join(signed_in))
        self.on_change("browser_status", self.status())
        if self.on_window_closed is not None:
            threading.Thread(target=self.on_window_closed, args=(name, signed_in), daemon=True,
                             name="abdoh-browser-closed").start()  # fmt: skip

    def clear_session(self, site_id: str) -> bool:
        """Sign out of a site's profile: its window closes first (Chromium holds the files)."""
        site = self.vault.get(site_id)
        if site is not None:
            self.backend.close_interactive(self.vault.profile_dir(site.profile))
        return self.vault.clear_session(site_id)

    # ----- reading -----

    @contextmanager
    def session(self, site: Site, *, read_only: bool = True, use_interactive: bool = False,
                task: str = "") -> Iterator[BrowserSession]:  # fmt: skip
        """A tab to read `site` in. Raises ProfileBusy when the window has its profile open
        (and `use_interactive` isn't set) and PermissionError for a blocked site."""
        if site.trust == "blocked":
            raise PermissionError(f"{site.name} is blocked in Abdoh's browser.")
        read_only = True if site.trust == "read_only" else bool(read_only)
        sid = self.backend.open_session(self.vault.profile_dir(site.profile),
                                        allowed_origins=site.allowed_origins,
                                        read_only=read_only, use_interactive=use_interactive,
                                        download_dir=self.downloads_dir)  # fmt: skip
        session = BrowserSession(self, site, sid, read_only)
        with self._lock:
            self._active[sid] = task or f"Reading {site.name}"
        self.on_change("browser_status", self.status())
        try:
            yield session
        finally:
            with self._lock:
                self._active.pop(sid, None)
            session.close()
            self.on_change("browser_status", self.status())

    def read_pages(self, site: Site, urls: list[str] | None = None) -> dict:
        """Read pages of a site in one browser start: {"ok", "pages"} or why not ("deferred",
        "needs_login", "error")."""
        urls = [u for u in (urls or [site.url]) if u] or [site.url]
        try:
            with self.session(site, task=f"Checking {site.name}") as s:
                s.ai_may_help = True
                pages = []
                for url in urls:
                    snap = s.goto(url)
                    if snap.login_wall:
                        return {"ok": False, "needs_login": True, "url": snap.url,
                                "reason": snap.login_wall}  # fmt: skip
                    if snap.error:
                        return {"ok": False, "error": snap.error, "url": url}
                    pages.append(snap)
                return {"ok": True, "pages": pages}
        except ProfileBusy as e:
            return {"ok": False, "deferred": True, "error": str(e)}
        except PermissionError as e:
            return {"ok": False, "error": str(e)}

    def fetch(self, url_or_site: str) -> dict:
        """One page, read-only: {"ok", "snapshot", "site"} or why not."""
        site = self.vault.find(url_or_site)
        if site is None:
            if not normalize_origin(url_or_site):
                return {"ok": False, "error": f"Unknown site or address: {url_or_site}"}
            site = self.vault.register(url_or_site)
        url = url_or_site if normalize_origin(url_or_site) and "://" in url_or_site else site.url
        res = self.read_pages(site, [url])
        out = {k: v for k, v in res.items() if k != "pages"}
        if res.get("ok"):
            out["snapshot"] = res["pages"][0]
        out["site"] = (self.vault.get(site.id) or site).to_dict()
        return out

    def close(self) -> None:
        self.backend.close()
