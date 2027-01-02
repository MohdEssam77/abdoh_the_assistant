"""A Codoh chat run by Codex, OpenAI's coding agent, paid by the user's ChatGPT plan (story 170).

One `codex app-server` per chat, started in the project folder (JSON-RPC over stdio, see
appserver.py; the protocol is Codex's own, as `codex app-server generate-json-schema` writes
it). The chat is a Codex thread (resumed by its id after a restart), each message a turn. What
Codex does comes back as items: its messages (streamed), commands, file changes (with their
diffs), web searches; they become the same events as Claude Code's (agents/claude.py), so the
manager draws the same cards. Before a command or a change that needs it, Codex asks, and the
chat shows an approval card; its questions become question cards.

Codoh's modes as Codex's approval policy and sandbox:
  ask: "untrusted" (every change and every command that isn't plainly read-only asks), in the
       workspace-write sandbox (the folder only, no network).
  auto_edit: "on-request": changes in the folder just happen, commands run in the sandbox
       without asking and ask when they need more than it allows.
  plan: Codex's plan mode, read-only.
  full: "never", no sandbox.
On Windows the sandbox is set up the first time (Codex's own setup, without admin rights);
when it can't be, every command and change asks instead.
"""

import logging
import os
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

from abdoh_core.ai import usage
from abdoh_core.ai.agents import commands, context, forms
from abdoh_core.ai.agents.appserver import AppServer, AppServerError
from abdoh_core.proc import child_env

log = logging.getLogger(__name__)

MIN_VERSION = (0, 159, 0)  # the app-server protocol Codoh speaks (T3 Code's minimum too)
START_FAILED = "Codoh couldn't start Codex."
DIED = "Codex stopped unexpectedly."
NOT_SIGNED_IN = (
    "Codex isn't signed in to your ChatGPT plan: sign in under Settings → AI → ChatGPT plan."
)
UNKNOWN_ASK = "Codex asked for something Codoh can't show ({what}). It was told no and goes on."
NO_SANDBOX = (
    "Codex's sandbox couldn't be set up on this computer ({error}), so every command and "
    "change asks you first."
)
FRESH = "Codex couldn't find its earlier session for this chat, so it started a new one."
# Codoh's modes: (approval policy, the sandbox for thread/start, the sandbox for turn/start)
MODES = {
    "ask": ("untrusted", "workspace-write", {"type": "workspaceWrite"}),
    "auto_edit": ("on-request", "workspace-write", {"type": "workspaceWrite"}),
    "plan": ("untrusted", "read-only", {"type": "readOnly"}),
    "full": ("never", "danger-full-access", {"type": "dangerFullAccess"}),
}
# Without the Windows sandbox: everything asks (plan still changes nothing).
UNSANDBOXED = {
    "ask": ("untrusted", "danger-full-access", {"type": "dangerFullAccess"}),
    "auto_edit": ("untrusted", "danger-full-access", {"type": "dangerFullAccess"}),
}
EFFORTS = {"max": "xhigh"}  # Codoh's effort names Codex doesn't have
PLAN_STATUS = {"pending": "pending", "inProgress": "in_progress", "completed": "completed"}
SANDBOX_SECONDS = 120.0
_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")
# "powershell.exe -Command 'npm test'" and "bash -lc 'npm test'": the command inside
_WRAPPED = re.compile(
    r"""^(?:"?[^"]*?(?:powershell|pwsh)(?:\.exe)?"?\s+(?:-NoProfile\s+|-NoLogo\s+)*-Command\s+"""
    r"""|"?[^"\s]*?(?:bash|sh|zsh)(?:\.exe)?"?\s+-l?c\s+)(?P<q>["']?)(?P<cmd>.*)(?P=q)$""",
    re.I | re.S,
)


def version_of(text: str) -> tuple[int, int, int] | None:
    """'codex-cli 0.174.0' -> (0, 174, 0)."""
    found = _VERSION.search(str(text or ""))
    return tuple(int(n) for n in found.groups()) if found else None  # type: ignore[return-value]


def shown_command(command) -> str:
    """A command as the user would type it: without the shell Codex wraps it in."""
    if isinstance(command, list):
        command = " ".join(str(c) for c in command)
    text = str(command or "").strip()
    found = _WRAPPED.match(text)
    return found.group("cmd").strip() if found else text


