"""Reply here: a small box below a part of an answer (ABDOH_EPIC_28.md, story 390)."""

import threading

import pytest

from codoh.engine import boxes, export, search
from codoh.engine.manager import summary
from codoh.phone import views
from tests.codoh._helpers import codoh_world, items_of  # noqa: F401

ONE, TWO = "11111111-aaaa", "22222222-bbbb"
QUOTE = "It uses the hourly service."


@pytest.fixture
def busy(world):
    """A chat whose agent gave an answer and works on."""
    cid = world.new_chat()
    world.codoh.configure(cid, {"model": "claude:opus", "effort": "max"})
    world.codoh.send(cid, "Fix the forecast")
    world.agent = world.engines[-1]
    world.agent.on_event({"type": "session", "id": "s1"})
    world.agent.on_event({"type": "text", "delta": f"Found it. {QUOTE}"})
    world.agent.on_event({"type": "tool", "id": "t1", "name": "Read", "input": {"file_path": "a"}})
    world.cid = cid
    world.answer = items_of(world.codoh, cid, "assistant")[0]["id"]
    # the copy answers as soon as it's asked
    world.says = ["Because the daily one has no wind."]
    make = world.codoh.runner.start

    def start(**settings):
        eng = make(**settings)
        send = eng.send

        def asked(text, images=None):
            send(text, images)
            if eng.aside:
                for piece in world.says:
                    eng.on_event({"type": "text", "delta": piece})
                eng.on_event({"type": "done", "ok": True})

        eng.send = asked
        return eng

    world.codoh.runner.start = start
    world.codoh._background = lambda work: work()
    return world


def ask(world, box=ONE, text="Why hourly?", quote=QUOTE):
    return world.codoh.box_ask(world.cid, box, text, world.answer, quote, 0)


def box_of(world, box=ONE):
    return next(i for i in items_of(world.codoh, world.cid, "thread") if i["id"] == box)


def test_the_agents_copy_answers_and_the_agent_works_on(busy):
    before = list(busy.agent.sent)
    session = dict(busy.codoh._chat(busy.cid).data["sessions"])
    assert ask(busy)["ok"]
    copy = busy.engines[-1]
    assert copy is not busy.agent and copy.fork and copy.aside
    assert copy.settings["session_id"] == "s1" and copy.settings["model"] == "opus"
    assert f"«{QUOTE}»" in copy.sent[0] and copy.sent[0].endswith("The user writes: Why hourly?")
    box = box_of(busy)
    assert (box["parent"], box["quote"], box["spot"]) == (busy.answer, QUOTE, 0)
    assert [(t["who"], t["text"]) for t in box["talk"]] == [
        ("user", "Why hourly?"), ("agent", "Because the daily one has no wind.")]  # fmt: skip
    assert busy.agent.sent == before and not busy.agent.interrupted
    assert busy.codoh._chat(busy.cid).running
    assert busy.codoh._chat(busy.cid).data["sessions"] == session


def test_one_copy_for_all_boxes_and_it_knows_which(busy):
    ask(busy)
    copy = busy.engines[-1]
    ask(busy, TWO, "And this?", "Found it.")
    ask(busy, ONE, "Is it slower?")
    assert busy.engines[-1] is copy and len(copy.sent) == 3
    assert "They write about this part of your answer: «Found it.»" in copy.sent[1]
    assert "small box" not in copy.sent[1]  # it was told once
    assert f"(Back to this part of your answer: «{QUOTE}»)" in copy.sent[2]
    assert "Why hourly?" not in copy.sent[1] + copy.sent[2]  # it heard it already
    assert len(box_of(busy)["talk"]) == 4 and len(box_of(busy, TWO)["talk"]) == 2
    chat = busy.codoh._chat(busy.cid)
    chat.box_agent.close()  # three quiet minutes
    ask(busy, ONE, "Still there?")
    assert (
        busy.engines[-1] is not copy and "Said there before:\nThey: Why" in busy.engines[-1].sent[0]
    )


def test_it_may_look_but_not_change(busy):
    ask(busy)
    copy = busy.engines[-1]
    for n, (tool, data) in enumerate([("Read", {"file_path": "a"}), ("Edit", {"file_path": "a"})]):
        copy.on_event({"type": "approval", "id": str(n), "tool": tool, "input": data})
    assert [allowed for _, allowed, _, _ in copy.answers] == [True, False]


