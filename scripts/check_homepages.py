"""Part of check_pages.py: your pages as cards on Home (ui/web/homepages.js), in a real browser."""

import asyncio

from check_arranging import call_it, carry, fresh, tool

SHOWN = "(Arrange.value('home.cards').zones || {}).shown || []"
DRAWN = "[...document.querySelectorAll('#home-cards > *')].map((n) => n.dataset.card)"
TITLES = """[...document.querySelectorAll("#home-cards > *")]
  .map((n) => n.querySelector("h3").textContent)"""
# the card names of the demo's pages: {title: "page:..."} and, for a part, `part(title, n)`
NAMES = """async () => { await MyPages.kit();
  return Object.fromEntries((await MyPages.list()).map((c) => [c.title, `page:${c.id}`])); }"""
PUT = """(names) => { Arrange.set("home.cards", { zones: { shown: names } }); Cards.draw(); }"""
APP = """<button id="b">Count</button><b id="n"></b><script>
  let n = (page.state || {}).n || 0; const out = document.getElementById("n");
  out.textContent = n;
  document.getElementById("b").onclick = () => { n += 1; page.save({ n }); out.textContent = n; };
</script>"""


async def home(browser, at, found, size=(1300, 900), query=""):
    context, page = await fresh(browser, f"{at['abdoh']}?demo{query}", found, "Abdoh", size)
    page.on("console", lambda m: m.type == "error" and "404" not in m.text and found.append(
        f"Home's pages: {m.text}"))  # fmt: skip
    return context, page, await page.evaluate(NAMES)


def block(title: str, n: int) -> str:
    return f"DemoPages.page({title!r}).blocks[{n}]"


