"""Half an emoji (abdoh_core/text.py): JavaScript cuts a text in the middle of one. It never
stops a file from being saved, a page from loading or a message from being sent."""

import json

from abdoh_core.files import write_atomic
from abdoh_core.phone.http_base import answer
from abdoh_core.text import utf8, whole

FIRST, SECOND = json.loads('["\\ud83d", "\\ude00"]')  # the two halves of 😀


def test_half_an_emoji_never_stops_a_text(tmp_path):
    assert whole("Grüße 😀 مرحبا") == "Grüße 😀 مرحبا"
    assert whole(f"cut {FIRST}") == "cut \ufffd"
    assert whole(f"both {FIRST}{SECOND} halves") == "both 😀 halves"  # in two pieces, joined
    assert utf8(f"{SECOND} x") == "\ufffd x".encode()
    write_atomic(tmp_path / "a.json", json.dumps({"text": f"cut {FIRST}"}, ensure_ascii=False))
    assert json.loads((tmp_path / "a.json").read_text("utf-8")) == {"text": "cut \ufffd"}
    assert json.loads(answer({"text": FIRST}).body) == {"text": "\ufffd"}
