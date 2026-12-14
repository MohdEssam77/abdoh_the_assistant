"""Story 193: an app Abdoh is asked to open that's already open: it asks first, and opens the
ones that aren't."""

from test_displays import FakeBackend
from test_router import FakeBrain, text_of

from abdoh.commands.registry import CommandRegistry
from abdoh.computer import App, AppIndex, Computer
from abdoh.config import Config
from abdoh.displays import Displays
from abdoh.router import Router, open_choice, open_question
from abdoh.system_skills import Question

COMMANDS = """
- name: Work
  triggers: ["start work"]
  actions:
    - open_app: Chrome
    - open_app: Notion
"""


class Windows:
    """The windows on the screens: program -> [(hwnd, (left, top, w, h), state)]."""

    def __init__(self, **apps):
        self.apps = apps
        self.focused, self.moved = [], []

    def app_windows(self, name, own=False, titles=True):
        found = self.apps.get(name.lower().replace(" ", ""), [])
        return [(hwnd, f"{name} window", name.lower()) for hwnd, _, _ in found]

    def _window(self, hwnd):
        return next(w for ws in self.apps.values() for w in ws if w[0] == hwnd)

    def window_rect(self, hwnd):
        return self._window(hwnd)[1]

    def window_state(self, hwnd):
        return self._window(hwnd)[2]

    def focus_app(self, name):
        self.focused.append(name)
        return name

    def move_window(self, hwnd, rect, how):
        self.moved.append((hwnd, how))


ON_WIDE = (100, 100, 1600, 900)  # the ultrawide: screen 1 (the laptop is off to the left)


def computer(tmp_path, windows):
    started = []
    apps = AppIndex(loader=lambda: [App("Chrome", "chrome"), App("Notion", "notion")],
                    launch=lambda app: started.append(app.name))  # fmt: skip
    found = Computer(apps=apps, start_app=started.append, system=windows,
                     displays=Displays(tmp_path / "d.json", FakeBackend()))  # fmt: skip
    return found, started


def router(tmp_path, windows, brain=None):
    path = tmp_path / "commands.yaml"
    path.write_text(COMMANDS, encoding="utf-8")
    found, started = computer(tmp_path, windows)
    r = Router(Config(app_dir=tmp_path), CommandRegistry(path), computer=found)
    r.brain = brain
    return r, found, started


# ----- where it is -----


def test_where_an_app_is_open(tmp_path):
    windows = Windows(chrome=[(1, ON_WIDE, "maximized")], notion=[(2, ON_WIDE, "minimized")])
    found, _ = computer(tmp_path, windows)
    number = found.displays.numbers([found.displays.all()[0]])
    assert found.where_open("Chrome").startswith("on screen") and "maximized" in found.where_open(
        "Chrome"
    )
    assert found.where_open("Notion") == "minimized"
    assert found.where_open("Spotify") == ""
    assert number.startswith("screen")


def test_only_while_answering_a_request(tmp_path):
    windows = Windows(chrome=[(1, ON_WIDE, "")])
    found, started = computer(tmp_path, windows)
    found.launch("Chrome")  # the window's mode button: no one to ask, so it opens
    assert started == ["Chrome"]
    found.open_check = []
    found.launch("Chrome")
    assert started == ["Chrome"] and found.open_check[0]["name"] == "Chrome"
    found.launch("Chrome", force=True)
    assert started == ["Chrome", "Chrome"]


# ----- asking -----


def test_a_command_opens_what_isnt_open_and_asks_about_the_rest(tmp_path):
    windows = Windows(chrome=[(1, ON_WIDE, "maximized")])
    r, _, started = router(tmp_path, windows)
    reply = r.handle("start work")
    assert started == ["Notion"]  # Chrome is already open: not again
    assert isinstance(reply, Question)
    assert "Chrome is already open on screen" in reply and "maximized" in reply
    assert "open a new window" in reply


def test_nothing_open_nothing_asked(tmp_path):
    r, _, started = router(tmp_path, Windows())
    reply = r.handle("start work")
    assert started == ["Chrome", "Notion"] and not isinstance(reply, Question)


def test_the_plain_answers_without_an_ai(tmp_path):
    windows = Windows(chrome=[(1, ON_WIDE, "")])
    r, _, started = router(tmp_path, windows)
    r.handle("start work")
    r.handle("open a new one")
    assert started == ["Notion", "Chrome"]
    r.handle("start work")
    assert text_of(r.handle("no it's fine")) == "Okay, I left it."
    assert started == ["Notion", "Chrome", "Notion"]
    r.handle("start work")
    r.handle("bring it to the front")
    assert windows.focused == ["Chrome"]