async def check_home_page_adding(browser, gate: asyncio.Semaphore, at) -> list[str]:
    """Put there from a page's menu on My pages, from the open page, from a part's menu, and in
    Customize; taken off again, with Undo. Opened from Home you come back to Home."""
    found: list[str] = []

    def wrong(what: str, got) -> None:
        found.append(f"Home's pages: {what}: {got}")

    async with gate:
        context, page, names = await home(browser, at, found, (1300, 1400))
        line = lambda text: page.locator(".pm button", has_text=text).first  # noqa: E731
        undo = page.locator(".toast.with-action button")
        await page.evaluate("showPage('pages')")
        card = page.locator(".mp-card", has_text="News")
        await card.hover()
        await card.locator('[data-k="menu"]').click()
        await line("Put it on Home").click()
        if (now := await page.evaluate(SHOWN)) != [names["News"]]:
            wrong("put there from its menu", now)
        await card.locator(".mp-open").click()
        await page.locator(".pv-parts .pb").first.wait_for()
        await page.locator(".pv-tool").last.click()
        if not await line("Take it off Home").count():
            wrong("the open page's menu", "doesn't say it's on Home")
        await page.keyboard.press("Escape")
        await page.locator(".pb-list").hover()
        await page.locator(".pb-list .pb-grip").first.click()
        await line("Put it on Home").click()
        part = names["News"] + "/" + await page.evaluate(block("News", 1) + ".id")
        if (now := await page.evaluate(SHOWN)) != [names["News"], part]:
            wrong("a part put there from its menu", now)
        await undo.last.click()
        if (now := await page.evaluate(SHOWN)) != [names["News"]]:
            wrong("Undo of that", now)
        await page.keyboard.press("Escape")
        await page.evaluate("showPage('home')")
        await page.locator(".is-page .pb").first.wait_for()
        # Customize: every page is there to choose, and the widths
        await page.evaluate("document.querySelectorAll('.toast').forEach((n) => n.remove())")
        await page.click("#home-customize")
        await page.click('[data-tool="cards"]')
        pick = lambda name: page.locator(f'.card-pick[data-choice="{name}"]')  # noqa: E731
        await pick(names["Budget"]).click()
        await pick("clock").click()
        await page.locator('.cards-panel [data-choice="wide"]').click()
        await page.wait_for_timeout(250)
        if (now := await page.evaluate(DRAWN)) != [names["News"], names["Budget"], "clock"]:
            wrong("chosen in Customize", now)
        if (await page.locator(".home-card").first.bounding_box())["width"] < 340:
            wrong("wide", "isn't wider")
        if await pick(names["Ideas"]).count():
            wrong("Customize", "offers a page that's put away")
        await page.locator('[data-tool="cards"]').click()
        await carry(page, "home.cards", "clock", names["News"], after=False)
        if (now := await page.evaluate(DRAWN)) != ["clock", names["News"], names["Budget"]]:
            wrong("dragged the clock to the top", now)
        await carry(page, "home.cards", names["News"], names["Budget"])
        if (now := await page.evaluate(DRAWN)) != ["clock", names["Budget"], names["News"]]:
            wrong("dragged a page's card down", now)
        await call_it(page, "home.cards", names["News"], "What's new")
        await tool(page, "home.cards", names["Budget"], "eye")
        if (now := await page.evaluate(TITLES)) != ["Clock", "What's new"]:
            wrong("named and taken away", now)
        await page.click('[data-tool="undo"]')
        if (now := await page.evaluate(TITLES)) != ["Clock", "Budget", "What's new"]:
            wrong("undone", now)
        await page.keyboard.press("Escape")
        # open it from its card, and come back
        await page.locator(f'[data-card="{names["News"]}"] .card-open').click()
        await page.locator(".pg-layer .pb").first.wait_for()
        if (said := await page.locator(".pg-layer .pv-back").inner_text()).strip() != "Home":
            wrong("the way back says", said)
        await page.locator(".pg-layer .pv-back").click()
        if await page.evaluate("App.current") != "home" or await page.locator(".pg-layer").count():
            wrong("Back from a page opened on Home", "isn't Home")
        dots = page.locator(f'[data-card="{names["News"]}"] .card-dots')
        await dots.click()
        await line("How tall").click()
        await line("Short").click()
        tall = (await page.locator(f'[data-card="{names["News"]}"]').bounding_box())["height"]
        if tall > 240:
            wrong("Short is", f"{tall} px")
        await dots.click()
        await line("Show only one part").click()
        await line("To read").click()
        await page.wait_for_timeout(150)
        if (now := await page.evaluate(DRAWN)) != ["clock", names["Budget"], part]:
            wrong("only one part of it", now)
        if await page.evaluate(f"Arrange.option('home.cards', 'size:{part}', '')") != "short":
            wrong("only one part of it", "isn't as tall as it was")
        await page.locator(f'[data-card="{part}"] .card-dots').click()
        await line("Take it off Home").click()
        if (now := await page.evaluate(SHOWN)) != ["clock", names["Budget"]]:
            wrong("taken off in its menu", now)
        await undo.last.click()
        await page.locator(f'[data-card="{part}"] .pp-row').first.wait_for()
        # under a page Abdoh has just made, in the conversation
        await page.evaluate("""() => { const p = DemoPages.page("Trip to Lisbon");
          DemoPages.push("page_did",
            { id: p.id, what: "made", title: p.title, icon: "" }); }""")
        await page.locator(".chat-home").click()
        await page.locator(f'[data-card="{names["Trip to Lisbon"]}"] .pb').first.wait_for()
        if await page.locator(".chat-home").count():
            wrong("the conversation", "still offers to put it on Home")
        await context.close()
    return found


