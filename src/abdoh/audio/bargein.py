"""Compatibility shim — moved to ``abdoh_core.audio.bargein``."""

import sys as _sys

import abdoh_core.audio.bargein as _impl
from abdoh_core.audio.bargein import *  # noqa: F403

_sys.modules[__name__] = _impl
