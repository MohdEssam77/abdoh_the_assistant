"""Signing in to a remote MCP server: MCP's OAuth (story 295).

When a server answers 401, its WWW-Authenticate header (or its
/.well-known/oauth-protected-resource) says which authorization server it uses. That server's
metadata gives its sign-in and token addresses and where an app registers itself: Abdoh
registers for each sign-in (dynamic client registration, with this sign-in's 127.0.0.1 address),
opens the sign-in page in the user's browser with PKCE and a state, and takes the code back on
127.0.0.1, like Abdoh's Google sign-in. The tokens are refreshed before they expire.

Nothing here is logged with a code or a token in it.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import logging
import re
import secrets
import threading
import time
import webbrowser
from contextlib import contextmanager
from urllib.parse import parse_qs, urlencode, urlparse

from abdoh_core.signin import callback_server

log = logging.getLogger(__name__)

SIGN_IN_SECONDS = 300.0
REFRESH_EARLY = 120.0  # a token is refreshed this long before it expires
TIMEOUT = 20.0


class McpAuthError(Exception):
    """Signing in didn't work; the message is for people. `later`: the sign-in is still good,
    its server only didn't answer now (no internet, a fault of its own)."""

    def __init__(self, message: str, later: bool = False):
        super().__init__(message)
        self.later = later


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


HOME_NAMES = (".localhost", ".local", ".lan", ".home.arpa", ".internal")  # names at home
TAILSCALE = ipaddress.ip_network("100.64.0.0/10")  # your own computers over Tailscale


def _is_local_host(host: str) -> bool:
    h = (host or "").strip().lower().rstrip(".")
    if h == "localhost" or h.endswith(HOME_NAMES):
        return True
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        return bool(h) and "." not in h  # a computer's own name ("nas"): never on the internet
    if ip.version == 4 and ip in TAILSCALE:
        return True
    return ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_reserved


def _safe_url(raw: str, *, allow_local: bool = False) -> str:
    """Validate an OAuth endpoint URL: only https:// (or http:// on localhost when the MCP
    server itself is local), never file:///UNC/javascript:, no credentials, no SSRF."""
    url = str(raw or "").strip()
    if not url or any(ord(c) < 32 for c in url):
        raise McpAuthError("That sign-in address isn't valid.")
    parsed = urlparse(url)
    host = (parsed.hostname or "").strip().lower()
    if not host or parsed.username or parsed.password:
        raise McpAuthError("That sign-in address isn't valid.")
    local = _is_local_host(host)
    if local and not allow_local:
        raise McpAuthError("Refused a local sign-in address for a remote connector.")
    if parsed.scheme == "https":
        return url
    if parsed.scheme == "http" and allow_local and local:
        return url
    raise McpAuthError("Only HTTPS sign-in addresses are allowed.")


def _http(http=None):
    if http is not None:
        return http
    import httpx

    return httpx.Client(timeout=TIMEOUT, follow_redirects=True)


@contextmanager
def _managed_http(http=None):
    if http is not None:
        yield http
        return
    client = _http(None)
    try:
        yield client
    finally:
        client.close()


def _json(http, method: str, url: str, **kw) -> dict | None:
    try:
        r = http.request(method, url, **kw)
    except Exception as e:
        log.info("MCP sign-in: couldn't reach %s: %s", url, e)
        return None
    if r.status_code >= 400:
        log.info("MCP sign-in: %s answered %s", url, r.status_code)
        return None
    try:
        found = r.json()
    except ValueError:
        return None
    return found if isinstance(found, dict) else None


def resource_metadata(www: str) -> str:
    """The resource metadata address in a WWW-Authenticate header ("" when it has none)."""
    found = re.search(r'resource_metadata="?([^",\s]+)', str(www or ""))
    return found.group(1) if found else ""


