"""Standalone Codoh Phone PWA HTTP server (:47821) and Tailscale (:8443) lifecycle wrapper."""

from __future__ import annotations

import logging
import secrets
import threading
import time
from collections import OrderedDict
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from abdoh_core.phone.devices import CODE_SECONDS, FILE, Phones
from abdoh_core.phone.http_base import (
    HOST,
    MAX_JSON,
    MAX_VOICE,
    MEDIA_SECURITY,
    BadRequestError,
    PhoneHTTPBase,
    PhoneHTTPServer,
    Response,
    answer,
    error,
    file_answer,
    make_handler,
    parse_json,
    qr_svg,
)
from abdoh_core.phone.push import KEYS_FILE, Notifications
from abdoh_core.phone.tailscale import Tailscale
from abdoh_core.web import SHARED_WEB_DIR
from codoh import custom_themes
from codoh.config import for_page
from codoh.engine import bots, policy
from codoh.engine.calls import CallBrain
from codoh.engine.export import KINDS
from codoh.engine.workspace import NO_VIDEO, VIDEO_TYPES
from codoh.machines import Machines, unmark
from codoh.phone import views as desk
from codoh.phone.door import ROOT, Door
from codoh.phone.hub import CodohPhoneHub

log = logging.getLogger(__name__)

PORT_TAKEN = (
    "The phone app couldn't start: port {port} is taken by another program, maybe another Codoh "
    "that's open. Close it, then turn this off and on again."
)

WEB_DIR = Path(__file__).resolve().parent / "web"
SHARED = ("markdown.js", "mentions.js", "replies.js", "prompts.js", "chatsearch.js", "later.js",
          "owncopy.js", "find.js", "graph.js", "logos.js", "themes.js", "spending.js",
          "kept_page.js", "back.js", "arrange.js", "boxes.js", "fold.js", "goto.js",
          "when.js")  # fmt: skip

KEPT_VIDEOS = 20  # links to videos that work

NOT_PAIRED = "This phone isn't paired with Codoh. Scan the code in Settings → Phone App again."
OLD_CODE = "That code doesn't work any more. Make a new one in Settings → Phone App."


