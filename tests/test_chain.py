"""Automatic: the next AI account answers when one can't (claude/chain.py)."""

import json
import time

import pytest

from abdoh.claude import health
from abdoh.claude.brain import (
    BUSY,
    CREDIT,
    KEY,
    MODEL,
    SIGNED_OUT,
    UNREACHABLE,
    Brain,
    BrainError,
    make_brain,
)
from abdoh.claude.chain import ALL_FAILED, TINY, ChainBrain, clock, why
from abdoh.claude.code import ClaudeCodeBrain, failure, limit_error, read_events
from abdoh.config import Config, ai_order


class Scripted(Brain):
    """Answers from a list: text, or a BrainError to raise (after the text before it)."""

    def __init__(self, name, *answers, remembers=False):
        self.name = name
        self.answers = list(answers)
        self.asked = []
        self.closed = False
        self.remembers = remembers

    def stream(self, prompt, image_png=None):
        self.asked.append(prompt)
        answer = self.answers.pop(0) if self.answers else "fine"
        for part in answer if isinstance(answer, list) else [answer]:
            if isinstance(part, BrainError):
                raise part
            yield part

    def ai(self):
        return self.name

    def status(self):
        return f"{self.name} status"

    def close(self):
        self.closed = True


class Clock:
    def __init__(self, now=1_000_000.0):
        self.now = now

    def __call__(self):
        return self.now


def chain(now, **brains):
    """A chain of the given accounts (code=..., chatgpt=...), in that order."""
    made = []

    def make(account):
        made.append(account)
        return brains[account]

    brain = ChainBrain(list(brains), make, now=now)
    brain.made = made
    return brain


def ask(brain, prompt="q"):
    return "".join(brain.stream(prompt))


def test_a_limit_before_any_words_goes_to_the_next_with_one_sentence():
    now = Clock()
    claude = Scripted("Claude", limit_error(now.now + 3600))
    chatgpt = Scripted("ChatGPT", "It is sunny.")
    brain = chain(now, code=claude, chatgpt=chatgpt)
    told = []
    brain.on_switch = lambda account, back: told.append((account, back))
    reply = ask(brain, "weather?")
    assert reply == (
        f"Claude's limit is used up until {clock(now.now + 3600)}, so your ChatGPT plan "
        "answers until then.\nIt is sunny."
    )
    assert chatgpt.asked == ["weather?"]
    assert told == [("chatgpt", False)]
    assert brain.account_id == "chatgpt" and brain.ai() == "ChatGPT"
    assert health.of("code", now)["kind"] == "limit"


def test_a_question_asked_apart_gets_the_answer_alone():
    """A routine's check read the switch sentence as part of the answer: "NOTHING" became news,
    a "YES" wasn't seen, and "until 8 PM" was taken for the number of a link."""
    now = Clock()
    brain = chain(now, code=Scripted("Claude", limit_error(now.now + 3600)),
                  chatgpt=Scripted("ChatGPT", "NOTHING", "hi"))  # fmt: skip
    told = []
    brain.on_switch = lambda account, back: told.append(account)
    with brain.apart(30):
        assert ask(brain) == "NOTHING"
    assert told == ["chatgpt"]  # the AI card still shows who answers now
    assert ask(brain) == "hi"


def test_the_next_answers_until_the_limit_resets_then_the_first_again():
    now = Clock()
    claude = Scripted("Claude", limit_error(now.now + 600), "Claude here.")
    chatgpt = Scripted("ChatGPT", "first", "second")
    brain = chain(now, code=claude, chatgpt=chatgpt)
    told = []
    brain.on_switch = lambda account, back: told.append((account, back))
    ask(brain, "one")
    assert ask(brain, "two") == "second"  # straight to ChatGPT, no sentence
    assert claude.asked == ["one"]
    now.now += 601
    assert brain.account_id == "code"  # the window sees it's back
    assert ask(brain, "three") == "Claude here."
    assert told == [("chatgpt", False), ("code", True)]


