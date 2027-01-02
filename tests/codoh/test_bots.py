"""News in a team's chat, and chats that other programs start (codoh/engine/bots.py)."""

import io
import json
import time
import urllib.error

import pytest

from codoh.engine import bots
from codoh.engine.bots import Bots, sign
from tests.codoh._helpers import codoh_world, items_of  # noqa: F401

SLACK = "https://hooks.slack.com/services/T00/B00/SECRET1234"
DISCORD = "https://discord.com/api/webhooks/123/TOKEN-5678"
TOKEN = "123456:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"


class Net:
    """What was sent where; `answers`: by a part of the address."""

    def __init__(self, **answers):
        self.sent, self.answers = [], answers

    def __call__(self, request, timeout):
        self.sent.append((request.full_url, json.loads(request.data)))
        answer = next((a for part, a in self.answers.items() if part in request.full_url), {})
        if isinstance(answer, int):
            raise urllib.error.HTTPError(request.full_url, answer, "no", {}, None)
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(json.dumps(answer).encode())


def team(tmp_path, net=None, manager=None, **patch):
    made = Bots(manager, tmp_path, opener=net or Net())
    assert made.save(patch or {"slack": SLACK})["ok"]
    return made


def test_addresses_are_kept_locked_and_never_shown(tmp_path):
    made = team(tmp_path, slack=SLACK, discord=DISCORD, telegram=TOKEN, telegram_chat="-100123")
    shown = made.shown()
    assert shown["slack"] is True and shown["telegram"] is True
    assert "SECRET" not in str(shown) and "AAAA" not in str(shown)
    assert made.path.name == "bots.bin" and b"SECRET" not in made.path.read_bytes()
    again = Bots(None, tmp_path)
    assert again.shown() == shown
    assert again.save({"slack": ""})["slack"] is False


@pytest.mark.parametrize("patch", [
    {"slack": "http://hooks.slack.com/services/x"}, {"slack": "file:///c:/x"},
    {"discord": "https://discord.com.evil.example/api/webhooks/1/a"}, {"telegram": "nope"},
    {"telegram_chat": "my group"},
])  # fmt: skip
def test_only_real_addresses(tmp_path, patch):
    made = Bots(None, tmp_path)
    assert not made.save(patch)["ok"] and not made.path.exists()


def test_a_damaged_file_is_said_and_kept(tmp_path):
    (tmp_path / "bots.bin").write_bytes(b"not ours")
    made = Bots(None, tmp_path)
    assert not made.shown()["ok"] and not made.save({"slack": SLACK})["ok"]
    made.tell("done", "A", "b", "c")
    assert made.knock({}, b"{}")[0] == 404
    assert (tmp_path / "bots.bin").read_bytes() == b"not ours"


def test_news_goes_to_each_place_without_mentions(tmp_path):
    net = Net()
    made = team(tmp_path, net, slack=SLACK, discord=DISCORD, telegram=TOKEN, telegram_chat="-1")
    made.tell("done", "Fix <!channel>", "shop", "Done & @everyone " + "x" * 900)
    made._news.join()
    sent = dict(net.sent)
    assert len(sent) == 3
    assert "&lt;!channel&gt;" in sent[SLACK]["text"] and "Done &amp;" in sent[SLACK]["text"]
    assert sent[DISCORD]["allowed_mentions"] == {"parse": []}
    assert len(sent[DISCORD]["embeds"][0]["description"]) < 420


def test_what_you_dont_want_isnt_sent(tmp_path):
    net = Net()
    made = team(tmp_path, net, slack=SLACK, done=False)
    made.tell("done", "A", "b", "c")
    made.tell("error", "A", "b", "c")
    made.tell("waiting", "A", "b", "c")
    made._news.join()
    assert len(net.sent) == 1 and net.sent[0][1]["text"].startswith("*✋")


def test_an_error_never_has_the_token(tmp_path):
    net = Net(telegram=404, slack=OSError(f"no way to {SLACK}"))
    made = team(tmp_path, net, slack=SLACK, telegram=TOKEN, telegram_chat="-1")
    res = made.test()
    assert not res["ok"] and "Telegram" in res["error"] and "Slack" in res["error"]
    assert "AAAA" not in res["error"] and "SECRET" not in res["error"]


def test_finding_the_telegram_chat(tmp_path):
    update = {"message": {"chat": {"id": -42, "title": "Shop team"}}}
    made = Bots(None, tmp_path, opener=Net(getUpdates={"ok": True, "result": [update]}))
    assert made.find_telegram(TOKEN) == {"ok": True, "chat": "-42", "name": "Shop team"}
    empty = Bots(None, tmp_path, opener=Net(getUpdates={"ok": True, "result": []}))
    assert "Write something" in empty.find_telegram(TOKEN)["error"]


# ----- from a real chat -----


