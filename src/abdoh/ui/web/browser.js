/* Abdoh's Private Browser & Stateful Routines page (Epic 16, Story 230). */
(() => {
  const esc = (s) => String(s == null ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

  let root = null;
  let state = { status: null, sites: [], routines: [], deadlines: [], approval: null, loading: false };

  function fmtDue(iso, hoursLeft) {
    if (!iso) return "—";
    try {
      const d = new Date(iso);
      const label = d.toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
      if (typeof hoursLeft === "number" && Number.isFinite(hoursLeft)) {
        if (hoursLeft < 1) return `${label} (<1h)`;
        if (hoursLeft < 48) return `${label} (${Math.round(hoursLeft)}h)`;
        return `${label} (${Math.round(hoursLeft / 24)}d)`;
      }
      return label;
    } catch {
      return iso;
    }
  }

  function statusBadge(st) {
    if (st === "ok") return `<span class="browser-badge ok">Signed in</span>`;
    if (st === "needs_login") return `<span class="browser-badge warn">Needs login</span>`;
    return `<span class="browser-badge muted">Unknown</span>`;
  }

  function routineBadge(st) {
    if (st === "active") return `<span class="browser-badge ok">Active</span>`;
    if (st === "needs_login") return `<span class="browser-badge warn">Needs login</span>`;
    if (st === "error") return `<span class="browser-badge err">Error</span>`;
    return `<span class="browser-badge muted">Paused</span>`;
  }

  function render() {
    if (!root) return;
    const st = state.status || {};
    const pausedAuth = state.routines.filter((r) => r.status === "needs_login");
    const engineLabel = st.channel ? `Using ${st.channel.toUpperCase()}` : "Private Chromium";
    const liveLabel = st.interactive_open ? "Browser window open" : (st.busy ? "Checking in background…" : "Ready");

    root.innerHTML = `
      <div class="page-head">
        <h1>Abdoh's Browser</h1>
        <p>A dedicated, isolated browser profile where you sign in once (passwords, SSO, 2FA) so Abdoh can read logged-in portals and track deadlines for you — without ever touching your personal Chrome or Edge.</p>
      </div>

      <div class="card browser-launcher">
        <div class="browser-launcher-row">
          <button class="btn primary" id="br-open-main">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="width:16px;height:16px"><circle cx="12" cy="12" r="9"/><path d="M3.6 9h16.8M3.6 15h16.8M12 3a14 14 0 0 0 0 18M12 3a14 14 0 0 1 0 18"/></svg>
            <span>Open Abdoh's Browser</span>
          </button>
          <div class="browser-url-form">
            <input id="br-url-input" placeholder="Open a site, e.g. cms.sic.saarland" autocomplete="off" aria-label="Site URL to open in Abdoh's browser">
            <button class="btn" id="br-open-url">Go</button>
          </div>
          <span class="browser-pill">${esc(engineLabel)} · ${esc(liveLabel)}</span>
        </div>
        <p class="browser-safety-note">Safety tip: sign into university portals and everyday tools here, not your primary banking or password manager. Background checks are strictly read-only and domain-locked.</p>
      </div>

      ${state.approval ? `
        <div class="banner browser-auth-banner" data-kind="warn">
          <div class="text">
            <b>Approval needed:</b> Abdoh wants to <b>${esc(state.approval.summary)}</b>.
          </div>
          <button class="btn small primary" id="br-approve-yes">Approve</button>
          <button class="btn small" id="br-approve-no">Deny</button>
        </div>
      ` : ""}

      ${pausedAuth.length ? `
        <div class="banner browser-auth-banner" data-kind="warn">
          <div class="text"><b>Sign-in needed:</b> ${esc(pausedAuth.map((r) => r.name).join(", "))} paused until you sign in again.</div>
          <button class="btn small primary" id="br-relogin-banner">Sign in again</button>
        </div>
      ` : ""}

      <section class="browser-section">
        <div class="browser-section-head">
          <h2>Your Sites</h2>
          <span class="muted">${state.sites.length} registered</span>
        </div>
        ${state.sites.length ? `
          <div class="browser-site-grid">
            ${state.sites.map((s) => `
              <div class="card browser-site-card" data-site="${esc(s.id)}">
                <div class="browser-site-top">
                  <div>
                    <div class="browser-site-name">${esc(s.name)}</div>
                    <div class="browser-site-url">${esc(s.url)}</div>
                  </div>
                  ${statusBadge(s.login_status)}
                </div>
                <div class="browser-site-actions">
                  <select class="br-trust" data-id="${esc(s.id)}" aria-label="Trust tier for ${esc(s.name)}">
                    <option value="read_only" ${s.trust === "read_only" ? "selected" : ""}>Read-only</option>
                    <option value="ask_first" ${s.trust === "ask_first" ? "selected" : ""}>Ask first</option>
                    <option value="blocked" ${s.trust === "blocked" ? "selected" : ""}>Blocked</option>
                  </select>
                  <button class="btn small primary br-open-site" data-url="${esc(s.url)}">${s.login_status === "needs_login" ? "Sign in again" : "Open"}</button>
                  <button class="btn small br-clear-site" data-id="${esc(s.id)}">Clear session</button>
                </div>
              </div>
            `).join("")}
          </div>
        ` : `<div class="card muted">No sites signed in yet. Click <b>Open Abdoh's Browser</b> above to sign into your first portal.</div>`}
      </section>

      <section class="browser-section">
        <div class="browser-section-head">
          <h2>Routines &amp; Upcoming Deadlines</h2>
          <span class="muted">${state.routines.length} routines · ${state.deadlines.length} upcoming</span>
        </div>

        <div class="card browser-add-routine">
          <input id="br-routine-what" placeholder="Track something recurring, e.g. Check Saarland CMS for new sheets & deadlines" aria-label="What to track">
          <input id="br-routine-sched" value="every 2h" placeholder="every 2h / daily 08:00" aria-label="Schedule" style="max-width:140px">
          <button class="btn primary" id="br-routine-add">Add routine</button>
        </div>

        ${state.routines.length ? `
          <div class="browser-routine-list">
            ${state.routines.map((r) => `
              <div class="card browser-routine-row">
                <div class="browser-routine-info">
                  <div class="browser-routine-title">
                    <b>${esc(r.name)}</b>
                    ${routineBadge(r.status)}
                    <span class="muted">${esc(r.schedule)}</span>
                  </div>
                  <div class="browser-routine-meta muted">${esc(r.last_summary || r.what)}</div>
                </div>
                <div class="browser-routine-btns">
                  <button class="btn small br-run-routine" data-id="${esc(r.id)}">Run now</button>
                  ${r.status === "paused"
                    ? `<button class="btn small br-resume-routine" data-id="${esc(r.id)}">Resume</button>`
                    : `<button class="btn small br-pause-routine" data-id="${esc(r.id)}">Pause</button>`}
                  <button class="btn small br-del-routine" data-id="${esc(r.id)}">Delete</button>
                </div>
              </div>
            `).join("")}
          </div>
        ` : `<div class="card muted">No routines yet. Add one above or tell Abdoh: <i>“Keep checking my CMS courses every 2 hours.”</i></div>`}

        ${state.deadlines.length ? `
          <div class="card browser-deadlines-wrap">
            <h3>Upcoming Deadlines</h3>
            <table class="browser-deadlines-table">
              <thead><tr><th>Course</th><th>Assignment / Item</th><th>Due</th><th>Source</th></tr></thead>
              <tbody>
                ${state.deadlines.map((d) => `
                  <tr>
                    <td><b>${esc(d.course || "—")}</b></td>
                    <td>${esc(d.title)}</td>
                    <td>${esc(fmtDue(d.due_at, d.hours_left))}</td>
                    <td class="muted">${esc(d.routine_name)}</td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
        ` : ""}
      </section>
    `;

    bindEvents();
  }

  async function refresh() {
    if (!window.Abdoh || !Abdoh.api) return;
    const api = Abdoh.api;
    if (!api.browser_status) return;
    try {
      const [status, sites, routines, deadlines, approval] = await Promise.all([
        api.browser_status(),
        api.browser_sites ? api.browser_sites() : [],
        api.routines_list ? api.routines_list() : [],
        api.browser_deadlines ? api.browser_deadlines(14) : [],
        api.browser_pending_approval ? api.browser_pending_approval() : null,
      ]);
      state = { status, sites: sites || [], routines: routines || [], deadlines: deadlines || [], approval: approval || null, loading: false };
      render();
    } catch (e) {
      if (Abdoh.toast) Abdoh.toast(`Couldn't load Browser page: ${e}`, "error");
    }
  }

  async function openBrowser(url) {
    const api = Abdoh.api;
    if (!api || !api.browser_open) return;
    const res = await api.browser_open(url || "");
    if (res && res.ok) {
      if (Abdoh.toast) Abdoh.toast("Opened Abdoh's browser.");
      refresh();
    } else if (res && res.error && Abdoh.toast) {
      Abdoh.toast(res.error, "error");
    }
  }

  function bindEvents() {
    if (!root) return;
    const openMain = root.querySelector("#br-open-main");
    if (openMain) openMain.onclick = () => openBrowser("");

    const urlInput = root.querySelector("#br-url-input");
    const openUrlBtn = root.querySelector("#br-open-url");
    if (openUrlBtn && urlInput) {
      const go = () => openBrowser(urlInput.value.trim());
      openUrlBtn.onclick = go;
      urlInput.onkeydown = (e) => { if (e.key === "Enter") go(); };
    }

    const approveYes = root.querySelector("#br-approve-yes");
    if (approveYes) {
      approveYes.onclick = async () => {
        const res = await Abdoh.api.browser_approve(true);
        if (Abdoh.toast) Abdoh.toast(res && res.summary ? res.summary : "Action approved.");
        refresh();
      };
    }
    const approveNo = root.querySelector("#br-approve-no");
    if (approveNo) {
      approveNo.onclick = async () => {
        await Abdoh.api.browser_approve(false);
        if (Abdoh.toast) Abdoh.toast("Action cancelled.");
        refresh();
      };
    }

    const relogin = root.querySelector("#br-relogin-banner");
    if (relogin) {
      relogin.onclick = () => {
        const s = state.sites.find((x) => x.login_status === "needs_login") || state.sites[0];
        openBrowser(s ? s.url : "");
      };
    }

    root.querySelectorAll(".br-open-site").forEach((btn) => {
      btn.onclick = () => openBrowser(btn.dataset.url || "");
    });
    root.querySelectorAll(".br-trust").forEach((sel) => {
      sel.onchange = async () => {
        await Abdoh.api.browser_set_trust(sel.dataset.id, sel.value);
        refresh();
      };
    });
    root.querySelectorAll(".br-clear-site").forEach((btn) => {
      btn.onclick = async () => {
        await Abdoh.api.browser_clear_session(btn.dataset.id);
        if (Abdoh.toast) Abdoh.toast("Session cleared.");
        refresh();
      };
    });

    const addBtn = root.querySelector("#br-routine-add");
    if (addBtn) {
      addBtn.onclick = async () => {
        const what = (root.querySelector("#br-routine-what")?.value || "").trim();
        const sched = (root.querySelector("#br-routine-sched")?.value || "every 2h").trim();
        if (!what) return;
        const firstSite = state.sites[0];
        const sources = firstSite ? [`browser:${firstSite.id}`] : [];
        await Abdoh.api.routine_add(what, sched, sources, what.slice(0, 48));
        if (Abdoh.toast) Abdoh.toast("Routine added.");
        refresh();
      };
    }

    root.querySelectorAll(".br-run-routine").forEach((btn) => {
      btn.onclick = async () => {
        await Abdoh.api.routine_run(btn.dataset.id);
        if (Abdoh.toast) Abdoh.toast("Running routine…");
      };
    });
    root.querySelectorAll(".br-pause-routine").forEach((btn) => {
      btn.onclick = async () => { await Abdoh.api.routine_pause(btn.dataset.id); refresh(); };
    });
    root.querySelectorAll(".br-resume-routine").forEach((btn) => {
      btn.onclick = async () => { await Abdoh.api.routine_resume(btn.dataset.id); refresh(); };
    });
    root.querySelectorAll(".br-del-routine").forEach((btn) => {
      btn.onclick = async () => { await Abdoh.api.routine_delete(btn.dataset.id); refresh(); };
    });
  }

  function init() {
    root = document.getElementById("browser-content");
    const quickBtn = document.getElementById("browser-quick-btn");
    if (quickBtn) quickBtn.onclick = () => openBrowser("");

    if (window.Abdoh) {
      if (Abdoh.onPage) Abdoh.onPage("browser", refresh);
      if (Abdoh.on) {
        Abdoh.on("browser_status", () => { if (document.getElementById("page-browser")?.classList.contains("active")) refresh(); });
        Abdoh.on("routines", () => { if (document.getElementById("page-browser")?.classList.contains("active")) refresh(); });
        Abdoh.on("browser_approval", () => { if (document.getElementById("page-browser")?.classList.contains("active")) refresh(); });
      }
      if (new URLSearchParams(location.search).get("page") === "browser") {
        setTimeout(() => document.querySelector('.nav button[data-page="browser"]')?.click(), 150);
      }
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
