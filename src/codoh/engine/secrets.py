"""Masked secrets vault & ``/secret`` runtime injection for Codoh.

Stores named secrets encrypted at rest using ``cryptography.fernet.Fernet`` (already in Codoh's
dependencies) in ``<app_dir>/secrets.enc`` with a local keyfile ``<app_dir>/.secrets.key``.

In chat prompts, users reference secrets via ``{{secret:NAME}}`` or ``/secret NAME``:
- Chat history, UI logs, and transcripts store ONLY the masked reference (never plaintext).
- At execution time, ``resolve_prompt()`` extracts referenced secret env vars for the agent
  subprocess environment and replaces references with safe ``$ENV_VAR`` instructions.
- ``redact(text)`` scrubs any accidental secret echo before output is persisted or displayed.
"""

from __future__ import annotations

import json
import os
import re
import stat
import threading
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,47}$")
_REF_RE = re.compile(
    r"\{\{secret:([A-Za-z][A-Za-z0-9_]{0,47})\}\}|/secret\s+([A-Za-z][A-Za-z0-9_]{0,47})\b"
)
_MAX_VALUE = 8192


class SecretVault:
    """Encrypted local secret store with masked prompt resolution and output redaction."""

    def __init__(self, app_dir: str | Path) -> None:
        self.app_dir = Path(app_dir)
        self.key_path = self.app_dir / ".secrets.key"
        self.vault_path = self.app_dir / "secrets.enc"
        self._lock = threading.RLock()

    def _fernet(self) -> Fernet:
        self.app_dir.mkdir(parents=True, exist_ok=True)
        if not self.key_path.is_file():
            key = Fernet.generate_key()
            self.key_path.write_bytes(key)
            try:
                os.chmod(self.key_path, stat.S_IRUSR | stat.S_IWUSR)
            except OSError:
                pass
        return Fernet(self.key_path.read_bytes().strip())

    def _read_all(self) -> dict[str, dict]:
        if not self.vault_path.is_file():
            return {}
        try:
            raw = self._fernet().decrypt(self.vault_path.read_bytes())
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError, InvalidToken):
            return {}

    def _write_all(self, data: dict[str, dict]) -> None:
        self.app_dir.mkdir(parents=True, exist_ok=True)
        token = self._fernet().encrypt(json.dumps(data).encode("utf-8"))
        tmp = self.vault_path.with_suffix(".tmp")
        tmp.write_bytes(token)
        os.replace(tmp, self.vault_path)

    def list_names(self) -> list[dict]:
        """Return secret metadata (never plaintext values)."""
        with self._lock:
            data = self._read_all()
        return [
            {
                "name": name,
                "env_var": entry.get("env_var") or f"CODOH_SECRET_{name.upper()}",
                "length": len(str(entry.get("value") or "")),
            }
            for name, entry in sorted(data.items())
        ]

    def set_secret(self, name: str, value: str, *, env_var: str = "") -> dict:
        key = str(name or "").strip()
        val = str(value or "")
        if not _NAME_RE.match(key):
            return {"ok": False, "error": "Secret name must use letters, digits, and underscores."}
        if not val or len(val) > _MAX_VALUE:
            return {"ok": False, "error": "Secret value must be 1–8192 characters."}
        env_name = str(env_var or "").strip().upper() or f"CODOH_SECRET_{key.upper()}"
        if not _NAME_RE.match(env_name):
            return {"ok": False, "error": "Environment variable name is invalid."}
        with self._lock:
            data = self._read_all()
            data[key] = {"env_var": env_name, "value": val}
            self._write_all(data)
        return {"ok": True, "name": key, "env_var": env_name, "secrets": self.list_names()}

    def delete_secret(self, name: str) -> dict:
        key = str(name or "").strip()
        with self._lock:
            data = self._read_all()
            existed = data.pop(key, None) is not None
            if existed:
                self._write_all(data)
        return {"ok": True, "removed": existed, "secrets": self.list_names()}

    def resolve_prompt(self, prompt: str) -> dict:
        """Replace ``{{secret:NAME}}`` / ``/secret NAME`` with env var references + env dict."""
        with self._lock:
            data = self._read_all()
        injected: dict[str, str] = {}
        missing: list[str] = []

        def _sub(match: re.Match) -> str:
            name = match.group(1) or match.group(2) or ""
            entry = data.get(name)
            if entry is None:
                if name not in missing:
                    missing.append(name)
                return match.group(0)
            env_name = str(entry.get("env_var") or f"CODOH_SECRET_{name.upper()}")
            injected[env_name] = str(entry.get("value") or "")
            return f"${env_name}"

        sanitized = _REF_RE.sub(_sub, str(prompt or ""))
        return {
            "ok": not missing,
            "prompt": sanitized,
            "env": injected,
            "injected_names": sorted(injected.keys()),
            "missing": missing,
        }

    def redact(self, text: str) -> str:
        """Scrub any stored secret values (len >= 6) from agent/terminal output."""
        out = str(text or "")
        if not out:
            return out
        with self._lock:
            data = self._read_all()
        for name, entry in data.items():
            val = str(entry.get("value") or "")
            if len(val) >= 6 and val in out:
                out = out.replace(val, f"[REDACTED:{name}]")
        return out
