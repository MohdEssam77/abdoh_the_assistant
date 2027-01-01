"""Connectors: online services Abdoh reaches through their MCP servers, for every AI
(ABDOH_EPIC_23.md, stories 296 to 298).

connectors.json in the app folder keeps what's connected, with no secrets: the id, name, address,
on/off, the permission (what the AI may do without asking), its tools and when it was checked.
Tokens and sign-ins are kept encrypted in <app dir>/connectors/<id>.bin (abdoh_core.mcp.vault).
The window and the daemon share one Connectors per app folder (`Connectors.of`).

Only remote servers: a desktop app (Notion, Todoist for Windows) is a window onto the same
online account, so its online connector sees everything the app shows.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import re
import threading
import time
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from abdoh import linkedin
from abdoh_core.files import read_saved, write_atomic
from abdoh_core.mcp.auth import McpAuthError, SignIn, fresh
from abdoh_core.mcp.client import McpClient, McpError
from abdoh_core.mcp.vault import Vault

log = logging.getLogger(__name__)

FILE = "connectors.json"
FOLDER = "connectors"
RECHECK_SECONDS = 6 * 3600.0  # connected ones are checked again this often (and at start)
RETRY_SECONDS = 10 * 60.0  # one that couldn't be reached, this often
TOOL_WORDS = 240  # the most of a tool's description kept
ARGS_WORDS = 400  # the most of a tool's arguments kept (names, types, which are needed)
FIELDS = 12  # the most of a tool's arguments shown as fields when watching it
CHOICES = 40  # the most things offered to choose from
REPO_FIELDS = ("owner", "repo")  # GitHub: both filled by picking a repository
LISTERS = ("list", "find", "get", "search")  # a tool that lists things starts with one
PERMISSIONS = {"read only": "Read only", "ask": "Ask before changes", "allow": "Allow changes"}
STRICTNESS = ("allow", "ask", "read only")  # least strict first
STATUS = {"connected": "Connected", "checking": "Checking…", "sign in": "Sign in again",
          "unreachable": "Can't reach", "off": "Off"}  # fmt: skip
GITHUB_TOOLSETS = "context,repos,issues,pull_requests,users"


class ConnectorError(Exception):
    """Something about a connector didn't work; the message is for people."""


@dataclass(frozen=True)
class Kind:
    """A connector in the catalog (or a custom one)."""

    id: str
    name: str
    about: str  # one line: what Abdoh can do with it
    sign_in: str  # "token", "oauth", "app" (oauth with an app the user makes) or "none"
    url: str = ""  # "" when the user gives it (Home Assistant, Custom)
    url_path: str = ""  # added to the user's address (Home Assistant's /api/mcp)
    url_hint: str = ""
    headers: tuple = ()  # (name, value) sent every time
    readonly_header: str = ""  # sent as "true" while the permission is Read only (GitHub)
    permission: str = "ask"  # what it starts with
    link: str = ""  # where to make a token, or to set it up
    link_text: str = ""
    steps: tuple = ()  # how to get the token, one line each
    copy: str = ""  # an address the user has to copy from here ("app")
    example: str = ""  # something to ask, shown on its card
    color: str = "#64748b"  # its tile (a letter, not the brand's logo)


