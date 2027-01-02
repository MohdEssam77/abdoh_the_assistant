"""Your pages on Home: cards of a page or one part of it, by voice, and live parts that are brought
up to date when Home is looked at (abdoh/pages/home.py, live.glance, self_layout.py)."""

import threading
from datetime import timedelta

import pytest
from test_pages_live import World, wait_for

from abdoh.pages import home, words
from abdoh.self_layout import SelfLayout
from abdoh_core.layout import LayoutStore


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def news(world, **more):
    return world.store.make({"title": "News", "blocks": [
        {"type": "heading", "text": "Today"},
        {"type": "live", "title": "Headlines", "ask": "the news", "every": "hour", **more},
        {"type": "list", "title": "To read", "items": [{"text": "The long one"}]}]})  # fmt: skip


def place(tmp_path):
    return LayoutStore.of(tmp_path).place("home.cards")


def shown(tmp_path):
    return place(tmp_path).get("zones", {}).get("shown", [])


def test_a_page_or_a_part_goes_on_home_by_asking(world, tmp_path):
    page = news(world)
    whole = f"page:{page['id']}"
    part = f"{whole}/{page['blocks'][1]['id']}"
    assert home.read(part) == (page["id"], page["blocks"][1]["id"]) and not home.read("lamps")
    assert world.live.act("home | News") == (True, "") and shown(tmp_path) == [whole]
    assert world.live.act("home | my news | headlines | tall") == (True, "")
    assert shown(tmp_path) == [whole, part]
    assert place(tmp_path)["options"] == {f"size:{part}": "tall"}
    assert world.live.act("home | News | Today | on")[0]  # a heading: what's under it
    assert shown(tmp_path) == [whole, part]
    assert world.live.act("home | News | short")[0]  # the empty part was left out
    assert place(tmp_path)["options"][f"size:{whole}"] == "short"
    assert world.live.act("home | News | headlines | off")[0] and shown(tmp_path) == [whole]
    assert world.live.act("home | News | headlines | off") == (False, "Headlines isn't on Home.")
    assert world.live.act("home | News | | sideways")[0] is False
    assert world.live.act("home | News | | off") == (True, "")
    assert not shown(tmp_path) and not place(tmp_path).get("options")


def test_taking_a_page_off_home_leaves_the_others(world, tmp_path):
    SelfLayout(tmp_path).do("show | home.cards | Clock")
    page = news(world)
    other = world.store.make({"title": "Goals"})
    for line in ("News | whole page | tall", "News | headlines", "News | to read", "Goals | all"):
        assert world.live.act(f"home | {line}")[0]
    told = world.live.index()
    assert "- News [live, list] (on Home: the whole page, Headlines, To read)" in told
    assert world.live.act("home | News | off")[0]  # only that card
    assert "(on Home: Headlines, To read)" in world.live.index()
    assert world.live.act("home | News | whole page | off")[0]  # now those are meant
    assert shown(tmp_path) == ["clock", f"page:{other['id']}"]
    assert world.live.act("home | News")[0] and world.live.act("home | News | to read")[0]
    assert world.live.act("home | News | everything | off")[0]
    assert shown(tmp_path) == ["clock", f"page:{other['id']}"]
    assert world.store.has(page["id"])


def test_your_pages_are_found_among_the_cards_by_voice(world, tmp_path):
    page = news(world)
    part = f"page:{page['id']}/{page['blocks'][1]['id']}"
    mine = SelfLayout(tmp_path, {"home.pages": lambda: home.cards(tmp_path, world.store)})
    assert mine.do("show | home.cards | News") == (True, "")
    assert shown(tmp_path) == [f"page:{page['id']}"]
    assert mine.do("show | home.cards | Clock") == (True, "")
    assert mine.do("move | home.cards | News | after Clock") == (True, "")
    assert world.live.act("home | News | headlines")[0]
    assert mine.do("move | home.cards | Headlines | first") == (True, "")
    assert mine.do("rename | home.cards | Headlines | What's new") == (True, "")
    assert mine.do("width | home.cards | wide") == (True, "")
    assert mine.do("hide | home.cards | Clock") == (True, "")
    assert mine.do("move | home.cards | Clock | first") == (True, "")  # it's shown there then
    assert shown(tmp_path)[0] == "clock"
    assert mine.do("move | home.cards | Clock | after What's new") == (True, "")
    assert shown(tmp_path) == [part, "clock", f"page:{page['id']}"]
    world.store.delete(page["id"])  # its cards wait for it to come back
    assert mine.do("hide | home.cards | Clock") == (True, "")
    assert shown(tmp_path) == [part, f"page:{page['id']}"]
    assert mine.do("hidden") == (True, "Nothing is hidden.")


