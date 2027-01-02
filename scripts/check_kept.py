# ruff: noqa: E501 (the pages' own lines)
"""Part of check_pages.py: what you were doing stays when something else happens in between: an
answer comes late or never, the page is drawn again, or you already went on."""

import asyncio

from check_arranging import fresh
from playwright.async_api import TimeoutError as PageTimeout
from take_screenshots import WEB

PHONE = (390, 844)
BOARD = WEB["abdoh"] / "board.js"
TOUCH = {"has_touch": True, "is_mobile": True}


async def settings_meter(page, at, found) -> None:
    """Left while it still loaded: the microphone isn't read for ever."""
    await page.evaluate("""() => {
      window.reads = 0;
      const level = App.api.mic_level, mics = App.api.microphones;
      App.api.mic_level = async () => { window.reads += 1; return level(); };
      App.api.microphones = async () => { await new Promise((r) => setTimeout(r, 300)); return mics(); };
    }""")
    await page.click('.nav button[data-page="settings"]')
    await page.click('.nav button[data-page="browser"]')
    await page.wait_for_timeout(700)
    reads = await page.evaluate("window.reads")
    await page.wait_for_timeout(500)
    if await page.evaluate("window.reads") != reads:
        found.append("Settings still reads the microphone after you left it")


async def settings_words(page, at, found) -> None:
    await page.click('.nav button[data-page="settings"]')
    await page.wait_for_selector("#gpu-status", state="attached")
    await page.evaluate("App.pages.settings.event('gpu', '')")
    if "||" in await page.text_content("#gpu-status"):
        found.append("the graphics card's line shows ||")
    await page.evaluate(
        "() => { App.api.fix_mic_volume = async () => ({ ok: false, error: 'No.' }); }"
    )
    button = page.locator("button", has_text="Turn it up").first
    await button.evaluate("(b) => b.click()")
    await page.wait_for_timeout(100)
    if await button.is_disabled():
        found.append("Turn it up can't be pressed again after it failed")


async def typing_in_browser(page, at, found) -> None:
    await page.click('.nav button[data-page="browser"]')
    await page.fill("#br-url", "example.org/a")
    await page.evaluate("App.pages.browser.event('browser_status', {})")
    await page.wait_for_timeout(200)
    if await page.input_value("#br-url") != "example.org/a":
        found.append("the address you typed is gone")
    if await page.evaluate("document.activeElement.id") != "br-url":
        found.append("the address box lost the keyboard")
    await page.evaluate(
        "() => { App.api.browser_rename_site = async (id, name) => { (window.names = window.names || []).push(name); return { ok: true }; }; }"
    )
    rename = page.locator(".br-rename").first
    was = await rename.get_attribute("data-name")
    await rename.click()
    await page.keyboard.type("My")
    await page.evaluate("App.pages.browser.event('browser_status', {})")
    await page.wait_for_timeout(200)
    await page.keyboard.type(" site")
    if await page.evaluate("window.names"):
        found.append("half a name was saved")
    await page.keyboard.press("Enter")
    await page.wait_for_timeout(200)
    if (got := await page.evaluate("window.names")) != ["My site"]:
        found.append(f"the site's new name came as {got}")
    if await page.locator(".browser-site-rename").count():
        found.append("the name's box stayed after Enter")
    await page.locator(".br-rename").first.click()
    await page.keyboard.type("no")
    await page.keyboard.press("Escape")
    await page.wait_for_timeout(200)
    if await page.locator(".browser-site-rename").count():
        found.append("the name's box stayed after Esc")
    if await page.locator(".br-rename").first.get_attribute("data-name") != was:
        found.append("Esc changed the name")


