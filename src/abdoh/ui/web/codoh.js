/* Codoh: the coding assistant page. Open a folder, chat about the code with coding agents
   (Claude Code, ...) on your plans; Codoh reads, changes and runs things there, and asks first.
   Any model of any connected account can answer: pick it, or start a message with @ and its
   name. The logic lives in Python (abdoh/codoh); this draws it and polls for what changed. */
"use strict";

(() => {
  // The programs that work (an item's `by.agent`), and whose plan pays (`by.account`).
  const AGENT = { claude: "Claude Code", codex: "Codex", antigravity: "Antigravity", opencode: "OpenCode", chatgpt: "ChatGPT" };  // chatgpt: older chats' answers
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
  const ACCOUNT = { claude: "Claude", chatgpt: "ChatGPT", gemini: "Gemini", openrouter: "OpenRouter" };
  const agentName = (agent) => AGENT[agent] || "Codoh";
  const MODES = [
    ["ask", "Ask first", "Reads freely; asks before every change and command.", "shield"],
    ["auto_edit", "Auto-edit", "Changes files without asking; still asks before commands.", "pencil"],
    ["plan", "Plan only", "Changes nothing: reads, then proposes a plan.", "map"],
    ["full", "Full access", "Changes files and runs commands without asking.", "bolt"],
  ];
  const EFFORTS = [["", "Auto"], ["low", "Low"], ["medium", "Medium"], ["high", "High"], ["max", "Max"]];
  const SUGGESTIONS = [
    "Explain how this project is organized",
    "Find and fix a bug in the main code",
    "Write tests for the most important module",
    "Review my uncommitted changes",
    "Add a README that explains how to run it",
  ];
  const DOING = { read: "Read", search: "Searched", list: "Listed", edit: "Edited", write: "Wrote", command: "Ran", web: "Looked up", task: "Delegated", todo: "Planned", other: "Used" };
  const RUNNING = { read: "Reading", search: "Searching", list: "Listing", edit: "Editing", write: "Writing", command: "Running", web: "Looking up", task: "Delegating", todo: "Planning", other: "Using" };
  const ICONS = {
    codoh: '<path d="m8 7-5 5 5 5M16 7l5 5-5 5M13.5 4l-3 16"/>',
    folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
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
    todo: '<path d="M9 6h11M9 12h11M9 18h11"/><path d="m3.5 6 1 1 2-2M3.5 12l1 1 2-2M3.5 18l1 1 2-2"/>',
    other: '<circle cx="12" cy="12" r="9"/><path d="M12 8v5M12 16h.01"/>',
    check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    x: '<path d="M6 6l12 12M18 6 6 18"/>',
    chev: '<path d="m9 6 6 6-6 6"/>',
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
  };
  const icon = (name, cls = "") => el("span", { class: `cx-ico ${cls}`.trim(), html: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICONS[name] || ICONS.other}</svg>` });

  const C = {
    state: null, models: null, chatId: store("abdoh.codoh.chat") || "", chat: null,
    rev: 0, nodes: new Map(), items: new Map(), running: false, status: "", seconds: 0,
    timer: null, visible: false, git: {}, changesOpen: false, sideOpen: false, filter: "",
    renderAt: new Map(), menu: null, openSteps: new Set(),
  };

  /* ---------- small things ---------- */

  function ago(epoch) {
    const s = Math.max(0, Date.now() / 1000 - epoch);
    if (s < 60) return "now";
    if (s < 3600) return `${Math.floor(s / 60)}m`;
    if (s < 86400) return `${Math.floor(s / 3600)}h`;
    return `${Math.floor(s / 86400)}d`;
  }
  const short = (path) => String(path || "").replace(/^[A-Za-z]:\\Users\\[^\\]+/, "~");
  const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

  async function copy(text, what = "Copied.") {
    try { await navigator.clipboard.writeText(text); toast(what); } catch (e) { toast("Couldn't copy.", true); }
  }

  const groups = () => ((C.models || {}).accounts || []);
  const groupOf = (account) => groups().find((g) => g.account === account) || { models: [] };

  /* A model's name as people say it: "Opus" for {account: "claude", model: "opus"}. */
  function modelName(by) {
    const list = groupOf(by.account).models || [];
    const found = list.find((m) => m.id === by.model);
    if (found) return found.name;
    if (!by.model) return by.account === "claude" ? "Default" : (list[0] ? list[0].name : "Automatic");
    return by.model;
  }

  /* Loosely, as Python's agents/models.py: "Opus 5.5", "opus" and "claude-opus-5-5" are alike. */
  function norm(text) {
    let t = String(text || "").toLowerCase().split("/").pop().replace(/[^a-z0-9]/g, "");
    if (t.startsWith("claude") && t.length > 6) t = t.slice(6);
    return t;
  }

  /* The models of ready accounts whose name starts with or contains what's typed after @. */
  function mentionMatches(query) {
    const q = norm(query);
    const found = [];
    for (const g of groups()) {
      if (!g.ready) continue;
      for (const m of g.models || []) {
        if (m.id === "default") continue;
        const names = [norm(m.name), norm(m.id)];
        const at = q ? Math.min(...names.map((n) => (n.startsWith(q) ? 0 : n.includes(q) ? 1 : 9))) : 0;
        if (at < 9) found.push({ at, account: g.account, agent: g.agent, model: m.id, name: m.name, line: m.line || "" });
      }
    }
    return found.sort((a, b) => a.at - b.at).slice(0, 8);
  }

  /* ---------- Markdown, safely: text nodes only ---------- */

  const KEYWORDS = new Set(("and as async await break case catch class const continue def default del delete do elif else enum except export extends false finally fn for from func function go if impl import in interface is lambda let match mod mut new nil none not null or package pass private protected pub public raise return self static struct super switch this throw true try type typeof use var void while with yield None True False").split(" "));

  function highlight(code, lang) {
    const out = document.createDocumentFragment();
    const hashComments = /^(py|python|sh|bash|shell|ps1|powershell|ruby|rb|yaml|yml|toml|r|perl)$/i.test(lang || "");
    const re = hashComments
      ? /(#[^\n]*|"""[\s\S]*?"""|'''[\s\S]*?'''|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|\b\d+(?:\.\d+)?\b|\b[A-Za-z_]\w*\b)/g
      : /(\/\/[^\n]*|\/\*[\s\S]*?\*\/|<!--[\s\S]*?-->|`(?:\\.|[^`\\])*`|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|\b\d+(?:\.\d+)?\b|\b[A-Za-z_$][\w$]*\b)/g;
    let at = 0;
    for (const m of code.matchAll(re)) {
      if (m.index > at) out.append(code.slice(at, m.index));
      const t = m[0];
      let cls = "";
      if (/^(#|\/\/|\/\*|<!--)/.test(t)) cls = "tk-c";
      else if (/^["'`]/.test(t)) cls = "tk-s";
      else if (/^\d/.test(t)) cls = "tk-n";
      else if (KEYWORDS.has(t)) cls = "tk-k";
      out.append(cls ? el("span", { class: cls }, t) : t);
      at = m.index + t.length;
    }
    if (at < code.length) out.append(code.slice(at));
    return out;
  }

  function codeBlock(code, lang) {
    return el("div", { class: "cx-code" },
      el("div", { class: "cx-code-head" }, el("span", {}, lang || "code"),
        el("button", { class: "cx-icon-btn", title: "Copy", onclick: () => copy(code) }, icon("copy"))),
      el("pre", {}, el("code", {}, highlight(code, lang))));
  }

  function inline(text) {
    const out = document.createDocumentFragment();
    const re = /(`[^`\n]+`|\*\*[^*\n]+\*\*|__[^_\n]+__|\*[^*\s][^*\n]*\*|\[[^\]\n]+\]\((https?:\/\/[^)\s]+)\))/g;
    let at = 0;
    for (const m of text.matchAll(re)) {
      if (m.index > at) out.append(text.slice(at, m.index));
      const t = m[0];
      if (t.startsWith("`")) out.append(el("code", { class: "cx-inline" }, t.slice(1, -1)));
      else if (t.startsWith("**") || t.startsWith("__")) out.append(el("strong", {}, inline(t.slice(2, -2))));
      else if (t.startsWith("*")) out.append(el("em", {}, t.slice(1, -1)));
      else {
        const label = t.slice(1, t.indexOf("]"));
        const url = m[2];
        out.append(el("a", { href: "#", title: url, onclick: (e) => { e.preventDefault(); call("open_link", url); } }, label));
      }
      at = m.index + t.length;
    }
    if (at < text.length) out.append(text.slice(at));
    return out;
  }

  function markdown(text) {
    const root = el("div", { class: "cx-md" });
    const lines = String(text || "").replace(/\r/g, "").split("\n");
    let i = 0;
    while (i < lines.length) {
      const line = lines[i];
      const fence = line.match(/^\s*```\s*([\w+#.-]*)/);
      if (fence) {
        const body = [];
        i++;
        while (i < lines.length && !/^\s*```/.test(lines[i])) body.push(lines[i++]);
        i++;
        root.append(codeBlock(body.join("\n"), fence[1]));
        continue;
      }
      const head = line.match(/^(#{1,4})\s+(.*)/);
      if (head) { root.append(el(`h${Math.min(head[1].length + 2, 6)}`, {}, inline(head[2]))); i++; continue; }
      if (/^\s*([-*_])\s*\1\s*\1[\s\1]*$/.test(line)) { root.append(el("hr")); i++; continue; }
      if (/^\s*>/.test(line)) {
        const quote = [];
        while (i < lines.length && /^\s*>/.test(lines[i])) quote.push(lines[i++].replace(/^\s*>\s?/, ""));
        root.append(el("blockquote", {}, inline(quote.join(" "))));
        continue;
      }
      if (/^\s*\|.*\|\s*$/.test(line) && i + 1 < lines.length && /^\s*\|[\s:|-]+\|\s*$/.test(lines[i + 1])) {
        const cells = (row) => row.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
        const header = cells(line);
        i += 2;
        const rows = [];
        while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) rows.push(cells(lines[i++]));
        root.append(el("div", { class: "cx-table" }, el("table", {},
          el("thead", {}, el("tr", {}, header.map((h) => el("th", {}, inline(h))))),
          el("tbody", {}, rows.map((r) => el("tr", {}, r.map((c) => el("td", {}, inline(c)))))))));
        continue;
      }
      const bullet = line.match(/^(\s*)([-*+]|\d+[.)])\s+(.*)/);
      if (bullet) {
        const ordered = /\d/.test(bullet[2]);
        const list = el(ordered ? "ol" : "ul");
        while (i < lines.length) {
          const m = lines[i].match(/^(\s*)([-*+]|\d+[.)])\s+(.*)/);
          if (!m) {
            if (lines[i].trim() && /^\s{2,}/.test(lines[i]) && list.lastChild) { list.lastChild.append(" ", inline(lines[i].trim())); i++; continue; }
            break;
          }
          const task = m[3].match(/^\[([ xX])\]\s+(.*)/);
          const li = el("li", { class: m[1].length >= 2 ? "cx-sub" : null });
          if (task) li.append(el("span", { class: task[1] === " " ? "cx-check" : "cx-check on" }), inline(task[2]));
          else li.append(inline(m[3]));
          list.append(li);
          i++;
        }
        root.append(list);
        continue;
      }
      if (!line.trim()) { i++; continue; }
      const para = [];
      while (i < lines.length && lines[i].trim() && !/^\s*(```|#{1,4}\s|>|[-*+]\s|\d+[.)]\s|\|)/.test(lines[i])) para.push(lines[i++]);
      if (!para.length) para.push(lines[i++]);
      root.append(el("p", {}, inline(para.join(" "))));
    }
    return root;
  }

  /* ---------- diffs ---------- */

  function diffView(text, max = 400) {
    const box = el("div", { class: "cx-diff" });
    let oldNo = 0, newNo = 0, shown = 0;
    for (const line of String(text || "").split("\n")) {
      if (line.startsWith("---") || line.startsWith("+++") || line.startsWith("diff ") || line.startsWith("index ")) continue;
      if (shown++ > max) { box.append(el("div", { class: "cx-dl more" }, el("span"), el("span"), el("span", {}, "…"))); break; }
      const hunk = line.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@(.*)/);
      if (hunk) {
        oldNo = Number(hunk[1]); newNo = Number(hunk[2]);
        box.append(el("div", { class: "cx-dl hunk" }, el("span"), el("span"), el("span", {}, line)));
        continue;
      }
      if (line.startsWith("@@")) { box.append(el("div", { class: "cx-dl hunk" }, el("span"), el("span"), el("span", {}, line))); continue; }
      const kind = line[0] === "+" ? "add" : line[0] === "-" ? "del" : "ctx";
      const a = kind === "add" ? "" : oldNo ? oldNo++ : "";
      const b = kind === "del" ? "" : newNo ? newNo++ : "";
      box.append(el("div", { class: `cx-dl ${kind}` }, el("span", { class: "n" }, a), el("span", { class: "n" }, b),
        el("span", {}, line.slice(kind === "ctx" && line[0] !== " " ? 0 : 1) || " ")));
    }
    return box;
  }

  function counts(diff) {
    let added = 0, removed = 0;
    for (const line of String(diff || "").split("\n")) {
      if (line.startsWith("+") && !line.startsWith("+++")) added++;
      else if (line.startsWith("-") && !line.startsWith("---")) removed++;
    }
    return [added, removed];
  }

  const plusMinus = (added, removed) => el("span", { class: "cx-pm" },
    added ? el("b", { class: "plus" }, `+${added}`) : null, removed ? el("b", { class: "minus" }, `−${removed}`) : null);

  /* ---------- the chat's items ---------- */

  function toolNode(item) {
    const kind = item.kind_of || "other";
    const [added, removed] = item.diff ? counts(item.diff) : [0, 0];
    const state = item.status || "done";
    const mark = state === "running" ? el("span", { class: "cx-spin" })
      : state === "waiting" ? el("span", { class: "cx-wait-dot", title: "Waiting for you" })
        : state === "failed" ? icon("x", "bad") : state === "stopped" ? icon("stop", "faint") : icon("check", "good");
    const hasMore = !!(item.diff || item.output || (kind === "todo" && item.detail));
    const head = el("button", { class: "cx-tool-head", type: "button", "aria-expanded": "false" },
      icon(kind, "kind"),
      el("span", { class: "cx-tool-verb" }, (state === "running" || state === "waiting" ? RUNNING : DOING)[kind] || "Used"),
      el("span", { class: kind === "command" ? "cx-tool-title mono" : "cx-tool-title" }, item.title || item.tool),
      item.detail && kind !== "todo" ? el("span", { class: "cx-tool-detail" }, item.detail) : null,
      el("span", { class: "spacer" }),
      item.diff ? plusMinus(added, removed) : null,
      mark,
      hasMore ? icon("chev", "chev") : null);
    const node = el("div", { class: `cx-tool ${state}`, "data-kind": kind }, head);
    if (hasMore) {
      const body = el("div", { class: "cx-tool-body", hidden: true });
      head.addEventListener("click", () => {
        if (!body.childNodes.length) fillTool(body, item);
        body.hidden = !body.hidden;
        node.classList.toggle("open", !body.hidden);
        head.setAttribute("aria-expanded", String(!body.hidden));
      });
      node.append(body);
      if (C.items.get(item.id) && C.nodes.get(item.id) && C.nodes.get(item.id).classList.contains("open")) {
        fillTool(body, item); body.hidden = false; node.classList.add("open");
      }
    } else head.disabled = true;
    return node;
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
    if (item.diff) body.append(diffView(item.diff));
    if (item.output && !(item.diff && item.kind_of !== "command")) {
      body.append(el("div", { class: "cx-output" },
        el("button", { class: "cx-icon-btn", title: "Copy", onclick: () => copy(item.output) }, icon("copy")),
        el("pre", {}, item.output)));
    }
  }

  /* Claude asks the user something (AskUserQuestion): pick an option per question, or write
     your own answer. Sent back as {question: answer}. */
  function questionNode(item) {
    const questions = ((item.input || {}).questions || []).filter((q) => q && q.question);
    const waiting = item.state === "waiting";
    const picked = new Map(questions.map((q) => [q.question, new Set()]));
    const own = new Map();
    const who = agentName((item.by || C.chat || {}).agent);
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
        const button = el("button", { class: "cx-q-opt", type: "button", "aria-pressed": "false" },
          el("span", { class: "cx-q-mark" }, q.multiSelect ? icon("check") : null),
          el("span", { class: "cx-q-text" }, el("b", {}, o.label), o.description ? el("small", {}, o.description) : null));
        button.addEventListener("click", () => {
          const set = picked.get(q.question);
          if (q.multiSelect) set.has(o.label) ? set.delete(o.label) : set.add(o.label);
          else { set.clear(); set.add(o.label); other.value = ""; own.delete(q.question); }
          opts.querySelectorAll(".cx-q-opt").forEach((b) => {
            const on = set.has(b.querySelector("b").textContent);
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

  function askNode(item) {
    if (item.tool === "AskUserQuestion") return questionNode(item);
    const kind = item.kind_of || "command";
    const what = kind === "command" ? "run a command" : kind === "write" ? `create ${item.title}` : kind === "edit" ? `change ${item.title}` : `use ${item.tool}`;
    const waiting = item.state === "waiting";
    const node = el("div", { class: `cx-ask ${item.state}` },
      el("div", { class: "cx-ask-head" }, icon(kind === "command" ? "command" : "edit", "kind"),
        el("b", {}, `${agentName((item.by || C.chat || {}).agent)} wants to ${what}`),
        el("span", { class: "spacer" }),
        waiting ? el("span", { class: "cx-tag warn" }, "Needs you") : el("span", { class: `cx-tag ${item.state === "denied" ? "bad" : item.state === "expired" ? "" : "good"}` },
          { allowed: "Allowed", always: "Allowed for this chat", denied: "Denied", expired: "Not answered" }[item.state] || item.state)));
    if (item.description && item.description !== item.title) node.append(el("p", { class: "cx-ask-why" }, item.description));
    if (kind === "command") node.append(el("div", { class: "cx-ask-cmd mono" }, el("span", { class: "prompt" }, "›"), item.title));
    else if (item.diff) node.append(diffView(item.diff, waiting ? 160 : 24));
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
      node.append(el("div", { class: "cx-ask-actions" },
        el("button", { class: "btn primary small", type: "button", onclick: (e) => answer("allow", e.currentTarget) }, "Allow"),
        (item.suggestions || []).length ? el("button", { class: "btn small", type: "button", onclick: (e) => answer("always", e.currentTarget) }, label) : null,
        el("span", { class: "spacer" }),
        el("button", { class: "btn small danger", type: "button", onclick: (e) => answer("deny", e.currentTarget) }, "Deny")));
    }
    return node;
  }

  const AVATARS = {
    claude: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 2.5l1.6 6.3 6.2-2.2-4.4 5 4.4 5-6.2-2.2L12 21.5l-1.6-6.3-6.2 2.2 4.4-5-4.4-5 6.2 2.2z"/></svg>',
    codex: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><path d="M6.5 8l4 4-4 4"/><path d="M13 16.5h5"/></svg>',
    opencode: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round"><rect x="5" y="4" width="14" height="16" rx="2"/><path d="M9 9h6M9 13h6M9 17h3"/></svg>',
    antigravity: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 2c.6 5.2 4.8 9.4 10 10-5.2.6-9.4 4.8-10 10-.6-5.2-4.8-9.4-10-10 5.2-.6 9.4-4.8 10-10z"/></svg>',
    chatgpt: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 3.5 19.4 7.8v8.4L12 20.5 4.6 16.2V7.8z"/><path d="M12 8v8M8.5 10l7 4M15.5 10l-7 4"/></svg>',
  };

  function avatar(agent) {
    const kind = AVATARS[agent] ? agent : "claude";
    return el("span", { class: `cx-avatar ${kind}`, title: AGENT[agent] || "" }, el("span", { html: AVATARS[kind] }));
  }

  function itemNode(item) {
    switch (item.kind) {
      case "user":
        return el("div", { class: "cx-msg user" }, el("div", { class: "cx-bubble" }, userText(item.text)));
      case "assistant": {
        const by = item.by || {};
        const named = speakerChanged(item) && by.agent;
        return el("div", { class: `cx-msg ai${named ? " named" : ""}` }, avatar(by.agent),
          el("div", { class: "cx-ai-main" },
            named ? el("div", { class: "cx-ai-by" }, el("b", {}, by.model ? modelName(by) : agentName(by.agent)),
              el("small", {}, paidBy(by, !by.model))) : null,
            el("div", { class: "cx-ai-body" }, markdown(item.text))));
      }
      case "tool":
        return toolNode(item);
      case "approval":
        return askNode(item);
      case "note":
        return el("div", { class: "cx-note" }, el("span", {}, icon("note"), item.text));
      case "error":
        return el("div", { class: "cx-error" }, icon("alert"), el("div", {}, el("b", {}, "That didn't work"), el("p", {}, item.text)),
          el("button", { class: "btn small", type: "button", onclick: retry }, "Try again"));
      case "done":
        return el("div", { class: "cx-done" }, icon("check"), `${item.steps ? `All ${item.steps} steps done` : "Done"} in ${duration(item.seconds)}`);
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

  /* "Claude Code · your Claude plan"; just "your ChatGPT plan" when they're called the same. */
  function paidBy(by, agentShown = false) {
    const plan = `your ${ACCOUNT[by.account] || by.account} plan`;
    return agentShown || agentName(by.agent) === (ACCOUNT[by.account] || by.account) ? plan : `${agentName(by.agent)} · ${plan}`;
  }

  /* A message that starts with "@Opus 5.5": the name shows as the model it went to. */
  function userText(text) {
    const typed = String(text || "");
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

  /* An answer by someone other than the answer before it (or the first): it says who. */
  function speakerChanged(item) {
    const key = (by) => (by ? `${by.agent}:${by.account}:${by.model}` : "");
    let before = null;
    for (const other of C.items.values()) {
      if (other.id === item.id) break;
      if (other.kind === "assistant") before = other;
    }
    return !before || key(before.by) !== key(item.by);
  }

  function retry() {
    const users = [...C.items.values()].filter((i) => i.kind === "user");
    if (users.length) send(users[users.length - 1].text);
  }

  /* ---------- one task, several agents: the plan card and each step ---------- */

  const KINDS = {
    plan: ["Plan", "Reads only, then plans", "map"],
    review: ["Review", "Reads only, then checks", "search"],
    discuss: ["Discuss", "Reads only, then gives its view", "ask"],
    change: ["Change", "Makes the changes, as the chat's mode allows", "pencil"],
  };
  const STEP_STATE = { done: "Done", running: "Working", failed: "Failed", stopped: "Stopped", skipped: "Skipped", moved: "Moved on", waiting: "" };
  const RUN_STATE = { planned: "Ready to run", running: "Running", done: "All done", failed: "A step failed", stopped: "Stopped", cancelled: "Not run" };

  function duration(seconds) {
    const s = Math.round(seconds || 0);
    return s >= 60 ? `${Math.floor(s / 60)}m ${s % 60}s` : `${s}s`;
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
      title: g.name,
      options: g.ready ? (g.models || []).map((m) => ({
        label: m.name, id: m.id, dot: m.agent || g.agent, line: g.account === "openrouter" ? m.line || "" : "",
        selected: !!current && current.account === g.account && current.model === m.id,
        run: () => editStep(n, { model: `${g.account}:${m.id === "default" && g.account === "claude" ? "" : m.id}`, ...(member === null ? {} : { member }) }),
      })) : [],
      empty: g.ready ? ((g.models || []).length ? null : "Loading…") : (g.why || "Not connected."),
      search: g.search ? "Search OpenRouter's models" : "",
    }));
    const choices = (step.choices || []).map((m) => ({ label: m.name, dot: m.agent, line: paidBy(m), run: () => editStep(n, { model: `${m.account}:${m.model}` }) }));
    if (choices.length) sections.unshift({ title: `“${step.asked}” is one of these`, options: choices });
    popover(anchor, sections, "down");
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
        el("button", { class: "cx-pill", type: "button", disabled: !editable(step), title: `${m.name} (${agentName(m.agent)})`, onclick: (e) => stepModelMenu(e.currentTarget, n, step, i) },
          el("span", { class: `cx-dot ${m.agent}` }), m.name, perUse(m), editable(step) ? icon("down", "small") : null)]))
        : el("button", { class: `cx-pill${model ? "" : " warn"}`, type: "button", disabled: !editable(step),
        title: model ? `${model.name} (${agentName(model.agent)})` : "Pick a model",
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
        const fit = () => { task.style.height = "auto"; task.style.height = `${task.scrollHeight}px`; };
        task.addEventListener("input", fit);
        task.addEventListener("change", () => { if (task.value.trim() && task.value.trim() !== step.task) editStep(n, { task: task.value }); });
        requestAnimationFrame(fit);
      }
      const mark = step.state === "done" ? icon("check", "good") : step.state === "failed" ? icon("x", "bad")
        : step.state === "running" ? el("span", { class: "cx-orb small" }) : el("span", { class: "cx-run-n" }, String(n + 1));
      return el("li", { class: `cx-run-step ${step.state}` }, el("span", { class: "cx-run-mark" }, mark),
        el("div", { class: "cx-run-main" },
          el("div", { class: "cx-run-line" }, picker, kind, rounds,
            STEP_STATE[step.state] && !planned ? el("small", {}, STEP_STATE[step.state]) : null,
            el("span", { class: "spacer" }),
            planned && run.steps.length > 2 ? el("button", { class: "cx-icon-btn", type: "button", title: "Remove this step", onclick: () => editStep(n, { remove: true }) }, icon("x")) : null),
          task));
    });
    const node = el("div", { class: `cx-run ${run.state}` },
      el("div", { class: "cx-run-head" }, icon("list"), el("b", {}, `${run.steps.length} steps, one after another`),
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
        el("button", { class: "btn small", type: "button", onclick: () => stepAction("cancel") }, "Cancel"),
        el("button", { class: "btn small primary", type: "button", onclick: () => stepAction("run") }, icon("send"), `Run ${run.steps.length} steps`)));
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
    const folded = item.state === "done" || item.state === "skipped" || item.state === "moved";
    const open = C.openSteps.has(item.id);
    const [kindLabel] = KINDS[item.kind_of] || KINDS.change;
    const turn = item.state === "running" && item.speaker ? (item.speaker === "final" ? "Writing the agreed plan" : `${item.speaker}'s turn`) : "";
    const status = item.state === "done" ? `Done in ${duration(item.seconds)}` : turn || STEP_STATE[item.state] || "";
    const round = item.rounds && item.state !== "done" ? ` · round ${item.round} of ${item.rounds}` : "";
    const section = el("section", { class: `cx-step ${item.state}${folded && !open ? " folded" : ""}`, "data-step": item.id });
    const head = el("button", { class: "cx-step-head", type: "button", "aria-expanded": String(!folded || open),
      onclick: () => {
        if (!section.classList.contains("cx-step") || !folded) return;
        if (C.openSteps.has(item.id)) C.openSteps.delete(item.id); else C.openSteps.add(item.id);
        section.classList.toggle("folded", !C.openSteps.has(item.id));
        head.setAttribute("aria-expanded", String(C.openSteps.has(item.id)));
      } },
    avatar(by.agent),
    el("span", { class: "cx-step-who" }, el("small", {}, `Step ${item.n} of ${item.of} · ${kindLabel}${round}`),
      el("b", {}, folded && item.summary ? item.summary : item.name || modelName(by))),
    el("span", { class: "spacer" }),
    el("small", { class: "cx-step-state" }, item.state === "running" ? el("span", { class: "cx-orb small" }) : null, status),
    folded ? icon("chev", "cx-step-chev") : null);
    section.append(head);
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

  /* ---------- the page ---------- */

  function root() { return $("#codoh"); }

  function render() {
    const page = root();
    if (!page) return;
    page.replaceChildren(side(), main(), changesPanel(),
      el("div", { class: "cx-scrim", onclick: () => { C.sideOpen = false; page.classList.remove("side-open"); } }));
    page.classList.toggle("side-open", C.sideOpen);
    page.classList.toggle("changes-open", C.changesOpen && !!C.chat);
  }

  function side() {
    const state = C.state || { folders: [], chats: [] };
    const filter = C.filter.toLowerCase();
    const byFolder = new Map();
    for (const f of state.folders) byFolder.set(f.path, { folder: f, chats: [] });
    for (const chat of state.chats) {
      if (filter && !String(chat.title).toLowerCase().includes(filter)) continue;
      if (!byFolder.has(chat.folder)) byFolder.set(chat.folder, { folder: { path: chat.folder, name: chat.folder.split(/[\\/]/).pop(), exists: true }, chats: [] });
      byFolder.get(chat.folder).chats.push(chat);
    }
    const groups = [...byFolder.values()].filter((g) => g.chats.length || !filter);
    const search = el("input", { placeholder: "Search chats", "aria-label": "Search chats", value: C.filter });
    search.addEventListener("input", () => { C.filter = search.value; const list = $(".cx-projects"); if (list) list.replaceWith(side().querySelector(".cx-projects")); });
    return el("aside", { class: "cx-side" },
      el("div", { class: "cx-brand" },
        el("span", { class: "cx-logo" }, icon("codoh")),
        el("div", {}, el("b", {}, "Codoh"), el("small", {}, "Your coding assistant"))),
      el("button", { class: "cx-new", type: "button", onclick: () => newChat() }, icon("plus"), "New chat"),
      el("label", { class: "cx-find" }, icon("search"), search),
      el("div", { class: "cx-projects" }, groups.length ? groups.map(projectGroup)
        : el("p", { class: "cx-side-empty" }, filter ? "No chats match." : "Open a folder to start your first chat.")),
      el("button", { class: "cx-open", type: "button", onclick: openFolder }, icon("folder"), "Open a folder…"));
  }

  function projectGroup({ folder, chats }) {
    const menu = (e) => {
      e.stopPropagation();
      popover(e.currentTarget, [{ title: short(folder.path), options: [
        { label: "New chat here", icon: "plus", run: () => newChat(folder.path) },
        { label: "Open in VS Code", icon: "code", run: () => openEditor(folder.path) },
        { label: "Show in Explorer", icon: "folder", run: () => call("codoh_reveal", folder.path) },
        { label: "Remove from the list", icon: "x", run: async () => { await call("codoh_forget_folder", folder.path); refreshState(); } },
      ] }], "down");
    };
    return el("div", { class: folder.exists === false ? "cx-project gone" : "cx-project" },
      el("div", { class: "cx-project-head" },
        icon("folder"), el("span", { class: "cx-project-name", title: folder.path }, folder.name),
        el("button", { class: "cx-icon-btn", title: "New chat in this folder", type: "button", onclick: () => newChat(folder.path) }, icon("plus")),
        el("button", { class: "cx-icon-btn", title: "More", type: "button", onclick: menu }, icon("dots"))),
      chats.length ? chats.map((chat) => el("button", {
        class: chat.id === C.chatId ? "cx-chat active" : "cx-chat", type: "button",
        onclick: () => openChat(chat.id),
      }, el("span", { class: `cx-dot ${chat.agent}${chat.running ? " running" : ""}`, title: agentName(chat.agent) }),
      el("span", { class: "cx-chat-title" }, chat.title), el("small", {}, ago(chat.updated)))) : null);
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
      el("div", { class: "cx-hero-mark" }, el("span", { class: "cx-logo big" }, icon("codoh"))),
      el("h1", {}, "What are we building?"),
      el("p", { class: "cx-hero-lead" }, "Open a folder and talk to any of your AIs about your code. Codoh reads it, changes it and runs things there, and asks before anything risky."),
      el("button", { class: "btn primary cx-hero-open", type: "button", onclick: openFolder }, icon("folder"), "Open a folder"),
      state.folders.length ? el("div", { class: "cx-recent" },
        el("h3", {}, "Recent folders"),
        el("div", { class: "cx-recent-grid" }, state.folders.slice(0, 6).map((f) => el("button", {
          class: "cx-recent-card", type: "button", disabled: f.exists === false, onclick: () => newChat(f.path),
        }, icon("folder"), el("b", {}, f.name), el("small", {}, short(f.path)),
        el("span", { class: "cx-recent-count" }, plural((state.chats || []).filter((c) => c.folder === f.path).length, "chat")))))) : null,
      el("div", { class: "cx-plans" }, order.map(plan)),
      state.limited_until ? el("p", { class: "cx-hero-note" }, `Claude's limit is used up ${state.limited_text || "for now"}: ${meanwhile}.`) : null);
  }

  function chatView() {
    const chat = C.chat;
    const git = C.git[chat.folder];
    const title = el("button", { class: "cx-title", type: "button", title: "Rename", onclick: rename }, chat.title || "New chat");
    const head = el("header", { class: "cx-head" },
      el("button", { class: "cx-icon-btn cx-side-toggle", type: "button", title: "Chats", onclick: () => { C.sideOpen = !C.sideOpen; root().classList.toggle("side-open", C.sideOpen); } }, icon("side")),
      el("button", { class: "cx-chip", type: "button", title: `${chat.folder} (show in Explorer)`, onclick: () => call("codoh_reveal", chat.folder) },
        icon("folder"), chat.folder.split(/[\\/]/).pop()),
      git ? el("span", { class: "cx-chip quiet", title: "Git branch" }, icon("branch"), git.branch) : null,
      git ? el("button", { class: `cx-chip ${git.changed ? "warn" : "quiet"}${C.changesOpen ? " on" : ""}`, type: "button", title: "What changed", onclick: toggleChanges },
        icon("diff"), git.changed ? `${git.changed} changed` : "No changes") : null,
      el("span", { class: "spacer" }),
      title,
      el("button", { class: "cx-icon-btn", type: "button", title: "More", onclick: (e) => popover(e.currentTarget, [{ options: [
        { label: "Rename", icon: "pencil", run: rename },
        { label: "Open folder in VS Code", icon: "code", run: () => openEditor(chat.folder) },
        { label: "Show folder in Explorer", icon: "folder", run: () => call("codoh_reveal", chat.folder) },
        { label: "Delete this chat", icon: "x", danger: true, run: removeChat },
      ] }], "down") }, icon("dots")));
    const thread = el("div", { class: "cx-thread", id: "cx-thread" });
    const scroll = el("div", { class: "cx-scroll", id: "cx-scroll" }, thread);
    return [head, scroll, el("div", { class: "cx-queue", id: "cx-queue", hidden: true }), composer()];
  }

  function emptyThread() {
    const chat = C.chat;
    return el("div", { class: "cx-start", id: "cx-start" },
      el("span", { class: "cx-logo" }, icon("codoh")),
      el("h2", {}, `New chat in ${chat.folder.split(/[\\/]/).pop()}`),
      el("p", {}, `${agentName(chat.agent)} · ${modelName(chat)} · ${(MODES.find((m) => m[0] === chat.mode) || MODES[0])[1]}. Ask anything about this code, or let it make changes. Start a message with @ to ask another model.`),
      el("div", { class: "cx-suggest" }, SUGGESTIONS.map((s) => el("button", { class: "cx-suggestion", type: "button", onclick: () => send(s) }, s))));
  }

  function composer() {
    const chat = C.chat;
    const box = el("textarea", { id: "cx-input", rows: 1, placeholder: `Ask ${agentName(chat.agent)} to build, fix or explain something… (@ for another model)`, "aria-label": "Message Codoh", "aria-autocomplete": "list" });
    const resize = () => { box.style.height = "auto"; box.style.height = `${Math.min(box.scrollHeight, 240)}px`; };
    box.addEventListener("input", () => { resize(); updateSend(); mentionList(box); });
    box.addEventListener("click", () => mentionList(box));
    box.addEventListener("blur", () => setTimeout(() => closeMentions(), 120));
    box.addEventListener("keydown", (e) => {
      if (C.mention && mentionKey(e, box)) return;
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(box.value); }  // while it works: queued
      if (e.key === "Escape" && C.running) { e.preventDefault(); stop(); }
    });
    const mode = MODES.find((m) => m[0] === chat.mode) || MODES[0];
    const effort = EFFORTS.find((e) => e[0] === (chat.effort || "")) || EFFORTS[0];
    return el("footer", { class: "cx-composer" },
      el("div", { class: "cx-box" },
        el("div", { class: "cx-mentions", id: "cx-mentions", role: "listbox", hidden: true }),
        box,
        el("div", { class: "cx-bar" },
          el("button", { class: "cx-pill", type: "button", title: `Model: ${modelName(chat)} (${agentName(chat.agent)}, your ${ACCOUNT[chat.account] || chat.account} plan)`, onclick: modelMenu },
            el("span", { class: `cx-dot ${chat.agent}` }), modelName(chat), icon("down", "small")),
          el("button", { class: `cx-pill mode-${chat.mode}`, type: "button", title: mode[2], onclick: modeMenu },
            icon(mode[3]), mode[1], icon("down", "small")),
          el("button", { class: "cx-pill", type: "button", title: "How hard it thinks", onclick: effortMenu },
            icon("gauge"), effort[0] ? effort[1] : "Effort", icon("down", "small")),
          el("span", { class: "spacer" }),
          el("span", { class: "cx-hint", id: "cx-hint" }, "Enter to send · Shift+Enter for a new line"),
          el("button", { class: "cx-send", id: "cx-send", type: "button", title: "Send", onclick: () => (C.running && !box.value.trim() ? stop() : send(box.value)) }, icon("send")))));
  }

  function updateSend() {
    const button = $("#cx-send");
    const box = $("#cx-input");
    if (!button || !box) return;
    const typed = Boolean(box.value.trim());
    const stopping = C.running && !typed;  // typed while it works: send it after (queued)
    button.classList.toggle("stop", stopping);
    button.title = stopping ? "Stop (Esc)" : C.running ? "Send when this is done (Enter)" : "Send (Enter)";
    button.replaceChildren(icon(stopping ? "stop" : "send"));
    button.disabled = !C.running && !typed;
    const hint = $("#cx-hint");
    if (hint) hint.textContent = C.running ? (typed ? "Enter to send it next · Esc to stop" : "Esc to stop") : "Enter to send · Shift+Enter for a new line";
  }

  /* ---------- @ a model: the list above the message box ---------- */

  /* "@" then part of a model's name, at the start of the message: the models it may be. */
  function mentionList(box) {
    const before = box.value.slice(0, box.selectionStart);
    const typed = /^\s*@([^\n@]{0,40})$/.exec(before);
    if (!typed || typed[1].split(" ").length > 3) { closeMentions(); return; }
    const found = mentionMatches(typed[1]);
    const list = $("#cx-mentions");
    if (!list) return;
    if (!groups().some((g) => g.ready)) {
      list.hidden = false;
      list.replaceChildren(el("div", { class: "cx-mention-empty" }, "No AI is connected yet: connect one in Settings → AI."));
      C.mention = { found: [], at: 0, typed: typed[1] };
      return;
    }
    if (!found.length) {
      list.hidden = false;
      list.replaceChildren(el("div", { class: "cx-mention-empty" }, `No model is called “${typed[1].trim()}”. Keep typing, or Esc.`));
      C.mention = { found: [], at: 0, typed: typed[1] };
      return;
    }
    const at = C.mention && C.mention.typed === typed[1] ? Math.min(C.mention.at, found.length - 1) : 0;
    C.mention = { found, at, typed: typed[1] };
    drawMentions(box);
  }

  function drawMentions(box) {
    const list = $("#cx-mentions");
    if (!list || !C.mention) return;
    list.hidden = false;
    list.replaceChildren(el("div", { class: "cx-menu-title" }, "Ask a model"),
      ...C.mention.found.map((m, i) => el("button", {
        class: `cx-mention${i === C.mention.at ? " on" : ""}`, type: "button", role: "option", "aria-selected": String(i === C.mention.at),
        onmousedown: (e) => { e.preventDefault(); C.mention.at = i; pickMention(box); },
      }, el("span", { class: `cx-dot ${m.agent}` }), el("b", {}, m.name),
      el("small", {}, paidBy(m)))));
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
    if ((e.key === "Enter" && !e.shiftKey) || e.key === "Tab") { e.preventDefault(); pickMention(box); return true; }
    return false;
  }

  /* The picked model's name replaces what was typed after @; the message goes on after it. */
  function pickMention(box) {
    const m = C.mention && C.mention.found[C.mention.at];
    if (!m) return;
    const start = box.value.indexOf("@");
    const end = box.selectionStart;
    const rest = box.value.slice(end).replace(/^\s+/, "");
    box.value = `${box.value.slice(0, start)}@${m.name} ${rest}`;
    const caret = start + m.name.length + 2;
    box.setSelectionRange(caret, caret);
    closeMentions();
    box.focus();
    updateSend();
  }

  function closeMentions() {
    C.mention = null;
    const list = $("#cx-mentions");
    if (list) { list.hidden = true; list.replaceChildren(); }
    const box = $("#cx-input");
    if (box) box.setAttribute("aria-expanded", "false");
  }

  /* ---------- menus ---------- */

  function popover(anchor, sections, where = "up") {
    closeMenu();
    const menu = el("div", { class: "cx-menu", role: "menu" });
    for (const section of sections) {
      if (section.title) menu.append(el("div", { class: "cx-menu-title" }, section.title));
      if (section.empty) menu.append(el("div", { class: "cx-menu-empty" }, section.empty));
      const item = (o) => el("button", {
        class: `cx-menu-item${o.selected ? " on" : ""}${o.danger ? " danger" : ""}`, type: "button", role: "menuitem", disabled: o.disabled,
        onclick: () => { closeMenu(); o.run(); },
      }, o.dot ? el("span", { class: `cx-dot ${o.dot}` }) : o.icon ? icon(o.icon) : el("span", { class: "cx-ico" }),
      el("span", { class: "cx-menu-text" }, el("b", {}, o.label), o.line ? el("small", {}, o.line) : null),
      o.selected ? icon("check", "good") : null);
      if (section.search && (section.options || []).length) {  // hundreds (OpenRouter): a search box, a few shown
        const box = el("input", { class: "cx-menu-search", type: "search", placeholder: section.search, "aria-label": section.search });
        const list = el("div", {});
        const fill = () => {
          const words = box.value.toLowerCase().split(/\s+/).filter(Boolean);
          const found = section.options.filter((o) => o.selected || words.every((w) => `${o.label} ${o.id || ""}`.toLowerCase().includes(w)));
          list.replaceChildren(...found.slice(0, 40).map(item),
            found.length ? (found.length > 40 ? el("div", { class: "cx-menu-empty" }, `${found.length - 40} more: type to narrow them down.`) : "")
              : el("div", { class: "cx-menu-empty" }, "No model is called that."));
        };
        box.addEventListener("input", fill);
        box.addEventListener("keydown", (e) => { if (e.key === "Enter") { const first = list.querySelector(".cx-menu-item"); if (first) first.click(); } });
        fill();
        menu.append(box, list);
        continue;
      }
      for (const o of section.options || []) menu.append(item(o));
    }
    document.body.append(menu);
    const r = anchor.getBoundingClientRect();
    const m = menu.getBoundingClientRect();
    const left = Math.min(Math.max(8, r.left), window.innerWidth - m.width - 8);
    const top = where === "up" ? Math.max(8, r.top - m.height - 8) : Math.min(r.bottom + 6, window.innerHeight - m.height - 8);
    menu.style.left = `${left}px`;
    menu.style.top = `${top}px`;
    const away = (e) => { if (!menu.contains(e.target) && e.target !== anchor) closeMenu(); };
    const key = (e) => { if (e.key === "Escape") closeMenu(); };
    setTimeout(() => { document.addEventListener("mousedown", away); document.addEventListener("keydown", key); }, 0);
    C.menu = { menu, away, key };
    const first = menu.querySelector(".cx-menu-item.on") || menu.querySelector(".cx-menu-item");
    if (first) first.focus();
  }

  function closeMenu() {
    if (!C.menu) return;
    C.menu.menu.remove();
    document.removeEventListener("mousedown", C.menu.away);
    document.removeEventListener("keydown", C.menu.key);
    C.menu = null;
  }

  /* One list: every account's models, in the user's AI order. */
  async function modelMenu(e) {
    const anchor = e.currentTarget;
    const chat = C.chat;
    if (!C.models) C.models = await call("codoh_models");
    const pick = (account, id) => configure({ model: `${account}:${id === "default" && account === "claude" ? "" : id}` });
    const sections = groups().map((g) => {
      const list = g.models || [];
      const current = chat.account === g.account ? (chat.model || (g.account === "claude" ? "default" : (list[0] || {}).id)) : null;
      const options = g.ready ? list.map((m, i) => ({
        label: m.name, id: m.id, dot: m.agent || g.agent, selected: current === m.id, run: () => pick(g.account, m.id),
        line: g.account === "openrouter" ? [m.line, `in ${AGENT[m.agent] || m.agent}`].filter(Boolean).join(" · ")
          : m.line || (g.account === "chatgpt" && i === 0 ? "Your plan's first model" : ""),
      })) : [];
      const empty = !g.ready ? (g.why || "Not connected.") : g.error || (options.length ? null : "Loading…");
      const plan = g.account === "openrouter" ? " · your key, paid from your credit" : g.plan ? ` · ${g.plan}` : " · your plan";
      return { title: `${g.name}${plan}`, options, empty, search: g.search ? "Search OpenRouter's models" : "" };
    });
    if (chat.account === "openrouter") {  // "run Qwen in Codex"
      const runners = [["opencode", "OpenCode"], ["codex", "Codex"], ...(String(chat.model).startsWith("anthropic/") ? [["claude", "Claude Code"]] : [])];
      sections.push({ title: "Runs in", options: runners.map(([agent, name]) => ({
        label: name, dot: agent, selected: chat.agent === agent, run: () => configure({ agent }),
        line: agent === "opencode" ? "Any model on OpenRouter" : "",
      })) });
    }
    if (!sections.length) sections.push({ empty: "Loading the models…" });
    sections.push({ empty: "Tip: start a message with @ and a model's name to ask it." });
    popover(anchor, sections);
  }

  function modeMenu(e) {
    popover(e.currentTarget, [{ title: "How Codoh may act", options: MODES.map(([value, label, line, ic]) => ({
      label, line, icon: ic, selected: C.chat.mode === value, danger: value === "full", run: () => configure({ mode: value }),
    })) }]);
  }

  function effortMenu(e) {
    popover(e.currentTarget, [{ title: "How hard it thinks", options: EFFORTS.map(([value, label]) => ({
      label, line: value === "" ? "The model's own default" : value === "max" ? "Slowest, uses more of your plan" : value === "low" ? "Quickest" : "",
      selected: (C.chat.effort || "") === value, run: () => configure({ effort: value }),
    })) }]);
  }

  async function configure(changes) {
    const result = await call("codoh_configure", C.chatId, changes);
    if (!result) return;
    if (!result.ok) { toast(result.error, true); return; }
    C.chat = result.chat;
    configured();
  }

  /* The chat's model, mode or effort changed: the box and the start show it. */
  function configured() {
    const footer = $(".cx-composer");
    const text = $("#cx-input") ? $("#cx-input").value : "";
    if (footer) footer.replaceWith(composer());
    if ($("#cx-input")) $("#cx-input").value = text;
    updateSend();
    const start = $("#cx-start");
    if (start) start.replaceWith(emptyThread());
    poll(true);
    refreshState();
  }

  /* ---------- the changes panel (git) ---------- */

  function changesPanel() {
    return el("aside", { class: "cx-changes", id: "cx-changes" },
      el("div", { class: "cx-changes-head" }, el("b", {}, "Changes"), el("span", { class: "spacer" }),
        el("button", { class: "cx-icon-btn", type: "button", title: "Refresh", onclick: loadChanges }, icon("refresh")),
        el("button", { class: "cx-icon-btn", type: "button", title: "Close", onclick: toggleChanges }, icon("x"))),
      el("div", { class: "cx-changes-list", id: "cx-changes-list" }),
      el("div", { class: "cx-changes-diff", id: "cx-changes-diff" }));
  }

  function toggleChanges() {
    C.changesOpen = !C.changesOpen;
    root().classList.toggle("changes-open", C.changesOpen);
    const chip = $$(".cx-chip").find((c) => /changed|No changes/.test(c.textContent));
    if (chip) chip.classList.toggle("on", C.changesOpen);
    if (C.changesOpen) loadChanges();
  }

  async function loadChanges() {
    if (!C.chat) return;
    const list = $("#cx-changes-list");
    const result = await call("codoh_changes", C.chat.folder);
    if (!result || !list) return;
    if (!result.ok) { list.replaceChildren(el("p", { class: "cx-side-empty" }, result.error)); $("#cx-changes-diff").replaceChildren(); return; }
    C.git[C.chat.folder] = result.git;
    if (!result.files.length) { list.replaceChildren(el("p", { class: "cx-side-empty" }, "Nothing changed since the last commit.")); $("#cx-changes-diff").replaceChildren(); return; }
    list.replaceChildren(...result.files.map((f) => el("button", { class: "cx-file", type: "button", onclick: (e) => showDiff(f.path, e.currentTarget) },
      el("span", { class: `cx-state ${f.state}` }, f.state[0].toUpperCase()),
      el("span", { class: "cx-file-name", title: f.path }, f.path),
      plusMinus(f.added, f.removed))));
    showDiff(result.files[0].path, list.firstChild);
  }

  async function showDiff(path, button) {
    $$(".cx-file").forEach((b) => b.classList.toggle("on", b === button));
    const result = await call("codoh_diff", C.chat.folder, path);
    const box = $("#cx-changes-diff");
    if (!result || !box) return;
    box.replaceChildren(el("div", { class: "cx-diff-name mono" }, path), result.diff ? diffView(result.diff, 1200) : el("p", { class: "cx-side-empty" }, "No difference to show."));
  }

  /* ---------- talking to Python ---------- */

  async function refreshState() {
    const state = await call("codoh_state");
    if (!state) return;
    C.state = state;
    const sideNode = $(".cx-side");
    if (sideNode) sideNode.replaceWith(side());
    if (!C.chat && $(".cx-main")) $(".cx-main").replaceWith(main());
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
        const fresh = await call("codoh_models");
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

  async function openEditor(folder) {
    const result = await call("codoh_open_editor", folder);
    if (result && result.ok) toast(result.editor === "Explorer" ? "VS Code isn't installed: opened the folder." : `Opened in ${result.editor}.`);
  }

  async function newChat(folder) {
    if (!folder) {
      const chosen = C.chat ? C.chat.folder : ((C.state && C.state.folders[0]) || {}).path;
      if (!chosen) { openFolder(); return; }
      folder = chosen;
    }
    const account = C.chat ? C.chat.account : "";  // a new chat goes on with the same model
    const result = await call("codoh_new_chat", folder, account, C.chat ? C.chat.model : "", C.chat ? C.chat.mode : "");
    if (!result) return;
    if (!result.ok) { toast(result.error, true); return; }
    await refreshState();
    openChat(result.chat.id);
  }

  async function openChat(id) {
    C.chatId = id;
    store("abdoh.codoh.chat", id);
    C.rev = 0;
    C.items = new Map();
    C.nodes = new Map();
    C.sideOpen = false;
    const result = await call("codoh_chat", id, 0);
    if (!result || !result.ok) { C.chat = null; C.chatId = ""; render(); return; }
    C.chat = result.chat;
    render();
    apply(result, true);
    folderGit(C.chat.folder);
    const input = $("#cx-input");
    if (input) input.focus();
    schedule();
  }

  async function folderGit(folder) {
    const info = await call("codoh_folder", folder);
    if (!info || !C.chat || C.chat.folder !== folder) return;
    C.git[folder] = info.git;
    const head = $(".cx-head");
    if (head) {
      const fresh = chatView()[0];
      head.replaceWith(fresh);
    }
  }

  function nearBottom() {
    const s = $("#cx-scroll");
    return !s || s.scrollHeight - s.scrollTop - s.clientHeight < 160;
  }

  function apply(result, first = false) {
    const thread = $("#cx-thread");
    if (!thread) return;
    const stick = first || nearBottom();
    const wasRunning = C.running;
    C.running = result.running;
    C.status = result.status;
    C.seconds = result.seconds;
    C.rev = result.rev;
    if (result.chat) {
      const renamed = C.chat && result.chat.title !== C.chat.title;
      C.chat = { ...C.chat, ...result.chat };
      const title = $(".cx-title");
      if (renamed && title) title.textContent = C.chat.title;
    }
    for (const item of result.items) {
      const known = C.items.get(item.id);
      C.items.set(item.id, item);
      if (known && known.kind === "assistant" && item.kind === "assistant") {
        const node = C.nodes.get(item.id);
        const body = node && node.querySelector(".cx-ai-body");
        if (body) { body.replaceChildren(markdown(item.text)); continue; }
      }
      const node = itemNode(item);
      if (known && C.nodes.get(item.id)) {
        const old = C.nodes.get(item.id);
        if (old.classList.contains("open") && node.querySelector(".cx-tool-head")) {
          node.querySelector(".cx-tool-head").click();
        }
        const inside = item.kind === "step" && old.querySelector(".cx-step-body");
        if (inside) node.querySelector(".cx-step-body").replaceChildren(...inside.childNodes);
        old.replaceWith(node);
      } else {
        const step = item.section && C.nodes.get(item.section);
        const body = step && step.querySelector(".cx-step-body");
        (body || thread).append(node);
      }
      C.nodes.set(item.id, node);
    }
    const start = $("#cx-start");
    if (!C.items.size && !start) thread.append(emptyThread());
    if (C.items.size && start) start.remove();
    working(thread);
    queueStrip(result.queued || []);
    if (wasRunning !== C.running) {
      updateSend();
      if (!C.running) { refreshState(); folderGit(C.chat.folder); if (C.changesOpen) loadChanges(); }
    }
    if (stick) { const s = $("#cx-scroll"); if (s) s.scrollTop = s.scrollHeight; }
  }

  /* Messages sent while Codoh works: they wait here, and join the conversation when sent. */
  function queueStrip(queued) {
    const strip = $("#cx-queue");
    if (!strip) return;
    strip.hidden = !queued.length;
    strip.replaceChildren(...queued.map((text) => el("div", { class: "cx-queue-item" },
      icon("send", "kind"), el("span", { class: "cx-queue-text" }, text),
      el("small", {}, "Next, when this is done"))));
  }

  function working(thread) {
    let node = $("#cx-working");
    if (!C.running) { if (node) node.remove(); return; }
    const seconds = Math.round(C.seconds || 0);
    const waiting = C.status === "Waiting for you";
    const text = waiting ? "Waiting for your answer above" : `${C.status || "Working"}…`;
    if (!node) node = el("div", { class: "cx-working", id: "cx-working" });
    node.classList.toggle("waiting", waiting);
    node.replaceChildren(el("span", { class: "cx-orb" }), el("span", { class: "cx-shimmer" }, text), el("small", {}, `${seconds}s · Esc to stop`));
    thread.append(node);
  }

  function schedule() {
    clearTimeout(C.timer);
    if (!C.visible || !C.chatId) return;
    // minimized: less often (Abdoh says what Codoh needs meanwhile)
    C.timer = setTimeout(() => poll(), document.hidden ? 2000 : C.running ? 220 : 1500);
  }

  async function poll(now = false) {
    if (now) clearTimeout(C.timer);
    if (!C.chatId || !C.visible) return;
    const id = C.chatId;
    try {
      const result = await App.api.codoh_chat(id, C.rev);
      if (result && result.ok && id === C.chatId) apply(result);
    } catch (e) { /* the next poll tries again */ }
    schedule();
  }

  async function send(text) {
    text = String(text || "").trim();
    if (!text || !C.chatId) return;
    const input = $("#cx-input");
    const result = await call("codoh_send", C.chatId, text);
    if (!result) return;
    if (!result.ok && (result.choices || []).length) { whichModel(result, text); return; }
    if (!result.ok) { toast(result.error, true); poll(true); return; }
    if (result.chat) {  // "@opus" alone: the chat goes on with it
      C.chat = { ...C.chat, ...result.chat };
      if (input) { input.value = ""; input.style.height = "auto"; }
      configured();
      return;
    }
    if (input) { input.value = ""; input.style.height = "auto"; }
    C.running = true;
    updateSend();
    poll(true);
    refreshState();
  }

  /* "@gpt fix it" and it's not clear which: the models it may be, and the message goes to the
     one picked. */
  function whichModel(result, text) {
    const anchor = $("#cx-send") || $("#cx-input");
    popover(anchor, [{ title: "Which one?", options: result.choices.map((m) => ({
      label: m.name, line: paidBy(m), dot: m.agent,
      run: () => send(text.replace(`@${result.typed}`, `@${m.name}`)),
    })) }]);
  }

  async function stop() {
    await call("codoh_stop", C.chatId);
    poll(true);
  }

  function rename() {
    const chat = C.chat;
    const input = el("input", { class: "input", value: chat.title, "aria-label": "Chat name", maxlength: 60 });
    const dialog = openModal({
      title: "Rename chat", body: input,
      actions: [el("div", { class: "spacer" }),
        el("button", { class: "btn", type: "button", onclick: () => dialog.close() }, "Cancel"),
        el("button", { class: "btn primary", type: "button", onclick: async () => {
          const result = await call("codoh_rename", C.chatId, input.value);
          if (result && result.ok) { dialog.close(); C.chat = { ...C.chat, title: input.value.trim() }; const t = $(".cx-title"); if (t) t.textContent = C.chat.title; refreshState(); }
        } }, "Rename")],
    });
    setTimeout(() => { input.focus(); input.select(); }, 30);
  }

  function removeChat() {
    const dialog = openModal({
      title: "Delete this chat?",
      body: el("p", {}, `“${C.chat.title}” goes from Codoh. Changes it made to your files stay.`),
      actions: [el("div", { class: "spacer" }),
        el("button", { class: "btn", type: "button", onclick: () => dialog.close() }, "Cancel"),
        el("button", { class: "btn danger-fill", type: "button", onclick: async () => {
          await call("codoh_delete", C.chatId);
          dialog.close();
          C.chat = null; C.chatId = ""; store("abdoh.codoh.chat", "");
          await refreshState();
          render();
        } }, "Delete")],
    });
  }

  async function show() {
    C.visible = true;
    const [state, models] = await Promise.all([call("codoh_state"), call("codoh_models")]);
    C.state = state || { folders: [], chats: [], accounts: {} };
    C.models = models;
    const known = C.chatId && (C.state.chats || []).some((c) => c.id === C.chatId);
    if (known) await openChat(C.chatId);
    else { C.chat = null; render(); }
    watchSetup();
    setTimeout(async () => { const fresh = await call("codoh_models"); if (fresh) C.models = fresh; }, 4000);
  }

  function hide() {
    C.visible = false;
    clearTimeout(C.timer);
    clearTimeout(C.setupTimer);
    closeMenu();
  }

  registerPage("codoh", { show, hide });
  // Abdoh by voice: the page, the chat (a new one is in the list now too)
  window.Codoh = { open: (id) => { showPage("codoh"); refreshState(); if (id) openChat(id); } };
})();
