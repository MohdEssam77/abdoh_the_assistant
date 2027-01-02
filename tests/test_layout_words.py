"""The window arranged by voice (ABDOH_EPIC_26.md, story 341)."""

import pytest
from test_own_settings import FakeAct, FakeBrain, text_of

from abdoh.commands.registry import CommandRegistry
from abdoh.config import Config
from abdoh.router import Router
from abdoh.self_layout import RESET_ALL, SelfLayout, for_claude
from abdoh_core.layout import LayoutStore, in_zones
from abdoh_core.layout_words import AskFirstError, LayoutError, LayoutWords, Place

BAR = Place("box", "the message box", (("model", "Model"), ("access", "Access"), ("mic", "Mic"),
            ("usage", "Usage")), zones={"left": ("model", "access"), "right": ("mic",),
            "menu": ("usage",)}, menu="menu")  # fmt: skip
TABS = Place("tabs", "the panel", (("files", "Files"), ("changes", "Changes")), least=1)


@pytest.fixture
def mine(tmp_path):
    lists = {"list.modes": lambda: [("work", "work"), ("sleep", "sleep"), ("movie", "movie")]}
    return SelfLayout(tmp_path, lists)


def order(tmp_path, place):
    return LayoutStore.of(tmp_path).place(place).get("order", [])


def test_a_page_moves_and_hides(mine, tmp_path):
    assert mine.do("move | sidebar | Modes | before Browser") == (True, "")
    assert order(tmp_path, "sidebar")[:4] == ["home", "pages", "modes", "browser"]
    assert mine.do("move | sidebar | the Modes page | above the Browser page")[1] == (
        "Modes is there already."
    )
    assert mine.do("hide | sidebar | lamps page") == (True, "")
    assert mine.do("hidden") == (True, "Hidden: Lamps in the sidebar.")
    assert mine.do("hide | sidebar | Lamps") == (False, "Lamps is hidden already.")
    assert mine.do("show | sidebar | Lamps") == (True, "")
    assert mine.do("hidden") == (True, "Nothing is hidden.")
    assert mine.do("hide | sidebar | Settings") == (False, "Settings always stays.")
    assert mine.do("start | sidebar | connectors") == (True, "")
    assert LayoutStore.of(tmp_path).place("sidebar")["options"] == {"start": "connectors"}


def test_undo_and_reset(mine, tmp_path):
    asked = []
    mine.ask_first = asked.append
    mine.do("move | list.modes | movie | first")
    mine.do("hide | settings | Email and calendar")
    mine.do("undo")
    assert LayoutStore.of(tmp_path).places() == {
        "list.modes": {"order": ["movie", "work", "sleep"]}
    }
    assert mine.do("reset | sidebar") == (False, "The sidebar is as usual already.")
    assert mine.do("reset | everything") == (False, RESET_ALL)
    assert LayoutStore.of(tmp_path).places()  # not before the yes
    assert asked[0]() == "Everything is back to the usual layout."
    assert LayoutStore.of(tmp_path).places() == {}
    assert mine.do("undo") == (True, "")  # also that can be taken back
    assert order(tmp_path, "list.modes") == ["movie", "work", "sleep"]


def test_what_it_doesnt_know(mine):
    assert mine.do("hide | sidebar | Garden") == (False, "There's no Garden in the sidebar.")
    assert mine.do("hide | permissions | Connectors")[0] is False  # moved only
    assert mine.do("move | sidebar | Modes | somewhere")[0] is False
    assert mine.do("dance | sidebar | Modes")[0] is False
    assert mine.do("")[0] is False
    # the wrong place, but only one has it
    assert mine.do("hide | sidebar | Speech recognition") == (True, "")
    assert mine.do("hidden")[1] == "Hidden: Speech recognition in Settings."


def test_a_bar_with_two_sides(tmp_path):
    store = LayoutStore(tmp_path)
    words = LayoutWords(store, lambda: [BAR, TABS])
    words.do("hide | box | Model")
    words.do("move | box | Access | right")
    assert store.place("box")["zones"] == {"left": [], "right": ["mic", "access"],
                                           "menu": ["model", "usage"]}  # fmt: skip
    assert words.do("hidden") == "Hidden: Model in the message box."  # Usage is there by itself
    words.do("move | box | access | before mic")
    words.do("show | box | model")
    words.do("show | box | usage")
    assert store.place("box")["zones"] == {"left": ["model", "usage"], "right": ["access", "mic"],
                                           "menu": []}  # fmt: skip
    words.do("hide | tabs | files")
    with pytest.raises(LayoutError, match="One always stays"):
        words.do("hide | tabs | changes")
    with pytest.raises(AskFirstError):
        words.do("reset | everything")


def test_zones_are_as_the_page_has_them():
    usual = {"left": ["a", "b"], "right": ["c"]}
    assert in_zones(None, usual) == usual
    assert in_zones({"right": ["a", "gone", "a"]}, usual) == {"left": ["b"], "right": ["c", "a"]}
    assert in_zones({"left": ["b"], "right": ["b", "c"]}, usual) == {"left": ["a", "b"],
                                                                    "right": ["c"]}  # fmt: skip


def test_claude_arranges_and_undoes(tmp_path):
    path = tmp_path / "commands.yaml"
    path.write_text("[]", encoding="utf-8")
    router = Router(Config(app_dir=tmp_path), CommandRegistry(path), act=FakeAct())
    router.on_layout = SelfLayout(tmp_path, ask_first=router.ask_first).do
    router.brain = FakeBrain(["ACTION layout: hide | sidebar | Lamps\n", "Lamps is hidden."])
    assert text_of(router.handle("hide the lamps page")) == "Lamps is hidden."
    store = LayoutStore.of(tmp_path)
    assert store.place("sidebar")["hidden"] == ["lamps"]
    router.brain = FakeBrain(["ACTION undo_change: last\n"])
    assert "back as it was" in text_of(router.handle("undo that please"))
    assert store.places() == {}
    router.brain = FakeBrain(["ACTION layout: hidden\n"])
    assert text_of(router.handle("which pages did I hide")) == "Nothing is hidden."


def test_the_instructions_name_the_places():
    text = for_claude()
    assert (
        "- sidebar: Home, My pages, Browser" in text
        and "- list.modes: the user's own, by name" in text
    )


def test_things_get_your_own_names(mine, tmp_path):
    assert mine.do("rename | sidebar | Modes | Scenes") == (True, "")
    assert LayoutStore.of(tmp_path).place("sidebar")["names"] == {"modes": "Scenes"}
    assert mine.do("rename | sidebar | Modes | Scenes") == (False, "It's called Scenes already.")
    # from now on both names are understood, and yours is what it says
    assert mine.do("hide | sidebar | Scenes") == (True, "")
    assert mine.do("hidden") == (True, "Hidden: Scenes in the sidebar.")
    assert mine.do("move | sidebar | Modes | before Browser") == (True, "")
    assert mine.do("rename | sidebar | Scenes | Modes") == (True, "")
    assert "names" not in LayoutStore.of(tmp_path).place("sidebar")
    assert mine.do("rename | home.top | Wake-up calls | Alarm") == (
        False,
        "Wake-up calls can't get another name.",
    )
    assert mine.do("rename | list.modes | work | Job")[0] is False
    assert mine.do("undo")[0]
    assert "Scenes" not in for_claude()
