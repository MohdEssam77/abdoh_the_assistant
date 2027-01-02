"""Pull requests and their checks, in the Changes panel: GitHub's through `gh`. On GitLab and
Bitbucket, or without `gh`, the site's own form opens, filled in. The project's template and its
conventions (`codoh.json`, like leaving out `Co-Authored-By`) are followed.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import quote, urlencode

from abdoh_core.files import read_text
from abdoh_core.proc import NO_WINDOW
from codoh.engine import git as codoh_git
from codoh.engine import project_config

log = logging.getLogger(__name__)

PR_TIMEOUT = 30
_CO_AUTHOR_RE = re.compile(r"(?im)^\s*Co-Authored-By:.*(?:\r?\n)?")
# https://host/owner/repo, ssh://git@host:22/owner/repo and git@host:owner/repo; GitLab's owner
# may be groups in groups. Who signs in ("token@") is left out.
_REMOTE_RE = re.compile(
    r"^(?:(?:https?|ssh)://)?(?:[^@/\s]+@)?(?P<host>[^/:@\s]+)(?::\d+(?=/))?[:/]/?"
    r"(?P<owner>[^\s]+)/(?P<repo>[^/\s]+?)(?:\.git)?/?$"
)
_SIGNED_IN = re.compile(r"^(https?://)[^@/\s]+@")
_BRANCH_RE = re.compile(r"^(?![-/.])(?!.*(?:\.\.|@\{|//))[^\s~^:?*\[\\\x00-\x1f]+$")
_TEMPLATE_PATHS = (
    ".github/pull_request_template.md",
    ".github/PULL_REQUEST_TEMPLATE.md",
    "docs/pull_request_template.md",
    "PULL_REQUEST_TEMPLATE.md",
)


def branch_ok(name: str) -> bool:
    """A branch's name git takes, and that can't be read as one of git's options: a project's
    codoh.json may come from anybody."""
    return bool(_BRANCH_RE.match(str(name or "")))


def parse_remote(url: str) -> dict:
    """Identify host, provider (github|gitlab|bitbucket|other), owner and repo from a git URL."""
    text = _SIGNED_IN.sub(r"\1", str(url or "").strip())
    m = _REMOTE_RE.search(text)
    if not m:
        return {"url": text, "host": "", "provider": "", "owner": "", "repo": ""}
    host = m.group("host").lower()
    if "github" in host:
        provider = "github"
    elif "gitlab" in host:
        provider = "gitlab"
    elif "bitbucket" in host:
        provider = "bitbucket"
    else:
        provider = "other"
    return {
        "url": text,
        "host": host,
        "provider": provider,
        "owner": m.group("owner"),
        "repo": m.group("repo"),
    }


def strip_co_authors(text: str) -> str:
    """Remove ``Co-Authored-By:`` attribution trailers from commit or PR text."""
    cleaned = _CO_AUTHOR_RE.sub("", str(text or ""))
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()


def read_template(folder: str | Path) -> str:
    """Read the project's PR template if present."""
    root = Path(str(folder or ""))
    cfg = project_config.load(root)
    custom = (cfg.get("conventions") or {}).get("pr_template") or ""
    paths = [custom, *_TEMPLATE_PATHS] if custom else list(_TEMPLATE_PATHS)
    for rel in paths:
        candidate = codoh_git.inside(root, rel) if rel else None
        if candidate is not None and candidate.is_file():
            try:
                return read_text(candidate)[:6000]
            except OSError:
                continue
    return ""


def _repo_root(folder: str | Path, repo: str = "") -> Path | None:
    base = Path(str(folder or ""))
    if repo:
        found = codoh_git.inside(base, repo)
        if found is None:
            return None
        base = found
    return codoh_git.top(base) if base.is_dir() else None


def _run_cmd(
    cwd: Path,
    args: list[str],
    *,
    timeout: int = PR_TIMEOUT,
    runner=subprocess.run,
) -> tuple[int, str, str]:
    try:
        done = runner(
            args,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GH_PROMPT_DISABLED": "1"},
            timeout=timeout,
            creationflags=NO_WINDOW,
        )
        return int(done.returncode), done.stdout or "", done.stderr or ""
    except subprocess.TimeoutExpired:
        return -1, "", f"Timed out after {timeout}s."
    except OSError as exc:
        return -1, "", str(exc)


def _remote_info(root: Path, runner=subprocess.run) -> dict:
    rc, out, _ = _run_cmd(root, ["git", "remote", "get-url", "origin"], runner=runner)
    return parse_remote(out.strip()) if rc == 0 else parse_remote("")


def _current_branch(root: Path, runner=subprocess.run) -> str:
    rc, out, _ = _run_cmd(root, ["git", "rev-parse", "--abbrev-ref", "HEAD"], runner=runner)
    return out.strip() if rc == 0 else ""


def _default_base(root: Path, runner=subprocess.run) -> str:
    cfg = project_config.load(root)
    configured = (cfg.get("conventions") or {}).get("default_base") or ""
    if branch_ok(configured):
        return configured
    rc, out, _ = _run_cmd(
        root, ["git", "symbolic-ref", "--short", "refs/remotes/origin/HEAD"], runner=runner
    )
    if rc == 0 and out.strip():
        return out.strip().split("/", 1)[-1]
    return "main"


