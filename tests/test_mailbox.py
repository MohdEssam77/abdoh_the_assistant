"""Email over IMAP and SMTP with an app password (abdoh/google/mailbox.py, story 183)."""

import email
import imaplib
import smtplib
from datetime import datetime
from email import policy

import pytest
from test_chatgpt import scramble

from abdoh.config import Config
from abdoh.google import mailbox
from abdoh.google.auth import GoogleError
from abdoh.google.mailbox import MailAccount, Mailbox, imap_search

ANNA = "Anna Berg <anna@example.org>"


def raw(subject="Dinner on Friday", text="Hi! Shall we say 8?\n\nOn Thu, you wrote:\n> Dinner?",
        frm=ANNA, html=False, cc="", mid="<m1@example.org>") -> bytes:  # fmt: skip
    mail = email.message.EmailMessage()
    mail["From"] = frm
    mail["To"] = "you@gmail.com"
    if cc:
        mail["Cc"] = cc
    mail["Subject"] = subject
    mail["Date"] = "Fri, 4 Dec 2026 10:00:00 +0100"
    mail["Message-ID"] = mid
    if html:
        mail.set_content(text, subtype="html")
    else:
        mail.set_content(text)
    return mail.as_bytes()


class FakeImap:
    """Just enough of an IMAP server: Gmail's (X-GM-EXT-1, All Mail) or a plain one."""

    def __init__(self, gmail=True, password="app-pass", move=True):
        self.gmail = gmail
        self.password = password
        self.search_finds = None  # (keys) -> whether a search finds the messages
        caps = ["IMAP4REV1", "UIDPLUS"] + (["MOVE"] if move else [])
        caps += ["X-GM-EXT-1"] if gmail else []
        self.capabilities = tuple(caps)
        self.home = "[Gmail]/All Mail" if gmail else "INBOX"
        self.folders = {self.home: {}, "Trash": {}, "Drafts": {}, "Sent": {}, "Archive": {}}
        self.commands, self.appended = [], []
        self.literal = None
        self.selected = None
        self.closed = False
        self.next_uid = 1

    def add(self, data: bytes, msgid=0, thread=0, labels=("\\Inbox",), flags=()):
        uid = self.next_uid
        self.next_uid += 1
        self.folders[self.home][uid] = {"raw": data, "msgid": msgid or 1000 + uid,
                                         "thread": thread or 5000 + uid, "labels": set(labels),
                                         "flags": set(flags)}  # fmt: skip
        return uid

    # ----- the commands -----

    def login(self, user, password):
        if password != self.password:
            raise imaplib.IMAP4.error("[AUTHENTICATIONFAILED] Invalid credentials")
        return "OK", [b"Logged in"]

    def logout(self):
        self.closed = True
        return "BYE", [b""]

    def noop(self):
        return "OK", [b""]

    def list(self):
        if self.gmail:
            return "OK", [b'(\\HasNoChildren) "/" "INBOX"',
                          b'(\\All \\HasNoChildren) "/" "[Gmail]/All Mail"',
                          b'(\\HasNoChildren \\Trash) "/" "[Gmail]/Bin"',
                          b'(\\Drafts \\HasNoChildren) "/" "[Gmail]/Drafts"',
                          b'(\\HasNoChildren \\Sent) "/" "[Gmail]/Sent Mail"']  # fmt: skip
        return "OK", [b'(\\HasNoChildren) "." INBOX', b'(\\HasNoChildren) "." INBOX.Trash',
                      b'(\\HasNoChildren) "." "INBOX.Sent"', b'(\\HasNoChildren) "." Drafts',
                      b'(\\HasNoChildren) "." Archive']  # fmt: skip

    def _folder(self, name):
        name = name.strip('"')
        aliases = {"[Gmail]/Bin": "Trash", "[Gmail]/Drafts": "Drafts", "[Gmail]/Sent Mail": "Sent",
                   "INBOX.Trash": "Trash", "INBOX.Sent": "Sent"}  # fmt: skip
        return aliases.get(name, name)

    def select(self, name, readonly=False):
        self.commands.append(("SELECT", name, readonly))
        self.selected = self._folder(name)
        return "OK", [str(len(self.folders[self.selected])).encode()]

    def uid(self, command, *args):
        self.commands.append((command, *args))
        here = self.folders[self.selected]
        if command == "SEARCH":
            literal, self.literal = self.literal, None
            keys = list(args)
            if keys[:2] == ["CHARSET", "UTF-8"]:
                keys = keys[2:]
                self.commands[-1] = (command, *args, literal.decode())
            if keys[0] == "X-GM-MSGID":
                found = [u for u, m in here.items() if str(m["msgid"]) == keys[1]]
            elif keys[0] == "X-GM-THRID":
                found = [u for u, m in here.items() if str(m["thread"]) == keys[1]]
            elif keys[0] == "UID":
                found = [u for u in here if str(u) == keys[1]]
            elif self.search_finds is not None and not self.search_finds(keys):
                found = []
            else:
                found = list(here)
            return "OK", [" ".join(str(u) for u in found).encode()]
        if command == "FETCH" and "BODYSTRUCTURE" in args[1]:
            out = []
            for uid in [int(u) for u in args[0].split(",")]:
                if uid not in here:
                    continue
                mail = email.message_from_bytes(here[uid]["raw"], policy=policy.default)
                parts = "".join(
                    f'("application" "pdf" NIL NIL NIL "BASE64" 10 NIL ("attachment" '
                    f'("filename" "{p.get_filename()}")) NIL)'
                    for p in mail.iter_attachments()
                )  # fmt: skip
                out.append(f'{len(out) + 1} (UID {uid} BODYSTRUCTURE ({parts} "mixed"))'.encode())
            return "OK", out
        if command == "FETCH":
            out = []
            for uid in [int(u) for u in args[0].split(",")]:
                m = here.get(uid)
                if m is None:
                    continue
                flags = " ".join(sorted(m["flags"]))
                quoted = ['"' + lab.replace("\\", "\\\\") + '"' for lab in sorted(m["labels"])]
                labels = " ".join(quoted)
                gm = (f" X-GM-MSGID {m['msgid']} X-GM-THRID {m['thread']} X-GM-LABELS ({labels})"
                      if self.gmail else "")  # fmt: skip
                data = m["raw"]
                if "HEADER" in args[1]:
                    data = data.split(b"\n\n")[0] + b"\n\n"
                out.append((f"{len(out) + 1} (UID {uid}{gm} BODY[] {{{len(data)}}}".encode(), data))
                out.append(f" FLAGS ({flags}))".encode())
            return "OK", out
        if command == "STORE":
            sign, what, names = args[1][0], args[1][1:], args[2].strip("()").split()
            for m in (here[int(uid)] for uid in args[0].split(",")):
                target = m["flags"] if what == "FLAGS" else m["labels"]
                for name in names:
                    (target.add if sign == "+" else target.discard)(name)
            return "OK", [b""]
        if command in ("MOVE", "COPY"):
            m = here[int(args[0])]
            self.folders[self._folder(args[1])][len(self.folders[self._folder(args[1])]) + 1] = m
            if command == "MOVE":
                del here[int(args[0])]
            return "OK", [b""]
        if command == "EXPUNGE":
            del here[int(args[0])]
            return "OK", [b""]
        return "NO", [b"Unknown command"]

    def append(self, name, flags, date, data):
        self.appended.append((self._folder(name), flags, data))
        return "OK", [b""]


