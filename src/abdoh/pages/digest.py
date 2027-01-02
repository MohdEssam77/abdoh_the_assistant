"""What's on a page in a few words and numbers: for its card, for Home, and for the AI."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from abdoh.pages.model import DATED

PEEK, PEEK_TALL = 5, 13  # lines on a card, and on one that's tall
AHEAD_DAYS = 14


def _day(value) -> date | None:
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def share(item: dict) -> float | None:
    """How far a goal is, 0 to 1 (None without a target); also one that goes down (90 to 80)."""
    target, now = item.get("target"), item.get("now") or 0
    if target is None:
        return None
    start = item.get("start")
    start = 0 if start is None else start
    if target == start:
        return 1.0 if now >= target else 0.0
    return max(0.0, min(1.0, (now - start) / (target - start)))


def pace(item: dict, today: date) -> float | None:
    """How far it should be by now, 0 to 1, when it has a day to be done by."""
    by, since = _day(item.get("by")), _day(item.get("since"))
    if by is None or since is None or by <= since or item.get("target") is None:
        return None
    return max(0.0, min(1.0, (today - since).days / (by - since).days))


def streak(item: dict, today: date) -> int:
    """Days in a row, up to today (today itself may still come)."""
    days = set(item.get("days", ()))
    on = today if today.isoformat() in days else today - timedelta(days=1)
    count = 0
    while on.isoformat() in days:
        count += 1
        on -= timedelta(days=1)
    return count


def last_column(block: dict) -> str:
    """The column of a board where things are done ("" with only one)."""
    columns = block.get("columns", ()) if block["type"] == "board" else ()
    return columns[-1]["id"] if len(columns) > 1 else ""


def dated(page: dict) -> list[dict]:
    """Everything on the page that has a day and isn't done: {day, text, block, item}."""
    found = []
    for block in page["blocks"]:
        field = DATED.get(block["type"])
        if not field:
            continue
        last = last_column(block)
        for item in block["items"]:
            on = item.get(field)
            over = item.get("done") or (last and item.get("column") == last)
            if on and not over and share(item) != 1.0:
                found.append({"day": on, "text": item.get("text") or "", "block": block["id"],
                              "item": item["id"], "kind": block["type"]})  # fmt: skip
    return sorted(found, key=lambda f: f["day"])


def coming(pages: list[dict], today: date, days: int = AHEAD_DAYS) -> list[tuple[date, str]]:
    """What the pages Abdoh may read have ahead, for its "what's ahead" line: (day, words)."""
    found = []
    for page in pages:
        if page.get("private") or page.get("put_away"):
            continue
        for one in dated(page):
            on = _day(one["day"])
            if on and today <= on <= today + timedelta(days=days) and one["text"]:
                at = f"{one['day'][11:]} " if len(one["day"]) > 10 else ""
                found.append((on, f"{at}{one['text']} (on their page {page['title']})"))
    return found


def agenda(pages: list[dict], today: date, days: int = 14, most: int = 60) -> list[dict]:
    """What's late, due today and due soon on every page that isn't put away, for you (also on
    the private ones): {page, title, icon, colour, block, item, kind, text, day}."""
    found = []
    for page in pages:
        if page.get("put_away"):
            continue
        looks = {name: page.get(name, "") for name in ("title", "icon", "colour")}
        for one in dated(page):
            on = _day(one["day"])
            over = on and on < today and one["kind"] in ("countdown", "calendar")  # it was then
            if on and not over and on <= today + timedelta(days=days) and one["text"]:
                found.append({"page": page["id"], **looks, **one})
    return sorted(found, key=lambda f: f["day"])[:most]


def ringing(pages: list[dict], since: datetime, now: datetime) -> list[dict]:
    """What has a time that came since then: Abdoh tells you. {page, title, text}."""
    found = []
    for page in pages:
        if page.get("put_away"):
            continue
        for one in dated(page):
            if len(one["day"]) < 16 or not one["text"] or one["kind"] == "goals":
                continue
            if since < datetime.fromisoformat(one["day"]) <= now:
                found.append({"page": page["id"], "title": page["title"], "text": one["text"]})
    return found


