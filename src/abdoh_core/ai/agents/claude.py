"""A Codoh chat run by Claude Code, paid by the user's Claude plan.

One `claude -p` process per chat, started in the project folder as plain Claude Code: its own
coding prompt and tools, the user's settings and CLAUDE.md, nothing of Abdoh's. Requests go in on
stdin as stream-json lines; what Claude Code does comes out as events. Before a tool that needs
permission runs, Claude Code asks Codoh (`--permission-prompts host --permission-prompt-tool
stdio`, after an `initialize` request), and Codoh shows an approval card. The model and the
permission mode change mid-chat (`set_model`, `set_permission_mode`); a chat comes back after a
restart with `--resume`. Checked with Claude Code 2.1.332 (ABDOH_EPIC_9.md, section 2).

Events for the manager (`on_event(dict)`):
  ready {models, account}; commands {commands}; context {context, skills}; compacted {before,
  after}; session {id}; status {text}; text {delta};
  tool {id, name, input, parent}: `parent` is the Task (Agent) tool whose subagent used it;
  tool_result {id, ok, output, result}; approval {id, tool, input, description, suggestions};
  withdrawn {id}: it doesn't wait for that approval any more;
  working {}: it works on by itself (a command it left in the background ended);
  done {ok, error, limit, resets_at, stopped, cost, seconds}
"""

import base64
import json
import logging
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path

from abdoh_core.ai import usage
from abdoh_core.ai.agents import commands, context, forms
from abdoh_core.ai.agents.cards import text_of
from abdoh_core.proc import NO_WINDOW, child_env, error_message, limit_message

log = logging.getLogger(__name__)

# Codoh's modes as Claude Code's permission modes.
PERMISSION_MODES = {
    "ask": "default",
    "auto_edit": "acceptEdits",
    "plan": "plan",
    "full": "bypassPermissions",
}
# A copy of a session that only talks (a voice call) leaves no session file behind, and asks
# before anything that could change something, also what the user's own rules allow (Claude Code
# goes by "ask" before "allow"). Its tools stay the same, so the session's prompt cache does too.
ASIDE = {"permissions": {"ask": ["Bash", "PowerShell", "Edit", "Write", "NotebookEdit"]}}
# No "Co-Authored-By: Claude" in the commits and pull requests it makes.
UNSIGNED = {"attribution": {"commit": "", "pr": ""}}
# Claude's models when Claude Code hasn't said yet (its initialize answer replaces them).
MODELS = [
    {"id": "default", "name": "Default", "line": "Your Claude Code default model"},
    {"id": "opus", "name": "Opus", "line": "For complex work and everyday tasks"},
    {"id": "sonnet", "name": "Sonnet", "line": "Most efficient for simpler tasks"},
    {"id": "haiku", "name": "Haiku", "line": "Fastest for quick answers"},
]
START_FAILED = "Codoh couldn't start Claude Code."
DIED = "Claude Code stopped unexpectedly."
UNKNOWN_ASK = (
    "Claude Code asked for something Codoh can't show ({what}). It was told so and goes on."
)


def models_from(init: dict) -> list[dict]:
    """The plan's models from Claude Code's initialize answer."""
    found = []
    for m in init.get("models") or []:
        if not isinstance(m, dict) or not m.get("value"):
            continue
        found.append(
            {
                "id": str(m["value"]),
                "name": str(m.get("displayName") or m["value"]),
                "line": str(m.get("description") or ""),
                "efforts": [str(e) for e in m.get("supportedEffortLevels") or []],
            }
        )
    return found


def plan_name(init: dict) -> str:
    account = init.get("account") or {}
    return str(account.get("subscriptionType") or "")


def probe(exe: Path, folder: Path, popen=subprocess.Popen, seconds: float = 20.0) -> dict | None:
    """Ask Claude Code which models the plan has, without asking Claude anything: start it,
    send `initialize`, read the answer, stop it. {models, plan, commands}, or None."""
    found: dict = {}
    ready = threading.Event()

    def on_event(event: dict) -> None:
        if event.get("type") == "commands":  # said just before ready
            found["commands"] = event.get("commands") or []
        if event.get("type") == "ready":
            found.update(models=event.get("models") or [], plan=event.get("plan") or "")
            ready.set()

    chat = ClaudeChat(exe, folder, on_event, popen=popen)
    try:
        with chat._lock:
            chat._start()
        ready.wait(seconds)
    except RuntimeError:
        return None
    finally:
        chat.close()
    return found or None


