import shutil
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


def _real_claude() -> set[Path]:
    from abdoh_core.proc import editor_binaries, find_claude_code

    return {Path(p).resolve() for p in (find_claude_code(), *editor_binaries(Path.home())) if p}


REAL_CLAUDE = _real_claude()


@pytest.fixture
def app_dir(tmp_path, monkeypatch):
    """A temp app dir containing the example files, with no API key in the environment."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    for name in ("config.example.yaml", "commands.example.yaml"):
        shutil.copyfile(REPO / name, tmp_path / name)
    return tmp_path


@pytest.fixture(autouse=True)
def no_log_left_behind():
    """A test that sets up logging (Abdoh's or Codoh's start) leaves nothing on the root logger:
    one test once left a handler on the user's real ~/.abdoh/abdoh.log, and every later test
    wrote into it."""
    import logging

    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield
    for handler in list(root.handlers):
        if handler not in handlers:
            root.removeHandler(handler)
            handler.close()
    for handler in handlers:
        if handler not in root.handlers:
            root.addHandler(handler)
    root.setLevel(level)


@pytest.fixture(autouse=True)
def no_real_key_presses(monkeypatch):
    """Tests never press real keys: a media key changes this computer's volume."""
    if sys.platform == "win32":
        import ctypes

        def refuse(*args):
            raise AssertionError("a test pressed a real key")

        monkeypatch.setattr(ctypes.windll.user32, "keybd_event", refuse)


@pytest.fixture(autouse=True)
def no_real_claude(monkeypatch):
    """Tests never start the Claude Code of this computer: it would cost the user's plan. For the
    app it's as if it couldn't be started."""
    import subprocess

    start = subprocess.Popen.__init__

    def guarded(self, args, *more, **options):
        first = args if isinstance(args, (str, bytes, Path)) else next(iter(args), "")
        if Path(str(first)).resolve() in REAL_CLAUDE:
            raise OSError("the real Claude isn't started in tests")
        start(self, args, *more, **options)

    monkeypatch.setattr(subprocess.Popen, "__init__", guarded)


@pytest.fixture(autouse=True)
def no_real_music_paused(monkeypatch):
    """Codoh's spoken notices never pause or lower what plays on this computer during the tests."""

    class NoDucker:
        def __init__(self, **options):
            pass

        def duck(self, *args, **options):
            return 0

        def release(self):
            pass

    monkeypatch.setattr("codoh.voice_service.Ducker", NoDucker)


@pytest.fixture(autouse=True)
def no_real_documents(monkeypatch):
    """Codoh's chats without a project never make their folder in the real Documents folder."""

    def nowhere():
        raise OSError("no Documents folder in tests")

    monkeypatch.setattr("codoh.engine.no_project.documents", nowhere)


@pytest.fixture(autouse=True)
def no_real_windows(monkeypatch):
    """Tests never open real folders, files or settings pages (Explorer would pop up)."""
    import os

    if hasattr(os, "startfile"):

        def refuse(*args, **kwargs):
            raise AssertionError(f"a test opened a real window: {args}")

        monkeypatch.setattr(os, "startfile", refuse)


@pytest.fixture(autouse=True)
def no_waiting_to_ask_again(monkeypatch):
    """A busy AI is asked once more after a moment: no moment in tests."""
    monkeypatch.setattr("abdoh.claude.gemini.RETRY_SECONDS", 0.0)
    monkeypatch.setattr("abdoh.claude.openrouter.RETRY_SECONDS", 0.0)


@pytest.fixture(autouse=True)
def no_bundled_models(tmp_path_factory, monkeypatch):
    """Tests never see the models in this checkout's models/ folder or the machine's real shared
    or legacy model caches: only the example files ship with the (pretend) app, so results are
    the same on every machine."""
    from abdoh_core import paths as core_paths

    bundle = tmp_path_factory.mktemp("bundle")
    suite = tmp_path_factory.mktemp("suite")
    legacy = tmp_path_factory.mktemp("legacy_models")
    for name in ("config.example.yaml", "commands.example.yaml"):
        shutil.copyfile(REPO / name, bundle / name)
    monkeypatch.setattr("abdoh.config.BUNDLE_DIR", bundle)
    monkeypatch.setattr("abdoh.settings.BUNDLE_DIR", bundle)
    monkeypatch.setattr("codoh.config.installed_abdoh_models_dir", lambda: None)
    orig_suite = core_paths.suite_data_dir
    orig_legacy = core_paths.legacy_abdoh_models_dir
    monkeypatch.setattr(
        core_paths,
        "suite_data_dir",
        lambda *, env=None, platform=None: (
            suite if env is None else orig_suite(env=env, platform=platform)
        ),
    )
    monkeypatch.setattr(
        core_paths,
        "legacy_abdoh_models_dir",
        lambda *, env=None, platform=None: (
            legacy if env is None else orig_legacy(env=env, platform=platform)
        ),
    )