async def connectors_part(page, at, found) -> None:
    await page.click('.nav button[data-page="connectors"]')
    await page.evaluate("""async () => {
      const real = App.api.chat_apps_state;
      App.api.chat_apps_state = async () => { const s = await real(); return { ...s, apps: s.apps.map((a) => ({ ...a, understood: true })) }; };
      await App.pages.connectors.show();
    }""")
    await page.wait_for_timeout(200)
    await page.locator("#cn-chat-apps").get_by_role("button", name="Link", exact=True).first.click()
    await page.wait_for_timeout(200)
    if await page.evaluate("document.querySelector('#cn-chat-apps').dataset.part") != "chat":
        found.append("the chat apps' part lost its name when it was drawn again")


async def voice_and_starts(page, at, found) -> None:
    """Setup's own voice card draws Setup; an editor you cancel changes nothing."""
    got = await page.evaluate("""async () => {
      let setup = 0;
      await new Promise((r) => { const wait = () => (window.Settings ? r() : setTimeout(wait, 50)); wait(); });
      const card = Settings.voiceCard(await App.api.voices(), null, () => { setup += 1; });
      const kind = [...card.querySelectorAll('select')].find((s) => [...s.options].some((o) => o.value === 'windows'));
      kind.value = 'windows'; kind.dispatchEvent(new Event('change'));
      await need('starts.js'); await new Promise((r) => setTimeout(r, 300));
      const start = { id: 's', on: true, text: 'when Spotify opens', when: { kind: 'app', app: 'Spotify', until_closed: false } };
      const box = Starts.field({ kind: 'mode', starts: [start] }).box;
      document.body.append(box); box.querySelector('.starts-until input').click();
      return [setup, start.when.until_closed];
    }""")
    if got != [1, False]:
        found.append(f"Setup's voice card, or an editor's start: {got}")


async def phone_board(page, at, found) -> None:
    await page.route("**/board.js*", lambda route: route.abort())
    await page.evaluate("openBoard()")
    await page.wait_for_timeout(300)
    if "couldn't load" not in await page.inner_text("#board"):
        found.append("a board that couldn't load doesn't say so")
    await page.unroute("**/board.js*")
    await page.route("**/board.js*", lambda route: route.fulfill(path=BOARD))  # the computer's own
    await page.evaluate("openBoard()")
    await page.wait_for_timeout(500)
    if "ready…" in (said := await page.inner_text("#board")) or "couldn't load" in said:
        found.append("the board never comes back after one bad moment")


async def phone_alarm(page, at, found) -> None:
    await page.evaluate("alarm.again = 1")
    if not await page.evaluate("occupied()"):
        found.append("the page may be changed for a new one while it rings")
    await page.evaluate("alarm.again = null")
    row = """(() => { const row = alarmRow({ id: 'x', kind: 'timer', text: 'tea', at: Date.now() / 1000 + 600 });
      row.id = 'mine'; document.querySelector('#alarms').append(row);
      window.AbdohDemo.api = async () => { throw new TypeError('offline'); };
      row.querySelector('.pill[aria-label^="Cancel"]').click(); })()"""
    await page.evaluate(row)
    await page.wait_for_timeout(200)
    left = "(() => { const b = document.querySelector('#mine .pill[aria-label^=\"Cancel\"]'); return b ? !b.disabled : null; })()"
    if await page.evaluate(left) is not True:
        found.append("a timer that couldn't be cancelled is gone from the list, or stuck")


async def phone_toast(page, at, found) -> None:
    above = """() => { const z = (s) => Number(getComputedStyle(document.querySelector(s)).zIndex);
      return z('#toast') > z('#incoming'); }"""
    if not await page.evaluate(above):
        found.append("a message is behind the wake-up call")


async def phone_mic(page, at, found) -> None:
    got = await page.evaluate("""async () => {
      let opened = 0;
      openMic = async () => { opened += 1; await new Promise((r) => setTimeout(r, 100)); throw new Error('no'); };
      await Promise.all([startRecording(), startRecording(), startCall()]);
      const twice = opened;
      await startRecording();
      return [twice, opened];
    }""")
    if got != [1, 2]:
        found.append(f"two taps open the microphone twice, or it never opens again: {got}")


