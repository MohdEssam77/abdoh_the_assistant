/* Standalone Codoh Phone PWA workspace view: opens straight into Codoh's chats & projects home,
   live chat thread (long polls), Markdown rendering, message routing, new chats with model/mode,
   dictation via /api/voice, and workspace tabs (Changes, Files, History, Terminal). */
"use strict";

window.PhoneCodoh = (() => {
  let MD = window.AbdohMarkdown;
  let MN = window.CodohMentions;
  let RP = window.CodohReplies;
  let GG = window.GitGraph;
  const WAIT = 25;
  const CACHE = "codoh.phone.";
  const LANES = 5;
  const AGENTS = { claude: "Claude Code", codex: "Codex", antigravity: "Antigravity", opencode: "OpenCode", custom: "Your own agent", chatgpt: "ChatGPT" };
  const MODES = [
    ["ask", "Ask first", "It asks before it changes files or runs commands"],
    ["auto_edit", "Auto-edit", "It changes files by itself, asks before commands"],
    ["plan", "Plan only", "It reads and plans, changes nothing"],
    ["full", "Full access", "It does everything without asking"],
  ];
  const modes = () => MODES.filter(([id]) => id !== "full" || !((P.home || {}).forbidden || []).includes("full"));  // a rule on the computer may be against it
  const EFFORTS = [["", "Default"], ["minimal", "Minimal"], ["low", "Low"], ["medium", "Medium"], ["high", "High"], ["xhigh", "Extra high"], ["max", "Max"]];
  const ROUTES = {
    auto: ["Auto", "Codoh picks"],
    steer: ["Add to task", "The agent gets it now"],
    side: ["Ask on the side", "Answered here, not disturbing it"],
    after: ["Send after", "When this reply ends"],
    noted: ["Noted", "Just a 👍"],
    stop: ["Stop & send", "Stops, then sends this"],
  };
  const CAPTIONS = {
    deciding: "Deciding…",
    pending: "Adding it at the next pause",
    on_card: "With the approval",
    delivered: "Added to the task",
    done: "Added to the task",
    answering: "Answering on the side…",
    answered: "Answered on the side",
    noted: "Noted",
    not_sent: "Not sent",
  };
  const MOVABLE = ["deciding", "pending", "on_card", "noted", "not_sent", "answered"];
  const DID = {
    read: ["Read", "file", "files"],
    search: ["Searched", "time", "times"],
    list: ["Looked in", "folder", "folders"],
    edit: ["Edited", "file", "files"],
    write: ["Wrote", "file", "files"],
    command: ["Ran", "command", "commands"],
    web: ["Looked up", "page", "pages"],
    task: ["Ran", "task", "tasks"],
    todo: ["Planned", "list", "lists"],
    other: ["Used", "tool", "tools"],
  };
  const DOING = {
    read: "Reading",
    search: "Searching",
    list: "Looking in",
    edit: "Editing",
    write: "Writing",
    command: "Running",
    web: "Looking up",
    task: "Working on",
    todo: "Planning",
    other: "Using",
  };
  const I = {
    back: '<path d="M15 5l-7 7 7 7"/>',
    box: '<path d="M3.5 8L12 3.5 20.5 8v8L12 20.5 3.5 16z"/><path d="M3.5 8L12 12.5 20.5 8M12 12.5v8"/>',
    pin: '<path d="M9 4h6l-1 6 3 3H7l3-3-1-6zM12 13v7"/>',
    x: '<path d="M6 6l12 12M18 6L6 18"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    dots: '<circle cx="5" cy="12" r="1.6" fill="currentColor"/><circle cx="12" cy="12" r="1.6" fill="currentColor"/><circle cx="19" cy="12" r="1.6" fill="currentColor"/>',
    send: '<path d="M12 19V5M5 12l7-7 7 7"/>',
    quote: '<path d="M7 7h4v4c0 3-1.5 5-4 6M14 7h4v4c0 3-1.5 5-4 6"/>',
    stop: '<rect x="6.5" y="6.5" width="11" height="11" rx="2" fill="currentColor"/>',
    external: '<path d="M14 4h6v6M20 4l-9 9"/><path d="M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4"/>',
    call: '<path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2z"/>',
    mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
    clip: '<path d="M20 11.5l-8.2 8.2a5 5 0 0 1-7.1-7.1l8.5-8.5a3.3 3.3 0 0 1 4.7 4.7l-8.5 8.5a1.7 1.7 0 0 1-2.4-2.4l7.8-7.8"/>',
    search: '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/>',
    folder: '<path d="M3.5 7a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>',
    file: '<path d="M7 3.5h7l4.5 4.5V20a.5.5 0 0 1-.5.5H7a.5.5 0 0 1-.5-.5V4a.5.5 0 0 1 .5-.5z"/><path d="M14 3.5V8h4.5"/>',
    image: '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><circle cx="9" cy="10" r="1.8"/><path d="m20.5 16-5-5-8.5 8.5"/>',
    branch: '<circle cx="6" cy="6" r="2.2"/><circle cx="6" cy="18" r="2.2"/><circle cx="18" cy="8" r="2.2"/><path d="M6 8.2v7.6M18 10.2c0 4-6 3-11 6"/>',
    smile: '<circle cx="12" cy="12" r="9"/><path d="M8.5 14a4.2 4.2 0 0 0 7 0M9 9.5h.01M15 9.5h.01"/>',
    bookmark: '<path d="M6.5 4h11v16.5L12 16l-5.5 4.5z"/>',
    check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    down: '<path d="M6 9l6 6 6-6"/>',
    copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/>',
    wand: '<path d="M4 20 15 9M13.5 7.5l3 3"/><path d="M18 3v4M16 5h4M20 12v3M18.5 13.5h3M9 3v3M7.5 4.5h3"/>',
    sparkle: '<path d="M12 3.5l1.9 5.1 5.1 1.9-5.1 1.9L12 17.5l-1.9-5.1-5.1-1.9 5.1-1.9z"/>',
    chev: '<path d="M9 6l6 6-6 6"/>',
    play: '<path d="M7 4.5v15l12-7.5z"/>',
    term: '<rect x="3" y="4.5" width="18" height="15" rx="2"/><path d="M7 9.5l3 2.5-3 2.5M12.5 15h4.5"/>',
    clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    bubble: '<path d="M5 5.5h14a1.5 1.5 0 0 1 1.5 1.5v8a1.5 1.5 0 0 1-1.5 1.5H10l-4 3.5v-3.5H5A1.5 1.5 0 0 1 3.5 15V7A1.5 1.5 0 0 1 5 5.5z"/>',
    up: '<path d="M12 19V5M6 11l6-6 6 6"/>',
    arrow: '<path d="M12 5v14M6 13l6 6 6-6"/>',
    mute: '<path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="m22 9-6 6M16 9l6 6"/>',
    volume: '<path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="M16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12"/>',
    refresh: '<path d="M20 12a8 8 0 1 1-2.3-5.6M20 4.5V9h-4.5"/>',
    code: '<path d="M6.3 3.6A2.2 2.2 0 0 0 4.1 5.8V9.7A2.3 2.3 0 0 1 1.8 12a2.3 2.3 0 0 1 2.3 2.3v3.9a2.2 2.2 0 0 0 2.2 2.2"/><path d="M17.7 3.6a2.2 2.2 0 0 1 2.2 2.2V9.7a2.3 2.3 0 0 0 2.3 2.3 2.3 2.3 0 0 0-2.3 2.3v3.9a2.2 2.2 0 0 1-2.2 2.2"/><path class="wave" d="M7.4 12q2.3-4.2 4.6 0t4.6 0"/>',
    trash: '<path d="M5 7h14M10 7V5h4v2M7 7l1 12h8l1-12"/>',
    undo: '<path d="M9 7L4.5 11.5 9 16M5 11.5h9a5 5 0 0 1 0 10h-2"/>',
    save: '<path d="M12 4v11M7 10.5l5 5 5-5M5 19.5h14"/>',
    at: '<circle cx="12" cy="12" r="3.6"/><path d="M15.6 12v1.5a2.6 2.6 0 0 0 5.2 0V12a8.8 8.8 0 1 0-3.4 7"/>',
    monitor: '<rect x="3" y="4.5" width="18" height="12" rx="2"/><path d="M8.5 20h7M12 16.5V20"/>',
    cloud: '<path d="M7 18a4 4 0 0 1-.5-7.97A6 6 0 0 1 18 9a4.5 4.5 0 0 1-.5 9z"/>',
    history: '<path d="M4 12a8 8 0 1 0 2.4-5.7M4 4.5V9h4.5M12 8v4.5l3 1.5"/>',
  };
  const icon = (name, cls = "") => el("span", { class: `pc-i ${cls}`, "aria-hidden": "true", html: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${I[name] || ""}</svg>` });
  let logoSeq = 0;
  const codohSvg = (extra = "") => {
    const id = ++logoSeq;
    return `<svg viewBox="0 0 24 24" fill="none" stroke-linecap="round" stroke-linejoin="round" stroke-width="2.6"${extra}><defs><linearGradient id="pcb${id}" x1="2" y1="3" x2="22" y2="21" gradientUnits="userSpaceOnUse"><stop offset="0%" stop-color="#7a66fa"/><stop offset="52%" stop-color="#4f46e5"/><stop offset="100%" stop-color="#246bf0"/></linearGradient><linearGradient id="pcw${id}" x1="7" y1="12" x2="17" y2="12" gradientUnits="userSpaceOnUse"><stop offset="0%" stop-color="#5c9eff"/><stop offset="50%" stop-color="#2ec7f5"/><stop offset="100%" stop-color="#1abdc7"/></linearGradient></defs><path stroke="url(#pcb${id})" d="M6.3 3.6A2.2 2.2 0 0 0 4.1 5.8V9.7A2.3 2.3 0 0 1 1.8 12a2.3 2.3 0 0 1 2.3 2.3v3.9a2.2 2.2 0 0 0 2.2 2.2"/><path stroke="url(#pcb${id})" d="M17.7 3.6a2.2 2.2 0 0 1 2.2 2.2V9.7a2.3 2.3 0 0 0 2.3 2.3 2.3 2.3 0 0 0-2.3 2.3v3.9a2.2 2.2 0 0 1-2.2 2.2"/><path class="wave" stroke="url(#pcw${id})" stroke-width="2.7" d="M7.4 12q2.3-4.2 4.6 0t4.6 0"/></svg>`;
  };
  const brandLogo = () => el("span", { class: "logo", "aria-hidden": "true", html: codohSvg() });
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many || `${one}s`}`;
  const projectOf = (c) => (c && (c.project || c.folder)) || "";  // `folder` is where it works
  const short = (path) => String(path || "").split(/[\\/]/).filter(Boolean).pop() || path;
  /* A chat or folder of another computer has that computer's mark in front ("~3f9a01bc~"). */
  const placeOf = (id) => (/^~([0-9a-f]{8})~/.exec(String(id || "")) || ["", ""])[1];
  const machines = () => (P.home && P.home.machines) || [];
  const machineName = (id) => (id ? (machines().find((m) => m.id === id) || {}).name || "your other computer" : (P.home && P.home.here) || "the first computer");
  const onTag = (name) => (name ? el("small", { class: "pc-on" }, icon("monitor"), el("span", {}, name)) : null);
  const agentName = (a) => AGENTS[a] || a || "Codoh";
  const modelName = (c) => (c && c.agent === "custom" ? c.agent_name || c.name || AGENTS.custom : c && c.model ? String(c.model).replace(/^claude-/, "").replace(/-/g, " ").replace(/\b\w/g, (m) => m.toUpperCase()).replace(/^Gpt /, "GPT-") : agentName(c && c.agent));
  /* How long, as on the laptop (story 317): 42s, 38m 46s, 1h 03m, 2d 4h. */
  const clock = (s) => {
    s = Math.max(0, Math.round(s || 0));
    const two = (n) => String(n).padStart(2, "0");
    if (s < 60) return `${s}s`;
    if (s < 3600) return `${Math.floor(s / 60)}m ${two(s % 60)}s`;
    if (s < 86400) return `${Math.floor(s / 3600)}h ${two(Math.floor((s % 3600) / 60))}m`;
    return `${Math.floor(s / 86400)}d ${Math.floor((s % 86400) / 3600)}h`;
  };
  /* How long something runs, counted here each second: `began` in seconds since 1970. */
  const ticking = (began) => el("span", { class: "pc-time", "data-since": String(began) }, clock(Date.now() / 1000 - began));
  setInterval(() => {
    if (document.hidden) return;
    for (const node of document.querySelectorAll(".pc-time")) node.textContent = clock(Date.now() / 1000 - node.dataset.since);
  }, 1000);
  const ago = (t) => { const s = Date.now() / 1000 - (t || 0); return s < 60 ? "now" : s < 3600 ? `${Math.floor(s / 60)}m` : s < 86400 ? `${Math.floor(s / 3600)}h` : `${Math.floor(s / 86400)}d`; };
  const sleep = (ms) => new Promise((done) => setTimeout(done, ms));
  const store = {
    get: (k, d = null) => { try { const v = localStorage.getItem(CACHE + k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } },
    set: (k, v) => { try { localStorage.setItem(CACHE + k, JSON.stringify(v)); return true; } catch (e) { return false; } },  // false: full
    drop: (k) => { try { localStorage.removeItem(CACHE + k); } catch (e) { /* none */ } },
    keys: () => { try { return Object.keys(localStorage).filter((k) => k.startsWith(CACHE)).map((k) => k.slice(CACHE.length)); } catch (e) { return []; } },
  };

  const P = {
    open: false, views: [], home: store.get("home"), pulse: "", gen: 0, homeGen: 0, chatGen: 0,
    chatId: "", chat: null, rev: 0, items: new Map(), order: [], sending: [], running: false, status: "", began: 0, mark: "", queue: [], paused: false,
    route: "auto", attachments: [], adding: 0, tab: "chat", paths: null, fresh: 0, atEnd: true, wrap: store.get("wrap", false),
    models: null, modelsAt: 0, control: null, reply: null, mic: null, term: { id: "", since: 0, timer: null },
  };

  async function call(method, path, body, opts) {
    try {
      return await api(method, path, body, opts);
    } catch (error) {
      if (error instanceof Unpaired) { unpaired(); throw error; }
      throw error;
    }
  }
  async function tryCall(method, path, body, what = "") {
    try {
      const r = await call(method, path, body);
      if (r && r.ok === false && r.error) toast(r.error);
      return r;
    } catch (error) {
      if (!(error instanceof Unpaired)) toast(error.shown ? error.message : what || "Can't reach Codoh right now.");
      return null;
    }
  }
  const q = (params) => Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== "").map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");

  /* ---------- view stack ---------- */

  const root = () => document.getElementById("codoh-view");

  function push(view, { replace = false } = {}) {
    const box = root();
    if (replace) for (const v of P.views.splice(0)) v.node.remove();
    view.node.classList.add("pc-view");
    if (P.views.length) view.node.classList.add("pc-in");
    box.append(view.node);
    P.views.push(view);
    window.PhoneBack.changed();
    requestAnimationFrame(() => view.node.classList.remove("pc-in"));
    if (view.shown) view.shown();
    return view;
  }

  function pop() {
    if (P.views.length <= 1) return;
    const view = P.views.pop();
    window.PhoneBack.changed();
    if (view.gone) view.gone();
    view.node.classList.add("pc-out");
    setTimeout(() => view.node.remove(), 260);
    const top = P.views[P.views.length - 1];
    if (top && top.back) top.back();
  }

  function edgeSwipe(box) {
    let start = null;
    box.addEventListener("touchstart", (e) => {
      const t = e.touches[0];
      start = t.clientX < 22 && P.views.length > 1 ? { x: t.clientX, y: t.clientY, view: P.views[P.views.length - 1].node } : null;
    }, { passive: true });
    box.addEventListener("touchmove", (e) => {
      if (!start) return;
      const dx = e.touches[0].clientX - start.x;
      if (Math.abs(e.touches[0].clientY - start.y) > 60 && dx < 30) { start = null; return; }
      start.view.style.transform = `translateX(${Math.max(0, dx)}px)`;
      start.dx = dx;
    }, { passive: true });
    box.addEventListener("touchend", () => {
      if (!start) return;
      const { view, dx } = start;
      view.style.transform = "";
      if (dx > 90) pop();
      start = null;
    });
  }

  function header({ title, sub = "", back = true, right = [] }) {
    return el("header", { class: "pc-head" },
      back ? el("button", { class: "pc-btn", type: "button", "aria-label": "Back", onclick: pop }, icon("back")) : brandLogo(),
      el("div", { class: "pc-head-title" },
        el("b", {}, title),
        back ? (sub ? el("small", {}, sub) : null)
          : el("small", {}, el("i", { class: `dot ${S.online === false ? "off" : S.online ? "on" : ""}`, id: "pc-conn-dot" }),
            el("span", { id: "pc-conn-text" }, S.online === false ? "Offline — trying again…" : S.online ? sub || "Connected to your computer" : "Connecting…"))
      ),
      ...right);
  }

  function sheet(title, body, { actions = null, tall = false, gone = null } = {}) {
    const back = el("div", { class: "pc-sheet-back", onclick: (e) => { if (e.target === back) shut(); } });
    const box = el("div", { class: `pc-sheet${tall ? " tall" : ""}`, role: "dialog", "aria-label": title },
      el("div", { class: "pc-grip" }), title ? el("h3", {}, title) : null, body, actions ? el("div", { class: "pc-sheet-actions" }, actions) : null);
    back.append(box);
    root().append(back);
    requestAnimationFrame(() => back.classList.add("on"));
    let y0 = null;
    box.addEventListener("touchstart", (e) => { y0 = box.scrollTop <= 0 ? e.touches[0].clientY : null; }, { passive: true });
    box.addEventListener("touchmove", (e) => { if (y0 !== null) { const d = e.touches[0].clientY - y0; if (d > 0) box.style.transform = `translateY(${d}px)`; } }, { passive: true });
    box.addEventListener("touchend", (e) => {
      if (y0 === null) return;
      const d = (e.changedTouches[0] || {}).clientY - y0;
      box.style.transform = "";
      if (d > 110) shut();
      y0 = null;
    });
    back.shut = shut;
    window.PhoneBack.changed();
    function shut() {
      if (gone) gone();
      back.shut = null;
      window.PhoneBack.changed();
      back.classList.remove("on");
      setTimeout(() => back.remove(), 260);
    }
    return { shut, box };
  }

  /* What's open over the chat list, for the phone's Back (back.js): a call isn't ended by it. */
  function layers() {
    const call_ = document.querySelector(".pc-call");
    return [
      ...P.views.slice(1).map((view) => ({ node: view.node, close: pop })),
      ...[...root().children].filter((node) => node.shut).map((node) => ({ node, close: node.shut })),
      ...(call_ ? [{ node: call_ }] : []),
    ];
  }

  function choose(title, options) {
    const s = sheet(title, el("div", { class: "pc-choices" }, options.map((o) => el("button", {
      class: `pc-choice${o.danger ? " danger" : ""}${o.on ? " on" : ""}`, type: "button",
      disabled: Boolean(o.disabled),
      onclick: () => { if (o.disabled) return; s.shut(); o.run(); },
    }, o.icon ? icon(o.icon) : null, el("span", {}, el("b", {}, o.label), o.line ? el("small", {}, o.line) : null), o.on ? icon("check") : null))));
    return s;
  }

  /* What each plan's tokens are worth (spending.js, shared with the computer's window). */
  function openSpending() {
    const page = window.CodohSpending.panel({ load: (days) => call("GET", `/api/codoh/spending${days ? `?start=${days[0]}&end=${days[1]}` : ""}`) });
    push({ node: el("section", { class: "pc-spending" }, header({ title: "Spending" }), el("div", { class: "pc-scroll" }, page.node)), gone: page.stop });
  }
  window.openPhoneSpending = openSpending;

  function confirmSheet(title, text, yes, run, danger = true) {
    const s = sheet(title, el("p", { class: "pc-muted" }, text), {
      actions: [
        el("button", { class: "pc-b", type: "button", onclick: () => s.shut() }, "Cancel"),
        el("button", { class: `pc-b ${danger ? "danger" : "primary"}`, type: "button", onclick: () => { s.shut(); run(); } }, yes),
      ],
    });
  }

  /* `long`: a text of several lines (a message), which Enter doesn't end. */
  function ask(title, value = "", placeholder = "", long = false) {
    return new Promise((done) => {
      const input = long ? el("textarea", { class: "pc-input", rows: Math.min(10, Math.max(3, value.split("\n").length + 1)), placeholder, "aria-label": title })
        : el("input", { class: "pc-input", value, placeholder, "aria-label": title });
      if (long) input.value = value;
      const s = sheet(title, input, {
        actions: [
          el("button", { class: "pc-b", type: "button", onclick: () => { s.shut(); done(null); } }, "Cancel"),
          el("button", { class: "pc-b primary", type: "button", onclick: () => { s.shut(); done(input.value.trim()); } }, "OK"),
        ],
      });
      if (!long) input.addEventListener("keydown", (e) => { if (e.key === "Enter") { s.shut(); done(input.value.trim()); } });
      setTimeout(() => input.focus(), 250);
    });
  }

  const skeleton = (n = 4) => el("div", { class: "pc-skel" }, Array.from({ length: n }, (_, i) => el("i", { style: `width:${90 - (i % 3) * 18}%` })));
  const empty = (text) => el("p", { class: "pc-empty" }, text);

  /* ---------- open & close ---------- */

  function open(chat = "", item = "") {
    const box = root();
    if (!box) return;
    P.open = true;
    MD = window.AbdohMarkdown;
    MN = window.CodohMentions;
    RP = window.CodohReplies;
    GG = window.GitGraph;
    box.hidden = false;
    if (!box.dataset.ready) { box.dataset.ready = "1"; edgeSwipe(box); }
    if (!P.views.length) push(homeView(), { replace: true });
    if (chat) openChat(chat, item);
  }

  function close() {
    P.open = false;
    P.gen++; P.homeGen++; P.chatGen++;
    clearInterval(P.term.timer);
    for (const v of P.views.splice(0)) { if (v.gone) v.gone(); v.node.remove(); }
    const box = root();
    if (box) box.replaceChildren();
  }

  /* ---------- home ---------- */

  function homeView() {
    const list = el("div", { class: "pc-scroll", id: "pc-home" });
    const search = el("input", { class: "pc-search", type: "search", placeholder: "Search chats", "aria-label": "Search chats" });
    const view = {
      node: el("section", { class: "pc-home" },
        header({
          title: "Codoh",
          sub: "Connected to your computer",
          back: false,
          right: [
            el("button", { class: "pc-btn", type: "button", "aria-label": "Phone settings", onclick: () => window.CodohPhoneShell && window.CodohPhoneShell.openMenu() }, icon("dots")),
            el("button", { class: "pc-btn accent", type: "button", "aria-label": "New chat", onclick: () => newChatSheet() }, icon("plus")),
          ],
        }),
        el("label", { class: "pc-searchbar" }, icon("search"), search),
        list
      ),
      shown: () => { drawHome(); homeLoop(); },
      back: () => { drawHome(); homeLoop(); },
      gone: () => { P.homeGen++; },
    };
    P.look = window.CodohChatSearch.make({ show: drawFound, machines: () => machines().filter((m) => m.online && m.search).map((m) => m.id),
      ask: (typed, before, machine) => call("GET", `/api/codoh/search?${q({ q: typed, before: before || "", machine })}`) });
    search.addEventListener("input", () => { P.look.type(search.value); drawHome(); });
    pullToRefresh(list, async () => { P.pulse = ""; await loadHome(); });
    view.search = search;
    return view;
  }

  async function loadHome(wait = 0, abort = undefined) {
    const data = await call("GET", `/api/codoh?${q({ wait: wait || "", pulse: wait ? P.pulse : "" })}`, undefined, { timeout: (wait + 8) * 1000, abort });
    if (!data || !data.ok || !P.open) return;  // unpaired meanwhile: nothing of it stays here
    for (const live of data.live || []) live.began = Date.now() / 1000 - (live.seconds || 0);
    P.home = data;
    P.pulse = data.pulse || "";
    store.set("home", data);
    drawHome();
  }

  async function homeLoop() {
    const gen = ++P.homeGen;
    let wait = 0;
    while (P.open && gen === P.homeGen) {
      try {
        await loadHome(wait, waiting("home"));
        wait = WAIT;
        if (DEMO) await sleep(2500);
      } catch (error) {
        if (error instanceof Unpaired || gen !== P.homeGen) return;
        const list = document.getElementById("pc-home");
        if (list && !P.home) list.replaceChildren(empty(error.shown ? error.message : "Can't reach Codoh right now."));
        await sleep(3000);
      }
    }
  }

  function drawHome() {
    const list = document.getElementById("pc-home");
    if (!list) return;
    const h = P.home;
    if (!h) { list.replaceChildren(skeleton(6)); return; }
    P.unsent = drafts.chats();
    const view = P.views[0];
    const words = (view && view.search ? view.search.value : "").toLowerCase().split(/\s+/).filter(Boolean);
    const match = (c) => words.every((w) => `${c.title} ${c.where}`.toLowerCase().includes(w));
    const chats = (h.chats || []).filter(match);
    const live = new Map((h.live || []).map((l) => [l.id, l]));
    const nodes = [];
    if (h.limited) nodes.push(el("p", { class: "pc-banner warn" }, `Rate limit reached ${h.limited}.`));
    const needs = chats.filter((c) => (live.get(c.id) || { needs: [] }).needs.length);
    if (needs.length) {
      nodes.push(el("h4", { class: "pc-section warn" }, "Needs you"));
      for (const c of needs) for (const card of live.get(c.id).needs) nodes.push(needCard(c, card));
    }
    const working = chats.filter((c) => c.running && !needs.includes(c));
    if (working.length) {
      nodes.push(el("h4", { class: "pc-section" }, "Working now"));
      for (const c of working) nodes.push(chatRow(c, live.get(c.id)));
    }
    const away = words.length ? [] : (h.folders || []).filter((f) => f.hidden);
    const folders = (h.folders || []).filter((f) => !away.includes(f));
    if (words.length && !chats.length) nodes.push(empty("No titles match."));
    else nodes.push(el("h4", { class: "pc-section" }, "Projects"));
    if (!folders.length && !away.length) nodes.push(empty("Open a project in Codoh on your computer first; then its chats show here."));
    const shut = store.get("shut", {});
    let left = !words.length && h.hidden_card !== "never" && (away.length || h.hidden_card === "always");  // the card with the hidden ones
    const hiddenOnes = (n) => {
      if (!left || n < (h.hidden_at ? Number(h.hidden_at) : Infinity)) return;
      left = false;
      nodes.push(el("button", { class: "pc-new-in pc-archived", type: "button", onclick: () => (away.length
        ? choose("Hidden projects", away.map((f) => ({ label: f.name, line: `${plural(f.chats, "chat")}. Tap to show it again`, icon: "folder", run: () => hideProject(f, false) })))
        : toast("No project is hidden now.")) }, icon("folder"), `Hidden projects (${away.length})`));
    };
    for (const [n, f] of folders.entries()) {
      hiddenOnes(n);
      const mine = chats.filter((c) => projectOf(c) === f.path);
      if (words.length && !mine.length) continue;
      const isShut = shut[f.path] && !words.length;
      const head = el("button", { class: `pc-project${isShut ? " shut" : ""}`, type: "button" },
        icon("down", "pc-caret"), icon(f.pinned ? "pin" : f.general ? "bubble" : "folder"), el("b", {}, f.name), onTag(f.on), el("small", { class: "pc-git", "data-folder": f.path }, ""),
        el("span", { class: "pc-count" }, plural(f.chats || mine.length, "chat")));
      head.addEventListener("click", () => { const s = store.get("shut", {}); s[f.path] = !s[f.path]; store.set("shut", s); drawHome(); });
      longPress(head, () => projectMenu(f));
      nodes.push(head);
      if (!isShut) {
        if (!mine.length) nodes.push(el("p", { class: "pc-empty small" }, "No chats yet."));
        for (const c of mine) nodes.push(chatRow(c, live.get(c.id)));
        nodes.push(el("button", { class: "pc-new-in", type: "button", onclick: () => newChatSheet(f.path) }, icon("plus"), f.general ? "New chat without a project" : `New chat in ${f.name}`));
      }
    }
    hiddenOnes(Infinity);
    if (h.archived && !words.length) nodes.push(el("button", { class: "pc-new-in pc-archived", type: "button", onclick: archiveSheet }, icon("box"), `Archived (${h.archived})`));
    list.replaceChildren(...nodes, el("div", { id: "pc-found" }));
    drawFound();
    for (const f of folders) folderGit(f.path);
  }

  /* What was searched for, in the messages of every chat (ABDOH_EPIC_27.md). */
  function drawFound() {
    const box = document.getElementById("pc-found"), look = P.look;
    if (!box || !look) return;
    box.replaceChildren(...(!look.on() ? [] : [
      el("h4", { class: "pc-section" }, look.busy ? "In the messages…" : "In the messages"),
      ...look.chats.map((c) => el("div", { class: "pc-found" },
        el("div", { class: "pc-found-title" }, el("b", {}, c.title || "New chat"), c.archived ? el("small", {}, "Archived") : null, el("small", {}, short(c.folder))),
        ...c.hits.map((hit) => el("button", { class: "pc-found-hit", type: "button", onclick: () => openChat(c.chat, hit.item) }, hit.kind === "user" ? el("b", {}, "You: ") : null, ...Find.mark(hit.text, look.typed))))),
      !look.busy && !look.chats.length ? el("p", { class: "pc-empty small" }, "Nothing in the messages.") : null,
      !look.busy && look.older() ? el("button", { class: "pc-b", type: "button", onclick: () => { look.more(); drawFound(); } }, "Search older ones") : null,
    ].filter(Boolean)));
  }

  const gitCache = new Map();
  async function folderGit(path) {
    const show = (g) => {
      const node = document.querySelector(`.pc-git[data-folder="${CSS.escape(path)}"]`);
      if (node && g) node.textContent = g.branch ? `⎇ ${g.branch}${g.changed ? ` · ${g.changed} changed` : ""}` : "";
    };
    const known = gitCache.get(path);
    if (known && Date.now() - known.at < 30000) return show(known.git);
    gitCache.set(path, { at: Date.now(), git: known ? known.git : null });
    try {
      const info = await api("GET", `/api/codoh/folder?${q({ folder: path })}`);
      const g = info && (info.git || info);
      const git = g && g.branch ? { branch: g.branch, changed: g.changed || g.changes || 0 } : null;
      gitCache.set(path, { at: Date.now(), git });
      show(git);
    } catch (e) { /* no git line */ }
  }

  function chatRow(c, live) {
    const state = c.waiting ? "needs" : c.running ? "running" : c.unread ? "done" : "";
    const unsent = !state && !goesOnAt(c) && P.unsent.has(c.id);
    const line = c.moved ? `Moved to ${c.moved}` : c.offline ? `${c.on} can't be reached` : live && live.status ? [`${c.on ? `${c.on} · ` : ""}${live.status} · `, ticking(live.began)]
      : goesOnAt(c) ? `Goes on ${goesOnAt(c)}, when the limit resets` : c.later_at && !state ? `A message goes ${CodohLater.said(c.later_at)}` : `${agentName(c.agent)}${c.model ? ` · ${modelName(c)}` : ""}`;
    const row = el("div", { class: "pc-swipe" },
      el("div", { class: "pc-swipe-actions" },
        el("button", { class: "pc-sw rename", type: "button", onclick: () => renameChat(c) }, "Rename"),
        el("button", { class: "pc-sw delete", type: "button", onclick: () => deleteChat(c) }, "Delete")),
      el("button", { class: `pc-chat ${state}${c.offline ? " off" : ""}`, type: "button",
        onclick: () => (c.offline ? toast(`${c.on} can't be reached. Is it on, with Codoh open?`) : openChat(c.id)) },
        logo({ agent: c.agent, account: c.account, model: c.model }, state === "running"),
        el("span", { class: "pc-chat-main" }, el("b", { class: c.title_by === "ai" ? "pc-ai-named" : null }, c.pinned ? icon("pin", "pc-pinned") : null, c.muted ? icon("mute", "pc-pinned") : null, c.title),
          el("small", { class: goesOnAt(c) || (c.later_at && !state) ? "pc-goes-on" : c.moved || c.offline || (live && live.status) ? null : "pc-chat-ai" }, line)),
        el("span", { class: "pc-chat-side" }, state ? el("i", { class: `pc-live ${state}` }) : null,
          el("small", { class: state === "done" ? "pc-chat-done" : unsent ? "pc-chat-draft" : "pc-chat-time" }, state === "done" ? "Done" : unsent ? "Draft" : ago(c.updated)))));
    swipeRow(row);
    return row;
  }

  function swipeRow(row) {
    const front = row.lastChild;
    let x0 = null, dx = 0;
    front.addEventListener("touchstart", (e) => { x0 = e.touches[0].clientX; dx = 0; front.style.transition = "none"; }, { passive: true });
    front.addEventListener("touchmove", (e) => {
      if (x0 === null) return;
      dx = Math.min(0, e.touches[0].clientX - x0 + (row.classList.contains("open") ? -150 : 0));
      row.classList.add("drag");
      front.style.transform = `translateX(${Math.max(-170, dx)}px)`;
    }, { passive: true });
    front.addEventListener("touchend", () => {
      front.style.transition = ""; front.style.transform = "";
      setTimeout(() => row.classList.remove("drag"), 320);
      if (x0 === null) return;
      x0 = null;
      const wasOpen = row.classList.contains("open");
      if (dx < -60) {
        document.querySelectorAll(".pc-swipe.open").forEach((r) => r !== row && r.classList.remove("open"));
        row.classList.add("open");
      } else if (wasOpen || dx > -8) row.classList.remove("open");
    });
    front.addEventListener("click", (e) => { if (row.classList.contains("open")) { e.stopImmediatePropagation(); row.classList.remove("open"); } }, true);
  }

  function longPress(node, run) {
    let timer = null;
    node.addEventListener("touchstart", () => { timer = setTimeout(() => { timer = null; if (navigator.vibrate) navigator.vibrate(12); run(); }, 550); }, { passive: true });
    for (const kind of ["touchend", "touchmove", "touchcancel"]) node.addEventListener(kind, () => clearTimeout(timer), { passive: true });
    node.addEventListener("contextmenu", (e) => { e.preventDefault(); run(); });
  }

  function pullToRefresh(scroll, run) {
    let y0 = null, d = 0;
    const tip = el("div", { class: "pc-pull" }, icon("refresh"));
    scroll.before(tip);
    scroll.addEventListener("touchstart", (e) => { y0 = scroll.scrollTop <= 0 ? e.touches[0].clientY : null; d = 0; }, { passive: true });
    scroll.addEventListener("touchmove", (e) => {
      if (y0 === null) return;
      d = Math.max(0, Math.min(110, e.touches[0].clientY - y0));
      tip.style.height = `${d * 0.6}px`;
      tip.classList.toggle("ready", d > 80);
    }, { passive: true });
    scroll.addEventListener("touchend", async () => {
      if (y0 === null) return;
      y0 = null;
      if (d > 80) { tip.classList.add("busy"); try { await run(); } catch (e) { /* retry loop handles */ } }
      tip.classList.remove("busy", "ready");
      tip.style.height = "0";
    });
  }

  function needCard(c, card) {
    return el("div", { class: "pc-need" },
      el("button", { class: "pc-need-head", type: "button", onclick: () => openChat(c.id, card.id) },
        icon("folder"), el("small", {}, [c.where, c.on, c.title].filter(Boolean).join(" · ")), icon("chev")),
      askBody(c.id, card, true));
  }

  function projectMenu(f) {
    choose(f.name, [
      pinItem(f, { folder: f.path }),
      { label: f.general ? "New chat without a project" : "New chat here", icon: "plus", run: () => newChatSheet(f.path) },
      f.hidden ? { label: "Show in the list again", icon: "folder", run: () => hideProject(f, false) }
        : { label: f.general ? "Hide" : "Hide project", line: "Out of the list, with its chats, on the computer too", icon: "box", run: () => hideProject(f) },
      f.general && !f.chats && !f.archived ? null : { label: f.general ? "Delete all its chats" : "Remove project", line: f.general ? "The files they made stay" : "Its chats are deleted; the folder stays", icon: "trash", danger: true,
        run: () => confirmSheet(f.general ? "Delete all chats without a project?" : `Remove ${f.name}?`, `Codoh ${f.general ? "deletes" : "forgets this project and deletes"} its ${plural((f.chats || 0) + (f.archived || 0), "chat")}. The folder and its files stay on your computer.`,
          f.general ? "Delete" : "Remove", async () => { const r = await tryCall("POST", "/api/codoh/remove_project", { folder: f.path }); if (r && r.ok) { const said = f.general ? "Its chats are deleted" : `${f.name} removed`; if (r.undo) backBar(said, r.undo); else toast(said); P.pulse = ""; loadHome(); } }) },
    ].filter(Boolean));
  }

  /* Out of the list, here and on the computer. */
  async function hideProject(f, on = true) {
    const r = await tryCall("POST", "/api/codoh/hide", { folder: f.path, on });
    if (!r || !r.ok) return;
    P.pulse = "";
    loadHome();
    if (on) backBar(`${f.name} is hidden`, true, () => {}, () => hideProject(f, false));
  }

  /* Pinned: on top, here and on the computer (story 343). */
  function pinItem(it, what) {
    return { label: it.pinned ? "Unpin" : "Pin", line: it.pinned ? "" : "Keep it on top, on the computer too", icon: "pin", run: async () => {
      const r = await tryCall("POST", "/api/codoh/pin", { ...what, on: !it.pinned });
      if (r && r.ok) { P.pulse = ""; loadHome(); }
    } };
  }

  async function renameChat(c) {
    const title = await ask("Rename chat", c.title);
    if (!title) return;
    const r = await tryCall("POST", "/api/codoh/rename", { id: c.id, title });
    if (r && r.ok) { c.title = title; if (P.chat && P.chat.id === c.id) { P.chat.title = title; drawChatHead(); } P.pulse = ""; drawHome(); }
  }

  function deleteChat(c) {
    const go = async () => {
      const r = await tryCall("POST", "/api/codoh/delete", { id: c.id });
      if (!r || !r.ok) return;
      const draft = setTimeout(() => drafts.keep(c.id), 8500);  // what was typed goes when Undo does
      if (P.chatId === c.id) pop();
      store.drop(`chat.${c.id}`);
      if (P.home) P.home.chats = (P.home.chats || []).filter((x) => x.id !== c.id);  // not there yet when a notification opened the chat
      drawHome();
      backBar(`“${c.title}” is deleted`, r.undo, () => clearTimeout(draft));
    };
    if (c.undo && !c.running) go();  // it can be brought back: no need to ask
    else confirmSheet("Delete this chat?", `“${c.title}” goes, with its messages. Nothing in the project changes.`, "Delete", go);
  }

  /* ---------- the archive (ABDOH_EPIC_27.md) ---------- */

  async function archiveChat(c, on = true) {
    const r = await tryCall("POST", "/api/codoh/archive", { id: c.id, on });
    if (!r || !r.ok) return;
    if (P.chatId === c.id && P.chat) P.chat.archived = on;
    if (on && P.chatId === c.id) pop();
    P.pulse = "";
    loadHome();
    if (on) backBar(`“${c.title}” is in the archive`, true, () => {}, () => archiveChat(c, false)); else toast("Back in the list");
  }

  const muteItem = (c) => {
    const listed = ((P.home || {}).chats || []).find((x) => x.id === c.id);
    if (!listed || !listed.mute || listed.moved) return null;
    const on = !listed.muted;
    return { label: on ? "Mute" : "Unmute", line: on ? "This phone doesn't ring for it, and nothing is said" : "", icon: on ? "mute" : "volume", run: async () => {
      const r = await tryCall("POST", "/api/codoh/mute", { id: c.id, on });
      if (!r || !r.ok) return;
      listed.muted = on;
      P.pulse = "";
      loadHome();
      toast(on ? "Muted" : "Not muted any more");
    } };
  };

  const archiveItem = (c) => {
    if (c.archived) return { label: "Bring back from the archive", icon: "box", run: () => archiveChat(c, false) };
    const listed = ((P.home || {}).chats || []).find((x) => x.id === c.id);
    return listed && listed.archive && !listed.moved ? { label: "Archive", line: "Hides it from the list; search still finds it", icon: "box", run: () => archiveChat(c) } : null;
  };

  async function archiveSheet() {
    const list = el("div", { class: "pc-choices" }, skeleton(4)), found = [];
    const s = sheet("Archived chats", list, { tall: true });
    const places = ["", ...machines().filter((m) => m.online && m.archive).map((m) => m.id)];
    let left = places.length;
    await Promise.all(places.map(async (machine) => {
      let got = null;
      try { got = await call("GET", `/api/codoh/archived?${q({ machine })}`); } catch (e) { /* that one can't be reached */ }
      left -= 1;
      found.push(...((got && got.chats) || []));
      found.sort((a, b) => b.updated - a.updated);
      if (found.length) list.replaceChildren(...found.map((c) => el("button", { class: "pc-choice", type: "button", onclick: () => { s.shut(); openChat(c.id); } }, icon("box"), el("span", {}, el("b", {}, c.title || "New chat"), el("small", {}, `${short(c.folder)} · ${ago(c.updated)}`)))));
      else if (!left) list.replaceChildren(empty("Nothing is archived."));
    }));
  }

  /* Undo after deleting a chat or removing a project (an older Codoh gives no `undo`). */
  function backBar(said, undo, then = () => {}, back = null) {  // `back`: how, when it isn't a deleted one
    if (!undo) return;
    const bar = el("div", { class: "pc-undo" }, el("span", {}, said), el("button", { type: "button", onclick: async () => {
      bar.remove();
      then();
      if (back) { back(); return; }
      const r = await tryCall("POST", "/api/codoh/undelete", { undo });
      if (r && r.ok) { toast("Back again"); P.pulse = ""; loadHome(); }
    } }, icon("undo"), "Undo"));
    root().append(bar);
    setTimeout(() => bar.remove(), 8000);
  }

  /* ---------- new chat ---------- */

  /* Asked again after a minute: a new model (an agent that updated) shows without reloading. */
  async function loadModels(at = "") {  // `at`: the chat or folder; each computer has its own
    const place = placeOf(at), kept = P.models && P.models[place];
    if (kept && Date.now() - kept.at < 60000) return kept.list;
    try {
      const r = await call("GET", `/api/codoh/models${place ? `?${q({ place: at })}` : ""}`);
      if (r && r.accounts) { P.models = { ...P.models, [place]: { list: r.accounts, at: Date.now() } }; return r.accounts; }
    } catch (e) { /* the last list, if any */ }
    return kept ? kept.list : [];
  }

  function newChatSheet(folder = "") {
    const h = P.home || { folders: [] };
    const usual = ((h.folders || []).find((f) => !f.general) || (h.folders || [])[0] || {}).path || "";
    const pick = { folder: folder || store.get("lastFolder", "") || usual, account: "", model: "", name: "Default model", mode: store.get("mode", "ask"), effort: "", files: [], copy: false, where: "local", whereInfo: null };
    if (!(h.folders || []).some((f) => f.path === pick.folder)) pick.folder = usual;
    let whereSeq = 0;
    const refreshWhere = async () => {
      if (!pick.folder) return;
      const seq = ++whereSeq;
      try {
        const info = await api("GET", `/api/codoh/where?${q({ folder: pick.folder, account: pick.account, model: pick.model })}`);
        if (seq !== whereSeq) return;
        pick.whereInfo = info || null;
        if (!pick.wherePicked && info && info.where) pick.where = info.where;
        if (pick.where === "cloud" && info && info.why_not) pick.where = "local";
        if (pick.copy && info && info.copy_why_not) pick.copy = false;
        draw();
      } catch (e) { /* keep defaults */ }
    };
    /* What the project's new chats start with; what you pick here counts more. */
    const preset = () => {
      const d = ((h.folders || []).find((f) => f.path === pick.folder) || {}).defaults || {};
      Object.assign(pick, { account: "", model: "", name: d.account ? d.name || d.model || "Default model" : "Default model", effort: d.effort || "", effortPicked: false, mode: d.mode || store.get("mode", "ask"), own: Boolean(d.mode), where: d.where || "local", wherePicked: false, copy: false, whereInfo: null });
      refreshWhere();
    };
    const text = el("textarea", { class: "pc-input pc-prompt", rows: 4, placeholder: "What should Codoh do?", "aria-label": "What should Codoh do?" });
    const chips = el("div", { class: "pc-chips" });
    const files = el("div", { class: "pc-atts" });
    /* The efforts the model picked takes; every one when it didn't say (or none is picked). */
    const effortsFor = async (by) => {
      const d = ((h.folders || []).find((f) => f.path === pick.folder) || {}).defaults || {};
      const { account, model } = by.model ? by : d;
      const group = model ? (await loadModels(pick.folder)).find((g) => g.account === account) : null;
      const found = group && group.models.find((m) => m.id === model || (m.ids || []).includes(model));
      return found && found.efforts ? EFFORTS.filter((e) => !e[0] || found.efforts.includes(e[0])) : EFFORTS;
    };
    const pickEffort = async () => {
      const list = await effortsFor(pick);
      if (list.length < 2) return toast("This model has no effort setting.");
      choose("Effort", list.map((e) => ({ label: e[1], on: e[0] === pick.effort, run: () => { pick.effort = e[0]; pick.effortPicked = true; draw(); } })));
    };
    const pickWhere = () => {
      const info = pick.whereInfo || {};
      const spread = (h.spread) && !placeOf(pick.folder);
      choose("Where it runs", [
        { label: "On the computer", line: "In your folder", icon: "monitor", on: !pick.copy && pick.where === "local", run: () => { pick.copy = false; pick.where = "local"; pick.wherePicked = true; draw(); } },
        { label: "In its own copy", line: info.copy_why_not || "Other chats won't notice. You bring its changes into your project.", icon: "copy", disabled: Boolean(info.copy_why_not), on: pick.copy, run: () => { pick.copy = true; pick.where = "local"; pick.wherePicked = true; draw(); } },
        { label: "In the cloud", line: info.why_not || "Goes on while the computer is off, on a copy in a temporary GitHub branch", icon: "cloud", disabled: Boolean(info.why_not), on: !pick.copy && pick.where === "cloud", run: () => { pick.copy = false; pick.where = "cloud"; pick.wherePicked = true; draw(); } },
        { label: "Let Codoh choose", line: info.why_not || (spread ? "The computer, the cloud or another of your computers, as it fits" : "Long jobs go to the cloud, quick ones stay on the computer"), icon: "sparkle", on: !pick.copy && pick.where === "auto", run: () => { pick.copy = false; pick.where = "auto"; pick.wherePicked = true; draw(); } },
      ]);
    };
    const whereChipLabel = () => (pick.copy ? ["copy", "Own copy"] : pick.where === "cloud" ? ["cloud", "In the cloud"] : pick.where === "auto" ? ["sparkle", "Auto"] : ["monitor", "On computer"]);
    const draw = () => {
      const f = (h.folders || []).find((x) => x.path === pick.folder);
      const effort = EFFORTS.find((e) => e[0] === pick.effort) || EFFORTS[0];
      const mode = MODES.find((m) => m[0] === pick.mode) || MODES[0];
      const [wIcon, wLabel] = whereChipLabel();
      chips.replaceChildren(
        el("button", { class: "pc-chip", type: "button", onclick: () => choose("Project", (h.folders || []).map((x) => ({ label: x.name, line: x.on ? `On ${x.on}` : x.general ? "For general things" : x.path, icon: x.on ? "monitor" : x.general ? "bubble" : "folder", on: x.path === pick.folder, run: () => {
          const had = ((h.folders || []).find((f) => f.path === pick.folder) || {}).defaults;
          const other = placeOf(x.path) !== placeOf(pick.folder);
          pick.folder = x.path;
          if (other || had || x.defaults) preset();
          else refreshWhere();
          draw();
        } }))) }, icon(f && f.on ? "monitor" : f && f.general ? "bubble" : "folder"), f ? [f.name, f.on].filter(Boolean).join(" · ") : "Pick a project"),
        el("button", { class: "pc-chip", type: "button", onclick: async () => modelSheet(await loadModels(pick.folder), pick, async (m) => {
          Object.assign(pick, m);
          if (pick.effort && !(await effortsFor(pick)).some((e) => e[0] === pick.effort)) Object.assign(pick, { effort: "", effortPicked: true });
          refreshWhere();
          draw();
        }) }, icon("sparkle"), pick.name),
        el("button", { class: "pc-chip", type: "button", onclick: pickEffort }, icon("clock"), pick.effort ? `Effort: ${effort[1]}` : "Effort"),
        el("button", { class: `pc-chip mode-${pick.mode}`, type: "button", onclick: () => choose("Mode", modes().map((m) => ({ label: m[1], line: m[2], on: m[0] === pick.mode, run: () => { pick.mode = m[0]; pick.own = false; draw(); } }))) }, mode[1]),
        el("button", { class: `pc-chip${pick.copy || pick.where !== "local" ? " mode-auto_edit" : ""}`, type: "button", onclick: pickWhere }, icon(wIcon), wLabel));
      files.replaceChildren(...pick.files.map((x, n) => el("span", { class: "pc-att" }, icon("file"), x.name,
        el("button", { type: "button", "aria-label": `Remove ${x.name}`, onclick: () => { pick.files.splice(n, 1); draw(); } }, icon("x")))));
    };
    preset();
    draw();
    const mic = dictateButton(text, plainBox(text));
    const s = sheet("New chat", el("div", { class: "pc-new" }, chips, text, files,
      el("div", { class: "pc-row" },
        el("button", { class: "pc-btn", type: "button", "aria-label": "Attach a photo or file", onclick: () => pickFiles((got) => { pick.files.push(...got); draw(); }) }, icon("clip")),
        mic, el("span", { class: "pc-spacer" }),
        el("button", { class: "pc-b primary", type: "button", onclick: async (e) => {
          if (!pick.folder) return toast("Pick a project first.");
          const button = e.currentTarget;  // gone from the event once we've waited
          button.disabled = true;
          store.set("lastFolder", pick.folder);
          if (!pick.own) store.set("mode", pick.mode);  // your pick, not the project's
          await mic.said();  // still dictating: with those words
          const said = text.value.trim();
          const made = await tryCall("POST", "/api/codoh/new", { folder: pick.folder, account: pick.account, model: pick.model, mode: pick.mode, copy: pick.copy, where: pick.copy ? "local" : pick.where, text: pick.files.length ? "" : said, ...(pick.effortPicked ? { effort: pick.effort } : {}) });
          if (!made || !made.chat) { button.disabled = false; return; }
          if (made.note) toast(made.note);
          const files = [];
          for (const f of pick.files) { const a = await tryCall("POST", "/api/codoh/attach", { id: made.chat, ...f }); if (a && a.ok) files.push(a.attachment); }
          const sent = pick.files.length ? await tryCall("POST", "/api/codoh/send", { id: made.chat, text: said, attachments: files }) : made;
          if (!sent || !sent.ok) drafts.keep(made.chat, said, files);  // the chat is there: the message waits in its box
          s.shut();
          P.pulse = "";
          await openChat(made.chat);
          if (sent && sent.move) followMove(sent.move);  // Codoh picked another computer
        } }, "Start"))), { tall: true, gone: () => mic.leave() });
    setTimeout(() => text.focus(), 300);
  }

  /* Each plan a section: closed at first, then as you left it. The search looks in all of them. */
  function modelSheet(groups, current, done) {
    const ready = groups.filter((g) => g.ready && (g.models || []).length);
    const body = el("div", { class: "pc-choices" });
    const box = el("input", { class: "pc-search", type: "search", placeholder: "Search every model", "aria-label": "Search every model", oninput: () => draw() });
    const isOn = (g, m) => current.model === m.id && current.account === g.account;
    const row = (label, line, on, run) => el("button", { class: `pc-choice${on ? " on" : ""}`, type: "button", onclick: () => { s.shut(); run(); } },
      el("span", {}, el("b", {}, label), line ? el("small", {}, line) : null), on ? icon("check") : null);
    const some = (g, models) => [...models.slice(0, 40).map((m) => row(m.name, g.account === "openrouter" ? m.line : "", isOn(g, m), () => done({ account: g.account, model: m.id, name: m.name }))),
      models.length > 40 ? el("p", { class: "pc-muted" }, `${models.length - 40} more: search to find them.`) : null];
    const fold = (g) => {
      const open = store.get("plansOpen", []).includes(g.account);
      const now = g.models.find((m) => isOn(g, m));
      return [el("button", { class: `pc-choice pc-fold${open ? " open" : ""}`, type: "button", "aria-expanded": String(open), onclick: () => {
        const kept = store.get("plansOpen", []).filter((a) => a !== g.account);
        store.set("plansOpen", open ? kept : [...kept, g.account]);
        draw();
      } }, icon("chev"), el("i", { class: "pc-fold-logo", "aria-hidden": "true", html: window.Logos.svg(window.Logos.of({ account: g.account })) }), el("span", {}, el("b", {}, g.name), now && !open ? el("small", { class: "pc-fold-now" }, now.name) : null)),
      open ? el("div", { class: "pc-fold-body" }, some(g, now && g.models.length > 40 ? [now, ...g.models.filter((m) => m !== now)] : g.models)) : null];
    };
    const draw = () => {
      const words = box.value.toLowerCase().split(/\s+/).filter(Boolean);
      if (!words.length) {
        body.replaceChildren(...[row("Default model", "The one Codoh picks for the plan", !current.model, () => done({ account: "", model: "", name: "Default model" })), ...ready.flatMap(fold),
          ready.length ? null : el("p", { class: "pc-muted" }, "No other models are ready. Set them up in Codoh on your computer.")].filter(Boolean));
        return;
      }
      const rows = ready.flatMap((g) => {
        const hits = g.models.filter((m) => words.every((w) => `${g.name} ${m.name} ${m.id}`.toLowerCase().includes(w)));
        return hits.length ? [el("p", { class: "pc-fold-title" }, g.name), ...some(g, hits)] : [];
      }).filter(Boolean);
      body.replaceChildren(...(rows.length ? rows : [el("p", { class: "pc-muted" }, "No model is called that.")]));
    };
    draw();
    const s = sheet("Model", el("div", {}, ready.length ? el("div", { class: "pc-searchbar pc-model-search" }, icon("search"), box) : null, body), { tall: true });
  }

  function pickFiles(done) {
    const input = el("input", { type: "file", multiple: true, accept: "image/*,.txt,.md,.pdf,.json,.csv,.log,.py,.js,.ts,.html,.css" });
    input.addEventListener("change", async () => {
      const out = [];
      for (const file of input.files) {
        try { out.push(await readFile(file)); } catch (e) { toast(e.message || `Couldn't read ${file.name}.`); }
      }
      if (out.length) done(out);
    });
    input.click();
  }

  /* Files that were read go to the chat's folder on the computer: what it calls them. */
  async function sendUp(chatId, files) {
    const out = [];
    for (const f of (files || []).slice(0, RP.FILES)) {
      const r = await tryCall("POST", "/api/codoh/attach", { id: chatId, ...f });
      if (r && r.ok && r.attachment) out.push(r.attachment);
    }
    return out;
  }

  async function readFile(file) {
    if (file.type.startsWith("image/") && file.type !== "image/gif") {
      const url = URL.createObjectURL(file);
      const img = await new Promise((ok, bad) => { const i = new Image(); i.onload = () => ok(i); i.onerror = bad; i.src = url; });
      const scale = Math.min(1, 1600 / Math.max(img.width, img.height));
      const canvas = el("canvas", { width: Math.round(img.width * scale), height: Math.round(img.height * scale) });
      canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
      URL.revokeObjectURL(url);
      const data = canvas.toDataURL("image/jpeg", 0.85).split(",")[1];
      return { name: file.name.replace(/\.\w+$/, "") + ".jpg", data, mime: "image/jpeg" };
    }
    if (file.size > 1400000) throw new Error(`${file.name} is too big to send from the phone.`);
    const data = await new Promise((ok, bad) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(",")[1]); r.onerror = bad; r.readAsDataURL(file); });
    return { name: file.name, data, mime: file.type || "application/octet-stream" };
  }

  /* What was said, grey until the computer's orchestrator tidied it into a clean message
     (story 294). Typing meanwhile keeps the words as heard. */
  async function tidyDictation(box, reply, part, before, raw, chatId) {
    const mark = () => { if (reply.current() === part) box.classList.remove("pc-tidying"); };
    box.classList.toggle("pc-tidying", reply.current() === part);
    box.addEventListener("input", mark);
    let r = null;
    try { r = await call("POST", "/api/codoh/tidy", { text: raw, id: chatId || "" }, { timeout: 24000 }); } catch (e) { r = null; }
    box.removeEventListener("input", mark);
    box.classList.remove("pc-tidying");
    if (r && r.ok && r.text) reply.put(part, (text) => (text === `${before}${raw}` ? `${before}${r.text}` : null));
  }

  /* A plain text box (New chat), written to as the message box's parts are. */
  const plainBox = (box) => ({
    current: () => null,
    put: (_part, change) => {
      const now = change(box.value);
      if (now === null || now === undefined) return;
      box.value = now;
      box.dispatchEvent(new Event("input"));
    },
  });

  /* Dictation via standalone Codoh /api/voice (CodohVoiceService STT), into `reply`'s part. */
  function dictateButton(box, reply) {
    const state = { on: false, left: false, stream: null, node: null, src: null, chunks: [], rate: 16000 };
    const button = el("button", { class: "pc-btn", type: "button", "aria-label": "Dictate", onclick: () => (state.on ? finish() : start()) }, icon("mic"));
    let writing = null;

    async function start() {
      let stream;
      try { stream = await openMic(); } catch (error) { return toast(error.message || "The microphone isn't available."); }
      if (state.left) return off(stream);  // its page is gone already
      state.stream = stream;
      state.chunks = [];
      if (stream) {
        const ctx = audioContext();
        state.rate = ctx.sampleRate;
        state.src = ctx.createMediaStreamSource(stream);
        state.node = ctx.createScriptProcessor(4096, 1, 1);
        state.node.onaudioprocess = (e) => state.chunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
        state.src.connect(state.node);
        state.node.connect(ctx.destination);
      }
      state.on = true;
      button.classList.add("rec");
      composerState();
    }

    const off = (stream) => { if (stream) stream.getTracks().forEach((t) => t.stop()); };

    /* The microphone goes off; the words said, once the computer wrote them. */
    async function heard() {
      state.on = false;
      button.classList.remove("rec");
      if (state.node) { state.node.disconnect(); state.node.onaudioprocess = null; }
      if (state.src) state.src.disconnect();
      off(state.stream);
      const pcm = DEMO ? new ArrayBuffer(32000) : toPcm16k(state.chunks, state.rate);
      state.chunks = [];
      const r = await call("POST", "/api/voice", pcm, { timeout: 60000 });
      return String((r && r.text) || "").trim();
    }

    function finish() {
      writing = write().finally(() => { writing = null; });
      return writing;
    }

    /* What's being said, or was just said: done once its words are in the box and tidied. Null
       when there's nothing to wait for. */
    button.said = () => (state.on ? finish() : writing);

    async function write() {
      const chatId = P.chatId, part = reply.current();  // it's for this part, also when another is written meanwhile
      let tidied = null;
      button.classList.add("busy");
      try {
        const words = await heard();
        if (words && state.left) lateWords(chatId, words);
        else if (words) {
          let before = "";
          reply.put(part, (text) => {
            before = text.trim() ? `${text.trimEnd()} ` : "";
            return `${before}${words}`;
          });
          tidied = tidyDictation(box, reply, part, before, words, chatId);
        } else toast("Nothing heard.");
      } catch (error) { if (!(error instanceof Unpaired)) toast(error.message || "Couldn't hear that."); }
      button.classList.remove("busy");
      await tidied;
    }

    /* Its page is left: the microphone goes off, and what was said goes to the chat it was said
       in (New chat has none yet: closing it drops it). */
    button.leave = (chatId) => {
      state.left = true;
      if (!state.on) return;
      const words = heard();
      if (chatId) words.then((text) => text && lateWords(chatId, text)).catch(() => toast("Couldn't hear what you said last."));
      else words.catch(() => {});
    };
    button.hears = () => state.on;
    return button;
  }

  /* What was said in a chat that was left before the words were written. */
  function lateWords(chatId, words) {
    if (!chatId) return;
    if (P.chatId === chatId && P.reply) {  // back in it by now
      P.reply.put(P.reply.current(), (text) => [text.trimEnd(), words].filter(Boolean).join(" "));
      return;
    }
    drafts.add(chatId, words);
    toast("What you said waits in its chat.");
  }

  /* ---------- voice call: the phone listens and speaks, the computer thinks ---------- */

  /* Speech starts above this loudness and ends after a pause; the phone's own echo
     cancelling keeps Codoh's voice out of the microphone, so talking over it is loud enough. */
  /* `start`/`over`: the least loudness taken for talk (over Codoh's voice); `snr`/`overSnr`: how far
     above the room it must be, which is measured all the time (a quiet microphone works too). */
  const CALL = { start: 0.012, over: 0.04, snr: 3.5, overSnr: 6, pause: 650, minTalk: 300, longest: 45000, overFrames: 4 };

  let callOn = false;
  let tellOnCall = null; // news during a call: it says it

  async function startCall() {
    if (callOn) return;
    callOn = true;
    // an iPhone only lets a page make sound that was started by the tap itself
    const ctx = DEMO ? null : audioContext();
    if (ctx && ctx.state === "suspended") ctx.resume().catch(() => {});
    if (window.speechSynthesis && !DEMO) speechSynthesis.speak(new SpeechSynthesisUtterance(""));
    let stream;
    try { stream = await openMic(); } catch (error) { callOn = false; return toast(error.message || "The microphone isn't available."); }
    const call_ = { on: true, state: "listening", muted: false, stream, chunks: [], talking: false, since: 0, last: 0, over: 0, turn: 0, busy: false, floor: 0.004, fresh: "1" };
    const state = el("div", { class: "pc-call-state" }, "Listening");
    const clock = el("div", { class: "pc-call-time" }); // like a phone call: how long, never a transcript
    const mute = el("button", { class: "pc-call-btn", type: "button" }, "Mute");
    const orb = el("div", { class: "call-logo", "data-state": "listening" }, el("div", { class: "call-logo-mark", html: codohSvg(' aria-hidden="true"') }));
    const root = el("div", { class: "pc-call", "data-state": "listening" }, orb, state, clock, el("div", { class: "pc-call-row" }, mute,
      el("button", { class: "pc-call-btn end", type: "button", onclick: () => end() }, "End call")));
    document.body.appendChild(root);
    window.PhoneBack.changed();
    const show = (s) => { call_.state = s; root.dataset.state = orb.dataset.state = call_.muted ? "muted" : s; state.textContent = call_.muted ? "Muted" : { listening: "Listening", thinking: "Thinking", speaking: "Speaking" }[s]; };
    const line = (how, pcm) => call("POST", `/api/call/turn?${how}&chat=${encodeURIComponent(P.chatId || "")}`, pcm || new ArrayBuffer(0), { timeout: 60000 });
    line("new=1").then(() => { call_.fresh = "0"; }, () => {});  // the chat's agent gets ready meanwhile
    const began = Date.now();
    const tick = () => { const s = Math.floor((Date.now() - began) / 1000); clock.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
    tick();
    const ticker = setInterval(tick, 1000);
    mute.onclick = () => { call_.muted = !call_.muted; mute.textContent = call_.muted ? "Unmute" : "Mute"; call_.chunks = []; call_.talking = false; show(call_.state); };
    let src = null, node = null;
    function end() {
      if (!call_.on) return;
      call_.on = callOn = false;
      tellOnCall = null;
      line("end=1").catch(() => {});
      if (window.speechSynthesis) speechSynthesis.cancel();
      if (node) { node.disconnect(); node.onaudioprocess = null; }
      if (src) src.disconnect();
      if (stream) stream.getTracks().forEach((t) => t.stop());
      clearInterval(ticker);
      root.remove();
      window.PhoneBack.changed();
    }
    function speak(text) {
      return new Promise((done) => {
        if (!window.speechSynthesis || DEMO) return setTimeout(done, DEMO ? 1200 : 0);
        const u = call_.voice = new SpeechSynthesisUtterance(text); // kept: some browsers drop it mid-word otherwise
        u.onend = u.onerror = () => done();
        speechSynthesis.speak(u);
      });
    }
    async function turn(pcm) {
      const mine = ++call_.turn, over = () => !call_.on || call_.turn !== mine; // you cut in: a newer turn
      call_.busy = true; show("thinking");
      try {
        const r = await line(`new=${call_.fresh}`, pcm);
        call_.fresh = "0";
        if (over()) return;
        if (r && r.text) {
          if (r.chat && r.chat !== P.chatId) openChat(r.chat);  // "open the login chat"
          if (r.reply) { call_.chunks = []; call_.over = 0; show("speaking"); await speak(r.reply); }
          if (over()) return;
          if (r.hang_up) return end();
        }
      } catch (error) { if (!(error instanceof Unpaired)) toast(error.message || "Couldn't hear that."); }
      if (over()) return;
      call_.busy = false;
      show("listening");
      tellNews();
    }
    /* A chat is done or asks something: said once nobody talks, and you can talk over it. */
    const news = [];
    async function tellNews() {
      if (!call_.on || call_.busy || call_.talking || !news.length) return;
      const mine = ++call_.turn;
      Object.assign(call_, { busy: true, chunks: [], over: 0 });
      show("speaking");
      await speak(news.shift());
      if (!call_.on || call_.turn !== mine) return;
      call_.busy = false;
      show("listening");
      tellNews();
    }
    tellOnCall = (text) => { news.push(text); tellNews(); };
    if (DEMO || !stream) {
      show("listening");
      setTimeout(() => call_.on && turn(new ArrayBuffer(32000)), 1200);
      return;
    }
    for (const track of stream.getTracks()) track.addEventListener("ended", () => { if (call_.on) { end(); toast("The call ended: the microphone stopped."); } });
    src = ctx.createMediaStreamSource(stream);
    node = ctx.createScriptProcessor(2048, 1, 1);
    src.connect(node); node.connect(ctx.destination);
    node.onaudioprocess = (e) => {
      if (!call_.on || call_.muted) return;
      const data = new Float32Array(e.inputBuffer.getChannelData(0));
      let sum = 0;
      for (let i = 0; i < data.length; i++) sum += data[i] * data[i];
      const level = Math.sqrt(sum / data.length), now = Date.now();
      const loud = level > Math.max(CALL.start, call_.floor * CALL.snr);
      if (call_.busy) {
        // Codoh is thinking or speaking: only clearly louder talking, for a moment, cuts in
        if (call_.state !== "speaking") return;
        call_.chunks.push(data);
        if (call_.chunks.length > CALL.overFrames + 2) call_.chunks.shift();
        call_.over = level > Math.max(CALL.over, call_.floor * CALL.overSnr) ? call_.over + 1 : 0;
        if (call_.over < CALL.overFrames) return;
        call_.turn++; // the turn being spoken is over: what you say now is the next one
        if (window.speechSynthesis) speechSynthesis.cancel();
        Object.assign(call_, { busy: false, over: 0, talking: true, since: now - 200, last: now });
        show("listening");
        return;
      }
      if (!call_.talking) {
        call_.chunks.push(data);
        if (call_.chunks.length > 4) call_.chunks.shift(); // a little before the first word
        if (loud) { call_.talking = true; call_.since = now; call_.last = now; } else call_.floor += (level - call_.floor) * 0.05;
        return;
      }
      call_.chunks.push(data);
      if (loud) call_.last = now;
      if (now - call_.last > CALL.pause || now - call_.since > CALL.longest) {
        const spoke = call_.last - call_.since;
        const pcm = spoke >= CALL.minTalk ? toPcm16k(call_.chunks, ctx.sampleRate) : null;
        call_.chunks = []; call_.talking = false;
        if (pcm) turn(pcm);
        else tellNews();
      }
    };
  }

  /* ---------- chat view ---------- */

  /* What the box has, kept for its chat: a moment after each change, so it's there again when
     you come back to it, or when the phone closed the app. */
  const drafts = RP.drafts(`${CACHE}drafts`);

  function keepDraft() {
    clearTimeout(P.draftTimer);
    P.draftTimer = 0;
    if (P.chatId && P.reply && !P.editing && document.getElementById("pc-input")) drafts.keep(P.chatId, P.reply.message(), P.attachments);
  }

  function draftSoon() {
    if (!P.draftTimer) P.draftTimer = setTimeout(keepDraft, 400);
  }

  document.addEventListener("visibilitychange", () => { if (document.hidden) { keepDraft(); if (P.seenTimer) keepSeen(); } });

  /* The end of each chat as it was seen last, so it's there at once when you open it. Only the
     chats opened latest, and not all of a long one: the phone gives a page 5 MB, and a full one
     keeps nothing any more (no drafts either). */
  const SEEN_CHATS = 12, SEEN_CHARS = 200000;

  function keepSeen() {
    clearTimeout(P.seenTimer);
    P.seenTimer = 0;
    if (!P.chatId || !P.rev || !P.order.length) return;
    const items = [];
    for (let i = P.order.length - 1, size = 0; i >= 0 && items.length < 150; i--) {
      const item = P.items.get(P.order[i]);
      size += JSON.stringify(item).length;
      if (size > SEEN_CHARS && items.length) break;
      items.unshift(item);
    }
    const ids = [P.chatId, ...store.get("seen", []).filter((id) => id !== P.chatId)].slice(0, SEEN_CHATS);
    for (const k of store.keys()) if (k.startsWith("chat.") && !ids.includes(k.slice(5))) store.drop(k);
    while (!store.set(`chat.${P.chatId}`, { chat: P.chat, items }) && ids.length > 1) store.drop(`chat.${ids.pop()}`);
    store.set("seen", ids);
  }

  /* Soon, not at each word that comes in: writing it is slow on a phone. */
  function seenSoon() {
    if (!P.seenTimer) P.seenTimer = setTimeout(keepSeen, P.running ? 5000 : 500);
  }

  function openChat(id, item = "") {
    for (const left of root().querySelectorAll(".pc-out")) left.remove();  // still sliding away, with the same ids
    while (P.views.length > 1) { const v = P.views.pop(); if (v.gone) v.gone(); v.node.remove(); }
    if (P.sideSheet) { P.sideSheet.shut(); P.sideSheet = null; }  // it's about the chat you leave
    P.chatId = id;
    P.chat = (P.home && (P.home.chats || []).find((c) => c.id === id)) || { id, title: "Codoh", agent: "claude" };
    P.chat = { ...P.chat };
    P.rev = 0; P.mark = ""; P.items = new Map(); P.order = []; P.from = null; P.queue = []; P.paused = false; P.route = "auto";
    P.tab = "chat"; P.fresh = 0; P.atEnd = true; P.focus = item; P.running = false; P.status = ""; P.control = null;
    P.branch = ""; P.branchFor = ""; P.repo = ""; P.repos = []; P.filesRel = ""; P.hist = null; P.lost = false; P.wasMoved = false;
    blockNodes.clear();
    const cached = store.get(`chat.${id}`);
    const draft = drafts.get(id);
    P.attachments = draft.files;
    push(chatView());
    if (draft.text) P.reply.set(draft.text);
    if (cached && cached.items) apply(cached, true);
    else document.getElementById("pc-thread").replaceChildren(skeleton(7));
    chatLoop();
  }

  /* Is what was asked for still wanted? No, once you're in another chat or it was asked again. */
  const asked = {};
  function latest(slot) {
    const turn = asked[slot] = (asked[slot] || 0) + 1, id = P.chatId;
    return () => asked[slot] === turn && P.chatId === id;
  }

  async function branchOf() {
    if (!P.chat || !P.chat.folder) return;
    const now = latest("branch");
    try {
      const info = await api("GET", `/api/codoh/folder?${q({ folder: P.chat.folder })}`);
      if (now() && info && info.git && info.git.branch) { P.branch = info.git.branch; drawChatHead(); }
    } catch (e) { /* no branch */ }
  }

  function chatView() {
    const node = el("section", { class: "pc-chatview" },
      el("header", { class: "pc-head" },
        el("button", { class: "pc-btn", type: "button", "aria-label": "Back", onclick: pop }, icon("back")),
        el("div", { class: "pc-head-title", id: "pc-chat-title" }),
        el("span", { class: "pc-pill", id: "pc-state" }),
        el("button", { class: "pc-btn", type: "button", "aria-label": "Chat menu", onclick: chatMenu }, icon("dots"))),
      el("nav", { class: "pc-tabs", role: "tablist" }, [["chat", "Chat"], ["changes", "Changes"], ["files", "Files"], ["history", "History"], ["terminal", "Terminal"]].map(([k, label]) =>
        el("button", { class: `pc-tab${k === "chat" ? " on" : ""}`, type: "button", role: "tab", "data-tab": k, onclick: () => showTab(k) }, label))),
      el("div", { class: "pc-pane on", id: "pc-pane-chat" },
        el("div", { class: "pc-scroll pc-thread", id: "pc-thread" }),
        el("button", { class: "pc-jump needs", id: "pc-needs", type: "button", hidden: true, onclick: () => scrollToNeeds() }, "Needs you ", icon("arrow")),
        el("button", { class: "pc-jump", id: "pc-latest", type: "button", hidden: true, onclick: () => toEnd(true) }, icon("arrow"), el("span", { id: "pc-latest-n" })),
        composer()),
      el("div", { class: "pc-pane", id: "pc-pane-changes" }),
      el("div", { class: "pc-pane", id: "pc-pane-files" }),
      el("div", { class: "pc-pane", id: "pc-pane-history" }),
      el("div", { class: "pc-pane", id: "pc-pane-terminal" }));
    const thread = node.querySelector("#pc-thread");
    thread.addEventListener("scroll", () => {
      P.atEnd = thread.scrollHeight - thread.scrollTop - thread.clientHeight < 80;
      if (P.atEnd) P.fresh = 0;
      jumpButtons();
      if (P.from && thread.scrollTop < 1.5 * thread.clientHeight) drawAbove();
    }, { passive: true });
    pressMessages(thread);
    setTimeout(() => drawChatHead(), 0);
    return { node, gone: () => { leaveEdit(); keepDraft(); keepSeen(); if (P.mic) P.mic.leave(P.chatId); P.chatGen++; P.chatId = ""; clearInterval(P.term.timer); if (P.home) drawHome(); } };
  }

  function drawChatHead() {
    const title = document.getElementById("pc-chat-title");
    if (!title || !P.chat) return;
    const c = P.chat;
    const where = c.where || short(c.folder);
    title.replaceChildren(el("b", {}, c.title || "Codoh"), el("small", {}, [where, placeOf(P.chatId) ? machineName(placeOf(P.chatId)) : "", P.branch ? `⎇ ${P.branch}` : "", modelName(c)].filter(Boolean).join(" · ")));
    const pill = document.getElementById("pc-state");
    if (pill) {
      const waiting = P.status === "Waiting for you";
      pill.className = `pc-pill ${waiting ? "needs" : P.running ? "running" : ""}`;
      pill.replaceChildren(...(waiting ? ["Needs you"] : P.running ? ["● ", ticking(P.began)] : ["Idle"]));
    }
  }

  /* A cloud task: how it goes, and what to do with its work. */
  const CLOUD_STATE = {
    running: "Working in the cloud", ready: "Done. Its changes are ready", done: "Done. It changed no files",
    stopped: "Not waiting for it anymore", failed: "It didn't work", brought: "Its changes are in your folder",
    asked: "It asks you something",
  };
  /* A used-up limit, with no other plan ready: until when, and that the chat goes on by itself
     then. Afterwards it's one line that says so. */
  function limitCard(item) {
    if (item.state !== "waiting") return el("div", { class: "pc-note" }, [item.text, item.then].filter(Boolean).join(" "));
    const button = (label, how, primary) => el("button", { class: `pc-b small${primary ? " primary" : ""}`, type: "button",
      onclick: () => tryCall("POST", "/api/codoh/go_on", { id: P.chatId, how }) }, label);
    return el("div", { class: "pc-card pc-limit" },
      el("div", { class: "pc-limit-head" }, icon("clock"), el("b", {}, item.text)),
      item.on ? el("p", {}, item.then) : null,
      el("div", { class: "pc-limit-row" }, item.on
        ? [button("Go on now", "now"), button("Don't wait", "off")]
        : [button(`Go on ${item.clock}`, "on", true), button("Go on now", "now")]));
  }

  /* When a chat that a used-up limit stopped goes on by itself ("at 2:10 AM", "Sun 12 PM"). */
  function goesOnAt(c) {
    if (!c.goes_on_at || c.running) return "";
    const at = new Date((c.goes_on_at - 60) * 1000);
    const day = at - Date.now() > 20 * 3600000 ? at.toLocaleDateString("en-US", { weekday: "short" }) : "at";
    return `${day} ${at.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" }).replace(":00", "")}`;
  }

  function cloudCard(item) {
    const act = (action, said) => async () => {
      const r = await tryCall("POST", "/api/codoh/cloud", { id: P.chatId, action });
      if (r && r.ok && said) toast(said);
    };
    const link = (href, text) => (/^https?:\/\//i.test(String(href || "").trim())
      ? el("a", { class: "pc-route", href: String(href).trim(), target: "_blank", rel: "noopener" }, text)
      : el("span", { class: "pc-route" }, text));
    const button = (text, run) => el("button", { class: "pc-route on", type: "button", onclick: run }, text);
    const needs = item.state === "running" && item.needs;  // it waits there for something Codoh can't show
    const back = ["ready", "stopped"].includes(item.state) || (item.state === "asked" && (item.commits || []).length);
    return el("div", { class: `pc-card pc-cloud${needs || item.state === "asked" ? " needs" : ""}` },
      el("b", {}, needs ? "It waits for you" : CLOUD_STATE[item.state] || "In the cloud"),
      needs || (item.state === "running" && item.quiet) ? el("p", {}, needs || item.quiet) : null,
      item.stat ? el("small", {}, item.stat) : null,
      el("div", { class: "pc-cloud-row" },
        needs && item.url ? link(item.url, "Open") : null,
        back ? button("Bring back", act("bring_back", "The changes are in your folder")) : null,
        item.state === "running" ? button("Mark done", act("done")) : null,
        !needs && item.url ? link(item.url, "Open") : null,
        item.web && (item.commits || []).length ? link(`${item.web}/compare/${item.branch}?expand=1`, "Pull request") : null));
  }

  /* ---------- a chat's own copy of the project (owncopy.js says what's in the card) ---------- */

  async function copyAct(action, value, item) {
    const id = P.chatId, act = (what, more = null) => tryCall("POST", "/api/codoh/copy", { id, action: what, value: more });
    if (action === "look") {
      const found = item && item.view ? { files: item.files, view: item.view } : await act("look");
      if (!found || found.ok === false) return;
      if (!found.files) { toast("There's nothing new in the copy."); return; }
      openCommit({ hash: found.view, subject: "New in its copy", short: "", author: plural(found.files, "file") });
      return;
    }
    if (action === "throw") {
      const r = await call("POST", "/api/codoh/copy", { id, action, value: false }).catch(() => null);
      if (r && r.unsaved) choose(CodohCopy.lost(r.unsaved), [{ label: "Throw it away", icon: "trash", danger: true, run: () => act("throw", true) }, { label: "Keep it", icon: "check", run: () => {} }]);
      else if (!r || !r.ok) toast((r && r.error) || "Can't reach Codoh right now.");
      return;
    }
    const r = await act(action === "again" ? "start" : action, value);
    if (!r || !r.ok) return;
    if (r.files && ["bring", "sort"].includes(action)) toast(`${r.files === 1 ? "1 file is" : `${r.files} files are`} in your project now`);
    if (action === "install") toast("Installing in the terminal");
  }

  const copyButtons = (list, item) => list.map(([action, label, more]) => el("button", { class: `pc-route${more === true ? " on" : ""}`, type: "button", "aria-label": label || "Not needed", onclick: async (e) => {
    const all = [...e.currentTarget.parentNode.querySelectorAll("button")];
    all.forEach((b) => { b.disabled = true; });  // git takes a moment: not twice
    try { await copyAct(action, more === true ? null : more, item); } finally { all.forEach((b) => { b.disabled = false; }); }
  } }, label || icon("x")));

  function copyCard(item) {
    if (item.state === "old") return el("div", { hidden: true });
    const said = CodohCopy.card(item, (P.chat || {}).title, item.state === "brought" ? [] : (P.copy || {}).open);
    return el("div", { class: `pc-card pc-cloud${said.state === "needs" ? " needs" : ""}` }, el("b", {}, said.head),
      said.line ? el("p", {}, said.line) : null, el("small", {}, `+${item.added || 0} −${item.removed || 0}`),
      said.buttons.length ? el("div", { class: "pc-cloud-row" }, copyButtons(said.buttons, item)) : null);
  }

  /* Over the message box: the copy is being made, or what it doesn't have. */
  function drawCopy(copy) {
    P.copy = copy;
    const strip = document.getElementById("pc-copy"), said = CodohCopy.bar(copy), key = JSON.stringify([said, P.chatId]);
    if (!strip || strip.dataset.key === key) return;
    strip.dataset.key = key;
    strip.hidden = !said;
    strip.replaceChildren(...(!said ? [] : [el("div", { class: "pc-copying" }, el("span", { role: "status" }, said.text), copyButtons(said.buttons))]));
  }

  async function forkToCopy() {
    const r = await tryCall("POST", "/api/codoh/copy", { id: P.chatId, action: "fork" });
    if (!r || !r.ok) return;
    P.pulse = "";
    pop();
    openChat(r.chat.id);
  }

  /* For the chat's menu. */
  function copyItems(row) {
    if (P.copy && P.copy.state === "ready") {
      return [{ label: "Its own copy", line: "Bring its work into your project, or throw it away", icon: "copy", run: () => choose("Its own copy", [
        { label: "Bring into my project", line: "What's new in it, not committed", icon: "check", run: () => copyAct("bring") },
        { label: "Look at the changes", icon: "file", run: () => copyAct("look") },
        { label: "Throw away", icon: "trash", danger: true, run: () => copyAct("throw") }]) }];
    }
    if (P.copy || row.copies === false || !P.order.length) return [];
    return [{ label: "Go on in its own copy", line: "A fork works there; this chat stays as it is", icon: "copy", run: forkToCopy }];
  }

  const RUNS = [["local", "On the computer", "In your folder", "monitor"], ["cloud", "In the cloud", "Goes on while the computer is off, on a copy in a temporary GitHub branch", "cloud"], ["auto", "Let Codoh choose", "Long jobs go to the cloud, quick ones stay on the computer", "sparkle"]];
  const runLine = (r) => (r[0] === "auto" && (P.home || {}).spread && !placeOf(P.chatId) && !P.order.length ? "The computer, the cloud or another of your computers, as it fits" : r[2]);

  async function setChat(changes) {
    const r = await tryCall("POST", "/api/codoh/configure", { id: P.chatId, ...changes });
    if (r && r.ok) { const { where: runs, ...rest } = changes; Object.assign(P.chat, rest, runs ? { runs } : {}); drawChatHead(); composerState(); toast("Changed"); }
    return r;
  }

  function modeSheet() {
    const c = P.chat || {};
    choose("Mode", modes().map((m) => ({ label: m[1], line: m[2], on: m[0] === (c.mode || "ask"), run: () => setChat({ mode: m[0] }) })));
  }

  async function effortSheet() {
    const c = P.chat || {};
    const groups = await loadModels(P.chatId);
    const group = groups.find((g) => g.account === c.account);
    const found = group && group.models.find((m) => m.id === c.model || (m.ids || []).includes(c.model));
    const list = found && found.efforts ? EFFORTS.filter((e) => !e[0] || found.efforts.includes(e[0])) : EFFORTS;
    if (list.length < 2) return toast("This model has no effort setting.");
    choose("Effort", list.map((e) => ({ label: e[1], on: e[0] === (c.effort || ""), run: () => setChat({ effort: e[0] }) })));
  }

  async function whereSheet() {
    const c = P.chat || {};
    let info = {};
    try { info = await api("GET", `/api/codoh/where?${q({ id: P.chatId })}`) || {}; } catch (e) { /* fallback */ }
    const mine = Boolean(P.copy);
    const row = ((P.home || {}).chats || []).find((x) => x.id === P.chatId) || {};
    const opts = [
      { label: "On the computer", icon: "monitor", line: mine ? "Throws the copy away; the chat goes on in your project" : "In your folder", on: !mine && (c.runs || "local") === "local",
        run: () => (mine ? copyAct(P.copy.state === "failed" ? "here" : "throw") : setChat({ where: "local" })) },
      row.copies !== false ? (mine || !P.order.length
        ? { label: "In its own copy", icon: "copy", line: mine ? "On the computer" : (info.copy_why_not || "Other chats won't notice. You bring its changes into your project."), disabled: !mine && Boolean(info.copy_why_not), on: mine,
          run: () => { if (!mine) copyAct("start"); } }
        : { label: "Go on in its own copy", icon: "copy", line: info.copy_why_not || "A fork works there; this chat stays as it is", disabled: Boolean(info.copy_why_not), run: forkToCopy }) : null,
      { label: "In the cloud", icon: "cloud", line: info.why_not || RUNS[1][2], disabled: Boolean(info.why_not), on: !mine && (c.runs || "local") === "cloud", run: () => setChat({ where: "cloud" }) },
      { label: "Let Codoh choose", icon: "sparkle", line: info.why_not || runLine(RUNS[2]), disabled: mine, on: !mine && (c.runs || "local") === "auto", run: () => setChat({ where: "auto" }) },
    ].filter(Boolean);
    choose("Where it runs", opts);
  }

  function chatMenu() {
    const c = P.chat || {};
    const mode = MODES.find((m) => m[0] === c.mode) || MODES[0];
    const effort = EFFORTS.find((e) => e[0] === (c.effort || "")) || EFFORTS[0];
    choose(c.title || "Chat", [
      { label: "Side chat (/side)", line: "Ask on the side without cluttering the thread", icon: "bubble", run: () => openSideSheet("") },
      { label: `Model: ${modelName(c)}`, icon: "sparkle", run: async () => modelSheet(await loadModels(P.chatId), c, (m) => m.model && setChat({ account: m.account, model: m.model })) },
      { label: `Mode: ${mode[1]}`, icon: "check", run: modeSheet },
      { label: `Effort: ${effort[1]}`, icon: "clock", run: effortSheet },
      { label: P.copy ? "Runs: In its own copy" : `Runs: ${(RUNS.find((r) => r[0] === (c.runs || "local")) || RUNS[0])[1]}`, icon: P.copy ? "copy" : (RUNS.find((r) => r[0] === (c.runs || "local")) || RUNS[0])[3], run: whereSheet },
      { label: "Run", line: "The project's scripts", icon: "term", run: runSheet },
      ...copyItems(((P.home || {}).chats || []).find((x) => x.id === P.chatId) || {}),
      ...moveItems(c),
      pinItem(((P.home || {}).chats || []).find((x) => x.id === P.chatId) || {}, { id: P.chatId }),
      { label: "Your prompts", line: "Texts you use often", icon: "bookmark", run: promptsSheet },
      { label: "Customize the message row", line: "Move and hide its buttons", icon: "dots", run: customizeRow },
      { label: "Rename", icon: "file", run: () => renameChat(c) },
      { label: "Name it with AI", icon: "sparkle", run: async () => { const r = await tryCall("POST", "/api/codoh/name", { id: P.chatId }); if (r && r.ok) toast("Naming it…"); } },
      P.running ? { label: "Stop", icon: "stop", danger: true, run: stop } : null,
      ((((P.home || {}).chats || []).find((x) => x.id === P.chatId) || {}).export) ? { label: "Save or share", line: "As a document", icon: "save", run: saveChat } : null,
      muteItem({ id: P.chatId }),
      archiveItem({ ...c, id: P.chatId }),
      { label: "Delete chat", icon: "trash", danger: true, run: () => deleteChat(c) },
    ].filter(Boolean));
  }

  /* ---------- to another computer ---------- */

  function moveItems(c) {
    const on = placeOf(P.chatId);
    if (c.moved || !machines().length) return [];
    return [...(on ? [""] : []), ...machines().filter((m) => m.online && m.id !== on).map((m) => m.id)]
      .map((to) => ({ label: `Move to ${machineName(to)}`, line: "With its code and unsaved changes", icon: "monitor", run: () => moveSheet(to) }));
  }

  /* The question before a move: what goes along, and which private files. */
  async function moveSheet(to) {
    const id = P.chatId, name = machineName(to), from = machineName(placeOf(id));
    const body = el("div", { class: "pc-move" }, skeleton(3));
    const go = el("button", { class: "pc-b primary", type: "button", disabled: true }, "Move it");
    const s = sheet(`Move to ${name}`, body, { actions: [el("button", { class: "pc-b", type: "button", onclick: () => s.shut() }, "Cancel"), go] });
    let found;
    try { found = await call("GET", `/api/codoh/move_look?${q({ id, to })}`, undefined, { timeout: 40000 }); } catch (e) { found = null; }
    if (!body.isConnected) return;
    if (!found || !found.ok || found.why_not) {
      body.replaceChildren(el("p", {}, (found && (found.why_not || found.error)) || "Can't reach Codoh right now."));
      return;
    }
    const tick = (type, text, line, checked = false) => {
      const input = el("input", { type, name: `pc-move-${type}`, checked });
      return { input, node: el("label", { class: "pc-tick" }, input, el("span", {}, el("b", {}, text), line ? el("small", {}, line) : null)) };
    };
    const wait = tick("radio", "When this reply is done", "It finishes there first", true);
    const stopNow = tick("radio", "Stop it and move now", "It goes on with your next message");
    const files = (found.private || []).map((path) => ({ path, ...tick("checkbox", path) }));
    body.replaceChildren(...[
      el("p", {}, found.git ? "The chat goes along with the project: its commits, your unsaved changes and new files." : "The chat goes along with the project's files."),
      el("p", { class: "pc-muted" }, `On ${name} it gets a folder of its own, so nothing there is overwritten. The files on ${from} stay as they are.`),
      ...(found.running ? [el("h4", { class: "pc-section" }, "It's still working"), wait.node, stopNow.node] : []),
      ...(files.length ? [el("h4", { class: "pc-section" }, "Private files"),
        el("p", { class: "pc-muted" }, "Git leaves these out, often because they hold passwords or keys. They only go along if you tick them."), ...files.map((f) => f.node)] : []),
    ]);
    go.disabled = false;
    go.onclick = async () => {
      s.shut();
      const r = await tryCall("POST", "/api/codoh/move", { id, to, how: found.running && stopNow.input.checked ? "stop" : "wait", private: files.filter((f) => f.input.checked).map((f) => f.path) });
      if (r && r.ok) followMove(r.move);
    };
  }

  /* How far it is, over the message box; then the chat opens where it is now. */
  async function followMove(move) {
    for (let failed = 0; P.open && failed < 20;) {
      let job = null;
      try {
        const r = await call("GET", "/api/codoh/moving");
        job = (r.jobs || []).find((j) => j.id === move);
        failed = 0;
      } catch (error) {
        if (error instanceof Unpaired) return;
        failed += 1;
        await sleep(1500);
        continue;
      }
      if (!job) return drawPlace(null);
      if (job.state === "failed") { drawPlace(null); if (job.error) toast(`It didn't move: ${job.error}`); return; }
      if (job.state === "done") {
        drawPlace(null);
        P.pulse = "";
        if (P.chatId === job.chat) openChat(job.new);
        toast(`It's on ${job.to_name} now`);
        return;
      }
      drawPlace(job);
      await sleep(700);
    }
  }

  function drawPlace(job) {
    const bar = document.getElementById("pc-place");
    if (!bar || !P.chat) return;
    const show = job && job.chat === P.chatId ? job : null, moved = !show && P.chat.moved;
    bar.hidden = !(show || moved || P.lost);
    const box = document.querySelector(".pc-composer .pc-box");
    if (box) box.hidden = Boolean(moved);
    if (bar.hidden) return;
    const mb = (n) => `${Math.max(1, Math.round(n / 1e6))} MB`;
    const text = show ? { waiting: `Moves to ${show.to_name} when this reply is done`, sending: `Moving to ${show.to_name}: ${mb(show.sent)} of ${mb(show.size)}` }[show.state] || `Moving to ${show.to_name}…`
      : moved ? `This chat is on ${moved.name || moved} now.` : `${machineName(placeOf(P.chatId))} can't be reached. Codoh keeps trying.`;
    const button = (label, run) => el("button", { class: "pc-b small", type: "button", onclick: run }, label);
    bar.replaceChildren(...[icon("monitor"), el("span", {}, text),
      show && show.state === "waiting" ? button("Don't move", () => tryCall("POST", "/api/codoh/move_cancel", { move: show.id })) : null,
      moved ? button("Use it here", () => tryCall("POST", "/api/codoh/move_stay", { id: P.chatId })) : null].filter(Boolean));
  }

  /* Run buttons (story 311): run a project script, or stop one; its output is in Terminal. */
  async function runSheet() {
    let r;
    try { r = await call("GET", `/api/codoh/term/runs?${q({ id: P.chatId })}`); } catch (error) {
      toast(error.status === 403 ? "Running scripts needs “Allow terminal from phone” on: Settings → Phone App on your computer." : "Can't reach Codoh right now.");
      return;
    }
    if (!r || !r.ok) { toast((r && r.error) || "Couldn't look for scripts."); return; }
    const runs = [...(r.found || []), ...(r.own || [])];
    if (!runs.length) { toast("No scripts found in this project."); return; }
    const show = (termId) => { P.term.id = termId; showTab("terminal"); };
    choose("Run", runs.map((x) => ({
      label: x.name, line: x.running ? `Running · ${x.command}` : x.command, icon: x.running ? "stop" : "term", on: !!x.running,
      run: async () => {
        if (x.running) {
          choose(x.name, [{ label: "Show its output", icon: "term", run: () => show(x.term_id) },
            { label: `Stop ${x.name}`, icon: "stop", danger: true, run: async () => { await tryCall("POST", "/api/codoh/term", { id: P.chatId, op: "stop", term: x.term_id }); toast(`${x.name} stopped`); } }]);
          return;
        }
        const s = await tryCall("POST", "/api/codoh/term", { id: P.chatId, op: "script", key: x.key });
        if (s && s.ok) { toast(`Running ${x.name}`); show(s.term_id); }
      },
    })));
  }

  function showTab(k) {
    P.tab = k;
    document.querySelectorAll(".pc-tab").forEach((t) => t.classList.toggle("on", t.dataset.tab === k));
    document.querySelectorAll(".pc-chatview .pc-pane").forEach((p) => p.classList.toggle("on", p.id === `pc-pane-${k}`));
    clearInterval(P.term.timer);
    if (k === "changes") drawChanges();
    if (k === "files") drawFiles(P.filesRel || "");
    if (k === "history") drawHistory();
    if (k === "terminal") drawTerminal();
    if (k === "chat") toEnd(false);
  }

  /* One request at a time waits for what's new: a stuck one would keep its connection. */
  const waits = { chat: null, home: null };
  function waiting(what) {
    if (waits[what]) waits[what].abort();
    waits[what] = new AbortController();
    return waits[what];
  }

  async function chatLoop() {
    const gen = ++P.chatGen;
    waiting("chat");
    const id = P.chatId;
    let wait = 0;
    while (P.open && gen === P.chatGen && id === P.chatId) {
      try {
        const prevRev = P.rev;
        let data = await call("GET", `/api/codoh/chat?${q({ id, since: prevRev, wait: wait || "", seen: wait ? P.mark : "", lean: 1 })}`, undefined, { timeout: (wait + 8) * 1000, abort: waiting("chat") });
        if (gen !== P.chatGen || id !== P.chatId) return;
        if (!data.ok && data.offline) { P.lost = true; drawPlace(null); await sleep(3000); continue; }
        if (P.lost) { P.lost = false; drawPlace(null); }
        if (!data.ok) { document.getElementById("pc-thread").replaceChildren(empty(data.error || "That chat is gone.")); return; }
        // Rewind/deletion on another device: server count dropped below local count -> reload full snapshot.
        const added = (data.items || []).filter((item) => !P.items.has(item.id)).length;
        if (prevRev > 0 && typeof data.count === "number" && P.items.size + added > data.count) {
          data = await call("GET", `/api/codoh/chat?${q({ id, since: 0, lean: 1 })}`, undefined, { timeout: 10000, abort: waiting("chat") });
          if (gen !== P.chatGen || id !== P.chatId || !data || !data.ok) continue;
          P.items = new Map(); P.order = []; P.rev = 0; P.from = null;
        }
        apply(data);
        wait = WAIT;
        // the computer answers as soon as something changes: what streams in comes in turns
        await sleep(DEMO ? 1500 : P.running ? 150 : 0);
      } catch (error) {
        if (error instanceof Unpaired) return;
        if (gen !== P.chatGen) return;  // another one waits now
        await sleep(2500);
      }
    }
  }

  function apply(data, cached = false) {
    const first = !P.order.length;
    if (data.chat) { P.chat = { ...P.chat, ...data.chat, runs: data.chat.where || "local" }; P.chat.where = short(P.chat.folder); }
    if (P.chat.folder && P.branchFor !== P.chat.folder) { P.branchFor = P.chat.folder; branchOf(); }
    if (!cached) {
      P.running = Boolean(data.running); P.status = data.status || ""; P.began = Date.now() / 1000 - (data.seconds || 0);
      P.mark = data.mark || "";
      P.queue = data.queue_items || (data.queued || []).map((t) => ({ id: "", text: t }));
      P.paused = Boolean(data.paused);
      drawLater(data.later || []);
      drawCopy(data.copy || null);
    }
    let added = 0;
    if (!cached && !P.rev && !first) {  // the whole chat, after its kept end: what's older goes before that
      for (const item of data.items || []) P.items.set(item.id, item);
      P.order = (data.items || []).map((item) => item.id);
    }
    for (const item of data.items || []) {
      if (!P.items.has(item.id)) { P.order.push(item.id); if (!first && item.kind !== "user" && item.kind !== "thread") added++; }
      P.items.set(item.id, item);
    }
    if (!cached) P.rev = data.rev || P.rev;
    drawChatHead();
    drawThread();
    drawQueue();
    composerState();
    if (P.chat.moved || P.wasMoved) { P.wasMoved = Boolean(P.chat.moved); drawPlace(null); }
    if (!cached) seenSoon();
    if (P.focus === "needs" && !cached) {
      const card = [...P.items.values()].find((i) => i.kind === "approval" && i.state === "waiting");
      P.focus = card ? card.id : "";
    }
    if (P.focus && P.items.has(P.focus)) { const f = P.focus; P.focus = ""; setTimeout(() => scrollToItem(f), 80); return; }
    if (first || (P.atEnd && !document.activeElement.closest(".cb"))) toEnd(false);  // the box you're in stays in view (placeBoxes)
    else if (added) { P.fresh += added; jumpButtons(); }
  }

  function logo(by, running = false) {
    const key = window.Logos ? window.Logos.of(by || {}) : "claude";
    const node = el("span", { class: `pc-avatar logo-${key}${running ? " works" : ""}`, html: window.Logos ? window.Logos.svg(key) : "" });
    if (!running || !window.Logos) return node;
    if (!P.works) P.works = window.Logos.moving(".pc-avatar.works", () => wish("working_logo", "breathe"));
    return P.works.wear(node);
  }
  /* What the pages do as it's set in Codoh (codoh/config.py PAGE). */
  const wish = (name, usual) => (S.page || {})[name] || usual;
  const wishes = (name) => (S.page || {})[name] !== false;
  window.CodohFold.wished = () => wishes("fold_prompts");
  const GT = window.CodohGoTo;

  When.helper = { on: () => wishes("dates_with_ai"),
    ask: async (text, about) => { const got = await call("POST", "/api/codoh/when", { text, ...about }, { timeout: 24000 }); return (got && got.value) || ""; } };

  const blockNodes = new Map();
  function blocks() {
    const out = [];
    for (const id of P.order) {
      const item = P.items.get(id);
      if (!item || item.kind === "thread" || (item.kind === "user" && (item.state === "queued" || item.answer_to))) continue;  // a box is in the answer it's about
      const last = out[out.length - 1];
      const asked = item.kind === "side" && out.find((b) => b.kind === "user" && b.key === item.parent);
      if (asked) asked.items.push(item);
      else if (item.kind === "tool" && last && last.kind === "tools" && last.section === (item.section || "")) last.items.push(item);
      else if (item.kind === "tool") out.push({ kind: "tools", key: `g${id}`, section: item.section || "", items: [item] });
      else if (item.kind === "approval") out.push({ kind: item.kind, key: id, items: [item], extra: (item.notes || []).map((n) => (P.items.get(n) || {}).rev).join() });
      else out.push({ kind: item.kind, key: id, items: [item] });
    }
    return out;
  }

  /* A long chat opens at its end: only that's drawn, from the block P.from on ("": from the start;
     null: not known yet). What's above comes as you scroll up to it, or at once when something
     needs it. A part begins at a message of yours. */
  const PART = 16;
  function partBefore(all, end, much) {
    let sum = 0;
    for (let n = end - 1; n > 0; n--) {
      sum += all[n].kind === "tools" ? 0.5 : 1 + String(all[n].items[0].text || "").length / 1000;
      if (sum >= much && all[n].kind === "user") return n;
    }
    return 0;
  }

  function drawAbove(everything = false) {
    const thread = document.getElementById("pc-thread");
    if (!thread || !P.from) return;
    const all = blocks(), from = everything ? 0 : partBefore(all, all.findIndex((b) => b.key === P.from), PART * 2);
    P.from = from > 0 ? all[from].key : "";
    const first = thread.firstElementChild, y = first ? first.getBoundingClientRect().top : 0;
    const holds = thread.scrollTop > 0 && CSS.supports("overflow-anchor", "auto");  // an iPhone's browser doesn't hold the page itself
    drawThread();
    if (!holds && first && first.isConnected) thread.scrollTop += first.getBoundingClientRect().top - y;
  }

  function drawThread() {
    const thread = document.getElementById("pc-thread");
    if (!thread) return;
    if (boxesReady === true) ChatBoxes.hold();
    const nodes = [], all = blocks();
    let from = P.from === "" ? 0 : all.findIndex((b) => b.key === P.from);
    if (from < 0) from = partBefore(all, all.length, PART);
    P.from = from ? all[from].key : "";
    for (const b of all.slice(from)) {
      const sig = `${b.items.map((i) => `${i.id}:${i.rev}`).join(",")}|${b.extra || ""}|${P.wrap}`;
      let known = blockNodes.get(b.key);
      if (!known || known.sig !== sig) {
        const open = known && known.node.tagName === "DETAILS" && known.node.open;
        keptPictures = known ? [...known.node.querySelectorAll(".pc-md-pic")] : [];  // more words came: its pictures don't blink
        known = { sig, node: blockNode(b) };
        keptPictures = [];
        if (open) { known.node.open = true; if (known.node.fill) known.node.fill(); }
        blockNodes.set(b.key, known);
      }
      nodes.push(known.node);
    }
    const pending = P.sending.filter((s) => s.chatId === P.chatId);
    for (const s of pending) nodes.push(s.node);
    if (!nodes.length) nodes.push(el("div", { class: "pc-start" }, icon("code"), el("b", {}, "Nothing here yet"), el("small", {}, "Tell Codoh what to build, fix or explain.")));
    if (P.running) nodes.push(workingLine());
    // only what changed is put in or taken out: words being selected stay selected
    const wanted = new Set(nodes);
    for (const old of [...thread.childNodes]) if (!wanted.has(old)) old.remove();
    let at = thread.firstChild;
    for (const node of nodes) {
      if (node === at) at = at.nextSibling;
      else thread.insertBefore(node, at);
    }
    placeBoxes();
    drawLanes(nodes);
    jumpButtons();
  }

  /* Whose turn it is, as a lane beside it (the window has them too): what's between two of your
     messages gets its AI's logo name (data-lane: codoh.css has the colours), and where that AI's
     part starts and ends. */
  function drawLanes(nodes) {
    const turns = [[]];
    for (const node of nodes) {
      if (node.matches(".pc-msg.user, .pc-side, .pc-note, .pc-start, .pc-steps, .pc-stage")) { delete node.dataset.lane; turns.push([]); }
      else turns[turns.length - 1].push(node);
    }
    for (const turn of turns) {
      const said = turn.map((node) => ((node.querySelector(":scope > .pc-avatar") || {}).className || "").match(/logo-([\w-]+)/));
      const first = said.find(Boolean);
      let now = first ? first[1] : window.Logos ? window.Logos.of(P.chat || {}) : "";
      let before = null;
      turn.forEach((node, i) => {
        if (said[i]) now = said[i][1];
        const next = said[i + 1] ? said[i + 1][1] : now;
        node.dataset.lane = now;
        node.classList.toggle("lane-first", now !== before);
        node.classList.toggle("lane-last", i === turn.length - 1 || next !== now);
        before = now;
      });
    }
  }

  function workingLine() {
    const waiting = P.status === "Waiting for you";
    return el("div", { class: `pc-working${waiting ? " needs" : ""}` }, el("i", { class: "pc-orb" }),
      el("span", { class: "pc-shimmer" }, waiting ? "Waiting for your answer above" : `${P.status || "Working"}…`), el("small", {}, ticking(P.began)));
  }

  function blockNode(b) {
    const item = b.items[0];
    switch (b.kind) {
      case "tools": return toolGroup(b.items);
      case "user": return userNode(item, b.items.slice(1));
      case "assistant": return el("div", { class: "pc-msg ai", "data-id": item.id }, logo(item.by && item.by.agent ? item.by : P.chat),
        el("div", { class: "pc-ai" }, markdown(item.text || "")),
        item.react ? el("button", { class: "pc-my-react", type: "button", "aria-label": `You reacted with ${item.react}`, onclick: () => reactSheet(item) }, item.react) : null);
      case "side": return sideNode(item);
      case "approval": return el("div", { class: `pc-card ask ${item.state}`, "data-id": item.id }, askBody(P.chatId, item, false));
      case "note": return el("div", { class: `pc-note${item.queue_paused ? " paused" : ""}` }, item.text);
      case "error": return el("div", { class: "pc-card error" }, el("b", {}, "That didn't work"), el("p", {}, item.text),
        el("button", { class: "pc-b", type: "button", onclick: retry }, "Try again"));
      case "wait": return limitCard(item);
      case "cloud": return cloudCard(item);
      case "copy": return copyCard(item);
      case "done": return item.reacted ? el("div", { hidden: true }) : el("div", { class: "pc-done" }, icon("check"), el("span", { class: "pc-done-time" }, `${item.steps ? `All ${item.steps} steps done` : "Done"} in ${clock(item.seconds)}`));
      case "steps": return stepsCard(item.run || {});
      case "step": return stepNode(item);
      case "plan": return el("div", { class: "pc-card plan" }, el("b", {}, item.agreed ? "The plan they agreed on" : "The plan, and what's still open"), markdown(item.text || ""));
      default: return el("div");
    }
  }

  /* What was said: the parts of an answer it's about, each with the words on it below. */
  function saidNodes(text, id = "") {
    return RP.split(text).flatMap((part) => {
      const file = RP.source(part.quote);
      const quote = part.quote ? GT.clickable(el("div", { class: "pc-quote" },
        RP.shownPart(part.quote, { el, cls: "pc", open: openPart }, (words) => el("span", { class: "pc-quote-text" }, words))), () => {
        if (!wishes("quotes_lead_back")) quote.classList.toggle("open");
        else if (file) openPart(file);
        else if (!showQuoted(part.quote, id)) { quote.classList.toggle("open"); toast("These words aren't in the chat any more."); }
      }) : null;
      return [quote, part.text ? el("div", { class: "pc-said" }, part.text) : null];
    });
  }

  /* The answer these words are from, with them lit. False: it isn't in this chat any more. */
  function showQuoted(quote, from) {
    const at = P.order.indexOf(from), id = GT.itemWith((at < 0 ? P.order : P.order.slice(0, at)).map((i) => P.items.get(i)), quote);
    if (!id) return false;
    scrollToItem(id);
    const node = document.querySelector(`#pc-thread [data-id="${CSS.escape(id)}"]`) || answerBody(P.items.get(id).parent);
    const range = node && GT.rangeIn([node], quote);
    if (range) GT.light(range);
    GT.wayBack(document.getElementById("pc-pane-chat"), () => scrollToItem(from));
    return true;
  }

  function userNode(item, sides = []) {
    const node = el("div", { class: `pc-msg user${item.state ? ` ${item.state}` : ""}${sides.length ? " has-side" : ""}${item.react ? " reacted" : ""}`, "data-id": item.id },
      el("div", { class: "pc-bubble" }, ...window.CodohFold.wrap(item.id, item.text, saidNodes(item.text, item.id)),
        (item.attachments || []).length ? el("div", { class: "pc-msg-atts" }, item.attachments.map((a) => el("span", {}, icon("file"), a.name))) : null,
        item.react ? el("span", { class: "pc-agent-react", role: "img", "aria-label": `The agent reacted with ${item.react}` }, item.react) : null),
      ...sides.map((side) => sideNode(side, true)));
    const caption = CAPTIONS[item.state];
    if (caption) {
      const react = el("div", { class: `pc-react ${item.state}` }, el("span", { class: "pc-react-e" }, item.reaction || ""), caption);
      if (item.state === "not_sent") react.append(el("button", { type: "button", onclick: () => reroute(item, "steer") }, "Send now"));
      else if (MOVABLE.includes(item.state)) react.append(el("button", { type: "button", onclick: () => routeSheet(item.route, (r) => reroute(item, r), true) }, "Change"));
      node.append(react);
    }
    return node;
  }

  /* ---------- a long press on a message (ABDOH_EPIC_28.md, story 388) ----------
     Yours: what you can do with it. In an answer it selects words, as everywhere on a phone; the
     bar that comes then has the rest behind its ⋯ (a press on the answer's logo has it too). */
  const ON_IT = {
    mine: [["fork", "Fork from here", "branch", "A new chat with the conversation up to its reply", (item) => forkFrom(item)],
      ["prompt", "Save as a prompt", "bookmark", "It's in the / menu from then on", (item) => promptForm({ text: item.text })],
      ["copy", "Copy", "copy", "", (item) => copyText(item.text)]],
    answer: [["reply", "Reply", "quote", "Its beginning goes into your message", (item) => { if (P.reply) P.reply.add(beginning(item)); }],
      ["here", "Reply here", "bubble", "Ask about it in a small box below it; the work goes on", (item) => replyHere(item)],
      ["react", "React", "smile", "The agent hears of it with your next message", (item) => reactSheet(item)],
      ["fork", "Fork from here", "branch", "A new chat with the conversation up to here", (item) => forkFrom(item)],
      ["copy", "Copy", "copy", "", (item) => copyText(item.text)]],
  };
  const NOT_YET = ["queued", "pending", "deciding", "on_card"];  // the agent doesn't have it yet

  /* An answer's first words, which say which one is meant: the agent has the rest of it. */
  function beginning(item) {
    const node = document.querySelector(`#pc-thread [data-id="${item.id}"] .pc-ai`);
    const text = (node ? node.innerText : item.text).trim();
    return text.length > 200 ? `${text.slice(0, 200).replace(/\s+\S*$/, "")} …` : text;
  }

  /* Reply here (story 390): boxes below a part of an answer (boxes.js, the computer's too). */
  let boxesReady = null;
  function withBoxes(run) {
    if (boxesReady === true) { run(); return; }
    boxesReady = boxesReady || loadScript("boxes.js");
    boxesReady.then(() => {
      if (typeof ChatBoxes === "undefined") { boxesReady = null; toast("Couldn't open the box. Try again."); return; }
      if (boxesReady !== true) {
        boxesReady = true;
        ChatBoxes.ready({ el, icon, markdown, copy: copyText, undo: (said, run2) => backBar(said, true, () => {}, run2), quote: (text) => { if (P.reply) P.reply.add(text); },
          items: (parent) => [...P.items.values()].filter((i) => i.kind === "thread" && i.parent === parent),
          ask: (box, text, files) => {
            const opts = box.opts || {};
            return tryCall("POST", "/api/codoh/box", { id: P.chatId, box: box.id, text, parent: box.parent, quote: box.quote, spot: box.spot, effort: opts.effort || "", account: opts.account || "", model: opts.model || "", attachments: files && files.length ? files : undefined });
          },
          act: (box, op) => tryCall("POST", "/api/codoh/box", { id: P.chatId, box: box.id, op }),
          pickFiles: () => { const chatId = P.chatId; return new Promise((resolve) => pickFiles(async (got) => resolve(await sendUp(chatId, got)))); },
          uploadFiles: async (files) => {
            const chatId = P.chatId, got = [];
            for (const file of [...files].slice(0, RP.FILES)) {
              try { got.push(await readFile(file)); } catch (e) { toast(e.message || `Couldn't read ${file.name}.`); }
            }
            return sendUp(chatId, got);
          },
          actions: (all) => ({ list: Arrange.list("reply_box", all), hidden: Arrange.hidden("reply_box") }),
          pickModel: async (box, _anchor, onPick) => {
            const cur = box.opts || {};
            const groups = await loadModels(P.chatId);
            const s = modelSheet(groups, cur, (m) => onPick(m));
            if (cur.account || cur.model) {
              const reset = el("button", { class: "pc-choice", type: "button", onclick: () => { s.shut(); onPick(null); } },
                icon("sparkle"), el("span", {}, el("b", {}, `Chat's model (${modelName(P.chat)})`)));
              const list = s.box.querySelector(".pc-choices");
              if (list) list.prepend(reset);
            }
          },
          pickEffort: (box, _anchor, onPick) => {
            const cur = (box.opts && box.opts.effort) || "";
            choose("Side reply effort", EFFORTS.map((e) => ({ label: e[1], on: e[0] === cur, run: () => onPick(e[0]) })));
          } });
      }
      run();
    });
  }
  const answerBody = (id) => document.querySelector(`#pc-thread .pc-msg.ai[data-id="${id}"] .pc-ai`);

  /* The boxes of the answers that are on the page. */
  function placeBoxes() {
    if (P.sideSheet && P.sideSheet.draw) P.sideSheet.draw();
    const parents = new Set();
    for (const id of P.order) { const item = P.items.get(id); if (item && item.kind === "thread" && item.parent) parents.add(item.parent); }
    if (!parents.size && boxesReady !== true) return;
    withBoxes(() => {
      let inOne = false;
      for (const node of document.querySelectorAll("#pc-thread .pc-msg.ai[data-id]")) {
        const id = node.dataset.id;
        if (parents.has(id) || ChatBoxes.waiting(id)) inOne = ChatBoxes.place(id, node.querySelector(".pc-ai")) || inOne;
      }
      if (P.atEnd && !inOne) toEnd(false);
    });
  }

  /* /side (/btw): persistent side conversation in a slide-over sheet (shares context). */
  const phoneSideState = new Map();  // chatId -> { id, opts }
  const newPhoneSideId = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now().toString(16)}-${Math.random().toString(16).slice(2, 10)}`);

  function activePhoneSide() {
    for (let i = P.order.length - 1; i >= 0; i--) {
      const item = P.items.get(P.order[i]);
      if (item && item.kind === "thread" && !item.parent && !item.gone) return item;
    }
    return null;
  }

  function openSideSheet(initialText = "") {
    if (!P.chatId) return;
    const cid = P.chatId;
    let st = phoneSideState.get(cid);
    if (!st) { st = { id: newPhoneSideId(), opts: {}, files: [] }; phoneSideState.set(cid, st); }
    const talkEl = el("div", { class: "pc-side-talk" });
    const actionsEl = el("div", { class: "pc-side-actions", hidden: true });
    const modelBtn = el("button", { class: "pc-chip pc-side-pill", type: "button" });
    const effortBtn = el("button", { class: "pc-chip pc-side-pill", type: "button" });
    const clearBtn = el("button", { class: "pc-chip pc-side-pill", type: "button", hidden: true }, icon("trash"), "Clear");
    const input = el("textarea", { class: "pc-input pc-side-input", rows: 2, placeholder: "Ask on the side… (/side or /btw)", "aria-label": "Side chat message" });
    const sendSide = async (raw) => {
      const text = String(raw || "").trim(), files = st.files;
      if (!text && !files.length) return;
      const cur = activePhoneSide();
      if (cur) st.id = cur.id;
      input.value = ""; st.files = []; drawFiles();
      const opts = st.opts || {};
      const before = P.items.get(st.id), existing = before || { id: st.id, kind: "thread", parent: "", quote: "", spot: -1, talk: [] };
      const asked = { who: "user", text: text || "Please inspect the attached file(s).", ...(files.length ? { attachments: files } : {}) };
      const talk = [...(existing.talk || []), asked, { who: "agent", text: "", state: "thinking" }];
      const shown = { ...existing, talk, gone: false }, { items } = P;
      if (!before) P.order.push(st.id);
      items.set(st.id, shown);
      draw(true);
      const r = await tryCall("POST", "/api/codoh/box", {
        id: cid, box: st.id, text, parent: "", quote: "", spot: -1,
        effort: opts.effort || "", account: opts.account || "", model: opts.model || "", ...(files.length ? { attachments: files } : {}),
      });
      if (!r || !r.ok) {  // it's all there again, to send once more
        if (P.items === items && items.get(shown.id) === shown) {  // (not when it came after all)
          if (before) items.set(shown.id, before);
          else { items.delete(shown.id); P.order = P.order.filter((one) => one !== shown.id); }
        }
        if (!input.value) input.value = text;
        st.files = [...files, ...st.files].slice(0, RP.FILES);
        drawFiles();
      }
      draw(true);
    };
    const sendBtn = el("button", { class: "pc-b primary", type: "button", onclick: () => sendSide(input.value) }, "Send");
    const filesEl = el("div", { class: "pc-atts", hidden: true });
    const drawFiles = () => {
      filesEl.hidden = !st.files.length;
      filesEl.replaceChildren(...st.files.map((a, n) => el("span", { class: "pc-att" }, icon("file"), a.name,
        el("button", { type: "button", "aria-label": `Remove ${a.name}`, onclick: () => { st.files.splice(n, 1); drawFiles(); } }, icon("x")))));
    };
    const clip = el("button", { class: "pc-icon", type: "button", "aria-label": "Attach files or images", onclick: () => pickFiles(async (got) => {
      st.files = [...st.files, ...await sendUp(cid, got)].slice(0, RP.FILES);
      drawFiles();
    }) }, icon("clip"));
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); sendSide(input.value); }
    });
    const draw = (scrollEnd = false) => {
      if (!talkEl.isConnected) { if (P.sideSheet && P.sideSheet.draw === draw) P.sideSheet = null; return; }
      const thread = activePhoneSide();
      if (thread) st.id = thread.id;
      const entries = (thread && thread.talk) || [];
      clearBtn.hidden = !entries.length;
      modelBtn.textContent = (st.opts && st.opts.name) || (st.opts && st.opts.model) || "Chat model";
      const ef = EFFORTS.find((e) => e[0] === ((st.opts && st.opts.effort) || ""));
      effortBtn.textContent = ef && ef[0] ? ef[1] : "Effort";
      if (!entries.length) {
        talkEl.replaceChildren(el("p", { class: "pc-muted pc-side-empty" }, "Ask a quick side question without cluttering the main thread. Shares this chat's context and stays read-only."));
      } else {
        talkEl.replaceChildren(...entries.map((entry) => {
          if (entry.who === "user") return el("div", { class: "pc-side-msg user" }, el("div", { class: "pc-side-bubble" }, entry.text || "",
            (entry.attachments || []).length ? el("div", { class: "pc-msg-atts" }, entry.attachments.map((a) => el("span", {}, icon("file"), a.name))) : null));
          const state = entry.state || "done";
          const b = el("div", { class: `pc-side-bubble${state === "failed" ? " failed" : ""}` });
          if (entry.text) b.append(markdown(entry.text));
          else if (state === "thinking") b.append(el("span", { class: "pc-muted" }, "Thinking…"));
          return el("div", { class: "pc-side-msg agent" }, b);
        }));
      }
      const done = entries.filter((t) => t.who === "agent" && (t.state || "done") === "done" && t.text);
      actionsEl.hidden = !done.length || !thread;
      if (!actionsEl.hidden) {
        actionsEl.replaceChildren(
          el("button", { class: "pc-b primary", type: "button", onclick: async () => { await tryCall("POST", "/api/codoh/box", { id: cid, box: thread.id, op: "do" }); s.shut(); } }, "Do this"),
          el("button", { class: "pc-b", type: "button", onclick: async () => {
            const lines = entries.filter((t) => t.text && (t.state || "done") === "done").map((t) => `${t.who === "user" ? "Me" : "You"}: ${t.text}`);
            if (P.reply) P.reply.add(lines.join("\n"));
            await tryCall("POST", "/api/codoh/box", { id: cid, box: thread.id, op: "moved" });
            s.shut();
          } }, "Move to chat"));
      }
      if (scrollEnd) talkEl.scrollTop = talkEl.scrollHeight;
    };
    clearBtn.onclick = async () => {
      const cur = activePhoneSide();
      if (!cur) return;
      const id = cur.id;
      const r = await tryCall("POST", "/api/codoh/box", { id: cid, box: id, op: "delete" });
      if (r && r.ok) {
        cur.gone = true;  // at once: until the page hears of it, the next words went to this one
        st.id = newPhoneSideId();
        draw();
        backBar("Side chat cleared", true, () => {}, () => tryCall("POST", "/api/codoh/box", { id: cid, box: id, op: "undelete" }));
      }
    };
    modelBtn.onclick = async () => {
      const groups = await loadModels(cid);
      const ms = modelSheet(groups, st.opts || {}, (m) => {
        if (m) st.opts = { ...st.opts, account: m.account || "", model: m.model || "", name: m.name || "" };
        draw();
      });
      if (st.opts && (st.opts.account || st.opts.model)) {
        const reset = el("button", { class: "pc-choice", type: "button", onclick: () => { ms.shut(); delete st.opts.account; delete st.opts.model; delete st.opts.name; draw(); } },
          icon("sparkle"), el("span", {}, el("b", {}, `Chat's model (${modelName(P.chat)})`)));
        const list = ms.box.querySelector(".pc-choices");
        if (list) list.prepend(reset);
      }
    };
    effortBtn.onclick = () => {
      const cur = (st.opts && st.opts.effort) || "";
      choose("Side chat effort", EFFORTS.map((e) => ({ label: e[1], on: e[0] === cur, run: () => { st.opts.effort = e[0]; draw(); } })));
    };
    const body = el("div", { class: "pc-side-sheet" },
      el("div", { class: "pc-side-picks" }, modelBtn, effortBtn, clearBtn),
      talkEl,
      actionsEl,
      filesEl,
      el("div", { class: "pc-side-compose" }, clip, input, sendBtn));
    drawFiles();
    const s = sheet("Side chat", body);
    P.sideSheet = { draw, shut: () => s.shut() };
    draw(true);
    if (initialText && initialText.trim()) sendSide(initialText.trim());
    else setTimeout(() => input.focus(), 200);
  }

  function replyHere(item, quote = "", ends = null) {
    withBoxes(() => { const body = answerBody(item.id); if (body) ChatBoxes.start(item.id, body, quote, ends ? ChatBoxes.spotOf(body, ends) : -1); });
  }

  /* Your emoji on an answer (story 389); the phone's own keyboard has all the others. */
  function reactSheet(item) {
    const pick = async (emoji) => { s.shut(); await tryCall("POST", "/api/codoh/react", { id: P.chatId, item: item.id, emoji: emoji === item.react ? "" : emoji }); };
    const other = el("input", { class: "pc-input", placeholder: "Another emoji", "aria-label": "Another emoji", oninput: () => { const emoji = other.value.trim(); if (emoji) pick(emoji); } });
    const s = sheet(item.react ? "Your reaction: tap it again to take it back" : "React", el("div", { class: "pc-reacts" },
      [...new Set(["👍", "❤️", "😄", "🎉", "🤔", "👎", ...(item.react ? [item.react] : [])])].map((emoji) => el("button", { type: "button", class: emoji === item.react ? "on" : "", "aria-label": `React with ${emoji}`, onclick: () => pick(emoji) }, emoji)), other));
  }

  async function forkFrom(item) {
    const r = await tryCall("POST", "/api/codoh/fork", { id: P.chatId, item: item.id });
    if (!r || !r.ok) return;
    P.pulse = "";
    openChat(r.chat.id);
    toast("Forked: what you say here stays in this chat.");
  }

  function messageMenu(id) {
    const item = P.items.get(id);
    if (!item || (item.kind !== "assistant" && (item.kind !== "user" || NOT_YET.includes(item.state)))) return;
    const place = item.kind === "assistant" ? "answer" : "mine", known = ON_IT[place];
    choose(place === "mine" ? "Your message" : "This answer", [
      ...Arrange.list(place, known.map(([n]) => n)).map((name) => {
        const [, label, ic, line, run] = known.find(([n]) => n === name);
        return { label, icon: ic, line, run: () => run(item) };
      }),
      { label: "Customize these", icon: "dots", line: "Their order, and what you don't need hidden", run: customizeMessages },
    ]);
  }

  /* What only shows or doesn't (Arrange.parts and codoh.css: data-off), on this phone. */
  const PARTS = {
    said: ["An answer", [["picture", "Picture", "sparkle"]]],
    done: ["The end of a reply", [["time", "How long it took", "clock"]]],
    chats: ["A chat in the list", [["logo", "Logo", "sparkle"], ["line", "Its AI and model", "sparkle"], ["time", "Time", "clock"], ["draft", "Draft", "note"]]],
  };

  function customizeMessages() {
    const box = el("div", {});
    const s = sheet("", box, { tall: true, gone: () => Arrange.stop() });
    const list = (place, heading, items = ON_IT[place]) => ({ place, heading, hide: true, still: place in PARTS, items: items.map(([name, label, ic]) => ({ name, label, icon: icon(ic).innerHTML })) });
    Arrange.start({ title: "Messages and chats", into: box, done: () => { if (s.box.parentElement.shut) s.shut(); },
      lists: [list("mine", "A long press on your message"), list("answer", "A long press on an answer's logo"),
        ...Object.entries(PARTS).map(([place, [title, items]]) => list(place, title, items))] });
  }

  /* One for the whole chat, however long it is. */
  function pressMessages(thread) {
    const on = (e) => {
      const node = e.target.closest(".pc-msg[data-id]");
      return node && e.target.closest(node.classList.contains("ai") ? ".pc-avatar" : ".pc-bubble") ? node.dataset.id : "";
    };
    let timer = null, at = 0;
    const open = (id) => { if (Date.now() - at > 900) { at = Date.now(); messageMenu(id); } };  // Android says it twice: held, and its own menu
    thread.addEventListener("touchstart", (e) => { const id = on(e); clearTimeout(timer); if (id) timer = setTimeout(() => { if (navigator.vibrate) navigator.vibrate(12); open(id); }, 550); }, { passive: true });
    for (const kind of ["touchend", "touchmove", "touchcancel"]) thread.addEventListener(kind, () => clearTimeout(timer), { passive: true });
    thread.addEventListener("contextmenu", (e) => { const id = on(e); if (id) { e.preventDefault(); clearTimeout(timer); open(id); } });
  }

  function sideNode(item, attached = false) {
    const thinking = item.state === "thinking";
    return el("div", { class: `pc-side ${item.state}${attached ? " joined" : ""}` },
      el("div", { class: "pc-side-head" }, icon("bubble"), el("b", {}, "Side answer"), el("small", {}, item.tier === "helper" ? "read the project" : "didn't interrupt Codoh")),
      thinking && !item.text ? el("div", { class: "pc-shimmer" }, item.tier === "helper" ? "Reading the project…" : "Thinking…") : markdown(item.text || ""),
      thinking ? null : el("div", { class: "pc-side-actions" },
        item.sent ? el("small", {}, icon("check"), item.sent === "tell" ? "Told the agent" : "Asked the agent")
          : [item.state === "done" ? el("button", { class: "pc-b small", type: "button", onclick: () => sideTo(item, "tell") }, "Tell the agent too") : null,
            el("button", { class: "pc-b small", type: "button", onclick: () => sideTo(item, "ask") }, "Ask the agent")],
        el("span", { class: "pc-spacer" }),
        el("button", { class: "pc-btn", type: "button", "aria-label": "Copy", onclick: () => copyText(item.text) }, icon("copy"))));
  }

  async function sideTo(item, how) {
    const r = await tryCall("POST", "/api/codoh/side", { id: P.chatId, card: item.id, how });
    if (r && r.ok) toast(how === "tell" ? "Added to Codoh's task" : "Codoh gets the question next");
  }

  async function reroute(item, route) {
    await tryCall("POST", "/api/codoh/route", { id: P.chatId, item: item.id, route });
  }

  function routeSheet(current, run, moving = false) {
    const keys = moving ? ["steer", "side", "after", "noted", "stop"] : ["auto", "steer", "side", "after", "stop"];
    choose(moving ? "Move it to" : "While Codoh works, Send will", keys.map((k) => ({ label: ROUTES[k][0], line: ROUTES[k][1], on: k === current, danger: k === "stop", run: () => run(k) })));
  }

  function toolGroup(items) {
    const counts = new Map();
    for (const t of items) counts.set(t.kind_of || "other", (counts.get(t.kind_of || "other") || 0) + 1);
    const parts = [...counts].map(([k, n], i) => {
      const d = DID[k] || DID.other;
      const line = `${d[0]} ${n} ${n === 1 ? d[1] : d[2]}`;
      return i ? line.charAt(0).toLowerCase() + line.slice(1) : line;
    });
    const live = items.find((t) => t.status === "running" || t.status === "waiting");
    const failed = items.some((t) => t.ok === false);
    // its steps are made when it's opened: a long chat has thousands, nearly all left closed
    const list = el("div", { class: "pc-tool-list" });
    const fill = () => {
      if (!list.childNodes.length) list.append(...items.map((t) => el("button", { class: `pc-tool ${t.status || ""}${t.ok === false ? " failed" : ""}`, type: "button", onclick: () => toolSheet(t) },
        el("span", { class: "pc-tool-kind" }, (DID[t.kind_of] || DID.other)[0]), el("span", { class: "pc-tool-title" }, t.title || ""),
        t.diff ? el("small", { class: "pc-plusminus" }, plusMinus(t.diff)) : null, icon("chev"))));
    };
    const box = el("details", { class: `pc-tools${live ? " live" : ""}${failed ? " failed" : ""}` },
      el("summary", {}, live ? el("i", { class: "pc-spin" }) : icon(failed ? "x" : "check"),
        el("span", { class: "pc-tools-line" }, live ? `${DOING[live.kind_of] || "Working"} ${live.title}` : parts.join(" · ")),
        icon("down", "pc-caret")),
      list);
    box.addEventListener("toggle", () => { if (box.open) fill(); });
    box.fill = fill;
    return box;
  }

  function plusMinus(diff) {
    const [added, removed] = MN.diffCounts(diff);
    return `+${added} −${removed}`;
  }

  function toolSheet(t) {
    const output = t.output || t.output_size ? el("pre", { class: "pc-output" }, t.output || "…") : null;
    const whole = t.title_cut ? el("pre", { class: "pc-cmd" }, t.title) : null;
    if (whole || (output && !t.output)) {  // long ones don't come with the chat: they're asked for now
      tryCall("GET", `/api/codoh/output?${q({ id: P.chatId, item: t.id, title: whole ? 1 : "" })}`).then((r) => {
        if (output && !t.output) { t.output = (r && r.output) || ""; output.textContent = t.output; }
        if (whole && r && r.title) whole.textContent = r.title;
      });
    }
    const body = el("div", { class: "pc-tool-detail" },
      whole,
      t.detail ? el("p", { class: "pc-muted" }, t.detail) : null,
      t.diff ? diffBlock(t.diff) : null,
      output,
      !t.diff && !output ? el("p", { class: "pc-muted" }, t.status === "running" ? "Still working…" : "Nothing more to show.") : null);
    sheet(`${(DID[t.kind_of] || DID.other)[0]} ${t.title_cut ? "" : t.title || ""}`.trim(), body, { tall: true });
  }

  /* What changed in a file: a picture as it was and as it is, then its lines, or why there's
     nothing. `args`: of what (staged, commit, orig). */
  async function changeNodes(path, args, how) {
    const ask = (what, more = {}) => call("GET", `/api/codoh/${what}?${q({ folder: P.chat.folder, repo: P.repo || "", path, ...args, ...more })}`)
      .catch((e) => ({ error: e.shown ? e.message : "Your computer didn't answer." }));
    const [d, two] = await Promise.all([ask("diff"), MN.isPicture(path) ? ask("picture") : null]);
    const text = d && (d.text || d.diff) || "";
    const lines = /^@@/m.test(text) ? diffBlock(text, how && how(text)) : null;
    const pair = two && two.ok && (two.before || two.now) ? MN.beforeNow(two, { el, cls: "pc", size: sizeOf }) : null;
    if (lines || pair) return [pair, lines].filter(Boolean);
    return [empty(/^Binary files /m.test(text) ? "This file isn't text, so its changes can't be shown." : (d && d.error) || "No difference to show.")];
  }

  function diffBlock(text, { hunk = null } = {}) {
    const lines = el("div", { class: `pc-diff${P.wrap ? " wrap" : ""}` });
    let n = -1;
    for (const line of MN.diffLines(text)) {
      if (line.startsWith("@@")) {
        n++;
        lines.append(el("div", { class: "pc-dl hunk" }, el("span", {}, line.replace(/^@@ (.*?) @@.*/, "$1")), hunk ? hunk(n) : null));
        continue;
      }
      const kind = line.startsWith("+") ? "add" : line.startsWith("-") ? "del" : "";
      lines.append(el("div", { class: `pc-dl ${kind}` }, line || " "));
    }
    const wrap = el("button", { class: "pc-b small", type: "button", onclick: () => {
      P.wrap = !P.wrap; store.set("wrap", P.wrap);
      lines.classList.toggle("wrap", P.wrap);
      wrap.textContent = P.wrap ? "No wrap" : "Wrap";
    } }, P.wrap ? "No wrap" : "Wrap");
    return el("div", { class: "pc-diffbox" }, el("div", { class: "pc-diff-bar" }, el("small", {}, plusMinus(text)), wrap), lines);
  }

  function askBody(chatId, item, small) {
    const waiting = item.state === "waiting";
    const body = el("div", { class: "pc-ask" });
    if (item.tool === "AskUserQuestion") return questionBody(chatId, item, body);
    const verb = { command: "run", edit: "change", write: "create", web: "look up", read: "read" }[item.kind_of] || "use";
    body.append(el("div", { class: "pc-ask-head" }, icon(item.kind_of === "command" ? "term" : "file"),
      el("b", {}, `${agentName((item.by || {}).agent || (P.chat || {}).agent)} wants to ${verb}`),
      waiting ? el("span", { class: "pc-tag warn" }, "Needs you") : el("span", { class: `pc-tag ${item.state === "denied" ? "bad" : ""}` },
        { allowed: "Allowed", always: "Allowed for this chat", denied: "Denied", expired: "Not answered" }[item.state] || item.state)));
    if (item.kind_of === "command") body.append(el("pre", { class: "pc-cmd" }, `› ${item.title}`));
    else body.append(el("div", { class: "pc-ask-file" }, icon("file"), item.title || item.path || ""));
    if (item.description && item.description !== item.title) body.append(el("p", { class: "pc-muted" }, item.description));
    if (item.diff && !small) body.append(diffBlock(item.diff));
    const notesList = (item.notes || []).map((n) => P.items.get(n)).filter(Boolean);
    if (notesList.length && waiting) body.append(el("div", { class: "pc-ask-notes" }, notesList.map((n) => el("div", {}, icon("bubble"), n.text))));
    if (waiting) {
      const plus = (item.notes || []).length && !small ? " + note" : "";
      const answer = async (decision, button) => {
        body.querySelectorAll("button").forEach((b) => { b.disabled = true; });
        button.classList.add("busy");
        const r = await tryCall("POST", "/api/codoh/answer", { id: chatId, item: item.id, decision });
        if (!r || !r.ok) body.querySelectorAll("button").forEach((b) => { b.disabled = false; });
        else { P.pulse = ""; if (small) toast(decision === "deny" ? "Denied" : "Allowed"); }
      };
      body.append(el("div", { class: "pc-ask-actions" },
        el("button", { class: "pc-b primary big", type: "button", onclick: (e) => answer("allow", e.currentTarget) }, `Allow${plus}`),
        item.suggestions ? el("button", { class: "pc-b big", type: "button", onclick: (e) => answer("always", e.currentTarget) }, "Always") : null,
        el("button", { class: "pc-b danger big", type: "button", onclick: (e) => answer("deny", e.currentTarget) }, `Deny${plus}`)));
    }
    return body;
  }

  function questionBody(chatId, item, body) {
    const waiting = item.state === "waiting";
    const picked = {};
    body.classList.add("pc-question");
    for (const qn of item.questions || []) {
      const own = el("input", { class: "pc-input", placeholder: "Or your own answer", "aria-label": `Your own answer to: ${qn.question}` });
      const box = el("div", { class: "pc-q" }, qn.header ? el("small", {}, qn.header) : null, el("b", {}, qn.question));
      for (const o of qn.options || []) {
        const said = (item.answers || {})[qn.question] || "";
        const chosen = said === o.label || (qn.multi && `, ${said}, `.includes(`, ${o.label}, `));
        const b = el("button", { class: `pc-q-opt${chosen ? " on" : ""}`, type: "button", "data-label": o.label, disabled: !waiting, onclick: () => {
          if (!qn.multi) box.querySelectorAll(".pc-q-opt").forEach((x) => x.classList.toggle("on", x === b));
          else b.classList.toggle("on");
          own.value = "";
          const on = [...box.querySelectorAll(".pc-q-opt.on")].map((x) => x.dataset.label);
          if (on.length) picked[qn.question] = on.join(", ");
          else delete picked[qn.question];
        } }, el("b", {}, o.label.replace(/\s*\((?:recommended|empfohlen)\)\s*$/i, ""),
          /\((?:recommended|empfohlen)\)\s*$/i.test(o.label) ? el("span", { class: "pc-best" }, "Recommended") : null), o.about ? el("small", {}, o.about) : null);
        box.append(b);
      }
      if (waiting) {
        own.addEventListener("input", () => { if (own.value.trim()) picked[qn.question] = own.value; else delete picked[qn.question]; box.querySelectorAll(".pc-q-opt").forEach((x) => x.classList.remove("on")); });
        box.append(own);
      }
      body.append(box);
    }
    if (waiting && /^https?:\/\//i.test(item.page || "")) body.append(el("a", { class: "pc-route", href: item.page, target: "_blank", rel: "noopener" }, "Open the page"));
    if (waiting) {
      body.append(el("div", { class: "pc-ask-actions" },
        el("button", { class: "pc-b primary big", type: "button", onclick: async () => {
          if (!Object.keys(picked).length) return toast("Pick an answer first.");
          const r = await tryCall("POST", "/api/codoh/answer", { id: chatId, item: item.id, decision: "allow", answers: picked });
          if (r && r.ok) P.pulse = "";
        } }, "Send answers"),
        el("button", { class: "pc-b big", type: "button", onclick: () => tryCall("POST", "/api/codoh/answer", { id: chatId, item: item.id, decision: "deny" }) }, "Skip")));
    }
    return body;
  }

  const MARK = { done: "✓", running: "●", failed: "✕", skipped: "–", stopped: "■", moved: "→" };
  function stepsCard(run) {
    const steps = run.steps || [];
    const stages = new Map();
    steps.forEach((s, n) => { const k = s.stage === undefined ? n : s.stage; if (!stages.has(k)) stages.set(k, []); stages.get(k).push([s, n]); });
    return el("div", { class: "pc-card pc-steps" },
      el("div", { class: "pc-steps-head" }, icon("history"), el("b", {}, `${plural(steps.length, "step")}`), el("span", { class: `pc-tag ${run.state === "failed" ? "bad" : ""}` }, run.state || "")),
      el("ol", { class: "pc-stepper" }, [...stages.values()].map((group) => group.length === 1
        ? stepLi(group[0][0], group[0][1])
        : el("li", { class: "pc-stage" }, el("small", {}, `${group.length} at the same time · swipe`),
          el("div", { class: "pc-stage-tabs" }, group.map(([s, n]) => el("div", { class: "pc-stage-tab" }, stepLi(s, n))))))));
  }

  function stepLi(s, n) {
    const who = s.name || (s.model && (s.model.name || s.model.model)) || `Step ${n + 1}`;
    return el("div", { class: `pc-stepli ${s.state || ""}` }, el("i", {}, MARK[s.state] || String(n + 1)),
      el("span", {}, el("b", {}, who), el("small", {}, s.task || "")));
  }

  function stepNode(item) {
    return el("div", { class: `pc-step ${item.state || ""}` }, el("i", {}, MARK[item.state] || item.n),
      el("span", {}, el("b", {}, `Step ${item.n} of ${item.of} · ${item.name || ""}`), el("small", {}, item.summary || item.error || item.task || "")));
  }

  /* A picture in an answer (or in the document `from`): small, in a frame as high before it's
     there as after, so nothing jumps; a tap opens it. It's asked for once it's nearly on the
     screen. One on the web is only a link: loading it would tell its server what's read here. */
  let keptPictures = [];  // of an answer drawn again: the same nodes, or they'd blink
  const inView = new IntersectionObserver((seen) => seen.forEach((e) => {
    if (e.isIntersecting) { inView.unobserve(e.target); e.target._load(); }
  }), { rootMargin: "600px", scrollMargin: "600px" });
  function smallPicture(to, alt, from) {
    if (/^https?:\/\//i.test(to)) return el("a", { href: to, target: "_blank", rel: "noopener" }, alt || to);
    let path = to;
    try { path = decodeURIComponent(to); } catch (e) { /* a % in its name */ }
    path = from ? (MN.resolveLink(from, to) || { path }).path : path.replace(/^file:\/\/\//i, "").replace(/\\/g, "/").replace(/^\.\//, "");
    const kept = keptPictures.findIndex((x) => x._path === path);
    if (kept >= 0) return keptPictures.splice(kept, 1)[0];
    const name = alt || short(path);
    if (MN.isVideo(path)) return el("button", { class: "pc-vid-link", type: "button", onclick: () => openFile(path) }, icon("play"), name);
    const pic = el("button", { class: "pc-md-pic", type: "button", "aria-label": `Open ${name}`, onclick: () => openFile(path) });
    const gone = (why) => { pic.classList.add("gone"); pic.disabled = true; pic.replaceChildren(`[${name}: ${why}]`); };
    pic._path = path;
    pic._load = async () => {
      try {
        const url = await pictureOf(path, 1000);
        pic.append(el("img", { src: url, alt: name, onload: () => URL.revokeObjectURL(url), onerror: () => gone("it can't be shown") }));
      } catch (e) { gone(e.shown ? e.message : "your computer didn't answer"); }
    };
    inView.observe(pic);
    return pic;
  }

  function markdown(text, from = "") {
    const box = el("div", { class: "pc-md" });
    if (!MD) { box.textContent = text; return box; }
    box.append(MD.render(MD.parse(text), { tableClass: "pc-table", heading: (l) => `h${Math.min(l + 2, 6)}`, code: codeBlock, inline: (t) => MD.inline(t, { image: (to, alt) => smallPicture(to, alt, from) }) }));
    for (const code of box.querySelectorAll("code")) {
      if (code.closest("pre")) continue;
      const m = /^([\w./\\-]+\.\w{1,8})(?::(\d+))?$/.exec(code.textContent.trim());
      if (m) { code.classList.add("pc-file-link"); code.addEventListener("click", () => openFile(m[1].replace(/\\/g, "/"), Number(m[2] || 1))); }
    }
    return box;
  }

  function codeBlock(text, lang) {
    return el("div", { class: "pc-code" }, el("div", { class: "pc-code-bar" }, el("small", {}, lang || "code"),
      el("button", { type: "button", onclick: () => copyText(text) }, icon("copy"), "Copy")),
    el("pre", {}, el("code", {}, MD.highlight(text, lang))));
  }

  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); toast("Copied"); } catch (e) { toast("Couldn't copy."); }
  }

  /* The message that didn't work: not one that still waits in the queue, or was only noted. */
  const NOT_ASKED = ["queued", "not_sent", "noted", "deciding", "answering", "answered"];
  function retry() {
    const last = [...P.order].reverse().map((i) => P.items.get(i)).find((i) => i && i.kind === "user" && !i.answer_to && !NOT_ASKED.includes(i.state));
    if (last) send(last.text, "", false, last.attachments || []);
  }

  function toEnd(smooth) {
    const thread = document.getElementById("pc-thread");
    if (!thread) return;
    requestAnimationFrame(() => thread.scrollTo({ top: thread.scrollHeight, behavior: smooth ? "smooth" : "auto" }));
    P.fresh = 0; P.atEnd = true;
    jumpButtons();
  }

  function scrollToItem(id) {
    const box = P.items.get(id);
    if (box && box.kind === "thread") {  // in the answer it's about
      if (!answerBody(box.parent)) drawAbove(true);
      withBoxes(() => { const node = ChatBoxes.open(id); if (node) node.scrollIntoView({ block: "center" }); });
      return;
    }
    const find = () => document.querySelector(`#pc-thread [data-id="${CSS.escape(id)}"]`);
    if (!find()) drawAbove(true);
    const node = find();
    if (!node) return;
    window.CodohFold.reveal(node);
    node.scrollIntoView({ block: "center", behavior: "smooth" });
    node.classList.add("pc-flash");
    setTimeout(() => node.classList.remove("pc-flash"), 1600);
  }

  function scrollToNeeds() {
    const card = document.querySelector("#pc-thread .pc-card.ask.waiting");
    if (card) scrollToItem(card.dataset.id);
  }

  function jumpButtons() {
    const latest = document.getElementById("pc-latest");
    const needs = document.getElementById("pc-needs");
    const thread = document.getElementById("pc-thread");
    if (!latest || !thread) return;
    latest.hidden = P.atEnd;
    const foot = thread.parentNode.querySelector(".pc-composer");
    if (foot) latest.style.bottom = `${foot.offsetHeight + 12}px`;
    document.getElementById("pc-latest-n").textContent = P.sentAway ? "Sent · go to the end" : P.fresh ? ` ${P.fresh} new` : "";
    const card = thread.querySelector(".pc-card.ask.waiting");
    let off = false;
    if (card) { const r = card.getBoundingClientRect(), t = thread.getBoundingClientRect(); off = r.bottom < t.top + 10 || r.top > t.bottom - 10; }
    needs.hidden = !off;
    needs.classList.toggle("below", off && card.getBoundingClientRect().top > thread.getBoundingClientRect().bottom - 10);
  }

  /* ---------- composer ---------- */

  function composer() {
    const box = el("textarea", { id: "pc-input", rows: 1, placeholder: "Tell Codoh… (@ files, / commands)", "aria-label": "Message Codoh", enterkeyhint: "send" });
    const grow = () => { RP.fitBox(box, 160); };
    box.addEventListener("input", () => { grow(); mentionList(box); composerState(); draftSoon(); });
    box.addEventListener("focus", () => loadPaths());
    box.addEventListener("keydown", (e) => {
      if (P.reply.key(e)) return;
      if (e.key === "Enter" && !e.shiftKey && window.matchMedia("(pointer: fine)").matches) { e.preventDefault(); sendTyped(); }
    });
    const above = el("div", { class: "pc-parts-side" }), below = el("div", { class: "pc-parts-side" });
    P.reply = RP.attach(box, { el, icon, before: above, after: below, cls: "pc", quiet: true, open: openPart, changed: () => {
      grow();
      composerState();
      draftSoon();
      const list = document.getElementById("pc-mentions");
      if (list) list.hidden = true;
    } });
    const footer = el("footer", { class: "pc-composer" },
      el("div", { class: "pc-reply-sel", id: "pc-reply-sel", hidden: true, onpointerdown: (e) => e.preventDefault() },
        el("button", { type: "button", onclick: replyToSelected }, icon("quote"), "Reply"),
        el("button", { type: "button", "data-here": "", onclick: () => { const item = P.items.get(selectedIn), text = selectedText, ends = selectedEnds; dropSelected(); if (item) replyHere(item, text, ends); } }, icon("bubble"), "Reply here"),
        el("button", { type: "button", "data-more": "", "aria-label": "More with this answer", onclick: () => { const id = selectedIn; dropSelected(); messageMenu(id); } }, icon("dots"))),
      el("div", { class: "pc-place", id: "pc-place", role: "status", hidden: true }),
      el("div", { class: "pc-queue", id: "pc-later", hidden: true }),
      el("div", { class: "pc-queue", id: "pc-copy", hidden: true }),
      el("div", { class: "pc-queue", id: "pc-queue", hidden: true }),
      el("div", { class: "pc-editing", id: "pc-editing", hidden: true }, icon("file"), el("span", {}, "Editing a queued message"),
        el("span", { class: "pc-spacer" }), el("button", { class: "pc-b small", type: "button", onclick: () => cancelEdit() }, "Cancel")),
      el("div", { class: "pc-mentions", id: "pc-mentions", hidden: true }),
      el("div", { class: "pc-routes", id: "pc-routes", hidden: true }),
      el("div", { class: "pc-atts", id: "pc-atts", hidden: true }),
      el("div", { class: "pc-box" }, el("div", { class: "pc-parts" }, above, box, below),
        el("div", { class: "pc-row" },
          el("button", { class: "pc-btn", "data-part": "attach", type: "button", "aria-label": "Attach a photo or file", onclick: () => pickFiles(attachAll) }, icon("clip")),
          P.mic = dictateButton(box, P.reply),
          el("button", { class: "pc-btn", "data-part": "improve", id: "pc-improve", type: "button", onclick: () => improves.press() }, icon("wand")),
          el("button", { class: "pc-btn", "data-part": "call", type: "button", "aria-label": "Talk with Codoh", onclick: startCall }, icon("call")),
          el("button", { class: "pc-btn", "data-part": "mention", type: "button", "aria-label": "Mention a file", onclick: () => {
            box.focus(); box.setRangeText("@", box.selectionStart, box.selectionEnd, "end"); box.dispatchEvent(new Event("input"));
          } }, icon("at")),
          el("button", { class: "pc-chip small", id: "pc-model-chip", "data-part": "model", type: "button", onclick: chatMenu }, icon("sparkle"), el("span", { id: "pc-model-name" }, "")),
          el("button", { class: "pc-chip small", id: "pc-where-chip", "data-part": "where", type: "button", onclick: whereSheet }, icon("monitor"), el("span", { id: "pc-where-name" }, "Local")),
          el("button", { class: "pc-chip small", id: "pc-mode-chip", "data-part": "mode", type: "button", onclick: modeSheet }, icon("check"), el("span", { id: "pc-mode-name" }, "Ask")),
          el("button", { class: "pc-chip small", id: "pc-effort-chip", "data-part": "effort", type: "button", onclick: effortSheet }, icon("clock"), el("span", { id: "pc-effort-name" }, "Effort")),
          el("button", { class: "pc-btn", id: "pc-row-more", type: "button", hidden: true, "aria-label": "More", onclick: rowMenu }, icon("dots")),
          el("span", { class: "pc-spacer" }),
          el("button", { class: "pc-send", id: "pc-send", type: "button", "aria-label": "Send", onclick: () => {
            if (document.getElementById("pc-send").matches(".stop, .stop-there")) stop(); else sendTyped();
          } }, icon("send")))));
    P.mic.dataset.part = "mic";
    holdFor(footer.querySelector("#pc-send"), laterSheet);
    arrangeRow(footer);
    return footer;
  }

  /* ---------- the message row in your order, on this phone (ABDOH_EPIC_26.md, story 342A) ---------- */

  const ROW = [["attach", "Photo or file", "clip"], ["mic", "Dictate", "mic"], ["improve", "Improve the prompt", "wand"], ["call", "Talk with Codoh", "call"], ["mention", "Mention a file", "at"], ["model", "Model", "sparkle"], ["where", "Where it runs", "cloud"], ["mode", "Mode", "check"], ["effort", "Effort", "clock"]];
  const rowNames = () => Arrange.arranged(Arrange.value("row").order, ROW.map(([n]) => n));
  {
    let places = store.get("layout", {}) || {};
    Arrange.setup({ view: { places }, save: async (place, value) => {
      places = { ...places, [place]: value || undefined };
      store.set("layout", places);
    } });
    Arrange.parts(Object.keys(PARTS));
  }

  function arrangeRow(footer = document.querySelector(".pc-composer")) {
    if (!footer) return;
    const away = Arrange.hidden("row"), more = footer.querySelector("#pc-row-more");
    for (const name of rowNames()) {
      const node = footer.querySelector(`[data-part="${name}"]`);
      more.before(node);
      node.toggleAttribute("data-away", away.has(name));
    }
    more.hidden = !away.size;
  }

  /* The row's ⋯: what you hid from it. */
  function rowMenu() {
    const away = Arrange.hidden("row");
    choose("More", [
      ...rowNames().filter((n) => away.has(n)).map((n) => {
        const [, label, ic] = ROW.find((x) => x[0] === n);
        return { label: n === "model" ? `Model: ${modelName(P.chat || {})}` : label, icon: ic, run: () => document.querySelector(`.pc-composer [data-part="${n}"]`).click() };
      }),
      { label: "Customize this row", icon: "dots", line: "Move its buttons, or hide them in here", run: customizeRow },
    ]);
  }

  function customizeRow() {
    const box = el("div", {});
    const s = sheet("", box, { tall: true, gone: () => Arrange.stop() });
    Arrange.start({ title: "The message row", lead: "What you hide goes into its ⋯.", into: box, changed: () => arrangeRow(), done: () => { if (s.box.parentElement.shut) s.shut(); },
      lists: [{ place: "row", hide: true, items: ROW.map(([name, label, ic]) => ({ name, label, icon: icon(ic).innerHTML })) }] });
  }

  const improves = RP.improver({ reply: () => P.reply, say: (words) => toast(words), changed: () => drawImprove(),
    ask: (text, quote) => call("POST", "/api/codoh/improve", { id: P.chatId, text, quote }, { timeout: 130000 }) });

  function drawImprove() {
    const btn = document.getElementById("pc-improve");
    if (!btn) return;
    const now = improves.state();
    if (btn.dataset.now === now) return;
    btn.dataset.now = now;
    btn.setAttribute("aria-label", RP.IMPROVES[now]);
    btn.classList.toggle("working", now === "busy");
    btn.replaceChildren(icon(now === "better" ? "undo" : "wand"));
  }

  const typedWords = () => (P.reply ? P.reply.words().join("\n").trim() : "");

  /* Words selected in an answer: the Reply button over the message box puts them in it, below
     what's there, with the cursor under them (as on the computer). The phone's own menu
     (Copy, ...) sits at the words, and a tap can let the selection go before it's a click: so
     the button stays a moment, with the words. */
  let selectedText = "", selectedIn = "", selectedEnds = null, selectedTimer = null;
  document.addEventListener("selectionchange", () => {
    clearTimeout(selectedTimer);
    selectedTimer = setTimeout(() => {
      const chosen = window.getSelection();
      const text = chosen && !chosen.isCollapsed && chosen.rangeCount ? chosen.toString().trim() : "";
      const range = text ? chosen.getRangeAt(0) : null;
      const node = range && range.commonAncestorContainer;
      const host = node && (node.nodeType === 1 ? node : node.parentElement);
      const mine = host && host.closest("#pc-thread .pc-ai, #pc-thread .pc-side, #pc-thread .pc-card.plan");
      const file = host && host.closest(".pc-viewer");
      selectedText = mine ? text : file && file._file ? filePart(file, range, text) : "";
      const said = mine && mine.closest(".pc-msg.ai[data-id]"), inBox = mine && host.closest(".cb");
      if (mine) { selectedIn = said ? said.dataset.id : ""; selectedEnds = { endContainer: range.endContainer, endOffset: range.endOffset }; }
      const [answer, inFile] = [document.getElementById("pc-reply-sel"), document.querySelector(".pc-view:last-child .pc-file-sel")];
      if (answer) { answer.hidden = !mine; answer.querySelector("[data-more]").hidden = !said; answer.querySelector("[data-here]").hidden = !said || Boolean(inBox) || Arrange.hidden("answer").has("here"); }
      if (inFile) inFile.hidden = !selectedText || !file;
    }, 350);
  });

  /* What's selected in an open file, with its name and lines. */
  function filePart(viewer, range, text) {
    const { path, doc } = viewer._file, rows = [...viewer.querySelectorAll(".pc-ln")];
    if (!rows.length) return RP.filePart({ path, ...RP.linesIn(doc, text), text });
    const picked = RP.pickedLines(range, rows.map((row) => ({ no: Number(row.firstChild.textContent), code: row.lastChild })));
    return picked ? RP.filePart({ path, ...picked }) : "";
  }

  const openPart = (part) => openFile(part.path, part.from || 1, part);

  function dropSelected() {
    document.querySelectorAll(".pc-reply-sel").forEach((button) => { button.hidden = true; });
    selectedText = "";
    window.getSelection().removeAllRanges();
  }

  function replyToSelected() {
    const text = selectedText;
    dropSelected();
    if (!text || !P.reply) return;
    const mic = document.querySelector(".pc-box .pc-btn.rec");
    if (mic) mic.click();  // what was said so far is for the part above
    P.reply.add(text);
    if (RP.source(text)) {  // the file stays open: select more, or go back and write
      document.activeElement.blur();
      toast(`Added to your message: ${RP.placeOf(RP.source(text))}`);
    }
  }

  function composerState() {
    const box = document.getElementById("pc-input");
    const button = document.getElementById("pc-send");
    if (!box || !button) return;
    drawImprove();
    const typed = Boolean(typedWords() || P.attachments.length || document.querySelector(".pc-box .pc-btn.rec"));
    const stopping = P.running && !typed && !P.editing;
    const there = stopping ? stuckInCloud() : null;  // no red Stop that doesn't stop (story 316)
    button.classList.toggle("stop", stopping && !there);
    button.classList.toggle("stop-there", Boolean(there));
    button.replaceChildren(icon(there ? "external" : stopping ? "stop" : P.editing ? "check" : "send"));
    button.setAttribute("aria-label", there ? `Stop on ${there.site || "its page"}` : stopping ? "Stop" : P.editing ? "Save" : P.running ? ROUTES[P.route][0] : "Send");
    box.placeholder = P.reply && P.reply.current().quote ? "Write about this part…"
      : P.editing ? "The queued message…"
      : P.running ? "Codoh is working… add, ask, or queue" : "Tell Codoh… (@ files, / commands)";
    const name = document.getElementById("pc-model-name");
    if (name) name.textContent = modelName(P.chat);
    const whereChip = document.getElementById("pc-where-chip");
    const whereName = document.getElementById("pc-where-name");
    if (whereChip && whereName) {
      const runs = (P.chat && P.chat.runs) || "local";
      const [wIc, wTxt] = P.copy ? ["copy", "Copy"] : runs === "cloud" ? ["cloud", "Cloud"] : runs === "auto" ? ["sparkle", "Auto"] : ["monitor", "Local"];
      whereName.textContent = wTxt;
      whereChip.firstChild.replaceWith(icon(wIc));
      whereChip.classList.toggle("mode-auto_edit", Boolean(P.copy || runs !== "local"));
    }
    const modeName = document.getElementById("pc-mode-name");
    if (modeName && P.chat) {
      const m = MODES.find((x) => x[0] === P.chat.mode) || MODES[0];
      modeName.textContent = m[1];
    }
    const effortName = document.getElementById("pc-effort-name");
    if (effortName && P.chat) {
      const e = EFFORTS.find((x) => x[0] === (P.chat.effort || "")) || EFFORTS[0];
      effortName.textContent = e[0] ? e[1] : "Effort";
    }
    const routes = document.getElementById("pc-routes");
    if (!P.running) P.route = "auto";
    routes.hidden = !P.running || Boolean(P.editing);
    document.getElementById("pc-editing").hidden = !P.editing;
    if (P.running) {
      routes.replaceChildren(...["auto", "steer", "side", "after", "stop"].map((k) => el("button", {
        class: `pc-route${P.route === k ? " on" : ""}${k === "stop" ? " danger" : ""}`, type: "button",
        onclick: () => { P.route = k; composerState(); },
      }, k === "auto" ? icon("sparkle") : null, ROUTES[k][0])));
    }
    const atts = document.getElementById("pc-atts");
    atts.hidden = !P.attachments.length;
    atts.replaceChildren(...P.attachments.map((a, n) => el("span", { class: "pc-att" }, icon("file"), a.name,
      el("button", { type: "button", "aria-label": `Remove ${a.name}`, onclick: () => { P.attachments.splice(n, 1); composerState(); draftSoon(); } }, icon("x")))));
  }

  async function attachAll(files) {
    const chatId = P.chatId;
    for (const f of files) {
      if (P.chatId === chatId && P.attachments.length >= RP.FILES) { toast(`At most ${RP.FILES} files on one message.`); break; }
      P.adding++;
      const r = await tryCall("POST", "/api/codoh/attach", { id: chatId, ...f }).finally(() => { P.adding--; });
      if (!r || !r.ok) continue;
      const sent = r.attachment || { name: f.name };
      if (P.chatId !== chatId) { drafts.add(chatId, "", [sent]); continue; }  // left meanwhile: its draft
      P.attachments.push(sent);
      composerState();
      draftSoon();
    }
  }

  function pendingNode(text, attachments) {
    return el("div", { class: "pc-msg user deciding sending" },
      el("div", { class: "pc-bubble" }, ...saidNodes(text),
        (attachments || []).length ? el("div", { class: "pc-msg-atts" }, attachments.map((a) => el("span", {}, icon("file"), a.name))) : null),
      el("div", { class: "pc-react deciding" }, el("span", { class: "pc-react-e" }, "…"), "Deciding…"));
  }

  /* What's in the message box, sent; while you dictate, once those words are in too. */
  async function sendTyped() {
    const chatId = P.chatId, coming = P.mic && P.mic.said();
    if (coming) {
      const button = document.getElementById("pc-send");
      button.replaceChildren(el("span", { class: "pc-spin" }));
      await coming;
      composerState();
      if (P.chatId !== chatId) return;  // left meanwhile: it waits there
    }
    if (P.editing) { saveEdit(); return; }  // a queued message, back to its place
    if (!P.reply || (!typedWords() && !P.attachments.length)) return;
    const text = P.reply.message().trim();
    const cmd = /^\/(\w+)(?:\s+([\s\S]*))?$/.exec(text);
    const own = cmd && PHONE_COMMANDS.find((c) => c.name === cmd[1].toLowerCase());
    const cmdArg = (cmd && cmd[2] ? cmd[2].trim() : "");
    if (own && !own.sendAsTyped && !P.attachments.length && (!cmdArg || own.takeArg)) {
      P.reply.clear();
      own.run(cmdArg);
      return;
    }
    send(text, P.route, true);
  }

  /* A message to the agent. `typed`: it's what the box has, which goes empty (and gets it back
     when it can't be sent); another one (Try again) leaves the box as it is, and has its own
     `files`. */
  async function send(text, route, typed = false, files = []) {
    text = String(text || "").trim();
    const chatId = P.chatId, reply = P.reply;
    const atts = typed ? [...P.attachments] : files;
    if (!text && !atts.length) return;
    const body = { id: chatId, text, attachments: atts, route: P.running ? route : "" };
    if (typed) {
      reply.clear();
      P.attachments = [];
      composerState();
      keepDraft();
    }
    const entry = { chatId, node: pendingNode(text, atts) };
    const stay = wish("after_send", "end") === "stay" && !P.atEnd;
    P.sending.push(entry);
    drawThread();
    if (stay) { P.sentAway = true; setTimeout(() => { P.sentAway = false; jumpButtons(); }, 5000); jumpButtons(); } else toEnd(true);
    const r = await tryCall("POST", "/api/codoh/send", body);
    P.sending = P.sending.filter((s) => s !== entry);
    if (!r || !r.ok) {
      if (P.chatId !== chatId) {  // left meanwhile: it waits in the chat's draft
        if (typed) drafts.back(chatId, text, atts);
        return;
      }
      if (typed) {
        P.attachments = [...atts, ...P.attachments].slice(0, RP.FILES);
        P.reply.set(RP.before(text, P.reply.message()), document.activeElement === document.getElementById("pc-input"));
      }
      composerState();
      drawThread();
      return;
    }
    if (r.move) followMove(r.move);  // Codoh picked another computer
    else if (r.queued && r.route !== "stop") toast("Codoh gets that when this reply ends");
    if (!stay) P.atEnd = true;
    drawThread();
  }

  /* A cloud task Codoh can't stop (Claude's, Codex's): its own page instead. */
  function stuckInCloud() {
    const t = P.running && P.chat && P.chat.cloud_task;
    return t && t.state === "running" && t.stoppable === false ? t : null;
  }

  async function stop() {
    const there = stuckInCloud();
    if (there) {
      toast(`Codoh can't stop it from here: stop it on ${there.site || "its page"}`);
      if (there.url) window.open(there.url, "_blank", "noopener");
      return;
    }
    await tryCall("POST", "/api/codoh/stop", { id: P.chatId });  // it says what went wrong
  }

  /* A queued message in one line: what was said, and how many parts of an answer it's about. */
  function queueWords(text) {
    const { quotes, words } = RP.brief(text);
    return el("span", {}, quotes ? el("i", { class: "pc-queue-quotes" }, icon("quote"), quotes > 1 ? String(quotes) : null) : null, words || text);
  }

  /* ---------- messages for later (ABDOH_EPIC_27.md) ---------- */

  /* Holding a button: `run`, and no tap then. */
  function holdFor(button, run) {
    let timer = 0, held = false;
    const off = () => clearTimeout(timer);
    button.addEventListener("pointerdown", () => { held = false; off(); timer = setTimeout(() => { held = true; run(); }, 500); });
    for (const over of ["pointerup", "pointerleave", "pointercancel"]) button.addEventListener(over, off);
    button.addEventListener("click", (e) => { if (held) { held = false; e.stopImmediatePropagation(); e.preventDefault(); } }, true);
    button.addEventListener("contextmenu", (e) => e.preventDefault());
  }

  async function laterSheet() {
    const chatId = P.chatId;
    if (!P.reply || P.editing || (!typedWords() && !P.attachments.length)) return;
    const got = await tryCall("GET", `/api/codoh/later?${q({ id: chatId })}`);
    if (!got || !got.ok || P.chatId !== chatId) return;
    choose("Send later", [
      ...CodohLater.times(got.reset || 0).map((t) => ({ label: t.label, line: t.line, icon: "clock", run: () => sendAt(t.at) })),
      { label: "Pick a time…", icon: "file", run: async () => { const at = await askTime(Date.now() / 1000 + 3600); if (at) sendAt(at); } },
    ]);
  }

  function askTime(at) {
    return new Promise((done) => {
      const time = When.field({ cls: "pc-input", value: CodohLater.field(at), min: CodohLater.field(Date.now() / 1000), inline: true });
      const s = sheet("Send it at", time, { gone: () => done(0), actions: [
        el("button", { class: "pc-b", type: "button", onclick: () => s.shut() }, "Cancel"),
        el("button", { class: "pc-b primary", type: "button", onclick: () => { if (!time.value) return time.focus(); done(CodohLater.read(time.value)); s.shut(); } }, "OK"),
      ] });
    });
  }

  async function sendAt(at) {
    const chatId = P.chatId, text = P.reply.message().trim(), files = [...P.attachments];
    if (!text && !files.length) return;
    P.reply.clear();
    P.attachments = [];
    composerState();
    keepDraft();
    const r = await tryCall("POST", "/api/codoh/later", { id: chatId, text, at, attachments: files });
    if (r && r.ok) { toast(`It goes ${CodohLater.said(at)}`); return; }
    if (P.chatId !== chatId) { drafts.back(chatId, text, files); return; }
    P.attachments = [...files, ...P.attachments].slice(0, RP.FILES);
    P.reply.set(RP.before(text, P.reply.message()), false);
    composerState();
  }

  function drawLater(list) {
    const strip = document.getElementById("pc-later"), key = JSON.stringify(list);
    if (!strip || strip.dataset.key === key) return;
    strip.dataset.key = key;
    strip.hidden = !list.length;
    const id = P.chatId;
    const act = async (m, op, value = null) => {
      const r = await tryCall("POST", "/api/codoh/later", { id, entry: m.id, op, value });
      if (r && r.ok && r.undo) backBar("It won't be sent", r.undo);
    };
    strip.replaceChildren(...list.map((m) => {
      const words = queueWords(m.text || plural(m.files, "file"));
      return el("div", { class: `pc-queued pc-later${m.missed ? " missed" : ""}` },
        icon("clock"), el("span", {}, el("b", {}, m.why ? "It couldn't go." : m.missed ? CodohLater.wasFor(m.at) : `Goes ${CodohLater.said(m.at)}`), words, m.why ? el("small", {}, m.why) : null),
        m.missed ? el("button", { class: "pc-b small primary", type: "button", onclick: () => act(m, "now") }, "Send now") : null,
        el("button", { class: "pc-btn", type: "button", "aria-label": "Options", onclick: () => choose(m.missed ? "This one waits for you" : `Goes ${CodohLater.said(m.at)}`, [
          m.missed ? null : { label: "Send now", icon: "up", run: () => act(m, "now") },
          { label: "Another time", icon: "clock", run: async () => { const next = await askTime(Math.max(m.at, Date.now() / 1000 + (m.missed ? 3600 : 0))); if (next) act(m, "at", next); } },
          { label: "Edit", icon: "file", run: async () => { const t = await ask("Edit the message", m.text, "", true); if (t && t !== m.text) act(m, "text", t); } },
          !m.missed && (m.sleeps || m.wake) ? { label: "Wake the computer up for this", line: "It may sleep by then", icon: "sparkle", on: Boolean(m.wake), run: () => act(m, "wake", !m.wake) } : null,
          !m.missed && P.chat && P.chat.mode === "ask" ? { label: "Let it change files by itself", line: "For this message; otherwise it may wait for your OK", icon: "check", on: Boolean(m.auto), run: () => act(m, "auto", !m.auto) } : null,
          { label: "Don't send it", icon: "trash", danger: true, run: () => act(m, "drop") },
        ].filter(Boolean)) }, icon("dots")));
    }));
  }

  /* A queued message is edited in the message box, with everything the box has: its files,
     mentions, dictation. What you were writing waits and comes back after, and the message
     waits too: the reply ending doesn't send the queue until the edit is saved or cancelled. */
  const queueOp = (id, body) => tryCall("POST", "/api/codoh/queue", { id, ...body });

  function editQueued(e) {
    if (!P.reply) return;
    keepDraft();
    const edit = P.editing = { chatId: P.chatId, id: e.id, text: e.text, files: e.attachments || [], had: { text: P.reply.message(), files: P.attachments } };
    const hold = () => queueOp(edit.chatId, { op: "hold", entry: e.id });
    hold();
    edit.holding = setInterval(hold, 60000);  // for as long as it's in the box
    fillBox(e.text, [...edit.files]);
    drawQueue();
    document.getElementById("pc-input").focus();
  }

  function fillBox(text, files) {
    P.attachments = files;
    if (text) P.reply.set(text); else P.reply.clear();
    composerState();
  }

  function edited(edit) {
    const text = P.reply.message().trim(), files = [...P.attachments];
    const names = (list) => list.map((f) => f.id).join();
    const newFiles = names(files) !== names(edit.files);
    return { text, files, newFiles, changed: Boolean(text || files.length) && (text !== edit.text || newFiles) };
  }

  const saveQueued = (edit, now) => queueOp(edit.chatId, now.changed
    ? { op: "edit", entry: edit.id, text: now.text, ...(now.newFiles ? { attachments: now.files } : {}) }
    : { op: "release", entry: edit.id });

  /* The box is yours again: with what you were writing before, or what's given. */
  function closeEdit(text = null, files = null) {
    const edit = P.editing;
    if (!edit) return;
    P.editing = null;
    clearInterval(edit.holding);
    fillBox(text === null ? edit.had.text : text, files || edit.had.files);
    drawQueue();
    keepDraft();
  }

  function cancelEdit() {
    const edit = P.editing;
    if (!edit) return;
    closeEdit();
    queueOp(edit.chatId, { op: "release", entry: edit.id });
  }

  async function saveEdit() {
    const edit = P.editing;
    if (!edit || edit.saving) return;
    const now = edited(edit);
    if (!now.text && !now.files.length) return;
    edit.saving = true;
    const r = await saveQueued(edit, now);
    edit.saving = false;
    if (P.editing !== edit) return;
    if (r && !r.ok && r.gone) keepWords(edit, now);
    else if (r && r.ok) closeEdit();  // else the box keeps it: tryCall said why
  }

  /* It went (or was removed) before your changes were saved: they stay in the box. */
  function keepWords(edit, now) {
    if (!now.changed) { closeEdit(); return; }
    closeEdit(RP.before(now.text, edit.had.text), [...now.files, ...edit.had.files].slice(0, RP.FILES));
    toast("That queued message is gone already. Your changes stay in the box.");
  }

  /* Out of the chat while one is edited: what it has now is kept. */
  function leaveEdit() {
    const edit = P.editing;
    if (!edit) return;
    const now = edited(edit);
    closeEdit();
    saveQueued(edit, now).then((r) => {
      if (r && !r.ok && now.changed) drafts.back(edit.chatId, now.text, now.files);
    });
  }

  function drawQueue() {
    const strip = document.getElementById("pc-queue");
    if (!strip) return;
    const edit = P.editing && P.editing.chatId === P.chatId ? P.editing : null;
    if (edit && !edit.saving && !P.queue.some((e) => e.id === edit.id)) { keepWords(edit, edited(edit)); return; }
    strip.hidden = !P.queue.length;
    if (!P.queue.length) { strip.replaceChildren(); return; }
    const op = (body) => queueOp(P.chatId, body);
    const waits = P.paused && P.chat && P.chat.goes_on_at;  // for a limit to reset
    strip.replaceChildren(
      el("div", { class: "pc-queue-head" }, icon(P.paused && !waits ? "stop" : "clock"),
        el("span", {}, waits ? `${plural(P.queue.length, "message")} after that` : P.paused ? `Stopped · ${plural(P.queue.length, "message")} waiting` : `${plural(P.queue.length, "message")} after this reply`),
        el("span", { class: "pc-spacer" }),
        P.paused && !waits ? el("button", { class: "pc-b small primary", type: "button", onclick: () => op({ op: "resume" }) }, "Send next") : null,
        el("button", { class: "pc-b small", type: "button", onclick: () => { closeEdit(); op({ op: "clear" }); } }, "Clear")),
      ...P.queue.map((e, n) => el("div", { class: `pc-queued${edit && edit.id === e.id ? " editing" : ""}` },
        el("small", {}, e.now ? "Next" : `#${n + 1}`), queueWords(e.text),
        e.id && !(edit && edit.id === e.id) ? el("button", { class: "pc-btn", type: "button", "aria-label": "Options", onclick: () => choose((RP.brief(e.text).words || e.text).slice(0, 60), [
          P.running ? { label: "Send now", line: "Add it to the running task", icon: "up", run: () => op({ op: "send_now", entry: e.id }) } : null,
          { label: "Edit", line: "In the message box", icon: "file", run: () => { leaveEdit(); editQueued(e); } },
          n > 0 ? { label: "Move up", icon: "up", run: () => op({ op: "move", entry: e.id, index: n - 1 }) } : null,
          n < P.queue.length - 1 ? { label: "Move down", icon: "arrow", run: () => op({ op: "move", entry: e.id, index: n + 1 }) } : null,
          { label: "Remove", icon: "trash", danger: true, run: () => op({ op: "remove", entry: e.id }) },
        ].filter(Boolean)) }, icon("dots")) : null)));
    composerState();
  }

  async function loadPaths(force = false) {
    if (!P.chat || !P.chat.folder) return null;
    if (P.paths && !force && P.paths.folder === P.chat.folder && Date.now() - P.paths.at < 15000) return P.paths;
    try {
      const r = await call("GET", `/api/codoh/find?${q({ folder: P.chat.folder, all: 1 })}`);
      if (r && r.ok) P.paths = { folder: P.chat.folder, at: Date.now(), files: r.files || [], folders: r.folders || [] };
    } catch (e) { /* no list */ }
    return P.paths;
  }

  /* ---------- the / menu (story 306): Codoh's commands, then the agent's ---------- */

  const PHONE_COMMANDS = [
    { name: "side", about: "Side chat (shares context, doesn't clutter the thread)", takeArg: true, run: (arg) => openSideSheet(arg) },
    { name: "btw", about: "Alias for /side — quick side question", takeArg: true, run: (arg) => openSideSheet(arg) },
    { name: "compact", about: "Sum up the chat so far, to free the context", sendAsTyped: true, run: () => send("/compact", P.running ? "after" : P.route) },
    { name: "spending", about: "What the tokens of each plan are worth", run: () => openSpending() },
    { name: "usage", about: "How much of your plans is used", run: () => { if (window.openPhoneMenu) window.openPhoneMenu(); } },
    { name: "clear", about: "A fresh start: the agent forgets this chat", run: async () => {
      const r = await tryCall("POST", "/api/codoh/clear", { id: P.chatId });
      if (r && r.ok) toast("A fresh start");
    } },
    { name: "model", about: "Model, mode and effort", run: () => chatMenu() },
    { name: "mode", about: "Ask first, edit on its own, plan, or full access", run: () => chatMenu() },
    { name: "effort", about: "How hard it thinks", run: () => chatMenu() },
  ];

  async function phoneCommands() {
    if (P.cmds && P.cmds.id === P.chatId && (P.cmds.data.known || Date.now() - P.cmds.at < 4000)) return P.cmds.data;
    let data = null;
    try { data = await call("GET", `/api/codoh/commands?${q({ id: P.chatId })}`); } catch (e) { /* none */ }
    P.cmds = { id: P.chatId, at: Date.now(), data: data && data.ok ? data : { items: [], known: false } };
    return P.cmds.data;
  }

  /* ----- your saved prompts (ABDOH_EPIC_27.md) ----- */

  async function myPrompts() {
    try {
      const r = await call("GET", "/api/codoh/prompts");
      if (r && r.ok) P.prompts = r.prompts;
    } catch (e) { /* the last list */ }
    return window.CodohPrompts.forFolder(P.prompts || [], projectOf(P.chat));
  }

  /* Its text in the message, instead of what's from `start` to `end`; what's to fill in is
     asked first. */
  async function putPrompt(prompt, start, end) {
    const PR = window.CodohPrompts, blanks = PR.blanks(prompt.text);
    const put = (text) => {
      const box = document.getElementById("pc-input");
      if (!box) return;
      box.setRangeText(text, Math.min(start, box.value.length), Math.min(end, box.value.length), "end");
      document.getElementById("pc-mentions").hidden = true;
      box.dispatchEvent(new Event("input"));
      box.focus();
    };
    if (!blanks.length) { put(prompt.text); return; }
    const fields = blanks.map((name) => [name, el("input", { class: "pc-input", "aria-label": name, autocomplete: "off" })]);
    const s = sheet(prompt.name, el("div", { class: "pc-fill" }, fields.map(([name, input]) => el("label", {}, el("span", {}, name), input))), { actions: [
      el("button", { class: "pc-b", type: "button", onclick: () => s.shut() }, "Cancel"),
      el("button", { class: "pc-b primary", type: "button", onclick: () => { s.shut(); put(PR.fill(prompt.text, Object.fromEntries(fields.map(([name, input]) => [name, input.value.trim()])))); } }, "Put it in")] });
    setTimeout(() => fields[0][1].focus(), 250);
  }

  async function promptsSheet() {
    const mine = await myPrompts();
    const box = document.getElementById("pc-input"), typed = box ? box.value.trim() : "";
    choose("Your prompts", [
      ...mine.map((p) => ({ label: p.name, line: p.text.split("\n")[0], icon: "bookmark", run: () => choose(p.name, [
        { label: "Put it in the message", icon: "arrow", run: () => {
          const now = document.getElementById("pc-input");
          if (!now) return;
          now.value = now.value.trim() ? `${now.value.trimEnd()}\n\n` : "";
          putPrompt(p, now.value.length, now.value.length);
        } },
        { label: "Change", icon: "file", run: () => promptForm(p) },
        { label: "Delete", icon: "trash", danger: true, run: async () => {
          const r = await tryCall("POST", "/api/codoh/prompt", { delete: p.id });
          if (r && r.ok) backBar(`“${p.name}” is deleted`, r.undo);
        } }]) })),
      typed ? { label: "Save what's in the message", line: typed.split("\n")[0], icon: "plus", run: () => promptForm({ text: typed }) } : null,
      { label: "New prompt", line: "A text you use often; type / to use it", icon: "plus", run: () => promptForm({}) },
    ].filter(Boolean));
  }

  function promptForm(prompt) {
    const name = el("input", { class: "pc-input", maxlength: "60", placeholder: "Name", "aria-label": "Name", value: prompt.name || "" });
    const text = el("textarea", { class: "pc-input", rows: 6, placeholder: "Review {what} and look for bugs.", "aria-label": "Text" });
    text.value = prompt.text || "";
    const project = prompt.project || projectOf(P.chat);
    const only = el("input", { type: "checkbox", checked: Boolean(prompt.project) });
    const s = sheet(prompt.id ? "Change this prompt" : "Save a prompt", el("div", { class: "pc-fill" }, name, text,
      project ? el("label", { class: "pc-tick" }, only, el("span", {}, el("b", {}, `Only in ${project.split(/[\\/]/).filter(Boolean).pop()}`))) : null,
      el("p", { class: "pc-muted" }, "{Words in braces} are asked for when you use it.")), { actions: [
      el("button", { class: "pc-b", type: "button", onclick: () => s.shut() }, "Cancel"),
      el("button", { class: "pc-b primary", type: "button", onclick: async () => {
        const r = await tryCall("POST", "/api/codoh/prompt", { prompt: { id: prompt.id || "", name: name.value, text: text.value, project: only.checked ? project : "" } });
        if (r && r.ok) { s.shut(); toast(`“${r.prompt.name}” is saved`); }
      } }, "Save")] });
  }

  async function slashList(box) {
    const list = document.getElementById("pc-mentions");
    const m = /(^|\n)\/([\p{L}\p{N}_:.-]*)$/u.exec(box.value.slice(0, box.selectionStart));
    if (!m) { P.slashing = null; return false; }
    const start = m.index + m[1].length, end = box.selectionStart, query = m[2].toLowerCase();
    P.slashing = P.slashing || myPrompts();  // asked for once each time the menu opens
    const [mine, data] = await Promise.all([P.slashing, phoneCommands()]);
    const match = (c) => !query || c.name.toLowerCase().includes(query);
    const yours = mine.filter(match);
    const own = PHONE_COMMANDS.filter(match);
    const theirs = (data.items || []).filter(match).slice(0, 40);
    const row = (c, run) => el("button", { class: "pc-mention pc-slash", type: "button", onclick: run },
      el("span", {}, `${(c.insert || "").startsWith("$") ? "$" : "/"}${c.name}`), el("small", {}, c.about || c.group || ""));
    list.hidden = !(yours.length || own.length || theirs.length);
    list.replaceChildren(
      ...yours.map((p) => el("button", { class: "pc-mention pc-slash", type: "button", onclick: () => { list.hidden = true; putPrompt(p, start, end); } },
        icon("bookmark"), el("span", {}, p.name), el("small", {}, p.text.split("\n")[0]))),
      ...own.map((c) => row(c, () => { box.value = box.value.slice(0, start) + box.value.slice(end); list.hidden = true; box.dispatchEvent(new Event("input")); c.run(); })),
      ...theirs.map((c) => row(c, () => {
        box.setRangeText(c.insert || `/${c.name} `, start, end, "end");
        list.hidden = true;
        box.focus();
        box.dispatchEvent(new Event("input"));
      })));
    return true;
  }

  async function mentionList(box) {
    const list = document.getElementById("pc-mentions");
    if (await slashList(box)) return;
    const at = MN ? MN.tokenAt(box.value, box.selectionStart) : null;
    if (!at) { list.hidden = true; return; }
    const paths = await loadPaths();
    if (!paths) return;
    const entries = [...paths.folders.map((p) => ({ path: p, kind: "folder" })), ...paths.files.map((p) => ({ path: p, kind: "file" }))];
    const found = MN.rank(at.query, entries, {}, 8).map((e) => e.path);
    list.hidden = !found.length;
    list.replaceChildren(...found.map((p) => el("button", { class: "pc-mention", type: "button", onclick: () => {
      box.setRangeText(`${MN.token(p)} `, at.start, at.end, "end");
      list.hidden = true;
      box.focus();
      box.dispatchEvent(new Event("input"));
    } }, icon(p.endsWith("/") ? "folder" : "file"), el("span", {}, short(p.replace(/\/$/, ""))), el("small", {}, p))));
  }

  function mention(path) {
    showTab("chat");
    const box = document.getElementById("pc-input");
    if (!box) return;
    box.value = `${box.value.trimEnd()}${box.value.trim() ? " " : ""}${MN ? MN.token(path) : `@${path}`} `;
    box.dispatchEvent(new Event("input"));
    box.focus();
  }

  /* ---------- Changes ---------- */

  const commitDrafts = new Map();  // the commit message being written, for each (project, repo)
  const draftKey = () => `${(P.chat && P.chat.folder) || ""}\0${P.repo || ""}`;
  const git = (op, args = {}) => tryCall("POST", "/api/codoh/git", { folder: P.chat.folder, repo: P.repo || "", op, args });

  function repoBar(onSwitch) {
    const repos = P.repos || [];
    if (!(repos.length > 1 || (repos.length === 1 && repos[0].rel))) return null;
    const active = repos.find((r) => (r.rel || "") === (P.repo || "")) || repos[0];
    const label = (active && (active.rel || active.name)) || "Repository";
    return el("div", { class: "pc-repo-bar" },
      el("button", { class: "pc-chip", type: "button", onclick: () => choose(`Repositories (${repos.length})`, repos.map((r) => ({
        label: r.rel || r.name,
        line: `${r.branch || ""}${r.changed ? ` · ${r.changed} changed` : ""}`,
        icon: "folder",
        on: (r.rel || "") === (P.repo || ""),
        run: () => { P.repo = r.rel || ""; onSwitch(); },
      }))) }, icon("folder"), el("span", {}, label),
      active && active.changed ? el("span", { class: "pc-tag" }, String(active.changed)) : null,
      icon("down")));
  }

  async function drawChanges() {
    const pane = document.getElementById("pc-pane-changes");
    if (!pane || !P.chat.folder) return;
    if (!pane.children.length) pane.replaceChildren(skeleton(6));
    const now = latest("changes");
    let st;
    try { st = await call("GET", `/api/codoh/changes?${q({ folder: P.chat.folder, repo: P.repo || "" })}`); } catch (e) { return now() ? pane.replaceChildren(empty("Can't reach Codoh right now.")) : undefined; }
    if (!now()) return;
    if (st && Array.isArray(st.repos)) P.repos = st.repos;
    if (st && typeof st.active_repo === "string") P.repo = st.active_repo;
    if (!st || !st.ok) return pane.replaceChildren(empty((st && st.error) || "This project isn't a git repository."));
    P.scm = st;
    if (st.branch && (P.repos || []).length <= 1) { P.branch = st.branch; drawChatHead(); }
    const files = [
      ...(st.conflicts || []).map((f) => ({ ...f, group: "conflicts" })),
      ...(st.staged || []).map((f) => ({ ...f, group: "staged" })),
      ...(st.unstaged || []).map((f) => ({ ...f, group: "unstaged" })),
      ...(st.untracked || []).map((f) => ({ ...f, group: "untracked", status: "?" })),
    ];
    P.scmFiles = files;
    const msg = el("textarea", { class: "pc-input pc-commit-msg", rows: 2, placeholder: `Message (commit on ${st.branch || "this branch"})`, "aria-label": "Commit message" });
    const folder = P.chat.folder, key = draftKey();
    msg.value = commitDrafts.get(key) || "";
    msg.addEventListener("input", () => commitDrafts.set(key, msg.value));
    const commit = async (push) => {
      const message = msg.value.trim();
      if (!message) return toast("Write a message first (or tap ✨).");
      const all = !(st.staged || []).length;
      const r = await git("commit", { message, all });
      if (!r || !r.ok) return gitTrouble(r);
      commitDrafts.delete(key);
      toast(`Committed: ${r.subject || message.split("\n")[0]}`);
      if (push) { const p = await git("push", {}); if (p && !p.ok) gitTrouble(p, "push"); else if (p) toast("Pushed"); }
      drawChanges();
    };
    const group = (title, list, k) => list.length ? [
      el("div", { class: "pc-group-head" }, el("b", {}, title), el("span", { class: "pc-count" }, String(list.length)),
        el("span", { class: "pc-spacer" }),
        k === "staged" ? el("button", { class: "pc-b small", type: "button", onclick: async () => { await git("unstage", { all: true }); drawChanges(); } }, "Unstage all")
          : k !== "conflicts" ? el("button", { class: "pc-b small", type: "button", onclick: async () => { await git("stage", { all: true }); drawChanges(); } }, "Stage all") : null),
      ...list.map((f) => fileRow(f)),
    ] : [];
    const changed = files.filter((f) => f.group !== "staged");
    pane.replaceChildren(el("div", { class: "pc-scroll pc-scm" },
      repoBar(() => drawChanges()),
      el("div", { class: "pc-scm-head" },
        el("button", { class: "pc-chip", type: "button", onclick: branchSheet }, icon("branch"), st.branch || "(no branch)"),
        st.ahead ? el("span", { class: "pc-tag" }, `↑${st.ahead}`) : null, st.behind ? el("span", { class: "pc-tag warn" }, `↓${st.behind}`) : null,
        el("span", { class: "pc-spacer" }),
        el("button", { class: "pc-btn", type: "button", "aria-label": "Fetch", onclick: async () => { const r = await git("fetch"); if (r && r.ok) toast("Fetched"); drawChanges(); } }, icon("refresh")),
        el("button", { class: "pc-b small", type: "button", onclick: async () => { const r = await git("pull"); if (r && !r.ok) gitTrouble(r, "pull"); else if (r) toast("Pulled"); drawChanges(); } }, "Pull"),
        el("button", { class: "pc-b small", type: "button", onclick: async () => { const r = await git("push"); if (r && !r.ok) gitTrouble(r, "push"); else if (r) toast("Pushed"); drawChanges(); } }, "Push")),
      el("div", { class: "pc-commit" }, msg,
        el("div", { class: "pc-row" },
          el("button", { class: "pc-btn", type: "button", "aria-label": "Write the message with AI", onclick: async (e) => {
            const button = e.currentTarget;  // gone from the event once we've waited
            button.classList.add("busy");
            msg.placeholder = "Codoh is writing the message…";
            const r = await git("ai_message");
            button.classList.remove("busy");
            msg.placeholder = "Message";
            if (!r || !r.ok || !r.message) return;
            commitDrafts.set(key, r.message);
            const box = document.querySelector(".pc-commit-msg");  // drawn again meanwhile, maybe
            if (box && P.chat.folder === folder && draftKey() === key) box.value = r.message;
          } }, icon("sparkle")),
          el("span", { class: "pc-spacer" }),
          el("button", { class: "pc-b", type: "button", onclick: () => commit(true) }, "Commit & Push"),
          el("button", { class: "pc-b primary", type: "button", onclick: () => commit(false) }, (st.staged || []).length ? "Commit" : "Commit all"))),
      files.length ? null : el("div", { class: "pc-start" }, icon("check"), el("b", {}, "No changes"), el("small", {}, "Everything is committed.")),
      ...group("Conflicts", files.filter((f) => f.group === "conflicts"), "conflicts"),
      ...group("Staged", files.filter((f) => f.group === "staged"), "staged"),
      ...group("Changes", changed.filter((f) => f.group !== "conflicts"), "unstaged")));
  }

  function fileRow(f) {
    const staged = f.group === "staged";
    const name = short(f.path);
    const dir = f.path.slice(0, Math.max(0, f.path.length - name.length - 1));
    const row = el("div", { class: "pc-swipe" },
      el("div", { class: "pc-swipe-actions" },
        staged ? null : el("button", { class: "pc-sw delete", type: "button", onclick: () => discard(f) }, "Discard"),
        el("button", { class: "pc-sw rename", type: "button", onclick: () => stageFile(f) }, staged ? "Unstage" : "Stage")),
      el("button", { class: `pc-file ${f.group}`, type: "button", onclick: () => openDiff(f) },
        el("span", { class: `pc-st s-${(f.status || "M")[0]}` }, (f.status || "M")[0]),
        el("span", { class: "pc-file-main" }, el("b", {}, name), dir ? el("small", {}, dir) : null),
        el("span", { class: "pc-file-act", role: "button", "aria-label": staged ? "Unstage" : "Stage", onclick: (e) => { e.stopPropagation(); stageFile(f); } }, icon(staged ? "x" : "plus"))));
    swipeRow(row);
    return row;
  }

  async function stageFile(f) {
    await git(f.group === "staged" ? "unstage" : "stage", { paths: [f.path] });
    drawChanges();
  }

  function discard(f) {
    confirmSheet(`Discard changes to ${short(f.path)}?`, f.group === "untracked" ? "The new file is deleted. You can undo it right after." : "Its changes go. You can undo it right after.", "Discard", async () => {
      const r = await git("discard", { paths: [f.path] });
      if (r && r.busy) return confirmSheet("Codoh is working here", r.error, "Discard anyway", async () => { const again = await git("discard", { paths: [f.path], force_busy: true }); undoToast(again); drawChanges(); });
      undoToast(r);
      drawChanges();
    });
  }

  function undoToast(r) {
    if (!r || !r.ok || !r.undo) return;
    const bar = el("div", { class: "pc-undo" }, el("span", {}, "Discarded"), el("button", { type: "button", onclick: async () => { bar.remove(); await git("undo_discard", { key: r.undo }); drawChanges(); toast("Back again"); } }, icon("undo"), "Undo"));
    root().append(bar);
    setTimeout(() => bar.remove(), 8000);
  }

  function gitTrouble(r, op = "") {
    if (!r) return;
    const actions = [];
    if (r.code === "behind" && op === "push") actions.push(el("button", { class: "pc-b primary", type: "button", onclick: async () => { s.shut(); const p = await git("pull"); if (p && p.ok) { const again = await git("push"); if (again && again.ok) toast("Pulled and pushed"); else gitTrouble(again); } else gitTrouble(p); drawChanges(); } }, "Pull, then push"));
    if (r.code === "dirty" && op === "pull") actions.push(el("button", { class: "pc-b primary", type: "button", onclick: async () => { s.shut(); const p = await git("stash_pull"); if (p && p.ok) toast("Pulled, your changes kept"); else gitTrouble(p); drawChanges(); } }, "Stash, pull, put back"));
    actions.unshift(el("button", { class: "pc-b", type: "button", onclick: () => s.shut() }, "OK"));
    const s = sheet("Git said no", el("div", {}, el("p", {}, r.error || "That didn't work."), r.hint ? el("p", { class: "pc-muted" }, r.hint) : null), { actions });
  }

  async function branchSheet() {
    const r = await git("branches");
    if (!r || !r.ok) return;
    const local = (r.local || r.branches || []).map((b) => (typeof b === "string" ? { name: b } : b));
    choose("Branches", [
      { label: "New branch…", icon: "plus", run: async () => { const name = await ask("New branch", "", "feature/name"); if (name) { const c = await git("create_branch", { name }); if (c && c.ok) toast(`On ${name}`); drawChanges(); branchOf(); } } },
      ...local.map((b) => ({ label: b.name, line: b.upstream || "", icon: "branch", on: b.current || b.name === (P.scm || {}).branch,
        run: async () => { const s2 = await git("switch", { name: b.name }); if (s2 && s2.busy) return toast(s2.error); if (s2 && !s2.ok) return gitTrouble(s2); toast(`On ${b.name}`); drawChanges(); branchOf(); } })),
    ]);
  }

  function openDiff(f) {
    const list = P.scmFiles || [f];
    let at = Math.max(0, list.findIndex((x) => x.path === f.path && x.group === f.group));
    const body = el("div", { class: "pc-scroll pc-diffview" });
    const title = el("div", { class: "pc-head-title" });
    const view = { node: el("section", { class: "pc-sub" }, el("header", { class: "pc-head" },
      el("button", { class: "pc-btn", type: "button", "aria-label": "Back", onclick: () => { pop(); drawChanges(); } }, icon("back")), title,
      el("button", { class: "pc-btn", type: "button", "aria-label": "Mention in chat", onclick: () => { pop(); mention(P.repo ? `${P.repo}/${list[at].path}` : MN.fromTop(list[at].path, P.scm.top, P.chat.folder)); } }, icon("at"))), body) };
    const draw = async () => {
      const cur = list[at];
      const staged = cur.group === "staged";
      title.replaceChildren(el("b", {}, short(cur.path)), el("small", {}, `${at + 1} of ${list.length} · ${staged ? "staged" : cur.group === "untracked" ? "new file" : "changed"}`));
      body.replaceChildren(skeleton(8));
      let parts = [];  // the computer changes the part you see, wherever it is by then
      const hunk = (n) => el("span", { class: "pc-hunk-act" },
        el("button", { type: "button", onclick: async () => { await git(staged ? "hunk_unstage" : "hunk_stage", { path: cur.path, index: n, shown: parts[n] }); draw(); } }, staged ? "Unstage" : "Stage"),
        staged ? null : el("button", { type: "button", class: "danger", onclick: async () => { const r = await git("hunk_discard", { path: cur.path, index: n, shown: parts[n] }); undoToast(r); draw(); } }, "Discard"));
      const change = await changeNodes(cur.path, { staged: staged ? 1 : "", orig: cur.orig }, (text) => {
        parts = text.split(/^(?=@@)/m).filter((p) => p.startsWith("@@"));
        return { hunk: cur.group === "untracked" ? null : hunk };
      });
      if (list[at] !== cur) return;  // you're at the next one already
      body.replaceChildren(
        el("div", { class: "pc-row pc-diff-actions" },
          el("button", { class: "pc-b small", type: "button", onclick: async () => { await stageFile(cur); pop(); } }, staged ? "Unstage file" : "Stage file"),
          staged ? null : el("button", { class: "pc-b small danger", type: "button", onclick: () => { pop(); discard(cur); } }, "Discard file")),
        ...change);
    };
    let x0 = null;
    body.addEventListener("touchstart", (e) => { x0 = e.touches[0].clientX > 30 ? [e.touches[0].clientX, e.touches[0].clientY] : null; }, { passive: true });
    body.addEventListener("touchend", (e) => {
      if (!x0) return;
      const t = e.changedTouches[0];
      const dx = t.clientX - x0[0], dy = t.clientY - x0[1];
      x0 = null;
      if (Math.abs(dx) < 80 || Math.abs(dy) > 50) return;
      const next = at + (dx < 0 ? 1 : -1);
      if (next >= 0 && next < list.length) { at = next; draw(); }
    });
    push(view);
    draw();
  }

  /* ---------- Files ---------- */

  async function drawFiles(rel = "") {
    const pane = document.getElementById("pc-pane-files");
    if (!pane) return;
    P.filesRel = rel;
    const search = el("input", { class: "pc-search", type: "search", placeholder: "Find a file", "aria-label": "Find a file", value: P.fileQuery || "" });
    const list = el("div", { class: "pc-scroll pc-files" }, skeleton(8));
    const parts = rel ? rel.split("/") : [];
    const bar = el("nav", { class: "pc-pathbar" },
      el("button", { type: "button", onclick: () => drawFiles("") }, icon("folder"), P.chat.where || short(P.chat.folder)),
      ...parts.map((p, n) => [el("span", {}, "/"), el("button", { type: "button", onclick: () => drawFiles(parts.slice(0, n + 1).join("/")) }, p)]));
    pane.replaceChildren(el("label", { class: "pc-searchbar" }, icon("search"), search), bar, list);
    let timer = null;
    search.addEventListener("input", () => { P.fileQuery = search.value; clearTimeout(timer); timer = setTimeout(() => fill(), 220); });
    const fill = async () => {
      const words = search.value.trim(), now = latest("files");
      try {
        if (words) {
          const r = await call("GET", `/api/codoh/find?${q({ folder: P.chat.folder, q: words, limit: 60 })}`);
          if (!now()) return;
          const found = (r && (r.files || r.results)) || [];
          list.replaceChildren(...(found.length ? found.map((f) => { const path = typeof f === "string" ? f : f.path; return entryRow({ name: short(path), path, kind: "file" }, path); }) : [empty("No file is called that.")]));
          if (words.length < window.CodohChatSearch.LEAST) return;
          const text = await call("GET", `/api/codoh/search_text?${q({ folder: P.chat.folder, q: words })}`);
          if (!now() || !text || !text.ok || !text.lines.length) return;
          list.append(el("h4", { class: "pc-section" }, "In the text"), ...text.lines.slice(0, 80).map((x) => el("button", { class: "pc-entry", type: "button", onclick: () => openFile(x.path, x.line) },
            icon("file"), el("span", {}, el("b", {}, `${short(x.path)}:${x.line}`), el("small", {}, x.text)))));
          return;
        }
        const r = await call("GET", `/api/codoh/tree?${q({ folder: P.chat.folder, rel })}`);
        if (!now()) return;
        if (!r || !r.ok) return list.replaceChildren(empty((r && r.error) || "Couldn't read that folder."));
        list.replaceChildren(...(r.entries.length ? r.entries.map((e) => entryRow(e)) : [empty("This folder is empty.")]));
      } catch (e) { if (now()) list.replaceChildren(empty("Can't reach Codoh right now.")); }
    };
    fill();
  }

  function entryRow(e, line = "") {
    const dir = e.kind === "dir";
    return el("button", { class: `pc-entry${e.state ? ` ${e.state}` : ""}`, type: "button", onclick: () => (dir ? drawFiles(e.path) : openFile(e.path)) },
      icon(dir ? "folder" : "file", dir ? "dir" : ""), el("span", {}, el("b", {}, e.name), line ? el("small", {}, line) : null),
      e.state ? el("i", { class: "pc-changed" }) : null, dir ? icon("chev") : el("small", {}, e.size ? sizeOf(e.size) : ""));
  }

  const sizeOf = (n) => (n < 1024 ? `${n} B` : n < 1048576 ? `${Math.round(n / 1024)} KB` : `${(n / 1048576).toFixed(1)} MB`);
  /* A file of the project as it is; a picture (`side`) no bigger than that many pixels. `chat`:
     a picture from elsewhere on the computer comes too when an answer in this chat shows it. */
  const wholeFile = (path, side = "", timeout = 60000) =>
    call("GET", `/api/codoh/raw?${q({ folder: P.chat.folder, chat: P.chatId, path, side })}`, undefined, { raw: true, timeout });
  const pictureOf = async (path, side) => URL.createObjectURL(await wholeFile(path, side));

  /* It fits the screen; a tap shows it at its full size, there, and again all of it. The last few
     stay in the phone's memory (to save one with a long press). */
  const pictures = [];
  async function pictureView(path) {
    const url = await pictureOf(path, Math.round(Math.max(screen.width, screen.height) * (window.devicePixelRatio || 1)));
    pictures.push(url);
    if (pictures.length > 12) URL.revokeObjectURL(pictures.shift());
    const img = el("img", { class: "pc-img", src: url, alt: short(path), onclick: (e) => {
      const was = img.getBoundingClientRect(), [fx, fy] = [(e.clientX - was.left) / was.width, (e.clientY - was.top) / was.height];
      img.classList.toggle("full");
      const is = img.getBoundingClientRect(), box = img.parentElement;
      box.scrollBy(is.left + fx * is.width - e.clientX, is.top + fy * is.height - e.clientY);
    } });
    return img;
  }

  /* It plays from the computer piece by piece: it starts at once, however long it is. */
  async function videoView(path) {
    const r = await call("GET", `/api/codoh/video?${q({ folder: P.chat.folder, chat: P.chatId, path })}`, undefined, { timeout: 120000 });
    const video = el("video", { class: "pc-video", src: r.url, controls: true, playsinline: true, preload: "metadata", "aria-label": short(path) });
    video.addEventListener("error", () => video.replaceWith(empty("This video can't be played here. Save it to the phone from the ⋯ menu.")));
    return video;
  }

  const MARKDOWN = /\.(md|markdown|mdx)$/i;

  /* The files opened in this chat, newest first (story 304): the phone's "tabs", a list to
     switch between (no side by side here: too narrow). */
  const OPEN_FILES_MAX = 12;
  function openFiles(add = "") {
    if (P.openFilesChat !== P.chatId) { P.openFiles = []; P.openFilesChat = P.chatId; }
    if (add) P.openFiles = [add, ...P.openFiles.filter((x) => x !== add)].slice(0, OPEN_FILES_MAX);
    return P.openFiles;
  }

  function switchFile(path) {
    const others = openFiles().filter((x) => x !== path);
    choose("Open files", [
      ...others.map((x) => ({ label: short(x), icon: "file", run: () => { pop(); openFile(x); } })),
      { label: "Close this file", icon: "x", run: () => { P.openFiles = openFiles().filter((x) => x !== path); pop(); } },
    ]);
  }

  /* `part`: a part of it that was added to a message: shown with its words lit. */
  async function openFile(path, line = 1, part = null) {
    const open = openFiles(path);
    const body = el("div", { class: "pc-scroll pc-viewer" }, skeleton(10));
    const seg = el("div", { class: "pc-seg", hidden: true });
    const view = { node: el("section", { class: "pc-sub" },
      header({ title: short(path), sub: path, right: [seg,
        open.length > 1 ? el("button", { class: "pc-btn pc-open-files", type: "button", "aria-label": `Open files (${open.length})`, onclick: () => switchFile(path) },
          icon("file"), el("span", { class: "pc-count" }, String(open.length))) : null,
        el("button", { class: "pc-btn", type: "button", "aria-label": "File actions", onclick: () => choose(short(path), [
          { label: "Mention in chat", icon: "at", run: () => { pop(); mention(path); } },
          { label: "Save to phone", icon: "save", run: () => saveFile(path) },
          { label: "Copy path", icon: "copy", run: () => copyText(path) },
        ]) }, icon("dots"))] }), body,
      el("button", { class: "pc-reply-sel pc-file-sel", type: "button", hidden: true, onpointerdown: (e) => e.preventDefault(), onclick: replyToSelected }, icon("plus"), "Add to message")) };
    body._file = { path, doc: "" };
    push(view);
    const folder = P.chat.folder;
    try {
      if (MN.isPicture(path)) return body.replaceChildren(await pictureView(path));
      if (MN.isVideo(path)) return body.replaceChildren(await videoView(path));
      if (MARKDOWN.test(path)) {
        const r = await call("GET", `/api/codoh/file?${q({ folder, path, as: "doc" })}`);
        if (!r || !r.ok) return body.replaceChildren(empty((r && r.error) || "Couldn't open it."));
        body._file.doc = r.text;
        let mode = store.get("mdView", "preview");
        const draw = () => {
          seg.replaceChildren(...[["preview", "Preview"], ["source", "Source"]].map(([k, label]) => el("button", { class: k === mode ? "on" : "", type: "button", onclick: () => { mode = k; store.set("mdView", k); draw(); } }, label)));
          body.replaceChildren(mode === "preview" ? el("article", { class: "pc-doc" }, markdown(r.text, path)) : codeLines(r.text.split("\n"), "markdown", 1, 0));
        };
        seg.hidden = false;
        draw();
        const lit = part && GT.rangeIn([body], part.text);
        if (lit) requestAnimationFrame(() => GT.light(lit, false));
        return;
      }
      const r = await call("GET", `/api/codoh/file?${q({ folder, path, line })}`);  // the whole file (story 302)
      if (!r || !r.ok) return body.replaceChildren(empty((r && r.error) || "Couldn't open it."));
      if (r.binary) return body.replaceChildren(empty(`A binary file (${sizeOf(r.size || 0)}): nothing to read here.`));
      const now = part && part.from ? GT.linesNow(part, r.lines, r.start) : null;
      if (now) line = now.from;
      if (now && now.moved) toast("This part of the file was changed since.");
      body.replaceChildren(r.truncated ? el("p", { class: "pc-banner" }, `Too big to show whole: the first 5 MB of ${sizeOf(r.size || 0)}`) : null, codeLines(r.lines, r.lang, r.start, line > 1 ? line : 0));
      if (line > 1) setTimeout(() => { const n = body.querySelector(".pc-ln.focus"); if (n) n.scrollIntoView({ block: "center" }); }, 50);
      if (now && !now.moved) setTimeout(() => {
        const rows = [...body.querySelectorAll(".pc-ln")].filter((n) => Number(n.firstChild.textContent) >= now.from && Number(n.firstChild.textContent) <= now.to);
        const lit = GT.rangeIn(rows.map((n) => n.lastChild), part.text);
        if (lit) GT.light(lit, false);
      }, 90);
    } catch (e) { body.replaceChildren(empty(e.shown ? e.message : "Can't reach Codoh right now.")); }
  }

  /* A whole file's lines (story 302): in blocks; the one with `focus` first, the rest a block a
     frame, so a long file opens at once. */
  const LINE_BLOCK = 400;
  function codeLines(lines, lang, start, focus) {
    const box = el("div", { class: "pc-lines" });
    const blocks = [];
    for (let at = 0; at < lines.length; at += LINE_BLOCK) {
      const n = Math.min(LINE_BLOCK, lines.length - at);
      const node = el("div", { class: "pc-lines-block", style: `min-height: ${n * 1.6}em` });
      blocks.push({ node, at, n, done: false });
      box.append(node);
    }
    const fill = (b) => {
      if (b.done) return;
      b.done = true;
      const frag = document.createDocumentFragment();
      for (let i = b.at; i < b.at + b.n; i += 1) {
        const no = start + i;
        frag.append(el("div", { class: `pc-ln${no === focus ? " focus" : ""}` }, el("i", {}, String(no)), el("code", {}, MD ? MD.highlight(lines[i], lang) : lines[i])));
      }
      b.node.append(frag);
      b.node.style.minHeight = "";
    };
    const focusAt = Math.max(0, (focus || start) - start);
    if (blocks.length) fill(blocks[Math.min(blocks.length - 1, Math.floor(focusAt / LINE_BLOCK))]);
    const order = blocks.slice().sort((a, b) => Math.abs(a.at - focusAt) - Math.abs(b.at - focusAt));
    const next = () => {
      const b = order.find((x) => !x.done);
      if (!b || !box.isConnected) return;  // all drawn, or the file was closed
      fill(b);
      setTimeout(next, 16);
    };
    setTimeout(next, 16);
    return box;
  }

  /* The whole file, as it is on the computer, into the phone's share menu (Save to Files, Photos). */
  const saveFile = (path) => shareFile(short(path), () => wholeFile(path, "", 300000));

  /* A chat as a document, into the same menu. */
  function saveChat() {
    const title = (P.chat || {}).title || "Chat", chat = P.chatId;
    const get = (kind, steps = "") => shareFile(`${title.replace(/[\\/:*?"<>|\s]+/g, " ").trim().slice(0, 80)}.${kind}`,
      () => call("GET", `/api/codoh/raw?${q({ export: kind, steps, chat })}`, undefined, { raw: true, timeout: 300000 }));
    choose("Save or share this chat", [
      { label: "Web page", line: "With its pictures; opens anywhere, prints well", icon: "file", run: () => get("html") },
      { label: "Web page with the steps", line: "Also the commands, changes and what came back", icon: "term", run: () => get("html", "1") },
      { label: "Markdown", line: "Plain text for notes and other AIs", icon: "file", run: () => get("md") },
    ]).box.append(el("p", { class: "pc-muted" }, "Look through it before you share it: it has everything that was said."));
  }

  async function shareFile(name, get) {
    const slow = setTimeout(() => toast("Getting it from your computer…"), 800);
    let file;
    try {
      const blob = await get();
      file = new File([blob], name, { type: blob.type });
    } catch (e) { return toast(e.shown ? e.message : "Couldn't save it."); } finally { clearTimeout(slow); }
    if (!navigator.canShare || !navigator.canShare({ files: [file] })) {
      const link = URL.createObjectURL(file);
      const a = el("a", { href: link, download: name });
      document.body.append(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(link), 60000);
      return;
    }
    const share = (again) => navigator.share({ files: [file] }).catch((e) => {
      if (e.name === "AbortError") return;  // closed without choosing
      // it took a while to get, and a phone only opens this menu right after a tap
      if (again) toast("Couldn't save it."); else choose(name, [{ label: "Save or share", line: "It's here now", icon: "save", run: () => share(true) }]);
    });
    share(false);
  }

  /* ---------- History ---------- */

  async function drawHistory(more = false) {
    const pane = document.getElementById("pc-pane-history");
    if (!pane) return;
    if (!more) P.hist = { commits: [], more: false, search: (P.hist && P.hist.search) || "" };
    const h = P.hist;
    if (more && h.loading) return;  // tapped twice: the same commits came twice
    const now = latest("history");
    h.loading = true;
    if (!more) {
      const search = el("input", { class: "pc-search", type: "search", placeholder: "Search message, author or hash", value: h.search, "aria-label": "Search commits" });
      let timer = null;
      search.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => { P.hist.search = search.value.trim(); drawHistory(); }, 300); });
      const rbar = repoBar(() => drawHistory());
      pane.replaceChildren(rbar ? el("div", { class: "pc-pane-hist-bar", id: "pc-hist-repo" }, rbar) : el("div", { id: "pc-hist-repo", hidden: true }),
        el("label", { class: "pc-searchbar" }, icon("search"), search), el("div", { class: "pc-scroll pc-hist", id: "pc-hist" }, skeleton(10)));
    }
    const known = (more || h.search) && (P.repos || []).length;  // its repositories: no need to look for them again
    let r;
    try { r = await call("GET", `/api/codoh/log?${q({ folder: P.chat.folder, repo: P.repo || "", skip: h.commits.length, limit: 60, search: h.search, ...(known ? { known: 1 } : {}) })}`); } catch (e) { r = null; }
    h.loading = false;
    const list = document.getElementById("pc-hist");
    if (!list || !now()) return;
    if (r && Array.isArray(r.repos)) P.repos = r.repos;
    if (r && typeof r.active_repo === "string") P.repo = r.active_repo;
    const slot = document.getElementById("pc-hist-repo");
    if (slot) {
      const rbar = repoBar(() => drawHistory());
      slot.hidden = !rbar;
      slot.className = rbar ? "pc-pane-hist-bar" : "";
      slot.replaceChildren(...(rbar ? [rbar] : []));
    }
    if (!r || !r.ok) return list.replaceChildren(empty((r && r.error) || "No history here (not a git repository?)."));
    h.commits.push(...(r.commits || []));
    h.more = r.more;
    const lanes = Math.min(LANES, Math.max(1, r.width || 1));
    list.replaceChildren(...(h.commits.length ? h.commits.map((c) => commitRow(c, lanes)) : [empty("No commits yet.")]),
      h.more ? el("button", { class: "pc-b pc-more", type: "button", onclick: () => drawHistory(true) }, "Older commits") : null);
  }

  const fold = (pairs) => {
    const seen = new Set(), out = [];
    for (const [lane, colour] of pairs || []) { const l = Math.min(lane, LANES - 1); if (!seen.has(l)) { seen.add(l); out.push([l, colour]); } }
    return out;
  };

  function commitRow(c, lanes) {
    const g = c.graph || { lane: 0, colour: 0 };
    const row = { lane: Math.min(g.lane, LANES - 1), through: fold(g.through), up: fold(g.up), down: fold(g.down) };
    const w = GG ? GG.width(lanes) : 20;
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("width", w); svg.setAttribute("height", 44); svg.setAttribute("class", "pc-graph");
    if (GG) for (const p of GG.paths(row, 44)) { const path = document.createElementNS(ns, "path"); path.setAttribute("d", p.d); path.setAttribute("class", `ln c${p.colour % 8}`); svg.append(path); }
    const dotNode = document.createElementNS(ns, "circle");
    dotNode.setAttribute("cx", GG ? GG.x(row.lane) : 9); dotNode.setAttribute("cy", 22); dotNode.setAttribute("r", c.head ? 5 : 4);
    dotNode.setAttribute("class", `dot c${g.colour % 8}${c.head ? " head" : ""}`);
    svg.append(dotNode);
    const refs = (c.refs || []).slice(0, 3).map((r) => el("span", { class: `pc-ref ${r.kind || ""}` }, r.name || r));
    return el("button", { class: "pc-commit-row", type: "button", onclick: () => openCommit(c) }, svg,
      el("span", { class: "pc-commit-main" }, el("b", {}, ...refs, c.subject), el("small", {}, `${c.author || ""} · ${ago(c.time)} · ${c.short || String(c.hash).slice(0, 7)}${c.unpushed ? " · ↑" : ""}`)));
  }

  async function openCommit(c) {
    const body = el("div", { class: "pc-scroll pc-commitview" }, skeleton(8));
    push({ node: el("section", { class: "pc-sub" }, header({ title: c.subject, sub: `${c.short || String(c.hash).slice(0, 7)} · ${c.author || ""}` }), body) });
    let r;
    try { r = await call("GET", `/api/codoh/show?${q({ folder: P.chat.folder, repo: P.repo || "", commit: c.hash })}`); } catch (e) { r = null; }
    if (!r || !r.ok) return body.replaceChildren(empty((r && r.error) || "Couldn't read that commit."));
    body.replaceChildren(
      el("div", { class: "pc-card" }, el("pre", { class: "pc-message" }, r.message || c.subject),
        el("small", { class: "pc-muted" }, `${r.author || c.author} · ${new Date((r.time || c.time) * 1000).toLocaleString()}`),
        el("div", { class: "pc-row" }, el("button", { class: "pc-b small", type: "button", onclick: () => copyText(r.hash) }, icon("copy"), "Copy hash"),
          el("button", { class: "pc-b small", type: "button", onclick: () => { pop(); showTab("chat"); const box = document.getElementById("pc-input"); if (box) { box.value = `${box.value.trimEnd()}${box.value.trim() ? " " : ""}commit ${r.short || r.hash.slice(0, 7)} `; box.dispatchEvent(new Event("input")); box.focus(); } } }, icon("at"), "Ask about it"))),
      el("h4", { class: "pc-section" }, plural((r.files || []).length, "file")),
      ...(r.files || []).map((f) => el("button", { class: "pc-file", type: "button", onclick: () => commitFile(r, f) },
        el("span", { class: `pc-st s-${(f.state || "M")[0]}` }, (f.state || "M")[0]), el("span", { class: "pc-file-main" }, el("b", {}, short(f.path)), el("small", {}, f.path)),
        el("small", { class: "pc-plusminus" }, `+${f.added || 0} −${f.removed || 0}`))));
  }

  async function commitFile(commit, f) {
    const body = el("div", { class: "pc-scroll pc-diffview" }, skeleton(8));
    push({ node: el("section", { class: "pc-sub" }, header({ title: short(f.path), sub: `${commit.short || commit.hash.slice(0, 7)} · ${f.path}` }), body) });
    body.replaceChildren(...await changeNodes(f.path, { commit: commit.hash }));
  }

  /* ---------- Terminal (gated by phone_terminal) ---------- */

  async function drawTerminal() {
    const pane = document.getElementById("pc-pane-terminal");
    if (!pane) return;
    const now = latest("terminal");
    let r;
    try { r = await call("GET", `/api/codoh/term/list?${q({ id: P.chatId })}`); } catch (error) {
      if (!now()) return;
      if (error.status === 403) {
        return pane.replaceChildren(el("div", { class: "pc-start" }, icon("term"), el("b", {}, "The terminal is off on the phone"),
          el("small", {}, error.message || "Turn on “Allow terminal from phone” in Settings → Phone App on your computer.")));
      }
      return pane.replaceChildren(empty("Can't reach Codoh right now."));
    }
    if (!now()) return;
    const tabs = (r && r.terminals) || [];
    if (!P.term.id || !tabs.some((t) => t.id === P.term.id)) P.term.id = r && r.active_id || (tabs[0] || {}).id || "";
    P.term.since = 0;
    const out = el("div", { class: "pc-term-out", id: "pc-term-out" });
    const input = el("input", { class: "pc-term-in", type: "text", placeholder: "Run a command here", autocapitalize: "off", autocorrect: "off", spellcheck: "false", "aria-label": "Command" });
    const recent = store.get("recentCommands", []);
    const run = async (command) => {
      command = command.trim();
      if (!command) return;
      input.value = "";
      const r = await tryCall("POST", "/api/codoh/term", { id: P.chatId, op: "run", term: P.term.id, command });
      if (r && r.closed) {  // exit: the next one, or back to the chat
        P.term.id = r.active_id || "";
        return P.term.id ? drawTerminal() : showTab("chat");
      }
      store.set("recentCommands", [command, ...store.get("recentCommands", []).filter((c) => c !== command)].slice(0, 8));
      termPoll();
    };
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") run(input.value); });
    pane.replaceChildren(
      el("div", { class: "pc-term-tabs" }, ...tabs.map((t) => el("button", { class: `pc-chip small${t.id === P.term.id ? " on" : ""}`, type: "button", onclick: () => { P.term.id = t.id; drawTerminal(); } }, icon("term"), t.name || "Terminal")),
        el("button", { class: "pc-btn", type: "button", "aria-label": "New terminal", onclick: async () => { const n = await tryCall("POST", "/api/codoh/term", { id: P.chatId, op: "new" }); if (n && n.ok) { P.term.id = n.id || (n.terminal || {}).id || ""; drawTerminal(); } } }, icon("plus"))),
      out,
      recent.length ? el("div", { class: "pc-chips pc-recent" }, recent.map((c) => el("button", { class: "pc-chip small mono", type: "button", onclick: () => run(c) }, c))) : null,
      el("div", { class: "pc-term-bar" }, el("span", { class: "pc-prompt-sign" }, "›"), input,
        el("button", { class: "pc-b small", type: "button", onclick: () => tryCall("POST", "/api/codoh/term", { id: P.chatId, op: "stop", term: P.term.id }) }, "Stop"),
        el("button", { class: "pc-b small", type: "button", onclick: async () => { await tryCall("POST", "/api/codoh/term", { id: P.chatId, op: "clear", term: P.term.id }); P.term.since = 0; out.replaceChildren(); termPoll(); } }, "Clear")));
    termPoll();
  }

  /* One look at a time, and the next a moment after it: on a slow network two at once wrote the
     same lines twice, and a late one wrote into another terminal. */
  async function termPoll() {
    clearTimeout(P.term.timer);
    const out = document.getElementById("pc-term-out");
    if (!out) return;
    const turn = P.term.turn = (P.term.turn || 0) + 1;
    let r = null;
    try { r = await call("GET", `/api/codoh/term/poll?${q({ id: P.chatId, term: P.term.id, since: P.term.since })}`); } catch (e) { /* the next look tries again */ }
    if (turn !== P.term.turn || !out.isConnected) return;
    if (P.tab === "terminal" && P.open) P.term.timer = setTimeout(termPoll, DEMO ? 2000 : 700);
    if (!r || !r.ok) return;
    if (r.reset) { out.replaceChildren(); P.term.since = 0; }
    const end = out.scrollHeight - out.scrollTop - out.clientHeight < 40;
    for (const line of r.lines || []) { out.append(el("div", { class: `pc-tl ${line.kind || ""}` }, line.text)); P.term.since = Math.max(P.term.since, line.n || 0); }
    if (!out.children.length) out.append(el("div", { class: "pc-tl dim" }, `${r.cwd || ""} · ready`));
    if (end) out.scrollTop = out.scrollHeight;
  }

  function event(e) {
    if (tellOnCall && e.text) tellOnCall(e.text);
    if (P.open && P.chatId === e.chat) return;
    P.pulse = "";
    if (P.home) {
      const c = (P.home.chats || []).find((x) => x.id === e.chat);
      if (c) c.waiting = true;
      drawHome();
    }
    if (e.text && !tellOnCall) toast(e.text);
  }

  /* This phone isn't paired any more: nothing of the chats stays on it. */
  function forget() {
    close();
    P.home = null;
    for (const k of store.keys()) if (/^(home|seen|drafts|chat\..*)$/.test(k)) store.drop(k);
  }

  /* What a newer page mustn't end: dictating, a call, something open over the chat, a message or a
     file on its way. */
  const busy = () => Boolean((P.mic && P.mic.hears()) || callOn || P.sending.length || P.adding || document.querySelector(".pc-sheet-back"));

  /* Before a newer page comes in: what's typed is kept, and the chat that's open is said. */
  function leave() {
    keepDraft();
    if (P.seenTimer) keepSeen();
    return P.chatId;
  }

  /* Back in the app after a while: what the phone was waiting for may never come (it slept, or
     changed networks), so it asks again, at once. */
  function again() {
    if (!P.open) return;
    if (P.chatId) chatLoop();
    else homeLoop();
  }

  /* Is what's shown still so? Asked without waiting; fails when the computer doesn't answer in
     `ms`. News here means the one that waits for it is stuck: it's asked again. */
  async function look(ms) {
    if (!P.open) return;
    const id = P.chatId, gen = P.chatGen, rev = P.rev;
    if (id) {
      if (!P.mark) return;  // it's still opening
      const data = await call("GET", `/api/codoh/chat?${q({ id, since: rev, lean: 1 })}`, undefined, { timeout: ms });
      if (gen === P.chatGen && id === P.chatId && data.ok && rev === P.rev && data.mark !== P.mark) { apply(data); chatLoop(); }
    } else {
      const was = P.pulse;
      const data = await call("GET", "/api/codoh", undefined, { timeout: ms });
      if (!P.chatId && data.ok && was === P.pulse && data.pulse !== was) homeLoop();
    }
  }

  return { open, close, forget, event, busy, leave, again, look, layers, isOpen: () => P.open };
})();
