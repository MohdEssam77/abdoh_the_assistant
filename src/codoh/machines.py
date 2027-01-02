"""Your other computers: Codoh here shows and uses the chats of Codoh there.

Two computers are linked once, with a code (like a phone, but with keys of their own in
computers.json: a phone's key never opens this door, codoh/phone/door.py). They talk over the
private Tailscale network the phone uses, HTTPS only.

A chat or folder of another computer has that computer's mark in front ("~3f9a01bc~" and its id or
path). `Desk` stands in front of the chat manager for the window and the phone: a call about a
marked one goes to that computer and does there exactly what it would here, everything else goes
to the manager as before. One thread per computer waits for its news, so the list is always there
at once, and a computer that's off never makes you wait.

`move` takes a chat to another computer, or from there to here (codoh/engine/moving.py).
"""

from __future__ import annotations

import base64
import gzip
import http.client
import json
import logging
import os
import platform
import re
import secrets
import socket
import threading
import time
from pathlib import Path
from urllib.parse import quote, unquote, urlencode, urlsplit

from abdoh_core.files import read_saved, write_atomic
from abdoh_core.phone.devices import CODE_SECONDS, Phones, clean_code
from codoh.engine.moving import STEPS, Moves
from codoh.engine.workspace import VIDEO_TYPES
from codoh.spread import Spread

log = logging.getLogger(__name__)

FILE = "machines.json"  # this computer's id, and the ones it's linked with
KEYS_FILE = "computers.json"  # who may come in here (only hashes, as for phones)
CONNECT_SECONDS = 4.0
WATCH_SECONDS = 25.0
READ_SECONDS = 30.0
LONG_SECONDS = 960.0  # git's pushes and pulls may take minutes
RETRY = (2.0, 5.0, 10.0, 20.0, 30.0)  # a computer that's off is looked for this often
SPARE_SECONDS = 15.0  # a connection unused for longer is closed, not used again
CHUNK = 256 * 1024
NAME_LENGTH = 40
_MARKED = re.compile(r"~([0-9a-f]{8})~(.*)", re.S)

# What another computer may ask for: the chat manager's own calls about a chat ...
CHAT_CALLS = frozenset(
    """chat output commands context skills add_skill send reroute side_to_agent react_to box_ask
    box_do queue_edit
    queue_hold queue_move queue_send_now queue_resume queue_remove queue_clear go_on
    attach_project_file attachment_view attach_data where_hint where_info cloud_do stop step_title
    rewind_preview rewind
    rewind_undo fork runs run_save run_delete run_start clear steps_edit steps_action answer
    configure rename name_with_ai delete undelete archive mute export_text send_later
    later_times later_do copy_start copy_fork copy_do term_list term_new term_close term_run
    term_poll term_stop term_clear""".split()
)
# ... and about a project's folder.
FOLDER_CALLS = frozenset(
    """folder_info where_preview forget_folder remove_project project_defaults archive_older
    new_chat changes diff tree tree_many tree_stamps git_stamp read_document read_image
    read_file git_op paths find_files search_text""".split()
)
OTHER_CALLS = frozenset({"models", "search_chats", "archived", "load"})
MOVE_CALLS = frozenset(f"move_{step}" for step in (*STEPS, "stay"))
# Asked again when the connection broke: they change nothing.
LOOKS = frozenset(
    """chat output step_title commands context skills attachment_view where_info where_preview
    rewind_preview runs term_list term_poll folder_info changes diff tree tree_many tree_stamps
    git_stamp read_document read_image read_file paths find_files search_text search_chats
    archived later_times export_text models move_look move_job move_known load""".split()
)
OFF = {"ok": False, "offline": True}
REFUSED = {
    401: "It isn't linked with this computer any more. Link it again.",
    404: "Update Codoh there.",
}


FETCHED_FOR = 3 * 3600  # seconds a video of another computer stays here to be played


def mark(machine: str, value: str) -> str:
    return f"~{machine}~{value}"


def unmark(value) -> tuple[str, str]:
    """(the computer, the id or path there); ("", as it is) for one of this computer."""
    found = _MARKED.fullmatch(str(value or ""))
    return (found[1], found[2]) if found else ("", str(value or ""))


def clean_name(name) -> str:
    return " ".join(str(name or "").split())[:NAME_LENGTH] or "Computer"


def clean_address(address: str, local: bool = False) -> str:
    """https://<computer>.<tailnet>.ts.net:<port>, or "" for anything else: only a computer in the
    private network is ever sent a key. `local`: this computer too, for trying it out."""
    text = str(address or "").strip().rstrip("/")
    if text and "://" not in text:
        text = f"https://{text}"
    try:
        url = urlsplit(text)
        host, port = (url.hostname or "").lower(), url.port
    except ValueError:
        return ""
    if url.path or url.query or url.username or url.password:
        return ""
    if url.scheme == "https" and re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+\.ts\.net", host):
        return f"https://{host}:{port or 8443}"
    if local and url.scheme == "http" and host == "127.0.0.1" and port:
        return f"http://127.0.0.1:{port}"
    return ""


