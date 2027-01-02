"""The phone page's web server: 127.0.0.1 only; Tailscale Serve shares it with your phones
over HTTPS (phone/tailscale.py).

`PhoneApp.handle(method, path, headers, body)` answers one request (tests call it directly);
`PhoneServer` is the thin HTTP part around it. Every API call except pairing needs the key of a
paired phone (`Authorization: Bearer <key>`).
"""

import json
import logging
import re
import secrets
import threading
from collections import OrderedDict
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from abdoh import day_chat, looks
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
from abdoh_core.layout import LayoutStore, arranged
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
    file_answer,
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
SHARED = ("board.js", "kept_page.js", "back.js", "arrange.js", "wakeup.js", "timerange.js",
          "looks.js", "find.js", "need.js", "when.js", "markdown.js",
          # your pages (ABDOH_EPIC_29.md), loaded when they're first opened
          "pages.css", "pagebook.js", "pagekit.js", "pageparts.js", "pageview.js", "pagecards.js",
          "demopages.js")  # fmt: skip
_FRAME = re.compile(r"/page-app/([0-9a-f]{32})")
MAX_FRAME = 1_000_000  # bytes of a little app on a page of yours
FRAMES = 24  # of them, kept for the phone
# It runs without the page around it, your data or the internet, as in the window.
FRAME_SECURITY = {
    "Content-Security-Policy": (
        "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; "
        "style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; "
        "frame-ancestors 'self'"
    ),
    "X-Frame-Options": "SAMEORIGIN",
    "Cache-Control": "no-store",
}
_MEDIA = re.compile(r"/media/([0-9a-f]{32})")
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
        settings=None,
        remote=None,
        ui_web: Path = UI_WEB_DIR,
        pages=None,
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
        self.ui_web = Path(ui_web)
        self.pages = pages  # (your pages, may the AI use them?), or None
        self._frames: OrderedDict[str, bytes] = OrderedDict()
        self._frames_lock = threading.Lock()

    def _push_store(self):
        return self.hub.push

    def handle_non_api(
        self, method: str, route: str, query: dict, headers: dict
    ) -> Response | None:
        media = _MEDIA.fullmatch(route)
        if media:
            return self._media(method, media.group(1), query, headers)
        frame = _FRAME.fullmatch(route)
        if frame and method in ("GET", "HEAD"):
            with self._frames_lock:
                found = self._frames.get(frame.group(1))
            if found is None:
                return Response(404, b"Open the page again.", "text/plain; charset=utf-8")
            return Response(200, found, "text/html; charset=utf-8", dict(FRAME_SECURITY))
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

    def _api(self, method: str, route: str, query: dict, body: bytes, phone: dict) -> Response:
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
            said = str(data.get("text") or "")
            text = self.hub.ask(said, bool(data.get("speak")), phone["id"],
                                files=files, camera=str(data.get("camera") or ""))  # fmt: skip
            # only files: they're kept, and nothing will be answered
            return answer({"ok": True, "text": text, "quiet": bool(files) and not said.strip()})
        if route == "/api/pages":  # your pages: {"do", "args", "speak"} (desk.PagesDesk)
            return answer(self._pages(_json(body), phone))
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
        if route == "/api/sound":  # "Say it again" on a message: its sound, in Abdoh's voice
            text = str(_json(body[:MAX_JSON]).get("text") or "").strip()
            return answer({"ok": True, "audio": self.hub.sound(text) if text else None})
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
        if route == "/api/wake":  # wake-up calls: {"do", "id", "fields"} (story 344B)
            data = _json(body[:MAX_JSON])
            fields = data.get("fields")
            return answer(self.hub.wake(str(data.get("do") or ""), str(data.get("id") or ""),
                                        fields if isinstance(fields, dict) else {},
                                        phone["id"]))  # fmt: skip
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

    def _pages(self, data: dict, phone: dict) -> dict:
        """What the phone does with your pages; "frame": an app of one, to run in a frame."""
        from abdoh.pages.desk import PagesDesk
        from abdoh.pages.store import PHONE

        if self.pages is None:
            raise PhoneError("Your pages can't be opened from here.")
        what, args = str(data.get("do") or ""), data.get("args")
        args = args if isinstance(args, list) else []
        if what == "frame":
            return self._frame(str(args[0]) if args else "")
        live, allowed = self.pages

        def ask(text: str) -> None:
            self.hub.ask(text, bool(data.get("speak")), phone["id"])

        return PagesDesk(live, ask, by=PHONE, where="phone", allowed=allowed).run(what, args)

    def _frame(self, html: str) -> dict:
        raw = html.encode("utf-8", "replace")
        if not raw or len(raw) > MAX_FRAME:
            raise PhoneError("That app is too big for the phone. Open the page on your computer.")
        with self._frames_lock:
            key = next((k for k, v in self._frames.items() if v == raw), "") or secrets.token_hex(
                16
            )
            self._frames[key] = raw
            self._frames.move_to_end(key)
            while len(self._frames) > FRAMES:
                self._frames.popitem(last=False)
        return {"ok": True, "src": f"/page-app/{key}"}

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
        extra = dict(MEDIA_SECURITY)
        if found.name:
            extra["Content-Disposition"] = f"{how}; filename*=UTF-8''{quote(found.name)}"
        if found.data is not None:
            return Response(200, found.data, kind, extra)
        if not found.path or not found.path.is_file():
            return Response(404, b"That file isn't there any more.", "text/plain; charset=utf-8")
        return file_answer(found.path, kind, extra, headers)

    def _static(self, method: str, route: str) -> Response:
        return self.serve_static(method, route)


