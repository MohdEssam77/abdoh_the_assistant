"""OpenRouter's models in Codoh (story 172): which agent runs each, with the user's OpenRouter key.

- `anthropic/...` runs in **Claude Code**, pointed at OpenRouter's Anthropic-compatible API
  (`ANTHROPIC_BASE_URL`, `ANTHROPIC_AUTH_TOKEN`) in that process only: the Claude sign-in isn't
  touched.
- `openai/...` runs in **Codex**, with a `CODEX_HOME` of Abdoh's whose `config.toml` names
  OpenRouter as the provider and reads the key from the environment: the user's own Codex setup
  isn't touched, and the key is in no file.
- everything else (Gemini, Qwen, GLM, DeepSeek, Kimi, ...) runs in **OpenCode** (`opencode acp`,
  the Agent Client Protocol, as Zed drives it), downloaded the first time from its GitHub
  releases, with a config of Abdoh's and the key in its environment only.

A chat can say another agent ("run Qwen in Codex"); a model whose agent isn't there runs in
OpenCode.
"""

import json
import logging
import platform
import shutil
import threading
import urllib.request
import zipfile
from pathlib import Path

from abdoh import download
from abdoh.claude.code import child_env
from abdoh.codoh.agents.antigravity import AntigravityChat
from abdoh.codoh.agents.codex import version_of
from abdoh.codoh.agents.codex_setup import Asset

log = logging.getLogger(__name__)

API = "https://openrouter.ai/api"
RELEASE_API = "https://api.github.com/repos/anomalyco/opencode/releases/latest"
RELEASES = "https://github.com/anomalyco/opencode/releases/download/{tag}"
FOLDER = "agents/opencode"
CODEX_FOLDER = "agents/codex-openrouter"  # Codex's home for OpenRouter (not the user's ~/.codex)
KEY_NAME = "OPENROUTER_API_KEY"
GEMINI_KEY_NAME = "GOOGLE_GENERATIVE_AI_API_KEY"  # OpenCode's Google provider reads it
RUNNERS = ("claude", "codex", "opencode")
NOT_WINDOWS = "Abdoh downloads OpenCode on Windows only: install it yourself (opencode.ai)."
NO_RELEASE = "Couldn't find OpenCode's download (no internet?)."
NO_CHECKSUM = "OpenCode's download has no checksum to check it with, so Abdoh didn't install it."
BROKEN = "OpenCode's download couldn't be unpacked."
NO_KEY = "Add an OpenRouter key in Settings → AI to use OpenRouter's models in Codoh."
CODEX_CONFIG = """# Written by Abdoh for OpenRouter's OpenAI models in Codoh. The key isn't
# here: Codex reads it from the environment Abdoh starts it with.
model_provider = "openrouter"

[model_providers.openrouter]
name = "OpenRouter"
base_url = "https://openrouter.ai/api/v1"
env_key = "OPENROUTER_API_KEY"
wire_api = "responses"
"""


def runner_for(model: str) -> str:
    """The agent for an OpenRouter model, by its maker: claude, codex or opencode."""
    maker = str(model or "").split("/", 1)[0].lower()
    return {"anthropic": "claude", "openai": "codex"}.get(maker, "opencode")


def claude_env(key: str) -> dict:
    """What Claude Code needs to answer with OpenRouter (added to its own environment)."""
    return {"ANTHROPIC_BASE_URL": API, "ANTHROPIC_AUTH_TOKEN": key, "ANTHROPIC_API_KEY": ""}


def codex_env(app_dir: Path, key: str) -> dict:
    """Codex's home for OpenRouter (its config.toml written when it changed), and the key."""
    home = Path(app_dir) / CODEX_FOLDER
    home.mkdir(parents=True, exist_ok=True)
    config = home / "config.toml"
    if not config.is_file() or config.read_text(encoding="utf-8") != CODEX_CONFIG:
        config.write_text(CODEX_CONFIG, encoding="utf-8")
    return {"CODEX_HOME": str(home), KEY_NAME: key}