async def phone_pairs_again(page, at, found) -> None:
    got = await page.evaluate("""async () => {
      let started = 0, ended = 0;
      const start = PhoneBack.start;
      PhoneBack.start = (...a) => { started += 1; return start(...a); };
      endCall = () => { ended += 1; call.on = false; };
      S.key = 'old'; call.on = true;
      unpaired(); unpaired();
      const asks = !document.querySelector('#screen').hidden;
      S.key = 'new';
      await openApp();
      return { started, ended, asks, shown: !document.querySelector('#app').hidden };
    }""")
    if got != {"started": 0, "ended": 1, "asks": True, "shown": True}:
        found.append(f"pairing again in the same page: {got}")


async def codoh_commit(page, at, found) -> None:
    """Ctrl+Enter does what the button says: "Commit all" when nothing is staged."""
    await page.evaluate("""() => { window.all = []; const real = App.api.codoh_git;
      App.api.codoh_git = async (folder, repo, op, args) => { if (op === 'commit') window.all.push(args.all); return real(folder, repo, op, args); }; }""")
    await page.click("#cx-chip-changes")
    await page.fill("#cx-commit-msg", "one")
    await page.keyboard.press("Control+Enter")  # one file is staged
    await page.evaluate("App.api.codoh_git('', '', 'unstage', { all: true })")
    await page.locator('[title="Refresh the changes"]').click()
    await page.wait_for_timeout(500)
    await page.fill("#cx-commit-msg", "two")
    await page.keyboard.press("Control+Enter")  # the rest isn't
    await page.wait_for_timeout(300)
    if (got := await page.evaluate("window.all")) != [False, True]:
        found.append(f"Ctrl+Enter committed with all = {got}")


async def codoh_beside(page, at, found) -> None:
    """Another chat asked for while the first one beside still loads."""
    await page.evaluate("need('beside.js')")
    await page.evaluate("() => { CodohBeside.open('demo-2'); CodohBeside.open('demo-3'); }")
    await page.wait_for_timeout(2500)
    src = await page.evaluate("""() => { const f = document.querySelector('.cx-beside-frame');
      return f.contentWindow.Codoh.known().state ? f.contentWindow.location.search : 'not there'; }""")
    if "demo-3" not in src:
        found.append(f"the chat beside is the first one asked for ({src})")


NO_HOME = """localStorage.clear(); let demo; Object.defineProperty(window, 'CodohDemo', { get: () => demo, set: (d) => {
  const real = d.api.bind(d);
  d.api = (method, path, body) => (path.split('?')[0] === '/api/codoh' ? new Promise(() => {}) : path === '/api/codoh/delete' ? { ok: true, undo: 'u' } : real(method, path, body));
  demo = d; } });"""


async def phone_notification(page, at, found) -> None:
    """A chat opened by a notification, before the list of chats is there."""
    await page.context.add_init_script(NO_HOME)
    await page.goto(at["codoh_phone"] + "?demo&chat=c1")
    await page.wait_for_selector("#pc-input")
    await page.get_by_role("tab", name="History").click()
    await page.locator("#pc-hist button").first.click()
    await page.get_by_role("button", name="Ask about it").click()
    await page.wait_for_timeout(200)
    if not (said := await page.input_value("#pc-input")).startswith("commit "):
        found.append(f"Ask about it wrote {said!r}")
    await page.get_by_role("button", name="Chat menu").click()
    await page.get_by_role("button", name="Delete chat").click()
    await page.get_by_role("button", name="Delete", exact=True).click()
    await page.wait_for_timeout(500)
    if not await page.locator(".pc-undo").count():
        found.append("a chat deleted before the list was there has no Undo")


async def find_wide_letters(page, at, found) -> None:
    """A letter that gets longer in small letters doesn't move what's found after it."""
    got = await page.evaluate("""async () => {
      const p = document.createElement('p');
      p.textContent = 'İİİ İSTANBUL qqtest'; document.querySelector('#cx-thread').append(p);
      Find.bar({ label: 'Find', root: () => p, host: () => document.body, query: 'qqtest', closed: () => {} });
      await new Promise((r) => setTimeout(r, 300));
      return [...CSS.highlights.get('cx-find')].map((x) => x.toString());
    }""")
    if got != ["qqtest"]:
        found.append(f"found {got} instead of qqtest")


