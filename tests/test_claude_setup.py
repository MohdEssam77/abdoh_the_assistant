from pathlib import Path

import pytest

from abdoh.claude import setup
from abdoh.claude.brain import NOT_CONNECTED, BrainError
from abdoh.claude.code import NO_WINDOW
from abdoh.claude.setup import (
    SetupError,
    check_connection,
    claude_state,
    install_claude_code,
    set_api_key,
    set_openrouter_key,
    sign_in,
    sign_out,
)
from abdoh.config import ClaudeConfig, Config, load_config
from abdoh.events import Bus
from abdoh.ui.api import AppApi, UiState

EXE = Path("C:/Users/me/.local/bin/claude.exe")


def state(cfg=None, exe=EXE, info=None):
    return claude_state(cfg or Config(), find=lambda configured: exe, status=lambda e: info)


PRO = {"loggedIn": True, "authMethod": "claude.ai", "subscriptionType": "pro"}


def test_nothing_connected():
    s = state(exe=None)
    assert (s["installed"], s["connected"], s["using"]) == (False, False, None)
    assert s["summary"] == "Not connected."


def test_signed_in_with_a_plan():
    s = state(info=PRO)
    assert s["connected"] is True and s["using"] == "code" and s["plan"] == "pro"
    assert s["summary"] == "Connected with your Pro plan."


def test_installed_but_not_signed_in():
    s = state(info={"loggedIn": False})
    assert s["installed"] is True and s["connected"] is False
    assert "not signed in" in s["summary"]


def test_signed_in_with_a_console_account():
    s = state(info={"loggedIn": True, "authMethod": "console"})
    assert s["summary"] == "Connected with your Claude Console account."


def test_api_key_when_claude_code_is_missing():
    s = state(Config(anthropic_api_key="sk-ant-x"), exe=None)
    assert s["using"] == "api" and s["connected"] is True and s["has_api_key"] is True
    assert "sk-ant" not in str(s)  # never shown


def test_backend_choices():
    assert state(Config(claude=ClaudeConfig(backend="off")), info=PRO)["summary"].startswith(
        "No AI is connected"
    )
    api_only = Config(claude=ClaudeConfig(backend="api"), anthropic_api_key="sk-ant-x")
    assert state(api_only, info=PRO)["using"] == "api"


class Recorder:
    def __init__(self):
        self.calls = []

    def __call__(self, args, **kwargs):
        self.calls.append((args, kwargs))


class Proc:
    """A process that printed `lines` and is still running (waiting for the browser)."""

    def __init__(self, lines):
        self.stdout = iter(line + "\n" for line in lines)
        self.killed = False

    def poll(self):
        return 1 if self.killed else None

    def wait(self):
        return 0

    def kill(self):
        self.killed = True


class Starts(Recorder):
    def __init__(self, *lines):
        super().__init__()
        self.lines = lines
        self.procs = []

    def __call__(self, args, **kwargs):
        super().__call__(args, **kwargs)
        self.procs.append(Proc(self.lines))
        return self.procs[-1]


class NoTimer:
    def __init__(self, seconds, function):
        self.seconds, self.function = seconds, function

    def start(self):
        pass

    def cancel(self):
        pass


def test_install_runs_anthropics_installer_in_the_background():
    popen = Starts("Setting up Claude Code...")
    install_claude_code(popen, platform="win32", timer=NoTimer)
    ((args, kwargs),) = popen.calls
    assert args[0] == "powershell.exe" and "-NoExit" not in args
    assert args[-1] == "irm https://claude.ai/install.ps1 | iex"
    assert kwargs["creationflags"] == NO_WINDOW  # no window: the app shows how it's going
    with pytest.raises(SetupError, match="code.claude.com"):
        install_claude_code(popen, platform="linux")


SIGN_IN_SAYS = (  # what Claude Code's sign-in prints with no window (checked 2026-11-24)
    "Opening browser to sign in…",
    "If the browser didn't open, visit:",
    "https://claude.ai/oauth/authorize?z-abc",
)


