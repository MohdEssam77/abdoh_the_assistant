"""Cloud tasks: a chat's agent works on the maker's computers instead of this one.

One task is one copy of your work on one branch:

1. `snapshot` commits the folder as it is now (unsaved work too, never key files) without touching
   your branch, your index or your files, and pushes that commit to a temporary branch.
2. The agent's own program starts it with your own plan: `claude --cloud`, `codex exec --cloud`,
   `agy --remote-agent`. It's told to get that branch, and to push its work back to it.
3. `CloudAgent` waits. Nobody can answer the agent there, so it's told to end every turn with a
   commit whose message is its answer (`ANSWER`), also when it changed nothing: that's how a reply
   or a question of any of them gets back into the chat. Codex also streams what it does,
   Antigravity's terminal shows what it asks (codoh/engine/agy_screen.py): a card in the chat,
   and Claude Code says whether its session works, is over or waits for you (`claude_state`).
4. `bring_back` puts the changes in your folder, uncommitted, for you to look over.

Follow-ups go on in the same task until its work was brought back; then a new one starts from
your folder as it is. Everything that runs a program is handed in, so tests need no cloud.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from pathlib import Path

from abdoh_core.proc import NO_WINDOW, child_env
from abdoh_core.pty import COLUMNS, TerminalError, run_in_terminal
from abdoh_core.screen import Screen
from codoh.engine import agy_screen as agy
from codoh.engine import gitops, questions
from codoh.engine.gitops import GitFailed

log = logging.getLogger(__name__)

AGENTS = ("claude", "codex", "antigravity")
NAMES = {"claude": "Claude Code", "codex": "Codex", "antigravity": "Antigravity"}
# The page that gets an agent's cloud ready (once), and what to do there.
SETUP = {
    "claude": (
        "https://claude.ai/code",
        "Sign in there once, and install Claude's app on GitHub (github.com/apps/claude).",
    ),
    "codex": ("https://chatgpt.com/codex", "Connect GitHub there once and make an environment."),
    "antigravity": (
        "https://antigravity.google/docs/remote-agents",
        "Opens Antigravity in a window: finish its first questions and sign in.",
    ),
}
FLAGS = {  # how a program says in its help that it can do this
    "claude": (["--help"], "--cloud"),
    "codex": (["exec", "--help"], "--cloud"),
    "antigravity": (["--help"], "--remote-agent"),
}
# Never in the copy, also when .gitignore forgot them. One that git has stays as it was committed.
SECRETS = (".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa*", "id_ed25519*",
           "credentials.json", "secrets.json", ".npmrc", ".pypirc", ".netrc")  # fmt: skip

LAUNCH_FOLDER = ".codoh-cloud-"
POLL_SECONDS = 15.0
SETTLE_SECONDS = 45.0  # nothing more for this long: it's over
UNSAID_SECONDS = 600.0  # work without the closing answer: over when nothing follows this long
QUIET_SECONDS = 1800.0  # no news this long from a cloud that can't be asked: Codoh says so, once
ASK_SECONDS = 30.0  # how often Claude Code is asked how its session goes (it costs no usage)
BOOT_SECONDS = 180.0  # a session that never began to work is over after this long
UNREAD_SECONDS = 4.0  # Antigravity waits for something Codoh can't read
UNKNOWN_SECONDS = 60.0  # ... or shows something Codoh doesn't know
ANSWER_SECONDS = 20.0  # an answer that didn't take: the question is asked again
FIND_SECONDS = 40.0
START_SECONDS = 180.0
WATCH_SECONDS = 24 * 3600.0
PROMPT_CHARS = 24_000  # Windows takes a command line of 32,767
RUNNING, READY, DONE, STOPPED, FAILED, BROUGHT, ASKED = (
    "running", "ready", "done", "stopped", "failed", "brought", "asked",
)  # fmt: skip
# What an agent signs its commits with, at the end of the message: not part of the answer.
SIGNED = re.compile(
    r"(?:\s*^(?:Co-Authored-By|Signed-off-by|Claude-Session): .*$)+\s*\Z", re.I | re.M
)
ANSWER = "Codoh: answer"  # the first line of the commit whose message is the agent's answer

FIRST_QUESTIONS = (
    "Claude Code asks its first questions once, in a window of its own. Choose Set up the cloud, "
    "answer them, then close that window."
)
NOT_CONNECTED = (
    "Claude couldn't confirm its GitHub app on this repository, so nothing was started. Install it "
    "once on https://github.com/apps/claude and allow this repository (signing in with GitHub "
    "isn't enough). Is it there already? On claude.ai open Settings, Connectors, GitHub and choose "
    "this repository under Check repository status. Then try again."
)
AGY_QUESTIONS = "Choose Set up the cloud, finish Antigravity's first questions, then try again."
# Once it works: what a new project may still need.
READY_LINES = {
    "claude": "Each new project needs Claude's app on GitHub (github.com/apps/claude).",
    "codex": "Each new project needs an environment on chatgpt.com/codex.",
    "antigravity": "Signed in, and its first questions are answered.",
}
STILL_THERE = "Codoh stopped waiting. It may still be working there: open the task to stop it."
# What each agent's cloud takes from the chat (checked on 2026-12-22, Claude Code 2.1.355: the new
# session's own record showed the model, effort and permission mode asked for; a follow-up's
# flags are taken but change nothing: a task keeps what it started with). Codex isn't installed
# here: only its model, as before.
TAKES = {"claude": ("model", "effort", "mode"), "codex": ("model",),
         "antigravity": ("model", "effort", "mode")}  # fmt: skip
# Codoh's modes in Claude's cloud. It works on a copy and nothing reaches your folder before Bring
# back, so nobody has to sit at claude.ai: every mode is Accept edits there, which runs commands
# too (a cloud session refuses bypassPermissions). Its own Plan mode would wait there for your OK:
# Codoh asks for a plan in words instead (PLAN_ONLY), and gets it back like any answer.
CLAUDE_MODES = dict.fromkeys(("ask", "plan", "auto_edit", "full"), "acceptEdits")
CLAUDE_EFFORTS = ("low", "medium", "high", "xhigh", "max")
AGY_EFFORTS = ("none", "low", "medium", "high", "xhigh", "max")
# Stopped from here: Antigravity (its terminal stays attached to the remote agent, and Esc ends
# its turn). Claude's cloud can't be: attaching to a session isn't open to every account and
# nothing else in Claude Code stops one. Codex: not checked.
STOPPABLE = ("antigravity",)
SITES = {"claude": "claude.ai", "codex": "ChatGPT", "antigravity": "Antigravity"}
# Where a task is when it has no address of its own.
PAGES = {"claude": "https://claude.ai/code", "codex": "https://chatgpt.com/codex",
         "antigravity": "https://antigravity.google.com"}  # fmt: skip
STOP_ESC_SECONDS = 12.0  # Antigravity: how long its turn may take to end after Esc
TRUST = re.compile(r"trust this (?:folder|repository|project|workspace)\?", re.I)
TRUST_YES = re.compile(r"^\s*[❯›>]\s*(?:\d+\.\s*)?yes\b", re.I | re.M)  # the cursor is on Yes
TRUST_SECONDS = 15.0  # ... and if the question is still there this long after: it says why


def flags(agent: str, model: str = "", effort: str = "", mode: str = "") -> list[str]:
    """What a new cloud task is started with, for what this agent's cloud takes."""
    takes, out = TAKES.get(agent, ()), []
    if agent == "claude":
        if model and "model" in takes:
            out += ["--model", model]
        effort = "low" if effort == "minimal" else effort
        if effort in CLAUDE_EFFORTS and "effort" in takes:
            out += ["--effort", effort]
        if mode in CLAUDE_MODES and "mode" in takes:
            out += ["--permission-mode", CLAUDE_MODES[mode]]
    elif agent == "codex":
        if model:
            out += ["--model", model]
    elif agent == "antigravity":
        if model:
            out.append(f"--model={model}")
        effort = "low" if effort == "minimal" else effort
        if effort in AGY_EFFORTS:
            out.append(f"--effort={effort}")
    return out


