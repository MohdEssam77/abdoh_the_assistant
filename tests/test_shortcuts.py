"""Every shortcut, and changing one (abdoh_core/shortcuts.py)."""

import json
import sys
from types import SimpleNamespace

import pytest

from abdoh_core import shortcuts
from abdoh_core.shortcuts import Shortcut, ShortcutBook, ShortcutStore, plain, why_not, written

TABLE = [
    Shortcut("talk", "In every app", "Talk", ("ctrl+alt+space",), everywhere=True),
    Shortcut("box", "In every app", "Quick box", (), everywhere=True),
    Shortcut("side", "Codoh", "Show or hide the chats", ("ctrl+b",), words=("sidebar",)),
    Shortcut("terminal", "Codoh", "Show or hide the terminal", ("ctrl+`",)),
    Shortcut("bigger", "Codoh", "Bigger text", ("ctrl++", "ctrl+=")),
    Shortcut("find", "The open chat", "Find in the chat", ("ctrl+f",)),
    Shortcut("settings.find", "Settings", "Search the settings", ("ctrl+f",)),
    Shortcut("stop", "Codoh", "Stop", ("f8",), fixed=True),
]


@pytest.fixture(autouse=True)
def german(monkeypatch):
    monkeypatch.setattr(shortcuts, "writes", lambda k: "@" if k == "ctrl+alt+q" else "")


class World:
    def __init__(self, folder, taken=()):
        self.settings = {"talk": "ctrl+alt+space"}
        self.taken, self.now, self.told = set(taken), {}, []
        self.book = ShortcutBook(
            folder, lambda: TABLE, self.listen,
            {"talk": (lambda: self.settings["talk"], lambda k: self.settings.update(talk=k))},
            self.told.append,
        )  # fmt: skip
        self.listen({})

    def listen(self, changed):
        self.now = {**self.book.everywhere(), **changed}
        return {n: "Another app has it." for n, k in self.now.items() if k in self.taken}


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def test_keys_are_written_one_way():
    assert plain("Shift + Control+K") == "ctrl+shift+k" and plain("ctrl + plus") == "ctrl++"
    assert plain("Strg+Escape") == "ctrl+esc" and plain("ctrl++") == "ctrl++" and plain("") == ""
    assert written("ctrl+shift+k") == "Ctrl+Shift+K" and written("alt+up") == "Alt+↑"
    assert written("ctrl++") == "Ctrl++"


@pytest.mark.parametrize(
    "keys", ["ctrl+c", "ctrl+z", "enter", "ctrl+enter", "tab", "esc", "k", "shift+k", "alt+f4",
             "ctrl", "", "win+k", "hyper+k"],
)  # fmt: skip
def test_never_offered(keys):
    assert why_not(keys)


def test_what_can_be_one():
    assert not any(map(why_not, ["ctrl+j", "f9", "shift+f3", "ctrl+tab", "ctrl+/", "alt+up"]))
    assert not any(why_not(k, True) for k in ["ctrl+alt+t", "alt+f9", "win+j"])
    assert all(why_not(k, True) for k in ["f9", "ctrl+/", "shift+a"])


def test_new_keys_none_and_the_usual_again(world):
    book = world.book
    assert book.set("terminal", "Ctrl+J")["own"] == {"terminal": "ctrl+j"}
    assert book.keys("terminal") == ("ctrl+j",)
    assert book.set("terminal", "")["own"] == {"terminal": ""}
    assert book.keys("terminal") == ()
    assert book.set("terminal", None)["own"] == {} and book.keys("terminal") == ("ctrl+`",)
    book.set("terminal", "ctrl+j")
    assert book.set("terminal", "ctrl+`")["own"] == {}  # the usual ones: nothing to keep
    assert world.told[-1] == book.view()
    assert not book.set("stop", "ctrl+j")["ok"] and not book.set("nothing", "ctrl+j")["ok"]


