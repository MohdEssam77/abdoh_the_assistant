"""Dedicated-thread Playwright browser engine for Abdoh (Story 226).

Playwright's Python sync API is strictly thread-affine (greenlets). Every Playwright call—both
the user's interactive headed window and background headless checks—runs on ONE dedicated
worker thread behind a request queue + ``Future`` bridge so UI, voice daemon, and housekeeping
threads never collide and never hit Chromium profile-lock errors.

On Windows, prefers already-installed Microsoft Edge (``channel="msedge"``) or Chrome
(``channel="chrome"``) with an isolated ``--user-data-dir=<app_dir>/browser/profiles/<profile>``
so there is 0 MB browser download and far fewer bot/SSO blocks.
"""

from __future__ import annotations

import base64
import concurrent.futures
import logging
import os
import queue
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from abdoh.browser.policy import (
    check_request,
    detect_login_wall,
    is_mutating_action,
    normalize_origin,
    redact_snapshot,
)
from abdoh.browser.vault import Site, SiteVault

log = logging.getLogger(__name__)

_SNAPSHOT_JS = """() => {
  const els = [];
  const nodes = document.querySelectorAll(
    'a[href], button, input, select, textarea, [role="button"], [role="link"]'
  );
  let idx = 0;
  for (const el of nodes) {
    if (idx >= 120) break;
    const rect = el.getBoundingClientRect();
    if (rect.width === 0 && rect.height === 0) continue;
    idx += 1;
    const tag = el.tagName.toLowerCase();
    const itype = (el.getAttribute('type') || '').toLowerCase();
    const label = (
      el.innerText || el.getAttribute('aria-label') || el.getAttribute('placeholder') ||
      el.getAttribute('title') || el.getAttribute('name') || ''
    ).trim().slice(0, 120);
    const val = itype === 'password' ? '[REDACTED]' : String(el.value || '').slice(0, 120);
    els.push({
      id: idx,
      tag,
      role: (el.getAttribute('role') || '').toLowerCase(),
      input_type: itype,
      name: (el.getAttribute('name') || '').slice(0, 80),
      label,
      href: tag === 'a' ? (el.href || '').slice(0, 300) : '',
      value: val,
    });
  }
  const hasPassword = !!document.querySelector('input[type="password"]');
  const text = (document.body ? document.body.innerText : '').trim().slice(0, 24000);
  return { title: document.title || '', text, elements: els, hasPassword };
}"""


@dataclass
class PageSnapshot:
    url: str
    title: str = ""
    text: str = ""
    elements: list[dict] = field(default_factory=list)
    login_wall: str | None = None
    screenshot_b64: str = ""
    cookies: list[dict] = field(default_factory=list)
    downloads: list[str] = field(default_factory=list)
    deferred: bool = False
    error: str = ""


class BrowserBackend:
    """Fakeable interface for browser operations (implemented by PlaywrightBackend)."""

    def available(self) -> dict:
        raise NotImplementedError

    def open_interactive(self, profile_dir: Path, url: str = "") -> dict:
        raise NotImplementedError

    def close_interactive(self, profile_dir: Path | None = None) -> None:
        raise NotImplementedError

    def is_interactive_open(self, profile_dir: Path) -> bool:
        raise NotImplementedError

    def fetch_page(
        self,
        profile_dir: Path,
        url: str,
        *,
        allowed_origins: list[str] = (),
        read_only: bool = True,
        headless: bool = True,
        wait_ms: int = 1200,
        download_dir: Path | None = None,
        actions: list[dict] | None = None,
        screenshot: bool = False,
    ) -> PageSnapshot:
        raise NotImplementedError

    def install_chromium(self, on_progress: Callable[[str], None] | None = None) -> dict:
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError


def detect_system_channel() -> str:
    """Return 'msedge' or 'chrome' if installed on Windows/macOS, else ''."""
    if sys.platform == "win32":
        edge_paths = (
            Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
            / "Microsoft/Edge/Application/msedge.exe",
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
            / "Microsoft/Edge/Application/msedge.exe",
        )
        if any(p.is_file() for p in edge_paths) or shutil.which("msedge"):
            return "msedge"
        chrome_paths = (
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
            / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
            / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
        )
        if any(p.is_file() for p in chrome_paths) or shutil.which("chrome"):
            return "chrome"
    elif shutil.which("google-chrome") or shutil.which("chromium"):
        return ""
    return ""


