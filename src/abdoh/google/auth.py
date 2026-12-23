"""Connect with Google (story 177): Google Calendar and Contacts for Abdoh. (Mail is IMAP with
an app password since story 183, mailbox.py: Gmail's own API needs a paid Google review.)

Like Continue with ChatGPT (claude/chatgpt.py): Google's page in the browser, which comes back
to a page Abdoh serves on 127.0.0.1, with PKCE and a state. The tokens are kept encrypted for
this Windows user (DPAPI) in <app_dir>/google/tokens.bin, refreshed when they're used, and
never logged or shown. Disconnect revokes them at Google.

The OAuth client is the owner's Desktop-app client (GUIDE.md, "Email and calendar: the one-time
Google setup"); Google says a desktop app's secret isn't a secret. Until it's filled in (or
given in ABDOH_GOOGLE_CLIENT_ID and ABDOH_GOOGLE_CLIENT_SECRET), Connect says Google isn't set
up yet.
"""

import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
import webbrowser
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

from abdoh.claude.chatgpt import _b64url, _escape, _protect, _unprotect
from abdoh.config import Config
from abdoh_core.files import read_bytes, read_text, write_atomic, write_bytes

log = logging.getLogger(__name__)

# The owner's Desktop-app OAuth client (GUIDE.md). Empty: it comes from CLIENT_FILE, kept out of
# the public repository (story 201): next to the code when run from source, and bundled into the
# built app by scripts/build_app.py.
GOOGLE_CLIENT = {"id": "", "secret": ""}
CLIENT_FILE = "google_client.json"

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
EVENTS_SCOPE = "https://www.googleapis.com/auth/calendar.events"
CALENDARS_SCOPE = "https://www.googleapis.com/auth/calendar.calendarlist.readonly"
CONTACTS_SCOPE = "https://www.googleapis.com/auth/contacts.readonly"
SCOPES = ("openid", "email", EVENTS_SCOPE, CALENDARS_SCOPE, CONTACTS_SCOPE)
FOLDER = "google"  # in the app folder: account.json (the email, no secrets), tokens.bin
SIGN_IN_SECONDS = 600.0
REFRESH_EARLY_SECONDS = 120.0
TIMEOUT_SECONDS = 30.0

NOT_SET_UP = (
    "Connecting Google isn't set up in this copy of Abdoh yet: its Google sign-in needs a "
    "one-time setup (GUIDE.md, Email and calendar)."
)
SIGNED_OUT = "Google signed Abdoh out. Connect again in Settings, Email and calendar."
NOT_CONNECTED = "Google Calendar isn't connected: connect it in Settings, Email and calendar."
UNREACHABLE = "I couldn't reach Google right now."
MISSING = "Google didn't allow everything: {what} won't work. Connect again and tick every box."


class GoogleError(RuntimeError):
    """Google couldn't be used; the message is safe to say and show."""


def client() -> dict:
    """{"id", "secret"} of Abdoh's Google client ("" when it isn't set up): from the environment,
    GOOGLE_CLIENT, or CLIENT_FILE."""
    kept = GOOGLE_CLIENT if GOOGLE_CLIENT["id"] else client_file()
    return {
        "id": os.environ.get("ABDOH_GOOGLE_CLIENT_ID") or kept["id"],
        "secret": os.environ.get("ABDOH_GOOGLE_CLIENT_SECRET") or kept["secret"],
    }


def client_file(path: Path | None = None) -> dict:
    """The client in google_client.json: the file Google lets you download for it (its
    "installed" part), or {"id", "secret"}. Empty when there's none."""
    from abdoh import config

    path = Path(path or Path(config.BUNDLE_DIR) / CLIENT_FILE)
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"id": "", "secret": ""}
    except (OSError, ValueError):
        log.warning("Couldn't read %s: download it again from Google Cloud", path.name)
        return {"id": "", "secret": ""}
    part = found.get("installed") or found.get("web") or found if isinstance(found, dict) else {}
    return {
        "id": str(part.get("client_id") or part.get("id") or "").strip(),
        "secret": str(part.get("client_secret") or part.get("secret") or "").strip(),
    }


def set_up() -> bool:
    return bool(client()["id"])


# ----- what's kept on this computer -----


