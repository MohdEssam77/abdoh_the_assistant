"""Regression tests for Abdoh confirmation listening (browser/router OK) and suppressing
redundant phone notifications when the laptop app is open or the user is at the laptop."""

from __future__ import annotations

import time
from types import SimpleNamespace

from abdoh.commands.registry import CommandRegistry
from abdoh.config import Config
from abdoh.daemon import Daemon
from abdoh.events import Bus
from abdoh.router import Router
from abdoh.speech.tts import FakeSpeaker


def _make_daemon(tmp_path) -> tuple[Daemon, list[tuple[str, object]]]:
    cfg = Config(app_dir=tmp_path)
    cfg.claude.backend = "off"
    bus = Bus()
    events: list[tuple[str, object]] = []
    bus.listen(lambda kind, value: events.append((kind, value)))
    router = Router(cfg, CommandRegistry(tmp_path / "none.yaml"))
    daemon = Daemon(
        cfg,
        router,
        FakeSpeaker(),
        None,
        SimpleNamespace(detect=lambda b: False, reset=lambda: None),
        SimpleNamespace(transcribe=lambda audio: ""),
        bus=bus,
    )
    return daemon, events


def test_browser_confirmation_triggers_listening_after_speaking(tmp_path):
    daemon, _ = _make_daemon(tmp_path)
    daemon.mic = SimpleNamespace()  # microphone active
    job = daemon.jobs.add("delete repost on LinkedIn")
    paused = SimpleNamespace(
        summary='click "Delete repost" on Linkedin',
        site=SimpleNamespace(id="li", name="Linkedin"),
        agent=SimpleNamespace(resume=lambda p, ok: {"ok": True, "summary": "Done"}),
        view=lambda: {"summary": 'click "Delete repost" on Linkedin'},
        cancel=lambda: None,
    )
    text = daemon._browser_asks(job, paused)
    assert daemon._waiting_for_ok() is True
    assert not daemon._listen_now.is_set()

    daemon.say_later(text, lambda p=paused: daemon._browser_paused is p, sound="notice")
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline and not daemon._listen_now.is_set():
        time.sleep(0.02)
    daemon.stop_event.set()
    assert daemon._listen_now.is_set()
    assert text in daemon.speaker.said


def test_browser_confirmation_handles_yes_okay_and_no_directly(tmp_path):
    daemon, _ = _make_daemon(tmp_path)
    approved: list[bool] = []
    daemon.approve_browser_action = lambda ok: (approved.append(ok), {"ok": True})[1]

    job = daemon.jobs.add("repost on LinkedIn")
    paused = SimpleNamespace(
        summary='click "Repost instantly" on Linkedin',
        view=lambda: {"summary": "click"},
        cancel=lambda: None,
    )
    daemon._browser_asks(job, paused)
    # "Okay" would otherwise be swallowed by local_skills without approving!
    assert daemon.router.handle("Okay.") == "Approved."
    assert approved == [True]

    # Now test "No" cancels directly
    paused2 = SimpleNamespace(
        summary='click "Delete" on Linkedin',
        view=lambda: {"summary": "click"},
        cancel=lambda: None,
    )
    daemon._browser_asks(job, paused2)
    assert daemon.router.handle("No, cancel") == "Cancelled."
    assert approved == [True, False]


def test_bargein_yes_and_no_are_not_ignored_while_waiting_for_ok(tmp_path, monkeypatch):
    daemon, _ = _make_daemon(tmp_path)
    daemon.voice_watch = SimpleNamespace(
        pre_roll=lambda: b"",
        clean=lambda b, t: b,
        rearm=lambda: None,
        false_alarm=lambda: None,
    )
    daemon._answered = True
    monkeypatch.setattr("abdoh.daemon.record_until_silence", lambda *a, **kw: b"\x00\x01")

    # Without a pending confirmation, "Yes" stays a backchannel and is ignored
    daemon.transcriber = SimpleNamespace(transcribe=lambda audio: "Yes")
    assert daemon._heard_voice(SimpleNamespace(read=lambda: b"")) == ""

    # With a pending browser confirmation, "Yes" and "No" are treated as requests
    daemon._browser_paused = SimpleNamespace(summary="click Delete")
    assert daemon._heard_voice(SimpleNamespace(read=lambda: b"")) == "Yes"

    daemon._you_stopped = False
    daemon.transcriber = SimpleNamespace(transcribe=lambda audio: "No")
    assert daemon._heard_voice(SimpleNamespace(read=lambda: b"")) == "No"


def test_phone_notifications_suppressed_when_laptop_app_is_open_or_active(tmp_path):
    daemon, events = _make_daemon(tmp_path)
    daemon.say_later = lambda text, still=None, sound="": None

    # 1. Laptop task while Abdoh window is open -> NO phone_notify
    daemon._window_open = True
    daemon._presence = SimpleNamespace(away=False)
    job_laptop = daemon.jobs.add("check LinkedIn")
    job_laptop.phone = ""
    daemon._job_done(job_laptop, "Found the post.", False)
    assert not any(k == "phone_notify" for k, _ in events)

    # 2. Laptop task while window is in tray but user is actively at laptop -> NO phone_notify
    daemon._window_open = False
    daemon._presence = SimpleNamespace(away=False)
    daemon._job_done(job_laptop, "Still here.", False)
    assert not any(k == "phone_notify" for k, _ in events)

    # 3. Laptop task while window is closed AND user walked away -> sends phone_notify
    daemon._window_open = False
    daemon._presence = SimpleNamespace(away=True)
    daemon._job_done(job_laptop, "Finished while away.", False)
    assert sum(1 for k, _ in events if k == "phone_notify") == 1

    # 4. Phone-originated task ALWAYS sends phone_notify even if laptop window is open
    events.clear()
    daemon._window_open = True
    daemon._presence = SimpleNamespace(away=False)
    job_phone = daemon.jobs.add("check LinkedIn from phone")
    job_phone.phone = "p1"
    daemon._job_done(job_phone, "Done for phone.", False)
    notifs = [v for k, v in events if k == "phone_notify"]
    assert len(notifs) == 1 and notifs[0]["for"] == "p1"
