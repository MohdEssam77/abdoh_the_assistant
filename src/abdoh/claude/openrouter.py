"""Any model on OpenRouter (Claude, GPT, Gemini, Llama, ...) through your own OpenRouter key:
one key, many models, paid from your OpenRouter credits (openrouter.ai).

It works like an Anthropic API key: Abdoh's actions (lamps, apps, modes, ...) and looking at the
screen (with a model that sees images) work; Claude Code's own tools (your files, web search, its
connectors) don't, and it keeps nothing: the router gives it today's conversation with each request.
OpenRouter speaks the OpenAI chat format: https://openrouter.ai/api/v1/chat/completions, streamed
as server-sent events.
"""

import base64
import json
import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from abdoh.about import about
from abdoh.claude import effort, work
from abdoh.claude.brain import (
    BUSY,
    CREDIT,
    KEY,
    MODEL,
    RAW_SYSTEM,
    Brain,
    BrainError,
    connection_error,
    image_type,
    stamped_user,
    system_prompt,
)
from abdoh.config import Config
from abdoh_core.ai import openrouter_api as _or_api
from abdoh_core.ai.openrouter_api import (
    API,
    APP_HEADERS,
    CREDIT_CACHE_SECONDS,  # noqa: F401
    DEFAULT_MODEL,
    KEY_PREFIX,  # noqa: F401
    MODELS_CACHE_SECONDS,  # noqa: F401
    OpenRouterError,
    _client,
    _credit,
    _models,  # noqa: F401
    _models_lock,  # noqa: F401
    _price,  # noqa: F401
    check_key,  # noqa: F401
    credit_left,
    key_works,  # noqa: F401
    known_credit,  # noqa: F401
    list_models,
)

log = logging.getLogger(__name__)

TIMEOUT_SECONDS = 60.0
BUSY_STATUSES = (429, 502, 503, 504)  # the model's provider is busy: asked once more
RETRY_SECONDS = 2.0
MIN_TOKENS = 500  # "can only afford 3514": asked again with that many, never fewer than this


