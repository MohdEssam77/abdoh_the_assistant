"""Execution target and session runner seam for local and future cloud agent execution."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from abdoh_core.ai.agents import AGENTS, Agent
from abdoh_core.ai.agents import opencode as opencode_module
from abdoh_core.ai.agents.antigravity import AntigravityChat
from abdoh_core.ai.agents.claude import ClaudeChat
from abdoh_core.ai.agents.codex import CodexChat
from abdoh_core.ai.agents.custom import GONE as CUSTOM_GONE
from abdoh_core.ai.agents.custom import CustomChat
from abdoh_core.proc import find_claude_code

LOCAL = "local"
CLOUD = "cloud"


class RunnerError(RuntimeError):
    """Raised when a session runner cannot start an agent for a target."""


class UnsupportedTargetError(RunnerError):
    """Raised when a runner does not support the requested execution target or agent."""


@dataclass(frozen=True)
class ExecutionTarget:
    """Where a coding agent session executes (local filesystem today, cloud sandbox in Phase 3)."""

    kind: str = LOCAL  # "local" | "cloud"
    folder: Path | None = None
    branch: str = ""
    remote_repo: str = ""
    worktree: str = ""

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "folder": str(self.folder) if self.folder is not None else "",
            "branch": self.branch,
            "remote_repo": self.remote_repo,
            "worktree": self.worktree,
        }

    @classmethod
    def from_dict(cls, data: dict | None) -> ExecutionTarget:
        if not isinstance(data, dict):
            return cls()
        raw_folder = str(data.get("folder") or "").strip()
        return cls(
            kind=str(data.get("kind") or LOCAL),
            folder=Path(raw_folder) if raw_folder else None,
            branch=str(data.get("branch") or ""),
            remote_repo=str(data.get("remote_repo") or ""),
            worktree=str(data.get("worktree") or ""),
        )


@runtime_checkable
class SessionRunner(Protocol):
    """Protocol for launching an interactive coding agent session against an ExecutionTarget."""

    kind: str

    def supports(self, agent: str, target: ExecutionTarget) -> bool:
        """Return True if this runner can run `agent` against `target`."""
        ...

    def start(
        self,
        agent: str,
        account: str,
        model: str,
        target: ExecutionTarget,
        mode: str,
        effort: str,
        session_id: str,
        extra_env: dict[str, str] | None,
        on_event: Callable[[dict], None],
    ) -> Agent:
        """Start and return an interactive Agent process for the given session parameters."""
        ...


class LocalSessionRunner:
    """Runs coding agents as local child processes against a local folder."""

    kind: str = LOCAL

    def __init__(
        self,
        *,
        app_dir: Path | None = None,
        claude_exe: Callable[[], Path | None] | None = None,
        codex_exe: Callable[[], Path | None] | None = None,
        agy_exe: Callable[[], Path | None] | None = None,
        opencode_exe: Callable[[], Path | None] | None = None,
        openrouter_key: Callable[[], str | None] | str | None = None,
        make_claude=None,
        make_codex=None,
        make_agy=None,
        make_opencode=None,
        custom_agents=None,
        make_custom=None,
    ):
        self.app_dir = app_dir
        self._claude_exe = claude_exe
        self._codex_exe = codex_exe
        self._agy_exe = agy_exe
        self._opencode_exe = opencode_exe
        self._openrouter_key = openrouter_key
        self._make_claude = make_claude or ClaudeChat
        self._make_codex = make_codex or CodexChat
        self._make_agy = make_agy or AntigravityChat
        self._make_opencode = make_opencode or opencode_module.OpenCodeChat
        self._custom_agents = custom_agents  # agents/custom.py: the ones the user added
        self._make_custom = make_custom or CustomChat

    def supports(self, agent: str, target: ExecutionTarget) -> bool:
        return target.kind == LOCAL and agent in AGENTS

    def _resolve_key(self) -> str:
        if callable(self._openrouter_key):
            return str(self._openrouter_key() or "")
        return str(self._openrouter_key or "")

    def _resolve_exe(self, agent: str) -> Path | None:
        if agent == "claude":
            if self._claude_exe is not None:
                return self._claude_exe()
            return find_claude_code()
        if agent == "codex":
            if self._codex_exe is not None:
                return self._codex_exe()
            if self.app_dir is not None:
                from abdoh_core.ai.agents import codex_setup

                return codex_setup.shared(self.app_dir).exe()
            return None
        if agent == "antigravity":
            if self._agy_exe is not None:
                return self._agy_exe()
            if self.app_dir is not None:
                from abdoh_core.ai.agents import agy_setup

                return agy_setup.shared(self.app_dir).exe()
            return None
        if agent == "opencode":
            if self._opencode_exe is not None:
                return self._opencode_exe()
            if self.app_dir is not None:
                return opencode_module.shared(self.app_dir).exe()
            return None
        return None

    def start(
        self,
        agent: str,
        account: str,
        model: str,
        target: ExecutionTarget,
        mode: str = "ask",
        effort: str = "",
        session_id: str = "",
        extra_env: dict[str, str] | None = None,
        on_event: Callable[[dict], None] | None = None,
    ) -> Agent:
        if not self.supports(agent, target):
            raise UnsupportedTargetError(
                f"LocalSessionRunner does not support agent={agent!r} "
                f"on target kind={target.kind!r}."
            )
        if target.folder is None:
            raise RunnerError("Local execution target requires a folder path.")
        folder = Path(target.folder)
        callback = on_event or (lambda _event: None)
        settings = {
            "model": model,
            "mode": mode,
            "effort": effort,
            "session_id": session_id,
        }

        if agent == "custom":  # `model` says which
            spec = self._custom_agents.get(model) if self._custom_agents else None
            exe = self._custom_agents.exe(spec) if spec else None
            if exe is None:
                raise RunnerError(self._custom_agents.why_not(model) if spec else CUSTOM_GONE)
            more = {"extra_env": dict(extra_env)} if extra_env else {}
            return self._make_custom(exe, folder, callback, spec=spec, **settings, **more)

        if account == "openrouter":
            key = self._resolve_key()
            if not key and not extra_env:
                raise RunnerError(opencode_module.NO_KEY)
            if agent == "claude":
                exe = self._resolve_exe("claude")
                if exe is None:
                    raise RunnerError("Claude Code isn't installed.")
                env = dict(opencode_module.claude_env(key)) if key else {}
                if extra_env:
                    env.update(extra_env)
                return self._make_claude(exe, folder, callback, extra_env=env, **settings)
            if agent == "codex":
                exe = self._resolve_exe("codex")
                if exe is None:
                    raise RunnerError("Codex isn't installed.")
                env = (
                    dict(opencode_module.codex_env(self.app_dir, key))
                    if key and self.app_dir is not None
                    else {}
                )
                if extra_env:
                    env.update(extra_env)
                return self._make_codex(exe, folder, callback, extra_env=env, **settings)
            exe = self._resolve_exe("opencode")
            if exe is None:
                raise RunnerError("OpenCode isn't installed.")
            return self._make_opencode(
                exe,
                folder,
                callback,
                key=key,
                app_dir=self.app_dir,
                **settings,
                **({"extra_env": dict(extra_env)} if extra_env else {}),
            )

        exe = self._resolve_exe(agent)
        if exe is None:
            raise RunnerError(f"{AGENTS[agent]['name']} isn't installed.")

        if agent == "claude":
            kwargs = dict(settings)
            if extra_env:
                kwargs["extra_env"] = dict(extra_env)
            return self._make_claude(exe, folder, callback, **kwargs)
        if agent == "codex":
            kwargs = dict(settings)
            if extra_env:
                kwargs["extra_env"] = dict(extra_env)
            return self._make_codex(exe, folder, callback, **kwargs)
        if agent == "antigravity":
            more = {"extra_env": dict(extra_env)} if extra_env else {}
            return self._make_agy(exe, folder, callback, **settings, **more)
        return self._make_opencode(
            exe,
            folder,
            callback,
            key=self._resolve_key(),
            app_dir=self.app_dir,
            **settings,
            **({"extra_env": dict(extra_env)} if extra_env else {}),
        )
