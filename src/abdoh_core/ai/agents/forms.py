"""What a connector (an MCP server) asks through an agent, as the question card Codoh has.

An agent passes on a small form (`requestedSchema`: named text, number, yes/no or choice fields)
or a web page to open (`url`). `ask` makes the card of it, `reply` the connector's answer from
what you picked. Used for Claude Code and Codex: a question nobody shows would wait forever."""

from __future__ import annotations

YES, NO, DONE = "Yes", "No", "I did that"


def _choices(field: dict) -> list[tuple[str, object]]:
    """[(what you see, what the connector gets)] of a field with fixed choices."""
    if field.get("type") == "boolean":
        return [(YES, True), (NO, False)]
    if field.get("type") == "array" and isinstance(field.get("items"), dict):
        field = field["items"]
    named = field.get("oneOf") or field.get("anyOf")
    if isinstance(named, list):
        return [(str(o.get("title") or o["const"]), o["const"]) for o in named
                if isinstance(o, dict) and "const" in o]  # fmt: skip
    values = field.get("enum")
    if not isinstance(values, list):
        return []
    names = field.get("enumNames")
    names = names if isinstance(names, list) and len(names) == len(values) else values
    return [(str(name), value) for name, value in zip(names, values, strict=True)]


def _fields(request: dict) -> dict[str, tuple[str, dict]]:
    """{the question as shown: (the field's name, the field)}."""
    schema = request.get("requestedSchema") or request.get("requested_schema") or {}
    found = schema.get("properties") if isinstance(schema, dict) else None
    out: dict[str, tuple[str, dict]] = {}
    for name, field in (found if isinstance(found, dict) else {}).items():
        if not isinstance(field, dict):
            continue
        words = str(field.get("title") or name)
        more = str(field.get("description") or "")
        shown = f"{words}: {more}" if more and more != words else words
        out[shown if shown not in out else f"{shown} ({name})"] = (str(name), field)
    return out


def ask(who: str, request: dict) -> dict:
    """The input of the question card (AskUserQuestion)."""
    message = str(request.get("message") or "").strip() or f"{who or 'A connector'} asks you this"
    header = str(who or "")[:40]
    if request.get("url"):
        words = f"{message}\n{request['url']}"
        options = [{"label": DONE, "description": ""}]
        return {"url": str(request["url"]), "questions": [
            {"question": words, "header": header, "multiSelect": False, "options": options}
        ]}  # fmt: skip
    fields = _fields(request)
    if not fields:  # only a yes or a no
        options = [{"label": YES, "description": ""}, {"label": NO, "description": ""}]
        return {"questions": [{"question": message, "header": header, "multiSelect": False,
                               "options": options}]}  # fmt: skip
    return {
        "questions": [
            {
                "question": words,
                "header": header,
                "multiSelect": field.get("type") == "array",
                "options": [{"label": label, "description": ""} for label, _ in _choices(field)],
            }
            for words, (_, field) in fields.items()
        ]
    }


def _value(field: dict, said: str) -> object:
    choices = dict(_choices(field))
    if field.get("type") == "array":
        rest, picked = f", {said}, ", []
        for label in sorted(choices, key=len, reverse=True):
            if f", {label}, " in rest:
                picked.append(choices[label])
                rest = rest.replace(f", {label}, ", ", ", 1)
        return picked
    if said in choices:
        return choices[said]
    if field.get("type") == "boolean":
        return said.strip().lower() in ("yes", "true", "ok", "1")
    if field.get("type") in ("number", "integer"):
        try:
            number = float(said.replace(",", "."))
        except ValueError:
            return said
        return int(number) if field["type"] == "integer" or number.is_integer() else number
    return said


def reply(request: dict, allow: bool, answers: dict | None) -> dict:
    """{action, content}: what the connector gets."""
    answers = {str(k): str(v) for k, v in (answers or {}).items()}
    if not allow:
        return {"action": "decline", "content": None}
    if request.get("url"):
        return {"action": "accept", "content": None}
    fields = _fields(request)
    if not fields:
        no = next(iter(answers.values()), "") == NO
        return {"action": "decline" if no else "accept", "content": None if no else {}}
    content = {name: _value(field, answers[words]) for words, (name, field) in fields.items()
               if words in answers}  # fmt: skip
    return {"action": "accept", "content": content}
