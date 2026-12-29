"""LinkedIn's official API as a connector: a fake LinkedIn, no network."""

import json
from datetime import datetime
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest

from abdoh import linkedin
from abdoh.browser.vault import SiteVault
from abdoh.connector_actions import change, prompt_section
from abdoh.connectors import Connectors

ME = "urn:li:person:abc"
POST = "https://www.linkedin.com/posts/anna-berg_hello-activity-7123456789012345678-xYz1"
URN = "urn:li:activity:7123456789012345678"


class FakeLinkedIn:
    """Answers like LinkedIn's API; `says`: another status for a path's start."""

    def __init__(self):
        self.asked: list[tuple] = []
        self.says: dict[str, int] = {}

    def request(self, method, url, headers=None, content=None, data=None, json=None):
        path = url.removeprefix("https://api.linkedin.com")
        headers = headers or {}
        body = __import__("json").loads(content) if content else data
        self.asked.append((method, path, body, headers))
        status = next((s for start, s in self.says.items() if path.startswith(start)), 200)
        answer, more = {}, {}
        if url == linkedin.TOKEN:
            good = body["client_secret"] == "secret" and body["code"] == "c0de"
            answer, status = ({"access_token": "tok", "expires_in": 5184000}, 200) if good else (
                {"error": "invalid_client"}, 401)  # fmt: skip
        elif headers.get("Authorization") != "Bearer tok":
            status = 401
        elif path == "/v2/userinfo":
            answer = {"sub": "abc", "name": "Mo"}
        elif path == "/rest/posts" and status == 200:
            status, more = 201, {"x-restli-id": "urn:li:share:99"}
        return SimpleNamespace(status_code=status, headers=more, json=lambda: answer)


@pytest.fixture
def client():
    http = FakeLinkedIn()
    return linkedin.LinkedInClient(auth=lambda: "Bearer tok", http=http), http


def test_a_post_goes_out_as_the_user_word_for_word(client):
    api, http = client
    done = api.call("create_post", {"text": "My app (v1) is out! #python", "link": "https://a.b"})
    assert done == {"text": "Posted: https://www.linkedin.com/feed/update/urn:li:share:99/",
                    "error": False}  # fmt: skip
    method, path, body, headers = http.asked[-1]
    assert (method, path, body["author"], body["visibility"]) == (
        "POST", "/rest/posts", ME, "PUBLIC")  # fmt: skip
    assert body["commentary"] == "My app \\(v1\\) is out! #python"
    assert body["content"]["article"] == {"source": "https://a.b", "title": "https://a.b"}
    assert headers["Linkedin-Version"] in linkedin.versions()


def test_comment_react_reshare_and_delete(client):
    api, http = client
    quoted = "urn%3Ali%3Aactivity%3A7123456789012345678"
    assert not api.call("comment", {"post": POST, "text": "Nice (really)"})["error"]
    assert http.asked[-1][1:3] == (f"/rest/socialActions/{quoted}/comments", {
        "actor": ME, "object": URN, "message": {"text": "Nice (really)"}})  # fmt: skip
    assert not api.call("react", {"post": URN})["error"]
    assert http.asked[-1][2] == {"root": URN, "reactionType": "LIKE"}
    api.call("reshare", {"post": POST})
    assert http.asked[-1][2]["reshareContext"] == {"parent": URN}
    api.call("delete_post", {"post": "urn:li:share:99"})
    assert http.asked[-1][:2] == ("DELETE", "/rest/posts/urn%3Ali%3Ashare%3A99")


def test_what_cant_be_done_is_said_and_nothing_is_sent(client):
    api, http = client
    for tool, given, why in (
        ("comment", {"post": "https://example.com/1", "text": "x"}, "isn't a LinkedIn post"),
        ("create_post", {"text": "  "}, "no text"),
        ("create_post", {"text": "a" * 3001}, "at most 3000"),
        ("react", {"post": POST, "reaction": "ANGRY"}, "reactions are"),
        ("read_feed", {}, "no tool"),
    ):
        result = api.call(tool, given)
        assert result["error"] and why in result["text"]
    assert {path for _m, path, _b, _h in http.asked} == {"/v2/userinfo"}
    http.says["/rest/socialActions"] = 403
    assert "Abdoh's own browser" in api.call("comment", {"post": POST, "text": "x"})["text"]


