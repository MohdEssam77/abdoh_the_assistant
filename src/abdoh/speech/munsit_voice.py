"""Arabic voices from Munsit (CNTXT AI's Faseeh model), in the cloud, with the Munsit key.

Chosen as the Arabic voice in Settings → Voice: names like "munsit:ar-najdi-male-2" among the
Piper voices, so the Piper speaker plays them (pause, stop, the voice watch). A sentence is
streamed: it starts playing about 0.6 s after it's asked for (a whole WAV takes about 1.5 s).
The phone gets a whole WAV. If Munsit can't be reached, Piper's own Arabic voice says it.

The API (docs.munsit.com, checked 2026-12-04): POST /api/v1/text-to-speech/faseeh-v1-preview
with JSON {voice_id, text, stability, speed (0.7 to 1.2), streaming, sample_rate, dialect}, the
key in an x-api-key header. Streaming sends raw mono 16-bit PCM at the sample rate asked for.
"""

import io
import logging
import threading
import wave
from collections.abc import Callable

import numpy as np

log = logging.getLogger(__name__)

PREFIX = "munsit:"
BASE = "https://api.munsit.com/api/v1"
MODEL = "faseeh-v1-preview"
RATE = 24000
STABILITY = 0.5  # 0 to 1: higher is more even, lower more lively
TIMEOUT_SECONDS = 20.0


def is_munsit(name) -> bool:
    return isinstance(name, str) and name.startswith(PREFIX)


def voice_id(name: str) -> str:
    return name[len(PREFIX) :]


def speed_for(length_scale: float) -> float:
    """Piper's length scale (bigger: slower) as Munsit's speed (0.7 to 1.2)."""
    return round(max(0.7, min(1.2, 1.0 / max(0.1, length_scale))), 2)


class MunsitVoiceError(RuntimeError):
    """Munsit couldn't make the speech; the message is for the log."""


def _check(response) -> None:
    status = getattr(response, "status_code", 200)
    if status in (401, 403):
        raise MunsitVoiceError("Munsit refused the key (MUNSIT_API_KEY)")
    if status == 402:
        raise MunsitVoiceError("Munsit's credits ran out")
    if status >= 400:
        try:
            body = response.read().decode("utf-8", "replace")[:200]
        except Exception:
            body = ""
        raise MunsitVoiceError(f"Munsit answered {status}: {body}")


