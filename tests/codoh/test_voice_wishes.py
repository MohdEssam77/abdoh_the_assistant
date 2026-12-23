"""What you say to Codoh, on a call or through Abdoh, and what changes (codoh/engine/voice.py)."""

import pytest

from codoh.engine import voice
from tests.codoh._helpers import codoh_world  # noqa: F401  (the "world" fixture)


@pytest.fixture
def chat(world):
    """A chat with Claude Code, in full access with medium effort, and ChatGPT and Gemini there."""
    world.chatgpt = world.gemini = True
    world.codex_models = [
        {"id": "gpt-5.6-luna", "name": "GPT-5.6 Luna"},
        {"id": "gpt-5.6-astra", "name": "GPT-5.6 Astra"},
        {"id": "gpt-6.2-codex", "name": "GPT-6.2 Codex"},
    ]
    cid = world.new_chat()
    world.codoh.configure(cid, {"model": "claude:sonnet", "mode": "full", "effort": "medium"})
    return world.codoh._chat(cid)


def settings(chat):
    return tuple(chat.data.get(k) for k in ("account", "model", "mode", "effort", "where"))


@pytest.mark.parametrize(
    ("words", "changed"),
    [
        ("opus", {"model": "opus"}),
        ("switch it to GPT 5.6 Luna, please", {"account": "chatgpt", "model": "gpt-5.6-luna"}),
        ("astra", {"account": "chatgpt", "model": "gpt-5.6-astra"}),
        ("gpt-6.2-codex", {"account": "chatgpt", "model": "gpt-6.2-codex"}),
        ("gemini 4 neon", {"account": "gemini", "model": "gemini-4-neon-high"}),
        ("ChatGPT", {"account": "chatgpt", "model": ""}),
        ("default effort", {"effort": ""}),
        ("effort back to normal", {"effort": ""}),
        ("extra high effort", {"effort": "xhigh"}),
        ("maximum effort", {"effort": "max"}),
        ("ask first", {"mode": "ask"}),
        ("plan only, low effort", {"mode": "plan", "effort": "low"}),
        ("opus in the cloud, high", {"model": "opus", "where": "cloud", "effort": "high"}),
    ],
)
def test_what_you_say_changes_that_and_nothing_else(world, chat, words, changed):
    before = {k: chat.data.get(k) for k in ("account", "model", "mode", "effort", "where")}
    assert voice.act(world.codoh, f"set | {words}").said == ""
    now = {k: chat.data.get(k) for k in before}
    assert now == {**before, **changed}


def test_a_name_that_fits_two_models_is_asked_about(world, chat):
    before = settings(chat)
    said = voice.act(world.codoh, "set | gpt 5.6").said
    assert said == "Which one: GPT-5.6 Luna or GPT-5.6 Astra?" and settings(chat) == before
    assert "no model" in voice.act(world.codoh, "set | faster").said and settings(chat) == before