def discover(url: str, www: str = "", http=None) -> dict:
    """Where to sign in for the MCP server at `url`: {issuer, authorize, token, register,
    scopes}. Raises McpAuthError when the server doesn't say."""
    parts = urlparse(url)
    allow_local = _is_local_host(parts.hostname or "")
    _safe_url(url, allow_local=allow_local)
    origin = f"{parts.scheme}://{parts.netloc}"
    path = parts.path.rstrip("/")
    tried: list[str] = []
    rm = resource_metadata(www)
    if rm:
        try:
            tried.append(_safe_url(rm, allow_local=allow_local))
        except McpAuthError:
            log.warning("MCP sign-in: ignored unsafe resource_metadata URL")
    tried += [f"{origin}/.well-known/oauth-protected-resource{path}",
              f"{origin}/.well-known/oauth-protected-resource"]  # fmt: skip
    with _managed_http(http) as client:
        resource = None
        for address in tried:
            resource = _json(client, "GET", address)
            if resource:
                break
        issuers = (resource or {}).get("authorization_servers") or [origin]
        issuer = _safe_url(str(issuers[0]).rstrip("/"), allow_local=allow_local)
        ip = urlparse(issuer)
        ipath = ip.path.rstrip("/")
        base = f"{ip.scheme}://{ip.netloc}"
        meta = None
        for address in (f"{base}/.well-known/oauth-authorization-server{ipath}",
                        f"{base}/.well-known/openid-configuration{ipath}",
                        f"{issuer}/.well-known/openid-configuration"):  # fmt: skip
            meta = _json(client, "GET", address)
            if meta and meta.get("authorization_endpoint") and meta.get("token_endpoint"):
                break
            meta = None
    if not meta:
        raise McpAuthError("This connector doesn't say how to sign in to it.")
    authorize = _safe_url(str(meta["authorization_endpoint"]), allow_local=allow_local)
    token = _safe_url(str(meta["token_endpoint"]), allow_local=allow_local)
    reg_raw = str(meta.get("registration_endpoint") or "").strip()
    register = _safe_url(reg_raw, allow_local=allow_local) if reg_raw else ""
    scopes = (resource or {}).get("scopes_supported") or meta.get("scopes_supported") or []
    return {
        "issuer": issuer,
        "authorize": authorize,
        "token": token,
        "register": register,
        "scopes": [str(s) for s in scopes if isinstance(s, str)],
        "resource": str((resource or {}).get("resource") or url),
    }


def _tokens(answer: dict, now: float, old: dict | None = None) -> dict:
    old = old or {}
    return {
        "access_token": str(answer["access_token"]),
        "refresh_token": str(answer.get("refresh_token") or old.get("refresh_token") or ""),
        # 0: the server didn't say (the token works until it answers 401)
        "expires_at": now + float(answer["expires_in"]) if answer.get("expires_in") else 0.0,
        "token_type": str(answer.get("token_type") or "Bearer"),
    }


