"""What the AI's `ACTION mail` and `ACTION calendar` lines do (stories 178 and 179).

Look-ups (mail: search, read; calendar: list, find, free) give text for the AI's follow-up.
Changes happen here; what can't be undone or reaches other people waits for the user's own
yes (`ask_first`): sending mail always, unless "send without asking" is on and no mail was
read in this request (an email can't make Abdoh send anything), trashing mail always.
"""

import logging
from collections.abc import Callable

from abdoh.google.auth import Account, GoogleError
from abdoh.google.gmail import MARKS, Gmail, everyone, lines, name_of

log = logging.getLogger(__name__)

PREVIEW_CHARS = 90
UNKNOWN = "I didn't understand what to do in Gmail."


def _parts(arg: str) -> list[str]:
    return [p.strip() for p in str(arg or "").split("|")]


def mail_lookup(gmail: Gmail, arg: str) -> tuple[str, str]:
    """(what was looked up, what was found) for `search | <words>` or `read | <id>`."""
    parts = _parts(arg)
    verb, rest = parts[0].lower(), "|".join(parts[1:]).strip()
    try:
        if verb == "read":
            return f"the email conversation {rest}", lines(gmail.thread(rest))
        log.info("Gmail: a search for the AI")
        return f"emails matching {rest!r}", lines(gmail.search(rest))
    except GoogleError as e:
        return "Gmail", f"(Gmail couldn't be asked: {e})"


class MailChange:
    """One changing `ACTION mail` line. `ask_first(on_yes)`: the reply asks the user, and
    their own yes runs `on_yes`; `show(text)`: the whole mail on the board (and the phone)."""

    def __init__(self, cfg, gmail: Gmail, ask_first: Callable, show: Callable | None = None):
        self.cfg = cfg
        self.gmail = gmail
        self.ask_first = ask_first
        self.show = show

    def run(self, arg: str, mail_read: bool) -> str:
        """What to say ("" when it's done and there's nothing to add)."""
        parts = _parts(arg)
        verb = parts[0].lower().replace(" ", "_") if parts else ""
        try:
            if verb == "send":
                to, subject, text = (parts[1:4] + ["", "", ""])[:3]
                return self._send(to, subject, "|".join(parts[3:]).strip() or text, mail_read)
            if verb in ("reply", "reply_all"):
                return self._reply(parts[1] if len(parts) > 1 else "", "|".join(parts[2:]).strip(),
                                   verb == "reply_all", mail_read)  # fmt: skip
            if verb == "forward":
                return self._forward(parts, mail_read)
            if verb == "draft":
                to, subject = (parts[1:3] + ["", ""])[:2]
                self.gmail.send(to, subject, "|".join(parts[3:]).strip(), draft=True)
                return f"Saved a draft to {name_of(to)}."
            if verb == "archive":
                self.gmail.modify(parts[1], [], ["INBOX"])
                return ""
            if verb == "mark":
                add, remove = MARKS.get((parts[2] if len(parts) > 2 else "").lower(), (None, None))
                if add is None:
                    return "I can mark an email read, unread or starred."
                self.gmail.modify(parts[1], add, remove)
                return ""
            if verb == "trash":
                return self._trash(parts[1] if len(parts) > 1 else "")
        except GoogleError as e:
            return str(e)
        return UNKNOWN

    # ----- sending: asks first -----

    def _send(self, to: str, subject: str, text: str, mail_read: bool, cc: str = "",
              reply_to: dict | None = None) -> str:  # fmt: skip
        if not to or not text:
            return "I need who it's for and what it says."

        def send() -> str:
            try:
                self.gmail.send(to, subject, text, cc=cc, reply_to=reply_to)
            except GoogleError as e:
                return str(e)
            log.info("Gmail: sent an email")
            return f"Sent to {name_of(to)}."

        if self.cfg.mail_send_without_asking and not mail_read:
            said = send()
            return f"Sent to {name_of(to)}: {subject}." if said.startswith("Sent") else said
        self._show(to, cc, subject, text)
        self.ask_first(send)
        preview = " ".join(text.split())
        preview = preview if len(preview) <= PREVIEW_CHARS else preview[:PREVIEW_CHARS] + "…"
        also = f" and {len(cc.split(','))} more" if cc else ""
        return f'Send to {name_of(to)}{also}: {subject or "no subject"}, "{preview}"?'

    def _show(self, to: str, cc: str, subject: str, text: str) -> None:
        if self.show is None:
            return
        head = f"**To:** {to}  \n" + (f"**Cc:** {cc}  \n" if cc else "")
        self.show(f"{head}**Subject:** {subject}\n\n{text}")

    def _reply(self, message_id: str, text: str, to_all: bool, mail_read: bool) -> str:
        original = self.gmail.original(message_id)
        subject = original["subject"]
        if not subject.lower().startswith("re:"):
            subject = f"Re: {subject}"
        to, cc = original["from"], ""
        if to_all:
            to, cc = everyone(original, Account.of(self.cfg).info().get("email", ""))
        return self._send(to, subject, text, mail_read, cc=cc, reply_to=original)

    def _forward(self, parts: list[str], mail_read: bool) -> str:
        message_id, to = (parts[1:3] + ["", ""])[:2]
        note = "|".join(parts[3:]).strip()
        original = self.gmail.original(message_id)
        subject = original["subject"]
        if not subject.lower().startswith(("fwd:", "fw:")):
            subject = f"Fwd: {subject}"
        text = (f"{note}\n\n---------- Forwarded message ----------\nFrom: {original['from']}\n"
                f"Date: {original['date']}\nSubject: {original['subject']}\n\n"
                f"{original['text']}").strip()  # fmt: skip
        return self._send(to, subject, text, True)  # a forward always asks

    def _trash(self, message_id: str) -> str:
        original = self.gmail.original(message_id)

        def trash() -> str:
            try:
                self.gmail.trash(message_id)
            except GoogleError as e:
                return str(e)
            return "Moved it to the trash."

        self.ask_first(trash)
        return (f'Move "{original["subject"] or "no subject"}" from {name_of(original["from"])} '
                "to the trash?")  # fmt: skip
