"""A client for one remote MCP server, over Streamable HTTP (story 295).

Each request is a JSON-RPC message POSTed to the server's URL; the answer comes back as JSON or
as a stream of server-sent events (the one with the request's id is the answer). The server's
`Mcp-Session-Id` is sent back with every later request; when the server forgets the session
(404), the client starts a new one and asks again, once.

A tool's answer is made plain text for the AI: its text, "[image]" for a picture, and its
structured content as JSON when there's no text.
"""

from __future__ import annotations

import itertools
import json
import logging
import threading

log = logging.getLogger(__name__)

PROTOCOL = "2025-06-18"  # the MCP version Abdoh speaks (the server may answer an older one)
CONNECT_SECONDS = 10.0
CALL_SECONDS = 30.0
RESULT_CHARS = 60_000  # a tool's answer, at most (the AI gets less: abdoh/connectors.py)


class McpError(Exception):
    """A connector didn't work; the message is for people. `auth`: it needs signing in (again);
    `www`: the server's WWW-Authenticate header, which says where to sign in."""

    def __init__(self, message: str, *, auth: bool = False, status: int = 0, www: str = "",
                 used: str = ""):  # fmt: skip
        super().__init__(message)
        self.auth = auth
        self.used = used  # the "Authorization" it refused
        self.status = status
        self.www = www


class _Expired(Exception):
    """The server forgot the session: start a new one."""


def _events(lines):
    """The data of each server-sent event in `lines` (one event's data lines joined)."""
    data: list[str] = []
    for line in lines:
        if line == "":
            if data:
                yield "\n".join(data)
                data = []
            continue
        if line.startswith(":"):
            continue
        field, _, value = line.partition(":")
        if field == "data":
            data.append(value[1:] if value.startswith(" ") else value)
    if data:
        yield "\n".join(data)


def result_text(result: dict) -> str:
    """A tool's answer as plain text for the AI."""
    parts = []
    for item in result.get("content") or []:
        if not isinstance(item, dict):
            continue
        kind = item.get("type")
        if kind == "text":
            parts.append(str(item.get("text") or ""))
        elif kind == "image":
            parts.append("[image]")
        elif kind == "resource":
            res = item.get("resource") or {}
            parts.append(str(res.get("text") or res.get("uri") or "[resource]"))
        elif kind == "resource_link":
            parts.append(f"{item.get('name') or ''} {item.get('uri') or ''}".strip())
    text = "\n".join(p for p in parts if p).strip()
    if not text and result.get("structuredContent") is not None:
        text = json.dumps(result["structuredContent"], ensure_ascii=False)
    return text[:RESULT_CHARS]


