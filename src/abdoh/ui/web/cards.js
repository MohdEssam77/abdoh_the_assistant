/* Cards on Home: what you use every day, one tap away beside the conversation. None is there until
   you add one (Customize → Cards, or "show the lamps card on Home"). While you customize, a card
   is dragged by its grip, moved with the arrows, or taken away.

   Which ones, in which order, and where: the place "home.cards" of the layout, with the sides
   `shown` and `away`, and the options `side` (beside the conversation, or above it) and `note`.
   abdoh/self_layout.py has the same names; a test compares them. */
"use strict";

(() => {
  const PLACE = "home.cards";
  const LINE = (d) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
  const ICONS = {
    clock: LINE('<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>'),
    timers: LINE('<path d="M10 2h4M12 14l3-3"/><circle cx="12" cy="14" r="8"/>'),
    music: LINE('<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>'),
    lamps: LINE('<path d="M9 18h6M10 21.500h4M12 2.500a6.5 6.5 0 0 0-4 11.600c.7.6 1 1.2 1 1.900h6c0-.7.3-1.3 1-1.900A6.5 6.5 0 0 0 12 2.500z"/>'),
    modes: LINE('<path d="M12 3l9 5-9 5-9-5zM3 13l9 5 9-5"/>'),
    commands: LINE('<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>'),
    wakeup: LINE('<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2 2M5 3L2 6M22 6l-3-3"/>'),
    note: LINE('<path d="M4 4h16v11l-5 5H4zM15 20v-5h5M8 9h8M8 13h4"/>'),
    back: LINE('<path d="M18 5v14L8 12zM5 5v14"/>'), next: LINE('<path d="M6 5v14l10-7zM19 5v14"/>'), play: LINE('<path d="M4 5v14l9-7zM17 5v14M21 5v14"/>'),
    less: LINE('<path d="M4 9v6h4l5 4V5L8 9zM17 12h5"/>'), more: LINE('<path d="M4 9v6h4l5 4V5L8 9zM17 12h5M19.5 9.500v5"/>'), mute: LINE('<path d="M4 9v6h4l5 4V5L8 9zM17 9.500l5 5M22 9.500l-5 5"/>'),
  };
  const CARDS = { clock: "Clock", timers: "Timers and reminders", music: "Music and volume", lamps: "Lamps", modes: "Modes",
    commands: "Your commands", wakeup: "Wake-up call", note: "Note" };
  const ALL = Object.keys(CARDS);

  let box = null;
  let ticking = 0;
  let data = {};  // what each card shows, as it was asked last
  const shown = () => Arrange.inZones(Arrange.value(PLACE).zones, { shown: [], away: ALL }).shown;
  const side = () => Arrange.option(PLACE, "side", "beside");

  /* ---------- keeping it ---------- */

  function keep(list) {
    const before = Arrange.value(PLACE);
    window.Studio.did(() => { Arrange.set(PLACE, { zones: before.zones, options: before.options }); draw(); });
    Arrange.set(PLACE, { zones: { shown: list, away: ALL.filter((n) => !list.includes(n)) } });
    draw();
  }
  const toggle = (name) => keep(shown().includes(name) ? shown().filter((n) => n !== name) : [...shown(), name]);
  function setSide(value) {
    const before = Arrange.value(PLACE);
    window.Studio.did(() => { Arrange.set(PLACE, { options: before.options }); draw(); });
    Arrange.setOption(PLACE, "side", value);
    draw();
  }

  /* ---------- what's in them ---------- */

  const button = (icon, title, onclick, cls = "") => el("button", { class: `card-key ${cls}`, type: "button", title, "aria-label": title, html: ICONS[icon], onclick });
  const nothing = (...words) => el("p", { class: "card-none" }, ...words);
  const link = (text, onclick) => el("button", { class: "link-btn", type: "button", onclick }, text);

  function left(seconds) {
    const s = Math.max(0, Math.round(seconds));
    const two = (n) => String(n).padStart(2, "0");
    return s >= 3600 ? `${Math.floor(s / 3600)}:${two(Math.floor(s / 60) % 60)}:${two(s % 60)}` : `${Math.floor(s / 60)}:${two(s % 60)}`;
  }

  /* How many minutes more it can get: five for a timer, ten for a reminder that's soon. */
  const MORE = (t) => (t.kind === "timer" ? 5 : t.kind === "reminder" && t.at - Date.now() / 1000 < 3600 ? 10 : 0);

  const BODY = {
    clock() {
      const now = new Date();
      return [el("div", { class: "card-time" }, now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })),
        el("div", { class: "card-date" }, now.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" }))];
    },
    timers() {
      const list = (data.timers || []).slice(0, 4);
      const quick = el("div", { class: "card-chips" }, ...[5, 10, 25].map((m) =>
        el("button", { class: "chip", type: "button", onclick: () => sendText(`Set a timer for ${m} minutes`) }, `${m} min`)));
      return [...list.map((t) => el("div", { class: "card-line" },
        el("b", { class: "card-left", "data-at": t.at }, left(t.at - Date.now() / 1000)), el("span", {}, t.text || (t.kind === "reminder" ? "Reminder" : "Timer")),
        ...(MORE(t) ? [el("button", { class: "card-more", type: "button", title: `${MORE(t)} more minutes`, "aria-label": `${MORE(t)} more minutes: ${t.text || "the timer"}`,
          onclick: async () => { if (!(await call("more_time", t.id))) toast("That one already rang.", "warn"); refresh("timers"); } }, `+${MORE(t)}`)] : []),
        el("button", { class: "icon-btn", type: "button", title: "Cancel", "aria-label": `Cancel ${t.text || "the timer"}`, html: svg("x"),
          onclick: async () => { await call("cancel_timer", t.id); refresh("timers"); } }))), quick];
    },
    music() {
      const key = (icon, title, what, cls) => button(icon, title, () => call("media", what), cls);
      return [el("div", { class: "card-keys" }, key("back", "Previous", "previous"), key("play", "Play or pause", "play_pause", "main"), key("next", "Next", "next")),
        el("div", { class: "card-keys small" }, key("less", "Quieter", "volume_down"), key("mute", "Mute", "mute"), key("more", "Louder", "volume_up"))];
    },
    lamps() {
      const lamps = (data.lamps || []).slice(0, 5);
      if (!lamps.length) return [nothing("No lamps yet. ", link("Find them", () => showPage("lamps")))];
      return lamps.map((lamp) => {
        const on = lamp.answers !== false && lamp.how !== "off";
        const input = el("input", { type: "checkbox", class: "switch", checked: on, disabled: lamp.answers === false, "aria-label": lamp.name });
        input.addEventListener("change", async () => { await call("set_lamp", lamp.name, input.checked ? "on" : "off"); refresh("lamps", true); });
        return el("label", { class: "card-line" }, el("i", { class: `card-lamp${on ? " on" : ""}` }), el("span", {}, lamp.name), input);
      });
    },
    modes() {
      const { modes = [], current } = data.modes || {};
      if (!modes.length) return [nothing("No modes yet. ", link("Make one", () => showPage("modes")))];
      return [el("div", { class: "card-chips" }, ...modes.slice(0, 8).map((m) => el("button", { class: `chip${m.name === current ? " on" : ""}`, type: "button", "aria-pressed": String(m.name === current),
        onclick: async () => { await (m.name === current ? call("end_mode") : call("activate_mode", m.name)); refresh("modes"); } }, m.name)))];
    },
    commands() {
      const list = (data.commands || []).filter((c) => c.triggers && c.triggers[0] && !c.triggers[0].includes("{")).slice(0, 6);
      if (!list.length) return [nothing("No commands yet. ", link("Add one", () => showPage("commands")))];
      return [el("div", { class: "card-chips" }, ...list.map((c) => el("button", { class: "chip", type: "button", title: `“${c.triggers[0]}”`, onclick: () => sendText(c.triggers[0]) }, c.name)))];
    },
    wakeup() {
      const next = (data.wakeup || []).find((w) => w.clock);
      if (!next) return [nothing("None set. ", link("Set one", openWakeUps))];
      return [el("button", { class: "card-wake", type: "button", onclick: openWakeUps }, el("span", { class: "card-time" }, WakeUps.clockText(next.clock)), el("small", {}, next.days || next.when || ""))];
    },
    note() {
      const text = el("textarea", { class: "card-note", maxlength: 300, rows: 3, placeholder: "Something to remember", "aria-label": "Your note" });
      text.value = Arrange.option(PLACE, "note", "");
      text.addEventListener("change", () => Arrange.setOption(PLACE, "note", text.value));
      return [text];
    },
  };
  const ASK = {
    timers: async () => (await call("timers")) || [],
    lamps: async () => ((await call("lamp_states")) || {}).lamps || [],
    modes: async () => (await call("modes")) || {},
    commands: async () => ((await call("commands")) || {}).commands || [],
    wakeup: async () => ((await call("wakeup", "list")) || {}).items || [],
  };

  /* ---------- on the page ---------- */

  function card(name) {
    const editing = window.Studio.active();
    const node = el("section", { class: `home-card is-${name}`, "data-card": name, "aria-label": CARDS[name] },
      el("header", {}, el("span", { class: "card-icon", html: ICONS[name] }), el("h3", {}, CARDS[name]),
        editing ? el("button", { class: "icon-btn card-off", type: "button", title: "Take away", "aria-label": `Take away ${CARDS[name]}`, html: svg("x"), onclick: () => toggle(name) }) : null),
      el("div", { class: "card-body" }, ...BODY[name]()));
    if (editing) {
      const grip = el("button", { class: "card-grip", type: "button", title: "Drag, or use the arrows", "aria-label": `Move ${CARDS[name]}` });
      grip.addEventListener("keydown", (e) => {
        const by = { ArrowUp: -1, ArrowLeft: -1, ArrowDown: 1, ArrowRight: 1 }[e.key];
        if (!by) return;
        e.preventDefault();
        const list = shown();
        const at = list.indexOf(name), to = at + by;
        if (to < 0 || to >= list.length) return;
        [list[at], list[to]] = [list[to], list[at]];
        keep(list);
        box.querySelector(`[data-card="${name}"] .card-grip`).focus();
      });
      grip.addEventListener("pointerdown", (e) => drag(e, node));
      node.append(grip);
    }
    return node;
  }

  /* The card follows the mouse; the others make room where it would go. */
  function drag(e, node) {
    if (e.button) return;
    e.preventDefault();
    const zoom = node.currentCSSZoom || 1;
    let from = { x: e.clientX, y: e.clientY };
    node.classList.add("dragged");
    const place = (ev) => { node.style.transform = `translate(${(ev.clientX - from.x) / zoom}px, ${(ev.clientY - from.y) / zoom}px)`; };
    const move = (ev) => {
      place(ev);
      // past the middle of another one: they change places (not while that one still slides)
      const others = [...box.querySelectorAll(".home-card")];
      const mine = others.indexOf(node);
      const row = getComputedStyle(box).flexDirection === "row";
      const over = others.find((n, i) => {
        if (n === node || n.getAnimations().length) return false;
        const r = n.getBoundingClientRect();
        if (ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom) return false;
        const past = row ? ev.clientX - (r.left + r.width / 2) : ev.clientY - (r.top + r.height / 2);
        return i > mine ? past > 0 : past < 0;
      });
      if (!over) return;
      const was = node.getBoundingClientRect();
      const before = new Map(others.map((n) => [n, n.getBoundingClientRect()]));
      if (others.indexOf(over) > others.indexOf(node)) over.after(node); else over.before(node);
      const now = node.getBoundingClientRect();
      from = { x: from.x + now.left - was.left, y: from.y + now.top - was.top };
      place(ev);
      for (const n of others) {
        if (n === node) continue;
        const a = before.get(n), b = n.getBoundingClientRect();
        if (a.top !== b.top || a.left !== b.left) n.animate([{ transform: `translate(${(a.left - b.left) / zoom}px, ${(a.top - b.top) / zoom}px)` }, { transform: "none" }], { duration: 160, easing: "ease-out" });
      }
    };
    const end = (ev) => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", end);
      window.removeEventListener("pointercancel", end);
      node.classList.remove("dragged");
      node.style.transform = "";
      const list = [...box.querySelectorAll(".home-card")].map((n) => n.dataset.card);
      if (ev.type === "pointerup" && list.join() !== shown().join()) keep(list); else draw();
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", end);
    window.addEventListener("pointercancel", end);
  }

  function draw() {
    if (!box) {
      box = el("aside", { class: "home-cards", id: "home-cards", "aria-label": "Your cards" });
      $("#chat").before(box);
    }
    const list = shown();
    const page = $("#page-home");
    page.classList.toggle("has-cards", list.length > 0);
    page.classList.toggle("cards-above", list.length > 0 && side() === "above");
    if (!box.querySelector(".dragged")) box.replaceChildren(...list.map(card));
    clearInterval(ticking);
    ticking = list.length ? setInterval(tick, 1000) : 0;
    for (const name of list) if (ASK[name] && data[name] === undefined) refresh(name);
  }
  /* One card asks again what it shows. With nothing new it isn't drawn again, so the button you're
     on stays; `anyway` puts a switch back that didn't do it. */
  async function refresh(name, anyway = false) {
    if (!box || !ASK[name] || !shown().includes(name)) return;
    const now = await ASK[name]();
    if (!anyway && JSON.stringify(now) === JSON.stringify(data[name])) return;
    data[name] = now;
    const node = box.querySelector(`[data-card="${name}"]`);
    if (node && !node.classList.contains("dragged")) node.querySelector(".card-body").replaceChildren(...BODY[name]());
  }
  /* Every card asks: Home is opened, or Abdoh has just done something. */
  const ask = () => shown().forEach((name) => refresh(name));
  let seconds = 0;
  function tick() {
    if (document.hidden || App.current !== "home") return;
    seconds += 1;
    for (const node of box.querySelectorAll("[data-at]")) {
      const rest = Number(node.dataset.at) - Date.now() / 1000;
      node.textContent = left(rest);
      if (rest <= 0) { data.timers = (data.timers || []).filter((t) => t.at > Date.now() / 1000); refresh("timers"); break; }
    }
    if (seconds % 5 === 0) refresh("timers");
    if (seconds % 30 === 0) { refresh("lamps"); refresh("wakeup"); }
    const clock = box.querySelector(".is-clock .card-body");
    if (clock && new Date().getSeconds() === 0) clock.replaceChildren(...BODY.clock());
  }

  /* ---------- the bar's Cards panel ---------- */

  function panel() {
    const on = shown();
    return el("div", { class: "look-panel cards-panel", role: "dialog", "aria-label": "Cards on Home" },
      el("div", { class: "card-picks" }, ...ALL.map((name) => el("button", { class: `card-pick${on.includes(name) ? " on" : ""}`, type: "button", "aria-pressed": String(on.includes(name)), "data-choice": name,
        onclick: () => { toggle(name); window.Studio.redraw(); } }, el("span", { class: "card-icon", html: ICONS[name] }), CARDS[name]))),
      el("div", { class: "look-rows" }, el("div", { class: "look-row" }, el("b", {}, "Where"),
        el("div", { class: "seg", role: "group", "aria-label": "Where the cards are" }, [["beside", "Beside the conversation"], ["above", "Above it"]].map(([value, label]) =>
          el("button", { class: `seg-btn${side() === value ? " on" : ""}`, type: "button", "aria-pressed": String(side() === value), "data-choice": value, onclick: () => { if (side() !== value) { setSide(value); window.Studio.redraw(); } } }, label))))),
      el("p", { class: "look-hint" }, "Tap one to add it or take it away, then drag the cards on the page by their grip."));
  }

  let busy = false;
  registerPage("home", {
    show: ask,
    event(kind, value) {
      if (kind === "mode") refresh("modes");
      if (kind === "wakeups") refresh("wakeup");
      if (kind !== "status") return;
      const now = value === "Thinking..." || value === "Speaking";
      if (busy && !now) ask();  // it may have set a timer, a lamp, a command
      busy = now;
    },
  });
  window.Cards = { draw, refresh, panel, CARDS, shown, left, forget: () => { data = {}; } };
})();
