/* The phone page with made-up data, for checking it in a browser: phone.js loads this file only
   with ?demo. ?demo=pair, ?demo=install, ?demo=offline and ?demo=empty show those states;
   ?demo=alarm rings a timer. &show=call starts a call, &show=screen opens the computer's screen
   with control on (both for screenshots, scripts/take_screenshots.py). */
"use strict";

(() => {
  const kind = new URLSearchParams(location.search).get("demo") || "";
  const events = [];
  let seq = 0;
  let waiting = null;
  const history = kind === "empty" ? [] : [
    "You: turn on the desk lamp",
    "Abdoh: The desk lamp is on.",
    "You (phone): what's the weather tomorrow in Berlin?",
    "Abdoh: Tomorrow in Berlin it's cloudy, 4 to 9 degrees, with rain likely in the afternoon. Take an umbrella.",
    "You (phone): play some jazz on the computer",
    "Abdoh: Playing jazz on YouTube.",
  ];

  function push(event) {
    events.push({ seq: ++seq, ...event });
    if (waiting) { const wake = waiting; waiting = null; wake(); }
  }

  const later = (ms, event) => setTimeout(() => push(event), ms);

  function answer(text) {
    const lower = text.toLowerCase();
    push({ type: "history", line: `You (phone): ${text}` });
    push({ type: "status", text: "Thinking..." });
    if (/shut ?down/.test(lower)) {
      later(500, { type: "history", line: "Abdoh: Shut down the computer now?" });
      later(520, { type: "say", text: "Shut down the computer now?", audio: null, for: "demo-phone" });
      later(540, { type: "question", text: "Shut down the computer now?" });
      later(560, { type: "status", text: "Listening" });
      later(580, { type: "done", for: "demo-phone" });
      return;
    }
    if (/board|explain/.test(lower)) { // shown on the board, written out while it's said
      BOARD.forEach((_, i) => later(600 + i * 1500, { type: "board", card: { id: 7, text: BOARD.slice(0, i + 1).join("\n\n") } }));
      ["Merge sort splits the list in half until each piece has one number.", "Then it merges the pieces back, in order.",
        "Each level of merging touches every number once, so it's n log n."]
        .forEach((t, i) => later(900 + i * 1600, { type: "say", text: t, audio: null, for: "demo-phone" }));
      later(5600, { type: "history", line: "Abdoh: Merge sort splits the list in half until each piece has one number. Then it merges the pieces back, in order. Each level of merging touches every number once, so it's n log n." });
      later(5700, { type: "status", text: "Listening" });
      later(5750, { type: "done", for: "demo-phone" });
      return;
    }
    if (/^open/.test(lower)) { // opened on the computer: the screen comes a moment later
      later(300, { type: "step", text: "Opened Music", for: "demo-phone" });
      later(700, { type: "history", line: "Abdoh: Done: open app Music." });
      later(760, { type: "status", text: "Listening" });
      later(800, { type: "done", for: "demo-phone" });
      later(1900, { type: "image", id: "demo-shot", src: picture(), caption: "Opened Music · Screen 2 · HP 32f", for: "demo-phone" });
      later(1950, { type: "live", screen: "2", for: "demo-phone" });
      return;
    }
    const sentences = /lamp|light/.test(lower) ? ["The desk lamp is off now."]
      : /vegetarian/.test(lower) ? ["Good news, it already is.", "Add a handful of spinach at the end if you like."]
      : /dinner|cook/.test(lower) ? ["How about pasta tonight?", "You have spaghetti and garlic, so aglio e olio works.", "Want the steps?"]
        : /steps|quick|yes/.test(lower) ? ["Sure.", "Boil salted water and cook the spaghetti for nine minutes.",
          "Meanwhile, fry sliced garlic in olive oil until it's golden.", "Then toss it all together with a splash of the pasta water."]
          : ["Here's a quick plan for tonight.", "Start the pasta water now, it takes about ten minutes.", "Then chop the garlic while you wait."];
    const steps = /lamp|light/.test(lower) ? ["Lamp: desk | off"]
      : ["Searching the web: quick pasta recipes with garlic", "Reading bbcgoodfood.com", "Looking for *recipes*.pdf"];
    later(400, { type: "aside", text: /lamp|light/.test(lower) ? "" : "Searching the web" });
    steps.forEach((s, i) => later(350 + i * 300, { type: "step", text: s, for: "demo-phone" }));
    sentences.forEach((s, i) => later(1300 + i * 900, { type: "say", text: s, audio: null, for: "demo-phone" }));
    later(1300 + sentences.length * 900, { type: "history", line: `Abdoh: ${sentences.join(" ")}` });
    later(1400 + sentences.length * 900, { type: "status", text: "Listening" });
    later(1450 + sentences.length * 900, { type: "done", for: "demo-phone" });
  }

  /* Codoh in the demo (stories 241-242): five chats in two projects, two waiting for you, one
     working; the portfolio project's git (Changes, Files, History) and a terminal. */
  const now = Date.now() / 1000;
  const PORTFOLIO = "C:/code/portfolio";
  const NOTES = "C:/code/notes-app";
  const CLAUDE = { agent: "claude", account: "claude", model: "opus" };
  const CHATS = [
    { id: "c1", title: "Add a dark mode", folder: PORTFOLIO, where: "portfolio", agent: "claude", account: "claude", model: "opus", mode: "ask", updated: now - 40, running: true, waiting: true },
    { id: "c4", title: "Speed up the image loader", folder: PORTFOLIO, where: "portfolio", agent: "codex", account: "chatgpt", model: "gpt-5.5-codex", mode: "auto_edit", updated: now - 20, running: true },
    { id: "c3", title: "Write tests for the parser", folder: NOTES, where: "notes-app", agent: "claude", account: "claude", model: "sonnet", mode: "ask", updated: now - 300, running: true, waiting: true },
    { id: "c2", title: "Fix the contact form", folder: PORTFOLIO, where: "portfolio", agent: "claude", account: "claude", model: "sonnet", mode: "auto_edit", updated: now - 7200, running: false },
    { id: "c5", title: "How the sync engine works", folder: NOTES, where: "notes-app", agent: "claude", account: "claude", model: "haiku", mode: "plan", updated: now - 90000, running: false, title_by: "ai" },
  ];
  const THEME_DIFF = "@@ -8,6 +8,18 @@ :root {\n :root {\n   --bg: #ffffff;\n   --text: #111827;\n+  --card: #f4f5f7;\n }\n+@media (prefers-color-scheme: dark) {\n+  :root {\n+    --bg: #0f1115;\n+    --text: #eceef3;\n+    --card: #181b22;\n+  }\n+}\n+:root[data-theme=\"dark\"] {\n+  --bg: #0f1115;\n+  --text: #eceef3;\n+}\n@@ -40,7 +52,7 @@ body {\n body {\n-  background: white;\n+  background: var(--bg);\n   color: var(--text);\n   transition: background 0.2s;\n }";
  const HOOK_DIFF = "@@ -0,0 +1,14 @@\n+import { useEffect, useState } from \"react\";\n+\n+export function useTheme() {\n+  const [theme, setTheme] = useState(() => localStorage.getItem(\"theme\") || \"system\");\n+  useEffect(() => {\n+    const root = document.documentElement;\n+    if (theme === \"system\") delete root.dataset.theme;\n+    else root.dataset.theme = theme;\n+    localStorage.setItem(\"theme\", theme);\n+  }, [theme]);\n+  return [theme, setTheme];\n+}";
  const HEADER_DIFF = "@@ -1,9 +1,11 @@\n import { Logo } from \"./Logo\";\n+import { ThemeToggle } from \"./ThemeToggle\";\n \n export function Header() {\n   return (\n     <header className=\"site-header\">\n       <Logo />\n       <Nav />\n+      <ThemeToggle />\n     </header>\n   );\n }";
  const ANSWER = [
    "The colours now follow the system, and I added a hook for the toggle:",
    "",
    "| File | What changed |",
    "| --- | --- |",
    "| `src/styles/theme.css` | Dark colours behind `prefers-color-scheme` and `data-theme` |",
    "| `src/hooks/useTheme.ts` | Remembers *system*, *light* or *dark* |",
    "| `src/components/Header.tsx` | Shows the toggle |",
    "",
    "```ts",
    "const [theme, setTheme] = useTheme();",
    "setTheme(theme === \"dark\" ? \"light\" : \"dark\");",
    "```",
    "",
    "Next: run the tests, then the toggle itself in `src/components/ThemeToggle.tsx`.",
  ].join("\n");
  const SIDE = "Safari supports `prefers-color-scheme` from **12.1** (2019). Older versions ignore the media query, so they keep the light colours: nothing breaks.";

  function chatData(id) {
    const base = { rev: 0, running: false, status: "", started: Date.now(), items: [], queue: [], paused: false };
    if (id === "c1") {
      return { ...base, running: true, status: "Waiting for you", started: Date.now() - 222000, queue: [{ id: "q1", text: "Then update the screenshot in the README", route_by: "rules" }], items: [
        { id: "i1", kind: "user", text: "Add a dark mode that follows the system setting, with a toggle in the header. Keep theme.css the one place for colours." },
        { id: "i2", kind: "assistant", by: CLAUDE, text: "I'll look at how the styles and the header are set up first." },
        { id: "i3", kind: "tool", kind_of: "read", title: "src/styles/theme.css", status: "done", ok: true },
        { id: "i4", kind: "tool", kind_of: "read", title: "src/components/Header.tsx", status: "done", ok: true },
        { id: "i5", kind: "tool", kind_of: "search", title: "prefers-color-scheme", status: "done", ok: true, output: "src/styles/print.css:3: @media (prefers-color-scheme: light)" },
        { id: "i6", kind: "tool", kind_of: "edit", title: "src/styles/theme.css", status: "done", ok: true, diff: THEME_DIFF },
        { id: "i7", kind: "tool", kind_of: "write", title: "src/hooks/useTheme.ts", status: "done", ok: true, diff: HOOK_DIFF },
        { id: "i8", kind: "tool", kind_of: "edit", title: "src/components/Header.tsx", status: "done", ok: true, diff: HEADER_DIFF },
        { id: "u1", kind: "user", text: "make the toggle remember my choice", state: "done", reaction: "✅", route: "steer" },
        { id: "i9", kind: "assistant", by: CLAUDE, text: ANSWER },
        { id: "u2", kind: "user", text: "does prefers-color-scheme work on older Safari?", state: "answered", reaction: "💬", route: "side" },
        { id: "s1", kind: "side", parent: "u2", state: "done", tier: "quick", text: SIDE },
        { id: "u3", kind: "user", text: "and run the linter after the tests", state: "on_card", reaction: "⏸", route: "steer" },
        { id: "i10", kind: "approval", tool: "Bash", kind_of: "command", title: "npm test -- --watch=false", description: "Run the test suite", state: "waiting", suggestions: true, by: CLAUDE, notes: ["u3"] },
      ] };
    }
    if (id === "c3") {
      return { ...base, running: true, status: "Waiting for you", started: Date.now() - 64000, items: [
        { id: "p1", kind: "user", text: "Write tests for the Markdown parser in src/parse.py. Cover tables and nested lists." },
        { id: "p2", kind: "tool", kind_of: "read", title: "src/parse.py", status: "done", ok: true },
        { id: "p3", kind: "tool", kind_of: "list", title: "tests/", status: "done", ok: true },
        { id: "p4", kind: "assistant", by: { ...CLAUDE, model: "sonnet" }, text: "There are no tests yet, so I'll set them up. One question first:" },
        { id: "p5", kind: "approval", tool: "AskUserQuestion", state: "waiting", by: { ...CLAUDE, model: "sonnet" }, questions: [
          { header: "Test runner", question: "Which test runner should the project use?", options: [
            { label: "pytest (Recommended)", about: "Short tests, fixtures, the usual choice" }, { label: "unittest", about: "Built in, nothing to install" }] }] },
      ] };
    }
    if (id === "c4") {
      return { ...base, running: true, status: "Running npm run build", started: Date.now() - 212000, items: [
        { id: "k1", kind: "user", text: "The gallery takes 4 seconds to show. Make the images load faster." },
        { id: "k2", kind: "tool", kind_of: "read", title: "src/components/Gallery.tsx", status: "done", ok: true },
        { id: "k3", kind: "tool", kind_of: "edit", title: "src/components/Gallery.tsx", status: "done", ok: true, diff: "@@ -12,3 +12,3 @@\n-  <img src={photo.src} />\n+  <img src={photo.src} loading=\"lazy\" decoding=\"async\" width={photo.w} height={photo.h} />" },
        { id: "k4", kind: "tool", kind_of: "command", title: "npm run build", status: "running" },
      ] };
    }
    if (id === "c2") {
      return { ...base, items: [
        { id: "x1", kind: "user", text: "The contact form sends twice when you tap fast. Plan it, fix it, then have two reviewers check it." },
        { id: "x2", kind: "steps", run: { state: "done", steps: [
          { name: "Plan", model: { name: "Opus" }, task: "Find why it sends twice", state: "done" },
          { name: "Fix", model: { name: "Sonnet" }, task: "Turn the button off while it sends", state: "done" },
          { name: "Review: code", model: { name: "Opus" }, task: "Read the change", state: "done", stage: 2 },
          { name: "Review: tests", model: { name: "GPT-5.5" }, task: "Run and extend the tests", state: "done", stage: 2 },
        ] } },
        { id: "x3", kind: "assistant", by: { ...CLAUDE, model: "sonnet" }, text: "Fixed: the **Send** button turns off while the form sends, and a test taps it twice. Both reviewers agreed." },
        { id: "x4", kind: "done", seconds: 184, steps: 4 },
      ] };
    }
    return { ...base, items: [
      { id: "y1", kind: "user", text: "How does the sync engine decide which change wins?" },
      { id: "y2", kind: "assistant", by: { ...CLAUDE, model: "haiku" }, text: "### Last writer wins, per field\nEach field keeps a **timestamp** and the device that wrote it.\n\n1. A change arrives with its timestamps.\n2. For each field, the newer timestamp wins.\n3. A tie goes to the device with the smaller id, so every device agrees.\n\nSee `src/sync/merge.ts:42` for the comparison." },
      { id: "y3", kind: "done", seconds: 21 },
    ] };
  }
  const chats = new Map();
  const chatOf = (id) => {
    if (!chats.has(id)) {
      const d = chatData(id);
      d.items = d.items.map((item, n) => ({ ...item, rev: n + 1 }));
      d.rev = d.items.length;
      chats.set(id, d);
    }
    return chats.get(id);
  };
  let pulse = 1;
  function change(id, item) {
    const d = chatOf(id);
    d.rev += 1;
    pulse += 1;
    const at = d.items.findIndex((i) => i.id === item.id);
    const next = { ...(at >= 0 ? d.items[at] : {}), ...item, rev: d.rev };
    if (at >= 0) d.items[at] = next; else d.items.push(next);
  }
  const card = (id) => chatOf(id).items.find((i) => i.kind === "approval" && i.state === "waiting");

  function answer(id, item, decision, answers) {
    const d = chatOf(id);
    const asked = d.items.find((i) => i.id === item);
    if (!asked) return;
    change(id, { id: item, state: decision === "deny" ? "denied" : decision === "always" ? "always" : "allowed", answers: answers || {} });
    CHATS.find((c) => c.id === id).waiting = false;
    if (decision === "deny") { d.status = "Writing"; return; }
    if (id === "c3") {
      d.status = "Writing tests";
      change(id, { id: "p6", kind: "tool", kind_of: "write", title: "tests/test_parse.py", status: "running" });
      return;
    }
    d.status = "Running npm test";
    change(id, { id: "u3", state: "delivered" });
    change(id, { id: "i11", kind: "tool", kind_of: "command", title: "npm test -- --watch=false", status: "running" });
    setTimeout(() => {
      change(id, { id: "i11", status: "done", ok: true, output: "PASS  src/theme.test.ts\nPASS  src/header.test.tsx\n\nTests: 48 passed, 48 total\nTime:  3.2 s" });
      change(id, { id: "i12", kind: "tool", kind_of: "command", title: "npm run lint", status: "done", ok: true, output: "✔ No problems" });
      change(id, { id: "i13", kind: "assistant", by: CLAUDE, text: "All **48 tests** pass and the linter is happy. Now the toggle itself." });
      d.status = "Writing src/components/ThemeToggle.tsx";
    }, 1800);
  }

  function slim(c) {
    const d = chatOf(c.id);
    const waiting = card(c.id);
    return { id: c.id, status: d.status, seconds: (Date.now() - d.started) / 1000, needs: waiting ? [waiting] : [] };
  }

  /* The portfolio project on disk and in git. */
  const TREE = {
    "": [["src", "dir"], ["public", "dir"], ["docs", "dir"], ["README.md", 2140, "modified"], ["package.json", 1210], ["tsconfig.json", 540], [".gitignore", 96]],
    src: [["components", "dir"], ["hooks", "dir"], ["styles", "dir"], ["main.tsx", 412]],
    "src/components": [["Gallery.tsx", 2980], ["Header.tsx", 388, "modified"], ["Logo.tsx", 220], ["ThemeToggle.tsx", 640, "untracked"]],
    "src/hooks": [["useTheme.ts", 402, "added"]],
    "src/styles": [["theme.css", 1830, "modified"], ["print.css", 310]],
    public: [["logo.svg", 1210], ["favicon.ico", 4286]],
    docs: [["architecture.md", 3120]],
  };
  const ALL_FILES = Object.entries(TREE).flatMap(([dir, list]) => list.filter((e) => e[1] !== "dir").map((e) => (dir ? `${dir}/${e[0]}` : e[0])));
  const ALL_FOLDERS = Object.keys(TREE).filter(Boolean).map((d) => `${d}/`);
  const README = "# Portfolio\n\nMy photo portfolio: a fast, small site built with **React** and Vite.\n\n## Run it\n\n```bash\nnpm install\nnpm run dev\n```\n\n## Pages\n\n| Page | Path |\n| --- | --- |\n| Home | `/` |\n| Gallery | `/gallery` |\n| Contact | `/contact` |\n\n> The dark mode follows your system setting; the toggle in the header overrides it.\n\n- [x] Gallery with lazy images\n- [x] Contact form\n- [ ] Dark mode screenshot\n";
  const SOURCE = {
    "src/styles/theme.css": ":root {\n  --bg: #ffffff;\n  --text: #111827;\n  --card: #f4f5f7;\n  --accent: #6d5cf6;\n}\n@media (prefers-color-scheme: dark) {\n  :root {\n    --bg: #0f1115;\n    --text: #eceef3;\n    --card: #181b22;\n  }\n}\n:root[data-theme=\"dark\"] {\n  --bg: #0f1115;\n  --text: #eceef3;\n}\n\nbody {\n  margin: 0;\n  font-family: system-ui, sans-serif;\n  background: var(--bg);\n  color: var(--text);\n  transition: background 0.2s;\n}\n\n.card {\n  background: var(--card);\n  border-radius: 12px;\n  padding: 16px;\n}",
    "src/hooks/useTheme.ts": "import { useEffect, useState } from \"react\";\n\nexport function useTheme() {\n  const [theme, setTheme] = useState(() => localStorage.getItem(\"theme\") || \"system\");\n  useEffect(() => {\n    const root = document.documentElement;\n    if (theme === \"system\") delete root.dataset.theme;\n    else root.dataset.theme = theme;\n    localStorage.setItem(\"theme\", theme);\n  }, [theme]);\n  return [theme, setTheme];\n}",
  };
  const LOGO = `data:image/svg+xml;utf8,${encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="480" height="300" viewBox="0 0 480 300"><defs><linearGradient id="g" x1="0" x2="1" y1="0" y2="1"><stop offset="0" stop-color="#7c5cff"/><stop offset="1" stop-color="#2dd4bf"/></linearGradient></defs><rect width="480" height="300" rx="36" fill="url(#g)"/><circle cx="150" cy="150" r="62" fill="none" stroke="#fff" stroke-width="14"/><circle cx="150" cy="150" r="22" fill="#fff"/><text x="240" y="170" font-family="Segoe UI, sans-serif" font-size="56" font-weight="700" fill="#fff">folio</text></svg>')}`;
  const CHANGES = {
    branch: "feature/dark-mode", ahead: 2, behind: 0, conflicts: [],
    staged: [{ path: "src/hooks/useTheme.ts", status: "A" }],
    unstaged: [{ path: "src/styles/theme.css", status: "M" }, { path: "src/components/Header.tsx", status: "M" }, { path: "README.md", status: "M" }],
    untracked: [{ path: "src/components/ThemeToggle.tsx" }],
  };
  const DIFFS = { "src/styles/theme.css": THEME_DIFF, "src/hooks/useTheme.ts": HOOK_DIFF, "src/components/Header.tsx": HEADER_DIFF,
    "README.md": "@@ -18,3 +18,4 @@\n - [x] Gallery with lazy images\n - [x] Contact form\n+- [ ] Dark mode screenshot\n",
    "src/components/ThemeToggle.tsx": "@@ -0,0 +1,9 @@\n+import { useTheme } from \"../hooks/useTheme\";\n+\n+export function ThemeToggle() {\n+  const [theme, setTheme] = useTheme();\n+  const next = theme === \"dark\" ? \"light\" : \"dark\";\n+  return <button onClick={() => setTheme(next)} aria-label={`Use the ${next} theme`}>◐</button>;\n+}" };
  const H = 3600;
  const COMMITS = [
    ["Add the theme toggle", "You", 0.3, 1, 1, { down: [[1, 1]], through: [] }, [{ name: "feature/dark-mode", kind: "head" }], true, true],
    ["Follow the system colour scheme", "You", 0.9, 1, 1, { up: [[1, 1]], down: [[1, 1]] }, [], false, true],
    ["Fix a typo in the footer", "Sam", 3, 0, 0, { down: [[0, 0]], through: [[1, 1]] }, [{ name: "main", kind: "head" }, { name: "origin/main", kind: "remote" }]],
    ["Merge pull request #42 from fix/contact-form", "Sam", 5, 0, 0, { up: [[0, 0]], down: [[0, 0], [2, 2]], through: [[1, 1]] }, []],
    ["Turn the send button off while sending", "You", 26, 2, 2, { up: [[2, 2]], down: [[2, 2]], through: [[0, 0], [1, 1]] }, []],
    ["Update dependencies", "Sam", 30, 0, 0, { up: [[0, 0], [1, 1]], down: [[0, 0]], through: [[2, 2]] }, [{ name: "v1.4.0", kind: "tag" }]],
    ["Send the contact form only once", "You", 50, 2, 2, { up: [[2, 2]], down: [[0, 2]], through: [[0, 0]] }, []],
    ["Add the projects page", "You", 70, 0, 0, { up: [[0, 0]], down: [[0, 0]] }, []],
    ["Lazy-load the gallery images", "Sam", 96, 0, 0, { up: [[0, 0]], down: [[0, 0]] }, []],
    ["Write the about page", "You", 140, 0, 0, { up: [[0, 0]], down: [[0, 0]] }, [{ name: "v1.3.0", kind: "tag" }]],
    ["Set up Vite and React", "You", 300, 0, 0, { up: [[0, 0]] }, []],
  ].map(([subject, author, hours, lane, colour, lines, refs, head, unpushed], n) => {
    const hash = (0x9f3a2c1 + n * 0x1b7d3).toString(16).padStart(7, "0") + "e4d1c0b2a39f8e7d6c5b4a3928170615";
    return { hash, short: hash.slice(0, 7), subject, author, time: now - hours * H, refs, head: Boolean(head), unpushed: Boolean(unpushed),
      graph: { lane, colour, through: lines.through || [], up: lines.up || [], down: lines.down || [] } };
  });
  const TERMINAL = [
    { n: 1, kind: "cmd", text: "› npm run build" },
    { n: 2, text: "vite v6.2.0 building for production..." },
    { n: 3, text: "✓ 214 modules transformed." },
    { n: 4, kind: "dim", text: "dist/index.html                  0.46 kB │ gzip:  0.30 kB" },
    { n: 5, kind: "dim", text: "dist/assets/index-4f1c2a.css     8.12 kB │ gzip:  2.31 kB" },
    { n: 6, kind: "dim", text: "dist/assets/index-b81e9d.js    146.90 kB │ gzip: 47.08 kB" },
    { n: 7, text: "✓ built in 2.14s" },
    { n: 8, kind: "cmd", text: "› git status --short" },
    { n: 9, text: "A  src/hooks/useTheme.ts" },
    { n: 10, text: " M src/styles/theme.css" },
    { n: 11, text: " M src/components/Header.tsx" },
    { n: 12, text: "?? src/components/ThemeToggle.tsx" },
  ];
  let termLines = TERMINAL.slice();
  const MODELS = [
    { account: "claude", name: "Claude (Max plan)", ready: true, models: [{ id: "opus", name: "Opus" }, { id: "sonnet", name: "Sonnet" }, { id: "haiku", name: "Haiku" }] },
    { account: "chatgpt", name: "ChatGPT (Plus)", ready: true, models: [{ id: "gpt-5.5-codex", name: "GPT-5.5 Codex" }, { id: "gpt-5.5", name: "GPT-5.5" }] },
    { account: "antigravity", name: "Antigravity", ready: false, models: [] },
  ];

  function codohApi(method, path, body = {}) {
    const url = new URL(path, "http://demo");
    const p = url.pathname;
    const arg = (k) => url.searchParams.get(k) || "";
    if (p === "/api/codoh") {
      const live = CHATS.filter((c) => c.running).map(slim);
      return { ok: true, chats: CHATS, live, pulse: String(pulse), limited: "",
        folders: [{ path: PORTFOLIO, name: "portfolio", chats: CHATS.filter((c) => c.folder === PORTFOLIO).length },
          { path: NOTES, name: "notes-app", chats: CHATS.filter((c) => c.folder === NOTES).length }] };
    }
    if (p === "/api/codoh/chat") {
      const c = CHATS.find((x) => x.id === arg("id"));
      if (!c) return { ok: false, error: "That chat is gone." };
      const d = chatOf(c.id);
      const since = Number(arg("since") || 0);
      return { ok: true, chat: c, rev: d.rev, running: d.running, status: d.status, seconds: (Date.now() - d.started) / 1000,
        queue_items: d.queue, paused: d.paused, items: d.items.filter((i) => i.rev > since) };
    }
    if (p === "/api/codoh/folder") return { ok: true, git: arg("folder") === PORTFOLIO ? { branch: "feature/dark-mode", changed: 5 } : { branch: "main", changed: 0 } };
    if (p === "/api/codoh/models") return { ok: true, accounts: MODELS };
    if (p === "/api/codoh/find") {
      if (arg("all")) return { ok: true, files: ALL_FILES, folders: ALL_FOLDERS };
      const words = arg("q").toLowerCase();
      return { ok: true, files: ALL_FILES.filter((f) => f.toLowerCase().includes(words)) };
    }
    if (p === "/api/codoh/tree") {
      const rel = arg("rel");
      return { ok: true, entries: (TREE[rel] || []).map(([name, size, state]) => ({ name, path: rel ? `${rel}/${name}` : name,
        kind: size === "dir" ? "dir" : "file", size: size === "dir" ? 0 : size, state: state || "" })) };
    }
    if (p === "/api/codoh/file") {
      const file = arg("path");
      if (arg("as") === "image") return { ok: true, url: LOGO };
      if (arg("as") === "doc") return { ok: true, text: file === "README.md" ? README : "# Architecture\n\nThe site is **static**: Vite builds it, and a CDN serves it." };
      const text = SOURCE[file] || DIFFS[file] && DIFFS[file].split("\n").filter((l) => l.startsWith("+")).map((l) => l.slice(1)).join("\n") || "// (demo file)";
      const lines = text.split("\n");
      return { ok: true, lines, lang: file.split(".").pop(), start: 1, end: lines.length, total: lines.length, truncated: false };
    }
    if (p === "/api/codoh/changes") return { ok: true, ...CHANGES };
    if (p === "/api/codoh/diff") {
      if (arg("commit")) return { ok: true, text: DIFFS[arg("path")] || THEME_DIFF };
      return { ok: true, text: DIFFS[arg("path")] || "" };
    }
    if (p === "/api/codoh/log") {
      const words = arg("search").toLowerCase();
      const found = COMMITS.filter((c) => !words || `${c.subject} ${c.author} ${c.hash}`.toLowerCase().includes(words));
      const skip = Number(arg("skip") || 0);
      return { ok: true, commits: found.slice(skip, skip + 60), more: false, width: 3 };
    }
    if (p === "/api/codoh/show") {
      const c = COMMITS.find((x) => x.hash === arg("commit")) || COMMITS[0];
      return { ok: true, ...c, message: `${c.subject}\n\nThe header gets a button that switches between light and dark; the choice is kept\nin localStorage, and "system" follows the operating system.`,
        files: [{ path: "src/components/ThemeToggle.tsx", state: "A", added: 7, removed: 0 }, { path: "src/components/Header.tsx", state: "M", added: 2, removed: 0 }, { path: "src/styles/theme.css", state: "M", added: 12, removed: 1 }] };
    }
    if (p === "/api/codoh/term/list") return { ok: true, terminals: [{ id: "t1", name: "npm" }, { id: "t2", name: "git" }], active_id: "t1" };
    if (p === "/api/codoh/term/poll") {
      const since = Number(arg("since") || 0);
      return { ok: true, cwd: PORTFOLIO, lines: termLines.filter((l) => l.n > since) };
    }
    if (p === "/api/codoh/term") {
      if (body.op === "run") {
        const n = termLines.length;
        termLines.push({ n: n + 1, kind: "cmd", text: `› ${body.command}` }, { n: n + 2, text: "(the demo only pretends)" });
      }
      if (body.op === "clear") termLines = [];
      return { ok: true, id: "t3" };
    }
    if (p === "/api/codoh/git") {
      const op = body.op;
      if (op === "ai_message") return { ok: true, message: "Add a dark mode with a header toggle\n\nThe colours follow the system; the toggle overrides it and is remembered." };
      if (op === "branches") return { ok: true, local: [{ name: "feature/dark-mode", current: true, upstream: "origin/feature/dark-mode" }, { name: "main", upstream: "origin/main" }, { name: "fix/contact-form" }] };
      if (op === "discard" || op === "hunk_discard") return { ok: true, undo: "demo-undo" };
      if (op === "commit") return { ok: true, subject: String((body.args || {}).message || "").split("\n")[0] };
      return { ok: true };
    }
    if (p === "/api/codoh/answer") { answer(body.id, body.item, body.decision, body.answers); return { ok: true }; }
    if (p === "/api/codoh/send") {
      const d = chatOf(body.id);
      const route = body.route || "";
      if (d.running && route === "after") { d.queue.push({ id: `q${Date.now()}`, text: body.text }); pulse++; return { ok: true, queued: true }; }
      if (d.running && route === "side") {
        const n = d.rev + 1;
        change(body.id, { id: `u${n}`, kind: "user", text: body.text, state: "answering", reaction: "💬", route: "side" });
        change(body.id, { id: `s${n}`, kind: "side", parent: `u${n}`, state: "thinking", tier: "quick", text: "" });
        setTimeout(() => { change(body.id, { id: `u${n}`, state: "answered" }); change(body.id, { id: `s${n}`, state: "done", text: "Yes: the toggle keeps **system**, **light** or **dark** in `localStorage`, so it survives a reload." }); }, 1400);
        return { ok: true };
      }
      if (d.running) { change(body.id, { id: `u${d.rev + 1}`, kind: "user", text: body.text, attachments: body.attachments || [], state: "pending", reaction: "👀", route: "steer" }); return { ok: true }; }
      change(body.id, { id: `u${d.rev + 1}`, kind: "user", text: body.text, attachments: body.attachments || [] });
      d.running = true; d.status = "Thinking"; d.started = Date.now();
      CHATS.find((c) => c.id === body.id).running = true;
      return { ok: true };
    }
    if (p === "/api/codoh/stop") {
      const d = chatOf(body.id);
      d.running = false;
      CHATS.find((c) => c.id === body.id).running = false;
      change(body.id, { id: `n${d.rev + 1}`, kind: "note", text: d.queue.length ? `Stopped. ${d.queue.length} waiting.` : "Stopped.", queue_paused: Boolean(d.queue.length) });
      d.paused = Boolean(d.queue.length);
      return { ok: true };
    }
    if (p === "/api/codoh/queue") {
      const d = chatOf(body.id);
      const at = d.queue.findIndex((e) => e.id === body.entry);
      if (body.op === "clear") { d.queue = []; d.paused = false; }
      if (body.op === "remove" && at >= 0) d.queue.splice(at, 1);
      if (body.op === "edit" && at >= 0) d.queue[at].text = body.text;
      if (body.op === "move" && at >= 0) d.queue.splice(body.index, 0, d.queue.splice(at, 1)[0]);
      if (body.op === "send_now" && at >= 0) d.queue[at].now = true;
      if (body.op === "resume") { d.paused = false; const e = d.queue.shift(); if (e) codohApi("POST", "/api/codoh/send", { id: body.id, text: e.text }); }
      pulse++;
      return { ok: true };
    }
    if (p === "/api/codoh/route") { change(body.id, { id: body.item, route: body.route, state: { steer: "pending", side: "answered", noted: "noted", after: "queued" }[body.route] || "pending" }); return { ok: true }; }
    if (p === "/api/codoh/side") { change(body.id, { id: body.card, sent: body.how }); return { ok: true }; }
    if (p === "/api/codoh/attach") return { ok: true, attachment: { name: body.name, path: `C:/Users/you/AppData/Codoh/attachments/${body.name}` } };
    if (p === "/api/codoh/dictate") return { ok: true, text: "and make the toggle fade between the two themes" };
    if (p === "/api/codoh/configure") { Object.assign(CHATS.find((c) => c.id === body.id) || {}, body); return { ok: true }; }
    if (p === "/api/codoh/rename") { Object.assign(CHATS.find((c) => c.id === body.id) || {}, { title: body.title, title_by: "user" }); return { ok: true }; }
    if (p === "/api/codoh/name") { setTimeout(() => Object.assign(CHATS.find((c) => c.id === body.id) || {}, { title: "Dark mode with a header toggle", title_by: "ai" }), 900); return { ok: true }; }
    if (p === "/api/codoh/delete") { const at = CHATS.findIndex((c) => c.id === body.id); if (at >= 0) CHATS.splice(at, 1); return { ok: true }; }
    if (p === "/api/codoh/remove_project") { for (let n = CHATS.length - 1; n >= 0; n--) if (CHATS[n].folder === body.folder) CHATS.splice(n, 1); return { ok: true }; }
    if (p === "/api/codoh/new") {
      const id = `c${CHATS.length + 10}`;
      CHATS.unshift({ id, title: body.text ? body.text.slice(0, 40) : "New chat", folder: body.folder, where: body.folder.split("/").pop(), agent: body.account === "chatgpt" ? "codex" : "claude",
        account: body.account || "claude", model: body.model || "opus", mode: body.mode, updated: Date.now() / 1000, running: Boolean(body.text) });
      chats.set(id, { rev: 0, running: Boolean(body.text), status: "Thinking", started: Date.now(), items: [], queue: [], paused: false });
      if (body.text) change(id, { id: "n1", kind: "user", text: body.text });
      return { ok: true, chat: id };
    }
    return { ok: true };
  }

  // What the demo puts on the board, a part at a time.
  const BOARD = [
    "## Merge sort",
    "Split the list in half, sort each half, then **merge** the two sorted halves.",
    ["```mermaid", "graph TD", "  A[8 3 5 1] --> B[8 3]", "  A --> C[5 1]", "  B --> D[3 8]", "  C --> E[1 5]",
      "  D --> F[1 3 5 8]", "  E --> F", "```"].join("\n"),
    "Time: $O(n \\log n)$, because there are $\\log_2 n$ levels and each one does $n$ work.",
  ];

  // A made-up picture of the computer's screen: a desktop with a music app open.
  function picture() {
    const rows = ["Morning jazz", "Focus beats", "Late night piano", "Coffee house", "Sunday soul", "Rainy day"]
      .map((name, i) => `<rect x='470' y='${330 + i * 74}' width='960' height='62' rx='8' fill='${i === 0 ? "#1f3a2e" : "#181818"}'/>`
        + `<text x='500' y='${369 + i * 74}' fill='${i === 0 ? "#4ade80" : "#e5e5e5"}' font-size='24'>${i + 1}.  ${name}</text>`).join("");
    const svg = `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1600 1000' font-family='Segoe UI, Arial, sans-serif'>`
      + "<rect width='1600' height='1000' fill='#22384d'/><rect x='120' y='60' width='1360' height='850' rx='14' fill='#121212'/>"
      + "<rect x='120' y='60' width='1360' height='46' rx='14' fill='#1f1f1f'/><text x='150' y='91' fill='#ccc' font-size='19'>Music</text>"
      + "<rect x='120' y='106' width='310' height='804' fill='#0a0a0a'/><text x='160' y='170' fill='#fff' font-size='26' font-weight='700'>Home</text>"
      + "<text x='160' y='220' fill='#9ca3af' font-size='22'>Search</text><text x='160' y='265' fill='#9ca3af' font-size='22'>Your library</text>"
      + "<rect x='470' y='140' width='150' height='150' rx='10' fill='#0d9668'/><text x='650' y='200' fill='#fff' font-size='44' font-weight='800'>Jazz for the evening</text>"
      + `<text x='650' y='250' fill='#9ca3af' font-size='22'>Playlist · 6 songs</text>${rows}`
      + "<rect x='0' y='952' width='1600' height='48' fill='#0b1220'/><circle cx='800' cy='976' r='12' fill='#60a5fa'/></svg>";
    return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
  }

  // Abdoh's own settings, as the computer would send them.
  const n = (key, label, value, low, high, step, unit, help = "") => ({ key, label, value, low, high, step, unit, help, kind: "number", choices: [] });
  const b = (key, label, value, help = "") => ({ key, label, value, help, kind: "bool", choices: [] });
  const c = (key, label, value, choices, help = "") => ({ key, label, value, help, kind: "choice", choices });
  const SETTINGS = [
    { title: "Voice", settings: [n("tts_rate", "Speed", 175, 120, 260, 5, "words a minute", "How fast Abdoh talks."),
      c("piper_voice_en", "English voice", "en_US-lessac-medium", [["en_US-lessac-medium", "Lessac (American)"], ["en_GB-jenny_dioco-medium", "Jenny Dioco (British)"]], "Abdoh's voice in English.")] },
    { title: "Conversation", settings: [c("confirm_actions", "When it does something for you", "sound", [["sound", "A short sound"], ["words", "Say what it did"]], "After “open Spotify”: a short sound, or it says what it did."),
      n("claude.voice_reply_max_sentences", "Longest spoken answer", 4, 1, 20, 1, "sentences", "How many sentences an answer may have, at most."),
      b("voice_interrupts", "Stop when I start talking", true, "Abdoh goes quiet as soon as it hears you."),
      c("voice_interrupt_sensitivity", "How easily your voice stops Abdoh", "medium", [["low", "Low"], ["medium", "Medium"], ["high", "High"]], "Higher reacts sooner; lower is for loud rooms."),
      b("duck_others", "Lower other sounds while I talk to Abdoh", true, "Music and videos go quieter while Abdoh listens and answers.")] },
    { title: "Memory", settings: [b("memory", "Remember things about me", true, "Abdoh remembers what you tell it."), n("conversation_days", "How long conversations are kept", 7, 1, 30, 1, "days")] },
  ];

  // The timers and reminders running (the controls), and one ringing with ?demo=alarm.
  let alarms = [
    { id: "t1", kind: "timer", text: "10 minute timer", at: now + 9 * 60 + 20, phone: "demo-phone" },
    { id: "r1", kind: "reminder", text: "call the dentist", at: now + 2 * 3600 + 25 * 60, phone: "" },
  ];
  if (kind === "alarm") later(1200, { type: "alarm", text: "Your 10 minute timer is done.", for: "demo-phone", notified: false });

  // Your commands (the controls), in the Commands page's order.
  const COMMANDS = [
    { name: "Good morning", phrase: "good morning", icon: "say", slots: [] },
    { name: "Focus time", phrase: "focus time", icon: "mode", slots: [] },
    { name: "Open my email", phrase: "open my email", icon: "open_url", slots: [] },
    { name: "Movie night", phrase: "movie night", icon: "lamp", slots: [] },
    { name: "Search YouTube", phrase: "search youtube for {query}", icon: "play_youtube", slots: ["query"] },
    { name: "Tea timer", phrase: "tea timer", icon: "timer", slots: [] },
  ];

  // The lamps (the controls), as the computer would send them.
  const LAMPS = [
    { id: "a8bb50000001", name: "Desk lamp", kind: "colour", answers: true, how: "warm white 60%", on: true, level: 60 },
    { id: "a8bb50000002", name: "Ceiling light", kind: "white", answers: true, how: "off", on: false, level: 100 },
    { id: "a8bb50000003", name: "Floor lamp", kind: "colour", answers: true, how: "scene ocean 45%", on: true, level: 45 },
    { id: "a8bb50000004", name: "Hall lamp", kind: "dimmable", answers: false, how: "", on: false, level: 100 },
  ];
  const LAMP_OPTIONS = {
    colours: [["red", "#ff0000"], ["orange", "#ff8c00"], ["gold", "#ffd700"], ["green", "#00c853"], ["teal", "#008080"],
      ["sky blue", "#4fc3f7"], ["blue", "#0000ff"], ["purple", "#800080"], ["pink", "#ff69b4"]],
    whites: [["candle", 2200], ["warm", 2700], ["neutral", 4000], ["cool", 6500]],
    scenes: ["Ocean", "Sunset", "Party", "Fireplace", "Cozy", "Forest", "Relax", "Focus", "TV time", "Night light"]
      .map((name, i) => ({ name, kinds: i > 7 ? ["colour", "white", "dimmable"] : ["colour"] })),
  };

  // What "you" say into the demo's microphone, in turn (a call goes on with the next).
  const SAID = ["help me plan dinner tonight", "yes, the quick steps please", "turn off the desk lamp"];
  let said = 0;

  window.AbdohDemo = {
    key: () => (kind === "pair" || kind === "install" ? null : "demo-key"),
    picture,
    async api(method, path, body) {
      await new Promise((r) => setTimeout(r, 60));
      if (path === "/api/pair") return { key: "demo-key" };
      if (path === "/api/state") {
        return { boot: "demo", seq, history, status: "Listening", phone: "iPhone", phone_id: "demo-phone",
          ai: { name: "Claude", label: "Claude", status: "Pro subscription" }, mode: kind === "empty" ? "" : "Work" };
      }
      if (path.startsWith("/api/events")) {
        if (kind === "offline") throw new TypeError("Failed to fetch");
        const after = Number(new URL(path, location.href).searchParams.get("after") || 0);
        if (!events.some((e) => e.seq > after)) await new Promise((r) => { waiting = r; setTimeout(r, 25000); });
        return { boot: "demo", seq, events: events.filter((e) => e.seq > after) };
      }
      if (path === "/api/text") {
        const text = (body.files || []).length ? `${body.text} [sent homework.jpg]`.trim() : body.text;
        answer(text);
        return { ok: true, text };
      }
      if (path === "/api/clipboard") return { ok: true, text: method === "GET" ? "Meeting moved to 3 pm, room 2.14" : "" };
      if (path.includes("over=1")) { // talked over the answer on a call: something new
        const heard = "actually, make it vegetarian";
        setTimeout(() => answer(heard), 700);
        return { ok: true, text: heard, kind: "request", heard: "request" };
      }
      if (path.startsWith("/api/voice")) {
        const heard = SAID[said++ % SAID.length];
        setTimeout(() => answer(heard), 700);
        return { ok: true, text: heard };
      }
      if (path === "/api/screen") return { ok: true, id: "demo" };
      if (path === "/api/camera") return { ok: true, id: "demo-camera" };
      if (path === "/api/commands") return { ok: true, commands: COMMANDS };
      if (path === "/api/lamps") return { ok: true, lamps: LAMPS, options: LAMP_OPTIONS };
      if (path === "/api/lamp") return { ok: true };
      if (path === "/api/push") return { ok: true, key: "demo", on: method === "POST" ? !body.off : kind === "notify" };
      if (path === "/api/settings" && method === "GET") return { ok: true, sections: SETTINGS };
      if (path === "/api/settings") return { ok: true, text: `${body.key}: ${body.value}`, restart: false };
      if (path === "/api/live/screens") {
        return { ok: true, control: kind !== "nocontrol", screens: [{ id: "1", label: "Screen 1 · Laptop screen", primary: true },
          { id: "2", label: "Screen 2 · HP 32f", primary: false }, { id: "3", label: "Screen 3 · LG Ultrawide", primary: false }] };
      }
      if (path === "/api/board_pdf") {
        later(1600, { type: "file", id: "demo-pdf", src: "#", name: "Board 2026-11-28 21.40.pdf", size: 184320, kind: "pdf", for: "demo-phone" });
        return { ok: true };
      }
      if (path.startsWith("/api/codoh")) return codohApi(method, path, body);
      if (path === "/api/stop") { push({ type: "status", text: "Listening" }); return { ok: true }; }
      if (path === "/api/controls") return { modes: ["Work", "Movie night", "Focus", "Gaming"], mode: kind === "empty" ? "" : "Work", alarms };
      if (path === "/api/control" && body.kind === "cancel") {
        alarms = alarms.filter((a) => a.id !== body.value);
        return { ok: true };
      }
      if (path === "/api/control" && body.kind === "mode") {
        push({ type: "mode", name: body.value });
        push({ type: "history", line: `Abdoh: ${body.value ? `${body.value} mode is on.` : "Back to normal."}` });
      }
      return { ok: true };
    },
  };

  // &show=call or &show=screen: press the buttons a person would, once the page is up
  const show = new URLSearchParams(location.search).get("show");
  if (show || new URLSearchParams(location.search).has("open")) { // a screenshot: no half-finished fades
    const still = document.createElement("style");
    still.textContent = "*, *::before, *::after { transition: none !important; animation: none !important; }";
    document.head.appendChild(still);
  }
  const press = (id, ms) => new Promise((done) => setTimeout(() => { const b = document.getElementById(id); if (b) b.click(); done(); }, ms));
  if (show === "call") press("call-button", 900);
  if (show === "screen") press("controls-button", 900).then(() => press("see-screen", 500)).then(() => press("live-control", 2600));
})();
