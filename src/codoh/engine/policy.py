"""Git attribution hygiene & enterprise managed policy controls for Codoh.

1. **Git Attribution & Commit Conventions**:
   - Automatic stripping of ``Co-Authored-By:`` trailers from commit messages and PR bodies.
   - Optional Conventional Commits validation (``feat|fix|chore|docs|refactor|test|perf|ci``).
2. **Enterprise Managed Policy** (``policy.json`` & Windows Registry):
   - Reads read-only admin policies from ``<app_dir>/policy.json``,
     ``%PROGRAMDATA%/Codoh/policy.json`` (or ``/etc/codoh/policy.json``), and Windows Registry
     ``HKLM\\Software\\Policies\\Codoh`` / ``HKCU\\Software\\Policies\\Codoh``.
   - Locks high-privilege capabilities (``disallow_full_access``, ``disallow_cloud``,
     ``disallow_phone_terminal``, ``disallow_mods``, ``force_strip_co_author``,
     ``commit_convention``).
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
from pathlib import Path

from abdoh_core.files import read_text, write_atomic
from codoh.engine import prs

log = logging.getLogger(__name__)

_CONVENTIONAL_RE = re.compile(
    r"^(feat|fix|chore|docs|refactor|test|perf|ci|build|style|revert)"
    r"(\([a-zA-Z0-9._/-]+\))?!?: .+"
)

POLICY_KEYS = {
    "disallow_full_access": bool,
    "disallow_cloud": bool,
    "disallow_phone_terminal": bool,
    "disallow_mods": bool,
    "force_strip_co_author": bool,
    "commit_convention": str,  # "" | "none" | "conventional"
    "organization": str,
}


def _git_prefs_path(app_dir: str | Path) -> Path:
    return Path(app_dir) / "git_conventions.json"


def load_git_conventions(app_dir: str | Path) -> dict:
    """Load user-level git attribution & commit conventions (merged with managed policy)."""
    base = {"strip_co_author": False, "commit_convention": "none"}
    p = _git_prefs_path(app_dir)
    if p.is_file():
        try:
            raw = json.loads(read_text(p))
            if isinstance(raw, dict):
                base["strip_co_author"] = bool(raw.get("strip_co_author", False))
                conv = str(raw.get("commit_convention") or "none").strip().lower()
                base["commit_convention"] = conv if conv in ("none", "conventional") else "none"
        except (OSError, ValueError):
            pass
    pol = load_policy(app_dir)
    if pol.get("force_strip_co_author"):
        base["strip_co_author"] = True
    if pol.get("commit_convention") in ("none", "conventional"):
        base["commit_convention"] = pol["commit_convention"]
    return base


def save_git_conventions(app_dir: str | Path, patch: dict) -> dict:
    pol = load_policy(app_dir)
    cur = load_git_conventions(app_dir)
    locked = []
    if "strip_co_author" in patch:
        if pol.get("force_strip_co_author") and not patch["strip_co_author"]:
            locked.append("strip_co_author")
        else:
            cur["strip_co_author"] = bool(patch["strip_co_author"])
    if "commit_convention" in patch:
        if pol.get("commit_convention"):
            locked.append("commit_convention")
        else:
            val = str(patch["commit_convention"] or "none").strip().lower()
            cur["commit_convention"] = val if val in ("none", "conventional") else "none"
    p = _git_prefs_path(app_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(p, json.dumps(cur, indent=2) + "\n")
    return {"ok": True, "conventions": cur, "locked": locked}


def sanitize_commit_message(
    message: str,
    *,
    strip_co_author: bool = False,
    commit_convention: str = "none",
) -> dict:
    """Apply attribution stripping and optional Conventional Commit validation."""
    text = prs.strip_co_authors(message) if strip_co_author else str(message or "").strip()
    if not text:
        return {"ok": False, "error": "Commit message cannot be empty.", "message": ""}
    if commit_convention == "conventional":
        first = text.splitlines()[0].strip()
        if not _CONVENTIONAL_RE.match(first):
            return {
                "ok": False,
                "error": (
                    "Commit message must follow Conventional Commits "
                    "(e.g. 'feat(ui): add dark mode')."
                ),
                "message": text,
            }
    return {"ok": True, "message": text}


def _read_json_policy(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        raw = json.loads(read_text(path))
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def _read_windows_registry_policy() -> dict:
    if sys.platform != "win32":
        return {}
    try:
        import winreg
    except ImportError:
        return {}
    found: dict = {}
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, r"Software\Policies\Codoh") as key:
                for name, kind in POLICY_KEYS.items():
                    try:
                        val, _ = winreg.QueryValueEx(key, name)
                        found[name] = bool(val) if kind is bool else str(val)
                    except OSError:
                        continue
        except OSError:
            continue
    return found


def load_policy(
    app_dir: str | Path,
    *,
    system_path: Path | None = None,
    registry_reader=_read_windows_registry_policy,
) -> dict:
    """Load merged read-only enterprise policy (lowest -> highest precedence: app, system, reg)."""
    merged: dict = {k: (False if t is bool else "") for k, t in POLICY_KEYS.items()}
    sources: list[str] = []

    if system_path is None:
        if sys.platform == "win32":
            prog = Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData"))
            sys_file = prog / "Codoh" / "policy.json"
        else:
            sys_file = Path("/etc/codoh/policy.json")
    else:
        sys_file = Path(system_path)

    candidates = [
        ("app", Path(app_dir) / "policy.json"),
        ("system", sys_file),
    ]
    for label, path in candidates:
        data = _read_json_policy(path)
        if data:
            sources.append(f"{label}:{path}")
            for key, kind in POLICY_KEYS.items():
                if key in data:
                    merged[key] = bool(data[key]) if kind is bool else str(data[key] or "").strip()

    reg = registry_reader() if registry_reader is not None else {}
    if reg:
        sources.append("registry:Software\\Policies\\Codoh")
        for key, kind in POLICY_KEYS.items():
            if key in reg:
                merged[key] = bool(reg[key]) if kind is bool else str(reg[key] or "").strip()

    locked_fields = [k for k, v in merged.items() if k != "organization" and bool(v)]
    return {
        "ok": True,
        "managed": bool(sources),
        "sources": sources,
        "locked": locked_fields,
        **merged,
    }


def is_mode_allowed(mode: str, policy: dict) -> tuple[bool, str]:
    """Check whether ``mode`` is permitted by the active managed policy."""
    if str(mode or "").strip() == "full" and policy.get("disallow_full_access"):
        return False, "Full access mode is disabled by organization policy."
    return True, ""


def apply_policy_to_settings(patch: dict, policy: dict) -> tuple[dict, list[str]]:
    """Strip any setting changes blocked by managed policy and report rejected keys."""
    allowed = dict(patch or {})
    blocked: list[str] = []
    if policy.get("disallow_full_access") and allowed.get("default_mode") == "full":
        allowed.pop("default_mode", None)
        blocked.append("default_mode")
    if policy.get("disallow_cloud") and allowed.get("run_where") in ("cloud", "auto"):
        allowed["run_where"] = "local"
        blocked.append("run_where")
    if policy.get("disallow_phone_terminal") and allowed.get("phone_terminal"):
        allowed["phone_terminal"] = False
        blocked.append("phone_terminal")
    return allowed, blocked
