"""Compatibility shim — moved to ``abdoh_core.phone.push``."""

import sys as _sys

import abdoh_core.phone.push as _impl
from abdoh_core.phone.push import *  # noqa: F403

_sys.modules[__name__] = _impl
