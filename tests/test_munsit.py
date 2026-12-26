"""Munsit (CNTXT AI's cloud) hears Arabic beside the speech model on this computer."""

import threading
from types import SimpleNamespace

import numpy as np
import pytest

from abdoh.audio import munsit
from abdoh.audio.munsit import Munsit, MunsitError, is_arabic, text_of
from abdoh.audio.stt import (
    PARAKEET_DIR,
    PARAKEET_FILES,
    ParakeetTranscriber,
    WhisperTranscriber,
    load_transcriber,
    make_transcriber,
)
from abdoh.config import Config, load_config

SPEECH = np.ones(16000, dtype=np.int16).tobytes()  # one second


class Answer:
    def __init__(self, payload, status=200):
        self.payload, self.status_code = payload, status
        self.text = str(payload)

    def json(self):
        if isinstance(self.payload, str):
            raise ValueError("not JSON")
        return self.payload


def fake_post(payload, status=200, calls=None, wait=None):
    def post(url, headers, files, data, timeout):
        if calls is not None:
            calls.append({"url": url, "headers": headers, "files": files, "data": data})
        if wait is not None:
            wait.wait(5)
        return Answer(payload, status)

    return post


def munsit_with(payload, status=200, calls=None, **kwargs):
    return Munsit(
        "key-1", post=fake_post(payload, status, calls), encode=lambda a: b"mp3", **kwargs
    )


# ----- asking Munsit -----


def test_it_sends_an_mp3_with_the_key_and_the_model():
    calls = []
    assert munsit_with({"text": " كيف حالك "}, calls=calls).transcribe(SPEECH) == "كيف حالك"
    (call,) = calls
    assert call["url"] == "https://api.cntxt.tools/audio/transcribe"
    assert call["headers"] == {"Authorization": "Bearer key-1"}
    assert call["files"]["file"] == ("request.mp3", b"mp3", "audio/mpeg")
    assert call["data"] == {"model": "munsit-en-ar"}


@pytest.mark.parametrize(
    "payload",
    [
        {"text": "مرحبا"},
        {"transcription": "مرحبا"},
        {"transcript": "مرحبا"},
        {"data": {"text": "مرحبا"}},
        {"result": {"transcription": "مرحبا"}},
        "مرحبا",
    ],
)
def test_the_text_is_found_where_it_is(payload):
    assert text_of(payload) == "مرحبا"


def test_munsits_real_answer_is_read():
    answer = {
        "statusCode": 200,
        "data": {"transcriptionId": "a2d3", "transcription": " كيف حالك ", "summary": ""},
        "message": "Success",
    }
    assert text_of(answer) == "كيف حالك"
    answer["data"]["transcription"] = ""  # it heard no words: not an error
    assert text_of(answer) == ""


def test_an_answer_without_text_is_an_error():
    with pytest.raises(MunsitError):
        text_of({"status": "ok"})


def test_a_refused_key_says_so():
    with pytest.raises(MunsitError, match="refused the key"):
        munsit_with({}, status=401).transcribe(SPEECH)


def test_a_failed_request_is_an_error():
    def post(*a, **k):
        raise OSError("no network")

    with pytest.raises(MunsitError, match="Couldn't reach"):
        Munsit("k", post=post, encode=lambda a: b"").transcribe(SPEECH)


def test_real_mp3_encoding_works():
    pytest.importorskip("lameenc")
    mp3 = munsit.to_mp3(SPEECH)
    assert len(mp3) > 100 and (mp3[:3] == b"ID3" or mp3[0] == 0xFF)


def test_arabic_is_told_from_other_writing():
    assert is_arabic("كيف حالك")
    assert is_arabic("افتح Spotify")  # mostly Arabic
    assert not is_arabic("What time is it?")
    assert not is_arabic("")
    assert not is_arabic("123")


def test_short_audio_isnt_sent():
    assert munsit_with({"text": "x"}).start(b"\0\0" * 1600) is None  # a warm-up


def test_its_text_is_used_only_when_it_is_arabic():
    assert munsit_with({"text": "مرحبا"}).result(munsit_with({"text": "مرحبا"}).start(SPEECH))
    english = munsit_with({"text": "hello there"})
    assert english.result(english.start(SPEECH)) == ""


def test_a_failure_or_a_slow_answer_falls_back_to_the_local_text():
    broken = munsit_with({}, status=500)
    assert broken.result(broken.start(SPEECH)) == ""
    never = threading.Event()
    slow = Munsit("k", post=fake_post({"text": "مرحبا"}, wait=never), encode=lambda a: b"")
    slow.timeout = 0.05
    assert slow.result(slow.start(SPEECH)) == ""
    never.set()


# ----- beside the model on this computer -----


class FakeParakeet:
    def recognize(self, samples, sample_rate):
        return "Kay if hallak"


def parakeet(tmp_path, arabic=None):
    transcriber = ParakeetTranscriber(tmp_path, make_model=lambda *a, **k: FakeParakeet())
    transcriber.arabic = arabic
    return transcriber


def test_arabic_from_munsit_wins_and_is_spoken_back_in_arabic(tmp_path):
    transcriber = parakeet(tmp_path, munsit_with({"text": "كيف حالك"}))
    assert transcriber.transcribe(SPEECH) == "كيف حالك"
    assert transcriber.last_language == "ar"


