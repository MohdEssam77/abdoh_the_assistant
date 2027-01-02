"""Claude through your Claude subscription: Claude Code in headless mode (`claude -p`).

One `claude -p` process is kept open per conversation (requests go in on its stdin, one JSON line
each), so answers start sooner and Claude remembers what was said. It runs in an empty folder
(~/.abdoh/claude) with Abdoh's own system
prompt, only the tools Abdoh allows, no plugins/MCP/CLAUDE.md (--safe-mode), your Claude Code
settings ignored (--restricted), nothing saved to your Claude Code history, and anything that
would need permission denied.

Connectors (claude.connectors): the services you connected at claude.ai (Gmail, Google
Calendar, ...) only load without --safe-mode and --strict-mcp-config. With connectors on, those
two are left out; --restricted still keeps your settings, hooks, plugins and CLAUDE.md out, and
only the tools of the connectors you allowed are permitted (a server-wide rule such as
mcp__claude_ai_Gmail); anything else needs permission, which is denied. Checked with Claude Code
2.1.327: the connectors are ready a few seconds after the process starts (warm_up), and a
connector that isn't allowed is refused. Their tools' descriptions are long (about 65,000 tokens
for Google's five, in every conversation, also for "skip this song"), so Claude gets Claude Code's
ToolSearch with them: it's told the tools' names, and loads a description when it needs that tool
(ABDOH_EPIC_28.md, story 381).

With claude.allow_files, Claude can also read and change files in your home folder (--add-dir)
and run PowerShell commands; otherwise file access is limited to that empty folder. Requests go
in on stdin, never on the command line. API keys are removed from its environment so the
subscription (not an API account) pays for it.
"""

import base64
import json
import logging
import re
import subprocess
import sys
import tempfile
import threading
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path

from abdoh.about import about
from abdoh.claude import changing
from abdoh.claude.brain import (
    SEEK,
    SIGNED_OUT,
    UNREACHABLE,
    Brain,
    BrainError,
    added_since,
    image_type,
    marked_prompt,
    raw_system,
    stamp,
)
from abdoh.config import Config
from abdoh_core.proc import (
    _KNOWN_FOLDERS,  # noqa: F401
    _STRIPPED_ENV,  # noqa: F401
    COMMAND_LIMITS,  # noqa: F401
    FAILED,
    LIMIT,
    NO_WINDOW,
    NOT_SIGNED_IN,
    _exe_name,  # noqa: F401
    _shell_folder,  # noqa: F401
    _version,  # noqa: F401
    auth_status,
    child_env,
    describe_status,
    editor_binaries,
    error_message,
    find_claude_code,  # noqa: F401
    limit_message,
    user_folders,
)

log = logging.getLogger(__name__)

WORKDIR = Path.home() / ".abdoh" / "claude"
SCREENSHOT = "screenshot.png"
# Tools for working with your files (claude.allow_files), on top of Read.
FILE_TOOLS = ["Write", "Edit", "Glob", "Grep", "PowerShell" if sys.platform == "win32" else "Bash"]

WEB_TOOLS = ("WebSearch", "WebFetch")
FIND_TOOLS = "ToolSearch"  # a connector's tools are loaded when Claude looks for them

# What to show (and say) while Claude uses a tool.
TOOL_ACTIVITY = {
    "WebSearch": "Searching the web",
    "WebFetch": "Reading a web page",
    "Read": "Looking at a file",
    "Glob": "Looking through some files",  # yours, or Abdoh's own guide
    "Grep": "Looking through some files",
    "Write": "Writing a file",
    "Edit": "Changing a file",
    "PowerShell": "Running a command",
    "Bash": "Running a command",
}

# Shown, never said: a command is usually something done for you ("skip 10 seconds"), and
# saying so only gets in the way (story 195).
QUIET_ACTIVITY = frozenset({"Running a command"})

