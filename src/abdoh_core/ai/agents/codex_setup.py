"""Getting Codex ready for Codoh: found or downloaded, and signed in to the user's ChatGPT plan.

- **Which Codex**: the one Abdoh downloaded (`<app_dir>/agents/codex/<version>/bin/codex.exe`),
  else a `codex` on the PATH that's new enough (codex.MIN_VERSION).
- **Downloading**: OpenAI's own Windows package from Codex's GitHub releases (no Node needed),
  about 200 MB, in the background with progress, checked against the SHA-256 the release gives.
  Each version goes in its own folder, so a Codex that's running is never overwritten.
- **Keeping it new** (`update`, from agents/updates.py): a newer release is fetched next to the
  one in use; new chats take it, and the two newest are kept.
- **Signing in**: Codex's own "Sign in with ChatGPT" (OpenAI's page in the browser), through
  its app-server. Abdoh's own ChatGPT connection can't be handed to Codex: the protocol's way
  to pass tokens in is for OpenAI's own apps only. A Codex already signed in is used as it is
  (it keeps its sign-in in ~/.codex, as the Codex CLI does).
- **The account**: signed in or not, the plan, and the models Codex offers, asked now and then
  in the background (`status()` never waits for it).
"""

import json
import logging
import platform
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import urllib.request
import webbrowser
from dataclasses import dataclass
from pathlib import Path

from abdoh_core import download
from abdoh_core.ai import usage
from abdoh_core.ai.agents.appserver import AppServer, AppServerError
from abdoh_core.ai.agents.codex import MIN_VERSION, version_of
from abdoh_core.proc import NO_WINDOW

log = logging.getLogger(__name__)

RELEASE_API = "https://api.github.com/repos/openai/codex/releases/latest"
RELEASES = "https://github.com/openai/codex/releases/download/{tag}"
FOLDER = "agents/codex"
CHECK_SECONDS = 600.0  # the account and its models are asked again after this
RETRY_SECONDS = 60.0  # ... and after a check that got no answer
SIGN_IN_SECONDS = 600.0
NOT_WINDOWS = "Codex is downloaded for you on Windows only: install the Codex CLI yourself."
NO_RELEASE = "Couldn't find Codex's download (no internet?)."
NO_CHECKSUM = "Codex's download has no checksum to check it with, so Abdoh didn't install it."
BROKEN = "Codex's download couldn't be unpacked."


@dataclass(frozen=True)
class Asset(download.Download):
    """A file of a GitHub release (download.fetch resumes and checks it)."""

    base: str = ""

    def url(self, name: str) -> str:
        return f"{self.base}/{name}"


def _arch() -> str:
    return "aarch64" if platform.machine().lower() in ("arm64", "aarch64") else "x86_64"


def package_name() -> str:
    return f"codex-package-{_arch()}-pc-windows-msvc.tar.gz"


def installed(app_dir: Path) -> Path | None:
    """The newest Codex Abdoh downloaded, or None."""
    root = Path(app_dir) / FOLDER
    found = []
    for exe in root.glob("*/bin/codex.exe"):
        number = version_of(exe.parent.parent.name)
        if number:
            found.append((number, exe))
    return max(found)[1] if found else None


def prune(app_dir: Path, keep: int = 2) -> None:
    """Only the newest `keep` downloaded versions stay (a chat may still run the one before)."""
    root = Path(app_dir) / FOLDER
    found = sorted(
        ((version_of(d.name), d) for d in root.glob("*") if d.is_dir() and version_of(d.name)),
        reverse=True,
    )
    for _, folder in found[keep:]:
        shutil.rmtree(folder, ignore_errors=True)


def _version(exe: Path, run=subprocess.run) -> tuple | None:
    try:
        done = run([str(exe), "--version"], capture_output=True, text=True, timeout=15,
                   creationflags=NO_WINDOW)  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return None
    return version_of(done.stdout or done.stderr)


def on_path(which=shutil.which, run=subprocess.run) -> Path | None:
    """A `codex` the user installed, if it's a program (not a script shim) and new enough."""
    found = which("codex")
    if not found or Path(found).suffix.lower() not in (".exe", ""):
        return None
    number = _version(Path(found), run)
    return Path(found) if number and number >= MIN_VERSION else None


