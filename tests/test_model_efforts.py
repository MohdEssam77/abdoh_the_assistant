"""Efforts that come as separate models fold into one model (story 292)."""

from abdoh_core.ai.agents.models import (
    closest_effort,
    effort_of,
    effort_word,
    fold_efforts,
    pick_variant,
)

LISTED = [
    {"id": "g3-low", "name": "Gemini 3 Pro (Low)", "line": "Smart"},
    {"id": "g3-high", "name": "Gemini 3 Pro (High)"},
    {"id": "neon", "name": "Gemini Neon (XHigh)"},
    {"id": "sonnet-t", "name": "Claude Sonnet 5 (Thinking)"},
    {"id": "flash", "name": "Gemini Flash"},
]


def test_a_models_efforts_fold_into_one_model():
    folded = fold_efforts(LISTED)
    names = [m["name"] for m in folded]
    assert names == ["Gemini 3 Pro", "Gemini Neon (XHigh)", "Claude Sonnet 5 (Thinking)",
                     "Gemini Flash"]  # fmt: skip
    pro = folded[0]
    assert pro["id"] == "g3-high" and pro["default_effort"] == "high"  # Auto: High
    assert pro["efforts"] == ["low", "high"] and pro["line"] == "Smart"
    assert pro["variants"] == {"low": "g3-low", "high": "g3-high"}
    assert pro["ids"] == ["g3-low", "g3-high"]
    assert folded[1]["efforts"] == []  # its effort is part of its name: nothing to pick
    assert "efforts" not in folded[2] and "efforts" not in folded[3]  # left as they were


def test_the_effort_picks_the_model_to_run():
    folded = fold_efforts(LISTED)
    assert pick_variant(folded, "g3-high", "low") == "g3-low"
    assert pick_variant(folded, "g3-low", "high") == "g3-high"
    assert pick_variant(folded, "g3-low", "max") == "g3-high"  # the nearest it has
    assert pick_variant(folded, "g3-low", "") == "g3-low"  # Auto: the model as chosen
    assert pick_variant(folded, "flash", "high") == "flash"  # not one of them
    assert effort_of(folded, "g3-low") == "low" and effort_of(folded, "flash") == ""


def test_the_nearest_effort_and_effort_words():
    assert closest_effort("medium", ["low", "high"]) == "high"  # as near: the higher one
    assert closest_effort("minimal", ["low", "high"]) == "low"
    assert closest_effort("high", []) == "" and closest_effort("", ["low"]) == ""
    assert effort_word("XHigh") == "xhigh" and effort_word("x-high") == "xhigh"
    assert effort_word("Med") == "medium" and effort_word("thinking") == ""
