"""How a routine's news reaches the user (ABDOH_EPIC_16.md, story 229).

At the laptop: Abdoh says it when it's free (`say_later`, with the notice sound) and the chat
shows it as a card; the paired phones get it too, whole, since the user may have walked away
without the laptop knowing yet (story 246). Away (no input for five minutes, or locked:
away.py): only the phones, and the card waits in the chat. During quiet hours a normal alert
waits, kept in `<app_dir>/routines/later.json`, and comes as one digest when they end; an urgent
one (due within three hours, a deadline moved to today, a sign-in needed) comes at once.

No Windows-only imports: presence and the ways to speak are handed in.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from abdoh.routines import RoutineAlert, digest, in_quiet_hours

log = logging.getLogger(__name__)

LATER_FILE = "routines/later.json"


def card_text(alert: RoutineAlert) -> str:
    """The chat card (markdown, as the AI's cards are)."""
    lines = [f"**{alert.title}**", "", alert.details or alert.message]
    if alert.file:  # a task routine's report (story 331)
        lines += ["", f"_Saved in {alert.file}_"]
    if alert.kind == "needs_login":
        lines += ["", "Open the **Browser** page and press **Sign in again**."]
    elif alert.site_url:
        lines += ["", alert.site_url]
    return "\n".join(lines)


class Notifier:
    """`deliver(alert)` -> "laptop" | "phone" | "later". `flush()` (every tick) brings what
    waited for the end of quiet hours."""

    def __init__(self, is_away: Callable[[], bool], say_later: Callable[..., None],
                 to_phones: Callable[..., None], show_card: Callable[[dict[str, Any]], None],
                 quiet_hours: Callable[[], str] = lambda: "",
                 allow_phone: Callable[[], bool] = lambda: True,
                 voice_on: Callable[[], bool] = lambda: True,
                 folder: Path | None = None):  # fmt: skip
        self._is_away = is_away
        self._say_later = say_later
        self._to_phones = to_phones
        self._show_card = show_card
        self._quiet_hours = quiet_hours
        self._allow_phone = allow_phone
        self._voice_on = voice_on
        self._path = Path(folder) / LATER_FILE if folder is not None else None
        self._lock = threading.Lock()
        self._later: list[RoutineAlert] = self._load()

    def _load(self) -> list[RoutineAlert]:
        if self._path is None:
            return []
        try:
            return [RoutineAlert.from_dict(x) for x in json.loads(self._path.read_text("utf-8"))]
        except FileNotFoundError:
            return []
        except (OSError, ValueError, TypeError):
            log.warning("Couldn't read the alerts kept for after quiet hours")
            return []

    def _save(self) -> None:
        if self._path is None:
            return
        from abdoh.config import write_atomic

        try:
            write_atomic(self._path, json.dumps([a.to_dict() for a in self._later]))
        except OSError:
            log.warning("Couldn't keep the alerts for after quiet hours", exc_info=True)

    def waiting(self) -> int:
        with self._lock:
            return len(self._later)

    def deliver(self, alert: RoutineAlert, now: datetime | None = None) -> str:
        ref = now or datetime.now().astimezone()
        if alert.urgency != "urgent" and in_quiet_hours(ref, self._quiet_hours()):
            with self._lock:
                self._later.append(alert)
                self._save()
            log.info("Quiet hours: told later: %s", alert.title)
            return "later"
        return self._send(alert)

    def flush(self, now: datetime | None = None) -> str:
        """Quiet hours ended: what waited, as one message ("" if nothing did)."""
        ref = now or datetime.now().astimezone()
        with self._lock:
            if not self._later or in_quiet_hours(ref, self._quiet_hours()):
                return ""
            waited, self._later = self._later, []
            self._save()
        alert = (
            waited[0]
            if len(waited) == 1
            else digest(waited, f"{len(waited)} updates from your routines overnight")
        )
        return self._send(alert)

    def _send(self, alert: RoutineAlert) -> str:
        card = {**alert.to_dict(), "text": card_text(alert)}
        try:
            away = bool(self._is_away())
        except Exception:
            log.debug("Couldn't tell if the user is at the computer", exc_info=True)
            away = False
        log.info("Routine alert (%s): %s", "away" if away else "here", alert.title)
        if self._allow_phone():  # here or not: the phone hears what changed, whole
            self._to_phones(alert.message, alert.title, tag=f"routine-{alert.routine_id}",
                            force=True)  # fmt: skip
        if away or alert.kind in ("digest", "needs_login", "report"):
            self._show_card(card)  # waits in the chat; a digest's lines are only there
        if away:
            return "phone"
        spoken = alert.title if alert.kind == "digest" else alert.message
        self._say_later(spoken, sound="notice")  # said when free, and shown in the chat
        return "laptop"
