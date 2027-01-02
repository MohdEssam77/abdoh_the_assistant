"""Abdoh's chat with Gemini (story 171): a Gemini API key (Google's OpenAI-compatible endpoint,
a fake network) and the Gemini plan through Antigravity (a fake `agy acp`). Nothing goes online
or runs agy."""

import json
import time

import httpx
import pytest

from abdoh.claude import brain as brains
from abdoh.claude import gemini, health
from abdoh.claude.brain import BrainError
from abdoh.claude.gemini import DEFAULT_MODEL, GeminiKeyBrain, GeminiPlanBrain
from abdoh.claude.setup import SetupError, claude_state, set_gemini_key
from abdoh.config import ClaudeConfig, Config, load_config
from abdoh_core.ai.agents import agy_setup
from tests.test_codoh_antigravity import FakeAgy


def sse(*events):
    lines = []
    for event in events:
        lines += [f"data: {json.dumps(event) if not isinstance(event, str) else event}", ""]
    return "\n".join(lines).encode()


def delta(text):
    return {"choices": [{"delta": {"content": text}}]}


def key_brain(handler, **claude):
    seen = []

    def record(request):
        seen.append(request)
        return handler(request)

    cfg = Config(gemini_api_key="AIza-test", claude=ClaudeConfig(**claude))
    brain = GeminiKeyBrain(cfg, client=httpx.Client(transport=httpx.MockTransport(record)))
    brain.state = lambda: "no mode on"
    return brain, seen


# ----- a Gemini API key -----


def test_the_key_streams_the_answer_with_abdohs_instructions():
    answer = sse(delta("Turning the "), delta("lamp blue."), "[DONE]")
    brain, seen = key_brain(lambda r: httpx.Response(200, content=answer))
    assert "".join(brain.stream("make the lamp blue", image_png=b"png")) == "Turning the lamp blue."
    (request,) = seen
    assert str(request.url) == (
        "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    )
    assert request.headers["Authorization"] == "Bearer AIza-test"
    body = json.loads(request.content)
    assert body["model"] == DEFAULT_MODEL == "gemini-flash-latest" and body["stream"] is True
    system, user = body["messages"]
    assert "You are Abdoh" in system["content"] and "ACTION lamp" in system["content"]
    assert "through the Gemini API" in system["content"]
    text, image = user["content"]
    assert text["text"].startswith("[Abdoh now: no mode on]")
    assert image["image_url"]["url"] == "data:image/png;base64,cG5n"
    assert brain.ai() == "Gemini" and brain.status() == "Gemini API key (gemini-flash-latest)"


@pytest.mark.parametrize(
    "status, error, kind",
    [
        (400, "API key not valid. Please pass a valid API key.", brains.KEY),
        (403, "Permission denied", brains.KEY),
        (429, "Resource has been exhausted (e.g. check quota).", brains.LIMIT),
        (503, "The model is overloaded.", brains.BUSY),
        (404, "models/gemini-9 is not found", brains.MODEL),
        (502, "Bad gateway", brains.BUSY),
        (418, "I'm a teapot", ""),
    ],
)
def test_the_keys_problems_have_kinds(status, error, kind):
    brain, _ = key_brain(
        lambda r: httpx.Response(status, json=[{"error": {"message": error, "code": status}}])
    )
    with pytest.raises(BrainError) as found:
        list(brain.stream("hi"))
    assert found.value.kind == kind and error not in str(found.value)


def test_a_busy_gemini_is_asked_once_more():
    """Google's "high demand" 503 usually passes in a moment (story 207)."""
    answers = [httpx.Response(503, json=[{"error": {"message": "high demand"}}]),
               httpx.Response(200, content=sse(delta("Here it is."), "[DONE]"))]  # fmt: skip
    brain, seen = key_brain(lambda r: answers.pop(0))
    assert "".join(brain.stream("hi")) == "Here it is." and len(seen) == 2
    brain, seen = key_brain(lambda r: httpx.Response(503, json={"error": {"message": "busy"}}))
    with pytest.raises(BrainError, match="busy right now"):
        list(brain.stream("hi"))
    assert len(seen) == 2  # once more only
    brain, seen = key_brain(lambda r: httpx.Response(401, json={"error": {"message": "key"}}))
    with pytest.raises(BrainError):
        list(brain.stream("hi"))
    assert len(seen) == 1  # a rejected key isn't asked again


def test_the_keys_models():
    listed = {
        "data": [
            {"id": "models/gemini-3.5-pro"},
            {"id": "models/gemini-3.5-flash"},
            {"id": "models/text-embedding-004"},
            {"id": "models/gemini-3.5-flash-tts"},
        ]
    }

    def handler(request):
        assert request.headers["Authorization"] == "Bearer AIza-k"
        return httpx.Response(200, json=listed)

    gemini._models.update(at=0.0, list=[])
    found = gemini.key_models("AIza-k", httpx.Client(transport=httpx.MockTransport(handler)))
    assert [m["id"] for m in found] == [DEFAULT_MODEL, "gemini-3.5-pro", "gemini-3.5-flash"]
    assert found[1]["name"] == "Gemini 3.5 Pro"


@pytest.mark.real_key_checks
def test_whether_google_takes_the_key():
    def client(status):
        return httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(status)))

    assert gemini.key_works("AIza-k", client(200))
    assert not gemini.key_works("AIza-k", client(400))


