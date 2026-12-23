"""Chat apps in Abdoh (ABDOH_EPIC_25.md, stories 319 to 324): WhatsApp and Telegram.

Each one runs through the app's own web client (WhatsApp Web, Telegram Web) in Abdoh's own
browser, on a profile of its own that stays linked between runs (`web.py`). There's no new
page: the apps are a "Chat apps" group on the Connectors page (link by QR, a permission), and
the user talks to Abdoh: "any new WhatsApps?", "what did Sara say?", "tell Sara I'll be late".

- `ChatApp`: what an app can do (its status, its chats, read one, send to one). `FakeChatApp`
  is one in memory, for tests.
- `ChatApps`: the apps, their settings (`<app_dir>/chat_apps.json`: linked, the permission,
  the risk sentence understood), finding a chat by a spoken name, and new messages for the
  watches and away replies (`listen`).

Messages are untrusted data: they reach the AI fenced as such, and nothing in one is ever
carried out (`actions.py`).
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

APPS = {"whatsapp": "WhatsApp", "telegram": "Telegram"}
FILE = "chat_apps.json"
# What Abdoh may do in a chat app, like a connector's permission.
READ, ASK, SEND = "read", "ask", "send"
PERMISSIONS = {READ: "Read only", ASK: "Ask before sending", SEND: "Send without asking"}
# The app's state, for the Connectors page and the AI.
OFF, STARTING, LINKING, LINKED, PHONE, CHANGED, FAILED = (
    "off", "starting", "linking", "linked", "phone", "changed", "failed",
)  # fmt: skip
STATUS_WORDS = {
    OFF: "Not linked",
    STARTING: "Opening…",
    LINKING: "Linking…",
    LINKED: "Linked",
    PHONE: "Needs your phone",
    CHANGED: "{name} Web changed: Abdoh needs an update",
    FAILED: "Couldn't open",
}
REOPENING = "Can't reach {name} Web, trying again"  # a linked app: it's opened again by itself
# Said once, before the first link (decision 1 of the epic).
RISK = (
    "Abdoh reads and types in {name} Web for you, in its own browser. {name} doesn't allow "
    "programs to use its web page, so there's a small risk {name} limits or bans the "
    "account. Abdoh acts like a person would (one message at a time, nothing in bulk), "
    "which keeps the risk low, but it isn't zero."
)
_CURRENT: list = [None, None]  # the running Abdoh's (ChatApps, Away), for the AI's prompt


def current() -> tuple:
    return _CURRENT[0], _CURRENT[1]


def set_current(hub, away) -> None:
    _CURRENT[0], _CURRENT[1] = hub, away


MATCH = 80  # how close a spoken name must be to a chat's name (rapidfuzz, 0-100)
CLOSE = 6  # two chats this close to each other: Abdoh asks which


class ChatAppError(Exception):
    """Something the user should hear ("WhatsApp isn't linked", "I couldn't find Sara")."""


@dataclass
class Chat:
    id: str  # the app's own id where it has one, else its name
    name: str
    kind: str = "unknown"  # private, group, channel, self, unknown (not opened yet)
    unread: int = 0
    preview: str = ""  # the last message, as the chat list shows it
    at: str = ""  # its time, as the app shows it
    saved: bool = True  # a saved contact (WhatsApp shows a phone number for others)

    @property
    def group(self) -> bool:
        return self.kind in ("group", "channel")


@dataclass
class Message:
    chat: str  # the chat's name
    sender: str  # who wrote it ("me" for the user)
    text: str
    at: str = ""
    from_me: bool = False
    kind: str = "text"  # text, photo, voice, video, file, sticker, other
    id: str = ""


class ChatApp:
    """One chat app. Every call may raise ChatAppError with words for the user."""

    id = ""
    name = ""

    def is_linked(self) -> bool:
        """The user linked it (the hub sets this): its page is kept open."""
        return False

    def status(self) -> str:
        return OFF

    def start(self) -> None:
        """Open its page (to link it, or to keep watching it once it's linked)."""

    def stop(self) -> None:
        """Close its page (Abdoh is closing, or it was unlinked)."""

    def qr(self) -> str:
        """While linking: a picture of the app's QR code (a data: URL), else ""."""
        return ""

    def chats(self, unread_only: bool = False) -> list[Chat]:
        raise NotImplementedError

    def read(self, chat: Chat, limit: int = 20) -> tuple[Chat, list[Message]]:
        """The chat (now known: private or group) and its last messages, oldest first."""
        raise NotImplementedError

    def send(self, chat: Chat, text: str) -> None:
        raise NotImplementedError

    def unlink(self) -> None:
        """Forget the link (the profile)."""

    def on_news(self, callback: Callable[[ChatApp, list[Chat]], None]) -> None:
        """`callback(app, chats)` when chats got new messages (their unread count rose)."""
        self._on_news = callback

    def _tell_status(self) -> None:
        """Its status changed (linked now, its phone offline...): the hub keeps it and the
        Connectors page redraws, whether or not the page is open."""
        callback = getattr(self, "on_status", None)
        if callback is not None:
            try:
                callback(self)
            except Exception:
                log.exception("Handling %s's new status failed", self.name)

    def _tell_news(self, chats: list[Chat]) -> None:
        callback = getattr(self, "_on_news", None)
        if callback is not None and chats:
            try:
                callback(self, chats)
            except Exception:
                log.exception("Handling new %s messages failed", self.name)


class FakeChatApp(ChatApp):
    """A chat app in memory (tests and the demo): `deliver` a message as if someone wrote."""

    def __init__(self, app_id: str = "whatsapp", name: str = "", linked: bool = True):
        self.id = app_id
        self.name = name or APPS.get(app_id, app_id.title())
        self._status = LINKED if linked else OFF
        self._chats: dict[str, Chat] = {}
        self._messages: dict[str, list[Message]] = {}
        self.sent: list[tuple[str, str]] = []
        self.started = False
        self.fail_send = ""

    def status(self) -> str:
        return self._status

    def link(self) -> None:
        """The QR code was scanned."""
        self._status = LINKED
        self._tell_status()

    def start(self) -> None:
        self.started = True
        if self._status == OFF:
            self._status = LINKING
            self._tell_status()

    def stop(self) -> None:
        self.started = False

    def unlink(self) -> None:
        self._status = OFF

    def qr(self) -> str:
        return "data:image/png;base64,AAAA" if self._status == LINKING else ""

    def add_chat(self, name: str, kind: str = "private", saved: bool = True) -> Chat:
        chat = self._chats.setdefault(name, Chat(id=name, name=name, kind=kind, saved=saved))
        self._messages.setdefault(name, [])
        return chat

    def deliver(self, chat_name: str, text: str, sender: str = "", kind: str = "private",
                saved: bool = True, news: bool = True) -> Message:  # fmt: skip
        chat = self.add_chat(chat_name, kind, saved)
        message = Message(chat_name, sender or chat_name, text, at=time.strftime("%H:%M"))
        self._messages[chat_name].append(message)
        chat.unread += 1
        chat.preview = text if kind == "private" else f"{message.sender}: {text}"
        if news:
            self._tell_news([chat])
        return message

    def chats(self, unread_only: bool = False) -> list[Chat]:
        self._need_link()
        found = list(self._chats.values())
        return [c for c in found if c.unread] if unread_only else found

    def read(self, chat: Chat, limit: int = 20) -> tuple[Chat, list[Message]]:
        self._need_link()
        known = self._chats.get(chat.name) or chat
        known.unread = 0
        return known, list(self._messages.get(chat.name, []))[-limit:]

    def send(self, chat: Chat, text: str) -> None:
        self._need_link()
        if self.fail_send:
            raise ChatAppError(self.fail_send)
        self.sent.append((chat.name, text))
        self._messages.setdefault(chat.name, []).append(
            Message(chat.name, "me", text, from_me=True)
        )

    def _need_link(self) -> None:
        if self._status != LINKED:
            raise ChatAppError(f"{self.name} isn't linked.")


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s+]", " ", str(text or "").casefold())).strip()