class Growing:
    """Speech that is still arriving: what's here so far (`__len__`, `part`), and `finished`
    once it's all here (or it broke off)."""

    def __init__(self, chunks, close: Callable[[], None] = lambda: None):
        self._buffer = bytearray()
        self._lock = threading.Lock()
        self._close = close
        self.finished = threading.Event()
        threading.Thread(target=self._read, args=(chunks,), name="abdoh-munsit-voice",
                         daemon=True).start()  # fmt: skip

    def _read(self, chunks) -> None:
        try:
            for chunk in chunks:
                with self._lock:
                    self._buffer.extend(chunk)
                if self.finished.is_set():
                    break  # stopped
        except Exception as e:
            log.warning("Munsit's speech broke off: %s", e)
        finally:
            self.finished.set()
            try:
                self._close()
            except Exception:
                pass

    def __len__(self) -> int:
        with self._lock:
            return len(self._buffer) // 2

    def part(self, start: int, end: int) -> np.ndarray:
        with self._lock:
            end = min(end, len(self._buffer) // 2)
            data = bytes(self._buffer[start * 2 : end * 2])
        return np.frombuffer(data, dtype="<i2")

    def stop(self) -> None:
        self.finished.set()


_HTTP_LOCK = threading.Lock()
_HTTP_CLIENT = None


def _http_client():
    global _HTTP_CLIENT
    with _HTTP_LOCK:
        if _HTTP_CLIENT is None:
            import httpx  # comes with anthropic

            _HTTP_CLIENT = httpx.Client(timeout=TIMEOUT_SECONDS)
        return _HTTP_CLIENT


def _stream(url: str, headers: dict, body: dict, timeout: float):
    """(response, its chunks, close) for a streamed request using a pooled HTTP client."""
    client = _http_client()
    request = client.build_request("POST", url, headers=headers, json=body, timeout=timeout)
    response = client.send(request, stream=True)

    def close() -> None:
        response.close()

    return response, response.iter_bytes(), close


def _post(url: str, headers: dict, body: dict, timeout: float):
    return _http_client().post(url, headers=headers, json=body, timeout=timeout)


class MunsitVoice:
    """One Munsit voice. `stream_audio` for the speakers, `synthesize_audio` for a whole WAV."""

    def __init__(self, api_key: str, voice: str, stream=_stream, post=_post):
        self.api_key = api_key
        self.voice = voice  # Munsit's voice_id
        self._stream = stream
        self._post = post

    def _request(self, text: str, length_scale: float, streaming: bool) -> tuple[str, dict, dict]:
        headers = {"x-api-key": self.api_key, "Content-Type": "application/json"}
        body = {
            "voice_id": self.voice,
            "text": text,
            "stability": STABILITY,
            "speed": speed_for(length_scale),
            "streaming": streaming,
            "sample_rate": RATE,
            "dialect": "auto",
        }
        return f"{BASE}/text-to-speech/{MODEL}", headers, body

    def stream_audio(self, text: str, length_scale: float = 1.0) -> tuple[Growing, int]:
        """The sentence, playing as it arrives. Raises MunsitVoiceError before any sound if
        Munsit can't be reached or refuses."""
        url, headers, body = self._request(text, length_scale, True)
        try:
            response, chunks, close = self._stream(url, headers, body, TIMEOUT_SECONDS)
        except Exception as e:
            raise MunsitVoiceError(f"Couldn't reach Munsit: {e}") from e
        try:
            _check(response)
        except Exception:
            close()
            raise
        return Growing(chunks, close), _rate_of(response)

    def synthesize_audio(self, text: str, length_scale: float = 1.0) -> tuple[np.ndarray, int]:
        """The whole sentence (for the phone, which plays a WAV)."""
        url, headers, body = self._request(text, length_scale, False)
        try:
            response = self._post(url, headers, body, TIMEOUT_SECONDS)
        except Exception as e:
            raise MunsitVoiceError(f"Couldn't reach Munsit: {e}") from e
        _check(response)
        with wave.open(io.BytesIO(response.content)) as wav:
            rate, width = wav.getframerate(), wav.getsampwidth()
            frames = wav.readframes(wav.getnframes())
        if width != 2:
            raise MunsitVoiceError(f"Munsit sent {8 * width}-bit audio")
        return np.frombuffer(frames, dtype="<i2"), rate


def _rate_of(response) -> int:
    """The rate in "audio/raw;codec=pcm16;rate=24000;channels=1" (RATE if it isn't said)."""
    kind = str(getattr(response, "headers", {}).get("content-type", ""))
    for part in kind.split(";"):
        name, _, value = part.strip().partition("=")
        if name == "rate" and value.isdigit():
            return int(value)
    return RATE


def list_voices(api_key: str, get=None) -> list[dict]:
    """Munsit's Arabic voices, for Settings: [{"name": "munsit:...", "label", "gender",
    "dialect", "sample_url"}], by dialect and name. Raises MunsitVoiceError."""
    if get is None:
        import httpx

        get = httpx.get
    try:
        response = get(f"{BASE}/voices/public", headers={"x-api-key": api_key}, timeout=20)
    except Exception as e:
        raise MunsitVoiceError(f"Couldn't reach Munsit: {e}") from e
    _check(response)
    out = []
    for voice in response.json():
        if "ar" not in (voice.get("languages") or []) or not voice.get("voice_id"):
            continue
        dialects = [d for d in voice.get("dialect") or [] if d not in ("american", "british")]
        dialect = ", ".join(d.replace("_", " ").title() for d in dialects) or "Arabic"
        gender = voice.get("gender") or ""
        who = str(voice.get("name") or voice["voice_id"]).split(" - ")[0].strip().title()
        out.append({
            "name": PREFIX + voice["voice_id"],
            "label": f"{who} ({dialect}{', ' + gender if gender else ''})",
            "gender": gender,
            "dialect": dialect,
            "tags": voice.get("tags") or [],
            "sample_url": voice.get("sample_url") or "",
        })  # fmt: skip
    return sorted(out, key=lambda v: (v["dialect"], v["label"]))