CATALOG = (
    Kind("github", "GitHub", "Commits, issues and pull requests in your repositories.", "token",
         url="https://api.githubcopilot.com/mcp/", headers=(("X-MCP-Toolsets", GITHUB_TOOLSETS),),
         readonly_header="X-MCP-Readonly", permission="read only",
         link="https://github.com/settings/personal-access-tokens/new",
         link_text="Make a token on GitHub",
         steps=("Open GitHub's page for a new fine-grained token (the button below).",
                "Name it Abdoh, choose when it expires and which repositories Abdoh may read.",
                "Under Repository permissions, set Contents, Issues, Pull requests and Metadata "
                "to Read-only.",
                "Press Generate token, copy it and paste it here."),
         example="What did Sara push to my app repo today?", color="#24292f"),
    Kind("notion", "Notion", "Your pages, notes, to-do lists and databases.", "oauth",
         url="https://mcp.notion.com/mcp", example="Add “call the bank” to my Notion to-dos.",
         color="#191919"),
    Kind("todoist", "Todoist", "Your tasks and projects.", "oauth",
         url="https://ai.todoist.net/mcp", example="Add milk to my shopping list.",
         color="#e44332"),
    Kind("linear", "Linear", "Issues and projects, if you track your work in Linear.", "oauth",
         url="https://mcp.linear.app/mcp", example="What's assigned to me this week?",
         color="#5e6ad2"),
    Kind("home-assistant", "Home Assistant",
         "Your whole smart home: lights, heating, locks and scenes.", "token",
         url_path="/api/mcp", url_hint="http://homeassistant.local:8123",
         link="https://www.home-assistant.io/integrations/mcp_server/",
         link_text="Home Assistant's guide",
         steps=("In Home Assistant, add the “Model Context Protocol Server” integration "
                "(Settings → Devices & services → Add integration).",
                "Open your profile → Security → Long-lived access tokens → Create token, "
                "and name it Abdoh.",
                "Paste your Home Assistant's address and the token here."),
         example="Is the front door locked?", color="#18bcf2"),
    Kind("zapier", "Zapier",
         "Thousands of apps without a connector of their own (Outlook, Spotify, …), "
         "through the actions you pick at Zapier.", "oauth",
         url="https://mcp.zapier.com/api/v1/connect", link="https://mcp.zapier.com",
         link_text="Choose the actions at Zapier", example="Add this to my Outlook calendar.",
         color="#ff4f00"),
    Kind("linkedin", "LinkedIn", "Post, comment and react as you, through LinkedIn's official "
         "API. Reading posts needs Abdoh's browser.", "app",
         url=linkedin.API, link="https://www.linkedin.com/developers/apps/new",
         link_text="Make an app on LinkedIn",
         steps=("Make an app on LinkedIn (the button below) and name it Abdoh. It asks for a "
                "LinkedIn Page: pick yours, or create one there.",
                "Under Products, add “Share on LinkedIn” and “Sign In with LinkedIn using "
                "OpenID Connect”.",
                "Under Auth, add the redirect URL below.",
                "Copy the Client ID and the Client Secret from there and paste them here."),
         copy=linkedin.REDIRECT, example="Post on LinkedIn that my app is out.",
         color="#0a66c2"),
)  # fmt: skip
CUSTOM = Kind("custom", "Custom", "Any other service's MCP server, by its address.", "none")
KINDS = {k.id: k for k in CATALOG}


def kind_of(item: dict) -> Kind:
    return KINDS.get(str(item.get("kind") or ""), CUSTOM)


def _local(host: str) -> bool:
    """A computer at home: http:// is fine there (Home Assistant), not on the internet."""
    host = (host or "").lower()
    if host in ("localhost",) or host.endswith((".local", ".lan", ".home", ".internal")):
        return True
    if "." not in host:
        return True
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return False


def check_url(url: str, path: str = "") -> str:
    """The server's full address from what the user typed. Raises ConnectorError."""
    url = str(url or "").strip()
    if any(ch.isspace() for ch in url):
        raise ConnectorError("That isn't a web address. It starts with https://")
    if url and "://" not in url:
        url = ("http://" if _local(url.split("/")[0].split(":")[0]) else "https://") + url
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ConnectorError("That isn't a web address. It starts with https://")
    if parts.scheme == "http" and not _local(parts.hostname):
        raise ConnectorError("Use an https:// address (http:// only works for a computer at home).")
    if path and not parts.path.rstrip("/").endswith(path.rstrip("/")):
        url = url.rstrip("/") + path
    return url


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "connector"


def _args(schema: dict) -> str:
    """A tool's arguments in a few words: "owner* (string), since (string: ISO date)"."""
    props = (schema or {}).get("properties") or {}
    needed = set((schema or {}).get("required") or [])
    words = []
    for name, spec in list(props.items())[:20]:
        spec = spec if isinstance(spec, dict) else {}
        kind = spec.get("type") or ("enum" if spec.get("enum") else "")
        kind = "/".join(kind) if isinstance(kind, list) else str(kind)
        words.append(f"{name}{'*' if name in needed else ''}" + (f" ({kind})" if kind else ""))
    return ", ".join(words)[:ARGS_WORDS]


