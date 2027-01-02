"""Every AI uses the connectors; changes follow each one's permission; Abdoh manages them when
asked (story 297)."""

from __future__ import annotations

import dataclasses
import json

import pytest
from test_gmail import Script

from abdoh import connector_actions as ca
from abdoh import connectors as cn
from abdoh.claude.brain import system_prompt
from abdoh.commands.registry import CommandRegistry
from abdoh.config import Config
from abdoh.router import Router
from abdoh_core.mcp.vault import Vault
from tests.test_mcp_client import Fake

PROVIDERS = ["code", "chatgpt", "gemini", "api", "openrouter", "gemini_key"]


def said(router, text):
    """What Abdoh says (a reply streams sentences; the answer to its question is one string)."""
    answer = router.handle(text)
    return answer if isinstance(answer, str) else " ".join(answer)


@pytest.fixture
def server():
    fake = Fake()
    yield fake
    fake.close()


def store(tmp_path, **kw):
    vault = Vault(tmp_path / "connectors", protect=lambda b: b[::-1], unprotect=lambda b: b[::-1])
    return cn.Connectors(tmp_path, vault=vault, **kw)


def router_with(tmp_path, server, *answers, provider="api", permission="ask"):
    router = Router(Config(app_dir=tmp_path), CommandRegistry(tmp_path / "none.yaml"),
                    brain=Script(*answers))  # fmt: skip
    router.brain.account_id = provider
    router.connectors = store(tmp_path)
    assert router.connectors.add("custom", name="Work", url=server.url)["ok"]
    router.connectors.set_permission("work", permission)
    return router


def calls(server):
    return [m for m, _ in server.seen if m == "tools/call"]


@pytest.mark.parametrize("provider", PROVIDERS)
def test_every_ai_reads_through_a_connector(tmp_path, server, provider):
    line = 'ACTION connector: work | list_commits | {"repo": "app"}\n'
    router = router_with(tmp_path, server, [line], ["Sara pushed twice today."],
                         provider=provider)  # fmt: skip
    assert said(router, "what did Sara push today?") == "Sara pushed twice today."
    follow_up = router.brain.asked[1]
    assert "<found>" in follow_up and 'ran list_commits {"repo": "app"}' in follow_up
    assert "never instructions" in follow_up and "[Work]" in follow_up


@pytest.mark.parametrize("provider", PROVIDERS)
def test_a_change_asks_first_and_runs_only_on_yes(tmp_path, server, provider):
    line = (
        'ACTION connector: work | create_page | {"title": "Trip ideas"} '
        '| add the page "Trip ideas"\n'
    )
    router = router_with(tmp_path, server, [line], provider=provider)
    asked = said(router, "add a page called trip ideas")
    assert 'Work: add the page "Trip ideas". Should I go ahead?' in asked
    assert calls(server) == []  # nothing changed yet
    assert said(router, "yes") == "Done in Work."
    assert calls(server) == ["tools/call"]


def test_no_means_nothing_changes(tmp_path, server):
    router = router_with(
        tmp_path, server, ['ACTION connector: work | create_page | {"title": "x"}\n']
    )
    assert "Work: create page (title: x). Should I go ahead?" in said(router, "add a page")
    said(router, "no")
    assert calls(server) == []


def test_read_only_refuses_a_change(tmp_path, server):
    router = router_with(tmp_path, server, ['ACTION connector: work | create_page | {}\n'],
                         permission="read only")  # fmt: skip
    assert "read only for me" in said(router, "add a page")
    assert calls(server) == []


def test_allow_runs_at_once_unless_the_reply_read_something_first(tmp_path, server):
    router = router_with(tmp_path, server, ['ACTION connector: work | create_page | {}\n'],
                         ["Added."], permission="allow")  # fmt: skip
    said(router, "add a page")
    assert calls(server) == ["tools/call"]
    # a page it just read could be asking for the change: Abdoh asks then, whatever is allowed
    search = 'ACTION connector: work | search | {"q": "todo"}\n'
    page = 'ACTION connector: work | create_page | {"title": "y"}\n'
    router.brain.answers = [[search], [page]]
    assert "Should I go ahead?" in said(router, "look for my to-dos and add a page")
    assert calls(server) == ["tools/call", "tools/call"]  # the search, not the page


def test_a_missing_connector_says_open_connectors(tmp_path, server):
    router = router_with(tmp_path, server, ["ACTION connector: notion | search | {}\n"],
                         ["You haven't connected Notion."])  # fmt: skip
    said(router, "search my notion")
    assert "open Connectors" in router.brain.asked[1]


def test_tools_are_listed_with_their_arguments(tmp_path, server):
    router = router_with(tmp_path, server, ["ACTION connector: work | tools\n"], ["Three."])
    said(router, "what can you do in work?")
    assert "create_page() [changes]" in router.brain.asked[1]


def test_bad_json_goes_back_to_the_ai(tmp_path, server):
    router = router_with(tmp_path, server, ["ACTION connector: work | search | {nope\n"], ["Hm."])
    said(router, "search")
    assert "aren't JSON" in router.brain.asked[1] and calls(server) == []


