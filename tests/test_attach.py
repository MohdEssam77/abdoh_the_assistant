"""Files given to Abdoh in its window (abdoh/attach.py, ABDOH_EPIC_27.md story 353)."""

import base64
from pathlib import Path

import pytest
from PIL import Image
from test_router import FakeAct, FakeBrain, text_of

from abdoh import attach
from abdoh.attach import FileProblem
from abdoh.commands.registry import CommandRegistry
from abdoh.config import Config
from abdoh.events import Bus
from abdoh.router import Router
from abdoh.ui.api import AppApi


@pytest.fixture
def home(tmp_path):
    home = tmp_path / "home"
    for name in ("Documents", "Downloads"):
        (home / name).mkdir(parents=True)
    return home


def config(tmp_path, **claude):
    cfg = Config(app_dir=tmp_path / "home" / "AppData" / "Abdoh")
    for name, value in claude.items():
        setattr(cfg.claude, name, value)
    return cfg


def folders(home):
    return {"Documents": home / "Documents", "Downloads": home / "Downloads"}


def data_url(data: bytes) -> str:
    return "data:text/plain;base64," + base64.b64encode(data).decode()


def test_a_file_of_yours_stays_where_it_is(tmp_path, home):
    cv = home / "Documents" / "CV.pdf"
    cv.write_bytes(b"%PDF")
    assert attach.give(str(cv), config(tmp_path), home, folders(home)) == cv.resolve()


def test_a_file_from_elsewhere_is_copied_where_the_ai_may_read_it(tmp_path, home):
    photo = tmp_path / "usb" / "photo.jpg"
    photo.parent.mkdir()
    photo.write_bytes(b"jpg")
    cfg = config(tmp_path)
    copy = attach.give(photo, cfg, home, folders(home))
    assert copy == home / "Downloads" / attach.FOLDER / "photo.jpg"
    assert copy.read_bytes() == b"jpg" and photo.is_file()
    assert attach.give(copy, cfg, home, folders(home)) == copy.resolve()  # not copied again
    assert attach.give(photo, cfg, home, folders(home)).name == "photo (2).jpg"
    only = config(tmp_path, folders=[str(home / "Documents")])
    assert attach.give(photo, only, home, folders(home)).parent == (
        home / "Documents" / attach.FOLDER
    )


def test_what_it_never_takes(tmp_path, home):
    cfg = config(tmp_path)
    app = Path(cfg.app_dir)
    app.mkdir(parents=True)
    for path in (home / ".env", tmp_path / "server.pem", app / "config.yaml"):
        path.write_text("x")
        with pytest.raises(FileProblem, match="won't take it"):
            attach.give(path, cfg, home, folders(home))
    for path, why in (
        (home / "Documents", "is a folder"),
        (home / "gone.txt", "isn't there"),
        ("CV.pdf", "isn't there"),
        ("", "isn't there"),
    ):
        with pytest.raises(FileProblem, match=why):
            attach.give(path, cfg, home, folders(home))
    with pytest.raises(FileProblem, match="won't take it"):
        attach.save("id_rsa", data_url(b"x"), cfg, home, folders(home))
    off = config(tmp_path, allow_files=False)
    for take in (
        lambda: attach.give(home / ".env", off, home, folders(home)),
        lambda: attach.save("a.txt", data_url(b"x"), off, home, folders(home)),
    ):
        with pytest.raises(FileProblem, match="Permissions"):
            take()
    assert not (home / "Downloads" / attach.FOLDER).exists()


def test_a_dropped_or_pasted_file_is_saved(tmp_path, home, monkeypatch):
    cfg = config(tmp_path)
    path = attach.save("..\\notes.txt", data_url(b"hello"), cfg, home, folders(home))
    assert path == home / "Downloads" / attach.FOLDER / "notes.txt"
    assert path.read_bytes() == b"hello"
    for bad in ("data:text/plain;base64,not base64!", "", "data:,"):
        with pytest.raises(FileProblem):
            attach.save("b.txt", bad, cfg, home, folders(home))
    monkeypatch.setattr(attach, "MAX_DATA", 100)
    with pytest.raises(FileProblem, match="Use the clip"):
        attach.save("big.bin", data_url(b"x" * 200), cfg, home, folders(home))