TOO_SLOW = "Claude took too long to answer."
# After an interrupt, Claude Code confirms within a few hundredths of a second. If it hasn't
# after this long, it is stopped and a fresh one is started.
INTERRUPT_SECONDS = 3.0
START_FAILED = "I couldn't start Claude Code."


def connector_rule(name: str) -> str:
    """The permission rule for all of a claude.ai connector's tools: "Google Calendar" ->
    "mcp__claude_ai_Google_Calendar"."""
    return "mcp__" + re.sub(r"[^A-Za-z0-9_-]", "_", f"claude.ai {name}")


_MCP_LINE = re.compile(r"^claude\.ai (?P<name>.+?): \S+ - (?P<status>.+)$")


def list_connectors(exe: Path, run=subprocess.run, workdir: Path = WORKDIR) -> list[dict]:
    """The services connected to your Claude account (claude.ai → Settings → Connectors), as
    Claude Code sees them: [{"name": "Gmail", "status": "connected" | "sign in" | "failed"}].
    Raises BrainError if Claude Code couldn't tell."""
    workdir.mkdir(parents=True, exist_ok=True)
    try:
        result = run(
            [str(exe), "mcp", "list"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            cwd=workdir,
            env=child_env(),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        raise BrainError(f"Couldn't ask Claude Code about your connectors ({e}).") from e
    found = []
    for line in (result.stdout or "").splitlines():
        match = _MCP_LINE.match(line.strip())
        if not match:
            continue
        status = match["status"].lower()
        if "connected" in status and "fail" not in status:
            state = "connected"
        elif "auth" in status or "sign" in status:
            state = "sign in"
        else:
            state = "failed"
        found.append({"name": match["name"], "status": state})
    return found


def plan_models(exe: Path, popen=subprocess.Popen, workdir: Path = WORKDIR) -> list[dict]:
    """The models your plan has in Claude Code, each with its efforts ({"id", "name",
    "efforts"}; "" is Claude Code's default). It says so as it starts: Claude isn't asked
    anything, and it takes about a quarter of a second."""
    from abdoh_core.ai.agents.claude import models_from

    brain = ClaudeCodeBrain(Config(), exe, popen=popen, workdir=workdir, folders={},
                            keep_warm=False)  # fmt: skip
    session = brain._start(raw=True)
    limit = threading.Timer(15, session.proc.kill)
    limit.daemon = True
    limit.start()
    ask = {"type": "control_request", "request_id": "abdoh-models"}
    ask["request"] = {"subtype": "initialize", "hooks": None}
    try:
        session.proc.stdin.write(json.dumps(ask) + "\n")
        session.proc.stdin.flush()
        for line in session.proc.stdout:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(event, dict) and event.get("type") == "control_response":
                found = models_from((event.get("response") or {}).get("response") or {})
                return [{**m, "id": "" if m["id"] == "default" else m["id"]} for m in found]
    except (OSError, ValueError):
        log.debug("Claude Code didn't say its models", exc_info=True)
    finally:
        limit.cancel()
        session.close()
    raise BrainError("Couldn't ask Claude Code for your plan's models.")


def limit_error(resets_at=None) -> BrainError:
    """Claude's usage limit was reached: the message to speak, marked as a limit."""
    try:
        when = float(resets_at) if resets_at else None
    except (TypeError, ValueError):
        when = None
    return BrainError(limit_message(when), limit=True, resets_at=when)


def failure(detail: str) -> BrainError:
    """The error to raise for what Claude Code reported (a limit is marked as one)."""
    message = error_message(detail)
    if message == LIMIT:
        return limit_error()
    return BrainError(message, kind=SIGNED_OUT if message == NOT_SIGNED_IN else "")


def read_events(lines: Iterable[str], on_tool=None, on_step=None) -> Iterator[str]:
    """Yield one reply's text from Claude Code's `--output-format stream-json` lines, up to its
    "result" line (the lines after it belong to the next reply).

    Uses the streamed text deltas (--include-partial-messages); a new line separates text from
    different messages (e.g. before and after a web search). `on_tool(name)` is called when
    Claude starts using a tool, and `on_step(name, input)` once its input is complete (the
    message with it arrives). Raises BrainError for errors and usage limits.
    """
    said = False
    new_message = False
    for line in lines:
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = event.get("type")
        if kind == "stream_event":
            inner = event.get("event") or {}
            delta = inner.get("delta") or {}
            if inner.get("type") == "message_start" and said:
                new_message = True
            elif inner.get("type") == "content_block_start":
                block = inner.get("content_block") or {}
                if block.get("type") in ("tool_use", "server_tool_use"):
                    if said:
                        yield "\n"  # what Claude said before the tool is complete: speak it now
                    if on_tool:
                        on_tool(str(block.get("name") or ""))
            elif inner.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
                text = delta.get("text") or ""
                if text:
                    if new_message:
                        text, new_message = "\n" + text, False
                    said = True
                    yield text
        elif kind == "assistant" and on_step:
            for block in (event.get("message") or {}).get("content") or []:
                if isinstance(block, dict) and block.get("type") in ("tool_use", "server_tool_use"):
                    on_step(str(block.get("name") or ""), block.get("input") or {})
        elif kind == "rate_limit_event":
            info = event.get("rate_limit_info") or {}
            if info.get("status") == "rejected":
                raise limit_error(info.get("resetsAt"))
        elif kind == "result":
            log_usage(event.get("usage"))
            if event.get("is_error") or event.get("subtype", "success") != "success":
                if not said:
                    log.warning("Claude Code reported an error: %s", str(event)[:300])
                    raise failure(str(event.get("result") or ""))
            elif not said and event.get("result"):
                yield str(event["result"])
            return
    if not said:
        raise BrainError(FAILED)


def log_usage(usage) -> None:
    """What a reply used, in the log: to see where the user's plan goes."""
    if not isinstance(usage, dict):
        return
    counts = [
        int(usage.get(k) or 0)
        for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    ]
    new, kept, read = counts
    answered = int(usage.get("output_tokens") or 0)
    log.info("Tokens: %d new, %d from the cache, %d answered", new + kept, read, answered)


def activity(tool: str) -> str:
    """A few words for what Claude is doing with this tool."""
    return TOOL_ACTIVITY.get(tool, "Working on it")


class _Session:
    """One running Claude Code process: a conversation that stays open."""

    def __init__(self, proc, stderr):
        self.proc = proc
        self.stderr = stderr  # a temporary file with what it printed about errors
        # The instructions it has (Abdoh's): the fixed ones, and the notes for its first message
        self.told = ("", "")
        self.begun = False  # its first message was sent
        self.turns = 0
        self.busy = False
        # The request being read from it (see ClaudeCodeBrain._ask and detach):
        self.timer = None  # kills it after the time limit
        self.timed_out = False
        self.stopped_now = False  # stop_now() asked it to stop: its end isn't an error
        self.detached = False  # it goes on in the background: retired when it ends
        self.extra = False  # a second one, while the conversation was busy: closed after

    def alive(self) -> bool:
        return self.proc.poll() is None

    def error_text(self) -> str:
        try:
            self.proc.wait(timeout=5)
            self.stderr.seek(0)
            return self.stderr.read().decode("utf-8", "replace").strip()[-500:]
        except Exception:
            return ""

    def close(self) -> None:
        try:
            if self.proc.poll() is None:
                self.proc.kill()
            self.proc.wait(timeout=5)
        except Exception:
            log.debug("Couldn't stop Claude Code cleanly", exc_info=True)
        for stream in (self.proc.stdin, self.proc.stdout, self.stderr):
            try:
                if stream is not None:
                    stream.close()
            except Exception:  # noqa: S110 - already gone
                pass


class ClaudeCodeBrain(Brain):
    """Claude through Claude Code, kept open between requests.

    One `claude -p --input-format stream-json` process serves a whole conversation: each request
    is one line on its stdin. Starting it costs about a second, so it's started ahead of time
    (`warm_up`), and Claude remembers what was said. A fresh one replaces it after MAX_TURNS
    requests, after IDLE_SECONDS without any, or on an error. A reply that is stopped early (you
    started talking) is interrupted, and the conversation goes on.
    """

    name = "Claude Code"
    account_id = "code"
    remembers = True

    @property
    def fresh(self) -> bool:
        """The next request starts a new conversation (none yet, it went quiet, or it's full):
        then it's told today's conversation (story 209)."""
        session = self._session
        return session is None or session.turns == 0 or session.turns >= self.MAX_TURNS

    MAX_TURNS = 40
    IDLE_SECONDS = 600.0

    def __init__(
        self,
        cfg: Config,
        exe: Path,
        popen=subprocess.Popen,
        run=subprocess.run,
        workdir: Path = WORKDIR,
        home: Path | None = None,
        folders: dict[str, Path] | None = None,
        timer=threading.Timer,
        keep_warm: bool = True,
    ):
        self.cfg = cfg
        self.exe = Path(exe)
        self.workdir = Path(workdir)
        self.home = Path(home or Path.home())
        if folders is None:
            folders = user_folders(self.home) if cfg.claude.allow_files else {}
        self.folders = folders
        # claude.folders: Claude may only work in these (empty: anywhere in your home folder).
        self.only = [Path(f).expanduser() for f in cfg.claude.folders if str(f).strip()]
        self._popen = popen
        self._run = run
        self._timer = timer
        self._keep_warm = keep_warm  # start a fresh process whenever one is retired
        self._session: _Session | None = None
        self._lock = threading.RLock()  # guards _session
        self._apart = threading.local()  # apart(): this thread asks in its own conversation
        self._idle = None  # the timer that retires a session nobody talks to
        self._closed = False
        self._interrupts = 0  # numbers the interrupt requests
        self._asking: _Session | None = None  # the session a reply is being read from
        self._started_with: tuple | None = None  # see same_setup
        # The screenshot was handed over and Claude hasn't read it yet: that Read is Abdoh
        # looking at the screen (it already said so), not "Looking at a file".

    def tools(self) -> list[str]:
        tools = ["Read"]
        if self.cfg.claude.allow_files:
            tools += FILE_TOOLS
        if self.cfg.claude.allow_web:
            tools += WEB_TOOLS
        return tools

    def file_dirs(self) -> list[Path]:
        """Where Claude may work with files: the folders you chose in Permissions, or else your
        home folder plus your main folders that live outside it."""
        if self.only:
            return list(dict.fromkeys(self.only))
        dirs = [self.home]
        for folder in self.folders.values():
            if not folder.is_relative_to(self.home) and folder not in dirs:
                dirs.append(folder)
        return dirs

    def command(self, prompt_file: Path, *, raw: bool | str = False) -> list[str]:
        """`raw`: a conversation apart, without tools (True, READ) or with those that look
        things up (SEEK)."""
        connectors: list[str] = []
        mine: list[str] = []
        if not raw or raw == SEEK:
            connectors = [connector_rule(name) for name in self.cfg.claude.connectors]
            mine = [t for t in self.tools() if not raw or t in WEB_TOOLS]
            mine += [FIND_TOOLS] if connectors else []
        tools = ",".join(mine)
        allowed = ",".join([*mine, *connectors])
        args = [
            str(self.exe),
            "-p",
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--verbose",
            "--include-partial-messages",
            "--safe-mode",
            "--restricted",
            "--no-session-persistence",
            "--strict-mcp-config",
            "--disable-slash-commands",
            "--permission-prompts",
            "none",
            "--system-prompt-file",
            str(prompt_file),
            "--tools",
            tools,
            "--allowedTools",
            allowed,
        ]
        if connectors:  # they only load without these two (see the module's docstring)
            args = [a for a in args if a not in ("--safe-mode", "--strict-mcp-config")]
        if not raw and self.cfg.claude.allow_files:
            for folder in self.file_dirs():
                args += ["--add-dir", str(folder)]
        if self.cfg.claude.effort:
            args += ["--effort", self.cfg.claude.effort]
        if self.cfg.claude.code_model:
            args += ["--model", self.cfg.claude.code_model]
        return args

    def instructions(self) -> str:
        return changing.whole(self._marked())

    def _marked(self) -> str:
        files = self.cfg.claude.allow_files
        return marked_prompt(
            self.cfg,
            connectors=self.cfg.claude.connectors,
            about=about(self.cfg, "code"),
            web=self.cfg.claude.allow_web,
            home=self.home if files else None,
            folders=self.folders if files else None,
            only=self.only if files else None,
            stamped=True,
        )

    def _setup(self) -> tuple:
        """Everything a running Claude Code process was started with."""
        return (
            self.command(Path("prompt")),
            changing.split(self._marked())[0],
            self.cfg.claude.timeout_seconds,
        )

    def same_setup(self, other) -> bool:
        """True if the conversation that's open was started exactly the way `other` (a brain
        made from the settings as they are now) would start one."""
        return (
            isinstance(other, ClaudeCodeBrain)
            and self._started_with is not None
            and self._started_with == other._setup()
        )

    def adopt(self, other: "ClaudeCodeBrain") -> None:
        """The open conversation goes on; what's new in `other`'s settings goes with the next
        message (see _added)."""
        self.cfg, self.folders, self.only = other.cfg, other.folders, other.only

    def status(self) -> str:
        self._find_moved()
        return describe_status(auth_status(self.exe, self._run))

    def _find_moved(self) -> None:
        """An editor's copy of Claude Code moves when the extension updates itself
        (anthropic.claude-code-2.1.330 -> 2.1.331, the old folder deleted): then use the newest
        copy, so Abdoh keeps working without a restart."""
        if self.exe.is_file() or "anthropic.claude-code-" not in str(self.exe):
            return
        newest = editor_binaries(self.home)
        if newest and newest[0] != self.exe:
            log.info("Claude Code moved with an update of the extension: now %s", newest[0])
            self.exe = newest[0]

    # ----- the process -----

    def _start(self, *, raw: bool | str = False) -> _Session:
        self._find_moved()
        try:
            self.workdir.mkdir(parents=True, exist_ok=True)
            kind = raw if isinstance(raw, str) else "raw"
            name = f"system-prompt-{kind}.txt" if raw else "system-prompt.txt"
            prompt_file = self.workdir / name
            # What changes in a day comes with the first message (abdoh/claude/changing.py)
            mine = ("", "") if raw else changing.split(self._marked())
            told = raw_system(self.cfg, raw, connectors=True) if raw else mine[0]
            prompt_file.write_text(told, "utf-8")
        except OSError as e:
            log.error("Couldn't prepare Claude Code workdir (%s): %s", self.workdir, e)
            raise BrainError(START_FAILED, kind=UNREACHABLE) from e
        stderr = tempfile.TemporaryFile()
        try:
            proc = self._popen(
                self.command(prompt_file, raw=raw),
                cwd=self.workdir,
                env=child_env(),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=stderr,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=NO_WINDOW,
            )
        except OSError as e:
            stderr.close()
            log.error("Couldn't start Claude Code (%s): %s", self.exe, e)
            raise BrainError(START_FAILED, kind=UNREACHABLE) from e
        log.debug("Claude Code started%s", " (raw)" if raw else "")
        session = _Session(proc, stderr)
        if not raw:
            self._started_with = self._setup()
            session.told = mine
        return session

    def _take_session(self) -> _Session:
        """The open conversation, or a new one. Marks it busy. While it's busy (work that went
        on in the background asks again), a separate one answers, closed when it's done."""
        if getattr(self._apart, "seconds", None):  # a check of its own (story 191)
            kept = getattr(self._apart, "session", None)
            if kept is not None and not kept.busy and kept.alive():
                kept.busy = True  # the same conversation, for the next step of the same work
                return kept
            extra = self._start(raw=getattr(self._apart, "raw", False))
            extra.busy = extra.extra = True
            self._apart.session = extra
            return extra
        with self._lock:
            session = self._session
            if session is not None and session.busy and session.alive():
                extra = self._start()
                extra.busy = extra.extra = True
                return extra
            if session is not None and not (session.alive() and session.turns < self.MAX_TURNS):
                self._retire(session)
                session = None
            if session is None:
                session = self._session = self._start()
            session.busy = True
            if self._idle is not None:
                self._idle.cancel()
                self._idle = None
            return session

    def _retire(self, session: _Session) -> None:
        with self._lock:
            if self._session is session:
                self._session = None
        session.close()

    def _rest(self, session: _Session) -> None:
        """A reply finished: keep the conversation, and retire it if nobody comes back."""
        with self._lock:
            session.busy = False
            session.turns += 1
            if self._closed:
                return self._retire(session)
            self._idle = self._timer(self.IDLE_SECONDS, self._went_quiet, args=(session,))
            self._idle.daemon = True
            self._idle.start()

    def _went_quiet(self, session: _Session) -> None:
        with self._lock:
            if self._session is not session or session.busy or self._closed:
                return
            log.debug("Claude Code conversation closed after a quiet while")
            self._retire(session)
        if self._keep_warm:
            self.warm_up()  # a fresh, empty one, ready for the next question

    def forget(self) -> None:
        with self._lock:
            if self._session is not None:
                self._session.turns = self.MAX_TURNS  # as if full: the next request starts anew

    def warm_up(self) -> None:
        """Start Claude Code now, in the background, so the next question doesn't wait for it."""

        def start() -> None:
            with self._lock:
                if self._closed or self._session is not None:
                    return
                try:
                    self._session = self._start()
                except BrainError:
                    pass  # reported when a question is asked

        threading.Thread(target=start, name="abdoh-claude-warm", daemon=True).start()

    def close(self) -> None:
        with self._lock:
            self._closed = True
            if self._idle is not None:
                self._idle.cancel()
            session, self._session = self._session, None
        if session is not None:
            session.close()

    # ----- asking -----

    def _added(self, session: _Session) -> str:
        """What comes before a message: with the conversation's first one the notes that change
        (as they are now), later what the user connected or changed since."""
        if not session.told[0]:
            return ""
        now = fixed, notes = changing.split(self._marked())
        if session.begun:
            news = added_since("\n".join(session.told), "\n".join(now))
        else:
            news = added_since(session.told[0], fixed) + notes
        if news and session.begun:
            log.info("Told Claude what was added to its instructions")
        session.told, session.begun = now, True
        if session is self._session and self._started_with is not None:
            command, _, seconds = self._started_with
            self._started_with = (command, fixed, seconds)  # it knows them: see same_setup
        return news

    def _for_new(self, session: _Session, prompt: str) -> str:
        """A conversation can begin in the middle of a request (the last one got full with its
        look-up, or its process ended): it's told what you talked about today."""
        if session.turns or getattr(self._apart, "seconds", None):
            return prompt
        return self.caught_up(prompt)

    def _send(self, session: _Session, prompt: str, image: bytes | None = None) -> None:
        raw = bool(getattr(self._apart, "raw", False))
        news = "" if raw else self._added(session)
        content = prompt if raw else stamp(prompt, state=self.state_now())
        if image:  # inline (story 265): no Read tool, no round trip for Claude to see it
            data = base64.standard_b64encode(image).decode("ascii")
            source = {"type": "base64", "media_type": image_type(image), "data": data}
            content = [{"type": "image", "source": source}, {"type": "text", "text": content}]
        if news:
            after = content if isinstance(content, list) else [{"type": "text", "text": content}]
            content = [{"type": "text", "text": news}, *after]
        message = {"type": "user", "message": {"role": "user", "content": content}}
        session.proc.stdin.write(json.dumps(message) + "\n")
        session.proc.stdin.flush()

    def stream(self, prompt: str, image_png: bytes | None = None) -> Iterator[str]:
        """The picture (the screen, a phone photo) goes in the message itself: until story 265
        it was a file Claude had to read with a tool first, one more round trip each time."""
        said = False
        for attempt in (1, 2):
            try:
                for chunk in self._ask(prompt, image_png):
                    said = True
                    yield chunk
                return
            except BrainError as e:
                # Now and then Claude Code returns nothing at all; a fresh process usually
                # answers. Anything else (not signed in, a limit, too slow) is final.
                if said or attempt == 2 or str(e) != FAILED or self._closed:
                    raise
                log.info("Claude Code gave no answer; asking once more")

    def _ask(self, prompt: str, image: bytes | None = None) -> Iterator[str]:
        """One try at a reply, in the open conversation (or a new one)."""
        session = self._take_session()
        try:
            self._send(session, self._for_new(session, prompt), image)
        except (OSError, ValueError):  # it died while waiting: one fresh try
            log.info("Claude Code had stopped; starting it again")
            self._retire(session)
            session = self._take_session()
            try:
                self._send(session, self._for_new(session, prompt), image)
            except (OSError, ValueError) as e:
                detail = session.error_text()
                self._retire(session)
                log.error("Claude Code isn't taking requests: %s", detail or e)
                raise failure(detail) from e
        session.timed_out = session.stopped_now = session.detached = False
        limit = getattr(self._apart, "seconds", None) or self.cfg.claude.timeout_seconds
        self._time_limit(session, limit)
        finished = stopped = False
        if not session.extra:  # stop_now stops the conversation the user is having
            self._asking = session
        try:
            try:
                yield from read_events(session.proc.stdout, self._on_tool, self._on_step)
            except GeneratorExit:
                stopped = True  # you interrupted: nobody wants the rest
                raise
            except BrainError as e:
                if session.stopped_now and not session.timed_out:
                    finished = True  # stopped on purpose (stop_now) before a word: no error
                    return
                if session.timed_out:
                    raise BrainError(TOO_SLOW) from e
                if str(e) == FAILED:
                    detail = session.error_text()
                    log.error("Claude Code failed (exit %s): %s", session.proc.returncode, detail)
                    raise failure(detail) from e
                raise
            if session.timed_out:
                raise BrainError(TOO_SLOW)
            finished = True
        finally:
            if self._asking is session:
                self._asking = None
            if session.timer is not None:
                session.timer.cancel()
            if finished and session is getattr(self._apart, "session", None):
                session.busy = False  # apart(): kept for the next question, closed after
                session.turns += 1
            elif session.detached or session.extra:  # not the conversation that's kept
                if session is getattr(self._apart, "session", None):
                    self._apart.session = None
                session.close()
            elif finished or (stopped and self._interrupt(session)):
                self._rest(session)
            else:  # an error, or it didn't stop when asked: start over next time
                self._retire(session)
                if self._keep_warm and not self._closed:
                    self.warm_up()

    def _time_limit(self, session: _Session, seconds: float) -> None:
        """Kill the session's process after `seconds` (a new limit replaces the old one)."""
        if session.timer is not None:
            session.timer.cancel()

        def kill() -> None:
            session.timed_out = True
            session.proc.kill()

        session.timer = self._timer(seconds, kill)
        session.timer.daemon = True
        session.timer.start()

    @contextmanager
    def apart(self, seconds: float, *, raw: bool | str = False):
        """Questions this thread asks inside it go to a conversation of their own (closed
        after), with `seconds` for each answer: checks Abdoh makes by itself (story 191) stay
        out of the user's conversation. All the questions inside go to that one conversation
        (one process: the steps of a browser task don't each start Claude Code)."""
        mine = self._apart
        before = [getattr(mine, name, None) for name in ("seconds", "raw", "session")]
        mine.seconds, mine.raw, mine.session = seconds, raw, None
        try:
            yield
        finally:
            session = getattr(mine, "session", None)
            mine.seconds, mine.raw, mine.session = before  # one inside another: the outer goes on
            if session is not None:
                session.close()

    def detach(self, seconds: float):
        """The reply being worked on goes on in the background (ABDOH_EPIC_14.md, story 187):
        its process leaves this conversation, with `seconds` more to finish, and the next
        question gets a fresh one. Returns a function that stops it, or None with no reply."""
        with self._lock:
            session = self._asking
            if session is None:
                return None
            self._asking = None
            session.detached = True
            if self._session is session:
                self._session = None
        self._time_limit(session, seconds)
        log.info("Claude Code goes on with that in the background")
        if self._keep_warm and not self._closed:
            self.warm_up()

        def stop() -> None:
            session.stopped_now = True
            try:
                session.proc.kill()
            except OSError:
                pass

        return stop

    def stop_now(self) -> None:
        """Stop the reply being worked on right away, also in the middle of a long tool (a
        search through your files): the reading thread then sees its end. Called from another
        thread (you said stop, or talked over it); nothing happens without a reply."""
        session = self._asking
        if session is None:
            return
        self._interrupts += 1
        request = {"type": "control_request", "request_id": f"abdoh-{self._interrupts}"}
        request["request"] = {"subtype": "interrupt"}
        session.stopped_now = True
        try:
            session.proc.stdin.write(json.dumps(request) + "\n")
            session.proc.stdin.flush()
            log.info("Asked Claude Code to stop at once")
        except (OSError, ValueError):
            log.debug("Couldn't ask Claude Code to stop", exc_info=True)

    def _interrupt(self, session: _Session) -> bool:
        """Ask Claude Code to stop the reply it is writing; the conversation stays open, and
        Claude remembers what it had said. False if it didn't confirm in time (it is killed)."""
        self._interrupts += 1
        request_id = f"abdoh-{self._interrupts}"
        request = {"type": "control_request", "request_id": request_id}
        request["request"] = {"subtype": "interrupt"}
        timer = self._timer(INTERRUPT_SECONDS, session.proc.kill)
        timer.daemon = True
        timer.start()
        try:
            session.proc.stdin.write(json.dumps(request) + "\n")
            session.proc.stdin.flush()
            # It confirms the request, and ends the reply with a "result" line. If the reply
            # had just ended by itself, that result came first and nothing more follows.
            confirmed = ended = False
            for line in session.proc.stdout:
                line = line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if event.get("type") == "result":
                    ended = True
                elif event.get("type") == "control_response":
                    response = event.get("response") or {}
                    if response.get("request_id") != request_id:
                        continue
                    if response.get("subtype") != "success":
                        return False
                    confirmed = True
                if confirmed and ended:
                    return session.alive()
            return False
        except (OSError, ValueError):
            return False
        finally:
            timer.cancel()

    def _on_step(self, tool: str, data: dict) -> None:
        """A tool's details (the phone shows them as steps: abdoh/doing.py)."""
        notify = self.on_step
        if not notify or tool == FIND_TOOLS:
            return
        path = str((data or {}).get("file_path") or "") if isinstance(data, dict) else ""
        if tool == "Read" and path.replace("\\", "/").rsplit("/", 1)[-1] == SCREENSHOT:
            return  # the screenshot Abdoh handed over, not one of the user's files
        try:
            from abdoh.doing import tool_step

            notify(tool_step(tool, data))
        except Exception:
            log.debug("Couldn't report Claude's step", exc_info=True)

    def _on_tool(self, tool: str) -> None:
        log.info("Claude is using %s", tool)
        notify = self.on_activity
        if notify and tool != FIND_TOOLS:  # only a step to the tool that does it
            try:
                notify(activity(tool))
            except Exception:
                log.debug("Couldn't report Claude's activity", exc_info=True)