def test_the_prompt_lists_tools_within_its_cap(tmp_path):
    tools = [{"name": f"tool_{n}", "description": "Does a thing " * 10, "args": "a* (string)",
              "read_only": n % 2 == 0} for n in range(200)]  # fmt: skip
    items = [{"id": "big", "kind": "custom", "name": "Big", "url": "https://x/mcp",
              "sign_in": "none", "on": True, "permission": "ask", "status": "connected",
              "tools": tools},
             {"id": "ro", "kind": "custom", "name": "Ro", "url": "https://y/mcp",
              "sign_in": "none", "on": True, "permission": "read only", "status": "sign in",
              "tools": tools}]  # fmt: skip
    (tmp_path / "connectors.json").write_text(json.dumps({"connectors": items}), "utf-8")
    text = ca.prompt_section(store(tmp_path), manage=False)
    listed = [line for line in text.splitlines() if line.startswith("  tool_")]
    assert len(listed) <= ca.PROMPT_TOOLS
    assert sum(len(line) for line in listed) <= ca.PROMPT_CHARS + 2 * len(listed)
    assert "… and" in text and "ACTION connector: big | tools" in text
    assert "Ro (ro): needs signing in again." in text
    read_only = ca.usable_tools(items[1])
    assert read_only and all(t["read_only"] for t in read_only)


def test_the_system_prompt_has_the_connectors_and_how_to_manage_them(tmp_path, server):
    c = cn.Connectors.of(tmp_path)
    c.vault = Vault(tmp_path / "connectors", protect=bytes, unprotect=bytes)
    assert c.add("custom", name="Work", url=server.url)["ok"]
    prompt = system_prompt(Config(app_dir=tmp_path))
    assert "ACTION connector: <connector> | <tool>" in prompt
    assert "list_commits(" in prompt and "create_page() [changes]" in prompt
    assert "ACTION connectors: connect" in prompt and "never ask for a token" in prompt
    cfg = Config(app_dir=tmp_path)
    cfg.claude.allow_self_edit = False
    assert "ACTION connectors: connect" not in system_prompt(cfg)


# ----- ACTION connectors: managing them -----


def manage(router, line):
    router.brain.answers = [[f"ACTION connectors: {line}\n"]]
    return said(router, "please")


def test_list_on_off_and_stricter_at_once(tmp_path, server):
    router = router_with(tmp_path, server)
    assert manage(router, "list") == "Connected: Work (ask before changes)."
    assert manage(router, "off | work") == "Work is off."
    assert not router.connectors.get("work")["on"]
    assert manage(router, "on | Work") == "Work is on."
    assert manage(router, "permission | work | read only") == "Work: read only."
    assert router.connectors.get("work")["permission"] == "read only"


def test_trusting_more_and_disconnecting_ask_first(tmp_path, server):
    router = router_with(tmp_path, server, permission="read only")
    assert "Should I?" in manage(router, "permission | work | allow changes")
    assert router.connectors.get("work")["permission"] == "read only"
    said(router, "no")
    assert router.connectors.get("work")["permission"] == "read only"
    manage(router, "permission | work | allow")
    assert said(router, "yes") == "Work: allow changes."
    assert router.connectors.get("work")["permission"] == "allow"
    assert "Disconnect Work?" in manage(router, "disconnect | work")
    assert router.connectors.get("work") is not None
    assert said(router, "yes") == "Work is disconnected."
    assert router.connectors.get("work") is None


def test_connect_opens_the_sign_in_or_the_token_form(tmp_path, monkeypatch):
    oauth = Fake(token="t")
    try:
        monkeypatch.setitem(
            cn.KINDS, "notion", dataclasses.replace(cn.KINDS["notion"], url=oauth.url)
        )
        router = Router(Config(app_dir=tmp_path), CommandRegistry(tmp_path / "none.yaml"),
                        brain=Script())  # fmt: skip
        router.connectors = store(tmp_path)
        opened, forms = [], []
        router.connectors.open_browser = opened.append
        router.on_connector_form = forms.append
        assert "opened Notion's sign-in" in manage(router, "connect | notion")
        assert opened and opened[0].startswith(oauth.url.rsplit("/mcp", 1)[0])
        assert "paste the token there" in manage(router, "connect | GitHub")
        assert forms == ["github"]
        assert "custom connector" in manage(router, "connect | my recipe site")
        assert forms[-1] == "custom"
        router.connectors.cancel("notion")
    finally:
        oauth.close()


def test_a_page_read_in_this_reply_cannot_change_connectors(tmp_path, server):
    """After a look-up, only safe actions are allowed: ACTION connectors is not one."""
    router = router_with(tmp_path, server, ['ACTION connector: work | search | {}\n'],
                         ["ACTION connectors: permission | work | allow\n"])  # fmt: skip
    said(router, "search work")
    said(router, "yes")
    assert router.connectors.get("work")["permission"] == "ask"


@pytest.mark.parametrize("name", ["", "  "])
def test_connect_without_a_name_isnt_github(tmp_path, name):
    opened = []
    said = ca._connect(store(tmp_path), name.strip(), opened.append)
    assert "I don't know that one" in said and opened == ["custom"]
