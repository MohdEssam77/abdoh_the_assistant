"""Compatibility shim — moved to ``abdoh_core.audio.gpu``."""

import sys as _sys

import abdoh_core.audio.gpu as _impl
from abdoh_core.audio.gpu import *  # noqa: F403

_sys.modules[__name__] = _impl
