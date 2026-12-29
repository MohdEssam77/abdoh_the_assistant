"""LinkedIn through its official API, as a connector (abdoh/connectors.py).

LinkedIn has no MCP server, so this gives its API the same shape as one: `tools`, `call`, `close`.
The user makes a small LinkedIn app of their own (LinkedIn has no way to register Abdoh by
itself); its client id and secret, and the sign-in, are kept encrypted like any connector's.

The API lets an ordinary app post, reshare, comment, react and delete as the user. It can't read
posts, the feed or messages: the site in Abdoh's own browser can, so that one goes first when it's
signed in there too (abdoh/connector_actions.py). A sign-in lasts 60 days, then it's done again.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from datetime import datetime
from urllib.parse import quote, urlencode

from abdoh_core.mcp.auth import SIGN_IN_SECONDS, McpAuthError, SignIn, _json, _tokens
from abdoh_core.mcp.client import CALL_SECONDS, CONNECT_SECONDS, McpError
from abdoh_core.signin import callback_server

log = logging.getLogger(__name__)

API = "https://api.linkedin.com"
AUTHORIZE = "https://www.linkedin.com/oauth/v2/authorization"
TOKEN = "https://www.linkedin.com/oauth/v2/accessToken"  # noqa: S105 - an address
SCOPES = "openid profile w_member_social"
PORT = 47813  # LinkedIn only comes back to the very address written in the user's app
REDIRECT = f"http://localhost:{PORT}/callback"
REACTIONS = ("LIKE", "PRAISE", "EMPATHY", "INTEREST", "APPRECIATION", "ENTERTAINMENT")
POST_CHARS, COMMENT_CHARS = 3000, 1250
_POST = {"type": "string", "description": "The post's web address, or its urn:li:... id"}


def _tool(name: str, about: str, needed: tuple = (), read_only: bool = False, **fields) -> dict:
    return {"name": name, "title": "", "description": about, "read_only": read_only,
            "destructive": name == "delete_post",
            "input": {"type": "object", "properties": fields,
                      "required": list(needed)}}  # fmt: skip


TOOLS = [
    _tool("create_post", "Write a post as the user.", ("text",),
          text={"type": "string", "description": "The whole post, word for word"},
          link={"type": "string", "description": "A web page to share with it"},
          link_title={"type": "string", "description": "That page's title"},
          visibility={"type": "string", "enum": ["PUBLIC", "CONNECTIONS"], "default": "PUBLIC"}),
    _tool("reshare", "Repost a post, with the user's words if any.", ("post",), post=_POST,
          text={"type": "string", "description": "What to say with it"}),
    _tool("comment", "Comment on a post.", ("post", "text"), post=_POST,
          text={"type": "string", "description": "The comment, word for word"}),
    _tool("react", "React to a post.", ("post",), post=_POST,
          reaction={"type": "string", "enum": list(REACTIONS), "default": "LIKE"}),
    _tool("delete_post", "Delete one of the user's own posts.", ("post",), post=_POST),
    _tool("my_profile", "Whose account it is.", read_only=True),
]  # fmt: skip


class Refused(Exception):
    """Something can't be done; the message is for people."""


def post_urn(post: str) -> str:
    """The post an address or id is about: urn:li:activity:7123… Raises Refused."""
    text = str(post or "")
    found = re.search(r"urn(?::|%3A)li(?::|%3A)(share|ugcPost|activity)(?::|%3A)(\d+)", text, re.I)
    found = found or re.search(r"[-/](share|ugcPost|activity)[-:](\d{10,})", text, re.I)
    if not found:
        raise Refused("That isn't a LinkedIn post's address. Copy it with “Copy link to post”.")
    kind = {"share": "share", "ugcpost": "ugcPost", "activity": "activity"}[found[1].lower()]
    return f"urn:li:{kind}:{found[2]}"


def commentary(text: str) -> str:
    """A post's text as LinkedIn wants it: its marks escaped, #hashtags left as they are."""
    text = re.sub(r"([\\|{}@\[\]()<>*_~])", r"\\\1", text)
    return re.sub(r"#(?!\w)", r"\\#", text)


def _said(text, most: int, what: str) -> str:
    text = str(text or "").strip()
    if not text:
        raise Refused(f"The {what} has no text.")
    if len(text) > most:
        raise Refused(f"LinkedIn takes at most {most} characters in a {what}; "
                      f"this has {len(text)}.")  # fmt: skip
    return text


