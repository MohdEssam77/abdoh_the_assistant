"""The phone page's web server: 127.0.0.1 only; Tailscale Serve shares it with your phones
over HTTPS (phone/tailscale.py).

`PhoneApp.handle(method, path, headers, body)` answers one request (tests call it directly);
`PhoneServer` is the thin HTTP part around it. Every API call except pairing needs the key of a
paired phone (`Authorization: Bearer <key>`).
"""

import json
import logging
import re
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from abdoh.phone.files import MAX_UPLOAD
from abdoh.phone.hub import (
    CAMERA_FOLDER,
    MAX_CAMERA,
    MAX_CLIPBOARD,
    PhoneError,
    PhoneGone,
    PhoneHub,
)
from abdoh.phone.media import SHOWN
from abdoh.phone.remote import MAX_TEXT as MAX_INPUT_TEXT
from abdoh.phone.remote import PhoneRefused, Remote
from abdoh_core.phone.devices import FILE, SHORTCUTS, Phones
from abdoh_core.phone.http_base import (
    _NAME,  # noqa: F401
    CHUNK,  # noqa: F401
    HOST,
    MAX_JSON,
    MAX_VOICE,
    MEDIA_SECURITY,
    NOT_PAIRED,
    OLD_CODE,
    SECURITY,  # noqa: F401
    TYPES,  # noqa: F401
    BadRequestError,
    PhoneHTTPBase,
    PhoneHTTPServer,
    Response,
    _QuietThreadingHTTPServer,
    answer,
    bearer_token,
    error,
    make_handler,
    parse_json,
)
from abdoh_core.web import SHARED_WEB_DIR

log = logging.getLogger(__name__)

WEB_DIR = Path(__file__).resolve().parent / "web"
# Shared web assets live in abdoh_core/web; board.js stays in abdoh/ui/web.
UI_WEB_DIR = Path(__file__).resolve().parents[1] / "ui" / "web"
SHARED_DIR = SHARED_WEB_DIR
# the window's scripts, for the phone
SHARED = ("board.js", "markdown.js", "mentions.js", "graph.js", "logos.js")
_MEDIA = re.compile(r"/media/([0-9a-f]{32})")
_RANGE = re.compile(r"bytes=(\d*)-(\d*)")
# Siri and the share sheet (story 163): what a Shortcut's key may do, and what Siri says when
# its key is gone.
SHORTCUT_ROUTES = frozenset({"/api/ask", "/api/share", "/api/look"})
SHORTCUT_GONE = ("Abdoh doesn't know this Shortcut any more. Set it up again: Add to Siri, in "
                 "Abdoh on your phone.")  # fmt: skip
ONLY_ASKS = "A Shortcut may only ask Abdoh things."


def _bearer(headers: dict) -> str | None:
    return bearer_token(headers)


def _spoken(response: Response, text: str = "") -> Response:
    """An error for a Shortcut: with "text" too, which it says (Siri) or shows."""
    try:
        data = json.loads(response.body)
    except ValueError:
        data = {}
    message = text or str(data.get("error") or "Something went wrong on your computer.")
    return answer({"ok": False, "error": message, "text": message}, response.status)


def _json(body: bytes) -> dict:
    try:
        return parse_json(body, 0)
    except BadRequestError as e:
        raise PhoneError(str(e)) from None


