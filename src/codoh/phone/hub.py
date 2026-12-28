"""Presence, live event stream, and Web Push notification hub for standalone Codoh Phone PWA."""

from __future__ import annotations

import logging
import secrets
import threading
import time
from collections import deque

log = logging.getLogger(__name__)

MAX_EVENTS = 200
WAIT_SECONDS = 25.0
AWAY_SECONDS = 12.0


class CodohPhoneHub:
    """Tracks connected phone presence, Codoh notice events, and Web Push delivery."""

    def __init__(
        self,
        *,
        push=None,
        phones=None,
        voice=None,
        theme: str = "system",
        page: dict | None = None,
        clock=time.monotonic,
    ) -> None:
        self.push = push
        self.phones = phones if phones is not None else getattr(push, "phones", None)
        self.voice = voice
        self._clock = clock
        self.boot = secrets.token_hex(4)
        self.on_told = lambda phone, text: None  # a phone was told something about a chat

        self._cond = threading.Condition()
        self._events: deque[tuple[int, dict]] = deque(maxlen=MAX_EVENTS)
        self._seq = 0
        self._theme = str(theme or "system")
        self._page = dict(page or {})  # codoh/config.py for_page
        self._custom: list[dict] = []  # the user's own themes (codoh/custom_themes.py)
        self._chat_phones: dict[str, str] = {}
        self._polls: dict[str, int] = {}
        self._polled: dict[str, float] = {}
        self._hidden: set[str] = set()
        self._closed = False

    def start(self) -> None:
        with self._cond:
            self._closed = False

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._cond.notify_all()

    def set_theme(self, theme: str) -> None:
        theme = str(theme or "system")
        with self._cond:
            if theme == self._theme:
                return
            self._theme = theme
        self._add({"type": "setting", "key": "theme", "value": theme})

    def set_page(self, page: dict) -> None:
        """How the pages behave (codoh/config.py PAGE): the phone's does it at once."""
        page = dict(page or {})
        with self._cond:
            if page == self._page:
                return
            self._page = page
        self._add({"type": "setting", "key": "page", "value": page})

    def set_custom_themes(self, found: list[dict]) -> None:
        """The user's own themes changed (or one is being made): the phone shows it at once."""
        found = list(found or [])
        with self._cond:
            if found == self._custom:
                return
            self._custom = found
        self._add({"type": "themes", "themes": found})

    def state(self) -> dict:
        with self._cond:
            return {
                "app": "Codoh",
                "boot": self.boot,
                "seq": self._seq,
                "theme": self._theme,
                "page": dict(self._page),
                "themes": list(self._custom),
            }

    def codoh_sent(self, chat: str, phone: str) -> None:
        """Associate a Codoh chat with the phone that sent or answered it."""
        if chat and phone:
            with self._cond:
                self._chat_phones[str(chat)] = str(phone)

    def presence(self, phone: str, visible: bool) -> None:
        """Record whether a phone PWA window is currently foregrounded or backgrounded."""
        if not phone:
            return
        with self._cond:
            if visible:
                self._hidden.discard(phone)
                self._polled[phone] = self._clock()
            else:
                self._hidden.add(phone)

    def here(self, phone: str) -> bool:
        """True if ``phone`` currently has Codoh open and visible in the foreground."""
        if not phone:
            return False
        with self._cond:
            if phone in self._hidden:
                return False
            if self._polls.get(phone, 0) > 0:
                return True
            return self._clock() - self._polled.get(phone, float("-inf")) < AWAY_SECONDS

    def events(
        self,
        after: int,
        wait: float = WAIT_SECONDS,
        phone: str = "",
        hidden: bool = False,
    ) -> dict:
        """Long-poll for Codoh phone events newer than ``after``."""
        deadline = self._clock() + max(0.0, min(float(wait), WAIT_SECONDS))
        with self._cond:
            if phone:
                self._polls[phone] = self._polls.get(phone, 0) + 1
                self._polled[phone] = self._clock()
                (self._hidden.add if hidden else self._hidden.discard)(phone)
            try:
                while True:
                    head = {"boot": self.boot, "seq": self._seq}
                    if after > self._seq or (self._events and self._events[0][0] > after + 1):
                        return {**head, "reset": True, "events": []}
                    new = [{"seq": n, **e} for n, e in self._events if n > after]
                    left = deadline - self._clock()
                    if new or self._closed or left <= 0:
                        return {**head, "events": new}
                    self._cond.wait(left)
            finally:
                if phone:
                    self._polls[phone] = max(0, self._polls.get(phone, 1) - 1)
                    self._polled[phone] = self._clock()

    def _add(self, event: dict) -> None:
        with self._cond:
            self._seq += 1
            self._events.append((self._seq, event))
            self._cond.notify_all()

    def _own_phones(self) -> list[str]:
        """Paired phones reachable via open page or Web Push subscription."""
        if self.phones is None:
            return []
        try:
            ids = [p["id"] for p in self.phones.list() if p.get("id")]
        except Exception:
            log.exception("Couldn't list paired phones for Codoh notice")
            return []
        out: list[str] = []
        for pid in ids:
            has_push = self.push is not None and self.push.has(pid)
            if self.here(pid) or has_push:
                out.append(pid)
        return out

    def push_notify(self, phone: str, message: dict, urgency: str = "normal") -> bool:
        """Send a Web Push notification when ``phone`` isn't foregrounded and has push enabled."""
        if self.push is None or not phone or self.here(phone):
            return False
        try:
            return bool(self.push.send(phone, message, urgency))
        except Exception:
            log.exception("Couldn't send Codoh push notification to phone")
            return False

    def notify(self, chat: str, text: str, away: bool = False) -> bool:
        """Deliver a Codoh notice to connected phones and Web Push subscribers.

        Matches ``CodohManager.on_phone_notice(chat, text, away=False)``.
        Returns True if at least one phone was targeted (event emitted or push delivered).
        """
        chat_id = str(chat or "")
        body = str(text or "")[:500]
        if not body:
            return False
        with self._cond:
            owner = self._chat_phones.get(chat_id, "")
        targets = self._own_phones() if away else ([owner] if owner else self._own_phones())
        if not targets:
            return False
        delivered = False
        for pid in targets:
            self._add(
                {"type": "codoh", "chat": chat_id, "text": body, "away": bool(away), "for": pid}
            )
            self.on_told(pid, body)
            delivered = True
            self.push_notify(
                pid,
                {
                    "title": "Codoh",
                    "body": body,
                    "tag": f"codoh-{chat_id}" if chat_id else "codoh",
                    "open": "codoh",
                    "chat": chat_id,
                },
                "high",
            )
        return delivered

    def transcribe(self, audio: bytes) -> dict:
        """Transcribe raw 16 kHz mono int16 PCM audio from a phone using CodohVoiceService."""
        if self.voice is None:
            return {
                "ok": False,
                "error": "Speech recognition isn't set up in Codoh on your computer.",
            }
        if hasattr(self.voice, "transcribe_audio"):
            return dict(self.voice.transcribe_audio(audio))
        if callable(self.voice):
            text = str(self.voice(audio) or "").strip()
            return {"ok": True, "text": text}
        return {"ok": False, "error": "Speech recognition isn't available right now."}
