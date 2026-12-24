"""Antigravity's screen, read (codoh/engine/agy_screen.py). The screens are made up after real
ones of Antigravity CLI 1.6.4."""

import base64

from abdoh_core.screen import Screen
from codoh.engine import agy_screen as agy
from codoh.engine import cloud

RULE = "─" * 50


def screen(text: str, report: str = "") -> Screen:
    made = Screen(100, 40)
    lines = text.replace("\n", "\r\n")
    made.feed(f"{lines}{f'{chr(27)}]7501;{report}{chr(7)}' if report else ''}".encode())
    return made


CREATE = f"""● Create(notes.txt)

Create file
{RULE}
  C:\\work\\notes.txt  +2
  1  +  hi
  2  +  there

  Allow creation of this file?

› 1. Yes, allow creation
  2. No (tell the agent what to do instead)

↑/↓ Navigate · enter Confirm"""
ASK = f"""Question
{RULE}
  Question 2/2: Which size would you like, for a shirt that
  is worn over another one?

  1. S
› 2. M
  3. Write-in...

↑/↓ Navigate · enter Submit"""
TICKS = f"""Question
{RULE}
  Question 1/2: Which colours?

  1. [x] Red
› 2. [ ] Blue
  3. [ ] Write-in...

↑/↓ Navigate · space Toggle · enter Submit"""


def test_a_permission():
    asked = agy.question(screen(CREATE, "state=blocked:kind=permission"))
    assert (asked.kind, asked.title, asked.text) == (
        "permission", "Create file", "Allow creation of this file?")  # fmt: skip
    assert asked.yes() == 1 and asked.no() == 2 and asked.at == 1 and not asked.many
    card = cloud.asked_event("a", asked)
    assert card["tool"] == "Write" and card["input"]["file_path"] == "C:\\work\\notes.txt"
    assert card["input"]["diff"] == "+  hi\n+  there"


def test_questions_with_one_and_with_several_answers():
    one = agy.question(screen(ASK))  # (a version that reports nothing)
    assert one.kind == "question" and one.at == 2 and one.write_in() == 3
    assert one.text == "Which size would you like, for a shirt that is worn over another one?"
    several = agy.question(screen(TICKS))
    assert several.many and several.ticked == [1] and several.options[:2] == ["Red", "Blue"]
    [shown] = cloud.asked_event("a", several)["input"]["questions"]
    assert shown["multiSelect"] and [o["label"] for o in shown["options"]] == ["Red", "Blue"]


def test_a_numbered_list_in_an_answer_is_no_question():
    text = f"  I did:\n\n  1. This\n  2. That\n{RULE}\n>\n{RULE}\n? for shortcuts"
    assert agy.question(screen(text)) is None and agy.state(screen(text)) == agy.IDLE
    # also when a hint stands under the box
    assert agy.question(screen(f"  1. This\n{RULE}\n>\n{RULE}\n↑/↓ Navigate")) is None


def test_its_state():
    idle = f"{RULE}\n>\n{RULE}\n? for shortcuts"
    for report, text, state in (
        ("state=working", idle, agy.WORKING),
        ("state=blocked:kind=question", idle, agy.ASKS),
        ("state=done", idle, agy.DONE),
        ("state=error", idle, agy.DONE),
        ("", idle, agy.IDLE),
        ("", CREATE, agy.ASKS),
        ("", idle.replace("? for shortcuts", "esc to cancel"), agy.WORKING),
        ("", "", ""),
    ):
        assert agy.state(screen(text, report)) == state, (report, state)
    words = base64.b64encode(b"Fix: the app").decode().rstrip("=")
    assert agy.report(screen("", f"state=done:title={words}"))["title"] == "Fix: the app"
    assert agy.report(screen("", "state=done:msg=%%%"))["state"] == "done"


def test_its_last_words_and_what_went_wrong():
    talk = (
        f"▄▀▀▄  Antigravity\n> Fix it\n{RULE}\n● Edited app.py\n  ⎿  1 line\n\n  I did:\n  • this"
    )
    foot = f"\n{RULE}\n>\n{RULE}\n? for shortcuts"
    assert agy.said(screen(talk + foot)) == "I did:\n- this" and agy.problem(screen(talk)) == ""
    assert agy.said(screen(f"▄▀▀▄  Antigravity\n ▀▀  Gemini{foot}")) == ""
    wrong = "⚠ Send Message Error\n  ⎿  Reached the limit of 5 running environments; wait"
    assert agy.problem(screen(wrong + foot)).startswith("Send Message Error: Reached the limit")
    assert cloud.agy_problem(agy.problem(screen(wrong + foot))) == cloud.AGY_FULL


def keys(text: str, wanted: dict, *after: str) -> list[str]:
    """The keys for an answer; `after`: the screen after each of them."""
    pressed: list[str] = []
    for shown in (text, *after):
        pressed.append(agy.next_key(agy.question(screen(shown)), wanted, pressed))
    return pressed


def test_the_keys_for_an_answer():
    assert keys(CREATE, {"pick": 2}) == ["2"]
    assert keys(CREATE, {"pick": 1}, CREATE) == ["1", "\r"]  # the number only moved there
    assert keys(CREATE, {"skip": True}) == ["\x1b"]
    ticked = TICKS.replace("2. [ ]", "2. [x]")
    assert keys(TICKS, {"ticks": [1, 2], "write": ""}, ticked) == ["2", "\r"]
    field = ASK.replace("↑/↓", "  Your answer:\n  {}\n\n↑/↓")
    shown = (field.format(""), field.format("Large please"))
    assert keys(ASK, {"write": "Large  please"}, *shown) == ["3", "Large please", "\r"]
    # a number that does nothing: the arrows
    assert agy.next_key(agy.question(screen(CREATE)), {"pick": 2}, ["2", "2"]) == "\x1b[B"


def test_your_answer_as_what_to_choose():
    one, several = agy.question(screen(ASK)), agy.question(screen(TICKS))
    assert cloud.picked(one, "S") == {"pick": 1} and cloud.picked(one, "XL") == {"write": "XL"}
    assert cloud.picked(several, "Blue, Red") == {"ticks": [1, 2], "write": ""}
    assert cloud.picked(several, "Red, dark green") == {"ticks": [1], "write": "dark green"}


def test_its_overview():
    listed = screen(
        "Remote\n› ● Fix the app            2m  │ ...\n  ○ Create a launch vide…    now"
    )
    assert agy.rows(listed) == [("Fix the app", True), ("Create a launch vide…", False)]
    assert not agy.folded(listed) and agy.folded(screen("› ▸ Remote (3)"))
    assert agy.same_title("Create a launch vide…", "Create a launch video for the app")
    assert not agy.same_title("Fix…", "Fix the app") and not agy.same_title("Fix", "Fix the app")
