"""The message box's Improve button (codoh/engine/improve.py)."""

from codoh.engine import improve as I
from tests.codoh._helpers import World, codoh_world  # noqa: F401

RAW = (
    "hey so can you look at src/forecast.ts line 18 and maybe the chart too, it takes 180 ms, "
    "and @README.md should say it"
)
GOOD = (
    "1. Look at line 18 of src/forecast.ts, and maybe the chart too: it takes 180 ms.\n"
    "2. Say so in @README.md."
)


def test_the_prompt_is_written_again():
    asked = []
    got = I.improve(RAW, lambda p, s: asked.append(p) or f"```\n{GOOD}\n```", "Project: web", "NaN")
    assert got == {"ok": True, "text": GOOD}
    assert RAW in asked[0] and "Project: web" in asked[0] and "NaN" in asked[0]


def test_what_was_left_out_is_asked_for_once_more():
    asked = []

    def ai(prompt, seconds):
        asked.append(prompt)
        return "Look at the forecast." if len(asked) == 1 else GOOD

    assert I.improve(RAW, ai)["text"] == GOOD
    assert "src/forecast.ts" in asked[1].rsplit("left these out", 1)[1]
    lost = I.improve(RAW, lambda p, s: "Look at the forecast.")
    assert lost == {"ok": False, "error": I.LOST}


def test_a_long_prompt_is_not_summed_up():
    raw = " ".join(f"please make part {w} better" for w in "abcdefghijklmno")
    assert I.improve(raw, lambda p, s: "Make all the parts better.")["error"] == I.LOST


def test_what_has_to_stay():
    raw = "1. use `npm ci`, see https://a.b/c?d=1, set userName and max_size to 3.5"
    assert I.missing(raw, "") == ["`npm ci`", "https://a.b/c?d=1", "userName", "max_size", "3.5"]


def test_without_an_ai_the_prompt_stays():
    def broken(prompt, seconds):
        raise TimeoutError

    assert I.improve(RAW, None)["error"] == I.FAILED
    assert I.improve(RAW, broken)["error"] == I.FAILED
    assert I.improve("fix it", broken)["error"] == I.SHORT


def test_the_manager_asks_its_orchestrator(world: World):
    world.codoh.ask_ai = lambda prompt, seconds=0: GOOD
    assert world.codoh.improve_prompt(RAW)["text"] == GOOD
