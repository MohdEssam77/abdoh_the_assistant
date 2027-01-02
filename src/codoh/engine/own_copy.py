"""A chat and its own copy of the project (ABDOH_EPIC_27.md, stories 371 and 372): when it's made,
what the page shows of it, and what its buttons do. copies.py does the work with git.

The chat keeps `project` (where it belongs), `folder` (where it works: in the copy) and

    copy: {id, root, path, branch, base, brought,
           state: "making" | "failed" (`error` says why) | "ready",
           offer: {files, packages}: what git doesn't have, until it's copied or let go,
           open: [files where both changed the same places],
           told: [the agents' sessions that know they work in a copy]}

A copy that isn't needed any more is written down first (copies.json) and removed in the
background; what Windows still holds is tried again by the tidy loop.
"""

import logging
import threading
from pathlib import Path

from abdoh_core.files import read_saved
from codoh.engine import checkpoints, copies, no_project, project_config
from codoh.engine.copies import CopyError
from codoh.engine.store import _write, project_of

log = logging.getLogger(__name__)

GONE = "That chat is gone."
NO_COPY = "This chat has no copy of its own."
WORKING = "It's still working. Wait until it's done, or stop it."
BUSY = "One moment: the copy is being looked at."
CUT = "Codoh was closed while the copy was made."
FIRST = "Its own copy couldn't be made: try again, or let it work in your project."
NOT_AWAY = (
    "This chat works in its own copy. Bring its work into your project and throw the copy away, "
    "then it can go."
)
LOST = "Its own copy isn't there any more, so this chat goes on in your project."
HOME = "Its own copy is gone. This chat goes on in your project."
MEETS = (
    "You changed the same places in your project, so nothing was put in. The chat can sort it out."
)
TOLD = (
    "\n\n(You work in this chat's own copy of the project: {path}, on its own Git branch. The "
    "original is {root}: never change anything there. The user brings your changes into it with "
    "one click, so don't merge or push to do that, and stay on this branch. Files Git ignores, "
    "like installed packages, may be missing here.)"
)
SORT = (
    "My project changed in the same places as your work, so I merged it into your copy. Please "
    "sort these out, so that both my changes and yours still work:\n{files}\n"
    "Then check that no conflict markers are left."
)
MARKED = "has both versions between Git's conflict markers (HEAD is yours, the other one is mine)"
WHOLE = "is your version now; mine is `git show {theirs}:{name}`"


