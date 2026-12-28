"""Part of check_pages.py: what ABDOH_EPIC_28.md changed in Codoh works in real pages."""

import asyncio

from check_arranging import fresh

# How big the first working logo is, about 60 times a second for `ms` milliseconds
SIZES = """async (ms) => {
  const sizes = [], end = performance.now() + ms;
  while (performance.now() < end) {
    const logo = document.querySelector(".cx-chat-logo.running > *");
    const m = logo ? new DOMMatrix(getComputedStyle(logo).transform) : null;
    sizes.push(m ? Math.hypot(m.a, m.b) : 0);
    if (sizes.length === 40) window.redrawn = !!document.querySelector(".cx-find input")
      .dispatchEvent(new Event("input"));  // the list is drawn again in the middle
    await new Promise(requestAnimationFrame);
  }
  return sizes;
}"""


async def check_working_logo(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """The logo of a chat that works grows and shrinks without a jump, also when the list is drawn
    again meanwhile, and stays still when that's chosen."""
    found: list[str] = []
    async with gate:
        context, page = await fresh(
            browser, f"{at['codoh']}?demo&chat=demo-cloud&cloud=running", found, "Codoh"
        )
        await page.emulate_media(reduced_motion="no-preference")
        await page.locator(".cx-chat-logo.running").first.wait_for()
        await page.evaluate("Codoh.settingsChanged()")
        sizes = await page.evaluate(SIZES, 2700)
        steps = [abs(b - a) for a, b in zip(sizes, sizes[1:], strict=False)]
        if not 1.12 < max(sizes) < 1.15 or min(sizes) < 0.999:
            found.append(f"Codoh: the working logo is {min(sizes):.2f} to {max(sizes):.2f} big")
        if max(steps) > 0.045:
            found.append(f"Codoh: the working logo jumps by {max(steps):.3f}")
        await page.evaluate("""App.settings.working_logo = "still", Codoh.settingsChanged()""")
        if max(await page.evaluate(SIZES, 300)) != 1:
            found.append("Codoh: the working logo moves though it should stay still")
        await context.close()
    return found


async def check_stays(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """With "Stay where I am", three messages sent while reading further up move nothing; the
    button leads to the end and back. Without it, sending goes to the end."""
    found: list[str] = []
    async with gate:
        context, page = await fresh(browser, f"{at['codoh']}?demo&chat=demo-1", found, "Codoh")
        top = "document.querySelector('#cx-scroll').scrollTop"
        line = "document.querySelector('.cx-msg').getBoundingClientRect().top"
        await page.evaluate("App.settings.after_send = 'stay'")
        await page.evaluate(f"{top} = 60")
        before = await page.evaluate(line)
        for words in ("One more thing", "And another", "And the last"):
            await page.locator("#cx-input").click()
            await page.keyboard.type(words)
            await page.keyboard.press("Enter")
            await page.wait_for_timeout(250)
        if (now := await page.evaluate(line)) != before:
            found.append(f"Codoh: sending moved what you read from {before} to {now}")
        jump = page.locator("#cx-jump.says")
        if "Sent" not in await jump.inner_text():
            found.append("Codoh: the button doesn't say that the message went out")
        await jump.click()
        await page.locator("#cx-jump.back").click()
        if abs(await page.evaluate(line) - before) > 1:
            found.append("Codoh: 'Back to where I was' leads somewhere else")
        await page.evaluate("App.settings.after_send = 'end'")
        await page.locator("#cx-input").click()
        await page.keyboard.type("Now go down")
        await page.keyboard.press("Enter")
        await page.wait_for_timeout(250)
        if await page.evaluate("""() => { const s = document.querySelector("#cx-scroll");
          return s.scrollHeight - s.scrollTop - s.clientHeight; }""") > 160:  # fmt: skip
            found.append("Codoh: sending doesn't go to the end")
        await context.close()
    return found


CHECKS = [
    check_stays,
    check_working_logo,
]
