"""Part of check_pages.py: arranging works in real pages (ABDOH_EPIC_26.md): with the mouse, the
keyboard and the buttons, what's hidden is gone but never lost, and Reset brings everything back."""

import asyncio

from take_screenshots import SETTLED

ROWS = "[...document.querySelectorAll('.arr-row')].map((r) => r.dataset.name)"
NAV = """[...document.querySelectorAll('.nav button')]
  .filter((b) => b.offsetParent).map((b) => b.dataset.page)"""
CARDS = """[...document.querySelectorAll('#settings-content > [data-part]')]
  .filter((n) => n.offsetParent).map((n) => n.dataset.part)"""


async def fresh(browser, url: str, found: list, app: str, size=(1200, 860), **more):
    context = await browser.new_context(
        viewport={"width": size[0], "height": size[1]}, reduced_motion="reduce", **more
    )
    page = await context.new_page()
    page.set_default_timeout(6000)
    page.on("pageerror", lambda error: found.append(f"{app}: script error: {error}"))
    await page.goto(url, wait_until="networkidle")
    await page.evaluate(SETTLED)
    return context, page


async def drag(page, name: str, over: str) -> None:
    """The row `name` by its grip, onto the row `over`."""
    grip = await page.locator(f'.arr-row[data-name="{name}"] .arr-grip').bounding_box()
    to = await page.locator(f'.arr-row[data-name="{over}"]').bounding_box()
    x, y = grip["x"] + grip["width"] / 2, grip["y"] + grip["height"] / 2
    await page.mouse.move(x, y)
    await page.mouse.down()
    down = to["y"] > grip["y"]
    end = to["y"] + to["height"] * (0.8 if down else 0.2)
    await page.mouse.move(x, (y + end) / 2, steps=4)
    await page.mouse.move(x, end, steps=4)
    await page.wait_for_timeout(60)  # a frame or two: the rows make room
    await page.mouse.up()


