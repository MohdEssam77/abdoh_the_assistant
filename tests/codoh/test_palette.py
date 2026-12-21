"""Ctrl+K (story 312): a chat's last reply is in its summary, for the search."""

from __future__ import annotations

from tests.codoh._helpers import codoh_world  # noqa: F401


def test_a_chats_summary_has_the_start_of_its_last_reply(world):
    cid = world.new_chat()
    assert world.codoh.chat(cid)["chat"]["last"] == ""
    assert world.codoh.send(cid, "fix it")["ok"]
    eng = world.engines[-1]
    eng.on_event({"type": "text", "delta": "Fixed:\n\n  the **NaN** days.  " + "x" * 300})
    eng.on_event({"type": "done", "ok": True})
    last = next(c for c in world.codoh.state()["chats"] if c["id"] == cid)["last"]
    assert last.startswith("Fixed: the **NaN** days. x") and len(last) == 160
