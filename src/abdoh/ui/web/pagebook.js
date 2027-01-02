/* A page of yours, as data (abdoh/pages/model.py has the rules): the steps that change it, done
   here at once so a click never waits for Abdoh, and what's worked out from it (how far a goal is,
   a streak, a chart's numbers, a month). No DOM: the window, the phone and the demo use it, and the
   tests in Node. What a step needs Abdoh for (`apply` gives false) is asked from there. */
"use strict";

const PageBook = (() => {
  const two = (n) => String(n).padStart(2, "0");
  const iso = (d) => `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
  const today = () => iso(new Date());
  const dayOf = (value) => {
    const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(String(value || ""));
    return m ? new Date(+m[1], m[2] - 1, +m[3]) : null;
  };
  const addDays = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
  const between = (a, b) => Math.round((dayOf(b) - dayOf(a)) / 86400000);  // whole days, also over a clock change
  const newId = (prefix = "i") => {
    const bytes = crypto.getRandomValues(new Uint8Array(5));
    return prefix + [...bytes].map((b) => b.toString(16).padStart(2, "0")).join("");
  };
  const number = (value) => {  // "1,250 €" -> 1250, "12,5" -> 12.5, "" -> null
    if (typeof value === "number") return Number.isFinite(value) ? value : null;
    const latin = String(value ?? "").replace(/[٠-٩۰-۹]/g, (d) => d.charCodeAt(0) & 15).replace(/٫/g, ".").replace(/٬/g, "");  // ٣ is 3, too
    const found = /[-+−]?\d[\d.,'’\u00a0 ]*/.exec(latin);
    if (!found) return null;
    let text = found[0].replace(/['’\u00a0 ]/g, "").replace("−", "-").replace(/[.,]+$/, "");
    if (text.includes(",") && text.includes(".")) {
      const last = Math.max(text.lastIndexOf(","), text.lastIndexOf("."));
      text = `${text.slice(0, last).replace(/[.,]/g, "")}.${text.slice(last + 1)}`;
    } else if (text.includes(",")) {
      const at = text.lastIndexOf(","), head = text.slice(0, at), tail = text.slice(at + 1);
      const thousands = tail.length === 3 && !["", "0"].includes(head.replace(/^[+-]/, ""));
      text = thousands || head.includes(",") ? text.replace(/,/g, "") : `${head}.${tail}`;
    } else if (text.split(".").length > 2) text = text.replace(/\./g, "");
    const n = Number(text);
    return Number.isFinite(n) ? Math.round(n * 1e6) / 1e6 : null;
  };
  const sayNumber = (n) => (n == null ? "" : Number(n).toLocaleString(undefined, { maximumFractionDigits: 2 }));
  const sayDay = (value, opts = {}) => {
    const d = dayOf(value);
    if (!d) return "";
    const off = between(today(), iso(d)), time = String(value).length > 10 ? ` ${String(value).slice(11, 16)}` : "";
    const near = { 0: "Today", 1: "Tomorrow", "-1": "Yesterday" }[off];
    if (near && !opts.long) return near + time;
    const year = d.getFullYear() === new Date().getFullYear() ? {} : { year: "numeric" };
    return d.toLocaleDateString(undefined, { weekday: opts.long || Math.abs(off) < 7 ? "short" : undefined, day: "numeric", month: "short", ...year }) + time;
  };

  /* ---------- finding ---------- */

  const blockOf = (page, id) => page.blocks.find((b) => b.id === id);
  const itemOf = (block, id) => block && (block.items || []).find((i) => i.id === id);
  const lastColumn = (block) => (block.type === "board" && block.columns.length > 1 ? block.columns[block.columns.length - 1].id : "");

  /* ---------- changing ---------- */

  const NUMBERS = { goals: ["now", "target", "start"], numbers: ["value", "step", "was"] };
  const empty = (v) => v == null || v === "" || v === false || (Array.isArray(v) && !v.length);
  function put(thing, changes) {
    for (const [name, value] of Object.entries(changes || {})) {
      if (empty(value)) delete thing[name]; else thing[name] = value;
    }
  }
  const place = (things, before, usual = things.length) => {
    const at = before ? things.findIndex((t) => t.id === before) : -1;
    return at < 0 ? usual : at;
  };
  const insert = (things, thing, op) => {
    const after = op.after ? things.findIndex((t) => t.id === op.after) : -1;
    things.splice(after >= 0 ? after + 1 : place(things, op.before), 0, thing);
  };
  const move = (things, thing, before) => {
    if (before === thing.id) return;
    things.splice(things.indexOf(thing), 1);
    things.splice(place(things, before), 0, thing);
  };
  const stamp = () => { const d = new Date(); return `${iso(d)}T${two(d.getHours())}:${two(d.getMinutes())}`; };

  /* One step on `page`, in place. True: done as Abdoh does it. False: only Abdoh can (or the thing
     is gone): nothing changed here. */
  function apply(page, op) {
    if (op.op === "page") { put(page, op.set); if (!page.title) page.title = "New page"; return true; }
    if (op.op === "add") { insert(page.blocks, structuredClone(op.block), op); return true; }
    const block = blockOf(page, op.block);
    if (!block) return false;
    if (op.op === "remove") { page.blocks.splice(page.blocks.indexOf(block), 1); return true; }
    if (op.op === "move") { move(page.blocks, block, op.before); return true; }
    if (op.op === "set") { put(block, op.set); return true; }
    if (op.op === "clear") { block.items = block.items.filter((i) => !i.done); return true; }
    if (op.op === "column.add") { insert(block.columns, structuredClone(op.column), op); return true; }
    if (op.op === "column.move") {
      const column = block.columns.find((c) => c.id === op.column);
      if (column) move(block.columns, column, op.before);
      return Boolean(column);
    }
    if (op.op === "column.set" && !("kind" in op.set)) {
      const column = block.columns.find((c) => c.id === op.column);
      if (column) put(column, op.set.name === "" ? {} : op.set);
      return Boolean(column);
    }
    if (op.op === "item.add") {
      const item = { id: op.item.id };
      put(item, structuredClone(op.item));
      if (block.type === "goals" && !item.since) item.since = today();
      if (block.type === "table" && !item.cells) item.cells = {};
      if (block.type === "board" && !item.column) item.column = block.columns[0].id;
      insert(block.items, item, op);
      return true;
    }
    const item = itemOf(block, op.item);
    if (!item) return false;
    if (op.op === "item.remove") { block.items.splice(block.items.indexOf(item), 1); return true; }
    if (op.op === "item.step") {
      const name = block.type === "goals" ? "now" : "value", before = item[name] || 0;
      if (block.type === "numbers") put(item, { was: item.value });
      item[name] = Math.round((before + op.by) * 1e6) / 1e6;
      return true;
    }
    if (op.op === "mark") {
      const days = new Set(item.days || []);
      if (op.on === false) days.delete(op.day); else days.add(op.day);
      put(item, { days: [...days].sort() });
      return true;
    }
    if (op.op === "item.move") {
      const to = op.to ? blockOf(page, op.to) : block;
      if (!to || to.type !== block.type || (to !== block && to.type === "table")) return false;
      if (op.column != null) item.column = op.column;
      if (to === block) { move(block.items, item, op.before); return true; }
      block.items.splice(block.items.indexOf(item), 1);
      to.items.splice(place(to.items, op.before), 0, item);
      return true;
    }
    if (op.op !== "item.set") return false;
    const changes = { ...op.set };
    if (block.type === "table") {
      for (const [column, value] of Object.entries(changes.cells || {})) {
        if (empty(value)) delete item.cells[column]; else item.cells[column] = value;
      }
      return true;
    }
    if (block.type === "list" && "done" in changes) changes.done_at = changes.done ? stamp() : null;
    if (block.type === "numbers" && "value" in changes && !("was" in changes)) changes.was = item.value;
    for (const name of NUMBERS[block.type] || []) if (name in changes) changes[name] = number(changes[name]);
    put(item, changes);
    return true;
  }

  /* ---------- what's worked out ---------- */

  const clamp = (n) => Math.max(0, Math.min(1, n));
  function share(goal) {
    if (goal.target == null) return null;
    const now = goal.now || 0, start = goal.start || 0;
    return goal.target === start ? (now >= goal.target ? 1 : 0) : clamp((now - start) / (goal.target - start));
  }
  function pace(goal, on = today()) {  // how far it should be by now
    if (goal.target == null || !goal.by || !goal.since || goal.by <= goal.since) return null;
    return clamp(between(goal.since, on) / between(goal.since, goal.by));
  }
  function streak(habit, on = today()) {
    const days = new Set(habit.days || []);
    let d = dayOf(on), count = 0;
    if (!days.has(iso(d))) d = addDays(d, -1);
    while (days.has(iso(d))) { count += 1; d = addDays(d, -1); }
    return count;
  }
  function longest(habit) {
    let best = 0, run = 0, last = null;
    for (const day of habit.days || []) { run = last && between(last, day) === 1 ? run + 1 : 1; best = Math.max(best, run); last = day; }
    return best;
  }
  const monday = (d) => addDays(d, -((d.getDay() + 6) % 7));
  function week(habit, on = today()) {  // ticked this week
    const from = iso(monday(dayOf(on)));
    return (habit.days || []).filter((d) => d >= from && d <= on).length;
  }
  function total(block, column) {
    const values = block.items.map((i) => (i.cells || {})[column.id]);
    const numbers = values.filter((v) => typeof v === "number");
    if (column.total === "count") return values.filter((v) => !empty(v)).length;
    if (!numbers.length) return null;
    const sum = numbers.reduce((a, b) => a + b, 0);
    return { sum, average: sum / numbers.length, min: Math.min(...numbers), max: Math.max(...numbers) }[column.total] ?? null;
  }
  const PRIO = { high: 0, medium: 1, low: 3 };
  function sorted(block) {  // a list or table in the order it's shown
    const items = [...block.items];
    if (block.type === "list" && block.sort) {
      const key = { date: (i) => i.due || "9", priority: (i) => String(PRIO[i.prio] ?? 2), name: (i) => String(i.text || "").toLowerCase() }[block.sort];
      return items.map((i, n) => [key(i), n, i]).sort((a, b) => Boolean(a[2].done) - Boolean(b[2].done) || (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : a[1] - b[1])).map((x) => x[2]);
    }
    if (block.type === "table" && block.sort) {
      const { column, down } = block.sort, of = (i) => (i.cells || {})[column];
      const compare = (a, b) => (typeof a === "number" && typeof b === "number" ? a - b : String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: "base" }));
      return items.map((i, n) => [of(i), n, i]).sort((a, b) => Number(empty(a[0])) - Number(empty(b[0])) || (empty(a[0]) ? 0 : compare(a[0], b[0]) * (down ? -1 : 1)) || a[1] - b[1]).map((x) => x[2]);
    }
    return items;
  }

  /* What a chart shows: its own numbers, or those of a table, goals, numbers or habits on the page.
     {type, labels, series, unit}, or {error}. */
  function chart(page, block) {
    const own = { type: block.kind || "bar", labels: block.labels || [], series: block.series || [], unit: block.unit || "" };
    if (!block.from) return own.series.length ? own : { error: "This chart has no numbers yet." };
    const wanted = block.from.toLowerCase();
    const from = page.blocks.find((b) => b.id === block.from) || page.blocks.find((b) => b !== block && (b.title || "").toLowerCase() === wanted && b.items);
    if (!from) return { error: `There's no part called “${block.from}” on this page.` };
    const give = (labels, series, unit = "") => (labels.length ? { type: own.type, labels, series, unit: block.unit || unit } : { error: `“${from.title || "That part"}” is still empty.` });
    if (from.type === "goals") return give(from.items.map((i) => i.text || ""), [{ name: "Done", values: from.items.map((i) => Math.round((share(i) || 0) * 100)) }], "%");
    if (from.type === "numbers") return give(from.items.map((i) => i.text || ""), [{ name: from.title || "", values: from.items.map((i) => i.value || 0) }], (from.items[0] || {}).unit);
    if (from.type === "habits") {
      const first = monday(dayOf(today())), weeks = Array.from({ length: 12 }, (_, n) => addDays(first, (n - 11) * 7));
      return give(from.items.length ? weeks.map((d) => `${d.getDate()}.${d.getMonth() + 1}.`) : [], from.items.slice(0, 8).map((i) => ({ name: i.text || "", values: weeks.map((d) => week(i, iso(addDays(d, 6)))) })));
    }
    if (from.type === "list" || from.type === "board") {
      const columns = from.type === "board" ? from.columns.map((c) => [c.name, from.items.filter((i) => i.column === c.id).length])
        : [["Open", from.items.filter((i) => !i.done).length], ["Done", from.items.filter((i) => i.done).length]];
      return give(from.items.length ? columns.map((c) => c[0]) : [], [{ name: from.title || "", values: columns.map((c) => c[1]) }]);
    }
    if (from.type !== "table") return { error: "A chart can't be made of that part." };
    const named = (name) => from.columns.find((c) => c.id === name || c.name.toLowerCase() === String(name || "").toLowerCase());
    const numeric = from.columns.filter((c) => c.kind === "number");
    const label = named(block.label) || from.columns.find((c) => c.kind !== "number") || from.columns[0];
    const values = (block.values || []).map(named).filter(Boolean);
    const shown = values.length ? values : numeric;
    if (!shown.length) return { error: "That table has no column with numbers." };
    const groups = new Map();  // rows with the same word together
    for (const item of from.items) {
      const key = String(item.cells[label.id] ?? "").trim();
      const row = shown.map((c) => number(item.cells[c.id]));
      if (!key && row.every((v) => v == null)) continue;
      const sum = groups.get(key) || shown.map(() => 0);
      groups.set(key, sum.map((s, n) => s + (row[n] || 0)));
    }
    const labels = [...groups.keys()].map((k) => (label.kind === "date" ? sayDay(k) : k) || "(empty)");
    return give(labels, shown.map((c, n) => ({ name: c.name, values: [...groups.values()].map((g) => Math.round(g[n] * 100) / 100) })), shown[0].unit);
  }

  /* Everything on the page with a day, for its calendar: {"2027-01-05": [{text, block, item, ...}]}. */
  const DATED = { list: "due", board: "due", goals: "by", countdown: "day", calendar: "day" };
  function dated(page, only = null) {
    const found = {};
    const add = (day, what) => { (found[day] = found[day] || []).push(what); };
    for (const block of page.blocks) {
      const field = DATED[block.type];
      if (only ? block !== only : !field) continue;
      for (const item of block.items || []) {
        const at = item[field], from = dayOf(at);
        if (!from) continue;
        const what = { text: item.text || "", block: block.id, item: item.id, type: block.type, time: at.slice(11, 16),
          done: Boolean(item.done) || (block.type === "board" && item.column === lastColumn(block)), colour: item.colour || block.colour || "" };
        const days = item.end && item.end > at.slice(0, 10) ? Math.min(between(at, item.end), 92) : 0;
        for (let n = 0; n <= days; n += 1) add(iso(addDays(from, n)), { ...what, more: n > 0 });
      }
    }
    for (const list of Object.values(found)) list.sort((a, b) => (a.time || "0").localeCompare(b.time || "0"));
    return found;
  }

  /* "Call Sam !high @tomorrow 9 every week" typed into a list: {text, prio, due, repeat}. `read`:
     When.read, which knows the words for days. */
  const EVERY = { day: "daily", daily: "daily", weekday: "weekdays", weekdays: "weekdays", week: "weekly", weekly: "weekly", month: "monthly", monthly: "monthly", year: "yearly", yearly: "yearly" };
  function typed(text, read) {
    const found = {};
    let rest = ` ${text} `;
    rest = rest.replace(/\s!(high|medium|low)(?=\s)/i, (_, p) => { found.prio = p.toLowerCase(); return ""; });
    rest = rest.replace(/\s\(?every (day|weekday|week|month|year)\)?(?=\s)/i, (_, e) => { found.repeat = EVERY[e.toLowerCase()]; return ""; });
    const at = rest.lastIndexOf(" @");
    if (at >= 0 && read) {
      const words = rest.slice(at + 2).trim().split(/\s+/);
      for (let n = Math.min(words.length, 4); n > 0; n -= 1) {
        const said = words.slice(0, n).join(" "), timed = /\d:\d|\d\s*(?:am|pm|uhr)\b|\b(?:noon|morning|evening|tonight|afternoon)\b|^\S+ \d{1,2}$/i.test(said);
        const d = read(said, { day: !timed });
        if (!d) continue;
        found.due = iso(d) + (timed ? `T${two(d.getHours())}:${two(d.getMinutes())}` : "");
        rest = `${rest.slice(0, at)} ${words.slice(n).join(" ")}`;
        break;
      }
    }
    const clean = rest.replace(/\s+/g, " ").trim();
    return clean ? { text: clean, ...found } : { text: text.trim() };
  }

  /* A page's card, as abdoh/pages/digest.py makes it: for the demo only. */
  function card(page) {
    const now = today(), peek = [], shares = [];
    let left = 0, done = 0, late = 0, soon = 0, order = 0;
    const line = (matters, what) => peek.push([matters * 10000 + (order += 1), what]);
    for (const b of page.blocks) {
      for (const i of b.items || []) {
        const at = { kind: b.type, block: b.id, item: i.id }, text = i.text || "", day = (i.due || i.day || "").slice(0, 10);
        if (b.type === "list" && !b.style) {
          if (i.done) { done += 1; line(8, { ...at, text, done: true }); continue; }
          left += 1; late += day && day < now ? 1 : 0; soon += day === now ? 1 : 0;
          line(day && day <= now ? 0 : i.prio === "high" ? 1 : 2, { ...at, text, due: i.due });
        } else if (b.type === "list" || b.type === "links" || b.type === "journal") line(6, { ...at, text: text.split("\n")[0], plain: true });
        else if (b.type === "goals") { const s = share(i); if (s != null) shares.push(s); line(2, { ...at, text, now: i.now || 0, target: i.target, unit: i.unit, share: s }); }
        else if (b.type === "habits") line(1, { ...at, text: `${i.icon || ""} ${text}`.trim(), streak: streak(i), week: Array.from({ length: 7 }, (_, n) => (i.days || []).includes(iso(addDays(dayOf(now), n - 6)))) });
        else if (b.type === "numbers") line(3, { ...at, text, value: i.value || 0, unit: i.unit });
        else if (b.type === "countdown" && day >= now) line(1, { ...at, text: `${i.icon || ""} ${text}`.trim(), left: between(now, day) });
        else if (b.type === "board") { const over = i.column === lastColumn(b); done += over; left += !over; if (!over) line(3, { ...at, text, plain: true }); }
      }
      if (["text", "callout", "live"].includes(b.type) && b.text) line(7, { kind: b.type, block: b.id, text: b.text.split("\n")[0].replace(/[*_`#>]/g, ""), plain: true });
    }
    const ring = shares.length ? shares.reduce((a, b) => a + b, 0) / shares.length : left + done ? done / (left + done) : null;
    const { blocks, ...looks } = page;
    return { ...looks, left, done, late, today: soon, ring, parts: blocks.length, peek: peek.sort((a, b) => a[0] - b[0]).slice(0, ["tall", "big"].includes(page.size) ? 13 : 5).map((p) => p[1]) };
  }

  return { iso, today, dayOf, addDays, between, newId, number, sayNumber, sayDay, blockOf, itemOf, lastColumn, apply, share, pace, streak, longest, week, monday, total, sorted, chart, dated, typed, card, empty };
})();

if (typeof module !== "undefined") module.exports = PageBook;  // the tests run it in Node
