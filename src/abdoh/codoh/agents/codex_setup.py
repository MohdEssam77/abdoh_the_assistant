"""Compatibility shim — moved to ``abdoh_core.ai.agents.codex_setup``."""

import sys as _sys

import abdoh_core.ai.agents.codex_setup as _impl
from abdoh_core.ai.agents.codex_setup import *  # noqa: F403

_sys.modules[__name__] = _impl
