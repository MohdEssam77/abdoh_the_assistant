/* My pages (ABDOH_EPIC_29.md): say or type what you want to keep, and Abdoh makes a page of it. Here
   are their cards, what's due on all of them, and the one that's open, over the whole window. The
   page itself is drawn by pageview.js, loaded when this page is first shown. */
"use strict";

(() => {
  const IDEAS = ["My to-do list", "My goals for this year, with how far I am", "Habits I want to build", "What I spend each month, with a chart", "Our trip to Lisbon in May", "Books to read, with stars",
    "My exams and what to study when", "Dinner ideas and the shopping list", "Workouts and my weights", "Birthdays and gift ideas", "A wheel that decides what's for dinner", "My job applications on a board", "The weather and the news each morning", "Words I'm learning in Spanish", "Watering my plants"];
  const SORTS = { mine: "My order", new: "Last changed", name: "By name" };
  const content = () => $("#pages-content");
  const P = (what, ...args) => call("pages", what, ...args);
  const shown = () => App.current === "pages";

  let data = null;  // {cards, deleted, starters, allowed}
  let due = null, find = "", found = null, tag = "", away = false, view = null, layer = null, came = null;
  let waiting = null;  // what you asked a page for, until it comes: {text, said}
  let asking = 0, ready = null;
  const kit = () => (ready = ready || Promise.all([need("pagebook.js"), need("pagekit.js"), need("markdown.js")]).then(() => need("pageparts.js")).then(() => need("pageview.js")).catch((e) => { ready = null; throw e; }));

  /* ---------- what's there ---------- */

  async function load() {
    const mine = (asking += 1);
    try { await kit(); } catch (e) { toast("My pages didn't load. Open it again.", true); return; }
    const [got, soon] = await Promise.all([P("all"), P("coming")]);
    if (mine !== asking || !got) return;  // asked again meanwhile: that one counts
    if (!got.ok) { toast(got.error, true); return; }
    data = got;
    due = soon && soon.ok ? soon.items : [];
    draw();
  }
  let loadTimer = 0;
  const soon = () => { clearTimeout(loadTimer); if (shown()) loadTimer = setTimeout(load, 120); else data = null; };

  const ordered = () => {
    const by = store("abdoh.pages.sort") || "mine", cards = [...data.cards];
    if (by === "new") cards.sort((a, b) => b.updated.localeCompare(a.updated));
    if (by === "name") cards.sort((a, b) => a.title.localeCompare(b.title, undefined, { sensitivity: "base", numeric: true }));
    return [...cards.filter((c) => c.pinned), ...cards.filter((c) => !c.pinned)];
  };

  /* ---------- the page with the cards ---------- */

  const part = (name, ...inside) => el("section", { "data-part": name, class: `mp-${name}` }, ...inside);

  function draw() {
    const box = content();
    if (!box || !data) return;
    if (!box.childElementCount) {
      box.append(el("div", { class: "page-head" }, el("h1", {}, "My pages"), el("p", {}, brief("Pages of your own, made by asking. || A to-do list, goals, a budget, a trip, a little app: say what you want to keep, and Abdoh builds the page. Change it by clicking in it, or by telling Abdoh. In any conversation it knows what's on them.", "My pages"))),
        part("ask"), part("today"), part("cards"));
      drawAsk();
    }
    drawWaiting();
    drawToday();
    drawCards();
    pageTools("pages");
  }

  function drawAsk() {
    const box = el("textarea", { rows: 1, id: "mp-ask", placeholder: "What should this page be?", "aria-label": "What should this page be?", maxlength: 4000 });
    const go = el("button", { class: "btn primary", type: "button", disabled: true, onclick: () => make(box.value) }, "Make it");
    const size = () => { box.style.height = "auto"; box.style.height = `${Math.min(box.scrollHeight, 180)}px`; go.disabled = !box.value.trim(); store("abdoh.pages.draft", box.value); };
    box.value = store("abdoh.pages.draft") || "";
    box.addEventListener("input", size);
    box.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); make(box.value); } });
    const mic = el("button", { class: "mp-mic", type: "button", title: "Say it", "aria-label": "Say it", html: PageKit.icon("mic"), onclick: () => call("talk") });
    const start = Math.floor(Math.random() * IDEAS.length), ideas = Array.from({ length: 4 }, (_, n) => IDEAS[(start + n) % IDEAS.length]);
    $(".mp-ask").replaceChildren(el("div", { class: "mp-box" }, mic, box, go),
      el("div", { class: "mp-ideas" }, ideas.map((text) => el("button", { class: "mp-idea", type: "button", onclick: () => { box.value = text; size(); box.focus(); } }, text)),
        el("button", { class: "mp-idea more", type: "button", onclick: starters }, "Ready-made ones"), el("button", { class: "mp-idea more", type: "button", onclick: () => begin(null) }, "An empty page")), el("div", { class: "mp-wait", hidden: true }));
    setTimeout(size);
  }

  async function make(text) {
    text = text.trim();
    if (!text || waiting) return;
    waiting = { text, said: "" };
    drawWaiting();
    const done = await P("ask", text);
    if (!done || !done.ok) { waiting = null; drawWaiting(); if (done) toast(done.error, true); return; }
    const box = $("#mp-ask");
    if (box && box.value.trim() === text) { box.value = ""; box.dispatchEvent(new Event("input")); }
  }
  function drawWaiting() {
    const box = $(".mp-wait");
    if (!box) return;
    box.hidden = !waiting;
    box.replaceChildren(...(waiting ? [el("span", { class: "mp-wait-dot", "aria-hidden": "true" }), el("div", { role: "status" }, el("b", {}, waiting.said || "Abdoh is thinking about your page…"), el("small", {}, waiting.text)),
      el("button", { class: "btn small ghost", type: "button", onclick: () => { if (!waiting.said) call("stop_speaking"); waiting = null; drawWaiting(); } }, waiting.said ? "OK" : "Stop")] : []));
  }

  async function begin(name, from = null) {  // a ready-made one, an empty one, or from your text
    const made = from ? await P("paste", from.text, from.title) : await P("make", name);
    if (!made) return false;
    if (!made.ok) { toast(made.error, true); return false; }
    await open(made.page.id);
    return true;
  }
  function starters() {
    const dialog = openModal({ title: "Ready-made pages", wide: true, body: el("div", { class: "mp-starters" }, data.starters.map((s) => el("button", { class: "mp-starter", type: "button", style: PageKit.paint(s.colour), onclick: () => { dialog.close(); begin(s.id); } },
      el("i", { class: "pv-cover", "data-cover": s.cover || "glow" }), el("span", { class: "mp-face" }, s.icon), el("b", {}, s.title), el("small", {}, s.line)))) });
  }
  function fromText() {
    const title = el("input", { class: "input", placeholder: "Its name", "aria-label": "Its name", maxlength: 120 });
    const text = el("textarea", { class: "input", rows: 10, placeholder: "- [ ] A to-do\n- [ ] Another one\n\n# A heading\nWords…", "aria-label": "The text" });
    const file = el("input", { type: "file", accept: ".md,.markdown,.txt,.csv,text/plain", hidden: true });
    file.addEventListener("change", async () => { const f = file.files[0]; if (!f) return; if (f.size > 1000000) { toast("That file is too big for a page.", true); return; } text.value = await f.text(); title.value = title.value || f.name.replace(/\.[^.]+$/, ""); });
    const ok = async () => { if (!text.value.trim()) { text.focus(); return; } if (await begin("", { text: text.value, title: title.value.trim() })) dialog.close(); };
    const dialog = openModal({ title: "A page from text you have", body: el("div", {}, el("div", { class: "field" }, title), el("div", { class: "field" }, text), file), actions: [el("button", { class: "btn", type: "button", onclick: () => file.click() }, "Open a file"), el("div", { class: "spacer" }), el("button", { class: "btn primary", type: "button", onclick: ok }, "Make the page")] });
  }

  /* What's late, today and in the next days, from all of them: tick it right here. */
  function drawToday() {
    const box = $(".mp-today");
    if (!box) return;
    const now = PageBook.today(), near = PageBook.iso(PageBook.addDays(PageBook.dayOf(now), 7));
    const list = (due || []).filter((d) => d.day.slice(0, 10) <= near);
    box.hidden = !list.length;
    if (!list.length) { box.replaceChildren(); return; }
    const folded = store("abdoh.pages.today") === "folded", most = 6, late = list.filter((d) => d.day.slice(0, 10) < now).length, today = list.filter((d) => d.day.slice(0, 10) === now).length;
    const sum = [late ? `${late} late` : "", today ? `${today} today` : "", list.length - late - today ? `${list.length - late - today} this week` : ""].filter(Boolean).join(" · ");
    const row = (d) => {
      const day = d.day.slice(0, 10), can = d.kind === "list" || d.kind === "board";
      return el("li", { style: PageKit.paint(d.colour) },
        can ? el("button", { class: "pp-tick", type: "button", role: "checkbox", "aria-checked": "false", "aria-label": `Done: ${d.text}`, html: PageKit.icon("check"), onclick: (e) => tickDue(d, e.currentTarget) }) : el("span", { class: "mp-today-dot", "aria-hidden": "true" }),
        el("button", { class: "mp-today-text", type: "button", onclick: () => open(d.page) }, d.text, el("small", {}, `${d.icon || ""} ${d.title}`.trim())), el("span", { class: `pp-chip due${day < now ? " late" : day === now ? " today" : ""}` }, PageBook.sayDay(d.day)));
    };
    const all = box.dataset.all === "1";
    box.replaceChildren(el("button", { class: "mp-today-head", type: "button", "aria-expanded": String(!folded), onclick: () => { store("abdoh.pages.today", folded ? "open" : "folded"); drawToday(); } }, el("h2", {}, "Due on your pages"), el("span", {}, sum), el("span", { class: "mp-fold", html: PageKit.icon("fold") })),
      folded ? null : el("ul", {}, (all ? list : list.slice(0, most)).map(row)), !folded && list.length > most ? el("button", { class: "link-btn", type: "button", onclick: () => { box.dataset.all = all ? "" : "1"; drawToday(); } }, all ? "Fewer" : `${list.length - most} more`) : null);
  }
  async function tickDue(d, button) {
    button.classList.add("on");
    button.disabled = true;
    let op = { op: "item.set", block: d.block, item: d.item, set: { done: true } };
    if (d.kind === "board") {
      const got = await P("get", d.page), block = got && got.ok && PageBook.blockOf(got.page, d.block);
      op = block ? { op: "item.move", block: d.block, item: d.item, column: PageBook.lastColumn(block), before: null } : null;
    }
    const done = op && await P("change", d.page, [op]);
    if (done && done.ok) { undoNote("Done.", () => P("undo", d.page)); return; }  // the event draws it again
    button.classList.remove("on");
    button.disabled = false;
    if (done) toast(done.error, true);
  }

  /* ---------- the cards ---------- */

  function drawCards() {
    const box = $(".mp-cards");
    if (!box) return;
    const all = ordered(), tags = [...new Set(all.flatMap((c) => c.tags || []))].sort((a, b) => a.localeCompare(b)), gone = all.filter((c) => c.put_away);
    if (tag && !tags.includes(tag)) tag = "";
    if (away && !gone.length) away = false;
    let bar = box.querySelector(".toolbar");
    if (!bar) {
      const search = el("input", { type: "search", placeholder: "Search your pages", "aria-label": "Search your pages", autocomplete: "off", spellcheck: "false" });
      let wait = 0;
      search.addEventListener("input", () => { clearTimeout(wait); wait = setTimeout(() => look(search.value), 160); });
      bar = el("div", { class: "toolbar" }, el("label", { class: "search", html: svg("search") }, search), el("div", { class: "mp-tags" }), el("button", { class: "btn mp-sort", type: "button", title: "Their order", onclick: (e) => PageKit.menu(e.currentTarget, Object.entries(SORTS).map(([name, label]) => ({ label, on: (store("abdoh.pages.sort") || "mine") === name, run: () => { store("abdoh.pages.sort", name); drawCards(); } })), { label: "Their order" }) }),
        el("button", { class: "icon-btn", type: "button", title: "More", "aria-label": "More", html: PageKit.icon("dots"), onclick: (e) => PageKit.menu(e.currentTarget, [{ icon: "note", label: "A page from text you have", run: fromText }, { icon: "app", label: "Ready-made pages", run: starters },
          data.cards.some((c) => c.put_away) ? { icon: "eye", label: away ? "Back to your pages" : "The ones you put away", run: () => { away = !away; drawCards(); } } : undefined, { icon: "trash", label: "Deleted pages", hint: data.deleted ? `${data.deleted} ${data.deleted === 1 ? "page" : "pages"}` : "None", off: !data.deleted, run: bin }].filter(Boolean), { label: "More" }) }));
      box.append(bar, el("p", { class: "mp-note", hidden: true }), el("div", { class: "mp-grid" }), el("div", { class: "empty-state", hidden: true }));
    }
    bar.hidden = !all.length && !data.deleted;
    bar.querySelector(".mp-sort").textContent = SORTS[store("abdoh.pages.sort") || "mine"];
    bar.querySelector(".mp-tags").replaceChildren(...tags.slice(0, 12).map((t) => el("button", { class: `mp-tag${t === tag ? " on" : ""}`, type: "button", "aria-pressed": String(t === tag), onclick: () => { tag = t === tag ? "" : t; drawCards(); } }, t)));
    const note = box.querySelector(".mp-note");
    note.hidden = data.allowed && !away;
    note.replaceChildren(away ? "The ones you put away. They don't remind you, and aren't in “Due on your pages”. " : "Abdoh may not read or change your pages now. ", el("button", { class: "link-btn", type: "button", onclick: () => { if (away) { away = false; drawCards(); } else showPage("permissions"); } }, away ? "Back" : "Allow it in Permissions"));
    const hits = found && new Map(found.map((f) => [f.id, f.line]));
    const list = all.filter((c) => Boolean(c.put_away) === away && (!tag || (c.tags || []).includes(tag)) && (!hits || hits.has(c.id)));
    const grid = box.querySelector(".mp-grid"), had = document.activeElement && document.activeElement.closest(".mp-card") ? [document.activeElement.closest(".mp-card").dataset.id, document.activeElement.dataset.k] : null;
    const old = new Map([...grid.children].map((n) => [n.dataset.id, n]));
    grid.replaceChildren(...list.map((c) => { const was = JSON.stringify([c, hits && hits.get(c.id), PageBook.today()]), one = old.get(c.id); if (one && one.was === was) return one; const fresh = card(c, hits && hits.get(c.id)); fresh.was = was; return fresh; }));
    if (had && !grid.contains(document.activeElement)) { const again = grid.querySelector(`[data-id="${had[0]}"] ${had[1] ? `[data-k="${CSS.escape(had[1])}"]` : ".mp-open"}`); if (again) again.focus({ preventScroll: true }); }
    const empty = box.querySelector(".empty-state");
    empty.hidden = Boolean(list.length);
    if (!list.length) empty.replaceChildren(...(all.length ? [el("h2", {}, "Nothing found"), el("p", {}, "No page has these words.")] : [el("h2", {}, "No pages yet"), el("p", {}, "Say what you want to keep, above. Or start with one of these:"), el("div", { class: "mp-starters few" }, data.starters.slice(0, 6).map((s) => el("button", { class: "mp-starter", type: "button", style: PageKit.paint(s.colour), onclick: () => begin(s.id) }, el("i", { class: "pv-cover", "data-cover": s.cover || "glow" }), el("span", { class: "mp-face" }, s.icon), el("b", {}, s.title), el("small", {}, s.line)))), el("button", { class: "link-btn", type: "button", onclick: starters }, "All ready-made ones")]));
  }
  let looking = 0;
  async function look(text) {
    const mine = (looking += 1);
    find = text.trim();
    if (!find) { found = null; drawCards(); return; }
    const got = await P("find", find);
    if (mine !== looking || !got || !got.ok) return;
    found = got.pages;
    drawCards();
  }

  const number = (n) => PageBook.sayNumber(n);
  function card(c, hit) {
    const bits = [c.late ? [`${c.late} late`, "late"] : null, c.today ? [`${c.today} today`, "today"] : null, c.left || c.done ? [c.left ? `${c.left - (c.late || 0) - (c.today || 0) > 0 || !(c.late || c.today) ? `${c.left} to do` : ""}` : "All done", c.left ? "" : "good"] : null].filter((b) => b && b[0]);
    const node = el("article", { class: `mp-card${c.pinned ? " pinned" : ""}${c.private ? " private" : ""}`, "data-id": c.id, "data-size": c.size || "", style: PageKit.paint(c.colour) },
      el("div", { class: "pv-cover", "data-cover": c.picture ? "photo" : c.cover || "glow" }),
      el("div", { class: "mp-top" }, el("span", { class: "mp-face" }, c.icon || [...c.title][0]), c.ring == null ? null : el("span", { class: "mp-ring", title: `${Math.round(c.ring * 100)}% done`, html: PageParts.ring(c.ring, 46) })),
      el("button", { class: "mp-open", type: "button", onclick: () => open(c.id, node) }, el("b", {}, c.title), c.pinned ? el("i", { class: "mp-pin", title: "Pinned", html: PageKit.icon("pin") }) : null, c.private ? el("i", { class: "mp-pin", title: "Private", html: PageKit.icon("lock") }) : null),
      bits.length ? el("p", { class: "mp-bits" }, bits.map(([text, cls]) => el("span", { class: cls }, text))) : null,
      hit ? el("p", { class: "mp-hit" }, hit) : c.private ? el("p", { class: "mp-hit" }, "Private: open it to see it.") : c.peek.length ? el("ul", { class: "mp-peek" }, c.peek.map((p) => peek(c, p))) : el("p", { class: "mp-hit" }, c.about || ""),
      el("footer", {}, (c.tags || []).slice(0, 3).map((t) => el("span", { class: "mp-chip" }, t)), el("span", { class: "spacer" }), el("span", { class: "mp-when" }, `${c.by === "abdoh" ? "Abdoh, " : c.by === "phone" ? "Phone, " : ""}${ago(c.updated)}`),
        el("button", { class: "pp-key", type: "button", "data-k": "menu", title: "Its menu", "aria-label": `The menu of ${c.title}`, html: PageKit.icon("dots"), onclick: (e) => PageKit.menu(e.currentTarget, menuOf(c), { label: c.title }) })));
    if (c.picture) PageKit.picture(P, c.picture).then((src) => { node.querySelector(".pv-cover").style.backgroundImage = `url("${src}")`; }, () => {});
    node.addEventListener("click", (e) => { if (!e.target.closest("button, a, input")) open(c.id, node); });
    node.addEventListener("pointerdown", (e) => {
      if (e.pointerType === "touch" || e.target.closest("button:not(.mp-open), input, a") || (store("abdoh.pages.sort") || "mine") !== "mine" || found || tag) return;
      PageKit.drag(e, node, { items: () => [...$(".mp-grid").children], zones: () => [$(".mp-grid")], grid: true, scroll: $("#page-pages .scroll"), drop: ({ before }) => {
        const ids = ordered().map((x) => x.id).filter((id) => id !== c.id), at = before ? ids.indexOf(before.dataset.id) : ids.length;
        ids.splice(at, 0, c.id);
        arrange(ids);
      } });
    });
    return node;
  }
  async function arrange(ids) {
    const was = data.cards;
    data.cards = ids.map((id) => was.find((c) => c.id === id)).filter(Boolean);
    drawCards();
    const done = await P("arrange", ids);
    if (!done || !done.ok) { data.cards = was; drawCards(); if (done) toast(done.error, true); }
  }

  function peek(c, p) {
    const change = async (op, e) => {
      const button = e.currentTarget;
      button.disabled = true;
      const done = await P("change", c.id, [op]);
      button.disabled = false;
      if (done && !done.ok) toast(done.error, true);  // the event draws the card again
    };
    const key = `${p.block}/${p.item || ""}`, where = { block: p.block, item: p.item };
    if (p.kind === "list" && !p.plain) return el("li", { class: p.done ? "done" : "" }, el("button", { class: `pp-tick${p.done ? " on" : ""}`, type: "button", role: "checkbox", "data-k": key, "aria-checked": String(Boolean(p.done)), "aria-label": p.text || "To-do", html: PageKit.icon("check"), onclick: (e) => change({ op: "item.set", ...where, set: { done: !p.done } }, e) }), el("span", {}, p.text || "…"),
      p.due && !p.done ? el("small", { class: p.due.slice(0, 10) < PageBook.today() ? "late" : p.due.slice(0, 10) === PageBook.today() ? "today" : "" }, PageBook.sayDay(p.due)) : null);
    if (p.kind === "goals") return el("li", { class: "goal" }, el("span", {}, p.text || "…"), p.target == null ? null : el("small", {}, `${number(p.now)} / ${number(p.target)} ${p.unit || ""}`), p.target == null ? null : el("i", { class: "pp-bar" }, el("i", { style: `width:${(p.share || 0) * 100}%` })));
    if (p.kind === "habits") { const on = p.week[6]; return el("li", {}, el("button", { class: `pp-tick round${on ? " on" : ""}`, type: "button", role: "checkbox", "data-k": key, "aria-checked": String(on), "aria-label": `${p.text}, today`, html: PageKit.icon("check"), onclick: (e) => change({ op: "mark", ...where, day: PageBook.today(), on: !on }, e) }), el("span", {}, p.text || "…"), el("span", { class: "mp-week", "aria-hidden": "true" }, p.week.map((w) => el("i", { class: w ? "on" : "" })))); }
    if (p.kind === "numbers") return el("li", {}, el("span", {}, p.text || "…"), el("b", {}, `${number(p.value)} ${p.unit || ""}`.trim()));
    if (p.kind === "countdown") return el("li", {}, el("span", {}, p.text || "…"), el("b", {}, p.left === 0 ? "Today" : `${p.left} ${p.left === 1 ? "day" : "days"}`));
    if (p.rows != null) return el("li", { class: "plain" }, el("span", {}, p.text), el("small", {}, `${p.rows} ${p.rows === 1 ? "row" : "rows"}`));
    return el("li", { class: "plain" }, el("span", {}, p.text || "…"), p.due ? el("small", {}, PageBook.sayDay(p.due)) : null);
  }
  function ago(at) {
    const minutes = (Date.now() - new Date(at)) / 60000;
    if (!(minutes >= 0)) return "just now";
    return minutes < 2 ? "just now" : minutes < 60 ? `${Math.round(minutes)} min ago` : minutes < 1440 && PageBook.iso(new Date(at)) === PageBook.today() ? `${String(at).slice(11, 16)}` : PageBook.sayDay(at.slice(0, 10)).toLowerCase() === "yesterday" ? "yesterday" : PageBook.sayDay(at.slice(0, 10));
  }

  /* ---------- what's done with a whole page ---------- */

  const set = async (id, changes) => { const done = await P("change", id, [{ op: "page", set: changes }]); if (done && !done.ok) toast(done.error, true); };
  function undoNote(text, run) {
    const node = el("div", { class: "toast with-action", role: "status" }, el("span", {}, text), el("button", { class: "btn small", type: "button", onclick: async () => { node.remove(); const done = await run(); if (done && done.ok === false) toast(done.error, true); } }, "Undo"));
    $("#toasts").append(node);
    setTimeout(() => node.remove(), 8000);
  }
  async function remove(c) {
    const done = await P("delete", c.id);
    if (!done) return;
    if (!done.ok) { toast(done.error, true); return; }
    if (view && view.id() === c.id) close();
    undoNote(`“${c.title}” deleted.`, () => P("restore", c.id));
  }
  async function copy(c) {
    const done = await P("copy", c.id);
    if (done && !done.ok) toast(done.error, true);
    else if (done) toast(`“${done.page.title}” is there.`);
  }
  async function copyText(c) {
    const got = await P("text", c.id);
    if (!got || !got.ok) { if (got) toast(got.error, true); return; }
    try { await navigator.clipboard.writeText(`# ${got.title}\n\n${got.text}`); toast("Copied as text."); } catch (e) { toast("It couldn't be copied.", true); }
  }
  async function save(c, cards) {
    const done = await call("pages_save", c.id, cards);
    if (!done) return;
    if (done.ok) toast("Saved in Documents → Abdoh → Pages.");
    else if (done.print) window.print();
    else toast(done.error, true);
  }
  const after = (c) => [
    { icon: "copy", label: "Duplicate", run: () => copy(c) },
    { icon: "save", label: "Save or copy it", more: () => [...(view && view.id() === c.id ? [{ icon: "picture", label: "As a PDF", hint: "As it looks", run: () => pdf(c) }] : []), { icon: "note", label: "As a text file", hint: "Markdown", run: () => save(c) }, { icon: "copy", label: "Copy its text", run: () => copyText(c) }] },
    { icon: "eye", label: c.put_away ? "Take it back" : "Put it away", hint: c.put_away ? "" : "Out of sight, not deleted", run: async () => { await set(c.id, { put_away: !c.put_away }); if (!c.put_away) { if (view && view.id() === c.id) close(); undoNote(`“${c.title}” is put away.`, () => P("change", c.id, [{ op: "page", set: { put_away: false } }])); } } },
    null, { icon: "trash", label: "Delete", danger: true, run: () => remove(c) }];
  const menuOf = (c) => [
    { icon: "next", label: "Open", run: () => open(c.id) },
    { icon: "pin", label: c.pinned ? "Unpin" : "Pin it", run: () => set(c.id, { pinned: !c.pinned }) },
    { icon: "app", label: "Size of its card", more: () => [["", "Normal"], ["wide", "Wide"], ["tall", "Tall"], ["big", "Big"]].map(([size, label]) => ({ label, on: (c.size || "") === size, run: () => set(c.id, { size }) })) },
    PageKit.swatches(c.colour, (colour) => { PageKit.closeMenu(); set(c.id, { colour }); }, "Abdoh's green"), null, ...after(c)];

  async function bin() {
    const got = await P("deleted");
    if (!got || !got.ok) { if (got) toast(got.error, true); return; }
    const body = el("div", { class: "mp-bin" });
    const fill = (pages) => body.replaceChildren(...(pages.length ? pages.map((p) => el("div", { class: "row" }, el("div", { class: "label" }, el("b", {}, `${p.icon} ${p.title}`.trim()), el("small", {}, `Deleted ${ago(p.deleted)}`)),
      el("button", { class: "btn small", type: "button", onclick: async () => { const done = await P("restore", p.id); if (done && done.ok) fill(pages.filter((x) => x !== p)); else if (done) toast(done.error, true); } }, "Bring back"),
      el("button", { class: "btn small ghost", type: "button", onclick: async () => { if (!(await confirmBox(`“${p.title}” goes for good.`, "Delete for good", true))) return; const done = await P("forget", p.id); if (done && done.ok) { fill(pages.filter((x) => x !== p)); soon(); } else if (done) toast(done.error, true); } }, "For good"))) : [el("p", { class: "muted" }, "Nothing here.")]));
    fill(got.pages);
    openModal({ title: "Deleted pages", body: el("div", {}, el("p", { class: "muted" }, "They wait here for 30 days."), body) });
  }

  /* The page as it looks, for the PDF: its own styles go along, always the light ones. */
  function styles() {
    const rules = [];
    for (const sheet of document.styleSheets) {
      const name = String(sheet.href || "").split("/").pop().split("?")[0];
      if (name !== "pages.css" && name !== "app.css") continue;
      for (const rule of sheet.cssRules) {
        if (!(rule instanceof CSSStyleRule) || rule.selectorText.includes("data-theme")) continue;
        if (name === "pages.css" || rule.selectorText === ":root") rules.push(rule.cssText);
      }
    }
    return rules.join("\n");
  }
  async function pdf(c) {
    const sheet = view.node.querySelector(".pv-sheet").cloneNode(true);
    sheet.querySelectorAll("button:not(.pp-chip):not(.pp-pill):not(.pp-tick):not(.pp-day):not(.pp-event):not(.pp-cell-date):not(.pp-until-face):not(.pp-habit-face):not(.pp-callout-face):not(.pv-icon):not(.pp-entry-day):not(.pp-mood), iframe, .pb-side, .pb-tools, .pv-end, .pp-hint, [data-ph]:empty").forEach((n) => n.remove());
    sheet.querySelectorAll("button, textarea").forEach((n) => { const span = el("span", { class: n.className, style: n.getAttribute("style") || null }); span.append(...(n.value ? [n.value] : n.childNodes)); n.replaceWith(span); });
    sheet.querySelectorAll("[contenteditable]").forEach((n) => n.removeAttribute("contenteditable"));
    toast("Making the PDF…");
    const look = [...view.node.attributes].filter((a) => a.name.startsWith("data-")).map((a) => `${a.name}="${a.value}"`).join(" ");
    await save(c, [`<style>${styles().replace(/<\//g, "<\\/")}</style><div class="pv print" ${look} style="${view.node.getAttribute("style") || ""}">${new XMLSerializer().serializeToString(sheet)}</div>`]);
  }

  /* ---------- one that's open, over the whole window ---------- */

  async function stage(from) {
    await kit();
    if (!layer) {
      layer = el("div", { class: "pg-layer", role: "region", "aria-label": "Your page" });
      view = PageView.open({ host: layer, call: P, toast, link: (url) => call("open_link", url), talk: () => call(App.status === "Thinking..." || App.status === "Speaking" ? "stop_speaking" : "talk"), back: close, undo: undoNote, goTo,
        pick: () => call("pages_pick_picture"), more: (page) => after(page) });
      layer.addEventListener("dragover", (e) => { if ([...e.dataTransfer.types].includes("Files")) e.preventDefault(); });
      layer.addEventListener("drop", dropped);
      layer.addEventListener("paste", (e) => { const file = [...(e.clipboardData || { files: [] }).files].find((f) => f.type.startsWith("image/")); if (file) { e.preventDefault(); picture(file); } });
    }
    if (!layer.isConnected) {
      came = document.activeElement;
      document.body.append(layer);
      document.body.classList.add("page-open");
      const r = from && from.isConnected && !PageKit.still() ? from.getBoundingClientRect() : null;
      if (r) layer.animate([{ clipPath: `inset(${r.top}px ${innerWidth - r.right}px ${innerHeight - r.bottom}px ${r.left}px round 20px)`, opacity: 0.6 }, { clipPath: "inset(0 0 0 0 round 0px)", opacity: 1 }], { duration: 300, easing: "cubic-bezier(.2,.8,.2,1)" });
      else if (!PageKit.still()) layer.animate([{ opacity: 0, transform: "scale(.985)" }, { opacity: 1, transform: "none" }], { duration: 180, easing: "ease-out" });
    }
    return view;
  }
  async function open(id, from = null) {
    let page;
    try { page = await stage(from); } catch (e) { toast("The page didn't load. Open it again.", true); return; }
    if (!shown()) showPage("pages");
    P("seen", id);
    const there = await page.show(id);
    if (there === false && (!page.id() || page.drafting())) close();
    else if (there && !layer.contains(document.activeElement)) page.node.querySelector(".pv-scroll").focus({ preventScroll: true });
  }
  function close() {
    if (!layer || !layer.isConnected) return;
    const id = view.id();
    if (view.drafting()) hushed = true;  // it's written on, out of sight
    view.leave();
    layer.remove();
    document.body.classList.remove("page-open");
    P("seen", "");
    if (shown()) { if (data) draw(); const node = id && $(`.mp-card[data-id="${id}"] .mp-open`); if (node) node.focus({ preventScroll: true }); else if (came && came.isConnected) came.focus({ preventScroll: true }); }
    came = null;
  }
  async function goTo(title) {
    const all = data || await P("all"), wanted = title.trim().toLowerCase();
    const one = all && all.ok && all.cards.find((c) => c.title.toLowerCase() === wanted);
    if (one) open(one.id); else toast(`You have no page called “${title}”.`);
  }

  const isOpen = () => Boolean(layer && layer.isConnected);
  function read(file) {
    return new Promise((resolve, reject) => { const r = new FileReader(); r.onload = () => resolve(r.result); r.onerror = () => reject(r.error); r.readAsDataURL(file); });
  }
  async function picture(file) {  // dropped or pasted onto the page
    if (file.size > 15 * 1024 * 1024) { toast("That picture is too big (15 MB at most).", true); return; }
    const id = view.id();
    let got = null;
    try { got = await P("add_picture", await read(file)); } catch (e) { toast("That picture couldn't be read.", true); return; }
    if (!got) return;
    if (!got.ok) { toast(got.error, true); return; }
    const done = id && await P("change", id, [{ op: "add", block: { type: "picture", file: got.file } }]);
    if (done && !done.ok) toast(done.error, true);
  }
  function dropped(e) {
    const file = [...e.dataTransfer.files].find((f) => f.type.startsWith("image/"));
    e.preventDefault();
    e.stopPropagation();  // not a file for the message box
    if (file) picture(file); else if (e.dataTransfer.files.length) toast("Only pictures go onto a page.", true);
  }

  /* ---------- in the conversation: which page Abdoh made or changed ---------- */

  function chatNote(what) {
    const inner = $("#chat-inner"), id = `chat-page-${what.id}`, last = [...inner.querySelectorAll(".msg")].filter((m) => m.id !== "typing").slice(-2), old = last.find((m) => m.id === id);
    if (old && (old.dataset.what === "made" || what.what === "changed")) return;
    const undo = what.what === "changed" ? el("button", { class: "link-btn", type: "button", onclick: async (e) => { const button = e.currentTarget; button.disabled = true; const done = await P("undo", what.id); if (done && done.ok) button.textContent = "Undone"; else { button.disabled = false; if (done) toast(done.error, true); } } }, "Undo") : null;
    const paint = `--pc: ${/^#/.test(what.colour || "") ? what.colour : `var(--c-${what.colour || "green"})`}`;
    const node = el("div", { class: "msg abdoh chat-page", id, "data-what": what.what }, el("span", { class: "avatar-gap", "aria-hidden": "true" }), el("div", { class: "chat-page-in", style: paint }, el("button", { class: "chat-page-open", type: "button", onclick: () => open(what.id) }, el("span", { class: "mp-face" }, what.icon || [...what.title][0]), el("span", {}, el("b", {}, what.title), el("small", {}, what.what === "made" ? "Your new page" : "Changed"))), undo));
    inner.insertBefore(node, $("#typing") || null);
    scrollChat();
  }

  /* ---------- the window around it ---------- */

  /* A page Abdoh is writing: you see it grow. In their order, also while this page still loads. */
  let hushed = false, drafts = Promise.resolve();
  const drafted = (value) => { drafts = drafts.then(() => draft(value)).catch(() => {}); };
  async function draft(value) {
    if (value.where !== "window" || !value.show) return;
    if (waiting) { waiting = null; drawWaiting(); }
    if (value.over) {
      const watched = isOpen() && view.drafting();
      hushed = false;
      if (!watched) return;
      view.draft(value);
      if (value.id) await open(value.id); else close();
      return;
    }
    if (hushed) return;
    const page = await stage(null);
    if (!shown()) showPage("pages");
    page.draft(value);
  }

  let working = false;
  registerPage("pages", {
    show: load,
    hide: close,
    layoutChanged() { if (shown() && data) draw(); },
    settingsChanged() { if (data) soon(); },
    async event(kind, value) {
      if (kind === "page" && value !== "pages") { if (isOpen()) close(); return; }
      if (kind === "page_open") { if (value.where === "window") { if (value.id) open(value.id); else close(); } return; }
      if (kind === "page_draft") { drafted(value); return; }
      if (kind === "page_did") { chatNote(value); return; }
      if (kind === "pages_changed") { soon(); if (isOpen() && view.id()) { const got = await P("get", view.id()); if (got && !got.ok && isOpen()) close(); } }
      if (kind === "page_changed" && data) {
        const at = data.cards.findIndex((c) => c.id === value.id);
        if (at >= 0) data.cards[at] = value.card;
        soon();
      }
      if (waiting && kind === "history" && /^Abdoh: /.test(value)) { waiting.said = value.slice(7); drawWaiting(); }  // it asks something, or couldn't
      if (kind === "status") {
        const now = value === "Thinking..." || value === "Speaking";
        if (waiting && working && !now && !waiting.said) { waiting = null; drawWaiting(); }
        working = now;
      }
      if (isOpen()) view.event(kind, value);
    },
  });
  customizable("pages", { draw: async () => { if (data) draw(); }, parts: () => [{ name: "ask", label: "What should this page be?" }, { name: "today", label: "Due on your pages" }, { name: "cards", label: "Your pages" }], must: () => ["cards"] });

  Keys.add({ id: "pages.close", fixed: true, group: "My pages", label: "Back to My pages", keys: "esc", soft: true, when: (e) => isOpen() && !$(".modal-back") && !document.querySelector(".pm") && !e.defaultPrevented && App.status !== "Thinking..." && App.status !== "Speaking", run: () => { if (view.node.contains(document.activeElement) && document.activeElement.matches("input, textarea, [contenteditable]")) document.activeElement.blur(); else close(); } },
    { id: "pages.ask", group: "My pages", label: "Ask Abdoh about the page that's open", keys: "ctrl+j", when: () => isOpen(), run: () => { const box = view.node.querySelector(".pa textarea"); if (box) box.focus(); } },
    { id: "pages.find", group: "My pages", label: "Search your pages", keys: "ctrl+f", when: () => shown() && !isOpen() && !$(".modal-back") && Boolean($(".mp-cards .search input")), run: () => $(".mp-cards .search input").focus() });

  window.MyPages = { open, list: async () => { const got = data || await P("all"); return got && got.ok ? got.cards : []; }, begin: (name) => begin(name) };
})();
