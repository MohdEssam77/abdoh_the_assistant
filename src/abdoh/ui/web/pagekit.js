/* What the pages of yours are built with, in the window and on the phone: small drawings, menus and
   pickers that open over a page, dragging, pictures. The parts use it (pageparts.js), and the page
   around them (pageview.js). Loaded when the first page is opened. */
"use strict";

const PageKit = (() => {
  /* ---------- small things ---------- */

  function h(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) {
      if (value == null || value === false) continue;
      if (key === "class") node.className = value;
      else if (key === "html") node.innerHTML = value;  // only our own drawings
      else if (key === "style") node.style.cssText = value;
      else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else node.setAttribute(key, value === true ? "" : value);
    }
    for (const child of children.flat(3)) if (child != null && child !== false && child !== "") node.append(child instanceof Node ? child : String(child));
    return node;
  }
  const LINES = {
    grip: '<circle cx="9" cy="6" r="1.3"/><circle cx="15" cy="6" r="1.3"/><circle cx="9" cy="12" r="1.3"/><circle cx="15" cy="12" r="1.3"/><circle cx="9" cy="18" r="1.3"/><circle cx="15" cy="18" r="1.3"/>',
    plus: '<path d="M12 5v14M5 12h14"/>', minus: '<path d="M5 12h14"/>', x: '<path d="M6 6l12 12M18 6 6 18"/>', check: '<path d="m5 12.5 4.500 4.500L19 7.500"/>',
    dots: '<g fill="currentColor" stroke="none"><circle cx="5.500" cy="12" r="1.900"/><circle cx="12" cy="12" r="1.900"/><circle cx="18.500" cy="12" r="1.900"/></g>', back: '<path d="M15 5l-7 7 7 7"/>', next: '<path d="M9 5l7 7-7 7"/>',
    undo: '<path d="M8.500 5 4 9.500 8.500 14"/><path d="M4.500 9.500H15a5 5 0 0 1 0 10h-3.500"/>', redo: '<path d="M15.500 5 20 9.500 15.500 14"/><path d="M19.500 9.500H9a5 5 0 0 0 0 10h3.500"/>',
    palette: '<path d="M12 3a9 9 0 1 0 0 18c.9 0 1.500-.700 1.500-1.500 0-.400-.150-.750-.400-1-.250-.300-.400-.650-.400-1 0-.850.700-1.500 1.500-1.500H16a5 5 0 0 0 5-5c0-4.400-4-8-9-8z"/><g fill="currentColor" stroke="none"><circle cx="7.300" cy="12" r="1.350"/><circle cx="9.500" cy="7.900" r="1.350"/><circle cx="14.300" cy="7.700" r="1.350"/><circle cx="17" cy="11.300" r="1.350"/></g>', lock: '<rect x="5" y="11" width="14" height="9" rx="2.500"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    mic: '<rect x="9" y="3" width="6" height="12" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>', up: '<path d="M12 19V5M5 12l7-7 7 7"/>', stop: '<rect x="6.500" y="6.500" width="11" height="11" rx="2.500"/>',
    spark: '<path d="M12 3l1.900 5.100L19 10l-5.100 1.900L12 17l-1.900-5.100L5 10l5.100-1.900z"/><path d="M19 16v4M17 18h4"/>', again: '<path d="M20 11a8 8 0 1 0-2.300 6.300M20 4v7h-7"/>',
    day: '<rect x="4" y="5" width="16" height="15" rx="2.500"/><path d="M4 10h16M8.500 3v4M15.500 3v4"/>', flag: '<path d="M6 21V4h11l-2 4 2 4H6"/>', note: '<path d="M5 6h14M5 11h14M5 16h8"/>', fold: '<path d="m7 10 5 5 5-5"/>',
    home: '<path d="M4 11l8-7 8 7v8.500a1.500 1.500 0 0 1-1.500 1.500h-13A1.500 1.500 0 0 1 4 19.500z"/><path d="M9.500 21v-6h5v6"/>',
    trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>', copy: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4V4h11v1"/>', turn: '<path d="M4 8h13l-3-3M20 16H7l3 3"/>', sort: '<path d="M7 5v14M7 19l-3-3M7 19l3-3M13 7h7M13 12h5M13 17h3"/>',
    eye: '<path d="M2.500 12S6 5.500 12 5.500 21.500 12 21.500 12 18 18.500 12 18.500 2.500 12 2.500 12z"/><circle cx="12" cy="12" r="2.800"/>', clock: '<circle cx="12" cy="12" r="8.500"/><path d="M12 7.500V12l3 2"/>', link: '<path d="M10 14a4 4 0 0 0 5.700 0l3-3a4 4 0 0 0-5.700-5.700l-1 1M14 10a4 4 0 0 0-5.700 0l-3 3a4 4 0 0 0 5.700 5.700l1-1"/>',
    picture: '<rect x="3.500" y="5" width="17" height="14" rx="2.500"/><circle cx="9" cy="10" r="1.600"/><path d="m4 17 5-4.500 3.500 3 3-2.500 4.500 4"/>', repeat: '<path d="M4 12V9a3 3 0 0 1 3-3h12l-3-3M20 12v3a3 3 0 0 1-3 3H5l3 3"/>', save: '<path d="M12 4v11M7 11l5 5 5-5M5 20h14"/>', history: '<path d="M4 12a8 8 0 1 0 2.500-5.800L4 8.500M4 4v4.500h4.500M12 8v4.500l3 1.500"/>',
    heading: '<path d="M6 5v14M18 5v14M6 12h12"/>', list: '<path d="m4 7 1.500 1.500L8.500 5.500M4 16l1.500 1.500 3-3M12 7.500h8M12 16.500h8"/>', bullets: '<path d="M9 6.500h11M9 12h11M9 17.500h11"/><circle cx="4.500" cy="6.500" r="1"/><circle cx="4.500" cy="12" r="1"/><circle cx="4.500" cy="17.500" r="1"/>', target: '<circle cx="12" cy="12" r="8.500"/><circle cx="12" cy="12" r="4.500"/><circle cx="12" cy="12" r="1"/>',
    flame: '<path d="M12 3c1 4 5.500 5.500 5.500 10.500a5.500 5.500 0 0 1-11 0c0-2 1-3.500 2-4.500.3 1.500 1 2.300 2 2.500C10 8.500 10.500 5.500 12 3z"/>', table: '<rect x="3.500" y="5" width="17" height="14" rx="2"/><path d="M3.500 10h17M3.500 14.500h17M10 5v14"/>', board: '<rect x="3.500" y="5" width="5" height="14" rx="1.500"/><rect x="10" y="5" width="5" height="9" rx="1.500"/><rect x="16.500" y="5" width="4" height="11.500" rx="1.500"/>',
    hash: '<path d="M9 4 7 20M17 4l-2 16M4.500 9h16M3.500 15h16"/>', chart: '<path d="M4 20h16M7 16v-5M12 16V6M17 16v-8"/>', app: '<rect x="4" y="4" width="7" height="7" rx="2"/><rect x="13" y="4" width="7" height="7" rx="2"/><rect x="4" y="13" width="7" height="7" rx="2"/><path d="M16.500 13.500v6M13.500 16.500h6"/>', live: '<path d="M5.500 18.500a9 9 0 0 1 0-13M18.500 5.500a9 9 0 0 1 0 13M8.500 15.500a5 5 0 0 1 0-7M15.500 8.500a5 5 0 0 1 0 7"/><circle cx="12" cy="12" r="1.200"/>',
    book: '<path d="M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3zM5 17a3 3 0 0 1 3-3h11"/>', quote: '<path d="M4 5h16v11H9l-5 4z"/>', line: '<path d="M4 12h16"/>', pin: '<path d="M9 4h6l-1 6 3 3H7l3-3zM12 13v7"/>',
  };
  const icon = (name) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${LINES[name] || ""}</svg>`;
  const button = (cls, name, label, onclick, more = {}) => h("button", { class: cls, type: "button", title: label, "aria-label": label, html: icon(name), onclick, ...more });
  const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

  const COLOURS = ["green", "teal", "blue", "violet", "pink", "red", "orange", "yellow", "grey"];
  const COVERS = { glow: "Glow", waves: "Waves", dots: "Dots", grid: "Grid", peaks: "Peaks", rings: "Rings", confetti: "Confetti", none: "None" };
  /* A colour of the page or of a part, for the styles: `--pc`. */
  const paint = (colour) => (!colour ? "" : COLOURS.includes(colour) ? `--pc: var(--c-${colour})` : /^#[0-9a-f]{6}$/i.test(colour) ? `--pc: color-mix(in oklab, ${colour} 78%, var(--c-ink))` : "");

  /* A node to another place (`before`: null is the end). A little app in it goes on as it is; where
     the browser can't do that, it's started again with what it kept. */
  function move(parent, node, before = null) {
    if (parent.moveBefore && node.isConnected && parent.isConnected) { parent.moveBefore(node, before); return; }
    parent.insertBefore(node, before);
    for (const app of node.querySelectorAll("iframe.pp-app")) app.dispatchEvent(new Event("moved"));
  }

  /* ---------- what opens over the page: a menu, a picker ---------- */

  let open = null;
  function closeMenu(back = true) {
    if (!open) return;
    const was = open;
    open = null;
    was.node.remove();
    was.shade.remove();
    document.removeEventListener("keydown", was.key, true);
    if (was.after) was.after();
    if (back && was.from && was.from.isConnected && was.node.contains(was.had)) was.from.focus({ preventScroll: true });
  }
  /* `lines`: [{icon, label, hint, on, danger, run, more: () => lines}] | Node | null (a line between). `find`: a box to search them. */
  function menu(anchor, lines, { find = "", label = "Menu", wide = false, after = null, at = null } = {}) {
    closeMenu(false);
    const list = h("div", { class: "pm-list" });
    const box = find ? h("input", { class: "pm-find", type: "text", placeholder: find, "aria-label": find, spellcheck: "false", autocomplete: "off" }) : null;
    const node = h("div", { class: `pm${wide ? " wide" : ""}`, role: "menu", "aria-label": label }, box, list);
    const shade = h("div", { class: "pm-shade", onpointerdown: (e) => { e.preventDefault(); e.stopPropagation(); closeMenu(); } });
    const rows = () => [...list.querySelectorAll(".pm-row")];
    const pick = (line) => {
      if (line.more) { const next = line.more(); menu(anchor, next, { label: line.label, wide: line.wide, find: line.find || "", at }); return; }
      closeMenu(!line.keeps);
      line.run();
    };
    function draw() {
      const typed = box ? box.value.trim().toLowerCase() : "";
      const shown = lines.filter((l) => !typed || (l && !(l instanceof Node) && `${l.label} ${l.also || ""} ${l.hint || ""}`.toLowerCase().includes(typed)));
      list.replaceChildren(...shown.map((l) => (l === null ? h("hr") : l instanceof Node ? l
        : h("button", { class: `pm-row${l.danger ? " danger" : ""}${l.on ? " on" : ""}`, type: "button", role: "menuitem", disabled: l.off, onclick: () => pick(l) },
          h("span", { class: "pm-icon", html: l.icon ? icon(l.icon) : "" }, l.face || null), h("span", { class: "pm-words" }, h("b", {}, l.label), l.hint ? h("small", {}, l.hint) : null),
          l.on ? h("span", { class: "pm-on", html: icon("check") }) : l.more ? h("span", { class: "pm-on", html: icon("next") }) : l.keys ? h("kbd", {}, l.keys) : null))));
      if (!shown.length) list.append(h("p", { class: "pm-none" }, "Nothing like that."));
      if (box && rows()[0]) rows()[0].classList.add("first");
    }
    const key = (e) => {
      if (!node.contains(e.target) && e.key !== "Escape") return;
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeMenu(); return; }
      const all = rows(), now = all.indexOf(document.activeElement);
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        if (e.target.closest(".when") || (e.target.matches("input, textarea") && e.target !== box)) return;
        e.preventDefault();
        const next = all[(now + (e.key === "ArrowDown" ? 1 : now < 0 ? 0 : -1) + all.length) % all.length];
        if (next) next.focus();
      } else if (e.key === "Enter" && e.target === box) { e.preventDefault(); if (all[0]) all[0].click(); }
    };
    if (box) box.addEventListener("input", draw);
    draw();
    document.body.append(shade, node);
    const size = Number(getComputedStyle(node).zoom) || 1;
    const r = at || anchor.getBoundingClientRect(), w = node.offsetWidth * size, tall = node.offsetHeight * size;
    const under = r.bottom + 6 + tall < innerHeight || r.top < tall;
    node.style.left = `${Math.max(8, Math.min(innerWidth - w - 8, r.left)) / size}px`;
    node.style.top = `${Math.max(8, under ? Math.min(r.bottom + 6, innerHeight - tall - 8) : r.top - tall - 6) / size}px`;
    open = { node, shade, key, after, from: at ? null : anchor, get had() { return this.held; }, held: null };
    node.addEventListener("focusin", (e) => { if (open && open.node === node) open.held = e.target; });
    document.addEventListener("keydown", key, true);
    const first = box || node.querySelector("input, textarea, .pm-row");
    if (first) { first.focus({ preventScroll: true }); open.held = first; }
    return node;
  }

  const swatches = (now, pick, none = "The page's colour") => h("div", { class: "pm-colours", role: "group", "aria-label": "Colour" },
    none ? h("button", { class: `pm-colour none${now ? "" : " on"}`, type: "button", title: none, "aria-label": none, onclick: () => pick("") }) : null,
    COLOURS.map((c) => h("button", { class: `pm-colour${now === c ? " on" : ""}`, type: "button", style: paint(c), title: c, "aria-label": c, "aria-pressed": String(now === c), onclick: () => pick(c) })),
    h("label", { class: `pm-colour own${now && now[0] === "#" ? " on" : ""}`, title: "A colour of your own", style: now && now[0] === "#" ? paint(now) : "" },
      h("input", { type: "color", value: now && now[0] === "#" ? now : "#3f8f6b", "aria-label": "A colour of your own", onchange: (e) => pick(e.target.value) })));

  const FACES = "🎯 goal target|✅ done todo check|📝 note write|📌 pin|⭐ star|🔥 streak fire|💡 idea|🚀 project launch|📅 calendar date|⏰ time alarm|📚 books read|📖 book|🎓 study school exam|🧠 brain learn|💼 work job|💻 computer code|🛠️ tools build|🏠 home house|🛒 shopping groceries|🍲 food meal cook|🥗 salad healthy|☕ coffee|🍿 film movie|🎬 film|🎵 music song|🎸 guitar|🎮 game|⚽ football sport|🏃 run sport|🏋️ gym fitness|🧘 meditate calm yoga|🚴 bike|🏊 swim|🚶 walk|😴 sleep|💧 water drink|💊 medicine pills|❤️ love heart health|🫶 thanks|👨‍👩‍👧 family|👶 baby|🐱 cat|🐶 dog|🌱 grow plant|🪴 plants garden|🌍 world|✈️ trip travel flight|🏖️ beach holiday|🏔️ mountain|🗺️ map|🚗 car|🚆 train|🏨 hotel|🎒 pack bag|💶 money euro budget|💰 savings money|💳 card pay|📈 chart growth|📊 chart numbers|🏦 bank|🎁 gift present|🎂 birthday cake|🎉 party|🎄 christmas|🌙 night ramadan|🕌 mosque prayer|📿 prayer|☀️ sun day|🌧️ rain weather|❄️ winter|🌸 spring flower|🍂 autumn|✨ new magic|🔮 future|📔 journal diary|🖊️ pen|📎 clip|🔗 link|🔒 private|🔑 key|📦 box parcel|🧾 bill receipt|🧹 clean|👕 clothes|💇 hair|🦷 dentist|📞 call phone|✉️ mail|💬 talk|🤝 meeting deal|👋 hello|💪 strong|🏆 win trophy|🥇 first medal|🚩 flag|⚠️ careful|❓ question|🎨 art paint|📷 photo|🧩 puzzle|🎲 dice game|🗂️ files|📄 page|🔔 bell remind".split("|").map((f) => { const at = f.indexOf(" "); return [f.slice(0, at), f.slice(at + 1)]; });
  function pickFace(anchor, now, done) {
    const grid = h("div", { class: "pm-faces" });
    const box = h("input", { class: "pm-find", type: "text", placeholder: "Search, or type any emoji", "aria-label": "Search an icon", maxlength: 16, autocomplete: "off" });
    const give = (face) => { closeMenu(); done(face); };
    const fill = () => {
      const typed = box.value.trim().toLowerCase();
      const own = typed && /\p{Extended_Pictographic}/u.test(typed) ? [[box.value.trim(), "yours"]] : [];
      grid.replaceChildren(...[...own, ...FACES.filter(([face, words]) => !typed || words.includes(typed) || face === typed)].map(([face, words]) =>
        h("button", { type: "button", class: face === now ? "on" : "", title: words, "aria-label": words, onclick: () => give(face) }, face)));
    };
    box.addEventListener("input", fill);
    box.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); const first = grid.querySelector("button"); if (first) first.click(); } });
    fill();
    menu(anchor, [h("div", {}, box, grid, now ? h("button", { class: "pm-row", type: "button", onclick: () => give("") }, h("span", { class: "pm-icon", html: icon("x") }), h("span", { class: "pm-words" }, h("b", {}, "No icon"))) : null)], { label: "Icon", wide: true });
    box.focus();
  }

  /* A day, and a time when you want to be reminded. `done("2027-01-05T10:00" | "")`. */
  function pickDay(anchor, now, done, { time = true, label = "Day", none = "No date" } = {}) {
    const field = When.field({ value: String(now || "").slice(0, 10), day: true, inline: true, label });
    const clock = h("input", { type: "time", class: "pm-time", value: String(now || "").slice(11, 16), "aria-label": "Time" });
    const ok = () => {
      if (field.wrong) return;
      const day = field.value;
      closeMenu();
      done(day ? day + (time && clock.value ? `T${clock.value}` : "") : "");
    };
    field.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.defaultPrevented) { e.preventDefault(); setTimeout(ok); } });
    menu(anchor, [h("div", { class: "pm-day" }, field,
      time ? h("label", { class: "pm-clock" }, h("span", {}, "At (Abdoh reminds you)"), clock) : null,
      h("div", { class: "pm-foot" }, now ? h("button", { class: "btn small ghost", type: "button", onclick: () => { closeMenu(); done(""); } }, none) : null, h("span", { class: "spacer" }), h("button", { class: "btn small primary", type: "button", onclick: ok }, "Set")))], { label, wide: true });
  }

  /* A few fields in one box: [{name, label, value, kind: text | long | number | day | choice, options}]. */
  function form(anchor, fields, done, { label = "", extra = [] } = {}) {
    const inputs = {};
    const ok = () => {
      if (Object.values(inputs).some((i) => i.wrong)) return;
      const values = Object.fromEntries(Object.entries(inputs).map(([name, i]) => [name, typeof i.value === "string" ? i.value.trim() : i.value]));
      closeMenu();
      done(values);
    };
    const rows = fields.map((f) => {
      const shared = { "aria-label": f.label, placeholder: f.placeholder || "" };
      const input = f.kind === "day" ? When.field({ value: String(f.value || "").slice(0, 10), day: true, label: f.label })
        : f.kind === "long" ? h("textarea", { rows: 3, ...shared }) : f.kind === "choice" ? h("select", shared, f.options.map(([value, said]) => h("option", { value }, said)))
          : h("input", { type: "text", inputmode: f.kind === "number" ? "decimal" : null, ...shared });
      if (f.kind !== "day") input.value = f.value ?? "";
      inputs[f.name] = input;
      if (f.kind !== "long") input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.defaultPrevented) { e.preventDefault(); setTimeout(ok); } });
      return h("div", { class: "pm-field" }, h("span", {}, f.label), input);
    });
    menu(anchor, [h("div", { class: "pm-form" }, rows, extra, h("div", { class: "pm-foot" }, h("span", { class: "spacer" }), h("button", { class: "btn small primary", type: "button", onclick: ok }, "Done")))], { label, wide: true });
  }

  /* ---------- dragging ---------- */

  /* `items()`: what it can go before; `zones()`: what holds them (also empty ones); `grid`: beside
     each other, so left and right count. `drop({before, zone})` once it's let go somewhere. */
  function drag(e, node, { items, zones, grid = false, drop, scroll }) {
    if (e.button) return;
    const handle = e.currentTarget, x0 = e.clientX, y0 = e.clientY;
    let ghost = null, mark = null, to = null, frame = 0, last = e;
    const look = () => {
      frame = 0;
      const { clientX: x, clientY: y } = last;
      ghost.style.transform = `translate(${x - x0}px, ${y - y0}px)`;
      if (scroll) { const r = scroll.getBoundingClientRect(); const edge = y < r.top + 60 ? y - r.top - 60 : y > r.bottom - 60 ? y - r.bottom + 60 : 0; if (edge) { scroll.scrollTop += edge / 4; frame = requestAnimationFrame(look); } }
      const under = document.elementFromPoint(x, y);
      const all = items().filter((i) => i !== node), zone = under && zones().find((z) => z.contains(under));
      const over = under && all.find((i) => i.contains(under));
      mark.hidden = !zone;
      to = null;
      if (!zone) return;
      const inside = all.filter((i) => zone.contains(i));
      let near = over;
      if (!near) near = inside.reduce((best, i) => { const r = i.getBoundingClientRect(), d = Math.hypot(Math.max(r.left - x, 0, x - r.right), Math.max(r.top - y, 0, y - r.bottom)); return !best || d < best[1] ? [i, d] : best; }, null)?.[0];
      if (!near) { const r = zone.getBoundingClientRect(); to = { zone, before: null }; Object.assign(mark.style, { left: `${r.left + 6}px`, top: `${r.top + 6}px`, width: `${r.width - 12}px`, height: "3px" }); return; }
      const r = near.getBoundingClientRect(), sideways = grid && r.width < zone.getBoundingClientRect().width * 0.8;
      const after = sideways ? x > r.left + r.width / 2 : y > r.top + r.height / 2;
      to = { zone, before: after ? inside[inside.indexOf(near) + 1] || null : near };
      Object.assign(mark.style, sideways ? { left: `${(after ? r.right + 4 : r.left - 7)}px`, top: `${r.top}px`, width: "3px", height: `${r.height}px` } : { left: `${r.left}px`, top: `${(after ? r.bottom + 1 : r.top - 4)}px`, width: `${r.width}px`, height: "3px" });
    };
    const moved = (m) => {
      if (!ghost) {
        if (Math.hypot(m.clientX - x0, m.clientY - y0) < 5) return;
        const r = node.getBoundingClientRect();
        ghost = node.cloneNode(true);
        ghost.querySelectorAll("iframe").forEach((f) => f.remove());
        ghost.classList.add("pv-ghost");
        ghost.style.cssText += `;position:fixed;left:${r.left}px;top:${r.top}px;width:${r.width}px;max-height:${Math.min(r.height, 320)}px;zoom:1`;
        mark = h("div", { class: "pv-mark" });
        const layer = node.closest(".pv, .pg-layer") || document.body;
        layer.append(ghost, mark);
        node.classList.add("pv-lifted");
        document.body.classList.add("pv-dragging");
      }
      m.preventDefault();
      last = m;
      if (!frame) frame = requestAnimationFrame(look);
    };
    const end = (let_go) => {
      removeEventListener("pointermove", moved);
      removeEventListener("pointerup", up);
      removeEventListener("pointercancel", off);
      removeEventListener("keydown", esc, true);
      cancelAnimationFrame(frame);
      if (!ghost) return;
      if (let_go && frame) look();
      cancelAnimationFrame(frame);
      ghost.remove(); mark.remove();
      node.classList.remove("pv-lifted");
      document.body.classList.remove("pv-dragging");
      const swallow = (c) => { c.preventDefault(); c.stopPropagation(); };  // letting go is no click
      addEventListener("click", swallow, { capture: true });
      setTimeout(() => removeEventListener("click", swallow, { capture: true }), 60);
      if (let_go && to && to.before !== node) drop(to);
    };
    const up = () => end(true), off = () => end(false);
    const esc = (k) => { if (k.key === "Escape") { k.preventDefault(); k.stopPropagation(); off(); } };
    addEventListener("pointermove", moved, { passive: false });
    addEventListener("pointerup", up);
    addEventListener("pointercancel", off);
    addEventListener("keydown", esc, true);
    if (e.pointerType === "touch" && handle.setPointerCapture) { try { handle.setPointerCapture(e.pointerId); } catch (_) { /* it was lifted already */ } }
  }

  /* A little joy: everything on a list is done, a goal is reached. */
  function cheer(node) {
    if (still() || !node.isConnected) return;
    const r = node.getBoundingClientRect(), layer = h("div", { class: "pv-cheer", "aria-hidden": "true" });
    for (let n = 0; n < 26; n += 1) {
      const bit = h("i", { style: `--n:${n % 4};left:${r.left + r.width * (0.2 + 0.6 * Math.random())}px;top:${r.top + Math.min(r.height, 80) / 2}px` });
      layer.append(bit);
      bit.animate([{ transform: "translate(0,0) rotate(0)", opacity: 1 }, { transform: `translate(${(Math.random() - 0.5) * 320}px, ${-60 - Math.random() * 150}px) rotate(${Math.random() * 500}deg)`, opacity: 1, offset: 0.45, easing: "ease-in" },
        { transform: `translate(${(Math.random() - 0.5) * 420}px, ${120 + Math.random() * 160}px) rotate(${Math.random() * 900}deg)`, opacity: 0 }], { duration: 1300 + Math.random() * 500, easing: "cubic-bezier(.2,.8,.4,1)", fill: "forwards" });
    }
    (node.closest(".pv") || document.body).append(layer);
    setTimeout(() => layer.remove(), 1900);
  }

  const pictures = new Map();  // a file's name -> a promise of its data: URL (one that fails is asked again)
  function picture(call, name) {
    if (!pictures.has(name)) {
      const got = call("picture", name).then((r) => { if (!r || !r.ok) throw new Error((r && r.error) || "That picture didn't load."); return r.src; });
      pictures.set(name, got);
      got.catch(() => pictures.delete(name));
      if (pictures.size > 60) pictures.delete(pictures.keys().next().value);
    }
    return pictures.get(name);
  }

  return { h, icon, button, move, menu, closeMenu, menuOpen: () => Boolean(open), form, pickDay, pickFace, swatches, paint, drag, cheer, picture, still, COLOURS, COVERS };
})();
