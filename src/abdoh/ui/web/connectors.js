/* The Connectors page (ABDOH_EPIC_23.md, story 296): online services Abdoh uses for you through
   their MCP servers, with whichever AI answers. Connected ones on top (status, tools, what the AI
   may do without asking, check again, disconnect), then the catalog to add one (a sign-in in the
   browser, or a token pasted here), a custom one, Google (built in) and the connectors of your
   Claude account (moved here from Permissions). Tokens never come back to this page. */
"use strict";

(() => {
  const PERMISSION_HELP = {
    "read only": "Abdoh only looks: it never changes anything there.",
    ask: "Abdoh tells you what it's about to change and waits for your yes.",
    allow: "Abdoh makes changes there without asking first.",
  };
  const state = { view: null, waiting: {}, chats: null, chatTimer: 0 };  // waiting: id → the sign-in being polled
  const CHAT_COLORS = { whatsapp: "#25D366", telegram: "#229ED9" };
  const CHAT_HELP = {
    read: "Abdoh reads your messages when you ask; it never sends.",
    ask: "Abdoh says who and what, and sends on your yes.",
    send: "Abdoh sends when you tell it to, without asking again.",
  };

  const active = () => $("#page-connectors").classList.contains("active");

  function since(seconds) {
    if (!seconds) return "";
    const ago = Math.max(0, Date.now() / 1000 - seconds);
    if (ago < 90) return "just now";
    if (ago < 3600) return `${Math.round(ago / 60)} min ago`;
    if (ago < 86400) return `${Math.round(ago / 3600)} h ago`;
    const days = Math.round(ago / 86400);
    return days === 1 ? "yesterday" : `${days} days ago`;
  }

  /* The service's own logo (logos.js, story 305B); Custom ones keep a letter on their colour. */
  function tile(item, big = false) {
    const key = window.Logos ? Logos.brand(item.kind || item.id, item.name) : "";
    if (key) return el("span", { class: `cn-tile logo${big ? " big" : ""}`, "aria-hidden": "true", html: Logos.svg(key) });
    return el("span", { class: big ? "cn-tile big" : "cn-tile", style: `--tile:${item.color || "#64748b"}`, "aria-hidden": "true" },
      (item.name || "?").trim()[0].toUpperCase());
  }

  const PARTS = [["chat", "Chat apps"], ["connected", "Connected"], ["add", "Add a connector"], ["builtin", "Built in"], ["claude", "From your Claude account"]];
  function named(name, node) { node.dataset.part = name; return node; }

  function section(title, lead, ...children) {
    return el("div", { class: "cn-section" }, el("h2", {}, title), lead ? el("p", { class: "lead" }, brief(lead, title)) : null, ...children);
  }

  async function load() {
    const [view, chats] = await Promise.all([call("connectors_state"), call("chat_apps_state")]);
    if (!view) return;
    state.view = view;
    state.chats = chats;
    render();
    pollChats();
  }

  /* ---------- chat apps (ABDOH_EPIC_25.md, stories 319-324) ---------- */

  /* While an app shows its QR code (or opens), its card is redrawn every 2 s. */
  function pollChats() {
    clearTimeout(state.chatTimer);
    const busy = ((state.chats || {}).apps || []).some((a) => ["linking", "starting"].includes(a.status));
    if (!busy || !active()) return;
    state.chatTimer = setTimeout(async () => {
      const chats = await call("chat_apps_state");
      if (chats && active()) { state.chats = chats; redrawChats(); }
      pollChats();
    }, 2000);
  }

  function redrawChats() {
    const box = $("#cn-chat-apps");
    if (box) box.replaceWith(named("chat", chatAppsSection()));
  }

  async function linkChat(app) {
    if (!app.understood) {
      if (!(await confirmBox(app.risk, "I understand, link it"))) return;
      await call("chat_app_understood", app.id);
    }
    const result = await call("chat_app_link", app.id);
    if (!result || !result.ok) return toast((result && result.error) || "Couldn't open it.", true);
    state.chats = await call("chat_apps_state");
    redrawChats();
    pollChats();
  }

  function chatCard(app) {
    const status = el("span", { class: `cn-status chat-${app.status}` }, el("i"), app.words);
    const linking = app.status === "linking" || app.status === "starting";
    const select = el("select", { class: "input cn-perm", "aria-label": `What Abdoh may do in ${app.name}` },
      ...Object.entries(app.permissions).map(([value, label]) => el("option", { value, selected: value === app.permission }, label)));
    const help = el("small", { class: "cn-perm-help" }, CHAT_HELP[app.permission] || "");
    select.addEventListener("change", async () => {
      const result = await call("chat_app_permission", app.id, select.value);
      if (!result || !result.ok) { select.value = app.permission; return toast("Couldn't change it.", true); }
      app.permission = select.value;
      help.textContent = CHAT_HELP[app.permission] || "";
      toast(`${app.name}: ${app.permissions[app.permission]}`);
    });
    const unlink = el("button", { class: "btn small danger", onclick: async () => {
      if (!(await confirmBox(`Unlink ${app.name}? Abdoh forgets the link; also remove it on your phone under Linked devices.`, "Unlink", true))) return;
      await call("chat_app_unlink", app.id);
      toast(`${app.name} unlinked`);
      load();
    } }, linking && !app.linked ? "Cancel" : "Unlink");
    const link = el("button", { class: "btn small primary", onclick: () => linkChat(app) }, "Link");
    const steps = app.id === "whatsapp"
      ? "On your phone: WhatsApp → Settings → Linked devices → Link a device, then scan this."
      : "On your phone: Telegram → Settings → Devices → Link Desktop Device, then scan this.";
    const qr = app.status === "linking"
      ? el("div", { class: "cn-qr" },
        app.qr ? el("img", { src: app.qr, alt: `${app.name}'s QR code` }) : el("div", { class: "cn-qr-wait" }, "Loading the QR code…"),
        el("p", {}, steps))
      : null;
    const facts = app.linked ? "Ask Abdoh: “any new messages?”, “what did Sara say?”, “tell Sara I'll be late”."
      : `Read and send ${app.name} messages by talking to Abdoh.`;
    return el("div", { class: "cn-card", "data-id": `chat-${app.id}` },
      el("div", { class: "cn-card-head" }, tile({ id: app.id, name: app.name, color: CHAT_COLORS[app.id] }, true),
        el("div", { class: "cn-card-title" }, el("b", {}, app.name), status, el("small", {}, facts))),
      qr,
      el("div", { class: "cn-card-foot" },
        app.linked ? el("label", { class: "cn-perm-label" }, "What Abdoh may do") : null,
        app.linked ? el("div", { class: "cn-perm-wrap" }, select, help) : null,
        el("div", { class: "cn-actions" }, app.linked || linking ? unlink : link)));
  }

  function awayCard(chats) {
    const away = chats.away;
    const linked = (chats.apps || []).filter((a) => a.linked);
    if (!linked.length) return null;
    if (away) {
      const who = el("div", { class: "seg", role: "group", "aria-label": "Who gets the away reply" },
        ...[["contacts", "Only my contacts"], ["everyone", "Everyone"]].map(([value, label]) =>
          el("button", { class: `seg-btn${away.audience === value ? " on" : ""}`, "aria-pressed": String(away.audience === value),
            onclick: async () => { await call("away_audience", value); load(); } }, label)));
      return el("div", { class: "cn-card cn-away on" },
        el("div", { class: "cn-card-head" },
          el("div", { class: "cn-card-title" }, el("b", {}, `Away ${away.when}`),
            el("small", {}, `“${away.text}” · ${away.count} ${away.count === 1 ? "person" : "people"} got it${away.count ? `: ${away.answered.join(", ")}` : ""}`))),
        el("div", { class: "cn-card-foot" }, who,
          el("div", { class: "cn-actions" }, el("button", { class: "btn small primary", onclick: async () => {
            const r = await call("away_back");
            if (r && r.said) toast(r.said);
            load();
          } }, "I'm back"))));
    }
    const text = el("input", { class: "input", type: "text", placeholder: "I'm away, I'll answer later.", "aria-label": "The away reply" });
    When.helper = { on: () => App.settings.dates_with_ai !== false,
      ask: async (words, about) => { const got = await call("when_words", words, about); return (got && got.value) || ""; } };
    const until = When.field({ cls: "input", label: "Until (empty: until you're back)", placeholder: "Until you're back, or: tomorrow 9", min: When.iso(new Date()) });
    let audience = "contacts";
    const who = el("div", { class: "seg", role: "group", "aria-label": "Who gets the away reply" },
      ...[["contacts", "Only my contacts"], ["everyone", "Everyone"]].map(([value, label]) => {
        const b = el("button", { class: `seg-btn${value === audience ? " on" : ""}`, type: "button", "aria-pressed": String(value === audience) }, label);
        b.onclick = () => { audience = value; who.querySelectorAll(".seg-btn").forEach((x) => { const on = x === b; x.classList.toggle("on", on); x.setAttribute("aria-pressed", String(on)); }); };
        return b;
      }));
    const start = el("button", { class: "btn small primary", onclick: async () => {
      if (until.wrong) return until.focus();
      const result = await call("away_start", { text: text.value.trim() || text.placeholder, until: until.value.replace("T", " "), audience, apps: linked.map((a) => a.id) });
      if (!result || !result.ok) return toast((result && result.error) || "Couldn't start it.", true);
      toast(result.said);
      load();
    } }, "Start");
    return el("div", { class: "cn-card cn-away" },
      el("div", { class: "cn-card-head" }, el("div", { class: "cn-card-title" }, el("b", {}, "Away reply"),
        el("small", {}, brief("People who write to you privately get it once, never groups. || It works while Abdoh runs and the computer is awake.", "Away reply")))),
      el("div", { class: "cn-away-form" }, text, until),
      el("div", { class: "cn-card-foot" }, who, el("div", { class: "cn-actions" }, start)));
  }

  function chatAppsSection() {
    const chats = state.chats || {};
    if (!chats.apps || !chats.apps.length) return el("div", { id: "cn-chat-apps" });
    return el("div", { id: "cn-chat-apps" },
      section("Chat apps", "Nothing is sent without your say. || WhatsApp and Telegram through their own web pages, in Abdoh's browser. Talk to Abdoh to read or send.",
        el("div", { class: "cn-list" }, ...chats.apps.map(chatCard), awayCard(chats))));
  }

  /* ---------- connected ---------- */

  function toolsLine(c) {
    if (!c.tools) return c.status === "checking" ? "" : "No tools yet";
    const changes = c.changes ? ` · ${c.changes} can make changes` : "";
    return `${c.tools} tool${c.tools === 1 ? "" : "s"}${changes}`;
  }

  function permissionPicker(c) {
    const select = el("select", { class: "input cn-perm", "aria-label": `What Abdoh may do in ${c.name}` },
      ...Object.entries(state.view.permissions).map(([value, label]) =>
        el("option", { value, selected: value === c.permission }, label)));
    const help = el("small", { class: "cn-perm-help" }, PERMISSION_HELP[c.permission] || "");
    select.addEventListener("change", async () => {
      const result = await call("connector_permission", c.id, select.value);
      if (!result || !result.ok) { select.value = c.permission; toast("Couldn't change it.", true); return; }
      c.permission = select.value;
      help.textContent = PERMISSION_HELP[c.permission] || "";
      toast(`${c.name}: ${state.view.permissions[c.permission]}`);
    });
    return el("div", { class: "cn-perm-wrap" }, select, help);
  }

  function connectedCard(c) {
    const checking = c.status === "checking" || state.waiting[c.id];
    const status = el("span", { class: `cn-status ${checking ? "checking" : c.status.replace(" ", "-")}` }, el("i"),
      checking ? (c.waiting ? "Waiting for you to sign in…" : "Checking…") : c.status_text);
    const check = el("button", { class: "btn small", disabled: checking }, "Check again");
    check.onclick = async () => {
      check.disabled = true;
      check.textContent = "Checking…";
      const result = await call("connector_check", c.id);
      if (result && !result.ok) toast(result.error, true);
      else if (result) toast(`${c.name} works`);
      load();
    };
    const again = c.status === "sign in"
      ? el("button", { class: "btn small primary", onclick: () => signInAgain(c) }, c.sign_in === "token" ? "New token" : "Sign in again") : null;
    const off = toggle(c.on, async (on, input) => {
      const result = await call("connector_on", c.id, on);
      if (!result || !result.ok) input.checked = !on;
      else load();
    }, `${c.name} on or off`);
    const drop = el("button", { class: "btn small danger", onclick: async () => {
      if (!(await confirmBox(`Disconnect ${c.name}? Abdoh forgets its ${c.sign_in === "token" ? "token" : "sign-in"} and stops using it.`, "Disconnect", true))) return;
      await call("connector_disconnect", c.id);
      toast(`${c.name} disconnected`);
      load();
    } }, "Disconnect");
    const facts = [toolsLine(c), c.host, c.checked_at ? `checked ${since(c.checked_at)}` : ""].filter(Boolean).join(" · ");
    return el("div", { class: `cn-card${c.on ? "" : " off"}`, "data-id": c.id },
      el("div", { class: "cn-card-head" }, tile(c, true),
        el("div", { class: "cn-card-title" }, el("b", {}, c.name), status, el("small", {}, facts)),
        off),
      c.error && c.status === "unreachable" ? el("p", { class: "cn-error" }, c.error) : null,
      el("div", { class: "cn-card-foot" },
        el("label", { class: "cn-perm-label" }, "What Abdoh may do"), permissionPicker(c),
        el("div", { class: "cn-actions" }, again, again ? null : check, drop)));
  }

  /* ---------- adding ---------- */

  const kindOf = (c) => (state.view.catalog || []).find((k) => k.id === c.kind)
    || { id: "custom", name: c.name, sign_in: c.sign_in, color: c.color };

  function connect(kind) {
    if (kind.id === "custom") return customForm();
    if (kind.sign_in === "token") return tokenForm(kind);
    if (kind.sign_in === "app") return appForm(kind);
    return start(() => call("connector_add", kind.id, {}), kind.name);
  }

  /* A token again, or the sign-in again, at the same address. */
  function signInAgain(c) {
    if (c.sign_in === "token") return tokenForm({ ...kindOf(c), name: c.name, needs_url: false }, c.id);
    return start(() => call("connector_reconnect", c.id, {}), c.name);
  }

  /* Connecting: at once, or a sign-in in the browser to wait for (then its first check). */
  async function start(run, name) {
    const result = await run();
    if (!result) return false;
    if (!result.ok) { toast(result.error, true); return false; }
    if (!result.waiting) { toast(`${name} is connected`); load(); return true; }
    state.waiting[result.id] = { name, page: result.page };
    load();
    toast(`Sign in to ${name} in your browser`);
    poll(result.id);
    return true;
  }

  async function poll(cid) {
    const wait = state.waiting[cid];
    if (!wait) return;
    const got = await call("connector_progress", cid);
    if (!got || got.state === "none") { delete state.waiting[cid]; return load(); }
    if (got.state === "failed") {
      delete state.waiting[cid];
      toast(got.error || `The sign-in to ${wait.name} didn't work.`, true);
      return load();
    }
    if (got.state === "done" && got.status && got.status !== "checking") {
      delete state.waiting[cid];
      if (got.status === "connected") toast(`${wait.name} is connected`);
      else toast(`${wait.name} signed in, but it isn't answering yet.`, true);
      return load();
    }
    if (got.state === "done" && !wait.signed) { wait.signed = true; load(); }
    setTimeout(() => poll(cid), 1000);
  }

  function steps(kind) {
    if (!kind.steps || !kind.steps.length) return null;
    return el("ol", { class: "cn-steps" }, ...kind.steps.map((s) => el("li", {}, s)));
  }

  function tokenForm(kind, again = "") {
    const url = kind.needs_url
      ? el("input", { class: "input", type: "url", placeholder: kind.url_hint || "https://", spellcheck: "false" }) : null;
    const token = el("input", { class: "input", type: "password", autocomplete: "off", spellcheck: "false",
      placeholder: "Paste the token here", "aria-label": "Token" });
    const error = el("p", { class: "cn-form-error", hidden: true });
    const go = el("button", { class: "btn primary" }, "Connect");
    const box = openModal({
      title: `Connect ${kind.name}`,
      body: el("div", { class: "cn-form" },
        kind.about ? el("p", { class: "muted" }, kind.about) : null,
        steps(kind),
        kind.link ? el("button", { class: "btn small", onclick: () => call("open_link", kind.link) }, kind.link_text || "Open the page") : null,
        url ? el("div", { class: "field" }, el("label", {}, `${kind.name}'s address`), url) : null,
        el("div", { class: "field" }, el("label", {}, "Token"), token,
          el("small", {}, "Kept on this computer, encrypted. Abdoh never shows it again, and never asks for it out loud.")),
        error),
      actions: [el("button", { class: "btn", onclick: () => box.close() }, "Cancel"), go],
    });
    go.onclick = async () => {
      go.disabled = true;
      go.textContent = "Checking…";
      error.hidden = true;
      const fields = { token: token.value, url: url ? url.value : "" };
      const result = again ? await call("connector_reconnect", again, fields) : await call("connector_add", kind.id, fields);
      go.disabled = false;
      go.textContent = "Connect";
      if (!result) return;
      if (!result.ok) { error.textContent = result.error; error.hidden = false; return; }
      box.close();
      toast(`${kind.name} is connected`);
      load();
    };
    token.addEventListener("keydown", (e) => { if (e.key === "Enter") go.click(); });
  }

  /* A service that wants an app of the user's own (LinkedIn): its id and secret, then its
     sign-in in the browser. */
  function appForm(kind) {
    const id = el("input", { class: "input", autocomplete: "off", spellcheck: "false", "aria-label": "Client ID" });
    const secret = el("input", { class: "input", type: "password", autocomplete: "off", spellcheck: "false", "aria-label": "Client Secret" });
    const back = el("input", { class: "input", readonly: true, value: kind.copy, "aria-label": "Redirect URL" });
    back.addEventListener("focus", () => back.select());
    const copy = el("button", { class: "btn small", onclick: async () => { try { await navigator.clipboard.writeText(kind.copy); toast("Copied."); } catch (e) { back.select(); } } }, "Copy");
    const error = el("p", { class: "cn-form-error", hidden: true });
    const go = el("button", { class: "btn primary" }, "Sign in");
    const box = openModal({
      title: `Connect ${kind.name}`,
      body: el("div", { class: "cn-form" },
        el("p", { class: "muted" }, kind.about),
        steps(kind),
        el("button", { class: "btn small", onclick: () => call("open_link", kind.link) }, kind.link_text),
        el("div", { class: "field" }, el("label", {}, "Redirect URL"), back, copy),
        el("div", { class: "field" }, el("label", {}, "Client ID"), id),
        el("div", { class: "field" }, el("label", {}, "Client Secret"), secret,
          el("small", {}, "Kept on this computer, encrypted.")),
        error),
      actions: [el("button", { class: "btn", onclick: () => box.close() }, "Cancel"), go],
    });
    go.onclick = async () => {
      error.hidden = !!(id.value.trim() && secret.value.trim());
      if (!error.hidden) { error.textContent = "Paste the client ID and the client secret first."; return; }
      go.disabled = true;
      const fields = { client_id: id.value, client_secret: secret.value };
      const started = await start(() => call("connector_add", kind.id, fields), kind.name);
      go.disabled = false;
      if (started) box.close();
    };
    secret.addEventListener("keydown", (e) => { if (e.key === "Enter") go.click(); });
  }

  function customForm() {
    const name = el("input", { class: "input", placeholder: "Recipes", maxlength: 40 });
    const url = el("input", { class: "input", type: "url", placeholder: "https://example.com/mcp", spellcheck: "false" });
    const how = el("select", { class: "input" },
      el("option", { value: "none" }, "Nothing (it's open)"),
      el("option", { value: "oauth" }, "Sign in in the browser"),
      el("option", { value: "token" }, "A token"));
    const token = el("input", { class: "input", type: "password", autocomplete: "off", placeholder: "Paste the token here" });
    const tokenField = el("div", { class: "field", hidden: true }, el("label", {}, "Token"), token);
    how.addEventListener("change", () => { tokenField.hidden = how.value !== "token"; });
    const error = el("p", { class: "cn-form-error", hidden: true });
    const go = el("button", { class: "btn primary" }, "Connect");
    const box = openModal({
      title: "A custom connector",
      body: el("div", { class: "cn-form" },
        el("p", { class: "muted" }, "Any service with a remote MCP server: paste its address from the service's help pages."),
        el("div", { class: "field" }, el("label", {}, "Name"), name),
        el("div", { class: "field" }, el("label", {}, "MCP address"), url),
        el("div", { class: "field" }, el("label", {}, "How Abdoh signs in"), how), tokenField, error),
      actions: [el("button", { class: "btn", onclick: () => box.close() }, "Cancel"), go],
    });
    go.onclick = async () => {
      go.disabled = true;
      error.hidden = true;
      const fields = { name: name.value, url: url.value, sign_in: how.value, token: token.value };
      if (how.value === "oauth") {
        let failed = "";
        const ok = await start(async () => {
          const result = await call("connector_add", "custom", fields);
          if (result && !result.ok) failed = result.error;
          return result && result.ok ? result : null;
        }, fields.name);
        go.disabled = false;
        if (ok) box.close();
        else if (failed) { error.textContent = failed; error.hidden = false; }
        return;
      }
      go.textContent = "Checking…";
      const result = await call("connector_add", "custom", fields);
      go.disabled = false;
      go.textContent = "Connect";
      if (!result) return;
      if (!result.ok) { error.textContent = result.error; error.hidden = false; return; }
      box.close();
      toast(`${fields.name} is connected`);
      load();
    };
  }

  function waitingCard(cid, wait) {
    const kind = (state.view.catalog || []).find((k) => k.id === cid) || { name: wait.name, color: "#64748b" };
    return el("div", { class: "cn-card waiting" },
      el("div", { class: "cn-card-head" }, tile(kind, true),
        el("div", { class: "cn-card-title" }, el("b", {}, wait.name),
          el("span", { class: "cn-status checking" }, el("i"), wait.signed ? "Checking…" : "Waiting for you to sign in…"),
          el("small", {}, "Finish in your browser, then come back here.")),
        wait.page ? el("button", { class: "btn small", onclick: () => call("open_link", wait.page) }, "Open the sign-in again") : null,
        el("button", { class: "btn small", onclick: () => { call("connector_cancel", cid); delete state.waiting[cid]; render(); } }, "Cancel")));
  }

  function catalogTile(kind) {
    const waiting = !!state.waiting[kind.id];
    const how = { oauth: "Sign in", app: "Your own app" }[kind.sign_in] || "Token";
    return el("div", { class: `cn-add${kind.added ? " added" : ""}` },
      el("div", { class: "cn-add-head" }, tile(kind), el("b", {}, kind.name), el("span", { class: "cn-how" }, how)),
      el("p", {}, kind.about),
      kind.example ? el("p", { class: "cn-example" }, `“${kind.example}”`) : null,
      kind.added
        ? el("span", { class: "cn-added" }, el("span", { html: svg("check") }), "Connected")
        : el("button", { class: "btn small primary", disabled: waiting, onclick: () => connect(kind) }, waiting ? "Waiting…" : "Connect"));
  }

  function customTile() {
    return el("div", { class: "cn-add custom" },
      el("div", { class: "cn-add-head" }, el("span", { class: "cn-tile plus", html: svg("plus") }), el("b", {}, "Custom")),
      el("p", {}, "Any other service with an MCP server, by its address."),
      el("button", { class: "btn small", onclick: () => customForm() }, "Add"));
  }

  /* ---------- built in, and Claude's own ---------- */

  function googleRow() {
    const box = el("div", { class: "cn-builtin" }, el("p", { class: "faint" }, "Checking Google…"));
    call("google_state").then((g) => {
      if (!g) return;
      const words = g.connected ? `Connected as ${g.email}` : "Not connected";
      box.replaceChildren(
        tile({ id: "google", name: "Google", color: "#4285f4" }),
        el("div", { class: "label" }, el("b", {}, "Google: Gmail, Calendar and Contacts"),
          el("small", {}, `${words}. Built into Abdoh, with every AI.`)),
        el("button", { class: "btn small", onclick: () => showPage("settings") }, g.connected ? "Settings" : "Connect in Settings"));
    });
    return box;
  }

  function claudeAccount() {
    const body = el("div", {}, el("p", { class: "faint" }, "Checking your Claude account…"));
    const draw = async () => {
      const got = (await call("connectors")) || {};
      if (!got.available) return body.replaceChildren(el("p", { class: "faint" }, got.reason || "Not available."));
      const allowed = new Set((App.settings.claude || {}).connectors || []);
      const words = { connected: "", "sign in": "Sign in again at claude.ai.", failed: "Not working right now.",
        "not connected": "Not connected yet: turn it on at claude.ai first." };
      const rows = (got.connectors || []).map((c) => row(c.name, words[c.status] || null,
        toggle(c.on, async (on, input) => {
          const next = new Set(allowed);
          if (on) next.add(c.name); else next.delete(c.name);
          if (!(await saveSettings({ claude: { connectors: [...next] } }))) input.checked = !on;
          else allowed.clear(), next.forEach((n) => allowed.add(n));
        }, c.name)));
      const open = el("button", { class: "btn small", onclick: () => call("open_link", got.url) }, "Manage at claude.ai");
      const refresh = el("button", { class: "btn small", onclick: () => { body.replaceChildren(el("p", { class: "faint" }, "Checking…")); draw(); } }, "Refresh");
      body.replaceChildren(
        ...(rows.length ? rows : [el("p", { class: "faint" }, "None yet. Connect Gmail, Google Calendar and others at claude.ai, then press Refresh.")]),
        el("div", { class: "btn-row", style: "margin-top:10px" }, open, refresh));
    };
    draw();
    return el("div", { class: "card" }, body);
  }

  /* ---------- the page ---------- */

  function render() {
    const view = state.view;
    if (!view) return;
    const cards = Arrange.list("list.connectors", view.connected, (c) => c.id, { newLast: true }).map((c) => {
      const card = connectedCard(c);
      card.dataset.item = c.id;
      return card;
    });
    const waiting = Object.entries(state.waiting)
      .filter(([cid]) => !view.connected.some((c) => c.id === cid))
      .map(([cid, wait]) => waitingCard(cid, wait));
    const content = $("#cn-content");
    const top = content.parentElement.scrollTop;
    content.replaceChildren(
      el("div", { class: "page-head" }, el("h1", {}, "Connectors"),
        el("p", {}, brief(`Online services Abdoh can use for you. You choose what each may change. || They work with ${ai()} or any other AI: ask “what did Sara push to my repo today?” or “add milk to my shopping list”.`, "Connectors"))),
      named("chat", chatAppsSection()),
      named("connected", cards.length || waiting.length
        ? section("Connected", null, el("div", { class: "cn-list" }, ...waiting, ...cards))
        : el("div", { class: "cn-empty" }, el("span", { html: svg("plug") }),
          el("div", {}, el("b", {}, "Nothing connected yet"), el("small", {}, "Pick a service below. It takes a minute.")))),
      named("add", section("Add a connector", "Each one is made by the service itself. || It's the service's own connector (an MCP server). If you use its desktop app, this sees the same account.",
        el("div", { class: "cn-grid" }, ...view.catalog.map(catalogTile), customTile()))),
      named("builtin", section("Built in", null, el("div", { class: "card" }, googleRow()))),
      named("claude", section("From your Claude account",
        (ai() === "Claude" ? "" : `Only when Claude answers: ${ai()} can't use these. `)
          + "Claude asks before it sends, creates or changes anything. || The connectors of your claude.ai account: Claude may read them when you ask. The connectors above work with every AI.",
        claudeAccount())));
    const parts = () => $$("#cn-content > [data-part]"), many = (p) => $$(".cn-list > *, .cn-grid > *", p);
    listSearch("connectors", "Search the connectors", () => parts().flatMap((p) => (many(p).length ? many(p) : [p])),
      { groups: () => parts().filter((p) => many(p).length), place: (box) => $("#cn-content > .page-head").after(box) });
    content.parentElement.scrollTop = top;
  }

  customizable("connectors", {
    hide: true, draw: render,
    parts: () => PARTS.filter(([name]) => name !== "chat" || ((state.chats || {}).apps || []).length).map(([name, label]) => ({ name, label })),
    // one that waits for you, or doesn't work, is never hidden
    must: () => (Object.keys(state.waiting).length || ((state.view || {}).connected || []).some((c) => c.on && !["connected", "checking"].includes(c.status)) ? ["connected"] : []),
    lists: () => [{ place: "list.connectors", newLast: true,
      items: ((state.view || {}).connected || []).map((c) => ({ name: c.id, label: c.name })) }],
  });

  registerPage("connectors", {
    show: load,
    event(kind, value) {
      if ((kind === "connectors" || kind === "chat_apps" || kind === "away") && active()) load();
      if (kind === "connector_form") this.open(value);  // Abdoh was asked to connect one
    },
    settingsChanged() { if (active()) render(); },
    async open(id) {  // from Abdoh ("connect GitHub"): its form
      showPage("connectors");
      if (!state.view) await load();
      if (id === "custom") return customForm();
      const kind = (state.view.catalog || []).find((k) => k.id === id);
      if (kind && !kind.added) connect(kind);
    },
  });
})();