def can_stop(agent: str) -> bool:
    return agent in STOPPABLE


def cant_stop_words(agent: str) -> str:
    site = SITES.get(agent, "its page")
    return (f"Codoh can't stop {NAMES.get(agent, agent)}'s cloud task. Stop it on {site}: "
            "open the task from its card.")  # fmt: skip


STOPPED_THERE = "Stopped in the cloud. Its work so far is on its branch: Bring back takes it."
NO_CHANGES = "It's over, without changes and without an answer. Open it on {site} to see why."
QUIET = "No news for a while. It may still work, or wait for you: look on {site}."
WAITS_THERE = "{name} waits for you on {site}."
SAID_THERE = "It's over, without an answer to Codoh. On {site} it says: {detail}"
LOST_SIGHT = "Codoh lost sight of it. It goes on there: look on Antigravity's page if needed."
LOST = "Its earlier conversation can't be opened again, so a new one goes on with the same work."
AGY_FULL = (
    "Antigravity already has as many cloud tasks running as it allows. Wait until one stops, or "
    "delete one on antigravity.google.com, then send this again."
)
PLAN_ONLY = "Only make a plan: change no files. The plan is your answer.\n"

_SESSION = re.compile(r"\b(session_[A-Za-z0-9_-]{6,})")
_CLAUDE_URL = re.compile(r"https://claude\.ai/code/[^\s\"')\]]+")
_AGY_ID = re.compile(r"(?:Created|Streaming) conversation ([0-9a-fA-F-]{36})")
_AGY_OPENED = re.compile(r"Streaming conversation ([0-9a-fA-F-]{36})")


class CloudError(RuntimeError):
    """It didn't work, in words for the chat."""


# ----- the repository -----


def web_url(remote: str) -> str:
    """A GitHub remote as its page ("" for another host). Without a name or token in it."""
    found = re.match(
        r"^(?:https?://(?:[^@/]+@)?(?:www\.)?github\.com/|(?:ssh://)?git@(?:ssh\.)?github\.com"
        r"(?::\d+)?[:/])([\w.-]+)/([\w.-]+?)(?:\.git)?/?$",
        str(remote or "").strip(),
        re.I,
    )
    return f"https://github.com/{found[1]}/{found[2]}" if found else ""


def repo(folder: Path) -> dict:
    """{root, origin, web} of a folder that can go to the cloud, or CloudError with what to do."""
    if not Path(folder).is_dir():
        raise CloudError("That folder doesn't exist anymore.")
    try:
        top = gitops._run(folder, "rev-parse", "--show-toplevel", check=False)
        if top.returncode != 0:
            raise CloudError("This folder isn't a git repository. The cloud gets its copy by git.")
        root = Path(top.stdout.strip())
        if gitops._run(root, "rev-parse", "--verify", "-q", "HEAD", check=False).returncode != 0:
            raise CloudError("This repository has no commit yet. Make a first one.")
        origin = gitops._out(root, "remote", "get-url", "origin", check=False).strip()
    except GitFailed as e:
        raise CloudError(str(e)) from e
    if not origin:
        raise CloudError("This project isn't on GitHub yet. Publish it there first.")
    return {"root": root, "origin": origin, "web": web_url(origin)}


def _git(root: Path, *args: str, index: Path | None = None, seconds: float = 120.0) -> str:
    """gitops' git, with an index of its own when asked. CloudError when it fails."""
    if index is None:
        try:
            return gitops._out(root, *args, seconds=seconds)
        except GitFailed as e:
            raise CloudError(str(e)) from e
    exe = shutil.which("git")
    if exe is None:
        raise CloudError("git isn't installed.")
    env = {**gitops._env(), "GIT_INDEX_FILE": str(index)}
    try:
        done = subprocess.run(
            [exe, "-C", str(root), *args], capture_output=True, env=env, timeout=seconds,
            creationflags=NO_WINDOW,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired) as e:
        raise CloudError(f"git {args[0]} didn't finish: {e}") from e
    if done.returncode != 0:
        words = (done.stderr or done.stdout).decode("utf-8", "replace").strip()
        raise CloudError(words or f"git {args[0]} failed.")
    return done.stdout.decode("utf-8", "replace")


def snapshot(folder: Path, branch: str, title: str) -> dict:
    """Commit the folder as it is (new and changed files; not what .gitignore names, not
    SECRETS) and push it to `branch`. Your branch, index and files stay as they are.
    {root, origin, web, base}."""
    info = repo(folder)
    root = info["root"]
    git_dir = Path(_git(root, "rev-parse", "--absolute-git-dir").strip())
    index = git_dir / f"codoh-{uuid.uuid4().hex[:8]}.index"
    secret = [f":(top,glob,icase)**/{name}" for name in SECRETS]
    try:
        _git(root, "read-tree", "HEAD", index=index)
        others = f":(top,exclude,glob){LAUNCH_FOLDER}*"  # another chat's, starting right now
        _git(root, "add", "--all", "--", ":/", others, index=index, seconds=300)
        _git(root, "reset", "-q", "HEAD", "--", *secret, index=index)
        tree = _git(root, "write-tree", index=index).strip()
    finally:
        index.unlink(missing_ok=True)
        Path(f"{index}.lock").unlink(missing_ok=True)
    message = f"Codoh: {' '.join(title.split())[:60] or 'work in progress'}"
    base = _git(root, "commit-tree", tree, "-p", "HEAD", "-m", message).strip()
    _git(root, "push", "-q", "origin", f"{base}:refs/heads/{branch}", seconds=600)
    return {**info, "base": base}


def heads(root: Path, *patterns: str) -> dict[str, str]:
    """{branch: commit} on origin."""
    lines = _git(root, "ls-remote", "origin", *(f"refs/heads/{p}" for p in patterns))
    found = {}
    for line in lines.splitlines():
        sha, _, ref = line.partition("\t")
        if ref.startswith("refs/heads/"):
            found[ref[len("refs/heads/") :]] = sha
    return found


def fetch(root: Path, branch: str) -> None:
    _git(root, "fetch", "-q", "--no-tags", "origin", f"refs/heads/{branch}", seconds=300)


def work(root: Path, base: str, seen: str, head: str) -> dict:
    """What the cloud made: {commits: [{sha, title}] since `seen`, stat: "3 files changed, ..."}."""
    lines = _git(root, "log", "--no-merges", "-50", "--format=%h%x09%s", f"{seen}..{head}")
    commits = []
    for line in lines.splitlines():
        sha, tab, title = line.partition("\t")
        if tab and not title.startswith(ANSWER):
            commits.append({"sha": sha, "title": title})
    return {"commits": commits, "stat": _git(root, "diff", "--shortstat", base, head).strip()}


