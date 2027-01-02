"""Part of check_pages.py: arranging works in real pages (ABDOH_EPIC_26.md): with the mouse, the
keyboard and the buttons, what's hidden is gone but never lost, and Reset brings everything back."""

import asyncio

from playwright.async_api import TimeoutError as TooLate
from take_screenshots import SETTLED, find_edge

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


def frame(place: str, name: str) -> str:
    """The dashed line around something, while you customize the page itself (web/inplace.js)."""
    return f'.ip-frame:not(.only)[data-place="{place}"][data-name="{name}"]'


async def tool(page, place: str, name: str, what: str) -> None:
    """The pencil ("rename") or the eye on something's line."""
    scroll = "(f) => f.item.node.scrollIntoView({ block: 'center' })"
    for last in (False, False, True):
        await page.locator(frame(place, name)).evaluate(scroll)
        try:  # not what lies in it. What was just moved may still scroll the page away from it
            await page.hover(frame(place, name), position={"x": 12, "y": 10}, timeout=2000)
            break
        except TooLate:
            if last:
                raise
    await page.click(f'{frame(place, name)} [data-do="{what}"]')
    await page.wait_for_timeout(60)


async def carry(page, place: str, name: str, over: str, after: bool = True) -> None:
    """Something on the page itself, by the mouse, onto the first or the last part of another."""
    await page.wait_for_timeout(60)  # the lines follow what moved before
    start = await page.locator(frame(place, name)).bounding_box()
    to = await page.locator(frame(place, over)).bounding_box()
    x, y = start["x"] + min(30, start["width"] / 2), start["y"] + min(18, start["height"] / 2)
    part = 0.85 if after else 0.15
    beside = abs(to["y"] - start["y"]) < min(to["height"], start["height"]) / 2
    end_x = to["x"] + to["width"] * (part if beside else 0.5)
    end_y = to["y"] + to["height"] * (0.5 if beside else part)
    await page.mouse.move(x, y)
    await page.mouse.down()
    await page.mouse.move((x + end_x) / 2, (y + end_y) / 2, steps=4)
    await page.mouse.move(end_x, end_y, steps=4)
    await page.wait_for_timeout(60)
    if await page.locator(".ip-mark").is_hidden():
        raise AssertionError(f"no line shows where {name} would land")
    await page.mouse.up()
    await page.wait_for_timeout(80)


