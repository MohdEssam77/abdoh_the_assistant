"""My pages: what a page is, how it's kept, and what the AI may do with it (abdoh/pages)."""

import json
from datetime import date, datetime

import pytest

from abdoh.pages import digest, markup, model, starters, words
from abdoh.pages.model import PageError
from abdoh.pages.store import ABDOH, Pages

TODAY = date(2027, 1, 6)  # a Wednesday


class Clock:
    def __init__(self, at=None):
        self.at = at or datetime(2027, 1, 6, 9, 0)

    def today(self):
        return self.at.date()

    def now(self):
        return self.at


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def pages(tmp_path, clock):
    return Pages(tmp_path / "pages", clock.today, clock.now)


GOALS = """icon: 🎯
# Work
- [ ] Call Sam !high @2027-01-06 10:00
- [ ] Write the report @2027-01-04
- [x] Pay rent (every month)
# Reading
```goals Books
Read 24 books | 3 / 24 books | by 2027-12-31
```
```habits Daily
🧘 Meditate | 7 a week | 2027-01-04 2027-01-05
```
```table Costs
columns: text; number sum €; check
| What | Cost | Paid |
|---|---|---|
| Tent | 120 | |
| Food | 12,50 | x |
```
```board Plan
# To do
- Logo | ask Sam
# Doing
# Done
```"""


def made(pages, text=GOALS, title="Goals"):
    return pages.make(markup.page_from(text, title))


def block(page, kind):
    return next(b for b in page["blocks"] if b["type"] == kind)


# ----- the model -----


@pytest.mark.parametrize(
    "said, is_",
    [("12", 12), ("12,50", 12.5), ("1,250", 1250), ("1.250,75", 1250.75), ("€ 30", 30),
     ("-4.5 kg", -4.5), ("1 000", 1000), ("no", None), (True, None), (None, None),
     (float("nan"), None), ("0,125", 0.125)],
)  # fmt: skip
def test_numbers_are_read_as_people_write_them(said, is_):
    assert model.number(said) == is_


def test_what_isnt_known_is_left_out_and_what_cant_be_is_refused():
    page = model.clean_page(
        {"title": " A \n page ", "colour": "ugly", "evil": 1, "blocks": [
            {"type": "list", "title": "x", "onclick": "bad", "items": [
                {"text": "Milk", "due": "2027-13-40", "prio": "HIGH", "x": 1}]}]})  # fmt: skip
    assert page["title"] == "A page" and "colour" not in page and "evil" not in page
    assert page["blocks"][0]["items"][0].keys() == {"id", "text", "prio"}
    with pytest.raises(PageError):
        model.clean_page({"blocks": [{"type": "script"}]})
    with pytest.raises(PageError):
        model.clean_block({"type": "app", "html": "x" * (model.MAX_APP + 1)})
    assert model.url("javascript:alert(1)") is None
    assert model.url("example.com/a") == "https://example.com/a"


def test_every_id_on_a_page_is_its_own():
    raw = {"id": "b1", "type": "list", "items": [{"id": "i1", "text": "a"}]}
    page = model.clean_page({"blocks": [raw, raw]}, keep_ids=True)
    ids = [t["id"] for t in model._with_ids(page["blocks"])]
    assert len(set(ids)) == 4


def test_a_copy_keeps_cells_and_cards_in_their_columns(pages):
    page = made(pages)
    pages.change(page["id"], [{"op": "copy", "block": block(page, "table")["id"]},
                              {"op": "copy", "block": block(page, "board")["id"]}])  # fmt: skip
    now = pages.get(page["id"])
    for kind in ("table", "board"):
        one, two = [b for b in now["blocks"] if b["type"] == kind]
        assert one["id"] != two["id"] and markup._block(one) == markup._block(two)


