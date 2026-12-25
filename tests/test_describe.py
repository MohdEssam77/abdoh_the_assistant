"""Commands and modes described in your own words, "Ask Abdoh", and an action Abdoh doesn't know
(ABDOH_EPIC_27.md, story 359)."""

import json

import pytest
from test_router import FakeAct, FakeBrain, text_of

from abdoh.commands import describe
from abdoh.commands.learn import append_command
from abdoh.commands.registry import ACTION_TYPES, CommandRegistry, CommandsFileError, parse_commands
from abdoh.commands.store import CommandsStore
from abdoh.config import Config
from abdoh.modes.model import ModesFileError, parse_mode
from abdoh.router import Router

DRAFT = {"name": "Work time", "triggers": ["work time"], "actions": [
    {"type": "open_app", "value": "Slack"}, {"type": "teleport", "value": "office"},
    {"type": "volume", "value": 30}, {"type": "volume", "value": "loud"},
    {"type": "ask", "value": "What's on today?"}, {"type": "say", "value": "Hi"}]}  # fmt: skip


def test_every_action_has_an_example_and_the_ai_gets_what_you_have():
    assert set(describe.EXAMPLES) == set(ACTION_TYPES)
    asked = []

    def ask(prompt, seconds):
        asked.append(prompt)
        return f"Here it is:\n```json\n{json.dumps(DRAFT)}\n```"

    has = {"lamps": ["Desk lamp"], "modes": []}
    got = describe.describe("command", "when I say work time...", ask, has)
    assert "- lamps: Desk lamp" in asked[0] and "- modes:" not in asked[0]
    assert "- run:" not in asked[0] and "when I say work time..." in asked[0]
    assert got["form"] == {"name": "Work time", "triggers": ["work time"], "actions": [
        {"type": "open_app", "value": "Slack"}, {"type": "volume", "value": "30"},
        {"type": "ask", "value": "What's on today?"}]}  # fmt: skip
    assert [one.split(" (")[0] for one in got["left"]] == [
        "teleport office",
        "volume loud",
        "say Hi",
    ]
    describe.describe("command", "louder", ask, has, got["form"], run=True)
    assert "exists already" in asked[1] and "- run:" in asked[1]


def test_a_mode_keeps_what_passes():
    draft = {"name": "Cinema mode", "icon": "tv", "settings": {"volume": 40, "warp": 9,
             "dark_mode": True, "brightness": 900}, "schedule": ["daily 21:00", "sometimes"],
             "actions": [{"type": "open_app", "value": "Netflix"}, {"type": "ask", "value": "?"}],
             "phrases": "film night"}  # fmt: skip
    got = describe.describe("mode", "a film", lambda *_: json.dumps(draft), {})
    form = got["form"]
    assert form["name"] == "Cinema" and form["icon"] == "sparkles"
    assert form["settings"] == {"volume": 40, "dark_mode": True}
    assert form["phrases"] == ["film night"] and form["schedule"] == ["daily 21:00"]
    assert form["actions"] == [{"type": "open_app", "value": "Netflix"}] and len(got["left"]) == 4


@pytest.mark.parametrize(
    "answer", ["", "I can't.", "{broken", "[]", '{"name": "X", "actions": []}']
)
def test_nothing_usable_is_said(answer):
    assert not describe.describe("command", "x", lambda *_: answer, {})["ok"]
    assert not describe.describe("mode", "x", lambda *_: answer, {})["ok"]
    assert not describe.describe("mode", " ", lambda *_: 1 / 0, {})["ok"]


# ----- an action this Abdoh doesn't know -----

FILE = """\
- name: Greet
  triggers: ["hello"]
  actions:
    - say: "Hi!"
- name: Newer
  triggers: ["newer"]
  actions:
    - say: "First"
    - hologram: {size: 3}
- name: Bye
  triggers: ["bye"]
  actions:
    - say: "Bye!"
"""


def test_an_unknown_action_leaves_out_only_its_command_and_stays_in_the_file(tmp_path):
    path = tmp_path / "commands.yaml"
    path.write_text(FILE, encoding="utf-8")
    registry, store = CommandRegistry(path), CommandsStore(path)
    assert [c.name for c in registry.commands] == ["Greet", "Bye"] and registry.error is None
    assert store.left_out() == ["Newer"]
    gone, at = store.delete("Greet")
    store.save({"name": "Third", "triggers": ["x"], "actions": [{"type": "say", "value": "y"}]})
    assert "hologram" in path.read_text(encoding="utf-8") and store.left_out() == ["Newer"]
    store.restore(gone, at)
    assert [c["name"] for c in store.load()] == ["Greet", "Bye", "Third"]
    with pytest.raises(CommandsFileError):  # its name is taken
        store.save({"name": "newer", "triggers": ["x"], "actions": [{"type": "say", "value": "y"}]})
    append_command(path, "again", [("say", "z")], "remember that", set())
    store.put_all([{"name": "Only", "triggers": ["o"], "actions": [{"say": "o"}]}])
    assert [c["name"] for c in store.load()] == ["Only"] and store.left_out() == ["Newer"]


# ----- Ask Abdoh -----


def asking(tmp_path, brain, actions):
    (tmp_path / "commands.yaml").write_text(
        json.dumps([{"name": "Morning", "triggers": ["good morning {who}"], "actions": actions}]),
        encoding="utf-8",
    )
    cfg = Config(app_dir=tmp_path)
    return Router(cfg, CommandRegistry(cfg.commands_path), brain=brain, act=FakeAct())


def test_a_command_ends_with_abdohs_answer(tmp_path):
    brain = FakeBrain(["You have ", "one meeting."])
    router = asking(tmp_path, brain, [{"say": "Hi {who}!"}, {"ask": "What's on for {who}?"}])
    assert text_of(router.handle("good morning Sam")).split() == (
        "Hi sam! You have one meeting.".split())  # fmt: skip
    assert "What's on for sam?" in brain.asked[-1][0]


def test_asking_is_the_last_thing_and_only_for_commands():
    def item(*actions):
        return [{"name": "X", "triggers": ["x"], "actions": list(actions)}]

    assert parse_commands(item({"say": "a"}, {"ask": "b"}))
    with pytest.raises(CommandsFileError, match="last thing"):
        parse_commands(item({"ask": "b"}, {"say": "a"}))
    with pytest.raises(ModesFileError, match="only a command"):
        parse_mode({"name": "X", "actions": [{"ask": "b"}]})
