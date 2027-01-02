/* Made-up pages for the demo (?demo, bridge.js), kept in the window like Abdoh keeps the real ones
   (abdoh/pages/desk.py). Never loaded in the app. */
"use strict";

const DemoPages = (() => {
  const B = PageBook, now = new Date();
  const day = (n, time = "") => B.iso(B.addDays(now, n)) + (time ? `T${time}` : "");
  const year = now.getFullYear();
  let count = 0;
  const id = (prefix) => `${prefix}${(count += 1).toString(16).padStart(10, "0")}`;
  const ticked = (chance, days = 360, run = 6) => Array.from({ length: days }, (_, n) => n).filter((n) => n < run || (Math.sin(n * 12.9898) * 43758.5453 % 1 + 1) % 1 < chance).map((n) => day(-n)).sort();
  const block = (type, more = {}) => {
    const b = { id: id("b"), type, ...more };
    if (b.columns) b.columns = b.columns.map((c) => ({ id: id("c"), ...c }));
    if (b.items) b.items = b.items.map((i) => {
      const item = { id: id("i"), ...i };
      if (type === "board") item.column = b.columns[i.column].id;
      if (type === "table") item.cells = Object.fromEntries(i.cells.map((v, n) => [b.columns[n].id, v]).filter(([, v]) => v !== "" && v != null));
      return item;
    });
    return b;
  };
  const todo = (text, more = {}) => ({ text, ...more });
  const page = (title, looks, blocks) => ({ id: id("p"), title, rev: 3, by: "you", made: `${day(-20)}T09:00`, updated: `${day(0)}T08:${String(10 + count % 40).padStart(2, "0")}`, ...looks, blocks });
  const WHEEL = `<style>body{display:grid;justify-items:center;gap:14px;padding:8px} #w{width:230px;height:230px;border-radius:50%;transition:transform 3s cubic-bezier(.1,.7,.1,1);background:conic-gradient(#e5484d 0 60deg,#f5a524 0 120deg,#46a758 0 180deg,#0091ff 0 240deg,#8e4ec6 0 300deg,#e93d82 0);box-shadow:0 10px 30px -10px #0008} #p{margin-bottom:-26px;z-index:1;font-size:26px} b{font-size:20px;min-height:30px}</style><div id="p">▼</div><div id="w"></div><b id="out"></b><button id="go">Spin</button><script>const all=["Lasagne","Curry","Soup","Pizza","Tacos","Sushi"];let turn=0;const out=document.getElementById("out");out.textContent=(page.state||{}).last?"Last time: "+page.state.last:"What's for dinner?";document.getElementById("go").onclick=()=>{const n=Math.floor(Math.random()*6);turn+=1440+(360-(turn%360))+(360-(n*60+30));document.getElementById("w").style.transform="rotate("+turn+"deg)";out.textContent="…";setTimeout(()=>{out.textContent=all[n]+"!";page.save({last:all[n]})},3000)}<\/script>`;

  let pages = [
    page("This week", { icon: "✅", colour: "green", cover: "glow", about: "What I have to do. Put tasks I mention here.", tags: ["home"], pinned: true, by: "you" }, [
      block("list", { title: "Today", items: [todo("Send the invoice to Lina", { due: day(-1), prio: "high" }), todo("Call the dentist", { due: day(0, "15:30") }), todo("Water the plants", { due: day(0), repeat: "weekly" }), todo("Groceries for the weekend", { note: "Milk, bread, something for Sunday" }), todo("Book the train to Hamburg", { done: true, done_at: day(0, "09:12") }), todo("Answer Noah", { done: true, done_at: day(0, "08:40") })] }),
      block("list", { title: "Some day", width: "half", colour: "teal", items: [todo("Sort the photos of last summer", { prio: "low" }), todo("Fix the shelf"), todo("Buy a small one first", { indent: 1 }), todo("Learn to make real ramen")] }),
      block("calendar", { title: "", width: "half", items: [{ text: "Dinner at Mia's", day: day(2, "19:00") }, { text: "Team days", day: day(5), end: day(7), colour: "violet" }] }),
      block("callout", { icon: "💡", text: "Type **!high**, **@friday 9** or **every week** behind a to-do, or just tell Abdoh: “remind me to call Sam tomorrow at nine”." })]),
    page(`Goals for ${year}`, { icon: "🎯", colour: "violet", cover: "peaks", about: `What I want to reach in ${year}. Count a goal up when I tell you about progress.`, tags: ["me"], size: "tall", by: "abdoh" }, [
      block("goals", { title: "This year", style: "rings", items: [{ text: "Read 24 books", now: 9, target: 24, unit: "books", by: `${year}-12-31`, since: `${year - 1}-09-01`, colour: "blue" }, { text: "Run 500 km", now: 212.5, target: 500, unit: "km", by: `${year}-12-31`, since: `${year - 1}-09-01`, colour: "orange" }, { text: "Save for Japan", now: 1450, target: 2000, unit: "€", by: day(150), since: day(-200), colour: "green" }] }),
      block("habits", { title: "What gets me there", items: [{ text: "Read 20 minutes", icon: "📖", goal: 7, days: ticked(.7, 360, 12), colour: "blue" }, { text: "Move", icon: "🏃", goal: 4, days: ticked(.45, 360, 1), colour: "orange" }, { text: "No phone in bed", icon: "🌙", goal: 5, days: ticked(.6, 360, 4) }] }),
      block("chart", { title: "How far", kind: "bar", from: "This year", width: "half" }),
      block("text", { title: "", width: "half", text: "## The idea\nFewer things, done **properly**. Each goal has a small habit behind it, and the trip in [[Trip to Lisbon]] is the reward for the first half.\n\n- One book at a time\n- Never miss twice\n- Look at this page on Sundays" })]),
    page("Trip to Lisbon", { icon: "✈️", colour: "blue", cover: "waves", about: "Our trip: plan, packing and costs.", tags: ["travel"], by: "abdoh" }, [
      block("countdown", { items: [{ text: "We fly", day: day(34), icon: "✈️" }, { text: "Mia's birthday", day: day(37), icon: "🎂", colour: "pink" }] }),
      block("table", { title: "Costs", columns: [{ name: "What" }, { name: "Cost", kind: "number", unit: "€", total: "sum" }, { name: "Kind", kind: "choice", choices: ["Travel", "Stay", "Fun", "Food"] }, { name: "Until", kind: "date" }, { name: "Paid", kind: "check", total: "count" }], items: [{ cells: ["Flights", 236, "Travel", day(-12), true] }, { cells: ["Flat in Alfama", 540, "Stay", day(9)] }, { cells: ["Tram and metro", 42.5, "Travel"] }, { cells: ["Oceanário", 50, "Fun", "", true] }, { cells: ["Eating out", 320, "Food"] }] }),
      block("chart", { title: "Where it goes", kind: "pie", from: "Costs", label: "Kind", values: ["Cost"], width: "half" }),
      block("list", { title: "To pack", width: "half", items: [todo("Passport", { prio: "high" }), todo("Charger", { done: true }), todo("Sun cream"), todo("Good shoes: it's all hills")] }),
      block("links", { title: "Good to have", items: [{ text: "Carris trams", url: "https://www.carris.pt", note: "Line 28" }, { text: "Oceanário", url: "https://www.oceanario.pt" }, { text: "The flat", url: "https://example.com/alfama" }] })]),
    page("Budget", { icon: "💶", colour: "teal", cover: "grid", about: "My monthly budget. Add what I tell you I spent.", tags: ["home"] }, [
      block("numbers", { items: [{ text: "Income", value: 2450, unit: "€", step: 50 }, { text: "Left this month", value: 812, was: 860, unit: "€", step: 10, colour: "green" }, { text: "Saved", value: 300, was: 250, unit: "€", step: 50, colour: "violet" }] }),
      block("table", { title: "Spending", columns: [{ name: "What" }, { name: "Amount", kind: "number", unit: "€", total: "sum" }, { name: "Kind", kind: "choice", choices: ["Home", "Food", "Fun"] }], items: [{ cells: ["Rent", 890, "Home"] }, { cells: ["Groceries", 214.3, "Food"] }, { cells: ["Cinema", 24, "Fun"] }] }), block("chart", { title: "By kind", from: "Spending", label: "Kind", values: ["Amount"] })]),
    page("The new website", { icon: "🚀", colour: "orange", cover: "dots", about: "Launch plan for Lina's shop.", tags: ["work"], size: "wide", by: "phone", width: "wide" }, [
      block("board", { title: "Work", columns: [{ name: "To do" }, { name: "Doing", colour: "blue" }, { name: "Done", colour: "green" }], items: [{ text: "Write the about page", column: 0, due: day(3) }, { text: "Photos of the workshop", column: 0, note: "Ask Lina for the key", colour: "pink" }, { text: "Checkout on phones", column: 1, due: day(1), colour: "red" }, { text: "Choose the letters", column: 1 }, { text: "Logo", column: 2 }, { text: "Domain", column: 2 }] }),
      block("live", { title: "News about it", ask: "Any new mail from Lina about the website? One line each.", every: "day", at: day(0, "08:00"), text: "- **Lina** asks if the launch can move to Thursday.\n- The photographer sent the first ten pictures.", width: "half" }),
      block("countdown", { width: "half", items: [{ text: "Launch", day: day(12), icon: "🏁" }] })]),
    page("What's for dinner?", { icon: "🎡", colour: "red", cover: "confetti", about: "A wheel that decides.", by: "abdoh" }, [block("app", { title: "The wheel", html: WHEEL, height: 380 })]),
    page("News", { icon: "🗞️", colour: "blue", cover: "waves", about: "What happened, each morning.", tags: ["me"], by: "abdoh" }, [
      block("live", { title: "Headlines", ask: "The three biggest news today, one line each, with a link", every: "day", at: day(0, "08:00"), text: "- **Trains** run again between Cologne and Bonn since this morning.\n- **Space:** the moon probe sent its first pictures.\n- **Football:** the cup draw is tonight at eight." }),
      block("list", { title: "To read", items: [todo("The long one about sleep"), todo("How bridges are tested"), todo("The interview with the baker", { done: true })] })]),
    page("Journal", { icon: "📔", colour: "pink", cover: "glow", font: "serif", private: true }, [block("journal", { items: [{ day: day(0), mood: "🙂", text: "A slow morning. Wrote two pages, walked to the river." }, { day: day(-1), mood: "😴", text: "Long day, good evening." }] })]),
    page("Ideas", { icon: "💡", colour: "yellow", cover: "rings", put_away: true }, [block("list", { title: "", style: "bullets", items: [todo("A lamp that follows the sun")] })]),
  ];
  const gone = [{ ...page("Old shopping list", { icon: "🛒" }, [block("list", { items: [todo("Eggs")] })]), deleted: `${day(-3)}T10:00` }];
  const history = new Map();  // id -> {back: [], on: []}
  const STARTERS = [["todo", "To-do", "What's next, and what comes again", "✅", "green", "glow"], ["year", `Goals for ${year}`, "Where you want to be, and if you're on track", "🎯", "violet", "peaks"], ["goals", "My goals", "Big ones, small steps", "🏔️", "blue", "peaks"], ["habits", "Habits", "A tick a day, and your streaks", "🔥", "orange", "rings"], ["week", "My week", "A board and a calendar side by side", "🗓️", "teal", "grid"], ["budget", "Budget", "What comes in, what goes out, in a chart", "💶", "green", "waves"], ["trip", "A trip", "Countdown, plan, packing and costs", "✈️", "blue", "waves"], ["project", "A project", "A board, dates and notes", "🚀", "violet", "dots"], ["study", "Studying", "Exams, topics and a focus timer", "🎓", "yellow", "grid"], ["journal", "Journal", "A few lines a day", "📔", "pink", "glow"], ["lists", "Books and films", "What to read and watch, with your stars", "🍿", "red", "confetti"], ["meals", "Meals", "The week's dinners and the shopping", "🍲", "orange", "dots"]]
    .map(([name, title, line, icon, colour, cover]) => ({ id: name, title, line, icon, colour, cover }));

  const start = (push, { empty = false } = {}) => {
    if (empty) { pages = []; gone.length = 0; }
    const wait = (ms) => new Promise((done) => setTimeout(done, ms));
    const copy = (value) => JSON.parse(JSON.stringify(value));
    const of = (which) => { const p = pages.find((x) => x.id === which); if (!p) throw new Error("That page isn't there anymore."); return p; };
    const past = (p) => { if (!history.has(p.id)) history.set(p.id, { back: [], on: [] }); return history.get(p.id); };
    const can = (p) => ({ undo: past(p).back.length > 0, redo: past(p).on.length > 0 });
    const told = (p) => { p.rev += 1; p.updated = `${B.iso(new Date())}T${new Date().toTimeString().slice(0, 5)}`; push("page_changed", { id: p.id, rev: p.rev, card: B.card(copy(p)) }); };
    const put = (p, was) => { const rev = p.rev; for (const k of Object.keys(p)) delete p[k]; Object.assign(p, copy(was), { rev }); };
    const names = new WeakMap();  // what it was before a step -> the step's name
    const remember = (p) => { const was = copy(p); names.set(was, id("s")); past(p).back.push(was); past(p).on = []; };
    const step = (p) => { const back = past(p).back; return back.length ? names.get(back[back.length - 1]) || "first" : ""; };
    const hard = (p, op) => {  // what PageBook leaves to Abdoh
      const b = B.blockOf(p, op.block);
      if (!b) throw new Error("That part isn't there anymore.");
      if (op.op === "copy") { const twin = copy(b); twin.id = id("b"); p.blocks.splice(p.blocks.indexOf(b) + 1, 0, twin); }
      if (op.op === "turn") { const twin = { id: b.id, type: op.type, title: b.title }; if (["text", "callout"].includes(op.type)) twin.text = (b.items || []).map((i) => i.text).join("\n"); else if (op.type === "board" || op.type === "table") { const fresh = PageParts.fresh(op.type); twin.columns = fresh.columns; twin.items = (b.items || []).map((i) => (op.type === "board" ? { id: i.id, text: i.text, column: fresh.columns[i.done ? 2 : 0].id } : { id: i.id, cells: { [fresh.columns[0].id]: i.text } })); } else twin.items = (b.items || String(b.text || "").split("\n").map((text) => ({ id: id("i"), text }))).map((i) => ({ id: i.id, text: i.text || "" })); p.blocks[p.blocks.indexOf(b)] = twin; }
      const c = (b.columns || []).find((x) => x.id === op.column);
      if (op.op === "column.set") Object.assign(c, op.set);
      if (op.op === "column.remove") { b.columns.splice(b.columns.indexOf(c), 1); for (const i of b.items) if (i.column === c.id) i.column = b.columns[0].id; else if (i.cells) delete i.cells[c.id]; }
    };
    const change = (p, ops, by = "you") => { remember(p); for (const op of ops) if (!B.apply(p, op)) hard(p, op); p.by = by; told(p); };
    const write = async (text) => {  // Abdoh at work on a new page
      push("history", `You: Make me a page: ${text}`); push("status", "Thinking...");
      await wait(700);
      const made = page(text.length < 34 ? text.replace(/^(my|a|an|the) /i, "").replace(/^./, (c) => c.toUpperCase()) : "Your new page", { icon: "✨", colour: "violet", cover: "waves", about: `Made for: ${text}`, by: "abdoh", rev: 1 }, [
        block("callout", { icon: "👋", text: "Here is a start. Click anything to change it, or tell me what's missing." }),
        block("list", { title: "First steps", items: [todo("Write down what matters most", { due: day(0) }), todo("Choose a day for it"), todo("Tell one person about it")] }),
        block("goals", { title: "How far", width: "half", items: [{ text: "The first week", now: 1, target: 7, unit: "days", by: day(7), since: day(-1) }] }), block("habits", { title: "Every day", width: "half", items: [{ text: "Ten minutes", icon: "⏱️", days: [day(-1), day(0)] }] })]);
      for (let n = 0; n <= made.blocks.length; n += 1) { push("page_draft", { title: made.title, id: "", page: { ...copy(made), blocks: copy(made.blocks.slice(0, n)) }, show: true, where: "window" }); await wait(430); }
      pages.unshift(made);
      push("page_draft", { title: made.title, id: made.id, over: true, made: true, show: true, where: "window" });
      push("pages_changed", null); push("page_did", { id: made.id, what: "made", title: made.title, icon: made.icon, colour: made.colour });
      push("history", "Abdoh: Your page is ready. What should I add?"); push("status", "Waiting for 'Hey Abdoh'");
    };
    const answer = async (text, p) => {
      push("history", `You: ${text}`); push("status", "Thinking...");
      await wait(900);
      const list = p.blocks.find((b) => b.type === "list");
      if (/add|put/i.test(text) && list) { change(p, [{ op: "item.add", block: list.id, item: { id: B.newId(), text: text.replace(/.*?(?:add|put) /i, "").replace(/ (to|on) .*$/i, "").replace(/^./, (c) => c.toUpperCase()) } }], "abdoh"); push("page_did", { id: p.id, what: "changed", step: step(p), title: p.title, icon: p.icon, colour: p.colour }); push("history", "Abdoh: It's on the list."); } else push("history", "Abdoh: You have two things for today, and one that's late: the invoice for Lina. Shall I write to Lina?");
      push("status", "Waiting for 'Hey Abdoh'");
    };
    const due = () => pages.filter((p) => !p.put_away).flatMap((p) => Object.entries(B.dated(p)).flatMap(([on, list]) => list.filter((w) => !w.done && !w.more && on <= day(14) && (on >= day(0) || w.type === "list")).map((w) => ({ day: on + (w.time ? `T${w.time}` : ""), text: p.private ? "Something private" : w.text, kind: w.type, page: p.id, block: w.block, item: w.item, title: p.title, icon: p.icon, colour: p.colour })))).sort((a, b) => (a.day < b.day ? -1 : 1));
    const ofStarter = (s) => page(s.title, { icon: s.icon, colour: s.colour, cover: s.cover, about: s.line, rev: 1 }, [
      block("list", { title: "To start with", items: [todo("The first one", { due: day(0) }), todo("And what comes after it")] }),
      block("goals", { title: "How far", width: "half", items: [{ text: "The first week", now: 1, target: 7, unit: "days", by: day(7), since: day(-1) }] }),
      block("app", { title: "Focus", width: "half", height: 120, html: "<button id='go'>Start</button><script>document.getElementById('go').onclick = (e) => { e.target.textContent = 'Running'; page.save({ on: 1 }); };</script>" })]);
    const does = {
      all: () => ({ cards: pages.map((p) => B.card(copy(p))), deleted: gone.length, starters: STARTERS, allowed: true }),
      get: (which) => ({ page: copy(of(which)), can: can(of(which)), busy: [] }),
      change: (which, ops) => { const p = of(which); change(p, copy(ops)); return { rev: p.rev, made: [], can: can(p), step: step(p) }; },
      make: (what) => { const s = STARTERS.find((x) => x.id === what), made = s ? ofStarter(s) : page("New page", { icon: "📄", rev: 1 }, []); pages.unshift(made); push("pages_changed", null); return { page: copy(made), can: can(made), busy: [] }; },
      sample: (what) => { const s = STARTERS.find((x) => x.id === what); if (!s) throw new Error("That ready-made page isn't there."); return { page: { ...ofStarter(s), id: "" } }; },
      paste: (text, title) => { const made = page(title || "From text", { icon: "📄", rev: 1 }, [block("text", { text })]); pages.unshift(made); push("pages_changed", null); return { page: copy(made), can: can(made), busy: [] }; },
      undo: (which, only) => { const p = of(which), h = past(p); if (!h.back.length) throw new Error("Nothing to undo."); if (only && only !== step(p)) throw new Error("The page changed since then. Open it, and take it back with Undo."); h.on.push(copy(p)); put(p, h.back.pop()); told(p); return { rev: p.rev, can: can(p) }; },
      redo: (which) => { const p = of(which), h = past(p); if (!h.on.length) throw new Error("Nothing to do again."); h.back.push(copy(p)); put(p, h.on.pop()); told(p); return { rev: p.rev, can: can(p) }; },
      copy: (which) => { const twin = { ...copy(of(which)), id: id("p"), pinned: false }; twin.title += " (copy)"; pages.splice(pages.indexOf(of(which)) + 1, 0, twin); push("pages_changed", null); return { page: copy(twin) }; },
      arrange: (order) => { pages.sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id)); push("pages_changed", null); return {}; },
      delete: (which) => { const p = of(which); pages = pages.filter((x) => x !== p); gone.unshift({ ...p, deleted: `${day(0)}T10:00` }); push("pages_changed", null); return { id: p.id, title: p.title }; },
      deleted: () => ({ pages: gone.map((p) => ({ id: p.id, title: p.title, icon: p.icon || "", deleted: p.deleted })) }),
      restore: (which) => { const at = gone.findIndex((p) => p.id === which), [p] = gone.splice(at, 1); pages.unshift(p); push("pages_changed", null); return { page: copy(p) }; },
      forget: (which) => { gone.splice(gone.findIndex((p) => p.id === which), 1); return {}; },
      versions: (which) => ({ versions: past(of(which)).back.slice(-6).reverse().map((p, n) => ({ rev: n, at: p.updated, by: p.by, title: p.title, parts: p.blocks.length })) }),
      back_to: (which, rev) => { const p = of(which), h = past(p), was = h.back.slice(-6).reverse()[rev]; remember(p); put(p, was); told(p); return { page: copy(p), can: can(p), busy: [], step: step(p) }; },
      picture: () => { throw new Error("The demo has no pictures."); }, add_picture: () => { throw new Error("The demo keeps no pictures."); },
      refresh: () => ({ busy: [] }), glance: () => ({ ready: true }), seen: () => ({}), coming: () => ({ items: due() }),
      find: (text) => { const words = text.toLowerCase().split(/\s+/); return { pages: pages.filter((p) => words.every((w) => JSON.stringify(p).toLowerCase().includes(w))).map((p) => { const line = p.blocks.flatMap((b) => [b.title || "", ...(b.items || []).map((i) => i.text || Object.values(i.cells || {}).join(" · ")), ...(b.text || "").split("\n")]).find((l) => l.toLowerCase().includes(words[0])); return { id: p.id, line: p.private || p.title.toLowerCase().includes(words[0]) ? "" : line || "" }; }) }; },
      text: (which) => ({ title: of(which).title, text: of(which).blocks.map((b) => `## ${b.title || ""}\n${(b.items || []).map((i) => `- ${i.text || ""}`).join("\n")}${b.text || ""}`).join("\n\n") }),
      ask: (text, which) => { if (which) answer(text, of(which)); else write(text); return {}; },
    };
    // for scripts/check_mypages.py: Abdoh changes a page; the disk is full
    start.push = push;
    start.outside = (title, ops) => change(pages.find((p) => p.title === title), ops, "abdoh");
    start.page = (title) => copy(pages.find((p) => p.title === title) || null);
    return async (what, ...args) => { if (start.slow) await wait(start.slow); if (start.broken && ["change", "ask"].includes(what)) return { ok: false, error: "That couldn't be saved. Is the disk full?" }; try { return { ok: true, ...does[what](...args) }; } catch (e) { return { ok: false, error: e.message }; } };
  };
  return start;
})();
