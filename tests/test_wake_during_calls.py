"""With "wake during calls" off, the wake word does nothing while another app records."""

from types import SimpleNamespace

from test_daemon import StubRouter, make_daemon

from abdoh.config import Config


def daemon_on_a_call(**cfg):
    daemon = make_daemon(StubRouter({}), cfg=Config(**cfg))
    daemon._others_recording = lambda: ["discord"]
    return daemon


def test_by_default_it_wakes_during_a_call():
    assert Config().wake_during_calls
    assert daemon_on_a_call()._may_wake()


def test_off_it_stays_asleep_during_a_call_only():
    daemon = daemon_on_a_call(wake_during_calls=False)
    assert not daemon._may_wake()
    daemon._others_recording = lambda: []
    assert daemon._may_wake()


def test_the_listener_drops_a_wake_word_it_may_not_take():
    from fakes import FakeMic, FakeTranscriber, FakeWakeWord
    from test_daemon import FakeSpeaker

    from abdoh.audio.listener import listen_for_request

    woke = []
    heard = listen_for_request(
        FakeMic([bytes(2560)] * 3),
        FakeWakeWord(fire_on=1),
        FakeTranscriber([]),
        FakeSpeaker(),
        Config(),
        on_wake=lambda: woke.append(True),
        may_wake=lambda: False,
    )
    assert heard is None and woke == []


def test_the_ai_is_told_about_the_call(tmp_path):
    from abdoh.commands.registry import CommandRegistry
    from abdoh.router import Router

    class Brain:
        def stream(self, prompt, image=None):
            prompts.append(prompt)
            yield "ACTION ignore: not for me\n"

    prompts: list[str] = []
    path = tmp_path / "commands.yaml"
    path.write_text("[]", encoding="utf-8")
    router = Router(Config(app_dir=tmp_path), CommandRegistry(path))
    router.brain = Brain()
    router.on_call = lambda: True
    assert " ".join(router.handle("we could do it on friday", woken=True)) == ""
    assert "in a call or meeting" in prompts[-1]
    " ".join(router.handle("tell me about friday"))  # typed: surely meant for Abdoh
    assert "in a call or meeting" not in prompts[-1]


def test_a_wake_word_while_watching_may_be_a_mistake_too(tmp_path):
    from abdoh.commands.registry import CommandRegistry
    from abdoh.router import Router

    path = tmp_path / "commands.yaml"
    path.write_text("[]", encoding="utf-8")
    router = Router(Config(app_dir=tmp_path), CommandRegistry(path))
    router.watch = SimpleNamespace(active=True, suggest=False, goal="the form")
    router.brain = object()
    asked = []
    router._ask = lambda prompt, *a, **k: asked.append(prompt) or ""
    router._ask_claude("we go on friday", "we go on friday", woken=True)
    assert "Said right after your wake word" in asked[0]


def test_watching_in_a_call_listens_as_ever_unless_set_to_stop():
    for setting, listens in (("listen", True), ("warn", True), ("stop", False)):
        daemon = daemon_on_a_call(watching_in_calls=setting)
        daemon._watch_on = lambda: True
        assert daemon._talks_freely() is listens, setting
    daemon._others_recording = lambda: []  # the call is over
    daemon._call_seen = (float("-inf"), True)
    assert daemon._talks_freely()


def test_the_ai_is_told_about_a_call_while_watching_when_set(tmp_path):
    from abdoh.commands.registry import CommandRegistry
    from abdoh.router import Router

    path = tmp_path / "commands.yaml"
    path.write_text("[]", encoding="utf-8")
    router = Router(Config(app_dir=tmp_path), CommandRegistry(path))
    router.watch = SimpleNamespace(active=True, suggest=False, goal="the form")
    router.brain = object()
    asked = []
    router._ask = lambda prompt, *a, **k: asked.append(prompt) or ""
    router._ask_claude("next page", "next page", aside=True)  # as it is by default
    router.warn_watching = lambda: True
    router._ask_claude("next page", "next page", aside=True)
    assert [("in a call or meeting" in p) for p in asked] == [False, True]
