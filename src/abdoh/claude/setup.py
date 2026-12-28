"""Connect Claude from the app: is Claude Code installed, signed in, and with which plan?

Abdoh never handles your Claude account. Signing in happens in your browser, on Anthropic's
sign-in page: Claude Code's own sign-in (`claude auth login`) runs in the background, without a
window, and opens it; Abdoh only asks Claude Code whether it's signed in (`claude auth status`).
An API key, if you use one, is your own and stays in Abdoh's settings folder on this computer.
"""

import logging
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

from abdoh.claude import effort
from abdoh.claude.brain import NOT_CONNECTED, BrainError, make_brain
from abdoh.claude.code import (
    NO_WINDOW,
    auth_status,
    child_env,
    find_claude_code,
    list_connectors,
    plan_models,
)
from abdoh.config import (
    ANTHROPIC_KEY,
    GEMINI_KEY,
    OPENROUTER_KEY,
    Config,
    api_key_source,
    save_api_key,
)

log = logging.getLogger(__name__)

INSTALL_URL = "https://claude.ai/install.ps1"  # Anthropic's official Windows installer
KEY_PREFIX = "sk-ant-"
SIGN_IN_MINUTES = 10  # then a sign-in nobody finished in the browser stops waiting
INSTALL_MINUTES = 15
_URL = re.compile(r"https://\S+")


class SetupError(RuntimeError):
    """Something in connecting Claude didn't work; the message is safe to show."""


def using(cfg: Config, exe: Path | None) -> str | None:
    """Which account answers first: "code" (your Claude account), "api" (your key),
    "openrouter" (your OpenRouter key), "chatgpt" (your ChatGPT plan), or None. In Automatic,
    the first one there in `claude.order` that isn't resting."""
    from abdoh.claude.brain import auto_accounts
    from abdoh_core.ai import health

    backend = cfg.claude.backend
    if backend == "code":
        return "code" if exe else None
    if backend == "api":
        return "api" if cfg.has_api_key else None
    if backend == "openrouter":
        return "openrouter" if cfg.has_openrouter_key else None
    if backend == "chatgpt":
        from abdoh.claude.chatgpt import Account

        return "chatgpt" if Account.of(cfg).connected else None
    if backend == "gemini":
        from abdoh_core.ai.agents import agy_setup

        return "gemini" if agy_setup.shared(cfg.app_dir).exe() else None
    if backend == "gemini_key":
        return "gemini_key" if cfg.has_gemini_key else None
    if backend != "auto":
        return None
    accounts = auto_accounts(cfg, lambda _path: exe)
    if not cfg.claude.fallback:
        accounts = accounts[:1]
    free = [a for a in accounts if not health.resting(a)]
    return (free or accounts or [None])[0]


