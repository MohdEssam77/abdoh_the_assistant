"""Compatibility shim — moved to ``abdoh_core.audio.loopback``."""

import sys as _sys

import abdoh_core.audio.loopback as _impl
from abdoh_core.audio.loopback import *  # noqa: F403

_sys.modules[__name__] = _impl
