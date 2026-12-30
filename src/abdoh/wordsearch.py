"""Which of many texts are about something, in a few milliseconds and without any AI: a word that
few of them have says more than one that most have ("Lisbon" more than "trip"), a word counts as
found in another form of it (lamp, lamps, Schreibtischlampe), and one that was heard or typed
wrongly is still found (Krekos, Crekos)."""

import math
import re
from collections.abc import Iterable
from difflib import SequenceMatcher
from functools import lru_cache

_WORD = re.compile(r"\w+", re.UNICODE)
FORM, INSIDE, MISHEARD = 1.0, 0.8, 0.6  # how much a word counts that isn't quite the same
CLOSE = 0.8  # how alike two words are for one to be the other, misheard
SHORTEST_MISHEARD = 5  # letters: shorter ones look like too many others


@lru_cache(maxsize=8192)
def tokens(text: str) -> frozenset[str]:
    return frozenset(_WORD.findall(text.lower()))


def alike(a: str, b: str) -> bool:
    """The same word, or nearly (lamp and lamps, automata and automaton)."""
    if a == b:
        return True
    shared = 0
    for x, y in zip(a, b, strict=False):
        if x != y:
            break
        shared += 1
    return shared >= max(4, min(len(a), len(b)) - 2)


def _misheard(word: str, there: str) -> bool:
    if there.isdigit() or abs(len(word) - len(there)) > 2 or len(there) < SHORTEST_MISHEARD:
        return False
    match = SequenceMatcher(None, there, word)
    return (
        match.real_quick_ratio() >= CLOSE
        and match.quick_ratio() >= CLOSE
        and match.ratio() >= CLOSE
    )


def forms(word: str, vocabulary: Iterable[str]) -> dict[str, float]:
    """The words of `vocabulary` that are `word`, and how much each counts."""
    if len(word) < 4 or word.isdigit():
        return {word: FORM} if word in vocabulary else {}
    found = {}
    for there in vocabulary:
        if alike(word, there):
            found[there] = FORM
        elif len(word) >= 5 and word in there:
            found[there] = INSIDE
    if not found and len(word) >= SHORTEST_MISHEARD:
        found = {there: MISHEARD for there in vocabulary if _misheard(word, there)}
    return found


class Search:
    """`texts`: each one in parts, the most telling first: [(its weight, the part), ...]."""

    def __init__(self, texts: list[list[tuple[float, str]]]):
        self.texts = [[(weight, tokens(part)) for weight, part in parts] for parts in texts]
        self.vocabulary = frozenset().union(*(t for parts in self.texts for _, t in parts))

    def _found(self, forms_of: dict[str, float], parts) -> float:
        """How much one text has of a word: in its most telling part."""
        best = 0.0
        for weight, there in parts:
            for form, counts in forms_of.items():
                if weight * counts > best and form in there:
                    best = weight * counts
        return best

    def look(self, wanted: Iterable[str]) -> list[tuple[float, int, float]]:
        """For each text: its score, how many of the wanted words it has, and how rare the
        rarest of those is (the share of the texts that have it)."""
        rows = [(0.0, 0, 1.0)] * len(self.texts)
        for word in sorted(wanted):
            forms_of = forms(word, self.vocabulary)
            if not forms_of:
                continue
            found = [self._found(forms_of, parts) for parts in self.texts]
            have = sum(1 for f in found if f)
            rare = math.log(1 + len(found) / have)
            rows = [
                (score + f * rare, n + 1, min(share, have / len(found))) if f else (score, n, share)
                for f, (score, n, share) in zip(found, rows, strict=True)
            ]
        return rows