async def check_home_page_using(browser, gate: asyncio.Semaphore, at) -> list[str]:
    """What you do on the card is done on the page, and the other way round. Typing isn't lost when
    something else changes; a deleted page's card goes, and comes back with it."""
    found: list[str] = []

    def wrong(what: str, got) -> None:
        found.append(f"Home's pages: {what}: {got}")

    async with gate:
        context, page, names = await home(browser, at, found)
        todo = names["This week"] + "/" + await page.evaluate(block("This week", 0) + ".id")
        texts = block("This week", 0) + ".items.map((i) => i.text + (i.done ? ' x' : ''))"
        await page.evaluate(PUT, ["clock", todo, names["News"]])
        card = page.locator(f'[data-card="{todo}"]')
        news = page.locator(f'[data-card="{names["News"]}"]')
        await card.locator(".pp-row").first.wait_for()
        if (said := await card.locator("h3").inner_text()) != "Today":
            wrong("a part's card is called", said)
        await card.locator(".pp-row", has_text="Call the dentist").locator(".pp-tick").click()
        await page.wait_for_timeout(200)
        if "Call the dentist x" not in (now := await page.evaluate(texts)):
            wrong("ticked on Home", now)
        await card.locator(".pp-text", has_text="Water the plants").click()
        await page.keyboard.press("End")
        await page.keyboard.type(" twice", delay=10)
        # meanwhile: another page changes, this one does, Customize's layout, a card is added
        await page.evaluate("""() => { const b = DemoPages.page("News").blocks[1];
          DemoPages.outside("News", [{ op: "set", block: b.id, set: { title: "Later" } }]);
          const w = DemoPages.page("This week").blocks[0];
          DemoPages.outside("This week", [{ op: "item.add", block: w.id,
            item: { id: "i9", text: "From Abdoh" } }]);
          Cards.keep([...Cards.shown(), "music"]); }""")
        await page.keyboard.type(" a day", delay=10)
        await page.wait_for_timeout(900)
        now = await page.evaluate(texts)
        if "Water the plants twice a day" not in now or "From Abdoh" not in now:
            wrong("typed on Home while it changed", now)
        await page.evaluate("document.activeElement.blur()")
        await card.locator(".pp-row", has_text="From Abdoh").wait_for()
        await news.locator(".pb-title", has_text="Later").wait_for()
        if await card.locator(".pb-side, .pv-bar, .pa").count():
            wrong("a card", "has the page's own tools")
        # changed while you're elsewhere
        await page.evaluate("showPage('lamps')")
        await page.evaluate("""() => { const b = DemoPages.page("News").blocks[1];
          DemoPages.outside("News", [{ op: "item.add", block: b.id,
            item: { id: "i8", text: "While away" } }]); }""")
        await page.evaluate("showPage('home')")
        await news.locator(".pp-row", has_text="While away").wait_for()
        # the page is deleted, and brought back; its card keeps its place and isn't forgotten
        which = names["News"].removeprefix("page:")
        await page.evaluate("(id) => call('pages', 'delete', id)", which)
        await news.wait_for(state="detached")
        await page.evaluate("Cards.keep(['clock', ...Cards.shown().slice(1)])")
        if names["News"] not in (now := await page.evaluate(SHOWN)):
            wrong("a deleted page's card is forgotten", now)
        await page.evaluate("(id) => call('pages', 'restore', id)", which)
        await news.locator(".pp-row").first.wait_for()
        # put away: out of sight here too; and off Home from My pages while it is
        away = """([id, on]) => call("pages", "change", id,
          [{ op: "page", set: { put_away: on } }])"""
        await page.evaluate(away, [which, True])
        await news.wait_for(state="detached")
        await page.evaluate("showPage('pages')")
        await page.evaluate(away, [which, False])
        await page.evaluate("(name) => HomePages.put(name, 'News')", names["News"])
        if names["News"] in (now := await page.evaluate(SHOWN)):
            wrong("taken off on My pages", now)
        await page.evaluate("showPage('home')")
        # a part that's deleted says so
        await page.evaluate("""() => { const b = DemoPages.page("This week").blocks[0];
          DemoPages.outside("This week", [{ op: "remove", block: b.id }]); }""")
        await card.locator("button", has_text="Show the whole page").click()
        whole = page.locator(f'[data-card="{names["This week"]}"]')
        await whole.locator(".pp-row", has_text="Fix the shelf").wait_for()
        await context.close()
    return found