def test_a_picture_has_a_small_one_to_show(tmp_path):
    Image.new("RGB", (900, 600), "red").save(tmp_path / "a.png")
    shown = attach.view(tmp_path / "a.png")
    assert shown["name"] == "a.png" and shown["kind"] == "image" and shown["size"] > 0
    assert shown["picture"].startswith("data:image/webp;base64,") and len(shown["picture"]) < 4000
    (tmp_path / "broken.png").write_bytes(b"no picture")
    assert attach.view(tmp_path / "broken.png")["picture"] == ""
    (tmp_path / "a.pdf").write_bytes(b"%PDF")
    assert "picture" not in attach.view(tmp_path / "a.pdf")


# ----- with a request -----


def router_for(tmp_path, brain):
    path = tmp_path / "commands.yaml"
    path.write_text("[]", encoding="utf-8")
    router = Router(Config(app_dir=tmp_path), CommandRegistry(path), act=FakeAct())
    router.brain = brain
    return router


def test_the_ai_sees_the_first_picture_and_where_the_files_are(tmp_path):
    photo, notes = tmp_path / "menu.png", tmp_path / "notes.txt"
    Image.new("RGB", (40, 30), "blue").save(photo)
    notes.write_text("soup")
    router = router_for(tmp_path, FakeBrain(["It's a menu."]))
    router.sent_files = [str(notes), str(photo)]
    text_of(router.handle("translate this [sent notes.txt, menu.png]"))
    prompt, image = router.brain.asked[0]
    assert str(photo) in prompt and str(notes) in prompt and "from the phone" not in prompt
    assert image and image.startswith(b"\xff\xd8")  # the picture, not one of the screen


def test_the_window_sends_files_by_path(tmp_path, home, monkeypatch):
    monkeypatch.setattr(attach, "roots", lambda *_: [tmp_path])
    bus = Bus()
    cfg = config(tmp_path)
    api = AppApi(bus, None, cfg)
    monkeypatch.setattr(api, "_config", lambda: cfg)
    one, two = tmp_path / "x" / "a, b.txt", tmp_path / "y" / "a, b.txt"
    for path in (one, two):
        path.parent.mkdir()
        path.write_text("x")
    assert api.send("read these", [str(one), str(two)]) is True
    kind, value = bus.next_request(0)
    assert kind == "text" and value["files"] == [str(one.resolve()), str(two.resolve())]
    assert value["text"] == "read these [sent a,b.txt, y\\a,b.txt]"
    two.unlink()
    assert "isn't there" in api.send("again", [str(two)])["error"]
    assert bus.next_request(0) is None


def test_the_clip_a_drop_and_opening_a_sent_file(tmp_path, home, monkeypatch):
    monkeypatch.setattr(attach, "roots", lambda *_: [tmp_path])
    monkeypatch.setattr(attach, "copies_folder", lambda *_: tmp_path / attach.FOLDER)
    good, key = tmp_path / "offer.pdf", tmp_path / "id_rsa"
    good.write_bytes(b"%PDF")
    key.write_text("secret")

    class Window:
        chosen = [str(good), str(key)]

        def pick_files(self):
            return self.chosen

    opened = []
    cfg = config(tmp_path)
    api = AppApi(Bus(), None, cfg, window=Window(), open_path=opened.append)
    monkeypatch.setattr(api, "_config", lambda: cfg)
    monkeypatch.setattr(api, "_reveal_path", lambda path: opened.append(("folder", path)))
    got = api.attach_pick()
    assert [f["name"] for f in got["files"]] == ["offer.pdf"] and "id_rsa" in got["error"]
    Window.chosen = []  # closed without choosing
    assert api.attach_pick() == {"ok": True, "files": [], "error": ""}
    dropped = api.attach_data("notes.txt", data_url(b"hello"))["files"][0]
    assert Path(dropped["path"]).read_bytes() == b"hello" and dropped["size"] == 5
    assert "won't take it" in api.attach_data(".env", data_url(b"x"))["error"]
    assert api.open_sent("offer.pdf")["ok"] is False  # not sent yet
    api.send("read it", [str(good), dropped["path"]])
    assert api.open_sent("offer.pdf")["ok"] and api.open_sent("notes.txt", True)["ok"]
    assert opened == [str(good.resolve()), ("folder", Path(dropped["path"]).resolve())]
    good.unlink()
    assert "isn't there" in api.open_sent("offer.pdf")["error"]
