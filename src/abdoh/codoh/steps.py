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

PLAN, REVIEW, DISCUSS, COMBINE, CHANGE = "plan", "review", "discuss", "combine", "change"
KINDS = (PLAN, REVIEW, DISCUSS, COMBINE, CHANGE)
READ_ONLY = (PLAN, REVIEW, DISCUSS)  # these steps change nothing
# What a step's kind is, by the first of these words in its task.
_KIND_WORDS = {
    REVIEW: r"review|verify|verif|check|critique|audit|double[- ]check|look over|inspect",
    PLAN: r"plan|design|outline|propose|architect|think through|investigate|analy[sz]e",
    DISCUSS: r"discuss|debate|argue|compare|agree|talk (?:it )?(?:over|through)",
    COMBINE: r"combine|merge|synthesi[sz]e|unify|reconcile|integrate",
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
# Discussions (story 174): two or three models take turns until they all agree
ROUNDS, MAX_ROUNDS, MAX_TALKERS = 3, 6, 3
_ROUNDS = re.compile(r"\b(\d+|one|two|three|four|five|six)\s+rounds?\b", re.I)
_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
_NOT_NAMES = {"and", "the", "it", "plan", "let", "have", "with", "to", "a", "on", "how", "for"}
# "You" is the chat's own model (story 212): "have a discussion with @opus, then you finalize".
_YOU_WORDS = {"you", "yourself"}
_YOU = re.compile(r"\b(?:you|yourself)\b", re.I)
_YOU_LEAD = re.compile(
    r"^\s*(?:(?:and|just|so|please|now|then)\s+)*(?:you|yourself)\b"
    r"(?:\s+(?:can|could|should|will|must|then|also|alone))*",
    re.I,
)
# After a discussion, its first model writing the final plan is what the discussion does anyway.
_FINAL = re.compile(
    r"\b(?:finali[sz]e|final|summari[sz]e|sum (?:it )?up|decide|conclude|wrap (?:it )?up|"
    r"tell me|write (?:up )?the plan)",
    re.I,
)
_BUILD = re.compile(
    r"\b(?:implement|build|fix|refactor|code|apply|carry out|migrate|do it|make the change)", re.I
)
# "Gemini 4 Neon (from my Gemini plan)", "Opus on my Claude plan", "via OpenRouter": which
# account a model is meant from, said right after its name (story 213).
_ACCOUNT_WORDS = {
    "claude": "claude", "anthropic": "claude", "chatgpt": "chatgpt", "openai": "chatgpt",
    "codex": "chatgpt", "gemini": "gemini", "google": "gemini", "antigravity": "gemini",
    "openrouter": "openrouter",
}  # fmt: skip
_ACCOUNTS = "|".join(_ACCOUNT_WORDS)
_ON_ACCOUNT = re.compile(
    rf"^[\s(,-]*(?:(?:from|on|in|via|using|through|by)\s+(?:my\s+|the\s+|your\s+)?"
    rf"(?P<a>{_ACCOUNTS})(?:\s+(?:plan|account|subscription|key)s?)?"
    rf"|(?:my\s+|the\s+|your\s+)?(?P<b>{_ACCOUNTS})\s+(?:plan|account|subscription|key)s?)"
    r"\b[\s)]*",
    re.I,
)
# ... anywhere, so "(from my Gemini plan)" doesn't make a discussion a plan
_ACCOUNT_SAID = re.compile(_ON_ACCOUNT.pattern.replace("^[\\s(,-]*", "\\(?\\b", 1), re.I)
AGREED = "AGREED"
TALK_CHARS = 9000  # the discussion so far, its latest part
TURN_CHARS = 3000  # each turn in it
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
    COMBINE: "Combine and synthesize the previous assistants' work into one coherent result "
    "(resolving overlaps or conflicts). End with a clear summary of what you combined.",
    CHANGE: "Make the changes. End with what you changed, and anything left to do.",
}
VERBS = {
    PLAN: "planned",
    REVIEW: "reviewed",
    DISCUSS: "discussed",
    COMBINE: "combined",
    CHANGE: "made the changes",
}
PARALLEL_NOTE = (
    "\n(Note: you are running in parallel alongside {siblings}. Focus only on your own part.)\n"
)