def test_taken_keys_ask_first_and_leave_the_other_one(world):
    book = world.book
    told = book.set("terminal", "ctrl+b")
    assert told == {
        "ok": False,
        "ask": "Ctrl+B is “Show or hide the chats”. Use it for this instead?",
    }
    assert book.set("terminal", "ctrl+b", sure=True)["own"] == {"terminal": "ctrl+b", "side": ""}
    assert "Terminal" not in str(book.set("side", None)) and "ask" in book.set("side", None)
    book.set("side", "ctrl+=", sure=True)
    assert book.keys("bigger") == ("ctrl++",)  # it keeps its other keys
    assert "stays" in book.set("side", "f8")["error"]


def test_the_two_searches_have_the_same_keys(world):
    assert world.book.set("find", "ctrl+j")["ok"]
    assert world.book.set("settings.find", "ctrl+j")["ok"]
    assert world.book.set("find", None)["ok"]
    assert "ask" in world.book.set("talk", "ctrl+j")  # one for every app takes it from the page


def test_hotkeys_are_tried_before_theyre_kept(tmp_path):
    world = World(tmp_path, taken=["ctrl+alt+t"])
    told = world.book.set("box", "ctrl+alt+t")
    assert told == {"ok": False, "error": "Another app has it."}
    assert world.now == {"talk": "ctrl+alt+space"} and world.book.store.own() == {}
    assert world.book.set("box", "ctrl+alt+j")["ok"]
    assert world.now == {"talk": "ctrl+alt+space", "box": "ctrl+alt+j"}
    assert world.book.set("talk", "alt+f9")["ok"]
    assert world.settings["talk"] == "alt+f9"  # it lives in the settings
    assert world.book.store.own() == {"box": "ctrl+alt+j"}
    rows = {r["id"]: r["keys"] for r in world.book.view()["everywhere"]}
    assert rows == {"talk": ("alt+f9",), "box": ("ctrl+alt+j",)}


def test_what_stops_working_is_said(world):
    assert "types @ on your keyboard" in world.book.set("terminal", "ctrl+alt+q")["ask"]
    assert "all other apps" in world.book.set("box", "ctrl+s")["ask"]
    assert world.book.set("terminal", "ctrl+s")["ok"]


def test_undo(world):
    book = world.book
    book.set("terminal", "ctrl+b", sure=True)
    book.set("talk", "alt+f9")
    assert book.undo() and world.settings["talk"] == "ctrl+alt+space"
    assert world.now["talk"] == "ctrl+alt+space"
    assert book.undo() and book.store.own() == {} and not book.undo()


def test_by_voice(world):
    do = world.book.do
    assert do("the toaster | Ctrl+J") == ("no", "I don't know a shortcut for the toaster.")
    assert do("the terminal | Ctrl+J")[1] == "Show or hide the terminal: Ctrl+J."
    assert do("sidebar | ctrl+j")[0] == "ask"
    assert do("sidebar | ctrl+j", sure=True)[0] == "done"
    assert do("terminal")[1] == "Show or hide the terminal: no keys yet."
    assert do("terminal | usual")[1] == "Show or hide the terminal: Ctrl+`."
    assert do("terminal | none")[1].endswith("no keys now.")
    assert do("terminal | ctrl+c")[0] == "no" and do("undo") == ("done", "")
    assert "terminal (Show or hide the terminal)" in world.book.for_ai()
    assert "stop" not in world.book.for_ai()


def test_a_damaged_file_means_the_usual(tmp_path):
    store = ShortcutStore(tmp_path)
    store.path.write_text("{broken", encoding="utf-8")
    assert store.own() == {}
    store.path.write_text(json.dumps({"keys": {"a": 5, "b": "Ctrl+B"}}), encoding="utf-8")
    assert store.own() == {"b": "ctrl+b"}


def test_the_apps_tables_have_no_two_with_the_same_keys(tmp_path):
    from abdoh.shortcuts import SHORTCUTS as ABDOHS
    from abdoh_core.shortcuts import PLACES
    from codoh.shortcuts import SHORTCUTS as CODOHS

    for table in (ABDOHS, CODOHS):
        assert len({s.id for s in table}) == len(table)
        for place in (*PLACES, ""):
            where = lambda s: s.group if s.group in PLACES else ""  # noqa: E731
            keys = [k for s in table if where(s) == place for k in s.keys]
            assert len(set(keys)) == len(keys)
        for s in table:
            assert s.fixed or not any(why_not(k, s.everywhere) for k in s.keys)
            assert all(plain(k) == k for k in s.keys)