def versions(now: datetime | None = None) -> list[str]:
    """The API's versions to try, by month: each works for at least a year."""
    now = now or datetime.now()
    month = now.year * 12 + now.month - 1
    return [f"{(month - back) // 12}{(month - back) % 12 + 1:02d}" for back in (2, 3, 4, 6)]


class LinkedInClient:
    """LinkedIn's API with an MCP client's shape. `auth()`: the current "Authorization"."""

    def __init__(self, url: str = API, *, name: str = "LinkedIn", auth=None, http=None):
        self.url = url
        self.name = name
        self._auth = auth or (lambda: "")
        self._http = http
        self._made = None
        self._me: dict = {}

    def _request(self, method: str, path: str, body: dict | None = None, headers=None):
        import httpx

        if self._http is None and self._made is None:
            self._made = httpx.Client(timeout=httpx.Timeout(CALL_SECONDS, connect=CONNECT_SECONDS))
        used = self._auth()
        if not used:
            raise McpError("Sign in first.", auth=True, status=401)
        more = {"content": json.dumps(body).encode()} if body is not None else {}
        try:
            r = (self._http or self._made).request(
                method, API + path,
                headers={"Authorization": used, "Content-Type": "application/json",
                         "X-Restli-Protocol-Version": "2.0.0", **(headers or {})}, **more,
            )  # fmt: skip
        except httpx.HTTPError as e:
            raise McpError(f"{self.name} can't be reached now.") from e
        if r.status_code == 401:
            raise McpError("Sign in again.", auth=True, status=401, used=used)
        if r.status_code >= 500:
            raise McpError(f"{self.name} has a problem right now.", status=r.status_code)
        return r

    def _rest(self, method: str, path: str, body: dict | None = None, headers=None):
        """A versioned request. Raises Refused with why LinkedIn said no."""
        for version in versions():
            r = self._request(method, path, body, {"Linkedin-Version": version, **(headers or {})})
            if r.status_code != 426:  # that month has no version (or none any more)
                break
        if r.status_code < 400:
            return r
        try:
            why = str(r.json().get("message") or "")
        except (ValueError, AttributeError):
            why = ""
        log.info("LinkedIn answered %s to %s %s", r.status_code, method, path.split("/")[2])
        if r.status_code == 403:
            raise Refused("LinkedIn doesn't let this app do that. It works on the LinkedIn site in "
                          "Abdoh's own browser.")  # fmt: skip
        if r.status_code == 429:
            raise Refused("LinkedIn's limit for today is reached. Try again tomorrow.")
        if r.status_code == 404:
            raise Refused("LinkedIn doesn't find that post.")
        raise Refused(f"LinkedIn said no: {why[:200]}" if why else "LinkedIn said no.")

    def me(self) -> dict:
        if not self._me:
            r = self._request("GET", "/v2/userinfo")
            found = r.json() if r.status_code < 400 else {}
            if not isinstance(found, dict) or not found.get("sub"):
                raise McpError("LinkedIn didn't say whose account it is. Add “Sign In with "
                               "LinkedIn using OpenID Connect” to your LinkedIn app.",
                               status=r.status_code)  # fmt: skip
            self._me = found
        return self._me

    def tools(self) -> list[dict]:
        self._me = {}
        self.me()  # signed in, and still allowed?
        return TOOLS

    def call(self, name: str, arguments: dict | None = None) -> dict:
        given = arguments or {}
        try:
            return {"text": self._do(name, given), "error": False}
        except Refused as e:
            return {"text": str(e), "error": True}

    def _do(self, name: str, given: dict) -> str:
        me = self.me()
        who = f"urn:li:person:{me['sub']}"
        if name == "my_profile":
            return json.dumps({"name": me.get("name", ""), "id": who}, ensure_ascii=False)
        if name in ("create_post", "reshare"):
            body = {"author": who, "commentary": "", "visibility": "PUBLIC",
                    "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [],
                                     "thirdPartyDistributionChannels": []},
                    "lifecycleState": "PUBLISHED",
                    "isReshareDisabledByAuthor": False}  # fmt: skip
            if name == "reshare":
                body["reshareContext"] = {"parent": post_urn(given.get("post"))}
                if str(given.get("text") or "").strip():
                    body["commentary"] = commentary(_said(given["text"], POST_CHARS, "post"))
            else:
                body["commentary"] = commentary(_said(given.get("text"), POST_CHARS, "post"))
                if str(given.get("visibility") or "").upper() == "CONNECTIONS":
                    body["visibility"] = "CONNECTIONS"
                link = str(given.get("link") or "").strip()
                if link:
                    title = str(given.get("link_title") or "").strip() or link
                    body["content"] = {"article": {"source": link, "title": title[:400]}}
            urn = self._rest("POST", "/rest/posts", body).headers.get("x-restli-id", "")
            return f"Posted: https://www.linkedin.com/feed/update/{urn}/" if urn else "Posted."
        if name == "delete_post":
            urn = post_urn(given.get("post"))
            self._rest("DELETE", f"/rest/posts/{quote(urn, safe='')}",
                       headers={"X-RestLi-Method": "DELETE"})  # fmt: skip
            return "Deleted."
        if name == "comment":
            urn = post_urn(given.get("post"))
            text = _said(given.get("text"), COMMENT_CHARS, "comment")
            self._rest("POST", f"/rest/socialActions/{quote(urn, safe='')}/comments",
                       {"actor": who, "object": urn, "message": {"text": text}})  # fmt: skip
            return "Commented."
        if name == "react":
            reaction = str(given.get("reaction") or "LIKE").upper()
            if reaction not in REACTIONS:
                raise Refused(f"LinkedIn's reactions are {', '.join(REACTIONS)}.")
            self._rest("POST", f"/rest/reactions?actor={quote(who, safe='')}",
                       {"root": post_urn(given.get("post")), "reactionType": reaction})  # fmt: skip
            return "Reacted."
        raise Refused(f"LinkedIn has no tool called {name}.")

    def close(self) -> None:
        made, self._made = self._made, None
        if made is not None:
            made.close()