def test_a_month_without_a_version_is_skipped(client):
    api, http = client
    assert linkedin.versions(datetime(2026, 12, 29)) == ["202610", "202609", "202608", "202606"]
    assert linkedin.versions(datetime(2027, 1, 5))[0] == "202611"
    http.says["/rest/reactions"] = 426
    assert api.call("react", {"post": POST})["error"]
    asked = [h["Linkedin-Version"] for _m, p, _b, h in http.asked if p.startswith("/rest")]
    assert asked == linkedin.versions()  # no more than those


def connected(tmp_path, monkeypatch, secret="secret", port=0):
    """Connected as the user would: the form, LinkedIn's page, and back."""
    monkeypatch.setattr(linkedin, "PORT", port)
    http, pages = FakeLinkedIn(), []
    c = Connectors(tmp_path, http=http, open_browser=pages.append)

    class Server:
        server_address = ("127.0.0.1", 0)

        def serve_forever(self):
            pass

        shutdown = server_close = serve_forever

    monkeypatch.setattr(linkedin, "callback_server", lambda callback, _port: Server())
    started = c.add("linkedin", client_id="id1", client_secret=secret)
    return c, http, pages, started


def come_back(c, pages, **query):
    page = parse_qs(urlparse(pages[-1]).query)
    query = {"state": page["state"][0], "code": "c0de", **query}
    words = "&".join(f"{k}={v}" for k, v in query.items())
    return page, c._sign_ins["linkedin"].callback(f"/callback?{words}")


def test_signing_in_with_the_users_own_app(tmp_path, monkeypatch):
    c, _http, pages, started = connected(tmp_path, monkeypatch)
    assert started["waiting"] and c.load() == []
    page, (status, _words) = come_back(c, pages)
    assert status == 200 and page["scope"] == [linkedin.SCOPES]
    assert page["redirect_uri"] == ["http://localhost:47813/callback"]
    assert c.check("linkedin")["ok"]
    item = c.get("linkedin")
    assert item["permission"] == "ask" and len(item["tools"]) == 6
    kept = b"".join(p.read_bytes() for p in tmp_path.rglob("*") if p.is_file())
    assert b"secret" not in kept.replace(b"client_secret", b"") and b'"tok"' not in kept
    assert c.reconnect("linkedin")["waiting"]  # after 60 days: the kept app, no typing


def test_a_wrong_secret_or_a_no_keeps_nothing(tmp_path, monkeypatch):
    c, _http, pages, _started = connected(tmp_path, monkeypatch, secret="wrong")
    assert come_back(c, pages)[1][0] == 400
    assert "client secret" in c.progress("linkedin")["error"] and c.load() == []
    assert "Paste the client ID" in c.add("linkedin")["error"]
    c.add("linkedin", client_id="id1", client_secret="secret")
    come_back(c, pages, error="user_cancelled_login")
    assert "didn't allow" in c.progress("linkedin")["error"] and c.load() == []


def test_a_taken_port_is_said(tmp_path, monkeypatch):
    _c, _http, _pages, started = connected(tmp_path, monkeypatch, port=1)
    assert "Another program uses port" in started["error"]


def test_the_question_shows_the_text_and_the_browser_goes_first(tmp_path, monkeypatch):
    c, http, pages, _started = connected(tmp_path, monkeypatch)
    come_back(c, pages)
    c.check("linkedin")
    held = []
    line = "linkedin | create_post | " + json.dumps({"text": "Out now!"}) + " | post about the app"
    asked = change(c, line, held.append, False)
    assert asked == "LinkedIn: post about the app: “Out now!”. Should I go ahead?"
    assert not any(p == "/rest/posts" for _m, p, _b, _h in http.asked)
    assert held[0]() == "Done in LinkedIn."
    assert "It can't read posts" in prompt_section(c)
    vault = SiteVault(tmp_path)
    site = vault.register("https://www.linkedin.com/feed/")
    assert "use ACTION browser first" in prompt_section(c)
    vault.set_login_status(site.id, "needs_login")
    assert "use ACTION browser first" not in prompt_section(c)
