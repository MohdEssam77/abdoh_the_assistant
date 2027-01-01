"""Unified MCP (Model Context Protocol) server manager & Codoh's own JSON-RPC 2.0 MCP server.

1. **MCP Manager**: reads, adds, toggles, and removes MCP server entries across project-level
   ``.mcp.json`` and user-level agent configs (Claude Code ``~/.claude.json``, OpenCode
   ``~/.config/opencode/opencode.json``, Antigravity ``~/.gemini/antigravity/mcp_config.json``,
   Codex ``~/.codex/config.toml``).
2. **Codoh MCP Server** (``POST /mcp`` & ``codoh mcp-stdio``): exposes Codoh's projects, chats,
   and git status as standard MCP tools so external agents/IDEs can drive Codoh programmatically.
"""

from __future__ import annotations

import json
import logging
import re
import tomllib
from pathlib import Path

from abdoh_core.files import read_text, write_atomic
from codoh import __version__

log = logging.getLogger(__name__)

PROTOCOL_VERSION = "2024-11-05"
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


def _config_targets(folder: str | Path = "", home: Path | None = None) -> list[dict]:
    root = Path(home) if home is not None else Path.home()
    targets: list[dict] = []
    if folder and Path(str(folder)).is_dir():
        targets.append(
            {
                "scope": "project",
                "agent": "shared",
                "label": "Project (.mcp.json)",
                "path": Path(str(folder)) / ".mcp.json",
                "format": "json_mcp",
            }
        )
    targets.extend(
        [
            {
                "scope": "claude",
                "agent": "claude",
                "label": "Claude Code (~/.claude.json)",
                "path": root / ".claude.json",
                "format": "json_mcp",
            },
            {
                "scope": "antigravity",
                "agent": "antigravity",
                "label": "Antigravity (mcp_config.json)",
                "path": root / ".gemini" / "antigravity" / "mcp_config.json",
                "format": "json_mcp",
            },
            {
                "scope": "opencode",
                "agent": "opencode",
                "label": "OpenCode (opencode.json)",
                "path": root / ".config" / "opencode" / "opencode.json",
                "format": "json_opencode",
            },
            {
                "scope": "codex",
                "agent": "codex",
                "label": "Codex (~/.codex/config.toml)",
                "path": root / ".codex" / "config.toml",
                "format": "toml_codex",
            },
        ]
    )
    return targets


