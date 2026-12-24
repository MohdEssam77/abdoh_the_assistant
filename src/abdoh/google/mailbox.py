"""Your email over IMAP and SMTP, with an app password (story 183).

Gmail's own API needs a Google review that costs thousands a year (its mail scopes are
"restricted"), so Abdoh reads and sends mail the way mail apps always have: IMAP to read and
change it, SMTP to send, signed in with an app password the user makes for Abdoh (Gmail:
myaccount.google.com/apppasswords, after 2-Step Verification). It works the same way for
iCloud, Yahoo and any mail server that offers IMAP.

The same methods as the old Gmail class (act.py and the router use them): search, thread,
send, original, modify, trash. On Gmail, Abdoh uses Gmail's own IMAP extensions: its search
words (X-GM-RAW), its message and thread ids, its labels. Elsewhere, a few of Gmail's search
words are turned into IMAP's (from:, to:, subject:, is:unread, newer_than:7d, ...), and the
ids are the message's number in the inbox.

The password is kept encrypted for this Windows user (DPAPI) in <app_dir>/mail/password.bin,
never logged or shown; account.json has the address and the servers. A connection is opened
for each look-up or change and closed after it. Nothing of the mail is kept.
"""

import email
import imaplib
import json
import logging
import re
import smtplib
import ssl
import time
from datetime import datetime, timedelta
from email import policy
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path

from abdoh.claude.chatgpt import _protect, _unprotect
from abdoh.config import Config
from abdoh.google.auth import GoogleError
from abdoh.google.gmail import (
    FULL,
    MATCHES,
    NOT_FOUND,
    TEXT_CHARS,
    THREAD_CHARS,
    _from_html,
    _short,
    without_quotes,
)
from abdoh.google.mailview import _head
from abdoh_core.files import read_bytes, read_text, write_atomic, write_bytes

log = logging.getLogger(__name__)

FOLDER = "mail"
TIMEOUT_SECONDS = 20.0
FETCH_BYTES = 200_000  # of each message: enough for its text, not its attachments
SNIPPET_CHARS = 160
THREAD_MAX = 20
NEAR_DAYS = 90  # a misheard name ("Ousmane" for Usman) is looked for among these days' senders
NEAR_HEADERS = 300  # ... at most this many of the newest emails' headers
NEAR_SCORE = 80

# Known providers: (IMAP host, SMTP host, SMTP port, where to make an app password, its name).
PROVIDERS = {
    "gmail": ("imap.gmail.com", "smtp.gmail.com", 465,
              "https://myaccount.google.com/apppasswords", "Gmail"),
    "icloud": ("imap.mail.me.com", "smtp.mail.me.com", 587,
               "https://account.apple.com/account/manage", "iCloud Mail"),
    "yahoo": ("imap.mail.yahoo.com", "smtp.mail.yahoo.com", 465,
              "https://login.yahoo.com/myaccount/security/app-password", "Yahoo Mail"),
}  # fmt: skip
DOMAINS = {
    "gmail.com": "gmail",
    "googlemail.com": "gmail",
    "icloud.com": "icloud",
    "me.com": "icloud",
    "mac.com": "icloud",
    "yahoo.com": "yahoo",
    "ymail.com": "yahoo",
}

UNREACHABLE = "I couldn't reach your mail server right now."
REFUSED = (
    "Your mail server didn't accept Abdoh's app password any more. Connect your email again in "
    "Settings, Email and calendar."
)
FAILED = "Your mail server didn't do that: {why}"
NO_FOLDER = "Your mailbox has no {what} folder, so I couldn't do that."
NOT_CONNECTED = "Your email isn't connected: connect it in Settings, Email and calendar."


class MailError(GoogleError):
    """Said to the user (act.py catches GoogleError, so both kinds of error read the same)."""


# ----- the account: address, servers, the app password (encrypted) -----


class MailAccount:
    def __init__(self, folder: Path, protect=_protect, unprotect=_unprotect):
        self.folder = Path(folder)
        self._protect, self._unprotect = protect, unprotect

    @classmethod
    def of(cls, cfg: Config) -> "MailAccount":
        return cls(Path(cfg.app_dir) / FOLDER)

    @property
    def _info_path(self) -> Path:
        return self.folder / "account.json"

    @property
    def _password_path(self) -> Path:
        return self.folder / "password.bin"

    def info(self) -> dict:
        try:
            found = json.loads(read_text(self._info_path))
        except (OSError, ValueError):
            return {}
        return found if isinstance(found, dict) else {}

    def password(self) -> str:
        try:
            return self._unprotect(read_bytes(self._password_path)).decode("utf-8")
        except FileNotFoundError:
            return ""
        except (OSError, ValueError):
            log.warning("Couldn't read the mail password: connect your email again in Settings")
            return ""

    def save(self, info: dict, password: str) -> None:
        write_bytes(self._password_path, self._protect(password.encode("utf-8")))
        write_atomic(self._info_path, json.dumps(info, indent=2))

    def clear(self) -> None:
        self._password_path.unlink(missing_ok=True)
        self._info_path.unlink(missing_ok=True)

    @property
    def connected(self) -> bool:
        return bool(self.info().get("address")) and self._password_path.exists()


