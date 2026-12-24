"""One model list for Codoh's picker and for "@sonnet add the tests" (story 169).

Each connected account lists its models; a model is matched by its name loosely: "opus 5.5",
"Opus" and "claude-opus-5-5" are the same, "gpt 6.2" is "gpt-6.2". When more than one model
fits, the picker asks which.
"""

import re

_NOT_ALNUM = re.compile(r"[^a-z0-9]")
MAX_WORDS = 3  # "@opus 5.5 add tests": a model's name is at most this many words
PAY_PER_USE = ("openrouter",)  # accounts that cost per use; the others are plans


def norm(text: str) -> str:
    """'claude-opus-5-5' -> 'opus55'; 'GPT 6.2' -> 'gpt62'; 'anthropic/claude-sonnet' ->
    'sonnet'; 'OpenAI: GPT-5' -> 'gpt5'."""
    text = str(text or "").lower().rsplit("/", 1)[-1]
    if ": " in text:  # OpenRouter display names ("OpenAI: GPT-5", "Google: Gemini 2.5 Pro")
        text = text.split(": ", 1)[1]
    text = _NOT_ALNUM.sub("", text)
    if text.startswith("claude") and len(text) > 6:
        text = text[6:]
    return text


def _letters(text: str) -> str:
    return re.sub(r"[^a-z]", "", text)


def score(query: str, model: dict) -> int:
    """How well `query` names `model` (0: not at all)."""
    q = norm(query)
    if not q:
        return 0
    names = {n for n in (norm(model.get("id", "")), norm(model.get("name", ""))) if n}
    if q in names:
        return 4
    for n in names:
        if len(q) >= 3 and n.startswith(q):  # "son" for sonnet, "opus" for opus 5.5
            return 3
        if q.startswith(n) and q[len(n) :].isdigit():  # "opus55" for the plain "opus"
            return 3
    if any(_letters(q) == _letters(n) and _letters(q) for n in names):
        return 2
    return 0


def find(query: str, groups: list[dict]) -> list[dict]:
    """The models `query` names: [{account, agent, model, name}], several when it's not clear
    which one. The same model on two accounts isn't a question: the first group's (the
    chat's own account, then the user's order) is the one."""
    found = []
    for group in groups:
        for model in group.get("models") or []:
            points = score(query, model)
            if points:
                agent = model.get("agent") or group["agent"]  # OpenRouter's: by its maker
                found.append((points, {"account": group["account"], "agent": agent,
                                       "model": model["id"], "name": model.get("name") or
                                       model["id"]}))  # fmt: skip
    if not found:
        return []
    if any(match["account"] not in PAY_PER_USE for _, match in found):
        # A plan you pay for wins over the same model bought per use: "Gemini 4 Neon" once
        # went to OpenRouter's, with no credit, instead of the Gemini plan's (story 213).
        found = [(points, match) for points, match in found if match["account"] not in PAY_PER_USE]
    best = max(points for points, _ in found)
    matches = [match for points, match in found if points == best]
    if len({norm(m["name"]) for m in matches}) == 1:
        return matches[:1]
    return matches


# Words around a model's name in a sentence, never a name by themselves ("openrouter/auto" is
# a model, but "switch it to auto" isn't about it).
_AROUND = frozenset(
    "a about access agent ai and any auto automatic be by can change chat codoh do edit edits "
    "effort first for from full give go here in is it its let make me mode model models my new "
    "now of on one only other please plan put run same set some switch that the then this to try "
    "turn use using want with work you your".split()
)
_MAKERS = frozenset("anthropic antigravity chat chatgpt claude codex gemini google gpt openai "
                    "openrouter".split())  # fmt: skip
_WORD = re.compile(r"[a-z0-9]+(?:\.[0-9]+)*")


def _names_one(word: str) -> bool:
    """A word that can tell one model from another: "luna", "5.6", not "gpt" or "please"."""
    if word in _AROUND or word in _MAKERS:
        return False
    return len(word) >= 4 or any(c.isdigit() for c in word)


def named(text: str, groups: list[dict]) -> list[dict]:
    """The models a sentence names ("switch it to GPT 5.6 Luna, please"), as find() gives them:
    the longest run of its words that is a model's name, else a word that is in a model's name
    ("Luna"). [] when it names none, or only a maker ("ChatGPT")."""
    words = _WORD.findall(str(text or "").lower())
    for size in range(min(MAX_WORDS + 1, len(words)), 0, -1):
        for at in range(len(words) - size + 1):
            part = words[at : at + size]
            if not any(_names_one(w) for w in part):
                continue
            found = find(" ".join(part), groups)
            if found:
                return found
    for word in filter(_names_one, words):
        having = [
            {**g, "models": [m for m in g.get("models") or []
                             if word in _WORD.findall(str(m.get("name") or "").lower())]}
            for g in groups
        ]  # fmt: skip
        found = [m for g in having for m in g["models"][:1] for m in find(m["id"], [g])]
        if found:
            return found[:1]
    return []


