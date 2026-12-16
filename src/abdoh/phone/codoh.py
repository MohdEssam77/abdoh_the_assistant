"""Codoh from the phone (ABDOH_EPIC_11.md, 2.5; rebuilt in ABDOH_EPIC_17.md, stories 241-242):
its chats, a chat's messages and cards live (long polls), sending it instructions on story 240's
routes, answering what it asks, new chats with a model and a mode, and the workspace: Changes
(source control), Files, History and the Terminal (only with `phone_control` on).

It's the app's one Codoh (codoh.manager.shared), so the phone and the window show the same
chats. What the phone gets is trimmed: it needn't load a command's 20,000 characters of output
to show its last lines. Messages sent from here are the phone's (`by_phone`): what the chat
needs and when it's done is told to the phone, not said out loud on the computer.
"""

import time
from pathlib import Path

OUTPUT = 4000  # the end of a command's output
DIFF = 12000  # the start of a change
TEXT = 30000  # an answer or a message
CHATS = 30
NO_CODOH = "Codoh isn't available on the computer right now."
NO_FOLDER = "That folder isn't one of Codoh's (or isn't there any more)."
WAIT_MAX = 25.0  # a long poll answers after this long without a change
WAIT_STEP = 0.2
NO_CONTROL = (
    'The terminal needs "Control the computer from the phone" on: Settings → Phone on your '
    "computer."
)
KEEP = {
    "user": ("text", "route", "route_by", "state", "reaction", "why", "mentions", "attachments"),
    "side": ("parent", "text", "state", "tier", "sent"),
    "assistant": ("text", "by"),
    "tool": ("kind_of", "title", "detail", "diff", "output", "ok", "status"),
    "approval": ("tool", "kind_of", "title", "detail", "diff", "description", "state",
                 "answers", "suggestions", "notes", "path"),
    "note": ("text", "queue_paused"),
    "error": ("text",),
    "done": ("seconds", "steps"),
    "steps": ("run",),
    "step": ("n", "of", "kind_of", "task", "state", "seconds", "summary", "error", "name", "by",
             "round", "rounds", "speaker"),
    "plan": ("text", "by", "agreed"),
}  # fmt: skip


def _cut(text, size: int, end: bool = False) -> str:
    text = str(text or "")
    if len(text) <= size:
        return text
    return "…" + text[-size:] if end else text[:size] + "…"


def slim(item: dict) -> dict:
    """One of a chat's items as the phone shows it."""
    kind = item.get("kind", "")
    out = {"id": item.get("id"), "kind": kind, "rev": item.get("rev", 0)}
    if item.get("section"):
        out["section"] = item["section"]  # under a step (codoh/steps.py)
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
        out["suggestions"] = bool(out["suggestions"])  # only whether "Always" can be offered
    if kind == "approval" and item.get("tool") == "AskUserQuestion":
        questions = (item.get("input") or {}).get("questions") or []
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


