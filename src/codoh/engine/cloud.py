"""Cloud tasks: a chat's agent works on the maker's computers instead of this one.

One task is one copy of your work on one branch:

1. `snapshot` commits the folder as it is now (unsaved work too, never key files) without touching
   your branch, your index or your files, and pushes that commit to a temporary branch.
2. The agent's own program starts it with your own plan: `claude --cloud`, `codex exec --cloud`,
   `agy --remote-agent`. It's told to get that branch, and to push its work back to it.
3. `CloudAgent` waits: Codex says when it's done; the others are done when their work arrives on
   the branch (there is no way to read their answer from here, the card links to it).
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
from abdoh_core.pty import TerminalError, run_in_terminal
from codoh.engine import gitops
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
SETTLE_SECONDS = 45.0  # nothing more pushed for this long: the work is all there
START_SECONDS = 180.0
WATCH_SECONDS = 24 * 3600.0
PROMPT_CHARS = 24_000  # Windows takes a command line of 32,767
RUNNING, READY, DONE, STOPPED, FAILED, BROUGHT = (
    "running", "ready", "done", "stopped", "failed", "brought",
)  # fmt: skip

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
         "antigravity": ("model", "effort")}  # fmt: skip
# Codoh's modes in Claude's cloud. A cloud session refuses bypassPermissions, so Full access is
# Accept edits there, which runs commands too. Ask: its own default (it asks on claude.ai).
CLAUDE_MODES = {"plan": "plan", "auto_edit": "acceptEdits", "full": "acceptEdits"}
CLAUDE_EFFORTS = ("low", "medium", "high", "xhigh", "max")
AGY_EFFORTS = ("none", "low", "medium", "high", "xhigh", "max")
# Stopped from here: Antigravity (its terminal stays attached to the remote agent, and Esc ends
# its turn). Claude's cloud can't be: attaching to a session isn't open to every account and
# nothing else in Claude Code stops one. Codex: not checked.
STOPPABLE = ("antigravity",)
SITES = {"claude": "claude.ai", "codex": "ChatGPT", "antigravity": "Antigravity"}
STOP_ESC_SECONDS = 12.0  # Antigravity: how long its turn may take to end after Esc
TRUST = re.compile(r"trust this folder\?", re.I)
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
NO_CHANGES = "The cloud task is done. It pushed no changes; open the task to read its answer."

_SESSION = re.compile(r"\b(session_[A-Za-z0-9_-]{6,})")
_CLAUDE_URL = re.compile(r"https://claude\.ai/code/[^\s\"')\]]+")
_AGY_ID = re.compile(r"(?:Created|Streaming) conversation ([0-9a-fA-F-]{36})")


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
        if tab:
            commits.append({"sha": sha, "title": title})
    return {"commits": commits, "stat": _git(root, "diff", "--shortstat", base, head).strip()}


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

_helps: dict[tuple, bool] = {}


def has_cloud(agent: str, exe: Path | None) -> bool:
    """Does this version of the agent's program know the cloud? (asked once per version)"""
    if exe is None or agent not in FLAGS:
        return False
    try:
        key = (agent, str(exe), Path(exe).stat().st_mtime)
    except OSError:
        return False
    if key not in _helps:
        args, flag = FLAGS[agent]
        try:
            done = subprocess.run(
                [str(exe), *args], capture_output=True, timeout=20, env=child_env(),
                stdin=subprocess.DEVNULL, creationflags=NO_WINDOW,
            )  # fmt: skip
        except (OSError, subprocess.TimeoutExpired):
            return False  # asked again next time
        _helps[key] = flag.encode() in done.stdout + done.stderr
    return _helps[key]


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


def opening(text: str, task: dict) -> str:
    branch, web = task["branch"], task.get("web") or ""
    clone = f"If the repository isn't here yet, clone {web} first. " if web else ""
    return (
        f"{clone}Before anything else run: git fetch origin {branch} && git checkout -B {branch} "
        f"FETCH_HEAD\nThat branch has my latest work. When you're done, commit your changes and "
        f"push them to {branch} on origin (if you may not push there, to a branch of your own). "
        f"Don't open a pull request.\n\nYour task:\n{text}"
    )