def limited(now, resets, *after, **kw):
    """Claude ran into its limit and ChatGPT answered: (the chain, Claude, what was told)."""
    claude = Scripted("Claude", limit_error(resets), *after)
    brain = chain(now, code=claude, chatgpt=Scripted("ChatGPT", *(["fine"] * 9)), **kw)
    told = []
    brain.on_switch = lambda account, back: told.append((account, back))
    ask(brain, "one")
    assert told == [("chatgpt", False)]
    return brain, claude, told


def look(brain, used=True):
    brain.look_again(used)
    for _ in range(500):  # the tiny question is asked on a thread of its own
        if not brain._trying:
            return
        time.sleep(0.01)
    raise AssertionError("still trying")


def test_it_goes_back_by_itself_when_the_limit_resets():
    """Only the next question found out: the window went on showing the second AI for hours
    after the first one's limit had reset (seen on 2026-12-23)."""
    now = Clock()
    brain, claude, told = limited(now, now.now + 600)
    look(brain)
    assert told == [("chatgpt", False)]
    now.now += 601
    look(brain, used=False)  # it said when: no question needed
    assert told == [("chatgpt", False), ("code", True)]
    assert claude.asked == ["one"]
    look(brain)
    assert len(told) == 2  # said once


def test_a_limit_without_a_time_ends_when_a_tiny_question_works():
    now = Clock()
    brain, claude, told = limited(now, None, limit_error(None), "OK")
    now.now += health.REST_SECONDS["limit"] + 1
    assert brain.account_id == "code" and len(told) == 1  # asked first, but is it back?
    look(brain, used=False)  # nobody uses Abdoh now: the next question finds out
    assert claude.asked == ["one"]
    look(brain)
    assert claude.asked == ["one", TINY] and len(told) == 1  # not yet: it rests again
    look(brain)
    assert len(claude.asked) == 2
    now.now += health.REST_SECONDS["limit"] + 1
    look(brain)
    assert claude.asked == ["one", TINY, TINY]
    assert told == [("chatgpt", False), ("code", True)]


def test_a_limit_of_days_that_is_lifted_early_is_noticed_within_the_hour():
    now = Clock()
    days = now.now + 4 * 86400
    offline = BrainError("no internet", kind=UNREACHABLE)
    brain, claude, told = limited(now, days, limit_error(days), offline, "OK")
    now.now += 3500
    look(brain)
    assert claude.asked == ["one"]
    for asked in (2, 3):  # still used up; then offline, which doesn't end the limit
        now.now += 3601
        look(brain)
        look(brain)
        assert len(claude.asked) == asked and len(told) == 1
        assert health.of("code", now)["resets_at"] == days
    now.now += 3601
    look(brain)
    assert told[-1] == ("code", True) and brain.account_id == "code"


def test_an_ai_that_still_cannot_answer_isnt_said_to_be_back():
    now = Clock()
    signed_out = BrainError("sign in", kind=SIGNED_OUT)
    claude = Scripted("Claude", *[signed_out] * 3, "hello")
    brain = chain(now, code=claude, chatgpt=Scripted("ChatGPT", "a", "b"))
    told = []
    brain.on_switch = lambda account, back: told.append((account, back))
    ask(brain)
    now.now += 601
    assert brain.account_id == "code"  # asked first again...
    look(brain)
    assert told == [("chatgpt", False)]  # ... but it wasn't back
    now.now += 601
    ask(brain)
    assert told == [("chatgpt", False)]
    now.now += 601
    assert ask(brain) == "hello"
    assert told == [("chatgpt", False), ("code", True)]


def test_when_all_of_them_rest_nobody_is_said_to_be_back():
    now = Clock()
    brain, claude, told = limited(now, now.now + 900)
    health.failed("chatgpt", "limit", "x", now.now + 1800, now=now, resets_at=now.now + 1800)
    look(brain)
    assert brain.account_id == "code" and told == [("chatgpt", False)]


