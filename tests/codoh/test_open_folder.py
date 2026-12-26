""" "Open in Codoh" from Explorer or a terminal (ABDOH_EPIC_27.md, story 370)."""

import re
from pathlib import Path

import pytest

from codoh import cli, explorer_menu
from codoh.config import CodohConfig
from tests.codoh._helpers import codoh_world  # noqa: F401
from tests.codoh.test_trash import talked

ROOT = Path(__file__).resolve().parents[2]


class Registry:
    """What explorer_menu needs of winreg, in a dict."""

    HKEY_CURRENT_USER, REG_SZ = "HKCU", 1

    def __init__(self):
        self.keys: dict[str, dict] = {}

    class _Key:
        def __init__(self, path):
            self.path = path

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

    def OpenKey(self, root, path):  # noqa: N802
        if path not in self.keys:
            raise FileNotFoundError(path)
        return self._Key(path)

    def CreateKey(self, root, path):  # noqa: N802
        self.keys.setdefault(path, {})
        return self._Key(path)

    def SetValueEx(self, key, name, _, kind, value):  # noqa: N802
        self.keys[key.path][name] = value

    def DeleteKey(self, root, path):  # noqa: N802
        if path not in self.keys:
            raise FileNotFoundError(path)
        assert not any(k.startswith(path + "\\") for k in self.keys)  # as Windows has it
        del self.keys[path]


def test_the_switch_writes_the_menu_and_takes_it_out():
    reg = Registry()
    assert explorer_menu.is_on(reg) is False
    explorer_menu.switch(True, reg)
    assert explorer_menu.is_on(reg) is True and len(reg.keys) == 4
    on_a_folder = reg.keys[r"Software\Classes\Directory\shell\Codoh"]
    assert on_a_folder[""] == "Open in Codoh"
    run = reg.keys[r"Software\Classes\Directory\Background\shell\Codoh\command"][""]
    assert run.endswith('open "%V"')
    explorer_menu.switch(False, reg)
    explorer_menu.switch(False, reg)  # it's gone already
    assert reg.keys == {} and explorer_menu.is_on(reg) is False


def test_the_installer_has_the_same_entries(monkeypatch):
    monkeypatch.setattr(explorer_menu.sys, "frozen", True, raising=False)
    monkeypatch.setattr(explorer_menu.sys, "executable", r"{app}\Codoh.exe")
    reg, theirs = Registry(), {}
    explorer_menu.switch(True, reg)
    lines = (ROOT / "installer" / "codoh.iss").read_text(encoding="utf-8").splitlines()
    for line in lines:
        said = dict(re.findall(r'(\w+): ("(?:[^"]|"")*"|[^;]+)', line))
        if "Directory" not in said.get("Subkey", "") or "ValueType" not in said:
            continue
        assert "WizardSilent" in line and "explorermenu" in line  # an update leaves it as it is
        said = {k: v.strip('"').replace('""', '"') if v.startswith('"') else v
                for k, v in said.items()}  # fmt: skip
        value = re.search(r'ValueData: "((?:[^"]|"")*)"', line)[1].replace('""', '"')
        theirs.setdefault(said["Subkey"], {})[said.get("ValueName", "")] = value
    assert theirs == reg.keys
    for place in explorer_menu.PLACES:  # uninstalling takes them out, whoever put them there
        gone = rf'Subkey: "Software\Classes\{place}"; Flags: dontcreatekey uninsdeletekey'
        assert any(gone in line for line in lines)


def test_the_folder_as_windows_hands_it_over(tmp_path):
    folder = tmp_path / "my project"
    folder.mkdir()
    assert cli.folder_said(str(folder)) == str(folder)
    assert cli.folder_said(f'{folder}"') == str(folder)  # "...\" ends with a quote
    drive = tmp_path.drive
    if drive:
        assert cli.folder_said(f'{drive}"') == f"{drive}\\"  # "C:\" too
    for nothing in ("", '"', str(tmp_path / "gone"), "calc.exe", "https://example.com"):
        assert cli.folder_said(nothing) == ""


def test_a_second_start_hands_the_folder_to_the_first(tmp_path, monkeypatch):
    from abdoh_core.instance import InstanceLock

    first, came = InstanceLock(tmp_path / "state", name="codoh"), []
    assert first.acquire()
    monkeypatch.setattr(cli, "ask_running_instance_to_show",
                        lambda where, name, folder="": came.append(folder))  # fmt: skip
    cfg = CodohConfig(app_dir=tmp_path / "app")
    try:
        assert cli.run_codoh(cfg, state_dir=tmp_path / "state", folder=str(tmp_path)) == 0
    finally:
        first.release()
    assert came == [str(tmp_path)]
    args = cli.build_parser().parse_args(["open", str(tmp_path / "gone")])
    assert cli.cmd_open(cfg, args) == 1


def test_the_projects_latest_chat_or_a_new_one(world, tmp_path):  # noqa: F811
    codoh = world.codoh
    first, second = talked(world, "one"), talked(world, "two")
    folder = codoh._chat(first).data["folder"]
    world.clock.now += 60
    codoh.send(first, "again")
    world.engines[0].on_event({"type": "done"})
    assert codoh.latest_or_new(folder + "\\")["chat"]["id"] == first
    codoh.archive(first)
    assert codoh.latest_or_new(folder)["chat"]["id"] == second

    other = tmp_path / "another"
    other.mkdir()
    made = codoh.latest_or_new(str(other))
    assert made["ok"] and made["chat"]["id"] not in (first, second)
    assert codoh.latest_or_new(str(other))["chat"]["id"] == made["chat"]["id"]  # not one each time
    assert str(other) in [f["path"] for f in codoh.store.folders()]
    assert not codoh.latest_or_new(str(tmp_path / "gone"))["ok"]


@pytest.mark.parametrize("on", [True, False])
def test_the_switch_in_the_settings(on, tmp_path):
    from codoh.ui.api import CodohApi

    class Menu:
        now = not on

        def is_on(self):
            return self.now

        def switch(self, on):
            self.now = on

    api = object.__new__(CodohApi)
    api._explorer = Menu()
    assert api.explorer_menu_set(on) == {"ok": True} and api._explorer.now is on
    api._explorer.switch = lambda on: (_ for _ in ()).throw(OSError(5, "Access is denied"))
    assert "Access is denied" in api.explorer_menu_set(on)["error"]