_PARALLEL_PREFIX = re.compile(
    r"^(?:in\s+parallel|at\s+the\s+same\s+time|simultaneously|concurrently)\s*[:,]?\s*",
    re.I,
)
_PARALLEL_CUE = re.compile(
    r"\b(?:in\s+parallel|at\s+the\s+same\s+time|simultaneously|concurrently|meanwhile|"
    r"side\s+by\s+side|both)\b",
    re.I,
)
_PARALLEL_JOIN = re.compile(
    r"\s+(?:while|meanwhile|at\s+the\s+same\s+time(?:\s+as)?|in\s+parallel\s+with)\s+"
    r"|\s*,\s+(?:and\s+)?(?=(?:use|using|with|have|let|ask|get|@)\b)"
    r"|\s+\band\s+(?=(?:use|using|with|have|let|ask|get|@)\b)",
    re.I,
)
_SAME_MODEL_MULTI = re.compile(
    r"\b(?P<count>two|three|2|3)\s+@?(?P<model>[\w.-]+(?:\s+[\w.-]+){0,2}?)\s+"
    r"(?:agents?|models?|workers?|instances?)\b(?P<rest>.*)",
    re.I,
)
_SEQ_FOLLOW = re.compile(
    r"^(?:verify|review|check|audit|critique|implement|combine|merge|synthesi[sz]e|fix|test|build)\b"
    r".*\b(?:it|that|them|the\s+plan|the\s+result|their\s+work)\b",
    re.I,
)


def kind_of(task: str) -> str:
    """plan, review, discuss or change, by the first word in the task that says which."""
    found = _KIND.search(task or "")
    return found.lastgroup if found else CHANGE


def _match(query: str, groups: list[dict]) -> list[dict]:
    query = query.lstrip("@").strip()
    if len(model_list.norm(query)) < 2:
        return []
    return model_list.find(query, groups)


def _on_account(after: str) -> tuple[str, int]:
    """The account said right after a model's name ("(from my gemini plan)"), and how many
    characters that took: ("", 0) when none is."""
    said = _ON_ACCOUNT.match(after)
    if said is None:
        return "", 0
    return _ACCOUNT_WORDS[(said["a"] or said["b"]).lower()], said.end()


def _from(query: str, groups: list[dict], account: str, found: list[dict]) -> list[dict]:
    """`found` again, from that account only (when it has the model)."""
    return _match(query, [g for g in groups if g["account"] == account]) or found


def _one(found: list[dict], own: dict | None) -> dict | None:
    """The one model a discussion means: when several of one account fit ("Gemini 4 Neon":
    its High, Medium, ...), the chat's own, else the first; the card can change it."""
    if len({m["account"] for m in found}) != 1:
        return None
    mine = [m for m in found if own is not None and _same(m, own)]
    return (mine or found)[0]


def _same(a: dict, b: dict) -> bool:
    return (a.get("account"), a.get("model")) == (b.get("account"), b.get("model"))


def _mention(part: str, groups: list[dict], own: dict | None = None) -> tuple[dict | None, str]:
    """The model a part of the message names: ({name, span, found}, the part without it), or
    (None, part). `found` is the models it may be ([] when there's none of that name). A part
    that starts with "you" ("then you implement it") is the chat's own model, `own`."""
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
                account, length = _on_account(part[end:])
                if account:
                    found, end = _from(query, groups, account, found), end + length
                return {"name": query.lstrip("@"), "found": found}, _without(part, start, end)
    you = _YOU_LEAD.match(part) if own is not None else None
    if you is not None:  # a model named in the part wins ("you know what, ask Opus")
        return {"name": own["name"], "found": [own]}, part[you.end() :].strip(" ,.:;")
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


