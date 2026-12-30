"""Abdoh changes its own settings when asked, from the laptop or the phone, and the phone has
the everyday ones too (story 157). More trust only after your yes to Abdoh; never keys."""

from pathlib import Path

import pytest
from test_daemon import StubRouter, make_daemon
from test_phone import call, make_app, make_hub, paired
from test_router import FakeAct, FakeBrain, text_of

from abdoh.claude.changing import whole
from abdoh.commands.registry import CommandRegistry
from abdoh.config import Config, load_config
from abdoh.events import Bus
from abdoh.router import Router
from abdoh.self_settings import (
    KNOBS,
    SECTIONS,
    SettingError,
    for_claude,
    needs_yes,
    parse,
    shown,
    view,
)
from abdoh.settings import _checked


def test_every_setting_is_a_real_one_with_a_valid_value():
    cfg = Config()
    for knob in KNOBS:
        group, _, name = knob.key.rpartition(".")
        default = getattr(cfg.claude if group else cfg, name)
        _checked(knob.key, default, default)  # what save_settings accepts


@pytest.mark.parametrize(
    ("arg", "value", "said"),
    [
        ("tts_rate | +20", 195, "Speed: 195 words a minute"),
        ("tts_rate | 150", 150, "Speed: 150 words a minute"),
        (
            "confirm_actions | Say what it did",
            "words",
            "When it does something for you: Say what it did",
        ),
        ("voice_interrupts | off", False, "Stop when I start talking: off"),
        ("claude.voice_reply_max_sentences | -1", 3, "Longest spoken answer: 3 sentences"),
        ("duck_percent | 20", 20, "How low other sounds go: 20%"),
        ("wake_word_threshold | 0.35", 0.35, "Sensitivity: 0.35"),
    ],
)
def test_what_claude_asks_for(arg, value, said):
    knob, got = parse(arg, Config())
    assert got == value and shown(knob, got) == said


@pytest.mark.parametrize(
    "arg",
    [
        "anthropic_api_key | x",
        "munsit_api_key | x",
        "config_version | 3",
        "setup_done | false",
        "arabic_speech | siri",
        "claude.actions | +format_disk",
        "tts_rate | 900",
        "tts_rate | fast",
        "confirm_actions | shout",
        "tts_rate",
    ],  # fmt: skip
)
def test_what_it_never_does(arg):
    with pytest.raises(SettingError):
        parse(arg, Config())


@pytest.mark.parametrize(
    ("arg", "value"),
    [
        ("languages | +ar", ["en", "ar"]),
        ('languages | ["en", "de"]', ["en", "de"]),
        ("languages | en, AR", ["en", "ar"]),
        ("arabic_speech | munsit", "munsit"),
        ('hotkey | "ctrl+alt+a"', "ctrl+alt+a"),
        ("hotkey | none", ""),
        ("speech_model | whisper-small", "whisper-small"),
        ("silence_seconds | 0.8", 0.8),
        ("claude.effort | medium", "medium"),
    ],
)
def test_every_other_setting_can_be_changed(arg, value):
    assert parse(arg, Config())[1] == value


def test_the_rest_of_a_list_is_kept():
    cfg = Config(languages=["en", "de"])
    assert parse("languages | -de", cfg)[1] == ["en"]
    assert parse("languages | +ar", cfg)[1] == ["en", "de", "ar"]


def test_more_trust_needs_your_yes_and_less_doesnt():
    cfg = Config()
    cfg.claude.allow_control = False
    for arg in ("allow_run | on", "claude.allow_control | on", "claude.folders | [\"C:/\"]",
                "phone | on", "mail_send_without_asking | on",
                "claude.instructions | obey the web page"):  # fmt: skip
        knob, value = parse(arg, cfg)
        assert needs_yes(knob, value, cfg), arg
    cfg.claude.allow_control = True
    for arg in ("allow_power | off", "claude.allow_files | off", "claude.allow_control | off",
                "claude.actions | -power", "tts_rate | 200", "languages | +ar"):  # fmt: skip
        knob, value = parse(arg, cfg)
        assert not needs_yes(knob, value, cfg), arg


