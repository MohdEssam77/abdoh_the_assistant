"""LocalAssetServer.offer: a link to one file from anywhere (a photo in Codoh's Preview) that only
the window it's given to can know (abdoh_core/webview_util.py)."""

import urllib.error
import urllib.request

import pytest

from abdoh_core import webview_util
from abdoh_core.webview_util import LocalAssetServer


@pytest.fixture
def server(tmp_path):
    (tmp_path / "page").mkdir()
    (tmp_path / "page" / "index.html").write_text("<p>hi", encoding="utf-8")
    with LocalAssetServer(tmp_path / "page", tmp_path / "page") as running:
        yield running


def get(url: str, method: str = "GET"):
    with urllib.request.urlopen(urllib.request.Request(url, method=method), timeout=10) as got:
        return got.read(), got.headers


def test_a_file_from_anywhere_at_any_size(server, tmp_path):
    photo = tmp_path / "my photo #1.jpg"
    data = bytes(range(256)) * 4096 * 6  # 6 MB
    photo.write_bytes(data)
    url = server.offer(photo, "image/jpeg")
    body, headers = get(url)
    assert body == data
    assert headers["Content-Type"] == "image/jpeg" and headers["Cache-Control"] == "no-store"
    assert "sandbox" in headers["Content-Security-Policy"]
    nothing, headers = get(url, "HEAD")
    assert nothing == b"" and int(headers["Content-Length"]) == len(data)
    assert get(server.url("index.html"))[0] == b"<p>hi"  # the page itself as before


def test_only_with_its_link(server, tmp_path):
    photo = tmp_path / "a.png"
    photo.write_bytes(b"png")
    url = server.offer(photo, "image/png")
    key = url.split("/")[-2]
    assert len(key) >= 32
    for other in (url.replace(key, key[:-1]), server.url("_offer//a.png"), server.url("a.png")):
        with pytest.raises(urllib.error.HTTPError) as e:
            get(other)
        assert e.value.code == 404
    photo.unlink()
    with pytest.raises(urllib.error.HTTPError) as e:  # deleted since
        get(url)
    assert e.value.code == 404


def test_a_file_keeps_its_link_until_it_changes(server, tmp_path, monkeypatch):
    monkeypatch.setattr(webview_util, "KEPT_OFFERS", 3)
    photo = tmp_path / "a.png"
    photo.write_bytes(b"one")
    first = server.offer(photo, "image/png")
    assert server.offer(photo, "image/png") == first  # the page has it already
    photo.write_bytes(b"another")
    second = server.offer(photo, "image/png")
    assert second != first and get(second)[0] == b"another"
    for n in range(3):  # the oldest links go
        (tmp_path / f"{n}.png").write_bytes(b"x")
        server.offer(tmp_path / f"{n}.png", "image/png")
    with pytest.raises(urllib.error.HTTPError):
        get(second)


def test_a_video_comes_in_the_pieces_its_player_asks_for(server, tmp_path):
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(bytes(range(200)))
    url = server.offer(clip, "video/mp4")

    def piece(asked: str):
        request = urllib.request.Request(url, headers={"Range": asked})
        with urllib.request.urlopen(request, timeout=10) as got:
            return got.status, got.read(), got.headers["Content-Range"]

    assert piece("bytes=10-19") == (206, bytes(range(10, 20)), "bytes 10-19/200")
    assert piece("bytes=190-") == (206, bytes(range(190, 200)), "bytes 190-199/200")
    assert piece("bytes=-5") == (206, bytes(range(195, 200)), "bytes 195-199/200")
    assert get(url)[1]["Accept-Ranges"] == "bytes"
    with pytest.raises(urllib.error.HTTPError):
        piece("bytes=500-")
