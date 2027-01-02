"""Codoh mobile views and API serializers for the standalone Codoh Phone PWA.

Provides slimmed serializers for chats, long-poll live home/chat streams, folder info, git
changes/diffs/staging/commits/push/pull, commit history/graph, file browser/preview, and
terminal operations gated by ``cfg.phone_terminal``.
"""

from __future__ import annotations

import time
from pathlib import Path

from codoh import pins
from codoh.engine.manager import lean
from codoh.engine.store import project_of
from codoh.machines import unmark

OUTPUT = 4000  # the end of a command's output
OPENED = 40000  # ... of one the phone asked for by opening its step
DIFF = 12000  # the start of a change
TEXT = 30000  # an answer or a message
CHATS = 30
NO_CODOH = "Codoh isn't available on the computer right now."
NO_FOLDER = "That folder isn't one of Codoh's (or isn't there any more)."
WAIT_MAX = 25.0  # a long poll answers after this long without a change
HOME_STEP = 0.4  # while something streams, the list is looked at this often at most
HOME_LOOK = 2.0  # ... and this often for what changes without a word (a folder)
NO_TERMINAL = (
    'The terminal needs "Allow terminal from phone" on: Settings → Phone App on your computer.'
)

KEEP = {
    "user": (
        "text",
        "route",
        "route_by",
        "state",
        "reaction",
        "why",
        "mentions",
        "attachments",
        "react",
        "react_by",
    ),
    "side": ("parent", "text", "state", "tier", "sent"),
    "thread": ("parent", "quote", "spot", "talk", "gone", "opts"),
    "assistant": ("text", "by", "react"),
    "tool": (
        "kind_of",
        "title",
        "title_cut",
        "detail",
        "diff",
        "output",
        "output_size",
        "ok",
        "status",
    ),
    "approval": (
        "tool",
        "kind_of",
        "title",
        "detail",
        "diff",
        "description",
        "state",
        "answers",
        "suggestions",
        "notes",
        "path",
    ),
    "note": ("text", "queue_paused"),
    "error": ("text",),
    "done": ("seconds", "steps", "reacted"),
    "cloud": ("agent", "state", "url", "web", "branch", "commits", "stat", "needs", "quiet"),
    "copy": ("state", "files", "added", "removed", "view", "meets", "over"),
    "wait": ("text", "then", "on", "state", "clock"),
    "steps": ("run",),
    "step": (
        "n",
        "of",
        "kind_of",
        "task",
        "state",
        "seconds",
        "summary",
        "error",
        "name",
        "by",
        "round",
        "rounds",
        "speaker",
    ),
    "plan": ("text", "by", "agreed"),
}


def _cut(text, size: int, end: bool = False) -> str:
    text = str(text or "")
    if len(text) <= size:
        return text
    return "…" + text[-size:] if end else text[:size] + "…"


def slim(item: dict) -> dict:
    """One of a chat's items trimmed for mobile bandwidth."""
    kind = item.get("kind", "")
    out = {"id": item.get("id"), "kind": kind, "rev": item.get("rev", 0)}
    if item.get("section"):
        out["section"] = item["section"]
    for name in KEEP.get(kind, ("text",)):
        if name in item:
            out[name] = item[name]
    for name in ("text", "detail", "description", "title"):
        if name in out:
            out[name] = _cut(out[name], TEXT)
    if "output" in out:
        out["output"] = _cut(out["output"], OUTPUT, end=True)
    if "diff" in out:
        out["diff"] = _cut(out["diff"], DIFF)
    if "suggestions" in out:
        out["suggestions"] = bool(out["suggestions"])
    if kind == "approval" and item.get("tool") == "AskUserQuestion":
        questions = (item.get("input") or {}).get("questions") or []
        out["page"] = str((item.get("input") or {}).get("url") or "")  # a connector's, to open
        out["questions"] = [
            {
                "question": str(q.get("question", "")),
                "header": str(q.get("header", "")),
                "multi": bool(q.get("multiSelect")),
                "options": [
                    {"label": str(o.get("label", "")), "about": str(o.get("description", ""))}
                    for o in q.get("options") or []
                    if isinstance(o, dict)
                ],
            }
            for q in questions
            if isinstance(q, dict) and q.get("question")
        ]
    return out