def test_english_stays_with_the_local_model(tmp_path):
    transcriber = parakeet(tmp_path, munsit_with({"text": "how are you"}))
    assert transcriber.transcribe(SPEECH) == "Kay if hallak"
    assert transcriber.last_language == "en"


def test_without_munsit_nothing_changes(tmp_path):
    assert parakeet(tmp_path).transcribe(SPEECH) == "Kay if hallak"


# ----- the settings -----


def app(tmp_path, **settings) -> Config:
    folder = tmp_path / PARAKEET_DIR
    folder.mkdir(parents=True)
    for name in PARAKEET_FILES:
        (folder / name).write_bytes(b"data")
    return Config(app_dir=tmp_path, **settings)


def test_talk_in_the_room_never_goes_to_munsit(tmp_path):
    """Listened to for a wake-up call's answer: it may be anybody's."""
    asked = []
    cloud = SimpleNamespace(start=asked.append, result=lambda f: "")
    transcriber = parakeet(tmp_path, cloud)
    transcriber.transcribe(b"\1\0" * 16000, here=True)
    assert not asked
    transcriber.transcribe(b"\1\0" * 16000)
    assert len(asked) == 1


def test_with_munsit_english_keeps_parakeet_and_arabic_goes_to_the_cloud(tmp_path):
    cfg = app(tmp_path, languages=["en", "ar"], arabic_speech="munsit", munsit_api_key="k")
    transcriber = make_transcriber(cfg)
    assert isinstance(transcriber, ParakeetTranscriber)
    assert transcriber.languages == ["en"]
    assert isinstance(transcriber.arabic, Munsit)


def test_whisper_stays_the_default_for_arabic(tmp_path):
    transcriber = make_transcriber(app(tmp_path, languages=["en", "ar"]))
    assert isinstance(transcriber, WhisperTranscriber) and transcriber.arabic is None


def test_munsit_without_a_key_uses_whisper(tmp_path):
    cfg = app(tmp_path, languages=["en", "ar"], arabic_speech="munsit")
    transcriber = make_transcriber(cfg)
    assert isinstance(transcriber, WhisperTranscriber) and transcriber.arabic is None


def test_only_arabic_with_munsit_keeps_english_here(tmp_path):
    cfg = app(tmp_path, languages=["ar"], arabic_speech="munsit", munsit_api_key="k")
    assert cfg.local_languages == ["en"]
    assert isinstance(make_transcriber(cfg), ParakeetTranscriber)


def test_munsit_comes_along_when_parakeet_fails_to_load(tmp_path):
    cfg = app(tmp_path, languages=["en", "ar"], arabic_speech="munsit", munsit_api_key="k")

    class Broken(ParakeetTranscriber):
        def warm_up(self):
            raise RuntimeError("damaged")

    def make(cfg):
        broken = Broken(tmp_path / PARAKEET_DIR)
        broken.arabic = Munsit("k")
        return broken

    class Whisper(WhisperTranscriber):
        def warm_up(self):
            pass

    loaded = load_transcriber(cfg, make=make, fallback=lambda c, fallback: Whisper("base.en"))
    assert isinstance(loaded.arabic, Munsit)


def test_the_key_and_choice_are_read_from_the_app_folder(tmp_path):
    (tmp_path / ".env").write_text("MUNSIT_API_KEY=abc\n", encoding="utf-8")
    (tmp_path / "config.yaml").write_text(
        'languages: ["en", "ar"]\narabic_speech: "munsit"\n', encoding="utf-8"
    )
    cfg = load_config(tmp_path)
    assert cfg.munsit_api_key == "abc" and cfg.uses_munsit


def test_an_unknown_choice_goes_back_to_whisper(tmp_path):
    (tmp_path / "config.yaml").write_text('arabic_speech: "siri"\n', encoding="utf-8")
    assert load_config(tmp_path).arabic_speech == "whisper"


def test_clear_english_and_german_skip_munsit_cloud_while_arabic_and_codeswitch_still_call_it(
    tmp_path,
):
    from abdoh.audio.stt import clearly_non_arabic

    assert clearly_non_arabic("What do I have to do today?")
    assert clearly_non_arabic("Wie spät ist es heute?")
    assert clearly_non_arabic("scroll down")
    assert clearly_non_arabic("okay")
    # Arabic phonetics and code-switched Arabic+English must NOT skip Munsit.
    assert not clearly_non_arabic("Kay if hallak")
    assert not clearly_non_arabic("shu il waqt")
    assert not clearly_non_arabic("ifta Spotify")
    assert not clearly_non_arabic("Spotify")
    assert not clearly_non_arabic("")

    calls = []

    class EnParakeet:
        def recognize(self, samples, sample_rate):
            return "What do I have to do today?"

    tr = ParakeetTranscriber(tmp_path, make_model=lambda *a, **k: EnParakeet())
    tr.arabic = munsit_with({"text": "What do I have to do today?"}, calls=calls)
    assert tr.transcribe(SPEECH) == "What do I have to do today?"
    assert calls == []  # zero Munsit cloud calls for clear English!
