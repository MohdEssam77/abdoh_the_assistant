"""Parameterized GitHub release update checker and silent Windows installer handoff.

Supports both Abdoh (``Abdoh-Setup.exe`` / ``Abdoh.exe``) and Codoh (``Codoh-Setup.exe`` /
``Codoh.exe``) cleanly from the same release repository.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

log = logging.getLogger(__name__)

REPO = "MohdEssam77/abdoh_the_assistant"
LATEST = "https://api.github.com/repos/{repo}/releases/latest"
ASSET = "Abdoh-Setup.exe"
DAY = 24 * 60 * 60
RETRY = 60 * 60  # a check that got no answer (offline) is made again after this

ALLOWED_DOWNLOAD_HOSTS = (
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
)
_SHA256 = re.compile(r"^[0-9a-f]{64}$")

CHUNK = 1 << 20
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NEW_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
BREAKAWAY = getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0)
NOT_AN_INSTALLER = "This release has no installer to download. Get it from the release page."
BROKEN = "The download didn't match what GitHub says it should be. Try again."

HELPER = (
    "@echo off\n"
    "rem App update: wait for app to close, install quietly, start it again.\n"
    "ping -n 4 127.0.0.1 >nul\n"
    'start "" /wait "%ABDOH_UPDATE_SETUP%" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- '
    '/LOG="%ABDOH_UPDATE_LOG%"\n'
    'if exist "%ABDOH_UPDATE_EXE%" (start "" "%ABDOH_UPDATE_EXE%" run --show) '
    'else (start "" "%ABDOH_UPDATE_FALLBACK%" run --show)\n'
)


class UpdateError(RuntimeError):
    """The update couldn't be installed: the message is safe to show."""


def installed_exe_path(exe_name: str = "Abdoh.exe", display_name: str = "Abdoh") -> Path:
    """Default per-user install path (``%LOCALAPPDATA%\\Programs\\<display_name>\\<exe_name>``)."""
    return (
        Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
        / "Programs"
        / display_name
        / exe_name
    )


def from_source_message(display_name: str = "Abdoh") -> str:
    return f"You're running {display_name} from its source code: update it with git pull."


def version_tuple(text: str) -> tuple[int, ...]:
    """'v0.3.1' -> (0, 3, 1). Text without a clean version gives ()."""
    match = re.fullmatch(r"v?(\d+(?:\.\d+)*)", str(text).strip())
    return tuple(int(n) for n in match.group(1).split(".")) if match else ()


def is_allowed_download(url: str) -> bool:
    """Only HTTPS installer downloads from GitHub's release hosts."""
    parsed = urlparse(str(url or "").strip())
    host = (parsed.hostname or "").lower()
    return (
        parsed.scheme.lower() == "https"
        and host in ALLOWED_DOWNLOAD_HOSTS
        and parsed.path.lower().endswith(".exe")
    )


def _valid_sha256(digest: str) -> bool:
    return bool(_SHA256.fullmatch(str(digest or "").strip().lower()))


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urlparse(newurl)
        host = (parsed.hostname or "").lower()
        if parsed.scheme.lower() != "https" or host not in ALLOWED_DOWNLOAD_HOSTS:
            raise UpdateError(NOT_AN_INSTALLER)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _safe_open(request: urllib.request.Request, timeout: float = 60):
    return urllib.request.build_opener(_SafeRedirectHandler).open(request, timeout=timeout)


def is_newer(latest: str, current: str) -> bool:
    new, old = version_tuple(latest), version_tuple(current)
    size = max(len(new), len(old))
    return bool(new) and new + (0,) * (size - len(new)) > old + (0,) * (size - len(old))


def fetch_json(url: str, timeout: float = 10) -> dict:
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "Abdoh-update-check"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def latest_release(fetch=fetch_json, repo: str = REPO, asset: str = ASSET) -> dict | None:
    """The latest published release: {"version", "url", "download", ...}, or None if unknown."""
    try:
        data = fetch(LATEST.format(repo=repo))
    except Exception as e:  # offline, rate-limited, or no public release yet
        log.debug("Update check failed: %s", e)
        return None
    tag = str(data.get("tag_name") or "")
    if not version_tuple(tag) or data.get("draft") or data.get("prerelease"):
        return None
    page = str(data.get("html_url") or "")
    assets = data.get("assets") or []
    matched = next((a for a in assets if a.get("name") == asset), {})
    dl = matched.get("browser_download_url") or ""
    found = {"version": tag.lstrip("v"), "url": page, "download": dl or page}
    title = str(data.get("name") or "").strip()
    if title:
        found["title"] = title[:200]
    notes = str(data.get("body") or "").strip()
    if notes:
        found["notes"] = notes[:16000]
    published = str(data.get("published_at") or "").strip()
    if published:
        found["published_at"] = published
    if dl:  # what the downloaded installer must be
        found["size"] = int(matched.get("size") or 0)
        digest = str(matched.get("digest") or "")
        if digest.startswith("sha256:"):
            found["sha256"] = digest.split(":", 1)[1].lower()
    return found


