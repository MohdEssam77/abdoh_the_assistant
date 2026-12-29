"""Photos and drawings in Codoh's Preview (codoh/engine/workspace.py, read_image)."""

import base64
import io
import sys
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace

import pytest
from PIL import Image

from codoh.config import CodohConfig
from codoh.engine import workspace
from codoh.ui.api import CodohApi
from tests.codoh._helpers import codoh_world  # noqa: F401  (the "world" fixture)


@pytest.fixture
def shop(tmp_path):
    (tmp_path / "shop").mkdir()
    return tmp_path / "shop"


def shown(got: dict) -> Image.Image:
    kind, data = got["url"].split(";base64,")
    assert kind in ("data:image/png", "data:image/jpeg")
    return Image.open(io.BytesIO(base64.b64decode(data)))


def test_the_window_gets_a_link_whatever_the_size(shop):
    (shop / "photo #1.JPG").write_bytes(b"0" * (workspace.MAX_IMAGE_BYTES + 1))
    asked = []

    def offer(path, kind):
        asked.append((path, kind))
        return "http://127.0.0.1:1/_offer/secret/photo"

    got = workspace.read_image(shop, "photo #1.JPG", offer=offer)
    assert got == {"ok": True, "url": "http://127.0.0.1:1/_offer/secret/photo", "external": False,
                   "path": "photo #1.JPG", "size": workspace.MAX_IMAGE_BYTES + 1}  # fmt: skip
    assert asked == [((shop / "photo #1.JPG").resolve(), "image/jpeg")]


def test_one_elsewhere_only_when_asked_for(shop, tmp_path):
    photo = tmp_path / "shot.png"
    photo.write_bytes(b"png")
    assert not workspace.read_image(shop, str(photo))["ok"]
    got = workspace.read_image(shop, str(photo), outside=True)
    assert got["ok"] and got["external"] and got["path"] == str(photo.resolve())
    assert not workspace.read_image(shop, "../shot.png", outside=True)["ok"]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows shares")
def test_a_text_cant_make_windows_sign_in_at_another_computer(shop, monkeypatch):
    """Only looking at \\\\pc\\share\\x.png sends that computer the user's Windows sign-in."""
    real, looked = Path.resolve, []

    def resolve(self, strict=False):
        looked.append(str(self))
        return Path("C:/nowhere") if str(self).startswith("\\\\") else real(self, strict)

    monkeypatch.setattr(Path, "resolve", resolve)
    for named in ("\\\\evil\\pics\\x.png", "//evil/pics/x.png", "file://///evil/pics/x.png",
                  "\\\\?\\UNC\\evil\\pics\\x.png"):  # fmt: skip
        assert not workspace.read_image(shop, named, outside=True)["ok"]
        assert not workspace.read_file_preview(shop, named, outside=True)["ok"]
        assert not workspace.read_document(shop, named, outside=True)["ok"]
        assert not workspace.whole_file(shop, named)["ok"]
        assert workspace.stamps(shop, [named], named, outside=True)["file"] == ""
    assert not [path for path in looked if path.startswith("\\\\")]


def test_a_project_on_a_share_is_read_as_before():
    from codoh.engine import git

    nas = PureWindowsPath("//nas/code/shop")
    assert not git.far(PureWindowsPath("//NAS/Code/shop/src/a.py"), nas)
    assert not git.far(PureWindowsPath("src/a.py"), nas)
    assert git.far(PureWindowsPath("//evil/code/a.py"), nas)


def test_pictures_a_page_cant_draw_are_redrawn(shop):
    see_through = Image.new("RGBA", (40, 30), (255, 0, 0, 0))
    see_through.save(shop / "logo.tiff")
    Image.new("RGB", (6000, 3000), "navy").save(shop / "scan.tif", compression="tiff_lzw")
    deep = Image.new("I;16", (2, 1))
    deep.putpixel((0, 0), 1000)
    deep.putpixel((1, 0), 3000)
    deep.save(shop / "xray.tif")
    links = []  # it isn't offered as the file it is
    logo = shown(workspace.read_image(shop, "logo.tiff", offer=links.append))
    assert logo.format == "PNG" and logo.convert("RGBA").getpixel((0, 0))[3] == 0
    scan = shown(workspace.read_image(shop, "scan.tif"))
    assert scan.format == "JPEG" and scan.size == (4096, 2048) and links == []
    xray = shown(workspace.read_image(shop, "xray.tif")).convert("L")
    assert xray.getpixel((0, 0)) < 40 and xray.getpixel((1, 0)) > 215  # not both white


def test_the_phone_gets_a_photo_as_big_as_its_screen_shows(shop):
    noise = Image.effect_noise((3000, 2000), 60).convert("RGB")
    turned = Image.Exif()
    turned[0x0112] = 6  # held upright: the file is on its side
    noise.save(shop / "photo.jpg", quality=95, exif=turned)
    heavy = (shop / "photo.jpg").stat().st_size
    got = workspace.whole_file(shop, "photo.jpg", side=1200)
    small = Image.open(io.BytesIO(got["data"]))
    assert small.size == (800, 1200) and got["type"] == "image/jpeg"
    assert len(got["data"]) < heavy / 3 and got["size"] == heavy
    assert "data" not in workspace.whole_file(shop, "photo.jpg")  # saved: as it is
    Image.new("RGB", (3000, 2000), "red").save(shop / "plain.png")
    assert workspace.whole_file(shop, "plain.png", side=1200)["file"].name == "plain.png"  # light


