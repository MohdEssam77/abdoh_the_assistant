"""Learn once, check cheaply (ABDOH_EPIC_16.md, story 227).

A site's *recipe* is the pages that hold what a routine tracks (found once by the browser agent,
or the site's own address). A check reads them in one browser start and hashes the text with the
volatile parts (clocks, "5 minutes ago", tokens) taken out: the same hash means nothing changed,
and no AI is asked. Only a change goes to the AI, fenced as untrusted page content.

Layer 1: an address that is a feed (iCal, RSS) is read with plain HTTP, no browser at all; an
iCal feed's events become the tracked items directly (no AI either).
"""

from __future__ import annotations

import difflib
import hashlib
import re
import urllib.request
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta

from abdoh.browser.engine import BrowserManager
from abdoh.browser.policy import origin_allowed
from abdoh.browser.vault import Site
from abdoh_core.text import utf8

MAX_TEXT = 40_000  # the most page text kept for the next diff
_VOLATILE_PATTERNS = (
    re.compile(r"\b\d{1,2}:\d{2}:\d{2}\b"),  # a clock with seconds
    re.compile(r"\b\d+\s+(?:second|minute|hour)s?\s+ago\b", re.I),
    re.compile(r"\bvor\s+\d+\s+(?:Sekunden?|Minuten?|Stunden?)\b", re.I),
    re.compile(r"(?i)\b(?:csrf|nonce|token|session_id|sesskey)[=:]\s*[A-Za-z0-9._-]{8,}"),
)
_FEED = re.compile(
    r"(\.ics|\.ical|\.rss|\.atom|/feed/?|[?&](?:format|type)=(?:ical|ics|rss))(\?|$|&)", re.I
)


def normalize_content(text: str) -> str:
    """Without what changes on every visit, whitespace collapsed: stable to hash."""
    cleaned = str(text or "")
    for pat in _VOLATILE_PATTERNS:
        cleaned = pat.sub("", cleaned)
    lines = [" ".join(line.split()) for line in cleaned.splitlines()]
    return "\n".join(line for line in lines if line)


def content_hash(text: str) -> str:
    return hashlib.sha256(utf8(normalize_content(text))).hexdigest()


def text_diff(old_text: str, new_text: str, max_chars: int = 4000) -> str:
    """The lines that came (+) and went (-) between two readings."""
    old_lines = normalize_content(old_text).splitlines()
    new_lines = normalize_content(new_text).splitlines()
    if not old_lines:
        body = "\n".join(new_lines)
        return body[:max_chars] + ("\n…[truncated]" if len(body) > max_chars else "")
    diff = difflib.unified_diff(old_lines, new_lines, lineterm="", n=0)
    meaningful = [
        line for line in diff if line.startswith(("+", "-")) and not line.startswith(("+++", "---"))
    ]
    joined = "\n".join(meaningful)
    if len(joined) > max_chars:
        joined = joined[:max_chars].rstrip() + "\n…[truncated]"
    return joined


@dataclass
class SiteRecipe:
    """Kept with the site (sites.yaml): where to look. What was seen is kept by each routine."""

    urls: list[str] = field(default_factory=list)
    broken_count: int = 0

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict | None, fallback_url: str = "") -> SiteRecipe:
        raw = raw if isinstance(raw, dict) else {}
        urls = [str(u).strip() for u in (raw.get("urls") or []) if str(u).strip()]
        return cls(urls=urls or ([fallback_url] if fallback_url else []),
                   broken_count=int(raw.get("broken_count") or 0))  # fmt: skip

    @classmethod
    def of(cls, site: Site) -> SiteRecipe:
        recipe = cls.from_dict(site.recipe, fallback_url=site.url)
        recipe.urls = [u for u in recipe.urls if origin_allowed(u, site.allowed_origins)]
        return recipe if recipe.urls else cls(urls=[site.url])


def is_feed(url: str) -> bool:
    return bool(_FEED.search(str(url or "")))


def _http_get(url: str, timeout: float = 20.0) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Abdoh"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - http(s), allowlisted
        return resp.read(2_000_000).decode("utf-8", errors="replace")


