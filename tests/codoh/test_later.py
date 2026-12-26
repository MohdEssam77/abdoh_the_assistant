"""Messages for later (ABDOH_EPIC_27.md): they go at their time, once, or ask when it's over."""

import pytest

from abdoh_core.ai import health
from codoh.phone import views
from tests.codoh._helpers import codoh_world, items_of  # noqa: F401
from tests.codoh.test_trash import talked

HOUR = 3600.0


class Sleep:
    """A computer that sleeps after half an hour."""

    def __init__(self):
        self.after, self.plans = 1800, []

    def sleep_after(self):
        return self.after

    def Power(self, why):  # noqa: N802
        return self

    def plan(self, hold, seconds):
        self.plans.append((hold, seconds))


@pytest.fixture
def later(world):  # noqa: F811
    world.sleep = world.codoh.later._sleep = Sleep()
    world.cid = talked(world)
    world.said = lambda: [i["text"] for i in items_of(world.codoh, world.cid, "user")]
    world.waits = lambda: world.codoh.chat(world.cid, look=False)["later"]
    world.at = lambda hours: world.clock() + hours * HOUR

    def pass_by(hours):
        world.clock.now += hours * HOUR
        world.codoh.go_on_due()

    world.pass_by = pass_by
    return world


def test_it_goes_at_its_time_and_only_once(later):
    codoh, cid = later.codoh, later.cid
    assert codoh.send_later(cid, "Then the tests", later.at(2))["ok"]
    assert codoh.send_later(cid, "And the docs", later.at(1))["ok"]
    assert [x["text"] for x in later.waits()] == ["And the docs", "Then the tests"]
    row = codoh.state()["chats"][0]
    assert row["later_at"] == later.at(1) and not row.get("waiting")
    later.pass_by(0.5)
    assert later.said() == ["hello"]
    later.pass_by(0.51)
    codoh.go_on_due()
    assert later.said() == ["hello", "And the docs"]
    later.engines[-1].on_event({"type": "done"})
    later.pass_by(1)
    assert later.said()[-1] == "Then the tests" and later.waits() == []
    assert codoh.state()["chats"][0]["later_at"] == 0


def test_while_the_chat_works_it_goes_after_the_reply(later):
    codoh, cid = later.codoh, later.cid
    codoh.send_later(cid, "Next one", later.at(1))
    codoh.send(cid, "A long task")
    later.pass_by(1.01)
    assert codoh.chat(cid, look=False)["queued"] == ["Next one"] and later.waits() == []
    later.engines[-1].on_event({"type": "done"})
    assert later.said()[-1] == "Next one"


def test_too_late_asks_first_also_after_a_restart(later):
    codoh, cid = later.codoh, later.cid
    codoh.send_later(cid, "Deploy it", later.at(1))
    codoh.close_all()
    later.clock.now += 5 * HOUR
    later.codoh = codoh = later.make_manager()
    codoh.later._sleep = later.sleep
    codoh.go_on_due()
    codoh.go_on_due()
    assert later.said() == ["hello"] and later.waits()[0]["missed"]
    assert codoh.state()["chats"][0]["waiting"]
    entry = later.waits()[0]["id"]
    assert codoh.later_do(cid, entry, "now")["ok"]
    assert later.said()[-1] == "Deploy it" and not codoh.state()["chats"][0].get("later_at")
    assert not codoh.later_do(cid, entry, "now")["ok"]


def test_change_drop_and_undo(later):
    codoh, cid = later.codoh, later.cid
    entry = codoh.send_later(cid, "Deploy", later.at(1))["id"]
    assert codoh.later_do(cid, entry, "at", later.at(3))["ok"]
    assert codoh.later_do(cid, entry, "text", "Deploy it")["ok"]
    assert (later.waits()[0]["at"], later.waits()[0]["text"]) == (later.at(3), "Deploy it")
    for wrong in (("at", later.at(-1)), ("at", later.at(24 * 400)), ("text", " "), ("fly", 1)):
        assert not codoh.later_do(cid, entry, *wrong)["ok"], wrong
    gone = codoh.later_do(cid, entry, "drop")
    assert later.waits() == []
    assert codoh.undelete(gone["undo"])["ok"] and later.waits()[0]["text"] == "Deploy it"
    assert not codoh.send_later(cid, "  ", later.at(1))["ok"]
    assert not codoh.send_later(cid, "x", later.at(-1))["ok"]


