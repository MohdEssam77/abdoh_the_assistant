"""Build Codoh as a standalone Windows app: dist/Codoh/Codoh.exe (one folder, no console window).

Needs PyInstaller:  pip install -e .[build]
Bundles Codoh's desktop/phone web UIs and the shared abdoh_core web assets. Deliberately leaves
out Abdoh-only dependencies (playwright, openwakeword, google_client.json) and heavy
bundled models: the installer puts the Parakeet speech model in the models folder shared with Abdoh
(installer/codoh.iss), and the others download on demand.
Usage: python scripts/build_codoh_app.py
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Packages with data files or native libraries PyInstaller doesn't find on its own.
COLLECT = [
    "pystray",
    "webview",
    "piper_tts",
    "onnxruntime",
    "onnx_asr",
    "faster_whisper",
    "ctranslate2",
    "_sounddevice_data",
    "livekit",  # the echo canceller, so talking over a call stops it (livekit_ffi.dll)
]
HIDDEN = ["pyttsx3.drivers", "pyttsx3.drivers.sapi5", "comtypes.stream", "lameenc"]
EXCLUDES = ["abdoh"]


def pyinstaller_args(icon: Path) -> list[str]:
    """Return the PyInstaller CLI arguments for building ``dist/Codoh/Codoh.exe``."""
    sep = ";" if sys.platform == "win32" else ":"
    build = ROOT / "build"
    data = [
        (ROOT / "src" / "codoh" / "ui" / "web", "codoh/ui/web"),
        (ROOT / "src" / "codoh" / "phone" / "web", "codoh/phone/web"),
        (ROOT / "src" / "abdoh_core" / "web", "abdoh_core/web"),
    ]
    args = [
        str(ROOT / "scripts" / "codoh_app.py"),
        "--name=Codoh",
        "--windowed",
        "--onedir",
        "--noconfirm",
        f"--icon={icon}",
        f"--paths={ROOT / 'src'}",
        f"--distpath={ROOT / 'dist'}",
        f"--workpath={build / 'codoh'}",
        f"--specpath={build}",
    ]
    args += [f"--collect-all={pkg}" for pkg in COLLECT]
    args += [f"--hidden-import={mod}" for mod in HIDDEN]
    args += [f"--exclude-module={mod}" for mod in EXCLUDES]
    args += [f"--add-data={src}{sep}{dest}" for src, dest in data]
    return args


def main() -> int:
    import PyInstaller.__main__

    sys.path.insert(0, str(ROOT / "src"))
    from codoh.logo import save_icon

    build = ROOT / "build"
    icon = save_icon(build / "codoh.ico")
    PyInstaller.__main__.run(pyinstaller_args(icon))
    print(f"Built {ROOT / 'dist' / 'Codoh' / 'Codoh.exe'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
