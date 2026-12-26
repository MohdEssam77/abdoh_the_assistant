"""Unit tests verifying installer isolation, PyInstaller split configs, and release CI."""

from __future__ import annotations

import ast
import importlib.util
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def _load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _iss_field(text: str, key: str) -> str:
    match = re.search(rf"(?m)^{re.escape(key)}\s*=\s*(.+?)\s*$", text)
    assert match is not None, f"Missing {key} in .iss file"
    return match.group(1)


def _hkcu_run_value_names(text: str) -> list[str]:
    names: list[str] = []
    for line in text.splitlines():
        if "CurrentVersion\\Run" in line and "ValueType: string" in line:
            m = re.search(r'ValueName:\s*"([^"]+)"', line)
            if m:
                names.append(m.group(1))
    return names


def _taskkill_targets(text: str) -> set[str]:
    return set(re.findall(r"/IM\s+([A-Za-z0-9_.-]+\.exe)", text, flags=re.IGNORECASE))


# ----- 1. Inno Setup installer isolation -----


def test_abdoh_and_codoh_installers_are_completely_isolated():
    abdoh_iss = (ROOT / "installer" / "abdoh.iss").read_text(encoding="utf-8")
    codoh_iss = (ROOT / "installer" / "codoh.iss").read_text(encoding="utf-8")

    assert _iss_field(abdoh_iss, "AppId") != _iss_field(codoh_iss, "AppId")
    assert _iss_field(abdoh_iss, "DefaultDirName") != _iss_field(codoh_iss, "DefaultDirName")
    assert _iss_field(abdoh_iss, "OutputBaseFilename") == "Abdoh-Setup"
    assert _iss_field(codoh_iss, "OutputBaseFilename") == "Codoh-Setup"

    abdoh_runs = _hkcu_run_value_names(abdoh_iss)
    codoh_runs = _hkcu_run_value_names(codoh_iss)
    assert abdoh_runs == ["Abdoh"]
    assert codoh_runs == ["Codoh"]
    assert set(abdoh_runs).isdisjoint(codoh_runs)

    abdoh_kills = _taskkill_targets(abdoh_iss)
    codoh_kills = _taskkill_targets(codoh_iss)
    assert "Abdoh.exe" in abdoh_kills
    assert "Codoh.exe" not in abdoh_kills
    assert codoh_kills == {"Codoh.exe"}

    # Uninstallers only remove {app}, preserving user data and shared models cache.
    uninstall_section = codoh_iss.split("[UninstallDelete]", 1)[1].split("[Code]", 1)[0]
    assert 'Name: "{app}"' in uninstall_section
    assert "AbdohSuite" not in uninstall_section
    assert "APPDATA" not in uninstall_section.upper()


def test_both_installers_download_parakeet_once_into_the_shared_folder():
    """Neither installer carries the model (one copy for both apps): setup downloads it only when
    it isn't in the shared folder yet, checking every file."""
    from abdoh_core.audio import gpu_model
    from abdoh_core.audio.models import PARAKEET_V3_FILES

    code = (ROOT / "installer" / "parakeet.iss").read_text(encoding="utf-8")
    assert f"{gpu_model.REPO}/resolve/{gpu_model.REVISION}/" in code
    assert r"{localappdata}\AbdohSuite\models\parakeet-tdt-0.6b-v3" in code
    for name, size, sha in PARAKEET_V3_FILES:
        assert f"'{name}', {size}" in code, name
        assert sha == "" or sha in code, name
    for app in ("abdoh", "codoh"):
        iss = (ROOT / "installer" / f"{app}.iss").read_text(encoding="utf-8")
        assert '#include "parakeet.iss"' in iss.split("[Code]", 1)[1]
        assert "models" not in iss.split("[Files]", 1)[1].split("[Icons]", 1)[0]
    assert not any("parakeet" in m for m in _load_script("build_app").BUNDLED_MODELS)


# ----- 2. PyInstaller build split configs -----


def test_abdoh_build_bundles_core_web_and_excludes_codoh():
    build_abdoh = _load_script("build_app")
    args = build_abdoh.pyinstaller_args(ROOT / "build" / "abdoh.ico")

    assert "--exclude-module=codoh" in args
    assert any(
        a.startswith("--add-data=") and "abdoh_core" in a and a.endswith("abdoh_core/web")
        for a in args
    )
    assert not any("codoh/ui/web" in a or "codoh/phone/web" in a for a in args)


def test_codoh_build_bundles_codoh_and_core_web_and_excludes_abdoh():
    build_codoh = _load_script("build_codoh_app")
    args = build_codoh.pyinstaller_args(ROOT / "build" / "codoh.ico")

    assert "--name=Codoh" in args
    assert "--windowed" in args
    assert "--onedir" in args
    assert "--exclude-module=abdoh" in args

    add_data = [a for a in args if a.startswith("--add-data=")]
    assert any(a.endswith("codoh/ui/web") for a in add_data)
    assert any(a.endswith("codoh/phone/web") for a in add_data)
    assert any(a.endswith("abdoh_core/web") for a in add_data)
    assert not any("google_client.json" in a or "models/" in a for a in add_data)

    collected = {a.split("=", 1)[1] for a in args if a.startswith("--collect-all=")}
    assert {
        "pystray",
        "webview",
        "piper_tts",
        "onnxruntime",
        "onnx_asr",
        "faster_whisper",
        "ctranslate2",
        "_sounddevice_data",
    } <= collected
    assert collected.isdisjoint({"playwright", "openwakeword"})
    assert "livekit" in collected  # a call hears you over Codoh's voice, as Abdoh does

    hidden = {a.split("=", 1)[1] for a in args if a.startswith("--hidden-import=")}
    assert {"pyttsx3.drivers", "pyttsx3.drivers.sapi5", "comtypes.stream", "lameenc"} <= hidden