def _fields(schema: dict) -> list[dict]:
    """A tool's arguments as fields to fill (story 305A): name, type, needed, and its choices,
    help and default when the server gives them."""
    props = (schema or {}).get("properties") or {}
    needed = set((schema or {}).get("required") or [])
    out = []
    for name, spec in list(props.items())[:FIELDS]:
        spec = spec if isinstance(spec, dict) else {}
        kind = spec.get("type") or ""
        if isinstance(kind, list):
            kind = next((k for k in kind if k != "null"), "")
        item = {"name": str(name), "type": str(kind or "string"), "needed": name in needed}
        choices = spec.get("enum") or (
            (spec.get("items") or {}).get("enum")
            if kind == "array" and isinstance(spec.get("items"), dict)
            else None
        )
        if isinstance(choices, list) and choices:
            item["choices"] = [str(c) for c in choices][:30]
        about = " ".join(str(spec.get("description") or "").split())
        if about:
            item["about"] = about[:160]
        if isinstance(spec.get("default"), str | int | float | bool):
            item["default"] = spec["default"]
        out.append(item)
    return out


def fields_from_words(args: str) -> list[dict]:
    """The fields of a tool kept before story 305A, from its short text "owner* (string)"."""
    out = []
    for part in str(args or "").split(", ")[:FIELDS]:
        m = re.match(r"\s*([\w.-]+)(\*?)(?:\s*\(([^)]*)\))?", part)
        if m:
            kind = (m.group(3) or "string").split("/")[0].split(":")[0].strip() or "string"
            out.append({"name": m.group(1), "type": kind, "needed": bool(m.group(2))})
    return out


def tool_fields(tool: dict) -> list[dict]:
    return tool.get("fields") or fields_from_words(tool.get("args", ""))


def _words(name: str) -> list[str]:
    """ "list_projects", "find-projects", "listProjects" → ["list", "projects"]."""
    return [w for w in re.split(r"[-_.\s]+", re.sub(r"([a-z])([A-Z])", r"\1_\2", name).lower())
            if w]  # fmt: skip


def _stem(field: str) -> str:
    """What a field names: "project_id" → "project", "listId" → "list"."""
    words = _words(field)
    if len(words) > 1 and words[-1] in ("id", "ids", "gid", "key", "name"):
        words = words[:-1]
    return "_".join(words)


def lister_for(item: dict, field: str) -> str:
    """The read-only tool that lists what a field can be ("" when there's none): GitHub's
    repository search for owner and repo, else e.g. list_projects for project_id."""
    tools = {t["name"]: t for t in item.get("tools") or [] if t.get("read_only")}
    if kind_of(item).id == "github":
        return (
            "search_repositories" if field in REPO_FIELDS and "search_repositories" in tools else ""
        )
    stem = _stem(field)
    if len(stem) < 3:
        return ""
    for name, tool in tools.items():
        words = _words(name)
        if (2 <= len(words) <= 3 and words[0] in LISTERS
                and words[-1] in (stem, stem + "s", stem + "es")
                and all(f["name"] in ("query", "search", "limit")
                        for f in tool_fields(tool) if f["needed"])):  # fmt: skip
            return name
    return ""


def _listed(text: str) -> list[dict]:
    """The things in a tool's answer: the first list of objects in its JSON."""
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return []
    found = [data]
    while found:
        here = found.pop(0)
        if isinstance(here, list) and any(isinstance(x, dict) for x in here):
            return [x for x in here if isinstance(x, dict)]
        if isinstance(here, dict):
            found.extend(v for v in here.values() if isinstance(v, list | dict))
    return []


def _label(thing: dict) -> str:
    for key in ("full_name", "name", "title", "content", "display_name", "login"):
        if isinstance(thing.get(key), str) and thing[key].strip():
            return " ".join(thing[key].split())[:120]
    return ""


def compact_tool(tool: dict) -> dict:
    description = " ".join(str(tool.get("description") or tool.get("title") or "").split())
    if len(description) > TOOL_WORDS:
        description = description[: TOOL_WORDS - 1].rsplit(" ", 1)[0] + "…"
    return {"name": tool["name"], "description": description, "args": _args(tool.get("input")),
            "fields": _fields(tool.get("input")),
            "read_only": bool(tool.get("read_only"))}  # fmt: skip


def permission_word(words: str) -> str:
    """The permission ("read only", "ask", "allow") in what someone said, or ""."""
    w = " ".join(str(words or "").lower().replace("-", " ").split())
    if w in PERMISSIONS:
        return w
    if "read" in w or "only" in w or "look" in w:
        return "read only"
    if "allow" in w or "without asking" in w or "trust" in w or "any" in w:
        return "allow"
    if "ask" in w or "before" in w:
        return "ask"
    return ""