def command_tool(item: dict) -> tuple[str, dict]:
    """A command item as a card: reading a file, searching or listing when that's all Codex
    said it does, else running a command."""
    actions = [a for a in item.get("commandActions") or [] if isinstance(a, dict)]
    kinds = {a.get("type") for a in actions}
    if len(actions) == 1 and kinds == {"read"}:
        return "Read", {"file_path": actions[0].get("path") or ""}
    if len(actions) == 1 and kinds == {"search"}:
        return "Grep", {"pattern": actions[0].get("query") or "", "path": actions[0].get("path")}
    if len(actions) == 1 and kinds == {"listFiles"}:
        return "LS", {"path": actions[0].get("path") or "."}
    return "Bash", {"command": shown_command(item.get("command")), "description": ""}


def change_diff(change: dict, folder: Path) -> tuple[str, str, str]:
    """One file of a change: (its path, "Write" or "Edit", a unified diff). Codex gives a new
    or deleted file's text, and a diff for one that changes."""
    from abdoh_core.ai.agents.cards import relative, unified

    path = str(change.get("path") or "")
    name = relative(path, folder)
    kind = change.get("kind")
    kind = kind.get("type") if isinstance(kind, dict) else kind
    text = str(change.get("diff") or "")
    if kind == "add":
        return path, "Write", unified("", text, name)
    if kind == "delete":
        return path, "Edit", unified(text, "", name)
    if text.startswith("--- ") or text.startswith("diff "):
        return path, "Edit", text
    return path, "Edit", f"--- a/{name}\n+++ b/{name}\n{text}" if text else ""


def change_paths(changes: list[dict]) -> list[str]:
    """Every file these changes touch, also where one moves to: an approval for several is only
    within your folders when all of them are."""
    found = []
    for change in changes:
        kind = change.get("kind")
        kind = kind if isinstance(kind, dict) else {}
        for path in (change.get("path"), kind.get("move_path"), kind.get("movePath")):
            if path and str(path) not in found:
                found.append(str(path))
    return found


