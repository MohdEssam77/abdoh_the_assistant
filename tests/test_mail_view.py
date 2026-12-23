"""Story 189: an email as it looks, in the chat (abdoh/google/mailview.py, the mailbox's view
and attachment, the router's `ACTION mail: show`, the window's card)."""

import json
from email.message import EmailMessage

from test_gmail import FakeGmail, mail_router, said
from test_keep_listening import make_daemon
from test_mailbox import box

from abdoh.config import Config
from abdoh.day_chat import MAIL_MARK
from abdoh.google.mailview import attachment, clean_html, page, view
from abdoh.ui.api import AppApi, UiState

PIXEL = b"\x89PNG\r\n\x1a\nfake-picture"


def newsletter() -> EmailMessage:
    """HTML with an inline picture, a web picture and a PDF, and a text version."""
    mail = EmailMessage()
    mail["From"] = "TAP <booking@tap.example>"
    mail["To"] = "you@gmail.com"
    mail["Subject"] = "Your booking"
    mail["Date"] = "Tue, 8 Dec 2026 09:12:00 +0000"
    mail.set_content("Your trip is booked.")
    mail.add_alternative(
        '<p>Your <b>trip</b> is booked.</p><img src="cid:logo@tap"><img src="https://t.example/open.gif">',
        subtype="html",
    )
    mail.get_payload()[1].add_related(PIXEL, "image", "png", cid="<logo@tap>")
    mail.add_attachment(b"%PDF-1.4 pass", maintype="application", subtype="pdf",
                        filename="boarding pass.pdf")  # fmt: skip
    return mail


# ----- what's shown -----


def test_html_inline_pictures_and_attachments():
    shown = view(newsletter())
    assert shown["subject"] == "Your booking" and shown["from"].startswith("TAP")
    assert "<b>trip</b>" in shown["html"]
    assert 'src="data:image/png;base64,' in shown["html"]  # the cid: picture is in
    assert shown["remote"] is True  # the web picture is there, blocked until asked
    assert shown["text"] == "Your trip is booked."
    assert shown["attachments"] == [
        {"index": 0, "name": "boarding pass.pdf", "type": "application/pdf", "size": 13}
    ]
    assert attachment(newsletter(), 0) == ("boarding pass.pdf", b"%PDF-1.4 pass")


def test_plain_text_only_and_other_encodings():
    mail = EmailMessage()
    mail["Subject"] = "=?utf-8?b?w4lsw6h2ZQ==?="  # "Élève", encoded
    mail.set_content("Grüße aus Köln", charset="iso-8859-1")
    shown = view(mail)
    assert shown["subject"] == "Élève" and shown["text"] == "Grüße aus Köln"
    assert shown["html"] == "" and shown["remote"] is False and shown["attachments"] == []


def test_html_only_gives_its_text_too():
    mail = EmailMessage()
    mail.set_content("<p>Hello <i>there</i></p>", subtype="html")
    shown = view(mail)
    assert "<i>there</i>" in shown["html"] and "Hello" in shown["text"]


def test_what_runs_is_taken_out():
    cleaned = clean_html(
        "<html><head><script>steal()</script><meta http-equiv=refresh content='0;url=x'></head>"
        '<body onload="steal()"><p onclick="steal()" style="color:red">Hi</p>'
        '<a href="javascript:steal()">a</a><a href=" JaVa\tscript:steal()">b</a>'
        '<a href="https://ok.example">c</a><iframe src="https://evil.example"></iframe>'
        '<form action="https://evil.example"><input name=p><button>Go</button></form>'
        '<img src="data:text/html,<script>x</script>">'
        '<svg onload="steal()"><script>x</script></svg>'
        '<div style="background:url(javascript:steal())">d</div>'
        "<style>p{color:blue}</style><style>@import url(https://evil.example/x.css);</style>"
    )
    assert "steal" not in cleaned and "script" not in cleaned.lower()
    assert "iframe" not in cleaned and "<form" not in cleaned and "<input" not in cleaned
    assert "http-equiv" not in cleaned and "evil" not in cleaned
    assert '<p style="color:red">Hi</p>' in cleaned
    assert '<a href="https://ok.example" target="_blank"' in cleaned
    assert "<style>p{color:blue}</style>" in cleaned


def test_a_missing_inline_picture_is_left_out():
    assert clean_html('<img src="cid:gone" alt="x">') == '<img alt="x">'


def test_the_page_blocks_web_pictures_until_asked():
    assert "img-src data:;" in page("<p>x</p>", pictures=False)
    assert "img-src data: https: http:;" in page("<p>x</p>", pictures=True)
    assert "default-src 'none'" in page("", pictures=True)  # never scripts


# ----- the mailbox -----


def test_the_mailbox_fetches_the_whole_message():
    mb, server, _, _ = box()
    server.add(newsletter().as_bytes())
    shown = mb.view("1001")
    assert shown["id"] == "1001" and shown["attachments"][0]["name"] == "boarding pass.pdf"
    fetches = [c for c in server.commands if c[0] == "FETCH"]
    assert "BODY.PEEK[])" in fetches[-1][2]  # all of it, not the first 200 KB
    assert mb.attachment("1001", 0) == ("boarding pass.pdf", b"%PDF-1.4 pass")


# ----- the router and the daemon -----


class ShowingGmail(FakeGmail):
    def view(self, mid):
        self.viewed = mid
        return {"id": mid, **view(newsletter())}


