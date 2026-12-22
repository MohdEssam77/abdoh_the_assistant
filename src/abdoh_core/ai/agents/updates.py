"""Keeping the coding agents new: a new model shows in Codoh's pickers only once the agent's
program knows it (the owner, 2026-12-21: a new Opus was out, and Codoh's Claude Code didn't list
it yet).

- **Claude Code**: its own updater, `claude update`. A copy inside an editor's extension is
  left alone: the editor keeps that one new.
- **Antigravity**: its own updater, `agy update`.
- **Codex**: Codoh's own download (codex_setup) fetches the newest release next to the one in
  use. A Codex you installed yourself is left to you.

Checked a minute after Codoh starts and then every 6 hours, but not while one of that agent's
chats is working: then again 15 minutes later. After an update, the agent is asked for its
models again.
"""

import logging
import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from abdoh_core.proc import NO_WINDOW, child_env

log = logging.getLogger(__name__)

FIRST_SECONDS = 60.0  # after Codoh starts: not in the way of its own start
EVERY_SECONDS = 6 * 3600.0
BUSY_SECONDS = 15 * 60.0  # an agent at work is asked again this much later
# An updater taking longer than this is given up on. Claude Code's is a ~330 MB download: on the
# owner's line (2026-12-22) it took 9 minutes 50 seconds, just inside the first 10-minute limit.
UPDATE_SECONDS = 30 * 60.0


def in_editor(exe: Path) -> bool:
    """Claude Code's copy inside VS Code's (or another editor's) extension."""
    return any(part.lower().startswith("anthropic.claude-code-") for part in Path(exe).parts)


def version(exe: Path, run=subprocess.run, env: dict | None = None) -> str:
    """'2.1.353', or "" when it doesn't say."""
    from abdoh_core.ai.agents.codex import version_of

    try:
        done = run([str(exe), "--version"], capture_output=True, text=True, timeout=30,
                   stdin=subprocess.DEVNULL, creationflags=NO_WINDOW,
                   env=env or child_env())  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return ""
    number = version_of(done.stdout or done.stderr)
    return ".".join(map(str, number)) if number else ""


def self_update(exe: Path, name: str, run=subprocess.run, env: dict | None = None) -> bool:
    """Run the program's own `update`. True when its version changed."""
    before = version(exe, run, env)
    try:
        done = run([str(exe), "update"], capture_output=True, text=True, timeout=UPDATE_SECONDS,
                   stdin=subprocess.DEVNULL, creationflags=NO_WINDOW,
                   env=env or child_env())  # fmt: skip
    except (OSError, subprocess.SubprocessError) as e:
        log.info("Codoh: couldn't update %s: %s", name, e)
        return False
    after = version(exe, run, env)
    if before and after and after != before:
        log.info("Codoh: %s updated from %s to %s", name, before, after)
        return True
    if done.returncode:
        said = " ".join(((done.stderr or "") + " " + (done.stdout or "")).split())[-300:]
        log.info("Codoh: %s's update didn't work: %s", name, said or done.returncode)
    else:
        log.debug("Codoh: %s is up to date (%s)", name, after or before)
    return False


@dataclass
class Agent:
    """One agent to keep new: `update()` is True when a new version came; `busy()` is True
    while one of its chats is working; `after()` runs after an update (ask its models again)."""

    name: str
    update: Callable[[], bool]
    busy: Callable[[], bool] = lambda: False
    after: Callable[[], None] = lambda: None


class Updates:
    """Checks each agent now and then, in a thread of its own (`start`)."""

    def __init__(
        self,
        agents: list[Agent],
        *,
        enabled: Callable[[], bool] = lambda: True,
        first: float = FIRST_SECONDS,
        every: float = EVERY_SECONDS,
        busy_wait: float = BUSY_SECONDS,
    ):
        self.agents = agents
        self.enabled = enabled
        self.first, self.every, self.busy_wait = first, every, busy_wait
        self._due = {agent.name: 0.0 for agent in agents}  # seconds from the round's start

    def check(self) -> float:
        """One round: each agent that's due and free is updated. Seconds until the next."""
        waits = []
        for agent in self.agents:
            if self._due[agent.name] > 0:
                waits.append(self._due[agent.name])
                continue
            try:
                if agent.busy():
                    self._due[agent.name] = self.busy_wait
                elif self.enabled() and agent.update():
                    self._due[agent.name] = self.every
                    agent.after()
                else:
                    self._due[agent.name] = self.every
            except Exception:
                log.debug("Codoh: couldn't update %s", agent.name, exc_info=True)
                self._due[agent.name] = self.every
            waits.append(self._due[agent.name])
        return min(waits) if waits else self.every

    def _pass(self, seconds: float) -> None:
        for name in self._due:
            self._due[name] = max(0.0, self._due[name] - seconds)

    def start(self, stop: threading.Event) -> threading.Thread:
        def loop() -> None:
            wait = self.first
            while not stop.wait(wait):
                wait = self.check()
                self._pass(wait)

        thread = threading.Thread(target=loop, name="codoh-updates", daemon=True)
        thread.start()
        return thread
