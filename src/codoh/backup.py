"""What of Codoh goes into a backup, and how it comes back (abdoh_core/backup.py). Chats aren't in
it: "Move to…" does that.

Every setting is in exactly one of SETTINGS, TRUST and STAYS (a test looks): a new one has to be
put somewhere before it can be in anyone's backup.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from abdoh_core.backup import Part, kept_files, layout_part, shortcuts_part
from codoh import custom_themes
from codoh.config import CodohConfig
from codoh.self_layout import PLACES

SETTINGS = (
    "theme", "working_logo", "after_send", "ai_order", "fallback",
    "orchestrator_account", "orchestrator_model",
    "auto_computers", "chat_summaries", "agent_reactions", "summary_account", "summary_model",
    "default_effort", "go_on_after_limit", "command_limit_minutes", "update_agents",
    "plan_prices", "voice_notify", "quiet_on", "quiet_hours", "listen_after_notice",
    "speak_during_calls", "listen_during_calls", "media_while_talking", "run_where",
    "call_barge_in", "call_agent", "tidy_dictation", "dates_with_ai", "quotes_lead_back",
    "fold_prompts",
    "tts_engine", "piper_voice_en",
    "piper_voice_de", "piper_voice_ar", "tts_rate", "tts_voice", "languages", "speech_engine",
    "arabic_speech", "whisper_model", "speech_model", "use_gpu", "check_updates",
)  # fmt: skip
# How much agents do without asking: with a tick of its own when it's loaded.
TRUST = ("default_mode", "steps_at_once")
# This PC's own: folders, files, the microphone, the phone, the link with Abdoh.
STAYS = (
    "config_version", "setup_done", "code_path", "mic_device", "phone", "phone_port",
    "phone_https_port", "phone_terminal", "abdoh_bridge", "log_file", "app_dir",
    "anthropic_api_key", "openrouter_api_key", "gemini_api_key", "munsit_api_key",
)  # fmt: skip
MODES = {"ask": "Ask first", "auto_edit": "Auto-edit", "plan": "Plan only", "full": "Full access"}
FREER = ("plan", "ask", "auto_edit", "full")


def right(data, names: tuple[str, ...]) -> dict:
    """The settings of a backup that have the kind of value they should; what the value may be,
    `config._validate` knows."""
    usual, found = CodohConfig(), {}
    for key in names:
        if not isinstance(data, dict) or key not in data:
            continue
        value, kind = data[key], type(getattr(usual, key))
        if type(value) is kind or (kind is float and type(value) is int):
            found[key] = value
    return found


def freer(cfg: CodohConfig, data) -> str:
    new, more = right(data, TRUST), []
    mode = new.get("default_mode")
    if mode in FREER and FREER.index(mode) > FREER.index(cfg.default_mode):
        more.append(f"new chats start with {MODES[mode]}")
    if new.get("steps_at_once") and not cfg.steps_at_once:
        more.append("steps begin without asking you first")
    return f"Agents may then do more: {', and '.join(more)}." if more else ""


def parts(cfg: CodohConfig, save: Callable[[dict], dict], book, layout,
          prompts) -> list[Part]:  # fmt: skip
    """`save(patch)`: Codoh's settings, checked and used at once (ui/api.py save_settings)."""
    app_dir = Path(cfg.app_dir)

    def setting_part(name: str, title: str, names: tuple[str, ...], **more) -> Part:
        def load(data, replace: bool) -> int:
            patch = right(data, names)
            if not patch:
                raise ValueError("Nothing in it is right.")
            got = save(patch)
            if not got.get("ok"):
                raise ValueError(got.get("error") or "Couldn't save the settings.")
            return len(patch)

        def keep():
            before = {k: getattr(cfg, k) for k in names}
            return lambda: lambda: bool(save(before).get("ok"))

        return Part(name, title, lambda: {k: getattr(cfg, k) for k in names}, load, keep,
                    call=lambda key: str(key).replace("_", " ").capitalize(), **more)  # fmt: skip

    def load_themes(data, replace: bool) -> int:
        there = {t["name"].casefold() for t in custom_themes.all_themes(app_dir)}
        came = 0
        for raw in data if isinstance(data, list) else ():
            name = str(raw.get("name") or "").casefold() if isinstance(raw, dict) else ""
            if name and (replace or name not in there):
                came += custom_themes.put(app_dir, raw)
        return came

    def keep_themes():
        before = custom_themes.kept(app_dir)
        return lambda: lambda: custom_themes.put_back(app_dir, before)

    places = {p.id for p in PLACES}
    return [
        Part("prompts", "Your saved prompts", prompts.for_backup, prompts.load,
             kept_files(prompts.path)),
        Part("themes", "Your themes", lambda: custom_themes.for_backup(app_dir), load_themes,
             keep_themes),
        setting_part("settings", "Settings", SETTINGS),
        setting_part("trust", "What agents may do in new chats", TRUST, load_ticked=False,
                     warn=lambda data: freer(cfg, data)),
        layout_part(layout, places),
        shortcuts_part(book),
    ]  # fmt: skip
