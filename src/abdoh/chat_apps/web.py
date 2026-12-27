"""A chat app through its own web client in Abdoh's browser (stories 320 and 324).

The page is opened headless on a profile of its own (`<app_dir>/browser/profiles/<app>/`, so
linking happens once), and kept open while Abdoh runs: a watcher in the page (a
MutationObserver on the chat list) calls `window.abdohChanged()`, and Abdoh reads the list
again, so new messages arrive in about a second without polling the network.

Everything a site needs is its `Site`: the selectors and the small scripts that read the page,
in one table per site (`whatsapp_web.py`, `telegram_web.py`), built on the pages' accessible
names, `data-*` attributes and ids rather than their generated class names. When a script finds
nothing where it should, the app turns to "changed" and nothing is sent: no guessing.

Checked on 2026-12-22: WhatsApp Web and Telegram Web both load in a headless Edge and show
their QR codes.
"""

from __future__ import annotations

import base64
import logging
import shutil
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from abdoh.chat_apps import (
    CHANGED,
    FAILED,
    LINKED,
    LINKING,
    OFF,
    PHONE,
    STARTING,
    Chat,
    ChatApp,
    ChatAppError,
    Message,
    looks_like_number,
)

log = logging.getLogger(__name__)

LOOK_SECONDS = 30.0  # linked: a look at the list this often, besides the page's own signal
QR_SECONDS = 3.0  # linking: a fresh picture of the QR code
UNKNOWN_SECONDS = 90.0  # a page that isn't any page Abdoh knows for this long: it changed
LINK_SECONDS = 600.0  # a QR code nobody scanned: the page closes after this long
REOPEN_SECONDS = (15.0, 30.0, 60.0, 120.0, 300.0)  # a page that couldn't open, or died: again
LOOKS_FAILED = 5  # looks in a row that failed: the page died
OPEN_SECONDS = 6.0  # the most opening a chat may take
SENT_SECONDS = 15.0  # the most a message may take to show it was sent
POPUPS = 3  # popups closed one after another before giving up
VIEW = {"width": 1280, "height": 2200}  # tall: the chat list shows more chats at once


@dataclass(frozen=True)
class Site:
    id: str
    name: str
    url: str
    qr: str  # the QR code (its picture is shown while linking)
    composer: str  # the message box of the open chat
    search: str  # the box that finds a chat that isn't in view
    # The page's scripts (`page.evaluate`): state() -> qr|linked|phone|loading|unknown;
    # chats() -> [{id, name, unread, preview, kind}] or null when the page changed;
    # current() -> {name, kind, composer} of the open chat; messages(limit) -> [{id, from_me,
    # sender, at, text, kind}]; sent(text) -> sent|pending|""; watch() -> true once watching;
    # mark(name) -> true when the chat's row is marked to be clicked; popup() (a site that has
    # them) -> null, or {text, button} of the popup over the page, `button` true when the one
    # that dismisses it is marked.
    js: dict[str, str] = field(default_factory=dict)


Opener = Callable[[Path, str, Callable[[], None]], object]  # PlaywrightBackend.open_app


def _kind(chat: Chat, page_says: str, messages: list[Message]) -> str:
    """What the open chat is: what the page says, else what its list row did, else by who wrote
    in it (only the chat's own name: a private chat; anyone else: a group)."""
    if page_says != "unknown":
        return page_says
    if chat.kind != "unknown":
        return chat.kind
    senders = {m.sender for m in messages if not m.from_me and m.sender}
    if not senders:
        return "unknown"
    return "private" if senders == {chat.name} else "group"


