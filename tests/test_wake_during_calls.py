"""With "wake during calls" off, the wake word does nothing while another app records."""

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
