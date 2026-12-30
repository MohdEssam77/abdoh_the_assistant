"""How hard each AI account thinks (ABDOH_EPIC_28.md, story 380)."""

import json
from types import SimpleNamespace as Some

import pytest

from abdoh.claude import effort
from abdoh.config import ClaudeConfig, Config


@pytest.fixture(autouse=True)
def nothing_known(monkeypatch):
    monkeypatch.setattr(effort, "_known", {})


def test_each_account_has_its_own_and_the_api_key_follows_claude():
    cfg = Config()
    assert effort.chosen(cfg, "code") == effort.chosen(cfg, "api") == "low"  # as before
    for account in ("chatgpt", "gemini", "gemini_key", "openrouter"):
        assert effort.chosen(cfg, account) == ""  # the model's own, as before
    cfg.claude.api_effort, cfg.claude.gemini_effort = "high", "medium"
    assert effort.chosen(cfg, "code") == "low"
    assert effort.chosen(cfg, "api") == "high"
    assert effort.chosen(cfg, "gemini") == "medium"


def test_an_effort_the_model_lacks_becomes_the_nearest_it_has():
    cfg = Config()
    cfg.claude.openrouter_effort = "max"
    assert effort.to_send(cfg, "openrouter", "a") == "max"  # nothing known yet: as chosen
    effort.learn("openrouter", [{"id": "a", "efforts": ["low", "high"]}, {"id": "b"}])
    assert effort.to_send(cfg, "openrouter", "a") == "high"
    assert effort.to_send(cfg, "openrouter", "b") == ""  # it has none: nothing is sent
    assert effort.nearest("none", ["low", "high"]) == "low"  # it always thinks
    assert effort.nearest("none", ["none", "high"]) == "none"
    assert effort.nearest("low", None) == "low"


def test_what_the_services_say_is_understood():
    assert effort.sort(["max", "XHigh", "low", "none", "turbo"]) == ["none", "low", "xhigh", "max"]
    assert effort.gemini("gemini-helium") == ["minimal", "low", "medium", "high", "xhigh"]
    assert effort.gemini("gemini-4-carbon") == ["low", "medium", "high"]
    assert effort.gemini("gemini-3-pro-preview") == ["low", "high"]
    assert effort.gemini("gemini-flash-latest") == ["low", "medium", "high"]
    assert effort.gemini("gemini-2.0-flash") == effort.gemini("gemma-4") == []
    yes, no = Some(supported=True), Some(supported=False)
    some = Some(supported=True, low=yes, medium=yes, high=yes, xhigh=None, max=no)
    assert effort.claude_api(Some(effort=some)) == ["low", "medium", "high"]
    assert effort.claude_api(Some(effort=no)) == effort.claude_api(None) == []


def test_only_a_no_to_the_effort_is_asked_again_without_it():
    assert effort.refused(400, "Unsupported value: reasoning_effort 'xhigh'")
    assert effort.refused(400, "This model does not support the effort parameter.")
    assert not effort.refused(400, "The model can't look at pictures")
    assert not effort.refused(429, "reasoning tokens used up")


# ----- the requests -----


def api_brain(answers, **claude):
    import anthropic
    import httpx

    from abdoh.claude.api import ApiBrain
    from tests.test_brain import FakeStream

    calls = []

    def stream(**request):
        calls.append(request)
        said = answers.pop(0)
        if isinstance(said, str):
            return FakeStream([said], "end_turn")
        response = httpx.Response(400, request=httpx.Request("POST", "https://x"))
        raise anthropic.BadRequestError(said["error"], response=response, body=None)

    client = Some(beta=Some(messages=Some(stream=stream)))
    cfg = Config(anthropic_api_key="sk", claude=ClaudeConfig(**claude))
    return ApiBrain(cfg, client=client), calls


def test_a_claude_model_without_efforts_still_answers():
    no = {"error": "This model does not support the effort parameter."}
    brain, calls = api_brain([no, "Tokyo.", "Rome."], model="claude-haiku-4-5", effort="low")
    assert "".join(brain.stream("Japan?")) == "Tokyo."
    assert calls[0]["output_config"] == {"effort": "low"} and "output_config" not in calls[1]
    assert "".join(brain.stream("Italy?")) == "Rome."  # known now: not tried again
    assert len(calls) == 3 and "output_config" not in calls[2]


def test_openrouter_and_geminis_key_ask_once_more_without_it():
    import httpx

    from tests import test_gemini, test_openrouter

    for tests, brain_of, setting, field in (
        (test_openrouter, test_openrouter.brain_with, "openrouter_effort", "reasoning"),
        (test_gemini, test_gemini.key_brain, "gemini_key_effort", "reasoning_effort"),
    ):
        answers = [
            httpx.Response(400, json={"error": {"message": f"{field}: not supported"}}),
            httpx.Response(200, content=tests.sse(tests.delta("Yes."), "[DONE]")),
        ]
        brain, seen = brain_of(lambda r, left=answers: left.pop(0), **{setting: "high"})
        assert "".join(brain.stream("hi")) == "Yes."
        first, second = (json.loads(r.content) for r in seen)
        assert first[field] in ("high", {"effort": "high"}) and field not in second


def test_without_a_choice_the_requests_are_as_before():
    from tests import test_gemini, test_openrouter

    for brain, _ in (test_openrouter.brain_with(None), test_gemini.key_brain(None)):
        assert not {"reasoning", "reasoning_effort"} & set(brain.request("hi"))