def _discussion(part: str, groups: list[dict], own: dict | None = None) -> dict | None:
    """ "Let Opus and GPT discuss the plan (for 5 rounds)": a discussion step, with the models
    in it (two or three), or None. With fewer than two named, "you" is the chat's own model
    ("I want you to have a discussion with @opus"), in the place it was said."""
    if kind_of(_ACCOUNT_SAID.sub(" ", part)) != DISCUSS:
        return None
    words = part.replace(",", " , ").split()
    found: list[dict] = []
    you_at = None  # where "you" would join
    i = 0
    while i < len(words):
        if you_at is None and words[i].strip(".,;:!?@").lower() in _YOU_WORDS:
            you_at = len(found)
        for n in range(min(3, len(words) - i), 0, -1):
            query = " ".join(words[i : i + n]).strip(".,;:!?@()")
            match = _match(query, groups) if query.lower() not in _NOT_NAMES else []
            after = " ".join(words[i + n :])
            account, length = _on_account(after)
            if match and account:
                match = _from(query, groups, account, match)
            pick = _one(match, own) if match else None
            if pick is not None and not any(_same(pick, f) for f in found):
                found.append(pick)
                i += n + len(after[:length].split())
                break
        else:
            i += 1
    if len(found) < 2 and own is not None and you_at is not None:
        if not any(_same(own, f) for f in found):
            found.insert(you_at, own)
            part = _YOU.sub(own["name"], part)  # the others are "you" too, when it's theirs
    if len(found) < 2:
        return None
    rounds = _ROUNDS.search(part)
    count = ROUNDS
    if rounds:
        said = rounds.group(1).lower()
        count = int(said) if said.isdigit() else _NUMBERS.get(said, ROUNDS)
    return {"model": found[0], "with": found[:MAX_TALKERS], "asked": "", "choices": [],
            "rounds": max(1, min(MAX_ROUNDS, count)), "task": part}  # fmt: skip


def _step_from_named(named: dict, rest: str) -> dict:
    found = named["found"]
    return {
        "model": found[0] if len(found) == 1 else None,
        "asked": named["name"],
        "choices": found if len(found) > 1 else [],
        "task": rest,
    }


def _same_model_parallel(part: str, groups: list[dict], own: dict | None) -> list[dict] | None:
    """ "Have two Sonnet agents work in parallel: one on auth and one on billing" -> 2 parallel
    steps using the same model."""
    m = _SAME_MODEL_MULTI.search(part)
    if not m:
        return None
    count = int(m.group("count")) if m.group("count").isdigit() else _NUMBERS.get(
        m.group("count").lower(), 2
    )
    query = m.group("model").strip()
    found = _match(query, groups)
    if not found:
        return None
    model = found[0] if len(found) == 1 else None
    rest = m.group("rest").strip(" :,-")
    rest = re.sub(
        r"^(?:work(?:ing)?\s+)?(?:in\s+parallel|at\s+the\s+same\s+time|simultaneously)\s*[:,]?\s*",
        "",
        rest,
        flags=re.I,
    )
    split_pat = (
        r"\s*(?:,\s*(?:and\s+)?|\band\b)\s*"
        r"(?=(?:one|another|the\s+(?:first|second|third|other))\b)"
    )
    sub_tasks = [
        re.sub(
            r"^(?:one|another|the\s+first|the\s+second|the\s+other)\s+(?:on|for|to)?\s*",
            "",
            t.strip(),
            flags=re.I,
        ).strip(" ,.:;")
        for t in re.split(split_pat, rest, flags=re.I)
        if t.strip()
    ]
    if len(sub_tasks) < 2:
        sub_tasks = [t.strip(" ,.:;") for t in re.split(r"\s*,\s*|\s+\band\s+", rest) if t.strip()]
    count = max(2, min(3, count))
    steps: list[dict] = []
    for idx in range(count):
        task = sub_tasks[idx] if idx < len(sub_tasks) else (rest or f"Workstream {idx + 1}")
        steps.append(
            {
                "model": dict(model) if model else None,
                "asked": query,
                "choices": found if len(found) > 1 else [],
                "task": task,
                "parallel": True,
            }
        )
    return steps


