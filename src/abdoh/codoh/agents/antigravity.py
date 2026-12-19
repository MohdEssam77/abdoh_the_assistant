"""Compatibility shim — moved to ``abdoh_core.ai.agents.antigravity``."""

import sys as _sys

import abdoh_core.ai.agents.antigravity as _impl
from abdoh_core.ai.agents.antigravity import *  # noqa: F403

_sys.modules[__name__] = _impl