class OwnCopies:
    def __init__(self, manager, room: Path):
        self.m = manager
        self.room = Path(room)
        self._making: set[str] = set()  # chats whose copy is being made now
        self._busy: set[str] = set()  # chats whose copy a button works on
        self._lock = threading.Lock()
        self._going = manager.store.root / "copies.json"  # copies still to be removed
        self._removing = threading.Lock()
        self.background = lambda work: threading.Thread(
            target=work, name="codoh-copy", daemon=True
        ).start()  # tests run it at once

    # ----- what the page needs -----

    def shown(self, data: dict) -> dict | None:
        """A chat's copy for the page and the phone: {state, error, offer, open, branch}."""
        copy = data.get("copy")
        if not copy:
            return None
        state, error = copy.get("state"), copy.get("error", "")
        if state == "making" and data.get("id") not in self._making:
            state, error = "failed", CUT
        offer = copy.get("offer") or {}
        return {"state": state, "error": error, "offer": offer, "open": copy.get("open") or [],
                "branch": copy.get("branch", "")}  # fmt: skip

    def why_not(self, data: dict) -> str:
        """Why this chat can't have a copy of its own ("": it can)."""
        if data.get("copy"):
            return "This chat has its own copy already."
        if data.get("theme"):
            return "A theme's chat works in the themes folder."
        if self.m.no_project.only_here(data.get("folder") or ""):
            return no_project.ONLY_HERE
        return copies.why_not(data.get("folder") or "")

    def waits(self, data: dict) -> str:
        """Whether a message has to wait for the copy: "making", "failed" or "" (it can go)."""
        shown = self.shown(data) if data.get("copy") else None
        return shown["state"] if shown and shown["state"] != "ready" else ""

    # ----- making one -----

    def start(self, chat_id: str) -> dict:
        """This chat works in its own copy from now on: one nothing was said in yet, or again
        after it didn't work."""
        chat = self.m._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": GONE}
        data = chat.data
        again = self.waits(data) == "failed"
        cant = "" if again else self.why_not(data)
        if cant:
            return {"ok": False, "error": cant}
        if not again and any(i.get("kind") == "user" for i in chat.items):
            return {"ok": False, "error": "This chat has begun: fork it into its own copy."}
        with chat.lock:
            if chat.running:
                return {"ok": False, "error": WORKING}
            old = data.get("copy") or {}
            if (self.waits(data) != "failed") if again else old:  # pressed twice
                return {"ok": False, "error": "This chat gets its own copy already."}
            chat.paused = chat.paused and not again  # what waited for it goes when it's there
            self._begin(chat, project_of(data), {"fork": old.get("fork")})
        if old.get("path"):  # what a cut one left
            self.let_go(old)
        self._make_soon(chat)
        return {"ok": True, "chat": chat.summary()}

    def fork(self, chat_id: str, item_id: str = "") -> dict:
        """ "Go on in its own copy": a new chat with what was said, which works there. This one
        stays as it is (an agent's session belongs to its folder)."""
        chat = self.m._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": GONE}
        like = self._ready(chat)
        cant = copies.why_not(project_of(chat.data) if like else chat.data.get("folder") or "")
        return {"ok": False, "error": cant} if cant else self.m.fork(chat_id, item_id, own=True)

    def forked(self, chat, source: dict) -> None:
        """A fork that gets its own copy: of the project, or of the copy its chat works in."""
        like = source.get("copy") if (source.get("copy") or {}).get("state") == "ready" else None
        with chat.lock:
            self._begin(chat, project_of(source), {"fork": like or True})
        self._make_soon(chat)

    def _begin(self, chat, project: str, more: dict) -> None:
        data = chat.data
        self._making.add(data["id"])
        data.update(project=project, folder=project, copy={"state": "making", **more})
        if data.get("where") != "local":
            data["where"] = "local"
        proc, chat.proc = chat.proc, None
        if proc is not None:
            proc.close()  # an agent that waits in the project: it starts again in the copy
        chat.bump()
        self.m._save(chat, touch=False)

    def _make_soon(self, chat) -> None:
        self.background(lambda: self._make(chat))

    def _make(self, chat) -> None:
        chat_id, data = chat.data["id"], chat.data
        project, fork = data["project"], data["copy"].get("fork")
        like = fork if isinstance(fork, dict) else None

        def begun(copy: dict) -> None:  # so that a cut one can be removed
            with chat.lock:
                data["copy"].update(copy)
                self.m._save(chat, touch=False)

        try:
            copy, folder = copies.make(project, self.room, begun, like)
            files = copies.missing(copy)
            packages = self._set_up(chat, copy) or copies.packages(project, folder)
        except (CopyError, OSError) as e:
            log.warning("Codoh: a copy couldn't be made: %s", e)
            words = str(e) if isinstance(e, CopyError) else f"{e.strerror or e}"
            with chat.lock:
                data["copy"] = {"state": "failed", "error": words, "fork": fork}
                self._making.discard(chat_id)
                self._told(chat)
            return
        except Exception:
            log.exception("Codoh: a copy couldn't be made")
            with chat.lock:
                data["copy"] = {"state": "failed", "error": "The log says why.", "fork": fork}
                self._making.discard(chat_id)
                self._told(chat)
            return
        with chat.lock:
            self._making.discard(chat_id)
            if chat.gone:  # deleted meanwhile
                self.let_go(copy)
                return
            offer = {"files": files, "packages": packages} if files or packages else {}
            data["copy"] = {**copy, "state": "ready", "offer": offer}
            data["folder"] = str(folder)
            if fork:
                self._paths(chat, like["path"] if like else copy["root"], copy["path"])
            self._told(chat)
        log.info("Codoh: a chat works in its own copy of %s", Path(project).name)
        self.m._drain_if_idle(chat_id)  # what was sent meanwhile goes now

    def _set_up(self, chat, copy: dict) -> str:
        """The project's own setup for a copy (codoh.json): run when you allowed these commands
        for it, else given back as one line, for the copy's Install button."""
        commands = project_config.load(copy["root"])["setup"]
        if not commands:
            return ""
        if not self.m.trusted.allows(copy["root"], commands):
            return project_config.as_one(commands)
        failed = [r for r in project_config.run_setup_hooks(copy["path"], commands) if not r["ok"]]
        with chat.lock:
            text = "Set the copy up: " + ", ".join(f"`{c}`" for c in commands)
            if failed:
                text = (
                    f"The copy's setup stopped at `{failed[0]['command']}`:\n{failed[0]['output']}"
                )
            chat.add("note", text=text)
        return project_config.as_one(commands) if failed else ""

    def _told(self, chat) -> None:
        chat.bump()
        self.m._save(chat, touch=False)
        self.m._chat_changed()

    @staticmethod
    def _paths(chat, old: str, new: str) -> None:
        """The file links in what was said open where the chat works now."""
        from codoh.engine.moving import elsewhere

        old, new = str(Path(old)), str(Path(new))
        for item in chat.items:
            now = elsewhere(item, old, new)
            if now != item:
                item.update(now)
                chat.bump(item)

    # ----- the first message, and the agent -----

    def note(self, chat) -> str:
        """What its agent is told once: that it works in a copy ("" when it knows)."""
        copy = self._ready(chat)
        if copy is None or chat.key in copy.setdefault("told", []):
            return ""
        copy["told"].append(chat.key)
        return TOLD.format(path=copy["path"], root=copy["root"])

    def untold(self, chat) -> None:
        """That message didn't reach it: the next one tells it."""
        copy = self._ready(chat)
        if copy is not None and chat.key in copy.get("told", []):
            copy["told"].remove(chat.key)

    @staticmethod
    def _ready(chat) -> dict | None:
        copy = chat.data.get("copy")
        return copy if copy and copy.get("state") == "ready" else None

    def mend(self, chat) -> None:
        """A copy whose folder somebody removed: the chat goes on in the project (its lock is
        held)."""
        copy = self._ready(chat)
        project = project_of(chat.data)
        if copy is not None and not Path(copy["path"]).is_dir() and Path(project).is_dir():
            self._go_home(chat, LOST)
            self.let_go(copy)

    # ----- its work -----

    def after_reply(self, chat) -> None:
        """A reply ended (the chat's lock is held): the card with what's new in the copy, always
        the last one."""
        copy = self._ready(chat)
        if copy is None:
            return
        try:
            found = copies.look(copy)
        except CopyError as e:
            log.info("Codoh: couldn't look at a chat's copy: %s", e)
            return
        copy["open"] = copies.still_open(copy, copy.get("open") or [])
        self._card(chat, found)

    def _card(self, chat, found: dict | None = None, state: str = "ready", **more) -> dict | None:
        """The card as it is now; the one before it goes ("old": a page that has it hides it)."""
        for item in [i for i in chat.items if i.get("kind") == "copy" and i["state"] == "old"]:
            chat.items.remove(item)
            chat.by_id.pop(item["id"], None)
        last = next((i for i in reversed(chat.items) if i.get("kind") == "copy"
                     and i["state"] in ("ready", "meets")), None)  # fmt: skip
        if last is not None:
            last["state"] = "old"
            chat.bump(last)
        if found is None or not found["files"]:
            return None
        about = {"files": len(found["files"]), "names": found["files"][:200],
                 "added": found["added"], "removed": found["removed"],
                 "view": found["view"], "head": found["head"]}  # fmt: skip
        return chat.add("copy", state=state, **about, **more)

    def do(self, chat_id: str, action: str, value=None) -> dict:
        """A button of the copy: "bring", "undo", "sort", "throw" (`value`: also what isn't
        brought in yet), "files", "install", "skip" (the offer), "here" (no copy after all) or
        "look"."""
        chat = self.m._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": GONE}
        if gone := chat.elsewhere():
            return {"ok": False, "error": gone}
        if action == "here":
            return self._work_here(chat)
        copy = self._ready(chat)
        work = {"bring": self._bring, "undo": self._undo, "sort": self._sort, "look": self._look,
                "throw": self._throw, "files": self._files, "install": self._install,
                "skip": self._skip}.get(action)  # fmt: skip
        if copy is None or work is None:
            return {"ok": False, "error": NO_COPY}
        if chat.running and action in ("bring", "undo", "sort", "throw"):
            return {"ok": False, "error": WORKING}
        with self._lock:
            if chat_id in self._busy:
                return {"ok": False, "error": BUSY}
            self._busy.add(chat_id)
        try:
            return work(chat, copy, value)
        except CopyError as e:
            return {"ok": False, "error": str(e)}
        except OSError as e:
            return {"ok": False, "error": f"That didn't work: {e.strerror or e}"}
        finally:
            self._busy.discard(chat_id)

    def _look(self, chat, copy: dict, _value) -> dict:
        found = copies.look(copy)
        return {"ok": True, "files": len(found["files"]), "names": found["files"][:200],
                "view": found["view"]}  # fmt: skip

    def _bring(self, chat, copy: dict, _value) -> dict:
        found = copies.look(copy)
        if not found["files"]:
            return {"ok": False, "error": "There's nothing new in the copy."}
        copy["open"] = copies.still_open(copy, copy.get("open") or [])
        if copy["open"]:
            return {"ok": False, "error": f"Both versions are still in {_names(copy['open'])}."}
        before = copy.get("brought", "")
        ref = f"{checkpoints.PREFIX}/{chat.data['id']}/bring-{len(chat.items)}"
        try:
            new = copies.bring(copy, found["head"], ref)
        except CopyError as e:
            if not e.files:
                raise
            with chat.lock:
                self._card(chat, found, "meets", meets=e.files[:200])
                self._told(chat)
            return {"ok": False, "meets": e.files[:200], "error": MEETS}
        with chat.lock:
            copy.update(new)
            card = self._card(chat, found, "brought", before=before)
            self._told(chat)
        self.m._paths_cache.pop(str(Path(chat.data["project"])), None)
        log.info("Codoh: %d files of a copy are in the project", len(found["files"]))
        return {"ok": True, "files": len(found["files"]), "item": card["id"]}

    def _undo(self, chat, copy: dict, _value) -> dict:
        """What was brought in last goes out of the project again."""
        card = next((i for i in reversed(chat.items) if i.get("kind") == "copy"
                     and i["state"] == "brought"), None)  # fmt: skip
        if card is None or card["head"] != copy.get("brought"):
            return {"ok": False, "error": "That can't be undone any more."}
        new = copies.take_back(copy, card.get("before", ""), card["head"])
        with chat.lock:
            copy.update(new)
            card["state"] = "old"
            chat.bump(card)
            self._card(chat, copies.look(copy))
            self._told(chat)
        return {"ok": True}

    def _sort(self, chat, copy: dict, _value) -> dict:
        """Your project as it is now is merged into the copy, and the agent gets what's open."""
        met = copies.meet(copy)
        with chat.lock:
            copy.update(met)
            self._told(chat)
        if not met["open"]:  # git could do it alone
            return self._bring(chat, copy, None)
        marked = set(copies.still_open(copy, met["open"]))
        lines = [f"- {n} {MARKED if n in marked else WHOLE.format(theirs=met['brought'], name=n)}"
                 for n in met["open"]]  # fmt: skip
        with chat.lock:
            self._card(chat)  # the next reply ends with a new one
        sent = self.m.send(chat.data["id"], SORT.format(files="\n".join(lines)))
        return {**sent, "sorting": len(met["open"])}

    # ----- what git doesn't have -----

    def _files(self, chat, copy: dict, _value) -> dict:
        n = copies.take_along(copy, (copy.get("offer") or {}).get("files") or [])
        self._offer(chat, copy, "files")
        return {"ok": True, "files": n}

    def _install(self, chat, copy: dict, _value) -> dict:
        command = (copy.get("offer") or {}).get("packages")
        if not command:
            return {"ok": False, "error": "There's nothing to install."}
        made = self.m.term_new(chat.data["id"], "Install")
        if not made.get("ok"):
            return made
        term_id = made["terminal"]["id"]
        result = self.m.term_run(chat.data["id"], command, term_id)
        self._offer(chat, copy, "packages")
        return {**result, "term_id": term_id}

    def _skip(self, chat, copy: dict, value) -> dict:
        self._offer(chat, copy, *([value] if value in ("files", "packages") else
                                  ["files", "packages"]))  # fmt: skip
        return {"ok": True}

    def _offer(self, chat, copy: dict, *done: str) -> None:
        with chat.lock:
            copy["offer"] = {k: v for k, v in (copy.get("offer") or {}).items() if k not in done}
            self._told(chat)

    # ----- away with it -----

    def _throw(self, chat, copy: dict, value) -> dict:
        """The copy goes. With work that isn't in the project yet it asks first ({unsaved})."""
        try:
            left = [] if value else copies.look(copy)["files"]
        except CopyError:
            left = []  # its folder is gone already
        if left:
            return {"ok": False, "unsaved": len(left), "names": left[:200],
                    "error": "Its work isn't in your project yet."}  # fmt: skip
        with chat.lock:
            if chat.running:
                return {"ok": False, "error": WORKING}
            self._go_home(chat, HOME)
            self._told(chat)
        self.m.terminals.close(chat.data["id"])
        self.let_go(copy)
        return {"ok": True, "chat": chat.summary()}

    def _work_here(self, chat) -> dict:
        """A copy that couldn't be made: the chat works in the project after all."""
        with chat.lock:
            if self.waits(chat.data) != "failed":
                return {"ok": False, "error": NO_COPY}
            old = chat.data.pop("copy")
            chat.data["folder"] = project_of(chat.data)
            chat.data.pop("project", None)
            chat.paused = False
            self._told(chat)
        if old.get("path"):
            self.let_go(old)
        self.m._drain_if_idle(chat.data["id"])
        return {"ok": True, "chat": chat.summary()}

    def _go_home(self, chat, words: str) -> None:
        """The chat works in the project from now on (its lock is held). The agent's session
        belongs to the copy's folder, so a new one gets a summary; the checkpoints are the
        copy's files, never to be put into the project."""
        from codoh.engine.manager import summary, who

        data = chat.data
        copy = data.pop("copy")
        data["folder"] = data.pop("project", None) or copy["root"]
        proc, chat.proc = chat.proc, None
        if proc is not None:
            proc.close()
        self._card(chat)
        self._paths(chat, copy["path"], copy["root"])
        fresh = int(data.get("fresh_at", 0) or 0)
        data["sessions"], data["checkpoints"] = {}, []
        if any(i.get("kind") == "assistant" for i in chat.items[fresh:]):
            data["handoff"] = summary(chat.items[fresh:], who(chat.by), again=True)
        for item in chat.items:
            if item.get("kind") == "copy" and item["state"] == "brought":
                item.pop("before", None)  # there's no undo without the copy
                item["over"] = True
                chat.bump(item)
        chat.add("note", text=words)

    def let_go(self, copy: dict | None) -> None:
        """Remove this copy, now or as soon as Windows lets it go."""
        if not copy or not copy.get("path"):
            return
        with self._lock:
            waiting = [c for c in read_saved(self._going, []) or [] if c["id"] != copy["id"]]
            keep = {k: copy[k] for k in ("id", "root", "path", "branch")}
            _write(self._going, [*waiting, keep])
        self.background(self.tidy)

    def tidy(self) -> None:
        """The copies that are to go, tried again."""
        if not self._going.exists() or not self._removing.acquire(blocking=False):
            return
        try:
            while True:
                with self._lock:
                    todo = read_saved(self._going, []) or []
                done = {c["id"] for c in todo if copies.throw_away(c, tries=4)}
                with self._lock:
                    left = [c for c in read_saved(self._going, []) or [] if c["id"] not in done]
                    if left:
                        _write(self._going, left)
                    else:
                        self._going.unlink(missing_ok=True)
                if not done or not left:
                    return
        finally:
            self._removing.release()

    # ----- the list in the settings -----

    def listed(self) -> dict:
        """Every copy with its size: {copies: [{chat, title, project, bytes, deleted}]}."""
        found = []
        for row, deleted in [*((r, False) for r in self.m.store.chats() if r.get("project")),
                             *((r, True) for r in self.m.store.trashed())]:  # fmt: skip
            copy = (self._data(row["id"], deleted) or {}).get("copy") or {}
            if copy.get("path") and Path(copy["path"]).is_dir():
                found.append({"chat": row["id"], "title": row.get("title") or "New chat",
                              "project": Path(copy["root"]).name, "bytes": copies.size(copy),
                              "deleted": deleted})  # fmt: skip
        return {"ok": True, "copies": found}

    def remove(self, chat_id: str, unsaved: bool = False) -> dict:
        """Throw this chat's copy away, also a deleted chat's: brought back, it works in the
        project then."""
        copy = (self.m.store.trashed_chat(chat_id) or {}).get("copy")
        if not copy:
            return self.do(chat_id, "throw", unsaved)
        try:
            left = [] if unsaved else copies.look(copy)["files"]
        except CopyError:
            left = []
        if left:
            return {"ok": False, "unsaved": len(left), "names": left[:200],
                    "error": "Its work isn't in your project yet."}  # fmt: skip
        self.let_go(copy)
        return {"ok": True}

    def _data(self, chat_id: str, deleted: bool) -> dict | None:
        if deleted:
            return self.m.store.trashed_chat(chat_id)
        chat = self.m._chat(chat_id)
        return chat.data if chat is not None else None

    def of_deleted(self, chat_id: str) -> None:
        """A deleted chat goes for good, and its copy with it."""
        self.let_go((self.m.store.trashed_chat(chat_id) or {}).get("copy"))


def _names(names: list[str]) -> str:
    more = len(names) - 3
    return ", ".join(names[:3]) + (f" and {more} more" if more > 0 else "")
