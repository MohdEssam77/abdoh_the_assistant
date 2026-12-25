"""Text normalization, wake word stripping, and fuzzy matching against command triggers."""

import re
from dataclasses import dataclass, field
from functools import lru_cache

from rapidfuzz import fuzz

from abdoh.commands.registry import PLACEHOLDER, Command

_PUNCT = re.compile(r"[^\w\s']")
_SPACES = re.compile(r"\s+")
_HESITATION_WORD = r"(?:uh+(?!\s+huh\b)|um+|uhm+|er+m?|ah+|eh+|hm+|mm+)"
_LEADING_HESITATION = re.compile(rf"^(?:{_HESITATION_WORD}\s+)+", re.I)
_LEADING_HESITATION_RAW = re.compile(rf"^(?:{_HESITATION_WORD}[\s,.!?-]+)+", re.I)
_ONLY_HESITATION = re.compile(rf"^{_HESITATION_WORD}(?:\s+{_HESITATION_WORD})*$", re.I)


def normalize(text: str) -> str:
    """Lowercase, drop punctuation, collapse whitespace."""
    text = _PUNCT.sub(" ", text.lower()).replace("'", "")
    return _SPACES.sub(" ", text).strip()


def strip_leading_fillers(text: str) -> str:
    """Drop leading vocal hesitations ('uh play the music' -> 'play the music') while leaving
    pure-filler utterances ('um', 'uh hmm', 'uh huh') intact."""
    if not text or _ONLY_HESITATION.fullmatch(text):
        return text
    return _LEADING_HESITATION.sub("", text).strip() or text


def strip_leading_fillers_raw(text: str) -> str:
    """Same as strip_leading_fillers(), preserving case and punctuation of the remainder."""
    if not text or _ONLY_HESITATION.fullmatch(normalize(text)):
        return text
    return _LEADING_HESITATION_RAW.sub("", text).strip() or text


def strip_wake_words(text: str, wake_words: list[str]) -> str:
    """Normalize text and remove wake phrases (whole words, longest first)."""
    text = normalize(text)
    for phrase in sorted({normalize(w) for w in wake_words if w.strip()}, key=len, reverse=True):
        text = re.sub(rf"\b{re.escape(phrase)}\b", " ", text)
    return _SPACES.sub(" ", text).strip()


def remove_wake_words(text: str, wake_words: list[str]) -> str:
    """Remove wake phrases but keep the original case and punctuation (for Claude).

    "Hey Abdoh, what's 15% of 80?" -> "what's 15% of 80?"

    Several lines are something pasted (a letter, code): only a name before it goes, the rest
    stays as it is, with its lines and spaces.
    """
    phrases = sorted({normalize(w) for w in wake_words if w.strip()}, key=len, reverse=True)
    lines = "\n" in text.strip()
    for phrase in phrases:
        words = r"[\s,.!?-]+".join(re.escape(w) for w in phrase.split())
        if lines:
            text = re.sub(rf"\A\s*{words}\b[ \t]*[,.:!]*[ \t]*\n*", "", text, flags=re.I)
            continue
        text = re.sub(rf"\b{words}\b,?", " ", text, flags=re.I)
    if lines:
        return text.strip()
    text = re.sub(r"\s+([,.!?])", r"\1", _SPACES.sub(" ", text))
    text = re.sub(r",([.!?])", r"\1", text)  # "pain, Abdoh?" -> "pain?"
    return text.strip().lstrip(",.!?- ").strip()


def score(text: str, trigger: str) -> float:
    """Similarity 0-100 between normalized text and a trigger.

    token_set_ratio tolerates extra words and word order, but scores 100 whenever all of a
    short trigger's words appear anywhere ("time" vs "what's the time in tokyo"). Averaging
    with plain ratio keeps typo tolerance while requiring the phrases to be similar overall.
    """
    trigger = normalize(trigger)
    return (fuzz.token_set_ratio(text, trigger) + fuzz.ratio(text, trigger)) / 2


def match(
    text: str, commands: list[Command], threshold: float, wake_words: list[str] = ()
) -> tuple[Command, float] | None:
    """Best matching command for text (wake words stripped), if its score >= threshold."""
    text = strip_wake_words(text, list(wake_words))
    if not text:
        return None
    best: tuple[Command, float] | None = None
    for command in commands:
        for trigger in command.triggers:
            if PLACEHOLDER.search(trigger):
                continue  # triggers with {slots} are matched by pattern, in match_command
            s = score(text, trigger)
            if best is None or s > best[1]:
                best = (command, s)
    return best if best and best[1] >= threshold else None


@lru_cache(maxsize=512)
def slot_pattern(trigger: str) -> re.Pattern | None:
    """'play {query} on youtube' -> a regex with a named group per slot (None without slots)."""
    parts = PLACEHOLDER.split(trigger)  # literal, slot, literal, slot, ...
    if len(parts) == 1:
        return None
    pieces = []
    for i, part in enumerate(parts):
        if i % 2:
            pieces.append(f"(?P<{part}>.+?)")
        else:
            pieces += [re.escape(w) for w in normalize(part).split()]
    return re.compile(r"(?:^|\s)" + r"\s+".join(pieces) + "$")


@dataclass
class CommandMatch:
    command: Command
    score: float
    slots: dict[str, str] = field(default_factory=dict)


def match_command(
    text: str, commands: list[Command], threshold: float, wake_words: list[str] = ()
) -> CommandMatch | None:
    """Best command for text: an exact trigger, then a trigger with {slots}, then fuzzy."""
    text = strip_wake_words(text, list(wake_words))
    if not text:
        return None
    fuzzy = match(text, commands, threshold)
    if fuzzy and fuzzy[1] >= 100:
        return CommandMatch(*fuzzy)
    for command in commands:
        for trigger in command.triggers:
            pattern = slot_pattern(trigger)
            found = pattern.search(text) if pattern else None
            if found:
                return CommandMatch(
                    command, 99.0, {k: v.strip() for k, v in found.groupdict().items()}
                )
    return CommandMatch(*fuzzy) if fuzzy else None
