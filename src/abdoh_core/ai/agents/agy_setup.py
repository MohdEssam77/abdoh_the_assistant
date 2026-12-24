"""Getting Antigravity's CLI (`agy`) ready: installed, and signed in to the user's Google
account, whose Gemini plan (Google AI Pro, Ultra) pays (story 171).

- **Which agy**: where Google's installer puts it (`%LOCALAPPDATA%\\agy\\bin\\agy.exe`), else an
  `agy` on the PATH.
- **Installing**: Google's official Windows installer, in the background, for this user only.
- **Signing in**: Antigravity's own Google sign-in, in the browser. Antigravity keeps the
  sign-in itself; Abdoh never sees it.
- **The account**: signed in or not, and its models, asked through ACP now and then.
- **Signing out**: only Antigravity does it (`/logout`): Abdoh opens it in a window for that.
- **Keeping it new**: Antigravity's own `agy update` (`update`, from agents/updates.py).
"""

import logging
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from abdoh_core.ai.agents.acp import AcpAgent, current_model, models_of, needs_sign_in
from abdoh_core.ai.agents.appserver import AppServerError
from abdoh_core.proc import NO_WINDOW, child_env

log = logging.getLogger(__name__)

INSTALL_URL = "https://antigravity.google/cli/install.ps1"  # Google's official installer
FOLDER = "agents/agy"
CHECK_SECONDS = 600.0  # the account and its models are asked again after this
RETRY_SECONDS = 60.0  # ... and after a check that got no answer
SIGN_IN_SECONDS = 600.0
INSTALL_SECONDS = 900.0
POLL_SECONDS = 5.0
NOT_WINDOWS = "Antigravity is set up for you on Windows only: install it from antigravity.google."
INSTALL_FAILED = "Antigravity's installer didn't finish. Try again, or install it yourself."
NO_SIGN_IN = "Antigravity couldn't start signing in."
SIGN_IN_SLOW = "Signing in didn't finish. Try again."
SIGN_IN_WINDOW = "Antigravity opened in a window of its own: sign in to Google there."
SIGN_OUT = "Antigravity opened in a window of its own: type /logout there and press Enter."
CREATE_NEW_CONSOLE = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
_KEYS = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_GENAI_USE_VERTEXAI")


def tier_of(session: dict) -> str:
    """The plan in a new ACP session's `_meta.antigravity.tier` ("Google AI Pro"), or ""."""
    meta = ((session or {}).get("_meta") or {}).get("antigravity") or {}
    tier = meta.get("tier") or {}
    return str(tier.get("name") or "") if isinstance(tier, dict) else ""


def plan_env() -> dict:
    """The environment for agy with the Google account (not a key someone set)."""
    return {k: v for k, v in child_env().items() if k not in _KEYS}


def default_exe() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "agy" / "bin" / "agy.exe"


def find_agy(which=shutil.which, default: Path | None = None) -> Path | None:
    """Antigravity's CLI: where its installer puts it, else on the PATH."""
    there = default or default_exe()
    if there.is_file():
        return there
    found = which("agy")
    return Path(found) if found else None


def version(exe: Path, run=subprocess.run) -> str:
    """'1.5.22', or "" when it doesn't say."""
    from abdoh_core.ai.agents.codex import version_of

    try:
        done = run([str(exe), "--version"], capture_output=True, text=True, timeout=15,
                   creationflags=NO_WINDOW, env=plan_env())  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return ""
    number = version_of(done.stdout or done.stderr)
    return ".".join(map(str, number)) if number else ""