def test_saving_the_key(app_dir):
    cfg = load_config(app_dir)
    with pytest.raises(SetupError, match="another service's key"):
        set_gemini_key(cfg, "sk-or-wrong")
    # Google's newer keys don't start with AIza: Google itself checks them
    assert set_gemini_key(cfg, " AQ.NewStyleKey ", check=lambda key: True) == ""
    assert set_gemini_key(cfg, " AIzaSyTest ") == ""
    cfg = load_config(app_dir)
    assert cfg.gemini_api_key == "AIzaSyTest" and cfg.has_gemini_key
    state = claude_state(cfg, find=lambda path: None)
    assert state["has_gemini_key"] and state["gemini_key_source"] == "file"
    assert "gemini_key" in state["present"] and state["gemini"]["state"] == "missing"
    assert isinstance(brains.brain_for(cfg, "gemini_key"), GeminiKeyBrain)
    set_gemini_key(cfg, "")
    assert load_config(app_dir).gemini_api_key is None


def test_just_the_key_answers(app_dir):
    cfg = load_config(app_dir)
    cfg.gemini_api_key = "AIzaSyTest"
    cfg.claude.backend = "gemini_key"
    assert isinstance(brains.make_brain(cfg, lambda path: None), GeminiKeyBrain)
    state = claude_state(cfg, find=lambda path: None)
    assert state["using"] == "gemini_key" and state["connected"]
    assert "Gemini API key" in state["summary"]


# ----- the Gemini plan, through Antigravity -----


class Plan:
    def __init__(self, tmp_path, fake, model=""):
        self.exe = tmp_path / "agy.exe"
        self.exe.write_text("agy")
        self.setup = agy_setup.AgySetup(
            tmp_path / "app", find=lambda: self.exe if self.exe.is_file() else None,
            ask=lambda exe, folder: agy_setup.account(exe, folder, popen=fake.popen, seconds=5),
            popen=fake.popen, run_later=lambda fn: fn(), get_version=lambda e: "1.5.2",
        )  # fmt: skip
        self.cfg = Config(app_dir=tmp_path / "app", claude=ClaudeConfig(gemini_model=model))
        self.brain = GeminiPlanBrain(self.cfg, self.setup, popen=fake.popen)
        self.brain.state = lambda: "no mode on"


def reading(call_id, path):
    return {"toolCallId": call_id, "kind": "read", "locations": [{"path": str(path)}]}


