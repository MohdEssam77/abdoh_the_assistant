"""Text with half an emoji in it. JavaScript counts an emoji as two characters, so a page or an
agent that cuts a text after so many of them can leave half of one. Python keeps it, but it can't
be written to a file or sent: saving that chat, or showing it on the phone, would fail."""

from __future__ import annotations


def whole(text: str) -> str:
    """`text` without half emojis: two halves side by side are that emoji again, a half on its
    own becomes "\ufffd" (what browsers show for it)."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
    return text


def utf8(text: str) -> bytes:
    """`text` as UTF-8, also with half an emoji in it."""
    try:
        return text.encode("utf-8")
    except UnicodeEncodeError:
        return whole(text).encode("utf-8")
