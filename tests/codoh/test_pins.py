"""Projects and chats pinned and in your order (ABDOH_EPIC_26.md, story 343)."""

import pytest

from abdoh_core.layout import LayoutStore
from codoh import pins
from codoh.phone import views


def state(tmp_path, chats=40):
    for name in ("new", "old", "older"):
        (tmp_path / name).mkdir()
    return {
        "folders": [{"path": str(tmp_path / n)} for n in ("new", "old", "older")],
        "chats": [
            {
                "id": f"c{i}",
                "title": f"Chat {i}",
                "folder": str(tmp_path / "new"),
                "updated": 100 - i,
            }
            for i in range(chats)
        ],
    }


class Codoh:
    def __init__(self, tmp_path):
        self.layout, self.found = LayoutStore(tmp_path), state(tmp_path)

    def state(self):
        return self.found

    def glance(self, chat_id):
        return None


def test_the_phones_home_is_in_your_order(tmp_path):
    codoh = Codoh(tmp_path)
    home = views.home(codoh)
    assert [f["name"] for f in home["folders"]] == ["new", "old", "older"]
    assert home["chats"][0]["id"] == "c0" and "pinned" not in home["chats"][0]
    before = home["pulse"]
    assert views.post(codoh, "/api/codoh/pin", {"id": "c39", "on": True}, False) == {"ok": True}
    views.post(codoh, "/api/codoh/pin", {"folder": str(tmp_path / "older"), "on": True}, False)
    home = views.home(codoh)
    # an old chat beyond the phone's list is there once it's pinned
    assert [c["id"] for c in home["chats"][:2]] == ["c39", "c0"] and home["chats"][0]["pinned"]
    assert [f["name"] for f in home["folders"]] == ["older", "new", "old"]
    assert home["pulse"] != before  # the phone hears of it
    with pytest.raises(LookupError):
        views.post(codoh, "/api/codoh/pin", {"folder": "C:/elsewhere", "on": True}, False)


def test_pinning_twice_and_taking_off(tmp_path):
    layout = LayoutStore(tmp_path)
    assert pins.pin(layout, "chats", "a") and pins.pin(layout, "chats", "b")
    assert not pins.pin(layout, "chats", "a")
    assert pins.pinned(layout, "chats") == ["a", "b"]
    assert pins.pin(layout, "chats", "a", False) and pins.pin(layout, "chats", "b", False)
    assert layout.places() == {}
    assert not pins.pin(layout, "chats", "", True)


def test_your_own_order_of_projects(tmp_path):
    codoh = Codoh(tmp_path)
    new, old, older = (str(tmp_path / n) for n in ("new", "old", "older"))
    codoh.layout.save("projects", {"zones": {"pinned": [old], "rest": [older, "gone"]}})
    assert [f["path"] for f in views.home(codoh)["folders"]] == [old, new, older]
    pins.pin(codoh.layout, "projects", old, False)  # back on top of your order
    zones = codoh.layout.place("projects")["zones"]
    assert zones == {"pinned": [], "rest": [old, older, "gone"]}
