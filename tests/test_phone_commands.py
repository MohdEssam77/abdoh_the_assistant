"""Your commands with one tap on the phone (ABDOH_EPIC_12.md story 162): the list as the
Commands page has it, and a tap running the command exactly as its phrase said from the phone
(its steps reported, its timer ringing on that phone, allow_run respected)."""

from test_computer import FakeTimer
from test_daemon import make_daemon
from test_phone import Recorder, call, make_app, make_hub, paired

from abdoh.commands.registry import CommandRegistry
from abdoh.computer import Computer, Timers
from abdoh.config import Config
from abdoh.events import Bus
from abdoh.router import Router

COMMANDS = """
- name: Tea timer
  triggers: ["tea timer", "time my tea"]
  actions:
    - timer: 4 minutes
    - say: "Tea in four minutes."
- name: Search YouTube
  triggers: ["search youtube for {query}"]
  actions:
    - open_url: "https://www.youtube.com/results?search_query={query}"
- name: Clean up
  triggers: ["clean up my downloads"]
  actions:
    - run: "cleanmgr"
"""


def registry(tmp_path):
    path = tmp_path / "commands.yaml"
    path.write_text(COMMANDS, encoding="utf-8")
    return CommandRegistry(path)


def test_the_list_as_the_commands_page_has_it(tmp_path):
    commands = registry(tmp_path)
    _, hub = make_hub(commands=lambda: commands.commands)
    assert hub.commands() == {"ok": True, "commands": [
        {"name": "Tea timer", "phrase": "tea timer", "icon": "timer", "slots": []},
        {"name": "Search YouTube", "phrase": "search youtube for {query}", "icon": "open_url",
         "slots": ["query"]},
        {"name": "Clean up", "phrase": "clean up my downloads", "icon": "run", "slots": []},
    ]}  # fmt: skip


def test_no_commands():
    _, hub = make_hub()
    assert hub.commands() == {"ok": True, "commands": []}
    _, broken = make_hub(commands=lambda: 1 / 0)
    assert broken.commands()["commands"] == []


def test_the_list_through_the_page(tmp_path):
    commands = registry(tmp_path)
    bus, hub, phones, app = make_app(tmp_path, commands=lambda: commands.commands)
    key = paired(app, phones)
    response, data = call(app, "GET", "/api/commands", key)
    assert response.status == 200 and [c["name"] for c in data["commands"]][0] == "Tea timer"
    assert call(app, "GET", "/api/commands")[0].status == 401


def phone_daemon(tmp_path, allow_run=False):
    FakeTimer.started = []
    bus = Bus(ui_attached=False)
    cfg = Config(app_dir=tmp_path, allow_run=allow_run)
    router = Router(cfg, registry(tmp_path))
    daemon = make_daemon(router, bus=bus, cfg=cfg)
    router.computer = Computer(timers=Timers(announce=daemon.announce, start_timer=FakeTimer,
                                             phone_now=daemon.phone_now))  # fmt: skip
    return daemon, Recorder(bus)


def test_a_tap_runs_it_as_if_its_phrase_was_said_from_the_phone(tmp_path):
    daemon, seen = phone_daemon(tmp_path)
    _, hub = make_hub()
    hub.bus = daemon.bus
    hub.ask("tea timer", phone="p1")  # what the page sends for the tap
    daemon.handle_request(*daemon.bus.next_request(timeout=1))
    assert seen.of("phone_step") == ["Timer set: 4 minutes"]  # its steps, live on the phone
    assert seen.of("phone_say") == ["Okay, 4 minute timer starting now. Tea in four minutes."]
    assert "You (phone): tea timer" in seen.of("history")
    assert daemon.speaker.said == []  # nothing out loud on the laptop
    (timer,) = FakeTimer.started
    assert timer.args[2] == "p1"  # its timer rings on that phone (story 159)


def test_a_command_with_a_blank(tmp_path):
    daemon, seen = phone_daemon(tmp_path)
    opened = []
    daemon.router.computer.open_url = opened.append
    daemon.handle_request("phone", {"text": "search youtube for lo-fi beats", "phone": "p1"})
    assert opened == ["https://www.youtube.com/results?search_query=lo+fi+beats"]


def test_running_programs_still_needs_the_permission(tmp_path):
    daemon, seen = phone_daemon(tmp_path, allow_run=False)
    daemon.handle_request("phone", {"text": "clean up my downloads", "phone": "p1"})
    assert any("Running programs is turned off" in s for s in seen.of("phone_say"))


def test_the_daemon_lists_the_commands_file_as_it_is_now(tmp_path):
    daemon, _ = phone_daemon(tmp_path)
    assert [c.name for c in daemon._commands()] == ["Tea timer", "Search YouTube", "Clean up"]
    path = tmp_path / "commands.yaml"
    path.write_text('- name: Hi\n  triggers: ["hi"]\n  actions:\n    - say: "Hello."\n')
    import os

    os.utime(path, (1, 1))  # a different time: it's read again
    assert [c.name for c in daemon._commands()] == ["Hi"]
