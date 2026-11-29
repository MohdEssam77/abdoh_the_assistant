"""Lamps on the phone (ABDOH_EPIC_12.md story 161): the list as the Lamps page reads it, a
change reaching the lamp, and a lamp that doesn't answer. The lamps are a fake WiZ network."""

import json

import pytest
from test_lights import Network, lamps_on
from test_phone import call, make_app, make_hub, paired

from abdoh.phone.hub import PhoneError, lamp_setting

DESK, CEILING, HALL = "a8bb50000001", "a8bb50000002", "a8bb50000003"


def home(tmp_path, silent=()):
    network = Network({DESK: "192.168.1.20", CEILING: "192.168.1.21", HALL: "192.168.1.22"},
                      silent=silent, modules={CEILING: "ESP01_SHTW1C_31"})  # fmt: skip
    (tmp_path / "lamps.json").write_text(json.dumps([
        {"name": "Desk lamp", "mac": DESK, "ip": "192.168.1.20", "kind": "colour"},
        {"name": "Ceiling light", "mac": CEILING, "ip": "192.168.1.21", "kind": "white"},
        {"name": "Hall lamp", "mac": HALL, "ip": "192.168.1.22", "kind": "colour"}]))  # fmt: skip
    return network, lamps_on(tmp_path, network)


def test_the_lamps_as_the_lamps_page_reads_them(tmp_path):
    network, lamps = home(tmp_path, silent=("192.168.1.22",))
    network.state[CEILING] = {"state": False}
    _, hub = make_hub(lamps=lambda: lamps)
    data = hub.lamps()
    by_name = {lamp["name"]: lamp for lamp in data["lamps"]}
    assert by_name["Desk lamp"] == {"id": DESK, "name": "Desk lamp", "kind": "colour",
                                    "answers": True, "how": "neutral white 80%", "on": True,
                                    "level": 80}  # fmt: skip
    assert by_name["Ceiling light"]["on"] is False
    assert by_name["Hall lamp"]["answers"] is False  # switched off at the wall
    assert ["red", "#ff0000"] in data["options"]["colours"]
    assert {"name": "Ocean", "kinds": ["colour"]} in data["options"]["scenes"]
    assert [w for w, _ in data["options"]["whites"]] == ["candle", "warm", "neutral", "cool"]


@pytest.mark.parametrize(
    "change, params",
    [
        ({"on": False}, {"state": False}),
        ({"on": True}, {"state": True}),
        ({"brightness": 35}, {"dimming": 35, "state": True}),
        ({"scene": "Fireplace"}, {"sceneId": 5, "speed": 100, "state": True}),
        ({"color": "red"}, {"r": 255, "g": 0, "b": 0, "state": True}),
        ({"color": "warm"}, {"temp": 2700, "state": True}),
    ],
)
def test_a_change_reaches_the_lamp(tmp_path, change, params):
    network, lamps = home(tmp_path)
    _, hub = make_hub(lamps=lambda: lamps)
    hub.set_lamp({"id": DESK, **change})
    assert network.told[-1] == ("192.168.1.20", "setPilot", params)


def test_all_lamps_each_as_far_as_it_can(tmp_path):
    network, lamps = home(tmp_path)
    _, hub = make_hub(lamps=lambda: lamps)
    hub.set_lamp({"id": "all", "color": "red"})  # the white-only ceiling light: its nearest white
    told = {ip: params for ip, method, params in network.told if method == "setPilot"}
    assert told["192.168.1.20"]["r"] == 255 and "temp" in told["192.168.1.21"]


def test_a_lamp_that_doesnt_answer_says_so(tmp_path):
    network, lamps = home(tmp_path, silent=("192.168.1.22",))
    _, hub = make_hub(lamps=lambda: lamps)
    with pytest.raises(PhoneError, match="Hall lamp didn't answer"):
        hub.set_lamp({"id": HALL, "on": True})
    with pytest.raises(PhoneError, match="isn't there"):
        hub.set_lamp({"id": "gone", "on": True})