class Unreachable(Exception):
    """The other computer didn't answer: off, asleep, or Codoh isn't open there."""


class Refused(Exception):
    """It answered, but no: `status` 401 (not linked any more), 404 (an older Codoh), ..."""

    def __init__(self, status: int, words: str = ""):
        super().__init__(words or str(status))
        self.status, self.words = status, words


class Line:
    """The connections to one computer. One that was just used is used again (no new handshake)."""

    def __init__(self, address: str, key: str = ""):
        self.address, self.key = address, key
        self._spare: list[tuple[float, http.client.HTTPConnection]] = []
        self._lock = threading.Lock()

    def _connect(self) -> http.client.HTTPConnection:
        url = urlsplit(self.address)
        kind = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
        line = kind(url.hostname, url.port, timeout=CONNECT_SECONDS)
        line.connect()
        line.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        return line

    def _take(self) -> http.client.HTTPConnection | None:
        with self._lock:
            while self._spare:
                since, line = self._spare.pop()
                if time.monotonic() - since < SPARE_SECONDS:
                    return line
                line.close()
        return None

    def _keep(self, line: http.client.HTTPConnection) -> None:
        with self._lock:
            if len(self._spare) < 6:
                self._spare.append((time.monotonic(), line))
                return
        line.close()

    def close(self) -> None:
        with self._lock:
            spare, self._spare = self._spare, []
        for _, line in spare:
            line.close()

    def _headers(self) -> dict:
        found = {"Accept-Encoding": "gzip", "User-Agent": "Codoh"}
        return {**found, "Authorization": f"Bearer {self.key}"} if self.key else found

    def ask(self, method: str, path: str, data: dict | None = None, seconds=READ_SECONDS,
            again: bool = False) -> dict:  # fmt: skip
        """The answer to one request. `again`: it changes nothing, so a connection the other side
        had closed is no reason to give up; anything else is sent on a fresh one, once."""
        body = json.dumps(data).encode() if data is not None else None
        headers = self._headers()
        if body is not None:
            headers["Content-Type"] = "application/json"
        line = self._take() if again else None
        for used in (True, False) if line is not None else (False,):
            try:
                if not used:
                    line = self._connect()
                line.sock.settimeout(seconds)
                line.request(method, path, body, headers)
                got = line.getresponse()
                raw = got.read()
            except (OSError, http.client.HTTPException) as e:
                if line is not None:
                    line.close()
                line = None
                if used:
                    continue
                raise Unreachable(str(e)) from e
            if got.will_close:
                line.close()
            else:
                self._keep(line)
            return _answer(got, raw)
        raise Unreachable("")

    def upload(self, path: str, file: Path, told) -> dict:
        """Send a file; `told(bytes)` as it goes."""
        size = file.stat().st_size
        try:
            line = self._connect()
        except OSError as e:
            raise Unreachable(str(e)) from e
        try:
            line.sock.settimeout(120)
            line.putrequest("POST", path, skip_accept_encoding=True)
            for name, value in self._headers().items():
                line.putheader(name, value)
            line.putheader("Content-Type", "application/octet-stream")
            line.putheader("Content-Length", str(size))
            line.endheaders()
            sent = 0
            with open(file, "rb") as source:
                while piece := source.read(CHUNK):
                    line.send(piece)
                    sent += len(piece)
                    told(sent)
            got = line.getresponse()
            return _answer(got, got.read())
        except (OSError, http.client.HTTPException) as e:
            raise Unreachable(str(e)) from e
        finally:
            line.close()

    def download(self, path: str, file: Path, told, seconds: float = 120) -> dict:
        """A file from there; its headers."""
        try:
            line = self._connect()
        except OSError as e:
            raise Unreachable(str(e)) from e
        try:
            line.sock.settimeout(seconds)
            headers = {**self._headers(), "Accept-Encoding": "identity"}
            line.request("GET", path, headers=headers)
            got = line.getresponse()
            if got.status != 200:
                _answer(got, got.read())
            size, had = int(got.headers.get("Content-Length") or 0), 0
            with open(file, "wb") as target:
                while piece := got.read(CHUNK):
                    target.write(piece)
                    had += len(piece)
                    told(had)
            if had != size:
                raise Unreachable("cut")
            return {k.lower(): v for k, v in got.headers.items()}
        except (OSError, http.client.HTTPException) as e:
            raise Unreachable(str(e)) from e
        finally:
            line.close()