def mention(text: str, groups: list[dict]) -> tuple[list[dict] | None, str, str]:
    """A message that starts with "@<model>": (the models it names, the message without the
    mention, the name as typed). (None, text, "") when it doesn't start with @; ([], text,
    name) when no model has that name."""
    stripped = str(text or "").lstrip()
    if not stripped.startswith("@"):
        return None, text, ""
    said = stripped[1:]
    # the name's words are on the message's first line; what it says may begin on the next one
    words = list(re.finditer(r"\S+", said.split("\n", 1)[0]))[:MAX_WORDS]
    for word in reversed(words):
        query = " ".join(said[: word.end()].split())
        found = find(query, groups)
        if found:
            return found, said[word.end() :].strip(), query
    return [], text, words[0].group() if words else ""


# ----- efforts that come as separate models (story 292) -----

# How hard a model thinks, from least to most: the words Codoh keeps for a chat's effort.
EFFORT_ORDER = ("minimal", "low", "medium", "high", "xhigh", "max")
_EFFORT_WORDS = {"minimal": "minimal", "low": "low", "medium": "medium", "med": "medium",
                 "high": "high", "xhigh": "xhigh", "x-high": "xhigh", "extra high": "xhigh",
                 "max": "max"}  # fmt: skip
# "Gemini 3 Pro (High)", "Gemini Neon (XHigh)": a model and the effort it's fixed to
_VARIANT = re.compile(
    r"^(?P<base>.+?)\s*\(\s*"
    r"(?P<effort>minimal|low|medium|med|high|x-?high|extra high|max)\s*\)\s*$",
    re.I,
)


def effort_word(text: str) -> str:
    """A model's effort as Codoh says it: "XHigh" -> "xhigh"; "" when it isn't one."""
    return _EFFORT_WORDS.get(" ".join(str(text or "").lower().split()), "")


def fold_efforts(models: list[dict]) -> list[dict]:
    """Models whose names differ only by an effort in brackets ("Gemini 3 Pro (Low)" and
    "(High)") become one model, "Gemini 3 Pro", whose efforts pick the one to run:
    {"id": <the default one's id>, "name", "efforts": [...], "variants": {effort: id},
    "ids": [every id], "default_effort": "high" when there's one, else the first one's}.
    A model that is the only one of its name with an effort keeps its name, with no effort to
    pick (`"efforts": []`). The others are left as they are."""
    groups: dict[str, list[tuple[dict, str, str]]] = {}
    for m in models:
        found = _VARIANT.match(str(m.get("name") or ""))
        if found:
            key = found["base"].strip().casefold()
            groups.setdefault(key, []).append(
                (m, found["base"].strip(), effort_word(found["effort"]))
            )
    out: list[dict] = []
    done: set[str] = set()
    for m in models:
        found = _VARIANT.match(str(m.get("name") or ""))
        key = found["base"].strip().casefold() if found else ""
        if not found:
            out.append(m)
            continue
        if key in done:
            continue
        done.add(key)
        group = groups[key]
        if len(group) == 1:
            out.append({**m, "efforts": []})  # its effort is in its name: nothing to pick
            continue
        variants = {}
        for model, _, effort in group:
            variants.setdefault(effort, str(model.get("id")))
        first, base, _ = group[0]
        efforts = [e for e in EFFORT_ORDER if e in variants]
        default = "high" if "high" in variants else group[0][2]  # Auto: High, as Antigravity's own
        out.append({
            "id": variants[default], "name": base, "line": str(first.get("line") or ""),
            "efforts": efforts, "variants": variants,
            "ids": [str(model.get("id")) for model, _, _ in group], "default_effort": default,
        })  # fmt: skip
    return out


def closest_effort(effort: str, efforts: list[str]) -> str:
    """The effort among `efforts` nearest to `effort` (the higher one when two are as near);
    "" when there's none, or no effort was asked for."""
    if not effort or not efforts:
        return ""
    if effort in efforts:
        return effort
    if effort not in EFFORT_ORDER:
        return ""
    at = EFFORT_ORDER.index(effort)
    known = [e for e in efforts if e in EFFORT_ORDER]
    if not known:
        return ""
    return min(known, key=lambda e: (abs(EFFORT_ORDER.index(e) - at), -EFFORT_ORDER.index(e)))


def pick_variant(models: list[dict], model_id: str, effort: str) -> str:
    """The model to run for a chat's model and effort: for a folded model (fold_efforts), the
    one of its efforts (or the nearest); else `model_id` as it is."""
    for m in models:
        variants = m.get("variants") or {}
        if not variants or (model_id != m.get("id") and model_id not in (m.get("ids") or [])):
            continue
        chosen = closest_effort(effort, list(variants))
        return variants[chosen] if chosen else model_id
    return model_id


def effort_of(models: list[dict], model_id: str) -> str:
    """The effort a model id is fixed to, when it's one of a folded model's ("" otherwise):
    an old chat that saved "Gemini 3 Pro (Low)" reads as Gemini 3 Pro with the effort Low."""
    for m in models:
        for effort, vid in (m.get("variants") or {}).items():
            if vid == model_id:
                return effort
    return ""
