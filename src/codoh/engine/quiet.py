"""Quiet times and muted chats: what Codoh doesn't say out loud, and doesn't ring the phone for
(ABDOH_EPIC_27.md, story 368). The chats list shows everything as always.

A muted chat never speaks up. In quiet times no chat does, except one you wrote to since they
began: you're awake. What happened meanwhile is told in one sentence afterwards.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from abdoh_core.quiet import in_quiet_hours

log = logging.getLogger(__name__)


def _chats(n: int) -> str:
    return "1 chat" if n == 1 else f"{n} chats"


class Quiet:
    def __init__(self, manager) -> None:
        self.m = manager
        self._wrote: dict[str, float] = {}  # chat -> when the user last wrote to it
        self._held: set[str] = set()  # the chats that had something to say while it was quiet

    def now(self) -> bool:
        cfg = self.m.cfg
        return bool(getattr(cfg, "quiet_on", False)) and in_quiet_hours(
            self._clock(), getattr(cfg, "quiet_hours", "")
        )

    def _clock(self) -> datetime:
        return datetime.fromtimestamp(self.m._now())

    def _began(self) -> float:
        """When the quiet time that's on now began."""
        now = self._clock()
        hour, minute = (int(x) for x in self.m.cfg.quiet_hours.split("-")[0].split(":"))
        start = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        return (start if start <= now else start - timedelta(days=1)).timestamp()

    def wrote(self, chat_id: str) -> None:
        """The user wrote to this chat, or answered it."""
        self._wrote[chat_id] = self.m._now()

    def holds(self, chat) -> bool:
        """Nothing is said about this chat now (asked before anything is made to be said)."""
        if chat is None:
            return self.now()
        if chat.data.get("muted"):
            return True
        chat_id = chat.data.get("id", "")
        if not self.now() or self._wrote.get(chat_id, 0) >= self._began():
            return False
        self._held.add(chat_id)
        return True

    def tell_after(self, rows: list[dict]) -> None:
        """It isn't quiet any more: what happened, in one sentence (the half-minute look).
        Only what still matters: not a chat you looked at meanwhile. `rows`: the list of chats."""
        if not self._held or self.now():
            return
        held, self._held = self._held, set()
        asking = self.m.asking()
        rows = [r for r in rows if r["id"] in held and not r.get("muted")]
        needs = [r["id"] for r in rows if r["id"] in asking or r.get("waiting")]
        done = [r["id"] for r in rows if r["id"] not in needs and r.get("unread")]
        if not needs and not done:
            return
        said = [f"{_chats(len(done))} finished"] if done else []
        if needs:
            who = str(len(needs)) if done else _chats(len(needs))
            said.append(f"{who} {'needs' if len(needs) == 1 else 'need'} you")
        self._say(f"While it was quiet, {' and '.join(said)}.", [*needs, *done])

    def _say(self, text: str, chat_ids: list[str]) -> None:
        chats = [c for c in map(self.m._chat, chat_ids) if c is not None]
        if len(chats) == 1:  # what you answer is for that one
            self.m._tell(text, chat=chats[0])
            return
        phone = self.m.on_phone_notice
        only_phone = bool(chats) and all(c.phone for c in chats) and not self.m._at_laptop()
        if phone is not None and (only_phone or self.m._away()):
            try:
                phone(chat_ids[0], text, True)
            except Exception:
                log.exception("Couldn't tell the phones what happened while it was quiet")
        if phone is None or not only_phone:
            self.m._tell(text)
