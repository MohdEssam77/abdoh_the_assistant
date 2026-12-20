"""Shared non-UI AI account discovery, status, key management, and CLI sign-in helpers.

Parameterized by `app_dir` and `env_path` so both Abdoh and Codoh share one implementation
with zero imports from either app package.
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

from abdoh_core.ai import health, openrouter_api
from abdoh_core.ai.agents import agy_setup, codex_setup
from abdoh_core.env import (
    ANTHROPIC_KEY,
    GEMINI_KEY,
    OPENROUTER_KEY,
    api_key_source,
    read_api_key,
    save_api_key,
)
from abdoh_core.proc import NO_WINDOW, auth_status, child_env, find_claude_code

log = logging.getLogger(__name__)

INSTALL_URL = "https://claude.ai/install.ps1"
ANTHROPIC_KEY_PREFIX = "sk-ant-"
OPENROUTER_KEY_PREFIX = openrouter_api.KEY_PREFIX
GEMINI_OPENAI_API = "https://generativelanguage.googleapis.com/v1beta/openai"
NOT_GEMINI_PREFIXES = ("sk-ant-", "sk-or-", "sk-")
SIGN_IN_MINUTES = 10
INSTALL_MINUTES = 15

_URL = re.compile(r"https://\S+")
_KEY_CHARS = re.compile(r"[!-~]+")


class AccountSetupError(RuntimeError):
    """Raised when saving a key or launching an account setup step fails."""


class BackgroundJob:
    """Runs a CLI installer or browser sign-in flow without a console window."""

    def __init__(self, what: str, args: list[str], popen, minutes: float, env=None, timer=None):
        self.what = what
        self.url = ""
        self._link = threading.Event()
        self.proc = popen(
            args,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            creationflags=NO_WINDOW,
        )
        threading.Thread(target=self._read, name=f"abdoh-core-{what}", daemon=True).start()
        self._stopper = (timer or threading.Timer)(minutes * 60, self.stop)
        self._stopper.daemon = True
        self._stopper.start()

    def _read(self) -> None:
        for line in self.proc.stdout or []:
            line = line.rstrip()
            found = _URL.search(line)
            if found and not self.url:
                self.url = found[0]
                self._link.set()
                continue
            if line:
                log.info("%s: %s", self.what, line)
        self._link.set()
        log.info("%s finished (%s)", self.what, self.proc.wait())

    def link(self, seconds: float) -> str:
        self._link.wait(seconds)
        return self.url

    def stop(self) -> None:
        self._stopper.cancel()
        if self.proc.poll() is None:
            log.info("Stopped %s: timed out waiting", self.what)
            self.proc.kill()


_running: dict[str, BackgroundJob] = {}


def _start_job(what: str, *args, **kwargs) -> BackgroundJob:
    old = _running.pop(what, None)
    if old is not None:
        old.stop()
    _running[what] = job = BackgroundJob(what, *args, **kwargs)
    return job


# ----- Claude Code -----


def claude_status(
    code_path: str = "",
    *,
    find=find_claude_code,
    status=auth_status,
) -> dict:
    """Inspect Claude Code CLI installation and sign-in state."""
    exe = find(code_path)
    info = (status(exe) or {}) if exe else {}
    signed_in = bool(info.get("loggedIn"))
    plan = str(info.get("subscriptionType") or info.get("planTier") or "")
    method = str(info.get("authMethod") or "")
    return {
        "installed": bool(exe),
        "exe": str(exe) if exe else "",
        "signed_in": signed_in,
        "plan": plan,
        "method": method,
        "ready": bool(exe and signed_in),
    }


def install_claude_code(popen=subprocess.Popen, platform: str = sys.platform, timer=None) -> None:
    """Run Anthropic's official Claude Code installer in the background."""
    if platform != "win32":
        raise AccountSetupError(
            "Install Claude Code from code.claude.com/docs/en/setup, then come back."
        )
    script = f"irm {INSTALL_URL} | iex"
    try:
        _start_job(
            "Claude Code's installer",
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            popen,
            INSTALL_MINUTES,
            timer=timer,
        )
    except OSError as e:
        raise AccountSetupError(f"Couldn't start the installer: {e}") from e


def sign_in_claude_code(exe: Path, popen=subprocess.Popen, timer=None, wait: float = 5.0) -> str:
    """Start `claude auth login --claudeai` in the background and return the browser URL."""
    try:
        job = _start_job(
            "Claude Code's sign-in",
            [str(exe), "auth", "login", "--claudeai"],
            popen,
            SIGN_IN_MINUTES,
            env=child_env(),
            timer=timer,
        )
    except OSError as e:
        raise AccountSetupError(f"Couldn't open Claude Code's sign-in: {e}") from e
    return job.link(wait)


def sign_out_claude_code(exe: Path, run=subprocess.run) -> None:
    """Run `claude auth logout`."""
    try:
        run(
            [str(exe), "auth", "logout"],
            capture_output=True,
            timeout=30,
            env=child_env(),
            creationflags=NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError) as e:
        raise AccountSetupError(f"Couldn't sign out: {e}") from e


# ----- Codex (ChatGPT) & Antigravity (Gemini) -----


def codex_status(app_dir: Path, *, setup=None) -> dict:
    mgr = setup if setup is not None else codex_setup.shared(Path(app_dir))
    return dict(mgr.status())


def setup_codex(app_dir: Path, *, setup=None) -> dict:
    mgr = setup if setup is not None else codex_setup.shared(Path(app_dir))
    return dict(mgr.setup())


def sign_in_codex(app_dir: Path, *, setup=None) -> dict:
    mgr = setup if setup is not None else codex_setup.shared(Path(app_dir))
    return dict(mgr.sign_in())


