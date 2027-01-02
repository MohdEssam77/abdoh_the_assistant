"""Ready-made pages: one click, no AI, filled in your way. Written as the AI writes pages
(markup.py); {today}, {year} and {+7} (in seven days) become dates."""

from __future__ import annotations

import re
from datetime import date, timedelta

from abdoh.pages import markup

STARTERS: list[tuple[str, str, str, str]] = [
    ("todo", "To-do", "What's next, and what comes again", """
icon: ✅
colour: green
cover: glow
about: What I have to do. Put tasks I mention here, and remind me of what's late.
```list Today
- [ ] Write down what has to be done today @{today}
```
```list This week {half}
- [ ] Plan the week (every week)
```
```list Some day {half}
- [ ] Something for when there's time
```"""),
    ("year", "Goals for {year}", "Where you want to be, and if you're on track", """
icon: 🎯
colour: violet
cover: peaks
about: What I want to reach in {year}. Count a goal up when I tell you about progress.
```goals This year {rings}
📚 Read 24 books | 0 / 24 books | by {year}-12-31
🏃 Run 500 km | 0 / 500 km | by {year}-12-31
💶 Save for a trip | 0 / 2000 € | by {year}-08-01
```
```habits What gets me there
📖 Read 20 minutes | 7 a week
🏃 Move | 4 a week
```
```journal How it's going
## {today}
The first step: choose goals that matter to me.
```"""),
    ("goals", "My goals", "Big ones, small steps", """
icon: 🏔️
colour: blue
cover: peaks
about: My goals and the next steps for each.
```goals Goals
Learn something new | 0 / 100 % | by {+90}
```
```board Next steps
# Next
- The first small step
# Doing
# Done
```"""),
    ("habits", "Habits", "A tick a day, and your streaks", """
icon: 🔥
colour: orange
cover: rings
about: Habits I want to keep. Tick one when I say I did it.
```habits Every day
💧 Drink enough water | 7 a week
🧘 Ten quiet minutes | 5 a week
📖 Read | 7 a week
```
```habits The long view {view year}
🚶 A walk | 5 a week
```"""),
    ("week", "My week", "A board and a calendar side by side", """
icon: 🗓️
colour: teal
cover: grid
about: How my week is planned.
width: wide
```board Week
# Monday
# Tuesday
# Wednesday
# Thursday
# Friday
# Weekend
```
```calendar {half}
```
```list Don't forget {half}
- [ ] Water the plants (every week)
```"""),
    ("budget", "Budget", "What comes in, what goes out, in a chart", """
icon: 💶
colour: green
cover: waves
about: My monthly budget. Add what I tell you I spent.
```numbers
Income | 0 € | step 50
To save | 0 € | step 50
```
```table Spending
columns: text; number sum €; choice Home/Food/Fun/Travel/Other; date
| What | Amount | Kind | When |
|---|---|---|---|
| Groceries | 45 | Food | {today} |
| Cinema | 12 | Fun | {today} |
```
```chart Where it goes {half}
{"type": "pie", "from": "Spending", "label": "Kind", "values": ["Amount"]}
```
```callout 💡 {half}
Tell Abdoh “I spent 12 euros on lunch” and it's in the table.
```"""),
    ("trip", "A trip", "Countdown, plan, packing and costs", """
icon: ✈️
colour: blue
cover: waves
about: A trip I'm planning.
```countdown
✈️ We leave | {+30}
```
```calendar The plan {half}
{+30} | We leave
```
```list To pack {half}
- [ ] Passport !high
- [ ] Charger
- [ ] Something to read
```
```table Costs
columns: text; number sum €; check
| What | Cost | Paid |
|---|---|---|
| Tickets | | |
| Place to stay | | |
```
```links Good to have
```"""),
    ("project", "A project", "A board, dates and notes", """
icon: 🚀
colour: violet
cover: dots
about: A project I'm working on.
```board Work
# To do
- The first thing | what it's for
# Doing
# Done
```
```list Decisions to make {half}
- [ ] What does done look like?
```
```countdown {half}
🏁 Ready by | {+60}
```
## Notes
What it's about, in a sentence or two."""),
    ("study", "Studying", "Exams, topics and a focus timer", """
icon: 🎓
colour: yellow
cover: grid
about: What I'm studying and when my exams are.
```countdown {half}
📝 The next exam | {+21}
```
```app Focus {half, height 210}
{FOCUS}
```
```goals Topics {rings}
Topic one | 0 / 100 %
Topic two | 0 / 100 %
```
```list To go over
- [ ] Read my notes of this week (every week)
```"""),
    ("journal", "Journal", "A few lines a day", """
icon: 📔
colour: pink
cover: glow
font: serif
about: My journal. Add an entry only when I ask for it.
```journal
## {today} 🙂
How was today?
```"""),
    ("lists", "Books and films", "What to read and watch, with your stars", """
icon: 🍿
colour: red
cover: confetti
about: Books, films and series I want to see or have seen.
```table To read and watch
columns: text; choice Book/Film/Series; choice Want to/Now/Done; choice ★/★★/★★★/★★★★/★★★★★
| Title | What | How far | Stars |
|---|---|---|---|
```"""),
    ("meals", "Meals", "The week's dinners and the shopping", """
icon: 🍲
colour: orange
cover: dots
about: What we eat this week, and what to buy for it.
```table This week
| Day | Dinner | Who cooks |
|---|---|---|
| Monday | | |
| Tuesday | | |
| Wednesday | | |
| Thursday | | |
| Friday | | |
```
```list To buy {half}
- [ ] Milk
```
```links Recipes {half}
```"""),
]  # fmt: skip