def chats(state: dict, first: list[str] = ()) -> dict:
    """Codoh's chats (running first, then most recently updated) and known project folders.
    `first`: the pinned ones, which are always among them."""
    names = {m["id"]: m["name"] for m in state.get("machines") or []}
    can = {m["id"]: m.get("can") or [] for m in state.get("machines") or []}  # an older Codoh: less
    stored = state.get("archived") or {}
    found = sorted(
        [c for c in state.get("chats") or [] if c.get("kind") != "theme"],
        key=lambda c: (c["id"] not in first, not c.get("running"), -(c.get("updated") or 0)),
    )[:CHATS]
    return {
        "chats": [
            {
                "id": c.get("id"),
                "title": c.get("title") or "New chat",
                "folder": c.get("folder", ""),
                **({"project": c["project"]} if c.get("project") else {}),
                "where": Path(str(c.get("folder", ""))).name,
                "agent": c.get("agent", ""),
                "account": c.get("account", ""),
                "model": c.get("model", ""),
                "mode": c.get("mode", ""),
                "updated": c.get("updated") or 0,
                "running": bool(c.get("running")),
                "waiting": bool(c.get("waiting")),
                "unread": bool(c.get("unread")),
                "goes_on_at": c.get("goes_on_at") or 0,
                "later_at": c.get("later_at") or 0,
                "muted": bool(c.get("muted")),
                "export": not c.get("machine") or "export" in can.get(c["machine"], []),
                "copies": not c.get("machine") or "copy" in can.get(c["machine"], []),
                "mute": not c.get("machine") or "mute" in can.get(c["machine"], []),
                "title_by": c.get("title_by", ""),
                "undo": not c.get("machine") or "undelete" in can.get(c["machine"], []),
                "archive": not c.get("machine") or "archive" in can.get(c["machine"], []),
                **({"on": names.get(c["machine"], "")} if c.get("machine") else {}),
                **({"offline": True} if c.get("offline") else {}),
                **({"moved": c["moved"].get("name", "")} if c.get("moved") else {}),
            }
            for c in found
        ],
        "folders": [
            {
                "path": f.get("path", ""),
                "name": Path(str(f.get("path", ""))).name,
                "chats": sum(1 for c in state.get("chats") or [] if project_of(c) == f.get("path")),
                **({"on": names.get(f["machine"], "")} if f.get("machine") else {}),
                **({"general": True} if f.get("general") else {}),
                **({"defaults": f["defaults"]} if f.get("defaults") else {}),
                **({"archived": stored[f["path"]]} if stored.get(f.get("path")) else {}),
            }
            for f in state.get("folders") or []
            if f.get("exists", True)
        ],
        "accounts": {
            k: {"ready": bool((v or {}).get("ready")), "name": (v or {}).get("name", k)}
            for k, v in (state.get("accounts") or {}).items()
        },
        "default_account": state.get("default_account", ""),
        "limited": state.get("limited_text", ""),
        "archived": sum(stored.values()),
        **({"forbidden": state["forbidden"]} if state.get("forbidden") else {}),
        **(
            {
                "machines": _machines(state),
                "here": state.get("machine_name", ""),
                "spread": bool(state.get("auto_computers")),
            }
            if names
            else {}
        ),
    }


def _machines(state: dict) -> list[dict]:
    return [{**{k: m[k] for k in ("id", "name", "online")}, "search": "search" in m.get("can", []),
             "archive": "archive" in m.get("can", [])}
            for m in state["machines"]]  # fmt: skip


def home(codoh) -> dict:
    """Home view payload: chats, projects, live running status, and waiting approval cards."""
    layout = getattr(codoh, "layout", None)
    state = codoh.state()
    first = pins.pinned(layout, "chats") if layout else []
    out = chats(state, first)
    if layout:
        pins.arrange(layout, out)
    live = []
    for c in out["chats"]:
        if not c["running"]:
            continue
        now = codoh.glance(c["id"])
        if now is not None:
            live.append({"id": c["id"], **now, "needs": [slim(i) for i in now["needs"]]})
    out["live"] = live
    out["pulse"] = pulse(out)
    return out


