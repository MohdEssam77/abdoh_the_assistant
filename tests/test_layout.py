"""abdoh_core/layout.py: the order of things and what's hidden (ABDOH_EPIC_26.md, story 334)."""

import json

import pytest
import yaml

from abdoh_core.layout import FILE, LayoutStore, arranged, clean

PAGES = ["home", "browser", "modes", "memory", "settings"]


@pytest.fixture
def store(tmp_path):
    return LayoutStore(tmp_path)


def test_nothing_arranged_is_the_usual_order(store):
    assert store.places() == {}
    assert arranged([], PAGES) == PAGES
    assert not store.path.exists()


def test_new_things_go_after_their_usual_neighbour():
    order = ["settings", "memory", "home"]
    # browser (after home) and modes (after browser) are new in this version
    assert arranged(order, PAGES) == ["settings", "memory", "home", "browser", "modes"]
    assert arranged(["memory"], PAGES) == ["home", "browser", "modes", "memory", "settings"]
    # your own lists: a new one goes last
    assert arranged(["b", "a"], ["a", "x", "b"], new_last=True) == ["b", "a", "x"]


def test_gone_and_doubled_names_are_left_out():
    assert arranged(["memory", "gone", "memory", "home"], ["home", "memory", "home"]) == [
        "memory",
        "home",
    ]


def test_saving_moving_and_hiding(store):
    store.save("sidebar", {"order": ["modes", "home"], "hidden": ["lamps"], "junk": 1})
    assert store.place("sidebar") == {"order": ["modes", "home"], "hidden": ["lamps"]}
    saved = json.loads(store.path.read_text(encoding="utf-8"))
    assert saved == {"version": 1, "places": {"sidebar": store.place("sidebar")}}


def test_a_thing_that_is_away_keeps_its_place(store):
    store.save("lamps", {"order": ["desk", "shelf", "bed"], "hidden": ["shelf"]})
    store.save("lamps", {"order": ["bed", "desk"], "hidden": []})  # the shelf's lamp is off
    assert store.place("lamps") == {"order": ["bed", "desk", "shelf"], "hidden": ["shelf"]}
    store.save("lamps", {"order": ["shelf", "bed", "desk"]})  # it's back, and shown again
    assert store.place("lamps") == {"order": ["shelf", "bed", "desk"]}


def test_a_broken_file_is_the_usual_layout_and_is_kept(store):
    store.path.write_text("{nope", encoding="utf-8")
    assert store.places() == {}
    assert list(store.path.parent.glob(FILE + ".damaged-*"))
    for odd in ("[]", '{"places": []}', '{"places": {"a": 3, "b": {"order": "x"}}}', "null"):
        store.path.write_text(odd, encoding="utf-8")
        assert store.places() == {}


def test_reset_and_undo(store):
    store.save("sidebar", {"order": ["modes"]})
    store.save("settings", {"hidden": ["mic"]})
    assert store.reset("sidebar") and store.places() == {"settings": {"hidden": ["mic"]}}
    assert not store.reset("sidebar")
    assert store.undo() and store.place("sidebar") == {"order": ["modes"]}
    assert store.reset() and store.places() == {}
    assert not store.reset()
    assert store.undo() and set(store.places()) == {"sidebar", "settings"}
    assert store.undo() and store.undo() and not store.undo()
    assert store.places() == {}


def test_one_change_at_a_time(store):
    assert store.move("sidebar", PAGES, "modes", "before", "browser")
    assert store.place("sidebar")["order"] == ["home", "modes", "browser", "memory", "settings"]
    assert not store.move("sidebar", PAGES, "modes", "after", "home")  # it's there
    assert not store.move("sidebar", PAGES, "nothing", "first")
    assert not store.move("sidebar", PAGES, "modes", "after", "modes")
    assert store.move("sidebar", PAGES, "settings", "first")
    assert store.move("sidebar", PAGES, "settings", "down")
    assert store.place("sidebar")["order"][:2] == ["home", "settings"]
    assert store.move("sidebar", PAGES, "home", "last")
    assert store.move("sidebar", PAGES, "home", "up")
    assert store.place("sidebar")["order"][-2:] == ["home", "memory"]
    assert store.hide("sidebar", PAGES, "memory") and not store.hide("sidebar", PAGES, "memory")
    assert store.place("sidebar")["hidden"] == ["memory"]
    assert store.hide("sidebar", PAGES, "memory", hidden=False)
    assert "hidden" not in store.place("sidebar")


