"""One task, several agents (ABDOH_EPIC_13.md, story 173).

"Plan with Opus 5.5, then verify the plan with GPT 6.2, then implement it with Sonnet" names
more than one model: it becomes **steps**, run one after another in the chat's folder. Each step
is a model, a task and a kind (plan, review, discuss or change); plan, review and discuss steps
only read. The plan card shows them before anything runs: each can be changed, then Run.

Each step gets a handoff: the whole goal, what the steps before it answered (the last one in
full, older ones shortened), what changed in the folder so far, and its own task.
"""

import re

from abdoh.codoh.agents import models as model_list

PLAN, REVIEW, DISCUSS, CHANGE = "plan", "review", "discuss", "change"
KINDS = (PLAN, REVIEW, DISCUSS, CHANGE)
READ_ONLY = (PLAN, REVIEW, DISCUSS)  # these steps change nothing
# What a step's kind is, by the first of these words in its task.
_KIND_WORDS = {
    REVIEW: r"review|verify|verif|check|critique|audit|double[- ]check|look over|inspect",
    PLAN: r"plan|design|outline|propose|architect|think through|investigate|analy[sz]e",
    DISCUSS: r"discuss|debate|argue|compare",
    CHANGE: r"implement|build|write|fix|add|change|refactor|code|make|create|update|apply|"
    r"remove|delete|rename|migrate|do it|carry out",
}
_KIND = re.compile(
    "|".join(f"(?P<{kind}>\\b(?:{words}))" for kind, words in _KIND_WORDS.items()), re.I
)
# Where one step ends and the next begins.
_SPLIT = re.compile(
    r"\s*(?:[,;.]\s*)?\b(?:and\s+)?(?:then|after that|afterwards|finally|next)\b[,:]?\s*"
    r"|\s*;\s*|\n+",
    re.I,
)
# Words before a model's name ("with Opus", "ask GPT 6.2 to ..."), and a name with a version
# that is a model nobody has ("with Astra 6.2": the card asks which).
_BEFORE = r"(?:with|using|use|by|in|on|via|ask|let|have|get)"
_LEAD = re.compile(rf"\b{_BEFORE}\s+(@?[\w.-]+(?:\s+[\w.-]+){{0,2}})", re.I)
_UNKNOWN = re.compile(rf"\b{_BEFORE}\s+@?([A-Za-z][\w-]*\s+\d+(?:\.\d+)*)\b", re.I)
_AT = re.compile(r"@([\w.-]+(?:\s+[\w.-]+){0,2})")
MAX_STEPS = 6
TASK_CHARS = 600

# The handoff (shortened parts end with …).
ANSWER_CHARS = 6000  # the step just before: in full, up to this
OLDER_CHARS = 1200  # steps before that
DIFF_CHARS = 6000
HANDOFF = """(You are step {n} of {total} of one task the user gave to several coding \
assistants, one after another, in this folder. Do only your own step.)

The whole goal, as the user said it:
{goal}
{earlier}{changes}
Your step ({kind}): {task}
{access}"""
EARLIER = "\nWhat the steps before you did, oldest first:\n{lines}\n"
CHANGES = "\nWhat changed in the folder so far (git):\n{text}\n"
NO_CHANGES = "\nNothing in the folder has changed yet.\n"
ACCESS = {
    PLAN: "Only read and think: change no files and run nothing that changes them. End with "
    "your plan, step by step, for the next assistant.",
    REVIEW: "Only read and check: change no files. End with what's right, what's wrong or "
    "missing, and what to change, for the next assistant.",
    DISCUSS: "Only read and think: change no files. End with your view, plainly.",
    CHANGE: "Make the changes. End with what you changed, and anything left to do.",
}
VERBS = {PLAN: "planned", REVIEW: "reviewed", DISCUSS: "discussed", CHANGE: "made the changes"}


def kind_of(task: str) -> str:
    """plan, review, discuss or change, by the first word in the task that says which."""
    found = _KIND.search(task or "")
    return found.lastgroup if found else CHANGE


def _match(query: str, groups: list[dict]) -> list[dict]:
    query = query.lstrip("@").strip()
    if len(model_list.norm(query)) < 2:
        return []
    return model_list.find(query, groups)