def test_chatgpt_gets_its_effort_and_answers_when_openai_refuses_it(tmp_path):
    from tests import test_chatgpt as t

    openai = t.FakeOpenAI()
    url = f"{t.API}/responses"
    done = ['data: {"type": "response.output_text.delta", "delta": "Yes."}',
            'data: {"type": "response.completed"}']  # fmt: skip
    no = {"error": {"message": "Unsupported value: 'max' for reasoning.effort"}}
    openai.answer(url, t.Response(400, data=no), t.Response(lines=done))
    cfg = Config(claude=ClaudeConfig(chatgpt_model="gpt-6.2-sol", chatgpt_effort="max"))
    brain = t.ChatGPTBrain(cfg, t.Session(t.signed_in(tmp_path), openai), http=openai)
    assert "".join(brain.stream("hi")) == "Yes."
    sent = [call[2]["json"] for call in openai.calls if call[1] == url]
    assert sent[0]["reasoning"] == {"effort": "max"} and "reasoning" not in sent[1]


def test_the_gemini_plans_effort_is_a_model_of_its_own(tmp_path):
    from abdoh.claude.gemini import GeminiPlanBrain

    session = {"models": {"currentModelId": "gemini-helium-medium", "availableModels": [
        {"modelId": f"gemini-helium-{e.lower()}", "name": f"Gemini Helium ({e})"}
        for e in ("Low", "Medium")]}}  # fmt: skip
    cfg = Config(app_dir=tmp_path, claude=ClaudeConfig(gemini_model="gemini-helium-low"))
    brain = GeminiPlanBrain(cfg, setup=Some(folder=tmp_path))
    assert brain._model_for(session) == "gemini-helium-low"  # saved before there were efforts
    brain._main_model = before = brain._setup_now
    cfg.claude.gemini_effort = "high"  # it has none: the nearest
    assert brain._model_for(session) == "gemini-helium-medium"
    assert brain._setup_now != before  # a new conversation, with the new effort
    cfg.claude.gemini_model, cfg.claude.gemini_effort = "", "low"
    assert brain._model_for(session) == "gemini-helium-low"  # of the plan's default


# ----- the lists of models -----


def test_claude_code_says_the_plans_models(tmp_path):
    from abdoh.claude.code import plan_models

    answer = {"type": "control_response", "response": {"response": {"models": [
        {"value": "default", "displayName": "Default", "supportedEffortLevels": ["low", "max"]},
        {"value": "haiku", "displayName": "Haiku"}]}}}  # fmt: skip
    asked = []

    def popen(args, **kwargs):
        stdin = Some(write=asked.append, flush=lambda: None, close=lambda: None)
        lines = iter([json.dumps({"type": "system"}), json.dumps(answer)])
        return Some(stdin=stdin, stdout=lines, poll=lambda: 0, wait=lambda timeout: 0,
                    kill=lambda: None)  # fmt: skip

    found = plan_models(tmp_path / "claude.exe", popen=popen, workdir=tmp_path)
    assert [(m["id"], m["efforts"]) for m in found] == [("", ["low", "max"]), ("haiku", [])]
    assert len(asked) == 1 and json.loads(asked[0])["request"]["subtype"] == "initialize"


def test_openrouters_list_says_the_efforts():
    assert effort.openrouter({"supported_efforts": ["max", "low", "none"]}) == [
        "none", "low", "max"]  # fmt: skip
    assert effort.openrouter({"mandatory": True}) == effort.openrouter({}) == []
    assert "medium" in effort.openrouter({"supported_efforts": None})  # any of them


# ----- the phone, and asking for it -----


def test_the_phone_gets_model_and_effort_of_the_ai_that_answers():
    from abdoh.self_settings import ai_section

    cfg = Config(claude=ClaudeConfig(gemini_model="gemini-helium-low"))
    helium = {"id": "gemini-helium-medium", "name": "Gemini Helium", "efforts": ["low", "medium"],
              "ids": ["gemini-helium-low", "gemini-helium-medium"],
              "variants": {"low": "gemini-helium-low", "medium": "gemini-helium-medium"},
              }  # fmt: skip
    model, how = ai_section(cfg, "gemini", [helium])["settings"]
    assert model["key"] == "claude.gemini_model" and model["value"] == "gemini-helium-medium"
    assert how["key"] == "claude.gemini_effort" and how["value"] == "low"
    assert [c[1] for c in how["choices"]] == ["The model's own", "Low", "Medium"]
    many = [{"id": f"m{n}", "name": "M", "efforts": ["low"]} for n in range(300)]
    cfg.claude.openrouter_model = "m7"
    (only,) = ai_section(cfg, "openrouter", many)["settings"]  # the model: on the computer
    assert only["key"] == "claude.openrouter_effort"
    assert (
        ai_section(cfg, "openrouter", [{"id": "m7", "name": "M"}])["settings"][0]["value"] == "m7"
    )
    assert ai_section(cfg, "", many) is None


def test_the_ai_knows_which_effort_is_its_own():
    from abdoh.about import _thinking
    from abdoh.self_settings import for_claude

    cfg = Config(claude=ClaudeConfig(chatgpt_effort="high"))
    assert "effort high (setting claude.chatgpt_effort)" in _thinking(cfg, "chatgpt")
    assert "effort low (setting claude.effort)" in _thinking(cfg, "code")
    text = for_claude(cfg)
    assert text.count("claude.gemini_effort") == 1 and "claude.openrouter_effort" in text
