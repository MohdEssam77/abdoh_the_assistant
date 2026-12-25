"""What Codoh does while nobody uses it: the tray's look each second, and the tidying."""

import threading
import time

import pytest

from codoh.engine import manager as engine
from codoh.ui.app import manager_tray_status
from tests.codoh._helpers import codoh_world  # noqa: F401


def test_the_tray_shows_who_works_and_waits_without_the_disk(world, monkeypatch):
    codoh = world.codoh
    first, second = world.new_chat(), world.new_chat()
    monkeypatch.setattr(codoh.store, "chats", lambda: pytest.fail("read the chat list"))
    monkeypatch.setattr(codoh, "claude_exe", lambda: pytest.fail("looked for Claude Code"))
    assert manager_tray_status(codoh) == ("idle", "")
    codoh._chat(first).running = True
    assert manager_tray_status(codoh) == ("working", "1 chat working…")
    codoh._chat(second).running = True
    assert manager_tray_status(codoh) == ("working", "2 chats working…")
    codoh._chat(second).status = "Waiting for you"
    assert codoh.activity() == (2, 1)
    assert manager_tray_status(codoh) == ("waiting", "1 waiting for your input")


def test_agents_nobody_uses_are_closed_with_the_window_closed(world, monkeypatch):
    codoh = world.codoh
    cid = world.new_chat()
    codoh.send(cid, "say hi")
    agent = world.engines[-1]
    asked = []
    monkeypatch.setattr(codoh, "_keep_usage", lambda ready: asked.append(sorted(ready)))
    monkeypatch.setattr(codoh, "prune_checkpoints", lambda: 1 / 0)  # it fails: the rest go on
    agent.last_used = time.monotonic() - engine.IDLE_SECONDS - 1
    stop = threading.Event()
    thread = codoh.keep_tidy(stop, every=0.01)
    deadline = time.monotonic() + 5
    while len(asked) < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert len(asked) >= 2 and not agent.closed  # it works: never closed
    agent.on_event({"type": "done"})
    while not agent.closed and time.monotonic() < deadline:
        time.sleep(0.01)
    stop.set()
    thread.join(5)
    assert agent.closed and not thread.is_alive()


def test_claude_code_is_looked_for_once_while_its_there(world, monkeypatch):
    codoh, looked = world.codoh, []
    exe = world.tmp_path / "claude.exe"
    exe.write_bytes(b"")
    monkeypatch.setattr(codoh, "_find_code", lambda path="": looked.append(path) or exe)
    for _ in range(5):
        assert codoh.state()["accounts"]["claude"]["ready"]
    assert looked == [""]
    world.cfg.code_path = str(exe)  # another one in the settings: looked for at once
    assert codoh.claude_exe() == exe and looked == ["", str(exe)]
    exe.unlink()  # gone (uninstalled): looked for again, not trusted
    monkeypatch.setattr(codoh, "_find_code", lambda path="": None)
    assert codoh.claude_exe() is None and not codoh.accounts()["claude"]["ready"]
    exe.write_bytes(b"")  # installed: seen at the next look
    monkeypatch.setattr(codoh, "_find_code", lambda path="": exe)
    assert codoh.accounts()["claude"]["ready"]


def test_a_claude_code_without_models_isnt_started_again_and_again(world, monkeypatch):
    codoh, tries = world.codoh, []
    monkeypatch.setattr(codoh, "_probe", lambda exe, folder: tries.append(exe))
    codoh.claude_models = []
    now = [1000.0]
    monkeypatch.setattr(engine.time, "monotonic", lambda: now[0])

    def ask(refresh=False):
        codoh.models(refresh)
        for thread in threading.enumerate():
            if thread.name == "codoh-models":
                thread.join(5)

    for _ in range(4):
        ask()
    assert len(tries) == 1  # one try, not one per message
    now[0] += engine.PROBE_PAUSE_SECONDS
    ask()
    assert len(tries) == 2  # and again later: signed in meanwhile
    ask(refresh=True)
    assert len(tries) == 3  # the user asks: at once


def test_an_idle_agent_isnt_closed_while_a_message_starts_it(world):
    codoh = world.codoh
    cid = world.new_chat()
    codoh.send(cid, "say hi")
    agent, chat = world.engines[-1], codoh._chat(cid)
    agent.on_event({"type": "done"})
    agent.last_used = time.monotonic() - engine.IDLE_SECONDS - 1
    with chat.lock:  # a message on its way holds it (send() does)
        looking = threading.Thread(target=codoh._close_idle)
        looking.start()
        looking.join(5)
        assert not looking.is_alive() and not agent.closed
    codoh._close_idle()
    assert agent.closed


def test_a_chat_that_works_on_by_itself_isnt_closed(world):
    codoh = world.codoh
    cid = world.new_chat()
    codoh.send(cid, "start the build")
    agent, chat = world.engines[-1], codoh._chat(cid)
    agent.on_event({"type": "done"})
    agent.last_used = time.monotonic() - engine.IDLE_SECONDS - 1
    left = [True]
    agent.in_use = lambda: left[0]  # the build runs in the background
    codoh._close_idle()
    assert not agent.closed and not chat.running
    left[0] = False
    agent.on_event({"type": "working"})  # it ended, and the agent goes on
    codoh._close_idle()
    assert not agent.closed and chat.running and chat.status == "Working"
    agent.on_event({"type": "done"})
    codoh._close_idle()
    assert agent.closed and not chat.running
