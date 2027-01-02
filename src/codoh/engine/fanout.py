"""One task in several chats at once: a race (the same task for up to four models) or a task for
every project of a workspace.

Each is a normal Codoh chat in its own copy of its project (own_copy.py), so it asks, shows its
changes and goes on like any other. Here is only which chats belong together (`together.json`).
"""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path

from abdoh_core.files import read_saved, write_atomic

log = logging.getLogger(__name__)

MOST = 4
KEPT = 30  # groups


class Together:
    def __init__(self, manager, path: Path) -> None:
        self.m = manager
        self.path = Path(path)
        self._lock = threading.RLock()

    def _all(self) -> list[dict]:
        found = read_saved(self.path, [])
        return [g for g in found if isinstance(g, dict)] if isinstance(found, list) else []

    def _save(self, groups: list[dict]) -> None:
        write_atomic(self.path, json.dumps(groups[:KEPT], indent=1) + "\n")

    def _find(self, group_id: str) -> dict | None:
        return next((g for g in self._all() if g.get("id") == group_id), None)

    # ----- starting -----

    def race(self, folder: str, prompt: str, models: list[dict]) -> dict:
        """`models`: [{account, model, name}], each once."""
        picked = {(str(m.get("account") or ""), str(m.get("model") or "")): m
                  for m in models or [] if isinstance(m, dict)}  # fmt: skip
        if not 2 <= len(picked) <= MOST:
            return {"ok": False, "error": f"Pick 2 to {MOST} models."}
        ready = self.m.accounts()
        for account, _model in picked:
            if not (ready.get(account) or {}).get("ready"):
                why = (ready.get(account) or {}).get("why") or "That plan isn't ready."
                return {"ok": False, "error": why}
        runs = [{"folder": folder, "account": a, "model": m, "label": str(p.get("name") or m or a)}
                for (a, m), p in picked.items()]  # fmt: skip
        return self._start("race", folder, prompt, runs)

    def task(self, workspace: dict, prompt: str) -> dict:
        """The same task for every project of a workspace, each told about the others."""
        repos = workspace["repos"]
        names = "\n".join(f"- {r['name']}: {r['path']}" for r in repos)
        about = (
            f"\n\n(This task is for the projects of “{workspace['name']}”, each with an agent of "
            f"its own:\n{names}\nDo the part of this project, {{name}}. You may read the others, "
            "but don't change them. If nothing is to be done here, say so.)"
        )
        runs = [{"folder": r["path"], "account": "", "model": "", "label": r["name"],
                 "more": about.replace("{name}", r["name"])} for r in repos]  # fmt: skip
        return self._start("workspace", workspace["name"], prompt, runs)

    def _start(self, kind: str, where: str, prompt: str, runs: list[dict]) -> dict:
        prompt = str(prompt or "").strip()
        if not prompt:
            return {"ok": False, "error": "Say what should be done."}
        made: list[dict] = []
        for run in runs:  # all or none: a race of one isn't one
            new = self.m.new_chat(run["folder"], run["account"], run["model"])
            if new.get("ok"):
                made.append({"chat": new["chat"]["id"], "label": run["label"]})
                new = self.m.copies.start(new["chat"]["id"])
            if not new.get("ok"):
                for row in made:
                    self.m.delete(row["chat"])
                return {"ok": False, "error": f"{run['label']}: {new.get('error')}"}
        group = {"id": made[0]["chat"], "kind": kind, "where": where, "prompt": prompt[:2000],
                 "at": self.m._now(), "chats": made, "taken": ""}  # fmt: skip
        with self._lock:
            self._save([group, *self._all()])
        for run, row in zip(runs, made, strict=True):
            self.m.rename(row["chat"], f"{run['label']}: {' '.join(prompt.split())[:50]}")
            self.m.send(row["chat"], prompt + run.get("more", ""))
        return {"ok": True, "id": group["id"], "groups": self.list()}

    # ----- how they're doing -----

    def list(self) -> list[dict]:
        found = []
        for group in self._all():
            rows = [self._row(row) for row in group["chats"]]
            if any(r["state"] != "gone" for r in rows):
                found.append({**group, "chats": rows})
        return found

    def _row(self, row: dict) -> dict:
        chat = self.m._chat(row["chat"])
        if chat is None:
            return {**row, "state": "gone"}
        with chat.lock:
            waits = self.m.copies.waits(chat.data)
            asks = any(i.get("kind") == "approval" and i.get("state") == "waiting"
                       for i in chat.items[-40:])  # fmt: skip
            last = next((i for i in reversed(chat.items)
                         if i.get("kind") in ("done", "error")), None)  # fmt: skip
            card = next((i for i in reversed(chat.items) if i.get("kind") == "copy"
                         and i["state"] != "old"), None) or {}  # fmt: skip
            if waits:
                state = "failed" if waits == "failed" else "making"
            elif asks:
                state = "asks"
            elif chat.running:
                state = "working"
            elif last is not None:
                state = "done" if last["kind"] == "done" else "failed"
            else:
                state = "stopped"
            return {**row, "state": state, "doing": chat.status if state == "working" else "",
                    "by": chat.by, "files": card.get("files", 0), "added": card.get("added", 0),
                    "removed": card.get("removed", 0), "brought": card.get("state") == "brought",
                    "copy": bool(chat.data.get("copy"))}  # fmt: skip

    # ----- and then -----

    def take(self, group_id: str, chat_id: str) -> dict:
        """This one's work goes into the project. Only then the others' copies are thrown away;
        their chats stay, archived."""
        group = self._find(group_id)
        if group is None or chat_id not in [r["chat"] for r in group["chats"]]:
            return {"ok": False, "error": "That race isn't there any more."}
        brought = self.m.copies.do(chat_id, "bring")
        if not brought.get("ok"):
            return brought
        with self._lock:
            groups = self._all()
            for g in groups:
                if g.get("id") == group_id:
                    g["taken"] = chat_id
            self._save(groups)
        left = [r["label"] for r in group["chats"]
                if r["chat"] != chat_id and not self._over(r["chat"])]  # fmt: skip
        return {**brought, "left": left, "groups": self.list()}

    def _over(self, chat_id: str) -> bool:
        chat = self.m._chat(chat_id)
        if chat is None:
            return True
        if chat.running:
            self.m.stop(chat_id)
            self.m._until(lambda: not chat.running, 10)
        if chat.data.get("copy"):
            gone = self.m.copies.do(chat_id, "throw", True)
            if not gone.get("ok"):
                log.info("Codoh: a race's copy stays: %s", gone.get("error"))
                return False
        self.m.archive(chat_id, True)
        return True

    def forget(self, group_id: str) -> dict:
        """Off the list; its chats stay as they are."""
        with self._lock:
            self._save([g for g in self._all() if g.get("id") != group_id])
        return {"ok": True, "groups": self.list()}