def latest_release_asset(
    *,
    api_url: str,
    repo: str,
    folder: str,
    releases_url: str,
    asset_name: str,
    user_agent: str,
    no_release: str,
    no_checksum: str,
    open_url=urllib.request.urlopen,
) -> tuple[str, Asset]:
    """Fetch a GitHub latest release's version and SHA-256-verified asset. Raises DownloadError."""
    headers = {"User-Agent": user_agent, "Accept": "application/vnd.github+json"}
    request = urllib.request.Request(api_url, headers=headers)
    try:
        with open_url(request, timeout=30) as response:
            release = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError) as e:
        raise download.DownloadError(no_release) from e
    tag = str(release.get("tag_name") or "")
    asset = next((a for a in release.get("assets") or [] if a.get("name") == asset_name), None)
    if not tag or asset is None:
        raise download.DownloadError(no_release)
    digest = str(asset.get("digest") or "")
    if not digest.startswith("sha256:"):
        raise download.DownloadError(no_checksum)
    version = ".".join(str(n) for n in version_of(tag) or ()) or tag
    files = ((asset_name, int(asset.get("size") or 0), digest.removeprefix("sha256:")),)
    return version, Asset(folder=f"{folder}/download", repo=repo, revision=tag,
                          files=files, base=releases_url.format(tag=tag))  # fmt: skip


def latest(open_url=urllib.request.urlopen) -> tuple[str, Asset]:
    """The newest release's tag and its Windows package. Raises download.DownloadError."""
    return latest_release_asset(
        api_url=RELEASE_API,
        repo="openai/codex",
        folder=FOLDER,
        releases_url=RELEASES,
        asset_name=package_name(),
        user_agent="Abdoh-codex-download",
        no_release=NO_RELEASE,
        no_checksum=NO_CHECKSUM,
        open_url=open_url,
    )


def unpack(archive: Path, target: Path) -> Path:
    """Codex's package into `target` (a new folder); its codex.exe. Raises DownloadError."""
    partial = target.with_name(target.name + ".part")
    shutil.rmtree(partial, ignore_errors=True)
    try:
        with tarfile.open(archive, "r:gz") as tar:
            for member in tar.getmembers():  # nothing outside the folder, no links
                name = Path(member.name)
                if name.is_absolute() or ".." in name.parts or member.issym() or member.islnk():
                    raise download.DownloadError(BROKEN)
            try:
                tar.extractall(partial, filter="data")
            except TypeError:  # a Python without extraction filters: checked above
                tar.extractall(partial)  # noqa: S202
    except (tarfile.TarError, OSError) as e:
        shutil.rmtree(partial, ignore_errors=True)
        raise download.DownloadError(BROKEN) from e
    exe = partial / "bin" / "codex.exe"
    if not exe.is_file():
        shutil.rmtree(partial, ignore_errors=True)
        raise download.DownloadError(BROKEN)
    shutil.rmtree(target, ignore_errors=True)
    partial.replace(target)
    return target / "bin" / "codex.exe"


def account(exe: Path, popen=subprocess.Popen, seconds: float = 30.0) -> dict:
    """Ask Codex whether it's signed in, with which plan, and its models (when signed in).
    {signed_in, plan, email, models: [{id, name, line, efforts}], error}"""
    server = None
    try:
        server = AppServer([str(exe), "app-server"], Path.home(), None, lambda m: None,
                           popen=popen, name="codex")  # fmt: skip
        _hello(server, seconds)
        found = server.request("account/read", {"refreshToken": False}, seconds) or {}
        info = found.get("account") or {}
        signed_in = info.get("type") == "chatgpt"
        out = {"signed_in": signed_in, "plan": str(info.get("planType") or ""),
               "email": str(info.get("email") or ""), "models": [], "error": ""}  # fmt: skip
        if signed_in:
            listed = server.request("model/list", {}, seconds) or {}
            out["models"] = [
                {"id": str(m.get("model") or m.get("id")),
                 "name": str(m.get("displayName") or m.get("model") or m.get("id")),
                 "line": str(m.get("description") or ""),
                 "efforts": [str(e.get("reasoningEffort"))
                             for e in m.get("supportedReasoningEfforts") or []
                             if isinstance(e, dict)],
                 "default": bool(m.get("isDefault"))}
                for m in listed.get("data") or []
                if isinstance(m, dict) and not m.get("hidden") and (m.get("model") or m.get("id"))
            ]  # fmt: skip
            out["models"].sort(key=lambda m: not m["default"])  # Codex's default first
            try:  # how much of the plan is used (Codoh's Usage panel, story 293)
                limits = server.request("account/rateLimits/read", {}, seconds) or {}
                usage.note_codex(limits.get("rateLimits") or {})
            except AppServerError as e:
                log.info("Codoh: Codex didn't say how much of the plan is used: %s", e)
        return out
    except (OSError, AppServerError) as e:
        log.info("Codoh: couldn't ask Codex about its account: %s", e)
        return {"signed_in": False, "plan": "", "email": "", "models": [], "error": str(e)}
    finally:
        if server is not None:
            server.close()


def _hello(server: AppServer, seconds: float) -> None:
    from abdoh_core import __version__

    server.request("initialize", {"clientInfo": {"name": "abdoh_codoh", "title": "Abdoh's Codoh",
                                                 "version": __version__}}, seconds)  # fmt: skip
    server.notify("initialized")