class FakeSmtp:
    def __init__(self, password="app-pass"):
        self.password = password
        self.sent, self.closed = [], False

    def login(self, user, password):
        if password != self.password:
            raise smtplib.SMTPAuthenticationError(535, b"Bad credentials")

    def send_message(self, mail):
        self.sent.append(mail)

    def quit(self):
        self.closed = True


def box(server=None, smtp=None, address="you@gmail.com"):
    server = server or FakeImap()
    smtp = smtp or FakeSmtp()
    opened = []

    def open_imap(host, port):
        opened.append((host, port))
        return server

    settings = mailbox.servers(address)
    found = Mailbox(address, "app-pass", settings, imap=open_imap, smtp=lambda h, p: smtp)
    return found, server, smtp, opened


# ----- Gmail over IMAP -----


def test_a_gmail_search_uses_gmails_words_and_gives_the_first_ones_text():
    mb, server, _, opened = box()
    for i in range(5):
        seen = ("\\Seen",) if i else ()
        server.add(raw(subject=f"Note {i}", text=f"Text {i}\n> old"), flags=seen)
    found = mb.search("from:anna newer_than:7d")
    assert opened == [("imap.gmail.com", 993)] and server.closed
    assert ("SELECT", '"[Gmail]/All Mail"', True) in server.commands
    assert ("SEARCH", "X-GM-RAW", '"from:anna newer_than:7d"') in server.commands
    assert [m["subject"] for m in found] == ["Note 4", "Note 3", "Note 2", "Note 1", "Note 0"]
    assert found[0]["text"] == "Text 4" and "text" not in found[3]  # the first 3 in full
    assert found[0]["id"] == "1005" and found[0]["from"] == ANNA
    assert found[0]["labels"] == ["INBOX"] and found[4]["labels"] == ["INBOX", "UNREAD"]
    assert found[3]["snippet"] == "Text 1"


