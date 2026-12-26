"""The daemon the app really starts with (Daemon.create), with a made-up microphone and voice."""

from __future__ import annotations

import logging

from abdoh import daemon as daemon_module
from abdoh.config import ClaudeConfig, Config


class Voice:
    """Says nothing."""

    def say(self, text):
        pass

    def stop(self):
        pass


class Ears:
    """Hears nothing."""

    def transcribe(self, audio):
        return ""


def test_everything_is_connected_without_an_error(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr("abdoh.audio.wakeword.load_wake_engine", lambda cfg: None)
    monkeypatch.setattr("abdoh.audio.stt.make_transcriber", lambda cfg: Ears())
    monkeypatch.setattr("abdoh.audio.vad.load_vad", lambda: None)
    monkeypatch.setattr("abdoh.computer.AppIndex.load_in_background", lambda self: None)
    left_alone = []
    monkeypatch.setattr("abdoh.audio.ducking.Ducker", lambda leave: left_alone.append(leave))
    monkeypatch.setattr(daemon_module, "make_voice_watch", lambda cfg: None)
    monkeypatch.setattr(daemon_module.Daemon, "load_speech", lambda self: None)
    cfg = Config(app_dir=tmp_path)
    cfg.claude = ClaudeConfig(backend="off")

    with caplog.at_level(logging.WARNING):
        daemon = daemon_module.Daemon.create(cfg, speaker=Voice())

    assert [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR] == []
    assert left_alone == [{"codoh"}]  # Codoh's own voice isn't lowered while it talks
    assert daemon.modes is not None
    assert daemon._foreground_check is not None
