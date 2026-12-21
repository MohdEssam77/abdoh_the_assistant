"""Skills: what each agent can be taught, and adding one (ABDOH_EPIC_24.md, story 308).

A skill is a folder with a SKILL.md (a name and a "use when..." on top, then the steps). Each
agent looks for them in its own places, for one project or for every project:

  Claude Code   <project>/.claude/skills/        ~/.claude/skills/
  Codex         <project>/.codex/skills/         ~/.codex/skills/
  Antigravity   <project>/.agents/skills/        ~/.gemini/config/skills/
  OpenCode      <project>/.opencode/skills/      ~/.config/opencode/skills/

Codoh writes a template and lists what's there; it never deletes one (that stays in the files).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

PLACES = {
    "claude": (".claude/skills", ".claude/skills"),
    "codex": (".codex/skills", ".codex/skills"),
    "antigravity": (".agents/skills", ".gemini/config/skills"),
    "opencode": (".opencode/skills", ".config/opencode/skills"),
}
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}[a-z0-9]$|^[a-z0-9]$")
BAD_NAME = "A skill's name is small letters, digits and dashes, like review-api."
USE_WHEN = 300  # the most of "use when..." kept
TEMPLATE = """---
name: {name}
description: {use_when}
---

# {title}

What to do, step by step, when this skill is used:

1. ...
2. ...

## Notes

- Commands to run, files to read, what to check before saying it's done.
"""


class SkillError(Exception):
    """A skill couldn't be added; the message is for people."""


def places(agent: str, project: str | Path, home: Path | None = None) -> list[dict]:
    """Where `agent` looks: [{"scope": "project" | "user", "path", "exists"}]."""
    found = PLACES.get(agent)
    if not found:
        return []
    home = Path.home() if home is None else Path(home)
    out = []
    if project:
        out.append({"scope": "project", "path": str(Path(project) / found[0])})
    out.append({"scope": "user", "path": str(home / found[1])})
    for p in out:
        p["exists"] = Path(p["path"]).is_dir()
    return out


def _front(text: str) -> dict:
    """The name and description on top of a SKILL.md."""
    m = re.match(r"\ufeff?---\s*\n(.*?)\n---", text, re.S)
    found: dict = {}
    if not m:
        return found
    lines = m.group(1).splitlines()
    for n, line in enumerate(lines):
        key, _, value = line.partition(":")
        key, value = key.strip(), value.strip()
        if key not in ("name", "description"):
            continue
        if value in (">", ">-", "|", "|-", ""):  # a folded block: the indented lines after
            more = []
            for nxt in lines[n + 1 :]:
                if nxt[:1] not in (" ", "\t"):
                    break
                more.append(nxt.strip())
            value = " ".join(more)
        if value.startswith('"'):
            try:
                value = json.loads(value)
            except ValueError:
                pass
        found[key] = str(value).strip("'\"")
    return found


def listed(agent: str, project: str | Path, home: Path | None = None) -> list[dict]:
    """The skills in the agent's places: [{"name", "about", "scope", "path"}]."""
    out = []
    for place in places(agent, project, home):
        folder = Path(place["path"])
        if not folder.is_dir():
            continue
        for skill in sorted(folder.glob("*/SKILL.md"))[:200]:
            try:
                front = _front(skill.read_text(encoding="utf-8", errors="replace")[:4000])
            except OSError:
                continue
            out.append({"name": front.get("name") or skill.parent.name,
                        "about": " ".join(front.get("description", "").split())[:200],
                        "scope": place["scope"], "path": str(skill)})  # fmt: skip
    return out


def add(agent: str, scope: str, project: str | Path, name: str, use_when: str,
        home: Path | None = None) -> Path:  # fmt: skip
    """Write a SKILL.md template; its path. Raises SkillError."""
    name = str(name or "").strip().lower()
    if not NAME.match(name):
        raise SkillError(BAD_NAME)
    use_when = " ".join(str(use_when or "").split())[:USE_WHEN]
    if not use_when:
        raise SkillError('Say when to use it: "Use when ...".')
    where = next((p for p in places(agent, project, home) if p["scope"] == scope), None)
    if where is None:
        raise SkillError("This agent has no place for skills there.")
    skill = Path(where["path"]) / name / "SKILL.md"
    if skill.exists():
        raise SkillError(f"There's already a skill called {name}: open it to change it.")
    skill.parent.mkdir(parents=True, exist_ok=True)
    text = TEMPLATE.format(name=name, use_when=json.dumps(use_when, ensure_ascii=False),
                           title=name.replace("-", " ").capitalize())  # fmt: skip
    skill.write_text(text, encoding="utf-8")
    return skill