def account(exe: Path, folder: Path, popen=subprocess.Popen, seconds: float = 60.0) -> dict:
    """Ask Antigravity (through ACP, in an empty folder) whether it's signed in, and its
    models: {signed_in, models: [{id, name, line}], model, error}."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    holder: list[AcpAgent] = []

    def refuse(request_id, params) -> None:  # a check never allows anything
        if holder:
            holder[0].choose(request_id, None)

    nothing = {"signed_in": False, "models": [], "model": "", "error": ""}
    try:
        agent = AcpAgent([str(exe), "acp"], folder, plan_env(), lambda s, u: None, refuse,
                         popen=popen, name="agy-check")  # fmt: skip
    except OSError as e:
        return {**nothing, "error": str(e)}
    holder.append(agent)
    try:
        agent.hello(seconds)
        session = agent.new_session(folder, seconds)
        return {"signed_in": True, "models": models_of(session), "model": current_model(session),
                "plan": tier_of(session), "error": ""}  # fmt: skip
    except AppServerError as e:
        if needs_sign_in(e):
            return nothing
        log.info("Couldn't ask Antigravity about its account: %s", e)
        return {**nothing, "error": str(e)}
    finally:
        agent.close()


class AgySetup:
    """Antigravity for one app folder: what the AI card and Codoh show, and setting it up.

    `status()`: {state, error, version, note}, where state is checking, missing, installing,
    signed_out, signing_in, ready or failed."""

    def __init__(
        self,
        app_dir: Path,
        find=find_agy,
        ask=account,
        install=None,
        popen=subprocess.Popen,
        run_later=None,
        clock=time.monotonic,
        get_version=version,
    ):
        self.app_dir = Path(app_dir)
        self._find = find
        self._ask = ask
        self._install = install or self._install_now
        self._popen = popen
        self._later = run_later or (lambda fn: threading.Thread(target=fn, daemon=True).start())
        self._clock = clock
        self._get_version = get_version
        self._lock = threading.RLock()
        self._exe: Path | None = None
        self._version = ""
        self._account: dict | None = None
        self._checked_at = -1e9
        self._checking = False
        self._job = ""  # installing, signing_in
        self._error = ""
        self._note = ""
        self._stop = threading.Event()

    @property
    def folder(self) -> Path:
        """Where Abdoh's own checks and Gemini answers run: an empty folder of Abdoh's."""
        return self.app_dir / FOLDER

    def exe(self) -> Path | None:
        with self._lock:
            if self._exe is not None and self._exe.is_file():
                return self._exe
        found = self._find()
        with self._lock:
            if found != self._exe:
                self._exe, self._version = found, ""
            return self._exe

    # ----- what it is now -----

    def status(self) -> dict:
        exe = self.exe()
        with self._lock:
            info = {"error": self._error, "version": self._version, "note": self._note}
            if self._job:
                return {**info, "state": self._job}
            if exe is None:
                return {**info, "state": "failed" if self._error else "missing"}
            self._check(exe)
            info["version"] = self._version  # known once it was asked
            if self._account is None:
                return {**info, "state": "checking"}
            if self._account.get("signed_in"):
                return {**info, "state": "ready", "error": ""}
            return {**info, "state": "failed" if self._error else "signed_out"}

    def ready(self) -> bool:
        """Installed and signed in, as last known (never waits)."""
        return self.status()["state"] == "ready"

    def usable(self) -> bool:
        """For Abdoh's Automatic: ready, or installed and not asked yet (just after Abdoh
        started: if it isn't signed in after all, Automatic goes on to the next account)."""
        return self.status()["state"] in ("ready", "checking")

    def models(self) -> list[dict]:
        with self._lock:
            return list((self._account or {}).get("models") or [])

    def plan(self) -> str:
        """The Google plan's name, as Antigravity says it ("Google AI Pro"), or ""."""
        with self._lock:
            return str((self._account or {}).get("plan") or "")

    def update(self, updater=None) -> bool:
        """Antigravity's own updater. True when its version changed: its models are asked
        again then."""
        from abdoh_core.ai.agents.updates import self_update

        exe = self.exe()
        if exe is None or not (updater or self_update)(exe, "Antigravity", env=plan_env()):
            return False
        with self._lock:
            self._version = ""
        self.refresh()
        return True

    def refresh(self) -> None:
        """Ask Antigravity again (after signing in or out, or a used-up limit)."""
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
            self._ask_now(exe)
            with self._lock:
                self._checking = False

        self._later(run)

    def _ask_now(self, exe: Path) -> dict:
        try:
            found = self._ask(exe, self.folder)
        except Exception as e:  # never in the way
            log.debug("Couldn't check Antigravity", exc_info=True)
            found = {"signed_in": False, "models": [], "model": "", "error": str(e)}
        number = self._get_version(exe) if not self._version else self._version
        with self._lock:
            self._checked_at, self._version = self._clock(), number
            if found.get("error"):  # no answer: ask again soon, and what it said last stays
                self._checked_at -= CHECK_SECONDS - RETRY_SECONDS
            if not (found.get("error") and (self._account or {}).get("signed_in")):
                self._account = found
            if found.get("signed_in"):
                self._error = ""
        return found

    # ----- setting it up -----

    def setup(self) -> dict:
        """Install Antigravity if it isn't there, then sign in if it isn't. Returns status()."""
        with self._lock:
            if self._job:
                return self.status()
            self._error, self._note = "", ""
            known = self._account
        exe = self.exe()
        if exe is None:
            self._install_then_sign_in()
        elif known is None:  # not known yet: maybe it's signed in already
            self._later(self._check_then_sign_in)
        elif not known.get("signed_in"):
            self.sign_in()
        return self.status()

    def _install_then_sign_in(self) -> None:
        if sys.platform != "win32" and self._install == self._install_now:
            with self._lock:
                self._error = NOT_WINDOWS
            return
        with self._lock:
            self._job = "installing"

        def run() -> None:
            try:
                self._install()
                if self.exe() is None:
                    raise RuntimeError(INSTALL_FAILED)
                log.info("Antigravity installed")
            except Exception as e:
                log.warning("Couldn't install Antigravity: %s", e)
                with self._lock:
                    self._job, self._error = "", INSTALL_FAILED
                return
            with self._lock:
                self._job = ""
            self._check_then_sign_in()

        self._later(run)

    def _install_now(self) -> None:
        """Google's official installer for Windows, saved in Abdoh's folder and run hidden
        for this user (it puts agy in %LOCALAPPDATA%\\agy)."""
        import urllib.request

        self.folder.mkdir(parents=True, exist_ok=True)
        script = self.folder / "install.ps1"
        request = urllib.request.Request(INSTALL_URL, headers={"User-Agent": "Abdoh"})
        with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 - https only
            script.write_bytes(response.read())
        shell = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass"]
        try:
            subprocess.run([*shell, "-File", str(script)], cwd=self.folder, env=plan_env(),
                           capture_output=True, timeout=INSTALL_SECONDS,
                           creationflags=NO_WINDOW, check=False)  # fmt: skip
        finally:
            script.unlink(missing_ok=True)

    def _check_then_sign_in(self) -> None:
        exe = self.exe()
        if exe is not None and not self._ask_now(exe).get("signed_in"):
            self.sign_in()

    def sign_in(self) -> dict:
        """Antigravity's Google sign-in, in the browser."""
        exe = self.exe()
        if exe is None:
            return self.setup()
        with self._lock:
            if self._job:
                return self.status()
            self._job, self._error, self._note = "signing_in", "", ""
            self._stop.clear()

        def run() -> None:
            try:
                if not self._sign_in_by_acp(exe):
                    self._sign_in_in_a_window(exe)
            except Exception as e:
                log.warning("Antigravity's sign-in failed: %s", e)
                with self._lock:
                    self._error = NO_SIGN_IN
            with self._lock:
                self._job, self._note = "", ""
            found = self._ask_now(exe)
            with self._lock:
                if not found.get("signed_in") and not self._error and not self._stop.is_set():
                    self._error = SIGN_IN_SLOW

        self._later(run)
        return self.status()

    def _sign_in_by_acp(self, exe: Path) -> bool:
        """Through ACP's `authenticate`; False when Antigravity offers no way to."""
        self.folder.mkdir(parents=True, exist_ok=True)
        agent = AcpAgent([str(exe), "acp"], self.folder, plan_env(), lambda s, u: None,
                         lambda r, p: None, popen=self._popen, name="agy-login")  # fmt: skip
        try:
            agent.hello(60.0)
            method = agent.sign_in_method()
            if not method:
                return False
            try:
                agent.authenticate(method, SIGN_IN_SECONDS)
            except AppServerError as e:
                if e.code == -32601:  # not offered after all
                    return False
                raise
            return True
        finally:
            agent.close()

    def _sign_in_in_a_window(self, exe: Path) -> None:
        """Antigravity's own first run signs in: it opens in a window; Abdoh waits for it."""
        with self._lock:
            self._note = SIGN_IN_WINDOW
        proc = self._popen([str(exe)], cwd=self.folder, env=plan_env(),
                           creationflags=CREATE_NEW_CONSOLE)  # fmt: skip
        try:
            started = self._clock()
            while not self._stop.wait(POLL_SECONDS):
                if self._ask(exe, self.folder).get("signed_in"):
                    return
                if self._clock() - started > SIGN_IN_SECONDS or proc.poll() is not None:
                    return
        finally:
            if proc.poll() is None:
                proc.terminate()

    def cancel(self) -> dict:
        self._stop.set()
        with self._lock:
            self._error = ""
        return self.status()

    def sign_out(self) -> dict:
        """Only Antigravity signs out (`/logout`): it opens in a window for that."""
        exe = self.exe()
        if exe is not None:
            try:
                self._popen([str(exe)], cwd=self.folder, env=plan_env(),
                            creationflags=CREATE_NEW_CONSOLE)  # fmt: skip
                with self._lock:
                    self._note = SIGN_OUT
            except OSError as e:
                log.info("Couldn't open Antigravity to sign out: %s", e)
        with self._lock:
            self._checked_at = self._clock() - CHECK_SECONDS + 30.0  # asked again soon
        return self.status()


_SETUPS: dict[str, AgySetup] = {}


def shared(app_dir: Path) -> AgySetup:
    """The app's one AgySetup (the AI card, Codoh and Abdoh's Gemini brain share it)."""
    key = str(Path(app_dir))
    if key not in _SETUPS:
        _SETUPS[key] = AgySetup(Path(app_dir))
    return _SETUPS[key]
