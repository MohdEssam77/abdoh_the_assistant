"""Connect with Google (abdoh/google/auth.py, story 177), against a fake Google."""

import hashlib
import time
from urllib.parse import parse_qs, urlencode, urlparse

import pytest
from test_chatgpt import Response, b64url, scramble

from abdoh.config import Config
from abdoh.google import auth
from abdoh.google.auth import (
    EVENTS_SCOPE,
    NOT_CONNECTED,
    NOT_SET_UP,
    REVOKE_URL,
    SCOPES,
    SIGNED_OUT,
    TOKEN_URL,
    USERINFO_URL,
    Account,
    GoogleError,
    Session,
    SignIn,
)


@pytest.fixture(autouse=True)
def google_client(monkeypatch):
    monkeypatch.setattr(auth, "GOOGLE_CLIENT", {"id": "abdoh.apps.googleusercontent.com",
                                                "secret": "not-a-secret"})  # fmt: skip
    monkeypatch.delenv("ABDOH_GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("ABDOH_GOOGLE_CLIENT_SECRET", raising=False)


class FakeGoogle:
    """Answers each call with the next prepared response for that URL; records the calls."""

    def __init__(self):
        self.answers: dict[str, list] = {}
        self.calls: list[tuple] = []

    def answer(self, url, *responses):
        self.answers.setdefault(url, []).extend(responses)

    def _next(self, url):
        queue = self.answers.get(url) or []
        if not queue:
            raise AssertionError(f"nothing prepared for {url}")
        answer = queue.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def post(self, url, data=None, **kw):
        self.calls.append(("POST", url, data or {}))
        return self._next(url)

    def get(self, url, headers=None, **kw):
        self.calls.append(("GET", url, headers or {}))
        return self._next(url)

    def request(self, method, url, headers=None, **kw):
        self.calls.append((method, url, headers or {}))
        return self._next(url)


ALL = " ".join(SCOPES)


def account(tmp_path) -> Account:
    return Account(tmp_path / "google", protect=scramble, unprotect=scramble)


def signed_in(tmp_path, expires_in=3600, scope=ALL) -> Account:
    acc = account(tmp_path)
    acc.update(email="you@gmail.com")
    acc.save_tokens({"access_token": "access-1", "refresh_token": "refresh-1",
                     "expires_at": time.time() + expires_in, "scopes": scope.split()})  # fmt: skip
    return acc


def tokens(scope=ALL, refresh="refresh-1"):
    answer = {"access_token": "access-1", "expires_in": 3599, "scope": scope,
              "token_type": "Bearer", "id_token": "x"}  # fmt: skip
    if refresh:
        answer["refresh_token"] = refresh
    return answer


def sign_in_at(tmp_path, google=None):
    google = google or FakeGoogle()
    sign_in = SignIn(account(tmp_path), http=google, open_browser=lambda url: None)
    url = sign_in.authorize_url(50123)
    return sign_in, google, {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}


def come_back(sign_in, **query):
    return sign_in.callback(f"/?{urlencode({'state': sign_in._state, **query})}")


# ----- the sign-in -----


def test_googles_page_is_asked_for_everything_with_pkce(tmp_path):
    sign_in, _, query = sign_in_at(tmp_path)
    assert query["client_id"] == "abdoh.apps.googleusercontent.com"
    assert query["redirect_uri"] == "http://127.0.0.1:50123/"
    assert set(query["scope"].split()) == set(SCOPES) and EVENTS_SCOPE in query["scope"]
    assert "gmail" not in query["scope"]  # mail is IMAP with an app password (story 183)
    assert query["access_type"] == "offline" and query["prompt"] == "consent"
    assert query["code_challenge_method"] == "S256"
    assert query["code_challenge"] == b64url(hashlib.sha256(sign_in._verifier.encode()).digest())
    assert query["state"] and "login_hint" not in query
    signed_in(tmp_path).clear_tokens()
    again = SignIn(account(tmp_path), http=FakeGoogle(), open_browser=lambda url: None)
    assert parse_qs(urlparse(again.authorize_url(1)).query)["login_hint"] == ["you@gmail.com"]


def test_a_finished_sign_in_is_kept_encrypted(tmp_path):
    sign_in, google, _ = sign_in_at(tmp_path)
    google.answer(TOKEN_URL, Response(200, tokens()))
    google.answer(USERINFO_URL, Response(200, {"email": "you@gmail.com", "sub": "1"}))
    status, words = come_back(sign_in, code="the-code")
    assert status == 200 and "connected" in words and sign_in.state == "done"
    form = google.calls[0][2]
    assert form["code_verifier"] == sign_in._verifier and form["client_secret"] == "not-a-secret"
    assert form["redirect_uri"] == "http://127.0.0.1:50123/"
    kept = account(tmp_path)
    assert kept.connected and kept.info()["email"] == "you@gmail.com"
    assert kept.tokens()["refresh_token"] == "refresh-1" and kept.can(EVENTS_SCOPE)
    assert b"refresh-1" not in (tmp_path / "google" / "tokens.bin").read_bytes()
    assert "refresh" not in (tmp_path / "google" / "account.json").read_text()


def test_an_unticked_box_connects_with_a_warning(tmp_path):
    sign_in, google, _ = sign_in_at(tmp_path)
    google.answer(TOKEN_URL, Response(200, tokens(scope="openid email")))
    google.answer(USERINFO_URL, Response(200, {"email": "you@gmail.com"}))
    come_back(sign_in, code="c")
    assert sign_in.state == "done" and "the calendar and finding people" in sign_in.warning
    assert not account(tmp_path).can(EVENTS_SCOPE)


def test_saying_no_or_a_stranger_changes_nothing(tmp_path):
    sign_in, google, _ = sign_in_at(tmp_path)
    assert sign_in.callback("/?state=wrong&code=c")[0] == 400 and sign_in.state == "waiting"
    status, words = come_back(sign_in, error="access_denied")
    assert status == 400 and "didn't allow" in words and google.calls == []
    assert not account(tmp_path).connected


def test_a_refused_code_or_no_refresh_token_fails(tmp_path):
    sign_in, google, _ = sign_in_at(tmp_path)
    google.answer(TOKEN_URL, Response(400, {"error": "invalid_grant"}))
    come_back(sign_in, code="c")
    assert sign_in.state == "failed" and "didn't accept" in sign_in.error
    sign_in, google, _ = sign_in_at(tmp_path)
    google.answer(TOKEN_URL, Response(200, tokens(refresh="")))
    come_back(sign_in, code="c")
    assert sign_in.state == "failed" and not account(tmp_path).connected


def test_the_client_comes_from_googles_file(tmp_path, monkeypatch):
    import json
    from pathlib import Path

    from abdoh import config

    monkeypatch.setattr(auth, "GOOGLE_CLIENT", {"id": "", "secret": ""})
    assert auth.client() == {"id": "", "secret": ""}  # no file: not set up
    kept = Path(config.BUNDLE_DIR) / "google_client.json"
    downloaded = {"installed": {"client_id": "file.apps.googleusercontent.com",
                                "client_secret": "GOCSPX-file"}}  # fmt: skip
    kept.write_text(json.dumps(downloaded))
    assert auth.client() == {"id": "file.apps.googleusercontent.com", "secret": "GOCSPX-file"}
    assert auth.set_up()
    kept.write_text("{not json")
    assert auth.client()["id"] == ""


def test_not_set_up_yet(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "GOOGLE_CLIENT", {"id": "", "secret": ""})
    cfg = Config(app_dir=tmp_path)
    assert auth.connect(cfg, open_browser=lambda url: None) == {"ok": False, "error": NOT_SET_UP}
    assert auth.state(cfg)["set_up"] is False
    monkeypatch.setenv("ABDOH_GOOGLE_CLIENT_ID", "owner.apps.googleusercontent.com")
    assert auth.set_up() and auth.client()["id"] == "owner.apps.googleusercontent.com"


# ----- the session -----


def test_a_fresh_token_is_used_and_an_old_one_refreshed(tmp_path):
    google = FakeGoogle()
    session = Session(signed_in(tmp_path), http=google)
    assert session.access_token() == "access-1" and google.calls == []
    session = Session(signed_in(tmp_path, expires_in=30), http=google)
    google.answer(TOKEN_URL, Response(200, {"access_token": "access-2", "expires_in": 3599}))
    assert session.access_token() == "access-2"
    kept = account(tmp_path).tokens()
    assert kept["refresh_token"] == "refresh-1" and kept["scopes"] == sorted(ALL.split())


def test_a_refused_refresh_means_connecting_again(tmp_path):
    google = FakeGoogle()
    session = Session(signed_in(tmp_path, expires_in=30), http=google)
    google.answer(TOKEN_URL, Response(400, {"error": "invalid_grant"}))
    with pytest.raises(GoogleError, match=SIGNED_OUT):
        session.access_token()
    assert not account(tmp_path).connected
    with pytest.raises(GoogleError, match=NOT_CONNECTED):
        session.access_token()


def test_a_call_tries_again_with_a_fresh_token_once(tmp_path):
    google = FakeGoogle()
    session = Session(signed_in(tmp_path), http=google)
    url = "https://gmail.googleapis.com/gmail/v1/users/me/profile"
    google.answer(url, Response(401, {}), Response(200, {"emailAddress": "you@gmail.com"}))
    google.answer(TOKEN_URL, Response(200, {"access_token": "access-2", "expires_in": 3599}))
    assert session.call("GET", url).json()["emailAddress"] == "you@gmail.com"
    assert google.calls[-1][2]["Authorization"] == "Bearer access-2"


def test_disconnect_revokes_and_forgets(tmp_path):
    google = FakeGoogle()
    google.answer(REVOKE_URL, Response(200, {}))
    assert Session(signed_in(tmp_path), http=google).sign_out()
    assert google.calls == [("POST", REVOKE_URL, {"token": "refresh-1"})]
    assert not account(tmp_path).connected and account(tmp_path).tokens() is None
    google.answer(REVOKE_URL, OSError("offline"))
    assert not Session(signed_in(tmp_path), http=google).sign_out()  # forgotten anyway
    assert not account(tmp_path).connected


def test_the_cards_state_has_no_secrets(tmp_path):
    cfg = Config(app_dir=tmp_path)
    Account(tmp_path / "google").update(email="you@gmail.com")
    acc = Account(tmp_path / "google", protect=scramble, unprotect=scramble)
    acc.save_tokens({"access_token": "a", "refresh_token": "r", "expires_at": 0,
                     "scopes": ["openid", "email"]})  # fmt: skip
    state = auth.state(cfg)
    assert state == {"set_up": True, "connected": True, "email": "you@gmail.com",
                     "missing": "the calendar and finding people in your contacts",
                     "send_without_asking": False}  # fmt: skip
