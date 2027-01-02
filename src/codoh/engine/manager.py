"""Codoh's chats while the app runs: what the page shows, the agents, approvals.

Each chat is a list of items the page draws: the user's messages, the model's answers, tool
cards, approval cards, notes and errors. Every change bumps the chat's revision, and the page
asks for the items changed since the revision it has (`chat(id, since)`), several times a
second while a reply runs.

A chat moves to the other plan when the user picks a model of it, or by itself when its plan
can't work now (a used-up limit, signed out) and another is connected (claude.fallback), in the
user's order (claude.order), the way Abdoh's Automatic goes on to the next account: the new
agent gets a summary of the chat so far, made from the items (ABDOH_EPIC_9.md, 3.1.3). Which
plan rests until when is shared with Abdoh (abdoh.claude.health): it's the same limit.
"""

import copy
import functools
import json
import logging
import os
import re
import threading
import time
import zlib
from pathlib import Path

from abdoh_core import proc_tree
from abdoh_core.ai.agents import ACCOUNTS, AGENTS, HEALTH, NAMES, agent_for
from abdoh_core.ai.agents import models as model_list
from abdoh_core.ai.agents.context import tokens as context_tokens
from abdoh_core.ai.agents.custom import GONE as OWN_AGENT_GONE
from abdoh_core.ai.agents.opencode import NO_KEY as NO_OPENROUTER_KEY
from abdoh_core.ai.runner import LOCAL, ExecutionTarget, LocalSessionRunner, SessionRunner
from abdoh_core.awake import on_battery
from abdoh_core.away import Presence
from abdoh_core.layout import LayoutStore
from abdoh_core.proc import child_env
from abdoh_core.text import whole
from abdoh_core.undo import FileBefore, Undos
from codoh import pins, shortcuts
from codoh.config import AI_ORDER, CodohConfig, ai_order, save_config
from codoh.engine import (
    DEFAULT_MODE,
    EFFORTS,
    MODES,
    boxes,
    cards,
    cloud,
    copies,
    git,
    goals,
    no_project,
    policy,
    reactions,
    replies,
    triage,
    where,
    whose,
)
from codoh.engine import mentions as codoh_mentions
from codoh.engine import questions as codoh_questions
from codoh.engine import side as codoh_side
from codoh.engine import spending as spending_module
from codoh.engine import steps as runs
from codoh.engine import titles as chat_titles
from codoh.engine.digests import Digests
from codoh.engine.later import SendLater
from codoh.engine.orchestrator import OrchestratorBrain
from codoh.engine.own_copy import FIRST, NOT_AWAY, OwnCopies
from codoh.engine.prompts import SavedPrompts
from codoh.engine.quiet import Quiet
from codoh.engine.search import ChatSearch, TextSearch
from codoh.engine.spending import Spending
from codoh.engine.store import (
    FOLDER,
    TRASH_DAYS,
    CodohStore,
    folder_key,
    last_reply,
    new_id,
    project_of,
)

log = logging.getLogger(__name__)

COMMAND_CHECK_SECONDS = 20.0  # how often commands that never end are looked for
STUCK_NOTE = (
    "A command ran for {minutes} min without ending (it may have been waiting for input), so "
    "Codoh stopped it. The agent goes on."
)
IDLE_SECONDS = 900.0  # a chat's agent (Claude Code, Codex) is closed after this long unused
TIDY_SECONDS = 30.0  # how often keep_tidy looks for those, and for usage to ask again
TIDY_FIRST_SECONDS = 5.0  # its first look: the accounts are known by then
EXE_SECONDS = 30.0  # where Claude Code was found is kept this long (looking takes milliseconds)
HOLD_SECONDS = 120.0  # a queued message being edited waits this long at most (story 240)
SUMMARY_CHARS = 12_000
HANDOFF_TOOL_CHARS = 8_000  # per tool output/diff in the full handoff transcript snapshot
CLOUD_SUMMARY_CHARS = 8_000  # a cloud task's first words fit on a command line
# What a cloud task's card in the chat shows (the rest is Codoh's own bookkeeping)
CLOUD_CARD = ("agent", "state", "url", "web", "branch", "commits", "stat", "started", "needs",
              "quiet")  # fmt: skip
TITLE_CHARS = 60
UNKNOWN_MODEL = "I don't know a model called {name}. Pick one from the list."
# "@<this>" names a model even when no connected account has it ("@gpt-6.2" without ChatGPT):
# Codoh says so. Any other unknown "@word" is plain text (ABDOH_EPIC_17.md, story 236).
MODEL_LIKE = re.compile(
    r"(?i)^(?:gpt|o\d|opus|sonnet|haiku|fable|claude|gemini|codex|grok|llama|mistral|qwen|"
    r"deepseek|kimi|glm|astra|nova)"
)
NEW_CHAT = "New chat"
ABOUT_ONE = "It was told what happened in your other chat of this project."
ABOUT_MORE = "It was told what happened in your {n} other chats of this project."
ABOUT_LATEST = (
    "It was told what happened in your {n} most recent chats of this project (out of {total})."
)
ABOUT_LAST = "It was told what happened in your most recent chat of this project (out of {total})."


def told_about(n: int, total: int) -> str:
    """The line that says how many of the project's other chats (`total`) a new one knows."""
    if n < total:
        return (ABOUT_LAST if n == 1 else ABOUT_LATEST).format(n=n, total=total)
    return ABOUT_ONE if n == 1 else ABOUT_MORE.format(n=n)


CLEARED = "A fresh start: {who} doesn't see the messages above any more (/clear)."
MOVED = "{why}, so {who} continues this chat."
MOVES_ON = ("limit", "signed_out", "credit", "key")  # the problems that move a chat on
HANDOFF = """(This chat started with another coding assistant, {before}. It's yours now: here is \
what happened so far, oldest first, each part with who did it. The files on disk are as it left \
them.)
{lines}
(End of the summary.)

"""
REJOIN = """(You worked on this chat before; meanwhile {before} went on with it. Here is what \
happened since, oldest first. The files on disk are as it left them.)
{lines}
(End of the summary.)

"""
# A fork, or Edit from here, with an agent that can't copy or cut its session (stories 309, 310)
AGAIN = """(This chat goes on in a new session of yours: here is what happened in it so far, \
oldest first, each part with who did it. Look at the files on disk for how they are now.)
{lines}
(End of the summary.)

"""
# A new cloud task after the last one's changes were brought back: its first words come under
# "Your task:", so what was done already mustn't read as part of it
DONE_BEFORE = """(For context only: what happened in this chat before this task, oldest first.
It's done, and the files have the result, so don't do it again. The task to do now comes after.)
{lines}
(End of the context. The task to do now:)

"""
WHICH_MODEL = "Which one: {names}?"
# Claude Code's and OpenRouter's model lists are asked again after this, so a new model shows
# in the menu without an update (the owner, 2026-12-22: Opus 5.6 was out and the menu kept the
# list from when Codoh started).
MODELS_SECONDS = 3600.0
MODELS_CHECK_SECONDS = 600.0  # how often keep_models_new looks whether they are due
PROBE_PAUSE_SECONDS = 60.0  # Claude Code couldn't say its models: not asked again before this
NO_CLAUDE = "Claude Code isn't installed. Install it in Settings → AI, or use your ChatGPT plan."
# Codex for the ChatGPT plan (agents/codex_setup.py), by its state
CODEX_WHY = {
    "missing": "Set up Codex for your ChatGPT plan: Settings → AI → ChatGPT plan.",
    "checking": "Checking Codex…",
    "downloading": "Downloading Codex… {percent}%",
    "signed_out": "Sign Codex in to your ChatGPT plan: Settings → AI → ChatGPT plan.",
    "signing_in": "Finish signing in to ChatGPT in your browser…",
}
# Antigravity for the Gemini plan (agents/agy_setup.py), by its state
GEMINI_WHY = {
    "missing": "Set up Antigravity for your Gemini plan: Settings → AI → Gemini plan.",
    "checking": "Checking Antigravity…",
    "installing": "Installing Antigravity…",
    "signed_out": "Sign Antigravity in to your Google account: Settings → AI → Gemini plan.",
    "signing_in": "Finish signing in to Google in your browser…",
}
BUSY = "Codoh is still answering. Stop it first, or wait."
NO_SECRETS_AWAY = "Secrets stay on this computer: pick that under “Where it runs” for this message."
STEP_WORKS = "A step can't take it while it works: it goes when that step is done."
# One task, several agents (codoh/steps.py)
STEPS_GONE = "Those steps aren't waiting anymore."
STEP_NEEDS_MODEL = "Pick a model for step {n} first."
NOT_READY = "That model isn't ready."
FOLDER_GONE = "The chat's folder doesn't exist anymore."
ONE_STEP = "Steps need two at least: send it as a message instead."
EXIT_PLAN = "That's your plan: stop here. The next step carries it out."
LIMIT_STAYS = "Its limit is used up, and no other account is ready."
# OpenRouter's models (agents/opencode.py): paid from the user's credit
OUTPUT_ALONG = 300  # characters of a step's output that come with the chat; see lean()
TITLE_ALONG = 400  # ... and of its title (a long command): more than one line shows
READ_LATER = 500  # items: a chat this long is written to disk after it's handed over; _read()
AHEAD_SECONDS = 10.0  # a chat's file that was read ahead waits this long to be opened
NEWS_WAIT = 25.0  # seconds a call may wait for a change (chat, news)
NEWS_LOOK = 1.0  # ... looking this often for what changes without a word (a name, a model)
# A used-up limit, and no other plan ready: the chat goes on by itself when it resets.
RESET_SLACK = 60.0  # limits reset on the minute: a little after it
RESET_BY_ITSELF = 12 * 3600.0  # one further away (a weekly limit) is offered, not just done
# What a linked computer can ask this one for (an older Codoh there can't all of it).
CAN = ("undelete", "defaults", "search", "archive", "later", "mute", "export", "copy",
       "load")  # fmt: skip
RESET_LATE = 12 * 3600.0  # Codoh was closed or the computer asleep: it still goes on this late
RESET_TRIES = 3  # times in a row it may hit the limit again at once
GO_ON = "(The limit of my plan has reset. Go on with what I asked you, from where you stopped.)"
WENT_ON = "It went on already."
NO_CREDIT = "Your OpenRouter credit has run out. Add some at openrouter.ai, or pick another model."
LOW_CREDIT = "Your OpenRouter credit is low: ${left:.2f} left."
LOW_CREDIT_USD = 0.5
COST = "That cost about ${cost:.2f} of your OpenRouter credit (${left:.2f} left)."
OPENCODE_WHY = {
    "missing": "OpenCode runs this model. Downloading it…",
    "downloading": "Downloading OpenCode… {percent}%",
}
RUNNER_NAMES = {"claude": "Claude Code", "codex": "Codex", "opencode": "OpenCode"}
# Tools that ask the user something rather than for permission: never answered by the mode.
QUESTION = "AskUserQuestion"
# Messages written while it works (story 240): their state, and the reaction on their corner.
REACTIONS = {"deciding": "…", "pending": "👀", "on_card": "⏸", "delivered": "👀", "done": "✅",
             "answering": "💬", "answered": "💬", "noted": "👍", "not_sent": "✖",
             "queued": "🕒"}  # fmt: skip
LIVE_STATES = ("deciding", "pending", "on_card", "answering")
# messages no agent got: still in the queue (or taken out of it), answered on the side, a 👍
NOT_ASKED = ("queued", "not_sent", "noted", "deciding", "answering", "answered")
STEER = ("(While you worked, the user added: {said}. Take it into account and carry on from "
         "where you stopped.)")  # fmt: skip
QUEUE_PAUSED = "Stopped. {n} waiting."
MERGED = "Here are my next messages, in order:\n{lines}"
DECISIONS = (QUESTION, "ExitPlanMode")
MODE_NAMES = {"ask": "Ask first", "auto_edit": "Auto-edit", "plan": "Plan only",
              "full": "Full access"}  # fmt: skip
# Summary of the active Codoh chat for external voice/bridge callers.
BRIEF = """(Codoh is open. Here is what its active chat is doing, so answer questions about \
Codoh from this. For its other chats, or more than this, write ACTION codoh_state. What the user \
tells you for Codoh ("tell it to also run the tests", "allow it", "switch it to Opus") goes to it \
with ACTION codoh.
{lines}
)
"""
BRIEF_STEPS = 8
BRIEF_TEXT = 600
BRIEF_STEP_TEXT = 300  # what each step of a run said
BRIEF_DIFF = 1200
# What the header says while a tool runs.
DOING = {
    "read": "Reading",
    "search": "Searching",
    "list": "Looking around",
    "edit": "Editing",
    "write": "Writing",
    "command": "Running",
    "web": "Searching the web",
    "task": "Working on a part",
    "todo": "Planning",
}


# How a tool card reads in the summary for the other plan.
VERBS = {"read": "read", "search": "searched", "list": "listed", "edit": "edited",
         "write": "wrote", "command": "ran", "web": "looked up"}  # fmt: skip


USAGE_NAMES = {"claude": "Claude", "chatgpt": "ChatGPT", "gemini": "Gemini",
               "openrouter": "OpenRouter"}  # fmt: skip
USAGE_ASK_SECONDS = 600.0  # Claude Code is asked for its usage at most this often
AGY_USAGE_SECONDS = 60.0  # Antigravity's usage (free to ask) at most this often (story 305)
AGY_RETRY_SECONDS = 15.0  # ... and again this soon when it couldn't answer
USAGE_KEEP_SECONDS = 300.0  # the free usages (Antigravity, OpenRouter) asked again this often
KEY_SPENT_SECONDS = 60.0  # what OpenRouter says the key spent, asked again at most this often


def _until_text(limit: dict | None, now: float = 0.0) -> str:
    """ "until 8 PM" when the plan said when its limit resets, "for now" when not, "" (no limit)."""
    from abdoh_core.ai.chain_util import when

    if not limit:
        return ""
    return f"until {when(limit['resets_at'], now)}" if limit["resets_at"] else "for now"


def who(by: dict | None, plan: bool = True) -> str:
    """'Claude Code (opus, your Claude plan)' for an item's `by`; 'Claude Code (opus)' without
    the plan."""
    by = by or {}
    if by.get("agent") == "custom":  # one of the user's own: its plan is its own affair
        return by.get("name") or NAMES["custom"]
    agent = NAMES.get(by.get("agent", ""), "") or by.get("agent") or "Assistant"
    account = ACCOUNTS.get(by.get("account", ""), by.get("account", ""))
    parts = [by.get("model") or ""]
    if plan and account:
        parts.append(f"your {account} plan")
    inside = ", ".join(p for p in parts if p)
    return f"{agent} ({inside})" if inside else agent


# Fork (story 310): the agents that copy their own session; the note at the top of a fork
FORKABLE = ("claude", "codex", "antigravity")
FORKED = "Forked from “{title}”. What follows happens only here."


def _clip_handoff_block(text: str, limit: int) -> str:
    raw = str(text or "")
    if len(raw) <= limit:
        return raw
    return f"{raw[:limit]}\n... (truncated from {len(raw):,} chars)"


def render_transcript(items: list[dict], max_tool_chars: int = HANDOFF_TOOL_CHARS) -> str:
    """Full Markdown transcript of a chat (messages + capped tool outputs/diffs + side replies)
    written to disk on model/agent switches so the new agent can search or read earlier details."""
    parts = [
        "# Codoh Chat Transcript (Read-Only Handoff Snapshot)",
        "",
        "Full messages and capped tool outputs/diffs from this chat up to the model switch.",
        "",
    ]
    turn = 0
    for item in items:
        kind = item.get("kind")
        if kind == "user" and item.get("state") not in NOT_ASKED:
            turn += 1
            parts.append(f"## Turn {turn} — User")
            parts.append(str(item.get("text") or "").strip())
            if item.get("react"):
                parts.append(f"_{who(item.get('react_by'), plan=False)} reacted: {item['react']}_")
            parts.append("")
        elif kind == "assistant" and item.get("text"):
            turn += 1
            parts.append(f"## Turn {turn} — {who(item.get('by'), plan=False)}")
            parts.append(str(item["text"]).strip())
            if item.get("react"):
                parts.append(f"_User reacted: {item['react']}_")
            parts.append("")
        elif kind == "tool":
            verb = VERBS.get(item.get("kind_of", ""), "used")
            state = "" if item.get("ok", True) else " (failed)"
            title = str(item.get("title") or "").strip()
            parts.append(f"### Tool: {verb} {title}{state}")
            if item.get("detail"):
                parts.append(str(item["detail"]).strip())
            diff = str(item.get("diff") or "").strip()
            if diff:
                parts.append("```diff")
                parts.append(_clip_handoff_block(diff, max_tool_chars))
                parts.append("```")
            output = str(item.get("output") or "").strip()
            if output:
                parts.append("```text")
                parts.append(_clip_handoff_block(output, max_tool_chars))
                parts.append("```")
            parts.append("")
        elif kind == "thread" and not item.get("gone"):
            said = boxes.said_in(item.get("talk") or [], chars=4_000)
            if said:
                quote = boxes.clip(item.get("quote"), 160)
                head = f'### Side reply (about "{quote}")' if quote else "### Side reply"
                parts.append(head)
                for speaker, words in said:
                    parts.append(f"- **{'User' if speaker == 'user' else 'Assistant'}:** {words}")
                parts.append("")
    return "\n".join(parts).rstrip() + "\n"


def _summary_lines(items: list[dict]) -> tuple[list[str], bool]:
    """Build inline summary lines and report whether any detail was trimmed or omitted."""
    lines: list[str] = []
    trimmed = False
    for item in items:
        kind = item.get("kind")
        if kind == "user" and item.get("state") not in NOT_ASKED:
            lines.append(f"User: {item.get('text', '')}")
            if item.get("react"):
                lines.append(f"[{who(item.get('react_by'), plan=False)} reacted: {item['react']}]")
        elif kind == "assistant" and item.get("text"):
            text = item["text"].strip()
            if len(text) > 1500:
                trimmed = True
            said = f"{text[:1500]}{'…' if len(text) > 1500 else ''}"
            lines.append(f"{who(item.get('by'), plan=False)}: {said}")
            if item.get("react"):
                lines.append(f"[the user reacted: {item['react']}]")
        elif kind == "tool":
            if item.get("output") or item.get("diff"):
                trimmed = True
            verb = VERBS.get(item.get("kind_of", ""), "used")
            state = "" if item.get("ok", True) else " (it failed)"
            lines.append(f"[{verb} {item.get('title', '')}{state}]")
        elif kind == "thread" and boxes.news([{**item, "told": 0}]):
            lines.append(f"[Beside the chat: {boxes.line(item)[2:]}]")
    return lines, trimmed


def summary_trimmed(items: list[dict], chars: int = SUMMARY_CHARS) -> bool:
    """Whether `summary()` would drop turns, clip replies, or omit tool outputs."""
    lines, trimmed = _summary_lines(items)
    if trimmed:
        return True
    total = sum(len(line) + 1 for line in lines)
    return total > chars


def summary(
    items: list[dict],
    before: str,
    chars: int = SUMMARY_CHARS,
    rejoin: bool = False,
    again: bool = False,
    template: str = "",
    transcript_path: str = "",
) -> str:
    """The chat in lines, for the agent that takes it over (the latest kept), each part with
    who did it. `rejoin`: for an agent that worked on it before (only what came since);
    `again`: the same agent in a new session (a fork, Edit from here)."""
    lines, _ = _summary_lines(items)
    text, total = [], 0
    for line in reversed(lines):
        total += len(line) + 1
        if total > chars:
            break
        text.append(line)
    body = "\n".join(reversed(text))
    if transcript_path:
        body = (
            f"{body}\n\n"
            "(The summary above trims long replies, tool outputs, or earlier turns. "
            f"The full chat transcript up to this point is saved at: {transcript_path} — "
            "search or read sections of it only if you need an earlier detail.)"
        ).strip()
    template = template or (AGAIN if again else REJOIN if rejoin else HANDOFF)
    return template.format(before=before, lines=body)


TRANSCRIPT = re.compile(r"\n*\(The summary above trims .*?earlier detail\.\)", re.S)


def without_transcript(handoff: str) -> str:
    """A summary for another computer: the file with the whole chat isn't there."""
    return TRANSCRIPT.sub("", handoff)


def _cfg_code_path(cfg) -> str:
    if hasattr(cfg, "code_path"):
        return str(cfg.code_path or "")
    claude = getattr(cfg, "claude", None)
    return str(getattr(claude, "code_path", "") or "") if claude is not None else ""


def _cfg_ai_order(cfg) -> list[str]:
    if hasattr(cfg, "ai_order"):
        return ai_order(cfg.ai_order)
    claude = getattr(cfg, "claude", None)
    if claude is not None and hasattr(claude, "order"):
        return ai_order(claude.order)
    return list(AI_ORDER)


def _cfg_fallback(cfg) -> bool:
    if hasattr(cfg, "fallback"):
        return bool(cfg.fallback)
    claude = getattr(cfg, "claude", None)
    if claude is not None and hasattr(claude, "fallback"):
        return bool(claude.fallback)
    return True


def _cfg_go_on(cfg) -> bool:
    return bool(getattr(cfg, "go_on_after_limit", True))


def _cfg_steps_at_once(cfg) -> bool:
    if hasattr(cfg, "steps_at_once"):
        return bool(cfg.steps_at_once)
    return bool(getattr(cfg, "codoh_steps_at_once", False))


def _cfg_voice_notify(cfg) -> bool:
    if hasattr(cfg, "voice_notify"):
        return bool(cfg.voice_notify)
    return bool(getattr(cfg, "codoh_notify", True))


def _cfg_default_mode(cfg) -> str:
    mode = str(getattr(cfg, "default_mode", "") or "")
    return mode if mode in MODES else DEFAULT_MODE


def _cfg_default_effort(cfg) -> str:
    effort = str(getattr(cfg, "default_effort", "") or "")
    return effort if effort in EFFORTS else ""


class Chat:
    """One chat while the app runs: its saved data, its agent's process, and what the page
    has."""

    def __init__(self, data: dict, told=None):
        self.data = data
        self.told = told or (lambda: None)  # called when anything in it changes
        data.setdefault("sessions", {})
        raw_target = data.get("target")
        target = ExecutionTarget.from_dict(raw_target)
        if target.folder is None and data.get("folder"):
            target = ExecutionTarget(
                kind=target.kind,
                folder=Path(data["folder"]),
                branch=target.branch,
                remote_repo=target.remote_repo,
                worktree=target.worktree,
            )
        self.target: ExecutionTarget = target
        self.items: list[dict] = data.setdefault("items", [])
        self.by_id = {item["id"]: item for item in self.items}
        self.rev = max((item.get("rev", 0) for item in self.items), default=0)
        self.proc = None  # the agent at work (agents/claude.py, ...), started when needed
        self.credit_before: float | None = None  # OpenRouter's credit when the step began
        self.running = False
        self.gone = False  # deleted: nothing saves it any more
        self.status = ""
        self.started = 0.0
        self.writing: str | None = None  # the answer being written (its item's id)
        self.opening = ""  # how the next part starts, held back while it may be a reaction
        self.tools: dict[str, str] = {}  # the agent's tool id -> the card's item id
        self.lock = threading.RLock()
        self.voice = False  # the latest message came from Abdoh: it says what happens next
        self.phone = False  # ... from the phone: its notices go there (ABDOH_EPIC_11.md)
        # Messages sent while a reply runs, sent when it ends (each is a dict with id, text,
        # raw, by_voice, by_phone, match, attachments). Kept with the chat: Codoh was closed or
        # updated meanwhile, and they still wait (paused, so nothing goes by itself).
        self.queue: list[dict] = [
            {k: v for k, v in q.items() if k != "now"}
            for q in data.get("queue") or []
            if isinstance(q, dict) and q.get("id") and q.get("text")
        ]
        # Talking to it while it works (story 240): user items waiting for a soft steer, one
        # on its way (the interrupt was sent), those delivered in this turn (✅ when it ends),
        # Stop pressed by the user, side answers for the next turn, the queue paused, and the
        # read-only helper answering a side question.
        self.steers: list[str] = []
        self.soft = False
        self.turn_steers: list[str] = []
        self.user_stop = False
        self.asked: dict[str, dict] = {}  # what an approval wants to run, with a secret in it
        self.side_lines: list[str] = []
        self.paused = bool(self.queue)
        self.failed = False  # paused by a reply that didn't work, not by Stop
        self.helper = None
        self.boxes: list[tuple[str, int]] = []  # questions in boxes (boxes.py) still to answer
        self.boxing = False  # ... one after the other
        self.box_agent = None  # the copy of its agent that does it
        self.held: dict[str, float] = {}  # queued messages being edited -> since when
        for item in self.items:  # cut by a restart: what was still on its way wasn't sent
            if item.get("kind") == "user" and item.get("state") in LIVE_STATES:
                item["state"], item["reaction"] = "not_sent", REACTIONS["not_sent"]
            elif item.get("kind") == "side" and item.get("state") == "thinking":
                item["state"] = "failed"
                item["text"] = item.get("text") or "That answer was cut short."
            elif item.get("kind") == "thread":
                boxes.restarted(item)
        self.moving: dict | None = None  # on its way to another computer (codoh/engine/moving.py)
        self.sent: tuple | None = None  # what the agent was told last: (text, its files)
        self.section = ""  # the step running now (its header item): its items go under it
        self.workers: dict[str, dict] = {}  # section_id -> parallel worker state (Story 223)
        run = self.run
        if run is not None and run.get("state") == "running":  # cut by a restart
            run["state"] = "stopped"
            if "effort_before" in run:  # the chat's own again, not that step's
                data["effort"] = run.pop("effort_before")
            for step in run.get("steps") or []:
                if step.get("state") == "running":
                    step["state"] = "stopped"
                    header = self.by_id.get(step.get("item", ""))
                    if header is not None:
                        header["state"] = "stopped"

    @property
    def run(self) -> dict | None:
        """The chat's latest steps (codoh/steps.py), kept in their plan card's item."""
        item = self.by_id.get(self.data.get("run", ""))
        return item.get("run") if item is not None else None

    def bump(self, item: dict | None = None) -> None:
        self.rev += 1
        if item is not None:
            item["rev"] = self.rev
        self.told()

    @property
    def by(self) -> dict:
        """Who works on the chat now: {agent, account, model}."""
        d = self.data
        named = {"name": d["agent_name"]} if d.get("agent_name") else {}  # one of the user's own
        return {"agent": d.get("agent", ""), "account": d.get("account", ""),
                "model": d.get("model", ""), **named}  # fmt: skip

    @property
    def key(self) -> str:
        """Its agent's session in `sessions`: "claude:claude" ("custom:copilot" for the
        user's own agents: each has its own)."""
        d = self.data
        which = d.get("model", "") if d.get("agent") == "custom" else d.get("account", "")
        return f"{d.get('agent', '')}:{which}"

    def add(self, kind: str, **fields) -> dict:
        if kind not in ("user", "note") and "by" not in fields:
            fields["by"] = self.by  # every answer and card says who made it
        if self.section and kind not in ("steps", "step"):
            fields.setdefault("section", self.section)  # under the step running now
        item = {"id": new_id(), "kind": kind, "at": time.time(), **fields}
        self.items.append(item)
        self.by_id[item["id"]] = item
        self.bump(item)
        return item

    def elsewhere(self) -> str:
        """Why nothing can be sent here just now: it's moving, or moved ("": it can)."""
        moving = self.moving
        if moving and moving["still"]:
            if moving["until"] > time.monotonic():
                return "This chat is moving to another computer. Wait a moment."
            self.moving = None  # whoever moved it is gone: it goes on here
        moved = self.data.get("moved")
        return f"This chat is on {moved.get('name') or 'your other computer'} now." if moved else ""

    def execution_target(self, override: dict | ExecutionTarget | None = None) -> ExecutionTarget:
        """ExecutionTarget for running an agent on this chat (local folder today, cloud later)."""
        if isinstance(override, ExecutionTarget):
            return override
        if isinstance(override, dict) and override:
            target = ExecutionTarget.from_dict(override)
            if target.folder is None and self.data.get("folder") and target.kind == LOCAL:
                return ExecutionTarget(
                    kind=target.kind,
                    folder=Path(self.data["folder"]),
                    branch=target.branch,
                    remote_repo=target.remote_repo,
                    worktree=target.worktree,
                )
            return target
        folder_str = self.data.get("folder") or ""
        if self.target.kind == LOCAL and folder_str and self.target.folder != Path(folder_str):
            self.target = ExecutionTarget(
                kind=self.target.kind,
                folder=Path(folder_str),
                branch=self.target.branch,
                remote_repo=self.target.remote_repo,
                worktree=self.target.worktree,
            )
        return self.target

    def summary(self) -> dict:
        out = {k: self.data.get(k) for k in ("id", "title", "title_by", "folder", "agent",
                                              "account", "model", "mode", "effort", "where",
                                              "where_note", "created", "updated",
                                              "goes_on_at", "moved", "archived",
                                              "later_at", "muted", "project")}  # fmt: skip
        out["last"] = last_reply(self.items)  # for Ctrl+K's search (story 312)
        for key in ("goal", "agent_name"):
            out[key] = self.data.get(key)
        if self.data.get("where") == "cloud":  # which of the box's choices its cloud takes
            out["cloud_takes"] = list(cloud.TAKES.get(self.data.get("agent", ""), ()))
        task = self.data.get("cloud") or {}
        if task.get("agent"):  # the page's Stop: from here, or where (story 316)
            agent = task["agent"]
            out["cloud_task"] = {
                "agent": agent, "state": task.get("state", ""), "url": task.get("url", ""),
                "stoppable": cloud.can_stop(agent), "site": cloud.SITES.get(agent, ""),
                "takes": list(cloud.TAKES.get(agent, ())),
            }  # fmt: skip
        return out


def _stays(method):
    """What goes on with a chat: not while it moves to another computer, nor after it did."""

    @functools.wraps(method)
    def checked(self, chat_id, *args, **kw):
        chat = self._chat(chat_id)
        gone = chat.elsewhere() if chat is not None else ""
        return {"ok": False, "error": gone} if gone else method(self, chat_id, *args, **kw)

    return checked


def _copied(item: dict) -> dict:
    """An item for the page: steps' plans copied whole (they change while it's sent)."""
    out = dict(item)
    if "run" in out:
        out["run"] = copy.deepcopy(out["run"])
    return out


def lean(item: dict) -> dict:
    """A step without what isn't seen until it's asked for: its long output, shown when the step
    is opened, and the rest of a long command, of which one line shows. Together most of a long
    chat (Codoh.output and Codoh.step_title give them)."""
    if item.get("kind") != "tool":
        return item
    less = {}
    output, title = item.get("output"), item.get("title")
    if output and len(output) > OUTPUT_ALONG:
        less.update(output="", output_size=len(output))
    if isinstance(title, str) and len(title) > TITLE_ALONG:
        less.update(title=title[:TITLE_ALONG] + "…", title_cut=True)
    return {**item, **less} if less else item


_ACTIVE = None  # the app's Codoh (the latest made)


def shared(cfg: CodohConfig) -> "Codoh":
    """The app's one Codoh manager, created lazily on first use."""
    global _ACTIVE
    codoh = _ACTIVE
    if codoh is None or Path(codoh.cfg.app_dir) != Path(cfg.app_dir):
        import atexit

        codoh = Codoh(cfg)
        codoh.away = Presence().away
        atexit.register(codoh.close_all)  # no Claude Code left running
    return codoh


def brief_for_abdoh() -> str:
    """What Codoh is doing, while its page is the one Abdoh's window shows ("" otherwise)."""
    codoh = _ACTIVE
    if codoh is None or not codoh.page_open or not codoh.viewing:
        return ""
    try:
        return codoh.brief()
    except Exception:  # never in the way of an answer
        log.debug("Couldn't tell Abdoh about Codoh", exc_info=True)
        return ""


class Codoh:
    def __init__(
        self,
        cfg: CodohConfig,
        find_code=None,
        make_claude=None,
        make_codex=None,
        codex=None,
        make_agy=None,
        agy=None,
        make_opencode=None,
        opencode=None,
        openrouter_models=None,
        probe=None,
        git_module=git,
        clock_fn=time.time,
        runner: SessionRunner | None = None,
        orchestrator: OrchestratorBrain | None = None,
        make_cloud=None,
        own_agents=None,
    ):
        from abdoh_core.ai import openrouter_api as openrouter
        from abdoh_core.ai.agents import agy_setup, codex_setup
        from abdoh_core.ai.agents import opencode as opencode_module
        from abdoh_core.ai.agents.antigravity import AntigravityChat
        from abdoh_core.ai.agents.claude import ClaudeChat
        from abdoh_core.ai.agents.claude import probe as probe_claude
        from abdoh_core.ai.agents.codex import CodexChat
        from abdoh_core.ai.agents.custom import CustomAgents
        from abdoh_core.proc import find_claude_code
        from codoh.engine.terminal import TerminalManager

        self.cfg = cfg
        self.store = CodohStore(cfg.app_dir / FOLDER, clock=clock_fn)
        self.shortcuts = shortcuts.book(cfg.app_dir)  # by the window and by voice
        self.layout = LayoutStore.of(cfg.app_dir)  # your order and pins, the window's and phone's
        self.terminals = TerminalManager()
        self._find_code = find_code or find_claude_code
        self._claude_found: tuple = (None, "", 0.0)  # Claude Code: (path, configured, when)
        self._make_claude = make_claude or ClaudeChat
        self._make_codex = make_codex or CodexChat
        self.own_agents = own_agents or CustomAgents(cfg.app_dir)  # the ones the user added
        self.codex = codex or codex_setup.shared(cfg.app_dir)  # Codex for the ChatGPT plan
        self._make_agy = make_agy or AntigravityChat
        self._timer = threading.Timer  # the queue's edit hold lets go (tests swap it)
        self.agy = agy or agy_setup.shared(cfg.app_dir)  # Antigravity for the Gemini plan
        self._make_opencode = make_opencode or opencode_module.OpenCodeChat
        self.opencode = opencode or opencode_module.shared(cfg.app_dir)  # OpenRouter's others
        self.runner: SessionRunner = runner or LocalSessionRunner(
            app_dir=cfg.app_dir,
            claude_exe=self.claude_exe,
            codex_exe=lambda: self.codex.exe(),
            agy_exe=lambda: self.agy.exe(),
            opencode_exe=lambda: self.opencode.exe(),
            openrouter_key=lambda: getattr(self.cfg, "openrouter_api_key", None),
            make_claude=lambda *a, **kw: self._make_claude(*a, **kw),
            make_codex=lambda *a, **kw: self._make_codex(*a, **kw),
            make_agy=lambda *a, **kw: self._make_agy(*a, **kw),
            make_opencode=lambda *a, **kw: self._make_opencode(*a, **kw),
            custom_agents=self.own_agents,
        )
        self._make_cloud = make_cloud or cloud.CloudAgent
        self._list_openrouter = openrouter_models or openrouter.models
        self.openrouter_models: list[dict] = []
        self._listing = False
        self._openrouter_asked = time.monotonic()  # of the last listing (none yet: empty)
        self._probe = probe or probe_claude
        self._git = git_module
        self._now = clock_fn
        self._usage_asking = False  # Claude Code is asked for its usage now (story 293)
        self._usage_asked_at = -1e9
        self._usage_kept_at: dict[str, float] = {}  # the free usages, kept fresh (_keep_usage)
        self._agy_asking = False  # `agy usage --json` runs now (story 305)
        self._agy_asked_at = -1e9
        self._credits: dict = {}  # OpenRouter's credit: {"left", "at", "asking"}
        self.spending = Spending(  # what the tokens are worth (the Spending page)
            cfg.app_dir / "spending",
            home=lambda: self.home,
            codex_home=cfg.app_dir / opencode_module.CODEX_FOLDER,
            now=clock_fn,
        )
        self._key_spent: dict = {}  # what OpenRouter says the key spent: {"found", "at", "asking"}
        self._lock = threading.RLock()
        self._chats: dict[str, Chat] = {}
        self._ahead: tuple[str, dict | None] = ("", None)  # read_ahead
        self._news = threading.Condition()  # who waits for a change in a chat (chat, news)
        self._changes = 0
        self._bringing: set[str] = set()  # chats whose cloud changes are being put in
        self._closing = False  # nobody waits anymore: Codoh closes
        self.claude_models: list[dict] = []
        self.claude_plan = ""
        self._probing = False
        self._claude_asked = time.monotonic()  # of the last probe (none yet: empty)
        self._claude_silent = -1e9  # when it last couldn't say its models (not signed in, ...)
        # The agents' slash commands and skills (story 306): (agent, folder) -> the latest list;
        # (agent, "") is what it said anywhere, until it speaks in that folder.
        self._commands: dict[tuple[str, str], list[dict]] = {}
        self._commands_asking: set[str] = set()
        self._loaded_skills: dict[str, list[dict]] = {}  # folder -> Claude Code's (story 308)
        self.home: Path | None = None  # where the agents' own folders are (tests change it)
        self._steps = whose.Steps()  # what each chat does, to tell its changes from the rest
        self._undos = Undos()  # deleted chats and removed projects, to put back
        self.later = SendLater(self)
        self.copies = OwnCopies(self, copies.room(cfg.app_dir))
        self.quiet = Quiet(self)
        self.prompts = SavedPrompts(self.store.root / "prompts.json", self._undos)
        self._chat_search = ChatSearch(self.store, self._open_items)
        self._text_search = TextSearch()
        from codoh.engine.reviews import ReviewStore

        self.reviews = ReviewStore()
        self._preview_proxy = None
        self._ptys: dict[str, dict[str, object]] = {}
        from codoh.engine.bots import Bots
        from codoh.engine.fanout import Together
        from codoh.engine.secrets import SecretVault
        from codoh.phone.tunnel import QuickTunnel

        self.together = Together(self, cfg.app_dir / "together.json")
        self.secrets = SecretVault(cfg.app_dir)
        self.bots = Bots(self, cfg.app_dir)  # a team's chat, and programs that start chats
        self.tunnel = QuickTunnel()
        from codoh.engine.project_config import Trusted

        self.trusted = Trusted(cfg.app_dir / "trusted_setups.json")
        self._trash_looked = 0.0  # when the trash was last looked through
        self._pruned = False  # old checkpoints dropped this run (story 309)
        self._watching_commands = False  # the thread that stops commands that never end
        self.proc_tree = proc_tree  # tests swap it
        self.page_open = False  # the Codoh page is the one showing in Abdoh's window
        self.shown: tuple[str, ...] = ()  # the chats on screen, side by side
        self._front = ""  # the one of them you use (`viewing`)
        self.on_beside = None  # a chat opens beside the open one, by voice: Codoh's window does it
        self.asked_aloud = ""  # the chat whose question was said out loud last ("yes" is for it)
        # Codoh's own settings changed by voice: the app shows and does them too (ui/api.py)
        self.change_settings = self._save_settings
        self._repos_cache: dict[str, tuple[float, list]] = {}  # git_stamp's nested repositories
        # Abdoh says this out loud: a chat needs the user, or is done (a chat sent to by voice
        # always; a chat typed on the page when the user isn't looking at it).
        self.on_notice = None
        # A chat the phone sent to: (chat id, what to tell) goes to the phone instead.
        self.on_phone_notice = None
        # Abdoh's window is open (not minimized or hidden) and focused: set by the daemon.
        self.window_open = lambda: False
        self.window_focused = lambda: True
        # The owner isn't at the computer (abdoh/away.py): what Codoh needs goes to the phones
        # too, for every chat. Set by the daemon.
        self.away = lambda: False
        # Codoh's own self-contained orchestrator AI helper (chat names, commit messages,
        # message triage, side answers, spoken summaries, and multi-agent step planning).
        self.orchestrator = orchestrator or OrchestratorBrain(
            cfg, active_model=self._active_chat_model
        )
        self.plan_with_ai = self.orchestrator.plan_with_ai
        self.ask_ai = self.orchestrator.ask_ai
        self.summarize = self.orchestrator.summarize
        self.digests = Digests(self)  # what happened in each chat, for the next ones
        self.name_wait = 90.0  # how long a vague first message waits for the answer to start
        self.name_poll = 0.5
        self.summary_wait = 20.0  # how long a done notice waits for the AI's summary
        self._namers: list[threading.Thread] = []  # naming threads (the tests wait for them)
        self._paths_cache: dict[str, tuple[float, dict]] = {}  # the @ picker's lists
        self.no_project = no_project.NoProject(self.store.root)  # chats that belong to none
        self._theme_folders: dict[str, bool] = {}  # folder -> it's the own themes' (state())
        global _ACTIVE
        _ACTIVE = self

    # ----- what's there -----

    @property
    def viewing(self) -> str:
        """The chat the page shows, and of several the one you use: "this chat"."""
        return self._front

    @viewing.setter
    def viewing(self, chat_id: str) -> None:
        if chat_id not in self.shown:  # it takes the place of the one you used
            beside = tuple(c for c in self.shown if c != self._front)
            self.shown = (chat_id, *beside[:1]) if chat_id else beside
        self._front = chat_id

    def show(self, chats: list[str], front: str = "") -> None:
        """The page tells which chats are on screen, and which of them you use. One on another
        computer isn't this one's; with none, "this chat" stays the last one that was open."""
        self.shown = here = tuple(c for c in chats if self._chat(c) is not None)
        if here:
            self._front = front if front in here else here[0]

    def _active_chat_model(self) -> tuple[str, str] | None:
        """(account, model) of the chat currently open in Codoh, or None."""
        cid = self.viewing
        if not cid:
            return None
        with self._lock:
            chat = self._chats.get(cid)
        if chat is None:
            return None
        account = str(chat.data.get("account") or "").strip()
        model = str(chat.data.get("model") or "").strip()
        return (account, model) if account else None

    def claude_exe(self):
        """Claude Code's program, or None. Where it was found is kept a little while (as long
        as it's there): every look at the chat list needs it, several times."""
        configured, now = _cfg_code_path(self.cfg), time.monotonic()
        path, asked, at = self._claude_found
        if path and asked == configured and now - at < EXE_SECONDS and Path(path).is_file():
            return path
        path = self._find_code(configured)
        self._claude_found = (path, configured, now)
        return path

    def accounts(self) -> dict:
        """Whose plans Codoh can use now: {account: {ready, why, plan, setup?}}. `setup`: the
        state of Codex (the ChatGPT plan) or Antigravity (the Gemini plan), so the page can offer
        to set it up."""
        exe = self.claude_exe()
        codex = self.codex.status()
        state = codex["state"]
        why = CODEX_WHY.get(state, codex.get("error") or "")
        agy = self.agy.status()
        agy_why = GEMINI_WHY.get(agy["state"], agy.get("error") or "")
        return {
            "claude": {
                "ready": bool(exe),
                "plan": self.claude_plan,
                "why": "" if exe else NO_CLAUDE,
            },
            "chatgpt": {
                "ready": state == "ready",
                "plan": str(codex.get("plan") or "").capitalize(),
                "why": why.format(percent=round(100 * codex.get("progress", 0))),
                "setup": state,
            },
            "gemini": {
                "ready": agy["state"] == "ready",
                "plan": str(getattr(self.agy, "plan", lambda: "")() or ""),  # "Google AI Pro"
                "why": agy_why,
                "setup": agy["state"],
            },
            "openrouter": {
                "ready": bool(self.cfg.openrouter_api_key),
                "plan": "your key" if self.cfg.openrouter_api_key else "",
                "why": "" if self.cfg.openrouter_api_key else NO_OPENROUTER_KEY,
                "setup": self.opencode.status()["state"],
            },
            **({"custom": {"ready": True, "plan": "", "why": ""}} if self.own_agents.all() else {}),
        }

    def default_account(self) -> str:
        """A new chat's account: the first ready one in the user's order that can work now."""
        ready = self.accounts()
        usable = [a for a in self._account_order() if ready[a]["ready"]]
        if not usable:
            return "claude"
        if _cfg_fallback(self.cfg):
            free = [a for a in usable if not self._resting(a)]
            if free:
                return free[0]
        return usable[0]

    def _account_order(self) -> list[str]:
        """Codoh's accounts in the user's configured AI order."""
        ours = {health: account for account, health in HEALTH.items()}
        return [ours[a] for a in _cfg_ai_order(self.cfg) if a in ours]

    # ----- voice typing, tidied (story 294) -----

    def _talked_about(self, chat_id: str) -> str:
        """What a chat is about, in a few lines: it tells which word was meant. Its words only,
        no sentences: those end up in the message."""
        from codoh.engine import tidy

        chat = self._chat(chat_id) if chat_id else None
        if chat is None:
            return ""
        with chat.lock:
            data, items = chat.data, list(chat.items[-60:])
        lines = [f"Project: {Path(str(data.get('folder') or '')).name}"]
        if data.get("title") not in (None, "", NEW_CHAT):
            lines.append(f"Chat: {data['title']}")
        last = [next((str(i["text"]) for i in reversed(items)
                      if i.get("kind") == kind and i.get("text")), "")
                for kind in ("user", "assistant")]  # fmt: skip
        if words := tidy.words_of(" ".join(last)):
            lines.append(f"Words used in it: {', '.join(words)}")
        touched = [i for i in items if i.get("kind_of") in ("edit", "write", "read")]
        files = [Path(str(i.get("title") or "")).name for i in touched]
        if files := list(dict.fromkeys(filter(None, files)))[-12:]:
            lines.append(f"Files: {', '.join(files)}")
        return "\n".join(lines)

    def tidy_dictation(self, text: str, chat_id: str = "") -> dict:
        """What was dictated, made into a clean message by the orchestrator (or as heard when
        that's off, there's no AI, or it went wrong): {"ok", "text", "tidied"}."""
        from codoh.engine import tidy

        raw = str(text or "").strip()
        if not getattr(self.cfg, "tidy_dictation", True):
            return {"ok": True, "text": raw, "tidied": False}
        final, tidied = tidy.tidy(raw, self.ask_ai, self._talked_about(chat_id))
        return {"ok": True, "text": final, "tidied": tidied}

    def improve_prompt(self, text: str, chat_id: str = "", quote: str = "") -> dict:
        """What's typed in the message box, clearer and better ordered: {"ok", "text"/"error"}."""
        from codoh.engine import improve

        return improve.improve(text, self.ask_ai, self._talked_about(chat_id), quote)

    def when_words(self, text: str, now: str = "", day: bool = False, past: bool = False) -> dict:
        """The day (and time) meant by words the date field can't read: {"ok", "value"}."""
        from abdoh_core import when_words

        on = getattr(self.cfg, "dates_with_ai", True)
        return when_words.ask(text, now, day, past, self.ask_ai if on else None)

    # ----- how much of each plan is used (story 293) -----

    def commands(self, chat_id: str) -> dict:
        """The / menu's agent part (story 306): {"agent", "items", "known", "loading"}. Claude
        Code is asked in the chat's folder before the chat starts (its project's skills too)."""
        chat = self._chat(chat_id)
        if chat is None:
            return {"agent": "", "items": [], "known": False, "loading": False}
        agent = str(chat.data.get("agent") or "")
        folder = str(chat.data.get("folder") or "")
        found = self._commands.get((agent, folder))
        if found is None and agent == "claude":
            self._ask_commands(folder)
        known = found if found is not None else self._commands.get((agent, ""))
        return {"agent": agent, "items": list(known or []), "known": known is not None,
                "loading": found is None and folder in self._commands_asking}  # fmt: skip

    def context(self, chat_id: str) -> dict:
        """The Context panel (story 307): what's known now; Claude Code is asked again (the
        answer comes as the chat's next change)."""
        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        proc = chat.proc
        if proc is not None and not chat.running and hasattr(proc, "ask_context"):
            proc.ask_context()
        return {"ok": True, "context": chat.data.get("context"), "agent": chat.data.get("agent")}

    def skills(self, chat_id: str) -> dict:
        """The Skills panel (story 308): the agent's commands and skills (the / menu's), the
        SKILL.md files in its places, and those places."""
        from codoh.engine import skills

        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        agent = str(chat.data.get("agent") or "")
        folder = str(chat.data.get("folder") or "")
        files = skills.listed(agent, folder, self.home)
        known = {f["path"].lower() for f in files}
        for s in self._loaded_skills.get(folder, []) if agent == "claude" else []:
            if s.get("path") and s["path"].lower() not in known:  # plugins' and the like
                files.append({"name": s["name"], "about": "", "scope": "other", "path": s["path"]})
        return {"ok": True, "agent": agent, "places": skills.places(agent, folder, self.home),
                "files": files, "commands": self.commands(chat_id)}  # fmt: skip

    def add_skill(self, chat_id: str, name: str, use_when: str, scope: str = "project") -> dict:
        """A new SKILL.md for the chat's agent, for this project or every project. The agent
        starts afresh between replies to pick it up (its session goes on)."""
        from codoh.engine import skills

        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        agent = str(chat.data.get("agent") or "")
        folder = str(chat.data.get("folder") or "")
        try:
            path = skills.add(agent, scope, folder, name, use_when, self.home)
        except (skills.SkillError, OSError) as e:
            return {"ok": False, "error": str(e)}
        self._commands.pop((agent, folder), None)
        with chat.lock:
            proc = None if chat.running else chat.proc
            if proc is not None:
                chat.proc = None
        if proc is not None:
            proc.close()
        return {"ok": True, "path": str(path)}

    def _ask_commands(self, folder: str) -> None:
        exe = self.claude_exe()
        if not exe or not folder or folder in self._commands_asking or not Path(folder).is_dir():
            return
        self._commands_asking.add(folder)

        def run() -> None:
            try:
                found = self._probe(exe, Path(folder))
                if found and found.get("commands") is not None:
                    self._commands[("claude", folder)] = found["commands"]
                    self._commands.setdefault(("claude", ""), found["commands"])
            except Exception:
                log.debug("Codoh: couldn't ask Claude Code for its commands", exc_info=True)
            finally:
                self._commands_asking.discard(folder)

        threading.Thread(target=run, name="codoh-commands", daemon=True).start()

    def usage(self, refresh: bool = False) -> dict:
        """Each connected plan's usage, as its AI said it last: {"plans": [{account, name, plan,
        windows, credits, seen_at, note, limited_until, checking}], "top", "checking"}. Answers
        at once; `refresh` (the Usage panel opened) asks again in the background: Claude Code
        with one tiny Haiku reply when it said nothing for a while, Codex, OpenRouter's credit."""
        from abdoh_core.ai import health
        from abdoh_core.ai import usage as plan_usage

        ready = self.accounts()
        cards = []
        for account in self._account_order():
            info = ready.get(account) or {}
            if not info.get("ready"):
                continue
            card = {"account": account, "name": USAGE_NAMES.get(account, account),
                    "plan": str(info.get("plan") or ""), "windows": [], "credits": None,
                    "seen_at": 0.0, "note": "", "limited_until": 0.0,
                    "checking": False}  # fmt: skip
            seen = plan_usage.seen(account)
            if seen:
                card["windows"], card["seen_at"] = seen["windows"], seen["at"]
            problem = health.of(HEALTH.get(account, account), self._now)
            if problem and problem.get("kind") == "limit":
                card["limited_until"] = problem.get("resets_at") or problem.get("until") or 0.0
            if account == "claude":
                if refresh:
                    self._ask_claude_usage()
                card["checking"] = bool(self._usage_asking)
                if not card["windows"]:
                    card["note"] = "Codoh shows it after Claude's next reply."
            elif account == "chatgpt":
                if refresh:
                    self.codex.refresh()
                if not card["windows"]:
                    card["note"] = "Codoh shows it after ChatGPT's next reply."
            elif account == "gemini":
                if refresh:
                    self._ask_agy_usage()
                card["checking"] = bool(self._agy_asking)
                if not card["windows"]:
                    card["note"] = "Couldn't ask Antigravity yet." if not card["checking"] else ""
            elif account == "openrouter":
                if refresh:
                    self._ask_credits()
                card["credits"] = self._credits.get("left")
                card["seen_at"] = self._credits.get("at", 0.0)
                card["checking"] = bool(self._credits.get("asking"))
            cards.append(card)
        return {"plans": cards, "top": plan_usage.top(cards),
                "checking": any(c["checking"] for c in cards)}  # fmt: skip

    def spending_report(self, start: str = "", end: str = "") -> dict:
        """The Spending page: the last 24 hours, 7 and 30 days, and the days picked. Answers at
        once with what was read so far; the logs are read on in the background ("reading": ask
        again soon)."""
        self.spending.look()
        ready = self.accounts()
        folders = sorted(
            ((str(Path(f["path"])).lower(), f["name"]) for f in self.store.folders()),
            key=lambda f: -len(f[0]),
        )

        def name_of(folder: str) -> str:
            low = str(Path(folder)).lower()
            inside = (n for p, n in folders if low == p or low.startswith(p + os.sep))
            return next(inside, Path(folder).name or folder)

        report = self.spending.report(name_of, start, end)
        self._ask_key_spent()
        return {
            **report,
            "names": dict(USAGE_NAMES),
            "plans": {a: str(info.get("plan") or "") for a, info in ready.items()},
            "connected": [a for a in self._account_order() if ready[a]["ready"]],
            "pay": dict(getattr(self.cfg, "plan_prices", None) or {}),
            "reading": self.spending.reading,
            "ready": self.spending.ready,
            "priced": bool(self.spending.prices.models),
            "openrouter": self._key_spent.get("found") or {},
        }

    def _ask_key_spent(self) -> None:
        """What OpenRouter itself says the key spent, at most once a minute, in the background."""
        key = getattr(self.cfg, "openrouter_api_key", "")
        with self._lock:
            if not key:
                self._key_spent = {}
                return
            asked = self._key_spent.get("at", -1e9)
            if self._key_spent.get("asking") or self._now() - asked < KEY_SPENT_SECONDS:
                return
            self._key_spent.update(asking=True, at=self._now())

        def run() -> None:
            from abdoh_core.ai import openrouter_api as openrouter

            try:
                self._key_spent["found"] = openrouter.key_spending(key)
            except Exception:
                log.debug("Codoh: couldn't ask OpenRouter what the key spent", exc_info=True)
            finally:
                self._key_spent["asking"] = False

        threading.Thread(target=run, name="codoh-key-spent", daemon=True).start()

    def _count_tokens(self, chat: Chat, event: dict, by: dict) -> None:
        """A reply of an agent that keeps no log of its own ended: what it took is written down."""
        tokens = spending_module.of_acp(event.get("usage") or {})
        if tokens:
            self.spending.add(
                str(by.get("account") or ""),
                str(event.get("model") or by.get("model") or ""),
                project_of(chat.data),
                tokens,
                event.get("usd"),
            )

    def _keep_usage(self, ready: dict) -> None:
        """Usage ready before the panel opens: the free ones (Antigravity, OpenRouter) asked at
        start and every few minutes, in the background (Claude and Codex say it as they work)."""
        for account, ask in (("gemini", self._ask_agy_usage), ("openrouter", self._ask_credits)):
            if not (ready.get(account) or {}).get("ready"):
                continue  # not connected, or not known yet (the first seconds): looked at again
            if self._now() - self._usage_kept_at.get(account, -1e9) < USAGE_KEEP_SECONDS:
                continue
            self._usage_kept_at[account] = self._now()
            ask()

    def _usage_top(self) -> dict | None:
        """The window closest to its limit, from what the AIs said (never asks anyone)."""
        from abdoh_core.ai import usage as plan_usage

        cards = []
        for account in ("claude", "chatgpt", "gemini"):
            seen = plan_usage.seen(account)
            if seen:
                cards.append({"account": account, "name": USAGE_NAMES[account],
                              "windows": seen["windows"]})  # fmt: skip
        return plan_usage.top(cards)

    def _ask_claude_usage(self) -> None:
        """Claude Code only says its usage with a reply: when no reply came for a while, one
        tiny Haiku reply (a few tokens of the plan) brings it."""
        from abdoh_core.ai import usage as plan_usage

        seen = plan_usage.seen("claude")
        if seen and self._now() - seen["at"] < USAGE_ASK_SECONDS:
            return
        exe = self.claude_exe()
        with self._lock:
            if exe is None or self._usage_asking:
                return
            if self._now() - self._usage_asked_at < USAGE_ASK_SECONDS:
                return
            self._usage_asking, self._usage_asked_at = True, self._now()

        def run() -> None:
            try:
                plan_usage.ping_claude(exe)
            except Exception:
                log.debug("Codoh: couldn't ask Claude Code for its usage", exc_info=True)
            finally:
                self._usage_asking = False

        threading.Thread(target=run, name="codoh-usage", daemon=True).start()

    def _ask_agy_usage(self) -> None:
        """Antigravity's limits (`agy usage --json`: instant, no quota), at most once a minute,
        in the background (story 305)."""
        from abdoh_core.ai import usage as plan_usage

        exe = self.agy.exe()
        with self._lock:
            if (
                exe is None
                or self._agy_asking
                or self._now() - self._agy_asked_at < AGY_USAGE_SECONDS
            ):
                return
            self._agy_asking, self._agy_asked_at = True, self._now()

        def run() -> None:
            said = False
            try:
                said = plan_usage.ask_antigravity(exe)
            except Exception:
                log.debug("Codoh: couldn't ask Antigravity for its usage", exc_info=True)
            finally:
                if not said:  # asked again soon, not in a minute
                    self._agy_asked_at = self._now() - AGY_USAGE_SECONDS + AGY_RETRY_SECONDS
                self._agy_asking = False

        threading.Thread(target=run, name="codoh-agy-usage", daemon=True).start()

    def _ask_credits(self) -> None:
        """OpenRouter's credit left, in the background (its own cache keeps it a minute)."""
        key = getattr(self.cfg, "openrouter_api_key", "")
        with self._lock:
            if not key or self._credits.get("asking"):
                return
            self._credits["asking"] = True

        def run() -> None:
            from abdoh_core.ai import accounts as ai_accounts

            try:
                left = ai_accounts.openrouter_credits(key)
                self._credits.update(left=left, at=self._now())
            except Exception:
                log.debug("Codoh: couldn't ask OpenRouter for its credit", exc_info=True)
            finally:
                self._credits["asking"] = False

        threading.Thread(target=run, name="codoh-credit", daemon=True).start()

    def _resting(self, account: str) -> dict | None:
        """The account's problem while it can't work (its limit, signed out), or None."""
        from abdoh_core.ai import health

        problem = health.resting(HEALTH.get(account, account), self._now)
        return problem if problem and problem["kind"] in MOVES_ON else None

    def _next_account(self, account: str) -> str | None:
        """Where a chat on `account` goes on: the next ready account in the user's order that
        can work now (None: there's none, or the takeover is off)."""
        if not _cfg_fallback(self.cfg):
            return None
        ready = self.accounts()
        for other in self._account_order():
            if other != account and ready[other]["ready"] and not self._resting(other):
                return other
        return None

    def claude_limited(self) -> bool:
        return bool(self._claude_limit())

    def _claude_limit(self) -> dict | None:
        problem = self._resting("claude")
        return problem if problem and problem["kind"] == "limit" else None

    def models(self, refresh: bool = False) -> dict:
        """Every account's models: Claude's from Claude Code (asked once in the background),
        the ChatGPT plan's from Codex (asked now and then in the background)."""
        from abdoh_core.ai.agents.claude import MODELS

        if refresh:
            self._claude_silent = -1e9
        self._probe_claude()
        if refresh:
            self.codex.refresh()
            self.agy.refresh()
        ready = self.accounts()
        chatgpt, gemini, paid = ready["chatgpt"], ready["gemini"], ready["openrouter"]
        if paid["ready"]:
            self._list_openrouter_models()
        groups = [
            {"account": "claude", "agent": "claude", "name": "Claude",
             "plan": self.claude_plan, "ready": ready["claude"]["ready"],
             "why": ready["claude"]["why"], "error": "", "models": self.claude_models or MODELS},
            {"account": "chatgpt", "agent": "codex", "name": "ChatGPT", "plan": chatgpt["plan"],
             "ready": chatgpt["ready"], "why": chatgpt["why"], "error": "",
             "models": self.codex.models() if chatgpt["ready"] else [],
             "setup": chatgpt["setup"]},
            {"account": "gemini", "agent": "antigravity", "name": "Gemini", "plan": "",
             "ready": gemini["ready"], "why": gemini["why"], "error": "",
             "models": model_list.fold_efforts(self.agy.models()) if gemini["ready"] else [],
             "setup": gemini["setup"]},
            {"account": "openrouter", "agent": "opencode", "name": "OpenRouter", "plan": "",
             "ready": paid["ready"], "why": paid["why"], "error": "", "search": True,
             "models": self.openrouter_models if paid["ready"] else []},
        ]  # fmt: skip
        if "custom" in ready:
            groups.append({"account": "custom", "agent": "custom", "name": ACCOUNTS["custom"],
                           "plan": "", "ready": True, "why": "", "error": "",
                           "models": self.own_agents.models()})  # fmt: skip
        order = self._account_order()
        groups.sort(key=lambda g: order.index(g["account"]) if g["account"] in order else 99)
        return {"accounts": groups}

    def _list_openrouter_models(self) -> None:
        """OpenRouter's models that can use tools (its list says), asked in the background:
        each runs in the agent of its maker."""
        from abdoh_core.ai.agents.opencode import runner_for

        with self._lock:
            fresh = time.monotonic() - self._openrouter_asked < MODELS_SECONDS
            if (self.openrouter_models and fresh) or self._listing:
                return
            self._listing = True
            self._openrouter_asked = time.monotonic()

        def run() -> None:
            try:
                found = [{"id": m["id"], "name": m["name"], "line": m.get("price") or "",
                          "agent": runner_for(m["id"])}
                         for m in self._list_openrouter() if m.get("tools")]  # fmt: skip
                self.openrouter_models = found
            except Exception as e:
                log.info("Codoh: couldn't list OpenRouter's models: %s", e)
            finally:
                self._listing = False

        threading.Thread(target=run, name="codoh-openrouter", daemon=True).start()

    def find_model(self, name: str) -> list[dict]:
        """The models (of the accounts that are ready) `name` means, loosely: "opus 5.5"."""
        groups = [g for g in self.models()["accounts"] if g["ready"]]
        return model_list.find(name, groups)

    # ----- the agents kept new (abdoh_core/ai/agents/updates.py) -----

    def working(self, agent: str) -> bool:
        """One of this agent's chats is working now."""
        with self._lock:
            return any(c.running and c.data.get("agent") == agent for c in self._chats.values())

    def update_claude(self, updater=None) -> bool:
        """Claude Code's own updater, unless it's an editor's copy. True when it got newer:
        its models and commands are asked again."""
        from abdoh_core.ai.agents import updates

        exe = self.claude_exe()
        if not exe or updates.in_editor(Path(exe)):
            return False
        if not (updater or updates.self_update)(Path(exe), "Claude Code"):
            return False
        # asked again now; its old list stays until the new is in
        self._claude_asked = self._claude_silent = -1e9
        self._commands = {k: v for k, v in self._commands.items() if k[0] != "claude"}
        self._probe_claude()
        return True

    def keep_agents_new(self, stop: threading.Event):
        """Claude Code, Codex and Antigravity checked for updates now and then (the app
        starts this; tests don't)."""
        from abdoh_core.ai.agents.updates import Agent, Updates

        agents = [
            Agent("Claude Code", self.update_claude, lambda: self.working("claude")),
            Agent("Codex", self.codex.update, lambda: self.working("codex")),
            Agent("Antigravity", self.agy.update, lambda: self.working("antigravity")),
        ]
        enabled = lambda: bool(getattr(self.cfg, "update_agents", True))  # noqa: E731
        return Updates(agents, enabled=enabled).start(stop)

    def keep_models_new(self, stop: threading.Event, every: float = MODELS_CHECK_SECONDS):
        """Claude Code's and OpenRouter's model lists asked again each MODELS_SECONDS, with
        the window open or not (the app starts this; tests don't). Codex and Antigravity
        ask again by themselves (their CHECK_SECONDS)."""

        def loop() -> None:
            while not stop.wait(every):
                try:
                    self._probe_claude()
                    if self.openrouter_models:  # listed before: the key is there
                        self._list_openrouter_models()
                except Exception:
                    log.debug("Codoh: couldn't ask for the models again", exc_info=True)

        thread = threading.Thread(target=loop, name="codoh-model-lists", daemon=True)
        thread.start()
        return thread

    def keep_tidy(self, stop: threading.Event, every: float = TIDY_SECONDS):
        """Agents unused for a while closed, old checkpoints dropped and the free usages kept
        fresh, with the window open or not (the app starts this; tests don't)."""

        def loop() -> None:
            pause = min(every, TIDY_FIRST_SECONDS)
            while not stop.wait(pause):
                self.tidy()
                pause = every

        thread = threading.Thread(target=loop, name="codoh-tidy", daemon=True)
        thread.start()
        return thread

    def tidy(self) -> None:
        """One round of keep_tidy."""
        for job in (self.go_on_due, self.prune_checkpoints, self.empty_trash, self._close_idle,
                    self.copies.tidy,
                    lambda: self._keep_usage(self.accounts())):  # fmt: skip
            try:
                job()
            except Exception:
                log.debug("Codoh: couldn't tidy up", exc_info=True)

    def _save_settings(self, patch: dict) -> dict:
        if refused := policy.refused_settings(patch, self.cfg.app_dir):
            return {"ok": False, "error": next(iter(refused.values()))}
        save_config(self.cfg, patch)
        return {"ok": True}

    def asking(self) -> dict[str, dict]:
        """The chats that wait for the user's OK or answer, and what for: the one that asked last
        first."""
        with self._lock:
            chats = list(self._chats.values())
        found = []
        for chat in chats:
            with chat.lock:
                item = next((i for i in reversed(chat.items) if i.get("kind") == "approval"
                             and i.get("state") == "waiting"), None)  # fmt: skip
                if item is not None:
                    found.append((chat.data["id"], dict(item)))
        return dict(sorted(found, key=lambda one: one[1].get("at", 0), reverse=True))

    def activity(self) -> tuple[int, int]:
        """How many chats work now, and how many of them wait for the user: from memory, so
        the tray icon and Abdoh can ask all the time."""
        with self._lock:
            working = [c.status for c in self._chats.values() if c.running]
        return len(working), working.count("Waiting for you")

    def models_key(self) -> str:
        """Changes when a model list or a model's name does (a new Opus): the page polls it
        and asks for the lists again then."""

        def names(models) -> list:
            return [[m.get("id"), m.get("name")] for m in models or [] if isinstance(m, dict)]

        lists = [self.claude_plan, names(self.claude_models), names(self.openrouter_models)]
        for setup in (self.codex, self.agy):
            try:
                lists.append(names(setup.models()))
            except Exception:
                lists.append([])
        return format(zlib.crc32(json.dumps(lists).encode("utf-8")), "08x")

    def _probe_claude(self) -> None:
        """Claude Code asked for the plan's models: at first, again each MODELS_SECONDS (a new
        model shows without an update) and right after it updated."""
        now = time.monotonic()
        if self.claude_models:
            due = now - self._claude_asked >= MODELS_SECONDS
        else:  # none yet: each message asks for them, and each try starts Claude Code
            due = now - self._claude_silent >= PROBE_PAUSE_SECONDS
        if not due or self._probing:
            return
        exe = self.claude_exe()
        if not exe:
            return
        self._probing = True
        self._claude_asked = now
        folder = self.store.root
        folder.mkdir(parents=True, exist_ok=True)

        def run() -> None:
            try:
                found = self._probe(exe, folder)
                if found and found.get("models"):
                    self.claude_models = found["models"]
                    self.claude_plan = found.get("plan") or self.claude_plan
                if found and found.get("commands") is not None:
                    self._commands.setdefault(("claude", ""), found["commands"])
            except Exception:
                log.debug("Codoh: couldn't ask Claude Code for its models", exc_info=True)
            finally:
                if not self.claude_models:
                    self._claude_silent = time.monotonic()
                self._probing = False

        threading.Thread(target=run, name="codoh-models", daemon=True).start()

    def state(self) -> dict:
        """Everything the page needs to draw its side: folders, chats, plans."""
        folders, defaults, known = [], self.store.defaults(), self.store.folders()
        general = self.no_project
        if not any(general.holds(f["path"]) for f in known):
            known.append(general.row())  # always there; latest first once it's used
        for f in known:
            path = Path(f["path"])
            if self._is_themes_folder(path):
                continue  # theme chats open from Settings → Themes, never as a project
            own = defaults.get(folder_key(f["path"]))
            row = {**f, "exists": path.is_dir(), **({"defaults": own} if own else {})}
            if general.holds(f["path"]):  # made when it's needed
                row = {**row, "exists": True, "general": True, "made": row["exists"]}
            folders.append(row)
        chats = self.store.chats()
        for c in chats:
            if self._is_themes_folder(Path(str(c.get("folder") or ""))):
                c["kind"] = "theme"
        archived: dict[str, int] = {}  # folder -> how many: the page asks for them when it's opened
        for c in chats:
            if c.get("archived"):
                archived[project_of(c)] = archived.get(project_of(c), 0) + 1
        chats = [c for c in chats if not c.get("archived")]
        with self._lock:
            for chat in self._chats.values():
                if chat.running:
                    for c in chats:
                        if c["id"] == chat.data["id"]:
                            c["running"] = True
                            c["waiting"] = chat.status == "Waiting for you"
        limited = self._claude_limit()  # the page says until when, if Claude said
        return {
            "can": list(CAN),
            "models_key": self.models_key(),
            "folders": folders,
            "chats": chats,
            "archived": archived,
            "accounts": self.accounts(),
            "default_account": self.default_account(),
            "limited_until": limited["until"] if limited else 0,
            "limited_text": _until_text(limited, self._now()),
            "steps_at_once": _cfg_steps_at_once(self.cfg),
            "usage_top": self._usage_top(),
            "forbidden": policy.forbidden(self.cfg.app_dir),
        }

    # ----- what's allowed here (codoh/engine/policy.py) -----

    def _allowed(self, mode: str) -> str:
        """The mode, or the freest one the rules leave."""
        if mode == "full" and policy.mode_why_not(mode, policy.load_policy(self.cfg.app_dir)):
            return "auto_edit"
        return mode

    # ----- folders -----

    def _is_themes_folder(self, path: Path) -> bool:
        """The folder of the user's own themes (custom_themes.root): its chats are theme
        chats, and it isn't one of the user's projects."""
        from codoh import custom_themes

        known = self._theme_folders.get(str(path))
        if known is not None:
            return known
        root = getattr(self, "_themes_root", None)
        if root is None:
            try:
                root = self._themes_root = str(
                    (Path(self.cfg.app_dir) / custom_themes.FOLDER).resolve()
                ).casefold()
            except (AttributeError, OSError, TypeError):
                return False
        try:
            found = self._theme_folders[str(path)] = str(path.resolve()).casefold() == root
            return found
        except OSError:
            return False

    def _folder_git(self, folder: Path) -> dict | None:
        info = self._git.info(folder)
        if info is not None:
            return info
        finder = getattr(self._git, "find_repos", None)
        if not callable(finder):
            return None
        repos = finder(folder)
        if not repos:
            return None
        branch = repos[0]["branch"] if len(repos) == 1 else f"{len(repos)} repos"
        return {
            "branch": branch,
            "changed": sum(int(r.get("changed", 0)) for r in repos),
            "repos": len(repos),
            "each": repos,  # the page's list of them shows the same numbers
        }

    def _repo_dir(self, folder: Path, repo: str) -> Path | None:
        rel = str(repo or "").strip()
        if not rel:
            return folder
        check = getattr(self._git, "inside", git.inside)
        target = check(folder, rel)
        return target if target is not None and target.is_dir() else None

    def apart(self, folder: str | Path) -> bool:
        """Its chats have nothing to do with each other: themes, and chats without a project."""
        return self._is_themes_folder(Path(folder)) or self.no_project.holds(folder)

    def open_folder(self, path: str) -> dict:
        if self.no_project.holds(path):
            path = str(self.no_project.make())
        folder = Path(str(path or "")).expanduser()
        if not str(path or "").strip() or not folder.is_dir():
            return {"ok": False, "error": "That folder doesn't exist."}
        entry = self.store.add_folder(folder.resolve())
        pins.hide(self.layout, entry["path"], False)  # opened: it's wanted again
        return {"ok": True, "folder": entry, "git": self._folder_git(folder)}

    def latest_or_new(self, path: str) -> dict:
        """The folder in the list, and its chat to go on with: the latest one, else a new one."""
        opened = self.open_folder(path)
        if not opened["ok"]:
            return opened
        folder = opened["folder"]["path"]
        chats = [
            c for c in self.store.chats()
            if self._same_folder(project_of(c), folder)
            and not (c.get("archived") or c.get("moved") or c.get("theme"))
        ]  # fmt: skip
        if chats:
            return {"ok": True, "chat": max(chats, key=lambda c: c.get("updated") or 0)}
        return self.new_chat(folder)

    def folder_info(self, path: str) -> dict:
        folder = Path(path)
        return {
            "ok": folder.is_dir(),
            "git": self._folder_git(folder) if folder.is_dir() else None,
        }

    def forget_folder(self, path: str) -> dict:
        self.store.forget_folder(path)
        return {"ok": True}

    @staticmethod
    def _same_folder(a: str, b: str) -> bool:
        """The same folder, as Windows compares paths (case and slashes don't matter)."""
        import os

        norm = lambda p: os.path.normcase(os.path.normpath(str(p or "")))  # noqa: E731
        return bool(str(a or "").strip()) and norm(a) == norm(b)

    def remove_project(self, path: str) -> dict:
        """Remove a project from Codoh: its chats are deleted (a running one is stopped first)
        and the folder is forgotten. Nothing on disk is touched (ABDOH_EPIC_17.md, story 233).
        Forgetting the folder alone wasn't enough: the chats list rebuilt it from its chats."""
        ids = [c["id"] for c in self.store.chats() if self._same_folder(project_of(c), path)]
        stopped, kept, folders = 0, [], FileBefore(self.store.root / "folders.json")
        entries = [f for f in self.store.folders() if self._same_folder(f["path"], path)]
        for chat_id in ids:
            with self._lock:
                live = self._chats.get(chat_id)
            if live is not None and live.running:
                stopped += 1
            if live is not None and live.elsewhere() and not live.data.get("moved"):
                continue
            if self._take_out(chat_id):
                kept.append(chat_id)
        for f in self.store.folders():
            if self._same_folder(f["path"], path):
                self.store.forget_folder(f["path"])
        folders.changed()
        log.info("Codoh: removed a project with %d chats", len(ids))

        def restore() -> None:
            for chat_id in kept:
                self.store.restore(chat_id)
            if not folders.put_back():
                for entry in entries:
                    self.store.add_folder(Path(entry["path"]))
            self._chat_changed()

        return {"ok": True, "chats": len(ids), "stopped": stopped,
                "undo": self._undos.keep(restore)}  # fmt: skip

    # ----- source control (ABDOH_EPIC_17.md, story 238) -----

    def git_op(self, path: str, repo: str, op: str, args: dict | None = None) -> dict:
        """One git operation from the Changes tab (gitops.do's allowlist) in the project's
        repository (or the nested one `repo` names). An operation that throws work away while
        a chat works in that folder asks first ("busy"); args.force says go on."""
        from codoh.engine import gitops

        root = Path(str(path or ""))
        if not root.is_dir():
            return {"ok": False, "error": "That folder doesn't exist."}
        target = self._repo_dir(root, str(repo or "").strip().replace("\\", "/").strip("/"))
        if target is None:
            return {"ok": False, "error": "That repository path is outside this project folder."}
        args = dict(args or {})
        if op in gitops.DESTRUCTIVE and not args.get("force_busy") and self._busy_in(root, target):
            return {"ok": False, "busy": True,
                    "error": "Codoh is working in this folder: stop it first?"}  # fmt: skip
        if op == "ai_message":
            return self._commit_message(target)
        if op == "commit" and args.get("message"):
            from codoh.engine import prs

            how = policy.conventions(self.cfg.app_dir)
            args["message"] = prs.ensure_clean_commit_message(
                target, args["message"], strip=how["strip_co_author"]
            )
            if why := policy.style_why_not(args["message"], how["commit_convention"]):
                return {"ok": False, "error": why}
        done = gitops.do(target, self.cfg.app_dir, op, args)
        if op not in ("status", "diff", "picture", "branches", "stash_list", "log", "show",
                      "commit_diff"):  # fmt: skip
            self._paths_cache.pop(str(root), None)
            said = "done" if done.get("ok") else done.get("error")
            log.info("Codoh: git %s in %s: %s", op, target.name, said)
        return done

    def _busy_in(self, root: Path, repo: Path) -> bool:
        """Whether a chat works in this folder, or anywhere in the repository git would change."""
        with self._lock:
            folders = [c.data.get("folder", "") for c in self._chats.values() if c.running]
        top = str(git.top(repo))
        return any(
            self._same_folder(folder, str(root)) or self._same_folder(str(git.top(folder)), top)
            for folder in folders
        )

    def _commit_message(self, repo: Path) -> dict:
        """A commit message Codoh's AI writes from the staged diff, in the repo's style."""
        from codoh.engine import gitops

        if self.ask_ai is None:
            return {"ok": False, "error": "Codoh's AI isn't ready to write it."}
        try:
            ctx = gitops.commit_context(repo)
        except gitops.GitFailed as e:
            return {"ok": False, "error": e.error}
        if not ctx["diff"].strip():
            return {"ok": False, "error": "There are no changes to describe."}
        try:
            style = policy.conventions(self.cfg.app_dir)["commit_convention"]
            message = gitops.clean_message(self.ask_ai(gitops.message_prompt(ctx, style), 45.0))
        except Exception:
            log.debug("Codoh: the commit message failed", exc_info=True)
            message = ""
        if not message:
            return {"ok": False, "error": "Codoh's AI didn't write a message. Try again."}
        return {"ok": True, "message": message}

    def changes(self, path: str, repo: str = "") -> dict:
        """Which repositories the folder holds and the one Changes shows: `repo`, else the folder
        itself, or the first one inside it with changes. Its files: git_op's "status"."""
        root = Path(path)
        none = {"ok": False, "repos": [], "active_repo": ""}
        if not root.is_dir():
            return {**none, "error": "That folder doesn't exist."}
        finder = getattr(self._git, "find_repos", None)
        repos = finder(root) if callable(finder) else []
        rel = str(repo or "").strip().replace("\\", "/").strip("/")
        if rel:
            target = self._repo_dir(root, rel)
            if target is None:
                error = "That repository path is outside this project folder."
                return {**none, "repos": repos, "error": error}
            active = target.relative_to(root.resolve()).as_posix()
            return {"ok": True, "repos": repos, "active_repo": "" if active == "." else active}
        if not repos:
            error = "No git repositories found in this folder (or git isn't installed)."
            return {**none, "error": error}
        own = next((r for r in repos if not r["rel"]), None)
        shown = own or next((r for r in repos if r["changed"]), repos[0])
        return {"ok": True, "repos": repos, "active_repo": shown["rel"]}

    def diff(self, path: str, file: str, repo: str = "") -> dict:
        root = Path(path)
        target = self._repo_dir(root, repo)
        if target is None:
            return {
                "ok": False,
                "diff": "",
                "error": "That repository path is outside this project folder.",
            }
        return {"ok": True, "diff": self._git.diff(target, file)}

    def _git_statuses(self, folder: Path) -> dict[str, str]:
        """For the files tree: {path in this folder: what happened to it}."""
        found = self._git.states(folder) or {}
        here = folder.relative_to(git.top(folder)).as_posix()
        begins = "" if here == "." else f"{here}/"  # git names files from the repository's top
        return {p[len(begins) :]: state for p, state in found.items() if p.startswith(begins)}

    def tree(self, folder: str, rel: str = "") -> dict:
        from codoh.engine import workspace

        root = Path(str(folder or ""))
        statuses = self._git_statuses(root) if root.is_dir() else {}
        return workspace.list_dir(root, rel, statuses=statuses)

    def tree_many(self, folder: str, rels: list[str]) -> dict:
        """Several folders of the tree at once, with one look at git (the live refresh)."""
        from codoh.engine import workspace

        root = Path(str(folder or ""))
        if not root.is_dir():
            return {"ok": False, "error": "That folder doesn't exist."}
        statuses = self._git_statuses(root)
        listed: dict[str, dict] = {}
        for rel in list(dict.fromkeys(str(r or "") for r in rels or [""]))[:64]:
            listed[rel] = workspace.list_dir(root, rel, statuses=statuses)
        return {"ok": True, "dirs": listed}

    def tree_stamps(self, folder: str, rels: list[str], file: str = "", outside=False) -> dict:
        from codoh.engine import workspace

        return workspace.stamps(Path(str(folder or "")), rels, file, outside=outside)

    def git_stamp(self, folder: str, repo: str = "", files=()) -> dict:
        """The folder's git state as a fingerprint (story 318A): the page asks every two
        seconds and reads the chip, Changes and History again only when it moves. A folder of
        several repositories: they're found again at most once a minute. `files`: the ones
        Changes shows (of `repo`), their own fingerprint, as "seen" in git_op's "status"."""
        root = Path(str(folder or ""))
        if not root.is_dir():
            return {"ok": False}
        repos: list = []
        if git.git_dir(git.top(root)) is None:
            key, now = str(root), time.monotonic()
            kept = self._repos_cache.get(key)
            if kept is None or now - kept[0] > 60.0:
                finder = getattr(self._git, "find_repos", None)
                found = finder(root) if callable(finder) else []
                kept = (now, [root / r["rel"] for r in found or [] if r.get("rel")])
                self._repos_cache[key] = kept
            repos = kept[1]
        shown = self._repo_dir(root, repo) if files else None
        seen = git.files_stamp(git.top(shown), list(files)[:2000]) if shown else ""
        return {"ok": True, "stamp": git.stamp(root, repos), "seen": seen}

    def find_files(self, folder: str, query: str = "", limit: int = 80) -> dict:
        from codoh.engine import workspace

        root = Path(str(folder or ""))
        statuses = self._git_statuses(root) if root.is_dir() else {}
        return workspace.find_files(root, query, limit=limit, statuses=statuses)

    # ----- search in every chat, and in the files (engine/search.py) -----

    def _open_items(self, chat_id: str) -> list | None:
        with self._lock:
            chat = self._chats.get(chat_id)
        if chat is None:
            return None
        with chat.lock:
            return list(chat.items)

    def search_chats(self, typed: str, before: float = 0.0) -> dict:
        found = self._chat_search.find(typed, float(before or 0))
        theme = lambda c: self._is_themes_folder(Path(c["folder"]))  # noqa: E731
        return {**found, "chats": [c for c in found["chats"] if not theme(c)]}

    def search_text(self, folder: str, typed: str) -> dict:
        root = Path(str(folder or ""))
        if not root.is_dir():
            return {"ok": False, "error": "That folder doesn't exist."}
        return self._text_search.find(root, typed, lambda: self.paths(str(root)).get("files", []))

    def paths(self, folder: str) -> dict:
        """The project's files and folders for the @ picker, with git's states; kept 10 s
        (the picker asks as you type)."""
        from codoh.engine import workspace

        root = Path(str(folder or ""))
        key = str(root)
        now = time.monotonic()
        kept = self._paths_cache.get(key)
        if kept is not None and now - kept[0] < 10.0:
            return kept[1]
        found = workspace.list_paths(root)
        if found.get("ok"):
            found["states"] = self._git_statuses(root) if root.is_dir() else {}
            self._paths_cache[key] = (now, found)
        return found

    def _to_save(self, chat_id: str) -> tuple[dict, list[dict]] | None:
        """A chat and its messages, to write down: one that isn't open is read only for this."""
        items = self._open_items(chat_id)
        if items is not None:
            chat = self._chat(chat_id)
            with chat.lock:
                return dict(chat.data), items
        data = self.store.load(chat_id)
        return (data, data.get("items") or []) if data is not None else None

    def export_chat(self, chat_id: str, kind: str, steps: bool, target: Path) -> dict:
        """The chat as a document in `target`: "md", or "html" with its pictures inside. {ok,
        name}. An older file there is only replaced when the new one is whole."""
        from codoh.engine import attachments, export, workspace

        found = self._to_save(chat_id)
        if found is None or kind not in export.KINDS:
            return {"ok": False, "error": "That chat is gone."}
        chat, items = found
        folder = Path(str(chat.get("folder") or ""))
        by = lambda one: who(one, plan=False)  # noqa: E731

        def attached(item: dict):
            files = item.get("attachments")
            for file in attachments.located(self.store.root, chat_id, folder, files):
                path = Path(str(file.get("path") or ""))
                url = file.get("kind") == "image" and workspace.inside_page(path.parent, path)
                if url:
                    yield str(file.get("name") or path.name), url

        if kind == "md":
            parts = export.as_markdown(chat, items, steps, by)
        else:
            shown = lambda path: workspace.inside_page(folder, path)  # noqa: E731
            parts = export.as_page(chat, items, steps, by, shown, attached)
        part = target.with_name(f"{target.name}.part")
        try:
            with open(part, "w", encoding="utf-8", newline="\n") as file:
                file.writelines(parts)
            os.replace(part, target)
        except OSError as e:
            part.unlink(missing_ok=True)
            return {"ok": False, "error": f"Couldn't save it: {e.strerror or e}"}
        return {"ok": True, "name": export.file_name(chat.get("title") or "", kind)}

    def export_text(self, chat_id: str, steps: bool = False) -> dict:
        """The same as Markdown, to copy."""
        from codoh.engine import export

        found = self._to_save(chat_id)
        if found is None:
            return {"ok": False, "error": "That chat is gone."}
        parts = export.as_markdown(*found, steps, lambda one: who(one, plan=False))
        return {"ok": True, "text": "".join(parts)}

    def read_document(self, folder: str, path: str, outside: bool = False) -> dict:
        from codoh.engine import workspace

        return workspace.read_document(Path(str(folder or "")), path, outside=outside)

    def read_image(self, folder: str, path: str, **how) -> dict:
        from codoh.engine import workspace

        return workspace.read_image(Path(str(folder or "")), path, **how)

    def whole_file(self, folder: str, path: str, side: int = 0, chat_id: str = "") -> dict:
        """For the phone. A picture outside the project (an agent's screenshot in its own folder)
        only when an answer in that chat shows it."""
        from codoh.engine import workspace

        root = Path(str(folder or ""))
        got = workspace.whole_file(root, path, side)
        chat = self._chat(chat_id) if chat_id and not got["ok"] else None
        if chat is None:
            return got
        with chat.lock:
            said = [i.get("text") or "" for i in chat.items if i.get("kind") == "assistant"]
        if any(workspace.shows(text, path) for text in said):
            return workspace.whole_file(root, path, side, outside=True)
        return got

    def read_file(self, folder: str, path: str, line: int = 1, outside: bool = False) -> dict:
        """The whole file, `line` the one to show first. `outside`: the computer's Preview may
        open a full path elsewhere (never the phone)."""
        from codoh.engine import workspace

        root = Path(str(folder or ""))
        return workspace.read_file_preview(root, path, line=line, outside=outside)

    def _terminal_folder(self, chat_id: str) -> Path | None:
        if str(chat_id).startswith("ssh:"):  # on another computer (ssh_terminal)
            return Path.home()
        chat = self._chat(chat_id)
        if chat is None:
            return None
        folder = Path(chat.data["folder"])
        return folder if folder.is_dir() else None

    def _terminal_for(self, chat_id: str, term_id: str = ""):
        folder = self._terminal_folder(chat_id)
        if folder is None:
            return None
        return self.terminals.session(chat_id, folder, term_id=term_id)

    def term_list(self, chat_id: str) -> dict:
        folder = self._terminal_folder(chat_id)
        if folder is None:
            return {
                "ok": False,
                "error": "Open a chat in an existing folder first.",
                "terminals": [],
            }
        tabs = self.terminals.list_sessions(chat_id, folder)
        return {"ok": True, "terminals": tabs, "active_id": tabs[0]["id"] if tabs else ""}

    def term_new(self, chat_id: str, name: str = "") -> dict:
        folder = self._terminal_folder(chat_id)
        if folder is None:
            return {"ok": False, "error": "Open a chat in an existing folder first."}
        return self.terminals.new_session(chat_id, folder, name=name)

    # ----- Run buttons (story 311) -----

    def runs(self, chat_id: str) -> dict:
        """The project's scripts and the user's own, and which are running (by tab name)."""
        from codoh.engine import project_runs

        folder = self._terminal_folder(chat_id)
        if folder is None:
            return {"ok": False, "error": "Open a chat in an existing folder first."}
        project = project_of(self._chat(chat_id).data)  # a copy has the project's own buttons
        found = [{**r, "key": f"{r['from']}:{r['name']}"} for r in project_runs.found(folder)]
        own = [{**r, "key": f"own:{r['name']}", "from": "yours"} for r in self.store.runs(project)]
        tabs = {t["name"]: t for t in self.terminals.list_sessions(chat_id, folder)}
        for run in found + own:
            tab = tabs.get(run["name"])
            if tab is not None:
                run["term_id"], run["running"] = tab["id"], tab["running"]
                run["address"] = tab.get("address") or ""
        return {"ok": True, "found": found, "own": own}

    def run_save(self, chat_id: str, run: dict, old_name: str = "") -> dict:
        """Add or change one of the user's own Run buttons for this folder."""
        from codoh.engine import project_runs

        folder = self._terminal_folder(chat_id)
        if folder is None:
            return {"ok": False, "error": "Open a chat in an existing folder first."}
        checked = project_runs.own(run)
        if checked is None:
            return {"ok": False, "error": "Give it a name and a command (one line)."}
        project = project_of(self._chat(chat_id).data)
        kept = [r for r in self.store.runs(project) if r["name"] not in (old_name, checked["name"])]
        self.store.save_runs(project, [*kept, checked])
        return {"ok": True, "run": checked}

    def run_delete(self, chat_id: str, name: str) -> dict:
        folder = self._terminal_folder(chat_id)
        if folder is None:
            return {"ok": False, "error": "Open a chat in an existing folder first."}
        project = project_of(self._chat(chat_id).data)
        self.store.save_runs(project, [r for r in self.store.runs(project) if r["name"] != name])
        return {"ok": True}

    def run_start(self, chat_id: str, key: str) -> dict:
        """Run a script by its key, in a terminal tab of its own name (that tab again if it's
        there; nothing new if it's still running). {"ok", "term_id", "already"}"""
        listed = self.runs(chat_id)
        if not listed.get("ok"):
            return listed
        run = next((r for r in listed["found"] + listed["own"] if r["key"] == key), None)
        if run is None:
            return {"ok": False, "error": "That script isn't there any more."}
        if run.get("running"):
            return {"ok": True, "term_id": run["term_id"], "already": True}
        term_id = run.get("term_id", "")
        if not term_id:
            made = self.term_new(chat_id, run["name"])
            if not made.get("ok"):
                return made
            term_id = made["terminal"]["id"]
        result = self.term_run(chat_id, run["command"], term_id)
        return {**result, "term_id": term_id, "url": run.get("url", "")}

    def term_close(self, chat_id: str, term_id: str) -> dict:
        if not term_id:
            return {"ok": False, "error": "Missing terminal id."}
        return self.terminals.close_session(chat_id, term_id)

    def term_run(self, chat_id: str, command: str, term_id: str = "") -> dict:
        folder = self._terminal_folder(chat_id)
        if folder is None:
            return {"ok": False, "error": "Open a chat in an existing folder first."}
        return self.terminals.run(chat_id, folder, command, term_id=term_id)

    def term_poll(self, chat_id: str, since: int = 0, term_id: str = "") -> dict:
        folder = self._terminal_folder(chat_id)
        if folder is None:
            return {"ok": False, "error": "That chat isn't open."}
        session = self.terminals.session(chat_id, folder, term_id=term_id)
        snap = session.poll(since)
        snap["term_id"] = session.id
        snap["terminals"] = self.terminals.list_sessions(chat_id, folder)
        return snap

    def term_stop(self, chat_id: str, term_id: str = "") -> dict:
        session = self._terminal_for(chat_id, term_id=term_id)
        if session is None:
            return {"ok": True, "stopped": False}
        return session.stop()

    def term_clear(self, chat_id: str, term_id: str = "") -> dict:
        session = self._terminal_for(chat_id, term_id=term_id)
        if session is None:
            return {"ok": True}
        return session.clear()

    # ----- chats -----

    def project_defaults(self, folder: str, chosen: dict | None) -> dict:
        """What new chats in a folder start with: {account, model, name, mode, effort, where},
        each only when it's chosen; {} goes back to the usual ones."""
        raw = chosen if isinstance(chosen, dict) else {}
        kept: dict = {}
        if raw.get("account") in ACCOUNTS:
            kept["account"], kept["model"] = raw["account"], str(raw.get("model") or "")
            kept["name"] = str(raw.get("name") or kept["model"])[:80]
        for key, known in (("mode", MODES), ("effort", ("", *EFFORTS)), ("where", where.CHOICES)):
            if raw.get(key) in known:  # effort "": the model's own
                kept[key] = raw[key]
        self.store.save_defaults(folder, kept)
        return {"ok": True, "defaults": kept}

    def _default_model(self, own: dict) -> tuple[str, str, str]:
        """(account, model, "") of a project's defaults, or the usual ones and why."""
        account, model = own["account"], own.get("model", "")
        name = own.get("name") or model
        group = next(g for g in self.models()["accounts"] if g["account"] == account)
        if not group["ready"]:
            said = f"{group['name']} isn't ready, so this chat has the usual model."
            return self.default_account(), "", said
        # Claude's list is only a guess until Claude Code said it
        known = self.claude_models if account == "claude" else group["models"]
        if model and known and not any(model in (m["id"], *(m.get("ids") or ())) for m in known):
            return account, "", f"{name} isn't there any more, so this chat has the usual model."
        return account, model, ""

    def new_chat(
        self,
        folder: str,
        account: str = "",
        model: str = "",
        mode: str = "",
        target: ExecutionTarget | dict | None = None,
    ) -> dict:
        if self.no_project.holds(folder):
            folder = str(self.no_project.make())
        exec_target = (
            target
            if isinstance(target, ExecutionTarget)
            else ExecutionTarget.from_dict(target)
            if isinstance(target, dict)
            else ExecutionTarget(kind=LOCAL, folder=Path(folder))
        )
        if exec_target.kind == LOCAL and not Path(folder).is_dir():
            return {"ok": False, "error": "That folder doesn't exist anymore."}
        if exec_target.folder is None and folder:
            exec_target = ExecutionTarget(
                kind=exec_target.kind,
                folder=Path(folder),
                branch=exec_target.branch,
                remote_repo=exec_target.remote_repo,
                worktree=exec_target.worktree,
            )
        own, note = self.store.defaults().get(folder_key(folder), {}), ""
        effort = own.get("effort", _cfg_default_effort(self.cfg))
        if account not in ACCOUNTS and not model and own.get("account"):
            account, model, note = self._default_model(own)
            if note:  # the usual model may not have that effort
                effort = _cfg_default_effort(self.cfg)
        account = account if account in ACCOUNTS else self.default_account()
        mine = self.own_agents.get(model) if account == "custom" else None
        if account == "custom" and mine is None:
            return {"ok": False, "error": OWN_AGENT_GONE}
        mode = self._allowed(
            mode if mode in MODES else own.get("mode", _cfg_default_mode(self.cfg))
        )
        now = self._now()
        data = {
            "id": new_id(),
            "title": NEW_CHAT,
            "folder": str(folder),
            "target": exec_target.to_dict(),
            "agent": agent_for(account, model),
            "account": account,
            "model": model,
            "mode": mode,
            "effort": effort,
            "where": own.get("where") or where.choice(getattr(self.cfg, "run_where", "")),
            "created": now,
            "updated": now,
            "sessions": {},
            "items": [],
        }
        if mine is not None:
            data["agent_name"] = mine["name"]
        self.store.save(data)
        if exec_target.kind == LOCAL and Path(folder).is_dir():
            self.store.add_folder(Path(folder))
            pins.hide(self.layout, str(folder), False)  # a new chat in it is seen
        with self._lock:
            self._chats[data["id"]] = Chat(data, self._chat_changed)
        self.digests.soon(str(folder), wait=0)
        made = {"ok": True, "chat": self._chats[data["id"]].summary()}
        return {**made, "note": note} if note else made

    def _chat(self, chat_id: str) -> Chat | None:
        with self._lock:
            chat = self._chats.get(chat_id)
            if chat is None:
                (ahead, data), self._ahead = self._ahead, ("", None)
                if ahead != chat_id or not self.store.chat_path(chat_id).is_file():
                    data = self.store.load(chat_id)
                if data is None:
                    return None
                chat = self._chats[chat_id] = Chat(data, self._chat_changed)
            return chat

    def read_ahead(self, chat_id: str) -> None:
        """A chat that may be opened any moment: its file is read (0.2 s for a long one), outside
        the lock, so nothing waits for it. Only one is kept, and only for a moment."""
        with self._lock:
            if chat_id in self._chats or self._ahead[0] == chat_id:
                return
        data = self.store.load(chat_id)
        with self._lock:
            if data is None or chat_id in self._chats:
                return
            self._ahead = ahead = (chat_id, data)

        def forget() -> None:
            with self._lock:
                if self._ahead is ahead:
                    self._ahead = ("", None)

        timer = threading.Timer(AHEAD_SECONDS, forget)
        timer.daemon = True
        timer.start()

    def _chat_changed(self) -> None:
        """Something changed in a chat: whoever waits for it hears now."""
        with self._news:
            self._changes += 1
            self._news.notify_all()

    def _until(self, changed, seconds: float) -> None:
        """Wait until `changed()`, `seconds` at most (or Codoh closes)."""
        with self._news:
            self._news.wait_for(lambda: self._closing or changed(), max(seconds, 0.0))

    def news(self, known: int = -1, seconds: float = 0.0) -> int:
        """A number that grows with every change in any chat. With `seconds` it waits, that
        long at most, until it isn't `known` anymore."""
        if seconds > 0:
            self._until(lambda: self._changes != known, min(seconds, NEWS_WAIT))
        return self._changes

    def list_mark(self) -> str:
        """Another one when the list of chats shows something else: a chat that works, waits for
        the user, is done, or has another name."""
        keys = (
            "id",
            "title",
            "folder",
            "agent",
            "goes_on_at",
            "unread",
            "moved",
            "archived",
            "later_at",
            "muted",
            "project",
            "waiting",
        )
        with self._lock:
            live = [(i, c.status == "Waiting for you") for i, c in self._chats.items() if c.running]
        rows = [[c.get(key) for key in keys] for c in self.store.chats()]
        return repr((rows, sorted(live), [f["path"] for f in self.store.folders()]))

    def let_go(self) -> None:
        """Codoh closes: every call that waits ends."""
        self._closing = True
        self._chat_changed()

    def chat(self, chat_id: str, since: int = 0, look: bool = True, wait: float = 0.0,
             seen: str = "") -> dict:  # fmt: skip
        """The chat's items changed since revision `since` (all of them for 0). `look`: the
        page shows it (the phone reading it doesn't count as the window looking). With `wait`
        and the last answer's `mark` in `seen`, it waits until anything about the chat changes,
        that many seconds at most."""
        end = time.monotonic() + min(max(float(wait or 0), 0.0), NEWS_WAIT)
        unsaved: list[Chat] = []
        if look and chat_id not in self.shown and self._chat(chat_id) is not None:
            self.viewing = chat_id  # just opened: the page tells the rest (show())
        while True:
            chat = self._chat(chat_id)
            if chat is None:
                return {"ok": False, "error": "That chat is gone."}
            if chat.data.get("unread") and not chat.running and (not look or self.seen(chat_id)):
                chat.data.pop("unread", None)  # read, here or on the phone (or both at once)
                self._read(chat, unsaved)
                self._chat_changed()
            rev = chat.rev
            found = self._chat_now(chat, since)
            left = end - time.monotonic()
            news = found["mark"] != seen if seen else since <= 0 or found["rev"] > since
            if news or left <= 0 or self._closing:
                for one in unsaved:
                    threading.Thread(target=self._save_read, args=(one,), name="codoh-read").start()
                return found
            self._until(lambda: chat.rev != rev, min(left, NEWS_LOOK))  # noqa: B023

    def _read(self, chat: Chat, unsaved: list) -> None:
        """A chat was read: keep that. A long one's file takes a while to write (0.3 s for
        26 MB), so the list hears at once and the file is written once the chat is handed over."""
        if len(chat.items) < READ_LATER:
            self._save(chat, touch=False)
            return
        self.store.mark_read(chat.data["id"])
        unsaved.append(chat)

    def _save_read(self, chat: Chat) -> None:
        with chat.lock:
            self._save(chat, touch=False)

    def step_title(self, chat_id: str, item_id: str) -> str:
        """A step's whole title (a long command): asked for when the step is opened."""
        chat = self._chat(chat_id)
        item = chat.by_id.get(item_id) if chat is not None else None
        return str((item or {}).get("title") or "")

    def output(self, chat_id: str, item_id: str) -> str:
        """What a step of the chat gave back, whole: the page asks when the step is opened."""
        chat = self._chat(chat_id)
        item = chat.by_id.get(item_id) if chat is not None else None
        return str((item or {}).get("output") or "")

    def glance(self, chat_id: str) -> dict | None:
        """What a chat does now, without its items: its status, for how long, and what it
        waits for the user to answer."""
        chat = self._chat(chat_id)
        if chat is None:
            return None
        with chat.lock:
            return {
                "status": chat.status,
                "seconds": round(self._now() - chat.started, 1) if chat.running else 0,
                "needs": [_copied(i) for i in chat.items
                          if i.get("kind") == "approval" and i.get("state") == "waiting"],
            }  # fmt: skip

    def _chat_now(self, chat: Chat, since: int) -> dict:
        models_key = self.models_key()
        with chat.lock:
            items = [i for i in chat.items if since <= 0 or i.get("rev", 0) > since]
            found = {
                "ok": True,
                "models_key": models_key,
                "chat": chat.summary(),
                "rev": chat.rev,
                "running": chat.running,
                "context": chat.data.get("context"),
                "status": chat.status,
                "queued": [q["text"] for q in chat.queue],
                "paused": chat.paused and bool(chat.queue),
                "later": self.later.shown(chat),
                "copy": self.copies.shown(chat.data),
                "queue_items": [
                    {
                        "id": q["id"],
                        "text": q["text"],
                        "target": q.get("match") or q.get("to"),
                        "route_by": q.get("route_by", "user"),
                        "now": bool(q.get("now")),
                        "attachments": [
                            {k: a.get(k) for k in ("id", "name", "rel", "kind", "size")}
                            for a in q.get("attachments") or []
                        ],
                    }
                    for q in chat.queue
                ],
            }
            mark = zlib.crc32(json.dumps(found, default=str).encode("utf-8"))
            return {
                **found,
                "mark": format(mark, "08x"),  # changes with anything above
                "seconds": round(self._now() - chat.started, 1) if chat.running else 0,
                "count": len(chat.items),  # some can be gone (a rewind): then all are asked for
                "items": [_copied(i) for i in items],
            }

    def rename(self, chat_id: str, title: str) -> dict:
        chat = self._chat(chat_id)
        title = " ".join(str(title or "").split())[:TITLE_CHARS]
        if chat is None or not title:
            return {"ok": False}
        with chat.lock:
            chat.data["title"] = title
            chat.data["title_by"] = "user"  # the AI never renames it now
            self._save(chat)
        return {"ok": True}

    def tag_theme(self, chat_id: str, theme_id: str) -> None:
        """The chat is where the user's AI makes this theme (Settings → Themes opens it)."""
        chat = self._chat(chat_id)
        if chat is None:
            return
        with chat.lock:
            chat.data["theme"] = str(theme_id or "")
            self._save(chat)

    def theme_chat(self, theme_id: str, name: str = "") -> dict | None:
        """The latest chat of a theme: tagged with it, or (made before tags) named after it in
        the Themes folder."""
        named = f"Theme: {name}" if name else None
        for c in self.store.chats():  # the latest first
            if c.get("theme") == theme_id:
                return c
            if named and not c.get("theme") and c.get("title") == named:
                if self._is_themes_folder(Path(str(c.get("folder") or ""))):
                    return c
        return None

    # ----- names (ABDOH_EPIC_17.md, story 235) -----

    def _name_first(self, chat: Chat, text: str) -> None:
        """A new chat's first message names it at once (`quick`), then Abdoh's AI names it
        in the background: the send never waits. A vague message ("continue", "look at
        this") waits for the start of the answer first. Called with the chat's lock."""
        if chat.data.get("title") not in (None, "", NEW_CHAT):
            return
        text = replies.own_words(text)
        chat.data["title"] = chat_titles.quick(text)[:TITLE_CHARS]
        chat.data["title_by"] = "quick"
        if self.ask_ai is not None:
            self._namer(chat.data["id"], text, wait=chat_titles.vague(text))

    @staticmethod
    def _answer_start(chat: Chat) -> str:
        return next((i.get("text") or "" for i in chat.items
                     if i.get("kind") == "assistant" and i.get("text")), "")  # fmt: skip

    def _namer(self, chat_id: str, first: str, wait: bool) -> None:
        def work() -> None:
            chat = self._chat(chat_id)
            if chat is None:
                return
            answer = ""
            if wait:
                until = time.monotonic() + self.name_wait
                while time.monotonic() < until:
                    answer = self._answer_start(chat)
                    if len(answer) >= 160 or (answer and not chat.running):
                        break
                    time.sleep(self.name_poll)
            name = self._ask_name(chat_titles.prompt(first, Path(chat.data["folder"]).name, answer))
            if not name:
                return  # the quick name stays
            with chat.lock:
                if chat.data.get("title_by") == "user" or chat_id not in self._chats:
                    return
                chat.data["title"] = name
                chat.data["title_by"] = "ai"
                self._save(chat)
            log.info("Codoh: a chat is named %r", name)

        thread = threading.Thread(target=work, name="codoh-name", daemon=True)
        self._namers = [t for t in self._namers if t.is_alive()] + [thread]
        thread.start()

    def _ask_name(self, prompt: str) -> str:
        ask = self.ask_ai
        if ask is None:
            return ""
        try:
            return chat_titles.clean(ask(prompt, 20.0))[:TITLE_CHARS]
        except Exception:
            log.debug("Codoh: naming a chat failed", exc_info=True)
            return ""

    def name_with_ai(self, chat_id: str) -> dict:
        """The chat's ⋯ menu: Abdoh's AI names it from the whole chat (also over a name the
        user gave: they asked)."""
        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat isn't there."}
        if self.ask_ai is None:
            return {"ok": False, "error": "No AI is ready to name it: see Settings → AI."}
        with chat.lock:
            said = [i.get("text") or "" for i in chat.items if i.get("kind") == "user"]
            answers = [i.get("text") or "" for i in chat.items if i.get("kind") == "assistant"]
            folder = Path(chat.data["folder"]).name
        if not said:
            return {"ok": False, "error": "Say something in the chat first."}
        later = "\n".join(s for s in said[1:][-4:] if s)
        first = said[0] + (f"\n\nLater the user said:\n{later}" if later else "")
        tail = "\n…\n".join(a[:400] for a in answers[-2:] if a)
        name = self._ask_name(chat_titles.prompt(first, folder, tail))
        if not name:
            return {"ok": False, "error": "The AI didn't come up with a name."}
        with chat.lock:
            chat.data["title"] = name
            chat.data["title_by"] = "ai"
            self._save(chat)
        return {"ok": True, "title": name}

    def delete(self, chat_id: str) -> dict:
        """The chat goes to the trash; `undo`: for `undelete` ("": there was nothing in it)."""
        with self._lock:
            chat = self._chats.get(chat_id)
        if chat is not None and chat.elsewhere() and not chat.data.get("moved"):
            return {"ok": False, "error": chat.elsewhere()}
        project = next((project_of(c) for c in self.store.chats() if c["id"] == chat_id), "")
        kept = self._take_out(chat_id)
        self.digests.forget(chat_id, project)
        return {
            "ok": True,
            "undo": self._undos.keep(lambda: self._untrash(chat_id)) if kept else "",
        }

    def works(self, chat_id: str) -> bool:
        """Whether a chat's agent works now (no lock: asked while a chat's lock is held)."""
        chat = self._chats.get(chat_id)
        return chat is not None and chat.running

    def _take_out(self, chat_id: str) -> bool:
        """Stop a chat and move it to the trash. False: nothing was said in it, so it's gone."""
        from codoh.engine import attachments as codoh_attachments

        with self._lock:
            chat = self._chats.pop(chat_id, None)
        if chat is not None:
            chat.gone = True  # what still runs for it (its name, a last save) leaves it alone
            used = bool(chat.items or chat.data.get("queue") or chat.data.get("copy"))
            if chat.proc is not None:
                chat.proc.close()
            self._no_boxes(chat)
            for worker in list(chat.workers.values()):
                if worker.get("proc") is not None:
                    worker["proc"].close()
            chat.workers.clear()
        else:
            used = any(c["id"] == chat_id and c.get("last") for c in self.store.chats())
            data = {} if used else self.store.load(chat_id) or {}
            used = used or bool(data.get("items") or data.get("copy"))
        self.terminals.close(chat_id)
        self._close_ptys(chat_id)
        self.reviews.clear(chat_id)
        if not used:  # nothing was said in it: there's nothing to bring back
            codoh_attachments.cleanup_chat(self.store.root, chat_id)
            self.store.delete(chat_id)
            return False
        return self.store.trash(chat_id)  # its checkpoints stay until it goes from there

    # ----- the archive (ABDOH_EPIC_27.md) -----

    def _why_not_archived(self, row: dict) -> str:
        """Why a chat stays in the list: something of it still goes on ("": it can go)."""
        with self._lock:
            chat = self._chats.get(row["id"])
        if chat is not None and chat.running:
            waits = chat.status == "Waiting for you"
            return "It waits for you: answer it first." if waits else "It's working: stop it first."
        if chat is not None and chat.elsewhere() and not chat.data.get("moved"):
            return chat.elsewhere()
        if row.get("goes_on_at"):
            return "It goes on by itself when the limit resets."
        data = chat.data if chat is not None else self.store.load(row["id"]) or {}
        if data.get("later"):
            return "It has a message for later."
        queue = chat.queue if chat is not None else data.get("queue")
        return "It still has a message to send." if queue else ""

    def _set_archived(self, chat_id: str, on: bool) -> None:
        """Without a trace in the chat's time: it comes back where it was."""
        self._put(chat_id, {"archived": self._now() if on else None}, read=on)

    def _put(self, chat_id: str, fields: dict, read: bool = False) -> None:
        """Write `fields` into a chat without touching its time (`read`: it isn't news now)."""
        with self._lock:
            chat = self._chats.get(chat_id)
        if chat is not None:
            with chat.lock:
                chat.data.update(fields)
                if read:
                    chat.data.pop("unread", None)
                self._save(chat, touch=False)
        elif (data := self.store.load(chat_id)) is not None:  # not open: it needn't be for this
            data.update(fields)
            if read:
                data.pop("unread", None)
            self.store.save(data)

    def mute(self, chat_id: str, on: bool = True) -> dict:
        """Nothing is said about this chat any more, and the phone doesn't ring for it."""
        row = next((c for c in self.store.chats() if c["id"] == chat_id), None)
        if row is None:
            return {"ok": False, "error": "That chat is gone."}
        if bool(row.get("muted")) != bool(on):
            self._put(chat_id, {"muted": bool(on)})
            self._chat_changed()
        return {"ok": True}

    def archive(self, chat_id: str, on: bool = True) -> dict:
        """Out of the chats list, or back into it. A message to it brings it back too."""
        row = next((c for c in self.store.chats() if c["id"] == chat_id), None)
        if row is None:
            return {"ok": False, "error": "That chat is gone."}
        if on and (why := self._why_not_archived(row)):
            return {"ok": False, "error": why}
        if bool(row.get("archived")) != bool(on):
            self._set_archived(chat_id, bool(on))
            self._chat_changed()
        return {"ok": True}

    def archive_older(self, folder: str, days: int = 30, do: bool = False) -> dict:
        """A project's chats that weren't used for `days`: how many there are, and with `do`
        they go into the archive. The ones that still have something to do, or whose last
        answer waits for the user, stay."""
        before = self._now() - max(int(days or 0), 1) * 86400
        ids = [
            c["id"]
            for c in self.store.chats()
            if (c.get("updated") or 0) < before
            and not c.get("archived")
            and not c.get("waiting")
            and self._same_folder(project_of(c), folder)
            and not self._why_not_archived(c)
        ]
        if not do or not ids:
            return {"ok": True, "count": len(ids)}
        for chat_id in ids:
            self._set_archived(chat_id, True)
        self._chat_changed()
        log.info("Codoh: %d older chats went into the archive", len(ids))

        def back() -> None:
            for chat_id in ids:
                self._set_archived(chat_id, False)
            self._chat_changed()

        return {"ok": True, "count": len(ids), "undo": self._undos.keep(back)}

    def archived(self) -> dict:
        """What's in the archive, the latest first."""
        return {"ok": True, "chats": [c for c in self.store.chats() if c.get("archived")]}

    # ----- deleted chats (ABDOH_EPIC_27.md) -----

    def _untrash(self, chat_id: str) -> None:
        if not self.store.restore(chat_id):
            raise ValueError("That chat isn't there any more.")
        self._chat_changed()

    def undelete(self, undo_id: str) -> dict:
        """The Undo after deleting a chat or removing a project."""
        return self._undos.undo(undo_id)

    def trash(self) -> dict:
        """The deleted chats that can still be brought back."""
        return {"ok": True, "days": TRASH_DAYS, "chats": self.store.trashed()}

    def restore(self, chat_id: str) -> dict:
        try:
            self._untrash(chat_id)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True}

    def forget_deleted(self, chat_id: str) -> dict:
        """A deleted chat goes for good, with its checkpoints."""
        gone = next((c for c in self.store.trashed() if c["id"] == chat_id), None)
        if gone is not None:
            self._forget_checkpoints(gone["folder"], chat_id)
            self.copies.of_deleted(chat_id)
            self.store.forget(chat_id)
        return {"ok": True}

    def empty_trash(self) -> None:
        """Chats deleted TRASH_DAYS ago go for good (looked at once a day)."""
        if self._now() - self._trash_looked < 86400:
            return
        self._trash_looked = self._now()
        for gone in self.store.trashed():
            if self._now() - gone["at"] > TRASH_DAYS * 86400:
                self.forget_deleted(gone["id"])

    def attach_paths(self, chat_id: str, paths: list[str]) -> dict:
        from codoh.engine import attachments as codoh_attachments

        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        folder = Path(chat.data["folder"])
        added: list[dict] = []
        errors: list[str] = []
        for raw in paths or []:
            try:
                added.append(
                    codoh_attachments.from_local_path(self.store.root, chat_id, folder, str(raw))
                )
            except ValueError as e:
                errors.append(str(e))
        if not added and errors:
            return {"ok": False, "error": errors[0]}
        return {"ok": True, "attachments": added, "errors": errors}

    def attach_project_file(self, chat_id: str, rel_path: str) -> dict:
        from codoh.engine import attachments as codoh_attachments
        from codoh.engine import workspace

        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        folder = Path(chat.data["folder"])
        target = workspace.resolve_inside(folder, str(rel_path or ""))
        if target is None or not target.is_file():
            return {"ok": False, "error": "That file wasn't found in this project."}
        try:
            item = codoh_attachments.from_local_path(self.store.root, chat_id, folder, str(target))
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "attachment": item}

    def attachment_view(self, chat_id: str, att_id: str, offer=None) -> dict:
        """An attached file from outside the project, to look at before (or after) sending it
        (story 248): a picture, a video, a PDF or text; else its name, to open in its own app."""
        from codoh.engine import attachments as codoh_attachments

        if self._chat(chat_id) is None:
            return {"ok": False, "error": "That chat is gone."}
        found = codoh_attachments.find(self.store.root, chat_id, att_id)
        if found is None:
            return {"ok": False, "error": "That attachment isn't there any more."}
        try:
            return codoh_attachments.view(found, offer=offer)
        except OSError:
            log.debug("Codoh: couldn't read an attachment", exc_info=True)
            return {"ok": False, "error": "Couldn't read that attachment."}

    def attachment_open(self, chat_id: str, att_id: str) -> dict:
        """The attached file in its own app (Windows' choice for its type)."""
        import os

        from codoh.engine import attachments as codoh_attachments

        if self._chat(chat_id) is None:
            return {"ok": False, "error": "That chat is gone."}
        found = codoh_attachments.find(self.store.root, chat_id, att_id)
        if found is None:
            return {"ok": False, "error": "That attachment isn't there any more."}
        try:
            os.startfile(str(found))  # type: ignore[attr-defined]  # Windows only
        except (AttributeError, OSError):
            return {"ok": False, "error": "Couldn't open it in another app."}
        return {"ok": True}

    def attach_data(self, chat_id: str, name: str, data_b64: str, mime: str = "") -> dict:
        from codoh.engine import attachments as codoh_attachments

        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        try:
            item = codoh_attachments.save_base64(
                self.store.root, chat_id, str(name or ""), str(data_b64 or ""), str(mime or "")
            )
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "attachment": item}

    def queue_remove(self, chat_id: str, item_id: str) -> dict:
        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        with chat.lock:
            before = len(chat.queue)
            chat.queue = [q for q in chat.queue if q["id"] != item_id]
            if len(chat.queue) != before:
                self._queue_changed(chat)
        return {"ok": True}

    def queue_clear(self, chat_id: str) -> dict:
        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        with chat.lock:
            chat.paused = False
            if chat.queue:
                chat.queue.clear()
                self._queue_changed(chat)
        return {"ok": True}

    def _queue_changed(self, chat: Chat) -> None:
        """The queue is another one now: the page shows it, and it's kept with the chat."""
        chat.bump()
        self._save(chat, touch=False)

    def _save(self, chat: Chat, touch: bool = True) -> None:
        """`touch`: the chat was used now (it goes to the top of the list)."""
        if chat.gone:
            return
        if touch:
            chat.data["updated"] = self._now()
        chat.data["queue"] = chat.queue
        try:
            self.store.save(chat.data)
        except OSError:
            log.exception("Codoh: couldn't save the chat")

    # ----- sending -----

    def _start_via_runner(
        self,
        *,
        agent: str,
        account: str,
        model: str,
        target: ExecutionTarget,
        mode: str,
        effort: str,
        session_id: str,
        on_event,
        secrets: list[str] | None = None,
    ):
        """Start an agent session through `self.runner` for `target`, preserving friendly local
        setup hints before launching."""
        if not self.runner.supports(agent, target):
            raise RuntimeError(
                f"Runner '{self.runner.kind}' does not support agent '{agent}' "
                f"on target '{target.kind}'."
            )
        if target.kind == LOCAL:
            if account == "openrouter":
                from abdoh_core.ai.agents import opencode

                if not self.cfg.openrouter_api_key:
                    raise RuntimeError(opencode.NO_KEY)
                if agent == "opencode" and self.opencode.exe() is None:
                    status = self.opencode.setup()
                    why = OPENCODE_WHY.get(
                        status["state"], status.get("error") or OPENCODE_WHY["missing"]
                    )
                    raise RuntimeError(why.format(percent=round(100 * status.get("progress", 0))))
            elif agent == "custom":
                if why := self.own_agents.why_not(model):
                    raise RuntimeError(why)
            elif agent == "claude":
                if not self.claude_exe():
                    raise RuntimeError(NO_CLAUDE)
            else:
                acct = AGENTS.get(agent, {}).get("account", account or "chatgpt")
                setup, why = {
                    "gemini": (self.agy, GEMINI_WHY),
                }.get(acct, (self.codex, CODEX_WHY))
                ready = self.accounts()[acct]
                if not ready["ready"] or setup.exe() is None:
                    raise RuntimeError(ready["why"] or why["missing"])
        proc = self.runner.start(
            agent=agent,
            account=account,
            model=model,
            target=target,
            mode=self._allowed(mode),
            effort=effort,
            session_id=session_id,
            extra_env=self.secrets.env(secrets) if secrets else None,
            on_event=on_event,
        )
        if hasattr(proc, "unsigned"):  # the commits it makes itself
            proc.unsigned = policy.conventions(self.cfg.app_dir)["strip_co_author"]
        if target.kind == LOCAL and hasattr(proc, "extra_dirs") and self.store.handoff_dir.is_dir():
            proc.extra_dirs = [str(self.store.handoff_dir)]
        return proc

    # ----- in the cloud (codoh/engine/cloud.py) -----

    def _cloud_exe(self, agent: str) -> Path | None:
        find = {
            "claude": self.claude_exe,
            "codex": self.codex.exe,
            "antigravity": self.agy.exe,
        }.get(agent)
        exe = find() if find is not None else None
        return Path(exe) if exe else None

    def cloud_why_not(self, agent: str, account: str, folder: str | Path | None = None) -> str:
        """Why this agent can't run in the cloud (with this folder), or "" when it can."""
        if why := policy.cloud_why_not(policy.load_policy(self.cfg.app_dir)):
            return why
        if account == "openrouter":
            return "The cloud needs the agent's own plan, not an OpenRouter key."
        ready = self.accounts().get(account) or {}
        if agent in cloud.AGENTS and not ready.get("ready"):
            return str(ready.get("why") or f"{cloud.NAMES[agent]} isn't ready.")
        return cloud.why_not(agent, self._cloud_exe(agent), Path(folder) if folder else None)

    def _cloud_cant(self, data: dict) -> str:
        """Why this chat can't go to the cloud ("": it can)."""
        if data.get("copy"):
            return NOT_AWAY
        if self.no_project.only_here(data["folder"]):
            return no_project.ONLY_HERE
        return self.cloud_why_not(data["agent"], data["account"], data["folder"])

    def cloud_agents(self) -> list[dict]:
        """Each agent's cloud, for the settings: {agent, name, ready, why, setup}. Ready: a task
        has started there before, or the agent itself says it's set up (Antigravity). Whether
        GitHub is connected can't be seen from here, so without either it's not known."""
        accounts = {a: info["account"] for a, info in AGENTS.items()}
        worked = self.store.cloud_worked()
        found = []
        for a in cloud.AGENTS:
            why = self.cloud_why_not(a, accounts[a])
            set_up = a in worked or (a == "antigravity" and bool(cloud.first_questions_done()))
            ready = not why and set_up
            found.append(
                {
                    "agent": a,
                    "name": cloud.NAMES[a],
                    "ready": ready,
                    "why": why,
                    "setup": cloud.READY_LINES[a] if ready else cloud.SETUP[a][1],
                }
            )
        return found

    def cloud_setup(self, agent: str, chat_id: str = "") -> dict:
        """What gets an agent's cloud ready: its own window when it has questions to ask there
        ({ok}), else the page to open ({ok, url})."""
        if agent not in cloud.AGENTS:
            return {"ok": False, "error": cloud.why_not(agent, None)}
        exe = self._cloud_exe(agent)
        if exe is not None and (agent == "antigravity" or cloud.new_to_terminal(agent)):
            chat = self._chat(chat_id) if chat_id else None
            folder = Path(chat.data["folder"]) if chat is not None else Path.home()
            try:
                cloud.open_terminal(exe, folder if folder.is_dir() else Path.home())
            except OSError as e:
                return {"ok": False, "error": f"Couldn't open {cloud.NAMES[agent]}: {e}"}
            return {"ok": True}
        return {"ok": True, "url": cloud.SETUP[agent][0]}

    def where_info(self, chat_id: str) -> dict:
        """For the "Where it runs" menu: {where, why_not, agent, setup}."""
        chat = self._chat(chat_id)
        if chat is None:
            return {"where": where.DEFAULT, "why_not": "That chat is gone.", "setup": ""}
        data = chat.data
        return {
            "where": where.choice(data.get("where")),
            "why_not": self._cloud_cant(data),
            "copy_why_not": self.copies.why_not(data),
            "agent": data["agent"],
            "setup": cloud.SETUP.get(data["agent"], ("", ""))[1],
        }

    def where_preview(self, folder: str, account: str = "", model: str = "") -> dict:
        """Cloud & own-copy eligibility for a project folder before a chat is created."""
        own = self.store.defaults().get(folder_key(folder), {})
        acct = account if account in ACCOUNTS else ""
        mdl = str(model or "")
        if not acct and not mdl and own.get("account"):
            acct, mdl, _ = self._default_model(own)
        acct = acct if acct in ACCOUNTS else self.default_account()
        agent = agent_for(acct, mdl)
        fake = {"folder": str(folder), "agent": agent, "account": acct, "model": mdl}
        return {
            "where": own.get("where") or where.choice(getattr(self.cfg, "run_where", "")),
            "why_not": self._cloud_cant(fake),
            "copy_why_not": self.copies.why_not(fake),
            "agent": agent,
            "setup": cloud.SETUP.get(agent, ("", ""))[1],
        }

    def where_hint(self, chat_id: str, text: str) -> dict:
        """Would this request suit the cloud? {reason} for a chat set to run here, else {}."""
        chat = self._chat(chat_id)
        if chat is None or chat.running or where.choice(chat.data.get("where")) != "local":
            return {}
        data = chat.data
        if self._cloud_cant(data):
            return {}
        kind, why = where.judge(text, self.ask_ai)
        if kind != where.CLOUD:
            return {}
        return {"where": where.CLOUD, "reason": why}

    def _judge_where(self, chat: Chat, text: str) -> None:
        """Auto: judged before the chat's lock is taken (the orchestrator may take a moment)."""
        if chat.running or where.choice(chat.data.get("where")) != "auto":
            return
        if getattr(chat, "judged", ("",))[0] == text:
            return  # looked at already, with your other computers (codoh/spread.py)
        if not cloud.going(chat.data.get("cloud"), chat.data["agent"]) and not self._cloud_cant(
            chat.data
        ):
            chat.judged = (text, *where.judge(text, self.ask_ai))

    # ----- a new chat that begins on another computer (codoh/spread.py) -----

    def load(self) -> dict:
        """How busy this computer is, and whose agents are ready here."""
        with self._lock:
            working = sum(c.running for c in self._chats.values())
        ready = [g["account"] for g in self._ready_groups()]
        return {"ok": True, "working": working, "cores": os.cpu_count() or 0,
                "battery": on_battery(), "ready": ready}  # fmt: skip

    def placed(self, chat_id: str, text: str, place: str, why: str, note: str = "") -> None:
        """Where this chat's first message runs: decided before it's sent."""
        chat = self._chat(chat_id)
        if chat is None:
            return
        with chat.lock:
            chat.judged = (whole(str(text or "")).strip(), place, why)
            if note:
                chat.add("note", text=note)

    def hand_over(self, chat_id: str, text: str, note: str, how: dict) -> dict:
        """A chat's first message waits, to go along to another computer and be sent there."""
        from codoh.engine import attachments as codoh_attachments

        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        text = whole(str(text or "")).strip()
        files = codoh_attachments.normalize(codoh_attachments.located(
            self.store.root, chat_id, chat.data["folder"], how.get("attachments")))  # fmt: skip
        match = self._model_entry(str(how["target"])) if how.get("target") else None
        with chat.lock:
            if gone := chat.elsewhere():
                return {"ok": False, "error": gone}
            chat.data["where"] = "local"  # there, and nobody looks for a place again
            chat.add("note", text=note)
            self._enqueue(chat, text, text, False, bool(how.get("by_phone")), match, files)
            self._save(chat)
        return {"ok": True}

    def handed_back(self, chat_id: str, note: str) -> None:
        """It didn't get there: what waits is sent here."""
        chat = self._chat(chat_id)
        if chat is None:
            return
        with chat.lock:
            chat.add("note", text=note)
        self.queue_resume(chat_id)
        self._put(chat_id, {"where": "auto"})

    def _place(self, chat: Chat, text: str) -> tuple[str, str]:
        """(local or cloud, what to tell the chat) for the message that goes now."""
        data = chat.data
        wanted = where.choice(data.get("where"))
        if wanted == "local" or goals.going(data.get("goal")):
            return where.LOCAL, ""
        why = ""
        if wanted == "auto" and not cloud.going(data.get("cloud"), data["agent"]):
            judged, kind, why = getattr(chat, "judged", ("", "", ""))
            if judged != text:
                kind, why = where.judge(text)
            if kind != where.CLOUD:
                return where.LOCAL, ""
        cant = self._cloud_cant(data)
        if cant:
            return where.LOCAL, f"This runs on your computer. {cant}" if wanted == "cloud" else ""
        return where.CLOUD, why

    def _go_to(self, chat: Chat, place: str) -> None:
        """The chat goes on in the cloud, or here again (the lock is held). The agent there
        hasn't this chat's session, so it gets a summary, like after a change of agent."""
        data = chat.data
        before = data.get("place", where.LOCAL)
        fresh = place == where.CLOUD and not cloud.going(data.get("cloud"), data["agent"])
        if place == before and not fresh:
            return
        users = [n for n, i in enumerate(chat.items) if i.get("kind") == "user"]
        past = chat.items[: users[-1]] if users else []
        session = data["sessions"].get(chat.key, {}).get("session")
        if place == where.LOCAL and session and "handoff" not in data:
            since = past[int(data.get("place_at", 0)) :]
            if any(i.get("kind") == "user" for i in since):
                data["handoff"] = summary(since, "the cloud", rejoin=True)
        elif "handoff" not in data and any(i.get("kind") == "assistant" for i in past):
            brought = (data.get("cloud") or {}).get("state") == cloud.BROUGHT
            template = DONE_BEFORE if fresh and brought else ""
            data["handoff"] = summary(
                past, who(chat.by), chars=CLOUD_SUMMARY_CHARS, template=template
            )
        if place != before:
            data["place"], data["place_at"] = place, len(past)

    def _cloud_agent(self, chat: Chat):
        from abdoh_core.ai.agents.agy_setup import plan_env

        data = chat.data
        agent = data["agent"]
        exe = self._cloud_exe(agent)
        if exe is None:
            raise RuntimeError(f"{cloud.NAMES[agent]} isn't installed.")
        env = child_env()
        if agent == "codex":
            env = {k: v for k, v in env.items() if k not in ("OPENAI_API_KEY", "OPENAI_BASE_URL")}
        elif agent == "antigravity":
            env = plan_env()
        return self._make_cloud(
            agent,
            exe,
            Path(data["folder"]),
            lambda event: self._on_event(chat, event),
            chat_id=data["id"],
            task=data.get("cloud"),
            model=data.get("model", ""),
            effort=data.get("effort", ""),
            mode=self._allowed(data.get("mode", "")),
            env=env,
        )

    def _cloud_changed(self, chat: Chat, fields: dict) -> None:
        """A cloud task said what changed: kept with the chat and shown in its card."""
        data = chat.data
        new = fields.pop("new", False)
        if new or not data.get("cloud"):
            data["cloud"] = {}
        task = data["cloud"]
        news = next((str(fields[k]) for k in ("needs", "quiet")
                     if fields.get(k) and fields[k] != task.get(k)), "")  # fmt: skip
        if fields.get("needs"):
            chat.status = "Waiting for you"
        elif "needs" in fields and task.get("needs"):
            chat.status = "Working"
        task.update(fields)
        data["cloud_running"] = task.get("state") == cloud.RUNNING
        if fields.get("id") and task.get("agent"):  # it has started there: its cloud works
            self.store.note_cloud_worked(task["agent"])
        card = chat.by_id.get(task.get("card", ""))
        if card is None:
            card = chat.add("cloud")
            task["card"] = card["id"]
            chat.writing = None  # what it says comes under the card
        card.update({k: task.get(k) for k in CLOUD_CARD})
        chat.bump(card)
        self._save(chat)
        if news and self._speaks_up(chat):  # it waits there, or nothing came for long
            self._tell(f"Codoh: {news}", chat=chat)

    def cloud_do(self, chat_id: str, action: str) -> dict:
        """A cloud card's button: bring_back (its changes into the folder) or done (you read its
        answer there; the wait ends)."""
        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        with chat.lock:
            task = dict(chat.data.get("cloud") or {})
            proc, running = chat.proc, chat.running
        if not task.get("branch"):
            return {"ok": False, "error": "There is no cloud task in this chat."}
        if action == "done":
            if running and getattr(proc, "place", "") == where.CLOUD:
                proc.mark_done()
            return {"ok": True}
        if action != "bring_back":
            return {"ok": False, "error": "That can't be done with a cloud task."}
        if running:
            return {"ok": False, "error": "It's still working. Wait until it's done, or stop it."}
        with self._lock:
            if chat_id in self._bringing:  # pressed twice
                return {"ok": False, "error": "Its changes are being put in your folder already."}
            self._bringing.add(chat_id)
        try:
            return self._bring_back(chat, task)
        except cloud.CloudError as e:
            return {"ok": False, "error": str(e)}
        finally:
            with self._lock:
                self._bringing.discard(chat_id)

    def _bring_back(self, chat: Chat, task: dict) -> dict:
        got = cloud.bring_back(task)
        with chat.lock:
            self._cloud_changed(chat, {"brought": got["brought"], "state": cloud.BROUGHT})
            if getattr(chat.proc, "place", "") == where.CLOUD:
                chat.proc.close()  # that task is over: the next message starts a new one
                chat.proc = None
            stat = got["stat"] or "nothing differs"
            chat.add("note", text=f"The cloud's changes are in your folder now: {stat}.")
            self._save(chat)
        return {"ok": True, "stat": got["stat"]}

    def resume_cloud(self) -> None:
        """Cloud tasks that went on while Codoh was closed: wait for their work again."""
        for entry in self.store.chats():
            if not entry.get("cloud_running"):
                continue
            chat = self._chat(entry["id"])
            if chat is None:
                continue
            with chat.lock:
                task = chat.data.get("cloud") or {}
                if chat.running or chat.proc is not None or task.get("state") != cloud.RUNNING:
                    continue
                if not task.get("id"):
                    self._cloud_changed(chat, {"state": cloud.FAILED})
                    continue
                try:
                    chat.proc = self._cloud_agent(chat)
                except RuntimeError as e:
                    log.info("Codoh: a cloud task can't be picked up: %s", e)
                    continue
                chat.running, chat.status = True, "Waiting for the cloud"
                chat.started = task.get("started") or self._now()
                chat.bump()
                chat.proc.watch()

    def _agent(self, chat: Chat, place: str = where.LOCAL):
        """The chat's agent, started for its account (RuntimeError when that isn't there),
        with its own session in the chat, here or in the cloud."""
        data = chat.data
        kind = data["agent"]
        if (
            chat.proc is not None
            and getattr(chat.proc, "agent", "") == kind
            and getattr(chat.proc, "place", where.LOCAL) == place
            and (place == where.LOCAL or chat.proc.alive())
        ):
            return chat.proc
        if chat.proc is not None:
            chat.proc.close()
        if place == where.CLOUD:
            chat.proc = self._cloud_agent(chat)
            return chat.proc
        on_event = lambda event: self._on_event(chat, event)  # noqa: E731
        target = chat.execution_target()
        if data["account"] == "openrouter":
            chat.proc = self._openrouter_agent(chat, kind, target, on_event)
        else:
            chat.proc = self._start_via_runner(
                agent=kind,
                account=data["account"],
                model=data.get("model", ""),
                target=target,
                mode=data.get("mode", DEFAULT_MODE),
                effort=data.get("effort", ""),
                session_id=data["sessions"].get(chat.key, {}).get("session", ""),
                on_event=on_event,
                secrets=data.get("secrets"),
            )
        return chat.proc

    def _openrouter_agent(self, chat: Chat, kind: str, target: ExecutionTarget | Path, on_event):
        """An OpenRouter model's agent, with the key in its own environment only."""
        from abdoh_core.ai.agents import opencode

        data, key = chat.data, self.cfg.openrouter_api_key
        if not key:
            raise RuntimeError(opencode.NO_KEY)
        exec_target = (
            target
            if isinstance(target, ExecutionTarget)
            else ExecutionTarget(kind=LOCAL, folder=Path(target))
        )
        chosen = kind
        if exec_target.kind == LOCAL:
            if chosen == "claude" and not self.claude_exe():
                chosen = "opencode"
            elif chosen == "codex" and self.codex.exe() is None:
                chosen = "opencode"
            if chosen != kind:  # its agent isn't there: OpenCode runs it
                data["agent"] = chosen
        session = data["sessions"].get(chat.key, {}).get("session", "")
        return self._start_via_runner(
            agent=chosen,
            account="openrouter",
            model=data.get("model", ""),
            target=exec_target,
            mode=data.get("mode", DEFAULT_MODE),
            effort=data.get("effort", ""),
            session_id=session,
            on_event=on_event,
            secrets=data.get("secrets"),
        )

    def _credit_first(self, chat: Chat) -> str:
        """OpenRouter costs money: "" when the credit is fine (or not known), else why not.
        The credit last read is used (no waiting); a fresh one is read in the background."""
        from abdoh_core.ai import openrouter_api as openrouter

        key = self.cfg.openrouter_api_key
        if chat.data["account"] != "openrouter" or not key:
            return ""
        left = openrouter.known_credit(key)
        chat.credit_before = left
        if left is None:

            def read_credit() -> None:
                try:
                    openrouter.credit_left(key)
                except Exception:
                    log.debug("Codoh: couldn't check OpenRouter credit", exc_info=True)

            threading.Thread(target=read_credit, daemon=True).start()
            return ""
        if left <= 0:
            return NO_CREDIT
        if left < LOW_CREDIT_USD:
            chat.add("note", text=LOW_CREDIT.format(left=left))
        return ""

    def _cost_after(self, chat: Chat) -> None:
        """What the step cost, from the credit before and after (when OpenRouter tells it)."""
        from abdoh_core.ai import openrouter_api as openrouter

        before, key = getattr(chat, "credit_before", None), self.cfg.openrouter_api_key
        if chat.data["account"] != "openrouter" or not key:
            return

        def run() -> None:
            try:
                left = openrouter.credit_left(key, fresh=True)
            except Exception:
                return
            if before is None or left is None or before - left < 0.005:
                return
            with chat.lock:
                chat.add("note", text=COST.format(cost=before - left, left=left))
                self._save(chat)

        threading.Thread(target=run, name="codoh-cost", daemon=True).start()

    def _spawn_worker_agent(
        self,
        chat: Chat,
        model: dict,
        mode: str,
        on_event,
        effort: str | None = None,
        target: ExecutionTarget | dict | None = None,
    ):
        """Create an independent agent process for one parallel worker (no shared session)."""
        exec_target = chat.execution_target(target)
        account = model["account"]
        kind = model.get("agent") or agent_for(account, model.get("model", ""))
        if account == "openrouter" and exec_target.kind == LOCAL:
            if kind == "claude" and not self.claude_exe():
                kind = "opencode"
            elif kind == "codex" and self.codex.exe() is None:
                kind = "opencode"
        return self._start_via_runner(
            agent=kind,
            account=account,
            model=model.get("model", ""),
            target=exec_target,
            mode=mode,
            effort=chat.data.get("effort", "") if effort is None else effort,
            session_id="",
            on_event=on_event,
            secrets=chat.data.get("secrets"),
        )

    @_stays
    def send(
        self,
        chat_id: str,
        text: str,
        by_voice: bool = False,
        by_phone: bool = False,
        attachments: list[dict] | None = None,
        target: str = "",
        route: str = "",
        plan: bool = True,
        once: bool = False,
        by_itself: bool = False,
        goal_turn: int = 0,
    ) -> dict:
        """A message for the chat: typed on the page, or told to Abdoh (`by_voice`: Abdoh then
        says when the chat needs the user and when it's done), or from the phone (`by_phone`:
        the phone is told instead). `attachments`: attached files/images; `target`: optional
        `account:model` for model-targeted queueing while the chat is busy. `route`: where a
        message written while it works goes (codoh/triage.py; "" or "auto": Codoh picks). `once`:
        what `auto_once` allows is for this one. `by_itself`: Codoh sends it, not the user now
        (`goal_turn`: for a goal, as which reply)."""
        from codoh.engine import attachments as codoh_attachments

        text = whole(str(text or "")).strip()
        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "Nothing to send."}
        attached = codoh_attachments.normalize(
            codoh_attachments.located(self.store.root, chat_id, chat.data["folder"], attachments)
        )
        if not text and not attached:
            return {"ok": False, "error": "Nothing to send."}
        if not by_itself:
            self.quiet.wrote(chat_id)
        if not text and attached:
            text = "Please inspect the attached file(s)."
        try:
            self.secrets.resolve(text)  # one that isn't there: said before anything is sent
        except RuntimeError as e:
            return {"ok": False, "error": str(e)}
        goal = None if goal_turn else goals.parse(text)
        if goal is not None:
            if goal["objective"].lower() == "stop":
                return self.goal_stop(chat_id)
            if refused := self._goal_cant(chat, goal, by_voice, by_phone):
                return {"ok": False, "error": refused}
        route = route if route in triage.ROUTES else ""
        if (mode := self._allowed(chat.data.get("mode", ""))) != chat.data.get("mode", ""):
            self.configure(chat_id, {"mode": mode})  # a rule came after it was picked
        if chat.data.get("mode_back") and not once:
            self._mode_back(chat)
        if chat.running and not route and not attached and triage.rules(text) == "stop":
            return self.stop(chat_id)  # the word alone: there's nothing to tell the agent
        decided = ""  # Auto, decided before the lock (the voice waits for where it went)
        if chat.running and not route and not chat.section:
            decided = triage.rules(text) or ""
            if not decided and by_voice:
                with chat.lock:
                    context = self._triage_context(chat)
                decided = triage.decide(text, self.ask_ai, *context)[0]
        # Run AI orchestration planner OUTSIDE chat.lock so UI polling stays responsive
        ai_decision: tuple[str, list[dict] | None] | None = None if plan else ("single", None)
        planner = self.plan_with_ai if plan else None
        if planner is None and self.ask_ai is not None and plan:
            ask = self.ask_ai

            def planner(prompt: str) -> str:
                return ask(prompt, 18.0)

        if planner is not None and not chat.running and goal is None and not goal_turn:
            with chat.lock:
                groups = self._ready_groups()
                groups.sort(key=lambda g: g["account"] != chat.data["account"])
                own = self._model_entry(f"{chat.data['account']}:{chat.data.get('model') or ''}")
                should_plan = runs.needs_planner(text, groups)
            if should_plan:
                try:
                    raw_plan = planner(runs.planner_prompt(text, groups, own))
                    mode, parsed_steps = runs.parse_planner_json(raw_plan, groups, own)
                    if mode in ("single", "steps"):
                        ai_decision = (mode, parsed_steps)
                except Exception:
                    log.debug("Codoh AI planner fell back to local parser", exc_info=True)
        if goal is None and not goal_turn:
            self._judge_where(chat, text)
        with chat.lock:
            if gone := chat.elsewhere():  # it began to move while we thought about it
                return {"ok": False, "error": gone}
            if chat.data.get("copy"):
                waits = self.copies.waits(chat.data)
                if waits == "failed":
                    return {"ok": False, "error": FIRST}
                if waits:  # its own copy is being made: it goes as soon as that's there
                    entry = self._model_entry(str(target)) if target else None
                    self._enqueue(chat, text, text, by_voice, by_phone, entry, attached)
                    self._name_first(chat, text)
                    return {"ok": True, "queued": True, "chat": chat.summary()}
                self.copies.mend(chat)
            if not chat.running:
                self._set_aside(chat)  # steps that wait (a plan, a failed step) are let go
                planned = (
                    None
                    if goal is not None or goal_turn
                    else self._plan(
                        chat,
                        text,
                        by_voice,
                        by_phone,
                        attachments=attached,
                        ai_decision=ai_decision,
                    )
                )
                if planned is not None:
                    return planned
            match, rest, refused = self._mention(chat, text)
            if refused is not None:
                return refused
            if match is None and target:
                match = self._model_entry(str(target))
            if chat.running:  # it goes where the route says (story 240)
                if match is not None and not rest and not attached:
                    return {"ok": False, "error": BUSY}
                pick = route or decided
                if (chat.section or chat.workers) and route not in ("side", "noted", "stop"):
                    pick = "after"  # a step gets it when its reply ends
                if match is not None or pick == "after":
                    # it goes next, when this reply ends (and then it's its own)
                    self._enqueue(chat, text, rest, by_voice, by_phone, match, attached,
                                  route_by="user" if route else "auto")  # fmt: skip
                    log.info("Codoh: a message queued in %s", Path(chat.data["folder"]).name)
                    return {"ok": True, "queued": True}
                return self._while_working(chat, text, attached, by_voice, by_phone, pick,
                                           "user" if route else "auto")  # fmt: skip
            chat.voice, chat.phone = by_voice, by_phone
            if self.no_project.holds(chat.data["folder"]):
                self.no_project.make()  # tidied away meanwhile: it's only where files go
            if not Path(chat.data["folder"]).is_dir():
                return {"ok": False, "error": FOLDER_GONE}
            chat.data.pop("archived", None)
            said = text
            if match is not None:  # "@sonnet add the tests": that model does it
                self._use(chat, match)
                if not rest and not attached:  # only "@opus": the chat goes on with it
                    self._save(chat)
                    return {"ok": True, "chat": chat.summary()}
            text = rest
            account = chat.data["account"]
            next_acc = self._next_account(account) if self._resting(account) else None
            if next_acc is not None:
                self._move(chat, next_acc, "", note=self._moved_text(account, next_acc))
            user_fields = {"text": said}
            if goal is not None:
                chat.data["goal"] = goals.new(**goal)
                text = goal["objective"] + goals.teach(chat.data["goal"])
            elif goal_turn:
                user_fields["goal_turn"] = goal_turn
            if attached:
                user_fields["attachments"] = [
                    {k: a.get(k) for k in ("id", "name", "rel", "kind", "size")} for a in attached
                ]
            pointed = codoh_mentions.find(chat.data["folder"], said)
            if pointed:
                user_fields["mentions"] = codoh_mentions.for_item(pointed, said)
            chat.add("user", **user_fields)
            self._name_first(chat, goal["objective"] if goal is not None else text)
            self._save(chat)
            log.info(
                "Codoh: a request in %s with %s",
                Path(chat.data["folder"]).name,
                chat.data.get("model") or chat.data["agent"],
            )
            ran = self._run(chat, text, attachments=attached)
            if goal is not None and not ran.get("ok"):
                self._goal_ends(chat, "failed")
            return ran

    # ----- talking to it while it works (story 240) -----

    def _background(self, work) -> None:
        """Work that mustn't hold the chat's lock (an agent call, an AI call); tests run it
        at once."""
        threading.Thread(target=work, name="codoh-route", daemon=True).start()

    def _enqueue(self, chat: Chat, text: str, raw: str, by_voice: bool, by_phone: bool,
                 match: dict | None, attached: list[dict] | None, route_by: str = "user",
                 item_id: str = "") -> dict:  # fmt: skip
        entry = {"id": new_id(), "text": text, "raw": raw, "by_voice": by_voice,
                 "by_phone": by_phone, "match": match, "attachments": list(attached or []),
                 "route_by": route_by}  # fmt: skip
        if item_id:
            entry["item"] = item_id  # its message in the chat (hidden while it waits)
        if not chat.queue:
            chat.paused = False  # a Stop before paused the ones that waited then
        chat.queue.append(entry)
        self._queue_changed(chat)
        return entry

    def _mark(self, chat: Chat, item: dict, state: str, **fields) -> None:
        item["state"] = state
        item["reaction"] = REACTIONS.get(state, "")
        item.update(fields)
        chat.bump(item)

    @staticmethod
    def _triage_context(chat: Chat) -> tuple[str, str, str]:
        """(the task that runs, what it does now, its last lines), for Auto."""
        task = next((i.get("text", "") for i in reversed(chat.items)
                     if i.get("kind") == "user" and not i.get("route")), "")  # fmt: skip
        last = next((i.get("text", "") for i in reversed(chat.items)
                     if i.get("kind") == "assistant"), "")  # fmt: skip
        return task, chat.status, last

    def _user_item(self, chat: Chat, text: str, attached: list[dict] | None, **fields) -> dict:
        user_fields = {"text": text, **fields}
        if attached:
            user_fields["attachments"] = [
                {k: a.get(k) for k in ("id", "name", "rel", "kind", "size")} for a in attached
            ]
        pointed = codoh_mentions.find(chat.data["folder"], text)
        if pointed:
            user_fields["mentions"] = codoh_mentions.for_item(pointed, text)
        return chat.add("user", **user_fields)

    def _files_of(self, chat: Chat, item: dict) -> list[dict]:
        """A message's files again, from what the chat keeps of them."""
        from codoh.engine import attachments as codoh_attachments

        kept = item.get("attachments")
        root, data = self.store.root, chat.data
        return codoh_attachments.normalize(
            codoh_attachments.located(root, data["id"], data["folder"], kept)
        )

    def _while_working(self, chat: Chat, text: str, attached: list[dict], by_voice: bool,
                       by_phone: bool, pick: str, by: str) -> dict:  # fmt: skip
        """A message written while the reply runs (the chat's lock is held): it takes its
        route, or Auto decides it (the message shows "Deciding" until then)."""
        if attached and pick != "stop":
            pick = "after"  # files go with a turn of their own
        if pick == "after" or (not pick and self.ask_ai is None):
            self._enqueue(chat, text, text, by_voice, by_phone, None, attached, route_by=by)
            return {"ok": True, "queued": True}
        item = self._user_item(chat, text, attached, route=pick or "auto", route_by=by)
        if by_phone:
            item["by_phone"] = True
        if not pick:
            self._mark(chat, item, "deciding")
            context = self._triage_context(chat)
            self._background(lambda: self._decide(chat, item["id"], context))
            return {"ok": True, "route": "auto", "item": item["id"]}
        todo = self._route(chat, item, pick, by)
        if todo is not None:
            self._background(todo)
        return {"ok": True, "route": pick, "item": item["id"], "queued": pick == "stop"}

    def _decide(self, chat: Chat, item_id: str, context: tuple[str, str, str]) -> None:
        with chat.lock:
            item = chat.by_id.get(item_id)
            text = (item or {}).get("text", "")
        route, why = triage.decide(text, self.ask_ai, *context)
        with chat.lock:
            item = chat.by_id.get(item_id)
            if item is None or item.get("state") != "deciding":
                return  # the user moved it meanwhile
            item["why"] = why
            todo = self._route(chat, item, route, "auto")
        if todo is not None:
            todo()

    def _route(self, chat: Chat, item: dict, route: str, by: str):
        """Send a message where `route` says (the lock is held). Returns the work to do
        without the lock, or None."""
        in_cloud = getattr(chat.proc, "place", "") == where.CLOUD
        if route == "steer" and (in_cloud or chat.section or chat.workers):
            route = "after"  # a cloud task or a step can't be added to while it works
        item["route"], item["route_by"] = route, by
        text = item.get("text", "")
        item_id = item["id"]
        if route == "noted":
            self._mark(chat, item, "noted")
            return None
        if route == "side":
            self._mark(chat, item, "answering")
            card = chat.add("side", parent=item_id, text="", state="thinking", by={})
            return lambda: self._side_answer(chat, item_id, card["id"])
        if not chat.running:  # the reply ended meanwhile: it's an ordinary message now
            self._mark(chat, item, "sent")
            return lambda: self._start_with(chat, item_id)
        if route in ("after", "stop"):
            self._mark(chat, item, "queued")
            entry = self._enqueue(chat, text, text, bool(item.get("by_voice")),
                                  bool(item.get("by_phone")), None, item.get("attachments"),
                                  route_by=by, item_id=item_id)  # fmt: skip
            if route == "stop":
                chat.queue.remove(entry)
                entry["now"] = True
                chat.queue.insert(0, entry)
                chat_id = chat.data["id"]
                return lambda: self._stop_for_next(chat_id)
            return None
        card = self._waiting_card(chat)
        if card is not None:  # it joins the approval: Allow / Deny + send note
            card.setdefault("notes", []).append(item_id)
            self._mark(chat, item, "on_card", card=card["id"])
            chat.bump(card)
            return None
        self._mark(chat, item, "pending")
        return lambda: self._steer_now(chat, item_id)

    @staticmethod
    def _waiting_card(chat: Chat) -> dict | None:
        return next((i for i in reversed(chat.items) if i.get("kind") == "approval"
                     and i.get("state") == "waiting" and not i.get("section")), None)  # fmt: skip

    def _start_with(self, chat: Chat, item_id: str) -> None:
        """A message that missed the reply it was for: it starts the next one."""
        with chat.lock:
            item = chat.by_id.get(item_id)
            if item is None:
                return
            if chat.running:  # another reply started meanwhile: after it
                self._mark(chat, item, "queued")
                self._enqueue(chat, item["text"], item["text"], False,
                              bool(item.get("by_phone")), None, item.get("attachments"),
                              item_id=item_id)  # fmt: skip
                return
            self._run(chat, item.get("text", ""), attachments=self._files_of(chat, item))

    def _steer_now(self, chat: Chat, item_id: str) -> None:
        """Add a message to the running task: natively when the agent can (Codex's
        turn/steer), else softly at the next safe point."""
        with chat.lock:
            item = chat.by_id.get(item_id)
            proc = chat.proc
            if item is None or item.get("state") != "pending":
                return
        took = False
        steer = getattr(proc, "steer", None) if proc is not None else None
        if steer is not None and chat.running:
            try:
                took = bool(steer(item.get("text", "")))
            except Exception:
                log.debug("Codoh: the agent's steer failed", exc_info=True)
        with chat.lock:
            if item.get("state") != "pending":
                return
            if not chat.running:  # the reply ended meanwhile
                self._mark(chat, item, "sent")
                self._run(chat, item.get("text", ""))
                return
            if took:
                self._mark(chat, item, "delivered")
                chat.turn_steers.append(item_id)
                return
            if item_id not in chat.steers:
                chat.steers.append(item_id)
            go = self._soft_ready(chat)
        if go and proc is not None:
            proc.interrupt()

    def _soft_ready(self, chat: Chat) -> bool:
        """A soft steer goes now: something waits, and this is a safe point (no tool runs,
        no approval waits). Marks it on its way; the caller interrupts."""
        if not chat.steers or chat.soft or not chat.running or chat.section or chat.user_stop:
            return False
        for item in chat.items[-80:]:
            if item.get("kind") == "approval" and item.get("state") == "waiting":
                return False
            if item.get("kind") == "tool" and item.get("status") in ("running", "waiting"):
                return False
        chat.soft = True
        chat.status = "Adding your words"
        chat.bump()
        return True

    def _steered(self, chat: Chat) -> str:
        """The soft steer's turn: what was added, for the agent to carry on with."""
        for item_id in chat.turn_steers:
            if item_id in chat.by_id:
                self._mark(chat, chat.by_id[item_id], "done")
        ids = [i for i in chat.steers if i in chat.by_id]
        chat.steers = []
        said = " and ".join(f"«{chat.by_id[i].get('text', '')}»" for i in ids)
        for item_id in ids:
            self._mark(chat, chat.by_id[item_id], "delivered")
        chat.turn_steers = ids
        return STEER.format(said=said)

    def _turn_over(self, chat: Chat) -> None:
        """A reply ended for good: what reached it is done; what didn't is "Not sent"."""
        for item_id in chat.turn_steers:
            if item_id in chat.by_id:
                self._mark(chat, chat.by_id[item_id], "done")
        chat.turn_steers = []
        chat.steers = []
        for item in chat.items[-200:]:
            if item.get("kind") == "user" and item.get("state") in ("pending", "on_card",
                                                                     "deciding"):  # fmt: skip
                self._mark(chat, item, "not_sent")

    @_stays
    def reroute(self, chat_id: str, item_id: str, route: str) -> dict:
        """ "Change": a message written while it works goes elsewhere (or, not sent, now)."""
        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        if route not in triage.ROUTES:
            return {"ok": False, "error": "Pick where it goes."}
        with chat.lock:
            item = chat.by_id.get(item_id)
            movable = ("deciding", "pending", "on_card", "noted", "not_sent", "answered")
            if item is None or item.get("kind") != "user" or item.get("state") not in movable:
                return {"ok": False, "error": "That one can't move anymore."}
            if item_id in chat.steers:
                chat.steers.remove(item_id)
            card = chat.by_id.get(item.pop("card", "") or "")
            if card is not None and item_id in card.get("notes", []):
                card["notes"].remove(item_id)
                chat.bump(card)
            todo = self._route(chat, item, route, "user")
            self._save(chat)
        if todo is not None:
            self._background(todo)
        return {"ok": True, "rev": chat.rev}

    # ... side answers

    def _side_answer(self, chat: Chat, user_id: str, card_id: str) -> None:
        with chat.lock:
            question = chat.by_id.get(user_id, {}).get("text", "")
            lines = codoh_side.lines(chat.items)
            status, tools = chat.status, codoh_side.recent(chat.items)
        working = self._working_as(chat)  # "which model is it?" isn't about who answers here
        answer = codoh_side.first_tier(self.ask_ai, lines, status, tools, question, working)
        tier = "ai"
        if codoh_side.needs_code(answer):
            tier = "helper"

            def show(text: str) -> None:
                with chat.lock:
                    if (card := chat.by_id.get(card_id)) is not None:
                        card.update(text=text, tier="helper")
                        chat.bump(card)

            answer = self._side_helper(chat, show, question, working)
        with chat.lock:
            card, user = chat.by_id.get(card_id), chat.by_id.get(user_id)
            if card is None or user is None:
                return
            if answer:
                card.update(text=answer, state="done", tier=tier)
                chat.side_lines.append(codoh_side.next_turn_line(question, answer))
            else:
                card.update(text=codoh_side.FAILED, state="failed", tier=tier)
            chat.bump(card)
            self._mark(chat, user, "answered")
            self._save(chat)

    def _helper_model(self, chat: Chat) -> dict:
        """The read-only helper: the chat's plan, with its quickest model."""
        data = chat.data
        quick = {"claude": "haiku"}.get(data["account"], data.get("model") or "")
        return {"account": data["account"], "agent": data["agent"], "model": quick}

    def _working_as(self, chat: Chat) -> str:
        """The chat's agent and model, in words: "Claude Code, with the model Sonnet 5.6"."""
        by = chat.by
        entry = self._model_entry(f"{by['account']}:{by['model']}") if by["model"] else None
        model = entry["name"] if entry else by["model"]
        agent = NAMES.get(by["agent"], by["agent"])
        return f"{agent}, with the model {model}" if model else f"{agent}, with its default model"

    def _side_helper(self, chat: Chat, show, question: str, working: str = "") -> str:
        """The second tier: a read-only helper (Plan only, its own session) reads the project
        and answers; `show` gets its words as they come. One per chat at a time."""
        with chat.lock:
            if chat.helper is not None:
                return ""
            chat.helper = True  # taken
            model = self._helper_model(chat)
        finished = threading.Event()
        parts: list[str] = []
        holder: list = []

        def on_event(event: dict) -> None:
            kind = event.get("type")
            if kind == "text":
                parts.append(str(event.get("delta") or ""))
                show("".join(parts))
            elif kind == "approval" and holder:
                if codoh_side.may_do(event.get("tool", ""), event.get("input")):
                    holder[0].answer(event.get("id", ""), True, data=event.get("input"))
                else:
                    holder[0].answer(event.get("id", ""), False, note=codoh_side.READ_ONLY)
            elif kind == "done":
                finished.set()

        try:
            proc = self._spawn_worker_agent(chat, model, "plan", on_event, effort="low")
            holder.append(proc)
            with chat.lock:
                chat.helper = proc
            proc.send(codoh_side.HELPER_PROMPT.format(question=question, working=working))
            finished.wait(codoh_side.HELPER_SECONDS)
        except Exception:
            log.info("Codoh: the side helper couldn't answer", exc_info=True)
        finally:
            if holder:
                try:
                    holder[0].close()
                except Exception:
                    pass
            with chat.lock:
                chat.helper = None
        return "".join(parts).strip()

    @_stays
    def side_to_agent(self, chat_id: str, card_id: str, how: str) -> dict:
        """A side answer's buttons: "tell" (the question and answer are added to the task),
        "ask" (the question goes to the agent, after this reply)."""
        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        with chat.lock:
            card = chat.by_id.get(card_id)
            user = chat.by_id.get((card or {}).get("parent", ""))
            if card is None or user is None:
                return {"ok": False, "error": "That answer is gone."}
            question = user.get("text", "")
            if how == "tell":
                text = f"(I asked «{question}» and was told: «{card.get('text', '')}»)"
            else:
                text = question
            card["sent"] = how
            chat.bump(card)
        return self.send(chat_id, text, route="steer" if how == "tell" else "after")

    # ... boxes below an answer (codoh/engine/boxes.py)

    @_stays
    def box_ask(
        self,
        chat_id: str,
        box_id: str,
        text: str,
        parent: str = "",
        quote: str = "",
        spot: int = -1,
        effort: str = "",
        account: str = "",
        model: str = "",
        attachments: list | None = None,
    ) -> dict:
        """Something written in a box; the first makes it: `parent` the answer it's below,
        `quote` the part it's about, `spot` that part's paragraph. Optional `effort`, `account`,
        `model` override the side copy for this box; `attachments` go along with it. The answer
        comes in the box."""
        from codoh.engine import attachments as codoh_attachments

        chat = self._chat(chat_id)
        text = str(text or "").strip()
        if chat is None:
            return {"ok": False, "error": "Write something first."}
        attached = codoh_attachments.normalize(
            codoh_attachments.located(self.store.root, chat_id, chat.data["folder"], attachments)
        )
        if not text and not attached:
            return {"ok": False, "error": "Write something first."}
        if not text and attached:
            text = "Please inspect the attached file(s)."
        effort = str(effort or "").strip()
        if effort and effort not in EFFORTS:
            effort = ""
        account = str(account or "").strip()
        if account and account not in ACCOUNTS:
            account = ""
        model = str(model or "").strip()
        self.quiet.wrote(chat_id)
        with chat.lock:
            box = chat.by_id.get(box_id)
            if box is None:
                if not boxes.ID.fullmatch(box_id):
                    return {"ok": False, "error": "That box isn't valid."}
                parent = str(parent or "").strip()
                if parent:
                    answer = chat.by_id.get(parent) or {}
                    if answer.get("kind") != "assistant":
                        return {"ok": False, "error": "That answer isn't there any more."}
                    box = chat.add("thread", id=box_id, parent=parent, talk=[], by=answer.get("by"),
                                   quote=str(quote or "")[: boxes.QUOTE_CHARS], spot=int(spot),
                                   section=answer.get("section", ""))  # fmt: skip
                else:
                    box = chat.add("thread", id=box_id, parent="", talk=[], by=chat.by,
                                   quote="", spot=-1, section="")  # fmt: skip
            elif box.get("kind") != "thread" or box.get("gone"):
                return {"ok": False, "error": "That box is gone."}
            if effort or account or model:
                pairs = (("effort", effort), ("account", account), ("model", model))
                box["opts"] = {k: v for k, v in pairs if v}
            elif "opts" in box and (effort == "" and account == "" and model == ""):
                box.pop("opts", None)
            now = self._now()
            asked = {"who": "user", "text": text, "at": now}
            if attached:  # without their paths: the phone and your other computers see this too
                asked["attachments"] = [
                    {k: a.get(k) for k in ("id", "name", "rel", "kind", "size")} for a in attached
                ]
            box["talk"].append(asked)
            box["talk"].append({"who": "agent", "text": "", "at": now, "state": "thinking"})
            chat.boxes.append((box_id, len(box["talk"]) - 2))
            begin, chat.boxing = not chat.boxing, True
            chat.bump(box)
            self._save(chat)
        if begin:
            self._background(lambda: self._answer_boxes(chat))
        return {"ok": True, "rev": chat.rev}

    @_stays
    def box_do(self, chat_id: str, box_id: str, op: str) -> dict:
        """A box's buttons: "do" (the agent at work gets it as a message), "moved" (its talk is
        in your message now, so the agent hears it from you), "delete" and "undelete"."""
        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        with chat.lock:
            box = chat.by_id.get(box_id)
            if box is None or box.get("kind") != "thread" or op not in boxes.OPS:
                return {"ok": False, "error": "That box is gone."}
            words, box_files, running = boxes.task(box), boxes.attachments_of(box), chat.running
            if op == "delete":
                box["gone"] = True
            elif op == "undelete":
                box.pop("gone", None)
            else:
                box["told"] = boxes.answered(box)
            chat.bump(box)
            self._save(chat)
        return (
            self.send(
                chat_id,
                words,
                attachments=box_files or None,
                route="steer" if running else "",
                plan=False,
            )
            if op == "do"
            else {"ok": True, "rev": chat.rev}
        )

    def _answer_boxes(self, chat: Chat) -> None:
        while True:
            with chat.lock:
                if not chat.boxes or chat.gone:
                    chat.boxing = False
                    return
                box_id, at = chat.boxes.pop(0)
                box = chat.by_id.get(box_id)
            if box is None or box.get("gone"):
                continue
            entry = box["talk"][at + 1]

            def show(text: str, state: str = "thinking", box=box, entry=entry) -> None:
                with chat.lock:
                    entry.update(text=text, state=state)
                    chat.bump(box)

            try:
                text = self._by_copy(chat, box, at, show) or self._by_side(chat, box, at, show)
            except Exception:
                log.exception("Codoh: a box got no answer")
                text = ""
            show(text or boxes.FAILED, "done" if text else "failed")
            with chat.lock:
                if not chat.gone:
                    self._save(chat)

    def _by_copy(self, chat: Chat, box: dict, at: int, show) -> str:
        """The chat's own agent answers: its copy, a new one when that's old or closed (or when
        this box picked a different model or effort)."""
        opts = box.get("opts") or {}
        want_account = str(opts.get("account") or "")
        want_model = str(opts.get("model") or "")
        want_effort = str(opts.get("effort") or "")
        data = chat.data
        wanted = (
            want_account or data["account"],
            want_model if (want_account or want_model) else data.get("model", ""),
            want_effort or "medium",
        )
        agent = chat.box_agent
        if agent and (
            not agent.alive()
            or agent.stale()
            or agent.of != agent.source(chat)
            or getattr(agent, "choice", None) != wanted
        ):
            self._no_boxes(chat)
            agent = None
        try:
            if agent is None:
                with chat.lock:
                    session = self._session_to_copy(chat)
                other_account = bool(want_account and want_account != data["account"])
                if not session and not other_account:
                    return ""
                from codoh.engine.box_agent import BoxAgent

                agent = chat.box_agent = BoxAgent(
                    self,
                    chat,
                    session,
                    account=want_account,
                    model=want_model,
                    effort=want_effort,
                )
            if text := agent.write(box, at, show):
                return text
        except (RuntimeError, OSError) as e:
            log.info("Codoh: the chat's agent can't answer in a box: %s", e)
        self._no_boxes(chat)
        return ""

    def _by_side(self, chat: Chat, box: dict, at: int, show) -> str:
        with chat.lock:
            question = boxes.quick(box, at)
            lines = codoh_side.lines(chat.items)
            status, tools = chat.status, codoh_side.recent(chat.items)
        working = self._working_as(chat)
        answer = codoh_side.first_tier(self.ask_ai, lines, status, tools, question, working)
        if codoh_side.needs_code(answer):
            answer = self._side_helper(chat, show, question, working)
        return answer

    @staticmethod
    def _no_boxes(chat: Chat) -> None:
        agent, chat.box_agent = chat.box_agent, None
        if agent is not None:
            agent.close()

    # ... the queue

    def queue_edit(self, chat_id: str, entry_id: str, text: str,
                   attachments: list[dict] | None = None) -> dict:  # fmt: skip
        """A queued message's new words. `attachments`: its files now (None: as they were)."""
        chat = self._chat(chat_id)
        text = str(text or "").strip()
        if chat is None or not (text or attachments):
            return {"ok": False, "error": "Nothing to keep."}
        text = text or "Please inspect the attached file(s)."
        with chat.lock:
            entry = next((q for q in chat.queue if q["id"] == entry_id), None)
            if entry is None:
                chat.held.pop(entry_id, None)
                return {"ok": False, "error": "That one was sent already.", "gone": True}
            named = entry.get("match") is not None and entry["raw"] != entry["text"]
            match, rest, refused = self._mention(chat, text)
            if refused is not None:  # "@gpt" may be several: it stays as it was, still held
                return refused
            entry["text"], entry["raw"] = text, rest
            if match is not None or named:  # "@opus" changed, or gone from it
                entry["match"] = match
            if attachments is not None:
                entry["attachments"] = self._kept_or_found(chat, entry, attachments)
            hidden = chat.by_id.get(entry.get("item", ""))
            if hidden is not None:
                hidden["text"] = text
                if attachments is not None:
                    hidden["attachments"] = [
                        {k: a.get(k) for k in ("id", "name", "rel", "kind", "size")}
                        for a in entry["attachments"]
                    ]
            self._queue_changed(chat)
        return self.queue_hold(chat_id, entry_id, False)

    def _kept_or_found(self, chat: Chat, entry: dict, files: list[dict]) -> list[dict]:
        """An edited message's files: the ones it had, and any added now."""
        from codoh.engine import attachments as codoh_attachments

        had = {a.get("id"): a for a in entry.get("attachments") or []}
        files = [had.get(f.get("id"), f) for f in files if isinstance(f, dict)]
        return codoh_attachments.normalize(
            codoh_attachments.located(self.store.root, chat.data["id"], chat.data["folder"], files)
        )

    def queue_hold(self, chat_id: str, entry_id: str, on: bool) -> dict:
        """A queued message being edited waits: the reply ending doesn't send the queue until
        the edit is kept or dropped (or HOLD_SECONDS pass). Let go, it goes if Codoh is idle."""
        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        with chat.lock:
            if on:
                if not any(q["id"] == entry_id for q in chat.queue):
                    return {"ok": False, "error": "That one was sent already."}
                chat.held[entry_id] = self._now()
                timer = self._timer(HOLD_SECONDS + 1, self._drain_if_idle, args=(chat_id,))
                timer.daemon = True
                timer.start()
                return {"ok": True}
            chat.held.pop(entry_id, None)
        return self._drain_if_idle(chat_id)

    def _held(self, chat: Chat) -> bool:
        """A queued message is being edited (holds older than HOLD_SECONDS are let go)."""
        now = self._now()
        ids = {q["id"] for q in chat.queue}
        chat.held = {k: t for k, t in chat.held.items() if k in ids and now - t < HOLD_SECONDS}
        return bool(chat.held)

    def _drain_if_idle(self, chat_id: str) -> dict:
        """The queue's next message goes, when nothing runs, holds it or paused it."""
        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": True}
        with chat.lock:
            entry = self._next_entry(chat)
        return {"ok": True} if entry is None else self._send_entry(chat, entry)

    def _after_run(self, chat: Chat, run: dict) -> dict | None:
        """The steps ended, and so what was written meanwhile goes now (None: nothing does).
        Stopped: only "Stop and send" goes, the others wait for "Send next"."""
        if run["state"] == "stopped" and chat.queue:
            if chat.queue[0].get("now"):
                return self._pop_queue(chat)
            self._pause_queue(chat)
            self._save(chat)
        return self._next_entry(chat) if run["state"] == "done" else None

    def _next_entry(self, chat: Chat) -> dict | None:
        """The queue's next message, to send now (None: it has to wait, or there's none)."""
        if chat.running or chat.paused or not chat.queue or self._held(chat):
            return None
        if self.copies.waits(chat.data):
            return None
        return self._pop_queue(chat)

    def _send_entry(self, chat: Chat, entry: dict) -> dict:
        """A queued message sent, to the model it was queued for. One that can't go (its
        folder is gone, ...) waits in the queue again: never lost."""
        match, before = entry.get("match"), len(chat.items)
        if entry.get("auto"):
            self.auto_once(chat)
        result = self.send(
            chat.data["id"],
            entry["text"],
            by_voice=entry.get("by_voice", False),
            by_phone=entry.get("by_phone", False),
            attachments=entry.get("attachments"),
            target=f"{match['account']}:{match['model']}" if match else "",
            once=bool(entry.get("auto")),
            by_itself=True,
        )
        if not result.get("ok") and len(chat.items) == before:
            with chat.lock:
                chat.queue.insert(0, entry)
                chat.paused = True
                self._queue_changed(chat)
        return result

    def queue_move(self, chat_id: str, entry_id: str, index: int) -> dict:
        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        with chat.lock:
            entry = next((q for q in chat.queue if q["id"] == entry_id), None)
            if entry is None:
                return {"ok": False, "error": "That one was sent already."}
            chat.queue.remove(entry)
            chat.queue.insert(max(0, min(int(index), len(chat.queue))), entry)
            self._queue_changed(chat)
        return {"ok": True}

    @_stays
    def queue_send_now(self, chat_id: str, entry_id: str) -> dict:
        """A queued message goes now: added to the running task, or sent when idle."""
        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        with chat.lock:
            entry = next((q for q in chat.queue if q["id"] == entry_id), None)
            if entry is None:
                return {"ok": False, "error": "That one was sent already."}
            if chat.running and (chat.section or chat.workers):
                return {"ok": False, "error": STEP_WORKS}
            chat.queue.remove(entry)
            chat.bump()
            running = chat.running
        if running and not entry.get("attachments") and entry.get("match") is None:
            return self.send(chat_id, entry["text"], by_phone=entry.get("by_phone", False),
                             route="steer")  # fmt: skip
        if running:
            with chat.lock:
                chat.queue.insert(0, entry)
                entry["now"] = True
            return self._stop_for_next(chat_id)
        return self._send_entry(chat, entry)

    def _stop_for_next(self, chat_id: str) -> dict:
        """Stop, for the queue's next message to go at once. A reply that ended by itself just
        before has nothing left to stop: the message goes from here then."""
        result = self.stop(chat_id)
        self._drain_if_idle(chat_id)
        return result

    @_stays
    def queue_resume(self, chat_id: str) -> dict:
        """The paused queue (after Stop) goes on: its next message is sent."""
        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        with chat.lock:
            chat.paused = False
            chat.bump()
            if chat.running or not chat.queue:
                return {"ok": True}
            entry = self._pop_queue(chat)
        return self._send_entry(chat, entry)

    def _pop_queue(self, chat: Chat, most: int = 0) -> dict:
        """The next queued message; those after it for the same model go with it, as one
        numbered turn."""
        first = chat.queue.pop(0)
        group = [first]
        while (
            not first.get("now")
            and chat.queue
            and first.get("match") is None
            and chat.queue[0].get("match") is None
            and not chat.queue[0].get("now")
            and (not most or len(group) < most)
        ):
            group.append(chat.queue.pop(0))
        chat.bump()
        if len(group) == 1:
            return first
        lines = "\n".join(f"{n}. {g['text']}" for n, g in enumerate(group, 1))
        return {**first, "text": MERGED.format(lines=lines),
                "attachments": [a for g in group for a in g.get("attachments") or []],
                "by_voice": any(g.get("by_voice") for g in group),
                "by_phone": any(g.get("by_phone") for g in group)}  # fmt: skip

    def _pause_queue(self, chat: Chat) -> None:
        """Stop pauses the queue: "Stopped. 2 waiting." with Send next and Clear."""
        chat.paused = True
        text = QUEUE_PAUSED.format(n=len(chat.queue))
        last = chat.items[-1] if chat.items else {}
        if last.get("kind") == "note" and last.get("text") == "Stopped.":
            last.update(text=text, queue_paused=True)
            chat.bump(last)
        else:
            chat.add("note", text=text, queue_paused=True)

    def _queue_waits(self, chat: Chat) -> None:
        """What was asked last didn't work: the queue waits, until you ask again (Try again,
        another message: it follows that one) or press "Send next"."""
        if chat.queue and not chat.paused:
            chat.paused = chat.failed = True
            self._queue_changed(chat)

    def _mention(self, chat: Chat, text: str) -> tuple[dict | None, str, dict | None]:
        """ "@sonnet add the tests": (that model, "add the tests", None). Without a mention:
        (None, the text, None). A name that isn't one model: (None, "", the answer saying so,
        with the `choices` when it's one of a few)."""
        quoted, words = replies.lead(text)  # "@sonnet" may be under a part it replies to
        if not words.lstrip().startswith("@"):
            return None, text, None
        if codoh_mentions.starts_with_one(chat.data["folder"], words):
            return None, text, None  # "@src/app.py fix it": a file, not a model (story 236)
        groups = self._ready_groups()  # the chat's own account first, then the user's order
        groups.sort(key=lambda g: g["account"] != chat.data["account"])
        found, rest, name = model_list.mention(words, groups)
        if found is None:
            return None, text, None
        if not found:
            if not MODEL_LIKE.match(name or ""):
                return None, text, None  # "@sam", "@dataclass": plain text (story 236)
            return None, "", {"ok": False, "error": UNKNOWN_MODEL.format(name=name), "typed": name}
        if len(found) > 1:
            names = " or ".join(f"{m['name']} ({ACCOUNTS[m['account']]})" for m in found)
            refused = {"ok": False, "error": WHICH_MODEL.format(names=names), "choices": found,
                       "typed": name}  # fmt: skip
            return None, "", refused
        if quoted.strip():
            rest = f"{quoted.rstrip()}\n\n{rest}".rstrip()
        return found[0], rest, None

    def _handoff_text(
        self,
        chat: Chat,
        items: list[dict],
        before_who: str,
        *,
        rejoin: bool = False,
        again: bool = False,
        for_cloud: bool = False,
        full_items: list[dict] | None = None,
    ) -> str:
        """Build a handoff summary and, when local and trimmed, write a full Markdown snapshot
        so the new agent can search/read earlier details on demand."""
        transcript_path = ""
        source = full_items if full_items is not None else items
        if not for_cloud and summary_trimmed(items) and source:
            try:
                path = self.store.write_handoff(chat.data["id"], render_transcript(source))
                transcript_path = str(path)
            except OSError:
                log.debug("Codoh: couldn't write handoff transcript", exc_info=True)
        return summary(
            items,
            before_who,
            rejoin=rejoin,
            again=again,
            transcript_path=transcript_path,
        )

    def _joins(self, chat: Chat) -> None:
        """An agent without its own session in a chat that has a past (an older chat whose
        agent Codoh no longer has, a session that was lost): it gets the summary too."""
        data = chat.data
        if "handoff" in data or data["sessions"].get(chat.key, {}).get("session"):
            return
        agent = chat.proc
        if agent is not None and getattr(agent, "agent", "") == data["agent"] and agent.alive():
            return  # it's been in this chat all along (its session id isn't known yet)
        users = [n for n, i in enumerate(chat.items) if i.get("kind") == "user"]
        start = int(data.get("fresh_at", 0) or 0)  # /clear: what came before is left out
        before = chat.items[start : users[-1]] if users else []
        if not any(i.get("kind") == "assistant" for i in before):
            return  # nothing was answered yet (the first message, one that failed)
        made = next((i.get("by") for i in reversed(before)
                     if i.get("kind") == "assistant" and i.get("by")), None)  # fmt: skip
        data["handoff"] = self._handoff_text(chat, before, who(made) if made else "an earlier one")

    def _run(
        self,
        chat: Chat,
        text: str,
        join: bool = True,
        attachments: list[dict] | None = None,
    ) -> dict:
        """Hand the message to the agent (with the summary first after a move; not for a
        step: its handoff has what it needs)."""
        from codoh.engine import attachments as codoh_attachments

        chat.sent = (text, attachments)
        try:
            spoken, used = self.secrets.resolve(text)
        except RuntimeError as e:  # deleted while the message waited
            spoken, used = f"{text}\n\n(Codoh: {e})", []
        self._no_wait(chat)
        if chat.failed:  # the queue waited since the last one didn't work: it follows this one
            chat.failed = chat.paused = False
        place, told = where.LOCAL, ""
        if join:  # steps work in your folder, one after the other
            place, told = self._place(chat, text)
            self._go_to(chat, place)
            if place == where.LOCAL:
                self._joins(chat)
        if told and told != chat.data.get("where_note"):
            chat.add("note", text=told)
        chat.data["where_note"] = told
        handoff = chat.data.pop("handoff", "") if join else ""
        if join and place == where.LOCAL and not chat.section:
            self._before_reply(chat)
        prompt, images = codoh_attachments.prepare_prompt(spoken, attachments)
        prompt += codoh_mentions.appendix(chat.data["folder"], text)  # @ files (story 236)
        in_copy = self.copies.note(chat) if join and place == where.LOCAL else ""
        prompt += in_copy  # that it works in a copy, once
        react = self._teach_reactions(chat, text, place)
        prompt += react
        general = not text.startswith("/") and self._general_untold(chat)
        if general:
            prompt += no_project.TOLD.format(folder=chat.data["folder"])
        others, about, total_others = self.digests.tell(chat)
        prompt += others
        asides = [] if chat.section else list(chat.side_lines)
        if asides:  # side answers, so it isn't surprised later
            prompt += codoh_side.next_turn_note(asides)
        quiet = chat.section or text.startswith("/")
        liked = [] if quiet else self._untold(chat)
        talked = [] if quiet else boxes.news(chat.items)
        prompt += reactions.from_user(liked) + boxes.note(talked)
        agent_kind = chat.data.get("agent", "")
        taught = chat.data.setdefault("asks_taught", [])
        by_text = agent_kind in codoh_questions.TEXT_ASK_AGENTS and place == where.LOCAL
        teach = by_text and agent_kind not in taught  # (the cloud is told how in its first words)
        if teach:
            prompt += codoh_questions.INSTRUCTION  # how to ask with choices (story 250)
        full = handoff + prompt if handoff else prompt
        try:
            refused = self._credit_first(chat)
            if refused:
                raise RuntimeError(refused)
            self._give_secrets(chat, used, place)
            agent = self._agent(chat, place)
            cut = chat.data["sessions"].get(chat.key, {}).pop("cut", None)
            if cut:  # Edit from here: the agent's own way to forget what was cut
                if cut.get("at") and hasattr(agent, "resume_at"):
                    agent.resume_at = cut["at"]
                if cut.get("turns") and hasattr(agent, "rollback_turns"):
                    agent.rollback_turns = int(cut["turns"])
                if cut.get("fork") and hasattr(agent, "fork"):
                    agent.fork = True
            chat.running, chat.status, chat.started = True, "Thinking", self._now()
            chat.writing, chat.opening = None, ""
            chat.bump()
            if images:
                agent.send(full, images=images)
            else:
                agent.send(full)
            # It has the message: only now does it know these (else the next one tells it).
            if general:
                chat.data.setdefault("general_told", []).append(chat.key)
            if others:
                chat.add("note", text=told_about(about, total_others))
            if asides:
                chat.side_lines = chat.side_lines[len(asides) :]
            if teach:
                taught.append(agent_kind)
            if liked:
                chat.data.pop("reacted", None)
            for box in talked:
                box["told"] = boxes.answered(box)
        except RuntimeError as e:
            chat.running = False
            chat.status = ""
            if handoff:
                chat.data["handoff"] = handoff
            if others:
                chat.data.pop("chats_told", None)
            if react:
                chat.data["sessions"].get(chat.key, {}).pop("reacts", None)
            if in_copy:
                self.copies.untold(chat)
            if chat.section and chat.run is not None:
                self._step_failed(chat, chat.run, str(e))
                return {"ok": False, "error": str(e)}
            chat.add("error", text=str(e))
            self._queue_waits(chat)
            self._save(chat)
            return {"ok": False, "error": str(e)}
        return {"ok": True, "rev": chat.rev}

    # ----- the agent's own reactions (codoh/engine/reactions.py) -----

    def _teach_reactions(self, chat: Chat, text: str, place: str) -> str:
        """What's put behind a message so the agent knows it can react: once per session, and
        again when that was cut, cleared or summed up."""
        if place != where.LOCAL or chat.section or text.startswith("/"):
            return ""
        session = chat.data["sessions"].setdefault(chat.key, {})
        on = bool(getattr(self.cfg, "agent_reactions", False))
        if bool(session.get("reacts")) == on:
            return ""
        session["reacts"] = on
        return reactions.INSTRUCTION if on else reactions.NO_MORE

    @staticmethod
    def _untold(chat: Chat) -> list[dict]:
        """The answers you reacted to since the agent last got a message."""
        there = [chat.by_id.get(i) or {} for i in chat.data.get("reacted") or []]
        return [i for i in there if i.get("react")][-6:]

    @_stays
    def react_to(self, chat_id: str, item_id: str, emoji: str) -> dict:
        """Your emoji on an answer ("": taken back). The agent hears of it with your next
        message; by itself it starts nothing."""
        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        wanted = reactions.picked(emoji)
        if emoji and not wanted:
            return {"ok": False, "error": "Pick one emoji."}
        with chat.lock:
            item = chat.by_id.get(item_id)
            if item is None or item.get("kind") != "assistant":
                return {"ok": False, "error": "That answer isn't there any more."}
            waiting = [i for i in chat.data.get("reacted") or [] if i != item_id]
            if wanted:
                item["react"] = wanted
                waiting.append(item_id)
            else:
                item.pop("react", None)
            chat.data["reacted"] = waiting
            chat.bump(item)
            self._save(chat)
        return {"ok": True, "rev": chat.rev}

    @staticmethod
    def _asked_last(chat: Chat) -> int:
        """Where the message the agent is answering is in the chat (-1: there's none)."""
        return next((n for n in range(len(chat.items) - 1, -1, -1)
                     if chat.items[n].get("kind") == "user"
                     and chat.items[n].get("state") not in NOT_ASKED), -1)  # fmt: skip

    def _react(self, chat: Chat, emoji: str) -> None:
        at = self._asked_last(chat)
        if emoji and at >= 0 and not chat.section:
            chat.items[at].update(react=emoji, react_by=chat.by)
            chat.bump(chat.items[at])

    def _words(self, chat: Chat, delta: str, over: bool = False) -> str:
        """What to show of a new part's first words: its reaction goes on the message, and what
        may still become one waits ("") until the part is `over`."""
        held = chat.opening + delta
        emoji, rest = reactions.opening(held)
        self._react(chat, emoji)
        if rest is None:  # it may still be a reaction: at the end it wasn't one
            chat.opening = "" if over else held
            return held if over and held.strip() else ""
        chat.opening = ""
        return rest

    def _part_over(self, chat: Chat) -> None:
        """A tool, a question or the end comes: what was held back is shown, and a mark the
        agent put last is taken off."""
        if chat.opening and (words := self._words(chat, "", over=True)):
            chat.writing = chat.add("assistant", text=words)["id"]
        item = chat.by_id.get(chat.writing or "")
        if item is not None:
            emoji, text = reactions.swept(item.get("text") or "")
            if text != item.get("text"):
                item["text"] = text
                chat.bump(item)
                self._react(chat, emoji)

    def _only_reacted(self, chat: Chat) -> str:
        """The reaction that was the agent's whole reply ("": it wrote or did something)."""
        at = self._asked_last(chat)
        if at < 0 or any(i.get("kind") not in ("user", "note", "done", "side", "thread")
                         for i in chat.items[at + 1 :]):  # fmt: skip
            return ""
        return str(chat.items[at].get("react") or "")

    def to_agent(
        self, chat_id: str, name: str, text: str, by_voice: bool = False, by_phone: bool = False
    ) -> dict:
        """A message for one agent of the chat ("tell Astra to also check the tests"): the step
        it's doing now gets it (a discussion: in its next turn, for it), a step of its still to
        come gets it with its task, and without steps, the chat's own agent."""
        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        text = " ".join(str(text or "").split())
        if not text:
            return {"ok": False, "error": "Say what to tell it."}
        with chat.lock:
            run = chat.run
            live = run is not None and run["state"] in ("planned", "running", "failed", "stopped")
            found = runs.find(run, name) if live else None
            if found is not None:
                n, member = found
                step = run["steps"][n]
                if not (step["state"] == "running" and chat.running):
                    step["task"] = runs.added_to(step["task"], text)
                    self._bump_card(chat)
                    self._save(chat)
                    log.info("Codoh: a message for step %d's %s", n + 1, member["name"])
                    return {"ok": True, "rev": chat.rev, "step": n + 1}
                if step.get("item") in chat.workers:  # one of several side by side: its own
                    entry = self._enqueue(chat, text, text, by_voice, by_phone, None, [])
                    entry.update(step=step["item"], to=member)
                    self._queue_changed(chat)
                    log.info("Codoh: a message for step %d's %s", n + 1, member["name"])
                    return {"ok": True, "queued": True}
                if step.get("with"):
                    text = f"(For {member['name']}) {text}"
            elif live or not runs.names_match(name, self._own_names(chat)):
                return {"ok": False, "error": f"{name.strip() or 'That agent'} isn't working in "
                                              "this chat."}  # fmt: skip
        return self.send(chat_id, text, by_voice=by_voice, by_phone=by_phone)

    def _own_names(self, chat: Chat) -> list[str]:
        data = chat.data
        return [
            data.get("agent", ""),
            data.get("account", ""),
            data.get("model", "") or "",
            NAMES.get(data.get("agent", ""), ""),
            ACCOUNTS.get(data.get("account", ""), ""),
        ]

    @_stays
    def clear(self, chat_id: str) -> dict:
        """/clear (story 306): the agent starts a fresh session in the same chat; the messages
        stay on the page, but no agent sees them again."""
        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat isn't there any more."}
        with chat.lock:
            if chat.running:
                return {"ok": False, "error": "Wait for the reply to end, or stop it first."}
            proc, chat.proc = chat.proc, None
            chat.data["sessions"] = {}
            chat.data.pop("handoff", None)
            self.store.delete_handoff(chat_id)
            chat.data["fresh_at"] = len(chat.items)
            chat.add("note", text=CLEARED.format(who=who(chat.by)), cleared=True)
            self._save(chat)
        if proc is not None:
            proc.close()
        return {"ok": True}

    @staticmethod
    def _fresh_from(chat: Chat, end: int) -> int:
        """Where the past an agent may be told of begins, in the chat's first `end` items: at
        the last /clear among them (0: there's none)."""
        fresh = int(chat.data.get("fresh_at", 0) or 0)
        if fresh < end:
            return fresh
        return max((n for n, i in enumerate(chat.items[:end]) if i.get("cleared")), default=0)

    # ----- Fork (story 310) -----

    def _mark_done(self, chat: Chat, added: list[dict], uuid: str) -> None:
        """A reply's "done" keeps which session it was in (and for Claude Code, where it ended),
        so a fork from it can be the agent's own copy of that session."""
        session = chat.data["sessions"].get(chat.key, {}).get("session", "")
        for item in added:
            if item.get("kind") == "done" and session:
                item["session"], item["key"] = session, chat.key
                if uuid:
                    item["uuid"] = uuid

    def fork(self, chat_id: str, item_id: str = "", own: bool = False) -> dict:
        """/fork, or Fork from here: a new chat in the same folder with the same model, holding
        the conversation up to that message's reply (the whole chat without `item_id`). The
        agent's own copy of its session when it can; otherwise a summary to start from. `own`: it
        gets its own copy of the project (as every fork of a chat that has one does)."""
        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat isn't there any more."}
        with chat.lock:
            items = chat.items
            end = len(items)
            if item_id:
                at = next((n for n, i in enumerate(items) if i["id"] == item_id), None)
                if at is None:
                    return {"ok": False, "error": "That message isn't there any more."}
                end = next((n for n in range(at + 1, len(items)) if self._turn_start(items[n])),
                           len(items))  # fmt: skip
            if chat.running and end == len(items):
                return {"ok": False, "error": "Wait for the reply to end, or fork from an "
                        "earlier message."}  # fmt: skip
            kept = [copy.deepcopy(i) for i in items[:end]
                    if not (i.get("kind") == "user" and i.get("state") == "queued")]  # fmt: skip
            for i in kept:
                if i.get("kind") == "wait" and i.get("state") == "waiting":
                    i["state"] = "over"  # the chat it's from goes on, not this one
            while kept and kept[-1].get("kind") == "note":  # "Now with ...": the next turn's
                kept.pop()
            if not any(i.get("kind") == "user" for i in kept):
                return {"ok": False, "error": "There's nothing to fork yet."}
            source = chat.data
            own = own or bool(source.get("copy"))
            if own:  # a session belongs to its folder
                sessions, handoff = {}, self._retold(chat, kept)
            else:
                sessions, handoff = self._fork_sessions(chat, kept, items[end:])
            title = source.get("title") or NEW_CHAT
            last = next(n for n, i in enumerate(items) if i["id"] == kept[-1]["id"])
            fresh = self._fresh_from(chat, last + 1)
            fresh -= sum(1 for i in items[:fresh]
                         if i.get("kind") == "user" and i.get("state") == "queued")  # fmt: skip
            aside = copy.deepcopy(boxes.of(items[end:], kept))  # written later, on what it has
            for box in aside:
                boxes.restarted(box)
        now = self._now()
        same = ("folder", "target", "agent", "account", "model", "mode", "effort", "where")
        data = {key: copy.deepcopy(source.get(key)) for key in same}
        data["effort"] = (chat.run or {}).get("effort_before", data["effort"])  # not a step's
        data.update({"id": new_id(), "title": f"Fork of {title}"[:120], "title_by": "fork",
                     "created": now, "updated": now, "sessions": sessions, "items": kept + aside,
                     "fork_of": chat_id})  # fmt: skip
        if handoff:
            data["handoff"] = handoff
        if 0 < fresh <= len(kept):
            data["fresh_at"] = fresh
        if reacted := [i["id"] for i in kept if i["id"] in (source.get("reacted") or [])]:
            data["reacted"] = reacted  # its agent hasn't heard of those either
        forked = Chat(data, self._chat_changed)
        forked.add("note", text=FORKED.format(title=title))
        # Copy any external chat attachments referenced in kept turns into the fork's folder.
        import shutil

        from codoh.engine import attachments as _att

        src_atts = _att.attachments_dir(self.store.root, chat_id)
        if src_atts.is_dir():
            dst_atts = _att.attachments_dir(self.store.root, data["id"])
            needed = {
                str(att.get("id") or "")
                for item in kept
                for said in (item, *(item.get("talk") or []))  # a box's files too
                for att in (said.get("attachments") or [])
                if isinstance(att, dict) and att.get("id")
            }
            for att_id in needed:
                found_att = _att.find(self.store.root, chat_id, att_id)
                if found_att is not None and found_att.is_file():
                    dst_atts.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(found_att, dst_atts / found_att.name)
        self.store.save(data)
        with self._lock:
            self._chats[data["id"]] = forked
        if own:
            self.copies.forked(forked, source)
        return {"ok": True, "chat": forked.summary()}

    @staticmethod
    def _turn_start(item: dict) -> bool:
        """A message of the user's that began a turn (not an answer to a question, not queued)."""
        return (item.get("kind") == "user" and not item.get("answer_to")
                and item.get("state") not in ("queued", "not_sent"))  # fmt: skip

    def _fork_sessions(self, chat: Chat, kept: list[dict], later: list[dict]) -> tuple[dict, str]:
        """The fork's agent session: Claude Code's copy up to the kept reply (--fork-session,
        --resume-session-at), Codex's thread/fork (rolled back past the later turns),
        Antigravity's session/fork from the end; else a summary of what's kept."""
        agent = chat.data.get("agent", "")
        sid = chat.data["sessions"].get(chat.key, {}).get("session", "")
        if sid and agent in FORKABLE:
            if not later:
                return {chat.key: {"session": sid, "cut": {"fork": True}}}, ""
            last = next((i for i in reversed(kept) if i.get("kind") == "done"), None)
            same = last is not None and last.get("session") == sid and last.get("key") == chat.key
            if same and agent == "claude" and last.get("uuid"):
                return {chat.key: {"session": sid, "cut": {"fork": True, "at": last["uuid"]}}}, ""
            if same and agent == "codex":
                turns = sum(1 for i in later if i.get("kind") == "done" and i.get("session") == sid)
                cut = {"fork": True, "turns": turns}
                return {chat.key: {"session": sid, "cut": cut}}, ""
        return {}, self._retold(chat, kept)

    @staticmethod
    def _retold(chat: Chat, kept: list[dict]) -> str:
        """What was said, for a new session of the same agent ("": nothing was answered yet)."""
        fresh = int(chat.data.get("fresh_at", 0) or 0)
        if not any(i.get("kind") == "assistant" for i in kept[fresh:]):
            return ""
        return summary(kept[fresh:], who(chat.by), again=True)

    # ----- checkpoints: what each reply changed, and Edit from here (story 309) -----

    def _forget_checkpoints(self, folder: str, chat_id: str, days: float | None = None) -> None:
        from codoh.engine import checkpoints

        def run() -> None:
            try:
                checkpoints.drop(folder, chat_id, days)
            except checkpoints.CheckpointError:
                log.debug("Codoh: couldn't drop checkpoints in %s", folder, exc_info=True)

        threading.Thread(target=run, name="codoh-checkpoints", daemon=True).start()

    def prune_checkpoints(self) -> None:
        """Checkpoints older than 30 days go (once a run, in the background)."""
        from codoh.engine import checkpoints

        if self._pruned:
            return
        self._pruned = True
        for f in self.store.folders():
            self._forget_checkpoints(str(f.get("path") or ""), "", checkpoints.KEEP_DAYS)

    def _general_untold(self, chat: Chat) -> bool:
        """A chat without a project whose agent doesn't know that yet."""
        return (chat.key not in chat.data.get("general_told", ())
                and self.no_project.holds(chat.data["folder"]))  # fmt: skip

    def _before_reply(self, chat: Chat) -> None:
        """The files as they are before a reply (a git project only; never fails a send)."""
        from codoh.engine import checkpoints

        folder = str(chat.data.get("folder") or "")
        records = chat.data.setdefault("checkpoints", [])
        user = next((i["id"] for i in reversed(chat.items) if i.get("kind") == "user"), "")
        last = records[-1] if records else {"n": 0}
        n = last["n"] + 1
        sess = chat.data["sessions"].get(chat.key, {})
        try:  # nothing changed since the last reply: its checkpoint serves for this one too
            before, tree = checkpoints.take(
                folder,
                f"{checkpoints.PREFIX}/{chat.data['id']}/{n}-before",
                last=(last.get("after") or "", last.get("tree") or ""),
            )
        except checkpoints.NotGit:
            return
        except checkpoints.CheckpointError as e:
            log.info("Codoh: no checkpoint before this reply: %s", e)
            return
        records.append({"n": n, "user": user, "before": before, "after": "", "key": chat.key,
                        "at": sess.get("at", ""), "session": sess.get("session", ""),
                        "tree": tree, "since": time.time()})  # fmt: skip

    def _step_began(self, chat: Chat, item: dict) -> None:
        """A step of the chat, for telling its changes from another chat's. (The cloud's happen
        elsewhere.)"""
        if getattr(chat.proc, "place", "") != "cloud" or chat.workers:
            self._steps.began(chat.data["id"], item["id"], str(chat.data.get("folder") or ""),
                              {**item, "kind": item.get("kind_of")})  # fmt: skip

    def _judge(self, chat: Chat, folder: str, paths: list[str], since: float) -> dict[str, str]:
        """Whose each of these files is, that changed during the reply that just ended."""
        from codoh.engine import checkpoints

        top = checkpoints.root(folder) or folder
        same = str(git.top(Path(folder)))
        return self._steps.judge(
            chat.data["id"], top, paths, since,
            lambda other: self._same_folder(str(git.top(Path(other))), same),
        )  # fmt: skip

    def _after_reply(self, chat: Chat) -> None:
        """The files after the reply: "3 files changed" under it when it changed any (it, not
        another chat or you meanwhile)."""
        from codoh.engine import checkpoints

        records = chat.data.get("checkpoints") or []
        record = records[-1] if records else None
        if record is None or record.get("after"):
            return
        folder = str(chat.data.get("folder") or "")
        ref = f"{checkpoints.PREFIX}/{chat.data['id']}/{record['n']}-after"
        try:
            before = record["before"]
            record["after"], record["tree"] = checkpoints.take(
                folder, ref, parent=before, last=(before, record.get("tree") or "")
            )
            files = checkpoints.changed(folder, before, record["after"])
            verdicts = self._judge(
                chat, folder, [f["path"] for f in files], record.get("since", 0.0)
            )
            record.update(whose.noted(verdicts))
            mine = [f for f in files if verdicts[f["path"]] in (whose.OWN, whose.SHARED)]
            unsure = [f["path"] for f in files if verdicts[f["path"]] == whose.UNSURE]
            shown = record["after"]
            if mine and len(mine) < len(files):
                shown = checkpoints.only(folder, before, shown, [f["path"] for f in mine],
                                         ref.removesuffix("after") + "own")  # fmt: skip
        except checkpoints.CheckpointError as e:
            log.info("Codoh: no checkpoint after this reply: %s", e)
            return
        if mine or unsure:
            maybe = {"unsure": unsure[:100], "unsure_count": len(unsure),
                     "whole": record["after"]} if unsure else {}  # fmt: skip
            chat.add("changes", files=len(mine), checkpoint=shown,
                     added=sum(f["added"] for f in mine),
                     removed=sum(f["removed"] for f in mine), **maybe)  # fmt: skip
        self._save(chat)

    def rewind_preview(self, chat_id: str, item_id: str) -> dict:
        """Before Edit from here: can the files go back, which ones (this chat's), and which
        only if you say so, with why: [{"path", "why"}] (whose.py)."""
        from codoh.engine import checkpoints

        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        record = self._record_of(chat, item_id)
        folder = str(chat.data.get("folder") or "")
        if record is None or checkpoints.root(folder) is None:
            return {"ok": True, "files": [], "others": [], "can_files": False}
        try:
            now = checkpoints.snapshot(folder, "")  # a look: no ref left behind
            found = self._to_take_back(chat, record, now)
        except checkpoints.CheckpointError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "files": sorted(p for p, (_, why) in found.items() if not why),
                "others": [{"path": p, "why": found[p][1]} for p in sorted(found) if found[p][1]],
                "can_files": True}  # fmt: skip

    def _to_take_back(self, chat: Chat, record: dict, now: str) -> dict[str, tuple[str, str]]:
        """The files this chat changed since that message, up to the checkpoint `now`: {path:
        (the checkpoint before it did, why it isn't only this chat's or "")}."""
        from codoh.engine import checkpoints

        folder = str(chat.data.get("folder") or "")
        top = checkpoints.root(folder) or folder
        records = [r for r in chat.data["checkpoints"] if r["n"] >= record["n"]]
        place = {item["id"]: n for n, item in enumerate(chat.items)}
        segments = []
        for r, after in zip(records, [*records[1:], None], strict=True):
            until = after["before"] if after else now
            end = place.get(after["user"], len(chat.items)) if after else len(chat.items)
            items = chat.items[place.get(r["user"], end) : end]
            verdict = whose.of_record(r) or whose.of_items(items, folder, top)
            segments.append((r["before"], r["after"] or until, verdict))
            if r["after"]:  # then: steps of a plan, another chat, you
                steps = [i for i in items if i.get("section")]
                segments.append((r["after"], until, whose.of_items(steps, folder, top)))
        segments = [s for s in segments if s[0] != s[1]]
        found = whose.plan(segments, checkpoints.names(top, [s[:2] for s in segments]))
        bases = sorted({base for base, _ in found.values()})
        differ = dict(zip(bases, checkpoints.names(top, [(b, now) for b in bases]), strict=True))
        still = {base: set(paths) for base, paths in differ.items()}
        return {p: (base, why) for p, (base, why) in found.items() if p in still[base]}

    def _record_of(self, chat: Chat, item_id: str) -> dict | None:
        return next((r for r in chat.data.get("checkpoints") or [] if r["user"] == item_id), None)

    @_stays
    def rewind(self, chat_id: str, item_id: str, files: bool = False, also=()) -> dict:
        """Edit from here (as T3 Code): the conversation goes back to before this message of
        the user's, and with `files` the files this chat changed since too (with `also`: those
        of the others in rewind_preview that you ticked). What was cut is kept for Undo.
        {"ok", "text", "attachments", "undo", "files"}."""
        from codoh.engine import checkpoints

        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        with chat.lock:
            if chat.running or chat.workers:
                return {"ok": False, "error": "Wait for the reply to end, or stop it first."}
            at = next((n for n, i in enumerate(chat.items) if i["id"] == item_id), None)
            if at is None or chat.items[at].get("kind") != "user":
                return {"ok": False, "error": "That message isn't there any more."}
            record = self._record_of(chat, item_id)
            folder = str(chat.data.get("folder") or "")
            undo_id = new_id()
            undo = {"id": undo_id, "kept": at, "sessions": copy.deepcopy(chat.data["sessions"]),
                    "handoff": chat.data.get("handoff"), "files_at": "",
                    "fresh_at": chat.data.get("fresh_at", 0),
                    "checkpoints": list(chat.data.get("checkpoints") or [])}  # fmt: skip
            put_back: list[str] = []
            if files:
                if record is None:
                    return {"ok": False, "error": "This message has no checkpoint: only the "
                            "conversation can go back."}  # fmt: skip
                try:
                    found = self._to_take_back(chat, record, checkpoints.snapshot(folder, ""))
                    wanted = {p: base for p, (base, why) in found.items() if not why or p in also}
                    undo["files_at"], put_back = checkpoints.restore_files(
                        folder, wanted, f"{checkpoints.PREFIX}/{chat_id}/undo-{undo_id}"
                    )
                    undo["files"] = put_back
                except checkpoints.CheckpointError as e:
                    return {"ok": False, "error": f"The files couldn't go back: {e}"}
            self._no_wait(chat)
            user = chat.items[at]
            stay = boxes.of(chat.items[at:], chat.items[:at])  # on answers that stay
            there = {i["id"] for i in stay}
            cut = [i for i in chat.items[at:] if i["id"] not in there]
            chat.data["fresh_at"] = self._fresh_from(chat, at)
            chat.items[at:] = stay
            undo["kept"] = len(chat.items)
            for item in cut:
                chat.by_id.pop(item["id"], None)
            undo["items"] = cut
            chat.data["undo"] = undo
            if record is not None:
                chat.data["checkpoints"] = [r for r in undo["checkpoints"] if r["n"] < record["n"]]
            self._cut_sessions(chat, record, cut)
            proc, chat.proc = chat.proc, None
            chat.bump()
            self._save(chat)  # what waits in the queue still does (paused): your words
        if proc is not None:
            proc.close()
        return {"ok": True, "text": user.get("text", ""), "undo": undo_id, "files": put_back,
                "attachments": user.get("attachments") or []}  # fmt: skip

    def _cut_sessions(self, chat: Chat, record: dict | None, cut: list[dict]) -> None:
        """Each agent forgets what was cut its own way: Claude Code resumes a copy of its session
        up to the reply before, Codex rolls back its turns, the others start afresh with a
        summary of what's kept (as T3 Code)."""
        data = chat.data
        agent = data.get("agent", "")
        sess = data["sessions"].get(chat.key, {})
        kept_sessions: dict = {}
        if record is not None and sess.get("session"):
            if agent == "claude" and record.get("key") == chat.key:
                if record.get("at") and record.get("session"):
                    kept_sessions[chat.key] = {"session": record["session"],
                                               "cut": {"at": record["at"]}}  # fmt: skip
            elif agent == "codex" and record.get("key") == chat.key:
                turns = sum(1 for i in cut if i.get("kind") == "user"
                            and not i.get("answer_to") and i.get("state") != "queued")  # fmt: skip
                kept_sessions[chat.key] = {"session": sess["session"], "cut": {"turns": turns}}
        data["sessions"] = kept_sessions
        data.pop("handoff", None)
        if not kept_sessions and any(i.get("kind") == "assistant" for i in chat.items):
            fresh = int(data.get("fresh_at", 0) or 0)
            data["handoff"] = summary(chat.items[fresh:], who(chat.by), again=True)

    def rewind_undo(self, chat_id: str, undo_id: str) -> dict:
        """Undo, right after Edit from here: the conversation and the files come back."""
        from codoh.engine import checkpoints

        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        with chat.lock:
            undo = chat.data.get("undo") or {}
            if undo.get("id") != undo_id or chat.running or len(chat.items) != undo["kept"]:
                return {"ok": False, "error": "It can't be undone any more."}
            if undo.get("files_at"):
                try:
                    redo = f"{checkpoints.PREFIX}/{chat_id}/redo-{undo_id}"
                    if "files" in undo:
                        back = dict.fromkeys(undo["files"], undo["files_at"])
                        checkpoints.restore_files(chat.data["folder"], back, redo)
                    else:  # taken back by an earlier version: the whole folder was
                        checkpoints.restore(chat.data["folder"], undo["files_at"], redo)
                except checkpoints.CheckpointError as e:
                    return {"ok": False, "error": f"The files couldn't come back: {e}"}
            for item in undo["items"]:
                chat.items.append(item)
                chat.by_id[item["id"]] = item
            chat.data["sessions"] = undo["sessions"]
            chat.data["checkpoints"] = undo["checkpoints"]
            chat.data["fresh_at"] = undo.get("fresh_at", 0)
            if undo.get("handoff"):
                chat.data["handoff"] = undo["handoff"]
            else:
                chat.data.pop("handoff", None)
            chat.data.pop("undo", None)
            proc, chat.proc = chat.proc, None
            chat.bump()
            self._save(chat)
        if proc is not None:
            proc.close()
        return {"ok": True}

    def stop(self, chat_id: str) -> dict:
        chat = self._chat(chat_id)
        if chat is None or not chat.running:
            return {"ok": True}
        task = chat.data.get("cloud") or {}
        in_cloud = getattr(chat.proc, "place", "") == "cloud" and not chat.workers
        if in_cloud and task.get("agent") and not cloud.can_stop(task["agent"]):
            # never pretend: the task goes on there (Mark done ends Codoh's wait)
            return {"ok": False, "error": cloud.cant_stop_words(task["agent"]),
                    "url": task.get("url", "")}  # fmt: skip
        with chat.lock:
            workers = list(chat.workers.values())
            proc = chat.proc
            chat.user_stop = True  # not a soft steer: it stops for real
            if workers or proc is not None:
                chat.status = "Stopping"
                chat.bump()
        for worker in workers:
            wproc = worker.get("proc")
            if wproc is not None:
                wproc.interrupt()
        if proc is not None and not workers:
            proc.interrupt()
        return {"ok": True}

    def answer(self, chat_id: str, item_id: str, decision: str, answers=None) -> dict:
        """An approval card answered: "allow", "always" (for this chat) or "deny". A question
        card: "allow" with `answers` ({question: the option picked, or the user's words}), or
        "deny" to skip it."""
        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False}
        self.quiet.wrote(chat_id)
        with chat.lock:
            item = chat.by_id.get(item_id)
            if item is None or item.get("kind") != "approval" or item.get("state") != "waiting":
                return {"ok": False, "error": "That was already answered."}
            allow = decision in ("allow", "always")
            data = dict(chat.asked.pop(item.get("request_id"), None) or item.get("input") or {})
            if item.get("tool") == QUESTION and allow:
                answers = {str(k): str(v) for k, v in dict(answers or {}).items() if str(v)}
                if not answers:
                    return {"ok": False, "error": "Pick an answer first."}
                data["answers"] = item["answers"] = answers
            reply = None
            if item.get("by_text"):  # asked in its reply (story 250): the answer is a message
                item["state"] = "allowed" if allow else "denied"
                chat.bump(item)
                self._save(chat)
                reply = codoh_questions.answer_message(answers) if allow else ""
            else:  # taken now, so a second answer finds it answered
                item["state"] = "allowed" if allow else "denied"
                if decision == "always":
                    item["state"] = "always"
        if reply:
            sent = self.send(chat_id, reply)
            with chat.lock:  # the card shows the answers: the message itself stays hidden
                for said in reversed(chat.items):
                    if said.get("kind") == "user" and said.get("text") == reply:
                        said["answer_to"] = item_id
                        chat.bump(said)
                        break
                self._save(chat)
            return sent
        if reply is not None:
            return {"ok": True}
        with chat.lock:
            worker = chat.workers.get(item.get("section") or "")
            if worker is not None:
                header = chat.by_id.get(item.get("section") or "")
                if header is not None:
                    header["worker_status"] = "Working" if allow else "Thinking"
                    chat.bump(header)
                self._refresh_workers_status(chat)
                agent = worker.get("proc")
            else:
                chat.status = "Working" if allow else "Thinking"
                agent = chat.proc
            note = "The user skipped the question." if item.get("tool") == QUESTION else ""
            notes = self._card_notes(chat, item, allow)
            if notes and not allow:
                note = f"{note} {notes}".strip()
            chat.bump(item)
        if agent is not None:
            agent.answer(
                item["request_id"],
                allow,
                data=data,
                rules=item.get("suggestions") if decision == "always" else None,
                note=note,
            )
        return {"ok": True}

    def _card_notes(self, chat: Chat, card: dict, allow: bool) -> str:
        """Messages written while an approval waited joined its card (story 240). Denied: they
        go with the answer, as its reason. Allowed: they're added to the task at the next safe
        point (after the tool's result)."""
        ids = [i for i in card.get("notes") or [] if i in chat.by_id]
        if not ids:
            return ""
        card["notes_sent"] = "deny" if not allow else "allow"
        said = []
        for item_id in ids:
            user = chat.by_id[item_id]
            if allow:
                self._mark(chat, user, "pending")
                if item_id not in chat.steers:
                    chat.steers.append(item_id)
            else:
                said.append(f"«{user.get('text', '')}»")
                self._mark(chat, user, "delivered")
                chat.turn_steers.append(item_id)
        return f"The user added: {' '.join(said)}" if said else ""

    def _mode_allows(self, mode: str, tool: str) -> bool:
        """The chat's mode answers this approval by itself (Claude Code asked anyway: it
        couldn't switch to the mode, or it asks for what the mode allows)."""
        if tool in DECISIONS:
            return False
        if mode == "full" and self._allowed(mode) == "full":
            return True
        return mode in ("auto_edit", "full") and cards.kind_of(tool) in ("edit", "write")

    # ----- one task, several agents (codoh/steps.py) -----

    def _plan(
        self,
        chat: Chat,
        text: str,
        by_voice: bool,
        by_phone: bool,
        attachments: list[dict] | None = None,
        ai_decision: tuple[str, list[dict] | None] | None = None,
    ) -> dict | None:
        """A message for several models becomes steps: their plan card, or (by voice, from the
        phone, or with codoh_steps_at_once) the first step right away. None: it isn't one."""
        if ai_decision is not None:
            mode, found = ai_decision
            if mode == "single":
                return None
        else:
            groups = self._ready_groups()  # the chat's own account first, then the user's order
            groups.sort(key=lambda g: g["account"] != chat.data["account"])
            own = self._model_entry(f"{chat.data['account']}:{chat.data.get('model') or ''}")
            found = runs.parse(text, groups, own)  # "you" is this chat's model (story 212)
        if not found:
            return None
        if not Path(chat.data["folder"]).is_dir():
            return {"ok": False, "error": FOLDER_GONE}
        chat.voice, chat.phone = by_voice, by_phone
        user_fields = {"text": text}
        if attachments:
            user_fields["attachments"] = [
                {k: a.get(k) for k in ("id", "name", "rel", "kind", "size")} for a in attachments
            ]
        chat.add("user", **user_fields)
        self._name_first(chat, text)
        run = {"goal": text, "state": "planned", "current": 0,
               "mode": chat.data.get("mode", DEFAULT_MODE), "started": 0.0,
               "attachments": list(attachments or []),
               "steps": [{**step, "state": "waiting", "answer": "", "error": "", "item": "",
                          "seconds": 0.0, "started": 0.0} for step in found]}  # fmt: skip
        card = chat.add("steps", run=run)
        chat.data["run"] = card["id"]
        self._save(chat)
        log.info("Codoh: %d steps planned in %s", len(found), Path(chat.data["folder"]).name)
        at_once = _cfg_steps_at_once(self.cfg) or by_voice or by_phone
        if at_once and all(step["model"] for step in run["steps"]):
            return self._start_run(chat, run)
        return {"ok": True, "rev": chat.rev, "steps": True}

    def _set_aside(self, chat: Chat) -> None:
        """A new message while steps wait for the user (to be run, or after a step failed):
        they're let go, and the message is the user's next request."""
        run = chat.run
        if run is None or run["state"] not in ("planned", "failed"):
            return
        run["state"] = "cancelled" if run["state"] == "planned" else "stopped"
        self._restore_mode(chat, run)
        self._bump_card(chat)

    def steps_edit(self, chat_id: str, n: int, changes: dict) -> dict:
        """A step of the plan card changed before it runs (or after it failed): its model
        ("claude:opus"), effort ("": the model's own default), task, kind, or `remove`. `member`:
        which of a discussion's models the model or effort is for."""
        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        changes = changes or {}
        with chat.lock:
            run = chat.run
            if run is None or run["state"] not in ("planned", "failed", "stopped"):
                return {"ok": False, "error": STEPS_GONE}
            steps = run["steps"]
            if not 0 <= n < len(steps) or steps[n]["state"] in ("done", "running"):
                return {"ok": False, "error": STEPS_GONE}
            step = steps[n]
            member, talkers = changes.get("member"), step.get("with") or []
            one = isinstance(member, int) and 0 <= member < len(talkers)  # a discussion's model
            if "model" in changes:
                found = self._model_entry(str(changes["model"] or ""))
                if found is None:
                    return {"ok": False, "error": NOT_READY}
                if one:
                    if "effort" in talkers[member]:
                        found["effort"] = talkers[member]["effort"]
                    talkers[member] = found
                    step["model"] = talkers[0]
                else:
                    step["model"], step["choices"] = found, []
            if changes.get("effort") in ("", *EFFORTS):
                (talkers[member] if one else step)["effort"] = changes["effort"]
                if one:
                    step["model"] = talkers[0]
            if "task" in changes:
                task = " ".join(str(changes["task"] or "").split())[: runs.TASK_CHARS]
                if not task:
                    return {"ok": False, "error": "Say what this step should do."}
                step["task"] = task
            if changes.get("kind") in runs.KINDS:
                step["kind"] = changes["kind"]
            if changes.get("parallel_first") and run["state"] == "planned":
                talkers = list(step.get("with") or [])
                if len(talkers) >= 2 and len(steps) + len(talkers) <= runs.MAX_STEPS:
                    base_stage = int(step.get("stage", n))
                    for later in steps[n:]:
                        later["stage"] = int(later.get("stage", base_stage)) + 1
                    prep = [
                        {
                            "model": dict(m),
                            "asked": "",
                            "choices": [],
                            "task": step["task"],
                            "kind": runs.PLAN,
                            "stage": base_stage,
                            "parallel": True,
                            "state": "waiting",
                            "item": "",
                            "answer": "",
                            "error": "",
                            "started": 0.0,
                            "seconds": 0.0,
                            **({"effort": m["effort"]} if "effort" in m else {}),
                        }
                        for m in talkers
                    ]
                    step["parallel"] = False
                    step["rounds"] = min(int(step.get("rounds") or runs.ROUNDS), 2)
                    steps[n:n] = prep
            if (
                "parallel" in changes
                and run["state"] == "planned"
                and n > 0
                and not step.get("with")
            ):
                if changes["parallel"]:
                    step["stage"] = steps[n - 1].get("stage", n - 1)
                else:
                    step["stage"] = steps[n - 1].get("stage", n - 1) + 1
                    for later in steps[n + 1 :]:
                        if later.get("stage", 0) >= step["stage"]:
                            later["stage"] = later.get("stage", 0) + 1
                counts_by_stage: dict[int, int] = {}
                for s in steps:
                    st = int(s.get("stage", 0))
                    counts_by_stage[st] = counts_by_stage.get(st, 0) + 1
                for s in steps:
                    s["parallel"] = counts_by_stage.get(int(s.get("stage", 0)), 1) > 1
            if changes.get("remove"):
                if run["state"] != "planned" or len(steps) <= 2:
                    return {"ok": False, "error": ONE_STEP}
                steps.pop(n)
            self._bump_card(chat)
            self._save(chat)
            return {"ok": True, "rev": chat.rev}

    @_stays
    def steps_action(self, chat_id: str, action: str) -> dict:
        """The plan card's and a step's buttons: run, cancel, retry (also continue a stopped
        run), skip, stop."""
        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        with chat.lock:
            run = chat.run
            if run is None:
                return {"ok": False, "error": STEPS_GONE}
            state = run["state"]
            if action in ("stop", "skip") and chat.running and (chat.section or chat.workers):
                run["skip"] = action == "skip"  # the step stops, and the next one begins
                stopping = self.stop(chat_id)
                if not stopping.get("ok"):
                    run["skip"] = False
                return stopping
            if chat.running:
                return {"ok": False, "error": BUSY}
            if action == "run" and state == "planned":
                missing = next((i for i, s in enumerate(run["steps"]) if not s["model"]), None)
                if missing is not None:
                    return {"ok": False, "error": STEP_NEEDS_MODEL.format(n=missing + 1)}
                return self._start_run(chat, run)
            if action == "cancel" and state == "planned":
                run["state"] = "cancelled"
                self._bump_card(chat)
                self._save(chat)
                return {"ok": True, "rev": chat.rev}
            if action == "single" and state == "planned":
                run["state"] = "cancelled"
                self._bump_card(chat)
                self._save(chat)
                return self._run(chat, run["goal"], attachments=run.get("attachments"))
            if state not in ("failed", "stopped"):
                return {"ok": False, "error": STEPS_GONE}
            n = run["current"]
            if action == "retry":
                return self._go(chat, run, n)
            if action == "skip":
                run["steps"][n]["state"] = "skipped"
                header = chat.by_id.get(run["steps"][n].get("item", ""))
                if header is not None:
                    header["state"] = "skipped"
                    chat.bump(header)
                after = self._next_step(run, n)
                if after is None:
                    self._finish_run(chat, run)
                    return {"ok": True, "rev": chat.rev}
                return self._go(chat, run, after)
            if action == "stop":
                run["state"] = "stopped"
                self._no_wait(chat)
                self._restore_mode(chat, run)
                self._bump_card(chat)
                self._save(chat)
                return {"ok": True, "rev": chat.rev}
            return {"ok": False, "error": STEPS_GONE}

    def _start_run(self, chat: Chat, run: dict) -> dict:
        run["started"] = self._now()
        return self._go(chat, run, 0)

    @staticmethod
    def _stage_indices(run: dict, start_n: int) -> list[int]:
        """All waiting steps sharing the stage of `start_n` (or just `[start_n]` for sequential
        or retried steps)."""
        steps = run["steps"]
        step = steps[start_n]
        if step.get("with") or not step.get("parallel") or "stage" not in step:
            return [start_n]
        target_stage = step["stage"]
        peers = [
            i
            for i, s in enumerate(steps)
            if s.get("stage") == target_stage and s.get("state") in ("waiting", "failed", "stopped")
        ]
        return peers if len(peers) >= 2 else [start_n]

    def _go(self, chat: Chat, run: dict, n: int) -> dict:
        """Step `n` (or its whole parallel stage) starts."""
        chat.paused = False  # what waits in the queue goes to the steps
        indices = self._stage_indices(run, n)
        if len(indices) >= 2:
            return self._start_parallel_stage(chat, run, indices)
        text = self._step_begin(chat, run, n)
        if text is None:
            step = run["steps"][n]
            return {"ok": False, "error": step.get("error") or NOT_READY}
        return self._run(chat, text, join=False, attachments=run.get("attachments"))

    def _start_parallel_stage(self, chat: Chat, run: dict, indices: list[int]) -> dict:
        """Launch 2+ steps concurrently as independent agent workers in the same stage."""
        from codoh.engine import attachments as codoh_attachments

        folder = Path(chat.data["folder"])
        if not folder.is_dir():
            run["current"] = indices[0]
            self._step_failed(chat, run, FOLDER_GONE)
            return {"ok": False, "error": FOLDER_GONE}

        now = self._now()
        self._no_wait(chat)
        stage_id = int(run["steps"][indices[0]].get("stage", 0))
        changes = self._changes_text(folder) if stage_id > 0 else ""
        run["current"], run["state"] = indices[0], "running"
        chat.section = ""
        chat.running = True
        if not chat.workers:  # else one of them starts again, on another plan
            chat.started = now
        chat.status = f"{len(indices)} agents working"

        to_launch: list[tuple[str, dict, str, list[dict]]] = []
        errors: list[tuple[int, str]] = []
        ready_accounts = self.accounts()

        for idx in indices:
            step = run["steps"][idx]
            model = step["model"]
            name = runs.step_name(step)
            mode = step.get("mode") or (
                run["mode"]
                if run.get("mode_override")
                else ("plan" if step["kind"] in runs.READ_ONLY else run["mode"])
            )
            effort = self._step_effort(chat, run, step)
            header = chat.add(
                "step",
                n=idx + 1,
                of=len(run["steps"]),
                kind_of=step["kind"],
                task=step["task"],
                state="running",
                started=now,
                seconds=0.0,
                summary="",
                error="",
                name=name,
                run_id=chat.data.get("run") or "",
                stage=stage_id,
                parallel=True,
                mode=mode,
                effort=effort,
                worker_status="Starting",
                round=0,
                rounds=0,
                by={"agent": model["agent"], "account": model["account"], "model": model["model"]},
            )
            step.update(state="running", item=header["id"], started=now, answer="", error="",
                        limit="")  # fmt: skip
            ready = ready_accounts.get(model["account"]) or {}
            if not ready.get("ready"):
                msg = ready.get("why") or NOT_READY
                step.update(state="failed", error=msg)
                header.update(state="failed", error=msg, worker_status="Failed")
                errors.append((idx, msg))
                continue
            prompt_raw = runs.handoff(run["goal"], run["steps"], idx, changes)
            try:
                prompt_raw, used = self.secrets.resolve(prompt_raw)
                self._keep_secrets(chat, used)
            except RuntimeError as e:
                log.info("Codoh: a step's secret isn't there: %s", e)
            prompt_text, images = codoh_attachments.prepare_prompt(
                prompt_raw, run.get("attachments")
            )
            sec_id = header["id"]
            on_ev = lambda ev, sec=sec_id: self._on_worker_event(chat, sec, ev)  # noqa: E731
            step_target = chat.execution_target(step.get("target"))
            try:
                proc = self._spawn_worker_agent(
                    chat, model, mode, on_ev, effort=effort, target=step_target
                )
            except RuntimeError as e:
                step.update(state="failed", error=str(e))
                header.update(state="failed", error=str(e), worker_status="Failed")
                errors.append((idx, str(e)))
                continue
            worker = {
                "n": idx,
                "section": sec_id,
                "proc": proc,
                "writing": None,
                "tools": {},
                "mode": mode,
                "effort": effort,
                "model": model,
                "target": step_target.to_dict(),
                "by": {
                    "agent": model["agent"],
                    "account": model["account"],
                    "model": model["model"],
                },
                "started": now,
            }
            chat.workers[sec_id] = worker
            to_launch.append((sec_id, worker, prompt_text, images))

        self._bump_card(chat)
        self._save(chat)

        if not to_launch and not chat.workers:
            first_idx, first_err = errors[0] if errors else (indices[0], NOT_READY)
            run["current"] = first_idx
            self._step_failed(chat, run, first_err)
            return {"ok": False, "error": first_err}

        for sec_id, worker, prompt_text, images in to_launch:
            try:
                header = chat.by_id.get(sec_id)
                if header is not None:
                    header["worker_status"] = "Thinking"
                    chat.bump(header)
                if images:
                    worker["proc"].send(prompt_text, images=images)
                else:
                    worker["proc"].send(prompt_text)
            except RuntimeError as e:
                self._on_worker_event(chat, sec_id, {"type": "done", "ok": False, "error": str(e)})
        self._refresh_workers_status(chat)
        log.info("Codoh: started %d parallel agents in stage %d", len(to_launch), stage_id + 1)
        return {"ok": True, "rev": chat.rev}

    def _refresh_workers_status(self, chat: Chat) -> None:
        if not chat.workers:
            return
        waiting = any(
            i.get("kind") == "approval"
            and i.get("state") == "waiting"
            and i.get("section") in chat.workers
            for i in chat.items
        )
        if waiting:
            chat.status = "Waiting for you"
        else:
            count = len(chat.workers)
            chat.status = f"{count} agents working" if count > 1 else "1 agent finishing"
        chat.bump()

    def _on_worker_event(self, chat: Chat, section_id: str, event: dict) -> None:
        kind = event.get("type")
        allowed = None
        refused = None
        proc_for_reply = None
        proc_to_close = None
        queued_send = None
        told = ""  # what the user wrote for this agent: its step goes on with it
        said = ""
        advance_to: int | None = None
        with chat.lock:
            worker = chat.workers.get(section_id)
            run = chat.run
            if worker is None or run is None:
                return
            header = chat.by_id.get(section_id) or {}
            by = worker["by"]
            if kind == "tokens":
                self._count_tokens(chat, event, by)
                return
            if kind in ("ready", "session", "commands", "context", "compacted"):
                return
            if kind == "note":
                chat.add("note", text=str(event.get("text") or ""), section=section_id)
                return
            if kind == "status":
                header["worker_status"] = (
                    event.get("text") or header.get("worker_status") or "Working"
                )
                chat.bump(header)
                return
            if kind == "withdrawn":
                if self._withdraw(chat, str(event.get("id") or ""), section_id):
                    header["worker_status"] = "Working"
                    chat.bump(header)
                    self._refresh_workers_status(chat)
                return
            event = self._no_secrets(chat, event)
            if kind == "text":
                item = chat.by_id.get(worker["writing"] or "")
                if item is None:
                    item = chat.add("assistant", text="", section=section_id, by=by)
                    worker["writing"] = item["id"]
                item["text"] = self.secrets.redact(item["text"] + event.get("delta", ""))
                header["worker_status"] = "Writing"
                chat.bump(item)
                chat.bump(header)
                return
            if kind == "tool":
                worker["writing"] = None
                found = cards.card(
                    event.get("name", ""), event.get("input") or {}, Path(chat.data["folder"])
                )
                found["kind_of"] = found.pop("kind")
                task = chat.by_id.get(worker["tools"].get(event.get("parent") or "", ""))
                if task is not None:
                    found["under"] = task["id"]
                item = chat.add("tool", section=section_id, by=by, **found)
                worker["tools"][event.get("id", "")] = item["id"]
                self._step_began(chat, item)
                self._watch_commands()
                doing = DOING.get(item["kind_of"], "Working")
                header["worker_status"] = f"{doing} {item['title']}".strip()[:60]
                if task is not None:
                    task["steps"] = int(task.get("steps") or 0) + 1
                    task["doing"] = f"{doing} {item['title']}".strip()[:80]
                    chat.bump(task)
                chat.bump(header)
                return
            if kind == "tool_result":
                item = chat.by_id.get(worker["tools"].get(event.get("id", ""), ""))
                if item is not None:
                    kind_of = item.pop("kind_of", "")
                    item["kind"] = kind_of
                    cards.finish(
                        item,
                        event.get("ok", True),
                        event.get("output", ""),
                        event.get("result"),
                        Path(chat.data["folder"]),
                    )
                    item["kind_of"], item["kind"] = item["kind"], "tool"
                    self._steps.ended(chat.data["id"], item["id"], item["ok"])
                    if item["kind_of"] == "task":
                        item["ended"] = time.time()
                    chat.bump(item)
                header["worker_status"] = "Thinking"
                chat.bump(header)
                return
            if kind == "approval" and event.get("tool") == "ExitPlanMode":
                plan = str((event.get("input") or {}).get("plan") or "").strip()
                if plan:
                    chat.add("assistant", text=plan, section=section_id, by=by)
                worker["writing"] = None
                refused = (event.get("id", ""), EXIT_PLAN)
                proc_for_reply = worker["proc"]
            elif kind == "approval" and self._mode_allows(worker["mode"], event.get("tool", "")):
                allowed = (event.get("id", ""), self._asked_input(chat, event))
                proc_for_reply = worker["proc"]
            elif kind == "approval":
                worker["writing"] = None
                if event.get("tool") == QUESTION:
                    found = {"kind": "question", "title": "", "detail": "", "diff": ""}
                else:
                    found = cards.card(
                        event.get("tool", ""), event.get("input") or {}, Path(chat.data["folder"])
                    )
                item = chat.add(
                    "approval",
                    section=section_id,
                    by=by,
                    request_id=event.get("id", ""),
                    tool=event.get("tool", ""),
                    kind_of=found["kind"],
                    title=found["title"],
                    detail=found["detail"],
                    diff=found["diff"],
                    description=event.get("description", ""),
                    input=event.get("input") or {},
                    suggestions=event.get("suggestions") or [],
                    state="waiting",
                )
                tool = chat.by_id.get(worker["tools"].get(event.get("tool_use_id", ""), ""))
                if tool is not None:
                    tool["status"] = "waiting"
                    chat.bump(tool)
                header["worker_status"] = "Waiting for you"
                chat.bump(header)
                chat.bump(item)
                self._refresh_workers_status(chat)
                from codoh.engine.voice import notice

                question = item.get("tool") == QUESTION
                said = notice("question" if question else "approval", "", item)
                self._team(chat, "waiting", said)
                if self._speaks_up(chat):
                    self._tell(said, still=lambda: item.get("state") == "waiting", chat=chat)
                return
            if kind == "done" and (told := self._told(chat, section_id, event)):
                worker["writing"] = None
                header["worker_status"] = "Thinking"
                chat.bump(header)
                self._save(chat)
            elif kind == "done":
                n = worker["n"]
                step = run["steps"][n]
                for item in chat.items:
                    if item.get("section") != section_id:
                        continue
                    if item.get("kind") == "approval" and item.get("state") == "waiting":
                        item["state"] = "expired"
                        chat.bump(item)
                    if item.get("kind") == "tool" and item.get("status") in ("running", "waiting"):
                        item["status"] = "stopped" if event.get("stopped") else "done"
                        chat.bump(item)
                step["seconds"] = round(self._now() - (step.get("started") or self._now()), 1)
                section_items = [i for i in chat.items if i.get("section") == section_id]
                answer = next(
                    (
                        i["text"]
                        for i in reversed(section_items)
                        if i.get("kind") == "assistant" and str(i.get("text", "")).strip()
                    ),
                    "",
                )
                moves = ""  # the account it goes on with, when its plan's limit ran out
                if event.get("limit") and not event.get("stopped"):
                    account = worker["model"]["account"]
                    self._rest(account, event)
                    moves = self._next_account(account) or ""
                if event.get("stopped"):
                    step.update(state="stopped", answer=answer)
                    header.update(state="stopped", seconds=step["seconds"], worker_status="Stopped")
                elif moves:
                    chat.add("note", text=self._moved_text(account, moves))
                    step.update(state="moved", model={
                        "account": moves, "agent": agent_for(moves), "model": "",
                        "name": ACCOUNTS.get(moves, moves)})  # fmt: skip
                    header.update(state="moved", seconds=step["seconds"], worker_status="Moved on")
                elif event.get("error") or event.get("limit"):
                    err = event.get("error") or LIMIT_STAYS
                    step.update(state="failed", error=err, answer=answer)
                    step["limit"] = worker["model"]["account"] if event.get("limit") else ""
                    header.update(
                        state="failed", error=err, seconds=step["seconds"], worker_status="Failed"
                    )
                else:
                    self._worked(worker["model"]["account"], step.get("started") or 0.0)
                    chat.data.pop("reset_tries", None)
                    step.update(state="done", answer=answer)
                    header.update(
                        state="done",
                        seconds=step["seconds"],
                        summary=runs.folded(step, section_items),
                        worker_status="Done",
                    )
                chat.workers.pop(section_id, None)
                proc_to_close = worker.get("proc")
                self._bump_card(chat, header)

                if moves:  # the same step again, next to the others that still work
                    self._start_parallel_stage(chat, run, [n])
                elif chat.workers:
                    self._refresh_workers_status(chat)
                    self._save(chat)
                else:
                    # Entire parallel stage finished!
                    stage_id = step.get("stage")
                    stage_steps = [
                        (i, s) for i, s in enumerate(run["steps"]) if s.get("stage") == stage_id
                    ]
                    if run.pop("skip", False):
                        self._skip_stopped(chat, stage_steps)
                    if any(s["state"] == "stopped" for _, s in stage_steps):
                        chat.running, chat.status, chat.section = False, "", ""
                        run["state"] = "stopped"
                        self._restore_mode(chat, run)
                        chat.add("note", text="Stopped.")
                        queued_send = self._after_run(chat, run)
                        self._bump_card(chat)
                        self._save(chat)
                    elif any(s["state"] == "failed" for _, s in stage_steps):
                        failed_i, failed_s = next(
                            (i, s) for i, s in stage_steps if s["state"] == "failed"
                        )
                        run["current"] = failed_i
                        chat.running, chat.status, chat.section = False, "", ""
                        run["state"] = "failed"
                        self._queue_waits(chat)
                        self._restore_mode(chat, run)
                        self._bump_card(chat)
                        used_up = [s["limit"] for _, s in stage_steps if s.get("limit")]
                        if used_up:
                            self._wait_for_reset(chat, used_up[0], steps=True)
                        self._save(chat)
                        said = self._finished(chat, {"error": failed_s.get("error")})
                    else:
                        after = next(
                            (i for i, s in enumerate(run["steps"]) if s.get("state") == "waiting"),
                            None,
                        )
                        if after is None:
                            chat.running, chat.status = False, ""
                            self._finish_run(chat, run)
                            queued_send = self._after_run(chat, run)
                            if queued_send is None:
                                said = self._finished(chat, {})
                        else:
                            advance_to = after
        if told:
            try:
                worker["proc"].send(told)
            except RuntimeError as e:
                self._on_worker_event(chat, section_id, {"type": "done", "error": str(e)})
        if allowed is not None and proc_for_reply is not None:
            proc_for_reply.answer(allowed[0], True, data=allowed[1])
        if refused is not None and proc_for_reply is not None:
            proc_for_reply.answer(refused[0], False, note=refused[1])
        if proc_to_close is not None:
            try:
                proc_to_close.close()
            except Exception:
                pass
        if said and kind == "done":
            self._tell_done(said, chat)
        if queued_send is not None:
            self._send_entry(chat, queued_send)
        if advance_to is not None:
            with chat.lock:
                if chat.run is not None:  # stopped and put away in between
                    self._go(chat, chat.run, advance_to)

    def _told(self, chat: Chat, section_id: str, event: dict) -> str:
        """What the user wrote for one of the agents side by side ("tell Astra to also check
        the tests"), when its reply ended well: out of the queue, and into its step."""
        mine = [q for q in chat.queue if q.get("step") == section_id]
        if not mine or event.get("stopped") or event.get("error") or event.get("limit"):
            return ""
        chat.queue = [q for q in chat.queue if q not in mine]
        for entry in mine:
            chat.add("user", text=entry["text"], section=section_id)
        return "\n\n".join(q["text"] for q in mine)

    def _skip_stopped(self, chat: Chat, stage_steps: list[tuple[int, dict]]) -> None:
        """Skip on steps that ran side by side: those it stopped are skipped, and the run goes
        on after them."""
        stopped = [(i, s) for i, s in stage_steps if s["state"] == "stopped"]
        if not stopped:
            return
        for _, step in stopped:
            step["state"] = "skipped"
            header = chat.by_id.get(step.get("item", ""))
            if header is not None:
                header.update(state="skipped", worker_status="Skipped")
                chat.bump(header)
        numbers = [str(i + 1) for i, _ in stopped]
        many = f"steps {', '.join(numbers[:-1])} and {numbers[-1]}"
        chat.add("note", text=f"Skipped {many if len(numbers) > 1 else f'step {numbers[0]}'}.")

    @staticmethod
    def _next_step(run: dict, n: int) -> int | None:
        return next((i for i in range(n + 1, len(run["steps"]))
                     if run["steps"][i]["state"] == "waiting"), None)  # fmt: skip

    def _step_begin(self, chat: Chat, run: dict, n: int) -> str | None:
        """Step `n` begins: its header, its model, its access. Returns what it's told (None:
        its account isn't ready, and the step failed)."""
        step = run["steps"][n]
        model = step["model"]
        now = self._now()
        before = chat.by_id.get(step.get("item", ""))  # this step's header of a try before
        run["current"], run["state"] = n, "running"
        chat.section = ""  # the header isn't under the step before
        talkers = step.get("with") or []
        name = " & ".join(t["name"] for t in talkers) if talkers else model["name"]
        mode = step.get("mode") or (
            run["mode"]
            if run.get("mode_override")
            else ("plan" if step["kind"] in runs.READ_ONLY else run["mode"])
        )
        effort = self._step_effort(chat, run, step, talkers[0] if talkers else None)
        header = chat.add("step", n=n + 1, of=len(run["steps"]), kind_of=step["kind"],
                          task=step["task"], state="running", started=now, seconds=0.0,
                          summary="", error="", name=name, mode=mode, effort=effort,
                          round=1 if talkers else 0,
                          rounds=step.get("rounds", 0) if talkers else 0,
                          by={"agent": model["agent"], "account": model["account"],
                              "model": model["model"]})  # fmt: skip
        step.update(state="running", item=header["id"], started=now, answer="", error="")
        chat.section = header["id"]
        if before is not None:
            chat.bump(before)  # its buttons go: they're the new header's now
        if not Path(chat.data["folder"]).is_dir():  # moved or deleted during the run
            self._step_failed(chat, run, FOLDER_GONE)
            return None
        ready = self.accounts().get(model["account"]) or {}
        if not ready.get("ready"):
            self._step_failed(chat, run, ready.get("why") or NOT_READY)
            return None
        self._switch_to(chat, model)
        if chat.data.get("mode") != mode:
            chat.data["mode"] = mode
            if chat.proc is not None:
                chat.proc.set_mode(self._allowed(mode))
        self._use_effort(chat, run, effort)
        changes = self._changes_text(Path(chat.data["folder"])) if n else ""
        self._bump_card(chat)
        self._save(chat)
        log.info("Codoh: step %d of %d with %s", n + 1, len(run["steps"]), name)
        if talkers:  # a discussion: its first turn
            step.update(talk=[], turn=0, phase="talk", in_row=0, changes=changes)
            return self._turn(chat, run, n)
        return runs.handoff(run["goal"], run["steps"], n, changes)

    def _turn(self, chat: Chat, run: dict, n: int) -> str | None:
        """A discussion's next turn (or its final plan): that model's agent, what it's told."""
        step = run["steps"][n]
        talkers = step["with"]
        speaker = 0 if step.get("phase") == "final" else step["turn"] % len(talkers)
        model = talkers[speaker]
        if not Path(chat.data["folder"]).is_dir():  # moved or deleted during the run
            self._step_failed(chat, run, FOLDER_GONE)
            return None
        ready = self.accounts().get(model["account"]) or {}
        if not ready.get("ready"):
            self._step_failed(chat, run, ready.get("why") or NOT_READY)
            return None
        self._switch_to(chat, model)
        turn_mode = step.get("mode") or (run["mode"] if run.get("mode_override") else "plan")
        if chat.data.get("mode") != turn_mode:
            chat.data["mode"] = turn_mode
            if chat.proc is not None:
                chat.proc.set_mode(self._allowed(turn_mode))
        effort = self._step_effort(chat, run, step, model)
        self._use_effort(chat, run, effort)
        step["turn_from"] = len(chat.items)
        header = chat.by_id.get(step.get("item", ""))
        if header is not None:
            header["round"] = min(step["turn"] // len(talkers) + 1, step["rounds"])
            header["speaker"] = "final" if step.get("phase") == "final" else model["name"]
            header["effort"] = effort
            chat.bump(header)
        self._bump_card(chat)
        return runs.turn_text(run["goal"], run["steps"], n, speaker, step.get("changes", ""))

    def _turn_done(self, chat: Chat, run: dict, n: int, header: dict) -> str | tuple | None:
        """A discussion's turn ended: AGREED or not, what the user wrote in meanwhile, and the
        next turn; after the final plan, the next step."""
        step = run["steps"][n]
        talkers = step["with"]
        said = [i for i in chat.items[step.get("turn_from", 0):]
                if i.get("kind") == "assistant" and i.get("section") == step.get("item")
                and str(i.get("text", "")).strip()]  # fmt: skip
        text = "\n\n".join(i["text"].strip() for i in said)
        if step.get("phase") == "final":
            names = " & ".join(t["name"] for t in talkers)
            agreed = step.get("in_row", 0) >= len(talkers)
            step.update(state="done", answer=text)
            chat.section = ""  # the plan shows between the steps, also when the talk folds
            chat.add("plan", text=text or "(No plan came.)", agreed=agreed)
            turns = len([t for t in step["talk"] if not t.get("user")])
            summary = f"{names} {'agreed on a plan' if agreed else 'discussed it'}: {turns} turns"
            header.update(state="done", seconds=step["seconds"], summary=summary)
            return self._after_step(chat, run, n, header)
        speaker = talkers[step["turn"] % len(talkers)]
        yes, rest = runs.agreed(text)
        if yes and said:
            last = said[-1]
            last["text"] = runs.agreed(last["text"])[1] or last["text"]
            chat.bump(last)
            chat.add("note", text=f"{speaker['name']} agrees.")
        step["talk"].append({"name": speaker["name"], "text": rest, "agreed": yes})
        step["in_row"] = step.get("in_row", 0) + 1 if yes else 0
        while chat.queue:  # the user wrote in: it goes into the next turn, as theirs
            entry = chat.queue.pop(0)
            typed = entry["text"]
            chat.add("user", text=typed)
            step["talk"].append({"name": "The user", "text": typed, "user": True})
            step["in_row"] = 0
        step["turn"] += 1
        if step["in_row"] >= len(talkers) or step["turn"] >= step["rounds"] * len(talkers):
            step["phase"] = "final"
        self._save(chat)
        told = self._turn(chat, run, n)
        return self._with_files(run, told) if step["turn"] < len(talkers) else told

    def _switch_to(self, chat: Chat, model: dict) -> None:
        """The chat goes on with a step's model, without a summary (the handoff has it)."""
        data = chat.data
        if model["account"] != data["account"] or model["agent"] != data["agent"]:
            if chat.proc is not None:
                chat.proc.close()
                chat.proc = None
            data["sessions"].setdefault(chat.key, {})["upto"] = len(chat.items)
            data["agent"], data["account"] = model["agent"], model["account"]
        if model["model"] != data.get("model", ""):
            data["model"] = model["model"]
            if chat.proc is not None:
                chat.proc.set_model(model["model"])
        data.pop("handoff", None)

    def _model_entry(self, value: str) -> dict | None:
        """ "claude:opus" as a step's model: {account, agent, model, name}, if it's ready."""
        account, _, model = value.partition(":")
        for group in self._ready_groups():
            if group["account"] != account:
                continue
            if not model:
                return {"account": account, "agent": agent_for(account), "model": "",
                        "name": ACCOUNTS.get(account, account)}  # fmt: skip
            for found in group.get("models") or []:
                if found.get("id") == model:
                    return {"account": account, "agent": found.get("agent") or group["agent"],
                            "model": model, "name": found.get("name") or model}  # fmt: skip
        return None

    def _changes_text(self, folder: Path) -> str:
        """What changed in the folder (git's list, then the diffs), for the next step."""
        try:
            changed = self._git.changes(folder)
        except Exception:
            changed = None
        if not changed:
            return ""
        lines = [f"{c['path']} (+{c.get('added', 0)} -{c.get('removed', 0)})" for c in changed]
        text, total = ["\n".join(lines[:40])], 0
        for change in changed[:12]:
            try:
                diff = self._git.diff(folder, change["path"])
            except Exception:
                continue
            total += len(diff)
            text.append(diff)
            if total > runs.DIFF_CHARS:
                break
        return "\n\n".join(t for t in text if t)

    @staticmethod
    def _with_files(run: dict, text: str | None) -> tuple | None:
        """What a step is told, with the files the request came with: another agent does it, and
        it hasn't seen them."""
        return None if text is None else (text, run.get("attachments"))

    def _step_done(self, chat: Chat, event: dict) -> str | tuple | None:
        """A step's reply ended. Returns what to send next: what was typed meanwhile (to the
        same step), or the next step's handoff. None: the run ended, failed or stopped."""
        run = chat.run
        n = run["current"]
        step = run["steps"][n]
        header = chat.by_id.get(step.get("item", "")) or {}
        self._settle(chat, event)
        step["seconds"] = round(self._now() - (step.get("started") or self._now()), 1)
        skip = run.pop("skip", False)
        if event.get("stopped") and skip:
            step["state"] = header["state"] = "skipped"
            chat.section = ""
            chat.add("note", text=f"Skipped step {n + 1}.")
            self._bump_card(chat, header)
            return self._go_on(chat, run, n)
        if event.get("stopped"):
            step["state"] = header["state"] = "stopped"
            run["state"] = "stopped"
            chat.section = ""
            self._restore_mode(chat, run)
            chat.add("note", text="Stopped.")
            self._bump_card(chat, header)
            self._save(chat)
            return None
        if event.get("limit"):
            account = chat.data["account"]
            target = self._limit_reached(chat, event)
            if target is not None:  # the step starts again on the next account (167)
                step["state"] = header["state"] = "moved"
                chat.add("note", text=self._moved_text(account, target))
                step["model"] = {"account": target, "agent": agent_for(target), "model": "",
                                 "name": ACCOUNTS.get(target, target)}  # fmt: skip
                return self._with_files(run, self._step_begin(chat, run, n))
        if event.get("error") or event.get("limit"):
            self._step_failed(chat, run, event.get("error") or LIMIT_STAYS)
            if event.get("limit") and self._wait_for_reset(chat, chat.data["account"], steps=True):
                self._save(chat)
            return None
        if step.get("with"):
            return self._turn_done(chat, run, n, header)
        queued = self._next_queued(chat)
        if queued is not None:
            return queued  # typed while the step ran: it goes to the same step
        section = [i for i in chat.items if i.get("section") == step.get("item")]
        answer = next(
            (
                i["text"]
                for i in reversed(section)
                if i.get("kind") == "assistant" and str(i.get("text", "")).strip()
            ),
            "",
        )
        step.update(state="done", answer=answer)  # fmt: skip
        header.update(state="done", seconds=step["seconds"], summary=runs.folded(step, section))
        return self._after_step(chat, run, n, header)

    def _after_step(self, chat: Chat, run: dict, n: int, header: dict):
        """A step is done: the run goes on."""
        self._worked(chat.data["account"], run["steps"][n].get("started") or 0.0)
        chat.data.pop("reset_tries", None)
        self._bump_card(chat, header)
        return self._go_on(chat, run, n)

    def _go_on(self, chat: Chat, run: dict, n: int):
        """After step `n`: the next one begins (its handoff, or launches a parallel stage), or
        the run ends (None)."""
        after = self._next_step(run, n)
        if after is None:
            self._finish_run(chat, run)
            return None
        indices = self._stage_indices(run, after)
        if len(indices) >= 2:
            self._start_parallel_stage(chat, run, indices)
            return None
        return self._with_files(run, self._step_begin(chat, run, after))

    def _step_failed(self, chat: Chat, run: dict, error: str) -> None:
        """The step couldn't go on: its header offers Retry, another model, Skip or Stop."""
        step = run["steps"][run["current"]]
        step["state"], step["error"] = "failed", str(error)
        run["state"] = "failed"
        header = chat.by_id.get(step.get("item", ""))
        if header is not None:
            header.update(state="failed", error=str(error))
        chat.running, chat.status, chat.section = False, "", ""
        self._queue_waits(chat)
        self._restore_mode(chat, run)
        self._bump_card(chat, header)
        self._save(chat)
        log.info("Codoh: step %d failed: %s", run["current"] + 1, str(error)[:200])

    def _finish_run(self, chat: Chat, run: dict) -> None:
        run["state"] = "done"
        chat.section = ""
        self._restore_mode(chat, run)
        seconds = round(self._now() - (run.get("started") or self._now()), 1)
        chat.add("done", seconds=seconds, steps=sum(s["state"] == "done" for s in run["steps"]))
        self._bump_card(chat)
        self._save(chat)

    @staticmethod
    def _step_effort(chat: Chat, run: dict, step: dict, talker: dict | None = None) -> str:
        """How hard a step (or one of a discussion's models) thinks: as picked for it, else as
        the chat does."""
        for picked in (talker or {}, step):
            if "effort" in picked:
                return picked["effort"]
        return run["effort_before"] if "effort_before" in run else chat.data.get("effort", "")

    @staticmethod
    def _use_effort(chat: Chat, run: dict | None, effort: str) -> None:
        """This effort from now on, until the steps are over (_restore_mode). It's the chat's
        meanwhile: an agent that only starts now takes it from there."""
        own = chat.data.get("effort", "")
        if effort == own:
            return
        if run is not None:
            run.setdefault("effort_before", own)
        chat.data["effort"] = effort
        if chat.proc is not None:
            chat.proc.set_effort(effort)

    def _restore_mode(self, chat: Chat, run: dict) -> None:
        """The chat's own mode and effort again (read-only steps ran in plan mode)."""
        if "effort_before" in run:
            self._use_effort(chat, None, run.pop("effort_before"))
        mode = run.get("mode") or DEFAULT_MODE
        if chat.data.get("mode") != mode:
            chat.data["mode"] = mode
            if chat.proc is not None:
                chat.proc.set_mode(self._allowed(mode))

    def _bump_card(self, chat: Chat, *items) -> None:
        """The plan card and the step now (its buttons follow the run) are drawn again."""
        card = chat.by_id.get(chat.data.get("run", ""))
        run = chat.run
        header = None
        if run is not None and run["steps"]:
            step = run["steps"][min(run["current"], len(run["steps"]) - 1)]
            header = chat.by_id.get(step.get("item", ""))
        for item in (card, header, *items):
            if item:
                chat.bump(item)
        chat.bump()

    # ----- what Abdoh is told about Codoh -----

    def call_key(self, chat_id: str) -> tuple:
        """What changes a call's knowledge of the chat (story 318B): its items, what it's doing
        and its repository."""
        chat = self._chat(chat_id)
        if chat is None:
            return ()
        folder = Path(str(chat.data.get("folder") or ""))
        return (chat_id, chat.rev, chat.running, chat.status, git.stamp(folder))

    def call_context(self, chat_id: str) -> str:
        """Everything a voice call should know about the chat (call_context.build)."""
        from codoh.engine import call_context

        chat = self._chat(chat_id)
        if chat is None:
            return ""
        return call_context.build(chat, who(chat.by), self.seconds_of(chat))

    def seconds_of(self, chat: Chat) -> float:
        """How long its reply has been running."""
        return self._now() - (chat.started or self._now())

    def call_agent(self, chat_id: str, talk: str = "", in_the_room: bool = False):
        """A copy of the chat's own agent to answer a voice call (engine/call_agent.py), or None:
        there's no session of its own to copy (a new chat, one that moved to the cloud or has
        agents side by side), its plan is used up, or it would cost per use. `talk`: the call so
        far. `in_the_room`: no call, what's heard after a spoken notice."""
        chat = self._chat(chat_id)
        if chat is None or not getattr(self.cfg, "call_agent", True):
            return None
        with chat.lock:
            session = self._session_to_copy(chat)
        if not session:
            return None
        from codoh.engine.call_agent import CallAgent

        try:
            return CallAgent(self, chat, session, talk, in_the_room)
        except RuntimeError as e:
            log.info("Codoh: the chat's agent can't answer the call: %s", e)
            return None

    def _session_to_copy(self, chat: Chat) -> str:
        """The session of the chat's agent, when a copy of it can answer about the chat."""
        data = chat.data
        own = data["sessions"].get(chat.key, {})
        if (
            not own.get("session")
            or own.get("cut")  # a fork, or an edit, the agent hasn't heard of yet
            or data.get("handoff")  # another agent worked since: this one doesn't know
            or data["agent"] not in FORKABLE
            or data["account"] == "openrouter"
            or chat.workers
            or data.get("cloud")
            or (data["account"] == "claude" and self._claude_limit())
        ):
            return ""
        return own["session"]

    def brief_for_abdoh(self) -> str:
        """Short summary of Codoh's active chat for Abdoh's context prompt ("" if idle/none)."""
        if self.viewing:
            return self.brief(self.viewing)
        with self._lock:
            running = [cid for cid, c in self._chats.items() if c.running]
        if running:
            return self.brief(running[0])
        return ""

    def brief(self, chat_id: str = "") -> str:
        """What Codoh's chat (the one the page shows) is doing, for Abdoh's Claude."""
        chat = self._chat(chat_id or self.viewing)
        if chat is None:
            return ""
        with chat.lock:
            data = chat.data
            lines = [
                f'Chat: "{data.get("title", "")}" in the folder {data.get("folder", "")}, with '
                f"{who(chat.by)}, "
                f"mode {MODE_NAMES.get(data.get('mode'), data.get('mode'))}."
            ]
            waiting = [i for i in chat.items if i.get("kind") == "approval"
                       and i.get("state") == "waiting"]  # fmt: skip
            if waiting:
                ask = waiting[-1]
                if ask.get("tool") == QUESTION:
                    questions = (ask.get("input") or {}).get("questions") or []
                    asked = "; ".join(str(q.get("question", "")) for q in questions)
                    lines.append(f"Now: waiting for the user to answer its question: {asked}")
                else:
                    lines.append(
                        "Now: waiting for the user to allow or deny this in Codoh: "
                        f"{ask.get('title') or ask.get('tool', '')}."
                    )
                    if ask.get("diff"):
                        lines.append(f"The change it asks to make:\n{ask['diff'][:BRIEF_DIFF]}")
            elif chat.running:
                seconds = round(self._now() - chat.started)
                lines.append(f"Now: working for {seconds} s: {chat.status or 'thinking'}.")
            else:
                lines.append("Now: done, waiting for the user's next message.")
            users = [i for i in chat.items if i.get("kind") == "user"]
            if users:
                lines.append(f'The user\'s latest message to it: "{users[-1].get("text", "")}"')
            run = chat.run
            if run is not None and run.get("state") != "cancelled":
                lines.append(runs.describe(run, chat.items, BRIEF_STEP_TEXT))
            answers = [i for i in chat.items if i.get("kind") == "assistant" and i.get("text")]
            if answers:
                from codoh.engine.report import speaker

                text = " ".join(answers[-1]["text"].split())
                cut = "…" if len(text) > BRIEF_TEXT else ""
                lines.append(f'The latest words, by {speaker(answers[-1], run)}: '
                             f'"{text[:BRIEF_TEXT]}{cut}"')  # fmt: skip
            steps = [i for i in chat.items if i.get("kind") == "tool"][-BRIEF_STEPS:]
            if steps:
                done = []
                for step in steps:
                    verb = VERBS.get(step.get("kind_of", ""), "used")
                    status = step.get("status")
                    state = {
                        "failed": " (failed)",
                        "running": " (running)",
                        "waiting": " (not done yet: waiting for the user's OK)",
                        "stopped": " (stopped)",
                    }.get(status, "")
                    done.append(f"{verb} {str(step.get('title', ''))[:120]}{state}")
                lines.append("Its last steps, oldest first: " + "; ".join(done) + ".")
            folder = Path(data.get("folder", ""))
        try:
            changed = self._git.changes(folder)
        except Exception:
            changed = None
        if changed is not None:
            files = ", ".join(
                f"{c['path']} (+{c.get('added', 0)} -{c.get('removed', 0)})" for c in changed[:12]
            )
            lines.append(f"Files changed in git now: {files or 'none'}.")
        return BRIEF.format(lines="\n".join(lines))

    # ----- settings of a chat -----

    def _approve_waiting(
        self, chat: Chat, new_mode: str, section: str = ""
    ) -> list[tuple[object, str, dict]]:
        """Auto-approve waiting approval cards now permitted by `new_mode` (returns
        `(proc, request_id, input)` tuples to answer outside `chat.lock`)."""
        to_answer: list[tuple[object, str, dict]] = []
        for item in chat.items:
            if item.get("kind") != "approval" or item.get("state") != "waiting":
                continue
            item_sec = item.get("section") or ""
            if section and item_sec != section:
                continue
            if not self._mode_allows(new_mode, item.get("tool", "")):
                continue
            item["state"] = "allowed"
            chat.bump(item)
            worker = chat.workers.get(item_sec)
            if worker is not None:
                header = chat.by_id.get(item_sec)
                if header is not None:
                    header["worker_status"] = "Working"
                    chat.bump(header)
                if worker.get("proc") is not None:
                    to_answer.append(
                        (worker["proc"], item["request_id"], dict(item.get("input") or {}))
                    )
            elif chat.proc is not None:
                chat.status = "Working"
                to_answer.append((chat.proc, item["request_id"], dict(item.get("input") or {})))
        if to_answer and chat.workers:
            self._refresh_workers_status(chat)
        return to_answer

    def _find_target_worker(
        self, chat: Chat, section: str = "", agent_name: str = ""
    ) -> tuple[dict | None, dict | None, dict | None]:
        """Locate `(worker, step, header)` for a specific parallel pane `section` or
        `agent_name` inside the chat's active run."""
        run = chat.run
        if section:
            worker = chat.workers.get(section)
            header = chat.by_id.get(section)
            step = None
            if run is not None:
                step = next((s for s in run["steps"] if s.get("item") == section), None)
            return worker, step, header
        if agent_name:
            for sec_id, w in chat.workers.items():
                if runs.names_match(agent_name, runs.model_names(w["model"])):
                    step = (
                        run["steps"][w["n"]]
                        if run is not None and 0 <= w["n"] < len(run["steps"])
                        else None
                    )
                    return w, step, chat.by_id.get(sec_id)
            if run is not None and run["state"] in ("planned", "running", "failed", "stopped"):
                found = runs.find(run, agent_name)
                if found is not None:
                    n, _ = found
                    step = run["steps"][n]
                    sec_id = step.get("item") or ""
                    return chat.workers.get(sec_id), step, chat.by_id.get(sec_id)
        return None, None, None

    def configure(self, chat_id: str, changes: dict) -> dict:
        """Change a chat's (or one parallel worker/step's) model, mode, or effort — works
        even mid-chat while agents are running."""
        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        changes = changes or {}
        rules = policy.load_policy(self.cfg.app_dir)
        if why := policy.mode_why_not(str(changes.get("mode") or ""), rules):
            return {"ok": False, "error": why}
        auto_answers: list[tuple[object, str, dict]] = []
        with chat.lock:
            data = chat.data
            section = str(changes.get("section") or "").strip()
            agent_name = str(changes.get("agent_name") or "").strip()
            if section or agent_name:
                worker, step, header = self._find_target_worker(chat, section, agent_name)
                if worker is None and step is None and header is None:
                    return {
                        "ok": False,
                        "error": f"{agent_name or 'That agent'} isn't active in this chat.",
                    }
                new_mode = changes.get("mode") if changes.get("mode") in MODES else None
                has_effort = "effort" in changes and (
                    changes["effort"] in EFFORTS or changes["effort"] == ""
                )
                new_effort = changes["effort"] if has_effort else None
                if new_mode is not None:
                    if step is not None:
                        step["mode"] = new_mode
                    if worker is not None:
                        worker["mode"] = new_mode
                        if worker.get("proc") is not None:
                            worker["proc"].set_mode(new_mode)
                    elif header is not None and chat.section == header.get("id"):
                        data["mode"] = new_mode
                        if chat.proc is not None:
                            chat.proc.set_mode(new_mode)
                    if header is not None:
                        header["mode"] = new_mode
                        chat.bump(header)
                    target_sec = (header or {}).get("id", section)
                    auto_answers.extend(self._approve_waiting(chat, new_mode, target_sec))
                if new_effort is not None:
                    if step is not None:
                        step["effort"] = new_effort
                        for talker in step.get("with") or []:
                            talker.pop("effort", None)
                    if worker is not None:
                        worker["effort"] = new_effort
                        if worker.get("proc") is not None:
                            worker["proc"].set_effort(new_effort)
                    elif header is not None and chat.section == header.get("id"):
                        self._use_effort(chat, chat.run, new_effort)
                    if header is not None:
                        header["effort"] = new_effort
                        chat.bump(header)
                if chat.run is not None:
                    self._bump_card(chat)
                chat.bump()
                self._save(chat)
                summary = chat.summary()
            else:
                if "model" in changes or "account" in changes:
                    raw_model = str(changes.get("model") or "")
                    explicit_account = str(changes.get("account") or "")
                    account, _, model = raw_model.partition(":")
                    if account not in ACCOUNTS:
                        account = (
                            explicit_account if explicit_account in ACCOUNTS else data["account"]
                        )
                        model = raw_model
                    runner = agent_for(account, model)
                    other = account == "custom" and model != data.get("model")  # its model is it
                    if account != data["account"] or runner != data["agent"] or other:
                        if chat.running:
                            return {"ok": False, "error": BUSY}
                        if account == "custom":
                            why = self.own_agents.why_not(model)
                            ready = {"ready": not why, "why": why}
                        else:
                            ready = self.accounts()[account]
                        if not ready["ready"]:
                            return {"ok": False, "error": ready["why"]}
                        self._move(chat, account, model)
                    elif model != data.get("model", ""):
                        data["model"] = model
                        if chat.proc is not None:
                            chat.proc.set_model(model)
                if "where" in changes:
                    data["where"] = where.choice(changes["where"], data.get("where", where.DEFAULT))
                    data.pop("where_note", None)
                if changes.get("agent") and changes["agent"] != data["agent"]:
                    refused = self._runner(chat, str(changes["agent"]))
                    if refused:
                        return {"ok": False, "error": refused}
                run = chat.run
                active_run = run is not None and run["state"] in (
                    "planned",
                    "running",
                    "failed",
                    "stopped",
                )
                if changes.get("mode") in MODES:
                    new_mode = changes["mode"]
                    data["mode"] = new_mode
                    data.pop("mode_back", None)
                    if chat.proc is not None:
                        chat.proc.set_mode(new_mode)
                    if active_run:
                        run["mode"] = new_mode
                        run["mode_override"] = True
                        for sec_id, w in chat.workers.items():
                            w["mode"] = new_mode
                            if w.get("proc") is not None:
                                w["proc"].set_mode(new_mode)
                            w_header = chat.by_id.get(sec_id)
                            if w_header is not None:
                                w_header["mode"] = new_mode
                                chat.bump(w_header)
                            if 0 <= w["n"] < len(run["steps"]):
                                run["steps"][w["n"]]["mode"] = new_mode
                        if chat.section:
                            cur_header = chat.by_id.get(chat.section)
                            if cur_header is not None:
                                cur_header["mode"] = new_mode
                                chat.bump(cur_header)
                    auto_answers.extend(self._approve_waiting(chat, new_mode))
                if "effort" in changes and (
                    changes["effort"] in EFFORTS or changes["effort"] == ""
                ):
                    new_effort = changes["effort"]
                    data["effort"] = new_effort
                    if chat.proc is not None:
                        chat.proc.set_effort(new_effort)
                    if active_run:
                        run.pop("effort_before", None)  # the chat's own is this one now
                        for sec_id, w in chat.workers.items():
                            w["effort"] = new_effort
                            if w.get("proc") is not None:
                                w["proc"].set_effort(new_effort)
                            w_header = chat.by_id.get(sec_id)
                            if w_header is not None:
                                w_header["effort"] = new_effort
                                chat.bump(w_header)
                            if 0 <= w["n"] < len(run["steps"]):
                                run["steps"][w["n"]]["effort"] = new_effort
                        if chat.section:
                            cur_header = chat.by_id.get(chat.section)
                            if cur_header is not None:
                                cur_header["effort"] = new_effort
                                chat.bump(cur_header)
                            now = run["steps"][run["current"]]
                            for picked in (now, *(now.get("with") or [])):
                                picked.pop("effort", None)
                self._cloud_keeps(chat, changes)
                chat.bump()
                self._save(chat)
                summary = chat.summary()
        for proc, req_id, payload in auto_answers:
            try:
                proc.answer(req_id, True, data=payload)
            except Exception:
                log.debug("Codoh: couldn't auto-approve after mode change", exc_info=True)
        return {"ok": True, "chat": summary}

    def _cloud_keeps(self, chat: Chat, changes: dict) -> None:
        """A cloud task keeps the model, effort and mode it started with (a follow-up's change
        reaches nothing): say so once, when one of those changes while it goes on."""
        task = chat.data.get("cloud") or {}
        if not cloud.going(task, chat.data.get("agent", "")):
            return
        if not any(k in changes for k in ("model", "effort", "mode")):
            return
        if task.get("kept_told"):
            return
        task["kept_told"] = True
        chat.add("note", text=(
            f"{cloud.NAMES.get(task['agent'], 'The agent')}'s cloud task keeps the model, effort "
            "and mode it started with. Your new choice applies to the next cloud task (after "
            "Bring back) or when it runs here."))  # fmt: skip

    def _runner(self, chat: Chat, agent: str) -> str:
        """Another agent runs the chat's OpenRouter model ("run Qwen in Codex"). Returns why
        not, or ""."""
        data = chat.data
        if data["account"] != "openrouter":
            return "Only OpenRouter's models can run in another agent."
        if agent not in RUNNER_NAMES or (
            agent == "claude" and agent_for("openrouter", data["model"]) != agent
        ):
            return "Claude Code runs only Anthropic's models from OpenRouter."
        if chat.running:
            return BUSY
        self._move(chat, "openrouter", data.get("model", ""), agent=agent)
        return ""

    def _use(self, chat: Chat, match: dict) -> None:
        """The chat goes on with a model from the one list ({account, agent, model})."""
        here = (chat.data["account"], chat.data["agent"])
        other = match["account"] == "custom" and match["model"] != chat.data.get("model")
        if (match["account"], match["agent"]) != here or other:
            self._move(chat, match["account"], match["model"], agent=match["agent"])
        elif match["model"] != chat.data.get("model", ""):
            chat.data["model"] = match["model"]
            if chat.proc is not None:
                chat.proc.set_model(match["model"])
            chat.add("note", text=f"Now with {match['name']}.")

    def _ready_groups(self) -> list[dict]:
        """The one model list, of the accounts that are ready (for @ in a message)."""
        try:
            return [g for g in self.models()["accounts"] if g["ready"]]
        except Exception:
            log.debug("Codoh: couldn't list the models", exc_info=True)
            return []

    def _move(self, chat: Chat, account: str, model: str, note: str = "", agent: str = "") -> None:
        """The chat goes on with another account's agent. One that worked on it before goes
        on in its own session, told what happened since; a new one gets a summary of it all."""
        data = chat.data
        before, before_who = data["account"], who(chat.by)
        if chat.proc is not None:
            chat.proc.close()
            chat.proc = None
        data["sessions"].setdefault(chat.key, {})["upto"] = len(chat.items)  # where it left
        data["agent"] = agent or agent_for(account, model)
        data["account"], data["model"] = account, model
        data.pop("agent_name", None)
        if account == "custom":
            data["agent_name"] = (self.own_agents.get(model) or {}).get("name") or model
        session = data["sessions"].get(chat.key) or {}
        upto = int(session.get("upto", 0) or 0)
        fresh = int(data.get("fresh_at", 0) or 0)
        all_since_clear = chat.items[fresh:]
        is_cloud = where.choice(data.get("where")) == where.CLOUD
        if session.get("session"):  # it was here: what came since
            if any(i.get("kind") == "user" for i in chat.items[upto:]):
                data["handoff"] = self._handoff_text(
                    chat,
                    chat.items[upto:],
                    before_who,
                    rejoin=True,
                    for_cloud=is_cloud,
                    full_items=all_since_clear,
                )
        elif any(i.get("kind") == "user" for i in all_since_clear):
            data["handoff"] = self._handoff_text(
                chat, all_since_clear, before_who, for_cloud=is_cloud
            )
        name = ACCOUNTS.get(account, account)
        if account == "openrouter":
            name = f"{model or name} in {RUNNER_NAMES.get(data['agent'], data['agent'])}"
        name = data.get("agent_name") or name
        joined = "It got a summary of this chat." if data.get("handoff") else ""
        chat.add("note", text=note or " ".join(f"Now with {name}. {joined}".split()))
        log.info("Codoh: a chat moved from %s to %s", before, account)

    # ----- what the agents say -----

    def _moved_text(self, account: str, target: str) -> str:
        """ "Claude's limit is used up until 8 PM, so your ChatGPT plan continues this chat."."""
        from abdoh_core.ai.chain_util import WHO

        next_one = WHO.get(HEALTH.get(target, target), target)
        return MOVED.format(why=self._limit_text(account), who=next_one)

    def _limit_text(self, account: str) -> str:
        """ "Claude's limit is used up until 8 PM" (or what else is wrong with it)."""
        from abdoh_core.ai import health
        from abdoh_core.ai.chain_util import why

        name = HEALTH.get(account, account)
        problem = health.of(name, self._now) or {"kind": "limit", "resets_at": 0.0}
        text = why(name, problem["kind"], problem["resets_at"], self._now())
        return text[:1].upper() + text[1:]

    def _worked(self, account: str, since: float) -> None:
        """A reply went well, so its plan works again. One that began before the plan ran out
        (another chat's, a step next to it) says nothing about that: the plan rests on."""
        from abdoh_core.ai import health

        name = HEALTH.get(account, "")
        if not name:
            return
        problem = health.of(name, self._now)
        if problem is None or problem["at"] <= since:
            health.worked(name)

    def _rest(self, account: str, event: dict) -> None:
        """The account's plan reached its limit: it rests, for Abdoh's Automatic too."""
        from abdoh_core.ai import health

        resets = event.get("resets_at")
        until = health.rest_until("limit", resets, self._now)
        error = event.get("error") or "limit"
        health.failed(HEALTH.get(account, account), "limit", error, until, self._now, resets)

    def _on_event(self, chat: Chat, event: dict) -> None:
        self._on_agent_event(chat, event)
        if event.get("type") == "tool_result":  # a safe point: a soft steer may go now
            with chat.lock:
                go = self._soft_ready(chat)
                proc = chat.proc
            if go and proc is not None:
                proc.interrupt()

    def _on_agent_event(self, chat: Chat, event: dict) -> None:
        kind = event.get("type")
        if kind == "tokens":
            self._count_tokens(chat, event, chat.data)
            return
        event = self._no_secrets(chat, event)
        goal_on = False  # this reply is over, and its goal goes on
        resend = None
        queued_send = None
        allowed = None  # an approval the chat's mode answers: (request id, input)
        refused = None  # ... or a step's plan, asked to stop there: (request id, note)
        said = ""  # what Abdoh says about a chat the voice started
        with chat.lock:
            if kind in ("tool", "approval", "done"):
                self._part_over(chat)
            if kind == "ready":  # Claude Code's models and plan (only it says this)
                if event.get("models"):
                    self.claude_models = event["models"]
                    self._claude_asked = time.monotonic()  # a chat's Claude Code just said
                self.claude_plan = event.get("plan") or self.claude_plan
                return
            if kind == "commands":  # its slash commands and skills, for the / menu (story 306)
                folder = str(chat.data.get("folder") or "")
                agent = getattr(chat.proc, "agent", "") or str(chat.data.get("agent") or "")
                self._commands[(agent, folder)] = list(event.get("commands") or [])
                self._commands.setdefault((agent, ""), self._commands[(agent, folder)])
                return
            if kind == "context":  # how full its context is (story 307), kept with the chat
                if event.get("context"):
                    chat.data["context"] = dict(event["context"])
                    chat.bump()
                    self._save(chat)
                if event.get("skills") is not None:  # Claude Code's loaded skills (story 308)
                    folder = str(chat.data.get("folder") or "")
                    self._loaded_skills[folder] = list(event["skills"])
                return
            if kind == "compacted":  # its context was summed up (/compact, or by itself)
                before, after = event.get("before"), event.get("after")
                text = "Compacted"
                if before and after:
                    was, now = context_tokens(int(before)), context_tokens(int(after))
                    text = f"Compacted: {was} → {now}"
                chat.add("note", text=text, compacted=True)
                chat.data["sessions"].get(chat.key, {}).pop("reacts", None)  # told again
                proc_asked = chat.proc
                if proc_asked is not None and hasattr(proc_asked, "ask_context"):
                    threading.Thread(target=proc_asked.ask_context, daemon=True).start()
                return
            if kind == "session":  # the agent's own session, kept per agent
                chat.data["sessions"].setdefault(chat.key, {})["session"] = event.get("id", "")
                self._save(chat)
                return
            if kind == "note":  # the agent tells the chat something (a new session, ...)
                chat.add("note", text=str(event.get("text") or ""))
                return
            if kind == "working":  # by itself: what it left in the background ended
                if not chat.running and not chat.section:
                    chat.running, chat.status, chat.started = True, "Working", self._now()
                    chat.writing = None
                    chat.bump()
                return
            if kind == "cloud":
                self._cloud_changed(chat, dict(event.get("task") or {}))
                return
            if kind == "withdrawn":  # what it asked is answered elsewhere, or not needed now
                self._withdraw(chat, str(event.get("id") or ""))
                return
            if kind == "status":
                chat.status = event.get("text") or chat.status
                chat.bump()
                return
            if kind == "text":
                item, words = chat.by_id.get(chat.writing or ""), event.get("delta", "")
                if item is None:
                    words = self._words(chat, words)
                    if not words:
                        return
                    item = chat.add("assistant", text="")  # with `by`: who writes it
                    chat.writing = item["id"]
                item["text"] = self.secrets.redact(item["text"] + words)
                chat.status = "Writing"
                chat.bump(item)
                return
            if kind == "tool":
                chat.writing = None  # what's said after the tool is a new part
                found = cards.card(
                    event.get("name", ""), event.get("input") or {}, Path(chat.data["folder"])
                )
                found["kind_of"] = found.pop("kind")
                task = chat.by_id.get(chat.tools.get(event.get("parent") or "", ""))
                if task is not None:  # a subagent's step: the Agent map counts it
                    found["under"] = task["id"]
                item = chat.add("tool", **found)
                chat.tools[event.get("id", "")] = item["id"]
                self._step_began(chat, item)
                self._watch_commands()
                doing = DOING.get(item["kind_of"], "Working")
                chat.status = f"{doing} {item['title']}".strip()[:80]
                if task is not None:
                    task["steps"] = int(task.get("steps") or 0) + 1
                    task["doing"] = chat.status
                    chat.bump(task)
                chat.bump()
                return
            if kind == "tool_result":
                item = chat.by_id.get(chat.tools.get(event.get("id", ""), ""))
                if item is not None:
                    kind_of = item.pop("kind_of", "")
                    item["kind"] = kind_of  # finish() reads the tool's kind
                    cards.finish(
                        item, event.get("ok", True), event.get("output", ""), event.get("result"),
                        Path(chat.data["folder"]),
                    )  # fmt: skip
                    item["kind_of"], item["kind"] = item["kind"], "tool"
                    self._steps.ended(chat.data["id"], item["id"], item["ok"])
                    if item["kind_of"] == "task":
                        item["ended"] = time.time()  # how long the subagent took
                    chat.bump(item)
                chat.status = "Thinking"
                return
            if kind == "approval" and chat.section and event.get("tool") == "ExitPlanMode":
                plan = str((event.get("input") or {}).get("plan") or "").strip()
                if plan:  # the plan is the step's answer
                    chat.add("assistant", text=plan)
                chat.writing = None
                refused = (event.get("id", ""), EXIT_PLAN)
            elif kind == "approval" and self._mode_allows(
                chat.data.get("mode", ""), event.get("tool", "")
            ):
                allowed = (event.get("id", ""), self._asked_input(chat, event))
            elif kind == "approval":
                chat.writing = None
                if event.get("tool") == QUESTION:
                    found = {"kind": "question", "title": "", "detail": "", "diff": ""}
                else:
                    found = cards.card(
                        event.get("tool", ""), event.get("input") or {}, Path(chat.data["folder"])
                    )
                item = chat.add(
                    "approval",
                    request_id=event.get("id", ""),
                    tool=event.get("tool", ""),
                    kind_of=found["kind"],
                    title=found["title"],
                    detail=found["detail"],
                    diff=found["diff"],
                    description=event.get("description", ""),
                    input=event.get("input") or {},
                    suggestions=event.get("suggestions") or [],
                    state="waiting",
                )
                tool = chat.by_id.get(chat.tools.get(event.get("tool_use_id", ""), ""))
                if tool is not None:
                    tool["status"] = "waiting"
                    chat.bump(tool)
                chat.status = "Waiting for you"
                chat.bump(item)
                from codoh.engine.voice import notice

                question = item.get("tool") == QUESTION
                said = notice("question" if question else "approval", "", item)
                self._team(chat, "waiting", said)
                if self._speaks_up(chat):
                    self._tell(said, still=lambda: item.get("state") == "waiting", chat=chat)
                return
            if kind == "done" and chat.section and chat.run is not None:
                self._cost_after(chat)
                before = chat.run["current"]
                resend = self._step_done(chat, event)
                run = chat.run
                if resend is None and not chat.workers and run["state"] in ("done", "failed"):
                    step = run["steps"][run["current"]]
                    failed = {"error": step.get("error")} if run["state"] == "failed" else {}
                    said = self._finished(chat, failed)
                elif resend is not None and run["current"] != before and self._away():
                    said = runs.step_notice(run, before)  # away: each step, on the phone
                if resend is None:
                    self.digests.soon(project_of(chat.data))
                    queued_send = self._after_run(chat, run)
                    said = "" if queued_send is not None else said
            elif kind == "done":
                self._cost_after(chat)
                user_stop, chat.user_stop = chat.user_stop, False
                chat.soft = False
                stopped = bool(event.get("stopped"))
                failed = event.get("error") or event.get("limit")
                if chat.steers and not user_stop and not failed:
                    # a soft steer (or the reply ended first): it carries on with what was
                    # added, without "Stopped.", the queue kept, nothing announced
                    self._settle(chat, event)
                    resend = self._steered(chat)
                    chat.status = "Thinking"
                    self._save(chat)
                    said = ""
                else:
                    if event.get("uuid"):  # Claude Code: where this reply ended (story 309)
                        chat.data["sessions"].setdefault(chat.key, {})["at"] = event["uuid"]
                    self._turn_over(chat)
                    self._goal_said(chat)
                    upto = len(chat.items)
                    resend = self._done(chat, event)
                    self._mark_done(chat, chat.items[upto:], event.get("uuid", ""))
                    if resend is None and not chat.section:
                        self._after_reply(chat)
                        self.copies.after_reply(chat)
                    if resend is None:
                        self.digests.soon(project_of(chat.data))
                if resend is None:
                    if chat.queue and chat.queue[0].get("now"):  # "Stop and send"
                        queued_send = self._pop_queue(chat)
                    elif stopped and chat.queue:  # Stop pauses the queue, it isn't dropped
                        self._pause_queue(chat)
                        self._save(chat)
                    elif failed:  # a limit, no network: the next ones would only fail too
                        self._queue_waits(chat)
                    elif chat.paused or not chat.queue or self._held(chat):
                        pass  # paused, empty, or one is being edited (sent when kept)
                    elif chat.queue[0].get("match") is None:
                        queued_send = self._pop_queue(chat)
                    else:
                        resend = self._next_queued(chat)
                    if queued_send is not None or resend is not None:
                        said = ""  # not done: the next message goes now
                    elif goal_on := self._goal_over(chat, event):
                        said = ""
                    elif not event.get("stopped"):
                        said = self._finished(chat, event)
        if goal_on:
            self._background(lambda: self._goal_next(chat))
        if allowed is not None and chat.proc is not None:
            chat.proc.answer(allowed[0], True, data=allowed[1])
        if refused is not None and chat.proc is not None:
            chat.proc.answer(refused[0], False, note=refused[1])
        if said and kind == "done":
            self._tell_done(said, chat)
        if queued_send is not None:
            self._send_entry(chat, queued_send)
        elif resend is not None:
            with chat.lock:
                if isinstance(resend, tuple):
                    resend_text, resend_att = resend
                else:
                    resend_text, resend_att = resend, None
                self._run(chat, resend_text, join=not chat.section, attachments=resend_att)

    def _withdraw(self, chat: Chat, request_id: str, section: str = "") -> bool:
        """The agent doesn't wait for this answer any more: its card stops asking (the chat's
        lock is held)."""
        for item in reversed(chat.items):
            if (
                item.get("kind") == "approval"
                and item.get("state") == "waiting"
                and item.get("request_id") == request_id
                and (item.get("section") or "") == section
            ):
                item["state"] = "expired"
                chat.bump(item)
                if chat.status == "Waiting for you":
                    chat.status = "Working"
                chat.bump()
                return True
        return False

    def _done(self, chat: Chat, event: dict) -> tuple | None:
        """The reply ended. Returns the message to send again, with its files, when the chat
        moved to another plan because its limit ran out."""
        self._settle(chat, event)
        if event.get("stopped"):
            chat.add("note", text="Stopped.")
        elif event.get("limit") and (target := self._limit_reached(chat, event)) is not None:
            self._move(chat, target, "", note=self._moved_text(chat.data["account"], target))
            self._save(chat)
            return chat.sent
        elif event.get("limit") and self._wait_for_reset(chat, chat.data["account"]):
            pass  # its card says until when, and that it goes on then
        elif event.get("error"):
            chat.add("error", text=event["error"])
        else:
            self._text_questions(chat)
            only = {"reacted": True} if self._only_reacted(chat) else {}  # the page shows no line
            seconds = event.get("seconds") or round(self._now() - chat.started, 1)
            chat.add("done", seconds=seconds, **only)
            self._worked(chat.data["account"], chat.started)  # its plan works again
            chat.data.pop("reset_tries", None)
        chat.bump()
        self._save(chat)
        return None

    def _text_questions(self, chat: Chat) -> None:
        """The reply ended with a ```codoh-question block (an agent with no question tool,
        story 250, or any agent in the cloud): the block leaves the answer and becomes a
        question card."""
        in_cloud = getattr(chat.proc, "place", "") == where.CLOUD
        if chat.data.get("agent", "") not in codoh_questions.TEXT_ASK_AGENTS and not in_cloud:
            return
        last = next((i for i in reversed(chat.items) if i.get("kind") in ("assistant", "user")),
                    None)  # fmt: skip
        if last is None or last.get("kind") != "assistant":
            return
        text, questions = codoh_questions.extract(last.get("text") or "")
        if not questions:
            return
        last["text"] = text
        chat.bump(last)
        chat.add("approval", request_id="", tool=QUESTION, kind_of="question", title="",
                 detail="", diff="", description="", input={"questions": questions},
                 suggestions=[], state="waiting", by_text=True)  # fmt: skip

    def _settle(self, chat: Chat, event: dict) -> None:
        """A reply ended: nothing of it runs or waits anymore. Unless the user is looking at it
        (or stopped it), the lists of chats mark it until they do."""
        if not event.get("stopped") and not self.seen(chat.data.get("id", "")):
            chat.data["unread"] = True
        chat.running = False
        chat.status = ""
        chat.writing = None
        self._steps.over(chat.data.get("id", ""))
        for item in chat.items:
            if item.get("kind") == "approval" and item.get("state") == "waiting":
                item["state"] = "expired"
                chat.bump(item)
            if item.get("kind") == "tool" and item.get("status") in ("running", "waiting"):
                item["status"] = "stopped" if event.get("stopped") else "done"
                if item.get("kind_of") == "task":
                    item.setdefault("ended", time.time())
                chat.bump(item)

    def _limit_reached(self, chat: Chat, event: dict) -> str | None:
        """The chat's plan reached its limit: it rests. Returns where the chat goes on (None:
        it stays, and says so)."""
        account = chat.data["account"]
        self._rest(account, event)
        return self._next_account(account)

    # ----- a used-up limit, and no other plan ready: it goes on when the limit resets -----

    def _first_reset(self, account: str) -> tuple[float, str] | None:
        """(when, which account) of the first plan the chat can go on with again: its own, or
        another of the user's while the takeover is on. None: nobody said when."""
        accounts = [account]
        if _cfg_fallback(self.cfg):
            ready = self.accounts()
            accounts += [a for a in self._account_order() if a != account and ready[a]["ready"]]
        problems = [(a, self._resting(a)) for a in accounts]
        found = [(p["resets_at"], a) for a, p in problems
                 if p and p["kind"] == "limit" and p["resets_at"] > self._now()]  # fmt: skip
        return min(found, key=lambda f: f[0]) if found else None

    def _wait_for_reset(self, chat: Chat, account: str, steps: bool = False) -> bool:
        """`account`'s limit stopped the chat: its card says until when, and the chat goes on
        by itself then (a reset far away is only offered). What it goes on with is kept, for
        after a restart too. False: nobody said when it resets."""
        from abdoh_core.ai.chain_util import WHO, when

        found = self._first_reset(account)
        if found is None or getattr(chat.proc, "place", "") == where.CLOUD:
            return False
        resets, first = found
        now = self._now()
        tries = int(chat.data.get("reset_tries") or 0)
        on = _cfg_go_on(self.cfg) and resets - now <= RESET_BY_ITSELF and tries < RESET_TRIES
        then, at = "It goes on by itself then.", when(resets, now)
        at = f"at {at}" if at[0].isdigit() else at  # "at 2:10 AM", "Sunday 12 PM"
        if first != account:
            then = f"It goes on {at}, with {WHO.get(HEALTH.get(first), first)}."
        words = {"text": f"{self._limit_text(account)}.", "then": then, "on": on,
                 "state": "waiting", "clock": at}  # fmt: skip
        card = chat.items[-1] if chat.items else {}
        if card.get("kind") == "wait":  # it went on, and the limit was still used up
            card.update(words)
            chat.bump(card)
        else:
            card = chat.add("wait", **words)
        since = next((n for n in range(len(chat.items) - 1, -1, -1)
                      if chat.items[n].get("kind") == "user"
                      and chat.items[n].get("state") not in NOT_ASKED), 0)  # fmt: skip
        began = any(i.get("kind") in ("assistant", "tool") for i in chat.items[since:])
        text, files = (GO_ON, []) if began or chat.sent is None else chat.sent
        at = resets + RESET_SLACK
        chat.data["goes_on"] = {"at": at, "card": card["id"], "steps": steps, "text": text,
                                "files": list(files or []), "by_voice": chat.voice,
                                "by_phone": chat.phone}  # fmt: skip
        chat.data["goes_on_at"] = at if on else 0.0
        return True

    def _no_wait(self, chat: Chat, state: str = "over") -> None:
        """The chat doesn't wait for a limit anymore: it goes on, or does something else."""
        plan = chat.data.pop("goes_on", None) or {}
        due = chat.data.pop("goes_on_at", None)
        card = chat.by_id.get(plan.get("card", ""))
        if card is not None:
            from abdoh_core.ai.chain_util import clock

            card["state"] = state
            card["text"] = card["text"].replace(" limit is used up ", " limit was used up ")
            card["then"] = f"It went on at {clock(self._now())}." if state == "went" else ""
            chat.bump(card)
        if plan or due:
            self._save(chat, touch=False)  # the chat list has it too

    @_stays
    def go_on(self, chat_id: str, how: str = "now", by_itself: bool = False) -> dict:
        """The buttons of a used-up limit's card: go on "now", "on" (by itself, when the limit
        resets) or "off" (not by itself)."""
        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "That chat is gone."}
        with chat.lock:
            plan = chat.data.get("goes_on") or {}
            card = chat.by_id.get(plan.get("card", ""))
            if chat.running or card is None:
                self._no_wait(chat)
                return {"ok": False, "error": WENT_ON}
            if how == "off" or (how == "on" and self._now() < plan["at"]):
                card["on"] = how == "on"
                chat.data["goes_on_at"] = plan["at"] if card["on"] else 0.0
                chat.bump(card)
                self._save(chat, touch=False)
                return {"ok": True}
            if not Path(chat.data["folder"]).is_dir():
                self.go_on(chat_id, "off")
                return {"ok": False, "error": FOLDER_GONE}
            self._no_wait(chat, "went")
            tries = int(chat.data.get("reset_tries") or 0) if by_itself else 0
            chat.data["reset_tries"] = tries + 1
            chat.voice, chat.phone = plan.get("by_voice", False), plan.get("by_phone", False)
            log.info("Codoh: a chat goes on after its limit%s", " reset" if by_itself else "")
            if plan.get("steps"):
                return self.steps_action(chat_id, "retry")
            account = chat.data["account"]
            other = self._next_account(account) if self._resting(account) else None
            if other is not None:
                self._move(chat, other, "", note=self._moved_text(account, other))
            return self._run(chat, plan["text"], attachments=plan.get("files"))

    def auto_once(self, chat: Chat) -> None:
        """The next message may change files without asking, and only that one: `_mode_back`."""
        with chat.lock:
            before = chat.data.get("mode")
            if before != "ask":
                return
        self.configure(chat.data["id"], {"mode": "auto_edit"})
        with chat.lock:
            chat.data["mode_back"] = before
            self._save(chat, touch=False)

    def _mode_back(self, chat: Chat) -> None:
        """What `auto_once` allowed ends with its reply (or its steps; one that a used-up limit
        stopped still goes on with it)."""
        with chat.lock:
            run = chat.run
            if chat.running or chat.data.get("goes_on_at") or (run and run["state"] == "running"):
                return
            before = chat.data.get("mode_back")
        if before:
            self.configure(chat.data["id"], {"mode": before})  # and forgets it

    def send_later(self, chat_id: str, text: str, at: float, attachments=None, target: str = "",
                   by_phone: bool = False) -> dict:  # fmt: skip
        """A message that goes at a time (codoh/engine/later.py)."""
        return self.later.add(chat_id, text, at, attachments, target, by_phone)

    def copy_start(self, chat_id: str) -> dict:
        """The chat's own copy of the project (codoh/engine/own_copy.py)."""
        return self.copies.start(chat_id)

    def copy_fork(self, chat_id: str, item_id: str = "") -> dict:
        return self.copies.fork(chat_id, item_id)

    def copy_do(self, chat_id: str, action: str, value=None) -> dict:
        return self.copies.do(chat_id, action, value)

    def copies_list(self) -> dict:
        """Every chat's copy with its size, for the settings."""
        return self.copies.listed()

    def copies_remove(self, chat_id: str, unsaved: bool = False) -> dict:
        """The settings' Throw away; `unsaved`: also with work that isn't in the project."""
        return self.copies.remove(chat_id, unsaved)

    def later_times(self, chat_id: str) -> dict:
        return self.later.times(chat_id)

    def later_do(self, chat_id: str, entry_id: str, op: str, value=None) -> dict:
        return self.later.do(chat_id, entry_id, op, value)

    def go_on_due(self) -> None:
        """The chats whose limit has reset go on (tidy looks every half minute). One whose
        time came long ago, while Codoh was closed, only offers it. And messages for now."""
        now, rows = self._now(), self.store.chats()
        with self._lock:
            lent = [c for c in self._chats.values() if c.data.get("mode_back")]
        for chat in lent:
            self._mode_back(chat)
        self.later.due(rows)
        self.quiet.tell_after(rows)
        for entry in rows:
            at = float(entry.get("goes_on_at") or 0)
            if at and now >= at:
                late = now - at > RESET_LATE
                self.go_on(entry["id"], "off" if late else "now", by_itself=True)

    def seen(self, chat_id: str) -> bool:
        """The user is actively looking at this chat: on the Codoh page (alone or beside
        another one), in Abdoh's open and focused foreground window."""
        try:
            window = bool(self.window_open()) and bool(self.window_focused())
        except Exception:
            window = False
        return window and self.page_open and chat_id in self.shown

    def _speaks_up(self, chat: Chat) -> bool:
        """Abdoh speaks up when this chat needs the user or is done: always when voice/phone
        started it or the user is away, and by default (codoh_notify) whenever the user isn't
        actively focused on this Codoh chat."""
        if chat.voice or chat.phone or self._away():
            return True
        if not _cfg_voice_notify(self.cfg):
            return False
        return not self.seen(chat.data.get("id", ""))

    def _at_laptop(self) -> bool:
        """The user has Abdoh's window open and in front on the computer, and used it lately:
        Codoh's news isn't sent to the phone then."""
        try:
            window = bool(self.window_open()) and bool(self.window_focused())
        except Exception:
            window = False
        return window and not self._away()

    def _away(self) -> bool:
        try:
            return bool(self.away())
        except Exception:
            log.debug("Couldn't tell if the user is away", exc_info=True)
            return False

    def _next_queued(self, chat: Chat):
        """A reply ended: the next queued message, to send now (None if there's none)."""
        if not chat.queue:
            return None
        entry = chat.queue.pop(0)
        if entry.get("match") is not None:  # "@opus and the docs" or targeted queue item
            self._use(chat, entry["match"])
        attached = entry.get("attachments") or []
        user_fields = {"text": entry["text"]}
        if attached:
            user_fields["attachments"] = [
                {k: a.get(k) for k in ("id", "name", "rel", "kind", "size")} for a in attached
            ]
        chat.add("user", **user_fields)
        self._save(chat)
        chat.voice, chat.phone = entry.get("by_voice", False), entry.get("by_phone", False)
        return (entry["raw"], attached) if attached else entry["raw"]

    def _done_notice(self, chat: Chat, event: dict) -> str:
        from codoh.engine.voice import notice

        waits = chat.by_id.get((chat.data.get("goes_on") or {}).get("card", ""))
        if waits is not None:  # a used-up limit: until when, and that it goes on then
            words = f"{waits['text']} {waits['then']}" if waits["on"] else waits["text"]
            return notice("error", "", text=words)
        if event.get("error"):
            return notice("error", "", text=event["error"])
        asked = next((i for i in reversed(chat.items) if i.get("by_text")
                      and i.get("state") == "waiting"), None)  # fmt: skip
        if asked is not None:  # it ended with a question (story 250)
            return notice("question", "", asked)
        if emoji := self._only_reacted(chat):
            return reactions.said(emoji)
        last = next((i for i in reversed(chat.items) if i.get("kind") == "assistant"), None)
        return notice("done", chat.data.get("title", ""), text=(last or {}).get("text", ""))

    def _finished(self, chat: Chat, event: dict) -> str:
        """A chat is done or stopped: the team's chat hears it. What Abdoh says about it, when
        it speaks up ("")."""
        said = self._done_notice(chat, event)
        asks = said.startswith(("Codoh asks", "Codoh has a question"))
        went_wrong = said.startswith("Codoh stopped")
        self._team(chat, "waiting" if asks else "error" if went_wrong else "done", said)
        return said if self._speaks_up(chat) else ""

    def _team(self, chat: Chat, kind: str, said: str) -> None:
        """News for the team's chat (codoh/engine/bots.py), unless the user looks at it now."""
        if not chat.data.get("muted") and not self.seen(chat.data.get("id", "")):
            project = Path(project_of(chat.data)).name
            self.bots.tell(kind, str(chat.data.get("title") or NEW_CHAT), project, said)

    def _tell_done(self, said: str, chat: Chat) -> None:
        """A chat is done: a short reply is said as it is (without paths and Markdown); a long
        one, or one full of paths, links and code, is first summed up in a sentence or two by
        Abdoh's AI, on a thread of its own (story 245). No AI, or it fails: the reply's first
        whole sentences."""
        from codoh.engine import voice as codoh_voice

        if self.quiet.holds(chat):
            return  # before the AI sums it up: nobody would hear that
        if not said.startswith("Codoh is done:") or self.ask_ai is None:
            self._tell(said, chat=chat)
            return
        with chat.lock:
            last = next((i.get("text") or "" for i in reversed(chat.items)
                         if i.get("kind") == "assistant" and i.get("text")), "")  # fmt: skip
            task = next((i.get("text") or "" for i in reversed(chat.items)
                         if i.get("kind") == "user" and i.get("text")), "")  # fmt: skip
        if not codoh_voice.wants_summary(last):
            self._tell(said, chat=chat)
            return

        def work() -> None:
            text = said
            try:
                raw = self.ask_ai(codoh_voice.summary_prompt(last, task), self.summary_wait)
                summary = codoh_voice.clean_summary(raw)
                if summary:
                    text = f"Codoh is done: {summary}"
            except Exception:
                log.debug("Codoh: summing up a reply failed", exc_info=True)
            self._tell(text, chat=chat)

        thread = threading.Thread(target=work, name="codoh-summary", daemon=True)
        self._namers = [t for t in self._namers if t.is_alive()] + [thread]
        thread.start()

    def _tell(self, text: str, still=None, chat: Chat | None = None) -> None:
        """Codoh says it when Abdoh isn't talking, if `still()` is still true then (it still
        waits for that OK), and hears what you answer (CodohVoiceService.speak_notice). A chat
        the phone sent to: the phone is told instead, and nothing is said here."""
        if self.quiet.holds(chat):
            return
        phone = self.on_phone_notice
        if chat is not None and still is not None and text:
            self.asked_aloud = chat.data.get("id", "")
        if chat is not None and chat.phone and phone is not None and text and self._at_laptop():
            log.info("Codoh: the user is at the computer, so it isn't sent to the phone")
            phone = None  # Abdoh's window is in front of them: said here, not on the phone
        if chat is not None and chat.phone and phone is not None and text:
            log.info("Codoh: telling the phone: %s", text)
            try:
                phone(chat.data.get("id", ""), text)
            except Exception:
                log.exception("Couldn't tell the phone about Codoh")
            return
        if chat is not None and phone is not None and text and self._away():
            log.info("Codoh: the user is away, telling their phones: %s", text)
            try:
                phone(chat.data.get("id", ""), text, True)
            except Exception:
                log.exception("Couldn't tell the phones about Codoh")
        hook = self.on_notice
        if hook is None or not text:
            return
        log.info("Codoh: telling the user: %s", text)
        try:
            hook(text, still, chat.data.get("id", "") if chat is not None else "")
        except Exception:
            log.exception("Couldn't tell the user about Codoh")

    # ----- housekeeping -----

    def _close_idle(self) -> None:
        now = time.monotonic()
        with self._lock:
            chats = list(self._chats.values())
        for chat in chats:
            if not chat.lock.acquire(blocking=False):
                continue  # something happens in it: not idle
            try:  # with its lock: a message sent now waits, and starts the agent again
                agent = chat.proc
                if agent is None or chat.running:
                    continue
                if hasattr(agent, "in_use") and agent.in_use():
                    continue  # what it started in the background still runs
                if now - getattr(agent, "last_used", now) > IDLE_SECONDS and agent.alive():
                    log.info("Codoh: closing a chat's %s after a quiet while", agent.agent)
                    agent.close()
            finally:
                chat.lock.release()

    # ----- commands that never end (a shell waiting for input nobody gives it) -----

    def _command_limit(self) -> float:
        try:
            return max(0.0, float(getattr(self.cfg, "command_limit_minutes", 10) or 0)) * 60
        except (TypeError, ValueError):
            return 600.0

    def _watch_commands(self) -> None:
        """Started with the first tool an agent runs: every so often, a command running past
        the limit is stopped, and only it: the agent hears it failed and goes on."""
        if self._watching_commands or not self._command_limit():
            return
        self._watching_commands = True

        def watch() -> None:
            while True:
                time.sleep(COMMAND_CHECK_SECONDS)
                try:
                    self.stop_stuck_commands()
                except Exception:
                    log.debug("Codoh: couldn't look for stuck commands", exc_info=True)

        threading.Thread(target=watch, name="codoh-command-limit", daemon=True).start()

    def stop_stuck_commands(self, now: float | None = None) -> int:
        """Stop each agent command that has run past the limit; how many were stopped."""
        limit = self._command_limit()
        if not limit:
            return 0
        now = time.time() if now is None else now
        with self._lock:
            chats = [c for c in self._chats.values() if c.running]
        stopped = 0
        for chat in chats:
            with chat.lock:
                late = [
                    i for i in chat.items
                    if i.get("kind") == "tool" and i.get("status") == "running"
                    and i.get("kind_of") == "command" and not i.get("timed_out")
                    and now - float(i.get("at") or now) > limit
                ]  # fmt: skip
                agents = [chat.proc, *(w.get("proc") for w in chat.workers.values())]
            if not late:
                continue
            roots = [pid for pid in map(self.proc_tree.agent_pid, filter(None, agents)) if pid]
            for item in late:
                shells = [
                    s for root in roots for s in self.proc_tree.stuck_shells(root, item["at"])
                ]
                for shell in shells:
                    if self.proc_tree.kill_tree(shell.pid):
                        stopped += 1
                with chat.lock:
                    item["timed_out"] = True  # asked once: a shell not found isn't tried again
                    if shells:
                        minutes = round(limit / 60)
                        log.info("Codoh: stopped a command after %d min: %s", minutes,
                                 str(item.get("title", ""))[:120])  # fmt: skip
                        chat.add("note", text=STUCK_NOTE.format(minutes=minutes))
                    chat.bump(item)
        return stopped

    def close_all(self) -> None:
        self.let_go()
        self.digests.close()
        with self._lock:
            chats = list(self._chats.values())
        for chat in chats:
            if chat.proc is not None:
                chat.proc.close()
            self._no_boxes(chat)
            for worker in list(chat.workers.values()):
                if worker.get("proc") is not None:
                    worker["proc"].close()
            chat.workers.clear()
        self.terminals.close_all()
        if self._preview_proxy is not None:
            self._preview_proxy.close()
            self._preview_proxy = None
        for chat_id in list(self._ptys):
            self._close_ptys(chat_id)
        self.tunnel.stop()

    # ----- High-priority workbench helpers (Design Mode, PTY/CLI, Issues) -----

    def _close_ptys(self, chat_id: str) -> None:
        with self._lock:
            tabs = self._ptys.pop(chat_id, None) or {}
        for sess in tabs.values():
            sess.close()

    def preview_proxy_url(self, target_url: str) -> dict:
        from codoh.engine.preview_proxy import PreviewDesignProxy

        with self._lock:
            if self._preview_proxy is None:
                self._preview_proxy = PreviewDesignProxy()
            proxy = self._preview_proxy
        return proxy.proxy_url(target_url)

    def pty_new(
        self,
        chat_id: str,
        name: str = "",
        *,
        argv: list[str] | None = None,
        cols: int = 100,
        rows: int = 28,
        env: dict[str, str] | None = None,
    ) -> dict:
        from codoh.engine.pty_term import PtyTerminalSession

        folder = self._terminal_folder(chat_id)
        if folder is None:
            return {"ok": False, "error": "Open a chat in an existing folder first."}
        with self._lock:
            tabs = self._ptys.setdefault(chat_id, {})
            if len(tabs) >= 6:
                return {"ok": False, "error": "Too many interactive terminals open."}
            tid = f"pty{len(tabs) + 1}"
            while tid in tabs:
                tid = f"{tid}x"
            sess = PtyTerminalSession(
                folder,
                term_id=tid,
                name=name or f"PTY {len(tabs) + 1}",
                argv=argv,
                cols=cols,
                rows=rows,
                extra_env=env,
            )
            tabs[tid] = sess
        try:
            snap = sess.start()
        except OSError as e:
            with self._lock:
                tabs.pop(tid, None)
            return {"ok": False, "error": f"Couldn't start it: {e.strerror or e}"}
        snap["sessions"] = [
            {"id": s.id, "name": s.name, "running": s.running, "backend": s.backend_kind}
            for s in tabs.values()
        ]
        return snap

    def pty_agent_cli(self, chat_id: str, cols: int = 100, rows: int = 28) -> dict:
        from codoh.engine.pty_term import agent_cli_command

        chat = self._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": "Chat not found."}
        folder = self._terminal_folder(chat_id)
        if folder is None:
            return {"ok": False, "error": "Open a chat in an existing folder first."}
        agent = str(chat.data.get("agent") or "claude")
        if chat.running:  # two of them in one session would write over each other
            return {"ok": False, "error": BUSY}
        if agent == "custom":  # its own program, without what makes it talk to Codoh
            spec = self.own_agents.get(chat.data.get("model", ""))
            exe = self.own_agents.exe(spec) if spec else None
            if exe is None or not spec["args"]:
                return {"ok": False, "error": "This agent has no program of its own to open."}
            return self.pty_new(chat_id, spec["name"], argv=[str(exe)], cols=cols, rows=rows)
        find = {"claude": self.claude_exe, "codex": self.codex.exe, "antigravity": self.agy.exe,
                "opencode": self.opencode.exe}.get(agent)  # fmt: skip
        exe = find() if find is not None else None
        if exe is None:
            return {"ok": False, "error": f"{NAMES.get(agent, agent)} isn't installed."}
        sid = str((chat.data["sessions"].get(chat.key) or {}).get("session") or "")
        spec = agent_cli_command(agent, sid, folder, exe)
        env = {}
        if chat.data["account"] == "openrouter" and self.cfg.openrouter_api_key:
            from abdoh_core.ai.agents import opencode

            key = self.cfg.openrouter_api_key
            if agent == "claude":
                env = dict(opencode.claude_env(key))
            elif agent == "codex":
                env = dict(opencode.codex_env(self.cfg.app_dir, key))
        with chat.lock:  # its own one lets go of the session; the next message takes it up again
            proc, chat.proc = chat.proc, None
        if proc is not None:
            proc.close()
        res = self.pty_new(
            chat_id, name=spec["label"], argv=spec["argv"], cols=cols, rows=rows, env=env
        )
        res["cli"] = spec
        return res

    def pty_input(self, chat_id: str, term_id: str, data: str) -> dict:
        sess = (self._ptys.get(chat_id) or {}).get(term_id)
        if sess is None:
            return {"ok": False, "error": "Interactive terminal not found."}
        return sess.write(data)

    def pty_resize(self, chat_id: str, term_id: str, cols: int, rows: int) -> dict:
        sess = (self._ptys.get(chat_id) or {}).get(term_id)
        if sess is None:
            return {"ok": False, "error": "Interactive terminal not found."}
        return sess.resize(cols, rows)

    def pty_poll(self, chat_id: str, term_id: str, since: int = 0) -> dict:
        tabs = self._ptys.get(chat_id) or {}
        sess = tabs.get(term_id)
        if sess is None:
            return {"ok": False, "error": "Interactive terminal not found."}
        snap = sess.poll(since)
        snap["sessions"] = [
            {"id": s.id, "name": s.name, "running": s.running, "backend": s.backend_kind}
            for s in tabs.values()
        ]
        return snap

    def pty_close(self, chat_id: str, term_id: str) -> dict:
        with self._lock:
            tabs = self._ptys.get(chat_id) or {}
            sess = tabs.pop(term_id, None)
        if sess is not None:
            sess.close()
        return {"ok": True, "closed": sess is not None}

    def issues(self, folder: str, provider: str, query: str) -> dict:
        """The open issues of the project's tracker, with the keys you gave Codoh."""
        from abdoh_core.env import read_api_key
        from codoh.engine import issues as issue_mod

        keys = {k.lower(): read_api_key(self.cfg.app_dir, k) or "" for k in issue_mod.KEYS}
        return issue_mod.list_issues(folder, provider, query, **keys)

    def start_issue(self, folder: str, issue: dict, *, use_copy: bool = True) -> dict:
        from codoh.engine import issues as issue_mod

        if not isinstance(issue, dict) or not str(issue.get("title") or "").strip():
            return {"ok": False, "error": "Missing issue details."}
        ident = str(issue.get("id") or "").strip()
        title = f"{ident} {issue['title']}".strip()[:80]
        created = self.new_chat(folder=folder)
        if not created.get("ok"):
            return created
        cid = created["chat"]["id"]
        if title:
            self.rename(cid, title)
        copy_res = None
        if use_copy:
            copy_res = self.copies.start(cid)
            if not copy_res.get("ok"):  # never in the project itself, when a copy was asked for
                self.delete(cid)
                return {"ok": False, "error": copy_res.get("error") or "Couldn't make a copy."}
        prompt = issue_mod.issue_prompt(issue)
        sent = self.send(cid, prompt)
        return {
            "ok": bool(sent.get("ok", True)),
            "chat_id": cid,
            "chat": created["chat"],
            "copy": copy_res,
            "sent": sent,
        }

    # ----- secrets in a chat (codoh/engine/secrets.py) -----

    def _keep_secrets(self, chat: Chat, names: list[str]) -> bool:
        """The chat uses these; True when one is new."""
        there = chat.data.setdefault("secrets", []) if names else chat.data.get("secrets") or []
        new = [n for n in names if n not in there]
        there.extend(new)
        return bool(new)

    def _give_secrets(self, chat: Chat, names: list[str], place: str) -> None:
        """What a message uses, for the agent's program: it starts anew when there's a new one
        (and goes on in its session)."""
        if names and place == where.CLOUD:
            raise RuntimeError(NO_SECRETS_AWAY)
        if self._keep_secrets(chat, names) and chat.proc is not None:
            chat.proc.close()
            chat.proc = None

    def _no_secrets(self, chat: Chat, event: dict) -> dict:
        """What an agent says, without the secrets' values. What it asks to run is kept as it
        is, for the answer."""
        clean = self.secrets.redact(event)
        if event.get("type") == "approval" and clean.get("input") != event.get("input"):
            chat.asked[event.get("id", "")] = event.get("input")
        return clean

    @staticmethod
    def _asked_input(chat: Chat, event: dict) -> dict:
        return chat.asked.pop(event.get("id", ""), None) or event.get("input") or {}

    def secret_set(self, name: str, value: str, env_var: str = "") -> dict:
        saved = self.secrets.set_secret(name, value, env_var=env_var)
        if saved.get("ok"):  # an agent that has the old one starts anew with its next message
            with self._lock:
                using = [c for c in self._chats.values()
                         if name in (c.data.get("secrets") or [])]  # fmt: skip
            for chat in using:
                with chat.lock:
                    if chat.proc is not None and not chat.running:
                        chat.proc.close()
                        chat.proc = None
        return saved

    # ----- goals (codoh/engine/goals.py) -----

    def _goal_cant(self, chat: Chat, goal: dict, by_voice: bool, by_phone: bool) -> str:
        """Why this goal can't start ("": it can)."""
        if not goal["objective"]:
            return 'Say the goal: /goal make the tests pass --verify "pytest -q"'
        if chat.running:
            return BUSY
        if where.choice(chat.data.get("where")) == where.CLOUD:
            return "Goals run on this computer: pick that under “Where it runs” first."
        typed = not by_voice and (not by_phone or policy.phone_terminal(self.cfg))
        if goal["verify"] and not typed:
            return "A check with --verify runs a command, so type it in Codoh's window."
        return ""

    def goal_stop(self, chat_id: str) -> dict:
        """The goal is let go; a reply for it that runs is stopped."""
        chat = self._chat(chat_id)
        if chat is None or not goals.going(chat.data.get("goal")):
            return {"ok": False, "error": "This chat has no goal now."}
        with chat.lock:
            self._goal_ends(chat, "stopped")
            running = chat.running
        return self.stop(chat_id) if running else {"ok": True}

    def goal_go_on(self, chat_id: str) -> dict:
        """A goal that stopped (you, an error, Codoh was closed, its replies were used up) goes
        on, with as many replies again when they were."""
        chat = self._chat(chat_id)
        goal = chat.data.get("goal") if chat is not None else None
        if not goal or goal["state"] == "done":
            return {"ok": False, "error": "This chat has no goal now."}
        with chat.lock:
            if chat.running:
                return {"ok": False, "error": BUSY}
            if goal["turn"] >= goal["max_turns"]:
                goal["max_turns"] = goal["turn"] + goals.USUAL_TURNS
            goal.update(state="checking", said=False)
            chat.bump()
            self._save(chat)
        self._background(lambda: self._goal_next(chat))
        return {"ok": True, "goal": goal}

    def _goal_ends(self, chat: Chat, state: str, note: str = "") -> None:
        chat.data["goal"]["state"] = state
        if note:
            chat.add("note", text=note)
        chat.bump()
        self._save(chat)

    def _goal_said(self, chat: Chat) -> None:
        """The reply is over: whether it says the goal is reached (that mark isn't shown)."""
        goal = chat.data.get("goal")
        if not goals.going(goal) or chat.section:
            return
        goal["said"] = False
        for item in reversed(chat.items):
            if item.get("kind") == "user":
                return
            if item.get("kind") == "assistant":
                said, text = goals.said_done(item.get("text") or "")
                if said:
                    goal["said"], item["text"] = True, text
                    chat.bump(item)
                    return

    def _goal_over(self, chat: Chat, event: dict) -> bool:
        """After a reply with nothing waiting to be sent: does its goal go on (`_goal_next`)?
        It ends with a Stop or an error; a question waits for its answer first."""
        goal = chat.data.get("goal")
        if not goals.going(goal) or chat.section:
            return False
        if event.get("stopped"):
            self._goal_ends(chat, "stopped")
            return False
        if event.get("error") or event.get("limit"):
            if not chat.data.get("goes_on_at"):  # else it goes on when the limit resets
                self._goal_ends(chat, "failed")
            return False
        if any(i.get("by_text") and i.get("state") == "waiting" for i in chat.items[-6:]):
            return False
        goal["state"] = "checking"
        chat.bump()
        return True

    def _goal_next(self, chat: Chat) -> None:
        """Run the goal's check, then: reached, over, or the next message."""
        goal = chat.data["goal"]
        worked, output = (None, "")
        if goal["verify"]:
            worked, output = goals.check(goal, chat.data["folder"])
        output = self.secrets.redact(output)
        with chat.lock:
            if chat.gone or goal["state"] != "checking" or chat.data.get("goal") is not goal:
                return
            goal["check"] = "" if worked is None else "passed" if worked else "failed"
            if chat.running:  # you wrote something meanwhile: after that reply
                goal["state"] = "active"
                return
            turns = f"{goal['turn']} {'reply' if goal['turn'] == 1 else 'replies'}"
            if goal.get("said") and worked is not False:
                self._goal_ends(chat, "done", f"Goal reached after {turns}.")
            elif goal["turn"] >= goal["max_turns"]:
                why = f" `{goal['verify']}` still fails." if worked is False else ""
                self._goal_ends(chat, "used_up", f"The goal isn't reached after {turns}.{why}")
            else:
                goal.update(state="active", turn=goal["turn"] + 1)
            going = goal["state"] == "active"
            by_voice, by_phone = chat.voice, chat.phone
            if not going:
                said = self._finished(chat, {})
        if going:
            sent = self.send(chat.data["id"], goals.next_message(goal, worked, output),
                             by_voice=by_voice, by_phone=by_phone, by_itself=True,
                             goal_turn=goal["turn"])  # fmt: skip
            if not sent.get("ok"):
                with chat.lock:
                    self._goal_ends(chat, "failed", str(sent.get("error") or ""))
        elif said:
            self._tell_done(said, chat)

    # ----- several chats for one task, other computers, your own agents -----

    def workspace_task(self, ws_id: str, prompt: str) -> dict:
        from codoh.engine import workspaces

        there = workspaces.find(self.cfg.app_dir, ws_id)
        if there is None:
            return {"ok": False, "error": "That workspace isn't there any more."}
        return self.together.task(there, prompt)

    def ssh_terminal(self, host_id: str, folder: str = "", cols: int = 100, rows: int = 28) -> dict:
        """A terminal on another computer. It belongs to no chat: its place is "ssh:<host>"."""
        from codoh.engine import ssh_remote

        host = ssh_remote.find(self.cfg.app_dir, host_id)
        if host is None:
            return {"ok": False, "error": "That computer isn't in your list any more."}
        try:
            argv = ssh_remote.terminal_command(host, folder)
        except OSError as e:
            return {"ok": False, "error": str(e)}
        opened = self.pty_new(f"ssh:{host_id}", host["name"], argv=argv, cols=cols, rows=rows)
        return {**opened, "chat_id": f"ssh:{host_id}"}


CodohManager = Codoh