class PhoneApp(PhoneHTTPBase):
    def __init__(
        self,
        hub: PhoneHub,
        phones: Phones,
        web: Path = WEB_DIR,
        shared: Path = SHARED_DIR,
        codoh=None,
        settings=None,
        remote=None,
        ui_web: Path = UI_WEB_DIR,
    ):
        super().__init__(
            phones,
            web,
            shared_dir=shared,
            extra_web_dirs=(ui_web,),
            shared_names=SHARED,
            app_name="Abdoh",
            not_paired_message=NOT_PAIRED,
            old_code_message=OLD_CODE,
        )
        self.hub = hub
        self.remote = remote  # the phone as a remote control (remote.py), or None
        self.settings = settings  # (view(), change(key, value)): Abdoh's own settings
        self.codoh = codoh  # the app's Codoh, when it's there (a function: made when needed)
        self.ui_web = Path(ui_web)

    def _push_store(self):
        return self.hub.push

    def handle_non_api(
        self, method: str, route: str, query: dict, headers: dict
    ) -> Response | None:
        media = _MEDIA.fullmatch(route)
        if media:
            return self._media(method, media.group(1), query, headers)
        if method == "POST" and route == "/share":  # Android's share sheet, without the app's
            return Response(303, b"", "text/plain", {"Location": "/?shared=0"})  # service worker
        return None

    def handle(self, method: str, path: str, headers: dict, body: bytes = b"") -> Response:
        """One request. `headers` with lowercase names."""
        url = urlsplit(path)
        route = url.path
        query = {k: v[-1] for k, v in parse_qs(url.query).items()}
        if not route.startswith("/api/"):
            custom = self.handle_non_api(method, route, query, headers)
            return custom if custom is not None else self.serve_static(method, route)
        response = self._checked(method, route, query, headers, body)
        if route in SHORTCUT_ROUTES and response.status >= 400:  # Siri says why
            return _spoken(response, SHORTCUT_GONE if response.status == 401 else "")
        return response

    def _checked(self, method: str, route: str, query: dict, headers: dict, body: bytes):
        try:
            if route == "/api/pair":
                if method != "POST":
                    return error(405, "Not allowed.")
                return self.pair_request(headers, body)
            phone = self.authenticate(headers)
            if phone is None:
                return error(401, self.not_paired_message)
            if phone.get("kind") == SHORTCUTS and route not in SHORTCUT_ROUTES:
                return error(403, ONLY_ASKS)
            return self._api(method, route, query, body, phone)
        except BadRequestError as e:
            return error(400, str(e))
        except PhoneGone as e:
            return error(410, str(e))
        except PhoneRefused as e:
            return error(403, str(e))
        except PhoneError as e:
            return error(400, str(e))

    def _codoh(self, method: str, route: str, query: dict, body: bytes, phone: dict) -> Response:
        """Codoh from the phone (phone/codoh.py)."""
        from abdoh.phone import codoh as desk

        try:
            codoh = self.codoh() if self.codoh is not None else None
        except Exception:
            log.exception("Codoh isn't there for the phone")
            codoh = None
        if codoh is None:
            raise PhoneError(desk.NO_CODOH)
        control = bool(getattr(getattr(codoh, "cfg", None), "phone_control", False))
        try:
            if method == "GET":
                if route not in desk.GETS and not route.startswith("/api/codoh/term/"):
                    return error(404, "Not found.")
                return answer(desk.get(codoh, route, query, control))
            if method != "POST":
                return error(405, "Not allowed.")
            if route == "/api/codoh/dictate":  # the phone's audio, as text for the box only
                if len(body) > MAX_VOICE:
                    raise PhoneError("That recording is too long: a minute at most.")
                return answer({"ok": True, "text": self.hub._transcribe(body)})
            data = _json(body[: MAX_VOICE + MAX_JSON])
            chat_id = str(data.get("id") or "")
            if route in ("/api/codoh/send", "/api/codoh/answer"):
                self.hub.codoh_sent(chat_id, phone["id"])  # what the chat needs goes to this phone
            if route == "/api/codoh/send":
                attachments = [a for a in data.get("attachments") or [] if isinstance(a, dict)]
                route_to = str(data.get("route") or "")
                return answer(codoh.send(chat_id, str(data.get("text") or ""), by_phone=True,
                                         attachments=attachments,
                                         route="" if route_to == "auto" else route_to))  # fmt: skip
            if route == "/api/codoh/stop":
                return answer(codoh.stop(chat_id))
            if route == "/api/codoh/answer":
                answers = data.get("answers") if isinstance(data.get("answers"), dict) else None
                decision = str(data.get("decision") or "")
                if decision not in ("allow", "always", "deny"):
                    raise PhoneError("That answer isn't one Codoh knows.")
                return answer(codoh.answer(chat_id, str(data.get("item") or ""), decision,
                                           answers))  # fmt: skip
            if route == "/api/codoh/new":
                pick = {k: str(data.get(k) or "") for k in ("folder", "text", "account", "model",
                                                            "mode")}  # fmt: skip
                made = desk.new_chat(codoh, pick["folder"], pick["text"], pick["account"],
                                     pick["model"], pick["mode"])  # fmt: skip
                self.hub.codoh_sent(str(made.get("chat") or ""), phone["id"])
                return answer(made)
            return answer(desk.post(codoh, route, data, control))
        except LookupError as e:  # a folder Codoh doesn't know
            if isinstance(e, KeyError):
                return error(404, "Not found.")
            raise PhoneRefused(str(e)) from None
        except PermissionError as e:  # the terminal, without phone_control
            raise PhoneRefused(str(e)) from None
        except ValueError as e:
            raise PhoneError(str(e)) from None

    def _api(self, method: str, route: str, query: dict, body: bytes, phone: dict) -> Response:
        if route == "/api/codoh" or route.startswith("/api/codoh/"):
            return self._codoh(method, route, query, body, phone)
        if method == "GET" and route == "/api/state":
            return answer({**self.hub.state(), "phone": phone["name"], "phone_id": phone["id"]})
        if method == "GET" and route == "/api/events":
            try:
                after = int(query.get("after", "0"))
            except ValueError:
                after = 0
            return answer(self.hub.events(after, phone=phone["id"],
                                          hidden=query.get("hidden") == "1"))  # fmt: skip
        if method == "GET" and route == "/api/controls":
            return answer(self.hub.controls())
        if method == "GET" and route == "/api/shortcut":  # has this phone's Shortcuts a key?
            return answer({"ok": True, "made": self.phones.has_shortcuts(phone["id"])})
        if method == "GET" and route == "/api/commands":  # your commands (story 162)
            return answer(self.hub.commands())
        if method == "GET" and route == "/api/lamps":  # the lamps, as they are now (story 161)
            return answer(self.hub.lamps())
        if route == "/api/push/key":
            if method != "GET":
                return error(405, "Not allowed.")
            return self.push_key_request(phone)
        if route == "/api/push":  # notifications on this phone (story 158)
            return self.push_request(method, body, phone)
        if route == "/api/settings":  # the phone's Settings (story 157)
            if self.settings is None:
                raise PhoneError("Abdoh's settings can't be changed from here.")
            view, change = self.settings
            if method == "GET":
                return answer({"ok": True, "sections": view()})
            if method != "POST":
                return error(405, "Not allowed.")
            data = _json(body[:MAX_JSON])
            return answer(change(str(data.get("key") or ""), data.get("value")))
        if method == "GET" and route == "/api/live/screens":
            if self.hub.live is None:
                raise PhoneError("Abdoh can't show the screen here.")
            screens = [{"id": s.id, "label": s.label, "primary": s.primary}
                       for s in self.hub.live.screens()]  # fmt: skip
            # "control": the phone may use the mouse and keyboard (the permission is on)
            control = self.remote is not None and self.remote.allowed()
            return answer({"ok": True, "screens": screens, "control": control})
        if method == "GET" and route == "/api/live":  # the next frame (story 155)
            if self.hub.live is None:
                raise PhoneError("Abdoh can't show the screen here.")
            try:
                after = int(query.get("after", "0"))
            except ValueError:
                after = 0
            found = self.hub.live.frame(str(query.get("screen") or "follow"), after)
            if found is None:
                return Response(204, b"", "text/plain", {"Cache-Control": "no-store"})
            number, jpeg, label, screen = found
            return Response(200, jpeg, "image/jpeg", {"Cache-Control": "no-store",
                            "X-Frame": str(number), "X-Screen": quote(label),
                            "X-Screen-Id": quote(screen)})  # fmt: skip
        if method == "GET" and route == "/api/clipboard":
            return answer({"ok": True, "text": self.hub.clipboard()})
        if method == "GET" and route.startswith("/api/audio/"):
            from abdoh.phone.hub import is_mp3

            audio_bytes = self.hub.audio(route.rsplit("/", 1)[-1])
            if audio_bytes is None:
                return error(404, "That reply's sound is gone.")
            mime = "audio/mpeg" if is_mp3(audio_bytes) else "audio/wav"
            return Response(200, audio_bytes, mime, {"Cache-Control": "no-store"})
        if method != "POST":
            return error(405 if route in _ROUTES else 404, "Not found.")
        if route == "/api/text":
            data = _json(body[:MAX_JSON])
            files = [str(f) for f in data.get("files") or [] if isinstance(f, str)]
            self.hub.quiet = False
            text = self.hub.ask(str(data.get("text") or ""), bool(data.get("speak")), phone["id"],
                                files=files, camera=str(data.get("camera") or ""))  # fmt: skip
            return answer({"ok": True, "text": text, "quiet": self.hub.quiet})
        if route == "/api/clipboard":
            data = _json(body[: MAX_JSON + MAX_CLIPBOARD * 4])
            self.hub.put_clipboard(str(data.get("text") or ""))
            return answer({"ok": True})
        if route == "/api/voice":
            if len(body) > MAX_VOICE:
                raise PhoneError("That recording is too long: a minute at most.")
            speak = query.get("speak") == "1"
            camera = str(query.get("camera") or "")
            handsfree = query.get("handsfree") == "1"
            if query.get("over") == "1":  # said over Abdoh's answer on a call (story 146)
                return answer(
                    {
                        "ok": True,
                        **self.hub.hear_over(
                            body, speak, phone["id"], camera=camera, handsfree=handsfree
                        ),
                    }
                )
            files = [f for f in str(query.get("files") or "").split(",") if f]
            in_call = query.get("call") == "1"
            heard = self.hub.hear(
                body,
                speak,
                phone["id"],
                files=files,
                camera=camera,
                in_call=in_call,
                handsfree=handsfree,
            )
            return answer({"ok": True, "text": heard})
        if route == "/api/stop":
            self.hub.stop()
            return answer({"ok": True})
        if route == "/api/camera":  # the camera's picture for the next request (story 164)
            if len(body) > MAX_CAMERA:
                raise PhoneError("That camera picture is too big.")
            return answer({"ok": True, "id": self.hub.save_camera(body)})
        if route == "/api/ask":  # "Hey Siri, ask Abdoh": the whole answer (story 163)
            data = _json(body[:MAX_JSON])
            owner = phone.get("owner") or phone["id"]
            return answer(self.hub.ask_wait(str(data.get("text") or ""), phone["id"], owner))
        if route == "/api/look":  # sent as a form, a piece at a time: look()
            raise PhoneError("Send the screenshot as a form, with the screen and the question.")
        if route == "/api/share":  # the share sheet, a link or text (files: share())
            data = _json(body[:MAX_JSON])
            owner = phone.get("owner") or phone["id"]
            return answer(self.hub.share(data, [], phone["id"], owner))
        if route == "/api/shortcut":  # this phone's Shortcuts' key: made anew
            try:
                key = self.phones.pair_shortcuts(phone["id"])
            except ValueError as e:
                raise PhoneError("Only the phone itself can set up its Shortcuts.") from e
            return answer({"ok": True, "key": key})
        if route == "/api/lamp":  # {id, on | brightness | scene | color}
            self.hub.set_lamp(_json(body[:MAX_JSON]))
            return answer({"ok": True})
        if route == "/api/input":  # a tap, a drag, a scroll, typing (story 160)
            if self.remote is None:
                raise PhoneError("The phone can't use this computer's mouse and keyboard.")
            data = _json(body[: MAX_JSON + MAX_INPUT_TEXT * 4])
            return answer(self.remote.handle(phone, data))
        if route == "/api/where":  # where this phone is now, or forget it (story 176)
            data = _json(body[:MAX_JSON])
            if data.get("forget"):
                self.phones.set_where(phone["id"], None)
                return answer({"ok": True})
            if not self.phones.set_where(phone["id"], data):
                raise PhoneError("That isn't a place.")
            return answer({"ok": True})
        if route == "/api/presence":  # the page came to the front, or went to the background
            data = _json(body[:MAX_JSON])
            self.hub.presence(phone["id"], bool(data.get("visible")))
            return answer({"ok": True})
        if route == "/api/board_pdf":  # the board's Save as PDF
            self.hub.board_pdf(phone["id"])
            return answer({"ok": True})
        if route == "/api/screen":  # the live view's Picture: into the conversation
            data = _json(body[:MAX_JSON]) if body else {}
            key = self.hub.screen_now(str(data.get("screen") or ""), phone["id"])
            return answer({"ok": True, "id": key})
        if route == "/api/call":  # Abdoh's call: answered, declined or missed (story 194)
            data = _json(body[:MAX_JSON])
            try:
                which = int(data.get("id") or 0)
            except (TypeError, ValueError):
                raise PhoneError("That isn't a call.") from None
            self.hub.call_answer(which, str(data.get("outcome") or ""))
            return answer({"ok": True})
        if route == "/api/control":
            data = _json(body[:MAX_JSON])
            self.hub.control(str(data.get("kind") or ""), str(data.get("value") or ""),
                             bool(data.get("speak")), phone["id"])  # fmt: skip
            return answer({"ok": True})
        if route == "/api/forget":
            if self.remote is not None:
                self.remote.forget(phone["id"])  # unpaired mid-use: the mouse is let go
            return self.forget_request(phone)
        return error(404, "Not found.")

    def upload(self, headers: dict, path: str, reader, length: int) -> Response:
        """POST /api/upload?name=...: a file from the phone, its bytes read from `reader` a
        piece at a time (never all in memory). Checked before any of it is read."""
        phone = self.phones.check(_bearer(headers))
        if phone is None:
            return error(401, NOT_PAIRED)
        if phone.get("kind") == SHORTCUTS:  # its files come with /api/share
            return error(403, ONLY_ASKS)
        query = {k: v[-1] for k, v in parse_qs(urlsplit(path).query).items()}
        try:
            return answer({"ok": True, **self.hub.save(query.get("name", ""), reader, length)})
        except PhoneError as e:
            return error(400, str(e))

    def share(self, headers: dict, reader, length: int) -> Response:
        """POST /api/share as a form (the share sheet's Shortcut): files, a link or text, and
        what to do with it. The body is read a piece at a time, like an upload."""
        phone = self.phones.check(_bearer(headers))
        if phone is None:
            return _spoken(error(401, NOT_PAIRED), SHORTCUT_GONE)
        owner = phone.get("owner") or phone["id"]
        kind = str(headers.get("content-type") or "")
        try:
            if kind.lower().startswith("multipart/"):
                fields, files = self.hub.save_form(reader, length, kind)
            else:
                if length > MAX_JSON:
                    raise PhoneError("That's too much text to share.")
                fields, files = _json(reader.read(length) if length > 0 else b""), []
            return answer(self.hub.share(fields, files, phone["id"], owner))
        except PhoneError as e:
            return _spoken(error(400, str(e)))

    def look(self, headers: dict, reader, length: int) -> Response:
        """POST /api/look as a form ("Abdoh, look", the Back Tap Shortcut): a screenshot of the
        phone and a question; the whole answer comes back, for the Shortcut to say."""
        phone = self.phones.check(_bearer(headers))
        if phone is None:
            return _spoken(error(401, NOT_PAIRED), SHORTCUT_GONE)
        owner = phone.get("owner") or phone["id"]
        try:
            return answer(self.hub.look(reader, length, str(headers.get("content-type") or ""),
                                        phone["id"], owner))  # fmt: skip
        except PhoneError as e:
            return _spoken(error(400, str(e)))

    def _media(self, method: str, key: str, query: dict, headers: dict) -> Response:
        """A picture or a file behind its secret link (media.py). ?download=1: saved, not
        shown; and anything a phone shouldn't open as a page of this site is only saved."""
        if method not in ("GET", "HEAD"):
            return error(405, "Not allowed.")
        found = self.hub.media.get(key)
        if found is None:
            return Response(404, b"This link has expired.", "text/plain; charset=utf-8")
        kind = found.type if found.type in SHOWN else "application/octet-stream"
        how = "attachment" if query.get("download") == "1" or kind not in SHOWN else "inline"
        extra = {**MEDIA_SECURITY, "Accept-Ranges": "bytes"}
        if found.name:
            extra["Content-Disposition"] = f"{how}; filename*=UTF-8''{quote(found.name)}"
        if found.data is not None:
            return Response(200, found.data, kind, extra)
        if not found.path or not found.path.is_file():
            return Response(404, b"That file isn't there any more.", "text/plain; charset=utf-8")
        size = found.path.stat().st_size
        start, length, status = 0, size, 200
        asked = _RANGE.fullmatch(str(headers.get("range") or "").strip())
        if asked and size and (asked.group(1) or asked.group(2)):  # a piece (video, PDF)
            if asked.group(1):
                start = int(asked.group(1))
                end = min(int(asked.group(2)) if asked.group(2) else size - 1, size - 1)
            else:  # the last N bytes
                start, end = max(0, size - int(asked.group(2))), size - 1
            if start > end or start >= size:
                return Response(416, b"", kind, {"Content-Range": f"bytes */{size}"})
            length, status = end - start + 1, 206
            extra["Content-Range"] = f"bytes {start}-{end}/{size}"
        return Response(status, b"", kind, extra, path=found.path, start=start, size=length)

    def _static(self, method: str, route: str) -> Response:
        return self.serve_static(method, route)


