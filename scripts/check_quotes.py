"""Part of check_pages.py: a quoted part of a sent message leads back to where it's from, and the
message box's Improve button gives the prompt back both ways, in the window and on the phone."""

import asyncio

from check_arranging import fresh

LIT = """() => { const lit = CSS.highlights.get("cx-from");
  return lit ? [...lit].map((r) => r.toString()).join("") : ""; }"""
SIZE = (390, 844)
ANSWER = "gets the whole array as one argument"
FILE = "From the file src/forecast.ts, lines {}:\n{}"


def quoted(text: str, words: str) -> str:
    return "\n".join(f"> {line}" for line in text.split("\n")) + f"\n\n{words}"


async def check_quotes(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    found: list[str] = []
    async with gate:
        context, page = await fresh(browser, f"{at['codoh']}?demo&chat=demo-1", found, "Codoh")

        async def say(message: str):
            await page.evaluate("(m) => App.api.codoh_send('demo-1', m, '')", message)
            node = page.locator(".cx-msg", has_text=message.rsplit("\n", 1)[-1]).locator(
                ".cx-quote"
            )
            await node.wait_for()
            for _ in range(100):  # the reply has ended: nothing is drawn again meanwhile
                chats = await page.evaluate("Codoh.known().state.chats")
                if not next(c for c in chats if c["id"] == "demo-1").get("running"):
                    break
                await page.wait_for_timeout(100)
            return node

        async def lit(what: str, wanted: str) -> None:
            for _ in range(40):
                now = await page.evaluate(LIT)
                if wanted in now:
                    return
                await page.wait_for_timeout(50)
            found.append(f"Codoh, a quote of {what}: lit is {now!r}")

        node = await say(quoted(ANSWER, "Why is that so?"))
        await node.click()
        await lit("an answer", ANSWER)
        await page.locator("#cx-way-back").click()
        if await page.evaluate(LIT):
            found.append("Codoh: back at the message, the words stay lit")
        # with the keyboard; what isn't there any more only opens
        node = await say(quoted("words nobody ever said here", "And this one here?"))
        await node.focus()
        await node.press("Enter")
        if "open" not in (await node.get_attribute("class") or ""):
            found.append("Codoh: a quote that's from nowhere doesn't open")
        # a part of a file whose lines are somewhere else by now
        lines = await page.evaluate(
            "App.api.codoh_read_file(Codoh.folder(), 'src/forecast.ts', 1).then((r) => r.lines)"
        )
        n = next(i for i, line in enumerate(lines) if len(line.strip()) > 12 and i > 2)
        part = FILE.format(f"{n + 9}-{n + 10}", "\n".join(lines[n : n + 2]))
        node = await say(quoted(part, "Rename it."))
        await node.locator(".cx-quote-text").click()
        await lit("a file", lines[n].strip())
        # switched off: a click only opens it
        await page.evaluate("App.settings.quotes_lead_back = false")
        node = page.locator(".cx-quote").first
        await node.click()
        if "open" not in (await node.get_attribute("class") or ""):
            found.append("Codoh: switched off, a quote doesn't open")
        await context.close()

        context, page = await fresh(
            browser, f"{at['codoh_phone']}?demo&chat=c1", found, "Codoh", SIZE
        )
        said = await page.evaluate(
            "() => { const a = [...document.querySelectorAll('#pc-thread .pc-ai p')];"
            " return a.map((p) => p.innerText).find((t) => t.length > 20) || ''; }"
        )
        await page.locator("#pc-input").fill(quoted(said[:60], "Say more."))
        await page.locator("#pc-send").click()
        await page.locator(".pc-quote").last.click()
        await lit("an answer, on the phone", said[:60].strip(" .,:"))
        await page.locator("#cx-way-back").click()
        await context.close()
    return found


async def check_improve(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    found: list[str] = []
    mine = "make the chart faster and add a test for it"
    better = "1. Make the chart faster.\n2. Add a test for it."
    async with gate:
        for app, address, size in (
            ("Codoh", f"{at['codoh']}?demo&chat=demo-1", None),
            ("Codoh's phone", f"{at['codoh_phone']}?demo&chat=c1", SIZE),
        ):
            more = (size,) if size else ()
            context, page = await fresh(browser, address, found, "Codoh", *more)
            box = page.locator("#pc-input" if size else "#cx-input")
            button = page.locator("#pc-improve" if size else "#cx-improve")

            async def has(words: str, when: str, box=box, page=page, app=app) -> None:
                for _ in range(60):
                    if await box.input_value() == words:
                        return
                    await page.wait_for_timeout(50)
                found.append(f"{app}, Improve, {when}: {await box.input_value()!r}")

            await box.fill(mine)
            await button.click()
            await has(better, "pressed")
            await button.click()
            await has(mine, "pressed again: your own words")
            await button.click()
            await has(better, "and the better ones")
            # what you type meanwhile stays
            await box.fill(mine)
            await button.click()
            await box.fill("something else that I typed meanwhile")
            await page.wait_for_timeout(1300)
            if await box.input_value() != "something else that I typed meanwhile":
                found.append(f"{app}: Improve wrote over what was typed meanwhile")
            await context.close()
    return found


CHECKS = [check_quotes, check_improve]
