"""The agent's own reactions: an emoji on your message, sometimes as its whole reply."""

from __future__ import annotations

import pytest

from codoh.config import CodohConfig
from codoh.engine import export, reactions
from codoh.engine.manager import summary
from codoh.phone import views
from tests.codoh._helpers import World, codoh_world, items_of  # noqa: F401


@pytest.fixture(name="on")
def switched_on(world: World):
    world.cfg.agent_reactions = True
    return world


def answer(world: World, *deltas: str, **done) -> None:
    engine = world.engines[-1]
    engine.on_event({"type": "session", "id": "s1"})
    for delta in deltas:
        engine.on_event({"type": "text", "delta": delta})
    engine.on_event({"type": "done", **done})


def shown(world: World, chat: str) -> list[tuple]:
    return [(i["kind"], i.get("text", ""), i.get("react", ""))
            for i in world.codoh._chat(chat).items]  # fmt: skip


def test_its_on_until_you_turn_it_off(tmp_path):
    assert CodohConfig(app_dir=tmp_path).agent_reactions is True


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("[[react:👍]]", ("👍", "")),
        ("\n[[ React : ❤️ ]]  Done.", ("❤️", "Done.")),
        ("[[react:thumbsup]] ok", ("👍", "ok")),
        ("[[react:yes please]] ok", ("", "ok")),  # no emoji: the mark is still taken off
        ("[[rea", ("", None)),  # it may become one
        ("  ", ("", None)),
        ("[[link]] is wiki text", ("", "[[link]] is wiki text")),
        ("Write [[react:👍]] first", ("", "Write [[react:👍]] first")),  # only at the start
        ("[[react:" + "x" * 50, ("", "[[react:" + "x" * 50)),
    ],
)
def test_the_start_of_a_reply(text, want):
    assert reactions.opening(text) == want


def test_the_agent_is_told_once_and_again_after_its_memory_was_cut(on: World):
    chat = on.new_chat()
    on.codoh.send(chat, "Fix the login")
    engine = on.engines[-1]
    assert engine.sent[-1] == "Fix the login" + reactions.INSTRUCTION
    answer(on, "Fixed.")
    on.codoh.send(chat, "And the logout")
    assert engine.sent[-1] == "And the logout"
    engine.on_event({"type": "compacted", "before": 90000, "after": 9000})
    answer(on, "Fixed.")
    on.codoh.send(chat, "/review")  # a command stays as it is
    assert engine.sent[-1] == "/review"
    answer(on, "Looks good.")
    on.codoh.send(chat, "Now the tests")
    assert engine.sent[-1].endswith(reactions.INSTRUCTION)
    answer(on, "They pass.")
    on.cfg.agent_reactions = False
    on.codoh.send(chat, "Go on")
    assert engine.sent[-1] == "Go on" + reactions.NO_MORE
    answer(on, "Done.")
    on.codoh.send(chat, "More")
    assert engine.sent[-1] == "More"


def test_a_reaction_can_be_the_whole_reply(on: World):
    chat = on.new_chat()
    on.codoh.send(chat, "Fix the login")
    answer(on, "Fixed it in login.py.")
    on.codoh.send(chat, "Thanks, perfect!")
    notices = []
    on.codoh.on_notice = lambda text, *a, **k: notices.append(text)
    on.codoh._chat(chat).voice = True
    answer(on, "[[rea", "ct:", "❤️]]", "\n")
    assert shown(on, chat)[-2:] == [("user", "Thanks, perfect!", "❤️"), ("done", "", "")]
    assert on.codoh._chat(chat).items[-1]["reacted"] is True
    assert notices == ["Codoh reacted: ❤️"]  # not the reply before it once more
    user = on.codoh._chat(chat).items[-2]
    assert user["react_by"]["agent"] == "claude"
    assert "react" in views.KEEP["user"] and "reacted" in views.KEEP["done"]


def test_a_reaction_with_work_or_words_after_it(on: World):
    chat = on.new_chat()
    on.codoh.send(chat, "Yes, go ahead")
    engine = on.engines[-1]
    engine.on_event({"type": "text", "delta": "[[react:👍]]"})
    engine.on_event({"type": "tool", "id": "t1", "name": "Bash", "input": {"command": "ls"}})
    engine.on_event({"type": "tool_result", "id": "t1", "ok": True, "output": ""})
    answer(on, "Two ", "files.")
    kinds = shown(on, chat)
    assert kinds[0] == ("user", "Yes, go ahead", "👍")
    assert [k for k, *_ in kinds[1:]] == ["tool", "assistant", "done"]
    assert kinds[2][1] == "Two files." and "reacted" not in on.codoh._chat(chat).items[-1]


