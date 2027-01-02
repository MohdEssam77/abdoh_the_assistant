"""A Codoh chat run by Antigravity, Google's coding agent, paid by the user's Gemini plan
(Google AI Pro, Ultra) (story 171).

One `agy acp` per chat, started in the project folder (the Agent Client Protocol, see acp.py).
The chat is an Antigravity session (loaded again by its id after a restart), each message a
prompt. What it does comes back as session updates: its message in chunks, tool calls with
their diffs and output, its plan. They become the same events as Claude Code's (agents/
claude.py), so the manager draws the same cards; what it asks before doing becomes an approval
card.

Codoh's modes as Antigravity's, when it has them: ask is its default (it asks before changes
and commands), auto_edit "accept-edits", plan "plan", full "auto". Whatever it asks anyway, the
manager answers by the chat's mode, as for the other agents.
"""

import logging
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

from abdoh_core.ai.agents import commands, context
from abdoh_core.ai.agents import models as model_list
from abdoh_core.ai.agents.acp import (
    AcpAgent,
    choices,
    config_option,
    current_model,
    diffs_of,
    image_block,
    models_of,
    modes_of,
    needs_sign_in,
    output_of,
    pick_option,
    resets_at,
    said_used_up,
    text_of,
    tool_of,
    used_up,
)
from abdoh_core.ai.agents.appserver import AppServerError

log = logging.getLogger(__name__)

START_FAILED = "Codoh couldn't start Antigravity."
DIED = "Antigravity stopped unexpectedly."
NOT_SIGNED_IN = (
    "Antigravity isn't signed in to your Google account: sign in under Settings → AI → Gemini plan."
)
FRESH = "Antigravity couldn't find its earlier session for this chat, so it started a new one."
REFUSED = "Gemini wouldn't go on with that."
NO_MODEL = "Antigravity couldn't switch to {model}, so it goes on with the model it had."
# Codoh's modes as Antigravity's mode ids (the first one it has)
MODES = {
    "ask": ("default", "request-review", "ask"),
    "auto_edit": ("accept-edits", "acceptEdits", "accept_edits", "auto-edit"),
    "plan": ("plan",),
    "full": ("auto", "always-proceed", "bypassPermissions", "full-access", "full"),
}
PLAN_STATUS = {"pending": "pending", "in_progress": "in_progress", "completed": "completed"}


def effort_value(option: dict | None, effort: str) -> str:
    """The thinking level option's value for Codoh's effort ("" when there's none that fits)."""
    values = [str(o.get("value")) for o in choices(option) if o.get("value")]
    if not values or not effort:
        return ""
    wanted = {"max": ("max", "xhigh", "high")}.get(effort, (effort,))
    for want in wanted:
        for value in values:
            if value.lower() == want:
                return value
    return ""


