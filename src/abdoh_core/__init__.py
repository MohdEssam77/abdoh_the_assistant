"""Shared core infrastructure for Abdoh and Codoh.

Strict boundary: modules under ``abdoh_core`` must never import ``abdoh`` or ``codoh``.
"""

from __future__ import annotations

__version__ = "0.24.1"
__all__: list[str] = ["__version__"]
