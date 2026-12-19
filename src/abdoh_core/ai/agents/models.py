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


def mention(text: str, groups: list[dict]) -> tuple[list[dict] | None, str, str]:
    """A message that starts with "@<model>": (the models it names, the message without the
    mention, the name as typed). (None, text, "") when it doesn't start with @; ([], text,
    name) when no model has that name."""
    stripped = str(text or "").lstrip()
    if not stripped.startswith("@"):
        return None, text, ""
    words = stripped[1:].split(" ")
    for n in range(min(MAX_WORDS, len(words)), 0, -1):
        query = " ".join(words[:n]).strip()
        found = find(query, groups)
        if found:
            return found, " ".join(words[n:]).strip(), query
    return [], text, words[0]
