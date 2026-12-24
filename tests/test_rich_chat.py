"""Story 188: outside a role, what the AI shows (tables, math, code, drawings, charts) goes into
the home page's chat; a role's board stays on the Act as page."""

import json

from test_board import node_board
from test_keep_listening import make_daemon

from abdoh.claude.brain import system_prompt
from abdoh.config import Config
from abdoh.day_chat import CARD_MARK
from abdoh.ui.api import UiState


def chart(spec: dict):
    return node_board(f"done(B.chartModel({json.dumps(spec)}));")


def marks(model, tag):
    return [item for item in model["items"] if item["tag"] == tag]


# ----- charts -----


def test_a_bar_chart_has_a_bar_and_a_tooltip_for_each_number():
    model = chart({"type": "bar", "labels": ["Docker", "Temp"], "series": [{"values": [91, 15]}]})
    bars = [p for p in marks(model, "path") if "title" in p]
    assert [b["title"] for b in bars] == ["Docker: 91", "Temp: 15"]
    assert {b["attrs"]["fill"] for b in bars} == {"#257de0"}  # one series, one colour


def test_one_series_has_no_legend_two_have_one():
    one = chart({"labels": ["a", "b"], "series": [{"name": "GB", "values": [1, 2]}]})
    two = chart(
        {
            "type": "line",
            "labels": ["a", "b"],
            "series": [{"name": "This year", "values": [1, 2]}, {"name": "Last", "values": [2, 1]}],
        }
    )
    texts = lambda m: [t["text"] for t in marks(m, "text")]  # noqa: E731
    assert "GB" not in texts(one)
    assert "This year" in texts(two) and "Last" in texts(two)
    assert len(marks(two, "polyline")) == 2
    assert [c["attrs"]["fill"] for c in marks(two, "circle")][::2] == ["#257de0", "#f47230"]


def test_a_pie_is_a_donut_with_shares():
    model = chart({"type": "pie", "labels": ["A", "B"], "series": [{"values": [3, 1]}]})
    slices = [p["title"] for p in marks(model, "path")]
    assert slices == ["A: 3 (75%)", "B: 1 (25%)"]


def test_a_chart_without_numbers_says_so():
    out = node_board(
        "try { B.chartModel({labels: ['a']}); done('drawn'); } catch (e) { done(e.message); }"
    )
    assert "series" in out


def test_chart_is_a_drawing_the_board_knows():
    assert node_board("done(B.DRAWINGS.chart);") == "chart"


# ----- the daemon -----


def test_without_a_role_it_shows_in_the_home_chat(tmp_path):
    daemon, bus = make_daemon(tmp_path)
    daemon._pause = lambda seconds: None
    daemon.router.on_board(1, "| a | b |")
    daemon.router.on_board(1, "| a | b |\n|---|---|")  # it grows: not shown again
    events = bus.pending_events()
    assert ("chat_card", {"id": 1, "text": "| a | b |"}) in events
    assert ("page", "home") in events
    assert [kind for kind, _ in events].count("show") == 1
    assert not [kind for kind, _ in events if kind == "board"]


def test_with_a_role_it_stays_on_the_board(tmp_path):
    daemon, bus = make_daemon(tmp_path)
    daemon._pause = lambda seconds: None
    daemon.acting.start("Math teacher")
    bus.pending_events()
    daemon.router.on_board(1, "x = 4")
    events = bus.pending_events()
    assert ("board", {"id": 1, "text": "x = 4"}) in events and ("page", "roles") in events
    assert not [kind for kind, _ in events if kind == "chat_card"]


# ----- the window's history -----


def test_a_card_is_kept_in_the_history_and_replaced_while_it_grows():
    state = UiState()
    state.feed("history", "You: how full is my disk?")
    state.feed("chat_card", {"id": 4, "text": "## Disk"})
    state.feed("history", "Abdoh: Mostly Docker.")
    state.feed("chat_card", {"id": 4, "text": "## Disk\n91 GB"})
    assert state.snapshot()["history"] == [
        "You: how full is my disk?",
        f"{CARD_MARK}4\x00## Disk\n91 GB",
        "Abdoh: Mostly Docker.",
    ]


def test_the_prompt_teaches_charts():
    prompt = system_prompt(Config())
    assert "```chart" in prompt and '"series": [{"name": "GB"' in prompt