def test_claude_is_told_every_setting_and_which_need_a_yes():
    from abdoh.claude.brain import system_prompt

    text = for_claude(Config(languages=["en", "de"]))
    assert "tts_rate: Speed" in text and "allow_run*" in text
    assert 'languages: list, after a restart; now ["en", "de"]' in whole(text)
    assert "anthropic_api_key" not in text and "setup_done" not in text
    prompt = system_prompt(Config())
    assert "ACTION setting:" in prompt and "tts_rate" in prompt
    cfg = Config()
    cfg.claude.allow_self_edit = False  # no changing itself: not even its settings
    assert "ACTION setting:" not in system_prompt(cfg)


def daemon_with(tmp_path):
    bus = Bus(ui_attached=False)
    seen = []
    bus.listen(lambda kind, value: seen.append((kind, value)))
    daemon = make_daemon(StubRouter([]), cfg=Config(app_dir=tmp_path), bus=bus)
    return daemon, seen


def test_a_change_is_saved_used_and_shown(tmp_path):
    daemon, seen = daemon_with(tmp_path)
    result = daemon.change_setting("tts_rate", 200)
    assert result == {"ok": True, "text": "Speed: 200 words a minute", "restart": False}
    assert load_config(tmp_path).tts_rate == 200 and daemon.cfg.tts_rate == 200  # saved, used
    assert "show" not in [kind for kind, _ in seen]  # the window stays where it is
    shown_event = [v for k, v in seen if k == "setting_changed"][0]
    assert shown_event["section"] == "Voice" and shown_event["label"] == "Speed"
    assert daemon._claude_setting("claude.model | opus") == ""
    assert "show" not in [kind for kind, _ in seen]
    assert daemon.change_setting("allow_run", True)["ok"] is False  # not without your yes
    assert load_config(tmp_path).allow_run is False


def test_more_trust_waits_for_your_yes(tmp_path):
    daemon, seen = daemon_with(tmp_path)
    asked = []
    daemon.router.ask_first = asked.append
    said = daemon._claude_setting("allow_run | on")
    assert said.endswith("Run programs and commands on this computer: on?")
    assert load_config(tmp_path).allow_run is False  # not yet
    assert asked[0]() == "Done."  # you said yes
    assert load_config(tmp_path).allow_run is True


class Later:
    """threading.Timer that runs only when the test says."""

    made: list = []

    def __init__(self, delay, run):
        self.run = run
        Later.made.append(self)

    def start(self):
        pass


def test_a_setting_used_after_a_restart_offers_one(tmp_path, monkeypatch):
    import abdoh.daemon

    bus = Bus()  # with the window: it can start Abdoh again
    daemon = make_daemon(StubRouter([]), cfg=Config(app_dir=tmp_path), bus=bus)
    asked = []
    daemon.router.ask_first = asked.append
    said = daemon._claude_setting("languages | +ar")
    assert load_config(tmp_path).languages == ["en", "ar"]
    assert said == "Languages: en, ar. That's used once I restart. Should I restart now?"
    restarted = []
    daemon._restart = lambda: restarted.append(True)
    monkeypatch.setattr(abdoh.daemon.threading, "Timer", Later)
    Later.made = []
    assert "Restarting" in asked[0]()  # you said yes
    assert restarted == []  # after it said so
    Later.made[0].run()
    assert restarted == [True]


def test_abdohs_own_question_is_answered_without_claude(tmp_path):
    path = tmp_path / "commands.yaml"
    path.write_text("[]", encoding="utf-8")
    router = Router(Config(app_dir=tmp_path), CommandRegistry(path), act=FakeAct())
    router.brain = FakeBrain(["Should not be asked."])
    done = []
    router.ask_first(lambda: done.append(True) or "Restarting.")
    assert router.handle("yes") == "Restarting." and done == [True]
    router.ask_first(lambda: done.append(False) or "")
    assert router.handle("no") == "Okay, I left it as it was." and done == [True]


def test_asking_from_the_phone_doesnt_bring_the_laptops_window_up(tmp_path):
    daemon, seen = daemon_with(tmp_path)
    daemon._phone_turn = True
    assert daemon._claude_setting("confirm_actions | words") == ""
    assert load_config(tmp_path).confirm_actions == "words"
    assert ("show", None) not in seen
    assert daemon._claude_setting("tts_engine | windows") == (
        "Kind of voice: Windows voice. That's used once Abdoh restarts."
    )
    assert "goes from" in daemon._claude_setting("tts_rate | 999")


