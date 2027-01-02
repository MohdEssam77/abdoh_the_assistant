"""Part of check_pages.py: "My pages" (ABDOH_EPIC_29.md) does what it says, in a real browser."""

import asyncio
import contextlib
import sys
import tempfile
from pathlib import Path

from check_arranging import fresh

OPEN = """async (title) => {
  for (let n = 0; n < 200 && !document.querySelector(".mp-card"); n += 1)
    await new Promise((r) => setTimeout(r, 20));
  [...document.querySelectorAll(".mp-card .mp-open")]
    .find((b) => b.textContent.startsWith(title)).click();
  for (let n = 0; n < 200 && !document.querySelector(".pv-parts .pb"); n += 1)
    await new Promise((r) => setTimeout(r, 20));
}"""
# a page as the demo keeps it: what was saved, not what's drawn
TEXTS = "(t) => DemoPages.page(t).blocks.find((b) => b.type === 'list').items.map((i) => i.text)"
KEPT = "(t) => DemoPages.page(t)"


async def pages(browser, at, found, query="", **more):
    context, page = await fresh(
        browser, f"{at['abdoh']}?demo{query}", found, "Abdoh", (1200, 1300), **more
    )
    await page.evaluate("showPage('pages')")
    await page.locator(".mp-box").wait_for()
    return context, page


def row(page, text: str):
    return page.locator(".pv .pp-row", has_text=text)