def pulse(home_data: dict) -> str:
    """Fingerprint of home state changes for long-poll invalidation."""
    parts = [
        f"{c['id']}:{c['updated']}:{c['running']}:{c['waiting']}:{c['unread']}:{c['goes_on_at']}"
        f":{c['later_at']}:{c['muted']}"
        f":{c['title']}:{c.get('offline')}:{c.get('pinned')}"
        for c in home_data.get("chats") or []
    ]
    parts += [f"{x['id']}:{x['status']}:{len(x['needs'])}" for x in home_data.get("live") or []]
    parts += [f"{f.get('path', '')}:{f.get('pinned')}" for f in home_data.get("folders") or []]
    parts.append(str(home_data.get("archived")))
    parts += [f"{m['id']}:{m['name']}:{m['online']}" for m in home_data.get("machines") or []]
    return str(hash("|".join(parts)))


def home_wait(codoh, seen: str, seconds: float, sleep=time.sleep, clock=time.monotonic) -> dict:
    """Long-poll home view: returns immediately when changed since ``seen``, else after timeout."""
    end = clock() + max(0.0, min(float(seconds), WAIT_MAX))
    while True:
        known, began = codoh.news(), clock()
        found = home(codoh)
        if not seen or found["pulse"] != seen or clock() >= end:
            return {"ok": True, **found}
        codoh.news(known, min(HOME_LOOK, end - clock()))
        sleep(max(0.0, HOME_STEP - (clock() - began)))


def chat(
    codoh, chat_id: str, since: int, wait: float = 0.0, seen: str = "", outputs: bool = True
) -> dict:
    """A chat's slimmed items since ``since``. With ``wait`` it answers once anything about the
    chat changed since the answer with the mark ``seen``, or after ``WAIT_MAX``. ``outputs``:
    the steps' too (a page from before doesn't ask for them later)."""
    wait = min(float(wait or 0), WAIT_MAX)
    found = codoh.chat(chat_id, since, look=False, wait=wait, seen=seen)
    if not found.get("ok"):
        return found
    items = found.get("items") or []
    return {**found, "items": [slim(i if outputs else lean(i)) for i in items]}


def known_folder(codoh, folder: str) -> str:
    """Verify ``folder`` is one of Codoh's registered folders; raises LookupError otherwise."""
    state = codoh.state()
    # a project's, or where one of its chats works in its own copy
    paths = [f.get("path", "") for f in state.get("folders") or []]
    paths += [c.get("folder") or "" for c in state.get("chats") or [] if c.get("project")]
    if unmark(folder)[0]:  # on another computer, which looks again itself
        if folder in paths:
            return folder
        raise LookupError(NO_FOLDER)
    known = {str(Path(p)) for p in paths if p}
    path = str(Path(str(folder or "")))
    general = getattr(codoh, "no_project", None)
    if general and path in known and general.holds(path):  # made with its first chat
        return path
    if not folder or path not in known or not Path(path).is_dir():
        raise LookupError(NO_FOLDER)
    return path


def models(codoh, place: str = "") -> dict:
    """Models available per account, slimmed for mobile pickers. `place`: a chat or folder of
    another computer, which has its own."""
    groups = []
    found = codoh.models(where=place) if unmark(place)[0] else codoh.models()
    for g in found.get("accounts") or []:
        groups.append(
            {
                "account": g.get("account", ""),
                "agent": g.get("agent", ""),
                "name": g.get("name", ""),
                "ready": bool(g.get("ready")),
                "why": g.get("why", ""),
                "models": [
                    {
                        "id": m.get("id", ""),
                        "name": m.get("name", "") or m.get("id", ""),
                        # which efforts it takes, when its agent said
                        **{k: m[k] for k in ("efforts", "ids") if k in m},
                    }
                    for m in (g.get("models") or [])[:80]
                    if isinstance(m, dict)
                ],
            }
        )
    return {"ok": True, "accounts": groups}


