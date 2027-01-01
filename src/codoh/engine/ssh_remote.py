"""Computers you reach over SSH, with Windows' own `ssh` and the keys it uses: look whether one
answers, make a git worktree there, and open a terminal on it (your agents run in that, where
they're installed). Codoh itself keeps no password: a key with a passphrase needs the ssh agent.
"""

from __future__ import annotations

import json
import re
import shlex
import shutil
import subprocess
import threading
from pathlib import Path

from abdoh_core.files import read_saved, write_atomic
from abdoh_core.proc import NO_WINDOW
from codoh.engine.store import new_id

FILE = "ssh_hosts.json"
SECONDS = 30
# neither may start with "-": ssh and git would take it for an option
_TARGET_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._@:\[\]-]{0,119}$")
_BRANCH_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._/-]{0,79}$")
NO_SSH = "Windows' OpenSSH client isn't installed (Settings, System, Optional features)."
NEW_KEY = (
    "This computer hasn't been on {target} before. Open its terminal once: ssh shows its key there "
    "and asks whether you trust it."
)
NO_KEY = (
    "{target} didn't let you in. Codoh can't type a password here: set up a key for it, or open "
    "its terminal and sign in there."
)
_lock = threading.RLock()


def _write(app_dir: str | Path, rows: list[dict]) -> None:
    write_atomic(Path(app_dir) / FILE, json.dumps(rows, indent=2, ensure_ascii=False) + "\n")


def list_hosts(app_dir: str | Path) -> list[dict]:
    rows = read_saved(Path(app_dir) / FILE, [])
    return [r for r in rows if isinstance(r, dict) and r.get("target")
            ] if isinstance(rows, list) else []  # fmt: skip


def find(app_dir: str | Path, host_id: str) -> dict | None:
    return next((h for h in list_hosts(app_dir) if h["id"] == host_id), None)


def save_host(app_dir: str | Path, *, name: str = "", target: str, port: int | str = 22,
              identity_file: str = "", root_dir: str = "~", host_id: str = "") -> dict:  # fmt: skip
    """`target`: user@host, or a name from your ssh config. `root_dir`: where terminals start."""
    target = str(target or "").strip()
    if not _TARGET_RE.match(target):
        return {"ok": False, "error": "Enter it like you@host, or its name in your ssh config."}
    try:
        port = int(port or 22)
    except ValueError:
        port = 0
    if not 1 <= port <= 65535:
        return {"ok": False, "error": "The port is a number up to 65535 (usually 22)."}
    key = str(identity_file or "").strip().strip('"')
    if key and not Path(key).expanduser().is_file():
        return {"ok": False, "error": f"There's no key file {key}."}
    host = {"id": host_id or new_id(), "name": " ".join(str(name or "").split())[:50] or target,
            "target": target, "port": port, "identity_file": key,
            "root_dir": str(root_dir or "").strip() or "~"}  # fmt: skip
    with _lock:
        rows = [r for r in list_hosts(app_dir) if r["id"] != host["id"]]
        _write(app_dir, [*rows, host])
    return {"ok": True, "host": host, "hosts": [*rows, host]}


def delete_host(app_dir: str | Path, host_id: str) -> dict:
    with _lock:
        kept = [r for r in list_hosts(app_dir) if r["id"] != host_id]
        _write(app_dir, kept)
    return {"ok": True, "hosts": kept}


def _ssh(host: dict, *options: str, which=shutil.which) -> list[str]:
    """Raises OSError when there's no ssh."""
    exe = which("ssh")
    if not exe:
        raise OSError(NO_SSH)
    argv = [exe, *options]
    if int(host.get("port") or 22) != 22:  # else the ssh config's port for it stays
        argv += ["-p", str(host["port"])]
    if host.get("identity_file"):
        argv += ["-i", str(Path(host["identity_file"]).expanduser())]
    return [*argv, host["target"]]


def there(path: str) -> str:
    """A folder on that computer for its shell: quoted, but "~" still means your home there."""
    path = str(path or "").strip() or "~"
    if path == "~":
        return "~"
    return f"~/{shlex.quote(path[2:])}" if path.startswith("~/") else shlex.quote(path)


def terminal_command(host: dict, folder: str = "", which=shutil.which) -> list[str]:
    """What a terminal runs: your shell there, in `folder`. It may ask (a new key, a password)."""
    start = f'cd {there(folder or host.get("root_dir") or "~")} && exec "$SHELL" -l'
    return [*_ssh(host, "-t", which=which), start]


def run_remote(host: dict, command: str, *, timeout: int = SECONDS, runner=subprocess.run,
               which=shutil.which) -> dict:  # fmt: skip
    """{ok, stdout} or {ok: False, error}. It never waits for something to be typed."""
    try:
        argv = _ssh(host, "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", which=which)
        done = runner([*argv, command], capture_output=True, encoding="utf-8", errors="replace",
                      stdin=subprocess.DEVNULL, timeout=timeout,
                      creationflags=NO_WINDOW)  # fmt: skip
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"{host['target']} didn't answer in time."}
    except OSError as e:
        return {"ok": False, "error": str(e)}
    if done.returncode == 0:
        return {"ok": True, "stdout": done.stdout or ""}
    said = (done.stderr or "").strip()
    if "host key verification failed" in said.lower():
        return {"ok": False, "error": NEW_KEY.format(target=host["target"]), "ask": True}
    if "permission denied" in said.lower() and done.returncode == 255:
        return {"ok": False, "error": NO_KEY.format(target=host["target"]), "ask": True}
    return {"ok": False, "error": said[-600:] or f"It ended with {done.returncode}."}


def test_connection(host: dict, **kw) -> dict:
    found = run_remote(host, "uname -sn", **kw)
    if not found["ok"]:
        return found
    system, _, name = found["stdout"].strip().partition(" ")
    return {"ok": True, "os": system, "hostname": name}


def create_remote_worktree(host: dict, repo_path: str, branch: str, **kw) -> dict:
    """A new branch in a folder of its own next to the repository there."""
    repo, branch = str(repo_path or "").strip().rstrip("/"), str(branch or "").strip()
    if not repo or repo == "~":
        return {"ok": False, "error": "Enter the repository's folder there, like ~/app."}
    if not _BRANCH_RE.match(branch) or ".." in branch or branch.endswith(("/", ".lock")):
        return {"ok": False, "error": "That's no name for a branch."}
    path = f"{repo}-{branch.replace('/', '-')}"
    made = run_remote(
        host, f"git -C {there(repo)} worktree add -b {shlex.quote(branch)} {there(path)}", **kw
    )
    return {"ok": True, "branch": branch, "path": path} if made["ok"] else made


def list_remote_worktrees(host: dict, repo_path: str, **kw) -> dict:
    found = run_remote(host, f"git -C {there(repo_path)} worktree list --porcelain", **kw)
    if not found["ok"]:
        return found
    rows: list[dict] = []
    for line in found["stdout"].splitlines():
        word, _, rest = line.partition(" ")
        if word == "worktree":
            rows.append({"path": rest.strip(), "branch": ""})
        elif word == "branch" and rows:
            rows[-1]["branch"] = rest.strip().removeprefix("refs/heads/")
    return {"ok": True, "worktrees": rows}
