"""Codoh's attachments open, replies quote part of an answer, the steps fold (ABDOH_EPIC_18.md,
stories 247-249)."""

import base64
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from test_codoh_manager import World

from codoh.engine import attachments

PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)
CODOH_JS = Path(__file__).resolve().parents[1] / "src" / "codoh" / "ui" / "web" / "codoh.js"


# ----- story 248: an attachment opens -----


def test_a_pasted_picture_and_a_text_file_are_shown(tmp_path):
    world = World(tmp_path)
    codoh, chat_id = world.codoh, world.chat()
    data = "data:image/png;base64," + base64.b64encode(PNG_1X1).decode()
    picture = codoh.attach_data(chat_id, "shot.png", data, "image/png")["attachment"]
    seen = codoh.attachment_view(chat_id, picture["id"])
    assert seen["ok"] and seen["name"] == "shot.png" and seen["kind"] == "image"
    assert seen["data"].startswith("data:image/png;base64,")
    outside = tmp_path / "notes.txt"
    outside.write_text("hello from outside", encoding="utf-8")
    note = codoh.attach_paths(chat_id, [str(outside)])["attachments"][0]
    assert codoh.attachment_view(chat_id, note["id"])["text"] == "hello from outside"


def test_only_the_chats_own_attachments_are_read(tmp_path):
    world = World(tmp_path)
    codoh, chat_id = world.codoh, world.chat()
    other = world.chat()
    data = base64.b64encode(b"secret").decode()
    att = codoh.attach_data(other, "a.txt", data, "text/plain")["attachment"]
    assert not codoh.attachment_view(chat_id, att["id"])["ok"]  # another chat's
    assert codoh.attachment_view(other, att["id"])["ok"]
    for bad in ("", "../../x", "*", "..\\a"):
        assert not codoh.attachment_view(other, bad)["ok"]
    assert not codoh.attachment_view("nope", att["id"])["ok"]


def test_a_pdf_comes_as_data_and_other_files_only_by_name(tmp_path):
    store = tmp_path / "store"
    pdf = attachments.save_bytes(store, "c1", "plan.pdf", b"%PDF-1.4 x", "application/pdf")
    assert attachments.view(Path(pdf["path"]))["data"].startswith("data:application/pdf;base64,")
    zipped = attachments.save_bytes(store, "c1", "code.zip", b"PK..", "application/zip")
    shown = attachments.view(Path(zipped["path"]))
    assert shown["name"] == "code.zip" and "data" not in shown and "text" not in shown


# ----- stories 247 and 249: the page's helpers, run in Node -----


def _functions(*names: str) -> str:
    source = CODOH_JS.read_text(encoding="utf-8")
    found = []
    for name in names:
        match = re.search(rf"\n  function {name}\(.*?\n  }}\n", source, re.S)
        assert match, name
        found.append(match.group(0))
    return "const QUOTE_CHARS = 1500;\n" + "\n".join(found)


def node(script: str):
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")
def test_a_reply_goes_with_its_quote_first_and_comes_back_apart():
    got = node(
        _functions("quoted", "withQuote", "splitQuote")
        + """
const sent = withQuote("Yes, add that test", "a day where\\nevery hour is missing");
const atFirst = withQuote("@opus add it", "the empty day");
console.log(JSON.stringify({
  sent, again: withQuote(sent, "a day where\\nevery hour is missing"),
  split: splitQuote(sent), atFirst, plain: splitQuote("no quote here"),
}));
"""
    )
    assert got["sent"] == "> a day where\n> every hour is missing\n\nYes, add that test"
    assert got["again"] == got["sent"]  # a resend doesn't quote twice
    assert got["split"]["quote"] == "a day where\nevery hour is missing"
    assert got["split"]["rest"] == "Yes, add that test"
    assert got["split"]["offset"] == len(got["sent"]) - len("Yes, add that test")
    assert got["atFirst"] == "@opus add it\n\n> the empty day"  # the model's name stays first
    assert got["plain"] == {"quote": "", "rest": "no quote here", "offset": 0}


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")
def test_folded_steps_say_what_was_done():
    source = CODOH_JS.read_text(encoding="utf-8")
    words = re.search(r"\n  const STEP_WORDS = \{.*?\n  \};\n", source, re.S).group(0)
    got = node(
        words
        + _functions("stepsSummary")
        + """
const t = (kind) => ({ dataset: { kind } });
console.log(JSON.stringify([
  stepsSummary([t("command"), t("command"), t("edit"), t("read")]),
  stepsSummary([t("search"), t("search"), t("todo")]),
  stepsSummary([]),
]));
"""
    )
    assert got == ["Ran 2 commands, edited 1 file, read 1 file",
                   "Searched 2 times, updated the plan", "Steps"]  # fmt: skip


# ----- story 250: questions with choices from agents without a question tool -----


QUESTION_REPLY = """I can do it two ways.

```codoh-question
{"questions": [{"question": "Where should the cache live?", "header": "Cache",
  "options": [{"label": "In memory (Recommended)", "description": "Simple"},
              {"label": "On disk", "description": "Survives a restart"}]}]}
```"""


def test_opencode_is_told_once_how_to_ask_and_its_question_becomes_a_card(tmp_path):
    from test_codoh_manager import openrouter_world

    from codoh.engine.questions import INSTRUCTION

    world = openrouter_world(tmp_path)
    codoh = world.codoh
    chat_id = codoh.new_chat(str(world.folder), account="openrouter",
                             model="qwen/qwen4-coder")["chat"]["id"]  # fmt: skip
    assert codoh.send(chat_id, "add a cache")["ok"]
    engine = world.engines[-1]
    assert engine.sent[0].endswith(INSTRUCTION)
    engine.on_event({"type": "text", "delta": QUESTION_REPLY})
    engine.on_event({"type": "done", "ok": True, "seconds": 2})
    found = codoh.chat(chat_id)["items"]
    answer = [i for i in found if i["kind"] == "assistant"][-1]
    assert answer["text"] == "I can do it two ways."  # the block left the answer
    card = [i for i in found if i["kind"] == "approval"][-1]
    assert card["state"] == "waiting" and card["tool"] == "AskUserQuestion"
    assert card["input"]["questions"][0]["options"][0]["label"] == "In memory (Recommended)"
    done = codoh.answer(chat_id, card["id"], "allow", {"Where should the cache live?": "On disk"})
    assert done["ok"]
    assert (
        engine.sent[-1] == "My answers to your questions:\n- Where should the cache live?: On disk"
    )
    assert INSTRUCTION not in engine.sent[-1]  # told once
    said = [i for i in codoh.chat(chat_id)["items"] if i["kind"] == "user"][-1]
    assert said["answer_to"] == card["id"]  # the page hides it: the card shows the answers
    assert codoh.answer(chat_id, card["id"], "allow", {"x": "y"})["ok"] is False


def test_a_broken_or_missing_block_leaves_the_reply_as_it_was():
    from codoh.engine.questions import extract

    assert extract("plain reply") == ("plain reply", [])
    broken = "Hm.\n```codoh-question\n{not json\n```"
    assert extract(broken) == (broken, [])
    text, questions = extract(QUESTION_REPLY)
    assert text == "I can do it two ways." and questions[0]["header"] == "Cache"
