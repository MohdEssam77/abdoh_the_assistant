"""Saving files (abdoh_core/files.py): never half-written, and really on the disk before the new
one takes the old one's place, so a power cut or a full disk never costs the user a list."""

import os
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import yaml

from abdoh.brief import Brief
from abdoh.browser.vault import SiteVault
from abdoh.chat_apps import ChatApps
from abdoh.chat_apps.away import Away, Period
from abdoh.claude.chatgpt import Account as ChatGPTAccount
from abdoh.commands.registry import CommandRegistry
from abdoh.config import load_config
from abdoh.desk import Notes, Reminders
from abdoh.displays import Displays
from abdoh.google.auth import Account as GoogleAccount
from abdoh.google.mailbox import MailAccount
from abdoh.lights import Lamp, Lamps
from abdoh.memory import Memory
from abdoh.modes.store import ModesStore
from abdoh.watching import Watching
from abdoh_core import files
from abdoh_core.env import read_api_key
from abdoh_core.mcp.vault import Vault
from codoh.config import load_config as codoh_config
from codoh.custom_themes import FOLDER as THEMES
from codoh.custom_themes import all_themes
from codoh.engine.store import CodohStore

NOW = datetime(2026, 12, 23, 8, 0)


def test_a_file_is_on_the_disk_before_it_takes_the_old_ones_place(tmp_path, monkeypatch):
    order, swap = [], os.replace
    monkeypatch.setattr(files.os, "fsync", lambda fd: order.append("on the disk"))
    monkeypatch.setattr(files.os, "replace", lambda a, b: (order.append("swapped"), swap(a, b)))
    files.write_atomic(tmp_path / "new" / "a.txt", "Grüße\n")
    assert order == ["on the disk", "swapped"]
    assert (tmp_path / "new" / "a.txt").read_bytes() == "Grüße\n".encode()
    assert os.listdir(tmp_path / "new") == ["a.txt"]  # nothing left over


class _Timer:
    daemon = True

    def __init__(self, *args, **kw):
        pass

    def start(self):
        pass

    cancel = start


def watches(folder):
    watching = Watching(folder, lambda w: "", lambda w, said: None)
    return lambda text: watching.add(text), folder / "watching.json"


def reminders(folder):
    kept = Reminders(folder / "reminders.json", lambda *a, **k: None, _Timer, now=lambda: NOW)
    return lambda text: kept.add(NOW + timedelta(hours=1), text), kept.path


def lamps(folder):
    kept = Lamps(folder / "lamps.json", wiz=object())
    kept.all()  # as before each change
    return lambda text: kept._save([Lamp(name=text, mac="a", ip="1", kind="x")]), kept.path


def brief(folder):
    day = {"one": NOW, "two": NOW + timedelta(days=1)}
    return lambda text: Brief(lambda: "", folder).given(day[text]), folder / "brief.json"


def sites(folder):
    vault = SiteVault(folder)
    return lambda text: vault.register(f"https://{text}.example.org/"), vault.sites_path


def screens(folder):
    kept = Displays(folder / "displays.json", object())
    kept._load()  # as before each change
    return lambda text: kept._save([{"id": text}]), kept.path


def chat_apps(folder):
    hub = ChatApps(folder, {})

    def save(text):
        hub._settings["whatsapp"].kinds = {"x": text}
        hub._save()

    return save, folder / "chat_apps.json"


def away(folder):
    kept = Away(folder, ChatApps(folder, {}), lambda name: False, lambda words: None)

    def save(text):
        kept.period = Period(text, 0.0, "everyone", ["whatsapp"], 0.0)
        kept._save()

    return save, kept._path


def connector_secrets(folder):
    vault = Vault(folder, protect=bytes, unprotect=bytes)
    return lambda text: vault.put("github", {"token": text}), vault._path("github")


@pytest.mark.parametrize("kind", [watches, reminders, lamps, brief, sites, screens, chat_apps,
                                  away, connector_secrets])  # fmt: skip
def test_a_list_is_whole_when_saving_it_goes_wrong(tmp_path, monkeypatch, kind):
    save, path = kind(tmp_path)
    save("one")
    before = path.read_bytes()

    def full(fd):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(files.os, "fsync", full)
    try:
        save("two")
    except OSError:
        pass  # said or logged by who asked for it
    assert path.read_bytes() == before
    monkeypatch.undo()
    save("two")
    assert path.read_bytes() != before


