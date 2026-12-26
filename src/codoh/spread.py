""" "Let Codoh choose" also among your computers (Settings → Computers, off at first): a new chat
can begin on a linked one that has more room for it.

Looked at once, for a chat's first message: a chat that has begun stays where it is. This computer
is the first choice, since a move takes the project along. Another one is picked when the message
names it ("on Studio PC"), or when the orchestrator says so: this one is busy or on battery, or it's
a long job. It must be on, with Codoh open, and signed in to the chat's plan. One task is never
split over several computers: its steps work on each other's files.
"""

from __future__ import annotations

import logging
import re
import threading
from collections.abc import Callable
from pathlib import Path

from abdoh_core.ai.runner import CLOUD, LOCAL
from codoh.engine import parcel, replies, where

log = logging.getLogger(__name__)

LOOK_SECONDS = 3.0  # for all the computers together: one that's slow isn't picked
BUSY = 2  # this many chats at work here: another computer is worth it for a short job too
BIG = 300 * 1024 * 1024  # a project the other computer doesn't have at all isn't sent for less
_ON = r"\b(?:on|to|at|with|use|auf|an|am|mit)\s+(?:(?:my|the|dem|der|den|meinem|meiner)\s+)?"


def named(text: str, machines: list[dict]) -> dict | None:
    """The computer the message asks for by its name."""
    own = replies.own_words(str(text or ""))
    found = [m for m in machines
             if re.search(rf"{_ON}{re.escape(m['name'])}(?![\w-])", own, re.I)]  # fmt: skip
    return max(found, key=lambda m: len(m["name"]), default=None)


def _line(load: dict) -> str:
    n = int(load.get("working") or 0)
    said = [f"{n} chat{'' if n == 1 else 's'} working" if n else "free"]
    if load.get("cores"):
        said.append(f"{load['cores']} processor cores")
    if load.get("battery"):
        said.append("on battery")
    return ", ".join(said)


def prompt(text: str, here: dict, others: list[dict], cloud: bool) -> str:
    places = [f"HERE: the user's own computer ({_line(here)})"]
    places += [f"{n}: {m['name']}, another computer of theirs ({_line(m)})"
               for n, m in enumerate(others, 1)]  # fmt: skip
    if cloud:
        places.append("CLOUD: goes on without any computer, on a copy of the project")
    strained = here.get("working") or here.get("battery")
    rules = [
        "A question, a small change of a few lines, or anything that needs the user's screen, "
        "running app or answers: HERE.",
        *(["A long job over many files that needs nothing from the user meanwhile: CLOUD."]
          if cloud else []),
        "Any other work, like a feature, tests to write or a bug to find: the number of the "
        "computer with the least to do, because HERE is taken already." if strained else
        "Heavy work, like long builds or whole test suites: the number of the computer with "
        "the most to give.",
        "Else: HERE.",
    ]  # fmt: skip
    return (
        "A coding agent gets the request below. Where should it work?\n"
        + "\n".join(places)
        + "\n\nThe first rule that fits decides:\n"
        + "\n".join(f"- {rule}" for rule in rules)
        + f"\n\nSay one word: HERE{', CLOUD' if cloud else ''} or the computer's number.\n\n"
        f"Request: {text[:3000]}"
    )


def freer(here: dict, others: list[dict]) -> list[dict]:
    """The computers with less to do than this one (on battery: not more)."""
    n = int(here.get("working") or 0)
    most = n if here.get("battery") else max(n - 1, 0)
    return [m for m in others if not m.get("battery") and int(m.get("working") or 0) <= most]


def why(here: dict) -> str:
    n = int(here.get("working") or 0)
    if here.get("battery"):
        return "this computer runs on battery"
    if n:
        return f"{n} other chat{' works' if n == 1 else 's work'} on this one"
    return "this looks like a longer job"


def choose(text: str, here: dict, others: list[dict], cloud: bool,
           ask: Callable[[str, float], str] | None = None) -> tuple[str, str]:  # fmt: skip
    """(local, cloud, or a computer's id; why). `others`: the ones that could do it."""
    own = replies.own_words(str(text or "").replace("’", "'"))
    if where.NEEDS_HERE.search(own):
        return LOCAL, ""
    strained = bool(here.get("battery")) or int(here.get("working") or 0) >= BUSY
    long_job = bool(where.LONG_JOB.search(own))
    if not strained and not long_job and len(own) < where.ASK_CHARS:
        return LOCAL, ""
    if ask is not None:
        try:
            asked = prompt(replies.short(text), here, others, cloud)
            said = str(ask(asked, where.ASK_SECONDS) or "").strip().upper()
        except Exception:
            log.debug("Codoh: the orchestrator didn't pick a computer", exc_info=True)
            said = ""
        if said.startswith("HERE"):
            return LOCAL, ""
        if said.startswith("CLOUD") and cloud:
            return CLOUD, where.REASON
        number = re.match(r"\W*(\d+)", said)
        if number and 1 <= int(number[1]) <= len(others):
            return others[int(number[1]) - 1]["id"], why(here)
    if long_job and cloud:
        return CLOUD, where.REASON
    free = [m for m in others if not m.get("working")]
    if (strained or long_job) and free:
        return max(free, key=lambda m: int(m.get("cores") or 0))["id"], why(here)
    return LOCAL, ""