class CodexChat:
    """One chat's Codex (started when the first message is sent)."""

    agent = "codex"  # its name in codoh.agents.AGENTS

    def __init__(
        self,
        exe: Path,
        folder: Path,
        on_event: Callable[[dict], None],
        model: str = "",
        mode: str = "ask",
        effort: str = "",
        session_id: str = "",
        popen=subprocess.Popen,
        windows_sandbox: bool = sys.platform == "win32",
        extra_env: dict | None = None,
    ):
        self.extra_env = dict(extra_env or {})  # OpenRouter's models (agents/opencode.py)
        self.exe = Path(exe)
        self.folder = Path(folder)
        self.on_event = on_event
        self.model = model
        self.mode = mode
        self.effort = effort
        self.session_id = session_id
        self._popen = popen
        self._windows_sandbox = windows_sandbox
        self._server: AppServer | None = None
        self._run: object = None  # which process this is: an earlier one may end late
        self._lock = threading.Lock()
        self._setup = threading.Lock()  # one handshake at a time
        self._ready = False  # initialized, with a thread
        self.rollback_turns = 0  # Edit from here (story 309): turns to drop when it resumes
        self.fork = False  # Fork (story 310): a copy of the thread (thread/fork), not the thread
        self._sandboxed = True
        self._thread_model = ""  # the model Codex picked when the chat didn't say
        self._was_plan = False
        self._turn = ""  # the turn running now
        self._no_steer = False  # this Codex has no turn/steer (the manager steers softly)
        self.busy = False
        self._stopping = False
        self._started_at = 0.0
        self._error: dict | None = None  # an error Codex reported during this turn
        self._limits: dict = {}  # Codex's latest usage limits (account/rateLimits/updated)
        self._requests: dict[str, dict] = {}  # what Codex asks, by id: {id, kind, ...}
        self._items: dict[str, dict] = {}  # Codex's items while they run
        self._texts: set[str] = set()  # messages whose text came as deltas
        self._last = ""  # what the chat got last: "text" or "tool"
        self._sandbox_done = threading.Event()
        self._sandbox_result: dict = {}
        self.last_used = time.monotonic()

    # ----- the process -----

    def command(self) -> list[str]:
        return [str(self.exe), "app-server"]

    def env(self) -> dict:
        env = {
            k: v for k, v in child_env().items() if k not in ("OPENAI_API_KEY", "OPENAI_BASE_URL")
        }
        tools = self.exe.parent.parent / "codex-path"  # rg, from Codex's own package
        if tools.is_dir():
            env["PATH"] = f"{tools}{os.pathsep}{env.get('PATH', '')}"
        env.update(self.extra_env)
        return env

    def alive(self) -> bool:
        return self._server is not None and self._server.alive()

    def _spawn(self) -> None:
        run = self._run = object()
        try:
            self._server = AppServer(
                self.command(), self.folder, self.env(), self._on_message,
                lambda detail: self._on_exit(run, detail), popen=self._popen, name="codex",
            )  # fmt: skip
        except OSError as e:
            log.error("Codoh couldn't start Codex (%s): %s", self.exe, e)
            self._server = None
            raise RuntimeError(START_FAILED) from e
        self._ready = False
        log.info("Codoh: Codex started in %s", self.folder)

    def _prepare(self, server: AppServer) -> None:
        """The handshake, the sandbox, and the chat's thread. Raises AppServerError."""
        from abdoh_core import __version__

        with self._setup:
            if self._ready:
                return
            server.request("initialize", {
                "clientInfo": {"name": "abdoh_codoh", "title": "Abdoh's Codoh",
                               "version": __version__},
                "capabilities": {"experimentalApi": True},
            })  # fmt: skip
            server.notify("initialized")
            if self._windows_sandbox:
                self._sandbox(server)
            policy, sandbox, _ = self._policy()
            started = None
            if self.session_id:
                how = "thread/fork" if self.fork else "thread/resume"
                self.fork = False
                try:
                    started = server.request(
                        how, {"threadId": self.session_id, "excludeTurns": True}
                    )
                except AppServerError as e:
                    log.info("Codoh: Codex couldn't %s %s: %s", how, self.session_id, e)
                    self._emit({"type": "note", "text": FRESH})
            if started is not None and self.rollback_turns:
                thread_id = str(((started or {}).get("thread") or {}).get("id") or self.session_id)
                try:
                    back = {"threadId": thread_id, "numTurns": self.rollback_turns}
                    server.request("thread/rollback", back)
                except AppServerError as e:
                    log.info("Codoh: Codex couldn't go back %s turns: %s", self.rollback_turns, e)
                    self._emit({"type": "note", "text": FRESH})
                    started = None
                self.rollback_turns = 0
            if started is None:
                params = {"cwd": str(self.folder), "approvalPolicy": policy, "sandbox": sandbox,
                          "serviceName": "abdoh"}  # fmt: skip
                if self.model:
                    params["model"] = self.model
                started = server.request("thread/start", params)
            thread = (started or {}).get("thread") or {}
            self._thread_model = str((started or {}).get("model") or "")
            if thread.get("id") and thread["id"] != self.session_id:
                self.session_id = thread["id"]
                self._emit({"type": "session", "id": self.session_id})
            self._ready = True
            self._skills(server)

    def _skills(self, server: AppServer) -> None:
        """Its skills, for Codoh's / menu (story 306): an older Codex has no skills/list."""
        try:
            answer = server.request("skills/list", {"cwds": [str(self.folder)]})
        except AppServerError:
            return
        self._emit({"type": "commands", "commands": commands.from_codex(answer or {})})

    def _sandbox(self, server: AppServer) -> None:
        """Codex's Windows sandbox, set up when it isn't yet (no admin rights asked)."""
        try:
            status = (server.request("windowsSandbox/readiness", {}) or {}).get("status")
        except AppServerError:
            return  # an older Codex: it decides itself
        if status == "ready":
            return
        self._sandbox_done.clear()
        try:
            server.request("windowsSandbox/setupStart", {"mode": "unelevated",
                                                         "cwd": str(self.folder)})  # fmt: skip
            finished = self._sandbox_done.wait(SANDBOX_SECONDS)
            result = self._sandbox_result if finished else {"error": "it took too long"}
        except AppServerError as e:
            result = {"error": str(e)}
        if not result.get("success"):
            self._sandboxed = False
            error = str(result.get("error") or "no reason given")[:200]
            log.warning("Codoh: Codex's Windows sandbox couldn't be set up: %s", error)
            self._emit({"type": "note", "text": NO_SANDBOX.format(error=error)})

    def _policy(self) -> tuple[str, str, dict]:
        if not self._sandboxed and self.mode in UNSANDBOXED:
            return UNSANDBOXED[self.mode]
        return MODES.get(self.mode, MODES["ask"])

    # ----- what the user does -----

    def send(self, text: str, images: list[dict] | None = None) -> None:
        """A message from the user: starts Codex if needed; the reply comes as events.
        Raises RuntimeError when Codex can't start."""
        with self._lock:
            if not self.alive():
                self._spawn()
            self.busy = True
            self._stopping = False
            self._error = None
            self._turn = ""
            self._started_at = self.last_used = time.monotonic()
            server = self._server
        threading.Thread(
            target=self._run_turn,
            args=(server, text, list(images or [])),
            name="abdoh-codex-turn",
            daemon=True,
        ).start()

    def _run_turn(self, server: AppServer, text: str, images: list[dict] | None = None) -> None:
        try:
            self._prepare(server)
            if self._stopping:
                raise _Stopped
            if text.strip().split(" ", 1)[0] == "/compact":  # Codoh's /compact (story 307)
                result = server.request("thread/compact/start", {"threadId": self.session_id})
            else:
                result = server.request("turn/start", self._turn_params(text, images))
            self._turn = str(((result or {}).get("turn") or {}).get("id") or self._turn)
            if self._stopping:
                self._interrupt(server)
        except _Stopped:
            self._finish({"status": "interrupted"})
        except AppServerError as e:
            if not self.busy:
                return
            log.warning("Codoh: Codex couldn't start the turn: %s", e)
            self._finish({"status": "failed", "error": {"message": DIED if e.gone else str(e)}})
        except Exception as e:  # anything else: the chat mustn't work on for ever
            log.exception("Codoh: Codex's turn broke")
            self._finish({"status": "failed", "error": {"message": str(e) or DIED}})

    def _turn_params(self, text: str, images: list[dict] | None = None) -> dict:
        policy, _, sandbox = self._policy()
        inputs: list[dict] = []
        for img in images or []:
            path = str(img.get("path") or "")
            if path:
                inputs.append({"type": "localImage", "path": path})
        inputs.append({"type": "text", "text": text})
        params = {"threadId": self.session_id, "input": inputs,
                  "approvalPolicy": policy, "sandboxPolicy": dict(sandbox)}  # fmt: skip
        if self.model:
            params["model"] = self.model
        effort = EFFORTS.get(self.effort, self.effort)
        if effort:
            params["effort"] = effort
        if self.mode == "plan" or self._was_plan:  # into plan mode, or out of it
            settings = {
                "model": self.model or self._thread_model,
                "reasoning_effort": effort or None,
            }
            mode = "plan" if self.mode == "plan" else "default"
            params["collaborationMode"] = {"mode": mode, "settings": settings}
            self._was_plan = self.mode == "plan"
        return params

    def interrupt(self) -> None:
        """Stop the reply that's running (the chat goes on)."""
        with self._lock:
            if not self.busy or not self.alive():
                return
            self._stopping = True
            server = self._server
        if self._turn:
            threading.Thread(target=self._interrupt, args=(server,), daemon=True).start()

    def steer(self, text: str) -> bool:
        """Add the user's words to the turn that runs now (the app server's `turn/steer`).
        False when it can't (an older Codex, no turn yet): the manager then steers softly."""
        with self._lock:
            if not self.busy or not self.alive() or not self._turn or self._no_steer:
                return False
            server, turn = self._server, self._turn
        params = {"threadId": self.session_id, "expectedTurnId": turn,
                  "input": [{"type": "text", "text": text}]}  # fmt: skip
        try:
            server.request("turn/steer", params, timeout=10.0)
        except AppServerError as e:
            if not e.gone:
                self._no_steer = True  # this Codex doesn't know it: don't ask again
            log.info("Codoh: Codex didn't take the steer: %s", e)
            return False
        return True

    def _interrupt(self, server: AppServer) -> None:
        try:
            server.request("turn/interrupt", {"threadId": self.session_id, "turnId": self._turn})
        except AppServerError as e:
            log.info("Codoh: Codex didn't stop: %s", e)

    def answer(self, request_id: str, allow: bool, data=None, rules=None, note: str = ""):
        """The user's answer to an approval or question card. `rules`: allow it for the rest
        of the chat (Codex's acceptForSession)."""
        asked = self._requests.pop(str(request_id), None)
        server = self._server
        if asked is None or server is None:
            log.info("Codoh: Codex no longer waits for %s", request_id)
            return
        if asked["kind"] == "question":
            given = dict((data or {}).get("answers") or {}) if allow else {}
            answers = {qid: {"answers": [given[q]] if given.get(q) else []}
                       for q, qid in asked["ids"].items()}  # fmt: skip
            result = {"answers": answers}
        elif asked["kind"] == "form":
            result = forms.reply(asked["form"], allow, (data or {}).get("answers"))
        elif asked["kind"] == "access":
            result = {"permissions": asked["access"] if allow else {},
                      "scope": "session" if allow and rules else "turn"}  # fmt: skip
        else:
            decision = ("acceptForSession" if rules else "accept") if allow else "decline"
            result = {"decision": decision}
        try:
            server.respond(asked["id"], result)
        except AppServerError:
            log.info("Codoh: Codex was gone before the answer")

    def set_model(self, model: str) -> None:
        self.model = "" if model == "default" else model  # used from the next turn

    def set_mode(self, mode: str) -> None:
        self.mode = mode

    def set_effort(self, effort: str) -> None:
        self.effort = effort

    def close(self) -> None:
        with self._lock:
            server, self._server = self._server, None
            self.busy = False
        if server is not None:
            server.close()

    # ----- what Codex says -----

    def _emit(self, event: dict) -> None:
        try:
            self.on_event(event)
        except Exception:
            log.exception("Codoh: couldn't handle %s", event.get("type"))

    def _on_exit(self, run: object, detail: str) -> None:
        if not self.busy or self._server is None or run is not self._run:
            return  # closed by Codoh, or between replies (another one answers by now)
        if detail:
            log.warning("Codoh: Codex ended: %s", detail[-300:])
        self._finish({"status": "interrupted" if self._stopping else "failed",
                      "error": {"message": DIED}})  # fmt: skip

    def _on_message(self, message: dict) -> None:
        method = str(message.get("method") or "")
        params = message.get("params") or {}
        if "id" in message:
            self._request(message["id"], method, params)
            return
        if method == "item/agentMessage/delta":
            self._text(str(params.get("itemId") or ""), str(params.get("delta") or ""))
        elif method == "item/started":
            self._started(params.get("item") or {})
        elif method == "item/completed":
            self._completed(params.get("item") or {})
        elif method == "turn/plan/updated":
            self._plan(params)
        elif method == "thread/tokenUsage/updated":  # how full the context is (story 307)
            found = context.from_codex(params)
            if found:
                self._emit({"type": "context", "context": found})
        elif method == "turn/started":
            self._turn = str((params.get("turn") or {}).get("id") or self._turn)
        elif method == "turn/completed":
            self._finish(params.get("turn") or {})
        elif method == "error":
            error = params.get("error") or {}
            if params.get("willRetry"):
                self._emit({"type": "status", "text": "Reconnecting"})
            else:
                self._error = error
        elif method == "account/rateLimits/updated":
            self._limits.update({k: v for k, v in (params.get("rateLimits") or {}).items()
                                 if v is not None})  # fmt: skip
            usage.note_codex(params.get("rateLimits") or {})  # Codoh's Usage panel (story 293)
        elif method == "serverRequest/resolved":  # answered elsewhere, or not needed any more
            if self._requests.pop(str(params.get("requestId")), None) is not None:
                self._emit({"type": "withdrawn", "id": str(params.get("requestId"))})
        elif method == "windowsSandbox/setupCompleted":
            self._sandbox_result = params
            self._sandbox_done.set()

    def _text(self, item_id: str, text: str) -> None:
        if not text:
            return
        if item_id not in self._texts:
            self._texts.add(item_id)
            if self._last == "text":  # a new message after another: its own paragraph
                text = "\n\n" + text
        self._last = "text"
        self._emit({"type": "text", "delta": text})

    def _tool(self, tool_id: str, name: str, data: dict) -> None:
        self._last = "tool"
        self._emit({"type": "tool", "id": tool_id, "name": name, "input": data})

    def _result(self, tool_id: str, ok: bool, output: str = "", result=None) -> None:
        self._emit({"type": "tool_result", "id": tool_id, "ok": ok, "output": output,
                    "result": result})  # fmt: skip

    def _started(self, item: dict) -> None:
        kind, item_id = item.get("type"), str(item.get("id") or "")
        self._items[item_id] = item
        if kind == "reasoning":
            self._emit({"type": "status", "text": "Thinking"})
        elif kind == "commandExecution":
            self._tool(item_id, *command_tool(item))
        elif kind == "fileChange":
            for n, change in enumerate(item.get("changes") or []):
                path, tool, diff = change_diff(change, self.folder)
                self._tool(f"{item_id}#{n}", tool, {"file_path": path, "diff": diff})
        elif kind == "webSearch":
            self._tool(item_id, "WebSearch", {"query": item.get("query") or ""})
        elif kind in ("mcpToolCall", "dynamicToolCall"):
            name = ".".join(str(p) for p in (item.get("server"), item.get("tool")) if p)
            self._tool(item_id, name or "tool", dict(item.get("arguments") or {}))

    def _completed(self, item: dict) -> None:
        kind, item_id = item.get("type"), str(item.get("id") or "")
        if kind == "contextCompaction":  # /compact (or its own) finished
            self._emit({"type": "compacted", "before": None, "after": None})
            return
        self._items.pop(item_id, None)
        status = item.get("status")
        if kind == "agentMessage" and item_id not in self._texts:
            self._text(item_id, str(item.get("text") or ""))  # no deltas came
        elif kind == "commandExecution":
            code = item.get("exitCode")
            ok = status == "completed" and code in (0, None)
            output = str(item.get("aggregatedOutput") or "")
            if status == "declined":
                output = output or "Not run: you said no."
            elif code not in (0, None):
                output = f"{output}\n(exit code {code})".strip()
            self._result(item_id, ok, output)
        elif kind == "fileChange":
            for n, change in enumerate(item.get("changes") or []):
                _, _, diff = change_diff(change, self.folder)
                ok = status == "completed"
                self._result(f"{item_id}#{n}", ok, "" if ok else "Not changed.", {"diff": diff})
        elif kind == "webSearch":
            self._result(item_id, True)
        elif kind in ("mcpToolCall", "dynamicToolCall"):
            ok = status == "completed" and not item.get("error")
            self._result(item_id, ok, str(item.get("error") or ""))

    def _plan(self, params: dict) -> None:
        """Codex's plan: a to-do card, like Claude Code's TodoWrite."""
        steps = [s for s in params.get("plan") or [] if isinstance(s, dict)]
        todos = [
            {
                "content": str(s.get("step") or ""),
                "status": PLAN_STATUS.get(s.get("status"), "pending"),
            }
            for s in steps
        ]
        if not todos:
            return
        tool_id = f"plan-{params.get('turnId') or self._turn}-{time.monotonic_ns()}"
        self._tool(tool_id, "TodoWrite", {"todos": todos})
        self._result(tool_id, True)

    def _request(self, request_id, method: str, params: dict) -> None:
        """Codex asks something: an approval card or a question card. What Codoh doesn't know is
        refused at once, and the chat says so."""
        server = self._server
        key = str(request_id)
        item_id = str(params.get("itemId") or "")
        if method == "item/commandExecution/requestApproval":
            item = self._items.get(item_id) or {"command": params.get("command")}
            name, data = command_tool({**item, "commandActions": []})  # what will run
            data["description"] = str(params.get("reason") or "")
            decisions = params.get("availableDecisions")
            always = decisions is None or "acceptForSession" in decisions
            self._ask(
                key,
                request_id,
                "command",
                name,
                data,
                data["description"],
                item_id,
                "Allow this command for the rest of the chat" if always else "",
            )
        elif method == "item/fileChange/requestApproval":
            changes = (self._items.get(item_id) or {}).get("changes") or []
            found = [change_diff(c, self.folder) for c in changes]
            tool = found[0][1] if len(found) == 1 else "Edit"
            data = {"file_path": found[0][0] if found else "",
                    "diff": "\n".join(d for _, _, d in found if d)}  # fmt: skip
            touched = change_paths(changes)
            if len(touched) > 1:
                data["paths"] = touched
            self._ask(
                key,
                request_id,
                "file",
                tool,
                data,
                str(params.get("reason") or ""),
                f"{item_id}#0",
                "Allow changes to these files for the rest of the chat",
            )
        elif method == "item/tool/requestUserInput":
            questions = [q for q in params.get("questions") or [] if isinstance(q, dict)]
            shown = [{"question": str(q.get("question") or ""),
                      "header": str(q.get("header") or ""), "multiSelect": False,
                      "options": [{"label": str(o.get("label") or ""),
                                   "description": str(o.get("description") or "")}
                                  for o in q.get("options") or [] if isinstance(o, dict)]}
                     for q in questions]  # fmt: skip
            self._requests[key] = {"id": request_id, "kind": "question",
                                   "ids": {str(q.get("question") or ""): str(q.get("id") or "")
                                           for q in questions}}  # fmt: skip
            self._last = "tool"
            self._emit({"type": "approval", "id": key, "tool": "AskUserQuestion",
                        "input": {"questions": shown}, "description": "", "suggestions": [],
                        "tool_use_id": ""})  # fmt: skip
        elif method == "item/permissions/requestApproval":
            wanted = params.get("permissions")
            wanted = wanted if isinstance(wanted, dict) else {}
            self._ask(key, request_id, "access", "more access", wanted,
                      str(params.get("reason") or ""), item_id,
                      "Allow it for the rest of the chat")  # fmt: skip
            self._requests[key]["access"] = {k: v for k, v in wanted.items() if v is not None}
        elif method == "mcpServer/elicitation/request":
            who = str(params.get("serverName") or "")
            self._requests[key] = {"id": request_id, "kind": "form", "form": params}
            self._last = "tool"
            self._emit({"type": "approval", "id": key, "tool": "AskUserQuestion",
                        "input": forms.ask(who, params), "suggestions": [], "tool_use_id": "",
                        "description": f"{who} asks" if who else ""})  # fmt: skip
        elif server is not None:
            log.warning("Codoh: declined Codex's %s", method)
            try:
                server.respond(request_id, {"decision": "decline"})
            except AppServerError:
                return
            self._emit({"type": "note", "text": UNKNOWN_ASK.format(what=method)})

    def _ask(self, key, request_id, kind, tool, data, why, card, always) -> None:
        self._requests[key] = {"id": request_id, "kind": kind}
        self._last = "tool"
        self._emit({"type": "approval", "id": key, "tool": tool, "input": data,
                    "description": why, "suggestions": [{"label": always}] if always else [],
                    "tool_use_id": card})  # fmt: skip

    def _limit_reset(self) -> float | None:
        """When the used-up limit resets, as far as Codex said."""
        windows = [w for w in (self._limits.get("primary"), self._limits.get("secondary"))
                   if isinstance(w, dict) and w.get("resetsAt")]  # fmt: skip
        full = [w for w in windows if (w.get("usedPercent") or 0) >= 100] or windows
        return float(max(w["resetsAt"] for w in full)) if full else None

    def _finish(self, turn: dict) -> None:
        """The turn ended: done, with what went wrong."""
        from abdoh_core.ai.chain_util import why

        with self._lock:
            if not self.busy:
                return
            self.busy = False
            stopped = self._stopping or turn.get("status") == "interrupted"
            self._stopping = False
        self.last_used = time.monotonic()
        self._requests.clear()
        self._items.clear()
        self._last = ""
        seconds = time.monotonic() - self._started_at if self._started_at else 0.0
        error = turn.get("error") or self._error
        failed = turn.get("status") == "failed" or (turn.get("status") != "completed" and error)
        info = (error or {}).get("codexErrorInfo")
        limit = info == "usageLimitExceeded" and not stopped
        resets = self._limit_reset() if limit else None
        message = None
        if failed and not stopped:
            if limit:
                text = why("chatgpt", "limit", resets or 0.0, time.time())
                message = f"{text[:1].upper()}{text[1:]}."
            elif info == "unauthorized":
                message = NOT_SIGNED_IN
            else:
                message = str((error or {}).get("message") or DIED)[:600]
            log.warning("Codoh: Codex reported an error: %s", str(error)[:300])
        self._emit({"type": "done", "ok": not failed or stopped, "error": message,
                    "limit": limit, "resets_at": resets, "stopped": stopped,
                    "seconds": round(seconds, 1)})  # fmt: skip


class _Stopped(Exception):
    """Stop came before the turn started."""
