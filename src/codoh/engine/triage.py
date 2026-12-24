"""Where a message written while Codoh works goes (ABDOH_EPIC_17.md, story 240).

Routes:
- "steer": added to the task the agent is doing now.
- "side": a question answered on the side, without disturbing the agent.
- "after": sent when the reply ends (the queue).
- "noted": an acknowledgement; nothing is sent.
- "stop": stops the reply and sends this instead. Only the user picks it; Auto never does.

Auto tries quick rules first, then asks the AI once (JSON: {"route", "why"}). When that's
unclear or slow, the message is queued ("after"), so nothing is lost.
"""

from __future__ import annotations

import json
import re
import threading

from codoh.engine import replies

ROUTES = ("steer", "side", "after", "noted", "stop")
AUTO_ROUTES = ("steer", "side", "after", "noted")  # what the AI may pick
AI_SECONDS = 6.0

_ACK_WORD = (
    r"(?:ok(?:ay)?|kk?|thanks?(?: you)?(?: so much| a lot)?|thx|ty|cool|nice(?: one| work)?|"
    r"great(?: work| job)?|good(?: work| job)?|perfect|awesome|got it|sounds good|looks good|"
    r"lgtm|sure|yes|yep|yeah|all ?right|fine|well done)"
)
_ACK_SIGN = r"(?:👍|🙏|👌|🔥|❤️|✅|💯)"
# one or more of them: "ok, thanks!", "great, thank you 👍" (never two ways to read the same
# letters, so a long "kkkkkk" can't hold it up)
_ACK = re.compile(
    rf"^(?:{_ACK_WORD}|{_ACK_SIGN})(?:[\s,!.]+{_ACK_WORD}|[\s,!.]*{_ACK_SIGN})*[\s!.]*$",
    re.IGNORECASE,
)
_EMOJI_ONLY = re.compile(r"^[\W_]+$")
_AFTER = re.compile(
    r"^(after (that|this)|when you'?re done|once you'?re done|when (it'?s|that'?s) done|"
    r"after you'?re done|next,|next:|next\b|then,|later,|afterwards,?|when finished)",
    re.IGNORECASE,
)
_AFTER_ANYWHERE = re.compile(
    r"\b(when you'?re (done|finished)|once (you'?re|that'?s|it'?s) (done|finished)|"
    r"after (you finish|that's done|this is done))\b",
    re.IGNORECASE,
)
_STOP = re.compile(r"^(stop|cancel|abort|halt|stop it|stop that|wait,? stop)[\s!.]*$", re.I)
_QUESTION_ABOUT_WORK = re.compile(
    r"^(what|why|how|which|where|are you|is it|did you|do you|have you|can you explain|"
    r"what'?s)\b.*\b(doing|working on|done so far|you('re| are)|it|this|that|status|"
    r"progress|step|file|change|using|now)\b.*\?\s*$",
    re.IGNORECASE,
)
_ORDERS = re.compile(
    r"^(also|and|add|use|don'?t|do not|make sure|remember|instead|actually|please also|"
    r"oh and|plus|but)\b",
    re.IGNORECASE,
)


def rules(text: str) -> str | None:
    """The route the quick rules give, or None when they can't tell."""
    t = " ".join(replies.own_words(text).split())
    if not t:
        return None
    if _STOP.match(t):
        return "stop"
    if _ACK.match(t) or (len(t) <= 4 and _EMOJI_ONLY.match(t)):
        return "noted"
    if _AFTER.match(t) or _AFTER_ANYWHERE.search(t):
        return "after"
    if _QUESTION_ABOUT_WORK.match(t) and not _ORDERS.match(t):
        return "side"
    return None


def prompt(task: str, doing: str, last: str, message: str) -> str:
    """What the AI is asked, with the task that runs, what the agent does now, its last
    lines, and the message."""
    return (
        "A coding agent is working on a task. While it works, the user wrote a message.\n"
        "Decide where the message goes. Routes:\n"
        '- "steer": it changes or adds to the running task (the agent should get it now).\n'
        '- "side": a question that can be answered without the agent (about what it does, '
        "the code, a concept). The agent isn't disturbed.\n"
        '- "after": a new, separate request for when the agent is done.\n'
        '- "noted": just an acknowledgement or a reaction, nothing to do.\n'
        'When unsure, pick "after".\n\n'
        f"The task: {task[:600] or '(unknown)'}\n"
        f"What it's doing now: {doing[:200] or '(unknown)'}\n"
        f"Its last lines: {last[-600:] or '(none yet)'}\n"
        f"The message: {message[:800]}\n\n"
        'Answer with JSON only, like {"route": "steer", "why": "a few words"}.'
    )


def parse(raw: str) -> tuple[str, str] | None:
    """The AI's answer as (route, why); None when it's not one of the routes it may pick."""
    text = str(raw or "").strip()
    found = re.search(r"\{.*\}", text, re.DOTALL)
    if found:
        try:
            data = json.loads(found.group(0))
        except ValueError:
            data = None
        if isinstance(data, dict):
            route = str(data.get("route") or "").strip().lower()
            if route in AUTO_ROUTES:
                return route, " ".join(str(data.get("why") or "").split())[:120]
            return None
    word = text.strip("\"'` .").lower()
    return (word, "") if word in AUTO_ROUTES else None


def decide(
    message: str,
    ask_ai=None,
    task: str = "",
    doing: str = "",
    last: str = "",
    seconds: float = AI_SECONDS,
) -> tuple[str, str]:
    """(route, why) for a message written while the agent works: the rules, then one AI
    call, then "after" so nothing is lost. `ask_ai(prompt, seconds) -> str`."""
    quick = rules(message)
    if quick is not None:
        return quick, "rule"
    if ask_ai is None:
        return "after", "no AI"
    answer: list[str] = []

    def work() -> None:
        try:
            asked = prompt(task, doing, last, replies.short(message))
            answer.append(str(ask_ai(asked, seconds) or ""))
        except Exception:
            answer.append("")

    thread = threading.Thread(target=work, name="codoh-triage", daemon=True)
    thread.start()
    thread.join(seconds + 0.5)
    parsed = parse(answer[0]) if answer else None
    if parsed is None:
        return "after", "unclear" if answer else "slow"
    return parsed