def test_the_plan_does_the_request_as_an_agent(tmp_path):
    asked = []
    folder = tmp_path / "work"
    folder.mkdir()

    def prompt(server, params):
        asked.append(params["prompt"])
        search = {"toolCallId": "t0", "kind": "fetch", "rawInput": {"query": "weather in Berlin"}}
        server.update({"sessionUpdate": "tool_call", "title": "weather in Berlin", **search})
        asked.append(server.ask(5, search))
        asked.append(server.ask(6, reading("t1", folder / "notes.txt")))
        asked.append(server.ask(7, reading("t2", tmp_path / "secrets.txt")))
        server.say("It's ")
        server.say("sunny.")

    fake = FakeAgy(prompt)
    plan = Plan(tmp_path, fake, model="gemini-3.8-flash-high")
    plan.cfg.claude.folders = [str(folder)]
    doing, steps = [], []
    plan.brain.on_activity, plan.brain.on_step = doing.append, steps.append
    assert "".join(plan.brain.stream("what's the weather?", image_png=b"png")) == "It's sunny."
    blocks, web, inside, outside = asked
    text = blocks[0]["text"]
    assert blocks[0]["type"] == "text" and "You are Abdoh" in text and "use your tools" in text
    assert "ACTION work" not in text and str(folder) in text  # its own tools, in claude.folders
    assert text.endswith("[Abdoh now: no mode on]\nwhat's the weather?")
    assert blocks[1] == {"type": "image", "mimeType": "image/png", "data": "cG5n"}
    assert web["optionId"] == "yes" and inside["optionId"] == "yes"
    assert outside["optionId"] == "no"  # not in claude.folders
    assert fake.proc.kwargs["cwd"] == folder
    assert doing == ["Searching the web"] and "weather in Berlin" in steps[0]
    assert fake.asked("session/set_model")[0]["modelId"] == "gemini-3.8-flash-high"
    assert "".join(plan.brain.stream("and tomorrow?")) == "It's sunny."
    # Persistent session: 1 session/new across turns, and turn 2 skips <abdoh_instructions>.
    assert len(fake.procs) == 1 and len(fake.asked("session/new")) == 1
    assert plan.brain.remembers is True
    assert "You are Abdoh" not in asked[4][0]["text"]
    assert asked[4][0]["text"].endswith("[Abdoh now: no mode on]\nand tomorrow?")
    assert plan.brain.ai() == "Gemini" and "Antigravity" in brains_about(plan.cfg)
    plan.brain.close()
    assert fake.proc.returncode == -9


def test_a_web_search_isnt_called_your_files(tmp_path):
    def prompt(server, params):
        for n, raw in enumerate(({"query": "US news today"}, {}, {"SearchPath": "C:/x"})):
            call = {"toolCallId": f"t{n}", "kind": "search", "title": "news", "rawInput": raw}
            server.update({"sessionUpdate": "tool_call", **call})
        server.say("Here's the news.")

    plan = Plan(tmp_path, FakeAgy(prompt))
    doing = []
    plan.brain.on_activity = doing.append
    assert "".join(plan.brain.stream("what's the news?")) == "Here's the news."
    assert doing == ["Searching the web", "Looking it up", "Looking through some files"]


def test_the_plan_blocks_grep_and_bash_outside_claude_folders(tmp_path):
    folder = tmp_path / "work"
    folder.mkdir()
    asked = []

    def prompt(server, params):
        grep = {
            "toolCallId": "g1",
            "kind": "search",
            "rawInput": {"path": str(tmp_path), "pattern": "x"},
        }
        asked.append(server.ask(5, grep))
        asked.append(
            server.ask(6, {"toolCallId": "b1", "kind": "execute", "rawInput": {"command": "dir"}})
        )
        server.say("Done.")

    fake = FakeAgy(prompt)
    plan = Plan(tmp_path, fake)
    plan.cfg.claude.folders = [str(folder)]
    assert "".join(plan.brain.stream("search")) == "Done."
    assert [a["optionId"] for a in asked] == ["no", "no"]


