"""Compatibility shim — moved to ``abdoh_core.phone.devices``."""

import sys as _sys

import abdoh_core.phone.devices as _impl
from abdoh_core.phone.devices import *  # noqa: F403

_sys.modules[__name__] = _impl