def test_your_cards_stay_when_abdoh_may_not_read_your_pages(world, tmp_path):
    page = news(world)
    assert world.live.act("home | News")[0]
    mine = SelfLayout(tmp_path, {"home.pages": lambda: home.cards(tmp_path, None)})
    assert mine.do("show | home.cards | Clock") == (True, "")
    assert shown(tmp_path) == [f"page:{page['id']}", "clock"]
    assert mine.do("hide | home.cards | News")[0] is False  # it doesn't know what that is


def test_a_page_put_away_isnt_put_on_home(world, tmp_path):
    page = news(world)
    world.desk.change(page["id"], [{"op": "page", "set": {"put_away": True}}])
    done, said = world.live.act("home | News")
    assert not done and "put away" in said and not shown(tmp_path)


def test_done_words_for_home():
    assert words.done_words("home | News | | on") == "put “News” on Home"
    assert words.done_words("home | News | headlines | off") == "took “headlines” off Home"
    assert words.done_words("home | News | off") == "took “News” off Home"
    assert words.done_words("home | News | whole page | tall") == (
        "changed how tall “News” is on Home"
    )


def test_two_at_once_keep_both_cards(world, tmp_path):
    pages = [world.store.make({"title": f"Page {n}"}) for n in range(12)]
    jobs = [threading.Thread(target=home.put, args=(tmp_path, p, None, "on")) for p in pages]
    for job in jobs:
        job.start()
    for job in jobs:
        job.join()
    assert sorted(shown(tmp_path)) == sorted(f"page:{p['id']}" for p in pages)


def test_home_brings_live_parts_up_to_date_once_in_a_while(world):
    page = news(world)
    cards = [[page["id"], ""]]

    def live():
        return world.store.get(page["id"])["blocks"][1]

    assert world.desk.glance(cards)["ready"]
    wait_for(lambda: live().get("at"))
    world.desk.glance(cards)
    world.at += timedelta(minutes=59)
    world.desk.glance(cards)
    assert len(world.asked) == 1
    world.at += timedelta(minutes=2)
    world.answers = [RuntimeError("the limit")]
    world.desk.glance(cards)
    wait_for(lambda: live().get("error"))
    wait_for(lambda: not world.live.busy(page["id"]))
    assert live()["text"] == "Nothing new."  # what it said before stays
    world.desk.glance(cards)
    world.desk.glance(cards)
    assert len(world.asked) == 2  # not again and again while it can't


def test_each_time_i_open_it_is_once_an_hour_on_home(world):
    page = news(world, every="open")
    world.desk.glance([[page["id"], page["blocks"][1]["id"]]])
    wait_for(lambda: world.store.get(page["id"])["blocks"][1].get("at"))
    wait_for(lambda: not world.live.busy(page["id"]))
    world.at += timedelta(minutes=30)
    world.desk.glance([[page["id"], page["blocks"][1]["id"]]])
    assert len(world.asked) == 1
    world.desk.glance([[page["id"], page["blocks"][2]["id"]], ["p0", ""]])  # another part, none
    assert len(world.asked) == 1
    for odd in (None, "x", [1], [["p"]], [[None, None]]):
        assert world.desk.glance(odd)["ok"]


def test_before_the_ai_is_there_home_asks_again(world):
    ask, world.live._ask = world.live._ask, None
    page = news(world)
    assert world.desk.glance([[page["id"], ""]]) == {"ok": True, "ready": False}
    assert not world.store.get(page["id"])["blocks"][1].get("error")  # no "No AI" left on it
    world.live._ask = ask


def test_a_question_changed_while_its_answered_is_asked_again(world):
    page = news(world)
    at, go, real = page["blocks"][1]["id"], threading.Event(), world.ask

    def slow(prompt):
        go.wait(5)
        return real(prompt)

    world.live._ask, world.answers = slow, ["Old answer.", "New answer."]
    world.desk.refresh(page["id"], at)
    world.desk.change(page["id"], [{"op": "set", "block": at, "set": {"ask": "the sport"}}])
    go.set()
    wait_for(lambda: world.store.get(page["id"])["blocks"][1].get("text") == "New answer.")
    assert "the sport" in world.asked[1]


def test_a_page_written_anew_keeps_its_parts_on_home(world):
    page = news(world)
    text = "## Today\n```live Headlines {every day}\nthe news in German\n```\nSomething new\n"
    assert world.live.writing("News", text, True) == ""
    after = world.store.get(page["id"])["blocks"]
    assert [b["id"] for b in after[:2]] == [b["id"] for b in page["blocks"][:2]]
    assert len({b["id"] for b in after}) == len(after) == 3
