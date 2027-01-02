"""PR-style inline diff review annotations for Codoh chats.

Users attach line-anchored review comments across one or more changed files in the Changes pane,
then submit all accumulated comments back to the active agent in a single structured review prompt.
"""

from __future__ import annotations

import threading
import time
import uuid

MAX_COMMENTS_PER_CHAT = 100
MAX_COMMENT_CHARS = 2000


class ReviewStore:
    """In-memory per-chat diff review comments (lightweight, zero extra disk churn)."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._by_chat: dict[str, list[dict]] = {}

    def list(self, chat_id: str) -> list[dict]:
        with self._lock:
            return [dict(c) for c in self._by_chat.get(str(chat_id or ""), ())]

    def add(
        self,
        chat_id: str,
        *,
        path: str,
        line: int,
        comment: str,
        side: str = "new",
        code: str = "",
    ) -> dict:
        cid = str(chat_id or "").strip()
        rel = str(path or "").strip().replace("\\", "/")
        text = str(comment or "").strip()[:MAX_COMMENT_CHARS]
        if not cid or not rel or not text:
            return {"ok": False, "error": "File path and review comment are required."}
        entry = {
            "id": uuid.uuid4().hex[:8],
            "path": rel,
            "line": max(1, int(line or 1)),
            "side": "old" if side == "old" else "new",
            "code": str(code or "").strip()[:240],
            "comment": text,
            "created": time.time(),
        }
        with self._lock:
            bucket = self._by_chat.setdefault(cid, [])
            if len(bucket) >= MAX_COMMENTS_PER_CHAT:
                return {"ok": False, "error": "Too many pending review comments."}
            bucket.append(entry)
            count = len(bucket)
        return {"ok": True, "comment": dict(entry), "count": count}

    def delete(self, chat_id: str, comment_id: str) -> dict:
        cid = str(chat_id or "").strip()
        with self._lock:
            bucket = self._by_chat.get(cid) or []
            before = len(bucket)
            bucket = [c for c in bucket if c["id"] != comment_id]
            self._by_chat[cid] = bucket
        return {"ok": True, "removed": len(bucket) != before, "count": len(bucket)}

    def clear(self, chat_id: str) -> None:
        with self._lock:
            self._by_chat.pop(str(chat_id or "").strip(), None)

    def sent(self, chat_id: str, ids: list[str]) -> None:
        """These are in the chat now; one written meanwhile stays."""
        cid = str(chat_id or "").strip()
        with self._lock:
            kept = [c for c in self._by_chat.get(cid, ()) if c["id"] not in ids]
            if kept:
                self._by_chat[cid] = kept
            else:
                self._by_chat.pop(cid, None)

    def compile_prompt(self, chat_id: str, *, clear: bool = True) -> dict:
        """Format all pending comments for ``chat_id`` into a clean agent review message."""
        cid = str(chat_id or "").strip()
        with self._lock:
            comments = [dict(c) for c in self._by_chat.get(cid, ())]
            if not comments:
                return {"ok": False, "error": "No pending diff review comments."}
            if clear:
                self._by_chat.pop(cid, None)

        by_file: dict[str, list[dict]] = {}
        for item in comments:
            by_file.setdefault(item["path"], []).append(item)

        lines = [
            f"Please address these {len(comments)} diff review "
            f"{'comment' if len(comments) == 1 else 'comments'}:",
            "",
        ]
        for rel, group in by_file.items():
            lines.append(f"### `{rel}`")
            for c in sorted(group, key=lambda x: x["line"]):
                tag = f"L{c['line']}" + (" (removed)" if c["side"] == "old" else "")
                code = f" (`{c['code']}`)" if c["code"] else ""
                lines.append(f"- **{tag}**{code}: {c['comment']}")
            lines.append("")
        return {"ok": True, "text": "\n".join(lines).strip(), "count": len(comments),
                "ids": [c["id"] for c in comments]}  # fmt: skip
