"""Compatibility shim — moved to ``abdoh_core.download``."""

import sys as _sys

import abdoh_core.download as _impl
from abdoh_core.download import *  # noqa: F403

_sys.modules[__name__] = _impl