async def check_page_writing(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Typing in a page: Enter, Enter in the middle, Backspace, words like "@tomorrow", a paste of
    several lines, undo and redo. What's drawn is what's kept."""
    found: list[str] = []
    async with gate:
        context, page = await pages(browser, at, found)
        await page.evaluate(OPEN, "This week")

        async def kept(expected: list[str], what: str) -> None:
            await page.wait_for_timeout(60)
            await page.wait_for_function("!document.querySelector('.pv-state.on') || "
                                         "document.querySelector('.pv-state').textContent === "
                                         "'Saved'")  # fmt: skip
            now = await page.evaluate(TEXTS, "This week")
            drawn = await page.locator(".pv .pb-list").first.locator(".pp-text").all_inner_texts()
            if now != expected:
                found.append(f"My pages: {what}: kept {now}")
            if drawn != now:
                found.append(f"My pages: {what}: drawn {drawn}, kept {now}")

        start = await page.evaluate(TEXTS, "This week")
        await row(page, "Call the dentist").locator(".pp-text").click()
        await page.keyboard.press("End")
        await page.keyboard.press("Enter")
        await page.keyboard.type("Write to Sam !high @tomorrow 9 every week", delay=4)
        await page.keyboard.press("Enter")
        await page.keyboard.type("And one more")
        now = [*start[:2], "Write to Sam", "And one more", *start[2:]]
        await kept(now, "two new to-dos")
        sam = await page.evaluate(f"({KEPT})('This week').blocks[0].items[2]")
        if sam.get("prio") != "high" or sam.get("repeat") != "weekly" or "T09:00" not in sam["due"]:
            found.append(f"My pages: !high @tomorrow 9 every week became {sam}")
        for _ in "one more":
            await page.keyboard.press("ArrowLeft")
        await page.keyboard.press("Enter")  # in the middle of the words
        now[3:4] = ["And", "one more"]
        await kept(now, "Enter in the middle")
        await page.keyboard.press("End")
        for _ in "one more ":
            await page.keyboard.press("Backspace")  # the last one takes the empty line away
        now.pop(4)
        await kept(now, "Backspace in an empty one")
        if await page.evaluate("document.activeElement.textContent") != "And":
            found.append("My pages: after Backspace the cursor isn't in the one above")
        await page.evaluate("""() => {
          const data = new DataTransfer();
          data.setData("text/plain", "- first\\n- [ ] second\\n3. third");
          document.activeElement.dispatchEvent(new ClipboardEvent("paste",
            { clipboardData: data, bubbles: true, cancelable: true }));
        }""")
        now[3:4] = ["And first", "second", "third"]
        await kept(now, "a paste of three lines")
        await page.keyboard.press("Control+z")
        await page.wait_for_timeout(150)
        now[3:6] = ["And"]
        await kept(now, "undo")
        await page.keyboard.press("Control+Shift+z")
        await page.locator(".pv-scroll").focus()
        await page.keyboard.press("Control+Shift+z")
        await page.wait_for_timeout(150)
        now[3:4] = ["And first", "second", "third"]
        await kept(now, "redo")
        await page.locator(".pv-title").click()  # its name, and what's typed right before leaving
        await page.keyboard.press("End")
        await page.keyboard.type(" and the next")
        await page.keyboard.press("Escape")
        await page.keyboard.press("Escape")
        await page.wait_for_timeout(250)
        if await page.locator(".pg-layer").count():
            found.append("My pages: Esc twice doesn't lead back to the cards")
        if not await page.locator(".mp-card", has_text="This week and the next").count():
            found.append("My pages: a name typed right before leaving is lost")
        await context.close()
    return found


async def check_page_together(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Abdoh changes a page while you type in it: both stay. When saving fails, it says so and
    shows what's really kept; what comes late never draws over something newer."""
    found: list[str] = []
    async with gate:
        context, page = await pages(browser, at, found)
        await page.evaluate(OPEN, "This week")
        await row(page, "Water the plants").locator(".pp-text").click()
        await page.keyboard.press("End")
        await page.keyboard.type(" and th", delay=5)
        await page.evaluate("""() => { const b = DemoPages.page("This week").blocks;
          DemoPages.outside("This week", [
            { op: "item.add", block: b[0].id, item: { id: "iabdoh00001", text: "From Abdoh" } },
            { op: "item.add", block: b[1].id, item: { id: "iabdoh00002", text: "Here too" } },
          ]); }""")
        await page.keyboard.type("e trees", delay=30)
        await page.wait_for_timeout(900)
        texts = await page.evaluate(TEXTS, "This week")
        if "Water the plants and the trees" not in texts or "From Abdoh" not in texts:
            found.append(f"My pages: typing while Abdoh changes the page: kept {texts}")
        if await page.evaluate("document.activeElement.textContent") != texts[2]:
            found.append("My pages: the cursor is lost when Abdoh changes the page")
        for words in ("From Abdoh", "Here too"):
            if not await row(page, words).count():
                found.append(f"My pages: “{words}” from Abdoh isn't drawn")
        # words of more than one line, being written
        await page.locator(".pb-callout .pp-prose").click()
        await page.keyboard.type(" Mine.", delay=5)
        await page.wait_for_timeout(600)
        await page.evaluate("""() => { const b = DemoPages.page("This week").blocks;
          DemoPages.outside("This week", [{ op: "set", block: b[3].id, set: { colour: "red" } }]);
        }""")
        await page.wait_for_timeout(200)
        await page.keyboard.type(" Still mine.", delay=5)
        await page.keyboard.press("Escape")
        await page.wait_for_timeout(300)
        block = await page.evaluate(f"({KEPT})('This week').blocks[3]")
        if not block["text"].endswith("Mine. Still mine.") or block.get("colour") != "red":
            found.append(f"My pages: a text changed from two sides became {block}")
        # the disk is full
        await page.evaluate("DemoPages.broken = true")
        await row(page, "Call the dentist").locator(".pp-tick").click()
        await page.wait_for_timeout(300)
        if await row(page, "Call the dentist").locator(".pp-tick.on").count():
            found.append("My pages: a tick that wasn't saved stays")
        if not await page.locator(".toast.bad").count():
            found.append("My pages: it doesn't say that saving failed")
        await page.evaluate("DemoPages.broken = false")
        # slow answers: three ticks in a row, then another page right away
        await page.evaluate("DemoPages.slow = 120")
        for text in ("Call the dentist", "Water the plants", "Groceries"):
            await row(page, text).locator(".pp-tick").click()
        await page.evaluate("MyPages.list().then((all) => MyPages.open(all[2].id))")
        await page.wait_for_timeout(1500)
        done = await page.evaluate(f"({KEPT})('This week').blocks[0].items.filter((i) => i.done)")
        if len(done) != 5:
            found.append(f"My pages: of three quick ticks {len(done) - 2} were kept")
        title = await page.locator(".pv-title").inner_text()
        if title != "Trip to Lisbon":
            found.append(f"My pages: the other page isn't there, but “{title}”")
        # a page Abdoh was writing that couldn't be kept doesn't stay half-written
        await page.evaluate("""DemoPages.push("page_draft", { title: "Trip", show: true,
          where: "window", page: { title: "Trip", blocks: [] } })""")
        await page.locator(".pv.writing").wait_for()
        await page.evaluate(
            'DemoPages.push("page_draft", { title: "Trip", over: true, where: "window" })'
        )
        await page.locator(".pg-layer").wait_for(state="detached")
        await context.close()
    return found


async def check_page_moving(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Dragging: a to-do into another list, a card to another column, a part, a page's card. Letting
    go is no click; Esc puts it back. The keyboard moves things, too."""
    found: list[str] = []
    async with gate:
        context, page = await pages(browser, at, found)

        async def drag(one, other, where: float = 0.25, drop: bool = True) -> None:
            await one.scroll_into_view_if_needed()
            await one.hover()
            a, b = await one.bounding_box(), await other.bounding_box()
            x, y = a["x"] + a["width"] / 2, a["y"] + a["height"] / 2
            await page.mouse.move(x, y)
            await page.mouse.down()
            await page.mouse.move(x + 8, y + 8)
            to = (b["x"] + min(b["width"] / 2, 90), b["y"] + b["height"] * where)
            await page.mouse.move(*to, steps=6)
            await page.wait_for_timeout(60)
            if drop:
                await page.mouse.up()
            else:
                await page.keyboard.press("Escape")
                await page.mouse.up()
            await page.wait_for_timeout(200)

        ids = "[...document.querySelectorAll('.mp-card')].map((c) => c.dataset.id)"
        await page.locator(".mp-card").first.wait_for()
        before = await page.evaluate(ids)
        cards = page.locator(".mp-card")
        await drag(cards.nth(3).locator(".mp-face"), cards.nth(2))
        after = await page.evaluate(ids)
        if after == before or sorted(after) != sorted(before):
            found.append(f"My pages: dragging a card: {before} became {after}")
        if await page.locator(".pg-layer").count():
            found.append("My pages: letting a card go opens it")
            await page.keyboard.press("Escape")

        await page.evaluate(OPEN, "This week")
        lists = (
            "DemoPages.page('This week').blocks.slice(0, 2).map((b) => b.items.map((i) => i.text))"
        )
        await drag(row(page, "Groceries").locator(".pp-grip"), row(page, "Fix the shelf"))
        first, second = await page.evaluate(lists)
        if "Groceries for the weekend" in first or second[1] != "Groceries for the weekend":
            found.append(f"My pages: a to-do dragged to the other list: {first}, {second}")
        if await page.locator(".pm").count():
            found.append("My pages: letting a to-do go opens its menu")
        await drag(row(page, "Groceries").locator(".pp-grip"), row(page, "Call the"), drop=False)
        if await page.evaluate(lists) != [first, second]:
            found.append("My pages: Esc while dragging moves it all the same")
        if await page.locator(".pv-ghost, .pv-mark, .pv-dragging").count():
            found.append("My pages: something stays after dragging")
        kinds = "DemoPages.page('This week').blocks.map((b) => b.type).join(' ')"
        await page.locator(".pb-callout").hover()
        await drag(page.locator(".pb-callout .pb-grip"), page.locator(".pb-list").first, 0.1)
        if (now := await page.evaluate(kinds)) != "callout list list calendar":
            found.append(f"My pages: a part dragged to the top: {now}")
        await page.locator(".pb-callout .pp-prose").focus()
        await page.keyboard.press("Alt+Shift+ArrowDown")
        await page.wait_for_timeout(150)
        if (now := await page.evaluate(kinds)) != "list callout list calendar":
            found.append(f"My pages: Alt+Shift+Down on a part: {now}")
        await page.evaluate("""MyPages.list().then((all) =>
          MyPages.open(all.find((c) => c.title === "The new website").id))""")
        await page.locator(".pp-board").wait_for()
        await drag(page.locator(".pp-card", has_text="Write the about page"),
                   page.locator(".pp-column-cards").nth(2), 0.9)  # fmt: skip
        board = await page.evaluate("DemoPages.page('The new website').blocks[0]")
        card = next(i for i in board["items"] if i["text"] == "Write the about page")
        if card["column"] != board["columns"][2]["id"]:
            found.append("My pages: a card dragged to Done isn't there")
        await context.close()
    return found


async def check_page_parts(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Every kind of part can be added to an empty page, used, turned, coloured and deleted."""
    found: list[str] = []
    async with gate:
        context, page = await pages(browser, at, found)
        await page.locator(".mp-idea", has_text="An empty page").click()
        await page.locator(".pv-empty").wait_for()
        order = await page.evaluate("PageParts.ORDER")
        labels = await page.evaluate("""PageParts.ORDER.map((n) => { const [t, m] = n.split("+");
          return (m ? PageParts.EXTRA[m] : PageParts.KINDS[t]).label; })""")
        await page.locator(".pv-quick-one", has_text="Everything").click()
        for at_, label in enumerate(labels):
            if at_:
                await page.locator(".pv-end").click()
            await page.locator(".pm-find").fill(label)
            await page.locator(".pm-row b", has_text=label).filter(
                has_text=label).first.click()  # fmt: skip
            await page.wait_for_timeout(40)
            await page.evaluate("document.activeElement.blur()")
        await page.wait_for_timeout(300)
        kept = await page.evaluate("DemoPages.page('New page').blocks.map((b) => b.type)")
        if kept != [name.split("+")[0] for name in order]:
            found.append(f"My pages: every part once: {kept}")
        words = await page.locator(".pv").inner_text()
        for bad in ("undefined", "NaN", "null"):
            if bad in words:
                found.append(f"My pages: “{bad}” on a page with every part, still empty")
        # a goal: counted up, over its end, and a table that adds up
        goal = page.locator(".pb-goals")
        await goal.locator(".pp-text").click()
        await page.keyboard.type("Read")
        await goal.locator(".pp-chip", has_text="How much?").click()
        await page.locator('.pm-field input[aria-label="How much"]').fill("2")
        await page.locator('.pm-field input[aria-label="Of what"]').fill("books")
        await page.locator(".pm .btn.primary").click()
        for _ in range(3):
            await goal.locator(".pp-key.main").click()
        await page.wait_for_timeout(200)
        said = " ".join((await goal.inner_text()).split())
        if "3 / 2 books" not in said or "Reached" not in said:
            found.append(f"My pages: a goal counted past its end says “{said}”")
        table = page.locator(".pb-table")
        await table.locator(".pp-th-add button").click()
        await page.locator('.pm-field input[aria-label="Name"]').fill("Cost")
        await page.locator(".pm-field select").select_option("number")
        await page.locator(".pm .btn.primary").click()
        await table.locator("td.number .pp-cell").first.click()
        await page.keyboard.type("1.250,50")
        await page.keyboard.press("Enter")  # the next row
        await page.keyboard.type("49,5")
        await page.keyboard.press("Escape")
        await table.locator("th.number").hover()
        await table.locator("th.number .pp-column").click()
        await page.locator(".pm-row", has_text="Under it").click()
        await page.locator(".pm-row", has_text="Sum").click()
        await page.wait_for_timeout(200)
        if "1,300" not in await table.locator("tfoot").inner_text():
            found.append(f"My pages: the sum is {await table.locator('tfoot').inner_text()}")
        await table.locator(".pb-title").click()
        await page.keyboard.type("Costs")
        await page.keyboard.press("Escape")
        await page.locator(".pb-chart .btn", has_text="Choose what").click()
        await page.locator(".pm-row", has_text="Costs").click()
        await page.locator(".pb-chart svg[role=img]").wait_for()
        # into something else, a colour, away and back
        await page.locator(".pb-list").first.hover()
        await page.locator(".pb-list .pb-grip").first.click()
        await page.locator(".pm-row", has_text="Turn into").click()
        await page.locator(".pm-row", has_text="Board").click()
        await page.wait_for_timeout(200)
        if await page.evaluate("DemoPages.page('New page').blocks[0].type") != "board":
            found.append("My pages: a list doesn't turn into a board")
        await page.locator(".pb-goals").hover()
        await page.locator(".pb-goals .pb-grip").click()
        await page.locator('.pm-colour[title="red"]').click()
        await page.wait_for_timeout(150)
        if not await page.locator(".pb-goals.coloured").count():
            found.append("My pages: a part doesn't get its colour")
        await page.locator(".pb-goals").hover()
        await page.locator(".pb-goals .pb-grip").click()
        await page.locator(".pm-row.danger", has_text="Delete").click()
        await page.locator(".toast button", has_text="Undo").click()
        await page.wait_for_timeout(250)
        if "3 / 2" not in await page.locator(".pv").inner_text():
            found.append("My pages: a deleted part doesn't come back with Undo")
        await context.close()
    return found


async def check_page_cards(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """The cards: tick on one, search, tags, delete and bring back, the one that's private; a page
    Abdoh writes grows before your eyes; leaving while it's written doesn't bring it back."""
    found: list[str] = []
    async with gate:
        context, page = await pages(browser, at, found)
        card = page.locator(".mp-card", has_text="This week")
        await card.locator(".pp-tick").first.click()
        await page.wait_for_timeout(350)
        if "late" in await card.inner_text() or await page.locator(".pg-layer").count():
            found.append("My pages: a tick on a card doesn't count, or opens the page")
        if "1 late" in await page.locator(".mp-today").inner_text():
            found.append("My pages: what was ticked on a card is still due")
        search = page.locator(".mp-cards .search input")
        await search.fill("alfama")
        await page.wait_for_timeout(350)
        names = await page.locator(".mp-card .mp-open b").all_inner_texts()
        if names != ["Trip to Lisbon"]:
            found.append(f"My pages: “alfama” finds {names}")
        await search.fill("")
        await page.wait_for_timeout(350)
        if "river" in await page.locator("#page-pages").inner_text():
            found.append("My pages: a card shows what's on a private page")
        await page.locator(".mp-tag", has_text="work").click()
        if await page.locator(".mp-card").count() != 1:
            found.append("My pages: a tag shows other pages, too")
        await page.locator(".mp-tag", has_text="work").click()
        budget = page.locator(".mp-card", has_text="Budget")
        await budget.locator("footer .pp-key").click()
        await page.locator(".pm-row.danger").click()
        await budget.wait_for(state="detached")
        await page.locator(".toast button", has_text="Undo").click()
        await budget.wait_for()
        # Abdoh writes one
        await page.locator("#mp-ask").fill("My plants")
        await page.keyboard.press("Enter")
        await page.locator(".mp-wait b").wait_for()
        await page.locator(".pv.writing .pb-list").wait_for()
        if await page.locator(".pv.writing [contenteditable]").count():
            found.append("My pages: a page can be changed while it's being written")
        await page.locator(".pv:not(.writing) .pv-title", has_text="Plants").wait_for()
        if not await page.locator(".pv [contenteditable]").count():
            found.append("My pages: a page Abdoh made can't be changed")
        await page.locator(".pa textarea").fill("Add feed the fern")
        await page.keyboard.press("Enter")
        await row(page, "Feed the fern").wait_for()
        await page.locator(".pa-said", has_text="on the list").wait_for()
        await page.locator(".pv-back").click()
        if await page.locator("#mp-ask").input_value():
            found.append("My pages: what you asked for is still in the box")
        await page.locator("#mp-ask").fill("My second plants")
        await page.keyboard.press("Enter")
        await page.locator(".pv.writing .pb").first.wait_for()
        await page.locator(".pv-back").click()
        await page.locator(".mp-card", has_text="Second plants").wait_for()
        await page.wait_for_timeout(500)
        if await page.locator(".pg-layer").count():
            found.append("My pages: a page you left while it was written opens again")
        await page.evaluate("showPage('home')")
        if not await page.locator(".chat-page", has_text="Second plants").count():
            found.append("Home: the conversation doesn't show the page Abdoh made")
        await page.locator(".chat-page", has_text="Second plants").locator(
            ".chat-page-open").click()  # fmt: skip
        await page.locator(".pv-title", has_text="Second plants").wait_for()
        # the PDF takes the styles as the browser writes them: a shorthand it can't write is lost
        lost = await page.evaluate("""() => [...document.styleSheets]
          .filter((s) => (s.href || "").includes("/pages.css"))
          .flatMap((s) => [...s.cssRules]).filter((r) => r.selectorText && /: ;/.test(r.cssText))
          .map((r) => r.selectorText)""")
        if lost:
            found.append(f"My pages: the PDF would lose the look of {lost}")
        await context.close()
    return found


async def check_page_look(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A ready-made page is looked at before it's yours: a click shows it, nothing on it can be
    changed, its little app runs, and only "Add this page" makes it one of your pages."""
    found: list[str] = []
    async with gate:
        for query in ("", "=empty"):  # from the button, and from "No pages yet"
            last, name = ("week", "My week") if query else ("trip", "A trip")
            context, page = await pages(browser, at, found, query)
            count = "call('pages', 'all').then((got) => got.cards.length)"
            before = await page.evaluate(count)
            if not query:
                await page.locator(".mp-idea", has_text="Ready-made ones").click()
            await page.locator('.mp-starter[data-starter="habits"]').first.click()
            sight = page.locator(".mp-look .pv")
            await sight.locator(".pb").first.wait_for()
            if await page.evaluate(count) != before or await page.locator(".pg-layer").count():
                found.append("My pages: a click on a ready-made page adds it at once")
            if await sight.locator("[contenteditable], .pb-side, .pp-add, .pa").count():
                found.append("My pages: a ready-made page can be changed before it's yours")
            if await sight.locator(".pp-tick:not([disabled])").count():
                found.append("My pages: a ready-made page can be ticked before it's yours")
            app = page.frame_locator(".mp-look iframe").locator("#go")
            await app.click()
            if await app.inner_text() != "Running":
                found.append("My pages: a ready-made page's little app doesn't run in the look")
            await page.locator(".mp-look-foot .btn", has_text="All ready-made").click()
            if await page.evaluate("document.activeElement.dataset.starter") != "habits":
                found.append("My pages: back from a ready-made page isn't where you were")
            await page.locator('.mp-ready .mp-starter[data-starter="trip"]').click()
            await sight.locator(".pv-title", has_text="A trip").wait_for()
            await page.keyboard.press("Escape")
            if await page.locator(".modal-back").count() or await page.evaluate(count) != before:
                found.append("My pages: Esc out of a look leaves something behind")
            if not query:
                await page.locator(".mp-idea", has_text="Ready-made ones").click()
            await page.locator(f'.mp-starter[data-starter="{last}"]').first.click()
            await page.locator(".mp-look-foot .primary").dblclick()
            await page.locator(".pg-layer .pv-title", has_text=name).wait_for()
            if (
                await page.evaluate(count) != before + 1
                or await page.locator(".modal-back").count()
            ):
                found.append("My pages: “Add this page” doesn't add it once and open it")
            await context.close()
    return found


async def check_page_app(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A little app on a page runs, keeps what it wants to, and can't reach Abdoh or the web."""
    found: list[str] = []
    async with gate:
        context, page = await pages(browser, at, found)
        asked = []

        async def web(route) -> None:
            asked.append(route.request.url)
            await route.fulfill(body="")

        await context.route("https://example.com/**", web)
        await page.evaluate(OPEN, "What's for dinner?")
        html = """<button id="b">Count</button><b id="n"></b><script>
          let n = (page.state || {}).n || 0; const out = document.getElementById("n");
          const draw = (more = "") => { out.textContent = n + more; }; draw();
          document.getElementById("b").onclick = async () => { n += 1; page.save({ n });
            let got = []; try { parent.document.title; got.push("parent"); } catch (e) {}
            try { await fetch("https://example.com/secret"); got.push("web"); } catch (e) {}
            try { new Image().src = "https://example.com/p.png"; } catch (e) {}
            try { if (window.pywebview) got.push("bridge"); } catch (e) {}
            try { localStorage.x = 1; got.push("storage"); } catch (e) {} draw(got.join()); };
        </script>"""
        await page.evaluate("""(html) => { const b = DemoPages.page("What's for dinner?").blocks[0];
          DemoPages.outside("What's for dinner?",
            [{ op: "set", block: b.id, set: { html, state: null } }]); }""", html)  # fmt: skip
        frame = page.frame_locator(".pp-app")
        await frame.locator("#n", has_text="0").wait_for()  # its script has run
        await page.wait_for_timeout(300)  # a new frame gets no clicks in its first moments
        await frame.locator("#b").click()
        await frame.locator("#b").click()
        await page.wait_for_timeout(1100)
        if (said := await frame.locator("#n").inner_text()) != "2":
            found.append(f"My pages: a little app shows {said} (2, and nothing it could reach)")
        state = await page.evaluate('DemoPages.page("What\'s for dinner?").blocks[0].state')
        if state != {"n": 2}:
            found.append(f"My pages: a little app keeps {state}")
        if asked:
            found.append("My pages: a little app reached the web")
        await page.locator(".pv-back").click()
        await page.evaluate(OPEN, "This week")
        await page.evaluate("document.querySelector('.pg-layer .pv-scroll').scrollTop = 400")
        await page.locator(".pv-bar.low").wait_for()
        await page.locator(".pv-back").click()
        await page.evaluate(OPEN, "What's for dinner?")
        if await page.locator(".pv-bar.low").count():
            found.append("My pages: a page begins with the bar of the one before, scrolled")
        if (said := await page.frame_locator(".pp-app").locator("#n").inner_text()) != "2":
            found.append(f"My pages: a little app starts again at {said}")
        await context.close()
    return found


@contextlib.contextmanager
def phone_server():
    """The phone's own server, with its rules for a page, over pages of its own; the pretend
    Abdoh behind it only notes what it's asked. Gives (address, phones, pages, hub, asked)."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from abdoh.events import Bus
    from abdoh.pages.live import LivePages
    from abdoh.pages.store import Pages
    from abdoh.phone.hub import PhoneHub
    from abdoh.phone.server import PhoneApp, PhoneServer
    from abdoh_core.phone.devices import Phones

    with tempfile.TemporaryDirectory() as folder:
        bus, asked = Bus(), []
        hub, phones = PhoneHub(bus), Phones(Path(folder) / "phones.json")
        live = LivePages(Pages(Path(folder) / "pages"))
        live.connect(bus.emit)
        bus.request = lambda kind, value=None: asked.append(value)
        server = PhoneServer(PhoneApp(hub, phones, pages=(live, lambda: True)), 0)
        server.start()
        hub.start()
        try:
            yield f"http://127.0.0.1:{server.port}/", phones, live, hub, asked
        finally:
            hub.close()
            server.stop()


ANDROID = "Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 Chrome/140 Mobile"
SPINNER = """<button id="b">Spin</button> <b id="n"></b><script>const show = () => {
document.querySelector("#n").textContent = page.state ? page.state.n : 0; }; show();
document.querySelector("#b").onclick = () => {
page.save({ n: (page.state ? page.state.n : 0) + 1 }); show(); };</script>"""


async def check_page_phone(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """On the phone, with the real server: the cards, what's ticked, typed, undone and asked
    there, what Abdoh changes meanwhile, a little app, Android's Back, and a phone that missed
    a lot."""
    found: list[str] = []
    async with gate:
        with phone_server() as (address, phones, live, hub, asked):
            store = live.store
            todo = store.make({"title": "Chores", "blocks": [{"type": "list", "title": "Now",
                               "items": ["Dishes", "Windows", "Plants"]}]})  # fmt: skip
            spin = store.make({"title": "Spinner", "blocks": [{"type": "app", "html": SPINNER}]})
            context = await browser.new_context(
                viewport={"width": 390, "height": 844}, reduced_motion="reduce",
                has_touch=True, is_mobile=True, user_agent=ANDROID,
            )  # fmt: skip
            page = await context.new_page()
            page.set_default_timeout(6000)
            page.on("pageerror", lambda error: found.append(f"the phone: script error: {error}"))
            await page.goto(f"{address}#pair={phones.new_code()}")
            await page.locator("#menu-button").click()
            await page.locator("#open-pages").click()
            await page.locator(".mp-card").first.wait_for()

            def items() -> list[tuple[str, bool]]:
                block = store.get(todo["id"])["blocks"][0]
                return [(i["text"], bool(i.get("done"))) for i in block["items"]]

            async def until(what: str, true) -> None:
                for _ in range(100):
                    if true():
                        return
                    await page.wait_for_timeout(20)
                found.append(f"My pages on the phone: {what}: {items()}")

            card = page.locator(f'.mp-card[data-id="{todo["id"]}"]')
            await card.locator(".pp-tick").nth(1).tap()
            await until("ticked on the card", lambda: items()[1] == ("Windows", True))
            await card.locator(".mp-open").tap()
            text = page.locator(".pg-layer .pp-text").first
            await text.tap()
            await page.keyboard.press("End")
            await page.keyboard.type(" and pans")
            # Abdoh changes the page while you type: both stay
            store.change(todo["id"], [{"op": "page", "set": {"title": "House"}}], "abdoh")
            await until("typed there", lambda: items()[0] == ("Dishes and pans", False))
            title = page.locator(".pg-layer .pv-title")
            await page.locator(".pg-layer .pv-title", has_text="House").wait_for()
            if await text.inner_text() != "Dishes and pans":
                found.append("My pages on the phone: what was typed is gone from the page")
            # its Undo takes back that step, not a newer one
            await page.locator(".pg-layer .pb-grip").first.tap()
            await page.locator(".pm-row", has_text="Delete").tap()
            await until("deleted there", lambda: not store.get(todo["id"])["blocks"])
            store.change(todo["id"], [{"op": "page", "set": {"about": "All of it"}}], "abdoh")
            await page.locator(".yp-note button").tap()
            await page.locator(".yp-note.bad", has_text="changed since").wait_for()
            if store.get(todo["id"]).get("about") != "All of it":
                found.append("My pages on the phone: an old Undo took back something newer")
            store.undo(todo["id"])
            store.undo(todo["id"])
            await page.locator(".pg-layer .pp-text").first.wait_for()

            await page.locator(".pa textarea").fill("what's next?")
            await page.locator(".pg-layer .pa-go").tap()
            await until("asked there", lambda: asked and asked[-1]["text"] == "what's next?")
            if live.opened("phone") != todo["id"]:
                found.append("My pages on the phone: Abdoh doesn't know which page is open")
            hub.take("history", "You (phone): what's next?")
            hub.take("history", "Abdoh: The plants.")
            await page.locator(".pa-said", has_text="The plants.").wait_for()

            # a page for another phone doesn't come up here; one for this phone does
            draft = {"title": "Trip", "show": True, "where": "phone",
                     "page": {"title": "Trip", "blocks": [
                         {"id": "b", "type": "text", "text": "Lisbon"}]}}  # fmt: skip
            hub._asker, mine = "another", hub._asker
            hub.take("page_draft", draft)
            hub._asker = mine
            hub.take("status", "Thinking...")
            await page.wait_for_timeout(250)
            if "House" not in await title.inner_text():
                found.append("My pages on the phone: another phone's new page came up here")
            hub.take("page_draft", draft)
            await page.locator(".pv.writing .pv-title", has_text="Trip").wait_for()
            hub.take("page_draft", {"title": "Trip", "over": True, "where": "phone"})
            await page.locator(".pg-layer").wait_for(state="detached")  # it couldn't be kept

            # a phone that missed a lot asks again for what's shown
            await card.locator(".mp-open").tap()
            await page.locator(".pg-layer .pp-text").first.wait_for()
            await context.set_offline(True)
            store.change(todo["id"], [{"op": "page", "set": {"title": "Flat"}}], "abdoh")
            for n in range(320):
                hub.take("status", f"Step {n}")
            await context.set_offline(False)
            await page.locator(".pg-layer .pv-title", has_text="Flat").wait_for(timeout=12_000)

            # Back: the menu, the page, the cards, one after the other
            await page.locator(".pg-layer .pb-grip").first.tap()
            await page.locator(".pm").wait_for()
            for left in (".pm", ".pg-layer", "#pages-view"):
                await page.wait_for_timeout(60)
                await page.go_back()
                try:
                    await page.locator(left).wait_for(state="hidden", timeout=2000)
                except Exception:
                    found.append(f"My pages on the phone: Back leaves {left} there")
                    break

            await page.evaluate("YourPages.show()")
            await page.locator(f'.mp-card[data-id="{spin["id"]}"] .mp-open').tap()
            frame = page.frame_locator(".pp-app")
            await frame.locator("#n", has_text="0").wait_for()
            await page.wait_for_timeout(300)  # a new frame gets no taps in its first moments
            await frame.locator("#b").tap()

            def kept() -> bool:
                return store.get(spin["id"])["blocks"][0].get("state") == {"n": 1}

            await until("what a little app keeps", kept)

            await page.evaluate("YourPages.hide()")
            await page.evaluate("YourPages.shut()")
            await page.evaluate("YourPages.show()")
            had = len(store.all())
            study = page.locator(".pm .pm-row", has_text="Studying")
            sight = page.locator(".yp-look .pv")
            await page.locator(".mp-idea", has_text="Ready-made ones").tap()
            await study.tap()  # a ready-made one: looked at first
            await sight.locator(".pb").first.wait_for()
            await page.frame_locator(".yp-look .pp-app").locator("#go").wait_for()
            if len(store.all()) != had or await sight.locator("[contenteditable]").count():
                found.append("My pages on the phone: a ready-made page is added, not shown")
            await page.evaluate("history.back()")
            await page.locator(".yp-look").wait_for(state="detached")
            if not await page.locator("#pages-view").is_visible():
                found.append("My pages on the phone: Back from a look leaves My pages")
            await page.locator(".mp-idea", has_text="Ready-made ones").tap()
            await study.tap()
            await page.locator(".yp-look .primary").tap()
            await page.locator(".pg-layer:not(.yp-look) .pv-title").wait_for()
            if len(store.all()) != had + 1 or await page.locator(".yp-look").count():
                found.append("My pages on the phone: “Add this page” doesn't add and open it")
            await context.close()
    return found


CHECKS = [
    check_page_writing,
    check_page_together,
    check_page_moving,
    check_page_parts,
    check_page_cards,
    check_page_look,
    check_page_app,
    check_page_phone,
]
