/* Offline demo backend for standalone Codoh Phone PWA (?demo, ?demo=pair, ?demo=install, ?demo=offline). */
"use strict";

(() => {
  const kind = new URLSearchParams(location.search).get("demo") || "";
  const now = Date.now() / 1000;
  const PORTFOLIO = "C:/code/portfolio";
  const NOTES = "C:/code/notes-app";
  const GENERAL = "C:/Users/you/Documents/Codoh/No project";
  const CLAUDE = { agent: "claude", account: "claude", model: "opus" };
  const CHATS = [
    { id: "c1", title: "Add a dark mode", folder: PORTFOLIO, where: "portfolio", agent: "claude", account: "claude", model: "opus", mode: "ask", updated: now - 40, running: true, waiting: true },
    { id: "c4", title: "Speed up the image loader", folder: PORTFOLIO, where: "portfolio", agent: "codex", account: "chatgpt", model: "gpt-5.5-codex", mode: "auto_edit", updated: now - 20, running: true },
    { id: "c3", title: "Write tests for the parser", folder: NOTES, where: "notes-app", agent: "claude", account: "claude", model: "sonnet", mode: "ask", updated: now - 300, running: true, waiting: true },
    { id: "c2", title: "Fix the contact form", folder: PORTFOLIO, where: "portfolio", agent: "claude", account: "claude", model: "sonnet", mode: "auto_edit", updated: now - 7200, running: false, unread: true },
  ];

  let prompts = [
    { id: "p1", name: "Explain it simply", text: "Explain {what} as if I were new here, with one example.", project: "" },
    { id: "p2", name: "Review my changes", text: "Look through the changes I haven't committed yet. Tell me about bugs, most important first.", project: "" }];

  // ?computers: a second computer's project and chats (codoh/machines.py)
  const PC = "~3f9a01bc~", API = `${PC}D:/work/notes-api`;
  const withPc = new URLSearchParams(location.search).has("computers");
  const moves = [];
  if (withPc) {
    CHATS.push({ id: `${PC}p1`, title: "Add full-text search", folder: API, where: "notes-api", on: "Studio PC", agent: "claude", account: "claude", model: "opus", mode: "ask", updated: now - 200, running: false });
    CHATS.push({ id: `${PC}p2`, title: "Speed up the export", folder: API, where: "notes-api", on: "Studio PC", agent: "codex", account: "chatgpt", model: "gpt-5.5-codex", mode: "ask", updated: now - 90000, running: false });
  }

  const resets = new Date(); resets.setHours(resets.getHours() + 2, 10, 0, 0);
  const LIMIT_AT = `${resets.getHours() % 12 || 12}:10 ${resets.getHours() < 12 ? "AM" : "PM"}`;
  if (new URLSearchParams(location.search).get("chat") === "c5" || kind === "limit") {  // ?demo&chat=c5
    CHATS.push({ id: "c5", title: "Sync the notes", folder: NOTES, where: "notes-app", agent: "claude", account: "claude", model: "opus", mode: "auto_edit", updated: now - 90, running: false, goes_on_at: resets / 1000 + 60 });
  }

  const THEME_DIFF = "@@ -8,6 +8,12 @@ :root {\n :root {\n   --bg: #ffffff;\n   --text: #111827;\n+  --card: #f4f5f7;\n }\n+@media (prefers-color-scheme: dark) {\n+  :root { --bg: #0f1115; --text: #eceef3; }\n+}";
  const HOOK_DIFF = "@@ -0,0 +1,10 @@\n+import { useState } from \"react\";\n+export function useTheme() {\n+  return useState(\"system\");\n+}";

  const LINT = "> portfolio@1.4.0 lint\n> eslint src\n\n48 files checked, no problems.";

  function chatData(id) {
    const base = { rev: 0, running: false, status: "", started: Date.now(), items: [], queue: [], paused: false };
    if (id === "c1") {
      return {
        ...base,
        running: true,
        status: "Waiting for you",
        started: Date.now() - 180000,
        queue: [{ id: "q1", text: "Then update the README screenshot" }],
        items: [
          { id: "i1", kind: "user", text: "Add a dark mode that follows the system setting, with a toggle in the header." },
          { id: "i2", kind: "assistant", by: CLAUDE, text: "I updated `src/styles/theme.css` and added `src/hooks/useTheme.ts`." },
          { id: "i3", kind: "tool", kind_of: "edit", title: "src/styles/theme.css", status: "done", ok: true, diff: THEME_DIFF },
          { id: "i3b", kind: "tool", kind_of: "command", title: "npm run lint", status: "done", ok: true, output_size: LINT.length },
          { id: "i4", kind: "approval", tool: "Bash", kind_of: "command", title: "npm test -- --watch=false", description: "Run the test suite", state: "waiting", suggestions: true, by: CLAUDE },
        ],
      };
    }
    if (id === "c3") {
      return {
        ...base,
        running: true,
        status: "Waiting for you",
        started: Date.now() - 60000,
        items: [
          { id: "p1", kind: "user", text: "Write tests for the Markdown parser." },
          { id: "p2", kind: "approval", tool: "AskUserQuestion", state: "waiting", by: { ...CLAUDE, model: "sonnet" }, questions: [
            { header: "Test runner", question: "Which test runner should we use?", options: [
              { label: "pytest (Recommended)", about: "Fast, concise tests" },
              { label: "unittest", about: "Standard library" },
            ] },
          ] },
        ],
      };
    }
    if (id === "c2" && new URLSearchParams(location.search).has("copy")) {  // it works in its own copy (?copy)
      return {
        ...base,
        copy: { state: "ready", error: "", offer: { files: [".env", "config.local.json"] }, open: [], branch: "codoh/copy-4f1c9a" },
        items: [
          { id: "y1", kind: "user", text: "Add a dark mode, with a switch in the settings" },
          { id: "y2", kind: "assistant", by: CLAUDE, text: "Dark mode is in, with a switch in **Settings → Appearance**." },
          { id: "y3", kind: "done", seconds: 212 },
          { id: "y4", kind: "copy", state: "ready", files: 6, added: 148, removed: 23, names: [], view: "" },
        ],
      };
    }
    if (id === "c5") {  // a used-up limit stopped it
      return {
        ...base,
        paused: true,
        queue: [{ id: "q1", text: "then write the tests for it" }],
        items: [
          { id: "l1", kind: "user", text: "Keep the notes in sync between the phone and the computer." },
          { id: "l2", kind: "assistant", by: CLAUDE, text: "I'll add a small sync queue next to `store/notes.ts`, so changes made offline go up later." },
          { id: "l3", kind: "tool", kind_of: "edit", title: "store/syncQueue.ts", status: "done", ok: true, diff: HOOK_DIFF },
          { id: "l4", kind: "wait", text: `Claude's limit is used up until ${LIMIT_AT}.`, then: "It goes on by itself then.", on: true, state: "waiting", clock: `at ${LIMIT_AT}` },
        ],
      };
    }
    return {
      ...base,
      items: [
        { id: "x1", kind: "user", text: "Fix the double-submit bug in the contact form." },
        { id: "x2", kind: "assistant", by: CLAUDE, text: "Disabled the submit button while sending and added a regression test." },
        { id: "x3", kind: "done", seconds: 92 },
      ],
    };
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
  let seq = 0;
  function change(id, item) {
    const d = chatOf(id);
    d.rev += 1;
    pulse += 1;
    const at = d.items.findIndex((i) => i.id === item.id);
    const next = { ...(at >= 0 ? d.items[at] : {}), ...item, rev: d.rev };
    if (at >= 0) d.items[at] = next;
    else d.items.push(next);
  }

  const MODELS = [
    { account: "claude", name: "Claude (Max plan)", ready: true, models: [{ id: "opus", name: "Opus", efforts: ["low", "medium", "high", "xhigh", "max"] }, { id: "sonnet", name: "Sonnet", efforts: ["low", "medium", "high", "max"] }] },
    { account: "chatgpt", name: "ChatGPT (Plus)", ready: true, models: [{ id: "gpt-5.5-codex", name: "GPT-5.5 Codex" }] },
  ];
  const TREE = {
    "": [["shots", "dir"], ["src", "dir"], ["README.md", 1240, "modified"], ["package.json", 820]],
    src: [["theme.css", 940, "modified"], ["useTheme.ts", 320, "added"]],
    shots: [["home-dark.png", 412000]],
  };
  const ALL_FILES = ["README.md", "package.json", "src/theme.css", "src/useTheme.ts"];
  const picture = new URLSearchParams(location.search).get("change") === "picture";  // ?change=picture: a changed one
  const CHANGES = {
    branch: "feature/dark-mode",
    ahead: 1,
    behind: 0,
    conflicts: [],
    staged: [{ path: "src/useTheme.ts", status: "A" }],
    unstaged: [{ path: "src/theme.css", status: "M" }, ...(picture ? [{ path: "shots/home-dark.png", state: "changed" }] : [])],
    untracked: [],
  };
  const DIFFS = { "src/theme.css": THEME_DIFF, "src/useTheme.ts": HOOK_DIFF };
  // shots/home-dark.png: the portfolio's home page in the dark, 1280 × 800
  const PICTURE = `<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="800" font-family="Segoe UI, sans-serif" fill="#e8ecf5"><rect width="1280" height="800" fill="#12151d"/><rect width="1280" height="72" fill="#1a1f2b"/><text x="48" y="46" font-size="26" font-weight="700">Sam Lee</text><rect x="1120" y="22" width="112" height="30" rx="15" fill="#6d7cff"/><text x="80" y="250" font-size="72" font-weight="700">Hi, I'm Sam.</text><text x="82" y="310" font-size="28" opacity=".75">I build small, fast websites.</text>${[0, 1, 2].map((i) => `<rect x="${80 + i * 380}" y="400" width="350" height="300" rx="20" fill="#1f2635"/><circle cx="${150 + i * 380}" cy="480" r="34" fill="${["#6d7cff", "#2fbf8f", "#f2a600"][i]}"/><rect x="${116 + i * 380}" y="560" width="220" height="16" rx="8" opacity=".6"/><rect x="${116 + i * 380}" y="596" width="260" height="12" rx="6" opacity=".3"/>`).join("")}</svg>`;
  const HOOK = `import { useEffect, useState } from "react";

export type Theme = "light" | "dark";

export function useTheme() {
  const [t, setT] = useState<Theme>(() => (localStorage.theme as Theme) ?? "light");

  useEffect(() => {
    document.documentElement.dataset.theme = t;
    localStorage.theme = t;
  }, [t]);

  const toggle = () => setT(t === "dark" ? "light" : "dark");
  return { theme: t, toggle };
}`;
  let termLines = [{ n: 1, kind: "cmd", text: "› npm test" }, { n: 2, text: "✓ 48 passed" }];

  function slim(c) {
    const d = chatOf(c.id);
    const waiting = d.items.find((i) => i.kind === "approval" && i.state === "waiting");
    return { id: c.id, status: d.status, seconds: (Date.now() - d.started) / 1000, needs: waiting ? [waiting] : [] };
  }

  const pinnedFolders = new Set(), hiddenFolders = new Set();
  function codohApi(method, path, body = {}) {
    const url = new URL(path, "http://demo");
    const p = url.pathname;
    const arg = (k) => url.searchParams.get(k) || "";
    if (p === "/api/codoh") {
      return {
        ok: true,
        chats: CHATS.filter((c) => !c.archived).map((c) => ({ ...c, archive: true, mute: true, export: true })),
        archived: CHATS.filter((c) => c.archived).length,
        live: CHATS.filter((c) => c.running).map(slim),
        pulse: String(pulse),
        limited: "",
        folders: [
          { path: GENERAL, name: "No project", general: true, chats: CHATS.filter((c) => c.folder === GENERAL).length },
          { path: PORTFOLIO, name: "portfolio", chats: CHATS.filter((c) => c.folder === PORTFOLIO).length },
          { path: NOTES, name: "notes-app", chats: CHATS.filter((c) => c.folder === NOTES).length },
          ...(withPc ? [{ path: API, name: "notes-api", on: "Studio PC", chats: CHATS.filter((c) => c.folder === API).length }] : []),
        ].map((f) => ({ ...f, pinned: pinnedFolders.has(f.path), hidden: hiddenFolders.has(f.path) })).sort((x, y) => y.pinned - x.pinned),
        ...(withPc ? { machines: [{ id: "3f9a01bc", name: "Studio PC", online: true }], here: "Work laptop", spread: true } : {}),
      };
    }
    if (p === "/api/codoh/chat") {
      const c = CHATS.find((x) => x.id === arg("id"));
      if (!c) return { ok: false, error: "That chat is gone." };
      const d = chatOf(c.id);
      const since = Number(arg("since") || 0);
      return { ok: true, chat: c, rev: d.rev, running: d.running, status: d.status, seconds: (Date.now() - d.started) / 1000, queue_items: d.queue, paused: d.paused, later: d.later || [], copy: d.copy || null, items: d.items.filter((i) => i.rev > since) };
    }
    if (p === "/api/codoh/pin") {
      const it = body.id ? CHATS.find((c) => c.id === body.id) : null;
      if (it) it.pinned = body.on;
      if (body.folder) pinnedFolders[body.on ? "add" : "delete"](body.folder);
      CHATS.sort((x, y) => Boolean(y.pinned) - Boolean(x.pinned));
      return { ok: true };
    }
    if (p === "/api/codoh/hide") { hiddenFolders[body.on ? "add" : "delete"](body.folder); pulse += 1; return { ok: true }; }
    if (p === "/api/codoh/folder") return { ok: true, git: { branch: "feature/dark-mode", changed: 2 } };
    if (p === "/api/codoh/models") return { ok: true, accounts: MODELS };
    if (p === "/api/codoh/move_look") return { ok: true, git: true, running: false, private: [".env"], why_not: "", to_name: "Studio PC" };
    if (p === "/api/codoh/move") {
      const job = { id: `m${moves.length}`, chat: body.id, to: body.to, to_name: "Studio PC", state: "packing", sent: 0, size: 48e6, error: "" };
      moves.push(job);
      const step = () => {
        job.state = "sending";
        job.sent += 12e6;
        if (job.sent < job.size) { setTimeout(step, 700); return; }
        const c = CHATS.find((x) => x.id === body.id);
        Object.assign(c, { id: `${PC}${body.id}`, folder: `${PC}C:/Users/you/Codoh/${c.where}`, on: "Studio PC" });
        chats.set(c.id, chatOf(body.id));
        Object.assign(job, { state: "done", new: c.id });
      };
      setTimeout(step, 700);
      return { ok: true, move: job.id };
    }
    if (p === "/api/codoh/moving") return { ok: true, jobs: moves.map((m) => ({ ...m })) };
    if (p === "/api/codoh/tidy") {
      const text = String(body.text || "");
      return { ok: true, tidied: true, text: text ? `${text[0].toUpperCase()}${text.slice(1).replace(/\s*$/, "")}${/[.!?]$/.test(text.trim()) ? "" : "."}` : text };
    }
    if (p === "/api/codoh/improve") {
      const parts = String(body.text).trim().split(/,? (?:and|also) /).map((t) => `${t[0].toUpperCase()}${t.slice(1).replace(/[.,]$/, "")}.`);
      const text = parts.length > 1 ? parts.map((t, i) => `${i + 1}. ${t}`).join("\n") : parts[0];
      return new Promise((r) => setTimeout(() => r({ ok: true, text }), 900));
    }
    if (p === "/api/codoh/when") return { ok: true, value: `${When.iso(new Date(Date.now() + 3 * 86400000), true)}T14:00` };
    if (p === "/api/codoh/mute") { CHATS.find((c) => c.id === body.id).muted = body.on; pulse += 1; return { ok: true }; }
    if (p === "/api/codoh/archive") { CHATS.find((c) => c.id === body.id).archived = body.on; pulse += 1; return { ok: true }; }
    if (p === "/api/codoh/archived") return { ok: true, chats: arg("machine") ? [] : CHATS.filter((c) => c.archived) };
    if (p === "/api/codoh/search") {
      const words = arg("q").toLowerCase().split(/\s+/).filter(Boolean), found = [];
      if (!arg("machine")) {
        for (const c of CHATS.filter((x) => !x.on)) {
          const items = (chats.get(c.id) || chatOf(c.id)).items;
          const hits = items.filter((i) => ["user", "assistant"].includes(i.kind) && words.every((w) => String(i.text).toLowerCase().includes(w))).slice(0, 3).map((i) => ({ item: i.id, kind: i.kind, text: i.text.slice(0, 170) }));
          if (hits.length) found.push({ chat: c.id, title: c.title, folder: c.folder, agent: c.agent, updated: c.updated, hits });
        }
      }
      return { ok: true, chats: found, older: 0 };
    }
    if (p === "/api/codoh/prompts") return { ok: true, prompts: prompts.map((x) => ({ ...x })) };
    if (p === "/api/codoh/prompt") {
      if (body.delete) { prompts = prompts.filter((x) => x.id !== body.delete); return { ok: true, prompts, undo: "" }; }
      const text = String(body.prompt.text || "").trim();
      if (!text) return { ok: false, error: "Write what the prompt says first." };
      const prompt = { ...body.prompt, text, id: body.prompt.id || `p${Date.now()}`, name: body.prompt.name.trim() || text.split(/\s+/).slice(0, 5).join(" ") };
      prompts = [...prompts.filter((x) => x.id !== prompt.id), prompt];
      return { ok: true, prompt, prompts };
    }
    if (p === "/api/codoh/commands") {
      return { ok: true, agent: "claude", known: true, loading: false, items: [
        { name: "init", about: "Initialize a new CLAUDE.md file with codebase documentation", group: "Built in", insert: "/init " },
        { name: "review", about: "Review a pull request", group: "Built in", insert: "/review " },
        { name: "commit-tidy", about: "Split the staged changes into small Conventional Commits.", group: "Your skills", insert: "/commit-tidy " }] };
    }
    if (p === "/api/codoh/spending") return { ok: true, ...window.CodohSpending.demo(false, url.searchParams.get("start"), url.searchParams.get("end")) };
    if (p === "/api/codoh/usage") {
      const t = Date.now() / 1000;
      return { ok: true, checking: false, top: { account: "chatgpt", name: "ChatGPT", label: "5-hour", used: 0.91 }, plans: [
        { account: "claude", name: "Claude", plan: "Claude Pro", seen_at: t - 60, note: "", credits: null, limited_until: 0, checking: false,
          windows: [{ key: "five_hour", label: "5-hour", used: 0.42, resets_at: t + 7800, status: "allowed" }, { key: "seven_day", label: "Weekly", used: 0.18, resets_at: t + 4 * 86400, status: "allowed" }] },
        { account: "chatgpt", name: "ChatGPT", plan: "Plus", seen_at: t - 240, note: "", credits: null, limited_until: 0, checking: false,
          windows: [{ key: "primary", label: "5-hour", used: 0.91, resets_at: t + 2400, status: "allowed" }] },
        { account: "gemini", name: "Gemini", plan: "Google AI Pro", seen_at: Date.now() / 1000 - 30, note: "", credits: null, limited_until: 0, checking: false, windows: [
          { key: "gemini-weekly", label: "Gemini models · Weekly", used: 0.64, resets_at: Date.now() / 1000 + 2 * 86400, status: "allowed" },
          { key: "gemini-5h", label: "Gemini models · 5-hour", used: 0.21, resets_at: Date.now() / 1000 + 3 * 3600, status: "allowed" },
          { key: "3p-weekly", label: "Claude and GPT models · Weekly", used: 1, resets_at: Date.now() / 1000 + 5 * 86400, status: "rejected" },
          { key: "3p-5h", label: "Claude and GPT models · 5-hour", used: null, resets_at: 0, status: "off", note: "The weekly limit applies instead." }] },
      ] };
    }
    if (p === "/api/codoh/find") {
      if (arg("all")) return { ok: true, files: ALL_FILES, folders: ["src/"] };
      const words = arg("q").toLowerCase();
      return { ok: true, files: ALL_FILES.filter((f) => f.toLowerCase().includes(words)) };
    }
    if (p === "/api/codoh/search_text") {
      const words = arg("q").toLowerCase();
      return { ok: true, more: false, lines: Object.entries({ ...DIFFS, "src/hooks/useTheme.ts": HOOK }).flatMap(([path, text]) => text.split("\n").map((t, i) => ({ path, line: i + 1, text: t.trim() }))).filter((x) => x.text.toLowerCase().includes(words)) };
    }
    if (p === "/api/codoh/tree") {
      const rel = arg("rel");
      return { ok: true, entries: (TREE[rel] || []).map(([name, size, state]) => ({ name, path: rel ? `${rel}/${name}` : name, kind: size === "dir" ? "dir" : "file", size: size === "dir" ? 0 : size, state: state || "" })) };
    }
    if (p === "/api/codoh/raw" && arg("export")) return new Blob(["# The chat"], { type: arg("export") === "html" ? "text/html" : "text/markdown" });
    if (p === "/api/codoh/raw" && /\.(png|svg)$/.test(arg("path"))) return new Blob([PICTURE], { type: "image/svg+xml" });
    if (p === "/api/codoh/raw") return new Blob([/useTheme/.test(arg("path")) ? HOOK : DIFFS[arg("path")] || "// demo file"], { type: "text/plain" });
    if (p === "/api/codoh/file") {
      const file = arg("path");
      if (arg("as") === "doc") return { ok: true, text: "# Portfolio\n\nStandalone Codoh Phone PWA demo." };
      const lines = (/useTheme/.test(file) ? HOOK : DIFFS[file] || "// demo file").split("\n");
      return { ok: true, lines, lang: file.split(".").pop(), start: 1, end: lines.length, total: lines.length, truncated: false };
    }
    if (p === "/api/codoh/where") return { ok: true, where: "local", why_not: "", copy_why_not: "", agent: "claude", setup: "" };
    if (p === "/api/codoh/changes") {
      const repos = [
        { name: "web-app", rel: "apps/web", branch: "feature/dark-mode", changed: 2 },
        { name: "api-server", rel: "apps/api", branch: "main", changed: 1 },
      ];
      const active = arg("repo") || "apps/web";
      return { ok: true, ...CHANGES, branch: active === "apps/api" ? "main" : CHANGES.branch, repos, active_repo: active };
    }
    if (p === "/api/codoh/picture") {
      const url = (svg) => "data:image/svg+xml;utf8," + encodeURIComponent(svg);
      return { ok: true, before: { url: url(PICTURE.replace(/#12151d/g, "#f4f5f8").replace(/#e8ecf5/g, "#1b2030")), size: 398000 }, now: { url: url(PICTURE), size: 412000 } };
    }
    if (p === "/api/codoh/diff" && /png$/.test(arg("path"))) return { ok: true, text: "Binary files differ" };
    if (p === "/api/codoh/diff") return { ok: true, text: DIFFS[arg("path")] || THEME_DIFF };
    if (p === "/api/codoh/log") return { ok: true, repos: [{ name: "web-app", rel: "apps/web", branch: "feature/dark-mode", changed: 2 }, { name: "api-server", rel: "apps/api", branch: "main", changed: 1 }], active_repo: arg("repo") || "apps/web", commits: [{ hash: "9f3a2c1000000000", short: "9f3a2c1", subject: "Add dark mode toggle", author: "You", time: now - 1200, refs: [{ name: "feature/dark-mode", kind: "head" }], head: true, unpushed: true, graph: { lane: 0, colour: 0, through: [], up: [], down: [] } }], more: false, width: 1 };
    if (p === "/api/codoh/show") return { ok: true, hash: "9f3a2c1000000000", short: "9f3a2c1", subject: "Add dark mode toggle", message: "Add dark mode toggle", author: "You", time: now - 1200, files: [{ path: "src/theme.css", state: "M", added: 6, removed: 0 }] };
    if (p === "/api/codoh/term/runs") return { ok: true, own: [], found: [["dev", "vite"], ["build", "vite build"], ["preview", "vite preview"]].map(([name]) => ({ name, command: `npm run ${name}`, from: "package.json", key: `package.json:${name}` })) };
    if (p === "/api/codoh/term/list") return { ok: true, terminals: [{ id: "t1", name: "shell" }], active_id: "t1" };
    if (p === "/api/codoh/term/poll") return { ok: true, cwd: PORTFOLIO, lines: termLines.filter((l) => l.n > Number(arg("since") || 0)) };
    if (p === "/api/codoh/term") {
      if (body.op === "run" && body.command === "exit") return { ok: true, closed: true, terminals: [], active_id: "" };
      if (body.op === "run") termLines.push({ n: termLines.length + 1, kind: "cmd", text: `› ${body.command}` }, { n: termLines.length + 2, text: "(demo output)" });
      if (body.op === "clear") termLines = [];
      if (body.op === "script") termLines.push({ n: termLines.length + 1, kind: "cmd", text: `› npm run ${String(body.key).split(":").pop()}` }, { n: termLines.length + 2, text: "(demo output)" });
      return { ok: true, id: "t1" };
    }
    if (p === "/api/codoh/answer") {
      change(body.id, { id: body.item, state: body.decision === "deny" ? "denied" : "allowed", answers: body.answers || {} });
      const row = CHATS.find((c) => c.id === body.id);
      if (row) row.waiting = false;
      return { ok: true };
    }
    if (p === "/api/codoh/box") {
      const box = chatOf(body.id).items.find((i) => i.id === body.box) || { id: body.box, kind: "thread", parent: body.parent || "", quote: body.quote || "", spot: body.spot ?? -1, talk: [] };
      if (body.op) {
        if (body.op === "delete" || body.op === "undelete") change(body.id, { id: box.id, gone: body.op === "delete" });
        return { ok: true };
      }
      const files = body.attachments || [];
      const said = [...box.talk, { who: "user", text: body.text || "Please inspect the attached file(s).", ...(files.length ? { attachments: files } : {}) }];
      const opts = (body.effort || body.account || body.model) ? { effort: body.effort || "", account: body.account || "", model: body.model || "" } : box.opts;
      change(body.id, { ...box, opts, talk: [...said, { who: "agent", text: "", state: "thinking" }] });
      setTimeout(() => change(body.id, { id: box.id, talk: [...said, { who: "agent", text: "The theme file has the colours, so a **toggle** only sets one attribute.", state: "done" }] }), 900);
      return { ok: true };
    }
    if (p === "/api/codoh/react") {
      change(body.id, { id: body.item, react: body.emoji });
      return { ok: true };
    }
    if (p === "/api/codoh/fork") {
      const from = CHATS.find((c) => c.id === body.id), d = chatOf(body.id), id = `c${CHATS.length + 10}`;
      CHATS.unshift({ ...from, id, title: `Fork of ${from.title}`, running: false, waiting: false });
      chats.set(id, { ...d, running: false, queue: [], later: [], items: d.items.slice(0, d.items.findIndex((i) => i.id === body.item) + 1).map((i) => ({ ...i })) });
      return { ok: true, chat: CHATS[0] };
    }
    if (p === "/api/codoh/copy") {
      const d = chatOf(body.id), card = d.items.find((i) => i.kind === "copy");
      const ready = { state: "ready", error: "", offer: {}, open: [], branch: "codoh/copy-4f1c9a" };
      if (body.action === "fork" || body.action === "start") {
        const from = CHATS.find((c) => c.id === body.id), id = `c${CHATS.length + 10}`;
        if (body.action === "start") { d.copy = ready; return { ok: true }; }
        CHATS.unshift({ ...from, id, title: `${from.title} (fork)`, project: from.folder, running: false, waiting: false });
        chats.set(id, { ...d, copy: ready, running: false, queue: [], later: [], items: d.items.map((i) => ({ ...i })) });
        return { ok: true, chat: CHATS[0] };
      }
      if (body.action === "bring" || body.action === "undo") change(body.id, { id: card.id, state: body.action === "bring" ? "brought" : "ready" });
      if (body.action === "look") return { ok: true, files: card ? card.files : 0, view: "f00d" };
      if (body.action === "throw") {
        if (card && card.state === "ready" && !body.value) return { ok: false, unsaved: card.files, error: "Its work isn't in your project yet." };
        d.copy = null;
        if (card) change(body.id, { id: card.id, state: "old" });
      }
      if (body.action === "files" || body.action === "skip") d.copy = { ...d.copy, offer: {} };
      return { ok: true, files: card ? card.files : 0 };
    }
    if (p === "/api/codoh/later") {
      if (method === "GET") return { ok: true, reset: 0 };
      const d = chatOf(body.id), row = CHATS.find((c) => c.id === body.id);
      let undo = "";
      if (!body.entry) d.later = [...(d.later || []), { id: `l${Date.now()}`, at: body.at, text: body.text, files: body.attachments.length, sleeps: true }];
      else if (body.op === "now" || body.op === "drop") {
        const m = d.later.find((x) => x.id === body.entry);
        d.later = d.later.filter((x) => x !== m);
        if (body.op === "drop") undo = "demo"; else change(body.id, { id: `u${d.rev + 1}`, kind: "user", text: m.text });
      } else d.later = d.later.map((x) => (x.id === body.entry ? { ...x, [body.op]: body.value } : x));
      row.later_at = Math.min(...d.later.map((x) => x.at), 1e12) % 1e12;
      pulse += 1;
      return { ok: true, undo };
    }
    if (p === "/api/codoh/send") {
      const d = chatOf(body.id);
      change(body.id, { id: `u${d.rev + 1}`, kind: "user", text: body.text, attachments: body.attachments || [] });
      d.running = true;
      d.status = "Thinking";
      if (/^(thanks?|thank you|ok|great)[\s!.]*$/i.test(body.text)) {  // a reaction is the whole reply
        const asked = d.items[d.items.length - 1];
        setTimeout(() => { d.running = false; change(body.id, { ...asked, react: "👍", react_by: CLAUDE }); }, 600);
        return { ok: true };
      }
      if (/screenshot/i.test(body.text)) {  // an answer with a picture, a word at a time
        const words = "Here's the page as it is now:\n\n![The home page in the dark](shots/home-dark.png)\n\nThe toggle is at the top right, and your choice is kept.".split(" ");
        const ai = { id: `a${d.rev + 1}`, kind: "assistant", by: CLAUDE, text: "" };
        const step = () => {
          ai.text += (ai.text ? " " : "") + words.shift();
          if (!words.length) d.running = false;
          change(body.id, { ...ai });
          if (words.length) setTimeout(step, 120);
        };
        setTimeout(step, 200);
      }
      return { ok: true };
    }
    if (p === "/api/codoh/output") return { ok: true, output: LINT };  // a step was opened
    if (p === "/api/codoh/clear") return { ok: true };
    if (p === "/api/codoh/go_on") {  // a used-up limit's card
      const d = chatOf(body.id), row = CHATS.find((c) => c.id === body.id);
      const card = d.items.find((i) => i.kind === "wait");
      const again = body.how === "now";
      change(body.id, again ? { id: card.id, state: "went", text: card.text.replace("is used up", "was used up"), then: "It went on at 2:11 AM." }
        : { id: card.id, on: body.how === "on" });
      row.goes_on_at = body.how === "on" ? resets / 1000 + 60 : 0;
      if (again) { d.running = row.running = true; d.paused = false; d.status = "Thinking"; d.started = Date.now(); }
      return { ok: true };
    }
    if (p === "/api/codoh/stop") {
      const d = chatOf(body.id);
      d.running = false;
      return { ok: true };
    }
    if (p === "/api/codoh/attach") {
      return { ok: true, attachment: { id: `att${Date.now()}`, name: body.name, rel: "", path: body.name, mime: body.mime, kind: /^image/.test(body.mime || "") ? "image" : "file", size: Math.round((body.data || "").length * 0.75) } };
    }
    if (p === "/api/codoh/queue") {
      const d = chatOf(body.id), q = d.queue.find((e) => e.id === body.entry);
      if (body.op === "edit" && q) Object.assign(q, { text: body.text }, body.attachments ? { attachments: body.attachments } : {});
      if (body.op === "remove") d.queue = d.queue.filter((e) => e !== q);
      if (body.op === "clear") d.queue = [];
      return { ok: true };
    }
    if (p === "/api/codoh/git" && body.op === "ai_message") return { ok: true, message: "feat: dark mode toggle in Settings" };
    if (p === "/api/codoh/new") {
      const id = `c${CHATS.length + 10}`;
      CHATS.unshift({ id, title: body.text ? body.text.slice(0, 40) : "New chat", folder: body.folder, where: body.folder.split("/").pop(), agent: "claude", account: body.account || "claude", model: body.model || "opus", mode: body.mode || "ask", updated: Date.now() / 1000, running: Boolean(body.text) });
      chats.set(id, { rev: 0, running: Boolean(body.text), status: "Thinking", started: Date.now(), items: [], queue: [], paused: false, copy: body.copy ? { state: "ready", error: "", offer: {}, open: [], branch: "codoh/copy-4f1c9a" } : null });
      if (body.text) change(id, { id: "n1", kind: "user", text: body.text });
      if (withPc && /on studio pc/i.test(body.text || "")) {  // Codoh picks the computer it names
        chats.get(id).running = false;
        change(id, { id: "n2", kind: "note", text: "Codoh picked Studio PC for this: you asked for it." });
        return { ok: true, chat: id, move: codohApi("POST", "/api/codoh/move", { id, to: "3f9a01bc" }).move };
      }
      return { ok: true, chat: id };
    }
    return { ok: true };
  }

  window.CodohDemo = {
    key: () => (kind === "pair" || kind === "install" ? null : "demo-codoh-key"),
    async api(method, path, body) {
      await new Promise((r) => setTimeout(r, 40));
      if (path === "/api/pair") return { key: "demo-codoh-key" };
      if (path === "/api/state") return { app: "Codoh", boot: "demo", seq, theme: "system", phone: "iPhone", phone_id: "demo-phone" };
      if (path.startsWith("/api/events")) {
        if (kind === "offline") throw new TypeError("Failed to fetch");
        await new Promise((r) => setTimeout(r, 1000));
        return { boot: "demo", seq, events: [] };
      }
      if (path === "/api/push") return { ok: true, key: "demo", on: method === "POST" ? !body.off : kind === "notify" };
      if (path.startsWith("/api/call/turn")) return { ok: true, text: "What is Codoh doing?", reply: "Working on the forecast tests.", hang_up: false };
      if (path === "/api/voice" || path === "/api/codoh/dictate") return { ok: true, text: "run the tests and check dark mode contrast" };
      if (path === "/api/presence" || path === "/api/forget") return { ok: true };
      if (path.startsWith("/api/codoh")) return codohApi(method, path, body);
      return { ok: true };
    },
  };
})();