def _broadcast_parallel(part: str, groups: list[dict], own: dict | None) -> list[dict] | None:
    """ "Have both Opus and GPT review the auth flow" -> 2 parallel steps with the same task."""
    if not _PARALLEL_CUE.search(part) or kind_of(_ACCOUNT_SAID.sub(" ", part)) == DISCUSS:
        return None
    words = part.replace(",", " , ").split()
    found: list[dict] = []
    spans: list[tuple[int, int]] = []
    i = 0
    while i < len(words):
        for n in range(min(3, len(words) - i), 0, -1):
            query = " ".join(words[i : i + n]).strip(".,;:!?@()")
            match = _match(query, groups) if query.lower() not in _NOT_NAMES else []
            after = " ".join(words[i + n :])
            account, length = _on_account(after)
            if match and account:
                match = _from(query, groups, account, match)
            pick = _one(match, own) if match else None
            if pick is not None and not any(_same(pick, f) for f in found):
                found.append(pick)
                spans.append((i, i + n + len(after[:length].split())))
                i += n + len(after[:length].split())
                break
        else:
            i += 1
    if len(found) < 2:
        return None
    last_end = spans[-1][1]
    task = " ".join(words[last_end:]).strip(" ,.:;")
    task = _PARALLEL_PREFIX.sub("", task).strip(" ,.:;")
    task = re.sub(r"^(?:both|all)\s+", "", task, flags=re.I).strip(" ,.:;")
    if not task:
        first_start = spans[0][0]
        task = " ".join(words[:first_start]).strip(" ,.:;")
        task = re.sub(
            r"^(?:have|let|ask|get|use|using|with|both)\s+", "", task, flags=re.I
        ).strip(" ,.:;")
    if not task:
        return None
    return [
        {"model": dict(m), "asked": m["name"], "choices": [], "task": task, "parallel": True}
        for m in found[:3]
    ]


_FILLER_YOU = re.compile(r"^(?:know|see|mean|guess|bet|understand)\b", re.I)


def _clause_mention(piece: str, groups: list[dict], own: dict | None) -> tuple[dict | None, str]:
    """Model mention for a sub-clause inside one segment: avoids turning conversational
    asides like 'You know, plan it with Opus' into a fake extra agent."""
    named, rest = _mention(piece, groups, None)
    if named is not None:
        return named, rest
    if own is not None:
        named, rest = _mention(piece, groups, own)
        if named is not None and len(rest.split()) >= 2 and not _FILLER_YOU.match(rest.strip()):
            return named, rest
    return None, piece


def _split_segment(part: str, groups: list[dict], own: dict | None) -> list[tuple[dict, bool]]:
    """Split one sequential segment into [(step_dict, same_stage_as_prev), ...].
    Handles parallel pairs ("use Opus for X and GPT for Y"), same-model parallel workers,
    broadcast parallel prompts, and comma-chained sequential prompts ("plan with Opus,
    verify with GPT")."""
    explicit_parallel = bool(_PARALLEL_PREFIX.match(part))
    cleaned = _PARALLEL_PREFIX.sub("", part).strip()

    same_multi = _same_model_parallel(cleaned, groups, own)
    if same_multi is not None:
        return [(s, i > 0) for i, s in enumerate(same_multi)]

    # Try explicit parallel connectors or comma/and clauses each naming a model
    pieces = [p.strip() for p in _PARALLEL_JOIN.split(cleaned) if p and p.strip()]
    if len(pieces) < 2:
        # Also try splitting on ", " or " and " when both halves contain a model mention
        for sep in (r"\s*,\s+", r"\s+\band\s+"):
            cand = [p.strip() for p in re.split(sep, cleaned, flags=re.I) if p and p.strip()]
            if len(cand) >= 2:
                resolved = [_clause_mention(c, groups, own) for c in cand]
                if all(n is not None for n, _ in resolved):
                    pieces = cand
                    break

    if len(pieces) >= 2:
        parsed: list[tuple[dict, str]] = []
        for piece in pieces:
            named, rest = _clause_mention(piece, groups, own)
            if named is None:
                parsed = []
                break
            parsed.append((_step_from_named(named, rest), rest))
        if len(parsed) >= 2:
            # Decide whether these clauses run in parallel or sequentially:
            # Comma-chained dependent steps like "plan with Opus, verify the plan with GPT"
            # stay sequential; independent clauses ("use Opus for X and GPT for Y") run parallel!
            result: list[tuple[dict, bool]] = []
            for idx, (step_dict, rest) in enumerate(parsed):
                if idx == 0:
                    result.append((step_dict, False))
                    continue
                is_seq_dep = (not explicit_parallel) and bool(_SEQ_FOLLOW.match(rest.strip()))
                if not is_seq_dep and not explicit_parallel:
                    prev_kind = kind_of(parsed[idx - 1][1])
                    cur_kind = kind_of(rest)
                    # "plan with X, verify/review with Y" without parallel cue is sequential
                    if prev_kind == PLAN and cur_kind in (REVIEW, CHANGE, COMBINE):
                        is_seq_dep = True
                    elif prev_kind == REVIEW and cur_kind in (CHANGE, COMBINE):
                        is_seq_dep = True
                result.append((step_dict, not is_seq_dep))
            return result

    broadcast = _broadcast_parallel(cleaned, groups, own)
    if broadcast is not None:
        return [(s, i > 0) for i, s in enumerate(broadcast)]

    return []