def claude_state(cfg: Config, find=find_claude_code, status=auth_status) -> dict:
    """Everything the app shows about the Claude connection (no secrets)."""
    exe = find(cfg.claude.code_path)
    info = (status(exe) or {}) if exe else {}
    signed_in = bool(info.get("loggedIn"))
    plan = info.get("subscriptionType") or info.get("planTier") or ""
    method = info.get("authMethod") or ""
    via = using(cfg, exe)
    if cfg.claude.backend == "off":
        summary = "No AI is connected: your commands and Abdoh's own skills still work."
    elif via == "code" and signed_in:
        kind = f"{plan.capitalize()} plan" if plan else "Claude account"
        if method != "claude.ai":
            kind = "Claude Console account"
        summary = f"Connected with your {kind}."
    elif via == "code":
        summary = "Claude Code is installed, but not signed in."
    elif via == "api":
        summary = "Connected with your API key."
    elif via == "openrouter":
        summary = (
            f"Connected through OpenRouter ({cfg.claude.openrouter_model or 'openrouter/auto'})."
        )
    elif via == "chatgpt":
        from abdoh.claude.chatgpt import Account

        if Account.of(cfg).plan_usage:
            model = cfg.claude.chatgpt_model
            summary = f"Using your ChatGPT plan{f' ({model})' if model else ''}."
        else:
            summary = "ChatGPT is connected, but Abdoh may not use your plan yet."
    elif via == "gemini":
        model = cfg.claude.gemini_model
        summary = f"Using your Gemini plan{f' ({model})' if model else ''}, through Antigravity."
    elif via == "gemini_key":
        summary = f"Connected with your Gemini API key ({cfg.claude.gemini_key_model})."
    else:
        summary = "Not connected."
    from abdoh.claude import chatgpt
    from abdoh.claude.brain import auto_accounts
    from abdoh.config import ai_order
    from abdoh_core.ai import health
    from abdoh_core.ai.agents import agy_setup

    gemini = agy_setup.shared(cfg.app_dir).status()
    signed = {
        health.CODE: signed_in,
        health.CHATGPT: chatgpt.Account.of(cfg).plan_usage,
        health.GEMINI: gemini["state"] == "ready",
    }
    for account, now_in in signed.items():  # signed in again: it doesn't rest anymore
        problem = health.of(account)
        if now_in and problem and problem["kind"] == "signed_out":
            health.forget(account)
    return {
        "installed": bool(exe),
        "signed_in": signed_in,
        "plan": plan,
        "method": method,
        "has_api_key": cfg.has_api_key,
        "api_key_source": api_key_source(cfg.app_dir, ANTHROPIC_KEY) if cfg.has_api_key else "",
        "has_openrouter_key": cfg.has_openrouter_key,
        "openrouter_key_source": (
            api_key_source(cfg.app_dir, OPENROUTER_KEY) if cfg.has_openrouter_key else ""
        ),
        "health": health.snapshot(),
        "order": ai_order(cfg.claude.order),  # Automatic's, and the ones it has now
        "present": auto_accounts(cfg, lambda _path: exe),
        "has_gemini_key": cfg.has_gemini_key,
        "gemini_key_source": (
            api_key_source(cfg.app_dir, GEMINI_KEY) if cfg.has_gemini_key else ""
        ),
        "gemini": gemini,
        "gemini_model": cfg.claude.gemini_model,
        "gemini_key_model": cfg.claude.gemini_key_model,
        "openrouter_model": cfg.claude.openrouter_model,
        "backend": cfg.claude.backend,
        "using": via,
        "connected": (via == "code" and signed_in)
        or via in ("api", "openrouter", "gemini_key")
        or (via == "gemini" and gemini["state"] == "ready")
        or (via == "chatgpt" and chatgpt.connected(cfg)),
        "chatgpt": chatgpt.state(cfg),
        "summary": summary,
    }


CONNECTORS_URL = "https://claude.ai/settings/connectors"


def connectors(cfg: Config, find=find_claude_code, listing=list_connectors) -> dict:
    """The services connected to your Claude account and which ones Abdoh may use. Only
    with Claude Code (your account); takes a few seconds (Claude Code checks each one)."""
    exe = find(cfg.claude.code_path)
    if using(cfg, exe) != "code":
        return {"available": False, "reason": "Connectors need Claude Code (your Claude account)."}
    try:
        found = listing(exe)
    except BrainError as e:
        return {"available": False, "reason": str(e)}
    names = [c["name"] for c in found]
    allowed = cfg.claude.connectors
    missing = [{"name": n, "status": "not connected"} for n in allowed if n not in names]
    return {
        "available": True,
        "connectors": [{**c, "on": c["name"] in allowed} for c in found + missing],
        "url": CONNECTORS_URL,
    }


class Background:
    """A helper running without a window (Claude Code's sign-in, its installer). What it says
    goes to the log; the first link it prints is kept (the sign-in page, in case the browser
    didn't open); it's stopped after `minutes` if it's still waiting."""

    def __init__(self, what: str, args: list[str], popen, minutes: float, env=None, timer=None):
        self.what = what
        self.url = ""
        self._link = threading.Event()
        self.proc = popen(
            args,
            stdin=subprocess.PIPE,  # open (never written): Claude Code waits for the browser
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            creationflags=NO_WINDOW,
        )
        threading.Thread(target=self._read, name=f"abdoh-{what}", daemon=True).start()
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
                continue  # the sign-in link isn't for the log
            if line:
                log.info("%s: %s", self.what, line)
        self._link.set()
        log.info("%s finished (%s)", self.what, self.proc.wait())

    def link(self, seconds: float) -> str:
        """The link it printed, waiting at most `seconds` for it ("" if none)."""
        self._link.wait(seconds)
        return self.url

    def stop(self) -> None:
        self._stopper.cancel()
        if self.proc.poll() is None:
            log.info("Stopped %s: nobody finished it", self.what)
            self.proc.kill()


