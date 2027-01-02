"""Look for "null", "undefined" or "NaN" on every page of both apps' windows and phone apps.

Opens each page of Abdoh and of Codoh with the made-up demo data (?demo) and with an empty
install (?demo=empty: nothing made yet, values Python sends as null), in Microsoft Edge without
a window, and prints any page whose text has one of those words, that stayed (nearly) empty, or
whose scripts failed. It also checks Codoh's message box at a few window sizes: as wide as the
chat, all its buttons on one row, and a tall box keeping its height after a pick; and Abdoh's
connector watch asking for fields, not JSON. No Abdoh,
Codoh, microphone or account needed.
The checks are shared out over a few browsers that work at the same time.
Usage: python scripts/check_pages.py [names of checks]   (exits 1 when it found one)
"""

import asyncio
import json
import os
import re
import subprocess
import sys
from functools import partial
from pathlib import Path

from check_arranging import CHECKS as ARRANGING
from check_arranging import call_it, carry, frame, tool
from check_easier import CHECKS as EASIER
from check_homepages import CHECKS as HOME_PAGES
from check_keeps_up import check_keeps_up
from check_kept import check_kept
from check_lighter import CHECKS as LIGHTER
from check_mypages import CHECKS as MY_PAGES
from check_phone_copy import check_phone_copy
from check_quotes import CHECKS as QUOTES
from check_steady import CHECKS as KEEPS_STILL
from check_yours import CHECKS as YOURS
from playwright.async_api import TimeoutError as PageTimeout
from playwright.async_api import async_playwright
from take_screenshots import SETTLED, find_edge, serve_pages

PAGES = ["home", "pages", "modes", "lamps", "roles", "roles&picture", "memory", "commands",
         "permissions", "connectors", "connectors&connectors=none", "settings",
         "catalog", "connectors&chats=linking", "home&away", "connectors&away"]  # fmt: skip
PHONE_VIEWS = ["", "show=screen", "open=settings", "show=controls", "away"]
# (demo-1 is left out: that chat is about a NaN bug)
CODOH_VIEWS = ["", "chat=demo-busy", "chat=demo-4&steps=done", "settings=ai",
               "settings=voice", "settings=phone", "settings=computers", "settings=themes",
               "settings=customize", "settings=general", "settings=abdoh"]  # fmt: skip
