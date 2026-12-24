"""The agent's own slash commands and skills, for Codoh's `/` menu (ABDOH_EPIC_24.md, story 306).

Each agent says what it has in its own way: Claude Code in its `initialize` answer, Antigravity
(and OpenCode) with ACP's `available_commands_update`, Codex with `skills/list`. They all become
the same list: {"name", "about", "hint", "group", "insert"}. `insert` is what goes in the box
("/review ", or "$skill " for a Codex skill). Codoh's own commands (/context, /compact, ...) are
the page's: a command of the agent's with the same name is left out.
"""

from __future__ import annotations

# Codoh runs these itself, for every agent: the agent's own are left out of its list.
CODOH = ("context", "compact", "usage", "clear", "fork", "model", "effort", "mode", "skills",
         "spending")  # fmt: skip
# Claude Code's commands that only work in its terminal, or are about its own window, or that
# Codoh does its own way (story 306: "leave out the ones that only work in its terminal UI").
CLAUDE_TERMINAL = frozenset({
    "config", "settings", "color", "focus", "heapdump", "mcp", "import", "rename", "name",
    "agents", "extra-usage", "usage-credits", "list-agents", "peers", "team-onboarding",
    "autocompact", "fast", "output-style", "reload-plugins", "auto-mode-setup", "cost", "stats",
    "reset", "new", "login", "logout", "doctor", "ide", "terminal-setup", "vim", "theme", "exit",
    "quit", "resume", "status", "help", "permissions", "hooks", "memory", "add-dir", "bug",
    "feedback", "upgrade", "install-github-app", "privacy-settings", "release-notes", "export",
    "statusline", "debug", "workflow-launch-exec",
})  # fmt: skip
GROUPS = ("Built in", "This project", "Your skills", "Plugins", "Skills")
ABOUT = 110  # the most of a description shown


def _about(text) -> str:
    """The first sentence, short."""
    words = " ".join(str(text or "").split())
    for end in (". ", " — ", "; "):
        cut = words.find(end)
        if 0 < cut < ABOUT:
            words = words[: cut + (1 if end == ". " else 0)]
            break
    return words if len(words) <= ABOUT else words[: ABOUT - 1].rsplit(" ", 1)[0] + "…"


def _sorted(found: list[dict]) -> list[dict]:
    order = {g: i for i, g in enumerate(GROUPS)}
    return sorted(found, key=lambda c: (order.get(c["group"], len(GROUPS)), c["name"]))


def _kept(name: str, own: set[str], taken: set[str]) -> bool:
    return bool(name) and name not in CODOH and name not in own and name not in taken


def from_claude(init: dict) -> list[dict]:
    """Claude Code's commands and skills from its initialize answer (Claude Code 2.1)."""
    found: list[dict] = []
    taken: set[str] = set()
    for c in init.get("commands") or []:
        if not isinstance(c, dict):
            continue
        name = str(c.get("name") or "").strip().lstrip("/")
        aliases = {str(a) for a in c.get("aliases") or []}
        about = str(c.get("menuDescription") or c.get("description") or "")
        if (name.startswith("_") or about.startswith(("(removed)", "Renamed to"))
                or aliases & set(CODOH)
                or not _kept(name, set(CLAUDE_TERMINAL), taken)):  # fmt: skip
            continue
        source = str(c.get("source") or "")
        if c.get("builtin"):
            group = "Built in"
        elif source == "project" or source == "projectSettings":
            group = "This project"
        elif source in ("user", "userSettings"):
            group = "Your skills"
        elif ":" in name or source in ("plugin", "synced", "marketplace"):
            group = "Plugins"
        else:
            group = "Skills"
        taken.add(name)
        found.append({"name": name, "about": _about(about), "group": group,
                      "hint": str(c.get("argumentHint") or "")[:60],
                      "insert": f"/{name} "})  # fmt: skip
    return _sorted(found)


def from_acp(update: dict) -> list[dict]:
    """ACP's available_commands_update (Antigravity, OpenCode)."""
    found: list[dict] = []
    taken: set[str] = set()
    for c in update.get("availableCommands") or []:
        if not isinstance(c, dict):
            continue
        name = str(c.get("name") or "").strip().lstrip("/")
        if not _kept(name, set(), taken):
            continue
        taken.add(name)
        hint = (c.get("input") or {}).get("hint") if isinstance(c.get("input"), dict) else ""
        found.append({"name": name, "about": _about(c.get("description")), "group": "Built in",
                      "hint": str(hint or "")[:60], "insert": f"/{name} "})  # fmt: skip
    return _sorted(found)


def from_codex(answer: dict) -> list[dict]:
    """Codex's skills (`skills/list`): used by naming them with $ in the message."""
    found: list[dict] = []
    taken: set[str] = set()
    for entry in (answer or {}).get("data") or []:
        for s in (entry or {}).get("skills") or [] if isinstance(entry, dict) else []:
            if not isinstance(s, dict) or not s.get("enabled", True):
                continue
            name = str(s.get("name") or "").strip()
            if not name or name in taken:
                continue
            taken.add(name)
            scope = str(s.get("scope") or "")
            group = {"repo": "This project", "user": "Your skills"}.get(scope, "Skills")
            about = s.get("shortDescription") or s.get("short_description") or s.get(
                "description")  # fmt: skip
            found.append({"name": name, "about": _about(about), "group": group, "hint": "",
                          "insert": f"${name} "})  # fmt: skip
    return _sorted(found)