def test_claude_thinks_about_the_answer(tmp_path):
    windows = Windows(chrome=[(1, ON_WIDE, "minimized")])
    brain = FakeBrain(["ACTION already_open: Chrome | maximize\n", "Done, it's maximized."])
    r, _, started = router(tmp_path, windows, brain)
    r.handle("start work")
    reply = text_of(r.handle("make it big"))
    assert reply == "Done, it's maximized."
    prompt = brain.asked[0][0]
    assert "Chrome" in prompt and "already open" in prompt and "ACTION already_open" in prompt
    assert windows.moved == [(1, "maximized")] and windows.focused == ["Chrome"]
    assert started == ["Notion"]


def test_claude_acts_only_on_the_apps_asked_about(tmp_path):
    windows = Windows(chrome=[(1, ON_WIDE, "")])
    brain = FakeBrain(["ACTION already_open: Word | new\n", "Okay."])
    r, _, started = router(tmp_path, windows, brain)
    r.handle("start work")
    assert "didn't ask about Word" in text_of(r.handle("open word too"))
    assert started == ["Notion"]


def test_claude_opening_an_open_app_asks_too(tmp_path):
    windows = Windows(chrome=[(1, ON_WIDE, "")])
    brain = FakeBrain(["ACTION open_app: Chrome\n", "Opening Chrome."])
    r, _, started = router(tmp_path, windows, brain)
    reply = text_of(r.handle("I want to browse the web"))
    assert started == [] and reply.endswith("or leave it as it is?")
    assert "Chrome is already open" in reply


def test_another_window_when_claude_says_so(tmp_path):
    from abdoh.commands.actions import claude_action

    windows = Windows(chrome=[(1, ON_WIDE, "")])
    found, started = computer(tmp_path, windows)
    found.open_check = []
    claude_action("open_app", "Chrome | new", found)
    assert started == ["Chrome"]


# ----- the words -----


def test_the_question():
    one = [{"name": "Chrome", "where": "on screen 2, maximized"}]
    assert open_question(one).startswith("Chrome is already open on screen 2, maximized.")
    assert "minimize it" in open_question(one)  # it's maximized already
    assert open_question([{"name": "Notion", "where": "minimized"}]).startswith(
        "Notion is already open, minimized."
    )
    two = one + [{"name": "Notion", "where": "minimized"}]
    assert open_question(two).startswith(
        "Chrome (on screen 2, maximized) and Notion (minimized) are already open."
    )


def test_plain_answers():
    assert open_choice("open a new one") == "new"
    assert open_choice("maximize it") == "maximize"
    assert open_choice("just bring it to the front") == "front"
    assert open_choice("no, it's fine") == "leave"
    assert open_choice("what's the weather") is None


def test_a_different_choice_for_each_app(tmp_path):
    windows = Windows(chrome=[(1, ON_WIDE, "")], notion=[(2, ON_WIDE, "minimized")])
    brain = FakeBrain(
        ["ACTION already_open: Chrome | new\n", "ACTION already_open: Notion | maximize\n", "Done."]
    )
    r, _, started = router(tmp_path, windows, brain)
    assert "Chrome (on screen" in r.handle("start work")
    assert text_of(r.handle("a new Chrome window, and make Notion big")) == "Done."
    assert started == ["Chrome"] and windows.moved == [(2, "maximized")]


# ----- moving an app that's just opening (the Camera, "look at me") -----


def slow_to_open(tmp_path, windows, after=2):
    """Chrome's window shows up only after `after` checks; the clock is the waits."""
    found, started = computer(tmp_path, windows)
    waits = []

    def sleep(seconds):
        waits.append(seconds)
        if len(waits) == after and started:
            windows.apps["chrome"] = [(7, ON_WIDE, "")]

    found.sleep = sleep
    return found, started, waits


def test_a_window_moved_right_after_its_app_opened_waits_for_it(tmp_path):
    windows = Windows()
    found, started, waits = slow_to_open(tmp_path, windows)
    found.open_app("Chrome")
    found.move_window("Chrome", "1", "maximized")
    assert started == ["Chrome"]  # not opened twice
    assert windows.moved == [(7, "maximized")]
    assert waits[:2] == [0.25, 0.25] and waits[-1] > 2  # then it gets a moment to start


def test_a_window_moved_while_its_app_is_closed_opens_it(tmp_path):
    windows = Windows()
    found, started, _ = slow_to_open(tmp_path, windows)
    found.move_window("Chrome", "1", "maximized")
    assert started == ["Chrome"] and windows.moved == [(7, "maximized")]


def test_an_app_that_isnt_installed_still_isnt_open(tmp_path):
    import pytest

    from abdoh.computer import ActionError

    found, started, waits = slow_to_open(tmp_path, Windows())
    with pytest.raises(ActionError, match="isn't open"):
        found.move_window("Spotify", "1", "maximized")
    assert started == [] and waits == []


def test_a_window_that_never_shows_up_is_given_up_on(tmp_path):
    import pytest

    from abdoh.computer import ActionError

    found, started, waits = slow_to_open(tmp_path, Windows(), after=10_000)
    with pytest.raises(ActionError, match="isn't open"):
        found.move_window("Chrome", "1", "maximized")
    assert started == ["Chrome"] and len(waits) == 40