def test_attachments_are_listed_and_their_text_read():
    """ "Is there an attachment?" and "what's in the deck?" (story 208)."""
    from test_files import tiny_pdf

    mb, server, _, _ = box()
    mail = email.message_from_bytes(raw(subject="Re: Update"), policy=policy.default)
    mail.add_attachment(tiny_pdf("Ockham Labs deck"), maintype="application", subtype="pdf",
                        filename="Ockham Deck.pdf")  # fmt: skip
    mail.add_attachment(b"Name,Price\nPilot,0", maintype="text", subtype="csv",
                        filename="prices.csv")  # fmt: skip
    server.add(mail.as_bytes())
    server.add(raw(subject="No files"))
    found = mb.search("update")
    assert found[1]["attachments"] == ["Ockham Deck.pdf", "prices.csv"]
    assert "attachments" not in found[0]
    assert mb.attachment_text("1001", "deck") == ("Ockham Deck.pdf", "[page 1]\nOckham Labs deck")
    assert mb.attachment_text("1001", "2") == ("prices.csv", "Name,Price\nPilot,0")
    with pytest.raises(GoogleError, match="Which file"):
        mb.attachment_text("1001", "")
    with pytest.raises(GoogleError, match="no attachments"):
        mb.attachment_text("1002", "1")


def test_a_search_cant_break_out_of_its_command():
    mb, server, _, _ = box()
    mb.search('anna"\r\nA1 DELETE INBOX')
    assert ("SEARCH", "X-GM-RAW", '"anna\\" A1 DELETE INBOX"') in server.commands
    assert ("SEARCH", "FROM", '"x y"') == ("SEARCH", *imap_search('from:"x\ny"')[0])


def test_a_search_in_arabic_goes_as_a_literal():
    mb, server, _, _ = box()
    server.add(raw())
    mb.search("عشاء")
    assert ("SEARCH", "CHARSET", "UTF-8", "X-GM-RAW", "عشاء") in server.commands