async def check_sidebar(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    found: list[str] = []

    def wrong(what: str, got) -> None:
        found.append(f"Abdoh's sidebar: {what}: {got}")

    async with gate:
        context, page = await fresh(browser, f"{at['abdoh']}?demo&page=modes", found, "Abdoh")
        usual = await page.evaluate(NAV)
        for words in ("Wake word:", "Pro subscription", "Say “Hey Abdoh” or press"):
            if words in await page.locator("body").inner_text():
                wrong("a line that was removed is still there", words)
        await page.click("#side-customize")
        await drag(page, "memory", "browser")
        rows = await page.evaluate(ROWS)
        if rows[:3] != ["home", "memory", "browser"]:
            wrong("dragged Memory above Browser", rows)
        await drag(page, "home", "lamps")
        if (rows := await page.evaluate(ROWS)).index("home") != rows.index("lamps") + 1:
            wrong("dragged Home below Lamps", rows)
        await page.click('[data-arr="undo"]')
        # with the keyboard: Space picks up, the arrows move, Escape puts back, Space drops
        grip = page.locator('.arr-row[data-name="roles"] .arr-grip')
        before = await page.evaluate(ROWS)
        await grip.focus()
        for key in ("Space", "ArrowUp", "ArrowUp", "Escape"):
            await page.keyboard.press(key)
        if (rows := await page.evaluate(ROWS)) != before:
            wrong("Escape didn't put it back", rows)
        for key in ("Space", "ArrowUp", "Space", "ArrowUp"):  # the last only moves the focus
            await page.keyboard.press(key)
        at_, was = (await page.evaluate(ROWS)).index("roles"), before.index("roles")
        if at_ != was - 1:
            wrong("Space, arrow up, Space moved it", f"{was} to {at_}")
        for name in ("modes", "lamps"):
            await page.click(f'.arr-row[data-name="{name}"] [data-arr="eye"]')
        for name in ("home", "settings"):
            if await page.locator(f'.arr-row[data-name="{name}"] [data-arr="eye"]').count():
                wrong("can be hidden", name)
        await page.keyboard.press("Escape")
        shown = await page.evaluate(NAV)
        if "modes" in shown or "lamps" in shown or shown[:2] != ["home", "memory"]:
            wrong("after arranging", shown)
        if await page.evaluate("App.current") != "home":
            wrong("the page you're on was hidden, and it stays", await page.evaluate("App.current"))
        await page.evaluate("showPage('modes')")  # by voice, from the Catalog
        if "modes" not in await page.evaluate(NAV):
            wrong("a hidden page that's open isn't in the sidebar", await page.evaluate(NAV))
        await page.click("#side-customize")
        await page.click('[data-arr="reset"]')
        await page.click('[data-arr="done"]')
        if (shown := await page.evaluate(NAV)) != usual:
            wrong("Reset", shown)
        await context.close()
        # what a later version adds, and names that are gone
        saved = '{"sidebar":{"order":["settings","gone","home"],"hidden":["gone","catalog"]}}'
        url = f"{at['abdoh']}?demo&ai=none&layout={saved}"
        context, page = await fresh(browser, url, found, "Abdoh")
        shown = await page.evaluate(NAV)
        if shown[:3] != ["settings", "home", "browser"] or len(shown) != len(usual) - 1:
            wrong("with an older layout", shown)
        if not await page.locator(".nav button.trouble").count():
            wrong("no AI is connected", "no dot on Settings")
        await context.close()
    return found


async def check_cards(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    found: list[str] = []

    def wrong(what: str, got) -> None:
        found.append(f"Abdoh's Settings: {what}: {got}")

    async with gate:
        context, page = await fresh(browser, f"{at['abdoh']}?demo&page=settings", found, "Abdoh")
        usual = await page.evaluate(CARDS)
        start = page.locator("#page-settings .page-head .arr-start")
        await start.click()
        await drag(page, "phone", "ai")
        await page.click('.arr-row[data-name="advanced"] [data-arr="eye"]')
        await page.click('[data-arr="done"]')
        want = ["phone", *[n for n in usual if n not in ("phone", "advanced")]]
        if (cards := await page.evaluate(CARDS)) != want:
            wrong("after arranging", cards)
        # what draws the page again (a setting, a microphone, a model) keeps it
        await page.evaluate("saveSettings({ check_updates: false }, true)")
        await page.evaluate("App.pages.settings.event('devices')")
        await page.evaluate("App.pages.settings.event('speech_model', {state: 'ready'})")
        await page.evaluate("App.pages.settings.show()")
        await page.wait_for_timeout(300)
        if (cards := await page.evaluate(CARDS)) != want:
            wrong("drawn again", cards)
        if "1 hidden: Advanced" not in await page.locator(".away-line").inner_text():
            wrong("the hidden card isn't named", await page.locator(".away-line").inner_text())
        # "Change" on the speech card, the Catalog and your voice lead into a hidden card
        await page.evaluate("reveal(document.querySelector('#advanced-card'))")
        if "advanced" not in await page.evaluate(CARDS):
            wrong("a link to a hidden card", "it stays hidden")
        await page.evaluate("document.querySelector('[data-section=wake]').open = true")
        await page.wait_for_timeout(50)
        if "wake" not in (await page.evaluate("store('abdoh.cards')") or ""):
            wrong("an open card isn't remembered", await page.evaluate("store('abdoh.cards')"))
        tag = await page.locator("#wake-engine").inner_text()
        if "openWakeWord" not in tag:
            wrong("Listening with", tag)
        await context.close()
        # each other page starts arranging and ends as it was
        for name in ("browser", "connectors", "permissions", "modes", "roles", "commands"):
            url = f"{at['abdoh']}?demo&page={name}"
            context, page = await fresh(browser, url, found, "Abdoh")
            words = await page.locator(f"#page-{name}").inner_text()
            await page.click(f"#page-{name} .page-head .arr-start")
            rows = await page.evaluate(ROWS)
            if len(rows) < 2:
                found.append(f"Abdoh's {name}: only {rows} to arrange")
            await page.locator('.arr-row [data-arr="down"]').first.click()
            if (moved := await page.evaluate(ROWS)) == rows:
                found.append(f"Abdoh's {name}: nothing moved: {moved}")
            await page.click('[data-arr="undo"]')
            await page.click('[data-arr="done"]')
            await page.evaluate(SETTLED)
            if (after := await page.locator(f"#page-{name}").inner_text()) != words:
                found.append(f"Abdoh's {name}: not as before ({len(words)}, {len(after)} letters)")
            await context.close()
        context, page = await fresh(browser, f"{at['abdoh']}?demo=empty", found, "Abdoh")
        await page.click("#home-customize")
        await page.click('.arr-row[data-name="control"] [data-arr="eye"]')
        await page.locator(".suggestion-add input").fill("Turn off the lamps")
        await page.keyboard.press("Enter")
        await page.locator('.suggestion-row [title="Remove"]').first.click()
        await page.keyboard.press("Escape")
        chips = await page.locator("#suggestions .chip").all_inner_texts()
        if chips[-1] != "Turn off the lamps" or "What time is it?" in chips or len(chips) != 5:
            found.append(f"Abdoh's Home: the suggestions: {chips}")
        if await page.locator("#control-quick-btn").is_visible():
            found.append("Abdoh's Home: a hidden button still shows")
        await context.close()
    return found


async def check_words(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """What Abdoh calls the pages and cards by voice (abdoh/self_layout.py) is what's there."""
    from abdoh.self_layout import PLACES

    found: list[str] = []
    async with gate:
        context, page = await fresh(browser, f"{at['abdoh']}?demo", found, "Abdoh")
        there = {
            "sidebar": await page.evaluate("NAV.map((n) => [n, pageName(n)])"),
            "home.top": await page.evaluate("TOP"),
        }
        for place in PLACES:
            if place.id not in there:
                await page.evaluate(f"showPage('{place.id}')")
                await page.wait_for_selector(f"#page-{place.id} .arr-start")
                await page.evaluate(SETTLED)
                there[place.id] = await page.evaluate(
                    f"Customize['{place.id}'].parts().map((p) => [p.name, p.label])"
                )
            known = dict(place.items)
            for name, label in there[place.id]:
                said = known.get(name)
                if said != label and not (said and "your AI" in said):
                    found.append(f"{place.id}: the page has {name} {label!r}, voice {said!r}")
        await context.close()
    return found


CONTROLS = """[...document.querySelectorAll('#controls-parts > [data-part]')]
  .filter((n) => n.offsetParent).map((n) => n.dataset.part)"""


async def check_controls(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """The phone's Controls: a finger on the grip moves a part and the sheet stays open and still;
    it's kept on that phone."""
    found: list[str] = []

    def wrong(what: str, got) -> None:
        found.append(f"Abdoh's phone, the controls: {what}: {got}")

    async with gate:
        url = f"{at['abdoh_phone']}?demo"
        context, page = await fresh(
            browser, url, found, "Abdoh's phone", (390, 844), has_touch=True, is_mobile=True
        )
        await page.click("#controls-button")
        await page.wait_for_selector("#lamps > *")
        usual = await page.evaluate(CONTROLS)
        await page.click("#controls-customize")
        cdp = await context.new_cdp_session(page)
        grip = await page.locator('.arr-row[data-name="modes"] .arr-grip').bounding_box()
        top = await page.locator('.arr-row[data-name="music"]').bounding_box()
        x, y, end = grip["x"] + 15, grip["y"] + 20, top["y"] + 6

        async def touch(kind: str, to: float | None = None) -> None:
            points = [] if to is None else [{"x": x, "y": to}]
            await cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": points})

        await touch("touchStart", y)
        for i in range(1, 7):
            await touch("touchMove", y + (end - y) * i / 6)
        await page.wait_for_timeout(60)
        await touch("touchEnd")
        if (rows := await page.evaluate(ROWS))[:2] != ["modes", "music"]:
            wrong("dragged Modes to the top", rows)
        await page.click('.arr-row[data-name="volume"] [data-arr="eye"]')
        await page.click('[data-arr="done"]')
        want = ["modes", *[n for n in usual if n not in ("modes", "volume")]]
        if (shown := await page.evaluate(CONTROLS)) != want:
            wrong("after arranging", shown)
        await page.reload(wait_until="networkidle")
        await page.click("#controls-button")
        await page.wait_for_selector("#lamps > *")
        if (shown := await page.evaluate(CONTROLS)) != want:
            wrong("opened again", shown)
        # closed while arranging: the controls are there again next time
        await page.click("#controls-customize")
        await page.click("#controls-close")
        await page.click("#controls-button")
        await page.wait_for_selector("#lamps > *")
        if (shown := await page.evaluate(CONTROLS)) != want:
            wrong("closed while arranging", shown)
        await context.close()
    return found


CHECKS = [check_sidebar, check_cards, check_words, check_controls]
