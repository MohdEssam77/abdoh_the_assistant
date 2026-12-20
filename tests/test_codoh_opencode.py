"""OpenRouter's models in Codoh (story 172): the routing, each agent's environment (the key only
in the agent's own process), OpenCode's chat over ACP and its download. Fakes only."""

import hashlib
import io
import json
import zipfile

import pytest

from abdoh import download
from abdoh_core.ai.agents import agent_for, opencode
from abdoh_core.ai.agents.codex_setup import Asset
from tests.test_codoh_antigravity import FakeAgy, wait_for


def test_the_routing():
    assert opencode.runner_for("anthropic/claude-sonnet-5.5") == "claude"
    assert opencode.runner_for("openai/gpt-6.2") == "codex"
    for model in ("google/gemini-3-pro", "qwen/qwen4-coder", "z-ai/glm-5", "deepseek/v4", ""):
        assert opencode.runner_for(model) == "opencode"
    assert agent_for("openrouter", "openai/gpt-6.2") == "codex"
    assert agent_for("claude") == "claude" and agent_for("gemini") == "antigravity"


def test_the_environments(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "not-this")
    assert opencode.claude_env("sk-or-k") == {"ANTHROPIC_BASE_URL": "https://openrouter.ai/api",
                                               "ANTHROPIC_AUTH_TOKEN": "sk-or-k",
                                               "ANTHROPIC_API_KEY": ""}  # fmt: skip
    env = opencode.codex_env(tmp_path, "sk-or-k")
    config = (tmp_path / "agents" / "codex-openrouter" / "config.toml").read_text("utf-8")
    assert env["OPENROUTER_API_KEY"] == "sk-or-k" and "sk-or-k" not in config
    assert 'wire_api = "responses"' in config and 'model_provider = "openrouter"' in config
    env = opencode.opencode_env(tmp_path, "sk-or-k")
    settings = json.loads(open(env["OPENCODE_CONFIG"], encoding="utf-8").read())
    assert settings["share"] == "disabled" and settings["autoupdate"] is False
    assert "sk-or-k" not in json.dumps(settings) and env["OPENROUTER_API_KEY"] == "sk-or-k"
    assert "OPENAI_API_KEY" not in env


def test_an_opencode_chat_over_acp(tmp_path):
    folder = tmp_path / "project"
    folder.mkdir()
    fake = FakeAgy(lambda server, params: server.say("Done."))
    events = []
    chat = opencode.OpenCodeChat(tmp_path / "opencode.exe", folder, events.append,
                                 model="qwen/qwen4-coder", key="sk-or-k", app_dir=tmp_path,
                                 popen=fake.popen)  # fmt: skip
    chat.send("Add a test")
    done = wait_for(lambda: [e for e in events if e["type"] == "done"])[0]
    assert done["ok"] and fake.proc.command == [str(tmp_path / "opencode.exe"), "acp"]
    assert fake.proc.kwargs["env"]["OPENROUTER_API_KEY"] == "sk-or-k"
    assert fake.asked("session/set_model")[0]["modelId"] == "openrouter/qwen/qwen4-coder"
    assert chat.agent == "opencode"
    fake = FakeAgy()
    fake.error = {"code": -32603, "message": "402 Insufficient credits"}
    events.clear()
    chat = opencode.OpenCodeChat(tmp_path / "opencode.exe", folder, events.append,
                                 key="sk-or-k", app_dir=tmp_path, popen=fake.popen)  # fmt: skip
    chat.send("hi")
    done = wait_for(lambda: [e for e in events if e["type"] == "done"])[0]
    assert "credit has run out" in done["error"] and not done["limit"]


def zipped(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buffer.getvalue()


def test_downloading_opencode(tmp_path):
    package = zipped({"opencode.exe": b"MZ opencode"})
    digest = hashlib.sha256(package).hexdigest()
    release = {
        "tag_name": "v1.18.11",
        "assets": [
            {"name": opencode.package_name(), "size": len(package), "digest": f"sha256:{digest}"}
        ],
    }

    class Answer(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    version, asset = opencode.latest(lambda request, timeout: Answer(json.dumps(release).encode()))
    assert version == "1.18.11" and asset.files[0][2] == digest
    assert asset.url(asset.files[0][0]).startswith(
        "https://github.com/anomalyco/opencode/releases/download/v1.18.11/"
    )

    def fetch(asset, where, progress):
        where.mkdir(parents=True, exist_ok=True)
        (where / asset.files[0][0]).write_bytes(package)
        progress(1, 1)

    setup = opencode.OpenCodeSetup(tmp_path, latest_release=lambda: (version, asset),
                                   fetch=fetch, run_later=lambda fn: fn(),
                                   platform_name="win32")  # fmt: skip
    assert setup.status()["state"] == "missing"
    status = setup.setup()
    assert status["state"] == "ready" and status["version"] == "1.18.11"
    assert setup.exe() == tmp_path / "agents" / "opencode" / "1.18.11" / "opencode.exe"


def test_a_download_that_fails_and_a_bad_zip(tmp_path):
    def refuse():
        raise download.DownloadError(opencode.NO_CHECKSUM)

    setup = opencode.OpenCodeSetup(tmp_path, latest_release=refuse, run_later=lambda fn: fn(),
                                   platform_name="win32")  # fmt: skip
    status = setup.setup()
    assert status["state"] == "failed" and status["error"] == opencode.NO_CHECKSUM
    bad = tmp_path / "bad.zip"
    bad.write_bytes(zipped({"../evil.exe": b"x", "opencode.exe": b"y"}))
    with pytest.raises(download.DownloadError):
        opencode.unpack(bad, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_no_checksum_no_install():
    release = {"tag_name": "v1", "assets": [{"name": opencode.package_name(), "size": 1}]}

    class Answer(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    with pytest.raises(download.DownloadError, match="checksum"):
        opencode.latest(lambda request, timeout: Answer(json.dumps(release).encode()))
    assert Asset  # the same release asset as Codex's


def test_asking_again_during_the_download_doesnt_hang(tmp_path):
    """A second setup() (another request) while OpenCode downloads: it says "downloading",
    and the download's progress still gets through (it once waited forever on its lock)."""
    import threading

    later = []

    def offline():
        raise OSError("no internet")

    setup = opencode.OpenCodeSetup(tmp_path, latest_release=offline, run_later=later.append,
                                   platform_name="win32")  # fmt: skip
    assert setup.setup()["state"] == "downloading"
    answers = []
    again = threading.Thread(target=lambda: answers.append(setup.setup()), daemon=True)
    again.start()
    again.join(5)
    assert answers and answers[0]["state"] == "downloading"
    assert setup.status()["state"] == "downloading"
    later[0]()  # the download fails: said, not stuck
    assert setup.status()["state"] == "failed"
