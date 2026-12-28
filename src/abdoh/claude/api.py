"""Claude through an Anthropic API key (optional; the default is Claude Code)."""

import base64
import logging
from collections.abc import Iterator

from abdoh.about import about
from abdoh.claude import effort, work
from abdoh.claude.brain import (
    BUSY,
    CREDIT,
    KEY,
    MODEL,
    RAW_SYSTEM,
    UNREACHABLE,
    Brain,
    BrainError,
    image_type,
    stamped_user,
    system_prompt,
)
from abdoh.config import Config

log = logging.getLogger(__name__)

TIMEOUT_SECONDS = 30.0
# Server-side refusal fallback: if the model declines, the API retries on a suitable model.
FALLBACK_BETA = "server-side-fallback-2026-07-01"
FALLBACK_MODELS = {
    "claude-fable-5-2",
    "claude-fable-5-1",
    "claude-opus-5-5",
    "claude-opus-5",
    "claude-sonnet-5-5",
}


class ApiBrain(Brain):
    name = "API key"
    account_id = "api"

    def __init__(self, cfg: Config, client=None):
        self.cfg = cfg
        self._client = client  # created on first use: importing the SDK takes ~2 s

    def _sdk(self):
        if self._client is None:
            import anthropic

            self._client = anthropic.Anthropic(
                api_key=self.cfg.anthropic_api_key, timeout=TIMEOUT_SECONDS, max_retries=1
            )
        return self._client

    def request(self, prompt: str, image_png: bytes | None = None) -> dict:
        content: list[dict] = []
        if image_png:
            data = base64.standard_b64encode(image_png).decode("ascii")
            source = {"type": "base64", "media_type": image_type(image_png), "data": data}
            content.append({"type": "image", "source": source})
        raw = self._raw_mode()
        state = "" if raw else self.state_now()  # the mode that's on, ... (abdoh.about.state_line)
        text = stamped_user(prompt, state) if state else prompt
        content.append({"type": "text", "text": text})
        model = self.cfg.claude.model
        system = (
            RAW_SYSTEM
            if raw
            else system_prompt(
                self.cfg,
                about=about(self.cfg, "api"),
                work=work.name_for(self.cfg, "api"),
                stamped=True,
            )
        )
        params: dict = {
            "model": model,
            "max_tokens": self.cfg.claude.max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": content}],
        }
        if how_hard := effort.to_send(self.cfg, "api", model):
            params["output_config"] = {"effort": how_hard}
        if model in FALLBACK_MODELS:
            params["betas"] = [FALLBACK_BETA]
            params["fallbacks"] = "default"
        return params

    def stream(self, prompt: str, image_png: bytes | None = None) -> Iterator[str]:
        yield from self._reply(self.request(prompt, image_png))

    def _reply(self, request: dict) -> Iterator[str]:
        import anthropic

        try:
            with self._sdk().beta.messages.stream(**request) as stream:
                yield from stream.text_stream
                message = stream.get_final_message()
            if message.stop_reason == "refusal":
                yield "\nSorry, I can't help with that one."
        except anthropic.AuthenticationError as e:
            log.error("Claude rejected the API key: %s", e)
            raise BrainError(
                "Claude rejected your API key. Replace it in Settings, AI.", kind=KEY
            ) from e
        except anthropic.NotFoundError as e:
            log.error("Claude model not found: %s", e)
            model = self.cfg.claude.model
            raise BrainError(
                f"The Claude model {model} wasn't found. Check config.", kind=MODEL
            ) from e
        except anthropic.RateLimitError as e:
            log.warning("Claude rate limited: %s", e)
            raise BrainError("Claude is busy right now. Try again in a moment.", kind=BUSY) from e
        except anthropic.APITimeoutError as e:
            log.error("Claude took too long: %s", e)
            raise BrainError(
                "Claude took too long to answer. Try again in a moment.", kind=UNREACHABLE
            ) from e
        except anthropic.APIConnectionError as e:
            log.error("Couldn't reach Claude: %s", e)
            raise BrainError(
                "I can't reach api.anthropic.com from this computer. Check the internet "
                "connection, and a VPN, proxy, firewall or antivirus that may block it.",
                kind=UNREACHABLE,
            ) from e
        except anthropic.APIStatusError as e:
            if "output_config" in request and effort.refused(e.status_code, str(e)):
                effort.not_with("api", request["model"])
                del request["output_config"]
                yield from self._reply(request)
                return
            log.error("Claude request failed: %s", e)
            if "credit balance" in str(e).lower():
                raise BrainError(
                    "Your Anthropic credit has run out. Add some in the Claude Console.",
                    kind=CREDIT,
                ) from e
            if e.status_code in (403,):
                raise BrainError(
                    "Claude refused your API key. Check it in the Claude Console.", kind=KEY
                ) from e
            if e.status_code in (500, 502, 503, 529):
                raise BrainError(
                    "Claude is busy right now. Try again in a moment.", kind=BUSY
                ) from e
            raise BrainError("Claude couldn't answer right now.") from e