def test_sign_in_runs_in_the_background_and_gives_the_link(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret")
    popen = Starts(*SIGN_IN_SAYS)
    assert sign_in(EXE, popen, timer=NoTimer) == "https://claude.ai/oauth/authorize?z-abc"
    ((args, kwargs),) = popen.calls
    assert args == [str(EXE), "auth", "login", "--claudeai"]
    assert kwargs["creationflags"] == NO_WINDOW  # no PowerShell window left open
    assert "ANTHROPIC_API_KEY" not in kwargs["env"]  # sign in with the account, not a key
    sign_in(EXE, popen, timer=NoTimer)  # pressed again: the first one stops
    assert popen.procs[0].killed and not popen.procs[1].killed


def test_a_sign_in_nobody_finishes_stops_waiting():
    timers = []

    def timer(seconds, function):
        timers.append(NoTimer(seconds, function))
        return timers[-1]

    popen = Starts(*SIGN_IN_SAYS)
    sign_in(EXE, popen, timer=timer)
    assert timers[0].seconds == 10 * 60
    timers[0].function()
    assert popen.procs[0].killed


def test_sign_out():
    run = Recorder()
    sign_out(EXE, run)
    assert run.calls[0][0] == [str(EXE), "auth", "logout"]


def test_api_key_is_checked_saved_and_removed(app_dir):
    cfg = load_config(app_dir)
    with pytest.raises(SetupError, match="sk-ant-"):
        set_api_key(cfg, "hello")
    set_api_key(cfg, "  sk-ant-abc123  ")
    assert load_config(app_dir).anthropic_api_key == "sk-ant-abc123"
    set_api_key(cfg, "")
    assert load_config(app_dir).anthropic_api_key is None


def test_a_key_in_the_file_wins_over_windows(app_dir, monkeypatch):
    """The friend's case: a key that is also a Windows environment variable can be removed and
    replaced in the app."""
    from abdoh.config import api_key_source

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-from-windows")
    cfg = load_config(app_dir)
    assert cfg.openrouter_api_key == "sk-or-from-windows"
    assert api_key_source(app_dir, "OPENROUTER_API_KEY") == "environment"
    assert claude_state(cfg, find=lambda c: None)["openrouter_key_source"] == "environment"
    set_openrouter_key(cfg, "")
    assert load_config(app_dir).openrouter_api_key is None  # removed, though Windows has one
    assert api_key_source(app_dir, "OPENROUTER_API_KEY") == ""
    set_openrouter_key(cfg, "sk-or-new")
    assert load_config(app_dir).openrouter_api_key == "sk-or-new"
    assert api_key_source(app_dir, "OPENROUTER_API_KEY") == "file"


def test_other_lines_of_the_env_file_stay(app_dir):
    lines = "OPENROUTER_API_KEY_OLD=x\nMUNSIT_API_KEY=m\n"
    (app_dir / ".env").write_text(lines, encoding="utf-8")
    set_openrouter_key(load_config(app_dir), "sk-or-1")
    text = (app_dir / ".env").read_text(encoding="utf-8")
    assert "OPENROUTER_API_KEY_OLD=x" in text and "MUNSIT_API_KEY=m" in text
    assert "OPENROUTER_API_KEY=sk-or-1" in text


@pytest.mark.parametrize("bad", ["sk-or-abc def", "sk-or-abc\u200b", "sk-or-ab\tc"])
def test_keys_with_characters_a_key_cant_have_are_refused(app_dir, bad):
    with pytest.raises(SetupError, match="character a key can't have"):
        set_openrouter_key(load_config(app_dir), bad)


def test_a_rejected_key_isnt_saved(app_dir):
    cfg = load_config(app_dir)
    with pytest.raises(SetupError, match="OpenRouter rejected that key"):
        set_openrouter_key(cfg, "sk-or-bad", check=lambda key: False)
    assert load_config(app_dir).openrouter_api_key is None


def test_a_key_that_cant_be_checked_is_saved_with_a_note(app_dir):
    def offline(key):
        raise OSError("no network")

    note = set_openrouter_key(load_config(app_dir), "sk-or-1", check=offline)
    assert "couldn't be reached to check it" in note
    assert load_config(app_dir).openrouter_api_key == "sk-or-1"
    note = set_api_key(load_config(app_dir), "sk-ant-1", check=offline)
    assert "Anthropic couldn't be reached" in note


def test_a_key_that_cant_be_written_says_why(app_dir, monkeypatch):
    def refuse(*args, **kwargs):
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr("abdoh.claude.setup.save_api_key", refuse)
    with pytest.raises(SetupError, match="Couldn't save the key: Access is denied"):
        set_openrouter_key(load_config(app_dir), "")


def test_the_app_says_why_a_key_wasnt_removed(app_dir, monkeypatch):
    def refuse(*args, **kwargs):
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr("abdoh.claude.setup.save_api_key", refuse)
    api = AppApi(Bus(), UiState(), load_config(app_dir))
    result = api.set_openrouter_key("")
    assert result == {"ok": False, "error": "Couldn't save the key: Access is denied."}


@pytest.mark.real_key_checks
def test_anthropic_key_check():
    import httpx

    from abdoh.claude.setup import anthropic_key_works

    def handler(request):
        bad = request.headers["x-api-key"] == "sk-ant-bad"
        return httpx.Response(401 if bad else 200, json={})

    http = httpx.Client(transport=httpx.MockTransport(handler))
    assert anthropic_key_works("sk-ant-good", http) is True
    assert anthropic_key_works("sk-ant-bad", http) is False


class FakeBrain:
    name = "Claude Code"

    def __init__(self, reply=None, error=None):
        self.reply, self.error = reply, error

    def stream(self, prompt, image=None):
        if self.error:
            raise self.error
        yield self.reply

    def close(self):
        self.closed = True


def test_check_connection():
    assert check_connection(Config(), make=lambda cfg: None) == {
        "ok": False,
        "error": NOT_CONNECTED,
    }
    brain = FakeBrain(" OK ")
    ok = check_connection(Config(), make=lambda cfg: brain)
    assert ok == {"ok": True, "reply": "OK", "via": "Claude Code"}
    assert brain.closed  # no Claude Code process left running after the test
    limit = check_connection(Config(), make=lambda cfg: FakeBrain(error=BrainError("Limit.")))
    assert limit == {"ok": False, "error": "Limit."}


def test_check_one_account_whatever_use_says():
    from abdoh.claude import health

    made = []

    def make_for(cfg, which, chosen=False):
        made.append((which, chosen))
        return FakeBrain(error=BrainError("Key rejected.", kind="key")) if which == "api" else None

    result = check_connection(Config(), "api", make_for=make_for)
    assert result == {"ok": False, "error": "Key rejected.", "kind": "key"}
    assert made == [("api", True)]
    assert health.of("api")["kind"] == "key"  # the card shows it
    assert check_connection(Config(), "openrouter", make_for=make_for) == {
        "ok": False, "error": "There's no OpenRouter key."
    }  # fmt: skip

    class Works(FakeBrain):
        def ai(self):
            return "Claude"

    ok = check_connection(Config(), "api", make_for=lambda cfg, which, chosen=False: Works("OK"))
    assert ok == {"ok": True, "reply": "OK", "via": "Claude"}
    assert health.of("api") is None  # it works again


# ----- through the app -----


class FakeSetup:
    SetupError = setup.SetupError

    def __init__(self, exe=EXE, fail=False):
        self.exe = exe
        self.fail = fail
        self.done = []

    def find_claude_code(self, configured):
        return self.exe

    def claude_state(self, cfg):
        return {"connected": True, "summary": "Connected with your Pro plan."}

    def _do(self, name, *args):
        if self.fail:
            raise setup.SetupError(f"{name} failed")
        self.done.append((name, *args))

    def install_claude_code(self):
        self._do("install")

    def sign_in(self, exe):
        self._do("sign_in", exe)
        return "https://claude.ai/oauth/authorize?z-abc"

    def sign_out(self, exe):
        self._do("sign_out", exe)

    def set_api_key(self, cfg, key):
        self._do("key", key)

    def check_connection(self, cfg, which=""):
        return {"ok": True, "reply": "OK", "via": "Claude Code"}


def requests(bus):
    out = []
    while (message := bus.next_request(timeout=0)) is not None:
        out.append(message)
    return out


def app(app_dir, **kwargs):
    bus = Bus()
    fake = FakeSetup(**kwargs)
    return AppApi(bus, UiState(), load_config(app_dir), claude_setup=fake), bus, fake


def test_app_connects_claude(app_dir):
    api, bus, fake = app(app_dir)
    assert api.claude_status()["summary"] == "Connected with your Pro plan."
    assert api.install_claude() == {"ok": True}
    assert api.claude_sign_in() == {"ok": True, "url": "https://claude.ai/oauth/authorize?z-abc"}
    assert api.claude_test()["reply"] == "OK"
    assert requests(bus) == []  # nothing changed yet
    assert api.claude_sign_out() == {"ok": True}
    assert api.set_api_key("sk-ant-x") == {"ok": True}
    api.refresh_claude()
    assert requests(bus) == [("settings_changed", None)] * 3  # Abdoh reconnects each time
    assert [d[0] for d in fake.done] == ["install", "sign_in", "sign_out", "key"]


def test_app_explains_problems(app_dir):
    api, bus, _ = app(app_dir, exe=None)
    assert api.claude_sign_in() == {"ok": False, "error": "Install Claude Code first."}
    assert api.claude_sign_out()["ok"] is False
    failing, bus, _ = app(app_dir, fail=True)
    assert failing.install_claude() == {"ok": False, "error": "install failed"}
    assert failing.set_api_key("x") == {"ok": False, "error": "key failed"}
    assert requests(bus) == []


# ----- your claude.ai connectors -----


def test_connectors_show_which_ones_claude_may_use():
    from abdoh.claude.setup import connectors

    cfg = Config()
    found = [{"name": "Gmail", "status": "connected"}, {"name": "Notion", "status": "failed"}]
    state = connectors(cfg, find=lambda path: Path("claude.exe"), listing=lambda exe: found)
    assert state["available"] and state["url"].startswith("https://claude.ai/")
    assert state["connectors"] == [
        {"name": "Gmail", "status": "connected", "on": True},
        {"name": "Notion", "status": "failed", "on": False},
        {"name": "Google Calendar", "status": "not connected", "on": True},  # turn it on there
    ]


def test_connectors_need_claude_code():
    from abdoh.claude.setup import connectors

    state = connectors(Config(), find=lambda path: None, listing=lambda exe: [])
    assert state["available"] is False and "Claude Code" in state["reason"]


def test_signing_in_again_ends_a_signed_out_rest(tmp_path):
    from abdoh.claude import health
    from abdoh.claude.setup import claude_state

    health.failed("code", "signed_out", "Claude Code isn't signed in.", 0.0)
    cfg = Config(app_dir=tmp_path)
    state = claude_state(cfg, find=lambda _: tmp_path / "claude.exe", status=lambda _: {})
    assert state["health"]["code"]["kind"] == "signed_out"
    claude_state(cfg, find=lambda _: tmp_path / "claude.exe", status=lambda _: {"loggedIn": True})
    assert health.of("code") is None


def test_the_card_gets_the_order_and_the_accounts_there(tmp_path):
    from abdoh.claude.setup import claude_state

    cfg = Config(app_dir=tmp_path, openrouter_api_key="sk-or-x")
    cfg.claude.order = ["openrouter", "code"]
    state = claude_state(cfg, find=lambda _: tmp_path / "claude.exe", status=lambda _: {})
    assert state["order"][:3] == ["openrouter", "code", "chatgpt"]
    assert state["present"] == ["openrouter", "code"]
    assert state["using"] == "openrouter"
