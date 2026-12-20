"""Compatibility shim — moved to ``abdoh_core.speech.piper_voice``."""

import sys as _sys

import abdoh_core.speech.piper_voice as _impl
from abdoh_core.speech.piper_voice import *  # noqa: F403

_sys.modules[__name__] = _impl
