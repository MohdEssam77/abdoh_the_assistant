"""Any answer that means yes is a yes (ABDOH_EPIC_25.md, story 322A): a wider word list at
once, then a quick AI judgment of the user's own words; only their answer ever confirms."""

import pytest

from abdoh import system_skills
from abdoh.commands.matcher import normalize
from abdoh.system_skills import SystemSkills, answer_to, is_yes

INSTANT_YES = [
    "yes", "Yes, please, yes.", "perfect", "correct", "that's right", "exactly", "go on",
    "send it", "yes send it", "send it bro", "sounds good", "looks good", "fine", "cool",
    "great", "yalla", "100%", "for sure", "why not", "no problem", "نعم", "أيوه", "ايوة",
    "تمام", "ماشي", "اكيد", "يلا", "تمام يلا", "okay thanks", "yeah go ahead, delete it",
]  # fmt: skip
INSTANT_NO = ["no", "nope", "don't", "cancel", "never mind", "no thanks", "لا", "بلاش"]
NOT_PLAIN = [
    "fine, forget it", "yes but say tomorrow", "send it to Sara instead", "what time is it",
    "hmm let me think", "actually change the subject first", "maybe later", "go for it later",
    "right after lunch", "is it the right one",
]  # fmt: skip


@pytest.mark.parametrize("said", INSTANT_YES)
def test_common_ways_of_saying_yes_need_no_ai(said):
    assert answer_to("Send it?", normalize(said)) == "yes"


def test_a_request_out_of_the_blue_is_never_taken_for_a_yes():
    assert not is_yes("send it") and not is_yes("perfect")  # a screen step still asks
    assert is_yes("yes please") and is_yes("go ahead delete it")


@pytest.mark.parametrize("said", INSTANT_NO)
def test_no_is_no(said):
    assert answer_to("Send it?", normalize(said)) == "no"


@pytest.mark.parametrize("said", NOT_PLAIN)
def test_anything_else_isnt_a_yes_without_the_ai(said):
    assert answer_to("Send it?", normalize(said)) == "other"


def test_the_judge_decides_the_rest_from_the_users_own_words():
    heard = []

    def judge(question, words):
        heard.append((question, words))
        return {"go for it later": "other", "yep yep do the thing": "Yes."}.get(words, "no")

    system_skills.set_judge(judge)
    assert answer_to("Send it?", "yep yep do the thing") == "yes"
    assert answer_to("Send it?", "go for it later") == "other"
    assert answer_to("Send it?", "please don't, not now") == "no"
    assert answer_to("Send it?", "yes") == "yes" and len(heard) == 3  # instant: no judge
    assert heard[0] == ("Send it?", "yep yep do the thing")


def test_a_broken_or_odd_judge_never_confirms():
    system_skills.set_judge(lambda q, w: 1 / 0)
    assert answer_to("Send it?", "ship it mate") == "other"
    system_skills.set_judge(lambda q, w: "I think the user means yes")
    assert answer_to("Send it?", "ship it mate") == "other"  # only a reply that is "yes"


def test_a_loose_yes_runs_what_was_asked_and_only_within_the_time():
    now = [0.0]
    skills = SystemSkills(object(), clock=lambda: now[0])
    ran = []
    system_skills.set_judge(lambda q, w: "yes")
    skills._ask("Restart the computer?", lambda: ran.append(1) or "Restarting.")
    assert skills.answer("ship it mate") == "Restarting." and ran == [1]
    skills._ask("Restart the computer?", lambda: ran.append(2) or "Restarting.")
    now[0] = system_skills.CONFIRM_SECONDS + 1
    assert skills.answer("yes") is None and ran == [1]  # too late
