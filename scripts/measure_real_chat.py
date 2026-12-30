"""How long the real Codoh takes to open a chat as long as the longest real ones, with all that
goes between Python and its page (scripts/measure_chats.py has the page alone).

Runs in a throwaway profile (scripts/real_app.py: silent, next to the one you use) with two made-up
chats. Prints a line of JSON: the first time (its file is read), after the
mouse rested on its name, and back at it after another chat.
Usage: python scripts/measure_real_chat.py
"""

import json
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from measure_apps import PORT, ROOT, drawn, family, page_is_there
from measure_chats import OPEN, made_up
from playwright.sync_api import sync_playwright

LONG = "One line of what a test run writes, as long as these lines tend to be.\n" * 85


def give_chats(room: Path) -> None:
    sys.path.insert(0, str(ROOT / "src"))
    from codoh.engine.store import CodohStore

    store = CodohStore(room / "codoh" / "settings" / "codoh")
    folder = room / "project"
    folder.mkdir(parents=True)
    store.add_folder(folder)
    long = (52, 63, 12, 4)
    for name, size in (("long", long), ("pointed", long), ("short", (3, 6, 2, 1))):
        items = made_up(*size)
        for item in items:
            if item["kind"] == "tool":
                item["output"] = LONG
        now = time.time()
        store.save({"id": name, "title": name, "folder": str(folder), "agent": "claude",
                    "account": "claude", "model": "", "mode": "ask", "effort": "", "created": now,
                    "updated": now, "items": items, "rev": 5})  # fmt: skip


def main() -> None:
    room = Path(tempfile.mkdtemp(prefix="measure-chat-"))
    give_chats(room)
    process = subprocess.Popen(
        [sys.executable, str(ROOT / "scripts" / "real_app.py"), "codoh", str(room), str(PORT)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )  # fmt: skip
    try:
        with sync_playwright() as p:
            while not page_is_there():
                time.sleep(0.2)
            browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{PORT}")
            page = browser.contexts[0].pages[0]
            while not drawn(page):
                time.sleep(0.1)
            time.sleep(4)
            page.evaluate(OPEN, "short")
            times = []
            for _ in range(6):
                times.append(page.evaluate(OPEN, "long"))
                time.sleep(0.4)
                page.evaluate(OPEN, "short")
                time.sleep(0.4)
            page.evaluate("App.api.codoh_ahead('pointed')")  # the mouse rests on its name
            time.sleep(1)
            pointed = page.evaluate(OPEN, "pointed")
            handed = """async () => { const at = performance.now();
              const got = await App.api.codoh_chat("long", 0);
              const took = performance.now() - at;
              return [took, got.items.length, JSON.stringify(got).length / 1e6]; }"""
            ms, items, size = page.evaluate(handed)
            print(json.dumps({
                "first_ms": round(times[0]), "pointed_at_ms": round(pointed),
                "again_ms": round(statistics.median(times[1:])),
                "of_that_handed_over_ms": round(ms), "items": items, "mb": round(size, 2),
            }))  # fmt: skip
    finally:
        for one in reversed(family(process.pid)):
            one.kill()
        process.wait()
        time.sleep(0.5)
        shutil.rmtree(room, ignore_errors=True)


if __name__ == "__main__":
    main()
