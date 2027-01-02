/* Abdoh's own browser and the routines (ABDOH_EPIC_16.md, story 230): open the window, the
   sites signed in there, the routines and the deadlines they track, and what a browser task
   waits for the user's OK on. Live: it follows browser_status, routines, browser_approval and
   browser_install events. The Home top bar's globe button opens the window from anywhere. */
(() => {
  const esc = (s) => String(s == null ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  const globe = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="width:16px;height:16px"><circle cx="12" cy="12" r="9"/><path d="M3.6 9h16.8M3.6 15h16.8M12 3a14 14 0 0 0 0 18M12 3a14 14 0 0 1 0 18"/></svg>';

  let root = null;
  let shown = false;
  let state = { status: {}, sites: [], routines: [], deadlines: [], approval: null, connectors: [] };
  let installLine = "";

  function when(seconds) {
    if (!seconds) return "not yet";
    const d = new Date(seconds * 1000);
    const today = new Date().toDateString() === d.toDateString();
    return today ? d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
      : d.toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" });
  }

  function due(iso, hoursLeft) {
    if (!iso) return "–";
    const d = new Date(iso);
    const label = d.toLocaleString([], { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
    if (typeof hoursLeft !== "number") return label;
    if (hoursLeft < 1) return `${label} (under an hour)`;
    if (hoursLeft < 48) return `${label} (${Math.round(hoursLeft)} h)`;
    return `${label} (${Math.round(hoursLeft / 24)} days)`;
  }

  const badge = (kind, text) => `<span class="browser-badge ${kind}">${esc(text)}</span>`;
  const siteBadge = (s) => (s === "ok" ? badge("ok", "Signed in") : s === "needs_login" ? badge("warn", "Needs sign-in") : badge("muted", "Not checked yet"));
  const routineBadge = (s) => ({ active: badge("ok", "Active"), needs_login: badge("warn", "Needs sign-in"),
    error: badge("err", "Didn't work"), paused: badge("muted", "Paused") }[s] || badge("muted", s));

  function siteOf(routine) {
    const src = (routine.sources || []).find((x) => x.startsWith("browser:"));
    return src ? state.sites.find((s) => s.id === src.slice(8)) : null;
  }

  /* A routine that watches a connector (story 298): the connector, by name. */
  function connectorOf(routine) {
    const watch = routine.watch || {};
    if (!watch.connector) return null;
    return state.connectors.find((c) => c.id === watch.connector) || { id: watch.connector, name: watch.connector };
  }

  /* A connector's logo before its name (story 305B). */
  function mark(conn) {
    const key = window.Logos ? Logos.brand(conn.kind || conn.id, conn.name) : "";
    return key ? `<span class="cn-mark" aria-hidden="true">${Logos.svg(key)}</span>` : "";
  }

  function engineText(st) {
    if (st.playwright === false) return "Playwright isn't installed";
    if (st.needs_download) return "Needs Chromium";
    const engine = { msedge: "Edge", chrome: "Chrome", chromium: "Chromium" }[st.channel] || "Browser";
    const now = st.interactive_open ? "window open" : st.busy ? (st.active_task || "reading…") : "ready";
    return `${engine} · ${now}`;
  }

  const sites = () => Arrange.list("list.sites", state.sites, (s) => s.id, { newLast: true });
  const routines = () => Arrange.list("list.routines", state.routines, (r) => r.id, { newLast: true });

  /* What you're typing stays when the page is drawn again: an address, a site's new name. */
  function typing() {
    const url = root.querySelector("#br-url"), name = root.querySelector(".browser-site-rename:not([data-done])");
    const at = document.activeElement, from = at && root.contains(at) && "selectionStart" in at ? [at.selectionStart, at.selectionEnd] : null;
    return () => {
      const box = root.querySelector("#br-url");
      if (box && url && url.value) box.value = url.value;
      const row = name && [...root.querySelectorAll(".br-rename")].find((b) => b.dataset.id === name.dataset.id);
      if (row) row.replaceWith(name);  // the box itself: it keeps what it does
      const focus = at === url ? box : at === name && row ? name : null;
      if (focus) { focus.focus(); if (from) focus.setSelectionRange(...from); }
    };
  }

  let drawing = false;
  function render() {
    if (!root) return;
    const typed = typing();
    drawing = true;
    const st = state.status || {};
    const waiting = state.routines.filter((r) => r.status === "needs_login");
    const ap = state.approval;
    root.innerHTML = `
      <div class="page-head">
        <h1>Abdoh's browser</h1>
        <p><span class="brief">${briefHtml("Sign in to your sites there, and Abdoh can read and use them for you. The AI never sees your passwords. || A browser of Abdoh's own, apart from your Chrome or Edge. You sign in yourself (passwords, 2FA, the CMS), and Abdoh can keep track of deadlines too.", "Abdoh's browser")}</span></p>
      </div>

      <div class="card browser-launcher">
        <div class="browser-launcher-row">
          ${st.needs_download
            ? `<button class="btn primary" id="br-install" ${st.installing ? "disabled" : ""}>${globe}<span>${st.installing ? "Downloading Chromium…" : "Download Chromium (needed once)"}</span></button>`
            : `<button class="btn primary" id="br-open-main">${globe}<span>${st.interactive_open ? "Show Abdoh's browser" : "Open Abdoh's browser"}</span></button>`}
          <div class="browser-url-form">
            <input id="br-url" placeholder="Open a site, e.g. cms.sic.saarland" autocomplete="off" aria-label="Address to open in Abdoh's browser">
            <button class="btn" id="br-go">Go</button>
          </div>
          <span class="browser-pill">${esc(engineText(st))}</span>
        </div>
        ${installLine ? `<p class="browser-safety-note">${esc(installLine)}</p>` : ""}
        <p class="browser-safety-note"><span class="brief">${briefHtml("Don't sign in to your bank or password manager here. || Background checks only read. On an “Ask first” site Abdoh can do everything you can, and asks you before anything is sent, posted, bought or deleted. “Full access” skips those prompts — use it only on sites you trust. “Read only” sites are only read. It never leaves the site it's working on.", "Safety")}</span></p>
        <div id="br-hand-over"></div>
      </div>

      ${ap ? `
        <div class="card browser-approval">
          <div><b>Abdoh waits for your OK:</b> ${esc(ap.summary)}</div>
          <div class="muted">${esc(ap.url)}</div>
          ${ap.screenshot_b64 ? `<img class="browser-approval-shot" alt="The page as Abdoh sees it" src="data:image/png;base64,${ap.screenshot_b64}">` : ""}
          <div class="browser-routine-btns">
            <button class="btn small primary" id="br-yes">Do it</button>
            <button class="btn small" id="br-no">Don't</button>
          </div>
        </div>` : ""}

      ${waiting.length ? `
        <div class="banner browser-auth-banner" data-kind="warn">
          <div class="text"><b>Sign in again:</b> ${esc(waiting.map((r) => r.name).join(", "))} paused until you do. <span class="brief">${briefHtml("Sign in, then close the window. || Abdoh checks and goes on. When Edge offers to save the password, say Save: then Abdoh signs in by itself next time.", "Sign in again")}</span></div>
          <button class="btn small primary" id="br-relogin">Sign in again</button>
        </div>` : ""}

      <section class="browser-section" data-part="sites">
        <div class="browser-section-head"><h2>Your sites</h2><span class="muted">${state.sites.length}</span></div>
        ${state.sites.length ? `<div class="browser-site-grid">${sites().map((s) => `
          <div class="card browser-site-card" data-item="${esc(s.id)}">
            <div class="browser-site-top">
              <div><button class="browser-site-name br-rename" data-id="${esc(s.id)}" data-name="${esc(s.name)}" title="Rename">${esc(s.name)}<span class="browser-rename-hint" aria-hidden="true">✎</span></button><div class="browser-site-url">${esc(s.url)}</div>${s.keep_alive ? `<div class="browser-site-url" title="It signs people out when unused">Kept signed in: read every ${esc(s.keep_alive)} min</div>` : ""}</div>
              ${siteBadge(s.login_status)}
            </div>
            ${/(^|[/.])linkedin\.com/i.test(s.url) ? `<div class="muted"><span class="brief">${briefHtml("LinkedIn doesn't allow tools that act for you. || Its rules forbid bots, and it can limit an account that uses one. Now and then for yourself is the least risky; don't let Abdoh do many things in a row there.", "LinkedIn's rules")}</span></div>` : ""}
            ${s.trust === "full_access" ? `<div class="browser-full-warn"><b>Full access:</b> Abdoh can click, post, submit, and delete on ${esc(s.name)} without asking you first.</div>` : ""}
            <div class="browser-site-actions">
              <select class="br-trust${s.trust === "full_access" ? " full" : ""}" data-id="${esc(s.id)}" data-name="${esc(s.name)}" data-prev="${esc(s.trust)}" aria-label="What Abdoh may do on ${esc(s.name)}">
                <option value="read_only" ${s.trust === "read_only" ? "selected" : ""}>Read only</option>
                <option value="ask_first" ${s.trust === "ask_first" ? "selected" : ""}>Ask first</option>
                <option value="full_access" ${s.trust === "full_access" ? "selected" : ""}>Full access</option>
                <option value="blocked" ${s.trust === "blocked" ? "selected" : ""}>Blocked</option>
              </select>
              <button class="btn small primary br-open" data-url="${esc(s.url)}">${s.login_status === "needs_login" ? "Sign in again" : "Open"}</button>
              <button class="btn small br-clear" data-id="${esc(s.id)}" title="Sign out: forget this site's cookies in Abdoh's browser">Sign out</button>
              <button class="btn small br-remove" data-id="${esc(s.id)}" title="Remove it from the list">Remove</button>
            </div>
          </div>`).join("")}</div>`
        : `<div class="card muted">No sites yet. Type an address above (your university's CMS, say), sign in in the window that opens, and it shows here.</div>`}
      </section>

      <section class="browser-section" data-part="routines">
        <div class="browser-section-head"><h2>Routines and deadlines</h2>
          <span class="browser-head-right"><span class="muted">${state.routines.length} routine${state.routines.length === 1 ? "" : "s"} · ${state.deadlines.length} coming up</span>
            ${state.connectors.length ? `<button class="btn small" id="br-watch">Watch a connector</button>` : ""}
            <button class="btn small" id="br-task">Add a task</button>
            <button class="btn small primary" id="br-add">Add a routine</button></span></div>
        <div class="browser-find"></div>
        ${state.routines.length ? `<div class="browser-routine-list">${routines().map((r) => {
          if (r.kind === "task") return taskCard(r);
          const site = siteOf(r);
          const conn = connectorOf(r);
          return `
          <div class="card browser-routine-row" data-item="${esc(r.id)}">
            <div class="browser-routine-info">
              <div class="browser-routine-title"><b>${esc(r.name)}</b>${routineBadge(r.status)}<span class="muted">${esc(r.schedule_label || r.schedule)}${site ? ` · ${esc(site.name)}` : ""}${conn ? ` · ${mark(conn)}${esc(conn.name)}: ${esc(r.watch.tool)}` : ""}</span></div>
              ${r.notes ? `<div class="browser-routine-notes">${esc(r.notes)}${r.save_to ? ` <span class="muted">→ ${esc(r.save_to)}</span>` : ""}</div>` : ""}
              <div class="browser-routine-meta muted">Last checked ${esc(when(r.last_run))}${r.last_summary ? ` · ${esc(r.last_summary)}` : ""}</div>
            </div>
            <div class="browser-routine-btns">
              ${r.status === "needs_login" && site ? `<button class="btn small primary br-open" data-url="${esc(site.url)}">Sign in again</button>` : ""}
              <button class="btn small br-edit" data-id="${esc(r.id)}">Edit</button>
              <button class="btn small br-run" data-id="${esc(r.id)}">Check now</button>
              ${r.status === "paused" ? `<button class="btn small br-resume" data-id="${esc(r.id)}">Resume</button>`
                : `<button class="btn small br-pause" data-id="${esc(r.id)}">Pause</button>`}
              <button class="btn small br-delete" data-id="${esc(r.id)}">Delete</button>
            </div>
          </div>`; }).join("")}</div>`
        : `<div class="card muted">No routines yet. Press <b>Add a routine</b>, or tell Abdoh: “keep checking my CMS courses for new sheets and deadlines”. A <b>task</b> does a job on its schedule: “every Monday, find companies that could buy my app and draft each an email”.</div>`}
        ${state.deadlines.length ? `
          <div class="card browser-deadlines-wrap">
            <h3>Coming up</h3>
            <table class="browser-deadlines-table">
              <thead><tr><th>Course</th><th>What</th><th>Due</th></tr></thead>
              <tbody>${state.deadlines.map((d) => `
                <tr><td><b>${esc(d.course || "–")}</b></td><td>${esc(d.title)}</td><td>${esc(due(d.due_at, d.hours_left))}</td></tr>`).join("")}
              </tbody>
            </table>
          </div>` : ""}
      </section>`;
    drawing = false;
    bind();
    typed();
    listSearch("browser", "Search your routines", () => [...root.querySelectorAll(".browser-routine-list > *")], { place: (box) => root.querySelector(".browser-find").append(box) });
  }

  /* ---------- routines that do the work (story 331) ---------- */

  const MAY = [["mail", "Send emails"], ["chat", "Send chat messages"], ["connectors", "Change things in connected services"], ["calendar", "Change your calendar"], ["websites", "Post and change things on your sites"]];

  function mayWords(may) {
    const names = MAY.filter(([k]) => (may || []).includes(k)).map(([, label]) => label.toLowerCase());
    return names.length ? `May ${names.join(", ")} without asking` : "Drafts emails and asks before anything else";
  }

  /* A task routine: what it does, its last report, and what waits for your OK. */
  function taskCard(r) {
    const held = r.held || [];
    const last = r.last_report;
    return `
          <div class="card browser-routine-row browser-task" data-item="${esc(r.id)}">
            <div class="browser-routine-info">
              <div class="browser-routine-title"><b>${esc(r.name)}</b>${badge("task", "Task")}${routineBadge(r.status)}<span class="muted">${esc(r.schedule_label || r.schedule)}</span></div>
              <div class="browser-routine-notes">${esc(r.what)}</div>
              <div class="browser-routine-meta muted">${esc(mayWords(r.may))} · ${r.last_run ? `Last run ${esc(when(r.last_run))}` : "Not run yet"}${r.last_summary ? ` · ${esc(r.last_summary)}` : ""}</div>
              ${held.length ? `<div class="browser-held">
                <div class="browser-held-head"><b>Waiting for your OK (${held.length})</b>
                  <button class="btn small primary br-held-all" data-id="${esc(r.id)}">Do all</button>
                  <button class="btn small br-held-skip" data-id="${esc(r.id)}">Skip all</button></div>
                ${held.map((h, i) => `<div class="browser-held-row"><span>${esc(h.question)}</span>
                  <span class="browser-held-btns"><button class="btn small br-held-do" data-id="${esc(r.id)}" data-n="${i + 1}">Do it</button>
                  <button class="btn small br-held-skip" data-id="${esc(r.id)}" data-n="${i + 1}">Skip</button></span></div>`).join("")}
              </div>` : ""}
            </div>
            <div class="browser-routine-btns">
              ${last && last.file ? `<button class="btn small br-report" data-id="${esc(r.id)}">Open the report</button>` : ""}
              <button class="btn small br-edit" data-id="${esc(r.id)}">Edit</button>
              <button class="btn small br-run" data-id="${esc(r.id)}">Run now</button>
              ${r.status === "paused" ? `<button class="btn small br-resume" data-id="${esc(r.id)}">Resume</button>`
                : `<button class="btn small br-pause" data-id="${esc(r.id)}">Pause</button>`}
              <button class="btn small br-delete" data-id="${esc(r.id)}">Delete</button>
            </div>
          </div>`;
  }

  function taskDialog(r) {
    const adding = !r;
    if (adding) r = { schedule: "mondays 09:00", schedule_label: "Mondays at 09:00", may: [] };
    const make = (tag, value, extra = {}) => Object.assign(document.createElement(tag), { value: value || "", ...extra });
    const what = make("textarea", r.what, { rows: 5, placeholder: "e.g. Find companies that could buy my app (the repo abdoh on my GitHub), who to contact there, and draft each of them a short email about it." });
    const name = make("input", r.name, { maxLength: 64, placeholder: adding ? "e.g. Find buyers (you can leave this empty)" : "" });
    const notes = make("textarea", r.notes, { rows: 2, placeholder: "e.g. Only companies in Germany. Sign the emails with my name." });
    const folder = make("input", r.save_to, { placeholder: "Documents\\Abdoh\\Routines" });
    const pick = make("button", "", { type: "button", className: "btn small", textContent: "Choose…" });
    pick.onclick = async () => { const f = await call("routine_pick_folder"); if (f) folder.value = f; };
    const folderRow = document.createElement("span");
    folderRow.className = "browser-folder-row";
    folderRow.append(folder, pick);
    const boxes = document.createElement("div");
    boxes.className = "browser-may";
    const checks = MAY.map(([key, label]) => {
      const row = document.createElement("label");
      row.className = "browser-may-row";
      const box = make("input", key, { type: "checkbox", checked: (r.may || []).includes(key) });
      row.append(box, document.createTextNode(label));
      boxes.append(row);
      return box;
    });
    const when = howOften(r.schedule, r.schedule_label);
    const body = document.createElement("div");
    body.className = "browser-edit";
    body.append(
      field("What it does", what, "The whole job, step by step, as you'd tell a person. It can search the web, read your mail, connectors (a GitHub repo, say) and the sites in Abdoh's browser."),
      field("How often", when.node, "Pick one, or Custom… and write it your way (“every Monday at 9”)."),
      field("Without asking you, it may", boxes, "Otherwise it saves emails as drafts in your mail and keeps everything else for your OK."),
      field("Name", name),
      field("Notes for Abdoh", notes),
      field("Save its reports to", folderRow),
    );
    const save = make("button", "", { className: "btn primary", type: "button", textContent: adding ? "Add" : "Save" });
    const cancel = make("button", "", { className: "btn", type: "button", textContent: "Cancel" });
    const spacer = document.createElement("div");
    spacer.className = "spacer";
    const dialog = openModal({ title: adding ? "Add a task" : `Edit “${r.name}”`, body, actions: [spacer, cancel, save] });
    cancel.onclick = () => dialog.close();
    save.onclick = async () => {
      if (!what.value.trim()) { toast("Say what it should do.", true); what.focus(); return; }
      save.disabled = true;
      const changes = { kind: "task", name: name.value.trim(), what: what.value.trim(), notes: notes.value.trim(), save_to: folder.value.trim(),
        may: checks.filter((c) => c.checked).map((c) => c.value) };
      const schedule = when.value();
      if (schedule && (adding || schedule !== r.schedule)) changes.schedule = schedule;
      const res = adding ? await call("routine_add", changes.what, [], changes) : await call("routine_edit", r.id, changes);
      save.disabled = false;
      if (!res || !res.ok) { toast((res && res.error) || (adding ? "Couldn't add it." : "Couldn't change it."), true); return; }
      dialog.close();
      toast(adding ? "Added: it runs on its schedule, or press Run now." : "Saved.");
      refresh();
    };
  }

  async function decideHeld(id, approve, n) {
    const res = await call("routine_decide", id, approve, n ? [Number(n)] : []);
    if (res && res.said) toast(res.said, !res.ok);
    refresh();
  }

  /* ---------- how often, and adding or changing a routine (story 251) ---------- */

  let schedules = null;  // the "How often" list, asked once
  let fastSchedules = null;  // ... and a connector check's, from every 5 minutes

  /* A list of the usual schedules, and Custom…: then a box for your own words ("every 3 hours",
     "weekdays at 7"), which Abdoh reads (and asks its AI about when the words are unusual). */
  function howOften(value, label, list = schedules || []) {
    const node = document.createElement("span");
    node.className = "browser-how-often";
    const select = document.createElement("select");
    select.setAttribute("aria-label", "How often");
    const custom = document.createElement("input");
    custom.placeholder = "e.g. every 3 hours, weekdays at 7";
    custom.setAttribute("aria-label", "How often, in your words");
    const known = list.some((c) => c.value === value);
    select.innerHTML = list.map((c) => `<option value="${esc(c.value)}"${c.value === value ? " selected" : ""}>${esc(c.label)}</option>`).join("")
      + (value && !known ? `<option value="${esc(value)}" selected>${esc(label || value)}</option>` : "")
      + `<option value="__custom">Custom…</option>`;
    custom.hidden = true;
    select.onchange = () => {
      custom.hidden = select.value !== "__custom";
      if (!custom.hidden) custom.focus();
    };
    node.append(select, custom);
    return { node, value: () => (select.value === "__custom" ? custom.value.trim() : select.value) };
  }

  function field(label, input, hint = "") {
    const wrap = document.createElement("label");
    wrap.className = "browser-field";
    const title = document.createElement("span");
    title.className = "browser-field-label";
    title.textContent = label;
    wrap.append(title, input);
    if (hint) { const h = document.createElement("small"); h.className = "muted"; h.textContent = hint; wrap.append(h); }
    return wrap;
  }

  /* One dialog for both: `r` is the routine to change, or null for a new one (which also asks
     where it looks). */
  function routineDialog(r) {
    if (r && r.kind === "task") return taskDialog(r);
    if (r && r.watch && r.watch.connector) return watchDialog(r);
    const adding = !r;
    if (adding) r = { schedule: "every 2h", schedule_label: "Every 2 hours" };
    const make = (tag, value, extra = {}) => Object.assign(document.createElement(tag), { value: value || "", ...extra });
    const name = make("input", r.name, { maxLength: 64, placeholder: adding ? "e.g. My courses (you can leave this empty)" : "" });
    const what = make("textarea", r.what, { rows: 2, placeholder: "e.g. New exercise sheets and deadlines in my courses" });
    const where = make("select", "");
    where.innerHTML = state.sites.map((s) => `<option value="browser:${esc(s.id)}">${esc(s.name)}</option>`).join("")
      + `<option value="">The web (no site)</option>`;
    const notes = make("textarea", r.notes, { rows: 3, placeholder: "e.g. If there's a new exercise sheet, download it. Tell me the deadline too." });
    const folder = make("input", r.save_to, { placeholder: "Your Downloads folder" });
    const pick = make("button", "", { type: "button", className: "btn small", textContent: "Choose…" });
    pick.onclick = async () => { const f = await call("routine_pick_folder"); if (f) folder.value = f; };
    const folderRow = document.createElement("span");
    folderRow.className = "browser-folder-row";
    folderRow.append(folder, pick);
    const when = howOften(r.schedule, r.schedule_label);
    const body = document.createElement("div");
    body.className = "browser-edit";
    const often = field("How often", when.node, "Pick one, or Custom… and write it your way.");
    body.append(
      ...(adding
        ? [field("What it keeps track of", what), field("Where it looks", where), often, field("Name", name)]
        : [field("Name", name), often, field("What it keeps track of", what)]),
      field("Notes for Abdoh", notes, "What else to do or tell you. Abdoh's AI reads these at every check, and does what they ask with what's new (a download, say)."),
      field("Save its downloads to", folderRow),
    );
    const save = make("button", "", { className: "btn primary", type: "button", textContent: adding ? "Add" : "Save" });
    const cancel = make("button", "", { className: "btn", type: "button", textContent: "Cancel" });
    const spacer = document.createElement("div");
    spacer.className = "spacer";
    const dialog = openModal({ title: adding ? "Add a routine" : `Edit “${r.name}”`, body, actions: [spacer, cancel, save] });
    cancel.onclick = () => dialog.close();
    save.onclick = async () => {
      if (adding && !what.value.trim()) { toast("Say what to keep track of.", true); what.focus(); return; }
      save.disabled = true;
      const changes = { name: name.value.trim(), what: what.value.trim(), notes: notes.value.trim(), save_to: folder.value.trim() };
      const schedule = when.value();
      if (schedule && (adding || schedule !== r.schedule)) changes.schedule = schedule;
      const res = adding ? await call("routine_add", changes.what, where.value ? [where.value] : [], changes)
        : await call("routine_edit", r.id, changes);
      save.disabled = false;
      if (!res || !res.ok) { toast((res && res.error) || (adding ? "Couldn't add it." : "Couldn't change it."), true); return; }
      dialog.close();
      toast(adding ? "Added: its first check learns what's there." : "Saved.");
      refresh();
    };
  }

  /* Watch a connector (story 298): one of its tools that only reads is called on the schedule;
     only a different answer is read by the AI, and only what matters is said. */
  function watchDialog(r) {
    const adding = !r;
    const watch = (r && r.watch) || {};
    const make = (tag, value, extra = {}) => Object.assign(document.createElement(tag), { value: value || "", ...extra });
    const usable = state.connectors.filter((c) => (c.watchable || []).length);
    const conn = make("select", "");
    conn.innerHTML = usable.map((c) => `<option value="${esc(c.id)}"${c.id === watch.connector ? " selected" : ""}>${esc(c.name)}</option>`).join("");
    const tool = make("select", "");
    const toolHelp = document.createElement("small");
    toolHelp.className = "muted";
    /* Its details as fields, never JSON (story 305A): a list for choices, Yes/No, a number or
       text, and Choose… where the connector can list what there is (GitHub: your repositories). */
    const values = {};
    for (const [k, v] of Object.entries(watch.args || {})) values[k] = Array.isArray(v) ? v.join(", ") : String(v);
    const details = document.createElement("div");
    details.className = "browser-watch-fields";
    let shown = [];
    let picker = null;
    const pretty = (n) => { const s = n.replace(/([a-z])([A-Z])/g, "$1 $2").replace(/[_-]+/g, " ").trim(); return s.charAt(0).toUpperCase() + s.slice(1); };
    const box = (label, control, hint) => {
      const wrap = document.createElement("div");
      wrap.className = "browser-field";
      const title = document.createElement("span");
      title.className = "browser-field-label";
      title.textContent = label;
      wrap.append(title, control);
      if (hint) { const h = document.createElement("small"); h.className = "muted"; h.textContent = hint; wrap.append(h); }
      return wrap;
    };
    const closePicker = () => { if (picker) { picker.remove(); picker = null; } };
    const openPicker = (c, f, wrap) => {
      const again = picker && picker._field === f.name;
      closePicker();
      if (again) return;
      const github = c.kind === "github";
      const search = make("input", "", { type: "search", spellcheck: false, placeholder: github ? "Search your repositories" : `Search ${pretty(f.name).toLowerCase()}` });
      search.setAttribute("aria-label", search.placeholder);
      const list = document.createElement("div");
      list.className = "browser-pick-list";
      list.setAttribute("role", "listbox");
      const note = document.createElement("small");
      note.className = "muted";
      picker = document.createElement("div");
      picker.className = "browser-picker";
      picker._field = f.name;
      picker.append(search, note, list);
      wrap.append(picker);
      let items = [];
      let at = 0;
      let asked = 0;
      const choose = (item) => {
        Object.assign(values, item.fill || {});
        for (const input of details.querySelectorAll("[data-name]")) if (input.dataset.name in (item.fill || {})) input.value = values[input.dataset.name];
        closePicker();
      };
      const mark = () => list.querySelectorAll(".browser-pick-item").forEach((b, i) => b.classList.toggle("active", i === at));
      const draw = () => {
        list.replaceChildren(...items.map((item, i) => {
          const b = make("button", "", { type: "button", className: "browser-pick-item" });
          b.setAttribute("role", "option");
          const strong = document.createElement("b");
          strong.textContent = item.label;
          b.append(strong);
          if (item.about) { const s = document.createElement("small"); s.textContent = item.about; b.append(s); }
          b.onclick = () => choose(item);
          b.onmouseenter = () => { at = i; mark(); };
          return b;
        }));
        mark();
      };
      const ask = async () => {
        const mine = ++asked;
        note.textContent = "Looking…";
        const res = await call("connector_choices", c.id, f.name, search.value.trim());
        if (mine !== asked || !picker) return;
        items = (res && res.ok && res.items) || [];
        at = 0;
        note.textContent = !res || !res.ok ? ((res && res.error) || "Couldn't ask it.")
          : items.length ? "" : search.value.trim() ? "Nothing matches: type it in the box instead." : "Nothing to choose from.";
        draw();
      };
      let timer = 0;
      search.oninput = () => { clearTimeout(timer); timer = setTimeout(ask, 300); };
      search.onkeydown = (e) => {
        if (e.key === "Escape") { e.stopPropagation(); closePicker(); return; }
        if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); if (items.length) { at = (at + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length; mark(); list.children[at].scrollIntoView({ block: "nearest" }); } }
        if (e.key === "Enter") { e.preventDefault(); if (items[at]) choose(items[at]); }
      };
      search.focus();
      ask();
    };
    const drawDetails = (c, t) => {
      closePicker();
      details.replaceChildren();
      shown = (t && t.fields) || [];
      for (const f of shown) {
        let input;
        if (f.choices || f.type === "boolean") {
          input = make("select", "");
          const options = f.choices ? f.choices.map((x) => [x, x]) : [["true", "Yes"], ["false", "No"]];
          input.innerHTML = `<option value="">${f.needed ? "Choose…" : "Any"}</option>` + options.map(([v, label]) => `<option value="${esc(v)}">${esc(label)}</option>`).join("");
        } else {
          input = make("input", "", { type: f.type === "integer" || f.type === "number" ? "number" : "text", spellcheck: false });
          input.placeholder = f.default !== undefined ? String(f.default) : f.type === "array" ? "one, another" : "";
        }
        input.dataset.name = f.name;
        input.value = values[f.name] || "";
        input.setAttribute("aria-label", pretty(f.name));
        input.oninput = input.onchange = () => { values[f.name] = input.value; };
        let control = input;
        if (f.pick) {
          control = document.createElement("div");
          control.className = "browser-pick-row";
          const chooseBtn = make("button", "", { type: "button", className: "btn", textContent: "Choose…" });
          control.append(input, chooseBtn);
          chooseBtn.onclick = () => openPicker(c, f, wrap);
        }
        const wrap = box(pretty(f.name) + (f.needed ? " *" : ""), control, f.about || "");
        details.append(wrap);
      }
      if (!shown.length && t) {
        const none = document.createElement("small");
        none.className = "muted";
        none.textContent = "It needs no details.";
        details.append(none);
      }
    };
    const fill = () => {
      const c = usable.find((x) => x.id === conn.value);
      const tools = (c && c.watchable) || [];
      tool.innerHTML = tools.map((t) => `<option value="${esc(t.name)}"${t.name === watch.tool ? " selected" : ""}>${esc(t.name)}</option>`).join("");
      describe();
    };
    const describe = () => {
      const c = usable.find((x) => x.id === conn.value);
      const t = ((c && c.watchable) || []).find((x) => x.name === tool.value);
      toolHelp.textContent = t ? t.description : "";
      drawDetails(c, t);
    };
    conn.onchange = fill;
    tool.onchange = describe;
    const what = make("textarea", r ? r.what : "", { rows: 2, placeholder: "e.g. Tell me when someone pushes to my app repo" });
    const name = make("input", r ? r.name : "", { maxLength: 64, placeholder: "You can leave this empty" });
    const when = howOften(r ? r.schedule : "every 1h", r ? r.schedule_label : "Every hour", fastSchedules || []);
    const toolField = field("What it checks", tool);
    toolField.append(toolHelp);
    const body = document.createElement("div");
    body.className = "browser-edit";
    body.append(
      field("What to tell you about", what),
      ...(adding ? [field("Connector", conn), toolField,
        box("Details", details, "")] : []),
      field("How often", when.node, "From every 5 minutes to once a week, or your own words with Custom…; when nothing changed, no AI is used."),
      field("Name", name));
    const save = make("button", "", { className: "btn primary", type: "button", textContent: adding ? "Watch it" : "Save" });
    const cancel = make("button", "", { className: "btn", type: "button", textContent: "Cancel" });
    const spacer = document.createElement("div");
    spacer.className = "spacer";
    const dialog = openModal({ title: adding ? "Watch a connector" : `Edit “${r.name}”`, body, actions: [spacer, cancel, save] });
    cancel.onclick = () => dialog.close();
    fill();
    save.onclick = async () => {
      if (!what.value.trim()) { toast("Say what to tell you about.", true); what.focus(); return; }
      const parsed = {};
      const missing = [];
      for (const f of adding ? shown : []) {
        const v = String(values[f.name] ?? "").trim();
        if (!v) { if (f.needed) missing.push(f); continue; }
        if (f.type === "integer" || f.type === "number") {
          if (Number.isNaN(Number(v))) { toast(`${pretty(f.name)} is a number.`, true); return; }
          parsed[f.name] = Number(v);
        } else if (f.type === "boolean") parsed[f.name] = v === "true";
        else if (f.type === "array") parsed[f.name] = v.split(",").map((s) => s.trim()).filter(Boolean);
        else parsed[f.name] = v;
      }
      if (missing.length) {
        toast(`Fill in ${missing.map((f) => pretty(f.name)).join(" and ")}.`, true);
        const first = details.querySelector(`[data-name="${CSS.escape(missing[0].name)}"]`);
        if (first) first.focus();
        return;
      }
      const changes = { name: name.value.trim(), what: what.value.trim() };
      const schedule = when.value();
      if (schedule && (adding || schedule !== r.schedule)) changes.schedule = schedule;
      if (adding) changes.watch = { connector: conn.value, tool: tool.value, args: parsed };
      save.disabled = true;
      const res = adding ? await call("routine_add", changes.what, [`connector:${conn.value}`], changes)
        : await call("routine_edit", r.id, changes);
      save.disabled = false;
      if (!res || !res.ok) { toast((res && res.error) || "Couldn't save it.", true); return; }
      dialog.close();
      toast(adding ? "Watching: its first check learns what's there." : "Saved.");
      refresh();
    };
  }

  let asked = 0;
  async function refresh() {
    const turn = asked += 1;
    root = document.getElementById("browser-content");
    if (!root) return;
    if (!schedules) schedules = (await call("routine_schedules")) || [];
    if (!fastSchedules) fastSchedules = (await call("routine_schedules", true)) || [];
    const [status, sites, routines, deadlines, approval, conns] = await Promise.all([
      call("browser_status"), call("browser_sites"), call("routines_list"),
      call("browser_deadlines", 14), call("browser_pending_approval"), call("connectors_state"),
    ]);
    if (turn !== asked) return;  // asked again meanwhile: that one knows more
    state = { status: status || {}, sites: sites || [], routines: routines || [], deadlines: deadlines || [], approval: approval || null,
      connectors: ((conns && conns.connected) || []).filter((c) => c.on) };
    render();
    homeButton(state.status);
  }

  async function openBrowser(url) {
    const res = await call("browser_open", url || "");
    if (!res) return;
    if (!res.ok) toast(res.error || "Abdoh's browser didn't open.", true);
    if (res.status) homeButton(res.status);
    if (shown) refresh();
  }

  function bind() {
    const on = (sel, fn) => root.querySelectorAll(sel).forEach((node) => { node.onclick = () => fn(node); });
    const handOver = toggle(App.settings.browser_hand_over !== false, (value) => saveSettings({ browser_hand_over: value })
      .then((ok) => { if (!ok) handOver.checked = !value; }), "Open a site that needs me");
    root.querySelector("#br-hand-over").append(row("Open a site that needs me",
      "For a CAPTCHA or a sign-in in the middle of a task. || Abdoh opens its window right there and says so. Solve it or sign in, and Abdoh goes on by itself.", handOver));
    const noAsking = toggle(App.settings.browser_without_asking !== false, (value) => saveSettings({ browser_without_asking: value })
      .then((ok) => { if (!ok) noAsking.checked = !value; }), "Don't ask when I say so");
    root.querySelector("#br-hand-over").append(row("Don't ask when I say so",
      "“Post it, no need to ask me”: done without your OK. || Only what you asked for, and only on a site set to “Ask first”. Before each step Abdoh compares it with your own words, and asks you when they don't plainly cover it. A task that repeats has its own boxes for this.", noAsking));
    on("#br-open-main", () => openBrowser(""));
    on("#br-install", async () => { installLine = "Starting the download…"; await call("browser_install"); refresh(); });
    const url = root.querySelector("#br-url");
    const go = () => { if (url.value.trim()) openBrowser(url.value.trim()); };
    on("#br-go", go);
    if (url) url.onkeydown = (e) => { if (e.key === "Enter") go(); };
    on("#br-yes", async () => { await call("browser_approve", true); refresh(); });
    on("#br-no", async () => { await call("browser_approve", false); refresh(); });
    on("#br-relogin", () => {
      const site = state.routines.filter((r) => r.status === "needs_login").map(siteOf).find(Boolean);
      openBrowser(site ? site.url : "");
    });
    on(".br-open", (b) => openBrowser(b.dataset.url));
    root.querySelectorAll(".br-trust").forEach((sel) => {
      sel.onchange = async () => {
        const prev = sel.dataset.prev || "read_only";
        const next = sel.value;
        if (next === "full_access" && prev !== "full_access") {
          const name = sel.dataset.name || "this site";
          const ok = await confirmBox(
            `Give Abdoh full access to ${name}? Abdoh will be able to click, submit, post, send, and delete on ${name} without asking you first. Only use Full access on sites you trust — untrusted instructions on a web page could still be risky.`,
            "Allow full access",
            true
          );
          if (!ok) { sel.value = prev; return; }
        }
        const res = await call("browser_set_trust", sel.dataset.id, next);
        if (res && !res.ok) toast(res.error || "Couldn't change site access.", true);
        refresh();
      };
    });
    on(".br-clear", async (b) => {
      if (!b.dataset.sure) {  // a second click: every site on the same profile is signed out
        b.dataset.sure = "1";
        b.textContent = "Sign out of all?";
        b.title = "Abdoh's window closes, and every site in it is signed out";
        return;
      }
      await call("browser_clear_session", b.dataset.id);
      toast("Signed out.");
      refresh();
    });
    on(".br-remove", async (b) => { await call("browser_remove_site", b.dataset.id); refresh(); });
    on(".br-rename", (b) => {  // the name becomes a box: Enter (or leaving it) keeps, Esc doesn't
      const box = document.createElement("input");
      box.className = "browser-site-rename";
      box.dataset.id = b.dataset.id;
      box.value = b.dataset.name;
      box.maxLength = 40;
      box.setAttribute("aria-label", "The site's name");
      b.replaceWith(box);
      box.focus();
      box.select();
      let done = false;
      const keep = async () => {
        if (done) return;
        done = true;
        box.dataset.done = "1";
        const name = box.value.trim();
        if (name && name !== b.dataset.name) {
          const res = await call("browser_rename_site", b.dataset.id, name);
          if (res && !res.ok) toast(res.error || "Couldn't rename it.", true);
        }
        refresh();
      };
      box.onkeydown = (e) => {
        if (e.key === "Enter") keep();
        else if (e.key === "Escape") { done = true; box.dataset.done = "1"; refresh(); }
      };
      box.onblur = () => { if (!drawing) keep(); };  // not when the page is only drawn again
    });
    on("#br-add", () => routineDialog(null));
    on("#br-task", () => taskDialog(null));
    on(".br-held-all", (b) => decideHeld(b.dataset.id, true));
    on(".br-held-do", (b) => decideHeld(b.dataset.id, true, b.dataset.n));
    on(".br-held-skip", (b) => decideHeld(b.dataset.id, false, b.dataset.n));
    on(".br-report", (b) => call("routine_open_report", b.dataset.id));
    on("#br-watch", () => watchDialog(null));
    on(".br-edit", (b) => { const r = state.routines.find((x) => x.id === b.dataset.id); if (r) routineDialog(r); });
    on(".br-run", async (b) => {
      const r = state.routines.find((x) => x.id === b.dataset.id);
      await call("routine_run", b.dataset.id);
      toast(r && r.kind === "task" ? "Working on it: I'll tell you when the report is ready." : "Checking…");
    });
    on(".br-pause", async (b) => { await call("routine_pause", b.dataset.id); refresh(); });
    on(".br-resume", async (b) => { await call("routine_resume", b.dataset.id); refresh(); });
    on(".br-delete", async (b) => { await call("routine_delete", b.dataset.id); refresh(); });
  }

  /* The Home top bar's globe: opens the window; says when it's open or Abdoh is reading. */
  function homeButton(st) {
    const btn = document.getElementById("browser-quick-btn");
    if (!btn || !st) return;
    const label = btn.querySelector("span");
    const busy = st.busy && !st.interactive_open;
    btn.classList.toggle("active", Boolean(st.interactive_open || busy));
    if (label) label.textContent = st.interactive_open ? "Browser open" : busy ? "Reading…" : "Browser";
    btn.title = busy ? `Abdoh's browser: ${st.active_task || "reading"}` : "Open Abdoh's browser";
  }

  function event(kind, value) {
    if (kind === "browser_status") {
      homeButton(value);
      if (shown) { state.status = { ...state.status, ...value }; render(); }
    } else if (kind === "browser_install") {
      installLine = value && value.done ? (value.ok ? "Chromium is ready." : `The download didn't work: ${value.error || ""}`) : (value && value.line) || "";
      if (value && value.done && !value.ok) toast("Chromium didn't download.", true);
      if (shown) render();
    } else if (kind === "browser_approval") {
      if (value) toast(`Abdoh's browser waits for your OK: ${value.summary}`);
      if (shown) refresh();
    } else if ((kind === "routines" || kind === "routine_alert" || kind === "browser_sites") && shown) {
      refresh();
    }
  }

  const quick = document.getElementById("browser-quick-btn");
  if (quick) quick.onclick = () => openBrowser("");
  customizable("browser", {
    hide: true, draw: render,
    parts: () => [{ name: "sites", label: "Your sites" }, { name: "routines", label: "Routines and deadlines" }],
    // work that waits for your OK is never hidden
    must: () => (state.routines.some((r) => r.status === "needs_login" || (r.held || []).length) ? ["routines"] : []),
    lists: () => [
      { place: "list.sites", within: "sites", newLast: true, items: state.sites.map((s) => ({ name: s.id, label: s.name })) },
      { place: "list.routines", within: "routines", newLast: true, items: state.routines.map((r) => ({ name: r.id, label: r.name })) }],
  });

  registerPage("browser", {
    boot: () => call("browser_status").then(homeButton),  // once Abdoh answers
    show: () => { shown = true; refresh(); },
    hide: () => { shown = false; },
    event,
  });
})();