def provider_of(address: str) -> str:
    """ "gmail", "icloud", "yahoo" or "" (unknown: the servers are asked for)."""
    domain = address.rpartition("@")[2].strip().lower()
    return DOMAINS.get(domain, "")


def servers(address: str, imap_host: str = "", smtp_host: str = "") -> dict:
    """The servers for an address: a known provider's, else the ones given ("host" or
    "host:port"; IMAP on 993, SMTP on 465 unless a port is given)."""
    known = PROVIDERS.get(provider_of(address))
    if known and not imap_host:
        return {"imap_host": known[0], "imap_port": 993, "smtp_host": known[1],
                "smtp_port": known[2]}  # fmt: skip
    imap, imap_port = _host_port(imap_host, 993)
    smtp, smtp_port = _host_port(smtp_host or imap_host.replace("imap", "smtp", 1), 465)
    return {"imap_host": imap, "imap_port": imap_port, "smtp_host": smtp, "smtp_port": smtp_port}


def _host_port(text: str, port: int) -> tuple[str, int]:
    text = re.sub(r"^(imaps?|smtps?)://", "", str(text or "").strip().lower()).strip("/ ")
    host, _, given = text.partition(":")
    return host, int(given) if given.isdigit() else port


# ----- the mailbox -----


def _open_imap(host: str, port: int) -> imaplib.IMAP4:
    return imaplib.IMAP4_SSL(host, port, ssl_context=ssl.create_default_context(),
                             timeout=TIMEOUT_SECONDS)  # fmt: skip


def _open_smtp(host: str, port: int) -> smtplib.SMTP:
    context = ssl.create_default_context()
    if port == 465:
        return smtplib.SMTP_SSL(host, port, timeout=TIMEOUT_SECONDS, context=context)
    smtp = smtplib.SMTP(host, port, timeout=TIMEOUT_SECONDS)
    smtp.starttls(context=context)
    return smtp


