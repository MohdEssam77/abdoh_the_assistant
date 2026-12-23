"""What the programs Abdoh and Codoh start take over from them (abdoh_core/proc.py)."""

import os

import pytest

from abdoh_core import proc


class Windows:
    def __init__(self):
        self.set = []

    def SetDllDirectoryW(self, folder):
        self.set.append(folder)


@pytest.fixture
def installed(tmp_path, monkeypatch):
    """An installed app: started by PyInstaller, its folder on the PATH and in its variables."""
    home = tmp_path / "Programs" / "Codoh" / "_internal"
    (home / "pywin32_system32").mkdir(parents=True)
    added = []
    monkeypatch.setattr(proc.sys, "platform", "win32")
    monkeypatch.setattr(proc.os, "add_dll_directory", added.append, raising=False)
    env = {
        "PATH": os.pathsep.join(
            [str(home / "pywin32_system32"), str(tmp_path / "git"), str(home).upper() + os.sep]
            + [str(home) + "-tools", "", str(tmp_path / "python")]
        ),
        "_PYI_ARCHIVE_FILE": str(home.parent / "Codoh.exe"),
        "_PYI_PARENT_PROCESS_LEVEL": "1",
        "HOME": "me",
    }
    return home, env, added


def test_the_programs_it_starts_dont_run_with_the_apps_own_libraries(installed, tmp_path):
    home, env, added = installed
    windows = Windows()
    proc.keep_libraries_private(str(home), env, windows)
    assert windows.set == [None]  # Windows' normal places again, also for what it starts
    assert added == [str(home)]  # the app itself still finds its libraries
    assert env == {
        "HOME": "me",
        "PATH": os.pathsep.join(
            [str(tmp_path / "git"), str(home) + "-tools", "", str(tmp_path / "python")]
        ),
    }


def test_from_source_nothing_is_changed(installed):
    _home, env, added = installed
    windows, before = Windows(), dict(env)
    proc.keep_libraries_private("", env, windows)
    assert env == before and windows.set == [] and added == []


@pytest.mark.parametrize("app", ["abdoh", "codoh"])
def test_both_apps_do_it_before_anything_else(app, monkeypatch, capsys):
    import importlib

    done = []
    monkeypatch.setattr(proc, "keep_libraries_private", lambda: done.append(app))
    with pytest.raises(SystemExit):
        importlib.import_module(f"{app}.cli").main(["--version"])
    assert done == [app]