class PlaywrightBackend(BrowserBackend):
    """Runs all Playwright sync API calls on one dedicated daemon worker thread."""

    def __init__(self, browsers_dir: Path):
        self._browsers_dir = Path(browsers_dir)
        self._queue: queue.Queue[tuple[Callable[[], Any], concurrent.futures.Future] | None] = (
            queue.Queue()
        )
        self._thread: threading.Thread | None = None
        self._start_lock = threading.Lock()
        self._pw: Any = None
        self._interactive: dict[str, Any] = {}  # profile_dir str -> BrowserContext
        self._closed = False

    def _ensure_worker(self) -> None:
        with self._start_lock:
            if self._closed:
                raise RuntimeError("Browser engine is closed.")
            if self._thread is not None and self._thread.is_alive():
                return
            self._thread = threading.Thread(
                target=self._loop, name="abdoh-browser-worker", daemon=True
            )
            self._thread.start()

    def _loop(self) -> None:
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(self._browsers_dir))
        while True:
            job = self._queue.get()
            if job is None:
                break
            fn, fut = job
            if fut.set_running_or_notify_cancel():
                try:
                    fut.set_result(fn())
                except Exception as exc:
                    fut.set_exception(exc)
        self._shutdown_on_worker()

    def _shutdown_on_worker(self) -> None:
        for ctx in list(self._interactive.values()):
            try:
                ctx.close()
            except Exception:
                pass
        self._interactive.clear()
        if self._pw is not None:
            try:
                self._pw.stop()
            except Exception:
                pass
            self._pw = None

    def _call(self, fn: Callable[[], Any], timeout: float = 90.0) -> Any:
        self._ensure_worker()
        fut: concurrent.futures.Future = concurrent.futures.Future()
        self._queue.put((fn, fut))
        return fut.result(timeout=timeout)

    def _playwright(self):
        if self._pw is None:
            from playwright.sync_api import sync_playwright

            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(self._browsers_dir)
            self._pw = sync_playwright().start()
        return self._pw

    def _launch_args(self, *, headless: bool) -> dict:
        channel = detect_system_channel()
        kwargs: dict[str, Any] = {
            "headless": headless,
            "accept_downloads": True,
            "viewport": {"width": 1280, "height": 840},
        }
        if channel:
            kwargs["channel"] = channel
        if not headless:
            kwargs["args"] = ["--disable-blink-features=AutomationControlled"]
        return kwargs

    def available(self) -> dict:
        channel = detect_system_channel()
        try:
            import playwright  # noqa: F401

            pw_installed = True
        except ImportError:
            pw_installed = False
        bundled = self._browsers_dir.is_dir() and any(self._browsers_dir.glob("chromium*"))
        return {
            "playwright": pw_installed,
            "channel": channel or ("chromium" if bundled else ""),
            "ready": pw_installed and bool(channel or bundled),
            "needs_download": pw_installed and not (channel or bundled),
        }

    def is_interactive_open(self, profile_dir: Path) -> bool:
        key = str(Path(profile_dir).resolve())
        return key in self._interactive

    def open_interactive(self, profile_dir: Path, url: str = "") -> dict:
        key = str(Path(profile_dir).resolve())

        def _work() -> dict:
            pw = self._playwright()
            ctx = self._interactive.get(key)
            if ctx is not None:
                try:
                    pages = ctx.pages
                    page = ctx.new_page() if url or not pages else pages[0]
                    if url:
                        page.goto(url, wait_until="domcontentloaded", timeout=30000)
                    page.bring_to_front()
                    return {"ok": True, "url": page.url, "reused": True}
                except Exception:
                    self._interactive.pop(key, None)
            ctx = pw.chromium.launch_persistent_context(key, **self._launch_args(headless=False))
            self._interactive[key] = ctx

            def _on_close():
                self._interactive.pop(key, None)

            ctx.on("close", _on_close)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            if url:
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=30000)
                except Exception as exc:
                    log.debug("Interactive browser navigation note: %s", exc)
            page.bring_to_front()
            return {"ok": True, "url": page.url, "reused": False}

        return self._call(_work, timeout=60.0)

    def close_interactive(self, profile_dir: Path | None = None) -> None:
        if self._thread is None or not self._thread.is_alive():
            return

        def _work() -> None:
            if profile_dir is None:
                keys = list(self._interactive.keys())
            else:
                keys = [str(Path(profile_dir).resolve())]
            for key in keys:
                ctx = self._interactive.pop(key, None)
                if ctx is not None:
                    try:
                        ctx.close()
                    except Exception:
                        pass

        try:
            self._call(_work, timeout=15.0)
        except Exception:
            pass

    def fetch_page(
        self,
        profile_dir: Path,
        url: str,
        *,
        allowed_origins: list[str] = (),
        read_only: bool = True,
        headless: bool = True,
        wait_ms: int = 1200,
        download_dir: Path | None = None,
        actions: list[dict] | None = None,
        screenshot: bool = False,
    ) -> PageSnapshot:
        key = str(Path(profile_dir).resolve())

        def _work() -> PageSnapshot:
            if key in self._interactive:
                return PageSnapshot(
                    url=url,
                    deferred=True,
                    error="Interactive browser window is open on this profile.",
                )
            pw = self._playwright()
            launch = self._launch_args(headless=headless)
            if not headless:
                launch.setdefault("args", []).append("--window-position=-2400,-2400")
            ctx = pw.chromium.launch_persistent_context(key, **launch)
            login_hit: list[str] = []
            downloads: list[str] = []
            try:
                page = ctx.pages[0] if ctx.pages else ctx.new_page()

                def _route(route):
                    req = route.request
                    ok, reason = check_request(
                        req.url,
                        req.method,
                        is_navigation=req.is_navigation_request(),
                        resource_type=req.resource_type,
                        allowed_origins=list(allowed_origins),
                        read_only=read_only,
                    )
                    if ok:
                        route.continue_()
                        return
                    if reason == "needs_login":
                        login_hit.append(req.url)
                    route.abort()

                page.route("**/*", _route)
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=30000)
                except Exception as exc:
                    if login_hit:
                        return PageSnapshot(url=login_hit[0], login_wall="needs_login")
                    return PageSnapshot(url=url, error=str(exc))

                if wait_ms > 0:
                    page.wait_for_timeout(min(wait_ms, 8000))

                if actions:
                    for act in actions:
                        kind = str(act.get("action") or "").lower()
                        if read_only and is_mutating_action(
                            kind,
                            label=str(act.get("label") or ""),
                            tag=str(act.get("tag") or ""),
                        ):
                            return PageSnapshot(
                                url=page.url,
                                error=f"Blocked mutating action '{kind}' in read-only mode.",
                            )
                        if kind == "click" and act.get("selector"):
                            if download_dir is not None and act.get("download"):
                                with page.expect_download(timeout=15000) as dl_info:
                                    page.locator(act["selector"]).first.click(timeout=10000)
                                dl = dl_info.value
                                download_dir.mkdir(parents=True, exist_ok=True)
                                dest = download_dir / Path(dl.suggested_filename).name
                                dl.save_as(str(dest))
                                downloads.append(str(dest))
                            else:
                                page.locator(act["selector"]).first.click(timeout=10000)
                        elif kind == "type" and not read_only and act.get("selector"):
                            page.locator(act["selector"]).first.fill(
                                str(act.get("text") or ""), timeout=10000
                            )
                        elif kind == "scroll":
                            page.mouse.wheel(0, int(act.get("dy") or 600))
                        elif kind == "wait":
                            page.wait_for_timeout(min(int(act.get("ms") or 500), 5000))

                raw = page.evaluate(_SNAPSHOT_JS)
                clean_elems, clean_text = redact_snapshot(
                    raw.get("elements") or [], raw.get("text") or ""
                )
                wall = (
                    "needs_login"
                    if login_hit
                    else detect_login_wall(
                        page.url,
                        title=raw.get("title") or "",
                        text=clean_text,
                        has_password_input=bool(raw.get("hasPassword")),
                    )
                )
                shot = ""
                if screenshot:
                    shot = base64.b64encode(page.screenshot(type="png")).decode("ascii")
                cookies = ctx.cookies([page.url]) if page.url.startswith("http") else []
                return PageSnapshot(
                    url=page.url,
                    title=str(raw.get("title") or ""),
                    text=clean_text,
                    elements=clean_elems,
                    login_wall=wall,
                    screenshot_b64=shot,
                    cookies=cookies,
                    downloads=downloads,
                )
            finally:
                try:
                    ctx.close()
                except Exception:
                    pass

        return self._call(_work, timeout=90.0)

    def install_chromium(self, on_progress: Callable[[str], None] | None = None) -> dict:
        """Install Chromium via Playwright's bundled driver (works in frozen PyInstaller apps)."""
        try:
            from playwright._impl._driver import compute_driver_executable
        except ImportError:
            return {"ok": False, "error": "Playwright is not installed."}
        driver_exe, driver_cli = compute_driver_executable()
        env = os.environ.copy()
        env["PLAYWRIGHT_BROWSERS_PATH"] = str(self._browsers_dir)
        self._browsers_dir.mkdir(parents=True, exist_ok=True)
        cmd = [str(driver_exe), str(driver_cli), "install", "chromium"]
        try:
            proc = subprocess.Popen(  # noqa: S603 - Playwright's own bundled driver
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
            )
            assert proc.stdout is not None
            last_line = ""
            for line in proc.stdout:
                clean = line.strip()
                if clean:
                    last_line = clean
                    if on_progress is not None:
                        on_progress(clean)
            code = proc.wait()
            if code != 0:
                return {"ok": False, "error": last_line or f"Installer exited with code {code}."}
            return {"ok": True}
        except OSError as exc:
            return {"ok": False, "error": str(exc)}

    def close(self) -> None:
        with self._start_lock:
            if self._closed:
                return
            self._closed = True
            t = self._thread
        if t is not None and t.is_alive():
            self._queue.put(None)
            t.join(timeout=10.0)