def test_show_puts_the_email_in_the_chat(tmp_path):
    router, _, brain, board = mail_router(
        tmp_path, ["It's in the chat.\nACTION mail: show | 1001\n"]
    )
    router.gmail = ShowingGmail()
    shown = []
    router.on_mail_view = lambda mail: shown.append(mail) or True
    assert said(router, "show me the email from TAP") == "It's in the chat."
    assert router.gmail.viewed == "1001" and shown[0]["subject"] == "Your booking"
    assert board == []


def test_from_the_phone_its_text_goes_on_the_board(tmp_path):
    router, _, _, board = mail_router(tmp_path, ["ACTION mail: show | 1001\n"])
    router.gmail = ShowingGmail()
    router.on_mail_view = lambda mail: False  # the daemon: a phone turn
    said(router, "show me the email")
    assert board and "**Subject:** Your booking" in board[0] and "trip is booked" in board[0]


def test_the_daemon_shows_it_on_the_home_page(tmp_path):
    daemon, bus = make_daemon(tmp_path)
    assert daemon._on_mail_view({"id": "1001", "subject": "Hi", "html": "<p>x</p>"})
    events = bus.pending_events()
    assert events[0] == (
        "mail_view",
        {"id": "1001", "subject": "Hi", "html": "<p>x</p>", "key": "m1"},
    )
    assert ("page", "home") in events
    daemon._phone_turn = True
    assert not daemon._on_mail_view({"id": "1002"})


# ----- the window -----


def test_the_page_gets_the_card_and_asks_for_the_html(tmp_path):
    state = UiState()
    state.feed("mail_view", {"key": "m1", "id": "1001", **view(newsletter())})
    ((kind, card),) = state.drain()
    assert kind == "mail_view" and card["html"] is True and "base64" not in json.dumps(card)
    (line,) = state.snapshot()["history"]
    assert line.startswith(f"{MAIL_MARK}m1\x00") and json.loads(line.split("\x00")[2]) == card
    api = AppApi(None, state, Config(app_dir=tmp_path))
    assert "<b>trip</b>" in api.mail_page("m1") and "img-src data:;" in api.mail_page("m1")
    assert "https:" in api.mail_page("m1", True)
    assert api.mail_page("m9") == ""
    assert api.mail_attachment("m9", 0)["ok"] is False


def test_an_attachment_is_saved_in_downloads_and_opened(tmp_path, monkeypatch):
    from abdoh.claude import code
    from abdoh.google import mailbox

    class Box:
        def attachment(self, mid, index):
            return "pass.pdf", b"%PDF"

    monkeypatch.setattr(mailbox, "connected_mailbox", lambda cfg: Box())
    monkeypatch.setattr(code, "user_folders", lambda: {"Downloads": tmp_path})
    (tmp_path / "pass.pdf").write_bytes(b"old")  # taken: a free name
    opened = []
    state = UiState()
    state.feed("mail_view", {"key": "m1", "id": "1001", "subject": "x"})
    api = AppApi(None, state, Config(app_dir=tmp_path), open_path=opened.append)
    result = api.mail_attachment("m1", 0, "open")
    assert result["ok"] and result["name"] != "pass.pdf"
    assert (tmp_path / result["name"]).read_bytes() == b"%PDF" and opened


def test_dangerous_attachment_is_revealed_not_executed_and_reserved_name_sanitized(
    tmp_path, monkeypatch
):
    import subprocess
    import sys

    from abdoh.claude import code
    from abdoh.google import mailbox

    class Box:
        def attachment(self, mid, index):
            return "invoice.exe", b"MZ"

    monkeypatch.setattr(mailbox, "connected_mailbox", lambda cfg: Box())
    monkeypatch.setattr(code, "user_folders", lambda: {"Downloads": tmp_path})
    opened, revealed = [], []
    monkeypatch.setattr(subprocess, "Popen", lambda args, **kw: revealed.append(args))
    state = UiState()
    state.feed("mail_view", {"key": "m1", "id": "1001", "subject": "x"})
    api = AppApi(None, state, Config(app_dir=tmp_path), open_path=opened.append)
    result = api.mail_attachment("m1", 0, "open")
    assert result["ok"] and result["name"] == "invoice.exe"
    if sys.platform == "win32":
        assert opened == [] and revealed and revealed[0][0] == "explorer"
    else:
        assert opened == [str(tmp_path)]

    mail = EmailMessage()
    mail.set_content("Hi")
    mail.add_attachment(b"x", maintype="text", subtype="plain", filename="CON.txt")
    assert attachment(mail, 0)[0] == "_CON.txt"


def test_a_mail_inside_a_form_is_shown():
    cleaned = clean_html('<form action="https://x.example"><p>Your order</p><input name=q></form>')
    assert cleaned == "<p>Your order</p>"


def test_an_email_with_nothing_left_to_see_shows_its_plain_text():
    mail = EmailMessage()
    mail.set_content("Your order is on its way.")
    mail.add_alternative("<style>p {}</style><title>Your order<p>Never closed</p>", subtype="html")
    shown = view(mail)
    assert shown["html"] == "" and shown["text"] == "Your order is on its way."
    mail = EmailMessage()
    mail.set_content("Your order is on its way.")
    mail.add_alternative("<style>p {}</style><div>&nbsp;</div><p>On its way</p>", subtype="html")
    assert "On its way" in view(mail)["html"]


def test_tags_without_an_end_dont_hide_the_rest():
    cleaned = clean_html(
        "<title>Newsletter</title><embed src='x.swf'><p>One</p><script src='x.js'/>"
        "<frame src='y'><p>Two</p><svg/><p>Three</p>"
    )
    assert "Newsletter" not in cleaned and "embed" not in cleaned and "frame" not in cleaned
    assert "<p>One</p>" in cleaned and "<p>Two</p>" in cleaned and "<p>Three</p>" in cleaned