def chats(state: dict) -> dict:
    """Codoh's chats (running first, then the latest) and its folders."""
    found = sorted(
        state.get("chats") or [],
        key=lambda c: (not c.get("running"), -(c.get("updated") or 0)),
    )[:CHATS]
    return {
        "chats": [
            {
                "id": c.get("id"),
                "title": c.get("title") or "New chat",
                "folder": c.get("folder", ""),
                "where": Path(str(c.get("folder", ""))).name,
                "agent": c.get("agent", ""),
                "account": c.get("account", ""),
                "model": c.get("model", ""),
                "mode": c.get("mode", ""),
                "updated": c.get("updated") or 0,
                "running": bool(c.get("running")),
                "waiting": bool(c.get("waiting")),
                "title_by": c.get("title_by", ""),
            }
            for c in found
        ],
        "folders": [
            {
                "path": f.get("path", ""),
                "name": Path(str(f.get("path", ""))).name,
                "chats": sum(
                    1 for c in state.get("chats") or [] if c.get("folder") == f.get("path")
                ),  # fmt: skip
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
    }


def home(codoh) -> dict:
    """Home: the chats and projects, with what each running chat does and the cards that wait
    for the user (answered right there)."""
    out = chats(codoh.state())
    live = []
    for c in out["chats"]:
        if not c["running"]:
            continue
        got = codoh.chat(c["id"], 0, look=False)
        if not got.get("ok"):
            continue
        needs = [slim(i) for i in got.get("items") or []
                 if i.get("kind") == "approval" and i.get("state") == "waiting"]  # fmt: skip
        live.append({"id": c["id"], "status": got.get("status", ""),
                     "seconds": got.get("seconds", 0), "needs": needs})  # fmt: skip
    out["live"] = live
    out["pulse"] = pulse(out)
    return out


def pulse(home_data: dict) -> str:
    """What changes when home should be drawn again."""
    parts = [f"{c['id']}:{c['updated']}:{c['running']}:{c['waiting']}:{c['title']}"
             for c in home_data.get("chats") or []]  # fmt: skip
    parts += [f"{x['id']}:{x['status']}:{len(x['needs'])}" for x in home_data.get("live") or []]
    parts += [f.get("path", "") for f in home_data.get("folders") or []]
    return str(hash("|".join(parts)))


def home_wait(codoh, seen: str, seconds: float, sleep=time.sleep, clock=time.monotonic) -> dict:
    """Home as a long poll: at once when it changed since `seen`, else when it changes, or
    after `seconds`."""
    end = clock() + max(0.0, min(float(seconds), WAIT_MAX))
    while True:
        found = home(codoh)
        if not seen or found["pulse"] != seen or clock() >= end:
            return {"ok": True, **found}
        sleep(WAIT_STEP * 2)


def chat(codoh, chat_id: str, since: int, wait: float = 0.0, sleep=time.sleep,
         clock=time.monotonic) -> dict:  # fmt: skip
    """A chat's items since `since`, slimmed. `wait`: a long poll, answered as soon as the chat
    changes (or after `wait` seconds, 25 at most)."""
    end = clock() + max(0.0, min(float(wait or 0), WAIT_MAX))
    while True:
        found = codoh.chat(chat_id, since, look=False)
        if not found.get("ok"):
            return found
        if since <= 0 or found.get("rev", 0) > since or clock() >= end:
            break
        sleep(WAIT_STEP)
    return {**found, "items": [slim(i) for i in found.get("items") or []]}


def known_folder(codoh, folder: str) -> str:
    """`folder` when it's one of Codoh's folders, else PhoneError's message is raised."""
    known = {str(Path(f.get("path", ""))) for f in codoh.state().get("folders") or []}
    path = str(Path(str(folder or "")))
    if not folder or path not in known or not Path(path).is_dir():
        raise LookupError(NO_FOLDER)
    return path


def models(codoh) -> dict:
    """The models a chat can use, per account, slimmed (no prices, no ids it won't need)."""
    groups = []
    for g in codoh.models().get("accounts") or []:
        groups.append({
            "account": g.get("account", ""), "agent": g.get("agent", ""), "name": g.get("name", ""),
            "ready": bool(g.get("ready")), "why": g.get("why", ""),
            "models": [{"id": m.get("id", ""), "name": m.get("name", "") or m.get("id", "")}
                       for m in (g.get("models") or [])[:80] if isinstance(m, dict)],
        })  # fmt: skip
    return {"ok": True, "accounts": groups}


def new_chat(codoh, folder: str, text: str, account: str = "", model: str = "",
             mode: str = "") -> dict:  # fmt: skip
    """A new chat, only in one of the folders Codoh already knows (the phone offers those),
    with a model and a mode when they're picked."""
    known = {str(Path(f.get("path", ""))) for f in codoh.state().get("folders") or []}
    if not Path(str(folder or "")).is_dir() or str(Path(str(folder))) not in known:
        return {"ok": False, "error": NO_FOLDER}
    made = codoh.new_chat(str(folder), account=account, model=model, mode=mode)
    if not made.get("ok"):
        return made
    chat_id = made["chat"]["id"]
    if text.strip():
        sent = codoh.send(chat_id, text, by_phone=True)
        if not sent.get("ok"):
            return {**sent, "chat": chat_id}
    return {"ok": True, "chat": chat_id}


# ----- the routes (server.py hands /api/codoh/* here) -----

GETS = ("/api/codoh", "/api/codoh/chat", "/api/codoh/models", "/api/codoh/find",
        "/api/codoh/changes", "/api/codoh/diff", "/api/codoh/tree", "/api/codoh/file",
        "/api/codoh/log", "/api/codoh/show", "/api/codoh/folder", "/api/codoh/term/list",
        "/api/codoh/term/poll")  # fmt: skip
ROUTES = ("auto", "steer", "side", "after", "noted", "stop")
QUEUE_OPS = ("edit", "hold", "release", "move", "remove", "clear", "send_now", "resume")
TERM_OPS = ("run", "stop", "clear", "new", "close")
FILE_LINES = 400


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


def get(codoh, route: str, query: dict, control: bool) -> dict:
    """A GET under /api/codoh. LookupError: an unknown folder; PermissionError: the terminal
    without `phone_control`."""
    q = query.get
    if route == "/api/codoh":
        if q("wait"):
            return home_wait(codoh, str(q("pulse") or ""), _float(q("wait")))
        return {"ok": True, **home(codoh)}
    if route == "/api/codoh/chat":
        return chat(codoh, str(q("id") or ""), _int(q("since")), _float(q("wait")))
    if route == "/api/codoh/models":
        return models(codoh)
    if route.startswith("/api/codoh/term/"):
        if not control:
            raise PermissionError(NO_CONTROL)
        chat_id = str(q("id") or "")
        if route == "/api/codoh/term/list":
            return codoh.term_list(chat_id)
        return codoh.term_poll(chat_id, _int(q("since")), str(q("term") or ""))
    folder = known_folder(codoh, str(q("folder") or ""))
    repo = str(q("repo") or "")
    if route == "/api/codoh/folder":
        return codoh.folder_info(folder)
    if route == "/api/codoh/find":
        if q("all"):
            return codoh.paths(folder)
        return codoh.find_files(folder, str(q("q") or ""), min(_int(q("limit"), 40), 120))
    if route == "/api/codoh/changes":
        return codoh.git_op(folder, repo, "status", {})
    if route == "/api/codoh/diff":
        args = {"path": str(q("path") or ""), "staged": q("staged") == "1"}
        if q("commit"):  # a file of a commit (History)
            return codoh.git_op(folder, repo, "commit_diff",
                                {"ref": str(q("commit")), "path": args["path"]})  # fmt: skip
        return codoh.git_op(folder, repo, "diff", args)
    if route == "/api/codoh/tree":
        return codoh.tree(folder, str(q("rel") or ""))
    if route == "/api/codoh/file":
        path = str(q("path") or "")
        how = str(q("as") or "")
        if how == "image":
            return codoh.read_image(folder, path)
        if how == "doc":
            return codoh.read_document(folder, path)
        return codoh.read_file(folder, path, max(1, _int(q("line"), 1)),
                               min(_int(q("limit"), FILE_LINES), 2000))  # fmt: skip
    if route == "/api/codoh/log":
        args = {"skip": _int(q("skip")), "limit": min(_int(q("limit"), 60), 200),
                "all": q("all") != "0", "search": str(q("search") or "")}  # fmt: skip
        return codoh.git_op(folder, repo, "log", args)
    if route == "/api/codoh/show":
        return codoh.git_op(folder, repo, "show", {"ref": str(q("commit") or "")})
    raise KeyError(route)


def post(codoh, route: str, data: dict, control: bool) -> dict:
    """A POST under /api/codoh (send, answer, stop and new are the server's: they tell the hub
    which phone the chat is for)."""
    d = data.get
    chat_id = str(d("id") or "")
    if route == "/api/codoh/configure":
        changes = {k: str(d(k)) for k in ("account", "model", "mode", "effort") if d(k) is not None}
        return codoh.configure(chat_id, changes)
    if route == "/api/codoh/rename":
        return codoh.rename(chat_id, str(d("title") or ""))
    if route == "/api/codoh/name":
        return codoh.name_with_ai(chat_id)
    if route == "/api/codoh/delete":
        return codoh.delete(chat_id)
    if route == "/api/codoh/remove_project":
        return codoh.remove_project(known_folder(codoh, str(d("folder") or "")))
    if route == "/api/codoh/queue":
        op, entry = str(d("op") or ""), str(d("entry") or "")
        if op not in QUEUE_OPS:
            raise ValueError("That isn't something the queue does.")
        return {
            "edit": lambda: codoh.queue_edit(chat_id, entry, str(d("text") or "")),
            "hold": lambda: codoh.queue_hold(chat_id, entry, True),
            "release": lambda: codoh.queue_hold(chat_id, entry, False),
            "move": lambda: codoh.queue_move(chat_id, entry, _int(d("index"))),
            "remove": lambda: codoh.queue_remove(chat_id, entry),
            "clear": lambda: codoh.queue_clear(chat_id),
            "send_now": lambda: codoh.queue_send_now(chat_id, entry),
            "resume": lambda: codoh.queue_resume(chat_id),
        }[op]()
    if route == "/api/codoh/route":
        return codoh.reroute(chat_id, str(d("item") or ""), str(d("route") or ""))
    if route == "/api/codoh/side":
        how = str(d("how") or "")
        if how not in ("tell", "ask"):
            raise ValueError("Tell it, or ask it.")
        return codoh.side_to_agent(chat_id, str(d("card") or ""), how)
    if route == "/api/codoh/attach":
        return codoh.attach_data(chat_id, str(d("name") or "file"), str(d("data") or ""),
                                 str(d("mime") or ""))  # fmt: skip
    if route == "/api/codoh/git":
        folder = known_folder(codoh, str(d("folder") or ""))
        args = d("args") if isinstance(d("args"), dict) else {}
        return codoh.git_op(folder, str(d("repo") or ""), str(d("op") or ""), args)
    if route == "/api/codoh/term":
        if not control:
            raise PermissionError(NO_CONTROL)
        op, term = str(d("op") or ""), str(d("term") or "")
        if op not in TERM_OPS:
            raise ValueError("That isn't something the terminal does.")
        return {
            "run": lambda: codoh.term_run(chat_id, str(d("command") or ""), term),
            "stop": lambda: codoh.term_stop(chat_id, term),
            "clear": lambda: codoh.term_clear(chat_id, term),
            "new": lambda: codoh.term_new(chat_id, str(d("name") or "")),
            "close": lambda: codoh.term_close(chat_id, term),
        }[op]()
    raise KeyError(route)