@pytest.mark.skipif(sys.platform != "win32", reason="asks Windows")
def test_windows_says_what_altgr_types():
    import ctypes

    from abdoh_core.shortcuts import _typed

    assert isinstance(_typed(ord("Q"), False), str)
    layouts = (ctypes.c_void_p * 32)()
    count = ctypes.windll.user32.GetKeyboardLayoutList(32, layouts)
    german = any((int(x or 0) & 0xFFFF) == 0x0407 for x in layouts[:count])
    if german:
        assert _typed(ord("Q"), False) == "@" and _typed(ord("E"), False) == "€"
    assert _typed(0x70, False) == ""  # F1


def test_claude_changes_one_and_asks_when_the_keys_are_taken(tmp_path):
    from test_own_settings import FakeAct, FakeBrain, text_of

    from abdoh.commands.registry import CommandRegistry
    from abdoh.config import Config
    from abdoh.router import Router
    from abdoh.shortcuts import book

    path = tmp_path / "commands.yaml"
    path.write_text("[]", encoding="utf-8")
    router = Router(Config(app_dir=tmp_path), CommandRegistry(path), act=FakeAct())
    mine = book(router.cfg)

    def shortcut(arg):  # as the daemon does it
        how, said = mine.do(arg)
        if how == "ask":
            router.ask_first(lambda: mine.do(arg, sure=True)[1])
        return how == "done", said

    router.on_shortcut = shortcut
    router.brain = FakeBrain(["ACTION shortcut: customize | ctrl+j\n"])
    assert "Ctrl+J" in text_of(router.handle("change the shortcut for customize to control j"))
    router.brain = FakeBrain(["ACTION undo_change: last\n"])
    text_of(router.handle("undo that please"))
    assert mine.store.own() == {}
    router.brain = FakeBrain(["ACTION shortcut: customize | ctrl+0\n"])
    assert "Use it for this instead?" in text_of(router.handle("now to control zero"))
    text_of(router.handle("yes"))
    assert mine.store.own() == {"customize": "ctrl+0", "text.usual": ""}


def test_codohs_by_voice(tmp_path):
    from types import SimpleNamespace

    from codoh.engine import voice
    from codoh.shortcuts import book

    codoh = SimpleNamespace(shortcuts=book(tmp_path))
    assert voice._shortcut(codoh, ["terminal", "ctrl+shift+j"]).done.endswith("Ctrl+Shift+J.")
    asked = voice._shortcut(codoh, ["side", "ctrl+k"]).said
    assert asked.endswith("shortcut | side | ctrl+k | yes")
    assert voice._shortcut(codoh, ["side", "ctrl+k", "yes"]).done
    assert codoh.shortcuts.store.own() == {
        "terminal": "ctrl+shift+j",
        "side": "ctrl+k",
        "palette": "",
    }
    assert voice._shortcut(codoh, ["side", "enter"]).said
    assert "terminal (" in voice.shortcuts.for_ai()


def test_the_hotkey_by_voice_says_when_another_app_has_it(tmp_path):
    from fakes import FakeTranscriber
    from test_daemon import StubRouter, make_daemon

    from abdoh.config import load_config

    daemon = make_daemon(StubRouter([]), transcriber=FakeTranscriber([]), cfg=load_config(tmp_path))
    tried = []

    class Hotkeys:
        def set(self, wanted):
            tried.append(wanted["talk"])
            return {"talk": "Another app has it."} if wanted["talk"] == "ctrl+alt+t" else {}

    daemon.hotkeys = Hotkeys()
    assert daemon.change_setting("hotkey", "ctrl+alt+t")["error"] == "Another app has it."
    assert tried == ["ctrl+alt+t", "ctrl+alt+space"] and daemon.cfg.hotkey == "ctrl+alt+space"
    assert daemon.change_setting("hotkey", "Ctrl + Alt + J")["ok"]
    assert daemon.cfg.hotkey == "ctrl+alt+j" == tried[-1]
    assert not daemon.change_setting("hotkey", "ctrl+c")["ok"]


# ----- keys for your commands and modes (story 360) -----


