"""Today's chat is still there after Abdoh is quit and opened again (day_chat.py)."""

import json
import time
from datetime import date

import pytest
from test_daemon import StubRouter, make_daemon

from abdoh.commands.registry import CommandRegistry
from abdoh.config import Config
from abdoh.conversations import CHAT, FOLDER, Conversations
from abdoh.day_chat import CARD_MARK, MAIL_MARK, DayChat, cards, load, texts
from abdoh.events import Bus
from abdoh.phone.hub import PhoneHub
from abdoh.pictures import Picture, Pictures
from abdoh.router import Router
from abdoh.ui.api import AppApi, UiState

DAY = date(2026, 12, 23)


@pytest.fixture
def cfg(tmp_path):
    return Config(app_dir=tmp_path)


def talk(cfg, *events, today=lambda: DAY):
    """An Abdoh that was open for these events, then quit."""
    bus = Bus(ui_attached=False)
    chat = DayChat(cfg, bus, today=today)
    chat.start()
    for kind, value in events:
        bus.emit(kind, value)
    chat.close()
    return chat


SAID = [
    ("history", "You: how fool is my disk?"),
    ("history_replace", "You: how full is my disk?"),
    ("status", "Thinking..."),
    ("chat_card", {"id": 4, "text": "## Disk"}),
    ("history", "Abdoh: Mostly Docker."),
    ("chat_card", {"id": 4, "text": "## Disk\n91 GB"}),
    ("history", "You (phone): thanks"),
]
KEPT = ["You: how full is my disk?", f"{CARD_MARK}4\x00## Disk\n91 GB",
        "Abdoh: Mostly Docker.", "You (phone): thanks"]  # fmt: skip


def test_the_chat_is_there_again_and_goes_on(cfg):
    """It was empty after every restart, though the same words were kept for a week."""
    talk(cfg, *SAID)
    assert load(cfg, DAY) == KEPT
    state = UiState(today=lambda: DAY, lines=load(cfg, DAY))
    assert state.snapshot()["history"] == KEPT  # in the window ...
    assert state.drain() == []
    hub = PhoneHub(Bus(), today=lambda: DAY, lines=texts(load(cfg, DAY)))
    assert hub.state()["history"] == [KEPT[0], *KEPT[2:]]  # ... and on the phone
    assert hub.state()["first_line"] == 0
    hub.take("history", "You: and?")
    assert hub.state()["history"][-2:] == ["You (phone): thanks", "You: and?"]
    talk(cfg, ("history", "Abdoh: Anything else?"))  # opened again, and quit again
    assert load(cfg, DAY) == [*KEPT, "Abdoh: Anything else?"]


def test_a_new_day_starts_empty(cfg):
    days = [DAY]
    chat = talk(cfg, *SAID, today=lambda: days[0])
    assert load(cfg, date(2026, 12, 24)) == []
    days[0] = date(2026, 12, 24)
    chat.on_event("history", "You: good morning")  # it was left open
    chat.close()
    assert load(cfg, days[0]) == ["You: good morning"]


def test_nothing_is_kept_when_keeping_is_off(cfg, tmp_path):
    talk(cfg, *SAID)
    cfg.keep_conversations = False
    assert load(cfg, DAY) == []
    talk(cfg, ("history", "You: a secret"))
    assert not (tmp_path / FOLDER / CHAT).exists()
    cfg.keep_conversations, cfg.memory = True, False
    talk(cfg, ("history", "You: a secret"))
    assert not (tmp_path / FOLDER / CHAT).exists()


