"""Custom ACP & CLI coding agent registry and built-in community harness presets.

Extends Codoh's built-in 4 providers (Claude Code, Codex, Antigravity, OpenCode) with:
- Ready-to-enable presets for GitHub Copilot CLI, Cursor Agent, Gemini CLI, Grok Build, Pi,
  Kimi Code, and Mistral Vibe (auto-detecting installed binaries via ``shutil.which``).
- User-registered custom ACP or CLI agents stored in ``<app_dir>/custom_agents.json``.
- Lightweight ``CliProcessAgent`` runner for streaming any custom CLI harness with zero extra deps.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import threading
from collections.abc import Callable
from pathlib import Path

from abdoh_core.files import read_text, write_atomic
from abdoh_core.proc import NO_WINDOW

log = logging.getLogger(__name__)

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")

PRESETS: tuple[dict, ...] = (
    {
        "id": "copilot",
        "name": "GitHub Copilot CLI",
        "protocol": "cli",
        "command": "copilot",
        "args": ["-p", "{prompt}"],
        "description": "Official GitHub Copilot coding CLI harness.",
    },
    {
        "id": "cursor",
        "name": "Cursor Agent",
        "protocol": "cli",
        "command": "cursor-agent",
        "args": ["--print", "{prompt}"],
        "description": "Cursor's headless CLI coding agent.",
    },
    {
        "id": "gemini-cli",
        "name": "Gemini CLI",
        "protocol": "acp",
        "command": "gemini",
        "args": ["--experimental-acp"],
        "description": "Google's open-source Gemini CLI via ACP.",
    },
    {
        "id": "grok-build",
        "name": "Grok Build",
        "protocol": "cli",
        "command": "grok",
        "args": ["-p", "{prompt}"],
        "description": "xAI Grok Build terminal coding agent.",
    },
    {
        "id": "pi",
        "name": "Pi Coding Agent",
        "protocol": "acp",
        "command": "pi",
        "args": ["--acp"],
        "description": "Minimalist open-source coding agent via ACP.",
    },
    {
        "id": "kimi-code",
        "name": "Kimi Code",
        "protocol": "cli",
        "command": "kimi",
        "args": ["-p", "{prompt}"],
        "description": "Moonshot Kimi Code CLI agent.",
    },
    {
        "id": "mistral-vibe",
        "name": "Mistral Vibe",
        "protocol": "cli",
        "command": "vibe",
        "args": ["-p", "{prompt}"],
        "description": "Mistral's terminal coding agent.",
    },
)


def _store_path(app_dir: str | Path) -> Path:
    return Path(app_dir) / "custom_agents.json"


def _read_custom(app_dir: str | Path) -> list[dict]:
    path = _store_path(app_dir)
    if not path.is_file():
        return []
    try:
        data = json.loads(read_text(path))
        return [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _write_custom(app_dir: str | Path, rows: list[dict]) -> None:
    path = _store_path(app_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(path, json.dumps(rows, indent=2) + "\n")


def list_registry(app_dir: str | Path, *, which=shutil.which) -> dict:
    """Return all user-configured custom agents + built-in presets with live install status."""
    saved = _read_custom(app_dir)
    saved_ids = {str(s.get("id") or "") for s in saved}
    agents = []
    for item in saved:
        cmd = str(item.get("command") or "")
        exe = which(cmd) if cmd else None
        agents.append({**item, "installed": bool(exe), "resolved": str(exe or "")})
    presets = []
    for preset in PRESETS:
        exe = which(preset["command"])
        presets.append(
            {
                **preset,
                "installed": bool(exe),
                "resolved": str(exe or ""),
                "enabled": preset["id"] in saved_ids,
            }
        )
    return {"ok": True, "agents": agents, "presets": presets}


def save_agent(app_dir: str | Path, spec: dict, *, which=shutil.which) -> dict:
    """Register or update a custom ACP or CLI agent."""
    if not isinstance(spec, dict):
        return {"ok": False, "error": "Invalid agent definition."}
    aid = str(spec.get("id") or "").strip().lower()
    if not _ID_RE.match(aid):
        return {"ok": False, "error": "Agent id must be lowercase letters, digits, - or _."}
    name = str(spec.get("name") or aid).strip()[:60]
    command = str(spec.get("command") or "").strip()
    if not command:
        return {"ok": False, "error": "Command executable is required."}
    protocol = "acp" if str(spec.get("protocol") or "").lower() == "acp" else "cli"
    args_raw = spec.get("args") or []
    if isinstance(args_raw, str):
        args = [a for a in args_raw.split() if a]
    else:
        args = [str(a) for a in args_raw if str(a).strip()]
    env = (
        {str(k): str(v) for k, v in spec.get("env", {}).items()}
        if isinstance(spec.get("env"), dict)
        else {}
    )
    entry = {
        "id": aid,
        "name": name,
        "protocol": protocol,
        "command": command,
        "args": args,
        "env": env,
        "enabled": bool(spec.get("enabled", True)),
        "description": str(spec.get("description") or "").strip()[:160],
    }
    rows = [r for r in _read_custom(app_dir) if r.get("id") != aid]
    rows.append(entry)
    _write_custom(app_dir, rows)
    return {"ok": True, "agent": entry, "registry": list_registry(app_dir, which=which)}


def enable_preset(app_dir: str | Path, preset_id: str, *, which=shutil.which) -> dict:
    """Enable one of the built-in community agent presets."""
    preset = next((p for p in PRESETS if p["id"] == str(preset_id or "").strip()), None)
    if preset is None:
        return {"ok": False, "error": f"Unknown preset: {preset_id}"}
    return save_agent(app_dir, dict(preset), which=which)


def delete_agent(app_dir: str | Path, agent_id: str, *, which=shutil.which) -> dict:
    rows = _read_custom(app_dir)
    kept = [r for r in rows if r.get("id") != str(agent_id or "").strip()]
    _write_custom(app_dir, kept)
    return {
        "ok": True,
        "removed": len(kept) != len(rows),
        "registry": list_registry(app_dir, which=which),
    }


class CliProcessAgent:
    """Lightweight streaming subprocess adapter for any custom CLI coding harness."""

    def __init__(self, spec: dict, folder: str | Path, *, env_extra: dict | None = None) -> None:
        self.spec = dict(spec)
        self.folder = Path(folder)
        self.env_extra = dict(env_extra or {})
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()

    def build_argv(self, prompt: str) -> list[str]:
        cmd = str(self.spec.get("command") or "")
        args = [str(a).replace("{prompt}", prompt) for a in (self.spec.get("args") or [])]
        if "{prompt}" not in " ".join(self.spec.get("args") or []):
            args.append(prompt)
        return [cmd, *args]

    def run_turn(
        self,
        prompt: str,
        on_chunk: Callable[[str], None] | None = None,
        *,
        timeout: int = 300,
    ) -> dict:
        argv = self.build_argv(prompt)
        env = dict(os.environ)
        env.update(self.spec.get("env") or {})
        env.update(self.env_extra)
        try:
            proc = subprocess.Popen(
                argv,
                cwd=str(self.folder),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                creationflags=NO_WINDOW,
            )
        except OSError as exc:
            return {"ok": False, "error": f"Couldn't launch {argv[0]}: {exc}", "output": ""}
        with self._lock:
            self._proc = proc
        lines: list[str] = []
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                lines.append(line)
                if on_chunk is not None:
                    on_chunk(line)
            rc = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.terminate()
            return {"ok": False, "error": "Custom CLI agent timed out.", "output": "".join(lines)}
        finally:
            with self._lock:
                self._proc = None
        return {"ok": rc == 0, "exit_code": rc, "output": "".join(lines).strip()}

    def stop(self) -> None:
        with self._lock:
            proc = self._proc
        if proc is not None:
            try:
                proc.terminate()
            except OSError:
                pass
