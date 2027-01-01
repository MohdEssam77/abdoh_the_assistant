"""Run buttons (story 311): the scripts a project has, found in its files, and the user's own.

Found: `package.json` scripts (run with the project's package manager), `pyproject.toml`
scripts, `Makefile` targets, and Django's `manage.py runserver`. The user's own (name, command,
an optional preview address) are kept in Codoh's store per folder: nothing is written into
the project.
"""

from __future__ import annotations

import json
import logging
import re
import tomllib
from pathlib import Path

from abdoh_core.files import read_text

log = logging.getLogger(__name__)

MOST = 40  # scripts listed from one file
NAME_CHARS = 40
COMMAND_CHARS = 400
# A Makefile target: "build:" or "run-dev: deps" (not "X := 1", not ".PHONY", not "%.o:")
_TARGET = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_.\-/]*)\s*:(?![=:])", re.M)
# A dev server's address in its output: "Local: http://localhost:5173/", "at http://127.0.0.1:8000/"
_ADDRESS = re.compile(r"https?://(?:localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1?\])(?::\d{2,5})"
                      r"(?:/[^\s\"'<>)\]]*)?", re.I)  # fmt: skip


def address_in(text: str) -> str:
    """The first local web address in a line of output ("" if none), as a browser opens it."""
    found = _ADDRESS.search(str(text or ""))
    if not found:
        return ""
    url = found.group(0).rstrip(".,;")
    return re.sub(r"//(?:0\.0\.0\.0|\[::1?\])", "//localhost", url)


def _package_manager(folder: Path) -> str:
    for lock, tool in (("pnpm-lock.yaml", "pnpm"), ("yarn.lock", "yarn"), ("bun.lockb", "bun"),
                       ("bun.lock", "bun")):  # fmt: skip
        if (folder / lock).is_file():
            return tool
    return "npm"


def _from_package(folder: Path) -> list[dict]:
    path = folder / "package.json"
    if not path.is_file():
        return []
    try:
        scripts = json.loads(read_text(path)).get("scripts") or {}
    except (OSError, ValueError, AttributeError):
        return []
    tool = _package_manager(folder)
    run = "yarn" if tool == "yarn" else f"{tool} run"
    return [{"name": str(name), "command": f"{run} {name}", "from": "package.json",
             "about": str(body)[:120]}
            for name, body in list(scripts.items())[:MOST] if isinstance(body, str)]  # fmt: skip


def _from_pyproject(folder: Path) -> list[dict]:
    path = folder / "pyproject.toml"
    if not path.is_file():
        return []
    try:
        data = tomllib.loads(read_text(path))
    except (OSError, ValueError):
        return []
    found = []
    for name, target in list(((data.get("project") or {}).get("scripts") or {}).items())[:MOST]:
        found.append({"name": str(name), "command": str(name), "from": "pyproject.toml",
                      "about": str(target)[:120]})  # fmt: skip
    poetry = ((data.get("tool") or {}).get("poetry") or {}).get("scripts") or {}
    for name, target in list(poetry.items())[:MOST]:
        found.append({"name": str(name), "command": f"poetry run {name}",
                      "from": "pyproject.toml", "about": str(target)[:120]})  # fmt: skip
    return found


def _from_makefile(folder: Path) -> list[dict]:
    path = next((folder / n for n in ("Makefile", "makefile", "GNUmakefile")
                 if (folder / n).is_file()), None)  # fmt: skip
    if path is None:
        return []
    try:
        text = read_text(path)
    except OSError:
        return []
    names: list[str] = []
    for name in _TARGET.findall(text):
        if name not in names and "%" not in name:
            names.append(name)
    return [{"name": n, "command": f"make {n}", "from": path.name, "about": ""}
            for n in names[:MOST]]  # fmt: skip


def _from_django(folder: Path) -> list[dict]:
    if not (folder / "manage.py").is_file():
        return []
    return [{"name": "runserver", "command": "python manage.py runserver", "from": "manage.py",
             "about": "Django's development server"}]  # fmt: skip


def _from_project_config(folder: Path) -> list[dict]:
    from codoh.engine import project_config

    cfg = project_config.load(folder)
    if not cfg.get("ok") or not cfg.get("found"):
        return []
    src = cfg.get("source") or "codoh.json"
    return [
        {
            "name": r["name"],
            "command": r["command"],
            "url": r.get("url") or "",
            "from": src,
            "about": r.get("about") or "",
        }
        for r in (cfg.get("runs") or [])
    ]


def found(folder: str | Path) -> list[dict]:
    """The project's scripts: [{name, command, from, about}], file by file."""
    root = Path(str(folder or ""))
    if not root.is_dir():
        return []
    out: list[dict] = []
    for finder in (
        _from_project_config,
        _from_package,
        _from_pyproject,
        _from_makefile,
        _from_django,
    ):
        try:
            out += finder(root)
        except Exception:  # a broken file never breaks the menu
            log.info(
                "Codoh: couldn't read %s's scripts in %s", finder.__name__, root, exc_info=True
            )
    return out


def own(raw: dict) -> dict | None:
    """One of the user's own, checked: {name, command, url} (None if it isn't one)."""
    if not isinstance(raw, dict):
        return None
    name = str(raw.get("name") or "").strip()[:NAME_CHARS]
    command = str(raw.get("command") or "").strip()[:COMMAND_CHARS]
    url = str(raw.get("url") or "").strip()
    if not name or not command or "\n" in command:
        return None
    if url and not re.match(r"^https?://", url, re.I):
        url = f"http://{url}"
    return {"name": name, "command": command, "url": url}
