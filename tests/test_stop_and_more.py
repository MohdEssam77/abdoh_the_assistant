"""Told to stop watching or controlling along with something else: both are done."""

from abdoh.local_skills import besides_stopping, stop_control, stop_request, stop_watching


def test_the_rest_of_the_sentence_is_kept():
    rest = besides_stopping("Play the video and stop controlling.", stop_control)
    assert rest == "Play the video"
    assert besides_stopping("Stop watching, then open Word", stop_watching) == "open Word"
    typed = "Type hello, world and stop controlling"
    assert besides_stopping(typed, stop_control) == "Type hello, world"


def test_only_being_told_to_stop_has_no_rest():
    for said in ("stop controlling", "Okay, thanks, stop controlling.", "Great. Stop controlling."):
        assert besides_stopping(said, stop_control) == "", said


def test_dont_stop_listening_goes_on_listening():
    for said in ("don't stop listening", "Never stop listening.", "stop listening to the news"):
        assert stop_request(said, loose=True) != "stop_listening", said
    for said in ("okay just stop listening to me", "you can stop listening, thanks"):
        assert stop_request(said, loose=True) == "stop_listening", said