@pytest.mark.parametrize("kind", ["board", "table", "text", "goals", "callout", "habits"])
def test_a_list_turned_into_something_else_keeps_its_words(pages, kind):
    page = made(pages)
    where = block(page, "list")["id"]
    pages.change(page["id"], [{"op": "turn", "block": where, "type": kind}])
    now = model.block_of(pages.get(page["id"]), where)
    assert now["type"] == kind and "Call Sam" in markup._block(now)
    pages.change(page["id"], [{"op": "turn", "block": where, "type": "list"}])
    back = model.block_of(pages.get(page["id"]), where)
    assert [i["text"] for i in back["items"]][0] == "Call Sam"


def test_two_changes_at_once_are_both_kept(pages):
    page = made(pages)
    todo = block(page, "list")
    first, second = todo["items"][:2]
    for item, text in ((first, "Call Sam now"), (second, "The report")):  # from the same look
        pages.change(page["id"], [{"op": "item.set", "block": todo["id"], "item": item["id"],
                                   "set": {"text": text}}])  # fmt: skip
    texts = [i["text"] for i in block(pages.get(page["id"]), "list")["items"]]
    assert texts[:2] == ["Call Sam now", "The report"]


def test_all_steps_or_none(pages):
    page = made(pages)
    todo = block(page, "list")
    with pytest.raises(PageError):
        pages.change(page["id"], [{"op": "remove", "block": todo["id"]},
                                  {"op": "remove", "block": "gone1"}])  # fmt: skip
    assert pages.get(page["id"]) == page


def test_a_column_that_becomes_a_number_reads_what_was_there(pages):
    page = made(pages, "| A | B |\n|---|---|\n| x | 12 € |\n| y | none |")
    table = page["blocks"][0]
    column = table["columns"][1]["id"]
    pages.change(page["id"], [{"op": "column.set", "block": table["id"], "column": column,
                               "set": {"kind": "number"}}])  # fmt: skip
    rows = pages.get(page["id"])["blocks"][0]["items"]
    assert rows[0]["cells"][column] == 12 and column not in rows[1]["cells"]


def test_cards_of_a_removed_column_go_to_the_first(pages):
    page = made(pages)
    board = block(page, "board")
    pages.change(page["id"], [{"op": "column.remove", "block": board["id"],
                               "column": board["columns"][0]["id"]}])  # fmt: skip
    now = block(pages.get(page["id"]), "board")
    assert now["items"][0]["column"] == now["columns"][0]["id"]


# ----- what comes again -----


@pytest.mark.parametrize(
    "repeat, due, done, next_day, back, next_due",
    [("daily", None, "2027-01-06", "2027-01-07", True, None),
     ("weekly", None, "2027-01-06", "2027-01-08", False, None),
     ("weekly", None, "2027-01-06", "2027-01-11", True, None),
     ("monthly", None, "2027-01-31", "2027-02-01", True, None),
     ("weekdays", None, "2027-01-08", "2027-01-09", False, None),
     ("weekly", "2027-01-06", "2027-01-06", "2027-01-07", True, "2027-01-13"),
     ("weekly", "2027-01-08T10:00", "2027-01-06", "2027-01-07", False, "2027-01-08T10:00"),
     ("monthly", "2027-01-31", "2027-01-31", "2027-02-01", True, "2027-02-28"),
     ("yearly", "2024-02-29", "2027-01-06", "2027-01-07", True, "2027-02-28")],
)  # fmt: skip
def test_what_repeats_comes_back_when_its_time(repeat, due, done, next_day, back, next_due):
    item = {"id": "i1", "text": "x", "repeat": repeat, "done": True, "done_at": f"{done}T10:00"}
    if due:
        item["due"] = due
    page = {"blocks": [{"id": "b1", "type": "list", "items": [item]}]}
    assert not model.fresh(page, date.fromisoformat(done)) or due == "2024-02-29"
    assert model.fresh(page, date.fromisoformat(next_day)) is back
    assert bool(item.get("done")) is not back and item.get("due") == next_due


