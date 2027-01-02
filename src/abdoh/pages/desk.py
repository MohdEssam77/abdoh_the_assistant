"""What the window and the phone do with your pages: one place for both, answers as plain data.

Every call gives {"ok": True, ...} or {"ok": False, "error": words that can be shown}. `by` is
who it was (store.YOU in the window, store.PHONE on a phone)."""

from __future__ import annotations

import base64
import binascii
import functools
import inspect
import logging
import re
from collections.abc import Callable
from pathlib import Path

from abdoh.pages import digest, markup, model, words
from abdoh.pages.live import LivePages
from abdoh.pages.model import PageError
from abdoh.pages.store import MAX_PICTURE, YOU

log = logging.getLogger(__name__)

MAX_ASK = 4000  # characters of what you ask for
NOT_SAVED = "That couldn't be saved. Is the disk full, or Abdoh's folder locked?"
NOT_ALLOWED = "Abdoh may not read or change your pages. Turn it on in Permissions."
# What the window and a phone may ask for (ui/api.py, phone/server.py). Never `add_file`: it
# takes a place on this computer.
CALLS = ("all", "get", "change", "make", "undo", "redo", "copy", "arrange", "delete", "deleted",
         "restore", "picture", "add_picture", "refresh", "seen", "glance", "ask", "coming",
         "find", "forget", "versions", "version", "back_to", "text", "paste", "sample")  # fmt: skip


def answers(do: Callable) -> Callable:
    """Its result with ok, or why it didn't work."""

    @functools.wraps(do)
    def run(self, *args, **kwargs) -> dict:
        try:
            return {"ok": True, **(do(self, *args, **kwargs) or {})}
        except PageError as e:
            return {"ok": False, "error": str(e)}
        except OSError:
            log.exception("A page's files")
            return {"ok": False, "error": NOT_SAVED}

    return run


