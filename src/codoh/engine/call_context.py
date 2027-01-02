"""What a voice call knows about the chat it's about (ABDOH_EPIC_25.md, story 318B).

On a call, Codoh used to know only a short brief: the last message, the last reply cut short and
a few steps. Now the call's AI gets the chat itself, within a budget of characters:

- its settings (agent, model, mode, effort, where it runs, a cloud task's state and page);
- what it's doing now, or waiting for;
- the whole conversation, oldest first: the newest turns whole, older ones shortened, the oldest
  in a line each, so it always fits;
- the code: what each reply changed (story 309's checkpoints), the folder's uncommitted changes
  (every file, and the diff itself as far as it fits) and the latest commits.

`build` reads git, so the call keeps its answer until the chat or the repository changes
(`CallBrain`: chat.rev and the folder's git stamp).
"""

from __future__ import annotations

import logging
from pathlib import Path

from codoh.engine import git

log = logging.getLogger(__name__)

BUDGET = 30_000  # characters for the conversation
DIFF_CHARS = 8_000  # of the uncommitted diff itself
WHOLE = 6  # the newest turns, whole (a turn: what the user said and all that came after it)
SHORT = 600  # an older reply, shortened to this
LINE = 140  # the oldest, a line each
FILES = 60  # changed files listed
READ_CHARS = 12_000  # a file read on the call (`read`)