def answer_in(root: Path, head: str) -> str | None:
    """The agent's answer: the message of its closing commit (None: this isn't one)."""
    first, _, rest = _git(root, "log", "-1", "--format=%B", head).strip().partition("\n")
    return SIGNED.sub("", rest).strip() if first.strip().startswith(ANSWER) else None


def bring_back(task: dict) -> dict:
    """Put the task's changes in your folder, uncommitted. All of them or none: where you
    changed the same lines meanwhile it's a CloudError and your folder stays as it is."""
    root, branch = Path(task["root"]), task["branch"]
    head = heads(root, branch).get(branch, "")
    if not head:
        raise CloudError(f"The branch {branch} isn't on GitHub anymore.")
    since = task.get("brought") or task["base"]
    if head == since:
        raise CloudError("Nothing new was pushed from the cloud yet.")
    fetch(root, branch)
    with tempfile.TemporaryDirectory(prefix="codoh-") as temp:
        patch = Path(temp) / "cloud.patch"
        _git(root, "diff", "--binary", "--no-color", "--no-ext-diff", f"--output={patch}", since,
             head)  # fmt: skip
        if patch.stat().st_size:
            try:
                _git(root, "apply", "--check", str(patch))
            except CloudError as e:
                log.info("Codoh: the cloud's changes don't fit: %s", e)
                raise CloudError(
                    "You changed the same places in your folder meanwhile, so nothing was put in. "
                    f"Commit your changes, then merge the branch {branch}."
                ) from e
            _git(root, "apply", "--whitespace=nowarn", str(patch))
    return {"brought": head, "stat": _git(root, "diff", "--shortstat", since, head).strip()}


# ----- can it? -----

_helps: dict[tuple, bytes] = {}


def has_cloud(agent: str, exe: Path | None) -> bool:
    """Does this version of the agent's program know the cloud? (asked once per version)"""
    if exe is None or agent not in FLAGS:
        return False
    args, flag = FLAGS[agent]
    return knows(exe, flag, args)


def knows(exe: Path, flag: str, args=("--help",)) -> bool:
    """Does the program's help name this flag? (asked once per version)"""
    try:
        key = (str(exe), tuple(args), Path(exe).stat().st_mtime)
    except OSError:
        return False
    if key not in _helps:
        try:
            done = subprocess.run(
                [str(exe), *args], capture_output=True, timeout=20, env=child_env(),
                stdin=subprocess.DEVNULL, creationflags=NO_WINDOW,
            )  # fmt: skip
        except (OSError, subprocess.TimeoutExpired):
            return False  # asked again next time
        _helps[key] = done.stdout + done.stderr
    return flag.encode() in _helps[key]


