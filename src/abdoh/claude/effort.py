"""How hard each AI account thinks (ABDOH_EPIC_28.md, story 380).

Each account has its own setting; which efforts there are comes from the account's own list of
models, never from a guess. An effort the chosen model doesn't have becomes the nearest one it
has; when its list isn't known here yet and the service refuses, the request goes again without
one (`refused`), so an effort never costs an answer.
"""

import logging
import re

from abdoh.config import Config
from abdoh_core.ai.agents.models import EFFORT_ORDER, closest_effort

log = logging.getLogger(__name__)

# The account (abdoh.claude.health's names): its setting in the claude group
SETTINGS = {
    "code": "effort",
    "api": "api_effort",
    "chatgpt": "chatgpt_effort",
    "gemini": "gemini_effort",
    "gemini_key": "gemini_key_effort",
    "openrouter": "openrouter_effort",
}
# ... and the one with its model
MODELS = {
    "code": "code_model",
    "api": "model",
    "chatgpt": "chatgpt_model",
    "gemini": "gemini_model",
    "gemini_key": "gemini_key_model",
    "openrouter": "openrouter_model",
}
OFF = "none"  # some models can answer without thinking first (OpenRouter's lists say which)
LEVELS = (OFF, *EFFORT_ORDER)
NAMES = {
    OFF: "No thinking first", "minimal": "Minimal", "low": "Low", "medium": "Medium",
    "high": "High", "xhigh": "Extra high", "max": "Max",
}  # fmt: skip

# {account: {model id: its efforts}}, as the accounts' lists of models said
_known: dict[str, dict[str, list[str]]] = {}


def learn(account: str, models: list[dict]) -> list[dict]:
    """Keep the efforts of an account's models ([{"id", "efforts"}]). Returns the models."""
    _known[account] = {str(m.get("id")): list(m.get("efforts") or []) for m in models}
    return models


def known(account: str, model: str) -> list[str] | None:
    """The efforts of a model; None while its account's list hasn't been read."""
    found = _known.get(account, {}).get(model)
    return gemini(model) if found is None and account == "gemini_key" else found


def chosen(cfg: Config, account: str) -> str:
    """The effort set for an account ("": the model's own). The API key's follows the Claude
    account's until it has one of its own."""
    setting = SETTINGS.get(account)
    effort = str(getattr(cfg.claude, setting, "") or "") if setting else ""
    return effort or (cfg.claude.effort if account == "api" else "")


def nearest(effort: str, efforts: list[str] | None) -> str:
    """The effort to ask for: `effort`, or the nearest the model has ("" when it has none)."""
    if efforts is None or not effort or effort in efforts:
        return effort
    if effort == OFF:  # it always thinks: as little as it can
        return next((e for e in EFFORT_ORDER if e in efforts), "")
    return closest_effort(effort, efforts)


def to_send(cfg: Config, account: str, model: str) -> str:
    """The effort that goes with a request to `model`; "" to leave it out."""
    return nearest(chosen(cfg, account), known(account, model))


def not_with(account: str, model: str) -> None:
    """The service takes no effort with this model: none is sent until its list is read again."""
    log.info("%s takes no effort with %s: asking without one", account, model)
    _known.setdefault(account, {})[model] = []


def refused(status: int, message: str) -> bool:
    """Did the service say no because of the effort?"""
    return status in (400, 422) and bool(re.search(r"effort|reasoning|thinking", message, re.I))


def sort(efforts) -> list[str]:
    """A service's own names for them, from least to most, without those Abdoh can't name."""
    found = {str(e).lower() for e in efforts or []}
    return [e for e in LEVELS if e in found]


def openrouter(reasoning: dict) -> list[str]:
    """A model's efforts from OpenRouter's list (its `reasoning`): null means any, left out
    means it can't be chosen."""
    if "supported_efforts" not in (reasoning or {}):
        return []
    said = reasoning["supported_efforts"]
    return sort(said) if said is not None else [e for e in LEVELS if e != OFF]


# ----- Gemini's API: its lists don't say it, its docs do -----
# https://aistudio.google.com/docs/openai ("reasoning_effort") and /docs/thinking, December 2026:
# every model since 2.5 takes low, medium and high; these take more or fewer.
_GEMINI = (
    (r"gemini-helium", ("minimal", "low", "medium", "high", "xhigh")),
    (r"gemini-4-(neon|hydrogen)", ("low", "medium", "high", "xhigh")),
    (r"gemini-3\.1-flash-lite|gemini-3-flash", ("minimal", "low", "medium", "high")),
    (r"gemini-3-pro", ("low", "high")),
    (r"gemini-(2\.5|[3-9])|gemini-(flash|pro|flash-lite)-latest", ("low", "medium", "high")),
)


def gemini(model: str) -> list[str]:
    return next((list(found) for name, found in _GEMINI if re.match(name, model)), [])


def claude_api(capabilities) -> list[str]:
    """The efforts of a model in the Claude API's list (its `capabilities.effort`)."""
    effort = getattr(capabilities, "effort", None)
    if effort is None or not effort.supported:
        return []
    return [e for e in EFFORT_ORDER if getattr(getattr(effort, e, None), "supported", False)]