@pytest.mark.parametrize("kind", [watches, reminders, lamps, sites, screens, chat_apps, away])
def test_a_damaged_list_is_kept_not_written_over(tmp_path, kind):
    save, path = kind(tmp_path)
    save("one")
    damaged = path.read_bytes()[:-3] + b"\x00\x00"  # a power cut with an older Abdoh
    path.write_bytes(damaged)
    save, path = kind(tmp_path)  # Abdoh starts: without it, but it starts
    save("two")
    (kept,) = path.parent.glob(f"{path.name}.damaged-*")
    assert kept.read_bytes() == damaged and path.read_bytes() != damaged


@pytest.mark.parametrize("left", [b'{"a1": {"id": "a1", "ti', b"", None], ids=str)
def test_codohs_list_of_chats_is_made_again_from_the_chats(tmp_path, left):
    """The chats are there, each in its own file: a damaged list, saved again with only the chat
    you wrote in, hid all the others for good."""
    store = CodohStore(tmp_path, clock=lambda: 5.0)
    said = [{"kind": "user", "text": "hi"}, {"kind": "assistant", "text": "Fixed the login."}]
    for n, chat_id in enumerate(("a1", "b2", "c3")):
        store.save({"id": chat_id, "title": f"Chat {n}", "agent": "claude", "account": "claude",
                    "updated": n + 1, "items": said})  # fmt: skip
    before, index = store.chats(), tmp_path / "index.json"
    assert [c["id"] for c in before] == ["c3", "b2", "a1"]

    def damage():
        index.unlink() if left is None else index.write_bytes(left)

    damage()
    assert store.chats() == before and store.chats() == before
    damage()
    store.save({**store.load("a1"), "title": "Login", "updated": 9})
    assert [(c["id"], c["title"]) for c in store.chats()] == [
        ("a1", "Login"), ("c3", "Chat 2"), ("b2", "Chat 1")]  # fmt: skip
    damage()
    store.delete("b2")
    assert [c["id"] for c in store.chats()] == ["a1", "c3"]


def test_a_file_another_program_holds_is_waited_for(tmp_path, monkeypatch):
    """A virus scanner or a backup has it open: reading it as empty, and saving that, would lose
    everything in it."""
    path = tmp_path / "phones.json"
    files.write_atomic(path, '{"phones": [1]}')
    naps, held = [], [PermissionError("in use")] * 3
    monkeypatch.setattr(files.time, "sleep", naps.append)
    real = type(path).read_bytes

    def read_bytes(self):
        if held:
            raise held.pop()
        return real(self)

    monkeypatch.setattr(type(path), "read_bytes", read_bytes)
    assert files.read_saved(path) == {"phones": [1]} and len(naps) == 3
    held[:] = [PermissionError("in use")] * 9  # it doesn't let go
    assert files.read_saved(path, {}) == {}
    held.clear()
    files.write_atomic(path, '{"phones": []}')  # what it had is still there
    (kept,) = tmp_path.glob("phones.json.damaged-*")
    assert kept.read_text("utf-8") == '{"phones": [1]}'


# a file you may change yourself, or an AI for you: what's in it, and what's read from it
YOURS = {
    "config.yaml": ("mic_device: Kopfhörer\n", lambda f: load_config(f).mic_device, "Kopfhörer"),
    "codoh/config.yaml": ("mic_device: Kopfhörer\n",
                          lambda f: codoh_config(f / "codoh").mic_device, "Kopfhörer"),
    ".env": ("# für Claude\nANTHROPIC_API_KEY=sk-1\n", read_api_key, "sk-1"),
    "commands.yaml": ('- name: Grüße\n  triggers: ["hallo"]\n  actions:\n    - say: "Hallo"\n',
                      lambda f: CommandRegistry(f / "commands.yaml").commands[0].name, "Grüße"),
    "modes.yaml": ("- name: Büro\n  settings: {volume: 30}\n",
                   lambda f: ModesStore(f / "modes.yaml").load()[0].name, "Büro"),
    "memory.yaml": ('- text: "Mag Käse"\n', lambda f: Memory(f / "memory.yaml").load()[0].text,
                    "Mag Käse"),
    "notes.txt": ("- [2026-12-23 08:00] Käse\n", lambda f: Notes(f / "notes.txt").recent()[0],
                  "Käse"),
    f"{THEMES}/meer/theme.json": ('{"name": "Süd", "bg": "#000000", "accent": "#112233"}',
                               lambda f: all_themes(f)[0]["name"], "Süd"),
}  # fmt: skip


