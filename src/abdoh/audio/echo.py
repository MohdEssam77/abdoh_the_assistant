"""Compatibility shim — moved to ``abdoh_core.audio.echo``."""

import sys as _sys

import abdoh_core.audio.echo as _impl
from abdoh_core.audio.echo import *  # noqa: F403

_sys.modules[__name__] = _impl