def run_recipe(
    manager: BrowserManager,
    site: Site,
    recipe: SiteRecipe,
    *,
    last_hash: str = "",
    last_text: str = "",
    http_get: Callable[[str], str] | None = None,
) -> dict:
    """Read the recipe's pages; the hash gate.

    {"ok": True, "changed": False, "hash"}: nothing new, no AI needed.
    {"ok": True, "changed": True, "hash", "text", "diff", "items"?}: what to look at ("items":
    from an iCal feed, ready as they are).
    {"ok": False, "needs_login" | "deferred" | "broken", "error"}: no reading this time."""
    urls = [u for u in (recipe.urls or [site.url]) if origin_allowed(u, site.allowed_origins)]
    urls = urls or [site.url]
    feeds = [u for u in urls if is_feed(u)]
    pages = [u for u in urls if not is_feed(u)]
    chunks: list[str] = []
    items: list[dict] = []
    for url in feeds:
        try:
            body = (http_get or _http_get)(url)
        except Exception as exc:
            recipe.broken_count += 1
            return {"ok": False, "broken": True, "error": f"Couldn't read {url}: {exc}"}
        found = parse_ical(body)
        if found:
            items.extend(found)
            body = "\n".join(f"{i['title']} | {i['due_at']}" for i in found)
        chunks.append(f"## {url}\n{body}")
    if pages:
        res = manager.read_pages(site, pages)
        if not res.get("ok"):
            if res.get("error") and not (res.get("needs_login") or res.get("deferred")):
                recipe.broken_count += 1
                res["broken"] = True
            return res
        chunks.extend(f"## {p.title or p.url}\n{p.text}" for p in res["pages"])
    combined = "\n\n".join(chunks).strip()
    if not combined:
        recipe.broken_count += 1
        return {"ok": False, "broken": True, "error": "The pages were empty."}
    recipe.broken_count = 0
    new_hash = content_hash(combined)
    if last_hash and new_hash == last_hash:
        return {"ok": True, "changed": False, "hash": new_hash}
    text = combined[:MAX_TEXT]  # against as much as was kept: the rest isn't new
    out = {"ok": True, "changed": True, "hash": new_hash, "text": text,
           "diff": text_diff(last_text, text)}  # fmt: skip
    if feeds and not pages:
        out["items"] = items
    return out


# ----- iCal (RFC 5545), just what deadlines need -----


def _unfold(text: str) -> list[str]:
    lines: list[str] = []
    for line in str(text or "").replace("\r\n", "\n").split("\n"):
        if line[:1] in (" ", "\t") and lines:
            lines[-1] += line[1:]
        else:
            lines.append(line)
    return lines


def _ical_time(value: str, params: str) -> str:
    """An iCal DTSTART/DUE as ISO-8601 with its offset ("" if unreadable)."""
    value = value.strip()
    try:
        if re.fullmatch(r"\d{8}", value):  # a whole day: due at its end
            d = date(int(value[:4]), int(value[4:6]), int(value[6:]))
            local = datetime(d.year, d.month, d.day, 23, 59).astimezone()
            return local.isoformat()
        stamp = datetime.strptime(value.rstrip("Z"), "%Y%m%dT%H%M%S")
        if value.endswith("Z"):
            return stamp.replace(tzinfo=UTC).astimezone().isoformat()
        tzid = re.search(r"TZID=([^;:]+)", params or "")
        if tzid:
            try:
                from zoneinfo import ZoneInfo

                return stamp.replace(tzinfo=ZoneInfo(tzid.group(1))).isoformat()
            except Exception:
                pass
        return stamp.astimezone().isoformat()  # floating time: this computer's
    except ValueError:
        return ""


def _ical_text(value: str) -> str:
    return (value.replace("\\n", " ").replace("\\N", " ").replace("\\,", ",")
            .replace("\\;", ";").replace("\\\\", "\\").strip())  # fmt: skip


def parse_ical(text: str, days_back: int = 7) -> list[dict]:
    """The events and to-dos of an iCal feed as tracked items ({title, course, due_at, url,
    uid}); [] when it isn't one. What ended more than `days_back` days ago is left out."""
    if "BEGIN:VCALENDAR" not in str(text or "")[:2000].upper():
        return []
    items: list[dict] = []
    current: dict | None = None
    oldest = datetime.now().astimezone() - timedelta(days=days_back)
    for line in _unfold(text):
        upper = line.upper()
        if upper in ("BEGIN:VEVENT", "BEGIN:VTODO"):
            current = {}
            continue
        if upper in ("END:VEVENT", "END:VTODO"):
            if current and current.get("title"):
                due = current.get("due") or current.get("start") or ""
                try:
                    if due and datetime.fromisoformat(due) < oldest:
                        current = None
                        continue
                except ValueError:
                    pass
                items.append({"title": current["title"], "course": current.get("course", ""),
                              "due_at": due, "url": current.get("url", ""),
                              "uid": current.get("uid", "")})  # fmt: skip
            current = None
            continue
        if current is None or ":" not in line:
            continue
        head, value = line.split(":", 1)
        name, _, params = head.partition(";")
        name = name.upper()
        if name == "SUMMARY":
            current["title"] = _ical_text(value)[:200]
        elif name == "CATEGORIES":
            current["course"] = _ical_text(value).split(",")[0][:120]
        elif name == "DUE":
            current["due"] = _ical_time(value, params)
        elif name == "DTSTART":
            current["start"] = _ical_time(value, params)
        elif name == "URL":
            current["url"] = value.strip()[:300]
        elif name == "UID":
            current["uid"] = value.strip()[:200]
    return items
