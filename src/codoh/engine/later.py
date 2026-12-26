"""Messages for later (ABDOH_EPIC_27.md): a chat keeps them in `later`, and the tidy loop sends
each when its time comes. One that's more than an hour late (Codoh was closed, or the computer
asleep) isn't sent any more by itself: it asks first.

    {"id", "at", "text", "attachments", "target", "by_phone",
     "auto": it may change files by itself, for this message only,
     "wake": Windows wakes the computer for it, "sleeps": it would be asleep by then,
     "missed": it asks}
"""

import logging

from abdoh_core import awake
from codoh.engine.store import new_id

log = logging.getLogger(__name__)

LATE = 3600.0
MOST = 20  # of one chat
FAR = 366 * 86400.0
GONE = "That chat is gone."
SENT = "That one was sent already."


class SendLater:
    def __init__(self, manager, sleep=awake):
        self.m = manager
        self._sleep = sleep  # when this computer sleeps, and what wakes it (or a fake)
        self._power = None
        self._awake_for: set[str] = set()  # chats the computer was woken for, while they work

    # ----- what the page asks -----

    def times(self, chat_id: str) -> dict:
        """What the menu needs to know: when the chat's plan can be used again (0: it can)."""
        chat = self.m._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": GONE}
        first = self.m._first_reset(chat.data["account"])
        return {"ok": True, "reset": first[0] + 60 if first else 0}

    def add(self, chat_id: str, text: str, at: float, attachments=None, target: str = "",
            by_phone: bool = False) -> dict:  # fmt: skip
        from codoh.engine import attachments as codoh_attachments

        chat = self.m._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": GONE}
        text, at = str(text or "").strip(), float(at or 0)
        files = codoh_attachments.normalize(codoh_attachments.located(
            self.m.store.root, chat_id, chat.data["folder"], attachments))  # fmt: skip
        if not text and not files:
            return {"ok": False, "error": "Nothing to send."}
        if why := self._wrong(at):
            return {"ok": False, "error": why}
        with chat.lock:
            if gone := chat.elsewhere():
                return {"ok": False, "error": gone}
            kept = chat.data.setdefault("later", [])
            if len(kept) >= MOST:
                return {"ok": False, "error": f"{MOST} messages wait here already."}
            entry = {"id": new_id(), "at": at, "text": text, "attachments": files,
                     "target": str(target or ""), "by_phone": bool(by_phone),
                     "sleeps": self._sleeps(at)}  # fmt: skip
            kept.append(entry)
            chat.data.pop("archived", None)
            self.m._name_first(chat, text)
            self._changed(chat)
        log.info("Codoh: a message waits in %s", chat.data["folder"])
        return {"ok": True, "id": entry["id"], "at": at}

    def do(self, chat_id: str, entry_id: str, op: str, value=None) -> dict:
        """ "now", "drop", "at" (another time), "text", "auto" or "wake" (on or off)."""
        chat = self.m._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": GONE}
        with chat.lock:
            entry = next((x for x in chat.data.get("later") or [] if x["id"] == entry_id), None)
            if entry is None:
                return {"ok": False, "error": SENT}
            if op == "at":
                if why := self._wrong(float(value or 0)):
                    return {"ok": False, "error": why}
                entry.update(at=float(value), sleeps=self._sleeps(float(value)))
                entry.pop("missed", None)
            elif op == "text":
                if not (text := str(value or "").strip()):
                    return {"ok": False, "error": "Nothing to keep."}
                entry["text"] = text
            elif op in ("auto", "wake"):
                entry[op] = bool(value)
            elif op == "drop":
                chat.data["later"].remove(entry)
            elif op != "now":
                return {"ok": False, "error": "That isn't something it does."}
            self._changed(chat)
        if op == "now":
            return self._send(chat, entry)
        if op == "drop":
            return {"ok": True, "undo": self.m._undos.keep(lambda: self._back(chat_id, entry))}
        return {"ok": True}

    def shown(self, chat) -> list[dict]:
        """What the page and the phone show, the first one first."""
        keys = ("id", "at", "text", "auto", "wake", "sleeps", "missed", "why")
        return [{**{k: x.get(k) for k in keys}, "files": len(x.get("attachments") or [])}
                for x in chat.data.get("later") or []]  # fmt: skip

    # ----- the time comes -----

    def due(self, rows: list[dict]) -> None:
        """What's due goes (the tidy loop looks every half minute). `rows`: the list of chats."""
        now, waking = self.m._now(), []
        for row in rows:
            at = float(row.get("later_at") or 0)
            if not at or row.get("moved"):
                continue
            if at <= now:
                self._look(row["id"], now)
            chat = self.m._chat(row["id"])
            waking += [x["at"] for x in (chat.data.get("later") or []) if chat is not None
                       and x.get("wake") and not x.get("missed")]  # fmt: skip
        self._keep_awake(waking, now)

    def _look(self, chat_id: str, now: float) -> None:
        chat = self.m._chat(chat_id)
        if chat is None or chat.elsewhere():  # on its way to another computer
            return
        with chat.lock:
            due = [x for x in chat.data.get("later") or []
                   if x["at"] <= now and not x.get("missed")]  # fmt: skip
            for entry in due:
                if now - entry["at"] > LATE:
                    entry["missed"] = True
            self._changed(chat)
        for entry in due:
            if entry.get("missed"):
                log.info("Codoh: a message's time went by while Codoh was closed: it asks")
            else:
                if entry.get("wake"):
                    self._awake_for.add(chat_id)
                self._send(chat, entry)

    def _send(self, chat, entry: dict) -> dict:
        """The message goes: now, or after the reply that runs. One that can't go stays, and
        says why: never lost."""
        chat_id = chat.data["id"]
        with chat.lock:
            kept = chat.data.get("later") or []
            if entry not in kept:
                return {"ok": False, "error": SENT}  # it went meanwhile
            kept.remove(entry)
            self._changed(chat)
            if chat.running:
                match, rest, refused = self.m._mention(chat, entry["text"])
                if refused is not None:
                    rest = entry["text"]
                if match is None and entry.get("target"):
                    match = self.m._model_entry(entry["target"])
                queued = self.m._enqueue(chat, entry["text"], rest, False, entry["by_phone"], match,
                                         entry.get("attachments"))  # fmt: skip
                if entry.get("auto"):
                    queued["auto"] = True
                    self.m._save(chat, touch=False)
                return {"ok": True, "queued": True}
            before = len(chat.items)
        if entry.get("auto"):
            self.m.auto_once(chat)
        result = self.m.send(chat_id, entry["text"], by_phone=entry["by_phone"],
                             attachments=entry.get("attachments"),
                             target=entry.get("target") or "",
                             once=bool(entry.get("auto")), by_itself=True)  # fmt: skip
        if not result.get("ok") and len(chat.items) == before:
            self._back(chat_id, {**entry, "missed": True, "why": str(result.get("error") or "")})
        return result

    # ----- how it's kept -----

    def _back(self, chat_id: str, entry: dict) -> None:
        chat = self.m._chat(chat_id)
        if chat is None:
            raise ValueError(GONE)
        with chat.lock:
            chat.data.setdefault("later", []).append(entry)
            self._changed(chat)

    def _changed(self, chat) -> None:
        kept = sorted(chat.data.get("later") or [], key=lambda x: x["at"])
        chat.data["later"] = kept
        chat.data["later_at"] = min((x["at"] for x in kept if not x.get("missed")), default=0.0)
        chat.bump()
        self.m._save(chat, touch=False)

    def _wrong(self, at: float) -> str:
        now = self.m._now()
        if at < now - 60:
            return "That time is over."
        return "That's more than a year away." if at > now + FAR else ""

    # ----- the computer's sleep -----

    def _sleeps(self, at: float) -> bool:
        """Whether the computer would go to sleep by itself before then."""
        after = self._sleep.sleep_after()
        return bool(after and at - self.m._now() > after)

    def _keep_awake(self, waking: list[float], now: float) -> None:
        """Windows wakes the computer for the first one that asked for it, and it stays awake
        while the reply to it runs. Always called from the tidy loop's thread."""
        with self.m._lock:
            chats = {i: self.m._chats.get(i) for i in self._awake_for}
        self._awake_for = {i for i, chat in chats.items() if chat is not None and chat.running}
        first = min(waking, default=None)
        hold = bool(self._awake_for) or (first is not None and first - now < 90)
        if self._power is None:
            if first is None and not hold:
                return  # nobody asked for it: Windows isn't bothered
            self._power = self._sleep.Power("for a message")
        try:
            self._power.plan(hold, None if first is None else max(1.0, first - now))
        except Exception:
            log.warning("Couldn't plan the computer's sleep", exc_info=True)
