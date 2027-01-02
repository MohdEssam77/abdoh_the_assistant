"""web/pagebook.js: what the window works out by itself about your pages is what Abdoh works out
(abdoh/pages): every step, how far a goal is, a streak, a card. ABDOH_EPIC_29.md."""

# ruff: noqa: E501
import copy
import json
import random
import shutil
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from abdoh.pages import digest, markup, model, starters

SRC = Path(__file__).parents[1] / "src" / "abdoh" / "ui" / "web" / "pagebook.js"
TODAY = date.today()

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")


def run(script: str, given=None):
    code = f"""const B = require({json.dumps(str(SRC))});
const given = JSON.parse(require("fs").readFileSync(0, "utf8"));
const out = (() => {{ {script} }})();
console.log(JSON.stringify(out));"""
    done = subprocess.run(["node", "-e", code], input=json.dumps(given), capture_output=True,
                          text=True, encoding="utf-8", timeout=60)  # fmt: skip
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def page_of(text: str) -> dict:
    page = model.clean_page(markup.page_from(text, "A page"))
    model.born(page, TODAY)
    return page


def day(off: int) -> str:
    return (TODAY + timedelta(days=off)).isoformat()


WHOLE = f"""
```list First
- [ ] One !high @{day(-1)}
  - [ ] Two
- [x] Three
```
```list Second {{half}}
- [ ] Four @{day(3)} 10:00 (every week)
```
```goals Goals
Read | 3 / 12 books | by {day(90)}
Less sugar | 20 / 5 g | by {day(10)}
```
```habits Habits
Walk | 5 a week
Draw | 7 a week
```
```table Costs
columns: text; number sum €; choice A/B; check
| What | Cost | Kind | Paid |
|---|---|---|---|
| Rent | 900 | A | x |
| Food | 120,5 | B | |
```
```board Work
# To do
- Alpha | with a note
- Beta
# Doing
# Done
- Gamma
```
```numbers
Glasses | 3 | step 1
Money | 50 € | step 10
```
```countdown
Trip | {day(12)}
```
"""


def steps(page: dict, rng: random.Random, many: int) -> list[dict]:
    """Steps as the window sends them, each fitting the page as it is then."""
    page, found, count = copy.deepcopy(page), [], 0
    while len(found) < many:
        count += 1
        b = rng.choice(page["blocks"])
        items = b.get("items") or []
        i = rng.choice(items) if items else None
        kind, new = b["type"], f"i{count:010x}"
        before = rng.choice([None, "igone000000", *[x["id"] for x in items]])
        op = {"block": b["id"], "item": i and i["id"]}
        does = rng.choice(["page", "move", "set", "add", "edit", "edit", "edit", "step", "mark",
                           "place", "place", "column", "remove"])  # fmt: skip
        if does == "page":
            op = {
                "op": "page",
                "set": {rng.choice(["title", "about", "colour"]): rng.choice(["", "blue"])},
            }
        elif does == "move":
            op = {
                "op": "move",
                "block": b["id"],
                "before": rng.choice([None, *[x["id"] for x in page["blocks"]]]),
            }
        elif does == "set":
            op = {
                "op": "set",
                "block": b["id"],
                "set": rng.choice(
                    [
                        {"title": "Näme"},
                        {"title": ""},
                        {"folded": True},
                        {"folded": False},
                        {"colour": "red", "width": "half"},
                    ]
                ),
            }
        elif does == "add":
            more = {"table": {"cells": {}}, "board": {"text": "new"}}.get(
                kind, {"text": rng.choice(["new", ""])}
            )
            op = {
                "op": "item.add",
                "block": b["id"],
                "item": {"id": new, **more},
                rng.choice(["before", "after"]): before,
            }
        elif i is None:
            continue
        elif does == "edit":
            sets = {"list": [{"done": True}, {"done": False}, {"text": "Ünï 日本"}, {"due": day(2)}, {"due": ""}, {"prio": "low"}, {"indent": 2}, {"indent": 0}],
                    "goals": [{"now": "1.250,5"}, {"now": 0}, {"target": 40}, {"by": None}, {"note": "why"}], "habits": [{"text": "Run"}, {"goal": 3}],
                    "board": [{"text": "Delta"}, {"colour": "pink"}, {"due": day(1)}], "numbers": [{"value": "12"}, {"step": 5}, {"unit": "kg"}], "countdown": [{"day": day(4)}, {"icon": "🎂"}]}  # fmt: skip
            if kind == "table":
                c = rng.choice(b["columns"])
                value = {
                    "number": rng.choice([7, 1.5, None]),
                    "check": rng.choice([True, False]),
                    "choice": rng.choice(["A", "B", None]),
                }.get(c.get("kind"), rng.choice(["word", ""]))
                sets["table"] = [{"cells": {c["id"]: value}}]
            op = {"op": "item.set", **op, "set": rng.choice(sets[kind])}
        elif does == "step" and kind in ("goals", "numbers"):
            op = {"op": "item.step", **op, "by": rng.choice([1, -1, 0.1, 10])}
        elif does == "mark" and kind == "habits":
            op = {
                "op": "mark",
                **op,
                "day": day(-rng.randrange(6)),
                "on": rng.choice([True, True, False]),
            }
        elif does == "place":
            op = {"op": "item.move", **op, "before": before}
            if kind == "board":
                op["column"] = rng.choice(b["columns"])["id"]
            elif kind == "list" and rng.random() < 0.5:
                to = rng.choice([x for x in page["blocks"] if x["type"] == "list"])
                op.update(to=to["id"], before=rng.choice([None, *[x["id"] for x in to["items"]]]))
        elif does == "column" and "columns" in b:
            c = rng.choice(b["columns"])["id"]
            op = rng.choice(
                [
                    {
                        "op": "column.move",
                        "block": b["id"],
                        "column": c,
                        "before": rng.choice([None, *[x["id"] for x in b["columns"]]]),
                    },
                    {
                        "op": "column.set",
                        "block": b["id"],
                        "column": c,
                        "set": {"name": rng.choice(["New", ""])},
                    },
                    {
                        "op": "column.add",
                        "block": b["id"],
                        "column": {"id": f"c{count:010x}", "name": "More"},
                    },
                ]
            )
            if op["op"] == "column.add" and len(b["columns"]) > 6:
                continue
        elif does == "remove" and len(items) > 1:
            op = {
                "op": rng.choice(["item.remove", "clear"]) if kind == "list" else "item.remove",
                **op,
            }
        else:
            continue
        model.apply(page, op)
        found.append(op)
    return found  # fmt: skip