_ROUTES = {"/api/state", "/api/events", "/api/text", "/api/voice", "/api/stop", "/api/forget",
           "/api/controls", "/api/control", "/api/call", "/api/screen", "/api/clipboard",
           "/api/upload", "/api/board_pdf", "/api/live", "/api/live/screens",
           "/api/settings", "/api/push", "/api/push/key", "/api/presence", "/api/input",
           "/api/lamps", "/api/lamp", "/api/commands", "/api/ask", "/api/share",
           "/api/shortcut", "/api/camera", "/api/where", "/api/look"}  # fmt: skip


def _handler(app: PhoneApp):
    streams = {
        "/api/upload": lambda h, p, r, n: app.upload(h, p, r, n),
        "/api/share": lambda h, _p, r, n: app.share(h, r, n),
        "/api/look": lambda h, _p, r, n: app.look(h, r, n),
    }
    base = make_handler(
        app,
        server_name="Abdoh",
        max_body=MAX_VOICE + MAX_JSON,
        stream_routes=streams,
        max_drain=MAX_UPLOAD,
    )

    class Handler(base):
        def _upload(self, length: int, share: bool = False, look: bool = False) -> None:
            route = "/api/look" if look else ("/api/share" if share else "/api/upload")
            self._stream(streams[route], length)

    return Handler


