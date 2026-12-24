"""What tokens cost at API prices, for the Spending page: from OpenRouter's public list of models
(no key needed), fetched at most once a day while the page is used and kept on the disk."""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable
from pathlib import Path

from abdoh_core.files import read_saved, write_atomic

log = logging.getLogger(__name__)

FRESH_SECONDS = 24 * 3600
RETRY_SECONDS = 600
EFFORT = re.compile(r"-(minimal|low|medium|high|xhigh|max)$")
WANTED = ("prompt", "completion", "input_cache_read", "input_cache_write",
          "input_cache_write_1h", "web_search")  # fmt: skip


def plain(model: str) -> str:
    """One name for a model, however its agent or OpenRouter writes it: "anthropic/claude-opus-5.6"
    and "claude-opus-5-6-20261221" are both claude-opus-5-6."""
    name = str(model or "").lower().rsplit("/", 1)[-1].split(":", 1)[0].split("[", 1)[0].strip()
    name = re.sub(r"[ ._]+", "-", name)
    return re.sub(r"-(20\d{6}|latest)$", "", name)


def _numbers(pricing: dict) -> dict:
    out = {}
    for key in WANTED:
        try:
            value = float(pricing[key])
        except (KeyError, TypeError, ValueError):
            continue
        if value >= 0:
            out[key] = value
    return out


def table(listed: dict) -> dict:
    """OpenRouter's answer -> {plain name: prices per token, "over": [[from tokens, prices]]}."""
    found: dict[str, dict] = {}
    for m in listed.get("data") or []:
        name = str(m.get("id") or "")
        if not name or ":" in name:  # :batch, :free, ...: not what an agent pays
            continue
        raw = m.get("pricing") or {}
        price = _numbers(raw)
        if "prompt" not in price or "completion" not in price:
            continue
        over = [[int(o.get("min_prompt_tokens") or 0), _numbers(o)]
                for o in raw.get("overrides") or [] if isinstance(o, dict)]  # fmt: skip
        if over:
            price["over"] = sorted(over, key=lambda o: o[0])
        found[plain(name)] = price
    return found


def cost(price: dict, prompt_size: int, counts) -> float:
    """What `counts` (input, cached, written, written for an hour, output, searches) cost, each
    request's prompt being at least `prompt_size` tokens long (long ones may cost more)."""
    now = dict(price)
    for least, other in price.get("over") or []:
        if prompt_size >= least:
            now.update(other)
    fresh, cached, written, written_hour, output, searches = counts[:6]
    base = now["prompt"]
    write = now.get("input_cache_write", base * 1.25)
    return (fresh * base + cached * now.get("input_cache_read", base) + written * write
            + written_hour * now.get("input_cache_write_1h", max(write, base * 2))
            + output * now["completion"] + searches * now.get("web_search", 0.0))  # fmt: skip


class Prices:
    def __init__(self, path: Path, fetch: Callable[[], dict] | None = None, now=time.time):
        self.path = Path(path)
        self._fetch = fetch
        self._now = now
        self._tried = -1e18
        self.at = 0.0
        self.models: dict[str, dict] = {}
        self._loaded = False

    def renew(self) -> None:
        """The kept list, and a new one when it's a day old. It may wait for the network."""
        if not self._loaded:
            self._loaded = True
            kept = read_saved(self.path, {})
            if isinstance(kept, dict) and isinstance(kept.get("models"), dict):
                self.at, self.models = float(kept.get("at") or 0), kept["models"]
        now = self._now()
        if now - self.at < FRESH_SECONDS or now - self._tried < RETRY_SECONDS:
            return
        self._tried = now
        try:
            if self._fetch is None:
                from abdoh_core.ai.openrouter_api import fetch_models as fetch
            else:
                fetch = self._fetch
            found = table(fetch())
        except Exception as e:
            log.info("Codoh: couldn't get the models' prices: %s", e)
            return
        if found:
            self.models, self.at = found, now
            write_atomic(self.path, json.dumps({"at": now, "models": found}))

    def of(self, model: str) -> dict | None:
        """The model's prices, or None: also for an effort's own name ("gemini-4-neon-high") and
        one that is no longer, or not yet, a preview."""
        name = plain(model)
        for one in dict.fromkeys((name, EFFORT.sub("", name))):
            for given in (one, one.removesuffix("-preview"), f"{one}-preview"):
                if given in self.models:
                    return self.models[given]
        return None
