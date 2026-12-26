"""The Undo button after deleting on Abdoh's pages: the files are as they were."""

from datetime import date

import pytest

from abdoh import day_chat
from abdoh.config import Config
from abdoh.conversations import DIARY, FOLDER, Conversations, Summary
from abdoh.events import Bus
from abdoh.ui.api import AppApi, UiState

COMMANDS = """# my own notes
- name: News
  triggers: [news]
  actions: [{say: Hello}]
- name: Music
  triggers: ["some music"]
  actions:
    - media: play_pause
"""
MODES = "- {name: Movie, settings: {volume: 60}}\n- {name: Work, settings: {volume: 20}}\n"
ROLES = "- {name: Teacher, instructions: Teach me.}\n- {name: Chef, instructions: Cook.}\n"
MEMORY = "- {text: I live in Berlin., kind: fact}\n- {text: I like tea., kind: fact}\n"


@pytest.fixture
def api(tmp_path):
    for name, text in (("commands", COMMANDS), ("modes", MODES), ("roles", ROLES)):
        (tmp_path / f"{name}.yaml").write_text(text, encoding="utf-8")
    (tmp_path / "memory.yaml").write_text(MEMORY, encoding="utf-8")
    return AppApi(Bus(), UiState(), Config(app_dir=tmp_path))


KINDS = (
    ("commands.yaml", lambda api: api.delete_command("News"), "commands", "name"),
    ("modes.yaml", lambda api: api.delete_mode("movie"), "modes", "name"),
    ("roles.yaml", lambda api: api.delete_role("Teacher"), "roles", "name"),
    ("memory.yaml", lambda api: api.forget_memory("I live in Berlin."), "entries", "text"),
)


def there(api, key):
    pages = {"commands": api.commands, "modes": api.modes, "roles": api.roles}
    return pages.get(key, api.memory)()[key]


@pytest.mark.parametrize(("file", "delete", "key", "name"), KINDS)
def test_a_deleted_one_comes_back_as_it_was(api, tmp_path, file, delete, key, name):
    before = (tmp_path / file).read_bytes()
    gone = delete(api)
    assert gone["ok"] and len(there(api, key)) == 1
    assert api.undelete(gone["undo"]) == {"ok": True}
    assert (tmp_path / file).read_bytes() == before
    assert not api.undelete(gone["undo"])["ok"]  # once


@pytest.mark.parametrize(("file", "delete", "key", "name"), KINDS)
def test_what_changed_since_stays(api, file, delete, key, name):
    first = there(api, key)[0][name]
    gone = delete(api)
    if key == "commands":
        api.save_command(
            {"name": "New", "triggers": ["x"], "actions": [{"type": "say", "value": "x"}]}
        )
    elif key == "modes":
        api.save_mode({"name": "New", "settings": {"volume": 1}})
    elif key == "roles":
        api.save_role({"name": "New", "instructions": "x"})
    else:
        api.add_memory("New")
    assert api.undelete(gone["undo"]) == {"ok": True}
    names = [item[name] for item in there(api, key)]
    assert names[0] == first and names[-1] == "New" and len(names) == 3


def test_a_new_one_with_that_name_is_left_alone(api):
    gone = api.delete_mode("Movie")
    api.save_mode({"name": "movie", "settings": {"volume": 5}})
    said = api.undelete(gone["undo"])
    assert not said["ok"] and "new mode called Movie" in said["error"]
    assert [m["name"] for m in api.modes()["modes"]] == ["Work", "movie"]


def test_a_command_is_used_again_right_away(api):
    gone = api.delete_command("News")
    assert api._bus.next_request(0) == ("commands_changed", None)
    api.undelete(gone["undo"])
    assert api._bus.next_request(0) == ("commands_changed", None)
    assert "undo" not in api.delete_command("Nothing")


def test_a_day_comes_back_with_its_summary(api, tmp_path):
    kept = Conversations.of(api._config())
    kept.add("today's question", "Answer.")
    folder, yesterday = tmp_path / FOLDER, date.fromordinal(kept.today().toordinal() - 1)
    words = folder / f"{yesterday}.jsonl"
    words.write_text(f'{{"at": "{yesterday}T12:00:00", "you": "a", "abdoh": "b"}}\n')
    diary = Summary(yesterday, "Tea", "- Drank tea.").as_text()
    (folder / DIARY).write_text(diary + "\nmy own line\n", encoding="utf-8")
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    gone = api.delete_conversation_day(yesterday.isoformat())
    assert not words.exists() and len(api.conversations()["days"]) == 1
    assert api.undelete(gone["undo"]) == {"ok": True}
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before
    assert api.delete_conversation_day("2020-01-01") == {"ok": True, "undo": ""}


def test_today_comes_back_into_the_chat_before_what_was_said_since(api):
    kept, state = Conversations.of(api._config()), api._state
    kept.add("first", "One.")
    for line in ("You: first", "Abdoh: One."):
        state.feed("history", line)
    gone = api.delete_conversation_day(kept.today().isoformat())
    assert api._bus.next_request(0) == ("forget_today", None)
    state.feed("chat_clear", None)
    kept.add("second", "Two.")
    state.feed("history", "You: second")
    api.undelete(gone["undo"])
    asked, lines = api._bus.next_request(0)
    assert (asked, lines) == ("today_back", ["You: first", "Abdoh: One."])
    state.feed("chat_back", lines)
    assert state.chat_lines() == ["You: first", "Abdoh: One.", "You: second"]
    assert state.drain()[-1] == ("chat_back", state.chat_lines())
    assert [e.you for e in kept.day(kept.today())] == ["first", "second"]


def test_the_phone_gets_todays_chat_back(tmp_path):
    from abdoh.phone.hub import PhoneHub

    hub = PhoneHub(Bus(), Config(app_dir=tmp_path))
    hub.take("history", "You: second")
    hub.take("chat_back", ["You: first", day_chat.CARD_MARK + "1\x00table"])
    assert list(hub._history) == ["You: first", "You: second"]
    hub.close()
