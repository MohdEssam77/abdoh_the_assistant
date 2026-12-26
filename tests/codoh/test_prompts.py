"""Saved prompts (ABDOH_EPIC_27.md): kept in one file, changed, undone, in a backup, and what
prompts.js makes of the {words in braces}."""

import json
import shutil
import subprocess

import pytest

from abdoh_core.undo import Undos
from abdoh_core.web import SHARED_WEB_DIR
from codoh.engine.prompts import SavedPrompts
from codoh.phone import views
from tests.codoh._helpers import codoh_world  # noqa: F401


@pytest.fixture
def mine(tmp_path):
    return SavedPrompts(tmp_path / "prompts.json", Undos())


def names(prompts):
    return [p["name"] for p in prompts.all()]


def test_saved_changed_and_deleted_with_undo(mine):
    first = mine.save({"name": " /Review  it ", "text": "Look at {what}.\r\nThen stop. "})["prompt"]
    assert (first["name"], first["text"]) == ("Review it", "Look at {what}.\nThen stop.")
    mine.save({"text": "Say what this project does and how"})  # no name: its first words
    assert names(mine) == ["Review it", "Say what this project does"]
    mine.save({**first, "name": "Check"})
    assert names(mine) == ["Check", "Say what this project does"]
    before = mine.path.read_bytes()
    gone = mine.delete(first["id"])
    assert names(mine) == ["Say what this project does"]
    assert mine._undos.undo(gone["undo"]) == {"ok": True} and mine.path.read_bytes() == before
    gone = mine.delete(first["id"])
    mine.save({"name": "New", "text": "x"})  # changed since: only the deleted one comes back
    assert mine._undos.undo(gone["undo"])["ok"]
    assert names(mine) == ["Check", "New", "Say what this project does"]
    assert not mine.delete("nope")["ok"]


def test_no_text_or_a_name_thats_taken(mine):
    assert not mine.save({"name": "Empty", "text": "  "})["ok"]
    assert not mine.save(None)["ok"]
    assert mine.save({"name": "Tests", "text": "a"})["ok"]
    assert "already" in mine.save({"name": "tests", "text": "b"})["error"]
    assert mine.save({"name": "tests", "text": "b", "project": "C:\\code\\x"})["ok"]


def test_a_damaged_file_gives_none_and_is_kept(mine):
    mine.path.write_text("{ not json")
    assert mine.all() == []
    mine.save({"name": "One", "text": "a"})
    assert [p.read_text() for p in mine.path.parent.glob("*.damaged-*")] == ["{ not json"]


def test_from_a_backup(mine):
    mine.save({"name": "One", "text": "mine"})
    came = [{"name": "One", "text": "theirs"}, {"name": "Two", "text": "b"}, "junk", {"text": ""}]
    assert mine.load(came, False) == 1
    assert [(p["name"], p["text"]) for p in mine.all()] == [("One", "mine"), ("Two", "b")]
    assert mine.load(came, True) == 2
    assert [p["text"] for p in mine.all()] == ["theirs", "b"]
    mine.save({"name": "Here", "text": "x", "project": "C:\\code"})
    assert {"name": "Here", "text": "x"} in mine.for_backup()  # no folder of this PC
    mine.load(mine.for_backup(), True)
    assert [p["project"] for p in mine.all()] == ["C:\\code", "", ""]


def test_on_the_phone(world):  # noqa: F811
    codoh = world.codoh
    saved = views.post(codoh, "/api/codoh/prompt", {"prompt": {"name": "A", "text": "b"}}, False)
    listed = views.get(codoh, "/api/codoh/prompts", {}, False)["prompts"]
    assert listed == [saved["prompt"]]
    gone = views.post(codoh, "/api/codoh/prompt", {"delete": listed[0]["id"]}, False)
    assert views.post(codoh, "/api/codoh/undelete", {"undo": gone["undo"]}, False)["ok"]
    assert views.get(codoh, "/api/codoh/prompts", {}, False)["prompts"] == listed


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")
def test_the_words_in_braces():
    script = """
const PR = require(process.argv[1]);
const text = 'Fix {the file} and {Über-Test} in {the file}, not {"a": 1}, ${name}, { x } or {}.';
const names = PR.blanks(text), found = [];
for (let at = 0, n; (n = PR.next(text, names, at)); at = n.end)
  found.push(text.slice(n.start, n.end));
const all = [{ name: "a", project: "" }, { name: "b", project: "C:\\\\Code\\\\X" },
  { name: "c", project: "C:/other" }];
console.log(JSON.stringify([names, found, PR.fill("{a} {b} {a}", { a: "1" }),
  PR.forFolder(all, "c:/code/x/").map((p) => p.name)]));
"""
    done = subprocess.run(["node", "-e", script, str(SHARED_WEB_DIR / "prompts.js")],
                          capture_output=True, text=True, encoding="utf-8", timeout=60)  # fmt: skip
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == [
        ["the file", "Über-Test"], ["{the file}", "{Über-Test}", "{the file}"], "1 {b} 1",
        ["b", "a"],
    ]  # fmt: skip
