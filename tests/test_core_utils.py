"""Unit tests for parameterized abdoh_core utilities: InstanceLock, Autostart, Updater, WebView."""

from __future__ import annotations

import hashlib
import socket
import threading
from pathlib import Path

import pytest

from abdoh_core import autostart, files, updates, webview_util
from abdoh_core.instance import InstanceLock, ask_running_instance_to_show


def test_instance_locks_for_abdoh_and_codoh_coexist(tmp_path):
    abdoh_lock = InstanceLock(tmp_path, name="abdoh")
    codoh_lock = InstanceLock(tmp_path, name="codoh")

    assert abdoh_lock.acquire()
    assert codoh_lock.acquire()

    abdoh_shown = threading.Event()
    codoh_shown = threading.Event()
    abdoh_lock.serve(on_show=abdoh_shown.set)
    codoh_lock.serve(on_show=codoh_shown.set)

    try:
        # Duplicate of each is blocked independently
        assert not InstanceLock(tmp_path, name="abdoh").acquire()
        assert not InstanceLock(tmp_path, name="codoh").acquire()

        # Signaling Codoh wakes only Codoh, not Abdoh
        assert ask_running_instance_to_show(tmp_path, name="codoh")
        assert codoh_shown.wait(2)
        assert not abdoh_shown.is_set()

        # Signaling Abdoh wakes Abdoh
        assert ask_running_instance_to_show(tmp_path, name="abdoh")
        assert abdoh_shown.wait(2)
    finally:
        abdoh_lock.release()
        codoh_lock.release()

    # Releasing allows re-acquiring
    again = InstanceLock(tmp_path, name="codoh")
    assert again.acquire()
    again.release()


def test_a_broken_connection_doesnt_end_the_listening(tmp_path):
    """After one, opening Abdoh or Codoh a second time no longer brought its window up."""
    lock = InstanceLock(tmp_path)
    assert lock.acquire()
    shown = threading.Event()
    calls = []

    def show():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("the window wasn't there yet")
        shown.set()

    real = socket.socket.accept
    broken = [ConnectionResetError("it hung up before it was answered")]

    def accept(self):
        if broken:
            raise broken.pop()
        return real(self)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(socket.socket, "accept", accept)
        lock.serve(on_show=show)
        try:
            assert ask_running_instance_to_show(tmp_path)
            assert ask_running_instance_to_show(tmp_path)
            assert shown.wait(3)
        finally:
            lock.release()
    assert len(calls) == 2


def test_a_file_someone_is_reading_is_written_a_moment_later(tmp_path, monkeypatch):
    """An antivirus or a backup looking at the file made saving a chat or the settings fail."""
    path = tmp_path / "chat.json"
    path.write_text("old", encoding="utf-8")
    monkeypatch.setattr(files, "SWAP_WAITS", (0, 0, 0))
    real, busy = files.os.replace, [PermissionError(13, "in use"), PermissionError(13, "in use")]

    def replace(source, target):
        if busy:
            raise busy.pop()
        real(source, target)

    monkeypatch.setattr(files.os, "replace", replace)
    files.write_atomic(path, "new")
    assert path.read_text(encoding="utf-8") == "new"


def test_a_file_that_stays_locked_says_so_and_leaves_nothing_behind(tmp_path, monkeypatch):
    path = tmp_path / "chat.json"
    path.write_text("old", encoding="utf-8")
    monkeypatch.setattr(files, "SWAP_WAITS", (0, 0))

    def replace(source, target):
        raise PermissionError(13, "in use")

    monkeypatch.setattr(files.os, "replace", replace)
    with pytest.raises(PermissionError):
        files.write_atomic(path, "new")
    assert path.read_text(encoding="utf-8") == "old"
    assert [p.name for p in tmp_path.iterdir()] == ["chat.json"]