def _read_json(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        data = json.loads(read_text(path))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _normalize_server(name: str, raw: dict, target: dict) -> dict:
    cmd = str(raw.get("command") or "")
    url = str(raw.get("url") or "")
    args = raw.get("args") if isinstance(raw.get("args"), list) else []
    if not cmd and isinstance(raw.get("command"), list) and raw["command"]:
        cmd = str(raw["command"][0])
        args = [str(x) for x in raw["command"][1:]]
    enabled = not bool(raw.get("disabled")) if "disabled" in raw else bool(raw.get("enabled", True))
    transport = "http" if url and not cmd else "stdio"
    return {
        "name": name,
        "scope": target["scope"],
        "agent": target["agent"],
        "source": target["label"],
        "transport": transport,
        "command": cmd,
        "args": [str(a) for a in args],
        "url": url,
        "env": {str(k): str(v) for k, v in (raw.get("env") or {}).items()}
        if isinstance(raw.get("env"), dict)
        else {},
        "enabled": enabled,
    }


def list_servers(folder: str | Path = "", *, home: Path | None = None) -> dict:
    """List all configured MCP servers across project and user agent configs."""
    servers: list[dict] = []
    scopes: list[dict] = []
    for target in _config_targets(folder, home=home):
        path = target["path"]
        scopes.append(
            {
                "scope": target["scope"],
                "label": target["label"],
                "exists": path.is_file(),
                "path": str(path),
            }
        )
        if not path.is_file():
            continue
        fmt = target["format"]
        if fmt == "json_mcp":
            raw_map = _read_json(path).get("mcpServers") or {}
        elif fmt == "json_opencode":
            raw_map = _read_json(path).get("mcp") or {}
        elif fmt == "toml_codex":
            try:
                raw_map = tomllib.loads(read_text(path)).get("mcp_servers") or {}
            except (OSError, ValueError):
                raw_map = {}
        else:
            raw_map = {}
        if isinstance(raw_map, dict):
            for name, entry in raw_map.items():
                if isinstance(entry, dict):
                    servers.append(_normalize_server(str(name), entry, target))
    return {"ok": True, "servers": servers, "scopes": scopes}


def _find_target(scope: str, folder: str | Path = "", *, home: Path | None = None) -> dict | None:
    for target in _config_targets(folder, home=home):
        if target["scope"] == scope:
            return target
    return None


def _upsert_toml_codex(path: Path, name: str, entry: dict | None) -> None:
    """Update or remove ``[mcp_servers.<name>]`` inside Codex's TOML config cleanly."""
    existing = read_text(path) if path.is_file() else ""
    section_re = re.compile(rf"(?ms)^\[mcp_servers\.{re.escape(name)}\]\s*\n(?:(?!^\[).*(?:\n|$))*")
    cleaned = section_re.sub("", existing).rstrip()
    if entry is not None:
        lines = [f"[mcp_servers.{name}]"]
        if entry.get("url") and not entry.get("command"):
            lines.append(f"url = {json.dumps(str(entry['url']))}")
        else:
            lines.append(f"command = {json.dumps(str(entry.get('command') or ''))}")
            args = [str(a) for a in (entry.get("args") or [])]
            lines.append(f"args = {json.dumps(args)}")
        if not entry.get("enabled", True):
            lines.append("enabled = false")
        block = "\n".join(lines)
        cleaned = (cleaned + "\n\n" + block) if cleaned else block
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(path, (cleaned + "\n") if cleaned else "")


def save_server(
    folder: str | Path,
    server: dict,
    *,
    home: Path | None = None,
) -> dict:
    """Add or update an MCP server in the chosen scope (default: ``project`` or ``claude``)."""
    if not isinstance(server, dict):
        return {"ok": False, "error": "Invalid MCP server payload."}
    name = str(server.get("name") or "").strip()
    if not _NAME_RE.match(name):
        return {
            "ok": False,
            "error": "Name must start with a letter or digit (letters, digits, _, -, .).",
        }
    command = str(server.get("command") or "").strip()
    url = str(server.get("url") or "").strip()
    if not command and not url:
        return {"ok": False, "error": "Provide either a command (stdio) or a URL (HTTP)."}
    args_raw = server.get("args") or []
    if isinstance(args_raw, str):
        args = [a for a in args_raw.split() if a]
    else:
        args = [str(a) for a in args_raw if str(a).strip()]
    env = server.get("env") if isinstance(server.get("env"), dict) else {}
    enabled = bool(server.get("enabled", True))
    scope = str(server.get("scope") or ("project" if folder else "claude")).strip()
    target = _find_target(scope, folder, home=home)
    if target is None:
        return {"ok": False, "error": f"Unknown MCP scope: {scope}"}

    path = target["path"]
    fmt = target["format"]
    if fmt == "toml_codex":
        _upsert_toml_codex(
            path,
            name,
            {"command": command, "args": args, "url": url, "enabled": enabled},
        )
    else:
        data = _read_json(path)
        key = "mcp" if fmt == "json_opencode" else "mcpServers"
        bucket = data.get(key) if isinstance(data.get(key), dict) else {}
        entry: dict = {}
        if url and not command:
            entry["url"] = url
            if fmt == "json_opencode":
                entry["type"] = "remote"
        else:
            if fmt == "json_opencode":
                entry["type"] = "local"
                entry["command"] = [command, *args]
            else:
                entry["command"] = command
                entry["args"] = args
        if env:
            entry["env"] = {str(k): str(v) for k, v in env.items()}
        if not enabled:
            entry["disabled" if fmt == "json_mcp" else "enabled"] = (
                True if fmt == "json_mcp" else False
            )
        bucket[name] = entry
        data[key] = bucket
        path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(path, json.dumps(data, indent=2) + "\n")
    return {"ok": True, "server": name, "scope": scope, "servers": list_servers(folder, home=home)}


def toggle_server(
    folder: str | Path,
    name: str,
    enabled: bool,
    scope: str = "project",
    *,
    home: Path | None = None,
) -> dict:
    """Enable or disable an existing MCP server without losing its configuration."""
    current = list_servers(folder, home=home)["servers"]
    match = next((s for s in current if s["name"] == name and s["scope"] == scope), None)
    if match is None:
        return {"ok": False, "error": f"MCP server '{name}' not found in {scope}."}
    match["enabled"] = bool(enabled)
    return save_server(folder, match, home=home)


def delete_server(
    folder: str | Path,
    name: str,
    scope: str = "project",
    *,
    home: Path | None = None,
) -> dict:
    """Delete an MCP server entry from the chosen scope."""
    target = _find_target(scope, folder, home=home)
    if target is None:
        return {"ok": False, "error": f"Unknown MCP scope: {scope}"}
    path = target["path"]
    if not path.is_file():
        return {"ok": False, "error": f"MCP server '{name}' not found."}
    fmt = target["format"]
    if fmt == "toml_codex":
        _upsert_toml_codex(path, name, None)
    else:
        data = _read_json(path)
        key = "mcp" if fmt == "json_opencode" else "mcpServers"
        bucket = data.get(key) if isinstance(data.get(key), dict) else {}
        if name not in bucket:
            return {"ok": False, "error": f"MCP server '{name}' not found."}
        bucket.pop(name, None)
        data[key] = bucket
        write_atomic(path, json.dumps(data, indent=2) + "\n")
    return {"ok": True, "removed": name, "servers": list_servers(folder, home=home)}


# ---------- Codoh as a JSON-RPC 2.0 MCP Server (/mcp & codoh mcp-stdio) ----------

TOOLS = [
    {
        "name": "codoh_list_projects",
        "description": "List recent project folders registered in Codoh.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "codoh_list_chats",
        "description": "List Codoh coding chats (optionally filtered by folder).",
        "inputSchema": {
            "type": "object",
            "properties": {"folder": {"type": "string"}},
            "additionalProperties": False,
        },
    },
    {
        "name": "codoh_read_chat",
        "description": "Read recent messages and status from a Codoh chat.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "chat_id": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            },
            "required": ["chat_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "codoh_new_chat",
        "description": "Create a new Codoh chat in a project folder (optionally in a worktree).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "folder": {"type": "string"},
                "title": {"type": "string"},
                "mode": {"type": "string", "enum": ["ask", "auto_edit", "plan", "full"]},
            },
            "required": ["folder"],
            "additionalProperties": False,
        },
    },
    {
        "name": "codoh_send_message",
        "description": "Send a coding prompt to an existing Codoh chat.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "chat_id": {"type": "string"},
                "text": {"type": "string"},
            },
            "required": ["chat_id", "text"],
            "additionalProperties": False,
        },
    },
]


