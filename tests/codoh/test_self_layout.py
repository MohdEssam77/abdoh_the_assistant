"""Codoh's window arranged by voice and by a plain wish (ABDOH_EPIC_26.md, story 344)."""

import pytest

from abdoh_core.layout import LayoutStore
from codoh import pins, self_layout
from codoh.engine import voice
from codoh.mods import Mods
from tests.codoh._helpers import codoh_world  # noqa: F401  (the "world" fixture)


def test_on_a_call(world):
    chat = world.new_chat()
    codoh = world.codoh
    world.codoh.rename(chat, "Dark mode")
    assert voice.act(codoh, "layout | hide | head | Run").said == ""
    assert codoh.layout.place("head")["hidden"] == ["run"]
    assert voice.act(codoh, "layout | hidden").done == "Hidden: Run in the chat header."
    assert voice.act(codoh, "layout | hide | box | effort").said == ""
    assert codoh.layout.place("box")["zones"]["menu"][0] == "effort"
    assert "One always stays" not in voice.act(codoh, "layout | hide | panel | Files").said
    assert voice.act(codoh, "layout | hide | app | Settings").said == "Settings always stays."
    said = voice.act(codoh, "layout | reset | everything").said
    assert "Ask the user" in said and codoh.layout.places()
    voice.act(codoh, "layout | reset | everything | yes")
    assert codoh.layout.places() == {}
    assert voice.act(codoh, "pin | this", chat=chat).done == '"Dark mode" is pinned on top.'
    assert pins.pinned(codoh.layout, "chats") == [chat]
    assert voice.act(codoh, "pin | dark mode").said == '"Dark mode" is pinned already.'
    assert voice.act(codoh, "unpin | the dark mode chat").said == ""
    assert pins.pinned(codoh.layout, "chats") == []
    folder = codoh.store.folders()[0]["path"]
    name = folder.replace("\\", "/").split("/")[-1]
    assert voice.act(codoh, f"pin | project | {name}").said == ""
    assert pins.pinned(codoh.layout, "projects") == [folder]
    assert "can't find" in voice.act(codoh, "pin | the moon landing").said
    assert "box: Model" in voice.wishes(codoh)


@pytest.mark.parametrize(
    ("words", "place", "name"),
    [
        ("Hide the Run chip", "head", "run"),
        ("please hide the terminal button.", "head", "terminal"),
        ("Remove the History tab", "panel", "history"),
    ],
)
def test_a_plain_wish_needs_no_ai(tmp_path, words, place, name):
    layout = LayoutStore(tmp_path)
    assert "is hidden" in self_layout.wish(layout, words)
    assert layout.place(place)["hidden"] == [name]
    shown = words.replace("Remove", "Show").replace("Hide", "Show").replace("hide", "show")
    assert "is back" in self_layout.wish(layout, shown)
    assert not layout.place(place).get("hidden")


def test_the_buttons_on_messages(tmp_path):
    layout = LayoutStore(tmp_path)
    said = self_layout.wish(layout, "Hide the fork button")
    assert said == "Fork from here is hidden on your messages, the answers and the end of a reply."  # noqa: E501
    assert layout.place("mine")["hidden"] == layout.place("answer")["hidden"] == ["fork"]
    assert layout.place("done")["hidden"] == ["fork"]
    assert self_layout.wish(layout, "Hide the fork button") == "Fork from here is hidden already."
    assert self_layout.do(layout, "show | my messages | Fork from here") == (True, "")
    said = self_layout.wish(layout, "Hide the edit button")
    assert said == "Edit from here is hidden on your messages."
    assert layout.place("mine")["hidden"] == ["edit"]
    assert self_layout.wish(layout, "hide the from button") == ""


MORE = ("Hide the Run chip and make Terminal red", "Rename Terminal", "Hide the moon",
        "Show line numbers in the terminal")  # fmt: skip


@pytest.mark.parametrize("words", MORE)
def test_the_rest_is_for_the_ai(tmp_path, words):
    layout = LayoutStore(tmp_path)
    assert self_layout.wish(layout, words) == "" and layout.places() == {}


def test_the_customize_box_does_a_plain_wish_itself(world):
    mods = Mods(world.codoh.cfg.app_dir)
    done = mods.customize(world.codoh, "Hide the effort pill")
    assert done == {"ok": True, "chat": "", "said": "Effort is hidden in the message box."}
