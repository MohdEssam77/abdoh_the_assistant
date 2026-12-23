"""Tests for ``codoh.engine.attachments``, ``mentions``, and ``questions``."""

from __future__ import annotations

import base64
from pathlib import Path

from codoh.engine import attachments, mentions, questions
from tests.codoh._helpers import codoh_world, items_of  # noqa: F401


def test_attachments_add_paste_prepare_and_cleanup(tmp_path: Path):
    store_root = tmp_path / "codoh"
    project = tmp_path / "proj"
    project.mkdir()
    doc = project / "notes.txt"
    doc.write_text("hello world", encoding="utf-8")

    entry = attachments.from_local_path(store_root, "c1", project, str(doc))
    assert entry["name"] == "notes.txt" and entry["kind"] == "file" and entry["rel"] == "notes.txt"

    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
    img_entry = attachments.save_base64(
        store_root,
        "c1",
        "shot.png",
        base64.b64encode(png_bytes).decode("ascii"),
        mime="image/png",
    )
    assert img_entry["kind"] == "image"

    prompt, images = attachments.prepare_prompt("Check these", [entry, img_entry])
    assert "notes.txt" in prompt
    assert len(images) == 1 and images[0]["mime"] == "image/png"

    assert attachments.find(store_root, "c1", img_entry["id"]) is not None
    viewed = attachments.view(Path(img_entry["path"]))
    assert viewed["ok"] and viewed["data"].startswith("data:image/png;base64,")
    attachments.cleanup_chat(store_root, "c1")
    assert not attachments.attachments_dir(store_root, "c1").exists()


def test_mentions_finds_files_folders_ranges_and_blocks_traversal(tmp_path: Path):
    (tmp_path / "src").mkdir()
    app = tmp_path / "src" / "app.py"
    app.write_text("line1\nline2\nline3\nline4\n", encoding="utf-8")

    text = "Look at @src/app.py:2-3 and @src/ plus test@example.com and @../secret.txt"
    found = mentions.find(tmp_path, text)
    assert [m["path"] for m in found] == ["src/app.py", "src/"]
    assert found[0]["start"] == 2 and found[0]["end"] == 3
    assert found[1]["kind"] == "folder"

    assert mentions.starts_with_one(tmp_path, "@src/app.py check this") is True
    assert mentions.starts_with_one(tmp_path, "@opus check this") is False

    appendix = mentions.appendix(tmp_path, text)
    assert "line2\nline3" in appendix
    assert "src/ (a folder)" in appendix


def test_a_mention_after_an_emoji_is_where_the_page_looks_for_it(tmp_path: Path):
    """JavaScript counts an emoji as two characters: the file chip was gone after one."""
    (tmp_path / "app.py").write_text("line1\n", encoding="utf-8")
    text = "👍🎉 now @app.py:1 please"
    (kept,) = mentions.for_item(mentions.find(tmp_path, text), text)
    page = text.encode("utf-16-le")  # the text as the page has it, two bytes a character
    assert page[2 * kept["at"] : 2 * (kept["at"] + kept["length"])].decode("utf-16-le") == (
        "@app.py:1"
    )
    assert (kept["path"], kept["kind"], kept["start"], kept["end"]) == ("app.py", "file", 1, 1)


def test_questions_extract_and_text_ask_flow_in_manager(world):
    raw = (
        "Before I proceed, please pick:\n"
        "```codoh-question\n"
        '{"questions": [{"question": "Database?", "header": "DB", "multiSelect": false, '
        '"options": [{"label": "SQLite (Recommended)", "description": "Local file"}, '
        '{"label": "Postgres", "description": "Server"}]}]}\n'
        "```"
    )
    cleaned, qs = questions.extract(raw)
    assert cleaned == "Before I proceed, please pick:"
    assert len(qs) == 1 and qs[0]["question"] == "Database?"
    assert "SQLite" in questions.answer_message({"Database?": "SQLite (Recommended)"})

    # End-to-end with Antigravity (a TEXT_ASK_AGENTS agent) in CodohManager.
    world.gemini = True
    cid = world.new_chat(account="gemini", model="gemini-4-neon-high")
    assert world.codoh.send(cid, "set up persistence")["ok"]
    eng = world.engines[-1]
    assert "codoh-question" in eng.sent[-1]

    eng.on_event({"type": "text", "delta": raw})
    eng.on_event({"type": "done"})
    approvals = items_of(world.codoh, cid, "approval")
    assert len(approvals) == 1
    assert approvals[0]["by_text"] is True and approvals[0]["state"] == "waiting"

    ans = world.codoh.answer(cid, approvals[0]["id"], "allow", {"Database?": "SQLite"})
    assert ans["ok"]
    assert "My answers to your questions:" in eng.sent[-1]
    assert "SQLite" in eng.sent[-1]