def _compared_with(root: Path, base: str, runner=subprocess.run) -> str:
    """The branch to compare with: origin's, as your own copy of it may be old or not there."""
    there = f"refs/remotes/origin/{base}"
    rc, out, _ = _run_cmd(root, ["git", "rev-parse", "--verify", "--quiet", there], runner=runner)
    return f"origin/{base}" if rc == 0 and out.strip() else base


def form_url(remote: dict, branch: str, base: str, title: str = "", body: str = "") -> str:
    """The site's own form for a new pull request, filled in ("": it isn't a site Codoh knows)."""
    if not remote.get("host") or not remote.get("repo"):
        return ""
    site = f"https://{remote['host']}/{quote(remote['owner'])}/{quote(remote['repo'])}"
    if remote["provider"] == "github":
        words = urlencode({"expand": 1, "title": title, "body": body[:5000]})
        return f"{site}/compare/{quote(base, safe='')}...{quote(branch, safe='')}?{words}"
    if remote["provider"] == "gitlab":
        words = {"source_branch": branch, "target_branch": base, "title": title,
                 "description": body[:5000]}  # fmt: skip
        asked = urlencode({f"merge_request[{k}]": v for k, v in words.items()})
        return f"{site}/-/merge_requests/new?{asked}"
    if remote["provider"] == "bitbucket":
        return f"{site}/pull-requests/new?{urlencode({'source': branch, 'dest': base})}"
    return ""


def _normalize_checks(raw_checks) -> list[dict]:
    checks: list[dict] = []
    if not isinstance(raw_checks, list):
        return checks
    for item in raw_checks[:40]:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or item.get("context") or "Check")
        conclusion = str(item.get("conclusion") or item.get("state") or "").upper()
        status = str(item.get("status") or "").upper()
        if conclusion in ("SUCCESS", "NEUTRAL", "SKIPPED"):
            bucket = "pass"
        elif conclusion in ("FAILURE", "ERROR", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED",
                            "STARTUP_FAILURE", "STALE"):  # fmt: skip
            bucket = "fail"
        else:
            bucket = "pending"
        checks.append(
            {
                "name": name,
                "state": bucket,
                "detail": conclusion or status or "pending",
                "url": str(
                    item.get("detailsUrl") or item.get("targetUrl") or item.get("link") or ""
                ),
            }
        )
    return checks


def status(
    folder: str | Path,
    repo: str = "",
    *,
    runner=subprocess.run,
    which=shutil.which,
) -> dict:
    """Return current branch's PR (if open/merged) and CI check rollup."""
    root = _repo_root(folder, repo)
    if root is None:
        return {"ok": False, "error": "Not a Git repository."}
    remote = _remote_info(root, runner=runner)
    branch = _current_branch(root, runner=runner)
    base = _default_base(root, runner=runner)
    gh = which("gh")
    out = {
        "ok": True,
        "provider": remote["provider"],
        "remote": remote,
        "branch": branch,
        "base": base,
        "gh_available": bool(gh),
        "pr": None,
        "checks": [],
        "summary": {"pass": 0, "fail": 0, "pending": 0},
        "template": read_template(root),
    }
    if remote["provider"] != "github" or not gh or not branch or branch == "HEAD":
        return out

    fields = (
        "number,title,state,url,isDraft,baseRefName,headRefName,mergeable,"
        "reviewDecision,statusCheckRollup"
    )
    rc, raw, err = _run_cmd(root, [gh, "pr", "view", "--json", fields], runner=runner)
    if rc != 0:
        if "no pull requests found" in err.lower():
            return out
        out["hint"] = err.strip()[:240]
        return out
    try:
        data = json.loads(raw)
    except ValueError:
        return out
    checks = _normalize_checks(data.get("statusCheckRollup"))
    summary = {
        "pass": sum(1 for c in checks if c["state"] == "pass"),
        "fail": sum(1 for c in checks if c["state"] == "fail"),
        "pending": sum(1 for c in checks if c["state"] == "pending"),
    }
    out["pr"] = {
        "number": data.get("number"),
        "title": str(data.get("title") or ""),
        "state": str(data.get("state") or "OPEN"),
        "url": str(data.get("url") or ""),
        "draft": bool(data.get("isDraft")),
        "base": str(data.get("baseRefName") or base),
        "head": str(data.get("headRefName") or branch),
        "mergeable": str(data.get("mergeable") or ""),
        "review": str(data.get("reviewDecision") or ""),
    }
    out["checks"] = checks
    out["summary"] = summary
    return out


