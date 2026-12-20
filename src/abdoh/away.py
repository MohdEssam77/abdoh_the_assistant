"""Compatibility shim — moved to ``abdoh_core.away``."""

import sys as _sys

import abdoh_core.away as _impl
from abdoh_core.away import *  # noqa: F403

_sys.modules[__name__] = _impl
