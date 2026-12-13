"""Stateful recurring routines engine (Epic 16, Story 228).

Evolves one-shot `watching.py` into persistent, stateful standing orders that remember what they
already saw across runs (e.g., all courses & assignments on Saarland CMS) and alert the user only
when something meaningful happens:
- new item (assignment / sheet / announcement)
- moved deadline
- upcoming due date (48h / 6h lead-time alerts, deduplicated via `notified_stages`)

Kept completely free of Windows-only GUI/audio imports so a headless server can reuse it.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

log = logging.getLogger(__name__)

ROUTINES_FILE = "routines.yaml"
WATCHING_FILE = "watching.json"
STATE_DIR = "routines/state"
MAX_ROUTINES = 30
SHORTEST_SECONDS = 15 * 60
DEFAULT_SECONDS = 2 * 3600

_UNITS = {"m": 60, "min": 60, "minute": 60, "h": 3600, "hour": 3600, "d": 86400, "day": 86400}
_CLOCK_RE = re.compile(r"^(daily|weekdays|every\s+day)\s+(\d{1,2}):(\d{2})$", re.I)
_INTERVAL_RE = re.compile(
    r"(?:every\s+)?(\d+(?:\.\d+)?)\s*(min(?:ute)?s?|m|h(?:ours?)?|d(?:ays?)?)\b", re.I
)
_DE_DATE_RE = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(?:(\d{2,4}))?(?:\s+(\d{1,2}):(\d{2}))?$")
_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[T\s](\d{1,2}):(\d{2})(?::(\d{2}))?)?$")


def local_tz():
    return datetime.now().astimezone().tzinfo


def parse_due_date(text: str, now: datetime | None = None) -> datetime | None:
    """Parse ISO-8601 or German DD.MM.[YYYY] [HH:MM] due dates into local tz datetime."""
    raw = str(text or "").strip()
    if not raw:
        return None
    ref = now or datetime.now().astimezone()
    tz = ref.tzinfo or local_tz()

    # 1. Standard ISO-8601 with optional timezone
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=tz)
        return dt.astimezone(tz)
    except ValueError:
        pass

    # 2. ISO date/time without seconds
    m = _ISO_DATE_RE.match(raw)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        hh = int(m.group(4)) if m.group(4) is not None else 23
        mm = int(m.group(5)) if m.group(5) is not None else 59
        ss = int(m.group(6)) if m.group(6) is not None else 0
        try:
            return datetime(y, mo, d, hh, mm, ss, tzinfo=tz)
        except ValueError:
            return None

    # 3. German DD.MM.[YYYY] [HH:MM]
    m = _DE_DATE_RE.match(raw)
    if m:
        d, mo = int(m.group(1)), int(m.group(2))
        y_raw = m.group(3)
        hh = int(m.group(4)) if m.group(4) is not None else 23
        mm = int(m.group(5)) if m.group(5) is not None else 59
        if y_raw:
            y = int(y_raw)
            if y < 100:
                y += 2000
        else:
            y = ref.year
        try:
            dt = datetime(y, mo, d, hh, mm, tzinfo=tz)
            if not y_raw and dt < ref - timedelta(days=7):
                dt = datetime(y + 1, mo, d, hh, mm, tzinfo=tz)
            return dt
        except ValueError:
            return None

    return None


def in_quiet_hours(now: datetime | None, quiet_hours: str) -> bool:
    """Return True if `now` falls inside `quiet_hours` (e.g. '23:00-07:30')."""
    spec = str(quiet_hours or "").strip()
    if not spec or "-" not in spec:
        return False
    parts = spec.split("-", 1)
    try:
        sh, sm = (int(x) for x in parts[0].strip().split(":", 1))
        eh, em = (int(x) for x in parts[1].strip().split(":", 1))
    except ValueError:
        return False
    ref = now or datetime.now().astimezone()
    cur = ref.hour * 60 + ref.minute
    start = sh * 60 + sm
    end = eh * 60 + em
    if start == end:
        return False
    if start < end:
        return start <= cur < end
    return cur >= start or cur < end


def compute_next_at(schedule: str, now_ts: float | None = None) -> float:
    """Compute next run epoch timestamp from an interval ('every 2h') or clock ('daily 08:00')."""
    ts = now_ts if now_ts is not None else time.time()
    spec = str(schedule or "").strip().lower()

    m = _CLOCK_RE.match(spec)
    if m:
        kind, hh, mm = m.group(1), int(m.group(2)), int(m.group(3))
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            ref = datetime.fromtimestamp(ts, tz=local_tz())
            target = ref.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if target <= ref:
                target += timedelta(days=1)
            if kind == "weekdays":
                while target.weekday() >= 5:
                    target += timedelta(days=1)
            return target.timestamp()

    if spec in ("hourly", "every hour"):
        return ts + 3600
    if spec in ("daily", "every day"):
        return ts + 86400

    m = _INTERVAL_RE.search(spec)
    if m:
        unit = m.group(2).lower().rstrip("s")
        unit = "min" if unit.startswith("min") else unit[0]
        secs = max(SHORTEST_SECONDS, int(float(m.group(1)) * _UNITS[unit]))
        return ts + secs

    return ts + DEFAULT_SECONDS


@dataclass
class TrackedItem:
    """A single tracked item (e.g., an assignment or deadline) remembered across runs."""

    id: str
    title: str
    course: str = ""
    due_at: str = ""  # ISO-8601 string or empty
    status: str = "open"  # open | submitted | closed
    url: str = ""
    first_seen: str = ""
    notified_stages: list[str] = field(default_factory=list)  # e.g. ["new", "48h", "6h"]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TrackedItem:
        return cls(
            id=str(data.get("id") or uuid.uuid4().hex[:8]),
            title=str(data.get("title") or "").strip(),
            course=str(data.get("course") or "").strip(),
            due_at=str(data.get("due_at") or "").strip(),
            status=str(data.get("status") or "open").strip(),
            url=str(data.get("url") or "").strip(),
            first_seen=str(data.get("first_seen") or "").strip(),
            notified_stages=list(data.get("notified_stages") or []),
        )


@dataclass
class RoutineState:
    """Persisted per-routine state in <app_dir>/routines/state/<id>.json."""

    known_items: list[TrackedItem] = field(default_factory=list)
    last_hash: str = ""
    last_run: float = 0.0
    last_ok: float = 0.0
    last_summary: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "known_items": [i.to_dict() for i in self.known_items],
            "last_hash": self.last_hash,
            "last_run": self.last_run,
            "last_ok": self.last_ok,
            "last_summary": self.last_summary,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RoutineState:
        return cls(
            known_items=[
                TrackedItem.from_dict(x)
                for x in (data.get("known_items") or [])
                if isinstance(x, dict)
            ],
            last_hash=str(data.get("last_hash") or ""),
            last_run=float(data.get("last_run") or 0.0),
            last_ok=float(data.get("last_ok") or 0.0),
            last_summary=str(data.get("last_summary") or ""),
        )


@dataclass
class Routine:
    """A persistent standing order stored in <app_dir>/routines.yaml."""

    id: str
    name: str
    what: str
    mode: str = "ongoing"  # once | ongoing | digest
    schedule: str = "every 2h"
    sources: list[str] = field(default_factory=list)  # e.g. ["browser:cms", "mail"]
    status: str = "active"  # active | paused | needs_login | error
    next_at: float = 0.0
    added: float = 0.0
    checks: int = 0
    last_run: float = 0.0
    last_ok: float = 0.0
    last_summary: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Routine:
        return cls(
            id=str(data.get("id") or uuid.uuid4().hex[:8]),
            name=str(data.get("name") or data.get("what") or "Routine").strip(),
            what=str(data.get("what") or "").strip(),
            mode=str(data.get("mode") or "ongoing").strip().lower(),
            schedule=str(data.get("schedule") or "every 2h").strip(),
            sources=list(data.get("sources") or []),
            status=str(data.get("status") or "active").strip().lower(),
            next_at=float(data.get("next_at") or 0.0),
            added=float(data.get("added") or 0.0),
            checks=int(data.get("checks") or 0),
            last_run=float(data.get("last_run") or 0.0),
            last_ok=float(data.get("last_ok") or 0.0),
            last_summary=str(data.get("last_summary") or ""),
        )


@dataclass
class RoutineAlert:
    """An alert emitted by a routine run."""

    routine_id: str
    routine_name: str
    kind: str  # new | moved | due_48h | due_6h | needs_login | match | digest
    title: str
    message: str
    urgency: str = "normal"  # normal | urgent
    site_url: str = ""
    item_id: str = ""


@dataclass
class RoutineCheckResult:
    """Result returned by a routine's check callback."""

    ok: bool = True
    needs_login: bool = False
    site_url: str = ""
    summary: str = ""
    items: list[TrackedItem] | None = None
    matched_once: bool = False
    content_hash: str = ""