def draft_pr(
    folder: str | Path,
    repo: str = "",
    *,
    base: str = "",
    strip_co_author: bool = False,
    runner=subprocess.run,
) -> dict:
    """Build a ready-to-edit PR title and body from commits ahead of ``base`` + PR template."""
    root = _repo_root(folder, repo)
    if root is None:
        return {"ok": False, "error": "Not a Git repository."}
    cfg = project_config.load(root)
    strip = strip_co_author or bool((cfg.get("conventions") or {}).get("strip_co_author"))
    branch = _current_branch(root, runner=runner)
    target = base or _default_base(root, runner=runner)
    if not branch_ok(target):
        return {"ok": False, "error": "That isn't a branch's name."}
    compared = _compared_with(root, target, runner=runner)

    rc, log_out, _ = _run_cmd(
        root, ["git", "log", f"{compared}..HEAD", "--pretty=format:%s"], runner=runner
    )
    commits = [line.strip() for line in log_out.splitlines() if line.strip()] if rc == 0 else []
    if not commits:
        rc2, last, _ = _run_cmd(root, ["git", "log", "-1", "--pretty=format:%s"], runner=runner)
        if rc2 == 0 and last.strip():
            commits = [last.strip()]

    _, stat_out, _ = _run_cmd(root, ["git", "diff", "--stat", f"{compared}...HEAD"], runner=runner)
    title = commits[0] if len(commits) == 1 else ""
    if not title:
        title = branch.rsplit("/", 1)[-1].replace("-", " ").replace("_", " ").strip().capitalize()
    lines = ["## Summary", ""]
    if commits:
        lines.extend(f"- {c}" for c in commits[:15])
    else:
        lines.append("- Changes on branch `" + branch + "`")
    if stat_out.strip():
        lines.extend(["", "## Files Changed", "", "```", stat_out.strip()[:1200], "```"])
    template = read_template(root)
    if template:
        lines.extend(["", template])
    body = "\n".join(lines).strip()
    if strip:
        title = strip_co_authors(title)
        body = strip_co_authors(body)
    return {"ok": True, "title": title, "body": body, "base": target, "branch": branch}


def create(
    folder: str | Path,
    repo: str = "",
    *,
    title: str,
    body: str = "",
    base: str = "",
    draft: bool = False,
    push_first: bool = True,
    strip_co_author: bool = False,
    runner=subprocess.run,
    which=shutil.which,
) -> dict:
    """Push current branch (optional) and create a GitHub PR via ``gh pr create``."""
    root = _repo_root(folder, repo)
    if root is None:
        return {"ok": False, "error": "Not a Git repository."}
    gh = which("gh")
    remote = _remote_info(root, runner=runner)
    if not remote["url"]:
        return {"ok": False, "error": "This project isn't on GitHub or another site yet."}
    cfg = project_config.load(root)
    strip = strip_co_author or bool((cfg.get("conventions") or {}).get("strip_co_author"))
    clean_title = (strip_co_authors(title) if strip else str(title or "")).strip()
    clean_body = (strip_co_authors(body) if strip else str(body or "")).strip()
    if not clean_title:
        return {"ok": False, "error": "Enter a pull request title first."}
    branch = _current_branch(root, runner=runner)
    target = str(base or "").strip() or _default_base(root, runner=runner)
    if not branch or branch == "HEAD":
        return {"ok": False, "error": "You're not on a branch. Make one first."}
    if not branch_ok(target):
        return {"ok": False, "error": "That isn't a branch's name."}
    if branch == target:
        return {
            "ok": False,
            "error": f"You're on {target}. Create a feature branch before opening a PR.",
        }

    if push_first:
        rc, _, err = _run_cmd(
            root, ["git", "push", "-u", "origin", branch], timeout=120, runner=runner
        )
        if rc != 0:
            return {"ok": False, "error": err.strip() or "Couldn't push branch to origin."}

    if remote["provider"] != "github" or not gh:  # its own page makes it
        url = form_url(remote, branch, target, clean_title, clean_body)
        if not url:
            site = remote["host"] or "this site"
            why = f"The branch is pushed. Codoh doesn't know {site}'s page for a pull request, so "
            return {"ok": False, "error": why + "open it there."}
        return {"ok": True, "url": url, "form": True, "branch": branch, "base": target}

    args = [gh, "pr", "create", "--title", clean_title, "--body", clean_body, "--base", target]
    if draft:
        args.append("--draft")
    rc, out, err = _run_cmd(root, args, timeout=60, runner=runner)
    if rc != 0:
        return {"ok": False, "error": (err or out).strip() or "Couldn't create pull request."}
    url = next((line.strip() for line in out.splitlines() if line.strip().startswith("http")), "")
    return {"ok": True, "url": url, "output": out.strip(), "branch": branch, "base": target}


def ensure_clean_commit_message(folder: str | Path, message: str, *, strip: bool = False) -> str:
    """Apply repo convention stripping of ``Co-Authored-By`` when configured (each commit Codoh
    makes for you goes through it: Codoh.git_op)."""
    cfg = project_config.load(folder)
    if strip or (cfg.get("conventions") or {}).get("strip_co_author"):
        return strip_co_authors(message)
    return message


__all__ = [
    "create",
    "draft_pr",
    "ensure_clean_commit_message",
    "form_url",
    "parse_remote",
    "read_template",
    "status",
    "strip_co_authors",
]
