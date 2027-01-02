"""Part of check_pages.py: what makes the apps easier to use works in real pages
(ABDOH_EPIC_27.md): shortcuts, searches, undo, and what came with them."""

import asyncio
from datetime import datetime

from check_arranging import fresh
from playwright.async_api import TimeoutError as TooLate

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
      const missed = (n) => {
        input.value = n; input.dispatchEvent(new Event("input"));
        const row = document.querySelector(".find-row b");
        return row && row.textContent === n ? "" : `${n} -> ${row && row.textContent}`;
      };
      let left = [...new Set(names)];
      for (let i = 0; i < 20 && left.length; i += 1) {  // a busy computer is slower to index
        left = left.filter(missed);
        if (left.length) await new Promise((r) => setTimeout(r, 150));
      }
      out.push(...left.map(missed));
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


async def check_shortcuts(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """The list has every shortcut, called the same as in Python; pressing new keys changes one,
    and the old keys do nothing any more."""
    from abdoh.shortcuts import SHORTCUTS as ABDOHS
    from codoh.shortcuts import SHORTCUTS as CODOHS

    found: list[str] = []
    listed = """Object.fromEntries([...Keys.everywhere(), ...Keys.list()].map((s) =>
      [s.id, [s.group, s.label, s.usual, !!s.fixed]]))"""

    async def change(page, app: str, name: str, keys: str) -> str:
        row = page.locator(f".keys-list [data-keys='{name}']")
        await row.get_by_role("button", name="Change the keys").click()
        await page.keyboard.press(keys)
        await page.wait_for_timeout(120)
        return await row.locator(".keys-said").inner_text()

    async def same(page, app: str, table) -> None:
        there = await page.evaluate(listed)
        known = {s.id: [s.group, s.label, list(s.keys), s.fixed] for s in table}
        for name in there.keys() | known.keys():
            if there.get(name) != known.get(name):
                found.append(f"{app}'s {name}: page {there.get(name)}, Python {known.get(name)}")

    async with gate:
        context, page = await fresh(browser, f"{at['codoh']}?demo&chat=demo-1", found, "Codoh")
        await same(page, "Codoh", CODOHS)
        await page.keyboard.press("Control+Slash")
        await page.locator(".keys-list").wait_for()
        rows = await page.locator(".keys-list .row").count()
        if rows != len(CODOHS):
            found.append(f"Codoh's list of shortcuts has {rows} rows")
        if said := await change(page, "Codoh", "terminal", "Control+Shift+j"):
            found.append(f"Codoh: Ctrl+Shift+J for the terminal says {said}")
        if "is for text" not in await change(page, "Codoh", "side", "Control+c"):
            found.append("Codoh: Ctrl+C can be a shortcut")
        if "Search everything" not in await change(page, "Codoh", "side", "Control+k"):
            found.append("Codoh: taken keys aren't said")
        await page.get_by_role("button", name="Leave it").click()
        side = page.locator(".keys-list [data-keys='side']")
        await side.get_by_role("button", name="Change the keys").click()
        await page.keyboard.press("Escape")  # only the pressing ends, the settings stay
        await page.wait_for_timeout(120)
        if "Ctrl" not in await side.inner_text():
            found.append("Codoh: Esc while pressing keys changed something")
        await page.locator(".keys-search").fill("hide terminal")
        if await page.locator(".keys-list .row:visible").count() != 1:
            found.append("Codoh: the search in the shortcuts finds something else")
        await page.keyboard.press("Escape")
        await page.keyboard.press("Escape")
        await page.wait_for_timeout(200)
        await page.click("#cx-input")
        for keys, there in (("Control+Backquote", False), ("Control+Shift+j", True)):
            await page.keyboard.press(keys)
            await page.wait_for_timeout(250)
            if await page.evaluate(SHOWN, ".cx-term") is not there:
                found.append(f"Codoh: {keys} after the change: terminal {not there}")
        await context.close()

        context, page = await fresh(browser, f"{at['abdoh']}?demo", found, "Abdoh")
        await same(page, "Abdoh", ABDOHS)
        await page.keyboard.press("Control+Slash")
        await page.locator(".keys-list").wait_for()
        if said := await change(page, "Abdoh", "talk", "Control+Alt+j"):
            found.append(f"Abdoh: new keys to talk say {said}")
        hint = await page.locator("#composer-hint").text_content()
        if "Ctrl+Alt+J" not in hint:
            found.append(f"Abdoh's Home still says {hint}")
        await context.close()
    return found


async def check_backup(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Saving and loading a backup, from the row in Settings: what holds a password or lets the
    app do more isn't ticked by itself."""
    found: list[str] = []
    ticked = "[...document.querySelectorAll('.bk-part > input:checked')].map((i) => i.value)"

    async def go(page, app: str, row, save: list[str], load: list[str]) -> None:
        await row.get_by_role("button", name="Save…").click()
        await page.locator(".bk-parts").first.wait_for()
        if (now := await page.evaluate(ticked)) != save:
            found.append(f"{app}'s backup: ticked by itself to save: {now}")
        await page.locator(".modal-foot").last.get_by_role("button", name="Save…").click()
        await page.locator(".toast", has_text="Saved: ").first.wait_for(timeout=3000)
        await row.get_by_role("button", name="Load…").click()
        await page.locator(".bk-how").wait_for()
        if (now := await page.evaluate(ticked)) != load:
            found.append(f"{app}'s backup: ticked by itself to load: {now}")
        await page.locator(".modal-foot").last.get_by_role("button", name="Load").click()
        toast = page.locator(".toast", has_text="Loaded: ")
        await toast.wait_for(timeout=3000)
        await toast.get_by_role("button", name="Undo").click()

    async with gate:
        context, page = await fresh(browser, f"{at['abdoh']}?demo&page=settings", found, "Abdoh")
        row = page.locator("#settings-content .row", has_text="modes and more in one file")
        await go(page, "Abdoh", row, ["settings", "trust", "commands", "modes", "layout"],
                 ["settings", "commands", "modes", "add"])  # fmt: skip
        await context.close()
        context, page = await fresh(browser, f"{at['codoh']}?demo&chat=demo-1", found, "Codoh")
        await page.evaluate("window.openCodohSettings('general')")
        row = page.locator(".st-content .row", has_text="What you set up here in one file")
        await go(page, "Codoh", row, ["settings", "shortcuts"], ["settings", "themes", "add"])
        await context.close()
    return found


async def check_message_box(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Abdoh's message box: many lines, earlier messages, and what wasn't sent."""
    found: list[str] = []

    def wrong(what: str) -> None:
        found.append(f"Message box: {what}")

    async with gate:
        context, page = await fresh(browser, f"{at['abdoh']}?demo&page=home", found, "Abdoh")
        await page.evaluate("""() => { const real = App.api.send; window.sent = [];
          App.api.send = async (...a) => { sent.push(a); return real(...a); }; }""")
        box = page.locator("#prompt")
        one = (await box.bounding_box())["height"]
        lines = "\n".join(f"line {n}" for n in range(20))
        await box.fill(lines)
        tall = (await box.bounding_box())["height"]
        if not one * 3 < tall < 230:
            wrong(f"20 lines are {tall} px high (one is {one})")
        await box.press("Enter")
        if await page.evaluate("sent.map((a) => a[0])") != [lines]:
            wrong("20 lines weren't sent as they were")
        if (await box.bounding_box())["height"] != one:
            wrong("it stays high after sending")
        await page.locator(".msg.you", has_text="line 19").wait_for()
        await box.press("ArrowUp")
        if await box.input_value() != lines:
            wrong("↑ doesn't bring back the last message")
        await box.press("ArrowDown")
        await box.type("half a")
        await box.press("Shift+Enter")
        await box.type("thought")
        await page.wait_for_timeout(500)
        await page.reload(wait_until="networkidle")
        if await box.input_value() != "half a\nthought":
            wrong(f"what wasn't sent is {await box.input_value()!r} after a restart")
        if await page.locator("#send").is_disabled():
            wrong("what wasn't sent can't be sent after a restart")
        await context.close()

        # files: the clip, dropped on any page, pasted, too big, taken out, kept and sent
        context, page = await fresh(browser, f"{at['abdoh']}?demo&page=home", found, "Abdoh")
        await page.evaluate("""() => { window.sent = [];
          App.api.send = async (...a) => { sent.push(a); return sent.length > 1
            || { ok: false, error: "“Offer.pdf” isn't there any more." }; }; }""")
        names = page.locator("#prompt-files .box-file span")
        await page.click("#attach")
        await page.evaluate("showPage('memory')")
        drop = """([where, kind, name, size]) => {
          const data = new DataTransfer();
          const file = new File(["hello"], name, { type: "text/plain" });
          if (size) Object.defineProperty(file, "size", { value: size });
          data.items.add(file);
          const event = kind === "paste"
            ? new ClipboardEvent("paste", { clipboardData: data, bubbles: true, cancelable: true })
            : new DragEvent("drop", { dataTransfer: data, bubbles: true, cancelable: true });
          if (size) Object.defineProperty(event, "dataTransfer",
            { value: { types: ["Files"], files: [file] } });
          return document.querySelector(where).dispatchEvent(event); }"""
        if await page.evaluate(drop, ["#page-memory", "drop", "notes.txt", 0]):
            wrong("a dropped file would open over the page")
        await names.nth(2).wait_for()
        if await page.evaluate("document.querySelector('.page.active').id") != "page-home":
            wrong("a file dropped on another page doesn't show the message box")
        await page.evaluate(drop, ["#prompt", "paste", "image.png", 0])
        await names.nth(3).wait_for()
        await page.evaluate(drop, ["#prompt", "drop", "film.mp4", 30_000_000])
        if not await page.locator(".toast", has_text="Use the clip").count():
            wrong("a file that's too big isn't said")
        if not await page.locator("#send").is_disabled():
            wrong("files without a word can be sent")
        await page.click('[aria-label="Leave out notes.txt"]')
        await page.fill("#prompt", "Sum these up")
        await page.press("#prompt", "Enter")
        await page.locator(".toast", has_text="isn't there any more").wait_for()
        kept = [await page.locator("#prompt").input_value(), await names.all_inner_texts()]
        if kept != ["Sum these up", ["Offer.pdf", "receipt.png", "image.png"]]:
            wrong(f"after a message that couldn't go, the box has {kept}")
        await page.press("#prompt", "Enter")
        paths = await page.evaluate("sent[1][1].map((p) => p.split('\\\\').pop())")
        if paths != ["Offer.pdf", "receipt.png", "image.png"] or await names.count():
            wrong(f"sent {paths}, {await names.count()} files are still there")
        await page.evaluate("addHistory('You: Sum these up [sent Offer.pdf, a.png]')")
        if await page.locator(".msg.you").last.locator(".sent-open").count() != 2:
            wrong("a message doesn't show its files")
        await context.close()
    return found


async def check_quick_box(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """The small box to type to Abdoh from any app, and the keys it suggests."""
    found: list[str] = []

    def wrong(what: str) -> None:
        found.append(f"Quick box: {what}")

    async with gate:
        context, page = await fresh(browser, f"{at['abdoh']}?demo&page=home", found, "Abdoh")
        worn = await page.evaluate("getComputedStyle(document.documentElement)"
                                   ".getPropertyValue('--accent').trim()")  # fmt: skip
        await page.evaluate("showPage('settings')")
        await page.keyboard.press("Control+Slash")
        row = page.locator(".keys-list [data-keys='quick']")
        await row.get_by_role("button", name="Use Ctrl+Shift+Space").click()
        await page.wait_for_timeout(120)
        if "Space" not in await row.locator(".keys-now").inner_text():
            wrong("the suggested keys aren't taken")
        if await row.get_by_role("button", name="Use Ctrl").count():
            wrong("keys are still suggested when it has some")

        url = at["abdoh"].replace("index.html", "quick.html")
        await page.set_viewport_size({"width": 640, "height": 620})
        await page.goto(f"{url}?demo", wait_until="networkidle")
        if await page.evaluate("document.activeElement.id") != "text":
            wrong("the cursor isn't in it")
        colour = "getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()"
        try:
            await page.wait_for_function(f"(worn) => {colour} === worn", arg=worn, timeout=3000)
        except TooLate:
            wrong("it doesn't wear Abdoh's colours")
        await page.evaluate("""() => { window.seen = [];
          const said = document.querySelector("#said"), look = () => seen.push(said.textContent);
          new MutationObserver(look).observe(said, { childList: true }); }""")
        await page.keyboard.type("one")
        await page.keyboard.press("Shift+Enter")
        await page.keyboard.type("two")
        await page.keyboard.press("Enter")
        if await page.evaluate("window.sent_") != "one\ntwo":
            wrong(f"it sent {await page.evaluate('window.sent_')!r}")
        await page.locator("#said", has_text="Before that you're free.").wait_for()
        if not await page.evaluate("seen.some((t) => t.endsWith('about the offer.'))"):
            wrong("the answer isn't shown as it comes")
        await page.locator("#state", has_text="Esc closes this").wait_for()
        await page.keyboard.press("Escape")
        await page.click("#open")
        if not await page.evaluate("window.closed_ && window.opened_"):
            wrong("Esc or Open in Abdoh does nothing")
        await context.close()
    return found


async def check_quiet_hours(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """The switch and the two times, in Settings and on the phone."""
    found: list[str] = []
    async with gate:
        for app, url in (("Abdoh", f"{at['abdoh']}?demo&page=settings"),
                         ("Abdoh's phone", f"{at['abdoh_phone']}?demo")):  # fmt: skip
            size = (390, 844) if "phone" in app else (1200, 860)
            context, page = await fresh(browser, url, found, app, size)
            if "phone" in app:
                await page.evaluate("openSettings()")
            row = page.locator(".time-range")
            await row.wait_for()
            start = row.locator("input[type=time]").first
            await start.fill("07:30")
            await start.blur()
            if "two different" not in await row.inner_text():
                found.append(f"{app}: quiet from 07:30 to 07:30 says nothing")
            await start.fill("22:15")
            await start.press("Enter")
            await page.locator(".toast", has_text="22:15").first.wait_for()
            await row.locator(".switch").click()
            await page.wait_for_timeout(150)
            if not await start.is_disabled() or await start.input_value() != "22:15":
                found.append(f"{app}: off doesn't keep the times")
            await context.close()
    return found


async def check_everything(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Ctrl+K in Abdoh: a page, a command, one with a gap, a mode, a lamp, a setting, a question."""
    found: list[str] = []

    def wrong(what: str) -> None:
        found.append(f"Abdoh's Ctrl+K: {what}")

    async with gate:
        context, page = await fresh(browser, f"{at['abdoh']}?demo&page=home", found, "Abdoh")
        commands = await page.evaluate("App.api.commands().then((c) => c.commands)")
        gap = next(c for c in commands if "{" in c["triggers"][0])
        plain = next(c for c in commands if "{" not in c["triggers"][0])
        await page.evaluate("""() => { window.did = [];
          for (const what of ['run_command', 'activate_mode', 'set_lamp', 'send']) {
            const real = App.api[what];
            App.api[what] = async (...a) => { did.push([what, ...a]); return real(...a); }; } }""")

        async def go(typed: str, kind: str, keys: str = "Enter") -> None:
            await page.keyboard.press("Control+k")
            box = page.locator(".cx-palette-box")
            await box.wait_for()
            await page.locator(".cx-palette-kind", has_text="Command").first.wait_for()
            await box.fill(typed)
            row = page.locator(".cx-palette-row.on")
            if keys == "ArrowUp":  # the last line
                row = page.locator(".cx-palette-row").last
                await row.click()
                return
            first = await row.locator(".cx-palette-kind").inner_text()
            if first != kind:
                wrong(f"“{typed}” finds a {first} first, not a {kind}")
            await page.keyboard.press(keys)
            await page.wait_for_timeout(80)

        await go("lamps", "Page")
        if await page.evaluate("App.current") != "lamps":
            wrong("a page isn't opened")
        await go(plain["name"], "Command")
        await go("Desk lamp off", "Lamp")
        await go(gap["name"], "Command")
        typed = await page.locator("#prompt").input_value()
        if not typed or not gap["triggers"][0].startswith(typed):
            wrong(f"a command with a gap puts {typed!r} into the box")
        await page.fill("#prompt", "")
        await go("quiet hours", "Setting")
        await page.locator(".row.lit", has_text="Quiet hours").wait_for()
        await go("remember things", "Setting")
        await page.locator(".row.lit", has_text="Remember things about me").wait_for()
        await go("how old is the moon", "Ask", "ArrowUp")
        did = await page.evaluate("did")
        wanted = [["run_command", plain["name"]], ["set_lamp", "Desk lamp", "off"],
                  ["send", "how old is the moon"]]  # fmt: skip
        if did != wanted:
            wrong(f"it did {did}")
        await context.close()
    return found


async def check_describe(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A command and a mode described in your own words: filled in, never saved by itself."""
    found: list[str] = []
    async with gate:
        for kind, wanted in (("command", "Work time"), ("mode", "Cinema")):
            url = f"{at['abdoh']}?demo&page={kind}s"
            context, page = await fresh(browser, url, found, "Abdoh")
            await page.evaluate("""(kind) => { window.saved = 0;
              App.api[`save_${kind}`] = async () => { saved += 1; return { ok: false }; }; }""",
                                kind)  # fmt: skip
            await page.click(f"#{'cmd' if kind == 'command' else 'mode'}-new")
            box, go = page.locator(".describe textarea"), page.locator(".describe .btn")
            if not await go.is_disabled():
                found.append(f"Describe a {kind}: it can be sent empty")
            await box.fill("nothing useful")
            await box.press("Enter")
            await page.locator(".describe-note.bad", has_text="step by step").wait_for()
            await box.fill("something")
            await go.evaluate("(b) => { b.click(); b.click(); }")  # and at once: Cancel
            await page.wait_for_timeout(700)
            if await page.locator("[aria-label=Name]").input_value():
                found.append(f"Describe a {kind}: Cancel doesn't stop it")
            await go.click()
            await page.locator(".describe-note", has_text="Left out: fly to the moon").wait_for()
            name = await page.locator("[aria-label=Name]").input_value()
            if name != wanted or await page.evaluate("saved"):
                found.append(f"Describe a {kind}: {name!r}, saved by itself")
            types = await page.evaluate("""[...document.querySelectorAll('.action-row select')]
              .map((s) => s.value + (s.querySelector('[value=ask]') ? '+' : ''))""")
            expected = ["open_app+", "volume+", "ask+"] if kind == "command" else ["open_app"]
            if types != expected:
                found.append(f"Describe a {kind}: its steps are {types}")
            await context.close()
    return found


async def check_messages(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """The buttons on messages: with the mouse, the keyboard, and a long press on the phone."""
    found: list[str] = []
    async with gate:
        context, page = await fresh(browser, f"{at['abdoh']}?demo&page=home", found, "Abdoh")
        await page.evaluate("""() => { window.did = [];
          for (const what of ['send', 'say_again'])
            App.api[what] = async (...a) => { did.push([what, ...a]); return true; };
          addHistory('Abdoh: It is ten.'); addHistory('You: open Slack and be quiet.'); }""")
        await page.wait_for_function("""() => { const c = document.querySelector('#chat');
          const down = c.scrollTop + c.clientHeight > c.scrollHeight - 2, at = performance.now();
          if (!down || c.scrollTop !== window.was) { window.was = c.scrollTop; window.since = at; }
          return down && at - window.since > 300; }""")  # scrolled down, and it stays there
        mine = page.locator(".msg.you").last
        his = page.locator(".msg.abdoh:not(.chat-card):not(.typing)").last
        tall = await mine.evaluate("(m) => m.offsetHeight")

        async def press(message, title: str) -> None:
            """The button of a message: pointed at again when the page moved meanwhile."""
            for left in range(5, -1, -1):
                await message.hover()
                try:
                    return await page.click(f".msg-bar [title^='{title}']", timeout=1500)
                except TooLate:
                    if not left:
                        raise

        await press(his, "Say it again")
        await mine.hover()
        if await page.locator(".msg-bar").count() != 1:
            found.append("Message buttons: not one bar")
        if await mine.evaluate("(m) => m.offsetHeight") != tall:
            found.append("Message buttons: the message moves")
        await press(mine, "Ask again")
        await press(mine, "Edit")
        if await page.locator("#prompt").input_value() != "open Slack and be quiet.":
            found.append("Message buttons: Edit doesn't fill the box")
        if await page.evaluate("did") != [["say_again", "It is ten."],
                                          ["send", "open Slack and be quiet."]]:  # fmt: skip
            found.append(f"Message buttons: {await page.evaluate('did')}")
        await page.mouse.move(5, 5)
        await page.evaluate("document.querySelector('.msg[tabindex=\"0\"]').focus()")
        for key in ("ArrowUp", "ArrowDown", "ArrowLeft", "Enter"):  # the last button: a command
            await page.keyboard.press(key)
        await page.locator(".describe").wait_for()
        said = await page.locator(".describe textarea").input_value()
        phrases = await page.locator(".modal .chips, .modal .chips-input").first.inner_text()
        if said != "open Slack and be quiet." or "open Slack and be quiet" not in phrases:
            found.append(f"Make this a command: {said!r}, {phrases!r}")
        await context.close()

        context = await browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True)
        page = await context.new_page()
        page.on("pageerror", lambda e: found.append(f"Abdoh's phone: {e}"))
        await page.goto(f"{at['abdoh_phone']}?demo")
        await page.locator(".msg.abdoh .text").last.wait_for()
        for who, wanted in (("you", ["Copy", "Ask again", "Edit"]),
                            ("abdoh", ["Copy", "Say it again"])):  # fmt: skip
            node = page.locator(f".msg.{who}:not(.media):not(:has(.sent-file)) .text").last
            await node.evaluate("""(n) => { n.scrollIntoView({ block: 'center' });
              setTimeout(() => { const r = n.getBoundingClientRect();
                const touch = new Touch({ identifier: 1, target: n, clientX: r.x, clientY: r.y });
                const all = { bubbles: true, touches: [touch], changedTouches: [touch] };
                n.dispatchEvent(new TouchEvent('touchstart', all)); }, 200); }""")
            await page.locator("#message").wait_for()
            choices = await page.locator("#message-choices .sheet-button").all_inner_texts()
            if choices != wanted:
                found.append(f"Abdoh's phone: a long press on {who} offers {choices}")
            if who == "you":
                await page.click("#message-choices button >> nth=2")
                if not await page.locator("#text").input_value():
                    found.append("Abdoh's phone: Edit doesn't fill the box")
        await context.close()
    return found


async def check_own_keys(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Keys for a command and a mode: from Save on, shown on the card and in the list."""
    found: list[str] = []
    async with gate:
        for kind, keys, shown in (("command", "Control+Alt+j", "CtrlAltJ"),
                                  ("mode", "Control+Alt+w", "CtrlAltW")):  # fmt: skip
            url = f"{at['abdoh']}?demo&page={kind}s"
            context, page = await fresh(browser, url, found, "Abdoh")
            cards = page.locator(f"#{'cmd' if kind == 'command' else 'mode'}-list .cmd")
            name = await cards.first.locator(".cmd-name").inner_text()
            card = cards.filter(has=page.get_by_text(name, exact=True))
            await card.locator(".cmd-name").click()
            field = page.locator(".modal .keys-field")
            await field.get_by_role("button", name="Change the keys").click()
            await page.keyboard.press("Control+k")
            await field.get_by_role("button", name="Leave it").click()  # Ctrl+K is the search's
            await field.get_by_role("button", name="Change the keys").click()
            await page.keyboard.press(keys)
            await field.locator(".keys").wait_for()
            if await page.evaluate("Keys.everywhere().length") != 2:
                found.append(f"Keys for a {kind}: kept before Save")
            await page.locator(".modal .btn", has_text="Save").last.click()
            await card.locator(".keys").wait_for()
            if (got := await card.locator(".keys").inner_text()).replace("\n", "") != shown:
                found.append(f"Keys for a {kind}: its card shows {got!r}")
            await page.evaluate("showPage('settings')")
            row = page.locator(f".keys-list [data-keys='{kind}:{name}']")
            await row.wait_for(state="attached")
            await page.evaluate("showSetting('Shortcuts')")
            await row.locator(".keys-x").click()
            if "No keys" not in await row.inner_text():
                found.append(f"Keys for a {kind}: the list can't take them away")
            await context.close()
    return found


async def check_lists(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """The search over a long list, in memory's days, in today's conversation, on the phone."""
    found: list[str] = []
    visible = "[...document.querySelectorAll(%r)].filter((n) => n.offsetParent).length"

    async def types(page, box, word: str, rows: str, what: str) -> None:
        await box.fill("")
        before = await page.evaluate(visible % rows)
        await box.fill(word)
        after = await page.evaluate(visible % rows)
        if not 0 < after < before:
            found.append(f"The search on {what}: {before} rows, and {after} with “{word}”")
        await box.fill("zzzz")
        if (
            await page.evaluate(visible % rows)
            or "Nothing" not in await box.locator("xpath=..").inner_text()
        ):
            found.append(f"The search on {what} doesn't say when there's nothing")
        await box.press("Escape")
        if await page.evaluate(visible % rows) != before:
            found.append(f"The search on {what}: Esc doesn't bring everything back")

    async with gate:
        context, page = await fresh(browser, f"{at['abdoh']}?demo&page=modes", found, "Abdoh")
        if await page.locator("#page-modes .find-box").is_visible():
            found.append("A short list of modes has a search")
        await page.evaluate("""async () => { const real = App.api.modes;
          App.api.modes = async () => { const r = await real(), more = [...Array(9).keys()];
            r.modes = [...r.modes, ...more.map((i) => ({ ...r.modes[0], name: `Extra ${i}` }))];
            return r; };
          showPage('home'); showPage('modes'); }""")  # fmt: skip
        box = page.locator("#page-modes .find-box input")
        await box.wait_for()
        await types(page, box, "extra 3", "#mode-list > .cmd", "Modes")
        for name, word, rows in (("permissions", "youtube", "#perm-content .row"),
                                 ("connectors", "todoist", ".cn-grid > *")):  # fmt: skip
            await page.evaluate("(name) => showPage(name)", name)
            box = page.locator(f"#page-{name} .find-box input")
            await box.wait_for()
            await box.fill(word)
            await page.evaluate("App.pages[App.current].settingsChanged()")  # drawn again
            if not await box.evaluate("(n) => n === document.activeElement && !!n.value"):
                found.append(f"The search on {name} loses what you type when the page changes")
            await types(page, box, word, rows, name)
        await page.evaluate("showPage('memory')")
        days = page.locator("#conv-search input")
        await days.wait_for()
        said = await page.evaluate("""async () => { const all = await App.api.conversations();
          for (const { date } of all.days) { const day = await App.api.conversation_day(date);
            if ((day.exchanges || []).length) return day.exchanges[0].you; } }""")  # fmt: skip
        word = max(said.split(), key=len).strip(".,?!")
        await days.fill(word)
        line = page.locator(".conv-line").first
        await line.wait_for()
        if not await line.locator("mark").count():
            found.append("Memory: the found line isn't marked")
        await line.click()
        await page.locator(".conv-day .conv-exchange.lit").wait_for()
        await page.keyboard.press("Escape")
        await page.evaluate("showPage('home'); addHistory('Abdoh: pebble one'); "
                            "addHistory('You: Pebble two')")  # fmt: skip
        await page.keyboard.press("Control+f")
        await page.keyboard.type("pebble")
        count = page.locator(".cx-find-count")
        first = await count.inner_text()
        await page.keyboard.press("Shift+Enter")
        last = await count.inner_text()
        many = first.split()[-1]
        if not first.startswith("1 of") or int(many) < 2 or last != f"{many} of {many}":
            found.append(f"Ctrl+F on Home: {first!r}, then {last!r}")
        await page.keyboard.press("Escape")
        if await page.locator("#cx-find").count():
            found.append("Ctrl+F on Home: Esc doesn't close it")
        await context.close()

        context = await browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True)
        page = await context.new_page()
        page.on("pageerror", lambda e: found.append(f"Abdoh's phone: {e}"))
        await page.goto(f"{at['abdoh_phone']}?demo")
        await page.locator(".msg.abdoh .text").last.wait_for()
        await page.evaluate("openControls()")
        box = page.locator("#controls .find-box input")
        await box.wait_for()
        await page.locator(".lamp-row, #lamps > *").first.wait_for(state="attached")
        await types(page, box, "lamp", "#controls-parts > *", "the phone's controls")
        await page.click("#controls-close")
        await page.evaluate("findInChat()")
        await page.locator(".cx-find-input").fill("jazz")
        if not (await page.locator(".cx-find-count").inner_text()).startswith("1 of"):
            found.append("Abdoh's phone: the conversation's search finds nothing")
        wide = await page.evaluate(
            "document.querySelector('#cx-find').getBoundingClientRect().right"
        )
        if wide > 390:
            found.append("Abdoh's phone: the search is wider than the screen")
        await context.close()
    return found


async def check_prompts(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Codoh's saved prompts: the / menu, their blanks, saving, changing and undoing; the phone."""
    found: list[str] = []

    def wrong(what: str) -> None:
        found.append(f"Saved prompts: {what}")

    async with gate:
        context, page = await fresh(
            browser, f"{at['codoh']}?demo&chat=demo-4&steps=done", found, "Codoh"
        )
        box = page.locator("#cx-input")
        picked = "(b => b.value.slice(b.selectionStart, b.selectionEnd))(document.activeElement)"
        await box.click()
        await box.press("/")
        yours = page.locator(".cx-slash", has_text="New forecast source")
        await yours.wait_for()
        if await page.locator("#cx-mentions .cx-menu-title").first.inner_text() != "Yours":
            wrong("yours don't come first")
        await box.type("forec")
        await box.press("Enter")
        if await page.evaluate(picked) != "{source}":
            wrong(f"after picking one, {await page.evaluate(picked)!r} is selected")
        await page.keyboard.type("DWD")
        await box.press("Tab")
        if await page.evaluate(picked) != "{address}":
            wrong("Tab doesn't go to the next blank")
        await page.keyboard.type("dwd.de")
        value = await box.input_value()
        if not value.startswith("Add DWD as a forecast") or "address: dwd.de\n" not in value:
            wrong(f"filled in, it says {value!r}")
        await box.press("Tab")
        if await page.evaluate("document.activeElement.id") == "cx-input":
            wrong("Tab is caught when nothing is left to fill in")
        await box.fill("")  # typed whole, a command comes before a prompt that starts like it
        await box.type("/review")
        await box.press("Enter")
        if await box.input_value() != "/review ":
            wrong(f"/review and Enter gave {await box.input_value()!r}")
        await box.fill("")

        message = page.locator(".cx-msg.user").last
        await message.hover()
        await message.get_by_role("button", name="Save as a prompt").click()
        form = page.locator(".modal")
        await form.locator("input[type=text]").fill("From a message")
        await form.locator("input[type=checkbox]").check()
        await form.get_by_role("button", name="Save").click()
        await page.locator(".toast", has_text="is saved").wait_for()
        await page.click("#cx-box-more")
        await page.locator(".cx-menu-item", has_text="Your prompts").click()
        row = page.locator(".cx-prompt", has_text="From a message")
        if "Only in weather-app" not in await row.inner_text():
            wrong("one for this project doesn't say so")
        await row.get_by_role("button", name="Delete").click()
        await page.locator(".toast", has_text="is deleted").get_by_role("button").click()
        await row.wait_for()
        await page.locator(".cx-prompt-use", has_text="Explain it simply").click()
        if await page.evaluate(picked) != "{what}":
            wrong("one from the list isn't put in the box")
        await context.close()

        context, page = await fresh(
            browser, f"{at['codoh_phone']}?demo&chat=c2", found, "Phone", (390, 844)
        )
        box = page.locator("#pc-input")
        await box.click()
        await box.type("/exp")
        await page.locator(".pc-slash", has_text="Explain it simply").click()
        await page.get_by_label("what", exact=True).fill("the form")
        await page.get_by_role("button", name="Put it in").click()
        if not (await box.input_value()).startswith("Explain the form as if"):
            wrong(f"the phone's message says {await box.input_value()!r}")
        await context.close()
    return found


async def check_defaults(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """What a project's new chats start with: chosen, taken from the chat, worn, and as usual."""
    found: list[str] = []

    def wrong(what: str) -> None:
        found.append(f"Project defaults: {what}")

    async with gate:
        context, page = await fresh(browser, f"{at['codoh']}?demo&chat=demo-1", found, "Codoh")
        project = page.locator(".cx-project", has_text="weather-app").first

        async def dialog():
            await project.hover()
            await project.locator(".cx-project-head").get_by_role("button", name="More").click()
            await page.locator(".cx-menu-item", has_text="New chats here").click()
            await page.locator(".cx-defaults").wait_for()

        await dialog()
        pick = page.locator(".modal")
        await pick.get_by_label("Model").select_option(label="GPT-6.2 mini")
        await pick.get_by_label("Access").select_option(label="Full access")
        if "without asking" not in await pick.locator(".cx-default-warn").inner_text():
            wrong("Full access has no warning")
        await pick.get_by_role("button", name="Save").click()
        await page.locator(".toast", has_text="GPT-6.2 mini · Full access").wait_for()
        before = await page.evaluate("document.querySelector('#cx-input').dataset.chat")
        await page.locator(".cx-new").click()
        await page.wait_for_function(
            "(b) => document.querySelector('#cx-input').dataset.chat !== b", arg=before
        )
        pills = [await page.locator(p).inner_text() for p in ("#cx-model-pill", "#cx-mode-pill")]
        if "GPT-6.2 mini" not in pills[0] or "Full" not in pills[1]:
            wrong(f"a new chat has {pills}")
        await dialog()
        if await pick.get_by_label("Access").input_value() != "full":
            wrong("the dialog doesn't show what's chosen")
        await pick.get_by_label("Effort").select_option(label="Low")
        await pick.get_by_role("button", name="Same as this chat").click()
        if await pick.get_by_label("Effort").input_value() != "":
            wrong("“Same as this chat” doesn't take the chat's effort")
        await pick.get_by_role("button", name="All as usual").click()
        await page.locator(".toast", has_text="start as usual").wait_for()
        await context.close()
    return found


async def check_search(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Words inside every chat: in the list, in Ctrl+K, from one to its message; the phone."""
    found: list[str] = []

    def wrong(what: str) -> None:
        found.append(f"Search in chats: {what}")

    async with gate:
        context, page = await fresh(browser, f"{at['codoh']}?demo&chat=demo-2", found, "Codoh")
        box = page.get_by_label("Search chats")
        await box.fill("no")
        await page.wait_for_timeout(300)
        if await page.locator(".cx-found-head").count():
            wrong("two letters are searched for already")
        await box.fill("temperature spread")
        hit = page.locator(".cx-found-hit").first
        await hit.wait_for()
        await box.dispatch_event("input")  # the list again, and nothing in it changed
        if not await hit.is_visible():
            wrong("what was found is gone when the list is looked at again")
        if "No titles match." not in await page.locator(".cx-projects").inner_text():
            wrong("no word about the titles")
        await hit.click()
        bar = page.locator(".cx-find-input")
        await bar.wait_for()
        if await bar.input_value() != "temperature spread":
            wrong(f"Ctrl+F's bar has {await bar.input_value()!r}")
        marks = "[...(CSS.highlights.get('cx-find-now') || [])].map(String).join()"
        if (await page.evaluate(marks)).lower() not in ("spread", "temperature"):
            wrong(f"what's marked in the message is {await page.evaluate(marks)!r}")
        if await page.get_by_label("Search chats").input_value() != "temperature spread":
            wrong("the search is gone after opening a message")
        await box.press("Escape")
        await hit.wait_for(state="detached")
        await box.fill("nothing like this anywhere")
        await page.get_by_text("Nothing in the messages.").wait_for()
        await box.fill("")
        await page.keyboard.press("Control+k")
        await page.locator(".cx-palette-box").fill("hourly data")
        message = page.get_by_text("Message", exact=True)
        row = page.locator("[role=option]", has=message).first
        await row.wait_for()
        await row.click()
        words = "document.querySelector('.cx-find-input')?.value === 'hourly data'"
        await page.wait_for_function(words)  # Ctrl+K's message opens with its words
        await context.close()

        context, page = await fresh(
            browser, f"{at['codoh_phone']}?demo", found, "Phone", (390, 844)
        )
        await page.get_by_label("Search chats").fill("regression test")
        await page.locator(".pc-found-hit").first.click()
        await page.locator("#pc-input").wait_for()
        await context.close()
    return found


async def check_search_places(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Inside the project's files, the changed ones, branches, skills and the terminal."""
    found: list[str] = []

    def wrong(what: str) -> None:
        found.append(f"Search in lists: {what}")

    async with gate:
        address = f"{at['codoh']}?demo&chat=demo-1&change=many"
        context, page = await fresh(browser, address, found, "Codoh")
        await page.keyboard.press("Control+Alt+b")
        await page.locator(".cx-insp-tab", has_text="Files").click()
        await page.get_by_role("button", name="In the text").click()
        await page.get_by_label("Find words in the files").fill("math.max")
        line = page.locator(".cx-text-line").first
        await line.wait_for()
        if await line.locator("mark").inner_text() != "Math.max":
            wrong("the words aren't marked in a file's line")
        await line.click()
        await page.locator("#cx-pane-preview .cx-prev-body").wait_for()

        await page.locator(".cx-insp-tab", has_text="Changes").click()
        shown = page.locator(".cx-scm-file:visible")
        everything = page.locator("#cx-changes-list .cx-scm-ghead [title^='Discard all']")
        await everything.wait_for()
        await page.locator(".cx-scm-ghead", has_text="Changes").click()  # folded
        await page.get_by_label("Search changed files").fill("chart")
        await page.wait_for_function(
            "document.querySelectorAll('.cx-scm-file:not([hidden])').length === 3"
        )
        if await everything.is_visible():
            wrong("“Discard all” shows while only some of the files do")
        await page.get_by_label("Search changed files").press("Escape")
        await page.wait_for_function("!document.querySelector('.cx-changes-list.looking')")
        await page.locator(".cx-scm-ghead", has_text="Changes").click()
        await shown.nth(7).wait_for()

        await page.locator(".cx-scm-branch").click()
        await page.get_by_label("Search branches").fill("week")
        rows = page.locator(".cx-menu-item:visible", has_text="feature/")
        if await rows.count() != 1:
            wrong(f"{await rows.count()} branches fit “week”")
        await page.get_by_label("Search branches").press("Enter")
        await page.locator(".toast", has_text="feature/week-view").wait_for()

        await page.locator("#cx-input").click()
        await page.keyboard.press("Control+`")
        await page.locator("#cx-term-in").fill("npm test")
        await page.locator("#cx-term-in").press("Enter")
        await page.locator(".cx-term-line").first.wait_for()
        await page.keyboard.press("Control+f")
        bar = page.get_by_role("textbox", name="Find in the terminal")
        await bar.fill("npm")
        if "of" not in await page.locator(".cx-find-count").inner_text():
            wrong("Ctrl+F finds nothing in the terminal")
        await bar.press("Escape")
        if not await page.evaluate("document.activeElement.id === 'cx-term-in'"):
            wrong("Escape doesn't go back to the terminal")
        await context.close()

        address = f"{at['codoh_phone']}?demo&chat=c2"
        context, page = await fresh(browser, address, found, "Phone", (390, 844))
        await page.get_by_role("tab", name="Files").click()
        await page.get_by_label("Find a file").fill("useState")
        await page.locator(".pc-entry", has_text="useTheme.ts:").first.click()
        await page.locator(".pc-viewer").wait_for()
        await context.close()
    return found


async def check_later(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A message for later: chosen on the send button, changed, dropped, missed; the phone."""
    found: list[str] = []

    def wrong(what: str) -> None:
        found.append(f"Send later: {what}")

    async with gate:
        address = f"{at['codoh']}?demo&chat=demo-1&late"
        context, page = await fresh(browser, address, found, "Codoh")
        # (in the afternoon: at half past one at night, 2 AM is too soon for the computer to sleep)
        await page.clock.set_system_time(datetime.now().replace(hour=15, minute=0))
        box, send = page.locator("#cx-input"), page.locator("#cx-send")
        await box.fill("Then run the long tests")
        await send.click(button="right")
        await page.get_by_role("menuitem", name="Tonight at 2 AM").click()
        waits = page.locator(".cx-later-item", has_text="Goes")
        await waits.wait_for()
        if "2 AM" not in await waits.inner_text() or await box.input_value():
            wrong(f"after choosing: {await waits.inner_text()!r}, {await box.input_value()!r}")
        await page.locator(
            ".cx-chat-row.active .cx-goes-on, .cx-chat-row .cx-goes-on"
        ).first.wait_for()
        await waits.get_by_text("Wake it up for this").click()
        await page.wait_for_function(
            "document.querySelectorAll('.cx-later-tick input')[0].checked === true"
        )

        await waits.get_by_role("button", name="Change").click()
        form = page.locator(".modal")
        await form.get_by_label("The message").fill("Run every test")
        when = form.get_by_label("When")
        for words, told in (("soonish", "Not clear yet"), ("1 jan 2020", "already over")):
            await when.fill(words)
            if told not in await form.locator(".when-note").inner_text():
                wrong(f"{words!r} as its time: {await form.locator('.when-note').inner_text()!r}")
        await form.get_by_role("button", name="Save").click()
        if not await form.is_visible():
            wrong("a time that's over was taken")
        # by hand: the day after, half an hour later, then in words
        await when.fill("tomorrow 9")
        value = "document.querySelector('.modal .when').value"
        first = await page.evaluate(value)
        await form.locator(".when-day.on + .when-day").click()
        for _ in range(6):
            await form.get_by_role("button", name="Five minutes later").click()
        second = await page.evaluate(value)
        if (
            not first.endswith("T09:00")
            or not second.endswith("T09:30")
            or first[:10] >= second[:10]
        ):
            wrong(f"picked by hand: {first} then {second}")
        # what it can't read: Enter asks the AI (the demo's answer: 14:00 in three days)
        await when.fill("the day after, past lunch")
        await when.press("Enter")
        await page.wait_for_function(f"{value}.endsWith('T14:00')", timeout=5000)
        await when.fill("4 march 2031 9:30")
        await form.get_by_role("button", name="Save").click()
        await page.locator(".cx-later-item", has_text="Goes on Mar 4 at 9:30 AM").wait_for()
        if "Run every test" not in await waits.inner_text():
            wrong(f"the words weren't changed: {await waits.inner_text()!r}")
        await waits.get_by_role("button", name="Don't send it").click()
        await waits.wait_for(state="detached")
        await page.locator(".toast", has_text="won't be sent").get_by_role("button").click()
        await waits.wait_for()

        missed = page.locator(".cx-later-item.missed")
        if "Send it now?" not in await missed.inner_text():
            wrong("one that was missed doesn't ask")
        await missed.get_by_role("button", name="Send now").click()
        await missed.wait_for(state="detached")

        # Holding the button is the same as a right-click, and doesn't send.
        await box.fill("One more")
        await send.hover()
        await page.mouse.down()
        await page.get_by_role("menuitem", name="In an hour").wait_for()
        await page.mouse.up()
        if await box.input_value() != "One more":
            wrong("holding the send button sent it")
        await context.close()

        address = f"{at['codoh_phone']}?demo&chat=c2"
        context, page = await fresh(browser, address, found, "Phone", (390, 844))
        await page.locator("#pc-input").fill("Then the long tests")
        await page.locator("#pc-send").hover()
        await page.mouse.down()
        choice = page.locator(".pc-choice", has_text="Tonight at 2 AM")
        await choice.wait_for()
        await page.mouse.up()
        await choice.click()
        waits = page.locator(".pc-later")
        await waits.wait_for()
        if "Goes" not in await waits.inner_text() or await page.locator("#pc-input").input_value():
            wrong(f"on the phone: {await waits.inner_text()!r}")
        await waits.get_by_role("button", name="Options").click()
        await page.locator(".pc-choice", has_text="Don't send it").click()
        await waits.wait_for(state="detached")
        await context.close()
    return found


async def check_save(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A chat saved as a document from its menu, or copied; into the phone's share menu."""
    found: list[str] = []

    async with gate:
        context, page = await fresh(browser, f"{at['codoh']}?demo&chat=demo-1", found, "Codoh")
        await context.grant_permissions(["clipboard-read", "clipboard-write"])
        row = page.locator(".cx-chat-row", has_text="Add a dark mode toggle")
        for button, said in (("Copy all", "Copied as Markdown"), ("Save…", "dark mode toggle.md")):
            await row.click(button="right")
            await page.get_by_role("menuitem", name="Save as a document").click()
            await page.locator(".modal").get_by_text("Markdown", exact=True).click()
            await page.locator(".modal").get_by_role("button", name=button).click()
            await page.locator(".toast", has_text=said).wait_for()
            await page.locator(".modal").wait_for(state="detached")
        await page.locator(".toast").get_by_role("button", name="Show in folder").click()
        await context.close()

        address = f"{at['codoh_phone']}?demo&chat=c2"
        context, page = await fresh(browser, address, found, "Phone", (390, 844))
        await page.evaluate("""() => {
            navigator.canShare = () => true;
            navigator.share = async (it) => { window.shared = it.files[0].name; };
        }""")
        await page.get_by_role("button", name="Chat menu").click()
        await page.locator(".pc-choice", has_text="Save or share").click()
        await page.locator(".pc-choice", has_text="Web page").first.click()
        await page.wait_for_function("window.shared === 'Fix the contact form.html'")
        await context.close()
    return found


async def check_mute(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Quiet times in the settings, and a chat that's muted and speaks up again; the phone."""
    found: list[str] = []

    async with gate:
        context, page = await fresh(browser, f"{at['codoh']}?demo&chat=demo-1", found, "Codoh")
        row = page.locator(".cx-chat-row", has_text="Add a dark mode toggle")
        for item, marks in (("Mute", 1), ("Unmute", 0)):
            await row.click(button="right")
            await page.get_by_role("menuitem", name=item, exact=False).first.click()
            await page.wait_for_function(
                f"document.querySelectorAll('.cx-muted-mark').length === {marks}"
            )
        await context.close()

        context, page = await fresh(browser, f"{at['codoh']}?demo&settings=voice", found, "Codoh")
        times = page.locator(".time-range")
        switch, start = times.get_by_role("checkbox"), times.get_by_label("Quiet times: from")
        await switch.wait_for()
        if await switch.is_checked() or await start.is_enabled():
            found.append("Quiet times: they're on before you switch them on")
        await switch.click()
        await start.fill("22:00")
        await start.press("Enter")
        kept = "call('get_settings').then((s) => s.quiet_on && s.quiet_hours === '22:00-07:30')"
        await page.wait_for_function(kept)
        await context.close()

        address = f"{at['codoh_phone']}?demo&chat=c2"
        context, page = await fresh(browser, address, found, "Phone", (390, 844))
        await page.get_by_role("button", name="Chat menu").click()
        await page.locator(".pc-choice", has_text="Mute").click()
        await page.locator("#toast", has_text="Muted").wait_for()
        await context.close()
    return found


async def check_archive(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A chat into the archive and back: by Undo, from the list, with a message; the phone."""
    found: list[str] = []

    def wrong(what: str) -> None:
        found.append(f"Archive: {what}")

    async with gate:
        address = f"{at['codoh']}?demo&chat=demo-1&archive"
        context, page = await fresh(browser, address, found, "Codoh")

        async def archive(title: str) -> None:
            row = page.locator(".cx-chat-row", has_text=title)
            await row.click(button="right")
            await page.get_by_role("menuitem", name="Archive").click()
            await row.wait_for(state="detached")

        await archive("Add a dark mode toggle")
        stored = page.locator(".cx-archived")
        if await stored.inner_text() != "Archived (1)":
            wrong(f"the list says {await stored.inner_text()!r}")
        await page.locator(".toast", has_text="in the archive").get_by_role("button").click()
        await page.locator(".cx-chat-row", has_text="Add a dark mode toggle").wait_for()
        if await stored.count():
            wrong("it's still counted after Undo")

        project = page.locator(".cx-project", has_text="weather-app").first
        await project.hover()
        await project.locator(".cx-project-head").get_by_role("button", name="More").click()
        await page.get_by_role("menuitem", name="Archive older chats").click()
        asked = page.locator(".modal")
        if "2 chats in weather-app" not in await asked.inner_text():
            wrong("it doesn't say how many are older")
        await asked.get_by_role("button", name="Archive").click()
        await stored.click()
        await page.locator(".cx-archive-open", has_text="Set up the blog").click()
        note = page.locator("#cx-place", has_text="This chat is archived")
        await note.wait_for()
        await page.locator("#cx-input").fill("Is it still needed?")
        await page.locator("#cx-input").press("Enter")
        await page.locator(".cx-chat-row", has_text="Set up the blog").wait_for()
        await note.wait_for(state="hidden")
        await stored.click()
        await page.locator(".cx-archive-row").get_by_role("button", name="Bring back").click()
        await page.locator(".cx-chat-row", has_text="Compress the pictures").wait_for()
        await context.close()

        address = f"{at['codoh_phone']}?demo&chat=c2"
        context, page = await fresh(browser, address, found, "Phone", (390, 844))
        await page.get_by_role("button", name="Chat menu").click()
        await page.locator(".pc-choice", has_text="Archive").click()
        await page.get_by_role("button", name="Archived (1)").click()
        await page.locator(".pc-choice", has_text="Fix the contact form").click()
        await page.locator("#pc-input").wait_for()
        await context.close()
    return found


async def check_needs_you(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Ctrl+J and "2 need you": the chats that wait, then the finished ones; Ctrl+N."""
    found: list[str] = []

    def wrong(what: str) -> None:
        found.append(f"Needs you: {what}")

    async with gate:
        context, page = await fresh(browser, f"{at['codoh']}?demo&chat=demo-1", found, "Codoh")
        shown = "document.querySelector('#cx-input')?.dataset.chat"
        needs = page.locator(".cx-side .cx-need-you")
        if await needs.inner_text() != "1 needs you":
            wrong(f"over the list it says {await needs.inner_text()!r}")
        if await page.locator(".cx-need-you.in-head").is_visible():
            wrong("it's in the top bar too while the list shows")
        await page.keyboard.press("Control+b")
        await page.locator(".cx-need-you.in-head").click()
        await page.wait_for_function(f"{shown} === 'demo-busy'")
        await page.wait_for_function(
            "[...document.querySelectorAll('.cx-need-you')].every((n) => n.hidden)"
        )
        await page.keyboard.press("Control+j")
        await page.locator(".toast", has_text="Only this chat needs you.").wait_for()
        await page.keyboard.press("Control+n")
        await page.wait_for_function(f"!['demo-busy', undefined].includes({shown})")
        await context.close()
    return found


async def check_one_chat(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """The page in a frame with ?pane=: only that chat, with the window's connection to Codoh."""
    found: list[str] = []

    async with gate:
        context, page = await fresh(browser, f"{at['codoh']}?demo&chat=demo-1", found, "Codoh")
        await page.evaluate(
            """() => {
              window.asked = [];
              const nothing = () => {};
              window.CodohBeside = { inMain: (...a) => asked.push(a), shown: (id) => [[id], id],
                close: nothing, chatsChanged: nothing, event: nothing, use: nothing, fit: nothing,
                has: () => false, on: () => true, id: () => "demo-2", front: () => "",
                pageFor: () => Codoh };
              const f = document.createElement("iframe");
              f.id = "one"; f.src = "index.html?pane=demo-2"; f.style.cssText =
                "position:fixed;z-index:99;inset:0 0 0 auto;width:520px;height:100%";
              document.body.append(f);
            }"""
        )
        one = page.frame_locator("#one")
        await one.locator("#cx-input").wait_for()
        if await one.locator(".cx-side, .cx-changes, #cx-term, .cx-split").count():
            found.append("One chat: it has more than its chat")
        await one.locator("#cx-input").fill("to the second one")
        await one.locator("#cx-input").press("Enter")
        await one.locator(".cx-thread").get_by_text("to the second one").first.wait_for()
        if await page.locator(".cx-main .cx-thread").get_by_text("to the second one").count():
            found.append("One chat: the message went to the open chat")
        await one.locator("#cx-chip-changes").click()
        if await page.evaluate("JSON.stringify(asked)") != '[["openInspector",["changes"]]]':
            found.append(f"One chat: it asked for {await page.evaluate('asked')}")
        if await page.evaluate("localStorage.getItem('abdoh.codoh.chat')") != "demo-1":
            found.append("One chat: another chat opens at the start now")
        await context.close()
    return found


async def check_beside(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Two chats side by side: opened from the list, keys and new chats go to the one in use, its
    side panel comes with it, swapped, closed, and one at a time in a small window."""
    found: list[str] = []

    def wrong(what: str) -> None:
        found.append(f"Side by side: {what}")

    async with gate:
        context, page = await fresh(browser, f"{at['codoh']}?demo&chat=demo-1", found, "Codoh")
        await page.set_viewport_size({"width": 1500, "height": 900})
        beside = page.frame_locator(".cx-beside-frame")
        chats = (
            "[Codoh.known().chat, CodohBeside.id(), Codoh.chatId(), "
            "localStorage.getItem('abdoh.codoh.chat')].join(' ')"
        )

        async def now(want: str, what: str) -> None:
            try:
                await page.wait_for_function(f"{chats} === '{want}'", timeout=4000)
            except Exception:
                wrong(f"{what}: {await page.evaluate(chats)}, not {want}")

        async def row(chat: str, **how) -> None:
            await page.locator(f".cx-chat[data-chat='{chat}']").click(**how)

        if await page.evaluate("typeof window.CodohBeside") != "undefined":
            wrong("its script is loaded before it's used")
        await page.fill("#cx-input", "left words")
        await row("demo-busy", modifiers=["Control"])
        await beside.locator("#cx-input").wait_for()
        await now("demo-1 demo-busy demo-busy demo-1", "opened")
        for part in ("#cx-chip-files", "#cx-chip-term", ".cx-side", "#cx-side-toggle"):
            if await beside.locator(part).locator("visible=true").count():
                wrong(f"the second one has {part}")

        # on a wide screen too (over 1100 px each, the second one was empty)
        await page.set_viewport_size({"width": 3000, "height": 900})
        wide = "document.querySelector('.cx-main').offsetWidth"
        try:
            await page.wait_for_function("document.querySelector('.cx-beside').offsetWidth > 1200")
            widths = [await page.evaluate(wide), await beside.locator("body").evaluate(wide)]
            if min(widths) < 1100:
                wrong(f"on a wide screen the chats have {widths} px")
        except Exception:
            wrong("the second one doesn't grow with the window")
        await page.set_viewport_size({"width": 1500, "height": 900})
        await page.wait_for_function("document.querySelector('.cx-beside').offsetWidth < 1000")

        # keys: what the window has once is done over both, the rest where you are
        await beside.locator("#cx-input").click()
        await page.keyboard.type("right words")
        await page.keyboard.press("Control+f")
        await beside.locator("#cx-find").wait_for()
        if await page.locator("#cx-find").count():
            wrong("Ctrl+F looks in both")
        await page.keyboard.press("Escape")
        await beside.locator("#cx-input").click()
        await page.keyboard.press("Control+k")
        await page.locator(".cx-palette-box").wait_for()
        await page.keyboard.press("Escape")
        await page.keyboard.press("Control+,")
        await page.locator(".modal, .settings").first.wait_for()
        await page.keyboard.press("Escape")

        # a chat opens in the one you use; one that's on screen is only gone to
        await beside.locator("#cx-input").click()
        await row("demo-2")
        await now("demo-1 demo-2 demo-2 demo-1", "a click with the second one in use")
        await row("demo-1")
        await now("demo-1 demo-2 demo-1 demo-1", "a click on the main one")
        await row("demo-busy", modifiers=["Control"])
        await now("demo-1 demo-busy demo-busy demo-1", "another one beside")

        # swapped: each keeps what was typed
        await beside.locator("#cx-beside-swap").click()
        await now("demo-busy demo-1 demo-busy demo-busy", "swapped")
        typed = [await page.input_value("#cx-input")]
        typed.append(await beside.locator("#cx-input").input_value())
        if typed != ["right words", "left words"]:
            wrong(f"after the swap the boxes have {typed}")
        await beside.locator("#cx-chip-changes").click()
        await now("demo-1 demo-busy demo-1 demo-1", "its changes")
        await page.locator(".codoh.inspector-open #cx-pane-changes:not([hidden])").wait_for()
        chat, other = await page.evaluate(
            "['.cx-main', '.cx-beside'].map((s) => document.querySelector(s).offsetWidth)"
        )
        if abs(chat - other) > 20 or await page.evaluate(
            "(({ scrollWidth, clientWidth }) => scrollWidth > clientWidth + 1)"
            "(document.querySelector('.cx-main .cx-head'))"
        ):
            wrong(f"with the side panel the chats have {chat} and {other} px, or the bar is cut")
        await page.locator("#cx-chip-changes").click()

        # a small window: one of them, and tabs
        await page.set_viewport_size({"width": 1000, "height": 800})
        await page.locator(".cx-two-tab", has_text="7-day").click()
        await beside.locator("#cx-input").wait_for()
        if await page.locator("#cx-input").is_visible():
            wrong("both show in a small window")
        await page.locator(".cx-two-tab").first.click()
        await page.locator("#cx-input").wait_for()
        await page.set_viewport_size({"width": 1500, "height": 900})

        # the border between them: dragged, and a double-click makes them the same size
        wide = "document.querySelector('.cx-beside').offsetWidth"
        await page.wait_for_function(f"{wide} < 1000")  # both again, after the small window
        half = await page.evaluate(wide)
        grip = await page.locator(".cx-split-beside").bounding_box()
        await page.mouse.move(grip["x"] + 4, 400)
        await page.mouse.down()
        await page.mouse.move(grip["x"] + 104, 400, steps=4)
        await page.mouse.up()
        if (await page.evaluate(wide)) != half - 100:
            wrong(f"dragged by 100 px it went from {half} to {await page.evaluate(wide)} px")
        await page.mouse.dblclick(grip["x"] + 104, 400)
        if (await page.evaluate(wide)) != half:
            wrong(f"a double-click made it {await page.evaluate(wide)} px, not {half}")

        # closed and back; deleting the main one leaves the other
        await page.keyboard.press("Control+Backslash")
        await page.locator(".cx-beside").wait_for(state="detached")
        await page.keyboard.press("Control+Backslash")
        await beside.locator("#cx-input").wait_for()
        await page.evaluate("Codoh.beside('close')")
        await page.locator(".cx-beside").wait_for(state="detached")
        await page.evaluate("Codoh.beside('demo-2')")
        await beside.locator("#cx-input").wait_for()
        await page.locator("#cx-chat-more").click()
        await page.locator(".cx-menu").get_by_text("Delete this chat").click()
        await page.locator(".cx-beside").wait_for(state="detached")
        await page.wait_for_function("Codoh.known().chat === 'demo-2'")
        await context.close()
    return found


async def check_names(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Every switch, field and list in both apps' settings has a name for a screen reader."""
    found: list[str] = []
    nameless = """() => [...document.querySelectorAll(
        ".st-content :is(input, select, textarea), #settings-content :is(input, select, textarea)")]
      .filter((n) => n.type !== "hidden" && !(n.labels.length || n.title || n.placeholder
        || (n.getAttribute("aria-label") && n.getAttribute("aria-label") !== "On or off")))
      .map((n) => n.closest(".row, .card")?.innerText.slice(0, 40))"""

    async with gate:
        context, page = await fresh(browser, f"{at['codoh']}?demo&chat=demo-1", found, "Codoh")
        for tab in ("ai", "voice", "phone", "computers", "themes", "general", "abdoh"):
            await page.evaluate(f"openCodohSettings('{tab}')")
            await page.locator(".st-content .card, .st-content .row").first.wait_for()
            for row in await page.evaluate(nameless):
                found.append(f"Codoh's settings, {tab}: no name in {row!r}")
        await context.close()
        context, page = await fresh(browser, f"{at['abdoh']}?demo", found, "Abdoh")
        await page.evaluate("showPage('settings')")
        await page.locator("#settings-content .card").first.wait_for()
        for row in await page.evaluate(nameless):
            found.append(f"Abdoh's settings: no name in {row!r}")
        await context.close()
    return found


async def check_copies(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A chat in its own copy: started, offered, brought into the project and taken out again,
    sorted out, thrown away; the list in the settings."""
    found: list[str] = []

    def wrong(what: str) -> None:
        found.append(f"Own copy: {what}")

    async with gate:
        address = f"{at['codoh']}?demo&chat=demo-copy"
        context, page = await fresh(browser, f"{address}&copy=ready", found, "Codoh")
        card = page.locator(".cx-copy:visible")
        await card.get_by_role("button", name="Bring into my project").click()
        toast = page.locator(".toast", has_text="6 files are in your project now")
        await card.get_by_text("in your project now").wait_for()
        await toast.get_by_role("button", name="Undo").click()
        await card.get_by_text("is ready").wait_for()
        if await card.count() != 1:
            wrong(f"{await card.count()} cards after Undo")
        await card.get_by_role("button", name="Throw away").click()
        asked = page.locator(".modal", has_text="6 files changed")
        await asked.get_by_role("button", name="Throw away").click()
        await card.wait_for(state="detached")
        await page.get_by_text("Its own copy is gone.").wait_for()

        await page.goto(f"{address}&copy=meets")
        await page.locator(".cx-copy", has_text="You changed the same places").wait_for()
        await card.get_by_role("button", name="Let the chat sort it out").click()
        await page.locator("#cx-thread", has_text="Please sort these out").wait_for()

        await page.goto(f"{address}&copy=files")
        bar = page.locator("#cx-copy")
        await bar.get_by_role("button", name="Copy them too").click()
        await bar.get_by_text("Packages aren't installed").wait_for()
        await bar.get_by_role("button", name="Not needed").click()
        await bar.wait_for(state="hidden")

        await page.evaluate("openSettings('general')")
        copies = page.locator("#set-copies")
        await copies.get_by_text("48 MB").wait_for()
        await copies.get_by_role("button", name="copy of “Dark mode”").click()
        await (
            page.locator(".modal", has_text="can't be undone")
            .get_by_role("button", name="Throw away")
            .click()
        )
        await copies.get_by_text("48 MB").wait_for(state="detached")
        await copies.get_by_text("312 MB").wait_for()
        await context.close()
    return found


async def check_copy_phone(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """The same on the phone: the card, the menu, a new chat, and going on in a copy."""
    found: list[str] = []

    def wrong(what: str) -> None:
        found.append(f"Own copy on the phone: {what}")

    async with gate:
        address = f"{at['codoh_phone']}?demo&chat=c2"
        context, page = await fresh(browser, f"{address}&copy", found, "Phone", (390, 844))
        await page.get_by_role("button", name="Copy them too").click()
        await page.locator("#pc-copy").wait_for(state="hidden")
        card = page.locator(".pc-cloud", has_text="file")
        await card.get_by_role("button", name="Bring into my project").click()
        await card.get_by_role("button", name="Undo").click()
        await card.get_by_role("button", name="Throw away").click()
        await page.locator(".pc-choice", has_text="Throw it away").click()
        await card.wait_for(state="detached")

        await page.goto(address)
        await page.get_by_role("button", name="Chat menu").click()
        await page.locator(".pc-choice", has_text="Go on in its own copy").click()
        await page.locator("#pc-chat-title", has_text="(fork)").wait_for()
        await page.get_by_role("button", name="Chat menu").click()
        await page.locator(".pc-choice", has_text="Bring its work").click()
        if not await page.locator(".pc-choice", has_text="Bring into my project").count():
            wrong("its menu can't bring the work in")
        await context.close()
    return found


OVER = """(tag) => tag.getBoundingClientRect().right
  > tag.closest('.cx-project').getBoundingClientRect().right - 4"""


async def check_projects(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Projects fold and stay so; one is hidden, searched, and shown again; the phone."""
    found: list[str] = []

    def wrong(what: str) -> None:
        found.append(f"Projects: {what}")

    async with gate:
        address = f"{at['codoh']}?demo&chat=demo-1"
        context, page = await fresh(browser, address, found, "Codoh")
        project = page.locator(".cx-project", has_text="weather-app")
        fold, rows = project.locator(".cx-project-fold"), project.locator(".cx-chat-row")
        await fold.focus()
        await page.keyboard.press("Enter")
        await rows.first.wait_for(state="detached")
        if await fold.get_attribute("aria-expanded") != "false":
            wrong("a folded one doesn't say so to a screen reader")
        if not await fold.evaluate("(b) => b === document.activeElement"):
            wrong("the keyboard's place is lost after folding")
        if "Needs you" not in await project.inner_text():
            wrong(f"folded, it says only {await project.inner_text()!r}")
        await page.reload()
        await fold.wait_for()
        if await rows.count():
            wrong("it's open again after a restart")
        await page.get_by_label("Search chats").fill("dark")
        await rows.first.wait_for()
        await page.get_by_label("Search chats").fill("")
        await rows.first.wait_for(state="detached")
        await fold.click()
        await rows.first.wait_for()

        await fold.click(button="right")
        await page.get_by_role("menuitem", name="Hide project").click()
        await project.wait_for(state="detached")
        await page.locator(".toast", has_text="is hidden").get_by_role("button").click()
        await fold.click(button="right")
        await page.get_by_role("menuitem", name="Hide project").click()
        await page.get_by_label("Search chats").fill("dark")
        await rows.first.wait_for()
        await page.get_by_label("Search chats").fill("")
        await page.get_by_role("button", name="Hidden projects (1)").click()
        await page.get_by_role("button", name="Show weather-app again").click()
        await rows.first.wait_for()
        if await page.locator(".modal").count():
            wrong("the empty list of hidden ones stays open")
        await page.goto(f"{at['codoh']}?demo&computers")
        tag = page.locator(".cx-project .cx-on", has_text="Studio PC")
        await tag.wait_for()
        if await tag.evaluate(OVER):
            wrong("the other computer's name sticks out of the card")
        await context.close()

        context, page = await fresh(
            browser, f"{at['codoh_phone']}?demo", found, "Phone", (390, 844)
        )
        project = page.locator(".pc-project").nth(1)  # the first is "No project"
        name = await project.locator("b").inner_text()
        await project.click(button="right")  # as holding it
        await page.locator(".pc-choice", has_text="Hide project").click()
        await page.get_by_role("button", name="Hidden projects (1)").click()
        await page.locator(".pc-choice", has_text=name).click()
        await page.locator(".pc-project", has_text=name).wait_for()
        # their line is where and when the computer's list has the card
        line = page.get_by_role("button", name="Hidden projects (0)")
        order = """[...document.querySelectorAll('#pc-home .pc-project, #pc-home .pc-archived')]
          .map((n) => n.classList.contains('pc-archived') ? 'hidden' : 'project')"""
        if await line.count():
            wrong("the phone shows the hidden ones' line though there are none")
        await page.evaluate("""() => { const ask = window.api; window.api = async (...how) => {
          const got = await ask(...how);
          if (got && got.folders) Object.assign(got, { hidden_card: "always", hidden_at: "1" });
          return got; }; }""")
        await line.wait_for()
        if (now := await page.evaluate(order))[:3] != ["project", "hidden", "project"]:
            wrong(f"on the phone the hidden ones' line is elsewhere: {now}")
        await context.close()
    return found


async def check_chats_know(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Chats that know about each other: off at first, and who writes the summaries."""
    found: list[str] = []
    async with gate:
        context, page = await fresh(browser, f"{at['codoh']}?demo", found, "Codoh")
        await page.evaluate("openSettings('ai')")
        card = page.locator("#set-chats-know")
        who = card.get_by_label("Summary model")
        await card.wait_for()
        if await who.is_visible():
            found.append("Chats know: the model is asked for while it's off")
        await card.locator("input[type=checkbox]").click(force=True)
        await who.click()
        await page.locator(".cx-menu:visible button", has_text="Opus").first.click()
        await card.get_by_label("Summary model").filter(has_text="Opus").wait_for()
        if not await page.evaluate("call('get_settings').then((s) => s.summary_model)"):
            found.append("Chats know: the picked model isn't saved")
        await context.close()
    return found


async def check_spread(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A new chat that begins on another computer: the switch, the place's words, the way there."""
    found: list[str] = []
    async with gate:
        url = f"{at['codoh']}?demo&computers&spread"
        context, page = await fresh(browser, url, found, "Codoh")
        await page.evaluate("openSettings('computers')")
        row = page.locator(".st-machines .row", has_text="Let Codoh choose the computer too")
        if not await row.locator("input[type=checkbox]").is_checked():
            found.append("Another computer: the switch isn't on")
        await page.get_by_role("button", name="Done").click()
        await page.locator(".cx-side").get_by_role("button", name="New chat").first.click()
        await page.locator("#cx-where-pill").click()
        choice = page.locator(".cx-menu-item", has_text="Let Codoh choose")
        await choice.get_by_text("another of your computers").wait_for()
        await choice.click()
        await page.locator("#cx-input").fill("Make a release build on Studio PC")
        await page.keyboard.press("Enter")
        await page.locator("#cx-place", has_text="Moving to Studio PC").wait_for()
        await page.locator(".cx-chip-on", has_text="Studio PC").wait_for()
        thread = page.locator("#cx-thread")
        await thread.get_by_text("Codoh picked Studio PC for this").wait_for()
        if await thread.get_by_text("Make a release build on Studio PC").count() != 1:
            found.append("Another computer: the message is there twice")
        await context.close()

        context, page = await fresh(
            browser, f"{at['codoh_phone']}?demo&computers", found, "Phone", (390, 844)
        )
        await page.get_by_role("button", name="New chat").first.click()
        await page.locator(".pc-sheet textarea").fill("Make a release build on Studio PC")
        await page.get_by_role("button", name="Start").click()
        await page.locator("#pc-place", has_text="Moving to Studio PC").wait_for()
        await page.locator("#pc-chat-title", has_text="Studio PC").wait_for()
        await context.close()
    return found


async def check_agent_reacts(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """The agent's reaction on a message, as its whole reply: in the window and on the phone."""
    found: list[str] = []
    pages = [("Codoh", f"{at['codoh']}?demo&chat=demo-1", "#cx-input", ".cx-agent-react",
              ".cx-msg.ai:not([hidden])", ".cx-done"),
             ("Codoh's phone app", f"{at['codoh_phone']}?demo&chat=c2", "#pc-input",
              ".pc-agent-react", ".pc-msg.ai", ".pc-done")]  # fmt: skip
    for app, url, box, react, answers, done in pages:
        async with gate:
            context, page = await fresh(browser, url, found, app)
            before = [await page.locator(s).count() for s in (answers, done)]
            await page.locator(box).fill("Thanks!")
            await page.locator(box).press("Enter")
            if app != "Codoh":
                await page.locator("#pc-send").click()
            try:
                await page.locator(react).last.wait_for(timeout=5000)
            except Exception:
                found.append(f"{app}: no reaction on the message")
            after = [await page.locator(s).count() for s in (answers, done)]
            if after != before:
                found.append(f"{app}: more than the reaction came: {before} -> {after}")
            await context.close()
    return found


async def check_dictation_lines(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """While you dictate, Shift+Enter starts a new line, also with the keys still on the mic
    button; after the tidy-up, "As I said it" and Ctrl+Z bring your own words back."""
    found: list[str] = []

    def wrong(what: str) -> None:
        found.append(f"Dictating: {what}")

    async with gate:
        context, page = await fresh(browser, f"{at['codoh']}?demo&chat=demo-1", found, "Codoh")
        box, mic, line = (page.locator(s) for s in ("#cx-input", "#cx-mic", "#cx-tidied"))
        await box.fill("Also")
        await mic.click()
        await page.wait_for_function("document.querySelector('#cx-input').value.length > 12")
        if not await mic.evaluate("(b) => b === document.activeElement"):
            wrong("the keys left the mic button")
        await page.keyboard.press("Shift+Enter")
        try:
            await page.wait_for_function(
                "document.querySelector('#cx-input').value.includes('\\n')", timeout=3000
            )
        except Exception:
            wrong("Shift+Enter made no new line")
        if not await page.locator("#cx-mic.recording").count():
            wrong("Shift+Enter stopped the recording")
        await mic.click()
        await page.wait_for_function("!document.querySelector('#cx-input').readOnly")
        if (await box.input_value()).count("\n") != 1:
            wrong(f"the new line didn't stay: {await box.input_value()!r}")
        await page.keyboard.press("Escape")  # the words as heard
        await box.fill("")
        await mic.click()
        await page.wait_for_timeout(600)
        await mic.click()
        try:
            await line.wait_for(timeout=5000)
        except Exception:
            wrong("nothing says what the tidy-up changed")
        else:
            tidy = await box.input_value()
            await page.keyboard.press("Control+z")
            said = await box.input_value()
            if said == tidy or not said.startswith("add unit tests"):
                wrong(f"Ctrl+Z gave {said!r}")
            await line.get_by_role("button", name="Tidied up").click()
            if await box.input_value() != tidy:
                wrong("the tidied words didn't come back")
            await line.get_by_role("button", name="As I said it").click()
            if await box.input_value() != said:
                wrong("the button didn't bring back what was said")
            await box.press_sequentially(" x")
            if await box.input_value() != f"{said} x":
                wrong("typing after it goes wrong")
        await context.close()
    return found


async def check_starts(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """What starts by itself: added in both editors, on the card, stopped from the note."""
    found: list[str] = []
    async with gate:
        for kind, rows in (("mode", "#mode-list"), ("command", "#cmd-list")):
            url = f"{at['abdoh']}?demo&page={kind}s"
            context, page = await fresh(browser, url, found, "Abdoh")
            cards = page.locator(f"{rows} .cmd")
            name = "Work" if kind == "mode" else "Good morning"
            card = cards.filter(has=page.get_by_text(name, exact=True))
            await card.locator(".cmd-name").click()
            box = page.locator(".modal .starts")
            await box.get_by_role("button", name="Add").click()
            await box.get_by_label("When", exact=True).select_option("app")
            await box.get_by_label("Which app").fill("Spotify")
            await page.keyboard.press("Enter")
            await box.locator(".starts-row", has_text="When Spotify opens").wait_for()
            await box.locator(".starts-row").first.get_by_role("button", name="Remove").click()
            await page.locator(".modal .btn", has_text="Save").last.click()
            await card.get_by_text("By itself when Spotify opens").wait_for()
            if await card.get_by_text("By itself").count() != 1:
                found.append(f"Starts of a {kind}: the removed one is still there")
            await card.locator(".cmd-name").click()
            await box.get_by_role("button", name="Try it").click()
            note = page.locator(".toast", has_text="started by itself")
            await note.get_by_role("button", name="Turn off").click()
            await page.locator(".toast", has_text="It won't start by itself any more").wait_for()
            if await note.count():
                found.append(f"Starts of a {kind}: the note stays")
            if kind == "command":
                await page.locator(".modal .btn", has_text="Cancel").last.click()
                await cards.filter(has_text="YouTube search").locator(".cmd-name").click()
                await box.get_by_role("button", name="Add").click()
                await box.get_by_text("It needs your words ({query})").wait_for()
            await context.close()
        context, page = await fresh(
            browser, f"{at['abdoh_phone']}?demo", found, "Phone", (390, 844)
        )
        await page.evaluate("openControls()")
        row = page.locator("#starts .alarm-row", has_text="Good morning")
        await row.locator(".switch").click()
        if not await row.locator(".switch").is_checked():
            found.append("Starts on the phone: the switch goes back")
        await context.close()
    return found


CHECKS = [
    check_starts,
    check_chats_know,
    check_spread,
    check_projects,
    check_copies,
    check_copy_phone,
    check_save,
    check_mute,
    check_later,
    check_needs_you,
    check_one_chat,
    check_names,
    check_beside,
    check_agent_reacts,
    check_dictation_lines,
    check_archive,
    check_search_places,
    check_search,
    check_defaults,
    check_prompts,
    check_lists,
    check_own_keys,
    check_messages,
    check_describe,
    check_everything,
    check_quiet_hours,
    check_quick_box,
    check_message_box,
    check_text_size,
    check_backup,
    check_shortcuts,
    check_keys,
    check_settings_search,
    check_undo,
]