class Spread:
    def __init__(self, manager, machines):
        self.m, self.machines = manager, machines

    def on(self) -> bool:
        return bool(getattr(getattr(self.m, "cfg", None), "auto_computers", False))

    def send(self, chat_id: str, text: str, how: dict) -> dict | None:
        """The answer to a chat's first message when it goes to another computer, None: it's
        sent here as ever."""
        chat = self.m._chat(chat_id) if self.on() else None
        if chat is None or how.get("by_voice") or how.get("route") or not str(text or "").strip():
            return None
        data = chat.data
        fresh = not (chat.running or chat.queue or chat.moving or data.get("copy")
                     or any(i.get("kind") == "user" for i in chat.items))  # fmt: skip
        if not fresh or where.choice(data.get("where")) != "auto":
            return None
        if self.m._is_themes_folder(Path(data["folder"])):
            return None
        linked = self.machines.list()
        wanted = named(text, linked)
        note = ""
        if wanted is not None:
            to = next((m for m in self._loads([wanted["id"]]) if self._fits(m, data)), None)
            place, reason = (to["id"] if to else LOCAL), "you asked for it"
            if to is None:
                note = f"{wanted['name']} can't do this now, so it runs here."
        else:
            here, loads = self.m.load(), self._loads([m["id"] for m in linked if m["online"]])
            others = freer(here, [m for m in loads if self._fits(m, data)])
            if not others:
                return None
            cloud = not self.m._cloud_cant(data)
            place, reason = choose(text, here, others, cloud, self.m.ask_ai)
        if place not in (LOCAL, CLOUD):
            stays, left = self._stays(data["folder"], place, wanted is not None)
            if stays is None:
                return self._go(chat_id, text, how, place, f"{reason}.{left}")
            place, reason, note = LOCAL, "", stays
        self.m.placed(chat_id, text, place, reason if place == CLOUD else "", note)
        return None

    @staticmethod
    def _fits(machine: dict, data: dict) -> bool:
        return data.get("account") in (machine.get("ready") or [])

    def _loads(self, ids: list[str]) -> list[dict]:
        """How busy these computers are, asked all at once."""
        found: dict[str, dict] = {}
        known = {m["id"]: m for m in self.machines.list()}

        def look(machine_id: str) -> None:
            got = self.machines.call(machine_id, "load")
            if isinstance(got, dict) and got.get("ok"):
                found[machine_id] = {**got, "id": machine_id, "name": known[machine_id]["name"]}

        ids = [i for i in ids if i in known and "load" in known[i]["can"]]
        looks = [threading.Thread(target=look, args=(i,), daemon=True) for i in ids]
        for one in looks:
            one.start()
        for one in looks:
            one.join(LOOK_SECONDS)
        return [found[i] for i in ids if i in found]

    def _stays(self, folder: str, to: str, wanted: bool) -> tuple[str | None, str]:
        """(why the project doesn't go along after all, None: it does; what to say about it)."""
        look = parcel.look(Path(folder))
        private = look.get("private") or []
        if look.get("why_not"):
            return (look["why_not"] if wanted else ""), ""
        if wanted:
            left = ", ".join(private[:4]) + (" …" if len(private) > 4 else "")
            return None, f" Private files stay here: {left}." if private else ""
        if private:  # it hardly runs there without them, and they never go by themselves
            return "", ""
        commits = parcel.commits(Path(folder))
        have = self.machines.call(to, "move_known", commits) if commits else {}
        if not (have or {}).get("have") and parcel.weight(Path(folder)) > BIG:
            return "", ""
        return None, ""

    def _go(self, chat_id: str, text: str, how: dict, to: str, reason: str) -> dict:
        name = self.machines._name(to)
        waits = self.m.hand_over(chat_id, text, f"Codoh picked {name} for this: {reason}", how)
        if not waits.get("ok"):
            return waits
        moved = self.machines.move(chat_id, to, chosen=True)
        if not moved.get("ok"):
            self.back(chat_id, str(moved.get("error") or ""))
            return {"ok": True, "queued": True}
        return {"ok": True, "queued": True, "move": moved["move"], "to_name": name}

    def back(self, chat_id: str, words: str) -> None:
        """It couldn't go there: the message is sent here."""
        self.m.handed_back(chat_id, f"It runs here after all. {words}".strip())