def new_chat(
    codoh,
    folder: str,
    text: str,
    account: str = "",
    model: str = "",
    mode: str = "",
    own_copy: bool = False,
    effort: str | None = None,
    where: str = "",
) -> dict:
    """Create a new chat in a known Codoh folder and optionally send the opening prompt. With
    `own_copy` it works in its own copy of the project. `effort`: picked on the phone (""
    the model's own); None leaves the project's or the usual one. `where`: "local", "cloud",
    or "auto" ("" leaves the project's or global default)."""
    try:
        known_folder(codoh, folder)
    except LookupError as e:
        return {"ok": False, "error": str(e)}
    made = codoh.new_chat(str(folder), account=account, model=model, mode=mode)
    if not made.get("ok"):
        return made
    chat_id = made["chat"]["id"]
    if unmark(folder)[0]:  # another computer's: this one's list has it
        pins.hide(codoh.layout, str(folder), False)
    cfg: dict[str, str] = {}
    if effort is not None:  # before the first message, so it runs with it
        cfg["effort"] = effort
    if where and not own_copy:
        cfg["where"] = where
    elif own_copy:
        cfg["where"] = "local"
    if cfg:
        codoh.configure(chat_id, cfg)
    if own_copy:
        copied = codoh.copy_start(chat_id)
        if not copied.get("ok"):
            codoh.delete(chat_id)
            return copied
    sent = {}
    if text.strip():
        sent = codoh.send(chat_id, text, by_phone=True)
        if not sent.get("ok"):
            return {**sent, "chat": chat_id}
    moves = {"move": sent["move"]} if sent.get("move") else {}
    return {"ok": True, "chat": chat_id, "note": made.get("note", ""), **moves}


# ----- route helpers (server.py dispatches /api/codoh/* here) -----

GETS = (
    "/api/codoh",
    "/api/codoh/chat",
    "/api/codoh/output",
    "/api/codoh/models",
    "/api/codoh/usage",
    "/api/codoh/spending",
    "/api/codoh/commands",
    "/api/codoh/prompts",
    "/api/codoh/search",
    "/api/codoh/search_text",
    "/api/codoh/archived",
    "/api/codoh/later",
    "/api/codoh/find",
    "/api/codoh/changes",
    "/api/codoh/diff",
    "/api/codoh/picture",
    "/api/codoh/tree",
    "/api/codoh/file",
    "/api/codoh/log",
    "/api/codoh/show",
    "/api/codoh/folder",
    "/api/codoh/where",
    "/api/codoh/term/list",
    "/api/codoh/term/poll",
    "/api/codoh/term/runs",
    "/api/codoh/move_look",
    "/api/codoh/moving",
)
ROUTES = ("auto", "steer", "side", "after", "noted", "stop")
QUEUE_OPS = ("edit", "hold", "release", "move", "remove", "clear", "send_now", "resume")
GO_ON = ("now", "on", "off")
TERM_OPS = ("run", "stop", "clear", "new", "close", "script")


