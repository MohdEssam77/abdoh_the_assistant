"""A fake browser for the tests of Abdoh's own browser (no Playwright, no network)."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

from abdoh.browser.engine import BrowserBackend, PageSnapshot, ProfileBusy, SessionEnded
from abdoh.browser.policy import action_verdict


class FakeBackend(BrowserBackend):
    """Pages by address. A click on an element numbered in `links[(url, id)]` opens that address.
    Counts the headless browser starts (`launches`) and records what was done (`acts`)."""

    def __init__(self, pages: dict[str, PageSnapshot] | None = None):
        self.pages = dict(pages or {})
        self.links: dict[tuple[str, int], str] = {}
        self.files: dict[tuple[str, int], str] = {}  # (page, element) -> the file it downloads
        self.interactive: set[str] = set()
        self.sessions: dict[str, dict] = {}
        self.opened: list[tuple[Path, str]] = []
        self.launches = 0
        self.acts: list[dict] = []
        self.visits: list[str] = []
        self.closed = False
        self.on_interactive_closed = None
        # Signing in from a page showing the site signed out: way_in[url] is None when Abdoh's
        # code finds the way, or the element only the AI finds; signed_in[url] is the page after.
        self.way_in: dict[str, int | None] = {}
        self.signed_in: dict[str, PageSnapshot] = {}
        self.sign_ins: list[tuple[str, int | None]] = []

    def available(self) -> dict:
        return {"playwright": True, "channel": "msedge", "ready": True, "needs_download": False}

    @staticmethod
    def _key(profile_dir: Path) -> str:
        return str(Path(profile_dir).resolve())

    def open_interactive(self, profile_dir: Path, url: str = "") -> dict:
        self.interactive.add(self._key(profile_dir))
        self.opened.append((Path(profile_dir), url))
        return {"ok": True, "url": url or "about:blank", "reused": False}

    def close_interactive(self, profile_dir: Path | None = None) -> None:
        if profile_dir is None:
            self.interactive.clear()
        else:
            self.interactive.discard(self._key(profile_dir))

    def user_closes_window(self, profile_dir: Path, tabs: list | None = None) -> None:
        """`tabs`: what each tab went through, [("nav" or "post", url), ...]."""
        self.interactive.discard(self._key(profile_dir))
        if self.on_interactive_closed is not None:
            self.on_interactive_closed(Path(profile_dir), tabs or [])

    def window_pages(self, profile_dir: Path):
        if self._key(profile_dir) not in self.interactive:
            return None
        url = self.opened[-1][1]
        return [(url, self._page(url).login_wall)]

    def is_interactive_open(self, profile_dir: Path) -> bool:
        return self._key(profile_dir) in self.interactive

    def open_session(self, profile_dir, *, allowed_origins=(), read_only=True,
                     use_interactive=False, download_dir=None) -> str:  # fmt: skip
        key = self._key(profile_dir)
        if key in self.interactive and not use_interactive:
            raise ProfileBusy("Abdoh's browser window is open on this profile.")
        if key not in self.interactive and not any(s["key"] == key for s in self.sessions.values()):
            self.launches += 1
        sid = f"s{len(self.sessions) + self.launches}-{len(self.acts)}"
        self.sessions[sid] = {"key": key, "url": "", "read_only": read_only, "elements": [],
                              "download_dir": download_dir}  # fmt: skip
        return sid

    def _page(self, url: str) -> PageSnapshot:
        snap = self.pages.get(url) or PageSnapshot(url=url, title="Page", text=f"Text of {url}")
        return replace(snap, elements=[dict(e) for e in snap.elements])

    def goto(self, sid: str, url: str, wait_ms: int = 1200) -> PageSnapshot:
        s = self.sessions[sid]
        self.visits.append(url)
        snap = self._page(url)
        s["url"], s["elements"] = url, snap.elements
        return snap

    def act(self, sid: str, action: dict, wait_ms: int = 800) -> PageSnapshot:
        if sid not in self.sessions:
            raise SessionEnded("That browser session has ended (the window may have opened).")
        s = self.sessions[sid]
        self.acts.append(dict(action))
        element = next((e for e in s["elements"] if e.get("id") == action.get("id")), None)
        verdict, why = action_verdict(action, element, s["read_only"])
        if verdict == "blocked" or (verdict == "approval" and not action.get("approved")):
            return replace(self._page(s["url"]), error=why or "Not allowed")
        file = self.files.get((s["url"], action.get("id")))
        if action.get("action") == "download" and file:  # nothing written: just where it went
            saved = str(Path(s["download_dir"] or ".") / file)
            return replace(self._page(s["url"]), downloads=[saved])
        target = self.links.get((s["url"], action.get("id")))
        return self.goto(sid, target) if target else self._page(s["url"])

    def snapshot(self, sid: str, screenshot: bool = False) -> PageSnapshot:
        snap = self._page(self.sessions[sid]["url"])
        return replace(snap, screenshot_b64="c2hvdA==") if screenshot else snap

    def sign_in(self, sid: str, url: str, element_id: int | None = None) -> PageSnapshot:
        self.sign_ins.append((url, element_id))
        works = url in self.way_in and self.way_in[url] == element_id
        if works and url in self.signed_in:
            self.pages[url] = self.signed_in[url]
            return self.goto(sid, url)
        snap = self._page(self.sessions[sid]["url"] or url)
        no_way = element_id is None and self.way_in.get(url, -1) is not None
        return replace(snap, login_wall=snap.login_wall or "needs_login", no_way_in=no_way)

    def close_session(self, sid: str) -> None:
        self.sessions.pop(sid, None)

    def install_chromium(self, on_progress=None) -> dict:
        if on_progress:
            on_progress("100%")
        return {"ok": True}

    def close(self) -> None:
        self.closed = True


class FakeBrain:
    """Answers in turn; counts its conversations of their own (apart)."""

    def __init__(self, replies: list[str]):
        self.replies = list(replies)
        self.prompts: list[str] = []
        self.apart_calls = 0
        self.inside = 0

    @contextmanager
    def apart(self, seconds: float):
        self.apart_calls += 1
        self.inside += 1
        try:
            yield
        finally:
            self.inside -= 1

    def stream(self, prompt: str, image=None):
        assert self.inside, "the browser agent asks only in a conversation of its own"
        self.prompts.append(prompt)
        yield self.replies.pop(0) if self.replies else '{"action": "done", "summary": "ok"}'