def test_whoever_answers_knows_todays_conversation():
    """Claude keeps the conversation itself, so a request that went on to the next AI came
    without it ("and tomorrow?"); and once it was back, Claude had missed what was said
    meanwhile."""
    now = Clock()
    limit = limit_error(now.now + 600)
    claude = Scripted("Claude", "Sunny.", limit, "a", "b", remembers=True)
    chatgpt = Scripted("ChatGPT", "Rain.", "NOTHING", "c")
    brain = chain(now, code=claude, chatgpt=chatgpt)
    brain.catch_up = lambda: "TODAY so far\n"
    ask(brain, "weather?")
    ask(brain, "and tomorrow?")
    assert claude.asked == ["weather?", "and tomorrow?"]  # it knows
    assert chatgpt.asked == ["TODAY so far\nand tomorrow?"]
    with brain.apart(30):
        ask(brain, "a routine's check")
    ask(brain, "TODAY so far\nThe user now says: and then?")  # the router's: told once
    assert chatgpt.asked[1:] == [
        "a routine's check", "TODAY so far\nThe user now says: and then?"
    ]  # fmt: skip
    now.now += 601
    assert brain.remembers and brain.fresh  # so the router tells it the day
    ask(brain, "back again")
    assert claude.asked[-1] == "TODAY so far\nback again" and not brain.fresh
    ask(brain, "bye")
    assert claude.asked[-1] == "bye"


def test_without_a_reset_time_it_rests_half_an_hour():
    now = Clock()
    claude = Scripted("Claude", limit_error(None), "back")
    brain = chain(now, code=claude, chatgpt=Scripted("ChatGPT", "x", "y"))
    assert ask(brain).startswith("Claude's limit is used up for now, so your ChatGPT plan")
    now.now += health.REST_SECONDS["limit"] - 1
    assert ask(brain) == "y"
    now.now += 2
    assert ask(brain) == "back"


@pytest.mark.parametrize(
    ("kind", "rest"),
    [(CREDIT, 1800), (UNREACHABLE, 120), (SIGNED_OUT, 600), (BUSY, 60), (MODEL, 600)],
)
def test_each_kind_switches_and_rests_for_its_time(kind, rest):
    now = Clock()
    first = Scripted("OpenRouter", BrainError("no", kind=kind), "back")
    brain = chain(now, openrouter=first, api=Scripted("Claude", "a", "b"))
    assert ask(brain).endswith("answers for now.\na")
    now.now += rest - 1
    assert ask(brain) == "b"
    now.now += 2
    assert ask(brain) == "back"


def test_a_rejected_key_rests_until_the_key_changes():
    now = Clock()
    first = Scripted("OpenRouter", BrainError("rejected", kind=KEY), "back")
    brain = chain(now, openrouter=first, api=Scripted("Claude", "a", "b"))
    assert ask(brain).startswith("Your OpenRouter key was rejected, so your Claude API key")
    now.now += 7 * 86400
    assert ask(brain) == "b"
    health.forget("openrouter")  # a new key was saved
    assert ask(brain) == "back"


def test_the_order_is_kept_and_each_is_made_when_needed():
    now = Clock()
    brain = chain(
        now,
        code=Scripted("Claude", limit_error(None)),
        chatgpt=Scripted("ChatGPT", BrainError("busy", kind=BUSY)),
        openrouter=Scripted("OpenRouter", "hi"),
    )
    assert brain.made == []
    reply = ask(brain)
    assert reply == (
        "Claude's limit is used up for now and ChatGPT is busy, so OpenRouter answers for now.\nhi"
    )
    assert brain.made == ["code", "chatgpt", "openrouter"]


def test_nothing_switches_in_the_middle_of_an_answer_or_for_other_errors():
    now = Clock()
    cut = Scripted("Claude", ["Half an answer", limit_error(now.now + 60)])
    chatgpt = Scripted("ChatGPT")
    with pytest.raises(BrainError):
        ask(chain(now, code=cut, chatgpt=chatgpt))
    assert chatgpt.asked == []
    assert health.resting("code", now)  # ...but it rests, so the next request goes on
    health.clear_all()
    other = Scripted("Claude", BrainError("Claude couldn't answer right now."))
    with pytest.raises(BrainError, match="couldn't answer"):
        ask(chain(now, code=other, chatgpt=chatgpt))
    assert chatgpt.asked == []