def test_the_phone_gets_moving_and_drawn_pictures_as_they_are(shop, monkeypatch):
    monkeypatch.setattr(workspace, "HEAVY_IMAGE", 10)
    frames = [Image.new("P", (90, 60), n * 30) for n in range(4)]
    frames[0].save(shop / "move.gif", save_all=True, append_images=frames[1:])
    (shop / "logo.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
    (shop / "odd.png").write_bytes(b"not a picture at all")
    for name in ("move.gif", "logo.svg", "odd.png"):
        assert workspace.whole_file(shop, name, side=1200)["file"].name == name
    Image.new("RGB", (50, 40), "navy").save(shop / "scan.tif")
    assert workspace.whole_file(shop, "scan.tif", side=1200)["type"] == "image/jpeg"
    (shop / "bad.tif").write_bytes(b"not a picture at all")
    (shop / "iphone.heic").write_bytes(b"..")
    for name, why in (("bad.tif", "Couldn't read"), ("iphone.heic", "HEIC")):
        assert why in workspace.whole_file(shop, name, side=1200)["error"]


def test_the_phone_gets_an_agents_own_screenshot_once_its_answer_shows_it(world, tmp_path):
    """Agents keep screenshots in a folder of their own. Nothing else of the computer comes."""
    own = tmp_path / "agent files"
    own.mkdir()
    for name in ("home (1).png", "other.png"):
        Image.new("RGB", (40, 30), "teal").save(own / name)
    (own / "notes.txt").write_text("private", encoding="utf-8")
    shot, notes = str(own / "home (1).png"), str(own / "notes.txt")
    cid, other = world.new_chat(), world.new_chat()
    assert world.codoh.send(cid, f"never show ![this]({(own / 'other.png').as_posix()})")["ok"]

    def ask(path, chat=cid):
        return world.codoh.whole_file(str(world.project), path, 1000, chat)

    assert not ask(shot)["ok"]
    said = f"Here it is: ![Home](<{shot}>) and ![notes]({notes.replace(' ', '%20')})"
    world.engines[-1].on_event({"type": "text", "delta": said})
    world.engines[-1].on_event({"type": "done", "ok": True, "seconds": 1})
    assert ask(shot)["file"].read_bytes() == (own / "home (1).png").read_bytes()
    assert ask(shot.replace("\\", "/"))["ok"]  # as the phone writes it
    assert not ask(notes)["ok"]  # not a picture
    assert not ask(str(own / "other.png"))["ok"]  # you wrote that one, no agent showed it
    assert not ask(shot, other)["ok"] and not ask(shot, "")["ok"]


def test_preview_asks_with_the_windows_links(shop, tmp_path):
    class Manager:
        def read_image(self, folder, path, **how):
            return {"asked": (folder, path, how)}

    class Window:
        def offer(self, path, kind):
            return "link"

    window = Window()
    api = CodohApi(CodohConfig(app_dir=tmp_path), Manager(), SimpleNamespace(), window=window)
    how = {"outside": True, "offer": window.offer}
    assert api.codoh_read_image("C:/shop", "a.png", True)["asked"] == ("C:/shop", "a.png", how)
    how["outside"] = False  # a Markdown file's own pictures
    assert api.codoh_read_image("C:/shop", "a.png")["asked"][2] == how


@pytest.mark.parametrize(
    "name, why",
    [("damaged.tif", "Couldn't read that picture"), ("iphone.heic", "HEIC"),
     ("notes.txt", "isn't a picture"), ("gone.png", "isn't in this project")],
)  # fmt: skip
def test_what_cant_be_shown_says_why(shop, name, why):
    if name != "gone.png":
        (shop / name).write_bytes(b"nothing a picture has")
    got = workspace.read_image(shop, name)
    assert not got["ok"] and why in got["error"]


def test_a_video_is_only_a_link(shop):
    (shop / "demo.MOV").write_bytes(b"video")
    (shop / "old.avi").write_bytes(b"video")
    asked = []
    got = workspace.read_image(shop, "demo.MOV", offer=lambda *a: asked.append(a) or "link")
    assert got["video"] and got["url"] == "link" and got["size"] == 5
    assert asked == [((shop / "demo.MOV").resolve(), "video/mp4")]
    assert workspace.read_image(shop, "demo.MOV")["video"]  # never sent whole as text
    assert workspace.read_image(shop, "old.avi", offer=lambda *a: "link") == {
        "ok": False, "error": workspace.NO_VIDEO}  # fmt: skip


def test_an_attached_video_can_be_looked_at(tmp_path):
    from codoh.engine import attachments

    clip = tmp_path / "0123456789ab-clip.mp4"
    clip.write_bytes(b"video")
    got = attachments.view(clip, offer=lambda path, kind: f"{kind} {path.name}")
    assert got["video"] == "video/mp4 0123456789ab-clip.mp4" and got["name"] == "clip.mp4"
    assert "video" not in attachments.view(clip) and "data" not in attachments.view(clip)
