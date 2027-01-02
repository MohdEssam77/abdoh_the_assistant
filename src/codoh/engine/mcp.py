"""Unified MCP (Model Context Protocol) server manager & Codoh's own JSON-RPC 2.0 MCP server.

1. **MCP Manager**: reads, adds, toggles, and removes MCP server entries across project-level
   ``.mcp.json`` and user-level agent configs (Claude Code ``~/.claude.json``, OpenCode
   ``~/.config/opencode/opencode.json``, Antigravity ``~/.gemini/config/mcp_config.json``,
   Codex ``~/.codex/config.toml``). These files are the agents' own, with a lot more in them: only
   the one server is changed, and a file Codoh can't read whole is never written.
2. **Codoh MCP Server** (``POST /mcp`` & ``codoh mcp-stdio``): exposes Codoh's projects, chats,
   and git status as standard MCP tools so external agents/IDEs can drive Codoh programmatically.
"""

from __future__ import annotations

import json
import logging
import re
import shlex
import shutil
import sys
import tomllib
from pathlib import Path

from abdoh_core.files import read_text, write_atomic
from abdoh_core.ipc import BridgeError
from codoh import __version__
from codoh.engine import goals

log = logging.getLogger(__name__)

PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")  # the newest first
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
PARKED = "mcp_off.json"  # Claude Code has no switch for your own servers: Codoh keeps them here
NOT_READ = "Codoh can't read {name} (it may have comments in it), so nothing was changed there."


class McpError(RuntimeError):
    """It didn't work, in words for people."""


def _first_there(*paths: Path) -> Path:
    return next((p for p in paths if p.is_file()), paths[0])


def _config_targets(folder: str | Path = "", home: Path | None = None) -> list[dict]:
    root = Path(home) if home is not None else Path.home()
    targets: list[dict] = []
    if folder and Path(str(folder)).is_dir():
        targets.append(
            {
                "scope": "project",
                "agent": "claude",
                "label": "This project (.mcp.json)",
                "path": Path(str(folder)) / ".mcp.json",
                "key": "mcpServers",
            }
        )
    agy = root / ".gemini"
    opencode = root / ".config" / "opencode"
    for scope, label, path, key in (
        ("claude", "Claude Code", root / ".claude.json", "mcpServers"),
        ("codex", "Codex", root / ".codex" / "config.toml", "mcp_servers"),
        ("antigravity", "Antigravity",
         _first_there(agy / "config" / "mcp_config.json",
                      agy / "antigravity" / "mcp_config.json"), "mcpServers"),
        ("opencode", "OpenCode",
         _first_there(opencode / "opencode.json", opencode / "opencode.jsonc"), "mcp"),
    ):  # fmt: skip
        targets.append({"scope": scope, "agent": scope, "label": label, "path": path, "key": key})
    return targets


def _find_target(scope: str, folder: str | Path = "", *, home: Path | None = None) -> dict:
    for target in _config_targets(folder, home=home):
        if target["scope"] == scope:
            return target
    raise McpError("Open a project first." if scope == "project" else f"Unknown scope: {scope}")


# ----- the files, as they are -----


