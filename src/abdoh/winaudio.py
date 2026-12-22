"""Compatibility shim — moved to ``abdoh_core.winaudio``."""

import sys as _sys

import abdoh_core.winaudio as _impl
from abdoh_core.winaudio import *  # noqa: F403

_sys.modules[__name__] = _impl