def test_a_ticked_repeating_one_is_back_the_next_morning(pages, clock):
    page = made(pages, "- [ ] Water plants (every day)")
    todo = page["blocks"][0]
    pages.change(page["id"], [{"op": "item.set", "block": todo["id"],
                               "item": todo["items"][0]["id"], "set": {"done": True}}])  # fmt: skip
    assert pages.get(page["id"])["blocks"][0]["items"][0]["done"]
    clock.at = datetime(2027, 1, 7, 7, 0)
    assert "done" not in pages.get(page["id"])["blocks"][0]["items"][0]


# ----- keeping them -----


def test_pages_are_there_after_a_restart_in_your_order(tmp_path, pages, clock):
    a, b, c = (made(pages, title=t) for t in "abc")
    pages.arrange([b["id"], a["id"]])
    again = Pages(tmp_path / "pages", clock.today, clock.now)
    assert [p["title"] for p in again.all()] == ["b", "a", "c"]
    assert again.get(c["id"]) == c


def test_a_broken_file_loses_only_itself_and_is_kept_aside(tmp_path, pages, clock):
    kept = made(pages, title="kept")
    (tmp_path / "pages" / "pbroken1.json").write_text("{not json", encoding="utf-8")
    again = Pages(tmp_path / "pages", clock.today, clock.now)
    assert [p["id"] for p in again.all()] == [kept["id"]]
    assert list((tmp_path / "pages").glob("pbroken1.json.damaged-*"))


def test_undo_and_redo(pages):
    page = made(pages)
    pages.change(page["id"], [{"op": "page", "set": {"title": "One"}}])
    pages.change(page["id"], [{"op": "add", "block": {"type": "divider"}}])
    assert pages.undo(page["id"])["rev"] == 4
    assert len(pages.get(page["id"])["blocks"]) == len(page["blocks"])
    pages.undo(page["id"])
    assert pages.get(page["id"])["title"] == "Goals"
    with pytest.raises(PageError):
        pages.undo(page["id"])
    pages.redo(page["id"])
    pages.redo(page["id"])
    now = pages.get(page["id"])
    assert now["title"] == "One" and now["blocks"][-1]["type"] == "divider"


def test_typing_is_one_step(pages):
    page = made(pages)
    for title in ("N", "Ne", "New"):
        pages.change(page["id"], [{"op": "page", "set": {"title": title}}])
    pages.undo(page["id"])
    assert pages.get(page["id"])["title"] == "Goals"


def test_undo_leaves_what_an_app_keeps(pages):
    page = made(pages, "```app Game\n<b>hi</b>\n```")
    app = page["blocks"][0]["id"]
    pages.change(page["id"], [{"op": "page", "set": {"title": "Play"}}])
    pages.change(page["id"], [{"op": "set", "block": app, "set": {"state": {"score": 9}}}])
    pages.undo(page["id"])
    now = pages.get(page["id"])
    assert now["title"] == "Goals" and now["blocks"][0]["state"] == {"score": 9}


def test_what_it_was_before_abdoh_changed_it_is_kept(pages):
    page = made(pages)
    pages.put(page["id"], markup.page_from("Something else", "Goals"), ABDOH)
    versions = pages.versions(page["id"])
    assert len(versions) == 1 and versions[0]["parts"] == len(page["blocks"])
    pages.back_to(page["id"], versions[0]["rev"])
    assert pages.get(page["id"])["blocks"] == page["blocks"]


def test_a_deleted_page_comes_back_to_its_place(pages, clock):
    ids = [made(pages, title=t)["id"] for t in "abc"]
    pages.delete(ids[1])
    assert not pages.has(ids[1]) and pages.deleted()[0]["title"] == "b"
    pages.restore(ids[1])
    assert [p["title"] for p in pages.all()] == ["c", "b", "a"] and not pages.deleted()
    pages.delete(ids[1])
    clock.at = datetime(2027, 2, 6, 9, 0)
    assert not pages.deleted()
    for bad in ("../order", "gone", ""):
        with pytest.raises(PageError):
            pages.restore(bad)


