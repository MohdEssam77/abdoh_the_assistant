/* Your other computers in Codoh's window: whose chat it is, the question before a move and how far
   it is, and Settings → Computers. What it does is in Python (codoh/machines.py); a chat or folder
   of another computer has that computer's mark in front of its id or path: "~3f9a01bc~". */
"use strict";

(() => {
  const MARK = /^~([0-9a-f]{8})~/;
  const LIVE = ["waiting", "packing", "sending", "unpacking"];
  const M = { machines: [], me: "This computer", jobs: [], timer: 0, moved: null, changed: null, code: null, found: null };

  const idOf = (value) => (MARK.exec(String(value || "")) || ["", ""])[1];
  const plain = (value) => String(value || "").replace(MARK, "");
  /* The project a chat belongs to; its `folder` is where it works: the same, or its own copy. */
  const projectOf = (chat) => (chat && (chat.project || chat.folder)) || "";
  const one = (id) => M.machines.find((m) => m.id === id);
  const nameOf = (id) => (id ? (one(id) || {}).name || "Your other computer" : "this computer");

  /* Whether the Codoh there knows something newer (an older one doesn't); here it always does. */
  const can = (id, what) => !id || Boolean(((one(id) || {}).can || []).includes(what));

  /* The state's computers, each time the page got a new one. */
  function known(state) {
    const now = (state && state.machines) || [];
    const other = JSON.stringify(now) !== JSON.stringify(M.machines);
    M.machines = now;
    if (state && state.machine_name) M.me = state.machine_name;
    if (other) for (const card of document.querySelectorAll(".st-machines")) card.dispatchEvent(new Event("machines"));
  }

  const megabytes = (bytes) => (bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : bytes >= 1e6 ? `${Math.round(bytes / 1e6)} MB` : `${Math.max(1, Math.round(bytes / 1e3))} KB`);

  /* How far a move is, in words. */
  function words(job) {
    const to = job.to ? job.to_name : "this computer";
    if (job.state === "waiting") return `Moves to ${to} when this reply is done`;
    if (job.state === "packing") return `Moving to ${to}: packing the code and the chat…`;
    if (job.state === "sending") return job.size ? `Moving to ${to}: ${megabytes(job.sent)} of ${megabytes(job.size)}` : `Moving to ${to}: sending…`;
    if (job.state === "unpacking") return `Moving to ${to}: almost there…`;
    return "";
  }

  const jobOf = (chatId) => M.jobs.find((j) => j.chat === chatId && LIVE.includes(j.state));

  /* The moves under way, looked at while there are any. `M.changed()` draws them, `M.moved(job)`
     hears of the end of each. */
  async function follow() {
    clearTimeout(M.timer);
    const before = new Map(M.jobs.map((j) => [j.id, j.state]));
    const jobs = await call("codoh_moving");
    if (jobs) {
      M.jobs = jobs;
      for (const job of jobs) if (LIVE.includes(before.get(job.id)) && !LIVE.includes(job.state) && M.moved) M.moved(job);
      if (M.changed) M.changed();
    }
    if (!jobs || jobs.some((j) => LIVE.includes(j.state))) M.timer = setTimeout(follow, 400);
  }

  async function move(chatId, to, how, files) {
    const done = await call("codoh_move", chatId, to, how, files);
    if (!done) return;
    if (!done.ok) { toast(done.error, true); return; }
    begun(done.move, chatId, nameOf(to), to);
  }

  /* A move that has begun is watched until it's done. */
  function begun(id, chat, name, to = "?") {
    M.jobs.push({ id, chat, to, to_name: name, state: "waiting", sent: 0, size: 0 });
    follow();
  }

  const choice = (kind, name, text, line, checked = false) => {
    const input = el("input", { type: kind, name, checked });
    return { input, node: el("label", { class: "cx-move-choice" }, input, el("span", {}, el("b", {}, text), line ? el("small", {}, line) : null)) };
  };

  /* The question before a move: what goes along, and which private files. */
  async function ask(chat, to) {
    const from = idOf(chat.id), there = nameOf(to);
    const body = el("div", { class: "cx-move" }, el("p", { class: "muted" }, "Looking at the project…"));
    const go = el("button", { class: "btn primary", type: "button", disabled: true }, to ? "Move it" : "Bring it here");
    const dialog = openModal({
      title: to ? `Move to ${there}` : "Bring to this computer", body,
      actions: [el("div", { class: "spacer" }), el("button", { class: "btn", type: "button", onclick: () => dialog.close() }, "Cancel"), go],
    });
    const found = await call("codoh_move_look", chat.id, to);
    if (!body.isConnected) return;
    if (!found || !found.ok || found.why_not) {
      body.replaceChildren(el("p", {}, (found && (found.why_not || found.error)) || "That didn't work. Try again."));
      return;
    }
    const wait = choice("radio", "cx-move-when", "When this reply is done", "It finishes here first", true);
    const stop = choice("radio", "cx-move-when", "Stop it and move now", "It goes on there with your next message");
    const files = (found.private || []).map((path) => ({ path, ...choice("checkbox", "cx-move-file", path) }));
    body.replaceChildren(...[
      el("p", {}, found.git
        ? "The chat goes along with the project: its commits, your unsaved changes and new files."
        : "The chat goes along with the project's files."),
      el("p", { class: "muted" }, `On ${to ? there : "this computer"} it gets a folder of its own, so nothing there is overwritten. Your files on ${nameOf(from)} stay as they are.`),
      found.running ? el("fieldset", { class: "cx-move-group" }, el("legend", {}, "It's still working"), wait.node, stop.node) : null,
      files.length ? el("fieldset", { class: "cx-move-group" }, el("legend", {}, "Private files"),
        el("p", { class: "muted" }, "Git leaves these out, often because they hold passwords or keys. They only go along if you tick them."),
        files.map((f) => f.node)) : null,
    ].filter(Boolean));
    go.disabled = false;
    go.onclick = () => {
      dialog.close();
      move(chat.id, to, found.running && stop.input.checked ? "stop" : "wait", files.filter((f) => f.input.checked).map((f) => f.path));
    };
    go.focus();
  }

  /* "Where it runs" also has your other computers. `fresh`: nothing was said in this chat yet, so it
     can start in a project that's there already (`start(folder)`). */
  function places(chat, folders, fresh, start) {
    const here = idOf(chat.id);
    const name = plain(chat.folder).split(/[\\/]/).pop().toLowerCase();
    const options = [];
    for (const to of [...(here ? [""] : []), ...M.machines.map((m) => m.id).filter((id) => id !== here)]) {
      const off = to && !(one(to) || {}).online;
      const label = to ? nameOf(to) : "This computer";
      const same = fresh && !off ? folders.filter((f) => idOf(f.path) === to && f.exists !== false && f.name.toLowerCase() === name) : [];
      for (const f of same) options.push({ label, icon: "monitor", line: `Start in ${plain(f.path)}`, run: () => start(f.path) });
      if (!same.length) options.push({ label, icon: "monitor", disabled: Boolean(off || jobOf(chat.id)),
        line: off ? "Can't be reached now" : `Move this chat ${to ? "there" : "here"}, with its code and unsaved changes`, run: () => ask(chat, to) });
    }
    if (!options.length) options.push({ label: "Another computer…", icon: "monitor", line: "Link your laptop or PC, and go on there", run: () => window.openCodohSettings("computers") });
    return { title: "Your computers", options };
  }

  /* ---------- Settings → Computers ---------- */

  const NEEDS = {
    install: ["Tailscale isn't on this computer", "It's the private network your phone uses too. Install it, and sign in with the same account on both.", "Get Tailscale", () => call("open_link", "https://tailscale.com/download")],
    sign_in: ["Tailscale isn't signed in", "Open Tailscale from the taskbar and sign in, with the same account on both computers."],
    share: ["This computer isn't open to your others", "Only computers and phones in your own Tailscale network that you linked can use it.", "Turn on", () => call("machines_on")],
  };

  function settings() {
    const wrap = el("div", { class: "st-machines" }, el("p", { class: "muted" }, "Looking…"));
    let state = null;
    M.code = M.found = null;

    const load = async () => {
      state = (await call("machines_state")) || { ok: false, error: "That didn't work." };
      if (state.ok) { M.machines = state.machines; M.me = state.name; }
      draw();
      if (state.ok && !state.needs && !M.found) find();
    };
    const find = async () => {
      M.found = "looking";
      draw();
      const got = await call("machines_find");
      M.found = (got && got.found) || [];
      draw();
    };

    const linked = () => M.machines.map((m) => el("div", { class: "row" },
      el("div", { class: "label" }, el("b", {}, m.name),
        el("small", {}, m.online ? "Its chats are in your list" : m.why || "Can't be reached now. Its chats come back when it's on, with Codoh open.")),
      el("span", { class: `tag ${m.online ? "good" : ""}` }, m.online ? "Connected" : "Off"),
      el("button", { class: "btn small danger", type: "button", onclick: async () => {
        if (!(await confirmBox(`Unlink ${m.name}? Neither computer can use the other's chats any more. The chats stay where they are.`, "Unlink", true))) return;
        const r = await call("machines_forget", m.id);
        if (r && !r.ok) toast(r.error, true);
        load();
      } }, "Unlink")));

    const needs = () => {
      const [title, line, label, run] = NEEDS[state.needs];
      const button = label ? el("button", { class: "btn small primary", type: "button", onclick: async () => {
        button.disabled = true;
        const r = await run();
        if (r && r.ok === false) {
          if (r.link) { call("open_link", r.link); toast("Allow HTTPS on the page that opens, then press Turn on again."); }
          else toast(r.error || "That didn't work.", true);
        }
        load();
      } }, label) : null;
      return el("div", { class: "card" }, el("h3", {}, "First"),
        el("div", { class: "row" }, el("div", { class: "label" }, el("b", {}, title), el("small", {}, line)), button,
          label && state.needs === "share" ? null : el("button", { class: "btn small", type: "button", onclick: load }, "Check again")));
    };

    const link = () => {
      const code = M.code
        ? el("div", { class: "st-code" }, M.code)
        : el("button", { class: "btn small", type: "button", onclick: async () => {
          const r = await call("machines_code");
          if (!r || !r.ok) { toast((r && r.error) || "That didn't work.", true); return; }
          M.code = r.code;
          draw();
        } }, "Show a code");
      const others = Array.isArray(M.found) ? M.found.filter((f) => !f.linked) : [];
      const ready = others.filter((f) => f.codoh);
      const why = (f) => (!f.online ? "Off, or not in Tailscale now" : f.old ? "Update Codoh there" : "Open Codoh there, then Settings → Computers");
      const row = (f) => {
        const input = el("input", { class: "input st-code-in", placeholder: "K7MX-2Q9P", maxlength: 12, "aria-label": `The code ${f.name} shows`, spellcheck: "false", autocomplete: "off" });
        const go = el("button", { class: "btn small primary", type: "button", onclick: async () => {
          go.disabled = true;
          const r = await call("machines_connect", f.address, input.value);
          go.disabled = false;
          if (!r || !r.ok) { toast((r && r.error) || "That didn't work.", true); input.focus(); return; }
          toast(`${r.name} is linked. Its chats are in your list.`);
          M.found = null;
          load();
        } }, "Link");
        input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); go.click(); } });
        return el("div", { class: "row" }, el("div", { class: "label" }, el("b", {}, f.name), el("small", {}, "Type the code it shows")), input, go);
      };
      return el("div", { class: "card" },
        el("h3", {}, "Link a computer"),
        el("p", { class: "lead" }, "Open this page on both. Show a code on one, and type it on the other."),
        el("div", { class: "row" }, el("div", { class: "label" }, el("b", {}, "Show a code here"),
          el("small", {}, M.code ? "Type it on the other computer. It works once, for half an hour." : `The other computer then asks for it, next to “${state.name}”`)), code),
        ready.map(row),
        others.filter((f) => !f.codoh).map((f) => el("div", { class: "row" },
          el("div", { class: "label" }, el("b", {}, f.name), el("small", {}, why(f))))),
        el("div", { class: "row" }, el("div", { class: "label" }, el("small", {}, M.found === "looking" || !M.found ? "Looking for your computers…"
          : others.length ? "Computers in your Tailscale network" : "No other computer in your Tailscale network yet. Sign in to Tailscale there with the same account.")),
        el("button", { class: "btn small", type: "button", disabled: M.found === "looking" || !M.found, onclick: find }, "Look again")));
    };

    function draw() {
      if (!state) return;
      const typing = wrap.contains(document.activeElement) && document.activeElement.matches("input") && document.activeElement;
      if (typing && typing.value && wrap.isConnected) return;  // never while they type
      if (!state.ok) { wrap.replaceChildren(el("p", { class: "muted" }, state.error)); return; }
      wrap.replaceChildren(...[
        el("div", { class: "card" },
          el("h3", {}, "Your computers"),
          el("p", { class: "lead" }, brief("See and use the chats of your other computers here, and move a chat to another one. || A chat moves with its code and unsaved changes. The computers talk to each other directly, over your private Tailscale network.")),
          el("div", { class: "row" }, el("div", { class: "label" }, el("b", {}, state.name), el("small", {}, "This computer")), el("span", { class: "tag good" }, "Here")),
          linked(),
          M.machines.length ? el("div", { class: "row" },
            el("div", { class: "label" }, el("b", {}, "Let Codoh choose the computer too"),
              el("small", {}, "For a new chat with “Let Codoh choose” as the place it runs. It begins on another computer when this one is busy or on battery, or when your message names one, like “on Studio PC”. The project goes along.")),
            window.CodohSettings.switchControl(state.auto, (on) => { state.auto = on; return call("save_settings", { auto_computers: Boolean(on) }); })) : null),
        state.needs ? needs() : link(),
      ]);
    }
    wrap.addEventListener("machines", draw);
    load();
    return wrap;
  }

  window.CodohMachines = {
    known, idOf, plain, projectOf, nameOf, can, words, jobOf, ask, places, settings, follow, begun,
    name: () => M.me,
    any: () => M.machines.length > 0,
    offline: (id) => Boolean(id) && !(one(id) || {}).online,
    /* What to do when a move ends, and when the moves look different (codoh.js). */
    on: (moved, changed) => { M.moved = moved; M.changed = changed; },
  };
})();
