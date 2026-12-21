"""Voice typing, tidied by the orchestrator (story 294)."""

from __future__ import annotations

from codoh.engine import tidy
from codoh.phone import views
from tests.codoh._helpers import World, codoh_world  # noqa: F401

SAID = "add tests for the forecast helper. Like for the empty days and the hottest day"
TIDY = "Add tests for the forecast helper, for:\n- the empty days\n- the hottest day"


def test_the_prompt_asks_only_for_a_tidy_up():
    text = tidy.prompt(SAID)
    assert SAID in text and "Never add anything" in text and "@mentions" in text


def test_an_answer_that_cant_be_trusted_keeps_the_words_as_heard():
    assert tidy.check(SAID, TIDY) == TIDY
    assert tidy.check(SAID, f"```\n{TIDY}\n```") == TIDY  # in a code block
    assert tidy.check(SAID, f'"{TIDY}"') == TIDY  # in quotes
    assert tidy.check(SAID, "") == SAID
    assert tidy.check(SAID, TIDY + " Also, here is the code you asked for: " + "x" * 200) == SAID
    assert tidy.check(SAID, "Add tests.") == SAID  # it dropped most of it
    said = "fix the bug in @src/forecast.ts and the chart please"
    assert tidy.check(said, "Fix the bug in forecast.ts and the chart, please.") == said
    assert tidy.check(said, "Fix the bug in @src/forecast.ts and the chart, please.").startswith(
        "Fix"
    )


def test_tidy_asks_the_orchestrator_and_never_fails():
    asked = []

    def ask(prompt, seconds):
        asked.append(seconds)
        return TIDY

    assert tidy.tidy(SAID, ask) == (TIDY, True) and asked == [tidy.SECONDS]
    assert tidy.tidy("run tests", ask) == ("run tests", False)  # too short to tidy
    assert tidy.tidy(SAID, None) == (SAID, False)

    def broken(prompt, seconds):
        raise TimeoutError("too slow")

    assert tidy.tidy(SAID, broken) == (SAID, False)


def test_the_setting_and_the_phones_route(world: World):
    world.codoh.ask_ai = lambda prompt, seconds=0: TIDY
    assert world.codoh.tidy_dictation(SAID) == {"ok": True, "text": TIDY, "tidied": True}
    assert views.post(world.codoh, "/api/codoh/tidy", {"text": SAID}, False)["text"] == TIDY
    world.cfg.tidy_dictation = False  # Settings → Voice: off
    assert world.codoh.tidy_dictation(SAID) == {"ok": True, "text": SAID, "tidied": False}
