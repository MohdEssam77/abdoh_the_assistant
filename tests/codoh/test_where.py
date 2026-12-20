"""Where a chat's agent runs: the choice, and how Auto judges a request."""

from codoh.engine import where


def test_choice_falls_back_to_local():
    assert where.choice("AUTO") == "auto" and where.choice("mars") == "local"
    assert where.choice("", default="cloud") == "cloud"


def test_the_rule_knows_long_jobs_and_what_needs_this_computer():
    for text in ("Migrate every page to the new router", "Add types to all the files",
                 "Do it while I’m asleep: tidy the code"):  # fmt: skip
        kind, why = where.judge(text)
        assert kind == "cloud" and why, text
    for text in ("Fix the typo", "Refactor this function", "Upgrade the button's text",
                 "Migrate the database and run it on localhost"):  # fmt: skip
        assert where.judge(text) == ("local", ""), text


def test_a_longer_request_is_judged_by_the_orchestrator():
    asked = []

    def ask(prompt, seconds):
        asked.append(prompt)
        return "Cloud."

    request = "Work through the issue list and fix what you find, with a test for each of them " * 2
    assert where.judge(request, ask)[0] == "cloud" and request[:50] in asked[0]
    assert where.judge("Fix the typo", ask) == ("local", "") and len(asked) == 1
    assert where.judge(request, lambda p, s: "LOCAL") == ("local", "")

    def broken(prompt, seconds):
        raise RuntimeError

    assert where.judge(request, broken) == ("local", "")