def test_a_conversation_is_archived_and_read_whole_in_gmail():
    mb, server, _, _ = box()
    for thread in (7, 7, 8):
        server.add(raw(), thread=thread)
    everything = server.folders["[Gmail]/All Mail"]
    mb.modify("1002", [], ["UNREAD"])
    assert [("\\Seen" in m["flags"]) for m in everything.values()] == [True, True, False]
    mb.modify("1002", [], ["INBOX"])
    assert [("\\Inbox" in m["labels"]) for m in everything.values()] == [False, False, True]
    mb.modify("1001", ["STARRED"], [])  # a star is for one message
    assert [("\\Flagged" in m["flags"]) for m in everything.values()] == [True, False, False]


def test_a_forwarded_email_is_read_whole():
    mb, server, _, _ = box()
    text = "See below.\n\n---------- Forwarded message ---------\nFrom: Sam\n\nCode 4471."
    server.add(raw(subject="Fwd: The door", text=text), thread=7)
    assert mb.thread("1001")[0]["text"].endswith("Code 4471.")
    assert "Code 4471." in mb.search("door")[0]["snippet"]


def test_html_mail_quotes_and_a_thread():
    mb, server, _, _ = box()
    server.add(raw(text="<p>Hello <b>there</b></p><script>x()</script>", html=True), thread=7)
    server.add(raw(subject="Re: Dinner", text="Yes!\n\nOn Fri, Anna wrote:\n> 8?"), thread=7)
    server.add(raw(subject="Other"), thread=8)
    found = mb.thread("1002")
    assert [m["text"] for m in found] == ["Hello there", "Yes!"]


def test_sending_a_reply_keeps_the_thread_and_gmail_keeps_the_copy():
    mb, server, smtp, _ = box()
    server.add(raw(cc="Bo <bo@example.org>, you@gmail.com"))
    original = mb.original("1001")
    assert original["message_id"] == "<m1@example.org>" and "Shall we say 8?" in original["text"]
    assert original["cc"] == "Bo <bo@example.org>, you@gmail.com"
    mb.send("anna@example.org", "Re: Dinner", "8 is fine.", cc="bo@example.org", reply_to=original)
    mail = smtp.sent[0]
    assert mail["From"] == "you@gmail.com" and mail["Cc"] == "bo@example.org"
    assert mail["In-Reply-To"] == "<m1@example.org>" and mail["References"] == "<m1@example.org>"
    assert mail.get_content().strip() == "8 is fine." and smtp.closed
    assert mail["Message-ID"].endswith("@gmail.com>")  # not the computer's name
    assert server.appended == []  # Gmail puts it in Sent by itself


def test_marks_archive_trash_and_drafts_on_gmail():
    mb, server, _, _ = box()
    uid = server.add(raw())
    mb.modify("1001", [], ["UNREAD"])
    mb.modify("1001", ["STARRED", "IMPORTANT"], [])
    m = server.folders["[Gmail]/All Mail"][uid]
    assert m["flags"] == {"\\Seen", "\\Flagged"} and "\\Important" in m["labels"]
    assert ("SELECT", '"[Gmail]/All Mail"', False) in server.commands
    mb.modify("1001", ["UNREAD"], ["STARRED"])
    assert m["flags"] == set()
    mb.modify("1001", [], ["INBOX"])
    assert "\\Inbox" not in m["labels"]
    mb.trash("1001")
    assert server.folders["Trash"] and not server.folders["[Gmail]/All Mail"]
    mb.send("lea@example.org", "Idea", "A draft.", draft=True)
    folder, flags, data = server.appended[0]
    assert folder == "Drafts" and "\\Draft" in flags and b"A draft." in data


def test_an_unknown_id_is_not_found():
    mb, server, _, _ = box()
    server.add(raw())
    for bad in ("999", "m1", "1 OR ALL"):
        with pytest.raises(GoogleError, match="couldn't find that email"):
            mb.original(bad)


# ----- a plain IMAP server -----