def _mention(part: str, groups: list[dict]) -> tuple[dict | None, str]:
    """The model a part of the message names: ({name, span, found}, the part without it), or
    (None, part). `found` is the models it may be ([] when there's none of that name)."""
    candidates = [(m.start(), m.group(1)) for m in [*_AT.finditer(part), *_LEAD.finditer(part)]]
    first = part.lstrip()
    candidates.append((len(part) - len(first), " ".join(first.split()[:3])))  # "Sonnet does it"
    for start, words in sorted(candidates):
        tokens = words.split()
        for n in range(len(tokens), 0, -1):
            query = " ".join(tokens[:n]).rstrip(".,;:!?")
            found = _match(query, groups)
            if found:
                end = part.index(query, start) + len(query)
                return {"name": query.lstrip("@"), "found": found}, _without(part, start, end)
    unknown = next((m for m in _UNKNOWN.finditer(part)), None)
    at = next((m for m in _AT.finditer(part)), None)
    if unknown is not None:
        name = unknown.group(1).lstrip("@")
        return {"name": name, "found": []}, _without(part, unknown.start(), unknown.end())
    if at is not None:
        name = at.group(1).split()[0]
        return {"name": name, "found": []}, _without(part, at.start(), at.start() + 1 + len(name))
    return None, part


def _without(text: str, start: int, end: int) -> str:
    return " ".join(f"{text[:start]} {text[end:]}".split()).strip(" ,.:;")


def _tidy(task: str) -> str:
    task = re.sub(r"^(?:and|to|please)\s+", "", task.strip(), flags=re.I).strip(" ,.:;")
    return (task[:1].upper() + task[1:])[:TASK_CHARS]


def parse(text: str, groups: list[dict]) -> list[dict] | None:
    """The steps a message asks for, or None when it names fewer than two models. Each step:
    {model ({account, agent, model, name} or None when the card must ask), asked (the name as
    typed), choices (when it may be one of several), task, kind}. A part that names no model
    joins the step before it."""
    parts = [p for p in _SPLIT.split(str(text or "")) if p and p.strip()]
    steps: list[dict] = []
    for part in parts:
        named, rest = _mention(part, groups)
        if named is None:
            if steps:
                steps[-1]["task"] = f"{steps[-1]['task']}, then {rest}".strip(", ")
                continue
            steps.append({"model": None, "asked": "", "choices": [], "task": rest, "plain": True})
            continue
        found = named["found"]
        steps.append({
            "model": found[0] if len(found) == 1 else None,
            "asked": named["name"],
            "choices": found if len(found) > 1 else [],
            "task": rest,
        })  # fmt: skip
    named = [s for s in steps if not s.get("plain")]
    if len(named) < 2:
        return None
    if steps and steps[0].get("plain"):  # "Look at the parser. Then Opus plans, then ..."
        first = steps.pop(0)
        steps[0]["task"] = f"{first['task']}: {steps[0]['task']}".strip(": ")
    for step in steps[:MAX_STEPS]:
        step.pop("plain", None)
        step["task"] = _tidy(step["task"]) or "Do your part of the goal"
        step["kind"] = kind_of(step["task"])
    return steps[:MAX_STEPS]


def _short(text: str, size: int) -> str:
    text = str(text or "").strip()
    return text if len(text) <= size else text[:size].rstrip() + "…"


def handoff(goal: str, steps: list[dict], n: int, changes: str = "") -> str:
    """What step `n` (from 0) is told: the goal, the earlier steps' answers, the changes."""
    step = steps[n]
    lines = []
    for i, before in enumerate(steps[:n]):
        if before.get("state") == "skipped":
            continue
        size = ANSWER_CHARS if i == n - 1 else OLDER_CHARS
        who = (before.get("model") or {}).get("name") or "An assistant"
        said = _short(before.get("answer") or "(It didn't say anything.)", size)
        lines.append(f"Step {i + 1}, {who} ({before.get('kind', CHANGE)}): {said}")
    earlier = EARLIER.format(lines="\n\n".join(lines)) if lines else ""
    if n == 0:
        moved = ""
    else:
        moved = CHANGES.format(text=_short(changes, DIFF_CHARS)) if changes else NO_CHANGES
    kind = step.get("kind", CHANGE)
    return HANDOFF.format(n=n + 1, total=len(steps), goal=goal.strip(), earlier=earlier,
                          changes=moved, kind=kind, task=step.get("task", ""),
                          access=ACCESS.get(kind, ACCESS[CHANGE]))  # fmt: skip


def folded(step: dict, items: list[dict]) -> str:
    """A finished step in one line: "Opus 5.5 planned: 6 steps, 3 files"."""
    tools = [i for i in items if i.get("kind") == "tool"]
    files = {i.get("title") for i in tools if i.get("kind_of") in ("edit", "write")}
    who = (step.get("model") or {}).get("name") or "It"
    parts = [f"{len(tools)} step{'s' * (len(tools) != 1)}"] if tools else []
    if files:
        parts.append(f"{len(files)} file{'s' * (len(files) != 1)}")
    verb = VERBS.get(step.get("kind", CHANGE), "worked")
    return f"{who} {verb}" + (f": {', '.join(parts)}" if parts else "")
