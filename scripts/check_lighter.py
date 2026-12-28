"""Part of check_pages.py: what ABDOH_EPIC_28.md changed works in real pages."""

import asyncio

from check_arranging import fresh


async def check_settings_follow(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """What's changed on the phone or by voice shows on the open Settings page, any value."""
    found: list[str] = []
    async with gate:
        url = f"{at['abdoh']}?demo&page=settings"
        context, page = await fresh(browser, url, found, "Abdoh")
        await page.locator("[data-part=conversation]").wait_for()
        await page.evaluate("document.querySelector('[data-part=conversation]').open = true")
        change = """async (changes) => {  // saved somewhere else, then the page is told
          await App.api.save_settings(changes);
          await settingChanged({ key: Object.keys(changes)[0], from: "phone" });
        }"""
        for changes, label, shown in (
            ({"claude": {"voice_reply_max_sentences": 11}}, "Longest spoken answer", "11"),
            ({"follow_up_seconds": 9}, "Seconds it keeps listening", "9"),
            ({"ink_seconds": 7}, "How long marks stay", "7"),
            ({"duck_percent": 45}, "Lowered volume percent", "45"),
            ({"max_record_seconds": 25}, "Longest request", "25"),
            ({"tts_rate": 210}, "Voice speed", "210"),
        ):
            await page.evaluate(change, changes)
            field = page.locator(f'#settings-content [aria-label="{label}"]')
            if (value := await field.input_value()) != shown:
                found.append(f"Settings: {label} shows {value}, not {shown}, changed elsewhere")
        if not await page.evaluate("document.querySelector('[data-part=conversation]').open"):
            found.append("Settings: a card closed when a setting changed elsewhere")
        # off and on again: your own number of seconds is back
        switch = page.locator('#settings-content [aria-label="Keep listening after a reply"]')
        for _ in range(2):
            await switch.evaluate("(n) => n.click()")
            await page.wait_for_timeout(150)
        field = page.locator('#settings-content [aria-label="Seconds it keeps listening"]')
        if await field.input_value() != "9":
            found.append("Settings: switching 'Keep listening' off and on loses your seconds")
        # what you're typing in stays
        await field.fill("1")
        await page.evaluate(change, {"duck_percent": 20})
        if await field.input_value() != "1":
            found.append("Settings: a change elsewhere takes away what you're typing")
        await context.close()
    return found


CHECKS = [
    check_settings_follow,
]