class LinkedInSignIn(SignIn):
    """Signing in with the user's own LinkedIn app, back to the one address written in it."""

    def __init__(self, app: dict, on_done, **more):
        super().__init__(API, "LinkedIn", on_done, **more)
        self._app = app

    def start(self) -> str:
        self._server = callback_server(self.callback, PORT)
        if self._server.server_address[1] != PORT:  # another program has it
            self._server.server_close()
            self._server = None
            raise McpAuthError(f"Another program uses port {PORT}, which LinkedIn comes back to. "
                               "Close it (or restart the computer) and try again.")  # fmt: skip
        self.redirect_uri = REDIRECT
        self.page = f"{AUTHORIZE}?" + urlencode({
            "response_type": "code", "client_id": self._app["client_id"],
            "redirect_uri": REDIRECT, "state": self._state, "scope": SCOPES,
        })  # fmt: skip
        threading.Thread(target=self._server.serve_forever, name="abdoh-linkedin-sign-in",
                         daemon=True).start()  # fmt: skip
        timer = threading.Timer(SIGN_IN_SECONDS, self._give_up)
        timer.daemon = True
        timer.start()
        try:
            self._open(self.page)
        except Exception:
            log.info("Couldn't open the browser for LinkedIn's sign-in", exc_info=True)
        return self.page

    def _finish(self, query: dict) -> None:
        if query.get("error") in ("user_cancelled_login", "user_cancelled_authorize"):
            raise McpAuthError("You didn't allow Abdoh to use LinkedIn.")
        if query.get("error") == "unauthorized_scope_error":
            raise McpAuthError("Your LinkedIn app needs both products: “Share on LinkedIn” and "
                               "“Sign In with LinkedIn using OpenID Connect”.")  # fmt: skip
        if query.get("error") or not query.get("code"):
            raise McpAuthError("The sign-in to LinkedIn didn't work. Try again.")
        answer = _json(self._http, "POST", TOKEN, data={
            "grant_type": "authorization_code", "code": query["code"], "redirect_uri": REDIRECT,
            "client_id": self._app["client_id"], "client_secret": self._app["client_secret"],
        })  # fmt: skip
        if not answer or not answer.get("access_token"):
            raise McpAuthError("LinkedIn didn't accept the sign-in. Check the client ID and the "
                               "client secret.")  # fmt: skip
        self.on_done({**_tokens(answer, self._clock()), "refresh_token": ""})
        log.info("Signed in to LinkedIn")