def test_words_that_only_look_like_it_are_shown(on: World):
    chat = on.new_chat()
    on.codoh.send(chat, "What's a wiki link?")
    answer(on, "[", "[page]] is one")
    assert items_of(on.codoh, chat, "assistant")[-1]["text"] == "[[page]] is one"
    on.codoh.send(chat, "And then?")
    answer(on, "[[")  # it ended there
    assert items_of(on.codoh, chat, "assistant")[-1]["text"] == "[["


def test_a_mark_at_the_end_counts_too(on: World):
    chat = on.new_chat()
    on.codoh.send(chat, "I found the bug: it's the cache")
    answer(on, "Right, I'll clear it.\n\n[[react:🔥]]")
    assert shown(on, chat)[:2] == [
        ("user", "I found the bug: it's the cache", "🔥"),
        ("assistant", "Right, I'll clear it.", ""),
    ]


def test_it_reacts_to_what_you_added_while_it_worked(on: World):
    chat = on.new_chat()
    on.codoh.send(chat, "Fix the login")
    engine = on.engines[-1]
    engine.on_event({"type": "text", "delta": "Looking."})
    on.codoh.send(chat, "ok")  # an ok while it works: Codoh's own 👍, the agent never gets it
    engine.on_event({"type": "tool", "id": "t1", "name": "Bash", "input": {"command": "ls"}})
    engine.on_event({"type": "tool_result", "id": "t1", "ok": True, "output": ""})
    answer(on, "[[react:👀]]On it.")
    users = items_of(on.codoh, chat, "user")
    assert users[0]["react"] == "👀" and "react" not in users[1]
    assert users[1]["reaction"] == "👍"


def test_another_agent_and_a_call_know_about_it(on: World):
    from codoh.engine import call_context
    from codoh.engine.manager import summary

    chat = on.new_chat()
    on.codoh.send(chat, "Thanks!")
    answer(on, "[[react:👍]]")
    items = on.codoh._chat(chat).items
    assert "reacted: 👍]" in summary(items, "Claude")
    assert "[the agent reacted: 👍]" in call_context._item(items[0], 200)
    assert reactions.without("[[react:👍]] Sure.").strip() == "Sure."


def test_yours_reach_the_agent_with_your_next_message(world: World):
    chat = world.new_chat()
    codoh = world.codoh
    codoh.send(chat, "Fix it")
    answer(world, "**Fixed.** The three forecast tests pass now, and there's a new one.")
    first = items_of(codoh, chat, "assistant")[0]["id"]
    sent = len(world.engines[-1].sent)
    assert codoh.react_to(chat, first, "👍")["ok"]
    assert len(world.engines[-1].sent) == sent  # by itself it starts nothing
    assert items_of(codoh, chat, "assistant")[0]["react"] == "👍"
    fork = codoh.fork(chat)["chat"]["id"]
    codoh.send(chat, "Now the footer")
    told = world.engines[-1].sent[-1]
    line = "(The user put 👍 on the answer that begins “Fixed. The three forecast tests pass now”.)"
    assert told == f"Now the footer\n\n{line}"
    answer(world, "Done.")
    codoh.send(chat, "And the header")
    assert world.engines[-1].sent[-1] == "And the header"  # once
    answer(world, "Done too.")
    codoh.send(fork, "Another way")
    assert line in world.engines[-1].sent[-1]


def test_taken_back_in_time_its_never_told(world: World):
    chat = world.new_chat()
    codoh = world.codoh
    codoh.send(chat, "Fix it")
    answer(world, "Fixed.")
    item = items_of(codoh, chat, "assistant")[0]["id"]
    codoh.react_to(chat, item, "🎉")
    codoh.react_to(chat, item, "")
    assert "react" not in items_of(codoh, chat, "assistant")[0]
    codoh.send(chat, "Next")
    assert world.engines[-1].sent[-1] == "Next"
    assert not codoh.react_to(chat, item, "nice")["ok"]
    user = items_of(codoh, chat, "user")[0]["id"]
    assert not codoh.react_to(chat, user, "👍")["ok"]


def test_yours_are_kept_and_go_everywhere(world: World):
    chat = world.new_chat()
    codoh = world.codoh
    codoh.send(chat, "Fix it")
    answer(world, "Fixed.")
    item = items_of(codoh, chat, "assistant")[0]["id"]
    family = "👨‍👩‍👧‍👦"
    assert views.post(codoh, "/api/codoh/react", {"id": chat, "item": item, "emoji": family}, False)
    data = codoh.store.load(chat)
    assert data["items"][-2]["react"] == family and data["reacted"] == [item]
    assert views.slim(items_of(codoh, chat, "assistant")[0])["react"] == family
    assert ("note", f"You reacted: {family}", {}) in list(export.pieces(data["items"], False, str))
    assert f"[the user reacted: {family}]" in summary(data["items"], "x")
