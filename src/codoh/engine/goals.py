"""Autonomous ``/goal`` persistence loops and cross-agent delegation DAG for Codoh.

1. **GoalLoopManager**: Tracks a chat's persistent ``/goal`` objective with optional verification
   command (e.g. ``pytest -q``) and ``max_turns`` safety cap. After each turn, evaluates whether
   the verification check passed (or explicit completion marker was emitted) and emits the next
   steering prompt if more work remains.
2. **DelegationGraph**: Tracks coordinator → worker subtasks across providers (e.g. Claude
   delegating a sub-task to Codex in an isolated worktree) with explicit DAG dependencies
   (``depends_on``) and depth protection (max depth 4).
"""

from __future__ import annotations

import logging
import re
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from abdoh_core.proc import NO_WINDOW

log = logging.getLogger(__name__)

MAX_TURNS_LIMIT = 20
MAX_DELEGATION_DEPTH = 4
VERIFY_TIMEOUT = 120
_GOAL_CMD_RE = re.compile(r"^/goal\s+(?P<body>.+)$", re.I | re.S)
_DONE_MARKER = "[[goal:done]]"
_DELEGATE_RE = re.compile(r"\[\[delegate:([^|\]]+)\|([^\]]+)\]\]")


def parse_goal_command(text: str) -> dict | None:
    """Parse ``/goal <objective> [--max-turns N] [--verify "<cmd>"]``."""
    m = _GOAL_CMD_RE.match(str(text or "").strip())
    if not m:
        return None
    body = m.group("body").strip()
    max_turns = 5
    verify = ""

    mt = re.search(r"--max-turns\s+(\d+)", body)
    if mt:
        max_turns = max(1, min(MAX_TURNS_LIMIT, int(mt.group(1))))
        body = (body[: mt.start()] + body[mt.end() :]).strip()

    vr = re.search(r'--verify\s+"([^"]+)"|--verify\s+\'([^\']+)\'|--verify\s+(\S+)', body)
    if vr:
        verify = (vr.group(1) or vr.group(2) or vr.group(3) or "").strip()
        body = (body[: vr.start()] + body[vr.end() :]).strip()

    if not body:
        return None
    return {"objective": body, "max_turns": max_turns, "verify": verify}


def parse_delegations(text: str) -> list[dict]:
    """Extract ``[[delegate:<model>|<task>]]`` directives emitted by a coordinator agent."""
    found: list[dict] = []
    for match in _DELEGATE_RE.finditer(str(text or "")):
        target = match.group(1).strip()
        task = match.group(2).strip()
        if target and task:
            found.append({"target": target, "task": task})
    return found


def _shell_args(command: str) -> list[str]:
    if sys.platform == "win32":
        return ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", command]
    return ["/bin/sh", "-c", command]


