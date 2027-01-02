"""What Codoh may not do here, and how commits are written.

The rules are for a team's computers: `policy.json` in %PROGRAMDATA%\\Codoh (on other systems
/etc/codoh), the registry (Software\\Policies\\Codoh, which group policy fills), or Codoh's own
folder. Codoh only reads them. They're looked up each time something they're about happens, so a
new rule holds at once. They keep Codoh itself to them, not somebody who wants around them: on a
computer you run as you like, you can change them too.

How commits are written is the user's own choice, unless a rule says it.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
from pathlib import Path

from abdoh_core.files import read_text, write_atomic

log = logging.getLogger(__name__)

LOCKS = ("disallow_full_access", "disallow_cloud", "disallow_phone_terminal", "disallow_mods")
POLICY_KEYS = {
    **dict.fromkeys(LOCKS, bool),
    "force_strip_co_author": bool,
    "commit_convention": str,  # "" (the user's choice), "none" or "conventional"
    "organization": str,
}
STYLES = ("none", "conventional")
REGISTRY = r"Software\Policies\Codoh"
UNREADABLE = "{path} can't be read, so everything it could forbid is off until it's put right."

NO_FULL = "Full access is off on this computer: a rule of {who}."
NO_CLOUD = "The cloud is off on this computer: a rule of {who}."
NO_MODS = "Changing Codoh with mods is off on this computer: a rule of {who}."
NO_TERMINAL = "The terminal on phones is off on this computer: a rule of {who}."

_CONVENTIONAL = re.compile(
    r"(feat|fix|chore|docs|refactor|test|perf|ci|build|style|revert)(\([^()\s]+\))?!?: \S"
)
_GITS_OWN = re.compile(r"(Merge |Revert \"|fixup! |squash! )")  # git writes these itself
NOT_CONVENTIONAL = (
    "This project's commits start with their kind, like “feat: add dark mode” or "
    "“fix(ui): wrap long links”. Change the first line, or the rule under Tools, Commits and rules."
)


# ----- the rules -----


def _flag(value) -> bool:
    """On or off, also as the registry or a hand-written file says it ("0", "false")."""
    return str(value or "").strip().lower() not in ("", "0", "false", "no", "off")


def _taken(raw: dict) -> dict:
    found = {k: _flag(raw[k]) if kind is bool else str(raw[k] or "").strip()
             for k, kind in POLICY_KEYS.items() if k in raw}  # fmt: skip
    if found.get("commit_convention", "") not in ("", *STYLES):
        found.pop("commit_convention")
    return found


def _registry() -> dict:
    if sys.platform != "win32":
        return {}
    import winreg

    found: dict = {}
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):  # the computer's wins
        try:
            with winreg.OpenKey(hive, REGISTRY) as key:
                for name in POLICY_KEYS:
                    try:
                        found[name] = winreg.QueryValueEx(key, name)[0]
                    except OSError:
                        continue
        except OSError:
            continue
    return found


def system_file() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("PROGRAMDATA") or r"C:\ProgramData") / "Codoh" / "policy.json"
    return Path("/etc/codoh/policy.json")


def load_policy(app_dir: str | Path, *, system_path: Path | None = None, registry=None) -> dict:
    """The rules that hold now: {organization, disallow_..., sources, problems}. A later place
    wins: Codoh's folder, the computer's file, the registry. A file that's there but can't be
    read forbids everything: a typo mustn't quietly take the rules away."""
    rules: dict = {k: False if kind is bool else "" for k, kind in POLICY_KEYS.items()}
    sources: list[str] = []
    problems: list[str] = []
    for path in (Path(app_dir) / "policy.json", Path(system_path or system_file())):
        if not path.is_file():
            continue
        sources.append(str(path))
        try:
            raw = json.loads(read_text(path))
            if not isinstance(raw, dict):
                raise ValueError("not an object")
        except (OSError, ValueError) as e:
            log.warning("Codoh: the rules in %s can't be read: %s", path, e)
            problems.append(UNREADABLE.format(path=path))
            raw = dict.fromkeys(LOCKS, True)
        rules.update(_taken(raw))
    if raw := (_registry if registry is None else registry)():
        sources.append(f"Registry: {REGISTRY}")
        rules.update(_taken(raw))
    return {**rules, "sources": sources, "problems": problems}