class WebChatApp(ChatApp):
    def __init__(self, site: Site, opener: Opener, profiles: Path,
                 clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep):  # fmt: skip
        self.site = site
        self.id, self.name = site.id, site.name
        self._open_page = opener
        self._profile = Path(profiles) / site.id
        self._clock = clock
        self._sleep = sleep
        self._tab = None
        self._status = OFF
        self._qr = ""
        self._changed = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._page = threading.RLock()  # one thing at a time on the page
        self._seen: dict[str, tuple[int, str]] = {}  # chat -> (unread, preview), last look
        self._looked = False  # the list was read once: what's unread then isn't news
        self._unknown_since = 0.0
        self._linking_since: float | None = None  # when its QR code first showed
        self.phone_since = 0.0  # when the phone went offline (time.time)

    # ----- the page -----

    def status(self) -> str:
        return self._status

    def _set(self, status: str) -> None:
        if status != self._status:
            self._status = status
            self._tell_status()

    def qr(self) -> str:
        return self._qr

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            self._changed.set()  # (waiting to open its page again: now)
            return
        self._stop.clear()
        self._linking_since = None
        self._set(STARTING)
        self._thread = threading.Thread(target=self._loop, daemon=True,
                                        name=f"abdoh-chat-{self.id}")  # fmt: skip
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._changed.set()
        tab, self._tab = self._tab, None
        if tab is not None:
            tab.close()
        if self._status in (LINKING, STARTING):
            self._set(OFF)

    def unlink(self) -> None:
        self.stop()
        if self._thread is not None:
            self._thread.join(timeout=10)
        self._set(OFF)
        self._seen.clear()
        self._looked = False
        shutil.rmtree(self._profile, ignore_errors=True)  # its link lives in the profile

    def _loop(self) -> None:
        """Open the page and keep looking at it until `stop`. A linked app's page that couldn't
        open (no internet yet when the computer started) or died is opened again, a little later
        each time; to link one, the user presses Link again."""
        tries = 0
        while not self._stop.is_set():
            if self._open() and self._keep_looking():
                tries = 0
            if self._stop.is_set():
                return
            tab, self._tab = self._tab, None
            if tab is not None:
                tab.close()
            self._set(FAILED)
            if not self.is_linked():
                return
            self._changed.clear()
            self._changed.wait(REOPEN_SECONDS[min(tries, len(REOPEN_SECONDS) - 1)])
            tries += 1

    def _open(self) -> bool:
        try:
            tab = self._open_page(self._profile, self.site.url, self._changed.set)
            if self._stop.is_set():  # stopped while it opened: it mustn't stay open
                tab.close()
                return False
            self._tab = tab
            with self._page:
                tab.run(lambda page: page.set_viewport_size(VIEW))
        except Exception as e:
            log.warning("Couldn't open %s Web: %s", self.name, str(e).split("\n", 1)[0])
            return False
        self._unknown_since = self._clock()
        return True

    def _keep_looking(self) -> bool:
        """Until it's stopped, or its page stops answering. Whether it ever answered."""
        failures, answered = 0, False
        while not self._stop.is_set():
            try:
                self._look()
                failures, answered = 0, True
            except Exception:
                failures += 1
                log.debug("Couldn't look at %s Web", self.name, exc_info=True)
                if failures >= LOOKS_FAILED:
                    log.warning("%s Web stopped answering", self.name)
                    break
            wait = QR_SECONDS if self._status in (LINKING, STARTING) else LOOK_SECONDS
            self._changed.wait(wait)
            self._changed.clear()
        return answered

    def _js(self, name: str, arg=None):
        script = self.site.js[name]
        with self._page:
            return self._tab.run(lambda page: page.evaluate(script, arg))

    def _look(self) -> None:
        state = self._js("state")
        if state == "qr":
            if self._linking_since is None:
                self._linking_since = self._clock()
            if self._clock() - self._linking_since > LINK_SECONDS:  # nobody scanned it
                log.info("%s's QR code wasn't scanned: its page closes", self.name)
                self.stop()
                return
            self._qr = self._qr_picture()
            self._set(LINKING)
            return
        self._qr = ""
        self._linking_since = None
        if state == "linked":
            self.phone_since = 0.0
            self._js("watch")
            self._set(LINKED)
            self._news()
        elif state == "phone":
            self.phone_since = self.phone_since or time.time()
            self._set(PHONE)
        elif state == "loading":
            self._unknown_since = self._clock()
        else:  # a page Abdoh doesn't know
            if self._clock() - self._unknown_since > UNKNOWN_SECONDS:
                if self._status != CHANGED:
                    log.warning("%s Web doesn't look like it used to", self.name)
                self._set(CHANGED)

    def _qr_picture(self) -> str:
        def shot(page) -> bytes:
            return page.locator(self.site.qr).first.screenshot(timeout=5000)

        try:
            with self._page:
                data = self._tab.run(shot)
        except Exception:
            log.debug("Couldn't take a picture of the QR code", exc_info=True)
            return self._qr
        return "data:image/png;base64," + base64.b64encode(data).decode("ascii")

    # ----- chats -----

    def _rows(self) -> list[Chat]:
        rows = self._js("chats")
        if rows is None:
            if self._status != CHANGED:
                log.warning("%s Web's chat list doesn't look like it used to", self.name)
            self._set(CHANGED)
            raise ChatAppError(f"{self.name} Web changed: Abdoh needs an update.")
        chats = []
        for row in rows:
            name = str(row.get("name") or "").strip()
            if not name:
                continue
            chats.append(Chat(id=str(row.get("id") or name), name=name,
                              kind=str(row.get("kind") or "unknown"),
                              unread=int(row.get("unread") or 0),
                              preview=str(row.get("preview") or ""),
                              at=str(row.get("at") or ""),
                              saved=not looks_like_number(name)))  # fmt: skip
        return chats

    def _news(self) -> None:
        first = not self._looked
        chats = self._rows()
        self._looked = True
        news = []
        for chat in chats:
            before = self._seen.get(chat.id)
            fresh = before is None or chat.unread > before[0] or chat.preview != before[1]
            if not first and chat.unread and fresh:
                news.append(chat)
            self._seen[chat.id] = (chat.unread, chat.preview)
        self._tell_news(news)

    def chats(self, unread_only: bool = False) -> list[Chat]:
        self._need(LINKED)
        found = self._rows()
        return [c for c in found if c.unread] if unread_only else found

    def _need(self, status: str) -> None:
        if self._status != status or self._tab is None:
            raise ChatAppError(f"{self.name} isn't ready.")

    def _close_popups(self, page) -> bool:
        """Close what the site shows over the page ("What's new" and the like), which would
        take the clicks meant for what's under it. Whether there was one. Esc first, then the
        popup's own way out; never a button that agrees to something."""
        script = self.site.js.get("popup")
        if not script:
            return False
        popup = page.evaluate(script)
        if not popup:
            return False
        for _ in range(POPUPS):
            page.keyboard.press("Escape")  # only with a popup: else Esc closes the open chat
            page.wait_for_timeout(500)
            popup = page.evaluate(script)
            if popup and popup.get("button"):
                page.locator('[data-abdoh-dismiss="1"]').first.click(timeout=5000)
                page.wait_for_timeout(500)
                popup = page.evaluate(script)
            if not popup:
                log.info("Closed a popup on %s Web", self.name)
                return True
        log.warning("Couldn't close a popup on %s Web: %r", self.name,
                    str(popup.get("text") or "")[:120])  # fmt: skip
        raise ChatAppError(f"{self.name} Web is showing a popup I couldn't close. Restart Abdoh; "
                           f"if it stays, unlink {self.name} and link it again.")  # fmt: skip

    def _click(self, page, selector: str) -> None:
        self._close_popups(page)
        target = page.locator(selector).first
        try:
            target.click(timeout=5000)
        except Exception:
            if not self._close_popups(page):  # one that showed just now: once more
                raise
            target.click(timeout=5000)

    def _open_chat(self, name: str) -> dict:
        """Open the chat named exactly `name` (from the list, else by searching): its
        `current()`. Never opens a chat it couldn't identify by its name."""

        def click(page) -> bool:
            if not page.evaluate(self.site.js["mark"], name):
                return False
            self._click(page, '[data-abdoh-target="1"]')
            return True

        with self._page:
            now = self._js("current")
            if now and now.get("name") == name:
                return now
            found = self._tab.run(click)
            if not found:  # not in view: search for it

                def search(page) -> bool:
                    self._click(page, self.site.search)
                    page.keyboard.press("Control+A")
                    page.keyboard.insert_text(name)
                    page.wait_for_timeout(1500)
                    if click(page):
                        return True
                    page.keyboard.press("Escape")  # only then: with a chat open, Esc closes it
                    return False

                found = self._tab.run(search)
            if not found:
                raise ChatAppError(f"I couldn't open {name} in {self.name}.")
            waited = 0.0
            while waited < OPEN_SECONDS:
                now = self._js("current")
                if now and now.get("name") == name:
                    return now
                self._sleep(0.3)
                waited += 0.3
        raise ChatAppError(f"I couldn't open {name} in {self.name}.")

    def read(self, chat: Chat, limit: int = 20) -> tuple[Chat, list[Message]]:
        self._need(LINKED)
        with self._page:
            now = self._open_chat(chat.name)
            self._sleep(0.8)  # its messages appear
            rows = self._js("messages", int(limit))
        if rows is None:
            raise ChatAppError(f"{self.name} Web changed: Abdoh needs an update.")
        chat.unread = 0
        messages = [Message(chat=chat.name, sender=str(r.get("sender") or ""),
                            text=str(r.get("text") or ""), at=str(r.get("at") or ""),
                            from_me=bool(r.get("from_me")), kind=str(r.get("kind") or "text"),
                            id=str(r.get("id") or "")) for r in rows]  # fmt: skip
        chat.kind = _kind(chat, str(now.get("kind") or "unknown"), messages)
        return chat, messages

    def send(self, chat: Chat, text: str) -> None:
        self._need(LINKED)
        text = str(text or "").strip()
        if not text:
            raise ChatAppError("There's nothing to send.")
        with self._page:
            now = self._open_chat(chat.name)
            if not now.get("composer"):
                raise ChatAppError(f"I can't write in {chat.name} in {self.name}.")

            def type_it(page) -> None:
                self._click(page, self.site.composer)
                for n, line in enumerate(text.splitlines()):
                    if n:
                        page.keyboard.press("Shift+Enter")
                    page.keyboard.insert_text(line)
                page.keyboard.press("Enter")

            self._tab.run(type_it)
            waited, said = 0.0, ""
            while waited < SENT_SECONDS:
                said = self._js("sent", text)
                if said == "sent":
                    log.info("Sent a %s message to a chat", self.name)
                    return
                self._sleep(0.5)
                waited += 0.5
        if said == "pending":
            raise ChatAppError(f"It's typed in {self.name}, but not sent yet: your phone or "
                               "the connection may be slow.")  # fmt: skip
        raise ChatAppError(f"I typed it, but {self.name} didn't show it as sent: check it.")