class GoalLoopManager:
    """Tracks per-chat ``/goal`` persistence loops."""

    def __init__(self, *, runner=subprocess.run) -> None:
        self._runner = runner
        self._lock = threading.RLock()
        self._goals: dict[str, dict] = {}

    def start(
        self,
        chat_id: str,
        objective: str,
        *,
        max_turns: int = 5,
        verify: str = "",
    ) -> dict:
        cid = str(chat_id or "").strip()
        obj = str(objective or "").strip()
        if not cid or not obj:
            return {"ok": False, "error": "Chat ID and goal objective are required."}
        goal = {
            "id": f"goal-{uuid.uuid4().hex[:6]}",
            "chat_id": cid,
            "objective": obj,
            "verify": str(verify or "").strip(),
            "max_turns": max(1, min(MAX_TURNS_LIMIT, int(max_turns or 5))),
            "turn": 1,
            "state": "active",  # active | achieved | stopped | max_turns
            "last_check": None,
            "started": time.time(),
        }
        with self._lock:
            self._goals[cid] = goal
        prompt = (
            f"Persistent Goal (turn 1/{goal['max_turns']}): {obj}\n"
            + (f"Verification command: `{goal['verify']}`\n" if goal["verify"] else "")
            + f"Keep working methodically until the goal is fully achieved, then include "
            f"`{_DONE_MARKER}` in your final answer."
        )
        return {"ok": True, "goal": dict(goal), "prompt": prompt}

    def get(self, chat_id: str) -> dict | None:
        with self._lock:
            g = self._goals.get(str(chat_id or ""))
            return dict(g) if g else None

    def stop(self, chat_id: str) -> dict:
        with self._lock:
            g = self._goals.get(str(chat_id or ""))
            if g is None:
                return {"ok": False, "error": "No active goal on this chat."}
            g["state"] = "stopped"
            return {"ok": True, "goal": dict(g)}

    def evaluate_turn(self, chat_id: str, folder: str | Path, reply_text: str) -> dict:
        """Evaluate whether a turn satisfied the goal or needs another automated steering turn."""
        with self._lock:
            g = self._goals.get(str(chat_id or ""))
            if g is None or g["state"] != "active":
                return {"continue": False, "goal": dict(g) if g else None}

        verify = g["verify"]
        check_res = None
        if verify:
            try:
                done = self._runner(
                    _shell_args(verify),
                    cwd=str(folder),
                    capture_output=True,
                    text=True,
                    timeout=VERIFY_TIMEOUT,
                    creationflags=NO_WINDOW,
                )
                out = ((done.stdout or "") + "\n" + (done.stderr or "")).strip()[-1000:]
                check_res = {
                    "ok": done.returncode == 0,
                    "exit_code": done.returncode,
                    "output": out,
                }
            except subprocess.TimeoutExpired:
                check_res = {"ok": False, "exit_code": -1, "output": "Verification timed out."}
            except OSError as exc:
                check_res = {"ok": False, "exit_code": -1, "output": str(exc)}

        done_signal = _DONE_MARKER.lower() in str(reply_text or "").lower()
        passed = check_res["ok"] if check_res is not None else done_signal

        with self._lock:
            g["last_check"] = check_res
            if passed:
                g["state"] = "achieved"
                return {"continue": False, "achieved": True, "goal": dict(g)}
            if g["turn"] >= g["max_turns"]:
                g["state"] = "max_turns"
                return {"continue": False, "achieved": False, "goal": dict(g)}
            g["turn"] += 1
            turn_n = g["turn"]
            max_n = g["max_turns"]
            obj = g["objective"]

        reason = (
            f"Verification command `{verify}` failed (exit {check_res['exit_code']}):\n"
            f"```\n{check_res['output']}\n```"
            if check_res is not None
            else f"Goal is not marked complete yet (emit `{_DONE_MARKER}` once fully verified)."
        )
        next_prompt = (
            f"Continue Goal (turn {turn_n}/{max_n}): {obj}\n\n{reason}\n"
            "Fix the remaining issues and verify again."
        )
        return {"continue": True, "prompt": next_prompt, "goal": self.get(chat_id)}


class DelegationGraph:
    """DAG of cross-agent delegated subtasks with depth caps and dependency gating."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._nodes: dict[str, dict] = {}

    def add(
        self,
        parent_chat: str,
        target_model: str,
        task: str,
        *,
        depends_on: list[str] | None = None,
        use_worktree: bool = True,
        depth: int = 1,
    ) -> dict:
        if int(depth) > MAX_DELEGATION_DEPTH:
            return {
                "ok": False,
                "error": f"Maximum delegation depth ({MAX_DELEGATION_DEPTH}) reached.",
            }
        deps = [str(d) for d in (depends_on or []) if str(d).strip()]
        node_id = f"del-{uuid.uuid4().hex[:6]}"
        node = {
            "id": node_id,
            "parent_chat": str(parent_chat),
            "child_chat": "",
            "target_model": str(target_model or "").strip(),
            "task": str(task or "").strip(),
            "depends_on": deps,
            "use_worktree": bool(use_worktree),
            "depth": int(depth),
            "state": "waiting" if deps else "ready",  # waiting | ready | running | done | failed
            "result": "",
            "created": time.time(),
        }
        with self._lock:
            self._nodes[node_id] = node
        return {"ok": True, "node": dict(node)}

    def ready_tasks(self, parent_chat: str) -> list[dict]:
        with self._lock:
            ready = []
            for node in self._nodes.values():
                if node["parent_chat"] != parent_chat:
                    continue
                if node["state"] == "waiting":
                    if all(
                        (self._nodes.get(dep) or {}).get("state") == "done"
                        for dep in node["depends_on"]
                    ):
                        node["state"] = "ready"
                if node["state"] == "ready":
                    ready.append(dict(node))
            return ready

    def mark(
        self,
        node_id: str,
        state: str,
        *,
        child_chat: str = "",
        result: str = "",
    ) -> dict:
        with self._lock:
            node = self._nodes.get(node_id)
            if node is None:
                return {"ok": False, "error": "Delegated task not found."}
            node["state"] = state
            if child_chat:
                node["child_chat"] = child_chat
            if result:
                node["result"] = result[:2000]
            return {"ok": True, "node": dict(node)}

    def tree(self, parent_chat: str = "") -> list[dict]:
        with self._lock:
            items = list(self._nodes.values())
            if parent_chat:
                items = [n for n in items if n["parent_chat"] == parent_chat]
            return [dict(n) for n in items]
