"""Arabic speech recognition in the cloud: CNTXT AI's Munsit (munsit-en-ar).

Chosen in Settings → Speech recognition when you speak Arabic (`arabic_speech: munsit`, the
key as MUNSIT_API_KEY in .env). What you say goes to Munsit while the model on this computer
hears it too; when Munsit wrote Arabic, that's what you said, otherwise the local model's text
is used (English, German...). If Munsit doesn't answer in time, the local text is used.

The API (docs.munsit.com; keys at app.munsit.com/en/api-keys): POST an .mp3 as multipart
`file`, with `model=munsit-en-ar`, and the key as a Bearer token. Its answer is
{"data": {"transcription": ...}}; `text_of` also reads other likely shapes.
"""

import logging
import re
import threading
from collections.abc import Callable
from concurrent.futures import Future

import numpy as np

log = logging.getLogger(__name__)

URL = "https://api.cntxt.tools/audio/transcribe"
# The docs say munsit-1, but the service takes "munsit" or "munsit-en-ar" (2026-12-04): the
# second also hears the English in an Arabic sentence ("افتح Spotify").
MODEL = "munsit-en-ar"
SAMPLE_RATE = 16000
TIMEOUT_SECONDS = 10.0  # longer than this, and the local model's text is used
MIN_SECONDS = 0.3  # shorter audio (a warm-up, a click) isn't sent
_ARABIC = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]")
_LETTER = re.compile(r"[^\W\d_]")


class MunsitError(RuntimeError):
    """Munsit couldn't be asked, or its answer had no text; the message is for the log."""


def to_mp3(audio: bytes, sample_rate: int = SAMPLE_RATE) -> bytes:
    """16-bit mono PCM as MP3 (the only format Munsit lists)."""
    import lameenc

    encoder = lameenc.Encoder()
    encoder.set_bit_rate(32)  # 16 kHz mono speech: crisp for ASR, half the upload size
    encoder.set_in_sample_rate(sample_rate)
    encoder.set_channels(1)
    encoder.set_quality(7)  # fastest LAME preset: encodes 3 s of speech in ~3 ms
    pcm = np.frombuffer(audio, dtype=np.int16).tobytes()
    return bytes(encoder.encode(pcm) + encoder.flush())


def text_of(payload) -> str:
    """The text in Munsit's answer, which is {"statusCode": 200, "data": {"transcription":
    "...", ...}} (seen 2026-12-04; "" when it heard no words). Other likely shapes are read
    too, in case it changes."""
    if isinstance(payload, str):
        return payload.strip()
    if isinstance(payload, dict):
        for key in ("transcription", "text", "transcript", "result"):
            value = payload.get(key)
            if isinstance(value, str):
                return value.strip()
        for key in ("data", "result"):
            inner = payload.get(key)
            if isinstance(inner, dict | str):
                try:
                    return text_of(inner)
                except MunsitError:
                    pass
    raise MunsitError(f"No text in Munsit's answer: {str(payload)[:200]!r}")


def is_arabic(text: str) -> bool:
    """Written in Arabic, at least a good part of it ("افتح Spotify" too): Munsit heard
    Arabic. English it heard comes back in Latin letters, and the local text is used."""
    letters = _LETTER.findall(text)
    if not letters:
        return False
    return len(_ARABIC.findall(text)) / len(letters) >= 0.25


_HTTP_LOCK = threading.Lock()
_HTTP_CLIENT = None


def _http_client():
    global _HTTP_CLIENT
    with _HTTP_LOCK:
        if _HTTP_CLIENT is None:
            import httpx  # comes with anthropic

            _HTTP_CLIENT = httpx.Client(timeout=TIMEOUT_SECONDS)
        return _HTTP_CLIENT


def _post(url: str, headers: dict, files: dict, data: dict, timeout: float):
    return _http_client().post(url, headers=headers, files=files, data=data, timeout=timeout)


class Munsit:
    """Asks Munsit for the text of one recording, on its own thread (`start`), so the model
    on this computer works at the same time."""

    def __init__(
        self,
        api_key: str,
        post: Callable = _post,
        encode: Callable[[bytes], bytes] = to_mp3,
        timeout: float = TIMEOUT_SECONDS,
    ):
        self.api_key = api_key
        self._post = post  # httpx.post (a fake in tests)
        self._encode = encode
        self.timeout = timeout

    def transcribe(self, audio: bytes) -> str:
        """The text of 16 kHz mono int16 audio. Raises MunsitError."""
        try:
            mp3 = self._encode(audio)
        except Exception as e:
            raise MunsitError(f"Couldn't make an MP3 for Munsit: {e}") from e
        try:
            response = self._post(
                URL,
                headers={"Authorization": f"Bearer {self.api_key}"},
                files={"file": ("request.mp3", mp3, "audio/mpeg")},
                data={"model": MODEL},
                timeout=self.timeout,
            )
        except Exception as e:
            raise MunsitError(f"Couldn't reach Munsit: {e}") from e
        status = getattr(response, "status_code", 200)
        if status in (401, 403):
            raise MunsitError("Munsit refused the key (MUNSIT_API_KEY)")
        if status >= 400:
            raise MunsitError(f"Munsit answered {status}: {response.text[:200]}")
        try:
            payload = response.json()
        except ValueError:
            payload = response.text
        log.debug("Munsit's answer: %r", payload)
        return text_of(payload)

    def start(self, audio: bytes) -> Future | None:
        """Begin asking for `audio` (None when it's too short to be worth it)."""
        if len(audio) < MIN_SECONDS * SAMPLE_RATE * 2:
            return None
        future: Future = Future()

        def run():
            try:
                future.set_result(self.transcribe(audio))
            except Exception as e:
                future.set_exception(e)

        threading.Thread(target=run, name="abdoh-munsit", daemon=True).start()
        return future

    def result(self, future: Future | None) -> str:
        """Munsit's text if it heard Arabic, else "" (the local model's text is used)."""
        if future is None:
            return ""
        try:
            text = future.result(timeout=self.timeout + 1)
        except MunsitError as e:
            log.warning("%s; using the speech model on this computer", e)
            return ""
        except Exception:
            log.warning("Munsit didn't answer in time; using the speech model on this computer")
            return ""
        if not is_arabic(text):
            log.debug("Munsit heard %r: not Arabic, using the local text", text)
            return ""
        return text
