"""Where a chat's agent runs: the choice, the cloud fallback and the page's pieces."""

from codoh.engine import where


def test_choice_falls_back_to_local():
    assert where.choice("AUTO") == "auto" and where.choice("mars") == "local"
    assert where.choice("", default="cloud") == "cloud"


def test_local_stays_local_and_cloud_without_a_runner_says_why():
    chat = {"folder": "x"}
    assert where.decide("local", "refactor everything", chat, True) == ("local", "")
    kind, why = where.decide("cloud", "hi", chat, False)
    assert kind == "local" and "isn't connected" in why
    assert where.decide("auto", "refactor everything", chat, False) == ("local", "")


def test_auto_sends_long_jobs_to_the_cloud_when_it_is_connected():
    chat = {"folder": "x"}
    kind, why = where.decide("auto", "Migrate every page to the new router", chat, True)
    assert kind == "cloud" and why
    assert where.decide("auto", "fix the typo", chat, True) == ("local", "")
    assert where.decide("cloud", "fix the typo", chat, True) == ("cloud", "")


def test_suggestions_only_when_cloud_is_ready_and_not_already_chosen():
    chat = {"folder": "x", "where": "local"}
    assert where.suggest("refactor the whole project", chat, False) is None
    assert where.suggest("refactor the whole project", chat, True)["where"] == "cloud"
    assert where.suggest("refactor the whole project", {**chat, "where": "cloud"}, True) is None


def test_the_local_runner_is_not_a_cloud_runner():
    from abdoh_core.ai.runner import LocalSessionRunner

    assert where.cloud_ready(LocalSessionRunner.__new__(LocalSessionRunner)) is False
