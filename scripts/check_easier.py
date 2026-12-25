"""Part of check_pages.py: what makes the apps easier to use works in real pages
(ABDOH_EPIC_27.md): shortcuts, searches, undo, and what came with them."""

import asyncio

from check_arranging import fresh

SHOWN = """(s) => [...document.querySelectorAll(s)].some((n) => {
  const r = n.getBoundingClientRect();
  return n.checkVisibility() && r.width > 1 && r.height > 1
    && r.left < innerWidth && r.right > 1; })"""


async def check_keys(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Every shortcut of both windows does what it did before they were in one table."""
    found: list[str] = []

    def wrong(what: str) -> None:
        found.append(f"Shortcuts: {what}")

    async with gate:
        url = f"{at['codoh']}?demo&chat=demo-4&steps=done&file=src/long.ts:20"
        context, page = await fresh(browser, url, found, "Codoh", (1450, 900))
        await page.locator("#cx-pane-preview .cx-prev-body").wait_for()

        async def shows(selector: str) -> bool:
            await page.wait_for_timeout(250)
            return await page.evaluate(SHOWN, selector)

        for keys, selector in (
            ("Control+b", ".cx-side"),
            ("Control+Alt+b", "#cx-changes"),
            ("Control+Backquote", ".cx-term"),
        ):
            before = await shows(selector)
            await page.keyboard.press(keys)
            if await shows(selector) == before:
                wrong(f"{keys} did nothing")
            await page.keyboard.press(keys)
            if await shows(selector) != before:
                wrong(f"{keys} didn't go back")
        await page.click("#cx-input")
        await page.keyboard.press("Control+f")
        if not await shows("#cx-find"):
            wrong("Ctrl+F shows no search")
        await page.keyboard.type("the")
        count = page.locator(".cx-find-count")
        await page.wait_for_timeout(200)
        first = await count.inner_text()
        await page.keyboard.press("F3")
        if await count.inner_text() == first:
            wrong(f"F3 stays at {first}")
        await page.keyboard.press("Shift+F3")
        if await count.inner_text() != first:
            wrong("Shift+F3 doesn't go back")
        await page.keyboard.press("Escape")
        await page.wait_for_timeout(200)  # the cursor is back in the message box
        for keys, selector in (("Control+k", ".cx-palette"), ("Control+Comma", ".st-page")):
            await page.keyboard.press(keys)
            if not await shows(selector):
                wrong(f"{keys} doesn't open {selector}")
            await page.keyboard.press("Escape")
            if await shows(selector):
                wrong(f"Escape doesn't close {selector}")
        await page.click('.cx-insp-tab[data-tab="preview"]')
        await page.click("#cx-pane-preview .cx-prev-body")
        await page.keyboard.press("Control+w")
        await page.wait_for_timeout(150)
        if await page.locator("#cx-pane-preview .cx-pv-tab").count():
            wrong("Ctrl+W doesn't close the open file")
        await context.close()

        context, page = await fresh(browser, f"{at['abdoh']}?demo", found, "Abdoh")
        await page.keyboard.press("Control+Shift+E")
        if not await page.locator(".studio").count():
            wrong("Ctrl+Shift+E doesn't open Customize")
        await context.close()
    return found


async def check_settings_search(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Every name on every settings page is found by typing it, and Enter goes there."""
    found: list[str] = []
    names = """(root) => Find.rows(document.querySelector(root)).map((r) => r.title)"""
    first = """async (names) => {
      const input = document.querySelector(".find-input"), out = [];
      input.focus();
      for (let i = 0; i < 40; i += 1) await new Promise((r) => setTimeout(r, 10));
      for (const n of new Set(names)) {
        input.value = n; input.dispatchEvent(new Event("input"));
        const row = document.querySelector(".find-row b");
        if (!row || row.textContent !== n) out.push(`${n} -> ${row && row.textContent}`);
      }
      input.value = ""; input.dispatchEvent(new Event("input"));
      return out;
    }"""

    async def goes(page, app: str, typed: str, name: str, lit: str) -> None:
        await page.locator(".find-input").fill(typed)
        await page.keyboard.press("Enter")
        try:
            await page.locator(lit).filter(has_text=name).first.wait_for(timeout=3000)
        except Exception:
            found.append(f"{app}'s settings search: '{typed}' doesn't lead to {name}")

    async with gate:
        context, page = await fresh(browser, f"{at['abdoh']}?demo&page=settings", found, "Abdoh")
        await page.locator("#general-card, [data-part=general]").first.wait_for()
        for miss in await page.evaluate(first, await page.evaluate(names, "#settings-content")):
            found.append(f"Abdoh's settings search: {miss}")
        await goes(page, "Abdoh", "headset", "Microphone", "#settings-content .lit")
        await goes(page, "Abdoh", "graphics", "Use the graphics card", "#settings-content .lit")
        await context.close()

        url = f"{at['codoh']}?demo&chat=demo-1"
        context, page = await fresh(browser, url, found, "Codoh", (1300, 860))
        await page.evaluate("window.openCodohSettings('general')")
        await page.locator(".st-content .card").first.wait_for()
        await page.keyboard.press("Control+f")
        everything = []
        for tab in await page.locator(".st-tab").all():
            await tab.click()
            await page.wait_for_timeout(250)  # Computers and Customize ask first
            if await tab.inner_text() not in ("Computers", "Customize"):  # yours, not Codoh's
                everything += await page.evaluate(names, ".st-content")
        fixed = ["Your computers", "Link a computer", "Arrange it yourself", "Ask your AI"]
        for miss in await page.evaluate(first, everything + fixed):
            found.append(f"Codoh's settings search: {miss}")
        for typed, name in (
            ("headset", "Microphone"),
            ("laptop", "Link a computer"),
            ("mods", "Ask your AI"),
            ("agents up to date", "Keep the agents up to date"),
        ):
            await goes(page, "Codoh", typed, name, ".st-content .st-lit")
        await context.close()
    return found


async def check_undo(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """What's deleted is back with one click, on each page that deletes something."""
    found: list[str] = []

    async def back(page, app: str, what: str, items: str, delete) -> None:
        before = await page.locator(items).all_inner_texts()
        await delete()
        undo = page.locator(".toast.with-action button")
        try:
            await undo.wait_for(timeout=2000)
            after = await page.locator(items).all_inner_texts()
            if len(after) != len(before) - 1:
                found.append(f"{app}: deleting {what} left {len(after)} of {len(before)}")
            await undo.click()
            await page.wait_for_timeout(300)
        except Exception as e:
            found.append(f"{app}: no Undo after deleting {what}: {str(e)[:80]}")
            return
        if await page.locator(items).all_inner_texts() != before:
            found.append(f"{app}: Undo didn't bring back {what}")

    async with gate:
        for name in ("commands", "modes", "roles"):
            items = f"#page-{name} .cmd"
            url = f"{at['abdoh']}?demo&page={name}"
            context, page = await fresh(browser, url, found, "Abdoh")

            async def delete(page=page, items=items) -> None:
                await page.locator(items).last.click()
                await page.locator(".modal .btn.danger").click()

            await back(page, "Abdoh", name, items, delete)
            await context.close()

        context, page = await fresh(browser, f"{at['abdoh']}?demo&page=memory", found, "Abdoh")
        facts = "#memory-list .memory-item"
        await back(page, "Abdoh", "a fact", facts,
                   lambda: page.locator(f"{facts} [title=Delete]").first.click())  # fmt: skip
        await context.close()

        url = f"{at['codoh']}?demo&chat=demo-1"
        context, page = await fresh(browser, url, found, "Codoh", (1300, 860))
        rows = ".cx-side .cx-chat-title"

        async def delete_chat() -> None:
            await page.locator(rows, has_text="Explain the project").click(button="right")
            await page.locator(".cx-menu").get_by_text("Delete", exact=False).first.click()

        await back(page, "Codoh", "a chat", rows, delete_chat)
        await context.close()
    return found


async def check_text_size(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Ctrl + - and 0; and nothing of Codoh is cut off or misplaced at any size (a zoomed window
    is one with fewer, bigger pixels)."""
    found: list[str] = []

    async with gate:
        context, page = await fresh(browser, f"{at['abdoh']}?demo", found, "Abdoh", (1500, 950))
        size = "getComputedStyle(document.documentElement).getPropertyValue('--text-size').trim()"
        for keys, want in (("Equal", "1.12"), ("Equal", "1.25"), ("Minus", "1.12"), ("0", "1")):
            await page.keyboard.press(f"Control+{keys}")
            if (now := await page.evaluate(size)) != want:
                found.append(f"Abdoh's text size: Ctrl+{keys} gives {now}, not {want}")
        await context.close()
        context, page = await fresh(browser, f"{at['codoh']}?demo&chat=demo-1", found, "Codoh")
        for keys, want in (("Equal", 110), ("Minus", 100), ("Minus", 90), ("0", 100)):
            await page.keyboard.press(f"Control+{keys}")
            await page.wait_for_timeout(60)
            if (now := await page.evaluate("textPercent()")) != want:
                found.append(f"Codoh's text size: Ctrl+{keys} gives {now}, not {want}")
        await context.close()

    inside = """(s) => { const n = document.querySelector(s); if (!n) return "isn't there";
      const r = n.getBoundingClientRect();
      const inside = r.left >= -1 && r.top >= -1 && r.right <= innerWidth + 1;
      return inside && r.bottom <= innerHeight + 1 ? "" : `is cut off: ${JSON.stringify(r)}`; }"""

    async def at_size(percent: int) -> None:
        size = (round(1380 * 100 / percent), round(900 * 100 / percent))
        async with gate:
            url = f"{at['codoh']}?demo&chat=demo-1"
            context, page = await fresh(browser, url, found, f"Codoh at {percent} %", size)

            async def look(selector: str) -> None:
                await page.wait_for_timeout(120)
                if wrong := await page.evaluate(inside, selector):
                    found.append(f"Codoh at {percent} %: {selector} {wrong}")

            await page.click("#cx-input")
            for typed in "@/":
                await page.keyboard.type(typed)
                await page.wait_for_timeout(150)
                menus = await page.evaluate("""() => [...document.querySelectorAll(
                  "[role=listbox]")].filter((n) => n.checkVisibility()).map((n) => {
                  const r = n.getBoundingClientRect();
                  return r.top >= -1 && r.left >= -1 && r.right <= innerWidth + 1
                    && r.bottom <= innerHeight + 1; })""")
                if menus != [True]:
                    found.append(f"Codoh at {percent} %: the {typed} list: {menus}")
                await page.keyboard.press("Backspace")
            await page.keyboard.press("Control+Backquote")
            await look(".cx-term")
            await look(".cx-composer, .cx-box, #cx-input")
            await context.close()

    await asyncio.gather(*(at_size(p) for p in (80, 125, 175)))
    return found


CHECKS = [check_text_size, check_keys, check_settings_search, check_undo]
