"""Compatibility shim — moved to ``abdoh_core.ai.health``."""

import sys as _sys

import abdoh_core.ai.health as _impl
from abdoh_core.ai.health import *  # noqa: F403

_sys.modules[__name__] = _impl