@pytest.mark.parametrize("written_as", ["utf-8", "utf-8-sig", "utf-16", "cp1252"])
@pytest.mark.parametrize("name", YOURS)
def test_a_file_of_yours_is_read_whatever_wrote_it(tmp_path, monkeypatch, name, written_as):
    """PowerShell writes UTF-16 or Windows' own letters, an old Notepad too: one "ü" in
    config.yaml, and the app didn't start."""
    monkeypatch.setattr(files.locale, "getencoding", lambda: "cp1252")
    text, read, expected = YOURS[name]
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\n", "\r\n").encode(written_as))
    assert read(tmp_path) == expected


DAMAGED = {"zeros": b"\0" * 90, "half a line": b'tts_rate: 190\nlanguages: ["en"\nhotkey: "ct',
           "no settings": b"just some words\n"}  # fmt: skip


@pytest.mark.parametrize("left", DAMAGED.values(), ids=DAMAGED)
@pytest.mark.parametrize("load", [load_config, codoh_config], ids=["abdoh", "codoh"])
def test_an_app_starts_with_a_damaged_settings_file(tmp_path, load, left):
    standard = load(tmp_path / "new")
    path = tmp_path / "config.yaml"
    path.write_bytes(left)
    with pytest.raises((ValueError, yaml.YAMLError)):
        load(tmp_path)  # while it runs, you may just be editing it: nothing is replaced
    assert path.read_bytes() == left
    broken = []
    cfg = load(tmp_path, broken=broken)
    assert cfg.tts_rate == standard.tts_rate and len(broken) == 1
    assert files.renew_settings(path, broken)
    (kept,) = tmp_path.glob("config.yaml.damaged-*")
    assert kept.read_bytes() == left
    assert replace(load(tmp_path), app_dir=standard.app_dir) == standard
    assert not files.renew_settings(path, [])


def _same(data):
    return data


def google(folder):
    account = GoogleAccount(folder, _same, _same)
    account.save_tokens({"access": "a", "scopes": ["mail"]})
    account.update(email="you")
    return lambda: (account.tokens()["access"], account.info()["email"], account.can("mail"))


def chatgpt(folder):
    account = ChatGPTAccount(folder, _same, _same)
    account.save_tokens({"access": "a"})
    return lambda: (account.tokens()["access"], account.host_id(), account.connected)


def mailbox(folder):
    account = MailAccount(folder, _same, _same)
    account.save({"address": "you"}, "secret")
    return lambda: (account.password(), account.info()["address"], account.connected)


def connector(folder):
    vault = Vault(folder, _same, _same)
    vault.put("notion", {"token": "t"})
    return lambda: vault.get("notion")


@pytest.mark.parametrize("kind", [google, chatgpt, mailbox, connector])
def test_a_sign_in_another_program_holds_is_waited_for(tmp_path, monkeypatch, kind):
    """A backup had the file open for a moment: "connect again", or the next change wrote over
    what was in it."""
    read = kind(tmp_path)
    before, times = read(), {}
    real = Path.read_bytes

    def read_bytes(self):
        times[self] = times.get(self, 0) + 1
        if times[self] <= 2:
            raise PermissionError("in use")
        return real(self)

    monkeypatch.setattr(files.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    assert read() == before and times


def test_every_damaged_file_is_kept(tmp_path):
    path = tmp_path / "a.json"
    for text in ("{1", "{2", "{1", "{2"):
        path.write_text(text)
        files.read_saved(path)
    assert sorted(p.read_text() for p in tmp_path.glob("a.json.damaged-*")) == ["{1", "{2"]


def test_a_letter_cut_in_half_costs_only_that_letter():
    whole = "سؤال، جواب".encode()
    assert files.decode(whole[:-1]) == "سؤال، جوا\ufffd"


def test_commands_stay_while_another_program_holds_their_file(tmp_path, monkeypatch):
    path = tmp_path / "commands.yaml"
    path.write_text('- name: A\n  triggers: ["a"]\n  actions: [{say: "a"}]\n', "utf-8")
    registry = CommandRegistry(path)
    path.write_text('- name: B\n  triggers: ["b"]\n  actions: [{say: "b"}]\n', "utf-8")
    os.utime(path, (1, 1))
    monkeypatch.setattr(files, "READ_WAITS", ())

    def held(self):
        raise PermissionError("in use")

    with monkeypatch.context() as during:
        during.setattr(type(path), "read_bytes", held)
        assert registry.refresh() is None and [c.name for c in registry.commands] == ["A"]
    registry.refresh()
    assert [c.name for c in registry.commands] == ["B"]


def test_nothing_saved_yet_is_no_damage(tmp_path):
    assert files.read_saved(tmp_path / "none.json", []) == []
    (tmp_path / "empty.json").write_bytes(b"")
    assert files.read_saved(tmp_path / "empty.json", []) == []
    assert os.listdir(tmp_path) == ["empty.json"]
