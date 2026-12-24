"""Compatibility shim — moved to ``abdoh_core.audio.ducking``."""

import sys as _sys

import abdoh_core.audio.ducking as _impl
from abdoh_core.audio.ducking import *  # noqa: F403

_sys.modules[__name__] = _impl
