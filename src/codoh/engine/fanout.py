"""Isolated worktree fan-out ("Race" multiple models on the same coding prompt).

Each candidate model receives its own isolated Git worktree created via ``copies.make``, runs in
parallel without file collisions, reports live diff stats, and lets the user merge the winning
implementation into their project while discarding the others cleanly.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from pathlib import Path

from codoh.engine import copies, gitops

log = logging.getLogger(__name__)

MAX_CANDIDATES = 4


class FanOutManager:
    """Tracks active and completed multi-model worktree races."""

    def __init__(self, room: Path, *, make_copy=None, throw_away=None, bring=None) -> None:
        self.room = Path(room)
        self._make_copy = make_copy or copies.make
        self._throw_away = throw_away or copies.throw_away
        self._bring = bring or copies.bring
        self._lock = threading.RLock()
        self._races: dict[str, dict] = {}

    def start(
        self,
        folder: str | Path,
        prompt: str,
        candidates: list[dict],
        *,
        on_candidate=None,
    ) -> dict:
        """Create an isolated worktree per candidate model and record the race."""
        text = str(prompt or "").strip()
        if not text:
            return {"ok": False, "error": "Enter a prompt to race across models."}
        picks = [c for c in (candidates or []) if isinstance(c, dict) and c.get("model")][
            :MAX_CANDIDATES
        ]
        if len(picks) < 2:
            return {"ok": False, "error": "Pick at least 2 models to race."}

        race_id = f"race-{uuid.uuid4().hex[:6]}"
        created: list[dict] = []
        try:
            for idx, cand in enumerate(picks, start=1):
                copy, work_dir = self._make_copy(folder, self.room)
                entry = {
                    "id": f"c{idx}",
                    "account": str(cand.get("account") or ""),
                    "model": str(cand.get("model") or ""),
                    "label": str(cand.get("label") or cand.get("model") or f"Model {idx}"),
                    "copy": copy,
                    "folder": str(work_dir),
                    "branch": copy.get("branch", ""),
                    "status": "running",
                    "summary": "",
                    "files_changed": 0,
                    "added": 0,
                    "removed": 0,
                    "chat_id": "",
                }
                created.append(entry)
        except Exception as exc:
            for item in created:
                try:
                    self._throw_away(item["copy"])
                except Exception:
                    pass
            return {"ok": False, "error": str(exc)}

        race = {
            "id": race_id,
            "folder": str(Path(folder)),
            "prompt": text,
            "created": time.time(),
            "state": "running",
            "winner": "",
            "candidates": created,
        }
        with self._lock:
            self._races[race_id] = race

        if on_candidate is not None:
            for entry in created:
                try:
                    on_candidate(race, entry)
                except Exception:
                    log.debug("Fan-out candidate callback failed", exc_info=True)
        return {"ok": True, "race": self._public(race)}

    def update_candidate(
        self,
        race_id: str,
        candidate_id: str,
        *,
        status: str = "",
        summary: str = "",
        chat_id: str = "",
    ) -> dict:
        with self._lock:
            race = self._races.get(race_id)
            if race is None:
                return {"ok": False, "error": "Race not found."}
            cand = next((c for c in race["candidates"] if c["id"] == candidate_id), None)
            if cand is None:
                return {"ok": False, "error": "Candidate not found."}
            if status:
                cand["status"] = status
            if summary:
                cand["summary"] = summary[:800]
            if chat_id:
                cand["chat_id"] = chat_id
            self._refresh_stats(cand)
            if all(c["status"] in ("done", "error") for c in race["candidates"]):
                race["state"] = "ready"
            return {"ok": True, "race": self._public(race)}

    def _refresh_stats(self, cand: dict) -> None:
        copy = cand.get("copy") or {}
        wt = Path(copy.get("path") or "")
        base = str(copy.get("base") or "")
        if not wt.is_dir() or not base:
            return
        try:
            out = gitops._out(wt, "diff", "--numstat", base)
        except Exception:
            return
        files = added = removed = 0
        for line in out.splitlines():
            parts = line.split("\t")
            if len(parts) < 3:
                continue
            files += 1
            if parts[0].isdigit():
                added += int(parts[0])
            if parts[1].isdigit():
                removed += int(parts[1])
        cand["files_changed"] = files
        cand["added"] = added
        cand["removed"] = removed

    def list(self) -> list[dict]:
        with self._lock:
            return [self._public(r) for r in reversed(list(self._races.values()))]

    def get(self, race_id: str) -> dict | None:
        with self._lock:
            race = self._races.get(race_id)
            if race is None:
                return None
            for cand in race["candidates"]:
                self._refresh_stats(cand)
            return self._public(race)

    def pick_winner(self, race_id: str, candidate_id: str) -> dict:
        """Bring the winning candidate's worktree into the main project and discard the rest."""
        with self._lock:
            race = self._races.get(race_id)
            if race is None:
                return {"ok": False, "error": "Race not found."}
            winner = next((c for c in race["candidates"] if c["id"] == candidate_id), None)
            if winner is None:
                return {"ok": False, "error": "Candidate not found."}

        try:
            brought = self._bring(winner["copy"])
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

        for cand in race["candidates"]:
            try:
                self._throw_away(cand["copy"])
            except Exception:
                log.debug("Couldn't clean up fan-out worktree %s", cand.get("branch"))

        with self._lock:
            race["winner"] = candidate_id
            race["state"] = "merged"
            for cand in race["candidates"]:
                cand["status"] = "winner" if cand["id"] == candidate_id else "discarded"
        return {"ok": True, "winner": candidate_id, "brought": brought, "race": self._public(race)}

    def discard(self, race_id: str) -> dict:
        """Discard all candidate worktrees for ``race_id``."""
        with self._lock:
            race = self._races.pop(race_id, None)
        if race is None:
            return {"ok": False, "error": "Race not found."}
        for cand in race["candidates"]:
            try:
                self._throw_away(cand["copy"])
            except Exception:
                pass
        return {"ok": True, "discarded": race_id}

    @staticmethod
    def _public(race: dict) -> dict:
        return {
            "id": race["id"],
            "folder": race["folder"],
            "prompt": race["prompt"],
            "created": race["created"],
            "state": race["state"],
            "winner": race["winner"],
            "candidates": [
                {
                    "id": c["id"],
                    "account": c["account"],
                    "model": c["model"],
                    "label": c["label"],
                    "branch": c["branch"],
                    "folder": c["folder"],
                    "status": c["status"],
                    "summary": c["summary"],
                    "files_changed": c["files_changed"],
                    "added": c["added"],
                    "removed": c["removed"],
                    "chat_id": c["chat_id"],
                }
                for c in race["candidates"]
            ],
        }