def parse(text: str, groups: list[dict], own: dict | None = None) -> list[dict] | None:
    """The steps a message asks for, or None when it names fewer than two models. Each step:
    {model ({account, agent, model, name} or None when the card must ask), asked (the name as
    typed), choices (when it may be one of several), task, kind, stage, parallel}. A part that
    names no model joins the step before it. `own`: the chat's own model, which "you" means."""
    parts = [p for p in _SPLIT.split(str(text or "")) if p and p.strip()]
    steps: list[dict] = []
    stage = -1
    for part in parts:
        talk = _discussion(part, groups, own)
        if talk is not None:
            stage += 1
            talk["stage"] = stage
            steps.append(talk)
            continue
        multi = _split_segment(part, groups, own)
        if multi:
            for step_dict, same_stage in multi:
                if not same_stage or stage < 0:
                    stage += 1
                step_dict["stage"] = stage
                steps.append(step_dict)
            continue
        named, rest = _mention(part, groups, own)
        if named is not None and steps and _finishes(steps[-1], named["found"], rest):
            steps[-1]["task"] = f"{steps[-1]['task']}, then {rest}".strip(", ")
            continue
        if named is None:
            if steps:
                steps[-1]["task"] = f"{steps[-1]['task']}, then {rest}".strip(", ")
                continue
            steps.append(
                {"model": None, "asked": "", "choices": [], "task": rest, "plain": True, "stage": 0}
            )
            continue
        stage += 1
        step_dict = _step_from_named(named, rest)
        step_dict["stage"] = stage
        steps.append(step_dict)
    named = [s for s in steps if not s.get("plain")]
    if len(named) < 2 and not any(len(s.get("with") or []) > 1 for s in steps):
        return None
    if steps and steps[0].get("plain"):  # "Look at the parser. Then Opus plans, then ..."
        first = steps.pop(0)
        steps[0]["task"] = f"{first['task']}: {steps[0]['task']}".strip(": ")
    kept = steps[:MAX_STEPS]
    # Re-index stages densely from 0 and mark parallel stages (2+ steps sharing a stage)
    stage_order: list[int] = []
    for s in kept:
        st = int(s.get("stage", 0))
        if st not in stage_order:
            stage_order.append(st)
    stage_map = {old: idx for idx, old in enumerate(stage_order)}
    stage_counts: dict[int, int] = {}
    for step in kept:
        step.pop("plain", None)
        step["stage"] = stage_map[int(step.get("stage", 0))]
        stage_counts[step["stage"]] = stage_counts.get(step["stage"], 0) + 1
        step["task"] = _tidy(step["task"]) or "Do your part of the goal"
        step["kind"] = DISCUSS if step.get("with") else kind_of(step["task"])
    # Mark parallel steps and disambiguate duplicate model names in the same parallel stage
    for st_idx, count in stage_counts.items():
        if count < 2:
            for step in kept:
                if step["stage"] == st_idx:
                    step["parallel"] = False
            continue
        name_counts: dict[str, int] = {}
        stage_steps = [s for s in kept if s["stage"] == st_idx]
        for s in stage_steps:
            s["parallel"] = True
            mname = (s.get("model") or {}).get("name") or s.get("asked") or ""
            if mname:
                name_counts[mname] = name_counts.get(mname, 0) + 1
        seen_names: dict[str, int] = {}
        for s in stage_steps:
            mname = (s.get("model") or {}).get("name") or s.get("asked") or ""
            if mname and name_counts.get(mname, 0) > 1:
                seen_names[mname] = seen_names.get(mname, 0) + 1
                s["label"] = f"{mname} #{seen_names[mname]}"
    return kept


