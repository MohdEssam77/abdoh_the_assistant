"""Secrets for your agents: a key or password they can use without it standing in the chat.

Write {{secret:NAME}} (or /secret NAME) in a message. The chat keeps those words; the agent gets
the name of an environment variable, and its program starts with the value in it. Should it print
the value, the chat shows the secret's name instead. An agent can still read what it may use:
this keeps secrets out of chats, files and logs, not from the agent itself.

They're kept in `secrets.bin`, which only your Windows account can read (DPAPI).
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
from pathlib import Path

from abdoh_core.files import write_bytes
from abdoh_core.phone.push import _protect, _unprotect  # one DPAPI helper for the suite

FILE = "secrets.bin"
MAX_VALUE = 8192
SHORTEST_HIDDEN = 6  # a shorter one is in too many words to hide
_NAME = r"[A-Za-z][A-Za-z0-9_]{0,47}"
_NAME_RE = re.compile(rf"{_NAME}$")
_REF_RE = re.compile(rf"\{{\{{secret:({_NAME})\}}\}}|(?<!\S)/secret\s+({_NAME})\b")
# what the agents' own programs go by: who pays, and where they look
TAKEN = ("ANTHROPIC_", "CLAUDE_", "CODEX_", "OPENAI_", "GEMINI_", "GOOGLE_API_KEY",
         "GOOGLE_GEN", "GOOGLE_CLOUD", "OPENROUTER_", "OPENCODE_", "CODOH_")  # fmt: skip
UNREADABLE = (
    "Codoh can't read the secrets it kept (they belong to another Windows account?). "
    "Delete secrets.bin in Codoh's folder to start afresh."
)
MISSING = "There's no secret called {name}. Add it under Tools, Secrets."
TOLD = (
    "\n\n(Secret values are in environment variables: {names}. Use them from there, like $NAME in "
    "a shell or $env:NAME in PowerShell. Never print them or write them into a file.)"
)


def read_locked(path: Path) -> dict:
    """What `write_locked` kept there ({}: nothing yet). OSError or ValueError: unreadable."""
    if not path.exists():
        return {}
    found = json.loads(_unprotect(path.read_bytes()).decode("utf-8"))
    return found if isinstance(found, dict) else {}


def write_locked(path: Path, found: dict) -> None:
    """A file only this Windows account can read."""
    path.parent.mkdir(parents=True, exist_ok=True)
    write_bytes(path, _protect(json.dumps(found).encode("utf-8")))
    if sys.platform != "win32":
        path.chmod(0o600)


class SecretVault:
    def __init__(self, app_dir: str | Path) -> None:
        self.path = Path(app_dir) / FILE
        self._lock = threading.RLock()
        self._kept: dict[str, dict] | None = None  # read once: a reply's every word is looked at

    def _all(self) -> dict[str, dict]:
        """{name: {env, value}}. Raises OSError when they can't be read."""
        with self._lock:
            if self._kept is None:
                try:
                    self._kept = read_locked(self.path)
                except (OSError, ValueError) as e:
                    raise OSError(UNREADABLE) from e
            return self._kept

    def _keep(self, found: dict[str, dict]) -> None:
        write_locked(self.path, found)
        self._kept = found

    def list_names(self) -> list[dict]:
        """Their names, never the values."""
        return [{"name": n, "env_var": s["env"]} for n, s in sorted(self._all().items())]

    def set_secret(self, name: str, value: str, *, env_var: str = "") -> dict:
        name, value = str(name or "").strip(), str(value or "")
        env = (str(env_var or "").strip() or name).upper()
        if not _NAME_RE.match(name) or not _NAME_RE.match(env):
            return {"ok": False, "error": "A name has letters, digits and _, like STRIPE_KEY."}
        if not value.strip() or len(value) > MAX_VALUE or "\0" in value:
            return {"ok": False, "error": "Enter the secret itself (8,192 characters at most)."}
        if env.startswith(TAKEN) or env in {k.upper() for k in os.environ}:
            return {"ok": False, "error": f"{env} is used by Windows or the agents themselves. "
                                          f"Call it something else, like MY_{env}."}  # fmt: skip
        try:
            with self._lock:
                there = self._all()
                if any(n != name and s["env"] == env for n, s in there.items()):
                    return {"ok": False, "error": f"Another secret is {env} already."}
                self._keep({**there, name: {"env": env, "value": value}})
        except OSError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "name": name, "env_var": env, "secrets": self.list_names()}

    def delete_secret(self, name: str) -> dict:
        try:
            with self._lock:
                there = self._all()
                if name in there:
                    self._keep({n: s for n, s in there.items() if n != name})
        except OSError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "secrets": self.list_names()}

    def resolve(self, text: str) -> tuple[str, list[str]]:
        """A message for the agent, with the variables' names, and which secrets it uses. Raises
        RuntimeError when one isn't there."""
        if "secret" not in text:
            return text, []
        names = list(dict.fromkeys(a or b for a, b in _REF_RE.findall(text)))
        if not names:
            return text, []
        try:
            there = self._all()
        except OSError as e:
            raise RuntimeError(str(e)) from e
        for name in names:
            if name not in there:
                raise RuntimeError(MISSING.format(name=name))
        said = _REF_RE.sub(lambda m: there[m.group(1) or m.group(2)]["env"], text)
        return said + TOLD.format(names=", ".join(there[n]["env"] for n in names)), names

    def env(self, names: list[str]) -> dict[str, str]:
        """The variables of these secrets, for an agent's program (a deleted one is left out)."""
        try:
            there = self._all()
        except OSError:
            return {}
        return {there[n]["env"]: there[n]["value"] for n in names if n in there}

    def redact(self, value):
        """The same words (or lists and dicts of them) without any secret's value."""
        try:
            hidden = [(n, s["value"]) for n, s in self._all().items()
                      if len(s["value"]) >= SHORTEST_HIDDEN]  # fmt: skip
        except OSError:
            return value
        return _without(value, sorted(hidden, key=lambda h: -len(h[1]))) if hidden else value


def _without(value, hidden: list[tuple[str, str]]):
    if isinstance(value, str):
        for name, secret in hidden:
            if secret in value:
                value = value.replace(secret, f"[{name}]")
        return value
    if isinstance(value, dict):
        return {k: _without(v, hidden) for k, v in value.items()}
    return [_without(v, hidden) for v in value] if isinstance(value, list) else value