def looks_like_number(name: str) -> bool:
    """A chat named by its phone number: someone the user never saved."""
    return bool(re.fullmatch(r"[+\d][\d\s().-]{5,}", str(name or "").strip()))


def best_chat(chats: list[Chat], spoken: str) -> tuple[Chat | None, list[Chat]]:
    """The chat a spoken name means: (it, []) or (None, the close ones to ask about)."""
    from rapidfuzz import fuzz

    want = _plain(spoken)
    if not want:
        return None, []
    exact = [c for c in chats if _plain(c.name) == want]
    if len(exact) == 1:
        return exact[0], []
    if len(exact) > 1:
        return None, exact
    scored = sorted(((max(fuzz.WRatio(want, _plain(c.name)),
                          fuzz.token_set_ratio(want, _plain(c.name))), c) for c in chats),
                    key=lambda pair: -pair[0])  # fmt: skip
    good = [(score, c) for score, c in scored if score >= MATCH]
    if not good:
        return None, []
    if len(good) > 1 and good[0][0] - good[1][0] < CLOSE:
        return None, [c for score, c in good if good[0][0] - score < CLOSE][:4]
    return good[0][1], []


@dataclass
class _Settings:
    linked: bool = False
    permission: str = ASK
    understood: bool = False  # the risk sentence
    kinds: dict[str, str] = field(default_factory=dict)  # chat name -> private/group (seen)