def _finishes(before: dict, found: list[dict], rest: str) -> bool:
    """ "..., then Gemini writes the final plan" after a discussion Gemini leads: what its
    discussion ends with anyway, so it's part of that step, not a step that changes files."""
    leader = before.get("with") or []
    if not leader or len(found) != 1 or not _same(leader[0], found[0]):
        return False
    return not _BUILD.search(rest) and bool(_FINAL.search(rest) or kind_of(rest) in READ_ONLY)


def _short(text: str, size: int) -> str:
    text = str(text or "").strip()
    return text if len(text) <= size else text[:size].rstrip() + "…"


def handoff(goal: str, steps: list[dict], n: int, changes: str = "") -> str:
    """What step `n` (from 0) is told: the goal, the earlier steps' answers, the changes.
    Steps in a parallel stage receive only strictly earlier stages; a step following a parallel
    stage receives every parallel worker's full output."""
    step = steps[n]
    has_stages = any("stage" in s for s in steps)
    my_stage = int(step.get("stage", n)) if has_stages else n
    prev_stage = my_stage - 1
    lines = []
    for i, before in enumerate(steps[:n]):
        if before.get("state") == "skipped":
            continue
        b_stage = int(before.get("stage", i)) if has_stages else i
        if b_stage >= my_stage:
            continue  # sibling running in parallel in this same stage
        size = ANSWER_CHARS if b_stage == prev_stage else OLDER_CHARS
        who = before.get("label") or (before.get("model") or {}).get("name") or "An assistant"
        said = _short(before.get("answer") or "(It didn't say anything.)", size)
        lines.append(f"Step {i + 1}, {who} ({before.get('kind', CHANGE)}): {said}")
    earlier = EARLIER.format(lines="\n\n".join(lines)) if lines else ""
    siblings = [
        s.get("label") or (s.get("model") or {}).get("name") or f"Step {i + 1}"
        for i, s in enumerate(steps)
        if i != n and has_stages and int(s.get("stage", i)) == my_stage
    ]
    if siblings:
        earlier += PARALLEL_NOTE.format(siblings=", ".join(siblings))
    if my_stage == 0:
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
    who = step.get("label") or (step.get("model") or {}).get("name") or "It"
    parts = [f"{len(tools)} step{'s' * (len(tools) != 1)}"] if tools else []
    if files:
        parts.append(f"{len(files)} file{'s' * (len(files) != 1)}")
    verb = VERBS.get(step.get("kind", CHANGE), "worked")
    return f"{who} {verb}" + (f": {', '.join(parts)}" if parts else "")


# ----- discussions (story 174) -----

TURN = """(You are in a discussion with {others} about one task, in this folder: you take turns. \
Read the code as much as you need, but change nothing.)

The topic: {topic}
The whole goal, as the user said it:
{goal}
{earlier}{so_far}
Your turn: {what} If you have nothing left to change, end with a line that says only {agreed}."""
FIRST_TURN = "propose how to do it, as a concrete plan."
NEXT_TURN = "say what you agree with, what you would change, and why."
REVISE = "revise your plan with what was said: keep what's right, change what isn't."
FINAL = """(The discussion with {others} is over: {why}.) Read it, then write the plan you \
agreed on, step by step, for the one who will carry it out, and then anything you still \
disagree on, if anything. Don't write {agreed}.

The topic: {topic}
{so_far}"""
SO_FAR = "\nThe discussion so far, oldest first:\n{lines}\n"
ALL_AGREED = "you all agreed"
NO_MORE_ROUNDS = "the rounds the user asked for are done"


def agreed(text: str) -> tuple[bool, str]:
    """(Did the turn end with AGREED?, the turn without that line)."""
    lines = str(text or "").rstrip().splitlines()
    if lines and lines[-1].strip().strip("*_.!").upper() == AGREED:
        return True, "\n".join(lines[:-1]).rstrip()
    return False, str(text or "").strip()


def talk_lines(talk: list[dict]) -> str:
    """The discussion so far, the latest kept when it's long."""
    lines = [f"{t['name']}: "
             f"{_short(t['text'], TURN_CHARS)}{' [agreed]' if t.get('agreed') else ''}"
             for t in talk]  # fmt: skip
    kept, total = [], 0
    for line in reversed(lines):
        total += len(line) + 2
        if total > TALK_CHARS and kept:
            break
        kept.append(line)
    return "\n\n".join(reversed(kept))


