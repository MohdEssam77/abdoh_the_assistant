"""Compatibility shim — moved to ``abdoh_core.ai.agents.acp``."""

import sys as _sys

import abdoh_core.ai.agents.acp as _impl
from abdoh_core.ai.agents.acp import *  # noqa: F403

_sys.modules[__name__] = _impl