def test_pictures(pages):
    name = pages.add_picture(b"\x89PNG\r\n\x1a\nrest")
    assert pages.picture(name) == (b"\x89PNG\r\n\x1a\nrest", "image/png")
    with pytest.raises(PageError):
        pages.add_picture(b"<svg onload=alert(1)>")
    with pytest.raises(PageError):
        pages.picture("../order.json")


def test_a_backup_brings_pages_back_once(tmp_path, pages, clock):
    page = made(pages)
    saved = json.loads(json.dumps(pages.backup()))
    assert pages.put_back(saved) == 0
    other = Pages(tmp_path / "other", clock.today, clock.now)
    assert other.put_back(saved) == 1 and other.get(page["id"])["blocks"] == page["blocks"]


# ----- as the AI reads and writes it -----


def test_what_abdoh_reads_is_what_it_can_write():
    for name, *_ in starters.STARTERS:
        text = markup.to_text(starters.page(name, TODAY))
        assert markup.to_text(markup.page_from(text, "x")) == text, name
    text = markup.to_text(markup.page_from(GOALS, "x"))
    assert markup.to_text(markup.page_from(text, "x")) == text
    assert "Call Sam !high @2027-01-06 10:00" in text and "3 / 24 books" in text
    assert "| Food | 12.5 | x |" in text


def test_a_half_written_page_never_fails():
    for end in range(len(GOALS)):
        model.clean_page(markup.parse(GOALS[:end]), lenient=True)


def test_code_stays_text_and_inner_fences_dont_end_an_app():
    page = markup.page_from("```python\nprint(1)\n```\nafter", "x")
    assert [b["type"] for b in page["blocks"]] == ["text"]
    html = "<script>const t = `\n```\n`;</script>"
    block = model.clean_block({"type": "app", "html": html})
    again = markup.page_from(markup._block(block), "x")
    assert again["blocks"][0]["html"] == html


# ----- what the AI does -----


def say(pages, line):
    return words.do(pages, line)


def test_the_ai_ticks_sets_adds_moves_and_removes(pages):
    page = made(pages)
    got = lambda: pages.get(page["id"])  # noqa: E731
    assert say(pages, "tick | goals | call sam") == (True, "")
    assert block(got(), "list")["items"][0]["done"]
    assert say(pages, "set | Goals | read 24 books | now: +1") == (True, "")
    assert say(pages, "set | my goals | 24 books | progress: +2; by: 2027-11-30") == (True, "")
    goal = block(got(), "goals")["items"][0]
    assert goal["now"] == 6 and goal["by"] == "2027-11-30"
    assert say(pages, "tick | Goals | meditate") == (True, "")
    assert block(got(), "habits")["items"][0]["days"][-1] == TODAY.isoformat()
    assert say(pages, "add | Goals | Work | - [ ] Buy milk @2027-01-07") == (True, "")
    assert block(got(), "list")["items"][-1]["text"] == "Buy milk"
    assert say(pages, "add | Goals | Costs | Stove | 40 € | x") == (True, "")
    row = block(got(), "table")["items"][-1]["cells"]
    assert list(row.values()) == ["Stove", 40, True]
    assert say(pages, "set | Goals | tent | Cost: 99; paid: yes") == (True, "")
    assert list(block(got(), "table")["items"][0]["cells"].values()) == ["Tent", 99, True]
    assert say(pages, "move | Goals | logo | Doing") == (True, "")
    board = block(got(), "board")
    assert board["items"][0]["column"] == board["columns"][1]["id"]
    assert say(pages, "add | Goals | Doing | - Write copy | soon") == (True, "")
    assert block(got(), "board")["items"][-1]["column"] == board["columns"][1]["id"]
    assert say(pages, "add | Goals | Books | Run 100 km | 0 / 100 km") == (True, "")
    assert block(got(), "goals")["items"][-1]["target"] == 100
    assert say(pages, "remove | Goals | done ones") == (True, "")
    assert [i["text"] for i in block(got(), "list")["items"]] == ["Write the report", "Buy milk"]
    assert say(pages, "remove | Goals | Costs") == (True, "")
    assert not [b for b in got()["blocks"] if b["type"] == "table"]
    assert say(pages, "style | Goals | title: Big goals; colour: blue; font: serif") == (True, "")
    assert (got()["title"], got()["colour"], got()["font"]) == ("Big goals", "blue", "serif")
    assert say(pages, "undo | Big goals") == (True, "")
    assert got()["title"] == "Goals"


