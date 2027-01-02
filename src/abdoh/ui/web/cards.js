/* Cards on Home: what you use every day, one tap away beside the conversation. None is there until
   you add one (Customize → Cards, or "show the lamps card on Home"). While you customize you drag
   a card, name it or take it away on the page (customize.js).

   Which ones, in which order, and where: the place "home.cards" of the layout, with the sides
   `shown` and `away`, and the options `side` (beside the conversation, or above it), `width` and
   `note`. Your own pages can be among them (homepages.js).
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
    pages: LINE('<rect x="3.5" y="3.5" width="12.5" height="15" rx="3"/><path d="M8 21h9a3.5 3.5 0 0 0 3.5-3.5V9M7.5 8.5h4.5M7.5 12.5h4.5"/>'),
    note: LINE('<path d="M4 4h16v11l-5 5H4zM15 20v-5h5M8 9h8M8 13h4"/>'),
    back: LINE('<path d="M18 5v14L8 12zM5 5v14"/>'), next: LINE('<path d="M6 5v14l10-7zM19 5v14"/>'), play: LINE('<path d="M4 5v14l9-7zM17 5v14M21 5v14"/>'),
    less: LINE('<path d="M4 9v6h4l5 4V5L8 9zM17 12h5"/>'), more: LINE('<path d="M4 9v6h4l5 4V5L8 9zM17 12h5M19.5 9.500v5"/>'), mute: LINE('<path d="M4 9v6h4l5 4V5L8 9zM17 9.500l5 5M22 9.500l-5 5"/>'),
  };
  const CARDS = { clock: "Clock", timers: "Timers and reminders", music: "Music and volume", lamps: "Lamps", modes: "Modes",
    commands: "Your commands", wakeup: "Wake-up call", pages: "Your pages", note: "Note" };
  const ALL = Object.keys(CARDS);

  let box = null;
  let ticking = 0;
  let data = {};  // what each card shows, as it was asked last
  const saved = () => [...new Set((Arrange.value(PLACE).zones || {}).shown || [])];
  const shown = () => saved().filter((n) => ALL.includes(n) || (HomePages.is(n) && !HomePages.gone(n)));
  const side = () => Arrange.option(PLACE, "side", "beside");

  const usual = (name) => (HomePages.is(name) ? HomePages.usual(name) : CARDS[name]);
  const called = (name) => Arrange.label(PLACE, name, usual(name));

  /* ---------- keeping it ---------- */

  function keep(list) {
    const before = Arrange.value(PLACE);
    window.Studio.did(() => { Arrange.set(PLACE, { zones: before.zones, options: before.options }); draw(); });
    const waiting = saved().filter((n) => HomePages.is(n) && HomePages.gone(n) && !list.includes(n));  // its page may come back
    const options = Object.fromEntries(Object.entries(before.options || {}).filter(([n]) => !n.startsWith("size:") || [...list, ...waiting].includes(n.slice(5))));
    Arrange.set(PLACE, { zones: { shown: [...list, ...waiting], away: ALL.filter((n) => !list.includes(n)) }, options });
    draw();
  }
  const toggle = (name) => keep(shown().includes(name) ? shown().filter((n) => n !== name) : [...shown(), name]);
  function choose(option, value) {
    const before = Arrange.value(PLACE);
    window.Studio.did(() => { Arrange.set(PLACE, { options: before.options }); draw(); });
    Arrange.setOption(PLACE, option, value);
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
      const sub = (Array.isArray(next.days) ? WakeUps.daysText(next.days) : next.days) || next.date || next.when || "";
      return [el("button", { class: "card-wake", type: "button", onclick: openWakeUps }, el("span", { class: "card-time" }, WakeUps.clockText(next.clock)), el("small", {}, sub))];
    },
    pages() {  // what's due on them, and the ones you pinned (or the last ones)
      const { items = [], cards = [] } = data.pages || {};
      if (!data.pages) return [];
      if (!cards.length) return [nothing("No pages yet. ", link("Make one", () => showPage("pages")))];
      const pinned = cards.filter((c) => c.pinned), some = (pinned.length ? pinned : cards).filter((c) => !c.put_away).slice(0, 5);
      return [...items.slice(0, 4).map((d) => el("div", { class: "card-line" }, d.kind === "list" ? el("button", { class: "pp-tick", type: "button", role: "checkbox", "aria-checked": "false", "aria-label": `Done: ${d.text}`, html: svg("check"),
        onclick: async (e) => { e.currentTarget.classList.add("on"); const done = await call("pages", "change", d.page, [{ op: "item.set", block: d.block, item: d.item, set: { done: true } }]); if (done && !done.ok) toast(done.error, true); refresh("pages", true); } }) : null,
      el("span", {}, d.text), el("small", {}, PageBook.sayDay(d.day)))),
      el("div", { class: "card-chips" }, ...some.map((c) => el("button", { class: "chip", type: "button", onclick: (e) => window.MyPages.open(c.id, e.currentTarget) }, `${c.icon || ""} ${c.title}`.trim())))];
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
    pages: async () => {
      const [soon, all] = await Promise.all([call("pages", "coming"), call("pages", "all"), need("pagebook.js").catch(() => null)]);
      return { items: (soon && typeof PageBook !== "undefined" && soon.items) || [], cards: (all && all.cards) || [] };
    },
  };

  /* ---------- on the page ---------- */

  function card(name) {
    return el("section", { class: `home-card is-${name}`, "data-card": name, "aria-label": called(name) },
      el("header", {}, el("span", { class: "card-icon", html: ICONS[name] }), el("h3", {}, called(name))),
      el("div", { class: "card-body" }, ...BODY[name]()));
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
    page.classList.toggle("cards-wide", list.length > 0 && Arrange.option(PLACE, "width", "normal") === "wide");
    HomePages.only(saved());
    if (!box.querySelector(".ip-lifted")) place(list);
    clearInterval(ticking);
    ticking = list.length ? setInterval(tick, 1000) : 0;
    for (const name of list) if (ASK[name] && data[name] === undefined) refresh(name);
  }
  /* Abdoh's own cards are drawn anew; one of a page stays as it is (you may be typing in it, its app
     may be going), and isn't even moved when the others can go around it. */
  function place(list) {
    const nodes = list.map((name) => (HomePages.is(name) ? HomePages.card(name) : card(name)));
    const old = new Map([...box.children].map((n) => [n.dataset.card, n]));
    for (const node of nodes) { const was = old.get(node.dataset.card); if (was && was !== node && !node.isConnected) was.replaceWith(node); }
    for (const node of [...box.children]) if (!nodes.includes(node)) node.remove();
    nodes.forEach((node, i) => { const at = box.children[i]; if (at !== node) (typeof PageKit === "undefined" ? (to, n, before) => to.insertBefore(n, before) : PageKit.move)(box, node, at || null); });
    HomePages.all();
  }
  /* One card asks again what it shows. With nothing new it isn't drawn again, so the button you're
     on stays; `anyway` puts a switch back that didn't do it. */
  async function refresh(name, anyway = false) {
    if (!box || !ASK[name] || !shown().includes(name)) return;
    const now = await ASK[name]();
    if (!anyway && JSON.stringify(now) === JSON.stringify(data[name])) return;
    data[name] = now;
    const node = box.querySelector(`[data-card="${name}"]`);
    if (node) node.querySelector(".card-body").replaceChildren(...BODY[name]());
  }
  /* Every card asks: Home is opened, or Abdoh has just done something. */
  const ask = () => shown().forEach((name) => refresh(name));
  const seg = (label, option, usual, choices) => el("div", { class: "look-row" }, el("b", {}, label),
    el("div", { class: "seg", role: "group", "aria-label": label }, choices.map(([value, said]) => { const on = Arrange.option(PLACE, option, usual) === value;
      return el("button", { class: `seg-btn${on ? " on" : ""}`, type: "button", "aria-pressed": String(on), "data-choice": value, onclick: () => { if (!on) { choose(option, value); window.Studio.redraw(); } } }, said); })));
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
    const on = shown(), yours = HomePages.choices();
    const pick = (name, icon, label) => el("button", { class: `card-pick${on.includes(name) ? " on" : ""}`, type: "button", "aria-pressed": String(on.includes(name)), "data-choice": name,
      onclick: () => { toggle(name); window.Studio.redraw(); } }, icon, el("span", {}, label));
    return el("div", { class: "look-panel cards-panel", role: "dialog", "aria-label": "Cards on Home" },
      el("div", { class: "cards-list" }, el("div", { class: "card-picks" }, ...ALL.map((name) => pick(name, el("span", { class: "card-icon", html: ICONS[name] }), called(name)))),
        el("h3", {}, "One of your pages"), yours.length ? el("div", { class: "card-picks" }, ...yours.map((c) => pick(c.name, el("span", { class: "card-face", "aria-hidden": "true" }, c.icon), Arrange.label(PLACE, c.name, c.label))))
          : el("p", { class: "look-hint" }, "Make a page in My pages (the news each morning, your to-dos), and it can be a card here. ", link("My pages", () => showPage("pages")))),
      el("div", { class: "look-rows" }, seg("Where", "side", "beside", [["beside", "Beside the conversation"], ["above", "Above it"]]), seg("How wide", "width", "normal", [["normal", "Normal"], ["wide", "Wide"]])),
      el("p", { class: "look-hint" }, "Tap one to add it or take it away, then drag the cards where you want them on the page."));
  }

  let busy = false;
  registerPage("home", {
    show() { ask(); HomePages.show(); },
    event(kind, value) {
      HomePages.event(kind, value);
      if (kind === "mode") refresh("modes");
      if (kind === "wakeups") refresh("wakeup");
      if (kind === "page_changed" || kind === "pages_changed") refresh("pages");
      if (kind !== "status") return;
      const now = value === "Thinking..." || value === "Speaking";
      if (busy && !now) ask();  // it may have set a timer, a lamp, a command
      busy = now;
    },
  });
  window.Cards = { draw, refresh, panel, CARDS, shown, keep, toggle, called, usual, left, forget: () => { data = {}; } };
})();
