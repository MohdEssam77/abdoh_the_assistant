"""Compatibility shim — moved to ``abdoh_core.ai.agents.cards``."""

import sys as _sys

import abdoh_core.ai.agents.cards as _impl
from abdoh_core.ai.agents.cards import *  # noqa: F403

_sys.modules[__name__] = _impl
