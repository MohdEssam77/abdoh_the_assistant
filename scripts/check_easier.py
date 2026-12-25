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


CHECKS = [check_keys]