async def call_it(page, place: str, name: str, own: str) -> None:
    await tool(page, place, name, "rename")
    await page.fill(".ip-name", own)
    await page.keyboard.press("Enter")
    await page.wait_for_timeout(60)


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
        await page.wait_for_selector(frame("sidebar", "home"))
        if (shown := await page.evaluate(NAV)) != usual:
            wrong("customizing itself changed it", shown)
        await carry(page, "sidebar", "memory", "browser", after=False)
        if (rows := await page.evaluate(NAV))[:4] != ["home", "pages", "memory", "browser"]:
            wrong("dragged Memory above Browser", rows)
        await carry(page, "sidebar", "home", "lamps")
        if (rows := await page.evaluate(NAV)).index("home") != rows.index("lamps") + 1:
            wrong("dragged Home below Lamps", rows)
        await page.click('[data-tool="undo"]')
        # Escape while dragging leaves it where it was
        before = await page.evaluate(NAV)
        box = await page.locator(frame("sidebar", "roles")).bounding_box()
        await page.mouse.move(box["x"] + 30, box["y"] + 15)
        await page.mouse.down()
        await page.mouse.move(box["x"] + 30, box["y"] - 120, steps=5)
        await page.keyboard.press("Escape")
        await page.mouse.up()
        if (rows := await page.evaluate(NAV)) != before or not await page.locator(".ip").count():
            wrong("Escape while dragging", rows)
        # with the keyboard: the arrows move it, Delete hides it
        await page.focus(frame("sidebar", "roles"))
        await page.keyboard.press("ArrowUp")
        await page.wait_for_timeout(60)
        at_, was = (await page.evaluate(NAV)).index("roles"), before.index("roles")
        if at_ != was - 1:
            wrong("arrow up moved it", f"{was} to {at_}")
        await page.focus(frame("sidebar", "lamps"))
        await page.keyboard.press("Delete")
        await tool(page, "sidebar", "modes", "eye")
        for name in ("home", "settings"):
            if await page.locator(f'{frame("sidebar", name)} [data-do="eye"]').count():
                wrong("can be hidden", name)
        # your own name: in the sidebar and over the page, and an empty one is the usual again
        await call_it(page, "sidebar", "browser", "The web")
        await page.click(frame("sidebar", "browser"))
        await page.wait_for_selector('#page-browser.active h1:text-is("The web")')
        await page.click('.ip-frame.only[data-name="browser"]')
        await page.fill(".ip-name", "")
        await page.keyboard.press("Enter")
        await page.wait_for_selector('#page-browser h1:text-is("Abdoh\'s browser")')
        await page.click(frame("sidebar", "modes"))
        await page.keyboard.press("Escape")
        shown = await page.evaluate(NAV)
        if "modes" in shown or "lamps" in shown or shown[:3] != ["home", "pages", "memory"]:
            wrong("after arranging", shown)
        if await page.evaluate("App.current") != "home":
            wrong("the page you're on was hidden, and it stays", await page.evaluate("App.current"))
        await page.evaluate("showPage('modes')")  # by voice, from the Catalog
        if "modes" not in await page.evaluate(NAV):
            wrong("a hidden page that's open isn't in the sidebar", await page.evaluate(NAV))
        await page.click("#side-customize")
        await page.click('[data-tool="pages"]')
        await page.click('.card-pick[data-choice="lamps"]')
        if await page.evaluate("Arrange.hidden('sidebar').has('lamps')"):
            wrong("shown again in the Pages panel", await page.evaluate(NAV))
        await page.select_option('[data-choice="start"]', "connectors")
        if await page.evaluate("Arrange.option('sidebar', 'start')") != "connectors":
            wrong("the page Abdoh opens on", "not kept")
        await page.click('[data-tool="reset"]')
        await page.click("#side-customize", force=True)  # the same button ends it
        if await page.locator(".ip").count():
            wrong("Customize a second time", "it stays on")
        if (shown := await page.evaluate(NAV)) != usual:
            wrong("Reset", shown)
        await context.close()
        # what a later version adds, and names that are gone
        saved = '{"sidebar":{"order":["settings","gone","home"],"hidden":["gone","catalog"]}}'
        url = f"{at['abdoh']}?demo&ai=none&layout={saved}"
        context, page = await fresh(browser, url, found, "Abdoh")
        shown = await page.evaluate(NAV)
        first = ["settings", "home", "pages", "browser"]
        if shown[:4] != first or len(shown) != len(usual) - 1:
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
        await page.wait_for_selector(frame("settings", "ai"))
        # beside its name a click opens and closes a card, on it you give it another
        was = await page.evaluate("document.querySelector('[data-section=ai]').open")
        box = await page.locator(frame("settings", "ai")).bounding_box()
        await page.mouse.click(box["x"] + box["width"] / 2, box["y"] + 25)
        if await page.evaluate("document.querySelector('[data-section=ai]').open") == was:
            wrong("a click on a card", "it doesn't open or close")
        await page.click('[data-section="ai"] h2', force=True, position={"x": 34, "y": 9})
        await page.fill(".ip-name", "My AIs")
        await page.keyboard.press("Enter")
        await page.focus(frame("settings", "phone"))
        for _ in range(usual.index("phone")):
            await page.keyboard.press("ArrowUp")
            await page.wait_for_timeout(30)
        await tool(page, "settings", "advanced", "eye")
        await page.click('[data-tool="done"]')
        if "My AIs" not in await page.locator('[data-section="ai"] h2').inner_text():
            wrong("your own name for a card", "not there")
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
        # each other page starts customizing and ends as it was
        for name in ("browser", "connectors", "permissions", "modes", "roles", "commands"):
            url = f"{at['abdoh']}?demo&page={name}"
            context, page = await fresh(browser, url, found, "Abdoh")
            words = await page.locator(f"#page-{name}").inner_text()
            await page.click(f"#page-{name} .page-head .arr-start")
            await page.wait_for_selector(frame("sidebar", "home"))
            if (now := await page.locator(f"#page-{name}").inner_text()) != words:
                found.append(f"Abdoh's {name}: customizing changed what's on it ({len(now)})")
            places = """() => [...new Set([...document.querySelectorAll('.ip-frame:not(.still)')]
              .map((f) => f.dataset.place).filter((p) => p !== 'sidebar'))]"""
            if not (there := await page.evaluate(places)):
                found.append(f"Abdoh's {name}: nothing to move")
            for place in there:
                order = f"""[...document.querySelectorAll('.ip-frame[data-place="{place}"]')]
                  .sort((a, b) => a.item.node.compareDocumentPosition(b.item.node) & 4 ? -1 : 1)
                  .map((f) => f.dataset.name)"""
                rows = await page.evaluate(order)
                await page.focus(frame(place, rows[0]))
                await page.keyboard.press("ArrowDown")
                await page.wait_for_timeout(80)
                if (moved := await page.evaluate(order)) != [rows[1], rows[0], *rows[2:]]:
                    found.append(f"Abdoh's {name}: moved {rows} to {moved}")
                await page.click('[data-tool="undo"]')
            if await page.locator(f'.ip-frame.only[data-name="{name}"]').count() != 1:
                found.append(f"Abdoh's {name}: its name can't be changed")
            await page.click('[data-tool="done"]')
            await page.evaluate(SETTLED)
            if (after := await page.locator(f"#page-{name}").inner_text()) != words:
                found.append(f"Abdoh's {name}: not as before ({len(words)}, {len(after)} letters)")
            await context.close()
        context, page = await fresh(browser, f"{at['abdoh']}?demo=empty", found, "Abdoh")
        await page.click("#home-customize")
        await page.wait_for_selector(frame("home.top", "control"))
        await carry(page, "home.top", "voice", "browser", after=False)
        await tool(page, "home.top", "control", "eye")
        await page.click(frame("home.suggestions", ""))
        await page.fill(".ip-name", "Turn off the lamps")
        await page.keyboard.press("Enter")
        await tool(page, "home.suggestions", "What time is it?", "eye")
        await page.click('.ip-frame.only[data-name="title"]')
        await page.fill(".ip-name", "Hello, what now?")
        await page.keyboard.press("Enter")
        await page.keyboard.press("Escape")
        top = """[...document.querySelectorAll('.topbar > [data-part]')]
          .filter((n) => n.offsetParent).map((n) => n.dataset.part)"""
        if (now := await page.evaluate(top)) != ["voice", "browser", "wakeup", "wake"]:
            found.append(f"Abdoh's Home: the top row: {now}")
        if (title := await page.locator("#chat-empty h1").inner_text()) != "Hello, what now?":
            found.append(f"Abdoh's Home: the greeting: {title}")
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
            "sidebar": await page.evaluate("NAV.map((n) => [n, PAGE_NAMES[n]])"),
            "home.top": await page.evaluate("TOP"),
            "home.cards": await page.evaluate("Object.entries(Cards.CARDS)"),
            "look": [],  # only options, compared in tests/test_looks.py
            "home.box": await page.evaluate("AT_BOX"),
            **await page.evaluate("ON_MESSAGES"),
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
        from codoh.self_layout import PLACES as CODOHS

        context, page = await fresh(browser, at["codoh"] + CHAT, found, "Codoh")
        there = await page.evaluate("""() => {
          const { HEAD, PANEL, APP, BOX, MINE, ANSWER, REPLY_BOX, DONE, SAID, CHATS, SCM,
            TOP } = CodohLayout;
          const settings = CodohSettings.tabs;
          const places = { head: HEAD, panel: PANEL, app: APP, box: BOX, settings, look: [],
            mine: MINE, answer: ANSWER, reply_box: REPLY_BOX, done: DONE,
            said: SAID, chats: CHATS, scm: SCM, top: TOP };
          for (const k in places) places[k] = places[k].map((x) => x.slice(0, 2));
          return places;
        }""")
        sides = await page.evaluate("CodohLayout.SIDES")
        for place in CODOHS:
            if [list(x) for x in place.items] != there[place.id]:
                found.append(f"Codoh's {place.id}: the page has {there[place.id]}")
            if place.zones and {k: list(v) for k, v in place.zones.items()} != sides:
                found.append(f"Codoh's {place.id}: the page has {sides}")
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


