"""How full a chat's context is, for Codoh's ring and Context panel (ABDOH_EPIC_24.md, story 307).

Each agent says it its own way: Claude Code answers `get_context_usage` (parts by category),
Antigravity and OpenCode send ACP's `usage_update` (used and size), Codex sends
`thread/tokenUsage/updated`. They all become {"used", "size", "percent", "parts", "auto_at"}:
`parts` is [{"name", "tokens", "kind"}] ("used", "buffer" or "free"; [] when the agent only
gives the total), `auto_at` the percent where it compacts by itself (None when it doesn't say).
"""

from __future__ import annotations

SHOWN = ("used", "buffer", "free")  # Claude Code's "deferred" parts aren't in the context


def _number(value) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def shaped(used, size, parts=(), auto_at=None) -> dict | None:
    used, size = _number(used), _number(size)
    if size <= 0:
        return None
    return {"used": used, "size": size, "percent": min(100, round(used * 100 / size)),
            "parts": list(parts), "auto_at": auto_at}  # fmt: skip


def from_claude(answer: dict) -> dict | None:
    """Claude Code's get_context_usage answer (Claude Code 2.1)."""
    parts = [
        {
            "name": str(c.get("name") or c.get("id") or ""),
            "tokens": _number(c.get("tokens")),
            "kind": str(c.get("kind") or "used"),
        }
        for c in answer.get("categories") or []
        if isinstance(c, dict) and c.get("kind", "used") in SHOWN and _number(c.get("tokens"))
    ]
    size = _number(answer.get("maxTokens"))
    auto = _number(answer.get("autoCompactThreshold"))
    auto_at = round(auto * 100 / size) if answer.get("isAutoCompactEnabled") and auto and size \
        else None  # fmt: skip
    return shaped(answer.get("totalTokens"), size, parts, auto_at)


def skills_of_claude(answer: dict) -> list[dict]:
    """The skills Claude Code loaded (its context answer names them, story 308)."""
    found = []
    for s in (answer.get("skills") or {}).get("skillFrontmatter") or []:
        if isinstance(s, dict) and s.get("name"):
            found.append(
                {
                    "name": str(s["name"]),
                    "source": str(s.get("source") or ""),
                    "path": str(s.get("path") or ""),
                    "tokens": _number(s.get("tokens")),
                }
            )
    return found


def from_acp(update: dict) -> dict | None:
    """ACP's usage_update (Antigravity, OpenCode)."""
    return shaped(update.get("used"), update.get("size"))


def from_codex(params: dict) -> dict | None:
    """Codex's thread/tokenUsage/updated: the last turn's tokens are what's in the context."""
    usage = (params or {}).get("tokenUsage") or {}
    last = usage.get("last") or usage.get("total") or {}
    used = last.get("totalTokens")
    if used is None:
        used = _number(last.get("inputTokens")) + _number(last.get("outputTokens"))
    return shaped(used, usage.get("modelContextWindow"))


def tokens(n: int) -> str:
    """38k, 1M, 1.2M, 950."""
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}".rstrip("0").rstrip(".") + "M"
    if n >= 1000:
        return f"{round(n / 1000)}k"
    return str(n)
