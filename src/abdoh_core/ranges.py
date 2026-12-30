"""The piece of a file a player asks for (HTTP Range): a video starts at once and can jump."""

import re

_RANGE = re.compile(r"bytes=(\d*)-(\d*)")


def asked(header: str | None, size: int) -> tuple[int, int] | None:
    """(first byte, last byte) of "bytes=..." in a file of `size` bytes; None: all of it.
    ValueError when there's no such piece."""
    found = _RANGE.fullmatch(str(header or "").strip())
    if not found or not size or not (found[1] or found[2]):
        return None
    if found[1]:
        start, end = int(found[1]), min(int(found[2]) if found[2] else size - 1, size - 1)
    else:  # the last N bytes
        start, end = max(0, size - int(found[2])), size - 1
    if start > end or start >= size:
        raise ValueError("There's no such piece.")
    return start, end