def turn_text(goal: str, steps: list[dict], n: int, speaker: int, changes: str = "") -> str:
    """What a discussion's speaker is told for its turn (or, after it, for the final plan)."""
    step = steps[n]
    talkers = step.get("with") or [step.get("model") or {}]
    me = talkers[speaker].get("name", "")
    others = " and ".join(t.get("name", "") for i, t in enumerate(talkers) if i != speaker)
    talk = step.get("talk") or []
    so_far = SO_FAR.format(lines=talk_lines(talk)) if talk else ""
    if step.get("phase") == "final":
        why = ALL_AGREED if step.get("in_row", 0) >= len(talkers) else NO_MORE_ROUNDS
        return FINAL.format(others=others, why=why, agreed=AGREED, topic=step.get("task", ""),
                            so_far=so_far)  # fmt: skip
    said = [t for t in talk if not t.get("user")]
    what = FIRST_TURN if not said else REVISE if speaker == 0 else NEXT_TURN
    earlier = handoff(goal, steps, n, changes).split("\nYour step")[0].split(goal.strip(), 1)[-1]
    return TURN.format(others=others, topic=step.get("task", ""), goal=goal.strip(),
                       earlier=earlier.strip("\n") + "\n" if earlier.strip() else "",
                       so_far=so_far, what=what, agreed=AGREED).replace("{me}", me)  # fmt: skip


# ----- what Abdoh is told about a run (story 175) -----

RUN_NOW = {
    "planned": "planned, not started: the plan card waits for the user to press Run",
    "running": "running",
    "done": "done",
    "failed": "stopped at a step that failed: it waits for the user to retry, skip or stop",
    "stopped": "stopped by the user",
    "cancelled": "cancelled before it ran",
}
STEP_NOW = {
    "waiting": "not started yet",
    "running": "running now",
    "done": "done",
    "failed": "failed",
    "skipped": "skipped",
    "stopped": "stopped",
    "moved": "moved to another account",
}
DOING = {
    PLAN: "planning",
    REVIEW: "checking",
    DISCUSS: "discussing",
    COMBINE: "combining",
    CHANGE: "making the changes",
}
WILL = {
    PLAN: "plans",
    REVIEW: "checks",
    DISCUSS: "discuss",
    COMBINE: "combines",
    CHANGE: "makes the changes",
}


def step_name(step: dict) -> str:
    """Who does a step: "Opus 5.5", "Sonnet 5.5 #1", or "Opus 5.5 & Astra 6.2"."""
    talkers = step.get("with") or []
    if talkers:
        return " & ".join(t.get("name", "") for t in talkers)
    return step.get("label") or (step.get("model") or {}).get("name") or "no model chosen yet"