_running: dict[str, Background] = {}  # one sign-in, one install at a time


def _start(what: str, *args, **kwargs) -> Background:
    old = _running.pop(what, None)
    if old is not None:
        old.stop()  # pressed again: the new one counts
    _running[what] = job = Background(what, *args, **kwargs)
    return job


def install_claude_code(popen=subprocess.Popen, platform: str = sys.platform, timer=None) -> None:
    """Run Anthropic's official installer in the background (the app shows when it's done)."""
    if platform != "win32":
        raise SetupError("Install Claude Code from code.claude.com/docs/en/setup, then come back.")
    script = f"irm {INSTALL_URL} | iex"
    try:
        _start(
            "Claude Code's installer",
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            popen,
            INSTALL_MINUTES,
            timer=timer,
        )
    except OSError as e:
        raise SetupError(f"Couldn't start the installer: {e}") from e


def sign_in(exe: Path, popen=subprocess.Popen, timer=None, wait: float = 5.0) -> str:
    """Start Claude Code's own sign-in in the background: it opens Anthropic's sign-in page in
    your browser and waits there. Returns that page's link, in case the browser didn't open."""
    try:
        job = _start(
            "Claude Code's sign-in",
            [str(exe), "auth", "login", "--claudeai"],
            popen,
            SIGN_IN_MINUTES,
            env=child_env(),  # with the account, not a key
            timer=timer,
        )
    except OSError as e:
        raise SetupError(f"Couldn't open Claude Code's sign-in: {e}") from e
    return job.link(wait)


def sign_out(exe: Path, run=subprocess.run) -> None:
    try:
        run(
            [str(exe), "auth", "logout"],
            capture_output=True,
            timeout=30,
            env=child_env(),
            creationflags=NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError) as e:
        raise SetupError(f"Couldn't sign out: {e}") from e


_KEY_CHARS = re.compile(r"[!-~]+")  # printable ASCII, no spaces: what a key is made of


def _clean_key(key: str, prefix: str, kind: str) -> str:
    key = (key or "").strip()
    if not key:
        return ""
    if not _KEY_CHARS.fullmatch(key):
        raise SetupError(
            f"That {kind} key has a space or a character a key can't have. Copy it again and "
            "paste it."
        )
    if prefix and not key.startswith(prefix):
        raise SetupError(f"That doesn't look like an {kind} key (they start with {prefix}).")
    return key


def _save_key(cfg: Config, key: str, name: str) -> None:
    try:
        save_api_key(cfg.env_path, key, name)
    except OSError as e:
        log.warning("Couldn't save %s: %s", name, e)
        raise SetupError(f"Couldn't save the key: {e.strerror or e}.") from e
    if key:
        try:
            os.chmod(cfg.env_path, 0o600)  # only you (has little effect on Windows)
        except OSError:
            pass


def _check_online(check, key: str, kind: str) -> str:
    """Ask the service whether the key works. Raises SetupError when it's rejected; returns a
    note ("" when it works)."""
    try:
        ok = check(key)
    except Exception as e:
        log.info("Couldn't check the %s key: %r", kind, e)
        return f"The key is saved, but {kind} couldn't be reached to check it just now."
    if not ok:
        raise SetupError(f"{kind} rejected that key. Check it and paste it again.")
    return ""


def anthropic_key_works(key: str, http=None) -> bool:
    """Is the key accepted? (Listing the models costs nothing.) Raises on a connection problem."""
    import httpx

    get = (http or httpx).get
    r = get(
        "https://api.anthropic.com/v1/models",
        headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
        timeout=10.0,
    )
    if r.status_code in (401, 403):
        return False
    return True


