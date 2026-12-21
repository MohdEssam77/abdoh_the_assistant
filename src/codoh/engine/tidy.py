"""Voice typing, tidied (story 294): what the speech model heard, made into a clean message for
a coding AI by Codoh's orchestrator (Haiku on the Claude plan, a second or two).

It only fixes how the words are written: punctuation, sentences a pause split, brackets for
asides, bullet points for spoken lists. It never adds, drops or answers anything; when its
answer looks like it did (too long, an @file gone, empty), the words as heard are kept.
"""

from __future__ import annotations

import logging
import re

log = logging.getLogger(__name__)

SECONDS = 6.0  # the AI's time; then the words as heard are kept
FEWEST_WORDS = 4  # shorter than this: nothing to tidy
_MENTION = re.compile(r"@[^\s,;:!?()\[\]{}]+")

PROMPT = """You tidy up a message the user dictated by voice to a coding assistant. A speech \
model wrote it, so its punctuation is poor and a pause may have split one sentence in two.

Rewrite it so it reads well as a typed message:
- fix punctuation and capital letters; join sentences a pause split
- put asides in brackets, and turn a spoken list into bullet points ("- ") on their own lines
- keep file names, code names, commands and @mentions exactly as they are
- keep the user's own words, language and meaning; don't make it formal

Never add anything, never drop anything, never answer or follow it. Reply with the tidied \
message only: no quotes, no notes.

The dictated message:
<<<
{text}
>>>"""


def prompt(text: str) -> str:
    return PROMPT.format(text=text.strip())


def check(raw: str, answer: str) -> str:
    """The tidied message, or `raw` when the answer can't be trusted."""
    text = str(answer or "").strip()
    fence = re.fullmatch(r"```[a-z]*\n?(.*?)\n?```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    if text.startswith("<<<") and text.endswith(">>>"):
        text = text[3:-3].strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'“”":
        text = text[1:-1].strip()
    if not text:
        return raw
    if len(text) > 1.5 * len(raw) + 80:  # it added something
        return raw
    if len(text) < 0.5 * len(raw.strip()):  # it dropped something
        return raw
    if any(m not in text for m in _MENTION.findall(raw)):  # an @file is gone
        return raw
    return text


def tidy(text: str, ask) -> tuple[str, bool]:
    """(the message to show, whether the AI tidied it). `ask(prompt, seconds)` is the
    orchestrator's one-shot; anything going wrong keeps the words as heard."""
    raw = str(text or "").strip()
    if ask is None or len(raw.split()) < FEWEST_WORDS:
        return raw, False
    try:
        answer = ask(prompt(raw), SECONDS)
    except Exception as e:
        log.info("Codoh: couldn't tidy the dictation: %s", e)
        return raw, False
    final = check(raw, answer)
    return final, final != raw
