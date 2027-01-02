/* More of Codoh's tools, in the menu under Tools (workbench.js): one task for several models or
   projects at once, your own agents, secrets, computers over SSH and the phone page's public
   address. And the chat's goal, above the message box. */
"use strict";

(() => {
  const W = window.CodohWorkbench;
  const { btn, foot, field, line, note, badge, once, project, fail, here, ico } = W.kit;
  const ui = () => window.Codoh;
  const area = (rows, placeholder, label = null) => el("textarea", { class: "cx-input-line cx-wb-area", rows: String(rows), placeholder, "aria-label": label });
  const bin = (label, run) => el("button", { class: "cx-icon-btn", type: "button", title: label, "aria-label": label, onclick: run }, ico("trash"));
  const logo = (who) => { const key = window.Logos.of(who); return el("span", { class: `cx-chat-logo logo-${key}${window.Logos.mono(key) ? " mono" : ""}`, "aria-hidden": "true", html: window.Logos.svg(key) }); };
  const bad = (text) => el("p", { class: "cx-wb-bad" }, text);

  /* ---------- one task, several chats ---------- */

  const STATES = { making: ["Making its copy", ""], working: ["Working", "info"], asks: ["Asks you", "warn"], done: ["Done", "good"], failed: ["Didn't work", "bad"], stopped: ["Stopped", ""], gone: ["Deleted", ""] };

  async function together(first = null) {
    const list = el("div", { class: "cx-wb-stack" });
    let open = true, timer = 0;
    const dialog = openModal({ title: first ? first.title : "Running side by side", wide: true, body: el("div", { class: "cx-wb-stack" }, first ? first.node(load) : null, list), onClose: () => { open = false; clearTimeout(timer); } });
    const row = (group, r) => el("div", { class: "cx-wb-item" }, r.by ? logo(r.by) : null,
      el("div", { class: "cx-wb-main" }, el("div", { class: "cx-wb-badges" }, el("b", {}, r.label), badge(...(STATES[r.state] || [r.state, ""])), group.taken === r.chat ? badge("Taken", "good") : null,
        r.files ? el("span", { class: "muted" }, `${r.files} ${r.files === 1 ? "file" : "files"} `, el("span", { class: "cx-wb-add" }, `+${r.added}`), " ", el("span", { class: "cx-wb-bad" }, `−${r.removed}`)) : null),
        r.doing ? el("small", { class: "muted cx-wb-cut" }, r.doing) : null),
      r.state === "gone" ? null : btn("Open", () => { dialog.close(); ui().open(r.chat); }),
      group.kind === "race" && !group.taken && r.copy && ["done", "stopped", "failed"].includes(r.state) ? btn("Take this one", (e) => once(e, () => take(group, r)), "primary", "Its changes go into your project") : null);
    const take = async (group, r) => {
      const others = group.chats.filter((c) => c.chat !== r.chat && c.copy).map((c) => c.label);
      if (!await confirmBox(`Bring what ${r.label} did into your project?${others.length ? ` The copies of ${others.join(" and ")} are thrown away then; their chats go to the archive.` : ""}`, "Take it")) return;
      const res = await call("together_take", group.id, r.chat);
      if (!res || !res.ok) { fail(res, "Couldn't bring it in."); return; }
      toast(res.left && res.left.length ? `It's in your project. ${res.left.join(" and ")} couldn't be tidied away: look in their chats.` : "It's in your project.");
      draw(res.groups);
    };
    const draw = (groups) => {
      const held = document.activeElement && list.contains(document.activeElement);
      const text = JSON.stringify(groups);
      if (held || text === draw.was) return;
      draw.was = text;
      list.replaceChildren(...groups.map((g) => el("div", { class: "cx-wb-card" },
        el("div", { class: "cx-wb-row" }, el("b", { class: "cx-wb-cut", title: g.prompt }, g.prompt.split("\n")[0]), el("span", { class: "spacer" }), el("small", { class: "muted" }, g.kind === "race" ? g.where.split(/[\\/]/).pop() : g.where),
          bin("Take it off this list (the chats stay)", async () => { const res = await call("together_forget", g.id); if (res && res.ok) { draw.was = ""; if (document.activeElement) document.activeElement.blur(); draw(res.groups); } })),
        el("div", { class: "cx-wb-list" }, g.chats.map((r) => row(g, r))))));
      if (!groups.length && !first) list.replaceChildren(note("Nothing yet."));
    };
    async function load() {
      clearTimeout(timer);
      const res = await call("together_list");
      if (!open) return;
      if (res && res.ok) draw(res.groups);
      timer = setTimeout(load, 2000);
    }
    load();
  }

  async function race() {
    const folder = project();
    if (!folder) return;
    const all = await call("codoh_models", false, "");
    const models = ((all || {}).accounts || []).filter((g) => g.ready).flatMap((g) => (g.models || []).slice(0, g.account === "openrouter" ? 30 : 12).map((m) => ({ account: g.account, agent: m.agent || g.agent, plan: g.name, model: m.id === "default" && g.account === "claude" ? "" : m.id, name: m.name })));
    together({ title: "Race models", node: (again) => {
      const task = area(4, "What should they all do?", "The task"), picked = new Set();
      const go = foot("Start", (e) => once(e, async () => {
        const res = await call("race_start", folder, task.value, [...picked].map(({ account, model, name }) => ({ account, model, name })));
        if (!res || !res.ok) { fail(res, "Couldn't start it."); return; }
        task.value = "";
        again();
      }), "primary");
      const boxes = models.map((m) => { const box = el("input", { type: "checkbox", onchange: () => { if (box.checked && picked.size >= 4) { box.checked = false; toast("Four at most."); return; } if (box.checked) picked.add(m); else picked.delete(m); } });
        return el("label", { class: "cx-wb-check" }, box, logo(m), el("span", { class: "cx-wb-cut" }, m.name), el("small", { class: "muted" }, m.plan)); });
      return el("div", { class: "cx-wb-stack" }, el("p", { class: "cx-use-note" }, "The same task for 2 to 4 models, each in its own copy of the project. Compare what they did, then take one. It uses each one's plan."),
        task, models.length ? el("div", { class: "cx-wb-pick" }, boxes) : note("No models are ready yet."), el("div", { class: "cx-wb-row" }, el("span", { class: "spacer" }), go));
    } });
  }

  /* ---------- workspaces ---------- */

  async function workspaces() {
    const body = el("div", { class: "cx-wb-stack" }, note("Looking…"));
    const dialog = openModal({ title: "Workspaces", wide: true, body });
    const folders = ((ui().known().state || {}).folders || []).filter((f) => !f.general).map((f) => f.path).filter(here);
    const draw = (all) => {
      const name = line({ placeholder: "Shop" }), picked = new Set(), at = ui().folder();
      const boxes = folders.map((path) => { const box = el("input", { type: "checkbox", checked: path === at, onchange: () => (box.checked ? picked.add(path) : picked.delete(path)) }); if (path === at) picked.add(path);
        return el("label", { class: "cx-wb-check", title: path }, box, el("span", { class: "cx-wb-cut" }, path.split(/[\\/]/).pop())); });
      const save = (e) => once(e, async () => { const res = await call("workspace_save", name.value, [...picked]); if (!res || !res.ok) fail(res, "Couldn't keep it."); else draw(res.workspaces); });
      body.replaceChildren(el("p", { class: "cx-use-note" }, "Projects that belong together, like a frontend and its backend. Give them one task: each gets a chat in its own copy, told about the others."),
        ...all.map(card), el("details", { class: "cx-wb-card", open: !all.length }, el("summary", {}, "New workspace"), field("Name", name), folders.length > 1 ? el("div", { class: "cx-wb-pick" }, boxes) : note("Open your projects in Codoh first."), el("p"), btn("Make it", save, "primary")));
    };
    const card = (ws) => {
      const rows = el("div", { class: "cx-wb-list" }, ws.repos.map((r) => el("div", { class: "cx-wb-item" }, el("b", {}, r.name))));
      const task = area(3, "One task for all of them", "The task");
      call("workspace_status", ws.id).then((res) => { if (res && res.ok) rows.replaceChildren(...res.repos.map((r) => el("div", { class: "cx-wb-item" }, el("b", { title: r.path }, r.name),
        el("span", { class: "spacer" }), r.exists ? null : badge("Its folder is gone", "bad"), r.branch ? badge(r.branch) : r.exists ? badge("Not in git", "warn") : null, r.changed ? badge(`${r.changed} changed`, "warn") : null))); });
      return el("div", { class: "cx-wb-card" }, el("div", { class: "cx-wb-row" }, el("b", {}, ws.name), el("span", { class: "spacer" }),
        bin(`Delete ${ws.name}`, async () => { if (!await confirmBox(`Delete the workspace ${ws.name}? Its projects stay as they are.`, "Delete", true)) return; const res = await call("workspace_delete", ws.id); if (res && res.ok) draw(res.workspaces); })),
        rows, task, el("div", { class: "cx-wb-row" }, el("span", { class: "spacer" }), btn("Start in all of them", (e) => once(e, async () => {
          const res = await call("workspace_task", ws.id, task.value);
          if (!res || !res.ok) { fail(res, "Couldn't start it."); return; }
          dialog.close();
          together();
        }), "primary")));
    };
    const res = await call("workspaces_list");
    draw((res && res.workspaces) || []);
  }

  /* ---------- your own agents ---------- */

  async function agents() {
    const body = el("div", { class: "cx-wb-stack" }, note("Looking…"));
    openModal({ title: "Your own agents", wide: true, body });
    const change = (e, name, ...args) => once(e, async () => { const res = await call(name, ...args); if (!res || !res.ok) { fail(res, "Couldn't change it."); return; } draw(res); ui().refreshModels(); });
    const command = (a) => el("code", { class: "cx-wb-code" }, [a.command, ...a.args].join(" "));
    const draw = (data) => {
      const name = line({ placeholder: "My agent" }), start = line({ class: "cx-input-line mono", placeholder: "my-agent" }), args = line({ class: "cx-input-line mono", placeholder: "--acp" });
      body.replaceChildren(el("p", { class: "cx-use-note" }, "Any coding agent that speaks the Agent Client Protocol (ACP). It uses its own sign-in and model; you pick it where you pick a model."),
        data.agents.length ? el("div", { class: "cx-wb-list" }, data.agents.map((a) => el("div", { class: "cx-wb-item" }, logo({ agent: "custom", model: a.logo, name: a.name }),
          el("div", { class: "cx-wb-main" }, el("div", { class: "cx-wb-badges" }, el("b", {}, a.name), a.installed ? badge("Ready to use", "good") : badge("Not found", "bad")), command(a)), bin(`Take ${a.name} out`, (e) => change(e, "own_agent_delete", a.id))))) : null,
        data.presets.length ? el("div", { class: "cx-wb-card" }, el("b", {}, "Codoh knows these"), el("div", { class: "cx-wb-list" }, data.presets.map((p) => el("div", { class: "cx-wb-item" }, logo({ agent: "custom", model: p.logo, name: p.name }),
          el("div", { class: "cx-wb-main" }, el("b", {}, p.name), command(p)), p.installed ? btn("Add", (e) => change(e, "own_agent_add", p.id), "primary") : btn("How to get it", () => call("open_link", p.page), "", "Opens its page in your browser"))))) : null,
        el("details", { class: "cx-wb-card" }, el("summary", {}, "Add another"), field("Name", name), el("div", { class: "cx-wb-two-up" }, field("Command", start), field("Its arguments", args, "What makes it speak ACP; its docs say.")),
          btn("Add", (e) => change(e, "own_agent_save", { name: name.value, command: start.value, args: args.value }), "primary")));
    };
    const res = await call("own_agents");
    if (res && res.ok) draw(res); else body.replaceChildren(note("Couldn't read them."));
  }

  /* ---------- secrets ---------- */

  async function secrets() {
    const body = el("div", { class: "cx-wb-stack" }, note("Looking…"));
    const dialog = openModal({ title: "Secrets", wide: true, body });
    const draw = (all) => {
      const name = line({ class: "cx-input-line mono", placeholder: "STRIPE_KEY" }), value = line({ type: "password", autocomplete: "new-password" });
      const save = (e) => once(e, async () => { const res = await call("secret_save", name.value, value.value, ""); if (!res || !res.ok) fail(res, "Couldn't keep it."); else draw(res.secrets); });
      const use = (s) => { const typed = ui().typed() || ""; dialog.close(); ui().draft(`${typed}${typed && !/\s$/.test(typed) ? " " : ""}{{secret:${s.name}}} `); };
      body.replaceChildren(el("p", { class: "cx-use-note" }, "Keys and passwords your agents may use without them standing in a chat. The agent finds it in an environment variable of that name. What it prints of it is hidden in the chat, but the agent itself can read it, so only give it ones it needs."),
        all.length ? el("div", { class: "cx-wb-list" }, all.map((s) => el("div", { class: "cx-wb-item" }, el("div", { class: "cx-wb-main" }, el("b", { class: "mono" }, s.name), s.env_var !== s.name ? el("small", { class: "muted" }, `as ${s.env_var}`) : null),
          ui().chatId() ? btn("Put in the message", () => use(s)) : null,
          bin(`Delete ${s.name}`, async () => { if (!await confirmBox(`Delete ${s.name}?`, "Delete", true)) return; const res = await call("secret_delete", s.name); if (!res || !res.ok) fail(res, "Couldn't delete it."); else draw(res.secrets); })))) : null,
        el("div", { class: "cx-wb-card" }, el("div", { class: "cx-wb-two-up" }, field("Name", name), field("The secret", value)), btn("Keep it", save, "primary")));
    };
    const res = await call("secrets_list");
    if (res && res.ok) draw(res.secrets); else body.replaceChildren(bad((res && res.error) || "Couldn't read them."));
  }

  /* ---------- computers over SSH ---------- */

  async function ssh() {
    const body = el("div", { class: "cx-wb-stack" }, note("Looking…"));
    openModal({ title: "Computers over SSH", wide: true, body });
    const open = (h, folder = "") => W.terminal("", false, { title: h.name, start: (cols, rows) => call("ssh_terminal", h.id, folder, cols, rows) });
    const card = (h) => {
      const said = el("div", {}), repo = line({ class: "cx-input-line mono", placeholder: "~/app" }), branch = line({ class: "cx-input-line mono", placeholder: "feature/login" });
      const look = (e) => once(e, async () => { said.replaceChildren(note("Trying…")); const res = await call("ssh_test", h.id); said.replaceChildren(res && res.ok ? el("p", { class: "cx-wb-good" }, `It answers: ${res.hostname} (${res.os}).`) : bad((res && res.error) || "It doesn't answer.")); });
      const make = (e) => once(e, async () => { const res = await call("ssh_worktree", h.id, repo.value, branch.value); if (!res || !res.ok) { fail(res, "Couldn't make it."); return; } said.replaceChildren(el("div", { class: "cx-wb-row" }, el("span", { class: "cx-wb-cut" }, `Made ${res.path}`), el("span", { class: "spacer" }), btn("Open a terminal in it", () => open(h, res.path), "primary"))); });
      return el("div", { class: "cx-wb-card" }, el("div", { class: "cx-wb-row" }, el("div", { class: "cx-wb-main" }, el("b", {}, h.name), el("code", { class: "cx-wb-code" }, h.port !== 22 ? `${h.target}:${h.port}` : h.target)),
        btn("Try it", look), btn("Terminal", () => open(h), "primary"), bin(`Take ${h.name} out`, async () => { if (!await confirmBox(`Take ${h.name} off the list?`, "Take it off", true)) return; const res = await call("ssh_delete", h.id); if (res && res.ok) draw(res.hosts); })),
        said, el("details", {}, el("summary", {}, "New branch in its own folder there"), el("div", { class: "cx-wb-two-up" }, field("Repository", repo), field("New branch", branch)), btn("Make it", make)));
    };
    const draw = (hosts) => {
      const name = line({ placeholder: "Build server" }), target = line({ class: "cx-input-line mono", placeholder: "you@host" }), port = line({ value: "22", inputmode: "numeric" }), key = line({ class: "cx-input-line mono", placeholder: "~/.ssh/id_ed25519" }), root = line({ class: "cx-input-line mono", placeholder: "~" });
      const save = (e) => once(e, async () => { const res = await call("ssh_save", { name: name.value, target: target.value, port: port.value, identity_file: key.value, root_dir: root.value }); if (!res || !res.ok) fail(res, "Couldn't keep it."); else draw(res.hosts); });
      body.replaceChildren(el("p", { class: "cx-use-note" }, "A terminal on a server or another computer, with Windows' own ssh and your keys. Agents run in it where they're installed there."), ...hosts.map(card),
        el("details", { class: "cx-wb-card", open: !hosts.length }, el("summary", {}, "Add a computer"), el("div", { class: "cx-wb-two-up" }, field("Address", target, "Or its name in your ssh config."), field("Name", name), field("Port", port), field("Key file", key, "Empty: the one ssh uses anyway."), field("Start in", root)), btn("Add", save, "primary")));
    };
    const res = await call("ssh_list");
    draw((res && res.hosts) || []);
  }

  /* ---------- the phone page's public address ---------- */

  async function tunnel() {
    const body = el("div", { class: "cx-wb-stack" }, note("Looking…"));
    openModal({ title: "Phone without Tailscale", body });
    const draw = (now) => {
      if (!now || !now.ok) { body.replaceChildren(note("Couldn't look.")); return; }
      const pair = now.pair;
      body.replaceChildren(...[
        el("p", {}, "Gives Codoh's phone page a public address through Cloudflare, for a phone that can't use Tailscale."),
        now.running ? el("div", { class: "cx-wb-card" }, el("div", { class: "cx-wb-row" }, badge("On", "good"), el("code", { class: "cx-wb-code" }, now.url), el("span", { class: "spacer" }), btn("Turn off", (e) => once(e, async () => draw(await call("tunnel_stop"))))),
          pair ? el("div", {}, el("p", {}, "Scan this with your phone:"), pair.qr_svg ? el("div", { class: "st-qr", html: pair.qr_svg }) : null) : el("div", { class: "cx-wb-row" }, btn("Pair a phone", (e) => once(e, start), "primary"))) : null,
        el("p", { class: "cx-use-note" }, "Anyone who has the address sees the sign-in page; only a paired phone gets further. The address is new each time, so you pair the phone again then. It ends when Codoh closes."),
        now.running ? null : now.installed ? el("div", {}, btn("Turn on", async (e) => { const button = e.currentTarget; if (await confirmBox("Put Codoh's phone page on the internet? Only phones you pair can use it.", "Turn on")) once({ currentTarget: button }, start); }, "primary"))
          : el("div", { class: "cx-wb-row" }, el("span", {}, "It needs Cloudflare's cloudflared."), btn("Get it", () => call("open_link", now.page), "primary"), btn("I have it now", (e) => once(e, async () => draw(await call("tunnel_state"))))),
      ].filter(Boolean));
    };
    const start = async () => { const res = await call("tunnel_start"); if (!res || !res.ok) { fail(res, "It didn't start."); return; } draw(res); };
    draw(await call("tunnel_state"));
  }

  /* ---------- the chat's goal ---------- */

  const GOALS = { active: "Working on the goal", checking: "Checking the goal", done: "Goal reached", stopped: "Goal stopped", failed: "Goal stopped by an error", used_up: "Goal not reached yet" };

  /* Above the message box. A reached one goes with the next chat you open, or its ×. */
  function goal(slot, chat) {
    const now = chat && chat.goal, key = now ? JSON.stringify([chat.id, now, Boolean(chat.goalHidden)]) : "";
    if (!slot || (slot.dataset.now || "") === key) return;
    slot.dataset.now = key;
    slot.hidden = !now || seen.has(`${chat.id}\n${now.objective}\n${now.state}`);
    if (slot.hidden) return;
    const on = ["active", "checking"].includes(now.state), act = (name, usual) => (e) => once(e, async () => { const res = await call(name, chat.id); if (!res || !res.ok) fail(res, usual); });
    const check = { passed: "its check works", failed: "its check fails" }[now.check];
    slot.replaceChildren(ico("todo"), el("span", { title: now.verify ? `${now.objective}\nCheck: ${now.verify}` : now.objective }, el("b", {}, GOALS[now.state] || "Goal"), ` · reply ${now.turn} of ${now.max_turns}${check ? ` · ${check}` : ""}`, el("small", { class: "cx-goal-what" }, now.objective)),
      on ? btn("Stop", act("goal_stop", "Couldn't stop it.")) : now.state === "done" ? null : btn("Go on", act("goal_go_on", "Couldn't go on.")),
      on ? null : el("button", { class: "cx-icon-btn", type: "button", title: "Hide this", "aria-label": "Hide this", onclick: () => { seen.add(`${chat.id}\n${now.objective}\n${now.state}`); slot.hidden = true; } }, ico("x")));
  }
  const seen = new Set();

  W.tools.push(
    { label: "Race models", line: "One task for several models; you take the best", icon: "swap", run: race },
    { label: "Workspaces", line: "One task for projects that belong together", icon: "folder", run: workspaces },
    { label: "Your own agents", line: "Copilot, Cursor, Gemini CLI and others", icon: "agents", run: agents },
    { label: "Secrets", line: "Keys your agents may use, kept out of chats", icon: "shield", run: secrets },
    { label: "Computers over SSH", line: "A terminal on your server", icon: "command", run: ssh },
    { label: "Phone without Tailscale", line: "A public address for the phone page", icon: "phone", run: tunnel },
  );
  Object.assign(W, { race, workspaces, agents, secrets, ssh, tunnel, goal, together });

  const asked = new URLSearchParams(location.search).get("wb");  // the demo's pages
  const shown = { race, workspaces, agents, secrets, ssh, tunnel };
  if (asked && shown[asked] && window.parent === window) setTimeout(() => shown[asked](), 900);
})();