_ROUTES = {"/api/state", "/api/events", "/api/text", "/api/voice", "/api/stop", "/api/forget",
           "/api/controls", "/api/control", "/api/call", "/api/screen", "/api/clipboard",
           "/api/upload", "/api/board_pdf", "/api/live", "/api/live/screens",
           "/api/settings", "/api/push", "/api/push/key", "/api/presence", "/api/input",
           "/api/lamps", "/api/lamp", "/api/commands", "/api/ask", "/api/share",
           "/api/shortcut", "/api/wake", "/api/camera", "/api/where", "/api/look",
           "/api/sound", "/api/pages"}  # fmt: skip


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
                 clipboard=None, set_clipboard=None, live=None, settings=None,
                 starts=None, alarms=None, cancel_alarm=None, more_time=None,
                 remote_allowed=None, lamps=None,
                 commands=None, wakeups=None, server_class=None, pages=None):  # fmt: skip
        from abdoh.phone.files import upload_folder
        from abdoh_core.phone.push import KEYS_FILE, PushStore

        self._folder = cfg.app_dir
        self.port = cfg.phone_port
        self.phones = Phones(cfg.app_dir / FILE)
        self.push = PushStore(self.phones, cfg.app_dir / KEYS_FILE)
        self.hub = PhoneHub(bus, hear=hear, voice=voice, modes=modes, screen=screen,
                            uploads_to=lambda: upload_folder(cfg), clipboard=clipboard,
                            set_clipboard=set_clipboard, live=live, push=self.push,
                            starts=starts,
                            alarms=alarms, cancel_alarm=cancel_alarm, more_time=more_time,
                            lamps=lamps, commands=commands, order=self._order,
                            wakeups=wakeups,
                            camera_to=lambda: cfg.app_dir / CAMERA_FOLDER,
                            lines=day_chat.texts(day_chat.load(cfg)),
                            theme=getattr(cfg, "theme", "system"),
                            look=lambda: looks.worn(cfg.app_dir))  # fmt: skip
        # The phone may use the mouse and keyboard: as the settings say now (they change)
        allowed = remote_allowed or (lambda: False)
        self.remote = Remote(live, bus, allowed) if live is not None else None
        self.app = PhoneApp(self.hub, self.phones, settings=settings, remote=self.remote,
                            pages=pages)  # fmt: skip
        self.server = (server_class or PhoneServer)(self.app, self.port)

    def _order(self, place: str, names: list[str]) -> list[str]:
        """The modes, commands or lamps as the window has them, new ones last."""
        saved = LayoutStore.of(self._folder).place(place).get("order", [])
        return arranged(saved, names, new_last=True)

    def start(self) -> None:
        self.server.start()  # first: a taken port leaves nothing half-started
        self.hub.start()
        self.hub.prune_camera(force=True)  # pictures left from before

    def stop(self) -> None:
        if self.remote is not None:
            self.remote.stop()
        self.hub.close()
        self.server.stop()