@pytest.fixture
def yours(tmp_path):
    """The app's page with one command and one mode, and what Windows would have as hotkeys."""
    from abdoh.config import Config
    from abdoh.events import Bus
    from abdoh.shortcuts import book
    from abdoh.ui.api import AppApi, UiState

    cfg, now = Config(app_dir=tmp_path), {}

    def listen(changed):
        now.clear()
        now.update({**mine.everywhere(), **changed})
        return {}

    mine = book(cfg, listen)
    api = AppApi(Bus(), UiState(), cfg)
    api._attach(SimpleNamespace(shortcuts=mine, hotkeys=None))
    say = [{"type": "say", "value": "x"}]
    assert api.save_command({"name": "Work", "triggers": ["work"], "actions": say})["ok"]
    assert api.save_command({"name": "Find", "triggers": ["find {x}"], "actions": say})["ok"]
    assert api.save_mode({"name": "Movie", "settings": {"volume": 40}})["ok"]
    return SimpleNamespace(api=api, book=mine, now=now, say=say)


def test_a_command_and_a_mode_have_keys_that_go_along_with_the_name(yours):
    api, now = yours.api, yours.now
    assert api.shortcut_set("command:Work", "ctrl+alt+w")["ok"]
    assert "used" not in str(api.shortcut_set("mode:Movie", "ctrl+alt+w").get("error", ""))
    assert "“Work”" in api.shortcut_set("mode:Movie", "ctrl+alt+w")["ask"]
    assert api.shortcut_set("mode:Movie", "ctrl+alt+m")["ok"]
    assert now["command:Work"] == "ctrl+alt+w" and now["mode:Movie"] == "ctrl+alt+m"
    api.save_command({"name": "Office", "triggers": ["work"], "actions": yours.say}, "Work")
    api.save_mode({"name": "Film", "settings": {"volume": 40}}, "Movie")
    assert now["command:Office"] == "ctrl+alt+w" and now["mode:Film"] == "ctrl+alt+m"
    assert "command:Work" not in now
    gone = api.delete_command("Office")
    assert "command:Office" not in now
    api.undelete(gone["undo"])
    assert now["command:Office"] == "ctrl+alt+w"
    labels = {s["id"]: s["label"] for s in yours.book.view()["everywhere"]}
    assert labels["command:Office"] == "Office" and labels["mode:Film"] == "Film mode"
    assert api.shortcut_set("mode:Film", "")["ok"] and not now["mode:Film"]
    assert yours.book.store.own() == {"command:Office": "ctrl+alt+w"}


def test_keys_for_one_thats_still_being_written_are_only_checked(yours):
    api = yours.api
    assert api.shortcut_set("command:New", "ctrl+alt+n", False, True) == {"ok": True}
    assert "ask" in api.shortcut_set("mode:", "ctrl+k", False, True)
    assert "error" in api.shortcut_set("command:Work", "ctrl+c", False, True)
    assert yours.book.store.own() == {}
    assert not api.shortcut_set("command:New", "ctrl+alt+n")["ok"]  # not there
    assert not api.shortcut_set("command:Find", "ctrl+alt+f")["ok"]  # it needs your words


def test_yours_by_voice_and_not_in_what_the_ai_always_gets(yours):
    assert "Work" not in yours.book.for_ai()
    assert yours.book.do("movie mode | ctrl+alt+m") == ("done", "Movie mode: Ctrl+Alt+M.")
    assert yours.now["mode:Movie"] == "ctrl+alt+m"
    assert yours.book.do("movie mode | none") == ("done", "Movie mode: no keys now.")


def test_pressing_them_runs_it_and_the_same_keys_switch_the_mode_off():
    from abdoh.daemon import Daemon

    asked = []
    daemon = SimpleNamespace(
        bus=SimpleNamespace(request=lambda *what: asked.append(what)),
        modes=SimpleNamespace(current=None),
    )
    Daemon._hotkey_pressed(daemon, "command:Good: morning")
    Daemon._hotkey_pressed(daemon, "mode:Movie")
    daemon.modes.current = "Movie"
    Daemon._hotkey_pressed(daemon, "mode:Movie")
    Daemon._hotkey_pressed(daemon, "mode:Work")
    assert asked[0] == ("command", "Good: morning")
    assert asked[1:] == [("mode", "Movie"), ("mode", ""), ("mode", "Work")]
