/* What each kind of part of a page looks like, and what a click in it does (the page around them:
   pageview.js). KINDS: {icon, label, line: what it's for, also: more words it's found by, bare: no
   title over it, turns: what it can become, menu(block, V, anchor): its own lines in the menu,
   draw(block, V) -> nodes, or {nodes, tools, gone}}. V: the open page (`act`, `edit`...). */
"use strict";

const PageParts = (() => {
  const B = PageBook, { h, icon, button } = PageKit, K = PageKit;
  const MANY = 120;  // rows drawn at once; the rest with a click

  const words = (text, V) => {  // **bold**, links, and [[another page]]
    const plain = (s) => {
      const bits = String(s).split(/(\[\[[^\]\n]{1,120}\]\])/);
      if (bits.length < 2) return s;
      return h("span", {}, bits.map((b) => (b.startsWith("[[") ? h("a", { href: "#", class: "pp-to", onclick: (e) => { e.preventDefault(); e.stopPropagation(); V.env.goTo(b.slice(2, -2)); } }, b.slice(2, -2)) : b)));
    };
    const link = (to, label) => (/^(https?:\/\/|mailto:)/i.test(to) ? h("a", { href: to, onclick: (e) => { e.preventDefault(); e.stopPropagation(); V.env.link(to); } }, label) : h("span", {}, label));
    return { plain, link };
  };
  const line = (V) => (text) => AbdohMarkdown.inline(text, words(text, V));
  const article = (text, V) => h("div", { class: "pp-words" }, AbdohMarkdown.render(AbdohMarkdown.parse(text), words(text, V)));

  /* Longer words: shown as they're meant, edited as they're written. */
  function prose(block, V, { item = null, placeholder = "Write something…", value = (item || block).text || "" } = {}) {
    const op = (text) => (item ? { op: "item.set", block: block.id, item: item.id, set: { text } } : { op: "set", block: block.id, set: { text } });
    const key = [block.id, item ? item.id : "", "text"].join("/");
    const shown = h("div", { class: `pp-prose${value ? "" : " nothing"}`, tabindex: V.draft ? null : 0, role: V.draft ? null : "button", "aria-label": value ? "Edit this text" : placeholder, "data-f": key }, value ? article(value, V) : h("p", { class: "pp-hint" }, placeholder));
    if (V.draft) return shown;
    const write = () => {
      const area = h("textarea", { class: "pp-area", "aria-label": placeholder, placeholder, "data-f": key });
      area.value = value;
      const fit = () => { area.style.height = "auto"; area.style.height = `${area.scrollHeight + 2}px`; };
      area.addEventListener("input", () => {
        value = area.value;
        fit();
        if (!item && block.type === "text" && value === "/") { area.value = value = ""; V.later(key, op("")); V.addMenu(area, block.id); return; }
        V.later(key, op(value));
      });
      area.addEventListener("keydown", (e) => {
        if (e.key === "Escape" || (e.key === "Enter" && (e.ctrlKey || e.metaKey))) { e.preventDefault(); e.stopPropagation(); area.blur(); }
        else if (e.key === "Backspace" && !value && !item && block.type === "text") { e.preventDefault(); V.act({ op: "remove", block: block.id }); }
        else if (e.key === "Tab" && !e.shiftKey) { e.preventDefault(); document.execCommand("insertText", false, "  "); }
      });
      area.addEventListener("blur", () => {
        V.flush();
        if (!area.isConnected) return;
        shown.classList.toggle("nothing", !value.trim());
        shown.replaceChildren(value.trim() ? article(value, V) : h("p", { class: "pp-hint" }, placeholder));
        area.replaceWith(shown);
        V.redraw();  // what came from somewhere else while you wrote
      });
      shown.replaceWith(area);
      area.focus({ preventScroll: true });
      fit();
      area.setSelectionRange(value.length, value.length);
    };
    shown.addEventListener("click", (e) => { if (!e.target.closest("a") && !String(getSelection())) write(); });
    shown.addEventListener("keydown", (e) => { if (e.target === shown && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); write(); } });
    return shown;
  }

  /* ---------- rows of things: what they share ---------- */

  const itemOp = (block, item) => (set) => ({ op: "item.set", block: block.id, item: item.id, set });
  const at = (block, item, key = "text") => [block.id, item.id, key].join("/");

  function addItem(block, V, more = {}, where = {}) {
    const item = { id: B.newId(), ...more };
    V.act({ op: "item.add", block: block.id, item, ...where }, { focus: at(block, item) });
    return item;
  }
  function removeItem(block, item, V, said = "") {
    const items = block.items, n = items.indexOf(B.itemOf(block, item.id)), before = items[n - 1] || items[n + 1];
    V.act({ op: "item.remove", block: block.id, item: item.id }, { focus: before && !said ? at(block, before) : null });
    if (said) V.canUndo(said);
  }
  const addLine = (label, V, onclick) => (V.draft ? null : h("button", { class: "pp-add", type: "button", onclick }, h("span", { html: icon("plus") }), label));
  /* The words of a row, edited in place: Enter makes the next one, Backspace in an empty one takes it away. */
  function rowText(block, item, V, { placeholder = "", next = {}, cls = "pp-text", smart = null, tab = null, lines = null } = {}) {
    return V.edit({ cls, key: "text", block: block.id, item: item.id, value: item.text || "", placeholder, op: (text) => itemOp(block, item)({ text }), show: line(V), smart, tab,
      enter: ([first, rest], start) => {
        if (start) { addItem(block, V, next, { before: item.id }); return; }
        if (!first && !rest) return;
        const made = { id: B.newId(), ...next, ...(rest ? { text: rest } : {}) };
        const clever = !rest && smart ? smart(first) : null;
        V.act([...(rest ? [itemOp(block, item)({ text: first })] : clever || []), { op: "item.add", block: block.id, item: made, after: item.id }], { focus: { key: at(block, made), at: 0 } });
      },
      gone: () => removeItem(block, item, V),
      lines: lines || ((list) => { const [first, ...rest] = list; V.act([itemOp(block, item)({ text: [item.text, first].filter(Boolean).join(" ") }), ...rest.reverse().map((text) => ({ op: "item.add", block: block.id, item: { id: B.newId(), ...next, text }, after: item.id }))]); }) });
  }
  const rowGrip = (block, item, V, open, sorted = false) => (V.draft ? null : button("pp-grip", "grip", "Move it, or its menu", open, sorted ? {} : {
    onpointerdown: (e) => {
      const row = e.currentTarget.closest("[data-i]"), lists = () => [...V.node.querySelectorAll(`.pb-${block.type} [data-list]`)].filter((l) => l.dataset.kind === row.parentElement.dataset.kind && (block.type !== "table" || l.dataset.list === block.id));  // a row fits only its own columns
      K.drag(e, row, { items: () => lists().flatMap((l) => [...l.children].filter((c) => c.dataset.i)), zones: lists, scroll: V.scroll, drop: ({ before, zone }) => {
        const to = zone.dataset.list;
        V.act({ op: "item.move", block: block.id, item: item.id, before: before ? before.dataset.i : null, ...(to !== block.id ? { to } : {}) });
      } });
    } }));
  /* Only so many rows at first. */
  function some(list, draw, V, block, unit = "more") {
    V.view = V.view || {};
    const all = V.view[block.id] || list.length <= MANY;
    const nodes = (all ? list : list.slice(0, MANY)).map(draw);
    if (!all) nodes.push(h("button", { class: "pp-rest", type: "button", onclick: () => { V.view[block.id] = true; V.redraw(); } }, `Show ${list.length - MANY} ${unit}`));
    return nodes;
  }
  const noteMark = (item) => (item.note ? h("p", { class: "pp-note" }, item.note) : null);
  const steps = (thing, V, anchor, block, items) => { const n = items.indexOf(thing); return [
    { icon: "up", label: "Move up", off: n <= 0, run: () => V.act({ op: "item.move", block: block.id, item: thing.id, before: items[n - 1].id }, { focus: at(block, thing) }) },
    { icon: "fold", label: "Move down", off: n < 0 || n >= items.length - 1, run: () => V.act({ op: "item.move", block: block.id, item: thing.id, before: (items[n + 2] || {}).id || null }, { focus: at(block, thing) }) }]; };

  /* ---------- to-dos and lists ---------- */

  const REPEATS = { daily: "every day", weekdays: "every weekday", weekly: "every week", monthly: "every month", yearly: "every year" };
  const PRIOS = { high: "Important", medium: "Medium", low: "When there's time" };

  function dueChip(item, block, V) {
    if (!item.due) return null;
    const now = B.today(), day = item.due.slice(0, 10);
    return h("button", { class: `pp-chip due${item.done ? "" : day < now ? " late" : day === now ? " today" : ""}`, type: "button", title: B.sayDay(item.due, { long: true }), disabled: V.draft,
      onclick: (e) => K.pickDay(e.currentTarget, item.due, (due) => V.act(itemOp(block, item)({ due }))) }, B.sayDay(item.due), item.repeat ? h("span", { class: "pp-mini", html: icon("repeat"), title: REPEATS[item.repeat] }) : null);
  }
  function tick(block, item, V, node) {
    const done = !item.done, others = block.items.filter((i) => i !== item);
    V.act(itemOp(block, item)({ done }));
    if (done && others.length > 1 && others.every((i) => i.done)) K.cheer(V.part(block.id) || node);
  }
  function listMenu(block, item, V, anchor) {
    const set = (changes) => () => V.act(itemOp(block, item)(changes));
    K.menu(anchor, [
      block.style ? undefined : { icon: "day", label: item.due ? B.sayDay(item.due) : "When", hint: "With a time, Abdoh reminds you", run: () => K.pickDay(anchor, item.due, (due) => V.act(itemOp(block, item)({ due }))) },
      block.style ? undefined : { icon: "flag", label: "How important", more: () => [["", "Normal"], ...Object.entries(PRIOS)].map(([prio, label]) => ({ label, on: (item.prio || "") === prio, run: set({ prio }) })) },
      block.style ? undefined : { icon: "repeat", label: "Again", hint: item.repeat ? REPEATS[item.repeat] : "Comes back by itself", more: () => [["", "Only once"], ...Object.entries(REPEATS)].map(([repeat, label]) => ({ label: label[0].toUpperCase() + label.slice(1), on: (item.repeat || "") === repeat, run: set({ repeat }) })) },
      { icon: "note", label: item.note ? "Its note" : "A note", run: () => K.form(anchor, [{ name: "note", label: "Note", value: item.note, kind: "long" }], ({ note }) => V.act(itemOp(block, item)({ note })), { label: "Note" }) },
      null, ...(block.sort ? [] : steps(item, V, anchor, block, block.items)),
      { icon: "trash", label: "Delete", danger: true, run: () => removeItem(block, item, V, `“${item.text || "It"}” deleted.`) },
    ].filter((l) => l !== undefined), { label: item.text || "This one" });
  }
  function drawList(block, V) {
    const plain = Boolean(block.style), all = B.sorted(block), shown = block.hide_done ? all.filter((i) => !i.done) : all;
    const done = block.items.filter((i) => i.done).length, hidden = all.length - shown.length;
    const smart = (item) => (text) => {
      if (plain) return null;
      const { text: clean, ...found } = B.typed(text, typeof When !== "undefined" ? When.read : null);
      return Object.keys(found).length ? [itemOp(block, item)({ text: clean, ...found })] : null;
    };
    let count = 0;
    const row = (item) => {
      const one = h("li", { class: `pp-row${item.done ? " done" : ""}${item.prio ? ` ${item.prio}` : ""}`, "data-i": item.id, style: item.indent ? `--in:${item.indent}` : "" },
        rowGrip(block, item, V, (e) => listMenu(block, item, V, e.currentTarget), Boolean(block.sort)),
        plain ? h("span", { class: "pp-dot", "aria-hidden": "true" }, block.style === "numbers" ? `${(count += 1)}.` : "•")
          : h("button", { class: `pp-tick${item.done ? " on" : ""}`, type: "button", role: "checkbox", "aria-checked": String(Boolean(item.done)), "aria-label": item.text || "Done", "data-f": at(block, item, "done"), disabled: V.draft, html: icon("check"), onclick: () => tick(block, item, V, one) }),
        h("div", { class: "pp-main" }, rowText(block, item, V, { placeholder: plain ? "" : "What needs doing? “!high @tomorrow 9” works too", next: item.indent ? { indent: item.indent } : {}, smart: smart(item),
          tab: (by) => { const indent = Math.max(0, Math.min(3, (item.indent || 0) + by)); if (indent === (item.indent || 0)) return by > 0; V.act(itemOp(block, item)({ indent }), { focus: at(block, item) }); return true; } }), noteMark(item)),
        plain ? null : dueChip(item, block, V));
      return one;
    };
    const tools = plain || !block.items.length ? [] : [h("span", { class: "pp-count" }, `${done} of ${block.items.length}`)];
    return { tools, nodes: [
      plain || block.items.length < 2 ? null : h("div", { class: "pp-far", role: "progressbar", "aria-valuenow": Math.round(100 * done / block.items.length), "aria-valuemin": 0, "aria-valuemax": 100, "aria-label": "Done" }, h("i", { style: `width:${100 * done / block.items.length}%` })),
      h("ul", { class: "pp-rows", "data-list": block.id, "data-kind": plain ? "plain" : "todo" }, some(shown, row, V, block)),
      hidden ? h("button", { class: "pp-rest", type: "button", onclick: () => V.act({ op: "set", block: block.id, set: { hide_done: false } }) }, `${hidden} done, hidden`) : null,
      addLine(plain ? "Add" : "Add a to-do", V, () => addItem(block, V)),
    ] };
  }

  /* ---------- goals ---------- */

  const ring = (far, size = 74) => { const r = size / 2 - 5, round = 2 * Math.PI * r; return `<svg viewBox="0 0 ${size} ${size}" aria-hidden="true"><circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="var(--pc-soft)" stroke-width="7"/><circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="var(--pc)" stroke-width="7" stroke-linecap="round" stroke-dasharray="${round}" stroke-dashoffset="${round * (1 - (far || 0))}" transform="rotate(-90 ${size / 2} ${size / 2})" ${far ? "" : 'opacity="0"'}/></svg>`; };
  function paceWords(goal) {
    const far = B.share(goal), should = B.pace(goal);
    if (far === 1) return ["Reached", "good"];
    if (should == null || goal.by < B.today()) return goal.by && goal.by < B.today() ? ["Its day has passed", "late"] : ["", ""];
    const span = goal.target - (goal.start || 0), off = Math.round((far - should) * Math.abs(span) * 10) / 10;
    const apart = `${B.sayNumber(Math.abs(Math.abs(off) >= 10 ? Math.round(off) : off))} ${goal.unit || ""}`.trim();
    return far >= should - 0.02 ? [off > 0 && far - should > 0.05 ? `${apart} ahead` : "On track", "good"] : [`${apart} behind`, "late"];
  }
  function goalMenu(block, goal, V, anchor) {
    K.menu(anchor, [
      { icon: "target", label: "Change it", run: () => goalForm(block, goal, V, anchor) },
      { icon: "check", label: "Reached", off: B.share(goal) === 1, run: () => V.act(itemOp(block, goal)(goal.target == null ? { target: 1, now: 1 } : { now: goal.target })) },
      K.swatches(goal.colour, (colour) => { K.closeMenu(); V.act(itemOp(block, goal)({ colour })); }, "The part's colour"),
      null, ...steps(goal, V, anchor, block, block.items),
      { icon: "trash", label: "Delete", danger: true, run: () => removeItem(block, goal, V, `“${goal.text || "The goal"}” deleted.`) },
    ], { label: goal.text || "This goal" });
  }
  function goalForm(block, goal, V, anchor) {
    K.form(anchor, [{ name: "target", label: "How much", value: goal.target, kind: "number", placeholder: "24" }, { name: "unit", label: "Of what", value: goal.unit, placeholder: "books" }, { name: "now", label: "So far", value: goal.now || 0, kind: "number" },
      { name: "start", label: "Started at", value: goal.start, kind: "number", placeholder: "0" }, { name: "by", label: "Until", value: goal.by, kind: "day" }, { name: "note", label: "Note", value: goal.note, kind: "long" }], (v) => V.act(itemOp(block, goal)(v)), { label: "The goal" });
  }
  function drawGoals(block, V) {
    const rings = block.style === "rings";
    const count = (goal, by, node) => {
      const before = B.share(goal);
      V.act({ op: "item.step", block: block.id, item: goal.id, by });
      if (before !== 1 && B.share(B.itemOf(B.blockOf(V.page, block.id), goal.id)) === 1) K.cheer(V.part(block.id) || node);
    };
    const row = (goal) => {
      const far = B.share(goal), should = B.pace(goal), [said, mood] = paceWords(goal), by = goal.target != null && goal.target < (goal.start || 0) ? -1 : 1;
      const now = V.edit({ tag: "b", cls: "pp-now", key: "now", block: block.id, item: goal.id, value: B.sayNumber(goal.now || 0), label: "So far", mode: "decimal", op: (text) => itemOp(block, goal)({ now: B.number(text) ?? 0 }) });
      const numbers = goal.target == null ? h("button", { class: "pp-chip", type: "button", disabled: V.draft, onclick: (e) => goalForm(block, goal, V, e.currentTarget) }, "How much?")
        : h("span", { class: "pp-goal-now" }, now, h("span", {}, ` / ${B.sayNumber(goal.target)} ${goal.unit || ""}`));
      const keys = V.draft || goal.target == null ? null : h("span", { class: "pp-keys" }, button("pp-key", "minus", "One less", () => count(goal, -by, node)), button("pp-key main", "plus", by > 0 ? "One more" : "One further", () => count(goal, by, node)));
      const until = goal.by ? h("button", { class: "pp-chip due", type: "button", disabled: V.draft, onclick: (e) => K.pickDay(e.currentTarget, goal.by, (day) => V.act(itemOp(block, goal)({ by: day })), { time: false }) }, `by ${B.sayDay(goal.by)}`) : null;
      const node = h("li", { class: `pp-goal${far === 1 ? " reached" : ""}`, "data-i": goal.id, style: K.paint(goal.colour) }, rowGrip(block, goal, V, (e) => goalMenu(block, goal, V, e.currentTarget)),
        rings ? h("div", { class: "pp-ring", html: ring(far) }, h("span", {}, far == null ? "–" : `${Math.round(far * 100)}%`)) : null,
        h("div", { class: "pp-goal-in" }, h("div", { class: "pp-goal-top" }, rowText(block, goal, V, { placeholder: "A goal" }), numbers, keys),
          rings ? null : h("div", { class: "pp-bar", role: "progressbar", "aria-label": goal.text || "Goal", "aria-valuenow": Math.round((far || 0) * 100), "aria-valuemin": 0, "aria-valuemax": 100 }, h("i", { style: `width:${(far || 0) * 100}%` }), should != null && far !== 1 ? h("em", { style: `left:${should * 100}%`, title: "Where it should be today" }) : null),
          h("div", { class: "pp-goal-foot" }, until, said ? h("span", { class: `pp-pace ${mood}` }, said) : null, noteMark(goal))));
      return node;
    };
    return { nodes: [h("ul", { class: `pp-goals${rings ? " rings" : ""}`, "data-list": block.id, "data-kind": "goals" }, block.items.map(row)), addLine("Add a goal", V, () => addItem(block, V))] };
  }

  /* ---------- habits ---------- */

  const LETTERS = Array.from({ length: 7 }, (_, n) => new Date(2024, 0, 1 + n).toLocaleDateString(undefined, { weekday: "short" }));  // Monday first
  function habitMenu(block, habit, V, anchor) {
    K.menu(anchor, [
      { icon: "flag", label: "Icon", run: () => K.pickFace(anchor, habit.icon, (face) => V.act(itemOp(block, habit)({ icon: face }))) },
      { icon: "target", label: "How often", more: () => [7, 6, 5, 4, 3, 2, 1].map((goal) => ({ label: goal === 7 ? "Every day" : `${goal} ${goal === 1 ? "time" : "times"} a week`, on: (habit.goal || 7) === goal, run: () => V.act(itemOp(block, habit)({ goal })) })) },
      K.swatches(habit.colour, (colour) => { K.closeMenu(); V.act(itemOp(block, habit)({ colour })); }, "The part's colour"),
      null, ...steps(habit, V, anchor, block, block.items),
      { icon: "trash", label: "Delete", danger: true, run: () => removeItem(block, habit, V, `“${habit.text || "The habit"}” deleted.`) },
    ], { label: habit.text || "This habit" });
  }
  function drawHabits(block, V) {
    V.view = V.view || {};
    const now = B.today(), today = B.dayOf(now), view = block.view || "week", key = `${block.id}/month`;
    const day = (habit, d, cls = "", text = "") => {
      const is = B.iso(d), on = (habit.days || []).includes(is), later = is > now;
      return h("button", { class: `pp-day ${cls}${on ? " on" : ""}${is === now ? " today" : ""}`, type: "button", disabled: later || V.draft, "aria-pressed": String(on), "data-f": [block.id, habit.id, is].join("/"), title: B.sayDay(is, { long: true }), "aria-label": `${habit.text || "Habit"}, ${B.sayDay(is, { long: true })}`,
        onclick: () => V.act({ op: "mark", block: block.id, item: habit.id, day: is, on: !on }) }, text);
    };
    const month = V.view[key] || new Date(today.getFullYear(), today.getMonth(), 1);
    const body = (habit) => {
      if (view === "week") { const from = B.addDays(today, -6); return h("div", { class: "pp-week" }, Array.from({ length: 7 }, (_, n) => { const d = B.addDays(from, n); return h("span", {}, h("small", {}, LETTERS[(d.getDay() + 6) % 7].slice(0, 2)), day(habit, d, "big")); })); }
      if (view === "month") { const lead = (month.getDay() + 6) % 7, count = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate(); return h("div", { class: "pp-month" }, Array.from({ length: lead }, () => h("i")), Array.from({ length: count }, (_, n) => day(habit, B.addDays(month, n), "", String(n + 1)))); }
      const from = B.addDays(B.monday(today), -52 * 7), have = new Set(habit.days || []);
      const cells = Array.from({ length: 53 * 7 }, (_, n) => B.addDays(from, n)).map((d) => { const is = B.iso(d); return is > now ? h("i", { class: "off" }) : h("i", { class: have.has(is) ? "on" : "", "data-day": is, title: B.sayDay(is, { long: true }) }); });
      return h("div", { class: "pp-year", role: "img", "aria-label": `${habit.text || "Habit"}: ${have.size} days in all`, onclick: (e) => { const is = e.target.dataset.day; if (is && !V.draft) V.act({ op: "mark", block: block.id, item: habit.id, day: is, on: !have.has(is) }); } }, cells);
    };
    const row = (habit) => {
      const run = B.streak(habit), goal = habit.goal || 7, this_week = B.week(habit), best = B.longest(habit);
      return h("li", { class: `pp-habit ${view}`, "data-i": habit.id, style: K.paint(habit.colour) }, rowGrip(block, habit, V, (e) => habitMenu(block, habit, V, e.currentTarget)),
        h("div", { class: "pp-habit-what" }, h("button", { class: "pp-habit-face", type: "button", "aria-label": "Its icon", disabled: V.draft, onclick: (e) => K.pickFace(e.currentTarget, habit.icon, (face) => V.act(itemOp(block, habit)({ icon: face }))) }, habit.icon || "•"),
          h("div", {}, rowText(block, habit, V, { placeholder: "A habit" }), h("small", { class: this_week >= goal ? "good" : "" }, `${this_week} of ${goal} this week`, run > 1 ? h("span", { class: "pp-run", title: `Longest: ${best} days` }, h("span", { html: icon("flame") }), `${run} days in a row`) : null))), body(habit));
    };
    const go = (by) => () => { V.view[key] = new Date(month.getFullYear(), month.getMonth() + by, 1); V.redraw(); };
    const tools = view === "month" && !V.draft ? [button("pp-key", "back", "The month before", go(-1)), h("span", { class: "pp-count" }, month.toLocaleDateString(undefined, { month: "long", year: "numeric" })), button("pp-key", "next", "The month after", go(1))] : [];
    return { tools, nodes: [h("ul", { class: "pp-habits", "data-list": block.id, "data-kind": "habits" }, block.items.map(row)), addLine("Add a habit", V, () => addItem(block, V))] };
  }

  /* ---------- tables ---------- */

  const CELLS = { text: "Words", number: "Number", check: "Tick", date: "Date", choice: "Choice", link: "Link" };
  const TOTALS = { "": "None", sum: "Sum", average: "Average", count: "How many", min: "Smallest", max: "Biggest" };
  const hue = (text) => { let n = 0; for (const c of String(text)) n = (n * 31 + c.codePointAt(0)) % 997; return K.COLOURS[n % 8]; };  // a choice has its colour
  function cell(block, item, column, V) {
    const value = (item.cells || {})[column.id], set = (v) => ({ op: "item.set", block: block.id, item: item.id, set: { cells: { [column.id]: v } } });
    const key = `c-${column.id}`, where = at(block, item, key), kind = column.kind || "text";
    if (kind === "check") return h("button", { class: `pp-tick${value ? " on" : ""}`, type: "button", role: "checkbox", "aria-checked": String(Boolean(value)), "aria-label": column.name, "data-f": where, disabled: V.draft, html: icon("check"), onclick: () => V.act(set(!value)) });
    if (kind === "date") return h("button", { class: `pp-cell-date${value ? "" : " nothing"}`, type: "button", "data-f": where, disabled: V.draft, "aria-label": `${column.name}: ${value ? B.sayDay(value) : "no date"}`, onclick: (e) => K.pickDay(e.currentTarget, value, (d) => V.act(set(d)), { time: false, label: column.name }) }, value ? B.sayDay(value) : "–");
    if (kind === "choice") {
      const pick = (e) => K.menu(e.currentTarget, [...(column.choices || []).map((c) => ({ label: c, face: h("i", { class: "pp-choice-dot", style: K.paint(hue(c)) }), on: c === value, run: () => V.act(set(c)) })), value ? { icon: "x", label: "Nothing", run: () => V.act(set(null)) } : undefined,
        { icon: "plus", label: "Another choice", run: () => K.form(V.node.querySelector(`[data-f="${CSS.escape(where)}"]`), [{ name: "name", label: "Choice" }], ({ name }) => { if (name) V.act([{ op: "column.set", block: block.id, column: column.id, set: { choices: [...new Set([...(column.choices || []), name])] } }, set(name)]); }, { label: "A choice" }) }].filter(Boolean), { label: column.name });
      return h("button", { class: `pp-pill${value ? "" : " nothing"}`, type: "button", style: value ? K.paint(hue(value)) : "", "data-f": where, disabled: V.draft, "aria-label": `${column.name}: ${value || "nothing"}`, onclick: pick }, value || "–");
    }
    const number = kind === "number", href = kind === "link" && value ? (/^[a-z]+:/i.test(value) ? value : `https://${value}`) : "";
    return V.edit({ cls: `pp-cell${number ? " number" : ""}`, key, block: block.id, item: item.id, value: number ? B.sayNumber(value) : value || "", label: column.name, mode: number ? "decimal" : null,
      op: (text) => set(number ? B.number(text) : text), show: (text) => (number && text && column.unit ? h("span", {}, text, h("small", {}, ` ${column.unit}`)) : href ? h("a", { href, onclick: (e) => { e.preventDefault(); e.stopPropagation(); V.env.link(href); } }, text.replace(/^https?:\/\/(www\.)?/, "")) : line(V)(text)),
      enter: () => { const all = B.sorted(block), next = all[all.findIndex((i) => i.id === item.id) + 1]; if (next) V.focusOn(at(block, next, key)); else { const made = { id: B.newId(), cells: {} }; V.act({ op: "item.add", block: block.id, item: made }, { focus: at(block, made, key) }); } } });
  }
  function columnMenu(block, column, V, anchor) {
    const set = (changes) => () => V.act({ op: "column.set", block: block.id, column: column.id, set: changes });
    const all = block.columns, n = all.indexOf(column), sort = block.sort && block.sort.column === column.id ? block.sort : null;
    const sortBy = (value) => () => V.act({ op: "set", block: block.id, set: { sort: value } });
    K.menu(anchor, [
      { icon: "sort", label: "Sort: smallest first", on: Boolean(sort && !sort.down), run: sortBy(sort && !sort.down ? null : { column: column.id, down: false }) },
      { icon: "sort", label: "Sort: biggest first", on: Boolean(sort && sort.down), run: sortBy(sort && sort.down ? null : { column: column.id, down: true }) },
      null,
      { icon: "turn", label: "What's in it", hint: CELLS[column.kind || "text"], more: () => Object.entries(CELLS).map(([kind, label]) => ({ label, on: (column.kind || "text") === kind, run: set({ kind }) })) },
      column.kind === "number" ? { icon: "hash", label: "Unit", hint: column.unit || "€, kg, km…", run: () => K.form(anchor, [{ name: "unit", label: "Unit", value: column.unit }], (v) => set(v)(), { label: "Unit" }) } : undefined,
      column.kind === "number" || column.kind === "check" || !column.kind ? { icon: "chart", label: "Under it", hint: TOTALS[column.total || ""], more: () => Object.entries(TOTALS).filter(([t]) => column.kind === "number" || !t || t === "count").map(([total, label]) => ({ label, on: (column.total || "") === total, run: set({ total }) })) } : undefined,
      column.kind === "choice" ? { icon: "list", label: "The choices", run: () => K.form(anchor, [{ name: "choices", label: "One on each line", value: (column.choices || []).join("\n"), kind: "long" }], ({ choices }) => set({ choices: choices.split("\n").map((c) => c.trim()).filter(Boolean) })(), { label: "Choices" }) } : undefined,
      null,
      { icon: "back", label: "Move left", off: n === 0, run: () => V.act({ op: "column.move", block: block.id, column: column.id, before: all[n - 1].id }) },
      { icon: "next", label: "Move right", off: n === all.length - 1, run: () => V.act({ op: "column.move", block: block.id, column: column.id, before: (all[n + 2] || {}).id || null }) },
      { icon: "trash", label: "Delete the column", danger: true, off: all.length < 2, run: () => { V.act({ op: "column.remove", block: block.id, column: column.id }); V.canUndo(`“${column.name}” deleted.`); } },
    ].filter((l) => l !== undefined), { label: column.name });
  }
  function drawTable(block, V) {
    const rows = B.sorted(block), totals = block.columns.some((c) => c.total);
    const name = (c) => V.edit({ tag: "span", key: `n-${c.id}`, block: block.id, value: c.name, label: "The column's name", op: (text) => ({ op: "column.set", block: block.id, column: c.id, set: { name: text } }) });
    const row = (item) => h("tr", { "data-i": item.id }, V.draft ? null : h("td", { class: "pp-td-grip" }, rowGrip(block, item, V, (e) => { const copy = { ...structuredClone(item), id: B.newId() }; K.menu(e.currentTarget, [{ icon: "plus", label: "A row under it", run: () => V.act({ op: "item.add", block: block.id, item: { id: B.newId(), cells: {} }, after: item.id }) }, { icon: "copy", label: "Duplicate", run: () => V.act({ op: "item.add", block: block.id, item: copy, after: item.id }) }, ...(block.sort ? [] : steps(item, V, null, block, block.items)), { icon: "trash", label: "Delete the row", danger: true, run: () => removeItem(block, item, V, "Row deleted.") }], { label: "This row" }); }, Boolean(block.sort))),
      block.columns.map((c) => h("td", { class: c.kind || "text" }, cell(block, item, c, V))), V.draft ? null : h("td"));
    const shown = some(rows, row, V, block, "more rows"), rest = shown.length && shown[shown.length - 1].matches("button") ? shown.pop() : null;
    const addColumn = V.draft ? null : h("th", { class: "pp-th-add" }, button("pp-key", "plus", "Add a column", (e) => K.form(e.currentTarget, [{ name: "name", label: "Name" }, { name: "kind", label: "What's in it", kind: "choice", options: Object.entries(CELLS), value: "text" }], ({ name: n, kind }) => V.act({ op: "column.add", block: block.id, column: { id: B.newId("c"), name: n || "Column", ...(kind === "text" ? {} : { kind }) } }), { label: "A column" })));
    return { nodes: [h("div", { class: "pp-table" }, h("table", {},
      h("thead", {}, h("tr", {}, V.draft ? null : h("th", { class: "pp-td-grip" }), block.columns.map((c) => h("th", { class: c.kind || "text", "aria-sort": block.sort && block.sort.column === c.id ? (block.sort.down ? "descending" : "ascending") : null }, h("div", {}, name(c), V.draft ? null : button("pp-column", "fold", `The column ${c.name}`, (e) => columnMenu(block, c, V, e.currentTarget))))), addColumn)),
      h("tbody", { "data-list": block.id, "data-kind": "table" }, shown),
      totals ? h("tfoot", {}, h("tr", {}, V.draft ? null : h("td", { class: "pp-td-grip" }), block.columns.map((c) => { const sum = c.total ? B.total(block, c) : null; return h("td", { class: c.kind || "text" }, c.total ? h("span", { title: TOTALS[c.total] }, sum == null ? "–" : `${B.sayNumber(sum)}${c.unit && c.total !== "count" ? ` ${c.unit}` : ""}`) : null); }), V.draft ? null : h("td"))) : null)),
    rest, addLine("Add a row", V, () => { const made = { id: B.newId(), cells: {} }; V.act({ op: "item.add", block: block.id, item: made }, { focus: at(block, made, `c-${block.columns[0].id}`) }); })] };
  }

  /* ---------- a board ---------- */

  function cardMenu(block, card, V, anchor) {
    const set = (changes) => V.act(itemOp(block, card)(changes));
    K.menu(anchor, [
      { icon: "day", label: card.due ? B.sayDay(card.due) : "When", run: () => K.pickDay(anchor, card.due, (due) => set({ due })) },
      { icon: "note", label: card.note ? "Its note" : "A note", run: () => K.form(anchor, [{ name: "note", label: "Note", value: card.note, kind: "long" }], set, { label: "Note" }) },
      { icon: "turn", label: "Move to", more: () => block.columns.map((c) => ({ label: c.name, on: c.id === card.column, run: () => V.act({ op: "item.move", block: block.id, item: card.id, column: c.id, before: null }) })) },
      K.swatches(card.colour, (colour) => { K.closeMenu(); set({ colour }); }, "No colour"),
      null, { icon: "trash", label: "Delete", danger: true, run: () => removeItem(block, card, V, `“${card.text || "The card"}” deleted.`) },
    ], { label: card.text || "This card" });
  }
  function drawBoard(block, V) {
    const last = B.lastColumn(block);
    const card = (one) => {
      const node = h("article", { class: `pp-card${one.column === last ? " done" : ""}${one.colour ? " coloured" : ""}`, "data-i": one.id, style: K.paint(one.colour) },
        rowText(block, one, V, { placeholder: "A card", next: { column: one.column } }), noteMark(one), one.due ? h("div", { class: "pp-card-foot" }, dueChip({ ...one, done: one.column === last }, block, V)) : null,
        V.draft ? null : button("pp-card-menu", "dots", "Its menu", (e) => cardMenu(block, one, V, e.currentTarget)));
      if (!V.draft) node.addEventListener("pointerdown", (e) => {
        if (e.target.closest("button, a") || (e.target.closest(".pe") && (e.pointerType === "touch" || e.target.closest(".pe") === document.activeElement))) return;
        if (e.pointerType === "touch") return;  // there the page scrolls; "Move to" is in its menu
        K.drag(e, node, { items: () => [...V.node.querySelectorAll(`[data-b="${block.id}"] .pp-card`)], zones: () => [...V.node.querySelectorAll(`[data-b="${block.id}"] .pp-column-cards`)], scroll: V.scroll,
          drop: ({ before, zone }) => { const before_done = one.column === last; V.act({ op: "item.move", block: block.id, item: one.id, column: zone.dataset.column, before: before ? before.dataset.i : null }); if (!before_done && zone.dataset.column === last && V.part(block.id)) K.cheer(V.part(block.id).querySelector(`[data-column="${last}"]`) || node); } });
      });
      return node;
    };
    const column = (c, n) => {
      const cards = block.items.filter((i) => i.column === c.id);
      const change = (e) => K.menu(e.currentTarget, [K.swatches(c.colour, (colour) => { K.closeMenu(); V.act({ op: "column.set", block: block.id, column: c.id, set: { colour } }); }, "No colour"),
        { icon: "back", label: "Move left", off: n === 0, run: () => V.act({ op: "column.move", block: block.id, column: c.id, before: block.columns[n - 1].id }) },
        { icon: "next", label: "Move right", off: n === block.columns.length - 1, run: () => V.act({ op: "column.move", block: block.id, column: c.id, before: (block.columns[n + 2] || {}).id || null }) },
        { icon: "trash", label: "Delete the column", hint: cards.length ? "Its cards go to the first one" : "", danger: true, off: block.columns.length < 2, run: () => { V.act({ op: "column.remove", block: block.id, column: c.id }); V.canUndo(`“${c.name}” deleted.`); } }], { label: c.name });
      return h("div", { class: `pp-column-box${c.colour ? " coloured" : ""}`, style: K.paint(c.colour) },
        h("header", {}, V.edit({ tag: "h4", key: `n-${c.id}`, block: block.id, value: c.name, label: "The column's name", op: (name) => ({ op: "column.set", block: block.id, column: c.id, set: { name } }) }), h("span", { class: "pp-count" }, String(cards.length)), V.draft ? null : button("pp-key", "dots", `The column ${c.name}`, change)),
        h("div", { class: "pp-column-cards", "data-column": c.id }, cards.map(card)), addLine("Add a card", V, () => addItem(block, V, { column: c.id })));
    };
    return { nodes: [h("div", { class: "pp-board" }, block.columns.map(column), V.draft ? null : h("button", { class: "pp-column-new", type: "button", onclick: () => { const id = B.newId("c"); V.act({ op: "column.add", block: block.id, column: { id, name: "New" } }, { focus: [block.id, "", `n-${id}`].join("/") }); } }, h("span", { html: icon("plus") }), "Column"))] };
  }

  /* ---------- numbers, countdowns ---------- */

  function drawNumbers(block, V) {
    const one = (item) => {
      const by = item.step || 1, off = item.was == null || item.value == null ? 0 : Math.round((item.value - item.was) * 100) / 100;
      return h("div", { class: "pp-number", "data-i": item.id, style: K.paint(item.colour) },
        h("div", { class: "pp-number-top" }, rowText(block, item, V, { placeholder: "What it counts", cls: "pp-number-name" }), V.draft ? null : button("pp-key", "dots", "Its menu", (e) => { const a = e.currentTarget; K.menu(a, [{ icon: "hash", label: "Change it", run: () => K.form(a, [{ name: "value", label: "Now", value: item.value || 0, kind: "number" }, { name: "unit", label: "Unit", value: item.unit, placeholder: "€, kg…" }, { name: "step", label: "Each + is", value: item.step || 1, kind: "number" }], (v) => V.act(itemOp(block, item)(v)), { label: "The number" }) },
          K.swatches(item.colour, (colour) => { K.closeMenu(); V.act(itemOp(block, item)({ colour })); }, "The part's colour"), null, ...steps(item, V, a, block, block.items), { icon: "trash", label: "Delete", danger: true, run: () => removeItem(block, item, V, `“${item.text || "The number"}” deleted.`) }], { label: item.text || "This number" }); })),
        h("div", { class: "pp-number-now" }, V.edit({ tag: "b", key: "value", block: block.id, item: item.id, value: B.sayNumber(item.value || 0), label: item.text || "Number", mode: "decimal", op: (text) => itemOp(block, item)({ value: B.number(text) ?? 0, was: item.was ?? item.value ?? 0 }) }), item.unit ? h("small", {}, item.unit) : null),
        h("div", { class: "pp-number-foot" }, off ? h("span", { class: "pp-off" }, `${off > 0 ? "+" : "−"}${B.sayNumber(Math.abs(off))}`) : h("span"), V.draft ? null : h("span", { class: "pp-keys" }, button("pp-key", "minus", `${B.sayNumber(by)} less`, () => V.act({ op: "item.step", block: block.id, item: item.id, by: -by })), button("pp-key main", "plus", `${B.sayNumber(by)} more`, () => V.act({ op: "item.step", block: block.id, item: item.id, by })))));
    };
    return { nodes: [h("div", { class: "pp-numbers" }, block.items.map(one)), addLine("Add a number", V, () => addItem(block, V))] };
  }
  function drawCountdown(block, V) {
    const now = B.today();
    const one = (item) => {
      const days = item.day ? B.between(now, item.day.slice(0, 10)) : null;
      const edit = (a) => K.pickDay(a, item.day, (day) => V.act(itemOp(block, item)({ day })), { label: "The day" });
      return h("div", { class: `pp-until${days != null && days < 0 ? " over" : ""}`, "data-i": item.id, style: K.paint(item.colour) },
        h("button", { class: "pp-until-face", type: "button", disabled: V.draft, "aria-label": "Its icon", onclick: (e) => K.pickFace(e.currentTarget, item.icon, (face) => V.act(itemOp(block, item)({ icon: face }))) }, item.icon || "⏳"),
        h("div", { class: "pp-until-what" }, rowText(block, item, V, { placeholder: "What are you waiting for?" }), h("button", { class: "pp-chip", type: "button", disabled: V.draft, onclick: (e) => edit(e.currentTarget) }, item.day ? B.sayDay(item.day, { long: true }) : "Choose the day")),
        days == null ? null : h("div", { class: "pp-until-left" }, days === 0 ? h("b", { class: "word" }, "Today") : h("b", {}, String(Math.abs(days))), days === 0 ? null : h("small", {}, `${Math.abs(days) === 1 ? "day" : "days"}${days < 0 ? " ago" : ""}`)),
        V.draft ? null : button("pp-key", "dots", "Its menu", (e) => { const a = e.currentTarget; K.menu(a, [{ icon: "day", label: "The day", run: () => edit(a) }, K.swatches(item.colour, (colour) => { K.closeMenu(); V.act(itemOp(block, item)({ colour })); }, "The part's colour"), null, ...steps(item, V, a, block, block.items), { icon: "trash", label: "Delete", danger: true, run: () => removeItem(block, item, V, `“${item.text || "It"}” deleted.`) }], { label: item.text || "This one" }); }));
    };
    return { nodes: [h("div", { class: "pp-untils" }, block.items.map(one)), addLine("Another one", V, () => addItem(block, V))] };
  }

  /* ---------- a calendar ---------- */

  function eventForm(block, item, day, V, anchor) {
    const value = item || { day };
    K.form(anchor, [{ name: "text", label: "What", value: value.text }, { name: "day", label: "Day", value: value.day, kind: "day" }, { name: "time", label: "At", value: (value.day || "").slice(11, 16), placeholder: "10:00" }, { name: "end", label: "Until (more days)", value: value.end, kind: "day" }, { name: "note", label: "Note", value: value.note, kind: "long" }],
      (v) => {
        const time = /^\s*(\d{1,2})(?:[:.](\d\d))?\s*$/.exec(v.time), on = v.day || day || B.today();
        const set = { text: v.text, day: on + (time && time[1] < 24 && (time[2] || 0) < 60 ? `T${time[1].padStart(2, "0")}:${time[2] || "00"}` : ""), end: v.end > on ? v.end : "", note: v.note };
        if (item) V.act(itemOp(block, item)(set)); else if (v.text) V.act({ op: "item.add", block: block.id, item: { id: B.newId(), ...Object.fromEntries(Object.entries(set).filter(([, x]) => x)) } });
      }, { label: item ? "Change it" : "On this day", extra: item ? [h("button", { class: "btn small ghost danger", type: "button", onclick: () => { K.closeMenu(); removeItem(block, item, V, `“${item.text || "It"}” deleted.`); } }, "Delete")] : [] });
  }
  function drawCalendar(block, V) {
    V.view = V.view || {};
    const now = B.today(), here = B.dayOf(now), month = V.view[block.id] || new Date(here.getFullYear(), here.getMonth(), 1);
    const all = B.dated(V.page, block.own_only ? block : null), from = B.monday(month);
    const weeks = Math.ceil((B.between(B.iso(from), B.iso(new Date(month.getFullYear(), month.getMonth() + 1, 0))) + 1) / 7);
    const go = (by) => () => { V.view[block.id] = by ? new Date(month.getFullYear(), month.getMonth() + by, 1) : null; V.redraw(); };
    const show = (what, anchor) => {
      const other = B.blockOf(V.page, what.block), item = B.itemOf(other, what.item);
      if (!item || V.draft) return;
      if (what.type === "calendar") eventForm(other, item, "", V, anchor);
      else K.pickDay(anchor, item[{ goals: "by", countdown: "day" }[what.type] || "due"], (day) => V.act(itemOp(other, item)({ [{ goals: "by", countdown: "day" }[what.type] || "due"]: day })), { time: what.type !== "goals", label: what.text });
    };
    const cells = Array.from({ length: weeks * 7 }, (_, n) => {
      const d = B.addDays(from, n), is = B.iso(d), list = all[is] || [];
      const add = (e) => { if (!e.target.closest(".pp-event") && !V.draft) eventForm(block, null, is, V, e.currentTarget); };
      return h("div", { class: `pp-date${d.getMonth() === month.getMonth() ? "" : " other"}${is === now ? " today" : ""}${list.length ? " busy" : ""}`, onclick: add, role: "gridcell" },
        h("button", { class: "pp-date-n", type: "button", disabled: V.draft, "data-f": [block.id, "", is].join("/"), "aria-label": `${B.sayDay(is, { long: true })}, ${list.length} ${list.length === 1 ? "thing" : "things"}: add one` }, String(d.getDate())),
        list.slice(0, 3).map((what) => h("button", { class: `pp-event${what.done ? " done" : ""}${what.more ? " more" : ""}`, type: "button", style: K.paint(what.colour), title: `${what.time ? `${what.time} ` : ""}${what.text}`, onclick: (e) => show(what, e.currentTarget) }, what.time && !what.more ? h("small", {}, what.time) : null, what.text || "…")),
        list.length > 3 ? h("button", { class: "pp-event rest", type: "button", onclick: (e) => { const a = e.currentTarget; K.menu(a, list.map((w) => ({ label: w.text || "…", hint: w.time, on: w.done, run: () => show(w, a) })), { label: B.sayDay(is, { long: true }) }); } }, `+${list.length - 3}`) : null);
    });
    const tools = [button("pp-key", "back", "The month before", go(-1)), h("button", { class: "pp-count link", type: "button", title: "This month", onclick: go(0) }, month.toLocaleDateString(undefined, { month: "long", year: "numeric" })), button("pp-key", "next", "The month after", go(1))];
    return { tools, nodes: [h("div", { class: "pp-calendar", role: "grid" }, LETTERS.map((l) => h("span", { class: "pp-weekday" }, l)), cells)] };
  }

  /* ---------- links, a journal ---------- */

  function drawLinks(block, V) {
    const form = (item, anchor) => K.form(anchor, [{ name: "url", label: "Link", value: (item || {}).url, placeholder: "example.com" }, { name: "text", label: "Name", value: (item || {}).text }, { name: "note", label: "Note", value: (item || {}).note }], (v) => {
      if (!v.url && !v.text) return;
      const url = v.url && !/^(https?:|mailto:)/i.test(v.url) ? `https://${v.url}` : v.url, set = { ...v, url, text: v.text || v.url.replace(/^https?:\/\/(www\.)?/, "") };
      V.act(item ? itemOp(block, item)(set) : { op: "item.add", block: block.id, item: { id: B.newId(), ...Object.fromEntries(Object.entries(set).filter(([, x]) => x)) } });
    }, { label: "A link" });
    const one = (item) => h("div", { class: "pp-link", "data-i": item.id }, h("a", { href: item.url || "#", onclick: (e) => { e.preventDefault(); if (item.url) V.env.link(item.url); } }, h("span", { class: "pp-link-face", "aria-hidden": "true" }, [...(item.text || "?")][0].toUpperCase()), h("span", {}, h("b", {}, item.text || item.url), h("small", {}, item.note || (item.url || "").replace(/^https?:\/\/(www\.)?/, "")))),
      V.draft ? null : button("pp-key", "dots", "Its menu", (e) => { const a = e.currentTarget; K.menu(a, [{ icon: "link", label: "Change it", run: () => form(item, a) }, ...steps(item, V, a, block, block.items), { icon: "trash", label: "Delete", danger: true, run: () => removeItem(block, item, V, `“${item.text || "The link"}” deleted.`) }], { label: item.text || "This link" }); }));
    return { nodes: [h("div", { class: "pp-links" }, block.items.map(one)), addLine("Add a link", V, (e) => form(null, e.currentTarget))] };
  }
  const MOODS = ["😀", "🙂", "😐", "😕", "😢", "😡", "😴", "🤒", "🥳", "😍"];
  function drawJournal(block, V) {
    const items = block.items.map((i, n) => [i.day || "", n, i]).sort((a, b) => (a[0] < b[0] ? 1 : a[0] > b[0] ? -1 : b[1] - a[1])).map((x) => x[2]), now = B.today();
    const one = (item) => h("article", { class: "pp-entry", "data-i": item.id }, h("header", {}, h("button", { class: "pp-entry-day", type: "button", disabled: V.draft, onclick: (e) => K.pickDay(e.currentTarget, item.day, (day) => V.act(itemOp(block, item)({ day })), { time: false }) }, item.day ? B.sayDay(item.day) : "No day"),
      h("button", { class: `pp-mood${item.mood ? "" : " none"}`, type: "button", disabled: V.draft, "aria-label": "How it was", onclick: (e) => K.menu(e.currentTarget, [h("div", { class: "pm-faces moods" }, MOODS.map((m) => h("button", { type: "button", class: m === item.mood ? "on" : "", onclick: () => { K.closeMenu(); V.act(itemOp(block, item)({ mood: m === item.mood ? "" : m })); } }, m)))], { label: "How it was" }) }, item.mood || "🙂"),
      V.draft ? null : button("pp-key", "trash", "Delete this entry", () => removeItem(block, item, V, "The entry is deleted."))), prose(block, V, { item, placeholder: "How was it?" }));
    const today = items.find((i) => (i.day || "").slice(0, 10) === now);
    const write = () => { let item = today; if (!item) { item = { id: B.newId(), day: now }; V.act({ op: "item.add", block: block.id, item, before: (block.items[0] || {}).id }); } const shown = V.part(block.id) && V.part(block.id).querySelector(`[data-i="${item.id}"] .pp-prose`); if (shown) shown.click(); };
    return { nodes: [V.draft ? null : h("button", { class: "pp-write", type: "button", onclick: write }, today ? "Go on with today" : "Write about today"), some(items, one, V, block, "earlier ones")] };
  }

  /* ---------- a chart ---------- */

  const SVG = "http://www.w3.org/2000/svg";
  const INK = { "#191919": "var(--text)", "#666666": "var(--muted)", "#e6e6e6": "var(--border)", "#ffffff": "var(--panel)", "#fff": "var(--panel)" };
  const FIRST = "#257de0";  // the first of its colours: the page's own, when there's only one
  function chartPicture(data) {  // the board's chart (board.js), in the page's colours
    const model = Board.chartModel({ type: data.type, labels: data.labels, series: data.series, unit: data.unit });
    const root = document.createElementNS(SVG, "svg");
    root.setAttribute("viewBox", `0 0 ${model.width} ${model.height}`);
    root.setAttribute("role", "img");
    const one = data.type !== "pie" && data.series.length < 2;
    for (const item of model.items) {
      const node = document.createElementNS(SVG, item.tag);
      for (const [name, value] of Object.entries(item.attrs)) node.setAttribute(name, one && value === FIRST ? "var(--pc)" : INK[String(value).toLowerCase()] || String(value));
      if (item.text != null) node.textContent = item.text;
      if (item.title) { const tip = document.createElementNS(SVG, "title"); tip.textContent = item.title; node.append(tip); }
      root.append(node);
    }
    return root;
  }
  const charted = (block, V) => V.page.blocks.filter((b) => b !== block && ["table", "goals", "numbers", "habits", "list", "board"].includes(b.type) && b.title);
  function drawChart(block, V) {
    const data = B.chart(V.page, block), sources = charted(block, V);
    const pick = (e) => K.menu(e.currentTarget, sources.map((b) => ({ icon: KINDS[b.type].icon, label: b.title, run: () => V.act({ op: "set", block: block.id, set: { from: b.title, label: "", values: null } }) })), { label: "From which part?" });
    if (data.error) return { nodes: [h("div", { class: "pp-nothing" }, h("p", {}, data.error), V.draft ? null : sources.length ? h("button", { class: "btn small", type: "button", onclick: pick }, "Choose what it shows") : h("small", {}, "Give a table on this page a title, then choose it here."))] };
    try { return { nodes: [h("div", { class: "pp-chart" }, chartPicture(data))] }; } catch (e) { return { nodes: [h("p", { class: "pp-hint" }, String(e.message || e))] }; }
  }

  /* ---------- a picture ---------- */

  function drawPicture(block, V) {
    const set = (changes) => V.act({ op: "set", block: block.id, set: changes });
    const pick = async () => { const got = await V.env.pick(); if (got && got.ok) { if (V.page && B.blockOf(V.page, block.id)) set({ file: got.file }); } else if (got && got.error) V.env.toast(got.error, true); };
    const find = (anchor) => K.form(anchor, [{ name: "what", label: "A photo of", value: block.what, placeholder: "Lisbon at night" }], async ({ what }) => { if (!what) return; set({ what, file: null }); V.flush(); const r = await V.env.call("refresh", V.page.id, block.id); if (r && !r.ok) V.env.toast(r.error, true); }, { label: "Find a photo" });
    const busy = V.busy.has(block.id);
    if (!block.file) return { nodes: [h("div", { class: `pp-nothing${busy ? " busy" : ""}` }, busy ? h("p", {}, `Looking for a photo of ${block.what || "it"}…`) : h("p", {}, V.draft ? `A photo of ${block.what || "…"}` : "A picture of yours, or one Abdoh finds"), V.draft || busy ? null : h("div", { class: "pp-two" }, h("button", { class: "btn small", type: "button", onclick: pick }, "Choose one"), h("button", { class: "btn small", type: "button", onclick: (e) => find(e.currentTarget) }, "Find a photo")))] };
    const image = h("img", { alt: block.title || block.what || "A picture", draggable: "false" }), box = h("figure", { class: `pp-picture${block.fit === "whole" ? " whole" : ""}` }, image);
    K.picture(V.env.call, block.file).then((src) => { image.src = src; }, (e) => box.replaceChildren(h("p", { class: "pp-hint" }, e.message)));
    return { nodes: [box] };
  }

  /* ---------- something Abdoh keeps up to date ---------- */

  const EVERY = { "": "Only when I ask", open: "Each time I open the page", hour: "Every hour", day: "Every day", week: "Every week" };
  function drawLive(block, V) {
    const busy = V.busy.has(block.id);
    const again = async () => { V.flush(); const r = await V.env.call("refresh", V.page.id, block.id); if (r && !r.ok) V.env.toast(r.error, true); };
    const change = (e) => K.form(e.currentTarget, [{ name: "ask", label: "What should it say?", value: block.ask, kind: "long", placeholder: "The weather in Bonn today, in one line" }, { name: "every", label: "New", value: block.every || "", kind: "choice", options: Object.entries(EVERY) }], (v) => { V.act({ op: "set", block: block.id, set: { ...v, error: null } }); if (v.ask && v.ask !== block.ask) again(); }, { label: "Kept up to date" });
    const at = block.at ? `${B.sayDay(block.at.slice(0, 10))} ${block.at.slice(11, 16)}` : "";
    return { tools: V.draft || !block.ask ? [] : [h("span", { class: "pp-count", title: "From then" }, busy ? "Looking…" : at), button(`pp-key${busy ? " turning" : ""}`, "again", "Again", again, { disabled: busy })],
      nodes: [block.ask ? null : h("div", { class: "pp-nothing" }, h("p", {}, "A question Abdoh answers again and again: the weather, the news, your mails of today."), V.draft ? null : h("button", { class: "btn small", type: "button", onclick: change }, "Ask something")),
        block.error ? h("p", { class: "pp-wrong" }, block.error) : null, block.text ? article(block.text, V) : block.ask && !block.error ? h("div", { class: "pp-wait", "aria-hidden": "true" }, h("i"), h("i"), h("i")) : null,
        block.ask ? h("button", { class: "pp-ask", type: "button", disabled: V.draft, title: "Change it", onclick: change }, h("span", { html: icon("live") }), block.ask) : null] };
  }

  /* ---------- an app of its own ---------- */

  /* It runs in a frame without this page, its data or the internet: its own policy, and the
     window's (webview_util), say so. What it keeps comes here as a message. */
  const POLICY = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:";
  const LOOKS = ["--text", "--muted", "--faint", "--panel", "--border", "--field", "--bg"];
  function appDocument(block, node) {
    const has = getComputedStyle(node), colours = LOOKS.map((name) => `${name}: ${has.getPropertyValue(name).trim()}`).join("; ");
    const state = JSON.stringify(block.state ?? null).replace(/</g, "\\u003c").replace(/\u2028|\u2029/g, " ");
    return `<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${POLICY}"><meta name="color-scheme" content="${has.colorScheme === "dark" ? "dark" : "light"}"><style>:root { ${colours}; --accent: ${node.dataset.ink || "#0a8560"}; }
html, body { margin: 0; background: transparent; color: var(--text); font: 14.5px/1.5 "Segoe UI", system-ui, sans-serif; } * { box-sizing: border-box; }
button { font: inherit; padding: 7px 15px; border: 0; border-radius: 10px; background: var(--accent); color: var(--panel); cursor: pointer; } button:hover { filter: brightness(1.08); }
input, select, textarea { font: inherit; padding: 7px 10px; border: 1px solid var(--border); border-radius: 10px; background: var(--field); color: var(--text); }</style>
<script>const page = { state: ${state}, save(state) { page.state = state; parent.postMessage({ page: "save", state: state === undefined ? null : JSON.parse(JSON.stringify(state)) }, "*"); }, say(words) { parent.postMessage({ page: "say", words: String(words).slice(0, 300) }, "*"); } };
addEventListener("error", (e) => parent.postMessage({ page: "error", words: String(e.message).slice(0, 300) }, "*"));</` + `script></head><body>${block.html || ""}</body></html>`;
  }
  function drawApp(block, V) {
    if (V.draft && !V.look) return { nodes: [h("div", { class: "pp-nothing busy" }, h("p", {}, "Abdoh is building it…"))] };
    const edit = (e) => K.form(e.currentTarget || e, [{ name: "html", label: "Its HTML", value: block.html, kind: "long" }], ({ html }) => V.act({ op: "set", block: block.id, set: { html } }), { label: "The app" });
    if (!block.html) return { nodes: [h("div", { class: "pp-nothing" }, h("p", {}, "A little app of its own: a timer, a calculator, a game, a wheel that decides what's for dinner…"), h("div", { class: "pp-two" }, h("button", { class: "btn small primary", type: "button", onclick: () => V.askFor("Put a little app on this page: ") }, "Tell Abdoh what it does"), h("button", { class: "btn small", type: "button", onclick: edit }, "Write it myself")))] };
    const frame = h("iframe", { class: "pp-app", sandbox: "allow-scripts", title: block.title || "App", referrerpolicy: "no-referrer", style: `height:${block.height || 320}px`, loading: "lazy" });
    const wrong = h("p", { class: "pp-wrong", hidden: true });
    let timer = 0, kept;
    const keep = () => { clearTimeout(timer); timer = 0; if (kept !== undefined && V.page && B.blockOf(V.page, block.id)) { const state = kept; kept = undefined; V.act({ op: "set", block: block.id, set: { state } }, { quiet: true }); } };
    const hear = (e) => {
      if (e.source !== frame.contentWindow || !e.data || typeof e.data !== "object") return;
      if (e.data.page === "save") { kept = e.data.state; if (!timer) timer = setTimeout(keep, 700); } else if (e.data.page === "say") V.env.toast(String(e.data.words)); else if (e.data.page === "error") { wrong.textContent = `The app has a mistake: ${String(e.data.words)}`; wrong.hidden = false; }
    };
    addEventListener("message", hear);
    const start = () => {
      if (!V.page) return;
      const now = B.blockOf(V.page, block.id) || block;  // what it kept since it was drawn
      const probe = h("i", { style: "color:var(--pc)" });  // the colour worked out: a frame can't see ours
      frame.parentElement && frame.parentElement.append(probe);
      frame.dataset.ink = getComputedStyle(probe).color;
      probe.remove();
      const place = frame.isConnected ? frame : V.node;
      if (place !== frame) place.dataset.ink = frame.dataset.ink;
      const html = appDocument(kept === undefined ? now : { ...now, state: kept }, place), fail = (e) => { wrong.textContent = e.message; wrong.hidden = false; };
      // the phone's page lets no script in a frame run, unless it comes from there with rules of its own
      if (V.env.frame) V.env.frame(html).then((src) => { if (src) frame.src = src; else frame.srcdoc = html; }, fail); else frame.srcdoc = html;
    };
    requestAnimationFrame(start);
    frame.addEventListener("moved", start);
    return { nodes: [frame, wrong], gone: () => { keep(); removeEventListener("message", hear); } };
  }

  /* ---------- all of them ---------- */

  const option = (label, name, value, now, block, V, more = {}) => ({ label, on: now, run: () => V.act({ op: "set", block: block.id, set: { [name]: value } }), ...more });
  const KINDS = {
    heading: { icon: "heading", label: "Heading", line: "A title between the parts", bare: true, turns: ["text", "callout"],
      menu: (b, V) => [{ icon: "heading", label: "How big", more: () => [[1, "Big"], [2, "Normal"], [3, "Small"]].map(([n, label]) => option(label, "level", n, (b.level || 2) === n, b, V)) }],
      draw: (b, V) => [V.edit({ tag: `h${(b.level || 2) + 1}`, cls: `pp-heading l${b.level || 2}`, key: "text", block: b.id, value: b.text || "", placeholder: "Heading", op: (text) => ({ op: "set", block: b.id, set: { text } }), show: line(V) })] },
    text: { icon: "note", label: "Text", line: "Words, with bold, links and headings", also: "note paragraph markdown", bare: true, turns: ["list", "callout", "heading", "board", "goals"], draw: (b, V) => [prose(b, V, { placeholder: "Write, or type / for anything else" })] },
    callout: { icon: "quote", label: "Highlight", line: "Something that stands out", also: "callout note tip quote", bare: true, turns: ["text", "list", "heading"],
      draw: (b, V) => [h("button", { class: "pp-callout-face", type: "button", disabled: V.draft, "aria-label": "Its icon", onclick: (e) => K.pickFace(e.currentTarget, b.icon, (face) => V.act({ op: "set", block: b.id, set: { icon: face } })) }, b.icon || "💡"), prose(b, V, { placeholder: "What should stand out?" })] },
    divider: { icon: "line", label: "Line", line: "A line between two things", also: "divider separator", bare: true, draw: () => [h("hr")] },
    list: { icon: "list", label: "To-dos", line: "Tick them, with dates and repeats", also: "checklist tasks todo", turns: ["board", "table", "text", "goals", "habits"],
      menu: (b, V) => [b.style ? null : option(b.hide_done ? "Show the done ones" : "Hide the done ones", "hide_done", !b.hide_done, false, b, V, { icon: "eye" }), b.style ? null : { icon: "sort", label: "Order", more: () => [["", "Mine"], ["date", "By date"], ["priority", "By importance"], ["name", "By name"]].map(([v, label]) => option(label, "sort", v, (b.sort || "") === v, b, V)) },
        { icon: "bullets", label: "Shown as", more: () => [["", "To-dos"], ["bullets", "Dots"], ["numbers", "Numbers"]].map(([v, label]) => option(label, "style", v, (b.style || "") === v, b, V)) },
        b.items.some((i) => i.done) ? { icon: "check", label: "Clear the done ones", run: () => { V.act({ op: "clear", block: b.id }); V.canUndo("The done ones are gone."); } } : null], draw: drawList },
    goals: { icon: "target", label: "Goals", line: "How far you are, and if you're on track", also: "progress target", turns: ["list", "board", "habits"], menu: (b, V) => [option(b.style === "rings" ? "Show bars" : "Show rings", "style", b.style === "rings" ? "" : "rings", false, b, V, { icon: "target" })], draw: drawGoals },
    habits: { icon: "flame", label: "Habits", line: "A tick a day, and your streaks", also: "tracker daily routine", turns: ["list", "goals"], menu: (b, V) => [{ icon: "day", label: "Show", more: () => [["", "The last 7 days"], ["month", "A month"], ["year", "The year"]].map(([v, label]) => option(label, "view", v, (b.view || "") === v, b, V)) }], draw: drawHabits },
    table: { icon: "table", label: "Table", line: "Rows and columns, with sums", also: "spreadsheet budget database", turns: ["list", "board"], menu: (b, V) => [b.sort ? option("Back to your own order", "sort", null, false, b, V, { icon: "sort" }) : null], draw: drawTable },
    board: { icon: "board", label: "Board", line: "Cards you move from column to column", also: "kanban plan week project", turns: ["list", "table"], draw: drawBoard },
    numbers: { icon: "hash", label: "Numbers", line: "Big ones, with + and −", quiet: true, also: "counter score money", draw: drawNumbers },
    chart: { icon: "chart", label: "Chart", line: "Of a table or goals on this page", also: "graph pie bar line",
      menu: (b, V, anchor) => [{ icon: "chart", label: "What kind", more: () => [["bar", "Bars"], ["line", "Line"], ["pie", "Pie"]].map(([v, label]) => option(label, "kind", v, (b.kind || "bar") === v, b, V)) },
        { icon: "table", label: "What it shows", hint: b.from || "", more: () => { const list = charted(b, V); return list.length ? list.map((x) => ({ icon: KINDS[x.type].icon, label: x.title, on: x.title === b.from, run: () => V.act({ op: "set", block: b.id, set: { from: x.title, label: "", values: null } }) })) : [h("p", { class: "pm-none" }, "No other part with a title on this page.")]; } },
        ...(() => { const t = b.from && V.page.blocks.find((x) => x.type === "table" && (x.title || "").toLowerCase() === b.from.toLowerCase()); return t ? [{ icon: "bullets", label: "Together by", more: () => t.columns.filter((c) => c.kind !== "number").map((c) => option(c.name, "label", c.name, (b.label || "").toLowerCase() === c.name.toLowerCase(), b, V)) }] : []; })()], draw: drawChart },
    countdown: { icon: "clock", label: "Countdown", line: "How many days until…", quiet: true, also: "days left trip exam birthday", draw: drawCountdown },
    calendar: { icon: "day", label: "Calendar", line: "A month, with every date on this page", also: "month events plan", menu: (b, V) => [option(b.own_only ? "Show the whole page's dates" : "Only its own dates", "own_only", !b.own_only, false, b, V, { icon: "eye" })], draw: drawCalendar },
    links: { icon: "link", label: "Links", line: "Websites you need here", quiet: true, also: "bookmarks sites url", draw: drawLinks },
    journal: { icon: "book", label: "Journal", line: "A few lines a day, with how it was", also: "diary mood log", draw: drawJournal },
    picture: { icon: "picture", label: "Picture", line: "Yours, or a photo Abdoh finds", quiet: true, also: "photo image",
      menu: (b, V, anchor) => [b.file ? option(b.fit === "whole" ? "Fill the width" : "Show all of it", "fit", b.fit === "whole" ? "" : "whole", false, b, V, { icon: "eye" }) : null, b.file ? { icon: "again", label: "Another picture", run: () => V.act({ op: "set", block: b.id, set: { file: null, what: null } }) } : null], draw: drawPicture },
    live: { icon: "live", label: "Kept up to date", line: "A question Abdoh answers again and again", also: "live weather news ai auto", draw: drawLive },
    app: { icon: "app", label: "Little app", line: "Anything else: Abdoh builds it", also: "widget game timer calculator html custom tool",
      menu: (b, V, anchor) => [b.html ? { icon: "table", label: "How tall", more: () => [160, 240, 320, 480, 640, 900].map((n) => option(`${n}`, "height", n, (b.height || 320) === n, b, V)) } : null, b.state != null ? { icon: "again", label: "Start it over", hint: "Forgets what it kept", run: () => V.act({ op: "set", block: b.id, set: { state: null } }) } : null,
        b.html ? { icon: "app", label: "Its code", run: () => K.form(anchor, [{ name: "html", label: "HTML", value: b.html, kind: "long" }], ({ html }) => V.act({ op: "set", block: b.id, set: { html } }), { label: "The app's code" }) } : null], draw: drawApp },
  };
  const EXTRA = { bullets: { icon: "bullets", label: "List with dots", line: "No ticks", also: "bullets points", more: { style: "bullets" } }, numbers: { icon: "bullets", label: "Numbered list", line: "1, 2, 3", also: "steps ordered", more: { style: "numbers" } } };
  const ORDER = ["list", "text", "heading", "goals", "habits", "table", "board", "calendar", "countdown", "numbers", "chart", "journal", "links", "picture", "callout", "list+bullets", "list+numbers", "live", "app", "divider"];

  /* A new one, ready to be filled. */
  function fresh(type, more = {}) {
    const id = B.newId("b"), i = () => B.newId(), block = { id, type, ...more };
    if (type === "table") block.columns = [{ id: B.newId("c"), name: "Name" }, { id: B.newId("c"), name: "Notes" }];
    if (type === "board") block.columns = ["To do", "Doing", "Done"].map((name) => ({ id: B.newId("c"), name }));
    if (["list", "goals", "habits", "numbers", "countdown"].includes(type)) block.items = [{ id: i() }];
    else if (type === "table") block.items = [{ id: i(), cells: {} }];
    else if (["board", "calendar", "links", "journal"].includes(type)) block.items = [];
    return block;
  }

  /* What the drawing of a part depends on: it's drawn again when this changes. */
  function is(block, V) {
    const { state, ...rest } = block;  // an app keeps something: it shows that itself
    const more = block.type === "chart" ? [B.chart(V.page, block), charted(block, V).map((b) => b.title)] : block.type === "calendar" ? [block.own_only ? 0 : B.dated(V.page)] : null;
    const view = V.view && (V.view[block.id] || V.view[`${block.id}/month`]);
    return JSON.stringify([rest, state == null, more, view || 0, V.busy.has(block.id), B.today(), V.draft]);
  }
  function draw(block, V) {
    const made = KINDS[block.type].draw(block, V);
    return Array.isArray(made) ? { nodes: made, tools: [] } : { tools: [], ...made };
  }
  return { KINDS, EXTRA, ORDER, fresh, is, draw, ring };
})();