def following(text: str) -> str:
    return f"{text}\n\n(When you're done, commit and push to the same branch again.)"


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

    # ----- what the manager asks -----

    def send(self, text: str, images=None) -> None:
        if images:
            self.on_event({"type": "note", "text": "Pictures stay here: the cloud gets text."})
        self._begin(lambda: self._start(text))

    def watch(self) -> None:
        """Codoh was closed meanwhile: wait for the task's work again."""
        self._begin(lambda: None)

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
        """The cloud never asks here."""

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
        self._ended.clear()
        self._marked, self._failure, self._said = False, "", False
        self._stopped_there = False
        self._hang_up.clear()
        self.last_used = time.monotonic()
        threading.Thread(target=self._turn, args=(first,), name="codoh-cloud", daemon=True).start()

    def _status(self, text: str) -> None:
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
                self._tell(state=STOPPED)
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
            self._tell(state=FAILED)
            done["error"] = str(e) if known else "Something went wrong with the cloud task."
        finally:
            self.last_used = time.monotonic()
            self._kill()
        self.on_event(done)

    def _start(self, text: str) -> None:
        if going(self.task, self.agent):
            self._tell(state=RUNNING, started=time.time())
            prompt = following(text)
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
                stat="", state=RUNNING, started=time.time(), others=sorted(others),
            )  # fmt: skip
            prompt = opening(text, self.task)
        if self._stop.is_set():
            return
        self._status(f"Starting {NAMES[self.agent]} in the cloud")
        start = {"claude": self._claude, "codex": self._codex, "antigravity": self._agy}
        try:
            start[self.agent](prompt)
        except (CloudError, OSError, TerminalError) as e:
            self._forget_branch()
            raise CloudError(str(e)) from e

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
        trusted: list[float] = []

        def keys(text: str) -> str | None:
            # The empty checkout Codoh made in your folder is new to Claude Code: it asks once
            # whether to trust it. You chose the folder in Codoh: yes (down to it, Enter).
            if TRUST.search(text) and not trusted:
                trusted.append(time.monotonic())
                return "\x1b[B\r"
            return None

        def enough(text: str) -> bool:
            if claude_task(text) and not found_at:
                found_at.append(time.monotonic())
            # it ends by itself right after; this is for one that stays open
            waited = bool(found_at) and time.monotonic() - found_at[0] > 8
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
                stop=self._stop, keys=keys,
            )  # fmt: skip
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
        kind, item = event.get("type"), event.get("item") or {}
        if kind == "thread.started" and event.get("thread_id"):
            self._tell(id=str(event["thread_id"]))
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

    def _agy(self, prompt: str) -> None:
        handle, name = tempfile.mkstemp(prefix="codoh-agy-", suffix=".log")
        os.close(handle)
        log_file = Path(name)
        command = [str(self.exe), "--remote-agent", f"--log-file={log_file}"]
        if self.task.get("id"):
            command.append(f"--conversation={self.task['id']}")
        command += [*flags("antigravity", self.model, self.effort), "-i", shortened(prompt)]
        screen = {"text": "", "quiet": time.monotonic(), "worked": False, "esc": 0.0}

        def read_id() -> None:
            if self.task.get("id"):
                return
            try:
                found = _AGY_ID.search(log_file.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                return
            if found:
                self._tell(id=found[1])

        def working_now(text: str) -> bool:
            return text.rfind("esc to cancel") > text.rfind("? for shortcuts")

        def keys(text: str) -> str | None:
            # Stop: Esc ends the remote agent's turn (its screen says "esc to cancel")
            if self._stop.is_set() and not self._marked and not screen["esc"] and working_now(text):
                screen["esc"] = time.monotonic()
                return "\x1b"
            return None

        def enough(text: str) -> bool:
            read_id()
            if text != screen["text"]:
                screen.update(text=text, quiet=time.monotonic())
            if self._stop.is_set() and self._marked:
                return True  # Mark done: the wait ends, nothing is pressed
            if self._stop.is_set():  # Stop: once its turn has ended (or it never began)
                if not screen["esc"]:
                    return not working_now(text)
                since = time.monotonic() - screen["esc"]
                if not working_now(text) and since > 1.0:
                    self._stopped_there = True
                    return True
                return since > STOP_ESC_SECONDS
            working, idle = text.rfind("esc to cancel"), text.rfind("? for shortcuts")
            screen["worked"] = screen["worked"] or working >= 0
            if not screen["worked"]:
                return bool(needs_you(text, self.agent))
            return idle > working and time.monotonic() - screen["quiet"] > self.settle_seconds / 3

        def hold() -> None:
            try:
                said = self.terminal(
                    command, self.folder, env=self.env, seconds=WATCH_SECONDS, enough=enough,
                    stop=self._hang_up, keys=keys,
                )  # fmt: skip
                read_id()
                if not screen["worked"]:
                    why = f"Antigravity didn't start it: {last_lines(said)}"
                    self._failure = needs_you(said, self.agent) or why
            except TerminalError as e:
                self._failure = str(e)
            finally:
                self._ended.set()
                log_file.unlink(missing_ok=True)

        threading.Thread(target=hold, name="codoh-cloud-agy", daemon=True).start()
        try:
            self._started("Antigravity")
        except CloudError:
            self._stop.set()  # its terminal closes too
            raise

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
        """Until the program says it's over, or its work is on the branch and stays the same."""
        until = time.monotonic() + WATCH_SECONDS
        latest, since = "", 0.0
        while not self._stop.is_set() and not self._ended.is_set():
            head, now = self._look(), time.monotonic()
            if head and head != self.task["seen"]:
                if head != latest:
                    latest, since = head, now
                    self._status("Its first work has arrived")
                elif now - since >= self.settle_seconds and self._process is None:
                    return  # (Codex is still connected: it says itself when it's done)
            if now > until:
                raise CloudError("Nothing came from the cloud in a day. Open the task to see why.")
            ends = now + self.poll_seconds
            while time.monotonic() < ends and not self._stop.is_set():
                if self._ended.wait(min(0.2, self.poll_seconds)):
                    break
        if self._failure and not self._stop.is_set():
            raise CloudError(self._failure)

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
        if made["commits"]:
            listed = "\n".join(f"- {c['title']}" for c in made["commits"][:12])
            stat = made["stat"] or "no files changed"
            self.on_event({"type": "text", "delta": f"Back from the cloud: {stat}.\n\n{listed}"})
        elif not self._said:
            self.on_event({"type": "text", "delta": NO_CHANGES})
        commits = [*made["commits"], *self.task.get("commits", [])][:50]
        self._tell(state=READY if commits else DONE, seen=head or seen, commits=commits,
                   stat=made["stat"] or self.task.get("stat", ""))  # fmt: skip