def card(page: dict, today: date) -> dict:
    """What the card shows: the page's looks, its numbers, and its next few lines (the same
    things as on the page, so they can be ticked right there)."""
    soon, late, left, done = 0, 0, 0, 0
    shares: list[float] = []
    peek: list[tuple[int, dict]] = []  # (how much it matters, line)
    order = 0

    def line(matters: int, **what) -> None:
        nonlocal order
        order += 1
        peek.append((matters * 10_000 + order, what))

    for block in page["blocks"]:
        kind, where = block["type"], {"kind": block["type"], "block": block["id"]}
        for item in block.get("items", ()):
            text, at = item.get("text") or "", {**where, "item": item["id"]}
            if kind == "list" and not block.get("style"):
                if item.get("done"):
                    done += 1
                    line(8, **at, text=text, done=True)
                    continue
                left += 1
                due = _day(item.get("due"))
                late += bool(due and due < today)
                soon += due == today
                matters = 0 if due and due <= today else 1 if item.get("prio") == "high" else 2
                line(matters, **at, text=text, due=item.get("due"))
            elif kind == "list":
                line(5, **at, text=text, plain=True)
            elif kind == "goals":
                far = share(item)
                if far is not None:
                    shares.append(far)
                line(2, **at, text=text, now=item.get("now") or 0, target=item.get("target"),
                     unit=item.get("unit"), share=far)  # fmt: skip
            elif kind == "habits":
                days = set(item.get("days", ()))
                week = [(today - timedelta(days=n)).isoformat() in days for n in range(6, -1, -1)]
                line(1, **at, text=f"{item.get('icon', '')} {text}".strip(), week=week,
                     streak=streak(item, today))  # fmt: skip
            elif kind == "numbers":
                line(3, **at, text=text, value=item.get("value") or 0, unit=item.get("unit"))
            elif kind == "countdown" and (on := _day(item.get("day"))) and on >= today:
                line(1, **at, text=f"{item.get('icon', '')} {text}".strip(), left=(on - today).days)
            elif kind == "calendar" and (on := _day(item.get("day"))) and on >= today:
                line(3, **at, text=text, due=item.get("day"))
            elif kind == "board":
                last = item.get("column") == last_column(block)
                done += last
                left += not last
                if not last:
                    line(3, **at, text=text, plain=True)
            elif kind in ("links", "journal") and text:
                line(6, **at, text=text.splitlines()[0][:140], plain=True)
        if kind in ("text", "callout", "live") and block.get("text"):
            words = next((x for x in block["text"].splitlines() if x.strip()), "")
            line(7, **where, text=words[:200], words=True)
        elif kind == "table":
            line(6, **where, text=block.get("title") or "Table", rows=len(block["items"]))
        elif kind == "app":
            line(6, **where, text=block.get("title") or "App", words=True)
        elif kind == "picture" and block.get("file"):
            line(9, **where, text=block.get("title") or "Picture", plain=True)
    ring = None
    if shares:
        ring = sum(shares) / len(shares)
    elif left + done:
        ring = done / (left + done)
    looks = ("title", "about", "icon", "colour", "cover", "picture", "tags", "pinned", "private",
             "size", "put_away")  # fmt: skip
    most = PEEK_TALL if page.get("size") in ("tall", "big") else PEEK
    return {
        "id": page["id"], "rev": page["rev"], "updated": page["updated"], "by": page["by"],
        **{k: page[k] for k in looks if page.get(k)},
        "left": left, "done": done, "late": late, "today": soon, "ring": ring,
        "parts": len(page["blocks"]),
        "peek": [what for _, what in sorted(peek, key=lambda p: p[0])[:most]],
    }  # fmt: skip


def words(page: dict, today: date) -> str:
    """How a page stands, in a few words for the AI: "4 to do (1 late), 12 done"."""
    said = card(page, today)
    parts = []
    if said["left"] or said["done"]:
        extra = [f"{said['late']} late"] if said["late"] else []
        extra += [f"{said['today']} today"] if said["today"] else []
        parts.append(f"{said['left']} open" + (f" ({', '.join(extra)})" if extra else "")
                     + (f", {said['done']} done" if said["done"] else ""))  # fmt: skip
    return "; ".join(parts)