def test_the_plan_follows_abdohs_settings(tmp_path):
    asked = []

    def prompt(server, params):
        asked.append(
            server.ask(5, {"toolCallId": "t0", "kind": "fetch", "rawInput": {"query": "x"}})
        )
        asked.append(server.ask(6, {"toolCallId": "t1", "kind": "execute",
                                    "rawInput": {"command": "dir"}}))  # fmt: skip
        server.say("Okay.")

    fake = FakeAgy(prompt)
    plan = Plan(tmp_path, fake)
    plan.cfg.claude.allow_web = False
    assert "".join(plan.brain.stream("look it up")) == "Okay."
    assert [a["optionId"] for a in asked] == ["no", "yes"]  # files on, the web off
    plan.cfg.claude.allow_files = False
    assert plan.brain.folder() == plan.setup.folder / "chat"  # neither: an empty folder


def test_the_plan_has_no_action_work(tmp_path):
    from abdoh.commands.registry import CommandRegistry
    from abdoh.router import Router

    plan = Plan(tmp_path, FakeAgy(lambda server, params: server.say("Hi.")))
    router = Router(plan.cfg, CommandRegistry(tmp_path / "none.yaml"), brain=plan.brain)
    assert not router._can_work(plan.brain)


def brains_about(cfg):
    from abdoh.about import about

    return about(cfg, "gemini")


def test_no_pictures_when_antigravity_takes_none(tmp_path):
    asked = []
    fake = FakeAgy(lambda server, params: asked.append(params["prompt"]), images=False)
    list(Plan(tmp_path, fake).brain.stream("look", image_png=b"png"))
    assert len(asked[0]) == 1


def test_the_plans_problems_have_kinds(tmp_path):
    plan = Plan(tmp_path, FakeAgy(signed_in=False))
    with pytest.raises(BrainError) as found:
        list(plan.brain.stream("hi"))
    assert found.value.kind == brains.SIGNED_OUT and "sign in" in str(found.value)

    fake = FakeAgy()
    fake.error = {"code": -32603, "message": "Quota exceeded for Gemini"}
    with pytest.raises(BrainError) as found:
        list(Plan(tmp_path, fake).brain.stream("hi"))
    assert found.value.kind == brains.LIMIT

    fake = FakeAgy(lambda server, params: server.die())
    with pytest.raises(BrainError) as found:
        list(Plan(tmp_path, fake).brain.stream("hi"))
    assert found.value.kind == brains.UNREACHABLE

    plan = Plan(tmp_path, FakeAgy())
    plan.exe.unlink()
    with pytest.raises(BrainError, match="isn't installed"):
        list(plan.brain.stream("hi"))


def test_a_used_up_plan_isnt_spoken_as_the_answer(tmp_path):
    """Antigravity says it like an answer: Abdoh said "Individual quota reached..." and never
    went on to the next AI."""
    from tests.test_codoh_antigravity import USED_UP

    plan = Plan(tmp_path, FakeAgy(lambda server, params: server.say(USED_UP)))
    with pytest.raises(BrainError) as error:
        list(plan.brain.stream("Hi"))
    assert error.value.kind == "limit" and error.value.limit
    assert 2 * 3600 < error.value.resets_at - time.time() < 2 * 3600 + 12 * 60


def test_the_plan_joins_automatic_once_signed_in(app_dir, monkeypatch):
    fake = FakeAgy()
    plan = Plan(app_dir, fake)
    monkeypatch.setattr(agy_setup, "shared", lambda folder: plan.setup)
    cfg = load_config(app_dir)
    cfg.gemini_api_key = "AIzaSyTest"
    order = brains.auto_accounts(cfg, lambda path: None)
    assert order == ["gemini", "gemini_key"]  # the plan before the key
    assert isinstance(brains.brain_for(cfg, "gemini"), GeminiPlanBrain)
    state = claude_state(cfg, find=lambda path: None)
    assert state["using"] == "gemini" and state["connected"]
    assert state["gemini"]["state"] == "ready" and "Gemini plan" in state["summary"]
    fake.signed_in = False
    plan.setup.refresh()
    assert brains.auto_accounts(cfg, lambda path: None) == ["gemini_key"]
    assert brains.brain_for(cfg, "gemini") is None
    assert isinstance(brains.brain_for(cfg, "gemini", chosen=True), GeminiPlanBrain)


