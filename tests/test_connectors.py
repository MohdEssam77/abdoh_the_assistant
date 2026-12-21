"""Connectors: kept without secrets, connected with a token or a sign-in, checked (story 296)."""

from __future__ import annotations

import dataclasses
import json
import threading
import time
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from abdoh import connectors as cn
from abdoh_core.mcp.vault import Vault
from tests.test_mcp_client import Fake


@pytest.fixture
def fake():
    made = []

    def make(**kw):
        made.append(Fake(**kw))
        return made[-1]

    yield make
    for f in made:
        f.close()


def browser_for(server):
    """The user signs in at the fake server: its browser comes back with a code."""

    def browser(page):
        q = {k: v[0] for k, v in parse_qs(urlparse(page).query).items()}
        server.challenges["c-1"] = q["code_challenge"]
        threading.Thread(target=lambda: httpx.get(
            f"{q['redirect_uri']}?code=c-1&state={q['state']}"), daemon=True).start()  # fmt: skip

    return browser


def make(tmp_path, **kw):
    vault = Vault(tmp_path / "connectors", protect=lambda b: b[::-1], unprotect=lambda b: b[::-1])
    return cn.Connectors(tmp_path, vault=vault, **kw)


def wait_for(test, seconds=5.0):
    end = time.time() + seconds
    while time.time() < end:
        if test():
            return True
        time.sleep(0.05)
    return False


def test_a_token_connector_is_checked_kept_and_never_written_in_clear(tmp_path, fake):
    server = fake(token="ghp_secret")
    c = make(tmp_path)
    bad = c.add("custom", name="Work", url=server.url, sign_in="token", token="nope")
    assert not bad["ok"] and "didn't accept this token" in bad["error"]
    assert c.load() == []  # nothing kept from a token that didn't work
    done = c.add("custom", name="Work", url=server.url, sign_in="token", token="ghp_secret")
    assert done == {"ok": True, "id": "work"}
    item = c.get("work")
    assert item["status"] == "connected" and [t["name"] for t in item["tools"]] == [
        "list_commits", "create_page", "search"]  # fmt: skip
    assert item["tools"][0]["read_only"] and not item["tools"][1]["read_only"]
    on_disk = (tmp_path / "connectors.json").read_text("utf-8")
    assert "ghp_secret" not in on_disk
    assert b"ghp_secret" not in (tmp_path / "connectors" / "work.bin").read_bytes()
    assert "ghp_secret" not in json.dumps(c.view())
    assert c.call("work", "search", {"q": "x"})["text"].startswith("ran search")


def test_github_is_read_only_until_the_user_allows_changes(tmp_path, fake, monkeypatch):
    server = fake(token="ghp_1")
    github = dataclasses.replace(cn.KINDS["github"], url=server.url)
    monkeypatch.setitem(cn.KINDS, "github", github)
    c = make(tmp_path)
    assert c.add("github", token="ghp_1")["ok"]
    assert c.get("github")["permission"] == "read only"
    sent = server.seen[-1][1]
    assert sent["X-MCP-Readonly"] == "true" and "repos" in sent["X-MCP-Toolsets"]
    c.set_permission("github", "ask")
    c.call("github", "search")
    assert "X-MCP-Readonly" not in server.seen[-1][1]  # a new client, without the header
    assert c.set_permission("github", "everything") is None


def test_oauth_sign_in_then_checked_then_refreshed_on_a_401(tmp_path, fake):
    server = fake(token="tok-1")
    server.expires = 3600
    c = make(tmp_path)
    c.open_browser = browser_for(server)
    started = c.add("custom", name="Notes", url=server.url, sign_in="oauth")
    assert started["ok"] and started["waiting"] and started["page"].startswith("http://127.0.0.1")
    assert wait_for(lambda: (c.get("notes") or {}).get("status") == "connected")
    assert c.progress("notes")["state"] == "done"
    assert c.get("notes")["sign_in"] == "oauth" and len(c.get("notes")["tools"]) == 3
    assert "tok-1" not in (tmp_path / "connectors.json").read_text("utf-8")
    # the server stops taking the token: Abdoh refreshes it once and goes on
    server.token = "tok-2"
    assert c.call("notes", "search")["text"].startswith("ran search")
    assert server.refreshed >= 1
    assert c.vault.get("notes")["oauth"]["access_token"] == "tok-2"


