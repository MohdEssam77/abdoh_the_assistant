"""Unit tests for Abdoh's dedicated-thread browser engine and manager (Story 226)."""

from pathlib import Path

from abdoh.browser.engine import BrowserBackend, BrowserManager, PageSnapshot


class FakeBrowserBackend(BrowserBackend):
    def __init__(self, responses: dict[str, PageSnapshot] | None = None):
        self.responses = dict(responses or {})
        self.opened: list[tuple[Path, str]] = []
        self.fetches: list[dict] = []
        self.interactive: set[str] = set()
        self.closed = False

    def available(self) -> dict:
        return {"playwright": True, "channel": "msedge", "ready": True, "needs_download": False}

    def open_interactive(self, profile_dir: Path, url: str = "") -> dict:
        self.interactive.add(str(profile_dir.resolve()))
        self.opened.append((profile_dir, url))
        return {"ok": True, "url": url or "about:blank", "reused": len(self.opened) > 1}

    def close_interactive(self, profile_dir: Path | None = None) -> None:
        if profile_dir is None:
            self.interactive.clear()
        else:
            self.interactive.discard(str(profile_dir.resolve()))

    def is_interactive_open(self, profile_dir: Path) -> bool:
        return str(profile_dir.resolve()) in self.interactive

    def fetch_page(self, profile_dir: Path, url: str, **kwargs) -> PageSnapshot:
        self.fetches.append({"profile_dir": profile_dir, "url": url, **kwargs})
        if self.is_interactive_open(profile_dir):
            return PageSnapshot(url=url, deferred=True, error="Interactive window open")
        return self.responses.get(url, PageSnapshot(url=url, title="OK", text="Hello CMS"))

    def install_chromium(self, on_progress=None) -> dict:
        if on_progress:
            on_progress("100%")
        return {"ok": True}

    def close(self) -> None:
        self.closed = True


def test_browser_manager_interactive_open_deferral_and_login_wall(tmp_path):
    url = "https://cms.sic.saarland/ml26"
    backend = FakeBrowserBackend({url: PageSnapshot(url=url, title="ML26", text="Sheet 1 due Fri")})
    mgr = BrowserManager(tmp_path, backend=backend)

    # Opening interactively registers the site and marks it ok
    opened = mgr.open_interactive(url, profile="university")
    assert opened["ok"] is True
    assert opened["site"]["login_status"] == "ok"
    assert mgr.status()["interactive_open"] is True

    # Background fetch while interactive window holds the profile defers gracefully
    deferred = mgr.fetch(url)
    assert deferred["ok"] is False and deferred["deferred"] is True

    # Closing interactive window allows headless fetch
    backend.close_interactive()
    ok = mgr.fetch(url)
    assert ok["ok"] is True and ok["snapshot"].title == "ML26"

    # Login wall marks site needs_login
    backend.responses[url] = PageSnapshot(
        url="https://idp.uni-saarland.de/login", login_wall="needs_login"
    )
    walled = mgr.fetch(url)
    assert walled["ok"] is False and walled["needs_login"] is True
    assert mgr.vault.get(url).login_status == "needs_login"

    # Blocked site is refused without even calling backend
    site = mgr.vault.get(url)
    mgr.vault.set_trust(site.id, "blocked")
    before = len(backend.fetches)
    blocked = mgr.fetch(url)
    assert blocked["ok"] is False and "blocked" in blocked["error"].lower()
    assert len(backend.fetches) == before

    mgr.close()
    assert backend.closed is True
