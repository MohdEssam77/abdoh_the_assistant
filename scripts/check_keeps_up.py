"""Codoh: the phone notices by itself that its connection died, long prompts are folded, and videos
play (with a video this makes itself, from the project's folder, in pieces).

Part of check_pages.py; alone: python scripts/check_keeps_up.py
"""

from __future__ import annotations

import asyncio
import base64
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from check_phone_copy import CHAT, until  # noqa: E402

from abdoh_core.phone.devices import Phones  # noqa: E402
from abdoh_core.phone.http_base import (  # noqa: E402
    PhoneHTTPBase,
    PhoneHTTPServer,
    answer,
    file_answer,  # noqa: E402
)
from codoh.phone.server import SHARED  # noqa: E402

LONG = "\n".join(f"Step {n}: look at part {n} and say what it does" for n in range(1, 41))
SLOWEST = 12.0  # seconds until what's new is there, though the connection died

# A second and a half of a moving square, as the browser records it.
RECORD = """async () => {
  const c = Object.assign(document.createElement("canvas"), { width: 160, height: 90 });
  const g = c.getContext("2d"), rec = new MediaRecorder(c.captureStream(25), { mimeType: "video/webm" });
  const parts = []; rec.ondataavailable = (e) => parts.push(e.data);
  const done = new Promise((r) => { rec.onstop = r; });
  rec.start();
  for (let i = 0; i < 40; i++) { g.fillStyle = "#246"; g.fillRect(0, 0, 160, 90); g.fillStyle = "#fc3"; g.fillRect(i * 3, 30, 30, 30); await new Promise((r) => setTimeout(r, 40)); }
  rec.stop(); await done;
  const bytes = new Uint8Array(await new Blob(parts).arrayBuffer());
  let s = ""; for (const b of bytes) s += String.fromCharCode(b);
  return btoa(s);
}"""  # noqa: E501


class Laptop(PhoneHTTPBase):
    """Everything that waits is never answered, as on a connection that died; the rest is."""

    over = threading.Event()
    video = None
    pieces = 0

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.said = [{"id": "u1", "kind": "user", "text": LONG, "rev": 1}]

    def handle_non_api(self, method, route, query, headers):
        if route != "/media/v":
            return None
        self.pieces += "range" in headers
        return file_answer(self.video, "video/webm", {}, headers)

    def dispatch_api(self, method, route, query, body, phone):
        if route == "/api/state":
            return answer({"boot": "b1", "seq": 0, "phone_id": phone["id"], "theme": "system",
                           "themes": []})  # fmt: skip
        if route == "/api/events" or query.get("wait"):
            self.over.wait(60)
        if route == "/api/codoh":
            folder = {"path": CHAT["folder"], "name": "weather", "chats": 1}
            title = {**CHAT, "title": f"Forecast {len(self.said)}"}
            return answer({"ok": True, "pulse": f"p{len(self.said)}", "folders": [folder],
                           "chats": [title]})  # fmt: skip
        if route == "/api/codoh/chat":
            rev = len(self.said)
            items = [i for i in self.said if i["rev"] > int(query.get("since") or 0)]
            return answer({"ok": True, "chat": CHAT, "rev": rev, "mark": f"m{rev}", "items": items})
        if route == "/api/codoh/video":
            return answer({"ok": True, "url": "media/v"})
        return answer({"ok": True})


async def check_keeps_up(browser, gate: asyncio.Semaphore) -> list[str]:
    found: list[str] = []

    def wrong(what: str) -> None:
        found.append(f"Codoh's phone app: {what}")

    async with gate:
        folder = Path(tempfile.mkdtemp(prefix="codoh-keeps-up-"))
        phones = Phones(folder / "phones.json")
        key = phones.pair(phones.new_code(), "Phone")
        laptop = Laptop(phones, ROOT / "src/codoh/phone/web", shared_names=SHARED)
        server = PhoneHTTPServer(laptop, 0)
        server.start()
        context = await browser.new_context(viewport={"width": 390, "height": 844})
        await context.add_init_script(f"localStorage.setItem('codoh.phone.key', '{key}')")
        page = await context.new_page()
        page.on("pageerror", lambda error: wrong(f"script error: {error}"))
        try:
            await page.goto(f"http://127.0.0.1:{server.port}/")
            await page.locator(".pc-chat").first.wait_for()

            async def news(what: str, seen: str) -> None:
                rev = len(laptop.said) + 1
                laptop.said.append({"id": f"a{rev}", "kind": "assistant", "text": what, "rev": rev})
                began = time.monotonic()
                if not await until(page, seen, SLOWEST):
                    wrong(f"{what} isn't there {time.monotonic() - began:.0f} s later")

            shown = "document.querySelector('#pc-home').innerText.includes('Forecast 2')"
            await news("The list's news", shown)
            await page.locator(".pc-chat").first.click()
            await page.locator("#pc-thread .pc-msg.user").wait_for()
            await page.wait_for_timeout(300)
            for n in (1, 2):  # and again: what it asked anew is stuck too
                said = f"The chat's news {n}"
                text = f"document.querySelector('#pc-thread').innerText.includes({said!r})"
                await news(said, text)

            # the long prompt: folded, a plain text button, open and shut again
            bubble, more = page.locator(".pc-msg.user .fold"), page.locator(".fold-more")
            low = (await bubble.bounding_box())["height"]
            if await more.inner_text() != "Read more" or low > 330:
                wrong(f"a long prompt isn't folded ({low:.0f} px)")
            looks = await more.evaluate(
                "(n) => ((s) => s.backgroundColor + s.borderStyle)(getComputedStyle(n))"
            )
            if looks != "rgba(0, 0, 0, 0)none":
                wrong(f"Read more isn't plain text: {looks}")
            await more.click()
            if (await bubble.bounding_box())["height"] < 2 * low:
                wrong("Read more doesn't show all of it")
            await more.click()
            if abs((await bubble.bounding_box())["height"] - low) > 2:
                wrong("Show less doesn't fold it again")
            await page.evaluate("S.page = { ...S.page, fold_prompts: false }; CodohFold.look()")
            if (await bubble.bounding_box())["height"] < 2 * low or await more.is_visible():
                wrong("a long prompt is still folded though that's off")
            await page.evaluate("S.page = { ...S.page, fold_prompts: true }; CodohFold.look()")

            laptop.video = folder / "clip.webm"
            laptop.video.write_bytes(base64.b64decode(await page.evaluate(RECORD)))
            laptop.said.append({"id": "a9", "kind": "assistant", "rev": len(laptop.said) + 1,
                                "text": "![The clip](out/clip.webm)"})  # fmt: skip
            await page.locator(".pc-vid-link").click(timeout=SLOWEST * 1000)
            plays = """async () => {
              const v = document.querySelector("video.pc-video");
              if (!v || !v.videoWidth) return false;
              v.muted = true; await v.play();
              return v.currentTime > 0;
            }"""
            if not await until(page, f"({plays})()"):
                wrong("a video doesn't play")
            if not laptop.pieces:
                wrong("a video isn't asked for in pieces")
        finally:
            laptop.over.set()
            await context.close()
            server.stop()
            shutil.rmtree(folder, ignore_errors=True)
    return found


async def alone() -> int:
    from playwright.async_api import async_playwright
    from take_screenshots import find_edge

    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=str(find_edge()))
        found = await check_keeps_up(browser, asyncio.Semaphore(1))
        await browser.close()
    print("\n".join(found) or "The phone keeps up.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(alone()))
