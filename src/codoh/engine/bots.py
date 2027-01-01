"""Team chat bot notifications (Slack, Discord, Telegram) & signed external webhook triggers.

Zero external dependencies (stdlib ``urllib.request``, ``hmac``, ``hashlib``):
- Outbound notifications to Slack / Discord incoming webhooks or Telegram Bot API.
- Inbound ``POST /hooks/trigger`` verified with constant-time HMAC-SHA256
  (``X-Codoh-Signature: sha256=<hex>``) so CI pipelines or chat bots can safely launch Codoh tasks.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import urllib.error
import urllib.request
from pathlib import Path

from abdoh_core.files import read_text, write_atomic

log = logging.getLogger(__name__)

TIMEOUT = 15


def _path(app_dir: str | Path) -> Path:
    return Path(app_dir) / "bots.json"


def _defaults() -> dict:
    return {
        "slack_webhook": "",
        "discord_webhook": "",
        "telegram_bot_token": "",
        "telegram_chat_id": "",
        "webhook_enabled": False,
        "webhook_secret": "",
        "notify_done": True,
        "notify_waiting": True,
    }


def load_config(app_dir: str | Path) -> dict:
    p = _path(app_dir)
    cfg = _defaults()
    if p.is_file():
        try:
            raw = json.loads(read_text(p))
            if isinstance(raw, dict):
                cfg.update({k: raw[k] for k in cfg if k in raw})
        except (OSError, ValueError):
            pass
    return cfg


def public_config(app_dir: str | Path) -> dict:
    """Return bot config with sensitive webhook URLs / tokens safely masked for UI display."""
    cfg = load_config(app_dir)

    def _mask(val: str) -> str:
        s = str(val or "").strip()
        if not s:
            return ""
        return (s[:16] + "…" + s[-4:]) if len(s) > 24 else ("•" * min(10, len(s)))

    return {
        "ok": True,
        "slack_configured": bool(cfg["slack_webhook"]),
        "slack_masked": _mask(cfg["slack_webhook"]),
        "discord_configured": bool(cfg["discord_webhook"]),
        "discord_masked": _mask(cfg["discord_webhook"]),
        "telegram_configured": bool(cfg["telegram_bot_token"] and cfg["telegram_chat_id"]),
        "telegram_chat_id": cfg["telegram_chat_id"],
        "webhook_enabled": bool(cfg["webhook_enabled"]),
        "webhook_secret_set": bool(cfg["webhook_secret"]),
        "notify_done": bool(cfg["notify_done"]),
        "notify_waiting": bool(cfg["notify_waiting"]),
    }


def save_config(app_dir: str | Path, patch: dict) -> dict:
    if not isinstance(patch, dict):
        return {"ok": False, "error": "Invalid bot settings."}
    cfg = load_config(app_dir)
    for key in cfg:
        if key in patch:
            val = patch[key]
            if isinstance(cfg[key], bool):
                cfg[key] = bool(val)
            else:
                cfg[key] = str(val or "").strip()
    if cfg["webhook_enabled"] and not cfg["webhook_secret"]:
        cfg["webhook_secret"] = secrets.token_hex(24)
    p = _path(app_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(p, json.dumps(cfg, indent=2) + "\n")
    out = public_config(app_dir)
    if patch.get("rotate_secret"):
        cfg["webhook_secret"] = secrets.token_hex(24)
        write_atomic(p, json.dumps(cfg, indent=2) + "\n")
        out["new_secret"] = cfg["webhook_secret"]
    return out


def sign_payload(secret: str, raw_body: bytes) -> str:
    """Compute ``sha256=<hex>`` HMAC signature for an inbound webhook payload."""
    digest = hmac.new(str(secret).encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def verify_signature(secret: str, raw_body: bytes, header_value: str) -> bool:
    if not secret or not header_value:
        return False
    expected = sign_payload(secret, raw_body)
    return hmac.compare_digest(expected, str(header_value).strip())


def _post_json(url: str, payload: dict, *, opener=urllib.request.urlopen) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "Codoh-Bot/1.0"},
    )
    try:
        with opener(req, timeout=TIMEOUT) as resp:
            return {"ok": 200 <= resp.status < 300, "status": resp.status}
    except (urllib.error.URLError, OSError) as exc:
        return {"ok": False, "error": str(exc)}


def notify(
    app_dir: str | Path,
    title: str,
    message: str,
    *,
    channel: str = "all",
    opener=urllib.request.urlopen,
) -> dict:
    """Send a notification card to configured Slack, Discord, and/or Telegram channels."""
    cfg = load_config(app_dir)
    results: dict[str, dict] = {}
    targets = {"slack", "discord", "telegram"} if channel == "all" else {channel}

    if "slack" in targets and cfg["slack_webhook"]:
        payload = {
            "text": f"*{title}*\n{message}",
            "blocks": [
                {"type": "header", "text": {"type": "plain_text", "text": title[:140]}},
                {"type": "section", "text": {"type": "mrkdwn", "text": message[:2500]}},
            ],
        }
        results["slack"] = _post_json(cfg["slack_webhook"], payload, opener=opener)

    if "discord" in targets and cfg["discord_webhook"]:
        payload = {
            "embeds": [{"title": title[:200], "description": message[:3500], "color": 0x7C3AED}]
        }
        results["discord"] = _post_json(cfg["discord_webhook"], payload, opener=opener)

    if "telegram" in targets and cfg["telegram_bot_token"] and cfg["telegram_chat_id"]:
        url = f"https://api.telegram.org/bot{cfg['telegram_bot_token']}/sendMessage"
        payload = {
            "chat_id": cfg["telegram_chat_id"],
            "text": f"{title}\n\n{message}"[:4000],
        }
        results["telegram"] = _post_json(url, payload, opener=opener)

    if not results:
        return {"ok": False, "error": "No matching bot channel is configured.", "results": {}}
    return {"ok": any(r.get("ok") for r in results.values()), "results": results}


def handle_webhook_trigger(
    app_dir: str | Path,
    manager,
    payload: dict,
    *,
    signature: str = "",
    raw_body: bytes | None = None,
) -> dict:
    """Validate an external webhook trigger and launch a Codoh chat task."""
    cfg = load_config(app_dir)
    if not cfg["webhook_enabled"]:
        return {"ok": False, "error": "External webhook triggers are disabled."}
    raw = (
        raw_body
        if raw_body is not None
        else json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    if cfg["webhook_secret"] and not verify_signature(cfg["webhook_secret"], raw, signature):
        return {"ok": False, "error": "Invalid webhook signature."}
    folder = str((payload or {}).get("folder") or "").strip()
    prompt = str((payload or {}).get("prompt") or "").strip()
    if not folder or not prompt:
        return {"ok": False, "error": "Webhook payload must include 'folder' and 'prompt'."}
    created = manager.new_chat(folder=folder)
    if not created.get("ok"):
        return created
    cid = created["chat"]["id"]
    if payload.get("title"):
        manager.rename(cid, str(payload["title"])[:80])
    sent = manager.send(cid, prompt)
    return {"ok": bool(sent.get("ok", True)), "chat_id": cid, "sent": sent}