def test_when_every_account_fails_the_first_ones_message_is_kept():
    now = Clock()
    brain = chain(
        now,
        code=Scripted("Claude", limit_error(now.now + 60)),
        chatgpt=Scripted("ChatGPT", BrainError("ChatGPT's limit", kind="limit")),
    )
    with pytest.raises(BrainError) as e:
        ask(brain)
    assert e.value.limit and str(e.value).endswith(ALL_FAILED)
    alone = chain(now, api=Scripted("Claude", BrainError("Out of credit.", kind=CREDIT)))
    with pytest.raises(BrainError, match="^Out of credit.$"):
        ask(alone)


def test_when_every_account_rests_they_are_tried_anyway():
    now = Clock()
    health.failed("code", "limit", "x", now.now + 900, now=now)
    health.failed("chatgpt", "busy", "x", now.now + 60, now=now)
    brain = chain(now, code=Scripted("Claude", "back early"), chatgpt=Scripted("ChatGPT"))
    assert ask(brain) == "back early"
    assert health.of("code", now) is None


def test_an_account_that_is_gone_is_skipped():
    now = Clock()
    brain = chain(now, chatgpt=None, openrouter=Scripted("OpenRouter", "hi"))
    assert brain.account_id == "openrouter" and ask(brain) == "hi"


def test_status_says_who_answers_and_why():
    now = Clock()
    claude = Scripted("Claude", limit_error(now.now + 3600))
    brain = chain(now, code=claude, chatgpt=Scripted("ChatGPT", "ok"))
    assert brain.status() == "Claude status"
    ask(brain)
    assert brain.status() == (
        f"ChatGPT status, while Claude's limit is used up until {clock(now.now + 3600)}"
    )
    assert brain.until() == now.now + 3600


def test_why_names_each_problem():
    assert why("openrouter", CREDIT) == "your OpenRouter key has no credit left"
    assert why("api", KEY) == "your Claude API key was rejected"
    assert why("chatgpt", SIGNED_OUT) == "your ChatGPT plan isn't signed in"
    assert why("openrouter", UNREACHABLE) == "I can't reach OpenRouter"
    assert why("chatgpt", "limit") == "your ChatGPT plan's limit is used up for now"


def test_activity_and_state_reach_every_account():
    claude, chatgpt = Scripted("Claude", limit_error(None)), Scripted("ChatGPT", "ok")
    brain = chain(Clock(), code=claude, chatgpt=chatgpt)
    brain.on_activity = seen = object()
    brain.state = state = object()
    brain.link("code")
    assert claude.on_activity is seen and claude.state is state
    ask(brain)
    assert chatgpt.on_activity is seen and chatgpt.state is state


def test_interrupting_closes_the_reply():
    closed = []

    class Slow(Brain):
        name = "Claude"

        def stream(self, prompt, image_png=None):
            try:
                yield "one "
                yield "two"
            finally:
                closed.append(True)

    gen = chain(Clock(), code=Slow(), chatgpt=None).stream("q")
    assert next(gen) == "one "
    gen.close()
    assert closed == [True]


def test_same_setup_keeps_the_conversation_and_adopt_takes_new_settings():
    claude = Scripted("Claude", remembers=True)
    old_chatgpt = Scripted("ChatGPT")
    brain = chain(Clock(), code=claude, chatgpt=old_chatgpt)
    brain.link("code"), brain.link("chatgpt")
    new_claude, new_chatgpt = Scripted("Claude", remembers=True), Scripted("ChatGPT", "new")
    other = chain(Clock(), code=new_claude, chatgpt=new_chatgpt)
    claude.same_setup = lambda o: o is new_claude
    took = []
    claude.adopt = took.append
    assert brain.same_setup(other)
    assert not brain.same_setup(chain(Clock(), chatgpt=new_chatgpt, code=new_claude))  # order
    brain.adopt(other)
    assert old_chatgpt.closed and not claude.closed
    assert took == [new_claude]  # the open conversation goes on with the new settings
    assert brain.link("code") is claude and brain.link("chatgpt") is new_chatgpt
    claude.same_setup = lambda o: False
    assert not brain.same_setup(chain(Clock(), code=new_claude, chatgpt=new_chatgpt))
    brain.close()
    assert claude.closed


