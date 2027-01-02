"""Part of check_pages.py: what ABDOH_EPIC_28.md changed in Codoh works in real pages."""

import asyncio

from check_arranging import fresh
from measure_chats import GIVE, OPEN, made_up

# How big the first working logo is, about 60 times a second for `ms` milliseconds
SIZES = """async (ms) => {
  const sizes = [], end = performance.now() + ms;
  let was = performance.now();
  window.steps = [];  // how much it changes in a sixtieth of a second: a busy computer skips some
  while (performance.now() < end) {
    const logo = document.querySelector(".cx-chat-logo.running > *");
    const m = logo ? new DOMMatrix(getComputedStyle(logo).transform) : null;
    sizes.push(m ? Math.hypot(m.a, m.b) : 0);
    const now = performance.now(), frames = Math.max(1, (now - was) / 16.7);
    if (sizes.length > 1) window.steps.push(Math.abs(sizes.at(-1) - sizes.at(-2)) / frames);
    was = now;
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
        steps = await page.evaluate("window.steps")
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


async def check_long_chat(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """A long chat opens at its end with only that drawn; scrolling up brings the rest in order
    and without a jump; a found message, Ctrl+F and where you were reach what isn't drawn."""
    found: list[str] = []
    async with gate:
        context, page = await fresh(browser, f"{at['codoh']}?demo&chat=demo-2", found, "Codoh")
        items = made_up(60, 20, 4, 2)
        await page.evaluate(GIVE, items)
        await page.evaluate(OPEN, "demo-3")
        rounds = """[...document.querySelectorAll("#cx-thread > .cx-msg.user")]
          .map((n) => Number(/Round (\\d+)/.exec(n.textContent)[1]))"""
        end = """(() => { const s = document.querySelector("#cx-scroll");
          return s.scrollHeight - s.scrollTop - s.clientHeight; })()"""
        seen = await page.evaluate(rounds)
        if seen[-1] != 59 or len(seen) > 20 or await page.evaluate(end) > 2:
            found.append(f"Codoh: a long chat opens with rounds {seen}")
        # up to the start, a bit at a time: what's read moves by what's scrolled, no more
        jumped = await page.evaluate("""async () => {
          const s = document.querySelector("#cx-scroll"), thread = document.querySelector("#cx-thread");
          const frame = () => new Promise((r) => requestAnimationFrame(() => setTimeout(r)));
          let worst = 0;
          for (let n = 0; n < 900 && s.scrollTop > 0; n += 1) {
            const mark = [...thread.children].find((c) => c.getBoundingClientRect().bottom > 100);
            const before = mark.getBoundingClientRect().top, by = Math.min(400, s.scrollTop);
            s.scrollTop -= by;
            await frame();
            worst = Math.max(worst, Math.abs(mark.getBoundingClientRect().top - before - by));
          }
          return worst;
        }""")  # fmt: skip  # noqa: E501
        if jumped > 2:
            found.append(f"Codoh: scrolling up through a long chat jumps by {jumped:.0f} px")
        if (seen := await page.evaluate(rounds)) != list(range(60)):
            found.append(f"Codoh: scrolling up shows the rounds {seen}")
        # where you were, after another chat
        away = """[...document.querySelectorAll("#cx-thread > .cx-msg.user")]
          .find((n) => n.textContent.includes("Round 7:")).getBoundingClientRect().top"""
        await page.evaluate(f"document.querySelector('#cx-scroll').scrollTop += {away} - 200")
        await page.wait_for_timeout(80)
        was = await page.evaluate(away)
        await page.evaluate(OPEN, "demo-2")
        await page.evaluate(OPEN, "demo-3")
        if abs(await page.evaluate(away) - was) > 2:
            found.append("Codoh: a long chat doesn't open where you were")
        # going back asks only for what's new; when some are gone (a rewind), for all again
        now = "[...document.querySelectorAll('#cx-thread > .cx-msg.user')].pop().textContent"
        await page.evaluate("""() => { const real = App.api.codoh_chat; window.asked = [];
          App.api.codoh_chat = async (id, since, ...more) => { window.asked.push(since);
            const got = await real(id, 0, ...more), all = got.items;
            if (window.gone) all.splice(-window.gone);
            const items = since ? [] : all;
            return id === 'demo-3' ? { ...got, items, count: all.length } : got; }; }""")
        for gone, asked, last in ((0, 1, "Round 59"), (26, 2, "Round 58")):
            await page.evaluate(OPEN, "demo-2")
            await page.evaluate(f"window.gone = {gone}, window.asked = []")
            await page.evaluate("Codoh.show('demo-3')")
            await page.evaluate(f"document.querySelector('#cx-scroll').scrollTop = 1e9, {gone}")
            if last not in await page.evaluate(now) or (await page.evaluate("asked"))[0] == 0:
                found.append(f"Codoh: back at a chat with {gone} gone, its last message is wrong")
            if (await page.evaluate("asked")).count(0) != asked - 1:
                found.append(f"Codoh: back at a chat asks for {await page.evaluate('asked')}")
        await page.evaluate("window.gone = 0")
        # a message found in the list, and Ctrl+F
        first = next(i["id"] for i in items if "Round 3:" in i.get("text", ""))
        await page.evaluate(OPEN, "demo-2")
        await page.evaluate(f"Codoh.goToMessage('demo-3', '{first}', 'Round 3')")
        await page.wait_for_timeout(700)
        there = await page.evaluate(away.replace("Round 7:", "Round 3:"))
        if not 60 < there < 860:
            found.append(f"Codoh: a found message is at {there:.0f}")
        if len(await page.evaluate(rounds)) != 60:
            found.append("Codoh: Ctrl+F doesn't reach the whole chat")
        await context.close()
    return found