def set_api_key(cfg: Config, key: str, check=None) -> str:
    """Save your own Anthropic API key (or remove it with "") in Abdoh's .env file. Returns a
    note for the page ("" when there's nothing to add)."""
    from abdoh_core.ai import health

    key = _clean_key(key, KEY_PREFIX, "Anthropic API")
    check = anthropic_key_works if check is None else check
    note = _check_online(check, key, "Anthropic") if key and check else ""
    _save_key(cfg, key, ANTHROPIC_KEY)
    health.forget(health.API)
    return note


def set_openrouter_key(cfg: Config, key: str, check=None) -> str:
    """Save your own OpenRouter key (or remove it with "") in Abdoh's .env file. Returns a
    note for the page ("" when there's nothing to add)."""
    from abdoh.claude import openrouter
    from abdoh_core.ai import health

    key = _clean_key(key, openrouter.KEY_PREFIX, "OpenRouter")
    check = openrouter.key_works if check is None else check
    note = _check_online(check, key, "OpenRouter") if key and check else ""
    _save_key(cfg, key, OPENROUTER_KEY)
    health.forget(health.OPENROUTER)
    return note


def set_gemini_key(cfg: Config, key: str, check=None) -> str:
    """Save your own Gemini API key (Google AI Studio; or remove it with "") in Abdoh's .env
    file. Returns a note for the page ("" when there's nothing to add)."""
    from abdoh.claude import gemini
    from abdoh_core.ai import health

    key = _clean_key(key, "", "Gemini API")
    if key.startswith(gemini.NOT_GEMINI):
        raise SetupError("That looks like another service's key, not a Gemini API key.")
    check = gemini.key_works if check is None else check
    note = _check_online(check, key, "Google") if key and check else ""
    _save_key(cfg, key, GEMINI_KEY)
    health.forget(health.GEMINI_KEY)
    return note


def gemini_models(cfg: Config) -> dict:
    """The Gemini models to pick from in Settings: the plan's (Antigravity's) and the key's."""
    from abdoh.claude import gemini
    from abdoh_core.ai.agents import agy_setup
    from abdoh_core.ai.agents.models import fold_efforts

    plan = fold_efforts(agy_setup.shared(cfg.app_dir).models())
    out = {"ok": True, "plan": plan, "key": []}
    if cfg.gemini_api_key:
        try:
            out["key"] = gemini.key_models(cfg.gemini_api_key)
        except BrainError as e:
            out.update(ok=False, error=str(e))
    return out


def openrouter_models() -> dict:
    """The models on OpenRouter, for picking one in Settings."""
    from abdoh.claude.openrouter import models

    try:
        found = models()
    except BrainError as e:
        return {"ok": False, "error": str(e), "models": []}
    listed = []
    for m in found:
        said = m.get("reasoning") or {}
        listed.append({**{k: v for k, v in m.items() if k != "reasoning"},
                       "efforts": effort.openrouter(said),
                       "default_effort": str(said.get("default_effort") or "")})  # fmt: skip
    return {"ok": True, "models": effort.learn("openrouter", listed)}


_claude_models: dict[tuple, list[dict]] = {}  # kept while Claude Code (or the key) is the same


def claude_models(cfg: Config, which: str = "code") -> dict:
    """Claude's models with their efforts: your plan's ("code", as Claude Code says) or your API
    key's ("api")."""
    try:
        if which == "api":
            kept = ("api", cfg.anthropic_api_key)
            ask = lambda: _api_models(cfg.anthropic_api_key)  # noqa: E731
        else:
            exe = find_claude_code(cfg.claude.code_path)
            if exe is None:
                raise BrainError("Claude Code isn't installed.")
            kept = ("code", str(exe), exe.stat().st_mtime)
            ask = lambda: plan_models(exe)  # noqa: E731
        if kept not in _claude_models:
            _claude_models[kept] = ask()
    except (BrainError, OSError) as e:
        return {"ok": False, "error": str(e), "models": []}
    return {"ok": True, "models": effort.learn(which, _claude_models[kept])}


