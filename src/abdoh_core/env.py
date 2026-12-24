"""Reading and writing API keys in ``.env`` files and process environment."""

from __future__ import annotations

import io
import logging
import os
from pathlib import Path

from dotenv import dotenv_values

from abdoh_core.files import read_text, write_atomic

log = logging.getLogger(__name__)

ANTHROPIC_KEY = "ANTHROPIC_API_KEY"
OPENROUTER_KEY = "OPENROUTER_API_KEY"
GEMINI_KEY = "GEMINI_API_KEY"
MUNSIT_KEY = "MUNSIT_API_KEY"


def _env_file(app_dir: Path) -> dict:
    path = Path(app_dir) / ".env"
    try:
        return dotenv_values(stream=io.StringIO(read_text(path))) if path.exists() else {}
    except OSError as e:
        log.warning("Couldn't read %s: %s", path, e)
        return {}


def read_api_key(app_dir: Path, name: str = ANTHROPIC_KEY) -> str | None:
    """A key from .env in app_dir, else from the environment (a Windows environment variable).

    A name written in .env wins, even with nothing after it: that's how a key is removed, so a
    key that is also an environment variable can still be removed (or replaced) in the app.
    """
    values = _env_file(app_dir)
    key = (values.get(name) or "") if name in values else (os.environ.get(name) or "")
    return key.strip() or None


def api_key_source(app_dir: Path, name: str = ANTHROPIC_KEY) -> str:
    """Where the key comes from: "file" (.env), "environment", or "" (none)."""
    values = _env_file(app_dir)
    if name in values:
        return "file" if (values.get(name) or "").strip() else ""
    return "environment" if (os.environ.get(name) or "").strip() else ""


def save_api_key(env_path: Path, key: str, name: str = ANTHROPIC_KEY) -> None:
    """Write a key (ANTHROPIC_API_KEY, OPENROUTER_API_KEY, etc.) into the .env file, keeping any
    other lines. "" removes it (the empty line stays: it beats an environment variable).
    Raises OSError when the file can't be written.
    """
    env_path = Path(env_path)
    lines = read_text(env_path).splitlines() if env_path.exists() else []
    lines = [ln for ln in lines if ln.split("=", 1)[0].strip() != name]
    lines.append(f"{name}={key.strip()}")
    write_atomic(env_path, "\n".join(lines) + "\n")