def opencode_env(app_dir: Path, key: str, name: str = KEY_NAME) -> dict:
    """OpenCode's environment: a config of Abdoh's (no sharing, no updating itself) and the key
    (`name`: the variable OpenCode reads it from)."""
    folder = Path(app_dir) / FOLDER / "config"
    folder.mkdir(parents=True, exist_ok=True)
    config = folder / "opencode.json"
    wanted = {"$schema": "https://opencode.ai/config.json", "share": "disabled",
              "autoupdate": False}  # fmt: skip
    text = json.dumps(wanted, indent=2) + "\n"
    if not config.is_file() or config.read_text(encoding="utf-8") != text:
        config.write_text(text, encoding="utf-8")
    env = {k: v for k, v in child_env().items() if k not in ("OPENAI_API_KEY", "GEMINI_API_KEY")}
    env.update({"OPENCODE_CONFIG": str(config), name: key})
    return env


# ----- OpenCode's chat -----


class OpenCodeChat(AntigravityChat):
    """A Codoh chat run by OpenCode with an OpenRouter model (`opencode acp`)."""

    agent = "opencode"
    who = "OpenCode"
    START_FAILED = "Codoh couldn't start OpenCode."
    DIED = "OpenCode stopped unexpectedly."
    FRESH = "OpenCode couldn't find its earlier session for this chat, so it started a new one."
    REFUSED = "The model wouldn't go on with that."
    NO_MODEL = "OpenCode couldn't switch to {model}, so it goes on with the model it had."
    key_name = KEY_NAME

    def __init__(self, exe, folder, on_event, key: str = "", app_dir: Path | None = None, **kw):
        super().__init__(exe, folder, on_event, **kw)
        self._key = key
        self._app_dir = Path(app_dir) if app_dir else Path(exe).parent.parent

    def env(self) -> dict:
        return opencode_env(self._app_dir, self._key, self.key_name)

    def model_id(self, model: str) -> str:
        return model if model.startswith("openrouter/") else f"openrouter/{model}"

    def problem(self, error: Exception) -> tuple[str, bool]:
        text = str(error).lower()
        if "402" in text or "credit" in text:
            return "Your OpenRouter credit has run out. Add some at openrouter.ai.", False
        if "401" in text or "unauthorized" in text or "invalid api key" in text:
            return "OpenRouter rejected your key. Replace it in Settings → AI.", False
        if getattr(error, "gone", False):
            return self.DIED, False
        return str(error)[:600] or self.DIED, False


class GeminiKeyChat(OpenCodeChat):
    """OpenCode with the user's Gemini API key (Google AI Studio), for Abdoh's work with that
    account (abdoh/claude/work.py): models are `google/<model>`."""

    key_name = GEMINI_KEY_NAME

    def model_id(self, model: str) -> str:
        return model if "/" in model else f"google/{model}"

    def problem(self, error: Exception) -> tuple[str, bool]:
        text = str(error).lower()
        if "429" in text or "quota" in text or "resource_exhausted" in text:
            return "Your Gemini key's limit is used up for now.", True
        if "401" in text or "403" in text or "api key not valid" in text:
            return "Google rejected your Gemini key. Replace it in Settings → AI.", False
        if getattr(error, "gone", False):
            return self.DIED, False
        return str(error)[:600] or self.DIED, False


# ----- getting OpenCode -----


def package_name() -> str:
    arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
    return f"opencode-windows-{arch}.zip"


def installed(app_dir: Path) -> Path | None:
    """The newest OpenCode Abdoh downloaded, or None."""
    found = []
    for exe in (Path(app_dir) / FOLDER).glob("*/opencode.exe"):
        number = version_of(exe.parent.name)
        if number:
            found.append((number, exe))
    return max(found)[1] if found else None


def latest(open_url=urllib.request.urlopen) -> tuple[str, Asset]:
    """The newest release's version and its Windows package. Raises download.DownloadError."""
    headers = {"User-Agent": "Abdoh-opencode-download", "Accept": "application/vnd.github+json"}
    try:
        with open_url(urllib.request.Request(RELEASE_API, headers=headers), timeout=30) as r:
            release = json.loads(r.read().decode("utf-8"))
    except (OSError, ValueError) as e:
        raise download.DownloadError(NO_RELEASE) from e
    tag = str(release.get("tag_name") or "")
    name = package_name()
    asset = next((a for a in release.get("assets") or [] if a.get("name") == name), None)
    if not tag or asset is None:
        raise download.DownloadError(NO_RELEASE)
    digest = str(asset.get("digest") or "")
    if not digest.startswith("sha256:"):
        raise download.DownloadError(NO_CHECKSUM)
    version = ".".join(str(n) for n in version_of(tag) or ()) or tag
    files = ((name, int(asset.get("size") or 0), digest.removeprefix("sha256:")),)
    return version, Asset(folder=f"{FOLDER}/download", repo="anomalyco/opencode", revision=tag,
                          files=files, base=RELEASES.format(tag=tag))  # fmt: skip