def _api_models(key: str) -> list[dict]:
    import anthropic

    try:
        found = anthropic.Anthropic(api_key=key, timeout=15, max_retries=1).models.list(limit=100)
    except anthropic.AnthropicError as e:
        log.info("Couldn't list the API key's models: %s", e)
        raise BrainError("Couldn't get the models of your Claude API key.") from e
    return [{"id": m.id, "name": m.display_name, "efforts": effort.claude_api(m.capabilities)}
            for m in found.data if m.lifecycle != "retired"]  # fmt: skip


def account_models(cfg: Config, account: str) -> list[dict]:
    """The models of one AI account ({"id", "name", "efforts", "default_effort"}); [] when it
    can't say."""
    found = _account_models(cfg, account)
    if found:
        _models_known[account] = found
    return found


def models_known(account: str) -> list[dict] | None:
    """What account_models said last; None before it was asked."""
    return _models_known.get(account)


_models_known: dict[str, list[dict]] = {}


def _account_models(cfg: Config, account: str) -> list[dict]:
    if account in ("code", "api"):
        return claude_models(cfg, account)["models"]
    if account == "openrouter":
        return openrouter_models()["models"]
    if account == "chatgpt":
        from abdoh.claude import chatgpt

        return chatgpt.models(cfg).get("models") or []
    if account in ("gemini", "gemini_key"):
        return gemini_models(cfg)["plan" if account == "gemini" else "key"]
    return []


def openrouter_pictures(cfg: Config) -> dict:
    """For the Claude card: the models that make pictures, the chosen one's price, and the
    credit left (when OpenRouter tells a normal key)."""
    from abdoh.claude import openrouter

    try:
        models = openrouter.image_models()
    except Exception as e:
        log.info("Couldn't list the picture models: %s", e)
        return {"ok": False, "error": "Couldn't get OpenRouter's picture models.", "models": []}
    chosen = cfg.claude.openrouter_image_model or openrouter.DEFAULT_IMAGE_MODEL
    try:
        left = openrouter.credit_left(cfg.openrouter_api_key) if cfg.openrouter_api_key else None
    except Exception:
        left = None
    return {
        "ok": True,
        "models": models,
        "chosen": chosen,
        "price": openrouter.picture_price(chosen),
        "credit": left,
    }


def picture_price(model: str) -> dict:
    from abdoh.claude import openrouter

    return {"price": openrouter.picture_price(str(model))}


def check_connection(cfg: Config, which: str = "", make=make_brain, make_for=None) -> dict:
    """Ask the AI for one word. Uses a tiny bit of your plan or key. `which`: one account
    (abdoh.claude.health's names), whatever "Use" says; "" is the one that answers now."""
    from abdoh.claude.brain import brain_for
    from abdoh_core.ai import health

    if which:
        brain = (make_for or brain_for)(cfg, which, chosen=True)
        if brain is None:
            return {"ok": False, "error": NOT_THERE.get(which, NOT_CONNECTED)}
    else:
        brain = make(cfg)
        if brain is None:
            return {"ok": False, "error": NOT_CONNECTED}
    # Automatic keeps its own accounts' health as it goes
    account = which or ("" if hasattr(brain, "accounts") else getattr(brain, "account_id", ""))
    try:
        reply = "".join(brain.stream("Reply with just the word OK.")).strip()
    except BrainError as e:
        until = health.rest_until(e.kind, e.resets_at)
        health.failed(account, e.kind, str(e), until, resets_at=e.resets_at)
        return {"ok": False, "error": str(e), **({"kind": e.kind} if e.kind else {})}
    except Exception as e:
        log.exception("The AI test failed")
        return {"ok": False, "error": f"The AI couldn't answer: {e}"}
    finally:
        brain.close()
    health.worked(account)
    return {"ok": True, "reply": reply[:200], "via": brain.ai() if which else brain.name}


NOT_THERE = {
    "code": "Claude Code isn't installed.",
    "api": "There's no Claude API key.",
    "openrouter": "There's no OpenRouter key.",
    "chatgpt": "Your ChatGPT plan isn't connected.",
    "gemini": "Antigravity isn't installed: install it under Gemini plan first.",
    "gemini_key": "There's no Gemini API key.",
}