class _Server(_QuietThreadingHTTPServer):
    logger = log


class PhoneServer(PhoneHTTPServer):
    """The HTTP server around a PhoneApp, on its own thread."""

    def __init__(self, app: PhoneApp, port: int, host: str = HOST):
        super().__init__(
            app,
            port,
            host=host,
            server_name="Abdoh",
            thread_name="abdoh-phone",
            handler_class=_handler(app),
            server_class=_Server,
        )


class PhoneService:
    """Abdoh from your phone: the paired phones, the hub and the server, started and stopped
    with the Phone switch in Settings."""

    def __init__(self, cfg, bus, hear=None, voice=None, modes=None, screen=None,
                 clipboard=None, set_clipboard=None, codoh=None, live=None, settings=None,
                 alarms=None, cancel_alarm=None, remote_allowed=None, lamps=None,
                 commands=None, server_class=None):  # fmt: skip
        from abdoh.phone.files import upload_folder
        from abdoh_core.phone.push import KEYS_FILE, PushStore

        self.port = cfg.phone_port
        self.phones = Phones(cfg.app_dir / FILE)
        self.push = PushStore(self.phones, cfg.app_dir / KEYS_FILE)
        self.hub = PhoneHub(bus, hear=hear, voice=voice, modes=modes, screen=screen,
                            uploads_to=lambda: upload_folder(cfg), clipboard=clipboard,
                            set_clipboard=set_clipboard, live=live, push=self.push,
                            alarms=alarms, cancel_alarm=cancel_alarm,
                            lamps=lamps, commands=commands,
                            camera_to=lambda: cfg.app_dir / CAMERA_FOLDER,
                            theme=getattr(cfg, "theme", "system"))  # fmt: skip
        # The phone may use the mouse and keyboard: as the settings say now (they change)
        allowed = remote_allowed or (lambda: False)
        self.remote = Remote(live, bus, allowed) if live is not None else None
        self.app = PhoneApp(self.hub, self.phones, codoh=codoh, settings=settings,
                            remote=self.remote)  # fmt: skip
        self.server = (server_class or PhoneServer)(self.app, self.port)

    def start(self) -> None:
        self.server.start()  # first: a taken port leaves nothing half-started
        self.hub.start()
        self.hub.prune_camera(force=True)  # pictures left from before

    def stop(self) -> None:
        if self.remote is not None:
            self.remote.stop()
        self.hub.close()
        self.server.stop()