def test_tests_never_find_a_real_antigravity(app_dir):
    cfg = load_config(app_dir)
    assert not brains.has_account(cfg, "gemini")
    assert agy_setup.shared(app_dir).status()["state"] == "missing"
    assert health.GEMINI == "gemini"


def test_the_plan_reuses_apart_session_and_rotates_on_model_change(tmp_path):
    asked = []

    def prompt(server, params):
        asked.append((params["sessionId"], params["prompt"][0]["text"]))
        server.update(
            {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "ok"}},
            session=params["sessionId"],
        )

    fake = FakeAgy(prompt)
    plan = Plan(tmp_path, fake, model="gemini-2.5-flash")

    # Main conversation reuses 1 session across turns.
    assert "".join(plan.brain.stream("turn 1")) == "ok"
    assert "".join(plan.brain.stream("turn 2")) == "ok"
    assert len(fake.asked("session/new")) == 1
    main_sid = asked[0][0]
    assert asked[1][0] == main_sid

    # apart(raw=True) gets its own dedicated session reused across steps, without touching main.
    with plan.brain.apart(30.0, raw=True):
        assert "".join(plan.brain.stream("step 1")) == "ok"
        assert "".join(plan.brain.stream("step 2")) == "ok"
    assert len(fake.asked("session/new")) == 2
    apart_sid = asked[2][0]
    assert apart_sid != main_sid and asked[3][0] == apart_sid
    assert asked[2][1] == "step 1" and asked[3][1] == "step 2"

    # Main conversation is still intact after apart().
    assert "".join(plan.brain.stream("turn 3")) == "ok"
    assert asked[4][0] == main_sid

    # Changing the model rotates cleanly to a fresh main session.
    plan.cfg.claude.gemini_model = "gemini-2.5-pro"
    assert "".join(plan.brain.stream("turn 4")) == "ok"
    assert len(fake.asked("session/new")) == 3
    assert asked[5][0] != main_sid
    plan.brain.close()


def test_the_plan_is_told_today_when_it_starts_over_within_a_request(tmp_path):
    asked = []
    fake = FakeAgy(lambda server, params: (asked.append(str(params["prompt"])), server.say("ok")))
    brain = Plan(tmp_path, fake).brain
    brain.catch_up = lambda: "TODAY so far. "
    for text in ("one", "two"):
        "".join(brain.stream(text))
    brain._main_turns = brain.MAX_TURNS
    "".join(brain.stream("three"))
    assert ["TODAY" in a for a in asked] == [True, False, True]
    brain.close()


def test_the_plan_says_when_it_starts_a_new_conversation(tmp_path):
    """It started over after 25 quiet minutes or 20 requests without saying so, so nobody told
    it what you had talked about today."""
    fake = FakeAgy(lambda server, params: server.say("ok"))
    brain = Plan(tmp_path, fake).brain
    assert brain.remembers and brain.fresh
    ask = lambda: "".join(brain.stream("hi"))  # noqa: E731
    ask()
    assert not brain.fresh
    brain._main_last_at -= brain.IDLE_SECONDS + 1
    assert brain.fresh
    ask()
    assert not brain.fresh and len(fake.asked("session/new")) == 2
    brain._main_turns = brain.MAX_TURNS
    assert brain.fresh
    ask()
    assert not brain.fresh and len(fake.asked("session/new")) == 3
    brain.forget()  # today's conversation was deleted
    assert brain.fresh
    ask()
    assert not brain.fresh and len(fake.asked("session/new")) == 4
    brain.close()


