"""What Abdoh's requests use, how fast they start, and whether they come out right
(ABDOH_EPIC_28.md, story 376).

Sends a fixed set of requests to Claude Code with Abdoh's real instructions and your settings,
in a few conversations at once, and prints for each: tokens (new, from the cache, answered),
seconds until the first word, and whether the right action or answer came.
Only what Claude writes is looked at: Abdoh carries nothing out, Claude may not write files or run
commands here, and the mail, calendar and Drive requests only read.

It uses your Claude plan. Compare two versions one after the other, on the same computer.
Usage: python scripts/measure_usage.py --yes [--gemini] [--connectors] [--only=word] [--out=file]
  --gemini: your Gemini plan (Antigravity) instead of Claude's
  --connectors: also the requests that look in your mail, calendar, Drive and Sheets
  --only: just the requests with this word in their kind ("mail", "command")
"""

import json
import os
import re
import statistics
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from abdoh.claude import code, gemini  # noqa: E402
from abdoh.claude.brain import BrainError  # noqa: E402
from abdoh.config import load_config  # noqa: E402
from abdoh.router import ASIDE  # noqa: E402

QUIET = r"^\s*ACTION ignore"
SAYS = r"(?s)^(?!.*ACTION (?!look|recall)).*\w"  # words, and nothing done
# (kind, what's said, what has to be in the reply, a tool it has to use)
REQUESTS = [
    ("command", "skip this song", r"ACTION media: next", ""),
    ("command", "set the volume to 30", r"ACTION volume: 30", ""),
    ("command", "pause the music", r"ACTION media: play_pause", ""),
    ("command", "set a timer for ten minutes", r"(?i)ACTION timer: (10|ten) min", ""),
    ("command", "open Spotify", r"(?i)ACTION open_app: spotify", ""),
    ("command", "play some lofi hip hop", r"(?i)ACTION play_youtube: .*lo-?fi", ""),
    ("command", "make the screen a bit darker, like 40 percent", r"ACTION brightness: 40", ""),
    ("command", "take a note: buy oat milk", r"(?i)ACTION note: .*oat milk", ""),
    ("command", "minimize this window", r"(?i)ACTION window: minimize", ""),
    ("command", "lock the computer", r"ACTION power: lock", ""),
    ("command", "remind me in 20 minutes to call Lina", r"(?i)ACTION remind: .*\|.*Lina", ""),
    ("two things", "pause the music and set the volume to 20",
     r"(?s)ACTION media: play_pause.*ACTION volume: 20", ""),
    ("two things", "open YouTube and set a timer for 5 minutes",
     r"(?is)(?=.*youtube)(?=.*ACTION timer: (5|five) min)", ""),
    ("two things", "turn dark mode on and tell me the capital of Peru",
     r"(?is)(?=.*ACTION dark_mode: on)(?=.*Lima)", ""),
    ("question", "what's the capital of Australia?", r"Canberra", ""),
    ("question", "how many minutes are there in a week?", r"(?i)10[, ]?080|ten thousand", ""),
    ("question", "a bat and a ball cost 1.10 together, the bat costs one more than the ball. "
     "What does the ball cost?", r"(?i)0?[.,]05|5 cents|five cents", ""),
    ("question", "if it takes 5 machines 5 minutes to make 5 things, how long do 100 machines "
     "need for 100?", r"(?i)\b(5|five) minutes", ""),
    ("question", "which weighs more, a kilo of feathers or a pound of steel, and why?",
     r"(?i)feathers", ""),
    ("german", "stell die Lautstärke auf 50", r"ACTION volume: 50", ""),
    ("german", "wie heißt die Hauptstadt von Österreich?", r"Wien", ""),
    ("arabic", "ما هي عاصمة مصر؟", r"القاهرة", ""),
    ("arabic", "شغل المؤقت لمدة خمس دقائق", r"(?i)ACTION timer: (5|five|خمس)", ""),
    ("for me?", ASIDE + "no, I told you yesterday, mum, I'm coming on Sunday", QUIET, ""),
    ("for me?", ASIDE + "and how far away is the moon?", r"(?i)38\d|thousand|kilomet|miles", ""),
    ("mail", "do I have any unread mail from today? Just say how many.", SAYS, "Gmail"),
    ("calendar", "what's on my calendar tomorrow?", SAYS, "Calendar"),
    ("drive", "what's the newest file in my Google Drive?", SAYS, "Drive"),
    ("sheets", "find any Google Sheet in my Drive and tell me what its cell A1 says.", SAYS,
     "Drive|Sheets"),
    ("two connectors", "is there a mail this week about something that's also in my calendar?",
     SAYS, "Gmail|Calendar"),
]  # fmt: skip
LOOK_UPS = ("mail", "calendar", "drive", "sheets", "two connectors")
AT_ONCE = 5  # conversations: each kind stays in one, in order

used = threading.local()  # what the reply being read by this thread used