class CodexSetup:
    """Codex for one app folder: what the AI card and Codoh show, and setting it up.

    `status()`: {state, progress, error, url, plan, email, version}, where state is
    checking, missing, downloading, signed_out, signing_in, ready or failed."""

    def __init__(
        self,
        app_dir: Path,
        find_on_path=on_path,
        ask=account,
        latest_release=latest,
        fetch=download.fetch,
        open_page=webbrowser.open,
        popen=subprocess.Popen,
        run_later=None,
        clock=time.monotonic,
    ):
        self.app_dir = Path(app_dir)
        self._find_on_path = find_on_path
        self._ask = ask
        self._latest = latest_release
        self._fetch = fetch
        self._open_page = open_page
        self._popen = popen
        self._later = run_later or (lambda fn: threading.Thread(target=fn, daemon=True).start())
        self._clock = clock
        self._lock = threading.RLock()
        self._path_exe: Path | None = None
        self._path_checked = False
        self._account: dict | None = None
        self._checked_at = -1e9
        self._checking = False
        self._job = ""  # downloading, signing_in
        self._progress = 0.0
        self._error = ""
        self._url = ""
        self._login: AppServer | None = None
        self._login_done = threading.Event()
        self._sign_in_after = False  # downloading for a sign-in: it goes on to it

    # ----- which Codex -----

    def exe(self) -> Path | None:
        found = installed(self.app_dir)
        if found is not None:
            return found
        with self._lock:
            if not self._path_checked:
                self._path_checked = True
                self._path_exe = self._find_on_path()
            return self._path_exe

    # ----- what it is now -----

    def status(self) -> dict:
        exe = self.exe()
        with self._lock:
            info = {"progress": round(self._progress, 3), "error": self._error, "url": self._url,
                    "plan": "", "email": "", "version": ""}  # fmt: skip
            if exe is not None:
                number = version_of(exe.parent.parent.name) if exe.name == "codex.exe" else None
                info["version"] = ".".join(map(str, number)) if number else ""
            if self._job:
                return {**info, "state": self._job}
            if exe is None:
                return {**info, "state": "failed" if self._error else "missing"}
            self._check(exe)
            if self._account is None:
                return {**info, "state": "checking"}
            account = self._account
            info.update(plan=account.get("plan", ""), email=account.get("email", ""))
            if account.get("signed_in"):
                return {**info, "state": "ready", "error": ""}
            return {**info, "state": "failed" if self._error else "signed_out"}

    def models(self) -> list[dict]:
        with self._lock:
            return list((self._account or {}).get("models") or [])

    def refresh(self) -> None:
        """Ask Codex again (after signing in or out, or a used-up limit)."""
        with self._lock:
            self._checked_at = -1e9
        exe = self.exe()
        if exe is not None:
            self._check(exe)

    def _check(self, exe: Path) -> None:
        with self._lock:
            if self._checking or self._clock() - self._checked_at < CHECK_SECONDS:
                return
            self._checking = True

        def run() -> None:
            try:
                found = self._ask(exe)
            except Exception as e:  # never in the way
                log.debug("Codoh: couldn't check Codex", exc_info=True)
                found = {"signed_in": False, "models": [], "error": str(e)}
            with self._lock:
                self._checked_at = self._clock()
                if found.get("error"):  # no answer: ask again soon, and what it said last stays
                    self._checked_at -= CHECK_SECONDS - RETRY_SECONDS
                if not (found.get("error") and (self._account or {}).get("signed_in")):
                    self._account = found
                self._checking = False

        self._later(run)

    # ----- setting it up -----

    def setup(self) -> dict:
        """Download Codex if it isn't there, then sign in if it isn't. Returns status()."""
        with self._lock:
            if self._job:
                return self.status()
            self._error = ""
        exe = self.exe()
        if exe is None:
            self._download(then_sign_in=True)
        elif self._account is None:  # not known yet: maybe it's signed in already
            self._later(self.refresh_now_then_sign_in)
        elif not self._account.get("signed_in"):
            self.sign_in()
        return self.status()

    def _download(self, then_sign_in: bool) -> None:
        if sys.platform != "win32" and self._latest is latest:
            with self._lock:
                self._error = NOT_WINDOWS
            return
        with self._lock:
            self._job, self._progress, self._sign_in_after = "downloading", 0.0, then_sign_in

        def run() -> None:
            try:
                version, asset = self._latest()

                def progress(done: int, total: int) -> None:
                    with self._lock:
                        self._progress = done / total if total else 0.0

                self._get(version, asset, progress)
                with self._lock:
                    self._job, self._checked_at = "", -1e9
                    go_on = self._sign_in_after
                if go_on:
                    self.refresh_now_then_sign_in()
            except (download.DownloadError, download.Stopped, OSError) as e:
                log.warning("Codoh: couldn't download Codex: %s", e)
                with self._lock:
                    self._job, self._error = "", str(e) or NO_RELEASE

        self._later(run)

    def _get(self, version: str, asset: Asset, progress=lambda done, total: None) -> None:
        where = self.app_dir / asset.folder
        self._fetch(asset, where, progress)
        unpack(where / asset.files[0][0], self.app_dir / FOLDER / version)
        shutil.rmtree(where, ignore_errors=True)
        log.info("Codoh: Codex %s downloaded", version)

    def update(self) -> bool:
        """A newer Codex than the one Abdoh downloaded: fetched quietly next to it (Codex stays
        ready meanwhile), then its models are asked again. False when there's nothing newer,
        when the Codex is your own (or none), or when it couldn't."""
        have = installed(self.app_dir)
        number = version_of(have.parent.parent.name) if have is not None else None
        if not number:
            return False
        with self._lock:
            if self._job:
                return False
        try:
            version, asset = self._latest()
            if (version_of(version) or ()) <= number:
                return False
            self._get(version, asset)
        except (download.DownloadError, download.Stopped, OSError) as e:
            log.info("Codoh: couldn't update Codex: %s", e)
            return False
        with self._lock:
            self._checked_at = -1e9
        prune(self.app_dir)
        return True

    def refresh_now_then_sign_in(self) -> None:
        """Just downloaded: maybe Codex is signed in already (the CLI's ~/.codex)."""
        exe = self.exe()
        if exe is None:
            return
        found = self._ask(exe)
        with self._lock:
            self._account, self._checked_at = found, self._clock()
        if not found.get("signed_in"):
            self.sign_in()

    def sign_in(self) -> dict:
        """Codex's "Sign in with ChatGPT": OpenAI's page opens in the browser; Codex keeps
        the sign-in when it's done."""
        exe = self.exe()
        if exe is None:
            return self.setup()
        with self._lock:
            if self._job:
                return self.status()
            self._job, self._error, self._url = "signing_in", "", ""
            self._login_done.clear()

        def on_message(message: dict) -> None:
            if message.get("method") == "account/login/completed":
                params = message.get("params") or {}
                with self._lock:
                    if not params.get("success"):
                        self._error = str(params.get("error") or "Signing in didn't finish.")
                self._login_done.set()

        def run() -> None:
            server = None
            try:
                server = AppServer([str(exe), "app-server"], Path.home(), None, on_message,
                                   popen=self._popen, name="codex-login")  # fmt: skip
                with self._lock:
                    self._login = server
                _hello(server, 30.0)
                started = server.request("account/login/start", {"type": "chatgpt"}) or {}
                url = str(started.get("authUrl") or "")
                with self._lock:
                    self._url = url
                if url:
                    self._open_page(url)
                if not self._login_done.wait(SIGN_IN_SECONDS):
                    with self._lock:
                        self._error = self._error or "Signing in took too long. Try again."
            except (OSError, AppServerError) as e:
                log.warning("Codoh: Codex's sign-in failed: %s", e)
                with self._lock:
                    self._error = "Codex couldn't start signing in."
            finally:
                if server is not None:
                    server.close()
                with self._lock:
                    self._job, self._url, self._login = "", "", None
                    self._checked_at = -1e9
                exe_now = self.exe()
                if exe_now is not None:
                    found = self._ask(exe_now)
                    with self._lock:
                        self._account, self._checked_at = found, self._clock()
                        if found.get("signed_in"):
                            self._error = ""

        self._later(run)
        return self.status()

    def cancel(self) -> dict:
        with self._lock:
            login = self._login
        if login is not None:
            with self._lock:
                self._error = ""
            self._login_done.set()
        return self.status()

    def sign_out(self) -> dict:
        exe = self.exe()
        if exe is not None:
            server = None
            try:
                server = AppServer([str(exe), "app-server"], Path.home(), None, lambda m: None,
                                   popen=self._popen, name="codex")  # fmt: skip
                _hello(server, 30.0)
                server.request("account/logout", {})
            except (OSError, AppServerError) as e:
                log.info("Codoh: Codex didn't sign out: %s", e)
            finally:
                if server is not None:
                    server.close()
        with self._lock:
            self._account = {"signed_in": False, "models": []}
            self._checked_at = self._clock()
        return self.status()


_SETUPS: dict[str, CodexSetup] = {}


def shared(app_dir: Path) -> CodexSetup:
    """The app's one CodexSetup (the AI card and Codoh show the same)."""
    key = str(Path(app_dir))
    if key not in _SETUPS:
        _SETUPS[key] = CodexSetup(Path(app_dir))
    return _SETUPS[key]