class ClaudeChat:
    """One chat's Claude Code process (started when the first message is sent)."""

    agent = "claude"  # its name in codoh.agents.AGENTS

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
        extra_env: dict | None = None,
    ):
        self.exe = Path(exe)
        self.extra_env = dict(extra_env or {})  # OpenRouter's models (agents/opencode.py)
        self.folder = Path(folder)
        self.on_event = on_event
        self.model = model
        self.mode = mode
        self.effort = self._effort = effort  # the chat's, and the one the process started with
        self.session_id = session_id
        self._popen = popen
        self._proc = None
        self._stderr = None
        self._lock = threading.Lock()
        self._numbers = 0
        self.busy = False  # a reply is running
        self._asked = False  # ... or waits to run: the user's message (else: works by itself)
        self._tasks = 0  # commands and subagents it left running in the background
        self._stopping = False  # Stop was pressed during this reply
        self._streamed: set[str] = set()  # messages whose text came as deltas
        self._started_at = 0.0
        self.last_used = time.monotonic()
        # Edit from here (story 309): the next start resumes the session only up to this
        # message (a copy of it: --fork-session), and the uuid each reply ended at.
        self.resume_at = ""
        self.fork = False  # Fork (story 310): go on in a copy of the session, not the session
        self.aside = False  # a copy that only talks (a voice call): see ASIDE
        self.extra_dirs: list[str] = []  # read-only extra dirs (e.g. handoff transcripts)
        self.unsigned = False  # the commits and pull requests it makes don't name it
        self._last_uuid = ""
        self._forms: dict[str, dict] = {}  # what connectors ask, until you answer

    # ----- the process -----

    def command(self) -> list[str]:
        args = [
            str(self.exe),
            "-p",
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--verbose",
            "--include-partial-messages",
            "--permission-prompts",
            "host",
            "--permission-prompt-tool",
            "stdio",
            "--permission-mode",
            PERMISSION_MODES.get(self.mode, "default"),
            # Full access can be picked later in the chat: without this, Claude Code refuses
            # to switch to it ("not launched with --dangerously-skip-permissions"). It only
            # makes the mode available; the chat's mode decides.
            "--allow-dangerously-skip-permissions",
        ]
        if self.model and self.model != "default":
            args += ["--model", self.model]
        if self.effort:
            args += ["--effort", self.effort]
        if self.session_id:
            args += ["--resume", self.session_id]
            if self.resume_at:
                args += ["--resume-session-at", self.resume_at]
            if self.resume_at or self.fork:
                args.append("--fork-session")
        for d in self.extra_dirs:
            args += ["--add-dir", str(d)]
        if self.aside:
            args += ["--no-session-persistence", "--settings", json.dumps(ASIDE)]
        elif self.unsigned:
            args += ["--settings", json.dumps(UNSIGNED)]
        return args

    def alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def in_use(self) -> bool:
        """It works, or something it started in the background does: not to be closed."""
        return self.alive() and (self.busy or self._tasks > 0)

    def _start(self) -> None:
        self._tasks = 0
        self._effort = self.effort
        self._stderr = tempfile.TemporaryFile()
        try:
            self._proc = self._popen(
                self.command(),
                cwd=self.folder,
                env={**child_env(), **self.extra_env},  # no API key: the plan pays
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=self._stderr,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=NO_WINDOW,
            )
        except OSError as e:
            log.error("Codoh couldn't start Claude Code (%s): %s", self.exe, e)
            self._proc = None
            raise RuntimeError(START_FAILED) from e
        log.info("Codoh: Claude Code started in %s", self.folder)
        if not self.aside:  # once: its copy is the chat's session from now on
            self.resume_at, self.fork = "", False
        proc = self._proc
        threading.Thread(
            target=self._read, args=(proc,), name="abdoh-codoh-claude", daemon=True
        ).start()
        self._control({"subtype": "initialize", "hooks": None})

    def _write(self, message: dict) -> None:
        proc = self._proc
        if proc is None or proc.stdin is None:
            raise OSError("Claude Code isn't running")
        proc.stdin.write(json.dumps(message) + "\n")
        proc.stdin.flush()

    def _control(self, request: dict) -> str:
        self._numbers += 1
        request_id = f"codoh-{self._numbers}"
        self._write({"type": "control_request", "request_id": request_id, "request": request})
        return request_id

    # ----- what the user does -----

    def warm(self) -> None:
        """Start the process before the first message. Raises RuntimeError."""
        with self._lock:
            if not self.alive():
                self._start()

    def send(self, text: str, images: list[dict] | None = None) -> None:
        """A message from the user: starts the process if needed. Raises RuntimeError."""
        if self.effort != self._effort and not self.in_use():
            self.close()
        with self._lock:
            if not self.alive():
                self._start()
            self.busy = self._asked = True
            self._stopping = False
            self._started_at = time.monotonic()
            self.last_used = time.monotonic()
            content: str | list[dict] = text
            if images:
                blocks: list[dict] = []
                for img in images:
                    try:
                        raw = Path(img["path"]).read_bytes()
                    except OSError:
                        continue
                    blocks.append(
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": img.get("mime") or "image/png",
                                "data": base64.standard_b64encode(raw).decode("ascii"),
                            },
                        }
                    )
                if blocks:
                    blocks.append({"type": "text", "text": text})
                    content = blocks
            message = {"type": "user", "message": {"role": "user", "content": content}}
            try:
                self._write(message)
            except (OSError, ValueError) as e:
                self.busy = self._asked = False
                raise RuntimeError(DIED) from e

    def steer(self, text: str) -> bool:
        """Claude Code's stream-json input runs each user message as a turn of its own, after
        the one that runs: there's no adding to the running turn. False: the manager steers
        softly (interrupt at a safe point, then carry on in the same session)."""
        return False

    def interrupt(self) -> None:
        """Stop the reply that's running (the chat goes on)."""
        with self._lock:
            if not self.busy or not self.alive():
                return
            self._stopping = True
        self._interrupt()

    def _interrupt(self) -> None:
        with self._lock:
            try:
                self._control({"subtype": "interrupt"})
            except (OSError, ValueError):
                pass

    def answer(self, request_id: str, allow: bool, data=None, rules=None, note: str = ""):
        """The user's answer to an approval card. `rules`: Claude Code's own suggestions to
        allow it for the rest of the chat (kept for this session only, never saved)."""
        form = self._forms.pop(str(request_id), None)
        if form is not None:  # a connector's question
            response = forms.reply(form, allow, (data or {}).get("answers"))
        elif allow:
            response = {"behavior": "allow", "updatedInput": data or {}}
            if rules:
                response["updatedPermissions"] = [
                    {**s, "destination": "session"} for s in rules if isinstance(s, dict)
                ]
        else:
            response = {"behavior": "deny", "message": note or "The user said no."}
        message = {
            "type": "control_response",
            "response": {"subtype": "success", "request_id": request_id, "response": response},
        }
        with self._lock:
            try:
                self._write(message)
            except (OSError, ValueError):
                log.info("Codoh: Claude Code was gone before the answer")

    def set_model(self, model: str) -> None:
        self.model = model
        self._change({"subtype": "set_model", "model": model or "default"})

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self._change({"subtype": "set_permission_mode", "mode": PERMISSION_MODES.get(mode)})

    def set_effort(self, effort: str) -> None:
        """Claude Code takes the effort when it starts: the next message starts it afresh
        (the chat goes on with --resume), once nothing it left running would end with it."""
        self.effort = effort
        if not self.in_use():
            self.close()

    def _change(self, request: dict) -> None:
        with self._lock:
            if self.alive():
                try:
                    self._control(request)
                except (OSError, ValueError):
                    pass

    def close(self) -> None:
        with self._lock:
            proc, self._proc = self._proc, None
            self.busy = self._asked = False
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)
        except Exception:
            log.debug("Codoh: couldn't stop Claude Code cleanly", exc_info=True)
        for stream in (proc.stdin, proc.stdout, self._stderr):
            try:
                if stream is not None:
                    stream.close()
            except Exception:  # noqa: S110 - already gone
                pass

    # ----- what Claude Code says -----

    def _emit(self, event: dict) -> None:
        try:
            self.on_event(event)
        except Exception:
            log.exception("Codoh: couldn't handle %s", event.get("type"))

    def _read(self, proc) -> None:
        try:
            for line in proc.stdout:
                self.last_used = time.monotonic()  # it says something: it isn't idle
                line = line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                self._handle(event)
        except (OSError, ValueError):
            pass
        if self.busy and self._proc is proc:  # it ended in the middle of a reply
            self.busy = self._asked = False
            detail = self._error_text(proc)
            stopped = self._stopping
            if detail:
                log.warning("Codoh: Claude Code ended: %s", detail[-300:])
            message = error_message(detail) if detail else DIED
            limit = "limit" in detail.lower()
            self._emit(
                {
                    "type": "done",
                    "ok": False,
                    "error": None if stopped else message,
                    "limit": limit,
                    "resets_at": None,
                    "stopped": stopped,
                }
            )

    def _error_text(self, proc) -> str:
        try:
            proc.wait(timeout=5)
            self._stderr.seek(0)
            return self._stderr.read().decode("utf-8", "replace").strip()[-800:]
        except Exception:
            return ""

    def _handle(self, event: dict) -> None:
        kind = event.get("type")
        if kind == "control_response":
            response = event.get("response") or {}
            data = response.get("response") or {}
            if "models" in data or "account" in data:
                self._emit({"type": "ready", "models": models_from(data), "plan": plan_name(data)})
                if "commands" in data:  # its slash commands and skills: Codoh's / menu
                    self._emit({"type": "commands", "commands": commands.from_claude(data)})
            elif "categories" in data:  # get_context_usage: how full the context is (story 307)
                self._emit({"type": "context", "context": context.from_claude(data),
                            "skills": context.skills_of_claude(data)})  # fmt: skip
            elif response.get("subtype") == "error":
                log.info("Codoh: Claude Code refused %s", str(response)[:200])
        elif kind == "control_request":
            request = event.get("request") or {}
            if request.get("subtype") == "can_use_tool":
                self._emit(
                    {
                        "type": "approval",
                        "id": event.get("request_id"),
                        "tool": request.get("tool_name") or "",
                        "input": request.get("input") or {},
                        "description": request.get("description") or "",
                        "suggestions": request.get("permission_suggestions") or [],
                        "tool_use_id": request.get("tool_use_id") or "",
                    }
                )
            else:
                self._other_request(str(event.get("request_id") or ""), request)
        elif kind == "control_cancel_request":  # answered elsewhere, or not needed any more
            request_id = str(event.get("request_id") or "")
            self._forms.pop(request_id, None)
            self._emit({"type": "withdrawn", "id": request_id})
        elif kind == "system" and event.get("subtype") == "compact_boundary":
            done = event.get("compact_metadata") or {}
            self._emit({"type": "compacted", "before": done.get("pre_tokens"),
                        "after": done.get("post_tokens")})  # fmt: skip
        elif kind == "system" and event.get("subtype") == "status":
            if event.get("status") == "compacting":
                self._emit({"type": "status", "text": "Compacting"})
        elif kind == "system" and event.get("subtype") == "init":
            sid = event.get("session_id")
            if sid and sid != self.session_id:
                self.session_id = sid
                self._emit({"type": "session", "id": sid})
            if self._asked and self._stopping:  # Stop ended a notice's turn: this one's meant
                self._interrupt()
        elif kind == "system" and event.get("subtype") == "background_tasks_changed":
            self._tasks = len(event.get("tasks") or [])
        elif kind == "stream_event":
            if not event.get("parent_tool_use_id"):  # a subagent's words aren't the reply
                self._by_itself()
                self._stream_event(event.get("event") or {})
        elif kind == "assistant":
            parent = str(event.get("parent_tool_use_id") or "")  # a subagent's (Task)
            if not parent:
                self._by_itself()
                self._last_uuid = str(event.get("uuid") or self._last_uuid)
            self._assistant(event.get("message") or {}, parent)
        elif kind == "user":
            self._tool_results(event)
        elif kind == "rate_limit_event":
            info = event.get("rate_limit_info") or {}
            usage.note_claude(info)  # Codoh's Usage panel (story 293)
            if info.get("status") == "rejected":
                self._limit = info.get("resetsAt")
        elif kind == "result":
            self._result(event)

    def _other_request(self, request_id: str, request: dict) -> None:
        """Claude Code waits for an answer to everything it asks: a connector's question is a
        card, and what Codoh doesn't know is refused at once instead of never answered."""
        what = str(request.get("subtype") or "?")
        if what == "elicitation":
            self._forms[request_id] = request
            who = str(request.get("mcp_server_name") or "")
            self._emit({"type": "approval", "id": request_id, "tool": "AskUserQuestion",
                        "input": forms.ask(who, request), "suggestions": [], "tool_use_id": "",
                        "description": f"{who} asks" if who else ""})  # fmt: skip
            return
        log.warning("Codoh: Claude Code asked for %s, which Codoh doesn't know", what)
        refusal = {"subtype": "error", "request_id": request_id,
                   "error": f"Codoh doesn't support {what}"}  # fmt: skip
        with self._lock:
            try:
                self._write({"type": "control_response", "response": refusal})
            except (OSError, ValueError):
                return
        self._emit({"type": "note", "text": UNKNOWN_ASK.format(what=what)})

    _limit = None  # Claude's limit was reached during this reply (when it resets)

    def _stream_event(self, inner: dict) -> None:
        what = inner.get("type")
        if what == "message_start":
            message = inner.get("message") or {}
            self._current = message.get("id") or ""
        elif what == "content_block_start":
            block = inner.get("content_block") or {}
            if block.get("type") == "thinking":
                self._emit({"type": "status", "text": "Thinking"})
        elif what == "content_block_delta":
            delta = inner.get("delta") or {}
            if delta.get("type") == "text_delta" and delta.get("text"):
                self._streamed.add(getattr(self, "_current", ""))
                self._emit({"type": "text", "delta": delta["text"]})

    def _assistant(self, message: dict, parent: str = "") -> None:
        streamed = message.get("id") in self._streamed
        for block in message.get("content") or []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use":
                self._emit(
                    {
                        "type": "tool",
                        "id": block.get("id") or "",
                        "name": block.get("name") or "",
                        "input": block.get("input") or {},
                        "parent": parent,
                    }
                )
            elif parent:
                continue  # what a subagent says goes back to the main agent, not to you
            elif block.get("type") == "text" and block.get("text") and not streamed:
                self._emit({"type": "text", "delta": block["text"]})  # no deltas came

    def _tool_results(self, event: dict) -> None:
        message = event.get("message") or {}
        content = message.get("content")
        if not isinstance(content, list):
            return
        result = event.get("tool_use_result")
        for block in content:
            if isinstance(block, dict) and block.get("type") == "tool_result":
                self._emit(
                    {
                        "type": "tool_result",
                        "id": block.get("tool_use_id") or "",
                        "ok": not block.get("is_error"),
                        "output": text_of(block.get("content")),
                        "result": result if isinstance(result, dict) else None,
                    }
                )

    def _by_itself(self) -> None:
        """It writes though nobody asked: a command it left in the background ended, and it
        goes on. That's a reply like any other (Stop works, and it isn't closed meanwhile)."""
        with self._lock:
            if self.busy or not self.alive():
                return
            self.busy, self._stopping = True, False
            self._started_at = time.monotonic()
        self._emit({"type": "working"})

    def _result(self, event: dict) -> None:
        # Claude Code also ends a turn for its own notices ("that command didn't finish before
        # the session ended"), before the user's message has even begun: that's not its end.
        by = str((event.get("origin") or {}).get("kind") or "human")
        if by != "human" and (self._asked or (not self.busy and not event.get("is_error"))):
            return
        self.busy = self._asked = False
        stopped, self._stopping = self._stopping, False
        limit, self._limit = self._limit, None
        seconds = time.monotonic() - self._started_at if self._started_at else 0.0
        failed = event.get("is_error") or event.get("subtype", "success") != "success"
        error = None
        text = str(event.get("result") or "")
        reached = limit is not None or (failed and "limit" in text.lower())
        if failed and not stopped:
            error = limit_message(limit) if reached else error_message(text)
            log.warning("Codoh: Claude Code reported an error: %s", text[:300])
        self._emit(
            {
                "type": "done",
                "ok": not failed or stopped,
                "error": error,
                "limit": bool(reached) and not stopped,
                "resets_at": float(limit) if limit else None,
                "stopped": stopped,
                "cost": event.get("total_cost_usd"),
                "seconds": round(seconds, 1),
                "uuid": self._last_uuid,  # where this reply ended (Edit from here)
            }
        )
        self.ask_context()

    def ask_context(self) -> None:
        """How full the context is now: a `context` event comes (story 307)."""
        with self._lock:
            if self.alive():
                try:
                    self._control({"subtype": "get_context_usage"})
                except (OSError, ValueError):
                    pass
