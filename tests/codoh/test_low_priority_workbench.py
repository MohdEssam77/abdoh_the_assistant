"""Tests for Low / Team-Priority Codoh features: Slack/Discord/Telegram bots, HMAC-SHA256
external webhook triggers, Git Attribution hygiene, and Enterprise Managed Policy controls."""

from __future__ import annotations

import json
from pathlib import Path

from codoh.config import CodohConfig
from codoh.engine import bots, policy
from codoh.engine.manager import CodohManager


class _OkResp:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return b"ok"


# ---------- 1. Team Chat Bots & Signed External Webhook Triggers ----------


def test_bots_config_notify_and_hmac_webhook_trigger(tmp_path: Path):
    app_dir = tmp_path / "app"
    saved = bots.save_config(
        app_dir,
        {
            "slack_webhook": "https://hooks.slack.com/services/T00/B00/SECRET1234",
            "discord_webhook": "https://discord.com/api/webhooks/123/TOKEN5678",
            "telegram_bot_token": "999:tok",
            "telegram_chat_id": "-100123",
            "webhook_enabled": True,
        },
    )
    assert saved["ok"] and saved["slack_configured"] and saved["discord_configured"]
    assert saved["telegram_configured"] and saved["webhook_secret_set"]
    # Secrets are masked in public config
    assert "SECRET1234" not in saved["slack_masked"]

    sent_urls: list[str] = []

    def fake_open(req, timeout=15):
        sent_urls.append(req.full_url)
        return _OkResp()

    notified = bots.notify(app_dir, "Build green", "All 68 tests passed.", opener=fake_open)
    assert notified["ok"] and len(sent_urls) == 3

    # Verify HMAC-SHA256 signed webhook trigger
    cfg_raw = bots.load_config(app_dir)
    secret = cfg_raw["webhook_secret"]
    repo = tmp_path / "repo"
    repo.mkdir()
    payload = {"folder": str(repo), "prompt": "Run lint", "title": "CI Fix"}
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    good_sig = bots.sign_payload(secret, raw)

    mgr = CodohManager(CodohConfig(app_dir=app_dir))
    mgr.send = lambda cid, text: {"ok": True, "chat_id": cid, "text": text}
    try:
        rejected = bots.handle_webhook_trigger(app_dir, mgr, payload, signature="sha256=bad")
        assert rejected["ok"] is False

        accepted = bots.handle_webhook_trigger(app_dir, mgr, payload, signature=good_sig)
        assert accepted["ok"] is True and accepted["chat_id"]
    finally:
        mgr.close_all()


# ---------- 2. Git Attribution & Enterprise Managed Policy ----------


def test_git_attribution_conventional_commits_and_enterprise_policy(tmp_path: Path):
    app_dir = tmp_path / "app"
    sys_pol = tmp_path / "system_policy.json"
    app_dir.mkdir()
    sys_pol.write_text(
        json.dumps(
            {
                "organization": "Acme Corp",
                "disallow_full_access": True,
                "disallow_cloud": True,
                "force_strip_co_author": True,
                "commit_convention": "conventional",
            }
        ),
        encoding="utf-8",
    )

    loaded = policy.load_policy(app_dir, system_path=sys_pol, registry_reader=lambda: {})
    assert loaded["managed"] is True
    assert loaded["organization"] == "Acme Corp"
    assert loaded["disallow_full_access"] is True

    ok_mode, reason = policy.is_mode_allowed("full", loaded)
    assert ok_mode is False and "organization policy" in reason

    patched, blocked = policy.apply_policy_to_settings(
        {"default_mode": "full", "run_where": "cloud", "theme": "dark"}, loaded
    )
    assert "default_mode" in blocked and "run_where" in blocked
    assert patched["run_where"] == "local" and patched["theme"] == "dark"

    # Commit sanitization & Conventional Commits enforcement
    bad_msg = policy.sanitize_commit_message(
        "updated stuff\n\nCo-Authored-By: Bot <bot@example.com>",
        strip_co_author=True,
        commit_convention="conventional",
    )
    assert bad_msg["ok"] is False
    assert "Co-Authored-By" not in bad_msg["message"]

    good_msg = policy.sanitize_commit_message(
        "feat(ui): add policy panel\n\nCo-Authored-By: Bot <bot@example.com>",
        strip_co_author=True,
        commit_convention="conventional",
    )
    assert good_msg["ok"] is True
    assert good_msg["message"] == "feat(ui): add policy panel"
