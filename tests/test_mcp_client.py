"""The MCP client and its sign-in, against a fake MCP server on 127.0.0.1 (story 295)."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from abdoh_core.mcp import auth
from abdoh_core.mcp.client import McpClient, McpError, result_text
from abdoh_core.mcp.vault import Vault

WELL_KNOWN = ".well-known/oauth-protected-resource"
TOOLS = [
    {"name": "list_commits", "description": "A repo's latest commits",
     "inputSchema": {"type": "object"}, "annotations": {"readOnlyHint": True}},
    {"name": "create_page", "description": "A new page", "inputSchema": {"type": "object"}},
    {"name": "search", "description": "Find pages", "annotations": {"readOnlyHint": True}},
]  # fmt: skip


class Fake:
    """A remote MCP server (and its sign-in server): JSON or server-sent events, a session,
    two pages of tools, and a token it wants when `token` is set."""

    def __init__(self, sse=False, token=""):
        self.sse = sse
        self.token = token
        self.sessions = set()
        self.seen = []  # (method, headers)
        self.called = []  # (tool, arguments)
        self.codes = {}  # code → the verifier it wants
        self.challenges = {}  # code → the PKCE challenge it was given (S256)
        self.expires = 1  # seconds the first token lasts
        self.answers = {}  # tool → what it answers (else "ran <tool> <arguments>")
        self.registered = []
        self.refreshed = 0
        self.refresh_answer = None  # (status, body): what a refresh gets instead of a token
        self.slow = 0.0  # seconds a refresh takes
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, status, body=b"", kind="application/json", headers=None):
                self.send_response(status)
                self.send_header("Content-Type", kind)
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):  # noqa: N802
                base = f"http://127.0.0.1:{fake.port}"
                if self.path.startswith("/.well-known/oauth-protected-resource"):
                    return self._send(200, json.dumps({"resource": f"{base}/mcp",
                                      "authorization_servers": [base]}).encode())  # fmt: skip
                if self.path == "/.well-known/oauth-authorization-server":
                    return self._send(200, json.dumps({
                        "authorization_endpoint": f"{base}/authorize",
                        "token_endpoint": f"{base}/token",
                        "registration_endpoint": f"{base}/register",
                        "scopes_supported": ["read"]}).encode())  # fmt: skip
                return self._send(404)

            def do_POST(self):  # noqa: N802
                size = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(size)
                if self.path == "/register":
                    data = json.loads(body)
                    fake.registered.append(data)
                    return self._send(201, json.dumps({"client_id": "abdoh-1"}).encode())
                if self.path == "/token":
                    form = {k: v[0] for k, v in parse_qs(body.decode()).items()}
                    if form["grant_type"] == "authorization_code":
                        verifier = form["code_verifier"]
                        ok = fake.codes.get(form["code"]) == verifier or (
                            fake.challenges.get(form["code"]) == auth._b64url(
                                hashlib.sha256(verifier.encode()).digest()))  # fmt: skip
                        if not ok:
                            return self._send(400, b'{"error":"invalid_grant"}')
                        tokens = {"access_token": "tok-1", "refresh_token": "ref-1",
                                  "expires_in": fake.expires}  # fmt: skip
                        return self._send(200, json.dumps(tokens).encode())
                    fake.refreshed += 1
                    time.sleep(fake.slow)
                    if fake.refresh_answer:
                        return self._send(*fake.refresh_answer)
                    return self._send(200, json.dumps({"access_token": "tok-2",
                                                       "expires_in": 3600}).encode())  # fmt: skip
                message = json.loads(body)
                fake.seen.append((message.get("method"), dict(self.headers)))
                if fake.token and self.headers.get("Authorization") != f"Bearer {fake.token}":
                    base = f"http://127.0.0.1:{fake.port}"
                    return self._send(
                        401,
                        b"",
                        headers={
                            "WWW-Authenticate": (f'Bearer resource_metadata="{base}/{WELL_KNOWN}"')
                        },
                    )
                method = message.get("method")
                if method == "initialize":
                    sid = f"s{len(fake.sessions) + 1}"
                    fake.sessions.add(sid)
                    hello = {"protocolVersion": "2025-06-18", "serverInfo": {"name": "fake"}}
                    return self._reply(message, hello, {"Mcp-Session-Id": sid})
                if self.headers.get("Mcp-Session-Id") not in fake.sessions:
                    return self._send(404)
                if "id" not in message:
                    return self._send(202)
                if method == "tools/list":
                    cursor = (message.get("params") or {}).get("cursor")
                    page = (
                        {"tools": TOOLS[2:]} if cursor else {"tools": TOOLS[:2], "nextCursor": "p2"}
                    )
                    return self._reply(message, page)
                if method == "tools/call":
                    params = message["params"]
                    fake.called.append((params["name"], params.get("arguments")))
                    if params["name"] == "fail":
                        return self._reply(message, {"isError": True, "content": [
                            {"type": "text", "text": "Not found"}]})  # fmt: skip
                    if params["name"] in fake.answers:
                        text = fake.answers[params["name"]]
                        return self._reply(message, {"content": [{"type": "text", "text": text}]})
                    args = json.dumps(params["arguments"])
                    return self._reply(message, {"content": [
                        {"type": "text", "text": f"ran {params['name']} {args}"},
                        {"type": "image", "data": "", "mimeType": "image/png"}]})  # fmt: skip
                nope = {"code": -32601, "message": "No such method"}
                answer = {"jsonrpc": "2.0", "id": message["id"], "error": nope}
                return self._send(200, json.dumps(answer).encode())

            def _reply(self, message, result, headers=None):
                answer = json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": result})
                if fake.sse:
                    note = json.dumps({"jsonrpc": "2.0", "method": "notifications/progress"})
                    body = f": hi\n\nevent: message\ndata: {note}\n\ndata: {answer}\n\n".encode()
                    return self._send(200, body, "text/event-stream", headers)
                return self._send(200, answer.encode(), "application/json", headers)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}/mcp"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def fake():
    made = []

    def make(**kw):
        made.append(Fake(**kw))
        return made[-1]

    yield make
    for f in made:
        f.close()


@pytest.mark.parametrize("sse", [False, True])
def test_tools_and_a_call_in_one_session(fake, sse):
    server = fake(sse=sse)
    client = McpClient(server.url, name="Fake", headers={"X-MCP-Readonly": "true"})
    tools = client.tools()
    assert [t["name"] for t in tools] == ["list_commits", "create_page", "search"]  # two pages
    assert [t["read_only"] for t in tools] == [True, False, True]
    assert tools[1]["destructive"] and not tools[0]["destructive"]
    done = client.call("list_commits", {"repo": "app"})
    assert done == {"text": 'ran list_commits {"repo": "app"}\n[image]', "error": False}
    assert client.call("fail")["error"]
    assert len(server.sessions) == 1  # one handshake
    methods = [m for m, _ in server.seen]
    assert methods[:2] == ["initialize", "notifications/initialized"]
    later = server.seen[-1][1]
    assert later["Mcp-Session-Id"] == "s1" and later["MCP-Protocol-Version"] == "2025-06-18"
    assert later["X-MCP-Readonly"] == "true"
    client.close()


def test_a_forgotten_session_starts_again_once(fake):
    server = fake()
    client = McpClient(server.url, name="Fake")
    client.tools()
    server.sessions.clear()  # the server restarted
    assert client.call("search", {})["text"].startswith("ran search")
    assert client.session_id == "s1"  # its new session (the count started again)
    client.close()


def test_errors_are_for_people(fake):
    server = fake(token="secret")
    client = McpClient(server.url, name="Notion")
    with pytest.raises(McpError) as e:
        client.tools()
    assert e.value.auth and "sign in again" in str(e.value)
    assert "resource_metadata" in e.value.www
    nowhere = McpClient("http://127.0.0.1:9/mcp", name="GitHub", seconds=2)
    with pytest.raises(McpError, match="couldn't reach GitHub"):
        nowhere.tools()


def test_a_token_is_sent_by_the_auth_function(fake):
    server = fake(token="secret")
    client = McpClient(server.url, name="GitHub", auth=lambda: "Bearer secret")
    assert client.tools()
    client.close()


def test_result_text_uses_structured_content_without_text():
    assert result_text({"content": [], "structuredContent": {"a": 1}}) == '{"a": 1}'
    assert result_text({"content": [{"type": "resource", "resource": {"uri": "x://1"}}]}) == "x://1"


def test_oauth_sign_in_register_pkce_and_refresh(fake):
    server = fake(token="tok-1")
    www = McpClient(server.url, name="Notion")
    with pytest.raises(McpError) as e:
        www.tools()
    kept = {}

    def browser(page):
        """The user signs in: the server sends the browser back with a code."""
        q = {k: v[0] for k, v in parse_qs(urlparse(page).query).items()}
        assert q["code_challenge_method"] == "S256" and q["scope"] == "read"
        assert q["resource"] == server.url
        verifier = sign_in._verifier  # what the server keeps for the code
        server.codes["c-1"] = verifier
        threading.Thread(
            target=lambda: httpx.get(f"{q['redirect_uri']}?code=c-1&state={q['state']}"),
            daemon=True,
        ).start()

    sign_in = auth.SignIn(server.url, "Notion", kept.update, www=e.value.www,
                          open_browser=browser)  # fmt: skip
    sign_in.start()
    for _ in range(100):
        if sign_in.state != "waiting":
            break
        time.sleep(0.05)
    assert sign_in.state == "done", sign_in.error
    assert server.registered[0]["redirect_uris"][0].startswith("http://127.0.0.1:")
    assert kept["access_token"] == "tok-1" and kept["refresh_token"] == "ref-1"
    # the token expires in a second: it's refreshed before it's used, and kept
    saved = []
    assert auth.fresh(kept, saved.append) == "tok-2" and server.refreshed == 1
    assert saved and saved[0]["access_token"] == "tok-2" and saved[0]["refresh_token"] == "ref-1"


@pytest.mark.parametrize(("answer", "later"), [
    ((400, b'{"error":"invalid_grant"}'), False),  # the sign-in itself is over
    ((503, b'{"error":"down"}'), True),
    ((429, b""), True),
    ((200, b"<html>Welcome to the hotel's wifi</html>"), True),
    (None, True),  # no internet
])  # fmt: skip
def test_a_sign_in_is_only_over_when_its_server_says_so(fake, answer, later):
    server = fake()
    url = f"http://127.0.0.1:{server.port}/token" if answer else "http://127.0.0.1:9/token"
    server.refresh_answer = answer
    record = {"access_token": "a", "refresh_token": "r", "expires_at": 1.0, "token_url": url}
    with pytest.raises(auth.McpAuthError) as e:
        auth.fresh(record, lambda r: None)
    assert e.value.later is later and record["refresh_token"] == "r"


def test_a_wrong_state_is_refused():
    sign_in = auth.SignIn("http://127.0.0.1:9/mcp", "Notion", lambda r: None)
    status, words = sign_in.callback("/callback?code=x&state=nope")
    assert status == 400 and "out of date" in words
    assert sign_in.callback("/elsewhere")[0] == 404


def test_the_vault_keeps_secrets_encrypted(tmp_path):
    vault = Vault(tmp_path, protect=lambda b: b[::-1], unprotect=lambda b: b[::-1])
    vault.put("github", {"token": "ghp_x"})
    raw = (tmp_path / "github.bin").read_bytes()
    assert b"ghp_x" not in raw and vault.get("github") == {"token": "ghp_x"}
    vault.drop("github")
    assert vault.get("github") == {}
    with pytest.raises(ValueError):
        vault.put("../evil", {})


def test_a_token_without_an_expiry_works_until_refused():
    record = {"access_token": "a", "expires_at": 0.0}
    assert auth.fresh(record, lambda r: None) == "a"
    with pytest.raises(auth.McpAuthError):
        auth.fresh(record, lambda r: None, force=True)  # refused, and no way to refresh it