async def check_home_page_apps(browser, gate: asyncio.Semaphore, at) -> list[str]:
    """A little app on a card goes on while the other cards change, and keeps what it has when it's
    moved, also where a browser starts it again. Nothing is left behind by cards that are gone."""
    found: list[str] = []
    async with gate:
        for old in (False, True):
            context, page, names = await home(browser, at, found)
            if old:
                await page.evaluate("delete Element.prototype.moveBefore")
            await page.evaluate("""(html) => { const p = DemoPages.page("What's for dinner?");
              DemoPages.outside(p.title, [{ op: "set", block: p.blocks[0].id,
                set: { html, state: null, height: 90 } }]); }""", APP)  # fmt: skip
            wheel = names["What's for dinner?"]
            await page.evaluate(PUT, ["clock", wheel, "music"])
            n = page.frame_locator(".is-page .pp-app").locator("#n")
            await n.filter(has_text="0").wait_for()
            await page.wait_for_timeout(300)  # a new frame gets no clicks in its first moments
            for _ in range(2):
                await page.frame_locator(".is-page .pp-app").locator("#b").click()
            await page.wait_for_timeout(50)
            for order in (["music", wheel, "clock"], [wheel, "clock", names["News"]],
                          ["clock", names["News"], wheel], [names["News"], wheel]):  # fmt: skip
                await page.evaluate("(names) => Cards.keep(names)", order)
                await page.wait_for_timeout(350)
                if await page.evaluate(DRAWN) != order:
                    found.append(f"Home's pages: in this order: {await page.evaluate(DRAWN)}")
                if (said := await n.inner_text()) != "2":
                    found.append(f"Home's pages: a moved app shows {said}, not 2 (old: {old})")
            await context.close()
        # cards come and go: what they listened to goes with them
        context, page, names = await home(browser, at, found)
        await page.evaluate("""() => { window.ears = 0;
          for (const at of [window, document]) { const { addEventListener: on,
            removeEventListener: off } = at;
            at.addEventListener = (...a) => { window.ears += 1; on.apply(at, a); };
            at.removeEventListener = (...a) => { window.ears -= 1; off.apply(at, a); }; } }""")
        some = [names[t] for t in ("This week", "What's for dinner?", "Trip to Lisbon", "Budget")]
        for _ in range(3):
            await page.evaluate(PUT, some)
            await page.wait_for_timeout(250)
            await page.evaluate(PUT, [])
            await page.wait_for_timeout(60)
        if left := await page.evaluate("window.ears"):
            found.append(f"Home's pages: {left} listeners are left of cards that are gone")
        # on and off before it's there
        await page.evaluate("""async (names) => { for (let n = 0; n < 6; n += 1) {
          Arrange.set("home.cards", { zones: { shown: n % 2 ? [] : names } }); Cards.draw();
          await new Promise((r) => setTimeout(r, n * 3)); } }""", some)  # fmt: skip
        await page.wait_for_timeout(300)
        if await page.locator(".home-card").count():
            found.append("Home's pages: a card taken off while it loaded is there")
        await context.close()
    return found


async def check_home_page_sizes(browser, gate: asyncio.Semaphore, at) -> list[str]:
    """Beside, above, in a narrow and in a low window: nothing sticks out, the conversation keeps
    room. Live parts are asked for when you look, not again and again."""
    found: list[str] = []
    async with gate:
        for size, above in (((1300, 900), False), ((1300, 900), True), ((900, 820), False),
                            ((900, 580), False), ((1300, 600), True)):  # fmt: skip
            context, page, names = await home(browser, at, found, size)
            await page.evaluate("""() => { window.glances = 0; const was = App.api.pages;
              App.api.pages = (what, ...args) => { if (what === "glance") window.glances += 1;
                return was(what, ...args); }; }""")
            if above:
                await page.evaluate("Arrange.setOption('home.cards', 'side', 'above')")
            await page.evaluate(PUT, ["clock", *(names[t] for t in names if t != "Ideas")])
            await page.wait_for_function(
                "document.querySelectorAll('.is-page .pv-parts').length === 8"
            )
            await page.wait_for_timeout(350)
            bad = await page.evaluate("""() => { const all = [];
              for (const card of document.querySelectorAll(".is-page")) {
                const c = card.getBoundingClientRect(), s = card.querySelector(".pv-scroll");
                if (s.scrollWidth > s.clientWidth + 1)
                  all.push(`${card.textContent.slice(0, 20)}: ${s.scrollWidth}/${s.clientWidth}`);
                for (const n of card.querySelectorAll(":scope > header *")) {
                  const r = n.getBoundingClientRect();
                  if (r.width && (r.right > c.right || r.left < c.left)) all.push(n.className); } }
              const chat = document.querySelector("#chat").getBoundingClientRect().height;
              if (chat < 100) all.push(`the conversation has ${chat} px`);
              return all; }""")
            if bad:
                found.append(f"Home's pages, {size}{', above' if above else ''}: {bad}")
            await page.evaluate("showPage('lamps'); showPage('home')")
            await page.mouse.move(size[0] - 40, 300)
            await page.mouse.move(size[0] - 60, 320)
            await page.wait_for_timeout(120)
            if (n := await page.evaluate("window.glances")) != 1:
                found.append(f"Home's pages: looked for news {n} times, not once")
            await context.close()
    return found


CHECKS = [check_home_page_adding, check_home_page_using, check_home_page_apps,
          check_home_page_sizes]  # fmt: skip