def test_another_name_keeps_the_place(store):
    store.save("commands", {"order": ["night", "work"], "hidden": ["night"]})
    store.rename("commands", "night", "Good night")
    assert store.place("commands") == {"order": ["Good night", "work"], "hidden": ["Good night"]}
    store.rename("modes", "a", "b")
    assert "modes" not in store.places()


def test_the_page_hears_of_each_change_once(store):
    heard = []
    store.changed = heard.append
    store.save("a", {"order": ["x"]})
    store.save("a", {"order": ["x"]})
    store.undo()
    assert [h["places"] for h in heard] == [{"a": {"order": ["x"]}}, {}]
    assert [h["turn"] for h in heard] == [1, 2]
    assert store.view() == heard[-1]


def test_zones_and_options_are_kept_and_nothing_strange():
    given = {"zones": {"left": ["a", "a", 3], "right": None}, "options": {"by": "mine", "n": 4}}
    assert clean(given) == {
        "zones": {"left": ["a"], "right": []},
        "options": {"by": "mine"},
    }
    assert clean("x") == clean(None) == clean({"order": [], "hidden": ["", None]}) == {}
    assert len(clean({"order": [str(i) for i in range(9000)]})["order"]) == 500


def test_one_store_for_an_app(tmp_path):
    assert LayoutStore.of(tmp_path) is LayoutStore.of(tmp_path / ".")
    assert LayoutStore.of(tmp_path) is not LayoutStore.of(tmp_path / "other")


def test_arranging_commands_never_changes_what_runs(tmp_path):
    """The first trigger with a slot that fits wins, in the file's order (epic 26, 1.4)."""
    from abdoh.commands.matcher import match_command
    from abdoh.commands.registry import parse_commands
    from abdoh.config import load_config
    from abdoh.events import Bus
    from abdoh.ui.api import AppApi, UiState

    path = tmp_path / "commands.yaml"
    path.write_text(
        "- {name: Search, triggers: ['play {q}'], actions: [{say: '{q}'}]}\n"
        "- {name: Video, triggers: ['play {q} video'], actions: [{say: 'see {q}'}]}\n",
        encoding="utf-8",
    )
    before = path.read_bytes()
    api = AppApi(Bus(), UiState(), load_config(tmp_path))

    def runs() -> str:
        commands = parse_commands(yaml.safe_load(path.read_text(encoding="utf-8")))
        return match_command("play the cat video", commands, 85).command.name

    first = runs()
    view = api.layout_save("list.commands", {"order": ["Video", "Search"]})
    assert view["places"]["list.commands"]["order"] == ["Video", "Search"]
    assert path.read_bytes() == before and runs() == first
    form = {"name": "Films", "triggers": ["films"], "actions": [{"type": "say", "value": "x"}]}
    assert api.save_command(form, "Video")["ok"]
    assert api.boot()["layout"]["places"]["list.commands"]["order"] == ["Films", "Search"]
    assert api.layout_reset()["places"] == {}


def test_the_window_hears_why_no_ai_can_answer():
    from abdoh.claude.brain import ai_info

    class Out:
        def status(self):
            return "Claude Code (not signed in)"

    assert "signed out of Claude" in ai_info(Out())["trouble"]
    assert ai_info(None)["trouble"]
    Out.status = lambda self: "Pro subscription (Claude Code)"
    assert "trouble" not in ai_info(Out())


def test_your_own_names(store):
    assert store.call("sidebar", "modes", "  My\n scenes ")
    assert store.place("sidebar") == {"names": {"modes": "My scenes"}}
    assert not store.call("sidebar", "modes", "My scenes")
    store.save("sidebar", {**store.place("sidebar"), "hidden": ["lamps"]})
    assert store.call("sidebar", "modes", "")  # the usual one again
    assert store.place("sidebar") == {"hidden": ["lamps"]}
    long = clean({"names": {"a": "x" * 200, "b": " ", "c": 3, "": "d"}})
    assert long == {"names": {"a": "x" * 60}}
    assert clean({"names": ["a"]}) == {}