def test_a_plain_server_gets_imaps_own_search_words():
    when = datetime(2026, 12, 8)
    assert imap_search("from:anna is:unread newer_than:7d", when) == (
        ['FROM', '"anna"', "UNSEEN", "SINCE", "1-Dec-2026"], "")  # fmt: skip
    assert imap_search('subject:"the invoice" -is:read bank', when) == (
        ["SUBJECT", '"the invoice"', "NOT", "SEEN", "TEXT", '"bank"'], "")  # fmt: skip
    assert imap_search("") == (["ALL"], "")
    # every word, wherever it is, not only the two next to each other
    assert imap_search("invoice march") == (["TEXT", '"invoice"', "TEXT", '"march"'], "")
    assert imap_search('"door code" -newsletter') == (
        ["TEXT", '"door code"', "NOT", "TEXT", '"newsletter"'], "")  # fmt: skip
    assert imap_search("from:anna OR from:sam is:unread") == (
        ["OR", "FROM", '"anna"', "FROM", '"sam"', "UNSEEN"], "")  # fmt: skip
    either = (["OR", "FROM", '"anna"', "FROM", '"sam"'], "")
    assert imap_search("{from:anna from:sam}") == imap_search("from:(anna OR sam)") == either
    assert imap_search('from:(anna berg) subject:("rent")') == (
        ["FROM", '"anna berg"', "SUBJECT", '"rent"'], "")  # fmt: skip
    assert imap_search("(rent OR lease OR flat)") == (
        ["OR", "OR", "TEXT", '"rent"', "TEXT", '"lease"', "TEXT", '"flat"'], "")  # fmt: skip
    # what only Gmail knows doesn't keep the rest from being found
    assert imap_search("from:sam has:attachment label:work") == (["FROM", '"sam"'], "")
    assert imap_search("filename:pdf at 10:30")[0] == (
        ["TEXT", '"pdf"', "TEXT", '"at"', "TEXT", '"10:30"'])  # fmt: skip
    assert imap_search("in:inbox فاتورة after:2026/11/01", when) == (
        ["SINCE", "1-Nov-2026", "TEXT"], "فاتورة")  # fmt: skip


def test_a_plain_server_moves_to_archive_and_trash_and_keeps_sent():
    server = FakeImap(gmail=False, move=False)
    mb, _, smtp, opened = box(server, address="you@icloud.com")
    assert opened == [] and mb.settings["smtp_port"] == 587
    one = server.add(raw())
    server.add(raw(subject="Re: Dinner on Friday"))
    found = mb.search("from:anna")
    assert found[0]["id"] == "2" and found[1]["labels"] == ["UNREAD"]
    assert ("SEARCH", "FROM", '"anna"') in server.commands
    assert len(mb.thread(str(one))) == 2
    mb.modify("1", [], ["INBOX"])
    assert ("COPY", "1", '"Archive"') in server.commands and ("EXPUNGE", "1") in server.commands
    mb.trash("2")
    assert server.folders["Trash"] and not server.folders["INBOX"]
    mb.send("anna@example.org", "Hi", "Hello.")
    assert len(smtp.sent) == 1 and server.appended[0][0] == "Sent"


# ----- signing in, keeping the password, Settings -----


