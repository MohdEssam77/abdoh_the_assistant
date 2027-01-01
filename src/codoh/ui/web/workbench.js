/* Codoh's tools for a project: pull requests and their checks, notes on a diff, a small editor and
   picking elements in Preview, a real terminal (also for the agent's own program), issues, MCP
   servers and the project's setup. codoh.js calls them where they belong; the rest is in the
   menu under Tools. */
"use strict";

(() => {
  const ui = () => window.Codoh;
  const ico = (name) => ui().icon(name, "small");
  const M = window.CodohMachines;
  const here = (id) => !M.idOf(id);  // on this computer: these tools work on its own files
  const fail = (res, usual) => toast((res && res.error) || usual, true);
  const btn = (label, run, cls = "", title = "") => el("button", { class: `btn small ${cls}`.trim(), type: "button", title: title || null, onclick: run }, label);
  const foot = (label, run, cls = "") => el("button", { class: `btn ${cls}`.trim(), type: "button", onclick: run }, label);
  const field = (label, control, help = "") => { const id = control.id || (control.id = `cx-wb-${++field.n}`); return el("div", { class: "field" }, el("label", { for: id }, label), control, help ? el("small", {}, help) : null); };
  field.n = 0;
  const line = (attrs) => el("input", { type: "text", class: "cx-input-line", spellcheck: "false", autocomplete: "off", ...attrs });
  const check = (label, on = false) => { const box = el("input", { type: "checkbox", checked: on }); return { box, node: el("label", { class: "cx-wb-check" }, box, label) }; };
  const note = (text) => el("p", { class: "cx-side-empty" }, text);
  const badge = (text, kind = "") => el("span", { class: `cx-wb-badge ${kind}`.trim() }, text);

  /* A button that waits for its answer: a second click does nothing. */
  async function once(e, work) {
    const button = e && e.currentTarget;
    if (button) button.disabled = true;
    try { return await work(); } finally { if (button) button.disabled = false; }
  }

  /* The open project, on this computer; else it says why not. */
  function project() {
    const folder = ui().folder() || "";
    if (!folder) toast("Open a chat in a project first.", true);
    else if (!here(folder)) toast("This works for projects on this computer.", true);
    else return folder;
    return "";
  }

  /* ---------- pull requests ---------- */

  const STATES = { OPEN: ["Open", "good"], MERGED: ["Merged", "info"], CLOSED: ["Closed", "bad"] };
  const REVIEWS = { APPROVED: ["Approved", "good"], CHANGES_REQUESTED: ["Changes asked for", "bad"] };
  const PR = { key: "", at: 0, timer: 0 };
  const prSlot = () => document.getElementById("cx-pr");

  /* The branch's pull request, above the changes. GitHub is asked again when you press Refresh,
     and now and then while its checks run and you look at them. */
  async function showPr(folder, repo, again = false) {
    const slot = prSlot(), key = `${folder}\n${repo}`;
    if (!slot) return;
    if (!folder || !here(folder)) { slot.replaceChildren(); PR.key = ""; return; }
    if (!again && PR.key === key && slot.childElementCount && Date.now() - PR.at < 20000) return;
    if (PR.key !== key) slot.replaceChildren();
    PR.key = key;
    PR.at = Date.now();
    clearTimeout(PR.timer);
    const res = await call("codoh_pr_status", folder, repo);
    if (PR.key !== key || slot !== prSlot()) return;
    const pr = res && res.ok && res.pr, work = res && res.ok && res.remote.url && res.branch && res.branch !== "HEAD" && res.branch !== res.base;
    if (!pr && !work) { slot.replaceChildren(); return; }
    const over = !pr || pr.state !== "OPEN", sum = res.summary;
    const state = pr && (pr.draft && pr.state === "OPEN" ? ["Draft", ""] : STATES[pr.state] || [pr.state, ""]);
    const review = pr && pr.state === "OPEN" && REVIEWS[pr.review];
    slot.replaceChildren(el("div", { class: "cx-wb-bar cx-wb-pr" },
      el("div", { class: "cx-wb-row" }, ico("branch"),
        pr ? el("b", { class: "cx-wb-cut", title: pr.title }, `#${pr.number} ${pr.title}`) : el("span", { class: "cx-wb-cut", title: res.branch }, res.branch),
        el("span", { class: "spacer" }),
        pr ? btn("Open", () => call("open_link", pr.url), "", "Open it in your browser") : null,
        over ? btn("Create pull request", () => createPr(folder, repo), pr ? "" : "primary") : null),
      pr ? el("div", { class: "cx-wb-badges" }, badge(...state), review ? badge(...review) : null,
        pr.state === "OPEN" && pr.mergeable === "CONFLICTING" ? badge("Has conflicts", "bad") : null,
        ...res.checks.slice(0, 12).map((c) => el(c.url ? "button" : "span", { class: `cx-wb-badge ${{ pass: "good", fail: "bad", pending: "warn" }[c.state] || ""}`, type: c.url ? "button" : null,
          title: c.detail, onclick: c.url ? () => call("open_link", c.url) : null }, `${{ pass: "✓", fail: "✕" }[c.state] || "•"} ${c.name}`)),
        res.checks.length > 12 ? badge(`${res.checks.length - 12} more`) : null) : null,
      res.hint && !pr ? el("small", { class: "muted" }, res.hint) : null));
    if (pr && pr.state === "OPEN" && sum.pending) PR.timer = setTimeout(() => { if (slot.isConnected && slot.offsetWidth && PR.key === key) showPr(folder, repo, true); }, 30000);
  }

  async function createPr(folder = project(), repo = "") {
    if (!folder) return;
    const draft = await call("codoh_pr_draft", folder, repo, "");
    if (!draft || !draft.ok) { fail(draft, "Couldn't read the branch."); return; }
    const title = line({ value: draft.title }), base = line({ value: draft.base });
    const body = el("textarea", { class: "cx-input-line cx-wb-area", rows: "11" }, draft.body);
    const asDraft = check("As a draft");
    const go = (e) => once(e, async () => {
      const res = await call("codoh_pr_create", folder, repo, title.value, body.value, base.value, asDraft.box.checked);
      if (!res || !res.ok) { fail(res, "Couldn't make it."); return; }
      dialog.close();
      if (res.form) { call("open_link", res.url); toast("The branch is pushed. Finish it in your browser."); } else toast("The pull request is up.");
      showPr(folder, repo, true);
    });
    const dialog = openModal({ title: "Create a pull request", wide: true,
      body: el("div", {}, el("p", { class: "cx-use-note" }, `Pushes ${draft.branch} and asks to merge it. Only commits go along, not changes you haven't committed.`),
        field("Title", title), field("Merge into", base), field("Description", body), asDraft.node),
      actions: [foot("Cancel", () => dialog.close()), el("span", { class: "spacer" }), foot("Create", go, "primary")] });
  }

  /* ---------- notes on a diff ---------- */

  /* A + on every line of a shown diff: a note for the agent about that line. */
  function diffLines(box, path) {
    const chat = ui().chatId();
    if (!chat || !here(chat)) return;
    for (const row of box.querySelectorAll(".cx-dl.add, .cx-dl.del, .cx-dl.ctx")) {
      if (row.querySelector(".cx-wb-plus")) continue;
      const [before, after] = row.querySelectorAll(".n"), old = row.classList.contains("del");
      const at = Number((old ? before : after).textContent) || 0, code = row.lastElementChild.textContent;
      if (at) row.append(el("button", { class: "cx-wb-plus", type: "button", title: "A note about this line", "aria-label": `A note about line ${at}`, onclick: () => addNote(chat, path, at, code, old ? "old" : "new") }, "+"));
    }
  }

  function addNote(chat, path, at, code, side) {
    const text = el("textarea", { class: "cx-input-line cx-wb-area", rows: "4", placeholder: "What should change here?", "aria-label": "Your note" });
    const keep = (e) => once(e, async () => {
      const res = await call("codoh_review_add", chat, path, at, text.value, side, code);
      if (!res || !res.ok) { fail(res, "Couldn't keep it."); return; }
      dialog.close();
      showNotes(chat);
    });
    text.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); keep(); } });
    const dialog = openModal({ title: `${path.split("/").pop()}, line ${at}`, body: el("div", {}, el("pre", { class: "cx-wb-snippet" }, code), text),
      actions: [foot("Cancel", () => dialog.close()), el("span", { class: "spacer" }), foot("Add the note", keep, "primary")] });
  }

  async function showNotes(chat) {
    const slot = document.getElementById("cx-notes");
    if (!slot) return;
    const res = chat && here(chat) ? await call("codoh_review_list", chat) : null;
    const notes = (res && res.comments) || [];
    if (slot.isConnected && chat === ui().chatId()) slot.replaceChildren(...(!notes.length ? [] : [el("div", { class: "cx-wb-bar cx-wb-row" }, ico("note"),
      el("span", {}, notes.length === 1 ? "1 note for the agent" : `${notes.length} notes for the agent`), el("span", { class: "spacer" }),
      btn("Look", () => listNotes(chat, notes)), btn("Send", (e) => once(e, () => sendNotes(chat)), "primary"))]));
  }

  async function sendNotes(chat) {
    const res = await call("codoh_review_submit", chat, true);
    if (!res || !res.ok) { fail(res, "Couldn't send them."); return false; }
    showNotes(chat);
    return true;
  }

  function listNotes(chat, notes) {
    const list = el("div", { class: "cx-wb-list" }, notes.map((c) => {
      const row = el("div", { class: "cx-wb-item" },
        el("div", { class: "cx-wb-main" }, el("b", { class: "mono" }, `${c.path}:${c.line}`), c.code ? el("code", { class: "cx-wb-code" }, c.code) : null, el("p", {}, c.comment)),
        el("button", { class: "cx-icon-btn", type: "button", title: "Delete this note", "aria-label": "Delete this note", onclick: async () => { await call("codoh_review_delete", chat, c.id); row.remove(); showNotes(chat); if (!list.childElementCount) dialog.close(); } }, ico("trash")));
      return row;
    }));
    const dialog = openModal({ title: "Your notes", wide: true, body: list, actions: [foot("Close", () => dialog.close()), el("span", { class: "spacer" }),
      foot("Send to the agent", (e) => once(e, async () => { if (await sendNotes(chat)) dialog.close(); }), "primary")] });
  }

  /* ---------- a small editor ---------- */

  async function edit(folder, path, done) {
    const read = await call("codoh_read_to_edit", folder, path);
    if (!read || !read.ok) { fail(read, "Couldn't open it."); return; }
    const area = el("textarea", { class: "cx-input-line mono cx-wb-editor", rows: "24", spellcheck: "false", wrap: "off", "aria-label": path });
    area.value = read.text;
    let was = area.value, stamp = read.stamp;
    const save = (e) => once(e, async () => {
      const text = area.value;
      const res = await call("codoh_write_file", folder, path, text, stamp);
      if (!res || !res.ok) { fail(res, "Couldn't save it."); return; }
      was = text; stamp = res.stamp || stamp;
      toast("Saved.");
      if (done) done();
    });
    area.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); e.stopPropagation(); save(); }
      if (e.key === "Tab" && !e.shiftKey && !e.altKey && !e.ctrlKey) { e.preventDefault(); document.execCommand("insertText", false, tabOf(area.value)); }
    });
    const dialog = openModal({ title: path, wide: true, body: area,
      actions: [foot("Close", () => dialog.close()), el("span", { class: "spacer" }), foot("Save", save, "primary")],
      onClose: () => { if (area.value !== was) ui().actionToast("You closed it without saving.", "Save it", async () => { await save(); }); } });
  }

  const tabOf = (text) => (/^\t/m.test(text) ? "\t" : (/^( {2,8})\S/m.exec(text) || ["", "  "])[1]);

  /* ---------- picking elements in Preview ---------- */

  /* Beside a page's address: click something on the page, and it's in your message. Only for a dev
     server on this computer; the page comes through Codoh then, which adds the picking. */
  function picker(frame, url) {
    const chat = ui().chatId();
    if (!/^https?:\/\/(localhost|127\.0\.0\.1|\[::1\])(:|\/|$)/i.test(url) || !here(chat)) return null;
    let on = false;
    const button = el("button", { class: "cx-icon-btn", type: "button", title: "Pick an element for your message", "aria-label": "Pick an element for your message", "aria-pressed": "false",
      onclick: async () => {
        if (on) { set(false); frame.src = url; return; }
        const res = await call("codoh_preview_proxy", url);
        if (!res || !res.ok) { fail(res, "Couldn't open it for picking."); return; }
        set(true);
        frame.src = res.url;
        toast("Click something on the page: it goes into your message.");
      } }, ico("wand"));
    const set = (now) => { on = now; button.setAttribute("aria-pressed", String(now)); button.classList.toggle("on", now); };
    const picked = (e) => {
      if (!button.isConnected) { window.removeEventListener("message", picked); return; }
      if (!on || e.source !== frame.contentWindow || !e.data || e.data.type !== "codoh-design-pick" || !e.data.element) return;
      const typed = ui().typed() || "";
      ui().draft(`${typed ? `${typed}\n\n` : ""}${describe(e.data.element)}\n\n`);
      toast("It's in your message. Say what should change.");
    };
    setTimeout(() => window.addEventListener("message", picked));
    return button;
  }

  /* What the page says about the element is only quoted: backticks can't end the quote. */
  function describe(it) {
    const plain = (v, max) => String(v || "").replace(/[`\r\n]+/g, " ").trim().slice(0, max), rect = it.rect || {};
    const styles = Object.entries(it.styles || {}).slice(0, 8).map(([k, v]) => `${plain(k, 30)}: ${plain(v, 80)}`).join("; ");
    return [`The element \`${plain(it.selector || it.tag, 200)}\` on \`${plain(it.url, 200) || "/"}\` (${Number(rect.w) || 0}×${Number(rect.h) || 0}):`,
      it.text ? `- its text: \`${plain(it.text, 140)}\`` : "", styles ? `- its look: \`${styles}\`` : "",
      it.html ? `\`\`\`html\n${String(it.html).replace(/`{3,}/g, "").slice(0, 600)}\n\`\`\`` : ""].filter(Boolean).join("\n");
  }

  /* ---------- a real terminal ---------- */

  let xterm = null;
  function needXterm() {
    const add = (node) => new Promise((ok, no) => { node.onload = ok; node.onerror = no; document.head.append(node); });
    xterm = xterm || add(el("link", { rel: "stylesheet", href: "vendor/xterm/xterm.css" }))
      .then(() => add(el("script", { src: "vendor/xterm/xterm.js" }))).then(() => add(el("script", { src: "vendor/xterm/addon-fit.js" })));
    return xterm.catch((e) => { xterm = null; throw e; });
  }

  const colour = (name, usual) => getComputedStyle(document.documentElement).getPropertyValue(name).trim() || usual;

  /* `agent`: the chat's agent in its own program, going on from the same conversation. `own`: one
     that belongs to no chat: {title, start(cols, rows)}, whose answer says its chat_id. */
  async function terminal(chat = ui().chatId(), agent = false, own = null) {
    if (!chat && !own) { toast("Open a chat first.", true); return; }
    if (!own && !here(chat)) { toast("This works for chats on this computer.", true); return; }
    try { await needXterm(); } catch (e) { toast("Couldn't load the terminal.", true); return; }
    const screen = el("div", { class: "cx-wb-screen" });
    let id = "", seq = 0, open = true, over = false, typed = Promise.resolve();
    const dialog = openModal({ title: own ? own.title : agent ? "The agent's own program" : "Interactive terminal", wide: true,
      body: el("div", {}, screen, agent ? el("p", { class: "cx-use-note" }, "What you do here stays in the agent's conversation, not in this chat's messages.") : null),
      onClose: () => { open = false; watch.disconnect(); term.dispose(); if (id) call("codoh_pty_close", chat, id); } });
    dialog.modal.classList.add("cx-wb-terminal");
    const term = new window.Terminal({ fontFamily: "Cascadia Mono, Consolas, ui-monospace, monospace", fontSize: 13, cursorBlink: true, scrollback: 5000,
      theme: { background: "#0d1017", foreground: "#e6e8ee", cursor: colour("--accent", "#7aa2f7"), selectionBackground: "#3a4a6b" } });
    const fit = new window.FitAddon.FitAddon();
    term.loadAddon(fit);
    const watch = new ResizeObserver(() => { if (open && screen.offsetWidth) fit.fit(); });
    term.open(screen);
    fit.fit();
    watch.observe(screen);
    // Esc belongs to the program in it: the window closes with its ×, or a click beside it
    screen.addEventListener("keydown", (e) => { if (e.key === "Escape") e.stopPropagation(); });
    term.attachCustomKeyEventHandler((e) => {
      const key = e.key.toLowerCase(), copies = e.ctrlKey && key === "c" && term.hasSelection();
      if (copies && e.type === "keydown") { navigator.clipboard.writeText(term.getSelection()); term.clearSelection(); }
      return !(copies || (e.ctrlKey && key === "v"));  // the browser pastes by itself
    });
    term.onData((data) => { if (id && !over) typed = typed.then(() => call("codoh_pty_input", chat, id, data)); });  // in order
    term.onResize(({ cols, rows }) => { if (id && !over) call("codoh_pty_resize", chat, id, cols, rows); });
    const started = await (own ? own.start(term.cols, term.rows) : agent ? call("codoh_pty_agent_cli", chat, term.cols, term.rows) : call("codoh_pty_new", chat, "", term.cols, term.rows));
    if (!started || !started.ok) { fail(started, "Couldn't start it."); if (open) dialog.close(); return; }
    id = started.id;
    if (own) chat = started.chat_id;
    if (!open) { call("codoh_pty_close", chat, id); return; }
    if (agent && started.cli) dialog.modal.querySelector("h2").textContent = started.cli.label;
    term.focus();
    for (let now = started; open; ) {
      const fresh = (now && now.chunks) || [];
      for (const c of fresh) { if (c.n > seq) { term.write(c.ansi || ""); seq = c.n; } }
      if (!now || !now.ok || now.running === false) { over = true; term.options.cursorBlink = false; term.write("\r\n\x1b[2mIt ended.\x1b[0m\r\n"); return; }
      await new Promise((go) => setTimeout(go, fresh.length ? 30 : 90));
      if (open) now = await call("codoh_pty_poll", chat, id, seq);
    }
  }

  /* ---------- issues ---------- */

  const TRACKERS = { github: "GitHub", linear: "Linear", jira: "Jira" };
  const KEY_FIELDS = {
    linear: [["LINEAR_API_KEY", "API key", "From Linear: Settings, Security & access, Personal API keys.", true]],
    jira: [["JIRA_BASE_URL", "Your Jira", "Like https://yourteam.atlassian.net", false], ["JIRA_EMAIL", "Your email there", "", false], ["JIRA_API_TOKEN", "API token", "From id.atlassian.com, under Security.", true]],
  };

  async function issues() {
    const folder = project();
    if (!folder) return;
    let which = "github", asked = 0;
    const list = el("div", { class: "cx-wb-list" }), own = check("Each in its own copy of the project", true);
    const find = el("input", { class: "cx-input-line", type: "search", placeholder: "Find an issue, then Enter", "aria-label": "Find an issue" });
    const keys = () => {
      const fields = KEY_FIELDS[which].map(([name, label, help, secret]) => [name, line({ type: secret ? "password" : "text" }), label, help]);
      list.replaceChildren(el("div", {}, ...fields.map(([, input, label, help]) => field(label, input, help)),
        btn("Keep and show the issues", (e) => once(e, async () => {
          const res = await call("codoh_issue_keys", Object.fromEntries(fields.map(([name, input]) => [name, input.value])));
          if (!res || !res.ok) fail(res, "Couldn't keep it."); else await load();
        }), "primary")));
    };
    const load = async () => {
      const mine = ++asked;
      list.replaceChildren(note("Looking…"));
      const res = await call("codoh_issues_list", folder, which, find.value);
      if (mine !== asked) return;
      if (res && (res.needs || []).length) { keys(); return; }
      if (!res || !res.ok) { list.replaceChildren(note((res && res.error) || "Couldn't get them."), ...(KEY_FIELDS[which] ? [btn("Change the key", keys)] : [])); return; }
      list.replaceChildren(...(res.issues.length ? res.issues.map(row) : [note("No open issues.")]));
    };
    const row = (issue) => el("div", { class: "cx-wb-item" },
      el("div", { class: "cx-wb-main" }, el("div", { class: "cx-wb-badges" }, badge(issue.id), ...(issue.labels || []).slice(0, 3).map((l) => badge(l, "info"))), el("b", {}, issue.title),
        issue.body ? el("small", { class: "muted cx-wb-two" }, issue.body.slice(0, 240)) : null),
      issue.url ? el("button", { class: "cx-icon-btn", type: "button", title: "Open it in your browser", "aria-label": "Open it in your browser", onclick: () => call("open_link", issue.url) }, ico("external")) : null,
      btn("Start", (e) => once(e, async () => {
        const res = await call("codoh_issue_start", folder, issue, own.box.checked);
        if (!res || !res.ok) { fail(res, "Couldn't start it."); return; }
        dialog.close();
        ui().open(res.chat_id);
      }), "primary", "A new chat works on it"));
    const pick = el("div", { class: "cx-seg", role: "group", "aria-label": "Where the issues are" }, Object.entries(TRACKERS).map(([name, label]) => el("button", { type: "button", class: name === which ? "on" : "",
      onclick: (e) => { which = name; for (const b of pick.children) b.classList.toggle("on", b === e.currentTarget); load(); } }, label)));
    find.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); load(); } });
    const dialog = openModal({ title: "Start from an issue", wide: true, body: el("div", { class: "cx-wb-stack" }, el("div", { class: "cx-wb-row" }, pick, find), own.node, list) });
    load();
  }

  /* ---------- MCP servers ---------- */

  async function mcp() {
    const at = ui().folder() || "", folder = here(at) ? at : "";
    const body = el("div", { class: "cx-wb-stack" }, note("Looking…"));
    openModal({ title: "MCP servers", wide: true, body });
    const [first, own] = await Promise.all([call("codoh_mcp_list", folder), call("codoh_mcp_endpoint")]);
    if (!first || !first.ok) { body.replaceChildren(note("Couldn't read them.")); return; }
    const change = (e, name, ...args) => once(e, async () => {
      const res = await call(name, folder, ...args);
      if (!res || !res.ok) { fail(res, "Couldn't change it."); return false; }
      draw(res.servers);
      return true;
    });
    const draw = (data) => {
      const scopes = data.scopes.filter((s) => s.scope !== "project" || folder), broken = scopes.filter((s) => s.error);
      const pickScope = (id) => el("select", { class: "cx-input-line", id }, scopes.map((s) => el("option", { value: s.scope }, s.label)));
      const name = line({ placeholder: "github" }), command = line({ class: "cx-input-line mono", placeholder: "npx" }), args = line({ class: "cx-input-line mono", placeholder: "-y @modelcontextprotocol/server-github" });
      const url = line({ class: "cx-input-line mono", placeholder: "https://…" }), scope = pickScope("cx-wb-scope"), mine = pickScope("cx-wb-mine");
      const env = el("textarea", { class: "cx-input-line mono cx-wb-area", rows: "2", placeholder: "NAME=value, one on each line", spellcheck: "false" });
      const add = (e) => {
        const vars = Object.fromEntries(env.value.split("\n").map((l) => l.trim()).filter((l) => l.includes("=")).map((l) => [l.slice(0, l.indexOf("=")).trim(), l.slice(l.indexOf("=") + 1).trim()]));
        return change(e, "codoh_mcp_save", { name: name.value, scope: scope.value, command: command.value, args: args.value, url: url.value, env: vars });
      };
      const list = data.servers.map((s) => el("div", { class: `cx-wb-item${s.enabled ? "" : " off"}` },
        el("div", { class: "cx-wb-main" }, el("div", { class: "cx-wb-badges" }, el("b", {}, s.name), badge(s.source), s.enabled ? null : badge("Off")), el("code", { class: "cx-wb-code" }, s.transport === "http" ? s.url : [s.command, ...s.args].join(" "))),
        btn(s.enabled ? "Turn off" : "Turn on", (e) => change(e, "codoh_mcp_toggle", s.name, !s.enabled, s.scope)),
        el("button", { class: "cx-icon-btn", type: "button", title: `Delete ${s.name}`, "aria-label": `Delete ${s.name}`, onclick: async (e) => { const button = e.currentTarget; if (await confirmBox(`Delete ${s.name} from ${s.source}?`, "Delete", true)) change({ currentTarget: button }, "codoh_mcp_delete", s.name, s.scope); } }, ico("trash"))));
      body.replaceChildren(...[
        el("p", { class: "cx-use-note" }, "More tools for your agents. New chats see a change; an open one after its agent starts again."),
        ...broken.map((s) => el("p", { class: "cx-wb-bad" }, `${s.label}: ${s.error}`)),
        el("div", { class: "cx-wb-list" }, list.length ? list : note("None yet.")),
        el("details", { class: "cx-wb-card" }, el("summary", {}, "Add a server"), el("div", { class: "cx-wb-two-up" }, field("Name", name), field("For", scope)),
          el("div", { class: "cx-wb-two-up" }, field("Command", command), field("Its arguments", args)), field("Or its web address", url), field("Keys it needs", env, "Written into that agent's own settings file."), btn("Add", add, "primary")),
        own && own.ok ? el("details", { class: "cx-wb-card" }, el("summary", {}, "Let other agents use Codoh"),
          el("p", { class: "cx-use-note" }, "An agent with this server can read your chats, start new ones and send messages in them, while Codoh is open. It never gets full access."),
          el("div", { class: "cx-wb-row" }, el("code", { class: "cx-wb-code" }, own.typed), el("span", { class: "spacer" }), btn("Copy", () => { navigator.clipboard.writeText(own.typed); toast("Copied."); })),
          el("div", { class: "cx-wb-row" }, mine, btn("Add it there", (e) => change(e, "codoh_mcp_save", { name: "codoh", scope: mine.value, command: own.command, args: own.args }), "primary"))) : null,
      ].filter(Boolean));
    };
    draw(first);
  }

  /* ---------- the project's setup ---------- */

  async function setup() {
    const folder = project();
    if (!folder) return;
    const body = el("div", { class: "cx-wb-stack" }, note("Looking…"));
    const dialog = openModal({ title: "Project setup", wide: true, body });
    const commands = (items) => el("ul", { class: "cx-wb-ul" }, items);
    const draw = (data) => {
      if (!data || !data.found) {
        body.replaceChildren(el("p", {}, "A codoh.json in the project says how a fresh copy of it is set up (like installing its packages), and holds Run commands for everyone who works on it."),
          btn("Make codoh.json", (e) => once(e, async () => { const res = await call("codoh_project_config_init", folder); if (!res || !res.ok) fail(res, "Couldn't make it."); else draw(res.config); }), "primary"));
        return;
      }
      const allow = (e) => once(e, async () => {
        const res = await call("codoh_project_config_allow", folder, !data.allowed, data.setup);
        if (!res || !res.ok) fail(res, "Couldn't change it.");
        draw(await call("codoh_project_config", folder));
      });
      body.replaceChildren(...[
        data.error ? el("p", { class: "cx-wb-bad" }, data.error) : null,
        el("div", { class: "cx-wb-card" }, el("b", {}, "In every new copy"),
          data.setup.length ? commands(data.setup.map((c) => el("li", {}, el("code", {}, c)))) : el("p", { class: "muted" }, "No commands."),
          data.setup.length ? el("div", { class: "cx-wb-row" }, el("small", { class: "muted" }, data.allowed ? "They run by themselves. If they change, Codoh asks again." : "They come from the project's files, so they only run by themselves once you allow it."), el("span", { class: "spacer" }), btn(data.allowed ? "Stop that" : "Allow", allow, data.allowed ? "" : "primary")) : null,
          data.copy_files.length ? el("p", {}, "Files that go along: ", el("code", {}, data.copy_files.join(", "))) : null),
        data.runs.length ? el("div", { class: "cx-wb-card" }, el("b", {}, "In the Run menu"), commands(data.runs.map((r) => el("li", {}, `${r.name}: `, el("code", {}, r.command))))) : null,
        el("div", {}, btn(`Edit ${data.source}`, () => { dialog.close(); edit(folder, data.source); })),
      ].filter(Boolean));
    };
    draw(await call("codoh_project_config", folder));
  }

  /* ---------- where they show ---------- */

  const Tools = window.CodohWorkbench = {
    /* The menu's Tools: others add theirs. */
    tools: [
      { label: "Issues", line: "GitHub, Linear or Jira: a chat starts on one", icon: "task", run: issues },
      { label: "MCP servers", line: "More tools for your agents", icon: "link", run: mcp },
      { label: "Project setup", line: "What a new copy needs, and shared Run commands", icon: "box", run: setup },
    ],
    /* In a chat's own menu. */
    chatItems: (chat) => (!here(chat.id) || chat.moved ? [] : [
      { label: "Open in the agent's own program", line: "The same conversation, in a terminal", icon: "command", run: () => terminal(chat.id, true) },
      { label: "Create a pull request…", icon: "branch", run: () => createPr(chat.folder) }]),
    /* The Changes panel was read again. */
    changes: (folder, repo, again) => { showPr(folder, repo, again); showNotes(ui().chatId()); },
    diffLines, edit, picker, terminal, issues, mcp, setup, createPr, showPr,
    /* For more tools (workbench_mid.js, workbench_low.js). */
    kit: { btn, foot, field, line, check, note, badge, once, project, fail, here, ico },
  };

  const asked = new URLSearchParams(location.search).get("wb");  // the demo's pages
  const shown = { issues, mcp, pr: () => createPr(), pty: () => terminal(ui().chatId(), true), config: setup };
  if (asked && shown[asked] && window.parent === window) setTimeout(() => shown[asked](), 900);
})();