async def check_long_chat_phone(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """The same on the phone; and the second time, when it shows the end it kept before the rest
    comes, everything is still in order."""
    found: list[str] = []
    async with gate:
        size = (390, 844)
        context, page = await fresh(browser, f"{at['codoh_phone']}?demo", found, "Codoh", size)
        items = [{**i, "rev": 1} for i in made_up(60, 20, 4, 2)]
        await page.evaluate("""(items) => { const real = CodohDemo.api;
          CodohDemo.api = async (method, path, body) => { const got = await real(method, path, body);
            return path.startsWith("/api/codoh/chat?") ? { ...got, rev: 9, running: false, queue_items: [],
              items: path.includes("since=0") ? items : [] } : got; }; }""", items)  # fmt: skip  # noqa: E501
        rounds = """[...document.querySelectorAll("#pc-thread > .pc-msg.user")]
          .map((n) => Number(/Round (\\d+)/.exec(n.textContent)[1]))"""
        for time in ("first", "second"):
            await page.locator(".pc-chat").first.click()
            await page.wait_for_function(f"{rounds}.length > 0")
            await page.wait_for_timeout(900)
            seen = await page.evaluate(rounds)
            if seen[-1] != 59 or len(seen) > 25 or seen != sorted(seen):
                found.append(f"Codoh's phone app: the {time} time a long chat shows {seen}")
            await page.evaluate("""async () => { const t = document.querySelector("#pc-thread");
              for (let n = 0; n < 900 && t.scrollTop > 0; n += 1) { t.scrollTop -= 500;
                await new Promise((r) => requestAnimationFrame(() => setTimeout(r))); } }""")
            if (seen := await page.evaluate(rounds)) != list(range(60)):
                found.append(f"Codoh's phone app: the {time} time, scrolled up, it shows {seen}")
            await page.locator(".pc-chatview .pc-head [aria-label=Back]").click()
            await page.wait_for_timeout(400)
        await context.close()
    return found


TOOLS = (
    "[...document.querySelectorAll('#cx-thread .cx-msg-tools button')].map((b) => b.dataset.tool)"
)


async def check_message_buttons(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """The buttons come with the mouse or the keyboard, for that message only, and move nothing;
    what's hidden leaves no gap; Customize has all of them."""
    found: list[str] = []
    async with gate:
        context, page = await fresh(browser, f"{at['codoh']}?demo&chat=demo-1", found, "Codoh")
        places = """[...document.querySelectorAll('#cx-thread > *')]
          .map((n) => Math.round(n.getBoundingClientRect().top)).join()"""
        mine, answer = page.locator(".cx-msg.user").last, page.locator(".cx-msg.ai").last
        await answer.locator(".cx-ai-body").hover()
        await page.wait_for_timeout(200)
        before = await page.evaluate(places)
        usual = {"mine": ["edit", "fork", "prompt", "copy"]}
        usual["answer"] = await page.evaluate("CodohLayout.ANSWER.map(([n]) => n)")
        if (now := await page.evaluate(TOOLS)) != usual["answer"]:
            found.append(f"Codoh: the mouse on an answer shows {now}")
        await mine.locator(".cx-bubble").hover()
        if (now := await page.evaluate(TOOLS)) != usual["mine"]:
            found.append(f"Codoh: the mouse on your message shows {now}")
        if await page.evaluate(places) != before:
            found.append("Codoh: the buttons on a message move the page")
        await page.locator(".cx-head").hover()
        if now := await page.evaluate(TOOLS):
            found.append(f"Codoh: the mouse is away and there's still {now}")
        # an answer's beginning in the message
        await answer.locator(".cx-ai-body").hover()
        await page.locator("[data-tool=reply]").click()
        if not (typed := await page.evaluate("Codoh.typed()")).startswith("> The fix is right"):
            found.append(f"Codoh: Reply on an answer puts {typed!r} in the message")
        # your reaction: at the answer's edge, and taken back by a click
        for emoji in ("👍", ""):
            await answer.locator(".cx-ai-body").hover()
            if emoji:
                await page.locator("[data-tool=react]").click()
                await page.locator(".cx-react-menu button", has_text=emoji).click()
            else:
                await answer.locator(".cx-my-react").click()
            await page.wait_for_timeout(1200)  # the engine's word came too
            now = "".join(await page.locator(".cx-my-react").all_inner_texts())
            if now != emoji:
                found.append(f"Codoh: the reaction on an answer is {now!r}, not {emoji!r}")
        # hidden, in your order, and none at all
        await page.evaluate(
            "Arrange.set('mine', { order: ['copy', 'edit', 'fork', 'prompt'], hidden: ['fork'] })"
        )
        await mine.locator(".cx-bubble").hover()
        if (now := await page.evaluate(TOOLS)) != ["copy", "edit", "prompt"]:
            found.append(f"Codoh: with Fork hidden there's {now}")
        await page.locator(".cx-head").hover()
        # with the keyboard: Tab gets to the message, then to its buttons
        await mine.focus()
        for _ in range(2):  # the file it's about, then its first button
            await page.keyboard.press("Tab")
        now = await page.evaluate("document.activeElement.dataset.tool || ''")
        if now != "copy":
            found.append(f"Codoh: Tab from your message gets to {now!r}")
        await page.evaluate("document.activeElement.blur()")
        await page.evaluate("CodohLayout.open()")
        frames = """(place) => [...document.querySelectorAll(`.ip-frame[data-place="${place}"]`)]
          .filter((f) => !f.classList.contains("gone")).map((f) => f.dataset.name)"""
        await page.wait_for_function(f"({frames})('mine').length")
        await page.wait_for_timeout(400)
        for place, names in usual.items():
            if sorted(now := await page.evaluate(frames, place)) != sorted(names):
                found.append(f"Codoh: Customize shows {now} for {place}")
        await page.evaluate("CodohLayout.open()")
        await page.evaluate("Arrange.set('mine', { hidden: ['edit', 'fork', 'prompt', 'copy'] })")
        await mine.locator(".cx-bubble").hover()
        if now := await page.evaluate(TOOLS):
            found.append(f"Codoh: with all hidden there's still {now}")
        await context.close()
    return found


async def check_message_menu(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """On the phone: a long press on a message has the same choice, words selected in an answer
    lead to it too, and a fork from there opens."""
    found: list[str] = []
    async with gate:
        url = f"{at['codoh_phone']}?demo&chat=c1"
        context, page = await fresh(browser, url, found, "Codoh's phone app", (390, 844))
        held = """(sel) => { const all = document.querySelectorAll(sel);
          all[all.length - 1].dispatchEvent(new MouseEvent("contextmenu",
            { bubbles: true, cancelable: true })); }"""
        rows = "[...document.querySelectorAll('.pc-sheet-back.on .pc-choice b')].map((b) => b.textContent)"  # noqa: E501
        await page.wait_for_selector(".pc-msg.ai .pc-avatar")
        await page.evaluate(held, ".pc-msg.user .pc-bubble")
        await page.wait_for_timeout(300)
        usual = ["Fork from here", "Save as a prompt", "Copy", "Customize these"]
        if (now := await page.evaluate(rows)) != usual:
            found.append(f"Codoh's phone app: a long press on your message has {now}")
        await page.locator(".pc-choice", has_text="Customize these").click()
        await page.locator('.arr-row[data-name="fork"] [data-arr="eye"]').first.click()
        await page.locator('[data-arr="done"]').click()
        await page.wait_for_timeout(1000)
        await page.evaluate(held, ".pc-msg.user .pc-bubble")
        await page.wait_for_timeout(300)
        if (now := await page.evaluate(rows)) != [r for r in usual if not r.startswith("Fork")]:
            found.append(f"Codoh's phone app: with Fork hidden a long press has {now}")
        await page.evaluate("document.querySelector('.pc-sheet-back.on').shut()")
        await page.wait_for_timeout(1000)
        await page.evaluate("""() => { const p = document.querySelector("#pc-thread .pc-ai");
          getSelection().selectAllChildren(p); }""")
        await page.locator("#pc-reply-sel [data-more]").click()
        await page.locator(".pc-sheet-back.on .pc-choice", has_text="React").click()
        await page.locator(".pc-reacts button", has_text="🎉").click()
        await page.locator(".pc-my-react", has_text="🎉").wait_for()
        await page.wait_for_timeout(600)
        await page.evaluate(held, "#pc-thread .pc-msg.ai:has(.pc-my-react) .pc-avatar")
        await page.locator(".pc-sheet-back.on .pc-choice", has_text="Fork from here").click()
        await page.wait_for_timeout(500)
        title = await page.locator("#pc-chat-title b").inner_text()
        if not title.startswith("Fork of"):
            found.append(f"Codoh's phone app: Fork from here opened {title!r}")
        await context.close()
    return found


WORDS = """([sel, words]) => {
  const n = [...document.querySelectorAll(sel)].find((x) => x.textContent.includes(words));
  const walk = document.createTreeWalker(n, 4);
  let t = walk.nextNode();
  while (t && !t.data.includes(words)) t = walk.nextNode();
  const r = document.createRange(), at = t.data.indexOf(words);
  r.setStart(t, at); r.setEnd(t, at + words.length);
  getSelection().removeAllRanges(); getSelection().addRange(r);
  document.dispatchEvent(new MouseEvent("mouseup"));
}"""


async def check_boxes(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Reply here: two boxes in one answer, each below its part; what you write in one stays while
    the other's answer comes; folded, deleted and taken back; there again when the chat is."""
    found: list[str] = []
    async with gate:
        context, page = await fresh(browser, f"{at['codoh']}?demo&chat=demo-1", found, "Codoh")
        select = "#cx-thread .cx-md li", "when a temperature is missing"
        await page.wait_for_selector("#cx-thread .cx-md li")
        await page.evaluate(WORDS, list(select))
        await page.locator("#cx-reply-sel [data-here]").click()
        await page.wait_for_function("document.activeElement.closest('.cb')")
        await page.keyboard.type("Why not a zero?")
        await page.keyboard.press("Enter")
        await page.evaluate(WORDS, ["#cx-thread .cx-md > p", "the readings are explained"])
        await page.locator("#cx-reply-sel [data-here]").click()
        await page.keyboard.type("Is it free")
        await page.locator(".cb .cb-do button", has_text="Do this").first.wait_for()
        await page.keyboard.type(" to use?")
        field = "document.activeElement.closest('.cb') ? document.activeElement.value : null"
        if (now := await page.evaluate(field)) != "Is it free to use?":
            found.append(f"Codoh: while another box was answered, yours became {now!r}")
        homes = "[...document.querySelectorAll('.cb')].map((n) => n.parentNode.tagName)"
        if (now := await page.evaluate(homes)) != ["LI", "DIV"]:
            found.append(f"Codoh: the two boxes are in {now}")
        await page.keyboard.press("Escape")  # nothing was sent in it: it goes
        if (now := await page.locator(".cb").count()) != 1:
            found.append(f"Codoh: after Esc in an empty box there are {now}")
        box = page.locator(".cb")
        await box.locator("textarea").press("Escape")
        head = await box.locator(".cb-head").inner_text()
        if await box.locator(".cb-write").is_visible() or "1 reply" not in head:
            found.append(f"Codoh: a folded box says {head!r}")
        await page.locator(".cx-chat[data-chat='demo-3']").click()
        await page.wait_for_function("!document.querySelector('.cb')")
        await page.locator(".cx-chat[data-chat='demo-1']").click()
        await box.locator(".cb-head").click()
        await box.locator(".cb-do button", has_text="Delete").click()
        await box.wait_for(state="detached")
        await page.locator("button", has_text="Undo").click()
        await box.wait_for()
        if await box.locator(".cb-me").inner_text() != "Why not a zero?":
            found.append("Codoh: a box that was deleted and taken back lost its words")
        await page.evaluate("Arrange.set('answer', { hidden: ['here'] })")
        await page.evaluate(WORDS, list(select))
        await page.locator("#cx-reply-sel").wait_for()
        if await page.locator("#cx-reply-sel [data-here]").is_visible():
            found.append("Codoh: Reply here is hidden, but still there at selected words")
        await context.close()
    return found


async def check_boxes_phone(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """The same on the phone: the box you write in stays in view while its answer comes."""
    found: list[str] = []
    async with gate:
        url = f"{at['codoh_phone']}?demo&chat=c1"
        context, page = await fresh(browser, url, found, "Codoh's phone app", (390, 844))
        await page.wait_for_selector("#pc-thread .pc-ai")
        await page.evaluate(
            "getSelection().selectAllChildren(document.querySelector('#pc-thread .pc-ai'))"
        )
        await page.locator("#pc-reply-sel [data-here]").click()
        await page.wait_for_function("document.activeElement.closest('.cb')")
        await page.keyboard.type("Why one attribute?")
        await page.keyboard.press("Enter")
        await page.locator(".cb .cb-do button", has_text="Do this").wait_for()
        await page.wait_for_timeout(300)
        seen = """() => { const r = document.querySelector(".cb").getBoundingClientRect(),
          t = document.querySelector("#pc-thread").getBoundingClientRect();
          return r.top >= t.top && r.bottom <= t.bottom; }"""
        if not await page.evaluate(seen):
            found.append("Codoh's phone app: the box you write in isn't in view")
        await context.close()
    return found


async def check_side_chat(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Clear in the side chat: what you're writing stays, and the next words begin a new one. On
    the phone: a message that wasn't sent leaves nothing behind, and the sheet goes with its
    chat."""
    found: list[str] = []
    async with gate:
        url = f"{at['codoh']}?demo&chat=demo-1"
        context, page = await fresh(browser, url, found, "Codoh", (1500, 1000))
        await page.evaluate("Codoh.parts.openInspector('side')")
        box, talk = page.locator("#cx-side-input"), page.locator(".cx-side-msg")
        await box.fill("Which port?")
        await box.press("Enter")
        await page.locator(".cx-side-actions button", has_text="Do this").wait_for()
        await box.fill("And the second")
        await page.click(".cx-side-clear")
        await page.locator(".cx-side-intro").wait_for()
        if (left := await box.input_value()) != "And the second":
            found.append(f"Codoh: Clear in the side chat leaves {left!r} of what you were writing")
        await box.press("Enter")
        await page.locator(".cx-side-actions button", has_text="Do this").wait_for()
        if (n := await talk.count()) != 2:
            found.append(f"Codoh: after Clear the side chat shows {n} messages, not 2")
        await context.close()

        url = f"{at['codoh_phone']}?demo&chat=c1"
        context, page = await fresh(browser, url, found, "Codoh's phone app", (390, 844))
        await page.wait_for_selector("#pc-thread .pc-ai")
        await page.evaluate("""() => { const api = CodohDemo.api; window.failing = true;
          CodohDemo.api = (m, path, body) => path === "/api/codoh/box" && window.failing
            ? Promise.resolve({ ok: false, error: "Not now." })
            : api.call(CodohDemo, m, path, body); }""")
        await page.fill("#pc-input", "/side")
        await page.press("#pc-input", "Enter")
        box, talk = page.locator(".pc-side-input"), page.locator(".pc-side-msg")
        await box.fill("Which port?")
        await box.press("Enter")
        await page.locator(".pc-side-empty").wait_for()
        if await box.input_value() != "Which port?" or await talk.count():
            found.append("Codoh's phone app: a side message that wasn't sent isn't there again")
        await page.evaluate("window.failing = false")
        await box.press("Enter")
        await page.locator(".pc-side-actions button", has_text="Do this").wait_for()
        await page.locator(".pc-side-picks button", has_text="Clear").click()
        await page.locator(".pc-side-empty").wait_for()
        await box.fill("And now?")
        await box.press("Enter")
        await page.locator(".pc-side-actions button", has_text="Do this").wait_for()
        if (n := await talk.count()) != 2:
            found.append(f"Codoh's phone app: after Clear the side chat shows {n} messages, not 2")
        await page.evaluate("PhoneCodoh.open('c3')")
        await page.wait_for_timeout(500)
        if await page.locator(".pc-side-sheet").count():
            found.append("Codoh's phone app: the side chat stays open over another chat")
        await context.close()
    return found


async def check_step_effort(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Before steps run, each one's effort can be picked: only what its model has, and none of it
    in the others."""
    found: list[str] = []
    async with gate:
        url = f"{at['codoh']}?demo&chat=demo-4&steps=planned"
        context, page = await fresh(browser, url, found, "Codoh", (1500, 1000))
        pills = page.locator(".cx-run-step .cx-run-effort")
        await pills.first.wait_for()
        if (n := await pills.count()) != 3:
            found.append(f"Codoh: {n} of 3 steps have an effort to pick")
        await pills.nth(2).click()
        menu = page.locator(".cx-menu-item")
        if await menu.filter(has_text="Extra high").count():
            found.append("Codoh: a step offers an effort its model doesn't have")
        await menu.filter(has_text="Low").first.click()
        await pills.nth(2).filter(has_text="Low").wait_for()
        if "Low" in await pills.nth(0).inner_text():
            found.append("Codoh: a step's effort is another step's too")
        for width in (1500, 820, 620):
            await page.set_viewport_size({"width": width, "height": 1000})
            await page.wait_for_timeout(150)
            if await page.evaluate("""() => { const r = document.querySelector(".cx-run");
              return [...r.querySelectorAll(".cx-run-line > *")].some((n) =>
                n.getBoundingClientRect().right > r.getBoundingClientRect().right); }"""):
                found.append(f"Codoh: the steps card is too narrow for its pills at {width} px")
        await context.close()
    return found


async def check_no_project(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Chats without a project: their line is on top of the projects, a chat begins there from the
    start page, Ctrl+K and the phone, and its page speaks of anything, not of code."""
    found: list[str] = []
    async with gate:
        context, page = await fresh(browser, f"{at['codoh']}?demo=empty", found, "Codoh")
        await page.locator("#cx-hero-general").click()
        await page.locator("#cx-start h2", has_text="A chat without a project").wait_for()
        if "code" in (said := await page.locator("#cx-start").inner_text()):
            found.append(f"Codoh: a chat without a project speaks of code: {said}")
        await context.close()

        context, page = await fresh(browser, f"{at['codoh']}?demo&chat=demo-1", found, "Codoh")
        names = page.locator(".cx-project-name")
        if (first := await names.first.inner_text()) != "No project":
            found.append(f"Codoh: {first} is above the chats without a project")
        head = page.locator(".cx-project-head", has_text="No project")
        await head.hover()
        await head.locator(".cx-project-more").click()
        menu = await page.locator(".cx-menu-item").all_inner_texts()
        if any("Remove project" in line or "Explorer" in line for line in menu):
            found.append(f"Codoh: the menu of “No project” offers what can't be: {menu}")
        await page.keyboard.press("Escape")
        await page.keyboard.press("Control+k")
        await page.locator(".cx-palette-box").fill("without a project")
        await page.locator(".cx-palette-row", has_text="New chat without a project").first.click()
        await page.locator("#cx-start h2", has_text="A chat without a project").wait_for()
        await context.close()

        context, page = await fresh(
            browser, f"{at['codoh_phone']}?demo", found, "Phone", (390, 844)
        )
        await page.locator(".pc-new-in", has_text="New chat without a project").click()
        await page.locator(".pc-chip", has_text="No project").wait_for()
        await context.close()
    return found


async def check_parts(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """What only shows or doesn't (the time in the list, the end of a reply): each thing Customize
    has is there, gone once hidden, and shown again, faded, while you customize."""
    found: list[str] = []
    seen = """() => Object.fromEntries(['done', 'said', 'chats', 'scm', 'top'].flatMap((place) =>
      CodohLayout[place.toUpperCase()].map(([name]) =>
        [`${place}.${name}`, Boolean(Codoh.arranging.part(place, name))])))"""
    async with gate:
        context, page = await fresh(
            browser, f"{at['codoh']}?demo&chat=demo-1", found, "Codoh", (1500, 1000)
        )
        await page.evaluate("Codoh.parts.openInspector('changes')")
        await page.locator(".cx-commit-ai").wait_for()
        there = [k for k, on in (await page.evaluate(seen)).items() if on]
        if len(there) < 12:
            found.append(f"Codoh: only {there} can be hidden here")
        await page.evaluate("""() => { for (const place of ['done', 'said', 'chats', 'scm', 'top'])
          Arrange.set(place, { hidden: CodohLayout[place.toUpperCase()].map((x) => x[0]) }); }""")
        if left := [k for k, on in (await page.evaluate(seen)).items() if on]:
            found.append(f"Codoh: hidden, but still there: {left}")
        if not await page.locator(".cx-chat", has_text="Needs you").first.is_visible():
            found.append("Codoh: “Needs you” went with what was hidden in the list")
        await page.evaluate("CodohLayout.open()")
        away = "[...document.querySelectorAll('.ip-frame.away')].map((f) => f.dataset.place)"
        await page.wait_for_function(f"({away}).includes('done')")
        if not {"done", "said", "chats", "scm"} <= set(await page.evaluate(away)):
            found.append("Codoh: Customize doesn't show what's hidden")
        await page.evaluate("CodohLayout.open()")
        await context.close()
    return found


async def check_abdohs_messages(browser, gate, at: dict[str, str]) -> list[str]:
    """Abdoh's message buttons in your order, without what you hid, in the window and the phone."""
    found: list[str] = []
    bar = "[...document.querySelectorAll('.msg-bar button')].map((b) => b.dataset.tool)"
    async with gate:
        context, page = await fresh(browser, f"{at['abdoh']}?demo", found, "Abdoh")
        await page.evaluate("""() => { addHistory('Abdoh: It is ten.');
          addHistory('You: open Slack.'); }""")
        await page.evaluate("Studio.open()")
        there = """(place) => [...document.querySelectorAll(`.ip-frame[data-place="${place}"]`)]
          .map((f) => f.dataset.name)"""
        await page.wait_for_function(f"({there})('msg.you').length")
        for place in ("msg.you", "msg.abdoh"):
            known = await page.evaluate(f"ON_MESSAGES['{place}'].map((x) => x[0])")
            if (now := await page.evaluate(there, place)) != known:
                found.append(f"Abdoh: Customize shows {now} for {place}")
        await page.evaluate("Studio.open()")
        if await page.locator(".msg-bar").count():
            found.append("Abdoh: after Customize the example's buttons are still there")
        await page.evaluate(
            "Arrange.set('msg.you', { order: ['edit', 'copy'], hidden: ['again'] })"
        )
        await page.evaluate("Arrange.set('home.box', { hidden: ['attach', 'hint'] })")
        if await page.locator("#attach, #composer-hint").evaluate_all(
            "(all) => all.some((n) => n.offsetWidth)"
        ):
            found.append("Abdoh: the files button or the line below the box is hidden, but there")
        mine = page.locator(".msg.you").last
        await mine.hover()
        if (now := await page.evaluate(bar)) != ["edit", "command", "copy"]:
            found.append(f"Abdoh: with Ask again hidden there's {now}")
        await context.close()
        url = f"{at['abdoh_phone']}?demo"
        context, page = await fresh(browser, url, found, "Abdoh's phone app", (390, 844))
        await page.evaluate("openMessage(document.querySelector('.msg.you:not(.media)'))")
        await page.locator("#message .message-customize").click()
        await page.locator('.arr-row[data-name="edit"] [data-arr="eye"]').click()
        await page.locator('#message [data-arr="done"]').click()
        await page.evaluate("openMessage(document.querySelector('.msg.you:not(.media)'))")
        names = "[...document.querySelectorAll('#message-choices [data-tool]')].map((b) => b.dataset.tool)"  # noqa: E501
        if (now := await page.evaluate(names)) != ["copy", "again"]:
            found.append(f"Abdoh's phone app: with Edit hidden a long press has {now}")
        await context.close()
    return found


# Buttons that always show, and why: anything else on a message, in the header, the message box or
# the list has a place in Customize. A new one belongs in one of them.
ALWAYS = {
    ".cx-app-menu, #cx-chat-more, .cx-project-more, .cx-chat-more, #cx-box-more": "the menus",
    ".cx-side-toggle, .cx-side-hide": "how the list is shown",
    ".cx-hidden-card button": "a card of its own: Customize shows it always, sometimes or never",
    ".cx-chat, .cx-project-fold, .cx-new, .cx-title": "the chats themselves",
    "#cx-send, #cx-mic-cancel": "sending and stopping",
    "#cx-tune-pill": "only there when it's narrow",
    ".cx-steps-head, .cx-tool-head, .cx-file-link, .cx-fchip, .cx-msg-att,"
    " .cx-md button, .cx-ask button, .cx-error button, .cx-limit button": "what was said and done",
}
HOMES_ALWAYS = {
    ".mode-chip-name, .mode-chip-end, #banner button, #wake-call button, .btn.small": "what's on",
    "#home-customize, #talk, #send, #suggestions .chip": "talking, and the way back",
}
STRAY = """([roots, known]) => [...new Set([...document.querySelectorAll(roots)]
  .flatMap((r) => [...r.querySelectorAll("button, [role=button]")])
  .filter((b) => !b.closest(known))
  .map((b) => `${b.id || b.className}: ${b.title || b.innerText}`))]"""


async def check_every_button(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Every button on a message, in the header, the message box and the list can be hidden, or is
    on the short list of what always shows."""
    found: list[str] = []
    async with gate:
        for chat in ("demo-1", "demo-2", "demo-3"):
            context, page = await fresh(browser, f"{at['codoh']}?demo&chat={chat}", found, "Codoh")
            for who in ("user", "ai"):
                if await page.locator(f".cx-msg.{who}").count():
                    await page.locator(f".cx-msg.{who}").last.hover()
            stray = """([roots, always]) => {
              const pills = CodohLayout.BOX.map(([name]) => Codoh.arranging.pill(name));
              for (const pill of pills) if (pill) pill.dataset.known = "";
              const parts = Object.values(Codoh.arranging.parts).flatMap((p) => Object.values(p));
              const known = [always, "[data-known], .cx-head [data-part], [data-tool]", ...parts];
              return (STRAY)([roots, known.join(", ")]); }""".replace("STRAY", STRAY)
            roots = ".cx-head, .cx-composer, .cx-side, #cx-thread"
            for one in await page.evaluate(stray, [roots, ", ".join(ALWAYS)]):
                found.append(f"Codoh: can't be hidden, and isn't in ALWAYS: {one}")
            await context.close()
        context, page = await fresh(browser, f"{at['abdoh']}?demo", found, "Abdoh")
        await page.locator(".msg.you").last.hover()
        known = ", ".join(
            [*HOMES_ALWAYS, ".topbar [data-part]", "[data-tool]", "[data-card]", "#attach"]
        )
        for one in await page.evaluate(STRAY, ["#page-home", known]):
            found.append(f"Abdoh: can't be hidden, and isn't in HOMES_ALWAYS: {one}")
        await context.close()
    return found


# Explanations that can be seen and are longer than a line or so: they belong behind "Details"
LONG = """(most) => [...(document.querySelector(".modal") || document).querySelectorAll("small, p")]
  .filter((n) => n.getClientRects().length && !n.closest(".msg, .browser-routine-meta, .role-text")
    && !n.querySelector("small, p"))
  .map((n) => n.innerText.replace(/\\s+/g, " ").trim()).filter((t) => t.length > most)"""


async def check_side_talk(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """What Abdoh heard and left alone, as you said it to someone else: faint, and one click
    answers it after all; or not shown."""
    found: list[str] = []
    async with gate:
        context, page = await fresh(browser, f"{at['abdoh']}?demo", found, "Abdoh")
        heard = "(said) => { HANDLERS.history(`You: ${said}`); HANDLERS.not_for_me(said); }"
        await page.evaluate(heard, "Mum, I'm coming in a minute")
        row = page.locator(".msg.not-mine")
        if await row.count() != 1 or "Mum" not in await row.inner_text():
            found.append("Abdoh: what wasn't for it isn't shown faintly")
        await row.get_by_role("button", name="It was for you").click()
        await page.locator(".msg.abdoh", has_text="now I've got it").wait_for()
        if await row.count():
            found.append("Abdoh: “It was for you” leaves the faint message there")
        await page.evaluate("App.settings.show_not_for_me = false")
        await page.evaluate(heard, "And the hotel?")
        if await page.locator(".msg.you", has_text="And the hotel?").count():
            found.append("Abdoh: what wasn't for it is shown though that's off")
        await context.close()
    return found


async def check_short_texts(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """No page of Abdoh, and no tab of Codoh's settings, explains at length: the
    rest is behind Details, which opens with a click or a key, leaves the card around it alone,
    stays open, and is found by the search."""
    found: list[str] = []
    async with gate:
        context, page = await fresh(browser, f"{at['abdoh']}?demo", found, "Abdoh")
        for name in await page.evaluate(
            "[...document.querySelectorAll('.nav [data-page]')].map((b) => b.dataset.page)"
        ):
            await page.evaluate("(name) => showPage(name)", name)
            await page.wait_for_timeout(250)
            await page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
            for text in await page.evaluate(LONG, 115):
                found.append(f"Abdoh: a long explanation on {name}: {text}")
        await page.evaluate("showPage('permissions')")
        row = page.locator("#perm-content .row", has_text="Use your mouse and keyboard")
        more, button = row.locator(".brief-more"), row.locator(".brief-btn")
        if await more.is_visible() or await button.get_attribute("aria-expanded") != "false":
            found.append("Abdoh: the details of a permission are open from the start")
        await button.focus()
        await page.keyboard.press("Enter")
        await page.evaluate("App.pages.permissions.show()")
        if not await more.is_visible() or await button.get_attribute("aria-expanded") != "true":
            found.append("Abdoh: Details doesn't open with Enter, or closes when the page is drawn")
        await page.evaluate("showPage('settings')")
        card = page.locator("#settings-content details.collapsible", has=page.locator(
            "summary .brief-btn")).first  # fmt: skip
        was = await card.evaluate("(card) => card.open")
        await card.locator("summary .brief-btn").click()
        if await card.evaluate("(card) => card.open") != was:
            found.append("Abdoh: Details on a card of Settings opens or closes the card")
        lines = await page.evaluate(
            "Find.rows(document.querySelector('#settings-content')).map((r) => r.line)"
        )
        if any("Details" in line or "Less " in line for line in lines):
            found.append("Abdoh: the search in Settings shows the word Details")
        if not any("another app uses the microphone" in line for line in lines):
            found.append("Abdoh: the search in Settings doesn't find what's behind Details")
        await context.close()
        context, page = await fresh(browser, f"{at['codoh']}?demo&settings=ai", found, "Codoh")
        await page.locator(".brief-btn").first.wait_for()
        tabs = page.locator(".st-tab")
        for n in range(await tabs.count()):
            await tabs.nth(n).click()
            await page.wait_for_timeout(250)
            for text in await page.evaluate(LONG, 115):
                found.append(f"Codoh: a long explanation in Settings, tab {n + 1}: {text}")
        await tabs.first.click()
        button = page.locator(".brief-btn").first
        more = page.locator(".brief-more").first
        if await more.is_visible():
            found.append("Codoh: the details of a setting are open from the start")
        await button.focus()
        await page.keyboard.press("Enter")
        await tabs.nth(1).click()
        await tabs.first.click()
        if not await more.is_visible() or await button.get_attribute("aria-expanded") != "true":
            found.append("Codoh: Details doesn't open with Enter, or closes when it's drawn again")
        await context.close()
    return found


CHECKS = [
    check_short_texts,
    check_side_talk,
    check_side_chat,
    check_step_effort,
    check_no_project,
    check_every_button,
    check_abdohs_messages,
    check_parts,
    check_boxes,
    check_boxes_phone,
    check_message_menu,
    check_message_buttons,
    check_long_chat_phone,
    check_long_chat,
    check_stays,
    check_working_logo,
]
