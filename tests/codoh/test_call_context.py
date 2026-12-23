"""A call knows the chat it's about (ABDOH_EPIC_25.md, story 318B): the whole conversation, the
code changes and what runs, within a budget; a file read on the call stays in the folder."""

import shutil
import subprocess
import sys

import pytest

from codoh.engine import call_context
from codoh.engine.calls import CallBrain
from tests.codoh._helpers import codoh_world  # noqa: F401  (the "world" fixture)


def chat_with_turns(world, turns=30):
    cid = world.new_chat()
    chat = world.codoh._chat(cid)
    for n in range(turns):
        chat.add("user", text=f"Question number {n}: please look at module {n}")
        chat.add("assistant", text=f"Answer {n}: " + "it is fine. " * 40, by={"agent": "claude"})
        chat.add("tool", title=f"Read src/module_{n}.py", status="done")
    return cid, chat


def test_the_whole_conversation_fits_with_its_first_and_last_words(world):
    cid, chat = chat_with_turns(world)
    chat.add("assistant", text="X" * 2_000_000, by={"agent": "claude"})  # a huge reply: cut
    text = world.codoh.call_context(cid)
    assert "Question number 0" in text  # the start is kept
    assert "Question number 29" in text and "Read src/module_29.py" in text
    assert len(text) < call_context.BUDGET + 20_000
    assert "X" * 1000 in text  # the newest reply is there (cut, not dropped)


def test_the_code_changes_are_in_it(world, tmp_path):
    if shutil.which("git") is None:
        pytest.skip("git isn't installed")
    folder = world.project
    run = lambda *a: subprocess.run(["git", "-C", str(folder), *a], check=True,  # noqa: E731
                                    capture_output=True)  # fmt: skip
    run("init", "-q", "-b", "main")
    run("config", "user.email", "t@example.com")
    run("config", "user.name", "T")
    (folder / "login.py").write_text("def login():\n    return False\n", encoding="utf-8")
    run("add", "login.py")
    run("commit", "-q", "-m", "first login")
    (folder / "login.py").write_text(
        "def login():\n    return check_password()\n", encoding="utf-8"
    )
    cid, _ = chat_with_turns(world, 2)
    text = world.codoh.call_context(cid)
    assert "Uncommitted now: login.py" in text
    assert "+    return check_password()" in text  # the diff itself
    assert "first login" in text  # the latest commits


def test_reading_a_file_stays_in_the_folder_and_never_reads_keys(tmp_path):
    (tmp_path / "app.py").write_text("print('hi')\n", encoding="utf-8")
    (tmp_path / ".env").write_text("KEY=secret\n", encoding="utf-8")
    assert "print('hi')" in call_context.read(tmp_path, "app.py")
    assert "secret" not in call_context.read(tmp_path, ".env")
    assert "no file" in call_context.read(tmp_path, "../outside.txt")


def test_a_call_reads_no_pictures_and_only_the_beginning_of_a_huge_file(tmp_path, monkeypatch):
    from codoh.engine import workspace

    monkeypatch.setattr(workspace, "MAX_PREVIEW_BYTES", 100_000)
    (tmp_path / "shot.png").write_bytes(b"\x89PNG\0\0" + bytes(range(256)) * 40)
    (tmp_path / "all.log").write_text("a line of the log\n" * 60_000, encoding="utf-8")
    assert call_context.read(tmp_path, "shot.png") == "shot.png isn't a text."
    said = call_context.read(tmp_path, "all.log")
    assert said.startswith("all.log:\na line of the log\n") and said.endswith("[… cut …]")


@pytest.mark.skipif(sys.platform != "win32", reason="junctions are Windows'")
def test_a_call_reads_files_in_a_folder_behind_a_link(tmp_path):
    import _winapi

    (tmp_path / "real").mkdir()
    (tmp_path / "real" / "app.py").write_text("print('hi')\n", encoding="utf-8")
    _winapi.CreateJunction(str(tmp_path / "real"), str(tmp_path / "linked"))
    assert "print('hi')" in call_context.read(tmp_path / "linked", "app.py")


def test_the_call_answers_from_its_chat_and_follows_the_page(world):
    first, _ = chat_with_turns(world, 3)
    second = world.new_chat()
    world.codoh._chat(second).add("user", text="Make the header blue")
    asked = []
    showing = {"id": first}

    def ask(prompt, seconds=0):
        asked.append(prompt)
        return "It looked at module 0 first."

    brain = CallBrain(world.codoh, ask, chat=lambda: showing["id"])
    reply = brain.respond("what did I ask it at the start?")
    assert "Question number 0" in asked[-1] and "Answer from it" in asked[-1]
    assert reply.text == "It looked at module 0 first."
    showing["id"] = second  # the user opened another chat during the call
    reply = brain.respond("and this one?")
    assert reply.text.startswith("Now on ") and "Make the header blue" in asked[-1]


def test_the_call_reads_a_file_it_was_asked_about(world):
    cid, _ = chat_with_turns(world, 1)
    (world.project / "notes.md").write_text("The deadline is Friday.\n", encoding="utf-8")
    answers = iter(["ACTION: read | notes.md", "The deadline is Friday."])
    asked = []

    def ask(prompt, seconds=0):
        asked.append(prompt)
        return next(answers)

    brain = CallBrain(world.codoh, ask, chat=lambda: cid)
    assert brain.respond("what does the notes file say?").text == "The deadline is Friday."
    assert "The deadline is Friday." in asked[-1] and len(asked) == 2