def antigravity_status(app_dir: Path, *, setup=None) -> dict:
    mgr = setup if setup is not None else agy_setup.shared(Path(app_dir))
    return dict(mgr.status())


def sign_in_antigravity(app_dir: Path, *, setup=None) -> dict:
    mgr = setup if setup is not None else agy_setup.shared(Path(app_dir))
    return dict(mgr.sign_in())


# ----- API Keys (Anthropic, OpenRouter, Gemini) -----


def clean_key(key: str, prefix: str, kind: str) -> str:
    cleaned = (key or "").strip()
    if not cleaned:
        return ""
    if not _KEY_CHARS.fullmatch(cleaned):
        raise AccountSetupError(
            f"That {kind} key has a space or a character a key can't have. "
            "Copy it again and paste it."
        )
    if prefix and not cleaned.startswith(prefix):
        raise AccountSetupError(f"That doesn't look like an {kind} key (they start with {prefix}).")
    return cleaned


def _write_env_key(env_path: Path, key: str, name: str) -> None:
    try:
        save_api_key(env_path, key, name)
    except OSError as e:
        log.warning("Couldn't save %s: %s", name, e)
        raise AccountSetupError(f"Couldn't save the key: {e.strerror or e}.") from e
    if key:
        try:
            os.chmod(env_path, 0o600)
        except OSError:
            pass


def _verify_online(check, key: str, kind: str) -> str:
    try:
        ok = check(key)
    except Exception as e:
        log.info("Couldn't check the %s key: %r", kind, e)
        return f"The key is saved, but {kind} couldn't be reached to check it just now."
    if not ok:
        raise AccountSetupError(f"{kind} rejected that key. Check it and paste it again.")
    return ""


def anthropic_key_works(key: str, http=None) -> bool:
    import httpx

    get = (http or httpx).get
    r = get(
        "https://api.anthropic.com/v1/models",
        headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
        timeout=10.0,
    )
    return r.status_code not in (401, 403)


def openrouter_key_works(key: str, http=None) -> bool:
    return openrouter_api.check_key(key, http=http)


def gemini_key_works(key: str, http=None) -> bool:
    import httpx

    get = (http or httpx).get
    r = get(
        f"{GEMINI_OPENAI_API}/models",
        headers={"Authorization": f"Bearer {key}"},
        timeout=10.0,
    )
    return r.status_code not in (401, 403)


def save_anthropic_key(env_path: Path, key: str, *, check=None) -> str:
    cleaned = clean_key(key, ANTHROPIC_KEY_PREFIX, "Anthropic API")
    verifier = anthropic_key_works if check is None else check
    note = _verify_online(verifier, cleaned, "Anthropic") if cleaned and verifier else ""
    _write_env_key(Path(env_path), cleaned, ANTHROPIC_KEY)
    health.forget(health.API)
    return note


def save_openrouter_key(env_path: Path, key: str, *, check=None) -> str:
    cleaned = clean_key(key, OPENROUTER_KEY_PREFIX, "OpenRouter")
    verifier = openrouter_key_works if check is None else check
    note = _verify_online(verifier, cleaned, "OpenRouter") if cleaned and verifier else ""
    _write_env_key(Path(env_path), cleaned, OPENROUTER_KEY)
    health.forget(health.OPENROUTER)
    return note


def save_gemini_key(env_path: Path, key: str, *, check=None) -> str:
    cleaned = clean_key(key, "", "Gemini API")
    if cleaned.startswith(NOT_GEMINI_PREFIXES):
        raise AccountSetupError("That looks like another service's key, not a Gemini API key.")
    verifier = gemini_key_works if check is None else check
    note = _verify_online(verifier, cleaned, "Google") if cleaned and verifier else ""
    _write_env_key(Path(env_path), cleaned, GEMINI_KEY)
    health.forget(health.GEMINI_KEY)
    return note


def openrouter_credits(key: str, *, http=None, fresh: bool = False) -> float | None:
    if not key:
        return None
    return openrouter_api.credit_left(key, http=http, fresh=fresh)


def accounts_summary(
    app_dir: Path,
    *,
    code_path: str = "",
    find_claude=find_claude_code,
    claude_auth=auth_status,
    codex=None,
    agy=None,
) -> dict:
    """Unified non-UI status snapshot of all supported AI accounts for an app directory."""
    root = Path(app_dir)
    claude_info = claude_status(code_path, find=find_claude, status=claude_auth)
    codex_info = codex_status(root, setup=codex)
    agy_info = antigravity_status(root, setup=agy)
    has_api = bool(read_api_key(root, ANTHROPIC_KEY))
    has_or = bool(read_api_key(root, OPENROUTER_KEY))
    has_gem_key = bool(read_api_key(root, GEMINI_KEY))
    return {
        health.CODE: claude_info,
        health.CHATGPT: {
            **codex_info,
            "ready": codex_info.get("state") == "ready",
        },
        health.GEMINI: {
            **agy_info,
            "ready": agy_info.get("state") == "ready",
        },
        health.API: {
            "has_key": has_api,
            "source": api_key_source(root, ANTHROPIC_KEY) if has_api else "",
            "ready": has_api,
        },
        health.OPENROUTER: {
            "has_key": has_or,
            "source": api_key_source(root, OPENROUTER_KEY) if has_or else "",
            "ready": has_or,
        },
        health.GEMINI_KEY: {
            "has_key": has_gem_key,
            "source": api_key_source(root, GEMINI_KEY) if has_gem_key else "",
            "ready": has_gem_key,
        },
        "health": health.snapshot(),
    }