async def palette_stale(page, at, found) -> None:
    """What was found for the words before isn't under Enter for the new ones."""
    await page.keyboard.press("Control+k")
    box = page.locator(".cx-palette-box")
    await box.fill("forecast")
    await page.wait_for_timeout(900)
    messages = page.locator(".cx-palette-row", has_text="Message")
    if not await messages.count():
        found.append("no messages found for forecast")
    await box.fill("forecast ")  # only a space: they stay
    if not await messages.count():
        found.append("a space took the messages away")
    await box.fill("zzzz")
    if await messages.count():
        found.append("the messages of the last words are still there")


async def wakeup_try(page, at, found) -> None:
    await page.evaluate("""() => { window.tries = 0; const real = App.api.wakeup;
      App.api.wakeup = async (what, ...a) => { if (what === 'try') { window.tries += 1; await new Promise((r) => setTimeout(r, 200)); } return real(what, ...a); };
      openWakeUps(); }""")
    await page.wait_for_timeout(300)
    await page.get_by_role("button", name="Add a wake-up call").click()
    await page.evaluate(
        """() => { const b = [...document.querySelectorAll('.wk-btn')].find((x) => x.textContent === 'Try it'); b.click(); b.click(); }"""
    )
    await page.wait_for_timeout(500)
    if (got := await page.evaluate("window.tries")) != 1:
        found.append(f"Try it pressed twice rang {got} times")


async def instructions(page, at, found) -> None:
    """Changed somewhere else meanwhile: the page shows that, unless you type."""
    await page.click('.nav button[data-page="permissions"]')
    box = page.locator('[data-part="instructions"] textarea')
    await box.wait_for(state="attached")
    change = "(text) => { App.settings.claude = { ...App.settings.claude, instructions: text }; App.pages.permissions.settingsChanged(); }"
    await page.evaluate(change, "Call me Mo.")
    if (got := await box.input_value()) != "Call me Mo.":
        found.append(f"still the old instructions: {got!r}")
    await box.evaluate("(b) => { b.value = 'Mine'; b.dispatchEvent(new Event('input')); }")
    await page.evaluate(change, "Another")
    if await box.input_value() != "Mine":
        found.append("what you were typing is gone")


async def phone_settings_back(page, at, found) -> None:
    """A change that fails goes back to the last one that was saved, not to the first."""
    got = await page.evaluate("""async () => {
      let works = true; const soon = () => new Promise((r) => setTimeout(r, 50)), seen = [];
      window.AbdohDemo.api = async () => { if (works) return { ok: true, text: 'Saved' }; throw new TypeError('offline'); };
      const rows = [settingRow({ key: 'a', kind: 'choice', label: 'A', value: '1', choices: [['1', 'One'], ['2', 'Two'], ['3', 'Three']] }),
        settingRow({ key: 'b', kind: 'number', label: 'B', value: 1, low: 0, high: 9, step: 1 })];
      for (const row of rows) {
        const box = row.querySelector('select, input'), set = async (v) => { box.value = v; box.dispatchEvent(new Event('change')); await soon(); };
        works = true; await set('2'); works = false; await set('3');
        seen.push(box.value);
      }
      return seen;
    }""")
    if got != ["2", "2"]:
        found.append(f"went back to {got}")


async def phone_sideways(page, at, found) -> None:
    got = await page.evaluate("""() => {
      document.body.classList.add('camera-on');
      for (const id of ['camera', 'away', 'offline']) document.getElementById(id).hidden = false;
      const at = (s) => document.querySelector(s).getBoundingClientRect();
      const parts = ['.top', '#away', '#offline', '#chat', '#composer'].map(at);
      return [parts.every((p) => p.left >= at('#camera').right - 1), parts.every((p, i) => !i || p.top >= parts[i - 1].bottom - 1)];
    }""")
    if got != [True, True]:
        found.append(f"beside the camera, below each other: {got}")


