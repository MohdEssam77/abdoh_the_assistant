"""Abdoh uses the mouse and keyboard for you (ABDOH_EPIC_21.md), with any AI that sees pictures.

The AI sees the screen (and the list of things on it, #n), writes `ACTION do:` steps
(abdoh/control/steps.py), and each runs as soon as its line is written: no pause. Abdoh then
shows it the screen again once it's still, and so on until a reply has no step.

Three things always hold:
- Your mouse wins: touch the mouse or keyboard and it stops (`Hands.user_moved`).
- Esc twice stops it too (the overlay's key, as for its marks).
- Anything that sends, deletes, pays or installs is asked first: the AI is told to ask, and
  Abdoh checks each click and key itself (`risky`) and asks you when the AI didn't.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import dataclass

from abdoh.control.steps import Step

log = logging.getLogger(__name__)

# What a click must never do without your yes: words on the button (or the AI's label for it),
# in English, German or Arabic.
RISKY = re.compile(
    r"\b(send|sent|delete|remove|erase|trash|discard|empty|pay|payment|buy|purchase|order|"
    r"checkout|check out|donate|transfer|install|uninstall|submit|post|publish|sign up|"
    r"subscribe|format|wipe|factory reset|confirm purchase|place order|"
    r"senden|absenden|abschicken|versenden|löschen|entfernen|bezahlen|zahlen|kaufen|"
    r"bestellen|kostenpflichtig bestellen|installieren|deinstallieren|veröffentlichen|"
    r"überweisen|spenden|abonnieren|formatieren|"
    r"إرسال|ارسال|حذف|إزالة|ازالة|مسح|شراء|دفع|طلب|تثبيت|إلغاء التثبيت|نشر|تحويل|تبرع|اشتراك)\b",
    re.IGNORECASE,
)
# ... and keys that send or delete for good.
RISKY_KEYS = ({"ctrl", "enter"}, {"shift", "delete"}, {"alt", "s"})
# Apps where enter sends a message, and where delete deletes files.
CHATS = re.compile(r"whatsapp|telegram|discord|slack|teams|signal|messenger|outlook|"
                   r"thunderbird|mail|skype|zoom|wechat|line|viber", re.IGNORECASE)  # fmt: skip
FILES = re.compile(r"^explorer", re.IGNORECASE)
# Terminals, where what's typed is a command, and the commands that delete, install, publish or
# switch the computer off.
TERMINALS = re.compile(r"^(?:windowsterminal|wt|powershell|pwsh|cmd|conhost|openconsole|wezterm|"
                       r"alacritty|mintty|git-bash|bash|warp|tabby|hyper|putty)\b",
                       re.IGNORECASE)  # fmt: skip
RISKY_COMMANDS = re.compile(
    r"(?:^|[;&|(\n]|\bsudo\b)\s*(?:"
    r"(?:rm|del|erase|rd|rmdir|ri|remove-item|clear-content|format|diskpart|mkfs|dd|shutdown|"
    r"restart-computer|stop-computer|taskkill|kill|reg\s+delete)\b"
    r"|git\s+(?:push|reset|clean|restore|checkout\s+--)"
    r"|(?:pip|pipx|uv|npm|pnpm|yarn|winget|choco|scoop|cargo|brew|apt|apt-get)\s+(?:\S+\s+)?"
    r"(?:i|add|install|uninstall|remove|publish)\b)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Outcome:
    """What became of one step: done ("clicked Save"), ask ("click Send": your yes first),
    error (why it couldn't), stopped (you took over)."""

    kind: str
    text: str = ""


def risky(step: Step, name: str = "", program: str = "") -> str:
    """What the step would do that needs your yes ("click Send"), or "". `name`: the element
    the click lands on; `program`: the app in front (enter in a chat sends)."""
    if step.verb == "click":
        words = " ".join(w for w in (step.label, name) if w)
        if RISKY.search(words):
            return f'click "{step.label or name}"'
    if step.verb == "type" and "\n" in step.text and CHATS.search(program or ""):
        return "press enter to send it"
    if step.verb == "type" and TERMINALS.search(program or "") and RISKY_COMMANDS.search(step.text):
        command = " ".join(step.text.split())
        return f'run "{command if len(command) <= 80 else command[:79] + "…"}" in the terminal'
    if step.verb == "keys":
        for combo in step.combos:
            keys = set(combo)
            if keys in RISKY_KEYS:
                return "press " + "+".join(combo)
            if keys == {"enter"} and CHATS.search(program or ""):
                return "press enter to send it"
            if keys <= {"delete", "del"} and FILES.search(program or ""):
                return "press delete on those files"
    return ""


class Controller:
    """One session at a time: Abdoh's hands, what it did, and whether it must stop."""

    def __init__(self, hands=None, sleep=time.sleep):
        self._hands = hands
        self._sleep = sleep
        self.active = False
        self.busy = False  # in the middle of a step: its own input isn't yours
        self.stop_event = threading.Event()
        self.why = ""  # why it stopped: "you" (mouse or keyboard), "esc", "said"
        self.escape_sent_at = 0.0  # Abdoh pressed Esc itself: not your Esc twice

    @property
    def hands(self):
        if self._hands is None:
            from abdoh.control.hands import Win32Hands

            self._hands = Win32Hands()
        return self._hands

    def start(self) -> None:
        self.stop_event.clear()
        self.why = ""
        self.active = True
        self.hands.begin()
        log.info("Abdoh has the mouse and keyboard")

    def end(self) -> None:
        if self.active:
            why = f" ({self.why})" if self.why else ""
            log.info("Abdoh let go of the mouse and keyboard%s", why)
        self.active = False

    def stop(self, why: str) -> None:
        if not self.stop_event.is_set():
            self.why = why
            self.stop_event.set()
            log.info("Stopped using the mouse and keyboard: %s", why)

    def reset(self) -> None:
        """Clear a previous turn's stop state so a new request can use the mouse again."""
        if not self.active:
            self.stop_event.clear()
            self.why = ""

    @property
    def stopped(self) -> bool:
        return self.stop_event.is_set()

    def user_moved(self) -> bool:
        return self.active and not self.busy and self.hands.user_moved()

    def mark_own_input(self) -> None:
        """Record synthetic input Abdoh sent outside `run` (e.g. focusing a window) so
        `user_moved()` doesn't mistake it for the user taking over."""
        if self._hands is not None:
            self._hands.begin()

    def escape_pressed(self) -> bool:
        check = getattr(self.hands, "escape_pressed", None)
        return bool(self.active and check is not None and check())

    def run(self, step: Step, *, program: str = "") -> Outcome:
        """Do one step, now."""
        if self.stopped:
            return Outcome("stopped", self.why)
        if self.user_moved():
            self.stop("you")
            return Outcome("stopped", "you")
        hands = self.hands
        self.busy = True
        try:
            if step.verb == "click":
                hands.click(*step.point, button=step.button, count=step.count)
            elif step.verb == "move":
                hands.move(*step.point)
            elif step.verb == "type":
                if step.point is not None:
                    hands.click(*step.point)
                    self._sleep(0.05)  # the field takes the focus
                    if self.stopped:
                        return Outcome("stopped", self.why)
                from abdoh.control.hands import FAST_TYPE_PROGRAMS

                prog = (program or "").strip().lower().removesuffix(".exe")
                if prog in FAST_TYPE_PROGRAMS:
                    try:
                        hands.type(step.text, stop=self.stop_event, fast=True)
                    except TypeError:
                        hands.type(step.text, stop=self.stop_event)
                else:
                    hands.type(step.text, stop=self.stop_event)
            elif step.verb == "keys":
                for combo in step.combos:
                    if self.stopped:
                        return Outcome("stopped", self.why)
                    if combo == ["esc"] or combo == ["escape"]:
                        self.escape_sent_at = time.monotonic()
                    hands.keys(combo)
                    if len(step.combos) > 1:
                        self._sleep(0.03)
            elif step.verb == "scroll":
                x, y = step.point if step.point is not None else (None, None)
                hands.scroll(x, y, step.notches, step.horizontal)
            elif step.verb == "drag":
                hands.drag(step.point, step.to, stop=self.stop_event)
            elif step.verb == "wait":
                self.stop_event.wait(step.seconds)
        except Exception as e:
            log.warning("A step failed (%s): %s", step.said(), e)
            return Outcome("error", f"couldn't {step.verb}: {e}")
        finally:
            self.busy = False
        if self.stopped:
            return Outcome("stopped", self.why)
        return Outcome("done", step.said())