def test_parameterized_autostart_for_codoh(tmp_path):
    cfg = autostart.AutostartConfig(
        task_name="Codoh",
        plist_label="com.abdoh.codoh",
        module="codoh",
        display_name="Codoh",
        state_dir=tmp_path / ".codoh",
        app_dir=tmp_path / "codoh_app",
        description="Codoh coding workbench",
    )

    cmd = autostart.launch_command(cfg, show=False)
    assert cmd[1:] == ["-m", "codoh", "run", "--minimized"]
    show_cmd = autostart.launch_command(cfg, show=True)
    assert show_cmd[1:] == ["-m", "codoh", "run", "--show"]
    assert autostart.windows_command(cfg).endswith("-m codoh run --minimized")

    plist = autostart.plist_text(cfg, "/usr/bin/python3")
    assert "<string>com.abdoh.codoh</string>" in plist
    assert "<string>codoh</string>" in plist
    assert str(tmp_path / "codoh_app") in plist

    unit = autostart.unit_text(cfg, "/usr/bin/python3")
    assert "Description=Codoh coding workbench" in unit
    assert "ExecStart=/usr/bin/python3 -m codoh run --minimized" in unit


def test_updates_latest_release_and_updater_for_codoh(tmp_path):
    codoh_url = "https://github.com/x/y/releases/download/v0.22.0/Codoh-Setup.exe"
    abdoh_url = "https://github.com/x/y/releases/download/v0.22.0/Abdoh-Setup.exe"
    payload = b"MZ-codoh-installer"
    sha = hashlib.sha256(payload).hexdigest()

    release_data = {
        "tag_name": "v0.22.0",
        "html_url": "https://github.com/x/y/releases/tag/v0.22.0",
        "assets": [
            {
                "name": "Abdoh-Setup.exe",
                "browser_download_url": abdoh_url,
                "size": 100,
                "digest": f"sha256:{'a' * 64}",
            },
            {
                "name": "Codoh-Setup.exe",
                "browser_download_url": codoh_url,
                "size": len(payload),
                "digest": f"sha256:{sha}",
            },
        ],
    }

    found = updates.latest_release(lambda url: release_data, asset="Codoh-Setup.exe")
    assert found == {
        "version": "0.22.0",
        "url": "https://github.com/x/y/releases/tag/v0.22.0",
        "download": codoh_url,
        "size": len(payload),
        "sha256": sha,
    }

    # Check state file isolation and check_for_update with asset="Codoh-Setup.exe"
    state_path = tmp_path / "codoh-update.json"
    newer = updates.check_for_update(
        "0.21.0",
        fetch=lambda url: release_data,
        state_path=state_path,
        asset="Codoh-Setup.exe",
    )
    assert newer is not None and newer["download"] == codoh_url

    # Verify helper_env picks Codoh.exe
    env = updates.helper_env(
        tmp_path / "Codoh-Setup-0.22.0.exe",
        tmp_path,
        exe_name="Codoh.exe",
        display_name="Codoh",
    )
    assert env["ABDOH_UPDATE_EXE"].endswith(str(Path("Programs") / "Codoh" / "Codoh.exe"))

    # Verify Updater uses Codoh asset naming and source message
    source_res = updates.Updater(
        folder=tmp_path, frozen=False, display_name="Codoh", exe_name="Codoh.exe"
    ).install(found)
    assert "Codoh" in source_res["error"]

    targets = []
    ready = []

    def fake_fetch(url, target, size=0, sha256="", on_progress=lambda p: None):
        targets.append(target)
        on_progress(100)
        return target

    updater = updates.Updater(
        on_ready=lambda: ready.append(True),
        folder=tmp_path,
        frozen=True,
        fetch=fake_fetch,
        start=lambda script: None,
        display_name="Codoh",
        exe_name="Codoh.exe",
    )
    updater.install(found)
    updater._thread.join(5)
    assert targets == [tmp_path / "Codoh-Setup-0.22.0.exe"]
    assert ready == [True]


def test_page_stamp_hashes_multiple_web_dirs(tmp_path):
    app_web = tmp_path / "app_web"
    shared_web = tmp_path / "shared_web"
    app_web.mkdir()
    shared_web.mkdir()
    (app_web / "index.html").write_text("<h1>Hi</h1>", encoding="utf-8")
    (shared_web / "markdown.js").write_text("v1", encoding="utf-8")

    stamp1 = webview_util.page_stamp("0.22.0", app_web, shared_web)
    (shared_web / "markdown.js").write_text("v2", encoding="utf-8")
    stamp2 = webview_util.page_stamp("0.22.0", app_web, shared_web)
    assert stamp1 != stamp2