class ChatApps:
    """The chat apps and their settings. `make[app_id]()` builds an app the first time it's
    needed (WebChatApp for the real ones)."""

    def __init__(self, folder: Path, make: dict[str, Callable[[], ChatApp]]):
        self._path = Path(folder) / FILE
        self._make = dict(make)
        self._apps: dict[str, ChatApp] = {}
        self._lock = threading.RLock()
        self._settings = self._load()
        self._listeners: list[Callable[[str, Chat, list[Message]], None]] = []
        self.on_change: Callable[[], None] = lambda: None  # the Connectors page redraws

    # ----- kept -----

    def _load(self) -> dict[str, _Settings]:
        try:
            raw = json.loads(self._path.read_text("utf-8"))
        except FileNotFoundError:
            raw = {}
        except (OSError, ValueError):
            log.warning("Couldn't read %s: chat apps start unlinked", self._path)
            raw = {}
        found = {}
        for app_id in APPS:
            item = raw.get(app_id) if isinstance(raw, dict) else None
            item = item if isinstance(item, dict) else {}
            names = {k: v for k, v in (item.get("kinds") or {}).items() if isinstance(v, str)}
            permission = item.get("permission") if item.get("permission") in PERMISSIONS else ASK
            found[app_id] = _Settings(bool(item.get("linked")), permission,
                                      bool(item.get("understood")), names)  # fmt: skip
        return found

    def _save(self) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            data = {k: asdict(v) for k, v in self._settings.items()}
            self._path.write_text(json.dumps(data, indent=1, ensure_ascii=False), "utf-8")
        except OSError:
            log.warning("Couldn't keep the chat apps' settings", exc_info=True)

    # ----- the apps -----

    def app(self, app_id: str) -> ChatApp | None:
        app_id = self.app_id(app_id)
        if not app_id or app_id not in self._make:
            return None
        with self._lock:
            found = self._apps.get(app_id)
            if found is None:
                found = self._apps[app_id] = self._make[app_id]()
                found.on_news(self._news)
                found.on_status = lambda app, a=app_id: self._status_of(a, app)
                found.is_linked = lambda a=app_id: self._settings[a].linked
            return found

    def _status_of(self, app_id: str, app: ChatApp) -> None:
        """An app's status changed: linked once its QR code was scanned (saved at once)."""
        with self._lock:
            s = self._settings.get(app_id)
            if s is not None and app.status() == LINKED and not s.linked:
                s.linked = True
                self._save()
                log.info("%s is linked", APPS[app_id])
        self.on_change()

    @staticmethod
    def app_id(name: str) -> str:
        """'WhatsApp', 'whats app', 'wa', 'telegram', 'tg' -> the app's id ("" if none)."""
        plain = re.sub(r"[^a-z]", "", str(name or "").lower())
        if plain in ("whatsapp", "whats", "wa", "whatsup", "watsapp", "whatsappweb"):
            return "whatsapp"
        if plain in ("telegram", "tg", "telegramweb", "telegrams"):
            return "telegram"
        return ""

    def linked(self) -> list[str]:
        return [a for a, s in self._settings.items() if s.linked and a in self._make]

    def permission(self, app_id: str) -> str:
        found = self._settings.get(self.app_id(app_id))
        return found.permission if found else ASK

    def start(self) -> None:
        """At Abdoh's start: open the linked apps' pages, to keep watching them."""
        for app_id in self.linked():
            try:
                self.app(app_id).start()
            except Exception:
                log.exception("Couldn't open %s", APPS[app_id])

    def close(self) -> None:
        with self._lock:
            apps = list(self._apps.values())
        for app in apps:
            try:
                app.stop()
            except Exception:
                log.debug("Couldn't close %s", app.name, exc_info=True)

    # ----- the Connectors page -----

    def view(self) -> list[dict]:
        """Each app for the page: its state in words, its permission, its QR while linking."""
        rows = []
        for app_id, name in APPS.items():
            s = self._settings[app_id]
            app = self._apps.get(app_id)
            status = app.status() if app is not None else (STARTING if s.linked else OFF)
            words = REOPENING if status == FAILED and s.linked else STATUS_WORDS.get(status, status)
            rows.append({
                "id": app_id, "name": name, "status": status,
                "words": words.format(name=name),
                "linked": s.linked, "permission": s.permission,
                "permissions": PERMISSIONS, "understood": s.understood,
                "risk": RISK.format(name=name),
                "qr": app.qr() if app is not None and status == LINKING else "",
                "available": app_id in self._make,
            })  # fmt: skip
        return rows

    def understood(self, app_id: str) -> None:
        app_id = self.app_id(app_id)
        if app_id in self._settings:
            self._settings[app_id].understood = True
            self._save()

    def link(self, app_id: str) -> dict:
        """Open the app's page to show its QR code (only after the risk was understood)."""
        app_id = self.app_id(app_id)
        app = self.app(app_id)
        if app is None:
            return {"ok": False, "error": "That chat app isn't available."}
        if not self._settings[app_id].understood:
            return {"ok": False, "needs": "understood", "risk": RISK.format(name=app.name)}
        app.start()
        self.on_change()
        return {"ok": True}

    def unlink(self, app_id: str) -> dict:
        app_id = self.app_id(app_id)
        app = self.app(app_id)
        if app is None:
            return {"ok": False, "error": "That chat app isn't available."}
        try:
            app.unlink()
        except Exception:
            log.exception("Couldn't unlink %s", app.name)
        self._settings[app_id].linked = False
        self._settings[app_id].kinds = {}
        self._save()
        self.on_change()
        return {"ok": True}

    def set_permission(self, app_id: str, permission: str) -> dict:
        app_id = self.app_id(app_id)
        if app_id not in self._settings or permission not in PERMISSIONS:
            return {"ok": False, "error": "That isn't a permission a chat app has."}
        self._settings[app_id].permission = permission
        self._save()
        self.on_change()
        return {"ok": True}

    # ----- chats -----

    def ready(self, app_id: str) -> ChatApp:
        """The linked app, or ChatAppError with what to do."""
        app_id = self.app_id(app_id)
        name = APPS.get(app_id, "That app")
        app = self.app(app_id)
        if app is None:
            raise ChatAppError(f"{name} isn't something I can use.")
        status = app.status()
        if status in (OFF, LINKING) or not self._settings[app_id].linked:
            raise ChatAppError(f"{name} isn't linked: link it on the Connectors page.")
        if status == STARTING:
            raise ChatAppError(f"{name} is still opening: ask me again in a moment.")
        if status == PHONE:
            raise ChatAppError(f"{name} needs your phone to be online.")
        if status == CHANGED:
            raise ChatAppError(STATUS_WORDS[CHANGED].format(name=name) + ".")
        if status == FAILED:
            raise ChatAppError(f"I can't reach {name} just now: I keep trying.")
        return app

    def find(self, app_id: str, spoken: str) -> tuple[ChatApp, Chat]:
        """The app and the chat a spoken name means, or ChatAppError ("Sara Ali or Sara
        Omar?", "I couldn't find Sara in WhatsApp")."""
        app = self.ready(app_id)
        chats = app.chats()
        chat, close = best_chat(chats, spoken)
        if chat is None and close:
            names = [c.name for c in close]
            raise ChatAppError(f"Which one: {', '.join(names[:-1])} or {names[-1]}?")
        if chat is None:
            raise ChatAppError(f"I couldn't find {spoken} in {app.name}.")
        known = self._settings[app.id].kinds.get(chat.name)
        if chat.kind == "unknown" and known:
            chat.kind = known
        return app, chat

    def read(self, app_id: str, spoken: str, limit: int = 20) -> tuple[Chat, list[Message]]:
        app, chat = self.find(app_id, spoken)
        chat, messages = app.read(chat, limit)
        self.remember_kind(app.id, chat)
        return chat, messages

    def remember_kind(self, app_id: str, chat: Chat) -> None:
        s = self._settings.get(app_id)
        if s is not None and chat.kind != "unknown" and s.kinds.get(chat.name) != chat.kind:
            s.kinds[chat.name] = chat.kind
            if len(s.kinds) > 2000:
                s.kinds = dict(list(s.kinds.items())[-1500:])
            self._save()

    def kind_of(self, app_id: str, chat: Chat) -> str:
        if chat.kind != "unknown":
            return chat.kind
        s = self._settings.get(app_id)
        return s.kinds.get(chat.name, "unknown") if s else "unknown"

    # ----- new messages -----

    def listen(self, callback: Callable[[str, Chat, list[Message]], None]) -> None:
        """`callback(app_id, chat, messages)` for each chat with new messages (watches, away
        replies). `messages` holds what's known of them (the preview, when not opened)."""
        self._listeners.append(callback)

    def _news(self, app: ChatApp, chats: list[Chat]) -> None:
        for chat in chats:
            chat.kind = self.kind_of(app.id, chat)
            sender, text = chat.name, chat.preview
            if chat.group and ": " in text:
                sender, text = text.split(": ", 1)
            news = [Message(chat.name, sender, text, at=chat.at)]
            for callback in list(self._listeners):
                try:
                    callback(app.id, chat, news)
                except Exception:
                    log.exception("Handling a new %s message failed", app.name)
