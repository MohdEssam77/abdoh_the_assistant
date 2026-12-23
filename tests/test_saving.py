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
    return lambda text: kept._save([Lamp(name=text, mac="a", ip="1", kind="x")]), kept.path


def brief(folder):
    day = {"one": NOW, "two": NOW + timedelta(days=1)}
    return lambda text: Brief(lambda: "", folder).given(day[text]), folder / "brief.json"


def sites(folder):
    vault = SiteVault(folder)
    return lambda text: vault.register(f"https://{text}.example.org/"), vault.sites_path


def screens(folder):
    kept = Displays(folder / "displays.json", object())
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
