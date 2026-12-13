"""Presence-aware proactive notification delivery (Epic 16, Story 229).

Routes routine alerts based on whether the user is active at the laptop or away:
- Active at laptop -> speak aloud via `say_later(..., sound="notice", board=...)` + UI card.
- Away -> Web Push to paired phone(s) via `to_phones(..., force=True)` + keep unread card.
- Respects quiet hours for `normal` urgency; `urgent` alerts bypass quiet hours.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any

from abdoh.routines import RoutineAlert, in_quiet_hours

log = logging.getLogger(__name__)


def format_board_card(alert: RoutineAlert) -> str:
    """Format a compact markdown board card for chat display."""
    lines = [f"**{alert.title}**", "", alert.message]
    if alert.kind == "needs_login" and alert.site_url:
        lines.extend(
            ["", f"Site: `{alert.site_url}` — click **Sign in again** on the Browser page."]
        )
    elif alert.site_url:
        lines.extend(["", f"Link: {alert.site_url}"])
    return "\n".join(lines)


class Notifier:
    """Presence-aware router for proactive routine alerts."""

    def __init__(
        self,
        is_away: Callable[[], bool],
        say_later: Callable[..., None],
        to_phones: Callable[..., None],
        emit_card: Callable[[dict[str, Any]], None] | None = None,
        quiet_hours: Callable[[], str] = lambda: "",
        allow_phone: Callable[[], bool] = lambda: True,
    ) -> None:
        self._is_away = is_away
        self._say_later = say_later
        self._to_phones = to_phones
        self._emit_card = emit_card or (lambda _card: None)
        self._quiet_hours = quiet_hours
        self._allow_phone = allow_phone

    def deliver(self, alert: RoutineAlert, now: datetime | None = None) -> str:
        """Deliver an alert and return channel used: 'quiet' | 'phone' | 'laptop'."""
        ref = now or datetime.now().astimezone()
        if alert.urgency != "urgent" and in_quiet_hours(ref, self._quiet_hours()):
            log.info("Deferred normal routine alert during quiet hours: %s", alert.title)
            return "quiet"

        board = format_board_card(alert)
        card_payload = {
            "routine_id": alert.routine_id,
            "routine_name": alert.routine_name,
            "kind": alert.kind,
            "title": alert.title,
            "message": alert.message,
            "urgency": alert.urgency,
            "site_url": alert.site_url,
            "board": board,
        }

        away = False
        try:
            away = bool(self._is_away())
        except Exception:
            log.debug("Couldn't check user presence", exc_info=True)

        if away and self._allow_phone():
            try:
                self._to_phones(
                    alert.message,
                    alert.title,
                    tag=f"routine-{alert.routine_id}",
                    force=True,
                )
            except TypeError:
                self._to_phones(alert.message, alert.title, tag=f"routine-{alert.routine_id}")
            self._emit_card(card_payload)
            return "phone"

        spoken = alert.message if alert.kind != "digest" else alert.title
        try:
            self._say_later(spoken, sound="notice", board=board)
        except TypeError:
            self._say_later(spoken, sound="notice")
        self._emit_card(card_payload)
        return "laptop"
