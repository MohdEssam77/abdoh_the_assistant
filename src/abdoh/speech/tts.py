"""Compatibility shim — moved to ``abdoh_core.speech.tts``."""

import sys as _sys

import abdoh_core.speech.tts as _impl
from abdoh_core.speech.tts import *  # noqa: F403

_sys.modules[__name__] = _impl
