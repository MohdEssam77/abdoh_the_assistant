"""SSH remote host & worktree execution for Codoh (uses system ``ssh``, zero extra deps).

Lets developers connect to a Linux VPS or remote dev box over SSH, inspect repositories, create or
remove remote Git worktrees, and run commands directly on the remote host without needing a full
desktop installation there.
"""

from __future__ import annotations

import json
import logging
import re
import shlex
import shutil
import subprocess
import uuid
from pathlib import Path

from abdoh_core.files import read_text, write_atomic
from abdoh_core.proc import NO_WINDOW

log = logging.getLogger(__name__)

SSH_TIMEOUT = 25
_HOST_RE = re.compile(r"^[A-Za-z0-9._@:-]{1,120}$")
_BRANCH_RE = re.compile(r"^[A-Za-z0-9._/-]{1,80}$")


def _store_path(app_dir: str | Path) -> Path:
    return Path(app_dir) / "ssh_hosts.json"


def _load(app_dir: str | Path) -> list[dict]:
    p = _store_path(app_dir)
    if not p.is_file():
        return []
    try:
        rows = json.loads(read_text(p))
        return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    except (OSError, ValueError):
        return []


def _save(app_dir: str | Path, rows: list[dict]) -> None:
    p = _store_path(app_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(p, json.dumps(rows, indent=2) + "\n")


def list_hosts(app_dir: str | Path) -> list[dict]:
    return _load(app_dir)


def save_host(
    app_dir: str | Path,
    *,
    name: str,
    target: str,
    port: int = 22,
    identity_file: str = "",
    root_dir: str = "~",
    host_id: str = "",
) -> dict:
    label = str(name or "").strip()[:50]
    dest = str(target or "").strip()
    if not label or not _HOST_RE.match(dest):
        return {"ok": False, "error": "Provide a valid label and SSH target (e.g. user@host)."}
    pnum = max(1, min(65535, int(port or 22)))
    hid = str(host_id or "").strip() or f"ssh-{uuid.uuid4().hex[:6]}"
    entry = {
        "id": hid,
        "name": label,
        "target": dest,
        "port": pnum,
        "identity_file": str(identity_file or "").strip(),
        "root_dir": str(root_dir or "~").strip(),
    }
    rows = [r for r in _load(app_dir) if r.get("id") != hid]
    rows.append(entry)
    _save(app_dir, rows)
    return {"ok": True, "host": entry, "hosts": rows}


def delete_host(app_dir: str | Path, host_id: str) -> dict:
    rows = _load(app_dir)
    kept = [r for r in rows if r.get("id") != host_id]
    _save(app_dir, kept)
    return {"ok": True, "removed": len(kept) != len(rows), "hosts": kept}


def _ssh_argv(host: dict, remote_cmd: str, *, which=shutil.which) -> list[str] | None:
    exe = which("ssh")
    if not exe:
        return None
    argv = [
        exe,
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=10",
        "-p",
        str(int(host.get("port") or 22)),
    ]
    if host.get("identity_file"):
        argv.extend(["-i", str(host["identity_file"])])
    argv.extend([str(host["target"]), remote_cmd])
    return argv


def run_remote(
    host: dict,
    remote_cmd: str,
    *,
    timeout: int = SSH_TIMEOUT,
    runner=subprocess.run,
    which=shutil.which,
) -> dict:
    """Execute ``remote_cmd`` on ``host`` via system ``ssh``."""
    argv = _ssh_argv(host, remote_cmd, which=which)
    if argv is None:
        return {"ok": False, "error": "OpenSSH client (`ssh`) isn't installed."}
    try:
        done = runner(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=NO_WINDOW,
        )
        return {
            "ok": done.returncode == 0,
            "exit_code": int(done.returncode),
            "stdout": done.stdout or "",
            "stderr": done.stderr or "",
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "exit_code": -1, "stdout": "", "stderr": "SSH command timed out."}
    except OSError as exc:
        return {"ok": False, "exit_code": -1, "stdout": "", "stderr": str(exc)}


def test_connection(host: dict, **kw) -> dict:
    res = run_remote(host, "uname -s && hostname", **kw)
    if not res.get("ok"):
        return {"ok": False, "error": res.get("stderr") or res.get("error") or "SSH failed."}
    lines = [line.strip() for line in res["stdout"].splitlines() if line.strip()]
    return {
        "ok": True,
        "os": lines[0] if lines else "",
        "hostname": lines[1] if len(lines) > 1 else "",
    }


def create_remote_worktree(
    host: dict,
    repo_path: str,
    branch: str,
    worktree_path: str = "",
    **kw,
) -> dict:
    """Create an isolated Git worktree on a remote SSH machine."""
    br = str(branch or "").strip()
    if not _BRANCH_RE.match(br) or ".." in br:
        return {"ok": False, "error": "Invalid branch name."}
    repo_q = shlex.quote(str(repo_path or "").strip())
    wt_dest = str(worktree_path or "").strip() or f"{repo_path.rstrip('/')}-{br.replace('/', '-')}"
    wt_q = shlex.quote(wt_dest)
    br_q = shlex.quote(br)
    cmd = f"git -C {repo_q} worktree add -b {br_q} {wt_q}"
    res = run_remote(host, cmd, **kw)
    if not res.get("ok"):
        return {
            "ok": False,
            "error": (res.get("stderr") or res.get("error") or "Worktree failed.").strip(),
        }
    return {"ok": True, "branch": br, "worktree_path": wt_dest, "output": res["stdout"].strip()}


def list_remote_worktrees(host: dict, repo_path: str, **kw) -> dict:
    repo_q = shlex.quote(str(repo_path or "").strip())
    res = run_remote(host, f"git -C {repo_q} worktree list --porcelain", **kw)
    if not res.get("ok"):
        return {"ok": False, "error": (res.get("stderr") or res.get("error") or "Failed.").strip()}
    items: list[dict] = []
    cur: dict = {}
    for line in res["stdout"].splitlines():
        if line.startswith("worktree "):
            if cur:
                items.append(cur)
            cur = {"path": line.split(" ", 1)[1].strip(), "branch": ""}
        elif line.startswith("branch "):
            cur["branch"] = line.split(" ", 1)[1].strip().removeprefix("refs/heads/")
    if cur:
        items.append(cur)
    return {"ok": True, "worktrees": items}