class AntigravityChat:
    """One chat's Antigravity (started when the first message is sent). Any agent that speaks
    ACP works the same way: a subclass says its name, command, environment and what to say
    when it fails (agents/opencode.py)."""

    agent = "antigravity"  # its name in codoh.agents.AGENTS
    who = "Antigravity"
    START_FAILED, DIED, FRESH, REFUSED, NO_MODEL = START_FAILED, DIED, FRESH, REFUSED, NO_MODEL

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
        self.extra_env = dict(extra_env or {})  # secrets this chat uses
        self.exe = Path(exe)
        self.folder = Path(folder)
        self.on_event = on_event
        self.model = model
        self.mode = mode
        self.effort = effort
        self.session_id = session_id
        self.fork = False  # Fork (story 310): go on in a copy of the session (session/fork)
        self._popen = popen
        self._agent: AcpAgent | None = None
        self._run: object = None  # which process this is: an earlier one may end late
        self._lock = threading.Lock()
        self._setup = threading.Lock()  # one handshake at a time
        self._ready = False
        self._session: dict = {}  # session/new's answer: its modes, models, options
        self._applied: dict = {}  # what Antigravity was told: model, mode, effort
        self._loading = False  # an old session's history comes back: not shown again
        self.busy = False
        self._stopping = False
        self._started_at = 0.0
        self._requests: dict[str, dict] = {}  # what it asks, by id: {id, options}
        self._calls: dict[str, dict] = {}  # tool calls of this turn, their updates merged
        self._shown: set[str] = set()  # tool calls with a card
        self._last = ""  # what the chat got last: "text" or "tool"
        self._notice: tuple[str, float] | None = None  # "quota reached", said as its answer
        self._cost: float | None = None  # what the session cost so far, when it's known
        self.last_used = time.monotonic()

    # ----- the process -----

    def command(self) -> list[str]:
        return [str(self.exe), "acp"]

    def env(self) -> dict:
        from abdoh_core.ai.agents.agy_setup import plan_env

        return plan_env()  # the Google account pays, not a key someone set

    def alive(self) -> bool:
        return self._agent is not None and self._agent.alive()

    def _spawn(self) -> None:
        run = self._run = object()
        try:
            self._agent = AcpAgent(
                self.command(), self.folder, {**self.env(), **self.extra_env},
                self._on_update, self._on_permission,
                lambda detail: self._on_exit(run, detail), popen=self._popen, name="antigravity",
            )  # fmt: skip
        except OSError as e:
            log.error("Codoh couldn't start %s (%s): %s", self.who, self.exe, e)
            self._agent = None
            raise RuntimeError(self.START_FAILED) from e
        self._ready = False
        self._applied = {}
        log.info("Codoh: %s started in %s", self.who, self.folder)

    def _prepare(self, agent: AcpAgent) -> None:
        """The handshake and the chat's session. Raises AppServerError."""
        with self._setup:
            if self._ready:
                return
            agent.hello()
            session = None
            fork, self.fork = self.fork, False
            if self.session_id and fork:  # Fork (story 310): a copy of the session
                if agent.can_fork():
                    self._loading = True  # what it may replay of the old session isn't new
                    try:
                        session = agent.fork_session(self.session_id, self.folder)
                    except AppServerError as e:
                        if needs_sign_in(e):
                            raise
                        log.info("Codoh: %s couldn't fork %s: %s", self.who, self.session_id, e)
                    finally:
                        self._loading = False
                if session is None:
                    self._emit({"type": "note", "text": self.FRESH})
            elif self.session_id and agent.can_load():
                self._loading = True
                try:
                    session = agent.load_session(self.session_id, self.folder)
                except AppServerError as e:
                    if needs_sign_in(e):
                        raise
                    log.info("Codoh: %s couldn't load %s: %s", self.who, self.session_id, e)
                    self._emit({"type": "note", "text": self.FRESH})
                finally:
                    self._loading = False
            elif self.session_id:
                self._emit({"type": "note", "text": self.FRESH})
            if session is None:
                session = agent.new_session(self.folder)
                self._cost = 0.0
            found = str(session.get("sessionId") or "")  # a new one, or the fork's copy
            if found and found != self.session_id:
                self.session_id = found
                self._emit({"type": "session", "id": found})
            self._session = session
            self._applied = {"model": current_model(session), "mode": "", "effort": ""}
            self._ready = True

    def _wanted_model(self, session: dict) -> str:
        """The model to run: the chat's, or for a model whose efforts are separate models
        ("Gemini 3 Pro (Low)", "(High)"), the one of the chat's effort (story 292)."""
        base = self.model or (current_model(session) if self.effort else "")
        if not base:
            return ""
        return model_list.pick_variant(
            model_list.fold_efforts(models_of(session)), base, self.effort
        )

    def wanted_mode(self, session: dict) -> str:
        """The agent's own name for the chat's mode ("": it has none that fits)."""
        offered = modes_of(session)
        return next((m for m in MODES.get(self.mode, ()) if m in offered), "")

    def _apply(self, agent: AcpAgent) -> None:
        """The chat's model, mode and effort, when they changed (what it lacks is skipped)."""
        session = self._session
        wanted = self._wanted_model(session)
        if wanted and wanted != self._applied.get("model"):
            try:
                model = self.model_id(wanted)
                if session.get("models") or not config_option(session, "model"):
                    agent.set_model(self.session_id, model)
                else:
                    agent.set_option(self.session_id,
                                     config_option(session, "model")["id"], model)  # fmt: skip
            except AppServerError as e:
                log.info("Codoh: %s didn't take the model %s: %s", self.who, wanted, e)
                self._emit({"type": "note", "text": self.NO_MODEL.format(model=wanted)})
            self._applied["model"] = wanted
        if self.mode != self._applied.get("mode"):
            wanted = self.wanted_mode(session)
            if wanted:
                try:
                    option = config_option(session, "mode")
                    if session.get("modes") or option is None:
                        agent.set_mode(self.session_id, wanted)
                    else:
                        agent.set_option(self.session_id, option["id"], wanted)
                except AppServerError as e:
                    log.info("Codoh: %s didn't take the mode %s: %s", self.who, wanted, e)
            self._applied["mode"] = self.mode
        if self.effort != self._applied.get("effort"):
            option = config_option(session, "thought_level")
            value = effort_value(option, self.effort)
            if option and value:
                try:
                    agent.set_option(self.session_id, option["id"], value)
                except AppServerError as e:
                    log.info("Codoh: %s didn't take the effort %s: %s", self.who, value, e)
            self._applied["effort"] = self.effort

    # ----- what the user does -----

    def send(self, text: str, images: list[dict] | None = None) -> None:
        """A message from the user: starts the agent if needed; the reply comes as events.
        Raises RuntimeError when it can't start."""
        with self._lock:
            if not self.alive():
                self._spawn()
            self.busy = True
            self._stopping = False
            self._calls.clear()
            self._shown.clear()
            self._notice = None
            self._started_at = self.last_used = time.monotonic()
            agent = self._agent
        threading.Thread(
            target=self._run_turn,
            args=(agent, text, list(images or [])),
            name="abdoh-agy-turn",
            daemon=True,
        ).start()

    def _run_turn(self, agent: AcpAgent, text: str, images: list[dict] | None = None) -> None:
        try:
            self._prepare(agent)
            if self._stopping:
                self._finish("cancelled")
                return
            self._apply(agent)
            blocks: list[dict] = []
            if images and agent.takes_images():
                for img in images:
                    try:
                        raw = Path(img["path"]).read_bytes()
                    except OSError:
                        continue
                    blocks.append(image_block(raw, img.get("mime") or "image/png"))
            blocks.append({"type": "text", "text": text})
            before = self._cost
            reason = agent.prompt(self.session_id, blocks)
            self._say_tokens(agent, before)
            self._finish(reason)
        except AppServerError as e:
            if self.busy:
                log.warning("Codoh: %s's turn failed: %s", self.who, e)
                self._finish("", e)
        except Exception as e:  # anything else: the chat mustn't work on for ever
            log.exception("Codoh: %s's turn broke", self.who)
            self._finish("", e)

    def _say_tokens(self, agent: AcpAgent, before: float | None) -> None:
        """What the reply took, for Codoh's Spending page. The session's cost so far is there
        with OpenCode only: the reply's is what it grew by."""
        used = getattr(agent, "used", None)
        if not used:
            return
        event = {"type": "tokens", "usage": dict(used), "model": self._applied.get("model") or ""}
        if before is not None and self._cost is not None and self._cost > before:
            event["usd"] = self._cost - before
        self._emit(event)

    def interrupt(self) -> None:
        """Stop the reply that's running (the chat goes on)."""
        with self._lock:
            if not self.busy or not self.alive():
                return
            self._stopping = True
            agent = self._agent
        for asked in list(self._requests.values()):  # what it waits for is cancelled too
            agent.choose(asked["id"], None)
        self._requests.clear()
        if self.session_id:
            agent.cancel(self.session_id)

    def answer(self, request_id: str, allow: bool, data=None, rules=None, note: str = ""):
        """The user's answer to an approval card. `rules`: allow it for the rest of the chat."""
        asked = self._requests.pop(str(request_id), None)
        agent = self._agent
        if asked is None or agent is None:
            log.info("Codoh: %s no longer waits for %s", self.who, request_id)
            return
        agent.choose(asked["id"], pick_option(asked["options"], allow, bool(rules)))

    def set_model(self, model: str) -> None:
        self.model = "" if model == "default" else model  # used from the next message

    def set_mode(self, mode: str) -> None:
        self.mode = mode

    def set_effort(self, effort: str) -> None:
        self.effort = effort

    def close(self) -> None:
        with self._lock:
            agent, self._agent = self._agent, None
            self.busy = False
        if agent is not None:
            agent.close()

    def model_id(self, model: str) -> str:
        """The chat's model as the agent names it."""
        return model

    def problem(self, error: Exception) -> tuple[str, bool]:
        """What to say when a turn failed, and whether it's the plan's limit."""
        from abdoh_core.ai.chain_util import why

        if needs_sign_in(error):
            return NOT_SIGNED_IN, False
        if used_up(error):
            text = why("gemini", "limit", resets_at(error), time.time())
            return f"{text[:1].upper()}{text[1:]}.", True
        if getattr(error, "gone", False):
            return self.DIED, False
        return str(error)[:600] or self.DIED, False

    # ----- what the agent says -----

    def _emit(self, event: dict) -> None:
        try:
            self.on_event(event)
        except Exception:
            log.exception("Codoh: couldn't handle %s", event.get("type"))

    def _on_exit(self, run: object, detail: str) -> None:
        if not self.busy or self._agent is None or run is not self._run:
            return  # closed by Codoh, or between replies (another one answers by now)
        if detail:
            log.warning("Codoh: %s ended: %s", self.who, detail[-300:])
        self._finish("cancelled" if self._stopping else "", AppServerError(self.DIED, gone=True))

    def _on_update(self, session_id: str, update: dict) -> None:
        if update.get("sessionUpdate") == "available_commands_update":  # Codoh's / menu
            self._emit({"type": "commands", "commands": commands.from_acp(update)})
            return
        if update.get("sessionUpdate") == "usage_update":  # how full the context is (story 307)
            spent = update.get("cost") or {}
            if spent.get("currency") == "USD" and isinstance(spent.get("amount"), int | float):
                self._cost = float(spent["amount"])
            found = context.from_acp(update)
            if found:
                self._emit({"type": "context", "context": found})
            return
        if self._loading or (session_id and self.session_id and session_id != self.session_id):
            return
        kind = update.get("sessionUpdate")
        if kind == "agent_message_chunk":
            text = text_of(update.get("content"))
            resets = said_used_up(text)
            if resets is not None:  # not an answer, unless it goes on after it
                self._notice = (text, resets)
                return
            self._not_a_notice()
            self._text(text)
        elif kind == "agent_thought_chunk":
            self._emit({"type": "status", "text": "Thinking"})
        elif kind in ("tool_call", "tool_call_update"):
            self._not_a_notice()
            self._call(update)
        elif kind == "plan":
            self._plan(update.get("entries") or [])

    def _not_a_notice(self) -> None:
        """It went on after what looked like its "quota reached" notice: that was its text."""
        held, self._notice = self._notice, None
        if held is not None:
            self._text(held[0])

    def _text(self, text: str) -> None:
        if not text:
            return
        self._last = "text"
        self._emit({"type": "text", "delta": text})

    def _call(self, update: dict) -> None:
        call_id = str(update.get("toolCallId") or "")
        if not call_id:
            return
        call = self._calls.setdefault(call_id, {})
        call.update({k: v for k, v in update.items() if v is not None})
        if call.get("kind") in ("think", "switch_mode"):
            self._emit({"type": "status", "text": "Thinking"})
            return
        if call_id not in self._shown:
            self._shown.add(call_id)
            name, data = tool_of(call, self.folder)
            self._last = "tool"
            self._emit({"type": "tool", "id": call_id, "name": name, "input": data})
        status = call.get("status")
        if status in ("completed", "failed") and not call.get("_done"):
            call["_done"] = True
            diffs = diffs_of(call, self.folder)
            result = {"diff": "\n".join(d for _, _, d in diffs if d)} if diffs else None
            self._emit({"type": "tool_result", "id": call_id, "ok": status == "completed",
                        "output": output_of(call), "result": result})  # fmt: skip

    def _plan(self, entries: list) -> None:
        """Its plan: a to-do card, like Claude Code's TodoWrite."""
        todos = [{"content": str(e.get("content") or ""),
                  "status": PLAN_STATUS.get(e.get("status"), "pending")}
                 for e in entries if isinstance(e, dict)]  # fmt: skip
        if not todos:
            return
        tool_id = f"plan-{time.monotonic_ns()}"
        self._last = "tool"
        self._emit({"type": "tool", "id": tool_id, "name": "TodoWrite", "input": {"todos": todos}})
        self._emit({"type": "tool_result", "id": tool_id, "ok": True, "output": "", "result": None})

    def _on_permission(self, request_id, params: dict) -> None:
        """It asks before doing something: an approval card."""
        asked = params.get("toolCall") or {}
        call_id = str(asked.get("toolCallId") or "")
        call = {**self._calls.get(call_id, {}), **{k: v for k, v in asked.items() if v is not None}}
        name, data = tool_of(call, self.folder)
        title = str(call.get("title") or "")
        if name == "Bash" and title and title != data.get("command"):
            data["description"] = title
        options = [o for o in params.get("options") or [] if isinstance(o, dict)]
        always = any(o.get("kind") == "allow_always" for o in options)
        key = str(request_id)
        self._requests[key] = {"id": request_id, "options": options}
        self._last = "tool"
        self._emit({"type": "approval", "id": key, "tool": name, "input": data,
                    "description": title if title not in (data.get("command"), name) else "",
                    "suggestions": [{"label": "Allow this for the rest of the chat"}] if always
                    else [], "tool_use_id": call_id})  # fmt: skip

    def _finish(self, reason: str, error: Exception | None = None) -> None:
        """The turn ended: done, with what went wrong."""
        with self._lock:
            if not self.busy:
                return
            self.busy = False
            stopped = self._stopping or reason == "cancelled"
            self._stopping = False
        self.last_used = time.monotonic()
        self._requests.clear()
        self._last = ""
        seconds = time.monotonic() - self._started_at if self._started_at else 0.0
        message, limit = None, False
        notice, self._notice = self._notice, None
        if error is None and notice is not None:  # the plan is used up: it only said so
            error = AppServerError(notice[0].strip())
        if error is not None and not stopped:
            message, limit = self.problem(error)
            log.warning("Codoh: %s reported an error: %s", self.who, str(error)[:300])
        elif reason == "refusal":
            message = self.REFUSED
        failed = message is not None
        self._emit({"type": "done", "ok": not failed, "error": message, "limit": limit,
                    "resets_at": (resets_at(error) or None) if limit else None, "stopped": stopped,
                    "seconds": round(seconds, 1)})  # fmt: skip