# ----- 3. Codoh installer script & separate auto-update assets -----


def test_codoh_installer_script_checks_version_and_iscc(tmp_path: Path):
    from codoh import __version__

    script = _load_script("build_codoh_installer")
    assert script.app_version() == __version__
    script.check_tag(__version__, f"v{__version__}")
    script.check_tag(__version__, "main")
    with pytest.raises(SystemExit, match="doesn't match"):
        script.check_tag(__version__, "v999.0.0")

    iscc = tmp_path / "ISCC.exe"
    iscc.write_text("", encoding="utf-8")
    assert script.find_iscc({"ISCC": str(iscc)}, which=lambda _name: None) == iscc


def test_abdoh_and_codoh_updaters_target_separate_assets(tmp_path: Path):
    from abdoh import updates as abdoh_updates
    from codoh.config import CodohConfig
    from codoh.engine.manager import CodohManager
    from codoh.ui.api import CODOH_UPDATE_ASSET, CodohApi
    from codoh.voice_service import CodohVoiceService

    assert abdoh_updates.ASSET == "Abdoh-Setup.exe"
    assert abdoh_updates.Updater(folder=tmp_path).asset_prefix == "Abdoh-Setup"

    assert CODOH_UPDATE_ASSET == "Codoh-Setup.exe"
    cfg = CodohConfig(app_dir=tmp_path)
    api = CodohApi(cfg, CodohManager(cfg), CodohVoiceService(cfg))
    assert api._update_job().asset_prefix == "Codoh-Setup"


# ----- 4. GitHub Release workflow -----


def test_release_workflow_builds_checks_and_publishes_both_installers():
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "release.yml").read_text("utf-8"))
    steps = workflow["jobs"]["windows"]["steps"]
    runs = "\n".join(str(s.get("run", "")) for s in steps)

    assert "build_installer.py" in runs
    assert "build_codoh_installer.py" in runs
    assert "Codoh.exe" in runs and "--version" in runs
    assert r"piper_tts\espeak-ng-data\phontab" in runs
    assert r"codoh\ui\web\index.html" in runs
    assert r"abdoh_core\web\markdown.js" in runs

    uploads = [
        s.get("with", {}).get("path")
        for s in steps
        if "actions/upload-artifact" in str(s.get("uses", ""))
    ]
    assert "dist/Abdoh-Setup.exe" in uploads
    assert "dist/Codoh-Setup.exe" in uploads

    publish = next(s for s in steps if "action-gh-release" in str(s.get("uses", "")))
    files = publish["with"]["files"].split()
    assert "dist/Abdoh-Setup.exe" in files
    assert "dist/Codoh-Setup.exe" in files


# ----- the installed apps have every module -----


def _modules() -> dict[str, Path]:
    found = {}
    for path in (ROOT / "src").rglob("*.py"):
        parts = path.relative_to(ROOT / "src").with_suffix("").parts
        found[".".join(parts[:-1] if parts[-1] == "__init__" else parts)] = path
    return found


def _reached(script: str, modules: dict[str, Path]) -> set[str]:
    """What PyInstaller finds from a start script: the imports written out in the code, also
    those inside functions. One made from a string (import_module(f"...")) isn't among them."""
    seen: set[str] = set()
    todo = [("", ROOT / "scripts" / script)]
    while todo:
        name, path = todo.pop()
        package = name if path.name == "__init__.py" else name.rpartition(".")[0]
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level:
                    above = package.split(".")[: len(package.split(".")) - node.level + 1]
                    base = ".".join([*above, *([base] if base else [])])
                names = [base, *(f"{base}.{a.name}" for a in node.names)]
            else:
                continue
            for wanted in names:
                parts = wanted.split(".")
                for n in range(1, len(parts) + 1):  # the packages above it are loaded too
                    module = ".".join(parts[:n])
                    if module in modules and module not in seen:
                        seen.add(module)
                        todo.append((module, modules[module]))
    return seen


@pytest.mark.parametrize("app", ["abdoh", "codoh"])
def test_the_installed_app_has_every_module(app):
    """v0.25.0 came without whatsapp_web and telegram_web: they were imported by a name made
    from a string, so Link only said "Something went wrong"."""
    modules = _modules()
    reached = _reached(f"{app}_app.py", modules)
    own = {
        name
        for name, path in modules.items()
        if name.split(".")[0] == app
        and not name.endswith("__main__")
        and "Compatibility shim" not in path.read_text(encoding="utf-8")  # moved: only tests use it
    }
    assert len(reached) > 50
    assert own - reached == set()
