"""Issue tracker connectors (GitHub Issues, Linear, Jira) & 1-click worktree task launcher.

All HTTP calls use Python stdlib ``urllib.request`` (zero extra dependencies). GitHub Issues uses
the local ``gh`` CLI first and falls back cleanly when unauthenticated.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from abdoh_core.proc import NO_WINDOW

log = logging.getLogger(__name__)

TIMEOUT = 20
LIMIT = 25


def _http_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: dict | None = None,
    opener=urllib.request.urlopen,
) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Accept", "application/json")
    if body is not None:
        req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    with opener(req, timeout=TIMEOUT) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def list_github(
    folder: str | Path,
    query: str = "",
    *,
    runner=subprocess.run,
    which=shutil.which,
) -> dict:
    """List open GitHub issues for the repo in ``folder`` via ``gh issue list``."""
    gh = which("gh")
    if not gh:
        return {
            "ok": False,
            "provider": "github",
            "issues": [],
            "error": "GitHub CLI (gh) isn't installed.",
        }
    args = [
        gh,
        "issue",
        "list",
        "--state",
        "open",
        "--limit",
        str(LIMIT),
        "--json",
        "number,title,body,url,labels,assignees,state,updatedAt",
    ]
    if str(query or "").strip():
        args.extend(["--search", str(query).strip()])
    try:
        done = runner(
            args,
            cwd=str(folder),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=TIMEOUT,
            creationflags=NO_WINDOW,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        return {"ok": False, "provider": "github", "issues": [], "error": str(exc)}
    if done.returncode != 0:
        return {
            "ok": False,
            "provider": "github",
            "issues": [],
            "error": (done.stderr or done.stdout or "Couldn't fetch GitHub issues.").strip()[:240],
        }
    try:
        rows = json.loads(done.stdout or "[]")
    except ValueError:
        rows = []
    issues = [
        {
            "provider": "github",
            "id": f"#{r.get('number')}",
            "number": r.get("number"),
            "title": str(r.get("title") or ""),
            "body": str(r.get("body") or "")[:3000],
            "url": str(r.get("url") or ""),
            "state": str(r.get("state") or "OPEN"),
            "labels": [str(lb.get("name") or "") for lb in (r.get("labels") or []) if lb],
        }
        for r in rows
        if isinstance(r, dict)
    ]
    return {"ok": True, "provider": "github", "issues": issues}


def list_linear(
    query: str = "",
    *,
    api_key: str = "",
    opener=urllib.request.urlopen,
) -> dict:
    """List active Linear issues using the Linear GraphQL API."""
    token = str(api_key or os.environ.get("LINEAR_API_KEY") or "").strip()
    if not token:
        return {
            "ok": False,
            "provider": "linear",
            "issues": [],
            "needs": ["LINEAR_API_KEY"],
            "error": "Connect Linear with an API key (Linear: Settings > Security & access).",
        }
    gql = """
    query($first: Int!, $filter: IssueFilter) {
      issues(first: $first, filter: $filter) {
        nodes {
          identifier title description url
          state { name }
          labels { nodes { name } }
        }
      }
    }
    """
    wanted: dict = {"state": {"type": {"nin": ["completed", "canceled"]}}}  # still to do
    if str(query or "").strip():
        wanted["title"] = {"containsIgnoreCase": str(query).strip()}
    variables = {"first": LIMIT, "filter": wanted}
    try:
        data = _http_json(
            "https://api.linear.app/graphql",
            method="POST",
            headers={"Authorization": token},
            body={"query": gql, "variables": variables},
            opener=opener,
        )
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return {"ok": False, "provider": "linear", "issues": [], "error": str(exc)}
    if data.get("errors"):
        said = str((data["errors"][0] or {}).get("message") or "Linear didn't answer.")
        return {"ok": False, "provider": "linear", "issues": [], "error": said[:240]}
    nodes = (((data.get("data") or {}).get("issues") or {}).get("nodes")) or []
    issues = [
        {
            "provider": "linear",
            "id": str(n.get("identifier") or ""),
            "title": str(n.get("title") or ""),
            "body": str(n.get("description") or "")[:3000],
            "url": str(n.get("url") or ""),
            "state": str(((n.get("state") or {}).get("name")) or ""),
            "labels": [
                str(lb.get("name") or "")
                for lb in (((n.get("labels") or {}).get("nodes")) or [])
                if lb
            ],
        }
        for n in nodes
        if isinstance(n, dict)
    ]
    return {"ok": True, "provider": "linear", "issues": issues}


def _plain(node) -> str:
    """Jira's rich text (a tree of blocks) as plain text."""
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return "".join(_plain(n) for n in node)
    if not isinstance(node, dict):
        return ""
    kind = node.get("type")
    if kind == "text":
        return str(node.get("text") or "")
    if kind == "hardBreak":
        return "\n"
    inside = _plain(node.get("content"))
    if kind == "listItem":
        return f"- {inside.strip()}\n"
    return f"{inside}\n" if kind in ("paragraph", "heading", "codeBlock", "blockquote") else inside


