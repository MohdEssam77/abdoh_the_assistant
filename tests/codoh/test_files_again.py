"""A message's photos and files go with it wherever it goes again: another plan, Try again,
Edit from here, every step of a plan."""

from __future__ import annotations

from codoh.engine import attachments
from tests.codoh._helpers import codoh_world, items_of  # noqa: F401

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40


def with_files(world, cid: str) -> list[dict]:
    """A pasted photo and a project file, as the page attaches them."""
    (world.project / "notes.md").write_text("# Notes", encoding="utf-8")
    photo = attachments.save_bytes(world.codoh.store.root, cid, "screen.png", PNG, "image/png")
    return [photo, world.codoh.attach_project_file(cid, "notes.md")["attachment"]]


def got(sent) -> tuple[str, list[str]]:
    """What an agent was sent: (its words, the names of its images)."""
    text, images = sent if isinstance(sent, tuple) else (sent, [])
    return text, [i["name"] for i in images]


def test_the_next_plan_gets_the_files_too_when_a_limit_is_reached(world):
    world.chatgpt = True
    cid = world.new_chat()
    assert world.codoh.send(cid, "@opus match this design", attachments=with_files(world, cid))[
        "ok"
    ]
    claude = world.engines[-1]
    claude.on_event({"type": "done", "error": "You hit your limit.", "limit": True,
                     "resets_at": world.clock.now + 3600})  # fmt: skip
    codex = world.engines[-1]
    assert codex.agent == "codex"
    text, images = got(codex.sent[-1])
    told = text.split("\n\n")
    assert "match this design" in told  # the words themselves, without the model's name
    assert "notes.md" in told[-1] and images == ["screen.png"]
