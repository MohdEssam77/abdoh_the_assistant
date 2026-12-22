"""What Codoh does while nobody uses it: the tray's look each second, and the tidying."""

import threading
import time

from codoh.engine import manager as engine
from tests.codoh._helpers import codoh_world  # noqa: F401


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
