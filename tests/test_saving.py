"""Saving files (abdoh_core/files.py): never half-written, and really on the disk before the new
one takes the old one's place, so a power cut or a full disk never costs the user a list."""

import os
from datetime import datetime, timedelta

import pytest

from abdoh.brief import Brief
from abdoh.browser.vault import SiteVault
from abdoh.chat_apps import ChatApps
from abdoh.chat_apps.away import Away, Period
from abdoh.desk import Reminders
from abdoh.displays import Displays
from abdoh.lights import Lamp, Lamps
from abdoh.watching import Watching
from abdoh_core import files
from abdoh_core.mcp.vault import Vault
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
    real = type(path).read_text

    def read_text(self, *args, **kw):
        if held:
            raise held.pop()
        return real(self, *args, **kw)

    monkeypatch.setattr(type(path), "read_text", read_text)
    assert files.read_saved(path) == {"phones": [1]} and len(naps) == 3
    held[:] = [PermissionError("in use")] * 9  # it doesn't let go
    assert files.read_saved(path, {}) == {}
    held.clear()
    files.write_atomic(path, '{"phones": []}')  # what it had is still there
    (kept,) = tmp_path.glob("phones.json.damaged-*")
    assert kept.read_text("utf-8") == '{"phones": [1]}'


def test_nothing_saved_yet_is_no_damage(tmp_path):
    assert files.read_saved(tmp_path / "none.json", []) == []
    (tmp_path / "empty.json").write_bytes(b"")
    assert files.read_saved(tmp_path / "empty.json", []) == []
    assert os.listdir(tmp_path) == ["empty.json"]