async def codoh_phone_pairs_again(page, at, found) -> None:
    """The last pairing's answer comes late: the new one stays."""
    got = await page.evaluate("""async () => {
      const real = window.CodohDemo.api, soon = () => new Promise((r) => setTimeout(r, 1200));
      let started = 0; const start = PhoneBack.start; PhoneBack.start = (...a) => { started += 1; return start(...a); };
      let refuse, asked = 0;
      window.CodohDemo.api = (method, path, body) => {
        if (!path.startsWith('/api/events')) return real(method, path, body);
        asked += 1;
        return asked === 1 ? new Promise((_, no) => { refuse = no; }) : new Promise(() => {});
      };
      await soon();
      unpaired();
      S.key = 'new'; await openApp();
      refuse(new Unpaired()); await soon();
      return [S.key, started, asked];
    }""")
    if got != ["new", 0, 2]:
        found.append(f"the key, listeners and polls: {got}")


WAYS = [
    ("Settings, left early", "abdoh", "?demo", (1200, 860), {}, settings_meter),
    ("Settings", "abdoh", "?demo", (1200, 860), {}, settings_words),
    ("Abdoh's browser", "abdoh", "?demo", (1200, 860), {}, typing_in_browser),
    ("Connectors", "abdoh", "?demo", (1200, 860), {}, connectors_part),
    ("Setup and editors", "abdoh", "?demo", (1200, 860), {}, voice_and_starts),
    ("Abdoh's phone, board", "abdoh_phone", "?demo", PHONE, TOUCH, phone_board),
    ("Abdoh's phone, alarms", "abdoh_phone", "?demo", PHONE, TOUCH, phone_alarm),
    ("Abdoh's phone, messages", "abdoh_phone", "?demo", PHONE, TOUCH, phone_toast),
    ("Abdoh's phone, microphone", "abdoh_phone", "?demo", PHONE, TOUCH, phone_mic),
    ("Abdoh's phone, paired again", "abdoh_phone", "?demo", PHONE, TOUCH, phone_pairs_again),
    ("Codoh, beside", "codoh", "?demo&chat=demo-1", (1400, 860), {}, codoh_beside),
    ("Codoh, Ctrl+Enter", "codoh", "?demo&chat=demo-1", (1400, 860), {}, codoh_commit),
    ("Codoh, find", "codoh", "?demo&chat=demo-1", (1400, 860), {}, find_wide_letters),
    ("Codoh, Ctrl+K", "codoh", "?demo&chat=demo-1", (1400, 860), {}, palette_stale),
    ("Wake-up calls", "abdoh", "?demo", (1200, 860), {}, wakeup_try),
    ("Permissions", "abdoh", "?demo", (1200, 860), {}, instructions),
    ("Abdoh's phone, settings", "abdoh_phone", "?demo", PHONE, TOUCH, phone_settings_back),
    ("Abdoh's phone, sideways", "abdoh_phone", "?demo", (844, 390), TOUCH, phone_sideways),
    ("Codoh's phone, paired again", "codoh_phone", "?demo", PHONE, TOUCH, codoh_phone_pairs_again),
    ("Codoh's phone", "codoh_phone", "?demo&chat=c1", PHONE, TOUCH, phone_notification),
]


async def check_kept(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    async def one(name, app, query, size, more, work) -> list[str]:
        found: list[str] = []
        async with gate:
            context, page = await fresh(browser, at[app] + query, found, name, size, **more)
            try:
                await work(page, at, found)
            except PageTimeout as error:
                found.append(f"stopped: {str(error).splitlines()[0]}")
            await context.close()
        return [f"{name}: {line}" for line in found]

    return sum(await asyncio.gather(*(one(*way) for way in WAYS)), [])
