"""What of Abdoh goes into a backup, and how it comes back (abdoh_core/backup.py).

Every setting is in exactly one of SETTINGS, TRUST and STAYS (a test looks): a new one has to be
put somewhere before it can be in anyone's backup.
"""

from __future__ import annotations

import dataclasses
import logging
from collections.abc import Callable
from pathlib import Path

from abdoh.config import load_config
from abdoh_core.backup import Part, kept_files, layout_part, merged, shortcuts_part
from abdoh_core.layout import LayoutStore

log = logging.getLogger(__name__)

SETTINGS = (
    "wake_words", "wake_word_aliases", "wake_word_threshold", "wake_word_voice_threshold",
    "languages", "speech_engine", "arabic_speech", "use_gpu", "whisper_model", "speech_model",
    "match_threshold", "silence_seconds", "confirm_actions", "follow_up_seconds",
    "reminders_to_phone", "quiet_hours_on", "quiet_hours", "routines_to_phone",
    "calendar_heads_up_minutes",
    "morning_brief", "morning_brief_spoken", "lesson_listen_seconds", "watch_seconds",
    "watch_minutes", "watch_live", "draw_on_screen", "ink_color", "ink_seconds",
    "wake_word_interrupts", "wake_during_calls", "speak_during_calls",
    "watching_in_calls", "side_talk", "show_not_for_me",
    "keep_unclear_clips", "voice_interrupts",
    "voice_interrupt_sensitivity", "duck_others", "duck_percent", "wake_media_action",
    "wake_call_action", "memory", "keep_conversations", "conversation_days", "day_summaries",
    "summary_days", "think_ahead", "reminded_by_itself", "learn_from_days", "browser_hand_over",
    "max_record_seconds", "tts_engine", "piper_voice_en", "piper_voice_de",
    "piper_voice_ar", "tts_rate", "tts_voice", "check_updates", "dates_with_ai", "theme",
    "claude.order", "claude.code_model", "claude.model", "claude.max_tokens",
    "claude.openrouter_model", "claude.chatgpt_model", "claude.gemini_model",
    "claude.gemini_key_model", "claude.fallback", "claude.openrouter_image_model",
    "claude.effort", "claude.api_effort", "claude.chatgpt_effort", "claude.gemini_effort",
    "claude.gemini_key_effort", "claude.openrouter_effort", "claude.timeout_seconds",
    "claude.background_after_seconds",
    "claude.background_minutes", "claude.followup_seconds", "claude.listen_after_question",
    "claude.translate_target", "claude.voice_reply_max_sentences",
)  # fmt: skip
# What Abdoh and its AI may do: with a tick of its own when it's loaded.
TRUST = (
    "allow_run", "allow_power", "mail_send_without_asking", "browser_without_asking",
    "claude.backend", "claude.allow_web",
    "claude.allow_files", "claude.allow_screen", "claude.allow_control", "claude.allow_self_edit",
    "claude.allow_logs", "claude.allow_pages",
    "claude.allow_browser", "claude.actions", "claude.instructions",
    "claude.connectors",
)  # fmt: skip
# This PC's own: folders, files, the microphone, the phone. The hotkey goes with the shortcuts.
STAYS = (
    "config_version", "wake_word_model", "hotkey", "mic_device", "setup_done", "phone",
    "phone_port", "phone_control", "log_file", "claude", "app_dir", "anthropic_api_key",
    "openrouter_api_key", "gemini_api_key", "munsit_api_key", "claude.code_path",
    "claude.folders",
)  # fmt: skip
STARTS = ("run", "open_app")  # what a command or mode does that starts a program
ROUTINE = ("name", "what", "mode", "schedule", "sources", "notes", "watch", "kind", "may")


def _settings(app_dir: Path, names: tuple[str, ...]) -> dict:
    cfg = load_config(app_dir)
    found = {}
    for key in names:
        group, _, name = key.rpartition(".")
        found[key] = getattr(cfg.claude if group else cfg, name)
    return found


