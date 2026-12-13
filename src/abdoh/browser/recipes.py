"""Learn-once site recipes and zero-token content hash gate for Abdoh's browser (Story 227).

Layer 1 (``kind="http"``): plain HTTP GET for genuine RSS/iCal/public URLs.
Layer 2 (``kind="playwright"``): replay saved multi-page/multi-course URLs via BrowserManager,
strip volatile timestamps/nonces, and hash normalized content.
Unchanged hash -> 0 AI calls. Changed hash -> compact fenced diff only.
"""

from __future__ import annotations

import difflib
import hashlib
import re
import urllib.request
from collections.abc import Callable
from dataclasses import asdict, dataclass, field

from abdoh.browser.engine import BrowserManager
from abdoh.browser.policy import fence_untrusted
from abdoh.browser.vault import Site

_VOLATILE_PATTERNS = (
    re.compile(r"\b\d{1,2}:\d{2}:\d{2}\b"),  # ticking clock seconds
    re.compile(r"\b\d+\s+(?:second|minute|hour)s?\s+ago\b", re.I),
    re.compile(r"(?i)\b(?:csrf|nonce|token|session_id)[=:]\s*[A-Za-z0-9._-]{8,}"),
)


def normalize_content(text: str) -> str:
    """Strip volatile timestamps/nonces and collapse whitespace for stable hashing."""
    cleaned = str(text or "")
    for pat in _VOLATILE_PATTERNS:
        cleaned = pat.sub("", cleaned)
    lines = [" ".join(line.split()) for line in cleaned.splitlines()]
    return "\n".join(line for line in lines if line)


def content_hash(text: str) -> str:
    return hashlib.sha256(normalize_content(text).encode("utf-8")).hexdigest()


def text_diff(old_text: str, new_text: str, max_chars: int = 4000) -> str:
    """Compact line diff of what changed between two normalized snapshots."""
    old_lines = normalize_content(old_text).splitlines()
    new_lines = normalize_content(new_text).splitlines()
    if not old_lines:
        body = "\n".join(new_lines)
        return body[:max_chars] + ("\n…[truncated]" if len(body) > max_chars else "")
    diff = list(difflib.unified_diff(old_lines, new_lines, lineterm="", n=1))
    # Keep only +/- lines (skipping ---/+++ headers) for token efficiency
    meaningful = [
        line for line in diff if line.startswith(("+", "-")) and not line.startswith(("+++", "---"))
    ]
    joined = "\n".join(meaningful)
    if len(joined) > max_chars:
        joined = joined[:max_chars].rstrip() + "\n…[truncated]"
    return joined


@dataclass
class SiteRecipe:
    urls: list[str] = field(default_factory=list)
    kind: str = "playwright"  # "playwright" | "http"
    actions: list[dict] = field(default_factory=list)
    last_hash: str = ""
    last_text: str = ""
    broken_count: int = 0

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict | None, fallback_url: str = "") -> SiteRecipe:
        if not isinstance(raw, dict):
            return cls(urls=[fallback_url] if fallback_url else [])
        urls = [str(u).strip() for u in (raw.get("urls") or []) if str(u).strip()]
        if not urls and fallback_url:
            urls = [fallback_url]
        return cls(
            urls=urls,
            kind=str(raw.get("kind") or "playwright"),
            actions=[a for a in (raw.get("actions") or []) if isinstance(a, dict)],
            last_hash=str(raw.get("last_hash") or ""),
            last_text=str(raw.get("last_text") or ""),
            broken_count=int(raw.get("broken_count") or 0),
        )


def _default_http_get(url: str, timeout: float = 15.0) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Abdoh/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - http/https only
        return resp.read().decode("utf-8", errors="replace")


def run_recipe(
    manager: BrowserManager,
    site: Site,
    recipe: SiteRecipe,
    *,
    http_get: Callable[[str], str] | None = None,
) -> dict:
    """Execute a saved site recipe and apply the zero-token hash gate."""
    urls = recipe.urls or [site.url]
    chunks: list[str] = []
    titles: list[str] = []

    if recipe.kind == "http":
        getter = http_get or _default_http_get
        for url in urls:
            try:
                body = getter(url)
            except Exception as exc:
                recipe.broken_count += 1
                return {"ok": False, "broken": True, "error": str(exc)}
            chunks.append(f"## {url}\n{body}")
    else:
        for url in urls:
            res = manager.fetch(url, read_only=True, actions=recipe.actions or None)
            if res.get("deferred"):
                return {"ok": False, "deferred": True, "error": res.get("error", "")}
            if res.get("needs_login"):
                return {
                    "ok": False,
                    "needs_login": True,
                    "reason": res.get("reason", "needs_login"),
                    "url": res.get("url", url),
                }
            if not res.get("ok"):
                recipe.broken_count += 1
                return {"ok": False, "broken": True, "error": res.get("error", "Fetch failed")}
            snap = res["snapshot"]
            if snap.title:
                titles.append(snap.title)
            chunks.append(f"## {snap.title or snap.url}\n{snap.text}")

    combined = "\n\n".join(chunks).strip()
    if not combined:
        recipe.broken_count += 1
        return {"ok": False, "broken": True, "error": "Empty page content."}

    new_hash = content_hash(combined)
    recipe.broken_count = 0
    if recipe.last_hash and new_hash == recipe.last_hash:
        return {
            "ok": True,
            "changed": False,
            "ai_needed": False,
            "hash": new_hash,
            "title": " / ".join(titles),
        }

    diff = text_diff(recipe.last_text, combined)
    fenced = fence_untrusted(
        diff or combined,
        url=urls[0],
        title=" / ".join(titles) or site.name,
    )
    recipe.last_hash = new_hash
    recipe.last_text = combined[:24000]
    manager.vault.set_recipe(site.id, recipe.to_dict())
    return {
        "ok": True,
        "changed": True,
        "ai_needed": True,
        "hash": new_hash,
        "diff": diff,
        "text": combined,
        "fenced": fenced,
        "title": " / ".join(titles),
    }