def diff_tracked_items(
    known: list[TrackedItem],
    incoming: list[TrackedItem],
    routine: Routine,
    now: datetime | None = None,
) -> tuple[list[TrackedItem], list[RoutineAlert]]:
    """Compare incoming items against known state and produce deduplicated alerts."""
    ref = now or datetime.now().astimezone()
    by_id: dict[str, TrackedItem] = {item.id: item for item in known}
    alerts: list[RoutineAlert] = []
    updated: list[TrackedItem] = []

    for inc in incoming:
        prev = by_id.get(inc.id)
        if prev is None:
            inc.first_seen = inc.first_seen or ref.isoformat()
            if "new" not in inc.notified_stages:
                inc.notified_stages.append("new")
                prefix = f"[{inc.course}] " if inc.course else ""
                due_note = f" (due {inc.due_at})" if inc.due_at else ""
                alerts.append(
                    RoutineAlert(
                        routine_id=routine.id,
                        routine_name=routine.name,
                        kind="new",
                        title=f"New: {prefix}{inc.title}",
                        message=f"New item in {routine.name}: {prefix}{inc.title}{due_note}.",
                        urgency="normal",
                        site_url=inc.url,
                        item_id=inc.id,
                    )
                )
            cur = inc
        else:
            # Preserve notification history and first_seen
            cur = TrackedItem(
                id=prev.id,
                title=inc.title or prev.title,
                course=inc.course or prev.course,
                due_at=inc.due_at or prev.due_at,
                status=inc.status or prev.status,
                url=inc.url or prev.url,
                first_seen=prev.first_seen or ref.isoformat(),
                notified_stages=list(prev.notified_stages),
            )
            if inc.due_at and prev.due_at and inc.due_at != prev.due_at:
                prefix = f"[{cur.course}] " if cur.course else ""
                alerts.append(
                    RoutineAlert(
                        routine_id=routine.id,
                        routine_name=routine.name,
                        kind="moved",
                        title=f"Deadline moved: {prefix}{cur.title}",
                        message=(
                            f"Deadline moved for {prefix}{cur.title}: {prev.due_at} → {inc.due_at}."
                        ),
                        urgency="urgent" if _is_within_hours(inc.due_at, ref, 24) else "normal",
                        site_url=cur.url,
                        item_id=cur.id,
                    )
                )
                # Allow lead-time alerts to re-evaluate for the new deadline
                cur.notified_stages = [s for s in cur.notified_stages if s not in ("48h", "6h")]

        # Lead-time alerts (48h and 6h before due) for open items
        if cur.status == "open" and cur.due_at:
            due_dt = parse_due_date(cur.due_at, now=ref)
            if due_dt is not None:
                hours_left = (due_dt - ref).total_seconds() / 3600.0
                prefix = f"[{cur.course}] " if cur.course else ""
                if 0 < hours_left <= 6.0 and "6h" not in cur.notified_stages:
                    cur.notified_stages.append("6h")
                    alerts.append(
                        RoutineAlert(
                            routine_id=routine.id,
                            routine_name=routine.name,
                            kind="due_6h",
                            title=f"Due soon: {prefix}{cur.title}",
                            message=(
                                f"{prefix}{cur.title} is due in "
                                f"{max(1, int(round(hours_left)))}h."
                            ),
                            urgency="urgent" if hours_left <= 3.0 else "normal",
                            site_url=cur.url,
                            item_id=cur.id,
                        )
                    )
                elif 6.0 < hours_left <= 48.0 and "48h" not in cur.notified_stages:
                    cur.notified_stages.append("48h")
                    alerts.append(
                        RoutineAlert(
                            routine_id=routine.id,
                            routine_name=routine.name,
                            kind="due_48h",
                            title=f"Upcoming: {prefix}{cur.title}",
                            message=(
                                f"{prefix}{cur.title} is due in "
                                f"{int(round(hours_left))}h ({cur.due_at})."
                            ),
                            urgency="normal",
                            site_url=cur.url,
                            item_id=cur.id,
                        )
                    )

        updated.append(cur)

    return updated, alerts