def test_its_words_come_as_they_are_written(busy):
    seen = []
    busy.says = ["[[react:", "👍]] Because", " of the wind."]
    bump = busy.codoh._chat(busy.cid).bump

    def watch(item=None):
        if item and item.get("talk"):
            seen.append((item["talk"][-1]["text"], item["talk"][-1]["state"]))
        bump(item)

    busy.codoh._chat(busy.cid).bump = watch
    ask(busy)
    assert seen == [("", "thinking"), ("Because", "thinking"), ("Because of the wind.", "thinking"),
                    ("Because of the wind.", "done")]  # fmt: skip


def test_without_a_session_the_quick_answer_does_it(busy):
    busy.codoh._chat(busy.cid).data["sessions"] = {}
    asked = []
    busy.codoh.ask_ai = lambda prompt, seconds: asked.append(prompt) or "The hourly one has it."
    ask(busy)
    assert box_of(busy)["talk"][-1]["text"] == "The hourly one has it."
    assert f"«{QUOTE}»\nWhy hourly?" in asked[0]
    busy.codoh.ask_ai = None
    busy.codoh._side_helper = lambda *a: ""
    ask(busy, TWO)
    assert box_of(busy, TWO)["talk"][-1] | {"at": 0} == {
        "who": "agent", "text": boxes.FAILED, "state": "failed", "at": 0}  # fmt: skip


def test_a_copy_that_fails_leaves_it_to_the_quick_answer(busy):
    busy.codoh.ask_ai = lambda prompt, seconds: "Quick."
    busy.says = []
    ask(busy)
    assert box_of(busy)["talk"][-1]["text"] == "Quick."
    assert busy.engines[-1].closed and busy.codoh._chat(busy.cid).box_agent is None


def test_the_agent_hears_of_it_once_with_your_next_message(busy):
    ask(busy)
    ask(busy, ONE, "Is it slower?")
    busy.agent.on_event({"type": "done", "ok": True})
    busy.codoh.send(busy.cid, "Go on")
    told = busy.agent.sent[-1]
    assert told.startswith("Go on\n\n(Meanwhile the user talked with a copy of you")
    assert "they asked «Is it slower?» and were told:" in told and "(1 more before it)" in told
    busy.agent.on_event({"type": "done", "ok": True})
    busy.codoh.send(busy.cid, "And now?")
    assert busy.agent.sent[-1] == "And now?"


def test_do_this_hands_it_to_the_agent(busy):
    ask(busy)
    busy.agent.on_event({"type": "done", "ok": True})
    assert busy.codoh.box_do(busy.cid, ONE, "do")["ok"]
    assert busy.agent.sent[-1] == (
        f"> {QUOTE}\n\nDo this, as we said on the side:\nMe: Why hourly?\n"
        "You: Because the daily one has no wind."
    )
    assert not busy.codoh.box_do(busy.cid, ONE, "explode")["ok"]


def test_deleted_and_back(busy):
    ask(busy)
    busy.codoh.box_do(busy.cid, ONE, "delete")
    busy.agent.on_event({"type": "done", "ok": True})
    assert box_of(busy)["gone"] and not ask(busy)["ok"]
    assert boxes.news(busy.codoh._chat(busy.cid).items) == []
    busy.codoh.box_do(busy.cid, ONE, "undelete")
    assert ask(busy)["ok"] and len(box_of(busy)["talk"]) == 4


def test_only_below_an_answer(busy):
    user = items_of(busy.codoh, busy.cid, "user")[0]["id"]
    assert not busy.codoh.box_ask(busy.cid, ONE, "Hi", user)["ok"]
    assert not busy.codoh.box_ask(busy.cid, "../../x", "Hi", busy.answer)["ok"]
    assert not busy.codoh.box_ask(busy.cid, busy.answer, "Hi", busy.answer)["ok"]
    assert not ask(busy, text="  ")["ok"]


def test_a_restart_cuts_what_was_being_written(busy):
    ask(busy)
    data = busy.codoh.store.load(busy.cid)
    data["items"][-1]["talk"][-1].update(state="thinking", text="")
    busy.codoh.store.save(data)
    again = busy.make_manager()
    talk = items_of(again, busy.cid, "thread")[0]["talk"]
    assert (talk[-1]["state"], talk[-1]["text"]) == ("failed", "That answer was cut short.")
    again.close_all()