class BrowserManager:
    """High-level coordinator owning SiteVault + BrowserBackend + safe downloads."""

    def __init__(self, app_dir: Path, backend: BrowserBackend | None = None):
        self.app_dir = Path(app_dir)
        self.vault = SiteVault(self.app_dir)
        self.downloads_dir = self.app_dir / "browser" / "downloads"
        self.backend = backend or PlaywrightBackend(self.app_dir / "browser" / "chromium")
        self._active_task = ""
        self._lock = threading.RLock()

    def status(self) -> dict:
        avail = self.backend.available()
        sites = self.vault.list_sites()
        interactive = any(
            self.backend.is_interactive_open(self.vault.profile_dir(p))
            for p in ({s.profile for s in sites} | {"general"})
        )
        return {
            **avail,
            "interactive_open": interactive,
            "active_task": self._active_task,
            "sites_count": len(sites),
        }

    def open_interactive(self, url: str = "", profile: str = "") -> dict:
        target_url = str(url or "").strip()
        site: Site | None = None
        if target_url:
            if "://" not in target_url:
                target_url = "https://" + target_url
            site = self.vault.get(target_url)
            if site is None:
                site = self.vault.register(target_url, profile=profile or "general")
        prof = profile or (site.profile if site else "general")
        pdir = self.vault.profile_dir(prof)
        res = self.backend.open_interactive(pdir, url=target_url)
        if res.get("ok") and site is not None:
            site = self.vault.set_login_status(site.id, "ok") or site
        return {**res, "site": site.to_dict() if site else None}

    def fetch(
        self,
        url_or_site: str,
        *,
        read_only: bool = True,
        actions: list[dict] | None = None,
        screenshot: bool = False,
    ) -> dict:
        site = self.vault.get(url_or_site)
        if site is None:
            origin = normalize_origin(url_or_site)
            if not origin:
                return {"ok": False, "error": f"Unknown site or invalid URL: {url_or_site}"}
            site = self.vault.register(url_or_site)
        if site.trust == "blocked":
            return {"ok": False, "error": f"{site.name} is blocked in Browser settings."}
        effective_ro = True if site.trust == "read_only" else bool(read_only)
        pdir = self.vault.profile_dir(site.profile)
        with self._lock:
            self._active_task = f"Checking {site.name}"
        try:
            snap = self.backend.fetch_page(
                pdir,
                site.url if url_or_site == site.id else url_or_site,
                allowed_origins=site.allowed_origins,
                read_only=effective_ro,
                headless=not site.headless_fallback,
                download_dir=self.downloads_dir,
                actions=actions,
                screenshot=screenshot,
            )
            if snap.deferred:
                return {"ok": False, "deferred": True, "error": snap.error, "site": site.to_dict()}
            if snap.login_wall:
                self.vault.set_login_status(site.id, "needs_login")
                return {
                    "ok": False,
                    "needs_login": True,
                    "reason": snap.login_wall,
                    "url": snap.url,
                    "site": self.vault.get(site.id).to_dict(),
                }
            if snap.error:
                return {"ok": False, "error": snap.error, "site": site.to_dict()}
            self.vault.set_login_status(site.id, "ok")
            return {"ok": True, "snapshot": snap, "site": self.vault.get(site.id).to_dict()}
        finally:
            with self._lock:
                self._active_task = ""

    def close(self) -> None:
        self.backend.close()
