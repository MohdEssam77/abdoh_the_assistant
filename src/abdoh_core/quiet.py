"""Quiet hours: is it quiet now? For both apps (ABDOH_EPIC_27.md, stories 356 and 368).

A time range is "HH:MM-HH:MM", also over midnight ("23:00-07:30") or in the day.
"""

from __future__ import annotations

from datetime import datetime

USUAL = "23:00-07:30"


def _minutes(hhmm: str) -> int | None:
    try:
        h, m = (int(x) for x in hhmm.strip().split(":", 1))
    except ValueError:
        return None
    return h * 60 + m if 0 <= h <= 23 and 0 <= m <= 59 else None


def _range(spec: str) -> tuple[int, int] | None:
    parts = str(spec or "").replace("\N{EN DASH}", "-").split("-", 1)
    found = [_minutes(p) for p in parts]
    return (found[0], found[1]) if len(found) == 2 and None not in found else None


def quiet_range(spec: str) -> str:
    """The range as it's kept: "9:00 - 17:30" is "09:00-17:30". Raises ValueError, with words
    for people."""
    found = _range(spec)
    if found is None:
        raise ValueError("must look like 23:00-07:30.")
    if found[0] == found[1]:
        raise ValueError("must start and end at two different times.")
    return "-".join(f"{m // 60:02d}:{m % 60:02d}" for m in found)


def valid_quiet_hours(spec: str) -> bool:
    """ "" (none) or "HH:MM-HH:MM"."""
    return not str(spec or "").strip() or _range(spec) is not None


def in_quiet_hours(now: datetime | None, quiet_hours: str) -> bool:
    """`now` is inside `quiet_hours` ("23:00-07:30" wraps past midnight)."""
    found = _range(quiet_hours)
    if found is None:
        return False
    start, end = found
    ref = now or datetime.now().astimezone()
    cur = ref.hour * 60 + ref.minute
    return start <= cur < end if start <= end else (cur >= start or cur < end)