def test_a_fork_and_an_edit_keep_the_boxes_of_what_stays(busy):
    busy.agent.on_event({"type": "done", "ok": True, "uuid": "u-1"})
    busy.codoh.send(busy.cid, "Now the footer")
    busy.agent.on_event({"type": "text", "delta": "Done."})
    busy.agent.on_event({"type": "done", "ok": True, "uuid": "u-2"})
    ask(busy)  # on the first answer, after the second
    fork = busy.codoh.fork(busy.cid, busy.answer)["chat"]["id"]
    assert [b["id"] for b in items_of(busy.codoh, fork, "thread")] == [ONE]
    assert len(items_of(busy.codoh, fork, "user")) == 1
    second = items_of(busy.codoh, busy.cid, "user")[1]["id"]
    before = [i["id"] for i in items_of(busy.codoh, busy.cid)]
    back = busy.codoh.rewind(busy.cid, second)
    assert box_of(busy) and len(items_of(busy.codoh, busy.cid, "user")) == 1
    assert busy.codoh.rewind_undo(busy.cid, back["undo"])["ok"]
    assert sorted(i["id"] for i in items_of(busy.codoh, busy.cid)) == sorted(before)


def test_its_found_exported_and_on_the_phone(busy):
    ask(busy)
    items = busy.codoh.store.load(busy.cid)["items"]
    assert search.hits_in(items, ["daily", "wind"])[0]["item"] == ONE
    page = "".join(export.as_markdown({"title": "x"}, items, False, lambda by: "Claude"))
    assert f"> *On “{QUOTE}”*\n>\n> **You:** Why hourly?\n>\n> **Answer:** Because" in page
    html = "".join(export.as_page({"title": "x"}, items, False, str, lambda p: "", lambda i: []))
    assert "<blockquote><small>On “It uses" in html
    assert "[Beside the chat: About «It uses" in summary(items, "x")
    data = {"id": busy.cid, "box": ONE, "text": "From the phone"}
    assert views.post(busy.codoh, "/api/codoh/box", data, False)["ok"]
    seen = views.slim(box_of(busy))
    assert seen["talk"][2]["text"] == "From the phone" and seen["parent"] == busy.answer
    views.post(busy.codoh, "/api/codoh/box", {"id": busy.cid, "box": ONE, "op": "delete"}, False)
    assert views.slim(box_of(busy))["gone"]


def test_two_questions_at_once_are_answered_one_after_the_other(busy):
    threads = []

    def later(work):
        threads.append(threading.Thread(target=work))

    busy.codoh._background = later
    ask(busy)
    ask(busy, TWO, "And this?", "Found it.")
    assert len(threads) == 1  # one works through them
    threads[0].start()
    threads[0].join(10)
    assert all(box_of(busy, b)["talk"][-1]["state"] == "done" for b in (ONE, TWO))


def test_reply_here_allows_attachments_and_hands_them_to_agent_and_do_this(busy, tmp_path):
    from codoh.engine import attachments as codoh_attachments

    img = codoh_attachments.save_bytes(
        busy.codoh.store.root,
        busy.cid,
        "mockup.png",
        b"\x89PNG\r\n\x1a\nfake-png",
        mime="image/png",
    )
    doc = codoh_attachments.save_bytes(
        busy.codoh.store.root,
        busy.cid,
        "notes.txt",
        b"wind speed spec",
        mime="text/plain",
    )

    seen_images = []
    orig_start = busy.codoh.runner.start

    def capture_start(**settings):
        eng = orig_start(**settings)
        orig_send = eng.send

        def cap(text, images=None):
            if eng.aside and images:
                seen_images.extend(images)
            orig_send(text, images)

        eng.send = cap
        return eng

    busy.codoh.runner.start = capture_start

    # Attachment-only send works (empty text defaults cleanly)
    res = busy.codoh.box_ask(busy.cid, ONE, "", busy.answer, QUOTE, 0, attachments=[img, doc])
    assert res["ok"]
    box = box_of(busy)
    user_turn = box["talk"][0]
    assert user_turn["text"] == "Please inspect the attached file(s)."
    assert [a["name"] for a in user_turn["attachments"]] == ["mockup.png", "notes.txt"]

    copy = busy.engines[-1]
    sent_text = copy.sent[0][0] if isinstance(copy.sent[0], tuple) else copy.sent[0]
    assert "Attached by the user:" in sent_text
    assert "mockup.png" in sent_text and "notes.txt" in sent_text
    assert len(seen_images) == 1 and seen_images[0]["name"] == "mockup.png"

    # Phone API endpoint also forwards attachments
    phone_res = views.post(
        busy.codoh,
        "/api/codoh/box",
        {"id": busy.cid, "box": ONE, "text": "And what about this file?", "attachments": [doc]},
        False,
    )
    assert phone_res["ok"]
    assert box_of(busy)["talk"][2]["attachments"][0]["name"] == "notes.txt"

    # "Do this" carries the box's attachments over to the main agent
    busy.agent.on_event({"type": "done", "ok": True})
    assert busy.codoh.box_do(busy.cid, ONE, "do")["ok"]
    last_main = busy.agent.sent[-1]
    main_text = last_main[0] if isinstance(last_main, tuple) else last_main
    assert "mockup.png" in main_text and "notes.txt" in main_text

    # Untrusted paths outside the chat's attachment folder / project folder are rejected
    outside = tmp_path / "secret.txt"
    outside.write_text("nope", encoding="utf-8")
    bad = busy.codoh.box_ask(
        busy.cid,
        TWO,
        "",
        busy.answer,
        QUOTE,
        0,
        attachments=[{"id": "evil", "name": "secret.txt", "path": str(outside)}],
    )
    assert not bad["ok"]


