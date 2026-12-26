"""Part of check_pages.py: Codoh's window keeps still and tidy: icons in the middle of their
buttons, a new chat that stays where you scrolled it, and folded steps that stay folded."""

import asyncio

from check_arranging import fresh

OFF_CENTRE = """() => [...document.querySelectorAll('button')]
  .filter((b) => b.offsetWidth > 4 && !b.innerText.trim() && b.querySelectorAll('svg').length === 1)
  .map((b) => [b, b.getBoundingClientRect(), b.querySelector('svg').getBoundingClientRect()])
  .filter(([, b, i]) => Math.abs(i.left + i.width / 2 - b.left - b.width / 2) > 0.6
    || Math.abs(i.top + i.height / 2 - b.top - b.height / 2) > 0.6)
  .map(([b]) => b.title || b.className)"""


async def check_icons(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    found: list[str] = []
    async with gate:
        url = f"{at['codoh']}?demo&chat=demo-1"
        context, page = await fresh(browser, url, found, "Codoh")
        await page.hover(".cx-project-head")
        if off := await page.evaluate(OFF_CENTRE):
            found.append(f"Codoh: icons that aren't in the middle of their button: {off}")
        await context.close()
    return found


async def check_new_chat_stays(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """While you dictate into a new chat, the page behind the growing box doesn't scroll."""
    found: list[str] = []
    async with gate:
        url = f"{at['codoh']}?demo&chat=demo-1"
        context, page = await fresh(browser, url, found, "Codoh", (1280, 700))
        await page.evaluate("""() => {  // an update with nothing new, again and again
          const real = App.api.codoh_chat;
          App.api.codoh_chat = async (id, rev, wait, mark) => {
            await new Promise((r) => setTimeout(r, 100));
            return real(id, rev, 0, mark);
          };
        }""")
        await page.click(".cx-new")
        await page.wait_for_selector("#cx-start")
        tops = await page.evaluate("""async () => {
          const wait = (ms) => new Promise((r) => setTimeout(r, ms));
          const scroll = document.querySelector('#cx-scroll'), input = document.querySelector('#cx-input');
          let more = 4;
          App.api.codoh_dictate_text = async () => ({ ok: true, text: 'it keeps moving while I talk and talk '.repeat(more += 2) });
          const start = scroll.scrollTop;
          document.querySelector('#cx-mic').click();
          while (input.offsetHeight < 200) await wait(50);
          scroll.scrollTop = 60;
          const from = more;
          while (more < from + 4) await wait(50);
          return [start, scroll.scrollTop];
        }""")  # fmt: skip  # noqa: E501
        if tops != [0, 60]:
            found.append(f"Codoh: a new chat scrolled while dictating: {tops}, not [0, 60]")
        await context.close()
    return found


async def check_steps_folded(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Quick commands join the folded line at once: none shows for a moment and goes again."""
    found: list[str] = []
    async with gate:
        url = f"{at['codoh']}?demo&chat=demo-1"
        context, page = await fresh(browser, url, found, "Codoh")
        seen = await page.evaluate("""async () => {
          const wait = (ms) => new Promise((r) => setTimeout(r, ms));
          const seen = new Set(), news = [];
          let rev = 1e6;
          const chat = (await App.api.codoh_chat('demo-3', 0, 0, '')).chat;
          App.api.codoh_chat = async () => {
            while (!news.length) await wait(10);
            return { ok: true, chat, running: true, status: 'Working', seconds: 3, rev: ++rev, mark: '', items: news.shift() };
          };
          news.push([{ id: 'zu', kind: 'user', text: 'go' }]);
          await Codoh.show('demo-3');
          const thread = document.querySelector('#cx-thread');
          new MutationObserver(() => {
            const now = [...thread.querySelectorAll(':scope > .cx-steps')];
            if (now.length) seen.add(now.map((n) => n.querySelector('.cx-steps-text').textContent).join(' + '));
          }).observe(thread, { childList: true, subtree: true });
          for (let i = 0; i < 3; i += 1) {
            for (const status of ['running', 'done']) {
              news.push([{ id: `z${i}`, kind: 'tool', kind_of: 'command', title: `echo ${i}`, status, output: '' }]);
              while (news.length) await wait(10);
              await wait(30);
            }
          }
          return [...seen];
        }""")  # fmt: skip  # noqa: E501
        if seen != ["Ran 1 command", "Ran 2 commands", "Ran 3 commands"]:
            found.append(f"Codoh: three quick commands showed as {seen}")
        await context.close()
    return found


CHECKS = [check_icons, check_new_chat_stays, check_steps_folded]