def _load_settings(app_dir: Path, names: tuple[str, ...], data) -> int:
    """All at once; when one isn't right (another version's), each by itself."""
    from abdoh.settings import SettingsError, save_settings

    if not isinstance(data, dict):
        raise ValueError("it can't be read.")

    def shaped(values: dict) -> dict:
        claude = {k[7:]: v for k, v in values.items() if k.startswith("claude.")}
        rest = {k: v for k, v in values.items() if not k.startswith("claude.")}
        return {**rest, **({"claude": claude} if claude else {})}

    wanted = {k: v for k, v in data.items() if k in names}
    try:
        save_settings(app_dir, shaped(wanted))
        return len(wanted)
    except SettingsError:
        done = 0
    for key, value in wanted.items():
        try:
            save_settings(app_dir, shaped({key: value}))
            done += 1
        except SettingsError as e:
            log.info("Left out of the backup: %s", e)
    if not done:
        raise ValueError("Nothing in it is right.")
    return done


def looser(app_dir: Path, data) -> str:
    """What Abdoh may do more after this, in words."""
    from abdoh.self_settings import SettingError, find, needs_yes, shown

    cfg = load_config(app_dir)
    more = []
    for key, value in data.items() if isinstance(data, dict) else ():
        try:
            knob = find(key) if key in TRUST else None
        except SettingError:
            continue
        if knob is not None and needs_yes(knob, value, cfg):
            more.append(shown(knob, value)[:120])
    return "Abdoh may then do more: " + "; ".join(more) + "." if more else ""


def starting(what: str, data) -> str:
    """ "3 commands start programs: ..."."""
    names = []
    for item in data if isinstance(data, list) else ():
        steps = [*(item.get("actions") or []), *(item.get("exit_actions") or [])]
        if any(set(step) & set(STARTS) for step in steps if isinstance(step, dict)):
            names.append(str(item.get("name")))
    if not names:
        return ""
    one = len(names) == 1
    return f"{len(names)} {what if not one else what[:-1]} {'starts' if one else 'start'} programs: {', '.join(names)}."  # noqa: E501


def working(data) -> str:
    names = [str(r.get("name")) for r in data if isinstance(r, dict) and r.get("may")]
    return (
        f"These may change things by themselves, so they come in paused: {', '.join(names)}."
        if names
        else ""
    )  # noqa: E501


def parts(app_dir: Path, book, routines: Callable[[], object] | None = None) -> list[Part]:
    """`book`: Abdoh's shortcuts. `routines()`: the running RoutinesStore."""
    from abdoh.commands.registry import parse_commands
    from abdoh.commands.store import CommandsStore
    from abdoh.memory import Memory
    from abdoh.memory import parse as parse_memory
    from abdoh.modes.model import parse_mode
    from abdoh.modes.store import ModesStore
    from abdoh.roles.model import parse_role
    from abdoh.roles.store import RoleStore
    from abdoh.self_layout import LISTS, PLACES

    app_dir = Path(app_dir)
    config = app_dir / "config.yaml"

    def items_part(name: str, title: str, store, check, **more) -> Part:
        def load(data, replace: bool) -> int:
            items, came = merged(store.items(), data, replace, check)
            store.put_all(items)
            return came

        return Part(name, title, store.items, load, kept_files(store.path), **more)

    def setting_part(name: str, title: str, names: tuple[str, ...], **more) -> Part:
        return Part(name, title, lambda: _settings(app_dir, names),
                    lambda data, replace: _load_settings(app_dir, names, data),
                    kept_files(config), call=_called, **more)  # fmt: skip

    layout = LayoutStore.of(app_dir)
    places = {p.id for p in PLACES} | set(LISTS) - {"list.lamps"}
    memory = Memory(app_dir / "memory.yaml")

    def load_memory(data, replace: bool) -> int:
        mine = [e.as_item() for e in memory.load()]
        items, came = merged(mine, data, replace, lambda i: parse_memory([i]), "text")
        memory.put_all(parse_memory(items))
        return came

    found = [
        setting_part("settings", "Settings", SETTINGS),
        setting_part("trust", "What Abdoh may do", TRUST, load_ticked=False,
                     warn=lambda data: looser(app_dir, data)),
        items_part("commands", "Commands", CommandsStore(app_dir / "commands.yaml"),
                   lambda i: parse_commands([i]), warn=lambda d: starting("commands", d)),
        items_part("modes", "Modes", ModesStore(app_dir / "modes.yaml"), parse_mode,
                   warn=lambda d: starting("modes", d)),
        items_part("roles", "Act as", RoleStore(app_dir / "roles.yaml"), parse_role),
        _starts_part(app_dir),
        layout_part(layout, places),
        shortcuts_part(book, config),
    ]  # fmt: skip
    if routines is not None:
        found.append(_routines_part(routines, app_dir))
    found.append(_pages_part(app_dir))
    found.append(Part("memory", "Memory", lambda: [e.as_item() for e in memory.load()], load_memory,
                      kept_files(memory.path), save_ticked=False, load_ticked=False,
                      note="What Abdoh remembers about you: private."))  # fmt: skip
    return found