def a_file(busy, name="notes.txt", data=b"wind"):
    from codoh.engine import attachments

    return attachments.save_bytes(busy.codoh.store.root, busy.cid, name, data, mime="text/plain")


def with_file(busy, **more):
    return busy.codoh.box_ask(
        busy.cid, ONE, "What's this?", busy.answer, QUOTE, 0, attachments=[a_file(busy)], **more
    )


def test_a_box_never_shows_where_its_files_are(busy):
    assert with_file(busy)["ok"]
    kept = box_of(busy)["talk"][0]["attachments"][0]
    assert kept["name"] == "notes.txt" and "path" not in kept
    copy = busy.engines[-1]
    assert str(busy.codoh.store.root) in copy.sent[0]  # its agent still gets to it


def test_a_fork_takes_the_boxes_files_along(busy):
    with_file(busy)
    busy.agent.on_event({"type": "done", "ok": True})
    forked = busy.codoh.fork(busy.cid, busy.answer)
    assert forked["ok"]
    folder = busy.codoh.store.root / "attachments" / forked["chat"]["id"]
    assert [f.name.split("-", 1)[1] for f in folder.iterdir()] == ["notes.txt"]


def test_the_files_names_where_they_cant_be_read(busy):
    with_file(busy)
    box = box_of(busy)
    assert "notes.txt" in boxes.quick(box, 0) and "can't see" in boxes.quick(box, 0)
    assert boxes.said_in(box["talk"])[0] == ("user", "What's this? (attached: notes.txt)")
    items = busy.codoh.chat(busy.cid)["items"]
    talk = next(
        more["talk"] for what, _, more in export.pieces(items, True, str) if what == "aside"
    )
    assert talk[0] == ("You", "What's this? (attached: notes.txt)")


def test_do_this_asks_no_planner(busy):
    with_file(busy)
    busy.agent.on_event({"type": "done", "ok": True})
    asked = []
    busy.codoh.plan_with_ai = lambda prompt: asked.append(prompt) or ""
    from codoh.engine import steps

    steps_wanted, steps.needs_planner = steps.needs_planner, lambda *a: True
    try:
        assert busy.codoh.box_do(busy.cid, ONE, "do")["ok"]
    finally:
        steps.needs_planner = steps_wanted
    assert asked == [] and "notes.txt" in str(busy.agent.sent[-1])


def test_do_this_while_it_works(busy):
    with_file(busy)
    assert busy.codoh.box_do(busy.cid, ONE, "do")["ok"]
    waits = busy.codoh._chat(busy.cid).queue[0]  # files go with a turn of their own
    assert waits["attachments"][0]["name"] == "notes.txt"


def test_without_files_an_older_codoh_is_asked_as_before(busy):
    seen = {}
    busy.codoh.box_ask = lambda *args, **more: seen.update(more) or {"ok": True}
    views.post(busy.codoh, "/api/codoh/box", {"id": busy.cid, "box": ONE, "text": "Hi"}, False)
    assert "attachments" not in seen


def test_a_fork_doesnt_wait_for_an_answer_that_goes_to_the_first_chat(busy):
    busy.codoh._background = lambda work: None  # the answer is still being written
    ask(busy)
    assert busy.codoh.box_ask(busy.cid, TWO, "And on the side?")["ok"]
    busy.agent.on_event({"type": "done", "ok": True})
    fork = busy.codoh.fork(busy.cid)["chat"]["id"]
    talks = [i["talk"][-1] for i in items_of(busy.codoh, fork, "thread")]
    assert [t["state"] for t in talks] == ["failed", "failed"]
    assert box_of(busy)["talk"][-1]["state"] == "thinking"  # the first chat's goes on


def test_the_note_fits_the_side_panel_too(busy):
    busy.codoh.box_ask(busy.cid, TWO, "Which port?")
    busy.agent.on_event({"type": "done", "ok": True})
    busy.codoh.send(busy.cid, "Go on")
    assert "a copy of you on the side" in busy.agent.sent[-1]
    assert "below your answers" not in busy.agent.sent[-1]
