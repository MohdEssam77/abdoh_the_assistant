"""Your own agents in Codoh: any coding agent that speaks the Agent Client Protocol (ACP), with
its own sign-in and its own model. GitHub Copilot, Cursor, Gemini CLI, Grok Build, Kimi Code,
Mistral Vibe and pi are known already: adding one is a click once it's installed.

They're kept in `custom_agents.json`. A chat's account is "custom" and its model the agent's id.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
from pathlib import Path

from abdoh_core.ai.agents.acp import modes_of, needs_sign_in
from abdoh_core.ai.agents.antigravity import AntigravityChat
from abdoh_core.files import read_saved, write_atomic
from abdoh_core.proc import child_env

ACCOUNT = AGENT = "custom"
FILE = "custom_agents.json"
GONE = "That agent isn't in your list any more. Add it again under Tools, Your own agents."
NOT_THERE = "{name} isn't installed: Windows can't find “{command}”."
NOT_SIGNED_IN = "{name} isn't signed in. Open it once in a terminal (“{command}”) and sign in."

# How each starts as an ACP server, as the public ACP registry has it; `page`: how to get it
PRESETS = (
    {"id": "copilot", "name": "GitHub Copilot", "command": "copilot", "args": ["--acp"],
     "logo": "copilot", "page": "https://docs.github.com/copilot/how-tos/copilot-cli"},
    {"id": "cursor", "name": "Cursor", "command": "cursor-agent", "args": ["acp"],
     "logo": "cursor", "page": "https://cursor.com/docs/cli/installation"},
    {"id": "gemini-cli", "name": "Gemini CLI", "command": "gemini", "args": ["--acp"],
     "logo": "gemini", "page": "https://github.com/google-gemini/gemini-cli"},
    {"id": "grok", "name": "Grok Build", "command": "grok", "args": ["agent", "stdio"],
     "logo": "grok", "page": "https://docs.x.ai/build/overview"},
    {"id": "kimi", "name": "Kimi Code", "command": "kimi", "args": ["acp"],
     "logo": "kimi", "page": "https://github.com/MoonshotAI/kimi-cli"},
    {"id": "vibe", "name": "Mistral Vibe", "command": "vibe-acp", "args": [],
     "logo": "mistral", "page": "https://github.com/mistralai/mistral-vibe"},
    {"id": "pi", "name": "pi", "command": "pi-acp", "args": [],
     "logo": "pi", "page": "https://github.com/svkozak/pi-acp"},
)  # fmt: skip


def find(command: str, which=shutil.which) -> Path | None:
    """The program behind a command, or None. VS Code's `copilot` is only a stand-in that
    offers to install the real one."""
    found = which(command) if command else None
    return Path(found) if found and "copilot-shim" not in str(found) else None


class CustomAgents:
    """The agents the user added: {id, name, command, args, logo}."""

    def __init__(self, app_dir: str | Path, which=shutil.which) -> None:
        self.path = Path(app_dir) / FILE
        self._which = which
        self._lock = threading.RLock()

    def all(self) -> list[dict]:
        rows = read_saved(self.path, [])
        return [r for r in rows if isinstance(r, dict) and r.get("id") and r.get("command")
                ] if isinstance(rows, list) else []  # fmt: skip

    def get(self, agent_id: str) -> dict | None:
        return next((r for r in self.all() if r["id"] == agent_id), None)

    def exe(self, spec: dict) -> Path | None:
        return find(spec["command"], self._which)

    def why_not(self, agent_id: str) -> str:
        """Why it can't work now, or ""."""
        spec = self.get(agent_id)
        if spec is None:
            return GONE
        return "" if self.exe(spec) else NOT_THERE.format(**spec)

    def models(self) -> list[dict]:
        """As entries of the model list."""
        return [{"id": r["id"], "name": r["name"], "line": " ".join([r["command"], *r["args"]]),
                 "logo": r.get("logo", "")} for r in self.all()]  # fmt: skip

    def listed(self) -> dict:
        mine = self.all()
        there = {r["id"] for r in mine}
        return {
            "ok": True,
            "agents": [{**r, "installed": self.exe(r) is not None} for r in mine],
            "presets": [{**p, "installed": self.exe(p) is not None}
                        for p in PRESETS if p["id"] not in there],
        }  # fmt: skip

    def save(self, spec: dict) -> dict:
        """Add one, or change it (`id`). `args`: a list, or as typed in a terminal."""
        spec = spec if isinstance(spec, dict) else {}
        name = " ".join(str(spec.get("name") or "").split())[:40]
        command, args = str(spec.get("command") or "").strip().strip('"'), spec.get("args") or []
        if isinstance(args, str):
            args = [a.strip('"') for a in re.findall(r'"[^"]*"|\S+', args)]
        if not name or not command:
            return {"ok": False, "error": "Enter a name and the command that starts it."}
        made = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:32] or "agent"
        row = {"id": str(spec.get("id") or "") or made, "name": name, "command": command,
               "args": [str(a) for a in args], "logo": str(spec.get("logo") or "")}  # fmt: skip
        with self._lock:
            rows = self.all()
            if not spec.get("id") and any(r["id"] == row["id"] for r in rows):
                return {"ok": False, "error": f"You have an agent called {name} already."}
            at = next((n for n, r in enumerate(rows) if r["id"] == row["id"]), len(rows))
            rows[at : at + 1] = [row]
            self._write(rows)
        return {**self.listed(), "agent": row}

    def add_preset(self, preset_id: str) -> dict:
        preset = next((p for p in PRESETS if p["id"] == preset_id), None)
        if preset is None:
            return {"ok": False, "error": "Codoh doesn't know that agent."}
        if self.exe(preset) is None:
            return {"ok": False, "error": NOT_THERE.format(**preset)}
        return self.save(preset)

    def delete(self, agent_id: str) -> dict:
        with self._lock:
            self._write([r for r in self.all() if r["id"] != agent_id])
        return self.listed()

    def _write(self, rows: list[dict]) -> None:
        write_atomic(self.path, json.dumps(rows, indent=2, ensure_ascii=False) + "\n")