def test_one_that_cant_go_stays_and_says_why(later, monkeypatch):
    codoh, cid = later.codoh, later.cid
    codoh.send_later(cid, "Deploy it", later.at(1))
    monkeypatch.setattr(codoh, "send", lambda *a, **k: {"ok": False, "error": "No folder."})
    later.pass_by(1.01)
    assert later.waits()[0]["missed"] and later.waits()[0]["why"] == "No folder."


def test_it_may_change_files_for_this_one_only(later):
    codoh, cid = later.codoh, later.cid
    entry = codoh.send_later(cid, "Fix it", later.at(1))["id"]
    codoh.later_do(cid, entry, "auto", True)
    mode = lambda: codoh.store.load(cid)["mode"]  # noqa: E731
    assert mode() == "ask"
    later.pass_by(1.01)
    assert later.said()[-1] == "Fix it" and mode() == "auto_edit"
    codoh.go_on_due()
    assert mode() == "auto_edit"  # it still works
    later.engines[-1].on_event({"type": "done"})
    codoh.send(cid, "Something else")
    assert mode() == "ask" and later.engines[-1].settings["mode"] == "ask"
    # what you choose meanwhile stays
    later.engines[-1].on_event({"type": "done"})
    codoh.later_do(cid, codoh.send_later(cid, "Again", later.at(1))["id"], "auto", True)
    later.pass_by(1.01)
    codoh.configure(cid, {"mode": "plan"})
    later.engines[-1].on_event({"type": "done"})
    codoh.go_on_due()
    assert mode() == "plan"


def test_the_computer_is_only_woken_when_asked(later):
    codoh, cid, plans = later.codoh, later.cid, later.sleep.plans
    entry = codoh.send_later(cid, "Night work", later.at(2))["id"]
    assert later.waits()[0]["sleeps"]
    codoh.go_on_due()
    assert plans == []
    codoh.later_do(cid, entry, "wake", True)
    codoh.go_on_due()
    assert plans[-1] == (False, 2 * HOUR)
    later.pass_by(2.001)
    assert plans[-1] == (True, None) and later.said()[-1] == "Night work"  # awake while it works
    later.engines[-1].on_event({"type": "done"})
    codoh.go_on_due()
    assert plans[-1] == (False, None)
    codoh.send_later(cid, "Soon", later.at(0.2))
    assert not later.waits()[0]["sleeps"]


def test_the_limits_reset_the_archive_and_the_phone(later):
    codoh, cid = later.codoh, later.cid
    assert codoh.later_times(cid) == {"ok": True, "reset": 0}
    codoh.send(cid, "more")
    used_up = {"type": "done", "limit": True, "error": "Used up.", "resets_at": later.at(3)}
    later.engines[-1].on_event(used_up)
    assert codoh.later_times(cid)["reset"] == later.at(3) + 60
    health.clear_all()
    card = items_of(codoh, cid, "wait")[-1]
    assert card["state"] == "waiting" and codoh.go_on(cid, "off")["ok"]
    data = {"id": cid, "text": "Later on", "at": later.at(1)}
    assert views.post(codoh, "/api/codoh/later", data, False)["ok"]
    assert "later" in codoh.archive(cid)["error"]
    codoh._chats.clear()
    assert "later" in codoh.archive(cid)["error"]
    entry = later.waits()[0]["id"]
    done = views.post(codoh, "/api/codoh/later", {"id": cid, "entry": entry, "op": "drop"}, False)
    assert done["ok"] and codoh.archive(cid)["ok"]
    assert codoh.send_later(cid, "Back again", later.at(1))["ok"]
    assert codoh.state()["archived"] == {} and views.home(codoh)["chats"][0]["later_at"]