def _is_within_hours(due_str: str, ref: datetime, hours: float) -> bool:
    dt = parse_due_date(due_str, now=ref)
    if dt is None:
        return False
    delta = (dt - ref).total_seconds() / 3600.0
    return 0 <= delta <= hours


class RoutinesStore:
    """Manages `<app_dir>/routines.yaml` and per-routine state JSON files."""

    def __init__(self, app_dir: Path, now: Callable[[], float] = time.time) -> None:
        self.app_dir = Path(app_dir)
        self.routines_path = self.app_dir / ROUTINES_FILE
        self.state_dir = self.app_dir / STATE_DIR
        self._now = now
        self._lock = threading.RLock()
        self._routines: list[Routine] = []
        self._load_and_migrate()

    def _load_and_migrate(self) -> None:
        with self._lock:
            if self.routines_path.exists():
                try:
                    raw = yaml.safe_load(self.routines_path.read_text("utf-8")) or {}
                    items = raw.get("routines", []) if isinstance(raw, dict) else []
                    self._routines = [Routine.from_dict(x) for x in items if isinstance(x, dict)]
                except Exception:
                    log.warning("Couldn't read %s; starting empty", self.routines_path)
                    self._routines = []
            else:
                self._routines = []
                self._migrate_watching_json()

    def _migrate_watching_json(self) -> None:
        """Import legacy `<app_dir>/watching.json` entries as `mode: once` routines."""
        legacy = self.app_dir / WATCHING_FILE
        if not legacy.exists():
            return
        try:
            data = json.loads(legacy.read_text("utf-8"))
            if not isinstance(data, list) or not data:
                return
            for entry in data:
                if not isinstance(entry, dict):
                    continue
                every = int(entry.get("every") or 3600)
                sched = (
                    f"every {max(15, every // 60)}m" if every < 3600 else f"every {every // 3600}h"
                )
                self._routines.append(
                    Routine(
                        id=str(entry.get("id") or uuid.uuid4().hex[:8]),
                        name=str(entry.get("what") or "Watch")[:48],
                        what=str(entry.get("what") or ""),
                        mode="once",
                        schedule=sched,
                        sources=[],
                        status="active",
                        next_at=float(entry.get("next_at") or self._now()),
                        added=float(entry.get("added") or self._now()),
                        checks=int(entry.get("checks") or 0),
                        last_summary=str(entry.get("last") or ""),
                    )
                )
            self._save()
        except Exception:
            log.debug("Couldn't migrate watching.json", exc_info=True)

    def _save(self) -> None:
        self.routines_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"routines": [r.to_dict() for r in self._routines[:MAX_ROUTINES]]}
        self.routines_path.write_text(yaml.safe_dump(payload, sort_keys=False), "utf-8")

    def list_routines(self) -> list[Routine]:
        with self._lock:
            return list(self._routines)

    def get(self, routine_id: str) -> Routine | None:
        with self._lock:
            for r in self._routines:
                if r.id == routine_id:
                    return r
            return None

    def find(self, query: str) -> Routine | None:
        q = query.strip().lower()
        if not q:
            return None
        with self._lock:
            for r in self._routines:
                if r.id.lower() == q or r.name.lower() == q:
                    return r
            for r in self._routines:
                if q in r.name.lower() or q in r.what.lower():
                    return r
            return None

    def add(
        self,
        what: str,
        schedule: str = "every 2h",
        mode: str = "ongoing",
        sources: list[str] | None = None,
        name: str = "",
    ) -> Routine:
        with self._lock:
            ts = self._now()
            routine = Routine(
                id=uuid.uuid4().hex[:8],
                name=(name or what).strip()[:64],
                what=what.strip(),
                mode=mode if mode in ("once", "ongoing", "digest") else "ongoing",
                schedule=schedule.strip() or "every 2h",
                sources=list(sources or []),
                status="active",
                next_at=compute_next_at(schedule, ts),
                added=ts,
            )
            self._routines.append(routine)
            self._save()
            return routine

    def set_status(self, routine_id: str, status: str) -> Routine | None:
        with self._lock:
            r = self.get(routine_id)
            if r is None:
                return None
            r.status = status
            if status == "active" and r.next_at <= self._now():
                r.next_at = compute_next_at(r.schedule, self._now())
            self._save()
            return r

    def delete(self, routine_id: str) -> bool:
        with self._lock:
            before = len(self._routines)
            self._routines = [r for r in self._routines if r.id != routine_id]
            if len(self._routines) != before:
                self._save()
                state_file = self.state_dir / f"{routine_id}.json"
                if state_file.exists():
                    state_file.unlink(missing_ok=True)
                return True
            return False

    def load_state(self, routine_id: str) -> RoutineState:
        path = self.state_dir / f"{routine_id}.json"
        if not path.exists():
            return RoutineState()
        try:
            return RoutineState.from_dict(json.loads(path.read_text("utf-8")))
        except Exception:
            return RoutineState()

    def save_state(self, routine_id: str, state: RoutineState) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        path = self.state_dir / f"{routine_id}.json"
        path.write_text(json.dumps(state.to_dict(), indent=2), "utf-8")

    def due_routines(self, now_ts: float | None = None) -> list[Routine]:
        ts = now_ts if now_ts is not None else self._now()
        with self._lock:
            return [r for r in self._routines if r.status == "active" and r.next_at <= ts]

    def run_routine(
        self,
        routine_id: str,
        check_fn: Callable[[Routine, RoutineState], RoutineCheckResult],
        now: datetime | None = None,
    ) -> list[RoutineAlert]:
        """Execute a single routine, update its state, and return any generated alerts."""
        ref = now or datetime.now().astimezone()
        ts = ref.timestamp()
        with self._lock:
            routine = self.get(routine_id)
            if routine is None:
                return []

        state = self.load_state(routine.id)
        try:
            res = check_fn(routine, state)
        except Exception as e:
            log.warning("Routine %s check failed: %s", routine.id, e)
            with self._lock:
                routine.status = "error"
                routine.last_run = ts
                routine.last_summary = f"Error: {e}"
                routine.next_at = compute_next_at(routine.schedule, ts)
                self._save()
            return []

        alerts: list[RoutineAlert] = []
        with self._lock:
            routine.checks += 1
            routine.last_run = ts
            if res.needs_login:
                routine.status = "needs_login"
                routine.last_summary = "Needs sign-in"
                self._save()
                return [
                    RoutineAlert(
                        routine_id=routine.id,
                        routine_name=routine.name,
                        kind="needs_login",
                        title=f"Sign in required: {routine.name}",
                        message=(
                            f"{routine.name} was paused because the site needs sign-in again."
                        ),
                        urgency="urgent",
                        site_url=res.site_url,
                    )
                ]

            if res.ok:
                routine.last_ok = ts
            if res.summary:
                routine.last_summary = res.summary
                state.last_summary = res.summary
            if res.content_hash:
                state.last_hash = res.content_hash
            state.last_run = ts
            if res.ok:
                state.last_ok = ts

            if res.items is not None:
                updated_items, item_alerts = diff_tracked_items(
                    state.known_items, res.items, routine, now=ref
                )
                state.known_items = updated_items
                alerts.extend(item_alerts)

            if routine.mode == "once" and res.matched_once:
                alerts.append(
                    RoutineAlert(
                        routine_id=routine.id,
                        routine_name=routine.name,
                        kind="match",
                        title=routine.name,
                        message=res.summary or f"{routine.name} matched.",
                        urgency="normal",
                    )
                )
                routine.status = "paused"
            else:
                routine.next_at = compute_next_at(routine.schedule, ts)

            self.save_state(routine.id, state)
            self._save()

        return alerts

    def run_due(
        self,
        check_fn: Callable[[Routine, RoutineState], RoutineCheckResult],
        notify_fn: Callable[[RoutineAlert], None],
        now: datetime | None = None,
        slept: bool = False,
        quiet_hours: str = "",
    ) -> list[RoutineAlert]:
        """Run all due routines, respecting quiet hours and consolidating sleep catch-up."""
        ref = now or datetime.now().astimezone()
        due = self.due_routines(ref.timestamp())
        all_alerts: list[RoutineAlert] = []
        for r in due:
            all_alerts.extend(self.run_routine(r.id, check_fn, now=ref))

        if not all_alerts:
            return []

        quiet = in_quiet_hours(ref, quiet_hours)
        deliverable = [a for a in all_alerts if a.urgency == "urgent" or not quiet]
        if not deliverable:
            return all_alerts

        if slept and len(deliverable) > 1:
            lines = [f"- {a.message}" for a in deliverable]
            digest = RoutineAlert(
                routine_id="digest",
                routine_name="Catch-up digest",
                kind="digest",
                title=f"{len(deliverable)} updates while your laptop was asleep",
                message="\n".join(lines),
                urgency="urgent" if any(a.urgency == "urgent" for a in deliverable) else "normal",
            )
            notify_fn(digest)
        else:
            for a in deliverable:
                notify_fn(a)
        return all_alerts

    def all_upcoming_deadlines(
        self, now: datetime | None = None, days: int = 14
    ) -> list[dict[str, Any]]:
        """Return sorted upcoming open items across all routines for instant recall & UI."""
        ref = now or datetime.now().astimezone()
        cutoff = ref + timedelta(days=days)
        rows: list[tuple[datetime, dict[str, Any]]] = []
        for r in self.list_routines():
            state = self.load_state(r.id)
            for item in state.known_items:
                if item.status != "open" or not item.due_at:
                    continue
                dt = parse_due_date(item.due_at, now=ref)
                if dt is None or dt < ref - timedelta(hours=2) or dt > cutoff:
                    continue
                rows.append(
                    (
                        dt,
                        {
                            "routine_id": r.id,
                            "routine_name": r.name,
                            "id": item.id,
                            "course": item.course,
                            "title": item.title,
                            "due_at": dt.isoformat(),
                            "hours_left": round((dt - ref).total_seconds() / 3600.0, 1),
                            "url": item.url,
                        },
                    )
                )
        rows.sort(key=lambda pair: pair[0])
        return [row for _, row in rows]