def check_for_update(
    current: str,
    fetch=fetch_json,
    state_path: Path | None = None,
    now=time.time,
    force: bool = False,
    repo: str = REPO,
    asset: str = ASSET,
) -> dict | None:
    """The newer release, if there is one. Asks GitHub at most once a day unless ``force``. A
    check that got no answer (offline) forgets nothing, and is made again an hour later."""
    state_path = Path(state_path or (Path.home() / ".abdoh" / "update.json"))
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    checked_at = state.get("checked_at")
    asked_today = isinstance(checked_at, int | float) and 0 <= now() - checked_at < DAY
    if force or not asked_today:
        latest = latest_release(fetch, repo=repo, asset=asset)
        if latest is None:
            state = {"checked_at": now() - DAY + RETRY, "latest": state.get("latest")}
        else:
            state = {"checked_at": now(), "latest": latest}
        try:
            state_path.parent.mkdir(parents=True, exist_ok=True)
            state_path.write_text(json.dumps(state), encoding="utf-8")
        except OSError:
            log.debug("Couldn't remember the update check", exc_info=True)
    latest = state.get("latest")
    if isinstance(latest, dict) and is_newer(latest.get("version", ""), current):
        return latest
    return None


def download_installer(
    url: str,
    target: Path,
    size: int = 0,
    sha256: str = "",
    on_progress: Callable[[int], None] = lambda percent: None,
    opener=urllib.request.urlopen,
) -> Path:
    """Download the installer to ``target`` (a .part file first), verifying HTTPS GitHub host,
    size and mandatory SHA-256. An installer already there and correct is kept."""
    if not is_allowed_download(url):
        raise UpdateError(NOT_AN_INSTALLER)
    sha256 = str(sha256 or "").strip().lower()
    if not _valid_sha256(sha256):
        raise UpdateError(BROKEN)
    target = Path(target)
    if target.is_file() and _matches(target, size, sha256):
        on_progress(100)
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    digest = hashlib.sha256()
    done, shown = 0, -1
    request = urllib.request.Request(url, headers={"User-Agent": "Abdoh-update"})
    open_fn = _safe_open if opener is urllib.request.urlopen else opener
    with open_fn(request, timeout=60) as response, open(part, "wb") as out:
        total = size or int(response.headers.get("Content-Length") or 0)
        while chunk := response.read(CHUNK):
            out.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            percent = int(done * 100 / total) if total else 0
            if percent != shown:
                shown = percent
                on_progress(min(percent, 99))
    if (size and done != size) or digest.hexdigest() != sha256:
        part.unlink(missing_ok=True)
        raise UpdateError(BROKEN)
    part.replace(target)
    on_progress(100)
    return target


download = download_installer


def _matches(path: Path, size: int, sha256: str) -> bool:
    if size and path.stat().st_size != size:
        return False
    sha256 = str(sha256 or "").strip().lower()
    if not _valid_sha256(sha256):
        return False
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest() == sha256


def helper_env(
    setup: Path,
    folder: Path,
    exe: Path | None = None,
    fallback: Path | None = None,
    *,
    exe_name: str = "Abdoh.exe",
    display_name: str = "Abdoh",
) -> dict[str, str]:
    """Environment passed to install-update.cmd so paths are never interpolated into batch text."""
    target_exe = exe if exe is not None else installed_exe_path(exe_name, display_name)
    return {
        **os.environ,
        "ABDOH_UPDATE_SETUP": str(setup),
        "ABDOH_UPDATE_LOG": str(Path(folder) / "install.log"),
        "ABDOH_UPDATE_EXE": str(target_exe),
        "ABDOH_UPDATE_FALLBACK": str(fallback or Path(sys.executable)),
    }


def helper_script(
    setup: Path,
    folder: Path,
    exe: Path | None = None,
    fallback: Path | None = None,
) -> Path:
    """The .cmd that installs ``setup`` once the app has closed, then starts it again."""
    del setup, exe, fallback
    script = Path(folder) / "install-update.cmd"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text(HELPER, encoding="utf-8")
    return script