class McpClient:
    """One remote MCP server. `headers`: sent with every request (a token, GitHub's
    read-only header); `auth`: a function giving the current "Authorization" value (a fresh
    OAuth token), called for each request."""

    def __init__(self, url: str, *, name: str = "", headers: dict | None = None, auth=None,
                 http=None, seconds: float = CALL_SECONDS):  # fmt: skip
        self.url = url
        self.name = name or "The connector"
        self.headers = dict(headers or {})
        self._auth = auth
        self._http = http
        self._seconds = seconds
        self._ids = itertools.count(1)
        self._lock = threading.Lock()
        self.session_id = ""
        self.protocol = ""
        self.server: dict = {}

    # ----- the wire -----

    def _client(self):
        if self._http is None:
            import httpx

            self._http = httpx.Client(
                timeout=httpx.Timeout(self._seconds, connect=CONNECT_SECONDS),
                follow_redirects=True,
            )
        return self._http

    def _headers(self) -> dict:
        headers = {"Accept": "application/json, text/event-stream",
                   "Content-Type": "application/json", **self.headers}  # fmt: skip
        if self._auth is not None:
            value = self._auth()
            if value:
                headers["Authorization"] = value
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        if self.protocol:
            headers["MCP-Protocol-Version"] = self.protocol
        return headers

    def _post(self, message: dict) -> dict | None:
        """Send one message; its answer (None for a notification)."""
        import httpx

        want, headers = message.get("id"), self._headers()
        try:
            with self._client().stream("POST", self.url, json=message, headers=headers) as r:
                if r.status_code in (401, 403):
                    raise McpError(f"{self.name} needs you to sign in again.", auth=True,
                                   status=r.status_code, used=headers.get("Authorization", ""),
                                   www=r.headers.get("WWW-Authenticate", ""))  # fmt: skip
                if r.status_code == 404 and self.session_id:
                    raise _Expired
                if r.status_code >= 400:
                    r.read()
                    log.info("MCP %s answered %s: %s", self.url, r.status_code, r.text[:300])
                    raise McpError(f"{self.name} answered {r.status_code}.", status=r.status_code)
                sid = r.headers.get("Mcp-Session-Id")
                if sid:
                    self.session_id = sid
                if want is None:
                    return None
                kind = r.headers.get("Content-Type", "")
                if "text/event-stream" in kind:
                    for data in _events(r.iter_lines()):
                        try:
                            found = json.loads(data)
                        except ValueError:
                            continue
                        for one in found if isinstance(found, list) else [found]:
                            if isinstance(one, dict) and one.get("id") == want:
                                return one
                    raise McpError(f"{self.name} didn't answer.")
                r.read()
                try:
                    found = r.json()
                except ValueError as e:
                    raise McpError(f"{self.name}'s answer couldn't be read.") from e
                for one in found if isinstance(found, list) else [found]:
                    if isinstance(one, dict) and one.get("id") == want:
                        return one
                raise McpError(f"{self.name}'s answer couldn't be read.")
        except httpx.TimeoutException as e:
            raise McpError(f"{self.name} didn't answer in time.") from e
        except httpx.HTTPError as e:
            raise McpError(f"I couldn't reach {self.name}. Check the internet.") from e

    def _request(self, method: str, params: dict | None = None) -> dict:
        message = {"jsonrpc": "2.0", "id": next(self._ids), "method": method,
                   "params": params or {}}  # fmt: skip
        answer = self._post(message) or {}
        if "error" in answer:
            error = answer["error"] if isinstance(answer["error"], dict) else {}
            raise McpError(str(error.get("message") or f"{self.name} said no."))
        return answer.get("result") or {}

    def _notify(self, method: str, params: dict | None = None) -> None:
        message = {"jsonrpc": "2.0", "method": method}
        if params:
            message["params"] = params
        self._post(message)

    # ----- what it does -----

    def start(self) -> dict:
        """The handshake: what the server is and what it can do."""
        self.session_id, self.protocol = "", ""
        found = self._request("initialize", {
            "protocolVersion": PROTOCOL, "capabilities": {},
            "clientInfo": {"name": "Abdoh", "version": _version()},
        })  # fmt: skip
        self.protocol = str(found.get("protocolVersion") or PROTOCOL)
        self.server = found.get("serverInfo") or {}
        self._notify("notifications/initialized")
        return found

    def request(self, method: str, params: dict | None = None) -> dict:
        """A request in a session (started when needed, and again once when it expired)."""
        with self._lock:
            if not self.protocol:
                self.start()
            try:
                return self._request(method, params)
            except _Expired:
                log.info("MCP %s forgot the session: a new one", self.url)
                self.start()
                return self._request(method, params)

    def tools(self) -> list[dict]:
        """Every tool: {name, title, description, input, read_only, destructive}."""
        found, cursor = [], None
        for _ in range(20):  # pages
            page = self.request("tools/list", {"cursor": cursor} if cursor else {})
            for tool in page.get("tools") or []:
                if not isinstance(tool, dict) or not tool.get("name"):
                    continue
                notes = tool.get("annotations") or {}
                found.append({
                    "name": str(tool["name"]),
                    "title": str(tool.get("title") or notes.get("title") or ""),
                    "description": str(tool.get("description") or ""),
                    "input": tool.get("inputSchema") or {},
                    "read_only": notes.get("readOnlyHint") is True,
                    "destructive": notes.get("destructiveHint") is not False
                    and notes.get("readOnlyHint") is not True,
                })  # fmt: skip
            cursor = page.get("nextCursor")
            if not cursor:
                break
        return found

    def call(self, name: str, arguments: dict | None = None) -> dict:
        """Run a tool: {"text": its answer, "error": whether the tool said it failed}."""
        result = self.request("tools/call", {"name": name, "arguments": arguments or {}})
        return {"text": result_text(result), "error": bool(result.get("isError"))}

    def close(self) -> None:
        http, self._http = self._http, None
        if http is None:
            return
        try:
            if self.session_id:
                http.delete(self.url, headers=self._headers())
        except Exception:
            pass
        try:
            http.close()
        except Exception:
            pass


def _version() -> str:
    try:
        from abdoh_core import __version__

        return str(__version__)
    except Exception:
        return "0"
