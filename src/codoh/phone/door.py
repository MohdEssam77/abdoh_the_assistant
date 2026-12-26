"""The door for your other computers (codoh/machines.py), next to the phone's on the same server.

Only a linked computer's own key opens it: a phone's doesn't, and this one doesn't open the phone's
routes. It asks for the chat manager's calls by name, from a list; settings, accounts and keys
aren't in it. Anyone in the private network may ask `hello` (is there a Codoh?) and `pair`, which
needs the code this computer shows.
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Callable
from urllib.parse import parse_qs, urlsplit

from abdoh_core.phone.http_base import (
    MAX_JSON,
    Response,
    answer,
    bearer_token,
    error,
    light,
    parse_json,
)
from codoh.engine.manager import lean
from codoh.machines import CHAT_CALLS, FOLDER_CALLS, MOVE_CALLS, OTHER_CALLS, Machine, Machines

log = logging.getLogger(__name__)

ROOT = "/api/machine/"
MAX_CALL = 24 * 1024 * 1024  # an attachment of 15 MB, as text
MAX_PARCEL = 20 * 1024**3
WAIT_MAX = 25.0
STEP = 0.5  # while something streams, the list is looked at this often at most
LOOK = 2.0
NOT_LINKED = "This computer isn't linked with that one any more."
OLD_CODE = "That code doesn't work. Make a new one on the other computer."


class Door:
    def __init__(self, machines: Machines, raw: Callable[[dict], Response], sleep=time.sleep):
        self.machines = machines
        self.raw = raw  # a project's file, as the phone gets it
        self._sleep = sleep

    def streams(self) -> dict:
        """The requests whose body is read as it comes (after the key was looked at)."""
        return {f"{ROOT}call": self._call, f"{ROOT}upload": self._upload}

    def handle(self, method: str, path: str, headers: dict, body: bytes) -> Response:
        url = urlsplit(path)
        route = url.path.removeprefix(ROOT)
        query = {k: v[-1] for k, v in parse_qs(url.query).items()}
        if method == "GET" and route == "hello":
            return answer({"ok": True, "app": "Codoh"})
        if method == "POST" and route == "pair":
            found = self.machines.let_in(parse_json(body, MAX_JSON))
            return answer(found) if found else error(403, OLD_CODE)
        machine = self._who(headers)
        if machine is None:
            return error(401, NOT_LINKED)
        if method == "GET" and route == "watch":
            return self._watch(str(query.get("seen") or ""), query.get("wait"))
        if method == "GET" and route == "raw":
            return self.raw(query)
        if method == "GET" and route == "parcel":
            return self._parcel(str(query.get("move") or ""))
        if method == "POST" and route == "me":
            self.machines.heard(machine.link["guest"], parse_json(body, MAX_JSON))
            return answer({"ok": True})
        if method == "POST" and route == "forget":
            self.machines.forget(machine.id, told=True)
            return answer({"ok": True})
        return error(404, "Not found.")

    def _who(self, headers: dict) -> Machine | None:
        return self.machines.guest(bearer_token(headers))

    # ----- the list of chats, as it changes -----

    def _now(self) -> tuple[str, dict]:
        manager = self.machines.manager
        state = manager.state()
        chats = [c for c in state["chats"] if c.get("kind") != "theme" and not c.get("moved")]
        live = {c["id"]: manager.glance(c["id"]) for c in chats if c.get("running")}
        shown = {k: ({**v, "seconds": 0} if v else v) for k, v in live.items()}
        folders = [f for f in state["folders"] if f.get("exists", True)]
        found = {"state": {"chats": chats, "folders": folders, "can": state["can"],
                           "archived": state["archived"]}, "live": live,
                 "name": self.machines.me["name"]}  # fmt: skip
        mark = json.dumps(
            [chats, folders, shown, found["name"], state["archived"]], default=str, sort_keys=True
        )
        return format(hash(mark) & 0xFFFFFFFFFFFFFFFF, "x"), found

    def _watch(self, seen: str, wait) -> Response:
        manager = self.machines.manager
        try:
            end = time.monotonic() + max(0.0, min(float(wait or 0), WAIT_MAX))
        except ValueError:
            end = 0.0
        while True:
            known, began = manager.news(), time.monotonic()
            mark, found = self._now()
            if mark != seen:
                return answer({"ok": True, "mark": mark, **found})
            if time.monotonic() >= end:
                return answer({"ok": True, "mark": mark})
            manager.news(known, min(LOOK, end - time.monotonic()))
            self._sleep(max(0.0, STEP - (time.monotonic() - began)))

    # ----- a call -----

    def _call(self, headers: dict, path: str, reader, length: int) -> Response:
        if self._who(headers) is None:
            return error(401, NOT_LINKED)
        if length > MAX_CALL:
            return error(413, "That's too big.")
        try:
            data = json.loads(reader.read(length))
            name, args, kw = str(data["name"]), list(data["args"]), dict(data["kw"])
        except (ValueError, KeyError, TypeError):
            return error(400, "That isn't a call.")
        manager = self.machines.manager
        if name in MOVE_CALLS:
            work = getattr(self.machines.moves, name.removeprefix("move_"))
        elif name in CHAT_CALLS or name in FOLDER_CALLS or name in OTHER_CALLS:
            work = getattr(manager, name)
        else:
            return error(404, "Codoh there doesn't know that yet. Update it.")
        if name == "chat":
            kw["look"] = False  # nobody looks at this computer's window
            kw["wait"] = min(float(kw.get("wait") or 0), WAIT_MAX)
        try:
            result = work(*args, **kw)
        except TypeError:
            log.warning("Codoh: another computer asked for %s in a way this one doesn't know",
                        name, exc_info=True)  # fmt: skip
            return error(400, "The two computers have different versions of Codoh. Update both.")
        except ValueError as e:
            return error(400, str(e))
        if name == "chat" and isinstance(result, dict) and result.get("ok"):
            result = {**result, "items": [lean(i) for i in result["items"]]}
        return light(answer({"ok": True, "result": result}), headers)

    # ----- a chat's parcel -----

    def _parcel(self, move: str) -> Response:
        try:
            path = self.machines.moves.path(move)
            size = path.stat().st_size
        except (ValueError, OSError):
            return error(404, "That move is over.")
        return Response(200, b"", "application/octet-stream", {"Cache-Control": "no-store"},
                        path=path, size=size)  # fmt: skip

    def _upload(self, headers: dict, path: str, reader, length: int) -> Response:
        if self._who(headers) is None:
            return error(401, NOT_LINKED)
        query = {k: v[-1] for k, v in parse_qs(urlsplit(path).query).items()}
        if length > MAX_PARCEL:
            return error(413, "That's too big.")
        try:
            target = self.machines.moves.path(str(query.get("move") or ""))
        except ValueError as e:
            return error(400, str(e))
        making = target.with_suffix(".part")
        try:
            with open(making, "wb") as file:
                left = length
                while left > 0 and (piece := reader.read(min(left, 256 * 1024))):
                    file.write(piece)
                    left -= len(piece)
            if left:
                return error(400, "It was cut short.")
            os.replace(making, target)
        except OSError:
            log.warning("Codoh: couldn't keep a chat that's moving here", exc_info=True)
            return error(400, "There's no room for it on that computer.")
        finally:
            making.unlink(missing_ok=True)
        return answer({"ok": True})
