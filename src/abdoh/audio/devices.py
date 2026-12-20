"""Compatibility shim — moved to ``abdoh_core.audio.devices``."""

import sys as _sys

import abdoh_core.audio.devices as _impl
from abdoh_core.audio.devices import *  # noqa: F403

_sys.modules[__name__] = _impl