class Account:
    """<app_dir>/google: account.json (the email, the scopes granted: no secrets) and
    tokens.bin (the tokens, encrypted)."""

    def __init__(self, folder: Path, protect=_protect, unprotect=_unprotect):
        self.folder = Path(folder)
        self._protect, self._unprotect = protect, unprotect

    @classmethod
    def of(cls, cfg: Config) -> "Account":
        return cls(Path(cfg.app_dir) / FOLDER)

    @property
    def _info_path(self) -> Path:
        return self.folder / "account.json"

    @property
    def _tokens_path(self) -> Path:
        return self.folder / "tokens.bin"

    def info(self) -> dict:
        try:
            return json.loads(read_text(self._info_path))
        except (OSError, ValueError):
            return {}

    def update(self, **changes) -> dict:
        info = {**self.info(), **changes}
        write_atomic(self._info_path, json.dumps(info, indent=2))
        return info

    def tokens(self) -> dict | None:
        try:
            return json.loads(self._unprotect(read_bytes(self._tokens_path)))
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            log.warning("Couldn't read the Google tokens: connect again in Settings")
            return None

    def save_tokens(self, tokens: dict) -> None:
        write_bytes(self._tokens_path, self._protect(json.dumps(tokens).encode("utf-8")))
        self.update(connected=True, scopes=tokens.get("scopes", []))

    def clear_tokens(self) -> None:
        self._tokens_path.unlink(missing_ok=True)
        if self._info_path.exists():
            self.update(connected=False, scopes=[])

    @property
    def connected(self) -> bool:
        return bool(self.info().get("connected")) and self._tokens_path.exists()

    def can(self, scope: str) -> bool:
        """Connected, and this scope was granted (Google lets a box be unticked)."""
        return self.connected and scope in (self.info().get("scopes") or [])


def _http():
    import httpx

    return httpx.Client(timeout=TIMEOUT_SECONDS)


def _error_code(response) -> str:
    try:
        data = response.json()
    except ValueError:
        return ""
    error = data.get("error") if isinstance(data, dict) else None
    if isinstance(error, dict):
        return str(error.get("status") or error.get("code") or "")
    return str(error or "")


def _token_record(answer: dict, now: float, old: dict | None = None) -> dict:
    old = old or {}
    scope = answer.get("scope")
    scopes = scope.split() if isinstance(scope, str) else old.get("scopes", [])
    return {
        "access_token": answer["access_token"],
        "refresh_token": answer.get("refresh_token") or old.get("refresh_token", ""),
        "expires_at": now + float(answer.get("expires_in") or 3600),
        "scopes": sorted(scopes),
        "saved_at": now,
    }


def missing(scopes: list[str]) -> str:
    """What won't work without the scopes that weren't granted ("" when all were)."""
    parts = ((EVENTS_SCOPE, "the calendar"), (CONTACTS_SCOPE, "finding people in your contacts"))
    return " and ".join(what for scope, what in parts if scope not in scopes)


# ----- signing in -----


