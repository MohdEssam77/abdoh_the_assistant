"""Talking to an agent over the Agent Client Protocol (ACP, agentclientprotocol.com): JSON-RPC
2.0 on its stdin and stdout, one message per line. Antigravity's `agy acp` speaks it (Zed and
T3 Code drive Antigravity the same way).

The client says hello (`initialize`), opens a session in a folder (`session/new`, or
`session/load` for one it had), and sends each message as `session/prompt`, which answers when
the turn is over. Meanwhile the agent sends `session/update`s (its message in chunks, tool
calls and their updates, its plan) and asks before what needs the user's OK
(`session/request_permission`). Abdoh offers it no files or terminals of its own: the agent
uses its own tools, in its own sandbox.

Used by Codoh's Antigravity chats (agents/antigravity.py) and by Abdoh's Gemini brain
(abdoh/claude/gemini.py).
"""

import base64
import logging
import re
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from abdoh_core.ai.agents.appserver import AppServer, AppServerError

log = logging.getLogger(__name__)

PROTOCOL_VERSION = 1
AUTH_REQUIRED = -32000  # ACP's "authentication required"
# What a turn's long `session/prompt` may take before Abdoh stops waiting (a long task is fine)
TURN_SECONDS = 6 * 3600.0
_SIGN_IN = ("auth", "sign in", "signed in", "login", "log in", "credential", "unauthenticated")
_LIMIT = ("quota", "resource_exhausted", "resource exhausted", "rate limit", "rate-limit",
          "usage limit", "too many requests", "429", "limit reached", "exhausted")  # fmt: skip


def needs_sign_in(error: Exception) -> bool:
    """The agent said it isn't signed in (a used-up plan may name the account too)."""
    if getattr(error, "code", None) == AUTH_REQUIRED:
        return True
    text = str(error).lower()
    return any(w in text for w in _SIGN_IN) and not used_up(error)


def used_up(error: Exception | str) -> bool:
    """The agent said the plan's limit (its quota) is used up."""
    text = str(error).lower()
    return any(w in text for w in _LIMIT)


# "⚠ Individual quota reached. Please upgrade your subscription ... Resets in 2h11m57s."
_NOTICE = re.compile(
    r"^\s*⚠\ufe0f?\s*[^.\n]{0,60}\b(quota|limit|credits?)\b[^.\n]{0,20}"
    r"\b(reached|exhausted|exceeded|used up)\b",
    re.I,
)
_RESETS = re.compile(r"\bresets? in\s+((?:\d+\s*[dhms]\s*)+)", re.I)
_UNITS = {"d": 86400, "h": 3600, "m": 60, "s": 1}
NOTICE_CHARS = 500


def resets_at(text, now=time.time) -> float:
    """When a limit resets, from "Resets in 2h11m57s" (epoch seconds; 0: it doesn't say)."""
    found = _RESETS.search(str(text or ""))
    if not found:
        return 0.0
    parts = re.findall(r"(\d+)\s*([dhms])", found.group(1).lower())
    return now() + sum(int(n) * _UNITS[unit] for n, unit in parts)


def said_used_up(text, now=time.time) -> float | None:
    """Antigravity answers a used-up plan with a notice, as if it were its reply (no error, the
    turn ends like any other): when the limit resets then (0: it doesn't say), or None for an
    ordinary message."""
    text = str(text or "")
    if len(text) > NOTICE_CHARS or not _NOTICE.match(text):
        return None
    return resets_at(text, now)


def text_of(content) -> str:
    """A content block (or a list of them) as text."""
    if isinstance(content, list):
        return "".join(text_of(c) for c in content)
    if not isinstance(content, dict):
        return str(content or "")
    if content.get("type") == "content":  # a tool call's content wraps a block
        return text_of(content.get("content"))
    if content.get("type") in (None, "text"):
        return str(content.get("text") or "")
    if content.get("type") == "resource":
        return str((content.get("resource") or {}).get("text") or "")
    return ""


def image_block(data: bytes, mime: str = "image/png") -> dict:
    return {"type": "image", "mimeType": mime or "image/png",
            "data": base64.standard_b64encode(data).decode("ascii")}  # fmt: skip


def _raw(call: dict) -> dict:
    raw = call.get("rawInput")
    return raw if isinstance(raw, dict) else {}


def _first(raw: dict, *names) -> str:
    return next((str(raw[n]) for n in names if raw.get(n)), "")


def diffs_of(call: dict, folder: Path | None) -> list[tuple[str, str, str]]:
    """A tool call's changes: (path, "Write" for a new file else "Edit", a unified diff)."""
    from abdoh_core.ai.agents.cards import relative, unified

    found = []
    for item in call.get("content") or []:
        if not isinstance(item, dict) or item.get("type") != "diff":
            continue
        path = str(item.get("path") or "")
        old, new = item.get("oldText"), item.get("newText")
        name = relative(path, folder)
        tool = "Write" if old is None else "Edit"
        found.append((path, tool, unified(str(old or ""), str(new or ""), name)))
    return found


PATHS = ("file_path", "path", "Path", "AbsolutePath", "TargetFile", "SearchPath", "SearchDirectory")


