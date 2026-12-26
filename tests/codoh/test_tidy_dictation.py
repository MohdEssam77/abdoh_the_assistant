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
    assert "What the chat is about" not in text
    assert "Files: login.py" in tidy.prompt(SAID, "Files: login.py")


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

    assert tidy.tidy(SAID, ask) == (TIDY, True) and asked == [tidy.seconds(SAID)]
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


def test_what_was_said_twice_or_taken_back_may_go():
    said = (
        "I want you to add a dark mode to the settings page. I want you to add a dark mode to the "
        "settings page and tell me tell me if something fails"
    )
    once = "I want you to add a dark mode to the settings page, and tell me if something fails."
    assert tidy.check(said, once) == once
    said = "Rename utils to helpers. No wait, call it tools. Scratch that about the imports before"
    assert tidy.check(said, "Rename utils to tools.") == "Rename utils to tools."
    long = " ".join(f"please check module{chr(97 + n)}name" for n in range(24))
    assert tidy.check(long, long[: len(long) // 2]) == long  # half of the requests are gone
    assert tidy.check(SAID, "Sure, everything works already, nothing left to improve.") == SAID


def test_the_users_own_line_breaks_stay():
    said = "first fix the login\nthen the signup page\n\nand write a test"
    asked = tidy.prompt(said)
    assert "first fix the login <br> then the signup page <br> and write a test" in asked
    good = "First fix the login.\nThen the signup page.\n\nAnd write a test."
    for answer in (
        "First fix the login. <br> Then the signup page. <br> And write a test.",
        "First fix the login. <br>\nThen the signup page.\n<br>\nAnd write a test.",
        good,  # it made real ones of them
    ):
        assert tidy.check(said, answer) == good
    assert tidy.check(said, "First fix the login, then signup. <br> And write a test.") == said


def test_a_long_message_gets_more_time():
    assert tidy.seconds("a few words") < 9 < tidy.seconds("word " * 200) <= tidy.LONGEST
    assert tidy.seconds("word " * 5000) == tidy.LONGEST


def test_the_chat_tells_which_word_was_meant(world: World):
    asked = []
    world.codoh.ask_ai = lambda prompt, seconds=0: asked.append(prompt) or TIDY
    chat = world.new_chat()
    world.codoh.send(chat, "Where does the forecast come from?")
    world.engines[-1].on_event({"type": "text", "delta": "From the WeatherSource class."})
    world.engines[-1].on_event({"type": "done"})
    asked.clear()
    views.post(world.codoh, "/api/codoh/tidy", {"text": SAID, "id": chat}, False)
    assert "Project: project" in asked[0] and "WeatherSource" in asked[0]
    assert "From the WeatherSource class." not in asked[0]  # its words, not its sentences
    world.codoh.tidy_dictation(SAID, "gone")  # no such chat: without
    assert "What the chat is about" not in asked[1]