def describe(run: dict, items: list[dict] | None = None, chars: int = 600) -> str:
    """A run for Abdoh's AI: where it is, then each step (who, what, its state, what it said),
    so "what is Codoh doing?" and "what did Astra say?" can be answered. `items`: the chat's,
    for what the running step has said so far; `chars`: each answer's letters."""
    steps = run.get("steps") or []
    total = len(steps)
    lines = [f"Its task runs in {total} steps, one model after another; the run is "
             f"{RUN_NOW.get(run.get('state', ''), run.get('state', ''))}."]  # fmt: skip
    if run.get("state") == "running" and steps:
        n = min(run.get("current", 0), total - 1)
        step = steps[n]
        now = f"Now: step {n + 1} of {total}, {step_name(step)} "
        now += f"{'are' if step.get('with') else 'is'} {DOING.get(step.get('kind'), 'working')}"
        if step.get("with"):
            if step.get("phase") == "final":
                now += f", and {step['with'][0].get('name', '')} writes the plan they settled on"
            else:
                rounds = step.get("rounds") or ROUNDS
                talkers = step["with"]
                now += (f", round {min(step.get('turn', 0) // len(talkers) + 1, rounds)} of "
                        f"{rounds}, {talkers[step.get('turn', 0) % len(talkers)].get('name', '')}"
                        "'s turn")  # fmt: skip
        after = [s for s in steps[n + 1 :] if s.get("state") == "waiting"]
        if after:
            now += "; then " + ", then ".join(f"{step_name(s)} {WILL.get(s.get('kind'), 'works')}"
                                              for s in after)  # fmt: skip
        lines.append(now + ".")
    for i, step in enumerate(steps):
        state = STEP_NOW.get(step.get("state", ""), step.get("state", ""))
        line = (f"Step {i + 1} of {total} ({step.get('kind', CHANGE)}, {state}): "
                f"{step_name(step)}, asked to: {_short(step.get('task', ''), 300)}")  # fmt: skip
        if step.get("error"):
            line += f"\n  Why it failed: {_short(step['error'], 300)}"
        for turn in step.get("talk") or []:
            line += (f"\n  {turn.get('name', '')}: {_short(turn.get('text', ''), chars)}"
                     f"{' [agreed]' if turn.get('agreed') else ''}")  # fmt: skip
        said = step.get("answer") or ""
        if not said and step.get("state") == "running" and items and step.get("item"):
            said = next((str(it.get("text", "")) for it in reversed(items)
                         if it.get("section") == step["item"] and it.get("kind") == "assistant"
                         and str(it.get("text", "")).strip()), "")  # fmt: skip
            if said and step.get("with"):
                said = ""  # a discussion's turn so far: its talk has the turns that ended
        if said:
            label = "The plan they wrote" if step.get("with") else "What it said"
            line += f"\n  {label}: {_short(' '.join(said.split()), chars)}"
        lines.append(line)
    return "\n".join(lines)


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:\.[a-z0-9]+)*", str(text or "").lower())


def names_match(said: str, names: list[str]) -> bool:
    """Is `said` ("astra", "Astra 6.2", "codex") one of these names: all its words are in
    one of them ("Astra 6.2", "gpt-5.5", "Codex")?"""
    wanted = _words(said)
    if not wanted:
        return False
    for name in names:
        have = _words(name)
        if have and (set(wanted) <= set(have) or "".join(wanted) == "".join(have)):
            return True
    return False


def model_names(model: dict) -> list[str]:
    """A step's model by every name it's called: "Astra 6.2", its id, its agent, its plan."""
    from abdoh.codoh.agents import ACCOUNTS, NAMES

    agent, account = model.get("agent", ""), model.get("account", "")
    return [model.get("name", ""), model.get("model", ""), agent, account,
            NAMES.get(agent, ""), ACCOUNTS.get(account, "")]  # fmt: skip


def find(run: dict | None, said: str) -> tuple[int, dict] | None:
    """The step (from 0) and model the user means by `said`: the step running now first, then
    the steps still to come. None: no step that isn't over has that model."""
    if not run:
        return None
    steps = run.get("steps") or []
    current = run.get("current", 0)
    order = [i for i in range(len(steps)) if steps[i].get("state") == "running"]
    order += [i for i in range(len(steps)) if steps[i].get("state") in ("waiting", "failed",
                                                                         "stopped", "moved")
              and i not in order and (i >= current or run.get("state") == "planned")]  # fmt: skip
    for i in order:
        step = steps[i]
        for model in step.get("with") or [step.get("model") or {}]:
            if model and names_match(said, model_names(model)):
                return i, model
    return None


ADDED = " The user adds: {text}"


def added_to(task: str, text: str) -> str:
    """A step's task with what the user told its model before it began."""
    return (str(task or "").rstrip() + ADDED.format(text=text.strip()))[: TASK_CHARS * 2]


def step_notice(run: dict, n: int) -> str:
    """Step `n` (from 0) is over and the next began: for the phone, while the user is away."""
    steps = run.get("steps") or []
    step = steps[n]
    what = {"done": "is done", "skipped": "was skipped"}.get(step.get("state", ""), "is over")
    text = f"Step {n + 1} of {len(steps)} {what} ({step_name(step)})."
    now = steps[min(run.get("current", 0), len(steps) - 1)]
    if run.get("state") == "running" and now is not step:
        verb = "are" if now.get("with") else "is"
        text += f" Now {step_name(now)} {verb} {DOING.get(now.get('kind'), 'working')}."
    return text
