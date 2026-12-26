"""The text size: the window's own zoom, kept with your layout."""

import json
import sys
import threading
import types

import pytest

from abdoh_core import webview_util
from abdoh_core.events import Bus
from abdoh_core.layout import LayoutStore
from abdoh_core.webview_util import set_zoom, watch_zoom, zoom_step
from codoh import self_layout
from codoh.ui.api import CodohApi


class Signal:
    def __init__(self):
        self.heard = []

    def __iadd__(self, heard):
        self.heard.append(heard)
        return self


class View:
    """What pywebview has of WebView2."""

    def __init__(self, other_thread=False):
        self.ZoomFactor, self.InvokeRequired, self.later = 1.0, other_thread, []
        self.ZoomFactorChanged = Signal()

    def BeginInvoke(self, do):  # noqa: N802
        self.later.append(do)


def window_with(view):
    return types.SimpleNamespace(native=types.SimpleNamespace(webview=view))


@pytest.fixture(autouse=True)
def dotnet(monkeypatch):
    monkeypatch.setitem(sys.modules, "System", types.SimpleNamespace(Action=lambda do: do))


def test_the_steps_also_from_a_size_of_the_wheel():
    assert [zoom_step(100, 1), zoom_step(100, -1), zoom_step(104, 1), zoom_step(104, -1)] == [
        110, 90, 110, 100,
    ]  # fmt: skip
    assert zoom_step(175, 1) == 175 and zoom_step(80, -1) == 80 and zoom_step(300, -1) == 175


def test_it_is_set_on_the_windows_own_thread_and_never_fails():
    view = View()
    set_zoom(window_with(view), 125)
    assert view.ZoomFactor == 1.25
    view = View(other_thread=True)
    set_zoom(window_with(view), 80)
    assert view.ZoomFactor == 1.0
    view.later[0]()
    assert view.ZoomFactor == 0.8
    set_zoom(None, 125)
    set_zoom(types.SimpleNamespace(native=None), 125)


def test_the_wheel_is_told_once_it_rests(monkeypatch):
    monkeypatch.setattr(webview_util, "ZOOM_SETTLES", 0.05)
    view, told, done = View(), [], threading.Event()
    watch_zoom(window_with(view), lambda percent: (told.append(percent), done.set()))
    for view.ZoomFactor in (1.1, 1.25, 1.331):
        view.ZoomFactorChanged.heard[0](None, None)
    assert done.wait(5) and told == [133]


class FakeWindow:
    def __init__(self):
        self.zooms = []

    def set_zoom(self, percent):
        self.zooms.append(percent)


@pytest.fixture
def api(tmp_path):
    from codoh.config import CodohConfig

    made = CodohApi.__new__(CodohApi)
    made._cfg, made._window, made._zoom = CodohConfig(app_dir=tmp_path), FakeWindow(), 0
    fed = []
    made._state = types.SimpleNamespace(feed=lambda *event: fed.append(event), fed=fed)
    made._bus = Bus()
    return made


def test_the_size_is_kept_and_the_window_follows(api, tmp_path):
    assert api.text_percent() == 100
    assert [api.text_size(1), api.text_size(1), api.text_size(-1)] == [110, 125, 110]
    assert api._window.zooms == [110, 125, 110]
    kept = json.loads((tmp_path / "layout.json").read_text(encoding="utf-8"))
    assert kept["places"] == {"look": {"options": {"text": "110"}}}
    assert api._state.fed[-1][0] == "layout"  # Settings shows it
    assert api.text_size(0) == 100 and api._window.zooms[-1] == 100
    assert "look" not in LayoutStore.of(tmp_path).places()


def test_the_wheels_size_is_kept_without_being_set_again(api):
    api.text_turned(133)
    assert api.text_percent() == 133 and api._window.zooms == []
    api.layout_save("look", None)  # "Reset everything"
    assert api._window.zooms == [100]


def test_by_voice(api):
    assert self_layout.do(api._layout(), "text | look | up") == (True, "")
    assert api.text_percent() == 110 == api._window.zooms[-1]
    assert self_layout.do(api._layout(), "text | look | 150")[0] and api.text_percent() == 150
    assert "- look: text (80 %, 90 %" in self_layout.for_ai()


def test_a_strange_size_in_the_file_is_the_usual_one(api):
    for strange in ("big", "0", "9000", "-5"):
        api._layout().save("look", {"options": {"text": strange}})
        assert api.text_percent() == 100
