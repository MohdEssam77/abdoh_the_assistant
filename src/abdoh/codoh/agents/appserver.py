"""Compatibility shim — moved to ``abdoh_core.ai.agents.appserver``."""

import sys as _sys

import abdoh_core.ai.agents.appserver as _impl
from abdoh_core.ai.agents.appserver import *  # noqa: F403

_sys.modules[__name__] = _impl