def list_jira(
    query: str = "",
    *,
    base_url: str = "",
    email: str = "",
    api_token: str = "",
    opener=urllib.request.urlopen,
) -> dict:
    """List open Jira issues via Jira Cloud REST API v3."""
    base = str(base_url or os.environ.get("JIRA_BASE_URL") or "").strip().rstrip("/")
    user = str(email or os.environ.get("JIRA_EMAIL") or "").strip()
    token = str(api_token or os.environ.get("JIRA_API_TOKEN") or "").strip()
    if not (base and user and token):
        return {
            "ok": False,
            "provider": "jira",
            "issues": [],
            "needs": ["JIRA_BASE_URL", "JIRA_EMAIL", "JIRA_API_TOKEN"],
            "error": "Connect Jira with its address, your email and an API token.",
        }
    if not base.lower().startswith("https://"):  # the token goes along
        return {
            "ok": False,
            "provider": "jira",
            "issues": [],
            "needs": ["JIRA_BASE_URL"],
            "error": "Jira's address starts with https://, like https://you.atlassian.net.",
        }
    q = re.sub(r'["\\]', " ", str(query or "")).strip()
    jql = (
        f'text ~ "{q}" AND statusCategory != Done ORDER BY updated DESC'
        if q
        else "statusCategory != Done ORDER BY updated DESC"
    )
    url = f"{base}/rest/api/3/search/jql?" + urllib.parse.urlencode(
        {"jql": jql, "maxResults": LIMIT, "fields": "summary,status,labels,description"}
    )
    auth = base64.b64encode(f"{user}:{token}".encode()).decode("ascii")
    try:
        data = _http_json(url, headers={"Authorization": f"Basic {auth}"}, opener=opener)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return {"ok": False, "provider": "jira", "issues": [], "error": str(exc)}
    rows = data.get("issues") or []
    issues = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        fields = row.get("fields") or {}
        key = str(row.get("key") or "")
        issues.append(
            {
                "provider": "jira",
                "id": key,
                "title": str(fields.get("summary") or ""),
                "body": _plain(fields.get("description")).strip()[:3000],
                "url": f"{base}/browse/{key}" if key else "",
                "state": str(((fields.get("status") or {}).get("name")) or ""),
                "labels": [str(x) for x in (fields.get("labels") or [])],
            }
        )
    return {"ok": True, "provider": "jira", "issues": issues}


KEYS = ("LINEAR_API_KEY", "JIRA_BASE_URL", "JIRA_EMAIL", "JIRA_API_TOKEN")  # kept in .env


def list_issues(folder: str | Path, provider: str = "github", query: str = "", **creds) -> dict:
    """Dispatch issue listing to the chosen tracker provider."""
    kind = str(provider or "github").strip().lower()
    if kind == "linear":
        return list_linear(query, api_key=creds.get("linear_api_key", ""))
    if kind == "jira":
        return list_jira(
            query,
            base_url=creds.get("jira_base_url", ""),
            email=creds.get("jira_email", ""),
            api_token=creds.get("jira_api_token", ""),
        )
    return list_github(folder, query)


def issue_prompt(issue: dict) -> str:
    """Build a crisp, context-rich opening prompt for an agent starting work on a ticket."""
    ident = str(issue.get("id") or "").strip()
    title = str(issue.get("title") or "").strip()
    url = str(issue.get("url") or "").strip()
    labels = [str(x) for x in (issue.get("labels") or []) if x]
    body = str(issue.get("body") or "").strip()
    header = f"Work on issue {ident}: {title}".strip()
    lines = [header]
    if url:
        lines.append(f"URL: {url}")
    if labels:
        lines.append(f"Labels: {', '.join(labels)}")
    if body:
        lines.extend(["", body[:2800]])
    lines.extend(
        ["", "Investigate the codebase, implement the fix/feature, and run relevant tests."]
    )
    return "\n".join(lines)