class SignIn:
    """One "Connect with Google": Google's page in the browser, back to 127.0.0.1. `state` is
    "waiting", "done" or "failed" (`error` says why)."""

    def __init__(self, account: Account, http=None, open_browser=webbrowser.open, clock=time.time):
        self.account = account
        self._http = http
        self._open = open_browser
        self._clock = clock
        self.state = "waiting"
        self.error = ""
        self.warning = ""  # connected, but a box was unticked
        self.url = ""
        self._state = secrets.token_urlsafe(32)
        self._verifier = secrets.token_urlsafe(64)
        self._server = None
        self._lock = threading.Lock()
        self.redirect_uri = ""

    def authorize_url(self, port: int) -> str:
        self.redirect_uri = f"http://127.0.0.1:{port}/"
        challenge = _b64url(hashlib.sha256(self._verifier.encode("ascii")).digest())
        params = {
            "client_id": client()["id"],
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": " ".join(SCOPES),
            "state": self._state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "access_type": "offline",  # a refresh token
            "prompt": "consent",  # ... every time, also when connecting again
            "include_granted_scopes": "true",
        }
        email = self.account.info().get("email")
        if email:
            params["login_hint"] = email
        return f"{AUTHORIZE_URL}?{urlencode(params)}"

    def start(self) -> str:
        if not set_up():
            raise GoogleError(NOT_SET_UP)
        self._server = _callback_server(self)
        port = self._server.server_address[1]
        self.url = self.authorize_url(port)
        threading.Thread(target=self._server.serve_forever, name="abdoh-google",
                         daemon=True).start()  # fmt: skip
        timer = threading.Timer(SIGN_IN_SECONDS, self._give_up)
        timer.daemon = True
        timer.start()
        try:
            self._open(self.url)
        except Exception:
            log.info("Couldn't open the browser for the Google sign-in", exc_info=True)
        log.info("Connecting Google in the browser (the page comes back to port %d)", port)
        return self.url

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

    def callback(self, path: str) -> tuple[int, str]:
        url = urlparse(path)
        if url.path != "/":
            return 404, "Not found."
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        if not hmac.compare_digest(query.get("state", ""), self._state):
            return 400, "This sign-in is out of date. Start again from Abdoh's Settings."
        with self._lock:
            if self.state != "waiting":
                return 400, "This sign-in is over. Start again from Abdoh's Settings."
            try:
                self._finish(query)
                self.state = "done"
            except GoogleError as e:
                self.state, self.error = "failed", str(e)
        self.stop()
        if self.state == "done":
            return (
                200,
                "Abdoh is connected to your Google Calendar. You can close this tab.",
            )
        return 400, f"{self.error} You can close this tab."

    def _finish(self, query: dict) -> None:
        if query.get("error") == "access_denied":
            raise GoogleError("You didn't allow Abdoh to use your Google account.")
        if query.get("error") or not query.get("code"):
            log.info("The Google sign-in failed: %s", query.get("error"))
            raise GoogleError("The Google sign-in didn't work. Try again.")
        ids = client()
        answer = self._post(TOKEN_URL, grant_type="authorization_code", code=query["code"],
                            client_id=ids["id"], client_secret=ids["secret"],
                            code_verifier=self._verifier,
                            redirect_uri=self.redirect_uri)  # fmt: skip
        if not answer.get("access_token") or not answer.get("refresh_token"):
            raise GoogleError("Google's answer couldn't be read. Try again.")
        tokens = _token_record(answer, self._clock())
        email = self._email(tokens["access_token"])
        self.account.update(email=email)
        self.account.save_tokens(tokens)
        lost = missing(tokens["scopes"])
        self.warning = MISSING.format(what=lost) if lost else ""
        log.info("Connected Google%s", f" (without {lost})" if lost else "")

    def _client(self):
        if self._http is None:
            self._http = _http()
        return self._http

    def _post(self, url: str, **form) -> dict:
        try:
            r = self._client().post(url, data=form)
        except Exception as e:
            raise GoogleError("I couldn't reach Google. Check the internet and try again.") from e
        if r.status_code != 200:
            log.info("Google's token endpoint said %s (%s)", r.status_code, _error_code(r))
            raise GoogleError("Google didn't accept the sign-in. Try again.")
        try:
            answer = r.json()
        except ValueError as e:
            raise GoogleError("Google's answer couldn't be read. Try again.") from e
        if not isinstance(answer, dict):
            raise GoogleError("Google's answer couldn't be read. Try again.")
        return answer

    def _email(self, token: str) -> str:
        try:
            r = self._client().get(USERINFO_URL, headers={"Authorization": f"Bearer {token}"})
            return str(r.json().get("email") or "") if r.status_code == 200 else ""
        except Exception:
            log.info("Couldn't read the Google account's email", exc_info=True)
            return ""


def _callback_server(sign_in: SignIn) -> HTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - the standard library's name
            status, words = sign_in.callback(self.path)
            page = (
                "<!doctype html><meta charset='utf-8'><title>Abdoh</title>"
                "<body style='font-family:system-ui;margin:3em'>"
                f"<h2>Abdoh</h2><p>{_escape(words)}</p></body>"
            ).encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)

        def log_message(self, format, *args) -> None:  # noqa: A002
            pass  # the request line has the sign-in code in it: never logged

    return HTTPServer(("127.0.0.1", 0), Handler)  # a Desktop client takes any loopback port


# ----- the session: fresh tokens, calls, signing out -----

_REFRESH = threading.Lock()