CODOH_PHONE_VIEWS = ["", "chat=c1"]
BAD = re.compile(r"\b(null|undefined|NaN|None)\b")
LEAST = 40  # characters of text: fewer means the page's scripts didn't run
AT_ONCE = 6  # pages
PARTS = max(1, min(3, (os.cpu_count() or 4) // 6))  # browsers


def problems(words: str) -> list[str]:
    """What's wrong with a page's words."""
    found = ["(nearly) empty"] if len("".join(words.split())) < LEAST else []
    for match in BAD.finditer(words):
        around = " ".join(words[max(0, match.start() - 60) : match.end() + 60].split())
        found.append(f"...{around}...")
    return found


async def check(browser, gate: asyncio.Semaphore, name: str, url: str) -> list[str]:
    async with gate:
        context = await browser.new_context()
        page = await context.new_page()
        found: list[str] = []
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        page.on(
            "requestfailed",
            lambda request: found.append(f"didn't load: {request.url} ({request.failure})"),
        )
        await page.goto(url, wait_until="networkidle")
        await page.evaluate(SETTLED)
        found += problems(await page.evaluate("document.body.innerText"))
        await context.close()
    return [f"{name}: {line}" for line in found]


BOX_WIDTHS = (1500, 1100, 760, 520)  # window widths for Codoh's message box
BOX_VIEWS = ("chat=demo-busy", "chat=demo-4&steps=done")
BOX = """() => {
  const box = document.querySelector('.cx-composer .cx-box');
  const thread = document.querySelector('#cx-thread');
  if (!box || !thread) return 'no message box';
  const b = box.getBoundingClientRect(), t = thread.getBoundingClientRect();
  const cs = getComputedStyle(thread);
  const left = t.left + parseFloat(cs.paddingLeft), right = t.right - parseFloat(cs.paddingRight);
  const px = (a, z) => `${Math.round(a)}-${Math.round(z)}`;
  if (Math.abs(b.left - left) > 2 || Math.abs(b.right - right) > 2)
    return `the box (${px(b.left, b.right)}) isn't as wide as the chat (${px(left, right)})`;
  const send = document.querySelector('#cx-send').getBoundingClientRect();
  const more = document.querySelector('#cx-box-more').getBoundingClientRect();
  if (send.top > more.bottom) return 'the send button is on a second row';
  const bar = box.querySelector('.cx-bar');
  if (bar.scrollWidth > bar.clientWidth + 1) return 'the buttons do not fit in the box';
  return '';
}"""


async def check_box(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Codoh's message box: as wide as the chat, one row of buttons (story 291)."""
    found: list[str] = []
    async with gate:
        for width in BOX_WIDTHS:
            for view in BOX_VIEWS:
                context = await browser.new_context(viewport={"width": width, "height": 800})
                page = await context.new_page()
                await page.goto(f"{at['codoh']}?demo&{view}", wait_until="networkidle")
                await page.evaluate(SETTLED)
                await page.wait_for_timeout(150)
                wrong = await page.evaluate(BOX)
                if wrong:
                    found.append(f"Codoh ?{view} at {width}px: {wrong}")
                await context.close()
    return found


TALL = """() => {
  const box = document.querySelector('#cx-input');
  const icons = [...document.querySelectorAll('.cx-composer .cx-bar .cx-ico')]
    .filter((i) => i.getBoundingClientRect().width > 0).length;
  return { h: Math.round(box.getBoundingClientRect().height), text: box.value,
           focus: document.activeElement === box, icons,
           hint: !!document.querySelector('#cx-hint') };
}"""
PICKS = ("#cx-effort-pill", "#cx-mode-pill", "#cx-model-pill")


async def check_tall_box(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A tall message box keeps its height, text, focus and icons after a pick (story 300)."""
    found: list[str] = []
    async with gate:
        for width in (1450, 900):
            context = await browser.new_context(viewport={"width": width, "height": 900})
            page = await context.new_page()
            await page.goto(f"{at['codoh']}?demo&chat=demo-4&steps=done", wait_until="networkidle")
            await page.evaluate(SETTLED)
            await page.click("#cx-input")
            for i in range(8):
                await page.keyboard.type(f"line {i} of a long prompt")
                await page.keyboard.press("Shift+Enter")
            await page.wait_for_timeout(150)
            before = await page.evaluate(TALL)
            if before["hint"]:
                found.append(f"Codoh at {width}px: the box still has the Enter to send hint")
            for pill in PICKS:
                if not await page.is_visible(pill):
                    continue
                await page.click(pill)
                await page.wait_for_timeout(150)
                if await page.locator(".cx-menu-fold[aria-expanded=false]").count():
                    await page.locator(".cx-menu-fold").first.click()  # a plan's models
                items = page.locator(".cx-menu .cx-menu-item:not(.on)")
                if await items.count():
                    await items.first.click()
                await page.wait_for_timeout(400)
                after = await page.evaluate(TALL)
                for key in ("h", "text", "focus"):
                    if after[key] != before[key]:
                        was, now = repr(before[key])[:40], repr(after[key])[:40]
                        found.append(f"Codoh at {width}px, after a pick in {pill}: the box's "
                                     f"{key} went from {was} to {now}")  # fmt: skip
                if after["icons"] < before["icons"] - 1:  # effort may lose its arrow, no more
                    found.append(f"Codoh at {width}px, after a pick in {pill}: icons went from "
                                 f"{before['icons']} to {after['icons']}")  # fmt: skip
                before = after
            await context.close()
    return found


async def check_model_menu(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Each plan's models are a section: closed at first, then as you left it, also after a
    restart; the search looks in every plan. The same on the phone."""
    found: list[str] = []

    async def one(app: str, url: str, size: tuple, menu: str, opener, item: str) -> None:
        context = await browser.new_context(viewport={"width": size[0], "height": size[1]})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"{app}: script error: {error}"))
        folds = page.locator(f"{menu} [aria-expanded]")
        is_open = page.locator(f"{menu} [aria-expanded=true]")
        for start in (1, 2):
            await page.goto(url, wait_until="networkidle")
            await opener(page)
            await folds.first.wait_for(timeout=5000)
            if await is_open.count() != start - 1:
                found.append(f"{app}: {await is_open.count()} plans open at start {start}")
            if start == 1:
                for n in (0, 1, 1):  # the first stays open, the second is closed again
                    await folds.nth(n).click()
                if await is_open.count() != 1:
                    found.append(f"{app}: a plan didn't close again")
        await page.wait_for_timeout(350)  # it has slid in
        for box in await page.locator(menu).all():
            place = await box.bounding_box()
            if place["y"] < 0 or place["y"] + place["height"] > size[1] + 1:
                found.append(f"{app}: the open menu leaves the window ({place})")
        search = page.locator(f"{menu} input[type=search]")
        top, wide = await search.bounding_box(), await folds.first.bounding_box()
        if top["y"] + top["height"] > wide["y"] or wide["width"] < 300:
            found.append(f"{app}: the search isn't above the plans ({top}, {wide})")
        await search.fill("gpt")
        names = await page.locator(f"{menu} {item} b").all_text_contents()
        if not names or not all("gpt" in n.lower() for n in names):
            found.append(f"{app}: searching gpt shows {names}")
        await search.fill("nothing like this")
        if await page.locator(f"{menu} {item}").count():
            found.append(f"{app}: a search with no match still shows models")
        await search.fill("gpt")
        await page.locator(f"{menu} {item}").first.click()
        await page.locator(menu).last.wait_for(state="detached", timeout=3000)
        await context.close()

    async def laptop(page) -> None:
        await page.evaluate(SETTLED)
        await page.click("#cx-model-pill")

    async def phone(page) -> None:
        await page.get_by_label("New chat", exact=True).first.click()
        await page.locator(".pc-new .pc-chip").nth(1).click()

    async with gate:
        await one("Codoh", f"{at['codoh']}?demo&chat=demo-1", (1300, 820),
                  ".cx-menu", laptop, ".cx-menu-item")  # fmt: skip
        await one("Codoh's phone app", f"{at['codoh_phone']}?demo", (390, 844),
                  ".pc-sheet[aria-label=Model]", phone, ".pc-choice")  # fmt: skip
    return [f"The model menu: {line}" for line in found]


async def check_spending(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """The Spending page: the span you pick stays, a bar tells its day, a plan opens with its
    models, and the parts add up. On the phone too, without a sideways scroll."""
    found: list[str] = []

    async def one(app: str, url: str, size: tuple, opener) -> None:
        context = await browser.new_context(viewport={"width": size[0], "height": size[1]})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"{app}: script error: {error}"))
        for bars in (30, 7):  # the second start has the span picked before
            await page.goto(url, wait_until="networkidle")
            await opener(page)
            await page.locator(".sp-bar").first.wait_for(timeout=5000)
            if await page.locator(".sp-bar").count() != bars:
                found.append(f"{app}: {await page.locator('.sp-bar').count()} bars, not {bars}")
            await page.locator(".sp-seg button", has_text="24 hours").click()
            if await page.locator(".sp-bar").count() != 24:
                found.append(f"{app}: the last 24 hours haven't 24 bars")
            await page.locator(".sp-seg button", has_text="7 days").click()
        await page.locator(".sp-seg button", has_text="Custom").click()
        for days, bars in ((14, 14), (1, 24), (200, 29)):
            if days != 14:  # (two weeks: as it opens the first time)
                await page.evaluate(
                    """(days) => {
                      const [from, to] = document.querySelectorAll('.sp-pick .when');
                      const d = new Date();
                      d.setDate(d.getDate() - days + 1);
                      d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
                      from.value = d.toISOString().slice(0, 10);
                      from.dispatchEvent(new Event('change'));
                    }""",
                    days,
                )
            try:
                await page.wait_for_function(
                    f"document.querySelectorAll('.sp-bar').length === {bars}", timeout=4000
                )
            except Exception:
                shown = await page.locator(".sp-bar").count()
                found.append(f"{app}: {days} days picked show {shown} bars, not {bars}")
        await page.locator(".sp-pick button", has_text="Last month").click()
        await page.locator(".sp-bar").first.wait_for(timeout=4000)
        await page.locator(".sp-pick input").first.fill("2001-01-01")
        if "a year" not in await page.locator(".sp-pick .when-note").first.inner_text():
            found.append(f"{app}: a day that's too long ago isn't explained")
        await page.locator(".sp-seg button", has_text="7 days").click()
        if await page.locator(".sp-pick").is_visible():
            found.append(f"{app}: the days to pick stay when another span is chosen")
        await page.locator(".sp-bar").nth(2).hover()
        if "$" not in await page.locator(".sp-tip").inner_text():
            found.append(f"{app}: a bar doesn't say what its day was worth")
        await page.locator(".sp-head").first.click()
        if not await page.locator(".sp-more tbody tr").count():
            found.append(f"{app}: a plan doesn't open")
        wide = await page.evaluate("""() => {
          const p = document.querySelector('.sp').parentElement;
          return p.scrollWidth - p.clientWidth; }""")
        if wide > 1:
            found.append(f"{app}: the page is {wide}px too wide")
        pay = page.locator(".sp-pay input")
        if await pay.count():
            await pay.fill("50")
            await pay.press("Enter")
            await page.locator(".sp-name small", has_text="You pay $50 a month").wait_for(
                timeout=3000
            )
        elif app == "Codoh":
            found.append(f"{app}: no place for what a plan costs")
        await context.close()

    async def laptop(page) -> None:
        await page.evaluate(SETTLED)
        await page.click(".cx-side .cx-app-menu")
        await page.locator(".cx-menu-item", has_text="Spending").click()

    async def phone(page) -> None:
        await page.evaluate("openPhoneMenu()")
        await page.click("#open-spending")

    async with gate:
        await one("Codoh", f"{at['codoh']}?demo&chat=demo-1", (1300, 820), laptop)
        await one("Codoh's phone app", f"{at['codoh_phone']}?demo", (390, 844), phone)
    return [f"Spending: {line}" for line in found]


async def check_computers(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Another computer's chats say where they are, and a chat moves there and back: the question
    names the private files, how far it is shows, and it opens where it is. On the phone too."""
    found: list[str] = []
    pc = "~3f9a01bc~"

    async def fresh(app: str, url: str, size: tuple):
        context = await browser.new_context(viewport={"width": size[0], "height": size[1]})
        page = await context.new_page()
        page.set_default_timeout(6000)
        page.on("pageerror", lambda error: found.append(f"{app}: script error: {error}"))
        await page.goto(url, wait_until="networkidle")
        return context, page

    async def laptop() -> None:
        url = f"{at['codoh']}?demo&computers&chat=demo-1"
        context, page = await fresh("Codoh", url, (1300, 820))
        await page.evaluate(SETTLED)
        if (names := await page.locator(".cx-on").all_text_contents()) != ["Studio PC"]:
            found.append(f"Codoh: the projects there say {names}")
        await page.click("#cx-where-pill")
        if await page.locator(".cx-menu-item", has_text="Travel laptop").is_enabled():
            found.append("Codoh: a computer that's off can be picked")
        await page.locator(".cx-menu-item", has_text="Studio PC").click()
        ticks = page.locator(".cx-move input[type=checkbox]")
        await ticks.first.wait_for()
        if await ticks.count() != 2 or await page.locator(".cx-move input:checked").count():
            found.append("Codoh: the private files aren't asked for, unticked")
        await page.get_by_role("button", name="Move it").click()
        await page.locator(".cx-place-text", has_text=" MB of 48 MB").wait_for()
        await page.locator(f".cx-chat.active[data-chat='{pc}demo-1']").wait_for()
        await page.locator("#cx-where-pill", has_text="Studio PC").wait_for()
        if await page.locator("#cx-place").is_visible():
            found.append("Codoh: the move still shows when it's over")
        await page.click(".cx-chip-on")
        await page.locator(".cx-menu-item", has_text="This computer").click()
        await page.get_by_role("button", name="Bring it here").click()
        await page.locator(".cx-chat.active[data-chat='demo-1']").wait_for()
        await page.locator(".cx-chat[data-chat='demo-moved']").click()
        await page.locator("#cx-place", has_text="Travel laptop").wait_for()
        if await page.locator("#cx-input").is_visible():
            found.append("Codoh: you can still write in a chat that moved away")
        await page.get_by_role("button", name="Use it here again").click()
        await page.locator("#cx-input").wait_for()
        await context.close()
        url = f"{at['codoh']}?demo&computers=off&chat=demo-1"
        context, page = await fresh("Codoh", url, (1300, 820))
        await page.locator(f".cx-chat[data-chat='{pc}demo-pc1']").click()
        await page.locator(".toast", has_text="can't be reached").wait_for()
        if not await page.locator(".cx-chat.active[data-chat='demo-1']").count():
            found.append("Codoh: a chat of a computer that's off took the open one's place")
        await context.close()

    async def phone() -> None:
        url = f"{at['codoh_phone']}?demo&computers"
        context, page = await fresh("Codoh's phone app", url, (390, 844))
        await page.locator(".pc-project .pc-on", has_text="Studio PC").wait_for()
        await page.get_by_text("Fix the contact form").first.click()
        await page.get_by_label("Chat menu").click()
        await page.get_by_text("Move to Studio PC").click()
        await page.locator(".pc-move input[type=checkbox]").wait_for()
        await page.get_by_role("button", name="Move it").click()
        await page.locator("#pc-place", has_text="Moving to Studio PC").wait_for()
        await page.locator("#pc-chat-title", has_text="Studio PC").wait_for()
        await context.close()

    async with gate:
        for part in (laptop, phone):
            try:
                await part()
            except Exception as error:  # what it waited for never came
                found.append(f"{part.__name__}: {str(error).splitlines()[0]}")
    return [f"Your computers: {line}" for line in found]


WHOLE = """() => {
  const rows = document.querySelectorAll('#cx-pane-preview .cx-prev-row');
  const focus = document.querySelector('#cx-pane-preview .cx-prev-row.focus');
  const body = document.querySelector('#cx-pane-preview .cx-prev-body');
  const f = focus && focus.getBoundingClientRect(), b = body && body.getBoundingClientRect();
  const shown = f && b && f.top >= b.top && f.bottom <= b.bottom;
  const more = [...document.querySelectorAll('#cx-pane-preview button')]
    .some((b) => /show more/i.test(b.textContent));
  return { rows: rows.length, focus: focus ? focus.querySelector('.n').textContent : '',
           shown: !!shown, more };
}"""


async def check_whole_file(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Preview shows the whole file, at the line asked for, no "Show more" (story 302)."""
    async with gate:
        context = await browser.new_context(viewport={"width": 1450, "height": 900})
        page = await context.new_page()
        await page.goto(
            f"{at['codoh']}?demo&chat=demo-4&steps=done&file=src/long.ts:2400",
            wait_until="networkidle",
        )
        await page.evaluate(SETTLED)
        try:  # the other blocks are drawn on idle frames
            await page.wait_for_function(
                "document.querySelectorAll('#cx-pane-preview .cx-prev-row').length >= 3000",
                timeout=15000,
            )
        except Exception:
            pass  # reported below
        await page.wait_for_timeout(300)
        got = await page.evaluate(WHOLE)
        await context.close()
    found = []
    if got["rows"] != 3000:
        found.append(f"Codoh Preview: {got['rows']} of a 3000-line file shown")
    if got["focus"] != "2400" or not got["shown"]:
        found.append(f"Codoh Preview: line 2400 isn't shown ({got})")
    if got["more"]:
        found.append("Codoh Preview: still a Show more button")
    return found


PICTURE = """() => {
  const picture = document.querySelector('#cx-pane-preview .cx-pic');
  if (!picture) return null;
  const at = picture.getBoundingClientRect();
  const pane = picture.parentElement.getBoundingClientRect();
  return { wide: Math.round(at.width), x: at.left, y: at.top,
           inside: at.left >= pane.left && at.right <= pane.right && at.bottom <= pane.bottom,
           foot: document.querySelector('.cx-pic-foot').innerText.replace(/\\s+/g, ' ') };
}"""


async def check_picture(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Preview shows a photo: all of it, at full size with a click, the wheel zooms where the
    pointer is, and a drag moves it."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1500, "height": 860})
        page = await context.new_page()
        page.set_default_timeout(5000)
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        view = "demo&chat=demo-1&file=docs/forecast.png"
        await page.goto(f"{at['codoh']}?{view}", wait_until="networkidle")
        try:
            size = page.locator(".cx-pic-foot", has_text="1440 × 900 · 180 KB")
            await size.wait_for()
            whole = await page.evaluate(PICTURE)
            if not whole["inside"]:
                found.append(f"the photo doesn't fit the pane ({whole})")
            x, y = whole["x"] + whole["wide"] * 0.75, whole["y"] + 100
            await page.mouse.click(x, y)
            full = await page.evaluate(PICTURE)
            if full["wide"] != 1440 or abs((x - full["x"]) / 1440 - 0.75) > 0.01:
                found.append(f"a click doesn't show it at full size there ({full})")
            await page.mouse.move(x, y)
            await page.mouse.down()
            await page.mouse.move(x + 90, y, steps=4)
            await page.mouse.up()
            moved = await page.evaluate(PICTURE)
            if abs(moved["x"] - full["x"] - 90) > 2 or moved["wide"] != 1440:
                found.append(f"a drag doesn't move it ({full} -> {moved})")
            await page.keyboard.down("Control")
            await page.mouse.wheel(0, 120)
            await page.keyboard.up("Control")
            await page.wait_for_timeout(100)
            smaller = await page.evaluate(PICTURE)
            if not whole["wide"] < smaller["wide"] < 1440:
                found.append(f"Ctrl and the wheel don't zoom ({smaller})")
            await page.evaluate("window.Codoh.preview('public/icon.svg', 1)")
            await page.locator(".cx-pic-foot", has_text="Fit").wait_for()
            await page.locator(".cx-seg button", has_text="Source").click()
            await page.locator(".cx-prev-row", has_text="viewBox").first.wait_for()
            await page.evaluate("window.Codoh.preview('docs/forecast.png', 1)")
            again = await page.evaluate(PICTURE)
            if again is None or again["wide"] != smaller["wide"]:
                found.append(f"back in its tab the photo isn't as you left it ({again})")
        except PageTimeout as error:
            found.append(f"stopped: {str(error).splitlines()[0]}")
        await context.close()
    return [f"Codoh, a photo in Preview: {line}" for line in found]


COUNT_CALLS = """() => {
  const api = window.pywebview.api;
  window.__calls = [];
  for (const name of Object.keys(api)) {
    const real = api[name];
    if (typeof real !== 'function' || real.__counted) continue;
    api[name] = (...args) => { window.__calls.push([name, args[2] || '']); return real(...args); };
    api[name].__counted = true;
  }
}"""
# Seen from before the click: on a busy computer the spin can be over before the next look at it.
WATCH_SPIN = """() => {
  const b = document.querySelector('#cx-insp-refresh');
  window.__calls = []; window.__spun = false; window.__spins?.disconnect();
  window.__spins = new MutationObserver(() => {
    if (b.classList.contains('spinning')) window.__spun = true;
  });
  window.__spins.observe(b, { attributes: true, attributeFilter: ['class'] });
}"""
REFRESH_ASKS = {  # the tab: what its refresh must ask for again
    "files": ("codoh_tree_many", ""),
    "preview": ("codoh_read_file", ""),
    "changes": ("codoh_changes", ""),
    "history": ("codoh_git", "log"),
}


async def check_refresh(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """The side panel's refresh reloads every tab, spins, and Preview keeps its place (303)."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1450, "height": 900})
        page = await context.new_page()
        view = "demo&chat=demo-4&steps=done&file=src/long.ts:100"
        await page.goto(f"{at['codoh']}?{view}", wait_until="networkidle")
        await page.evaluate(SETTLED)
        await page.wait_for_selector("#cx-pane-preview .cx-prev-row.focus", timeout=15000)
        await page.evaluate(COUNT_CALLS)
        for tab, (name, op) in REFRESH_ASKS.items():
            await page.click(f".cx-insp-tab[data-tab={tab}]")
            await page.wait_for_timeout(400)
            if tab == "preview":
                await page.evaluate(
                    "document.querySelector('#cx-pane-preview .cx-prev-body').scrollTop = 4000"
                )
            await page.evaluate(WATCH_SPIN)
            await page.click("#cx-insp-refresh")
            await page.wait_for_timeout(900)
            calls, spun = await page.evaluate("[window.__calls, window.__spun]")
            still = await page.evaluate(
                "document.querySelector('#cx-insp-refresh').classList.contains('spinning')"
            )
            if not any(c[0] == name and (not op or c[1] == op) for c in calls):
                found.append(f"Codoh: refresh on {tab} didn't ask for {name} {op} ({calls})")
            if not spun or still:
                found.append(f"Codoh: refresh on {tab} didn't spin and stop (spun={spun})")
            if tab == "preview":
                top = await page.evaluate(
                    "document.querySelector('#cx-pane-preview .cx-prev-body').scrollTop"
                )
                if abs(top - 4000) > 40:
                    found.append(f"Codoh: refresh moved Preview from 4000 to {top}px")
        await context.close()
    return found


TABS = "() => [...document.querySelectorAll('.cx-pv-tab')].map((x) => x.title)"
GROUPS = "document.querySelectorAll('.cx-pv-group').length"


async def check_preview_tabs(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Preview's tabs: open, same file once, at most 12, close, side by side (story 304)."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1700, "height": 900})
        page = await context.new_page()
        view = "demo&chat=demo-4&steps=done&file=src/long.ts:2400"
        await page.goto(f"{at['codoh']}?{view}", wait_until="networkidle")
        await page.evaluate(SETTLED)
        await page.wait_for_selector("#cx-pane-preview .cx-prev-row.focus", timeout=15000)

        async def open_file(path: str) -> None:
            await page.evaluate(f"window.Codoh.preview({path!r}, 1)")
            await page.wait_for_timeout(250)

        await open_file("src/a.ts")
        await open_file("src/b.ts")
        await open_file("src/a.ts")  # already open: switches to it
        tabs = await page.evaluate(TABS)
        if tabs != ["src/long.ts", "src/a.ts", "src/b.ts"]:
            found.append(f"Codoh Preview tabs: {tabs} after opening 3 files (one twice)")
        for i in range(14):
            await open_file(f"src/more{i}.ts")
        tabs = await page.evaluate(TABS)
        if len(tabs) != 12 or "src/more13.ts" not in tabs or "src/long.ts" in tabs:
            found.append(f"Codoh Preview: {len(tabs)} tabs after 17 files, not the newest 12")
        await page.click(".cx-pv-tab.on .cx-pv-x")
        await page.wait_for_timeout(250)
        if "src/more13.ts" in await page.evaluate(TABS):
            found.append("Codoh Preview: closing a tab left it there")
        await page.click(".cx-pv-split")
        await page.wait_for_timeout(500)
        if await page.evaluate(GROUPS) != 2:
            found.append("Codoh Preview: Side by side didn't show two files")
        await page.set_viewport_size({"width": 600, "height": 900})
        await page.wait_for_timeout(600)
        if await page.evaluate(GROUPS) != 1:
            found.append("Codoh Preview: side by side in a narrow window didn't turn into tabs")
        await context.close()
    return found


async def check_watch_dialog(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Watching a connector asks for its details as fields, never JSON, and Choose… lists the
    user's GitHub repositories: picking one fills owner and repo (story 305A)."""
    async with gate:
        context = await browser.new_context(viewport={"width": 1100, "height": 760})
        page = await context.new_page()
        found: list[str] = []
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['abdoh']}?demo&page=browser", wait_until="networkidle")
        await page.evaluate(SETTLED)
        await page.click("#br-watch")
        dialog = page.locator(".modal-back").last
        await dialog.locator("[data-name=repo]").wait_for()
        if "JSON" in await dialog.inner_text():
            found.append("the dialog still asks for JSON")
        await dialog.locator("button", has_text="Choose…").first.click()
        await dialog.locator(".browser-pick-item").first.wait_for()
        shown = await dialog.locator(".browser-pick-item").count()
        if shown < 3:
            found.append(f"Choose… listed {shown} repositories")
        await dialog.locator(".browser-picker input").fill("thes")
        await page.wait_for_function("document.querySelectorAll('.browser-pick-item').length === 1")
        await dialog.locator(".browser-picker input").press("Enter")
        got = (
            await dialog.locator("[data-name=owner]").input_value(),
            await dialog.locator("[data-name=repo]").input_value(),
        )
        if got != ("sara-dev", "thesis"):
            found.append(f"picking a repository filled {got}")
        if await dialog.locator(".browser-picker").count():
            found.append("the list stayed open after a pick")
        await dialog.locator("select").nth(1).select_option("list_pull_requests")
        state = dialog.locator("select[data-name=state] option")
        if await state.count() != 4:
            found.append(f"state's list has {await state.count()} options, not Any + 3")
        if await dialog.locator("[data-name=repo]").input_value() != "thesis":
            found.append("the repository was lost when the tool changed")
        await dialog.locator("[data-name=repo]").fill("")
        await dialog.locator("textarea").fill("Tell me about new pull requests")
        await dialog.locator("button", has_text="Watch it").click()
        if not await page.locator(".toast", has_text="Fill in Repo").count():
            found.append("saving without a repository didn't ask for it")
        await context.close()
    return [f"Abdoh's watch dialog: {line}" for line in found]


async def check_slash_menu(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Typing / lists Codoh's commands, then the agent's by group; picking the agent's puts it
    in the box, Codoh's run here, and one the agent doesn't have isn't sent (story 306)."""
    async with gate:
        context = await browser.new_context(viewport={"width": 1300, "height": 860})
        page = await context.new_page()
        found: list[str] = []
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['codoh']}?demo&chat=demo-4&steps=done", wait_until="networkidle")
        await page.evaluate(SETTLED)
        box = page.locator("#cx-input")
        await box.click()
        await box.press("/")
        await page.locator(".cx-slash").first.wait_for()
        await page.evaluate(  # out of the box and back in it at once, and on with the /
            "() => { const b = document.querySelector('#cx-input'); b.blur(); b.focus(); }"
        )
        await page.wait_for_timeout(250)
        if not await page.locator(".cx-slash").count():
            found.append("leaving the box for a moment closed the menu")
            await box.press("/")
        titles = await page.locator("#cx-mentions .cx-menu-title").all_text_contents()
        if titles[1:4] != ["Codoh", "Claude Code · Built in", "Claude Code · This project"]:
            found.append(f"the groups are {titles}")
        await box.type("review")
        first = await page.locator(".cx-slash.on").inner_text()
        if not first.startswith("/review"):
            found.append(f"/review picks {first!r}")
        await box.press("Enter")
        if await box.input_value() != "/review ":
            found.append(f"picking /review left {await box.input_value()!r} in the box")
        if await page.locator("#cx-mentions").is_visible():
            found.append("the menu stayed open after a pick")
        await box.fill("")
        await box.type("/usage")
        await box.press("Enter")
        try:
            await page.locator(".cx-usage").wait_for(timeout=3000)
        except Exception:
            found.append("/usage didn't open Usage")
        if await box.input_value():
            found.append("/usage was left in the box")
        await page.keyboard.press("Escape")
        await box.fill("")
        await box.type("/nope-not-here")
        await box.press("Enter")
        if not await page.locator(".toast", has_text="doesn't have /nope-not-here").count():
            found.append("an unknown command didn't say so")
        if await box.input_value() != "/nope-not-here":
            found.append("an unknown command was taken out of the box")
        await box.fill("")
        await box.type("/clear")
        await box.press("Enter")
        try:
            await page.locator(".cx-note", has_text="A fresh start").wait_for(timeout=4000)
        except Exception:
            found.append("/clear left no note")
        await context.close()
    return [f"Codoh's / menu: {line}" for line in found]


async def check_context(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """The ring's colour by how full the context is, the suggestion from 80% (dismissed once),
    the Context panel's parts, and Compact sending /compact (story 307)."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1300, "height": 860})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        for pct, level, hint in ((69, "", False), (70, "high", False), (84, "high", True),
                                 (90, "full", True)):  # fmt: skip
            await page.goto(f"{at['codoh']}?demo&chat=demo-4&steps=done&context={pct}",
                            wait_until="networkidle")  # fmt: skip
            await page.evaluate(SETTLED)
            got = await page.evaluate("document.querySelector('#cx-ctx').className")
            if got.split()[1:] != ([level] if level else []):
                found.append(f"at {pct}% the ring is {got!r}")
            if await page.locator("#cx-ctx-hint").is_visible() != hint:
                found.append(f"at {pct}% the suggestion {'is missing' if hint else 'shows'}")
        await page.locator("#cx-ctx-hint button[title='Not now']").click()
        if await page.locator("#cx-ctx-hint").is_visible():
            found.append("Not now didn't hide the suggestion")
        await page.locator("#cx-ctx").click()
        rows = await page.locator(".cx-ctx-panel .cx-ctx-row").count()
        if rows < 4:
            found.append(f"the Context panel has {rows} rows")
        await page.locator(".cx-ctx-panel button", has_text="Compact now").click()
        try:
            await page.locator(".cx-msg.user", has_text="/compact").first.wait_for(timeout=4000)
        except Exception:
            found.append("Compact now didn't send /compact")
        await context.close()
    return [f"Codoh's context ring: {line}" for line in found]


STEADY = """(sel) => new Promise((done) => setTimeout(() => {
  const node = document.querySelector(sel);  // once its opening animation is over
  let changes = 0;
  const watch = new MutationObserver((list) => { changes += list.length; });
  watch.observe(node, { childList: true, subtree: true, characterData: true });
  const top = node.getBoundingClientRect().top;
  setTimeout(() => {
    watch.disconnect();
    done({ changes, moved: node.getBoundingClientRect().top !== top });
  }, 3500);
}, 600))"""


async def check_box_menu(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """The box's ⋯ (usage, context, skills, commands), not the Codoh menu or the chat's; Usage
    and Context open at once and stay put while they're open."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1300, "height": 860})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['codoh']}?demo&chat=demo-4&steps=done&context=60",
                        wait_until="networkidle")  # fmt: skip
        await page.evaluate(SETTLED)
        more = page.locator("#cx-box-more")
        if "usage-near" not in (await more.get_attribute("class") or ""):
            found.append("a plan at 91% left no dot on the box's ⋯")
        await more.click()
        labels = await page.locator(".cx-menu .cx-menu-item b").all_text_contents()
        want = [
            "Usage",
            "Spending",
            "Context",
            "Compact now",
            "Skills",
            "Commands",
            "Start afresh",
            "Your prompts",
            "Customize this bar",
        ]
        if [x.strip() for x in labels] != want:
            found.append(f"the box's ⋯ holds {labels}")
        await page.locator(".cx-menu-item:has(b:text-is('Usage'))").click()
        await page.locator(".cx-usage .cx-use-card").first.wait_for()
        box_top = (await page.locator("#cx-input").bounding_box())["y"]
        if (await page.locator(".cx-usage").bounding_box())["y"] > box_top:
            found.append("Usage opened below the box")
        steady = await page.evaluate(STEADY, ".cx-usage")
        if steady["changes"] or steady["moved"]:
            found.append(f"Usage didn't stay put while open ({steady})")
        await page.keyboard.press("Escape")
        await more.click()
        await page.locator(".cx-menu-item:has(b:text-is('Usage'))").click()
        if not await page.locator(".cx-usage .cx-use-card").count():
            found.append("Usage opened again without what it knew")
        await page.keyboard.press("Escape")
        await page.locator("#cx-ctx").click()
        await page.locator(".cx-ctx-panel .cx-ctx-row").first.wait_for()
        steady = await page.evaluate(STEADY, ".cx-ctx-panel")
        if steady["changes"] or steady["moved"]:
            found.append(f"Context didn't stay put while open ({steady})")
        await page.keyboard.press("Escape")
        await more.click()
        await page.locator(".cx-menu-item:has(b:text-is('Commands'))").click()
        try:
            await page.locator(".cx-slash").first.wait_for(timeout=3000)
        except Exception:
            found.append("Commands didn't open the / menu")
        await page.keyboard.press("Escape")
        await page.locator(".cx-app-menu").first.click()
        if await page.locator(".cx-menu-item:has(b:text-is('Usage'))").count():
            found.append("Usage is still in the Codoh menu")
        await page.keyboard.press("Escape")
        await page.locator("#cx-chat-more").click()
        if await page.locator(".cx-menu-item:has(b:text-is('Skills'))").count():
            found.append("Skills is still in the chat's menu")
        await context.close()
    return [f"Codoh's box menu: {line}" for line in found]


async def check_skills(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """/skills opens the agent's skills by group with where they live; a bad name is refused
    and a good one opens its SKILL.md (story 308)."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1300, "height": 900})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['codoh']}?demo&chat=demo-4&steps=done", wait_until="networkidle")
        await page.evaluate(SETTLED)
        box = page.locator("#cx-input")
        await box.click()
        await box.type("/skills")
        await box.press("Enter")
        await page.locator(".cx-skill").first.wait_for()
        heads = await page.locator(".cx-skills h3").all_text_contents()
        for want in ("Add a skill", "Built in", "This project", "Where they live"):
            if want not in heads:
                found.append(f"no {want!r} part ({heads})")
        if await page.locator(".cx-skill button", has_text="Open").count() != 2:
            found.append("the skills with a file have no Open")
        add = page.locator(".cx-skill-add")
        await add.locator("input").first.fill("bad/name")
        await add.locator("input").nth(1).fill("Use when it rains")
        await add.locator("button", has_text="Add a skill").click()
        if not await page.locator(".toast", has_text="small letters").count():
            found.append("a bad name wasn't refused")
        await add.locator("input").first.fill("rain-check")
        await add.locator("button", has_text="Add a skill").click()
        try:
            await page.locator(".cx-pv-tab", has_text="long.ts").wait_for(timeout=4000)
        except Exception:
            found.append("the new SKILL.md didn't open in Preview")
        await context.close()
    return [f"Codoh's Skills: {line}" for line in found]


async def check_edit_from_here(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A reply's "files changed" opens its diff; Edit from here offers both choices, puts the
    message back in the box and cuts the chat; Undo brings it back (story 309)."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1300, "height": 900})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['codoh']}?demo&chat=demo-1", wait_until="networkidle")
        await page.evaluate(SETTLED)
        await page.locator(".cx-reply-changes-btn").click()
        try:
            await page.locator(".cx-reply-view .cx-scm-file").first.wait_for(timeout=3000)
            shown = ".cx-reply-diff .cx-diff, .cx-reply-diff table, .cx-reply-diff pre"
            await page.locator(shown).first.wait_for(timeout=3000)
        except Exception:
            found.append("the reply's changes didn't show")
        await page.keyboard.press("Escape")
        users = page.locator(".cx-msg.user")
        before = await users.count()
        await page.locator("#cx-input").fill("half a thought")
        await users.nth(1).hover()
        await users.nth(1).locator("button[aria-label='Edit from here']").click()
        dialog = page.locator(".modal")
        await dialog.wait_for()
        for label in ("Keep the files as they are", "Take back 2 files too"):
            if not await dialog.locator("button", has_text=label).count():
                found.append(f"no {label!r}")
        ticks = dialog.locator("input[type=checkbox]")  # not only this chat's: off at first
        if [await ticks.nth(n).is_checked() for n in range(await ticks.count())] != [False] * 2:
            found.append("a file others changed isn't left alone at first")
        await dialog.locator("label", has_text="changed again since").click()
        await dialog.locator("button", has_text="Take back 3 files too").click()
        await page.locator(".toast", has_text="Undo").wait_for()
        if await users.count() != before - 1:
            found.append(f"{await users.count()} messages after the cut (from {before})")
        if not (await page.locator("#cx-input").input_value()).startswith("Double-check"):
            found.append("the message didn't come back to the box")
        await page.locator(".toast button", has_text="Undo").click()
        back = f"document.querySelectorAll('.cx-msg.user').length === {before}"
        await page.wait_for_function(back)
        await page.locator(".toast", has_text="Undone").wait_for()
        left = await page.locator("#cx-input").input_value()
        if left != "half a thought":
            found.append(f"Undo left {left[:30]!r} in the box, not what was typed before")
        await context.close()
    return [f"Codoh's Edit from here: {line}" for line in found]


async def check_fork(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Fork from here on a reply's Done line opens a new chat with the conversation up to it;
    /fork forks the whole chat (story 310)."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1300, "height": 900})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['codoh']}?demo&chat=demo-1", wait_until="networkidle")
        await page.evaluate(SETTLED)
        done = page.locator(".cx-done").first
        await done.hover()
        await done.locator(".cx-done-fork").click()
        try:
            await page.locator(".cx-note", has_text="Forked from").wait_for(timeout=3000)
        except Exception:
            found.append("Fork from here didn't open the fork")
        if await page.locator(".cx-msg.user").count() != 1:
            found.append(f"{await page.locator('.cx-msg.user').count()} messages in the fork")
        if not await page.locator(".cx-chat-title", has_text="Fork of").count():
            found.append("the fork isn't called Fork of …")
        await page.locator("#cx-input").fill("/fork")
        await page.locator(".cx-slash").wait_for()
        await page.keyboard.press("Enter")
        try:
            await page.locator(".toast", has_text="Forked").last.wait_for(timeout=3000)
        except Exception:
            found.append("/fork didn't fork")
        await context.close()
    return [f"Codoh's fork: {line}" for line in found]


async def check_run_buttons(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Run lists the project's scripts; dev runs in its own terminal tab, its address is
    offered and opens in Preview; Add a command keeps one of your own (story 311)."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1300, "height": 900})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['codoh']}?demo&chat=demo-1", wait_until="networkidle")
        await page.evaluate(SETTLED)
        await page.locator("#cx-chip-run").click()
        names = await page.locator(".cx-runs .cx-run-go b").all_text_contents()
        if names[:4] != ["dev", "build", "test", "lint"]:
            found.append(f"scripts listed: {names}")
        await page.locator(".cx-run-go", has_text="dev").first.click()
        try:
            await page.locator(".cx-term-tab", has_text="dev").first.wait_for(timeout=3000)
            offer = page.locator("#cx-term-offer button", has_text="Open in Preview")
            await offer.wait_for(timeout=3000)
            await offer.click()
            web = page.locator(".cx-pv-web")
            await web.wait_for(timeout=3000)
            if await web.get_attribute("src") != "http://localhost:5173/":
                found.append(f"Preview opened {await web.get_attribute('src')}")
        except Exception as error:
            found.append(f"the run's address wasn't offered in Preview ({type(error).__name__})")
        await page.locator("#cx-chip-run").click()
        if not await page.locator(".cx-run-row.on", has_text="dev").count():
            found.append("dev isn't shown as running")
        await page.locator(".cx-runs .cx-menu-item", has_text="Add a command").click()
        form = page.locator(".modal")
        await form.wait_for()
        boxes = form.locator("input")
        await boxes.nth(0).fill("api")
        await boxes.nth(1).fill("uvicorn app:api --reload")
        await form.locator("button", has_text="Add").click()
        await page.locator("#cx-chip-run").click()
        if not await page.locator(".cx-runs .cx-run-go", has_text="uvicorn app:api").count():
            found.append("your own command isn't in Run")
        await context.close()
    return [f"Codoh's Run buttons: {line}" for line in found]


async def check_terminal_card(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Codoh's terminal is a card: dragged anywhere on the page, resized by its edges and
    corners, kept in its place (also in a smaller window and after a restart), or docked."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1400, "height": 900})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['codoh']}?demo&chat=demo-1", wait_until="networkidle")
        await page.evaluate(SETTLED)

        async def box() -> list[int]:
            at_now = await page.locator("#cx-term").bounding_box() or {}
            return [round(at_now.get(k, -1)) for k in ("x", "y", "width", "height")]

        async def drag(start: tuple[float, float], by: tuple[float, float]) -> None:
            await page.mouse.move(*start)
            await page.mouse.down()
            await page.mouse.move(start[0] + by[0] / 2, start[1] + by[1] / 2, steps=3)
            await page.mouse.move(start[0] + by[0], start[1] + by[1], steps=3)
            await page.mouse.up()

        def differs(what: str, got: list[int], wanted: list[int]) -> None:
            if any(abs(g - w) > 1 for g, w in zip(got, wanted, strict=True)):
                found.append(f"{what}: it's at {got}, not {wanted}")

        await page.locator("#cx-chip-term").click()
        await page.locator("#cx-term.float").wait_for()
        x, y, w, h = await box()
        composer = await page.locator(".cx-composer").bounding_box()
        if y + h > composer["y"]:
            found.append("the new card covers the message box")
        await page.evaluate("document.querySelector('#cx-scroll').scrollTop = 1e6")
        last = await page.locator("#cx-thread > *").last.bounding_box()
        if last["y"] + last["height"] > y:
            found.append("the chat's last lines stay behind the card")

        await page.locator("#cx-term-in").fill("npm run half-typed")
        await drag((x + w * 0.62, y + 14), (-340, -260))
        differs("dragged by its bar", await box(), [x - 340, y - 260, w, h])
        x, y = x - 340, y - 260
        await drag((x + 1, y + 1), (-60, -40))
        differs("its corner dragged", await box(), [x - 60, y - 40, w + 60, h + 40])
        x, y, w, h = x - 60, y - 40, w + 60, h + 40
        await drag((x + w - 1, y + h / 2), (50, 0))
        differs("its edge dragged", await box(), [x, y, w + 50, h])
        w += 50

        await page.locator(".cx-chat", has_text="Add a dark mode toggle").first.click()
        await page.locator(".cx-title", has_text="Add a dark mode toggle").wait_for()
        if await page.locator("#cx-term-in").input_value() != "npm run half-typed":
            found.append("another chat opened: the command you were typing is gone")
        differs("another chat opened", await box(), [x, y, w, h])

        await drag((x + w * 0.62, y + 14), (3000, 3000))
        out = await box()
        if out[0] + out[2] > 1400 or out[1] + out[3] > 900:
            found.append(f"it left the page: {out}")
        corner = [1400 - out[0] - out[2], 900 - out[1] - out[3]]
        await page.set_viewport_size({"width": 1180, "height": 640})
        bx, by, bw, bh = await box()
        now = [1180 - bx - bw, 640 - by - bh, bw, bh]
        differs("a smaller window: its corner", now, [*corner, w, h])
        await page.set_viewport_size({"width": 1400, "height": 900})
        await page.reload(wait_until="networkidle")
        await page.evaluate(SETTLED)
        differs("Codoh opened again", await box(), out)

        async def pick(size: str) -> list[int]:
            await page.locator("#cx-term-place").click()
            await page.locator(".cx-menu-item", has_text=size).click()
            return await box()

        small, wide, tall = await pick("Small"), await pick("Wide"), await pick("Tall")
        text = await page.locator("#cx-thread").bounding_box()
        if text["x"] + text["width"] > tall[0]:
            found.append("the chat's text is behind the tall card, not beside it")
        large, docked = await pick("Large"), await pick("Docked")
        if not (wide[2] > 1.5 * small[2] and wide[3] < 300 and tall[3] > 2 * small[3]):
            found.append(f"its sizes: small {small}, wide {wide}, tall {tall}")
        if large[2] < 1200 or large[3] < 700:
            found.append(f"Large isn't large: {large}")
        chat = await page.locator(".cx-main").bounding_box()
        if round(chat["width"]) != docked[2] or await page.locator("#cx-term.float").count():
            found.append(f"docked: {docked} in a chat of {chat}")
        await drag((docked[0] + docked[2] * 0.6, docked[1] + 16), (0, -300))
        if not await page.locator("#cx-term.float").count():
            found.append("the docked terminal can't be dragged off")

        # The list of a "/" or "@" is over the card, not behind it
        await pick("Small")
        await page.locator("#cx-input").fill("/")
        menu = page.locator(".cx-mentions:not([hidden])").first
        await menu.wait_for()
        over = await page.evaluate(
            """() => {
              const list = document.querySelector('.cx-mentions:not([hidden])');
              const m = list.getBoundingClientRect();
              const hit = document.elementFromPoint(m.right - 40, m.bottom - 30);
              return !!hit.closest('.cx-mentions'); }"""
        )
        if not over:
            found.append("the / list opens behind the card")
        await page.locator("#cx-input").fill("")

        # exit closes the terminal it's typed in, and the card with the last one
        command, tabs = page.locator("#cx-term-in"), page.locator(".cx-term-tab")
        await page.locator("#cx-term-new").click()
        await tabs.nth(1).wait_for()
        await command.fill("exit")
        await command.press("Enter")
        await tabs.nth(1).wait_for(state="detached")
        if not await page.locator("#cx-term").is_visible():
            found.append("exit in one of two terminals closed the card")
        await command.fill("exit")
        await command.press("Enter")
        await page.locator("#cx-term").wait_for(state="hidden")
        if not await page.evaluate("document.activeElement.id === 'cx-input'"):
            found.append("after exit you can't go on typing in the message box")
        await page.keyboard.press("Control+`")
        await page.locator("#cx-term.float").wait_for()
        if await tabs.count() != 1:
            found.append(f"opened again after exit: {await tabs.count()} terminals")
        await context.close()
    return [f"Codoh's terminal card: {line}" for line in found]


async def check_commands_in_text(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A command with a file in it (`node src/x.ts`) and a web address stay whole, in an
    answer, in a document and in the terminal: only a file on its own is shown by its name."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1400, "height": 900})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['codoh']}?demo&chat=demo-1", wait_until="networkidle")
        await page.evaluate(SETTLED)

        async def whole(where: str, selector: str, *texts: str) -> None:
            shown = await page.locator(selector).inner_text()
            for text in texts:
                if text not in shown:
                    found.append(f"{where}: {text!r} isn't there in full")

        web = "https://open-meteo.com/en/docs/index.html"
        await whole("an answer", "#cx-thread", "npx vitest run src/forecast.test.ts", web)
        if await page.locator("#cx-thread a", has_text=web).count() != 1:
            found.append("an answer: the web address isn't a link")
        if not await page.locator("#cx-thread .cx-file-link", has_text="forecast.ts:4").count():
            found.append("an answer: a file on its own isn't a link any more")

        await page.locator("#cx-chip-term").click()
        await page.locator("#cx-term-in").fill("node src/forecast.ts --days 7")
        await page.locator("#cx-term-in").press("Enter")
        await page.locator(".cx-term-line.out").wait_for()
        local = "http://localhost:5173/docs/index.html"
        await whole("the terminal", "#cx-term-out", "$ node src/forecast.ts --days 7", local)
        plain = await page.evaluate(
            """() => [...document.querySelectorAll('.cx-term-line a')].map((n) => {
                const own = getComputedStyle(n), line = getComputedStyle(n.parentElement);
                return own.color === line.color && own.fontSize === line.fontSize; })"""
        )
        if plain != [True, True]:
            found.append(f"the terminal: its links don't look like the line they're in: {plain}")
        await context.close()
    return [f"codoh commands in a text: {problem}" for problem in found]


async def check_palette(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Ctrl+K: an exact title comes first, and each kind opens its own thing (story 312)."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1300, "height": 900})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['codoh']}?demo&chat=demo-1", wait_until="networkidle")
        await page.evaluate(SETTLED)

        async def search(text: str) -> list[str]:
            await page.keyboard.press("Control+k")
            box = page.locator(".cx-palette-box")
            await box.wait_for()
            await box.fill(text)
            await page.wait_for_timeout(250)  # the files and scripts come in after
            await box.fill(text)
            rows = page.locator(".cx-palette-row")
            return [
                f"{await rows.nth(i).locator('.cx-palette-kind').inner_text()}: "
                f"{await rows.nth(i).locator('b').inner_text()}"
                for i in range(min(3, await rows.count()))
            ]

        top = await search("add a dark mode toggle")
        if not top or top[0] != "Chat: Add a dark mode toggle":
            found.append(f"an exact title isn't first: {top}")
        await page.keyboard.press("Enter")
        try:
            await (
                page.locator(".cx-topbar, .cx-main")
                .get_by_text("Add a dark mode toggle")
                .first.wait_for(timeout=3000)
            )
        except Exception:
            found.append("Enter didn't open the chat")
        top = await search("daycard")
        if not top or top[0] != "File: DayCard.tsx":
            found.append(f"the file isn't first: {top}")
        await page.keyboard.press("Enter")
        try:
            await page.locator(".cx-pv-name", has_text="DayCard.tsx").wait_for(timeout=3000)
        except Exception:
            found.append("Enter didn't preview the file")
        top = await search("run dev")
        if not top or top[0] != "Run: Run dev":
            found.append(f"the script isn't first: {top}")
        await page.keyboard.press("Enter")
        try:
            await page.locator(".cx-term-tab", has_text="dev").wait_for(timeout=3000)
        except Exception:
            found.append("Enter didn't run the script")
        top = await search("voice")
        if not top or top[0] != "Settings: Voice & Dictation":
            found.append(f"the settings page isn't first: {top}")
        await page.keyboard.press("Escape")
        if await page.locator(".cx-palette").count():
            found.append("Esc didn't close it")
        await context.close()
    return [f"Codoh's Ctrl+K: {line}" for line in found]


async def check_recall(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """↑ in an empty box brings back earlier messages newest first, ↓ goes forward, ↑ in a box
    with text moves the caret; a draft waits in its chat (story 313)."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1300, "height": 900})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['codoh']}?demo&chat=demo-1", wait_until="networkidle")
        await page.evaluate(SETTLED)
        box = page.locator("#cx-input")
        await box.click()
        seen = []
        for key in ("ArrowUp", "ArrowUp", "ArrowUp", "ArrowDown", "ArrowDown"):
            await page.keyboard.press(key)
            seen.append((await box.input_value())[:12])
        want = ["Double-check", "The daily fo", "The daily fo", "Double-check", ""]
        if seen != want:
            found.append(f"↑↑↑↓↓ gave {seen}")
        await box.fill("one line\ntwo")
        await page.keyboard.press("ArrowUp")
        caret = await box.evaluate("(b) => b.selectionStart")
        if await box.input_value() != "one line\ntwo" or caret > len("one line"):
            found.append("↑ in a box with text didn't move the caret")
        await box.fill("half a thought")
        await page.locator(".cx-chat-title", has_text="Add a dark mode toggle").click()
        await page.wait_for_function(
            "document.querySelector('#cx-input') && "
            "document.querySelector('#cx-input').value === ''"
        )
        await page.locator(".cx-chat-title", has_text="Fix the empty days").click()
        try:
            await page.wait_for_function(
                "document.querySelector('#cx-input') && "
                "document.querySelector('#cx-input').value === "
                "'half a thought'",
                timeout=3000,
            )
        except Exception:
            found.append("the draft wasn't kept for its chat")
        await context.close()
    return [f"Codoh's earlier messages: {line}" for line in found]


# Selects the first `chars` letters of the nth `selector`, as a drag of the mouse does.
SELECT = """([selector, n, chars]) => {
  const node = [...document.querySelectorAll(selector)].at(n);
  const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
  const range = document.createRange();
  let left = Math.min(chars, node.textContent.length), text = walker.nextNode();
  range.setStart(text, 0);
  while (left > text.data.length) { left -= text.data.length; text = walker.nextNode(); }
  range.setEnd(text, left);
  const chosen = getSelection();
  chosen.removeAllRanges();
  chosen.addRange(range);
  document.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
  return chosen.toString().trim();
}"""


async def check_reply(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Reply to several parts of an answer in one message: each part goes below what was
    written on the one before, all in the message box, on the computer and the phone."""
    found: list[str] = []
    pages = [("Codoh", f"{at['codoh']}?demo&chat=demo-1", "cx", (1300, 900), "#cx-input"),
             ("Codoh's phone app", f"{at['codoh_phone']}?demo&chat=c1", "pc", (390, 844),
              "#pc-input")]  # fmt: skip
    for app, url, cls, (wide, high), input_ in pages:
        answers = f"#{cls}-thread :is(.cx-ai-body, .pc-ai) :is(p, li)"
        async with gate:
            context = await browser.new_context(viewport={"width": wide, "height": high})
            page = await context.new_page()
            page.on("pageerror", lambda error: found.append(f"script error: {error}"))
            await page.goto(url, wait_until="networkidle")
            await page.evaluate(SETTLED)
            said = []
            for n, chars, words in ((0, 20, "Why this?"), (-1, 30, "Yes, do it.")):
                await page.locator(answers).nth(n).scroll_into_view_if_needed()
                await page.wait_for_timeout(150)  # its scroll event, which hides the button
                said += [await page.evaluate(SELECT, [answers, n, chars]), words]
                await page.locator(f"#{cls}-reply-sel button").first.click(timeout=3000)
                await page.keyboard.type(words)
            above = page.locator(f".{cls}-part-quote-text, .{cls}-part-words")
            rows, box = await above.all_inner_texts(), page.locator(input_)
            rows.append(await box.input_value())  # the part being written on is the box itself
            if rows != said:
                found.append(f"{app}: the box shows {rows}")
            await page.locator(f".{cls}-part-words").click()
            if await box.input_value() != said[1]:
                found.append(f"{app}: clicking your first words doesn't go to them")
            await page.locator(f".{cls}-part-x").last.click()
            if await page.locator(f".{cls}-part-quote").count() != 1:
                found.append(f"{app}: the second part's × didn't take it away")
            want = f"{said[1]}\n{said[3]}"
            if await box.input_value() != want:
                found.append(f"{app}: without its part, the words are {await box.input_value()!r}")
            await context.close()
    async with gate:  # New chat on the phone has a box without parts: dictation writes there too
        context = await browser.new_context(viewport={"width": 390, "height": 844})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['codoh_phone']}?demo", wait_until="networkidle")
        await page.get_by_label("New chat", exact=True).first.click()
        for _ in range(2):  # start, stop
            await page.locator(".pc-sheet [aria-label=Dictate]").click()
        try:
            await page.wait_for_function(
                "document.querySelector('.pc-sheet .pc-prompt').value.length > 5", timeout=5000
            )
        except PageTimeout:
            found.append("New chat on the phone: what's said doesn't get into its box")
        await context.close()
    return [f"Reply to parts: {line}" for line in found]


# Selects from the start of the ath `selector` to the end of the bth, as a drag does.
SELECT_LINES = """([selector, a, b]) => {
  const rows = [...document.querySelectorAll(selector)], range = document.createRange();
  range.setStart(rows[a], 0);
  range.setEnd(rows[b], rows[b].childNodes.length);
  const chosen = getSelection();
  chosen.removeAllRanges();
  chosen.addRange(range);
  document.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
}"""


async def check_file_part(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Part of a previewed file goes in the message with its name and lines: some lines, a word, a
    document's words, on the computer and the phone, where the file stays open for more."""
    found: list[str] = []

    async def window() -> None:
        async with gate:
            context = await browser.new_context(viewport={"width": 1500, "height": 860})
            page = await context.new_page()
            page.set_default_timeout(5000)
            page.on("pageerror", lambda error: found.append(f"script error: {error}"))
            view = "demo&chat=demo-1&file=src/forecast.ts:4"
            await page.goto(f"{at['codoh']}?{view}", wait_until="networkidle")
            code = "#cx-pane-preview .cx-prev-row > :last-child"
            await page.locator(code).nth(8).wait_for()
            await page.wait_for_timeout(300)  # it has scrolled there, which hides the button
            await page.evaluate(SELECT_LINES, [code, 5, 7])
            await page.locator("#cx-reply-sel", has_text="Add to message").click()
            await page.keyboard.type("Why?")
            await page.evaluate(SELECT, [code, 8, 7])
            await page.keyboard.press("Control+l")  # the same, by key
            await page.keyboard.type("Rename it.")
            await page.evaluate("window.Codoh.preview('README.md', 1)")
            words = "#cx-pane-preview .cx-prev-body p"
            await page.locator(words).first.wait_for()
            await page.wait_for_timeout(300)
            await page.evaluate(SELECT, [words, 0, 30])
            await page.locator("#cx-reply-sel", has_text="Add to message").click()
            await page.keyboard.type("Longer.")
            typed = await page.evaluate("window.Codoh.typed()")
            want = (
                "> From the file src/forecast.ts, lines 6-8:\n>   if (!temps.length) {\n"
                ">     return { high: null, low: null, rain: 0 };\n>   }\n\nWhy?\n\n"
                "> From the file src/forecast.ts, line 9:\n>   const\n\nRename it.\n\n"
                "> From the file README.md, line 3:\n> A small forecast for the next\n\nLonger."
            )
            if typed != want:
                found.append(f"the window's message is {typed!r}")
            await page.locator(".cx-part-where").first.click()  # its name opens it, at its lines
            await page.wait_for_timeout(400)
            lines = "[...document.querySelectorAll('#cx-pane-preview .cx-prev-row.focus .n')]"
            lit = await page.evaluate(f"{lines}.map((n) => n.textContent)")
            if lit != ["6", "7", "8"]:
                found.append(f"a click on a part's name shows lines {lit}")
            await context.close()

    async def phone() -> None:
        async with gate:
            context = await browser.new_context(viewport={"width": 390, "height": 844})
            page = await context.new_page()
            page.set_default_timeout(5000)
            page.on("pageerror", lambda error: found.append(f"script error: {error}"))
            await page.goto(f"{at['codoh_phone']}?demo&chat=c1", wait_until="networkidle")
            await page.locator("#pc-thread .pc-file-link", has_text="useTheme.ts").first.click()
            code = ".pc-viewer .pc-ln > code"
            await page.locator(code).nth(9).wait_for()
            add = page.locator(".pc-file-sel")
            for first, last in ((7, 9), (2, 2)):
                await page.evaluate(SELECT_LINES, [code, first, last])
                await add.click()
                await add.wait_for(state="hidden")
            if await page.evaluate("document.activeElement.id") == "pc-input":
                found.append("on the phone the keyboard opens over the file")
            await page.get_by_label("Back").last.click()
            await page.locator("#pc-input").click()
            await page.keyboard.type("Shorter.")
            places = await page.locator(".pc-parts .pc-part-where").all_inner_texts()
            texts = await page.locator(".pc-parts .pc-part-quote-text").all_inner_texts()
            if places != ["useTheme.ts:8–10", "useTheme.ts:3"] or "useEffect(" not in texts[0]:
                found.append(f"the phone's message has {places} with {texts}")
            await context.close()

    try:
        await asyncio.gather(window(), phone())
    except PageTimeout as error:
        found.append(f"stopped: {str(error).splitlines()[0]}")
    return [f"Codoh, part of a file: {line}" for line in found]


async def check_phone_picture(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A photo on the phone fits the screen; a tap shows that place at its full size, and back."""
    found: list[str] = []
    width = "(img) => Math.round(img.getBoundingClientRect().width)"
    async with gate:
        context = await browser.new_context(viewport={"width": 390, "height": 844})
        page = await context.new_page()
        page.set_default_timeout(5000)
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['codoh_phone']}?demo&chat=c1", wait_until="networkidle")
        try:
            await page.get_by_role("tab", name="Files").or_(page.get_by_text("Files")).first.click()
            for name in ("shots", "home-dark.png"):
                await page.locator("button.pc-entry", has_text=name).click()
            photo = page.locator("img.pc-img")
            await page.wait_for_function("document.querySelector('.pc-img')?.naturalWidth === 1280")
            await page.wait_for_function(  # the page has slid in
                "document.querySelector('.pc-img').getBoundingClientRect().left === 0"
            )
            if not 300 < await photo.evaluate(width) <= 390:
                found.append(f"it's {await photo.evaluate(width)} wide on a 390 wide screen")
            at_ = await photo.bounding_box()
            await page.mouse.click(at_["x"] + at_["width"] * 0.8, at_["y"] + 60)
            left = await photo.evaluate("(img) => img.parentElement.scrollLeft")
            if await photo.evaluate(width) != 1280 or left < 500:
                found.append(f"a tap: {await photo.evaluate(width)} wide, moved {left}")
            await photo.click(position={"x": left + 100, "y": 60})
            if await photo.evaluate(width) > 390:
                found.append("a second tap doesn't show all of it again")
        except PageTimeout as error:
            found.append(f"stopped: {str(error).splitlines()[0]}")
        await context.close()
    return [f"Codoh's phone app, a photo: {line}" for line in found]


async def check_answer_picture(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A picture in an answer: its frame is as high before it's there as after, it's the same one
    when the rest of the answer has come (it didn't blink), and a click opens it."""
    ways = (
        ("Codoh", "codoh", (1500, 860), ".cx-md-pic", "#cx-input", ".cx-pic-foot"),
        ("Codoh's phone", "codoh_phone", (390, 844), ".pc-md-pic", "#pc-input", ".pc-img"),
    )

    async def one(name, page_of, size, frame, box, opened) -> list[str]:
        found: list[str] = []
        async with gate:
            view = {"width": size[0], "height": size[1]}
            context = await browser.new_context(viewport=view)
            page = await context.new_page()
            page.set_default_timeout(8000)
            page.on("pageerror", lambda error: found.append(f"script error: {error}"))
            chat = "demo-1" if page_of == "codoh" else "c2"
            await page.goto(f"{at[page_of]}?demo&chat={chat}", wait_until="networkidle")
            try:
                await page.evaluate(FRAME_HEIGHTS, frame)
                await page.locator(box).fill("Show me a screenshot")
                if page_of == "codoh":
                    await page.keyboard.press("Enter")
                else:
                    await page.locator("#pc-send").click()
                await page.wait_for_function(
                    f"document.querySelector('{frame} img')?.naturalWidth > 0"
                )
                await page.evaluate(f"document.querySelector('{frame} img').first = true")
                await page.get_by_text(re.compile("README too|choice is kept")).wait_for()
                if not await page.evaluate(f"document.querySelector('{frame} img').first"):
                    found.append("it's drawn anew with each word that comes")
                heights = await page.evaluate("[...new Set(window.__heights)]")
                if len(heights) != 1 or heights[0] < 100:
                    found.append(f"its frame changes its height ({heights})")
                await page.locator(frame).click()
                await page.locator(opened).first.wait_for()
            except PageTimeout as error:
                found.append(f"stopped: {str(error).splitlines()[0]}")
            await context.close()
        return [f"{name}, a picture in an answer: {line}" for line in found]

    return sum(await asyncio.gather(*(one(*way) for way in ways)), [])


async def check_changed_picture(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A changed picture shows as it was and as it is, in Changes, on the computer and the phone;
    a new one only as it is."""
    found: list[str] = []
    shown = """(sel) => [...document.querySelectorAll(`${sel} figure`)].map((f) =>
      `${f.querySelector('b').textContent} ${f.querySelector('img')?.naturalWidth || 0}`)"""

    async def window(page) -> None:
        await page.goto(f"{at['codoh']}?demo&chat=demo-1&change=picture", wait_until="networkidle")
        await page.locator("button", has_text="2 changed").first.click()
        for name, wanted in (
            ("forecast.png", ["Before 1440", "Now 1440"]),
            ("new.png", ["New 1440"]),
        ):
            await page.locator(".cx-scm-file", has_text=name).click()
            word = page.locator(".cx-pair figcaption", has_text=wanted[-1].split()[0])
            await word.wait_for()
            await page.wait_for_timeout(100)
            got = await page.evaluate(shown, ".cx-pair")
            if got != wanted:
                found.append(f"{name}: {got}")

    async def phone(page) -> None:
        await page.goto(f"{at['codoh_phone']}?demo&chat=c1&change=picture")
        await page.get_by_role("tab", name="Changes").or_(page.get_by_text("Changes")).first.click()
        await page.locator(".pc-file", has_text="home-dark.png").first.click()
        await page.locator(".pc-pair img").nth(1).wait_for()
        await page.wait_for_timeout(100)
        got = await page.evaluate(shown, ".pc-pair")
        if got != ["Before 1280", "Now 1280"]:
            found.append(f"on the phone: {got}")

    async def one(steps, wide, high) -> None:
        async with gate:
            context = await browser.new_context(viewport={"width": wide, "height": high})
            page = await context.new_page()
            page.set_default_timeout(6000)
            page.on("pageerror", lambda error: found.append(f"script error: {error}"))
            try:
                await steps(page)
            except PageTimeout as error:
                found.append(f"stopped: {str(error).splitlines()[0]}")
            await context.close()

    await asyncio.gather(one(window, 1500, 860), one(phone, 390, 844))
    return [f"Codoh, a changed picture: {line}" for line in found]


# The height of the first picture's frame, as often as the page is drawn.
FRAME_HEIGHTS = """(frame) => {
  window.__heights = [];
  const look = () => {
    const pic = document.querySelector(frame);
    if (pic) window.__heights.push(Math.round(pic.getBoundingClientRect().height));
    requestAnimationFrame(look);
  };
  look();
}"""


# A phone's share menu, that opens only right after a tap: `__late` says this one isn't.
SHARE_MENU = """() => {
  window.__shared = [];
  window.__late = true;
  navigator.canShare = () => true;
  navigator.share = async ({ files }) => {
    if (window.__late) {
      window.__late = false;
      throw new DOMException("no tap", "NotAllowedError");
    }
    window.__shared.push([files[0].name, await files[0].text()]);
  };
}"""


async def check_phone_save(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Save to phone gives the share menu the file as it is; when that came too long after the
    tap for a phone to open it, a button does."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 390, "height": 844})
        page = await context.new_page()
        page.set_default_timeout(5000)
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['codoh_phone']}?demo&chat=c1", wait_until="networkidle")
        await page.evaluate(SHARE_MENU)
        try:
            await page.locator("#pc-thread .pc-file-link", has_text="useTheme.ts").first.click()
            await page.locator(".pc-viewer .pc-ln").nth(9).wait_for()
            await page.get_by_label("File actions").click()
            await page.get_by_role("button", name="Save to phone").click()
            await page.get_by_role("button", name="Save or share").click()
            await page.wait_for_timeout(200)
            shared = await page.evaluate("window.__shared")
            if len(shared) != 1 or shared[0][0] != "useTheme.ts" or "toggle" not in shared[0][1]:
                found.append(f"the share menu got {shared}")
        except PageTimeout as error:
            found.append(f"stopped: {str(error).splitlines()[0]}")
        await context.close()
    return [f"Codoh's phone app, saving a file: {line}" for line in found]


async def check_header_words(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """In a narrow header nothing is cut off in the middle of a word: names end in dots, and
    Files, Terminal and Run become icons."""
    found: list[str] = []
    cut = """() => [...document.querySelectorAll('.cx-head .cx-chip')].filter((c) =>
      !c.querySelector('.cx-chip-name') && c.scrollWidth > c.clientWidth).map((c) => c.id)"""
    async with gate:
        context = await browser.new_context(viewport={"width": 1920, "height": 700})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['codoh']}?demo&chat=demo-1", wait_until="networkidle")
        await page.locator("#cx-chip-changes").click()
        for wide in (1300, 1440, 1536, 1600, 1700, 1800):
            await page.set_viewport_size({"width": wide, "height": 700})
            await page.wait_for_timeout(120)
            if chips := await page.evaluate(cut):
                found.append(f"{wide} wide: {', '.join(chips)} cut off")
        await context.close()
    return [f"Codoh, the header: {line}" for line in found]


# git's answer about a folder, or about one file in it, takes a while; it names its own branch.
SLOW_GIT = """([folder, ms, file]) => {
  const api = window.pywebview.api, asked = api.codoh_git;
  api.codoh_git = async (of, repo, op, args) => {
    const r = await asked(of, repo, op, args);
    if (file ? args.path !== file : op !== 'status' || !of.endsWith(folder)) return r;
    await new Promise((done) => setTimeout(done, ms));
    return { ...r, branch: 'slow/branch' };
  };
}"""


async def check_changes_steady(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Changes, read while you go on: what git says about one project never shows at another,
    a commit message you're writing keeps the cursor, and an edit made elsewhere shows by
    itself, while a difference that's the same isn't drawn again."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1700, "height": 860})
        page = await context.new_page()
        page.set_default_timeout(6000)
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        try:
            await page.goto(f"{at['codoh']}?demo&chat=demo-1", wait_until="networkidle")
            await page.locator("#cx-chip-changes").click()
            await page.locator(".cx-scm-file").first.wait_for()
            box = page.locator("#cx-commit-msg")
            await box.click()
            await page.keyboard.type("fix: ")
            await page.evaluate("codohDemoCommit(), window.dispatchEvent(new Event('focus'))")
            await page.wait_for_timeout(400)  # a commit made in a terminal: Changes is read again
            await page.keyboard.type("empty days")
            if (text := await box.input_value()) != "fix: empty days":
                found.append(f"the commit message says {text!r}")
            row = page.locator(".cx-scm-file", has_text="forecast.ts")
            await page.evaluate("document.querySelector('.cx-hunk').dataset.mine = 1")
            await page.evaluate("codohDemoEdit()")
            await row.get_by_text("+12").wait_for()
            if not await page.locator(".cx-hunk[data-mine]").count():
                found.append("the same difference was drawn again")
            await page.evaluate(SLOW_GIT, ["weather-app", 400, "src/forecast.ts"])
            await row.click()
            await page.locator(".cx-scm-file", has_text="DayCard.tsx").click()
            await page.wait_for_timeout(600)
            if "DayCard" not in (name := await page.locator(".cx-diff-name").inner_text()):
                found.append(f"DayCard.tsx was clicked last, but this shows: {name}")
            await page.evaluate(SLOW_GIT, ["weather-app", 500])
            await page.locator("#cx-insp-refresh").click()
            await page.locator("[data-chat=demo-3]").click()
            await page.wait_for_timeout(900)
            if "slow/branch" in await page.locator(".cx-head").inner_text():
                found.append("another project's branch shows in the header")
        except PageTimeout as error:
            found.append(f"stopped: {str(error).splitlines()[0]}")
        await context.close()
    return [f"Codoh, Changes: {line}" for line in found]


async def check_box_stays(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A message sent by a button (a suggestion, Try again) leaves what you're writing alone."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1300, "height": 900})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['codoh']}?demo&chat=demo-3", wait_until="networkidle")
        await page.evaluate(SETTLED)
        await page.locator("#cx-input").fill("Half a thought")
        suggestion = page.locator(".cx-suggestion").first
        text = await suggestion.inner_text()
        await suggestion.click()
        await page.locator("#cx-thread .cx-bubble").first.wait_for(timeout=5000)
        said = await page.locator("#cx-thread .cx-bubble").first.inner_text()
        if text not in said:
            found.append(f"the suggestion wasn't sent, but {said!r}")
        left = await page.locator("#cx-input").input_value()
        if left != "Half a thought":
            found.append(f"a suggestion left {left!r} in the message box")
        await context.close()
    return [f"Codoh: {line}" for line in found]


async def check_drafts(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """What's typed and attached waits in its chat, on the computer and the phone: also when the
    app was closed meanwhile."""
    found: list[str] = []
    look = """([box, files]) => [(document.querySelector(box) || {}).value,
      [...document.querySelectorAll(files)].filter((n) => /mockup/.test(n.textContent)).length]"""
    pages = [("Codoh", f"{at['codoh']}?demo&chat=demo-1", (1300, 900), "#cx-input", ".cx-att",
              "#cx-attach"),
             ("Codoh's phone app", f"{at['codoh_phone']}?demo&chat=c1", (390, 844), "#pc-input",
              ".pc-att", "[aria-label='Attach a photo or file']")]  # fmt: skip
    for app, url, (wide, high), box, files, clip in pages:
        async with gate:
            context = await browser.new_context(viewport={"width": wide, "height": high})
            page = await context.new_page()
            page.on("pageerror", lambda error: found.append(f"script error: {error}"))
            await page.goto(url, wait_until="networkidle")
            await page.evaluate(SETTLED)
            if app == "Codoh":  # the demo picks mockup.png
                await page.locator(clip).click()
            else:
                async with page.expect_file_chooser() as chooser:
                    await page.locator(clip).click()
                picked = {"name": "mockup.png", "mimeType": "text/plain", "buffer": b"picture"}
                await (await chooser.value).set_files(picked)
            await page.locator(files).first.wait_for(timeout=5000)
            await page.locator(box).fill("half a thought")

            async def waits(when: str, want: list, page=page, app=app, sel=(box, files)) -> None:
                try:
                    same = f"({look})({json.dumps(sel)}).join() === {json.dumps(want)}.join()"
                    await page.wait_for_function(same, timeout=4000)
                except PageTimeout:
                    found.append(f"{app}, {when}: {await page.evaluate(look, list(sel))}")

            if app == "Codoh":
                await page.locator(".cx-chat-title", has_text="Add a dark mode toggle").click()
                await waits("in another chat", ["", 0])
                await page.locator(".cx-chat-title", has_text="Fix the empty days").click()
            else:
                await page.locator(".pc-chatview [aria-label=Back]").click()
                await page.wait_for_function("!document.querySelector('.pc-chatview')")
                await page.evaluate("window.PhoneCodoh.open('c1')")
            await waits("back in the chat", ["half a thought", 1])
            await page.locator(box).press("End")
            await page.keyboard.type(", and more")
            await page.wait_for_timeout(600)  # kept a moment after the last key
            await page.reload(wait_until="networkidle")
            await waits("opened again", ["half a thought, and more", 1])
            await context.close()
    return [f"Drafts: {line}" for line in found]


async def check_dictation_left(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Another chat opened while you dictate: the words go to the chat they were said in, none
    into the other one, and the phone's microphone goes off."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1300, "height": 900})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['codoh']}?demo&chat=demo-1", wait_until="networkidle")
        await page.evaluate(SETTLED)
        box = page.locator("#cx-input")
        await box.fill("Also")
        await page.locator("#cx-mic").click()
        await page.wait_for_function("document.querySelector('#cx-input').value.length > 8")
        partly = await box.input_value()
        await page.locator(".cx-chat-title", has_text="Add a dark mode toggle").click()
        await page.wait_for_timeout(900)  # the words would be there by now
        other = await box.input_value()
        if other:
            found.append(f"Codoh: the other chat got {other!r}")
        await page.locator(".cx-chat-title", has_text="Fix the empty days").click()
        await page.wait_for_function("document.querySelector('#cx-input').value")
        back = await box.input_value()
        whole = await page.evaluate("App.api.codoh_dictate_stop(false).then((r) => r.text)")
        if back != f"Also {whole}":
            found.append(f"Codoh: {partly!r}, all of it said, became {back!r}")
        await context.close()
    async with gate:
        context = await browser.new_context(viewport={"width": 390, "height": 844})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['codoh_phone']}?demo&chat=c1", wait_until="networkidle")
        await page.evaluate(SETTLED)
        await page.evaluate("""() => {  // a microphone that can be looked at
          const tone = new AudioContext().createMediaStreamDestination();
          window.openMic = async () => { window.mic = tone.stream; return tone.stream; };
        }""")
        await page.locator("#pc-input").fill("Also")
        await page.locator(".pc-box [aria-label=Dictate]").click()
        await page.locator(".pc-box .pc-btn.rec").wait_for(timeout=5000)
        await page.locator(".pc-chatview [aria-label=Back]").click()
        await page.wait_for_function("!document.querySelector('.pc-chatview')")
        if await page.evaluate("window.mic.getTracks()[0].readyState") != "ended":
            found.append("the phone's microphone stays on")
        await page.evaluate("window.PhoneCodoh.open('c1')")
        back = await page.locator("#pc-input").input_value()
        if back != "Also run the tests and check dark mode contrast":
            found.append(f"the phone's chat has {back!r}")
        await context.close()
    return [f"Dictating while leaving: {line}" for line in found]


async def check_dictation_sent(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Enter or Send while you dictate: the message goes once, with all the words in it."""
    found: list[str] = []
    tidy = "App.api.codoh_dictate_stop(false).then((r) => App.api.codoh_tidy_dictation(r.text))"
    pages = [("Codoh", f"{at['codoh']}?demo&chat=demo-1", "#cx-input", "#cx-mic", "Enter",
              "#cx-thread .cx-bubble", f"{tidy}.then((r) => r.text)"),
             ("Codoh's phone app", f"{at['codoh_phone']}?demo&chat=c1", "#pc-input",
              ".pc-box [aria-label=Dictate]", "#pc-send", "#pc-thread .pc-bubble",
              "'Run the tests and check dark mode contrast.'")]  # fmt: skip
    for app, url, box, mic, send, said, words in pages:
        async with gate:
            context = await browser.new_context(viewport={"width": 1300, "height": 900})
            page = await context.new_page()
            page.on("pageerror", lambda error: found.append(f"script error: {error}"))
            await page.goto(url, wait_until="networkidle")
            await page.evaluate(SETTLED)
            await page.locator(box).fill("Also")
            await page.locator(mic).click()
            await page.wait_for_timeout(700)  # some of the words are said
            if send == "Enter":
                await page.locator(box).press("Enter")
            else:
                await page.locator(send).click()
            want = f"Also {await page.evaluate(words)}"
            try:
                await page.wait_for_function(
                    "([said, want]) => [...document.querySelectorAll(said)]"
                    ".some((n) => n.innerText.trim() === want)",
                    arg=[said, want],
                    timeout=6000,
                )
            except PageTimeout:
                last = await page.locator(said).last.inner_text()
                found.append(f"{app}: the last message is {last!r}")
            await page.wait_for_timeout(600)
            left = await page.locator(box).input_value()
            if left or await page.locator(f"{mic}:is(.recording, .rec)").count():
                found.append(f"{app}: the box still has {left!r}")
            await context.close()
    return [f"Sending while dictating: {line}" for line in found]


async def check_phone_new_chat(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """New chat on the phone: Start opens the chat, with your message in it."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 390, "height": 844})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['codoh_phone']}?demo", wait_until="networkidle")
        await page.get_by_label("New chat", exact=True).first.click()
        await page.locator(".pc-prompt").fill("Add a test for the parser")
        async with page.expect_file_chooser() as chooser:
            await page.locator(".pc-sheet [aria-label='Attach a photo or file']").click()
        picked = {"name": "parser.txt", "mimeType": "text/plain", "buffer": b"rules"}
        await (await chooser.value).set_files(picked)
        await page.locator(".pc-sheet .pc-att").wait_for(timeout=5000)
        await page.locator(".pc-sheet .pc-b.primary").click()
        try:
            await page.locator(".pc-chatview .pc-bubble").first.wait_for(timeout=5000)
            said = await page.locator(".pc-chatview .pc-bubble").first.inner_text()
            if (
                said.split("\n")[0].strip() != "Add a test for the parser"
                or "parser.txt" not in said
            ):
                found.append(f"it opened a chat with {said!r}")
            await page.wait_for_function("!document.querySelector('.pc-sheet')", timeout=3000)
        except PageTimeout:
            found.append("Start doesn't open the chat")
        await context.close()
    return [f"New chat on the phone: {line}" for line in found]


async def check_phone_back_button(
    browser, gate: asyncio.Semaphore, at: dict[str, str]
) -> list[str]:
    """Android's Back closes what's open, the top one first, and leaves the app only when
    nothing is; closing by its own button leaves no step behind."""
    found: list[str] = []
    android = {
        "viewport": {"width": 390, "height": 844}, "is_mobile": True, "has_touch": True,
        "user_agent": "Mozilla/5.0 (Linux; Android 16; Pixel 9) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/143.0.0.0 Mobile Safari/537.36",
    }  # fmt: skip
    steps = "() => (history.state && history.state.layers) || 0"

    async def there(page, wanted: int) -> None:
        await page.wait_for_function(f"() => ({steps})() === {wanted}")

    async with gate:
        context = await browser.new_context(**android)
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"codoh: script error: {error}"))
        await page.goto(f"{at['codoh_phone']}?demo", wait_until="networkidle")
        views = "() => document.querySelectorAll('#codoh-view > .pc-view:not(.pc-out)').length"
        await page.locator(".pc-chat").first.click()
        await there(page, 1)
        await page.locator("#codoh-view > .pc-view:last-child .pc-head button").last.click()
        await page.locator(".pc-sheet-back.on").wait_for()
        await there(page, 2)
        await page.go_back()
        await page.wait_for_function("() => !document.querySelector('.pc-sheet-back.on')")
        if await page.evaluate(views) != 2:
            found.append("codoh: Back on a sheet closed the chat too")
        await page.go_back()
        await page.wait_for_function(f"() => ({views})() === 1")
        await page.locator(".pc-chat").first.click()
        await there(page, 1)
        await page.locator("#codoh-view > .pc-view:last-child .pc-head button").first.click()
        await there(page, 0)  # closed by its own arrow: nothing left for Back to do
        await context.close()

        context = await browser.new_context(**android)
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"abdoh: script error: {error}"))
        await page.goto(f"{at['abdoh_phone']}?demo", wait_until="networkidle")
        await page.locator("#menu-button").click()
        await there(page, 1)
        await page.locator("#open-settings").click()
        await page.locator("#settings-view").wait_for()
        for left in ("#settings-view", "#menu"):
            if await page.locator(left).is_visible():
                await page.go_back()
                await page.locator(left).wait_for(state="hidden")
        await there(page, 0)
        await page.locator("#controls-button").click()
        await there(page, 1)
        await page.locator("#controls-close").click()
        await there(page, 0)
        await context.close()
    return [f"the phone's Back button: {problem}" for problem in found]


async def check_phone_quick_back(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Back, and another chat at once (the first one still slides away): it shows its own."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 390, "height": 844})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['codoh_phone']}?demo&chat=c1", wait_until="networkidle")
        await page.locator("#pc-input").fill("for the first chat")
        await page.evaluate("""() => {
          document.querySelector(".pc-chatview [aria-label=Back]").click();
          window.PhoneCodoh.open("c2");
        }""")
        await page.wait_for_timeout(600)
        shown = await page.evaluate("""() => [document.querySelectorAll(".pc-chatview").length,
          document.querySelector("#pc-chat-title").innerText.split("\\n")[0],
          document.querySelectorAll("#pc-thread .pc-msg").length > 0,
          document.querySelector("#pc-input").value]""")
        if shown != [1, "Fix the contact form", True, ""]:
            found.append(f"it shows {shown}")
        await context.close()
    return [f"Back and another chat on the phone: {line}" for line in found]


async def check_phone_storage(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """The phone's storage full of chats opened long ago: they make room, and a chat and what's
    typed in it are kept. Unpaired: nothing of the chats stays."""
    found: list[str] = []
    fill = """() => { try { for (let n = 0; ; n++)
      localStorage.setItem(`codoh.phone.chat.old${n}`, "x".repeat(500000 / (1 + (n > 8) * 99)));
    } catch (e) { return Object.keys(localStorage).length; } }"""
    kept = """() => Object.keys(localStorage).filter((k) => k.startsWith("codoh.phone."))
      .map((k) => k.slice(12)).filter((k) => /^(chat|drafts|seen|home)/.test(k)).sort()"""
    async with gate:
        context = await browser.new_context(viewport={"width": 390, "height": 844})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['codoh_phone']}?demo", wait_until="networkidle")
        await page.evaluate(fill)
        await page.goto(f"{at['codoh_phone']}?demo&chat=c2", wait_until="networkidle")
        await page.locator("#pc-input").fill("half a thought")
        await page.wait_for_timeout(1200)
        await page.locator(".pc-chatview [aria-label=Back]").click()
        now = await page.evaluate(kept)
        if now != ["chat.c2", "drafts", "home", "seen"]:
            found.append(f"it keeps {now}")
        await page.evaluate("window.PhoneCodoh.forget()")
        if await page.evaluate(kept):
            found.append("an unpaired phone still has the chats")
        await context.close()
    return [f"The phone's storage: {line}" for line in found]


async def check_quick_switch(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A click on another chat while a long one still loads: the last one clicked shows, and
    it's the one a message goes to."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1280, "height": 820})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['codoh']}?demo&chat=demo-3", wait_until="networkidle")
        said = "() => document.querySelector('#cx-thread').innerText.slice(0, 400)"
        third = await page.evaluate(said)
        await page.evaluate("() => window.Codoh.open('demo-1')")
        await page.wait_for_timeout(300)
        await page.evaluate("""() => {
          const real = App.api.codoh_chat, send = App.api.codoh_send;
          App.api.codoh_chat = async (id, ...rest) => {
            const answer = await real(id, ...rest);
            if (id === "demo-2" && !rest[0]) await new Promise((r) => setTimeout(r, 500));  // long
            return answer;
          };
          App.api.codoh_send = (id, ...rest) => { window.__to = id; return send(id, ...rest); };
          window.Codoh.open("demo-2");
          window.Codoh.open("demo-3");
        }""")
        await page.wait_for_timeout(1100)
        if await page.evaluate(said) != third:
            found.append("the messages of the one before show")
        await page.locator("#cx-input").fill("run the tests")
        await page.keyboard.press("Enter")
        await page.wait_for_timeout(200)
        shown = await page.evaluate("""() => {
          const words = (sel) => document.querySelector(sel).textContent.trim();
          return [words(".cx-title"), words(".cx-chat.active .cx-chat-title"), window.__to];
        }""")
        if shown[0] != shown[1] or shown[2] != "demo-3":
            found.append(f"the page shows {shown[0]!r}, the list {shown[1]!r}, sent to {shown[2]}")
        await context.close()
    return [f"Another chat while one loads: {line}" for line in found]


async def check_live_list(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A chat that works in the background: the list says so, that it needs you, and that it's
    done, by itself; the search box keeps its words and nothing is drawn again for nothing."""
    found: list[str] = []
    change = """async (now) => {
      if (!window.realState) window.realState = App.api.codoh_state;
      const quiet = { running: false, waiting: false, unread: false };
      App.api.codoh_state = async () => { const s = await window.realState();
        s.chats.forEach((c) => Object.assign(c, quiet, now[c.id] || {})); return s; };
      const before = document.querySelector(".cx-projects");
      onShellEvent(["chats", null]);
      await new Promise((r) => setTimeout(r, 200));
      const row = document.querySelector('.cx-chat[data-chat="demo-2"]');
      return { same: before === document.querySelector(".cx-projects"),
        says: row ? row.querySelector("small").textContent : "",
        dot: row ? row.firstChild.className : "",
        plain: !row || getComputedStyle(row.querySelector("small")).backgroundImage === "none",
        typed: document.querySelector(".cx-find input").value,
        there: document.activeElement === document.querySelector(".cx-find input") };
    }"""
    async with gate:
        context = await browser.new_context(viewport={"width": 1280, "height": 820})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['codoh']}?demo&chat=demo-1", wait_until="networkidle")
        await page.evaluate("localStorage.removeItem('abdoh.codoh.drafts')")
        title = await page.evaluate(
            "document.querySelector('.cx-chat[data-chat=\"demo-2\"] .cx-chat-title').textContent"
        )
        await page.locator(".cx-find input").fill(title[:6])
        seen = [
            await page.evaluate(change, {"demo-2": now})
            for now in (
                {},
                {"running": True},
                {"running": True, "waiting": True},
                {"unread": True},
                {"unread": True},
            )
        ]
        if "running" not in seen[1]["dot"]:
            found.append(f"a chat that works: {seen[1]}")
        if seen[2]["says"] != "Needs you" or "wait" not in seen[2]["dot"]:
            found.append(f"a chat that waits for you: {seen[2]}")
        if seen[3]["says"] != "Done" or "running" in seen[3]["dot"]:
            found.append(f"a chat that's done: {seen[3]}")
        if not all(s["plain"] for s in seen):
            found.append("a mark looks like a button")
        if not seen[4]["same"]:
            found.append("the list is drawn again though nothing changed")
        if any(s["typed"] != title[:6] or not s["there"] for s in seen):
            found.append(f"the search box: {[(s['typed'], s['there']) for s in seen]}")
        await page.locator(".cx-find input").fill("")
        await page.locator('.cx-chat[data-chat="demo-2"]').click()
        await page.wait_for_timeout(300)
        await page.locator("#cx-input").fill("half a thought")
        await page.wait_for_timeout(500)
        await page.locator('.cx-chat[data-chat="demo-1"]').click()
        await page.wait_for_timeout(300)
        says = "document.querySelector('.cx-chat[data-chat=\"demo-2\"] small').textContent"
        if await page.evaluate(says) != "Draft":
            found.append(f"a chat with an unsent message says {await page.evaluate(says)!r}")
        await context.close()
    return [f"The live list of chats: {line}" for line in found]


async def check_commit_place(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A commit message being written stays with its project."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1450, "height": 900})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['codoh']}?demo&chat=demo-1", wait_until="networkidle")
        await page.evaluate(SETTLED)
        titles = {"weather": "Fix the empty days", "portfolio": "Explain the project layout"}
        box = page.locator("#cx-commit-msg")
        await page.keyboard.press("Control+Alt+b")
        await page.locator(".cx-insp-tab[data-tab=changes]").click()
        await box.fill("fix: the empty days")
        seen = []
        for title in ("portfolio", "weather"):
            await page.locator(".cx-chat-title", has_text=titles[title]).click()
            await page.wait_for_function(
                "(t) => (document.querySelector('.cx-title') || {}).textContent.includes(t)",
                arg=titles[title],
            )
            await box.wait_for(timeout=5000)
            await page.wait_for_timeout(300)  # its changes are read
            seen.append(await box.input_value())
        if seen != ["", "fix: the empty days"]:
            found.append(f"the other project shows {seen[0]!r}, and back in the first {seen[1]!r}")
        await context.close()
    return [f"Commit message: {line}" for line in found]


async def check_phone_commit(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Changes on the phone: the AI writes the commit message into its box."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 390, "height": 844})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['codoh_phone']}?demo&chat=c1", wait_until="networkidle")
        await page.locator(".pc-tab[data-tab=changes]").click()
        ai = page.get_by_label("Write the message with AI")
        await ai.click()
        try:
            await page.wait_for_function(
                "document.querySelector('.pc-commit-msg').value.startsWith('feat:')", timeout=3000
            )
        except PageTimeout:
            found.append("the AI's message doesn't come")
        if "busy" in (await ai.get_attribute("class") or ""):
            found.append("its button stays busy")
        await context.close()
    return [f"Commit on the phone: {line}" for line in found]


async def check_queue_edit(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A queued message is edited in the message box: it keeps its lines, and what was being
    written comes back afterwards."""
    async with gate:
        context = await browser.new_context(viewport={"width": 1300, "height": 900})
        page = await context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(f"Codoh: script error: {error}"))
        await page.goto(f"{at['codoh']}?demo&chat=demo-busy", wait_until="networkidle")
        await page.evaluate(SETTLED)
        words, box = page.locator(".cx-queue-text").first, page.locator("#cx-input")
        await box.fill("Half written")
        await words.dblclick()
        await box.fill("The first line")
        await box.press("Shift+Enter")
        await page.keyboard.type("and the second")
        await page.keyboard.press("Enter")
        await page.wait_for_timeout(600)
        after = await box.input_value()
        await words.dblclick()
        text = await box.input_value()
        await box.fill("Never mind")
        await box.press("Escape")
        await words.dblclick()
        kept = await box.input_value()
        await context.close()
        context = await browser.new_context(viewport={"width": 390, "height": 844})
        phone = await context.new_page()
        phone.on("pageerror", lambda error: errors.append(f"Codoh phone: script error: {error}"))
        await phone.goto(f"{at['codoh_phone']}?demo&chat=c1", wait_until="networkidle")
        await phone.evaluate(SETTLED)
        said = phone.locator("#pc-input")
        await said.fill("Half written")
        await phone.locator(".pc-queued [aria-label=Options]").first.click()
        await phone.locator(".pc-choice", has_text="Edit").click()
        was = await said.input_value()
        await said.fill(f"{was}, please")
        await phone.locator("#pc-send").click()
        await phone.wait_for_timeout(1700)
        on_phone = [was, await phone.locator(".pc-queued > span").first.inner_text()]
        on_phone.append(await said.input_value())
        await context.close()
    want = "The first line\nand the second"
    found = list(errors)
    if text != want or kept != want:
        found.append(f"Codoh: an edited queued message became {text!r}, then {kept!r}")
    if after != "Half written":
        found.append(f"Codoh: after editing a queued message the box has {after!r}")
    if not on_phone[0] or on_phone[1:] != [f"{on_phone[0]}, please", "Half written"]:
        found.append(f"Codoh phone: editing a queued message gave {on_phone}")
    return found


async def check_limit(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A chat stopped by a used-up limit: its card's buttons, and what the chat list says."""
    found: list[str] = []
    now, wait, dont = "Go on now", "Go on at", "Don't wait"
    async with gate:
        for app, chat, card, wide in (
            ("codoh", "demo-limit", ".cx-limit", 1180),
            ("codoh_phone", "c5", ".pc-limit", 390),
        ):
            context = await browser.new_context(viewport={"width": wide, "height": 844})
            page = await context.new_page()
            page.on("pageerror", lambda error: found.append(f"script error: {error}"))
            await page.goto(f"{at[app]}?demo&chat={chat}", wait_until="networkidle")
            shown = []
            for press in ("", dont, wait, now):
                if press:
                    await page.locator(f"{card} button", has_text=press).click()
                    await page.wait_for_timeout(1700)
                said = await page.locator(f"{card} button").all_inner_texts()
                shown.append([next((b for b in (now, wait, dont) if b in s), s) for s in said])
                marked = await page.locator(".cx-goes-on").count() > 0
                if app == "codoh" and marked != (dont in shown[-1]):
                    found.append(f"the chat list is behind at {shown[-1]}")
            if shown != [[now, dont], [wait, now], [now, dont], []]:
                found.append(f"{app} shows {shown}")
            await context.close()
    return [f"A used-up limit's card: {line}" for line in found]


async def check_step_output(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A step's long output doesn't come with the chat: opening the step brings it."""
    found: list[str] = []
    command = "[data-kind=command]"
    pages = (
        ("codoh", "demo-1", 1280, ".cx-output pre", "passed",
         (f".cx-steps:has({command}) .cx-steps-head", f".cx-tool{command} .cx-tool-head")),
        ("codoh_phone", "c1", 390, ".pc-output", "no problems",
         (".pc-tools summary", ".pc-tool:has-text('lint')")),
    )  # fmt: skip
    async with gate:
        for app, chat, wide, output, words, clicks in pages:
            context = await browser.new_context(viewport={"width": wide, "height": 844})
            page = await context.new_page()
            page.on("pageerror", lambda error: found.append(f"script error: {error}"))
            await page.goto(f"{at[app]}?demo&chat={chat}", wait_until="networkidle")
            for sel in clicks:
                await page.locator(sel).first.click()
            await page.wait_for_timeout(300)
            shown = await page.locator(output).first.inner_text()
            if words not in shown:
                found.append(f"{app} shows {shown[:80]!r}")
            await context.close()
    return [f"A step's output: {line}" for line in found]


async def check_cloud_stop(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A Claude cloud task: no red Stop that doesn't stop, and the timer in m and s (316, 317)."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1450, "height": 900})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"Codoh cloud: script error: {error}"))
        view = "demo&chat=demo-cloud&cloud=running"
        await page.goto(f"{at['codoh']}?{view}", wait_until="networkidle")
        await page.evaluate(SETTLED)
        await page.wait_for_selector("#cx-working", timeout=15000)
        send = await page.evaluate(
            "(() => { const b = document.querySelector('#cx-send');"
            " return [b.className, b.title]; })()"
        )
        if "stop-there" not in send[0] or " stop" in f" {send[0]} ".replace("stop-there", ""):
            found.append(f"Codoh cloud: the send button isn't 'Stop on claude.ai' ({send})")
        if "claude.ai" not in send[1]:
            found.append(f"Codoh cloud: the button doesn't say where to stop it ({send[1]})")
        line = await page.evaluate("document.querySelector('#cx-working small').textContent")
        if not re.fullmatch(r"\d+m \d\ds · stop it on claude\.ai", line):
            found.append(f"Codoh cloud: the working line reads {line!r}")
        # one that waits for you on its page: the card says so, and its first button opens it
        await page.goto(f"{at['codoh']}?demo&chat=demo-cloud&cloud=needs", wait_until="networkidle")
        await page.wait_for_selector(".cx-cloud.needs .cx-tag.warn", timeout=15000)
        first = await page.evaluate(
            "document.querySelector('.cx-cloud-buttons .btn.primary')?.textContent"
        )
        if first != "Open on claude.ai":
            found.append(f"Codoh cloud: a task that waits offers {first!r} first")
        await context.close()
    return found


async def check_git_chip(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A commit made outside Codoh: the chip says No changes by itself (318A)."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1450, "height": 900})
        page = await context.new_page()
        await page.goto(f"{at['codoh']}?demo&chat=demo-4&steps=done", wait_until="networkidle")
        await page.evaluate(SETTLED)
        chip = "document.querySelector('#cx-chip-changes').textContent.trim()"
        await page.wait_for_function(f"{chip}.includes('2 changed')", timeout=15000)
        await page.evaluate("window.codohDemoCommit()")
        try:
            await page.wait_for_function(f"{chip} === 'No changes'", timeout=6000)
        except Exception:
            said = await page.evaluate(chip)
            found.append(f"Codoh: after a commit elsewhere the chip still says {said!r}")
        await context.close()
    return found


async def check_update_bar(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Codoh's Install shows a moving bar, then the installing line (318)."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1450, "height": 900})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"Codoh update: script error: {error}"))
        await page.goto(f"{at['codoh']}?demo&update", wait_until="networkidle")
        await page.evaluate(SETTLED)
        try:  # it looked by itself: its name says so, a click leads to Install
            await page.click(".cx-brand .cx-update:has-text('Update to 9.9.9')", timeout=8000)
        except Exception:
            found.append("Codoh doesn't say by itself that a newer version is out")
            await page.evaluate("window.openCodohSettings('general')")
        await page.wait_for_selector("#st-update-row", timeout=15000)
        install = "#st-update-row button:has-text('Install v9.9.9')"
        await page.wait_for_selector(install, timeout=8000)
        await page.click(install)
        try:
            await page.wait_for_selector("#st-update-row .update-bar", timeout=5000)
            await page.wait_for_function(
                "document.querySelector('#st-update-row').innerText.includes('Installing Codoh')",
                timeout=12000,
            )
        except Exception:
            text = await page.evaluate("document.querySelector('#st-update-row').innerText")
            found.append(f"Codoh: the update row didn't show the download ({text!r})")
        await context.close()
    return found


async def check_small_window(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Abdoh's window as small as it goes: every page and Customize have their place,
    and Home's top row fits on one line, also while you talk in a mode, and in the biggest text."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 760, "height": 540})
        page = await context.new_page()
        await page.goto(f"{at['abdoh']}?demo", wait_until="networkidle")
        over = await page.evaluate("""() => {
          const pages = [...document.querySelectorAll('.nav button')].filter((b) => b.offsetWidth);
          const last = pages.pop().getBoundingClientRect().bottom;
          return last - document.querySelector('#side-customize').getBoundingClientRect().top;
        }""")
        if over > 0:
            found.append(f"Abdoh in a small window: the last page is {over:.0f} px over Customize")
        await page.evaluate("handleEvent(['mode', 'Movie'])")
        await page.evaluate("handleEvent(['status', 'Listening to you...'])")
        widths = [(w, "normal") for w in (760, 900, 920, 1060, 1100, 1260, 1280)]
        for width, text in [*widths, (1100, "larger"), (1280, "larger")]:
            await page.set_viewport_size(
                {"width": width, "height": 540 if text == "normal" else 740}
            )
            await page.evaluate(
                "(t) => Arrange.setOption('look', 'text', t) || Studio.wear()", text
            )
            wide, high = await page.evaluate("""() => {
              const home = document.querySelector('#page-home');
              const row = document.querySelector('.topbar');
              return [home.scrollWidth - home.clientWidth, row.offsetHeight];
            }""")
            if wide > 1 or high > 85:
                where = f"at {width} px, {text} text"
                found.append(f"Abdoh's top row {where}: {wide} px too wide, {high} px high")
        await context.close()
    return found


async def check_looks(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Customizing Abdoh: a look colours the whole window at once, Undo and Done work, and with
    larger text everything still fits the window."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1100, "height": 740})
        page = await context.new_page()
        await page.goto(f"{at['abdoh']}?demo&theme=dark", wait_until="networkidle")
        colour = "getComputedStyle(document.documentElement).getPropertyValue('--frame').trim()"
        usual = await page.evaluate(colour)
        await page.click("#side-customize")
        await page.click('[data-tool="look"]')
        await page.click('[data-look="ocean"]')
        if await page.evaluate(colour) == usual:
            found.append("Abdoh: the Ocean look didn't colour the frame")
        await page.click('[data-choice="larger"]')
        wide = await page.evaluate(
            "[...document.querySelectorAll('.sidebar, main, .page.active, .composer')]"
            ".filter((n) => { const r = n.getBoundingClientRect();"
            " return r.right > innerWidth + 1 || r.bottom > innerHeight + 1; })"
            ".map((n) => n.className || n.tagName)"
        )
        if wide:
            found.append(f"Abdoh: with larger text these stick out of the window: {wide}")
        for _ in range(2):
            await page.click('[data-tool="undo"]')
        if await page.evaluate(colour) != usual or await page.is_enabled('[data-tool="undo"]'):
            found.append("Abdoh: Undo didn't bring the usual look back")
        await page.keyboard.press("Escape")  # the panel
        await page.keyboard.press("Escape")  # the bar
        if await page.locator(".studio").count():
            found.append("Abdoh: Escape didn't end customizing")
        await context.close()
    return found


async def check_home_cards(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Cards on Home: added in the bar, dragged and moved with the arrows, taken away, and kept;
    beside the conversation, above it, and in a narrow window nothing lies over anything."""
    found: list[str] = []
    names = "[...document.querySelectorAll('.home-card')].map((n) => n.dataset.card)"
    boxes = """() => {
      const r = (s) => document.querySelector(s).getBoundingClientRect();
      const [cards, chat, box] = [r('#home-cards'), r('#chat'), r('.composer')];
      const over = (a, b) => a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1
        && b.top < a.bottom - 1;
      return over(cards, chat) || over(cards, box) || chat.height < 80
        || box.bottom > innerHeight + 1;
    }"""

    async def expect(page, want: list[str], when: str) -> None:
        if (got := await page.evaluate(names)) != want:
            found.append(f"Abdoh's cards on Home {when}: {got}, not {want}")

    async with gate:
        context = await browser.new_context(viewport={"width": 1240, "height": 860})
        page = await context.new_page()
        page.on("pageerror", lambda e: found.append(f"Abdoh's cards on Home: {e}"))
        await page.goto(f"{at['abdoh']}?demo", wait_until="networkidle")
        await expect(page, [], "before any was added")
        await page.click("#side-customize")
        await page.click('[data-tool="cards"]')
        every = await page.evaluate("Object.keys(Cards.CARDS)")
        for name in every:
            await page.click(f'.card-pick[data-choice="{name}"]')
        await expect(page, every, "after adding all")
        for name in every[3:]:
            await page.click(f'.card-pick[data-choice="{name}"]')
        await page.click('[data-tool="cards"]')  # the panel closes, the bar stays
        first, second, third = every[:3]
        await page.focus(frame("home.cards", first))
        await page.keyboard.press("ArrowDown")
        await expect(page, [second, first, third], "after an arrow key")
        await carry(page, "home.cards", second, third)
        await expect(page, [first, third, second], "after dragging")
        await page.click('[data-tool="undo"]')
        await expect(page, [second, first, third], "after Undo")
        await call_it(page, "home.cards", second, "My own")
        await tool(page, "home.cards", first, "eye")
        await page.click('[data-tool="done"]')
        await expect(page, [second, third], "after taking one away")
        if await page.locator(f'[data-card="{second}"] h3').inner_text() != "My own":
            found.append("Abdoh's cards on Home: your own name for one isn't there")
        found += await page.evaluate("""async () => {
          const bad = [], wait = () => new Promise((done) => setTimeout(done, 60));
          const keep = (names) => Arrange.set('home.cards', { zones: { shown: names, away: [] } });
          const mine = Arrange.value('home.cards').zones;
          keep(['timers', 'modes']);
          Cards.draw();
          await wait();
          const chip = document.querySelector('.is-timers .chip');
          chip.focus();
          await Cards.refresh('timers');
          if (document.activeElement !== chip) bad.push('the timers card takes the cursor away');
          const line = () => document.querySelector('.is-timers .card-line');
          const at = line().querySelector('[data-at]').dataset.at;
          const all = document.querySelectorAll('.is-timers .card-more').length;
          line().querySelector('.card-more').click();
          await wait();
          const more = line().querySelector('[data-at]').dataset.at - at;
          if (Math.round(more) !== 300 || all !== 1) {
            bad.push(`+5 gives a timer ${more} s, ${all} rows can have more`);
          }
          const [mode] = (await App.api.modes()).modes;
          await App.api.activate_mode(mode.name);
          handleEvent(['mode', mode.name]);
          await wait();
          const on = document.querySelector('.is-modes .chip.on');
          if (!on || on.textContent !== mode.name) bad.push('the modes card stays behind');
          Arrange.set('home.cards', { zones: mine });
          return bad;
        }""")
        for width, side in ((1240, "beside"), (1240, "above"), (820, "beside")):
            await page.set_viewport_size({"width": width, "height": 860})
            await page.evaluate(f"Arrange.setOption('home.cards', 'side', '{side}'); Cards.draw()")
            if await page.evaluate(boxes):
                found.append(f"Abdoh's cards on Home, {side} at {width} px: they cover something")
        await context.close()
    return found


async def check_dialog_cursor(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A dialog puts the cursor in its first box, unless you're already in another one."""
    found: list[str] = []
    async with gate:
        for app in ("abdoh", "codoh"):
            context = await browser.new_context(viewport={"width": 1300, "height": 800})
            page = await context.new_page()
            await page.goto(f"{at[app]}?demo", wait_until="networkidle")
            seen = await page.evaluate("""async () => {
              const seen = [];
              for (const mine of [0, 1]) {
                const boxes = [el("input", { type: "text" }), el("input", { type: "text" })];
                const dialog = openModal({ title: "Two boxes", body: el("div", {}, boxes) });
                if (mine) boxes[1].focus();
                await new Promise((r) => setTimeout(r, 120));
                seen.push(boxes.indexOf(document.activeElement));
                dialog.close();
              }
              return seen;
            }""")
            if seen != [0, 1]:
                found.append(f"{app}: a dialog's cursor was in box {seen}, not in [0, 1]")
            await context.close()
    return found


async def check_voice_setting(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A setting changed by voice shows on Codoh's open Settings page, which stays where it is."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1450, "height": 500})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"Codoh settings: script error: {error}"))
        await page.goto(f"{at['codoh']}?demo", wait_until="networkidle")
        await page.evaluate("window.openCodohSettings('voice')")
        row = ".st-content .row:has-text('Talk over Codoh on a call')"
        await page.wait_for_selector(row, timeout=8000)
        seen = await page.evaluate("""async () => {
          const box = document.querySelector(".st-content");
          const on = () => [...document.querySelectorAll(".st-content .row")]
            .find((r) => r.innerText.includes("Talk over Codoh")).querySelector("input").checked;
          box.scrollTop = 120;
          const before = [on(), box.scrollTop];
          await App.api.save_settings({ call_barge_in: false });
          await window.CodohSettings.onSettings();
          return [before, [on(), box.scrollTop]];
        }""")
        if seen[0][0] is not True or seen[1][0] is not False:
            found.append(f"Codoh: a setting changed by voice isn't shown on its page ({seen})")
        if seen[0][1] != seen[1][1]:
            found.append(f"Codoh: the settings page jumped when one changed by voice ({seen})")
        await context.close()
    return found


async def check_answer_sign(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """No call, but Codoh said something and hears your answer: a small sign says so, and goes."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1450, "height": 900})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"Codoh answer: script error: {error}"))
        await page.goto(f"{at['codoh']}?demo", wait_until="networkidle")
        seen = await page.evaluate("""() => {
          const stopped = [], shown = [];
          App.api.call_stop = async () => { stopped.push(1); return { ok: true }; };
          const say = (e) => window.onShellEvent(["call", { short: true, ...e }]);
          const sign = () => document.querySelector(".call-sign");
          const text = () => sign() && sign().querySelector(".call-sign-text").textContent;
          for (const e of [{ state: "speaking", codoh: "Codoh wants to run a command. Allow it?" },
            { state: "listening" }, { state: "listening", hearing: true }, { state: "thinking" }]) {
            say(e);
            shown.push(text());
          }
          sign().querySelector("button").click();
          const overlay = Boolean(document.querySelector(".call-overlay"));
          say({ state: "listening", ended: true });
          return { shown, stopped: stopped.length, overlay, left: Boolean(sign()) };
        }""")
        words = ["Speaking…", "Listening for your answer", "Listening…", "Thinking…"]
        if seen != {"shown": words, "stopped": 1, "overlay": False, "left": False}:
            found.append(f"Codoh: the sign that it hears your answer is wrong ({seen})")
        await context.close()
    return found


async def check_phone_call_news(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A chat is done while you're on a call on the phone: the call says it, once it's quiet."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 390, "height": 844})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['codoh_phone']}?demo&chat=c2", wait_until="networkidle")
        await page.get_by_label("Talk with Codoh", exact=True).first.click()
        await page.locator(".pc-call").wait_for(timeout=5000)
        seen = await page.evaluate("""async () => {
          const state = () => document.querySelector(".pc-call").dataset.state;
          const later = () => new Promise((r) => setTimeout(r, 50));
          const quiet = async () => {
            for (let i = 0; i < 200 && state() !== "listening"; i++) await later();
          };
          const toasts = () => document.querySelectorAll(".toast.show, .toasts .toast").length;
          await quiet();
          PhoneCodoh.event({ type: "codoh", chat: "c1", text: "Codoh is done: The login works." });
          const said = state();
          await quiet();
          return { said, then: state(), toasts: toasts() };
        }""")
        if seen != {"said": "speaking", "then": "listening", "toasts": 0}:
            found.append(f"news during a call isn't said in it ({seen})")
        await context.close()
    return [f"A call on the phone: {line}" for line in found]


ASKED = """() => {
  window.asked = 0;
  const real = App.api.phone_state;
  App.api.phone_state = async () => {
    asked++;
    const state = await real();
    return window.phoneOn ? { ...state, running: true, tailscale: { shared: true } } : state;
  };
}"""


async def check_menu_status(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """What Codoh's menu says about the phone is asked when it opens, not all day: asking starts
    Tailscale's program, twice."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1450, "height": 900})
        page = await context.new_page()
        await page.clock.install()
        await page.goto(f"{at['codoh']}?demo", wait_until="networkidle")
        await page.evaluate(ASKED)
        await page.clock.run_for(65_000)  # over a minute goes by
        if asked := await page.evaluate("asked"):
            found.append(f"Codoh asked Tailscale {asked} times in a minute nobody touched it")
        line = "document.querySelector('.cx-menu small[data-says=phone]')?.textContent || ''"
        await page.click(".cx-side .cx-app-menu")
        was = await page.evaluate(line)
        await page.keyboard.press("Escape")
        await page.evaluate("window.phoneOn = true")
        await page.click(".cx-side .cx-app-menu")
        try:  # turned on meanwhile: the open menu says so, where it is
            await page.wait_for_function(f"({line}).startsWith('On: your phone')", timeout=5000)
        except Exception:
            found.append(f"Codoh's menu still says {await page.evaluate(line)!r} (was {was!r})")
        await context.close()
    return found


GOOD_MOD = """
CodohMods.hide("top.run");
CodohMods.rename("top.terminal", "Shell");
CodohMods.addButton("top", { label: "Hello", run: () => CodohMods.toast("hi") });
CodohMods.addMenuItem("chat", { label: "From a mod", line: "added", run: () => {} });
"""


async def check_mods(browser, gate: asyncio.Semaphore) -> list[str]:
    """The user's mods load on Codoh's page; one that throws is turned off (325)."""
    import tempfile

    from abdoh_core.web import SHARED_WEB_DIR
    from abdoh_core.webview_util import LocalAssetServer
    from codoh.ui.app import WEB_DIR

    found: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        mods = Path(tmp)
        (mods / "good").mkdir()
        (mods / "good" / "mod.js").write_text(GOOD_MOD, "utf-8")
        (mods / "good" / "mod.css").write_text(".cx-head { outline: 1px solid red; }", "utf-8")
        (mods / "bad").mkdir()
        (mods / "bad" / "mod.js").write_text("throw new Error('broken on purpose');", "utf-8")
        (mods / "badsel").mkdir()  # loads, then its selector breaks: only it goes off
        (mods / "badsel" / "mod.js").write_text('CodohMods.rename("div[", "x");', "utf-8")
        with LocalAssetServer(WEB_DIR, SHARED_WEB_DIR, mounts={"mods": mods}) as server:
            async with gate:
                context = await browser.new_context(viewport={"width": 1450, "height": 900})
                page = await context.new_page()
                page.on(
                    "pageerror", lambda error: found.append(f"Codoh mods: script error: {error}")
                )
                await page.goto(f"{server.url('index.html')}?demo&chat=demo-1&mods=live",
                                wait_until="networkidle")  # fmt: skip
                await page.evaluate(SETTLED)
                try:
                    await page.wait_for_function(
                        "document.body.innerText.includes('“Badsel” broke')", timeout=8000
                    )
                    got = await page.evaluate(MODS)
                except Exception as e:
                    got = {"error": str(e)}
                want = {"run": "none", "term": "Shell", "button": True, "item": True,
                        "outline": True, "broke": True, "loaded": 2}  # fmt: skip
                if got != want:
                    found.append(f"Codoh mods: {got} (wanted {want})")
                await context.close()
    return found


MODS = """async () => {
  const has = (selector, words) =>
    [...document.querySelectorAll(selector)].some((b) => b.textContent.includes(words));
  const run = document.getElementById("cx-chip-run");
  const term = document.getElementById("cx-chip-term");
  const button = has(".cx-head .cx-mod-btn", "Hello");
  document.getElementById("cx-chat-more").click();
  await new Promise((r) => setTimeout(r, 300));
  const item = has('.cx-menu[data-menu="chat"] .cx-mod-item', "From a mod");
  const outline = getComputedStyle(document.querySelector(".cx-head")).outlineStyle === "solid";
  const broke = document.body.innerText.includes("“Bad” broke and was turned off");
  const loaded = window.CodohModsLoader.loaded().length;
  return {
    loaded, button, item, outline, broke,
    run: run ? getComputedStyle(run).display : "missing",
    term: term ? term.textContent.trim() : "missing",
  };
}"""


CHAT_FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "chat_apps"
# What each site's scripts must read from its saved pages (ABDOH_EPIC_25.md, stories 320, 324).
CHAT_EXPECTED = {
    ("whatsapp", "whatsapp_qr.html", "state"): "qr",
    ("whatsapp", "whatsapp_phone.html", "state"): "phone",
    ("whatsapp", "whatsapp_list.html", "state"): "linked",
    ("whatsapp", "whatsapp_changed.html", "chats"): None,
    ("whatsapp", "whatsapp_list.html", "chats"): [
        {"id": "Sam Example", "name": "Sam Example", "unread": 2,
         "preview": "Are you coming tonight?", "kind": "unknown"},
        {"id": "Football Group", "name": "Football Group", "unread": 12,
         "preview": "Lee: Saturday at 5?", "kind": "group"},
        {"id": "+49 151 0000000", "name": "+49 151 0000000", "unread": 0,
         "preview": "Hi, is this the bike for sale?", "kind": "unknown"},
    ],
    ("whatsapp", "whatsapp_list.html", "current"): {
        "name": "Sam Example", "kind": "private", "composer": True},
    ("whatsapp", "whatsapp_group.html", "current"): {
        "name": "Football Group", "kind": "group", "composer": True},
    ("telegram", "telegram_qr.html", "state"): "qr",
    ("telegram", "telegram_list.html", "state"): "linked",
    ("telegram", "telegram_list.html", "current"): {
        "name": "Sam Example", "kind": "private", "composer": True},
}  # fmt: skip


async def check_memory_days(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Abdoh's Memory page: a week of days with their headlines, the earlier ones by month, a
    search over them, and a day whose words are gone still opens with its summary."""
    found: list[str] = []
    async with gate:
        context = await browser.new_context(viewport={"width": 1100, "height": 900})
        page = await context.new_page()
        page.on("pageerror", lambda error: found.append(f"script error: {error}"))
        await page.goto(f"{at['abdoh']}?demo&page=memory", wait_until="networkidle")
        await page.evaluate(SETTLED)
        days = page.locator("#conv-list .memory-item")
        await days.first.wait_for()
        few = await days.count()
        await page.locator("#conv-more").click()
        months = await page.locator("#conv-list .memory-group").all_text_contents()
        if few != 7 or await days.count() <= few or months != ["October 2026"]:
            found.append(f"{few} days, then {await days.count()} in {months}")
        await page.locator("#conv-search input").fill("lisbon tap")
        await days.nth(1).wait_for(state="detached")
        if "Flights to Lisbon" not in await days.first.inner_text():
            found.append("the search doesn't find the day by its summary")
        await days.first.locator("button", has_text="Open").click()
        text = await page.locator(".conv-summary").inner_text()
        if "89 euros" not in text or "**" in text or await page.locator(".conv-exchange").count():
            found.append(f"a day with only its summary shows: {text}")
        await page.keyboard.press("Escape")
        await page.locator("#conv-search input").fill("submarine")
        await page.locator("#conv-none").wait_for()
        await page.locator("#conv-search input").fill("")
        await days.nth(few).wait_for()
        await context.close()
    return [f"The Memory page's days: {line}" for line in found]


async def check_chat_sites(browser, gate: asyncio.Semaphore) -> list[str]:
    """Each chat app's page scripts on its saved pages: they read what's there, mark a chat to
    open, know a sent message from one still waiting, and say when the page changed."""
    import json

    from abdoh.chat_apps import telegram_web, whatsapp_web

    sites = {"whatsapp": whatsapp_web.SITE, "telegram": telegram_web.SITE}
    found: list[str] = []

    def same(got, want, where):
        if got != want:
            found.append(f"Chat apps: {where} gave {json.dumps(got)}, not {json.dumps(want)}")

    async with gate:
        context = await browser.new_context()
        page = await context.new_page()
        for (app, fixture, script), want in CHAT_EXPECTED.items():
            await page.set_content((CHAT_FIXTURES / fixture).read_text("utf-8"))
            got = await page.evaluate(sites[app].js[script])
            same(got, want, f"{app} {script}() on {fixture}")
        wa, tg = sites["whatsapp"], sites["telegram"]
        await page.set_content((CHAT_FIXTURES / "whatsapp_list.html").read_text("utf-8"))
        messages = await page.evaluate(wa.js["messages"], 3)
        same([[m["sender"], m["text"], m["kind"], m["from_me"]] for m in messages],
             [["me", "Hi Sam", "text", True], ["Sam Example", "Are you coming tonight?", "text",
                                                  False], ["Sam Example", "", "voice", False]],
             "whatsapp messages(3)")  # fmt: skip
        same(await page.evaluate(wa.js["sent"], "Hi Sam"), "sent", "whatsapp sent()")
        same(await page.evaluate(wa.js["mark"], "Football Group"), True, "whatsapp mark()")
        same(await page.locator('[data-abdoh-target="1"]').count(), 1, "whatsapp marked rows")
        same(await page.evaluate(wa.js["mark"], "Nobody"), False, "whatsapp mark(Nobody)")
        same(await page.evaluate(wa.js["watch"]), True, "whatsapp watch()")
        await page.set_content((CHAT_FIXTURES / "whatsapp_group.html").read_text("utf-8"))
        same(await page.evaluate(wa.js["sent"], "I'll be late"), "pending", "whatsapp pending")
        await page.set_content((CHAT_FIXTURES / "whatsapp_2026.html").read_text("utf-8"))
        chats = await page.evaluate(wa.js["chats"])
        same([[c["name"], c["kind"]] for c in chats], [["Sam 🌸", "unknown"],
                                                       ["Football", "group"]],
             "whatsapp chats() of 2026")  # fmt: skip
        current = await page.evaluate(wa.js["current"])
        same(current["name"], "Sam 🌸", "whatsapp current() name with an emoji")
        messages = await page.evaluate(wa.js["messages"], 10)
        same([[m["sender"], m["text"], m["kind"], m["from_me"], m["at"][:5]] for m in messages],
             [["Sam 🌸", "Hey 👋", "text", False, "00:42"], ["me", "Hi Sam", "text", True, "00:59"],
              ["Sam 🌸", "", "voice", False, "01:00"]], "whatsapp messages() of 2026")  # fmt: skip
        same(await page.evaluate(wa.js["sent"], "Hi Sam"), "sent", "whatsapp sent() of 2026")
        await page.set_content((CHAT_FIXTURES / "telegram_list.html").read_text("utf-8"))
        chats = await page.evaluate(tg.js["chats"])
        same([[c["name"], c["unread"], c["kind"], c["preview"]] for c in chats],
             [["Sam Example", 2, "private", "Are you coming tonight?"],
              ["Football Group", 12, "group", "Lee: Saturday at 5?"],
              ["Saved Messages", 0, "self", "a note"]], "telegram chats()")  # fmt: skip
        messages = await page.evaluate(tg.js["messages"], 10)
        same([[m["sender"], m["text"], m["kind"], m["from_me"]] for m in messages],
             [["Sam Example", "Hey!", "text", False], ["me", "Hi Sam", "text", True],
              ["Sam Example", "Are you coming tonight?", "text", False],
              ["Sam Example", "", "voice", False]], "telegram messages()")  # fmt: skip
        same(await page.evaluate(tg.js["sent"], "Hi Sam"), "sent", "telegram sent()")
        same(await page.evaluate(tg.js["mark"], "Football Group"), True, "telegram mark()")
        same(await page.evaluate(tg.js["watch"]), True, "telegram watch()")
        await context.close()
    return found


async def check_all(edge: str, at: dict[str, str], names=(), part=0, parts=1) -> int:
    kinds = ("", "=empty")
    pages = [("Abdoh", at["abdoh"], f"demo{kind}&page={p}") for kind in kinds for p in PAGES]
    pages += [("Abdoh's phone app", at["abdoh_phone"], f"demo{kind}&{view}")
              for kind in kinds for view in PHONE_VIEWS]  # fmt: skip
    pages += [("Codoh", at["codoh"], f"demo&{view}") for view in CODOH_VIEWS]
    pages += [("Codoh", at["codoh"], "demo=empty")]
    pages += [("Codoh's phone app", at["codoh_phone"], f"demo&{v}") for v in CODOH_PHONE_VIEWS]
    gate = asyncio.Semaphore(AT_ONCE)
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=edge)
        steps = [
            check_box,
            check_tall_box,
            check_model_menu,
            check_spending,
            check_computers,
            check_whole_file,
            check_picture,
            check_refresh,
            check_preview_tabs,
            check_watch_dialog,
            check_slash_menu,
            check_context,
            check_skills,
            check_box_menu,
            check_edit_from_here,
            check_fork,
            check_run_buttons,
            check_terminal_card,
            check_commands_in_text,
            check_memory_days,
            check_palette,
            check_recall,
            check_reply,
            check_file_part,
            check_box_stays,
            check_drafts,
            check_dictation_left,
            check_dictation_sent,
            check_phone_new_chat,
            check_phone_commit,
            check_phone_picture,
            check_answer_picture,
            check_changed_picture,
            check_header_words,
            check_changes_steady,
            check_phone_save,
            check_phone_storage,
            check_phone_quick_back,
            check_phone_back_button,
            check_quick_switch,
            check_live_list,
            check_commit_place,
            check_queue_edit,
            check_limit,
            check_step_output,
            check_cloud_stop,
            check_git_chip,
            check_update_bar,
            check_small_window,
            check_dialog_cursor,
            check_looks,
            check_home_cards,
            check_voice_setting,
            check_answer_sign,
            check_phone_call_news,
            check_menu_status,
            check_kept,
            *ARRANGING,
            *EASIER,
            *LIGHTER,
            *YOURS,
            *HOME_PAGES,
            *MY_PAGES,
            *QUOTES,
            *KEEPS_STILL,
        ]
        # none needs another's result, so they go side by side, AT_ONCE pages at a time
        wanted = [(step.__name__, partial(step, browser, gate, at)) for step in steps]
        wanted += [
            (step.__name__, partial(step, browser, gate))
            for step in (check_mods, check_chat_sites, check_phone_copy, check_keeps_up)
        ]
        wanted += [
            ("pages", partial(check, browser, gate, f"{app} ?{q}", f"{page}?{q}"))
            for app, page, q in pages
        ]
        if names:
            wanted = [(name, run) for name, run in wanted if name in names]
        mine = [run() for _, run in wanted[part::parts]]
        found = [line for lines in await asyncio.gather(*mine) for line in lines]
        await browser.close()
    print("\n".join([*found, f"{len(found) or 'None'} found on {len(pages)} pages."]))
    return 1 if found else 0


def main() -> int:
    edge = find_edge()
    if edge is None:
        print("Microsoft Edge (or Chrome) wasn't found.")
        return 1
    args = sys.argv[1:]
    if args and args[0].startswith("--part="):
        part, parts = map(int, args.pop(0).removeprefix("--part=").split("/"))
        with serve_pages() as at:
            return asyncio.run(check_all(edge, at, args, part, parts))
    runs = [
        subprocess.Popen([sys.executable, __file__, f"--part={n}/{PARTS}", *args])
        for n in range(PARTS)
    ]
    return max(run.wait() for run in runs)


if __name__ == "__main__":
    sys.exit(main())
