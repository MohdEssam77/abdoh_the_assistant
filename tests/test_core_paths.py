"""Unit tests for abdoh_core.paths: shared suite dirs and multi-tier model resolution."""

from __future__ import annotations

from pathlib import Path

from abdoh_core.paths import (
    ipc_dir,
    legacy_abdoh_models_dir,
    resolve_model,
    shared_models_dir,
    suite_data_dir,
    writable_models_dir,
)


def _touch(path: Path, data: bytes = b"ok") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_suite_dirs_windows_and_unix(tmp_path):
    win_env = {
        "LOCALAPPDATA": str(tmp_path / "Local"),
        "APPDATA": str(tmp_path / "Roaming"),
    }
    assert suite_data_dir(env=win_env, platform="win32") == tmp_path / "Local" / "AbdohSuite"
    assert (
        shared_models_dir(env=win_env, platform="win32")
        == tmp_path / "Local" / "AbdohSuite" / "models"
    )
    assert (
        legacy_abdoh_models_dir(env=win_env, platform="win32")
        == tmp_path / "Roaming" / "Abdoh" / "models"
    )
    assert ipc_dir(env=win_env, platform="win32") == tmp_path / "Local" / "AbdohSuite" / "ipc"

    unix_env = {"XDG_DATA_HOME": str(tmp_path / "xdg")}
    assert suite_data_dir(env=unix_env, platform="linux") == tmp_path / "xdg" / "abdoh-suite"
    assert (
        shared_models_dir(env=unix_env, platform="linux")
        == tmp_path / "xdg" / "abdoh-suite" / "models"
    )

    override_env = {
        "ABDOH_MODELS_DIR": str(tmp_path / "custom-models"),
        "ABDOH_IPC_DIR": str(tmp_path / "custom-ipc"),
    }
    assert shared_models_dir(env=override_env, platform="win32") == tmp_path / "custom-models"
    assert ipc_dir(env=override_env, platform="win32") == tmp_path / "custom-ipc"


def test_writable_models_dir_dev_vs_frozen_and_env_override(tmp_path):
    dev_dir = tmp_path / "repo"
    _touch(dev_dir / "pyproject.toml", b"[project]\nname='abdoh'\n")
    installed_dir = tmp_path / "AppData" / "Codoh"
    installed_dir.mkdir(parents=True)
    suite_models = tmp_path / "Local" / "AbdohSuite" / "models"

    # Dev source checkout writes inside checkout/models
    assert (
        writable_models_dir(dev_dir, frozen=False, env={}, shared_dir=suite_models)
        == dev_dir / "models"
    )
    # Frozen installed app writes into the shared suite cache
    assert (
        writable_models_dir(installed_dir, frozen=True, env={}, shared_dir=suite_models)
        == suite_models
    )
    # Env override wins in both modes
    env = {"ABDOH_MODELS_DIR": str(tmp_path / "override")}
    assert (
        writable_models_dir(dev_dir, frozen=False, env=env, shared_dir=suite_models)
        == tmp_path / "override"
    )
    assert (
        writable_models_dir(installed_dir, frozen=True, env=env, shared_dir=suite_models)
        == tmp_path / "override"
    )