def test_status_follows_what_happens(tmp_path, fake):
    server = fake()
    c = make(tmp_path)
    assert c.add("custom", name="Open", url=server.url)["ok"]
    server.token = "now-needed"
    with pytest.raises(cn.ConnectorError, match="sign in again"):
        c.call("open", "search")
    assert c.get("open")["status"] == "sign in"
    server.close()
    assert not c.check("open")["ok"]
    assert c.get("open")["status"] == "unreachable"
    c.set_on("open", False)
    assert c.view()["connected"][0]["status"] == "off"
    with pytest.raises(cn.ConnectorError, match="is off"):
        c.call("open", "search")
    assert c.disconnect("open") and c.get("open") is None and c.vault.get("open") == {}
    with pytest.raises(cn.ConnectorError, match="isn't connected"):
        c.call("open", "search")


def test_rechecks_at_start_and_every_few_hours(tmp_path, fake):
    server = fake()
    clock = [1000.0]
    c = make(tmp_path, clock=lambda: clock[0])
    assert not c.recheck_due(background=False)  # nothing connected
    c.add("custom", name="Open", url=server.url)
    before = len(server.seen)
    assert c.recheck_due(background=False)  # at start
    assert len(server.seen) > before
    clock[0] += 3600
    assert not c.recheck_due(background=False)
    clock[0] += cn.RECHECK_SECONDS
    assert c.recheck_due(background=False)


def test_addresses_and_the_catalog():
    assert cn.check_url("homeassistant.local:8123", "/api/mcp") == (
        "http://homeassistant.local:8123/api/mcp"
    )
    assert cn.check_url("http://192.168.1.5:8123/api/mcp", "/api/mcp").endswith(":8123/api/mcp")
    assert cn.check_url("mcp.example.com/mcp") == "https://mcp.example.com/mcp"
    for bad in ("http://example.com/mcp", "ftp://x", "", "not a url at all"):
        with pytest.raises(cn.ConnectorError):
            cn.check_url(bad)
    for kind in cn.CATALOG:
        assert not kind.url or kind.url.startswith("https://"), kind.id
        assert kind.sign_in in ("token", "oauth", "none") and kind.permission in cn.PERMISSIONS
    assert {"github", "notion"} <= set(cn.KINDS)
    assert cn.permission_word("read-only") == "read only"
    assert cn.permission_word("allow changes") == "allow"
    assert cn.permission_word("ask me first") == "ask"
    assert cn.permission_word("purple") == ""


def test_a_tool_is_kept_short():
    props = {"owner": {"type": "string"}, "n": {"type": ["integer", "null"]}}
    long = {"name": "t", "description": "word " * 200, "read_only": True,
            "input": {"properties": props, "required": ["owner"]}}  # fmt: skip
    kept = cn.compact_tool(long)
    assert len(kept["description"]) <= cn.TOOL_WORDS and kept["description"].endswith("…")
    assert kept["args"] == "owner* (string), n (integer/null)"


def test_the_window_api(tmp_path, fake):
    from abdoh.config import Config
    from abdoh.events import Bus
    from abdoh.ui.api import AppApi, UiState

    server = fake()
    cfg = Config(app_dir=tmp_path)
    api = AppApi(Bus(), UiState(), cfg)
    shared = cn.Connectors.of(tmp_path)
    shared.vault = Vault(tmp_path / "connectors", protect=bytes, unprotect=bytes)
    view = api.connectors_state()
    assert view["connected"] == [] and view["catalog"][0]["id"] == "github"
    assert api.connector_add("custom", {"name": "Open", "url": server.url})["ok"]
    assert api.connectors_state()["connected"][0]["tools"] == 3
    assert api.connector_permission("open", "allow")["ok"]
    assert api.connector_on("open", False)["ok"]
    assert api.connector_add("github", {})["error"] == "Paste the token first."
    assert api.connector_disconnect("open")["ok"]
    assert api.connectors_state()["connected"] == []
