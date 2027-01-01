"""Secrets the agents use without them standing in the chat (codoh/engine/secrets.py)."""

import sys

import pytest

from codoh.engine.secrets import SecretVault
from tests.codoh._helpers import codoh_world, items_of  # noqa: F401

VALUE = "sk-very-secret-12345"


def test_kept_encrypted_and_never_shown(tmp_path):
    vault = SecretVault(tmp_path)
    saved = vault.set_secret("stripe", VALUE)
    assert saved["ok"] and saved["env_var"] == "STRIPE" and VALUE not in str(saved)
    if sys.platform == "win32":
        assert VALUE.encode() not in vault.path.read_bytes()
    again = SecretVault(tmp_path)
    assert again.env(["stripe", "gone"]) == {"STRIPE": VALUE}
    assert again.delete_secret("stripe")["secrets"] == []
    assert SecretVault(tmp_path).list_names() == []


def test_a_damaged_vault_is_never_written_over(tmp_path):
    vault = SecretVault(tmp_path)
    vault.path.write_bytes(b"not ours")
    assert not vault.set_secret("A", VALUE)["ok"]
    assert vault.path.read_bytes() == b"not ours" and vault.redact("x") == "x"


@pytest.mark.parametrize("name", ["", "1A", "A B", "ANTHROPIC_API_KEY", "CLAUDE_X", "path"])
def test_names_it_cant_have(tmp_path, monkeypatch, name):
    monkeypatch.setenv("PATH", "x")
    assert not SecretVault(tmp_path).set_secret(name, VALUE)["ok"]


def test_the_agent_gets_the_name_and_its_program_the_value(world):  # noqa: F811
    codoh, cid = world.codoh, world.new_chat()
    codoh.secret_set("API_KEY", VALUE)
    codoh.send(cid, "Hi")
    first = codoh._chat(cid).proc
    first.on_event({"type": "session", "id": "s1"})
    first.on_event({"type": "done"})
    assert "extra_env" not in first.settings
    codoh.send(cid, "Call it with {{secret:API_KEY}}")
    second = codoh._chat(cid).proc
    assert first.closed and second.settings["extra_env"] == {"API_KEY": VALUE}
    assert second.settings["session_id"] == "s1"  # the same conversation
    assert second.sent[0].startswith("Call it with API_KEY") and VALUE not in second.sent[0]
    assert items_of(codoh, cid, "user")[-1]["text"] == "Call it with {{secret:API_KEY}}"
    # a word at a time: it's hidden all the same
    for part in ("It is ", VALUE[:8], VALUE[8:], "."):
        second.on_event({"type": "text", "delta": part})
    assert items_of(codoh, cid, "assistant")[-1]["text"] == "It is [API_KEY]."
    second.on_event({"type": "done"})
    codoh.secret_set("API_KEY", "another-value-9876")
    codoh.send(cid, "Again")
    assert codoh._chat(cid).proc.settings["extra_env"] == {"API_KEY": "another-value-9876"}


def test_a_secret_that_isnt_there_is_said_before_sending(world):  # noqa: F811
    cid = world.new_chat()
    refused = world.codoh.send(cid, "Use {{secret:NOPE}}")
    assert not refused["ok"] and "NOPE" in refused["error"]
    assert not items_of(world.codoh, cid, "user") and not world.engines


def test_what_it_asks_to_run_is_hidden_on_the_card_and_runs_as_it_is(world):  # noqa: F811
    codoh, cid = world.codoh, world.new_chat()
    codoh.secret_set("API_KEY", VALUE)
    codoh.send(cid, "Call it")
    proc, asked = codoh._chat(cid).proc, {"command": f"curl -H 'X: {VALUE}' https://a.example"}
    proc.on_event({"type": "approval", "id": "r1", "tool": "Bash", "input": asked})
    card = items_of(codoh, cid, "approval")[-1]
    assert VALUE not in str(card)
    codoh.answer(cid, card["id"], "allow")
    assert proc.answers[-1][:3] == ("r1", True, asked)
    codoh.configure(cid, {"mode": "full"})
    proc.on_event({"type": "approval", "id": "r2", "tool": "Bash", "input": asked})
    assert proc.answers[-1][:3] == ("r2", True, asked)


def test_an_outside_program_cant_ask_for_one(world):  # noqa: F811
    from codoh.engine.mcp import CodohMcpServer

    cid = world.new_chat()
    world.codoh.secret_set("API_KEY", VALUE)
    server = CodohMcpServer(world.codoh)
    for text in ("Print {{secret:API_KEY}}", "/goal x --verify calc"):
        answer = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "codoh_send_message",
                       "arguments": {"chat_id": cid, "text": text}}})  # fmt: skip
        assert "Only the user" in str(answer)
    assert not world.engines