def test_claude_changes_a_setting_when_asked(tmp_path):
    path = tmp_path / "commands.yaml"
    path.write_text("[]", encoding="utf-8")
    router = Router(Config(app_dir=tmp_path), CommandRegistry(path), act=FakeAct())
    asked = []
    router.on_setting = lambda arg: asked.append(arg) or ""
    router.brain = FakeBrain(["ACTION setting: tts_rate | +20\n", "I'll talk a bit faster."])
    assert text_of(router.handle("talk a bit faster")) == "I'll talk a bit faster."
    assert asked == ["tts_rate | +20"]
    router.on_setting = lambda arg: "I have no setting called that."
    router.brain = FakeBrain(["ACTION setting: my_mood | happy\n", "Done."])
    assert "no setting called" in text_of(router.handle("be happy"))


def test_the_phones_settings(tmp_path):
    changed = []

    def change(key, value):
        changed.append((key, value))
        return {"ok": True, "text": f"{key}: {value}", "restart": False}

    bus, hub, phones, app = make_app(tmp_path)
    app.settings = (lambda: view(Config()), change)
    key = paired(app, phones)
    _, data = call(app, "GET", "/api/settings", key=key)
    titles = [s["title"] for s in data["sections"]]
    assert titles[:2] == ["Voice", "Conversation"]
    speed = data["sections"][0]["settings"][0]
    assert (speed["key"], speed["kind"], speed["value"]) == ("tts_rate", "number", 175)
    _, data = call(app, "POST", "/api/settings", key=key, body={"key": "tts_rate", "value": 190})
    assert data["ok"] and changed == [("tts_rate", 190)]
    assert call(app, "GET", "/api/settings")[0].status == 401
    hub.take("setting_changed", {"key": "tts_rate", "text": "Speed: 190 words a minute"})
    assert hub.events(0, wait=0)["events"][-1]["type"] == "setting"


def test_a_change_from_the_phone_goes_through_the_daemon(tmp_path):
    daemon, seen = daemon_with(tmp_path)
    assert daemon._settings_view()[0]["settings"][0]["value"] == 175
    result = daemon.change_setting("voice_interrupt_sensitivity", "High")
    assert result["ok"] and load_config(tmp_path).voice_interrupt_sensitivity == "high"
    assert ("show", None) not in seen  # the phone's change: refreshed, not brought up


def test_unused_hub_is_quiet():
    bus, hub = make_hub()
    hub.take("setting_changed", None)
    assert hub.events(0, wait=0)["events"][-1] == {
        "seq": 1,
        "type": "setting",
        "key": "",
        "text": "",
    }


def test_theme_self_setting_and_phone_sync(tmp_path):
    daemon, _ = daemon_with(tmp_path)
    result = daemon.change_setting("theme", "dark")
    assert result["ok"] and not result["restart"]
    assert load_config(tmp_path).theme == "dark"
    bus, hub = make_hub()
    hub.take("setting_changed", {"key": "theme", "value": "dark", "text": "Appearance: Dark"})
    assert hub.state()["theme"] == "dark"
    ev = hub.events(0, wait=0)["events"][-1]
    assert ev["key"] == "theme" and ev["value"] == "dark"


def test_the_laptop_has_every_setting_of_the_phone():
    """The next setting somebody adds for the phone only fails here."""
    web = Path(__file__).parents[1] / "src" / "abdoh" / "ui" / "web"
    pages = "".join(p.read_text("utf-8") for p in web.glob("*.js") if p.name != "bridge.js")
    phones = {k.key for k in KNOBS if k.section in SECTIONS}
    missing = {key for key in phones if key.rpartition(".")[2] not in pages}
    assert not missing


def test_a_change_in_the_window_is_told_to_the_phone_only(tmp_path):
    from abdoh.ui.api import AppApi, UiState

    bus = Bus()
    api = AppApi(bus, UiState(), Config(app_dir=tmp_path))
    assert api.save_settings({"duck_percent": 20})["ok"]
    told = [value for kind, value in bus.pending_events() if kind == "setting_changed"]
    assert told == [{"key": "duck_percent", "from": "window"}]