def _answer(got: http.client.HTTPResponse, raw: bytes) -> dict:
    if got.headers.get("Content-Encoding") == "gzip":
        raw = gzip.decompress(raw)
    try:
        data = json.loads(raw)
    except ValueError:
        data = {}
    data = data if isinstance(data, dict) else {}
    if got.status != 200:
        raise Refused(got.status, str(data.get("error") or ""))
    return data


class Machine:
    """One linked computer, as this one knows it now."""

    def __init__(self, link: dict):
        self.link = link
        self.line = Line(link.get("address", ""), link.get("key", ""))
        self.online = False
        self.why = ""  # why not, when it's more than being off
        self.state: dict = {}  # its folders and chats, as it told them last
        self.live: dict = {}
        self.stop = threading.Event()
        self.wake = threading.Event()  # look for it now, not when the next try is due

    def close(self) -> None:
        self.stop.set()
        self.wake.set()
        self.line.close()

    @property
    def id(self) -> str:
        return self.link["id"]

    @property
    def name(self) -> str:
        return self.link.get("name") or "Computer"


class Machines:
    def __init__(self, app_dir: Path, manager, *, address=lambda: "", peers=lambda: [],
                 local: bool | None = None, projects: Path | None = None):  # fmt: skip
        """`address()`: where the others reach this computer ("" when they can't); `peers()`: the
        computers in the private network ({name, address, online})."""
        self.path = Path(app_dir) / FILE
        self.manager = manager
        self.address = address
        self.peers = peers
        self.local = bool(os.environ.get("CODOH_LOCAL_MACHINES")) if local is None else local
        self.keys = Phones(Path(app_dir) / KEYS_FILE)
        self._lock = threading.RLock()
        self._running = False
        self.serial = 0  # another one with every news from another computer
        saved = read_saved(self.path, {})
        saved = saved if isinstance(saved, dict) else {}
        self.me = {
            "id": str(saved.get("id") or secrets.token_hex(4)),
            "name": clean_name(saved.get("name") or platform.node()),
        }
        self.all: dict[str, Machine] = {
            link["id"]: Machine(link)
            for link in saved.get("machines") or []
            if isinstance(link, dict) and re.fullmatch(r"[0-9a-f]{8}", str(link.get("id")))
        }
        room = Path(app_dir) / "codoh" / "moving"
        self.moves = Moves(manager, room, lambda: self.me["name"], projects) if manager else None
        self.jobs: dict[str, dict] = {}
        self.desk = Desk(manager, self) if manager else None

    def _save(self) -> None:
        links = [m.link for m in self.all.values()]
        data = {**self.me, "machines": links}
        write_atomic(self.path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")

    # ----- their news -----

    def start(self) -> None:
        with self._lock:
            if self._running:
                return
            self._running = True
            machines = list(self.all.values())
        if self.moves is not None:
            self.moves.tidy()
        for machine in machines:
            self._watch(machine)

    def stop(self) -> None:
        with self._lock:
            self._running = False
            machines = list(self.all.values())
        for machine in machines:
            machine.close()

    def look_again(self) -> None:
        """Somebody looks at the list of computers: the ones that were off are tried now."""
        for machine in list(self.all.values()):
            if not machine.online:
                machine.wake.set()

    def _watch(self, machine: Machine) -> None:
        if self._running and machine.link.get("address"):
            threading.Thread(
                target=self._listen, args=(machine,), name="codoh-machine", daemon=True
            ).start()

    def _listen(self, machine: Machine) -> None:
        seen, tries = "", 0
        while not machine.stop.is_set():
            try:
                if not machine.online:  # it learns where this one is, and what it's called
                    machine.line.ask("POST", "/api/machine/me", self._card(), again=True)
                asked = urlencode({"seen": seen, "wait": WATCH_SECONDS if machine.online else 0})
                got = machine.line.ask("GET", f"/api/machine/watch?{asked}",
                                       seconds=WATCH_SECONDS + 15, again=True)  # fmt: skip
            except (Unreachable, Refused) as e:
                was, machine.online, seen = machine.online, False, ""
                before, machine.why = machine.why, ""
                if isinstance(e, Refused) and tries:  # (just linked: it may still write that down)
                    machine.why = REFUSED.get(e.status, "")
                if was or machine.why != before:
                    self._news()
                machine.wake.wait(RETRY[min(tries, len(RETRY) - 1)])
                machine.wake.clear()
                tries += 1
                continue
            tries = 0
            fresh = not machine.online
            machine.online, machine.why = True, ""
            if got.get("mark") != seen:
                seen = str(got.get("mark") or "")
                machine.state, machine.live = got.get("state") or {}, got.get("live") or {}
                name = clean_name(got.get("name") or machine.name)
                if name != machine.name:
                    machine.link["name"] = name
                    with self._lock:
                        self._save()
                self._news()
            elif fresh:
                self._news()

    def _news(self) -> None:
        self.serial += 1
        self.manager._chat_changed()

    def _card(self) -> dict:
        return {**self.me, "address": self.address()}

    # ----- linking -----

    def code(self) -> dict:
        """A code to type on the other computer: once, for half an hour."""
        return {"ok": True, "code": self.keys.new_code(), "expires_in": CODE_SECONDS}

    def find(self) -> list[dict]:
        """The other computers in the private network, and whether Codoh answers there."""
        found = [{**p, "address": clean_address(p.get("address", ""), self.local)}
                 for p in self.peers()]  # fmt: skip
        found = [p for p in found if p["address"]]

        def look(peer: dict) -> None:
            try:
                hello = Line(peer["address"]).ask("GET", "/api/machine/hello", seconds=4)
                peer["codoh"] = hello.get("app") == "Codoh"
            except Unreachable:
                peer["codoh"] = False
            except Refused:
                peer["codoh"], peer["old"] = False, True

        looks = [threading.Thread(target=look, args=(p,), daemon=True) for p in found
                 if p.get("online")]  # fmt: skip
        for one in looks:
            one.start()
        for one in looks:
            one.join(9)
        linked = {m.link.get("address") for m in self.all.values()}
        return [{**p, "linked": p["address"] in linked} for p in found]

    def connect(self, address: str, code: str) -> dict:
        """Link with the computer that shows this code: both can use each other from then on."""
        where = clean_address(address, self.local)
        if not where:
            return {"ok": False, "error": "That isn't a computer in your Tailscale network."}
        if len(clean_code(code)) != 9:
            return {"ok": False, "error": "The code has 8 letters and digits, like K7MX-2Q9P."}
        key, guest = self._mint("the other computer")
        try:
            card = {**self._card(), "code": clean_code(code), "key": key}
            got = Line(where).ask("POST", "/api/machine/pair", card)
            name, theirs = clean_name(got.get("name")), str(got.get("key") or "")
            if not theirs or not re.fullmatch(r"[0-9a-f]{8}", str(got.get("id"))):
                raise Refused(500)
            if got["id"] == self.me["id"]:
                raise Refused(400, "That's this computer.")
        except Unreachable:
            self.keys.remove(guest)
            return {"ok": False, "error": "That computer doesn't answer. Is it on, with Codoh open "
                                          "and Other computers turned on?"}  # fmt: skip
        except Refused as e:
            self.keys.remove(guest)
            words = e.words or "Update Codoh on that computer first."
            return {"ok": False, "error": words}
        self._link({"id": got["id"], "name": name, "address": where, "key": theirs, "guest": guest})
        return {"ok": True, "id": got["id"], "name": name}

    def _mint(self, name: str) -> tuple[str, str]:
        """A key that opens this computer, and its id to take it back."""
        key = self.keys.pair(self.keys.new_code(), name)
        return key, self.keys.check(key)["id"]

    def let_in(self, data: dict) -> dict | None:
        """The other computer typed our code (None: it's wrong): our key for it, and we keep its."""
        if not re.fullmatch(r"[0-9a-f]{8}", str(data.get("id"))) or data["id"] == self.me["id"]:
            return None
        name = clean_name(data.get("name"))
        key = self.keys.pair(str(data.get("code") or ""), name)
        if key is None:
            return None
        address = clean_address(data.get("address", ""), self.local)
        self._link({"id": data["id"], "name": name, "address": address,
                    "key": str(data.get("key") or ""),
                    "guest": self.keys.check(key)["id"]})  # fmt: skip
        return {"ok": True, **self.me, "key": key}

    def _link(self, link: dict) -> None:
        with self._lock:
            old = self.all.pop(link["id"], None)
            machine = self.all[link["id"]] = Machine(link)
            self._save()
        if old is not None:  # linked again: the keys from before stop working
            old.close()
            self.keys.remove(old.link.get("guest", ""))
        log.info("Codoh: linked with another computer")
        self._watch(machine)
        self._news()

    def heard(self, guest: str, data: dict) -> None:
        """A linked computer says where it is and what it's called."""
        with self._lock:
            machine = next((m for m in self.all.values() if m.link.get("guest") == guest), None)
            if machine is None:
                return
            address = clean_address(data.get("address", ""), self.local)
            link = {**machine.link, "name": clean_name(data.get("name") or machine.name)}
            moved = bool(address) and address != link.get("address")
            if moved:
                link["address"] = address
            if link == machine.link:
                return
            if not moved:
                machine.link = link
                self._save()
                return
        self._again(machine, link)

    def _again(self, machine: Machine, link: dict) -> None:
        with self._lock:
            fresh = self.all[machine.id] = Machine(link)
            fresh.state = machine.state
            self._save()
        machine.close()
        self._watch(fresh)

    def forget(self, machine_id: str, told: bool = False) -> dict:
        """Unlink: neither can use the other any more. `told`: the other computer says so."""
        with self._lock:
            machine = self.all.get(str(machine_id))
            if machine is None:
                return {"ok": False, "error": "That computer isn't linked."}
            self.keys.remove(machine.link.get("guest", ""))  # first: its key stops working
            del self.all[machine.id]
            self._save()
        machine.close()

        def tell() -> None:
            try:
                machine.line.ask("POST", "/api/machine/forget", {})
            except (Unreachable, Refused):
                log.debug("Codoh: the other computer couldn't be told it's unlinked")
            machine.line.close()

        if not told and machine.link.get("address"):
            threading.Thread(target=tell, name="codoh-machine", daemon=True).start()
        self._news()
        return {"ok": True}

    def guest(self, key: str | None) -> Machine | None:
        """The linked computer this key is of."""
        found = self.keys.check(key)
        if found is None:
            return None
        return next((m for m in self.all.values() if m.link.get("guest") == found["id"]), None)

    def list(self) -> list[dict]:
        return [
            {"id": m.id, "name": m.name, "online": m.online, "why": m.why,
             "address": m.link.get("address", ""), "can": list(m.state.get("can") or [])}
            for m in self.all.values()
        ]  # fmt: skip

    # ----- asking one -----

    def call(self, machine_id: str, name: str, *args, **kw):
        """The other computer's own answer, or {"ok": False, "offline": True, "error"}."""
        machine = self.all.get(machine_id)
        if machine is None:
            return {**OFF, "error": "That computer isn't linked any more."}
        off = {**OFF, "error": machine.why or f"{machine.name} can't be reached. Is it on, with "
                                                "Codoh open?"}  # fmt: skip
        if not machine.online and self._running:
            return off  # its watcher looks for it all the time: no need to wait here
        look = name in LOOKS
        seconds = READ_SECONDS + float(kw.get("wait") or 0) if look else LONG_SECONDS
        try:
            got = machine.line.ask("POST", "/api/machine/call",
                                   {"name": name, "args": list(args), "kw": kw},
                                   seconds=seconds, again=look)  # fmt: skip
        except Unreachable:
            return off
        except Refused as e:
            return {"ok": False, "error": e.words or "The other computer said no."}
        return got.get("result")

    def file(self, machine_id: str, query: dict, target: Path) -> dict:
        """A project's file of another computer, into `target`; its headers (LookupError)."""
        machine = self.all.get(machine_id)
        if machine is None or not machine.online:
            raise LookupError("That computer can't be reached.")
        try:
            asked = urlencode(query, quote_via=quote)
            return machine.line.download(f"/api/machine/raw?{asked}", target, lambda _: None)
        except Unreachable as e:
            raise LookupError(f"{machine.name} can't be reached.") from e
        except Refused as e:
            raise LookupError(e.words or "That file isn't there.") from e

    def fetch(self, machine_id: str, query: dict) -> Path:
        """The same, into a file of its own that's deleted after a while (LookupError)."""
        room = self.moves.room
        room.mkdir(parents=True, exist_ok=True)
        ending = Path(str(query.get("path") or "")).suffix.lower()
        path = room / f"{secrets.token_hex(8)}{ending if ending in VIDEO_TYPES else '.file'}"
        try:
            self.file(machine_id, query, path)
        except LookupError:
            path.unlink(missing_ok=True)
            raise
        gone = threading.Timer(FETCHED_FOR, lambda: path.unlink(missing_ok=True))
        gone.daemon = True
        gone.start()
        return path

    # ----- moving a chat -----

    def _do(self, machine_id: str, step: str, *args) -> dict:
        if not machine_id:
            return getattr(self.moves, step)(*args)
        got = self.call(machine_id, f"move_{step}", *args)
        return got if isinstance(got, dict) else {"ok": False, "error": "It didn't answer."}

    def move_look(self, chat_id: str, to: str) -> dict:
        source, chat = unmark(chat_id)
        if source == to:
            return {"ok": False, "error": "It's on that computer already."}
        return {**self._do(source, "look", chat), "to_name": self._name(to)}

    def move_stay(self, chat_id: str) -> dict:
        """A chat that moved away is used again where it was, here or on another computer."""
        machine, chat = unmark(chat_id)
        return self.call(machine, "move_stay", chat) if machine else self.moves.stay(chat)

    def _name(self, machine_id: str) -> str:
        machine = self.all.get(machine_id)
        return machine.name if machine else self.me["name"]

    def move(self, chat_id: str, to: str, how: str = "wait", private=(),
             chosen: bool = False) -> dict:  # fmt: skip
        """Take a chat to the computer `to` ("": this one). It works on by itself: `moving`.
        `chosen`: Codoh picked it for the chat's first message, which waits for it."""
        source, chat = unmark(chat_id)
        if source == to or (to and to not in self.all) or (source and source not in self.all):
            return {"ok": False, "error": "That computer isn't linked."}
        with self._lock:
            live = (j for j in self.jobs.values() if j["state"] not in ("done", "failed"))
            if any(j["chat"] == chat_id for j in live):
                return {"ok": False, "error": "This chat is moving already."}
            move = secrets.token_hex(8)
            job = self.jobs[move] = {
                "id": move, "chat": chat_id, "to": to, "to_name": self._name(to),
                "state": "waiting", "sent": 0, "size": 0, "error": "", "at": time.time(),
                "chosen": bool(chosen),
            }  # fmt: skip
            for old in list(self.jobs)[:-20]:
                del self.jobs[old]
        run = lambda: self._move(job, source, chat, to, how, [str(p) for p in private or []])  # noqa: E731
        threading.Thread(target=run, name="codoh-move", daemon=True).start()
        return {"ok": True, "move": move}

    def moving(self) -> list[dict]:
        with self._lock:
            return [dict(job) for job in self.jobs.values()]

    def move_cancel(self, move: str) -> dict:
        job = self.jobs.get(str(move))
        if job is not None and job["state"] == "waiting":
            job["cancel"] = True
        return {"ok": True}

    def _move(self, job: dict, source: str, chat: str, to: str, how: str, private: list) -> None:
        move, parcel = job["id"], None
        try:
            while True:
                held = self._step(source, "hold", chat, move, how)
                if held["idle"]:
                    break
                if job.get("cancel"):
                    raise MoveFailed("")
                time.sleep(0.4)
            job["state"] = "packing"
            have = self._step(to, "known", held["commits"])["have"]
            self._step(source, "pack", chat, move, have, private)
            self._finished(source, move)
            job["state"] = "sending"
            parcel = self._carry(job, source, to)
            job["state"] = "unpacking"
            self._step(to, "unpack", move)
            there = self._finished(to, move)
        except (MoveFailed, Unreachable, Refused, OSError) as e:
            log.info("Codoh: a chat didn't move: %s", e)
            self._give_up(source, chat, to, move)
            words = str(e) if isinstance(e, MoveFailed) else "The connection broke."
            job.update(state="failed", error=words)
            self._chosen(job, chat, words)
            return
        except Exception:
            log.exception("Codoh: a chat didn't move")
            self._give_up(source, chat, to, move)
            job.update(state="failed", error="Something went wrong. The log says what.")
            self._chosen(job, chat, "")
            return
        finally:
            if parcel is not None:
                parcel.unlink(missing_ok=True)
        # it's all there: only now the chat here is a mark of where it went
        new = there["chat"]
        done = self._do(source, "finish", chat, move, to or self.me["id"], self._name(to), new)
        if source and done.get("ok") and source in self.all:  # its news come in a moment
            state = self.all[source].state
            chats = [c for c in state.get("chats") or [] if c["id"] != chat]
            self.all[source].state = {**state, "chats": chats}
        notes = list(there.get("notes") or [])
        if not done.get("ok"):
            notes.append(f"It's still on the first computer too: {done.get('error')}")
        if there.get("goes_on"):
            self._do_queue(to, new)
        job.update(state="done", new=mark(to, new) if to else new, folder=there.get("folder", ""),
                   notes=notes, home=bool(there.get("home")))  # fmt: skip
        self._news()

    def _chosen(self, job: dict, chat: str, words: str) -> None:
        """A move that failed. Codoh's own idea: the message that waits is sent here."""
        if job["chosen"]:
            self.desk.spread.back(chat, words)
        self._news()

    def _give_up(self, source: str, chat: str, to: str, move: str) -> None:
        """The chat goes on where it was, and no copy of it stays anywhere."""
        self._do(source, "release", chat, move)
        for place in {to, ""} - {source}:
            self._do(place, "release", "", move)

    def _do_queue(self, to: str, chat: str) -> None:
        """What waited for the reply to end is sent there."""
        if to:
            self.call(to, "queue_resume", chat)
        else:
            self.manager.queue_resume(chat)

    def _step(self, machine_id: str, step: str, *args) -> dict:
        got = self._do(machine_id, step, *args)
        if not got.get("ok"):
            raise MoveFailed(str(got.get("error") or "It didn't work."))
        return got

    def _finished(self, machine_id: str, move: str) -> dict:
        """A step that takes a while, when it's done. A short break in the connection is fine."""
        lost = 0.0
        while True:
            got = self._do(machine_id, "job", move)
            state = got.get("state")
            if state == "done":
                return got
            if state in ("failed", "unknown"):
                raise MoveFailed(str(got.get("error") or "It was cut short."))
            if not got.get("ok"):
                lost = lost or time.monotonic()
                if time.monotonic() - lost > 90:
                    raise MoveFailed(str(got.get("error") or "The connection broke."))
            else:
                lost = 0.0
            time.sleep(0.25)

    def _carry(self, job: dict, source: str, to: str) -> Path | None:
        """The parcel from one computer to the other, over this one when it's neither."""
        move, path = job["id"], self.moves.path(job["id"])

        def told(sent: int) -> None:
            job["sent"] = sent

        if source:
            job["size"] = int(self._do(source, "job", move).get("size") or 0)
            self.all[source].line.download(f"/api/machine/parcel?move={move}", path, told)
        else:
            job["size"] = path.stat().st_size
        if to:
            self.all[to].line.upload(f"/api/machine/upload?move={move}", path, told)
        return path if to and source else None


class MoveFailed(Exception):
    """In words for the user."""


class Desk:
    """The chat manager of this computer and the ones of the others, as one."""

    def __init__(self, manager, machines: Machines):
        self._manager = manager
        self._machines = machines
        self._left_here: dict[str, list[str]] = {}  # undo of a chat there -> of its mark here
        self.spread = Spread(manager, machines)

    def __getattr__(self, name: str):
        here = getattr(self._manager, name)
        if name not in CHAT_CALLS and name not in FOLDER_CALLS:
            return here

        def call(first="", *args, **kw):
            machine, there = unmark(first)
            if not machine:
                return here(first, *args, **kw)
            kw.pop("offer", None)  # a link to a file here: from there it comes along whole
            got = self._machines.call(machine, name, there, *args, **kw)
            if name in ("output", "step_title"):
                return got if isinstance(got, str) else ""
            if name in ("remove_project", "archive_older", "later_do"):
                return self._undoable(machine, got)
            return self._marked(machine, got)

        return call

    def send(self, chat_id: str, text: str, *args, **kw) -> dict:
        machine, _ = unmark(chat_id)
        went = None if machine or args else self.spread.send(chat_id, text, kw)
        return went or self.__getattr__("send")(chat_id, text, *args, **kw)

    @staticmethod
    def _undoable(machine: str, got):
        """The answer to a delete, with that computer's mark on its undo (an older Codoh there
        gives none)."""
        if isinstance(got, dict) and got.get("undo"):
            return {**got, "undo": mark(machine, got["undo"])}
        return got

    @staticmethod
    def _marked(machine: str, got):
        """The answer with that computer's mark on its chat and folder."""
        if isinstance(got, dict) and isinstance(got.get("chat"), dict):
            chat = dict(got["chat"])
            for key in ("id", "folder", "project"):
                if chat.get(key):
                    chat[key] = mark(machine, chat[key])
            return {**got, "chat": {**chat, "machine": machine}}
        return got

    def state(self) -> dict:
        found = self._manager.state()
        machines = list(self._machines.all.values())
        if not machines:
            return found
        chats, folders, theirs = list(found["chats"]), list(found["folders"]), set()
        archived = dict(found["archived"])
        for m in machines:
            for chat in m.state.get("chats") or []:
                shown = {**chat, "id": mark(m.id, chat["id"]), "machine": m.id,
                         "folder": mark(m.id, chat.get("folder") or "")}  # fmt: skip
                if chat.get("project"):
                    shown["project"] = mark(m.id, chat["project"])
                if not m.online:
                    shown.update(running=False, waiting=False, offline=True)
                chats.append(shown)
                theirs.add((m.id, chat["id"]))
            folders += [{**f, "path": mark(m.id, f["path"]), "machine": m.id}
                        for f in m.state.get("folders") or []]  # fmt: skip
            archived.update({mark(m.id, f): n for f, n in (m.state.get("archived") or {}).items()})
        chats = [c for c in chats if not c.get("moved") or c.get("machine")
                 or (c["moved"].get("to"), c["moved"].get("chat")) not in theirs]  # fmt: skip
        chats.sort(key=lambda c: c.get("updated") or 0, reverse=True)
        name = self._machines.me["name"]
        return {**found, "chats": chats, "folders": folders, "archived": archived,
                "machines": self._machines.list(), "machine_name": name,
                "auto_computers": self.spread.on()}  # fmt: skip

    def list_mark(self) -> str:
        return f"{self._manager.list_mark()}|{self._machines.serial}"

    def glance(self, chat_id: str) -> dict | None:
        machine, there = unmark(chat_id)
        if not machine:
            return self._manager.glance(chat_id)
        found = self._machines.all.get(machine)
        return found.live.get(there) if found is not None and found.online else None

    def models(self, refresh: bool = False, where: str = "") -> dict:
        """`where`: a chat; the models are the ones of the computer it's on."""
        machine, _ = unmark(where)
        if not machine:
            return self._manager.models(refresh)
        got = self._machines.call(machine, "models", refresh)
        return got if isinstance(got, dict) and "accounts" in got else {"accounts": []}

    def search_chats(self, typed: str, before: float = 0.0, machine: str = "") -> dict:
        """The chats of one computer, "" for this one: each is asked by itself, so one that's
        slow or off doesn't hold up the others."""
        if not machine:
            return self._manager.search_chats(typed, before)
        got = self._machines.call(machine, "search_chats", typed, before)
        if not isinstance(got, dict) or not got.get("ok"):
            return got if isinstance(got, dict) else {"ok": False, "error": ""}
        for chat in got.get("chats") or []:
            chat.update(chat=mark(machine, chat["chat"]), folder=mark(machine, chat["folder"]))
        return got

    def archived(self, machine: str = "") -> dict:
        """One computer's archive, "" for this one's."""
        if not machine:
            return self._manager.archived()
        got = self._machines.call(machine, "archived")
        if not isinstance(got, dict) or not got.get("ok"):
            return got if isinstance(got, dict) else {"ok": False, "error": ""}
        for chat in got.get("chats") or []:
            folder = mark(machine, chat.get("folder") or "")
            chat.update(id=mark(machine, chat["id"]), folder=folder, machine=machine)
            if chat.get("project"):
                chat["project"] = mark(machine, chat["project"])
        return got

    def export_chat(self, chat_id: str, kind: str, steps: bool, target: Path) -> dict:
        """A chat as a document in `target`, from the computer it's on."""
        machine, there = unmark(chat_id)
        if not machine:
            return self._manager.export_chat(chat_id, kind, steps, target)
        part = target.with_name(f"{target.name}.part")
        asked = {"chat": there, "export": kind, "steps": "1" if steps else ""}
        try:
            told = self._machines.file(machine, asked, part)
            os.replace(part, target)
        except (LookupError, OSError) as e:
            part.unlink(missing_ok=True)
            return {"ok": False, "error": str(e)}
        name = told.get("content-disposition", "").partition("filename*=UTF-8''")[2]
        return {"ok": True, "name": unquote(name) or f"Chat.{kind}"}

    def attach_paths(self, chat_id: str, paths: list[str]) -> dict:
        """Files picked here, for a chat there: they're sent along."""
        machine, _ = unmark(chat_id)
        if not machine:
            return self._manager.attach_paths(chat_id, paths)
        added, errors = [], []
        for path in map(Path, paths or []):
            try:
                if path.stat().st_size > 15 * 1024 * 1024:
                    raise ValueError(f"{path.name} is too large (15 MB max).")
                data = base64.b64encode(path.read_bytes()).decode("ascii")
            except (OSError, ValueError) as e:
                errors.append(str(e))
                continue
            got = self.attach_data(chat_id, path.name, data, "")
            if got.get("ok"):
                added.append(got["attachment"])
            else:
                errors.append(str(got.get("error") or ""))
        if not added and errors:
            return {"ok": False, "error": errors[0]}
        return {"ok": True, "attachments": added, "errors": errors}

    def delete(self, chat_id: str) -> dict:
        machine, there = unmark(chat_id)
        if not machine:
            return self._manager.delete(chat_id)
        got = self._undoable(machine, self._machines.call(machine, "delete", there))
        if isinstance(got, dict) and got.get("ok"):  # and the mark it left here when it moved
            undos = []
            for chat in self._manager.store.chats():
                moved = chat.get("moved") or {}
                if (moved.get("to"), moved.get("chat")) == (machine, there):
                    undos.append(self._manager.delete(chat["id"]).get("undo"))
            if got.get("undo") and any(undos):
                self._left_here[got["undo"]] = [u for u in undos if u]
        return got

    def undelete(self, undo_id: str) -> dict:
        machine, there = unmark(undo_id)
        if not machine:
            return self._manager.undelete(undo_id)
        for undo in self._left_here.pop(undo_id, []):
            self._manager.undelete(undo)
        return self._machines.call(machine, "undelete", there)

    # ----- moving a chat (the phone; the window's api asks Machines itself) -----

    def move_look(self, chat_id: str, to: str) -> dict:
        return self._machines.move_look(chat_id, to)

    def move(self, chat_id: str, to: str, how: str = "wait", private=()) -> dict:
        return self._machines.move(chat_id, to, how, private)

    def moving(self) -> list[dict]:
        return self._machines.moving()

    def move_cancel(self, move: str) -> dict:
        return self._machines.move_cancel(move)

    def move_stay(self, chat_id: str) -> dict:
        return self._machines.move_stay(chat_id)

    def attachment_open(self, chat_id: str, att_id: str) -> dict:
        return self._here_only(chat_id) or self._manager.attachment_open(chat_id, att_id)

    def cloud_setup(self, agent: str, chat_id: str = "") -> dict:
        return self._here_only(chat_id) or self._manager.cloud_setup(agent, chat_id)

    def _here_only(self, value: str) -> dict | None:
        machine, _ = unmark(value)
        if not machine:
            return None
        found = self._machines.all.get(machine)
        name = found.name if found is not None else "another computer"
        return {"ok": False, "error": f"That's on {name}: open it there."}