def test_only_what_a_lamp_can_do():
    for bad in ({}, {"brightness": 0}, {"brightness": 101}, {"brightness": True},
                {"brightness": "50"}, {"scene": "disco inferno"}, {"color": "ultraviolet"},
                {"on": "yes"}):  # fmt: skip
        with pytest.raises(PhoneError):
            lamp_setting(bad)
    assert lamp_setting({"brightness": 42.4}) == "42%"
    assert lamp_setting({"scene": "TV time"}) == "scene tv time"


def test_no_lamps_no_lamps_control():
    _, hub = make_hub()
    assert hub.lamps() == {"ok": True, "lamps": [], "options": {}}
    with pytest.raises(PhoneError, match="doesn't know any lamps"):
        hub.set_lamp({"id": "all", "on": True})


def test_lamps_through_the_page(tmp_path):
    network, lamps = home(tmp_path)
    bus, hub, phones, app = make_app(tmp_path, lamps=lambda: lamps)
    key = paired(app, phones)
    response, data = call(app, "GET", "/api/lamps", key)
    assert response.status == 200 and len(data["lamps"]) == 3
    response, data = call(app, "POST", "/api/lamp", key, {"id": DESK, "brightness": 20})
    assert response.status == 200 and network.told[-1][2] == {"dimming": 20, "state": True}
    response, data = call(app, "POST", "/api/lamp", key, {"id": DESK, "scene": "nope"})
    assert response.status == 400 and data["error"] == "The lamps don't have that scene."
    assert call(app, "GET", "/api/lamps")[0].status == 401
    assert call(app, "POST", "/api/lamp", None, {"id": DESK, "on": True})[0].status == 401


def test_the_daemon_gives_the_phone_its_lamps(tmp_path):
    from test_daemon import StubRouter, make_daemon

    from abdoh.computer import Computer

    daemon = make_daemon(StubRouter([]))
    assert daemon._lamps() is None  # no computer, no lamps
    daemon.router.computer = Computer()
    network, lamps = home(tmp_path)
    daemon.router.computer.lamps = lamps
    assert daemon._lamps() is lamps
    (tmp_path / "lamps.json").write_text("[]")
    assert daemon._lamps() is None  # none found yet: the controls don't show Lamps


@pytest.mark.skipif(__import__("shutil").which("node") is None, reason="Node.js isn't installed")
def test_the_page_shows_all_lamps_and_colours_as_they_are():
    """phone.js (after the owner's tries): "All lamps" is on only when every lamp is, and a lamp
    set to a colour by name shows that colour at once (it showed the old one)."""
    import re
    import subprocess
    from pathlib import Path

    web = Path(__file__).resolve().parents[1] / "src" / "abdoh" / "phone" / "web"
    source = (web / "phone.js").read_text(encoding="utf-8")
    parts = [re.search(r"const WHITE_DOTS = .*?;\n", source).group(0)] + [
        re.search(rf"function {name}\(.*?\n}}\n", source, re.S).group(0)
        for name in ("allLamps", "lampColour")
    ]
    script = (
        "\n".join(parts)
        + """
const lamps = { list: [{ on: true, level: 60, answers: true },
  { on: false, level: 100, answers: true }, { on: false, answers: false }],
  options: { colours: [["red", "#ff0000"], ["sky blue", "#4fc3f7"]] } };
const one = allLamps(lamps.list.slice(0, 2));
lamps.list[1].on = true;
const both = allLamps(lamps.list.slice(0, 2));
console.log(JSON.stringify({ one: [one.on, one.lit, one.about], both: [both.on, both.about],
  colours: ["red", "sky blue 40%", "#00ff00 20%", "warm white 60%", "cool white",
    "scene ocean 50%"].map(lampColour) }));
"""
    )
    done = subprocess.run(["node", "-e", script], capture_output=True, encoding="utf-8",
                          timeout=60)  # fmt: skip
    assert done.returncode == 0, done.stderr
    got = json.loads(done.stdout)
    assert got["one"] == [False, True, "1 of 2 on · 1 not answering"]  # not "on" for one lamp
    assert got["both"] == [True, "All on · 1 not answering"]
    assert got["colours"] == ["#ff0000", "#4fc3f7", "#00ff00", "#ffd27a", "#e6eeff", "#ffd27a"]