def _clip(text: str, chars: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= chars else f"{text[: chars - 1]}…"


def _settings(data: dict, task: dict, by) -> list[str]:
    where = data.get("where") or "local"
    lines = [
        f'Chat: "{data.get("title") or "a new chat"}", in the folder {data.get("folder", "")}.',
        f"Agent: {by}; model {data.get('model') or 'its default'}; mode "
        f"{data.get('mode') or 'ask'}; effort {data.get('effort') or 'its default'}; runs "
        f"{'in the cloud' if where == 'cloud' else 'here' if where == 'local' else where}.",
    ]
    if task.get("agent"):
        lines.append(
            f"Cloud task: {task.get('state', '')} on branch {task.get('branch', '')}"
            f"{', ' + task['stat'] if task.get('stat') else ''}; its page {task.get('url', '')}."
        )
    return lines


def now(chat, seconds: float) -> str:
    waiting = [i for i in chat.items if i.get("kind") == "approval" and i.get("state") == "waiting"]
    if waiting:
        ask = waiting[-1]
        return f"Now: waiting for the user to allow or answer: {_clip(ask.get('title'), 200)}."
    if chat.running:
        return f"Now: working for {round(seconds)} s: {chat.status or 'thinking'}."
    return "Now: done; waiting for the user's next message."


def _item(item: dict, chars: int) -> str:
    """One thing in the chat as a line or a paragraph (`chars`: the most of its words)."""
    kind = item.get("kind")
    if kind == "user":
        react = f" [the agent reacted: {item['react']}]" if item.get("react") else ""
        return f"User: {_clip(item.get('text'), max(chars, 400))}{react}"
    if kind == "assistant":
        from codoh.engine.report import speaker

        react = f" [the user reacted: {item['react']}]" if item.get("react") else ""
        return f"{speaker(item)}: {_clip(item.get('text'), chars)}{react}"
    if kind == "tool":
        state = item.get("status") or ""
        return f"  - step: {_clip(item.get('title'), 160)}{f' ({state})' if state else ''}"
    if kind == "approval":
        what = _clip(item.get("title") or item.get("tool"), 160)
        return f"  - asked to allow: {what} ({item.get('state', '')})"
    if kind == "changes":
        plus, minus = item.get("added", 0), item.get("removed", 0)
        return f"  - that reply changed {item.get('files', 0)} files (+{plus} −{minus})"
    if kind == "step":
        what = _clip(item.get("summary") or item.get("task"), 200)
        name, state = item.get("name", ""), item.get("state", "")
        return f"  - step {item.get('n', '')}: {name} ({state}) {what}"
    if kind == "cloud":
        return f"  - cloud task: {item.get('state', '')}, {item.get('stat', '')}"
    if kind == "thread" and item.get("talk"):  # a box below an answer
        said = [f"{t.get('who')}: {_clip(t.get('text'), 200)}" for t in item["talk"][-4:]]
        return f"  (beside the chat, about “{_clip(item.get('quote'), 80)}”: {' / '.join(said)})"
    if kind in ("note", "error", "side"):
        return f"  ({kind}: {_clip(item.get('text'), 300)})"
    if kind == "done" and item.get("seconds"):
        return f"  (reply done in {round(item['seconds'])} s)"
    return ""


def conversation(items: list[dict], budget: int = BUDGET) -> str:
    """The chat's turns, oldest first, within `budget` characters: the newest whole."""
    turns: list[list[dict]] = []
    for item in items:
        if item.get("kind") == "user" or not turns:
            turns.append([])
        turns[-1].append(item)
    out: list[str] = []
    used = 0
    for age, turn in enumerate(reversed(turns)):
        # whole, but one huge reply never takes more than half the budget
        chars = budget // 2 if age < WHOLE else SHORT if age < WHOLE * 3 else LINE
        lines = [line for line in (_item(i, chars) for i in turn) if line]
        if age >= WHOLE * 3:  # the oldest: the user's words and the reply's first line
            lines = lines[:2]
        text = "\n".join(lines)
        if used + len(text) > budget and age >= 1:
            first = [line for line in (_item(i, LINE) for i in turns[0][:2]) if line]
            skipped = len(turns) - age - 1
            out.append("\n".join(first) + (f"\n(… {skipped} earlier turns …)" if skipped else ""))
            break
        out.append(text)
        used += len(text) + 1
    return "\n\n".join(reversed(out))


def since(chat, rev: int, chars: int, skip: tuple = ()) -> str:
    """What was added or went on in the chat after `rev`, as lines: the newest that fit.
    `skip`: kinds of items that aren't told."""
    lines: list[str] = []
    for item in reversed(chat.items):
        if item.get("rev", 0) <= rev or item.get("kind") in skip:
            continue
        line = _item(item, 1500)
        chars -= len(line)
        if line and chars > 0:
            lines.append(line)
        if chars <= 0:
            break
    return "\n".join(reversed(lines))


def _code(folder: Path, records: list[dict]) -> list[str]:
    """What the replies changed, the uncommitted changes and the latest commits."""
    from codoh.engine import checkpoints, whose

    lines: list[str] = []
    for record in [r for r in records if r.get("after")][-5:]:
        try:
            files = checkpoints.changed(folder, record["before"], record["after"])
            verdict = whose.of_record(record) or (lambda path: whose.OWN)
            files = [f for f in files if verdict(f["path"]) in (whose.OWN, whose.SHARED)]
        except Exception:
            continue
        if files:
            said = _clip(record.get("user"), 80)
            names = ", ".join(f"{f['path']} (+{f['added']} −{f['removed']})" for f in files[:12])
            lines.append(f'The reply to "{said}" changed: {names}')
    if git.git_dir(git.top(folder)) is None:
        return lines
    status = git._git(folder, "status", "--porcelain=v1", "-uall") or ""
    changed = [git.named(line[3:]) for line in status.splitlines() if line.strip()]
    if changed:
        more = f" and {len(changed) - FILES} more" if len(changed) > FILES else ""
        lines.append(f"Uncommitted now: {', '.join(changed[:FILES])}{more}.")
        diff = git._git(folder, "diff", "HEAD", "--stat") or ""
        if diff.strip():
            lines.append(diff.strip()[-1500:])
        patch = git._git(folder, "diff", "HEAD", "--unified=2") or ""
        if patch.strip():
            cut = "\n[… the rest of the diff is cut …]" if len(patch) > DIFF_CHARS else ""
            lines.append(f"The uncommitted diff:\n{patch[:DIFF_CHARS]}{cut}")
    else:
        lines.append("Nothing uncommitted.")
    log_ = git._git(folder, "log", "--oneline", "-5") or ""
    if log_.strip():
        lines.append(f"Latest commits:\n{log_.strip()}")
    return lines


def build(chat, by: str, now_seconds: float, budget: int = BUDGET) -> str:
    """Everything the call's AI should know about `chat` (a manager Chat)."""
    with chat.lock:
        data = dict(chat.data)
        items = [dict(i) for i in chat.items]
        records = [dict(r) for r in data.get("checkpoints") or []]
        head = _settings(data, dict(data.get("cloud") or {}), by) + [now(chat, now_seconds)]
    talk = conversation(items, budget)
    try:
        code = _code(Path(str(data.get("folder") or "")), records)
    except Exception:
        log.debug("Couldn't read the chat's code for a call", exc_info=True)
        code = []
    parts = ["\n".join(head), f"The conversation so far:\n{talk or '(nothing yet)'}"]
    if code:
        parts.append("The code:\n" + "\n".join(code))
    return "\n\n".join(parts)


def read(folder: str | Path, path: str) -> str:
    """A file of the chat's folder for the call (`read | <file>`), or why not."""
    from fnmatch import fnmatch

    from codoh.engine import workspace
    from codoh.engine.gitops import SECRETS

    base, name = Path(str(folder or "")), str(path or "").strip().strip("\"'`")
    found = workspace.read_file_preview(base, name)
    if not found["ok"]:  # git's names begin at the repository's top
        found = workspace.read_file_preview(git.top(base), name)
    if not found["ok"]:
        return f"There's no file {path} in the chat's folder."
    if any(fnmatch(found["name"].lower(), pattern.lower()) for pattern in SECRETS):
        return f"{found['name']} holds keys: it isn't read on a call."
    if found["binary"]:
        return f"{found['path']} isn't a text."
    text = "\n".join(found["lines"])
    cut = "\n[… cut …]" if len(text) > READ_CHARS else ""
    return f"{found['path']}:\n{text[:READ_CHARS]}{cut}"