def _by(words: str, rules: dict) -> str:
    return words.format(who=rules.get("organization") or "whoever looks after it")


def mode_why_not(mode: str, rules: dict) -> str:
    return _by(NO_FULL, rules) if mode == "full" and rules["disallow_full_access"] else ""


def cloud_why_not(rules: dict) -> str:
    return _by(NO_CLOUD, rules) if rules["disallow_cloud"] else ""


def mods_why_not(app_dir: str | Path) -> str:
    rules = load_policy(app_dir)
    return _by(NO_MODS, rules) if rules["disallow_mods"] else ""


def phone_terminal(cfg) -> bool:
    """Phones may use a terminal here: switched on, and no rule against it."""
    on = bool(getattr(cfg, "phone_terminal", False))
    return on and not load_policy(cfg.app_dir)["disallow_phone_terminal"]


def forbidden(app_dir: str | Path) -> list[str]:
    """What the pages leave out: "full", "cloud", "terminal", "mods"."""
    rules = load_policy(app_dir)
    names = dict(zip(LOCKS, ("full", "cloud", "terminal", "mods"), strict=True))
    return [name for key, name in names.items() if rules[key]]


def refused_settings(patch: dict, app_dir: str | Path) -> dict[str, str]:
    """Which changed settings the rules are against, and why."""
    wanted = {
        "default_mode": patch.get("default_mode") == "full",
        "run_where": patch.get("run_where") in ("cloud", "auto"),
        "phone_terminal": bool(patch.get("phone_terminal")),
    }
    if not any(wanted.values()):
        return {}
    rules = load_policy(app_dir)
    why = {
        "default_mode": mode_why_not("full", rules),
        "run_where": cloud_why_not(rules),
        "phone_terminal": _by(NO_TERMINAL, rules) if rules["disallow_phone_terminal"] else "",
    }
    return {key: why[key] for key, asked in wanted.items() if asked and why[key]}


# ----- how commits are written -----


def _own_file(app_dir: str | Path) -> Path:
    return Path(app_dir) / "git_conventions.json"


def _own(app_dir: str | Path) -> dict:
    try:
        raw = json.loads(read_text(_own_file(app_dir)))
    except (OSError, ValueError):
        raw = {}
    raw = raw if isinstance(raw, dict) else {}
    style = raw.get("commit_convention")
    return {
        "strip_co_author": raw.get("strip_co_author") is True,
        "commit_convention": style if style in STYLES else "none",
    }


def conventions(app_dir: str | Path, rules: dict | None = None) -> dict:
    """{strip_co_author, commit_convention}: the user's own, and what a rule says over them."""
    own, rules = _own(app_dir), rules or load_policy(app_dir)
    return {
        "strip_co_author": own["strip_co_author"] or rules["force_strip_co_author"],
        "commit_convention": rules["commit_convention"] or own["commit_convention"],
    }


def save_conventions(app_dir: str | Path, patch: dict) -> dict:
    """Only the user's own choice is kept, never what a rule says just now."""
    patch = patch if isinstance(patch, dict) else {}
    own = _own(app_dir)
    if "strip_co_author" in patch:
        own["strip_co_author"] = bool(patch["strip_co_author"])
    if patch.get("commit_convention") in STYLES:
        own["commit_convention"] = patch["commit_convention"]
    path = _own_file(app_dir)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(path, json.dumps(own, indent=2) + "\n")
    except OSError as e:
        return {"ok": False, "error": f"Couldn't keep it: {e}"}
    return status(app_dir)


def status(app_dir: str | Path) -> dict:
    """For Tools, Commits and rules."""
    rules = load_policy(app_dir)
    return {"ok": True, "policy": rules, "conventions": conventions(app_dir, rules)}


def style_why_not(message: str, style: str) -> str:
    first = str(message or "").strip().split("\n")[0]
    if style != "conventional" or _CONVENTIONAL.match(first) or _GITS_OWN.match(first):
        return ""
    return NOT_CONVENTIONAL
