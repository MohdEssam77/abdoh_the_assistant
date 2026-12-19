"""Compatibility shim — moved to ``abdoh_core.audio.recorder``."""

import sys as _sys

import abdoh_core.audio.recorder as _impl
from abdoh_core.audio.recorder import *  # noqa: F403

_sys.modules[__name__] = _impl