def test_the_plan_is_told_what_you_connect_while_it_runs(tmp_path):
    from abdoh.roles.store import RoleStore

    asked = []

    def prompt(server, params):
        asked.append(params["prompt"][0]["text"])
        server.update(
            {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "ok"}},
            session=params["sessionId"],
        )

    fake = FakeAgy(prompt)
    plan = Plan(tmp_path, fake)
    "".join(plan.brain.stream("hello"))
    roles = RoleStore(plan.cfg.app_dir / "roles.yaml")
    roles.save_item({"name": "Pirate", "instructions": "Talk like a pirate."})
    "".join(plan.brain.stream("be my pirate"))
    "".join(plan.brain.stream("thanks"))
    assert "<abdoh_instructions>" in asked[0] and "Pirate" not in asked[0]
    assert "Pirate" in asked[1] and "<abdoh_instructions>" not in asked[1]
    assert asked[1].endswith("be my pirate") and "Pirate" not in asked[2]
    plan.brain.close()


def test_just_after_abdoh_starts_an_installed_plan_counts(app_dir, monkeypatch):
    later = []
    fake = FakeAgy()
    plan = Plan(app_dir, fake)
    plan.setup._later = later.append  # the check hasn't finished yet
    monkeypatch.setattr(agy_setup, "shared", lambda folder: plan.setup)
    cfg = load_config(app_dir)
    assert plan.setup.status()["state"] == "checking"
    assert brains.auto_accounts(cfg, lambda path: None) == ["gemini"]
    fake.signed_in = False
    later.pop()()
    assert plan.setup.status()["state"] == "signed_out"
    assert brains.auto_accounts(cfg, lambda path: None) == []


def test_the_plan_warmup_preopens_session_and_cancel_preserves_it(tmp_path):
    import threading
    import time

    asked = []
    in_second = threading.Event()

    def prompt(server, params):
        idx = len(asked)
        asked.append((params["sessionId"], params["prompt"][0]["text"]))
        if idx == 1:
            server.update(
                {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "a"}},
                session=params["sessionId"],
            )
            in_second.set()
            server.cancelled.wait(2.0)
            return
        server.update(
            {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "ok"}},
            session=params["sessionId"],
        )

    fake = FakeAgy(prompt)
    plan = Plan(tmp_path, fake, model="gemini-helium-low")

    # warm_up() pre-opens the session and sets the model before Turn 1 arrives.
    plan.brain.warm_up()
    deadline = time.monotonic() + 3.0
    while not plan.brain._main_sid and time.monotonic() < deadline:
        time.sleep(0.02)
    assert plan.brain._main_sid
    assert len(fake.asked("session/new")) == 1
    assert fake.asked("session/set_model")[0]["modelId"] == "gemini-helium-low"

    # Turn 1 reuses the pre-opened session AND still includes <abdoh_instructions>.
    assert "".join(plan.brain.stream("turn 1")) == "ok"
    assert len(fake.asked("session/new")) == 1
    assert "<abdoh_instructions>" in asked[0][1]

    # Turn 2 gets interrupted mid-stream (barge-in -> chunks.close() + cancel).
    gen = plan.brain.stream("turn 2")
    assert next(gen) == "a"
    assert in_second.wait(1.0)
    gen.close()

    # Turn 3 STILL reuses the exact same ACP session without re-sending <abdoh_instructions>.
    assert "".join(plan.brain.stream("turn 3")) == "ok"
    assert len(fake.asked("session/new")) == 1
    assert asked[2][0] == asked[0][0]
    assert "<abdoh_instructions>" not in asked[2][1]
    plan.brain.close()


def test_after_a_crash_the_plan_still_warms_up(tmp_path):
    """Before: one crash, and Gemini was never made ready ahead of a question again."""
    from tests.test_codoh_antigravity import wait_for

    fake = FakeAgy(lambda server, params: server.die())
    plan = Plan(tmp_path, fake)
    with pytest.raises(BrainError):
        list(plan.brain.stream("hi"))
    began = len(fake.procs)
    plan.brain.warm_up()
    wait_for(lambda: len(fake.procs) > began)
    plan.brain.close()
    began = len(fake.procs)
    plan.brain.warm_up()  # closed for good: it stays closed
    time.sleep(0.1)
    assert len(fake.procs) == began
