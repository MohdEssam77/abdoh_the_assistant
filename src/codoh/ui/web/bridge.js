/* Codoh's demo, with made-up data: only with ?demo in the address, so the page can be designed and
   screenshotted in a normal browser. Never in the app's window: there pywebview's js_api arrives
   a moment after this script runs, so its absence doesn't mean there's no app. */
"use strict";

(() => {
  // ?chat=demo-1 opens that chat, ?settings=ai a tab of the settings, ?theme=dark|light the look
  // (scripts/take_screenshots.py), ?demo=empty a Codoh with nothing in it yet (scripts/check_pages.py)
  const params = new URLSearchParams(typeof location === "undefined" ? "" : location.search);
  if (!params.has("demo") || (params.has("pane") && window.parent !== window)) return;
  const empty = params.get("demo") === "empty";
  const demoPay = { claude: 20 };
  const demoTools = {  // workbench_mid.js and workbench_low.js
    team: { slack: true, discord: false, telegram: false, telegram_chat: "", done: true, waiting: true, hook: true },
    rules: { conventions: { strip_co_author: false, commit_convention: "conventional" }, policy: { organization: "Acme", disallow_full_access: true, disallow_cloud: false, disallow_phone_terminal: true, disallow_mods: false, force_strip_co_author: false, commit_convention: "conventional", problems: [], sources: ["C:\\ProgramData\\Codoh\\policy.json"] } },
    groups: null, tunnel: false, secrets: [{ name: "STRIPE_TEST_KEY", env_var: "STRIPE_TEST_KEY" }, { name: "open_meteo", env_var: "OPEN_METEO" }],
    workspaces: [{ id: "ws-1", name: "Weather", repos: [{ name: "weather-app", path: "C:\\Users\\you\\Documents\\weather-app" }, { name: "weather-api", path: "C:\\Users\\you\\Documents\\weather-api" }] }],
    hosts: [{ id: "ssh-1", name: "Build server", target: "dev@build.example", port: 22 }],
    agents: [{ id: "copilot", name: "GitHub Copilot", command: "copilot", args: ["--acp"], logo: "copilot", installed: true }],
    presets: [["cursor", "Cursor", "cursor-agent", ["acp"], "cursor", true], ["gemini-cli", "Gemini CLI", "gemini", ["--acp"], "gemini", false], ["grok", "Grok Build", "grok", ["agent", "stdio"], "grok", false],
      ["kimi", "Kimi Code", "kimi", ["acp"], "kimi", false], ["vibe", "Mistral Vibe", "vibe-acp", [], "mistral", false], ["pi", "pi", "pi-acp", [], "pi", false]]
      .map(([id, name, command, args, logo, installed]) => ({ id, name, command, args, logo, installed, page: "https://agentclientprotocol.com" })),
  };
  // your layout (abdoh_core/layout.py): ?layout={"place": {...}} starts with one
  const demoKeys = { own: {}, everywhere: [] };
  const keysOf = (s) => (typeof demoKeys.own[s.id] === "string" ? [demoKeys.own[s.id]].filter(Boolean) : s.usual);
  const demoShortcut = (id, keys, sure) => {  // as abdoh_core/shortcuts.py, in short
    const all = [...demoKeys.everywhere, ...Keys.list()], one = all.find((s) => s.id === id), wanted = keys === null ? one.usual : [keys].filter(Boolean);
    if (/^ctrl\+[cvxaz]$/.test(keys || "")) return { ok: false, error: `${Keys.words(keys)} is for text: copy, paste, undo.` };
    const other = all.find((s) => s.id !== id && (s.group === "Settings") === (one.group === "Settings") && keysOf(s).some((k) => wanted.includes(k)));
    if (other && !sure) return { ok: false, ask: `${Keys.words(wanted[0])} is “${other.label}”. Use it for this instead?` };
    if (other) demoKeys.own[other.id] = "";
    if (keys === null) delete demoKeys.own[id]; else demoKeys.own[id] = keys;
    for (const s of demoKeys.everywhere) s.keys = keysOf(s);
    return { ok: true, own: { ...demoKeys.own }, everywhere: demoKeys.everywhere };
  };
  let demoLayout = { turn: 0, places: JSON.parse(params.get("layout") || "{}") };
  if (params.get("chat")) {
    try { localStorage.setItem("abdoh.codoh.chat", params.get("chat")); } catch (e) { /* no storage: the list shows */ }
  }
  if (params.get("settings")) {
    window.addEventListener("load", () => setTimeout(() => window.openCodohSettings(params.get("settings")), 600));
  }
  if (params.get("file")) {  // ?file=src/long.ts:2400 opens it in Preview
    const [file, at] = params.get("file").split(":");
    window.addEventListener("load", () => setTimeout(() => window.Codoh.preview(file, Number(at || 1)), 300));
  }

  const settings = {
    theme: params.get("theme") || "system",
    working_logo: "breathe", after_send: "end",
    ai_order: ["code", "chatgpt", "gemini", "api", "openrouter", "gemini_key"],
    fallback: true,
    go_on_after_limit: true,
    update_agents: true,
    orchestrator_account: "",
    orchestrator_model: "",
    auto_computers: params.has("spread"),  // ?spread: your message names Studio PC, or the chat says it's a big job
    chat_summaries: false,
    agent_reactions: true,
    summary_account: "",
    summary_model: "",
    steps_at_once: false,
    default_mode: "ask",
    default_effort: "",
    voice_notify: true, speak_during_calls: true, listen_during_calls: true, quiet_on: false, quiet_hours: "23:00-07:30",
    call_barge_in: true,
    call_agent: true,
    command_limit_minutes: 10,
    tidy_dictation: true,
    dates_with_ai: true, quotes_lead_back: true, fold_prompts: true,
    run_where: "local",
    tts_engine: "piper",
    piper_voice_en: "en_US-lessac-medium",
    mic_device: "",
    phone: false,
    phone_port: 47821,
    phone_https_port: 8443,
    phone_terminal: false,
    abdoh_bridge: true,
    check_updates: true,
    has_api_key: false,
    has_openrouter_key: false,
    has_gemini_key: false,
    has_munsit_key: false,
    autostart: false, explorer_menu: false,
    app_dir: "~/.codoh",
    version: "0.28.0",
  };

  // the user's own themes (Settings > Themes): one made with AI already
  const demoMods = [
    { id: "hide-run", name: "Hide the Run chip", about: "The top bar without Run.", on: true, css: true, js: false, stamp: "1" },
    { id: "fork-button", name: "A Fork button", about: "Forks the chat from the top bar.", on: false, css: false, js: true, stamp: "1" },
  ];
  // ?mods=live: two real mods from the page's mods/ (scripts/check_pages.py, check_mods)
  const liveMods = params.get("mods") === "live" ? [
    { id: "good", name: "Good", on: true, css: true, js: true, stamp: "1" },
    { id: "bad", name: "Bad", on: true, css: false, js: true, stamp: "1" },
    { id: "badsel", name: "Badsel", on: true, css: false, js: true, stamp: "1" },
  ] : null;
  let demoThemes = [
    { id: "custom:midnight-mint", name: "Midnight Mint", dark: true, custom: true, bg: "#0d1514", accent: "#3ee6b5", css: "", chat: { id: "demo-1", updated: Date.now() / 1000 - 7200 } },
    { id: "custom:paper", name: "Paper", dark: false, custom: true, bg: "#fbf6ec", accent: "#a11d33", text: "#2b2118", css: "" },
  ];
  let demoCopies = [{ chat: "c1", title: "Dark mode", project: "weather-app", bytes: 48200000, deleted: false }, { chat: "c2", title: "Try another chart", project: "weather-app", bytes: 312000000, deleted: true }];
  let demoBreaks = [];  // Shift+Enter: after how many words
  const demoSaid = (n) => DEMO_SAID.split(" ").slice(0, n).map((w, i) => (i ? (demoBreaks.includes(i) ? "\n" : " ") : "") + w).join("") + (demoBreaks.includes(n) ? "\n" : "");
  let demoDictation = 0;  // the demo's dictation: two more words each time it's asked
  const DEMO_SAID = "add unit tests for the forecast helper. Like for the empty days and the hottest day and also the night temperatures which are wrong sometimes";
  const DEMO_TIDY = "Add unit tests for the forecast helper, for:\n- the empty days\n- the hottest day\n- the night temperatures (they're wrong sometimes)";
  const demoOpenRouter = params.get("openrouter") === "1";  // ?openrouter=1: a key is saved

  // ----- a weather app project with a finished chat, a busy one and live replies -----
  const now = Date.now() / 1000;
  const WEATHER = "C:\\Users\\you\\code\\weather-app";
  const demoGit = { changed: 2, stamp: 1, edits: 0 };  // the demo folder's git state (story 318A)
  window.codohDemoEdit = () => { codoh.scm.unstaged[0].added += 7; demoGit.edits += 1; };  // an editor saves a file
  window.codohDemoCommit = () => { demoGit.changed = 0; demoGit.stamp += 1; };
  let trash = [];  // chats deleted here
  const undos = {};
  const undoable = (put) => { const id = String(Object.keys(undos).length + 1); undos[id] = put; return id; };
  const NO_PROJECT = { path: "C:\\Users\\you\\Documents\\Codoh\\No project", name: "No project", opened: 0, exists: true, general: true, made: false };
  const codoh = {
    folders: [
      { path: WEATHER, name: "weather-app", opened: now - 60, exists: true },
      { path: "C:\\Users\\you\\code\\portfolio", name: "portfolio", opened: now - 86400 * 2, exists: true },
      NO_PROJECT,
    ],
    chats: {},
    rev: 0,
    limited: params.has("limit"),
  };
  /* ?computers: two more computers (codoh/machines.py); a move goes through its steps by itself.
     ?computers=off: they can't be reached now. */
  const PC = "~3f9a01bc~", LAPTOP = "~77c0d2e4~";
  const withPc = params.has("computers"), pcOn = params.get("computers") !== "off";
  const computers = withPc ? [{ id: "3f9a01bc", name: "Studio PC", online: pcOn, why: "", address: "https://studio-pc.tail1234.ts.net:8443" },
    { id: "77c0d2e4", name: "Travel laptop", online: false, why: "", address: "https://travel.tail1234.ts.net:8443" }] : [];
  const demoMoves = [];
  if (withPc) codoh.folders.push({ path: `${PC}D:\\work\\notes-api`, name: "notes-api", opened: now - 4000, exists: true, machine: "3f9a01bc" });
  // docs/forecast.png: what the weather app looks like, 1440 × 900
  const FORECAST_PNG = `<svg xmlns="http://www.w3.org/2000/svg" width="1440" height="900" font-family="Segoe UI, sans-serif" fill="#fff"><defs><linearGradient id="s" x2="0" y2="1"><stop stop-color="#2f6fdb"/><stop offset="1" stop-color="#8fc3ff"/></linearGradient></defs><rect width="1440" height="900" fill="url(#s)"/><circle cx="1150" cy="230" r="110" fill="#ffd34d"/><path d="M960 380h330a75 75 0 0 0 0-150 120 120 0 0 0-225-30 90 90 0 0 0-105 180z" opacity=".92"/><text x="110" y="170" font-size="52">Lisbon</text><text x="104" y="360" font-size="190" font-weight="200">21°</text><text x="112" y="430" font-size="36">Mostly sunny, some rain tonight</text>${
    [["Mon", 21, 14], ["Tue", 23, 15], ["Wed", 19, 13], ["Thu", 18, 12], ["Fri", 20, 12], ["Sat", 24, 16], ["Sun", 25, 17]].map(([day, high, low], i) =>
      `<g transform="translate(${100 + i * 180} 560)"><rect width="160" height="230" rx="22" opacity=".2"/><text x="28" y="56" font-size="30">${day}</text><circle cx="80" cy="112" r="24" fill="#ffd34d"/><text x="28" y="196" font-size="34">${high}°</text><text x="96" y="196" font-size="34" opacity=".7">${low}°</text></g>`).join("")}</svg>`;
  const PATCH = "--- a/src/forecast.ts\n+++ b/src/forecast.ts\n@@ -18,9 +18,12 @@ export function dailySummary(hours: Hour[]): Day {\n   const temps = hours.map((h) => h.temperature);\n-  const high = Math.max(temps);\n-  const low = Math.min(temps);\n+  if (!temps.length) {\n+    return { high: null, low: null, rain: 0 };\n+  }\n+  const high = Math.max(...temps);\n+  const low = Math.min(...temps);\n   const rain = hours.filter((h) => h.rain > 0.2).length;\n   return { high, low, rain };\n }";
  const TEST_OUT = " PASS  src/forecast.test.ts\n  dailySummary\n    \u2713 finds the highest and lowest temperature (3 ms)\n    \u2713 counts the rainy hours (1 ms)\n    \u2713 copes with a day without data (1 ms)\n\nTest Suites: 1 passed, 1 total\nTests:       3 passed, 3 total\nTime:        1.84 s";
  const item = (kind, fields) => ({ id: `d${++codoh.rev}`, kind, rev: codoh.rev, at: now, ...fields });
  const tool = (kind_of, title, fields = {}) => item("tool", { kind_of, title, detail: "", diff: "", output: "", ok: true, status: "done", tool: kind_of, ...fields });
  // Who made an answer (agent: the program, account: whose plan, model)
  const BY = {
    opus: { agent: "claude", account: "claude", model: "opus" },
    gpt: { agent: "codex", account: "chatgpt", model: "gpt-6.2" },
  };
  const first = {
    id: "demo-1", title: "Fix the empty days in the daily forecast", folder: WEATHER, agent: "claude", account: "claude", model: "opus", mode: "ask", effort: "", created: now - 3600, updated: now - 300,
    items: [
      item("user", { text: "The daily forecast shows NaN for the high and low temperature. Can you find out why and fix it?" }),
      item("assistant", { by: BY.opus, text: "Let me look at how the daily summary is computed." }),
      // a subagent the agent called (the Agent map): its steps, how long it took
      tool("task", "Find where the daily summary is built", { at: now - 3400, ended: now - 3319, steps: 4,
        output: "dailySummary in src/forecast.ts builds each day from the hourly series; the tests are in src/forecast.test.ts." }),
      tool("search", "dailySummary", { detail: "in src" }),
      tool("read", "src/forecast.ts"),
      tool("read", "src/forecast.test.ts"),
      item("assistant", { by: BY.opus, text: "Found it: `Math.max(temps)` gets the **whole array** as one argument, so it returns `NaN`. It needs the spread operator, and a day without hourly data should return `null` instead of crashing:" }),
      tool("edit", "src/forecast.ts", { diff: PATCH }),
      tool("command", "npm test -- forecast", { detail: "Run the forecast tests", output_size: TEST_OUT.length }),  // asked for when it's opened
      item("assistant", { by: BY.opus, text: "Fixed. The three forecast tests pass now.\n\n### What changed\n1. **`dailySummary`** in `src/forecast.ts:4-9`\n   - spreads the temperatures into `Math.max` and `Math.min`\n   - returns `{ high: null, low: null }` for a day without data\n2. **The day card** shows **\u2013** when a temperature is missing\n3. **A new test** covers the empty day\n\n```ts\nconst high = Math.max(...temps);\n```\n\nRun them with `npx vitest run src/forecast.test.ts`; the readings are explained at https://open-meteo.com/en/docs/index.html." }),
      item("done", { seconds: 48 }),
      item("changes", { files: 2, added: 8, removed: 3, checkpoint: "c0ffee1" }),  // what that reply changed (story 309)
      item("note", { text: "Now with ChatGPT. It got a summary of this chat." }),
      item("user", { text: "Double-check the fix in @src/forecast.ts:18-26, please", mentions: [{ path: "src/forecast.ts", kind: "file", start: 18, end: 26, at: 24, length: 22 }] }),
      item("assistant", { by: BY.gpt, text: "The fix is right: `Math.max(...temps)` is what was meant. One more thing I'd cover: a day where **every** hour is missing its temperature. I can add a test for it if you like." }),
      item("done", { seconds: 14 }),
      item("note", { text: "Now with Claude Code. It got what happened since." }),
    ],
  };
  const second = { id: "demo-2", title: "Add a dark mode toggle", folder: WEATHER, agent: "codex", account: "chatgpt", model: "gpt-6.2", mode: "auto_edit", effort: "high", created: now - 86400, updated: now - 7200, items: [] };
  const third = { id: "demo-3", title: "Explain the project layout", folder: "C:\\Users\\you\\code\\portfolio", agent: "claude", account: "claude", model: "", mode: "plan", effort: "", created: now - 86400 * 2, updated: now - 86400 * 2, items: [] };
  if (new URLSearchParams(location.search).has("archive")) for (const days of [40, 75]) {  // ?archive: two chats nobody used for a month
    codoh.chats[`demo-old${days}`] = { ...third, id: `demo-old${days}`, title: days === 40 ? "Compress the pictures" : "Set up the blog", folder: WEATHER, updated: now - 86400 * days, running: false, status: "", started: 0 };
  }
  for (const chat of [first, second, third]) codoh.chats[chat.id] = { ...chat, running: false, status: "", started: 0 };
  if (params.get("wb") === "goal") codoh.chats["demo-1"].goal = { objective: "Fix the empty days in the forecast until every test passes", verify: "npm test", turn: 2, max_turns: 6, state: params.get("goal") || "active", check: "failed" };  // ?wb=goal&goal=used_up
  if (new URLSearchParams(location.search).has("late")) codoh.chats["demo-1"].later = [{ id: "late", at: now - 6 * 3600, text: "Then run the long tests", files: 0, missed: true }];  // ?late
  // Story 240: a chat that works while the user writes to it (?chat=demo-busy): what each
  // message did (added, answered on the side, noted, queued), and a note on an approval.
  {
    const R = (state, reaction) => ({ state, reaction });
    const task = item("user", { text: "Add a 7-day view to the forecast page, with a small chart per day." });
    const steer = item("user", { text: "also keep the units toggle working in the new view", route: "steer", route_by: "auto", ...R("delivered", "👀"), why: "adds to the task" });
    const ask = item("user", { text: "why fetch the hourly data instead of the daily endpoint?", route: "side", route_by: "auto", ...R("answered", "💬") });
    const busyItems = [
      task,
      item("assistant", { by: BY.opus, text: "I'll add a `WeekView` next to `DayView`, reuse the hourly series for the sparklines, and wire it into the tabs." }),
      tool("read", "src/views/DayView.tsx"),
      tool("task", "Check how the units toggle is wired", { status: "running", at: now - 42, steps: 3, doing: "Reading src/units.ts" }),
      tool("edit", "src/views/WeekView.tsx", { diff: "--- a/src/views/WeekView.tsx\n+++ b/src/views/WeekView.tsx\n@@ -0,0 +1,3 @@\n+export function WeekView({ days }: Props) {\n+  return <ul className=\"week\">{days.map(Day)}</ul>;\n+}" }),
      steer,
      ask,
      item("side", { parent: ask.id, state: "done", tier: "ai", by: {}, text: "The daily endpoint only has the high and low. The hourly series has every reading, so each day's **sparkline** comes from the same call, with no second request." }),
      item("user", { text: "thanks!", route: "noted", route_by: "auto", ...R("noted", "👍") }),
      tool("command", "npm test -- WeekView", { status: "running" }),
    ];
    const note = item("user", { text: "run only the WeekView tests for now", route: "steer", route_by: "user", ...R("on_card", "⏸") });
    const card = item("approval", { request_id: "r9", tool: "Bash", kind_of: "command", title: "npm run build", detail: "", description: "", diff: "", input: {}, suggestions: [], state: "waiting", notes: [note.id] });
    busyItems.push(card, note);
    codoh.chats["demo-busy"] = { id: "demo-busy", title: "7-day forecast view", title_by: "ai", folder: WEATHER, agent: "claude", account: "claude", model: "opus", mode: "ask", effort: "", created: now - 900, updated: now - 5,
      items: busyItems, running: true, status: "Waiting for you", started: now - 96, ask: card,
      queue: [{ id: "q1", text: "after that, add the 7-day view to the README screenshots", route_by: "auto" }, { id: "q2", text: "bump the version to 2.4.0", route_by: "user" }] };
  }
  // A chat a used-up limit stopped (?chat=demo-limit, &limit=week: one that's only offered)
  if (params.get("chat") === "demo-limit") {
    const week = params.get("limit") === "week";
    const resets = new Date(); resets.setHours(resets.getHours() + 2, 10, 0, 0);
    const when = week ? "Sunday 12 PM" : `${resets.getHours() % 12 || 12}:10 ${resets.getHours() < 12 ? "AM" : "PM"}`;
    codoh.chats["demo-limit"] = { id: "demo-limit", title: "Sync the saved cities", title_by: "ai", folder: WEATHER, agent: "claude", account: "claude", model: "opus", mode: "auto_edit", effort: "", created: now - 1900, updated: now - 60,
      running: false, status: "", started: 0, paused: true, goes_on_at: week ? 0 : resets / 1000 + 60,
      items: [
        item("user", { text: "Keep the saved cities in sync between the phone and the computer." }),
        item("assistant", { by: BY.opus, text: "The list lives in `src/store/cities.ts`. I'll add a small sync queue next to it, so changes made offline go up later." }),
        tool("read", "src/store/cities.ts"),
        tool("edit", "src/store/syncQueue.ts", { diff: "--- a/src/store/syncQueue.ts\n+++ b/src/store/syncQueue.ts\n@@ -0,0 +1,3 @@\n+export const pending: Change[] = [];\n+export const add = (c: Change) => pending.push(c);\n+export const flush = () => send(pending.splice(0));" }),
        item("wait", { text: `Claude's limit is used up until ${when}.`, then: "It goes on by itself then.", on: !week, state: "waiting", clock: week ? when : `at ${when}` }),
      ],
      queue: week ? [] : [{ id: "q1", text: "then write the tests for it", route_by: "user" }] };
  }
  // A chat in the cloud (?chat=demo-cloud&cloud=running|ready|brought|asks|needs|asked): "asks" is
  // Antigravity's question as a card here, "needs" what only its page can show, "asked" an answer with a question
  // Epic 27: a chat that works in its own copy (?chat=demo-copy&copy=ready, meets, brought, making, failed or files)
  const COPY_FILES = ["src/chart/DarkMode.tsx", "src/chart/HourlyChart.tsx", "src/settings/Appearance.tsx", "src/styles/theme.css", "src/App.tsx", "tests/darkmode.test.ts"];
  const copyCard = (state = "ready", more = {}) => item("copy", { by: BY.opus, state, files: 6, added: 148, removed: 23, names: COPY_FILES, view: "demo", head: "demo", ...more });
  const madeCopy = (chat, more = {}) => { chat.project = chat.project || chat.folder; chat.folder = `C:\\Users\\you\\AppData\\Local\\Codoh\\copies\\4f1c9a\\${chat.project.split("\\").pop()}`; chat.copy = { state: "ready", error: "", offer: {}, open: [], branch: "codoh/copy-4f1c9a", ...more }; };
  if (params.get("chat") === "demo-copy") {
    const view = params.get("copy") || "ready", early = ["making", "failed"].includes(view);
    const chat = codoh.chats["demo-copy"] = { id: "demo-copy", title: "Dark mode", title_by: "ai", folder: WEATHER, agent: "claude", account: "claude", model: "opus", mode: "auto_edit", effort: "", created: now - 900, updated: now - 30, running: false, status: "", started: 0,
      items: early ? [] : [
        item("user", { text: "Add a dark mode, with a switch in the settings" }),
        item("assistant", { by: BY.opus, text: "Dark mode is in, with a switch in **Settings → Appearance**. It follows Windows until you choose." }),
        item("done", { seconds: 212 }),
        copyCard(view === "files" ? "ready" : view, view === "meets" ? { meets: ["src/App.tsx", "src/styles/theme.css"] } : {}),
      ] };
    if (early) Object.assign(chat, { project: WEATHER, copy: { state: view, error: view === "failed" ? "There isn't enough space on the disk." : "", offer: {}, open: [] }, queue: [{ id: "q-copy", text: "Add a dark mode, with a switch in the settings" }] });
    else madeCopy(chat, view === "files" ? { offer: { files: [".env", "config.local.json", "server.key"], packages: "npm ci" } } : {});
  }
  if (params.get("chat") === "demo-cloud") {
    const cloudView = params.get("cloud") || "ready";
    const waits = ["asks", "needs"].includes(cloudView);
    const cloudState = waits ? "running" : cloudView;
    const ended = cloudState !== "running";
    codoh.chats["demo-cloud"] = { id: "demo-cloud", title: "Move every page to the new router", title_by: "ai", folder: WEATHER, agent: "claude", account: "claude", model: "opus", mode: "ask", effort: "", where: "cloud", created: now - 2400, updated: now - 5,
      ...(cloudView === "asks" ? { agent: "antigravity", account: "gemini", model: "gemini-4-pro" } : {}),
      running: !ended, status: ended ? "" : waits ? "Waiting for you" : "Claude Code is working in the cloud", started: ended ? 0 : now - 640,
      items: [
        item("user", { text: "Move every page to the new router, and keep the old links working." }),
        item("cloud", { agent: cloudView === "asks" ? "antigravity" : "claude", state: cloudState, url: "https://claude.ai/code", needs: cloudView === "needs" ? "Claude Code waits for you on claude.ai. Choose which router version to use" : "", web: "https://github.com/you/weather", branch: "claude/codoh-3fa1c0-9be21", started: now - 640,
          commits: ended ? [{ sha: "a1b2c3d", title: "Redirect the old links" }, { sha: "b2c3d4e", title: "Move the pages to the new router" }] : [], stat: ended ? "14 files changed, 212 insertions(+), 180 deletions(-)" : "" }),
        ...(cloudView === "asks" ? [item("approval", { by: { agent: "antigravity", account: "gemini", model: "gemini-4-pro" }, tool: "Bash", kind_of: "command", title: "npm install react-router@7", detail: "", diff: "", description: "", input: {}, suggestions: [{ label: "Allow everything it asks for in this chat" }], state: "waiting" })] : []),
        ...(cloudView === "asked" ? [item("assistant", { by: BY.opus, text: "The new router is in. One thing is yours to decide before I go on." }), item("approval", { by: BY.opus, tool: "AskUserQuestion", kind_of: "question", title: "", by_text: true, state: "waiting", input: { questions: [{ question: "How long should the old links keep working?", header: "", multiSelect: false, options: [{ label: "For good (Recommended)", description: "They redirect" }, { label: "Until the next release", description: "" }] }] } })] : []),
        ...(ended && cloudView !== "asked" ? [item("assistant", { by: BY.opus, text: "Back from the cloud: 14 files changed, 212 insertions(+), 180 deletions(-).\n\n- Redirect the old links\n- Move the pages to the new router" }), item("done", { seconds: 1260 })] : []),
      ] };
  }
  // One task, several agents (?steps=planned|running|done|failed): a fourth chat with a run
  const stepsState = params.get("steps") || "";
  const M = {
    opus: { account: "claude", agent: "claude", model: "opus", name: "Opus 5.5" },
    gpt: { account: "chatgpt", agent: "codex", model: "gpt-6.2", name: "GPT-6.2 Sol" },
    sonnet: { account: "claude", agent: "claude", model: "sonnet", name: "Sonnet 5.5" },
  };
  const GOAL = "Plan how to make the hourly chart faster with Opus 5.5, then review the plan with GPT-6.2 Sol, then implement it with Sonnet 5.5";
  const runOf = (state) => {
    const st = { planned: ["waiting", "waiting", "waiting"], running: ["done", "done", "running"], done: ["done", "done", "done"], failed: ["done", "done", "failed"] }[state] || ["done", "done", "done"];
    return { goal: GOAL, state, current: state === "planned" ? 0 : 2, mode: "ask", steps: [
      { model: M.opus, asked: "Opus 5.5", kind: "plan", task: "Plan how to make the hourly chart faster", state: st[0], item: "s1" },
      { model: M.gpt, asked: "GPT-6.2 Sol", kind: "review", task: "Review the plan", state: st[1], item: "s2" },
      { model: M.sonnet, asked: "Sonnet 5.5", kind: "change", task: "Implement it", state: st[2], item: "s3", error: state === "failed" ? "Claude's limit is used up until 8:50 PM, and no other account is ready." : "" },
    ] };
  };
  if (stepsState) {
    const run = runOf(stepsState);
    const head = (id, n, m, kind, task, state, extra = {}) => ({ ...item("step", { n, of: 3, kind_of: kind, task, state, seconds: 0, summary: "", error: "", name: m.name, by: { agent: m.agent, account: m.account, model: m.model }, ...extra }), id });
    const under = (section, it) => ({ ...it, section });
    const items = [item("user", { text: GOAL }), { ...item("steps", { run }), id: "card" }];
    if (stepsState !== "planned") {
      items.push(
        head("s1", 1, M.opus, "plan", run.steps[0].task, "done", { seconds: 74, summary: "Opus 5.5 planned: 4 steps" }),
        under("s1", tool("read", "src/chart/HourlyChart.tsx")), under("s1", tool("search", "useMemo", { detail: "in src/chart" })),
        under("s1", tool("read", "src/chart/scale.ts")), under("s1", tool("command", "npm run bench -- chart", { detail: "Time the chart", output: "hourly chart: 182 ms per render" })),
        under("s1", item("assistant", { by: BY.opus, text: "The chart re-computes every point's scale on each render.\n\n1. Memoize `buildScale` on the hours and the width\n2. Draw the 168 points as one `<path>`, not 168 `<circle>`s\n3. Throttle the hover handler to one frame" })),
        head("s2", 2, M.gpt, "review", run.steps[1].task, "done", { seconds: 31, summary: "GPT-6.2 Sol reviewed: 2 steps" }),
        under("s2", tool("read", "src/chart/HourlyChart.tsx")), under("s2", tool("read", "src/chart/scale.ts")),
        under("s2", item("assistant", { by: BY.gpt, text: "The plan is sound. One catch: `buildScale` also depends on the unit (°C or °F), so memoize on that too." })),
        head("s3", 3, M.sonnet, "change", run.steps[2].task, stepsState === "done" ? "done" : stepsState, stepsState === "done" ? { seconds: 96, summary: "Sonnet 5.5 made the changes: 3 steps, 2 files" } : stepsState === "failed" ? { error: run.steps[2].error } : {}),
        under("s3", tool("edit", "src/chart/scale.ts", { diff: "--- a/src/chart/scale.ts\n+++ b/src/chart/scale.ts\n@@ -1,4 +1,6 @@\n-export function buildScale(hours, width) {\n+import { memo } from \"../util/memo\";\n+\n+export const buildScale = memo((hours, width, unit) => {" })),
        under("s3", tool("edit", "src/chart/HourlyChart.tsx")),
      );
      if (stepsState === "done") items.push(under("s3", tool("command", "npm run bench -- chart", { detail: "Time the chart", output: "hourly chart: 21 ms per render" })),
        under("s3", item("assistant", { by: { agent: "claude", account: "claude", model: "sonnet" }, text: "Done: the hourly chart renders in **21 ms** instead of 182 ms." })), item("done", { seconds: 201, steps: 3 }));
    }
    if (stepsState === "discuss" || stepsState === "talked") {  // story 174: two agents discuss, then one implements
      const talked = stepsState === "talked";
      const TOPIC = "Have Opus 5.5 and GPT-6.2 Sol agree on how to cache the forecast, then implement it with Sonnet 5.5";
      const talk = { model: M.opus, with: [M.opus, M.gpt], rounds: 3, asked: "", kind: "discuss", task: "Have Opus 5.5 and GPT-6.2 Sol agree on how to cache the forecast", state: talked ? "done" : "running", item: "t1" };
      const impl = { model: M.sonnet, asked: "Sonnet 5.5", kind: "change", task: "Implement it", state: talked ? "running" : "waiting", item: "t2" };
      const drun = { goal: TOPIC, state: "running", current: talked ? 1 : 0, mode: "ask", steps: [talk, impl] };
      const gptBy = BY.gpt;
      items.splice(0, items.length, item("user", { text: TOPIC }), { ...item("steps", { run: drun }), id: "card" },
        { ...item("step", { n: 1, of: 2, kind_of: "discuss", task: talk.task, state: talked ? "done" : "running", seconds: 142, summary: "Opus 5.5 & GPT-6.2 Sol agreed on a plan: 4 turns", error: "", name: "Opus 5.5 & GPT-6.2 Sol", round: 2, rounds: 3, speaker: "GPT-6.2 Sol", by: { agent: "claude", account: "claude", model: "opus" } }), id: "t1" },
        under("t1", tool("read", "src/api/forecast.ts")),
        under("t1", item("assistant", { by: BY.opus, text: "Cache each city's forecast in memory for **10 minutes**, keyed by the rounded coordinates, and refresh it in the background when it's older than 8." })),
        under("t1", item("assistant", { by: gptBy, text: "Agreed on the key and the 10 minutes. I'd change one thing: keep the cache in `localStorage` too, so a reload doesn't fetch again. And never serve an entry older than an hour, even offline." })),
        under("t1", item("user", { text: "Keep it simple: no service worker." })),
        under("t1", item("assistant", { by: BY.opus, text: "Revised: memory **and** `localStorage`, 10 minutes fresh, background refresh after 8, never older than an hour. No service worker." })),
        under("t1", item("note", { text: "Opus 5.5 agrees." })));
      if (talked) {
        items.push(under("t1", item("assistant", { by: gptBy, text: "That's it." })), under("t1", item("note", { text: "GPT-6.2 Sol agrees." })),
          (item("plan", { by: BY.opus, agreed: true, text: "1. Add `forecastCache` (memory + `localStorage`), keyed by coordinates rounded to 2 places\n2. Serve entries under 10 minutes old; refresh in the background after 8\n3. Drop entries older than an hour\n4. Tests for fresh, stale and expired entries" })),
          { ...item("step", { n: 2, of: 2, kind_of: "change", task: "Implement it", state: "running", seconds: 0, summary: "", error: "", name: "Sonnet 5.5", by: { agent: "claude", account: "claude", model: "sonnet" } }), id: "t2" },
          under("t2", tool("write", "src/api/forecastCache.ts", { status: "running" })));
      }
    }
    codoh.chats["demo-4"] = { id: "demo-4", title: "Make the hourly chart faster", folder: WEATHER, agent: "claude", account: "claude", model: "sonnet", mode: stepsState === "running" ? "ask" : "ask", effort: "", created: now - 600, updated: now, items, running: ["running", "discuss", "talked"].includes(stepsState), status: { running: "Editing src/chart/HourlyChart.tsx", discuss: "Writing", talked: "Writing src/api/forecastCache.ts" }[stepsState] || "", started: now - 40 };
  }
  // Names Codoh's AI gives in the demo: a few words, by what the message is about.
  const demoName = (text) => {
    const t = String(text || "").toLowerCase();
    if (/forecast|empty day/.test(t)) return "Fix empty days in the forecast";
    if (/dark|theme/.test(t)) return "Add a dark theme toggle";
    if (/test/.test(t)) return "Add tests for the day card";
    const words = t.replace(/[^\w\s]/g, " ").split(/\s+/).filter((w) => w.length > 2).slice(0, 4);
    const name = words.join(" ") || "Quick question";
    return name.charAt(0).toUpperCase() + name.slice(1);
  };
  // The demo's history (story 239): commits with branches and merges, drawn like gitgraph.py.
  const demoHistory = (op, args) => {
    const now = Date.now() / 1000;
    const H = (n) => (n * 2654435761 >>> 0).toString(16).padStart(8, "0") + "c0ffee" + String(n).padStart(4, "0");
    const raw = [
      [1, [2], "fix: an empty day shows a dash, not NaN", "Mohammed", 0.1, ["HEAD -> fix/forecast-nan"], true],
      [2, [3], "test: a day without any temperature", "Mohammed", 0.3, [], true],
      [3, [4, 20], "Merge branch 'main' into fix/forecast-nan", "Mohammed", 2, ["origin/fix/forecast-nan"]],
      [20, [21], "chore(release): 1.4.0", "Sara", 5, ["main", "origin/main", "tag: v1.4.0"]],
      [4, [5], "fix(forecast): spread the temperatures", "Mohammed", 6],
      [21, [22, 30], "Merge pull request #41 from feature/dark-mode", "Sara", 20],
      [30, [31], "feat(theme): follow the system's dark mode", "Lina", 24, ["feature/dark-mode"]],
      [5, [22], "refactor: one dailySummary for the cards", "Mohammed", 26],
      [31, [22], "feat(theme): a dark palette", "Lina", 30],
      [22, [23], "feat: weekly view with rain hours", "Sara", 48],
      [23, [24], "docs: how the forecast is built", "Sara", 70],
      [24, [25], "fix: rain under 0.2 mm isn't rain", "Mohammed", 96],
      [25, [26], "feat: hourly forecast from Open-Meteo", "Sara", 140],
      [26, [], "Initial commit", "Sara", 200, ["tag: v0.1.0"]],
    ];
    const commits = raw.map(([n, ps, subject, author, hours, refs = [], unpushed = false]) => ({
      hash: H(n), short: H(n).slice(0, 7), parents: ps.map(H), subject, author, email: "", time: now - hours * 3600, unpushed, unpulled: false, head: n === 1,
      refs: refs.map((r) => r.startsWith("HEAD -> ") ? { name: r.slice(8), kind: "head" } : r.startsWith("tag: ") ? { name: r.slice(5), kind: "tag" } : r.startsWith("origin/") ? { name: r, kind: "remote" } : { name: r, kind: "branch" }),
    }));
    if (op === "show") {
      const c = commits.find((x) => x.hash.startsWith(args.ref)) || commits[0];
      return { ok: true, ...c, committer: c.author, message: `${c.subject}${c.parents.length > 1 ? "" : "\n\nA day with no readings used to show NaN for its high and low. It's\nnull now, and the card shows a dash."}`,
        files: c.parents.length > 1 ? [] : [{ path: "src/forecast.ts", added: 5, removed: 2, state: "changed" }, { path: "src/components/DayCard.tsx", added: 3, removed: 1, state: "changed" }, { path: "src/forecast.test.ts", added: 24, removed: 0, state: "added" }] };
    }
    if (op === "commit_diff") return { ok: true, text: PATCH };
    // the lanes, as gitgraph.lanes does them
    const active = [], colour = []; let next = 0, width = 0;
    const free = () => { const i = active.indexOf(null); if (i >= 0) return i; active.push(null); colour.push(0); return active.length - 1; };
    for (const c of commits) {
      const mine = active.map((x, i) => (x === c.hash ? i : -1)).filter((i) => i >= 0);
      let lane = mine[0];
      if (lane === undefined) { lane = free(); colour[lane] = next++ % 8; }
      const col = colour[lane];
      const up = mine.map((i) => [i, colour[i]]);
      const through = active.map((x, i) => [x, i]).filter(([x]) => x && x !== c.hash).map(([, i]) => [i, colour[i]]);
      for (const i of mine) active[i] = null;
      const down = [];
      if (c.parents.length) {
        active[lane] = c.parents[0]; down.push([lane, col]);
        for (const ph of c.parents.slice(1)) {
          const w = active.indexOf(ph);
          if (w >= 0) down.push([w, colour[w]]);
          else { const k = free(); active[k] = ph; colour[k] = next++ % 8; down.push([k, colour[k]]); }
        }
      }
      while (active.length && active[active.length - 1] === null) { active.pop(); colour.pop(); }
      width = Math.max(width, lane + 1, ...[...up, ...down, ...through].map((x) => x[0] + 1));
      c.graph = { lane, colour: col, up, down, through };
    }
    const q = String(args.search || "").toLowerCase();
    const found = q ? commits.filter((c) => (c.subject + c.author + c.hash).toLowerCase().includes(q)) : commits;
    const skip = Number(args.skip || 0);
    return { ok: true, commits: skip ? [] : found, width, more: false, head: commits[0].hash, upstream: "origin/fix/forecast-nan" };
  };
  const lastOf = (c) => ([...(c.items || [])].reverse().find((i) => i.kind === "assistant" && i.text) || {}).text || "";
  // A cloud chat's task, as manager.summary() gives it (story 316): ?agent=codex|antigravity picks whose
  const CLOUD_TAKES = { claude: ["model", "effort", "mode"], codex: ["model"], antigravity: ["model", "effort", "mode"] };
  const cloudOf = (c) => {
    const card = (c.items || []).find((i) => i.kind === "cloud");
    if (c.where !== "cloud") return {};
    const out = { cloud_takes: CLOUD_TAKES[c.agent] || [] };
    if (card) out.cloud_task = { agent: card.agent, state: card.state, url: card.url, stoppable: card.agent === "antigravity", site: { claude: "claude.ai", codex: "ChatGPT", antigravity: "Antigravity" }[card.agent], takes: CLOUD_TAKES[card.agent] || [] };
    return out;
  };
  const projectOf = (c) => c.project || c.folder;
  const summaryOf = (c) => ({ goal: c.goal || null, agent_name: c.agent_name || null, muted: Boolean(c.muted), later_at: Math.min(...(c.later || []).filter((m) => !m.missed).map((m) => m.at), 1e12) % 1e12, archived: c.archived, last: lastOf(c).replace(/\s+/g, " ").slice(0, 160), id: c.id, title: c.title, title_by: c.title_by, folder: c.folder, project: c.project || null, agent: c.agent, account: c.account, model: c.model, mode: c.mode, effort: c.effort, where: c.where || "local", created: c.created, updated: c.updated, running: c.running, waiting: c.running && c.status === "Waiting for you", unread: Boolean(c.unread), ...(c.folder.startsWith("~") ? { machine: c.folder.slice(1, 9), offline: !pcOn } : {}), ...(c.moved ? { moved: c.moved } : {}), goes_on_at: c.goes_on_at || 0, ...cloudOf(c) });
  const touch = (c, it) => { codoh.rev += 1; it.rev = codoh.rev; return it; };
  const byOf = (c) => ({ agent: c.agent, account: c.account, model: c.model });
  // Story 240 in the demo: where a message written while it works goes.
  const demoRules = (text) => {
    const t = text.trim();
    if (/^(ok(ay)?|thanks?( you)?|thx|cool|nice|great|perfect|got it|looks good|lgtm|👍)[\s!.]*$/i.test(t)) return "noted";
    if (/^(stop|cancel)[\s!.]*$/i.test(t)) return "stop";
    if (/^(after (that|this)|when you'?re done|next\b|then,)/i.test(t)) return "after";
    if (/\?\s*$/.test(t)) return "side";
    return "steer";
  };
  function demoApply(chat, it, route, by) {
    it.route = route; it.route_by = by;
    const set = (state, reaction) => { it.state = state; it.reaction = reaction; touch(chat, it); };
    if (route === "noted") return set("noted", "👍");
    if (route === "after" || route === "stop") {
      set("queued", "🕒");
      const entry = { id: `q${++codoh.rev}`, text: it.text, route_by: by, now: route === "stop" };
      chat.queue = chat.queue || [];
      if (route === "stop") { chat.queue.unshift(entry); demoStop(chat); } else chat.queue.push(entry);
      return null;
    }
    if (route === "side") {
      set("answering", "💬");
      const card = item("side", { parent: it.id, state: "thinking", tier: "ai", by: {}, text: "" });
      chat.items.push(card);
      setTimeout(() => {
        card.text = "It's reading the hourly series now; the daily view is built from the same data, so nothing extra is fetched.";
        card.state = "done"; touch(chat, card); set("answered", "💬");
      }, 1400);
      return null;
    }
    if (chat.ask && chat.ask.state === "waiting") {
      (chat.ask.notes = chat.ask.notes || []).push(it.id); touch(chat, chat.ask); set("on_card", "⏸");
      return null;
    }
    set("pending", "👀");
    setTimeout(() => set("delivered", "👀"), 900);
    return null;
  }
  function demoSendNow(chat, text) {
    chat.items.push(item("user", { text }));
    chat.updated = Date.now() / 1000;
    demoReply(chat, text);
  }
  let demoCut = null;
  const DEMO_RUNS = [["dev", "vite"], ["build", "tsc && vite build"], ["test", "vitest run"], ["lint", "eslint src"]]
    .map(([name, about]) => ({ name, command: `npm run ${name}`, from: "package.json", about, key: `package.json:${name}` }));  // Edit from here's Undo (story 309)

  // How full a chat's context is (story 307): ?context=85 makes it nearly full
  const demoContext = (chat) => {
    if (!chat || !chat.items.length) return null;
    const pct = chat.compacted ? 3 : Number(params.get("context") || 0) || (chat.id === "demo-4" ? 38 : 12);
    const size = 1000000, used = Math.round(size * pct / 100);
    const fixed = { "System prompt": 3866, "System tools": 26797, "MCP tools": 6867, "Memory files": 2140, "Skills": 7085 };
    const rest = Math.max(0, used - Object.values(fixed).reduce((a, b) => a + b, 0));
    return { used, size, percent: pct, auto_at: 97, parts: [
      ...Object.entries(fixed).map(([name, tokens]) => ({ name, tokens, kind: "used" })),
      { name: "Messages", tokens: rest, kind: "used" }, { name: "Autocompact buffer", tokens: 33000, kind: "buffer" }] };
  };

  let demoPrompts = [
    { id: "p1", name: "Explain it simply", text: "Explain {what} as if I were new here, with one example.", project: "" },
    { id: "p2", name: "Review my changes", text: "Look through the changes I haven't committed yet. Tell me about bugs and unclear names, most important first. Don't change anything yet.", project: "" },
    { id: "p3", name: "New forecast source", text: "Add {source} as a forecast source, like the ones in src/sources.\nIts address: {address}\nWrite tests with a saved answer, never with the network.", project: WEATHER }];
  // The / menu's Claude Code commands and skills (story 306)
  const DEMO_COMMANDS = [
    { name: "init", about: "Initialize a new CLAUDE.md file with codebase documentation", hint: "", group: "Built in", insert: "/init " },
    { name: "review", about: "Review a pull request", hint: "[pr]", group: "Built in", insert: "/review " },
    { name: "security-review", about: "Complete a security review of the pending changes on the current branch", hint: "", group: "Built in", insert: "/security-review " },
    { name: "goal", about: "Set a goal: keep working until the condition is met", hint: "", group: "Built in", insert: "/goal " },
    { name: "release-notes-weather", about: "Write the release notes for the weather app from the merged pull requests.", hint: "[version]", group: "This project", insert: "/release-notes-weather " },
    { name: "commit-tidy", about: "Split the staged changes into small Conventional Commits.", hint: "", group: "Your skills", insert: "/commit-tidy " },
    { name: "pdf", about: "Read, merge, split or fill in PDF files.", hint: "", group: "Skills", insert: "/pdf " },
  ];

  function demoStop(chat) {
    chat.running = false; chat.status = "";
    if (chat.ask && chat.ask.state === "waiting") { chat.ask.state = "expired"; touch(chat, chat.ask); }
    const queue = chat.queue || [];
    for (const it of chat.items) if (it.kind === "user" && ["pending", "on_card", "deciding"].includes(it.state)) { it.state = "not_sent"; it.reaction = "✖"; touch(chat, it); }
    chat.items.push(item("note", { text: queue.length && !queue[0].now ? `Stopped. ${queue.length} waiting.` : "Stopped." }));
    if (queue.length && queue[0].now) { const next = queue.shift(); setTimeout(() => demoSendNow(chat, next.text), 50); return; }
    chat.paused = queue.length > 0;
  }
  function demoMockup() {  // the "mockup.png" the demo attached (story 248)
const days = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"].map((d, i) =>
  `<rect x="${40 + i * 80}" y="140" width="68" height="200" rx="12" fill="#334155"/>`
  + `<text x="${58 + i * 80}" y="180" font-family="Segoe UI" font-size="18" fill="#93c5fd">${d}</text>`
  + `<text x="${52 + i * 80}" y="300" font-family="Segoe UI" font-size="22" fill="#fbbf24">${12 + i}°</text>`).join("");
return `<svg xmlns="http://www.w3.org/2000/svg" width="640" height="400"><rect width="640" height="400" fill="#0f172a"/>`
  + `<rect x="40" y="40" width="560" height="70" rx="14" fill="#1e293b"/>`
  + `<text x="70" y="85" font-family="Segoe UI" font-size="26" fill="#e2e8f0">Weather · 7-day forecast</text>${days}</svg>`;
}

function demoRoute(chat, text, route) {
    if (route === "after") {
      (chat.queue = chat.queue || []).push({ id: `q${++codoh.rev}`, text, route_by: "user" });
      return { ok: true, queued: true };
    }
    const it = item("user", { text, route: route || "auto", route_by: route ? "user" : "auto" });
    chat.items.push(it);
    if (route) { demoApply(chat, it, route, "user"); return { ok: true, route, item: it.id }; }
    it.state = "deciding"; it.reaction = "…";
    setTimeout(() => demoApply(chat, it, demoRules(text), "auto"), 800);
    return { ok: true, route: "auto", item: it.id };
  }
  // A reply that streams in, with an approval for a change.
  function demoReply(chat, text) {
    if (demoRules(text) === "noted") {  // the agent's reaction is its whole reply
      const asked = chat.items.findLast((i) => i.kind === "user");
      chat.running = true; chat.status = "Thinking"; chat.started = Date.now() / 1000;
      setTimeout(() => {
        asked.react = /thank|great|perfect|nice/i.test(text) ? "❤️" : "👍"; asked.react_by = byOf(chat); touch(chat, asked);
        chat.items.push(item("done", { seconds: 2, reacted: true })); chat.running = false; chat.status = "";
      }, 900);
      return;
    }
    chat.running = true; chat.status = "Thinking"; chat.started = Date.now() / 1000;
    const ai = item("assistant", { by: byOf(chat), text: "" });
    const shot = /screenshot/i.test(text);  // an answer with a picture in it
    const words = (shot ? "Here's the week view as it is now:\n\n![The week view](docs/forecast.png)\n\nThe temperatures are above their days again, and a day without data shows a dash. Shall I put it in the README too?"
      : `Sure. I'll start by looking at where the settings live, then make the change.`).split(" ");
    let i = 0;
    const step = () => {
      if (!chat.running) return;
      if (i === 0) chat.items.push(ai);
      if (i < words.length) { ai.text += (i ? " " : "") + words[i++]; touch(chat, ai); chat.status = "Writing"; setTimeout(step, 70); return; }
      if (shot) { chat.running = false; chat.status = ""; chat.items.push(item("done", { seconds: 6 })); return; }
      const read = tool("read", "src/settings.ts", { status: "running" });
      chat.items.push(read); chat.status = "Reading src/settings.ts";
      setTimeout(() => {
        read.status = "done"; touch(chat, read);
        if (/project|portfolio/i.test(text)) {  // Claude asks which one
          const q = item("approval", { request_id: "q1", tool: "AskUserQuestion", kind_of: "question", title: "", detail: "", description: "", diff: "", suggestions: [], state: "waiting",
            input: { questions: [{ question: "Which project should I add to the portfolio?", header: "Project", multiSelect: false, options: [
              { label: "Abdoh (Recommended)", description: "The voice assistant in C:\\codex\\abdoh_the_assistant" },
              { label: "Q-Wordle", description: "The word game, last changed in October" },
              { label: "VoiceOasis", description: "The meditation app" }] }] } });
          chat.items.push(q); chat.status = "Waiting for you"; chat.ask = q;
          return;
        }
        const ask = item("approval", { request_id: "r1", tool: "Edit", kind_of: "edit", title: "src/settings.ts", detail: "", description: "", input: {},
          diff: "--- a/src/settings.ts\n+++ b/src/settings.ts\n@@ -4,6 +4,7 @@ export const defaults = {\n   units: \"metric\",\n   city: \"Berlin\",\n+  theme: \"system\",\n   refreshMinutes: 15,\n };",
          suggestions: [{ type: "setMode", mode: "acceptEdits", label: "Allow changes in this chat" }], state: "waiting" });
        chat.items.push(ask); chat.status = "Waiting for you"; chat.ask = ask;
      }, 900);
    };
    setTimeout(step, 400);
  }
  if (withPc) {  // chats of the other computer: like the first one, under that computer's mark
    const there = (id, title, ago, more = {}) => {
      codoh.chats[`${PC}${id}`] = { ...codoh.chats["demo-1"], id: `${PC}${id}`, title, folder: `${PC}D:\\work\\notes-api`, updated: now - ago, running: false, status: "", ...more };
    };
    there("demo-pc1", "Add full-text search", 200);
    there("demo-pc2", "Speed up the export", 90000, { items: [] });
    codoh.chats["demo-moved"] = { ...codoh.chats["demo-1"], id: "demo-moved", title: "Weekly summary mail", updated: now - 50000, moved: { to: "77c0d2e4", name: "Travel laptop", chat: "demo-lap" } };
  }
  if (empty) { codoh.folders = [NO_PROJECT]; codoh.chats = {}; }

  const phoneState = {
    available: true,
    enabled: false,
    running: false,
    port: 47821,
    https_port: 8443,
    phone_terminal: false,
    phones: [],
    tailscale: { installed: true, signed_in: true, shared: false, address: "https://laptop.tailnet.ts.net:8443" },
  };

  const demoEvents = [];  // what the real app sends (the update's download as it goes)
  const push = (kind, value) => demoEvents.push([kind, value]);
  const api = {
    async snapshot() {
      return { status: "idle", voice_notify: settings.voice_notify, theme: settings.theme, update: { state: "idle" }, download: { state: "idle" } };
    },
    async poll(wait) {  // as the app does: it waits until there's something
      for (const end = Date.now() + (wait || 0) * 1000; !demoEvents.length && Date.now() < end;) await new Promise((r) => setTimeout(r, 50));
      return demoEvents.splice(0);
    },
    async page_shown() {},
    async window_focused() {},
    async app_info() {
      return { app: "Codoh", version: settings.version, app_dir: settings.app_dir, theme: settings.theme, autostart: settings.autostart, frozen: false };
    },
    codoh_state: async () => ({
      folders: codoh.folders,
      chats: Object.values(codoh.chats).filter((c) => !c.archived).map(summaryOf).sort((a, b) => b.updated - a.updated),
      archived: Object.values(codoh.chats).filter((c) => c.archived).reduce((n, c) => ({ ...n, [projectOf(c)]: (n[projectOf(c)] || 0) + 1 }), {}),
      accounts: { claude: { ready: true, plan: "Claude Pro", why: "" }, chatgpt: { ready: true, plan: "Plus", why: "", setup: "ready" }, gemini: { ready: true, plan: "", why: "", setup: "ready" },
        openrouter: { ready: demoOpenRouter, plan: demoOpenRouter ? "your key" : "", why: demoOpenRouter ? "" : "Add an OpenRouter key in Settings → AI to use OpenRouter's models in Codoh.", setup: "ready" } },
      default_account: codoh.limited ? "chatgpt" : "claude",
      limited_until: codoh.limited ? now + 5400 : 0, limited_text: codoh.limited ? "until 8:50 PM" : "",
      usage_top: empty ? null : { account: "chatgpt", name: "ChatGPT", label: "5-hour", used: 0.91 },
      ...(withPc ? { machines: computers, machine_name: "Work laptop", auto_computers: settings.auto_computers } : {}),
    }),
    machines_state: async () => ({ ok: true, auto: settings.auto_computers, name: "Work laptop", needs: params.get("needs") || "", why: "", machines: computers }),
    machines_on: async () => ({ ok: true }),
    machines_find: async () => ({ ok: true, found: [
      ...computers.map((m) => ({ name: m.name, address: m.address, online: m.online, codoh: m.online, linked: true })),
      { name: "MacBook", address: "https://macbook.tail1234.ts.net:8443", online: true, codoh: true, linked: false },
      { name: "Living room PC", address: "https://living.tail1234.ts.net:8443", online: false, linked: false }] }),
    machines_code: async () => ({ ok: true, code: "K7MX-2Q9P", expires_in: 1800 }),
    machines_connect: async (address, code) => (code.trim().length < 8 ? { ok: false, error: "The code has 8 letters and digits, like K7MX-2Q9P." } : { ok: true, id: "0a0b0c0d", name: "MacBook" }),
    machines_forget: async (id) => { const i = computers.findIndex((m) => m.id === id); if (i >= 0) computers.splice(i, 1); return { ok: true }; },
    codoh_move_look: async (id) => ({ ok: true, git: true, running: codoh.chats[id].running, title: codoh.chats[id].title, private: [".env", "config/keys.json"], why_not: "", to_name: "Studio PC" }),
    codoh_move: async (id, to) => {
      const job = { id: `m${Date.now()}`, chat: id, to, to_name: to ? "Studio PC" : "Work laptop", state: "waiting", sent: 0, size: 48e6, error: "", new: "" };
      demoMoves.push(job);
      const step = () => {
        if (job.cancel) { job.state = "failed"; return; }
        if (job.state === "waiting") { if (!codoh.chats[id].running) job.state = "packing"; }
        else if (job.state === "packing") job.state = "sending";
        else if (job.sent < job.size) job.sent = Math.min(job.size, job.sent + 7e6);
        else if (job.state === "sending") job.state = "unpacking";
        else {
          const chat = codoh.chats[id], name = chat.folder.split("\\").pop();
          const folder = to ? `~${to}~C:\\Users\\you\\Codoh\\${name}` : WEATHER;
          delete codoh.chats[id];
          job.new = to ? `~${to}~${id}` : id.replace(/^~.{8}~/, "");
          codoh.chats[job.new] = { ...chat, id: job.new, folder };
          if (to && !codoh.folders.some((f) => f.path === folder)) codoh.folders.push({ path: folder, name, opened: now, exists: true, machine: to });
          job.state = "done";
          return;
        }
        setTimeout(step, 350);
      };
      setTimeout(step, 350);
      return { ok: true, move: job.id };
    },
    codoh_moving: async () => demoMoves.map((j) => ({ ...j })),
    codoh_move_cancel: async (move) => { const j = demoMoves.find((m) => m.id === move); if (j) j.cancel = true; return { ok: true }; },
    codoh_move_stay: async (id) => { delete codoh.chats[id].moved; return { ok: true }; },
    // Story 293: what each plan said about its usage
    codoh_usage: async () => {
      const t = Date.now() / 1000;
      const plans = empty ? [] : [
        { account: "claude", name: "Claude", plan: "Claude Pro", seen_at: t - 60, note: "", credits: null, limited_until: 0, checking: false,
          windows: [{ key: "five_hour", label: "5-hour", used: 0.42, resets_at: t + 7800, status: "allowed" },
            { key: "seven_day", label: "Weekly", used: 0.18, resets_at: t + 4 * 86400 + 3600, status: "allowed" }] },
        { account: "chatgpt", name: "ChatGPT", plan: "Plus", seen_at: t - 240, note: "", credits: null, limited_until: 0, checking: false,
          windows: [{ key: "primary", label: "5-hour", used: 0.91, resets_at: t + 2400, status: "allowed" },
            { key: "secondary", label: "Weekly", used: 0.37, resets_at: t + 2 * 86400, status: "allowed" }] },
        { account: "gemini", name: "Gemini", plan: "Google AI Pro", seen_at: Date.now() / 1000 - 30, note: "", credits: null, limited_until: 0, checking: false, windows: [
          { key: "gemini-weekly", label: "Gemini models · Weekly", used: 0.64, resets_at: Date.now() / 1000 + 2 * 86400, status: "allowed" },
          { key: "gemini-5h", label: "Gemini models · 5-hour", used: 0.21, resets_at: Date.now() / 1000 + 3 * 3600, status: "allowed" },
          { key: "3p-weekly", label: "Claude and GPT models · Weekly", used: 1, resets_at: Date.now() / 1000 + 5 * 86400, status: "rejected" },
          { key: "3p-5h", label: "Claude and GPT models · 5-hour", used: null, resets_at: 0, status: "off", note: "The weekly limit applies instead." }] },
        ...(demoOpenRouter ? [{ account: "openrouter", name: "OpenRouter", plan: "your key", seen_at: t - 30, note: "", credits: 4.2, limited_until: 0, checking: false, windows: [] }] : []),
      ];
      return { plans, top: empty ? null : { account: "chatgpt", name: "ChatGPT", label: "5-hour", used: 0.91 }, checking: false };
    },
    codoh_spending: async (start, end) => ({ ...window.CodohSpending.demo(empty, start, end), pay: { ...demoPay } }),
    codoh_plan_price: async (account, price) => { demoPay[account] = Number(price) || 0; return { ok: true }; },
    codoh_models: async () => ({ accounts: [
      { account: "claude", agent: "claude", name: "Claude", plan: "Claude Pro", ready: true, why: "", error: "", models: [
        { id: "default", name: "Default (recommended)", line: "Opus 5.5 · Best for everyday, complex tasks" },
        { id: "opus", name: "Opus 5.5", line: "For complex work and everyday tasks", efforts: ["low", "medium", "high", "xhigh", "max"] },
        { id: "sonnet", name: "Sonnet 5.5", line: "Most efficient for simpler tasks", efforts: ["low", "medium", "high", "max"] },
        { id: "fable", name: "Fable 5.2", line: "For your toughest challenges", efforts: ["low", "medium", "high", "xhigh", "max"] },
        { id: "haiku", name: "Haiku 5.5", line: "Fastest for quick answers", efforts: [] },
      ] },
      { account: "chatgpt", agent: "codex", name: "ChatGPT", plan: "Plus", ready: true, why: "", error: "", setup: "ready", models: [
        { id: "gpt-6.2", name: "GPT-6.2 Sol", line: "Smart and fast", efforts: ["minimal", "low", "medium", "high", "xhigh"] }, { id: "gpt-6.2-mini", name: "GPT-6.2 mini", line: "For quick jobs", efforts: ["low", "medium", "high"] }] },
      { account: "gemini", agent: "antigravity", name: "Gemini", plan: "", ready: true, why: "", error: "", setup: "ready", models: [
        // Antigravity lists each effort as a model ("Gemini Neon (Low)", "(High)", "(XHigh)"): Codoh folds them (story 292)
        { id: "gemini-neon-high", name: "Gemini Neon", line: "The smartest", efforts: ["low", "high", "xhigh"], default_effort: "high",
          variants: { low: "gemini-neon-low", high: "gemini-neon-high", xhigh: "gemini-neon-xhigh" }, ids: ["gemini-neon-low", "gemini-neon-high", "gemini-neon-xhigh"] },
        { id: "gemini-3.8-flash-high", name: "Gemini 3.8 Flash (High)", line: "Quick", efforts: [] }] },
      { account: "openrouter", agent: "opencode", name: "OpenRouter", plan: "", ready: demoOpenRouter, search: true, error: "",
        why: demoOpenRouter ? "" : "Add an OpenRouter key in Settings → AI to use OpenRouter's models in Codoh.", models: demoOpenRouter ? [
          { id: "anthropic/claude-sonnet-5.5", name: "Anthropic: Claude Sonnet 5.5", line: "$3 / $15 per million tokens", agent: "claude" },
          { id: "openai/gpt-6.2", name: "OpenAI: GPT-6.2", line: "$1.25 / $10 per million tokens", agent: "codex" },
          { id: "qwen/qwen4-coder", name: "Qwen: Qwen4 Coder", line: "$0.30 / $1.20 per million tokens", agent: "opencode" },
          { id: "z-ai/glm-5", name: "Z.ai: GLM 5", line: "$0.60 / $2.20 per million tokens", agent: "opencode" },
          { id: "moonshotai/kimi-k3", name: "MoonshotAI: Kimi K3", line: "$0.60 / $2.50 per million tokens", agent: "opencode" },
          { id: "deepseek/deepseek-v4", name: "DeepSeek: DeepSeek V4", line: "$0.27 / $1.10 per million tokens", agent: "opencode" }] : [] },
      ...(params.get("wb") === "agents" ? [{ account: "custom", agent: "custom", name: "Your own agents", plan: "", ready: true, why: "", error: "", models: demoTools.agents.map((a) => ({ id: a.id, name: a.name, line: [a.command, ...a.args].join(" ") })) }] : []),
    ] }),
    codoh_open_folder: async () => ({ ok: true, folder: codoh.folders[0], git: { branch: "main", changed: 2 } }),
    codoh_folder: async (path) => ({ ok: true, git: path === WEATHER ? { branch: "fix/forecast-nan", changed: demoGit.changed } : null }),
    // story 318A: the folder's git state; window.codohDemoCommit() commits "in a terminal"
    codoh_git_stamp: async () => ({ ok: true, stamp: `demo-${demoGit.stamp}`, seen: `${demoGit.edits}` }),
    codoh_forget_folder: async (path) => { codoh.folders = codoh.folders.filter((f) => f.path !== path); return { ok: true }; },
    codoh_undelete: async (id) => { if (!undos[id]) return { ok: false, error: "That can't be taken back any more." }; undos[id](); delete undos[id]; return { ok: true }; },
    codoh_trash: async () => ({ ok: true, days: 14, chats: trash.map((c) => ({ id: c.id, title: c.title, folder: projectOf(c), at: c.gone })) }),
    codoh_trash_restore: async (id) => { const c = trash.find((x) => x.id === id); trash = trash.filter((x) => x !== c); codoh.chats[id] = c; return { ok: true }; },
    codoh_trash_forget: async (id) => { trash = trash.filter((x) => x.id !== id); return { ok: true }; },
    codoh_remove_project: async (path) => {
      const folders = codoh.folders;
      const gone = Object.values(codoh.chats).filter((c) => projectOf(c) === path);
      for (const c of gone) delete codoh.chats[c.id];
      codoh.folders = codoh.folders.filter((f) => f.path !== path || f.general);
      return { ok: true, chats: gone.length, stopped: gone.filter((c) => c.running).length, undo: undoable(() => { codoh.folders = folders; for (const c of gone) codoh.chats[c.id] = c; }) };
    },
    codoh_project_defaults: async (path, chosen) => {
      const folder = codoh.folders.find((f) => f.path === path);
      if (Object.keys(chosen).length) folder.defaults = chosen; else delete folder.defaults;
      return { ok: true, defaults: chosen };
    },
    codoh_new_chat: async (folder, account, model, mode) => {
      const id = `demo-${Date.now()}`;
      const own = (codoh.folders.find((f) => f.path === folder) || {}).defaults || {};
      if (!account && own.account) { account = own.account; model = own.model; }
      mode = mode || own.mode;
      codoh.chats[id] = { id, title: "New chat", folder, agent: account === "chatgpt" ? "codex" : "claude", account: account || "claude", model: model || "", mode: mode || "ask", effort: own.effort || "", where: own.where || "local", created: Date.now() / 1000, updated: Date.now() / 1000, items: [], running: false, status: "" };
      return { ok: true, chat: summaryOf(codoh.chats[id]) };
    },
    codoh_chat: async (id, since, wait, seen) => {
      const chat = codoh.chats[id];
      if (!chat) return { ok: false, error: "That chat is gone." };
      const now = () => JSON.stringify([summaryOf(chat), chat.items.map((i) => i.rev), chat.running, chat.status, chat.queue, chat.paused, demoContext(chat)]);
      for (const end = Date.now() + (wait || 0) * 1000; now() === seen && Date.now() < end;) await new Promise((r) => setTimeout(r, 50));
      return { ok: true, mark: now(), chat: summaryOf(chat), rev: codoh.rev, items: chat.items.filter((i) => !since || i.rev > since).map((i) => ({ ...i })),
        running: chat.running, status: chat.status, seconds: chat.running ? Date.now() / 1000 - chat.started : 0, context: demoContext(chat),
        copy: chat.copy || null, later: chat.later || [], queued: (chat.queue || []).map((q) => q.text), queue_items: (chat.queue || []).map((q) => ({ attachments: [], target: null, ...q })), paused: Boolean(chat.paused && (chat.queue || []).length) };
    },
    codoh_send: async (id, text, attachments, target, route) => {
      const chat = codoh.chats[id];
      chat.archived = null;
      const said = text;
      const other = withPc && settings.auto_computers && chat.where === "auto" && !chat.items.length && /on studio pc/i.test(text) && computers[0];
      if (other) {
        chat.items.push(item("note", { text: `Codoh picked ${other.name} for this: you asked for it.` }), item("user", { text }));
        chat.title = "Release build";
        return { ok: true, queued: true, to_name: other.name, move: (await api.codoh_move(id, other.id)).move };
      }
      const at = /^\s*@(gpt|gpt-6\.2 sol|gpt-6\.2 mini|opus 5\.5|opus|sonnet 5\.5|sonnet|fable 5\.2|fable|haiku 5\.5|haiku)(?=\s|$)/i.exec(text);
      if (/^\s*@gpt(\s|$)/i.test(text)) {
        return { ok: false, error: "Which one: GPT-6.2 Sol (ChatGPT) or GPT-6.2 mini (ChatGPT)?", typed: "gpt", choices: [
          { account: "chatgpt", agent: "codex", model: "gpt-6.2", name: "GPT-6.2 Sol" }, { account: "chatgpt", agent: "codex", model: "gpt-6.2-mini", name: "GPT-6.2 mini" }] };
      }
      if (/^\s*@/.test(text) && !at) return { ok: false, error: `I don't know a model called ${text.trim().slice(1).split(" ")[0]}. Pick one from the list.`, typed: text.trim().slice(1).split(" ")[0] };
      if (chat.running) return demoRoute(chat, text, route || "");
      if (/^\/compact\b/.test(text.trim())) {  // story 307: the divider, and room again
        chat.items.push(item("user", { text: text.trim() }), item("note", { text: "Compacted: 410k → 31k", compacted: true }));
        chat.compacted = true;
        return { ok: true };
      }
      if (at) {
        const name = at[1].toLowerCase();
        const account = name.startsWith("gpt") ? "chatgpt" : "claude";
        const model = account === "chatgpt" ? (name.includes("mini") ? "gpt-6.2-mini" : "gpt-6.2") : name.split(" ")[0];
        if (account !== chat.account) chat.items.push(item("note", { text: `Now with ${account === "claude" ? "Claude" : "ChatGPT"}. It got a summary of this chat.` }));
        else if (model !== chat.model) chat.items.push(item("note", { text: `Now with ${at[1]}.` }));
        chat.account = account; chat.agent = account === "chatgpt" ? "codex" : "claude"; chat.model = model;
        text = text.slice(at[0].length).trim();
        if (!text) return { ok: true, chat: summaryOf(chat) };
      }
      chat.items.push(item("user", { text: said }));
      if (chat.title === "New chat") {
        // like Codoh: a quick name at once, then its AI names it (story 235)
        chat.title = text.replace(/^(hi|hey|hello)\b[\s,!]*/i, "").replace(/^(can you|could you|please)\b\s*/i, "").slice(0, 48);
        chat.title = chat.title.charAt(0).toUpperCase() + chat.title.slice(1);
        chat.title_by = "quick";
        setTimeout(() => { if (chat.title_by === "quick") { chat.title = demoName(text); chat.title_by = "ai"; chat.updated = Date.now() / 1000; } }, 2200);
      }
      chat.updated = Date.now() / 1000;
      demoReply(chat, text);
      return { ok: true };
    },
    codoh_stop: async (id) => { demoStop(codoh.chats[id]); return { ok: true }; },
    codoh_context: async (id) => ({ ok: true, context: demoContext(codoh.chats[id]), agent: "claude" }),
    codoh_skills: async () => ({ ok: true, agent: "claude", commands: { agent: "claude", known: true, loading: false, items: DEMO_COMMANDS },
      places: [{ scope: "project", path: "C:\\Users\\sam\\code\\weather-app\\.claude\\skills", exists: true },
        { scope: "user", path: "C:\\Users\\sam\\.claude\\skills", exists: true }],
      files: [{ name: "release-notes-weather", about: "Write the release notes for the weather app.", scope: "project", path: "C:\\Users\\sam\\code\\weather-app\\.claude\\skills\\release-notes-weather\\SKILL.md" },
        { name: "commit-tidy", about: "Split the staged changes into small Conventional Commits.", scope: "user", path: "C:\\Users\\sam\\.claude\\skills\\commit-tidy\\SKILL.md" }] }),
    codoh_add_skill: async (id, name, useWhen, scope) => (/^[a-z0-9-]+$/.test(name) && useWhen
      ? { ok: true, path: "src/long.ts" } : { ok: false, error: "A skill's name is small letters, digits and dashes, like review-api." }),
    codoh_rewind_preview: async () => ({ ok: true, can_files: true, files: ["src/chart/HourlyChart.tsx", "src/api/forecastCache.ts"], others: [{ path: "src/styles/theme.css", why: "later" }, { path: "src/App.tsx", why: "unsure" }] }),
    codoh_rewind: async (id, itemId) => {
      const chat = codoh.chats[id];
      const at = chat.items.findIndex((i) => i.id === itemId);
      demoCut = { id, items: chat.items.splice(at) };
      return { ok: true, text: demoCut.items[0].text, undo: "u1", files: ["src/chart/HourlyChart.tsx"], attachments: [] };
    },
    codoh_rewind_undo: async (id) => {
      if (demoCut && demoCut.id === id) { codoh.chats[id].items.push(...demoCut.items); demoCut = null; }
      return { ok: true };
    },
    codoh_fork: async (id, itemId) => {
      const chat = codoh.chats[id];
      const at = itemId ? chat.items.findIndex((i) => i.id === itemId) : chat.items.length - 1;
      let end = chat.items.findIndex((i, n) => n > at && i.kind === "user");
      if (end < 0) end = chat.items.length;
      while (end > 0 && chat.items[end - 1].kind === "note") end -= 1;
      const fork = { ...chat, id: `demo-fork-${Object.keys(codoh.chats).length}`, title: `Fork of ${chat.title}`, title_by: "fork", updated: Date.now() / 1000, running: false,
        items: [...chat.items.slice(0, end), item("note", { text: `Forked from “${chat.title}”. What follows happens only here.` })] };
      codoh.chats[fork.id] = fork;
      return { ok: true, chat: summaryOf(fork) };
    },
    codoh_copy_start: async (id) => {
      const chat = codoh.chats[id];
      chat.project = chat.folder;
      chat.copy = { state: "making", error: "", offer: {}, open: [] };
      setTimeout(() => { madeCopy(chat, { offer: { files: [".env", "config.local.json", "server.key"], packages: "npm ci" } }); chat.updated = Date.now() / 1000; }, 1500);
      return { ok: true, chat: summaryOf(chat) };
    },
    codoh_copy_fork: async (id) => {
      const made = await api.codoh_fork(id, "");
      await api.codoh_copy_start(made.chat.id);
      return made;
    },
    codoh_copy_do: async (id, action, value) => {
      const chat = codoh.chats[id], card = [...chat.items].reverse().find((i) => i.kind === "copy" && i.state !== "old");
      const next = (state, more) => { if (card) touch(chat, Object.assign(card, { state: "old" })); chat.items.push(touch(chat, copyCard(state, more))); };
      if (action === "bring" && card && card.state === "meets") return { ok: false, meets: card.meets, error: "You changed the same places in your project, so nothing was put in. The chat can sort it out." };
      if (action === "bring") { next("brought"); return { ok: true, files: 6 }; }
      if (action === "undo") { next("ready"); return { ok: true }; }
      if (action === "sort") { if (card) touch(chat, Object.assign(card, { state: "old" })); chat.items.push(item("user", { text: "My project changed in the same places as your work, so I merged it into your copy. Please sort these out." })); demoReply(chat, "sort"); return { ok: true, sorting: 2 }; }
      if (action === "look") return { ok: true, files: 6, names: COPY_FILES, view: "demo" };
      if (action === "throw" && !value && card && card.state !== "brought") return { ok: false, unsaved: 6, names: COPY_FILES, error: "Its work isn't in your project yet." };
      if (action === "throw" || action === "here") {
        if (card) touch(chat, Object.assign(card, { state: "old" }));
        Object.assign(chat, { folder: chat.project, project: null, copy: null, queue: [] });
        if (action === "throw") chat.items.push(item("note", { text: "Its own copy is gone. This chat goes on in your project." }));
        return { ok: true, chat: summaryOf(chat) };
      }
      const offer = { ...chat.copy.offer };
      delete offer[action === "files" ? "files" : action === "install" ? "packages" : value];
      chat.copy = { ...chat.copy, offer };
      return action === "install" ? { ok: true, term_id: "t1" } : { ok: true, files: 3 };
    },
    codoh_copies: async () => ({ ok: true, copies: demoCopies }),
    codoh_copies_remove: async (id, unsaved) => {
      if (!unsaved && id === "c1") return { ok: false, unsaved: 6, error: "Its work isn't in your project yet." };
      demoCopies = demoCopies.filter((c) => c.chat !== id);
      return { ok: true };
    },
    codoh_clear: async (id) => {
      const chat = codoh.chats[id];
      if (chat) chat.items.push(item("note", { text: "A fresh start: Claude doesn't see the messages above any more (/clear)." }));
      return { ok: true };
    },
    codoh_prompts: async () => demoPrompts.map((p) => ({ ...p })),
    codoh_prompt_save: async (p) => {
      if (!p.text.trim()) return { ok: false, error: "Write what the prompt says first." };
      const prompt = { ...p, id: p.id || `p${Date.now()}`, name: p.name.trim() || p.text.trim().split(/\s+/).slice(0, 5).join(" ") };
      demoPrompts = [...demoPrompts.filter((x) => x.id !== prompt.id), prompt].sort((a, b) => a.name.localeCompare(b.name));
      return { ok: true, prompt, prompts: demoPrompts };
    },
    codoh_prompt_delete: async (id) => {
      const had = demoPrompts;
      demoPrompts = demoPrompts.filter((p) => p.id !== id);
      return { ok: true, prompts: demoPrompts, undo: undoable(() => { demoPrompts = had; }) };
    },
    codoh_commands: async () => ({ agent: "claude", known: true, loading: false, items: DEMO_COMMANDS }),
    codoh_answer: async (id, itemId, decision, answers) => {
      const chat = codoh.chats[id];
      const ask = chat.items.find((i) => i.id === itemId);
      ask.state = decision === "deny" ? "denied" : decision === "always" ? "always" : "allowed";
      touch(chat, ask);
      if (ask.tool === "AskUserQuestion") {
        ask.answers = answers || {};
        const picked = Object.values(ask.answers)[0] || "";
        chat.items.push(item("assistant", { by: byOf(chat), text: decision === "deny" ? "Okay, I'll pick the newest one myself." : `Got it: **${picked}**. Adding it now, the same way as the others.` }));
        chat.running = false; chat.status = "";
        return { ok: true };
      }
      if (decision !== "deny") {
        chat.status = "Editing src/settings.ts";
        setTimeout(() => {
          chat.items.push(tool("edit", "src/settings.ts", { diff: ask.diff }));
          chat.items.push(item("assistant", { by: byOf(chat), text: "Added a `theme` setting (`system`, `light` or `dark`). The toggle in the header switches it." }));
          chat.items.push(item("done", { seconds: 12 }));
          chat.running = false; chat.status = "";
        }, 700);
      } else {
        chat.items.push(item("assistant", { by: byOf(chat), text: "Okay, I left `settings.ts` as it is. How would you like the theme stored?" }));
        chat.running = false; chat.status = "";
      }
      return { ok: true };
    },
    codoh_configure: async (id, changes) => {
      const chat = codoh.chats[id];
      if (changes.model !== undefined) {
        const text = String(changes.model);
        const [account, model] = text.includes(":") ? [text.slice(0, text.indexOf(":")), text.slice(text.indexOf(":") + 1)] : [chat.account, text];
        const runner = account === "openrouter" ? ({ anthropic: "claude", openai: "codex" }[model.split("/")[0]] || "opencode")
          : { chatgpt: "codex", gemini: "antigravity" }[account] || "claude";
        const names = { claude: "Claude", chatgpt: "ChatGPT", gemini: "Gemini", openrouter: `${model} in ${{ claude: "Claude Code", codex: "Codex", opencode: "OpenCode" }[runner]}` };
        if (account !== chat.account || runner !== chat.agent) chat.items.push(item("note", { text: `Now with ${names[account]}. It got a summary of this chat.` }));
        chat.account = account; chat.agent = runner; chat.model = model;
      }
      if (changes.agent) {
        if (chat.account !== "openrouter") return { ok: false, error: "Only OpenRouter's models can run in another agent." };
        chat.agent = changes.agent;
        chat.items.push(item("note", { text: `Now with ${chat.model} in ${{ claude: "Claude Code", codex: "Codex", opencode: "OpenCode" }[changes.agent]}.` }));
      }
      if (changes.mode) chat.mode = changes.mode;
      if (changes.effort !== undefined) chat.effort = changes.effort;
      if (changes.where !== undefined) chat.where = changes.where;
      return { ok: true, chat: summaryOf(chat) };
    },
    codoh_where: async (id) => ({ where: codoh.chats[id].where || "local", copy_why_not: "", why_not: "", agent: "claude", setup: "Sign in there once, and install Claude's app on GitHub (github.com/apps/claude)." }),
    codoh_where_hint: async (id, text) => (/migrate|every (page|file)|whole project/i.test(text) ? { where: "cloud", reason: "This looks like a long job: in the cloud it goes on without your computer." } : {}),
    codoh_cloud: async (id, what) => {
      const card = codoh.chats[id].items.find((i) => i.kind === "cloud");
      if (card) { card.state = what === "done" ? "done" : "brought"; touch(codoh.chats[id], card); }
      return { ok: true };
    },
    codoh_cloud_setup: async () => ({ ok: true }),
    codoh_cloud_agents: async () => [
      { agent: "claude", name: "Claude Code", ready: true, why: "", setup: "Each new project needs Claude's app on GitHub (github.com/apps/claude)." },
      { agent: "codex", name: "Codex", ready: false, why: "", setup: "Connect GitHub there once and make an environment." },
      { agent: "antigravity", name: "Antigravity", ready: false, why: "Antigravity isn't installed.", setup: "Opens Antigravity in a window: finish its first questions and sign in." },
    ],
    codoh_steps_edit: async (id, n, changes) => {
      const card = codoh.chats[id].items.find((i) => i.kind === "steps");
      const step = card.run.steps[n];
      if (changes.task) step.task = changes.task;
      if (changes.effort !== undefined) ((step.with || [])[changes.member] || step).effort = changes.effort;
      if (changes.kind) step.kind = changes.kind;
      if (changes.model) { const [account, model] = changes.model.split(":"); step.model = Object.values(M).find((m) => m.account === account && m.model === model) || { account, agent: account === "chatgpt" ? "codex" : "claude", model, name: model }; }
      if (changes.remove) card.run.steps.splice(n, 1);
      touch(codoh.chats[id], card);
      return { ok: true };
    },
    codoh_steps_action: async (id, action) => {
      const card = codoh.chats[id].items.find((i) => i.kind === "steps");
      card.run.state = { run: "running", cancel: "cancelled", stop: "stopped", retry: "running", skip: "running" }[action] || card.run.state;
      touch(codoh.chats[id], card);
      return { ok: true };
    },
    codoh_steps_at_once: async (on) => { settings.steps_at_once = Boolean(on); return { ok: true, settings }; },
    codoh_rename: async (id, title) => { codoh.chats[id].title = title.trim(); codoh.chats[id].title_by = "user"; return { ok: true }; },
    codoh_name_with_ai: async (id) => {
      await new Promise((r) => setTimeout(r, 900));
      const chat = codoh.chats[id];
      const first = (chat.items.find((i) => i.kind === "user") || {}).text || "";
      chat.title = demoName(first); chat.title_by = "ai";
      return { ok: true, title: chat.title };
    },
    codoh_later_times: async () => ({ ok: true, reset: codoh.limited ? now + 5400 : 0 }),
    codoh_send_later: async (id, text, at, files) => {
      const chat = codoh.chats[id];
      chat.later = [...(chat.later || []), { id: `l${codoh.rev += 1}`, at, text, files: (files || []).length, sleeps: at - now > 1800 }].sort((a, b) => a.at - b.at);
      return { ok: true };
    },
    codoh_later_do: async (id, entry, op, value) => {
      const chat = codoh.chats[id], m = (chat.later || []).find((x) => x.id === entry), kept = chat.later;
      if (!m) return { ok: false, error: "That one was sent already." };
      if (op === "now" || op === "drop") chat.later = kept.filter((x) => x !== m); else m[op] = value;
      if (op === "at") m.missed = false;
      if (op === "now") return api.codoh_send(id, m.text, []);
      return { ok: true, ...(op === "drop" ? { undo: undoable(() => { chat.later = kept; }) } : {}) };
    },
    codoh_export: async (id, kind) => ({ ok: true, path: `C:\\Users\\you\\Documents\\${codoh.chats[id].title}.${kind}` }),
    codoh_export_text: async (id) => ({ ok: true, text: `# ${codoh.chats[id].title}\n` }),
    codoh_showing: async () => {},
    codoh_ahead: async () => {},
    codoh_mute: async (id, on = true) => { codoh.chats[id].muted = on; return { ok: true }; },
    codoh_archive: async (id, on = true) => {
      const chat = codoh.chats[id];
      if (on && chat.running) return { ok: false, error: "It's working: stop it first." };
      chat.archived = on ? now : null;
      return { ok: true };
    },
    codoh_archived: async (machine = "") => ({ ok: true, chats: Object.values(codoh.chats).filter((c) => c.archived && (window.CodohMachines.idOf(c.id) || "") === machine).map(summaryOf) }),
    codoh_archive_older: async (folder, days, doIt) => {
      const old = Object.values(codoh.chats).filter((c) => projectOf(c) === folder && !c.archived && !c.running && c.updated < now - days * 86400);
      if (!doIt) return { ok: true, count: old.length };
      for (const c of old) c.archived = now;
      return { ok: true, count: old.length, undo: undoable(() => { for (const c of old) c.archived = null; }) };
    },
    codoh_delete: async (id) => {
      const chat = codoh.chats[id];
      delete codoh.chats[id];
      if (!chat || (!chat.items.length && chat.title === "New chat")) return { ok: true, undo: "" };
      chat.gone = Date.now() / 1000;
      trash = [chat, ...trash];
      return { ok: true, undo: undoable(() => { trash = trash.filter((c) => c !== chat); codoh.chats[id] = chat; }) };
    },
    codoh_changes: async (folder, repo = "") => ({ ok: true, repos: [{ rel: "", name: "weather-app", branch: "fix/forecast-nan", changed: 4 }], active_repo: repo || "" }),
    codoh_git: async (folder, repo, op, args = {}) => {
      // a little repository the operations change (story 238)
      const g = codoh.scm || (codoh.scm = {
        branch: "fix/forecast-nan", upstream: "origin/fix/forecast-nan", ahead: 2, behind: 1, detached: false,
        staged: [{ path: "src/forecast.test.ts", state: "added", code: "A", added: 24, removed: 0, orig: "" }],
        unstaged: [{ path: "src/forecast.ts", state: "changed", code: "M", added: 5, removed: 2, orig: "" },
          { path: "src/components/DayCard.tsx", state: "changed", code: "M", added: 3, removed: 1, orig: "" }],
        untracked: [{ path: "docs/forecast.md", state: "new", code: "U", added: 18, removed: 0 }],
        conflicts: [], remotes: ["origin"], state: "", has_commits: true, ...(params.get("change") === "picture" ? {  // ?change=picture: a changed one
          unstaged: [{ path: "docs/forecast.png", state: "changed", code: "M", added: 0, removed: 0, orig: "" }], untracked: [{ path: "docs/new.png", state: "new", code: "U", added: 0, removed: 0 }] } : {}),
        stashes: [{ ref: "stash@{0}", message: "On main: try a weekly view", time: Date.now() / 1000 - 86400 * 3 }],
        branches: ["fix/forecast-nan", "main", "feature/dark-mode"], kept: {},
        ...(params.get("change") === "many" ? {  // ?change=many: enough of both to search
          unstaged: ["api/forecastCache", "api/stations", "chart/HourlyChart", "chart/DayView", "chart/WeekView", "forecast", "units", "App"].map((n) => ({ path: `src/${n}.ts`, state: "changed", code: "M", added: 4, removed: 1, orig: "" })),
          branches: ["fix/forecast-nan", "main", "feature/dark-mode", ...["rain-radar", "week-view", "units", "alerts", "offline", "wind", "widgets", "stations"].map((n) => `feature/${n}`)] } : {}),
      });
      const out = () => ({ ok: true, ...g, seen: `${demoGit.edits}`, staged_total: g.staged.length, unstaged_total: g.unstaged.length, untracked_total: g.untracked.length, conflicts_total: g.conflicts.length, changed: g.staged.length + g.unstaged.length + g.untracked.length + g.conflicts.length });
      const take = (list, paths) => { const keep = []; const took = []; for (const f of list) (paths.includes(f.path) ? took : keep).push(f); list.splice(0, list.length, ...keep); return took; };
      const paths = args.all ? null : (args.paths || []);
      const pick = (list) => take(list, paths || list.map((f) => f.path));
      if (op === "status") return out();
      if (op === "log" || op === "show" || op === "commit_diff") return demoHistory(op, args);
      if (op === "stage") { for (const f of [...pick(g.unstaged), ...pick(g.untracked)]) if (!g.staged.some((x) => x.path === f.path)) g.staged.push({ ...f, state: f.state === "new" ? "added" : f.state, code: f.state === "new" ? "A" : f.code }); return { ok: true }; }
      if (op === "unstage") { for (const f of pick(g.staged)) (f.code === "A" ? g.untracked : g.unstaged).push({ ...f, state: f.code === "A" ? "new" : f.state }); return { ok: true }; }
      if (op === "discard") { const gone = [...pick(g.unstaged), ...pick(g.untracked)]; const key = `d${Date.now()}`; g.kept[key] = gone; return { ok: true, count: gone.length, undo: key }; }
      if (op === "undo_discard") { for (const f of g.kept[args.key] || []) (f.state === "new" ? g.untracked : g.unstaged).push(f); delete g.kept[args.key]; return { ok: true }; }
      if (op === "picture") {
        const url = (svg) => "data:image/svg+xml;utf8," + encodeURIComponent(svg);
        return { ok: true, before: /new/.test(args.path) ? null : { url: url(FORECAST_PNG.replace("21°", "NaN°")), size: 181200 }, now: { url: url(FORECAST_PNG), size: 184320 } };
      }
      if (op === "diff" && /png$/.test(args.path)) return { ok: true, path: args.path, staged: !!args.staged, text: `Binary files a/${args.path} and b/${args.path} differ` };
      if (op === "diff") return { ok: true, path: args.path, staged: !!args.staged, text: PATCH + "\n@@ -40,6 +43,8 @@ export function weekly(days: Day[]) {\n   const out = [];\n   for (const d of days) {\n+    if (d.high === null) continue;\n+    // a day without data stays out of the week's range\n     out.push(d);\n   }\n   return out;\n", hunks: 2 };
      if (op.startsWith("hunk_")) return { ok: true, undo: op === "hunk_discard" ? "h1" : "" };
      if (op === "ai_message") { await new Promise((r) => setTimeout(r, 1200)); return { ok: true, message: "fix(forecast): show empty days instead of NaN\n\nA day without readings gets null highs and lows, and the day card\nshows a dash for them." }; }
      if (op === "commit") { if (!g.staged.length && !args.all && !args.amend) return { ok: false, error: "nothing to commit", hint: "Stage a change first.", code: "empty" }; const n = (args.all ? [...pick(g.staged), ...pick(g.unstaged), ...pick(g.untracked)] : pick(g.staged)).length; if (!args.amend) g.ahead += 1; return { ok: true, commit: "4f9c2ab", subject: (args.message || "").split("\n")[0], files: n }; }
      if (op === "push") { if (g.behind) return { ok: false, error: " ! [rejected]        fix/forecast-nan -> fix/forecast-nan (fetch first)\nerror: failed to push some refs", hint: "Pull first, then push.", code: "behind" }; g.ahead = 0; return { ok: true, published: false, branch: g.branch }; }
      if (op === "pull") { g.behind = 0; return { ok: true }; }
      if (op === "fetch") return { ok: true };
      if (op === "branches") return { ok: true, local: g.branches.map((name, i) => ({ name, current: name === g.branch, upstream: `origin/${name}`, time: Date.now() / 1000 - i * 7200, commit: "4f9c2ab", subject: ["Fix NaN on empty days", "Release 1.4", "Dark mode: first try"][i] || "" })), remote: [{ name: "origin/release/1.5", tracked: false, time: Date.now() / 1000 - 3600, commit: "77aa0c1", subject: "Prepare 1.5" }] };
      if (op === "switch" || op === "create_branch") { const name = String(args.name || "").replace(/^origin\//, ""); if (!g.branches.includes(name)) g.branches.push(name); g.branch = name; return { ok: true, branch: name }; }
      if (op === "delete_branch") { g.branches = g.branches.filter((b) => b !== args.name); return { ok: true }; }
      if (op === "stash") { g.stashes.unshift({ ref: "stash@{0}", message: `On ${g.branch}: ${args.message || "WIP"}`, time: Date.now() / 1000 }); pick(g.unstaged); pick(g.untracked); return { ok: true }; }
      if (op === "stash_drop" || op === "stash_pop") { g.stashes.splice(Number(args.index), 1); return { ok: true }; }
      return { ok: true };
    },
    codoh_diff: async (folder, path) => ({ ok: true, diff: /png$/.test(path) ? `Binary files /dev/null and b/${path} differ` : path.endsWith("test.ts")
      ? "--- /dev/null\n+++ b/src/forecast.test.ts\n@@ -0,0 +1,8 @@\n+import { dailySummary } from \"./forecast\";\n+\n+describe(\"dailySummary\", () => {\n+  it(\"copes with a day without data\", () => {\n+    expect(dailySummary([])).toEqual({ high: null, low: null, rain: 0 });\n+  });\n+});\n+"
      : PATCH }),
    codoh_tree: async (folder, rel = "") => {
      if (!rel) return { ok: true, path: "", entries: [
        { name: "docs", path: "docs", kind: "dir", state: "" },
        { name: "src", path: "src", kind: "dir", state: "changed" },
        { name: "package.json", path: "package.json", kind: "file", size: 612, state: "" },
        { name: "README.md", path: "README.md", kind: "file", size: 1240, state: "" },
      ] };
      if (rel === "src") return { ok: true, path: "src", entries: [
        { name: "forecast.ts", path: "src/forecast.ts", kind: "file", size: 1120, state: "changed" },
        { name: "forecast.test.ts", path: "src/forecast.test.ts", kind: "file", size: 420, state: "new" },
      ] };
      if (rel === "docs") return { ok: true, path: "docs", entries: [
        { name: "forecast.png", path: "docs/forecast.png", kind: "file", size: 184320, state: "" },
      ] };
      return { ok: true, path: rel, entries: [] };
    },
    codoh_paths: async () => ({
      ok: true,
      folders: ["src/", "src/components/", "src/lib/", "tests/", "docs/", "public/"],
      files: ["README.md", "package.json", "tsconfig.json", "vite.config.ts", "src/forecast.ts", "src/forecast.test.ts",
        "src/main.ts", "src/components/DayCard.tsx", "src/components/WeekView.tsx", "src/components/Header.tsx",
        "src/lib/units.ts", "src/lib/fetchWeather.ts", "tests/daycard.test.tsx", "docs/architecture.md", "public/icon.svg"],
      states: { "src/forecast.ts": "changed", "src/forecast.test.ts": "new" },
    }),
    codoh_tree_many: async (folder, rels = [""]) => {
      const dirs = {};
      for (const rel of rels) dirs[rel] = await api.codoh_tree(folder, rel);
      return { ok: true, dirs };
    },
    codoh_tree_stamps: async (folder, rels = [""], file = "") => ({ ok: true, dirs: Object.fromEntries(rels.map((r) => [r, "demo"])), file: file ? "demo" : "" }),
    codoh_search: async (typed, before, machine = "") => {
      const words = typed.toLowerCase().split(/\s+/).filter(Boolean), chats = [];
      await new Promise((r) => setTimeout(r, machine ? 400 : 60));
      for (const c of Object.values(codoh.chats).filter((x) => (window.CodohMachines.idOf(x.id) || "") === machine).sort((a, b) => b.updated - a.updated)) {
        const hits = c.items.filter((i) => ["user", "assistant"].includes(i.kind) && words.every((w) => String(i.text).toLowerCase().includes(w))).reverse().slice(0, 3)
          .map((i) => { const at = Math.max(0, i.text.toLowerCase().indexOf(words[0]) - 50); return { item: i.id, kind: i.kind, text: `${at ? "…" : ""}${i.text.slice(at, at + 170).replace(/\*\*|`|#{1,6} /g, "").replace(/\s+/g, " ")}` }; });
        if (hits.length) chats.push({ chat: c.id, title: c.title, folder: projectOf(c), agent: c.agent, updated: c.updated, hits, archived: Boolean(c.archived) });
      }
      return { ok: true, chats, older: 0 };
    },
    codoh_search_text: async (folder, typed) => {
      const files = ["src/forecast.ts", "README.md"], lines = [];
      for (const path of files) {
        const got = path === "README.md" ? (await api.codoh_read_doc(folder, path)).text.split("\n") : (await api.codoh_read_file(folder, path)).lines;
        got.forEach((text, i) => { if (text.toLowerCase().includes(typed.toLowerCase())) lines.push({ path, line: i + 1, text: text.trim() }); });
      }
      return { ok: true, lines, more: false };
    },
    codoh_find_files: async (folder, query = "") => ({
      ok: true, query,
      files: [
        { name: "forecast.ts", path: "src/forecast.ts", kind: "file", state: "changed" },
        { name: "forecast.test.ts", path: "src/forecast.test.ts", kind: "file", state: "new" },
        { name: "package.json", path: "package.json", kind: "file", state: "" },
        { name: "README.md", path: "README.md", kind: "file", state: "" },
      ].filter((f) => !query || f.path.toLowerCase().includes(query.toLowerCase())),
    }),
    codoh_read_doc: async (folder, path) => ({ ok: true, path, truncated: false,
      text: path.toLowerCase().endsWith("readme.md") ? "# Weather app\n\n![Weather app icon](public/icon.svg) A small forecast for the next **seven days**, with hourly rain.\n\n## Getting started\n\n1. Install the packages\n   - `npm install`\n   - copy `.env.example` to `.env`\n2. Start it with `npm run dev`\n3. Open <http://localhost:5173> \u2014 see [the architecture](docs/architecture.md) for more.\n\n## How a day is summed up\n\n```mermaid\nflowchart LR\n  A[Hourly data] --> B{Any temperatures?}\n  B -- yes --> C[High and low]\n  B -- no --> D[Empty day card]\n```\n\nThe daily mean is $\\bar{t} = \\frac{1}{n}\\sum_{i=1}^{n} t_i$ over the hours that have a reading.\n\n| Field | Type | Empty day |\n|:------|:-----|----------:|\n| `high` | number | `null` |\n| `low` | number | `null` |\n| `rain` | hours | `0` |\n\n## To do\n\n- [x] Show empty days\n- [ ] Add a dark theme toggle\n- [ ] Weekly view\n\n> Data comes from Open-Meteo; see [their terms](https://open-meteo.com/en/terms).\n" : "# " + path.split("/").pop() + "\n\nNothing here yet." }),
    codoh_read_image: async (folder, path) => (/forecast/.test(path) ? { ok: true, path, size: 184320, external: false, url: "data:image/svg+xml;utf8," + encodeURIComponent(FORECAST_PNG) }
      : { ok: true, path, size: 312, external: false, url: "data:image/svg+xml;utf8," + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="22" height="22" viewBox="0 0 24 24"><circle cx="9" cy="9" r="5" fill="#f2a600"/><path d="M7 19h10a4 4 0 0 0 0-8 6 6 0 0 0-11 2 3 3 0 0 0 1 6z" fill="#8ab4f8"/></svg>') }),
    codoh_read_file: async (folder, path, line = 1) => (/long/.test(path) ? {  // a long file: Preview shows all of it
      ok: true, path, name: path.split("/").pop(), lang: "ts", binary: false, size: 96000, truncated: false,
      start: 1, end: 3000, total: 3000, focus: line || 1,
      lines: Array.from({ length: 3000 }, (_, i) => `export const hour${i + 1} = { temperature: ${(i * 7) % 31}, rain: ${(i * 3) % 10} };`),
    } : /\.svg$/.test(path) ? {
      ok: true, path, name: path.split("/").pop(), lang: "xml", binary: false, size: 312, truncated: false, start: 1, end: 4, total: 4, focus: 1,
      lines: ['<svg xmlns="http://www.w3.org/2000/svg" width="22" height="22" viewBox="0 0 24 24">', '  <circle cx="9" cy="9" r="5" fill="#f2a600"/>', '  <path d="M7 19h10a4 4 0 0 0 0-8 6 6 0 0 0-11 2 3 3 0 0 0 1 6z" fill="#8ab4f8"/>', "</svg>"],
    } : {
      ok: true, path, name: path.split("/").pop(), lang: path.endsWith(".ts") ? "ts" : "md",
      binary: false, size: 512, truncated: false, start: 1, end: 12, total: 12, focus: line || 1,
      lines: [
        "export interface Hour { temperature: number; rain: number; }",
        "export interface Day { high: number | null; low: number | null; rain: number; }",
        "",
        "export function dailySummary(hours: Hour[]): Day {",
        "  const temps = hours.map((h) => h.temperature);",
        "  if (!temps.length) {",
        "    return { high: null, low: null, rain: 0 };",
        "  }",
        "  const high = Math.max(...temps);",
        "  const low = Math.min(...temps);",
        "  const rain = hours.filter((h) => h.rain > 0.2).length;",
        "  return { high, low, rain };",
      ],
    }),
    codoh_term_list: async () => {
      codoh.terms = codoh.terms || [{ id: "t1", name: "Terminal 1", cwd: "weather-app", cwd_full: WEATHER, running: false, exit_code: 0 }];
      return { ok: true, terminals: codoh.terms, active_id: codoh.terms[0].id };
    },
    codoh_term_new: async (chatId, name) => {
      codoh.terms = codoh.terms || [{ id: "t1", name: "Terminal 1", cwd: "weather-app", cwd_full: WEATHER, running: false, exit_code: 0 }];
      codoh.termN = (codoh.termN || 1) + 1;
      const t = { id: `t${codoh.termN}`, name: name || `Terminal ${codoh.termN}`, cwd: "weather-app", cwd_full: WEATHER, running: false, exit_code: 0 };
      codoh.terms.push(t);
      return { ok: true, terminal: t, terminals: codoh.terms };
    },
    codoh_term_close: async (chatId, termId) => {
      codoh.terms = (codoh.terms || []).filter((t) => t.id !== termId);
      return { ok: true, closed: true, terminals: codoh.terms, active_id: codoh.terms[0] ? codoh.terms[0].id : "" };
    },
    codoh_term_run: async (chatId, command, termId) => {
      if (!/^exit(\s+\d+)?$/i.test(command)) {
        const t = (codoh.terms || []).find((x) => x.id === termId) || (codoh.terms || [])[0];
        const said = [["cmd", `$ ${command}`], ["out", "Done. More at http://localhost:5173/docs/index.html"]];
        if (t) t.lines = [...(t.lines || []), ...said.map(([kind, text], i) => ({ n: (t.lines || []).length + i + 1, kind, text }))];
        return { ok: true, running: false, term_id: termId || "t1" };
      }
      codoh.terms = (codoh.terms || []).filter((t) => t.id !== termId);
      const left = codoh.terms;
      if (!left.length) codoh.terms = null;
      return { ok: true, closed: true, term_id: termId, terminals: left, active_id: left[0] ? left[0].id : "" };
    },
    codoh_term_poll: async (chatId, since, termId) => {
      codoh.terms = codoh.terms || [{ id: "t1", name: "Terminal 1", cwd: "weather-app", cwd_full: WEATHER, running: false, exit_code: 0 }];
      const active = codoh.terms.find((t) => t.id === termId) || codoh.terms[0];
      const lines = (active.lines || []).filter((l) => l.n > (since || 0));
      return { ok: true, id: active.id, term_id: active.id, name: active.name, rev: 1, seq: (active.lines || []).length, cwd: active.cwd, cwd_full: active.cwd_full,
        running: !!active.running, command: active.command || "", exit_code: 0, address: active.address || "", lines, terminals: codoh.terms };
    },
    codoh_term_stop: async (chatId, termId) => {
      const t = (codoh.terms || []).find((x) => x.id === termId);
      if (t && t.running) { t.running = false; t.address = ""; t.lines.push({ n: t.lines.length + 1, kind: "meta", text: "Stopped." }); }
      return { ok: true, stopped: !!t };
    },
    // Run buttons (story 311): the weather app's scripts; dev starts a dev server
    codoh_runs: async () => {
      const tabs = new Map((codoh.terms || []).map((t) => [t.name, t]));
      const shown = (r) => { const t = tabs.get(r.name); return t ? { ...r, term_id: t.id, running: !!t.running, address: t.address || "" } : r; };
      return { ok: true, found: DEMO_RUNS.map(shown), own: (codoh.ownRuns || []).map((r) => shown({ ...r, key: `own:${r.name}`, from: "yours" })) };
    },
    codoh_run_save: async (id, run, oldName) => {
      if (!run.name || !run.command) return { ok: false, error: "Give it a name and a command (one line)." };
      codoh.ownRuns = [...(codoh.ownRuns || []).filter((r) => r.name !== oldName && r.name !== run.name), { name: run.name, command: run.command, url: run.url || "" }];
      return { ok: true, run };
    },
    codoh_run_delete: async (id, name) => { codoh.ownRuns = (codoh.ownRuns || []).filter((r) => r.name !== name); return { ok: true }; },
    codoh_run_start: async (id, key) => {
      const run = [...DEMO_RUNS, ...(codoh.ownRuns || []).map((r) => ({ ...r, key: `own:${r.name}` }))].find((r) => r.key === key);
      if (!run) return { ok: false, error: "That script isn't there any more." };
      codoh.terms = codoh.terms || [{ id: "t1", name: "Terminal 1", cwd: "weather-app", cwd_full: WEATHER, running: false, exit_code: 0 }];
      let t = codoh.terms.find((x) => x.name === run.name);
      if (!t) { codoh.termN = (codoh.termN || 1) + 1; t = { id: `t${codoh.termN}`, name: run.name, cwd: "weather-app", cwd_full: WEATHER, exit_code: 0 }; codoh.terms.push(t); }
      const server = run.name === "dev";
      const out = server ? ["", "> weather-app@0.4.0 dev", "> vite", "", "  VITE v7.1.2  ready in 412 ms", "", "  ➜  Local:   http://localhost:5173/", "  ➜  Network: use --host to expose"]
        : ["", `> weather-app@0.4.0 ${run.name}`, "Done."];
      t.lines = [{ n: 1, kind: "cmd", text: `$ ${run.command}` }, ...out.map((text, i) => ({ n: i + 2, kind: "out", text }))];
      Object.assign(t, { running: server, command: run.command, address: server ? "http://localhost:5173/" : "" });
      return { ok: true, term_id: t.id, url: run.url || "" };
    },
    codoh_term_clear: async () => ({ ok: true }),
    codoh_pick_files: async () => ({ ok: true, attachments: [{ id: "att1", name: "mockup.png", rel: "", kind: "image", size: 42000 }] }),
    codoh_attach_project_file: async (chatId, rel) => ({ ok: true, attachment: { id: `att-${Date.now()}`, name: rel.split("/").pop(), rel, path: rel, kind: "file", size: 1024 } }),
    codoh_attachment_view: async (chatId, id) => ({
      ok: true, name: "mockup.png", mime: "image/png", kind: "image", size: 42000,
      data: `data:image/svg+xml;utf8,${encodeURIComponent(demoMockup())}`,
    }),
    codoh_attachment_open: async () => ({ ok: true }),
    codoh_attach_data: async (chatId, name, data, mime) => ({ ok: true, attachment: { id: `att-${Date.now()}`, name: name || "pasted.png", rel: "", path: name || "pasted.png", kind: (mime || "").startsWith("image/") ? "image" : "file", size: Math.round((data || "").length * 0.75) } }),
    codoh_queue_remove: async (id, entry) => { const c = codoh.chats[id]; c.queue = (c.queue || []).filter((q) => q.id !== entry); return { ok: true }; },
    codoh_queue_clear: async (id) => { const c = codoh.chats[id]; c.queue = []; c.paused = false; return { ok: true }; },
    codoh_queue_hold: async (id, entry) => ({ ok: (codoh.chats[id].queue || []).some((x) => x.id === entry) }),
    codoh_queue_edit: async (id, entry, text, files) => { const q = (codoh.chats[id].queue || []).find((x) => x.id === entry); if (q) Object.assign(q, { text }, files ? { attachments: files } : {}); return { ok: Boolean(q), gone: !q }; },
    codoh_queue_move: async (id, entry, index) => {
      const c = codoh.chats[id]; const q = c.queue.find((x) => x.id === entry);
      c.queue = c.queue.filter((x) => x !== q); c.queue.splice(Math.max(0, Math.min(index, c.queue.length)), 0, q); return { ok: true };
    },
    codoh_queue_send_now: async (id, entry) => {
      const c = codoh.chats[id]; const q = c.queue.find((x) => x.id === entry);
      c.queue = c.queue.filter((x) => x !== q); return demoRoute(c, q.text, "steer");
    },
    codoh_output: async () => TEST_OUT,
    codoh_go_on: async (id, how) => {
      const c = codoh.chats[id], card = c.items.find((i) => i.kind === "wait");
      if (how !== "now") { card.on = how === "on"; c.goes_on_at = card.on ? Date.now() / 1000 + 7800 : 0; touch(c, card); return { ok: true }; }
      Object.assign(card, { state: "went", text: card.text.replace("is used up", "was used up"), then: "It went on at 2:11 AM." });
      c.goes_on_at = 0; c.paused = false; touch(c, card);
      demoReply(c, "");
      return { ok: true };
    },
    codoh_queue_resume: async (id) => {
      const c = codoh.chats[id]; c.paused = false;
      if (!c.queue.length) return { ok: true };
      const texts = c.queue.map((q) => q.text); c.queue = [];
      demoSendNow(c, texts.length > 1 ? `Here are my next messages, in order:\n${texts.map((t, n) => `${n + 1}. ${t}`).join("\n")}` : texts[0]);
      return { ok: true };
    },
    codoh_reroute: async (id, itemId, route) => {
      const c = codoh.chats[id]; const it = c.items.find((i) => i.id === itemId);
      if (!it) return { ok: false, error: "That one can't move anymore." };
      if (route === "after") { it.state = "queued"; touch(c, it); (c.queue = c.queue || []).push({ id: `q${++codoh.rev}`, text: it.text, route_by: "user" }); return { ok: true }; }
      if (!c.running) { it.state = "sent"; it.reaction = ""; touch(c, it); demoReply(c, it.text); return { ok: true }; }
      demoApply(c, it, route, "user");
      return { ok: true };
    },
    codoh_box_ask: async (id, boxId, text, parent, quote, spot, opts, attachments) => {
      const c = codoh.chats[id];
      let box = c.items.find((i) => i.id === boxId);
      if (!box) { box = item("thread", { id: boxId, parent, quote, spot, talk: [] }); c.items.push(box); }
      if (opts && Object.keys(opts).length) box.opts = opts; else delete box.opts;
      const shown = String(text || "").trim() || (attachments && attachments.length ? "Please inspect the attached file(s)." : "");
      const asked = attachments && attachments.length ? { who: "user", text: shown, attachments } : { who: "user", text: shown };
      const answer = { who: "agent", text: "", state: "thinking" }, words = "It takes the hourly service because only that one has the wind. The daily one is **faster**, but it leaves the wind out.".split(" ");
      box.talk = [...box.talk, asked, answer];
      touch(c, box);
      const more = () => {
        answer.text = words.slice(0, answer.n = (answer.n || 0) + 4).join(" ");
        if (answer.n >= words.length) answer.state = "done"; else setTimeout(more, 90);
        box.talk = [...box.talk]; touch(c, box);
      };
      setTimeout(more, 500);
      return { ok: true };
    },
    codoh_box_do: async (id, boxId, op) => {
      const c = codoh.chats[id], box = c.items.find((i) => i.id === boxId);
      if (op === "delete" || op === "undelete") { box.gone = op === "delete"; touch(c, box); }
      if (op === "do") demoSendNow(c, `${box.quote ? `> ${box.quote}\n\n` : ""}Do this, as we said on the side:\n${box.talk.map((t) => `${t.who === "user" ? "Me" : "You"}: ${t.text}`).join("\n")}`);
      return { ok: true };
    },
    codoh_react: async (id, itemId, emoji) => {
      const c = codoh.chats[id], item = c.items.find((i) => i.id === itemId);
      item.react = emoji || ""; touch(c, item);
      return { ok: true };
    },
    emoji_panel: async () => ({ ok: false }),
    codoh_side_to_agent: async (id, cardId, how) => {
      const c = codoh.chats[id]; const card = c.items.find((i) => i.id === cardId); const q = c.items.find((i) => i.id === card.parent);
      card.sent = how; touch(c, card);
      return demoRoute(c, how === "tell" ? `(I asked «${q.text}» and was told: «${card.text}»)` : q.text, how === "tell" ? "steer" : "after");
    },
    call_start: async () => {
      const say = (e) => window.CodohCall && window.CodohCall.onEvent(e);
      setTimeout(() => say({ state: "listening", hearing: true }), 900);
      setTimeout(() => say({ state: "thinking", you: "What is Codoh doing right now?" }), 2200);
      setTimeout(() => say({ state: "speaking", codoh: "Working on the forecast tests.", timing: { heard: 1400, transcribe: 180, reply: 310, to_voice: 420 } }), 2700);
      setTimeout(() => say({ state: "listening" }), 4600);
      return { ok: true };
    },
    call_stop: async () => ({ ok: true }),
    themes_custom: async () => ({ ok: true, themes: empty ? [] : demoThemes }),
    // the user's mods (story 326): shown in Settings > Customize, never loaded in the demo
    codoh_mods: async () => liveMods ? { folder: "mods", calls: ["codoh_state"], mods: liveMods } : ({ demo: true, folder: "C:\\Users\\you\\AppData\\Roaming\\Codoh\\mods", calls: ["codoh_state"], mods: empty ? [] : demoMods }),
    codoh_mod_set: async (id, on) => { const m = (liveMods || demoMods).find((x) => x.id === id); if (m) m.on = Boolean(on); return { ok: Boolean(m) }; },
    codoh_mod_rename: async (id, name) => { const m = demoMods.find((x) => x.id === id); if (m) m.name = name; return { ok: Boolean(m) }; },
    codoh_mod_delete: async (id) => { const i = demoMods.findIndex((x) => x.id === id); if (i >= 0) demoMods.splice(i, 1); return { ok: i >= 0 }; },
    codoh_mods_all_off: async () => { demoMods.forEach((m) => { m.on = false; }); return { ok: true, off: 2 }; },
    codoh_customize: async () => ({ ok: true, chat: "demo-1" }),
    theme_create: async (name, wish) => {
      const slug = String(name || "my-theme").toLowerCase().replace(/[^a-z0-9]+/g, "-");
      const theme = { id: `custom:${slug}`, name: name || "My theme", dark: true, custom: true, bg: "#14111f", accent: "#f0a35e", css: "" };
      demoThemes.push(theme);
      settings.theme = theme.id;
      setTimeout(() => window.CodohShell && window.CodohShell.customThemes(demoThemes), 50);
      return { ok: true, theme, chat: "demo-1", slug, sent: Boolean(wish) };
    },
    theme_edit: async (id) => ({ ok: true, chat: "demo-1", slug: String(id).replace("custom:", ""), reused: id === "custom:midnight-mint" }),
    theme_delete: async (id) => { demoThemes = demoThemes.filter((t) => t.id !== id); return { ok: true }; },
    call_mute: async (muted) => ({ ok: true, muted: Boolean(muted) }),
    call_state: async () => ({ on: false, state: "off" }),
    codoh_dictate_start: async () => ({ ok: true }),
    codoh_dictate_text: async () => {
      const words = DEMO_SAID.split(" ");
      demoDictation = Math.min(words.length, demoDictation + 2);
      return { ok: true, text: demoSaid(demoDictation) };
    },
    codoh_dictate_break: async () => { demoBreaks.push(demoDictation); return { ok: true }; },
    codoh_dictate_stop: async (cancel) => {
      const text = cancel ? "" : demoSaid(DEMO_SAID.split(" ").length);
      demoDictation = 0; demoBreaks = [];
      return { ok: true, text };
    },
    // Story 294: the orchestrator tidies what was said (?tidy=slow keeps it waiting, for a picture)
    codoh_tidy_dictation: async (text) => {
      await new Promise((r) => setTimeout(r, params.get("tidy") === "slow" ? 600000 : 1200));
      return { ok: true, tidied: text === DEMO_SAID, text: text === DEMO_SAID ? DEMO_TIDY : text };
    },
    codoh_improve: async (text) => {
      await new Promise((r) => setTimeout(r, params.get("improve") === "slow" ? 600000 : 900));
      const parts = text.trim().replace(/\s+/g, " ").split(/,? (?:and|also) /).map((t) => `${t[0].toUpperCase()}${t.slice(1).replace(/[.,]$/, "")}.`);
      return { ok: true, text: parts.length > 1 ? parts.map((t, i) => `${i + 1}. ${t}`).join("\n") : parts[0] };
    },
    codoh_when: async () => {
      await new Promise((r) => setTimeout(r, 900));
      const d = new Date(Date.now() + 3 * 86400000);
      return { ok: true, value: `${When.iso(d, true)}T14:00` };
    },
    codoh_reveal: async () => true,
    codoh_open_editor: async () => ({ ok: true, editor: "VS Code" }),
    async ai_accounts_state() {
      return {
        accounts: {
          code: { installed: true, signed_in: true, plan: "Max", ready: true },
          chatgpt: { state: "ready", email: "demo@example.com", ready: true },
          gemini: { state: "missing", ready: false },
          api: { has_key: settings.has_api_key, ready: settings.has_api_key },
          openrouter: { has_key: settings.has_openrouter_key, ready: settings.has_openrouter_key },
          gemini_key: { has_key: settings.has_gemini_key, ready: settings.has_gemini_key },
        },
        ai_order: settings.ai_order,
        fallback: settings.fallback,
        orchestrator_account: settings.orchestrator_account,
        orchestrator_model: settings.orchestrator_model,
        steps_at_once: settings.steps_at_once,
        openrouter_credit: null,
      };
    },
    async claude_install() { return { ok: true }; },
    async claude_sign_in() { return { ok: true }; },
    async claude_sign_out() { return { ok: true }; },
    async codex_status() { return { state: "ready" }; },
    async codex_setup() { return { state: "ready" }; },
    async codex_sign_in() { return { state: "ready" }; },
    async codex_cancel() { return { state: "missing" }; },
    async codex_sign_out() { return { state: "signed_out" }; },
    async gemini_status() { return { state: "missing" }; },
    async gemini_setup() { return { state: "missing" }; },
    async gemini_sign_in() { return { state: "missing" }; },
    async gemini_cancel() { return { state: "missing" }; },
    async gemini_sign_out() { return { state: "signed_out" }; },
    async save_openrouter_key(k) { settings.has_openrouter_key = Boolean((k || "").trim()); return { ok: true, has_key: settings.has_openrouter_key }; },
    async save_anthropic_key(k) { settings.has_api_key = Boolean((k || "").trim()); return { ok: true, has_key: settings.has_api_key }; },
    async save_gemini_key(k) { settings.has_gemini_key = Boolean((k || "").trim()); return { ok: true, has_key: settings.has_gemini_key }; },
    async save_munsit_key(k) { settings.has_munsit_key = Boolean((k || "").trim()); return { ok: true, has_key: settings.has_munsit_key }; },
    async set_orchestrator(account, model) { settings.orchestrator_account = account || ""; settings.orchestrator_model = model || ""; return { ok: true, settings }; },
    async get_settings() { return { ...settings }; },
    async layout() { return demoLayout; },
    async shortcuts() { return demoKeys; },
    async shortcut_set(id, keys, sure) { return demoShortcut(id, keys, sure); },
    async shortcuts_rest() { return true; },
      backup_offer: async () => [
        { id: "settings", title: "Settings", count: 30, ticked: true, note: "", secrets: [] },
        { id: "shortcuts", title: "Shortcuts", count: 2, ticked: true, note: "", secrets: [] },
      ],
      backup_save: async () => ({ ok: true, path: "C:\\Users\\you\\Documents\\Codoh backup 2026-12-25.zip" }),
      backup_look: async () => ({ ok: true, name: "Codoh backup 2026-12-20.zip", made: "2026-12-20T10:12", version: "0.28.0", parts: [
        { id: "settings", title: "Settings", count: 30, names: [], ticked: true, warn: "" },
        { id: "trust", title: "What agents may do in new chats", count: 2, names: [], ticked: false, warn: "Agents may then do more: new chats start with Full access." },
        { id: "themes", title: "Your themes", count: 1, names: ["Forest"], ticked: true, warn: "" },
      ] }),
      backup_load: async (picked) => ({ ok: true, undo: "demo", problems: [], done: picked.map((id) => ({ id, title: { settings: "Settings", themes: "Your themes" }[id], count: 3 })) }),
      backup_undo: async () => ({ ok: true }),
    text_size: async (by) => {
      const sizes = [80, 90, 100, 110, 125, 150, 175], now = Number(((demoLayout.places.look || {}).options || {}).text) || 100;
      const next = !by ? 100 : by > 0 ? sizes.find((z) => z > now) || now : sizes.filter((z) => z < now).pop() || now;
      const { look, ...places } = demoLayout.places;
      demoLayout = { turn: demoLayout.turn + 1, places: next === 100 ? places : { ...places, look: { options: { text: String(next) } } } };
      push("layout", demoLayout);
      return next;
    },
    async layout_save(place, value) {
      const { [place]: _, ...rest } = demoLayout.places;
      demoLayout = { turn: demoLayout.turn + 1, places: value ? { ...rest, [place]: value } : rest };
      return demoLayout;
    },
    async save_settings(patch) { Object.assign(settings, patch || {}); return { ok: true, settings: { ...settings } }; },
    async set_voice_notify(on) { settings.voice_notify = Boolean(on); return { ok: true, settings: { ...settings } }; },
    async microphones() { return { devices: [{ name: "Demo Microphone", default: true, chosen: false }], current: "", connected: true }; },
    async voice_models_status() {
      return {
        piper_voice: settings.piper_voice_en,
        piper_ready: true,
        piper_source: "shared",
        piper_shared: true,
        piper_voices: [{ id: "en_US-lessac-medium", ready: true, source: "shared", shared: true }],
        stt_ready: true,
        stt_source: "shared",
        stt_shared: true,
        stt_active_id: "parakeet-v3",
        stt_chosen_id: settings.speech_model || "",
        stt_default_download_id: "parakeet-v3",
        stt_models: [
          { id: "parakeet-v3", name: "Parakeet v3", size_mb: 670, ready: true, recommended: true, on_gpu: true, downloadable: true, source: "shared", shared: true },
          { id: "parakeet-v2", name: "Parakeet v2", size_mb: 630, ready: false, downloadable: true, source: "", shared: false },
          { id: "whisper-small", name: "Whisper small", size_mb: 490, ready: false, downloadable: true, source: "", shared: false },
        ],
        download: { state: "idle", kind: "", model: "", percent: 0, error: "" },
      };
    },
    async download_voice_model(kind, model_id) {
      return { ok: true, download: { state: "ready", kind, model: model_id || "", percent: 100, error: "" } };
    },
    async test_voice() { return { ok: true }; },
    async phone_state() { return { ...phoneState, tailscale: { ...phoneState.tailscale } }; },
    async phone_toggle(on) { phoneState.enabled = Boolean(on); phoneState.running = Boolean(on); settings.phone = Boolean(on); return { ok: true, phone: await api.phone_state() }; },
    async phone_pair_code() { return { ok: true, code: "482-915", url: phoneState.tailscale.address, qr_svg: "" }; },
    async phone_unpair() { return { ok: true }; },
    async phone_tailscale_share() { phoneState.tailscale.shared = true; return { ok: true, address: phoneState.tailscale.address, phone: await api.phone_state() }; },
    async phone_tailscale_unshare() { phoneState.tailscale.shared = false; return { ok: true, phone: await api.phone_state() }; },
    async abdoh_link_state() { return { enabled: settings.abdoh_bridge, connected: false, running: false, version: "", listening: false, installed: true }; },
    async launch_abdoh() { return { ok: true, launched: true }; },
    async check_update() {  // ?update: a newer Codoh is out (story 318's bar)
      return params.has("update") ? {
        available: true,
        current: settings.version,
        version: "9.9.9",
        title: "Codoh v9.9.9",
        published_at: "2026-12-31T15:00:00Z",
        notes: "### What's new\n- **Phone Git subfolder repos**: switch between nested repositories in Changes and History.\n- **Cloud run on Phone**: start new chats in the cloud or Auto directly from your phone.\n- **Reply here**: instant focus, close button, and model/effort picker inside side boxes.\n- **Model handoff**: new agents can inspect the full chat transcript when needed.",
        url: "https://github.com/MohdEssam77/abdoh_the_assistant/releases/latest",
      } : { available: false, current: settings.version };
    },
    async install_update() {  // a download that goes up, then "installing"
      if (!params.has("update")) return { state: "failed", error: "Demo mode" };
      let percent = 0;
      const step = () => {
        percent = Math.min(100, percent + 17);
        push("update", percent < 100 ? { state: "downloading", version: "9.9.9", percent } : { state: "installing", version: "9.9.9", percent: 100 });
        if (percent < 100) setTimeout(step, 600);
      };
      setTimeout(step, 300);
      return { state: "downloading", version: "9.9.9", percent: 0 };
    },
    async update_status() { return { state: "idle" }; },
    async explorer_menu_set(on) { settings.explorer_menu = Boolean(on); return { ok: true }; },
    async autostart_set(on) { settings.autostart = Boolean(on); return { ok: true, enabled: settings.autostart }; },
    async restart_app() { return { ok: true }; },
    async quit_app() { return { ok: true }; },
    async hide_window() {},
    async open_link(url) { if (typeof window.open === "function") window.open(url, "_blank", "noopener"); return true; },
    // High-priority workbench demo stubs (PRs, Design Mode, PTY, Diff Reviews, MCP, Issues, Config)
    async codoh_pr_status() {
      return {
        ok: true,
        provider: "github",
        branch: "feat/hourly-chart",
        base: "main",
        gh_available: true,
        remote: { provider: "github", url: "https://github.com/example/weather-app" },
        pr: {
          number: 42,
          title: "Add hourly temperature chart and empty-array guard",
          state: "OPEN",
          url: "https://github.com/example/weather-app/pull/42",
          draft: false,
          base: "main",
          head: "feat/hourly-chart",
          mergeable: "MERGEABLE",
          review: "APPROVED",
        },
        checks: [
          { name: "pytest", state: "pass", detail: "SUCCESS", url: "" },
          { name: "ruff lint", state: "pass", detail: "SUCCESS", url: "" },
          { name: "e2e preview", state: "pending", detail: "IN_PROGRESS", url: "" },
        ],
        summary: { pass: 2, fail: 0, pending: 1 },
        template: "",
      };
    },
    async codoh_pr_draft() {
      return {
        ok: true,
        branch: "feat/hourly-chart",
        base: "main",
        title: "Add hourly temperature chart and empty-array guard",
        body: "## Summary\n\n- Guard `dailySummary()` against empty hour arrays\n- Add responsive `HourlyChart.tsx` component\n- Add unit tests covering zero-hour forecasts",
      };
    },
    async codoh_pr_create(folder, repo, title) {
      return { ok: true, url: "https://github.com/example/weather-app/pull/43", title };
    },
    async codoh_read_to_edit(folder, path) {
      const read = await api.codoh_read_file(folder, path, 1, 5000);
      return read && read.lines ? { ok: true, path, text: read.lines.join("\n"), stamp: "demo" } : { ok: false, error: "Couldn't open it." };
    },
    async codoh_preview_proxy(url) {
      return { ok: true, url: url || "http://127.0.0.1:5173/", origin: "http://127.0.0.1:5173" };
    },
    async codoh_write_file(folder, path, content) {
      return { ok: true, path, stamp: "demo", bytes: String(content || "").length, lines: String(content || "").split("\n").length };
    },
    async codoh_review_list(chatId) {
      const items = (codoh.reviews && codoh.reviews[chatId]) || [];
      return { ok: true, comments: items, count: items.length };
    },
    async codoh_review_add(chatId, path, line, comment, side, code) {
      codoh.reviews = codoh.reviews || {};
      const list = (codoh.reviews[chatId] = codoh.reviews[chatId] || []);
      const entry = { id: `r${list.length + 1}`, path, line: Number(line || 1), comment, side: side || "new", code: code || "" };
      list.push(entry);
      return { ok: true, comment: entry, count: list.length };
    },
    async codoh_review_delete(chatId, id) {
      codoh.reviews = codoh.reviews || {};
      codoh.reviews[chatId] = (codoh.reviews[chatId] || []).filter((c) => c.id !== id);
      return { ok: true, count: codoh.reviews[chatId].length };
    },
    async codoh_review_submit(chatId) {
      const list = (codoh.reviews && codoh.reviews[chatId]) || [];
      codoh.reviews = codoh.reviews || {};
      codoh.reviews[chatId] = [];
      return { ok: true, count: list.length, text: `Addressed ${list.length} review comments.` };
    },
    async codoh_pty_new(chatId, name) {
      return {
        ok: true, id: "pty1", name: name || "Interactive PTY", pty: true, backend: "conpty", running: true, last: 2,
        chunks: [
          { n: 1, ansi: "\x1b[32mcodoh@weather-app\x1b[0m \x1b[36m~/weather-app\x1b[0m (feat/hourly-chart)\r\n", text: "codoh@weather-app ~/weather-app\r\n" },
          { n: 2, ansi: "$ \x1b[1mpytest -q\x1b[0m\r\n\x1b[32m18 passed in 0.42s\x1b[0m\r\n$ ", text: "$ pytest -q\r\n18 passed in 0.42s\r\n$ " },
        ],
      };
    },
    async codoh_pty_agent_cli() {
      return {
        ok: true, id: "pty-cli", name: "Claude Code CLI", pty: true, backend: "conpty", running: true, last: 2,
        cli: { agent: "claude", label: "Claude Code CLI", command: "claude --resume ses-demo-1", resumed: true },
        chunks: [
          { n: 1, ansi: "\x1b[1m\x1b[35mClaude Code\x1b[0m — resumed session \x1b[36mses-demo-1\x1b[0m\r\n", text: "Claude Code — resumed session ses-demo-1\r\n" },
          { n: 2, ansi: "\x1b[32m✓\x1b[0m Context loaded (weather-app · feat/hourly-chart)\r\n> ", text: "✓ Context loaded\r\n> " },
        ],
      };
    },
    async codoh_pty_input() { return { ok: true }; },
    async codoh_pty_resize() { return { ok: true }; },
    async codoh_pty_poll(chatId, termId, since) { return { ok: true, id: termId, running: true, last: since || 2, chunks: [] }; },
    async codoh_pty_close() { return { ok: true, closed: true }; },
    async codoh_mcp_list() {
      codoh.mcpScopes = [["project", "This project"], ["claude", "Claude Code"], ["codex", "Codex"], ["opencode", "OpenCode"], ["antigravity", "Antigravity"]].map(([scope, label]) => ({ scope, label, error: "" }));
      codoh.mcpServers = codoh.mcpServers || [
        { name: "github", scope: "project", agent: "shared", source: "This project", transport: "stdio", command: "npx", args: ["-y", "@modelcontextprotocol/server-github"], enabled: true },
        { name: "postgres", scope: "claude", agent: "claude", source: "Claude Code", transport: "stdio", command: "uvx", args: ["mcp-server-postgres"], enabled: true },
        { name: "linear", scope: "codex", agent: "codex", source: "Codex", transport: "http", url: "https://mcp.linear.app/sse", enabled: false },
      ];
      return { ok: true, servers: codoh.mcpServers, scopes: codoh.mcpScopes };
    },
    async codoh_mcp_save(folder, server) {
      codoh.mcpServers = codoh.mcpServers || [];
      codoh.mcpServers = [...codoh.mcpServers.filter((s) => !(s.name === server.name && s.scope === server.scope)), { ...server, enabled: true, source: codoh.mcpScopes.find((s) => s.scope === server.scope).label, transport: server.url && !server.command ? "http" : "stdio", args: typeof server.args === "string" ? server.args.split(/\s+/).filter(Boolean) : (server.args || []) }];
      return { ok: true, server: server.name, servers: { ok: true, servers: codoh.mcpServers, scopes: codoh.mcpScopes } };
    },
    async codoh_mcp_toggle(folder, name, enabled, scope) {
      codoh.mcpServers = (codoh.mcpServers || []).map((s) => (s.name === name && s.scope === scope ? { ...s, enabled: Boolean(enabled) } : s));
      return { ok: true, servers: { ok: true, servers: codoh.mcpServers, scopes: codoh.mcpScopes } };
    },
    async codoh_mcp_delete(folder, name, scope) {
      codoh.mcpServers = (codoh.mcpServers || []).filter((s) => !(s.name === name && s.scope === scope));
      return { ok: true, servers: { ok: true, servers: codoh.mcpServers, scopes: codoh.mcpScopes } };
    },
    async codoh_mcp_endpoint() {
      const args = ["mcp-stdio"], command = "C:\\Program Files\\Codoh\\Codoh.exe";
      return { ok: true, command, args, typed: `"${command}" mcp-stdio`, tools: [] };
    },
    async codoh_issues_list(folder, provider) {
      const sample = {
        github: [
          { provider: "github", id: "#128", title: "Fix empty forecast crash in dailySummary()", body: "Passing an empty array returns -Infinity for high temperature.", labels: ["bug", "priority"] },
          { provider: "github", id: "#131", title: "Add dark mode contrast check for HourlyChart tooltip", body: "Tooltip text is faint on OLED dark theme.", labels: ["ui", "a11y"] },
          { provider: "github", id: "#134", title: "Cache Open-Meteo responses for 10 minutes", body: "Avoid redundant fetches when switching cities.", labels: ["perf"] },
        ],
        linear: [
          { provider: "linear", id: "ENG-412", title: "Migrate weather cache to IndexedDB", body: "Persist hourly forecasts offline across reloads.", labels: ["frontend"] },
          { provider: "linear", id: "ENG-419", title: "Expose webhook for severe weather alerts", body: "Send push alert when UV or storm index spikes.", labels: ["backend"] },
        ],
        jira: [
          { provider: "jira", id: "WTH-88", title: "Support metric/imperial unit toggle in header", body: "Sync preference with localStorage.", labels: ["ux"] },
        ],
      };
      if (provider === "jira" && !codoh.jira) return { ok: false, provider, needs: ["JIRA_BASE_URL", "JIRA_EMAIL", "JIRA_API_TOKEN"], issues: [] };
      return { ok: true, provider, issues: sample[provider] || sample.github };
    },
    async codoh_issue_keys() { codoh.jira = true; return { ok: true }; },
    async codoh_issue_start(folder, issue) {
      return { ok: true, chat_id: "demo-1", issue };
    },
    async codoh_project_config() {
      return {
        ok: true, found: true, source: "codoh.json", allowed: Boolean(codoh.setupAllowed),
        setup: ["pnpm install --frozen-lockfile", "cp .env.example .env.local"],
        runs: [{ name: "dev", command: "pnpm run dev", url: "http://localhost:5173" }, { name: "test", command: "pnpm test" }],
        copy_files: [".env.local"],
        conventions: { commit_style: "conventional", strip_co_author: false, default_base: "main" },
      };
    },
    async codoh_project_config_allow(folder, on) { codoh.setupAllowed = Boolean(on); return { ok: true }; },
    async codoh_project_config_init() { return api.codoh_project_config(); },
    // one task for several chats, your own agents, secrets, other computers (workbench_mid.js)
    async together_list() {
      demoTools.groups = demoTools.groups || [{ id: "demo-r", kind: "race", where: WEATHER, prompt: "Show the next 24 hours as a small line chart, readable in dark mode too", taken: "", chats: [
        { chat: "demo-1", label: "Opus 5.5", state: "done", by: { agent: "claude", account: "claude", model: "opus" }, files: 3, added: 118, removed: 14, copy: true },
        { chat: "demo-2", label: "GPT-6.2", state: "working", doing: "Editing src/components/Hourly.tsx", by: { agent: "codex", account: "chatgpt", model: "gpt-6.2" }, files: 0, added: 0, removed: 0, copy: true }] }];
      return { ok: true, groups: demoTools.groups };
    },
    async race_start(folder, prompt, models) {
      if (!String(prompt).trim()) return { ok: false, error: "Say what should be done." };
      if (models.length < 2) return { ok: false, error: "Pick 2 to 4 models." };
      await api.together_list();
      demoTools.groups.unshift({ id: `demo-r${demoTools.groups.length}`, kind: "race", where: folder, prompt, taken: "", chats: models.map((m, i) => ({ chat: `demo-${i + 1}`, label: m.name, state: "making", by: { agent: "", account: m.account, model: m.model }, files: 0, copy: true })) });
      return { ok: true, groups: demoTools.groups };
    },
    async together_take(id, chat) { const g = demoTools.groups.find((x) => x.id === id); g.taken = chat; return { ok: true, left: [], groups: demoTools.groups }; },
    async together_forget(id) { demoTools.groups = demoTools.groups.filter((g) => g.id !== id); return { ok: true, groups: demoTools.groups }; },
    async workspaces_list() { return { ok: true, workspaces: demoTools.workspaces }; },
    async workspace_save(name, folders) {
      if (!name.trim()) return { ok: false, error: "Give the workspace a name." };
      if (folders.length < 2) return { ok: false, error: "Pick 2 to 6 projects." };
      demoTools.workspaces = [{ id: name, name, repos: folders.map((path) => ({ path, name: path.split("\\").pop() })) }, ...demoTools.workspaces];
      return { ok: true, workspaces: demoTools.workspaces };
    },
    async workspace_delete(id) { demoTools.workspaces = demoTools.workspaces.filter((w) => w.id !== id); return { ok: true, workspaces: demoTools.workspaces }; },
    async workspace_status(id) { const ws = demoTools.workspaces.find((w) => w.id === id); return { ok: true, workspace: ws, repos: ws.repos.map((r, i) => ({ ...r, exists: true, is_repo: true, branch: i ? "main" : "fix/forecast-nan", changed: i ? 0 : 2 })) }; },
    async workspace_task(id, prompt) {
      const ws = demoTools.workspaces.find((w) => w.id === id);
      if (!String(prompt).trim()) return { ok: false, error: "Say what should be done." };
      await api.together_list();
      demoTools.groups.unshift({ id: `demo-w${demoTools.groups.length}`, kind: "workspace", where: ws.name, prompt, taken: "", chats: ws.repos.map((r, i) => ({ chat: `demo-${i + 1}`, label: r.name, state: "working", doing: "Reading the project", by: { agent: "claude", account: "claude", model: "opus" }, files: 0, copy: true })) });
      return { ok: true, groups: demoTools.groups };
    },
    async goal_stop() { return { ok: true }; },
    async goal_go_on() { return { ok: true }; },
    async own_agents() { return { ok: true, agents: demoTools.agents, presets: demoTools.presets.filter((p) => !demoTools.agents.some((a) => a.id === p.id)) }; },
    async own_agent_add(id) { demoTools.agents.push(demoTools.presets.find((p) => p.id === id)); return api.own_agents(); },
    async own_agent_save(spec) {
      if (!spec.name || !spec.command) return { ok: false, error: "Enter a name and the command that starts it." };
      demoTools.agents.push({ id: spec.name, name: spec.name, command: spec.command, args: spec.args.split(" "), logo: "", installed: false });
      return api.own_agents();
    },
    async own_agent_delete(id) { demoTools.agents = demoTools.agents.filter((a) => a.id !== id); return api.own_agents(); },
    async secrets_list() { return { ok: true, secrets: demoTools.secrets }; },
    async secret_save(name, value) {
      if (!/^[A-Za-z]\w*$/.test(name)) return { ok: false, error: "A name has letters, digits and _, like STRIPE_KEY." };
      if (!value) return { ok: false, error: "Enter the secret itself (8,192 characters at most)." };
      demoTools.secrets = [...demoTools.secrets.filter((s) => s.name !== name), { name, env_var: name.toUpperCase() }];
      return api.secrets_list();
    },
    async secret_delete(name) { demoTools.secrets = demoTools.secrets.filter((s) => s.name !== name); return api.secrets_list(); },
    async ssh_list() { return { ok: true, hosts: demoTools.hosts }; },
    async ssh_save(h) { if (!h.target) return { ok: false, error: "Enter it like you@host, or its name in your ssh config." }; demoTools.hosts = [...demoTools.hosts, { ...h, id: h.target, name: h.name || h.target, port: Number(h.port) || 22 }]; return api.ssh_list(); },
    async ssh_delete(id) { demoTools.hosts = demoTools.hosts.filter((h) => h.id !== id); return api.ssh_list(); },
    async ssh_test() { return { ok: true, os: "Linux", hostname: "build-01" }; },
    async ssh_worktree(id, repo, branch) { return repo && branch ? { ok: true, branch, path: `${repo}-${branch.replace(/\//g, "-")}` } : { ok: false, error: "Enter the repository's folder there, like ~/app." }; },
    async ssh_terminal(id) { return { ...(await api.codoh_pty_new("demo-1")), chat_id: `ssh:${id}` }; },
    async tunnel_state() { return { ok: true, installed: true, running: demoTools.tunnel, url: demoTools.tunnel ? "https://swift-otter-42.trycloudflare.com" : "", page: "https://developers.cloudflare.com/tunnel/downloads/" }; },
    async tunnel_start() { demoTools.tunnel = true; return { ...(await api.tunnel_state()), pair: await api.phone_pair_code() }; },
    async tunnel_stop() { demoTools.tunnel = false; return api.tunnel_state(); },
    // workbench_low.js
    async bots_get() { const t = demoTools.team; return { ok: true, ...t, address: "https://my-laptop.tail1234.ts.net/hooks/trigger" }; },
    async bots_save(patch) {
      if (patch.slack && !patch.slack.startsWith("https://hooks.slack.com/")) return { ok: false, error: "A Slack address starts with https://hooks.slack.com/" };
      for (const [k, v] of Object.entries(patch)) demoTools.team[k] = k === "telegram_chat" ? v : Boolean(v);
      return { ...(await api.bots_get()), ...(patch.hook ? { key: "3f9c1e0b7a52d4886e10c9ab55f27d31" } : {}) };
    },
    async bots_test() { return { ok: true, sent: ["Slack"] }; },
    async bots_find_telegram() { return { ok: true, chat: "-1001234567890", name: "Weather team" }; },
    async rules_get() { return { ok: true, ...demoTools.rules }; },
    async conventions_save(patch) { Object.assign(demoTools.rules.conventions, patch); return api.rules_get(); },
  };

  window.pywebview = { api };
  if (typeof CustomEvent === "function" && typeof window.dispatchEvent === "function") {
    setTimeout(() => window.dispatchEvent(new CustomEvent("pywebviewready")), 0);
  }
})();