def _format_last_seen(epoch) -> str:
    if not epoch:
        return ""
    try:
        ts = float(epoch)
    except (TypeError, ValueError):
        return ""
    diff = max(0.0, time.time() - ts)
    if diff < 60:
        return "just now"
    if diff < 3600:
        mins = int(diff // 60)
        return f"{mins}m ago"
    if diff < 86400:
        hours = int(diff // 3600)
        return f"{hours}h ago"
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d")


class CodohPhoneApp(PhoneHTTPBase):
    """HTTP request router for standalone Codoh Phone PWA (tests call ``handle()`` directly)."""

    def __init__(
        self,
        cfg,
        manager,
        hub: CodohPhoneHub,
        phones: Phones,
        *,
        web_dir: Path = WEB_DIR,
        shared_dir: Path = SHARED_WEB_DIR,
        machines: Machines | None = None,
    ) -> None:
        super().__init__(
            phones,
            web_dir,
            shared_dir=shared_dir,
            shared_names=SHARED,
            push=hub.push,
            app_name="Codoh",
            not_paired_message=NOT_PAIRED,
            old_code_message=OLD_CODE,
        )
        self.cfg = cfg
        self.manager = manager
        self.machines = machines or Machines(Path(cfg.app_dir), manager)
        self.desk = self.machines.desk  # the chats of this computer and of the others
        self.door = Door(self.machines, self._raw)
        self.hub = hub
        self._videos: OrderedDict[str, tuple[Path, str]] = OrderedDict()  # secret -> (file, type)
        self._brains: dict[str, CallBrain] = {}
        self._call_chats: dict[str, str] = {}  # each phone's chat on a call (story 318B)
        hub.on_told = self._told

    def _push_store(self):
        return self.hub.push

    def handle(self, method: str, path: str, headers: dict, body: bytes = b"") -> Response:
        if method == "POST" and path == bots.ROUTE and self.manager is not None:
            status, said = self.manager.bots.knock(headers, body)
            return answer(said, status)
        if not path.startswith(ROOT):
            return super().handle(method, path, headers, body)
        if self.manager is None:
            return error(400, desk.NO_CODOH)
        try:
            return self.door.handle(method, path, headers, body)
        except BadRequestError as e:
            return error(400, str(e))
        except LookupError as e:
            return error(403, str(e))

    def _transcribe_voice(self, body: bytes) -> Response:
        if len(body) > MAX_VOICE:
            return error(400, "That recording is too long: a minute at most.")
        res = self.hub.transcribe(body)
        if not res.get("ok"):
            return answer(res, 400)
        return answer({"ok": True, "text": str(res.get("text") or "")})

    def _told(self, phone_id: str, text: str) -> None:
        """News for this phone: on a call its page says it out loud, so the call knows it."""
        brain = self._brains.get(phone_id)
        if brain is not None:
            brain.told(text)

    def _call_turn(self, body: bytes, phone_id: str, query: dict) -> Response:
        """One thing said on a phone call: what was heard and what Codoh answers. The phone
        speaks the answer itself, so nothing waits for the computer's speakers. Nothing said and
        `new`: the call just started; `end`: it's over."""
        if self.manager is None:
            return error(400, desk.NO_CODOH)
        brain = self._brains.get(phone_id)
        if str(query.get("end") or "") == "1":
            if self._brains.pop(phone_id, None) is not None:
                brain.close()
            return answer({"ok": True})
        about = self._call_chats[phone_id] = str(query.get("chat") or "")  # the phone's open chat
        self.hub.codoh_sent(about, phone_id)  # what that chat needs is told to this phone
        if str(query.get("new") or "") == "1" or brain is None:
            if brain is not None:
                brain.close()
            brain = self._brains[phone_id] = CallBrain(
                self.manager,
                self.manager.ask_ai,
                chat=lambda: self._call_chats.get(phone_id, ""),
                by_phone=True,
            )
        if len(body) > MAX_VOICE:
            return error(400, "That was too long: a minute at most.")
        brain.begin()  # its agent gets ready while you say, or the computer hears, the words
        if not body:  # the call just started
            return answer({"ok": True, "text": ""})
        res = self.hub.transcribe(body)
        if not res.get("ok"):
            return answer(res, 400)
        text = str(res.get("text") or "").strip()
        if not text:
            return answer({"ok": True, "text": ""})
        opened: list[str] = []
        brain.show = opened.append  # "open the login chat": the phone shows it
        reply = brain.respond(text)
        words = reply.text or " ".join(reply.sentences)
        said = {"ok": True, "text": text, "reply": words, "hang_up": bool(reply.hang_up)}
        return answer({**said, "chat": opened[-1]} if opened else said)

    def _raw(self, query: dict) -> Response:
        """A project file as it is, every byte of it: the phone saves it. `side`: a picture to
        look at, as big as the phone's screen shows it. `export`: a chat as a document."""
        if query.get("export"):
            return self._export(query)
        folder = desk.known_folder(self.desk, str(query.get("folder") or ""))
        machine, there = unmark(folder)
        if machine:
            return self._raw_from(machine, {**query, "folder": there})
        side = str(query.get("side") or "")
        side = int(side) if side.isdecimal() else 0
        path, chat = str(query.get("path") or ""), str(query.get("chat") or "")
        got = self.manager.whole_file(folder, path, side, chat)
        if not got["ok"]:
            return error(404, got["error"])
        how = f"attachment; filename*=UTF-8''{quote(got['name'])}"
        extra = {**MEDIA_SECURITY, "Content-Disposition": how, "Cache-Control": "no-store"}
        if "data" in got:
            return Response(200, got["data"], got["type"], extra)
        return Response(200, b"", got["type"], extra, path=got["file"], size=got["size"])

    def _video(self, query: dict) -> Response:
        """A link to a project's video: a player can't send the phone's key, and asks for pieces.
        The link's name is a secret, and only the last few work."""
        path = str(query.get("path") or "")
        kind = VIDEO_TYPES.get(Path(path).suffix.lower())
        if kind is None:
            return error(404, NO_VIDEO)
        folder = desk.known_folder(self.desk, str(query.get("folder") or ""))
        machine, there = unmark(folder)
        chat = str(query.get("chat") or "")
        if machine:  # it comes here first
            asked = {"folder": there, "path": path, "chat": unmark(chat)[1]}
            file = self.machines.fetch(machine, asked)
        else:
            got = self.manager.whole_file(folder, path, 0, chat)
            if not got["ok"]:
                return error(404, got["error"])
            file = got["file"]
        key = secrets.token_urlsafe(24)
        self._videos[key] = (file, kind)
        while len(self._videos) > KEPT_VIDEOS:
            self._videos.popitem(last=False)
        return answer({"ok": True, "url": f"media/{key}"})

    def handle_non_api(self, method: str, route: str, query: dict, headers: dict):
        if not route.startswith("/media/"):
            return None
        found = self._videos.get(route.removeprefix("/media/"))
        if method not in ("GET", "HEAD") or found is None or not found[0].is_file():
            return error(404, "Not found.")
        return file_answer(*found, {**MEDIA_SECURITY, "Cache-Control": "no-store"}, headers)

    def _raw_from(self, machine: str, query: dict) -> Response:
        """The same, of another computer: it waits here only until the phone has it."""
        query["chat"] = unmark(query.get("chat"))[1]
        room = self.machines.moves.room
        room.mkdir(parents=True, exist_ok=True)
        path = room / f"{secrets.token_hex(8)}.file"
        try:
            told = self.machines.file(machine, query, path)
        except LookupError:
            path.unlink(missing_ok=True)
            raise
        self._gone_soon(path)
        extra = {**MEDIA_SECURITY, "Cache-Control": "no-store"}
        if told.get("content-disposition"):
            extra["Content-Disposition"] = told["content-disposition"]
        kind = told.get("content-type") or "application/octet-stream"
        return Response(200, b"", kind, extra, path=path, size=path.stat().st_size)

    @staticmethod
    def _gone_soon(path: Path) -> None:
        gone = threading.Timer(600, lambda: path.unlink(missing_ok=True))
        gone.daemon = True
        gone.start()

    def _export(self, query: dict) -> Response:
        """A chat of this computer, or of another one, for the phone's share menu."""
        room, kind = self.machines.moves.room, str(query["export"])
        room.mkdir(parents=True, exist_ok=True)
        path = room / f"{secrets.token_hex(8)}.file"
        chat = str(query.get("chat") or "")
        got = self.desk.export_chat(chat, kind, bool(query.get("steps")), path)
        if not got["ok"]:
            return error(404, got["error"])
        self._gone_soon(path)
        how = f"attachment; filename*=UTF-8''{quote(got['name'])}"
        extra = {**MEDIA_SECURITY, "Content-Disposition": how, "Cache-Control": "no-store"}
        return Response(200, b"", KINDS[kind], extra, path=path, size=path.stat().st_size)

    def _codoh(self, method: str, route: str, query: dict, body: bytes, phone: dict) -> Response:
        if self.manager is None:
            return error(400, desk.NO_CODOH)
        terminal_allowed = policy.phone_terminal(self.cfg)
        try:
            if method == "GET":
                if route == "/api/codoh/raw":
                    return self._raw(query)
                if route == "/api/codoh/video":
                    return self._video(query)
                if route not in desk.GETS and not route.startswith("/api/codoh/term/"):
                    return error(404, "Not found.")
                return answer(desk.get(self.desk, route, query, terminal_allowed))
            if method != "POST":
                return error(405, "Not allowed.")
            if route == "/api/codoh/dictate":
                return self._transcribe_voice(body)
            data = parse_json(body, MAX_VOICE + MAX_JSON)
            chat_id = str(data.get("id") or "")
            if route in ("/api/codoh/send", "/api/codoh/answer"):
                self.hub.codoh_sent(chat_id, phone["id"])
            if route == "/api/codoh/send":
                attachments = [a for a in data.get("attachments") or [] if isinstance(a, dict)]
                route_to = str(data.get("route") or "")
                return answer(
                    self.desk.send(
                        chat_id,
                        str(data.get("text") or ""),
                        by_phone=True,
                        attachments=attachments,
                        route="" if route_to == "auto" else route_to,
                    )
                )
            if route == "/api/codoh/stop":
                return answer(self.desk.stop(chat_id))
            if route == "/api/codoh/answer":
                answers = data.get("answers") if isinstance(data.get("answers"), dict) else None
                decision = str(data.get("decision") or "")
                if decision not in ("allow", "always", "deny"):
                    return error(400, "That answer isn't one Codoh knows.")
                return answer(
                    self.desk.answer(chat_id, str(data.get("item") or ""), decision, answers)
                )
            if route == "/api/codoh/new":
                pick = {
                    k: str(data.get(k) or "")
                    for k in ("folder", "text", "account", "model", "mode", "where")
                }
                made = desk.new_chat(
                    self.desk,
                    pick["folder"],
                    pick["text"],
                    pick["account"],
                    pick["model"],
                    pick["mode"],
                    data.get("copy") is True,
                    None if data.get("effort") is None else str(data["effort"]),
                    where=pick["where"],
                )
                if made.get("chat"):
                    self.hub.codoh_sent(str(made["chat"]), phone["id"])
                return answer(made)
            return answer(desk.post(self.desk, route, data, terminal_allowed))
        except BadRequestError as e:
            return error(400, str(e))
        except KeyError:
            return error(404, "Not found.")
        except LookupError as e:
            return error(403, str(e))
        except PermissionError as e:
            return error(403, str(e))
        except ValueError as e:
            return error(400, str(e))

    def dispatch_api(
        self, method: str, route: str, query: dict, body: bytes, phone: dict
    ) -> Response:
        if route == "/api/codoh" or route.startswith("/api/codoh/"):
            return self._codoh(method, route, query, body, phone)
        if route == "/api/state":
            if method != "GET":
                return error(405, "Not allowed.")
            return answer({**self.hub.state(), "phone": phone["name"], "phone_id": phone["id"]})
        if route == "/api/events":
            if method != "GET":
                return error(405, "Not allowed.")
            try:
                after = int(query.get("after", "0"))
            except ValueError:
                after = 0
            try:
                wait = float(query["wait"]) if "wait" in query else 25.0
            except ValueError:
                wait = 25.0
            return answer(
                self.hub.events(
                    after,
                    wait=wait,
                    phone=phone["id"],
                    hidden=query.get("hidden") == "1",
                )
            )
        if route == "/api/presence":
            if method != "POST":
                return error(405, "Not allowed.")
            data = parse_json(body, MAX_JSON)
            self.hub.presence(phone["id"], bool(data.get("visible")))
            return answer({"ok": True})
        if route == "/api/voice":
            if method != "POST":
                return error(405, "Not allowed.")
            return self._transcribe_voice(body)
        if route == "/api/call/turn":
            if method != "POST":
                return error(405, "Not allowed.")
            return self._call_turn(body, phone["id"], query)
        return error(404, "Not found.")


class CodohPhoneServer:
    """Standalone Codoh Phone PWA service: HTTP server, pairing/QR, push store, and Tailscale."""

    def __init__(
        self,
        cfg,
        manager,
        voice=None,
        *,
        tailscale: Tailscale | None = None,
        push_post=None,
        push_run=None,
        server_class=None,
        web_dir: Path = WEB_DIR,
        host: str = HOST,
    ) -> None:
        self.cfg = cfg
        self.manager = manager
        self.voice = voice
        self.host = host
        self.port = int(getattr(cfg, "phone_port", 47821))
        self.https_port = int(getattr(cfg, "phone_https_port", 8443))

        self.phones = Phones(Path(cfg.app_dir) / FILE)
        push_kwargs = {}
        if push_post is not None:
            push_kwargs["post"] = push_post
        if push_run is not None:
            push_kwargs["run"] = push_run
        self.push = Notifications(self.phones, Path(cfg.app_dir) / KEYS_FILE, **push_kwargs)
        self.tailscale = (
            tailscale if tailscale is not None else Tailscale(https_port=self.https_port)
        )
        self.hub = CodohPhoneHub(
            push=self.push,
            phones=self.phones,
            voice=voice,
            theme=getattr(cfg, "theme", "system"),
            page=for_page(cfg),
        )
        try:  # the user's own themes, so a phone can wear one from the start
            self.hub.set_custom_themes(custom_themes.all_themes(Path(cfg.app_dir)))
        except Exception:
            log.debug("Codoh phone: couldn't read the custom themes", exc_info=True)
        self.machines = Machines(
            Path(cfg.app_dir), manager, address=self._address, peers=self.tailscale.peers
        )
        self.app = CodohPhoneApp(
            cfg, manager, self.hub, self.phones, web_dir=web_dir, machines=self.machines
        )
        self._server_class = server_class
        self._http: PhoneHTTPServer | None = None
        self._running = False
        self.error = ""  # why it couldn't start (its port is taken)

    @property
    def running(self) -> bool:
        return self._running

    def start(self) -> None:
        if self._running:
            return
        self.port = int(getattr(self.cfg, "phone_port", self.port))
        self.hub.start()
        if self._server_class is not None:
            http = self._server_class(self.app, self.port)
        else:
            http = PhoneHTTPServer(
                self.app,
                self.port,
                host=self.host,
                server_name="Codoh",
                thread_name="codoh-phone",
                handler_class=make_handler(
                    self.app,
                    server_name="Codoh",
                    max_body=MAX_VOICE + MAX_JSON,
                    stream_routes=self.app.door.streams(),
                ),
            )
        try:
            http.start()
        except OSError:
            self.hub.close()
            self.error = PORT_TAKEN.format(port=self.port)
            raise
        self.error = ""
        self.port = int(getattr(http, "port", self.port))
        self._http = http
        self._running = True

    def stop(self) -> None:
        self.error = ""
        if not self._running and self._http is None:
            return
        self._running = False
        tunnel = getattr(self.manager, "tunnel", None)
        if tunnel is not None:  # nothing answers at the public address now
            tunnel.stop()
        self.hub.close()
        http, self._http = self._http, None
        if http is not None:
            http.stop()

    def _address(self) -> str:
        """Where another computer reaches this one ("" when it can't)."""
        if not self.running:
            return ""
        if self.machines.local:  # trying it out with two copies of Codoh on one computer
            return f"http://{self.host}:{self.port}"
        found = self.tailscale.state(self.port)
        return found.get("address", "") if found.get("shared") else ""

    def machines_state(self) -> dict:
        """Settings > Other computers: the linked ones, and what's still missing to link one."""
        self.machines.look_again()
        found = self.tailscale.state(self.port)
        needs = ""
        if not self.machines.local:
            if not found.get("installed"):
                needs = "install"
            elif not found.get("running"):
                needs = "sign_in"
            elif not self.running or not found.get("shared"):
                needs = "share"
        return {"ok": True, "name": self.machines.me["name"], "needs": needs,
                "why": found.get("error", ""), "machines": self.machines.list(),
                "auto": self.machines.desk.spread.on()}  # fmt: skip

    def notify(self, chat: str, text: str, away: bool = False) -> bool:
        return self.hub.notify(chat, text, away=away)

    def _phone_rows(self) -> list[dict]:
        rows = []
        for p in self.phones.own():
            rows.append(
                {
                    "id": p["id"],
                    "name": p["name"],
                    "added": p.get("added"),
                    "seen": p.get("seen"),
                    "last_seen": _format_last_seen(p.get("seen")),
                    "push": self.push.has(p["id"]),
                }
            )
        return rows

    def state(self) -> dict:
        ts = self.tailscale.state(self.port)
        return {
            "available": True,
            "enabled": bool(getattr(self.cfg, "phone", False)),
            "running": self.running,
            "error": self.error,
            "port": int(self.port),
            "https_port": int(self.https_port),
            "phone_terminal": policy.phone_terminal(self.cfg),
            "phones": self._phone_rows(),
            "tailscale": ts,
        }

    def base(self, other: str = "") -> str:
        """The address of the phone page: `other` (the tunnel's), else the Tailscale one, else
        this computer's own."""
        ts = {} if other else self.tailscale.state(self.port)
        there = other or (ts.get("address") if ts.get("running") else "")
        return there or f"http://{self.host}:{self.port}"

    def pair_code(self, base: str = "") -> dict:
        """`base`: the address the phone goes to (the tunnel's), else the Tailscale one."""
        code = self.phones.new_code()
        url = f"{self.base(base)}/#pair={code}"
        try:
            svg = qr_svg(url)
        except Exception:
            log.debug("Couldn't render pairing QR SVG", exc_info=True)
            svg = ""
        return {
            "ok": True,
            "code": code,
            "url": url,
            "qr_svg": svg,
            "expires_in": CODE_SECONDS,
        }

    def unpair(self, phone_id: str) -> dict:
        removed = self.phones.remove(str(phone_id or ""))
        if not removed:
            return {"ok": False, "error": "That phone isn't paired."}
        return {"ok": True, "phone": self.state()}

    def tailscale_share(self) -> dict:
        res = self.tailscale.share(self.port)
        st = self.state()
        if not res.get("ok"):
            return {**res, "phone": st}
        return {
            "ok": True,
            "address": (st.get("tailscale") or {}).get("address", ""),
            "phone": st,
        }

    def tailscale_unshare(self) -> dict:
        ok = self.tailscale.unshare()
        st = self.state()
        if not ok:
            return {"ok": False, "error": "Couldn't stop sharing Codoh on Tailscale.", "phone": st}
        return {"ok": True, "phone": st}

    def __enter__(self) -> CodohPhoneServer:
        self.start()
        return self

    def __exit__(self, *exc) -> None:
        self.stop()