def tail(mode: str) -> str:
    """ "plan" of "https://agentclientprotocol.com/protocol/session-modes#plan" (Copilot's)."""
    return mode.rsplit("#", 1)[-1].lower()


class CustomChat(AntigravityChat):
    """A chat with one of them. It picks its own model; what it asks before it changes or runs
    something goes by the chat's mode, like with every other agent."""

    agent = AGENT
    REFUSED = "The agent wouldn't go on with that."

    def __init__(self, exe, folder, on_event, spec: dict, popen=subprocess.Popen, **kw):
        kw.pop("model", None)
        super().__init__(exe, folder, on_event, popen=popen, **kw)
        self.spec, self.which, self.who = spec, spec["id"], spec["name"]
        self.START_FAILED = f"Codoh couldn't start {self.who}."
        self.DIED = f"{self.who} stopped unexpectedly."
        self.FRESH = (f"{self.who} couldn't find its earlier session for this chat, so it "
                      "started a new one.")  # fmt: skip

    def command(self) -> list[str]:
        return [str(self.exe), *self.spec["args"]]

    def env(self) -> dict:
        return child_env()

    def set_model(self, model: str) -> None:
        """Its model is its own affair."""

    def wanted_mode(self, session: dict) -> str:
        """Plan is its plan mode. Any other is the one it starts in: it asks there, and Codoh
        answers by the chat's mode. (An "ask" of its own may mean questions only: Cursor's.)"""
        offered = modes_of(session)
        plan = next((m for m in offered if tail(m) == "plan"), "")
        if self.mode == "plan":
            return plan
        first = str((session.get("modes") or {}).get("currentModeId") or "")
        if first and first != plan:
            return first
        usual = (m for name in ("agent", "default", "code", "build") for m in offered
                 if tail(m) == name)  # fmt: skip
        return next(usual, "") or next((m for m in offered if m != plan), "")

    def problem(self, error: Exception) -> tuple[str, bool]:
        if needs_sign_in(error):
            return NOT_SIGNED_IN.format(**self.spec), False
        if getattr(error, "gone", False):
            return self.DIED, False
        return str(error)[:600] or self.DIED, False
