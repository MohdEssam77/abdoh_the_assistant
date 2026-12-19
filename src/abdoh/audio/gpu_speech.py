"""Compatibility shim — moved to ``abdoh_core.audio.gpu_speech``."""

import sys as _sys

import abdoh_core.audio.gpu_speech as _impl
from abdoh_core.audio.gpu_speech import *  # noqa: F403

_sys.modules[__name__] = _impl
