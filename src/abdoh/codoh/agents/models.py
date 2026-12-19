"""Compatibility shim — moved to ``abdoh_core.ai.agents.models``."""

import sys as _sys

import abdoh_core.ai.agents.models as _impl
from abdoh_core.ai.agents.models import *  # noqa: F403

_sys.modules[__name__] = _impl