class Session:
    """Calls to Google's APIs with a fresh token (stories 178 and 179)."""

    def __init__(self, account: Account, http=None, clock=time.time):
        self.account = account
        self._http = http
        self._clock = clock

    def _client(self):
        if self._http is None:
            self._http = _http()
        return self._http

    def access_token(self, force: bool = False) -> str:
        with _REFRESH:
            tokens = self.account.tokens()
            if not tokens or not self.account.connected:
                raise GoogleError(NOT_CONNECTED)
            if force or tokens["expires_at"] - self._clock() < REFRESH_EARLY_SECONDS:
                tokens = self._refresh(tokens)
            return tokens["access_token"]

    def _refresh(self, tokens: dict) -> dict:
        ids = client()
        form = {"grant_type": "refresh_token", "refresh_token": tokens.get("refresh_token", ""),
                "client_id": ids["id"], "client_secret": ids["secret"]}  # fmt: skip
        try:
            r = self._client().post(TOKEN_URL, data=form)
        except Exception as e:
            raise GoogleError(UNREACHABLE) from e
        if r.status_code == 200:
            try:
                fresh = _token_record(r.json(), self._clock(), tokens)
            except (ValueError, KeyError, TypeError, AttributeError) as e:
                raise GoogleError(UNREACHABLE) from e
            self.account.save_tokens(fresh)
            return fresh
        code = _error_code(r)
        log.warning("Refreshing the Google tokens failed: %s %s", r.status_code, code)
        if code in ("invalid_grant", "unauthorized_client") or r.status_code == 401:
            self.account.clear_tokens()
            raise GoogleError(SIGNED_OUT)
        raise GoogleError(UNREACHABLE)

    def call(self, method: str, url: str, **kw):
        """One API call with the token (refreshed once if Google says it's stale). Returns the
        response; raises GoogleError when Google can't be reached or signed Abdoh out."""
        for attempt in (1, 2):
            token = self.access_token(force=attempt == 2)
            headers = {**kw.pop("headers", {}), "Authorization": f"Bearer {token}"}
            try:
                r = self._client().request(method, url, headers=headers, **kw)
            except Exception as e:
                raise GoogleError(UNREACHABLE) from e
            if r.status_code == 401 and attempt == 1:
                kw["headers"] = {k: v for k, v in headers.items() if k != "Authorization"}
                continue
            return r
        raise GoogleError(SIGNED_OUT)

    def sign_out(self) -> bool:
        """Revoke at Google and forget the tokens here (also when Google can't be reached)."""
        tokens = self.account.tokens() or {}
        confirmed = False
        token = tokens.get("refresh_token") or tokens.get("access_token")
        if token:
            try:
                confirmed = (
                    self._client().post(REVOKE_URL, data={"token": token}).status_code == 200
                )
            except Exception:
                log.info("Couldn't reach Google to revoke Abdoh's access", exc_info=True)
        self.account.clear_tokens()
        log.info("Disconnected Google%s", "" if confirmed else " (Google didn't confirm it)")
        return confirmed


# ----- for Settings -----


def state(cfg: Config) -> dict:
    """What the card shows (no secrets)."""
    account = Account.of(cfg)
    scopes = account.info().get("scopes") or [] if account.connected else []
    return {
        "set_up": set_up(),
        "connected": account.connected,
        "email": account.info().get("email", "") if account.connected else "",
        "missing": missing(scopes) if account.connected else "",
        "send_without_asking": bool(cfg.mail_send_without_asking),
    }


_sign_in: dict[str, SignIn | None] = {"now": None}


def connect(cfg: Config, open_browser: Callable[[str], object] = webbrowser.open) -> dict:
    old = _sign_in["now"]
    if old is not None:
        old.stop()
    sign_in = SignIn(Account.of(cfg), open_browser=open_browser)
    try:
        url = sign_in.start()
    except GoogleError as e:
        return {"ok": False, "error": str(e)}
    except OSError as e:
        log.warning("Couldn't start the Google sign-in: %s", e)
        return {"ok": False, "error": "Abdoh couldn't start the sign-in. Try again."}
    _sign_in["now"] = sign_in
    return {"ok": True, "url": url}


def progress() -> dict:
    sign_in = _sign_in["now"]
    if sign_in is None:
        return {"state": "none"}
    return {"state": sign_in.state, "error": sign_in.error, "warning": sign_in.warning}


def disconnect(cfg: Config) -> dict:
    return {"ok": True, "revoked": Session(Account.of(cfg)).sign_out()}


def connected(cfg: Config) -> bool:
    return Account.of(cfg).connected


def offered(cfg: Config, connectors=()) -> tuple[bool, bool]:
    """(mail, calendar): Abdoh's own mail and Calendar actions for an AI, whenever the email
    (mailbox.py) and Google are connected in Abdoh, also for Claude Code with its own Gmail or
    Calendar connector: there they are the fallback (story 256; the connector wasn't ready in a
    new Claude Code, story 207). `connectors` is kept for the callers."""
    from abdoh.google.mailbox import MailAccount

    return MailAccount.of(cfg).connected, Account.of(cfg).can(EVENTS_SCOPE)