def alike(page: dict) -> dict:
    """Without what only Abdoh writes (when something was done)."""
    page = json.loads(json.dumps(page))
    for b in page["blocks"]:
        for i in b.get("items", ()):
            i.pop("done_at", None)
    return json.loads(json.dumps(page), parse_int=float)


@pytest.mark.parametrize("seed", range(12))
def test_every_step_does_the_same_in_the_window(seed):
    page = page_of(WHOLE)
    ops = steps(page, random.Random(seed), 400)
    seen = run(
        """const page = given.page; return given.ops.map((op) => {
             const ok = B.apply(page, op); return [ok, JSON.stringify(page)]; });""",
        {"page": page, "ops": ops},
    )
    for op, (ok, drawn) in zip(ops, seen, strict=True):
        model.apply(page, op)
        assert ok, op
        assert alike(json.loads(drawn)) == alike(page), op


def test_how_far_and_streaks_are_the_same():
    goals = [{"now": n, "target": t, "start": s, "since": day(-20), "by": day(by)}
             for n in (0, 3, 50) for t in (None, 0, 10, 50) for s in (None, 0, 50) for by in (-3, 0, 30)]  # fmt: skip
    goals = [{k: v for k, v in g.items() if v is not None} for g in goals]
    rng = random.Random(3)
    habits = [{"days": sorted({day(-rng.randrange(40)) for _ in range(rng.randrange(40))})} for _ in range(30)]  # fmt: skip
    got = run("""return { share: given.goals.map(B.share), pace: given.goals.map((g) => B.pace(g)),
        streak: given.habits.map((h) => B.streak(h)) };""", {"goals": goals, "habits": habits})  # fmt: skip
    assert got["share"] == [pytest.approx(digest.share(g)) for g in goals]
    assert got["pace"] == [pytest.approx(digest.pace(g, TODAY)) for g in goals]
    assert got["streak"] == [digest.streak(h, TODAY) for h in habits]


def test_numbers_are_read_the_same():
    said = ["1,250 €", "12,5", "1.250,50", "1,250.5", "0,250", "-3", "−4,5", "3 of 5", "", "no",
            "1'000", "1.000.000", "12.", "٣", "٣٫٥ كم", "١٬٢٥٠", "5 000"]  # fmt: skip
    assert run("return given.map(B.number);", said) == [model.number(s) for s in said]


def test_every_part_gives_numbers_or_says_why_not():
    page = page_of(WHOLE)
    kinds = [b.get("title") or b["type"] for b in page["blocks"]]
    got = run("""return given.titles.map((from) =>
        B.chart(given.page, { type: "chart", from }));""", {"page": page, "titles": kinds})  # fmt: skip
    for title, chart in zip(kinds, got, strict=True):
        assert chart.get("error") or len(chart["series"][0]["values"]) == len(chart["labels"]), (
            title
        )
    assert got[4]["labels"] == ["Rent", "Food"] and got[4]["series"][0]["values"] == [900, 120.5]


def test_words_typed_into_a_list():
    got = run("""const read = (s) => ({ "tomorrow": new Date(2027, 0, 3), "tomorrow 9": new Date(2027, 0, 3, 9) }[s]);
        return given.map((t) => B.typed(t, read));""", [
        "Call Sam !high @tomorrow 9 every week", "mail me@tomorrow", "every day is good",
        "@tomorrow", "Water (every day)", "!low", "ring @nobody"])  # fmt: skip
    assert got == [
        {"text": "Call Sam", "prio": "high", "repeat": "weekly", "due": "2027-01-03T09:00"},
        {"text": "mail me@tomorrow"},
        {"text": "is good", "repeat": "daily"},
        {"text": "@tomorrow"},
        {"text": "Water", "repeat": "daily"},
        {"text": "!low"},
        {"text": "ring @nobody"},
    ]


def test_every_ready_made_page_works_in_the_window():
    now = datetime.now().date()
    for one in starters.choices(now):
        page = model.clean_page(starters.page(one["id"], now))
        card = run("return [B.card(given), B.dated(given), given.blocks.map((b) => "
                   "b.type === 'chart' ? B.chart(given, b) : 0)];", page)  # fmt: skip
        assert card[0]["parts"] == len(page["blocks"])
        assert all(not c or "error" not in c for c in card[2]), one["id"]
