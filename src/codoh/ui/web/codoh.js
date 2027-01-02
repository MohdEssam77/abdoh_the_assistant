/* Codoh: the coding assistant page. Open a folder, chat about the code with coding agents
   (Claude Code, ...) on your plans; Codoh reads, changes and runs things there, and asks first.
   Any model of any connected account can answer: pick it, or start a message with @ and its
   name. The logic lives in Python (codoh/engine); this draws it and polls for what changed. */
"use strict";

(() => {
  // The programs that work (an item's `by.agent`), and whose plan pays (`by.account`).
  const AGENT = { claude: "Claude Code", codex: "Codex", antigravity: "Antigravity", opencode: "OpenCode", custom: "Your own agent", chatgpt: "ChatGPT" };  // chatgpt: older chats' answers
  // A plan's agent while it's being set up (accounts.chatgpt.setup, accounts.gemini.setup)
  const SETUP_BUSY = ["checking", "downloading", "installing", "signing_in"];
  // Setting up the agent of a plan that isn't Claude's: its API calls, and what the start page offers
  const SETUPS = {
    chatgpt: { call: "codex_setup", offer: {
      missing: ["Set up", "Codex, OpenAI's coding agent, runs these chats: a one-time download of about 200 MB."],
      signed_out: ["Sign in", "Sign Codex in with your ChatGPT account."],
      failed: ["Try again", "Setting Codex up didn't work."] } },
    gemini: { call: "gemini_setup", offer: {
      missing: ["Set up", "Antigravity, Google's coding agent, runs these on your Gemini plan."],
      signed_out: ["Sign in", "Sign Antigravity in with your Google account."],
      failed: ["Try again", "Setting Antigravity up didn't work."] } },
  };
  const ACCOUNT = { claude: "Claude", chatgpt: "ChatGPT", gemini: "Gemini", openrouter: "OpenRouter", custom: "Your own agents" };
  /* A chat, an item's `by` or a model; an agent you added yourself has its own name. */
  const agentName = (who) => ((who || {}).agent === "custom" && (who.agent_name || who.name)) || AGENT[(who || {}).agent] || "Codoh";
  const MODES = [
    ["ask", "Ask first", "Reads freely; asks before every change and command.", "shield"],
    ["auto_edit", "Auto-edit", "Changes files without asking; still asks before commands.", "pencil"],
    ["plan", "Plan only", "Changes nothing: reads, then proposes a plan.", "map"],
    ["full", "Full access", "Changes files and runs commands without asking.", "bolt"],
  ];
  const modes = () => MODES.filter(([id]) => id !== "full" || !((C.state || {}).forbidden || []).includes("full"));  // a rule here may be against it
  const EFFORTS = [["", "Auto"], ["low", "Low"], ["medium", "Medium"], ["high", "High"], ["max", "Max"]];
  const SUGGESTIONS = [
    "Explain how this project is organized",
    "Find and fix a bug in the main code",
    "Write tests for the most important module",
    "Review my uncommitted changes",
    "Add a README that explains how to run it",
  ];
  const GENERAL = [  // a chat without a project
    "Explain something to me in simple words",
    "Write a short text for me",
    "Compare two options and say which is better",
    "Make a small tool that runs in my browser",
    "Help me plan my week",
  ];
  const DOING = { read: "Read", search: "Searched", list: "Listed", edit: "Edited", write: "Wrote", command: "Ran", web: "Looked up", task: "Delegated", todo: "Planned", other: "Used" };
  const RUNNING = { read: "Reading", search: "Searching", list: "Listing", edit: "Editing", write: "Writing", command: "Running", web: "Looking up", task: "Delegating", todo: "Planning", other: "Using" };
  const ICONS = {
    codoh: '<path d="M6.3 3.6A2.2 2.2 0 0 0 4.1 5.8V9.7A2.3 2.3 0 0 1 1.8 12a2.3 2.3 0 0 1 2.3 2.3v3.9a2.2 2.2 0 0 0 2.2 2.2"/><path d="M17.7 3.6a2.2 2.2 0 0 1 2.2 2.2V9.7a2.3 2.3 0 0 0 2.3 2.3 2.3 2.3 0 0 0-2.3 2.3v3.9a2.2 2.2 0 0 1-2.2 2.2"/><path class="wave" d="M7.4 12q2.3-4.2 4.6 0t4.6 0"/>',
    volume: '<path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="M16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12"/>',
    mute: '<path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="m22 9-6 6M16 9l6 6"/>',
    pin: '<path d="M9 4h6l-1 6 3 3H7l3-3-1-6zM12 13v7"/>',
    arrange: '<path d="M4 6h8M4 12h8M4 18h8"/><path d="m15 8 3-3 3 3M18 5v14M15 16l3 3 3-3"/>',
    sliders: '<path d="M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1"/><circle cx="15" cy="6" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="17" cy="18" r="2"/>',
    phone: '<rect x="6" y="2.5" width="12" height="19" rx="2.5"/><path d="M11 18.5h2"/>',
    link: '<path d="M10 14a4 4 0 0 0 5.7 0l3.1-3.1a4 4 0 0 0-5.7-5.7L12 6.3"/><path d="M14 10a4 4 0 0 0-5.7 0l-3.1 3.1a4 4 0 0 0 5.7 5.7l1.1-1.1"/>',
    palette: '<path d="M12 3a9 9 0 1 0 0 18c1.4 0 2-1 1.6-2.1-.5-1.4.3-2.6 1.8-2.6H18a3 3 0 0 0 3-3C21 7.5 17 3 12 3z"/><path d="M7.5 12h.01M9.5 8h.01M14 7.2h.01M17.2 10h.01" stroke-width="2.6"/>',
    wand: '<path d="M4 20 15 9M13.5 7.5l3 3"/><path d="M18 3v4M16 5h4M20 12v3M18.5 13.5h3M9 3v3M7.5 4.5h3"/>',
    sparkle: '<path d="M12 3.5l1.9 5.1 5.1 1.9-5.1 1.9L12 17.5l-1.9-5.1-5.1-1.9 5.1-1.9z"/><path d="M19 15.5v4M17 17.5h4"/>',
    wrench: '<path d="M14.7 6.3a4 4 0 0 0-5.2 5.2L3.6 17.4a2.1 2.1 0 0 0 3 3l5.9-5.9a4 4 0 0 0 5.2-5.2l-2.5 2.5-2.9-.6-.6-2.9z"/>',
    minus: '<path d="M5 12h14"/>',
    clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    bubble: '<path d="M5 5.5h14a1.5 1.5 0 0 1 1.5 1.5v8a1.5 1.5 0 0 1-1.5 1.5H10l-4 3.5v-3.5H5A1.5 1.5 0 0 1 3.5 15V7A1.5 1.5 0 0 1 5 5.5z"/>',
    grip: '<path d="M9 6h.01M15 6h.01M9 12h.01M15 12h.01M9 18h.01M15 18h.01" stroke-width="3"/>',
    undo: '<path d="M9 14 4 9l5-5"/><path d="M4 9h11a5 5 0 0 1 0 10h-3"/>',
    seen: '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>',
    unseen: '<path d="M3 3l18 18M10.6 6.1A9.8 9.8 0 0 1 12 6c5 0 8.5 4 9.5 6a14 14 0 0 1-2.7 3.5M6.5 7.6A14.5 14.5 0 0 0 2.5 12c1 2 4.5 6 9.5 6 1.6 0 3-.4 4.3-1M9.9 9.9a3 3 0 0 0 4.2 4.2"/>',
    box: '<path d="M3 8l9-5 9 5v8l-9 5-9-5z"/><path d="M3 8l9 5 9-5M12 13v8"/>',
    warn: '<path d="M12 3 2 20h20L12 3z"/><path d="M12 10v4M12 17h.01"/>',
    folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    play: '<path d="M7.5 5v14l11-7z"/>',
    branch: '<circle cx="6" cy="5" r="2.2"/><circle cx="6" cy="19" r="2.2"/><circle cx="18" cy="7" r="2.2"/><path d="M6 7.2v9.6M18 9.2c0 4-6 3-11 7"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    send: '<path d="M12 19V5M5 12l7-7 7 7"/>',
    stop: '<rect x="7" y="7" width="10" height="10" rx="2" fill="currentColor"/>',
    shield: '<path d="M12 3 4.5 6v6c0 4.5 3.2 7.7 7.5 9 4.3-1.3 7.5-4.5 7.5-9V6L12 3z"/>',
    pencil: '<path d="M4 20h4L19 9l-4-4L4 16v4z"/><path d="m14 6 4 4"/>',
    map: '<path d="M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2z"/><path d="M9 4v14M15 6v14"/>',
    bolt: '<path d="M13 2 4 14h7l-1 8 9-12h-7l1-8z"/>',
    gauge: '<path d="M4 15a8 8 0 1 1 16 0"/><path d="m12 15 4-5"/>',
    read: '<path d="M4 4h6a2 2 0 0 1 2 2v14a2 2 0 0 0-2-2H4zM20 4h-6a2 2 0 0 0-2 2v14a2 2 0 0 1 2-2h6z"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    list: '<path d="M8 6h13M8 12h13M8 18h13M3.5 6h.01M3.5 12h.01M3.5 18h.01"/>',
    edit: '<path d="M4 20h4L19 9l-4-4L4 16v4z"/>',
    write: '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6M12 12v6M9 15h6"/>',
    command: '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="m7 9 3 3-3 3M12.5 15H17"/>',
    web: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
    task: '<circle cx="12" cy="8" r="3.5"/><path d="M5 20a7 7 0 0 1 14 0"/>',
    agents: '<circle cx="6" cy="5.5" r="2.3"/><circle cx="17.5" cy="11.5" r="2.3"/><circle cx="17.5" cy="18.5" r="2.3"/><path d="M6 7.8V16.5a2 2 0 0 0 2 2h7.2M6 11.5h9.2"/>',
    todo: '<path d="M9 6h11M9 12h11M9 18h11"/><path d="m3.5 6 1 1 2-2M3.5 12l1 1 2-2M3.5 18l1 1 2-2"/>',
    other: '<circle cx="12" cy="12" r="9"/><path d="M12 8v5M12 16h.01"/>',
    check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    x: '<path d="M6 6l12 12M18 6 6 18"/>',
    chev: '<path d="m9 6 6 6-6 6"/>',
    coins: '<ellipse cx="9" cy="6.5" rx="6" ry="3"/><path d="M3 6.5v5c0 1.7 2.7 3 6 3s6-1.3 6-3v-5"/><path d="M9 14.500v3c0 1.700 2.700 3 6 3s6-1.300 6-3v-5c0-1.400-1.700-2.500-4-2.900"/>',
    down: '<path d="m6 9 6 6 6-6"/>',
    copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
    dots: '<circle cx="5" cy="12" r="1.4" fill="currentColor"/><circle cx="12" cy="12" r="1.4" fill="currentColor"/><circle cx="19" cy="12" r="1.4" fill="currentColor"/>',
    code: '<path d="m8 7-5 5 5 5M16 7l5 5-5 5"/>',
    note: '<path d="M12 3v3M12 18v3M3 12h3M18 12h3"/><circle cx="12" cy="12" r="3"/>',
    alert: '<path d="M12 3 2 20h20L12 3z"/><path d="M12 10v4M12 17h.01"/>',
    diff: '<path d="M6 3v12M3 9h6M15 15h6M18 3v18"/>',
    refresh: '<path d="M20 11a8 8 0 1 0-2.3 5.7M20 5v6h-6"/>',
    side: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/>',
    ask: '<path d="M21 12a8.5 8.5 0 0 1-12.6 7.4L3 21l1.6-5.4A8.5 8.5 0 1 1 21 12z"/><path d="M9.6 9.5a2.5 2.5 0 0 1 4.8 1c0 1.7-2.4 2-2.4 3.4M12 17h.01"/>',
    file: '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6"/>',
    image: '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><circle cx="9" cy="10" r="1.8"/><path d="m20.5 16-5-5-8.5 8.5"/>',
    external: '<path d="M14 4h6v6M20 4l-9 9"/><path d="M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4"/>',
    quote: '<path d="M7 7h4v4c0 3-1.5 5-4 6M14 7h4v4c0 3-1.5 5-4 6"/>',
    steps: '<path d="M8 6h12M8 12h12M8 18h12"/><circle cx="4" cy="6" r="1"/><circle cx="4" cy="12" r="1"/><circle cx="4" cy="18" r="1"/>',
    smile: '<circle cx="12" cy="12" r="9"/><path d="M8.5 14a4.2 4.2 0 0 0 7 0M9 9.5h.01M15 9.5h.01"/>',
    bookmark: '<path d="M6 4h12v17l-6-4.5L6 21z"/>',
    trash: '<path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14"/>',
    call: '<path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2z"/>',
    monitor: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
    cloud: '<path d="M7 18a4 4 0 0 1-.5-7.97A6 6 0 0 1 18 9a4.5 4.5 0 0 1-.5 9z"/>',
    mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3M8 21h8"/>',
    clip: '<path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48"/>',
    columns: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M12 4v16"/>',
    swap: '<path d="M7 7h13M16 3l4 4-4 4M17 17H4M8 13l-4 4 4 4"/>',
    tabs: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 10h18M9 5v5"/>',
    hide: '<path d="m11 17-5-5 5-5M18 17l-5-5 5-5"/>',
    expand: '<path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7"/>',
    shrink: '<path d="M4 14h6v6M20 10h-6V4M14 10l7-7M3 21l7-7"/>',
    // where the terminal is: a card on the page, or docked
    termSmall: '<rect x="3" y="4" width="18" height="16" rx="2"/><rect x="12" y="12.5" width="6.5" height="5" rx="1" fill="currentColor" stroke="none"/>',
    termWide: '<rect x="3" y="4" width="18" height="16" rx="2"/><rect x="5.5" y="12.5" width="13" height="5" rx="1" fill="currentColor" stroke="none"/>',
    termTall: '<rect x="3" y="4" width="18" height="16" rx="2"/><rect x="12.5" y="6.5" width="6" height="11" rx="1" fill="currentColor" stroke="none"/>',
    termLarge: '<rect x="3" y="4" width="18" height="16" rx="2"/><rect x="5.5" y="6.5" width="13" height="11" rx="1" fill="currentColor" stroke="none"/>',
    termDock: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 14h18"/>',
  };
  let logoSeq = 0;
  const codohSvg = (w = 2.6) => {
    const id = ++logoSeq;
    return `<svg viewBox="0 0 24 24" fill="none" stroke-linecap="round" stroke-linejoin="round" stroke-width="${w}"><defs><linearGradient id="cb${id}" x1="2" y1="3" x2="22" y2="21" gradientUnits="userSpaceOnUse"><stop offset="0%" stop-color="#7a66fa"/><stop offset="52%" stop-color="#4f46e5"/><stop offset="100%" stop-color="#246bf0"/></linearGradient><linearGradient id="cw${id}" x1="7" y1="12" x2="17" y2="12" gradientUnits="userSpaceOnUse"><stop offset="0%" stop-color="#5c9eff"/><stop offset="50%" stop-color="#2ec7f5"/><stop offset="100%" stop-color="#1abdc7"/></linearGradient></defs><path stroke="url(#cb${id})" d="M6.3 3.6A2.2 2.2 0 0 0 4.1 5.8V9.7A2.3 2.3 0 0 1 1.8 12a2.3 2.3 0 0 1 2.3 2.3v3.9a2.2 2.2 0 0 0 2.2 2.2"/><path stroke="url(#cb${id})" d="M17.7 3.6a2.2 2.2 0 0 1 2.2 2.2V9.7a2.3 2.3 0 0 0 2.3 2.3 2.3 2.3 0 0 0-2.3 2.3v3.9a2.2 2.2 0 0 1-2.2 2.2"/><path class="wave" stroke="url(#cw${id})" stroke-width="2.7" d="M7.4 12q2.3-4.2 4.6 0t4.6 0"/></svg>`;
  };
  /* The logo's braces, big, around the words of an empty page, with its wave under them. */
  const inBraces = (title) => {
    const id = ++logoSeq;
    const side = (cls, d) => el("span", { class: `cx-brace ${cls}`, "aria-hidden": "true", html: `<svg viewBox="0 0 7 20" fill="none" stroke-linecap="round" stroke-linejoin="round"><defs><linearGradient id="br${id}${cls}" x1="0" y1="0" x2="${cls === "open" ? 3 : 7}" y2="20" gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="${cls === "open" ? "#8f7dff" : "#5a49ee"}"/><stop offset="1" stop-color="${cls === "open" ? "#5a49ee" : "#2a78f5"}"/></linearGradient></defs><path stroke="url(#br${id}${cls})" d="${d}"/></svg>` });
    return el("div", { class: "cx-in-braces" },
      side("open", "M5.9 1.6A2.2 2.2 0 0 0 3.7 3.8V7.7A2.3 2.3 0 0 1 1.4 10a2.3 2.3 0 0 1 2.3 2.3v3.9a2.2 2.2 0 0 0 2.2 2.2"),
      el("div", { class: "cx-brace-in" }, title,
        el("span", { class: "cx-wave", "aria-hidden": "true", html: `<svg viewBox="0 0 184 14" fill="none" stroke-linecap="round"><defs><linearGradient id="bw${id}" x1="0" y1="0" x2="184" y2="0" gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="#5c9eff"/><stop offset=".5" stop-color="#2ec7f5"/><stop offset="1" stop-color="#1abdc7"/></linearGradient></defs><path pathLength="1" stroke="url(#bw${id})" d="M4 7q11-10 22 0t22 0t22 0t22 0t22 0t22 0t22 0t22 0"/></svg>` })),
      side("shut", "M1.1 1.6a2.2 2.2 0 0 1 2.2 2.2V7.7a2.3 2.3 0 0 0 2.3 2.3 2.3 2.3 0 0 0-2.3 2.3v3.9a2.2 2.2 0 0 1-2.2 2.2"));
  };
  const icon = (name, cls = "") => el("span", { class: `cx-ico ${cls}`.trim(), html: name === "codoh" ? codohSvg() : `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICONS[name] || ICONS.other}</svg>` });

  const SIDE_W = 268, INSP_W = 480, CHAT_MIN = 380, NARROW = "(max-width: 1100px)";
  const CL = window.CodohLayout;
  const C = {
    state: null, models: null, modelsKey: "", chatId: PANE || store("abdoh.codoh.chat") || "", chat: null, pv: null, pvChat: "", pvData: new Map(), pvLoading: new Set(),
    rev: 0, nodes: new Map(), items: new Map(), order: [], at: new Map(), above: 0, boxes: new Map(), sending: [], running: false, status: "", began: 0, mark: "", asked: 0,
    timer: null, visible: false, git: {}, gitStamps: {}, gitLooked: {}, gitForce: false, changesOpen: false, inspectorTab: "files", sideOpen: false, filter: "",
    renderAt: new Map(), menu: null, openSteps: new Set(), closedSteps: new Set(), scrollPos: new Map(),
    openGroups: new Set(), closedGroups: new Set(), unsent: new Set(), reply: null, tidies: new Set(),
    lost: false, treeFolder: "", treeOpen: new Set(), treeCache: new Map(), treeFilter: "", treeText: false, treeResults: null,
    changesFolder: "", repos: [], activeRepo: "", repoTreeClosed: new Set(), reposCollapsed: false,
    preview: null,
    termOpen: !PANE && store("abdoh.codoh.termOpen") === "1", termHeight: Number(store("abdoh.codoh.termH")) || 210,
    termEl: null, termCard: savedCard(), termRoom: null,
    termChat: "", termTabs: [], termActiveId: "", termBuffers: new Map(), termTimer: null, runUrls: {}, runOffer: new Map(),
    termSeq: 0, termRunning: false, termCwd: "", termCwdFull: "",
    termHistory: [], termHistIdx: -1, termLines: [],
    attachments: [], queueTarget: null, route: "auto", paused: false, dictating: false, dictateStart: 0, dictateTimer: null,
    stageView: store("abdoh.codoh.stageView") || "split", stageTab: new Map(),
    // the panes' sizes and the chats list's state (story 234)
    sideW: Number(store("abdoh.codoh.sideW")) || SIDE_W, inspW: Number(store("abdoh.codoh.inspW")) || INSP_W,
    sideHidden: store("abdoh.codoh.sideHidden") === "1", inspMax: false,
  };

  /* ---------- this page as the chat beside the window's own (beside.js) ---------- */

  /* What only the main chat has (the side panel, the terminal): true when it's done over there. */
  const inMain = (name, ...args) => Boolean(UP) && (UP.CodohBeside.inMain(name, args), true);

  /* Which chat opens at the start is the main one's to say. */
  const keepChat = (id) => { if (!UP) store("abdoh.codoh.chat", id); };

  /* The chats and folders, new: this page's, or the one's around it (one question for both). */
  const askState = () => (UP ? UP.Codoh.refresh().then(() => UP.Codoh.known().state) : call("codoh_state"));

  /* Codoh knows which chats are on screen, and which of them you use: "this chat". */
  let told = "";
  function tellShown() {
    if (UP) { UP.Codoh.tellShown(); return; }
    const now = window.CodohBeside ? window.CodohBeside.shown(C.chatId) : [[C.chatId].filter(Boolean), C.chatId];
    if (JSON.stringify(now) === told) return;
    told = JSON.stringify(now);
    call("codoh_showing", ...now);
  }

  /* A chat opens in the one you use; one that's on screen already is only gone to. */
  const pageFor = (id) => { const two = (UP || window).CodohBeside; return two ? two.pageFor(id) : window.Codoh; };
  const go = (id) => pageFor(id).show(id);

  /* "Open beside this one", and Ctrl+click. */
  function openBeside(chat) {
    if (chat.offline) { toast(`${CM.nameOf(CM.idOf(chat.id))} can't be reached. Is it on, with Codoh open?`, true); return; }
    if (C.chatId === chat.id) return;
    if (!C.chat) { openChat(chat.id); return; }
    need("beside.js").then(() => { window.CodohBeside.open(chat.id); drawList(); });
  }

  /* ---------- small things ---------- */

  /* Where the terminal was: one of TERM_SIZES, or a place and size of your own. */
  function savedCard() {
    try { return { size: "small", ...JSON.parse(store("abdoh.codoh.termCard") || "{}") }; } catch (e) { return { size: "small" }; }
  }

  function ago(epoch) {
    const s = Math.max(0, Date.now() / 1000 - epoch);
    if (s < 60) return "now";
    if (s < 3600) return `${Math.floor(s / 60)}m`;
    if (s < 86400) return `${Math.floor(s / 3600)}h`;
    return `${Math.floor(s / 86400)}d`;
  }
  /* Your other computers: a chat or folder there has that computer's mark in front (machines.js). */
  const CM = window.CodohMachines;
  const away = () => (C.chat ? CM.idOf(C.chat.id) : "");  // the open chat's computer, "" for this one
  const chatFolder = () => CM.plain((C.chat || {}).folder);
  const projectOf = CM.projectOf;  // where it belongs; `folder` is where it works
  /* "No project": the folder of chats for general things, this computer's own (engine/no_project.py). */
  const isGeneral = (path) => ((C.state || {}).folders || []).some((f) => f.general && f.path === path);
  const general = () => ((C.state || {}).folders || []).find((f) => f.general && !CM.idOf(f.path));
  const short = (path) => CM.plain(path).replace(/^[A-Za-z]:\\Users\\[^\\]+/, "~");
  const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

  async function copy(text, what = "Copied.") {
    try { await navigator.clipboard.writeText(text); toast(what); } catch (e) { toast("Couldn't copy.", true); }
  }

  const groups = () => ((C.models || {}).accounts || []);
  const groupOf = (account) => groups().find((g) => g.account === account) || { models: [] };

  /* A model's name as people say it: "Opus" for {account: "claude", model: "opus"}. */
  function modelName(by) {
    const list = groupOf(by.account).models || [];
    const found = list.find((m) => m.id === by.model || (m.ids || []).includes(by.model));
    if (found) return found.name;
    if (by.agent === "custom") return agentName(by);
    if (!by.model) return by.account === "claude" ? "Default" : (list[0] ? list[0].name : "Automatic");
    return by.model;
  }

  /* ---------- Markdown, safely: text nodes only ---------- */

  const MD = window.AbdohMarkdown;
  const highlight = (code, lang) => MD.highlight(code, lang);

  function codeBlock(code, lang) {
    return el("div", { class: "cx-code" },
      el("div", { class: "cx-code-head" }, el("span", {}, lang || "code"),
        el("button", { class: "cx-icon-btn", title: "Copy", onclick: () => copy(code) }, icon("copy"))),
      el("pre", {}, el("code", {}, highlight(code, lang))));
  }

  /* ---------- short clickable file:line links ---------- */

  const GENERIC_NAMES = new Set(["index.js", "index.ts", "index.tsx", "index.jsx", "index.html", "index.css",
    "__init__.py", "main.py", "app.py", "app.js", "app.ts", "app.tsx", "mod.rs", "lib.rs", "page.tsx", "page.js",
    "layout.tsx", "route.ts", "styles.css", "package.json", "readme.md"]);
  const FILE_EXT_RE = /\.(py|pyw|js|mjs|cjs|jsx|ts|tsx|json|css|scss|less|html|htm|md|mdx|yaml|yml|toml|ini|cfg|env|sh|bash|ps1|bat|cmd|go|rs|java|kt|kts|c|h|cc|cpp|hpp|cs|rb|php|sql|dart|swift|vue|svelte|xml|svg|txt|log|lock|gradle|a?png|jpe?g|jfif|gif|webp|avif|bmp|ico|tiff?|psd|hei[cf])$/i;

  /* %20 as a space; a name with a % of its own stays as it is. */
  function unescaped(text) {
    try { return decodeURIComponent(text); } catch (e) { return text; }
  }

  function toRelPath(raw) {
    let p = String(raw || "").trim().replace(/^['"`]|['"`]$/g, "");
    if (/^file:\/\/\//i.test(p)) p = unescaped(p.slice(8));
    else if (/^file:\/\//i.test(p)) p = unescaped(p.slice(7));
    p = p.replace(/\\/g, "/");
    if (C.chat && C.chat.folder) {
      const root = chatFolder().replace(/\\/g, "/").replace(/\/+$/, "");
      if (p.toLowerCase().startsWith(`${root.toLowerCase()}/`)) p = p.slice(root.length + 1);
    }
    p = p.replace(/^\.\//, "");
    return p;
  }

  /* A file as git names it, for the chat's folder: the repository may begin above it (`top`, in
     git's answer) or in a folder in it. */
  const repoPath = (path, { top = "" } = {}, repo = C.activeRepo) => (repo ? `${repo}/${path}` : MN.fromTop(path, top, chatFolder()));

  function parseFileRef(raw) {
    let s = String(raw || "").trim().replace(/^['"`(]|['"`.,;)]$/g, "");
    if (!s || /^https?:\/\//i.test(s)) return null;
    let line = 0;
    let end = 0;  // the last line of a block (story 262): file.py:12-30, file.py#L12-L30
    const hash = s.match(/#L(\d+)(?:-L?(\d+))?$/i);
    if (hash) { line = Number(hash[1]); end = Number(hash[2] || 0); s = s.slice(0, hash.index); }
    else {
      const col = s.match(/:(\d+)(?::\d+)?(?:\s*[-–]\s*(\d+))?$/);
      if (col) { line = Number(col[1]); end = Number(col[2] || 0); s = s.slice(0, col.index); }
    }
    if (end <= line) end = 0;
    const rel = toRelPath(s);
    if (!rel || rel.endsWith("/") || rel.includes("..")) return null;
    const isAbsInProject = C.chat && C.chat.folder && String(raw).replace(/\\/g, "/").toLowerCase()
      .startsWith(`${chatFolder().replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase()}/`);
    if (!isAbsInProject && !FILE_EXT_RE.test(rel)) return null;
    if (!isAbsInProject && !rel.includes("/") && !line && !/^(README|LICENSE|Makefile|Dockerfile|package\.json|pyproject\.toml|Cargo\.toml)/i.test(rel)) return null;
    return { path: rel, line, end };
  }

  function shortFileLabel(path, line = 0) {
    const rel = toRelPath(path);
    const parts = rel.split("/").filter(Boolean);
    const base = parts[parts.length - 1] || rel;
    const display = parts.length > 1 && GENERIC_NAMES.has(base.toLowerCase()) ? `${parts[parts.length - 2]}/${base}` : base;
    return { display, rel, line: Number(line || 0) };
  }

  /* `exact`: the label is all there is to show (in the terminal, a text stays as it was written). */
  function fileLink(path, line = 0, labelOverride = "", end = 0, exact = false) {
    const info = shortFileLabel(path, line);
    const lines = info.line ? `${info.line}${end > info.line ? `–${end}` : ""}` : "";
    const tip = lines ? `${info.rel}:${lines}` : info.rel;
    const text = labelOverride || info.display;
    const showLine = info.line && !exact && !labelOverride.includes(`:${info.line}`);
    return el(exact ? "a" : "button", {  // (a button's text can't go on in the next line)
      class: "cx-file-link", title: `Open ${tip}`, ...(exact ? { href: "#" } : { type: "button" }),
      onclick: (e) => { e.preventDefault(); e.stopPropagation(); openFilePreview(info.rel, info.line || 1, 300, end); },
    }, text, showLine ? el("span", { class: "cx-line-no" }, `:${lines}`) : null);
  }

  /* `code` that names a file. A text with spaces is a command (`python src/app.py`) unless its
     first word goes into a folder (`docs/My notes.md`), and then nothing of it is left out. */
  function codeRef(text) {
    const t = String(text || "").trim(), spaced = /\s/.test(t);
    if (spaced && (!/^\S*[\\/]/.test(t) || /^\.{1,2}[\\/]/.test(t))) return null;
    const ref = parseFileRef(t);
    return ref && { ...ref, label: spaced ? ref.path : "" };
  }

  const codeText = (text) => {
    const ref = codeRef(text);
    return ref ? fileLink(ref.path, ref.line, ref.label, ref.end) : el("code", { class: "cx-inline" }, text);
  };

  const webLink = (url, label = url) => el("a", { href: "#", title: url, onclick: (e) => { e.preventDefault(); e.stopPropagation(); call("open_link", url); } }, label);

  function linkifyPlain(text, exact = false) {
    const out = document.createDocumentFragment();
    const re = /https?:\/\/[^\s<>"'`]*[^\s<>"'`.,;:!?)\]]|(?:[A-Za-z]:[\\/][^\s"'`<>()[\]]+|(?:[\w.-]+\/)+[\w.-]+\.[A-Za-z0-9]{1,8}(?::\d+(?::\d+)?(?:[-–]\d+)?|#L\d+(?:-L?\d+)?)?|\b[\w.-]+\.(?:py|js|ts|tsx|jsx|css|html|json|md|yaml|yml|toml|go|rs|java|kt|dart|cs|cpp|c|h):\d+(?::\d+)?(?:[-–]\d+)?)/g;
    let at = 0;
    for (const m of text.matchAll(re)) {
      const web = /^https?:/.test(m[0]), ref = web ? null : parseFileRef(m[0]);
      if (!web && !ref) continue;
      if (m.index > at) out.append(text.slice(at, m.index));
      out.append(web ? webLink(m[0]) : fileLink(ref.path, ref.line, exact ? m[0] : "", ref.end, exact));
      at = m.index + m[0].length;
    }
    if (at < text.length) out.append(text.slice(at));
    return out;
  }

  /* An answer's words: the shared inline Markdown (as on the phone), with links to files. */
  const inline = (text) => MD.inline(text, {
    plain: linkifyPlain,
    code: codeText,
    image: (to, alt) => answerPicture(to, alt),
    link: (to, label) => {
      if (/^https?:\/\//i.test(to)) return webLink(to, label);
      const ref = parseFileRef(to);
      return ref ? fileLink(ref.path, ref.line, label && !/[\\/]/.test(label) ? label : "", ref.end) : el("span", {}, label);
    },
  });

  /* A picture an agent put in its answer: small, in a frame as high before it's there as after,
     so nothing jumps; a click opens it in Preview. It's asked for once it's in view. One on the
     web is only a link: loading it would tell its server what's being read here, and an answer can
     be made to say anything. */
  const inView = new IntersectionObserver((seen) => seen.forEach((e) => {
    if (e.isIntersecting) { inView.unobserve(e.target); e.target._load(); }
  }), { rootMargin: "600px", scrollMargin: "600px" });
  function answerPicture(to, alt) {
    if (/^https?:\/\//i.test(to)) return el("a", { href: "#", title: to, onclick: (e) => { e.preventDefault(); call("open_link", to); } }, alt || to);
    let path = to;
    try { path = decodeURIComponent(to); } catch (e) { /* a % in its name */ }
    path = toRelPath(path);
    const kept = keptPictures.findIndex((x) => x._path === path);
    if (kept >= 0) return keptPictures.splice(kept, 1)[0];
    const name = alt || path.split("/").pop(), folder = C.chat ? C.chat.folder : "";
    const video = MN.isVideo(path);
    const pic = video ? el("div", { class: "cx-md-pic video" }) : el("button", { class: "cx-md-pic", type: "button", title: `Open ${path}`, onclick: (e) => { e.stopPropagation(); openFilePreview(path, 1); } });
    const gone = (why) => { pic.classList.add("gone"); pic.replaceChildren(`[${name}: ${why}]`); };
    pic._path = path;
    pic._load = async () => {
      const r = await call("codoh_read_image", folder, path, true);
      if (r && r.ok && video) pic.append(el("video", { src: r.url, controls: true, preload: "metadata", "aria-label": name, onerror: () => gone("it can't be played here") }));
      else if (r && r.ok) pic.append(el("img", { src: r.url, alt: name, draggable: "false", onerror: () => gone("it can't be shown") }));
      else gone((r && r.error) || "not found");
    };
    inView.observe(pic);
    return pic;
  }

  /* More of an answer came: it's written again, with the same nodes for its pictures (new ones would blink). */
  let keptPictures = [];
  function rewrite(body, text) {
    if (boxesReady) ChatBoxes.hold();
    keptPictures = [...body.querySelectorAll(".cx-md-pic")];
    body.replaceChildren(markdown(text));
    keptPictures = [];
  }

  /* A model's Markdown (markdown.js parses it; lists nest and keep their numbers). */
  function markdown(text) {
    const root = el("div", { class: "cx-md" });
    root.append(MD.render(MD.parse(text), {
      inline, code: codeBlock, tableClass: "cx-table", heading: (level) => `h${Math.min(level + 2, 6)}`,
      math: mathBlock,
    }));
    return root;
  }

  /* $$ ... $$: KaTeX (vendored for the board) draws it; without it, the TeX as it is. */
  function mathBlock(tex) {
    const box = el("div", { class: "cx-math" });
    if (window.katex) {
      try { window.katex.render(tex, box, { displayMode: true, throwOnError: false }); return box; } catch (e) { /* as text */ }
    }
    box.append(el("pre", {}, tex));
    return box;
  }

  /* ---------- diffs ---------- */

  function diffView(text, max = 400, filePath = "") {
    const box = el("div", { class: "cx-diff" });
    let oldNo = 0, newNo = 0, shown = 0;
    for (const line of MN.diffLines(text)) {
      if (shown++ > max) { box.append(el("div", { class: "cx-dl more" }, el("span"), el("span"), el("span", {}, "…"))); break; }
      const hunk = line.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@(.*)/);
      if (hunk) {
        oldNo = Number(hunk[1]); newNo = Number(hunk[2]);
        box.append(el("div", { class: "cx-dl hunk" }, el("span"), el("span"), el("span", {}, line)));
        continue;
      }
      if (line.startsWith("@@")) { box.append(el("div", { class: "cx-dl hunk" }, el("span"), el("span"), el("span", {}, line))); continue; }
      if (line[0] === "\\") { box.append(el("div", { class: "cx-dl more" }, el("span"), el("span"), el("span", {}, line.slice(2)))); continue; }  // No newline at end of file
      const kind = line[0] === "+" ? "add" : line[0] === "-" ? "del" : "ctx";
      const a = kind === "add" ? "" : oldNo ? oldNo++ : "";
      const b = kind === "del" ? "" : newNo ? newNo++ : "";
      const bCell = filePath && b
        ? el("span", { class: "n jump", title: `Open ${toRelPath(filePath)}:${b}`, onclick: () => openFilePreview(toRelPath(filePath), b) }, b)
        : el("span", { class: "n" }, b);
      box.append(el("div", { class: `cx-dl ${kind}` }, el("span", { class: "n" }, a), bCell,
        el("span", {}, line.slice(kind === "ctx" && line[0] !== " " ? 0 : 1) || " ")));
    }
    return box;
  }

  const plusMinus = (added, removed) => el("span", { class: "cx-pm" },
    added ? el("b", { class: "plus" }, `+${added}`) : null, removed ? el("b", { class: "minus" }, `−${removed}`) : null);

  /* What the pages do as you set it (codoh/config.py PAGE). */
  const wish = (name, usual) => (App.settings || {})[name] || usual;
  const works = window.Logos.moving(".cx-chat-logo.running, .cx-dot.running", () => wish("working_logo", "breathe"));

  /* Beside a chat's name: the logo of who answers in it (it moves while the chat works). */
  function chatLogo(chat, running = false) {
    const key = window.Logos.of(chat);
    const node = el("span", { class: `cx-chat-logo logo-${key}${window.Logos.mono(key) ? " mono" : ""}${running ? " running" : ""}`,
      title: agentName(chat), html: window.Logos.svg(key) });
    return running ? works.wear(node) : node;
  }

  /* ---------- the chat's items ---------- */

  /* A finished step starts as an empty card: most are folded away and never looked at, and a long
     chat has thousands (drawn whole, one made 70,000 elements). drawGroupHead fills them when its
     steps are shown. */
  function toolNode(item) {
    const kind = item.kind_of || "other";
    const [added, removed] = MN.diffCounts(item.diff);
    const state = item.status || "done";
    const node = el("div", { class: `cx-tool ${state}`, "data-kind": kind, "data-id": item.id, "data-added": String(added), "data-removed": String(removed) });
    const old = C.nodes.get(item.id);
    const fill = () => fillStep(node, item, kind, state, added, removed);
    if (state === "running" || state === "waiting" || (old && old.classList.contains("open"))) fill();
    else node.fill = fill;
    return node;
  }

  function fillStep(node, item, kind, state, added, removed) {
    delete node.fill;
    const mark = state === "running" ? el("span", { class: "cx-spin" })
      : state === "waiting" ? el("span", { class: "cx-wait-dot", title: "Waiting for you" })
        : state === "failed" ? icon("x", "bad") : state === "stopped" ? icon("stop", "faint") : icon("check", "good");
    const hasMore = !!(item.diff || item.output || item.output_size || (kind === "todo" && item.detail));
    const fileTarget = ["read", "edit", "write"].includes(kind) ? (item.path || item.title || "") : "";
    const diffLine = item.line || Number((String(item.diff || "").match(/^@@ -\d+(?:,\d+)? \+(\d+)/m) || [])[1] || 0);
    const titleNode = fileTarget
      ? fileLink(fileTarget, diffLine)
      : el("span", { class: kind === "command" ? "cx-tool-title mono" : "cx-tool-title" }, item.title || item.tool);
    const headAttrs = hasMore
      ? { class: "cx-tool-head", role: "button", tabindex: "0", "aria-expanded": "false" }
      : { class: "cx-tool-head disabled" };
    const head = el("div", headAttrs,
      icon(kind, "kind"),
      el("span", { class: "cx-tool-verb" }, (state === "running" || state === "waiting" ? RUNNING : DOING)[kind] || "Used"),
      titleNode,
      item.detail && kind !== "todo" && !(kind === "read" && diffLine) ? el("span", { class: "cx-tool-detail" }, item.detail) : null,
      el("span", { class: "spacer" }),
      item.diff ? plusMinus(added, removed) : null,
      mark,
      hasMore ? icon("chev", "chev") : null);
    node.append(head);
    if (hasMore) {
      const body = el("div", { class: "cx-tool-body", hidden: true });
      const toggle = () => {
        if (!body.childNodes.length) fillTool(body, item);
        body.hidden = !body.hidden;
        node.classList.toggle("open", !body.hidden);
        head.setAttribute("aria-expanded", String(!body.hidden));
      };
      head.addEventListener("click", (e) => { if (!e.target.closest(".cx-file-link")) toggle(); });
      head.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(); } });
      node.append(body);
      const old = C.nodes.get(item.id);
      if (old && old !== node && old.classList.contains("open")) {
        fillTool(body, item); body.hidden = false; node.classList.add("open");
      }
    }
  }

  /* ---------- the steps, folded (story 249) ----------
     What the agent did on the way (read, searched, ran, edited) folds into one line per stretch
     of steps: "Ran 3 commands, edited 2 files · +12 −4". A click shows them; what needs you (an
     approval, a question) is never folded. "Show every step" in the ⋯ menu unfolds them all. */

  const STEP_WORDS = {
    read: ["Read", "file"], edit: ["Edited", "file"], write: ["Created", "file"], command: ["Ran", "command"],
    search: ["Searched", "time"], list: ["Listed", "folder"], web: ["Looked up", "page"], task: ["Delegated", "task"],
    other: ["Used", "tool"], approval: ["Answered", "request"],
  };

  function stepsShown() { return localStorage.getItem("abdoh.codoh.steps") === "open"; }

  function stepsSummary(tools) {
    const counts = new Map();
    let todo = false;
    for (const t of tools) {
      const kind = t.dataset.kind || "other";
      if (kind === "todo") { todo = true; continue; }
      const key = STEP_WORDS[kind] ? kind : "other";
      counts.set(key, (counts.get(key) || 0) + 1);
    }
    const parts = [...counts].map(([kind, n]) => {
      const [verb, noun] = STEP_WORDS[kind];
      return `${verb.toLowerCase()} ${n} ${noun}${n === 1 ? "" : noun.endsWith("h") ? "es" : "s"}`;
    });
    if (todo) parts.push("updated the plan");
    const text = parts.join(", ");
    return text ? text[0].toUpperCase() + text.slice(1) : "Steps";
  }

  function drawGroupHead(group) {
    const tools = [...group.querySelectorAll(":scope > .cx-steps-body > .cx-tool")];
    const head = group.querySelector(":scope > .cx-steps-head");
    if (!tools.length || !head) return;
    const running = tools.find((t) => t.classList.contains("running"));
    const waiting = tools.some((t) => t.classList.contains("waiting"));
    const failed = tools.filter((t) => t.classList.contains("failed")).length;
    const added = tools.reduce((n, t) => n + Number(t.dataset.added || 0), 0);
    const removed = tools.reduce((n, t) => n + Number(t.dataset.removed || 0), 0);
    const open = !group.querySelector(":scope > .cx-steps-body").hidden;
    if (open) for (const t of tools) if (t.fill) t.fill();
    // folded is folded: a quick command's name would only come and go here. What runs now is in the tooltip
    const now = running && running.querySelector(".cx-tool-head");
    head.title = now ? `Now: ${[...now.querySelectorAll(".cx-tool-verb, .cx-tool-title, .cx-file-link")].map((n) => n.textContent).join(" ")}` : "Show or hide what it did on the way";
    const said = stepsSummary(tools), key = [said, tools.length, waiting, failed, added, removed, open].join("|");
    if (head.dataset.key === key) return;
    head.dataset.key = key;
    head.replaceChildren(
      icon("steps", "kind"),
      el("span", { class: "cx-steps-text" }, said),
      el("small", { class: "cx-steps-count" }, `${tools.length} step${tools.length === 1 ? "" : "s"}`),
      waiting ? el("span", { class: "cx-tag warn" }, "Needs you") : null,
      failed ? el("span", { class: "cx-steps-failed" }, `${failed} failed`) : null,
      el("span", { class: "spacer" }),
      added || removed ? plusMinus(added, removed) : null,
      el("span", { class: "cx-steps-toggle" }, open ? "Hide" : "Show"),
      icon("chev", "chev"));
    head.setAttribute("aria-expanded", String(open));
    group.classList.toggle("open", open);
  }

  function stepsGroup(firstId) {
    const body = el("div", { class: "cx-steps-body", hidden: true });
    const head = el("div", { class: "cx-steps-head", role: "button", tabindex: "0", "aria-expanded": "false", title: "Show or hide what it did on the way" });
    const group = el("div", { class: "cx-steps", "data-first": firstId || "" }, head, body);
    const toggle = () => {
      body.hidden = !body.hidden;
      const key = group.dataset.first;
      if (key) (body.hidden ? C.closedGroups.add(key) : C.closedGroups.delete(key));
      if (key) (body.hidden ? C.openGroups.delete(key) : C.openGroups.add(key));
      drawGroupHead(group);
    };
    head.addEventListener("click", (e) => { if (!e.target.closest(".cx-file-link")) toggle(); });
    head.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(); } });
    const key = group.dataset.first;
    body.hidden = !(stepsShown() ? !C.closedGroups.has(key) : C.openGroups.has(key));
    return group;
  }

  /* Consecutive steps in `box` (the thread, or a step's body) into groups; called after each
     update, it moves only what's new. */
  function groupSteps(box) {
    if (!box) return;
    let group = null;
    for (const kid of [...box.children]) {
      if (kid.classList.contains("cx-steps")) {
        if (group && group !== kid) {  // two groups met (what was between them is gone)
          group.querySelector(":scope > .cx-steps-body").append(...kid.querySelector(":scope > .cx-steps-body").children);
          kid.remove();
        } else group = kid;
        continue;
      }
      if (kid.classList.contains("cx-tool")) {
        if (!group) { group = stepsGroup(kid.dataset.id); kid.before(group); }
        group.querySelector(":scope > .cx-steps-body").append(kid);
        continue;
      }
      // a hidden item doesn't split them, nor what always comes last: "Working…", a message on its way
      if (!kid.matches(".cx-msg-hidden, .cx-working, .cx-msg.sending")) group = null;
    }
    for (const g of box.querySelectorAll(":scope > .cx-steps")) {
      if (!g.querySelector(":scope > .cx-steps-body > .cx-tool")) g.remove();
      else drawGroupHead(g);
    }
  }

  function groupAllSteps() {
    const thread = $("#cx-thread");
    if (!thread) return;
    group(thread);
  }

  function group(box) {
    groupSteps(box);
    box.querySelectorAll(".cx-step-body").forEach(groupSteps);
    drawLanes(box);
    box.querySelectorAll(".cx-step-body").forEach(drawLanes);
  }

  /* Whose turn it is, as a lane beside it: each item between two of your messages gets the logo's
     name of the AI at work (data-lane: codoh.css has the colours), and where that AI's part starts
     and ends. What comes before an AI's first words (its steps) is in its lane too. */
  const NO_LANE = ".cx-msg.user, .cx-msg-hidden, .cx-note, .cx-start, .cx-reply-changes, .cx-run, .cx-step, .cx-stage-board, .cx-sidecard";
  function drawLanes(box) {
    const chat = C.chat || {};
    const turns = [[]];
    for (const kid of box.children) {
      if (kid.classList.contains("cx-msg-hidden")) continue;
      if (kid.matches(NO_LANE)) { turns.push([]); mark(kid, null); } else turns[turns.length - 1].push(kid);
    }
    for (const turn of turns) {
      const said = (kid) => ((kid.querySelector(":scope > .cx-avatar") || {}).className || "").match(/logo-([\w-]+)/);
      const later = turn.map(said);
      let now = later.find(Boolean);
      now = now ? now[1] : window.Logos.of({ agent: chat.agent, model: chat.model });
      let before = null;
      turn.forEach((kid, i) => {
        if (later[i]) now = later[i][1];
        const next = later[i + 1] ? later[i + 1][1] : now;
        mark(kid, now, now !== before, i === turn.length - 1 || next !== now);
        before = now;
      });
    }
  }
  function mark(kid, lane, first = false, last = false) {
    if (!lane) { delete kid.dataset.lane; return; }
    if (kid.dataset.lane !== lane) kid.dataset.lane = lane;
    kid.classList.toggle("lane-first", first);
    kid.classList.toggle("lane-last", last);
  }

  function setStepsShown(on) {
    localStorage.setItem("abdoh.codoh.steps", on ? "open" : "folded");
    C.openGroups.clear(); C.closedGroups.clear();
    document.querySelectorAll("#cx-thread .cx-steps").forEach((g) => {
      g.querySelector(":scope > .cx-steps-body").hidden = !on;
      drawGroupHead(g);
    });
  }

  function fillTool(body, item) {
    body.replaceChildren();
    if (item.kind_of === "todo") {
      let todos = [];
      try { todos = JSON.parse(item.detail || "[]"); } catch (e) { todos = []; }
      body.append(el("ul", { class: "cx-todos" }, todos.map((t) => el("li", { class: t.status },
        el("span", { class: t.status === "completed" ? "cx-check on" : t.status === "in_progress" ? "cx-check half" : "cx-check" }), t.text))));
      return;
    }
    if (item.diff) body.append(diffView(item.diff, 400, item.path || item.title || ""));
    if ((item.output || item.output_size) && !(item.diff && item.kind_of !== "command")) {
      const pre = el("pre", {}, item.output || "…");
      body.append(el("div", { class: "cx-output" },
        el("button", { class: "cx-icon-btn", title: "Copy", onclick: () => copy(item.output) }, icon("copy")), pre));
      if (!item.output) {  // a long one doesn't come with the chat: it's asked for now
        call("codoh_output", C.chatId, item.id).then((text) => { item.output = text || ""; pre.textContent = item.output; });
      }
    }
  }

  /* Claude asks the user something (AskUserQuestion): pick an option per question, or write
     your own answer. Sent back as {question: answer}. */
  function questionNode(item) {
    const questions = ((item.input || {}).questions || []).filter((q) => q && q.question);
    const waiting = item.state === "waiting";
    const picked = new Map(questions.map((q) => [q.question, new Set()]));
    const own = new Map();
    const who = agentName(item.by || C.chat);
    const node = el("div", { class: `cx-ask cx-q-card ${item.state}` },
      el("div", { class: "cx-ask-head" }, icon("ask", "kind"),
        el("b", {}, waiting ? `${who} has a question for you` : `${who} asked you`),
        el("span", { class: "spacer" }),
        waiting ? el("span", { class: "cx-tag warn" }, "Needs you")
          : el("span", { class: `cx-tag ${item.state === "denied" ? "" : "good"}` }, item.state === "denied" ? "Skipped" : item.state === "expired" ? "Not answered" : "Answered")));
    const send = el("button", { class: "btn primary small", type: "button", disabled: true }, "Send answer");
    const ready = () => {
      send.disabled = !questions.every((q) => picked.get(q.question).size || (own.get(q.question) || "").trim());
    };
    for (const q of questions) {
      const block = el("div", { class: "cx-q" },
        el("div", { class: "cx-q-title" }, q.header ? el("span", { class: "cx-q-chip" }, q.header) : null, el("span", {}, q.question)));
      if (!waiting) {
        const answer = (item.answers || {})[q.question];
        block.append(el("div", { class: "cx-q-answer" }, icon(answer ? "check" : "x"), answer || "No answer"));
        node.append(block);
        continue;
      }
      const opts = el("div", { class: "cx-q-opts", role: q.multiSelect ? "group" : "radiogroup" });
      for (const o of q.options || []) {
        const best = /\s*\((?:recommended|empfohlen)\)\s*$/i;  // the agent's pick (story 250)
        const button = el("button", { class: `cx-q-opt${best.test(o.label) ? " best" : ""}`, type: "button", "aria-pressed": "false", "data-label": o.label },
          el("span", { class: "cx-q-mark" }, q.multiSelect ? icon("check") : null),
          el("span", { class: "cx-q-text" }, el("b", {}, o.label.replace(best, ""), best.test(o.label) ? el("span", { class: "cx-q-best" }, "Recommended") : null),
            o.description ? el("small", {}, o.description) : null));
        button.addEventListener("click", () => {
          const set = picked.get(q.question);
          if (q.multiSelect) set.has(o.label) ? set.delete(o.label) : set.add(o.label);
          else { set.clear(); set.add(o.label); other.value = ""; own.delete(q.question); }
          opts.querySelectorAll(".cx-q-opt").forEach((b) => {
            const on = set.has(b.dataset.label);
            b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on));
          });
          ready();
        });
        opts.append(button);
      }
      const other = el("input", { class: "cx-q-other", placeholder: "Or write your own answer…", "aria-label": `Your own answer to: ${q.question}` });
      other.addEventListener("input", () => {
        own.set(q.question, other.value);
        if (other.value.trim() && !q.multiSelect) {
          picked.get(q.question).clear();
          opts.querySelectorAll(".cx-q-opt").forEach((b) => { b.classList.remove("on"); b.setAttribute("aria-pressed", "false"); });
        }
        ready();
      });
      block.append(opts, other);
      node.append(block);
    }
    const page = (item.input || {}).url || "";  // a connector's page to open first
    if (waiting && /^https?:\/\//i.test(page)) node.append(el("div", {}, el("button", { class: "btn small", type: "button", title: page, onclick: () => call("open_link", page) }, "Open the page")));
    if (waiting) {
      const reply = async (decision, button) => {
        const answers = {};
        for (const q of questions) {
          const words = (own.get(q.question) || "").trim();
          answers[q.question] = [...picked.get(q.question), ...(words ? [words] : [])].join(", ");
        }
        node.querySelectorAll("button, input").forEach((b) => { b.disabled = true; });
        button.classList.add("busy");
        const result = await call("codoh_answer", C.chatId, item.id, decision, decision === "deny" ? {} : answers);
        if (result && !result.ok && result.error) { toast(result.error, true); node.querySelectorAll("button, input").forEach((b) => { b.disabled = false; }); ready(); }
        poll(true);
      };
      send.addEventListener("click", (e) => reply("allow", e.currentTarget));
      node.append(el("div", { class: "cx-ask-actions" }, send, el("span", { class: "spacer" }),
        el("button", { class: "btn small", type: "button", onclick: (e) => reply("deny", e.currentTarget) }, "Skip")));
    }
    return node;
  }

  /* An approval you answered is a step like the others (story 261): it folds with them, and a
     click shows the command or the change and what you said. Only a waiting one stays a card. */
  function answeredAskNode(item) {
    const kind = item.kind_of || "command";
    const said = { allowed: "Allowed", always: "Allowed for this chat", denied: "Denied", expired: "Not answered" }[item.state] || item.state;
    const verb = kind === "command" ? "Allowed to run" : kind === "write" ? "Allowed to create" : kind === "edit" ? "Allowed to change" : `Allowed ${item.tool || "a tool"}`;
    const file = (kind === "write" || kind === "edit") && (item.path || item.title);
    const head = el("div", { class: "cx-tool-head", role: "button", tabindex: "0", "aria-expanded": "false" },
      icon("shield", "kind"),
      el("span", { class: "cx-tool-verb" }, item.state === "denied" ? "Denied" : item.state === "expired" ? "Not answered:" : verb),
      file ? fileLink(item.path || item.title, item.line || 0) : el("span", { class: kind === "command" ? "cx-tool-title mono" : "cx-tool-title" }, item.title || item.tool || ""),
      el("span", { class: "spacer" }),
      el("span", { class: `cx-tag ${item.state === "denied" ? "bad" : item.state === "expired" ? "" : "good"}` }, said),
      icon("chev", "chev"));
    const body = el("div", { class: "cx-tool-body", hidden: true });
    const node = el("div", { class: `cx-tool cx-tool-ask ${item.state === "denied" ? "failed" : "done"}`, "data-kind": "approval", "data-id": item.id }, head, body);
    const toggle = () => {
      if (!body.childNodes.length) {
        if (item.description && item.description !== item.title) body.append(el("p", { class: "cx-ask-why" }, item.description));
        if (kind === "command") body.append(el("div", { class: "cx-ask-cmd mono" }, el("span", { class: "prompt" }, "›"), item.title));
        else if (item.diff) body.append(diffView(item.diff, 160, item.path || item.title || ""));
      }
      body.hidden = !body.hidden;
      node.classList.toggle("open", !body.hidden);
      head.setAttribute("aria-expanded", String(!body.hidden));
    };
    head.addEventListener("click", (e) => { if (!e.target.closest(".cx-file-link")) toggle(); });
    head.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(); } });
    return node;
  }

  /* A cloud task (engine/cloud.py): how it goes, and what to do with its work. */
  const CLOUD_STATE = {
    running: "Working in the cloud", ready: "Done. Its changes are ready", done: "Done. It changed no files",
    stopped: "Not waiting for it anymore", failed: "It didn't work", brought: "Its changes are in your folder",
    asked: "It asks you something",
  };
  const CLOUD_PAGE = { claude: "Open on claude.ai", codex: "Open ChatGPT", antigravity: "Open Antigravity" };
  // What Codoh's modes are in an agent's cloud (engine/cloud.py): it works on a copy there.
  const CLOUD_PLAN = "it only makes a plan there, and the plan comes to this chat";
  const CLOUD_COPY = "it works on a copy there without asking. Nothing reaches your folder before Bring back";
  const CLOUD_MODE = {
    claude: { ask: CLOUD_COPY, auto_edit: CLOUD_COPY, plan: CLOUD_PLAN, full: CLOUD_COPY },
    antigravity: {
      ask: "what it asks there comes to this chat",
      auto_edit: "changes to files there are allowed by themselves, anything else it asks comes to this chat",
      plan: CLOUD_PLAN,
      full: "everything it asks for there is allowed by itself",
    },
  };
  const CLOUD_SITE = { claude: "claude.ai", codex: "ChatGPT", antigravity: "Antigravity" };

  function cloudNode(item) {
    const state = item.state || "running";
    const commits = item.commits || [];
    const act = (what) => async (e) => {
      const button = e.currentTarget;
      button.disabled = true;
      const r = await call("codoh_cloud", C.chatId, what);
      button.disabled = false;
      if (!r || !r.ok) toast((r && r.error) || "That didn't work.", true);
      else if (what === "bring_back") toast("The changes are in your folder. Look them over in Changes.");
      poll(true);
    };
    const open = (url) => () => call("open_link", url);
    const buttons = [];
    const needs = state === "running" && item.needs;  // it waits there for something Codoh can't show
    if (["ready", "stopped"].includes(state) || (state === "asked" && commits.length)) buttons.push(el("button", { class: "btn small primary", type: "button", title: "Put its changes in your folder, uncommitted", onclick: act("bring_back") }, icon("monitor"), "Bring back"));
    if (item.url) buttons.push(el("button", { class: `btn small${needs ? " primary" : ""}`, type: "button", onclick: open(item.url) }, CLOUD_PAGE[item.agent] || "Open"));
    if (item.web && commits.length) buttons.push(el("button", { class: "btn small", type: "button", onclick: open(`${item.web}/compare/${item.branch}?expand=1`) }, "Open a pull request"));
    if (state === "running") buttons.push(el("button", { class: "btn small", type: "button", title: "You read its answer there and it has nothing to push", onclick: act("done") }, "Mark done"));
    return el("div", { class: `cx-cloud ${needs ? "needs" : state}` },
      el("div", { class: "cx-cloud-head" }, icon("cloud"), el("b", {}, needs ? "It waits for you" : CLOUD_STATE[state] || "In the cloud"), el("span", { class: "spacer" }), el("small", {}, item.stat || ""),
        needs ? el("span", { class: "cx-tag warn" }, "Needs you") : null),
      needs || (state === "running" && item.quiet) ? el("p", { class: "cx-cloud-say" }, needs || item.quiet) : null,
      commits.length ? el("ul", {}, commits.slice(0, 5).map((c) => el("li", {}, c.title)), commits.length > 5 ? el("li", {}, `and ${commits.length - 5} more`) : null) : null,
      state === "running" ? el("p", {}, "You can close Codoh: it goes on there, and Codoh picks it up again.",
        item.agent && item.agent !== "antigravity" ? ` To stop it, open it on ${CLOUD_SITE[item.agent] || "its page"}: Codoh can't stop it from here.` : "") : null,
      el("small", { class: "cx-cloud-branch" }, `Branch ${item.branch}`),
      buttons.length ? el("div", { class: "cx-cloud-buttons" }, buttons) : null);
  }

  /* A used-up limit, with no other plan ready: until when, and that the chat goes on by itself
     then. Afterwards it's one line that says so. */
  function limitNode(item) {
    if (item.state !== "waiting") return el("div", { class: "cx-note" }, el("span", {}, icon("clock"), [item.text, item.then].filter(Boolean).join(" ")));
    const button = (label, how, title, primary) => el("button", { class: `btn small${primary ? " primary" : ""}`, type: "button", title,
      onclick: async (e) => {
        e.currentTarget.disabled = true;
        const r = await call("codoh_go_on", C.chatId, how);
        if (r && !r.ok && r.error) toast(r.error, true);
        await poll(true);
        refreshState();
      } }, label);
    const now = button("Go on now", "now", "Try it again at once: with another model, or when you have more usage");
    return el("div", { class: "cx-limit" }, icon("clock"),
      el("div", {}, el("b", {}, item.text), item.on ? el("p", {}, item.then) : null),
      el("div", { class: "cx-limit-buttons" }, item.on
        ? [now, button("Don't wait", "off", "It stays as it is until you say so")]
        : [button(`Go on ${item.clock}`, "on", "By itself, as soon as the limit resets", true), now]));
  }

  /* When a chat that a used-up limit stopped goes on by itself ("2:10 AM", "Sun 12 PM"), for the
     chat list. */
  function goesOnAt(chat) {
    if (!chat.goes_on_at || chat.running) return "";
    const at = new Date((chat.goes_on_at - 60) * 1000);
    const day = at - Date.now() > 20 * 3600000 ? `${at.toLocaleDateString("en-US", { weekday: "short" })} ` : "";
    return day + at.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" }).replace(":00", "");
  }

  function askNode(item) {
    if (item.tool === "AskUserQuestion") return questionNode(item);
    if (item.state !== "waiting") return answeredAskNode(item);
    const kind = item.kind_of || "command";
    const fileAsk = (kind === "write" || kind === "edit") && (item.path || item.title);
    const whoText = `${agentName(item.by || C.chat)} wants to `;
    const headTitle = fileAsk
      ? el("b", {}, whoText, kind === "write" ? "create " : "change ", fileLink(item.path || item.title, item.line || 0))
      : el("b", {}, `${whoText}${kind === "command" ? "run a command" : `use ${item.tool}`}`);
    const waiting = item.state === "waiting";
    const node = el("div", { class: `cx-ask ${item.state}` },
      el("div", { class: "cx-ask-head" }, icon(kind === "command" ? "command" : "edit", "kind"),
        headTitle,
        el("span", { class: "spacer" }),
        waiting ? el("span", { class: "cx-tag warn" }, "Needs you") : el("span", { class: `cx-tag ${item.state === "denied" ? "bad" : item.state === "expired" ? "" : "good"}` },
          { allowed: "Allowed", always: "Allowed for this chat", denied: "Denied", expired: "Not answered" }[item.state] || item.state)));
    if (item.description && item.description !== item.title) node.append(el("p", { class: "cx-ask-why" }, item.description));
    if (kind === "command") node.append(el("div", { class: "cx-ask-cmd mono" }, el("span", { class: "prompt" }, "›"), item.title));
    else if (item.diff) node.append(diffView(item.diff, waiting ? 160 : 24, item.path || item.title || ""));
    if (waiting) {
      const label = (item.suggestions || []).map((s) => s.label).find(Boolean)
        || (kind === "command" ? "Allow commands like this" : "Allow changes in this chat");
      const answer = async (decision, button) => {
        node.querySelectorAll("button").forEach((b) => { b.disabled = true; });
        button.classList.add("busy");
        const result = await call("codoh_answer", C.chatId, item.id, decision);
        if (result && !result.ok && result.error) toast(result.error, true);
        poll(true);
      };
      const notes = (item.notes || []).map((id) => C.items.get(id)).filter(Boolean);
      if (notes.length) {  // written while it waited (story 240): they go with the answer
        node.append(el("div", { class: "cx-ask-notes" }, notes.map((n) => el("div", { class: "cx-ask-note" }, icon("note", "small"), n.text))));
      }
      const plus = notes.length ? " + send note" : "";
      node.append(el("div", { class: "cx-ask-actions" },
        el("button", { class: "btn primary small", type: "button", onclick: (e) => answer("allow", e.currentTarget) }, `Allow${plus}`),
        (item.suggestions || []).length ? el("button", { class: "btn small", type: "button", onclick: (e) => answer("always", e.currentTarget) }, label) : null,
        el("span", { class: "spacer" }),
        el("button", { class: "btn small danger", type: "button", onclick: (e) => answer("deny", e.currentTarget) }, `Deny${plus}`)));
    }
    return node;
  }

  /* The model's own logo (logos.js): Claude, OpenAI, Gemini, Qwen, ...; else the agent's. */
  function avatar(by) {
    const who = typeof by === "string" ? { agent: by } : by || {};
    const key = window.Logos.of(who);
    return el("span", { class: `cx-avatar logo-${key}${window.Logos.mono(key) ? " mono" : ""}`, title: who.agent ? agentName(who) : "" },
      el("span", { html: window.Logos.svg(key) }));
  }

  function itemNode(item) {
    switch (item.kind) {
      case "user":
        if (item.state === "queued") return el("div", { class: "cx-msg-hidden", hidden: true });  // in the queue below
        if (item.answer_to) return el("div", { class: "cx-msg-hidden", hidden: true });  // its question card shows it (story 260)
        if (item.goal_turn) return el("details", { class: "cx-goal-turn" }, el("summary", {}, `Codoh goes on with the goal: reply ${item.goal_turn}`), el("pre", {}, item.text));
        return el("div", { class: `cx-msg user${item.state ? ` routed ${item.state}` : ""}${item.react ? " reacted" : ""}`, ...HELD, "aria-label": "Your message" },
          el("div", { class: "cx-bubble" },
            ...window.CodohFold.wrap(item.id, item.text, saidNodes(item.text, item.mentions, item.id)),
            (item.attachments || []).length
              ? el("div", { class: "cx-msg-atts" }, item.attachments.map((a) => el("button", { class: "cx-msg-att", type: "button",
                title: `${a.rel || a.name}: click to open it`, onclick: () => viewAttachment(a) },
                icon(a.kind === "image" ? "image" : "file", "small"), a.name)))
              : null,
            item.react ? agentReact(item) : null),
          ...sideCards(item.id),
          item.state ? reactionNode(item) : null);
      case "side":  // drawn under its question (sideCards), or here when that's gone
        return attachedTo(item) ? el("div", { class: "cx-msg-hidden", hidden: true }) : sideNode(item);
      case "assistant": {
        const by = item.by || {};
        const named = speakerChanged(item) && by.agent;
        return el("div", { class: `cx-msg ai${named ? " named" : ""}`, ...HELD, "aria-label": "Answer" }, avatar(by),
          el("div", { class: "cx-ai-main" },
            named ? el("div", { class: "cx-ai-by" }, el("b", {}, by.model ? modelName(by) : agentName(by)),
              el("small", {}, paidBy(by, !by.model))) : null,
            el("div", { class: "cx-ai-body" }, markdown(item.text)),
            myReact(item)));
      }
      case "copy": {  // what's new in the chat's own copy (copy.js)
        if (item.state === "old") return el("div", { class: "cx-msg-hidden", hidden: true });
        const node = el("div", { class: "cx-copy" }), id = C.chatId;
        withCopies(() => { if (C.chatId === id) OwnCopy.card(node, item, id, C.chat.title, (C.copy || {}).open); });
        return node;
      }
      case "changes":  // what a reply changed (story 309)
        return el("div", { class: "cx-reply-changes" }, el("button", { class: "cx-reply-changes-btn", type: "button", title: "What this reply changed",
          onclick: () => replyChanges(item) }, icon("diff", "small"),
          item.files ? `${filesText(item.files)} changed` : `Maybe ${filesText(item.unsure_count)} changed`,
          item.files ? plusMinus(item.added || 0, item.removed || 0) : null,
          item.files && item.unsure_count ? el("small", {}, `${item.unsure_count} not sure`) : null));
      case "tool":
        return toolNode(item);
      case "approval":
        return askNode(item);
      case "note":
        if (item.compacted) return el("div", { class: "cx-note cx-compacted" }, el("span", {}, icon("gauge", "small"), item.text));
        return el("div", { class: "cx-note" }, el("span", {}, icon("note"), item.text));
      case "error":
        return el("div", { class: "cx-error" }, icon("alert"), el("div", {}, el("b", {}, "That didn't work"), el("p", {}, item.text)),
          el("button", { class: "btn small", type: "button", onclick: retry }, "Try again"));
      case "wait":
        return limitNode(item);
      case "cloud":
        return cloudNode(item);
      case "done":
        if (item.reacted) return el("div", { class: "cx-msg-hidden", hidden: true });  // the reaction was the whole reply
        return el("div", { class: "cx-done" }, icon("check"), el("span", { class: "cx-done-time" }, `${item.steps ? `All ${item.steps} steps done` : "Done"} in ${elapsed(item.seconds)}`),
          el("button", { class: "cx-done-fork", type: "button", title: "A new chat with the conversation up to here; this one stays as it is",
            onclick: () => forkChat(item.id) }, icon("branch", "small"), "Fork from here"));
      case "steps":
        return planCard(item);
      case "plan":
        return el("div", { class: `cx-agreed${item.agreed ? "" : " open-points"}` },
          el("div", { class: "cx-agreed-head" }, icon(item.agreed ? "check" : "map", item.agreed ? "good" : ""),
            el("b", {}, item.agreed ? "The plan they agreed on" : "The plan, and what they still disagree on"),
            el("small", {}, modelName(item.by || {}))),
          el("div", { class: "cx-ai-body" }, markdown(item.text)));
      case "step":
        return stepNode(item);
      default:
        return el("div");
    }
  }

  /* ---------- the buttons on a message (ABDOH_EPIC_28.md, story 388) ----------
     Which ones and in what order is your choice (customize.js: MINE, ANSWER). They're made for the
     message the mouse is on, or the one the keyboard is at, and go with it: a long chat has
     thousands of messages. */
  const HELD = { tabindex: "0", role: "article" };  // Tab gets to a message, and then to its buttons
  const ON_IT = {
    mine: {
      edit: { title: "Edit from here: change this message and go on from it", run: (item) => editFromHere(item) },
      fork: { title: "Fork from here: a new chat with the conversation up to this message's reply", run: (item) => forkChat(item.id) },
      prompt: { title: "Save as a prompt: it's in the / menu from then on", run: (item) => promptForm({ text: item.text }) },
      copy: { title: "Copy your message", run: (item) => copy(item.text) },
    },
    answer: {
      reply: { title: "Reply to this answer: its beginning goes into your message", run: (item, node) => replyTo(beginning(node)) },
      here: { title: "Reply here: ask about this answer in a small box below it. The work goes on", run: (item) => replyHere(item) },
      react: { title: "React: an emoji on this answer, which the agent hears of with your next message", run: (item, node, button) => reactMenu(item, button) },
      fork: { title: "Fork from here: a new chat with the conversation up to here", run: (item) => forkChat(item.id) },
      copy: { title: "Copy this answer", run: (item) => copy(item.text) },
    },
  };
  /* What only shows or doesn't, and where it is (Arrange.parts and codoh.css: data-off). */
  const PARTS = {
    done: { time: ".cx-done-time", files: ".cx-reply-changes-btn", fork: ".cx-done-fork" },
    said: { picture: ".cx-msg.ai > .cx-avatar > span", name: ".cx-ai-by" },
    chats: { logo: ".cx-chat > .cx-chat-logo", time: ".cx-chat > small[data-at]", draft: ".cx-chat-draft", new: ".cx-project-new", needs: ".cx-need-you", arrange: "#cx-list-arrange",
      line: ".cx-brand-name > small", search: ".cx-find", stored: ".cx-archived", open: ".cx-open" },
    top: { folder: ".cx-chip-folder", find: ".cx-find-btn", ideas: ".cx-suggest" },
    scm: { repos: "#cx-changes-repos", fetch: ".cx-scm-fetch", ai: ".cx-commit-ai" },
  };
  Arrange.parts(Object.keys(PARTS));
  const NOT_YET = ["queued", "pending", "deciding", "on_card"];  // the agent doesn't have it yet

  /* An answer's first words, which say which one is meant: the agent has the rest of it. */
  function beginning(node) {
    const text = node.querySelector(".cx-ai-body").innerText.trim();
    return text.length > 200 ? `${text.slice(0, 200).replace(/\s+\S*$/, "")} …` : text;
  }

  const messageOf = (target) => {
    const node = target.closest && target.closest(".cx-msg");
    return node && shows.has(node) ? node : null;
  };

  function toolsOn(node, all = false) {
    const item = C.items.get(shows.get(node)) || {}, answer = item.kind === "assistant";
    if (!String(item.text || "").trim() || (!answer && NOT_YET.includes(item.state))) return;
    const place = answer ? "answer" : "mine", known = answer ? CL.ANSWER : CL.MINE, away = Arrange.hidden(place);
    const names = Arrange.arranged(Arrange.value(place).order, known.map(([n]) => n)).filter((n) => all || !away.has(n));
    if (!names.length) return;
    const box = el("div", { class: `cx-msg-tools ${place}`, "data-place": place }, names.map((name) => {
      const [, label, ic] = known.find(([n]) => n === name), { title, run } = ON_IT[place][name];
      return el("button", { class: "cx-icon-btn", type: "button", "data-tool": name, "data-away": all && away.has(name) ? "" : null, title, "aria-label": label,
        onclick: (e) => run(item, node, e.currentTarget) }, icon(ic, "small"));
    }));
    if (answer) node.lastElementChild.append(el("div", { class: "cx-msg-hold" }, box));
    else {
      box.style.maxWidth = `${Math.max(34, node.getBoundingClientRect().left - node.parentNode.getBoundingClientRect().left)}px`;
      node.append(box);
    }
  }

  function toolsOff(but = null) {
    for (const box of document.querySelectorAll("#cx-thread .cx-msg-tools")) if (messageOf(box) !== but) (box.closest(".cx-msg-hold") || box).remove();
  }

  function toolsFor(e) {
    if (CL.active()) return;
    const node = messageOf(e.target);
    if (node && node.querySelector(".cx-msg-tools")) return;
    toolsOff();
    if (node) toolsOn(node);
  }

  /* While you customize: the last message of each kind that's in sight shows all of its buttons. */
  function arrangeTools() {
    toolsOff();
    const s = $("#cx-scroll"), bar = $(".cx-composer");
    if (!CL.active() || !s || !bar) return;
    const top = s.getBoundingClientRect().top, bottom = bar.getBoundingClientRect().top - 200;  // what's in the bar's ⋯ menu lies over the rest
    for (const kind of ["user", "ai"]) {
      const all = [...s.querySelectorAll(`.cx-msg.${kind}`)].filter((n) => shows.has(n)).reverse();
      const node = all.find((n) => { const at = n.getBoundingClientRect(), y = kind === "ai" ? at.bottom : at.top; return y > top + 20 && y < bottom; }) || all[0];
      if (node) toolsOn(node, true);
    }
  }

  /* ---------- talking to it while it works (story 240) ---------- */

  const ROUTES = {
    auto: { label: "Auto", line: "Codoh picks where it goes", icon: "sparkle" },
    steer: { label: "Add to this task", line: "The running agent gets it now (Ctrl+Enter)", icon: "plus" },
    side: { label: "Ask on the side", line: "Answered here; Codoh isn't disturbed", icon: "bubble" },
    after: { label: "Send after", line: "Sent when this reply ends (Alt+Enter)", icon: "clock" },
    noted: { label: "Noted", line: "Just a 👍: nothing is sent", icon: "check" },
    stop: { label: "Stop and send", line: "Stops the reply, then sends this", icon: "stop" },
  };
  const CAPTIONS = {
    deciding: "Deciding…", pending: "Adding it at the next pause", on_card: "Waiting with the approval",
    delivered: "Added to the task", done: "Added to the task", answering: "Answering on the side…",
    answered: "Answered on the side", noted: "Noted", not_sent: "Not sent", sent: "",
  };
  const MOVABLE = ["deciding", "pending", "on_card", "noted", "not_sent", "answered"];

  /* The agent's own reaction (reactions.py), on the corner of your message. */
  function agentReact(item) {
    const by = item.react_by || {}, name = by.model ? modelName(by) : agentName(by.agent ? by : C.chat);
    return el("span", { class: "cx-agent-react", role: "img", title: `${name} reacted`, "aria-label": `${name} reacted with ${item.react}` }, item.react);
  }

  /* ---------- Reply here (story 390): boxes below a part of an answer (boxes.js) ---------- */

  let boxesReady = false;
  function withBoxes(run) {
    if (boxesReady) { run(); return; }
    need("boxes.js").then(() => {
      if (!boxesReady) {
        boxesReady = true;
        ChatBoxes.ready({ el, icon: (name) => icon(name, "small"), markdown, copy: (text) => copy(text), undo: undoToast, quote: (text) => replyTo(text),
          items: (parent) => (C.boxes.get(parent) || []).map((id) => C.items.get(id)),
          ask: (box, text, files) => boxCall("codoh_box_ask", box.id, text, box.parent, box.quote, box.spot, box.opts || null, files && files.length ? files : null),
          act: (box, op) => boxCall("codoh_box_do", box.id, op),
          pickFiles: async () => {
            const chatId = C.chatId;
            if (!chatId) return [];
            const res = await call("codoh_pick_files", chatId);
            if (!res || res.cancelled) return [];
            if (!res.ok) { toast(res.error || "Couldn't attach files.", true); return []; }
            return res.attachments || [];
          },
          uploadFiles: async (fileList) => { const out = []; await sendFiles(C.chatId, fileList, (file) => out.push(file)); return out; },
          openAttachment: (att) => openAttachment(att),
          actions: (all) => ({ list: Arrange.list("reply_box", all, undefined, { all: CL.active() }), hidden: Arrange.hidden("reply_box") }),
          pickModel: async (box, anchor, onPick) => {
            const fresh = await askModels();
            if (fresh) C.models = fresh;
            if (!anchor.isConnected) return;
            const cur = box.opts || {};
            const sections = [{
              title: "Side reply model",
              options: [{ label: `Chat's model (${modelName(C.chat)})`, dot: C.chat.agent, selected: !cur.account && !cur.model, run: () => onPick(null) }],
            }, ...groups().filter((g) => g.ready && (g.models || []).length).map((g) => ({
              fold: g.account, name: g.name, plan: planWords(g),
              options: (g.models || []).map((m) => ({
                label: m.name, id: m.id, dot: m.agent || g.agent,
                selected: cur.account === g.account && (cur.model === m.id || (m.ids || []).includes(cur.model)),
                run: () => onPick({ account: g.account, model: m.id === "default" && g.account === "claude" ? "" : m.id, name: m.name }),
              })),
            }))];
            popover(anchor, sections, sideOf(anchor));
          },
          pickEffort: (box, anchor, onPick) => {
            const cur = box.opts || {};
            const by = cur.account || cur.model ? { account: cur.account || C.chat.account, model: cur.model || "" } : C.chat;
            popover(anchor, [effortSection(by, cur.effort || "", onPick, "How hard this side reply thinks")], sideOf(anchor));
          } });
      }
      run();
    }, () => toast("Couldn't open the box. Try again.", true));
  }

  async function boxCall(name, ...args) {
    const r = await call(name, C.chatId, ...args);
    if (!r || !r.ok) toast((r && r.error) || "That didn't work.", true);
    poll(true);
    return r;
  }

  /* The boxes of an answer that's on the page, where they belong. */
  function placeBoxes(parent) {
    if (parent === "") { drawSideTalk(); return; }
    const body = () => { const node = C.nodes.get(parent); return node && node.querySelector(".cx-ai-body"); };
    if (!body() || !(C.boxes.has(parent) || (boxesReady && ChatBoxes.waiting(parent)))) return;
    withBoxes(() => {
      const now = body(), end = nearBottom(), s = $("#cx-scroll");
      if (!now) return;
      if (!ChatBoxes.place(parent, now) && end && s) s.scrollTop = s.scrollHeight;
    });
  }

  /* ---------- /side (/btw): persistent side chat in the right panel ---------- */

  const sideDrafts = new Map();  // chatId -> { id, opts, draft }
  const newSideId = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now().toString(16)}-${Math.random().toString(16).slice(2, 10)}`);

  function activeSideThread() {
    const ids = C.boxes.get("") || [];
    for (let i = ids.length - 1; i >= 0; i--) {
      const item = C.items.get(ids[i]);
      if (item && !item.gone) return item;
    }
    return null;
  }

  function sideState() {
    const cid = C.chatId || "";
    let st = sideDrafts.get(cid);
    if (!st) { st = { id: newSideId(), opts: {}, draft: "", files: [] }; sideDrafts.set(cid, st); }
    if (!Array.isArray(st.files)) st.files = [];
    const thread = activeSideThread();
    if (thread) {
      st.id = thread.id;
      if (thread.opts && Object.keys(thread.opts).length && !st.optsPicked) st.opts = { ...thread.opts };
    }
    return { st, thread };
  }

  function sideModelLabel(opts) {
    if (!opts || (!opts.account && !opts.model)) return "Chat model";
    if (opts.name) return opts.name;
    const g = groups().find((x) => x.account === opts.account);
    const m = g && (g.models || []).find((x) => x.id === opts.model || (x.ids || []).includes(opts.model));
    return (m && m.name) || opts.model || (g && g.name) || "Model";
  }

  function sideEffortLabel(opts) {
    const e = (opts && opts.effort) || "";
    if (!e) return "Effort";
    return e.charAt(0).toUpperCase() + e.slice(1);
  }

  async function sendSideMessage(rawText) {
    const text = String(rawText || "").trim();
    if (!C.chatId) return;
    const { st } = sideState();
    const files = (st.files || []).slice();
    if (!text && !files.length) return;
    const opts = st.opts && Object.keys(st.opts).length ? st.opts : null;
    st.draft = "";
    st.files = [];
    const input = $("#cx-side-input");
    if (input) { input.value = ""; input.style.height = ""; }
    drawSideAtts();
    const r = await boxCall("codoh_box_ask", st.id, text, "", "", -1, opts, files.length ? files : null);
    if (!r || !r.ok) {  // it's all there again, to send once more
      if (!st.draft) st.draft = text;
      st.files = [...files, ...st.files].slice(0, RP.FILES);
      const now = $("#cx-side-input");
      if (now && !now.value && sideState().st === st) now.value = st.draft;
      drawSideAtts();
    }
    drawSideTalk(true);
  }

  function addSideFiles(st, files) {
    st.files = [...(st.files || []), ...files].slice(0, RP.FILES);
    drawSideAtts();
  }

  function drawSideAtts() {
    const host = $("#cx-side-atts");
    if (!host) return;
    const { st } = sideState();
    const files = st.files || [];
    host.hidden = !files.length;
    host.replaceChildren(...files.map((a, idx) => el("span", { class: "cx-att" },
      icon(a.kind === "image" ? "image" : "file", "small"),
      el("span", {}, a.name || "file"),
      el("button", { type: "button", title: `Remove ${a.name || "attachment"}`, "aria-label": `Remove ${a.name || "attachment"}`,
        onclick: () => { st.files.splice(idx, 1); drawSideAtts(); } }, icon("x", "small")))));
  }

  function openSideChat(initialText = "") {
    if (!C.chat) return;
    openInspector("side");
    if (initialText && initialText.trim()) sendSideMessage(initialText.trim());
    else {
      const input = $("#cx-side-input");
      if (input) input.focus();
    }
  }

  function drawSideTalk(scrollEnd = false) {
    const pane = $("#cx-pane-side");
    if (!pane || pane.hidden) return;
    const talkEl = pane.querySelector(".cx-side-talk");
    const actEl = pane.querySelector(".cx-side-actions");
    const clearBtn = pane.querySelector(".cx-side-clear");
    if (!talkEl) { renderSidePanel(false); return; }
    const { st, thread } = sideState();
    const atEnd = scrollEnd || talkEl.scrollHeight - talkEl.scrollTop - talkEl.clientHeight < 60;
    const entries = (thread && thread.talk) || [];
    if (clearBtn) clearBtn.hidden = !entries.length;
    if (!entries.length) {
      talkEl.replaceChildren(el("div", { class: "cx-side-intro" },
        el("div", { class: "cx-side-intro-title" }, "Side chat (/side or /btw)"),
        el("p", {}, "Ask quick questions alongside this chat without cluttering the main thread. It shares this chat's context and can read project files, without editing anything.")));
    } else {
      talkEl.replaceChildren(...entries.map((entry) => {
        if (entry.who === "user") {
          const atts = (entry.attachments || []).length
            ? el("div", { class: "cx-msg-atts" }, entry.attachments.map((a) =>
              el("button", { class: "cx-att", type: "button", onclick: () => openAttachment(a) },
                icon(a.kind === "image" ? "image" : "file", "small"), el("span", {}, a.name || "file"))))
            : null;
          return el("div", { class: "cx-side-msg user" }, el("div", { class: "cx-side-bubble" }, atts, entry.text || ""));
        }
        const state = entry.state || "done";
        const body = el("div", { class: `cx-side-bubble md${state === "thinking" && !entry.text ? " thinking" : ""}${state === "failed" ? " failed" : ""}` });
        if (entry.text) body.append(markdown(entry.text));
        else if (state === "thinking") body.append(el("span", { class: "cx-side-thinking" }, "Thinking…"));
        return el("div", { class: "cx-side-msg agent" }, body);
      }));
    }
    const doneReplies = entries.filter((t) => t.who === "agent" && (t.state || "done") === "done" && t.text);
    const lastReply = doneReplies.length ? doneReplies[doneReplies.length - 1].text : "";
    if (actEl) {
      actEl.hidden = !doneReplies.length || !thread;
      if (!actEl.hidden) {
        actEl.replaceChildren(
          el("button", { class: "cx-side-act primary", type: "button", title: "Hand this side conversation to the main chat agent to execute",
            onclick: () => boxCall("codoh_box_do", thread.id, "do") }, icon("check", "small"), "Do this"),
          el("button", { class: "cx-side-act", type: "button", title: "Copy this side exchange into your main message box",
            onclick: () => {
              const lines = entries.filter((t) => t.text && (t.state || "done") === "done").map((t) => `${t.who === "user" ? "Me" : "You"}: ${t.text}`);
              replyTo(lines.join("\n"));
              boxCall("codoh_box_do", thread.id, "moved");
            } }, icon("quote", "small"), "Move to chat"),
          lastReply ? el("button", { class: "cx-side-act", type: "button", title: "Copy the last side answer",
            onclick: () => copy(lastReply) }, icon("copy", "small"), "Copy") : null);
      }
    }
    const modelBtn = pane.querySelector(".cx-side-model");
    if (modelBtn) {
      modelBtn.textContent = sideModelLabel(st.opts);
      modelBtn.classList.toggle("set", Boolean(st.opts && (st.opts.account || st.opts.model)));
    }
    const effortBtn = pane.querySelector(".cx-side-effort");
    if (effortBtn) {
      effortBtn.textContent = sideEffortLabel(st.opts);
      effortBtn.classList.toggle("set", Boolean(st.opts && st.opts.effort));
    }
    if (atEnd) talkEl.scrollTop = talkEl.scrollHeight;
  }

  function renderSidePanel(focus = false) {
    const pane = $("#cx-pane-side");
    if (!pane || !C.chat) return;
    const { st } = sideState();
    if (pane.dataset.chatId !== C.chatId || !pane.querySelector(".cx-side-talk")) {
      pane.dataset.chatId = C.chatId;
      const clearBtn = el("button", { class: "cx-side-clear", type: "button", hidden: true, title: "Clear side chat and start fresh",
        onclick: async () => {
          const cur = activeSideThread(), cid = C.chatId;
          if (!cur) return;
          const id = cur.id, s = sideState().st;
          const r = await boxCall("codoh_box_do", id, "delete");
          if (r && r.ok) {
            cur.gone = true;  // at once: until the page hears of it, the next words went to this one
            s.id = newSideId();  // the model you picked, and what you're writing, stay
            drawSideTalk();
            undoToast("Side chat cleared.", async () => {  // you may be in another chat by then
              const back = await call("codoh_box_do", cid, id, "undelete");
              if (!back || !back.ok) toast((back && back.error) || "That didn't work.", true);
              poll(true);
            });
            const inp = $("#cx-side-input");
            if (inp) inp.focus();
          }
        } }, icon("trash", "small"), "Clear");
      const modelBtn = el("button", { class: "cx-side-pill cx-side-model", type: "button", title: "Pick model for side chat",
        onclick: async (e) => {
          const anchor = e.currentTarget;
          const fresh = await askModels();
          if (fresh) C.models = fresh;
          if (!anchor.isConnected) return;
          const cur = sideState().st.opts || {};
          const setModel = (picked) => {
            const s = sideState().st;
            s.optsPicked = true;
            if (!picked) { delete s.opts.account; delete s.opts.model; delete s.opts.name; }
            else { s.opts.account = picked.account; s.opts.model = picked.model; s.opts.name = picked.name; }
            drawSideTalk();
          };
          const sections = [{
            title: "Side chat model",
            options: [{ label: `Chat's model (${modelName(C.chat)})`, dot: C.chat.agent, selected: !cur.account && !cur.model, run: () => setModel(null) }],
          }, ...groups().filter((g) => g.ready && (g.models || []).length).map((g) => ({
            fold: g.account, name: g.name, plan: planWords(g),
            options: (g.models || []).map((m) => ({
              label: m.name, id: m.id, dot: m.agent || g.agent,
              selected: cur.account === g.account && (cur.model === m.id || (m.ids || []).includes(cur.model)),
              run: () => setModel({ account: g.account, model: m.id === "default" && g.account === "claude" ? "" : m.id, name: m.name }),
            })),
          }))];
          popover(anchor, sections, sideOf(anchor));
        } }, sideModelLabel(st.opts));
      const effortBtn = el("button", { class: "cx-side-pill cx-side-effort", type: "button", title: "Pick effort for side chat",
        onclick: (e) => {
          const anchor = e.currentTarget;
          const cur = sideState().st.opts || {};
          const by = cur.account || cur.model ? { account: cur.account || C.chat.account, model: cur.model || "" } : C.chat;
          popover(anchor, [effortSection(by, cur.effort || "", (val) => {
            const s = sideState().st;
            s.optsPicked = true;
            if (val) s.opts.effort = val; else delete s.opts.effort;
            drawSideTalk();
          }, "How hard this side chat thinks")], sideOf(anchor));
        } }, sideEffortLabel(st.opts));
      const input = el("textarea", {
        id: "cx-side-input", class: "cx-side-input", rows: "2",
        placeholder: "Ask on the side… (/side or /btw)",
        "aria-label": "Side chat message",
      });
      input.value = st.draft || "";
      const autoSize = () => { input.style.height = "auto"; input.style.height = `${Math.min(input.scrollHeight, 140)}px`; };
      input.addEventListener("input", () => { sideState().st.draft = input.value; autoSize(); });
      input.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); sendSideMessage(input.value); }
      });
      input.addEventListener("paste", (e) => {
        const items = [...((e.clipboardData && e.clipboardData.files) || [])];
        if (!items.length || !C.chatId) return;
        e.preventDefault();
        const { st } = sideState();
        sendFiles(C.chatId, items, (file) => addSideFiles(st, [file]));
      });
      const attachSideBtn = el("button", { class: "cx-icon-btn", type: "button", title: "Attach files or images", "aria-label": "Attach files or images",
        onclick: async () => {
          if (!C.chatId) return;
          const { st } = sideState();  // of the chat they're picked in, also when another is open by then
          const res = await call("codoh_pick_files", C.chatId);
          if (!res || res.cancelled) return;
          if (!res.ok) { toast(res.error || "Couldn't attach files.", true); return; }
          addSideFiles(st, res.attachments || []);
          input.focus();
        } }, icon("clip", "small"));
      const sendBtn = el("button", { class: "cx-side-send", type: "button", title: "Send side question (Enter)", "aria-label": "Send side question",
        onclick: () => sendSideMessage(input.value) }, icon("send", "small"));
      pane.replaceChildren(
        el("div", { class: "cx-side-head" },
          el("span", { class: "cx-side-meta" }, "Read-only · shares chat context"),
          clearBtn),
        el("div", { class: "cx-side-talk" }),
        el("div", { class: "cx-side-actions", hidden: true }),
        el("div", { class: "cx-side-compose" },
          el("div", { class: "cx-side-picks" }, modelBtn, effortBtn),
          el("div", { id: "cx-side-atts", class: "cx-atts", hidden: true }),
          el("div", { class: "cx-side-row" }, attachSideBtn, input, sendBtn)));
      drawSideAtts();
    }
    drawSideTalk(focus);
    if (focus) {
      const inp = $("#cx-side-input");
      if (inp) inp.focus();
    }
  }

  /* `range`: the words that are selected in it; else it's about the whole answer. */
  function replyHere(item, quote = "", range = null) {
    const body = () => C.nodes.get(item.id).querySelector(".cx-ai-body");
    const ends = range && { endContainer: range.endContainer, endOffset: range.endOffset };
    withBoxes(() => ChatBoxes.start(item.id, body(), quote, ends ? ChatBoxes.spotOf(body(), ends) : -1));
  }

  /* Yours on an answer (story 389): the agent hears of it with your next message. */
  const EMOJIS = ["👍", "❤️", "😄", "🎉", "🤔", "👎"];

  function myReact(item) {
    return item.react ? el("button", { class: "cx-my-react", type: "button", title: "You reacted: click to take it back", "aria-label": `You reacted with ${item.react}. Take it back`,
      onclick: () => reactTo(item, "") }, item.react) : null;
  }

  function drawMyReact(item) {
    const node = C.nodes.get(item.id), body = node && node.querySelector(".cx-ai-body"), old = node && node.querySelector(".cx-my-react");
    if (!body || (old ? old.textContent : "") === (item.react || "")) return;
    if (old) old.remove();
    const mine = myReact(item);
    if (mine) body.after(mine);
  }

  async function reactTo(item, emoji) {
    const was = item.react;
    const show = (react) => { const now = C.items.get(item.id) || item; now.react = react; drawMyReact(now); };
    show(emoji);  // at once; the engine's word follows
    const r = await call("codoh_react", C.chatId, item.id, emoji);
    if (!r || !r.ok) { show(was); toast((r && r.error) || "Couldn't react.", true); }
  }

  function reactMenu(item, button) {
    const pick = (emoji) => { closeMenu(); reactTo(item, emoji === item.react ? "" : emoji); };
    const own = el("input", { class: "cx-react-own", "aria-label": "Any other emoji", placeholder: "Win + .", oninput: () => { const emoji = own.value.trim(); if (emoji) pick(emoji); } });
    const more = el("button", { type: "button", title: "Any other emoji", "aria-label": "Any other emoji", onclick: async () => {
      more.replaceWith(own);
      own.focus();
      await call("emoji_panel");  // Windows' own
    } }, icon("plus", "small"));
    const menu = el("div", { class: "cx-menu cx-react-menu", role: "group", "aria-label": "React", "data-menu": "react" }, ...EMOJIS.map((emoji) => el("button", { type: "button", class: emoji === item.react ? "on" : "", "aria-label": `React with ${emoji}`, onclick: () => pick(emoji) }, emoji)), more);
    closeMenu();
    place(menu, button);
    menu.firstElementChild.focus({ preventScroll: true });
  }

  function reactionNode(item) {
    const caption = CAPTIONS[item.state];
    if (caption === "" || caption === undefined) return null;
    const node = el("div", { class: `cx-react ${item.state}`, title: item.why && item.route_by === "auto" ? `Auto: ${item.why}` : "" },
      el("span", { class: "cx-react-emoji", "aria-hidden": "true" }, item.reaction || ""),
      el("span", {}, caption));
    if (item.state === "not_sent") {
      node.append(el("button", { class: "cx-link", type: "button", onclick: () => reroute(item, "steer") }, "Send now"));
    } else if (MOVABLE.includes(item.state)) {
      node.append(el("span", { class: "cx-react-dot" }, "·"),
        el("button", { class: "cx-link", type: "button", onclick: (e) => routeMenu(e.currentTarget, item.route, (r) => reroute(item, r), true) }, "Change"));
    }
    return node;
  }

  function routeMenu(anchor, current, run, withNoted = false) {
    const keys = ["auto", "steer", "side", "after", ...(withNoted ? ["noted"] : []), "stop"].filter((k) => !(withNoted && k === "auto"));
    popover(anchor, [{ title: withNoted ? "Move it to" : "While Codoh works, Enter will", options: keys.map((k) => ({
      label: ROUTES[k].label, line: ROUTES[k].line, icon: ROUTES[k].icon, selected: k === current, danger: k === "stop", run: () => run(k),
    })) }]);
  }

  async function reroute(item, route) {
    const result = await call("codoh_reroute", C.chatId, item.id, route);
    if (result && !result.ok && result.error) toast(result.error, true);
    poll(true);
  }

  /* A side answer sits under the question it answers, joined to it (story 240). */
  function attachedTo(item) {
    const parent = item.parent && C.items.get(item.parent);
    return parent && parent.kind === "user" && parent.state !== "queued" ? parent : null;
  }

  function sideCards(userId) {
    return [...C.items.values()].filter((i) => i.kind === "side" && i.parent === userId).map((i) => sideNode(i, true));
  }

  function sideNode(item, attached = false) {
    const thinking = item.state === "thinking";
    const node = el("div", { class: `cx-sidecard ${item.state || ""}${attached ? " joined" : ""}` },
      el("div", { class: "cx-side-head" }, icon("bubble", "small"),
        el("b", {}, "Side answer"), el("small", {}, item.tier === "helper" ? "· read the project, didn't interrupt Codoh" : "· didn't interrupt Codoh")));
    if (thinking && !item.text) node.append(el("div", { class: "cx-side-wait cx-shimmer" }, item.tier === "helper" ? "Reading the project…" : "Thinking…"));
    else node.append(el("div", { class: "cx-ai-body" }, markdown(item.text || "")));
    if (!thinking) {
      const to = async (how) => {
        const result = await call("codoh_side_to_agent", C.chatId, item.id, how);
        if (result && !result.ok && result.error) toast(result.error, true);
        else toast(how === "tell" ? "Added to Codoh's task." : "Codoh gets the question next.");
        poll(true);
      };
      node.append(el("div", { class: "cx-side-actions" },
        item.sent ? el("small", { class: "cx-side-sent" }, icon("check", "small"), item.sent === "tell" ? "Told the agent" : "Asked the agent")
          : [item.state === "done" ? el("button", { class: "btn small", type: "button", onclick: () => to("tell") }, "Tell the agent too") : null,
            el("button", { class: "btn small", type: "button", onclick: () => to("ask") }, "Ask the agent instead")],
        el("span", { class: "spacer" }),
        item.text ? el("button", { class: "cx-icon-btn", type: "button", title: "Copy", onclick: () => copy(item.text) }, icon("copy", "small")) : null));
    }
    return node;
  }

  /* "Claude Code · your Claude plan"; just "your ChatGPT plan" when they're called the same. */
  function paidBy(by, agentShown = false) {
    if (by.agent === "custom") return agentShown ? "its own sign-in" : "your own agent";
    const plan = `your ${ACCOUNT[by.account] || by.account} plan`;
    return agentShown || agentName(by) === (ACCOUNT[by.account] || by.account) ? plan : `${agentName(by)} · ${plan}`;
  }

  /* ---------- replying to parts of an answer (story 247) ----------
     Select words in an answer and press Reply: they go in the message box, with the cursor under
     them. Select more, and they go below what you wrote on the first ones, and so on
     (abdoh_core/web/replies.js). The message has them as quotes ("> …" lines), which every agent
     reads as "about this part". */

  const RP = window.CodohReplies;
  When.helper = { on: () => App.settings.dates_with_ai !== false,
    ask: async (text, about) => { const got = await call("codoh_when", text, about); return (got && got.value) || ""; } };
  const GT = window.CodohGoTo;
  const wishes = (name) => (App.settings || {})[name] !== false;
  window.CodohFold.wished = () => wishes("fold_prompts");

  /* A part of a file, open in Preview with its words lit; its lines may have moved since. */
  async function openPart(part) {
    if (inMain("openPart", part)) return;
    await openFilePreview(part.path, part.from || 1, 300, part.to || 0);
    const rel = toRelPath(part.path), data = C.pvData.get(rel);
    if (!data || !data.ok) return;
    let now = part;
    if (part.from && data.lines) {
      now = GT.linesNow(part, data.lines, data.start || 1);
      if (now.moved) toast("This part of the file was changed since.");
      else if (now.from !== part.from) await openFilePreview(part.path, now.from, 300, now.to);
    }
    const body = $$("#cx-pane-preview .cx-prev-body").find((b) => b._path === rel);
    if (!body || now.moved) return;
    const rows = body._rows && now.from ? body._rows.slice(now.from - body._first, now.to - body._first + 1).filter(Boolean).map((row) => row.lastChild) : [body];
    const range = GT.rangeIn(rows, part.text);
    if (range) GT.light(range, false);
  }

  /* The answer these words are from, with them lit. False: it isn't in this chat any more. */
  function showQuoted(quote, from) {
    const at = C.at.has(from) ? C.at.get(from) : C.order.length;
    const id = GT.itemWith(C.order.slice(0, at).map((i) => C.items.get(i)), quote);
    if (!id) return false;
    showItem(id);
    const item = C.items.get(id), box = item.kind === "thread" && boxesReady && ChatBoxes.open(id);
    const node = box || C.nodes.get(item.kind === "thread" ? item.parent : id), range = node && GT.rangeIn([node], quote);
    if (range) GT.light(range);
    GT.wayBack($(".cx-jump-row"), () => showItem(from));
    return true;
  }

  function quoteNode(quote, from = "") {
    const file = RP.source(quote), goes = wishes("quotes_lead_back");
    const node = el("div", { class: "cx-quote", title: !goes ? "Click to see all of it" : file ? `Open it in ${file.path}` : "Go to where it's from" },
      icon(RP.source(quote) ? "file" : "quote", "small"),
      RP.shownPart(quote, { el, cls: "cx", open: openPart }, (text) => el("span", { class: "cx-quote-text" }, text)));
    return GT.clickable(node, () => {
      if (!wishes("quotes_lead_back")) node.classList.toggle("open");
      else if (file) openPart(file);
      else if (!showQuoted(quote, from)) { node.classList.toggle("open"); toast("These words aren't in the chat any more."); }
    });
  }

  /* What was said: the parts it answers, each with the words on it below. */
  function saidNodes(text, mentions, id = "") {
    return RP.split(text).flatMap((part) => {
      const mine = (mentions || []).filter((m) => m.at >= part.at && m.at < part.at + part.text.length).map((m) => ({ ...m, at: m.at - part.at }));
      return [part.quote ? quoteNode(part.quote, id) : null, part.text ? el("div", { class: "cx-said" }, ...[userText(part.text, mine)].flat()) : null];
    });
  }

  /* While it dictates, what was said so far stays with the part above, and the dictation goes on
     under the new one. */
  async function replyTo(text) {
    const talking = C.dictating;
    if (talking) await finishDictation(false);
    if (!C.reply) return;
    C.reply.add(text);
    if (talking) toggleDictation();
  }

  /* What's in the message box: the whole message, and only the words written in it. */
  const typedMessage = () => (C.reply ? C.reply.message() : "");
  const typedWords = () => (C.reply ? C.reply.words().join("\n").trim() : "");

  /* The cursor in the message box, at the end: you can type at once (story 258). */
  function focusComposer() {
    const put = () => {
      const box = $("#cx-input");
      if (!box) return;
      box.focus();
      const end = box.value.length;
      box.setSelectionRange(end, end);
    };
    put();
    requestAnimationFrame(() => {  // after the page has dealt with the click; a box opened meanwhile keeps the cursor
      const now = document.activeElement;
      if (!now || now === document.body || !now.matches("input, textarea")) put();
    });
  }

  function hideReplyButton() {
    const b = document.getElementById("cx-reply-sel");
    if (b) b.remove();
  }

  /* What's selected, as a part for the message: {quote(), file}, or null. In an answer it's the
     words; in a file's Preview also its name and lines (a word, a sentence, a block). */
  function selectedPart() {
    const sel = window.getSelection();
    const text = sel && !sel.isCollapsed ? sel.toString().trim() : "";
    const range = text && sel.rangeCount ? sel.getRangeAt(0) : null;
    const host = range && (range.commonAncestorContainer.nodeType === 1 ? range.commonAncestorContainer : range.commonAncestorContainer.parentElement);
    if (!host || !host.closest) return null;
    if (host.closest("#cx-thread .cx-ai-body, #cx-thread .cx-side-answer, #cx-thread .cx-agreed")) return { range, quote: () => text };
    const file = host.closest("#cx-pane-preview .cx-prev-body");
    if (!file || !file._path) return null;
    return { range, file, quote: () => {
      const path = file._path;
      if (file._rows) {
        const rows = file._rows.map((row, i) => row && { no: file._first + i, code: row.lastChild }).filter(Boolean);
        const picked = RP.pickedLines(range, rows);
        return picked && RP.filePart({ path, ...picked });
      }
      const data = C.pvData && C.pvData.get(path);
      return RP.filePart({ path, ...RP.linesIn(data && data.doc, text), text });
    } };
  }

  /* It goes in the message, below what's there, with the cursor under it. */
  function addSelected() {
    const part = selectedPart();
    const quote = part && part.quote();
    if (!quote) return false;
    window.getSelection().removeAllRanges();
    hideReplyButton();
    replyTo(quote);
    return true;
  }

  /* The button over what's selected: Reply in an answer, Add to message in a file. */
  function selectionChanged() {
    const part = selectedPart();
    hideReplyButton();
    if (!part) return;
    const rect = part.range.getBoundingClientRect();
    const more = C.reply && C.reply.any();
    const title = part.file ? "Add this part of the file to your message, with its name and lines" : more ? "Reply to these words too: they go below what you wrote" : "Reply to the selected words";
    const answer = !part.file && !Arrange.hidden("answer").has("here") && messageOf(part.range.commonAncestorContainer.nodeType === 1 ? part.range.commonAncestorContainer : part.range.commonAncestorContainer.parentElement);
    const inBox = part.range.commonAncestorContainer.parentElement.closest(".cb");
    const button = el("div", { id: "cx-reply-sel", class: "cx-reply-sel", onmousedown: (e) => e.preventDefault() },  // the selection stays
      el("button", { type: "button", title: `${title} (Ctrl+L)`, onclick: addSelected }, icon(part.file ? "plus" : "quote", "small"), part.file ? "Add to message" : "Reply"),
      answer && !inBox ? el("button", { type: "button", "data-here": "", title: "Ask about these words in a small box right here. The work goes on", onclick: () => {
        const item = C.items.get(shows.get(answer)), quote = part.quote();
        const ends = { endContainer: part.range.endContainer, endOffset: part.range.endOffset };
        window.getSelection().removeAllRanges();
        hideReplyButton();
        replyHere(item, quote, ends);
      } }, icon("bubble", "small"), "Reply here") : null);
    document.body.append(button);
    const within = part.file ? part.file.getBoundingClientRect() : { left: 0, right: window.innerWidth, top: 0, bottom: window.innerHeight };
    const wide = button.offsetWidth;
    button.style.left = `${Math.max(within.left + 8, Math.min(within.right - wide - 8, rect.left + rect.width / 2 - wide / 2))}px`;
    button.style.top = `${Math.max(within.top + 8, Math.min(within.bottom - 40, rect.top - 40))}px`;
  }

  /* A message's @ files (story 236) show as chips that open them; an older message that starts
     with "@Opus 5.5" shows the name as the model it went to. */
  function userText(text, mentions) {
    const typed = String(text || "");
    if (mentions && mentions.length) {
      const parts = [];
      let at = 0;
      for (const m of [...mentions].sort((a, b) => a.at - b.at)) {
        if (m.at < at || typed[m.at] !== "@") continue;
        parts.push(typed.slice(at, m.at), fileChip(m));
        at = m.at + m.length;
      }
      parts.push(typed.slice(at));
      return parts;
    }
    const lower = typed.trimStart().toLowerCase();
    if (!lower.startsWith("@")) return typed;
    const names = groups().flatMap((g) => (g.models || []).flatMap((m) => [m.name, m.id]))
      .filter((n) => n && lower.slice(1).startsWith(n.toLowerCase()) && /^(\s|$)/.test(lower.slice(1 + n.length)))
      .sort((a, b) => b.length - a.length);
    if (!names.length) return typed;
    const at = typed.indexOf("@");
    const end = at + 1 + names[0].length;
    return [el("span", { class: "cx-at" }, typed.slice(at, end)), typed.slice(end)];
  }

  function fileChip(m) {
    const lines = m.start ? `:${m.start}${m.end && m.end !== m.start ? `-${m.end}` : ""}` : "";
    const name = m.kind === "folder" ? m.path : m.path.split("/").pop();
    return el("button", {
      class: `cx-fchip ${m.kind}`, type: "button", title: `${m.path}${lines}`,
      onclick: () => (m.kind === "folder" ? showInTree(m.path) : openFilePreview(m.path, m.start || 1, 300, m.end || 0)),
    }, icon(m.kind === "folder" ? "folder" : "file", "small"), el("span", {}, name), lines ? el("small", {}, lines) : null);
  }

  /* The Files tab, with this folder (and the ones above it) open. */
  async function showInTree(path) {
    if (inMain("showInTree", path)) return;
    const parts = path.replace(/\/$/, "").split("/");
    openInspector("files");
    let acc = "";
    for (const part of parts) {
      acc = acc ? `${acc}/${part}` : part;
      C.treeOpen.add(acc);
      await loadTree(acc);
    }
    drawTree();
  }

  /* An answer by someone other than the answer before it (or the first): it says who. */
  function speakerChanged(item) {
    const key = (by) => (by ? `${by.agent}:${by.account}:${by.model}` : "");
    let n = C.at.get(item.id) - 1;
    while (n >= 0 && C.items.get(C.order[n]).kind !== "assistant") n -= 1;
    const before = n >= 0 ? C.items.get(C.order[n]) : null;
    return !before || key(before.by) !== key(item.by);
  }

  /* The message that didn't work: not one that still waits in the queue, or was only noted. */
  const NOT_ASKED = ["queued", "not_sent", "noted", "deciding", "answering", "answered"];
  function retry() {
    const last = [...C.items.values()].filter((i) => i.kind === "user" && !i.answer_to && !NOT_ASKED.includes(i.state)).pop();
    if (last) send(last.text, "", false, last.attachments || []);
  }

  /* ---------- one task, several agents: the plan card and each step ---------- */

  const KINDS = {
    plan: ["Plan", "Reads only, then plans", "map"],
    review: ["Review", "Reads only, then checks", "search"],
    discuss: ["Discuss", "Reads only, then gives its view", "ask"],
    combine: ["Combine", "Combines the previous agents' work", "diff"],
    change: ["Change", "Makes the changes, as the chat's mode allows", "pencil"],
  };
  const STEP_STATE = { done: "Done", running: "Working", failed: "Failed", stopped: "Stopped", skipped: "Skipped", moved: "Moved on", waiting: "" };
  const RUN_STATE = { planned: "Ready to run", running: "Running", done: "All done", failed: "A step failed", stopped: "Stopped", cancelled: "Not run" };

  /* How long, everywhere the same (story 317): 42s, 38m 46s, 1h 03m, 2d 4h. */
  function elapsed(seconds) {
    const s = Math.max(0, Math.round(seconds || 0));
    const two = (n) => String(n).padStart(2, "0");
    if (s < 60) return `${s}s`;
    if (s < 3600) return `${Math.floor(s / 60)}m ${two(s % 60)}s`;
    if (s < 86400) return `${Math.floor(s / 3600)}h ${two(Math.floor((s % 3600) / 60))}m`;
    return `${Math.floor(s / 86400)}d ${Math.floor((s % 86400) / 3600)}h`;
  }

  /* The chat's latest steps (the newest plan card). */
  function currentRun() {
    let found = null;
    for (const item of C.items.values()) if (item.kind === "steps") found = item.run;
    return found;
  }

  function stepModelMenu(anchor, n, step, member = null) {
    const current = member === null ? step.model : (step.with || [])[member];
    const sections = groups().map((g) => ({
      fold: g.account, name: g.name, plan: planWords(g),
      options: g.ready ? (g.models || []).map((m) => ({
        label: m.name, id: m.id, dot: m.agent || g.agent, line: g.account === "openrouter" ? m.line || "" : "",
        selected: !!current && current.account === g.account && current.model === m.id,
        run: () => editStep(n, { model: `${g.account}:${m.id === "default" && g.account === "claude" ? "" : m.id}`, ...(member === null ? {} : { member }) }),
      })) : [],
      empty: g.ready ? ((g.models || []).length ? null : "Loading…") : (g.why || "Not connected."),
    }));
    const choices = (step.choices || []).map((m) => ({ label: m.name, dot: m.agent, line: paidBy(m), run: () => editStep(n, { model: `${m.account}:${m.model}` }) }));
    if (choices.length) sections.unshift({ title: `“${step.asked}” is one of these`, options: choices });
    popover(anchor, sections, "down");
  }

  /* How hard a step thinks (or one of a discussion's models, `m`): as picked here, else as the
     chat does, as near as its model has it. */
  function stepEffort(run, step, m) {
    const own = run.effort_before === undefined ? (C.chat && C.chat.effort) || "" : run.effort_before;
    return nearestEffort(m, m.effort ?? step.effort ?? own);
  }

  function stepEffortPill(run, n, step, m, member, editable) {
    const now = m ? stepEffort(run, step, m) : "", info = m && effortInfo(m, now);
    if (!m || info.none || (!editable && !now)) return null;  // none to pick
    const pick = (effort) => editStep(n, { effort, ...(member === null ? {} : { member }) });
    return el("button", { class: "cx-pill quiet cx-run-effort", type: "button", disabled: !editable, title: `How hard ${m.name} thinks`, "aria-label": `How hard ${m.name} thinks: ${info.label === "Effort" ? "Auto" : info.label}`,
      onclick: async (e) => {
        const anchor = e.currentTarget, fresh = await askModels();
        if (fresh) C.models = fresh;
        if (anchor.isConnected) popover(anchor, [effortSection(m, now, pick, `How hard ${m.name} thinks`)], "down");
      } }, icon("gauge"), info.label, editable ? icon("down", "small") : null);
  }

  function kindMenu(anchor, n, step) {
    popover(anchor, [{ title: "What this step does", options: Object.entries(KINDS).map(([value, [label, line, ic]]) => ({
      label, line, icon: ic, selected: step.kind === value, run: () => editStep(n, { kind: value }),
    })) }], "down");
  }

  async function editStep(n, changes) {
    const result = await call("codoh_steps_edit", C.chatId, n, changes);
    if (result && !result.ok) toast(result.error, true);
    poll(true);
  }

  async function stepAction(action) {
    const result = await call("codoh_steps_action", C.chatId, action);
    if (result && !result.ok) toast(result.error, true);
    if (result && result.ok && action !== "cancel") { C.running = action !== "stop"; updateSend(); }
    poll(true);
  }

  /* A model paid per use (OpenRouter) says so on its pill: "Gemini 4 Neon" from OpenRouter
     looked like the Gemini plan's (story 213). */
  function perUse(m) {
    return m && m.account === "openrouter" ? el("small", { class: "cx-pill-paid", title: "Paid per use from your OpenRouter credit" }, "OpenRouter") : null;
  }

  /* Before anything runs: each step's model, what it does and its task, then Run. Once it
     runs: where each step is. */
  function planCard(item) {
    const run = item.run || { steps: [] };
    const planned = run.state === "planned";
    const editable = (step) => planned || (["failed", "stopped"].includes(run.state) && ["waiting", "failed", "stopped"].includes(step.state));
    const rows = run.steps.map((step, n) => {
      const model = step.model;
      const [kindLabel, kindLine, kindIcon] = KINDS[step.kind] || KINDS.change;
      const talkers = step.with || [];
      const picker = talkers.length ? el("span", { class: "cx-run-talkers" }, talkers.flatMap((m, i) => [i ? el("span", { class: "cx-run-amp" }, "&") : null,
        el("button", { class: "cx-pill", type: "button", disabled: !editable(step), title: `${m.name} (${agentName(m)})`, onclick: (e) => stepModelMenu(e.currentTarget, n, step, i) },
          el("span", { class: `cx-dot ${m.agent}` }), m.name, perUse(m), editable(step) ? icon("down", "small") : null),
        stepEffortPill(run, n, step, m, i, editable(step))]))
        : el("button", { class: `cx-pill${model ? "" : " warn"}`, type: "button", disabled: !editable(step),
        title: model ? `${model.name} (${agentName(model)})` : "Pick a model",
        onclick: (e) => stepModelMenu(e.currentTarget, n, step) },
      model ? el("span", { class: `cx-dot ${model.agent}` }) : icon("alert"), model ? model.name : step.asked ? `${step.asked}?` : "Pick a model", perUse(model),
      editable(step) ? icon("down", "small") : null);
      const kind = el("button", { class: "cx-pill quiet", type: "button", title: kindLine, disabled: !planned,
        onclick: (e) => kindMenu(e.currentTarget, n, step) }, icon(kindIcon), kindLabel, planned ? icon("down", "small") : null);
      if (talkers.length) kind.disabled = true;  // a discussion stays one
      const rounds = talkers.length ? el("small", { class: "cx-run-rounds" }, `up to ${step.rounds} round${step.rounds === 1 ? "" : "s"}, until they agree`) : null;
      const task = planned
        ? el("textarea", { class: "cx-run-task", rows: 1, "aria-label": `Step ${n + 1}'s task`, value: step.task })
        : el("p", { class: "cx-run-task" }, step.task);
      if (planned) {
        task.value = step.task;
        const fit = () => { RP.fitBox(task); };
        task.addEventListener("input", fit);
        task.addEventListener("change", () => { if (task.value.trim() && task.value.trim() !== step.task) editStep(n, { task: task.value }); });
        requestAnimationFrame(fit);
      }
      const stageTag = step.parallel ? el("span", { class: "cx-stage-tag", title: "Runs at the same time as its parallel partner(s)" }, "Parallel") : null;
      const parallelFirstBtn = planned && talkers.length >= 2 && !run.steps.some((s) => s.parallel)
        ? el("button", { class: "cx-pill quiet", type: "button",
          title: "Let both agents inspect the project and draft their own plans in parallel first, then discuss",
          onclick: () => editStep(n, { parallel_first: true }) }, icon("columns", "small"), "Plan in parallel first")
        : null;
      const parallelToggle = planned && n > 0 && !talkers.length
        ? el("button", { class: "cx-pill quiet", type: "button", title: step.parallel ? "Run after the step above instead" : "Run in parallel with the step above",
          onclick: () => editStep(n, { parallel: !step.parallel }) }, step.parallel ? "Parallel" : "After prev")
        : null;
      const mark = step.state === "done" ? icon("check", "good") : step.state === "failed" ? icon("x", "bad")
        : step.state === "running" ? el("span", { class: "cx-orb small" }) : el("span", { class: "cx-run-n" }, String(n + 1));
      return el("li", { class: `cx-run-step ${step.state}` }, el("span", { class: "cx-run-mark" }, mark),
        el("div", { class: "cx-run-main" },
          el("div", { class: "cx-run-line" }, picker, talkers.length ? null : stepEffortPill(run, n, step, model, null, editable(step)), kind, !planned ? stageTag : (parallelFirstBtn || parallelToggle), rounds,
            STEP_STATE[step.state] && !planned ? el("small", {}, STEP_STATE[step.state]) : null,
            el("span", { class: "spacer" }),
            planned && run.steps.length > 2 ? el("button", { class: "cx-icon-btn", type: "button", title: "Remove this step", onclick: () => editStep(n, { remove: true }) }, icon("x")) : null),
          task));
    });
    const hasParallel = run.steps.some((s) => s.parallel);
    const soloDiscuss = run.steps.length === 1 && (run.steps[0].with || []).length >= 2;
    const planTitle = soloDiscuss
      ? `Discussion between ${run.steps[0].with.length} agents`
      : hasParallel
        ? `${run.steps.length} steps · parallel + follow-up`
        : `${run.steps.length} ${run.steps.length === 1 ? "step" : "steps"}, one after another`;
    const runLabel = soloDiscuss
      ? "Start discussion"
      : `Run ${run.steps.length} ${run.steps.length === 1 ? "step" : "steps"}`;
    const node = el("div", { class: `cx-run ${run.state}` },
      el("div", { class: "cx-run-head" }, icon("list"),
        el("b", {}, planTitle),
        el("span", { class: `cx-chip quiet state-${run.state}` }, RUN_STATE[run.state] || run.state)),
      el("ol", { class: "cx-run-steps" }, rows));
    if (planned) {
      const atOnce = el("input", { type: "checkbox", checked: !!(C.state && C.state.steps_at_once) });
      atOnce.addEventListener("change", async () => {
        const result = await call("codoh_steps_at_once", atOnce.checked);
        if (result && result.ok && C.state) C.state.steps_at_once = atOnce.checked;
      });
      node.append(el("div", { class: "cx-run-foot" },
        el("label", { class: "cx-run-check" }, atOnce, "Next time, run steps without asking"),
        el("span", { class: "spacer" }),
        el("button", { class: "btn small", type: "button", title: "Don't split: send the whole prompt directly to the current model",
          onclick: () => stepAction("single") }, "Send as one message"),
        el("button", { class: "btn small", type: "button", onclick: () => stepAction("cancel") }, "Cancel"),
        el("button", { class: "btn small primary", type: "button", onclick: () => stepAction("run") }, icon("send"), runLabel)));
    }
    return node;
  }

  /* A step: who does it and how it went; its messages and cards inside. A finished step folds
     to one line (open it to see them). */
  function stepNode(item) {
    const by = item.by || {};
    const run = currentRun();
    const now = run && run.steps[run.current] && run.steps[run.current].item === item.id;
    const choosing = now && ["failed", "stopped"].includes(run.state);
    // The last step's answer is what the run was for (the summary, the plan): it stays open when
    // it's done, and folds only when you fold it (story 263). The others fold when done.
    const last = item.n === item.of;
    const isOpen = () => (last ? !C.closedSteps.has(item.id) : C.openSteps.has(item.id));
    const open = isOpen();
    const [kindLabel] = KINDS[item.kind_of] || KINDS.change;
    const turn = item.state === "running" && item.speaker ? (item.speaker === "final" ? "Writing the agreed plan" : `${item.speaker}'s turn`) : "";
    const status = item.state === "done" ? `Done in ${elapsed(item.seconds)}` : item.worker_status || turn || STEP_STATE[item.state] || "";
    const round = item.rounds && item.state !== "done" ? ` · round ${item.round} of ${item.rounds}` : "";
    const folded = !item.parallel && (item.state === "done" || item.state === "skipped" || item.state === "moved");
    const section = el("section", { class: `cx-step ${item.state}${folded && !open ? " folded" : ""}`, "data-step": item.id });
    const head = el("button", { class: "cx-step-head", type: "button", "aria-expanded": String(!folded || open),
      onclick: () => {
        const host = head.closest(".cx-step");
        if (!host || !folded) return;
        const set = last ? C.closedSteps : C.openSteps;
        if (set.has(item.id)) set.delete(item.id); else set.add(item.id);
        host.classList.toggle("folded", !isOpen());
        head.setAttribute("aria-expanded", String(isOpen()));
      } },
    avatar(by),
    el("span", { class: "cx-step-who" }, el("small", {}, `Step ${item.n} of ${item.of} · ${kindLabel}${round}`),
      el("b", {}, folded && item.summary ? item.summary : item.name || modelName(by))),
    el("span", { class: "spacer" }),
    el("small", { class: "cx-step-state" }, item.state === "running" ? el("span", { class: "cx-orb small" }) : null, status),
    folded ? icon("chev", "cx-step-chev") : null);
    section.append(head);
    if (item.parallel) {
      const curMode = item.mode || (C.chat && C.chat.mode) || "plan";
      const curEffort = item.effort !== undefined ? item.effort : ((C.chat && C.chat.effort) || "");
      const modeInfo = MODES.find((m) => m[0] === curMode) || MODES[0];
      const effInfo = effortInfo(by, curEffort);
      const who = item.name || modelName(by);
      const locked = item.state === "done" || item.state === "skipped";
      const modeBtn = el("button", {
        class: `cx-pill small mode-${curMode}`,
        type: "button",
        disabled: locked,
        title: `How ${who} may act: ${modeInfo[2]}`,
        onclick: (e) => {
          e.stopPropagation();
          popover(e.currentTarget, [{
            title: `How ${who} may act`,
            options: modes().map(([value, label, line, ic]) => ({
              label, line, icon: ic, selected: curMode === value, danger: value === "full",
              run: () => configure({ section: item.id, mode: value }),
            })),
          }], "down");
        },
      }, icon(modeInfo[3], "small"), modeInfo[1], !locked ? icon("down", "small") : null);
      const effBtn = el("button", {
        class: `cx-pill small${effInfo.none ? " none" : ""}`,
        type: "button",
        disabled: locked,
        title: effInfo.none ? effInfo.title : `How hard ${who} thinks`,
        onclick: (e) => {
          e.stopPropagation();
          popover(e.currentTarget, [effortSection(by, curEffort, (value) => configure({ section: item.id, effort: value }), `How hard ${who} thinks`)], "down");
        },
      }, icon("gauge", "small"), effInfo.short || effInfo.label, !locked ? icon("down", "small") : null);
      section.append(el("div", { class: "cx-pane-controls" }, modeBtn, effBtn));
    }
    section.append(el("p", { class: "cx-step-task" }, item.task), el("div", { class: "cx-step-body" }));
    if (item.error) section.append(el("div", { class: "cx-error" }, icon("alert"), el("div", {}, el("b", {}, "This step didn't work"), el("p", {}, item.error))));
    if (choosing) {
      const step = run.steps[run.current];
      section.append(el("div", { class: "cx-step-actions" },
        el("button", { class: "btn small primary", type: "button", onclick: () => stepAction("retry") }, icon("refresh"), run.state === "stopped" ? "Continue" : "Retry"),
        el("button", { class: "btn small", type: "button", onclick: (e) => stepModelMenu(e.currentTarget, run.current, step) }, "Another model"),
        el("button", { class: "btn small", type: "button", onclick: () => stepAction("skip") }, "Skip"),
        el("button", { class: "btn small", type: "button", onclick: () => stepAction("stop") }, "Stop")));
    } else if (now && item.state === "running" && run.state === "running" && run.steps.length > 1) {
      section.append(el("div", { class: "cx-step-actions" },
        el("button", { class: "btn small ghost", type: "button", title: "Stop this step and go on with the next one",
          onclick: () => stepAction("skip") }, "Skip this step")));
    }
    return section;
  }


  /* ---------- Find (Ctrl+F) in the chat and in Preview (story 257) ----------
     The matches are lit with CSS highlights, so nothing in the page changes and a chat that
     goes on growing keeps them. Ctrl+F finds in Preview when you were last there, else in the
     chat; Enter goes to the next, Shift+Enter back, Esc closes. Folded steps aren't searched. */

  const CAN_FIND = typeof CSS !== "undefined" && CSS.highlights && typeof Highlight === "function";

  function findRoot(scope) {
    if (scope === "term") return C.termOpen ? $("#cx-term-out") : null;
    return scope === "preview" ? ($("#cx-pane-preview .cx-pv-group.focused .cx-prev-body") || $("#cx-pane-preview .cx-prev-body")) : $("#cx-thread");
  }

  function openFind(scope, exactly = false) {
    if (scope !== "chat" && !findRoot(scope)) scope = "chat";
    if (scope === "chat") drawAbove(Infinity);
    const query = C.find && !exactly ? C.find.query() : C.lastFind || "";
    closeFind(false);
    C.lastFind = query;
    C.find = Find.bar({ exactly, query, label: { preview: "Find in this file", term: "Find in the terminal" }[scope] || "Find in this chat", skip: ".cx-msg-hidden, button.cx-icon-btn",
      root: () => findRoot(scope), host: () => $({ preview: "#cx-pane-preview", term: "#cx-term-out" }[scope] || "#cx-scroll"),
      closed: (back, words) => { C.lastFind = words; C.find = null; if (back && scope === "chat") focusComposer(); if (back && scope === "term" && $("#cx-term-in")) $("#cx-term-in").focus(); } });
    if (C.find) C.find.scope = scope;
  }

  const closeFind = (back = true) => { if (C.find) C.find.close(back); };
  const findStep = (by) => { if (C.find) C.find.step(by); };
  /* The chat or the file changed under it: the matches again, at the same place. */
  const findAgain = (scope) => { if (C.find && C.find.scope === scope) C.find.again(); };

  /* ---------- the page ---------- */

  function root() { return $("#codoh"); }

  function render() {
    const page = root();
    if (!page) return;
    tellShown();
    if (UP) {
      if (C.chat) page.replaceChildren(main()); else UP.CodohBeside.close();
      return;
    }
    if (!C.chat && window.CodohBeside && window.CodohBeside.on()) {  // the main one is gone: the other takes its place
      const id = window.CodohBeside.id();
      window.CodohBeside.close(false);
      if (id) { openChat(id); return; }
    }
    if (C.arrangingList) Arrange.stop();
    // the terminal's card stays as it is: what you're typing there, how far you scrolled
    for (const node of [...page.children]) if (node !== C.termEl) node.remove();
    page.prepend(side(), main(), inspectorPanel(), ...splitters(),
      el("div", { class: "cx-scrim", onclick: () => { C.sideOpen = false; page.classList.remove("side-open"); } }));
    page.classList.toggle("side-open", C.sideOpen);
    applySizes();
    page.classList.toggle("changes-open", C.changesOpen && !!C.chat);
    page.classList.toggle("inspector-open", C.changesOpen && !!C.chat);
    if (C.chat && C.changesOpen) renderInspectorTab();
    placeTerminal();
    drawNeeds();
    if (C.chat && C.termOpen) syncTerminal(false);
  }

  /* ---------- the panes' sizes (story 234) ---------- */

  const narrow = () => window.matchMedia(NARROW).matches;

  /* The widths as CSS variables, kept inside what the window has room for: the chat keeps
     CHAT_MIN px. */
  function applySizes() {
    const page = root();
    if (!page || UP) return;
    if (window.CodohBeside) window.CodohBeside.fit();
    const total = page.clientWidth || window.innerWidth;
    const hidden = C.sideHidden && !!C.chat && !narrow();
    const sideW = hidden ? 0 : Split.clamp(C.sideW, 200, Math.min(480, total - CHAT_MIN));
    const inspW = narrow() ? Split.clamp(C.inspW, 300, total * 0.92) : Split.clamp(C.inspW, 300, total - sideW - CHAT_MIN);
    page.style.setProperty("--cx-side-w", `${sideW}px`);
    page.style.setProperty("--cx-insp-w", `${inspW}px`);
    page.classList.toggle("side-hidden", hidden);
    page.classList.toggle("insp-max", C.inspMax && C.changesOpen && !!C.chat);
    const toggle = $("#cx-side-toggle");
    if (toggle) {
      toggle.title = hidden || narrow() ? "Show chats (Ctrl+B)" : "Hide chats (Ctrl+B)";
      const others = ((C.state || {}).chats || []).filter((c) => c.id !== C.chatId);
      toggle.dataset.dot = hidden ? (others.some((c) => c.waiting) ? "waiting" : others.some((c) => c.running) ? "running" : "") : "";
    }
    const expand = $("#cx-insp-expand");
    if (expand) {
      expand.title = C.inspMax ? "Back to the chat (Esc)" : "Use the whole page";
      expand.replaceChildren(icon(C.inspMax ? "shrink" : "expand"));
    }
  }

  function splitters() {
    const page = root();
    const sideBar = Split.attach(el("div", { class: "cx-split cx-split-side" }), {
      axis: "x", label: "Resize the chats list", min: 200,
      max: () => Math.min(480, page.clientWidth - CHAT_MIN),
      get: () => C.sideW,
      set: (px) => { C.sideW = px; page.style.setProperty("--cx-side-w", `${Math.max(0, px)}px`); },
      done: (px) => { C.sideW = px; store("abdoh.codoh.sideW", String(Math.round(px))); applySizes(); },
      reset: () => { C.sideW = SIDE_W; store("abdoh.codoh.sideW", String(SIDE_W)); applySizes(); },
      snap: { below: 150, close: () => setSideHidden(true) },
    });
    const inspBar = Split.attach(el("div", { class: "cx-split cx-split-insp" }), {
      axis: "x", grows: -1, label: "Resize the panel", min: 300,
      max: () => (narrow() ? page.clientWidth * 0.92 : page.clientWidth - (C.sideHidden && C.chat ? 0 : C.sideW) - CHAT_MIN),
      get: () => C.inspW,
      set: (px) => { C.inspW = px; page.style.setProperty("--cx-insp-w", `${Math.max(0, px)}px`); },
      done: (px) => { C.inspW = px; store("abdoh.codoh.inspW", String(Math.round(px))); applySizes(); },
      reset: () => { C.inspW = INSP_W; store("abdoh.codoh.inspW", String(INSP_W)); applySizes(); },
      snap: { below: 240, close: () => { C.inspW = Number(store("abdoh.codoh.inspW")) || INSP_W; closeInspector(); applySizes(); } },
    });
    return [sideBar, inspBar];
  }

  function setSideHidden(hidden) {
    if (narrow()) {  // a small window: the list is an overlay
      C.sideOpen = !hidden;
      root().classList.toggle("side-open", C.sideOpen);
      return;
    }
    C.sideHidden = hidden;
    if (!hidden) C.sideW = Math.max(C.sideW, 200);
    store("abdoh.codoh.sideHidden", hidden ? "1" : "0");
    applySizes();
  }

  function toggleSide() {
    if (narrow()) setSideHidden(C.sideOpen);
    else setSideHidden(!C.sideHidden);
  }

  function toggleExpand(on = !C.inspMax) {
    C.inspMax = on;
    applySizes();
  }

  /* The app's own menu: the phone app, Abdoh, spoken alerts, themes, settings. It's next to the
     name, and above the chat while the chats list is hidden. */
  function appMenuButton(cls = "") {
    return el("button", { class: `cx-icon-btn cx-app-menu ${cls}${App.update ? " has-update" : ""}`, type: "button", title: "Codoh menu",
      "aria-label": "Codoh menu", "aria-haspopup": "menu", onclick: appMenu }, icon("dots"));
  }

  /* The box's ⋯: what belongs to talking with the agent (usage, context, skills, commands);
     the chat's ⋯ is about the chat, the Codoh menu about the app. Its dot: a plan near its limit. */
  function markBoxMore() {
    const btn = $("#cx-box-more");
    if (!btn) return;
    const top = (C.state || {}).usage_top;
    const near = Boolean(top && top.used >= 0.9);
    btn.classList.toggle("usage-near", near);
    // Full access is never out of sight: with its pill hidden, the ⋯ has its colour
    const pill = $("#cx-mode-pill"), tune = $("#cx-tune-pill");
    const full = Boolean(C.chat && C.chat.mode === "full" && !(pill && pill.offsetParent) && !(tune && tune.offsetParent));
    btn.classList.toggle("mode-full", full);
    btn.title = full ? "Full access is on · More" : near ? `More · ${top.name} has used ${Math.round(top.used * 100)}% of its ${top.label.toLowerCase()} limit` : "More: usage, context, skills, commands";
  }

  function boxMenu(e) {
    C.nextMenu = "box"; C.nextMenuAt = Date.now();  // its name, for mods (story 325)
    const anchor = e.currentTarget;
    const ctx = C.context;
    const who = agentName(C.chat);
    const agents = subagents();
    const working = agents.filter(busyAgent).length;
    const line = {
      usage: { label: "Usage", icon: "gauge", line: usageLine(), run: () => openUsage(anchor) },
      spending: { label: "Spending", icon: "coins", line: "What the tokens are worth: a day, a week, a month", run: () => openSpending() },
      compact: { label: "Compact now", icon: "shrink", line: "Sum up the chat so far, to free the context", run: () => compactNow() },
      skills: { label: "Skills", icon: "sparkle", line: `${who}'s skills and commands; add one`, run: () => openSkills() },
      commands: { label: "Commands", icon: "command", line: "Every / command (or type / in the box)", run: () => slashFromMenu() },
      afresh: { label: "Start afresh", icon: "refresh", line: `/clear: ${who} forgets this chat, the messages stay`, run: () => clearChat() },
      context: { label: "Context", icon: "list", line: ctx ? `${ctx.percent}% full · ${tok(ctx.used)} of ${tok(ctx.size)} tokens` : "How full the chat's context is", run: () => openContext(anchor) },
      ...pillLines(anchor),
    };
    const menu = CL.box().menu;
    const names = [...noRoom(), ...menu].filter((n) => n !== "agents");  // it has its own line, first
    // the context's line is there with its ring on the bar too
    if (!names.includes("context")) names.splice(names.indexOf("spending") + 1 || names.length, 0, "context");
    popover(anchor, [{ options: [
      agents.length ? { label: "Agent map", icon: "agents", run: () => openAgents(anchor),
        line: `${agents.length} agent${agents.length === 1 ? "" : "s"}${working ? ` · ${working} working` : ""}` } : null,
      ...names.map((name) => line[name]),
      !C.editing && typedMessage().trim() ? { label: "Send later…", icon: "clock", line: "Or right-click the send button", run: () => laterMenu(anchor) } : null,
      typedMessage().trim() ? { label: "Save as a prompt", icon: "bookmark", line: "What's in the box, to use again", run: () => promptForm({ text: typedMessage() }) } : null,
      { label: "Your prompts", icon: "bookmark", line: "Texts you use often: change them, or save a new one", run: () => openPrompts() },
      { label: "Customize this bar", icon: "arrange", line: "Move its buttons, or hide them in here", run: () => CL.open() },
    ] }], "up");
  }

  /* The bar's buttons as lines of the ⋯ menu, with what's set now (story 342A). */
  function pillLines(anchor) {
    const at = { currentTarget: anchor };
    const chat = C.chat;
    const mode = MODES.find((m) => m[0] === chat.mode) || MODES[0];
    const where = whereOf(chat), effort = effortInfo(chat);
    return {
      model: { label: `Model · ${C.queueTarget ? `Next → ${C.queueTarget.name}` : modelName(chat)}`, dot: chat.agent, run: () => modelMenu(at) },
      access: { label: `Access · ${mode[1]}`, icon: mode[3], line: mode[2], run: () => modeMenu(at) },
      where: { label: `Where · ${where[0] === "local" && away() ? `On ${CM.nameOf(away())}` : where[1]}`, icon: where[3], run: () => whereMenu(at) },
      effort: { label: `Effort · ${effort.none || effort.label === "Effort" ? "Auto" : effort.label}`, icon: "gauge", line: effort.title, run: () => effortMenu(at) },
      route: C.running ? { label: `While it works · ${ROUTES[C.route].label}`, icon: ROUTES[C.route].icon, line: "Where a message goes now", run: () => routeMenu(anchor, C.route, (r) => { C.route = r; updateSend(); }) } : null,
      attach: { label: "Attach files", icon: "clip", line: "Files or images (or paste, or drop them)", run: pickAttachments },
      call: { label: "Voice call", icon: "call", line: "Talk with Codoh", run: () => window.CodohCall && window.CodohCall.toggle() },
      mic: { label: "Voice input", icon: "mic", line: "Speech to text", run: toggleDictation },
      improve: { label: improves.state() === "better" ? "Back to your own words" : "Improve the prompt", icon: "wand", line: "Clearer and better ordered, nothing left out", run: () => improves.press() },
    };
  }

  /* ---------- the bar in your order (story 342A) ---------- */

  const BAR = { route: "cx-route-pill", agents: "cx-agents", model: "cx-model-pill", access: "cx-mode-pill", where: "cx-where-pill", effort: "cx-effort-pill", attach: "cx-attach", context: "cx-ctx", improve: "cx-improve", call: "cx-call", mic: "cx-mic" };
  const TUNED = ["access", "where", "effort"];
  const barNode = (name, root = document) => root.querySelector(`#${BAR[name] || `cx-do-${name}`}`);

  /* A line of the ⋯ menu that you put on the bar: its icon. */
  function doButton(name) {
    const [, label, ic] = CL.BOX.find((x) => x[0] === name);
    const run = { usage: openUsage, spending: openSpending, compact: () => compactNow(), skills: () => openSkills(), commands: slashFromMenu, afresh: () => clearChat() }[name];
    return el("button", { class: "cx-icon-btn", id: `cx-do-${name}`, type: "button", title: label, "aria-label": label, onclick: (e) => run(e.currentTarget) }, icon(ic));
  }

  /* Everything stays in the page, hidden or not, with the same ids: the shortcuts, the / commands
     and mods find it. ⋯ and Send have their own places. */
  function arrangeBar(root = document) {
    const bar = root.querySelector("#cx-bar");
    if (!bar) return;
    const { left, right, menu } = CL.box();
    const node = (name) => barNode(name, bar) || doButton(name);
    for (const old of bar.querySelectorAll('[id^="cx-do-"]')) if (menu.includes(old.id.slice(6))) old.remove();
    const start = bar.querySelector(".cx-bar-left"), more = $("#cx-box-more") && bar.contains($("#cx-box-more")) ? $("#cx-box-more") : bar.querySelector(".cx-box-more");
    const tune = bar.querySelector("#cx-tune-pill"), send = bar.querySelector("#cx-send"), cancel = bar.querySelector("#cx-mic-cancel");
    const hidden = menu.filter((n) => BAR[n]);
    const focus = bar.contains(document.activeElement) ? document.activeElement : null;
    more.before(...left.map(node));
    send.before(...right.map(node), ...hidden.map(node));  // hidden ones: by Send, where a recording's mic shows
    for (const name of [...left, ...right]) node(name).removeAttribute("data-away");
    for (const name of hidden) node(name).setAttribute("data-away", "");
    const tuned = [...left, ...right].filter((n) => TUNED.includes(n));
    tune.toggleAttribute("data-away", !tuned.length);
    if (tuned.length) node(tuned[0]).before(tune);
    node("mic").before(cancel);
    start.classList.toggle("empty", !left.length);
    if (focus && focus !== document.activeElement && focus.isConnected) focus.focus({ preventScroll: true });
  }

  const tunedShown = () => { const { left, right } = CL.box(); return [...left, ...right].filter((n) => TUNED.includes(n)); };

  /* What had no room on the bar just now: it's in the ⋯ menu meanwhile. */
  function noRoom() {
    const over = (id) => { const n = $(`#${id}`); return Boolean(n && n.classList.contains("cx-over")); };
    const { left, right } = CL.box();
    return [...left, ...right].filter((n) => over(BAR[n] || `cx-do-${n}`) || (TUNED.includes(n) && over("cx-tune-pill")));
  }

  /* The / menu from the box's ⋯: a "/" where a command can start. */
  function slashFromMenu() {
    const box = $("#cx-input");
    if (!box) return;
    const text = box.value;
    box.value = text && !text.endsWith("\n") ? `${text}\n/` : `${text}/`;
    box.focus();
    box.setSelectionRange(box.value.length, box.value.length);
    box.dispatchEvent(new Event("input"));
  }

  /* ---------- how much of each plan is used (story 293) ---------- */

  function usageLine() {
    const top = (C.state || {}).usage_top;
    if (!top) return "How much of each plan is used";
    const pct = Math.round(top.used * 100);
    return pct >= 50 ? `${top.name}: ${pct}% of the ${top.label.toLowerCase()} limit` : "All plans are fine";
  }

  function soon(at) {
    const s = Math.max(0, Number(at || 0) - Date.now() / 1000);
    if (!at) return "";
    if (s < 60) return "resets in a moment";
    const mins = Math.round(s / 60);  // rounded once: never "2 h 60 min"
    if (mins < 60) return `resets in ${mins} min`;
    if (s < 86400) { const h = Math.floor(mins / 60), m = mins % 60; return `resets in ${h} h${m ? ` ${m} min` : ""}`; }
    const d = new Date(Number(at) * 1000);
    return `resets ${d.toLocaleDateString(undefined, { weekday: "short" })} ${d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}`;
  }

  function sinceWords(at) {
    const s = Math.max(0, Date.now() / 1000 - Number(at || 0));
    if (s < 60) return "just now";
    if (s < 3600) return `${Math.round(s / 60)} min ago`;
    if (s < 86400) return `${Math.round(s / 3600)} h ago`;
    return `${Math.round(s / 86400)} d ago`;
  }

  function usageCard(plan) {
    const rows = (plan.windows || []).map((w) => {
      const pct = w.used == null ? null : Math.round(w.used * 100);
      const off = w.status === "off";  // Antigravity: this limit doesn't apply now (story 305)
      const level = off ? "off" : w.status === "rejected" || (pct != null && pct >= 100) ? "full" : pct != null && pct >= 80 ? "warn" : "";
      const words = off ? "Not in use now" : pct != null && pct >= 100 ? "Used up" : pct != null ? `${pct}% used` : w.status === "rejected" ? "Used up" : w.status === "warning" ? "Close to the limit" : "Fine so far";
      return el("div", { class: `cx-use-row ${level}`, title: w.note || "" },
        el("div", { class: "cx-use-words" }, el("b", {}, w.label), el("span", {}, [words, soon(w.resets_at)].filter(Boolean).join(" · "))),
        el("div", { class: "cx-use-bar", role: "meter", "aria-label": `${plan.name} ${w.label}`, "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(pct ?? 0) },
          el("i", { style: `width:${pct == null ? (w.status === "rejected" ? 100 : 0) : Math.min(100, pct)}%` })));
    });
    const extra = [];
    if (plan.credits != null) extra.push(el("div", { class: "cx-use-credit" }, el("b", {}, `$${Number(plan.credits).toFixed(2)}`), " of credit left"));
    if (plan.limited_until) extra.push(el("p", { class: "cx-use-note full" }, `Used up: ${soon(plan.limited_until) || "for now"}.`));
    if (plan.note) extra.push(el("p", { class: "cx-use-note" }, plan.checking ? "Asking…" : plan.note));
    return el("div", { class: "cx-use-card" },
      el("div", { class: "cx-use-head" }, el("span", { class: `cx-dot ${AGENT_OF[plan.account] || plan.account}` }), el("b", {}, plan.name),
        el("small", {}, plan.account === "openrouter" ? "your key" : plan.plan ? `${plan.plan} plan` : "your plan"),
        el("span", { class: "spacer" }), plan.seen_at ? el("small", { class: "cx-use-when" }, sinceWords(plan.seen_at)) : null),
      ...rows, ...extra);
  }

  const AGENT_OF = { claude: "claude", chatgpt: "codex", gemini: "antigravity", openrouter: "opencode" };

  /* Above an anchor low on the page (the box), under one high up (a top bar). */
  const sideOf = (anchor) => (anchor.getBoundingClientRect().top > window.innerHeight / 2 ? "up" : "down");

  /* A panel that stays put while its content changes: drawn again only when what it shows
     differs, and placed again only when its height did. */
  function steadyDraw(panel, anchor, where, children) {
    const sig = children.map((node) => node.outerHTML).join("");
    if (panel._sig === sig) return;
    panel._sig = sig;
    const before = panel.offsetHeight;
    panel.replaceChildren(...children);
    if (!panel.isConnected || panel.offsetHeight !== before) place(panel, anchor, where);
  }

  /* Usage: what Codoh knows shows at once (Codoh asks ahead, in the background); it asks again
     and keeps the panel up to date while it's open, without drawing it again for nothing. */
  function openUsage(anchor) {
    const where = sideOf(anchor);
    const panel = el("div", { class: "cx-menu cx-usage", role: "dialog", "aria-label": "Usage of your plans" });
    closeMenu();
    const paint = (data) => {
      const plans = data ? data.plans || [] : [];
      const refreshBtn = el("button", { class: "btn small", type: "button", onclick: () => ask(true) }, icon("refresh", "small"), "Refresh");
      steadyDraw(panel, anchor, where, [
        el("div", { class: "cx-menu-title" }, "Usage of your plans"),
        ...(!data ? [el("p", { class: "cx-use-note" }, "Checking…")]
          : plans.length ? plans.map(usageCard) : [el("p", { class: "cx-use-note" }, "No plan is connected yet: connect one in Settings → AI.")]),
        el("div", { class: "cx-use-foot" }, el("small", {}, !data || data.checking ? "Asking your plans…" : "Kept up to date while it's open"),
          el("span", { class: "cx-use-buttons" }, el("button", { class: "btn small", type: "button", onclick: openSpending }, icon("coins", "small"), "Spending"), refreshBtn))]);
    };
    let timer = 0;
    const ask = async (refresh) => {
      clearTimeout(timer);
      const data = await call("codoh_usage", refresh);
      if (!panel.isConnected) return;
      if (data) { C.usageData = data; paint(data); }
      // while a plan is being asked: soon, to show its answer; else ask again (each plan says
      // how often it may be asked: Claude's tiny reply at most every 10 min)
      timer = data && data.checking ? setTimeout(() => ask(false), 1500) : setTimeout(() => ask(true), 30000);
    };
    paint(C.usageData || null);
    ask(true);
  }

  /* Spending: what each plan's tokens are worth (spending.js, shared with the phone app). */
  function openSpending() {
    closeMenu();
    const page = window.CodohSpending.panel({ load: (days) => call("codoh_spending", ...(days || [])), pay: async (account, price) => {
      const r = await call("codoh_plan_price", account, price);
      if (r && r.ok === false) toast(r.error, true);
      return r;
    } });
    openModal({ title: "Spending", wide: true, body: page.node, onClose: page.stop });
  }

  /* What it says about the phone and Abdoh. It opens with what was known last, asks, and these two
     lines change where they are if that's no longer so. */
  const SAYS = {
    phone: () => {
      const phone = App.phoneState || {};
      const shared = Boolean(phone.tailscale && phone.tailscale.shared);
      return phone.running ? (shared ? "On: your phone can reach Codoh" : "On, but only on this computer") : "Off";
    },
    abdoh: () => {
      const link = App.abdohLink || {};
      return link.connected ? `Connected${link.version ? ` to v${link.version}` : ""}` : "Not running: Codoh works on its own";
    },
  };

  function statusChanged() {
    for (const node of C.menu ? C.menu.menu.querySelectorAll("small[data-says]") : []) {
      const now = SAYS[node.dataset.says]();
      if (node.textContent !== now) node.textContent = now;
    }
  }

  function appMenu(e) {
    C.nextMenu = "app"; C.nextMenuAt = Date.now();  // its name, for mods (story 325)
    const button = e.currentTarget, link = App.abdohLink || {};
    const settings = (tab) => () => window.openCodohSettings(tab);
    const lines = {
      phone: { label: "Phone app", icon: "phone", run: settings("phone"), line: SAYS.phone(), says: "phone" },
      abdoh: link.installed && link.enabled ? { label: "Abdoh", icon: "link", run: settings("abdoh"), line: SAYS.abdoh(), says: "abdoh" } : null,
      alerts: { label: App.voiceOn ? "Mute spoken alerts" : "Turn on spoken alerts", icon: App.voiceOn ? "volume" : "mute", run: toggleVoice,
        line: App.voiceOn ? "Codoh says when it needs you or is done" : "Codoh stays quiet" },
      tools: { label: "Tools", icon: "wrench", line: "Issues, MCP servers, races, secrets and more", run: () => popover(button, [{ options: window.CodohWorkbench.tools }], "down", "tools") },
      spending: { label: "Spending", icon: "coins", line: "What your AIs' tokens are worth", run: openSpending },
      themes: { label: "Themes", icon: "palette", line: CodohThemes.find(App.theme) ? CodohThemes.find(App.theme).name : "Follows Windows", run: settings("themes") },
      customize: { label: "Customize the window", icon: "arrange", line: "Move, name and hide what's in it", run: () => CL.open() },
      settings: { label: "Settings", icon: "sliders", line: "Ctrl+,", run: settings("ai") },
    };
    popover(e.currentTarget, [
      { options: [
        App.update && !CL.active() ? { label: `Codoh ${App.update.version} is out`, icon: "refresh", line: "Install it: it takes a minute", run: settings("general") } : null,
        ...Arrange.list("app", CL.APP.map(([name]) => name), undefined, { all: CL.active() }).filter((name) => lines[name]).map((name) => ({
          ...lines[name], label: Arrange.label("app", name, lines[name].label), item: name, away: Arrange.hidden("app").has(name) })),
      ] },
      { empty: App.version ? `Codoh v${App.version}` : "Codoh" },
    ], "down");
    window.CodohShell.refreshStatus();
  }

  /* The list's projects and chats, drawn again only when they'd look different: it stays where it
     was scrolled to, and the search box above it keeps its words. */
  /* ---------- in the messages of every chat (ABDOH_EPIC_27.md) ---------- */

  const searchPlaces = () => ((C.state || {}).machines || []).filter((m) => m.online && (m.can || []).includes("search")).map((m) => m.id);
  const messageSearch = (show) => window.CodohChatSearch.make({ ask: (typed, before, machine) => call("codoh_search", typed, before, machine), machines: searchPlaces, show });
  const inMessages = messageSearch(() => drawFound());
  const foundBox = el("div", { class: "cx-found", role: "group", "aria-label": "In the messages" });
  const folderOf = (path) => CM.plain(path).split(/[\\/]/).filter(Boolean).pop() || "";

  const withFound = (list) => { list.append(foundBox); return list; };

  function drawFound() {
    const look = inMessages, row = (chat, hit) => el("button", { class: "cx-found-hit", type: "button", title: "Open the chat here", onclick: () => goToMessage(chat.chat, hit.item, look.typed) },
      el("span", {}, el("b", {}, hit.kind === "user" ? "You: " : ""), ...Find.mark(hit.text, look.typed)));
    foundBox.replaceChildren(...(!look.on() ? [] : [
      el("div", { class: "cx-found-head" }, "In the messages", look.busy ? el("span", { class: "cx-spin" }) : null),
      ...look.chats.map((c) => el("div", { class: "cx-found-chat" },
        el("div", { class: "cx-found-title" }, chatLogo(c), el("b", {}, c.title || "New chat"),
          c.archived ? el("small", { class: "cx-found-archived" }, "Archived") : null, el("small", {}, folderOf(c.folder))),
        ...c.hits.map((hit) => row(c, hit)))),
      !look.busy && !look.chats.length ? el("p", { class: "cx-side-empty" }, "Nothing in the messages.") : null,
      !look.busy && look.older() ? el("button", { class: "btn small", type: "button", onclick: () => { look.more(); drawFound(); } }, "Search older ones") : null,
    ].filter(Boolean)));
  }

  /* The chat at that message, with Ctrl+F's marks on the words. */
  async function goToMessage(chatId, item, words) {
    const page = pageFor(chatId);
    if (page !== window.Codoh) { page.goToMessage(chatId, item, words); return; }
    await openChat(chatId);
    if (C.chatId !== chatId || !C.chat) return;
    showItem(item);
    C.lastFind = words;
    openFind("chat", true);
    const node = C.nodes.get(item) || C.nodes.get((C.items.get(item) || {}).parent);
    if (C.find && node) C.find.within(node);
  }

  /* ---------- the chats that need you (ABDOH_EPIC_27.md) ---------- */

  /* Those that wait for you first, then the ones that finished since you looked. */
  function wanted() {
    const chats = ((C.state || {}).chats || []).filter((c) => c.kind !== "theme" && !c.offline), of = (mark) => chats.filter((c) => chatMark(c) === mark);
    return [...of("needs"), ...of("done")];
  }

  function nextWanted() {
    const here = window.Codoh.chatId(), all = wanted(), next = all[(all.findIndex((c) => c.id === here) + 1) % all.length];
    if (next && next.id !== here) go(next.id); else toast(next ? "Only this chat needs you." : "Nothing needs you.");
  }

  const needButton = (cls = "") => el("button", { class: `cx-need-you ${cls}`, type: "button", hidden: true, title: "Go to the next one (Ctrl+J)", onclick: nextWanted });

  /* "2 need you", over the list and in the top bar while the list is hidden: only when it's so. */
  function drawNeeds() {
    const here = onScreen();
    const n = ((C.state || {}).chats || []).filter((c) => chatMark(c) === "needs" && !here.includes(c.id) && c.kind !== "theme" && !c.offline).length;
    for (const node of document.querySelectorAll(".cx-need-you")) {
      node.hidden = !n;
      const said = n === 1 ? "1 needs you" : `${n} need you`;
      if (n && node.textContent !== said) node.textContent = said;
    }
  }

  function drawList() {
    drawNeeds();
    const list = $(".cx-projects");
    if (!list || C.arrangingList || list.querySelector(".ip-lifted")) return;
    const next = projects();
    if (next.dataset.key === list.dataset.key) return;
    const top = list.scrollTop, held = list.contains(document.activeElement) && document.activeElement.dataset.chat;
    const found = foundBox.contains(document.activeElement) ? document.activeElement : null;
    list.replaceWith(withFound(next));
    if (found) found.focus({ preventScroll: true });
    next.scrollTop = top;
    if (held) { const row = [...next.querySelectorAll(".cx-chat")].find((b) => b.dataset.chat === held); if (row) row.focus(); }
  }

  /* A chat began, waits for you, ended or got another name, in the background or from the phone. */
  async function chatsChanged(given = null) {
    const state = given || await call("codoh_state");
    if (!state) return;
    C.state = state;
    CM.known(state);
    noteModels(state.models_key);
    drawList();
    applySizes();
    drawPlace();
    // the chat you had open is on another computer, and that one answers now
    if (!C.chat && !C.opening && CM.idOf(C.chatId) && state.chats.some((c) => c.id === C.chatId && !c.offline)) openChat(C.chatId, { force: true });
    if (window.CodohBeside) window.CodohBeside.chatsChanged(state);
  }

  setInterval(() => {  // how long ago goes on
    for (const node of document.querySelectorAll(".cx-chat small[data-at]")) node.textContent = ago(Number(node.dataset.at));
  }, 30000);

  function projects() {
    const state = C.state || { folders: [], chats: [] };
    const filter = C.filter.toLowerCase();
    const byFolder = new Map();
    for (const f of state.folders) byFolder.set(f.path, { folder: f, chats: [] });
    for (const chat of state.chats) {
      if (chat.kind === "theme") continue;  // a theme's chat opens from Settings → Themes
      if (filter && !String(chat.title).toLowerCase().includes(filter)) continue;
      const home = projectOf(chat);
      if (!byFolder.has(home)) byFolder.set(home, { folder: { path: home, name: home.split(/[\\/]/).pop(), exists: true }, chats: [] });
      byFolder.get(home).chats.push(chat);
    }
    const all = [...byFolder.values()];
    const pinned = pins("chats");
    const rank = (chat) => { const i = pinned.indexOf(chat.id); return i < 0 ? pinned.length : i; };
    for (const g of all) g.chats.sort((a, b) => rank(a) - rank(b));  // the pinned ones first, the rest stay latest first
    const by = new Map(all.map((g) => [g.folder.path, g]));
    const zones = projectZones(all.map((g) => g.folder));
    const away = new Set(filter ? [] : unseen()), out = all.filter((g) => away.has(g.folder.path)).length;  // a search shows the hidden ones too
    const groups = [...zones.pinned, ...zones.rest].map((path) => by.get(path)).filter((g) => (g.chats.length || !filter) && !away.has(g.folder.path));
    const gone = all.filter((g) => away.has(g.folder.path)), card = hiddenCardNow();
    const shows = !filter && (CL.active() || card.when === "always" || (card.when === "some" && out > 0));
    C.unsent = drafts.chats();
    const cards = groups.map(projectGroup);
    if (shows) cards.splice(Math.min(card.at, cards.length), 0, hiddenCard(gone));
    const stored = filter ? 0 : archivedIn();
    const looks = groups.map(({ folder, chats }) => [folder.path, folder.name, folder.exists, placeOf(folder.path), zones.pinned.includes(folder.path), isShut(folder.path), chats.map((c) => [c.id, c.title, c.agent, c.id === C.chatId, chatMark(c), pinned.includes(c.id), Boolean(c.muted)])]);
    return el("div", { class: "cx-projects", "data-moves-in": "", "data-key": JSON.stringify([looks, filter, stored, out, shows, card, hiddenOpen(), CL.active(), gone.map((g) => [g.folder.name, g.chats.map(chatMark)]), window.CodohBeside ? window.CodohBeside.id() : ""]) }, groups.length ? null
      : el("p", { class: "cx-side-empty" }, filter ? "No titles match." : out ? "Every project is hidden." : "Open a folder to start your first chat."), ...cards,
    stored ? el("button", { class: "cx-archived", type: "button", onclick: openArchive }, icon("box", "small"), `Archived (${stored})`) : null);
  }

  /* ---------- a project is a card that folds; which ones are folded stays on this computer ---------- */

  const SHUT = "abdoh.codoh.shut";
  let shutNow = null;
  const shut = () => { if (!shutNow) { try { shutNow = new Set(JSON.parse(store(SHUT) || "[]")); } catch (e) { shutNow = new Set(); } } return shutNow; };
  const isShut = (path) => !C.filter && shut().has(path);  // a search looks into all of them

  function fold(paths, on) {
    for (const path of paths) shut()[on ? "add" : "delete"](path);
    store(SHUT, JSON.stringify([...shut()].slice(-500)));
    const held = document.activeElement && document.activeElement.dataset.project;
    drawList();
    const head = held && [...document.querySelectorAll(".cx-project-fold")].find((b) => b.dataset.project === held);
    if (head) head.focus({ preventScroll: true });
  }

  /* It waits for you: bright and still, with one soft pulse when that begins (a redrawn list
     doesn't pulse again). */
  const waits = new Map();
  function waitDot(chat) {
    const since = waits.get(chat.id) || performance.now();
    for (const id of waits.keys()) if (!C.state.chats.some((c) => c.id === id && c.waiting)) waits.delete(id);
    waits.set(chat.id, since);
    return el("span", { class: `cx-wait-dot${performance.now() - since < 300 ? " begins" : ""}`, title: `${agentName(chat)} waits for you` });
  }

  /* What a folded project still says: one of its chats needs you, works, or is done. */
  function foldedMark(chats) {
    const marks = chats.map(chatMark), needs = marks.filter((m) => m === "needs").length;
    if (needs) return el("small", { class: "cx-chat-needs" }, needs === 1 ? "Needs you" : `${needs} need you`);
    const busy = chats.find((chat) => chat.running);
    if (busy) return el("span", { class: "cx-folded-works", title: "A chat is working" }, chatLogo(busy, true));
    return marks.includes("done") ? el("small", { class: "cx-chat-done", title: "A chat finished since you last looked" }, "Done") : null;
  }

  /* ---------- hidden projects: out of the list, with their chats; the phone hides them too ---------- */

  const unseen = () => Arrange.value("projects").hidden || [];

  function hideProject(folder, on = true) {
    const rest = unseen().filter((path) => path !== folder.path);
    Arrange.set("projects", { hidden: on ? [...rest, folder.path] : rest });
    drawList();
    if (on) undoToast(`${folder.name} is hidden. Search still finds its chats.`, () => hideProject(folder, false));
  }

  /* The card with the hidden ones, among the projects where you put it: only there while something
     is hidden, always, or never (Customize; `options` of the list's layout). */
  const HIDDEN = ":hidden", HIDDEN_OPEN = "abdoh.codoh.hiddenOpen";
  function hiddenCardNow() {
    const { hidden_card: when = "some", hidden_at: at = "" } = Arrange.value("projects").options || {};
    return { when, at: at === "" ? Infinity : Number(at) || 0 };
  }
  function hiddenOption(change) {
    const { hidden_card, hidden_at, ...rest } = { ...(Arrange.value("projects").options || {}), ...change };
    const options = { ...rest, ...(hidden_card && hidden_card !== "some" ? { hidden_card } : {}), ...(hidden_at ? { hidden_at } : {}) };
    Arrange.set("projects", { options: Object.keys(options).length ? options : undefined });
  }
  const hiddenOpen = () => store(HIDDEN_OPEN) === "1";

  function hiddenCard(gone) {
    const open = CL.active() || hiddenOpen(), name = "Hidden projects";
    return el("div", { class: `cx-project cx-hidden-card${open ? "" : " shut"}` },
      el("div", { class: "cx-project-head" },
        el("button", { class: "cx-hidden-fold", type: "button", "aria-expanded": String(open), "aria-label": `${name} (${gone.length})`, title: "Nothing in them changed, and chats that work there go on. A new chat in one brings it back.",
          onclick: () => { store(HIDDEN_OPEN, open ? "" : "1"); drawList(); const again = $(".cx-hidden-fold"); if (again) again.focus({ preventScroll: true }); } },
          icon("down", "cx-caret"), icon("unseen"), el("span", {}, name), open ? null : foldedMark(gone.flatMap((g) => g.chats)), el("small", { class: "cx-project-count" }, String(gone.length)))),
      !open ? null : gone.length ? gone.map(({ folder, chats }) => el("div", { class: "cx-hidden-row", "data-hidden": folder.path, title: CM.plain(folder.path) },
        icon("folder", "small"), el("span", {}, folder.name), foldedMark(chats) || el("small", {}, plural(chats.length, "chat")),
        CL.active() ? null : el("button", { class: "cx-icon-btn", type: "button", title: "Show it in the list again", "aria-label": `Show ${folder.name} again`, onclick: () => hideProject(folder, false) }, icon("seen", "small"))))
        : el("p", { class: "cx-hidden-none" }, "None now. A project's ⋯ menu hides it."));
  }

  /* ---------- pinned projects and chats, and your order (story 343; codoh/pins.py for the phone) ---------- */

  const pins = (place) => (Arrange.value(place).zones || {}).pinned || [];

  function setPin(place, name, on) {
    const { pinned = [], ...more } = Arrange.value(place).zones || {};
    const rest = pinned.filter((n) => n !== name);
    if (more.rest) more.rest = [...(on ? [] : [name]), ...more.rest.filter((n) => n !== name)];
    Arrange.set(place, { zones: { ...more, pinned: on ? [...rest, name] : rest } });
    drawList();
  }

  const pinItem = (place, name, what) => (pins(place).includes(name)
    ? { label: "Unpin", icon: "pin", run: () => setPin(place, name, false) }
    : { label: "Pin", icon: "pin", line: `Keep this ${what} on top`, run: () => setPin(place, name, true) });

  /* The projects' paths: pinned, and the rest, latest first or as you arranged them. */
  const latestFirst = (folders) => [...folders.filter((f) => f.general), ...folders.filter((f) => !f.general)].map((f) => f.path);
  const projectZones = (folders) => Arrange.zones("projects", { pinned: [], rest: latestFirst(folders) });

  /* The list, turned into rows to arrange. */
  function arrangeList() {
    const state = C.state || {};
    const folders = (state.folders || []).filter((f) => !unseen().includes(f.path)), chats = (state.chats || []).filter((c) => c.kind !== "theme");
    const latest = latestFirst(folders), held = pins("chats").filter((id) => chats.some((c) => c.id === id));
    const mine = () => Boolean((Arrange.value("projects").zones || {}).rest);
    const more = (change) => {
      const pick = el("select", { class: "input", "aria-label": "Order of the projects" },
        el("option", { value: "" }, "Latest first"), el("option", { value: "mine" }, "My order"));
      const line = el("label", { class: "cx-list-sort" }, el("span", {}, "Projects"), pick);
      pick.addEventListener("change", () => change(["projects"], () => {
        const { rest, ...zones } = Arrange.value("projects").zones || {};
        Arrange.set("projects", { zones: pick.value ? { pinned: [], ...zones, rest: projectZones(folders).rest } : zones });
      }));
      const when = el("select", { class: "input", "aria-label": "The Hidden projects card" },
        el("option", { value: "some" }, "While some are hidden"), el("option", { value: "always" }, "Always"), el("option", { value: "never" }, "Never"));
      when.addEventListener("change", () => change(["projects"], () => hiddenOption({ hidden_card: when.value })));
      const both = el("div", {}, line, el("label", { class: "cx-list-sort" }, el("span", {}, "Hidden projects card"), when));
      both.redraw = () => { pick.value = mine() ? "mine" : ""; when.value = hiddenCardNow().when; };
      return both;
    };
    C.arrangingList = true;
    Arrange.start({ title: "Your projects", narrow: true, host: $(".cx-projects"), more, cls: "cx-arranging",
      lists: [
        { place: "projects", items: folders.map((f) => ({ name: f.path, label: f.name, note: CM.idOf(f.path) ? CM.nameOf(CM.idOf(f.path)) : "" })),
          zones: [{ id: "pinned", label: "Pinned", note: "always on top", names: [] }, { id: "rest", label: "Projects", names: latest, loose: true }] },
        ...(held.length > 1 ? [{ place: "chats", heading: "Pinned chats", zones: [{ id: "pinned", label: "", names: held }],
          items: held.map((id) => { const c = chats.find((x) => x.id === id); return { name: id, label: c.title }; }) }] : [])],
      done: () => { C.arrangingList = false; drawList(); } });
  }

  /* The projects while you customize the window (customize.js): dragged among the pinned ones a
     project is pinned too; the first one you move makes it your own order. */
  function projectsInPlace() {
    if (C.filter) return null;
    const all = (C.state || {}).folders || [], pinned = pins("projects");
    const seen = (names) => names.filter((p) => !unseen().includes(p)), usual = () => Object.values(zones()).flat();
    const zones = () => projectZones(all);
    const order = () => {  // with the card of the hidden ones where it is
      const names = usual(), next = seen(names)[hiddenCardNow().at];
      names.splice(next === undefined ? names.length : names.indexOf(next), 0, HIDDEN);
      return names;
    };
    const keep = (next) => window.InPlace.change(["projects"], () => Arrange.set("projects", next));
    const card = hiddenCardNow(), node = $(".cx-hidden-card"), option = (change) => window.InPlace.change(["projects"], () => hiddenOption(change));
    const hiddens = node && { name: HIDDEN, label: "Hidden projects", node,
      own: { away: card.when === "never", title: card.when === "never" ? "Show this card" : "Never show this card", toggle: () => option({ hidden_card: card.when === "never" ? "some" : "never" }) },
      more: [{ id: "always", html: icon("pin").innerHTML, on: card.when === "always", title: card.when === "always" ? "Always shown. Click: only while something is hidden" : "Always show it, also when nothing is hidden",
        run: () => option({ hidden_card: card.when === "always" ? "some" : "always" }) }] };
    return { place: "projects", order, takes: "Hide it", cls: "inside", pad: 2,
      items: [hiddens, ...all.filter((f) => !unseen().includes(f.path)).map((f) => {
        const head = [...document.querySelectorAll(".cx-project-fold")].find((b) => b.dataset.project === f.path);
        return { name: f.path, label: f.name, node: head && head.closest(".cx-project") };
      })].filter(Boolean),
      store(names, moved) {
        if (moved === HIDDEN) {
          const above = seen(names.slice(0, names.indexOf(HIDDEN))).length;
          option({ hidden_at: above < seen(names).length - 1 ? String(above) : "" });
          return;
        }
        names = names.filter((p) => p !== HIDDEN);
        const others = zones().pinned.filter((p) => p !== moved), at = names.indexOf(moved);
        const pin = at < others.length || (pinned.includes(moved) && at === others.length);
        const top = names.filter((p) => others.includes(p) || (pin && p === moved));
        keep({ zones: { ...Arrange.value("projects").zones, pinned: top, rest: names.filter((p) => !top.includes(p)) } });
      },
      remove: (path) => keep({ hidden: [...unseen(), path] }) };
  }

  /* The hidden ones, in their card: the eye brings one back. */
  const hiddenInPlace = () => ({ place: "projects", cls: "inside within", pad: 0,
    items: [...document.querySelectorAll(".cx-hidden-row")].map((node) => ({ name: node.dataset.hidden, label: node.querySelector("span:not(.cx-ico)").textContent, node, still: true,
      own: { away: true, title: "Show it in the list again", toggle: () => window.InPlace.change(["projects"], () => Arrange.set("projects", { hidden: unseen().filter((p) => p !== node.dataset.hidden) })) } })) });

  /* Whose project it is, when it's another computer's: [its name, can it be reached]. */
  function placeOf(folder) {
    const id = CM.idOf(folder);
    return id ? [CM.nameOf(id), !CM.offline(id)] : null;
  }

  /* What a chat in the list says about itself: it needs you, works, is done since you looked, goes
     on later, or has a message you didn't send. The open one shows all that itself. */
  const onScreen = () => (window.CodohBeside ? window.CodohBeside.shown(C.chatId)[0] : [C.chatId]);

  function chatMark(chat) {
    if (chat.moved) return "moved";
    if (chat.waiting) return "needs";
    if (chat.running) return "running";
    if (chat.unread && !onScreen().includes(chat.id)) return "done";
    if (goesOnAt(chat)) return `at ${goesOnAt(chat)}`;
    if (chat.later_at) return `later ${CodohLater.when(chat.later_at)}`;
    return C.unsent.has(chat.id) && !onScreen().includes(chat.id) ? "draft" : "";
  }

  function side() {
    const search = el("input", { placeholder: "Search chats", "aria-label": "Search chats", value: C.filter });
    search.addEventListener("input", () => { C.filter = search.value; inMessages.type(C.filter); drawList(); });
    search.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && search.value) { e.preventDefault(); search.value = ""; search.dispatchEvent(new Event("input")); }
    });
    return el("aside", { class: "cx-side" },
      el("div", { class: "cx-brand" },
        el("span", { class: "cx-logo" }, icon("codoh")),
        el("div", { class: "cx-brand-name" }, el("b", {}, "Codoh"),
          App.update ? el("button", { class: "cx-update", type: "button", title: `Codoh ${App.update.version} is out (you have ${App.version})`, onclick: () => window.openCodohSettings("general") }, `Update to ${App.update.version}`)
            : el("small", {}, "Your coding assistant")),
        appMenuButton(),
        C.chat ? el("button", { class: "cx-icon-btn cx-side-hide", type: "button", title: "Hide chats (Ctrl+B)", "aria-label": "Hide chats", onclick: () => setSideHidden(true) }, icon("hide")) : null),
      el("button", { class: "cx-new", type: "button", onclick: () => newChat() }, icon("plus"), "New chat"),
      el("div", { class: "cx-find-row" }, el("label", { class: "cx-find" }, icon("search"), search),
        el("button", { class: "cx-icon-btn", id: "cx-list-arrange", type: "button", title: "Pin and reorder projects", "aria-label": "Pin and reorder projects", onclick: arrangeList }, icon("arrange"))),
      needButton(),
      withFound(projects()),
      el("button", { class: "cx-open", type: "button", onclick: openFolder }, icon("folder"), "Open a folder…"));
  }

  function foldAll() {
    const paths = [...document.querySelectorAll(".cx-project-fold")].map((b) => b.dataset.project);
    if (paths.length < 2 || C.filter) return null;
    const all = paths.every((p) => shut().has(p));
    return { label: all ? "Unfold all projects" : "Fold all projects", icon: "down", run: () => fold(paths, !all) };
  }

  function projectGroup({ folder, chats }) {
    const there = placeOf(folder.path), closed = isShut(folder.path);
    const menu = (e) => {
      e.stopPropagation();
      popover(e.currentTarget, [{ title: short(folder.path), options: [
        { label: folder.general ? "New chat without a project" : "New chat here", icon: "plus", run: () => newChat(folder.path) },
        there && !knows(folder.path, "defaults") ? null : { label: "New chats here…", icon: "sliders", line: defaultsLine(folder.defaults), run: () => projectDefaults(folder) },
        pinItem("projects", folder.path, "project"),
        { label: "Reorder projects", icon: "arrange", run: arrangeList },
        foldAll(),
        there || folder.made === false ? null : { label: "Open in VS Code", icon: "code", run: () => openEditor(folder.path) },
        there || folder.made === false ? null : { label: "Show in Explorer", icon: "folder", run: () => call("codoh_reveal", folder.path) },
        there && !knows(folder.path, "archive") ? null : { label: "Archive older chats…", icon: "box", run: () => archiveOlder(folder) },
        unseen().includes(folder.path) ? { label: "Show in the list again", icon: "folder", run: () => hideProject(folder, false) }
          : { label: folder.general ? "Hide" : "Hide project", icon: "unseen", line: "Out of the list, with its chats", run: () => hideProject(folder) },
        !folder.general ? { label: "Remove project…", icon: "trash", danger: true, run: () => removeProject(folder) }
          : chats.length || archivedIn(folder.path) ? { label: "Delete all its chats…", icon: "trash", danger: true, run: () => removeProject(folder) } : null,
      ] }], "down");
    };
    return el("div", { class: `cx-project${folder.exists === false ? " gone" : ""}${there && !there[1] ? " off" : ""}${closed ? " shut" : ""}${closed && chats.some((c) => c.id === C.chatId) ? " here" : ""}` },
      el("div", { class: "cx-project-head", oncontextmenu: (e) => { e.preventDefault(); menu({ stopPropagation() {}, currentTarget: e.currentTarget.querySelector(".cx-project-more") }); } },
        el("button", { class: "cx-project-fold", type: "button", "aria-expanded": String(!closed), "data-project": folder.path, title: folder.general ? `For general things. Files go to ${CM.plain(folder.path)}` : CM.plain(folder.path), onclick: () => { if (!C.filter) fold([folder.path], !closed); } },
          icon("down", "cx-caret"), icon(pins("projects").includes(folder.path) ? "pin" : folder.general ? "bubble" : "folder"), el("span", { class: "cx-project-name" }, folder.name),
          closed ? foldedMark(chats) : null, closed ? el("small", { class: "cx-project-count", title: plural(chats.length, "chat") }, String(chats.length)) : null),
        there ? el("small", { class: "cx-on", title: there[1] ? `On ${there[0]}` : `${there[0]} can't be reached now` }, icon("monitor", "small"), el("span", {}, there[0])) : null,
        el("button", { class: "cx-icon-btn cx-project-new", title: folder.general ? "New chat without a project" : "New chat in this folder", type: "button", onclick: () => newChat(folder.path) }, icon("plus")),
        el("button", { class: "cx-icon-btn cx-project-more", title: "More", type: "button", onclick: menu }, icon("dots"))),
      closed ? null : chats.map((chat) => {
        const more = el("button", { class: "cx-icon-btn cx-chat-more", type: "button", title: "More", "aria-label": `More for ${chat.title}`,
          "aria-haspopup": "menu", onclick: (e) => chatMenu(e.currentTarget, chat) }, icon("dots"));
        const mark = chatMark(chat);
        return el("div", { class: "cx-chat-row", oncontextmenu: (e) => { e.preventDefault(); chatMenu(more, chat); } },
          el("button", {
            class: `cx-chat${chat.id === C.chatId ? " active" : window.CodohBeside && window.CodohBeside.has(chat.id) ? " beside" : ""}${mark === "done" ? " done" : ""}`, type: "button", "data-chat": chat.id,
            onclick: (e) => { if (e.ctrlKey || e.metaKey) openBeside(chat); else go(chat.id); },
            onmouseenter: () => readAhead(chat.id), onmouseleave: () => readAhead(""),
          }, mark === "needs" ? waitDot(chat)
            : chatLogo(chat, chat.running),
          pins("chats").includes(chat.id) ? el("span", { class: "cx-pinned", title: "Pinned" }, icon("pin", "small")) : null,
          chat.muted ? el("span", { class: "cx-pinned cx-muted-mark", title: "Muted: nothing is said about it" }, icon("mute", "small")) : null,
          el("span", { class: `cx-chat-title${fresh(chat) ? " cx-name-in" : ""}` }, chat.title),
          mark === "moved" ? el("small", { class: "cx-chat-moved", title: `It's on ${chat.moved.name || "your other computer"} now` }, "Moved")
            : mark === "needs" ? el("small", { class: "cx-chat-needs" }, "Needs you")
            : mark === "done" ? el("small", { class: "cx-chat-done", title: "It finished since you last looked" }, "Done")
              : mark.startsWith("at ") ? el("small", { class: "cx-goes-on", title: `Goes on by itself when the limit resets: ${goesOnAt(chat)}` }, icon("clock", "small"), goesOnAt(chat))
                : mark.startsWith("later ") ? el("small", { class: "cx-goes-on", title: `A message goes ${CodohLater.said(chat.later_at)}` }, icon("clock", "small"), mark.slice(6))
                : mark === "draft" ? el("small", { class: "cx-chat-draft", title: "A message you haven't sent yet" }, "Draft")
                  : el("small", { "data-at": chat.updated }, ago(chat.updated))), more);
      }));
  }

  /* ---------- the archive (ABDOH_EPIC_27.md): chats out of the way, still found ---------- */

  /* How many are archived, of one project or of all. */
  const archivedIn = (folder = "") => Object.entries((C.state || {}).archived || {}).reduce((n, [path, m]) => n + (!folder || path === folder ? m : 0), 0);

  /* "Mute": nothing is said about a chat, and the phone doesn't ring for it. */
  const muteItem = (chat) => (isThemeChat(chat) || chat.moved || (CM.idOf(chat.id) && !knows(chat.id, "mute")) ? null
    : chat.muted ? { label: "Unmute", icon: "volume", run: () => muteChat(chat, false) }
      : { label: "Mute", line: "Nothing is said about it; the list still shows it", icon: "mute", run: () => muteChat(chat, true) });

  async function muteChat(chat, on) {
    const done = await call("codoh_mute", chat.id, on);
    if (!done || !done.ok) { toast((done && done.error) || "That didn't work.", true); return; }
    if (C.chatId === chat.id && C.chat) C.chat = { ...C.chat, muted: on };
    toast(on ? `“${chat.title}” is muted.` : `“${chat.title}” speaks up again.`);
    refreshState();
  }

  const archiveItem = (chat) => (isThemeChat(chat) || chat.moved || (CM.idOf(chat.id) && !knows(chat.id, "archive")) ? null
    : chat.archived ? { label: "Bring back from the archive", icon: "box", run: () => archiveChat(chat, false) }
      : { label: "Archive", line: "Hides it from the list; search still finds it", icon: "box", run: () => archiveChat(chat) });

  async function archiveChat(chat, on = true) {
    const result = await call("codoh_archive", chat.id, on);
    if (!result || !result.ok) { toast((result && result.error) || (on ? "Couldn't archive it." : "Couldn't bring it back."), true); return false; }
    if (C.chatId === chat.id && C.chat) { C.chat = { ...C.chat, archived: on ? Date.now() / 1000 : null }; drawPlace(); }
    await refreshState();
    if (on) undoToast(`“${chat.title}” is in the archive.`, () => archiveChat(chat, false)); else toast(`“${chat.title}” is back in the list.`);
    return true;
  }

  /* A project's chats nobody used for a month: says how many there are first. */
  async function archiveOlder(folder) {
    const found = await call("codoh_archive_older", folder.path, 30, false);
    if (!found || !found.ok) { toast((found && found.error) || "Couldn't look.", true); return; }
    if (!found.count) { toast(`No chat in ${folder.name} is older than a month.`); return; }
    const them = plural(found.count, "chat");
    if (!(await confirmBox(`${them} in ${folder.name} ${found.count === 1 ? "wasn't" : "weren't"} used for a month. Archive ${found.count === 1 ? "it" : "them"}? Search still finds ${found.count === 1 ? "it" : "them"}, and a new message brings a chat back.`, "Archive"))) return;
    const done = await call("codoh_archive_older", folder.path, 30, true);
    if (!done || !done.ok) { toast((done && done.error) || "Couldn't archive them.", true); return; }
    await refreshState();
    if (done.undo) undoToast(`${plural(done.count, "chat")} went into the archive.`, () => undelete(done.undo));
  }

  function openArchive() {
    const chats = [], list = el("div", { class: "cx-archive" }), at = el("span", {});
    const dialog = openModal({ title: "Archived chats", body: el("div", {}, el("p", { class: "cx-use-note" }, "A new message brings a chat back into the list."), at, list), wide: true });
    const draw = (busy) => {
      chats.sort((a, b) => (b.updated || 0) - (a.updated || 0));
      list.replaceChildren(...chats.map((c) => el("div", { class: "cx-archive-row" },
        el("button", { class: "cx-archive-open", type: "button", onclick: () => { dialog.close(); go(c.id); } }, chatLogo(c), el("b", {}, c.title || "New chat"),
          el("small", {}, `${folderOf(c.folder)}${CM.idOf(c.id) ? ` · ${CM.nameOf(CM.idOf(c.id))}` : ""} · ${ago(c.updated)}`)),
        el("button", { class: "btn small", type: "button", onclick: async () => { if (await archiveChat(c, false)) { chats.splice(chats.indexOf(c), 1); if (chats.length) draw(); else dialog.close(); } } }, "Bring back"))),
      ...(chats.length ? [] : [el("p", { class: "cx-side-empty" }, busy ? "Looking…" : "Nothing is archived.")]));
      Find.box("archive", { label: "Search titles and projects", rows: () => [...list.querySelectorAll(".cx-archive-row")], place: (node) => at.replaceWith(node) });
    };
    Find.clear("archive");
    draw(true);
    const places = ["", ...((C.state || {}).machines || []).filter((m) => m.online && (m.can || []).includes("archive")).map((m) => m.id)];
    let left = places.length;
    for (const machine of places) call("codoh_archived", machine).then((got) => { left -= 1; if (got && got.ok) chats.push(...got.chats); if (list.isConnected) draw(left > 0); });
  }

  /* "Move to Studio PC", for each computer it isn't on (more is in "Where it runs"). */
  function moveItems(chat) {
    const on = CM.idOf(chat.id), all = (C.state || {}).machines || [];
    return [...(on ? [""] : []), ...all.map((m) => m.id).filter((id) => id !== on)].map((to) => ({
      label: to ? `Move to ${CM.nameOf(to)}` : "Bring to this computer", icon: "monitor",
      line: CM.offline(to) ? "Can't be reached now" : "With its code and unsaved changes",
      disabled: CM.offline(to) || Boolean(CM.jobOf(chat.id)), run: () => CM.ask(chat, to),
    }));
  }

  /* Side by side (beside.js): this chat next to the open one; or, with two, where it goes. */
  function besideItems(chat) {
    const two = UP ? UP.CodohBeside : window.CodohBeside;
    const on = Boolean(two) && two.on(), there = on && two.has(chat.id);
    if (there) return [{ label: "Make this the main one", line: "With its side panel and terminal", icon: "swap", run: () => two.swap() },
      { label: "Close it here", line: "The chat goes on", icon: "x", run: () => two.close() }];
    if (chat.id === C.chatId) return on ? [{ label: "Swap the two chats", icon: "swap", run: () => two.swap() }] : [];
    return C.chat ? [{ label: "Open beside this one", line: "Two chats at once (Ctrl+click)", icon: "columns", run: () => openBeside(chat) }] : [];
  }

  /* A chat's ⋯ menu: above the open chat, and on every chat in the list. */
  function chatMenu(anchor, chat) {
    C.nextMenu = "chat"; C.nextMenuAt = Date.now();  // its name, for mods (story 325)
    const open = chat.id === C.chatId;
    popover(anchor, [{ options: [
      ...(anchor.id === "cx-chat-more" ? awayInHead(anchor) : []),
      ...besideItems(chat),
      isThemeChat(chat) ? null : pinItem("chats", chat.id, "chat"),
      { label: "Rename", icon: "pencil", run: () => rename(chat) },
      { label: "Name it with AI", icon: "sparkle", run: () => nameWithAI(chat.id) },
      open && !chat.running ? { label: "Fork", line: "A new chat that goes on from here", icon: "branch", run: () => forkChat() } : null,
      !open ? null : stepsShown()  // how the chat on screen is shown
        ? { label: "Fold the steps", line: "Only what it says; a click shows what it did", icon: "steps", run: () => setStepsShown(false) }
        : { label: "Show every step", line: "The commands it ran and the files it read", icon: "steps", run: () => setStepsShown(true) },
      ...(chat.moved || (chat.offline && CM.idOf(chat.id)) ? [] : moveItems(chat)),
      CM.idOf(chat.id) ? null : { label: "Open folder in VS Code", icon: "code", run: () => openEditor(chat.folder) },
      CM.idOf(chat.id) ? null : { label: "Show folder in Explorer", icon: "folder", run: () => call("codoh_reveal", chat.folder) },
      ...(isThemeChat(chat) ? [] : window.CodohWorkbench.chatItems(chat)),
      muteItem(chat),
      isThemeChat(chat) || (CM.idOf(chat.id) && !knows(chat.id, "export")) ? null
        : { label: "Save as a document…", icon: "file", run: () => need("save.js").then(() => SaveChat.open(chat)) },
      archiveItem(chat),
      { label: "Delete this chat", icon: "x", danger: true, run: () => removeChat(chat) },
    ] }], "down");
  }

  /* A chat whose name just changed (Codoh's AI named it, story 235): its name fades in once. */
  function fresh(chat) {
    const seen = C.names || (C.names = {});
    const before = seen[chat.id];
    seen[chat.id] = chat.title;
    return before !== undefined && before !== chat.title;
  }

  function showName(title) {
    const node = $(".cx-title");
    if (!node) return;
    node.textContent = title;
    node.classList.remove("cx-name-in");
    void node.offsetWidth; // the animation runs again
    node.classList.add("cx-name-in");
  }

  async function nameWithAI(id) {
    const node = C.chatId === id ? $(".cx-title") : null;
    if (!node) toast("Finding a name…");
    if (node) node.classList.add("cx-naming");
    const result = await call("codoh_name_with_ai", id);
    if (node) node.classList.remove("cx-naming");
    if (!result || !result.ok) { toast((result && result.error) || "Couldn't name it.", true); return; }
    if (C.chatId === id && C.chat) {
      C.chat = { ...C.chat, title: result.title, title_by: "ai" };
      showName(result.title);
    }
    refreshState();
  }

  /* A project goes from Codoh with its chats (story 233): it says how many, and that the
     files stay. */
  function removeProject(folder) {
    const chats = ((C.state || {}).chats || []).filter((c) => projectOf(c) === folder.path);
    const running = chats.filter((c) => c.running).length, all = chats.length + archivedIn(folder.path);
    const lines = [];
    if (all) lines.push(el("p", {}, `${folder.general ? "" : "Its "}${plural(all, "chat")}${all > chats.length ? ` (${all - chats.length} archived)` : ""} ${all === 1 ? "is" : "are"} deleted${folder.general ? "" : " too"}.${running ? ` ${running === 1 ? "One of them is" : `${running} of them are`} working and will be stopped.` : ""}`));
    lines.push(el("p", { class: "cx-muted" }, "Your files on disk stay as they are."));
    const dialog = openModal({
      title: folder.general ? "Delete all chats without a project?" : `Remove “${folder.name}” from Codoh${CM.idOf(folder.path) ? ` on ${CM.nameOf(CM.idOf(folder.path))}` : ""}?`, body: el("div", { class: "cx-remove-body" }, lines),
      actions: [el("div", { class: "spacer" }),
        el("button", { class: "btn", type: "button", onclick: () => dialog.close() }, "Cancel"),
        el("button", { class: "btn danger-fill", type: "button", onclick: async (e) => {
          e.currentTarget.disabled = true;
          const result = await call("codoh_remove_project", folder.path);
          dialog.close();
          if (!result || !result.ok) { toast((result && result.error) || "Couldn't remove it.", true); return; }
          if (window.CodohBeside && chats.some((c) => window.CodohBeside.has(c.id))) window.CodohBeside.close(false);
          if (C.chat && projectOf(C.chat) === folder.path) { C.chat = null; C.chatId = ""; keepChat(""); }
          await refreshState();
          render();
          const said = folder.general ? `Deleted ${plural(result.chats, "chat")}.` : result.chats ? `Removed ${folder.name} and its ${plural(result.chats, "chat")}.` : `Removed ${folder.name}.`;
          if (result.undo) undoToast(said, async () => { if (await undelete(result.undo)) render(); }); else toast(said);
        } }, folder.general ? "Delete them" : all ? "Remove project and chats" : "Remove project")],
    });
  }

  function main() {
    return el("section", { class: "cx-main" }, C.chat ? chatView() : hero());
  }

  function hero() {
    const state = C.state || { folders: [], accounts: {} };
    const accounts = state.accounts || {};
    const order = groups().length ? groups().map((g) => g.account) : Object.keys(accounts);
    const line = (account, info) => (account === "claude" ? `Claude Code · ${info.plan || "your Claude plan"}` : `Your ${ACCOUNT[account] || account} plan`);
    const plan = (account) => {
      const info = accounts[account] || {};
      const agent = (groupOf(account).agent) || account;
      const setup = info.ready ? "" : info.setup || "";  // the plan's agent (Codex, Antigravity), not ready yet
      const busy = SETUP_BUSY.includes(setup);
      const found = (SETUPS[account] || { offer: {} }).offer[setup];
      const offer = found && setup === "failed" ? [found[0], info.why || found[1]] : found;
      const said = info.ready ? line(account, info) : offer ? offer[1] : info.why || "Not connected";
      const end = info.ready ? el("span", { class: "cx-tag good" }, "Ready")
        : busy ? el("span", { class: "cx-spin", title: info.why || "" })
          : offer ? el("button", { class: "btn small primary", type: "button", onclick: (e) => setUp(account, e.currentTarget) }, offer[0])
            : el("span", { class: "cx-tag" }, "Off");
      return el("div", { class: `cx-plan ${info.ready ? "ready" : ""}` },
        avatar(agent),
        el("div", {}, el("b", {}, ACCOUNT[account] || account), el("small", {}, said)),
        end);
    };
    const meanwhile = state.default_account && state.default_account !== "claude" ? `new chats use your ${ACCOUNT[state.default_account] || state.default_account} plan meanwhile` : "new chats wait for it";
    return el("div", { class: "cx-hero" },
      el("div", { class: "cx-hero-mark" }, inBraces(el("h1", {}, "What are we building?"))),
      el("p", { class: "cx-hero-lead" }, "Open a folder and talk to any of your AIs about your code. Codoh reads it, changes it and runs things there, and asks before anything risky."),
      el("div", { class: "cx-hero-ways" }, el("button", { class: "btn primary cx-hero-open", type: "button", onclick: openFolder }, icon("folder"), "Open a folder"),
        general() ? el("button", { class: "btn cx-hero-open", id: "cx-hero-general", type: "button", title: "For anything that isn't about one of your projects", onclick: () => newChat(general().path) }, icon("bubble"), "Chat without a project") : null),
      state.folders.some((f) => !f.general) ? el("div", { class: "cx-recent" },
        el("h3", {}, "Recent folders"),
        el("div", { class: "cx-recent-grid" }, state.folders.filter((f) => !f.general).slice(0, 6).map((f) => el("button", {
          class: "cx-recent-card", type: "button", disabled: f.exists === false || CM.offline(CM.idOf(f.path)), onclick: () => newChat(f.path),
        }, icon(CM.idOf(f.path) ? "monitor" : "folder"), el("b", {}, f.name), el("small", {}, CM.idOf(f.path) ? `On ${CM.nameOf(CM.idOf(f.path))}` : short(f.path)),
        el("span", { class: "cx-recent-count" }, plural((state.chats || []).filter((c) => projectOf(c) === f.path).length, "chat")))))) : null,
      el("div", { class: "cx-plans" }, order.map(plan)),
      state.limited_until ? el("p", { class: "cx-hero-note" }, `Claude's limit is used up ${state.limited_text || "for now"}: ${meanwhile}.`) : null);
  }

  function gitChips(git) {
    return el("span", { class: "cx-git-chips", id: "cx-git-chips" },
      git ? el("button", { class: "cx-chip quiet", id: "cx-chip-branch", "data-part": "branch", type: "button", title: "Branches and history", onclick: (e) => branchChip(e) },
        icon("branch"), el("span", { class: "cx-chip-name" }, git.branch),
        git.ahead ? el("span", { class: "cx-ab up", title: `${git.ahead} to push` }, `↑${git.ahead}`) : null,
        git.behind ? el("span", { class: "cx-ab down", title: `${git.behind} to pull` }, `↓${git.behind}`) : null) : null,
      git ? el("button", { class: `cx-chip ${git.changed ? "warn" : "quiet"}${C.changesOpen && C.inspectorTab === "changes" ? " on" : ""}`,
        id: "cx-chip-changes", "data-part": "changes", type: "button", title: "What changed", onclick: () => toggleInspector("changes") },
      icon("diff"), git.changed ? `${git.changed} changed` : "No changes") : null);
  }

  /* The header's chips in your order (story 342): `head`, before it's on the page. They stay in the
     page where they are, so mods and the shortcuts find them, hidden or not. */
  function arrangeHead(head = $(".cx-head")) {
    if (!head) return;
    const away = Arrange.hidden("head");
    Arrange.arranged(Arrange.value("head").order, CL.HEAD.map(([n]) => n)).forEach((name, i) => {
      const chip = head.querySelector(`[data-part="${name}"]`);
      if (!chip) return;
      chip.style.order = i + 1;
      chip.toggleAttribute("data-away", away.has(name));
      if (["files", "terminal", "run"].includes(name)) Arrange.title(chip, "head", name);
    });
  }

  /* What you hid from the header, for the chat's ⋯ menu. */
  function awayInHead(anchor) {
    const away = Arrange.hidden("head");
    const git = C.git[C.chat.folder];
    const lines = {
      files: { label: Arrange.label("head", "files", "Files"), icon: "file", run: () => toggleInspector("files") },
      terminal: { label: Arrange.label("head", "terminal", "Terminal"), icon: "command", run: toggleTerminal },
      run: isThemeChat(C.chat) ? null : { label: Arrange.label("head", "run", "Run"), icon: "play", line: "The project's scripts", run: () => openRuns(anchor) },
      branch: git ? { label: `Branch · ${git.branch}`, icon: "branch", run: () => branchChip({ currentTarget: anchor }) } : null,
      changes: git ? { label: git.changed ? `${git.changed} changed` : "No changes", icon: "diff", run: () => toggleInspector("changes") } : null,
    };
    return Arrange.list("head", CL.HEAD.map(([n]) => n), undefined, { all: true }).filter((n) => away.has(n)).map((n) => lines[n]);
  }

  /* The page's part for copies (copy.js), loaded with the first chat that has one. At once when it's
     there already. */
  let copiesReady = false;
  function withCopies(run) {
    if (copiesReady) { run(); return; }
    Promise.all([need("owncopy.js"), need("copy.js")]).then(() => {
      if (!copiesReady) {
        copiesReady = true;
        OwnCopy.ready({ icon, undoToast, confirmBox, plusMinus, terminal: (id) => showRun(id),
          changed: (id) => { if (C.chatId === id) poll(true); refreshState(); },
          show: (it) => replyChanges({ files: it.files, checkpoint: it.view, title: `New in its copy: ${filesText(it.files)}` }) });
      }
      run();
    });
  }

  /* The bar over the box: the copy is being made, or what it doesn't have. The chat may work in
     another folder now. */
  function copyBar(copy, folder) {
    const before = JSON.stringify(C.copy || null);
    C.copy = copy || null;
    if (folder && C.chat.folder !== folder) {
      C.treeCache.clear();
      C.preview = null;
      const head = $(".cx-head");
      if (head) head.replaceWith(chatHeader());
      folderGit(C.chat.folder);
      if (C.changesOpen) refreshInspector();
    }
    const bar = $("#cx-copy"), id = C.chatId;
    if (!bar || (before === JSON.stringify(C.copy) && bar.dataset.chat === id)) return;
    bar.dataset.chat = id;
    if (C.copy) withCopies(() => { if (C.chatId === id) OwnCopy.bar(bar, C.copy, id); });
    else { bar.hidden = true; bar.replaceChildren(); }
    if (before !== JSON.stringify(C.copy)) fillPills();
  }

  function drawGitChips(git) {
    const slot = $("#cx-git-chips");
    if (!slot) return;
    slot.replaceWith(gitChips(git));
    arrangeHead();
  }

  /* A chat where the user's AI makes one of their themes (it isn't in the projects list). */
  function isThemeChat(chat) {
    return Boolean(chat && (chat.theme || ((C.state || {}).chats || []).some((c) => c.id === chat.id && c.kind === "theme")));
  }

  function chatHeader() {
    const chat = C.chat;
    const git = C.git[chat.folder];
    const title = el("button", { class: "cx-title", type: "button", title: "Rename", onclick: () => rename(C.chat) }, chat.title || "New chat");
    const head = el("header", { class: "cx-head" },
      el("button", { class: "cx-icon-btn cx-side-toggle", id: "cx-side-toggle", type: "button", title: "Show or hide chats (Ctrl+B)", "aria-label": "Show or hide chats", onclick: toggleSide }, icon("side")),
      appMenuButton("cx-app-menu-head"),
      isThemeChat(chat)
        ? el("button", { class: "cx-chip", type: "button", title: "Back to your themes (Settings → Themes)", onclick: () => window.openCodohSettings("themes") },
          icon("palette"), "Themes")
        : away() ? el("button", { class: "cx-chip cx-chip-on", type: "button", title: `On ${CM.nameOf(away())}: ${chatFolder()}`, "aria-haspopup": "menu", onclick: whereMenu },
          icon("monitor"), el("span", { class: "cx-chip-name" }, `${chatFolder().split(/[\\/]/).pop()} · ${CM.nameOf(away())}`))
        : el("button", { class: "cx-chip cx-chip-folder", type: "button", title: `${chat.folder} (show in Explorer)`, onclick: () => call("codoh_reveal", chat.folder) },
          icon(isGeneral(projectOf(chat)) ? "bubble" : "folder"), el("span", { class: "cx-chip-name" }, chat.folder.split(/[\\/]/).pop())),
      el("button", { class: `cx-chip quiet${C.changesOpen && C.inspectorTab === "files" ? " on" : ""}`, id: "cx-chip-files", "data-part": "files", type: "button", title: "Project files", onclick: () => toggleInspector("files") },
        icon("file"), "Files"),
      el("button", { class: `cx-chip quiet${C.termOpen ? " on" : ""}`, id: "cx-chip-term", "data-part": "terminal", type: "button", title: "Integrated terminal", onclick: toggleTerminal },
        icon("command"), "Terminal"),
      isThemeChat(chat) ? null : el("button", { class: "cx-chip quiet", id: "cx-chip-run", "data-part": "run", type: "button", title: "Run the project's scripts", "aria-haspopup": "dialog",
        onclick: (e) => openRuns(e.currentTarget) }, icon("play"), "Run"),
      gitChips(git),
      el("span", { class: "spacer" }),
      needButton("in-head"),
      title,
      el("button", { class: "cx-icon-btn cx-find-btn", type: "button", title: "Find in this chat (Ctrl+F)", "aria-label": "Find in this chat", onclick: () => openFind("chat") }, icon("search")),
      el("button", { class: "cx-icon-btn", id: "cx-chat-more", type: "button", title: "Chat menu", "aria-label": "Chat menu", "aria-haspopup": "menu", onclick: (e) => chatMenu(e.currentTarget, C.chat) }, icon("dots")),
      UP ? el("button", { class: "cx-icon-btn", id: "cx-beside-swap", type: "button", title: "Swap the two chats", "aria-label": "Swap the two chats", onclick: () => UP.CodohBeside.swap() }, icon("swap")) : null,
      UP ? el("button", { class: "cx-icon-btn", id: "cx-beside-close", type: "button", title: `Close it here (${Keys.words(Keys.of("beside")[0]) || "the chat goes on"})`, "aria-label": "Close it here", onclick: () => UP.CodohBeside.close() }, icon("x")) : null);
    arrangeHead(head);
    return head;
  }

  function chatView() {
    const head = chatHeader();
    const thread = el("div", { class: "cx-thread", id: "cx-thread", onpointerover: toolsFor, onfocusin: toolsFor, onpointerleave: () => { if (!CL.active()) toolsOff(messageOf(document.activeElement)); } });
    const scroll = el("div", { class: "cx-scroll", id: "cx-scroll" }, thread);
    scroll.addEventListener("scroll", () => {
      saveScroll();
      drawJump();
      if (C.above && scroll.scrollTop < 1.5 * scroll.clientHeight) drawAbove();
    }, { passive: true });
    const jump = el("button", { class: "cx-jump", id: "cx-jump", type: "button", hidden: true, title: "Go to the latest",
      "aria-label": "Scroll to the latest message", onclick: () => (C.backTo && nearBottom() ? goBack() : jumpToLatest()) }, icon("down"), el("span", {}));
    return [head, scroll, el("div", { class: "cx-jump-row" }, jump), el("div", { class: "cx-term-dock", id: "cx-term-dock" }),
      el("div", { class: "cx-later", id: "cx-later", hidden: true }), el("div", { class: "cx-queue", id: "cx-queue", hidden: true }), el("div", { class: "cx-place", id: "cx-copy", hidden: true }), el("div", { class: "cx-place", id: "cx-place", hidden: true }), composer()];
  }

  /* Scrolled up: an arrow over the message box takes you to the latest; it shows a dot when
     something new came in meanwhile (story 259). */
  function drawJump(fresh = false) {
    const jump = $("#cx-jump");
    if (!jump) return;
    const away = !nearBottom();
    if (!away) C.unseen = false;
    else if (fresh) C.unseen = true;
    const back = !away && Boolean(C.backTo && C.backTo.node.isConnected), sent = away && C.sentAway;
    jump.hidden = !away && !back;
    jump.classList.toggle("new", away && Boolean(C.unseen));
    jump.classList.toggle("back", back);
    jump.classList.toggle("says", Boolean(back || sent));
    jump.lastChild.textContent = back ? "Back to where I was" : sent ? "Sent · go to the end" : "";
  }

  /* Sent while you read further up, and nothing moved (Settings → General): the button says so for
     a moment, and once you're down there it leads back to where you were. */
  function sentAway() {
    clearTimeout(C.sentAway);
    C.sentAway = setTimeout(() => { C.sentAway = 0; drawJump(); }, 5000);
    drawJump();
  }

  /* The message at the top of what you see, and how far it's scrolled. */
  function reading() {
    const s = $("#cx-scroll"), nodes = s ? $("#cx-thread").children : [];
    if (!nodes.length) return null;
    const top = s.getBoundingClientRect().top;
    let from = 0, to = nodes.length - 1;
    while (from < to) {
      const mid = (from + to) >> 1;
      if (nodes[mid].getBoundingClientRect().bottom > top) to = mid; else from = mid + 1;
    }
    return { node: nodes[from], off: nodes[from].getBoundingClientRect().top - top };
  }

  function goBack() {
    const s = $("#cx-scroll"), { node, off } = C.backTo;
    C.backTo = null;
    if (s && node.isConnected) s.scrollTop += node.getBoundingClientRect().top - s.getBoundingClientRect().top - off;
    drawJump();
  }

  function jumpToLatest() {
    const s = $("#cx-scroll");
    if (C.sentAway) {
      clearTimeout(C.sentAway); C.sentAway = 0;
      C.backTo = reading();
      setTimeout(() => { C.backTo = null; drawJump(); }, 30000);
    }
    if (s) s.scrollTo({ top: s.scrollHeight, behavior: "smooth" });
    C.unseen = false;
    drawJump();
  }

  function emptyThread() {
    const chat = C.chat, free = isGeneral(projectOf(chat));
    return el("div", { class: "cx-start", id: "cx-start" },
      inBraces(el("h2", {}, free ? `A chat without a project${away() ? ` on ${CM.nameOf(away())}` : ""}` : `New chat in ${chat.folder.split(/[\\/]/).pop()}${away() ? ` on ${CM.nameOf(away())}` : ""}`)),
      el("p", {}, `${agentName(chat)} · ${modelName(chat)} · ${(MODES.find((m) => m[0] === chat.mode) || MODES[0])[1]}. ${free ? "Ask anything: a question, a text, a plan, a small tool. Files it makes go to the folder “No project”." : "Ask anything about this code, or let it make changes. Type @ to point at a file or folder."}`),
      el("div", { class: "cx-suggest" }, (free ? GENERAL : SUGGESTIONS).map((s) => el("button", { class: "cx-suggestion", type: "button", onclick: () => send(s) }, s))));
  }

  function formatSize(bytes) {
    if (!bytes) return "";
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }

  function renderAttachments() {
    const strip = $("#cx-attachments");
    if (!strip) return;
    draftSoon();
    const pointed = C.pointed || [];
    strip.hidden = !C.attachments.length && !pointed.length;
    const stop = (run) => (e) => { e.stopPropagation(); run(); };
    strip.replaceChildren(
      ...pointed.map((m) => el("span", { class: `cx-att cx-att-mention ${m.kind} openable`, role: "button", tabindex: "0",
        title: `${m.path}${m.from ? `:${m.from}-${m.to}` : ""} (the agent reads it). Click to open it.`,
        onclick: () => openMention(m), onkeydown: (e) => { if (e.key === "Enter") openMention(m); } },
        icon(m.kind === "folder" ? "folder" : "file", "small"),
        el("span", {}, m.kind === "folder" ? m.path : m.path.split("/").pop()),
        m.from ? el("small", {}, m.to !== m.from ? `${m.from}–${m.to}` : `${m.from}`) : null,
        el("button", { type: "button", title: "Remove this mention", onclick: stop(() => dropMention(m)) }, icon("x", "small")))),
      ...C.attachments.map((att, idx) => el("span", { class: `cx-att openable${att.kind === "image" ? " image" : ""}`, role: "button", tabindex: "0",
        title: `${att.rel || att.name}. Click to look at it.`,
        onclick: () => viewAttachment(att), onkeydown: (e) => { if (e.key === "Enter") viewAttachment(att); } },
      icon(att.kind === "image" ? "image" : "file", "small"),
      el("span", {}, att.name),
      att.size ? el("small", {}, formatSize(att.size)) : null,
      el("button", { type: "button", title: "Remove attachment", onclick: stop(() => { C.attachments.splice(idx, 1); renderAttachments(); updateSend(); }) }, icon("x", "small")))));
  }

  /* A mention in the box, opened (story 248): a file in Preview, a folder in the Files tab. */
  function openMention(m) {
    if (m.kind === "folder") showInTree(m.path);
    else openFilePreview(m.path, m.from || 1, 300, m.to || 0);
  }

  /* An attachment, looked at before (or after) it's sent (story 248): a project file opens in
     Preview; a picked or pasted one in a viewer here (a picture, a PDF, text), anything else
     in its own app. */
  async function viewAttachment(att) {
    if (!att) return;
    if (att.rel) { openFilePreview(att.rel, 1); return; }
    const chatId = C.chatId;
    const result = await call("codoh_attachment_view", chatId, att.id);
    if (!result || !result.ok) { toast((result && result.error) || "Couldn't open it.", true); return; }
    let body;
    if (result.data && result.kind === "image") body = el("img", { class: "cx-viewer-img", src: result.data, alt: result.name });
    else if (result.video) body = el("video", { class: "cx-viewer-img", src: result.video, controls: true, preload: "metadata", title: result.name });
    else if (result.data) body = el("iframe", { class: "cx-viewer-pdf", src: result.data, title: result.name });
    else if (result.text !== undefined) body = el("pre", { class: "cx-viewer-text" }, result.text + (result.cut ? "\n…" : ""));
    else body = el("p", { class: "cx-viewer-none" }, `${result.name} can't be shown here. Open it in its own app to check it.`);
    const openApp = el("button", { class: "btn", type: "button", onclick: async () => {
      const r = await call("codoh_attachment_open", chatId, att.id);
      if (r && !r.ok && r.error) toast(r.error, true);
    } }, icon("external", "small"), "Open in its app");
    const dialog = openModal({ title: result.name, wide: true, body: el("div", { class: "cx-viewer" }, body),
      actions: [el("small", { class: "faint" }, [result.mime, result.size ? formatSize(result.size) : ""].filter(Boolean).join(" · ")),
        el("div", { class: "spacer" }), openApp, el("button", { class: "btn primary", type: "button", onclick: () => dialog.close() }, "Close")] });
  }

  /* Files for the chat they were picked in: its box, or its draft when another chat was opened
     while they were read. */
  function addFiles(chatId, files) {
    if (C.chatId !== chatId) { drafts.add(chatId, "", files); return; }
    C.attachments = [...C.attachments, ...files].slice(0, RP.FILES);
    renderAttachments();
    updateSend();
  }

  async function pickAttachments() {
    const chatId = C.chatId;
    if (!chatId) return;
    const res = await call("codoh_pick_files", chatId);
    if (!res || res.cancelled) return;
    if (!res.ok) { toast(res.error || "Couldn't attach files.", true); return; }
    addFiles(chatId, res.attachments || []);
  }

  /* Pasted or dropped files go to the chat's folder, one after another; `add` gets each. */
  async function sendFiles(chatId, fileList, add, room = () => true) {
    if (!chatId) return;
    let sent = 0;
    for (const file of [...(fileList || [])]) {
      if (sent >= RP.FILES || !room()) { toast(`At most ${RP.FILES} attachments per message.`, true); break; }
      const dataUrl = await new Promise((resolve) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ""));
        reader.onerror = () => resolve("");
        reader.readAsDataURL(file);
      });
      if (!dataUrl) continue;
      const res = await call("codoh_attach_data", chatId, file.name || "pasted", dataUrl, file.type || "");
      if (res && res.ok && res.attachment) { add(res.attachment); sent += 1; }
      else if (res && res.error) toast(res.error, true);
    }
  }

  function uploadBrowserFiles(fileList) {
    const chatId = C.chatId;
    return sendFiles(chatId, fileList, (file) => addFiles(chatId, [file]), () => C.chatId !== chatId || C.attachments.length < RP.FILES);
  }

  async function toggleDictation() {
    if (C.dictating) {
      await finishDictation(false);
      return;
    }
    if (C.dictateOpens) return;  // the microphone is being opened: a second click changes nothing
    C.dictateOpens = true;
    const other = UP ? UP.Codoh : window.CodohBeside && window.CodohBeside.page();
    if (other) await other.endDictation();  // one microphone: what was said there is written there
    const res = await call("codoh_dictate_start").finally(() => { C.dictateOpens = false; });
    if (!res || !res.ok) {
      toast((res && res.error) || "Couldn't start voice recording.", true);
      if (res && res.needs_download && window.openCodohSettings) window.openCodohSettings("voice");
      return;
    }
    if (tidyHere()) dropTidy();
    C.dictating = true;
    C.dictateStart = Date.now();
    const box = $("#cx-input");
    if (box) {  // what you say shows here as you say it (story 264), between what was typed
      const start = box.selectionStart != null ? box.selectionStart : box.value.length;
      const end = box.selectionEnd != null ? box.selectionEnd : box.value.length;
      C.dictateAround = { before: box.value.slice(0, start), after: box.value.slice(end), typed: box.value };
      box.readOnly = true;
      box.classList.add("dictating");
    }
    clearInterval(C.dictateTimer);
    C.dictateTimer = setInterval(() => { updateDictateButton(); liveDictation(); }, 250);
    updateDictateButton();
  }

  /* The words heard so far, in the box (the page asks twice a second; one question at a time). */
  async function liveDictation() {
    if (!C.dictating || C.dictatePeek || Date.now() - (C.dictatePeekAt || 0) < 450) return;
    C.dictatePeek = true;
    C.dictatePeekAt = Date.now();
    try {
      const res = await call("codoh_dictate_text");
      if (C.dictating && res && res.ok) putDictation(String(res.text || "").replace(/^ +| +$/g, ""));
      if (C.dictating && res && res.error) { toast(res.error, true); finishDictation(false); }  // the microphone stopped by itself
    } finally { C.dictatePeek = false; }
  }

  /* Shift+Enter while you dictate: what you say next starts on a new line. Wherever the keys are:
     after a click they're on the mic button, where Enter would stop the recording. */
  async function dictateBreak() {
    const res = await call("codoh_dictate_break");
    if (res && res.ok) { C.dictatePeekAt = 0; liveDictation(); }
  }
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" || !e.shiftKey || e.ctrlKey || e.altKey || e.metaKey || e.isComposing || !C.dictating) return;
    if (e.target.id !== "cx-input" && e.target.matches && e.target.matches("input, textarea, select, [contenteditable]")) return;
    e.preventDefault();
    e.stopPropagation();
    if (!e.repeat) dictateBreak();
  }, true);

  /* `text` where the dictation goes, with what was typed around it; the caret after it. It's
     grey until it's final: the AI tidies it first (story 294). */
  function putDictation(text) {
    const box = $("#cx-input");
    const around = C.dictateAround;
    if (!box || !around) return;
    if (!around.before) text = text.replace(/^\n+/, "");
    const lead = text && around.before && !/\s$/.test(around.before) && !text.startsWith("\n") ? " " : "";
    const trail = text && around.after && !/^\s/.test(around.after) ? " " : "";
    box.value = `${around.before}${lead}${text}${trail}${around.after}`;
    const start = around.before.length + lead.length;
    C.pending = text ? { start, end: start + text.length } : null;
    const caret = start + text.length;
    box.setSelectionRange(caret, caret);
    RP.fitBox(box, 240);
    box.scrollTop = box.scrollHeight;
    drawMirror(box);
  }

  /* The orchestrator makes what was said a clean message; meanwhile it shimmers, grey. Typing,
     Escape or a new dictation drop it: the words as heard stay. Each part of a reply has its own,
     so it goes on while the next part is written. */
  async function tidyDictation(raw) {
    const box = $("#cx-input");
    if (!box || !C.pending || !C.reply) return;
    const job = { part: C.reply.current(), start: C.pending.start, end: C.pending.end };
    C.tidies.add(job);
    drawMirror(box);
    updateSend();
    const most = Math.min(20, 8 + raw.split(/\s+/).length / 40) + 3;  // as tidy.py gives the AI, and a bit
    const late = new Promise((resolve) => setTimeout(() => resolve(null), most * 1000));
    const res = await Promise.race([call("codoh_tidy_dictation", raw, C.chatId || ""), late]);
    if (!C.tidies.has(job) || !box.isConnected) { C.tidies.delete(job); return; }
    C.tidies.delete(job);
    const here = C.reply.current() === job.part;
    const had = here ? box.value : job.part.text;
    job.part.busy = false;
    if (res && res.ok && res.text && had.slice(job.start, job.end) === raw) {
      const now = `${had.slice(0, job.start)}${res.text}${had.slice(job.end)}`;
      if (here) {
        box.value = now;
        const caret = job.start + res.text.length;
        box.setSelectionRange(caret, caret);
        RP.fitBox(box, 240);
        C.tidied = { part: job.part, start: job.start, raw, text: res.text, now: res.text, box: now };
      } else job.part.text = now;
    }
    if (!here) C.reply.redraw();
    finishTidy(box);
  }

  /* When the tidy-up left words out or changed some, a line above the box says so, with the way
     back to what you said (also Ctrl+Z, until you type). */
  function tidiedLine() {
    const line = $("#cx-tidied"), box = $("#cx-input"), t = C.tidied;
    if (!line || !box) return;
    const there = t && C.reply && C.reply.current() === t.part && box.value.slice(t.start, t.start + t.now.length) === t.now;
    if (!there) C.tidied = null;
    const words = (text) => text.toLowerCase().match(/[\p{L}\p{N}]+(?:['’]\p{L}+)*/gu) || [];
    let told = "";
    if (there) {
      const said = words(t.raw), now = words(t.text), had = new Set(said);
      const less = said.length - now.length, other = new Set(now.filter((w) => !had.has(w))).size;
      if (less > 2) told = `${less} words fewer`;
      if (other) told += `${told ? ", " : ""}${other} changed`;
    }
    line.hidden = !told;
    if (!told) return;
    const back = t.now === t.text;
    line.replaceChildren(icon("sparkle", "small"), el("span", {}, back ? `Tidied up: ${told}` : "As you said it"),
      el("button", { class: "cx-link", type: "button", title: back ? "Your own words again (Ctrl+Z)" : "", onclick: () => swapTidied() }, back ? "As I said it" : "Tidied up"));
  }

  function swapTidied() {
    const t = C.tidied, box = $("#cx-input");
    if (!t || !box) return;
    const next = t.now === t.text ? t.raw : t.text;
    box.value = `${box.value.slice(0, t.start)}${next}${box.value.slice(t.start + t.now.length)}`;
    t.now = next;
    t.box = box.value;
    box.setSelectionRange(t.start + next.length, t.start + next.length);
    RP.fitBox(box, 240);
    box.focus();
    typedChanged(box);
  }

  /* The tidy-up of the part being written, if one runs. */
  const tidyHere = () => [...C.tidies].find((job) => C.reply && job.part === C.reply.current()) || null;

  function dropTidy() {
    C.tidies.delete(tidyHere());
    C.sendWhenTidy = false;
    const box = $("#cx-input");
    if (box) finishTidy(box);
  }

  function finishTidy(box) {
    if (!tidyHere()) C.pending = null;
    typedChanged(box);
    if (C.tidies.size || !C.sendWhenTidy) return;
    C.sendWhenTidy = false;
    sendTyped(C.running ? C.route : "");
  }

  /* Words are still coming in: said now, being written, or tidied. */
  const wordsComing = () => Boolean(C.dictateAround || C.tidies.size);

  /* Enter or Send meanwhile: the recording ends, and the message goes once they're all in. */
  function sendWhenIn() {
    C.sendWhenTidy = true;
    updateSend();
    if (C.dictating) finishDictation(false);
  }

  /* Another part of the reply is written from here on: a tidy-up that runs goes on in its place. */
  function leavePart() {
    const job = tidyHere();
    if (job) job.part.busy = true;
    C.pending = null;
  }

  function partChanged(box) {
    const job = tidyHere();
    if (job) job.part.busy = false;
    C.pending = job ? { start: job.start, end: job.end } : null;
    RP.fitBox(box, 240);
    typedChanged(box);
    closeMentions();
  }

  /* Another chat is opened while you dictate, or while the last words are written: they go to the
     chat they were said in (finishDictation), and none into this one. */
  function leaveDictation() {
    const box = $("#cx-input");
    if (box) box.value = C.dictateAround.typed;  // its draft, without the words so far: they come again
    C.dictateAround = null;
    C.pending = null;
    if (C.dictating) finishDictation(false);
  }

  async function finishDictation(cancel = false) {
    if (!C.dictating) return;
    C.dictating = false;
    clearInterval(C.dictateTimer);
    updateDictateButton();
    const chat = C.chat, box = $("#cx-input");
    if (box) box.classList.add("finishing");  // the last words are still being written
    const res = await call("codoh_dictate_stop", cancel);
    if (chat && (C.chatId !== chat.id || !box || !box.isConnected)) {
      const words = !cancel && res && res.ok ? String(res.text || "").trim() : "";
      if (words) lateWords(chat, words);
      return;
    }
    const around = C.dictateAround;
    C.dictateAround = null;
    if (box) { box.readOnly = false; box.classList.remove("dictating", "finishing"); }
    const restore = () => { C.pending = null; C.sendWhenTidy = false; if (box && around) { box.value = around.typed; RP.fitBox(box, 240); } if (box) drawMirror(box); };
    if (cancel) { restore(); updateSend(); return; }
    if (!res || !res.ok) { restore(); updateSend(); toast((res && res.error) || "Couldn't transcribe voice.", true); return; }
    const [, gap, text] = /^(\s*)([\s\S]*?)\s*$/.exec(String(res.text || ""));
    if (!text) { restore(); updateSend(); toast("Didn't catch any speech."); return; }
    if (!box) return;
    if (around && around.before && gap.includes("\n")) around.before += gap;  // Shift+Enter came first
    C.dictateAround = around || { before: box.value, after: "", typed: box.value };
    putDictation(text);
    C.dictateAround = null;
    box.focus();
    updateSend();
    tidyDictation(text);
  }

  /* What was said in a chat that was left before the words were written. */
  function lateWords(chat, words) {
    const box = $("#cx-input");
    if (box && box.dataset.chat === chat.id && C.chatId === chat.id) {  // back in it by now
      C.reply.put(C.reply.current(), (text) => [text.trimEnd(), words].filter(Boolean).join(" "));
      return;
    }
    drafts.add(chat.id, words);
    toast(`What you said waits in “${chat.title}”.`);
  }

  function updateDictateButton() {
    const btn = $("#cx-mic");
    const cancelBtn = $("#cx-mic-cancel");
    if (!btn) return;
    refit();
    btn.classList.toggle("recording", C.dictating);
    if (cancelBtn) cancelBtn.hidden = !C.dictating;
    btn.classList.toggle("shown", C.dictating);  // also when you hid it: that you're recorded is never out of sight
    if (C.dictating) {
      const s = Math.max(0, Math.floor((Date.now() - C.dictateStart) / 1000));
      const clock = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
      btn.title = "Stop recording and insert text · Shift+Enter: a new line";
      btn.replaceChildren(icon("stop", "small"), clock);
    } else {
      btn.title = "Voice input (speech to text)";
      btn.replaceChildren(icon("mic", "small"));
    }
  }

  function composer() {
    const chat = C.chat;
    const box = el("textarea", { id: "cx-input", rows: 1, "data-chat": chat.id, placeholder: `Ask ${agentName(chat)} to build, fix or explain something… (@ for files, / for commands)`, "aria-label": "Message Codoh", "aria-autocomplete": "list" });
    const resize = () => { RP.fitBox(box, 240); };
    box.addEventListener("input", () => { if (C.pending && !C.dictating) dropTidy(); resize(); typedChanged(box); mentionList(box); });
    box.addEventListener("click", () => mentionList(box));
    box.addEventListener("scroll", () => { const m = $("#cx-input-mirror"); if (m) m.scrollTop = box.scrollTop; });
    box.addEventListener("focus", () => loadPaths());
    // the list closes when you leave the box, not when you're back in it (or in the next chat's)
    box.addEventListener("blur", () => setTimeout(() => { if (document.activeElement !== $("#cx-input")) closeMentions(); }, 120));
    box.addEventListener("paste", (e) => {
      const files = [...((e.clipboardData && e.clipboardData.items) || [])]
        .filter((it) => it.kind === "file").map((it) => it.getAsFile()).filter(Boolean);
      if (files.length) { e.preventDefault(); uploadBrowserFiles(files); }
    });
    box.addEventListener("keydown", (e) => {
      if (C.slash && slashKey(e, box)) return;
      if (C.mention && mentionKey(e, box)) return;
      if (e.key === "Tab" && !e.shiftKey && !e.ctrlKey && !e.altKey && nextBlank(box)) { e.preventDefault(); return; }
      if (C.tidied && C.tidied.box === box.value && C.tidied.now === C.tidied.text && (e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "z") {
        e.preventDefault();
        swapTidied();
        return;
      }
      if (recall.key(e)) return;
      if (!C.dictating && C.reply.key(e)) return;
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing && wordsComing()) {
        e.preventDefault();
        sendWhenIn();
        return;
      }
      if (e.key === "Escape" && tidyHere()) { e.preventDefault(); dropTidy(); return; }
      if (e.key === "Escape" && C.editing && !C.dictating) { e.preventDefault(); e.stopPropagation(); cancelEdit(); return; }
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {  // while it works: the route pill's way (story 240)
        e.preventDefault();
        sendTyped(!C.running ? "" : e.ctrlKey || e.metaKey ? "steer" : e.altKey ? "after" : C.route);
      }
      if (e.key === "Escape" && C.dictating) { e.preventDefault(); finishDictation(true); return; }
      if (e.key === "Escape" && C.running) { e.preventDefault(); stop(true); }
    });
    const above = el("div", { class: "cx-parts-side" }), below = el("div", { class: "cx-parts-side" });
    const wrap = el("div", { class: "cx-box" },
      el("div", { class: "cx-mentions", id: "cx-mentions", role: "listbox", hidden: true }),
      el("div", { class: "cx-cloud-hint cx-goal", id: "cx-goal", hidden: true }),
      el("div", { class: "cx-cloud-hint", id: "cx-cloud-hint", hidden: true }),
      el("div", { class: "cx-ctx-hint", id: "cx-ctx-hint", hidden: true }),
      el("div", { class: "cx-tidied", id: "cx-tidied", hidden: true }),
      el("div", { class: "cx-editing", id: "cx-editing", hidden: true }),
      el("div", { class: "cx-atts", id: "cx-attachments", hidden: !C.attachments.length }),
      el("div", { class: "cx-parts", id: "cx-parts" }, above,
        el("div", { class: "cx-input-wrap" }, el("div", { class: "cx-input-mirror", id: "cx-input-mirror", "aria-hidden": "true" }), box), below),
      el("div", { class: "cx-bar", id: "cx-bar" },
        el("div", { class: "cx-bar-left" },
          el("button", { class: "cx-pill", id: "cx-model-pill", type: "button", onclick: modelMenu }),
          el("button", { class: "cx-pill cx-tunable", id: "cx-mode-pill", type: "button", onclick: modeMenu }),
          el("button", { class: "cx-pill cx-tunable", id: "cx-where-pill", type: "button", onclick: whereMenu }),
          el("button", { class: "cx-pill cx-tunable", id: "cx-effort-pill", type: "button", onclick: effortMenu }),
          el("button", { class: "cx-pill", id: "cx-tune-pill", type: "button", onclick: tuneMenu }),
          el("button", { class: "cx-icon-btn", id: "cx-attach", type: "button", title: "Attach files or images (or paste/drop)", onclick: pickAttachments }, icon("clip")),
          el("button", { class: "cx-icon-btn cx-box-more", id: "cx-box-more", type: "button", title: "More: usage, context, skills, commands", "aria-label": "More",
            "aria-haspopup": "menu", onclick: boxMenu }, icon("dots"))),
        el("span", { class: "spacer" }),
        el("button", { class: `cx-pill cx-route-pill route-${C.route}`, id: "cx-route-pill", type: "button", hidden: !C.running,
          title: "Where a message goes while Codoh works", onclick: (e) => routeMenu(e.currentTarget, C.route, (r) => { C.route = r; updateSend(); }) },
          icon(ROUTES[C.route].icon), el("span", { class: "cx-route-text" }, ROUTES[C.route].label), icon("down", "small")),
        el("button", { class: "cx-pill cx-agents-pill", id: "cx-agents", type: "button", hidden: true, "aria-haspopup": "dialog", onclick: (e) => openAgents(e.currentTarget) }),
        el("button", { class: "cx-ctx", id: "cx-ctx", type: "button", hidden: true, onclick: (e) => openContext(e.currentTarget) }),
        el("button", { class: "cx-icon-btn", id: "cx-mic-cancel", type: "button", title: "Cancel recording", hidden: !C.dictating, onclick: () => finishDictation(true) }, icon("x", "small")),
        el("button", { class: "cx-mic", id: "cx-improve", type: "button", onclick: () => (wordsComing() ? toast("Let the words come in first.") : improves.press()) }, icon("wand", "small")),
        el("button", { class: "cx-mic", id: "cx-call", type: "button", title: "Talk with Codoh (voice call)", onclick: () => window.CodohCall && window.CodohCall.toggle() }, icon("call", "small")),
        el("button", { class: `cx-mic${C.dictating ? " recording" : ""}`, id: "cx-mic", type: "button", title: "Voice input (speech to text)", onclick: toggleDictation }, icon("mic", "small")),
        el("button", { class: "cx-send", id: "cx-send", type: "button", title: "Send", onclick: () => {
          if (wordsComing()) { sendWhenIn(); return; }
          if (C.running && !C.editing && !typedWords() && !C.attachments.length) stop(); else sendTyped(C.running ? C.route : "");
        } }, icon("send"))));
    holdFor(wrap.querySelector("#cx-send"), laterMenu);
    wrap.addEventListener("dragover", (e) => { e.preventDefault(); wrap.classList.add("drop-over"); });
    wrap.addEventListener("dragleave", () => wrap.classList.remove("drop-over"));
    wrap.addEventListener("drop", (e) => {
      e.preventDefault();
      wrap.classList.remove("drop-over");
      const path = e.dataTransfer && e.dataTransfer.getData("text/x-codoh-path");
      if (path) { insertMention(MN.token(path)); return; }  // a file from the tree: its @
      if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length) uploadBrowserFiles(e.dataTransfer.files);
    });
    const footer = el("footer", { class: "cx-composer" }, wrap);
    C.tidies.clear();
    C.sendWhenTidy = false;
    C.reply = RP.attach(box, { el, icon, before: above, after: below, cls: "cx", paint: marked, open: openPart,
      locked: () => C.dictating || box.readOnly, leave: leavePart, changed: () => partChanged(box) });
    arrangeBar(footer);
    fillPills(footer);
    if (C.barWatch) C.barWatch.disconnect();
    if (window.ResizeObserver) {
      C.barWatch = new ResizeObserver(() => requestAnimationFrame(fitBar));
      C.barWatch.observe(wrap);
    }
    requestAnimationFrame(() => { drawGoal(); renderAttachments(); updateDictateButton(); typedChanged(box); markBoxMore(); fitBar(); });
    return footer;
  }

  /* The chat's model, mode, effort or place changed: the box shows it in place. It is never
     rebuilt, so what is typed keeps its height, caret, scroll and focus (story 300). */
  function refreshComposer(refocus = true) {
    const box = $("#cx-input");
    if (!box || !C.chat) return;
    box.placeholder = `Ask ${agentName(C.chat)} to build, fix or explain something… (@ for files, / for commands)`;
    fillPills();
    const here = document.activeElement;
    const inBar = here && here.closest && here.closest(".cx-composer");
    if (refocus && (!here || here === document.body || inBar)) box.focus({ preventScroll: true });
  }

  /* ---------- Improve: the prompt written again by the AI, and back (engine/improve.py) ---------- */

  const improves = RP.improver({ reply: () => C.reply, say: (words) => toast(words),
    ask: (text, quote) => call("codoh_improve", text, C.chatId || "", quote), changed: () => drawImprove() });

  function drawImprove() {
    const btn = $("#cx-improve");
    if (!btn) return;
    const now = improves.state(), wrap = btn.closest(".cx-box");
    if (btn.dataset.now === now) return;
    btn.dataset.now = now;
    btn.title = RP.IMPROVES[now];
    btn.setAttribute("aria-label", btn.title);
    btn.classList.toggle("busy", now === "busy");
    btn.replaceChildren(icon(now === "better" ? "undo" : "wand", "small"));
    wrap.classList.toggle("improving", now === "busy");
  }

  /* ---------- the box's pills: drawn from the chat, and fitted to one row (story 291) ---------- */

  const MODE_SHORT = { ask: "Ask", auto_edit: "Edit", plan: "Plan", full: "Full" };
  const WHERE_SHORT = { local: "Here", cloud: "Cloud", auto: "Auto", copy: "Copy" };
  const label = (full, short) => el("span", { class: "cx-pill-label" },
    el("span", { class: "full" }, full), short ? el("span", { class: "short" }, short) : null);

  /* ---------- effort: only what the model has (story 292) ---------- */

  const EFFORT_LABEL = { minimal: "Minimal", low: "Low", medium: "Medium", high: "High", xhigh: "Extra high", max: "Max" };
  const EFFORT_SHORT = { ...EFFORT_LABEL, xhigh: "X-High" };

  /* The model list's entry for a chat's (or a step's) model: `by` has account and model. */
  function modelEntry(by) {
    const list = groupOf(by.account).models || [];
    const id = by.model || (by.account === "claude" ? "default" : (list[0] || {}).id);
    return list.find((m) => m.id === id || (m.ids || []).includes(id)) || null;
  }

  /* The efforts the model has: a list ([] when it has none), or null when it didn't say. */
  function effortsOf(by) {
    const m = modelEntry(by);
    return m && Array.isArray(m.efforts) ? m.efforts : null;
  }

  /* The effort in use: the one picked, or the one an old chat's model is fixed to. */
  function chosenEffort(by, effort) {
    if (effort) return effort;
    const m = modelEntry(by);
    if (m && m.variants && by.model && by.model !== m.id) {
      return Object.keys(m.variants).find((k) => m.variants[k] === by.model) || "";
    }
    return "";
  }

  /* What an effort pill says: {label, short, title, none (no effort to pick)}. */
  function effortInfo(by, effort = by.effort || "") {
    const efforts = effortsOf(by);
    if (efforts && !efforts.length) {
      const fixed = /\((minimal|low|medium|high|x-?high|max)\)\s*$/i.test(modelName(by));
      return { label: "Effort", short: "", none: true,
        title: fixed ? "This model's effort is part of its name" : "This model has no effort setting" };
    }
    const now = chosenEffort(by, effort);
    const m = modelEntry(by);
    if (now) return { label: EFFORT_LABEL[now] || now, short: EFFORT_SHORT[now] || now, title: `Effort: ${EFFORT_LABEL[now] || now}`, none: false };
    const auto = m && m.default_effort ? `Auto: ${EFFORT_LABEL[m.default_effort] || m.default_effort}, this model's default` : "How hard it thinks: the model's own default";
    return { label: "Effort", short: "", title: auto, none: false };
  }

  /* The effort menu's section for a chat or a step. `run(value)` saves the choice. */
  function effortSection(by = C.chat, effort = (C.chat && C.chat.effort) || "", run = (value) => configure({ effort: value }), title = "How hard it thinks") {
    const efforts = effortsOf(by);
    if (efforts && !efforts.length) return { title, empty: effortInfo(by, effort).title + "." };
    const list = efforts ? efforts.map((e) => [e, EFFORT_LABEL[e] || e]) : EFFORTS.slice(1);
    const m = modelEntry(by);
    const now = chosenEffort(by, effort);
    const autoLine = m && m.default_effort ? `${EFFORT_LABEL[m.default_effort] || m.default_effort}, the model's default` : "The model's own default";
    return { title, options: [["", "Auto"], ...list].map(([value, name], i) => ({
      label: name,
      line: value === "" ? autoLine : i === list.length && list.length > 1 ? "Slowest, uses more of your plan" : i === 1 && list.length > 1 ? "Quickest" : "",
      selected: now === value, run: () => run(value),
    })) };
  }

  /* The model, mode, where and effort pills (and the one that holds the last three when the box
     is narrow) show the chat's settings. `root`: the composer, before it's on the page. */
  function fillPills(root = document) {
    const chat = C.chat;
    if (!chat) return;
    const q = (id) => root.querySelector(`#${id}`);
    const target = C.queueTarget;
    const model = q("cx-model-pill");
    if (model) {
      const name = target ? `Next → ${target.name}` : modelName(chat);
      model.classList.toggle("queue-target", Boolean(target));
      model.title = target ? `Next queued message goes to ${target.name}` : `Model: ${modelName(chat)} (${paidBy(chat)})`;
      model.setAttribute("aria-label", model.title);
      model.replaceChildren(el("span", { class: `cx-dot ${target ? target.agent : chat.agent}` }), el("span", { class: "cx-pill-name" }, name), icon("down", "small"));
    }
    const mode = MODES.find((m) => m[0] === chat.mode) || MODES[0];
    const where = whereOf(chat);
    const on = where[0] === "local" && away() ? CM.nameOf(away()) : "";
    const whereWord = on || WHERE_SHORT[where[0]] || "Here";
    const effort = effortInfo(chat);
    const cloudTakes = chat.where === "cloud" && Array.isArray(chat.cloud_takes) ? chat.cloud_takes : null;
    const cloudName = `${agentName(chat)}'s cloud`;
    const decides = (what) => Boolean(cloudTakes && !cloudTakes.includes(what));
    const modePill = q("cx-mode-pill");
    if (modePill) {
      modePill.className = `cx-pill cx-tunable mode-${chat.mode}${decides("mode") ? " cloud-decides" : ""}`;
      modePill.title = decides("mode") ? `Set by ${cloudName}: it works on a copy with its own permissions`
        : cloudTakes && CLOUD_MODE[chat.agent] ? `${mode[1]}: in ${cloudName}, ${CLOUD_MODE[chat.agent][chat.mode] || mode[2]}`
        : `${mode[1]}: ${mode[2]}`;
      modePill.setAttribute("aria-label", `Mode: ${mode[1]}`);
      modePill.replaceChildren(icon(mode[3]), label(mode[1], MODE_SHORT[mode[0]]), icon("down", "small"));
    }
    const wherePill = q("cx-where-pill");
    if (wherePill) {
      wherePill.title = chat.where_note || `Where it runs: ${on ? `On ${on}` : where[1]}`;
      wherePill.setAttribute("aria-label", `Where it runs: ${on ? `On ${on}` : where[1]}`);
      wherePill.replaceChildren(icon(where[3]), label(whereWord), icon("down", "small"));
    }
    const effortPill = q("cx-effort-pill");
    if (effortPill) {
      effortPill.classList.toggle("none", effort.none);
      effortPill.classList.toggle("cloud-decides", decides("effort"));
      effortPill.title = decides("effort") ? `Set by ${cloudName}: it doesn't take an effort from Codoh` : effort.title;
      effortPill.setAttribute("aria-label", effort.title);
      effortPill.replaceChildren(icon("gauge"), label(effort.label, effort.short), icon("down", "small"));
    }
    const tune = q("cx-tune-pill");
    if (tune) {
      tune.className = `cx-pill mode-${chat.mode}`;
      const parts = {  // the ones you have on the bar
        access: [MODE_SHORT[mode[0]] || mode[1], mode[1], mode[3]],
        where: [whereWord, `runs ${on ? `on ${on}` : where[1].toLowerCase()}`, where[3]],
        effort: [effort.short || "Auto", effort.title, "gauge"],
      };
      const shown = tunedShown().map((n) => parts[n]);
      if (!tunedShown().includes("access")) tune.className = "cx-pill";
      const words = shown.map((p) => p[0]).join(" · ");
      tune.title = shown.map((p) => p[1]).join(" · ");
      tune.setAttribute("aria-label", `Mode, where it runs and effort: ${words}`);
      tune.replaceChildren(...shown.map((p) => icon(p[2])), el("span", { class: "cx-tune-text" }, words), icon("down", "small"));
    }
    requestAnimationFrame(fitBar);
  }

  /* Everything on one row (no hint text: the keys are in the send button's tooltip, story 300):
     when it doesn't fit, the labels get short, then
     mode, where and effort become one pill, then that pill shows only icons, then the model's
     name gets shorter ("…"). Measured, so it works with any theme's fonts. */
  const FIT = ["fit2", "fit3", "fit4", "fit5", "fit6"];
  function fitBar() {
    const box = document.querySelector(".cx-composer .cx-box");
    const bar = box && box.querySelector(".cx-bar");
    if (!bar || !bar.isConnected) return;
    box.classList.remove(...FIT);
    for (const node of bar.querySelectorAll(".cx-over")) node.classList.remove("cx-over");
    const over = () => bar.scrollWidth > bar.clientWidth + 1;
    for (const level of FIT) {
      if (!over()) break;
      box.classList.add(level);
    }
    // still too much (your own order): the last ones on the left go into the ⋯ for now, then the right's
    if (over()) {
      const left = [...bar.querySelector(".cx-bar-left").children].filter((n) => n.id !== "cx-box-more").reverse();
      const right = CL.box().right.map((n) => barNode(n, bar)).filter((n) => n && n.id !== "cx-route-pill" && !(n.id === "cx-mic" && C.dictating));
      for (const node of [...left, ...right]) {
        if (!over()) break;
        if (node.offsetParent) node.classList.add("cx-over");
      }
    }
    markBoxMore();
  }
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(() => fitBar());
    document.fonts.addEventListener("loadingdone", () => fitBar());  // Codoh's own letters are wider than the ones before them
  }

  /* A cloud task that Codoh can't stop (Claude's, Codex's): stop it on its own site (story 316). */
  function stuckInCloud() {
    const t = C.running && C.chat && C.chat.cloud_task;
    return t && t.state === "running" && t.stoppable === false ? t : null;
  }

  function updateSend() {
    const button = $("#cx-send");
    const box = $("#cx-input");
    if (!button || !box) return;
    const typed = Boolean(typedWords() || C.attachments.length || wordsComing());
    const stopping = C.running && !typed && !C.editing;  // typed while it works: where the route pill says
    const route = ROUTES[C.queueTarget ? "after" : C.route] || ROUTES.auto;
    const there = stopping ? stuckInCloud() : null;  // no red Stop that doesn't stop
    button.classList.toggle("stop", stopping && !there);
    button.classList.toggle("stop-there", Boolean(there));
    button.title = C.sendWhenTidy ? "Sends when your words are in"
      : there ? `Codoh can't stop ${agentName(there)}'s cloud task: stop it on ${there.site || "its page"}`
      : stopping ? "Stop (Esc)"
      : C.editing ? "Save it in the queue (Enter) · Esc to cancel"
      : C.running ? `${C.queueTarget ? `Queue for ${C.queueTarget.name}` : route.label} (Enter)${stuckInCloud() ? "" : " · Esc to stop"}`
      : "Send (Enter) · Shift+Enter for a new line · right-click or hold: later";
    button.setAttribute("aria-label", there ? `Stop on ${there.site || "its page"}` : stopping ? "Stop" : C.editing ? "Save" : "Send");
    button.replaceChildren(C.sendWhenTidy ? el("span", { class: "cx-spin" }) : icon(there ? "external" : stopping ? "stop" : C.editing ? "check" : C.running && C.route !== "auto" ? route.icon : "send"));
    button.disabled = (!C.running || Boolean(C.editing)) && !typed;
    const pill = $("#cx-route-pill");
    if (pill) {
      pill.hidden = !CL.active() && (!C.running || Boolean(C.queueTarget) || Boolean(C.editing));
      pill.className = `cx-pill cx-route-pill route-${C.route}`;
      pill.replaceChildren(icon(ROUTES[C.route].icon), el("span", { class: "cx-route-text" }, ROUTES[C.route].label), icon("down", "small"));
      pill.setAttribute("aria-label", `Where a message goes while Codoh works: ${ROUTES[C.route].label}`);
    }
    box.placeholder = C.reply && C.reply.current().quote ? "Write about this part… or select another one to add it below"
      : C.editing ? "The queued message…"
      : C.running ? "Codoh is working… add to the task, ask, or queue what's next"
      : `Ask ${agentName(C.chat)} to build, fix or explain something… (@ for files, / for commands)`;
    refit();
  }

  /* Fit the row again when what's on it changed (not on every key). */
  function refit() {
    const pill = $("#cx-route-pill");
    const sig = [pill && pill.hidden, C.route, Boolean(C.editing), C.dictating, Boolean(C.queueTarget)].join("|");
    if (sig === C.fitSig) return;
    C.fitSig = sig;
    requestAnimationFrame(fitBar);
  }

  /* ---------- @ a file or folder: the list above the message box (story 236) ---------- */

  const MN = window.CodohMentions;
  const PATHS_FOR = 15000;  // ms the project's list is kept

  /* The project's files and folders, kept a little (the picker ranks them as you type). */
  function loadPaths(force = false) {
    if (!C.chat) return Promise.resolve(null);
    const folder = C.chat.folder;
    const kept = C.paths;
    if (!force && kept && kept.folder === folder && Date.now() - kept.at < PATHS_FOR) return Promise.resolve(kept);
    if (C.pathsLoading && C.pathsLoading.folder === folder) return C.pathsLoading.promise;
    const promise = call("codoh_paths", folder).then((r) => {
      C.pathsLoading = null;
      if (!r || !r.ok) return null;
      const states = r.states || {};
      const entries = [...(r.folders || []).map((path) => ({ path, kind: "folder" })),
        ...(r.files || []).map((path) => ({ path, kind: "file", state: states[path] || "" }))];
      C.paths = { folder, at: Date.now(), entries, set: new Set([...(r.files || []), ...(r.folders || [])]), states };
      const box = $("#cx-input");
      if (box) typedChanged(box);
      return C.paths;
    });
    C.pathsLoading = { folder, promise };
    return promise;
  }

  function knownPath(path) {
    const kept = C.paths;
    if (!kept || !C.chat || kept.folder !== C.chat.folder) return false;
    const clean = path.replace(/\\/g, "/").replace(/^\.\//, "");
    return kept.set.has(clean) || kept.set.has(`${clean}/`);
  }

  /* The box changed: its mentions are highlighted (a layer behind it) and listed as chips. */
  function typedChanged(box) {
    updateSend();
    draftSoon();
    cloudHint(typedWords());
    drawMirror(box);
    tidiedLine();
    drawImprove();
    const found = C.reply ? C.reply.words().flatMap((text) => MN.spans(text, knownPath)) : [];
    const key = (list) => list.map((m) => `${m.path}:${m.from}-${m.to}`).join("|");
    const pointed = found.map((m) => ({ ...m, kind: m.path.endsWith("/") || (C.paths && C.paths.set.has(`${m.path}/`)) ? "folder" : "file" }));
    if (key(pointed) !== key(C.pointed || [])) { C.pointed = pointed; renderAttachments(); }
  }

  /* The layer behind the box: the @mentions marked, or while dictated words aren't final, the
     whole message drawn there with those words grey (a textarea can't colour its text). */
  function drawMirror(box) {
    const found = MN.spans(box.value, knownPath);
    const mirror = $("#cx-input-mirror");
    if (!mirror) return found;
    const pend = C.pending && C.pending.end <= box.value.length ? C.pending : null;
    const v = box.value;
    if (pend) {
      mirror.replaceChildren(v.slice(0, pend.start), el("span", { class: "cx-pending" }, v.slice(pend.start, pend.end)), `${v.slice(pend.end)}\n`);
    } else {
      mirror.replaceChildren(...marked(v, found), "\n");
    }
    const wrap = mirror.parentElement;
    if (wrap) {
      wrap.classList.toggle("pending", Boolean(pend));
      wrap.classList.toggle("tidying", Boolean(pend && tidyHere()));
    }
    mirror.scrollTop = box.scrollTop;
    box.classList.toggle("has-mentions", !pend && found.length > 0);
    return found;
  }

  /* Words with their mentions marked. */
  function marked(text, found = MN.spans(text, knownPath)) {
    const nodes = [];
    let at = 0;
    for (const m of found) {
      nodes.push(text.slice(at, m.start), el("mark", {}, text.slice(m.start, m.end)));
      at = m.end;
    }
    nodes.push(text.slice(at));
    return nodes;
  }

  /* A chip's ×: its mention leaves the message. */
  function dropMention(m) {
    const box = $("#cx-input");
    if (!box || !C.reply) return;
    C.reply.edit((text) => {
      const now = MN.spans(text, knownPath).find((x) => x.path === m.path && x.from === m.from && x.to === m.to);
      return now ? (text.slice(0, now.start) + text.slice(now.end).replace(/^ /, "")).replace(/^\s+/, "") : null;
    });
    box.focus();
  }

  /* A mention put in the box at the caret (from the tree, Preview's lines). */
  function insertMention(text) {
    const box = $("#cx-input");
    if (!box) return;
    const at = document.activeElement === box ? box.selectionStart : box.value.length;
    const before = box.value.slice(0, at);
    const lead = before && !/\s$/.test(before) ? " " : "";
    box.value = `${before}${lead}${text} ${box.value.slice(at).replace(/^\s+/, "")}`;
    const caret = before.length + lead.length + text.length + 1;
    box.focus();
    box.setSelectionRange(caret, caret);
    box.dispatchEvent(new Event("input"));
  }

  function mentionList(box) {
    if (!C.chat || box.selectionStart !== box.selectionEnd) { closeMentions(); return; }
    if (slashList(box)) return;
    const tok = MN.tokenAt(box.value, box.selectionStart);
    if (!tok) { closeMentions(); return; }
    const list = $("#cx-mentions");
    if (!list) return;
    const kept = C.paths && C.paths.folder === C.chat.folder ? C.paths : null;
    if (!kept || Date.now() - kept.at > PATHS_FOR) {
      loadPaths().then((got) => { if (got && !kept && $("#cx-input") === box && C.mention) mentionList(box); });
    }
    if (!kept) {
      list.hidden = false;
      list.replaceChildren(el("div", { class: "cx-mention-empty" }, "Looking at the project's files…"));
      C.mention = { found: [], at: 0, tok };
      return;
    }
    const boost = {};
    for (const path of Object.keys(kept.states || {})) boost[path] = 200;
    (C.recent || []).forEach((path, i) => { boost[path] = (boost[path] || 0) + 150 - i * 8; });
    const found = MN.rank(tok.query, kept.entries, boost, 30);
    if (!found.length) {
      list.hidden = false;
      list.replaceChildren(el("div", { class: "cx-mention-empty" }, `No file or folder matches “${tok.query}”. Keep typing, or Esc.`));
      C.mention = { found: [], at: 0, tok };
      return;
    }
    const same = C.mention && C.mention.tok && C.mention.tok.query === tok.query;
    C.mention = { found, at: same ? Math.min(C.mention.at, found.length - 1) : 0, tok };
    drawMentions(box);
  }

  function drawMentions(box) {
    const list = $("#cx-mentions");
    if (!list || !C.mention) return;
    list.hidden = false;
    list.replaceChildren(
      el("div", { class: "cx-menu-title" }, C.mention.tok.query ? "Files and folders" : "Changed and recent first"),
      el("div", { class: "cx-mention-rows" }, ...C.mention.found.map((m, i) => {
        const bare = m.path.replace(/\/$/, "");
        const cut = bare.lastIndexOf("/");
        const name = bare.slice(cut + 1) + (m.kind === "folder" ? "/" : "");
        const dir = cut > 0 ? bare.slice(0, cut) : "";
        return el("button", {
          class: `cx-mention cx-mention-file${i === C.mention.at ? " on" : ""}`, type: "button", role: "option", "aria-selected": String(i === C.mention.at),
          onmousedown: (e) => { e.preventDefault(); C.mention.at = i; pickMention(box, m.kind === "folder" && e.detail > 1); },
        }, icon(m.kind === "folder" ? "folder" : "file", "small"), el("b", {}, name), dir ? el("small", { class: "cx-mention-dir" }, dir) : null,
        m.state ? el("span", { class: `cx-tree-dot ${m.state}`, title: m.state }) : null);
      })),
      el("div", { class: "cx-mention-keys" }, "↑↓ to move · Enter to add · Tab opens a folder · Esc"));
    const on = list.querySelector(".cx-mention.on");
    if (on) on.scrollIntoView({ block: "nearest" });
    box.setAttribute("aria-expanded", "true");
  }

  function mentionKey(e, box) {
    const m = C.mention;
    if (e.key === "Escape") { e.preventDefault(); closeMentions(); return true; }
    if (!m.found.length) return false;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      m.at = (m.at + (e.key === "ArrowDown" ? 1 : m.found.length - 1)) % m.found.length;
      drawMentions(box);
      return true;
    }
    if (e.key === "Tab") { e.preventDefault(); pickMention(box, m.found[m.at].kind === "folder"); return true; }
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); pickMention(box); return true; }
    return false;
  }

  /* The picked path replaces what was typed after @. A folder opened (Tab) lists what's in it. */
  function pickMention(box, open = false) {
    const m = C.mention && C.mention.found[C.mention.at];
    if (!m) return;
    const tok = C.mention.tok;
    const ins = MN.token(m.path) + (open ? "" : " ");
    box.value = `${box.value.slice(0, tok.start)}${ins}${box.value.slice(tok.end).replace(open ? /^$/ : /^\s+/, "")}`;
    const caret = tok.start + ins.length;
    box.setSelectionRange(caret, caret);
    box.focus();
    typedChanged(box);
    if (open) { C.mention = null; mentionList(box); return; }
    closeMentions();
  }

  function closeMentions() {
    C.mention = null;
    C.slash = null;
    const list = $("#cx-mentions");
    if (list) { list.hidden = true; list.replaceChildren(); }
    const box = $("#cx-input");
    if (box) box.setAttribute("aria-expanded", "false");
  }

  /* ---------- the / menu (story 306) ---------- */

  /* Codoh's own commands, for every agent: they run here, never sent. Later stories add theirs
     (context, compact, fork, skills). `anchor` is where a menu they open goes. */
  const pillOr = (id) => { const p = $(`#${id}`); return p && p.offsetParent ? p : $("#cx-box-more") || $("#cx-input"); };  // hidden: at the ⋯
  const goalHint = () => { window.Codoh.draft("/goal "); toast('Say what should be reached. A check can go with it: --verify "pytest -q"'); };
  const CODOH_COMMANDS = [
    { name: "side", about: "Side chat in the right panel (shares context, doesn't clutter the thread)", hint: "[question]", takeArg: true, run: (arg) => openSideChat(arg) },
    { name: "btw", about: "Alias for /side — quick side question in the right panel", hint: "[question]", takeArg: true, run: (arg) => openSideChat(arg) },
    { name: "goal", about: "It goes on by itself until that's reached", hint: '[what] --verify "pytest -q"', takeArg: true, sendAsTyped: true, run: () => goalHint() },
    { name: "secret", about: "A key or password the agent may use, kept out of the chat", run: () => window.CodohWorkbench.secrets() },
    { name: "context", about: "How full the context is", run: () => openContext(pillOr("cx-ctx")) },
    { name: "compact", about: "Sum up the chat so far, to free the context", hint: "[what to keep]", sendAsTyped: true, run: () => compactNow() },
    { name: "skills", about: "The agent's skills and commands; add one", run: () => openSkills() },
    { name: "usage", about: "How much of your plans is used", run: () => openUsage(pillOr("cx-model-pill")) },
    { name: "spending", about: "What the tokens of each plan are worth", run: () => openSpending() },
    { name: "clear", about: "A fresh start: the agent forgets this chat; the messages stay here", run: () => clearChat() },
    { name: "fork", about: "A new chat that goes on from here; this one stays as it is", run: () => forkChat() },
    { name: "model", about: "Pick the model for this chat", run: () => modelMenu({ currentTarget: pillOr("cx-model-pill") }) },
    { name: "effort", about: "How hard it thinks", run: () => effortMenu({ currentTarget: pillOr("cx-effort-pill") }) },
    { name: "mode", about: "Ask first, edit on its own, plan, or full access", run: () => modeMenu({ currentTarget: pillOr("cx-mode-pill") }) },
  ];

  /* ---------- Ctrl+K: one search over everything (story 312) ---------- */

  const SETTINGS_PAGES = [["ai", "AI & Orchestrator", "Models, plans, the AI order"], ["voice", "Voice & Dictation", "Speaking, dictation, spoken alerts"],
    ["phone", "Phone App", "Codoh on your phone"], ["computers", "Computers", "Your laptop's and PC's chats, and moving one"],
    ["themes", "Themes", "Colours and themes"], ["general", "General", "Start-up, notifications, updates"],
    ["abdoh", "Abdoh", "The link with Abdoh"]];
  const PAL_KINDS = { chat: "Chat", message: "Message", prompt: "Prompt", project: "Project", file: "File", run: "Run", command: "Command", setting: "Settings" };
  const PAL_ORDER = ["chat", "prompt", "command", "project", "run", "setting", "file"];

  function palEntries() {
    const st = C.state || {};
    const folderName = (f) => String(f || "").split(/[\\/]/).filter(Boolean).pop() || f;
    const plain = (s) => String(s || "").replace(/[`*_#>]/g, "");
    const chats = (st.chats || []).map((c) => ({ kind: "chat", title: c.title || "New chat", line: [CM.idOf(c.id) && CM.nameOf(CM.idOf(c.id)), plain(c.last) || folderName(c.folder)].filter(Boolean).join(" · "), also: plain(c.last),
      when: c.updated || 0, run: () => go(c.id) }));
    const projects = (st.folders || []).map((f) => ({ kind: "project", title: f.name || folderName(f.path), line: CM.idOf(f.path) ? `${CM.nameOf(CM.idOf(f.path))}: ${CM.plain(f.path)}` : f.path, run: () => {
      const latest = (st.chats || []).filter((c) => projectOf(c) === f.path).sort((a, b) => (b.updated || 0) - (a.updated || 0))[0];
      if (latest) go(latest.id); else newChat(f.path);
    } }));
    const commands = [
      { kind: "command", title: "New chat", line: "In this project", run: () => newChat() },
      ...(general() ? [{ kind: "command", title: "New chat without a project", line: "For general things", run: () => newChat(general().path) }] : []),
      { kind: "command", title: "Open a folder…", line: "Start in another project", run: () => openFolder() },
      ...(archivedIn() ? [{ kind: "command", title: "Archived chats", line: "Open one, or bring it back", run: () => openArchive() }] : []),
      { kind: "command", title: "Terminal", line: "Show or hide the terminal (Ctrl+`)", run: () => toggleTerminal() },
      ...(C.chat ? TERM_SIZES.map(([size, name, line]) => ({ kind: "command", title: `Terminal: ${name}`, line, run: () => { if (!C.termOpen) toggleTerminal(); sizeTerminal(size); } })) : []),
      { kind: "command", title: "Files", line: "The project's files", run: () => openInspector("files") },
      ...(C.chat ? [{ kind: "command", title: "Your prompts", line: "Texts you use often", run: () => openPrompts() }] : []),
      ...(C.chat ? CODOH_COMMANDS.map((c) => ({ kind: "command", title: `/${c.name}`, line: c.about, run: () => c.run() })) : []),
    ];
    const settings = SETTINGS_PAGES.map(([id, title, line]) => ({ kind: "setting", title, line, run: () => window.openCodohSettings(id) }));
    return [...chats, ...commands, ...projects, ...settings];
  }

  const PAL_ICONS = { chat: "bubble", message: "bubble", prompt: "bookmark", project: "folder", file: "file", run: "play", command: "command", setting: "sliders" };

  function openPalette() {
    closeMenu();
    const page = window.CodohBeside && window.CodohBeside.front() ? window.CodohBeside.page() : window.Codoh;
    need("palette.js").then(() => Palette.open({ ...page.palette(), icon: (kind) => icon(PAL_ICONS[kind] || "dots", "small") }));
  }

  /* What it finds, for the chat of this page. */
  function paletteOptions() {
    let give = () => {};
    const look = messageSearch(() => give(look.chats.slice(0, 12).map((c) => ({ kind: "message", title: c.title || "New chat", line: c.hits[0].text, run: () => goToMessage(c.chat, c.hits[0].item, look.typed) }))));
    return {
      placeholder: "Search chats, files, commands, settings…", kinds: PAL_KINDS, order: PAL_ORDER, entries: palEntries(),
      search: (typed, show) => { give = show; look.type(typed); },
      later: (add) => {  // the open project's files and Run scripts, as they come
        if (!C.chat) return;
        myPrompts().then((all) => add(all.map((p) => ({ kind: "prompt", title: p.name, line: p.text.split("\n")[0], also: p.text, run: () => usePrompt(p) }))));
        loadPaths().then((p) => {
          if (p) add(p.entries.filter((x) => x.kind === "file").map((x) => ({ kind: "file", title: x.path.split("/").pop(), line: x.path, also: x.path, typed: true, run: () => openFilePreview(x.path, 1) })));
        });
        call("codoh_runs", C.chatId).then((r) => {
          if (r && r.ok) add([...r.found, ...r.own].map((x) => ({ kind: "run", title: `Run ${x.name}`, line: x.command, run: () => (x.running ? showRun(x.term_id) : startRun(x)) })));
        });
      },
    };
  }

  /* ---------- Run buttons (story 311) ---------- */

  const isWeb = (path) => /^https?:\/\//i.test(String(path || ""));
  const webName = (url) => url.replace(/^https?:\/\//i, "").replace(/\/$/, "");

  /* A web page in Preview: the dev server a run started. */
  function webView(url) {
    const frame = el("iframe", { class: "cx-pv-web", src: url, title: url });
    const bar = el("div", { class: "cx-prev-bar" },
      icon("web", "small"), el("span", { class: "cx-pv-url mono", title: url }, url), window.CodohWorkbench.picker(frame, url),
      el("button", { class: "cx-icon-btn", type: "button", title: "Load it again", "aria-label": "Load it again", onclick: () => { frame.src = url; } }, icon("refresh", "small")),
      el("button", { class: "cx-icon-btn", type: "button", title: "Open in your browser", "aria-label": "Open in your browser", onclick: () => call("open_link", url) }, icon("external", "small")));
    return [bar, frame];
  }

  function openWebPreview(url) {
    if (inMain("openWebPreview", url)) return;
    if (!C.chat) return;
    if (!C.pv) pvLoad();
    C.inspectorTab = "preview";
    C.changesOpen = true;
    syncInspectorChips();
    pvRemember();
    pvOpenTab(url, 1, 0, false);
    pvRead(url);
    drawPreview();
  }

  async function openRuns(anchor) {
    const panel = el("div", { class: "cx-menu cx-runs", role: "dialog", "aria-label": "Run" }, el("div", { class: "cx-menu-empty" }, "Looking for the project's scripts…"));
    place(panel, anchor, "down");
    const res = await call("codoh_runs", C.chatId);
    if (!panel.isConnected) return;
    if (!res || !res.ok) { panel.replaceChildren(el("div", { class: "cx-menu-empty" }, (res && res.error) || "Couldn't look for scripts.")); return; }
    const row = (r, mine) => el("div", { class: `cx-run-row${r.running ? " on" : ""}` },
      el("button", { class: "cx-run-go", type: "button", title: r.running ? `${r.name} is running: show it` : r.command,
        onclick: () => { closeMenu(); if (r.running) showRun(r.term_id); else startRun(r); } },
        r.running ? el("span", { class: "cx-spin" }) : icon("play", "small"),
        el("span", { class: "cx-menu-text" }, el("b", {}, r.name), el("small", { class: "mono" }, r.command))),
      r.running ? el("button", { class: "cx-icon-btn", type: "button", title: `Stop ${r.name}`, "aria-label": `Stop ${r.name}`,
        onclick: async () => { closeMenu(); await call("codoh_term_stop", C.chatId, r.term_id); syncTerminal(false); } }, icon("stop", "small")) : null,
      mine ? el("button", { class: "cx-icon-btn", type: "button", title: `Change ${r.name}`, "aria-label": `Change ${r.name}`,
        onclick: () => { closeMenu(); runForm(r); } }, icon("pencil", "small")) : null);
    const groups = new Map();
    for (const r of res.found) groups.set(r.from, [...(groups.get(r.from) || []), r]);
    const sections = [...groups.entries()].map(([from, runs]) => [el("div", { class: "cx-menu-title" }, from), ...runs.map((r) => row(r, false))]);
    panel.replaceChildren(
      el("div", { class: "cx-runs-list" },
        ...sections.flat(),
        res.own.length ? el("div", { class: "cx-menu-title" }, "Yours") : null,
        ...res.own.map((r) => row(r, true)),
        !res.found.length && !res.own.length ? el("div", { class: "cx-menu-empty" }, "No scripts found in package.json, pyproject.toml, a Makefile or manage.py.") : null),
      el("button", { class: "cx-menu-item", type: "button", onclick: () => { closeMenu(); runForm(null); } },
        icon("plus"), el("span", { class: "cx-menu-text" }, el("b", {}, "Add a command"), el("small", {}, "Kept by Codoh for this folder"))));
    place(panel, anchor, "down");
  }

  async function startRun(r) {
    const res = await call("codoh_run_start", C.chatId, r.key);
    if (!res || !res.ok) { toast((res && res.error) || "Couldn't run it.", true); return; }
    if (res.url) C.runUrls[res.term_id] = res.url;
    C.runOffer.delete(res.term_id);
    showRun(res.term_id);
  }

  function showRun(termId) {
    if (inMain("showRun", termId)) return;
    if (!C.termOpen) toggleTerminal();
    if (termId) selectTerminalTab(termId);
    syncTerminal(false);
  }

  /* A dev server's address in a run's output (or the one given with the command): Preview
     offers to open it, once per run. */
  function drawRunOffer() {
    const slot = $("#cx-term-offer");
    if (!slot) return;
    const tabs = [...C.termTabs].sort((a, b) => (b.id === C.termActiveId) - (a.id === C.termActiveId));
    const tab = tabs.find((t) => t.running && (t.address || C.runUrls[t.id]) && C.runOffer.get(t.id) !== (t.address || C.runUrls[t.id]));
    if (!tab) { slot.hidden = true; slot.replaceChildren(); return; }
    const url = tab.address || C.runUrls[tab.id];
    const done = () => { C.runOffer.set(tab.id, url); drawRunOffer(); };
    slot.hidden = false;
    slot.replaceChildren(icon("web", "small"), el("span", {}, el("b", {}, tab.name), ` is up at ${webName(url)}`),
      el("span", { class: "spacer" }),
      el("button", { class: "btn small primary", type: "button", onclick: () => { done(); openWebPreview(url); } }, "Open in Preview"),
      el("button", { class: "cx-icon-btn", type: "button", title: "Not now", "aria-label": "Not now", onclick: done }, icon("x", "small")));
  }

  function runForm(run) {
    const name = el("input", { type: "text", class: "cx-input-line", maxlength: "40", placeholder: "dev", value: run ? run.name : "" });
    const command = el("input", { type: "text", class: "cx-input-line mono", spellcheck: "false", placeholder: "npm run dev -- --port 3000", value: run ? run.command : "" });
    const url = el("input", { type: "text", class: "cx-input-line", spellcheck: "false", placeholder: "http://localhost:3000 (optional)", value: run ? run.url || "" : "" });
    const save = async () => {
      const res = await call("codoh_run_save", C.chatId, { name: name.value, command: command.value, url: url.value }, run ? run.name : "");
      if (!res || !res.ok) { toast((res && res.error) || "Couldn't keep it.", true); return; }
      dialog.close();
      toast(`${res.run.name} is in Run.`);
    };
    const body = el("div", { class: "cx-run-form" },
      el("label", {}, el("span", {}, "Name"), name),
      el("label", {}, el("span", {}, "Command"), command),
      el("label", {}, el("span", {}, "Preview address"), url),
      el("p", { class: "cx-use-note" }, "It runs in the project's folder, in a terminal tab of its own. Codoh keeps it: nothing is written into the project."));
    const actions = [
      run ? el("button", { class: "btn danger", type: "button", onclick: async () => { await call("codoh_run_delete", C.chatId, run.name); dialog.close(); toast(`${run.name} is gone from Run.`); } }, "Remove") : null,
      el("span", { class: "spacer" }),
      el("button", { class: "btn", type: "button", onclick: () => dialog.close() }, "Cancel"),
      el("button", { class: "btn primary", type: "button", onclick: save }, run ? "Save" : "Add"),
    ].filter(Boolean);
    const dialog = openModal({ title: run ? `Change ${run.name}` : "Add a command to Run", body, actions });
    name.focus();
  }

  /* Fork (story 310): a new chat with the conversation so far, or up to a message's reply. */
  async function forkChat(itemId = "") {
    const res = await call("codoh_fork", C.chatId, itemId);
    if (!res || !res.ok) { toast((res && res.error) || "Couldn't fork the chat.", true); return; }
    await refreshState();
    await openChat(res.chat.id);
    toast("Forked: what you say here stays in this chat.");
  }

  async function clearChat() {
    const res = await call("codoh_clear", C.chatId);
    if (!res || !res.ok) { toast((res && res.error) || "Couldn't start afresh.", true); return; }
    toast(`${agentName(C.chat)} starts afresh: it doesn't see the messages above.`);
    poll(true);
  }

  /* The agent's own commands and skills: asked once per chat, again while it's still finding
     them (Claude Code is started in the folder to list them). */
  function agentCommands(again = false) {
    const id = C.chatId;
    const kept = C.cmds && C.cmds.chatId === id ? C.cmds : null;
    if (kept && !again && (kept.data.known || Date.now() - kept.at < 4000)) return kept.data;
    if (!kept || !kept.asking) {
      const mine = C.cmds = { chatId: id, data: (kept && kept.data) || { items: [], known: false, loading: true }, at: Date.now(), asking: true };
      call("codoh_commands", id).then((data) => {
        if (C.cmds !== mine) return;
        mine.data = data || { items: [], known: false };
        mine.asking = false;
        mine.at = Date.now();
        const box = $("#cx-input");
        if (box && C.slash) slashList(box);
        if (data && data.loading) setTimeout(() => { if (C.cmds === mine && C.slash) { agentCommands(true); } }, 1500);
      });
    }
    return C.cmds.data;
  }

  /* ---------- your saved prompts (ABDOH_EPIC_27.md) ---------- */

  const PR = window.CodohPrompts;
  const promptsHere = () => PR.forFolder(C.prompts || [], C.chat && projectOf(C.chat));

  /* The ones for this chat's project. Asked for each time the / menu opens: the phone may have
     saved one meanwhile. */
  async function myPrompts() {
    const all = await call("codoh_prompts");
    if (Array.isArray(all)) C.prompts = all;
    return promptsHere();
  }

  /* A prompt's text in the box, instead of what's from `start` to `end`: its first blank is
     selected, Tab goes on to the next. */
  function putPrompt(box, prompt, start, end) {
    box.focus();
    box.setRangeText(prompt.text, start, end, "end");
    C.blanks = PR.blanks(prompt.text);
    box.dispatchEvent(new Event("input"));
    closeMentions();
    nextBlank(box, start);
  }

  function nextBlank(box, from = box.selectionEnd) {
    const at = C.blanks && C.blanks.length ? PR.next(box.value, C.blanks, from) : null;
    if (at) box.setSelectionRange(at.start, at.end);
    return Boolean(at);
  }

  /* From the list or Ctrl+K: after what's in the box. */
  function usePrompt(prompt) {
    const box = $("#cx-input");
    if (!box) return;
    if (box.value.trim()) box.value = `${box.value.trimEnd()}\n\n`;
    else box.value = "";
    putPrompt(box, prompt, box.value.length, box.value.length);
  }

  function promptForm(prompt, saved = () => {}) {
    const here = C.chat && projectOf(C.chat), other = prompt.project && !PR.forFolder([prompt], here).length;
    const project = other ? prompt.project : here;
    const name = el("input", { type: "text", class: "cx-input-line", maxlength: "60", placeholder: "Review my changes", value: prompt.name || "" });
    const text = el("textarea", { class: "cx-input-line cx-prompt-text", rows: "7", placeholder: "Review {what} and look for bugs. Don't change anything yet." });
    text.value = prompt.text || "";
    const only = el("input", { type: "checkbox", checked: Boolean(prompt.project) });
    const save = async () => {
      const res = await call("codoh_prompt_save", { id: prompt.id || "", name: name.value, text: text.value, project: only.checked ? project : "" });
      if (!res || !res.ok) { toast((res && res.error) || "Couldn't save it.", true); return; }
      C.prompts = res.prompts;
      dialog.close();
      toast(`“${res.prompt.name}” is saved. Type / to use it.`);
      saved();
    };
    const body = el("div", { class: "cx-run-form" },
      el("label", {}, el("span", {}, "Name"), name),
      el("label", {}, el("span", {}, "Text"), text),
      project ? el("label", { class: "cx-prompt-only" }, only, `Only in ${CM.plain(project).split(/[\\/]/).filter(Boolean).pop()}`) : null,
      el("p", { class: "cx-use-note" }, "{Words in braces} are places to fill in: Tab goes from one to the next."));
    const dialog = openModal({ title: prompt.id ? "Change this prompt" : "Save a prompt", body, actions: [
      el("button", { class: "btn", type: "button", onclick: () => dialog.close() }, "Cancel"),
      el("button", { class: "btn primary", type: "button", onclick: save }, "Save")] });
    name.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); save(); } });
  }

  async function openPrompts() {
    const list = el("div", { class: "cx-prompts" });
    const dialog = openModal({ title: "Your prompts", body: list, actions: [
      el("button", { class: "btn primary", type: "button", onclick: () => promptForm({}, draw) }, "New prompt")] });
    const remove = async (p) => {
      const res = await call("codoh_prompt_delete", p.id);
      if (!res || !res.ok) { toast((res && res.error) || "Couldn't delete it.", true); return; }
      C.prompts = res.prompts;
      draw();
      undoToast(`“${p.name}” is deleted.`, async () => { if (await undelete(res.undo)) { await myPrompts(); draw(); } });
    };
    function draw() {
      if (!list.isConnected) return;
      const all = C.prompts || [];
      const rows = all.map((p) => el("div", { class: "cx-prompt" },
        el("button", { class: "cx-prompt-use", type: "button", title: "Put it in the box", onclick: () => { dialog.close(); usePrompt(p); } },
          el("b", {}, p.name), el("small", {}, p.text.split("\n")[0]),
          p.project ? el("small", { class: "cx-prompt-where" }, `Only in ${CM.plain(p.project).split(/[\\/]/).filter(Boolean).pop()}`) : null),
        el("button", { class: "cx-icon-btn", type: "button", title: `Change ${p.name}`, "aria-label": `Change ${p.name}`, onclick: () => promptForm(p, draw) }, icon("pencil", "small")),
        el("button", { class: "cx-icon-btn", type: "button", title: `Delete ${p.name}`, "aria-label": `Delete ${p.name}`, onclick: () => remove(p) }, icon("trash", "small"))));
      const at = el("div");
      list.replaceChildren(at, ...(rows.length ? rows : [el("p", { class: "cx-use-note" }, "None yet. Save a text you use often here, or with the bookmark on one of your messages. Then type / in the box to use it.")]));
      Find.box("prompts", { label: "Search your prompts", rows: () => rows, place: (node) => at.replaceWith(node) });
    }
    draw();
    await myPrompts();
    draw();
  }

  /* "/" at the start of the box or of a line, up to the caret. */
  function slashToken(box) {
    const caret = box.selectionStart;
    const m = /(^|\n)\/([\p{L}\p{N}_:.-]*)$/u.exec(box.value.slice(0, caret));
    if (!m) return null;
    const after = /^[\p{L}\p{N}_:.-]*/u.exec(box.value.slice(caret))[0];
    return { start: m.index + m[1].length, end: caret + after.length, query: m[2].toLowerCase() };
  }

  function slashMatches(items, query) {
    if (!query) return items;
    const score = (c) => c.name.toLowerCase().startsWith(query) ? 0 : c.name.toLowerCase().includes(query) ? 1
      : query.length > 2 && (c.about || "").toLowerCase().includes(query) ? 2 : 3;
    return items.map((c) => [score(c), c]).filter(([s]) => s < 3).sort((a, b) => a[0] - b[0]).map(([, c]) => c);
  }

  /* True when the / menu is open (the @ list then stays shut). */
  function slashList(box) {
    const tok = slashToken(box);
    if (!tok) { if (C.slash) closeMentions(); return false; }
    const list = $("#cx-mentions");
    if (!list) return false;
    const data = agentCommands();
    if (!C.slash) myPrompts().then(() => { if (C.slash && $("#cx-input") === box) slashList(box); });
    const who = agentName(C.chat);
    const found = [
      ...slashMatches(promptsHere().map((p) => ({ name: p.name, about: p.text.split("\n")[0], prompt: p })), tok.query).map((c) => ({ ...c, group: "Yours" })),
      ...slashMatches(CODOH_COMMANDS, tok.query).map((c) => ({ ...c, codoh: true, group: "Codoh" })),
      ...slashMatches(data.items || [], tok.query).map((c) => ({ ...c, group: `${who} · ${c.group}` })),
    ];
    const same = C.slash && C.slash.tok.query === tok.query;
    C.mention = null;
    // the one whose whole name is typed, else the first
    const exact = Math.max(0, found.findIndex((c) => c.name.toLowerCase() === tok.query));
    C.slash = { found, at: same && C.slash.moved ? Math.min(C.slash.at, Math.max(0, found.length - 1)) : exact, moved: Boolean(same && C.slash.moved), tok, data, who };
    drawSlash(box);
    return true;
  }

  function drawSlash(box) {
    const list = $("#cx-mentions");
    const s = C.slash;
    if (!list || !s) return;
    list.hidden = false;
    const rows = [];
    let group = "";
    s.found.forEach((c, i) => {
      if (c.group !== group) { group = c.group; rows.push(el("div", { class: "cx-menu-title" }, group)); }
      rows.push(el("button", {
        class: `cx-mention cx-slash${i === s.at ? " on" : ""}`, type: "button", role: "option", "aria-selected": String(i === s.at),
        title: c.about || "", onmousedown: (e) => { e.preventDefault(); s.at = i; pickSlash(box); },
      }, el("b", {}, c.prompt ? c.name : `${c.insert && c.insert.startsWith("$") ? "$" : "/"}${c.name}`),
      c.hint ? el("span", { class: "cx-slash-hint" }, c.hint) : null,
      c.about ? el("small", { class: "cx-slash-about" }, c.about) : null));
    });
    const waiting = s.data.loading || (!s.data.known && !(s.data.items || []).length && C.cmds && C.cmds.asking);
    if (waiting) rows.push(el("div", { class: "cx-mention-empty" }, `Asking ${s.who} for its commands and skills…`));
    if (!s.found.length && !waiting) rows.push(el("div", { class: "cx-mention-empty" }, `No command matches “/${s.tok.query}”.`));
    list.replaceChildren(el("div", { class: "cx-mention-rows" }, ...rows));
    const on = list.querySelector(".cx-slash.on");
    if (on) on.scrollIntoView({ block: "nearest" });
    box.setAttribute("aria-expanded", "true");
  }

  function slashKey(e, box) {
    const s = C.slash;
    if (e.key === "Escape") { e.preventDefault(); closeMentions(); return true; }
    if (!s.found.length) return false;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      s.at = (s.at + (e.key === "ArrowDown" ? 1 : s.found.length - 1)) % s.found.length;
      s.moved = true;
      drawSlash(box);
      return true;
    }
    if ((e.key === "Enter" && !e.shiftKey && !e.isComposing) || e.key === "Tab") { e.preventDefault(); pickSlash(box); return true; }
    return false;
  }

  /* Codoh's command runs (what was typed after / goes); the agent's goes in the box as typed. */
  function pickSlash(box) {
    const s = C.slash;
    const c = s && s.found[s.at];
    if (!c) return;
    if (c.prompt) { putPrompt(box, c.prompt, s.tok.start, s.tok.end); return; }
    const before = box.value.slice(0, s.tok.start), after = box.value.slice(s.tok.end);
    closeMentions();
    if (c.codoh) {
      box.value = (before + after.replace(/^\s+/, "")).replace(/\n$/, "");
      box.setSelectionRange(before.length, before.length);
      typedChanged(box);
      box.dispatchEvent(new Event("input"));
      c.run();
      return;
    }
    const ins = c.insert || `/${c.name} `;
    box.value = before + ins + after.replace(/^\s+/, "");
    const caret = before.length + ins.length;
    box.focus();
    box.setSelectionRange(caret, caret);
    box.dispatchEvent(new Event("input"));
  }

  /* A message that is just a command: Codoh's runs here; one the agent doesn't have isn't sent
     (switching model can leave one behind). True when it was handled. */
  function slashTyped(raw) {
    const m = /^\/([\w:.-]+)(\s[\s\S]*)?$/.exec(raw);
    if (!m) return false;
    const name = m[1].toLowerCase();
    const own = CODOH_COMMANDS.find((c) => c.name === name);
    if (own && own.sendAsTyped) return false;  // /compact goes to the agent, with what to keep
    const arg = (m[2] || "").trim();
    if (own && (!arg || own.takeArg)) {
      const input = $("#cx-input");
      if (input) { input.value = ""; input.dispatchEvent(new Event("input")); }
      own.run(arg);
      return true;
    }
    const data = C.cmds && C.cmds.chatId === C.chatId ? C.cmds.data : null;
    if (own || !data || !data.known || data.loading) return false;
    if ((data.items || []).some((c) => (c.insert || "").trim() === `/${m[1]}`)) return false;
    toast(`${agentName(C.chat)} doesn't have /${m[1]}.`, true);
    return true;
  }

  /* ---------- Checkpoints: what a reply changed, and Edit from here (story 309) ---------- */

  const filesText = (n) => `${n} ${n === 1 ? "file" : "files"}`;

  async function replyChanges(item) {
    const folder = C.chat && C.chat.folder;
    const list = el("div", { class: "cx-hist-files" }, el("p", { class: "cx-use-note" }, "Looking…"));
    const slot = el("div", { class: "cx-reply-diff" });
    openModal({ title: item.title || (item.files ? `This reply changed ${filesText(item.files)}` : "Maybe changed by this reply"), body: el("div", { class: "cx-reply-view" }, list, slot), wide: true });
    const [r, whole] = await Promise.all([item.checkpoint, item.whole].map((ref) => ref && call("codoh_git", folder, "", "show", { ref })));
    if (!r || !r.ok) { list.replaceChildren(el("p", { class: "cx-use-note" }, (r && r.error) || "That checkpoint is gone.")); return; }
    const open = async (f, row) => {
      $$(".cx-reply-view .cx-scm-file").forEach((n) => n.classList.toggle("on", n === row));
      const [pair, d] = await Promise.all([pictureChange(f.path, { ref: f.ref }), call("codoh_git", folder, "", "commit_diff", { ref: f.ref, path: f.path })]);
      if (row.classList.contains("on")) slot.replaceChildren(...changeNodes(pair, (d && d.ok && d.text) || "", repoPath(f.path, r, "")));
    };
    const rowOf = (f) => {
      const row = el("div", { class: "cx-scm-file", role: "button", tabindex: "0", onclick: () => open(f, row) },
        el("span", { class: `cx-state ${f.state}` }, ({ changed: "M", added: "A", deleted: "D", renamed: "R" })[f.state] || "M"),
        el("span", { class: "cx-scm-name", title: f.path }, f.path.split("/").pop()),
        f.path.includes("/") ? el("small", { class: "cx-scm-dir" }, f.path.slice(0, f.path.lastIndexOf("/"))) : null,
        el("span", { class: "spacer" }), plusMinus(f.added, f.removed));
      return row;
    };
    // Changed meanwhile, but by whom isn't sure: another chat, you, or a command of this reply
    const maybe = new Set(item.unsure || []);
    const unsure = whole && whole.ok ? whole.files.filter((f) => maybe.has(f.path)) : [];
    list.replaceChildren(...(item.files ? r.files.map((f) => rowOf({ ...f, ref: item.checkpoint })) : []),
      ...(unsure.length ? [el("p", { class: "cx-use-note cx-reply-unsure" }, "Changed at the same time, but maybe by another chat or you:"),
        ...unsure.map((f) => rowOf({ ...f, ref: item.whole }))] : []));
    const first = list.querySelector(".cx-scm-file");
    if (first) first.click();
  }

  /* As T3 Code: the message goes back to the box, and the chat goes back to before it, with
     its files or without. Undo in the toast brings it all back. */
  const WHY = { later: "changed again since", shared: "another chat or you worked on it too", unsure: "not sure this chat changed it" };
  async function editFromHere(item) {
    if (C.running) { toast("Wait for the reply to end, or stop it first.", true); return; }
    const chatId = C.chatId;
    const peek = await call("codoh_rewind_preview", chatId, item.id);
    if (!peek || !peek.ok) { toast((peek && peek.error) || "Couldn't look at the files.", true); return; }
    const files = peek.files || [];
    const others = peek.others || [];
    const also = new Set();  // of those, the ones you tick
    const fill = (text, attachments) => {
      if (C.reply) C.reply.set(text, true);
      C.attachments = attachments;
      renderAttachments();
      updateSend();
    };
    const go = async (withFiles) => {
      dialog.close();
      cancelEdit();
      const had = [typedMessage(), C.attachments];
      const res = await call("codoh_rewind", chatId, item.id, withFiles, [...also]);
      if (!res || !res.ok) { toast((res && res.error) || "Couldn't go back.", true); return; }
      await openChat(chatId, { force: true });
      fill(res.text || "", res.attachments || []);  // its files too
      undoToast(withFiles && res.files.length ? `Back to before that message, with ${filesText(res.files.length)}.` : "Back to before that message.",
        async () => {
          const back = await call("codoh_rewind_undo", chatId, res.undo);
          if (!back || !back.ok) { toast((back && back.error) || "Couldn't undo it.", true); return; }
          await openChat(chatId, { force: true });
          fill(...had);  // what you were writing before
          toast("Undone.");
        });
    };
    const body = el("div", { class: "cx-rewind" },
      el("p", {}, "The chat goes back to before this message, which comes back to the box to change and send again. The messages after it leave the chat."),
      peek.can_files && files.length ? el("div", { class: "cx-rewind-files" },
        el("b", {}, `This chat changed ${filesText(files.length)} since then:`),
        el("ul", {}, ...files.slice(0, 12).map((p) => el("li", {}, el("code", {}, p))),
          files.length > 12 ? el("li", {}, `and ${files.length - 12} more`) : null)) : null,
      others.length ? el("div", { class: "cx-rewind-files", role: "group", "aria-label": "Not only this chat's" },
        el("b", {}, `${files.length ? "Not" : "Changed since, but not"} only by this chat. These stay as they are, unless you tick them:`),
        el("ul", { class: "cx-rewind-others" }, ...others.map(({ path, why }) => el("li", {}, el("label", {},
          el("input", { type: "checkbox", onchange: (e) => { if (e.target.checked) also.add(path); else also.delete(path); count(); } }),
          el("code", {}, path), el("span", { class: "cx-rewind-warn" }, WHY[why] || WHY.unsure)))))) : null,
      files.length || others.length ? el("p", { class: "cx-use-note" }, "What other chats or you changed stays as it is.") : null,
      !peek.can_files ? el("p", { class: "cx-use-note" }, "Only the conversation can go back here: Codoh keeps checkpoints in git projects.") : null);
    const keep = el("button", { class: "btn", type: "button", onclick: () => go(false) }, "Keep the files as they are");
    const take = peek.can_files && (files.length || others.length) ? el("button", { class: "btn primary", type: "button", onclick: () => go(true) }) : null;
    const count = () => {
      const n = files.length + also.size;
      take.disabled = !n;
      take.textContent = n ? `Take back ${filesText(n)} too` : "Take back files too";
    };
    if (take) count();
    const cancel = el("button", { class: "btn", type: "button", onclick: () => dialog.close() }, "Cancel");
    const dialog = openModal({ title: "Edit from here", body, actions: [cancel, el("span", { class: "spacer" }), keep, take].filter(Boolean) });
  }

  /* ---------- Skills (story 308) ---------- */

  const SKILL_SCOPES = { project: "This project", user: "Every project", other: "Elsewhere" };

  async function openSkills() {
    const chatId = C.chatId;
    const who = agentName(C.chat);
    const body = el("div", { class: "cx-skills" }, el("p", { class: "cx-use-note" }, "Looking…"));
    const dialog = openModal({ title: `Skills · ${who}`, body, wide: true });
    const draw = async () => {
      const data = await call("codoh_skills", chatId);
      if (!body.isConnected) return;
      if (!data || !data.ok) { body.replaceChildren(el("p", { class: "cx-use-note" }, (data && data.error) || "Couldn't look.")); return; }
      const files = data.files || [];
      const byName = new Map(files.map((f) => [f.name.toLowerCase(), f]));
      const cmds = (data.commands && data.commands.items) || [];
      const groups = new Map();
      for (const c of cmds) { if (!groups.has(c.group)) groups.set(c.group, []); groups.get(c.group).push(c); }
      const listed = new Set(cmds.map((c) => c.name.toLowerCase()));
      const waiting = files.filter((f) => !listed.has(f.name.toLowerCase()));
      const row = (name, about, file, prefix = "/") => el("div", { class: "cx-skill" },
        el("div", { class: "cx-skill-text" }, el("b", {}, `${prefix}${name}`), about ? el("small", {}, about) : null,
          file ? el("code", { title: file.path }, `${SKILL_SCOPES[file.scope] || ""} · ${file.path}`) : null),
        file ? el("button", { class: "btn small", type: "button", onclick: () => { dialog.close(); openFilePreview(file.path); } }, "Open") : null);
      const sections = [], part = (...nodes) => sections.push(el("div", { class: "cx-skill-group" }, ...nodes));
      if (waiting.length) {
        part(el("h3", {}, "Added, not loaded yet"), el("p", { class: "cx-use-note" }, `${who} picks these up when it starts afresh (Codoh does that between replies).`),
          ...waiting.map((f) => row(f.name, f.about, f, "")));
      }
      for (const [group, list] of groups) {
        part(el("h3", {}, group), ...list.map((c) => row(c.name, c.about, byName.get(c.name.toLowerCase()), (c.insert || "").startsWith("$") ? "$" : "/")));
      }
      if (!cmds.length && !waiting.length) {
        sections.push(el("p", { class: "cx-use-note" }, data.commands && data.commands.loading ? `Asking ${who}…` : `${who} hasn't listed any yet: it does once the chat has started.`));
      }
      const places = (data.places || []).map((p) => el("div", { class: "cx-skill-place" },
        el("span", {}, el("b", {}, SKILL_SCOPES[p.scope] || p.scope), el("code", {}, p.path)),
        p.exists ? el("button", { class: "btn small", type: "button", onclick: () => call("codoh_reveal", p.path) }, icon("folder", "small"), "Open the folder") : el("small", {}, "Not made yet")));
      const search = el("span", {});
      body.replaceChildren(addSkillForm(chatId, data, () => dialog.close()), search, ...sections,
        places.length ? el("h3", {}, "Where they live") : null, ...places,
        el("p", { class: "cx-use-note" }, "To remove one, delete its folder: Codoh never deletes skills."));
      Find.box("skills", { label: "Search skills", rows: () => [...body.querySelectorAll(".cx-skill")], groups: () => [...body.querySelectorAll(".cx-skill-group")], place: (node) => search.replaceWith(node) });
      if (data.commands && data.commands.loading) setTimeout(draw, 1500);
    };
    Find.clear("skills");
    draw();
  }

  function addSkillForm(chatId, data, done) {
    const name = el("input", { class: "cx-input-line", placeholder: "review-api", "aria-label": "The skill's name", spellcheck: "false", maxlength: "64" });
    const when = el("input", { class: "cx-input-line", placeholder: "Use when the user asks to review an API change", "aria-label": "When to use it" });
    const scope = el("select", { "aria-label": "For" }, ...(data.places || []).filter((p) => p.scope !== "other").map((p) => el("option", { value: p.scope }, SKILL_SCOPES[p.scope] || p.scope)));
    const add = el("button", { class: "btn primary small", type: "button", onclick: async () => {
      add.disabled = true;
      const res = await call("codoh_add_skill", chatId, name.value.trim(), when.value.trim(), scope.value);
      add.disabled = false;
      if (!res || !res.ok) { toast((res && res.error) || "Couldn't add it.", true); return; }
      toast(`Added ${name.value.trim()}: write its steps, then use it with /${name.value.trim()}`);
      done();
      openFilePreview(res.path);
    } }, icon("plus", "small"), "Add a skill");
    name.addEventListener("input", () => { name.value = name.value.toLowerCase().replace(/\s+/g, "-"); });
    return el("div", { class: "cx-skill-add" },
      el("h3", {}, "Add a skill"),
      el("div", { class: "cx-skill-add-row" }, name, when, scope, add),
      el("small", { class: "cx-use-note" }, "Codoh writes a SKILL.md to fill in: its steps, the commands to run, what to check."));
  }

  /* ---------- how full the context is (story 307) ---------- */

  const CTX_PARTS = ["#6366f1", "#0ea5e9", "#14b8a6", "#f59e0b", "#ec4899", "#8b5cf6", "#84cc16", "#ef4444"];
  const ctxLevel = (p) => p >= 90 ? "full" : p >= 70 ? "high" : "";
  const tok = (n) => n >= 1e6 ? `${(n / 1e6).toFixed(1).replace(/\.0$/, "")}M` : n >= 1000 ? `${Math.round(n / 1000)}k` : String(n || 0);

  function ringSvg(p) {
    const r = 7, c = 2 * Math.PI * r;
    return `<svg viewBox="0 0 18 18" aria-hidden="true"><circle cx="9" cy="9" r="${r}" class="cx-ctx-track"/>`
      + `<circle cx="9" cy="9" r="${r}" class="cx-ctx-fill" stroke-dasharray="${c.toFixed(2)}" stroke-dashoffset="${(c * (1 - Math.min(p, 100) / 100)).toFixed(2)}" transform="rotate(-90 9 9)"/></svg>`;
  }

  /* The ring in the box, the suggestion from 80%, and the panel when it's open. */
  function drawContext() {
    const ring = $("#cx-ctx");
    const ctx = C.context;
    if (ring) {
      ring.hidden = !ctx;
      if (ctx) {
        ring.className = `cx-ctx ${ctxLevel(ctx.percent)}`;  // (cx-over comes back with fitBar)
        ring.innerHTML = ringSvg(ctx.percent);
        ring.title = `Context: ${tok(ctx.used)} of ${tok(ctx.size)} tokens (${ctx.percent}%)`;
        ring.setAttribute("aria-label", ring.title);
      }
      fitBar();
    }
    const hint = $("#cx-ctx-hint");
    if (hint) {
      C.ctxDismissed = C.ctxDismissed || new Set();
      if (ctx && ctx.percent < 80) C.ctxDismissed.delete(C.chatId);
      const show = Boolean(ctx && ctx.percent >= 80 && !C.ctxDismissed.has(C.chatId) && !/compact/i.test(C.status || ""));
      hint.hidden = !show;
      if (show) {
        hint.replaceChildren(icon("gauge", "small"), el("span", { class: "cx-ctx-hint-text" }, `The context is ${ctx.percent}% full. Compact it?`),
          el("button", { class: "btn small", type: "button", onclick: () => compactNow() }, "Compact"),
          el("button", { class: "cx-icon-btn", type: "button", title: "Not now", "aria-label": "Not now", onclick: () => { C.ctxDismissed.add(C.chatId); drawContext(); } }, icon("x", "small")));
      }
    }
    if (C.ctxPanel && C.ctxPanel.panel.isConnected) C.ctxPanel.draw();
  }

  /* /compact: the agent sums up the chat; while it works it waits in the queue like a message. */
  function compactNow(keep = "") {
    closeMenu();
    send(`/compact${keep ? ` ${keep}` : ""}`, C.running ? "after" : "");
  }

  async function openContext(anchor) {
    const where = sideOf(anchor);
    const panel = el("div", { class: "cx-menu cx-ctx-panel", role: "dialog", "aria-label": "Context" });
    closeMenu();
    const draw = () => {
      const ctx = C.context;
      const who = agentName(C.chat);
      if (!ctx) {
        steadyDraw(panel, anchor, where, [el("div", { class: "cx-menu-title" }, "Context"),
          el("p", { class: "cx-use-note" }, `${who} says how full it is after its first reply.`)]);
        return;
      }
      const used = (ctx.parts || []).filter((p) => p.kind === "used");
      const shown = used.length ? used : [{ name: "Used", tokens: ctx.used, kind: "used" }];
      const buffer = (ctx.parts || []).filter((p) => p.kind === "buffer");
      const share = (n) => `${Math.max(0, (n * 100) / ctx.size).toFixed(2)}%`;
      const bar = el("div", { class: "cx-ctx-bar" },
        ...shown.map((p, i) => el("span", { style: `width:${share(p.tokens)};background:${CTX_PARTS[i % CTX_PARTS.length]}`, title: `${p.name}: ${tok(p.tokens)}` })),
        ...buffer.map((p) => el("span", { class: "buffer", style: `width:${share(p.tokens)}`, title: `${p.name}: ${tok(p.tokens)}` })));
      const free = Math.max(0, ctx.size - ctx.used - buffer.reduce((n, p) => n + p.tokens, 0));
      const rows = [...shown.map((p, i) => [p.name, p.tokens, CTX_PARTS[i % CTX_PARTS.length]]),
        ...buffer.map((p) => [p.name, p.tokens, "buffer"]), ["Free", free, "free"]];
      steadyDraw(panel, anchor, where, [
        el("div", { class: "cx-menu-title" }, "Context"),
        el("div", { class: `cx-ctx-total ${ctxLevel(ctx.percent)}` }, el("b", {}, `${ctx.percent}%`), el("span", {}, `${tok(ctx.used)} of ${tok(ctx.size)} tokens`)),
        bar,
        el("div", { class: "cx-ctx-rows" }, ...rows.map(([name, n, colour]) => el("div", { class: "cx-ctx-row" },
          el("i", { class: `cx-ctx-dot ${colour === "buffer" || colour === "free" ? colour : ""}`, style: colour.startsWith("#") ? `background:${colour}` : "" }),
          el("span", {}, name), el("small", {}, tok(n))))),
        ctx.auto_at ? el("p", { class: "cx-use-note" }, `${who} compacts it by itself at ${ctx.auto_at}%.`) : null,
        el("div", { class: "cx-use-foot" }, el("small", {}, C.running ? "Compacts when this reply ends" : ""),
          el("button", { class: "btn small", type: "button", onclick: () => compactNow() }, icon("gauge", "small"), "Compact now"))]);
    };
    C.ctxPanel = { panel, draw };
    draw();
    const res = await call("codoh_context", C.chatId);
    if (res && res.ok && res.context && panel.isConnected) { C.context = res.context; drawContext(); }
  }

  /* ---------- the Agent map: the subagents the chat's agent called ---------- */

  /* Its Task (Agent) cards, oldest first: one per subagent. */
  function subagents() {
    return [...C.items.values()].filter((i) => i.kind === "tool" && i.kind_of === "task")
      .sort((a, b) => (a.at || 0) - (b.at || 0));
  }

  const busyAgent = (a) => a.status === "running" || a.status === "waiting";
  const AGENT_STATE = { done: "Finished", failed: "Failed", stopped: "Stopped", waiting: "Waiting for you" };

  /* How long a subagent took (or has been at it): "1m 21s"; "" when not known (an old card). */
  function lasted(a) {
    const end = a.ended || (busyAgent(a) ? Date.now() / 1000 : 0);
    if (!end || !a.at) return "";
    return elapsed(end - a.at);
  }

  /* The box's Agents button: there only once the agent has called a subagent. */
  function drawAgents() {
    const btn = $("#cx-agents");
    if (!btn) return;
    const all = subagents();
    const working = all.filter(busyAgent).length;
    const sig = `${all.length}:${working}:${CL.active()}`;
    if (btn.dataset.sig !== sig) {  // drawn again only when it changed
      btn.dataset.sig = sig;
      btn.hidden = !all.length && !CL.active();  // there to be moved while you customize
      btn.classList.toggle("working", working > 0);
      btn.title = working ? `Agent map: ${working} of ${all.length} working` : `Agent map: ${all.length} agent${all.length === 1 ? "" : "s"}`;
      btn.setAttribute("aria-label", btn.title);
      btn.replaceChildren(icon("agents", "small"), el("span", { class: "cx-agents-text" }, "Agents"),
        el("span", { class: "cx-agents-count" }, String(all.length)));
      fitBar();
    }
    if (C.agentsPanel && C.agentsPanel.panel.isConnected) C.agentsPanel.draw();
  }

  /* The map: the chat's own agent, and under it each subagent with what it does or how it
     ended and how long it took. A click goes to its card in the chat. */
  function openAgents(anchor) {
    const where = sideOf(anchor);
    const panel = el("div", { class: "cx-menu cx-agent-map", role: "dialog", "aria-label": "Agent map" });
    closeMenu();
    let timer = 0;
    const draw = () => {
      const chat = C.chat || {};
      const all = subagents();
      const working = all.filter(busyAgent).length;
      const ctx = C.context;
      const row = (a) => {
        const steps = a.steps ? `${a.steps} step${a.steps === 1 ? "" : "s"}` : "";
        const line = busyAgent(a) && a.status === "running" ? a.doing || "Working" : AGENT_STATE[a.status] || "Finished";
        return el("button", { class: `cx-am-row ${a.status || "done"}`, type: "button", onclick: () => { closeMenu(); showItem(a.id); } },
          el("span", { class: "cx-am-dot" }),
          el("span", { class: "cx-am-text" }, el("b", {}, a.title || "A subagent"), el("small", {}, [line, steps].filter(Boolean).join(" · "))),
          el("small", { class: "cx-am-time" }, lasted(a)), icon("chev", "small"));
      };
      steadyDraw(panel, anchor, where, [
        el("div", { class: "cx-am-head" }, el("b", {}, "Agent map"),
          el("button", { class: "cx-icon-btn", type: "button", title: "Close", "aria-label": "Close", onclick: () => closeMenu() }, icon("x", "small"))),
        el("small", { class: "cx-am-count" }, `${all.length} agent${all.length === 1 ? "" : "s"}${working ? ` · ${working} working` : ""}`),
        el("button", { class: `cx-am-row main${C.running ? " running" : ""}`, type: "button", onclick: () => { closeMenu(); jumpToLatest(); } },
          chatLogo(chat, C.running),
          el("span", { class: "cx-am-text" }, el("b", {}, chat.title || "This chat"),
            el("small", {}, ["Main agent", modelName(chat), ctx ? `${tok(ctx.used)} tokens in context` : ""].filter(Boolean).join(" · "))),
          icon("chev", "small")),
        el("div", { class: "cx-am-tree" }, ...all.map(row))]);
      clearTimeout(timer);
      if (working) timer = setTimeout(() => { if (panel.isConnected) draw(); }, 1000);  // the time goes on
    };
    C.agentsPanel = { panel, draw };
    draw();
  }

  /* An item's card in the chat: its folded steps opened, the card opened, scrolled to, flashed. */
  function showItem(id) {
    const box = C.items.get(id) || {}, inBox = box.kind === "thread";
    drawUntil(inBox ? box.parent : id);
    const node = (inBox && boxesReady && ChatBoxes.open(id)) || C.nodes.get(inBox ? box.parent : id);
    if (!node || !node.isConnected) return;
    const group = node.closest(".cx-steps");
    const body = group && group.querySelector(":scope > .cx-steps-body");
    if (body && body.hidden) group.querySelector(":scope > .cx-steps-head").click();
    const head = node.querySelector(".cx-tool-head");
    if (head && !node.classList.contains("open")) head.click();
    window.CodohFold.reveal(node);
    node.scrollIntoView({ block: "center", behavior: "smooth" });
    node.classList.remove("cx-flash");
    void node.offsetWidth;  // the flash runs again
    node.classList.add("cx-flash");
  }

  /* ---------- menus ---------- */

  /* `where`: "up", "down" (moved up when there's no room), or "list": a box's own list, always
     under it, as wide as it, and only as high as there's room. */
  function popover(anchor, sections, where = "up", name = "") {
    closeMenu();
    // its name, for mods: given, or set by the function that opens it, a moment ago
    const named = name || (C.nextMenu && Date.now() - C.nextMenuAt < 4000 ? C.nextMenu : "");
    const menu = el("div", { class: "cx-menu", role: "menu", "data-menu": named || null });
    C.nextMenu = "";
    const item = (o) => el("button", {
      class: `cx-menu-item${o.selected ? " on" : ""}${o.danger ? " danger" : ""}`, type: "button", role: "menuitem", disabled: o.disabled, "data-item": o.item || null, "data-away": Boolean(o.away),
      "data-feature": `item.${String(o.label || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "")}`,
      onclick: () => { closeMenu(); o.run(); },
    }, o.dot ? el("span", { class: `cx-dot ${o.dot}` }) : o.icon ? icon(o.icon) : el("span", { class: "cx-ico" }),
    el("span", { class: "cx-menu-text" }, el("b", {}, o.label), o.line ? el("small", { "data-says": o.says || null }, o.line) : null),
    o.selected ? icon("check", "good") : null);
    const section = (s) => {
      const options = (s.options || []).filter(Boolean);
      return [s.title ? el("div", { class: "cx-menu-title" }, s.title) : null, s.empty ? el("div", { class: "cx-menu-empty" }, s.empty) : null, ...options.map(item)];
    };
    const plans = sections.filter((s) => s.fold);
    let drawn = false;
    if (!plans.length) for (const s of sections) menu.append(...section(s).filter(Boolean));
    else {
      const body = el("div", {});
      const again = () => { body.replaceChildren(...(box.value.trim() ? found() : sections.flatMap((s) => (s.fold ? foldRows(s) : section(s)))).filter(Boolean)); if (drawn) place(menu, anchor, where); };
      const box = el("input", { class: "cx-menu-search", type: "search", placeholder: "Search every model", "aria-label": "Search every model", oninput: () => again() });
      box.addEventListener("keydown", (e) => { if (e.key === "Enter" && box.value.trim()) { const first = body.querySelector(".cx-menu-item"); if (first) first.click(); } });
      /* Every plan's matches, open or not, under the plan's name. */
      const found = () => {
        const words = box.value.toLowerCase().split(/\s+/).filter(Boolean);
        const rows = plans.flatMap((s) => {
          const hits = (s.options || []).filter((o) => words.every((w) => `${s.name} ${o.label} ${o.id || ""}`.toLowerCase().includes(w)));
          return hits.length ? [el("div", { class: "cx-menu-title" }, s.name), ...some(hits)] : [];
        });
        return rows.length ? rows : [el("div", { class: "cx-menu-empty" }, "No model is called that.")];
      };
      const some = (options) => [...options.slice(0, 40).map(item),
        options.length > 40 ? el("div", { class: "cx-menu-empty" }, `${options.length - 40} more: search to find them.`) : null];
      const foldRows = (s) => {
        const open = plansOpen().includes(s.fold);
        const now = (s.options || []).find((o) => o.selected);
        const head = el("button", { class: `cx-menu-fold${open ? " open" : ""}`, type: "button", "aria-expanded": String(open), "data-plan": s.fold,
          onclick: () => {
            keepPlanOpen(s.fold, !open);
            again();
            const same = body.querySelector(`[data-plan="${s.fold}"]`);
            same.focus();
            if (!open) for (let n = same.nextElementSibling, i = 0; n && i < 4 && !n.matches(".cx-menu-fold"); n = n.nextElementSibling, i += 1) n.scrollIntoView({ block: "nearest" });
            same.scrollIntoView({ block: "nearest" });
          } },
        icon("chev", "small"), el("span", { class: "cx-fold-logo", "aria-hidden": "true", html: window.Logos.svg(window.Logos.of({ account: s.fold })) }),
        el("span", { class: "cx-menu-text" }, el("b", {}, s.name), el("small", {}, s.empty && !open ? s.empty : s.plan)),
        now && !open ? el("span", { class: "cx-fold-now", title: now.label }, now.label) : null);
        if (!open) return [head];
        const shown = now ? [now, ...s.options.filter((o) => o !== now)] : s.options || [];  // hundreds (OpenRouter): yours first
        return [head, el("div", { class: "cx-fold-body", role: "group", "aria-label": s.name },
          s.empty ? el("div", { class: "cx-menu-empty" }, s.empty) : null, ...some((s.options || []).length > 40 ? shown : s.options || []))];
      };
      menu.classList.add("cx-models-menu");
      menu.append(box, body);
      again();
      drawn = true;
    }
    place(menu, anchor, where);
    const first = menu.querySelector(".cx-menu-item.on") || menu.querySelector(".cx-menu-search") || menu.querySelector(".cx-menu-item");
    if (first) first.focus();
  }

  /* Which plans are open in the model menus: closed at first, then as you left them. */
  const PLANS_OPEN = "abdoh.codoh.plansOpen";
  function plansOpen() {
    try { const kept = JSON.parse(localStorage.getItem(PLANS_OPEN) || "[]"); return Array.isArray(kept) ? kept : []; } catch (e) { return []; }
  }
  function keepPlanOpen(plan, open) {
    const kept = plansOpen().filter((p) => p !== plan);
    try { localStorage.setItem(PLANS_OPEN, JSON.stringify(open ? [...kept, plan] : kept)); } catch (e) { /* no storage */ }
  }

  /* A menu or panel on the page, next to `anchor`: it closes on a click elsewhere or Escape. */
  function place(menu, anchor, where = "up") {
    if (C.menu && C.menu.menu === menu) {  // placed again (its size changed)
      document.removeEventListener("mousedown", C.menu.away);
      document.removeEventListener("keydown", C.menu.key, true);
    }
    if (!menu.isConnected) document.body.append(menu);
    if (where === "list") {
      const room = () => window.innerHeight - anchor.getBoundingClientRect().bottom - 14;
      if (room() < 300) anchor.scrollIntoView({ block: "start" });
      menu.style.width = menu.style.maxWidth = `${anchor.offsetWidth}px`;
      menu.style.maxHeight = `${Math.max(120, Math.min(420, room()))}px`;
    }
    const r = anchor.getBoundingClientRect();
    const m = menu.getBoundingClientRect();
    const left = Math.min(Math.max(8, r.left), window.innerWidth - m.width - 8);
    const top = where === "list" ? r.bottom + 6 : where === "up" ? Math.max(8, r.top - m.height - 8) : Math.min(r.bottom + 6, window.innerHeight - m.height - 8);
    menu.style.left = `${left}px`;
    menu.style.top = `${top}px`;
    const away = (e) => { if (!menu.contains(e.target) && !(anchor.contains && anchor.contains(e.target))) closeMenu(); };
    // first: Escape closes the menu only, not the window it's in
    const key = (e) => { if (e.key === "Escape") { e.stopPropagation(); closeMenu(); } };
    // (only while this placing is the menu's latest: one placed again at once mustn't leave
    // its first listener behind, closing the next menu)
    setTimeout(() => { if (!menu.isConnected || !C.menu || C.menu.away !== away) return; document.addEventListener("mousedown", away); document.addEventListener("keydown", key, true); }, 0);
    C.menu = { menu, anchor, away, key };
  }

  function closeMenu() {
    if (!C.menu) return;
    C.menu.menu.remove();
    document.removeEventListener("mousedown", C.menu.away);
    document.removeEventListener("keydown", C.menu.key, true);
    C.menu = null;
  }

  const planWords = (g) => (g.account === "openrouter" ? "Your key, paid from your credit" : g.account === "custom" ? "Each with its own sign-in" : g.plan || "Your plan");

  /* Every account's models, each account a section that opens, in the user's AI order. */
  async function modelMenu(e) {
    C.nextMenu = "model"; C.nextMenuAt = Date.now();  // its name, for mods (story 325)
    const anchor = e.currentTarget;
    const chat = C.chat;
    const fresh = await askModels();  // each time: a new model is in it at once
    if (fresh) C.models = fresh;
    if (C.chat !== chat || !anchor.isConnected) return;
    const pick = (account, id, name, agent) => {
      const modelId = id === "default" && account === "claude" ? "" : id;
      if (C.running) {
        C.queueTarget = { account, model: modelId, name: name || id, agent: agent || account };
        fillPills();
        updateSend();
        return;
      }
      C.queueTarget = null;
      configure({ model: `${account}:${modelId}` }).then(() => keepEffort(name || id));
    };
    const sections = groups().map((g) => {
      const list = g.models || [];
      const activeAccount = C.running && C.queueTarget ? C.queueTarget.account : chat.account;
      const activeModel = C.running && C.queueTarget ? C.queueTarget.model : chat.model;
      const current = activeAccount === g.account ? (activeModel || (g.account === "claude" ? "default" : (list[0] || {}).id)) : null;
      const options = g.ready ? list.map((m, i) => ({
        label: m.name, id: m.id, dot: m.agent || g.agent, selected: current === m.id || (m.ids || []).includes(current),
        run: () => pick(g.account, m.id, m.name, m.agent || g.agent),
        line: g.account === "openrouter" ? [m.line, `in ${AGENT[m.agent] || m.agent}`].filter(Boolean).join(" · ")
          : m.variants ? [`Efforts: ${m.efforts.map((e) => EFFORT_LABEL[e] || e).join(", ")}`, m.line].filter(Boolean).join(" · ")
          : m.line || (g.account === "chatgpt" && i === 0 ? "Your plan's first model" : ""),
      })) : [];
      const empty = !g.ready ? (g.why || "Not connected.") : g.error || (options.length ? null : "Loading…");
      return { fold: g.account, name: g.name, plan: planWords(g), options, empty };
    });
    if (C.running && C.queueTarget) {
      sections.unshift({
        title: "Queued message target",
        options: [{ label: `Use current chat model (${modelName(chat)})`, dot: chat.agent, run: () => { C.queueTarget = null; configured(); } }],
      });
    }
    if (chat.account === "openrouter") {  // "run Qwen in Codex"
      const runners = [["opencode", "OpenCode"], ["codex", "Codex"], ...(String(chat.model).startsWith("anthropic/") ? [["claude", "Claude Code"]] : [])];
      sections.push({ title: "Runs in", options: runners.map(([agent, name]) => ({
        label: name, dot: agent, selected: chat.agent === agent, run: () => configure({ agent }),
        line: agent === "opencode" ? "Any model on OpenRouter" : "",
      })) });
    }
    if (!sections.length) sections.push({ empty: "Loading the models…" });
    popover(anchor, sections);
  }

  function modeSection() {
    return { title: "How Codoh may act", options: modes().map(([value, name, line, ic]) => ({
      label: name, line, icon: ic, selected: C.chat.mode === value, danger: value === "full", run: () => configure({ mode: value }),
    })) };
  }

  function modeMenu(e) {
    C.nextMenu = "mode"; C.nextMenuAt = Date.now();  // its name, for mods (story 325)
    popover(e.currentTarget, [modeSection()]);
  }

  /* The box is narrow: mode, where it runs and effort in one menu. */
  async function tuneMenu(e) {
    C.nextMenu = "tune"; C.nextMenuAt = Date.now();  // its name, for mods (story 325)
    const pill = e.currentTarget, id = C.chatId;
    const shown = tunedShown();
    const where = shown.includes("where") ? await whereSection() : [];
    if (C.chatId !== id || !pill.isConnected) return;
    const sections = { access: [modeSection()], where, effort: [effortSection()] };
    popover(pill, shown.flatMap((n) => sections[n]));
  }

  const WHERE = [
    ["local", "On this computer", "Runs here, in your folder", "monitor"],
    ["cloud", "In the cloud", "Goes on while your computer is off, on a copy of your work in a temporary GitHub branch", "cloud"],
    ["auto", "Let Codoh choose", "Long jobs go to the cloud like that, quick ones stay here", "sparkle"],
  ];
  const ANY_PLACE = "Here, in the cloud or on another of your computers, as it fits";
  const IN_COPY = ["copy", "In its own copy", "Its changes come into your project when you say so", "copy"];
  const whereOf = (chat) => (C.copy && C.chat === chat ? IN_COPY : null) || WHERE.find((w) => w[0] === (chat.where || "local")) || WHERE[0];

  async function cloudSetup(agent) {
    const r = await call("codoh_cloud_setup", agent, C.chatId);
    if (r && !r.ok) toast(r.error, true);
  }

  async function whereMenu(e) {
    C.nextMenu = "where"; C.nextMenuAt = Date.now();  // its name, for mods (story 325)
    const pill = e.currentTarget, id = C.chatId;
    const sections = await whereSection();
    if (C.chatId !== id || !pill.isConnected) return;
    popover(pill, sections, sideOf(pill));
  }

  /* The sections of "Where it runs": this chat's place, and your computers. */
  async function whereSection() {
    const info = (await call("codoh_where", C.chatId)) || {};
    const on = away() ? CM.nameOf(away()) : "";
    const mine = Boolean(C.copy), id = C.chatId;
    const spread = !on && !C.items.size && CM.any() && (C.state || {}).auto_computers;
    const options = WHERE.map(([value, label, usual, ic]) => [value, label, spread && value === "auto" ? ANY_PLACE : usual, ic]).map(([value, label, line, ic]) => ({
      label: on && value === "local" ? `On ${on}` : label, icon: ic, selected: !mine && (C.chat.where || "local") === value,
      line: mine && value === "local" ? "Throws the copy away; the chat goes on in your project"
        : value !== "local" && info.why_not && (value === "cloud" || mine) ? info.why_not : on ? line.replace("Runs here, in your folder", "Runs there, in the folder there").replace("your computer is", `${on} is`).replace("stay here", `stay on ${on}`) : line,
      disabled: (value === "cloud" && !!info.why_not) || (value === "auto" && mine),
      run: () => (mine ? withCopies(() => OwnCopy.act(id, C.copy.state === "failed" ? "here" : "throw")) : configure({ where: value })),
    }));
    if (!isThemeChat(C.chat)) options.splice(1, 0, copyOption(info, id));
    if (info.setup) options.push({ label: "Set up the cloud", icon: "external", line: info.setup, run: () => cloudSetup(info.agent) });
    const sections = [{ title: "Where it runs", options }];
    if (mine && C.copy.state === "ready") {
      const act = (action) => () => withCopies(() => OwnCopy.act(id, action));
      sections.push({ title: "Its copy", options: [
        { label: "Bring into my project", icon: "check", line: "What's new in it, not committed. You can undo it.", disabled: C.running, run: act("bring") },
        { label: "Look at the changes", icon: "diff", run: act("look") },
      ] });
    }
    if (!isThemeChat(C.chat)) sections.push(CM.places(C.chat, (C.state || {}).folders || [], !C.items.size, startThere));
    return sections;
  }

  /* "Here, in its own copy": for a chat that has begun it's a fork, since an agent's session belongs
     to its folder. */
  function copyOption(info, id) {
    const old = away() && !knows(id, "copy") ? `Update Codoh on ${CM.nameOf(away())} for this.` : "";
    const cant = C.copy ? "" : old || info.copy_why_not || "";
    if (C.copy || !C.items.size) {
      return { label: "Here, in its own copy", icon: "copy", selected: Boolean(C.copy), disabled: Boolean(cant),
        line: cant || "Other chats won't notice. Its changes come into your project when you say so.",
        run: () => { if (!C.copy) withCopies(() => OwnCopy.start(id)); } };
    }
    return { label: "Go on in its own copy", icon: "copy", disabled: Boolean(cant), line: cant || "A fork of this chat works there; this one stays as it is.", run: forkToCopy };
  }

  /* What you typed goes along. */
  async function forkToCopy() {
    cancelEdit();  // a queued message being edited isn't what you typed
    const typed = typedMessage(), files = [...C.attachments];
    const res = await call("codoh_copy_fork", C.chatId, "");
    if (!res || !res.ok) { toast((res && res.error) || "Couldn't fork the chat.", true); return; }
    if (typed && !files.length && C.reply) { C.reply.clear(); keepDraft(); }
    await refreshState();
    await openChat(res.chat.id);
    if (typed && !files.length && C.reply) C.reply.set(typed);
  }

  /* Another chat works in this project just now: this one could have its own copy. Offered once. */
  const OFFERED = "abdoh.codoh.copyOffered";
  const offered = () => { try { return JSON.parse(store(OFFERED) || "[]"); } catch (e) { return []; } };
  function neighbour() {
    const chat = C.chat;
    if (!chat || C.copy || C.running || chat.where === "cloud" || isThemeChat(chat) || (away() && !knows(chat.id, "copy"))) return null;
    const other = ((C.state || {}).chats || []).find((c) => c.running && c.id !== chat.id && c.folder === chat.folder && !(c.cloud_running));
    return other && !offered().includes(chat.id) ? other : null;
  }

  async function copyHint(bar, other, still) {
    const id = C.chatId, info = await call("codoh_where", id);
    if (!still() || !info || info.copy_why_not || !bar.isConnected) return false;
    store(OFFERED, JSON.stringify([...offered(), id].slice(-200)));
    bar.replaceChildren(icon("copy"), el("span", {}, `“${other.title}” is working in this project too. Give this chat its own copy?`),
      el("button", { class: "btn small", type: "button", onclick: () => { bar.hidden = true; if (C.items.size) forkToCopy(); else withCopies(() => OwnCopy.start(id)); } }, "Its own copy"),
      el("button", { class: "cx-icon-btn", type: "button", title: "Not now", "aria-label": "Not now", onclick: () => { bar.hidden = true; } }, icon("x", "small")));
    bar.hidden = false;
    return true;
  }

  /* A chat with nothing in it yet: another one, in a project that's on the other computer already. */
  async function startThere(folder) {
    cancelEdit();
    const empty = C.items.size ? "" : C.chatId, typed = typedMessage();
    await newChat(folder);
    if (!empty || C.chatId === empty) return;
    if (typed && C.reply) C.reply.set(typed);
    await call("codoh_delete", empty);
    drafts.keep(empty);
    refreshState();
  }

  /* Over the message box: the chat is moving, moved, or on a computer that can't be reached. */
  function drawPlace() {
    const bar = $("#cx-place");
    if (!bar || !C.chat) return;
    const chat = C.chat, job = CM.jobOf(chat.id), moved = !job && chat.moved;
    const off = !job && !moved && away() && (C.lost || CM.offline(away()));
    const box = $(".cx-composer");
    if (box) box.hidden = Boolean(moved);
    const button = (label, run, cls = "") => el("button", { class: `btn small ${cls}`, type: "button", onclick: run }, label);
    const kept = !job && !moved && !off && Boolean(chat.archived);
    const key = JSON.stringify([job && [job.id, job.state], moved, off && CM.nameOf(away()), kept]);
    if (bar.dataset.key === key) {  // only how far it is changed
      if (job) { bar.querySelector(".cx-place-text").textContent = CM.words(job); paintMove(bar, job); }
      return;
    }
    bar.dataset.key = key;
    bar.hidden = !(job || moved || off || kept);
    if (job) {
      bar.replaceChildren(icon("monitor"), el("span", { class: "cx-place-text", role: "status" }, CM.words(job)),
        job.state === "waiting" ? button("Don't move", () => { call("codoh_move_cancel", job.id); }) : null, el("i", { class: "cx-place-bar" }));
      paintMove(bar, job);
    } else if (moved) {
      const id = moved.to && `~${moved.to}~${moved.chat}`;
      const there = ((C.state || {}).chats || []).some((c) => c.id === id && !c.offline);
      bar.replaceChildren(icon("monitor"), el("span", { class: "cx-place-text" }, `This chat is on ${moved.name || "your other computer"} now.`),
        button("Use it here again", async () => {
          const r = await call("codoh_move_stay", chat.id);
          if (r && !r.ok) { toast(r.error, true); return; }
          toast("It goes on here, from where it was when it left.");
          if (C.chatId === chat.id) { C.chat = { ...C.chat, moved: null }; drawPlace(); }
          poll(true); refreshState();
        }), there ? button("Open it", () => openChat(id), "primary") : null);
    } else if (off) {
      bar.replaceChildren(icon("monitor"), el("span", { class: "cx-place-text", role: "status" }, `${CM.nameOf(away())} can't be reached. Is it on, with Codoh open? Codoh keeps trying.`));
    } else if (kept) {
      bar.replaceChildren(icon("box"), el("span", { class: "cx-place-text" }, "This chat is archived. A new message brings it back into the list."), button("Bring it back", () => archiveChat(chat, false)));
    } else bar.replaceChildren();
  }

  function paintMove(bar, job) {
    const line = bar.querySelector(".cx-place-bar");
    line.classList.toggle("busy", job.state === "packing" || job.state === "unpacking");
    line.style.width = job.state === "sending" && job.size ? `${Math.round((job.sent / job.size) * 100)}%` : "";
  }

  /* A move ended: the chat opens where it is now, unless you're in another one by then. */
  async function chatMoved(job) {
    if (job.state === "failed") {
      if (job.error) toast(`It didn't move: ${job.error}`, true);
      if (C.chatId === job.chat) poll(true);
      return;
    }
    const to = job.to ? job.to_name : "this computer", was = C.chatId === job.chat;
    await refreshState();
    if (was) { await openChat(job.new, { force: true }); toast(`It's on ${to} now.`); }
    else if (!UP && !(window.CodohBeside && window.CodohBeside.has(job.chat))) actionToast(`A chat moved to ${to}.`, "Open", () => openChat(job.new));
  }
  CM.on(chatMoved, () => drawPlace());

  /* A long job typed for a chat that runs here: one tap sends it to the cloud instead. */
  let hintTimer = 0, hintFor = "";
  function cloudHint(text) {
    const bar = $("#cx-cloud-hint");
    if (!bar) return;
    const asked = `${C.chatId}|${text.trim()}`;
    if (asked === hintFor) return;
    hintFor = asked;
    clearTimeout(hintTimer);
    bar.hidden = true;
    const other = text.trim().length > 2 && neighbour(), cloudy = !(text.trim().length < 12 || C.running || C.copy || (C.chat && (C.chat.where || "local") !== "local"));
    if (!other && !cloudy) return;
    hintTimer = setTimeout(async () => {
      if (other && await copyHint(bar, other, () => asked === hintFor)) return;
      if (!cloudy || asked !== hintFor) return;
      const hint = await call("codoh_where_hint", C.chatId, text);
      if (asked !== hintFor || !hint || !hint.reason || !bar.isConnected) return;
      bar.replaceChildren(icon("cloud"), el("span", {}, hint.reason),
        el("button", { class: "btn small", type: "button", onclick: () => { bar.hidden = true; configure({ where: "cloud" }); } }, "Run it in the cloud"),
        el("button", { class: "cx-icon-btn", type: "button", title: "Not now", onclick: () => { bar.hidden = true; } }, icon("x", "small")));
      bar.hidden = false;
    }, 900);
  }

  function effortMenu(e) {
    C.nextMenu = "effort"; C.nextMenuAt = Date.now();  // its name, for mods (story 325)
    popover(e.currentTarget, [effortSection()]);
  }

  /* `effort`, or the nearest one the model has ("": it has none). */
  function nearestEffort(by, effort) {
    const efforts = effortsOf(by);
    if (!effort || !efforts || efforts.includes(effort)) return effort;
    const order = ["minimal", "low", "medium", "high", "xhigh", "max"];
    const at = order.indexOf(effort);
    return efforts.filter((e) => order.includes(e))
      .sort((a, b) => Math.abs(order.indexOf(a) - at) - Math.abs(order.indexOf(b) - at) || order.indexOf(b) - order.indexOf(a))[0] || "";
  }

  /* Another model: the effort it doesn't have becomes the nearest one it has (story 292). */
  function keepEffort(name) {
    const chat = C.chat;
    const effort = chat && chat.effort;
    if (!effort) return;
    const efforts = effortsOf(chat);
    if (!efforts) return;
    if (!efforts.length) { configure({ effort: "" }); return; }
    const near = nearestEffort(chat, effort);
    if (!near || near === effort) return;
    configure({ effort: near });
    toast(`${name} has ${efforts.map((e) => EFFORT_LABEL[e] || e).join(" and ")}: using ${EFFORT_LABEL[near] || near}.`);
  }

  async function configure(changes) {
    const result = await call("codoh_configure", C.chatId, changes);
    if (!result) return;
    if (!result.ok) { toast(result.error, true); return; }
    C.chat = result.chat;
    if (changes && (changes.section || changes.agent_name)) {
      poll(true);
      return;
    }
    configured();
  }

  /* The chat's model, mode or effort changed: the box and the start show it. */
  function configured() {
    refreshComposer();
    updateSend();
    const start = $("#cx-start");
    if (start) start.replaceWith(emptyThread());
    poll(true);
    refreshState();
  }

  /* ---------- the right inspector panel (Files, Preview, Changes) ---------- */

  function inspectorPanel() {
    const tab = (id, label) => el("button", {
      class: `cx-insp-tab${C.inspectorTab === id ? " on" : ""}`, "data-tab": id, type: "button",
      onclick: () => openInspector(id),
    }, label);
    const search = el("input", { id: "cx-tree-search", type: "search", value: C.treeFilter });
    const inText = el("button", { class: "cx-tree-text", type: "button", title: "Search inside the files, not their names", onclick: () => { C.treeText = !C.treeText; how(); search.focus(); if (C.treeFilter.trim()) loadTreeSearch(); } }, "In the text");
    const how = () => {
      search.placeholder = C.treeText ? "Find words in the files…" : "Find files in project…";
      search.setAttribute("aria-label", C.treeText ? "Find words in the files" : "Find files");
      inText.setAttribute("aria-pressed", String(C.treeText));
    };
    how();
    search.addEventListener("input", () => {
      C.treeFilter = search.value;
      clearTimeout(C.treeSearchTimer);
      C.treeSearchTimer = setTimeout(() => loadTreeSearch(), 140);
    });
    return el("aside", { class: "cx-changes", id: "cx-changes" },
      el("div", { class: "cx-changes-head" },
        el("div", { class: "cx-insp-tabs" }, Arrange.list("panel", CL.PANEL, ([id]) => id, { all: true }).map(([id, label]) => tab(id, label))),
        el("span", { class: "spacer" }),
        el("button", { class: "cx-icon-btn cx-insp-refresh", id: "cx-insp-refresh", type: "button", title: REFRESH_TITLE[C.inspectorTab] || "Refresh",
          "aria-label": REFRESH_TITLE[C.inspectorTab] || "Refresh", onclick: refreshInspector }, icon("refresh")),
        el("button", { class: "cx-icon-btn", id: "cx-insp-expand", type: "button", title: "Use the whole page", onclick: () => toggleExpand() }, icon(C.inspMax ? "shrink" : "expand")),
        el("button", { class: "cx-icon-btn", type: "button", title: "Close (Ctrl+Alt+B)", onclick: closeInspector }, icon("x"))),
      el("div", { class: "cx-insp-pane", id: "cx-pane-files", hidden: C.inspectorTab !== "files" },
        el("div", { class: "cx-tree-search" }, search, inText),
        el("div", { class: "cx-tree-list", id: "cx-tree-list" })),
      el("div", { class: "cx-insp-pane", id: "cx-pane-preview", hidden: C.inspectorTab !== "preview" }),
      el("div", { class: "cx-insp-pane", id: "cx-pane-changes", hidden: C.inspectorTab !== "changes" },
        el("div", { id: "cx-pr" }), el("div", { id: "cx-notes" }),
        el("div", { class: "cx-repo-tree", id: "cx-changes-repos", hidden: true }),
        el("div", { class: "cx-scm", id: "cx-scm" }),
        el("div", { class: "cx-changes-list", id: "cx-changes-list" }),
        el("div", { class: "cx-split cx-split-diff", id: "cx-split-diff" }),
        el("div", { class: "cx-changes-diff", id: "cx-changes-diff" })),
      el("div", { class: "cx-insp-pane", id: "cx-pane-history", hidden: C.inspectorTab !== "history" },
        el("div", { class: "cx-hist-bar", id: "cx-hist-bar" }),
        el("div", { class: "cx-hist-list", id: "cx-hist-list" }, el("div", { class: "cx-hist-space", id: "cx-hist-space" })),
        el("div", { class: "cx-split cx-split-diff", id: "cx-split-hist" }),
        el("div", { class: "cx-hist-detail", id: "cx-hist-detail" })),
      el("div", { class: "cx-insp-pane cx-side-pane", id: "cx-pane-side", hidden: C.inspectorTab !== "side" }));
  }

  /* The panel's tabs in your order. A hidden one shows while it's open (a file from the chat). */
  function arrangeTabs() {
    const box = $(".cx-insp-tabs");
    if (!box) return;
    const away = Arrange.hidden("panel");
    const order = Arrange.arranged(Arrange.value("panel").order, CL.PANEL.map(([id]) => id));
    if (order.join() !== [...box.children].map((b) => b.dataset.tab).join()) box.append(...order.map((id) => box.querySelector(`[data-tab="${id}"]`)));
    for (const b of box.children) {
      b.toggleAttribute("data-away", away.has(b.dataset.tab) && (CL.active() || !(C.changesOpen && b.dataset.tab === C.inspectorTab)));
      Arrange.title(b, "panel", b.dataset.tab);
    }
  }

  /* The tab the panel opens on when nothing asks for one: the last one, at first your first. */
  function panelTab() {
    const mine = CL.shown("panel", CL.PANEL);
    return C.tabAsked && mine.includes(C.inspectorTab) ? C.inspectorTab : mine[0] || "files";
  }

  function syncInspectorChips() {
    arrangeTabs();
    const page = root();
    if (page) {
      page.classList.toggle("changes-open", C.changesOpen && !!C.chat);
      page.classList.toggle("inspector-open", C.changesOpen && !!C.chat);
    }
    const filesChip = $("#cx-chip-files");
    if (filesChip) filesChip.classList.toggle("on", C.changesOpen && C.inspectorTab === "files");
    const changesChip = $("#cx-chip-changes");
    if (changesChip) changesChip.classList.toggle("on", C.changesOpen && C.inspectorTab === "changes");
    $$(".cx-insp-tab").forEach((b) => b.classList.toggle("on", b.dataset.tab === C.inspectorTab));
    const refresh = $("#cx-insp-refresh");
    if (refresh) { refresh.title = REFRESH_TITLE[C.inspectorTab] || "Refresh"; refresh.setAttribute("aria-label", refresh.title); }
    for (const id of ["files", "preview", "changes", "history", "side"]) {
      const pane = $(`#cx-pane-${id}`);
      if (pane) pane.hidden = C.inspectorTab !== id;
    }
  }

  function openInspector(tab) {
    if (inMain("openInspector", tab)) return;
    C.inspectorTab = tab;
    C.tabAsked = true;
    C.changesOpen = true;
    syncInspectorChips();
    applySizes();
    renderInspectorTab();
  }

  function closeInspector() {
    C.changesOpen = false;
    C.inspMax = false;
    syncInspectorChips();
    applySizes();
  }

  function toggleInspector(tab) {
    if (C.changesOpen && C.inspectorTab === tab) closeInspector();
    else openInspector(tab);
  }

  /* The panel's refresh button: the tab it shows, from the disk and git again (story 303). The
     icon spins while it works, and a second click waits for the first. */
  const REFRESH_TITLE = { files: "Refresh the files", preview: "Refresh the file", changes: "Refresh the changes", history: "Refresh the history", side: "Refresh the side chat" };
  async function refreshInspector() {
    if (C.refreshing) return;
    const btn = $("#cx-insp-refresh");
    C.refreshing = true;
    if (btn) { btn.classList.add("spinning"); btn.disabled = true; }
    const started = Date.now();
    try {
      const tab = C.inspectorTab;
      if (tab === "files") await (C.treeFilter.trim() ? loadTreeSearch() : reloadTree());
      else if (tab === "preview") await reloadPreview();
      else if (tab === "changes") { await loadChanges(); if (C.chat) window.CodohWorkbench.changes(C.chat.folder, C.activeRepo || "", true); }
      else if (tab === "history") await reloadHistory();
      else if (tab === "side") { await poll(true); drawSideTalk(); }
    } catch (e) {
      toast("Couldn't refresh it.", true);
    } finally {
      const rest = Math.max(0, 350 - (Date.now() - started));  // long enough to see it spin
      setTimeout(() => {
        C.refreshing = false;
        const b = $("#cx-insp-refresh");
        if (b) { b.classList.remove("spinning"); b.disabled = false; }
      }, rest);
    }
  }

  /* History again from the top; the commit that was open stays open (its diff read again). */
  async function reloadHistory() {
    const sel = C.hist && C.hist.sel;
    await loadHistory(true);
    if (sel && C.hist && C.hist.commits.some((c) => c.hash === sel)) await showCommit(sel);
  }

  function renderInspectorTab() {
    syncInspectorChips();
    if (C.inspectorTab === "files") {
      if (C.treeFilter.trim()) loadTreeSearch();
      else loadTree("");
    } else if (C.inspectorTab === "preview") {
      drawPreview();
    } else if (C.inspectorTab === "changes") {
      diffSplitter();
      loadChanges();
    } else if (C.inspectorTab === "history") {
      loadHistory(true);
    } else if (C.inspectorTab === "side") {
      renderSidePanel(true);
    }
  }

  async function loadTree(rel = "") {
    if (!C.chat) return;
    if (C.treeFolder !== C.chat.folder) {
      C.treeFolder = C.chat.folder;
      C.treeOpen.clear();
      C.treeCache.clear();
      C.treeFilter = "";
      const input = $("#cx-tree-search");
      if (input) input.value = "";
    }
    if (!rel && !C.treeCache.has("") && C.treeOpen.size) return reloadTree();  // keep the open folders
    if (!C.treeCache.has(rel)) {
      const { folder } = C.chat;
      const result = await call("codoh_tree", folder, rel);
      if (!C.chat || C.chat.folder !== folder) return;  // another chat's by now
      if (!result || !result.ok) {
        const list = $("#cx-tree-list");
        if (list && !rel) list.replaceChildren(el("p", { class: "cx-side-empty" }, (result && result.error) || "Couldn't read folder."));
        return;
      }
      C.treeCache.set(rel, result.entries || []);
    }
    drawTree();
  }

  /* The tree again from the disk: the top and every open folder, with one look at git.
     An open folder that's gone closes. */
  async function reloadTree() {
    if (!C.chat) return;
    const folder = C.chat.folder;
    if (C.treeFolder !== folder) return loadTree("");
    const rels = ["", ...C.treeOpen];
    const res = await call("codoh_tree_many", folder, rels);
    if (!res || !res.ok || !C.chat || C.chat.folder !== folder) return;
    const cache = new Map();
    for (const rel of rels) {
      const listed = res.dirs && res.dirs[rel];
      if (listed && listed.ok) cache.set(rel, listed.entries || []);
      else if (rel) C.treeOpen.delete(rel);
    }
    C.treeCache = cache;
    if (C.inspectorTab !== "files") return;
    if (C.treeFilter.trim()) { loadTreeSearch(); return; }
    const root = res.dirs && res.dirs[""];
    const list = $("#cx-tree-list");
    if (!cache.has("") && list) list.replaceChildren(el("p", { class: "cx-side-empty" }, (root && root.error) || "Couldn't read folder."));
    else drawTree();
  }

  /* The previewed file again, where you were reading: it was saved, deleted or moved outside. */
  async function reloadPreview() {
    if (!C.pv) return;
    pvRemember();
    const shown = [...new Set(C.pv.groups.map((g) => g.active).filter(Boolean))];
    for (const path of [...C.pvData.keys()]) if (!shown.includes(path)) C.pvData.delete(path);  // read when shown
    await Promise.all(shown.map((path) => pvRead(path)));
    drawPreview();
  }

  /* The files panel follows the disk (a file deleted in Explorer goes, one saved in an editor
     reloads): every 2 s while it shows, and when Codoh's window comes back, it asks for cheap
     stamps of the folders in the tree and of the previewed file, and reloads only what changed. */
  function watchFiles(soon = false) {
    clearTimeout(C.filesTimer);
    if (C.visible) C.filesTimer = setTimeout(checkFiles, soon ? 0 : 2000);
  }

  async function checkFiles() {
    try {
      if (C.visible && !document.hidden && C.chat) {
        await gitMoved();
        if (C.changesOpen) await filesChanged();
      }
    } catch (e) { /* the next check tries again */ }
    watchFiles();
  }

  /* The folder's git state moved, whoever moved it (a commit in a terminal, an editor, an
     agent): the chip, Changes and History follow (story 318A). A full look every 30 s too, and
     on focus: an edit made elsewhere doesn't touch git's own files. */
  async function gitMoved() {
    const folder = C.chat.folder;
    const now = Date.now();
    const scm = C.changesOpen && C.inspectorTab === "changes" && C.changesFolder === folder ? C.scm : null;
    const shown = scm ? [...scm.staged, ...scm.unstaged, ...scm.untracked, ...scm.conflicts].map((f) => f.path) : [];
    const res = await call("codoh_git_stamp", folder, C.activeRepo, shown);
    if (!res || !res.ok || !C.chat || C.chat.folder !== folder) return;
    if (shown.length && scm === C.scm && scm.seen !== res.seen) await loadScm();  // one of its files was edited
    const before = C.gitStamps[folder];
    const due = C.gitForce || now - (C.gitLooked[folder] || 0) > 30000;
    C.gitForce = false;
    if (before === undefined && !due) { C.gitStamps[folder] = res.stamp; return; }  // opening the chat read it
    if (before === res.stamp && !due) return;
    C.gitLooked[folder] = now;
    const count = (C.git[folder] || {}).changed;
    await folderGit(folder);
    if (!C.chat || C.chat.folder !== folder) return;
    const moved = before !== res.stamp || count !== (C.git[folder] || {}).changed;
    if (moved && C.changesOpen && C.inspectorTab === "changes") await loadScm();
    if (moved || due) await recount(folder);
    if (moved && C.changesOpen && C.inspectorTab === "history") await loadHistory(true);
    const after = await call("codoh_git_stamp", folder);  // it may have moved again while we looked
    if (after && after.ok) C.gitStamps[folder] = after.stamp;
  }

  async function filesChanged() {
    const folder = C.chat.folder;
    const tree = C.inspectorTab === "files" && C.treeFolder === folder && C.treeCache.has("");
    const file = C.inspectorTab === "preview" && C.preview && C.preview.path ? C.preview.path : "";
    const rels = tree ? [...C.treeCache.keys()] : [];
    if (!rels.length && !file) return;
    const res = await call("codoh_tree_stamps", folder, rels, file);
    if (!res || !res.ok || !C.chat || C.chat.folder !== folder) return;
    const before = C.stamps && C.stamps.folder === folder ? C.stamps : { dirs: {} };
    const dirsMoved = rels.some((r) => r in before.dirs && before.dirs[r] !== res.dirs[r]);
    const fileMoved = file && before.path === file && before.file !== res.file;
    C.stamps = { folder, dirs: { ...before.dirs, ...res.dirs }, path: file || before.path, file: file ? res.file : before.file };
    if (dirsMoved) await reloadTree();
    if (fileMoved) await reloadPreview();
  }

  async function loadTreeSearch() {
    if (!C.chat) return;
    const q = C.treeFilter.trim();
    if (!q) { C.treeResults = null; loadTree(""); return; }
    const { folder } = C.chat, text = C.treeText;
    if (text && (!C.treeResults || !C.treeResults.lines)) $("#cx-tree-list").replaceChildren(el("p", { class: "cx-side-empty" }, "Looking…"));
    const result = await call(text ? "codoh_search_text" : "codoh_find_files", folder, q);
    if (!C.chat || C.chat.folder !== folder || C.treeFilter.trim() !== q || C.treeText !== text) return;  // you typed on
    if (!result || !result.ok) {
      if (text) $("#cx-tree-list").replaceChildren(el("p", { class: "cx-side-empty" }, (result && result.error) || "Couldn't look in the files."));
      return;
    }
    C.treeResults = text ? { lines: result.lines, more: result.more, typed: q } : result.files || [];
    drawTree();
  }

  /* Lines with the words, under the file they're in (ABDOH_EPIC_27.md). */
  function textRows({ lines, more, typed }) {
    if (!lines.length) return [el("p", { class: "cx-side-empty" }, "Not in any file here.")];
    const files = new Map();
    for (const x of lines) files.set(x.path, [...(files.get(x.path) || []), x]);
    return [...[...files].map(([path, found]) => {
      const cut = path.lastIndexOf("/");
      return el("div", { class: "cx-text-file" },
        el("div", { class: "cx-text-name", title: path }, icon("file", "small"), el("b", {}, path.slice(cut + 1)), cut > 0 ? el("small", {}, path.slice(0, cut)) : null, el("span", {}, String(found.length))),
        ...found.map((x) => el("button", { class: "cx-text-line", type: "button", title: `Line ${x.line}`, onclick: () => openFilePreview(path, x.line) },
          el("small", {}, String(x.line)), el("code", {}, ...markText(x.text, typed)))));
    }), more ? el("p", { class: "cx-side-empty" }, `The first ${lines.length} lines. Type more to find fewer.`) : null].filter(Boolean);
  }

  /* `typed` as it stands, marked in a line. */
  function markText(text, typed) {
    const low = text.toLowerCase(), look = typed.toLowerCase(), out = [];
    let at = 0;
    if (low.length === text.length) {
      for (let i = low.indexOf(look); i >= 0; i = low.indexOf(look, at)) { out.push(text.slice(at, i), el("mark", {}, text.slice(i, i + look.length))); at = i + look.length; }
    }
    return [...out, text.slice(at)];
  }

  function drawTree() {
    const list = $("#cx-tree-list");
    if (!list || !C.chat) return;
    if (C.treeFilter.trim() && C.treeResults) {
      if (C.treeResults.lines) { list.replaceChildren(...textRows(C.treeResults)); return; }
      if (!C.treeResults.length) {
        list.replaceChildren(el("p", { class: "cx-side-empty" }, "No files match that filter."));
        return;
      }
      list.replaceChildren(...C.treeResults.map((entry) => {
        const dir = entry.path.includes("/") ? entry.path.slice(0, entry.path.lastIndexOf("/")) : "";
        return el("div", { class: `cx-tree-row${C.preview && C.preview.path === entry.path ? " on" : ""}`, onclick: () => openFilePreview(entry.path, 1),
          draggable: "true", ondragstart: (e) => dragPath(e, entry.path) },
          icon("file", "small"),
          el("span", { class: "cx-tree-name", title: entry.path }, entry.name),
          dir ? el("span", { class: "cx-tree-dir", title: dir }, dir) : null,
          entry.state ? el("span", { class: `cx-tree-dot ${entry.state}`, title: entry.state }) : null,
          el("button", { class: "cx-icon-btn cx-tree-add", type: "button", title: "Attach file to message",
            onclick: (e) => { e.stopPropagation(); attachProjectFile(entry.path); } }, icon("plus", "small")));
      }));
      return;
    }
    const frag = document.createDocumentFragment();
    const walk = (rel, depth) => {
      const entries = C.treeCache.get(rel);
      if (!entries) return;
      for (const entry of entries) {
        const isDir = entry.kind === "dir";
        const isOpen = isDir && C.treeOpen.has(entry.path);
        const pad = `${6 + depth * 14}px`;
        const row = el("div", {
          class: `cx-tree-row${isOpen ? " open" : ""}${!isDir && C.preview && C.preview.path === entry.path ? " on" : ""}`,
          style: `padding-left:${pad}`, draggable: "true", title: "Drag into the message to point at it",
          ondragstart: (e) => dragPath(e, isDir ? `${entry.path}/` : entry.path),
          onclick: async () => {
            if (isDir) {
              if (C.treeOpen.has(entry.path)) C.treeOpen.delete(entry.path);
              else { C.treeOpen.add(entry.path); await loadTree(entry.path); }
              drawTree();
            } else openFilePreview(entry.path, 1);
          },
        },
        isDir ? icon("chev", "small cx-tree-chev") : el("span", { class: "cx-tree-chev" }),
        icon(isDir ? "folder" : "file", "small"),
        el("span", { class: "cx-tree-name", title: entry.path }, entry.name),
        entry.state ? el("span", { class: `cx-tree-dot ${entry.state}`, title: entry.state }) : null,
        !isDir ? el("button", { class: "cx-icon-btn cx-tree-add", type: "button", title: "Attach file to message",
          onclick: (e) => { e.stopPropagation(); attachProjectFile(entry.path); } }, icon("plus", "small")) : null);
        frag.append(row);
        if (isOpen) walk(entry.path, depth + 1);
      }
    };
    walk("", 0);
    if (!frag.childNodes.length) frag.append(el("p", { class: "cx-side-empty" }, "Empty folder."));
    list.replaceChildren(frag);
  }

  function dragPath(e, path) {
    e.dataTransfer.setData("text/x-codoh-path", path);
    e.dataTransfer.setData("text/plain", MN.token(path));
    e.dataTransfer.effectAllowed = "copy";
  }

  async function attachProjectFile(relPath) {
    const chatId = C.chatId;
    if (!chatId) return;
    if (C.attachments.length >= RP.FILES) { toast(`At most ${RP.FILES} attachments per message.`, true); return; }
    const res = await call("codoh_attach_project_file", chatId, relPath);
    if (!res || !res.ok || !res.attachment) { toast((res && res.error) || "Couldn't attach file.", true); return; }
    if (C.chatId !== chatId || !C.attachments.some((a) => a.path === res.attachment.path)) addFiles(chatId, [res.attachment]);
    toast(`Attached ${res.attachment.name}`);
  }

  /* A file in Preview: the whole of it, at `line` (`end`: a block from line to end), as a tab
     (story 304). `_limit` is no longer used: Preview always has the whole file (story 302).
     `quiet`: the same file again (it changed on the disk), in place. `side`: in the right half. */
  async function openFilePreview(relPath, line = 1, _limit = 0, end = 0, quiet = false, _keepTop = null, side = false) {
    if (inMain("openFilePreview", relPath, line, 0, end)) return;
    if (!C.chat) return;
    if (!C.pv) pvLoad();
    const rel = toRelPath(relPath);
    line = Number(line || 1);
    end = Number(end || 0) > line ? Number(end) : 0;
    if (quiet) {
      if (!pvShown(rel)) { C.pvData.delete(rel); return; }  // read again when it's shown
      pvRemember();
      await pvRead(rel);
      drawPreview();
      return;
    }
    C.inspectorTab = "preview";
    C.changesOpen = true;
    syncInspectorChips();
    pvRemember();
    pvOpenTab(rel, line, end, side);
    C.docLine = (isMarkdownFile(rel) || isDrawing(rel)) && line > 1;  // a line asked for (a file:line link): the source, at that line
    if (!C.lineSel || C.lineSel.path !== rel) C.lineSel = null;
    drawPreview();  // the tab at once, "Loading…" until the file is in
    const data = await pvRead(rel);
    if (data.ok) C.recent = [rel, ...(C.recent || []).filter((x) => x !== rel)].slice(0, 12);  // the @ picker's "recent"
    drawPreview();
  }

  /* ---------- Preview's tabs, and two files side by side (story 304) ---------- */

  /* C.pv: { groups: [{ tabs: [{ path, focus, focusEnd, top, used, fresh }], active }], at, ratio }:
     one group, or two side by side; `at` is the group you're in. Kept per chat. The files' text is
     in C.pvData (by path), read again when the disk changes. */
  const PV_MAX = 12;  // tabs a group keeps: a 13th closes the one used longest ago
  const PV_SIDE_MIN = 640;  // under this width, side by side shows as tabs
  const pvKey = () => `abdoh.codoh.pv.${C.chatId}`;

  function pvLoad() {
    let saved = null;
    try { saved = JSON.parse(localStorage.getItem(pvKey()) || "null"); } catch (e) { saved = null; }
    const tabOf = (x) => ({ path: String(x.path), focus: x.focus || 0, focusEnd: x.focusEnd || 0, top: x.top || 0, used: x.used || 0 });
    const groupOf = (g) => {
      const tabs = (g && Array.isArray(g.tabs) ? g.tabs : []).filter((x) => x && x.path).slice(0, PV_MAX).map(tabOf);
      const active = g && tabs.some((x) => x.path === g.active) ? g.active : (tabs[0] || {}).path || "";
      return { tabs, active };
    };
    const groups = saved && Array.isArray(saved.groups) ? saved.groups.slice(0, 2).map(groupOf).filter((g) => g.tabs.length) : [];
    if (!groups.length) groups.push({ tabs: [], active: "" });
    C.pv = { groups, at: Math.min(Number(saved && saved.at) || 0, groups.length - 1), ratio: Number(saved && saved.ratio) || 0.5 };
    C.pvChat = C.chatId;
    pvSync();
  }

  function pvSave() {
    if (!C.pv) return;
    const plain = { ...C.pv, groups: C.pv.groups.map((g) => ({ active: g.active, tabs: g.tabs.map(({ fresh, zoom, left, ...x }) => x) })) };
    try { localStorage.setItem(pvKey(), JSON.stringify(plain)); } catch (e) { /* no storage: tabs last this session */ }
  }

  const pvGroup = (gi) => C.pv && C.pv.groups[gi === undefined ? C.pv.at : gi];
  function pvTab(gi) {
    const g = pvGroup(gi);
    return g ? g.tabs.find((x) => x.path === g.active) || null : null;
  }
  const pvShown = (path) => !!C.pv && C.pv.groups.some((g) => g.active === path);

  /* C.preview: the file shown where you are (copy path, Find, the tree's mark, the disk watch). */
  function pvSync() {
    const tab = pvTab();
    const data = tab && C.pvData.get(tab.path);
    C.preview = tab ? { ...(data || { path: tab.path, loading: true }), focus: tab.focus, focusEnd: tab.focusEnd } : null;
  }

  async function pvRead(rel) {
    if (!C.chat) return { ok: false };
    if (isWeb(rel)) { const page = { ok: true, web: true, path: rel }; C.pvData.set(rel, page); return page; }
    const markdownFile = isMarkdownFile(rel), video = MN.isVideo(rel), picture = video || MN.isPicture(rel);
    const id = C.chatId, { folder } = C.chat;
    C.pvLoading.add(rel);
    const [result, doc, seen] = await Promise.all([
      picture && !isDrawing(rel) ? null : call("codoh_read_file", folder, rel, 1),
      markdownFile ? call("codoh_read_doc", folder, rel) : null,
      picture ? call("codoh_read_image", folder, rel, true) : null,
    ]);
    if (id !== C.chatId) return { ok: false };  // another chat's file of that name isn't this one
    C.pvLoading.delete(rel);
    const main = result || seen;
    let data;
    if (!main || !main.ok) data = { ok: false, path: rel, error: (main && main.error) || "Couldn't open that file." };
    else {
      data = main;
      if (doc && doc.ok) { data.doc = doc.text; data.docCut = doc.truncated; }
      if (seen && seen.ok) data.picture = { url: seen.url, size: seen.size, video };
    }
    C.pvData.set(rel, data);
    return data;
  }

  /* Each shown tab's scroll, kept before the panel is drawn again. */
  function pvRemember() {
    if (!C.pv) return;
    $$("#cx-pane-preview .cx-pv-group").forEach((node) => {
      const body = node.querySelector(".cx-prev-body");
      const g = C.pv.groups[Number(node.dataset.group)];
      const tab = g && body && g.tabs.find((x) => x.path === body._path);
      if (tab) { tab.top = body.scrollTop; tab.left = body.scrollLeft; }
    });
    pvSave();
  }

  function pvOpenTab(rel, line, end, side) {
    if (side && C.pv.groups.length < 2) C.pv.groups.push({ tabs: [], active: "" });
    let gi = side ? 1 : C.pv.at;
    if (!side && !C.pv.groups[gi].tabs.some((x) => x.path === rel)) {  // open in the other half: go there
      const other = C.pv.groups.findIndex((g) => g.tabs.some((x) => x.path === rel));
      if (other >= 0) gi = other;
    }
    const g = C.pv.groups[gi];
    let tab = g.tabs.find((x) => x.path === rel);
    if (!tab) { tab = { path: rel, focus: 0, focusEnd: 0, top: 0, used: 0 }; g.tabs.push(tab); }
    if (line > 1) { tab.focus = line; tab.focusEnd = end || line; tab.fresh = true; }
    tab.used = Date.now();
    g.active = rel;
    C.pv.at = gi;
    while (g.tabs.length > PV_MAX) {
      const old = g.tabs.filter((x) => x.path !== rel).sort((a, b) => a.used - b.used)[0];
      g.tabs = g.tabs.filter((x) => x !== old);
    }
    pvSave();
  }

  function pvActivate(gi, path) {
    pvRemember();
    const g = C.pv.groups[gi];
    const tab = g && g.tabs.find((x) => x.path === path);
    if (!tab) return;
    g.active = path;
    tab.used = Date.now();
    C.pv.at = gi;
    pvSave();
    drawPreview();
  }

  function pvClose(gi, path) {
    pvRemember();
    const g = C.pv.groups[gi];
    if (!g) return;
    const at = g.tabs.findIndex((x) => x.path === path);
    if (at < 0) return;
    g.tabs.splice(at, 1);
    if (g.active === path) g.active = (g.tabs[Math.max(0, at - 1)] || {}).path || "";
    if (!g.tabs.length && C.pv.groups.length > 1) {
      C.pv.groups.splice(gi, 1);
      C.pv.at = 0;
    }
    if (!pvShown(path) && !C.pv.groups.some((x) => x.tabs.some((y) => y.path === path))) C.pvData.delete(path);
    if (C.lineSel && C.lineSel.path === path) C.lineSel = null;
    pvSave();
    drawPreview();
  }

  function pvCloseOthers(gi, path) {
    const g = C.pv.groups[gi];
    if (!g) return;
    g.tabs = g.tabs.filter((x) => x.path === path);
    g.active = path;
    pvSave();
    drawPreview();
  }

  /* Side by side: the file you're on opens in a right half too; again, the halves become one. */
  function pvToggleSide() {
    pvRemember();
    if (C.pv.groups.length > 1) {
      const [left, right] = C.pv.groups;
      for (const x of right.tabs) if (!left.tabs.some((y) => y.path === x.path)) left.tabs.push(x);
      left.tabs = left.tabs.slice(-PV_MAX);
      C.pv.groups = [left];
      C.pv.at = 0;
    } else {
      const tab = pvTab(0);
      if (!tab) return;
      C.pv.groups.push({ tabs: [{ ...tab, fresh: false }], active: tab.path });
      C.pv.at = 1;
      const pane = $("#cx-pane-preview");
      if (pane && pane.clientWidth < PV_SIDE_MIN && !C.inspMax) {  // no room for two: use the whole page
        toggleExpand(true);
        const expand = $("#cx-insp-expand");
        if (expand) expand.replaceChildren(icon("shrink"));
      }
    }
    pvSave();
    drawPreview();
  }

  function pvMove(step) {
    const g = pvGroup();
    if (!g || g.tabs.length < 2) return;
    const at = g.tabs.findIndex((x) => x.path === g.active);
    pvActivate(C.pv.at, g.tabs[(at + step + g.tabs.length) % g.tabs.length].path);
  }

  /* You clicked in a half: it's the one Find, copy path and the keys work in. */
  function pvFocus(gi) {
    if (!C.pv || C.pv.at === gi) return;
    C.pv.at = gi;
    $$("#cx-pane-preview .cx-pv-group").forEach((node) => node.classList.toggle("focused", Number(node.dataset.group) === gi));
    pvSync();
    pvSave();
  }

  function pvTabMenu(e, gi, path) {
    e.preventDefault();
    const sides = C.pv.groups.length > 1;
    popover(e.currentTarget, [{ options: [
      sides ? null : { label: "Open to the side", icon: "columns", run: () => { C.pv.at = gi; pvActivate(gi, path); pvToggleSide(); } },
      { label: "Close", icon: "x", run: () => pvClose(gi, path) },
      { label: "Close the others", run: () => pvCloseOthers(gi, path) },
      { label: "Copy relative path", icon: "copy", run: () => copy(path, "Path copied.") },
    ].filter(Boolean) }]);
  }

  /* The tabs of the groups given, each with its × (a middle click closes too). Two files with the
     same name show their folder. */
  function pvStrip(groups, side) {
    const all = C.pv.groups.flatMap((g) => g.tabs);
    const name = (path) => isWeb(path) ? webName(path) : path.split("/").pop();
    const twice = (path) => all.filter((x) => x.path !== path && name(x.path) === name(path)).length > 0;
    const seen = new Set();
    const order = groups.length > 1 ? [C.pv.at, ...groups.filter((gi) => gi !== C.pv.at)] : groups;
    const tabs = order.flatMap((gi) => C.pv.groups[gi].tabs.filter((tab) => !seen.has(tab.path) && seen.add(tab.path)).map((tab) => {
      const on = C.pv.groups[gi].active === tab.path && (groups.length === 1 || gi === C.pv.at);
      const dir = twice(tab.path) ? tab.path.split("/").slice(-2, -1)[0] || "" : "";
      return el("div", { class: `cx-pv-tab${on ? " on" : ""}${C.pvLoading.has(tab.path) ? " loading" : ""}`, role: "tab", tabindex: "0",
        "aria-selected": on ? "true" : "false", title: tab.path,
        onclick: () => pvActivate(gi, tab.path),
        onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pvActivate(gi, tab.path); } },
        onauxclick: (e) => { if (e.button === 1) { e.preventDefault(); pvClose(gi, tab.path); } },
        oncontextmenu: (e) => pvTabMenu(e, gi, tab.path) },
      el("span", { class: "cx-pv-name" }, name(tab.path)),
      dir ? el("span", { class: "cx-pv-dir" }, dir) : null,
      el("button", { class: "cx-pv-x", type: "button", title: "Close (Ctrl+W)", "aria-label": `Close ${name(tab.path)}`,
        onclick: (e) => { e.stopPropagation(); pvClose(gi, tab.path); } }, icon("x", "small")));
    }));
    const splitBtn = !side || groups[0] === 1
      ? el("button", { class: `cx-icon-btn cx-pv-split${C.pv.groups.length > 1 ? " on" : ""}`, type: "button",
        title: C.pv.groups.length > 1 ? "One file at a time" : "Side by side", "aria-pressed": C.pv.groups.length > 1 ? "true" : "false",
        onclick: pvToggleSide }, icon("columns", "small"))
      : null;
    return el("div", { class: "cx-pv-tabs", role: "tablist", "aria-label": "Open files" }, el("div", { class: "cx-pv-tablist" }, tabs), splitBtn);
  }

  function pvDivider(root) {
    const bar = el("div", { class: "cx-pv-divider", role: "separator", "aria-orientation": "vertical", title: "Drag to resize" });
    bar.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      bar.setPointerCapture(e.pointerId);
      const box = root.getBoundingClientRect();
      const move = (ev) => {
        C.pv.ratio = Math.min(0.8, Math.max(0.2, (ev.clientX - box.left) / box.width));
        root.style.setProperty("--pv-left", `${(C.pv.ratio * 100).toFixed(1)}%`);
      };
      const up = () => { bar.removeEventListener("pointermove", move); bar.removeEventListener("pointerup", up); pvSave(); };
      bar.addEventListener("pointermove", move);
      bar.addEventListener("pointerup", up);
    });
    return bar;
  }

  /* ---------- Markdown files read as documents (story 237) ---------- */

  const isMarkdownFile = (path) => /\.(md|markdown|mdx)$/i.test(path) || /(^|\/)(README|CHANGELOG|CONTRIBUTING|LICENSE)$/i.test(path);
  const isDrawing = (path) => /\.svg$/i.test(path);  // a picture that's also text
  const docViewKey = (path) => `abdoh.codoh.${isDrawing(path) ? "svgView" : "mdView"}`;
  const docView = (path) => localStorage.getItem(docViewKey(path)) || "preview";

  function setDocView(path, view) {
    localStorage.setItem(docViewKey(path), view);
    C.docLine = false;
    drawPreview();
  }

  /* A photo or a drawing in Preview: all of it, in the middle of the pane. A click shows it at its
     full size there (again: all of it), Ctrl and the wheel (or a pinch) zoom where the pointer
     is, a drag moves it; + - 0 do the same. `tab.zoom`: 0 is "all of it". */
  const ZOOM_MOST = 8;
  /* A video in Preview. `tab.at`: where you were in it, when the panel is drawn again. */
  function videoView(p, tab) {
    const name = p.path.split("/").pop();
    const about = el("span", {}, p.picture.size ? formatSize(p.picture.size) : "");
    const video = el("video", { class: "cx-video", src: p.picture.url, controls: true, preload: "metadata", "aria-label": name });
    const body = el("div", { class: "cx-prev-body cx-pic-body" }, video);
    body._path = p.path;
    video.addEventListener("loadedmetadata", () => {
      about.textContent = [video.videoWidth ? `${video.videoWidth} × ${video.videoHeight}` : "", p.picture.size ? formatSize(p.picture.size) : ""].filter(Boolean).join(" · ");
      if (tab.at) video.currentTime = tab.at;
    });
    video.addEventListener("timeupdate", () => { tab.at = video.currentTime; });
    video.addEventListener("error", () => body.replaceChildren(el("p", { class: "cx-side-empty" }, "This video can't be played here. Open it in its own app.")));
    return { nodes: [body, el("div", { class: "cx-prev-note cx-pic-foot" }, about)], start: () => {} };
  }

  function pictureView(p, tab) {
    const name = p.path.split("/").pop();
    const img = el("img", { class: "cx-pic", alt: name, src: p.picture.url, draggable: "false" });
    const body = el("div", { class: "cx-prev-body cx-pic-body", tabindex: "0", role: "group", "aria-label": `${name}. Click to zoom in or out.` }, img);
    body._path = p.path;
    const about = el("span", {}), percent = el("button", { class: "btn small cx-pic-percent", type: "button", title: "Full size (100%), or all of it", onclick: () => toggle() });
    const step = (label, mark, by) => el("button", { class: "cx-icon-btn", type: "button", title: `${label} (Ctrl + mouse wheel)`, "aria-label": label, onclick: () => show(now() * by) }, icon(mark, "small"));
    const foot = el("div", { class: "cx-prev-note cx-pic-foot" }, about, el("span", { class: "spacer" }), step("Zoom out", "minus", 1 / 1.5), percent, step("Zoom in", "plus", 1.5));
    const wide = () => img.naturalWidth || 300, high = () => img.naturalHeight || 150;
    const fit = () => {
      const room = Math.min((body.clientWidth - 32) / wide(), (body.clientHeight - 32) / high());
      return Math.max(0.01, Math.min(room, isDrawing(p.path) ? Math.max(1, 480 / Math.max(wide(), high())) : 1));  // a small drawing: bigger, it stays sharp
    };
    const now = () => tab.zoom || fit();
    const show = (zoom, at) => {  // `at`: the point of the window that stays where it is
      const box = body.getBoundingClientRect(), was = img.getBoundingClientRect();
      const x = at ? at.x : box.left + body.clientWidth / 2, y = at ? at.y : box.top + body.clientHeight / 2;
      const [fx, fy] = [(x - was.left) / (was.width || 1), (y - was.top) / (was.height || 1)];
      const all = fit();
      tab.zoom = !zoom || Math.abs(zoom / all - 1) < 0.02 ? 0 : Math.max(Math.min(all, 0.1), Math.min(ZOOM_MOST, zoom));
      const scale = now();
      img.style.width = `${wide() * scale}px`;
      img.style.height = `${high() * scale}px`;
      body.classList.toggle("in", scale > all * 1.001);
      percent.textContent = isDrawing(p.path) && !tab.zoom ? "Fit" : `${Math.round(scale * 100)}%`;
      const is = img.getBoundingClientRect();
      body.scrollLeft += is.left + fx * is.width - x;
      body.scrollTop += is.top + fy * is.height - y;
    };
    const toggle = (at) => show(tab.zoom ? 0 : fit() < 0.99 ? 1 : fit() * 2, at);
    const ready = () => {
      about.textContent = [`${wide()} × ${high()}`, p.picture.size ? formatSize(p.picture.size) : ""].filter(Boolean).join(" · ");
      show(tab.zoom);
      body.scrollTop = tab.top || 0;
      body.scrollLeft = tab.left || 0;
    };
    img.addEventListener("load", ready);
    img.addEventListener("error", () => { body.replaceChildren(el("p", { class: "cx-side-empty" }, "This picture can't be shown. It may be damaged.")); foot.hidden = true; });
    if (window.ResizeObserver) new ResizeObserver(() => { if (img.naturalWidth && !tab.zoom) show(0); }).observe(body);
    body.addEventListener("wheel", (e) => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      show(now() * Math.exp(-Math.max(-120, Math.min(120, e.deltaY)) / 240), e);
    }, { passive: false });
    body.addEventListener("keydown", (e) => {
      if (e.ctrlKey || e.altKey || e.metaKey) return;
      if (e.key === "+" || e.key === "=") show(now() * 1.5);
      else if (e.key === "-") show(now() / 1.5);
      else if (e.key === "0" || e.key === "Enter") toggle();
      else return;
      e.preventDefault();
    });
    let held = null;
    body.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 || e.target !== img && !tab.zoom) return;
      held = { x: e.clientX, y: e.clientY, left: body.scrollLeft, top: body.scrollTop, moved: false };
      body.setPointerCapture(e.pointerId);
    });
    body.addEventListener("pointermove", (e) => {
      if (!held) return;
      if (Math.hypot(e.clientX - held.x, e.clientY - held.y) > 4) held.moved = true;
      if (!held.moved) return;
      body.classList.add("held");
      body.scrollLeft = held.left - (e.clientX - held.x);
      body.scrollTop = held.top - (e.clientY - held.y);
    });
    const letGo = (e) => {
      const was = held;
      held = null;
      body.classList.remove("held");
      if (was && !was.moved && e.type === "pointerup") toggle(e);
    };
    body.addEventListener("pointerup", letGo);
    body.addEventListener("pointercancel", letGo);
    return { nodes: [body, foot], start: () => { if (img.complete && img.naturalWidth) ready(); } };
  }

  /* $x$ in a document's words: KaTeX inline (the rest as it is). */
  function docPlain(text) {
    if (!text.includes("$") || !window.katex) return text;
    const out = document.createDocumentFragment();
    let at = 0;
    for (const m of text.matchAll(/(?<![\\$\w])\$([^$\n]+?)\$(?![\w$])/g)) {
      out.append(text.slice(at, m.index));
      const span = el("span", { class: "cx-math-inline" });
      try { window.katex.render(m[1], span, { throwOnError: false }); } catch (e) { span.textContent = m[0]; }
      out.append(span);
      at = m.index + m[0].length;
    }
    out.append(text.slice(at));
    return out;
  }

  function docLink(from) {
    return (href, label) => {
      if (/^https?:\/\//i.test(href)) {
        return el("a", { href: "#", title: href, class: "cx-doc-out", onclick: (e) => { e.preventDefault(); call("open_link", href); } }, label);
      }
      if (/^mailto:/i.test(href)) return el("a", { href: "#", title: href, onclick: (e) => { e.preventDefault(); call("open_link", href); } }, label);
      const to = MN.resolveLink(from, href);
      if (!to) return el("span", { title: href }, label);
      return el("a", { href: "#", title: to.path + (to.hash ? `#${to.hash}` : ""), onclick: (e) => {
        e.preventDefault();
        if (to.path === from) { scrollToHeading(to.hash); return; }
        C.pendingHash = to.hash;
        openFilePreview(to.path, 1);
      } }, label);
    };
  }

  function docImage(from) {
    return (src, alt) => {
      const img = el("img", { alt, title: alt, loading: "lazy", class: "cx-doc-img" });
      if (/^https:\/\//i.test(src)) { img.src = src; return img; }
      if (/^http:/i.test(src)) return el("span", { class: "cx-doc-noimg", title: src }, `[${alt || "picture"}: not shown, it isn't https]`);
      const to = MN.resolveLink(from, src);
      if (!to) return el("span", { class: "cx-doc-noimg", title: src }, `[${alt || "picture"}]`);
      call("codoh_read_image", C.chat.folder, to.path).then((r) => {
        if (r && r.ok) img.src = r.url;
        else img.replaceWith(el("span", { class: "cx-doc-noimg", title: to.path }, `[${alt || to.path}: ${(r && r.error) || "not found"}]`));
      });
      return img;
    };
  }

  /* ```mermaid in a document: the board's drawing code (vendored Mermaid) draws it. */
  function docCode(text, lang) {
    if (lang === undefined) return codeText(text);  // `inline code`
    if (String(lang).toLowerCase() === "mermaid" && typeof Board !== "undefined" && Board.draw) {
      const paper = el("div", { class: "cx-doc-drawing" }, el("span", { class: "cx-muted" }, "Drawing…"));
      Board.draw("mermaid", text).then((svg) => paper.replaceChildren(svg))
        .catch(() => paper.replaceChildren(codeBlock(text, "mermaid")));
      return paper;
    }
    return codeBlock(text, lang);
  }

  function scrollToHeading(hash) {
    if (!hash) return;
    const doc = $(".cx-doc");
    const id = MD.slug(unescaped(hash).replace(/-/g, " ")).replace(/\s+/g, "-");
    const target = doc && (doc.querySelector(`[id="${CSS.escape(hash)}"]`) || doc.querySelector(`[id="${CSS.escape(id)}"]`));
    if (target) target.scrollIntoView({ block: "start", behavior: "smooth" });
  }

  function docOutline(e, blocks) {
    const heads = MD.outline(blocks).filter((h) => h.level <= 4);
    popover(e.currentTarget, [{ title: "Outline", options: heads.length ? heads.map((h) => ({
      label: `${"\u2003".repeat(Math.max(0, h.level - 1))}${h.text.replace(/[`*_]/g, "")}`, run: () => scrollToHeading(h.id),
    })) : [], empty: heads.length ? "" : "No headings in this file." }], "down");
  }

  function docBody(p) {
    const blocks = MD.parse(p.doc);
    const doc = el("article", { class: "cx-doc cx-md" });
    doc.append(MD.render(blocks, {
      doc: true, tableClass: "cx-table", math: mathBlock, code: docCode, plain: docPlain,
      link: docLink(p.path), image: docImage(p.path),
    }));
    if (p.docCut) doc.append(el("p", { class: "cx-muted" }, "The rest of this file is over 512 KB: see it in Source."));
    return { doc, blocks };
  }

  /* Preview's line numbers: a click picks a line, Shift+click a range (story 236). */
  function pickLine(e, no) {
    const p = C.preview;
    const sel = C.lineSel;
    if (e.shiftKey && sel && sel.path === p.path) {
      setLinePick({ path: p.path, from: Math.min(sel.anchor, no), to: Math.max(sel.anchor, no), anchor: sel.anchor });
    } else if (sel && sel.path === p.path && sel.from === no && sel.to === no) {
      setLinePick(null);
    } else {
      setLinePick({ path: p.path, from: no, to: no, anchor: no });
    }
  }

  function addLines() {
    const sel = C.lineSel;
    const lines = sel && C.preview && C.preview.path === sel.path ? C.preview.lines : null;
    if (!lines) return;
    const first = C.preview.start || 1;
    replyTo(RP.filePart({ path: sel.path, from: sel.from, to: sel.to, text: lines.slice(sel.from - first, sel.to - first + 1).join("\n") }));
    setLinePick(null);
  }

  function mentionLines() {
    const sel = C.lineSel;
    if (!sel) return;
    insertMention(MN.token(sel.path, sel.from, sel.to));
    setLinePick(null);
  }

  /* Preview: the open files' tabs, and one file or two side by side (story 304). */
  function drawPreview() {
    const pane = $("#cx-pane-preview");
    if (!pane) return;
    if (!C.pv || C.pvChat !== C.chatId) pvLoad();
    if (pane.querySelector(".cx-pv-group")) pvRemember();
    pvSync();
    if (!C.pv.groups.some((g) => g.tabs.length)) {
      pane.replaceChildren(el("p", { class: "cx-side-empty" }, "Click any file link or file in the tree to preview it here."));
      return;
    }
    if (C.pvPane !== pane && window.ResizeObserver) {  // side by side when there's room, tabs when not
      if (C.pvWatch) C.pvWatch.disconnect();  // the last chat's
      C.pvPane = pane;
      C.pvWatch = new ResizeObserver(() => {
        const wide = pane.clientWidth >= PV_SIDE_MIN;
        if (C.pv && C.pv.groups.length > 1 && wide !== C.pvWide && !pane.hidden) drawPreview();
      });
      C.pvWatch.observe(pane);
    }
    C.pvWide = pane.clientWidth >= PV_SIDE_MIN;
    const side = C.pv.groups.length > 1 && C.pvWide;
    const shown = side ? [0, 1] : [C.pv.at];
    const root = el("div", { class: `cx-pv${side ? " split" : ""}`, style: `--pv-left: ${((C.pv.ratio || 0.5) * 100).toFixed(1)}%` });
    const views = shown.map((gi, i) => {
      const view = el("div", { class: "cx-pv-view" });
      const node = el("section", { class: `cx-pv-group${gi === C.pv.at ? " focused" : ""}`, "data-group": String(gi), onpointerdown: () => pvFocus(gi) },
        pvStrip(side ? [gi] : C.pv.groups.map((_, k) => k), side), view);
      if (side && i === 1) root.append(pvDivider(root));
      root.append(node);
      return [view, gi];
    });
    pane.replaceChildren(root);  // on the page first: each half's scroll is set at once
    views.forEach(([view, gi]) => drawPreviewIn(view, gi));
    pvSync();
  }

  /* One group's file: its bar, its lines (or the document), the picked lines' bar. */
  function drawPreviewIn(pane, gi) {
    const tab = pvTab(gi);
    if (!tab) { pane.replaceChildren(el("p", { class: "cx-side-empty" }, "No file here.")); return; }
    const data = C.pvData.get(tab.path);
    if (!data) {
      pane.replaceChildren(el("p", { class: "cx-side-empty" }, "Loading file…"));
      if (!C.pvLoading.has(tab.path)) pvRead(tab.path).then(() => { if (C.pv && pvShown(tab.path)) drawPreview(); });
      return;
    }
    const p = { ...data, focus: tab.focus, focusEnd: tab.focusEnd };
    if (p.web) { pane.replaceChildren(...webView(p.path)); return; }
    if (p.error) {
      pane.replaceChildren(el("p", { class: "cx-side-empty" }, p.error));
      return;
    }
    const both = typeof p.doc === "string" || (p.picture && p.lines);  // it can be read as text too
    const asDoc = both && docView(p.path) === "preview" && !C.docLine;
    const picture = p.picture && (asDoc || !p.lines);
    const rendered = asDoc && !picture ? docBody(p) : null;
    const switcher = both ? el("div", { class: "cx-seg", role: "group", "aria-label": "Show as" },
      el("button", { type: "button", class: asDoc ? "on" : "", onclick: () => setDocView(p.path, "preview") }, "Preview"),
      el("button", { type: "button", class: asDoc ? "" : "on", onclick: () => setDocView(p.path, "source") }, "Source")) : null;
    const bar = el("div", { class: "cx-prev-bar" },
      switcher,
      p.external ? el("span", { class: "cx-prev-outside", title: "This file isn't in the project folder: shown to read only" }, icon("folder", "small"), "Outside the project") : null,
      el("span", { class: "cx-prev-path mono", title: p.path }, p.path),
      picture ? null : el("button", { class: "cx-icon-btn", type: "button", title: "Find in this file (Ctrl+F)", "aria-label": "Find in this file", onclick: () => openFind("preview") }, icon("search", "small")),
      rendered ? el("button", { class: "cx-icon-btn", type: "button", title: "Outline", onclick: (e) => docOutline(e, rendered.blocks) }, icon("list", "small")) : null,
      el("button", { class: "cx-icon-btn", type: "button", title: "Copy relative path",
        onclick: () => copy(p.focus > 1 ? `${p.path}:${p.focus}` : p.path, "Path copied.") }, icon("copy", "small")),
      p.external || picture || p.binary || p.truncated || away() ? null : el("button", { class: "cx-icon-btn", type: "button", title: "Edit this file", "aria-label": "Edit this file",
        onclick: () => window.CodohWorkbench.edit(C.chat.folder, p.path, () => pvRead(p.path).then(() => { if (C.pv && pvShown(p.path)) drawPreview(); })) }, icon("pencil", "small")),
      p.external ? null : el("button", { class: "cx-icon-btn", type: "button", title: "Attach to message",
        onclick: () => attachProjectFile(p.path) }, icon("plus", "small")),
      p.external ? null : el("button", { class: "cx-icon-btn", type: "button", title: "Point at this file in the message (@)",
        onclick: () => insertMention(MN.token(p.path)) }, el("b", { class: "cx-at-ico" }, "@")),
      el("button", { class: "cx-icon-btn", type: "button", title: "Open in VS Code",
        hidden: Boolean(away()), onclick: () => openEditor(C.chat.folder, p.path, p.focus || 1) }, icon("code", "small")));
    if (picture) {
      const view = p.picture.video ? videoView(p, tab) : pictureView(p, tab);
      pane.replaceChildren(bar, ...view.nodes);
      view.start();
      tab.fresh = false;
      return;
    }
    if (p.binary) {
      pane.replaceChildren(bar, el("p", { class: "cx-side-empty" }, `Binary file (${Math.round((p.size || 0) / 1024)} KB) — cannot preview as text.`));
      return;
    }
    if (rendered) {
      const scroller = el("div", { class: "cx-prev-body cx-doc-scroll" }, rendered.doc);
      scroller._path = p.path;
      pane.replaceChildren(bar, scroller);
      if (!tab.fresh) scroller.scrollTop = tab.top || 0;
      tab.fresh = false;
      requestAnimationFrame(() => findAgain("preview"));
      if (C.pendingHash) { const hash = C.pendingHash; C.pendingHash = ""; requestAnimationFrame(() => scrollToHeading(hash)); }
      return;
    }
    const body = el("div", { class: "cx-prev-body" });
    body._path = p.path;
    const sel = C.lineSel && C.lineSel.path === p.path ? C.lineSel : null;
    const fill = previewLines(body, p, sel, tab.fresh ? 0 : Math.floor((tab.top || 0) / PREVIEW_ROW_PX) + 1);
    const note = p.truncated
      ? el("div", { class: "cx-prev-note" },
        el("span", {}, `This file is too big to show whole: the first 5 MB of ${((p.size || 0) / 1048576).toFixed(1)} MB.`),
        away() ? null : el("button", { class: "btn small", type: "button", onclick: () => openEditor(C.chat.folder, p.path, p.focus || 1) }, icon("code", "small"), "Open in editor"))
      : null;
    const mention = el("div", { class: "cx-prev-mention", hidden: true });
    mention._path = p.path;
    pane.replaceChildren(bar, body, note, mention);
    drawLinePick();
    if (tab.fresh && fill.focusRow) {  // a line asked for: there
      const block = p.focusEnd && p.focusEnd > p.focus;  // a block: from its first line, as much as fits
      fill.focusRow.scrollIntoView({ block: block ? "start" : "center" });
    } else {
      body.scrollTop = tab.top || 0;  // where you were in this tab
    }
    tab.top = body.scrollTop;
    tab.fresh = false;
  }

  /* The whole file in Preview (story 302): in blocks of PREVIEW_BLOCK lines that keep their
     height until they're drawn, so any line can be scrolled to at once. The block with the line
     asked for is drawn first, the others on idle frames, nearest first. Find runs again once
     every line is in. */
  const PREVIEW_BLOCK = 500;
  const PREVIEW_ROW_PX = 18.6;  // 12px × 1.55, as .cx-prev-body sets it
  const idle = (fn) => (window.requestIdleCallback ? window.requestIdleCallback(fn, { timeout: 200 }) : setTimeout(fn, 16));
  function previewLines(body, p, sel, at = 0) {
    const lines = p.lines || [];
    const first = p.start || 1;
    const rows = new Array(lines.length);
    body._rows = rows;
    body._first = first;
    const blocks = [];
    for (let at = 0; at < lines.length; at += PREVIEW_BLOCK) {
      const n = Math.min(PREVIEW_BLOCK, lines.length - at);
      const node = el("div", { class: "cx-prev-block", style: `min-height: ${(n * PREVIEW_ROW_PX).toFixed(1)}px` });
      blocks.push({ node, at, n, done: false });
      body.append(node);
    }
    const fillBlock = (b) => {
      if (b.done) return;
      b.done = true;
      const frag = document.createDocumentFragment();
      for (let i = b.at; i < b.at + b.n; i += 1) {
        const no = first + i;
        const isFocus = p.focus && no >= p.focus && no <= (p.focusEnd || p.focus);
        const picked = sel && no >= sel.from && no <= sel.to;
        const row = el("div", { class: `cx-prev-row${isFocus ? " focus" : ""}${picked ? " sel" : ""}` },
          el("span", { class: "n", title: "Click to pick this line, Shift+click for a range", onclick: (e) => pickLine(e, no) }, String(no)),
          el("span", {}, highlight(lines[i] || " ", p.lang || "")));
        rows[i] = row;
        frag.append(row);
      }
      b.node.append(frag);
      b.node.style.minHeight = "";
    };
    const focusAt = Math.min(lines.length - 1, Math.max(0, (at || p.focus || first) - first));  // `at`: where the tab was
    const firstBlock = blocks[Math.floor(focusAt / PREVIEW_BLOCK)];
    if (firstBlock) fillBlock(firstBlock);
    const order = blocks.slice().sort((a, b) => Math.abs(a.at - focusAt) - Math.abs(b.at - focusAt));
    const next = () => {
      if (!body.isConnected) return;  // drawn again since, or closed
      const b = order.find((x) => !x.done);
      if (!b) { findAgain("preview"); return; }
      fillBlock(b);
      idle(next);
    };
    if (blocks.every((b) => b.done)) requestAnimationFrame(() => findAgain("preview"));
    else idle(next);
    return { focusRow: p.focus ? rows[Math.max(0, p.focus - first)] || null : null };
  }

  /* The picked lines: their rows marked in place (never the whole file drawn again), and the
     "Mention in chat" bar. */
  function markPicked(old, now) {
    const touch = (range, on) => {
      if (!range) return;
      $$("#cx-pane-preview .cx-prev-body").filter((body) => body._rows && body._path === range.path).forEach((body) => {
        for (let no = range.from; no <= range.to; no += 1) {
          const row = body._rows[no - body._first];
          if (row) row.classList.toggle("sel", on);
        }
      });
    };
    touch(old, false);
    touch(now, true);
  }

  function drawLinePick() {
    $$("#cx-pane-preview .cx-prev-mention").forEach((bar) => {
      const sel = C.lineSel && C.lineSel.path === bar._path ? C.lineSel : null;
      bar.hidden = !sel;
      if (!sel) { bar.replaceChildren(); return; }
      bar.replaceChildren(
        el("span", {}, sel.from === sel.to ? `Line ${sel.from}` : `Lines ${sel.from}–${sel.to}`),
        el("button", { class: "btn small primary", type: "button", title: "These lines go in your message, with room to write below them", onclick: addLines }, "Add to message"),
        el("button", { class: "btn small", type: "button", title: "Only their place: @file:lines", onclick: mentionLines }, "Mention in chat"),
        el("button", { class: "cx-icon-btn", type: "button", title: "Clear", onclick: () => setLinePick(null) }, icon("x", "small")));
    });
  }

  function setLinePick(sel) {
    const old = C.lineSel;
    C.lineSel = sel;
    markPicked(old, sel);
    drawLinePick();
  }

  function drawRepoTree() {
    const box = $("#cx-changes-repos");
    if (!box) return;
    const repos = C.repos || [];
    const show = repos.length > 1 || (repos.length === 1 && !!repos[0].rel);
    box.hidden = !show;
    if (!show) { box.replaceChildren(); return; }

    // Build a nested folder tree from relative repo paths (e.g. "apps/web", "apps/api").
    const rootNode = { kind: "dir", path: "", name: "", children: new Map(), repo: null, changed: 0 };
    for (const r of repos) {
      if (!r.rel) {
        rootNode.repo = r;
        continue;
      }
      const parts = r.rel.split("/").filter(Boolean);
      let cur = rootNode;
      let acc = "";
      parts.forEach((part, idx) => {
        acc = acc ? `${acc}/${part}` : part;
        const isLeaf = idx === parts.length - 1;
        let child = cur.children.get(part);
        if (!child) {
          child = { kind: isLeaf ? "repo" : "dir", path: acc, name: part, children: new Map(), repo: null, changed: 0 };
          cur.children.set(part, child);
        }
        if (isLeaf) {
          child.kind = "repo";
          child.repo = r;
        }
        cur = child;
      });
    }
    const tally = (node) => {
      let total = node.repo ? Number(node.repo.changed || 0) : 0;
      for (const child of node.children.values()) total += tally(child);
      node.changed = total;
      return total;
    };
    tally(rootNode);

    const frag = document.createDocumentFragment();
    const repoRow = (r, depth) => {
      const on = (C.activeRepo || "") === (r.rel || "");
      const changed = Number(r.changed || 0);
      return el("button", {
        class: `cx-repo-row${on ? " on" : ""}`,
        type: "button",
        style: `padding-left:${8 + depth * 14}px`,
        title: r.rel ? `${r.rel} (${r.branch})` : `${r.name} (${r.branch})`,
        onclick: () => loadChanges(r.rel),
      },
      icon("folder", "small"),
      el("span", { class: "cx-repo-name" }, r.name),
      el("span", { class: "cx-repo-branch mono" }, r.branch),
      el("span", { class: `cx-repo-count${changed ? " warn" : ""}` }, String(changed)));
    };

    const walk = (node, depth) => {
      const sorted = [...node.children.values()].sort((a, b) => {
        if ((a.kind === "dir") !== (b.kind === "dir")) return a.kind === "dir" ? -1 : 1;
        return a.name.localeCompare(b.name);
      });
      for (const child of sorted) {
        if (child.repo && !child.children.size) {
          frag.append(repoRow(child.repo, depth));
          continue;
        }
        const open = !C.repoTreeClosed.has(child.path);
        const dirRow = el("button", {
          class: `cx-repo-dir${open ? " open" : ""}`,
          type: "button",
          style: `padding-left:${6 + depth * 14}px`,
          onclick: () => {
            if (C.repoTreeClosed.has(child.path)) C.repoTreeClosed.delete(child.path);
            else C.repoTreeClosed.add(child.path);
            drawRepoTree();
          },
        },
        icon("chev", "small cx-tree-chev"),
        icon("folder", "small"),
        el("span", { class: "cx-repo-name" }, child.name),
        child.changed ? el("span", { class: "cx-repo-count warn" }, String(child.changed)) : null);
        frag.append(dirRow);
        if (open) {
          if (child.repo) frag.append(repoRow(child.repo, depth + 1));
          walk(child, depth + 1);
        }
      }
    };

    if (rootNode.repo) frag.append(repoRow(rootNode.repo, 0));
    walk(rootNode, 0);

    const active = repos.find((r) => (r.rel || "") === (C.activeRepo || ""));
    const head = el("button", {
      class: `cx-repo-head${C.reposCollapsed ? "" : " open"}`,
      type: "button",
      onclick: () => { C.reposCollapsed = !C.reposCollapsed; drawRepoTree(); },
    },
    icon("chev", "small cx-tree-chev"),
    el("b", {}, `Repositories (${repos.length})`),
    active ? el("span", { class: "cx-repo-active mono" }, active.rel || active.name) : null);

    const body = el("div", { class: "cx-repo-list", hidden: C.reposCollapsed }, frag);
    box.replaceChildren(head, body);
  }

  /* ---------- source control: the Changes tab (story 238) ---------- */

  /* The border between the file list and the diff: dragged, kept. */
  function diffSplitter() {
    const handle = $("#cx-split-diff");
    const list = $("#cx-changes-list");
    if (!handle || !list || handle.dataset.ready) return;
    handle.dataset.ready = "1";
    const saved = Number(localStorage.getItem("abdoh.codoh.listH")) || 0;
    if (saved) list.style.maxHeight = `${saved}px`;
    Split.attach(handle, {
      axis: "y", grows: 1, label: "Resize the file list",
      get: () => list.getBoundingClientRect().height,
      set: (px) => { list.style.maxHeight = `${px}px`; list.style.height = `${px}px`; },
      done: (px) => localStorage.setItem("abdoh.codoh.listH", String(Math.round(px))),
      min: 80, max: () => Math.max(120, (list.parentElement ? list.parentElement.getBoundingClientRect().height : 600) - 160),
      reset: () => { list.style.maxHeight = ""; list.style.height = ""; localStorage.removeItem("abdoh.codoh.listH"); },
    });
  }

  async function loadChanges(repo = null) {
    if (!C.chat) return;
    const list = $("#cx-changes-list"), { folder } = C.chat;
    if (C.changesFolder !== folder) {
      C.changesFolder = folder;
      C.repos = [];
      C.activeRepo = "";
      C.repoTreeClosed.clear();
      C.reposCollapsed = false;
      C.scmSel = null;
      Find.clear("changes");
    }
    if (repo !== null) C.activeRepo = String(repo || "");
    const asked = C.activeRepo, status = gitDo("status", {}, true);  // at the same time: it's most often this one
    const result = await call("codoh_changes", folder, asked);
    if (!result || !list || !C.chat || C.chat.folder !== folder) return;
    if (Array.isArray(result.repos)) C.repos = result.repos;
    if (typeof result.active_repo === "string") C.activeRepo = result.active_repo;
    drawRepoTree();
    window.CodohWorkbench.changes(result.ok ? folder : "", C.activeRepo || "");
    if (!result.ok) {
      $("#cx-scm").replaceChildren();
      list.replaceChildren(el("p", { class: "cx-side-empty" }, result.error));
      $("#cx-changes-diff").replaceChildren();
      return;
    }
    await (C.activeRepo === asked ? loadScm(status) : loadScm());
  }

  async function gitDo(op, args = {}, quiet = false) {
    if (!C.chat) return null;
    const result = await call("codoh_git", C.chat.folder, C.activeRepo || "", op, args);
    if (result && result.busy) {
      const go = await confirmBox("A chat is working in this folder right now. Do this anyway?", "Do it anyway", true);
      return go ? gitDo(op, { ...args, force_busy: true }, quiet) : null;
    }
    if (result && !result.ok && !quiet) gitTrouble(result, op, args);
    return result;
  }

  /* git said no: its words, and the next step (some with a button). */
  function gitTrouble(result, op, args) {
    const words = String(result.error || "git said no.").trim();
    const short = words.split("\n").filter(Boolean).slice(-3).join("\n");
    if (result.code === "dirty" && op === "pull") {
      const dialog = openModal({ title: "Pull can't start", body: el("div", { class: "cx-git-why" },
        el("p", {}, "Your changes touch files the pull changes too."), el("pre", {}, short)),
      actions: [el("div", { class: "spacer" }), el("button", { class: "btn", onclick: () => dialog.close() }, "Cancel"),
        el("button", { class: "btn primary", onclick: async () => { dialog.close(); const r = await gitDo("stash_pull"); if (r && r.ok) { toast("Pulled, and your changes are back."); loadScm(); } } },
          "Stash, pull, then put my changes back")] });
      return;
    }
    if (result.code === "unmerged" && op === "delete_branch") {
      confirmBox(`${args.name} has commits no other branch has. Delete it anyway? They'd be lost.`, "Delete anyway", true)
        .then((yes) => yes && gitDo("delete_branch", { ...args, force: true }).then((r) => { if (r && r.ok) { toast(`Deleted ${args.name}.`); loadScm(); } }));
      return;
    }
    if (result.code === "behind" && op === "push") {
      const dialog = openModal({ title: "Push was refused", body: el("div", { class: "cx-git-why" },
        el("p", {}, "The remote has commits you don't have yet."), el("pre", {}, short)),
      actions: [el("div", { class: "spacer" }), el("button", { class: "btn", onclick: () => dialog.close() }, "Cancel"),
        el("button", { class: "btn primary", onclick: async () => { dialog.close(); const r = await gitDo("pull"); if (r && r.ok) { const p = await gitDo("push"); if (p && p.ok) toast("Pulled, then pushed."); } loadScm(); } }, "Pull, then push")] });
      return;
    }
    const node = el("div", { class: "toast bad cx-toast-git" }, el("b", {}, short.length > 220 ? `${short.slice(0, 220)}…` : short),
      result.hint ? el("div", {}, result.hint) : null);
    $("#toasts").append(node);
    setTimeout(() => node.remove(), 7000);
  }

  /* A toast with one button (Undo). */
  function actionToast(text, label, run) {
    const node = el("div", { class: "toast cx-toast-act" }, el("span", {}, text),
      el("button", { type: "button", onclick: () => { node.remove(); run(); } }, label));
    $("#toasts").append(node);
    setTimeout(() => node.remove(), 9000);
  }

  async function loadScm(asked = gitDo("status", {}, true)) {
    const { folder } = C.chat || {}, repo = C.activeRepo;
    const result = await asked;
    if (!C.chat || C.chat.folder !== folder || C.activeRepo !== repo) return;  // you're elsewhere by now
    const box = $("#cx-scm");
    const list = $("#cx-changes-list");
    if (!box || !list) return;
    if (!result || !result.ok) {
      box.replaceChildren();
      list.replaceChildren(el("p", { class: "cx-side-empty" }, (result && result.error) || "Couldn't read git."));
      return;
    }
    C.scm = result;
    const git = C.git[C.chat.folder] || {};
    if (!C.activeRepo) {
      C.git[C.chat.folder] = { ...git, branch: result.branch, changed: result.changed, ahead: result.ahead, behind: result.behind };
      drawGitChips(C.git[C.chat.folder]);
    }
    const row = C.changesFolder === folder && C.repos.find((r) => (r.rel || "") === (repo || ""));
    if (row && (row.changed !== result.changed || row.branch !== result.branch)) {
      Object.assign(row, { changed: result.changed, branch: result.branch });
      drawRepoTree();
      if (repo && git.repos) {  // the folder's own number is all of theirs
        C.git[folder] = { ...git, each: C.repos, changed: C.repos.reduce((sum, r) => sum + Number(r.changed || 0), 0) };
        drawGitChips(C.git[folder]);
      }
    }
    drawScm();
  }

  /* The numbers of the repositories inside this one again (a folder of several has them in
     folderGit): an agent or a terminal may work in one that isn't open. */
  async function recount(folder) {
    if (!C.changesOpen || C.inspectorTab !== "changes" || C.repos.length < 2 || (C.git[folder] || {}).each) return;
    const result = await call("codoh_changes", folder, C.activeRepo);
    if (result && Array.isArray(result.repos) && C.chat && C.chat.folder === folder) showRepos(folder, result.repos);
  }

  /* The field over the changed files (from 8 on). The buttons for all of a group are away while
     you search: they'd also take the files that don't show. */
  function changesSearch() {
    const list = $("#cx-changes-list"), { staged, unstaged, untracked, conflicts } = C.scm;
    const files = staged.length + unstaged.length + untracked.length + conflicts.length;  // folded ones too
    Find.box("changes", { label: "Search changed files", least: files < 8 ? Infinity : 0, rows: () => [...list.querySelectorAll(".cx-scm-file:not(.cx-scm-stash)")],
      groups: () => [...list.querySelectorAll(".cx-scm-group")], place: (node) => list.before(node),
      drawn: (typed) => {
        const was = C.scmLooking;
        C.scmLooking = Boolean(typed);
        list.classList.toggle("looking", C.scmLooking);
        if (C.scmLooking !== Boolean(was) && C.scmClosed && C.scmClosed.size) queueMicrotask(drawScm);  // a folded group opens
      } });
  }

  function drawScm() {
    const st = C.scm;
    const box = $("#cx-scm");
    const list = $("#cx-changes-list");
    if (!st || !box || !list) return;
    const canPush = st.ahead > 0 || (!st.upstream && st.has_commits && st.remotes.length && !st.detached);
    const sync = (label, ic, title, op, primary = false, badge = "") => el("button", {
      class: `cx-scm-btn cx-scm-${op}${primary ? " primary" : ""}`, type: "button", title, onclick: (e) => syncOp(op, e.currentTarget),
    }, icon(ic, "small"), label, badge ? el("span", { class: "cx-ab" }, badge) : null);
    const head = el("div", { class: "cx-scm-head" },
      el("button", { class: "cx-scm-branch", type: "button", title: "Switch or create a branch", onclick: (e) => branchMenu(e.currentTarget) },
        icon("branch", "small"), el("b", {}, st.branch || "—"), icon("down", "small")),
      st.upstream ? el("span", { class: "cx-scm-up", title: `Tracks ${st.upstream}` }, `↑${st.ahead} ↓${st.behind}`) : el("span", { class: "cx-scm-up muted" }, st.remotes.length ? "not published" : "no remote"),
      el("span", { class: "spacer" }),
      st.remotes.length ? sync("Fetch", "refresh", "Fetch from the remote (git fetch --all --prune)", "fetch") : null,
      st.upstream ? sync("Pull", "down", "Pull (as this repository is set up to)", "pull", st.behind > 0 && !st.ahead, st.behind ? `${st.behind}` : "") : null,
      st.remotes.length ? sync(st.upstream ? "Push" : "Publish", "send", st.upstream ? "Push your commits" : `Publish ${st.branch} to the remote`, "push", canPush, st.ahead ? `${st.ahead}` : "") : null);
    const banner = st.state ? el("div", { class: "cx-scm-banner" },
      icon("warn", "small"), el("span", {}, `A ${st.state} is in progress${st.conflicts.length ? `: ${plural(st.conflicts.length, "file")} still in conflict` : ": ready to finish"}.`),
      el("button", { class: "btn small", type: "button", disabled: st.conflicts.length > 0, onclick: async () => { const r = await gitDo("continue"); if (r && r.ok) { toast("Done."); loadScm(); } } }, "Continue"),
      el("button", { class: "btn small", type: "button", onclick: async () => { if (await confirmBox(`Abort the ${st.state}? Your files go back to how they were before it.`, "Abort", true)) { const r = await gitDo("abort", { force_busy: false }); if (r && r.ok) loadScm(); } } }, "Abort")) : null;
    // the message box is never drawn again: you may be writing in it
    const place = commitPlace(), draft = commitDrafts.get(place) || "";
    let form = box.querySelector(".cx-commit");
    if (!form || form.dataset.place !== place) {
      const msg = el("textarea", { id: "cx-commit-msg", rows: 2, "aria-label": "Commit message" });
      msg.addEventListener("input", () => commitDrafts.set(place, msg.value));
      msg.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); commitNow({ all: !(C.scm && C.scm.staged.length) }); } });
      const ai = el("button", { class: "cx-icon-btn cx-commit-ai", type: "button", title: "Write the message with AI (from the staged changes, in this repo's style)", onclick: (e) => aiMessage(e.currentTarget) }, icon("sparkle", "small"));
      form = el("div", { class: "cx-commit", "data-place": place }, el("div", { class: "cx-commit-box" }, msg, ai), el("div", { class: "cx-commit-row" }));
      box.replaceChildren(form);
    }
    const msg = form.querySelector("textarea");
    if (!form.querySelector(".busy")) msg.placeholder = `Message (Ctrl+Enter to commit on ${st.branch || "this branch"})`;
    if (msg.value !== draft) { msg.value = draft; msg.style.height = ""; }
    const nothingStaged = !st.staged.length;
    const anything = st.staged.length || st.unstaged.length || st.untracked.length;
    const commitBtn = el("button", { class: "btn primary small cx-commit-btn", type: "button", disabled: !anything && !st.state,
      title: nothingStaged ? "Nothing is staged: commits every change" : "Commit what's staged",
      onclick: () => commitNow({ all: nothingStaged }) }, icon("check", "small"), nothingStaged && anything ? "Commit all" : "Commit");
    const more = el("button", { class: "btn small cx-commit-more", type: "button", title: "More ways to commit", onclick: (e) => popover(e.currentTarget, [{ options: [
      { label: "Commit & Push", icon: "send", run: () => commitNow({ all: nothingStaged, push: true }), disabled: !st.remotes.length },
      { label: "Commit all", icon: "check", run: () => commitNow({ all: true }) },
      { label: "Amend the last commit", icon: "pencil", line: "Adds what's staged to it; an empty message keeps its message", run: () => commitNow({ amend: true }) },
      { label: "Stash all changes", icon: "box", run: stashNow },
    ] }], "down") }, icon("down", "small"));
    form.querySelector(".cx-commit-row").replaceChildren(commitBtn, more);
    for (const old of [...box.children]) if (old !== form) old.remove();
    form.before(head, ...(banner ? [banner] : []));

    // the files, in groups
    const groupsOut = [];
    const group = (key, title, files, actions, staged) => {
      if (!files.length) return;
      const closed = (C.scmClosed || (C.scmClosed = new Set())).has(key) && !Find.typed("changes");
      groupsOut.push(el("div", { class: `cx-scm-group${closed ? " closed" : ""}` },
        el("div", { class: "cx-scm-ghead", onclick: () => { closed ? C.scmClosed.delete(key) : C.scmClosed.add(key); drawScm(); } },
          icon("chev", "small cx-tree-chev"), el("b", {}, title), el("span", { class: "cx-scm-count" }, String(files.length)),
          el("span", { class: "spacer" }), ...actions.map((a) => el("button", { class: "cx-icon-btn", type: "button", title: a.title, onclick: (e) => { e.stopPropagation(); a.run(); } }, icon(a.icon, "small")))),
        closed ? null : el("div", { class: "cx-scm-files" }, files.map((f) => fileRow(f, staged, key)))));
    };
    group("conflicts", "Merge conflicts", st.conflicts, [], false);
    group("staged", "Staged", st.staged, [{ icon: "minus", title: "Unstage all", run: () => scmOp("unstage", { all: true }) }], true);
    const changed = [...st.unstaged, ...st.untracked];
    group("changes", "Changes", changed, [
      { icon: "undo", title: "Discard all changes…", run: () => discardNow(changed.map((f) => f.path), true) },
      { icon: "plus", title: "Stage all", run: () => scmOp("stage", { all: true }) }], false);
    if (st.stashes.length) {
      const closed = !C.scmStashOpen;
      groupsOut.push(el("div", { class: `cx-scm-group${closed ? " closed" : ""}` },
        el("div", { class: "cx-scm-ghead", onclick: () => { C.scmStashOpen = !C.scmStashOpen; drawScm(); } },
          icon("chev", "small cx-tree-chev"), el("b", {}, "Stashes"), el("span", { class: "cx-scm-count" }, String(st.stashes.length))),
        closed ? null : el("div", { class: "cx-scm-files" }, st.stashes.map((sh, i) => el("div", { class: "cx-scm-file cx-scm-stash" },
          icon("box", "small"), el("span", { class: "cx-scm-name", title: sh.message }, sh.message.replace(/^On [^:]+: /, "").replace(/^WIP on [^:]+: /, "")),
          el("small", { class: "cx-scm-dir" }, ago(sh.time)),
          el("span", { class: "cx-scm-acts" },
            el("button", { class: "cx-icon-btn", type: "button", title: "Apply and keep it", onclick: () => scmOp("stash_apply", { index: i }) }, icon("copy", "small")),
            el("button", { class: "cx-icon-btn", type: "button", title: "Pop: apply and drop it", onclick: () => scmOp("stash_pop", { index: i }) }, icon("undo", "small")),
            el("button", { class: "cx-icon-btn", type: "button", title: "Drop it…", onclick: async () => { if (await confirmBox(`Drop the stash “${sh.message}”? It's gone after that.`, "Drop", true)) scmOp("stash_drop", { index: i }); } }, icon("x", "small"))))))));
    }
    if (!groupsOut.length) {
      list.replaceChildren(el("p", { class: "cx-side-empty" }, C.activeRepo ? `Nothing changed in ${C.activeRepo} since the last commit.` : "Nothing changed since the last commit."));
      $("#cx-changes-diff").replaceChildren();
      Find.clear("changes");
      changesSearch();
      return;
    }
    list.replaceChildren(...groupsOut);
    changesSearch();
    const all = [...st.conflicts.map((f) => [f, false]), ...st.staged.map((f) => [f, true]), ...changed.map((f) => [f, false])];
    const sel = C.scmSel && all.find(([f, staged]) => f.path === C.scmSel.path && staged === C.scmSel.staged);
    const pick = sel || all[0];
    if (pick) showDiff(pick[0], pick[1]);
  }

  function fileRow(f, staged, group) {
    const cut = f.path.lastIndexOf("/");
    const name = f.path.slice(cut + 1);
    const dir = cut > 0 ? f.path.slice(0, cut) : "";
    const on = C.scmSel && C.scmSel.path === f.path && C.scmSel.staged === staged;
    const full = repoPath(f.path, C.scm);
    const acts = [el("button", { class: "cx-icon-btn", type: "button", title: "Open the file", onclick: (e) => { e.stopPropagation(); openFilePreview(full, 1); } }, icon("file", "small"))];
    if (group === "conflicts") {
      if (!away()) acts.push(el("button", { class: "cx-icon-btn", type: "button", title: "Open in VS Code", onclick: (e) => { e.stopPropagation(); openEditor(C.chat.folder, full, 1); } }, icon("code", "small")),
        el("button", { class: "cx-icon-btn", type: "button", title: "Ask Codoh to resolve it", onclick: (e) => { e.stopPropagation(); send(`Resolve the merge conflict in @${full}: keep both sides' intent, remove the conflict markers, and check it still builds.`); } }, icon("sparkle", "small")),
        el("button", { class: "cx-icon-btn", type: "button", title: "Mark resolved (stage it)", onclick: (e) => { e.stopPropagation(); scmOp("stage", { paths: [f.path] }); } }, icon("check", "small")));
    } else if (staged) {
      acts.push(el("button", { class: "cx-icon-btn", type: "button", title: "Unstage", onclick: (e) => { e.stopPropagation(); scmOp("unstage", { paths: [f.path] }); } }, icon("minus", "small")));
    } else {
      acts.push(el("button", { class: "cx-icon-btn", type: "button", title: "Discard changes…", onclick: (e) => { e.stopPropagation(); discardNow([f.path]); } }, icon("undo", "small")),
        el("button", { class: "cx-icon-btn", type: "button", title: "Stage", onclick: (e) => { e.stopPropagation(); scmOp("stage", { paths: [f.path] }); } }, icon("plus", "small")));
    }
    const row = el("div", { class: `cx-scm-file${on ? " on" : ""}`, role: "button", tabindex: "0", draggable: "true",
      onclick: () => showDiff(f, staged), ondragstart: (e) => dragPath(e, full),
      oncontextmenu: (e) => { e.preventDefault(); fileMenu(e, f, staged, group, full); } },
    el("span", { class: `cx-state ${f.state}`, title: f.state }, f.state === "new" ? "U" : f.state === "conflict" ? "!" : f.code),
    el("span", { class: "cx-scm-name", title: f.path }, name),
    dir ? el("small", { class: "cx-scm-dir", title: dir }, dir) : null,
    el("span", { class: "spacer" }),
    f.added || f.removed ? plusMinus(f.added, f.removed) : null,
    el("span", { class: "cx-scm-acts" }, acts));
    return row;
  }

  function fileMenu(e, f, staged, group, full) {
    C.nextMenu = "file"; C.nextMenuAt = Date.now();  // its name, for mods (story 325)
    const anchor = el("span", { style: `position:fixed;left:${e.clientX}px;top:${e.clientY}px;width:1px;height:1px` });
    document.body.append(anchor);
    popover(anchor, [{ options: [
      { label: "Open", icon: "file", run: () => openFilePreview(full, 1) },
      away() ? null : { label: "Open in VS Code", icon: "code", run: () => openEditor(C.chat.folder, full, 1) },
      { label: "Point at it in the message (@)", icon: "sparkle", run: () => insertMention(MN.token(full)) },
      staged ? { label: "Unstage", icon: "minus", run: () => scmOp("unstage", { paths: [f.path] }) }
        : { label: group === "conflicts" ? "Mark resolved" : "Stage", icon: "plus", run: () => scmOp("stage", { paths: [f.path] }) },
      ...(staged || group === "conflicts" ? [] : [{ label: "Discard changes…", icon: "undo", danger: true, run: () => discardNow([f.path]) }]),
    ] }], "down");
    setTimeout(() => anchor.remove(), 0);
  }

  async function scmOp(op, args) {
    const r = await gitDo(op, args);
    if (r && r.ok) await loadScm();
    return r;
  }

  async function syncOp(op, button) {
    button.disabled = true;
    button.classList.add("busy");
    const r = await gitDo(op);
    button.disabled = false;
    button.classList.remove("busy");
    if (r && r.ok) {
      toast(op === "push" ? (r.published ? `Published ${r.branch}.` : "Pushed.") : op === "pull" ? "Pulled." : "Fetched.");
    }
    loadScm();
  }

  async function discardNow(paths, all = false) {
    const n = paths.length;
    const text = all ? `Discard all ${plural(n, "change")}? New files are deleted. You can undo it right after.`
      : `Discard the changes to ${paths[0].split("/").pop()}?${n > 1 ? ` (and ${n - 1} more)` : ""} You can undo it right after.`;
    if (!(await confirmBox(text, "Discard", true))) return;
    const r = await gitDo("discard", all ? { all: true } : { paths });
    if (!r || !r.ok) return;
    await loadScm();
    if (r.count && r.undo) {
      actionToast(`Discarded ${plural(r.count, "file")}.`, "Undo", async () => {
        const back = await gitDo("undo_discard", { key: r.undo });
        if (back && back.ok) { toast("Put back."); loadScm(); }
      });
    }
  }

  /* The commit message being written, for each project (and each repository in it). */
  const commitDrafts = new Map();
  const commitPlace = () => `${(C.chat || {}).folder || ""}|${C.activeRepo || ""}`;

  async function commitNow({ all = false, amend = false, push = false }) {
    const box = $("#cx-commit-msg"), place = commitPlace();
    const message = box ? box.value.trim() : "";
    if (!message && !amend) { toast("Write a commit message first (or ✨ to generate one).", true); if (box) box.focus(); return; }
    const r = await gitDo("commit", { message, all, amend });
    if (!r || !r.ok) return;
    commitDrafts.delete(place);
    toast(`Committed ${r.commit}: ${r.subject}`);
    if (push) {
      const p = await gitDo("push");
      if (p && p.ok) toast(p.published ? `Published ${p.branch}.` : "Pushed.");
    }
    loadScm();
  }

  async function aiMessage(button) {
    button.disabled = true;
    button.classList.add("busy");
    const place = commitPlace(), asked = $("#cx-commit-msg");
    if (asked) asked.placeholder = "Codoh is writing the message…";
    const r = await call("codoh_git", C.chat.folder, C.activeRepo || "", "ai_message", {});
    button.disabled = false;
    button.classList.remove("busy");
    if (!r || !r.ok) { toast((r && r.error) || "Couldn't write it.", true); if (asked) asked.placeholder = "Message"; return; }
    commitDrafts.set(place, r.message);
    const box = $("#cx-commit-msg");
    if (box && place === commitPlace()) {
      box.placeholder = "Message";
      box.value = r.message;
      box.style.height = `${Math.min(box.scrollHeight + 4, 160)}px`;
      box.focus(); box.classList.add("cx-name-in");
    }
  }

  async function stashNow() {
    const name = await askText("Stash all changes", "A name for it (optional)", "");
    if (name === null) return;
    const r = await scmOp("stash", { message: name });
    if (r && r.ok) toast("Stashed. Find it under Stashes.");
  }

  function askText(title, placeholder, value) {
    return new Promise((resolve) => {
      const input = el("input", { class: "input", type: "text", placeholder, value });
      let done = false;
      const finish = (v) => { if (!done) { done = true; resolve(v); dialog.close(); } };
      input.addEventListener("keydown", (e) => { if (e.key === "Enter") finish(input.value.trim()); });
      const dialog = openModal({ title, body: input,
        actions: [el("div", { class: "spacer" }), el("button", { class: "btn", onclick: () => finish(null) }, "Cancel"),
          el("button", { class: "btn primary", onclick: () => finish(input.value.trim()) }, "OK")],
        onClose: () => { if (!done) { done = true; resolve(null); } } });
    });
  }

  /* The branch button: switch (local, or a remote one tracked), create from here, delete. */
  async function branchMenu(anchor) {
    C.nextMenu = "branch"; C.nextMenuAt = Date.now();  // its name, for mods (story 325)
    const r = await gitDo("branches", {}, true);
    if (!r || !r.ok) return;
    const local = r.local.map((b) => ({
      label: b.name, icon: "branch", selected: b.current, line: [b.subject && b.subject.slice(0, 48), b.time && ago(b.time)].filter(Boolean).join(" · "),
      run: async () => { if (b.current) return; const s = await scmOp("switch", { name: b.name }); if (s && s.ok) toast(`On ${b.name} now.`); },
    }));
    const remote = r.remote.filter((b) => !b.tracked).slice(0, 300).map((b) => ({
      label: b.name, icon: "branch", line: "a remote branch: switch to a local copy",
      run: async () => { const s = await scmOp("switch", { name: b.name }); if (s && s.ok) toast(`On ${s.branch} now (tracks ${b.name}).`); },
    }));
    const others = r.local.filter((b) => !b.current);
    popover(anchor, [
      { options: [{ label: "New branch from here…", icon: "plus", run: async () => {
        const name = await askText("New branch", "feature/my-change", "");
        if (!name) return;
        const s = await scmOp("create_branch", { name });
        if (s && s.ok) toast(`On ${s.branch} now.`);
      } }] },
      { title: "Branches", options: local },
      ...(remote.length ? [{ title: "Remote", options: remote }] : []),
      ...(others.length ? [{ title: "Delete", options: others.slice(0, 8).map((b) => ({ label: b.name, icon: "x", danger: true, run: async () => {
        if (!(await confirmBox(`Delete the branch ${b.name}?`, "Delete", true))) return;
        const d = await scmOp("delete_branch", { name: b.name });
        if (d && d.ok) toast(`Deleted ${b.name}.`);
      } })) }] : []),
    ], "down");
    const { menu } = C.menu, rows = (title) => {
      const all = [...menu.children], from = all.findIndex((n) => n.matches(".cx-menu-title") && n.textContent === title);
      const next = all.findIndex((n, i) => i > from && n.matches(".cx-menu-title"));
      return from < 0 ? [] : all.slice(from + 1, next < 0 ? undefined : next);
    };
    const mine = rows("Branches"), theirs = rows("Remote"), rest = theirs.splice(12), titles = [...menu.querySelectorAll(".cx-menu-title")];
    for (const n of rest) n.hidden = true;  // shown when they're searched for
    Find.clear("branches");
    const box = Find.box("branches", { label: "Search branches", least: 10, rows: () => [...mine, ...theirs], more: () => rest, place: (node) => menu.prepend(node),
      drawn: (typed) => {  // while you search: only the branches to switch to
        const fits = { Branches: mine.some((n) => !n.hidden), Remote: [...theirs, ...rest].some((n) => !n.hidden) };
        for (const t of titles) t.hidden = Boolean(typed) && !fits[t.textContent];
        for (const n of rows("Delete")) n.hidden = Boolean(typed);
      } });
    const field = box.querySelector("input");
    field.onkeydown = (e) => { if (e.key === "Enter" && field.value.trim()) { const first = [...mine, ...theirs, ...rest].find((n) => !n.hidden); if (first) first.click(); } };
    if (!box.hidden) field.focus();
  }

  /* The header's branch chip: the History tab, the commit graph (story 239). */
  function branchChip() {
    openInspector("history");
  }

  /* ---------- History: the commit graph (story 239) ---------- */

  const GG = window.GitGraph;

  async function loadHistory(fresh = false) {
    if (!C.chat) return;
    const key = `${C.chat.folder}|${C.activeRepo || ""}`;
    if (fresh || !C.hist || C.hist.key !== key) {
      C.hist = { key, commits: [], width: 1, more: true, loading: false, all: C.hist ? C.hist.all : true, search: C.hist ? C.hist.search : "", sel: C.hist && C.hist.key === key ? C.hist.sel : "" };
      histBar();
      histSplitter();
      const list = $("#cx-hist-list");
      if (list && !list.dataset.ready) {
        list.dataset.ready = "1";
        list.addEventListener("scroll", () => { drawHistRows(); if (list.scrollTop + list.clientHeight > list.scrollHeight - 400) moreHistory(); }, { passive: true });
      }
    }
    await moreHistory();
  }

  async function moreHistory() {
    const h = C.hist;
    if (!h || h.loading || !h.more) return;
    h.loading = true;
    const r = await gitDo("log", { skip: h.commits.length, limit: 200, all: h.all, search: h.search }, true);
    h.loading = false;
    if (C.hist !== h) return;
    if (!r || !r.ok) {
      const list = $("#cx-hist-list");
      if (list) list.replaceChildren(el("p", { class: "cx-side-empty" }, (r && r.error) || "No history here (is it a git repository?)."));
      h.more = false;
      return;
    }
    h.commits.push(...r.commits);
    h.width = Math.max(h.width, r.width || 1);
    h.more = r.more;
    h.upstream = r.upstream || "";
    drawHistRows(true);
    if (!h.sel && h.commits.length) showCommit(h.commits[0].hash);
  }

  function histBar() {
    const bar = $("#cx-hist-bar");
    if (!bar) return;
    const h = C.hist;
    if (bar.dataset.ready) {  // built: only the switch changes (the search box keeps its focus)
      const [all, current] = bar.querySelectorAll(".cx-seg button");
      all.classList.toggle("on", h.all);
      current.classList.toggle("on", !h.all);
      return;
    }
    bar.dataset.ready = "1";
    const search = el("input", { type: "search", class: "cx-hist-search", placeholder: "Search message, author or hash", value: h.search, "aria-label": "Search commits" });
    search.addEventListener("input", () => {
      clearTimeout(C.histTimer);
      C.histTimer = setTimeout(() => { C.hist.search = search.value.trim(); C.hist.sel = ""; loadHistory(true); }, 260);
    });
    const seg = el("div", { class: "cx-seg" },
      el("button", { type: "button", class: h.all ? "on" : "", title: "Every branch", onclick: () => { C.hist.all = true; C.hist.sel = ""; loadHistory(true); } }, "All branches"),
      el("button", { type: "button", class: h.all ? "" : "on", title: "Only what leads to this branch", onclick: () => { C.hist.all = false; C.hist.sel = ""; loadHistory(true); } }, "Current"));
    bar.replaceChildren(seg, search);
  }

  /* Rows are drawn only where the list is scrolled to (thousands of commits stay fast). */
  function drawHistRows(force = false) {
    const list = $("#cx-hist-list");
    const space = $("#cx-hist-space");
    const h = C.hist;
    if (!list || !space || !h) return;
    const changed = (C.git[C.chat.folder] || {}).changed || 0;
    const top = changed && !h.search ? 1 : 0;  // "Uncommitted changes" first
    const total = h.commits.length + top;
    space.style.height = `${total * GG.ROW}px`;
    const first = Math.max(0, Math.floor(list.scrollTop / GG.ROW) - 10);
    const last = Math.min(total, Math.ceil((list.scrollTop + list.clientHeight) / GG.ROW) + 10);
    if (!force && h.drawn && h.drawn[0] === first && h.drawn[1] === last) return;
    h.drawn = [first, last];
    const gw = GG.width(h.width);
    const rows = [];
    for (let i = first; i < last; i++) {
      if (top && i === 0) {
        rows.push(el("div", { class: "cx-hist-row cx-hist-wip", style: `top:0;height:${GG.ROW}px`, onclick: () => openInspector("changes") },
          svgEl("svg", { width: gw, height: GG.ROW, class: "cx-hist-graph" }, svgEl("circle", { cx: GG.x(0), cy: GG.ROW / 2, r: 4, class: "wip" })),
          el("span", { class: "cx-hist-subject" }, `Uncommitted changes (${changed})`)));
        continue;
      }
      rows.push(histRow(h.commits[i - top], i, gw));
    }
    space.replaceChildren(...rows);
  }

  function svgEl(tag, attrs = {}, ...kids) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [k, v] of Object.entries(attrs)) if (v != null) node.setAttribute(k, v);
    node.append(...kids.flat().filter(Boolean));
    return node;
  }

  function histRow(c, i, gw) {
    const g = c.graph;
    const svg = svgEl("svg", { width: gw, height: GG.ROW, class: "cx-hist-graph", "aria-hidden": "true" },
      GG.paths(g).map((p) => svgEl("path", { d: p.d, class: `ln c${p.colour}` })),
      svgEl("circle", { cx: GG.x(g.lane), cy: GG.ROW / 2, r: c.head ? 5 : 4, class: `dot c${g.colour}${c.parents.length > 1 ? " merge" : ""}${c.head ? " head" : ""}` }));
    const badges = c.refs.map((r) => el("span", { class: `cx-ref ${r.kind}`, title: r.kind === "remote" ? `${r.name} (remote)` : r.name,
      oncontextmenu: (e) => { e.preventDefault(); e.stopPropagation(); refMenu(e, r); } }, r.kind === "tag" ? "🏷 " : "", r.name));
    return el("div", { class: `cx-hist-row${C.hist.sel === c.hash ? " on" : ""}${c.unpulled ? " unpulled" : ""}`, style: `top:${i * GG.ROW}px;height:${GG.ROW}px`,
      onclick: () => showCommit(c.hash), oncontextmenu: (e) => { e.preventDefault(); commitMenu(e, c); }, title: `${c.subject}\n${c.author} · ${new Date(c.time * 1000).toLocaleString()}` },
    svg, badges.length ? el("span", { class: "cx-refs" }, badges) : null,
    el("span", { class: "cx-hist-subject" }, c.subject),
    c.unpushed ? el("span", { class: "cx-ab up", title: "Not pushed yet" }, "↑") : null,
    c.unpulled ? el("span", { class: "cx-ab down", title: "Not pulled yet" }, "↓") : null,
    el("span", { class: "cx-hist-author" }, c.author),
    el("span", { class: "cx-hist-when" }, ago(c.time)),
    el("span", { class: "cx-hist-hash mono" }, c.short));
  }

  function at(e) {
    const anchor = el("span", { style: `position:fixed;left:${e.clientX}px;top:${e.clientY}px;width:1px;height:1px` });
    document.body.append(anchor);
    setTimeout(() => anchor.remove(), 0);
    return anchor;
  }

  async function histDone(r, text) {
    if (r && r.ok) { toast(text); loadHistory(true); loadScm(); }
  }

  function commitMenu(e, c) {
    C.nextMenu = "commit"; C.nextMenuAt = Date.now();  // its name, for mods (story 325)
    popover(at(e), [{ title: `${c.short} · ${c.subject.slice(0, 40)}`, options: [
      { label: "Copy hash", icon: "copy", run: () => copy(c.hash, "Hash copied.") },
      { label: "Ask Codoh about this commit", icon: "sparkle", run: () => insertMention(`Explain commit ${c.short} (“${c.subject}”): what it changed and why.`) },
      { label: "Create branch here…", icon: "branch", run: async () => { const name = await askText(`New branch at ${c.short}`, "feature/from-here", ""); if (name) histDone(await gitDo("branch_at", { name, ref: c.hash }), `Created ${name}.`); } },
      { label: "Check out this commit…", icon: "folder", line: "Detached: you'd be on no branch", run: async () => { if (await confirmBox(`Check out ${c.short}? You'll be on no branch (a detached HEAD): create a branch before committing there.`, "Check out")) histDone(await gitDo("checkout_commit", { ref: c.hash }), `On ${c.short} (detached).`); } },
      { label: "Revert…", icon: "undo", line: "A new commit that undoes it", run: async () => { if (await confirmBox(`Make a new commit that undoes ${c.short} “${c.subject}”?`, "Revert")) histDone(await gitDo("revert", { ref: c.hash }), "Reverted."); } },
      { label: "Cherry-pick into this branch…", icon: "plus", run: async () => { if (await confirmBox(`Copy ${c.short} “${c.subject}” onto ${(C.scm && C.scm.branch) || "this branch"}?`, "Cherry-pick")) histDone(await gitDo("cherry_pick", { ref: c.hash }), "Cherry-picked."); } },
    ] }], "down");
  }

  function refMenu(e, r) {
    C.nextMenu = "ref"; C.nextMenuAt = Date.now();  // its name, for mods (story 325)
    if (r.kind === "tag" || r.kind === "detached") return;
    const name = r.name;
    const current = r.kind === "head";
    popover(at(e), [{ title: name, options: [
      { label: current ? "This is the current branch" : "Switch to it", icon: "branch", disabled: current, run: async () => histDone(await gitDo("switch", { name }), `On ${name.replace(/^[^/]+\//, "")} now.`) },
      { label: "Merge into the current branch…", icon: "plus", disabled: current, run: async () => { if (await confirmBox(`Merge ${name} into ${(C.scm && C.scm.branch) || "the current branch"}?`, "Merge")) histDone(await gitDo("merge", { name }), `Merged ${name}.`); } },
      ...(r.kind === "branch" ? [{ label: "Delete…", icon: "x", danger: true, run: async () => { if (await confirmBox(`Delete the branch ${name}?`, "Delete", true)) histDone(await gitDo("delete_branch", { name }), `Deleted ${name}.`); } }] : []),
    ] }], "down");
  }

  async function showCommit(hash) {
    if (!C.hist) return;
    C.hist.sel = hash;
    $$(".cx-hist-row").forEach((row) => row.classList.remove("on"));
    drawHistRows(true);
    const box = $("#cx-hist-detail");
    if (!box) return;
    const hist = C.hist, r = await gitDo("show", { ref: hash }, true);
    if (!r || !r.ok || C.hist !== hist || hist.sel !== hash) return;
    const [subject, ...body] = r.message.split("\n");
    const files = el("div", { class: "cx-hist-files" }, r.files.map((f) => el("div", { class: "cx-scm-file", role: "button", tabindex: "0",
      onclick: async (e) => {
        const row = e.currentTarget;
        $$(".cx-hist-files .cx-scm-file").forEach((n) => n.classList.toggle("on", n === row));
        const [pair, d] = await Promise.all([pictureChange(f.path, { ref: r.hash }, C.activeRepo || ""), gitDo("commit_diff", { ref: r.hash, path: f.path }, true)]);
        const slot = $("#cx-hist-diff");
        if (slot && row.isConnected && d && d.ok && row.classList.contains("on")) slot.replaceChildren(...changeNodes(pair, d.text, repoPath(f.path, r)));
      } },
    el("span", { class: `cx-state ${f.state}` }, ({ changed: "M", added: "A", deleted: "D", renamed: "R" })[f.state] || "M"),
    el("span", { class: "cx-scm-name", title: f.path }, f.path.split("/").pop()),
    f.path.includes("/") ? el("small", { class: "cx-scm-dir" }, f.path.slice(0, f.path.lastIndexOf("/"))) : null,
    el("span", { class: "spacer" }), plusMinus(f.added, f.removed))));
    box.replaceChildren(el("div", { class: "cx-hist-info" },
      el("h4", {}, subject),
      body.join("\n").trim() ? el("pre", { class: "cx-hist-body" }, body.join("\n").trim()) : null,
      el("div", { class: "cx-hist-meta" },
        el("span", {}, el("b", {}, r.author), ` · ${new Date(r.time * 1000).toLocaleString()}`),
        el("button", { class: "cx-hist-hash mono", type: "button", title: "Copy the hash", onclick: () => copy(r.hash, "Hash copied.") }, r.short),
        r.parents.length ? el("span", { class: "cx-hist-parents" }, r.parents.length > 1 ? "Merge of " : "Parent ",
          r.parents.map((ph) => el("button", { class: "mono", type: "button", onclick: () => showCommit(ph) }, ph.slice(0, 7)))) : el("span", { class: "cx-muted" }, "The first commit")),
      el("div", { class: "cx-hist-ftitle" }, `${plural(r.files.length, "file")} changed`)),
    files, el("div", { id: "cx-hist-diff", class: "cx-hist-diff" }));
    const firstFile = files.querySelector(".cx-scm-file");
    if (firstFile) firstFile.click();
  }

  function histSplitter() {
    const handle = $("#cx-split-hist");
    const list = $("#cx-hist-list");
    if (!handle || !list || handle.dataset.ready) return;
    handle.dataset.ready = "1";
    const saved = Number(localStorage.getItem("abdoh.codoh.histH")) || 0;
    if (saved) list.style.flex = `0 0 ${saved}px`;
    Split.attach(handle, {
      axis: "y", grows: 1, label: "Resize the commit list",
      get: () => list.getBoundingClientRect().height,
      set: (px) => { list.style.flex = `0 0 ${px}px`; drawHistRows(); },
      done: (px) => localStorage.setItem("abdoh.codoh.histH", String(Math.round(px))),
      min: 90, max: () => Math.max(140, (list.parentElement ? list.parentElement.getBoundingClientRect().height : 600) - 140),
      reset: () => { list.style.flex = ""; localStorage.removeItem("abdoh.codoh.histH"); drawHistRows(); },
    });
  }

  /* A file's diff, each hunk with its buttons (Stage / Unstage / Discard). */
  const nothingToShow = (text) => el("p", { class: "cx-side-empty" },
    /^Binary files /m.test(text) ? "This file isn't text, so its changes can't be shown." : "No difference to show.");

  /* A changed picture as it was and as it is (null: it's another kind of file). */
  async function pictureChange(path, args, repo = "") {
    const r = MN.isPicture(path) ? await call("codoh_git", C.chat.folder, repo, "picture", { path, ...args }) : null;
    return r && r.ok && (r.before || r.now) ? MN.beforeNow(r, { el, cls: "cx", size: formatSize }) : null;
  }

  /* What changed in a file: a picture's two versions, its lines, or why there's nothing. */
  const changeNodes = (pair, text, path) => [pair, /^@@/m.test(text) ? diffView(text, 1200, path) : null].filter(Boolean).concat(pair || /^@@/m.test(text) ? [] : nothingToShow(text));

  async function showDiff(f, staged) {
    const picked = C.scmSel = { path: f.path, staged };
    $$(".cx-scm-file").forEach((row) => row.classList.remove("on"));
    const rows = $$(".cx-scm-file");
    const idx = rows.findIndex((row) => row.querySelector(".cx-scm-name") && row.querySelector(".cx-scm-name").title === f.path
      && row.closest(".cx-scm-group") && (row.closest(".cx-scm-group").querySelector("b").textContent === "Staged") === staged);
    if (idx >= 0) rows[idx].classList.add("on");
    const box = $("#cx-changes-diff");
    if (!box) return;
    const full = repoPath(f.path, C.scm);
    const fileActs = el("span", { class: "cx-diff-acts" },
      staged ? el("button", { class: "btn small", type: "button", onclick: () => scmOp("unstage", { paths: [f.path] }) }, "Unstage file")
        : el("button", { class: "btn small", type: "button", onclick: () => scmOp("stage", { paths: [f.path] }) }, f.state === "conflict" ? "Mark resolved" : "Stage file"));
    const headRow = el("div", { class: "cx-diff-name mono" }, fileLink(full, 0), el("span", { class: "spacer" }), fileActs);
    const put = (...nodes) => { box.replaceChildren(...nodes); window.CodohWorkbench.diffLines(box, full); };
    const pair = await pictureChange(f.path, { staged, orig: f.orig || "" }, C.activeRepo || "");
    const shown = (text) => {  // already there: it stays as it is, with your place and what you selected
      if (C.scmSel !== picked) return true;  // another file was clicked meanwhile
      const now = [full, staged, f.state, text, pair ? pair.outerHTML : ""].join("\n"), same = box._shown === now && box.childElementCount > 0;
      box._shown = now;
      return same;
    };
    if (f.state === "new" || f.state === "conflict" || f.state === "deleted") {  // whole-file diffs: no hunks to pick
      const result = await call("codoh_diff", C.chat.folder, f.path, C.activeRepo || "");
      const text = (result && result.diff) || "";
      if (!shown(text)) put(headRow, ...changeNodes(pair, text, full));
      return;
    }
    const r = await gitDo("diff", { path: f.path, staged }, true);
    const text = (r && r.ok && r.text) || "";
    if (shown(text)) return;
    const lines = text.split("\n");
    const hunks = [];
    for (const line of lines) {
      if (line.startsWith("@@")) hunks.push([line]);
      else if (hunks.length) hunks[hunks.length - 1].push(line);
    }
    if (!hunks.length) {
      put(headRow, ...changeNodes(pair, lines.join("\n"), full));
      return;
    }
    const parts = hunks.map((h, i) => {
      const btn = (label, op, danger = false) => el("button", { class: `cx-hunk-btn${danger ? " danger" : ""}`, type: "button", onclick: async () => {
        if (op === "hunk_discard" && !(await confirmBox("Discard this part of the file? You can undo it right after.", "Discard", true))) return;
        const res = await gitDo(op, { path: f.path, index: i, shown: h.join("\n") });
        if (!res) return;
        if (!res.ok) { showDiff(f, staged); return; }  // it changed meanwhile: as it is now
        await loadScm();
        if (op === "hunk_discard" && res.undo) actionToast("Discarded that part.", "Undo", async () => { const b = await gitDo("undo_discard", { key: res.undo }); if (b && b.ok) loadScm(); });
      } }, label);
      return el("div", { class: "cx-hunk" },
        el("div", { class: "cx-hunk-bar" }, el("span", { class: "mono" }, h[0].replace(/^(@@[^@]*@@).*$/, "$1")), el("span", { class: "spacer" }),
          staged ? btn("Unstage", "hunk_unstage") : [btn("Discard", "hunk_discard", true), btn("Stage", "hunk_stage")]),
        diffView(h.join("\n"), 800, full));
    });
    put(headRow, ...(pair ? [pair] : []), ...parts);
  }

  /* ---------- integrated project terminals (multi-tab) ---------- */

  function termBuf(chatId = C.chatId, termId = C.termActiveId) {
    const key = `${chatId || ""}:${termId || "t1"}`;
    let buf = C.termBuffers.get(key);
    if (!buf) {
      buf = { seq: 0, lines: [], history: [], histIdx: -1, cwd: "", cwdFull: "", running: false };
      C.termBuffers.set(key, buf);
    }
    return buf;
  }

  function renderTermTabs() {
    const strip = $("#cx-term-tabs");
    if (!strip) return;
    const tabs = C.termTabs.length
      ? C.termTabs
      : [{ id: C.termActiveId || "t1", name: "Terminal 1", running: C.termRunning }];
    const canClose = tabs.length > 1;
    const nodes = tabs.map((t) => {
      const active = t.id === C.termActiveId || (!C.termActiveId && t === tabs[0]);
      const tab = el("div", { class: `cx-term-tab ${active ? "on" : ""}`.trim(), role: "tab", "aria-selected": active ? "true" : "false" },
        el("button", {
          class: "cx-term-tab-btn",
          type: "button",
          title: t.cwd_full ? `${t.name} — ${t.cwd_full}` : t.name,
          onclick: () => selectTerminalTab(t.id),
        },
          t.running ? el("span", { class: "cx-term-dot", title: "Running" }) : null,
          el("span", { class: "cx-term-tab-name" }, t.name)),
        canClose ? el("button", {
          class: "cx-term-tab-x",
          type: "button",
          title: `Close ${t.name}`,
          "aria-label": `Close ${t.name}`,
          onclick: (e) => { e.stopPropagation(); closeTerminalTab(t.id); },
        }, icon("x", "small")) : null);
      return tab;
    });
    strip.replaceChildren(...nodes);
  }

  function paintActiveTerminal() {
    const buf = termBuf();
    C.termSeq = buf.seq;
    C.termLines = buf.lines;
    C.termHistory = buf.history;
    C.termHistIdx = buf.histIdx;
    C.termCwd = buf.cwd;
    C.termCwdFull = buf.cwdFull;
    C.termRunning = buf.running;
    const cwd = $("#cx-term-cwd");
    if (cwd) {
      cwd.textContent = C.termCwd || (C.chat ? C.chat.folder.split(/[\\/]/).pop() : "");
      cwd.title = C.termCwdFull || chatFolder();
    }
    const spin = $("#cx-term-spin");
    if (spin) spin.hidden = !C.termRunning;
    const stopBtn = $("#cx-term-stop");
    if (stopBtn) stopBtn.hidden = !C.termRunning;
    const out = $("#cx-term-out");
    if (out) {
      out.replaceChildren(...buf.lines.map(renderTerminalLine));
      out.scrollTop = out.scrollHeight;
    }
    renderTermTabs();
  }

  function selectTerminalTab(termId) {
    if (!termId || termId === C.termActiveId) return;
    C.termActiveId = termId;
    paintActiveTerminal();
    syncTerminal(false);
    const input = $("#cx-term-in");
    if (input) input.focus();
  }

  async function newTerminalTab() {
    if (!C.chatId) return;
    const res = await call("codoh_term_new", C.chatId);
    if (!res || !res.ok) {
      if (res && res.error) toast(res.error, true);
      return;
    }
    C.termTabs = res.terminals || C.termTabs;
    if (res.terminal && res.terminal.id) {
      C.termActiveId = res.terminal.id;
      const buf = termBuf(C.chatId, C.termActiveId);
      buf.cwd = res.terminal.cwd || "";
      buf.cwdFull = res.terminal.cwd_full || "";
    }
    paintActiveTerminal();
    syncTerminal(false);
    const input = $("#cx-term-in");
    if (input) input.focus();
  }

  async function closeTerminalTab(termId) {
    if (!C.chatId || !termId) return;
    terminalClosed(C.chatId, termId, await call("codoh_term_close", C.chatId, termId));
  }

  /* A terminal closed (its ×, or `exit`): the next one shows, or the card goes with the last. */
  function terminalClosed(chatId, termId, res) {
    C.termBuffers.delete(`${chatId}:${termId}`);
    if (chatId !== C.chatId) return;
    if (res && Array.isArray(res.terminals)) C.termTabs = res.terminals;
    if (C.termActiveId === termId) {
      C.termActiveId = (res && res.active_id) || (C.termTabs[0] ? C.termTabs[0].id : "");
    }
    paintActiveTerminal();
    if (!C.termTabs.length && C.termOpen) toggleTerminal();
    else syncTerminal(false);
  }

  function terminalPanel() {
    // the terminal's height: drag its top edge, up to most of the chat column (story 234)
    const termMax = () => Math.max(160, (($(".cx-main") || {}).clientHeight || window.innerHeight) * 0.8);
    const grip = Split.attach(el("div", { class: "cx-term-grip" }), {
      axis: "y", grows: -1, label: "Resize the terminal", min: 120, max: termMax,
      get: () => C.termHeight,
      set: (px) => { C.termHeight = px; const panel = $("#cx-term"); if (panel) panel.style.height = `${px}px`; },
      done: (px) => store("abdoh.codoh.termH", String(Math.round(px))),
      reset: () => { C.termHeight = 210; const panel = $("#cx-term"); if (panel) panel.style.height = "210px"; store("abdoh.codoh.termH", "210"); },
      snap: { below: 90, close: () => { if (C.termOpen) toggleTerminal(); } },
    });
    const input = el("input", { id: "cx-term-in", type: "text", placeholder: "Run a command in this project (Enter)…", autocomplete: "off", spellcheck: "false", "aria-label": "Terminal command" });
    input.addEventListener("keydown", (e) => {
      const buf = termBuf();
      if (e.key === "Enter") { e.preventDefault(); runTerminalCommand(input.value); input.value = ""; }
      else if (e.key === "ArrowUp") {
        if (!buf.history.length) return;
        e.preventDefault();
        buf.histIdx = Math.min(buf.history.length - 1, buf.histIdx + 1);
        C.termHistIdx = buf.histIdx;
        input.value = buf.history[buf.history.length - 1 - buf.histIdx] || "";
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        buf.histIdx = Math.max(-1, buf.histIdx - 1);
        C.termHistIdx = buf.histIdx;
        input.value = buf.histIdx === -1 ? "" : (buf.history[buf.history.length - 1 - buf.histIdx] || "");
      } else if (e.key === "c" && e.ctrlKey && buf.running) {
        e.preventDefault();
        stopTerminal();
      }
    });
    const tabs = el("div", { class: "cx-term-tabs", id: "cx-term-tabs", role: "tablist", "aria-label": "Terminals" });
    // its bar is what you drag it by; the arrow keys do the same
    const bar = {
      class: "cx-term-head", tabindex: "0", role: "group", title: "Drag it anywhere · double-click for large",
      "aria-label": "Terminal: the arrow keys move its card, with Shift they change its size",
      onpointerdown: (e) => { if (!e.target.closest("button")) dragTerminal(e, ""); },
      ondblclick: (e) => { if (!e.target.closest("button")) sizeTerminal(C.termCard.size === "large" ? "" : "large"); },
      onkeydown: nudgeTerminal,
    };
    const panel = el("section", { class: "cx-term", id: "cx-term", "aria-label": "Terminal", hidden: true },
      grip,
      el("div", bar,
        icon("command", "small"),
        tabs,
        el("button", { class: "cx-icon-btn cx-term-add", id: "cx-term-new", type: "button", title: "New terminal", "aria-label": "New terminal", onclick: newTerminalTab }, icon("plus", "small")),
        el("span", { class: "cx-term-cwd mono", id: "cx-term-cwd", title: C.termCwdFull || chatFolder() }, C.termCwd || (C.chat ? C.chat.folder.split(/[\\/]/).pop() : "")),
        el("span", { class: "cx-spin", id: "cx-term-spin", hidden: !C.termRunning }),
        el("span", { class: "spacer" }),
        el("button", { class: "cx-icon-btn", id: "cx-term-stop", type: "button", title: "Stop running command", hidden: !C.termRunning, onclick: stopTerminal }, icon("stop", "small")),
        el("button", { class: "cx-icon-btn", type: "button", title: "Interactive terminal, for programs that ask things", "aria-label": "Interactive terminal", onclick: () => window.CodohWorkbench.terminal(C.chatId) }, icon("external", "small")),
        el("button", { class: "cx-icon-btn", type: "button", title: "Find in the terminal (Ctrl+F)", "aria-label": "Find in the terminal", onclick: () => openFind("term") }, icon("search", "small")),
        el("button", { class: "cx-icon-btn", type: "button", title: "Copy output", onclick: () => copy(termBuf().lines.map((l) => l.text).join("\n"), "Terminal output copied.") }, icon("copy", "small")),
        el("button", { class: "cx-icon-btn", type: "button", title: "Clear terminal", onclick: clearTerminal }, icon("trash", "small")),
        el("button", { class: "cx-icon-btn", id: "cx-term-place", type: "button", title: "Size and place", "aria-label": "Size and place", "aria-haspopup": "menu",
          onclick: (e) => terminalMenu(e.currentTarget) }),
        el("button", { class: "cx-icon-btn", type: "button", title: "Hide terminal (Ctrl+`)", "aria-label": "Hide terminal", onclick: toggleTerminal }, icon("x", "small"))),
      el("div", { class: "cx-term-offer", id: "cx-term-offer", hidden: true }),
      el("div", { class: "cx-term-out", id: "cx-term-out" }),
      el("div", { class: "cx-term-form" }, el("span", { class: "cx-term-prompt" }, "›"), input),
      ["n", "e", "s", "w", "ne", "nw", "se", "sw"].map((edge) => el("div", { class: `cx-term-edge ${edge}`, onpointerdown: (e) => dragTerminal(e, edge) })));
    queueMicrotask(() => {
      if (panel.isConnected) renderTermTabs();
    });
    return panel;
  }

  /* ---------- where the terminal is: a card anywhere on the page, of any size, or docked ---------- */

  const TERM_MIN = { w: 300, h: 150 };
  const TERM_SIZES = [ // [size, its name, what it is, its icon]
    ["small", "Small", "In the corner, over the message box", "termSmall"],
    ["wide", "Wide", "Along the bottom", "termWide"],
    ["tall", "Tall", "Down the right side", "termTall"],
    ["large", "Large", "Nearly the whole page", "termLarge"],
    ["dock", "Docked", "Under the chat, which gets shorter", "termDock"],
  ];

  /* A size of the menu, as a box on the page: they keep to the chat's room (`room`), so they
     follow when the window or a panel changes. */
  function terminalBox(size, room, page) {
    if (size === "large") return { x: page.w * 0.05, y: 60, w: page.w * 0.9, h: page.h - 84 };
    const w = Split.clamp(size === "wide" ? room.w : size === "tall" ? room.w * 0.5 : 560, TERM_MIN.w, room.w);
    const h = Split.clamp(size === "wide" ? 260 : size === "tall" ? room.h : 280, TERM_MIN.h, room.h);
    return { x: room.x + room.w - w, y: room.y + room.h - h, w, h };
  }

  /* What the page and the chat's text have room for (the whole page while a panel fills it). */
  function terminalRoom() {
    const at = root().getBoundingClientRect();
    const page = { x: at.left, y: at.top, w: at.width, h: at.height };
    const s = $("#cx-scroll").getBoundingClientRect();
    const room = s.width > TERM_MIN.w ? { x: s.left - at.left + 12, y: s.top - at.top + 12, w: s.width - 24, h: s.height - 20 }
      : { x: 12, y: 60, w: at.width - 24, h: at.height - 72 };
    return { page, room, chat: s };
  }

  /* The terminal where it belongs, open or not. A place of your own is kept from the page's
     nearest sides, so it's still in its corner when the window gets bigger. While it's dragged
     the chat under it keeps still. */
  function placeTerminal(dragging = false) {
    const open = C.termOpen && !!C.chat;
    if (!open && !C.termEl) return;
    if (!C.termEl) C.termEl = terminalPanel();
    const panel = C.termEl, docked = C.termCard.size === "dock";
    const home = docked && C.chat ? $("#cx-term-dock") : root();
    if (panel.parentElement !== home) home.append(panel);
    panel.hidden = !open;
    panel.classList.toggle("float", !docked);
    const button = panel.querySelector("#cx-term-place"), now = (TERM_SIZES.find(([size]) => size === C.termCard.size) || TERM_SIZES[0])[3];
    if (button.dataset.now !== now) { button.dataset.now = now; button.replaceChildren(icon(now, "small")); }
    if (!open) { chatClears(); return; }
    followRoom();
    if (docked) { panel.style.cssText = `height:${C.termHeight}px`; chatClears(); return; }
    const { page, room, chat } = terminalRoom();
    const card = C.termCard.size ? sided(terminalBox(C.termCard.size, room, page), page) : C.termCard;
    panel.style.cssText = `--w:${card.w}px;--h:${card.h}px;--x:${card.x}px;--y:${card.y}px`;
    panel.classList.toggle("at-right", !!card.right);
    panel.classList.toggle("at-bottom", !!card.bottom);
    if (!dragging) chatClears(panel.getBoundingClientRect(), chat);
  }

  /* A box, measured from the page's nearest sides. */
  function sided(box, page) {
    const right = box.x + box.w / 2 > page.w / 2, bottom = box.y + box.h / 2 > page.h / 2;
    return { w: box.w, h: box.h, right, bottom, x: right ? page.w - box.x - box.w : box.x, y: bottom ? page.h - box.y - box.h : box.y };
  }

  /* The chat's text makes room for the card: its last lines can be scrolled out from under one
     that lies over its end, and it's beside one that stands at its side. */
  function chatClears(card = null, chat = null) {
    const s = $("#cx-scroll");
    if (!s) return;
    const over = card && card.left < chat.right && card.right > chat.left && card.bottom > chat.bottom - 60;
    const tall = over && card.height > chat.height * 0.7;
    const room = {
      "--cx-under": over && !tall ? chat.bottom - card.top : 0,
      "--cx-right": tall && card.right > chat.right - 60 && card.left - chat.left > 340 ? chat.right - card.left : 0,
      "--cx-left": tall && card.left < chat.left + 60 && chat.right - card.right > 340 ? card.right - chat.left : 0,
    };
    const end = nearBottom();
    let changed = false;
    for (const [name, px] of Object.entries(room)) {
      if ((parseFloat(s.style.getPropertyValue(name)) || 0) === Math.round(px)) continue;
      s.style.setProperty(name, `${Math.round(px)}px`);
      changed = true;
    }
    if (changed && end) s.scrollTop = s.scrollHeight;
  }

  /* The chat's room changes (the window, a panel, a longer message): the card follows. */
  function followRoom() {
    const s = $("#cx-scroll");
    if (C.termRoom && C.termRoom.of === s) return;
    if (C.termRoom) C.termRoom.disconnect();
    C.termRoom = new ResizeObserver(() => { if (C.termOpen && C.chat && s.isConnected) placeTerminal(); });
    C.termRoom.of = s;
    C.termRoom.observe(s);
  }

  function keepCard(card) {
    C.termCard = card;
    placeTerminal();
    store("abdoh.codoh.termCard", JSON.stringify(card));
  }

  /* One of the menu's sizes; "" goes back to where it was before Large. */
  function sizeTerminal(size) {
    if (!size) { keepCard(C.termBefore || { size: "small" }); return; }
    if (size === "large" && C.termCard.size !== "large") C.termBefore = C.termCard;
    keepCard({ size });
  }

  function terminalMenu(anchor) {
    popover(anchor, [{ title: "The terminal", options: TERM_SIZES.map(([size, label, line, ico]) => (
      { label, line, icon: ico, selected: C.termCard.size === size, run: () => sizeTerminal(size) })) }], "down", "terminal");
  }

  function boxNow() {
    const at = root().getBoundingClientRect(), r = C.termEl.getBoundingClientRect();
    return { box: { x: r.left - at.left, y: r.top - at.top, w: r.width, h: r.height }, page: { x: at.left, y: at.top, w: at.width, h: at.height } };
  }

  /* Drag it by its bar (edge ""), or make it bigger by an edge or a corner. The docked one comes
     off as a card. The page has the pointer meanwhile: the card may change its place in it. */
  function dragTerminal(e, edge) {
    if (e.button !== 0) return;
    e.preventDefault();
    closeMenu();
    const html = document.documentElement;
    let start = null, frame = 0, to = null;
    const move = (ev) => {
      const dx = ev.clientX - e.clientX, dy = ev.clientY - e.clientY;
      if (!start) {
        if (Math.hypot(dx, dy) < 4) return; // a click
        start = boxNow();
        if (C.termCard.size === "dock") {
          const { box, page } = start, w = Math.min(640, box.w), part = (e.clientX - page.x - box.x) / box.w;
          start.box = { ...box, w, x: e.clientX - page.x - part * w, h: Math.min(box.h, page.h * 0.6) };
        }
        html.setPointerCapture(e.pointerId); // (not before: a double-click is the bar's)
        html.classList.add("cx-resizing");
        html.style.cursor = edge ? `${edge}-resize` : "grabbing";
      }
      to = { size: "", ...sided(Split.dragged(start.box, edge, dx, dy, start.page, TERM_MIN), start.page) };
      frame = frame || requestAnimationFrame(() => { frame = 0; C.termCard = to; placeTerminal(true); });
    };
    const end = () => {
      html.removeEventListener("pointermove", move);
      html.removeEventListener("pointerup", end);
      html.removeEventListener("pointercancel", end);
      cancelAnimationFrame(frame);
      if (!start) return;
      html.classList.remove("cx-resizing");
      html.style.cursor = "";
      keepCard(to);
    };
    html.addEventListener("pointermove", move);
    html.addEventListener("pointerup", end);
    html.addEventListener("pointercancel", end);
  }

  function nudgeTerminal(e) {
    const by = { ArrowLeft: [-16, 0], ArrowRight: [16, 0], ArrowUp: [0, -16], ArrowDown: [0, 16] }[e.key];
    if (!by || e.target !== e.currentTarget || C.termCard.size === "dock") return;
    e.preventDefault();
    const { box, page } = boxNow();
    keepCard({ size: "", ...sided(Split.dragged(box, e.shiftKey ? "se" : "", ...by, page, TERM_MIN), page) });
  }

  function toggleTerminal() {
    if (inMain("showRun", "")) return;
    const typing = C.termEl && C.termEl.contains(document.activeElement);
    C.termOpen = !C.termOpen;
    store("abdoh.codoh.termOpen", C.termOpen ? "1" : "0");
    placeTerminal();
    if (typing && !C.termOpen && $("#cx-input")) $("#cx-input").focus();
    const chip = $("#cx-chip-term");
    if (chip) chip.classList.toggle("on", C.termOpen);
    if (C.termOpen) {
      syncTerminal(true);
      const input = $("#cx-term-in");
      if (input) input.focus();
    } else clearTimeout(C.termTimer);
  }

  function renderTerminalLine(line) {
    const frag = document.createDocumentFragment();
    const py = line.text.match(/^(.*File\s+")([^"]+)("\s*,\s*line\s+(\d+))(.*)$/);
    if (py) {
      frag.append(py[1], fileLink(py[2], Number(py[4]), py[2], 0, true), py[3], py[5]);
    } else {
      frag.append(linkifyPlain(line.text, true));
    }
    return el("div", { class: `cx-term-line ${line.kind || "out"}` }, frag);
  }

  const TERM_LINES = 2000;  // what Codoh itself keeps of a terminal
  async function syncTerminal(reset = false) {
    clearTimeout(C.termTimer);
    const turn = C.termTurn = (C.termTurn || 0) + 1;  // one look at a time: the newest counts
    if (!C.visible || !C.chatId || !C.termOpen) return;
    if (C.termChat !== C.chatId) {
      C.termChat = C.chatId;
      C.termTabs = [];
      C.termActiveId = "";
      paintActiveTerminal();
    } else if (reset && C.termActiveId) {
      const buf = termBuf();
      buf.seq = 0;
      buf.lines = [];
      const out = $("#cx-term-out");
      if (out) out.replaceChildren();
    }
    const id = C.chatId;
    const requestedTab = C.termActiveId;
    const reqBuf = requestedTab ? termBuf(id, requestedTab) : null;
    const since = reqBuf ? reqBuf.seq : 0;
    try {
      const result = await call("codoh_term_poll", id, since, requestedTab);
      if (turn !== C.termTurn || !result || !result.ok || id !== C.chatId) return;
      if (Array.isArray(result.terminals)) C.termTabs = result.terminals;
      const actualId = result.term_id || result.id || requestedTab || "t1";
      const switched = C.termActiveId !== actualId;
      C.termActiveId = actualId;
      const buf = termBuf(id, actualId);
      if (result.reset || switched) {
        if (result.reset) buf.lines = [];
        const out = $("#cx-term-out");
        if (out) out.replaceChildren(...buf.lines.map(renderTerminalLine));
      }
      buf.seq = result.seq || 0;
      buf.running = !!result.running;
      buf.cwd = result.cwd || "";
      buf.cwdFull = result.cwd_full || "";
      C.termSeq = buf.seq;
      C.termLines = buf.lines;
      C.termHistory = buf.history;
      C.termHistIdx = buf.histIdx;
      C.termRunning = buf.running;
      C.termCwd = buf.cwd;
      C.termCwdFull = buf.cwdFull;
      const cwd = $("#cx-term-cwd");
      if (cwd) { cwd.textContent = C.termCwd; cwd.title = C.termCwdFull; }
      const spin = $("#cx-term-spin");
      if (spin) spin.hidden = !C.termRunning;
      const stopBtn = $("#cx-term-stop");
      if (stopBtn) stopBtn.hidden = !C.termRunning;
      renderTermTabs();
      drawRunOffer();
      const out = $("#cx-term-out");
      if (out && (result.lines || []).length) {
        const atEnd = out.scrollHeight - out.scrollTop - out.clientHeight < 60;
        const lastN = buf.lines.length ? buf.lines[buf.lines.length - 1].n : 0;
        for (const line of result.lines) {
          if (line.n && line.n <= lastN) continue;
          buf.lines.push(line);
          out.append(renderTerminalLine(line));
        }
        if (buf.lines.length > TERM_LINES) buf.lines.splice(0, buf.lines.length - TERM_LINES);
        while (out.children.length > TERM_LINES) out.firstElementChild.remove();
        if (atEnd) out.scrollTop = out.scrollHeight;
        findAgain("term");
      }
    } catch (e) { /* next poll retries */ }
    if (turn !== C.termTurn) return;
    const anyRunning = C.termRunning || C.termTabs.some((t) => t.running);
    if (C.visible && C.termOpen) C.termTimer = setTimeout(() => syncTerminal(false), C.termRunning ? 220 : anyRunning ? 700 : 1800);
  }

  async function runTerminalCommand(cmd) {
    cmd = String(cmd || "").trim();
    if (!cmd || !C.chatId) return;
    const buf = termBuf();
    if (!buf.history.length || buf.history[buf.history.length - 1] !== cmd) buf.history.push(cmd);
    if (buf.history.length > 100) buf.history.shift();
    buf.histIdx = -1;
    C.termHistIdx = -1;
    const chatId = C.chatId, termId = C.termActiveId;
    const result = await call("codoh_term_run", chatId, cmd, termId);
    if (result && !result.ok && result.error) { toast(result.error, true); return; }
    if (result && result.closed) { terminalClosed(chatId, result.term_id, result); return; } // exit
    if (result && result.cleared) { buf.lines = []; buf.seq = 0; }
    if (chatId !== C.chatId || termId !== C.termActiveId) return;  // you're in another one by now
    if (result && result.term_id && !C.termActiveId) C.termActiveId = result.term_id;
    if (result && result.cleared) {
      C.termLines = buf.lines;
      C.termSeq = 0;
      const out = $("#cx-term-out");
      if (out) out.replaceChildren();
    }
    syncTerminal(false);
  }

  async function stopTerminal() {
    if (!C.chatId) return;
    await call("codoh_term_stop", C.chatId, C.termActiveId);
    syncTerminal(false);
  }

  async function clearTerminal() {
    if (!C.chatId) return;
    const chatId = C.chatId, termId = C.termActiveId, buf = termBuf();
    await call("codoh_term_clear", chatId, termId);
    buf.lines = [];
    buf.seq = 0;
    if (chatId !== C.chatId || termId !== C.termActiveId) return;
    C.termLines = buf.lines;
    C.termSeq = 0;
    const out = $("#cx-term-out");
    if (out) out.replaceChildren();
    syncTerminal(false);
  }

  /* ---------- talking to Python ---------- */

  async function refreshState() {
    const state = await askState();
    if (!state) return;
    C.state = state;
    CM.known(state);
    noteModels(state.models_key);
    markBoxMore();
    const sideNode = $(".cx-side");
    if (sideNode) sideNode.replaceWith(side());
    if (!C.chat && $(".cx-main")) $(".cx-main").replaceWith(main());
    drawNeeds();
  }

  /* A plan's agent (Codex for ChatGPT, Antigravity for Gemini): get it / sign it in, then
     watch until it's done. */
  async function setUp(account, button) {
    button.disabled = true;
    const status = await call(SETUPS[account].call);
    if (status && status.state === "failed" && status.error) toast(status.error, true);
    await refreshState();
    watchSetup();
  }

  function setupStates() {
    const accounts = (C.state || {}).accounts || {};
    return Object.keys(SETUPS).map((account) => (accounts[account] || {}).setup || "");
  }

  function watchSetup() {
    clearTimeout(C.setupTimer);
    if (!setupStates().some((s) => SETUP_BUSY.includes(s))) return;
    C.setupTimer = setTimeout(async () => {
      if (!C.visible) return;
      const before = setupStates();
      await refreshState();
      const after = setupStates();
      if (after.some((s, i) => s === "ready" && before[i] !== "ready")) {
        const fresh = await askModels();
        if (fresh) { C.models = fresh; await refreshState(); }
      }
      watchSetup();
    }, 1000);
  }

  async function openFolder() {
    const result = await call("codoh_open_folder");
    if (!result || result.cancelled) return;
    if (!result.ok) { toast(result.error, true); return; }
    await newChat(result.folder.path);
  }

  async function openEditor(folder, path = "", line = 0) {
    const result = await call("codoh_open_editor", folder, path, line);
    if (result && !result.ok) toast(result.error, true);
    else if (result) toast(result.editor === "Explorer" ? "VS Code isn't installed: opened the folder." : `Opened in ${result.editor}.`);
  }

  function saveScroll() {
    const s = $("#cx-scroll");
    if (!s || !C.chatId) return;
    const at = reading(), atBottom = nearBottom();
    C.scrollPos.set(C.chatId, { atBottom, id: at && !atBottom ? idOf(at.node) : "", off: at ? at.off : 0 });
  }

  function restoreScroll() {
    const s = $("#cx-scroll");
    if (!s || !C.chatId) return;
    const saved = C.scrollPos.get(C.chatId);
    if ($("#cx-start")) { s.scrollTop = 0; return; }
    if (saved && !saved.atBottom) {
      drawUntil(saved.id);
      let node = C.nodes.get(saved.id);
      while (node && node.parentNode && node.parentNode.id !== "cx-thread") node = node.parentNode;
      if (node && node.isConnected) {
        s.scrollTop += node.getBoundingClientRect().top - s.getBoundingClientRect().top - saved.off;
        return;
      }
    }
    s.scrollTop = s.scrollHeight;
  }

  /* The item a child of the conversation shows, or the first one in it (a group of steps). */
  function idOf(node) {
    for (const one of [node, ...node.querySelectorAll(".cx-tool, .cx-step")]) if (shows.has(one)) return shows.get(one);
    return "";
  }

  /* ---------- a long chat opens at its end (story 387) ----------
     All its items are known (C.items, C.order), and only the last ones are drawn: from C.above on.
     What's before comes as you scroll up to it, or at once when something needs it (Ctrl+F, a found
     message, where you were). A part begins at a message of yours, so its steps, lanes and cards
     are whole. */
  const shows = new WeakMap();  // a drawn node → its item's id
  const PART = 22;  // about how much is drawn at a time: a message is 1, a long answer more

  function drawn(id, node) {
    C.nodes.set(id, node);
    shows.set(node, id);
    if (C.boxes.has(id)) placeBoxes(id);
  }

  /* Where the part ends that begins before `end`: at least `much`, and with the item at `reach`. */
  function partBefore(end, much, reach = Infinity) {
    const needs = new Set();
    let sum = 0;
    for (let n = end - 1; n > 0; n -= 1) {
      const item = C.items.get(C.order[n]);
      sum += item.kind === "tool" ? 0.15 : 1 + String(item.text || "").length / 1200;
      needs.delete(item.id);
      if (item.section) needs.add(item.section);
      if (item.kind === "side" && item.parent) needs.add(item.parent);
      if (sum >= much && n <= reach && !needs.size && item.kind === "user" && !item.section && !item.answer_to) return n;
    }
    return 0;
  }

  /* A new item's node, at the end of `box`, or in the step it belongs to. */
  function put(item, box, boards, panes) {
    const node = itemNode(item);
    if (item.kind === "step" && item.parallel) {
      const board = ensureStageBoard(box, item);
      board.querySelector(".cx-stage-panes").append(node);
      boards.add(board);
    } else {
      const step = item.section && C.nodes.get(item.section);
      const body = step && step.querySelector(".cx-step-body");
      (body || box).append(node);
      if (step && step.closest(".cx-stage-board")) panes.add(step);
    }
    drawn(item.id, node);
  }

  function drawAbove(much = PART * 2, reach = Infinity) {
    const thread = $("#cx-thread"), s = $("#cx-scroll");
    if (!C.above || !thread) return;
    const from = partBefore(C.above, much, reach), box = el("div"), boards = new Set();
    for (const id of C.order.slice(from, C.above)) if (C.items.get(id).kind !== "thread") put(C.items.get(id), box, boards, new Set());
    C.above = from;
    group(box);
    for (const board of boards) refreshStageBoard(board);
    const first = thread.firstElementChild, y = first ? first.getBoundingClientRect().top : 0;
    const still = s.scrollTop < 1;  // the browser holds the page itself, but not at the very top
    thread.prepend(...box.childNodes);
    if (still && first) s.scrollTop += first.getBoundingClientRect().top - y;
    if (much !== Infinity) findAgain("chat");
  }

  function drawUntil(id) {
    if (C.at.get(id) < C.above) drawAbove(0, C.at.get(id));
  }

  /* Can the computer a folder is on do this? An older Codoh there may not. */
  const knows = (path, what) => ((((C.state || {}).machines || []).find((m) => m.id === CM.idOf(path)) || {}).can || []).includes(what);

  /* ---------- what a project's new chats start with (ABDOH_EPIC_27.md) ---------- */

  function defaultsLine(d) {
    if (!d) return "Pick their model, access, effort and place";
    const name = (list, id) => (list.find((x) => x[0] === id) || [])[1];
    return [d.account && (d.name || (groupOf(d.account).name || d.account)), d.mode && name(MODES, d.mode), d.effort !== undefined && (d.effort ? EFFORT_LABEL[d.effort] || d.effort : "Auto effort"), d.where && name(WHERE, d.where)].filter(Boolean).join(" · ");
  }

  async function projectDefaults(folder) {
    const models = (await call("codoh_models", false, folder.path)) || C.models || {};
    const d = folder.defaults || {}, usual = "usual";
    const pick = (label, options, now) => {
      const node = el("select", { class: "input", "aria-label": label });
      const add = (host, [value, text]) => host.append(el("option", { value }, text));
      add(node, [usual, "As usual"]);
      for (const o of options) {
        if (!o.group) { add(node, o); continue; }
        const g = el("optgroup", { label: o.group });
        o.options.forEach((x) => add(g, x));
        node.append(g);
      }
      node.set = (value, text) => {
        const at = value === undefined ? usual : value;
        if (![...node.options].some((o) => o.value === at)) add(node, [at, `${text || value} (not there now)`]);
        node.value = at;
      };
      node.set(...now);
      return node;
    };
    const plans = (models.accounts || []).filter((g) => g.ready && (g.models || []).length)
      .map((g) => ({ group: g.name, options: g.models.map((m) => [`${g.account}:${g.account === "claude" && m.id === "default" ? "" : m.id}`, m.name]) }));
    const modelOf = (x) => [x.account ? `${x.account}:${x.model || ""}` : undefined, x.name || x.model];
    const model = pick("Model", plans, modelOf(d));
    const mode = pick("Access", modes().map(([id, name]) => [id, name]), [d.mode]);
    const effort = pick("Effort", [["", "Auto"], ...Object.entries(EFFORT_LABEL)], [d.effort]);
    const where = pick("Where it runs", WHERE.map(([id, name]) => [id, name]), [d.where]);
    const warn = el("p", { class: "cx-default-warn", role: "status" });
    const look = () => { warn.textContent = mode.value === "full" ? "Every new chat here then changes files and runs commands without asking." : ""; };
    mode.addEventListener("change", look);
    look();
    const chat = C.chat && projectOf(C.chat) === folder.path ? C.chat : null;
    const row = (label, node) => el("label", {}, el("span", {}, label), node);
    const save = async (chosen) => {
      const r = await call("codoh_project_defaults", folder.path, chosen);
      if (!r || !r.ok) { toast((r && r.error) || "Couldn't save it.", true); return; }
      dialog.close();
      await refreshState();
      toast(Object.keys(r.defaults).length ? `New chats in ${folder.name}: ${defaultsLine(r.defaults)}.` : `New chats in ${folder.name} start as usual.`);
    };
    const chosen = () => {
      const value = (node) => (node.value === usual ? undefined : node.value);
      const [account, ...rest] = (value(model) || "").split(":");
      return { ...(account ? { account, model: rest.join(":"), name: model.selectedOptions[0].textContent.replace(/ \(not there now\)$/, "") } : {}),
        ...(value(mode) ? { mode: mode.value } : {}), ...(value(effort) !== undefined ? { effort: effort.value } : {}), ...(value(where) ? { where: where.value } : {}) };
    };
    const body = el("div", { class: "cx-run-form cx-defaults" },
      el("p", { class: "cx-use-note" }, `What a new chat in ${folder.name} starts with, also from the phone or by voice. You can change it in each chat. “As usual”: like the open chat, or your settings.`),
      row("Model", model), row("Access", mode), warn, row("Effort", effort), row("Where it runs", where));
    const dialog = openModal({ title: "New chats here", body, actions: [
      chat ? el("button", { class: "btn", type: "button", onclick: () => {
        model.set(...modelOf({ ...chat, name: modelName(chat) })); mode.set(chat.mode); effort.set(chat.effort || ""); where.set(chat.where || "local"); look();
      } }, "Same as this chat") : null,
      folder.defaults ? el("button", { class: "btn", type: "button", onclick: () => save({}) }, "All as usual") : null,
      el("span", { class: "spacer" }),
      el("button", { class: "btn primary", type: "button", onclick: () => save(chosen()) }, "Save")].filter(Boolean) });
  }

  async function newChat(folder) {
    if (!folder) {
      const chosen = C.chat ? projectOf(C.chat) : ((C.state && C.state.folders[0]) || {}).path;
      if (!chosen) { openFolder(); return; }
      folder = chosen;
    }
    // the project's own defaults (the engine knows them), else it goes on like the open chat
    const own = (((C.state || {}).folders || []).find((f) => f.path === folder) || {}).defaults || {};
    const like = C.chat && CM.idOf(folder) === away() && !own.account ? C.chat : {};
    const result = await call("codoh_new_chat", folder, like.account || "", like.model || "", own.mode ? "" : (C.chat || {}).mode || "");
    if (!result) return;
    if (!result.ok) { toast(result.error, true); return; }
    if (result.note) toast(result.note);
    if (unseen().includes(folder)) hideProject({ path: folder }, false);
    if (shut().has(folder)) fold([folder], false);
    await refreshState();
    go(result.chat.id);
  }

  async function openChat(id, { force = false } = {}) {
    if (!force && id === C.chatId && C.chat && C.chat.id === id && $("#cx-thread")) {
      schedule();
      poll(true);
      return;
    }
    const listed = ((C.state || {}).chats || []).find((c) => c.id === id);
    if (listed && listed.offline) { toast(`${CM.nameOf(CM.idOf(id))} can't be reached. Is it on, with Codoh open?`, true); return; }
    if (C.dictateAround) leaveDictation();
    else if (C.sendWhenTidy) {  // sent already, only the tidy-up was still to come: it goes as heard
      C.sendWhenTidy = false;
      sendTyped(C.running ? C.route : "");
    }
    leaveEdit();  // a queued message in the box goes back to its queue
    keepDraft();  // it waits for this chat (story 313)
    clearTimeout(C.sentAway);
    C.sentAway = 0; C.backTo = null;
    recall.stop();
    C.queued = [];
    saveScroll();
    const prevFolder = C.chat ? C.chat.folder : "";
    keepItems();
    C.chatId = id;
    keepChat(id);
    C.rev = 0;
    C.mark = "";
    C.asked++;  // an answer still on its way isn't for this one
    const opening = C.opening = { id };
    for (const chat of (C.state || {}).chats || []) if (chat.id === id) chat.unread = false;  // read now
    C.items = new Map();
    C.boxes = new Map();  // an answer's id → its boxes' (story 390)
    C.nodes = new Map();
    C.order = [];
    C.at = new Map();
    C.above = 0;
    C.queueTarget = null;
    C.sideOpen = false;
    C.copy = null;
    const had = kept.get(id);
    let result = await call("codoh_chat", id, had ? had.rev : 0);
    if (had && result && result.ok) {  // only what's new came
      for (const item of result.items) had.items.set(item.id, item);
      if (had.items.size === result.count) result.items = [...had.items.values()];
      else result = await call("codoh_chat", id, 0);  // some are gone (a rewind)
    }
    if (C.opening !== opening) return;  // another chat was clicked while this one loaded
    C.opening = null;
    if (C.chatId !== id) return;  // or it was deleted
    if (!result || !result.ok) {
      if (result && result.offline) toast(result.error, true);
      C.chat = null; C.chatId = ""; render(); return;
    }
    C.lost = false;
    C.chat = result.chat;
    if (C.pvChat !== id) { C.pv = null; C.pvData.clear(); C.pvLoading.clear(); C.preview = null; C.lineSel = null; }  // its own tabs (story 304)
    if (prevFolder && prevFolder !== C.chat.folder) C.preview = null;
    const draft = drafts.get(id);
    C.attachments = draft.files;
    render();
    apply(result, true);
    restoreScroll();
    folderGit(C.chat.folder);
    const input = $("#cx-input");
    if (input && draft.text) C.reply.set(draft.text);
    if (input) input.focus();
    schedule();
    window.dispatchEvent(new CustomEvent("codoh:chat-opened", { detail: { id, folder: C.chat.folder } }));  // mods (story 325)
  }

  /* The items of the last chats you had open stay here: going back asks only for what's new. Not
     another computer's, whose Codoh can have begun anew meanwhile. */
  const kept = new Map(), KEEP = 3, KEEP_ITEMS = 9000;
  function keepItems() {
    const id = C.chatId;
    if (!id) return;
    kept.delete(id);
    if (!C.rev || !C.items.size || CM.idOf(id)) return;
    kept.set(id, { items: C.items, rev: C.rev });
    let all = 0;
    for (const [n, one] of [...kept].reverse().entries()) {
      all += one[1].items.size;
      if (n >= KEEP || all > KEEP_ITEMS) kept.delete(one[0]);
    }
  }

  /* The mouse rests on a chat's name: its file is read already, so the click finds it ready. */
  function readAhead(id) {
    clearTimeout(C.ahead);
    if (id && id !== C.chatId && !kept.has(id) && !CM.idOf(id)) C.ahead = setTimeout(() => call("codoh_ahead", id), 80);
  }

  /* ---------- Earlier prompts with ↑, and a draft per chat (story 313) ---------- */

  const drafts = RP.drafts("abdoh.codoh.drafts");

  /* What the box has, kept for its chat: a moment after each change, so it's there too when
     Codoh was closed. Not while dictating: those words aren't final. */
  function keepDraft() {
    clearTimeout(C.draftTimer);
    C.draftTimer = 0;
    const box = $("#cx-input");
    if (box && C.reply && !C.dictating && !C.editing && box.dataset.chat === C.chatId) drafts.keep(C.chatId, typedMessage(), C.attachments);
  }

  function draftSoon() {
    if (!C.draftTimer) C.draftTimer = setTimeout(keepDraft, 400);
  }

  /* This chat's earlier messages with ↑. */
  const recall = RP.recall({
    list: () => [...C.items.values()].filter((i) => i.kind === "user" && !i.answer_to && i.state !== "queued" && String(i.text || "").trim())
      .map((i) => i.text).reverse(),
    typed: () => typedMessage(),
    show: (text) => { if (text) C.reply.set(text, true); else C.reply.clear(); },  // a recalled "@file" or "/command" doesn't open its list
  });

  async function folderGit(folder) {
    const info = await call("codoh_folder", folder);
    if (!info || !C.chat || C.chat.folder !== folder) return;
    C.git[folder] = info.git;
    drawGitChips(info.git);
    if (info.git && info.git.each) showRepos(folder, info.git.each);
  }

  /* The numbers beside the repositories, when Changes shows this folder. */
  function showRepos(folder, repos) {
    if (C.changesFolder !== folder || JSON.stringify(repos) === JSON.stringify(C.repos)) return;
    C.repos = repos;
    drawRepoTree();
  }

  function nearBottom() {
    const s = $("#cx-scroll");
    return !s || s.scrollHeight - s.scrollTop - s.clientHeight < 160;
  }

  /* ---------- T3 Code-inspired parallel multi-agent stage board (Story 223) ---------- */

  function ensureStageBoard(thread, item) {
    const key = `${item.run_id || "r"}-stage-${item.stage != null ? item.stage : 0}`;
    let board = thread.querySelector(`.cx-stage-board[data-stage-key="${key}"]`);
    if (!board) {
      board = el("div", { class: `cx-stage-board ${C.stageView}`, "data-stage-key": key },
        el("div", { class: "cx-stage-bar" },
          el("div", { class: "cx-stage-pills" }),
          el("div", { class: "cx-stage-view" },
            el("button", { type: "button", class: C.stageView === "split" ? "on" : "", title: "Watch all agents side by side",
              onclick: () => setStageView("split") }, icon("columns", "small"), "Side-by-side"),
            el("button", { type: "button", class: C.stageView === "tabs" ? "on" : "", title: "Focus one agent at a time",
              onclick: () => setStageView("tabs") }, icon("tabs", "small"), "Tabs"))),
        el("div", { class: "cx-stage-panes" }));
      thread.append(board);
    }
    return board;
  }

  function setStageView(mode) {
    C.stageView = mode === "tabs" ? "tabs" : "split";
    store("abdoh.codoh.stageView", C.stageView);
    $$(".cx-stage-board").forEach((board) => {
      board.classList.toggle("split", C.stageView === "split");
      board.classList.toggle("tabs", C.stageView === "tabs");
      const btns = board.querySelectorAll(".cx-stage-view button");
      if (btns[0]) btns[0].classList.toggle("on", C.stageView === "split");
      if (btns[1]) btns[1].classList.toggle("on", C.stageView === "tabs");
    });
  }

  function refreshStageBoard(board) {
    if (!board) return;
    const key = board.dataset.stageKey;
    const panes = [...board.querySelectorAll(":scope > .cx-stage-panes > .cx-step")];
    if (!panes.length) return;
    let activeId = C.stageTab.get(key);
    if (!activeId || !panes.some((p) => p.dataset.step === activeId)) {
      activeId = panes[0].dataset.step;
      C.stageTab.set(key, activeId);
    }
    panes.forEach((p) => {
      p.classList.toggle("tab-active", p.dataset.step === activeId);
      const by = (C.items.get(p.dataset.step) || {}).by;
      if (by) p.dataset.lane = window.Logos.of(by);  // its colour along the top
    });
    const pills = board.querySelector(".cx-stage-pills");
    if (!pills) return;
    pills.replaceChildren(...panes.map((pane) => {
      const it = C.items.get(pane.dataset.step) || {};
      const by = it.by || {};
      const state = it.state || "running";
      const live = state === "done" ? `Done · ${elapsed(it.seconds)}` : it.worker_status || STEP_STATE[state] || "Working";
      return el("button", {
        type: "button",
        class: `cx-agent-pill ${state}${pane.dataset.step === activeId ? " active" : ""}`,
        title: it.task || "",
        onclick: () => {
          C.stageTab.set(key, pane.dataset.step);
          refreshStageBoard(board);
          if (C.stageView === "split") pane.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "nearest" });
        },
      }, state === "running" ? works.wear(el("span", { class: `cx-dot ${by.agent || "claude"} running` })) : el("span", { class: `cx-dot ${by.agent || "claude"}` }),
      el("b", {}, it.name || modelName(by)),
      el("small", {}, live));
    }));
  }

  function pendingNode(text, attachments = []) {
    return el("div", { class: "cx-msg user routed deciding sending" },
      el("div", { class: "cx-bubble" },
        ...saidNodes(text),
        attachments.length
          ? el("div", { class: "cx-msg-atts" }, attachments.map((a) => el("span", { class: "cx-msg-att" },
            icon(a.kind === "image" ? "image" : "file", "small"), a.name)))
          : null),
      el("div", { class: "cx-react deciding" },
        el("span", { class: "cx-react-emoji", "aria-hidden": "true" }, "…"),
        el("span", {}, "Deciding…")));
  }

  function placeSending(thread) {
    if (!thread) return;
    const work = $("#cx-working");
    for (const entry of C.sending) {
      if (entry.chatId !== C.chatId) continue;
      if (work && work.parentNode === thread) thread.insertBefore(entry.node, work);
      else thread.append(entry.node);
    }
  }

  function apply(result, first = false) {
    const thread = $("#cx-thread");
    if (!thread) return;
    const stick = first || nearBottom();
    const wasRunning = C.running;
    C.running = result.running;
    C.status = result.status;
    C.began = performance.now() / 1000 - (result.seconds || 0);
    C.rev = result.rev;
    C.mark = result.mark || "";
    if ("context" in result) { C.context = result.context || null; drawContext(); }
    const workedIn = C.chat && C.chat.folder;
    if (result.chat) {
      const renamed = C.chat && result.chat.title !== C.chat.title;
      const modeChanged = C.chat && result.chat.mode !== C.chat.mode;
      const effortChanged = C.chat && (result.chat.effort || "") !== (C.chat.effort || "");
      const modelChanged = C.chat && ["model", "agent", "account"].some((k) => k in result.chat && result.chat[k] !== C.chat[k]);
      C.chat = { ...C.chat, ...result.chat };
      drawGoal();
      if (renamed) { showName(C.chat.title); refreshState(); }
      if (modeChanged || effortChanged || (modelChanged && !C.queueTarget)) fillPills();  // by voice or the phone
    }
    copyBar(result.copy, workedIn);
    const paneState = new Map();
    for (const pane of thread.querySelectorAll(".cx-stage-board .cx-step")) {
      paneState.set(pane, {
        top: pane.scrollTop,
        atEnd: pane.scrollHeight - pane.scrollTop - pane.clientHeight < 60,
      });
    }
    const touchedBoards = new Set();
    const touchedPanes = new Set();
    // all of them first: a card can show what comes after it (an approval's notes, story 240)
    // Drop optimistic pre-send bubbles whose backend call finished right before inserting real items.
    if (C.sending.some((s) => s.done && s.chatId === C.chatId)) {
      C.sending = C.sending.filter((s) => {
        if (s.done && s.chatId === C.chatId) { s.node.remove(); return false; }
        return true;
      });
    }
    // an edit or a command may have changed files: the chip and Changes look again at their next turn
    if (!first && result.items.some((i) => i.kind === "tool" && ["edit", "write", "command"].includes(i.kind_of) && i.status !== "running")) C.gitForce = true;
    const before = new Map(result.items.map((item) => [item.id, C.items.get(item.id)]));
    for (const item of result.items) {
      if (!C.items.has(item.id)) { C.at.set(item.id, C.order.length); C.order.push(item.id); }
      C.items.set(item.id, item);
    }
    if (first) C.above = partBefore(C.order.length, PART);
    const sideParents = new Set(), boxesAt = new Set();
    for (const item of result.items) {
      if (item.kind === "thread") {  // it's in the answer it's about, not in the row
        if (!before.get(item.id)) C.boxes.set(item.parent, [...(C.boxes.get(item.parent) || []), item.id]);
        boxesAt.add(item.parent);
        continue;
      }
      if (C.at.get(item.id) < C.above) continue;  // further up than what's drawn
      const known = before.get(item.id);
      if (item.kind === "side" && attachedTo(item) && !result.items.some((i) => i.id === item.parent)) sideParents.add(item.parent);
      if (known && known.kind === "assistant" && item.kind === "assistant") {
        const node = C.nodes.get(item.id);
        const body = node && node.querySelector(".cx-ai-body");
        if (body) {
          if (known.text !== item.text) { rewrite(body, item.text); boxesAt.add(item.id); }
          drawMyReact(item);
          const pane = node.closest(".cx-stage-board .cx-step");
          if (pane) touchedPanes.add(pane);
          continue;
        }
      }
      if (!known || !C.nodes.get(item.id)) { put(item, thread, touchedBoards, touchedPanes); continue; }
      const node = itemNode(item);
      const old = C.nodes.get(item.id);
      if (item.kind === "step" && old.classList.contains("cx-step")) {
        // Update the step header and trailing state in place so scrolling inside parallel panes
        // and active text selection are never reset to the top on every status update.
        const wasTabActive = old.classList.contains("tab-active");
        old.className = node.className + (wasTabActive ? " tab-active" : "");
        const oldHead = old.querySelector(":scope > .cx-step-head");
        const newHead = node.querySelector(":scope > .cx-step-head");
        if (oldHead && newHead) oldHead.replaceWith(newHead);
        const oldCtrl = old.querySelector(":scope > .cx-pane-controls");
        const newCtrl = node.querySelector(":scope > .cx-pane-controls");
        if (oldCtrl && newCtrl) oldCtrl.replaceWith(newCtrl);
        else if (!oldCtrl && newCtrl && newHead) newHead.after(newCtrl);
        const body = old.querySelector(":scope > .cx-step-body");
        if (body) {
          while (body.nextSibling) body.nextSibling.remove();
          const newBody = node.querySelector(":scope > .cx-step-body");
          while (newBody && newBody.nextSibling) old.append(newBody.nextSibling);
        }
        const board = old.closest(".cx-stage-board");
        if (board) touchedBoards.add(board);
        continue;
      }
      if (old.classList.contains("open") && !node.classList.contains("open") && node.querySelector(".cx-tool-head")) {
        node.querySelector(".cx-tool-head").click();
      }
      old.replaceWith(node);
      const pane = node.closest(".cx-stage-board .cx-step");
      if (pane) touchedPanes.add(pane);
      const board = node.closest(".cx-stage-board");
      if (board) touchedBoards.add(board);
      drawn(item.id, node);
    }
    boxesAt.forEach(placeBoxes);
    for (const id of sideParents) {
      const old = C.nodes.get(id);
      if (!old) continue;
      const node = itemNode(C.items.get(id));
      old.replaceWith(node);
      drawn(id, node);
    }
    for (const board of touchedBoards) refreshStageBoard(board);
    for (const pane of touchedPanes) {
      const prev = paneState.get(pane);
      if (prev && prev.atEnd && pane.scrollHeight > pane.clientHeight) {
        pane.scrollTop = pane.scrollHeight;
      } else if (prev) {
        pane.scrollTop = prev.top;
      }
    }
    groupAllSteps();
    const hasSending = C.sending.some((s) => s.chatId === C.chatId);
    const start = $("#cx-start");
    if (!C.items.size && !hasSending && !start) thread.append(emptyThread());
    if ((C.items.size || hasSending) && start) start.remove();
    working(thread);
    placeSending(thread);
    drawLanes(thread);
    C.paused = Boolean(result.paused);
    queueStrip(result.queue_items || result.queued || []);
    laterStrip(result.later || []);
    if (wasRunning !== C.running) {
      if (!C.running) C.route = "auto";  // the pill's choice lasts one reply
      if (!C.running && C.queueTarget) {
        C.queueTarget = null;
        refreshComposer(false);
      }
      updateSend();
      if (!C.running) {
        window.dispatchEvent(new CustomEvent("codoh:reply-done", { detail: { id: C.chatId, folder: C.chat.folder } }));  // mods (story 325)
        refreshState();
        folderGit(C.chat.folder);
        C.treeCache.clear();
        if (C.changesOpen) refreshInspector();
      }
    }
    // a new chat has no end to follow, and with nothing new the page stays where you scrolled it
    for (const s = $("#cx-scroll"); first && C.above && s.scrollHeight < 2.5 * s.clientHeight;) drawAbove();
    if (stick && !$("#cx-start") && (first || result.items.length || wasRunning !== C.running)) { const s = $("#cx-scroll"); if (s) s.scrollTop = s.scrollHeight; }
    drawJump(result.items.some((i) => i.kind !== "thread") && !first);
    if (result.items.length) findAgain("chat");
    drawAgents();
    drawPlace();
    noteModels(result.models_key, away());
  }

  const drawGoal = () => window.CodohWorkbench.goal($("#cx-goal"), C.chat);

  const askModels = () => call("codoh_models", false, C.chat ? C.chat.id : "");

  /* A model list changed (a new model, an agent that updated): ask for the lists again, so the
     menu and the pill have them before it's opened. */
  async function noteModels(told, place = "") {
    const key = `${place}|${told}`;
    if (!told || place !== away() || key === C.modelsKey) return;  // (another computer has its own)
    C.modelsKey = key;
    const fresh = await askModels();
    if (!fresh || key !== C.modelsKey) return;
    C.models = fresh;
    fillPills();
  }

  /* ---------- messages for later (ABDOH_EPIC_27.md) ---------- */

  /* A right-click on a button, or holding it: `run`, and no click then. */
  function holdFor(button, run) {
    let timer = 0, held = false;
    const off = () => clearTimeout(timer);
    button.addEventListener("pointerdown", (e) => { held = false; off(); if (e.button === 0) timer = setTimeout(() => { held = true; run(button); }, 550); });
    for (const over of ["pointerup", "pointerleave", "pointercancel"]) button.addEventListener(over, off);
    button.addEventListener("click", (e) => { if (held) { held = false; e.stopImmediatePropagation(); e.preventDefault(); } }, true);
    button.addEventListener("contextmenu", (e) => { e.preventDefault(); off(); if (!held) run(button); });
  }

  /* Right-click or hold Send: when the message in the box goes. */
  async function laterMenu(anchor) {
    const chatId = C.chatId;
    if (!chatId || C.editing || (!typedWords() && !C.attachments.length)) return;
    if (away() && !knows(C.chat.folder, "later")) { toast(`Update Codoh on ${CM.nameOf(away())} for this.`, true); return; }
    const got = await call("codoh_later_times", chatId);
    if (C.chatId !== chatId || !anchor.isConnected) return;
    popover(anchor, [{ title: "Send later", options: [
      ...CodohLater.times((got && got.reset) || 0).map((t) => ({ label: t.label, line: t.line, icon: "clock", run: () => sendAt(t.at) })),
      { label: "Pick a time…", icon: "pencil", run: async () => { const pick = await askTime("Send it at", Date.now() / 1000 + 3600); if (pick) sendAt(pick.at); } },
    ] }], "up", "later");
  }

  /* A day and a time (and, for one that waits, its words). */
  function askTime(title, at, text = null) {
    return new Promise((resolve) => {
      const time = When.field({ cls: "input", value: CodohLater.field(at), min: CodohLater.field(Date.now() / 1000), inline: true });
      const words = text === null ? null : el("textarea", { class: "input", rows: 4, "aria-label": "The message" });
      if (words) words.value = text;
      let done = false;
      const finish = (value) => { if (!done) { done = true; resolve(value); dialog.close(); } };
      const dialog = openModal({ title, body: el("div", { class: "cx-later-form" }, words, time), onClose: () => finish(null),
        actions: [el("div", { class: "spacer" }), el("button", { class: "btn", type: "button", onclick: () => finish(null) }, "Cancel"),
          el("button", { class: "btn primary", type: "button", onclick: () => { if (time.value) finish({ at: CodohLater.read(time.value), text: words && words.value.trim() }); else time.focus(); } }, words ? "Save" : "Send then")] });
      time.focus();
    });
  }

  async function sendAt(at) {
    const chatId = C.chatId, text = typedMessage().trim(), files = [...C.attachments];
    if (!chatId || (!text && !files.length)) return;
    const target = C.running && C.queueTarget ? `${C.queueTarget.account}:${C.queueTarget.model}` : "";
    C.reply.clear();
    C.attachments = [];
    renderAttachments();
    updateSend();
    keepDraft();
    const done = await call("codoh_send_later", chatId, text, at, files, target);
    if (!done || !done.ok) {
      toast((done && done.error) || "Couldn't keep it for later.", true);
      if (C.chatId !== chatId) { drafts.back(chatId, text, files); return; }  // it waits in its own chat
      C.reply.set(RP.before(text, typedMessage()), true);
      C.attachments = [...files, ...C.attachments].slice(0, RP.FILES);
      renderAttachments();
      updateSend();
      return;
    }
    if (C.chatId === chatId) poll(true);
    refreshState();
  }

  /* Over the box: "Goes at 2 AM", and what's worth knowing about it. */
  function laterStrip(list) {
    const strip = $("#cx-later"), chatId = C.chatId;
    if (!strip) return;
    const asks = Boolean(C.chat && C.chat.mode === "ask"), key = JSON.stringify([list, asks]);
    if (strip.dataset.key === key) return;
    strip.dataset.key = key;
    strip.hidden = !list.length;
    const act = async (m, op, value = null) => {
      const done = await call("codoh_later_do", chatId, m.id, op, value);
      if (!done || !done.ok) toast((done && done.error) || "That didn't work.", true);
      if (C.chatId === chatId) poll(true);
      if (["now", "at", "drop"].includes(op)) refreshState();
      return done || {};
    };
    const tick = (m, op, words) => el("label", { class: "cx-later-tick" }, el("input", { type: "checkbox", checked: Boolean(m[op]), onchange: (e) => act(m, op, e.currentTarget.checked) }), words);
    const button = (label, run, cls = "") => el("button", { class: `btn small ${cls}`, type: "button", onclick: run }, label);
    strip.replaceChildren(...list.map((m) => {
      return el("div", { class: `cx-later-item${m.missed ? " missed" : ""}` },
        el("div", { class: "cx-later-row" }, icon("clock", "small"),
          el("b", {}, m.why ? "It couldn't go." : m.missed ? CodohLater.wasFor(m.at) : `Goes ${CodohLater.said(m.at)}`),
          el("span", { class: "cx-queue-text", title: m.text }, ...queueWords(m.text)),
          m.files ? el("small", {}, `+${plural(m.files, "file")}`) : null,
          button(m.missed ? "Send now" : "Now", () => act(m, "now"), m.missed ? "primary" : ""),
          button("Change", async () => {
            const pick = await askTime("Change it", Math.max(m.at, Date.now() / 1000 + 3600 * (m.missed ? 1 : 0)), m.text);
            if (!pick) return;
            if (pick.text && pick.text !== m.text) await act(m, "text", pick.text);
            if (CodohLater.field(pick.at) !== CodohLater.field(m.at)) await act(m, "at", pick.at);
          }),
          el("button", { class: "cx-icon-btn", type: "button", title: "Don't send it", "aria-label": "Don't send it", onclick: async () => {
            const done = await act(m, "drop");
            if (done.undo) undoToast("It won't be sent.", async () => { if (await undelete(done.undo) && C.chatId === chatId) poll(true); });
          } }, icon("x", "small"))),
        m.why ? el("div", { class: "cx-later-note" }, m.why) : null,
        !m.missed && (m.sleeps || m.wake) ? el("div", { class: "cx-later-note" }, "Your computer may sleep by then. ", tick(m, "wake", "Wake it up for this")) : null,
        !m.missed && asks ? el("div", { class: "cx-later-note" }, "It may wait for your OK. ", tick(m, "auto", "Let it change files by itself, for this message")) : null);
    }));
  }

  /* Messages sent while Codoh works: they wait here, numbered. Each can be edited (double-click),
     dragged to another place, sent now (added to the running task) or removed (story 240). */
  function queueStrip(queued) {
    const strip = $("#cx-queue");
    if (!strip) return;
    const items = (queued || []).map((q) => (typeof q === "string" ? { id: "", text: q, target: null, attachments: [] } : q));
    C.queued = items;
    const edit = C.editing && C.editing.chatId === C.chatId ? C.editing : null;
    if (edit && !edit.saving && !items.some((q) => q.id === edit.id)) { keepWords(edit, edited(edit)); return; }
    strip.hidden = !items.length;
    strip.classList.toggle("paused", C.paused && !(C.chat && C.chat.goes_on_at));
    if (!items.length) { strip.replaceChildren(); return; }
    const nodes = [];
    const clear = el("button", { class: "btn small", type: "button", onclick: async () => { closeEdit(); await call("codoh_queue_clear", C.chatId); poll(true); } }, "Clear");
    if (C.paused && C.chat && C.chat.goes_on_at) {
      nodes.push(el("div", { class: "cx-queue-head" }, icon("clock", "small"),
        el("span", {}, `${plural(items.length, "message")} follow${items.length === 1 ? "s" : ""} when it goes on`), el("span", { class: "spacer" }), clear));
    } else if (C.paused) {
      nodes.push(el("div", { class: "cx-queue-head" }, icon("stop", "small"),
        el("span", {}, `Stopped. ${plural(items.length, "message")} wait${items.length === 1 ? "s" : ""}`), el("span", { class: "spacer" }),
        el("button", { class: "btn small primary", type: "button", onclick: async () => { await call("codoh_queue_resume", C.chatId); poll(true); } }, "Send next"), clear));
    } else if (items.length > 1) {
      nodes.push(el("div", { class: "cx-queue-head" }, icon("clock", "small"),
        el("span", {}, `${items.length} queued · they go together when this reply ends`), el("span", { class: "spacer" }), clear));
    }
    items.forEach((q, n) => {
      const editing = Boolean(edit && edit.id === q.id);
      const row = el("div", { class: `cx-queue-item${q.now ? " now" : ""}${editing ? " editing" : ""}`, draggable: q.id ? "true" : "false", "data-id": q.id },
        q.id ? el("span", { class: "cx-queue-grip", title: "Drag to reorder" }, icon("grip", "small")) : null,
        el("small", { class: "cx-queue-n" }, q.now ? "Next" : `#${n + 1}`),
        q.target ? el("span", { class: "cx-queue-target", title: `Queued for ${q.target.name}` },
          el("span", { class: `cx-dot ${q.target.agent || q.target.account}` }), q.target.name) : null,
        el("span", { class: "cx-queue-text", title: `${q.text}${q.id ? "\n\nDouble-click to edit" : ""}`, ondblclick: () => q.id && editQueued(q) }, ...queueWords(q.text)),
        (q.attachments || []).length ? el("small", {}, `+${q.attachments.length} file${q.attachments.length === 1 ? "" : "s"}`) : null,
        editing ? el("small", { class: "cx-queue-editing" }, "in the box below") : null,
        q.id && !q.now && C.running && !editing ? el("button", { class: "cx-icon-btn", type: "button", title: "Send now: add it to the running task",
          onclick: async () => { const r = await call("codoh_queue_send_now", C.chatId, q.id); if (r && !r.ok && r.error) toast(r.error, true); poll(true); } }, icon("bolt", "small")) : null,
        q.id && !editing ? el("button", { class: "cx-icon-btn", type: "button", title: "Edit", onclick: () => editQueued(q) }, icon("pencil", "small")) : null,
        q.id ? el("button", { class: "cx-icon-btn", type: "button", title: "Remove from queue",
          onclick: async () => { if (editing) closeEdit(); await call("codoh_queue_remove", C.chatId, q.id); poll(true); } }, icon("x", "small")) : null);
      if (q.id) {
        row.addEventListener("dragstart", (e) => { e.dataTransfer.setData("text/x-codoh-queue", q.id); row.classList.add("dragging"); });
        row.addEventListener("dragend", () => row.classList.remove("dragging"));
        row.addEventListener("dragover", (e) => { if ([...e.dataTransfer.types].includes("text/x-codoh-queue")) { e.preventDefault(); row.classList.add("drop-over"); } });
        row.addEventListener("dragleave", () => row.classList.remove("drop-over"));
        row.addEventListener("drop", async (e) => {
          e.preventDefault();
          row.classList.remove("drop-over");
          const moved = e.dataTransfer.getData("text/x-codoh-queue");
          if (moved && moved !== q.id) { await call("codoh_queue_move", C.chatId, moved, n); poll(true); }
        });
      }
      nodes.push(row);
    });
    strip.replaceChildren(...nodes);
  }

  /* A queued message in one line: what was said, and how many parts of an answer it's about. */
  function queueWords(text) {
    const { quotes, words } = RP.brief(text);
    if (!quotes) return [text];
    return [el("span", { class: "cx-queue-quotes" }, icon("quote", "small"), quotes > 1 ? String(quotes) : null), words];
  }

  /* A queued message is edited in the message box, with everything the box has: its files,
     mentions, dictation. What you were writing waits, and comes back after. The message waits
     too: the reply ending doesn't send the queue until the edit is saved or cancelled. */
  function editQueued(q) {
    if (!C.reply || !$("#cx-input")) return;
    if (C.dictating) { toast("Finish dictating first."); return; }
    if (C.editing) {
      if (C.editing.id === q.id) { focusComposer(); return; }
      leaveEdit();  // the other one is kept first
    }
    if (C.pending) dropTidy();
    keepDraft();  // what you were writing is kept, also if Codoh is closed meanwhile
    recall.stop();
    const edit = C.editing = { chatId: C.chatId, id: q.id, text: q.text, files: q.attachments || [], had: { text: typedMessage(), files: C.attachments } };
    const hold = () => call("codoh_queue_hold", edit.chatId, edit.id, true);
    hold();
    edit.holding = setInterval(hold, 60000);  // for as long as it's in the box
    fillBox(q.text, [...edit.files]);
    drawEditing();
    focusComposer();
  }

  function fillBox(text, files) {
    if (text) C.reply.set(text, true); else C.reply.clear();
    C.attachments = files;
    renderAttachments();
    updateSend();
  }

  /* What the box has now, and whether it's other than the queued message was. */
  function edited(edit) {
    const text = typedMessage().trim(), files = [...C.attachments];
    const names = (list) => list.map((f) => f.id).join();
    const newFiles = names(files) !== names(edit.files);
    return { text, files, newFiles, changed: Boolean(text || files.length) && (text !== edit.text || newFiles) };
  }

  const saveQueued = (edit, now) => (now.changed
    ? call("codoh_queue_edit", edit.chatId, edit.id, now.text, now.newFiles ? now.files : null)
    : call("codoh_queue_hold", edit.chatId, edit.id, false));

  /* The box is yours again: with what you were writing before, or what's given. */
  function closeEdit(text = null, files = null) {
    const edit = C.editing;
    if (!edit) return;
    C.editing = null;
    clearInterval(edit.holding);
    if (C.chatId === edit.chatId && C.reply) fillBox(text === null ? edit.had.text : text, files || edit.had.files);
    drawEditing();
    keepDraft();
  }

  function cancelEdit() {
    const edit = C.editing;
    if (!edit) return;
    closeEdit();
    call("codoh_queue_hold", edit.chatId, edit.id, false).then(() => poll(true));
  }

  /* Enter or the send button: it goes back to its place in the queue. */
  async function saveEdit() {
    const edit = C.editing;
    if (!edit || edit.saving) return;
    const now = edited(edit);
    if (!now.text && !now.files.length) return;
    edit.saving = true;
    const r = await saveQueued(edit, now);
    edit.saving = false;
    if (C.editing !== edit) return;  // cancelled, or another chat meanwhile
    if (r && !r.ok && r.gone) { keepWords(edit, now); return; }
    if (r && !r.ok && r.error) { toast(r.error, true); return; }  // "@gpt" may be several: still in the box
    if (r) closeEdit();
    poll(true);
  }

  /* It went (or was removed) before your changes were saved: they stay in the box. */
  function keepWords(edit, now) {
    if (!now.changed) { closeEdit(); return; }
    closeEdit(RP.before(now.text, edit.had.text), [...now.files, ...edit.had.files].slice(0, RP.FILES));
    toast("That queued message is gone already. Your changes stay in the box.", true);
  }

  /* Another chat, or another queued message, while one is edited: what it has now is kept. */
  function leaveEdit() {
    const edit = C.editing;
    if (!edit) return;
    const now = edited(edit);
    closeEdit();
    saveQueued(edit, now).then((r) => {
      if (r && !r.ok && now.changed) {
        drafts.back(edit.chatId, now.text, now.files);
        if (r.error) toast(r.error, true);
      }
      poll(true);
    });
  }

  function drawEditing() {
    const bar = $("#cx-editing");
    if (!bar) return;
    bar.hidden = !C.editing;
    if (C.editing) {
      bar.replaceChildren(icon("pencil", "small"), el("span", {}, "Editing a queued message"), el("span", { class: "spacer" }),
        el("button", { class: "btn small", type: "button", title: "Leave it as it was (Esc)", onclick: cancelEdit }, "Cancel"));
    } else bar.replaceChildren();
    queueStrip(C.queued);
    updateSend();
  }

  function working(thread) {
    let node = $("#cx-working");
    if (!C.running) { if (node) node.remove(); return; }
    const waiting = C.status === "Waiting for you";
    const text = waiting ? "Waiting for your answer above" : `${C.status || "Working"}…`;
    if (!node) node = el("div", { class: "cx-working", id: "cx-working" });
    node.classList.toggle("waiting", waiting);
    const there = stuckInCloud();
    const how = there ? `stop it on ${there.site || "its page"}` : "Esc to stop";
    node.replaceChildren(el("span", { class: "cx-orb" }), el("span", { class: "cx-shimmer" }, text), el("small", {}, runs(), ` · ${how}`));
    thread.append(node);
  }

  /* The open chat: the call waits in Codoh until something about it changes, so it's on the
     page at once, and a quiet chat costs nothing. What streams in is drawn a few times a second,
     and less often when drawing takes long (`took` ms). */
  const CHAT_WAIT = 20;  // seconds

  function schedule(took = 0, missed = false) {
    clearTimeout(C.timer);
    C.timer = 0;
    if (!C.visible || !C.chatId) return;
    // minimized: less often (Abdoh says what Codoh needs meanwhile)
    C.timer = setTimeout(() => poll(), document.hidden || missed ? 2000 : Math.min(400, Math.max(70, took * 8)));
  }

  async function poll(now = false) {
    clearTimeout(C.timer);
    C.timer = 0;
    if (!C.chatId || !C.visible || C.opening) return;
    const id = C.chatId, mine = ++C.asked;
    let took = 0, missed = true;
    try {
      const prevRev = C.rev;
      let result = await App.api.codoh_chat(id, prevRev, now ? 0 : CHAT_WAIT, C.mark);
      if (mine !== C.asked) return;  // a newer call has it all
      if (result && result.ok && id === C.chatId) {
        const start = performance.now();
        // If another pane/device rewound or deleted items, local count exceeds server count: reload cleanly.
        const added = (result.items || []).filter((item) => !C.items.has(item.id)).length;
        if (prevRev > 0 && typeof result.count === "number" && C.items.size + added > result.count) {
          result = await App.api.codoh_chat(id, 0, 0, "");
          if (mine !== C.asked || !result || !result.ok || id !== C.chatId) return;
          C.items = new Map(); C.boxes = new Map(); C.nodes = new Map(); C.order = []; C.at = new Map(); C.rev = 0;
          const th = $("#cx-thread");
          if (th) th.replaceChildren();
        }
        apply(result);
        took = performance.now() - start;
        missed = false;
      }
      const lost = Boolean(result && result.offline);
      if (id === C.chatId && lost !== C.lost) { C.lost = lost; drawPlace(); }
    } catch (e) { /* the next one tries again */ }
    if (mine === C.asked) schedule(took, missed);
  }

  document.addEventListener("visibilitychange", () => { if (!document.hidden && C.timer) poll(true); });

  /* How long the reply runs, counted here. */
  const runs = () => elapsed(Math.max(0, Math.round(performance.now() / 1000 - C.began)));

  setInterval(() => {
    const time = C.running && !document.hidden && $("#cx-working small");
    if (time) time.firstChild.data = runs();
  }, 1000);

  /* What's in the message box, sent. */
  function sendTyped(route = "") {
    if (C.editing) return saveEdit();  // a queued message, back to its place
    if (!C.chatId || !C.reply || (!typedWords() && !C.attachments.length)) return Promise.resolve();
    const text = typedMessage().trim();
    if (!C.attachments.length && !C.reply.any() && slashTyped(text)) return Promise.resolve();
    return send(text, route, true);
  }

  /* A message to the agent. `typed`: it's what the box has, which goes empty (and gets it back
     when it can't be sent); another one (Try again, a suggestion) leaves the box as it is, and
     has its own `files`. */
  async function send(text, route = "", typed = false, files = []) {
    const raw = String(text || "").trim();
    if (!C.chatId || (!raw && !typed)) return;
    const chatId = C.chatId;
    const input = $("#cx-input");
    const attachments = typed ? [...C.attachments] : files;
    const target = C.running && C.queueTarget ? `${C.queueTarget.account}:${C.queueTarget.model}` : "";
    const how = C.running && !target && route && route !== "auto" ? route : "";

    // Move the prompt out of the input box right away into a dotted "Deciding…" bubble until
    // the backend returns the real sent item, plan box, or route.
    if (typed) {
      if (input) C.reply.clear();
      C.attachments = [];
      renderAttachments();
      updateSend();
      keepDraft();
    }

    const bareMention = !attachments.length && /^@\S+$/.test(raw);
    const entry = bareMention ? null : { chatId, node: pendingNode(raw, attachments), done: false };
    const removeEntry = () => {
      if (!entry) return;
      C.sending = C.sending.filter((s) => s !== entry);
      entry.node.remove();
    };
    const restoreComposer = () => {
      if (C.chatId !== chatId) {  // another chat is open by now: it waits in its own
        if (typed) drafts.back(chatId, raw, attachments);
        return;
      }
      if (typed && C.reply) C.reply.set(RP.before(raw, typedMessage()), document.activeElement === $("#cx-input"));
      if (typed && attachments.length) { C.attachments = [...attachments, ...C.attachments].slice(0, RP.FILES); renderAttachments(); }
      const thread = $("#cx-thread");
      if (thread && !C.items.size && !C.sending.some((s) => s.chatId === chatId) && !$("#cx-start")) {
        thread.append(emptyThread());
      }
      updateSend();
    };
    const stay = wish("after_send", "end") === "stay" && !nearBottom();
    if (entry) {
      C.sending.push(entry);
      const start = $("#cx-start");
      if (start) start.remove();
      placeSending($("#cx-thread"));
      const scroller = $("#cx-scroll");
      if (stay) sentAway();
      else if (scroller) scroller.scrollTop = scroller.scrollHeight;
    }

    const result = await call("codoh_send", chatId, raw, attachments, target, how);
    if (!result) { removeEntry(); restoreComposer(); return; }
    if (!result.ok && (result.choices || []).length) {
      removeEntry();
      restoreComposer();
      whichModel(result, raw, typed, files);
      return;
    }
    if (!result.ok) {
      removeEntry();
      restoreComposer();
      toast(result.error, true);
      poll(true);
      return;
    }
    if (result.chat) {  // "@opus" alone: the chat goes on with it
      removeEntry();
      if (C.chatId === chatId) {
        C.chat = { ...C.chat, ...result.chat };
        configured();
      }
      return;
    }
    if (result.move) { CM.begun(result.move, chatId, result.to_name); removeEntry(); poll(true); return; }  // Codoh picked another computer
    if (entry) entry.done = true;
    if (C.chatId === chatId && !result.steps && !result.queued) {
      C.running = true;
      updateSend();
    }
    await poll(true);
    removeEntry();
    refreshState();
  }

  /* "@gpt fix it" and it's not clear which: the models it may be, and the message goes to the
     one picked. */
  function whichModel(result, text, typed, files) {
    const anchor = $("#cx-send") || $("#cx-input");
    popover(anchor, [{ title: "Which one?", options: result.choices.map((m) => ({
      label: m.name, line: paidBy(m), dot: m.agent,
      run: () => send(text.replace(`@${result.typed}`, `@${m.name}`), "", typed, files),
    })) }]);
  }

  /* `byKey`: Esc. A cloud task Codoh can't stop: the button opens its page; Esc only says so. */
  async function stop(byKey = false) {
    const there = stuckInCloud();
    if (there) {
      if (!byKey && there.url) call("open_link", there.url);
      toast(`Codoh can't stop ${agentName(there)}'s cloud task. Stop it on ${there.site || "its page"}${byKey ? ": the button opens it" : ""}.`);
      return;
    }
    const r = await call("codoh_stop", C.chatId);
    if (r && r.ok === false && r.error) toast(r.error, true);
    poll(true);
  }

  function rename(chat) {
    const input = el("input", { class: "input", value: chat.title, "aria-label": "Chat name", maxlength: 60 });
    const dialog = openModal({
      title: "Rename chat", body: input,
      actions: [el("div", { class: "spacer" }),
        el("button", { class: "btn", type: "button", onclick: () => dialog.close() }, "Cancel"),
        el("button", { class: "btn primary", type: "button", onclick: async () => {
          const result = await call("codoh_rename", chat.id, input.value);
          if (!result || !result.ok) return;
          dialog.close();
          if (C.chat && C.chatId === chat.id) { C.chat = { ...C.chat, title: input.value.trim() }; const t = $(".cx-title"); if (t) t.textContent = C.chat.title; }
          refreshState();
        } }, "Rename")],
    });
    setTimeout(() => { input.focus(); input.select(); }, 30);
  }

  /* A deleted chat is back with Undo, or from Settings → General for two weeks: it only asks when
     something would be lost (work that's going on, or an older Codoh on the other computer). */
  function removeChat(chat) {
    const working = chat.running || (C.chatId === chat.id && C.chat && C.chat.running);
    if (!working && CM.can(CM.idOf(chat.id), "undelete")) { deleteChat(chat); return; }
    const dialog = openModal({
      title: "Delete this chat?",
      body: el("p", {}, `“${chat.title}” goes from Codoh.${working ? " It's working, and will be stopped." : ""} Changes it made to your files stay.`),
      actions: [el("div", { class: "spacer" }),
        el("button", { class: "btn", type: "button", onclick: () => dialog.close() }, "Cancel"),
        el("button", { class: "btn danger-fill", type: "button", onclick: async () => {
          dialog.close();
          deleteChat(chat);
        } }, "Delete")],
    });
  }

  async function deleteChat(chat) {
    const result = await call("codoh_delete", chat.id);
    if (!result || !result.ok) { toast((result && result.error) || "Couldn't delete it.", true); return; }
    if (window.CodohBeside && window.CodohBeside.has(chat.id)) window.CodohBeside.close();
    const open = C.chatId === chat.id;
    const draft = setTimeout(() => drafts.keep(chat.id), 10000);  // what you were typing goes when Undo does
    if (open) { C.chat = null; C.chatId = ""; keepChat(""); }
    C.scrollPos.delete(chat.id);
    for (const key of [...C.termBuffers.keys()]) if (key.startsWith(`${chat.id}:`)) C.termBuffers.delete(key);
    await refreshState();
    if (open) render();
    if (!result.undo) { toast(`“${chat.title}” is deleted.`); return; }
    undoToast(`“${chat.title}” is deleted.`, async () => {
      clearTimeout(draft);
      if (await undelete(result.undo) && open && !C.chatId) openChat(chat.id);
    });
  }

  async function undelete(id) {
    const back = await call("codoh_undelete", id);
    if (!back || !back.ok) { toast((back && back.error) || "Couldn't bring it back.", true); return false; }
    await refreshState();
    return true;
  }

  async function show() {
    C.visible = true;
    if (UP) {  // the page around it has asked already
      Object.assign(C, UP.Codoh.known());
      CM.known(C.state);
      await openChat(C.chatId, { force: true });
      if (!C.chat) { UP.CodohBeside.close(); return; }
      watchFiles();
      CM.follow();
      return;
    }
    const [state, models] = await Promise.all([call("codoh_state"), call("codoh_models")]);
    C.state = state || { folders: [], chats: [], accounts: {} };
    C.models = models;
    C.modelsKey = `|${(state || {}).models_key || ""}`;
    CM.known(state);
    const known = C.chatId && (C.state.chats || []).some((c) => c.id === C.chatId);
    if (known && C.chat && C.chat.id === C.chatId && $("#cx-thread")) {
      const sideNode = $(".cx-side");
      if (sideNode) sideNode.replaceWith(side());
      restoreScroll();
      applySizes();
      poll(true);
      if (C.termOpen) syncTerminal(false);
    } else if (known) {
      await openChat(C.chatId, { force: true });
    } else {
      C.chat = null;
      render();
    }
    watchSetup();
    watchFiles();
    setTimeout(async () => {
      const place = away(), fresh = await askModels();
      if (fresh && place === away()) C.models = fresh;
    }, 4000);
    CM.follow();
  }

  function hide() {
    saveScroll();
    closeFind(false);
    if (C.dictating) finishDictation(true);
    C.visible = false;
    clearTimeout(C.timer);
    clearTimeout(C.setupTimer);
    clearTimeout(C.termTimer);
    clearTimeout(C.filesTimer);
    closeMenu();
  }

  // back from Explorer or an editor: the files panel checks the disk at once
  window.addEventListener("focus", () => { if (C.visible) { C.gitForce = true; watchFiles(true); } });
  document.addEventListener("visibilitychange", () => { if (C.visible && !document.hidden) watchFiles(true); });

  /* VS Code's keys while Codoh shows: Ctrl+B the chats list, Ctrl+Alt+B the panel, Ctrl+` the
     terminal; Esc leaves the whole-page panel. */
  document.addEventListener("mouseup", () => setTimeout(selectionChanged, 0));
  document.addEventListener("keyup", (e) => { if (e.shiftKey) selectionChanged(); });
  document.addEventListener("scroll", hideReplyButton, true);
  document.addEventListener("mousedown", (e) => {
    if (C.visible) C.area = e.target.closest && e.target.closest("#cx-pane-preview") ? "preview" : e.target.closest && e.target.closest("#cx-term") ? "term" : e.target.closest && e.target.closest("#cx-find") ? C.area : "chat";
  }, true);
  const noDialog = () => !document.querySelector(".modal");
  const inChat = () => C.visible && Boolean(C.chat);
  const inTerminal = () => C.termOpen && (document.activeElement && document.activeElement !== document.body ? Boolean(document.activeElement.closest("#cx-term")) : C.area === "term");
  const inPreview = () => inChat() && C.area === "preview" && C.changesOpen && C.inspectorTab === "preview" && Boolean(C.pv);
  const inPanel = () => inChat() && C.changesOpen && Boolean(document.activeElement && document.activeElement.closest && document.activeElement.closest("#cx-changes"));
  Keys.add(
    { id: "palette", group: "Codoh", label: "Search everything", keys: "ctrl+k", when: () => C.visible && noDialog(), run: () => openPalette() },
    { id: "new", group: "Codoh", label: "New chat in this project", keys: "ctrl+n", when: () => C.visible && noDialog(), run: () => newChat() },
    { id: "next", group: "Codoh", label: "The next chat that needs you", keys: "ctrl+j", when: () => C.visible && noDialog(), run: () => nextWanted() },
    { id: "beside", group: "Codoh", label: "Close the chat beside, or open it again", keys: "ctrl+\\", when: inChat,
      run: () => { need("beside.js").then(() => window.CodohBeside.toggle()); } },
    { id: "side", group: "Codoh", label: "Show or hide the chats", keys: "ctrl+b", when: inChat, run: () => toggleSide() },
    { id: "panel", group: "Codoh", label: "Show or hide the side panel", keys: "ctrl+alt+b", when: inChat,
      run: () => { if (C.changesOpen) closeInspector(); else openInspector(panelTab()); } },
    { id: "terminal", group: "Codoh", label: "Show or hide the terminal", keys: "ctrl+`", when: inChat, run: () => toggleTerminal() },
    { id: "quote", group: "The open chat", label: "Add what's selected to your message", keys: "ctrl+l", when: inChat, run: () => addSelected() },
    { id: "find", group: "The open chat", label: "Find in the chat, the open file or the terminal", keys: "ctrl+f", when: () => inChat() && noDialog(),
      run: () => openFind(C.area === "preview" && C.changesOpen && C.inspectorTab === "preview" ? "preview" : inTerminal() ? "term" : "chat") },
    { id: "find.next", group: "The open chat", label: "Next match", keys: "f3", when: () => inChat() && Boolean(C.find), run: () => findStep(1) },
    { id: "find.back", group: "The open chat", label: "Match before", keys: "shift+f3", when: () => inChat() && Boolean(C.find), run: () => findStep(-1) },
    { id: "tab.next", group: "Files", label: "Next open file", keys: "ctrl+tab", when: inPreview, run: () => pvMove(1) },
    { id: "tab.back", group: "Files", label: "Open file before", keys: "ctrl+shift+tab", when: inPreview, run: () => pvMove(-1) },
    { id: "tab.close", group: "Files", label: "Close the open file", keys: "ctrl+w", when: inPreview,
      run: () => { const g = pvGroup(); if (g && g.active) pvClose(C.pv.at, g.active); } },
    // the side panel's tab, never the whole window (story 303)
    { id: "refresh", group: "Files", label: "Read the side panel again", keys: ["f5", "ctrl+r"], when: inPanel, run: () => { refreshInspector(); } },
    { id: "shrink", fixed: true, group: "Files", label: "Leave the whole-page panel", keys: "esc", soft: true,
      when: () => inChat() && C.inspMax && !document.querySelector(".modal, .cx-menu"), run: () => { toggleExpand(false); } },
  );
  window.addEventListener("resize", () => { if (C.visible) applySizes(); });

  /* Two chats side by side: a key goes to the one you use, whichever page has the cursor; what the
     window has once (the list, Ctrl+K, Settings) is always done by the page around. */
  const ITS_OWN = new Set(["new", "panel", "terminal", "quote", "find", "find.next", "find.back"]);
  if (UP) {
    document.documentElement.classList.add("pane");
    const mine = (e) => { if (e.isTrusted !== false) UP.CodohBeside.use("beside"); };
    window.addEventListener("focus", mine);
    document.addEventListener("pointerdown", mine, true);
    Keys.share((s) => (ITS_OWN.has(s.id) ? undefined : UP.CodohKeys.run(s.id)));
  } else {
    window.CodohKeys = Keys;
    Keys.share((s) => {
      const page = ITS_OWN.has(s.id) && window.CodohBeside && window.CodohBeside.front() && window.CodohBeside.page();
      return page ? page.key(s.id) : undefined;
    });
  }

  registerPage("codoh", { show, hide });
  // Abdoh by voice: the page, the chat (a new one is in the list now too)
  window.Codoh = {
    chatsChanged,
    refresh: refreshState,
    tellShown,
    drawList,
    /* Two chats side by side, by voice: a chat's id, "swap" or "close". */
    beside: (what) => {
      const two = window.CodohBeside;
      if (what === "swap" || what === "close") { if (two) two[what](); return; }
      const chat = ((C.state || {}).chats || []).find((c) => c.id === what);
      if (chat) openBeside(chat);
    },
    refreshModels: () => { C.modelsKey = ""; askModels().then((fresh) => { if (fresh) { C.models = fresh; fillPills(); } }); },
    known: () => ({ state: C.state, models: C.models, modelsKey: C.modelsKey, chat: C.chatId }),
    /* For the two chats side by side (beside.js): what each page can do for the other. */
    show: openChat,
    key: Keys.run,
    goToMessage,
    palette: paletteOptions,
    folder: () => (C.chat || {}).folder || "",
    sizes: () => ({ side: (C.sideHidden && C.chat) || narrow() ? 0 : C.sideW, panel: C.changesOpen && C.chat && !narrow() ? C.inspW : 0 }),
    fit: applySizes,
    focus: () => { const input = $("#cx-input"); if (input) input.focus(); },
    leave: () => { keepDraft(); hide(); },
    endDictation: () => finishDictation(false),
    parts: { openInspector, openPart, openFilePreview, openWebPreview, showRun, showInTree },
    icon,
    actionToast,
    /* Your layout changed (arranging, by voice): the window shows it, with what you typed kept. */
    settingsChanged() { works.again(); },  // the ones the page goes by (PAGE)
    layoutChanged() {
      arrangeHead();
      arrangeTabs();
      arrangeBar();
      fillPills();
      arrangeTools();
      if (boxesReady) ChatBoxes.refresh();
      Arrange.parts(Object.keys(PARTS), CL.active());
      drawAgents();
      updateSend();
      drawList();
    },
    /* What Customize needs of the window (customize.js). */
    arranging: {
      parts: PARTS,
      chat: () => Boolean(C.chat),
      projects: projectsInPlace,
      hiddenProjects: hiddenInPlace,
      pill: (name) => barNode(name),
      tool: (place, name) => $(`#cx-thread [data-place="${place}"] [data-tool="${name}"]`),
      /* One of the simple parts (PARTS): the last that's in sight. */
      part: (place, name) => {
        const all = [...document.querySelectorAll(PARTS[place][name])].filter((n) => n.offsetWidth).reverse();
        const s = place === "done" || place === "said" ? $("#cx-scroll") : null, bar = s && $(".cx-composer");
        if (!s || !bar) return all.pop() || null;  // the first in the list
        const top = s.getBoundingClientRect().top + 20, bottom = bar.getBoundingClientRect().top - 200;
        return all.find((n) => { const y = n.getBoundingClientRect().top; return y > top && y < bottom; }) || all[0] || null;
      },
      panel: () => Boolean(C.changesOpen && C.chat),
      openPanel: openInspector,
      togglePanel: () => { if (C.changesOpen) closeInspector(); else openInspector(panelTab()); },
      menu: () => (C.menu && C.menu.menu.dataset.menu === "app" ? C.menu.menu : null),
      openMenu: () => appMenu({ currentTarget: [...document.querySelectorAll(".cx-app-menu")].find((b) => b.offsetWidth) }),
      closeMenu,
    },
    /* A newer Codoh is out (App.update): its name and its menu say so. */
    statusChanged,
    updateFound: () => {
      const brand = $(".cx-brand");
      if (brand) brand.replaceWith(side().querySelector(".cx-brand"));
      for (const button of document.querySelectorAll(".cx-app-menu")) button.classList.add("has-update");
    },
    /* The open chat (a call is about it: call.js, story 318B). */
    chatId: () => (window.CodohBeside && window.CodohBeside.front()) || C.chatId || "",
    /* A file in Preview (the demo's ?file=path:line, scripts/check_pages.py). */
    preview: (path, line = 1, tries = 0) => {
      if (!C.chat) { if (tries < 40) setTimeout(() => window.Codoh.preview(path, line, tries + 1), 80); return; }
      openFilePreview(path, line);
    },
    /* Codoh's own list for a box outside this page (Settings): again closes it. */
    list: (anchor, sections) => { if (C.menu && C.menu.anchor === anchor) closeMenu(); else popover(anchor, sections, "list"); },
    closeList: closeMenu,
    /* Text waiting in the message box (a theme's chat starts with it): the user goes on typing. */
    draft: (text, chatId = "", tries = 0) => {
      if (window.CodohBeside && window.CodohBeside.has(chatId)) { window.CodohBeside.page().draft(text, chatId, tries); return; }
      const ready = $("#cx-input") && C.reply && C.chat && (!chatId || (C.chat.id === chatId && C.chatId === chatId));
      if (!ready) { if (tries < 40) setTimeout(() => window.Codoh.draft(text, chatId, tries + 1), 80); return; }
      C.reply.set(text, true);
    },
    /* What's in the message box now. */
    typed: typedMessage,
    /* A part of an answer in the message box, as Reply puts it (the demo, scripts). */
    replyTo,
    open: (id) => {
      if (id && !C.visible) {  // it's still starting: with this one
        C.chatId = id;
        keepChat(id);
      }
      if (App.current === "codoh") {
        refreshState();
        if (id) go(id);
      } else {
        showPage("codoh");
      }
    },
  };
})();