class PagesDesk:
    """`send(text)`: a request to Abdoh, as if typed; `allowed()`: the AI may use the pages."""

    def __init__(
        self,
        live: LivePages,
        send: Callable[[str], None] = lambda text: None,
        by: str = YOU,
        where: str = "window",
        allowed: Callable[[], bool] = lambda: True,
    ) -> None:
        self.live, self.store = live, live.store
        self._send, self._by, self._where, self._allowed = send, by, where, allowed

    def run(self, what, args) -> dict:
        """One of CALLS by its name."""
        if what not in CALLS:
            return {"ok": False, "error": "Your pages can't do that."}
        do = getattr(self, what)
        try:
            inspect.signature(do).bind(*args)
        except TypeError:
            return {"ok": False, "error": "Something's missing in that."}
        return do(*args)

    # ----- looking -----

    @answers
    def all(self) -> dict:
        """The cards, in your order; how many wait among the deleted; the ready-made ones."""
        return {"cards": self.live.cards(), "deleted": len(self.store.deleted()),
                "starters": self.live.starters(), "allowed": self._allowed()}  # fmt: skip

    @answers
    def get(self, page_id) -> dict:
        page = self.store.get(page_id)
        return {"page": page, **self._about(page["id"])}

    def _about(self, page_id: str) -> dict:
        return {"can": self.store.can(page_id), "busy": self.live.busy(page_id),
                "step": self.store.step(page_id)}  # fmt: skip

    @answers
    def seen(self, page_id="") -> dict:
        """The page that's open there now: Abdoh knows which one you mean by "it"."""
        self.live.seen(str(page_id or ""), self._where)
        return {}

    @answers
    def glance(self, cards) -> dict:
        """Home is looked at: [[page, part or ""], ...] are the cards of your pages there."""
        pairs = [(str(c[0]), str(c[1] or "")) for c in cards if len(c) == 2] if (
            isinstance(cards, list) and all(isinstance(c, list) for c in cards)
        ) else []  # fmt: skip
        return {"ready": self.live.glance(pairs[:60])}

    @answers
    def coming(self) -> dict:
        """What's due on all pages that aren't put away: late, today and the days ahead."""
        today = self.live.today()
        return {"items": digest.agenda(self.store.all(), today)}

    @answers
    def find(self, text) -> dict:
        """The pages with all these words, each with the line that has them."""
        return {"pages": words.find(self.store.all(), str(text or "")[:200])}

    @answers
    def sample(self, name) -> dict:
        """A ready-made page as it would be, to look at: it isn't one of your pages."""
        return {"page": self.live.sample(str(name or ""))}

    # ----- changing -----

    @answers
    def change(self, page_id, ops) -> dict:
        if not isinstance(ops, list):
            raise PageError("That isn't a change.")
        done = self.store.change(page_id, ops, self._by)
        return {**done, "can": self.store.can(str(page_id))}

    @answers
    def make(self, what=None) -> dict:
        """A page: a ready-made one by its name, one with this content, or an empty one."""
        if isinstance(what, str) and what:
            page = self.live.start(what)
        else:
            page = self.store.make(what if isinstance(what, dict) else {}, self._by)
        return {"page": page, **self._about(page["id"])}

    @answers
    def undo(self, page_id, step="") -> dict:
        """The last step back. `step`: only when it's still that one (change gives its name)."""
        done = self.store.undo(page_id, self._by, step=str(step or ""))
        return {**done, "can": self.store.can(str(page_id))}

    @answers
    def redo(self, page_id) -> dict:
        return {**self.store.redo(page_id, self._by), "can": self.store.can(str(page_id))}

    @answers
    def copy(self, page_id) -> dict:
        return {"page": self.store.copy(page_id)}

    @answers
    def arrange(self, order) -> dict:
        self.store.arrange(order if isinstance(order, list) else [])
        return {}

    @answers
    def delete(self, page_id) -> dict:
        gone = self.store.delete(page_id)
        return {"id": gone["id"], "title": gone["title"]}

    @answers
    def deleted(self) -> dict:
        return {"pages": self.store.deleted()}

    @answers
    def restore(self, page_id) -> dict:
        return {"page": self.store.restore(page_id)}

    @answers
    def forget(self, page_id) -> dict:
        self.store.forget(page_id)
        return {}

    # ----- earlier versions -----

    @answers
    def versions(self, page_id) -> dict:
        return {"versions": self.store.versions(page_id)}

    @answers
    def version(self, page_id, rev) -> dict:
        return {"page": self.store.version(page_id, rev)}

    @answers
    def back_to(self, page_id, rev) -> dict:
        page = self.store.back_to(page_id, rev)
        return {"page": page, **self._about(page["id"])}

    # ----- pictures -----

    @answers
    def picture(self, name) -> dict:
        data, mime = self.store.picture(name)
        return {"src": f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"}

    @answers
    def add_picture(self, data) -> dict:
        """One you dropped, pasted or took: a data: URL."""
        head, _, body = str(data or "").partition(",")
        if not re.fullmatch(r"data:[\w/+.-]*;base64", head):
            raise PageError("That isn't a picture a page can show (PNG, JPG, GIF or WebP).")
        try:
            raw = base64.b64decode(body, validate=True)
        except (binascii.Error, ValueError) as e:
            raise PageError("That picture didn't arrive whole. Try it again.") from e
        return {"file": self.store.add_picture(raw)}

    @answers
    def add_file(self, path) -> dict:
        """One of this computer's (only for the window: a phone never names files here)."""
        path = Path(path)
        if path.stat().st_size > MAX_PICTURE:
            raise PageError("That picture is too big (15 MB at most).")
        return {"file": self.store.add_picture(path.read_bytes())}

    @answers
    def refresh(self, page_id, block_id) -> dict:
        """A live part again, or the photo of a picture part."""
        self.live.refresh(str(page_id), str(block_id))
        return {"busy": self.live.busy(str(page_id))}

    # ----- asking Abdoh -----

    @answers
    def ask(self, text, page_id="") -> dict:
        """What you type or say on a page (about that one), or on My pages: a new one."""
        text = " ".join(str(text or "").split())[:MAX_ASK]
        if not text:
            raise PageError("Say what you want first.")
        if not self._allowed():
            raise PageError(NOT_ALLOWED)
        if page_id:
            page = self.store.get(page_id)
            if page.get("private"):
                raise PageError("This page is private: Abdoh doesn't read or change it.")
            self.live.seen(page["id"], self._where)
            self._send(text)
        else:
            self.live.making(text)
            self._send(f"Make me a page: {text}")
        return {}

    # ----- as text -----

    @answers
    def text(self, page_id) -> dict:
        """The whole page in Markdown: to copy, or to keep somewhere else."""
        page = self.store.get(page_id)
        return {"text": markup.to_text(page), "title": page["title"]}

    @answers
    def paste(self, text, title="") -> dict:
        """A page from text or Markdown you have already."""
        text = str(text or "")[: model.MAX_PAGE]
        if not text.strip():
            raise PageError("There's nothing in it.")
        page = self.store.make(markup.page_from(text, str(title or "")), self._by)
        return {"page": page, **self._about(page["id"])}