@pytest.fixture(autouse=True)
def no_real_conversations(tmp_path_factory, monkeypatch):
    """Tests never read, write or clean this computer's real conversations: Config() points at
    the real Abdoh folder, so its conversations folder becomes a temporary one."""
    from abdoh import conversations
    from abdoh.config import DEFAULT_APP_DIR

    real = (DEFAULT_APP_DIR / conversations.FOLDER).resolve()
    spare = tmp_path_factory.mktemp("conversations")
    original = conversations.Conversations.__init__

    def init(self, folder, *args, **kwargs):
        original(self, spare if Path(folder).resolve() == real else folder, *args, **kwargs)

    monkeypatch.setattr(conversations.Conversations, "__init__", init)


@pytest.fixture(autouse=True)
def no_real_folder_moves(monkeypatch):
    """Tests that start the app never move this computer's real Abdoh folders to Abdoh's
    (tests/test_rename.py tests the real function on temporary folders)."""
    monkeypatch.setattr("abdoh.rename.move_old_folders", lambda *a, **k: [])


@pytest.fixture(autouse=True)
def no_real_key_checks(request, monkeypatch):
    """Tests never ask Anthropic, OpenRouter or Google whether a key works: every key is accepted
    (tests of the check itself are marked real_key_checks and give it a fake connection)."""
    if request.node.get_closest_marker("real_key_checks"):
        return
    monkeypatch.setattr("abdoh.claude.setup.anthropic_key_works", lambda key, http=None: True)
    monkeypatch.setattr("abdoh.claude.openrouter.key_works", lambda key, http=None: True)
    monkeypatch.setattr("abdoh.claude.gemini.key_works", lambda key, http=None: True)
    # ... nor for the credit left (the daemon reads it in the background with a key)
    monkeypatch.setattr("abdoh.daemon.Daemon._read_credit", lambda self: None)


@pytest.fixture(autouse=True)
def fresh_ai_health():
    """Each test starts with no AI account marked as failing (abdoh.claude.health)."""
    from abdoh.claude import health

    health.clear_all()
    yield
    health.clear_all()


@pytest.fixture(autouse=True)
def no_answer_judge(monkeypatch):
    """No test's yes is judged by an AI unless it sets its own judge (a daemon built in an
    earlier test never leaves its judge behind)."""
    monkeypatch.setattr("abdoh.system_skills._judge", None)
    monkeypatch.setattr("abdoh.chat_apps._CURRENT", [None, None])  # and no chat apps linked


@pytest.fixture(autouse=True)
def no_real_oneshot_ai(monkeypatch):
    """Tests never ask a real AI (Codoh's orchestrator does by default, with the Claude Code on
    this computer): no account answers, unless a test passes its own providers."""
    monkeypatch.setattr("abdoh_core.ai.oneshot._PROVIDERS", {})


@pytest.fixture(autouse=True)
def no_real_antigravity(monkeypatch):
    """Tests never find or run a real Antigravity (`agy`): its setup finds none (tests give
    theirs a fake one)."""
    from abdoh_core.ai.agents import agy_setup

    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to run the real Antigravity")

    setups: dict = {}

    def shared(app_dir):
        key = str(app_dir)
        if key not in setups:
            setups[key] = agy_setup.AgySetup(app_dir, find=lambda: None, ask=refuse, popen=refuse,
                                             get_version=lambda exe: "")  # fmt: skip
        return setups[key]

    monkeypatch.setattr(agy_setup, "shared", shared)


@pytest.fixture(autouse=True)
def no_real_opencode(monkeypatch):
    """Tests never download OpenCode (tests give theirs a fake download)."""
    from abdoh_core.ai.agents import opencode

    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to download OpenCode")

    monkeypatch.setattr(
        opencode, "shared", lambda app_dir: opencode.OpenCodeSetup(app_dir, latest_release=refuse)
    )


@pytest.fixture(autouse=True)
def no_real_work(monkeypatch):
    """The AIs without tools offer ACTION work only when a test says there's an agent: their
    prompts never check the real Codex, Antigravity or OpenCode (abdoh/claude/work.py)."""
    monkeypatch.setattr("abdoh.claude.work.name_for", lambda cfg, account: "")


class _NoWindow:
    def __init__(self, rect):
        import numpy as np

        self.rect = rect
        self.buffer = np.zeros((rect[3], rect[2], 4), np.uint8)

    def show(self, dirty):
        pass

    def hide(self):
        pass

    def close(self):
        pass


class _NoScreen:
    """The overlay's backend in tests: no windows, no mouse, no keys."""

    def monitors(self):
        return [(0, 0, 1920, 1080)]

    def screen(self, rect):
        return _NoWindow(rect)

    def pump(self):
        pass

    def mouse(self):
        return None

    def pressed(self, what):
        return False


@pytest.fixture(autouse=True)
def no_real_overlay(monkeypatch):
    """Tests never draw on the real screen (ABDOH_EPIC_20.md): the overlay gets no windows."""
    monkeypatch.setattr("abdoh.overlay._windows", lambda hidden: _NoScreen())
    monkeypatch.setattr("abdoh.claude.screen.grab_place", lambda: (0, 0, 1920, 1080))
    monkeypatch.setattr("abdoh.overlay.elements.begin", lambda point: None)  # no UI Automation
