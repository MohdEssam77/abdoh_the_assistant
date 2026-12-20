"""Compatibility shim — moved to ``abdoh_core.power``."""

import sys as _sys

import abdoh_core.power as _impl
from abdoh_core.power import *  # noqa: F403

_sys.modules[__name__] = _impl
