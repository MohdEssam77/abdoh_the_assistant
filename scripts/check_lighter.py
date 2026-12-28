"""Part of check_pages.py: what ABDOH_EPIC_28.md changed works in real pages."""

import asyncio

from check_arranging import fresh


async def check_settings_follow(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """What's changed on the phone or by voice shows on the open Settings page, any value."""
    found: list[str] = []
    async with gate:
        url = f"{at['abdoh']}?demo&page=settings"
        context, page = await fresh(browser, url, found, "Abdoh")
        await page.locator("[data-part=conversation]").wait_for()
        await page.evaluate("document.querySelector('[data-part=conversation]').open = true")
        change = """async (changes) => {  // saved somewhere else, then the page is told
          await App.api.save_settings(changes);
          await settingChanged({ key: Object.keys(changes)[0], from: "phone" });
        }"""
        for changes, label, shown in (
            ({"claude": {"voice_reply_max_sentences": 11}}, "Longest spoken answer", "11"),
            ({"follow_up_seconds": 9}, "Seconds it keeps listening", "9"),
            ({"ink_seconds": 7}, "How long marks stay", "7"),
            ({"duck_percent": 45}, "Lowered volume percent", "45"),
            ({"max_record_seconds": 25}, "Longest request", "25"),
            ({"tts_rate": 210}, "Voice speed", "210"),
        ):
            await page.evaluate(change, changes)
            field = page.locator(f'#settings-content [aria-label="{label}"]')
            if (value := await field.input_value()) != shown:
                found.append(f"Settings: {label} shows {value}, not {shown}, changed elsewhere")
        if not await page.evaluate("document.querySelector('[data-part=conversation]').open"):
            found.append("Settings: a card closed when a setting changed elsewhere")
        # off and on again: your own number of seconds is back
        switch = page.locator('#settings-content [aria-label="Keep listening after a reply"]')
        for _ in range(2):
            await switch.evaluate("(n) => n.click()")
            await page.wait_for_timeout(150)
        field = page.locator('#settings-content [aria-label="Seconds it keeps listening"]')
        if await field.input_value() != "9":
            found.append("Settings: switching 'Keep listening' off and on loses your seconds")
        # what you're typing in stays
        await field.fill("1")
        await page.evaluate(change, {"duck_percent": 20})
        if await field.input_value() != "1":
            found.append("Settings: a change elsewhere takes away what you're typing")
        await context.close()
    return found


async def check_repository_numbers(
    browser, gate: asyncio.Semaphore, at: dict[str, str]
) -> list[str]:
    """A commit in one of a folder's repositories: its number, the others' and the chip follow."""
    found: list[str] = []
    async with gate:
        url = f"{at['codoh']}?demo&chat=demo-4&steps=done"
        context, page = await fresh(browser, url, found, "Codoh", (1450, 900))
        await page.evaluate("""() => {
          const each = window.repos = [["app", 0], ["backend", 1], ["site", 2]]
            .map(([rel, changed]) => ({ rel, name: rel, branch: "main", changed }));
          window.stamp = 1;
          const copy = () => structuredClone(each), api = App.api, git = api.codoh_git;
          api.codoh_changes = async (folder, repo) => ({ ok: true, repos: copy(), active_repo: repo || "backend" });
          api.codoh_folder = async () => ({ ok: true, git: { branch: "3 repos", repos: 3, each: copy(),
            changed: each.reduce((n, r) => n + r.changed, 0) } });
          api.codoh_git_stamp = async () => ({ ok: true, stamp: `s${window.stamp}`, seen: "" });
          api.codoh_git = async (folder, repo, op, args) => {
            const said = await git(folder, repo, op, args), one = each.find((r) => r.rel === repo);
            if (op !== "status" || !one) return said;
            return { ...said, branch: "main", changed: one.changed, staged: [], unstaged: [], untracked: [] };
          };
        }""")  # fmt: skip  # noqa: E501
        await page.click("#cx-chip-changes")
        rows = "[...document.querySelectorAll('.cx-repo-row .cx-repo-count')]"
        rows += ".map((n) => n.textContent).join()"
        chip = "document.querySelector('#cx-chip-changes').textContent.trim()"
        try:
            await page.wait_for_function(f"{rows} === '0,1,2'", timeout=6000)
            await page.evaluate("repos[1].changed = 0; window.stamp += 1")  # a commit in a terminal
            await page.wait_for_function(f"{rows} === '0,0,2'", timeout=6000)
            await page.evaluate("repos[2].changed = 0; window.stamp += 1")  # one that isn't open
            await page.wait_for_function(f"{rows} === '0,0,0'", timeout=6000)
            await page.wait_for_function(f"{chip} === 'No changes'", timeout=3000)
        except Exception:
            said = await page.evaluate(f"[{rows}, {chip}].join(' and ')")
            found.append(f"Codoh: the repositories' numbers don't follow: {said}")
        await context.close()
    return found


async def check_efforts(browser, gate: asyncio.Semaphore, at: dict[str, str]) -> list[str]:
    """Each AI account's effort: what its model has, and the nearest after picking another."""
    found: list[str] = []
    async with gate:
        url = f"{at['abdoh']}?demo&page=settings"
        context, page = await fresh(browser, url, found, "Abdoh")
        await page.evaluate("""async () => {
          await App.api.set_openrouter_key("sk-or-v1-demo");
          await App.api.save_settings({ claude: { openrouter_model: "anthropic/claude-sonnet-5.5" } });
          ClaudeCard.follow();
        }""")  # fmt: skip  # noqa: E501
        account = page.locator('.ai-account[data-account="openrouter"]')
        await account.locator(".ai-options").wait_for(state="attached")
        await page.wait_for_timeout(300)
        await page.evaluate("for (const d of document.querySelectorAll('details')) d.open = true")
        effort = account.locator('[aria-label="OpenRouter key: effort"]')
        model = account.locator('[aria-label="OpenRouter model"]')
        await effort.wait_for()
        offered = await effort.locator("option").all_inner_texts()
        if offered != ["The model's own (high)", "Low", "Medium", "High", "Max"]:
            found.append(f"Settings: the effort offers {offered}")
        await effort.select_option("medium")
        await page.wait_for_function("App.settings.claude.openrouter_effort === 'medium'")
        await model.select_option("google/gemini-3-pro")  # only Low and High
        await page.wait_for_function("App.settings.claude.openrouter_effort === 'high'")
        if await effort.input_value() != "high":
            found.append("Settings: another model shows an effort it doesn't have")
        await model.select_option("meta-llama/llama-4:free")
        await effort.wait_for(state="hidden")
        claude = page.locator('[aria-label="Claude account: effort"]')
        if await claude.count() and await claude.input_value() != "low":
            found.append("Settings: Claude's effort isn't the saved one")
        await context.close()
    return found


CHECKS = [
    check_efforts,
    check_repository_numbers,
    check_settings_follow,
]
