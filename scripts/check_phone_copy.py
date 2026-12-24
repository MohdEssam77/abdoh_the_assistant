"""The phone apps open from the copy of the page kept on the phone (abdoh_core/web/kept_page.js).

Checked in a real browser with each app's real page and server, and made-up answers: the page
shows what it had while the computer is off, a newer page comes in by itself, but not while you
write, the chat that was open is open again, and coming back to the app asks at once.
Part of check_pages.py; alone: python scripts/check_phone_copy.py
"""

from __future__ import annotations

import asyncio
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from abdoh_core.phone.devices import Phones  # noqa: E402
from abdoh_core.phone.http_base import PhoneHTTPBase, PhoneHTTPServer, answer  # noqa: E402

CHAT = {"id": "c1", "title": "Fix the forecast", "folder": "C:/weather", "agent": "claude",
        "model": "opus", "updated": 1.0}  # fmt: skip
SAID = [{"id": "u1", "kind": "user", "text": "Fix the forecast", "rev": 1},
        {"id": "a1", "kind": "assistant", "text": "It's fixed.", "rev": 2}]  # fmt: skip


class Computer(PhoneHTTPBase):
    """The computer's side with made-up answers. `asked` counts the waits for what's new."""

    asked = 0
    over = threading.Event()

    def dispatch_api(self, method, route, query, body, phone):
        if route == "/api/state":
            lines = ["You: is the forecast fixed?", "Abdoh: Yes, the tests pass."]
            return answer({"boot": "b1", "seq": 0, "phone_id": phone["id"], "theme": "system",
                           "themes": [], "history": lines, "status": "Idle"})  # fmt: skip
        if route == "/api/events":
            self.asked += 1
            self.over.wait(20)
            return answer({"boot": "b1", "seq": 0, "events": []})
        if query.get("wait"):
            self.over.wait(20)
        if route == "/api/codoh":
            folder = {"path": CHAT["folder"], "name": "weather", "chats": 1}
            return answer({"ok": True, "pulse": "p", "folders": [folder], "chats": [CHAT]})
        if route == "/api/codoh/chat":
            items = [i for i in SAID if i["rev"] > int(query.get("since") or 0)]
            return answer({"ok": True, "chat": CHAT, "rev": 2, "mark": "m", "items": items})
        return answer({"ok": True})


APPS = {
    "Abdoh": {
        "web": "abdoh/phone/web", "key": "abdoh.key", "script": "phone.js",
        "shown": "#messages .msg", "box": "#text",
        "shared": ("board.js", "kept_page.js", "back.js", "arrange.js",
                   "wakeup.js"), "extra": ("abdoh/ui/web",),
    },
    "Codoh": {
        "web": "codoh/phone/web", "key": "codoh.phone.key", "script": "app.js", "shown": ".pc-chat",
        "shared": ("markdown.js", "mentions.js", "replies.js", "graph.js", "logos.js",
                   "themes.js", "spending.js", "kept_page.js", "back.js", "arrange.js"),
        "extra": (), "box": "#pc-input",
    },
}  # fmt: skip

# The browser here has no app to go to the background: the page is told it did.
AWAY = """(gone) => {
  Object.defineProperty(document, "hidden", { configurable: true, get: () => gone });
  document.dispatchEvent(new Event("visibilitychange"));
  if (gone) S.away -= 60000;
}"""
READY = """async () => Boolean(navigator.serviceWorker.controller)
  && (await caches.keys()).filter((k) => k.includes("phone")).length === 1"""