def _is_web_search(raw: dict, path: str) -> bool:
    """A search with only a `query` (and maybe a `domain`): on the web. One in files says where.
    Strict, as Abdoh allows the web and files separately."""
    return bool(raw.get("query")) and not path and set(raw) <= {"query", "domain", "toolSummary"}


def tool_of(call: dict, folder: Path | None) -> tuple[str, dict]:
    """An ACP tool call as one of the cards Codoh draws for Claude Code's tools."""
    kind = str(call.get("kind") or "other")
    raw = _raw(call)
    title = str(call.get("title") or "")
    paths = [str(loc["path"]) for loc in call.get("locations") or []
             if isinstance(loc, dict) and loc.get("path")]  # fmt: skip
    path = paths[0] if paths else _first(raw, *PATHS)
    diffs = diffs_of(call, folder)
    # every file it touches: an approval is only within your folders when all of them are
    touched = list(dict.fromkeys([p for p, _, _ in diffs if p] + paths))
    more = {"paths": touched} if len(touched) > 1 else {}
    if diffs:
        tool = diffs[0][1] if len(diffs) == 1 else "Edit"
        shown = "\n".join(d for _, _, d in diffs if d)
        return tool, {"file_path": diffs[0][0], "diff": shown, **more}
    if kind in ("edit", "delete", "move"):
        return "Edit", {"file_path": path or title, "diff": "", **more}
    if kind == "read":
        return "Read", {"file_path": path or title, **more}
    if kind == "search":
        if _is_web_search(raw, path):  # Gemini's search_web has the same kind as a file search
            return "WebSearch", {"query": raw["query"]}
        pattern = _first(raw, "query", "pattern", "Query", "Pattern") or title
        return "Grep", {"pattern": pattern, "path": path or None}
    if kind == "execute":
        command = _first(raw, "command", "CommandLine", "cmd") or title
        return "Bash", {"command": command, "description": ""}
    if kind == "fetch":
        url = _first(raw, "url", "Url", "query", "Query") or title
        if url.startswith(("http://", "https://")):
            return "WebFetch", {"url": url}
        return "WebSearch", {"query": url}
    return title or kind, dict(raw)


def output_of(update: dict) -> str:
    """What a tool call gave back, as text."""
    parts = [c for c in update.get("content") or [] if isinstance(c, dict)]
    text = "\n".join(t for t in (text_of(c) for c in parts if c.get("type") == "content") if t)
    if text:
        return text
    raw = update.get("rawOutput")
    if isinstance(raw, str):
        return raw
    if isinstance(raw, dict):
        return _first(raw, "output", "stdout", "content", "result", "error")
    return ""


def choices(option: dict | None) -> list[dict]:
    """A select config option's values (grouped ones flattened)."""
    found = []
    for o in (option or {}).get("options") or []:
        if isinstance(o, dict) and isinstance(o.get("options"), list):
            found.extend(x for x in o["options"] if isinstance(x, dict))
        elif isinstance(o, dict):
            found.append(o)
    return found


def config_option(session: dict, category: str) -> dict | None:
    for option in session.get("configOptions") or []:
        if isinstance(option, dict) and category in (option.get("category"), option.get("id")):
            return option
    return None


def models_of(session: dict) -> list[dict]:
    """The models a session offers: [{id, name, line}] (ACP's `models`, or a config option)."""
    listed = (session.get("models") or {}).get("availableModels") or []
    found = [{"id": str(m.get("modelId")), "name": str(m.get("name") or m.get("modelId")),
              "line": str(m.get("description") or "")}
             for m in listed if isinstance(m, dict) and m.get("modelId")]  # fmt: skip
    if not found:
        found = [{"id": str(o.get("value")), "name": str(o.get("name") or o.get("value")),
                  "line": str(o.get("description") or "")}
                 for o in choices(config_option(session, "model")) if o.get("value")]  # fmt: skip
    return found


def current_model(session: dict) -> str:
    models = session.get("models") or {}
    if models.get("currentModelId"):
        return str(models["currentModelId"])
    return str((config_option(session, "model") or {}).get("currentValue") or "")


def modes_of(session: dict) -> list[str]:
    """The mode ids a session offers (ACP's `modes`, or a config option)."""
    listed = (session.get("modes") or {}).get("availableModes") or []
    found = [str(m.get("id")) for m in listed if isinstance(m, dict) and m.get("id")]
    return found or [str(o.get("value")) for o in choices(config_option(session, "mode"))]


def pick_option(options: list, allow: bool, always: bool = False) -> str | None:
    """The permission option for the user's answer (None: there's none that fits)."""
    if allow:
        kinds = ["allow_always", "allow_once"] if always else ["allow_once"]
    else:
        kinds = ["reject_once", "reject_always"]
    for kind in kinds:
        for option in options or []:
            if isinstance(option, dict) and option.get("kind") == kind:
                return str(option.get("optionId"))
    return None