def test_a_chat_tells_the_team_when_done_and_when_it_waits(world):  # noqa: F811
    told = []
    world.codoh.bots.tell = lambda *args: told.append(args)
    cid = world.new_chat()
    world.codoh.send(cid, "Fix it")
    agent = world.engines[-1]
    agent.on_event({"type": "approval", "id": "r1", "tool": "Bash",
                    "input": {"command": "pytest"}})  # fmt: skip
    assert told[-1][0] == "waiting" and "run a command" in told[-1][3]
    agent.on_event({"type": "text", "delta": "All good."})
    agent.on_event({"type": "done"})
    assert told[-1][0] == "done" and told[-1][2] == world.project.name
    assert "All good" in told[-1][3] and len(told) == 2
    world.codoh.send(cid, "Again")
    agent.on_event({"type": "done", "error": "No network."})
    assert told[-1][0] == "error" and "No network" in told[-1][3]


@pytest.mark.parametrize("how", ["seen", "muted", "stopped"])
def test_when_the_team_hears_nothing(world, how):  # noqa: F811
    codoh, told = world.codoh, []
    codoh.bots.tell = lambda *args: told.append(args)
    cid = world.new_chat()
    codoh.seen = lambda chat_id: how == "seen"
    codoh._chat(cid).data["muted"] = how == "muted"
    codoh.send(cid, "Fix it")
    world.engines[-1].on_event({"type": "text", "delta": "ok"})
    world.engines[-1].on_event({"type": "done", "stopped": how == "stopped"})
    assert told == []


# ----- other programs -----


def ask(made, key, asked, *, stamp=None, body=None):
    body = json.dumps(asked).encode() if body is None else body
    stamp = str(int(time.time())) if stamp is None else str(stamp)
    headers = {"x-codoh-timestamp": stamp, "x-codoh-signature": sign(key, stamp, body)}
    return made.knock(headers, body)


@pytest.fixture
def door(world, tmp_path):  # noqa: F811
    made = world.codoh.bots
    world.codoh.store.add_folder(world.project)
    return made, made.save({"hook": True})["key"], world


def test_a_signed_request_starts_a_chat_once(door):
    made, key, world = door
    status, done = ask(made, key, {"project": world.project.name, "prompt": "Find out why",
                                   "title": "CI failed"}, stamp=int(time.time()))  # fmt: skip
    assert status == 200 and done["ok"]
    chat = world.codoh.chat(done["chat_id"])["chat"]
    assert chat["title"] == "CI failed" and chat["mode"] == "ask"
    body, stamp = b'{"project": "x", "prompt": "y"}', str(int(time.time()))
    assert ask(made, key, None, stamp=stamp, body=body)[0] == 400
    assert ask(made, key, None, stamp=stamp, body=body)[0] == 409  # the same one again


def test_the_key_is_shown_once_and_gone_when_its_off(door):
    made, key, world = door
    assert len(key) == 64 and "key" not in made.shown() and "key" not in made.save({"done": True})
    made.save({"hook": False})
    assert ask(made, key, {})[0] == 404
    assert made.save({"hook": True})["key"] != key


def test_whats_wrong_or_old_isnt_taken(door):
    made, key, world = door
    good = {"project": world.project.name, "prompt": "Hi"}
    before = len(world.codoh.state()["chats"])
    assert ask(made, "0" * 64, good)[0] == 401
    assert made.knock({}, b"{}")[0] == 401
    assert ask(made, key, good, stamp=int(time.time()) - bots.FRESH - 5)[0] == 401
    assert ask(made, key, good, stamp="²")[0] == 401
    assert made.knock({"x-codoh-signature": "é"}, b"{}")[0] == 401
    assert ask(made, key, None, body=b"x" * (bots.MAX_BODY + 1))[0] == 413
    assert ask(made, key, None, body=b"[]")[0] == 400
    assert len(world.codoh.state()["chats"]) == before


@pytest.mark.parametrize("more", [
    {"mode": "full"}, {"mode": "odd"}, {"prompt": ""}, {"project": "C:/Windows"}, {"project": ""},
    {"prompt": "use {{secret:KEY}}"}, {"prompt": "/goal x --verify \"rm -rf .\""},
])  # fmt: skip
def test_what_it_may_never_do(door, more):
    made, key, world = door
    asked = {"project": str(world.project), "prompt": "Hi", **more}
    before = len(world.codoh.state()["chats"])
    assert ask(made, key, asked)[0] == 400
    assert len(world.codoh.state()["chats"]) == before


def test_two_projects_with_one_name(door, tmp_path):
    made, key, world = door
    twin = tmp_path / "other" / world.project.name
    twin.mkdir(parents=True)
    world.codoh.store.add_folder(twin)
    assert ask(made, key, {"project": world.project.name, "prompt": "Hi"})[0] == 400
    assert ask(made, key, {"project": str(twin), "prompt": "Hi"})[0] == 200