MENU = "[...document.querySelectorAll('.cx-menu .cx-menu-item b')].map((b) => b.textContent)"
HEAD = """[...document.querySelectorAll('.cx-head [data-part]')].filter((n) => n.offsetParent)
  .sort((a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left)
  .map((n) => n.dataset.part)"""
TABS = """[...document.querySelectorAll('.cx-insp-tab')].filter((n) => n.offsetParent)
  .map((n) => n.dataset.tab)"""
CHAT = "?demo&chat=demo-4&steps=done"


async def check_codoh(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Codoh's header, right panel, menu and Settings tabs."""
    found: list[str] = []

    def wrong(what: str, got) -> None:
        found.append(f"Codoh's layout: {what}: {got}")

    async with gate:
        context, page = await fresh(browser, at["codoh"] + CHAT, found, "Codoh", (1400, 860))
        usual = ["files", "terminal", "run", "branch", "changes"]
        if (head := await page.evaluate(HEAD)) != usual:
            wrong("the usual header", head)
        await page.fill("#cx-input", "typed before")
        await page.locator(".cx-app-menu").first.click()
        await page.get_by_role("menuitem", name="Customize the window").click()
        await page.wait_for_selector(frame("head", "run"))
        if (head := await page.evaluate(HEAD)) != usual:
            wrong("customizing itself changed the header", head)
        await carry(page, "head", "run", "files", after=False)
        for name in ("terminal", "branch"):
            await tool(page, "head", name, "eye")
        await call_it(page, "head", "files", "All files")
        await page.keyboard.press("Control+n")  # no other shortcut meanwhile
        # the right panel: opened from the bar, its tabs moved, one always stays
        await page.click('[data-tool="panel"]')
        await page.wait_for_selector(frame("panel", "changes"))
        await carry(page, "panel", "changes", "files", after=False)
        for name in ("files", "preview", "history", "side"):
            await tool(page, "panel", name, "eye")
        if await page.locator(f'{frame("panel", "changes")} [data-do="eye"]').is_enabled():
            wrong("the last tab", "it can be hidden")
        await tool(page, "panel", "history", "eye")
        await page.click('[data-tool="panel"]')
        # Codoh's menu, and the tabs of Settings
        await page.click('[data-tool="menu"]')
        await page.wait_for_selector(frame("app", "themes"))
        await tool(page, "app", "phone", "eye")
        await call_it(page, "app", "themes", "Colours")
        if await page.locator(".cx-menu b", has_text="Colours").count() != 1:
            wrong("the menu, with a new name in it", await page.evaluate(MENU))
        await page.click('[data-tool="settings"]')
        await page.wait_for_selector(frame("settings", "themes"))
        await carry(page, "settings", "themes", "computers", after=False)
        await call_it(page, "settings", "general", "The rest")
        await page.keyboard.press("Escape")
        if await page.locator(".modal").count() or not await page.locator(".ip").count():
            wrong("Escape", "it doesn't close just Settings")
        await page.keyboard.press("Escape")
        if await page.locator(".ip").count():
            wrong("Escape", "customizing stays on")
        if (chip := await page.locator("#cx-chip-files").inner_text()).strip() != "All files":
            wrong("your own name for a button", chip)
        await page.locator(".cx-app-menu").first.click()
        if "Phone app" in (menu := await page.evaluate(MENU)) or "Colours" not in menu:
            wrong("the Codoh menu", menu)
        await page.keyboard.press("Escape")
        if (head := await page.evaluate(HEAD)) != ["run", "files", "changes"]:
            wrong("the header", head)
        if await page.input_value("#cx-input") != "typed before":
            wrong("what was typed", await page.input_value("#cx-input"))
        await page.keyboard.press("Control+Alt+b")
        if (tabs := await page.evaluate(TABS)) != ["changes", "history"]:
            wrong("the panel's tabs", tabs)
        if not await page.locator("#cx-pane-changes").is_visible():
            wrong("the panel", "it didn't open on the first tab")
        await page.click("#cx-chip-files")  # a hidden tab that's asked for shows while it's open
        if (tabs := await page.evaluate(TABS)) != ["changes", "files", "history"]:
            wrong("a hidden tab that's open", tabs)
        await page.click("#cx-chat-more")
        if (menu := await page.evaluate(MENU))[:2] != ["Terminal", "Branch · fix/forecast-nan"]:
            wrong("the chat's menu", menu)
        await page.get_by_role("menuitem", name="Terminal", exact=True).click()
        if not await page.locator("#cx-term-in").is_visible():
            wrong("Terminal, from the menu", "it didn't open")
        await page.evaluate("openCodohSettings('customize')")
        await page.wait_for_selector("#st-arrange")
        tabs = await page.locator(".st-tabs .st-tab").all_inner_texts()
        if tabs[3:5] != ["Themes", "Computers"] or "The rest" not in tabs:
            wrong("the Settings tabs", tabs)
        await context.close()
    return found


BAR = """[...document.querySelectorAll('#cx-bar button')].filter((b) => b.offsetParent)
  .map((b) => b.id.slice(3))"""
EMPTY = '{"box":{"zones":{"left":[],"right":[],"menu":["model","access","where","effort","attach",\
"context","improve","call","mic","usage","spending","compact","skills","commands","afresh"]}}}'
MIXED = '{"box":{"zones":{"left":["attach","effort","usage","model","skills","commands","access"],\
"right":["where","context","call","spending","mic"],"menu":["compact","afresh"]}}}'


async def check_bar(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Codoh's message box with its buttons moved and hidden: nothing is lost, it's always one row,
    Full access and a recording always show, and the commands and shortcuts still work."""
    from check_pages import BOX

    found: list[str] = []

    def wrong(what: str, got) -> None:
        found.append(f"Codoh's bar: {what}: {got}")

    async def with_all_hidden() -> None:
        url = f"{at['codoh']}{CHAT}&layout={EMPTY}"
        context, page = await fresh(browser, url, found, "Codoh", (1400, 860))
        if (bar := await page.evaluate(BAR)) != ["box-more", "send"]:
            wrong("all hidden", bar)
        await page.click("#cx-box-more")
        menu = await page.evaluate(MENU)
        want = ("Model · ", "Access · ", "Where · ", "Effort · ", "Attach", "Context", "Improve")
        if not all(line.startswith(w) for line, w in zip(menu, want, strict=False)):
            wrong("the menu", menu)
        if menu[-1] != "Customize this bar" or len(menu) != 17:
            wrong("the menu's end", menu)
        await page.get_by_role("menuitem", name="Access").click()
        await page.get_by_role("menuitem", name="Full access").click()
        await page.wait_for_timeout(100)
        title = await page.get_attribute("#cx-box-more", "title")
        if "Full access" not in title or not await page.locator(".cx-box-more.mode-full").count():
            wrong("Full access", title)
        for command in ("model", "mode", "effort", "context", "usage"):
            await page.fill("#cx-input", f"/{command}")
            await page.keyboard.press("Enter")
            await page.wait_for_selector(".cx-menu:not([role=listbox])")
            box = await page.locator(".cx-menu").last.bounding_box()
            if box["x"] < 100 or box["y"] < 1:
                wrong(f"/{command}", box)
            await page.keyboard.press("Escape")
        await page.evaluate("""() => {  // as while it records (no microphone here)
          const mic = document.querySelector('#cx-mic');
          mic.classList.add('shown', 'recording');
          document.querySelector('#cx-mic-cancel').hidden = false;
        }""")
        if (bar := await page.evaluate(BAR)) != ["box-more", "mic-cancel", "mic", "send"]:
            wrong("while it records", bar)
        await context.close()

    async def arranged() -> None:
        context, page = await fresh(browser, at["codoh"] + CHAT, found, "Codoh", (1400, 860))
        usual = await page.evaluate(BAR)
        await page.fill("#cx-input", "stays")
        await page.click("#cx-box-more")
        await page.get_by_role("menuitem", name="Customize this bar").click()
        await page.wait_for_selector(frame("box", "effort"))
        await tool(page, "box", "effort", "eye")
        await carry(page, "box", "skills", "attach")  # from the menu onto the bar
        await carry(page, "box", "mic", "model", after=False)  # to the other side
        await carry(page, "box", "attach", "usage")  # into the menu
        await page.click('[data-tool="undo"]')
        zones = await page.evaluate("CodohLayout.box()")
        if zones["left"][:2] != ["mic", "model"] or zones["menu"][0] != "effort":
            wrong("the sides", zones)
        await page.click('[data-tool="done"]')
        want = ["mic", "model-pill", "mode-pill", "where-pill", "attach", "do-skills", "box-more"]
        bar = [b for b in await page.evaluate(BAR) if b != "tune-pill"]
        if bar[:7] != want and sorted(bar[:7]) != sorted(want):
            wrong("after arranging", bar)
        if await page.input_value("#cx-input") != "stays":
            wrong("what was typed", await page.input_value("#cx-input"))
        await page.click("#cx-box-more")
        if not (menu := await page.evaluate(MENU))[0].startswith("Effort"):
            wrong("a hidden one in the menu", menu)
        await page.keyboard.press("Escape")
        await page.evaluate("Arrange.set('box', { zones: undefined }); layoutChanged()")
        if (bar := await page.evaluate(BAR)) != usual:
            wrong("as usual again", bar)
        await context.close()

    async def narrow(width: int) -> None:
        for layout in (EMPTY, MIXED):
            url = f"{at['codoh']}?demo&chat=demo-busy&layout={layout}"
            context, page = await fresh(browser, url, found, "Codoh", (width, 800))
            await page.wait_for_timeout(150)
            if (problem := await page.evaluate(BOX)) and "isn't as wide" not in problem:
                wrong(f"at {width} px", problem)
            if not await page.locator("#cx-box-more").is_visible():
                wrong(f"at {width} px", "no ⋯")
            shown = set(await page.evaluate(BAR))
            await page.click("#cx-box-more")
            menu = " ".join(await page.evaluate(MENU))
            tuned = "tune-pill" in shown
            for ident, words in (("model-pill", "Model ·"), ("mode-pill", "Access ·"),
                                 ("effort-pill", "Effort ·"), ("mic", "Voice input"),
                                 ("do-skills", "Skills")):  # fmt: skip
                there = ident in shown or (tuned and ident in ("mode-pill", "effort-pill"))
                if not there and words not in menu:
                    wrong(f"at {width} px", f"{ident} is nowhere: {sorted(shown)}, {menu}")
            await context.close()

    async with gate:
        await asyncio.gather(with_all_hidden(), arranged(), narrow(1500), narrow(760), narrow(520))
    return found


ROW = """[...document.querySelectorAll('.pc-composer [data-part], #pc-row-more')]
  .filter((n) => n.offsetParent).map((n) => n.dataset.part || 'more')"""


async def check_row(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """The message row of Codoh's phone app: what's hidden is in its ⋯, and it's kept."""
    found: list[str] = []

    def wrong(what: str, got) -> None:
        found.append(f"Codoh's phone, the message row: {what}: {got}")

    async with gate:
        url = f"{at['codoh_phone']}?demo&chat=c1"
        context, page = await fresh(browser, url, found, "Codoh's phone", (390, 844))
        usual = ["attach", "mic", "improve", "call", "mention", "model", "where", "mode", "effort"]
        if (row := await page.evaluate(ROW)) != usual:
            wrong("the usual one", row)
        await page.click("#pc-model-chip")
        await page.locator(".pc-choice", has_text="Customize the message row").click()
        await page.wait_for_timeout(350)
        await drag(page, "model", "attach")
        for name in ("mic", "mention"):
            await page.click(f'.arr-row[data-name="{name}"] [data-arr="eye"]')
        await page.click('[data-arr="done"]')
        await page.wait_for_timeout(350)
        want = ["model", "attach", "improve", "call", "where", "mode", "effort", "more"]
        if (row := await page.evaluate(ROW)) != want:
            wrong("after arranging", row)
        if await page.locator(".pc-sheet").count():
            wrong("Done", "the sheet stays open")
        await page.click("#pc-row-more")
        await page.locator(".pc-choice", has_text="Mention a file").click()
        if await page.input_value("#pc-input") != "@":
            wrong("a hidden one, from the menu", await page.input_value("#pc-input"))
        await page.goto(url, wait_until="networkidle")
        if (row := await page.evaluate(ROW)) != want:
            wrong("opened again", row)
        await context.close()
    return found


LIST = """[...document.querySelectorAll('.cx-project')]
  .filter((p) => p.querySelector('.cx-project-name').textContent !== 'No project').map((p) =>
  [p.querySelector('.cx-project-name').textContent,
   ...[...p.querySelectorAll('.cx-chat-title')].map((c) => c.textContent)])"""


async def check_projects(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Codoh's projects while you customize: dragged into your order, pinned among the pinned ones,
    hidden and back with Undo or from the card of the hidden ones, which moves and stays or goes as
    you like; and Reset leaves them alone."""
    found: list[str] = []

    def wrong(what: str, got) -> None:
        found.append(f"Codoh's projects, customizing: {what}: {got}")

    async with gate:
        context, page = await fresh(browser, f"{at['codoh']}{CHAT}", found, "Codoh", (1300, 860))
        paths = "[...document.querySelectorAll('.cx-project-fold')].map((b) => b.dataset.project)"
        # "No project" is always there, on top: it stays where it is while the others move
        none, first, second = await page.evaluate(paths)
        await page.evaluate("CodohLayout.open()")
        css = {p: p.replace("\\", "\\\\") for p in (first, second)}
        await page.wait_for_selector(frame("projects", css[first]))
        await carry(page, "projects", css[second], css[first], after=False)
        if (now := await page.evaluate(paths)) != [none, second, first]:
            wrong("dragged", now)
        await tool(page, "projects", css[first], "eye")
        if (now := await page.evaluate(paths)) != [none, second]:
            wrong("hidden", now)
        await page.click('[data-tool="undo"]')
        if (now := await page.evaluate(paths)) != [none, second, first]:
            wrong("Undo", now)
        # the hidden ones' card: open while customizing, also when empty; its rows bring them back
        cards = """[...document.querySelectorAll('.cx-projects > .cx-project')]
          .map((n) => n.classList.contains('cx-hidden-card') ? 'hidden' : 'project')"""
        await tool(page, "projects", css[first], "eye")
        await tool(page, "projects", css[first], "eye")  # its row in the card
        if (now := await page.evaluate(paths)) != [none, second, first]:
            wrong("back from the card", now)
        await carry(page, "projects", ":hidden", css[second], after=False)
        if (now := await page.evaluate(cards)) != ["project", "hidden", "project", "project"]:
            wrong("the card dragged up", now)
        if (now := await page.evaluate(paths)) != [none, second, first]:
            wrong("dragging the card changed the projects' order", now)
        await tool(page, "projects", ":hidden", "always")
        await page.click('[data-tool="done"]')
        if (now := await page.evaluate(cards)) != ["project", "hidden", "project", "project"]:
            wrong("always there", now)
        if await page.get_by_role("button", name="Hidden projects (0)").count() != 1:
            wrong("always there", "it doesn't say it's empty")
        await page.evaluate("CodohLayout.open()")
        await page.wait_for_selector(frame("projects", ":hidden"))
        await tool(page, "projects", ":hidden", "eye")
        await tool(page, "projects", css[first], "eye")
        await page.click('[data-tool="done"]')
        if (now := await page.evaluate(cards)) != ["project", "project"]:
            wrong("never there", now)
        await page.evaluate("CodohLayout.open()")
        await page.wait_for_selector(frame("projects", ":hidden"))
        await tool(page, "projects", ":hidden", "eye")
        await tool(page, "projects", css[first], "eye")
        for name in ("agents", "route"):  # there to be moved, though nothing works now
            if not await page.locator(frame("box", name)).count():
                wrong("the message box", f"no {name} to move")
        await tool(page, "head", "run", "eye")
        await page.click('[data-tool="reset"]')
        await page.click('[data-tool="done"]')
        if (now := await page.evaluate(paths)) != [none, second, first]:
            wrong("after Reset", now)
        if "run" not in await page.evaluate(HEAD):
            wrong("Reset", "the header is not as usual")
        await context.close()
    return found


async def check_pins(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Codoh's list: pinned chats and projects on top, and the projects in your own order."""
    found: list[str] = []

    def wrong(what: str, got) -> None:
        found.append(f"Codoh's list: {what}: {got}")

    async def names() -> list[str]:
        return [p[0] for p in await page.evaluate(LIST)]

    async with gate:
        context, page = await fresh(browser, f"{at['codoh']}{CHAT}", found, "Codoh", (1300, 860))
        usual = await page.evaluate(LIST)
        chat = usual[0][-1]
        await page.locator(".cx-chat-row", has_text=chat).click(button="right")
        await page.get_by_role("menuitem", name="Pin").click()
        if (now := await page.evaluate(LIST))[0][:2] != [usual[0][0], chat]:
            wrong("a pinned chat", now)
        await page.click("#cx-list-arrange")
        none, first, last = await page.evaluate(ROWS)
        await page.locator(".arr-row").last.locator('[data-arr="up"]').click()
        if (rows := await page.evaluate(ROWS)) != [none, last, first]:
            wrong("My order", rows)
        if await page.input_value(".cx-list-sort select") != "mine":
            wrong("the order's name", await page.input_value(".cx-list-sort select"))
        # what happens meanwhile doesn't draw over it
        await page.evaluate("Codoh.chatsChanged()")
        await page.wait_for_timeout(100)
        if await page.locator(".cx-projects:not(.arr-host)").count():
            wrong("while arranging", "the list came back")
        await page.click('[data-arr="done"]')
        if await names() != [usual[1][0], usual[0][0]]:
            wrong("after arranging", await names())
        await page.click("#cx-list-arrange")
        await page.select_option(".cx-list-sort select", "")
        for _ in range(3):  # over the other one and "No project", then over "Projects"
            row = page.locator(".arr-row").filter(has_text=usual[1][0])
            await row.locator('[data-arr="up"]').click()
        await page.click('[data-arr="done"]')
        zones = await page.evaluate("Arrange.value('projects').zones")
        if zones.get("pinned") != [last]:
            wrong("pinned by moving it up", zones)
        if await names() != [usual[1][0], usual[0][0]]:
            wrong("a pinned project", await names())
        await context.close()

        url = f"{at['codoh_phone']}?demo"
        context, page = await fresh(browser, url, found, "Codoh's phone", (390, 844))
        heads = "[...document.querySelectorAll('.pc-project b')].map((b) => b.textContent)"
        was = await page.evaluate(heads)
        await page.locator(".pc-project").nth(1).click(button="right")
        await page.locator(".pc-choice", has_text="Pin").click()
        await page.wait_for_timeout(400)
        if (now := await page.evaluate(heads)) != [was[1], was[0], *was[2:]]:
            wrong("pinned on the phone", now)
        await context.close()
    return found


async def check_time(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Choosing a time with the mouse: the panel fits the window, sets the field, and Escape
    closes only it. With AM and PM, and in a German browser with 24 hours."""
    found: list[str] = []

    async def one(browser, us: bool, size) -> None:
        def wrong(what: str, got) -> None:
            found.append(f"Choosing a time ({12 if us else 24} hours): {what}: {got}")

        context, page = await fresh(browser, f"{at['abdoh']}?demo", found, "Abdoh", size)
        await page.click("#wakeup-quick-btn")
        await page.get_by_role("button", name="Add a wake-up call").click()
        field, panel = page.locator(".wk input[type=time]"), page.locator(".timepick")
        await field.click()
        box = await panel.bounding_box()
        if box["y"] < 0 or box["y"] + box["height"] > size[1]:
            wrong("the panel leaves the window", box)
        on = "[...document.querySelectorAll('.timepick .on')].map((n) => n.textContent)"
        if (got := await page.evaluate(on)) != (["AM", "7", "00"] if us else ["07", "00"]):
            wrong("7:00 is marked as", got)
        hours, minutes = (panel.locator(".timepick-grid").nth(n) for n in (0, 1))
        if us:
            await panel.get_by_text("PM", exact=True).click()
        await hours.get_by_text("9" if us else "21", exact=True).click()
        await minutes.get_by_text("35", exact=True).click()
        await panel.get_by_text("+1", exact=True).click()
        if (got := await field.input_value()) != "21:36":
            wrong("clicked 21:36", got)
        await field.fill("00:05")
        if (got := await page.evaluate(on)) != (["AM", "12", "05"] if us else ["00", "05"]):
            wrong("typed 00:05, marked as", got)
        await page.keyboard.press("Escape")
        if await panel.count() or not await field.is_visible():
            wrong("Escape", "closes the dialog, or not the panel")
        await field.click()
        await panel.get_by_text("Done", exact=True).click()
        if await panel.count():
            wrong("Done", "still open")
        await context.close()

    async with gate:
        # a time field goes by the browser's own language, not by the page's
        for lang, size in (("en-US", (1200, 860)), ("de", (760, 540))):
            own = await browser.browser_type.launch(
                executable_path=str(find_edge()), args=[f"--lang={lang}"]
            )
            await one(own, lang == "en-US", size)
            await own.close()
    return found


async def check_wakeups(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Wake-up calls (story 344B): the list, the form and the ringing, in the window and on the
    phone; and Home's top row fits the narrowest window."""
    found = await check_time(browser, gate, at)

    def wrong(what: str, got) -> None:
        found.append(f"Wake-up calls: {what}: {got}")

    async def the_form(page, where: str) -> None:
        clocks = "[...document.querySelectorAll('.wk-clock')].map((n) => n.textContent)"
        await page.wait_for_selector(".wk-row")
        was = len(await page.evaluate(clocks))
        await page.get_by_role("button", name="Add a wake-up call").click()
        await page.fill(".wk input[type=time]", "06:15")
        await page.get_by_role("button", name="Monday").click()
        for way, field in (("Call my name", "What it calls you"), ("Play music", "What to play")):
            await page.get_by_role("button", name=way, exact=True).click()
            if not await page.get_by_role("textbox", name=field, exact=True).is_visible():
                wrong(f"{way}: no field for it ({where})", field)
        await page.get_by_role("textbox", name="What to play", exact=True).fill("lofi")
        await page.get_by_role("button", name="Save").click()
        await page.wait_for_function(f"{clocks}.length === {was + 1}")
        if not await page.get_by_role("button", name="Keep it awake").count():
            wrong(f"no offer to keep the computer awake ({where})", await page.evaluate(clocks))
        if "plays lofi" not in await page.inner_text(".wk"):
            wrong(f"the list doesn't say how it wakes you ({where})", "plays lofi")
        wide = "document.documentElement.scrollWidth - document.documentElement.clientWidth"
        if (over := await page.evaluate(wide)) > 0:
            wrong(f"it scrolls sideways ({where})", over)
        await page.get_by_role("button", name="Delete: 6:15").click()
        await page.wait_for_function(f"{clocks}.length === {was}")

    async with gate:
        for size in ((1200, 860), (760, 540)):
            context, page = await fresh(browser, f"{at['abdoh']}?demo", found, "Abdoh", size)
            right = "document.querySelector('#home-customize').getBoundingClientRect().right"
            if (edge := await page.evaluate(right)) > size[0]:
                wrong(f"Home's top row at {size[0]} wide ends at", edge)
            await page.click("#wakeup-quick-btn")
            await the_form(page, f"window, {size[0]} wide")
            await context.close()
        context, page = await fresh(browser, f"{at['abdoh']}?demo=wake", found, "Abdoh")
        if await page.evaluate("document.activeElement.id") != "wake-call-up":
            wrong("Enter doesn't answer", await page.evaluate("document.activeElement.id"))
        await page.keyboard.press("Enter")
        if await page.is_visible("#wake-call"):
            wrong("after I'm up", "still there")
        await context.close()

        phone = at["abdoh_phone"]
        context, page = await fresh(browser, f"{phone}?demo", found, "Phone", (390, 844))
        await page.evaluate("openWakeUps()")
        await the_form(page, "phone")
        await context.close()
        for button in ("up", "snooze"):
            context, page = await fresh(browser, f"{phone}?demo=wake", found, "Phone", (390, 844))
            await page.click(f"#incoming-{button}")
            if await page.is_visible("#incoming"):
                wrong(f"the phone after {button}", "still ringing")
            await context.close()
        context, page = await fresh(browser, f"{phone}?demo=wake", found, "Phone", (390, 844))
        await page.wait_for_selector("#incoming-up", state="visible")
        await page.evaluate("wakeCall(null)")  # answered on the computer
        if await page.is_visible("#incoming"):
            wrong("the phone, answered elsewhere", "still ringing")
        await context.close()
    return found


CHECKS = [check_sidebar, check_cards, check_words, check_controls, check_codoh, check_bar,
          check_row, check_projects, check_pins, check_wakeups]  # fmt: skip