class AcpAgent:
    """One ACP agent's process. `on_update(session id, update)` gets the session/updates;
    `on_permission(request id, params)` gets what it asks (answer with `choose`)."""

    def __init__(
        self,
        command: list[str],
        cwd,
        env: dict | None,
        on_update: Callable[[str, dict], None],
        on_permission: Callable[[object, dict], None],
        on_exit: Callable[[str], None] = lambda detail: None,
        popen=subprocess.Popen,
        name: str = "agent",
    ):
        self.name = name
        self.info: dict = {}  # initialize's answer
        self.used: dict = {}  # the last message's tokens
        self._on_update = on_update
        self._on_permission = on_permission
        self.server = AppServer(command, cwd, env, self._on_message, on_exit, popen=popen,
                                name=name, jsonrpc=True)  # fmt: skip

    def alive(self) -> bool:
        return self.server.alive()

    def close(self) -> None:
        self.server.close()

    # ----- the handshake -----

    def hello(self, seconds: float = 60.0) -> dict:
        from abdoh_core import __version__

        params = {
            "protocolVersion": PROTOCOL_VERSION,
            "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False},
                                   "terminal": False},
            "clientInfo": {"name": "abdoh", "title": "Abdoh", "version": __version__},
        }  # fmt: skip
        self.info = self.server.request("initialize", params, seconds) or {}
        return self.info

    def can_load(self) -> bool:
        return bool((self.info.get("agentCapabilities") or {}).get("loadSession"))

    def can_fork(self) -> bool:
        """session/fork (ACP's sessionCapabilities.fork; Antigravity has it)."""
        caps = self.info.get("agentCapabilities") or {}
        return "fork" in (caps.get("sessionCapabilities") or caps.get("session_capabilities") or {})

    def takes_images(self) -> bool:
        capabilities = (self.info.get("agentCapabilities") or {}).get("promptCapabilities") or {}
        return bool(capabilities.get("image"))

    def sign_in_method(self) -> str:
        """The agent's way to sign in with an account in the browser ("" if it has none)."""
        methods = [m for m in self.info.get("authMethods") or [] if isinstance(m, dict)]
        for method in methods:
            words = f"{method.get('id', '')} {method.get('name', '')}".lower()
            if any(w in words for w in ("google", "oauth", "login", "sign")):
                return str(method.get("id") or "")
        return str(methods[0].get("id") or "") if methods else ""

    def authenticate(self, method: str, seconds: float) -> None:
        self.server.request("authenticate", {"methodId": method}, seconds)

    # ----- sessions -----

    def new_session(self, cwd, seconds: float = 60.0) -> dict:
        return self.server.request("session/new", {"cwd": str(cwd), "mcpServers": []},
                                   seconds) or {}  # fmt: skip

    def fork_session(self, session_id: str, cwd, seconds: float = 120.0) -> dict:
        params = {"sessionId": session_id, "cwd": str(cwd), "mcpServers": []}
        return self.server.request("session/fork", params, seconds) or {}

    def load_session(self, session_id: str, cwd, seconds: float = 120.0) -> dict:
        params = {"sessionId": session_id, "cwd": str(cwd), "mcpServers": []}
        return self.server.request("session/load", params, seconds) or {}

    def prompt(self, session_id: str, blocks: list[dict], seconds: float = TURN_SECONDS) -> str:
        """Send a message; returns when the turn is over, with why it stopped (end_turn,
        cancelled, refusal, max_tokens, ...). Raises AppServerError."""
        params = {"sessionId": session_id, "prompt": blocks}
        self.used = {}
        result = self.server.request("session/prompt", params, seconds) or {}
        self.used = result.get("usage") or {}  # the tokens this message took
        return str(result.get("stopReason") or "end_turn")

    def cancel(self, session_id: str) -> None:
        try:
            self.server.notify("session/cancel", {"sessionId": session_id})
        except AppServerError:
            pass

    def set_mode(self, session_id: str, mode: str) -> None:
        self.server.request("session/set_mode", {"sessionId": session_id, "modeId": mode})

    def set_model(self, session_id: str, model: str) -> None:
        self.server.request("session/set_model", {"sessionId": session_id, "modelId": model})

    def set_option(self, session_id: str, option: str, value: str) -> None:
        params = {"sessionId": session_id, "configId": option, "value": value}
        self.server.request("session/set_config_option", params)

    # ----- what the agent sends -----

    def choose(self, request_id, option_id: str | None) -> None:
        """Answer a permission request: the option picked, or None (cancelled)."""
        outcome = {"outcome": "selected", "optionId": option_id} if option_id else {
            "outcome": "cancelled"}  # fmt: skip
        try:
            self.server.respond(request_id, {"outcome": outcome})
        except AppServerError:
            log.info("%s was gone before the answer", self.name)

    def _on_message(self, message: dict) -> None:
        method = str(message.get("method") or "")
        params = message.get("params") or {}
        if method == "session/update":
            self._on_update(str(params.get("sessionId") or ""), params.get("update") or {})
        elif "id" in message and method == "session/request_permission":
            self._on_permission(message["id"], params)
        elif "id" in message:  # files, terminals: Abdoh doesn't offer them
            log.info("%s asked for %s: not offered", self.name, method)
            try:
                self.server.respond_error(message["id"], -32601, f"{method} isn't supported")
            except AppServerError:
                pass
