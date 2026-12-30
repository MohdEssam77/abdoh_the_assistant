/* Arranging, the same everywhere in Abdoh and Codoh (ABDOH_EPIC_26.md): pages, cards, buttons and
   lists in the order you like, and what you don't need hidden. What's arranged is shown as rows in
   its place: drag the grip, or use the arrows (also with the keyboard: Space picks up, the arrows
   move, Space drops), and the eye hides. Every change is saved at once; Undo and Reset take it
   back. What's saved for a place: {order, hidden, names, zones, options} (abdoh_core/layout.py).
   In the windows, Customize does it on the page itself (inplace.js); it's kept here too. */
"use strict";

const Arrange = (() => {
  let places = {};
  let keep = async () => null;  // saves one place: (place, value or null) -> {turn, places}
  let turn = 0;  // how new what this page has is
  let saving = 0;
  let now = null;  // the arranging that's on

  const ICONS = {
    arrange: '<path d="M4 6h8M4 12h8M4 18h8"/><path d="m15 8 3-3 3 3M18 5v14M15 16l3 3 3-3"/>',
    grip: '<path d="M9 6h.01M15 6h.01M9 12h.01M15 12h.01M9 18h.01M15 18h.01" stroke-width="2.8"/>',
    up: '<path d="m6 15 6-6 6 6"/>',
    down: '<path d="m6 9 6 6 6-6"/>',
    eye: '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>',
    off: '<path d="M4 4l16 16"/><path d="M9.9 5.8A9.6 9.6 0 0 1 12 5.5c6 0 9.5 6.5 9.5 6.500a16 16 0 0 1-3 3.700M6.300 7.600A15.500 15.500 0 0 0 2.500 12s3.500 6.500 9.500 6.500a9.400 9.400 0 0 0 4-.9"/><path d="M10 10a2.800 2.800 0 0 0 4 4"/>',
  };
  const svg = (name) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name]}</svg>`;

  const STYLE = `
.arr-host { display: none !important; }
.arr { display: flex; flex-direction: column; gap: 10px; min-width: 0; }
.arr-bar { position: sticky; top: 0; z-index: 3; display: flex; flex-wrap: wrap; align-items: center; gap: 8px;
  padding: 11px 12px 11px 18px; border-radius: 20px; background: var(--panel); color: var(--text);
  box-shadow: var(--shadow, 0 6px 18px -12px rgba(0, 0, 0, .5)); }
.arr-title { flex: 1 1 120px; min-width: 0; font-weight: 650; }
.arr-title small { display: block; font-weight: 400; color: var(--muted); font-size: 12.5px; }
.arr-btn { font: inherit; font-size: 13px; font-weight: 600; padding: 7px 14px; border-radius: 12px; cursor: pointer;
  border: 0; background: color-mix(in srgb, var(--text) 8%, transparent); color: var(--text); }
