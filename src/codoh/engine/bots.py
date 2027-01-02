"""Codoh's news in a team's chat (Slack, Discord, Telegram), and chats that other programs start.

News: when a chat is done, stopped or waits for you, a short line goes to the addresses you gave.
Never code, and never a whole reply.

Starting a chat: a program (a CI job, a bot) sends POST /hooks/trigger to Codoh's phone page,
signed with a key only it and Codoh know, like Slack signs its own:

    X-Codoh-Timestamp: <seconds since 1970>
    X-Codoh-Signature: sha256=<hex of HMAC-SHA256(key, timestamp + "." + body)>

An old one, or one that came already, isn't taken. It starts chats in projects Codoh knows only,
never with full access, and it can't use your secrets.

The addresses and the key are kept in `bots.bin`, which only your Windows account can read.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import queue
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from codoh.engine.secrets import read_locked, write_locked

log = logging.getLogger(__name__)

FILE = "bots.bin"
ROUTE = "/hooks/trigger"
TIMEOUT = 15
FRESH = 300  # seconds a signed request is good for
MAX_BODY = 64 * 1024
MAX_LINE = 400
WAITING = 50  # news that may wait for the network; more is dropped
NAMES = {"slack": "Slack", "discord": "Discord", "telegram": "Telegram"}
EMPTY = {"slack": "", "discord": "", "telegram": "", "telegram_chat": "", "done": True,
         "waiting": True, "hook": False, "key": ""}  # fmt: skip
SHAPES = {
    "slack": (re.compile(r"https://hooks\.slack(-gov)?\.com/\S+"),
              "A Slack address starts with https://hooks.slack.com/"),
    "discord": (re.compile(r"https://(\w+\.)?discord(app)?\.com/api/webhooks/\d+/[\w-]+"),
                "A Discord address starts with https://discord.com/api/webhooks/"),
    "telegram": (re.compile(r"\d+:[\w-]{20,}"),
                 "A Telegram bot's token looks like 123456:ABC…, from @BotFather."),
    "telegram_chat": (re.compile(r"-?\d+|@\w{4,}"),
                      "A Telegram chat is a number, or a channel's @name."),
}  # fmt: skip
UNREADABLE = ("Codoh can't read what it kept for your team chats (it belongs to another Windows "
              "account?). Delete bots.bin in Codoh's folder to start afresh.")  # fmt: skip
NO_TELEGRAM_CHAT = "Write something to your bot in Telegram first, then look again."
HEADS = {"done": "✅", "waiting": "✋", "error": "⚠️"}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """A token in an address never follows to somewhere else."""

    def redirect_request(self, *args, **kwargs):
        return None


def _open(request, timeout):
    return urllib.request.build_opener(NoRedirect).open(request, timeout=timeout)


def sign(key: str, stamp: str, body: bytes) -> str:
    mac = hmac.new(key.encode(), f"{stamp}.".encode() + body, hashlib.sha256)
    return f"sha256={mac.hexdigest()}"


class Bots:
    def __init__(self, manager, app_dir: str | Path, *, opener=_open, clock=time.time) -> None:
        self.manager = manager
        self.path = Path(app_dir) / FILE
        self._open, self._clock = opener, clock
        self._lock = threading.RLock()
        self._kept: dict | None = None
        self._seen: dict[str, float] = {}  # signatures that came already -> until when
        self._news: queue.Queue = queue.Queue(WAITING)
        self._sender: threading.Thread | None = None

    # ----- what's kept -----

    def _all(self) -> dict:
        """Raises OSError when it can't be read."""
        with self._lock:
            if self._kept is None:
                try:
                    found = read_locked(self.path)
                except (OSError, ValueError) as e:
                    raise OSError(UNREADABLE) from e
                self._kept = {**EMPTY, **{k: v for k, v in found.items() if k in EMPTY}}
            return self._kept

    def shown(self, **more) -> dict:
        """For the page: what's there, never an address, a token or the key."""
        try:
            kept = self._all()
        except OSError as e:
            return {"ok": False, "error": str(e)}
        on = {name: bool(kept[name]) for name in NAMES}
        return {"ok": True, **on, "telegram_chat": kept["telegram_chat"], "done": kept["done"],
                "waiting": kept["waiting"], "hook": kept["hook"], **more}  # fmt: skip

    def save(self, patch: dict) -> dict:
        """Changes what's in `patch`; "" takes an address away. Turning the door on makes a new
        key, which is shown this once."""
        patch = {k: v for k, v in (patch or {}).items() if k in EMPTY and k != "key"}
        for name, (shape, help_line) in SHAPES.items():
            if name in patch:
                patch[name] = str(patch[name] or "").strip()
                if patch[name] and not shape.fullmatch(patch[name]):
                    return {"ok": False, "error": help_line}
        for name in ("done", "waiting", "hook"):
            if name in patch:
                patch[name] = bool(patch[name])
        more = {}
        try:
            with self._lock:
                kept = {**self._all(), **patch}
                if "hook" in patch and not patch["hook"]:
                    kept["key"] = ""
                elif kept["hook"] and not kept["key"]:
                    more["key"] = kept["key"] = secrets.token_hex(32)
                write_locked(self.path, kept)
                self._kept = kept
        except OSError as e:
            return {"ok": False, "error": str(e)}
        return self.shown(**more)

    # ----- news -----

    def tell(self, kind: str, chat: str, project: str, text: str) -> None:
        """A chat's news ("done", "waiting" or "error"), sent by a thread of its own."""
        try:
            kept = self._all()
        except OSError:
            return
        if not kept["waiting" if kind == "waiting" else "done"] or not self._where(kept):
            return
        try:
            self._news.put_nowait((kind, chat, project, text))
        except queue.Full:
            log.warning("Codoh: too much news for the team chats, one is left out")
            return
        with self._lock:
            if self._sender is None or not self._sender.is_alive():
                self._sender = threading.Thread(target=self._work, name="codoh-bots", daemon=True)
                self._sender.start()

    def _work(self) -> None:
        while True:
            kind, chat, project, text = self._news.get()
            try:
                line = " ".join(str(text or "").split())
                line = line if len(line) <= MAX_LINE else f"{line[:MAX_LINE]}…"
                self._send(f"{HEADS[kind]} {chat} · {project}", line)
            except Exception:
                log.exception("Codoh: the team chats' news failed")
            finally:
                self._news.task_done()

    def _where(self, kept: dict) -> list[str]:
        return [n for n in NAMES if kept[n] and (n != "telegram" or kept["telegram_chat"])]

    def _send(self, head: str, text: str) -> dict[str, str]:
        """{name: "" or what went wrong}."""
        kept, went = self._all(), {}
        for name in self._where(kept):
            if name == "slack":
                safe = f"*{_slack(head)}*\n{_slack(text)}"
                url, body = kept["slack"], {"text": safe}
            elif name == "discord":
                url = kept["discord"]
                body = {"embeds": [{"title": head[:250], "description": text}],
                        "allowed_mentions": {"parse": []}}  # fmt: skip
            else:
                url = f"https://api.telegram.org/bot{kept['telegram']}/sendMessage"
                body = {"chat_id": kept["telegram_chat"], "text": f"{head}\n{text}"}
            went[name] = self._ask(url, body, NAMES[name])[1]
            if went[name]:
                log.warning("Codoh: no news sent to %s: %s", NAMES[name], went[name])
        return went

    def _ask(self, url: str, body: dict, name: str) -> tuple[dict, str]:
        """(its answer, "" or what went wrong, which never holds the address)."""
        request = urllib.request.Request(
            url, json.dumps(body).encode("utf-8"), method="POST",
            headers={"Content-Type": "application/json", "User-Agent": "Codoh/1.0"},
        )  # fmt: skip
        try:
            with self._open(request, TIMEOUT) as answer:
                raw = answer.read(1_000_000)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 404, 410):
                return {}, f"{name} doesn't know that address or token any more."
            if e.code == 400 and name == "Telegram":
                return {}, "Telegram doesn't know that chat, or your bot isn't in it."
            return {}, f"{name} said no ({e.code})."
        except (OSError, ValueError):
            return {}, f"{name} can't be reached right now."
        try:
            found = json.loads(raw)
        except ValueError:
            found = {}  # Slack says "ok", Discord nothing
        return found if isinstance(found, dict) else {}, ""

    def test(self) -> dict:
        try:
            if not self._where(self._all()):
                return {"ok": False, "error": "Add one of them first."}
            went = self._send("👋 Codoh", "This is where you'll hear from your chats.")
        except OSError as e:
            return {"ok": False, "error": str(e)}
        bad = [why for why in went.values() if why]
        if bad:
            return {"ok": False, "error": " ".join(bad)}
        return {"ok": True, "sent": [NAMES[name] for name in went]}

    def find_telegram(self, token: str = "") -> dict:
        """The chat somebody last wrote to the bot in: {chat, name}."""
        token = str(token or "").strip()
        try:
            token = token or self._all()["telegram"]
        except OSError as e:
            return {"ok": False, "error": str(e)}
        if not SHAPES["telegram"][0].fullmatch(token):
            return {"ok": False, "error": SHAPES["telegram"][1]}
        url = f"https://api.telegram.org/bot{token}/getUpdates"
        found, why = self._ask(url, {"timeout": 0}, "Telegram")
        if why:
            return {"ok": False, "error": why}
        for update in reversed(found.get("result") or []):
            said = next((update[k] for k in ("message", "channel_post", "my_chat_member")
                         if isinstance(update.get(k), dict)), {})  # fmt: skip
            chat = said.get("chat") or {}
            if chat.get("id"):
                name = chat.get("title") or chat.get("first_name") or chat.get("username") or ""
                return {"ok": True, "chat": str(chat["id"]), "name": str(name)}
        return {"ok": False, "error": NO_TELEGRAM_CHAT}

    # ----- chats that other programs start -----

    def knock(self, headers: dict, body: bytes) -> tuple[int, dict]:
        """A signed request (`headers` with lowercase names): (HTTP status, the answer)."""
        try:
            kept = self._all()
        except OSError:
            kept = EMPTY
        if not kept["hook"] or not kept["key"]:
            return 404, {"ok": False, "error": "Not found."}
        if len(body) > MAX_BODY:
            return 413, {"ok": False, "error": "That's too big."}
        stamp, now = str(headers.get("x-codoh-timestamp") or ""), self._clock()
        given = str(headers.get("x-codoh-signature") or "").strip().lower()
        if not hmac.compare_digest(sign(kept["key"], stamp, body).encode(), given.encode()):
            return 401, {"ok": False, "error": "The signature is wrong."}
        if not stamp.isascii() or not stamp.isdigit() or abs(now - int(stamp)) > FRESH:
            return 401, {"ok": False, "error": "That was signed too long ago, or the clock is off."}
        with self._lock:
            self._seen = {s: until for s, until in self._seen.items() if until > now}
            if given in self._seen:
                return 409, {"ok": False, "error": "That came already."}
            self._seen[given] = int(stamp) + FRESH + 1
        try:
            asked = json.loads(body)
            if not isinstance(asked, dict):
                raise ValueError("Send a JSON object.")
            done = self._start(asked)
        except ValueError as e:  # bad JSON too
            return 400, {"ok": False, "error": str(e)}
        log.info("Codoh: a program started a chat: %s", done.get("error") or done.get("chat_id"))
        return (200 if done.get("ok") else 400), done

    def _start(self, asked: dict) -> dict:
        from codoh.engine.mcp import CodohMcpServer

        prompt, mode = str(asked.get("prompt") or "").strip(), str(asked.get("mode") or "ask")
        if not prompt:
            raise ValueError("Say what to do in “prompt”.")
        if mode == "full":
            raise ValueError("Full access can't be given from outside: use ask, auto_edit or plan.")
        args = {"folder": self._project(str(asked.get("project") or "").strip()), "mode": mode,
                "text": prompt, "title": str(asked.get("title") or "")[:80],
                "model": str(asked.get("model") or ""), "copy": asked.get("copy") is True,
        }  # fmt: skip
        return CodohMcpServer(self.manager).do("codoh_new_chat", args)

    def _project(self, said: str) -> str:
        """A project Codoh has, by its folder or its name."""
        if not said:
            raise ValueError("Say which project in “project”: its name or folder.")
        paths = [f["path"] for f in self.manager.state()["folders"] if f.get("exists")]
        found = [p for p in paths if str(Path(p)).lower() == str(Path(said)).lower()]
        found = found or [p for p in paths if Path(p).name.lower() == said.lower()]
        if len(found) > 1:
            raise ValueError("More than one project is called that: give its whole folder.")
        if not found:
            raise ValueError("Codoh has no such project: open it in Codoh first.")
        return found[0]


def _slack(text: str) -> str:
    """Slack reads <…> as links and mentions."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