def test_an_emails_words_stay_in_the_mailbox(cfg, tmp_path):
    shown = {"key": "m1", "id": "9", "from": "Lina", "subject": "Dinner", "text": "At eight?",
             "attachments": [{"name": "menu.pdf", "index": 0}]}  # fmt: skip
    talk(cfg, ("mail_view", shown))
    assert "At eight?" not in (tmp_path / FOLDER / CHAT).read_text(encoding="utf-8")
    state = UiState(today=lambda: DAY, lines=load(cfg, DAY))
    (line,) = state.snapshot()["history"]
    card = json.loads(line.removeprefix(f"{MAIL_MARK}m1\x00"))
    assert (card["from"], card["subject"], card["attachments"]) == ("Lina", "Dinner", [])
    # The page asks for its words, gets none and says to ask Abdoh for it again
    assert card["html"] and AppApi(Bus(), state, cfg).mail_page("m1") == ""


def test_a_broken_or_foreign_file_is_an_empty_chat(cfg, tmp_path):
    (tmp_path / FOLDER).mkdir()
    for text in ("", "{", "[]", '{"day": "2026-12-23"}', '{"day": "2026-12-23", "lines": 5}'):
        (tmp_path / FOLDER / CHAT).write_text(text, encoding="utf-8")
        assert load(cfg, DAY) == []
    assert Conversations(tmp_path / FOLDER).days_kept() == []


def test_a_burst_of_lines_is_written_once_a_moment_later(cfg, tmp_path):
    chat = DayChat(cfg, Bus(ui_attached=False), today=lambda: DAY)
    chat.SAVE_AFTER = 0.05
    chat.on_event("history", "You: hi")
    timer = chat._timer
    chat.on_event("history", "Abdoh: Hello.")
    assert chat._timer is timer
    for _ in range(300):
        if load(cfg, DAY):
            break
        time.sleep(0.01)
    assert load(cfg, DAY) == ["You: hi", "Abdoh: Hello."] and chat._timer is None


def test_deleting_the_conversations_deletes_the_chat(cfg, tmp_path):
    talk(cfg, *SAID)
    Conversations(tmp_path / FOLDER).forget_all()
    assert load(cfg, DAY) == []
    talk(cfg, *SAID)
    talk(cfg, ("chat_clear", None))  # today's was deleted while Abdoh runs
    assert not (tmp_path / FOLDER / CHAT).exists()


def test_a_new_card_never_takes_the_place_of_an_old_one(cfg, tmp_path):
    """The cards were counted from 1 at every start."""
    path = tmp_path / "commands.yaml"
    path.write_text("[]", encoding="utf-8")
    router = Router(cfg, CommandRegistry(path))
    assert next(router._cards) > 1_700_000_000


def test_the_daemon_keeps_it_and_shows_its_pictures_again(cfg, tmp_path, monkeypatch):
    (tmp_path / "board").mkdir()
    found = Picture(tmp_path / "board" / "a.png", "image/png", "Photo: Ann", "A pizza")
    found.path.write_bytes(b"png")
    store = Pictures(tmp_path / "board")
    monkeypatch.setattr(store, "_find", lambda what: found)
    store.find("pizza")
    monkeypatch.setattr(Pictures, "find", lambda self, what: pytest.fail("no new search"))
    text = "## Food\n[picture: pizza]\n[picture: pasta]"
    monkeypatch.setattr("abdoh.conversations.today", lambda: DAY)
    talk(cfg, ("chat_card", {"id": 7, "text": text}))
    assert cards(load(cfg)) == [text]

    bus, shown = Bus(ui_attached=False), []
    bus.listen(lambda kind, value: shown.append(value) if kind == "board_picture" else None)
    daemon = make_daemon(StubRouter([]), bus=bus, cfg=cfg)
    daemon._start_chat()
    for _ in range(300):
        if len(shown) == 2:
            break
        time.sleep(0.01)
    assert (shown[0]["what"], shown[0]["credit"]) == ("pizza", "Photo: Ann")
    assert shown[0]["ok"] and shown[0]["src"].startswith("data:image/png;base64,")
    assert shown[1] == {"what": "pasta", "ok": False, "error": "A picture: pasta"}
    bus.emit("history", "You: thanks")
    daemon.stop()
    assert load(cfg)[1:] == ["You: thanks"]