FOCUS = """<style>
  body { display: grid; place-items: center; height: 100%; text-align: center; }
  b { font-size: 52px; font-weight: 600; font-variant-numeric: tabular-nums; }
  small { display: block; color: var(--muted); margin: 2px 0 12px; }
</style>
<div><b id="left">25:00</b><small id="count"></small>
<button id="go">Start</button> <button id="again">Start over</button></div>
<script>
  let left = 25 * 60, ends = 0, rounds = (page.state || {}).rounds || 0;
  const $ = (id) => document.getElementById(id);
  const draw = () => {
    $("left").textContent = Math.floor(left / 60) + ":" + String(left % 60).padStart(2, "0");
    $("count").textContent = rounds + (rounds === 1 ? " round" : " rounds") + " done";
    $("go").textContent = ends ? "Pause" : "Start";
  };
  setInterval(() => {
    if (!ends) return;
    left = Math.max(0, Math.round((ends - Date.now()) / 1000));
    if (!left) { ends = 0; left = 25 * 60; rounds += 1; page.save({ rounds }); page.say("Time for a break."); }
    draw();
  }, 250);
  $("go").onclick = () => { ends = ends ? 0 : Date.now() + left * 1000; draw(); };
  $("again").onclick = () => { ends = 0; left = 25 * 60; draw(); };
  draw();
</script>"""  # noqa: E501


def _filled(text: str, today: date) -> str:
    text = re.sub(r"\{\+(\d+)\}", lambda m: (today + timedelta(days=int(m[1]))).isoformat(), text)
    for name, value in (("{today}", today.isoformat()), ("{year}", str(today.year)),
                        ("{FOCUS}", FOCUS)):  # fmt: skip
        text = text.replace(name, value)
    return text


def choices(today: date) -> list[dict]:
    """The ready-made ones: {id, title, line, icon, colour, cover}."""
    found = []
    for name, title, line, text in STARTERS:
        page = markup.parse(text.split("```", 1)[0])
        looks = {k: page.get(k, "") for k in ("icon", "colour", "cover")}
        found.append({"id": name, "title": _filled(title, today), "line": line, **looks})
    return found


def page(name: str, today: date) -> dict:
    """A ready-made page's content, for store.make."""
    for known, title, _, text in STARTERS:
        if known == name:
            return markup.page_from(_filled(text, today), _filled(title, today))
    return {"title": "New page", "icon": "📄", "blocks": []}
