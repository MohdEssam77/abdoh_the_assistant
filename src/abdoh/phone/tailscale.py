"""Compatibility shim — moved to ``abdoh_core.phone.tailscale``."""

import sys as _sys

import abdoh_core.phone.tailscale as _impl
from abdoh_core.phone.tailscale import *  # noqa: F403

_sys.modules[__name__] = _impl