class OpenRouterBrain(Brain):
    name = "OpenRouter"
    account_id = "openrouter"

    def __init__(self, cfg: Config, client=None):
        self.cfg = cfg
        self._client = client  # an httpx.Client (a fake one in tests)

    @property
    def model(self) -> str:
        return self.cfg.claude.openrouter_model.strip() or DEFAULT_MODEL

    def _http(self):
        if self._client is None:
            import httpx

            self._client = httpx.Client(timeout=TIMEOUT_SECONDS)
        return self._client

    def request(self, prompt: str, image_png: bytes | None = None) -> dict:
        raw = self._raw_mode()
        state = (
            "" if raw else self.state_now()
        )  # the mode that's on, the lamps, ... (abdoh.about.state_line)
        text = prompt if raw else stamped_user(prompt, state)
        content: list[dict] = [{"type": "text", "text": text}]
        if image_png:
            data = base64.standard_b64encode(image_png).decode("ascii")
            url = f"data:{image_type(image_png)};base64,{data}"
            content.append({"type": "image_url", "image_url": {"url": url}})
        system = (
            RAW_SYSTEM
            if raw
            else system_prompt(
                self.cfg,
                about=about(self.cfg, "openrouter"),
                work=work.name_for(self.cfg, "openrouter"),
                stamped=True,
            )
        )
        how_hard = effort.to_send(self.cfg, "openrouter", self.model)
        return {
            "model": self.model,
            **({"reasoning": {"effort": how_hard}} if how_hard else {}),
            "max_tokens": self.cfg.claude.max_tokens,
            "stream": True,
            "messages": [
                {
                    "role": "system",
                    "content": system,
                },
                {"role": "user", "content": content},
            ],
        }

    def stream(self, prompt: str, image_png: bytes | None = None) -> Iterator[str]:
        import httpx

        headers = {"Authorization": f"Bearer {self.cfg.openrouter_api_key}", **APP_HEADERS}
        body = self.request(prompt, image_png)
        try:
            with self._answer(body, headers) as r:
                for line in r.iter_lines():
                    if not line.startswith("data:"):
                        continue  # ": OPENROUTER PROCESSING" keeps the connection alive
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except ValueError:
                        continue
                    if chunk.get("error"):  # failed after it started (the model's provider)
                        raise self._problem(0, _message(json.dumps(chunk)))
                    for choice in chunk.get("choices") or []:
                        piece = (choice.get("delta") or {}).get("content")
                        if piece:
                            yield piece
        except (httpx.HTTPError, UnicodeEncodeError) as e:
            raise connection_error(e, "OpenRouter", "openrouter.ai", self.model) from e

    @contextmanager
    def _answer(self, body: dict, headers: dict):
        """The streamed response, once it says 200. Asked once more (nothing was said yet)
        when the model's provider is busy, or with fewer tokens when the credit can't pay for
        all of them ("You requested up to 4000 tokens, but can only afford 3514")."""
        for attempt in range(3):
            with self._http().stream(
                "POST", f"{API}/chat/completions", json=body, headers=headers
            ) as response:
                if response.status_code == 200:
                    yield response
                    return
                response.read()
            message = _message(response.text)
            if "reasoning" in body and effort.refused(response.status_code, message):
                effort.not_with("openrouter", body["model"])
                body = {k: v for k, v in body.items() if k != "reasoning"}
                continue
            if attempt == 0 and response.status_code in BUSY_STATUSES:
                log.info("OpenRouter said %s: asking once more", response.status_code)
                time.sleep(RETRY_SECONDS)
                continue
            fewer = _affordable(message) if response.status_code == 402 else None
            if attempt == 0 and fewer is not None and MIN_TOKENS <= fewer < body["max_tokens"]:
                log.info("OpenRouter's credit pays for %d tokens: asking for that many", fewer)
                body = {**body, "max_tokens": fewer}
                continue
            raise self._problem(response.status_code, message)

    def _problem(self, status: int, message: str) -> BrainError:
        """What to say when OpenRouter says no (its own message goes to the log)."""
        log.error("OpenRouter said %s: %s", status or "error", message)
        if status == 401:
            return BrainError("OpenRouter rejected your key. Replace it in Settings, AI.", kind=KEY)
        if status == 402:
            return BrainError(
                "Your OpenRouter credit has run out. Add some at openrouter.ai.", kind=CREDIT
            )
        if status == 403 and "limit" in message.lower():
            return BrainError("Your OpenRouter key's spending limit is used up.", kind=CREDIT)
        if status in BUSY_STATUSES:
            return BrainError("OpenRouter is busy right now. Try again in a moment.", kind=BUSY)
        if "image" in message.lower():
            return BrainError(
                f"The model {self.model} can't look at pictures. Pick another in Settings.",
                kind=MODEL,
            )
        if status in (400, 404):
            return BrainError(
                f"OpenRouter couldn't use the model {self.model}. Pick another in Settings.",
                kind=MODEL,
            )
        return BrainError("OpenRouter couldn't answer right now.")

    def ai(self) -> str:
        from abdoh.claude.brain import maker_name

        return maker_name(self.model) or "the AI"

    def label(self) -> str:
        from abdoh.claude.brain import maker_name

        return maker_name(self.model) or "OpenRouter"

    def status(self) -> str:
        return f"OpenRouter ({self.model})"

    def close(self) -> None:
        if self._client is not None:
            self._client.close()


def _affordable(message: str) -> int | None:
    """The tokens the credit still pays for, from OpenRouter's 402 message."""
    import re

    found = re.search(r"can only afford (\d+)", message)
    return int(found.group(1)) if found else None


def _message(text: str) -> str:
    try:
        error = json.loads(text).get("error") or {}
    except (ValueError, AttributeError):
        return text[:300]
    return str(error.get("message") or error)[:300] if isinstance(error, dict) else str(error)


# ----- the models there are (for the Settings card) -----


def _fetch_models() -> dict:
    try:
        return _or_api._fetch_models()
    except OpenRouterError as e:
        raise BrainError(str(e)) from e


def models(fetch: Callable[[], dict] | None = None) -> list[dict]:
    """The models on OpenRouter that write text: [{"id", "name", "images", "price"}], the
    automatic choice first. OpenRouter's list is public (no key needed); kept for an hour."""
    try:
        return list_models(fetch=fetch or _fetch_models)
    except OpenRouterError as e:
        raise BrainError(str(e)) from e


# ----- pictures made by AI (the board's [picture: draw: ...]) -----

DEFAULT_IMAGE_MODEL = "black-forest-labs/flux-3-image-klein"  # about $0.01 a picture
TOKENS_PER_PICTURE = 1290  # models priced per token (Gemini): about this many for a 1K picture
IMAGE_TIMEOUT_SECONDS = 120.0


class PictureRefused(RuntimeError):
    """No AI picture: the message says why (credit, key, model) and is safe to say."""


def _get(http, path: str, key: str | None = None) -> dict:
    try:
        return _or_api._get(http, path, key)
    except OpenRouterError as e:
        raise PictureRefused(str(e)) from e