def test_an_undo_that_cant_be_saved_isnt_lost(pages, monkeypatch):
    from abdoh.pages import store

    page = made(pages)
    pages.change(page["id"], [{"op": "page", "set": {"title": "New"}}])
    real = store.write_atomic

    def full(*a, **kw):
        raise OSError("the disk is full")

    monkeypatch.setattr(store, "write_atomic", full)
    with pytest.raises(OSError):
        pages.undo(page["id"])
    assert pages.get(page["id"])["title"] == "New"
    monkeypatch.setattr(store, "write_atomic", real)
    pages.undo(page["id"])
    assert pages.get(page["id"])["title"] == "Goals"
    monkeypatch.setattr(store, "write_atomic", full)
    with pytest.raises(OSError):
        pages.redo(page["id"])
    monkeypatch.setattr(store, "write_atomic", real)
    pages.redo(page["id"])
    assert pages.get(page["id"])["title"] == "New"


def test_a_tables_column_is_understood_however_its_said():
    """The real AI wrote "column: Cost: 640": the guide's own word for it, kept literally."""
    from abdoh.pages import words

    block = markup.parse_blocks(
        "```table\ncolumns: text; number; check\n| Name | Cost | Paid |\n|---|---|---|\n"
        "| Tent | | |\n```"
    )[0]
    block = model.clean_block(block)
    for said, is_ in (
        ("column: Cost: 640; Paid: yes", {"Cost": "640", "Paid": "yes"}),
        ("column: Cost; value: 640", {"Cost": "640"}),
        ("Cost column: 640", {"Cost": "640"}),
        ("column Cost = 640", {"Cost": "640"}),
    ):
        assert words._by_column(block, words._pairs(said)) == is_, said
    with pytest.raises(model.PageError):
        words._by_column(block, {"column": "Cost"})


def test_a_column_thats_added_up_holds_numbers():
    """The real AI wrote "sum €" and left out "number": the total stayed empty."""
    table = "```table\ncolumns: text; {}\n| Name | Cost |\n|---|---|\n| Tent | {} |\n```"
    for kinds, cell, kind in (
        ("sum €", "40", "number"), ("sum €", "", "number"), ("€", "40", "number"),
        ("sum", "not yet", None), ("count", "40", None),
    ):  # fmt: skip
        block = markup.parse_blocks(table.format(kinds, cell))[0]
        assert block["columns"][1].get("kind") == kind, (kinds, cell)


def test_what_abdoh_did_silently_reads_well():
    from abdoh.daemon import _what_was_done

    acts = [("page", "tick | Move | Book"), ("page", "set | Move | Movers | Cost: 640")]
    assert _what_was_done(acts) == "Done: changed your page “Move”."
    assert _what_was_done([("page", "close")]) == "Done: closed the page."


@pytest.mark.parametrize(
    "line, said",
    [("tick | Nothing | x", "There's no page called Nothing."),
     ("tick | Goals | fly to the moon", "I can't find “fly to the moon” on Goals."),
     ("style | Goals | colour: ugly", "ugly isn't a colour a page can have."),
     ("style | Goals | private: no",
      "Only you can make a page private, with its menu in my window."),
     ("set | Goals | call sam | due: whenever", "whenever doesn't work as due there."),
     ("explode | Goals", "I can't do that with a page.")],
)  # fmt: skip
def test_the_ai_hears_why_it_couldnt(pages, line, said):
    page = made(pages)
    assert say(pages, line) == (False, said)
    assert pages.get(page["id"]) == page


