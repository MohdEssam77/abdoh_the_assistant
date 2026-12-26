"""What the AIs' tokens are worth: the Spending page (the last 24 hours, 7 days and 30 days, or
the days you pick).

Where the numbers come from:
- Claude Code and Codex write every reply's tokens in their own logs on this computer
  (`~/.claude/projects`, `~/.codex/sessions`). They cover all use of the plan, in Codoh or not, and
  the time before this page existed. Only the numbers, model, time and folder are read.
- Antigravity keeps each answer's tokens in its own databases (`~/.gemini`, agy_log.py), read the
  same way.
- Antigravity and OpenCode also say a reply's tokens as it ends: Codoh writes them in its own small
  log (`spending/replies.jsonl`). Antigravity's count only on days its databases say nothing about.

The logs can be a gigabyte. They're read in the background and only while the page is used; what
was read is summed up per hour in `spending/index.json`, so the next time only new lines are read.
Each reply counts once, also when a copied chat has it a second time.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
import threading
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path

from abdoh_core.files import read_saved, write_atomic
from codoh.engine import agy_log
from codoh.engine.prices import Prices, cost

log = logging.getLogger(__name__)

VERSION = 3
KEEP_HOURS = 366 * 24
DAY_BARS = 62  # days you pick: a bar per day up to here, then per week
LOOK_SECONDS = 20.0  # the page is open: how often the logs are looked at again
SIZES = (0, 100_000, 200_000, 272_000)  # a long prompt can cost more: from these on
ACCOUNTS = ("claude", "chatgpt", "gemini", "openrouter")
SAID = "gemini-said"  # Antigravity's replies as Codoh wrote them down: its databases go first
INPUT, CACHED, WRITTEN, WRITTEN_HOUR, OUTPUT, SEARCHES, REPLIES, USD = range(8)


def _int(value) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _hour(stamp) -> int:
    """An ISO time as hours since 1970 (0: not a time)."""
    try:
        return int(datetime.fromisoformat(str(stamp).replace("Z", "+00:00")).timestamp() // 3600)
    except (ValueError, OverflowError, OSError):
        return 0


def _short(*words) -> str:
    return hashlib.blake2b("|".join(map(str, words)).encode(), digest_size=6).hexdigest()


def of_acp(usage: dict) -> dict | None:
    """A reply's tokens as an ACP agent says them -> {input, cached, written, output}. `inputTokens`
    has the cached ones in it, or (older agents) not: the total tells."""
    if not isinstance(usage, dict):
        return None
    given, output = _int(usage.get("inputTokens")), _int(usage.get("outputTokens"))
    cached, written = _int(usage.get("cachedReadTokens")), _int(usage.get("cachedWriteTokens"))
    total, thought = _int(usage.get("totalTokens")), _int(usage.get("thoughtTokens"))
    if not given + output + cached + written:
        return None
    if total and total == given + output + cached + written + thought and thought:
        output += thought
        fresh = given
    elif total == given + output or not total:
        fresh = given - cached - written if given >= cached + written else given
    else:
        fresh = given
    return {"input": max(0, fresh), "cached": cached, "written": written, "output": output}


def picked_days(start: str, end: str, today: date) -> tuple[date, date] | None:
    """The days picked on the page ("2026-12-01", "2026-12-24"), in order, none after today or
    before what is kept. None: not two days."""
    try:
        first, last = sorted((date.fromisoformat(start), date.fromisoformat(end)))
    except (TypeError, ValueError):
        return None
    oldest = today - timedelta(hours=KEEP_HOURS)
    return max(oldest, min(first, today)), max(oldest, min(last, today))


def _picked_slots(first: date, last: date) -> tuple[str, dict]:
    """The bars of the days picked: (hour, day or week, {slot: when it starts})."""
    if first == last:
        begins, ends = (
            int(datetime(d.year, d.month, d.day).timestamp() // 3600)
            for d in (first, first + timedelta(days=1))
        )
        return "hour", {h: datetime.fromtimestamp(h * 3600).isoformat()
                        for h in range(begins, ends)}  # fmt: skip
    count = (last - first).days + 1
    step = 1 if count <= DAY_BARS else 7
    starts = [first + timedelta(days=n) for n in range(0, count, step)]
    return "day" if step == 1 else "week", {d: d.isoformat() for d in starts}


class Spending:
    def __init__(
        self,
        folder: Path,
        home: Callable[[], Path | None] = lambda: None,
        codex_home: Path | None = None,
        prices: Prices | None = None,
        now: Callable[[], float] = time.time,
    ):
        self.folder = Path(folder)
        self.replies = self.folder / "replies.jsonl"
        self.index = self.folder / "index.json"
        self._home = home
        self._codex_openrouter = codex_home  # Codoh's Codex for OpenRouter keeps its logs there
        self.prices = prices or Prices(self.folder / "prices.json", now=now)
        self._now = now
        self._lock = threading.Lock()  # of what was read
        self._writing = threading.Lock()  # of replies.jsonl
        self._files: dict[str, dict] = {}
        self._seen: dict[str, int] = {}  # a reply's id -> its hour
        self._rows: dict[tuple, list] = {}
        self._loaded = False
        self._reading = False
        self._looked = -1e18
        self.ready = False  # everything was read once since Codoh started

    # ----- Codoh's own log -----

    def add(self, account: str, model: str, folder: str, tokens: dict, usd: float | None = None):
        """A reply ended: its tokens, for the agents that keep no log of their own."""
        line = {"at": self._now(), "id": os.urandom(6).hex(), "account": account, "model": model,
                "folder": folder, **tokens}  # fmt: skip
        if usd is not None:
            line["usd"] = usd
        try:
            with self._writing:
                self.folder.mkdir(parents=True, exist_ok=True)
                with self.replies.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(line) + "\n")
        except OSError:
            log.warning("Codoh: couldn't write down a reply's tokens", exc_info=True)

    # ----- reading the logs -----

    def look(self, wait: bool = False) -> None:
        """Read what's new in the logs, in the background."""
        with self._lock:
            if self._reading or self._now() - self._looked < LOOK_SECONDS:
                return
            self._reading, self._looked = True, self._now()
        if wait:
            self._read()
        else:
            threading.Thread(target=self._read, name="codoh-spending", daemon=True).start()

    @property
    def reading(self) -> bool:
        return self._reading

    def _read(self) -> None:
        try:
            self._load()
            changed = False
            for path, kind in self._logs():
                try:
                    changed |= self._read_file(path, kind)
                except (OSError, sqlite3.Error):
                    log.debug("Codoh: couldn't read %s", path, exc_info=True)
            self.ready = True
            if changed:
                self._save()
            self.prices.renew()
        except Exception:
            log.exception("Codoh: couldn't sum up the tokens")
        finally:
            self._reading = False

    def _logs(self) -> list[tuple[Path, str]]:
        home = self._home()
        claude = Path(home or Path.home()) / ".claude"
        codex = Path(home or Path.home()) / ".codex"
        if home is None:
            claude = Path(os.environ.get("CLAUDE_CONFIG_DIR") or claude)
            codex = Path(os.environ.get("CODEX_HOME") or codex)
        places = [(claude / "projects", "claude")]
        places += [(codex / name, "chatgpt") for name in ("sessions", "archived_sessions")]
        if self._codex_openrouter is not None:
            places.append((Path(self._codex_openrouter) / "sessions", "openrouter"))
        found = [(self.replies, "own")] if self.replies.is_file() else []
        for place, kind in places:
            if place.is_dir():
                found += [(p, kind) for p in place.rglob("*.jsonl")]
        for name in agy_log.PLACES:
            place = Path(home or Path.home()) / ".gemini" / name / "conversations"
            if place.is_dir():
                found += [(p, "gemini") for p in place.glob("*.db")]
        return found

    def _read_agy(self, path: Path) -> bool:
        """One conversation of Antigravity, when something was written in it."""
        now, known = agy_log.stamp(path), self._files.get(str(path))
        if known is not None and known.get("stamp") == now:
            return False
        for one in agy_log.read(path):
            self._count(_short("agy", one["id"]), one["at"] // 3600, "gemini", one["model"],
                        one["folder"], [one["input"], one["cached"], one["written"], 0,
                                        one["output"], 0])  # fmt: skip
        self._files[str(path)] = {"stamp": now}
        return True

    def _read_file(self, path: Path, kind: str) -> bool:
        if kind == "gemini":
            return self._read_agy(path)
        info = path.stat()
        key = str(path)
        known = self._files.get(key)
        if known is None:
            if info.st_mtime < self._now() - KEEP_HOURS * 3600:
                return False
            known = {"at": 0}
        if info.st_size == known["at"]:
            return False
        if info.st_size < known["at"]:  # written anew: what was counted isn't counted again
            known = {"at": 0}
        else:
            known = dict(known)
        parse = {"claude": self._claude, "own": self._own}.get(kind, self._codex)
        with path.open("rb") as f:
            f.seek(known["at"])
            for line in f:
                if not line.endswith(b"\n"):
                    break  # still being written: next time
                known["at"] += len(line)
                try:
                    parse(line, known, kind)
                except (ValueError, TypeError, AttributeError):
                    continue  # one broken line
        self._files[key] = known
        return True

    def _claude(self, line: bytes, known: dict, kind: str) -> None:
        if b'"usage"' not in line or b'"assistant"' not in line:
            return
        entry = json.loads(line)
        message = entry.get("message") or {}
        usage, model = message.get("usage"), str(message.get("model") or "")
        if entry.get("type") != "assistant" or not usage or not model or model == "<synthetic>":
            return
        known.setdefault("folder", str(entry.get("cwd") or ""))
        name = str(message.get("id") or "")
        account = "openrouter" if "/" in model or name.startswith("gen-") else "claude"
        written = _int(usage.get("cache_creation_input_tokens"))
        hour_long = _int((usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens"))
        hour_long = min(hour_long, written)
        searches = _int((usage.get("server_tool_use") or {}).get("web_search_requests"))
        self._count(_short(name, entry.get("requestId")) if name else "",
                    _hour(entry.get("timestamp")), account, model, known["folder"],
                    [_int(usage.get("input_tokens")), _int(usage.get("cache_read_input_tokens")),
                     written - hour_long, hour_long, _int(usage.get("output_tokens")),
                     searches])  # fmt: skip

    def _codex(self, line: bytes, known: dict, kind: str) -> None:
        if not any(w in line for w in (b'"token_count"', b'"turn_context"', b'"session_meta"')):
            return
        entry = json.loads(line)
        data = entry.get("payload") or {}
        if entry.get("type") in ("session_meta", "turn_context"):
            if data.get("cwd"):
                known.setdefault("folder", str(data["cwd"]))
            if data.get("model"):
                known["model"] = str(data["model"])
            return
        info = data.get("info")
        if data.get("type") != "token_count" or not isinstance(info, dict):
            return
        total, last = info.get("total_token_usage") or {}, info.get("last_token_usage")
        names = ("input_tokens", "cached_input_tokens", "cache_write_input_tokens",
                 "output_tokens")  # fmt: skip
        sums = [_int(total.get(n)) for n in names]
        if last:
            given, cached, written, output = (_int(last.get(n)) for n in names)
        else:
            before = known.get("total") or [0, 0, 0, 0]
            given, cached, written, output = (
                max(0, a - b) for a, b in zip(sums, before, strict=True)
            )
        known["total"] = sums
        # said again with nothing new, or a forked chat's copy of it: the same sums
        self._count(_short("codex", *sums, given, cached, output), _hour(entry.get("timestamp")),
                    kind, known.get("model") or "", known.get("folder") or "",
                    [max(0, given - cached - written), cached, written, 0, output, 0])  # fmt: skip

    def _own(self, line: bytes, known: dict, kind: str) -> None:
        e = json.loads(line)
        counts = [_int(e.get(k)) for k in ("input", "cached", "written")]
        account = str(e.get("account"))
        account = SAID if account == "gemini" else account
        self._count(_short("own", e["id"]), int(float(e["at"]) // 3600), account,
                    str(e.get("model") or ""), str(e.get("folder") or ""),
                    [*counts, 0, _int(e.get("output")), 0], e.get("usd"))  # fmt: skip

    def _count(self, name, hour, account, model, folder, counts, usd=None) -> None:
        if account not in (*ACCOUNTS, SAID) or not hour or not sum(counts):
            return
        if hour < self._now() // 3600 - KEEP_HOURS:
            return
        with self._lock:
            if name:
                if name in self._seen:
                    return
                self._seen[name] = hour
            prompt = sum(counts[:4])
            size = max(n for n, least in enumerate(SIZES) if prompt >= least)
            row = self._rows.setdefault((hour, account, model, folder, size, usd is not None),
                                        [0] * 8)  # fmt: skip
            for n, value in enumerate(counts):
                row[n] += value
            row[REPLIES] += 1
            row[USD] += float(usd or 0)

    # ----- kept between starts -----

    def _load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        kept = read_saved(self.index, {})
        if not isinstance(kept, dict) or kept.get("version") not in (2, VERSION):
            return
        try:
            rows = {tuple(r[:6]): list(r[6:14]) for r in kept["rows"] if len(r) == 14}
            files, seen = dict(kept["files"]), dict(kept["seen"])
            if kept["version"] == 2:  # Gemini was only what Codoh wrote down. (Not read anew:
                # it may know more than the logs that are still there.)
                rows = {(k[0], SAID if k[1] == "gemini" else k[1], *k[2:]): v
                        for k, v in rows.items()}  # fmt: skip
        except (KeyError, TypeError, ValueError):
            return  # broken: everything is read anew
        with self._lock:
            self._rows, self._files, self._seen = rows, files, seen

    def _save(self) -> None:
        oldest = self._now() // 3600 - KEEP_HOURS
        with self._lock:
            self._rows = {k: v for k, v in self._rows.items() if k[0] >= oldest}
            self._seen = {k: h for k, h in self._seen.items() if h >= oldest}
            self._files = {p: f for p, f in self._files.items() if Path(p).exists()}
            text = json.dumps({"version": VERSION, "files": self._files, "seen": self._seen,
                               "rows": [[*k, *v] for k, v in self._rows.items()]},
                              separators=(",", ":"))  # fmt: skip
        try:
            write_atomic(self.index, text)
        except OSError:
            log.warning("Codoh: couldn't keep the summed up tokens", exc_info=True)

    # ----- the page -----

    def report(
        self,
        name_of: Callable[[str], str] = lambda folder: Path(folder).name,
        start: str = "",
        end: str = "",
    ) -> dict:
        """{"day", "week", "month"}: each with its bars, and per plan, model and project what the
        tokens are worth ("usd") and how many there were. With `start` and `end` (days) also
        "custom": the same for those days, with what a bar is ("unit") and what was asked."""
        with self._lock:
            rows = [(k, list(v)) for k, v in self._rows.items()]
        now = datetime.fromtimestamp(self._now())
        hour = now.replace(minute=0, second=0, microsecond=0)
        hours = [hour - timedelta(hours=n) for n in range(23, -1, -1)]
        days = [now.date() - timedelta(days=n) for n in range(29, -1, -1)]
        spans = {
            "day": {int(h.timestamp() // 3600): h.isoformat() for h in hours},
            "week": {d: d.isoformat() for d in days[-7:]},
            "month": {d: d.isoformat() for d in days},
        }
        picked, unit = picked_days(start, end, now.date()), ""
        if picked:
            unit, spans["custom"] = _picked_slots(*picked)

        def slot_of(span: str, at: int):
            if span == "day" or (span == "custom" and unit == "hour"):
                return at
            day = day_of[at]
            if span == "custom" and unit == "week":
                first, last = picked
                return day - timedelta(days=(day - first).days % 7) if day <= last else None
            return day

        day_of: dict[int, object] = {}
        known: dict[str, dict | None] = {}
        named: dict[str, str] = {}
        priced = []
        for (at, *_), _v in rows:
            if at not in day_of:
                day_of[at] = datetime.fromtimestamp(at * 3600).date()
        logged = {day_of[k[0]] for k, _v in rows if k[1] == "gemini"}
        for (at, account, model, folder, size, paid), v in rows:
            if account == SAID:
                if day_of[at] in logged:
                    continue  # the same replies
                account = "gemini"
            if model not in known:
                known[model] = self.prices.of(model)
            price = known[model]
            usd = v[USD] if paid else cost(price, SIZES[size], v) if price else None
            if folder not in named:
                named[folder] = name_of(folder) if folder else ""
            priced.append((at, account, model, named[folder], usd, v))
        out = {}
        for span, slots in spans.items():
            bars = {slot: {"at": label, "by": {}} for slot, label in slots.items()}
            plans: dict[str, dict] = {}
            projects: dict[str, dict] = {}
            for at, account, model, project, usd, v in priced:
                bar = bars.get(slot_of(span, at))
                if bar is None:
                    continue
                tokens = sum(v[:5])
                mine = bar["by"].setdefault(account, {"usd": 0.0, "tokens": 0})
                plan = plans.setdefault(account, {"account": account, "usd": 0.0, "tokens": 0,
                                                  "replies": 0, "models": {}})  # fmt: skip
                one = plan["models"].setdefault(model, {
                    "model": model, "usd": 0.0, "known": True, "tokens": 0, "replies": 0,
                    "input": 0, "cached": 0, "written": 0, "output": 0})  # fmt: skip
                where = projects.setdefault(project, {"name": project, "usd": 0.0, "tokens": 0})
                for total in (mine, plan, one, where):
                    total["usd"] += usd or 0.0
                    total["tokens"] += tokens
                one["known"] = one["known"] and usd is not None
                one["input"] += v[INPUT]
                one["cached"] += v[CACHED]
                one["written"] += v[WRITTEN] + v[WRITTEN_HOUR]
                one["output"] += v[OUTPUT]
                one["replies"] += v[REPLIES]
                plan["replies"] += v[REPLIES]

            def most(found: dict) -> list:
                return sorted(found.values(), key=lambda x: (-x["usd"], -x["tokens"]))

            for plan in plans.values():
                plan["models"] = most(plan["models"])
            out[span] = {"bars": list(bars.values()), "plans": most(plans),
                         "projects": most(projects)}  # fmt: skip
        if picked:
            out["custom"].update(asked=[start, end], unit=unit, first=picked[0].isoformat(),
                                 last=picked[1].isoformat())  # fmt: skip
        if rows:
            out["since"] = min(day_of.values()).isoformat()
        return out