def image_models(http=None) -> list[dict]:
    """The models that make pictures: [{"id", "name", "free"}], by name (public list)."""
    close = http is None
    http = http or _client()
    try:
        data = _get(http, "/images/models").get("data") or []
    finally:
        if close:
            http.close()
    found = [{"id": m["id"], "name": m.get("name") or m["id"], "free": m["id"].endswith(":free")}
             for m in data if m.get("id")]  # fmt: skip
    return sorted(found, key=lambda m: m["name"].lower())


_prices: dict[str, float | None] = {}
_one_k: set[str] = set()  # models that take resolution "1K" (Abdoh asks for that size)


def picture_price(model: str, http=None) -> float | None:
    """About what one picture costs in USD (the 1K size where there are sizes: FLUX 3 Klein
    lists 768 at $0.008 and 1k at $0.009), from the model's pricing; None if OpenRouter
    doesn't say. Kept once asked."""
    if model in _prices:
        return _prices[model]
    close = http is None
    http = http or _client()
    price = None
    try:
        endpoints = _get(http, f"/images/models/{model}/endpoints").get("endpoints") or []
        first = endpoints[0] if endpoints else {}
        sizes = ((first.get("supported_parameters") or {}).get("resolution") or {}).get("values")
        if any(str(v).lower() == "1k" for v in sizes or []):
            _one_k.add(model)
        for row in first.get("pricing") or []:
            if row.get("billable") != "output_image":
                continue
            cost = float(row.get("cost_usd") or 0)
            if row.get("unit") == "token":
                cost *= TOKENS_PER_PICTURE
            if price is None or str(row.get("variant", "")).lower() == "1k":
                price = cost
        if endpoints and not first.get("pricing"):
            price = 0.0  # a free model
    except Exception as e:
        log.info("No price for %s: %s", model, e)
    finally:
        if close:
            http.close()
    _prices[model] = price
    return price


def make_picture(key: str | None, model: str, prompt: str, http=None) -> tuple[bytes, str, float]:
    """A picture made by `model` from `prompt`: (bytes, mime type, cost in USD). Checks the
    credit first. Raises PictureRefused with what to tell the user."""
    import base64

    if not key:
        raise PictureRefused(
            "I can't make pictures with AI: that needs an OpenRouter key (Settings, AI card)."
        )
    model = model or DEFAULT_IMAGE_MODEL
    close = http is None
    http = http or _client()
    try:
        price = picture_price(model, http)
        left = credit_left(key, http)
        if price and left is not None and left < price:
            raise PictureRefused(
                f"Your OpenRouter credit is too low for a picture: about ${price:.2f} is needed "
                f"and ${max(left, 0):.2f} is left. Add credit at openrouter.ai."
            )
        body = {"model": model, "prompt": prompt, "n": 1, "response_format": "b64_json"}
        if model in _one_k:
            body["resolution"] = "1K"  # the size the price shown is for
        headers = {"Authorization": f"Bearer {key}", **APP_HEADERS}
        try:
            r = http.post(
                f"{API}/images", json=body, headers=headers, timeout=IMAGE_TIMEOUT_SECONDS
            )
        except Exception as e:
            log.info("The picture request failed: %s", e)
            raise PictureRefused("I couldn't reach OpenRouter to make the picture.") from e
        if r.status_code == 402:
            _credit.update(at=time.monotonic(), left=0.0)
            raise PictureRefused(
                "Your OpenRouter credit has run out, so I can't make the picture. Add credit at "
                "openrouter.ai."
            )
        if r.status_code == 403:
            raise PictureRefused("Your OpenRouter key's spending limit is used up.")
        if r.status_code == 401:
            raise PictureRefused("OpenRouter rejected your key. Please set a new one in Settings.")
        if r.status_code != 200:
            log.info("OpenRouter said %s to a picture: %s", r.status_code, r.text[:300])
            raise PictureRefused("The picture couldn't be made this time. Nothing was charged.")
        try:
            answer = r.json()
            item = (answer.get("data") or [{}])[0]
            if not isinstance(item, dict) or not item.get("b64_json"):
                raise PictureRefused("The picture couldn't be made this time.")
            image_bytes = base64.b64decode(item["b64_json"], validate=True)
            cost = float((answer.get("usage") or {}).get("cost") or price or 0)
        except PictureRefused:
            raise
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            log.info("OpenRouter returned an unreadable picture response: %s", e)
            raise PictureRefused("The picture couldn't be made this time.") from e
        _credit["at"] = -1e9  # spent: read it again next time
        return image_bytes, item.get("media_type") or "image/png", cost
    finally:
        if close:
            http.close()
