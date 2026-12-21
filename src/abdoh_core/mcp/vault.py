"""Each connector's secrets (a token, OAuth tokens), encrypted for this Windows user with DPAPI
like the phone's push keys and Google's tokens: <folder>/<id>.bin. Never in config.yaml, logs,
prompts or the phone (story 295)."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from abdoh_core.phone.push import _protect, _unprotect  # one DPAPI helper for the suite

log = logging.getLogger(__name__)
_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")


class Vault:
    def __init__(self, folder: Path, protect=_protect, unprotect=_unprotect):
        self.folder = Path(folder)
        self._protect = protect
        self._unprotect = unprotect

    def _path(self, cid: str) -> Path:
        if not _ID.fullmatch(cid or ""):
            raise ValueError(f"Not a connector id: {cid!r}")
        return self.folder / f"{cid}.bin"

    def get(self, cid: str) -> dict:
        path = self._path(cid)
        if not path.exists():
            return {}
        try:
            found = json.loads(self._unprotect(path.read_bytes()).decode("utf-8"))
        except (OSError, ValueError):
            log.warning("Couldn't read the secrets of the connector %s", cid)
            return {}
        return found if isinstance(found, dict) else {}

    def put(self, cid: str, secrets: dict) -> None:
        path = self._path(cid)
        self.folder.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".part")
        part.write_bytes(self._protect(json.dumps(secrets).encode("utf-8")))
        part.replace(path)  # never half-written

    def drop(self, cid: str) -> None:
        self._path(cid).unlink(missing_ok=True)