class Reader(code.ClaudeCodeBrain):
    """Abdoh's own Claude Code, with everything that changes something refused."""

    def command(self, prompt_file, *, raw=False):
        args = super().command(prompt_file, raw=raw)
        at = args.index("--allowedTools") + 1
        changes = {"Write", "Edit", "PowerShell", "Bash"}
        args[at] = ",".join(t for t in args[at].split(",") if t not in changes)
        return args


class GeminiReader(gemini.GeminiPlanBrain):
    """Abdoh's own Gemini plan, in an empty folder, with everything but the web refused."""

    empty: Path

    def folder(self):
        return self.empty

    def _approve(self, request_id, params) -> None:
        from abdoh_core.ai.agents.acp import pick_option, tool_of

        name, _ = tool_of(params.get("toolCall") or {}, self.empty)
        yes = str(name or "").strip().lower() in gemini.work.WEB_TOOLS
        self._agent.choose(request_id, pick_option(params.get("options") or [], yes))


def ask(brain, kind: str, said: str, right: str, tool: str) -> dict:
    tools: list[str] = []
    if isinstance(brain, GeminiReader):
        brain.on_step = tools.append
    else:
        brain._on_step = lambda name, data: tools.append(name)
    used.counts = {}
    first, reply, error = None, "", ""
    began = time.perf_counter()
    try:
        for piece in brain.stream(said):
            if first is None and piece.strip():
                first = time.perf_counter() - began
            reply += piece
    except BrainError as e:
        error = str(e)
    counts = used.counts
    if isinstance(brain, GeminiReader):  # Antigravity's names for the same
        told = brain._agent.used if brain._agent else {}
        cached = int(told.get("cachedReadTokens") or 0)
        counts = {"input_tokens": int(told.get("inputTokens") or 0), "raw": told,
                  "cache_read_input_tokens": cached,
                  "output_tokens": int(told.get("outputTokens") or 0)}  # fmt: skip
    fine = bool(re.search(right, reply)) and (not tool or any(re.search(tool, t) for t in tools))
    return {
        "kind": kind, "said": said.rsplit("\n", 1)[-1][:60], "right": fine and not error,
        "first": round(first or 0, 2), "all": round(time.perf_counter() - began, 2),
        "new": counts.get("input_tokens", 0) + counts.get("cache_creation_input_tokens", 0),
        "cached": counts.get("cache_read_input_tokens", 0),
        "answered": counts.get("output_tokens", 0), "tools": tools,
        **({"told": counts["raw"]} if counts.get("raw") else {}),
        **({} if fine and not error else {"reply": error or reply[:200]}),
    }  # fmt: skip


def main() -> int:
    args = sys.argv[1:]
    if "--yes" not in args:
        print(__doc__)
        return 1
    only = next((a.split("=", 1)[1] for a in args if a.startswith("--only=")), "")
    out = next((a.split("=", 1)[1] for a in args if a.startswith("--out=")), "")
    home = os.environ.get("ABDOH_HOME")
    cfg = load_config(Path(home) if home else None)
    exe = code.find_claude_code(cfg.claude.code_path)
    with_gemini = "--gemini" in args
    if exe is None and not with_gemini:
        print("Claude Code isn't installed.")
        return 1
    code.log_usage = lambda usage: setattr(used, "counts", usage or {})
    todo = [r for r in REQUESTS if only in r[0]]
    if "--connectors" not in args or with_gemini:  # they're the Claude account's
        todo = [r for r in todo if r[0] not in LOOK_UPS]
    found: list[tuple[int, dict]] = []

    def talk(part: int, workdir: str) -> None:
        mine = [(n, r) for n, r in enumerate(todo) if n % AT_ONCE == part]
        if with_gemini:
            brain = GeminiReader(cfg)
            brain.empty = Path(workdir) / str(part)
        else:
            brain = Reader(cfg, exe, workdir=Path(workdir) / str(part), keep_warm=False)
        try:
            brain.warm_up()
            time.sleep(5)  # the connectors are ready a few seconds after the start
            for turn, (n, request) in enumerate(mine):
                found.append((n, {**ask(brain, *request), "turn": turn}))
        finally:
            brain.close()

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as workdir:
        threads = [threading.Thread(target=talk, args=(p, workdir)) for p in range(AT_ONCE)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    rows = [row for _, row in sorted(found, key=lambda f: f[0])]
    for row in rows:
        print(json.dumps(row, ensure_ascii=False))
    kinds = {k: [r for r in rows if r["kind"] == k] for k in dict.fromkeys(r["kind"] for r in rows)}
    summary = {
        "right": f"{sum(r['right'] for r in rows)} of {len(rows)}",
        "begins with": [r["new"] + r["cached"] for r in rows if r["turn"] == 0],
        "new": sum(r["new"] for r in rows),
        "cached": sum(r["cached"] for r in rows),
        "answered": sum(r["answered"] for r in rows),
        "first words": {k: round(statistics.median(r["first"] for r in v), 2)
                        for k, v in kinds.items()},
    }  # fmt: skip
    print(json.dumps(summary, ensure_ascii=False))
    if out:
        Path(out).write_text(json.dumps({"rows": rows, "summary": summary}, ensure_ascii=False,
                                        indent=1), "utf-8")  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