def test_two_that_fit_are_asked_about(pages):
    made(pages, "- [ ] Call Sam\n- [ ] Call Anna", "To-do")
    done, why = say(pages, "tick | To-do | call")
    assert not done and "Call Sam" in why and "Call Anna" in why


def test_a_private_page_stays_private(pages):
    page = made(pages, "- [ ] secret thing", "Diary")
    pages.change(page["id"], [{"op": "page", "set": {"private": True}}])
    assert not say(pages, "read | Diary")[0] and not say(pages, "tick | Diary | secret thing")[0]
    with pytest.raises(PageError):
        words.look(pages, "read | Diary", TODAY)
    assert "secret" not in words.index(pages.all()) + words.look(pages, "make | x", TODAY)
    assert "secret" not in words.note(pages.all(), "my diary secret thing", TODAY, page["id"])
    assert not digest.coming(pages.all(), TODAY)


def test_only_what_matters_goes_with_a_message(pages):
    goals = made(pages)
    made(pages, "- [ ] Passport\n- [ ] Tickets to Lisbon", "Trip")
    note = lambda said, **k: words.note(pages.all(), said, TODAY, **k)  # noqa: E731
    assert note("what's the weather like?") == "" and note("play some jazz") == ""
    assert "Read 24 books" in note("I just finished reading another book")
    assert "Lisbon" in note("what's left for the trip?")
    assert "Call Sam" in note("what do I have to do today? any tasks?")
    given = {}
    assert "Call Sam" in note("x", open_id=goals["id"], given=given)
    second = note("tick the first one", open_id=goals["id"], given=given)
    assert "open in Abdoh's window" in second and "Call Sam" not in second  # it knows it already
    say(pages, "tick | Goals | call sam")
    assert "[x] Call Sam" in note("and now?", open_id=goals["id"], given=given)


# ----- cards, what's ahead, and what rings -----


def test_a_card_shows_what_matters_first(pages):
    page = pages.get(made(pages)["id"])
    card = digest.card(page, TODAY)
    assert (card["left"], card["done"], card["late"], card["today"]) == (3, 1, 1, 1)
    assert [p["text"] for p in card["peek"][:2]] == ["Call Sam", "Write the report"]
    assert card["ring"] == pytest.approx(3 / 24)
    assert digest.words(page, TODAY) == "3 open (1 late, 1 today), 1 done"


def test_goals_that_go_down_and_pace():
    goal = {"start": 90, "now": 86, "target": 80, "since": "2027-01-01", "by": "2027-01-11"}
    assert digest.share(goal) == pytest.approx(0.4)
    assert digest.pace(goal, TODAY) == pytest.approx(0.5)
    assert digest.streak({"days": ["2027-01-03", "2027-01-04", "2027-01-05"]}, TODAY) == 3


def test_whats_ahead_and_what_rings(pages):
    made(pages)
    ahead = digest.coming(pages.all(), TODAY)
    assert (TODAY, "10:00 Call Sam (on their page Goals)") in ahead
    rings = digest.ringing(pages.all(), datetime(2027, 1, 6, 9, 59), datetime(2027, 1, 6, 10, 0))
    assert [r["text"] for r in rings] == ["Call Sam"]
    later = digest.ringing(pages.all(), datetime(2027, 1, 6, 10, 0), datetime(2027, 1, 6, 10, 5))
    assert not later


def test_every_ready_made_page_is_whole(pages):
    for choice in starters.choices(TODAY):
        page = pages.make(starters.page(choice["id"], TODAY))
        assert page["blocks"] and page["icon"] == choice["icon"]
        assert "{" not in choice["title"] and digest.card(page, TODAY)["parts"]
    assert starters.page("blank", TODAY)["blocks"] == []
