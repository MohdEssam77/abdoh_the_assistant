"""Non-destructive first-run migration from a legacy Abdoh installation into Codoh."""

from __future__ import annotations

import json
import logging
import shutil
import time
from pathlib import Path

import yaml
from dotenv import dotenv_values

from abdoh_core.env import (
    ANTHROPIC_KEY,
    GEMINI_KEY,
    MUNSIT_KEY,
    OPENROUTER_KEY,
    save_api_key,
)
from abdoh_core.files import write_atomic
from codoh.config import CodohConfig, legacy_abdoh_dir, save_config

log = logging.getLogger(__name__)

FLAG_FILE = "migrated.flag"
MIGRATED_ENV_KEYS = (ANTHROPIC_KEY, OPENROUTER_KEY, GEMINI_KEY, MUNSIT_KEY)

_DIRECT_CONFIG_KEYS = (
    "theme",
    "languages",
    "tts_engine",
    "piper_voice_en",
    "piper_voice_de",
    "piper_voice_ar",
    "tts_rate",
    "tts_voice",
    "speech_engine",
    "arabic_speech",
    "whisper_model",
    "speech_model",
    "use_gpu",
    "mic_device",
)


def _has_existing_chats(codoh_app_dir: Path) -> bool:
    for candidate in (codoh_app_dir / "codoh" / "chats", codoh_app_dir / "chats"):
        if candidate.is_dir() and any(candidate.glob("*.json")):
            return True
    return False


def _copy_if_missing(src: Path, dst: Path) -> bool:
    if not src.is_file() or dst.exists():
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return True


def _extract_safe_config(raw: dict) -> dict:
    patch: dict = {}
    for key in _DIRECT_CONFIG_KEYS:
        if key in raw and raw[key] is not None:
            patch[key] = raw[key]
    if "codoh_steps_at_once" in raw and raw["codoh_steps_at_once"] is not None:
        patch["steps_at_once"] = bool(raw["codoh_steps_at_once"])
    if "codoh_notify" in raw and raw["codoh_notify"] is not None:
        patch["voice_notify"] = bool(raw["codoh_notify"])
    claude = raw.get("claude")
    if isinstance(claude, dict):
        if "order" in claude and claude["order"]:
            patch["ai_order"] = claude["order"]
        if "fallback" in claude and claude["fallback"] is not None:
            patch["fallback"] = bool(claude["fallback"])
        if claude.get("code_path"):
            patch["code_path"] = str(claude["code_path"])
    return patch


def migrate_from_abdoh(
    codoh_app_dir: Path,
    abdoh_app_dir: Path | None = None,
) -> dict:
    """Copy legacy Abdoh Codoh chats, folders, attachments, safe preferences, and API keys into
    ``codoh_app_dir`` on first run.

    Strictly non-destructive (never moves or deletes anything in ``abdoh_app_dir``) and strictly
    idempotent via ``codoh_app_dir / "migrated.flag"``.
    """
    codoh_dir = Path(codoh_app_dir)
    flag_path = codoh_dir / FLAG_FILE
    result: dict = {
        "migrated": False,
        "skipped_reason": "",
        "source": "",
        "folders": False,
        "index": False,
        "chats": 0,
        "attachments": 0,
        "config": False,
        "env_keys": [],
    }

    if flag_path.exists():
        result["skipped_reason"] = "already_migrated"
        return result

    if _has_existing_chats(codoh_dir):
        result["skipped_reason"] = "existing_chats"
        write_atomic(
            flag_path,
            json.dumps({"timestamp": time.time(), **result}, indent=2) + "\n",
        )
        return result

    source = Path(abdoh_app_dir) if abdoh_app_dir is not None else legacy_abdoh_dir()
    result["source"] = str(source)
    if not source.exists():
        result["skipped_reason"] = "no_source"
        return result
    try:
        if source.resolve() == codoh_dir.resolve():
            result["skipped_reason"] = "same_dir"
            return result
    except OSError:
        pass

    src_store = source / "codoh"
    dst_store = codoh_dir / "codoh"
    has_store = src_store.is_dir()
    has_cfg = (source / "config.yaml").is_file()
    has_env = (source / ".env").is_file()
    if not (has_store or has_cfg or has_env):
        result["skipped_reason"] = "nothing_to_migrate"
        return result

    copied_anything = False

    if has_store:
        if _copy_if_missing(src_store / "folders.json", dst_store / "folders.json"):
            result["folders"] = True
            copied_anything = True
        if _copy_if_missing(src_store / "index.json", dst_store / "index.json"):
            result["index"] = True
            copied_anything = True

        src_chats = src_store / "chats"
        if src_chats.is_dir():
            for chat_file in sorted(src_chats.glob("*.json")):
                if _copy_if_missing(chat_file, dst_store / "chats" / chat_file.name):
                    result["chats"] += 1
                    copied_anything = True

        src_attach = src_store / "attachments"
        if src_attach.is_dir():
            for item in sorted(src_attach.rglob("*")):
                if item.is_file():
                    rel = item.relative_to(src_attach)
                    if _copy_if_missing(item, dst_store / "attachments" / rel):
                        result["attachments"] += 1
                        copied_anything = True

    dst_cfg = codoh_dir / "config.yaml"
    if has_cfg and not dst_cfg.exists():
        try:
            raw = yaml.safe_load((source / "config.yaml").read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as e:
            log.warning("Could not read legacy Abdoh config.yaml during migration: %s", e)
            raw = None
        if isinstance(raw, dict):
            patch = _extract_safe_config(raw)
            if patch:
                cfg = CodohConfig(app_dir=codoh_dir)
                save_config(cfg, patch)
                result["config"] = True
                copied_anything = True

    dst_env = codoh_dir / ".env"
    if has_env and not dst_env.exists():
        try:
            values = dotenv_values(source / ".env")
        except (OSError, UnicodeDecodeError) as e:
            log.warning("Could not read legacy Abdoh .env during migration: %s", e)
            values = {}
        for key_name in MIGRATED_ENV_KEYS:
            val = (values.get(key_name) or "").strip()
            if val:
                save_api_key(dst_env, val, key_name)
                result["env_keys"].append(key_name)
                copied_anything = True

    result["migrated"] = copied_anything
    if not copied_anything:
        result["skipped_reason"] = "nothing_new"

    write_atomic(
        flag_path,
        json.dumps({"timestamp": time.time(), **result}, indent=2) + "\n",
    )
    return result
