"""Pure OpenRouter HTTP client helpers: model listing, key validation, and credit checks."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

log = logging.getLogger(__name__)

API = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "openrouter/auto"  # OpenRouter picks a model for each request
KEY_PREFIX = "sk-or-"
# OpenRouter shows which app made a request (its public rankings): never who you are.
APP_HEADERS = {
    "HTTP-Referer": "https://mohdessam77.github.io/abdoh_the_assistant/",
    "X-Title": "Abdoh",
}
MODELS_CACHE_SECONDS = 3600.0
CREDIT_CACHE_SECONDS = 300.0


class OpenRouterError(RuntimeError):
    """Raised when an OpenRouter API call fails."""


_models: dict = {"at": 0.0, "list": []}
_models_lock = threading.Lock()
_credit: dict = {"at": -1e9, "left": None, "key": None}


def _client():
    import httpx

    return httpx.Client(timeout=20.0)


def _get(http, path: str, key: str | None = None) -> dict:
    headers = dict(APP_HEADERS)
    if key:
        headers["Authorization"] = f"Bearer {key}"
    r = http.get(f"{API}{path}", headers=headers, timeout=20.0)
    if r.status_code != 200:
        raise OpenRouterError(f"OpenRouter said {r.status_code}")
    return r.json()


def _price(pricing: dict) -> str:
    """'$3 / $15 per million tokens' (in / out), or 'free'."""
    try:
        prompt, completion = float(pricing.get("prompt", 0)), float(pricing.get("completion", 0))
    except (TypeError, ValueError):
        return ""
    if prompt == 0 and completion == 0:
        return "free"
    if prompt < 0 or completion < 0:
        return ""  # the automatic router: depends on the model it picks

    def per_million(per_token: float) -> str:
        value = per_token * 1_000_000
        return f"${value:.2f}".rstrip("0").rstrip(".") if value < 10 else f"${value:.0f}"

    return f"{per_million(prompt)} / {per_million(completion)} per million tokens"


def _fetch_models() -> dict:
    import httpx

    try:
        r = httpx.get(f"{API}/models", headers=APP_HEADERS, timeout=15.0)
        r.raise_for_status()
        return r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise OpenRouterError("Couldn't get OpenRouter's list of models.") from e


def fetch_models() -> dict:
    """OpenRouter's public list as it is, with every model's prices (no key needed)."""
    return _fetch_models()


def key_spending(key: str, http=None) -> dict:
    """What OpenRouter itself says the key spent, in USD: {"day", "week", "month"} (its own days,
    from midnight UTC; a week from Monday). {} when it doesn't say."""
    close = http is None
    http = http or _client()
    try:
        data = _get(http, "/key", key).get("data") or {}
    finally:
        if close:
            http.close()
    found = {}
    for name, field in (("day", "usage_daily"), ("week", "usage_weekly"),
                        ("month", "usage_monthly")):  # fmt: skip
        try:
            found[name] = float(data[field])
        except (KeyError, TypeError, ValueError):
            continue
    return found


def list_models(fetch: Callable[[], dict] | None = None) -> list[dict]:
    """The models on OpenRouter that write text: [{"id", "name", "images", "price", "tools"}],
    the automatic choice first. OpenRouter's list is public (no key needed); kept for an hour."""
    with _models_lock:
        if _models["list"] and time.monotonic() - _models["at"] < MODELS_CACHE_SECONDS:
            return _models["list"]
        data = (fetch or _fetch_models)()
        found = []
        for m in data.get("data") or []:
            arch = m.get("architecture") or {}
            if "text" not in (arch.get("output_modalities") or ["text"]):
                continue
            found.append(
                {
                    "id": m.get("id", ""),
                    "name": m.get("name") or m.get("id", ""),
                    "images": "image" in (arch.get("input_modalities") or []),
                    "price": _price(m.get("pricing") or {}),
                    "tools": "tools" in (m.get("supported_parameters") or []),
                    "reasoning": m.get("reasoning") or {},
                }
            )
        found = [m for m in found if m["id"] and ":batch" not in m["id"]]  # batch: answers late
        found.sort(key=lambda m: m["name"].lower())
        if not any(m["id"] == DEFAULT_MODEL for m in found):
            found.insert(
                0,
                {
                    "id": DEFAULT_MODEL,
                    "name": "Auto (OpenRouter picks)",
                    "images": True,
                    "price": "",
                    "tools": False,
                },
            )
        else:
            found.sort(key=lambda m: m["id"] != DEFAULT_MODEL)
        _models.update(at=time.monotonic(), list=found)
        return found


models = list_models


def check_key(key: str, http=None) -> bool:
    """Does OpenRouter accept the key? (Reading the key's own page costs nothing.) Raises when
    OpenRouter can't be reached."""
    close = http is None
    http = http or _client()
    try:
        r = http.get(
            f"{API}/key",
            headers={"Authorization": f"Bearer {key}", **APP_HEADERS},
            timeout=10.0,
        )
    finally:
        if close:
            http.close()
    return r.status_code not in (401, 403)


key_works = check_key


def credit_left(key: str, http=None, fresh: bool = False) -> float | None:
    """What the key can still spend, in USD, as far as OpenRouter tells a normal key: the
    account's balance (a management key only) and the key's own spending limit. None if
    neither is known (no limit set): then only trying tells. Kept for a few minutes."""
    fresh = fresh or _credit["key"] != key
    if not fresh and time.monotonic() - _credit["at"] < CREDIT_CACHE_SECONDS:
        return _credit["left"]
    close = http is None
    http = http or _client()
    known = []
    try:
        try:
            limit = (_get(http, "/key", key).get("data") or {}).get("limit_remaining")
            if limit is not None:
                known.append(float(limit))
        except Exception as e:
            log.info("Couldn't read the key's limit: %s", e)
        try:  # needs a management key; a normal key gets 403
            data = _get(http, "/credits", key).get("data") or {}
            known.append(float(data["total_credits"]) - float(data["total_usage"]))
        except Exception:
            pass
    finally:
        if close:
            http.close()
    left = min(known) if known else None
    _credit.update(at=time.monotonic(), left=left, key=key)
    return left


def known_credit(key: str | None) -> float | None:
    """The credit last read for this key (no network): for the status line."""
    if key and _credit["key"] == key and time.monotonic() - _credit["at"] < CREDIT_CACHE_SECONDS:
        return _credit["left"]
    return None
