"""Shared suite directories and multi-tier voice/STT model path resolution.

Both Abdoh and Codoh share one on-disk model cache so users never download Piper, Kokoro,
Parakeet, Whisper, or Canary models twice.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path

MODELS_ENV = "ABDOH_MODELS_DIR"
IPC_ENV = "ABDOH_IPC_DIR"


def suite_data_dir(
    *,
    env: Mapping[str, str] | None = None,
    platform: str | None = None,
) -> Path:
    """Shared per-user directory for Abdoh + Codoh suite state (models cache, IPC discovery)."""
    env_map = os.environ if env is None else env
    plat = sys.platform if platform is None else platform
    if plat == "win32":
        base = env_map.get("LOCALAPPDATA")
        root = Path(base) if base else (Path.home() / "AppData" / "Local")
        return root / "AbdohSuite"
    xdg = env_map.get("XDG_DATA_HOME")
    root = Path(xdg) if xdg else (Path.home() / ".local" / "share")
    return root / "abdoh-suite"


def shared_models_dir(
    *,
    env: Mapping[str, str] | None = None,
    platform: str | None = None,
) -> Path:
    """Shared models folder: ``ABDOH_MODELS_DIR`` if set, else ``suite_data_dir() / 'models'``."""
    env_map = os.environ if env is None else env
    override = (env_map.get(MODELS_ENV) or "").strip()
    if override:
        return Path(override).expanduser()
    return suite_data_dir(env=env, platform=platform) / "models"


def legacy_abdoh_models_dir(
    *,
    env: Mapping[str, str] | None = None,
    platform: str | None = None,
) -> Path:
    """Read-only fallback where earlier Abdoh installs stored downloaded models."""
    env_map = os.environ if env is None else env
    plat = sys.platform if platform is None else platform
    if plat == "win32":
        base = env_map.get("APPDATA")
        root = Path(base) if base else (Path.home() / "AppData" / "Roaming")
        return root / "Abdoh" / "models"
    return Path.home() / ".abdoh" / "models"


def installed_abdoh_models_dir(
    *,
    env: Mapping[str, str] | None = None,
    platform: str | None = None,
) -> Path | None:
    """The models inside an installed Abdoh (up to 0.22 it kept Parakeet v3 there), so Codoh can
    use them too. None where Abdoh has no installer."""
    env_map = os.environ if env is None else env
    plat = sys.platform if platform is None else platform
    base = env_map.get("LOCALAPPDATA")
    if plat != "win32" or not base:
        return None
    return Path(base) / "Programs" / "Abdoh" / "_internal" / "models"


def ipc_dir(
    *,
    env: Mapping[str, str] | None = None,
    platform: str | None = None,
) -> Path:
    """Directory holding localhost IPC discovery files (``abdoh.json``, ``codoh.json``)."""
    env_map = os.environ if env is None else env
    override = (env_map.get(IPC_ENV) or "").strip()
    if override:
        return Path(override).expanduser()
    return suite_data_dir(env=env, platform=platform) / "ipc"


def writable_models_dir(
    app_dir: Path,
    *,
    frozen: bool | None = None,
    env: Mapping[str, str] | None = None,
    shared_dir: Path | None = None,
    platform: str | None = None,
) -> Path:
    """Where new model downloads should be written.

    Priority:
    1. ``ABDOH_MODELS_DIR`` env override when set.
    2. ``app_dir / 'models'`` when running from a source checkout (``pyproject.toml`` present) or
       unfrozen test/dev environment.
    3. Shared suite cache (``%LOCALAPPDATA%\\AbdohSuite\\models``) when running as an installed app.
    """
    env_map = os.environ if env is None else env
    override = (env_map.get(MODELS_ENV) or "").strip()
    if override:
        return Path(override).expanduser()
    app_dir = Path(app_dir)
    is_frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    if is_frozen and not (app_dir / "pyproject.toml").is_file():
        if shared_dir is not None:
            return Path(shared_dir)
        return shared_models_dir(env=env, platform=platform)
    return app_dir / "models"


def is_models_path(rel_path: str | Path) -> bool:
    """Return True if ``rel_path`` is a relative path under ``models/``."""
    p = Path(rel_path)
    return not p.is_absolute() and bool(p.parts) and p.parts[0].lower() == "models"


def _finished(path: Path) -> bool:
    """A model that's there, and not a folder a download only started to fill."""
    if not path.is_dir():
        return path.exists()
    names = [p.name for p in path.iterdir() if not p.name.startswith(".")]
    return bool(names) and not any(n.endswith(".part") for n in names)


def _join_sub(base: Path, sub: Path | None) -> Path:
    return base if sub is None else base / sub


def resolve_model(
    rel_path: str | Path,
    app_dir: Path,
    bundle_dir: Path,
    extra_dirs: tuple[Path, ...] = (),
    *,
    env: Mapping[str, str] | None = None,
    shared_dir: Path | None = None,
    legacy_dir: Path | None = None,
    frozen: bool | None = None,
    platform: str | None = None,
) -> Path:
    """Resolve a model path across env override, app dir, shared cache, legacy dir, and bundle.

    Lookup order for relative ``models/<sub...>`` paths:
    1. Absolute path (returned as-is)
    2. ``ABDOH_MODELS_DIR / <sub>`` (when env var is set)
    3. ``app_dir / rel_path``
    4. ``shared_models_dir() / <sub>``
    5. ``legacy_abdoh_models_dir() / <sub>``
    6. Each directory in ``extra_dirs`` (checked as ``d / <sub>`` then ``d / rel_path``)
    7. ``bundle_dir / rel_path``
    A finished model wins over a folder with a half-finished download, wherever they are.
    If none exists yet, returns the preferred writable target path under
    ``writable_models_dir(app_dir)`` so downloads land in the right cache.
    """
    p = Path(rel_path).expanduser()
    if p.is_absolute():
        return p

    env_map = os.environ if env is None else env
    app_dir = Path(app_dir)
    bundle_dir = Path(bundle_dir)

    if is_models_path(p):
        sub = Path(*p.parts[1:]) if len(p.parts) > 1 else None
        candidates: list[Path] = []

        override = (env_map.get(MODELS_ENV) or "").strip()
        if override:
            candidates.append(_join_sub(Path(override).expanduser(), sub))

        candidates.append(app_dir / p)

        suite_models = (
            Path(shared_dir)
            if shared_dir is not None
            else (suite_data_dir(env=env, platform=platform) / "models")
        )
        candidates.append(_join_sub(suite_models, sub))

        legacy_models = (
            Path(legacy_dir)
            if legacy_dir is not None
            else legacy_abdoh_models_dir(env=env, platform=platform)
        )
        candidates.append(_join_sub(legacy_models, sub))

        for extra in extra_dirs:
            extra_p = Path(extra)
            candidates.append(_join_sub(extra_p, sub))
            candidates.append(extra_p / p)

        candidates.append(bundle_dir / p)

        found = [c for c in candidates if c.exists()]
        if found:
            return next((c for c in found if _finished(c)), found[0])

        target_root = writable_models_dir(
            app_dir,
            frozen=frozen,
            env=env,
            shared_dir=shared_dir,
            platform=platform,
        )
        return _join_sub(target_root, sub)

    candidates = [app_dir / p, *(Path(d) / p for d in extra_dirs), bundle_dir / p]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return app_dir / p