async def until(page, script: str, seconds: float = 8.0) -> bool:
    """Whether `script` comes true on the page in time (it may be loading again meanwhile)."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            if await asyncio.wait_for(page.evaluate(script), 2):
                return True
        except Exception:  # noqa: BLE001 - the page is on its way to the newer one
            pass
        await asyncio.sleep(0.05)
    return False


async def check_app(browser, name: str) -> list[str]:
    app, found = APPS[name], []
    folder = Path(tempfile.mkdtemp(prefix="abdoh-phone-copy-"))
    web = folder / "web"
    shutil.copytree(ROOT / "src" / app["web"], web)
    phones = Phones(folder / "phones.json")
    key = phones.pair(phones.new_code(), "Phone")
    extra = tuple(ROOT / "src" / part for part in app["extra"])
    computer = Computer(phones, web, extra_web_dirs=extra, shared_names=app["shared"])
    server = PhoneHTTPServer(computer, 0)
    server.start()
    at = f"http://127.0.0.1:{server.port}/"
    context = await browser.new_context(viewport={"width": 390, "height": 844})
    await context.add_init_script(f"localStorage.setItem('{app['key']}', '{key}')")
    page = await context.new_page()
    page.on("pageerror", lambda error: found.append(f"script error: {error}"))
    shown = f"document.querySelectorAll({app['shown']!r}).length > 0"

    def newer(number: int) -> None:
        with open(web / app["script"], "a", encoding="utf-8") as file:
            file.write(f"\nwindow.NEWER = {number};\n")

    try:
        await page.goto(at)
        if not await until(page, shown) or not await until(page, READY):
            return [f"{name}'s phone app: it kept no copy of its page"]
        await page.wait_for_timeout(500)  # what's shown is kept a moment later

        # the computer is off: the app opens with what it had, and says so
        port = server.port
        await asyncio.to_thread(server.stop)
        await page.goto(at)
        if not await until(page, shown, 3):
            found.append("it shows nothing while the computer is off")
        if not await until(page, "!document.querySelector('#offline').hidden"):
            found.append("it doesn't say that the computer can't be reached")
        server = PhoneHTTPServer(computer, port)
        await asyncio.to_thread(server.start)

        # a newer page comes in by itself, once
        newer(1)
        await page.goto(at)
        if not await until(page, "window.NEWER === 1"):
            found.append("a newer page doesn't come in by itself")

        # not while you write; when you come back later it does, with the chat that was open
        newer(2)
        await page.evaluate("sessionStorage.removeItem('page.turned')")
        await page.goto(at)
        await until(page, shown)
        if name == "Codoh":
            await page.evaluate("PhoneCodoh.open('c1')")
        await page.locator(app["box"]).press_sequentially("half a sentence")
        await page.wait_for_timeout(1500)
        if not await until(page, "window.NEWER === 1", 0.5):
            found.append("a newer page came in while you were writing")
        if name == "Abdoh":  # its box keeps nothing over a new page: it waits for the words to go
            await page.evaluate(AWAY, True)
            await page.evaluate(AWAY, False)
            await page.wait_for_timeout(2000)
            words = await page.evaluate("document.querySelector('#text').value")
            if words != "half a sentence":
                found.append(f"what was typed is lost: {words!r}")
            await page.evaluate("document.querySelector('#text').value = ''")
        await page.evaluate(AWAY, True)
        before = computer.asked
        await page.evaluate(AWAY, False)
        await page.wait_for_timeout(700)
        if computer.asked == before:
            found.append("back in the app, it goes on waiting instead of asking")
        if not await until(page, "window.NEWER === 2"):
            found.append("a newer page doesn't come in when you're back in the app")
        elif name == "Codoh" and not await until(
            page, "(document.querySelector('#pc-input') || {}).value === 'half a sentence'"
        ):
            found.append("the chat that was open, or what was typed in it, is gone")
    finally:
        computer.over.set()
        await context.close()
        await asyncio.to_thread(server.stop)
        shutil.rmtree(folder, ignore_errors=True)
    return [f"{name}'s phone app: {line}" for line in found]


async def check_phone_copy(browser, gate: asyncio.Semaphore) -> list[str]:
    async def one(name: str) -> list[str]:
        async with gate:
            return await check_app(browser, name)

    return [line for lines in await asyncio.gather(*map(one, APPS)) for line in lines]


async def alone() -> int:
    from playwright.async_api import async_playwright
    from take_screenshots import find_edge

    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=find_edge())
        found = await check_phone_copy(browser, asyncio.Semaphore(2))
        await browser.close()
    print("\n".join(found) or "Both phone apps open from their own copy.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(alone()))