class Mailbox:
    def __init__(self, address: str, password: str, settings: dict,
                 imap=_open_imap, smtp=_open_smtp):  # fmt: skip
        self.address = address
        self._password = password
        self.settings = settings
        self._imap, self._smtp = imap, smtp

    def __repr__(self) -> str:  # never the password
        return f"Mailbox({self.address!r})"

    # ----- a connection for each look-up or change -----

    def _connect(self):
        try:
            imap = self._imap(self.settings["imap_host"], int(self.settings["imap_port"]))
        except (OSError, imaplib.IMAP4.error) as e:
            log.info("Couldn't reach the mail server: %s", type(e).__name__)
            raise MailError(UNREACHABLE) from e
        try:
            imap.login(self.address, self._password)
        except imaplib.IMAP4.error as e:
            _close(imap)
            log.info("The mail server refused the sign-in")
            raise MailError(REFUSED) from e
        except OSError as e:
            _close(imap)
            raise MailError(UNREACHABLE) from e
        return Session(imap, self.address)

    def _run(self, work):
        session = self._connect()
        try:
            return work(session)
        except imaplib.IMAP4.error as e:
            why = str(e)[:200]
            log.info("The mail server said: %s", why)
            raise MailError(FAILED.format(why=why or "an error")) from e
        except (OSError, EOFError) as e:
            log.info("The mail server went away: %s", type(e).__name__)
            raise MailError(UNREACHABLE) from e
        finally:
            _close(session.imap)

    def check(self) -> None:
        """Sign in to both servers (Connect, in Settings): raises MailError if one fails."""
        self._run(lambda session: session.imap.noop())
        try:
            smtp = self._smtp(self.settings["smtp_host"], int(self.settings["smtp_port"]))
        except (OSError, smtplib.SMTPException) as e:
            raise MailError("I couldn't reach your mail server for sending.") from e
        try:
            smtp.login(self.address, self._password)
        except smtplib.SMTPAuthenticationError as e:
            raise MailError(REFUSED) from e
        except (OSError, smtplib.SMTPException) as e:
            raise MailError("I couldn't reach your mail server for sending.") from e
        finally:
            _quit(smtp)

    # ----- looking -----

    def search(self, query: str, limit: int = MATCHES) -> list[dict]:
        """The latest matches of the search words (Gmail's own words; elsewhere the common
        ones), newest first, the first FULL with their `text`."""

        def work(session):
            uids = session.search(query.strip())[-limit:][::-1]
            found = session.fetch(uids)
            names = session.attachment_names([u for u in uids if u in found])
            return [summary(found[u], TEXT_CHARS if n < FULL else 0, session.gmail,
                            names.get(u)) for n, u in enumerate(uids) if u in found]  # fmt: skip

        return self._run(work)

    def near(self, query: str, limit: int = MATCHES) -> list[dict]:
        """When a search found nothing: emails whose sender or subject sounds like the names in
        it ("from:Ousmane Khan" finds Usman Khan), the newest first; [] when none is close."""
        wanted = _names_in(query)
        if not wanted:
            return []

        def work(session):
            uids = session.search(f"newer_than:{NEAR_DAYS}d")[-NEAR_HEADERS:]
            heads = session.fetch(uids, headers_only=True)
            close = [u for u in uids[::-1] if u in heads
                     and _sounds_like(wanted, heads[u]["mail"])][:limit]  # fmt: skip
            found = session.fetch(close)
            names = session.attachment_names([u for u in close if u in found])
            return [summary(found[u], TEXT_CHARS if n < FULL else 0, session.gmail,
                            names.get(u)) for n, u in enumerate(close) if u in found]  # fmt: skip

        return self._run(work)

    def thread(self, message_id: str) -> list[dict]:
        """The whole conversation of a message, oldest first."""

        def work(session):
            uids = session.conversation(message_id.strip())
            found = session.fetch(uids)
            kept = [u for u in uids if u in found]
            if not kept:
                return []
            # the newest message is the one asked about: half of it all for that one (it was
            # cut off mid-way with an even share, story 207), the rest shared by the others
            newest = THREAD_CHARS if len(kept) == 1 else THREAD_CHARS // 2
            each = max(600, (THREAD_CHARS - newest) // max(1, len(kept) - 1))
            names = session.attachment_names(kept)
            return [summary(found[u], newest if u == kept[-1] else each, session.gmail,
                            names.get(u)) for u in kept]  # fmt: skip

        return self._run(work)

    def original(self, message_id: str) -> dict:
        """What a reply or a forward needs of the message it's about."""

        def work(session):
            uid = session.find(message_id)
            fetched = session.fetch([uid]).get(uid)
            if fetched is None:
                raise MailError(NOT_FOUND)
            mail = fetched["mail"]
            return {
                "id": fetched["id"],
                "thread": fetched["thread"],
                "from": _head(mail, "reply-to") or _head(mail, "from"),
                "to": _head(mail, "to"),
                "cc": _head(mail, "cc"),
                "subject": _head(mail, "subject"),
                "message_id": _head(mail, "message-id"),
                "references": _head(mail, "references"),
                "date": _head(mail, "date"),
                "text": text_of(mail),
            }

        return self._run(work)

    def _whole(self, message_id: str):
        def work(session):
            uid = session.find(message_id)
            fetched = session.fetch([uid], whole=True).get(uid)
            if fetched is None:
                raise MailError(NOT_FOUND)
            return fetched

        return self._run(work)

    def view(self, message_id: str) -> dict:
        """The whole message as the chat shows it (mailview.py), with its `id`."""
        from abdoh.google.mailview import view

        fetched = self._whole(message_id)
        return {"id": fetched["id"], **view(fetched["mail"])}

    def attachment(self, message_id: str, index: int) -> tuple[str, bytes]:
        """(file name, bytes) of one of a message's attachments."""
        from abdoh.google.mailview import attachment

        try:
            return attachment(self._whole(message_id)["mail"], int(index))
        except (IndexError, ValueError):
            raise MailError("That attachment isn't in the email any more.") from None

    def attachment_text(self, message_id: str, which: str) -> tuple[str, str]:
        """(the file's name, its text) of one attachment: `which` is its name (or part of it)
        or its number (1 = the first). Raises MailError (no such file, or no text in it)."""
        from abdoh.google.files import NoText, text_of_file
        from abdoh.google.mailview import _content, _name, attachments

        parts = attachments(self._whole(message_id)["mail"])
        if not parts:
            raise MailError("That email has no attachments.")
        which = str(which or "").strip()
        names = [_name(p) for p in parts]
        index = None
        if which.isdigit() and 1 <= int(which) <= len(parts):
            index = int(which) - 1
        elif which:
            wanted = which.lower()
            index = next((i for i, n in enumerate(names) if n.lower() == wanted), None)
            if index is None:
                index = next((i for i, n in enumerate(names) if wanted in n.lower()), None)
        elif len(parts) == 1:
            index = 0
        if index is None:
            raise MailError("Which file? The email has: " + ", ".join(names))
        try:
            return names[index], text_of_file(names[index], _content(parts[index]))
        except NoText as e:
            raise MailError(f"{names[index]}: {e}") from e

    # ----- changing -----

    def send(self, to: str, subject: str, text: str, cc: str = "", reply_to: dict | None = None,
             draft: bool = False) -> str:  # fmt: skip
        """Send (or keep as a draft) a plain-text email; `reply_to`: the message it answers.
        Returns its Message-ID."""
        mail = EmailMessage()
        mail["From"] = self.address
        mail["To"] = to
        if cc:
            mail["Cc"] = cc
        mail["Subject"] = subject
        mail["Date"] = formatdate(localtime=True)
        mail["Message-ID"] = make_msgid(domain=self.address.rpartition("@")[2] or None)
        if reply_to and reply_to.get("message_id"):
            mail["In-Reply-To"] = reply_to["message_id"]
            mail["References"] = " ".join(
                p for p in (reply_to.get("references", ""), reply_to["message_id"]) if p
            )
        mail.set_content(text)
        if draft:
            self._run(lambda session: session.keep(mail, "\\Drafts", "(\\Draft \\Seen)"))
            return str(mail["Message-ID"])
        try:
            smtp = self._smtp(self.settings["smtp_host"], int(self.settings["smtp_port"]))
        except (OSError, smtplib.SMTPException) as e:
            raise MailError(UNREACHABLE) from e
        try:
            smtp.login(self.address, self._password)
            smtp.send_message(mail)
        except smtplib.SMTPAuthenticationError as e:
            raise MailError(REFUSED) from e
        except smtplib.SMTPRecipientsRefused as e:
            raise MailError(FAILED.format(why="it didn't accept the address")) from e
        except (OSError, smtplib.SMTPException) as e:
            log.info("Sending failed: %s", type(e).__name__)
            raise MailError(FAILED.format(why="the email wasn't sent")) from e
        finally:
            _quit(smtp)
        log.info("Mail: sent an email")
        if not self._saves_sent():
            try:  # a copy in Sent, as a mail app would
                self._run(lambda session: session.keep(mail, "\\Sent", "(\\Seen)"))
            except MailError:
                log.info("Couldn't keep a copy in Sent")
        return str(mail["Message-ID"])

    def _saves_sent(self) -> bool:
        """Gmail keeps what's sent through its SMTP server in Sent by itself."""
        return self.settings.get("smtp_host") == "smtp.gmail.com"

    def modify(self, message_id: str, add: list[str], remove: list[str]) -> None:
        """Gmail's names (as act.py's MARKS): UNREAD, STARRED, IMPORTANT; INBOX removed: archive."""
        self._run(lambda session: session.change(message_id, add, remove))

    def trash(self, message_id: str) -> None:
        self._run(lambda session: session.move(message_id, "\\Trash"))


class Session:
    """One signed-in IMAP connection."""

    def __init__(self, imap, address: str):
        self.imap = imap
        self.address = address
        self.gmail = b"X-GM-EXT-1" in _capabilities(imap)
        self._folders: dict[str, str] | None = None
        self._selected = ""

    # ----- folders -----

    def folders(self) -> dict[str, str]:
        """Special-use flag (\\All, \\Sent, \\Trash, ...) -> the folder's name, as the server
        gives it (Gmail's are in the user's language)."""
        if self._folders is None:
            self._folders = {}
            names = []
            for line in _ok(self.imap.list()):
                found = _LIST.match(_bytes(line))
                if not found:
                    continue
                name = found["name"].strip()
                names.append(name)
                for flag in found["flags"].split():
                    self._folders.setdefault(flag.decode("ascii", "replace"), name.decode())
            for flag, guesses in _GUESSES.items():
                for guess in guesses:
                    match = next((n for n in names if _leaf(n) == guess), None)
                    if flag not in self._folders and match is not None:
                        self._folders[flag] = match.decode()
        return self._folders

    def folder(self, flag: str, what: str) -> str:
        name = self.folders().get(flag)
        if not name:
            raise MailError(NO_FOLDER.format(what=what))
        return name

    def home(self) -> str:
        """Where ids live: Gmail's All Mail (every message once), elsewhere the inbox."""
        return self.folder("\\All", "All Mail") if self.gmail else "INBOX"

    def select(self, name: str, readonly: bool = True) -> None:
        key = f"{name}|{readonly}"
        if self._selected != key:
            _ok(self.imap.select(_quoted(name), readonly=readonly))
            self._selected = key

    # ----- finding -----

    def search(self, query: str) -> list[bytes]:
        """UIDs in home(), oldest first."""
        self.select(self.home())
        if self.gmail:
            if not query:
                return self._uids("ALL")
            return self._uids("X-GM-RAW", literal=query)
        keys, literal = imap_search(query)
        return self._uids(*keys, literal=literal)

    def _uids(self, *keys: str, literal: str = "") -> list[bytes]:
        if literal and not literal.isascii():
            self.imap.literal = literal.encode("utf-8")
            data = _ok(self.imap.uid("SEARCH", "CHARSET", "UTF-8", *keys))
        elif literal:
            data = _ok(self.imap.uid("SEARCH", *keys, _quote(literal)))
        else:
            data = _ok(self.imap.uid("SEARCH", *keys))
        found = b" ".join(_bytes(d) for d in data if d).split()
        return sorted((u for u in found if u.isdigit()), key=int)

    def find(self, message_id: str) -> bytes:
        """The UID in home() of an id Abdoh gave the AI (raises NOT_FOUND)."""
        message_id = str(message_id or "").strip()
        if not message_id.isdigit():
            raise MailError(NOT_FOUND)
        self.select(self.home())
        if self.gmail:
            found = self._uids("X-GM-MSGID", message_id)
        else:
            found = self._uids("UID", message_id)
        if not found:
            raise MailError(NOT_FOUND)
        return found[-1]

    def conversation(self, message_id: str) -> list[bytes]:
        """The UIDs of a message's conversation, oldest first."""
        uid = self.find(message_id)
        if self.gmail:
            thread = self.fetch([uid], headers_only=True)[uid]["thread"]
            uids = self._uids("X-GM-THRID", thread) if thread.isdigit() else [uid]
        else:
            mail = self.fetch([uid], headers_only=True)[uid]["mail"]
            topic = re.sub(r"^((re|fwd?|aw|wg|tr)\s*:\s*)+", "", _head(mail, "subject"), flags=re.I)
            uids = self._uids("SUBJECT", literal=topic) if topic.strip() else []
            uids = sorted(set(uids) | {uid}, key=int)
        return uids[-THREAD_MAX:]

    def fetch(self, uids: list[bytes], headers_only: bool = False,
              whole: bool = False) -> dict[bytes, dict]:  # fmt: skip
        """UID -> {id, thread, labels, mail (an EmailMessage)}; `whole`: with its
        attachments (to show it, story 189)."""
        if not uids:
            return {}
        part = ("BODY.PEEK[HEADER]" if headers_only else "BODY.PEEK[]" if whole
                else f"BODY.PEEK[]<0.{FETCH_BYTES}>")  # fmt: skip
        extra = " X-GM-MSGID X-GM-THRID X-GM-LABELS" if self.gmail else ""
        data = _ok(self.imap.uid("FETCH", b",".join(uids).decode(), f"(UID FLAGS{extra} {part})"))
        out = {}
        for n, item in enumerate(data):
            if not isinstance(item, tuple) or len(item) < 2:
                continue
            after = data[n + 1] if n + 1 < len(data) and isinstance(data[n + 1], bytes) else b""
            meta = _bytes(item[0]) + b" " + after
            uid = _number(meta, b"UID")
            if not uid:
                continue
            flags = _list(meta, b"FLAGS")
            labels = _list(meta, b"X-GM-LABELS") if self.gmail else []
            out[uid] = {
                "id": (_number(meta, b"X-GM-MSGID") if self.gmail else uid).decode(),
                "thread": (_number(meta, b"X-GM-THRID") if self.gmail else uid).decode(),
                "labels": _labels(flags, labels, self.gmail),
                "mail": email.message_from_bytes(_bytes(item[1]), policy=policy.default),
            }
        return out

    def attachment_names(self, uids: list[bytes]) -> dict[bytes, list[str]]:
        """UID -> the names of its attached files, from IMAP's BODYSTRUCTURE (the fetched text
        stops at FETCH_BYTES, so a later file's name may not be in it). Asked on its own, and
        nothing when the answer can't be read: never in the way of the mail itself."""
        if not uids:
            return {}
        try:
            data = _ok(self.imap.uid("FETCH", b",".join(uids).decode(), "(UID BODYSTRUCTURE)"))
        except (imaplib.IMAP4.error, OSError, EOFError):
            log.info("Couldn't ask for the attachments' names")
            return {}
        blob = b"".join(
            b"".join(_bytes(p) for p in item) if isinstance(item, tuple) else _bytes(item)
            for item in data
        )
        out: dict[bytes, list[str]] = {}
        starts = list(re.finditer(rb"UID (\d+) BODYSTRUCTURE", blob))
        for n, found in enumerate(starts):
            end = starts[n + 1].start() if n + 1 < len(starts) else len(blob)
            out[found[1]] = _files_in(blob[found.end() : end])
        return out

    # ----- changing -----

    def change(self, message_id: str, add: list[str], remove: list[str]) -> None:
        if "INBOX" in remove and not self.gmail:
            self.move(message_id, "\\Archive")
            return
        # archived or read: the whole conversation, as Gmail does it (one message still in the
        # inbox keeps all of it there)
        whole = self.gmail and ("INBOX" in remove or "UNREAD" in remove)
        uid = self._writable(message_id, whole)
        if "INBOX" in remove:
            _ok(self.imap.uid("STORE", uid, "-X-GM-LABELS", "(\\Inbox)"))
            return
        for name, sign in [(n, "+") for n in add] + [(n, "-") for n in remove]:
            if name == "UNREAD":  # unread: not \Seen
                seen = "-" if sign == "+" else "+"
                _ok(self.imap.uid("STORE", uid, f"{seen}FLAGS", "(\\Seen)"))
            elif name == "STARRED":
                _ok(self.imap.uid("STORE", uid, f"{sign}FLAGS", "(\\Flagged)"))
            elif name == "IMPORTANT" and self.gmail:
                _ok(self.imap.uid("STORE", uid, f"{sign}X-GM-LABELS", "(\\Important)"))

    def move(self, message_id: str, flag: str) -> None:
        """To the Trash or the Archive folder."""
        what = {"\\Trash": "Trash", "\\Archive": "Archive"}.get(flag, flag)
        target = _quoted(self.folder(flag, what))
        uid = self._writable(message_id)
        if b"MOVE" in _capabilities(self.imap):
            _ok(self.imap.uid("MOVE", uid, target))
            return
        _ok(self.imap.uid("COPY", uid, target))
        _ok(self.imap.uid("STORE", uid, "+FLAGS", "(\\Deleted)"))
        if b"UIDPLUS" in _capabilities(self.imap):
            _ok(self.imap.uid("EXPUNGE", uid))
        else:
            _ok(self.imap.expunge())

    def _writable(self, message_id: str, conversation: bool = False) -> str:
        """Its UID, or its whole conversation's ("4,7,9"), with the folder open to change it."""
        uids = self.conversation(message_id) if conversation else [self.find(message_id)]
        self.select(self.home(), readonly=False)
        return b",".join(uids).decode()

    def keep(self, mail: EmailMessage, flag: str, flags: str) -> None:
        """A copy in Drafts or Sent."""
        what = {"\\Drafts": "Drafts", "\\Sent": "Sent"}.get(flag, flag)
        name = self.folder(flag, what)
        _ok(self.imap.append(_quoted(name), flags, imaplib.Time2Internaldate(time.time()),
                             mail.as_bytes(policy=policy.SMTP)))  # fmt: skip


# ----- IMAP's replies -----

_LIST = re.compile(rb'^\((?P<flags>[^)]*)\)\s+(?:"(?:[^"\\]|\\.)*"|NIL)\s+(?P<name>.+)$', re.I)
_GUESSES = {
    "\\Sent": ("sent", "sent items", "sent messages", "sent mail"),
    "\\Trash": ("trash", "deleted items", "deleted messages", "bin"),
    "\\Drafts": ("drafts", "draft"),
    "\\Archive": ("archive", "archives"),
}


def _bytes(value) -> bytes:
    return value if isinstance(value, bytes) else str(value or "").encode()


def _ok(reply):
    """The data of an OK reply; anything else raises imaplib's error."""
    kind, data = reply
    if kind != "OK":
        text = b" ".join(_bytes(d) for d in (data or []) if d).decode("utf-8", "replace")
        raise imaplib.IMAP4.error(text or str(kind))
    return data or []


def _capabilities(imap) -> set[bytes]:
    found = getattr(imap, "capabilities", ()) or ()
    return {c.encode() if isinstance(c, str) else bytes(c) for c in found}


def _unquote(name: bytes) -> str:
    text = name.decode("utf-8", "replace").strip()
    if len(text) >= 2 and text[0] == text[-1] == '"':
        text = text[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return text


def _leaf(name: bytes) -> str:
    """A folder's own name, lowercase ("INBOX.Sent" -> "sent")."""
    return re.split(r"[/.]", _unquote(name))[-1].strip().lower()


def _quoted(name: str) -> str:
    """A folder's name for a command: as the server gave it, quoted when it isn't."""
    name = str(name)
    return name if name.startswith('"') else _quote(name)


def _quote(text: str) -> str:
    """A quoted string for a command; never a line break (it would end the command)."""
    text = " ".join(str(text).replace("\r", " ").replace("\n", " ").split())
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _number(meta: bytes, key: bytes) -> bytes:
    found = re.search(rb"(?<![A-Z-])" + re.escape(key) + rb" (\d+)", meta)
    return found.group(1) if found else b""


def _list(meta: bytes, key: bytes) -> list[str]:
    found = re.search(rb"(?<![A-Z-])" + re.escape(key) + rb" \(([^)]*)\)", meta)
    if not found:
        return []
    items = re.findall(rb'"(?:[^"\\]|\\.)*"|\S+', found.group(1))
    return [_unquote(i) for i in items]


def _labels(flags: list[str], labels: list[str], gmail: bool) -> list[str]:
    """Gmail's label names, as its API gave them (UNREAD, STARRED, INBOX, IMPORTANT, ...)."""
    out = []
    if gmail and "\\Inbox" in labels:
        out.append("INBOX")
    if "\\Seen" not in flags:
        out.append("UNREAD")
    if "\\Flagged" in flags:
        out.append("STARRED")
    if "\\Important" in labels:
        out.append("IMPORTANT")
    out += [lab for lab in labels if not lab.startswith("\\")]
    return out


def _close(imap) -> None:
    try:
        imap.logout()
    except Exception:
        log.debug("The IMAP connection didn't close cleanly", exc_info=True)


def _quit(smtp) -> None:
    try:
        smtp.quit()
    except Exception:
        log.debug("The SMTP connection didn't close cleanly", exc_info=True)


# ----- the messages -----


def text_of(mail) -> str:
    """A message's text: its text/plain part, else its HTML without the tags."""
    try:
        body = mail.get_body(preferencelist=("plain", "html"))
        if body is None:
            return ""
        content = body.get_content()
    except Exception:  # a message cut short, or a part that can't be decoded
        try:
            content = mail.get_payload(decode=True) or b""
            content = content.decode("utf-8", "replace") if isinstance(content, bytes) else ""
        except Exception:
            return ""
        body = mail
    if not isinstance(content, str):
        return ""
    return _from_html(content) if body.get_content_subtype() == "html" else content


_FILE = re.compile(
    rb'\("(attachment|inline)"\s+\((?:"[^"]*"\s+"(?:[^"\\]|\\.)*"\s*)*?"filename\*?"\s+'
    rb'"((?:[^"\\]|\\.)*)"',
    re.I,
)
_PICTURE = re.compile(r"\.(png|jpe?g|gif|webp|bmp)$", re.I)


def _files_in(structure: bytes) -> list[str]:
    """The attached files' names in a BODYSTRUCTURE (pictures shown inside the text left out)."""
    from email.header import decode_header, make_header

    names = []
    for disposition, raw in _FILE.findall(structure):
        name = raw.decode("utf-8", "replace").replace('\\"', '"')
        try:
            name = str(make_header(decode_header(name)))
        except Exception:
            pass
        if disposition.lower() == b"inline" and _PICTURE.search(name):
            continue
        if name and name not in names:
            names.append(name)
    return names


def summary(fetched: dict, chars: int = 0, gmail: bool = False,
            files: list[str] | None = None) -> dict:  # fmt: skip
    """A message as the AI gets it; `chars`: with its text (quotes removed, shortened);
    `files`: its attachments' names."""
    mail = fetched["mail"]
    text = without_quotes(text_of(mail), _head(mail, "subject"))
    out = {
        "id": fetched["id"],
        "thread": fetched["thread"],
        "from": _head(mail, "from"),
        "to": _head(mail, "to"),
        "date": _head(mail, "date"),
        "subject": _head(mail, "subject") or "(no subject)",
        "snippet": _short(" ".join(text.split()), SNIPPET_CHARS),
        "labels": fetched.get("labels") or [],
    }
    if _head(mail, "cc"):
        out["cc"] = _head(mail, "cc")
    if files:
        out["attachments"] = files
    if chars:
        out["text"] = _short(text, chars)
    return out


def _names_in(query: str) -> str:
    """The words of a search that could be a name or a topic: what from:, to:, subject: and
    plain words say ("from:\"Ousmane Khan\" newer_than:7d" -> "Ousmane Khan")."""
    kept = []
    for found in _WORD.finditer(str(query or "")):
        minus, name, value, phrase, word = found.groups()
        if minus:
            continue
        if name is None:
            text = phrase if phrase is not None else word
            if text.upper() not in ("OR", "AND"):
                kept.append(text)
        elif name.lower() in ("from", "to", "cc", "subject"):
            kept.append(value.strip('"()'))
    return " ".join(k for k in kept if k).strip()


def _sounds_like(wanted: str, mail) -> bool:
    """The sender's name or the subject is close to `wanted` (spelling or hearing apart)."""
    from email.utils import parseaddr

    from rapidfuzz import fuzz

    name, address = parseaddr(_head(mail, "from"))
    words = re.findall(r"\w+", wanted.lower())
    for text in (f"{name} {address}", _head(mail, "subject")):
        theirs = re.findall(r"\w+", text.lower())
        if words and theirs:  # each word wanted, against its closest word there
            close = sum(max(fuzz.ratio(w, t) for t in theirs) for w in words) / len(words)
            if close >= NEAR_SCORE:
                return True
    return False


# ----- Gmail's search words, for other servers -----

_WORD = re.compile(r'(-?)(\w+):("[^"]*"|\S+)|"([^"]*)"|(\S+)')
_SPANS = {"d": 1, "w": 7, "m": 30, "y": 365}


# Gmail's words that other servers know nothing of: left out, so the rest still finds something.
_ONLY_GMAIL = ("in", "has", "label", "category", "larger", "smaller", "size", "list",
               "deliveredto")  # fmt: skip


def _plainly(query: str) -> str:
    """Gmail's brackets written out: from:(anna OR sam) -> from:"anna" OR from:"sam";
    {from:anna from:sam} -> from:anna OR from:sam."""

    def each(m) -> str:
        names = [n.replace('"', "").strip() for n in re.split(r"\s+OR\s+", m[2])]
        return " OR ".join(f'{m[1]}:"{n}"' for n in names if n)

    query = re.sub(r"(\w+):\(([^()]*)\)", each, query)
    either = re.compile(r"\{([^{}]*)\}")
    query = either.sub(lambda m: " OR ".join(w[0] for w in _WORD.finditer(m[1])), query)
    return re.sub(r"[(){}]", " ", query)


def imap_search(query: str, today: datetime | None = None) -> tuple[list[str], str]:
    """Gmail's common search words as IMAP's: (keys, one text for a literal, or ""). from:,
    to:, cc:, subject:, is:unread, is:read, is:starred, newer_than:7d, older_than:, after:,
    before:, plain words (each of them in the text), OR between two, - for not."""
    today = today or datetime.now()
    terms: list[list[str]] = []  # one IMAP key each
    texts: list[str] = []  # with letters that aren't ASCII: sent as one literal
    either = False  # "OR" was just read
    for found in _WORD.finditer(_plainly(str(query or ""))):
        minus, name, value, phrase, word = found.groups()
        key: list[str] = []
        if name is None:
            text = phrase if phrase is not None else word
            if phrase is None and text in ("OR", "|", "AND"):
                either = text != "AND" and bool(terms)
                continue
            if phrase is None and text.startswith("-") and len(text) > 1:
                minus, text = "-", text[1:]
            if text.isascii():
                key = ["TEXT", _quote(text)] if text.strip() else []
            elif not minus:
                texts.append(text)
            name = ""
        name, value = name.lower(), (value or "").strip('"')
        if not name:
            pass
        elif name in ("from", "to", "cc", "subject"):
            key = [name.upper(), _quote(value)] if value.isascii() else []
            if not value.isascii():
                texts.append(value)
        elif name == "is":
            key = {"unread": ["UNSEEN"], "read": ["SEEN"], "starred": ["FLAGGED"],
                   "flagged": ["FLAGGED"]}.get(value.lower(), [])  # fmt: skip
        elif name in ("newer_than", "older_than"):
            span = re.fullmatch(r"(\d+)([dwmy])", value.lower())
            if span:
                day = today - timedelta(days=int(span[1]) * _SPANS[span[2]])
                key = ["SINCE" if name == "newer_than" else "BEFORE", _imap_date(day)]
        elif name in ("after", "before"):
            try:
                day = datetime.strptime(value.replace("-", "/"), "%Y/%m/%d")
            except ValueError:
                day = None
            if day:
                key = ["SINCE" if name == "after" else "BEFORE", _imap_date(day)]
        elif name == "filename":
            key = ["TEXT", _quote(value)] if value.isascii() else []
        elif name not in _ONLY_GMAIL:
            key = ["TEXT", _quote(f"{name}:{value}")] if value.isascii() else []
        if key and minus:
            key = ["NOT", *key]
        if key and either:
            key = ["OR", *terms.pop(), *key]
        if key:
            terms.append(key)
            either = False
    keys = [part for term in terms for part in term]
    if words := " ".join(t for t in texts if t).strip():
        keys.append("TEXT")  # the words follow as a literal
    return keys or ["ALL"], words


def _imap_date(day: datetime) -> str:
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    return f"{day.day}-{months[day.month - 1]}-{day.year}"


# ----- for the router and Settings -----


def connected_mailbox(cfg: Config) -> Mailbox | None:
    account = MailAccount.of(cfg)
    if not account.connected:
        return None
    info = account.info()
    password = account.password()
    if not password:
        return None
    return Mailbox(info["address"], password, info)


def state(cfg: Config) -> dict:
    """What the card shows (never the password)."""
    account = MailAccount.of(cfg)
    info = account.info() if account.connected else {}
    return {
        "connected": account.connected,
        "address": info.get("address", ""),
        "server": info.get("imap_host", ""),
        "send_without_asking": bool(cfg.mail_send_without_asking),
    }


def help_for(address: str) -> dict:
    """For the card, as the address is typed: the provider, where to make an app password,
    and whether the servers must be asked for."""
    key = provider_of(address)
    if key:
        return {"known": True, "name": PROVIDERS[key][4], "help": PROVIDERS[key][3]}
    return {"known": False, "name": "", "help": ""}


def connect(cfg: Config, address: str, password: str, imap_host: str = "", smtp_host: str = "",
            imap=_open_imap, smtp=_open_smtp) -> dict:  # fmt: skip
    """Sign in to both servers with the app password; kept only when both accept it."""
    address = str(address or "").strip()
    password = str(password or "")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", address):
        return {"ok": False, "error": "That doesn't look like an email address."}
    if provider_of(address):
        password = "".join(password.split())  # Google shows its app passwords in groups
    if not password:
        return {"ok": False, "error": "Paste the app password."}
    settings = servers(address, imap_host, smtp_host)
    if not settings["imap_host"]:
        return {"ok": False, "error": "Type your mail server (for example imap.example.com)."}
    box = Mailbox(address, password, settings, imap=imap, smtp=smtp)
    try:
        box.check()
    except MailError as e:
        said = str(e)
        if said == REFUSED:
            said = (
                "The mail server didn't accept that. Check the address, and use an app "
                "password, not your usual password."
            )
        return {"ok": False, "error": said}
    MailAccount.of(cfg).save({"address": address, **settings}, password)
    log.info("Email connected (%s)", settings["imap_host"])
    return {"ok": True, **state(cfg)}


def disconnect(cfg: Config) -> dict:
    """The password is deleted here (the user can revoke it where they made it)."""
    MailAccount.of(cfg).clear()
    return {"ok": True}