.arr-btn:hover:not(:disabled) { background: color-mix(in srgb, var(--text) 14%, transparent); }
.arr-btn:disabled { opacity: .45; cursor: default; }
.arr-btn.main { background: var(--accent); color: var(--on-accent, #fff); }
.arr-btn.main:hover { background: var(--accent); filter: brightness(1.07); }
.arr .arr-heading { margin: 8px 4px 0; font-size: 12.5px; font-weight: 650; color: var(--muted); }
.arr-list { position: relative; display: flex; flex-direction: column; gap: 6px; }
.arr-zone { padding: 6px 4px 0; font-size: 12.5px; font-weight: 650; color: var(--muted); }
.arr-zone small { font-weight: 400; margin-left: 6px; color: var(--faint, var(--muted)); }
.arr-row { display: flex; align-items: center; gap: 4px; min-height: 44px; padding: 4px 8px 4px 4px; border: 1px solid transparent;
  border-radius: 15px; background: var(--panel); color: var(--text); user-select: none; -webkit-user-select: none; }
[role=dialog] .arr-row { background: var(--field, var(--panel-2)); }
[role=dialog] .arr-bar { padding-left: 4px; padding-right: 0; box-shadow: none; border-radius: 0; }
.arr .arr-row.away { background: transparent; border: 1px dashed var(--border-strong, var(--border)); }
.arr-row.away .arr-name { opacity: .5; }
.arr-row.picked { outline: 2px solid var(--accent); outline-offset: 1px; }
.arr-row.dragged { position: relative; z-index: 2; box-shadow: 0 12px 28px -10px rgba(0, 0, 0, .55); cursor: grabbing; }
.arr-sliding .arr-row:not(.dragged), .arr-sliding .arr-zone { transition: transform .14s ease; }
.arr-name { flex: 1; min-width: 0; display: flex; align-items: center; gap: 9px; overflow: hidden; }
.arr-name > span:last-child { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.arr-name small { margin-left: 7px; color: var(--muted); }
.arr-name svg, .arr-name img { width: 17px; height: 17px; flex: none; }
.arr-do { display: grid; place-items: center; width: 30px; height: 32px; flex: none; padding: 0; border: 0; border-radius: 10px;
  background: transparent; color: var(--muted); cursor: pointer; }
.arr-do:hover:not(:disabled) { background: var(--panel-2); color: var(--text); }
.arr-do:disabled { opacity: .28; cursor: default; }
.arr-do svg { width: 17px; height: 17px; }
.arr-grip { cursor: grab; touch-action: none; }
.arr-gap { width: 30px; flex: none; }
.arr-start { display: inline-grid; place-items: center; width: 32px; height: 32px; flex: none; padding: 0; border: 0; border-radius: 11px;
  background: transparent; color: var(--muted); cursor: pointer; }
.arr-start:hover { background: var(--hover, var(--panel-2)); color: var(--text); }
.arr-start svg { width: 18px; height: 18px; }
.arr.narrow .arr-row { min-height: 38px; border-radius: 12px; }
.arr.narrow .arr-do { width: 23px; }
.arr.narrow .arr-gap { width: 23px; }
.arr.narrow .arr-bar { padding: 8px; gap: 6px; }
.arr.narrow .arr-title { flex-basis: 100%; }
.arr.narrow .arr-btn { padding: 5px 9px; font-size: 12.5px; }
.arr-said { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
@media (pointer: coarse) { .arr-row { min-height: 50px; } .arr-do, .arr-gap { width: 38px; height: 42px; } }
@media (prefers-reduced-motion: reduce) { .arr-sliding .arr-row, .arr-sliding .arr-zone { transition: none !important; } }
`;

  function dress() {
    if (document.getElementById("arrange-css")) return;
    const style = document.createElement("style");
    style.id = "arrange-css";
    style.textContent = STYLE;
    document.head.append(style);
  }

  /* ----- the rules (the same as in abdoh_core/layout.py) ----- */

  /* All `names` (in the usual order) as `order` has them. A new one goes after its usual
     neighbour, or to the end (newLast: your own lists). */
  function arranged(order, names, newLast = false) {
    const all = [...new Set(names)];
    const there = new Set(all);
    const done = [...new Set(order || [])].filter((n) => there.has(n));
    if (newLast) return [...done, ...all.filter((n) => !done.includes(n))];
    all.forEach((name, i) => {
      if (done.includes(name)) return;
      const before = all.slice(0, i).reverse().find((n) => done.includes(n));
      done.splice(before === undefined ? 0 : done.indexOf(before) + 1, 0, name);
    });
    return done;
  }

  /* The zones of a place ({left: [...], menu: [...]}) as you arranged them; a new thing goes
     where it usually is. */
  function inZones(saved, usual) {
    const known = new Set(Object.values(usual).flat());
    const used = new Set();
    const done = {};
    for (const zone of Object.keys(usual)) {
      done[zone] = ((saved && saved[zone]) || []).filter((n) => known.has(n) && !used.has(n) && used.add(n));
    }
    for (const [zone, names] of Object.entries(usual)) {
      names.forEach((name, i) => {
        if (used.has(name)) return;
        const before = names.slice(0, i).reverse().find((n) => done[zone].includes(n));
        done[zone].splice(before === undefined ? 0 : done[zone].indexOf(before) + 1, 0, name);
        used.add(name);
      });
    }
    return done;
  }

  const same = (a, b) => JSON.stringify(a || {}) === JSON.stringify(b || {});
  const value = (place) => places[place] || {};
  const hidden = (place) => new Set(value(place).hidden || []);
  const option = (place, name, usual) => {
    const found = (value(place).options || {})[name];
    return found === undefined ? usual : found;
  };
  /* What something is called: the name you gave it, or `usual`. */
  const label = (place, name, usual) => (value(place).names || {})[name] || usual;
  /* The title in `node` as you call it: its words only, not the icon or the count beside them. The
     usual words are kept with them, for when you take your own name back. */
  function title(node, place, name) {
    const walk = node && document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
    while (walk && walk.nextNode()) {
      const text = walk.currentNode;
      if (!text.data.trim()) continue;
      if (text.usual === undefined || (text.data !== text.shown && text.data !== text.usual)) text.usual = text.data;  // the page wrote it
      text.shown = label(place, name, "") || text.usual;
      if (text.data !== text.shown) text.data = text.shown;
      return;
    }
  }
  const any = () => Object.keys(places).length > 0;  // something is arranged
  const zones = (place, usual) => inZones(value(place).zones, usual);

  /* The items of a list in your order, without the hidden ones (all: with them). */
  function list(place, items, nameOf = (x) => x, { newLast = false, all = false } = {}) {
    const by = new Map(items.map((x) => [nameOf(x), x]));
    const away = all ? new Set() : hidden(place);
    return arranged(value(place).order, [...by.keys()], newLast).filter((n) => !away.has(n)).map((n) => by.get(n));
  }

  /* Places whose things only show or don't (the time in a list): what you hid is on the page's
     root, `data-off="done.time"`, and the css leaves it out. Nothing is drawn again for it.
     `all`: hidden things show too, while you customize. */
  let simple = [], every = false;
  function parts(names = simple, all = every) {
    simple = names; every = all;
    if (!names.length) return;  // a page without such places
    const off = all ? "" : names.flatMap((place) => [...hidden(place)].map((name) => `${place}.${name}`)).join(" ");
    const root = document.documentElement;
    if ((root.dataset.off || "") !== off) root.dataset.off = off;
    if (root.hasAttribute("data-all") !== all) root.toggleAttribute("data-all", all);
  }

  /* ----- saving ----- */

  function setup({ view, save }) {
    places = (view && view.places) || {};
    turn = (view && view.turn) || 0;
    if (save) keep = save;
    parts();
  }

  /* The layout as the app has it: changed here, by voice or in another window. False: this page
     knew it, or has something newer. */
  function changed(view) {
    if (!view || !view.places || saving || view.turn < turn) return false;
    turn = view.turn || 0;
    if (same(view.places, places)) return false;
    places = view.places;
    parts();
    if (now) now.draw();
    return true;
  }

  function put(place, next) {
    if (next) next = Object.fromEntries(Object.entries(next).filter(([, v]) => v !== undefined));
    if (next && Object.keys(next).length) places = { ...places, [place]: next };
    else { const { [place]: _, ...rest } = places; places = rest; }
    parts();
    saving += 1;
    Promise.resolve(keep(place, next || null)).catch((e) => console.error("layout", e))
      .then((view) => { saving -= 1; changed(view); });
  }

  /* One change from outside arranging ("Latest first", a pin). */
  function set(place, change) { put(place, { ...value(place), ...change }); }
  function rename(place, name, own) {
    const { [name]: _, ...names } = value(place).names || {};
    if (own) names[name] = own;
    set(place, { names: Object.keys(names).length ? names : undefined });
  }
  function setOption(place, name, to) { set(place, { options: { ...(value(place).options || {}), [name]: to } }); }

  /* ----- arranging ----- */

  function make(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, v] of Object.entries(attrs)) {
      if (v === false || v == null) continue;
      if (key === "html") node.innerHTML = v;
      else if (key.startsWith("on")) node.addEventListener(key.slice(2), v);
      else node.setAttribute(key, v === true ? "" : v);
    }
    node.append(...children.flat().filter((c) => c != null && c !== false));
    return node;
  }

  /* The button that starts it. */
  function button(start, title = "Customize") {
    dress();
    return make("button", { class: "arr-start", type: "button", title, "aria-label": title, html: svg("arrange"), onclick: start });
  }

  /* Turn arranging on.
     host: what's arranged, hidden meanwhile, with the rows in its place (or `into`: a box for them).
     lists: [{place, heading, items: [{name, label, note, icon, fixed}], hide, least, newLast, still (nothing moves),
              zones: [{id, label, note, names, menu, loose}]}]; items in their usual order; fixed: can't be hidden;
              least: so many stay shown; zones: parts to move between, `names` being the usual ones,
              `menu` the one that hiding moves to, `loose`: saved only once you moved something in it.
     more: something of the page's own under the rows, or a function that makes it: it gets change(places,
     how), for a change that Undo takes back; its redraw() is called after each. also: more places Reset
     puts back. cls: a class of the page's. changed(): after each change. done(): at the end. */
  function start(opts) {
    stop();
    dress();
    const undos = [];
    const said = make("div", { class: "arr-said", "aria-live": "assertive" });
    const boxes = opts.lists.map(() => make("div", { class: "arr-list", role: "list" }));
    const undo = make("button", { class: "arr-btn", type: "button", "data-arr": "undo", onclick: () => takeBack() }, "Undo");
    const reset = make("button", { class: "arr-btn", type: "button", "data-arr": "reset", title: "The usual order, with nothing hidden", onclick: () => {
      change([...opts.lists.map((l) => l.place), ...(opts.also || [])], (place) => put(place, null));
      say("Everything is back to the usual order.");
    } }, "Reset");
    const more = typeof opts.more === "function" ? opts.more(change) : opts.more;
    const root = make("div", { class: `arr${opts.narrow ? " narrow" : ""}${opts.cls ? ` ${opts.cls}` : ""}`, role: "group", "aria-label": `Customize ${opts.title || ""}`.trim() },
      make("div", { class: "arr-bar" },
        make("div", { class: "arr-title" }, opts.title || "Customize", opts.lead ? make("small", {}, opts.lead) : null),
        undo, reset, make("button", { class: "arr-btn main", type: "button", "data-arr": "done", onclick: () => stop() }, "Done")),
      ...opts.lists.flatMap((l, i) => [l.heading ? make("h3", { class: "arr-heading" }, l.heading) : null, boxes[i]]),
      more, said);
    let picked = null;  // {list, name, before: how it was} while it's moved with the keyboard
    let dragging = null;

    const say = (text) => { said.textContent = text; };
    const nameOf = (l, name) => (l.items.find((x) => x.name === name) || {}).label || name;

    /* A change to some places, as one step to undo. */
    function change(which, how) {
      const were = [...new Set(which)].map((p) => [p, places[p]]);
      which.forEach(how);
      if (were.every(([p, was]) => same(was, places[p]))) return;
      undos.push(were);
      after();
    }
    function takeBack() {
      const were = undos.pop();
      if (!were) return;
      were.forEach(([p, was]) => put(p, was));
      say("Undone.");
      after();
    }
    function after() { draw(); if (opts.changed) opts.changed(); }

    /* A list as it is now: [{zone} or {name}] in a row, as the rows show it. */
    function flat(l) {
      if (l.zones) {
        const usual = Object.fromEntries(l.zones.map((z) => [z.id, z.names]));
        const at = zones(l.place, usual);
        return l.zones.flatMap((z) => [{ zone: z }, ...at[z.id].map((name) => ({ name, zone: z.id }))]);
      }
      return arranged(value(l.place).order, l.items.map((x) => x.name), l.newLast).map((name) => ({ name }));
    }
    function store(l, rows) {
      if (!l.zones) return set(l.place, { order: rows.map((r) => r.name) });
      const at = {};
      let zone = l.zones[0].id;
      for (const z of l.zones) at[z.id] = [];
      for (const r of rows) { if (r.name === undefined) zone = r.zone.id; else at[zone].push(r.name); }
      const was = value(l.place).zones || {};
      const known = new Set(l.items.map((x) => x.name));
      for (const z of l.zones) {
        // loose: it follows its usual order until you move something in it
        if (z.loose && !was[z.id] && at[z.id].join("\n") === z.names.filter((n) => at[z.id].includes(n)).join("\n")) { delete at[z.id]; continue; }
        at[z.id].push(...(was[z.id] || []).filter((n) => !known.has(n)));  // not there just now: it keeps its side
      }
      return set(l.place, { zones: at });
    }
    function moveTo(l, from, to) {
      const rows = flat(l);
      const first = l.zones ? 1 : 0;
      to = Math.max(first, Math.min(rows.length - 1, to));
      if (from === to) return;
      const [row] = rows.splice(from, 1);
      rows.splice(to, 0, row);
      change([l.place], () => store(l, rows));
      const names = flat(l).filter((r) => r.name !== undefined).map((r) => r.name);
      say(`${nameOf(l, row.name)}, ${names.indexOf(row.name) + 1} of ${names.length}`);
    }
    const isAway = (l, r) => (l.zones ? (l.zones.find((z) => z.id === r.zone) || {}).menu : hidden(l.place).has(r.name));

    function toggle(l, r) {
      const label = nameOf(l, r.name);
      if (l.zones) {
        const rows = flat(l).filter((x) => x.name !== r.name);
        const menu = l.zones.find((z) => z.menu);
        const home = isAway(l, r) ? l.zones.find((z) => !z.menu && z.names.includes(r.name)) || l.zones.find((z) => !z.menu) : menu;
        const at = rows.findIndex((x) => x.name === undefined && x.zone.id === home.id);
        // hidden: at the top of the menu, after what you hid before; shown: at the end of its side
        const next = home.menu ? rows.findIndex((x, i) => i > at && (x.name === undefined || menu.names.includes(x.name)))
          : rows.findIndex((x, i) => i > at && x.name === undefined);
        rows.splice(next < 0 ? rows.length : next, 0, { name: r.name });
        change([l.place], () => store(l, rows));
        say(`${label}: ${home.label}`);
        return;
      }
      const away = hidden(l.place);
      const hide = !away.has(r.name);
      if (hide) away.add(r.name); else away.delete(r.name);
      change([l.place], () => set(l.place, { order: flat(l).map((x) => x.name), hidden: [...away] }));
      say(`${label} is ${hide ? "hidden" : "shown"}.`);
    }

    function draw() {
      if (dragging) return;
      const focus = document.activeElement && root.contains(document.activeElement) ? document.activeElement : null;
      const at = focus && focus.closest(".arr-row") ? [focus.closest(".arr-list"), focus.closest(".arr-row").dataset.name, focus.dataset.arr] : null;
      opts.lists.forEach((l, i) => drawList(l, boxes[i]));
      undo.disabled = !undos.length;
      reset.disabled = ![...opts.lists.map((l) => l.place), ...(opts.also || [])].some((p) => places[p]);
      if (more && more.redraw) more.redraw();
      if (!at) return;
      const row = [...at[0].children].find((n) => n.dataset.name === at[1]);
      const again = row && row.querySelector(`[data-arr="${at[2]}"]:not(:disabled)`);
      if (again || row) (again || row.querySelector(".arr-grip") || row).focus({ preventScroll: true });
      if (row && at[2] !== "eye") row.scrollIntoView({ block: "nearest" });
    }

    function drawList(l, box) {
      const rows = flat(l);
      const shown = rows.filter((r) => r.name !== undefined && !isAway(l, r)).length;
      box.replaceChildren(...rows.map((r, i) => {
        if (r.name === undefined) return make("div", { class: "arr-zone" }, r.zone.label, r.zone.note ? make("small", {}, r.zone.note) : null);
        const item = l.items.find((x) => x.name === r.name) || {};
        const away = isAway(l, r);
        const label = item.label || r.name;
        const canHide = l.zones ? l.zones.some((z) => z.menu) : l.hide;
        const locked = !away && (item.fixed || (l.least && shown <= l.least));
        const row = make("div", { class: away ? "arr-row away" : "arr-row", role: "listitem", "data-name": r.name },
          l.still ? null : make("button", { class: "arr-do arr-grip", type: "button", "data-arr": "grip", title: "Drag to move",
            "aria-label": `Move ${label}`, "aria-roledescription": "Press Space, then the arrow keys", html: svg("grip"),
            onkeydown: (e) => keys(e, l, r.name) }),
          make("div", { class: "arr-name" }, item.icon ? make("span", { html: item.icon, style: "display:contents" }) : null,
            make("span", {}, label, item.note ? make("small", {}, item.note) : null)),
          l.still ? null : make("button", { class: "arr-do", type: "button", "data-arr": "up", title: "Move up", "aria-label": `Move ${label} up`, html: svg("up"),
            disabled: i === (l.zones ? 1 : 0), onclick: () => moveTo(l, i, i - 1) }),
          l.still ? null : make("button", { class: "arr-do", type: "button", "data-arr": "down", title: "Move down", "aria-label": `Move ${label} down`, html: svg("down"),
            disabled: i === rows.length - 1, onclick: () => moveTo(l, i, i + 1) }),
          !canHide ? null : item.fixed ? make("span", { class: "arr-gap", title: "Always there" })
            : make("button", { class: "arr-do", type: "button", "data-arr": "eye", disabled: locked, "aria-pressed": away ? "false" : "true",
              title: locked ? "One always stays" : away ? "Hidden: show it" : l.zones ? "Hide it in the menu" : "Hide it",
              "aria-label": `${away ? "Show" : "Hide"} ${label}`, html: svg(away ? "off" : "eye"), onclick: () => toggle(l, r) }));
        if (picked && picked.list === l && picked.name === r.name) row.classList.add("picked");
        const grip = row.querySelector(".arr-grip");
        if (!grip) return row;
        for (const kind of ["touchstart", "touchmove"]) grip.addEventListener(kind, (e) => e.stopPropagation(), { passive: true });
        row.addEventListener("pointerdown", (e) => {
          const onGrip = e.target.closest(".arr-grip");
          if (e.button !== 0 || (!onGrip && (e.pointerType === "touch" || e.target.closest("button")))) return;
          e.stopPropagation();
          drag(e, l, box, row);
        });
        return row;
      }));
    }

    /* ----- with the keyboard ----- */

    function keys(e, l, name) {
      const rows = flat(l);
      const i = rows.findIndex((r) => r.name === name);
      const mine = picked && picked.list === l && picked.name === name;
      const by = { ArrowUp: -1, ArrowLeft: -1, ArrowDown: 1, ArrowRight: 1 }[e.key];
      if (e.key === " " || e.key === "Enter") {
        e.preventDefault();
        if (mine) { picked = null; say(`${nameOf(l, name)} dropped.`); }
        else { picked = { list: l, name, steps: undos.length }; say(`${nameOf(l, name)} picked up. The arrows move it, Space drops it, Escape puts it back.`); }
        draw();
      } else if (by && mine) {
        e.preventDefault();
        moveTo(l, i, i + by);
      } else if (by) {
        e.preventDefault();
        const grips = [...root.querySelectorAll(".arr-grip")];
        const next = grips[grips.indexOf(e.currentTarget) + by];
        if (next) next.focus();
      } else if (e.key === "Escape" && mine) {
        e.preventDefault();
        e.stopPropagation();
        const { steps } = picked;
        picked = null;
        while (undos.length > steps) undos.pop().forEach(([p, was]) => put(p, was));
        after();
        say(`${nameOf(l, name)} is back where it was.`);
      }
    }

    /* ----- with the mouse or a finger ----- */

    function drag(e, l, box, row) {
      if (dragging) return;
      e.preventDefault();
      if (document.activeElement && root.contains(document.activeElement)) document.activeElement.blur();
      picked = null;
      const parts = [...box.children];
      const from = parts.indexOf(row);
      const rects = parts.map((n) => ({ top: n.offsetTop, h: n.offsetHeight }));
      const gap = rects.length > 1 ? Math.max(0, rects[1].top - rects[0].top - rects[0].h) : 0;
      const step = rects[from].h + gap;
      const first = l.zones ? 1 : 0;
      const scroller = scrolling(box);
      const top0 = scroller.scrollTop;
      let y = e.clientY;
      let to = from;
      let frame = 0;
      dragging = { id: e.pointerId };
      box.classList.add("arr-sliding");
      row.classList.add("dragged");
      const place = () => {
        // (a page whose text is larger is zoomed: the mouse is measured outside of that)
        const by = (y - e.clientY) / (row.currentCSSZoom || 1) + (scroller.scrollTop - top0);
        const last = rects[rects.length - 1];
        const top = Math.max(rects[first].top - 8, Math.min(last.top + last.h - rects[from].h + 8, rects[from].top + by));
        row.style.transform = `translateY(${top - rects[from].top}px)`;
        const middle = top + rects[from].h / 2;
        to = from;
        rects.forEach((r, i) => {
          if (i < first || i === from) return;
          if (i < from && middle < r.top + r.h / 2 + 1) to = Math.min(to, i);
          if (i > from && middle > r.top + r.h / 2 - 1) to = Math.max(to, i);
        });
        parts.forEach((n, i) => {
          if (n === row) return;
          const shift = i > from && i <= to ? -step : i < from && i >= to ? step : 0;
          n.style.transform = shift ? `translateY(${shift}px)` : "";
        });
      };
      const tick = () => {  // near an edge the page scrolls along
        const r = scroller === document.scrollingElement ? { top: 0, bottom: innerHeight } : scroller.getBoundingClientRect();
        const near = y < r.top + 48 ? y - r.top - 48 : y > r.bottom - 48 ? y - r.bottom + 48 : 0;
        if (near) scroller.scrollTop += Math.max(-16, Math.min(16, near / 3));
        place();
        frame = requestAnimationFrame(tick);
      };
      const move = (ev) => { if (ev.pointerId === dragging.id) { y = ev.clientY; ev.preventDefault(); } };
      const end = (ev) => {
        if (ev.type !== "keydown" && ev.pointerId !== dragging.id) return;
        if (ev.type === "keydown") { if (ev.key !== "Escape") return; ev.preventDefault(); ev.stopImmediatePropagation(); }
        const dropped = ev.type === "pointerup";
        if (dropped) { y = ev.clientY; place(); }
        finish();
        if (dropped) moveTo(l, from, to);
        draw();
      };
      const finish = () => {
        cancelAnimationFrame(frame);
        window.removeEventListener("pointermove", move);
        window.removeEventListener("pointerup", end);
        window.removeEventListener("pointercancel", end);
        window.removeEventListener("keydown", end, true);
        box.classList.remove("arr-sliding");
        row.classList.remove("dragged");
        parts.forEach((n) => { n.style.transform = ""; });
        dragging = null;
      };
      dragging.finish = finish;
      window.addEventListener("pointermove", move, { passive: false });
      window.addEventListener("pointerup", end);
      window.addEventListener("pointercancel", end);
      window.addEventListener("keydown", end, true);
      frame = requestAnimationFrame(tick);
    }

    const escape = (e) => {
      if (e.key !== "Escape" || dragging) return;
      if (picked && document.activeElement && document.activeElement.closest(".arr-row.picked")) return;  // keys() puts it back
      e.preventDefault();
      e.stopPropagation();
      stop();
    };
    document.addEventListener("keydown", escape, true);

    now = {
      draw,
      end() {
        document.removeEventListener("keydown", escape, true);
        if (dragging) dragging.finish();
        root.remove();
        if (opts.host) opts.host.classList.remove("arr-host");
        if (opts.done) opts.done();
      },
    };
    draw();
    if (opts.into) opts.into.append(root);
    else { opts.host.classList.add("arr-host"); opts.host.after(root); }
    root.querySelector('[data-arr="done"]').focus({ preventScroll: true });
    return root;
  }

  function scrolling(node) {
    for (let n = node; n && n !== document.body; n = n.parentElement) {
      if (n.scrollHeight > n.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(n).overflowY)) return n;
    }
    return document.scrollingElement || document.documentElement;
  }

  function stop() {
    if (!now) return;
    const { end } = now;
    now = null;
    end();
  }

  return { setup, changed, value, any, hidden, label, title, rename, put, option, zones, list, parts, arranged, inZones, set, setOption, start, stop, button, active: () => !!now, icon: svg };
})();

if (typeof module !== "undefined") module.exports = Arrange;
