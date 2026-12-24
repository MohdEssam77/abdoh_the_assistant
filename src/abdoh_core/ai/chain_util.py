"""Pure formatting helpers for AI account names, failure reasons, and reset times."""

from __future__ import annotations

import time
from datetime import datetime

from abdoh_core.ai import health

# Problem kinds shared across providers and health tracking.
LIMIT = "limit"
CREDIT = "credit"
KEY = "key"
UNREACHABLE = "unreachable"
SIGNED_OUT = "signed_out"
BUSY = "busy"
MODEL = "model"

# Who answers, in a sentence ("..., so your ChatGPT plan answers for now")
WHO = {
    health.CODE: "Claude",
    health.CHATGPT: "your ChatGPT plan",
    health.GEMINI: "Gemini",
    health.API: "your Claude API key",
    health.OPENROUTER: "OpenRouter",
    health.GEMINI_KEY: "your Gemini API key",
}
SERVICE = {
    health.CODE: "Claude",
    health.CHATGPT: "ChatGPT",
    health.GEMINI: "Gemini",
    health.API: "Anthropic",
    health.OPENROUTER: "OpenRouter",
    health.GEMINI_KEY: "Google",
}
KEY_NAME = {
    health.API: "your Claude API key",
    health.OPENROUTER: "your OpenRouter key",
    health.GEMINI_KEY: "your Gemini API key",
}
ALL_FAILED = "Your other AI accounts couldn't answer either."


def clock(epoch: float) -> str:
    """'8:50 PM'."""
    t = datetime.fromtimestamp(epoch)
    minutes = f":{t.minute:02d}" if t.minute else ""
    return f"{t.hour % 12 or 12}{minutes} {'AM' if t.hour < 12 else 'PM'}"


def when(epoch: float, now: float = 0.0) -> str:
    """'8:50 PM', with the day when it's far away (a weekly limit): 'tomorrow 8:50 PM',
    'Sunday 12 PM', 'Jan 3, 12 PM'."""
    now = now or time.time()
    if epoch - now < 20 * 3600:
        return clock(epoch)
    t = datetime.fromtimestamp(epoch)
    days = (t.date() - datetime.fromtimestamp(now).date()).days
    if days > 6:
        return f"{t:%b} {t.day}, {clock(epoch)}"
    return f"{'tomorrow' if days == 1 else f'{t:%A}'} {clock(epoch)}"


def why(account: str, kind: str, until: float = 0.0, now: float = 0.0) -> str:
    """What's wrong with an account, in a few words ("Claude's limit is used up until 8 PM")."""
    service = SERVICE.get(account, account)
    if kind == LIMIT:
        owner = "Claude" if account in (health.CODE, health.API) else WHO.get(account, service)
        until_when = f"until {when(until, now)}" if until and until > now else "for now"
        return f"{owner}'s limit is used up {until_when}"
    if kind == CREDIT:
        return f"{KEY_NAME.get(account, WHO.get(account, service))} has no credit left"
    if kind == KEY:
        key = KEY_NAME.get(account) or f"{service}'s key"
        return f"{key} was rejected"
    if kind == UNREACHABLE:
        return f"I can't reach {service}"
    if kind == SIGNED_OUT:
        return f"{health.NAMES.get(account, service)} isn't signed in"
    if kind == BUSY:
        return f"{service} is busy"
    if kind == MODEL:
        return f"{service}'s model can't answer this"
    return f"{service} couldn't answer"
