"""What Codoh does while nobody uses it: the tray's look each second, and the tidying."""

import threading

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
