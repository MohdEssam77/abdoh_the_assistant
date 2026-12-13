"""Abdoh's own private browser: pure security policy, encrypted site vault, dedicated-thread
Playwright engine, learn-once site recipes, and read-only/gated browser agent (Epic 16).

Kept free of Windows-only GUI and audio imports so both the laptop app and a future headless
server can reuse it directly.
"""

from abdoh.browser.policy import (
    check_request,
    detect_login_wall,
    fence_untrusted,
    is_mutating_action,
    normalize_origin,
    origin_allowed,
    redact_snapshot,
)
from abdoh.browser.vault import LOGIN_STATES, TRUST_TIERS, Site, SiteVault

__all__ = [
    "LOGIN_STATES",
    "TRUST_TIERS",
    "Site",
    "SiteVault",
    "check_request",
    "detect_login_wall",
    "fence_untrusted",
    "is_mutating_action",
    "normalize_origin",
    "origin_allowed",
    "redact_snapshot",
]