class Connectors:
    """The connectors of one app folder."""

    _shared: dict[str, Connectors] = {}
    _shared_lock = threading.Lock()

    def __init__(self, app_dir, vault: Vault | None = None, http=None, clock=time.time,
                 open_browser=webbrowser.open):  # fmt: skip
        self.app_dir = Path(app_dir)
        self.path = self.app_dir / FILE
        self.vault = vault or Vault(self.app_dir / FOLDER)
        self._http = http  # tests: one httpx client for every server
        self._clock = clock
        self.open_browser = open_browser
        self._lock = threading.RLock()
        self._clients: dict[str, McpClient] = {}
        self._logins: dict[str, str] = {}  # GitHub: whose repositories to offer
        self._sign_ins: dict[str, SignIn] = {}
        self._changing: dict[str, threading.Lock] = {}
        self._rechecked = self._retried = 0.0
        self._checking = False
        self.changed = None  # called with no arguments when something changed (the page)

    @classmethod
    def of(cls, app_dir) -> Connectors:
        key = str(Path(app_dir).resolve()).casefold()
        with cls._shared_lock:
            if key not in cls._shared:
                cls._shared[key] = cls(app_dir)
            return cls._shared[key]

    # ----- the file -----

    def load(self) -> list[dict]:
        found = read_saved(self.path)
        items = found.get("connectors") if isinstance(found, dict) else None
        return [i for i in items or [] if isinstance(i, dict) and i.get("id")]

    def _save(self, items: list[dict]) -> None:
        self.app_dir.mkdir(parents=True, exist_ok=True)
        write_atomic(self.path, json.dumps({"connectors": items}, indent=2, ensure_ascii=False))
        if self.changed:
            try:
                self.changed()
            except Exception:
                log.debug("Couldn't say the connectors changed", exc_info=True)

    def get(self, cid: str) -> dict | None:
        return next((i for i in self.load() if i["id"] == cid), None)

    def find(self, words: str) -> dict | None:
        """A connector by its id or name, as someone said it ("github", "my Notion")."""
        w = _slug(str(words or "").removeprefix("my ").removeprefix("My "))
        items = self.load()
        for item in items:
            if w in (item["id"], _slug(item.get("name", ""))):
                return item
        return next((i for i in items if w and (w in i["id"] or w in _slug(i["name"]))), None)

    def _update(self, cid: str, **changes) -> dict | None:
        with self._lock:
            items = self.load()
            for item in items:
                if item["id"] == cid:
                    if any(item.get(k) != v for k, v in changes.items()):
                        item.update(changes)
                        self._save(items)
                    return item
        return None

    # ----- connecting -----

    def add(self, kind_id: str, *, token: str = "", url: str = "", name: str = "",
            sign_in: str = "", client_id: str = "", client_secret: str = "") -> dict:  # fmt: skip
        """Connect one: {"ok", "error", "waiting" (signing in in the browser), "id", "page"}."""
        try:
            app = {"client_id": str(client_id or "").strip(),
                   "client_secret": str(client_secret or "").strip()}  # fmt: skip
            return self._add(kind_id, token=str(token or "").strip(), url=url, name=name,
                             sign_in=sign_in, app=app)  # fmt: skip
        except ConnectorError as e:
            return {"ok": False, "error": str(e)}

    def _add(self, kind_id, *, token, url, name, sign_in, app) -> dict:
        kind = KINDS.get(kind_id) or (CUSTOM if kind_id == "custom" else None)
        if kind is None:
            raise ConnectorError("Abdoh doesn't know that connector.")
        if kind is CUSTOM:
            name = " ".join(str(name or "").split())[:40]
            if not name:
                raise ConnectorError("Give it a name.")
            sign_in = sign_in if sign_in in ("none", "token", "oauth") else "none"
            cid = _slug(name)
            if cid in KINDS:
                cid = f"{cid}-custom"
        else:
            name, sign_in, cid = kind.name, kind.sign_in, kind.id
        address = kind.url or check_url(url, kind.url_path)
        if sign_in == "token" and not token:
            raise ConnectorError("Paste the token first.")
        old = self.get(cid)
        if old is not None and kind is CUSTOM and old.get("url") != address:
            raise ConnectorError(f"You already have a connector called {name}. Pick another name.")
        old = old or {}
        item = {"id": cid, "kind": kind.id, "name": name, "url": address, "sign_in": sign_in,
                "on": True, "permission": old.get("permission") or kind.permission,
                "status": "checking", "error": "", "tools": old.get("tools") or [],
                "checked_at": 0.0, "added_at": old.get("added_at") or self._clock()}  # fmt: skip
        if sign_in == "oauth":
            return self._sign_in(item)
        if sign_in == "app":
            return self._sign_in_with_app(item, app)
        secrets = {"token": token} if sign_in == "token" else {}
        self._forget_client(cid)
        tools = self._try(item, secrets)
        self.vault.put(cid, secrets)
        self._keep(item, tools)
        return {"ok": True, "id": cid}

    def _try(self, item: dict, secrets: dict) -> list[dict]:
        """Its tools, with these secrets (nothing is kept yet). Raises ConnectorError."""
        client = self._make_client(item, secrets)
        try:
            return client.tools()
        except McpError as e:
            if e.auth:
                what = "token" if item["sign_in"] == "token" else "address"
                raise ConnectorError(f"{item['name']} didn't accept this {what}.") from e
            raise ConnectorError(str(e)) from e
        finally:
            client.close()

    def _keep(self, item: dict, tools: list[dict]) -> None:
        item.update(tools=[compact_tool(t) for t in tools], status="connected", error="",
                    checked_at=self._clock())  # fmt: skip
        with self._lock:
            items = [i for i in self.load() if i["id"] != item["id"]] + [item]
            self._save(items)
        log.info("Connected %s (%d tools)", item["name"], len(tools))

    def _sign_in(self, item: dict) -> dict:
        cid = item["id"]
        www = ""
        probe = self._make_client(item, {})
        try:
            tools = probe.tools()
        except McpError as e:
            if not e.auth:
                raise ConnectorError(str(e)) from e
            www = e.www
        else:  # it needs no sign-in after all
            self.vault.put(cid, {})
            self._keep({**item, "sign_in": "none"}, tools)
            return {"ok": True, "id": cid}
        finally:
            probe.close()

        sign_in = SignIn(item["url"], item["name"], self._signed_in(item), www=www,
                         http=self._http, open_browser=self.open_browser)  # fmt: skip
        return self._start(item, sign_in)

    def _sign_in_with_app(self, item: dict, app: dict) -> dict:
        """Sign in with the app the user made at the service (LinkedIn), the kept one when they
        gave none now."""
        if not all(app.values()):
            app = self.vault.get(item["id"]).get("app") or {}
        if not app:
            raise ConnectorError("Paste the client ID and the client secret first.")
        sign_in = linkedin.LinkedInSignIn(app, self._signed_in(item, app=app), http=self._http,
                                          open_browser=self.open_browser)  # fmt: skip
        return self._start(item, sign_in)

    def _signed_in(self, item: dict, **secrets):
        """What a sign-in does when it worked: keeps it (with `secrets`), then the first check."""
        cid = item["id"]

        def done(record: dict) -> None:
            with self._sign_in_of(cid):
                self.vault.put(cid, {**secrets, "oauth": record})
            self._forget_client(cid)
            with self._lock:
                items = [i for i in self.load() if i["id"] != cid] + [item]
                self._save(items)
            threading.Thread(target=self.check, args=(cid,), name="abdoh-connector-check",
                             daemon=True).start()  # fmt: skip

        return done

    def _start(self, item: dict, sign_in: SignIn) -> dict:
        cid = item["id"]
        old = self._sign_ins.pop(cid, None)
        if old is not None:
            old.stop()
        try:
            page = sign_in.start()
        except McpAuthError as e:
            raise ConnectorError(str(e)) from e
        except OSError as e:
            log.warning("Couldn't start the sign-in to %s: %s", item["name"], e)
            raise ConnectorError("Abdoh couldn't start the sign-in. Try again.") from e
        self._sign_ins[cid] = sign_in
        return {"ok": True, "id": cid, "waiting": True, "page": page}

    def reconnect(self, cid: str, token: str = "", client_id: str = "",
                  client_secret: str = "") -> dict:  # fmt: skip
        """Sign in again (or a new token) for one that's kept, at the same address."""
        item = self.get(cid)
        if item is None:
            return {"ok": False, "error": "That connector isn't connected."}
        item = {**item, "status": "checking", "error": "", "on": True}
        try:
            if item.get("sign_in") == "oauth":
                return self._sign_in(item)
            if item.get("sign_in") == "app":
                return self._sign_in_with_app(item, {
                    "client_id": str(client_id or "").strip(),
                    "client_secret": str(client_secret or "").strip()})  # fmt: skip
            token = str(token or "").strip()
            if item.get("sign_in") == "token" and not token:
                raise ConnectorError("Paste the token first.")
            secrets = {"token": token} if item.get("sign_in") == "token" else {}
            self._forget_client(cid)
            tools = self._try(item, secrets)
        except ConnectorError as e:
            return {"ok": False, "error": str(e)}
        self.vault.put(cid, secrets)
        self._keep(item, tools)
        return {"ok": True, "id": cid}

    def progress(self, cid: str) -> dict:
        """A sign-in in the browser: {"state": "waiting" / "done" / "failed" / "none", "error",
        "status": the connector's status once it's kept}."""
        sign_in = self._sign_ins.get(cid)
        item = self.get(cid) or {}
        if sign_in is None:
            return {"state": "none", "error": "", "status": item.get("status", "")}
        return {"state": sign_in.state, "error": sign_in.error, "status": item.get("status", "")}

    def cancel(self, cid: str) -> None:
        sign_in = self._sign_ins.pop(cid, None)
        if sign_in is not None:
            sign_in.stop()

    def disconnect(self, cid: str) -> bool:
        """Forget it, and its token or sign-in."""
        self.cancel(cid)
        self._forget_client(cid)
        with self._lock:
            items = self.load()
            kept = [i for i in items if i["id"] != cid]
            if len(kept) == len(items):
                return False
            self._save(kept)
        with self._sign_in_of(cid):
            self.vault.drop(cid)
        log.info("Disconnected the connector %s", cid)
        return True

    def set_on(self, cid: str, on: bool) -> dict | None:
        item = self._update(cid, on=bool(on))
        self._forget_client(cid)
        return item

    def set_permission(self, cid: str, permission: str) -> dict | None:
        if permission not in PERMISSIONS:
            return None
        self._forget_client(cid)  # GitHub's read-only header follows it
        return self._update(cid, permission=permission)

    # ----- talking to it -----

    def _make_client(self, item: dict, secrets: dict) -> McpClient:
        kind = kind_of(item)
        if kind.id == "linkedin":  # no MCP server: its API
            return linkedin.LinkedInClient(auth=lambda: self._bearer(item["id"]), http=self._http)
        headers = dict(kind.headers)
        if kind.readonly_header and item.get("permission", kind.permission) == "read only":
            headers[kind.readonly_header] = "true"
        if item.get("sign_in") == "token":
            headers["Authorization"] = f"Bearer {secrets.get('token', '')}"
        signed_in = item.get("sign_in") == "oauth" and secrets.get("oauth")
        return McpClient(item["url"], name=item["name"], headers=headers,
                         auth=(lambda: self._bearer(item["id"])) if signed_in else None,
                         http=self._http)  # fmt: skip

    def _sign_in_of(self, cid: str) -> threading.Lock:
        """Held while a connector's sign-in changes: two questions at once renew it once (most
        servers take a refresh token only once, and end the sign-in when it comes again)."""
        with self._lock:
            return self._changing.setdefault(cid, threading.Lock())

    def _bearer(self, cid: str, refused: str = "") -> str:
        """The "Authorization" for a request now: the token, renewed when it's about to expire,
        or when it's the one the server just `refused`."""
        with self._sign_in_of(cid):
            saved = self.vault.get(cid)
            record = saved.get("oauth") or {}
            again = bool(refused) and refused == f"Bearer {record.get('access_token')}"
            return "Bearer " + fresh(
                record,
                lambda r: self.vault.put(cid, {**saved, "oauth": r}),
                http=self._http,
                force=again,
            )

    def _client(self, item: dict) -> McpClient:
        with self._lock:
            client = self._clients.get(item["id"])
            if client is None or client.url != item["url"]:
                client = self._make_client(item, self.vault.get(item["id"]))
                self._clients[item["id"]] = client
            return client

    def _forget_client(self, cid: str) -> None:
        with self._lock:
            client = self._clients.pop(cid, None)
        if client is not None:
            client.close()

    def _use(self, item: dict, work):
        """work(client), marking the connector by how it went. Raises ConnectorError."""
        name = item["name"]
        try:
            try:
                return work(self._client(item))
            except McpError as e:
                if not (e.auth and item.get("sign_in") in ("oauth", "app")):
                    raise
                self._bearer(item["id"], refused=e.used)  # refused early: renewed
                self._forget_client(item["id"])
                return work(self._client(item))
        except McpAuthError as e:
            if e.later:
                self._update(item["id"], status="unreachable", error=str(e))
                raise ConnectorError(f"{name} can't be reached now.") from e
            raise self._signed_out(item) from e
        except McpError as e:
            if e.auth:
                raise self._signed_out(item) from e
            if not e.status or e.status >= 500:
                self._update(item["id"], status="unreachable", error=str(e))
            raise ConnectorError(str(e)) from e

    def _signed_out(self, item: dict) -> ConnectorError:
        self._update(item["id"], status="sign in", error="Sign in again.")
        return ConnectorError(f"{item['name']} needs you to sign in again: open Connectors.")

    def check(self, cid: str) -> dict:
        """Ask it for its tools again: is it working? {"ok", "error"}."""
        item = self.get(cid)
        if item is None:
            return {"ok": False, "error": "That connector isn't connected."}
        try:
            tools = self._use(item, lambda c: c.tools())
        except ConnectorError as e:
            return {"ok": False, "error": str(e)}
        self._update(cid, tools=[compact_tool(t) for t in tools], status="connected", error="",
                     checked_at=self._clock())  # fmt: skip
        return {"ok": True}

    def recheck_due(self, now: float | None = None, background: bool = True) -> bool:
        """At start and every few hours: check the connected ones again (in the background,
        never blocking Abdoh). One that couldn't be reached sooner: the computer often starts
        before its network does. True when a check started."""
        now = self._clock() if now is None else now
        every = not self._rechecked or now - self._rechecked >= RECHECK_SECONDS
        if self._checking or not (every or now - self._retried >= RETRY_SECONDS):
            return False
        self._retried = now
        due = [i["id"] for i in self.load() if i.get("on", True)
               and (every or i.get("status") == "unreachable")]  # fmt: skip
        if not due:
            return False
        if every:
            self._rechecked = now
        self._checking = True

        def run():
            try:
                for cid in due:
                    self.check(cid)
            except Exception:
                log.exception("Couldn't check the connectors")
            finally:
                self._checking = False

        if background:
            threading.Thread(target=run, name="abdoh-connectors-check", daemon=True).start()
        else:
            run()
        return True

    def call(self, cid: str, tool: str, arguments: dict | None = None) -> dict:
        """Run one of its tools: {"text", "error"}. Raises ConnectorError (permission is
        decided by the caller: story 297)."""
        item = self.get(cid)
        if item is None:
            raise ConnectorError("That connector isn't connected: open Connectors.")
        if not item.get("on", True):
            raise ConnectorError(f"{item['name']} is off: turn it on in Connectors.")
        result = self._use(item, lambda c: c.call(tool, arguments or {}))
        if item.get("status") != "connected":
            self._update(cid, status="connected", error="")
        return result

    def choices(self, cid: str, field: str, query: str = "") -> dict:
        """What a watch's field can be, asked of the connector's own read-only tools (story
        305A): {"ok", "items": [{"label", "about", "fill": {field: value}}], "error"}."""
        item = self.get(cid)
        if item is None:
            return {"ok": False, "error": "That connector isn't connected: open Connectors."}
        lister = lister_for(item, str(field or ""))
        if not lister:
            return {"ok": False, "error": "There's nothing to choose from here: type it."}
        query = " ".join(str(query or "").split())[:100]
        try:
            if lister == "search_repositories":
                return {"ok": True, "items": self._repositories(item, query)}
            tool = self.tool(item["id"], lister) or {}
            names = {f["name"] for f in tool_fields(tool)}
            asked = next((n for n in ("query", "search") if n in names), "")
            things = self._ask(item["id"], lister, {asked: query} if asked and query else {})
        except ConnectorError as e:
            return {"ok": False, "error": str(e)}
        key = "id" if _stem(field) != field and not field.endswith("name") else "name"
        items = []
        for thing in things:
            label = _label(thing)
            value = thing.get(key) if key in thing else thing.get("id", label)
            if label and value not in (None, "") and (not query or query.lower() in label.lower()):
                items.append({"label": label, "about": str(thing.get("id", ""))[:60],
                              "fill": {field: str(value)}})  # fmt: skip
        return {"ok": True, "items": items[:CHOICES]}

    def _ask(self, cid: str, tool: str, arguments: dict) -> list[dict]:
        result = self.call(cid, tool, arguments)
        if result.get("error"):
            raise ConnectorError(
                " ".join(str(result.get("text") or "It didn't answer.").split())[:200]
            )
        return _listed(result.get("text", ""))

    def _repositories(self, item: dict, query: str) -> list[dict]:
        """GitHub: the user's own repositories (whose name has the words, if any), else those
        of all GitHub that match."""
        cid = item["id"]
        login = self._logins.get(cid)
        if login is None:
            result = self.call(cid, "get_me", {})
            try:
                login = str(json.loads(result.get("text") or "{}").get("login") or "")
            except (TypeError, ValueError, AttributeError):
                login = ""
            self._logins[cid] = login
        words = f"{query} in:name" if query else ""
        mine = f"user:{login} {words}".strip() if login else ""
        found = (
            self._ask(cid, "search_repositories", {"query": mine, "perPage": CHOICES})
            if mine
            else []
        )
        if not found and query:
            found = self._ask(cid, "search_repositories", {"query": words, "perPage": CHOICES})
        items = []
        for repo in found:
            full = str(repo.get("full_name") or "")
            if "/" not in full:
                owner = (repo.get("owner") or {}).get("login") if isinstance(
                    repo.get("owner"), dict) else ""  # fmt: skip
                full = f"{owner}/{repo.get('name', '')}" if owner and repo.get("name") else ""
            if not full:
                continue
            owner, name = full.split("/", 1)
            about = " ".join(str(repo.get("description") or "").split())[:100]
            items.append({"label": full, "about": ("Private · " if repo.get("private") else "")
                          + about, "fill": {"owner": owner, "repo": name}})  # fmt: skip
        return items[:CHOICES]

    def tool(self, cid: str, name: str) -> dict | None:
        item = self.get(cid) or {}
        return next((t for t in item.get("tools") or [] if t["name"] == name), None)

    # ----- for the page -----

    def view(self) -> dict:
        """What the Connectors page shows (never a secret)."""
        cards = []
        for item in self.load():
            kind = kind_of(item)
            status = item.get("status") or "connected"
            if not item.get("on", True):
                status = "off"
            sign_in = self._sign_ins.get(item["id"])
            cards.append({
                "id": item["id"], "kind": kind.id, "name": item["name"],
                "about": kind.about, "color": kind.color, "sign_in": item.get("sign_in", ""),
                "host": urlparse(item.get("url", "")).hostname or "",
                "on": bool(item.get("on", True)), "permission": item.get("permission", "ask"),
                "status": status, "status_text": STATUS.get(status, status),
                "error": item.get("error", ""), "checked_at": item.get("checked_at") or 0,
                "tools": len(item.get("tools") or []),
                "changes": sum(1 for t in item.get("tools") or [] if not t.get("read_only")),
                "tool_names": [t["name"] for t in (item.get("tools") or [])[:60]],
                "watchable": [{"name": t["name"], "description": t.get("description", ""),
                               "args": t.get("args", ""),
                               "fields": [{**f, "pick": bool(lister_for(item, f["name"]))}
                                          for f in tool_fields(t)]}
                              for t in item.get("tools") or [] if t.get("read_only")],
                "waiting": bool(sign_in and sign_in.state == "waiting"),
                "readonly_header": bool(kind.readonly_header),
            })  # fmt: skip
        added = {c["kind"] for c in cards}
        catalog = [{
            "id": k.id, "name": k.name, "about": k.about, "sign_in": k.sign_in,
            "url_hint": k.url_hint, "needs_url": not k.url, "link": k.link,
            "link_text": k.link_text, "steps": list(k.steps), "example": k.example,
            "color": k.color, "copy": k.copy, "added": k.id in added,
        } for k in CATALOG]  # fmt: skip
        return {"connected": cards, "catalog": catalog, "permissions": PERMISSIONS}
