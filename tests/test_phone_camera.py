"""The phone's camera, live (ABDOH_EPIC_12.md story 164): a request with the camera's picture
(Claude is told and sees it), the picture kept in Abdoh's own folder and removed after an hour,
and none when the camera is closed."""

import io
import os
import time

import pytest
from PIL import Image
from test_daemon import make_daemon
from test_phone import call, make_app, make_hub, paired
from test_router import FakeBrain

from abdoh.commands.registry import CommandRegistry
from abdoh.config import Config
from abdoh.events import Bus
from abdoh.phone.hub import CAMERA_GONE, PhoneError, PhoneGone
from abdoh.router import Router


def jpeg(colour=(30, 140, 60), size=(64, 48)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, "JPEG")
    return out.getvalue()


def test_a_request_takes_the_cameras_picture_along(tmp_path):
    bus, hub = make_hub(camera_to=lambda: tmp_path / "phone_camera")
    key = hub.save_camera(jpeg())
    (path,) = (tmp_path / "phone_camera").iterdir()
    assert path.read_bytes()[:2] == b"\xff\xd8"
    hub.ask("what plant is this?", phone="p1", camera=key)
    assert bus.next_request(0) == ("phone", {"text": "what plant is this?", "phone": "p1",
                                             "camera": str(path)})  # fmt: skip
    hub.ask("and now?", phone="p1")  # the camera closed: no picture
    assert "camera" not in bus.next_request(0)[1]


def test_only_pictures_and_not_too_big(tmp_path):
    bus, hub = make_hub(camera_to=lambda: tmp_path)
    for bad in (b"<html>", b"", b"\xff\xd8" + b"0" * 7_000_000):
        with pytest.raises(PhoneError):
            hub.save_camera(bad)
    with pytest.raises(PhoneGone, match=CAMERA_GONE):
        hub.ask("what is this?", phone="p1", camera="nope")
    _, nowhere = make_hub()
    with pytest.raises(PhoneError):
        nowhere.save_camera(jpeg())


def test_pictures_go_after_an_hour(tmp_path):
    folder = tmp_path / "phone_camera"
    bus, hub = make_hub(camera_to=lambda: folder)
    old_key = hub.save_camera(jpeg())
    (old,) = folder.iterdir()
    an_hour_ago = time.time() - 3700
    os.utime(old, (an_hour_ago, an_hour_ago))
    new_key = hub.save_camera(jpeg((200, 0, 0)))  # each new one clears the old ones
    assert not old.exists() and len(list(folder.iterdir())) == 1
    with pytest.raises(PhoneGone):
        hub.ask("what was that?", phone="p1", camera=old_key)
    hub.ask("and this?", phone="p1", camera=new_key)
    (left,) = folder.iterdir()
    os.utime(left, (an_hour_ago, an_hour_ago))
    hub.prune_camera(force=True)  # also when Abdoh starts, and now and then
    assert list(folder.iterdir()) == []


def camera_router(tmp_path):
    path = tmp_path / "commands.yaml"
    path.write_text('- name: Read\n  triggers: ["read this"]\n  actions:\n    - say: "No."\n')
    router = Router(Config(app_dir=tmp_path), CommandRegistry(path))
    router.brain = FakeBrain(["It's a monstera."])
    return router


def test_claude_is_told_and_sees_it(tmp_path):
    router = camera_router(tmp_path)
    picture = tmp_path / "camera.jpg"
    picture.write_bytes(jpeg((10, 200, 10), (2000, 1500)))
    router.phone, router.phone_camera = True, str(picture)
    reply = router.handle("read this")  # even a phrase of yours: it's about the picture
    assert "".join(reply) == "It's a monstera."
    prompt, image = router.brain.asked[0]
    assert f"They're showing you their phone's camera: {picture}" in prompt
    shown = Image.open(io.BytesIO(image))
    assert shown.format == "PNG" and max(shown.size) <= 1600


def test_without_the_camera_nothing_is_shown(tmp_path):
    router = camera_router(tmp_path)
    router.phone = True
    router.brain = FakeBrain(["Hello."])
    "".join(router.handle("hello there"))
    prompt, image = router.brain.asked[0]
    assert "camera" not in prompt and image is None


def test_the_daemon_hands_the_picture_to_the_router(tmp_path):
    seen = []

    class Router:
        phone, phone_files, phone_camera = False, [], ""
        brain = registry = None

        def add_builtin(self, *a):
            pass

        def builtin_name(self, text):
            return None

        def handle(self, text, aside=False, woken=False):
            seen.append((self.phone, self.phone_camera))
            return "It's a cable."

    daemon = make_daemon(Router(), bus=Bus(ui_attached=False))
    daemon.handle_request("phone", {"text": "which cable?", "phone": "p1", "camera": "C:/x.jpg"})
    daemon.handle_request("phone", {"text": "thanks", "phone": "p1"})
    assert seen == [(True, "C:/x.jpg"), (True, "")]
    assert daemon.router.phone_camera == ""


def test_the_camera_through_the_page(tmp_path):
    bus, hub, phones, app = make_app(tmp_path, camera_to=lambda: tmp_path / "cam")
    key = paired(app, phones)
    response, data = call(app, "POST", "/api/camera", key, jpeg())
    assert response.status == 200 and data["ok"]
    response, _ = call(
        app, "POST", "/api/text", key, {"text": "what is this?", "camera": data["id"]}
    )
    assert response.status == 200 and bus.next_request(0)[1]["camera"].endswith(".jpg")
    response, _ = call(app, "POST", f"/api/voice?camera={data['id']}", key, b"")
    assert response.status == 400  # no speech recognition in this test: but the route takes it
    assert call(app, "POST", "/api/camera", None, jpeg())[0].status == 401
    response, data = call(app, "POST", "/api/camera", key, b"not a picture")
    assert response.status == 400
