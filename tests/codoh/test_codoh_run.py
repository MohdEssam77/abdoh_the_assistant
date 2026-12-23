"""Codoh starts: `codoh run` with its real manager and voice, without a window or a network."""

from __future__ import annotations

import pytest

from codoh import cli
from codoh.config import CodohConfig


class Phone:
    def __init__(self, cfg, manager, voice):
        self.manager = manager
        self.hub = self
        self.told: list = []
        self.running = False

    def notify(self, chat, text, away=False):
        self.told.append((chat, text, away))

    def start(self):
        self.running = True

    def stop(self):
        self.running = False


class Link:
    """The link to Abdoh: once it's up, look around, then quit."""

    def __init__(self, cfg, manager, bus, check):
        self.manager, self.bus, self.check = manager, bus, check
        self.stopped = False

    def start(self):
        self.check(self.manager)
        self.bus.emit("quit")

    def stop(self):
        self.stopped = True


@pytest.fixture
def quiet(monkeypatch):
    """What it says goes to a list, and there's no old Abdoh to copy chats from."""
    said: list = []
    monkeypatch.setattr(
        cli.CodohVoiceService,
        "speak_notice",
        lambda self, text, still=None, chat="": said.append(text),
    )
    monkeypatch.setattr(cli, "migrate_from_abdoh", lambda app_dir: {"migrated": False})
    return said


def test_codoh_starts_with_a_damaged_settings_file_and_says_so(tmp_path, quiet, monkeypatch):
    """Nothing at all happened when you opened it: the error came before anything could be shown."""
    home = tmp_path / "app"
    home.mkdir()
    (home / "config.yaml").write_bytes(b"\0" * 60)
    monkeypatch.setattr(cli, "setup_logging", lambda *args, **kw: None)  # not the real log
    monkeypatch.setattr(cli, "LOCK_DIR", tmp_path / "state")
    monkeypatch.setattr(cli, "_default_phone_server", lambda *args: None)
    monkeypatch.setattr(cli, "_default_ipc_server", lambda *args: Link(*args, lambda manager: None))
    assert cli.main(["--app-dir", str(home), "run", "--headless"]) == 0
    assert quiet == [cli.SETTINGS_RENEWED]
    (kept,) = home.glob("config.yaml.damaged-*")
    assert kept.read_bytes() == b"\0" * 60 and not (home / "config.yaml").exists()


def test_codoh_starts_tells_and_stops(tmp_path, quiet):
    cfg = CodohConfig(app_dir=tmp_path / "app", phone=True)
    made: dict = {}

    def check(manager):
        assert manager.window_open() is False and manager.window_focused() is False  # headless
        manager._tell("Codoh is done: Fixed add.")
        assert made["phone"].running
        manager.on_phone_notice("c1", "Codoh needs you", True)

    def phone(*args):
        made["phone"] = Phone(*args)
        return made["phone"]

    def link(*args):
        made["link"] = Link(*args, check)
        return made["link"]

    code = cli.run_codoh(
        cfg, headless=True, state_dir=tmp_path / "state", phone_factory=phone, ipc_factory=link
    )
    assert code == 0
    assert quiet == ["Codoh is done: Fixed add."]
    assert made["phone"].told == [("c1", "Codoh needs you", True)]
    assert made["link"].stopped and not made["phone"].running  # nothing is left running