class SignIn:
    """One "Connect" with OAuth: the server's page in the browser, back to 127.0.0.1. `state`
    is "waiting", "done" or "failed" (`error` says why); `on_done(record)` gets what to keep:
    the tokens and how to refresh them."""

    def __init__(self, url: str, name: str, on_done, *, www: str = "", http=None,
                 open_browser=webbrowser.open, clock=time.time):  # fmt: skip
        self.url = url
        self.name = name
        self.on_done = on_done
        self.www = www
        self._owns_http = http is None
        self._http = _http(http)
        self._open = open_browser
        self._clock = clock
        self.state = "waiting"
        self.error = ""
        self.page = ""  # the sign-in page's address
        self.redirect_uri = ""
        self._state = secrets.token_urlsafe(32)
        self._verifier = secrets.token_urlsafe(64)
        self._server = None
        self._found: dict = {}
        self._client_id = ""
        self._lock = threading.Lock()

    def start(self) -> str:
        """Find where to sign in, register Abdoh there, open the page. Raises McpAuthError."""
        self._found = discover(self.url, self.www, self._http)
        self._server = callback_server(self.callback)
        port = self._server.server_address[1]
        self.redirect_uri = f"http://127.0.0.1:{port}/callback"
        try:
            self._client_id = self._register()
        except Exception:
            self.stop()
            raise
        challenge = _b64url(hashlib.sha256(self._verifier.encode("ascii")).digest())
        params = {"response_type": "code", "client_id": self._client_id,
                  "redirect_uri": self.redirect_uri, "state": self._state,
                  "code_challenge": challenge, "code_challenge_method": "S256",
                  "resource": self._found["resource"]}  # fmt: skip
        if self._found["scopes"]:
            params["scope"] = " ".join(self._found["scopes"])
        joiner = "&" if "?" in self._found["authorize"] else "?"
        self.page = f"{self._found['authorize']}{joiner}{urlencode(params)}"
        threading.Thread(target=self._server.serve_forever, name="abdoh-mcp-sign-in",
                         daemon=True).start()  # fmt: skip
        timer = threading.Timer(SIGN_IN_SECONDS, self._give_up)
        timer.daemon = True
        timer.start()
        try:
            self._open(self.page)
        except Exception:
            log.info("Couldn't open the browser for %s's sign-in", self.name, exc_info=True)
        log.info("Signing in to %s in the browser (back to port %d)", self.name, port)
        return self.page

    def _register(self) -> str:
        """Abdoh as an app of the sign-in server, for this sign-in's address."""
        if not self._found["register"]:
            raise McpAuthError(f"{self.name} doesn't let apps like Abdoh sign in by themselves. "
                               "Use a token instead, if it has one.")  # fmt: skip
        answer = _json(self._http, "POST", self._found["register"], json={
            "client_name": "Abdoh", "redirect_uris": [self.redirect_uri],
            "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
            "token_endpoint_auth_method": "none",
        })  # fmt: skip
        if not answer or not answer.get("client_id"):
            raise McpAuthError(f"{self.name} didn't let Abdoh register to sign in. Try again.")
        return str(answer["client_id"])

    def _give_up(self) -> None:
        with self._lock:
            if self.state == "waiting":
                self.state, self.error = "failed", "The sign-in took too long. Try again."
        self.stop()

    def stop(self) -> None:
        server, self._server = self._server, None
        if server is not None:
            threading.Thread(target=lambda: (server.shutdown(), server.server_close()),
                             daemon=True).start()  # fmt: skip
        if self._owns_http and self._http is not None:
            client, self._http = self._http, None
            try:
                client.close()
            except Exception:
                pass

    def callback(self, path: str) -> tuple[int, str]:
        url = urlparse(path)
        if url.path != "/callback":
            return 404, "Not found."
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        if not hmac.compare_digest(query.get("state", ""), self._state):
            return 400, "This sign-in is out of date. Start again from Abdoh's Connectors."
        try:
            with self._lock:
                if self.state != "waiting":
                    return 400, "This sign-in is over. Start again from Abdoh's Connectors."
                try:
                    self._finish(query)
                    self.state = "done"
                except McpAuthError as e:
                    self.state, self.error = "failed", str(e)
        finally:
            self.stop()
        if self.state == "done":
            return 200, f"Abdoh is connected to {self.name}. You can close this tab."
        return 400, f"{self.error} You can close this tab."

    def _finish(self, query: dict) -> None:
        if query.get("error") == "access_denied":
            raise McpAuthError(f"You didn't allow Abdoh to use {self.name}.")
        if query.get("error") or not query.get("code"):
            raise McpAuthError(f"The sign-in to {self.name} didn't work. Try again.")
        answer = _json(self._http, "POST", self._found["token"], data={
            "grant_type": "authorization_code", "code": query["code"],
            "redirect_uri": self.redirect_uri, "client_id": self._client_id,
            "code_verifier": self._verifier, "resource": self._found["resource"],
        })  # fmt: skip
        if not answer or not answer.get("access_token"):
            raise McpAuthError(f"{self.name} didn't accept the sign-in. Try again.")
        record = {**_tokens(answer, self._clock()), "client_id": self._client_id,
                  "token_url": self._found["token"],
                  "resource": self._found["resource"]}  # fmt: skip
        self.on_done(record)
        log.info("Signed in to %s", self.name)


def fresh(record: dict, save, http=None, now=time.time, force: bool = False) -> str:
    """The access token, refreshed first when it's about to expire, or when `force` (the server
    just refused it); `save(record)` keeps the new one. Raises McpAuthError when it can't be
    refreshed: sign in again, or `later`."""
    if not record or not record.get("access_token"):
        raise McpAuthError("Sign in again.")
    expires = float(record.get("expires_at") or 0)
    if not force and (not expires or expires - now() > REFRESH_EARLY):
        return str(record["access_token"])
    if not record.get("refresh_token") or not record.get("token_url"):
        if not force and expires > now():
            return str(record["access_token"])
        raise McpAuthError("Sign in again.")
    resource = str(record.get("resource") or "").strip()
    allow_local = (
        _is_local_host(urlparse(resource).hostname or "")
        if resource
        else _is_local_host(urlparse(str(record["token_url"])).hostname or "")
    )
    token_url = _safe_url(str(record["token_url"]), allow_local=allow_local)
    form = {"grant_type": "refresh_token", "refresh_token": record["refresh_token"],
            "client_id": record.get("client_id", ""),
            "resource": record.get("resource", "")}  # fmt: skip
    try:
        with _managed_http(http) as client:
            r = client.request("POST", token_url, data=form)
        busy = r.status_code >= 500 or r.status_code in (408, 429)
        answer = None if busy else r.json()
    except Exception as e:  # no internet, or a hotel's page that isn't an answer
        log.info("MCP sign-in: couldn't refresh at %s: %s", token_url, e)
        answer = None
    if not isinstance(answer, dict):
        raise McpAuthError("Its sign-in server doesn't answer now.", later=True)
    if not answer.get("access_token"):
        log.info("MCP sign-in: %s refused to refresh: %s", record["token_url"], answer.get("error"))
        raise McpAuthError("Sign in again.")
    record.update(_tokens(answer, now(), record))
    save(record)
    return str(record["access_token"])