def _int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _float(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def get(codoh, route: str, query: dict, terminal_allowed: bool) -> dict:
    """Handle a GET under ``/api/codoh``.

    Raises ``LookupError`` for unknown folders and ``PermissionError`` for terminal access when
    ``terminal_allowed`` is False.
    """
    q = query.get
    if route == "/api/codoh":
        if q("wait"):
            return home_wait(codoh, str(q("pulse") or ""), _float(q("wait")))
        return {"ok": True, **home(codoh)}
    if route == "/api/codoh/chat":
        return chat(codoh, str(q("id") or ""), _int(q("since")), _float(q("wait")),
                    str(q("seen") or ""), outputs=not q("lean"))  # fmt: skip
    if route == "/api/codoh/output":  # a step was opened
        output = codoh.output(str(q("id") or ""), str(q("item") or ""))
        out = {"ok": True, "output": _cut(output, OPENED, end=True)}
        if q("title"):  # the whole of a long command too
            out["title"] = _cut(codoh.step_title(str(q("id") or ""), str(q("item") or "")), OPENED)
        return out
    if route == "/api/codoh/models":
        return models(codoh, str(q("place") or ""))
    if route == "/api/codoh/move_look":  # to another computer: what goes along
        return codoh.move_look(str(q("id") or ""), str(q("to") or ""))
    if route == "/api/codoh/moving":
        return {"ok": True, "jobs": codoh.moving()}
    if route == "/api/codoh/usage":  # the menu's Usage (story 293)
        return {"ok": True, **codoh.usage(bool(q("refresh")))}
    if route == "/api/codoh/spending":
        return {"ok": True, **codoh.spending_report(str(q("start") or ""), str(q("end") or ""))}
    if route == "/api/codoh/commands":  # the / menu (story 306)
        return {"ok": True, **codoh.commands(str(q("id") or ""))}
    if route == "/api/codoh/later":  # when a message can go
        return codoh.later_times(str(q("id") or ""))
    if route == "/api/codoh/archived":  # one computer's archive
        got = codoh.archived(*((str(q("machine")),) if q("machine") else ()))
        keys = ("id", "title", "folder", "agent", "updated")
        return {**got, "chats": [{k: c.get(k) for k in keys} for c in got.get("chats") or []]}
    if route == "/api/codoh/search":  # in every chat's messages, of one computer
        machine = (str(q("machine")),) if q("machine") else ()
        return codoh.search_chats(str(q("q") or ""), _float(q("before")), *machine)
    if route == "/api/codoh/prompts":
        return {"ok": True, "prompts": codoh.prompts.all()}
    if route.startswith("/api/codoh/term/"):
        if not terminal_allowed:
            raise PermissionError(NO_TERMINAL)
        chat_id = str(q("id") or "")
        if route == "/api/codoh/term/list":
            return codoh.term_list(chat_id)
        if route == "/api/codoh/term/runs":  # Run buttons (story 311)
            return codoh.runs(chat_id)
        return codoh.term_poll(chat_id, _int(q("since")), str(q("term") or ""))
    if route == "/api/codoh/where":
        if q("id"):
            return {"ok": True, **codoh.where_info(str(q("id") or ""))}
        folder = known_folder(codoh, str(q("folder") or ""))
        return {
            "ok": True,
            **codoh.where_preview(folder, str(q("account") or ""), str(q("model") or "")),
        }
    folder = known_folder(codoh, str(q("folder") or ""))
    repo = str(q("repo") or "")
    if route == "/api/codoh/folder":
        return codoh.folder_info(folder)
    if route == "/api/codoh/find":
        if q("all"):
            return codoh.paths(folder)
        return codoh.find_files(folder, str(q("q") or ""), min(_int(q("limit"), 40), 120))
    if route == "/api/codoh/search_text":
        return codoh.search_text(folder, str(q("q") or ""))
    if route == "/api/codoh/changes":
        finder = getattr(codoh, "changes", None)
        if not callable(finder):
            return codoh.git_op(folder, repo, "status", {})
        found = finder(folder, repo)
        if not found.get("ok"):
            return found
        active = str(found.get("active_repo") or "")
        st = codoh.git_op(folder, active, "status", {})
        return {**st, "repos": found.get("repos") or [], "active_repo": active}
    if route == "/api/codoh/diff":
        args = {"path": str(q("path") or ""), "staged": q("staged") == "1"}
        if q("commit"):
            return codoh.git_op(
                folder, repo, "commit_diff", {"ref": str(q("commit")), "path": args["path"]}
            )
        return codoh.git_op(folder, repo, "diff", args)
    if route == "/api/codoh/picture":  # a changed one, as it was and as it is
        args = {k: str(q(k) or "") for k in ("path", "orig")}
        args |= {"staged": q("staged") == "1", "ref": str(q("commit") or ""), "side": 1000}
        return codoh.git_op(folder, repo, "picture", args)
    if route == "/api/codoh/tree":
        return codoh.tree(folder, str(q("rel") or ""))
    if route == "/api/codoh/file":
        path = str(q("path") or "")
        how = str(q("as") or "")
        if how == "image":
            return codoh.read_image(folder, path)
        if how == "doc":
            return codoh.read_document(folder, path)
        return codoh.read_file(folder, path, max(1, _int(q("line"), 1)))  # the whole file
    if route == "/api/codoh/log":
        args = {
            "skip": _int(q("skip")),
            "limit": min(_int(q("limit"), 60), 200),
            "all": q("all") != "0",
            "search": str(q("search") or ""),
        }
        active = repo
        repos: list = []
        finder = getattr(codoh, "changes", None)
        # Looking for the repositories takes a moment: the page says when it has them already
        # (older commits, a search).
        if not active and callable(finder) and q("known") != "1":
            found = finder(folder, "")
            if found.get("ok"):
                repos = found.get("repos") or []
                active = str(found.get("active_repo") or "")
        done = codoh.git_op(folder, active, "log", args)
        return {**done, "repos": repos, "active_repo": active} if repos else done
    if route == "/api/codoh/show":
        return codoh.git_op(folder, repo, "show", {"ref": str(q("commit") or "")})
    raise KeyError(route)


def post(codoh, route: str, data: dict, terminal_allowed: bool) -> dict:
    """Handle a POST under ``/api/codoh`` (excluding send/answer/stop/new handled by server)."""
    d = data.get
    chat_id = str(d("id") or "")
    if route == "/api/codoh/configure":
        allowed = ("account", "model", "mode", "effort", "where")
        changes = {k: str(d(k)) for k in allowed if d(k) is not None}
        return codoh.configure(chat_id, changes)
    if route == "/api/codoh/cloud":
        return codoh.cloud_do(chat_id, str(d("action") or ""))
    if route == "/api/codoh/tidy":  # voice typing, tidied (story 294)
        return codoh.tidy_dictation(str(d("text") or "")[:20000], str(d("id") or ""))
    if route == "/api/codoh/improve":  # the message box's Improve button
        return codoh.improve_prompt(str(d("text") or "")[:20000], chat_id, str(d("quote") or ""))
    if route == "/api/codoh/when":  # a day in words the date field can't read
        return codoh.when_words(str(d("text") or "")[:200], str(d("now") or ""),
                                bool(d("day")), bool(d("past")))  # fmt: skip
    if route == "/api/codoh/rename":
        return codoh.rename(chat_id, str(d("title") or ""))
    if route == "/api/codoh/pin":  # a chat, or a project (its folder)
        folder = str(d("folder") or "")
        name = known_folder(codoh, folder) if folder else chat_id
        pins.pin(codoh.layout, "projects" if folder else "chats", name, bool(d("on")))
        return {"ok": True}
    if route == "/api/codoh/hide":  # a project, out of the list
        pins.hide(codoh.layout, known_folder(codoh, str(d("folder") or "")), bool(d("on")))
        return {"ok": True}
    if route == "/api/codoh/clear":  # /clear (story 306)
        return codoh.clear(chat_id)
    if route == "/api/codoh/move":
        files = [str(p) for p in d("private") or []] if isinstance(d("private"), list) else []
        how = "stop" if d("how") == "stop" else "wait"
        return codoh.move(chat_id, str(d("to") or ""), how, files)
    if route == "/api/codoh/move_cancel":
        return codoh.move_cancel(str(d("move") or ""))
    if route == "/api/codoh/move_stay":
        return codoh.move_stay(chat_id)
    if route == "/api/codoh/name":
        return codoh.name_with_ai(chat_id)
    if route == "/api/codoh/delete":
        return codoh.delete(chat_id)
    if route == "/api/codoh/later":  # a message for later, or something about one that waits
        if d("entry"):
            return codoh.later_do(chat_id, str(d("entry")), str(d("op") or ""), d("value"))
        files = [a for a in d("attachments") or [] if isinstance(a, dict)]
        return codoh.send_later(chat_id, str(d("text") or ""), _float(d("at")), files,
                                by_phone=True)  # fmt: skip
    if route == "/api/codoh/copy":  # a chat's own copy: made, or one of its buttons
        action = str(d("action") or "")
        if action == "install" and not terminal_allowed:  # it runs in the chat's terminal
            raise PermissionError(NO_TERMINAL)
        if action == "start":
            return codoh.copy_start(chat_id)
        if action == "fork":
            return codoh.copy_fork(chat_id, str(d("item") or ""))
        return codoh.copy_do(chat_id, action, d("value"))
    if route == "/api/codoh/box":  # something written in a box below an answer, or its button
        box = str(d("box") or "")
        if d("op"):
            return codoh.box_do(chat_id, box, str(d("op")))
        about = str(d("parent") or ""), str(d("quote") or ""), _int(d("spot"), -1)
        files = [a for a in d("attachments") or [] if isinstance(a, dict)] or None
        return codoh.box_ask(
            chat_id,
            box,
            str(d("text") or ""),
            *about,
            effort=str(d("effort") or ""),
            account=str(d("account") or ""),
            model=str(d("model") or ""),
            **({"attachments": files} if files else {}),  # an older Codoh elsewhere has none
        )
    if route == "/api/codoh/react":  # your emoji on an answer ("": taken back)
        return codoh.react_to(chat_id, str(d("item") or ""), str(d("emoji") or ""))
    if route == "/api/codoh/fork":  # a new chat with the conversation up to a message
        return codoh.fork(chat_id, str(d("item") or ""))
    if route == "/api/codoh/mute":
        return codoh.mute(chat_id, d("on") is not False)
    if route == "/api/codoh/archive":
        return codoh.archive(chat_id, d("on") is not False)
    if route == "/api/codoh/prompt":  # save one, or delete it (its id)
        if d("delete"):
            return codoh.prompts.delete(str(d("delete")))
        return codoh.prompts.save(d("prompt"))
    if route == "/api/codoh/undelete":
        return codoh.undelete(str(d("undo") or ""))
    if route == "/api/codoh/remove_project":
        return codoh.remove_project(known_folder(codoh, str(d("folder") or "")))
    if route == "/api/codoh/steps":
        return codoh.steps_action(chat_id, str(d("action") or ""))
    if route == "/api/codoh/queue":
        op, entry = str(d("op") or ""), str(d("entry") or "")
        if op not in QUEUE_OPS:
            raise ValueError("That isn't something the queue does.")
        files = d("attachments")  # only when the edit changed them
        if isinstance(files, list):
            files = [a for a in files if isinstance(a, dict)]
        else:
            files = None
        return {
            "edit": lambda: codoh.queue_edit(
                chat_id, entry, str(d("text") or ""), *([] if files is None else [files])
            ),
            "hold": lambda: codoh.queue_hold(chat_id, entry, True),
            "release": lambda: codoh.queue_hold(chat_id, entry, False),
            "move": lambda: codoh.queue_move(chat_id, entry, _int(d("index"))),
            "remove": lambda: codoh.queue_remove(chat_id, entry),
            "clear": lambda: codoh.queue_clear(chat_id),
            "send_now": lambda: codoh.queue_send_now(chat_id, entry),
            "resume": lambda: codoh.queue_resume(chat_id),
        }[op]()
    if route == "/api/codoh/go_on":  # a used-up limit's card
        how = str(d("how") or "")
        if how not in GO_ON:
            raise ValueError("Now, when the limit resets, or not by itself.")
        return codoh.go_on(chat_id, how)
    if route == "/api/codoh/route":
        return codoh.reroute(chat_id, str(d("item") or ""), str(d("route") or ""))
    if route == "/api/codoh/side":
        how = str(d("how") or "")
        if how not in ("tell", "ask"):
            raise ValueError("Tell it, or ask it.")
        return codoh.side_to_agent(chat_id, str(d("card") or ""), how)
    if route == "/api/codoh/attach":
        return codoh.attach_data(
            chat_id,
            str(d("name") or "file"),
            str(d("data") or ""),
            str(d("mime") or ""),
        )
    if route == "/api/codoh/git":
        folder = known_folder(codoh, str(d("folder") or ""))
        args = d("args") if isinstance(d("args"), dict) else {}
        return codoh.git_op(folder, str(d("repo") or ""), str(d("op") or ""), args)
    if route == "/api/codoh/term":
        if not terminal_allowed:
            raise PermissionError(NO_TERMINAL)
        op, term = str(d("op") or ""), str(d("term") or "")
        if op not in TERM_OPS:
            raise ValueError("That isn't something the terminal does.")
        return {
            "run": lambda: codoh.term_run(chat_id, str(d("command") or ""), term),
            "stop": lambda: codoh.term_stop(chat_id, term),
            "clear": lambda: codoh.term_clear(chat_id, term),
            "new": lambda: codoh.term_new(chat_id, str(d("name") or "")),
            "close": lambda: codoh.term_close(chat_id, term),
            "script": lambda: codoh.run_start(chat_id, str(d("key") or "")),
        }[op]()
    raise KeyError(route)