def _read(path: Path) -> dict:
    """A config file's contents ({} when there's none). McpError: it's there, but unreadable."""
    if not path.is_file():
        return {}
    try:
        text = read_text(path)
        data = tomllib.loads(text) if path.suffix == ".toml" else json.loads(text or "{}")
    except (OSError, ValueError) as e:
        raise McpError(NOT_READ.format(name=path.name)) from e
    if not isinstance(data, dict):
        raise McpError(NOT_READ.format(name=path.name))
    return data


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        write_atomic(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    except OSError as e:
        raise McpError(f"Couldn't write {path.name}: {e.strerror or e}") from e


def _servers(data: dict, key: str) -> dict:
    found = data.get(key)
    return found if isinstance(found, dict) else {}


# ----- Codex's TOML, a few lines at a time (Python reads it, but doesn't write it) -----


def _toml_key(name: str) -> str:
    return name if re.fullmatch(r"[A-Za-z0-9_-]+", name) else json.dumps(name)


def _toml_block(name: str, entry: dict) -> str:
    head = f"mcp_servers.{_toml_key(name)}"
    lines = [f"[{head}]"]
    for key, value in entry.items():
        if key != "env":
            lines.append(f"{key} = {json.dumps(value, ensure_ascii=False)}")
    if entry.get("env"):
        lines += ["", f"[{head}.env]"]
        lines += [
            f"{_toml_key(k)} = {json.dumps(v, ensure_ascii=False)}" for k, v in entry["env"].items()
        ]
    return "\n".join(lines)


def _toml_change(path: Path, name: str, entry: dict | None = None, on: bool | None = None) -> None:
    """Add a server (`entry`), switch it (`on`), or take it out. Read again before it's written:
    when anything else would change, or this didn't, the file stays as it is."""
    old = _read(path)
    text = read_text(path) if path.is_file() else ""
    named = "|".join(re.escape(n) for n in (name, f'"{name}"', f"'{name}'"))
    header = re.compile(rf"^\s*\[\s*mcp_servers\s*\.\s*(?:{named})\s*(\]|\.)", re.M)
    any_header = re.compile(r"^\s*\[\[?\s*[A-Za-z0-9_\"'][^\n=,]*\]\]?\s*(?:#.*)?$")
    want = {**old, "mcp_servers": dict(_servers(old, "mcp_servers"))}
    lines, kept, mine = text.splitlines(), [], False
    if entry is not None:
        kept = [*lines, *([""] if text.strip() else []), _toml_block(name, entry)]
        want["mcp_servers"][name] = entry
    elif on is not None:
        for line in lines:
            if any_header.match(line):
                found = header.match(line)
                mine = bool(found and found.group(1) == "]")
                kept.append(line)
                if mine:
                    kept.append(f"enabled = {'true' if on else 'false'}")
            elif not (mine and re.match(r"\s*enabled\s*=", line)):
                kept.append(line)
        want["mcp_servers"][name] = {**want["mcp_servers"][name], "enabled": on}
    else:
        for line in lines:
            if any_header.match(line):
                mine = bool(header.match(line))
            if not mine:
                kept.append(line)
        want["mcp_servers"].pop(name, None)
    new = "\n".join(kept).strip() + "\n"
    try:
        got = tomllib.loads(new)
    except ValueError:
        got = None
    if got is None or {**got, "mcp_servers": _servers(got, "mcp_servers")} != want:
        raise McpError(f"{path.name} is written in a way Codoh can't change safely. Edit it there.")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        write_atomic(path, new)
    except OSError as e:
        raise McpError(f"Couldn't write {path.name}: {e.strerror or e}") from e


# ----- what's there -----


def _local_settings(folder: str | Path) -> Path:
    return Path(str(folder)) / ".claude" / "settings.local.json"


def _off_here(folder: str | Path) -> list[str]:
    """The .mcp.json servers you switched off, as Claude Code keeps it."""
    try:
        found = _read(_local_settings(folder)).get("disabledMcpjsonServers")
    except McpError:
        return []
    return [str(n) for n in found] if isinstance(found, list) else []


def _shown(name: str, raw: dict, target: dict, enabled: bool) -> dict:
    command, args = raw.get("command"), raw.get("args")
    args = args if isinstance(args, list) else []
    if isinstance(command, list):  # OpenCode: the program and its words in one
        command, args = (command[0] if command else ""), command[1:]
    url = str(raw.get("url") or raw.get("serverUrl") or "")
    env = raw.get("environment") or raw.get("env")
    return {
        "name": name,
        "scope": target["scope"],
        "agent": target["agent"],
        "source": target["label"],
        "transport": "http" if url and not command else "stdio",
        "command": str(command or ""),
        "args": [str(a) for a in args],
        "url": url,
        "env": sorted(str(k) for k in env) if isinstance(env, dict) else [],  # never the values
        "enabled": enabled,
    }


def list_servers(
    folder: str | Path = "", *, home: Path | None = None, kept: Path | None = None
) -> dict:
    """List all configured MCP servers across project and user agent configs. `kept`: Codoh's own
    folder, with the servers switched off in Claude Code."""
    servers: list[dict] = []
    scopes: list[dict] = []
    off = _off_here(folder) if folder else []
    for target in _config_targets(folder, home=home):
        path, problem = target["path"], ""
        try:
            found = _servers(_read(path), target["key"])
        except McpError as e:
            found, problem = {}, str(e)
        scopes.append({"scope": target["scope"], "label": target["label"], "path": str(path),
                       "exists": path.is_file(), "error": problem})  # fmt: skip
        for name, raw in found.items():
            if not isinstance(raw, dict):
                continue
            on = name not in off if target["scope"] == "project" else (
                not raw.get("disabled") and raw.get("enabled", True) is not False)  # fmt: skip
            servers.append(_shown(str(name), raw, target, on))
        if target["scope"] == "claude" and kept is not None:
            for name, raw in _parked(kept).items():
                if name not in found and isinstance(raw, dict):
                    servers.append(_shown(str(name), raw, target, False))
    return {"ok": True, "servers": servers, "scopes": scopes}


def _parked(kept: Path) -> dict:
    try:
        return _read(Path(kept) / PARKED)
    except McpError:
        return {}


# ----- changing it -----


def _words(args) -> list[str]:
    """What's typed after a command, as separate words: "C:\\My Files" in quotes is one."""
    if isinstance(args, list):
        return [str(a) for a in args if str(a).strip()]
    typed = shlex.shlex(str(args or ""), posix=True)
    typed.whitespace_split, typed.commenters, typed.escape = True, "", ""
    try:
        return list(typed)
    except ValueError as e:
        raise McpError('A " is missing in the arguments.') from e


def _entry(scope: str, command: str, args: list[str], url: str, env: dict) -> dict:
    """A server as its agent writes it: each has its own words for it."""
    env = {str(k): str(v) for k, v in (env or {}).items()}
    if url and not command:
        if scope == "antigravity":
            return {"serverUrl": url}
        if scope == "opencode":
            return {"type": "remote", "url": url, "enabled": True}
        if scope == "codex":
            return {"url": url}
        return {"type": "sse" if url.rstrip("/").endswith("/sse") else "http", "url": url}
    if scope == "opencode":
        entry: dict = {"type": "local", "command": [command, *args], "enabled": True}
        return {**entry, "environment": env} if env else entry
    if scope == "claude" and sys.platform == "win32":
        # npx and the like are scripts on Windows: Claude Code starts those only through cmd
        if str(shutil.which(command) or "").lower().endswith((".cmd", ".bat")):
            command, args = "cmd", ["/c", command, *args]
    entry = {"command": command, "args": args}
    return {**entry, "env": env} if env else entry


def _done(folder, home, kept, **more) -> dict:
    return {"ok": True, **more, "servers": list_servers(folder, home=home, kept=kept)}


def save_server(
    folder: str | Path, server: dict, *, home: Path | None = None, kept: Path | None = None
) -> dict:
    """Add an MCP server to the chosen scope (default: ``project`` or ``claude``)."""
    server = server if isinstance(server, dict) else {}
    name = str(server.get("name") or "").strip()
    command, url = str(server.get("command") or "").strip(), str(server.get("url") or "").strip()
    scope = str(server.get("scope") or ("project" if folder else "claude")).strip()
    if not _NAME_RE.match(name):
        return {"ok": False, "error": "A name has letters, digits, - and _, like github."}
    if not command and not url:
        return {"ok": False, "error": "Enter a command, or a web address."}
    if url and not command and not re.match(r"https?://\S+$", url, re.I):
        return {"ok": False, "error": "The address has to start with https:// or http://."}
    try:
        target = _find_target(scope, folder, home=home)
        entry = _entry(scope, command, _words(server.get("args")), url, server.get("env") or {})
        data = _read(target["path"])
        there = _servers(data, target["key"])
        if name in there or (scope == "claude" and kept is not None and name in _parked(kept)):
            raise McpError(f"{target['label']} has a server called {name} already.")
        if target["path"].suffix == ".toml":
            _toml_change(target["path"], name, entry=entry)
        else:
            _write_json(target["path"], {**data, target["key"]: {**there, name: entry}})
    except McpError as e:
        return {"ok": False, "error": str(e)}
    return _done(folder, home, kept, server=name, scope=scope)


def toggle_server(
    folder: str | Path,
    name: str,
    enabled: bool,
    scope: str = "project",
    *,
    home: Path | None = None,
    kept: Path | None = None,
) -> dict:
    """Switch a server on or off, the way its agent knows it; the rest of it stays."""
    try:
        target = _find_target(scope, folder, home=home)
        path, key = target["path"], target["key"]
        data = _read(path)
        there = dict(_servers(data, key))
        parked = _parked(kept) if scope == "claude" and kept is not None else {}
        if name not in there and name not in parked:
            raise McpError(f"There's no server called {name} in {target['label']}.")
        if scope == "project":
            local = _local_settings(folder)
            said = _read(local)
            off = [n for n in _off_here(folder) if n != name] + ([] if enabled else [name])
            _write_json(local, {**said, "disabledMcpjsonServers": off})
        elif scope == "claude":
            if kept is None:
                raise McpError("Claude Code has no switch for this one.")
            if enabled and name in parked:
                _write_json(path, {**data, key: {**there, name: parked.pop(name)}})
                _write_json(Path(kept) / PARKED, parked)
            elif not enabled and name in there:
                parked[name] = there.pop(name)  # kept first: it's never in neither
                _write_json(Path(kept) / PARKED, parked)
                _write_json(path, {**data, key: there})
        elif path.suffix == ".toml":
            _toml_change(path, name, on=bool(enabled))
        else:
            entry = dict(there[name])
            if scope == "opencode":
                entry["enabled"] = bool(enabled)
            elif enabled:
                entry.pop("disabled", None)
            else:
                entry["disabled"] = True
            _write_json(path, {**data, key: {**there, name: entry}})
    except McpError as e:
        return {"ok": False, "error": str(e)}
    return _done(folder, home, kept)


def delete_server(
    folder: str | Path,
    name: str,
    scope: str = "project",
    *,
    home: Path | None = None,
    kept: Path | None = None,
) -> dict:
    """Delete an MCP server entry from the chosen scope."""
    try:
        target = _find_target(scope, folder, home=home)
        path, key = target["path"], target["key"]
        data = _read(path)
        there = dict(_servers(data, key))
        parked = _parked(kept) if scope == "claude" and kept is not None else {}
        if name in parked and kept is not None:
            parked.pop(name)
            _write_json(Path(kept) / PARKED, parked)
        elif name not in there:
            raise McpError(f"There's no server called {name} in {target['label']}.")
        elif path.suffix == ".toml":
            _toml_change(path, name)
        else:
            there.pop(name)
            _write_json(path, {**data, key: there})
    except McpError as e:
        return {"ok": False, "error": str(e)}
    return _done(folder, home, kept, removed=name)


# ---------- Codoh as a JSON-RPC 2.0 MCP Server (/mcp & codoh mcp-stdio) ----------

MODES = ("ask", "auto_edit", "plan")  # never full access: only you give that, in Codoh


def _tool(name: str, about: str, needed: tuple = (), **words) -> dict:
    schema = {"type": "object", "properties": words, "additionalProperties": False}
    return {"name": name, "description": about,
            "inputSchema": {**schema, "required": list(needed)} if needed else schema}  # fmt: skip


_TEXT = {"type": "string"}
TOOLS = [
    _tool("codoh_list_projects", "List recent project folders registered in Codoh."),
    _tool("codoh_list_models", "List the models of the plans and keys that are ready in Codoh."),
    _tool("codoh_list_chats", "List Codoh coding chats (optionally filtered by folder).",
          folder=_TEXT),
    _tool("codoh_read_chat", "Read recent messages and status from a Codoh chat: `busy` while it "
          "works, `waiting` when it needs the user's OK.", ("chat_id",), chat_id=_TEXT,
          limit={"type": "integer", "minimum": 1, "maximum": 50}),
    _tool("codoh_new_chat", "Create a new Codoh chat in a project folder. To hand a task to "
          "another model, give `model` (from codoh_list_models) and `text`. `copy`: it works in "
          "its own Git worktree, so your files stay as they are until the user brings them in.",
          ("folder",), folder=_TEXT, title=_TEXT, model=_TEXT, text=_TEXT,
          mode={"type": "string", "enum": list(MODES)}, copy={"type": "boolean"}),
    _tool("codoh_send_message", "Send a coding prompt to an existing Codoh chat.",
          ("chat_id", "text"), chat_id=_TEXT, text=_TEXT),
]  # fmt: skip


NOT_OPEN = "Codoh isn't open. Open it, then try again."
TELLS = 120.0  # a new chat may first plan, or start an agent


def relay(asked, answers, link) -> None:
    """Each message that comes in goes to the open Codoh (`link`), and its answer back."""
    for raw in asked:
        line = raw.strip().lstrip("\ufeff")
        if not line:
            continue
        try:
            request = json.loads(line)
        except ValueError:
            said = CodohMcpServer._err(None, -32700, "Parse error")
        else:
            said = _relayed(request, link)
        if said is not None:
            answers.write(json.dumps(said) + "\n")
            answers.flush()


def _relayed(request, link) -> dict | None:
    if not isinstance(request, dict) or "id" not in request:
        return None  # a notification
    if request.get("method") in ("initialize", "ping", "tools/list"):  # these need no Codoh
        return CodohMcpServer(None).handle(request)
    try:
        return link.request("POST", "/mcp", payload=request, timeout=TELLS)
    except BridgeError as e:
        words = NOT_OPEN if not link.available() else str(e)
        content = [{"type": "text", "text": words}]
        return CodohMcpServer._ok(request["id"], {"content": content, "isError": True})


def command() -> list[str]:
    """How another program starts `mcp-stdio`: this Codoh.exe, or this Python."""
    if getattr(sys, "frozen", False):
        return [sys.executable, "mcp-stdio"]
    python = Path(sys.executable)
    console = python.with_name("python.exe")
    return [str(console if console.is_file() else python), "-m", "codoh", "mcp-stdio"]


class CodohMcpServer:
    """Minimal, zero-dependency JSON-RPC 2.0 MCP server wrapping a ``CodohManager``."""

    def __init__(self, manager) -> None:
        self.manager = manager

    def handle(self, payload: dict) -> dict | None:
        """The answer to a message (None: a notification, which gets none)."""
        if not isinstance(payload, dict):
            return self._err(None, -32600, "Invalid Request")
        if "id" not in payload:
            return None
        req_id = payload["id"]
        method = str(payload.get("method") or "")
        params = payload.get("params") if isinstance(payload.get("params"), dict) else {}

        if method == "initialize":
            asked = params.get("protocolVersion")
            return self._ok(
                req_id,
                {
                    "protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "codoh", "version": __version__},
                },
            )
        if method == "ping":
            return self._ok(req_id, {})
        if method == "tools/list":
            return self._ok(req_id, {"tools": TOOLS})
        if method == "tools/call":
            return self._call_tool(req_id, params)
        return self._err(req_id, -32601, f"Method not found: {method}")

    def _call_tool(self, req_id, params: dict) -> dict:
        name = str(params.get("name") or "")
        args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        if name not in [t["name"] for t in TOOLS]:
            return self._err(req_id, -32602, f"Unknown tool: {name}")
        try:
            result = self.do(name, args)
            failed = result.get("ok") is False
        except Exception as exc:
            result, failed = {"ok": False, "error": str(exc)}, True
        text = json.dumps(result, indent=2, ensure_ascii=False)
        return self._ok(req_id, {"content": [{"type": "text", "text": text}], "isError": failed})

    def do(self, name: str, args: dict) -> dict:
        """One tool's work (also for programs outside: bots.py). ValueError: what's wrong."""
        m = self.manager
        cid, text = str(args.get("chat_id") or "").strip(), str(args.get("text") or "").strip()
        if name == "codoh_list_projects":
            return {"folders": m.state().get("folders") or []}
        if name == "codoh_list_models":
            return {"models": [
                {"model": f"{g['account']}:{x['id']}", "name": x.get("name") or x["id"],
                 "plan": g["name"]}
                for g in m.models()["accounts"] if g["ready"] for x in g["models"][:40]
            ]}  # fmt: skip
        if name == "codoh_list_chats":
            chats = m.state().get("chats") or []
            folder = str(args.get("folder") or "").strip()
            if folder:
                chats = [c for c in chats if m._same_folder(str(c.get("folder") or ""), folder)]
            shown = ("id", "title", "folder", "agent", "model", "mode", "running", "updated")
            return {"chats": [{k: c.get(k) for k in shown} for c in chats[:40]]}
        if name == "codoh_read_chat":
            limit = max(1, min(50, int(args.get("limit") or 15)))
            snap = m.chat(cid)
            if not snap or not snap.get("ok"):
                raise ValueError(f"Chat '{cid}' not found.")
            chat, items = snap.get("chat") or snap, snap.get("items") or []
            said = [i for i in items if i.get("text") or i.get("title")]
            return {
                "id": cid,
                "title": chat.get("title", ""),
                "folder": chat.get("folder", ""),
                "busy": bool(chat.get("running")),
                "waiting": any(i.get("kind") == "approval" and i.get("state") == "waiting"
                               for i in items),
                "items": [{"kind": i.get("kind"),
                           "text": str(i.get("text") or i.get("title") or "")[:4000]}
                          for i in said[-limit:]],
            }  # fmt: skip
        goal = goals.parse(text)
        if "{{secret:" in text or "/secret " in text or (goal and goal["verify"]):
            raise ValueError("Only the user, in Codoh's window, can use a secret or a goal's "
                             "--verify command.")  # fmt: skip
        if name == "codoh_new_chat":
            return self._new_chat(args, text)
        if not cid or not text:
            raise ValueError("chat_id and text are required.")
        return m.send(cid, text, by_itself=True)

    def _new_chat(self, args: dict, text: str) -> dict:
        m, folder = self.manager, str(args.get("folder") or "").strip()
        mode = str(args.get("mode") or "ask")
        if not folder:
            raise ValueError("folder is required.")
        if mode not in MODES:
            raise ValueError(f"mode is one of: {', '.join(MODES)}.")
        account, _, model = str(args.get("model") or "").partition(":")
        ready = [g["account"] for g in m.models()["accounts"] if g["ready"]] if account else []
        if account and account not in ready:
            raise ValueError("That model isn't ready. See codoh_list_models.")
        made = m.new_chat(folder=folder, account=account, model=model, mode=mode)
        if not made.get("ok"):
            return made
        cid = made["chat"]["id"]
        if title := str(args.get("title") or "").strip():
            m.rename(cid, title)
        if args.get("copy"):
            copied = m.copies.start(cid)
            if not copied.get("ok"):
                m.delete(cid)  # never in the project itself, when a copy was asked for
                return copied
        sent = m.send(cid, text, by_itself=True) if text else {"ok": True}
        return {"ok": bool(sent.get("ok")), "chat_id": cid, **(
            {"error": sent["error"]} if sent.get("error") else {})}  # fmt: skip

    @staticmethod
    def _ok(req_id, result: dict) -> dict:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    @staticmethod
    def _err(req_id, code: int, message: str) -> dict:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}