def launch(script: Path, popen=subprocess.Popen, env: dict[str, str] | None = None) -> None:
    """Start the helper so it outlives the app (no window; out of the job if allowed)."""
    args = ["cmd.exe", "/c", str(script)]
    quiet = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if env is not None:
        quiet["env"] = env
    try:
        popen(args, creationflags=NO_WINDOW | NEW_GROUP | BREAKAWAY, **quiet)
    except OSError:
        popen(args, creationflags=NO_WINDOW | NEW_GROUP, **quiet)


def install_update(
    setup: Path,
    folder: Path,
    *,
    exe_name: str = "Abdoh.exe",
    display_name: str = "Abdoh",
    exe: Path | None = None,
    fallback: Path | None = None,
    start=launch,
) -> Path:
    """Write and launch the silent-install handoff helper for ``exe_name`` / ``display_name``."""
    script = helper_script(setup, folder, exe=exe, fallback=fallback)
    if start is launch:
        launch(
            script,
            env=helper_env(
                setup,
                folder,
                exe=exe,
                fallback=fallback,
                exe_name=exe_name,
                display_name=display_name,
            ),
        )
    else:
        start(script)
    return script


class Updater:
    """One update at a time: download, check, hand over to the helper, then ``on_ready``."""

    def __init__(
        self,
        on_status: Callable[[dict], None] = lambda status: None,
        on_ready: Callable[[], None] = lambda: None,
        folder: Path | None = None,
        frozen: bool | None = None,
        fetch=download_installer,
        start=launch,
        *,
        display_name: str = "Abdoh",
        exe_name: str = "Abdoh.exe",
        asset_prefix: str | None = None,
        installed_exe: Path | None = None,
    ) -> None:
        self.on_status = on_status
        self.on_ready = on_ready
        self.display_name = display_name
        self.exe_name = exe_name
        self.asset_prefix = asset_prefix or f"{display_name}-Setup"
        self.installed_exe = installed_exe
        self.folder = Path(
            folder if folder is not None else Path(tempfile.gettempdir()) / f"{display_name}-update"
        )
        self.frozen = getattr(sys, "frozen", False) if frozen is None else frozen
        self._fetch = fetch
        self._start = start
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self.status: dict = {"state": "idle"}

    def _say(self, **status) -> None:
        self.status = status
        try:
            self.on_status(dict(status))
        except Exception:
            log.debug("Couldn't show the update's progress", exc_info=True)

    def install(self, release: dict) -> dict:
        """Start installing ``release`` (from check_for_update). Returns the status now."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return dict(self.status)
            if not self.frozen:
                return {"state": "failed", "error": from_source_message(self.display_name)}
            download_url = str(release.get("download") or "")
            if not is_allowed_download(download_url):
                return {"state": "failed", "error": NOT_AN_INSTALLER}
            version = str(release.get("version") or "").strip().lstrip("v")
            if not version_tuple(version):
                return {"state": "failed", "error": BROKEN}
            sha256 = str(release.get("sha256") or "").strip().lower()
            if not _valid_sha256(sha256):
                return {"state": "failed", "error": BROKEN}
            self._say(state="downloading", version=version, percent=0)
            cleaned = {**release, "version": version, "sha256": sha256}
            self._thread = threading.Thread(
                target=self._run,
                args=(cleaned,),
                name=f"{self.display_name.lower()}-update",
                daemon=True,
            )
            self._thread.start()
            return dict(self.status)

    def _run(self, release: dict) -> None:
        version = str(release.get("version", ""))
        try:
            setup = self._fetch(
                release["download"],
                self.folder / f"{self.asset_prefix}-{version}.exe",
                size=int(release.get("size") or 0),
                sha256=str(release.get("sha256") or ""),
                on_progress=lambda p: self._say(state="downloading", version=version, percent=p),
            )
            log.info(
                "Downloaded %s %s (%s): installing it after %s closes",
                self.display_name,
                version,
                setup,
                self.display_name,
            )
            install_update(
                setup,
                self.folder,
                exe_name=self.exe_name,
                display_name=self.display_name,
                exe=self.installed_exe,
                start=self._start,
            )
        except UpdateError as e:
            log.warning("The update to %s failed: %s", version, e)
            self._say(state="failed", version=version, error=str(e))
            return
        except Exception as e:
            log.exception("The update to %s failed", version)
            self._say(
                state="failed", version=version, error=f"The update couldn't be downloaded ({e})."
            )
            return
        self._say(state="installing", version=version, percent=100)
        self.on_ready()