# ----- Claude Code marks its limits -----


def test_claude_code_limit_events_are_marked():
    info = {"status": "rejected", "resetsAt": 1795665000}
    line = json.dumps({"type": "rate_limit_event", "rate_limit_info": info})
    with pytest.raises(BrainError) as e:
        list(read_events([line]))
    assert e.value.limit and e.value.resets_at == 1795665000
    assert failure("You've hit your usage limit").limit
    assert not failure("something else").limit


# ----- make_brain -----


def _signed_in(tmp_path, plan_usage=True):
    folder = tmp_path / "chatgpt"
    folder.mkdir()
    (folder / "account.json").write_text(
        json.dumps({"connected": True, "plan_usage": plan_usage, "client_id": "c"}), "utf-8"
    )
    (folder / "tokens.bin").write_bytes(b"sealed")


def test_make_brain_chains_every_account_in_the_order(tmp_path):
    _signed_in(tmp_path)
    cfg = Config(app_dir=tmp_path, openrouter_api_key="sk-or-x")
    find = lambda _: tmp_path / "claude.exe"  # noqa: E731
    brain = make_brain(cfg, find_code=find)
    assert isinstance(brain, ChainBrain) and brain.accounts == ["code", "chatgpt", "openrouter"]
    assert isinstance(brain.link("code"), ClaudeCodeBrain)
    cfg.claude.order = ["openrouter", "code"]
    assert make_brain(cfg, find_code=find).accounts == ["openrouter", "code", "chatgpt"]
    cfg.claude.fallback = False
    assert make_brain(cfg, find_code=find).account_id == "openrouter"
    cfg.claude.backend = "code"  # only one: never switches
    assert isinstance(make_brain(cfg, find_code=find), ClaudeCodeBrain)


def test_one_account_needs_no_chain(tmp_path):
    cfg = Config(app_dir=tmp_path)
    assert isinstance(make_brain(cfg, find_code=lambda _: tmp_path / "c.exe"), ClaudeCodeBrain)
    _signed_in(tmp_path, plan_usage=False)  # connected, but not allowed: not in Automatic
    assert isinstance(make_brain(cfg, find_code=lambda _: tmp_path / "c.exe"), ClaudeCodeBrain)
    assert make_brain(cfg, find_code=lambda _: None) is None


def test_the_order_setting_is_cleaned():
    assert ai_order(["openrouter", "nope", "openrouter", "code"]) == [
        "openrouter", "code", "chatgpt", "gemini", "api", "gemini_key"
    ]  # fmt: skip
    assert ai_order(None)[0] == "code"


def test_a_limit_that_resets_on_another_day_says_which():
    from datetime import datetime

    from abdoh_core.ai.chain_util import when, why
    from abdoh_core.proc import limit_message

    def at(day: int, hour: int, minute: int = 0) -> float:
        return datetime(2026, 12, day, hour, minute).timestamp()

    now = at(8, 23, 30)  # a Tuesday night
    assert when(at(9, 2, 10), now) == "2:10 AM"  # the next one: clear without a day
    assert when(at(9, 23), now) == "tomorrow 11 PM"
    assert when(at(13, 12), now) == "Sunday 12 PM"  # not just "12 PM", four days before it
    assert when(at(27, 12), now) == "Dec 27, 12 PM"
    assert why("code", "limit", at(13, 12), now) == "Claude's limit is used up until Sunday 12 PM"
    soon, later = time.time() + 3600, time.time() + 40 * 3600
    assert limit_message(soon).endswith(f"It resets at {when(soon)}.")
    assert limit_message(later).endswith(f"It resets {when(later)}.")