def _pages_part(app_dir: Path) -> Part:
    """Your pages (abdoh/pages), without their photos."""
    from abdoh.pages.store import Pages

    store = Pages.of(app_dir)

    def keep():
        before = {p["id"]: p for p in store.backup()}

        def done():
            def back() -> None:
                for page in store.backup():
                    if page["id"] not in before:
                        store.delete(page["id"])
                    elif page["blocks"] != before[page["id"]]["blocks"]:
                        store.put(page["id"], before[page["id"]])

            return back

        return done

    note = "What's written on them is private. Photos stay on this computer."
    return Part(
        "pages", "My pages", store.backup, store.put_back, keep, save_ticked=False, note=note
    )


def _starts_part(app_dir: Path) -> Part:
    """What starts by itself. The times go to another computer as they are; its apps, screens and
    headphones may have other names, so those come in switched off."""
    from abdoh.starts import TIME, StartError, StartStore, parse

    store = StartStore.of(app_dir)

    def load(data, replace: bool) -> int:
        kept = [] if replace else store.all()
        there = {(s.kind, s.name.casefold(), str(s.when)) for s in kept}
        new = []
        for item in data if isinstance(data, list) else []:
            try:
                one = parse(item)
            except StartError:
                continue
            if (one.kind, one.name.casefold(), str(one.when)) not in there:
                new.append(dataclasses.replace(one, on=one.on and one.when["kind"] == TIME))
        store.put([*kept, *new])
        return len(new)

    return Part("starts", "What starts by itself", lambda: [s.as_item() for s in store.all()], load,
                kept_files(store.path, then=store.read_again), warn=_started,
                call=_start_called)  # fmt: skip


def _start_called(item) -> str:
    from abdoh.starts import StartError, in_words, parse

    try:
        start = parse(item)
    except StartError:
        return ""
    return f"{start.what}, {in_words(start.when)}"


def _started(data) -> str:
    timed = [i for i in data if isinstance(i, dict) and (i.get("when") or {}).get("kind") == "time"
             and i.get("on") is not False] if isinstance(data, list) else []  # fmt: skip
    names = sorted({str((i.get("do") or {}).get("name")) for i in timed})
    return f"These start by themselves at their time: {', '.join(names)}." if names else ""


def _called(key: str) -> str:
    from abdoh.settings import _label

    return _label(key) if isinstance(key, str) else ""


def _routines_part(routines, app_dir: Path) -> Part:
    def read() -> list[dict]:
        rows = []
        for r in routines().list_routines():
            row = {k: v for k, v in r.to_dict().items() if k in ROUTINE and v}
            rows.append({**row, "paused": True} if r.status == "paused" else row)
        return rows

    def load(data, replace: bool) -> int:
        store = routines()
        kept = [] if replace else store.list_routines()
        there = {r.name.casefold() for r in kept}
        new = [i for i in data if isinstance(i, dict) and str(i.get("what") or "").strip()
               and str(i.get("name") or "").casefold() not in there]  # fmt: skip
        return store.take_in([{k: v for k, v in i.items() if k in ROUTINE} |
                       {"status": "paused" if i.get("paused") or i.get("may") else "active"}
                       for i in new], replace)  # fmt: skip

    keep = kept_files(app_dir / "routines.yaml", then=lambda: routines().read_again())
    return Part("routines", "Routines", read, load, keep, warn=working)