def unpack(archive: Path, target: Path) -> Path:
    """OpenCode's zip into `target` (a new folder); its opencode.exe. Raises DownloadError."""
    partial = target.with_name(target.name + ".part")
    shutil.rmtree(partial, ignore_errors=True)
    try:
        with zipfile.ZipFile(archive) as zipped:
            exe_name = next((n for n in zipped.namelist() if Path(n).name == "opencode.exe"), "")
            if not exe_name or any(Path(n).is_absolute() or ".." in Path(n).parts
                                   for n in zipped.namelist()):  # fmt: skip
                raise download.DownloadError(BROKEN)
            partial.mkdir(parents=True)
            (partial / "opencode.exe").write_bytes(zipped.read(exe_name))
    except (zipfile.BadZipFile, OSError, KeyError) as e:
        shutil.rmtree(partial, ignore_errors=True)
        raise download.DownloadError(BROKEN) from e
    shutil.rmtree(target, ignore_errors=True)
    partial.replace(target)
    return target / "opencode.exe"


class OpenCodeSetup:
    """OpenCode for one app folder. `status()`: {state: missing, downloading, ready or failed,
    progress, error, version}."""

    def __init__(self, app_dir: Path, latest_release=latest, fetch=download.fetch,
                 run_later=None, platform_name=None):  # fmt: skip
        import sys

        self.app_dir = Path(app_dir)
        self._latest = latest_release
        self._fetch = fetch
        self._later = run_later or (lambda fn: threading.Thread(target=fn, daemon=True).start())
        self._platform = platform_name or sys.platform
        self._lock = threading.RLock()  # setup() calls status() holding it
        self._job = False
        self._progress = 0.0
        self._error = ""

    def exe(self) -> Path | None:
        return installed(self.app_dir)

    def status(self) -> dict:
        exe = self.exe()
        with self._lock:
            info = {"progress": round(self._progress, 3), "error": self._error,
                    "version": exe.parent.name if exe else ""}  # fmt: skip
            if self._job:
                return {**info, "state": "downloading"}
        if exe is not None:
            return {**info, "state": "ready", "error": ""}
        return {**info, "state": "failed" if info["error"] else "missing"}

    def setup(self) -> dict:
        """Download OpenCode, in the background, unless it's there or coming."""
        with self._lock:
            if self._job or installed(self.app_dir) is not None:
                return self.status()
            if self._platform != "win32" and self._latest is latest:
                self._error = NOT_WINDOWS
                return self.status()
            self._job, self._progress, self._error = True, 0.0, ""

        def run() -> None:
            try:
                version, asset = self._latest()
                where = self.app_dir / asset.folder

                def progress(done: int, total: int) -> None:
                    with self._lock:
                        self._progress = done / total if total else 0.0

                self._fetch(asset, where, progress)
                unpack(where / asset.files[0][0], self.app_dir / FOLDER / version)
                shutil.rmtree(where, ignore_errors=True)
                log.info("Codoh: OpenCode %s downloaded", version)
                with self._lock:
                    self._job = False
            except (download.DownloadError, download.Stopped, OSError) as e:
                log.warning("Codoh: couldn't download OpenCode: %s", e)
                with self._lock:
                    self._job, self._error = False, str(e) or NO_RELEASE

        self._later(run)
        return self.status()


_SETUPS: dict[str, OpenCodeSetup] = {}


def shared(app_dir: Path) -> OpenCodeSetup:
    key = str(Path(app_dir))
    if key not in _SETUPS:
        _SETUPS[key] = OpenCodeSetup(Path(app_dir))
    return _SETUPS[key]