def new_to_terminal(agent: str, home: Path | None = None) -> bool:
    """Its first questions (colours, ...) weren't answered yet, which only you can do, in a
    terminal. Claude Code can be signed in without them, by its VS Code extension."""
    if agent == "antigravity":
        return first_questions_done(home) is False
    if agent != "claude":
        return False
    folder = Path(os.environ.get("CLAUDE_CONFIG_DIR") or home or Path.home())
    try:
        found = json.loads((folder / ".claude.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False  # not known: starting it will tell
    return isinstance(found, dict) and not found.get("hasCompletedOnboarding")


def first_questions_done(home: Path | None = None) -> bool | None:
    """Antigravity's first questions, as it noted them itself (None: it didn't say)."""
    path = (home or Path.home()) / ".gemini" / "antigravity-cli" / "cache" / "onboarding.json"
    try:
        found = json.loads(path.read_text(encoding="utf-8")).get("onboardingComplete")
    except (OSError, ValueError, AttributeError):
        return None
    return found if isinstance(found, bool) else None


def open_terminal(exe: Path, folder: Path) -> None:
    """The agent's program in a window of its own, for what it asks only there."""
    subprocess.Popen(
        [str(exe)],
        cwd=folder,
        env=child_env(),
        creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
    )


def why_not(agent: str, exe: Path | None, folder: Path | None = None) -> str:
    """Why a chat with this agent (in this folder) can't run in the cloud, or "" when it can."""
    if agent not in AGENTS:
        return "Only Claude Code, Codex and Antigravity can run in the cloud."
    if exe is None:
        return f"{NAMES[agent]} isn't installed."
    if not has_cloud(agent, exe):
        return f"This version of {NAMES[agent]} can't run in the cloud. Update it."
    if new_to_terminal(agent):
        return AGY_QUESTIONS if agent == "antigravity" else FIRST_QUESTIONS
    if folder is not None:
        try:
            found = repo(folder)
        except CloudError as e:
            return str(e)
        if not found["web"]:
            return "The cloud works with projects on GitHub, and this one is somewhere else."
    return ""


# ----- what it's told -----


def closing(branch: str) -> str:
    """How every turn there ends, so that nothing waits where nobody looks."""
    return (
        "I'm not at this conversation and can't answer in it: I only see what you push. So don't "
        "stop to ask for permission, a review or a choice here, and don't use a tool that asks "
        "me something. Decide small things yourself.\n"
        "Always end with one last commit, also when you changed no files or something failed: "
        f"git commit --allow-empty -F <a file with your message>, pushed to {branch}. That "
        f"message is your answer to me: its first line is exactly `{ANSWER}`, then an empty line, "
        "then what you'd tell me (Markdown, no secrets). Push nothing after it.\n"
        "Only if you can't go on without a decision of mine: push what you have, and end that "
        f"message with one block like this, with at most 4 questions:\n{questions.EXAMPLE}"
    )


def opening(text: str, task: dict, mode: str = "", again: bool = False) -> str:
    branch, web = task["branch"], task.get("web") or ""
    clone = f"If the repository isn't here yet, clone {web} first. " if web else ""
    before = (
        "You worked on this before, in another conversation: git log on that branch says what "
        "you did and answered.\n" if again else ""
    )  # fmt: skip
    return (
        f"{clone}Before anything else run: git fetch origin {branch} && git checkout -B {branch} "
        f"FETCH_HEAD\nThat branch has my latest work. When you're done, commit your changes and "
        f"push them to {branch} on origin (if you may not push there, to a branch of your own). "
        f"Don't open a pull request.\n{closing(branch)}\n{before}"
        f"{PLAN_ONLY if mode == 'plan' else ''}\nYour task:\n{text}"
    )


def following(text: str, mode: str = "") -> str:
    plan = PLAN_ONLY if mode == "plan" else ""
    return (
        f"{text}\n\n({plan}When you're done, commit and push to the same branch again, and end "
        f"with a new `{ANSWER}` commit as before, also when nothing changed.)"
    )


def shortened(text: str) -> str:
    """A prompt that fits a command line: its start and its end (the task) are kept."""
    if len(text) <= PROMPT_CHARS:
        return text
    return f"{text[:4000]}\n[… shortened …]\n{text[-(PROMPT_CHARS - 4100) :]}"


def last_lines(text: str, count: int = 4) -> str:
    lines = [line.strip() for line in str(text or "").splitlines() if re.search(r"\w", line)]
    return " ".join(lines[-count:])[-400:]


def claude_task(said: str) -> dict | None:
    """The new session's {id, url} in what `claude --cloud` printed."""
    url = _CLAUDE_URL.search(said)
    session = re.search(r"--teleport\s+([\w-]{6,})", said) or _SESSION.search(said)
    if session is None:
        return None
    return {"id": session[1], "url": url[0] if url else f"https://claude.ai/code/{session[1]}"}


def claude_state(exe: Path, session: str, folder: Path, env: dict | None = None,
                 popen=subprocess.Popen, seconds: float = 25.0) -> dict | None:  # fmt: skip
    """How Claude's cloud says a session goes: {status: running, idle or requires_action, wants:
    does it need you, detail: a line about it}. None: it didn't say. No message is sent."""
    # (without your hooks and connectors: it only looks)
    command = [str(exe), "-p", "--input-format", "stream-json", "--output-format", "stream-json",
               "--verbose", "--no-session-persistence", "--strict-mcp-config",
               "--setting-sources", ""]  # fmt: skip
    asked = [{"type": "control_request", "request_id": name, "request": {"subtype": name}}
             for name in ("initialize", "list_cloud_sessions")]  # fmt: skip
    try:
        process = popen(
            command, cwd=folder, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
            creationflags=NO_WINDOW,
        )  # fmt: skip
    except OSError:
        return None
    timer = threading.Timer(seconds, process.kill)
    timer.daemon = True
    timer.start()
    try:
        process.stdin.write("".join(json.dumps(a) + "\n" for a in asked))
        process.stdin.flush()
        for line in process.stdout:
            if "list_cloud_sessions" in line:
                return _session_in(json.loads(line), session)
    except (OSError, ValueError):
        pass
    finally:
        timer.cancel()
        if process.poll() is None:
            process.kill()
    return None


def _session_in(message: dict, session: str) -> dict | None:
    said = (message.get("response") or {}).get("response") or {}
    for found in said.get("sessions") or []:
        if isinstance(found, dict) and found.get("id") == session:
            about = found.get("summary") or {}
            status = str(found.get("status") or "")
            wants = status == "requires_action" or about.get("status_category") == "need_input"
            detail = " ".join(str(about.get("status_detail") or "").split())[:300]
            return {"status": status, "wants": wants, "detail": detail}
    return None


def _log_file() -> Path:
    handle, name = tempfile.mkstemp(prefix="codoh-agy-", suffix=".log")
    os.close(handle)
    return Path(name)


def _opened(log_file: Path) -> str:
    """The conversation Antigravity opened, as its log says ("" when none was)."""
    try:
        found = _AGY_OPENED.findall(log_file.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return ""
    return found[-1] if found else ""


def agy_problem(words: str) -> str:
    return AGY_FULL if re.search(r"limit of \d+ running environments", words) else words[:400]


def asked_event(request_id: str, question) -> dict:
    """What Antigravity asks, as the chat's approval or question card."""
    event = {"type": "approval", "id": request_id, "description": "", "tool_use_id": "",
             "suggestions": []}  # fmt: skip
    if question.kind != "permission" or not question.yes():
        choices = [{"label": o, "description": ""} for n, o in enumerate(question.options, 1)
                   if n != question.write_in()]  # fmt: skip
        words = question.text or question.title
        return {**event, "tool": "AskUserQuestion", "description": question.detail, "input": {
            "questions": [{"question": words, "header": "", "multiSelect": question.many,
                           "options": choices}]}}  # fmt: skip
    detail = question.detail.splitlines()
    if detail and detail[0].lower().startswith("requesting permission"):
        detail = detail[1:]
    title = question.title.lower()
    event["suggestions"] = [{"label": "Allow everything it asks for in this chat"}]
    if "command" in title and detail:
        return {**event, "tool": "Bash", "input": {"command": "\n".join(detail)}}
    if re.search(r"\b(create|write|edit)\b", title) and detail:
        path = re.sub(r"\s+[+-]\d+(\s+[+-]\d+)?\s*$", "", detail[0])
        diff = [re.sub(r"^\d+\s+(?=[+-])", "", line) for line in detail[1:]]
        tool = "Edit" if "edit" in title else "Write"
        return {**event, "tool": tool, "description": question.text,
                "input": {"file_path": path, "diff": "\n".join(diff)}}  # fmt: skip
    return {**event, "tool": question.title or "a tool", "input": {},
            "description": "\n".join([question.text, *detail]).strip()}  # fmt: skip


def picked(question, words: str) -> dict:
    """Your answer to a question as what to choose on its screen."""
    choices = {o: n for n, o in enumerate(question.options, 1) if n != question.write_in()}
    if not question.many:
        return {"pick": choices[words]} if words in choices else {"write": words}
    ticks, rest = [], f", {words}, "
    for label in sorted(choices, key=len, reverse=True):
        if f", {label}, " in rest:
            ticks.append(choices[label])
            rest = rest.replace(f", {label}, ", ", ", 1)
    return {"ticks": sorted(ticks), "write": rest.strip(", ")}


def needs_you(said: str, agent: str = "claude") -> str:
    """The program asks something only you can answer ("" when it doesn't)."""
    low = said.lower()
    if "choose the text style" in low or "text style that looks best" in low:
        return FIRST_QUESTIONS
    if "choose your color scheme" in low or "welcome to antigravity cli" in low:
        return AGY_QUESTIONS
    if re.search(
        r"do you trust|project you (created|trust)|trust this (folder|repository|project)",
        low,
    ):
        if agent == "antigravity":
            return (
                "Antigravity asks once whether you trust this folder. Choose Set up the cloud in "
                "this chat's Here / Cloud menu, answer it there, then try again."
            )
        return "Open Claude Code in this folder once and say you trust it. Then try again."
    if re.search(r"not logged in|run /login|sign in to continue", low):
        return "It isn't signed in. Open it in a terminal once, sign in, then try again."
    if re.search(r"isn't starting from github|upload this repository", low):
        return NOT_CONNECTED
    if re.search(r"/web-setup|connect (your )?github|install the (claude )?github app", low):
        return "Connect GitHub on claude.ai/code once, then try again."
    return ""


# ----- a chat's agent in the cloud -----


def going(task: dict | None, agent: str) -> bool:
    """Does the chat's next message go on in this task?"""
    return bool(
        task and task.get("agent") == agent and task.get("id") and task.get("state") != BROUGHT
    )


class CloudAgent:
    """What the manager asks of an agent (abdoh_core.ai.agents.Agent), for a cloud task. It also
    says `cloud` events: the task's fields that changed, which the manager keeps with the chat."""

    place = "cloud"

    def __init__(
        self,
        agent: str,
        exe: Path,
        folder: Path,
        on_event: Callable[[dict], None],
        *,
        chat_id: str,
        task: dict | None = None,
        model: str = "",
        effort: str = "",
        mode: str = "",
        env: dict[str, str] | None = None,
        poll_seconds: float = POLL_SECONDS,
        settle_seconds: float = SETTLE_SECONDS,
        unsaid_seconds: float = UNSAID_SECONDS,
        quiet_seconds: float = QUIET_SECONDS,
        ask_seconds: float = ASK_SECONDS,
        ask=claude_state,
        terminal=run_in_terminal,
        popen=subprocess.Popen,
    ):
        self.agent = agent
        self.exe = Path(exe)
        self.folder = Path(folder)
        self.on_event = on_event
        self.chat_id = chat_id
        self.task = dict(task or {})
        self.model = model
        self.effort = effort
        self.mode = mode
        self.env = env if env is not None else child_env()
        self.poll_seconds = poll_seconds
        self.settle_seconds = settle_seconds
        self.unsaid_seconds = unsaid_seconds
        self.quiet_seconds = quiet_seconds
        self.ask_seconds = ask_seconds
        self.ask = ask
        self.terminal = terminal
        self.popen = popen
        self.last_used = time.monotonic()
        self._stop = threading.Event()  # Stop, Mark done or closing
        self._marked = False
        self._closed = False
        self._ended = threading.Event()  # the program says the turn is over
        self._failure = ""
        self._said = False  # it gave an answer we could read
        self._process: subprocess.Popen | None = None
        self._hang_up = threading.Event()  # Antigravity's terminal closes (after Esc on Stop)
        self._stopped_there = False  # Stop ended its turn in the cloud (Antigravity)
        self._attached = False  # its terminal is open: it says itself when it's over
        self._last_words = ""  # what its screen said last
        self._answer: str | None = None  # its closing commit's message
        self._session: dict = {}  # what Claude's cloud said last of its session
        self._heard = 0.0  # when Codex's stream said something last
        self._asking = threading.Lock()
        self._asked: dict | None = None  # the question on its screen, and your answer to it
        self._always = False  # you allowed everything it asks for in this chat
        self._numbers = 0

    # ----- what the manager asks -----

    def send(self, text: str, images=None) -> None:
        if images:
            self.on_event({"type": "note", "text": "Pictures stay here: the cloud gets text."})
        self._begin(lambda: self._start(text))

    def watch(self) -> None:
        """Codoh was closed meanwhile: wait for the task's work again."""
        self._begin(self._look_on)

    def mark_done(self) -> None:
        """You read its answer there and it pushes nothing: the wait ends."""
        self._marked = True
        self._stop.set()

    def interrupt(self) -> None:
        """Stop: Antigravity's turn ends by Esc in its terminal (then it closes); the others
        can't be stopped from here, and Codoh only stops waiting (the manager says so)."""
        self._stop.set()
        self._kill()

    def close(self) -> None:
        self._closed = True
        self._stop.set()
        self._hang_up.set()
        self._kill()

    def alive(self) -> bool:
        return not self._closed

    def steer(self, text: str) -> bool:
        return False

    def answer(self, request_id, allow, data=None, rules=None, note="") -> None:
        """Your answer to a card: only Antigravity asks this way (its terminal is open here)."""
        self._reply(request_id, bool(allow), data, rules)

    def set_model(self, model: str) -> None:
        self.model = model

    def set_mode(self, mode: str) -> None:
        """For the next new task: one that runs keeps the mode it started with."""
        self.mode = mode

    def set_effort(self, effort: str) -> None:
        """For the next new task (as the mode)."""
        self.effort = effort

    # ----- a turn -----

    def _begin(self, first: Callable[[], None]) -> None:
        self._stop.clear()
        self._ended, self._hang_up = threading.Event(), threading.Event()  # this turn's own
        self._marked, self._failure, self._said = False, "", False
        self._stopped_there = self._attached = False
        self._last_words, self._answer = "", None
        self._session, self._heard = {}, 0.0
        with self._asking:
            self._asked = None
        self.last_used = time.monotonic()
        threading.Thread(target=self._turn, args=(first,), name="codoh-cloud", daemon=True).start()

    def _status(self, text: str) -> None:
        if self._waits_for_you():
            return  # the chat says so until you answered
        self.on_event({"type": "status", "text": text})

    def _tell(self, **fields) -> None:
        self.task.update(fields)
        self.on_event({"type": "cloud", "task": dict(fields)})

    def _turn(self, first: Callable[[], None]) -> None:
        done: dict = {"type": "done"}
        try:
            first()
            if not self._stop.is_set():
                self._status(f"{NAMES[self.agent]} is working in the cloud")
                self._wait()
            if self._closed:
                return  # Codoh closes: the task goes on there, and is picked up next time
            if self._stop.is_set() and not self._marked:
                done["stopped"] = True
                if can_stop(self.agent) and self.task.get("id"):
                    self._status(f"Stopping {NAMES[self.agent]} in the cloud")
                    self._ended.wait(STOP_ESC_SECONDS + 5)  # its terminal closes after Esc
                self._tell(state=STOPPED, needs="", quiet="")
                if self._stopped_there:
                    self.on_event({"type": "note", "text": STOPPED_THERE})
                elif self.task.get("id"):
                    self.on_event({"type": "note", "text": STILL_THERE})
                else:
                    self._forget_branch()
            else:
                self._finish()
        except Exception as e:
            if self._closed:
                return
            known = isinstance(e, CloudError)
            log.warning("Codoh: a cloud task failed: %s", e, exc_info=not known)
            self._tell(state=FAILED, needs="", quiet="")
            done["error"] = str(e) if known else "Something went wrong with the cloud task."
        finally:
            self.last_used = time.monotonic()
            self._kill()
            self._hang_up.set()
        self.on_event(done)

    def _start(self, text: str) -> None:
        if going(self.task, self.agent):
            self._tell(state=RUNNING, started=time.time(), needs="", quiet="")
            prompt = following(text, self.mode)
            if self.agent == "antigravity" and not self._agy_there():
                self.on_event({"type": "note", "text": LOST})
                prompt = opening(text, self.task, self.mode, again=True)
        else:
            self._status("Sending a copy of your work to GitHub")
            # Claude's cloud may only push to branches that start with claude/
            prefix = "claude/codoh" if self.agent == "claude" else "codoh/cloud"
            branch = f"{prefix}-{self.chat_id[:6]}-{uuid.uuid4().hex[:5]}"
            made = snapshot(self.folder, branch, "a copy of the work in progress")
            others = heads(made["root"], "claude/*") if self.agent == "claude" else {}
            self.task = {}
            self._tell(
                new=True, agent=self.agent, id="", url="", branch=branch, root=str(made["root"]),
                web=made["web"], base=made["base"], seen=made["base"], brought="", commits=[],
                stat="", state=RUNNING, started=time.time(), others=sorted(others), needs="",
                quiet="",
            )  # fmt: skip
            prompt = opening(text, self.task, self.mode)
        if self._stop.is_set():
            return
        self._status(f"Starting {NAMES[self.agent]} in the cloud")
        start = {"claude": self._claude, "codex": self._codex, "antigravity": self._agy}
        try:
            start[self.agent](prompt)
        except (CloudError, OSError, TerminalError) as e:
            self._forget_branch()
            raise CloudError(str(e)) from e

    def _look_on(self) -> None:
        """Again beside a task that went on while Codoh was closed. Antigravity may wait for an
        answer there: its terminal opens again (else only the branch is looked at)."""
        if self.agent != "antigravity" or not self._agy_there() or self._stop.is_set():
            return
        try:
            self._agy("")
        except (CloudError, OSError, TerminalError) as e:
            log.info("Codoh: couldn't look on in Antigravity's terminal: %s", e)

    def _forget_branch(self) -> None:
        """Nothing started: the copy on GitHub isn't left behind."""
        if self.task.get("id") or not self.task.get("branch"):
            return
        try:
            _git(Path(self.task["root"]), "push", "-q", "origin", "--delete", self.task["branch"])
        except CloudError:
            log.warning("Codoh: couldn't remove the branch %s", self.task["branch"])

    # ----- Claude Code -----

    def _claude(self, prompt: str) -> None:
        prompt = shortened(prompt)
        if self.task.get("id"):
            answer = self._ask_claude(prompt)
            self._tell(id=answer.get("session_id") or self.task["id"],
                       url=answer.get("url") or self.task["url"])  # fmt: skip
            return
        # It only starts a session from a terminal, for the folder it's in: an empty checkout of
        # the copy for a moment, in your folder (inside .git it asks whether you trust it).
        root = Path(self.task["root"])
        place = root / f"{LAUNCH_FOLDER}{uuid.uuid4().hex[:8]}"
        _git(root, "worktree", "add", "-q", "--detach", "--no-checkout", str(place),
             self.task["base"])  # fmt: skip
        found_at: list[float] = []
        trusted: list[float] = []  # the keys pressed for its trust question, and Enter last
        view = Screen(COLUMNS, 50)
        answered = threading.Event()

        def keys(text: str) -> str | None:
            # The empty checkout Codoh made in your folder is new to Claude Code: it asks once
            # whether to trust it. You chose the folder in Codoh: yes. One key at a time: an Enter
            # that comes before the cursor is on Yes means No.
            now, shown = time.monotonic(), view.text()
            if answered.is_set() or not TRUST.search(shown):
                return None
            if trusted and now < trusted[-1] + 0.5:
                return None
            trusted.append(now)
            if TRUST_YES.search(shown):
                answered.set()
                return "\r"
            return "\x1b[B"

        def without_trust(text: str) -> str:  # (the answered question may still be in the text)
            lines = text.splitlines()
            return "\n".join(x for x in lines if not (answered.is_set() and "trust" in x.lower()))

        def enough(text: str) -> bool:
            if claude_task(text) and not found_at:
                found_at.append(time.monotonic())
            # it ends by itself right after; this is for one that stays open
            waited = bool(found_at) and time.monotonic() - found_at[0] > 8
            text = without_trust(text)
            if TRUST.search(text) and not found_at:  # Codoh answers it (keys)...
                return bool(trusted) and time.monotonic() - trusted[0] > TRUST_SECONDS
            return waited or (not found_at and bool(needs_you(text)))

        try:
            _git(place, "read-tree", "HEAD")
            # the checkout has no files: git mustn't take them for deleted ones
            names = _git(place, "ls-files", "-z")
            gitops._run(place, "update-index", "--skip-worktree", "-z", "--stdin", stdin=names)
            command = [str(self.exe), "--cloud", prompt, *flags("claude", self.model, self.effort,
                                                                self.mode)]  # fmt: skip
            said = self.terminal(
                command, place, env=self.env, seconds=START_SECONDS, enough=enough,
                stop=self._stop, keys=keys, screen=view,
            )  # fmt: skip
            said = without_trust(said)
        finally:
            try:
                _git(root, "worktree", "remove", "--force", str(place))
            except CloudError:
                shutil.rmtree(place, ignore_errors=True)
                gitops._run(root, "worktree", "prune", check=False)
        task = claude_task(said)
        if task is not None:
            self._tell(**task)
        elif not self._stop.is_set():
            raise CloudError(needs_you(said) or f"Claude Code didn't start it: {last_lines(said)}")

    def _ask_claude(self, prompt: str) -> dict:
        process = self._open([str(self.exe), "-p", prompt, "--cloud", self.task["id"],
                              "--output-format", "json"])  # fmt: skip
        try:
            out, err = process.communicate(timeout=START_SECONDS)
        except subprocess.TimeoutExpired as e:
            raise CloudError("Claude's cloud didn't answer in time. Try again.") from e
        if self._stop.is_set():
            return {}
        for line in reversed(out.splitlines()):
            try:
                found = json.loads(line)
            except ValueError:
                continue
            if isinstance(found, dict) and found.get("ok"):
                return found
            if isinstance(found, dict) and found.get("error"):
                raise CloudError(f"Claude's cloud said: {found['error']}")
        if process.returncode == 0:
            return {}
        raise CloudError(f"Claude's cloud didn't take that: {last_lines(err or out)}")

    def _open(self, command: list[str]) -> subprocess.Popen:
        self._process = self.popen(
            command, cwd=self.folder, env=self.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
            creationflags=NO_WINDOW,
        )  # fmt: skip
        return self._process

    def _kill(self) -> None:
        process, self._process = self._process, None
        if process is not None and process.poll() is None:
            process.kill()

    # ----- Codex: it streams what it does -----

    def _codex(self, prompt: str) -> None:
        command = [str(self.exe), "exec"]
        if self.task.get("id"):
            command += ["resume", self.task["id"]]
        command += ["--cloud", "--json", *flags("codex", self.model)]
        process = self._open([*command, "-"])
        errors: deque[str] = deque(maxlen=20)

        def read_errors() -> None:
            for line in process.stderr:
                errors.append(line)

        def read() -> None:
            try:
                for line in process.stdout:
                    self._codex_line(line)
            except Exception:
                log.debug("Codex's stream broke", exc_info=True)
            reader.join(2)
            if not self._ended.is_set():
                why = last_lines("".join(errors)) or "it gave no reason"
                self._failure = self._failure or f"Codex's cloud stopped: {why}"
                self._ended.set()

        reader = threading.Thread(target=read_errors, name="codoh-cloud-errors", daemon=True)
        reader.start()
        threading.Thread(target=read, name="codoh-cloud-codex", daemon=True).start()
        try:
            process.stdin.write(prompt)
            process.stdin.close()
        except OSError:
            pass  # it ended already: what it said tells why
        self._started("Codex")

    def _codex_line(self, line: str) -> None:
        try:
            event = json.loads(line)
        except ValueError:
            return
        if not isinstance(event, dict):
            return
        self._heard = time.monotonic()
        kind, item = event.get("type"), event.get("item") or {}
        if kind == "thread.started" and event.get("thread_id"):
            self._tell(id=str(event["thread_id"]), url=PAGES["codex"])
        elif kind == "item.completed" and item.get("type") == "agent_message":
            text = str(item.get("text") or "").strip()
            if text:
                self._said = True
                self.on_event({"type": "text", "delta": f"{text}\n\n"})
        elif kind == "item.started" and item.get("type") == "command_execution":
            self._status(f"In the cloud: {str(item.get('command') or 'a command')[:80]}")
        elif kind == "turn.completed":
            self._failure = ""  # an error on the way that it got over
            self._ended.set()
        elif kind in ("turn.failed", "error"):
            error = event.get("error")
            words = error.get("message") if isinstance(error, dict) else event.get("message")
            self._failure = str(words or "Codex's cloud couldn't do that.")
            if kind == "turn.failed":
                self._ended.set()

    # ----- Antigravity: a terminal that stays open while it works -----

    def _agy_command(self, log_file: Path, *args: str) -> list[str]:
        command = [str(self.exe), "--remote-agent", f"--log-file={log_file}"]
        if knows(self.exe, "--settings"):  # for this run only: you chose the folder in Codoh
            trust = json.dumps({"trustedWorkspaces": [str(self.folder)]})
            command.append(f"--settings={trust}")
        return [*command, *args]

    def _agy_there(self) -> str:
        """The conversation's id in Antigravity's cloud. The one it notes when it starts is only
        this computer's, and doesn't open it again: its overview does, by the title it gave it."""
        title = " ".join(str(self.task.get("title") or "").split())
        if self.task.get("there") or not title:
            return str(self.task.get("there") or "")
        self._status("Looking for its conversation")
        log_file = _log_file()
        view = Screen(COLUMNS, 50)
        state = {"next": 0.0, "opened": False, "over": 0.0, "steps": 0}

        def enough(text: str) -> bool:
            now = time.monotonic()
            nothing = "no matching conversations" in text.lower()
            state["over"] = state["over"] or (now + 4 if nothing else 0.0)  # (it's still loading?)
            if state["opened"] and _opened(log_file):
                return True
            shown = any(agy.rows(view))
            return bool(state["over"]) and now > state["over"] and not shown

        def keys(text: str) -> str | None:
            now, rows = time.monotonic(), agy.rows(view)
            if state["opened"] or now < state["next"] or not (rows or agy.folded(view)):
                return None
            state["next"], state["steps"] = now + 0.6, state["steps"] + 1
            if state["steps"] > 30:
                return None
            if agy.folded(view):
                return "\x1b[C"
            same = [here for name, here in rows if agy.same_title(name, title)]
            if len(same) != 1:
                return None  # two with that title: neither is surely this one
            if same[0]:
                state["opened"] = True
                return "\r"
            return "\x1b[B"

        try:
            self.terminal(
                self._agy_command(log_file, "agentview", title), self.folder, env=self.env,
                seconds=FIND_SECONDS, enough=enough, stop=self._stop, keys=keys, screen=view,
            )  # fmt: skip
            found = _opened(log_file) if state["opened"] else ""
        except TerminalError as e:
            log.info("Codoh: couldn't look for Antigravity's conversation: %s", e)
            found = ""
        finally:
            log_file.unlink(missing_ok=True)
        if found:
            self._tell(there=found)
        return found

    def _agy(self, prompt: str) -> None:
        """Its terminal, with a message ("": only to look on, after Codoh was closed)."""
        log_file = _log_file()
        command = self._agy_command(log_file)
        there = str(self.task.get("there") or "")
        if there:
            command.append(f"--conversation={there}")
        if prompt:
            command += [*flags("antigravity", self.model, self.effort), "-i", shortened(prompt)]
        view = Screen(COLUMNS, agy.ROWS)
        screen = {"state": "", "since": time.monotonic(), "worked": False, "esc": 0, "esc_at": 0.0}
        ended, hang_up = self._ended, self._hang_up  # an older turn's terminal says nothing more

        def read_id() -> None:
            if self.task.get("id"):
                return
            try:
                found = _AGY_ID.search(log_file.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                return
            if found:
                self._tell(id=found[1], url=PAGES["antigravity"])

        def busy() -> bool:
            return screen["state"] in (agy.WORKING, agy.ASKS)

        def keys(text: str) -> str | None:
            now = time.monotonic()
            if self._stop.is_set():
                # Stop: Esc ends the remote agent's turn (a question on its screen goes first)
                if self._marked or not busy() or screen["esc"] >= 4 or now < screen["esc_at"] + 2:
                    return None
                screen["esc"], screen["esc_at"] = screen["esc"] + 1, now
                return "\x1b"
            return self._next_key(agy.question(view)) if screen["state"] == agy.ASKS else None

        def enough(text: str) -> bool:
            screen["over"] = over(text)
            return screen["over"]

        def over(text: str) -> bool:
            if hang_up.is_set():
                return True
            read_id()
            now, state = time.monotonic(), agy.state(view)
            if state != screen["state"]:
                screen.update(state=state, since=now)
            quiet = now - screen["since"]
            title = agy.report(view).get("title", "")
            if title and screen["worked"] and title != self.task.get("title"):
                self._tell(title=title)
            if self._stop.is_set() and self._marked:
                return True  # Mark done: the wait ends, nothing is pressed
            if self._stop.is_set():  # Stop: once its turn has ended (or it never began)
                if not screen["esc"]:
                    return not busy()
                if not busy() and now - screen["esc_at"] > 1.0:
                    self._stopped_there = True
                    return True
                return now - screen["esc_at"] > STOP_ESC_SECONDS
            self._asks(state, agy.question(view) if state == agy.ASKS else None, quiet, view)
            screen["worked"] = screen["worked"] or busy() or state == agy.DONE
            if not screen["worked"]:
                if needs_you(text, self.agent):
                    return True
                # looking on: it was over already when it still says nothing after a while
                return not prompt and state == agy.IDLE and quiet > self.settle_seconds / 2
            if state == agy.DONE:
                return quiet > min(2.0, self.settle_seconds)
            return state == agy.IDLE and quiet > self.settle_seconds / 3

        def hold() -> None:
            try:
                said = self.terminal(
                    command, self.folder, env={**self.env, **agy.REPORTS}, seconds=WATCH_SECONDS,
                    enough=enough, stop=hang_up, keys=keys, screen=view,
                )  # fmt: skip
                if hang_up.is_set():
                    return  # its answer has arrived already, or Codoh closes
                read_id()
                if screen["worked"] and not screen.get("over"):  # it closed by itself: not done
                    self._attached = False
                    self._tell(quiet=LOST_SIGHT)
                    return
                self._last_words = agy.said(view)
                wrong = agy.problem(view)
                if wrong:
                    self._failure = agy_problem(wrong)
                elif prompt and not screen["worked"]:
                    why = f"Antigravity didn't start it: {last_lines(said)}"
                    self._failure = needs_you(said, self.agent) or why
            except Exception as e:
                known = isinstance(e, TerminalError)
                log.warning("Codoh: Antigravity's terminal broke: %s", e, exc_info=not known)
                if screen["worked"] and self._ended is ended:  # it goes on there: only its branch
                    self._attached = False
                    self._tell(quiet=LOST_SIGHT)
                else:
                    self._failure = str(e) if known else "Antigravity's terminal didn't work."
            finally:
                if self._ended is ended:
                    self._asks("", None, 0.0, view)
                    if self._attached:
                        ended.set()
                log_file.unlink(missing_ok=True)

        self._attached = True
        threading.Thread(target=hold, name="codoh-cloud-agy", daemon=True).start()
        try:
            self._started("Antigravity")
        except CloudError:
            self._stop.set()  # its terminal closes too
            raise

    # ----- what Antigravity asks: a card in the chat, answered on its screen -----

    def _asks(self, state: str, now, quiet: float, view: Screen) -> None:
        """Keeps the chat's card with the question on the screen: a new one, or one that's gone
        (answered on its page). One Codoh can't read is said too: never just "working"."""
        gone, new = "", None
        with self._asking:
            asked = self._asked
            if asked and (now is None or now.key != asked["question"].key):
                # (for a moment the screen shows neither the question nor what follows)
                if state != agy.ASKS or now is not None:
                    gone = "" if asked["wanted"] else asked["id"]
                    self._asked = asked = None
            elif asked and asked["wanted"] and time.monotonic() - asked["at"] > ANSWER_SECONDS:
                self._asked = asked = None  # the answer didn't take: it's asked again
            if now is not None and asked is None:
                self._numbers += 1
                new = {"id": f"agy-{self._numbers}", "question": now, "wanted": {}, "pressed": [],
                       "at": time.monotonic(), "shown": None}  # fmt: skip
                if now.kind == "permission" and now.yes() and self._always:
                    new["wanted"] = {"pick": now.yes()}
                self._asked = new
        if gone:
            self.on_event({"type": "withdrawn", "id": gone})
        if new is not None and not new["wanted"]:
            self.on_event(asked_event(new["id"], new["question"]))
        unread = ""
        if (state == agy.ASKS and now is None and quiet > UNREAD_SECONDS and not self._asked) or (
            state == "" and quiet > UNKNOWN_SECONDS
        ):
            words = agy.report(view).get("msg") or last_lines(view.text())
            unread = f"{NAMES[self.agent]} waits for you there: {words}"[:400]
        if bool(unread) != bool(self.task.get("needs")):
            self._tell(needs=unread)

    def _next_key(self, now) -> str | None:
        with self._asking:
            asked = self._asked
            if now is None or not asked or not asked["wanted"] or now.key != asked["question"].key:
                return None
            moment = time.monotonic()
            # one key at a time: the next when the screen shows what the last one did
            if asked["pressed"] and now == asked["shown"] and moment - asked["pressed_at"] < 2.0:
                return None
            key = agy.next_key(now, asked["wanted"], asked["pressed"])
            asked["pressed"].append(key)
            asked.update(shown=now, pressed_at=moment)
            return key or None

    def _reply(self, request_id, allow: bool, data, rules) -> None:
        with self._asking:
            asked = self._asked
            if not asked or asked["id"] != str(request_id) or asked["wanted"]:
                log.info("Codoh: Antigravity no longer waits for %s", request_id)
                return
            question = asked["question"]
            if question.kind == "permission" and question.yes():
                self._always = self._always or (allow and bool(rules))
                pick = question.yes() if allow else question.no()
                wanted = {"pick": pick} if pick else {"skip": True}
            else:
                said = (data or {}).get("answers") or {}
                words = str(said.get(question.text or question.title) or "").strip()
                wanted = picked(question, words) if allow and words else {"skip": True}
            asked.update(wanted=wanted, at=time.monotonic())

    def _started(self, name: str) -> None:
        """Wait until the task has its id (the program runs beside us), or CloudError."""
        until = time.monotonic() + START_SECONDS
        while not self.task.get("id") and not self._stop.is_set():
            if self._ended.wait(0.05):
                break
            if time.monotonic() > until:
                raise CloudError(f"{name}'s cloud didn't start in time. Try again.")
        if self._failure and not self.task.get("id"):
            raise CloudError(self._failure)

    # ----- waiting for the work -----

    def _wait(self) -> None:
        """Until its answer is on the branch, or the program says it's over; for one that can't
        be asked and left no answer: until its work stays the same for long."""
        began = time.monotonic()
        until = began + WATCH_SECONDS
        latest, since = "", began
        asks = {"next": began, "worked": False, "idle": 0, "misses": 0}
        while not self._stop.is_set() and not self._ended.is_set():
            head, now = self._look(), time.monotonic()
            if head and head != self.task["seen"] and head != latest:
                latest, since = head, now
                if self.task.get("quiet"):
                    self._tell(quiet="")
                if self._read_answer(head):
                    return
                self._status("Its first work has arrived")
            known = self.agent == "claude" and self._ask_how(asks, now - began)
            if known and asks["idle"] >= 2:
                return
            itself = self._attached or self._process is not None  # it says when it's over
            if latest and not itself and not known and now - since >= self.unsaid_seconds:
                return
            still = now - max(since, self._heard) >= self.quiet_seconds
            if still and not self._attached and not known and not self.task.get("quiet"):
                self._tell(quiet=QUIET.format(site=SITES[self.agent]))
            if now > until and not self._waits_for_you():
                raise CloudError("Nothing came from the cloud in a day. Open the task to see why.")
            ends = now + self.poll_seconds
            while time.monotonic() < ends and not self._stop.is_set():
                if self._ended.wait(min(0.2, self.poll_seconds)):
                    break
        if self._failure and not self._stop.is_set():
            raise CloudError(self._failure)

    def _ask_how(self, asks: dict, waited: float) -> bool:
        """How Claude's cloud says the session goes, now and then. False: it doesn't say."""
        now = time.monotonic()
        if asks["misses"] >= 3 or not self.task.get("id"):
            return False  # an older Claude Code, or a session it doesn't list
        if now < asks["next"]:
            return bool(self._session)
        said = self.ask(self.exe, self.task["id"], self.folder, self.env)
        asks["next"] = time.monotonic() + self.ask_seconds
        if said is None or said["status"] not in ("running", "idle", "requires_action"):
            asks["misses"] += 1
            self._session = {}
        else:
            asks["misses"], self._session = 0, said
        status = self._session.get("status", "")
        asks["worked"] = asks["worked"] or status in ("running", "requires_action")
        # (a message that was just sent: it's still idle for a moment)
        over = status == "idle" and (asks["worked"] or waited > BOOT_SECONDS)
        asks["idle"] = asks["idle"] + 1 if over else 0
        needs = ""
        if status == "requires_action":
            needs = WAITS_THERE.format(name=NAMES["claude"], site=SITES["claude"])
            needs = f"{needs} {self._session['detail']}".strip()
        if bool(needs) != bool(self.task.get("needs")):
            self._tell(needs=needs, quiet="")
        elif self._session and self.task.get("quiet"):
            self._tell(quiet="")
        return bool(self._session)

    def _waits_for_you(self) -> bool:
        return self._asked is not None or bool(self.task.get("needs"))

    def _read_answer(self, head: str) -> bool:
        """Is this its closing commit? Its message is kept."""
        try:
            fetch(Path(self.task["root"]), self.task["branch"])
            self._answer = answer_in(Path(self.task["root"]), head)
        except CloudError as e:
            log.info("Codoh: couldn't read the cloud's last commit now: %s", e)
        return self._answer is not None

    def _look(self) -> str:
        """The newest commit of the task's branch ("" when it can't be read now). Claude may
        have pushed to a branch of its own: one that goes on from our copy is the task's."""
        root, branch = Path(self.task["root"]), self.task["branch"]
        try:
            found = heads(root, branch, *(["claude/*"] if self.agent == "claude" else []))
            head = found.pop(branch, "")
            if head and head != self.task["seen"]:
                return head
            known = self.task.setdefault("others", [])
            for name, sha in found.items():
                if name in known or sha == self.task["base"]:
                    continue
                fetch(root, name)
                ours = gitops._run(
                    root, "merge-base", "--is-ancestor", self.task["base"], sha, check=False
                )
                if ours.returncode == 0:
                    self._tell(branch=name)
                    return sha
                known.append(name)
            return head
        except (CloudError, GitFailed) as e:
            log.info("Codoh: couldn't look at the cloud's branch now: %s", e)
            return ""

    def _finish(self) -> None:
        head, seen = self._look(), self.task["seen"]
        root = Path(self.task["root"])
        made: dict = {"commits": [], "stat": ""}
        if head and head != seen:
            fetch(root, self.task["branch"])
            made = work(root, self.task["base"], seen, head)
            self._answer = answer_in(root, head)
        words = self._answer or ("" if self._said else self._last_words)
        if words:
            self.on_event({"type": "text", "delta": words})
        elif made["commits"]:
            listed = "\n".join(f"- {c['title']}" for c in made["commits"][:12])
            stat = made["stat"] or "no files changed"
            self.on_event({"type": "text", "delta": f"Back from the cloud: {stat}.\n\n{listed}"})
        elif not self._said and self._session.get("detail"):
            words = SAID_THERE.format(site=SITES[self.agent], detail=self._session["detail"])
            self.on_event({"type": "text", "delta": words})
        elif not self._said:
            self.on_event({"type": "text", "delta": NO_CHANGES.format(site=SITES[self.agent])})
        commits = [*made["commits"], *self.task.get("commits", [])][:50]
        asks = bool(questions.extract(words)[1]) or (
            self._answer is None and bool(self._session.get("wants"))
        )
        self._tell(state=ASKED if asks else READY if commits else DONE, seen=head or seen,
                   commits=commits, stat=made["stat"] or self.task.get("stat", ""), needs="",
                   quiet="")  # fmt: skip
