"""Codoh's self-owned orchestrator AI helper.

Wraps ``abdoh_core.ai.oneshot.ask_once`` so Codoh handles chat naming, commit messages,
in-flight message triage, side-question answers, spoken summaries, and multi-agent step
planning completely independently of Abdoh's daemon brain.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from abdoh_core.ai import health
from abdoh_core.ai.oneshot import ask_once, normalize_account

DEFAULT_ASK_SECONDS = 18.0
# Short helper prompts (a call's reply, where a message goes, a title) on the Claude plan, when
# the user didn't pick the orchestrator's model: the chat's big model (Opus) is several seconds
# slower for one line, and a call waits for it.
FAST_CLAUDE = "haiku"
DEFAULT_PLAN_SECONDS = 25.0


class OrchestratorBrain:
    """Stateless one-shot AI helper for Codoh's orchestrator and helper tasks.

    Model preference order:
    1. Explicit ``(cfg.orchestrator_account, cfg.orchestrator_model)`` when configured.
    2. The active chat's ``(account, model)`` returned by ``active_model()``, when unset.
    3. ``cfg.ai_order`` fallback chain (skipping resting accounts in ``abdoh_core.ai.health``).
    """

    def __init__(
        self,
        cfg: Any,
        *,
        active_model: Callable[[], tuple[str, str] | None] | None = None,
        ask_fn: Callable[..., str] | None = None,
    ):
        self.cfg = cfg
        self._active_model = active_model
        self._ask_fn = ask_fn or ask_once

    def preferred(self) -> tuple[str, str] | None:
        """Return ``(account, model)`` to try first, or ``None`` to follow ``ai_order``."""
        acc = normalize_account(getattr(self.cfg, "orchestrator_account", ""))
        model = str(getattr(self.cfg, "orchestrator_model", "") or "").strip()
        if acc:
            return (acc, model)
        if self._active_model is not None:
            try:
                active = self._active_model()
            except Exception:
                active = None
            if active and active[0]:
                active_acc = normalize_account(active[0])
                if active_acc:
                    return (active_acc, str(active[1] or "").strip())
        return None

    def quick(self) -> tuple[str, str] | None:
        """What a short helper prompt runs on: the orchestrator the user picked, else the
        chat's plan with its fast model (Claude's)."""
        chosen = self.preferred()
        picked = normalize_account(getattr(self.cfg, "orchestrator_account", ""))
        if chosen and not picked and chosen[0] == health.CODE:
            return (chosen[0], FAST_CLAUDE)
        return chosen

    def ask_ai(self, prompt: str, seconds: float = DEFAULT_ASK_SECONDS) -> str:
        """Answer a short helper prompt (titles, commit messages, triage, side Q&A, summaries)."""
        return str(
            self._ask_fn(
                self.cfg,
                prompt,
                seconds=seconds,
                preferred=self.quick(),
            )
            or ""
        )

    def summarize(self, prompt: str, seconds: float = DEFAULT_ASK_SECONDS) -> str:
        """A chat's small summary (codoh/engine/digests.py): the model picked for that, else
        what every short helper prompt runs on."""
        account = normalize_account(getattr(self.cfg, "summary_account", ""))
        model = str(getattr(self.cfg, "summary_model", "") or "").strip()
        chosen = (account, model) if account else self.quick()
        return str(self._ask_fn(self.cfg, prompt, seconds=seconds, preferred=chosen) or "")

    def plan_with_ai(self, prompt: str, seconds: float = DEFAULT_PLAN_SECONDS) -> str:
        """Plan multi-agent steps for ``codoh.engine.steps`` using the orchestrator model."""
        return str(
            self._ask_fn(
                self.cfg,
                prompt,
                seconds=seconds,
                preferred=self.preferred(),
            )
            or ""
        )