class CodohMcpServer:
    """Minimal, zero-dependency JSON-RPC 2.0 MCP server wrapping a ``CodohManager``."""

    def __init__(self, manager) -> None:
        self.manager = manager

    def handle(self, payload: dict) -> dict:
        if not isinstance(payload, dict):
            return self._err(None, -32600, "Invalid Request")
        req_id = payload.get("id")
        method = str(payload.get("method") or "")
        params = payload.get("params") if isinstance(payload.get("params"), dict) else {}

        if method == "initialize":
            return self._ok(
                req_id,
                {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "codoh", "version": __version__},
                },
            )
        if method in ("notifications/initialized", "ping"):
            return self._ok(req_id, {})
        if method == "tools/list":
            return self._ok(req_id, {"tools": TOOLS})
        if method == "tools/call":
            return self._call_tool(req_id, params)
        return self._err(req_id, -32601, f"Method not found: {method}")

    def _call_tool(self, req_id, params: dict) -> dict:
        name = str(params.get("name") or "")
        args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        try:
            result = self._dispatch(name, args)
        except Exception as exc:
            return self._ok(
                req_id,
                {"content": [{"type": "text", "text": f"Error: {exc}"}], "isError": True},
            )
        return self._ok(
            req_id,
            {"content": [{"type": "text", "text": json.dumps(result, indent=2)}], "isError": False},
        )

    def _dispatch(self, name: str, args: dict):
        if name == "codoh_list_projects":
            state = self.manager.state()
            return {"folders": state.get("folders") or []}
        if name == "codoh_list_chats":
            state = self.manager.state()
            chats = state.get("chats") or []
            folder = str(args.get("folder") or "").strip().lower()
            if folder:
                chats = [c for c in chats if str(c.get("folder") or "").lower() == folder]
            return {"chats": chats[:40]}
        if name == "codoh_read_chat":
            cid = str(args.get("chat_id") or "").strip()
            limit = max(1, min(50, int(args.get("limit") or 15)))
            snap = self.manager.chat(cid)
            if not snap or not snap.get("ok"):
                raise ValueError(f"Chat '{cid}' not found.")
            items = (snap.get("items") or [])[-limit:]
            return {
                "id": cid,
                "title": snap.get("title", ""),
                "folder": snap.get("folder", ""),
                "busy": bool(snap.get("busy")),
                "items": [
                    {"kind": i.get("kind"), "text": str(i.get("text") or "")[:1200]} for i in items
                ],
            }
        if name == "codoh_new_chat":
            folder = str(args.get("folder") or "").strip()
            if not folder:
                raise ValueError("folder is required.")
            res = self.manager.new_chat(
                folder=folder,
                mode=str(args.get("mode") or ""),
            )
            title = str(args.get("title") or "").strip()
            if title and res.get("ok") and res.get("chat", {}).get("id"):
                self.manager.rename(res["chat"]["id"], title)
            return res
        if name == "codoh_send_message":
            cid = str(args.get("chat_id") or "").strip()
            text = str(args.get("text") or "").strip()
            if not cid or not text:
                raise ValueError("chat_id and text are required.")
            return self.manager.send(cid, text)
        raise ValueError(f"Unknown tool: {name}")

    @staticmethod
    def _ok(req_id, result: dict) -> dict:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    @staticmethod
    def _err(req_id, code: int, message: str) -> dict:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}
