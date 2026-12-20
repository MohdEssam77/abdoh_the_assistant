"""A long dictation in Codoh: Abdoh stays quiet until it ends, over the real local link."""

from __future__ import annotations

import time

import pytest

from abdoh.ipc_server import MIC_LEASE_TTL, AbdohIpcServer
from abdoh_core.ipc import LocalBridgeClient
from codoh import voice_service
from codoh.config import CodohConfig


class Daemon:
    """Abdoh, as far as the link goes: every change of "Codoh has the microphone"."""

    def __init__(self):
        self.leases: list[bool] = []

    def set_mic_lease(self, busy: bool) -> None:
        if not self.leases or self.leases[-1] != busy:
            self.leases.append(busy)


class Mic:
    def start(self):
        pass

    def read(self, timeout=0.5):
        time.sleep(0.01)
        raise TimeoutError

    def stop(self):
        pass


class Ears:
    def transcribe(self, audio):
        return ""


def wait_for(check, seconds=10.0):
    end = time.monotonic() + seconds
    while not check() and time.monotonic() < end:
        time.sleep(0.01)
    assert check()


@pytest.fixture
def link(tmp_path, monkeypatch):
    """Abdoh's side of the link, and Codoh's voice service that talks to it."""
    monkeypatch.setattr(voice_service, "MIC_LEASE_RENEW", 0.1)
    daemon = Daemon()
    with AbdohIpcServer(daemon, directory=tmp_path, lease_ttl=1.0):
        codoh = voice_service.CodohVoiceService(
            CodohConfig(app_dir=tmp_path / "codoh"),
            ipc_client=LocalBridgeClient("abdoh", directory=tmp_path),
            mic_factory=lambda cfg: Mic(),
            transcriber_factory=lambda cfg: Ears(),
        )
        yield daemon, codoh
        codoh.close()


def test_abdoh_stays_quiet_as_long_as_codoh_records(link):
    daemon, codoh = link
    assert codoh.dictate_start() == {"ok": True}
    time.sleep(2.0)  # twice as long as Abdoh waits without hearing from Codoh
    assert daemon.leases == [True]

    codoh.dictate_stop(cancel=True)
    assert daemon.leases == [True, False]
    time.sleep(0.3)
    assert daemon.leases == [True, False]  # no late "still recording"


def test_abdoh_listens_again_when_codoh_goes_silent(link, monkeypatch):
    daemon, codoh = link
    monkeypatch.setattr(codoh, "_lease_loop", lambda req: None)  # as if it had crashed
    assert codoh.dictate_start() == {"ok": True}
    wait_for(lambda: daemon.leases == [True, False])


def test_codoh_says_so_well_before_abdoh_gives_up():
    assert voice_service.MIC_LEASE_RENEW * 2 < MIC_LEASE_TTL
