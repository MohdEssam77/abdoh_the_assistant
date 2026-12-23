"""Codoh hears with the speech model Abdoh has loaded, when its own would be the same one.

The model takes about 2 GB of the graphics card (or 700 MB of memory) and some seconds to load.
Abdoh has it loaded all the time, so while Abdoh runs Codoh sends it the recording over the link
between the two (`/ipc/hear`, abdoh/ipc_server.py): only on this computer, and nothing is kept.
Codoh's own model is loaded only when Abdoh doesn't run, uses another one, or stops answering.
"""

from __future__ import annotations

import base64
import logging
from collections.abc import Callable

from abdoh_core.audio.mic import BYTES_PER_SECOND

log = logging.getLogger(__name__)

SPEECH, HEAR = "/ipc/speech", "/ipc/hear"
ASK_SECONDS = 1.5
HEAR_SECONDS = 10.0  # ... plus the recording's own length: Abdoh may be hearing someone itself
MAX_RECORDING = 16 * 1024 * 1024  # as in abdoh/ipc_server.py


def abdohs_ears(ipc, kind: dict | None, own: Callable, warm: bool = False) -> AbdohsEars | None:
    """Abdoh's model, or None if it isn't there or isn't of this `kind` (stt.Transcriber.kind).
    `own`: gives Codoh's own, loaded, for when Abdoh is gone. `warm`: you're about to talk."""
    if kind is None:
        return None
    try:
        answer = ipc.post(SPEECH, {"kind": kind, "warm": warm}, timeout=ASK_SECONDS)
    except Exception:
        log.debug("Couldn't ask Abdoh for its speech model", exc_info=True)
        return None
    if not isinstance(answer, dict) or not answer.get("ok"):  # none, or an Abdoh without this
        return None
    return AbdohsEars(ipc, kind, own)


class AbdohsEars:
    """Like a transcriber (abdoh_core/audio/stt.py): `transcribe(audio) -> text`."""

    def __init__(self, ipc, kind: dict, own: Callable):
        self._ipc = ipc
        self._kind = kind
        self._own = own
        # Arabic goes to a cloud: the live text then shows whole pieces only (live_text.py)
        self.arabic = True if kind.get("arabic") else None

    def transcribe(self, audio: bytes) -> str:
        if not audio:
            return ""
        answer = self._ipc.post(
            HEAR,
            {"kind": self._kind, "audio": base64.b64encode(audio).decode("ascii")},
            timeout=HEAR_SECONDS + len(audio) / BYTES_PER_SECOND,
            limit=MAX_RECORDING,
        )
        if isinstance(answer, dict) and answer.get("ok"):
            return str(answer.get("text") or "")
        log.info("Abdoh didn't hear this for Codoh; Codoh's own speech model does")
        own = self._own()
        return own.transcribe(audio) if own is not None else ""