def test_connect_checks_both_servers_and_keeps_the_password_encrypted(tmp_path, monkeypatch):
    monkeypatch.setattr(MailAccount.__init__, "__defaults__", (scramble, scramble))
    cfg = Config(app_dir=tmp_path)
    server, smtp = FakeImap(), FakeSmtp()
    said = mailbox.connect(cfg, "you@gmail.com", "app pass", imap=lambda h, p: server,
                           smtp=lambda h, p: smtp)  # fmt: skip
    assert said["ok"] is False and "app password" in said["error"]  # "app pass" != "app-pass"
    assert not MailAccount.of(cfg).connected
    server.password = smtp.password = "abcdefghijklmnop"
    said = mailbox.connect(cfg, " you@gmail.com ", "abcd efgh ijkl mnop",
                           imap=lambda h, p: server, smtp=lambda h, p: smtp)  # fmt: skip
    assert said["ok"] and said["address"] == "you@gmail.com" and said["server"] == "imap.gmail.com"
    kept = (tmp_path / "mail" / "password.bin").read_bytes()
    assert b"abcdefghijklmnop" not in kept and b"abcdefghijklmnop" not in (
        tmp_path / "mail" / "account.json").read_bytes()  # fmt: skip
    assert MailAccount.of(cfg).password() == "abcdefghijklmnop"
    opened = mailbox.connected_mailbox(cfg)
    assert opened.address == "you@gmail.com" and "abcd" not in repr(opened)
    assert mailbox.state(cfg)["connected"]
    assert mailbox.disconnect(cfg) == {"ok": True}
    assert not (tmp_path / "mail" / "password.bin").exists()
    assert mailbox.connected_mailbox(cfg) is None


def test_connect_says_whats_wrong(tmp_path):
    cfg = Config(app_dir=tmp_path)
    assert "email address" in mailbox.connect(cfg, "not an address", "x")["error"]
    assert "app password" in mailbox.connect(cfg, "you@gmail.com", "  ")["error"]
    assert "mail server" in mailbox.connect(cfg, "you@example.com", "x")["error"]

    def unreachable(host, port):
        raise OSError("no network")

    said = mailbox.connect(cfg, "you@example.com", "x", "mail.example.com", imap=unreachable)
    assert said == {"ok": False, "error": mailbox.UNREACHABLE}


def test_servers_and_help():
    assert mailbox.servers("a@example.com", "imap.example.com") == {
        "imap_host": "imap.example.com", "imap_port": 993, "smtp_host": "smtp.example.com",
        "smtp_port": 465}  # fmt: skip
    assert mailbox.servers("a@example.com", "IMAPS://mail.example.com:143", "mail.example.com:587")[
        "smtp_port"] == 587  # fmt: skip
    assert (
        mailbox.help_for("x@googlemail.com")["help"] == "https://myaccount.google.com/apppasswords"
    )
    assert mailbox.help_for("x@example.com") == {"known": False, "name": "", "help": ""}


def test_a_revoked_password_is_said(tmp_path):
    server = FakeImap(password="new")
    mb, _, _, _ = box(server)
    with pytest.raises(GoogleError, match="Connect your email again"):
        mb.search("anna")


def test_a_server_error_is_said_not_raised_raw():
    mb, server, _, _ = box()
    server.add(raw())
    server.uid = lambda *args: ("NO", [b"[CANNOT] Too many connections"])
    with pytest.raises(GoogleError, match="Too many connections"):
        mb.search("anna")
    assert server.closed


def test_the_parsed_message_survives_a_cut_off_fetch():
    data = raw(text="x" * 5000)[:400]
    fetched = {"id": "1", "thread": "1", "labels": [],
               "mail": email.message_from_bytes(data, policy=policy.default)}  # fmt: skip
    assert mailbox.summary(fetched, 100)["subject"] == "Dinner on Friday"


def test_a_misheard_name_finds_the_sender_it_sounds_like():
    """ "Ousmane Khan" found nothing: the email was from Usman Khan (story 208)."""
    from abdoh.google.act import mail_lookup

    mb, server, _, _ = box()
    server.add(raw(subject="Re: Update", frm="Usman Khan <usman.khan@example.org>"))
    server.add(raw(subject="Pension", frm="Commerzbank <info@commerzbank.de>"))
    server.search_finds = lambda keys: keys[0] != "X-GM-RAW" or "newer_than" in keys[1]
    what, text = mail_lookup(mb, 'search | from:"Ousmane Khan"')
    assert "spelt differently" in what and "Usman Khan" in text and "Commerzbank" not in text
    assert mb.near("from:anna") == []
    assert mail_lookup(mb, "search | from:anna")[1] == "No emails matched."
