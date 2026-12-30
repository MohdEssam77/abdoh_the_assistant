"""How long Codoh's page takes to open a big chat (ABDOH_EPIC_28.md, story 376).

Opens made-up chats of three sizes in the demo page, several times each, and prints a line of JSON
for each: milliseconds until the chat is drawn when it's opened, and when you go back to it.
Nothing of yours is read. Compare two versions on the same computer only.
Usage: python scripts/measure_chats.py [times, 5]
"""

import asyncio
import json
import statistics
import sys

from playwright.async_api import async_playwright
from take_screenshots import find_edge, serve_pages

WORDS = (
    "The **forecast** now keeps its last answer in `src/forecast.ts`, so the page draws at once "
    "and asks again behind it. "
)
CODE = "\n\n```ts\nexport function kept(at: string) {\n  return cache.get(at) ?? null;\n}\n```\n"
LIST = "\n\n- the start page\n- the **settings**, with their own test\n- `npm test` passes\n"
# name: (rounds, steps in each, answers in each, paragraphs in an answer)
SIZES = {"long answers": (130, 5, 2, 7), "mixed": (17, 57, 12, 2), "mostly steps": (52, 63, 12, 2)}

OPEN = """async (id) => {
  const at = performance.now();
  await Codoh.show(id);
  await new Promise((r) => requestAnimationFrame(() => setTimeout(r)));
  return performance.now() - at;
}"""
# The demo's chat 3 gets the made-up items, handed over the way Python does it.
GIVE = """(items) => {
  const real = App.api.codoh_chat;
  App.api.codoh_chat = async (id, since, wait, seen, ...more) => {
    if (id !== 'demo-3') return real(id, since, 0, seen, ...more);
    const found = { ...await real(id, 0, 0, ''), rev: 9, mark: 'x', running: false };
    if (since) { if (wait) await new Promise((r) => setTimeout(r, 300)); return { ...found, items: [], count: items.length }; }
    return window.handOver ? window.handOver(found, items, more) : { ...found, items: structuredClone(items) };
  };
}"""  # noqa: E501


def made_up(rounds: int, steps: int, answers: int, paragraphs: int) -> list[dict]:
    items: list[dict] = []

    def add(kind: str, **what) -> None:
        items.append({"id": f"m{len(items)}", "kind": kind, "rev": 1, **what})

    for n in range(rounds):
        add("user", text=f"Round {n}: make the start page faster, and tell me what you changed.")
        for a in range(answers):
            for s in range(steps // answers):
                add("tool", kind_of=("read", "edit", "command")[s % 3], tool="Bash", status="done",
                    title=f"npm test -- --run round-{n}-{a}-{s}", added=3, removed=1)  # fmt: skip
            add("assistant", text=(WORDS * 3 + (CODE if a % 2 else LIST) + "\n\n") * paragraphs,
                by={"agent": "claude", "account": "claude", "model": "opus"})  # fmt: skip
        add("done", seconds=60 + n, steps=0)
    return items


async def main() -> None:
    times = next((int(a) for a in sys.argv[1:] if a.isdigit()), 5)
    with serve_pages() as at:
        async with async_playwright() as p:
            browser = await p.chromium.launch(executable_path=find_edge(), headless=True)
            for name, size in SIZES.items():
                items = made_up(*size)
                opened, again = [], []
                for _ in range(times):
                    page = await browser.new_page(viewport={"width": 1500, "height": 900})
                    await page.goto(f"{at['codoh']}?demo&chat=demo-1", wait_until="networkidle")
                    await page.evaluate(GIVE, items)
                    opened.append(await page.evaluate(OPEN, "demo-3"))
                    await page.evaluate(OPEN, "demo-1")
                    await page.wait_for_timeout(150)
                    again.append(await page.evaluate(OPEN, "demo-3"))
                    drawn = await page.evaluate("document.querySelectorAll('#cx-thread *').length")
                    await page.close()
                took = {"open_ms": statistics.median(opened), "again_ms": statistics.median(again)}
                print(
                    json.dumps(
                        {
                            "chat": name,
                            "items": len(items),
                            "drawn": drawn,
                            **{k: round(v) for k, v in took.items()},
                        }
                    ),
                    flush=True,
                )
            await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
