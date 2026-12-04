"""Munsit's Arabic voices (CNTXT AI's cloud), with a fake network and fake speakers."""

import io
import wave

import numpy as np
import pytest
from test_piper_voice import RATE, Output, speaker

from abdoh.config import Config
from abdoh.speech.munsit_voice import (
    Growing,
    MunsitVoice,
    MunsitVoiceError,
    is_munsit,
    list_voices,
    speed_for,
    voice_id,
)
from abdoh.speech.piper_voice import your_voices

HELLO = "مرحبا كيف حالك"


class Answer:
    def __init__(self, status=200, headers=None, content=b"", data=None):
        self.status_code = status
        self.headers = headers or {}
        self.content = content
        self._data = data

    def json(self):
        return self._data

    def read(self):
        return b'{"errorMessage": "nope"}'


def pcm(n: int) -> bytes:
    return np.arange(n, dtype="<i2").tobytes()


def streaming(chunks, status=200, calls=None):
    def stream(url, headers, body, timeout):
        if calls is not None:
            calls.append((url, headers, body))
        closed = []
        answer = Answer(status, {"content-type": "audio/raw;codec=pcm16;rate=24000;channels=1"})
        return answer, iter(chunks), lambda: closed.append(True)

    return stream


def test_names_and_speed():
    assert is_munsit("munsit:ar-najdi-male-2") and not is_munsit("ar_JO-kareem-medium")
    assert voice_id("munsit:ar-najdi-male-2") == "ar-najdi-male-2"
    assert speed_for(1.0) == 1.0
    assert speed_for(0.5) == 1.2 and speed_for(2.0) == 0.7  # within what Munsit takes


def test_a_sentence_is_streamed_with_the_key_and_the_voice():
    calls = []
    voice = MunsitVoice("key-1", "ar-najdi-male-2", stream=streaming([pcm(100)], calls=calls))
    source, rate = voice.stream_audio(HELLO)
    source.finished.wait(1)
    assert rate == 24000 and len(source) == 100
    assert np.array_equal(source.part(10, 20), np.arange(10, 20))
    url, headers, body = calls[0]
    assert url == "https://api.munsit.com/api/v1/text-to-speech/faseeh-v1-preview"
    assert headers["x-api-key"] == "key-1"
    assert body["voice_id"] == "ar-najdi-male-2" and body["text"] == HELLO
    assert body["streaming"] is True and 0 <= body["stability"] <= 1


def test_a_sample_split_between_chunks_is_kept_whole():
    data = pcm(5)
    source = Growing(iter([data[:3], data[3:]]))
    source.finished.wait(1)
    assert np.array_equal(source.part(0, 5), np.arange(5))


@pytest.mark.parametrize(("status", "said"), [(401, "refused the key"), (402, "credits")])
def test_a_refusal_is_an_error_before_any_sound(status, said):
    voice = MunsitVoice("k", "v", stream=streaming([], status=status))
    with pytest.raises(MunsitVoiceError, match=said):
        voice.stream_audio(HELLO)


def test_a_whole_wav_for_the_phone():
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(24000)
        out.writeframes(pcm(240))
    voice = MunsitVoice("k", "v", post=lambda *a, **k: Answer(content=buffer.getvalue()))
    audio, rate = voice.synthesize_audio(HELLO)
    assert rate == 24000 and len(audio) == 240


def test_its_arabic_voices_are_listed():
    voices = [
        {"voice_id": "ar-najdi-male-2", "name": "fahad", "gender": "male",
         "dialect": ["najdi"], "languages": ["ar", "en"], "tags": ["conversational"]},
        {"voice_id": "x1", "name": "Jake - American", "gender": "male",
         "dialect": ["american"], "languages": ["en"]},
        {"voice_id": "x2", "name": "Lama", "gender": "female", "dialect": ["hijazi"],
         "languages": ["ar"]},
    ]  # fmt: skip
    listed = list_voices("k", get=lambda *a, **k: Answer(data=voices))
    assert [v["name"] for v in listed] == ["munsit:x2", "munsit:ar-najdi-male-2"]
    assert listed[1]["label"] == "Fahad (Najdi, male)"


# ----- spoken by the Piper speaker -----


class Cloud:
    """A Munsit voice that sends `samples`, or fails."""

    def __init__(self, samples=300, fail=False):
        self.samples, self.fail = samples, fail

    def stream_audio(self, text, length_scale=1.0):
        if self.fail:
            raise MunsitVoiceError("Couldn't reach Munsit")
        return Growing(iter([pcm(self.samples)[:200], pcm(self.samples)[200:]])), RATE


def arabic_speaker(cloud, output):
    piper = speaker(installed=("en_US-lessac-medium", "ar_JO-kareem-medium"), output=output)
    piper.voices = {"ar": "munsit:v"}
    piper._loaded["munsit:v"] = cloud
    return piper


def test_the_munsit_voice_plays_as_it_arrives():
    output = Output()
    piper = arabic_speaker(Cloud(300), output)
    piper.say(HELLO)
    assert len(output.samples()) == 300 and output.events[-2:] == ["stop", "close"]
    assert not piper.made  # nothing made on this computer


def test_without_munsit_kareem_says_it():
    output = Output()
    piper = arabic_speaker(Cloud(fail=True), output)
    piper.say(HELLO)
    assert piper.made and piper.made[0][0] == "ar_JO-kareem-medium.onnx"
    assert len(output.samples()) > 0


def test_a_munsit_voice_needs_its_key():
    chosen = Config(piper_voice_ar="munsit:v")
    assert "ar" not in your_voices(chosen)  # no key: Piper's Arabic voice
    assert your_voices(Config(piper_voice_ar="munsit:v", munsit_api_key="k"))["ar"] == "munsit:v"
    assert your_voices(Config())["ar"] == "ar_JO-kareem-medium"