def test_resolve_model_priority_order(tmp_path):
    env_dir = tmp_path / "env_models"
    app_dir = tmp_path / "app"
    shared_dir = tmp_path / "shared_models"
    legacy_dir = tmp_path / "legacy_abdoh_models"
    extra_dir = tmp_path / "extra_models"
    bundle_dir = tmp_path / "bundle"
    rel = "models/piper/en_US-lessac-medium.onnx"
    sub = Path("piper/en_US-lessac-medium.onnx")

    # 6. Only bundled exists
    bundled_file = _touch(bundle_dir / rel, b"bundle")
    got = resolve_model(
        rel,
        app_dir,
        bundle_dir,
        extra_dirs=(extra_dir,),
        env={},
        shared_dir=shared_dir,
        legacy_dir=legacy_dir,
        frozen=True,
    )
    assert got == bundled_file

    # 5. extra_dirs beats bundle
    extra_file = _touch(extra_dir / sub, b"extra")
    got = resolve_model(
        rel,
        app_dir,
        bundle_dir,
        extra_dirs=(extra_dir,),
        env={},
        shared_dir=shared_dir,
        legacy_dir=legacy_dir,
        frozen=True,
    )
    assert got == extra_file

    # 4. legacy Abdoh models beats extra_dirs & bundle
    legacy_file = _touch(legacy_dir / sub, b"legacy")
    got = resolve_model(
        rel,
        app_dir,
        bundle_dir,
        extra_dirs=(extra_dir,),
        env={},
        shared_dir=shared_dir,
        legacy_dir=legacy_dir,
        frozen=True,
    )
    assert got == legacy_file

    # 3. shared suite cache beats legacy
    shared_file = _touch(shared_dir / sub, b"shared")
    got = resolve_model(
        rel,
        app_dir,
        bundle_dir,
        extra_dirs=(extra_dir,),
        env={},
        shared_dir=shared_dir,
        legacy_dir=legacy_dir,
        frozen=True,
    )
    assert got == shared_file

    # 2. app_dir beats shared suite cache
    app_file = _touch(app_dir / rel, b"app")
    got = resolve_model(
        rel,
        app_dir,
        bundle_dir,
        extra_dirs=(extra_dir,),
        env={},
        shared_dir=shared_dir,
        legacy_dir=legacy_dir,
        frozen=True,
    )
    assert got == app_file

    # 1. ABDOH_MODELS_DIR env override beats everything
    env_file = _touch(env_dir / sub, b"env")
    got = resolve_model(
        rel,
        app_dir,
        bundle_dir,
        extra_dirs=(extra_dir,),
        env={"ABDOH_MODELS_DIR": str(env_dir)},
        shared_dir=shared_dir,
        legacy_dir=legacy_dir,
        frozen=True,
    )
    assert got == env_file

    # Absolute path is returned as-is
    abs_path = tmp_path / "absolute" / "voice.onnx"
    assert resolve_model(str(abs_path), app_dir, bundle_dir, env={}) == abs_path


def test_cross_app_reuse_without_redownload(tmp_path):
    """A model downloaded by frozen Abdoh into shared_models_dir is immediately reused by Codoh."""
    abdoh_dir = tmp_path / "AppData" / "Abdoh"
    codoh_dir = tmp_path / "AppData" / "Codoh"
    shared_dir = tmp_path / "Local" / "AbdohSuite" / "models"
    legacy_dir = tmp_path / "empty_legacy"
    bundle_dir = tmp_path / "empty_bundle"
    rel = "models/piper/en_US-lessac-medium.onnx"

    # Abdoh resolves missing model -> writable shared suite target
    target = resolve_model(
        rel,
        abdoh_dir,
        bundle_dir,
        env={},
        shared_dir=shared_dir,
        legacy_dir=legacy_dir,
        frozen=True,
    )
    assert target == shared_dir / "piper" / "en_US-lessac-medium.onnx"

    # Simulate Abdoh downloading the model into that target
    _touch(target, b"onnx-weights")

    # Codoh resolves the same relative path -> finds the exact same file in shared_dir
    codoh_found = resolve_model(
        rel,
        codoh_dir,
        bundle_dir,
        env={},
        shared_dir=shared_dir,
        legacy_dir=legacy_dir,
        frozen=True,
    )
    assert codoh_found == target
    assert codoh_found.exists()


def test_a_half_finished_download_never_hides_a_finished_model(tmp_path: Path):
    app, shared, bundle = tmp_path / "app", tmp_path / "shared", tmp_path / "bundle"
    rel = "models/parakeet"
    (bundle / rel).mkdir(parents=True)
    (bundle / rel / "model.onnx").write_bytes(b"x")
    half = shared / "parakeet"
    half.mkdir(parents=True)
    (half / ".abdoh-download").write_text("x", encoding="utf-8")

    def find():
        return resolve_model(
            rel, app, bundle, env={}, shared_dir=shared, legacy_dir=tmp_path / "none"
        )

    assert find() == bundle / rel
    (half / "model.onnx.part").write_bytes(b"x")
    assert find() == bundle / rel
    (half / "model.onnx.part").rename(half / "model.onnx")
    assert find() == half
