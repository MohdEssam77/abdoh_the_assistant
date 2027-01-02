/* Your pages on the phone (ABDOH_EPIC_29.md): their cards, what's due on them, and the one that's
   open. The page itself is the window's own (pageview.js and its parts, loaded when it's first
   opened), so both always show and do the same. Everything is asked at /api/pages. */
"use strict";

const YourPages = (() => {
  const IDEAS = ["My to-do list", "My goals for this year", "Habits I want to build", "What I spend each month, with a chart", "Books to read, with stars", "Dinner ideas and the shopping list",
    "Our next trip", "Birthdays and gift ideas", "My workouts and weights", "A wheel that decides what's for dinner"];
  const SORTS = { mine: "My order", new: "Last changed", name: "By name" };
  const SORT = "abdoh.pages.sort", DRAFT = "abdoh.pages.draft", FOLDED = "abdoh.pages.folded";
  const box = () => $("#pages-body");
  const listed = () => !$("#pages-view").hidden;
  const isOpen = () => Boolean(layer && layer.isConnected);

  let data = null, due = [], asking = 0, loadTimer = 0;
  let view = null, layer = null, cards = null, ready = null, watched = false;
  let waiting = null;  // what you asked a page for, until it comes: {text, said}
  let find = "", found = null, looking = 0, away = false, allDue = false;

  /* ---------- asking the computer ---------- */

  async function P(what, ...args) {
    const body = { do: what, args, speak: S.speak };
    const last = document.hidden && what === "change" && JSON.stringify(body).length < 60000;  // the app is being left
    try {
      return await api("POST", "/api/pages", body, { timeout: 60000, keepalive: last });
    } catch (error) {
      if (error instanceof Unpaired) { shut(); unpaired(); return null; }
      return { ok: false, error: error.shown ? error.message : "Can't reach your computer right now." };
    }
  }
  const styles = (href) => new Promise((done, failed) => {
    if (document.querySelector(`link[href="${href}"]`)) { done(); return; }
    const link = el("link", { rel: "stylesheet", href, onload: () => done(), onerror: () => { link.remove(); failed(new Error(`Couldn't load ${href}`)); } });
    document.head.append(link);
  });
  function kit() {
    ready = ready || (async () => {
      await Promise.all([styles("pages.css").then(() => styles("yourpages.css")), need("pagebook.js"), need("pagekit.js"), need("markdown.js"), need("when.js")]);
      await need("pageparts.js");
      await Promise.all([need("pageview.js"), need("pagecards.js")]);
      cards = cards || PageCards({ call: P, toast: tell, open, menu: menuOf, undo });
      if (!watched) { watched = true; new MutationObserver(() => window.PhoneBack.changed()).observe(document.body, { childList: true }); }  // menus come and go
    })().catch((error) => { ready = null; throw error; });  // asked again next time
    return ready;
  }

  /* A note at the bottom, over whatever is open; with Undo when it can be taken back. */
  function tell(text, bad = false, more = null) {
    if (!text) return;
    let notes = document.querySelector(".yp-notes");
    if (!notes) { notes = el("div", { class: "yp-notes", role: "status" }); document.body.append(notes); }
    const note = el("div", { class: `yp-note${bad ? " bad" : ""}` }, el("span", {}, text), more);
    notes.append(note);
    while (notes.children.length > 3) notes.firstElementChild.remove();
    setTimeout(() => note.remove(), more ? 8000 : 4000);
    return note;
  }
  function undo(text, run) {
    const note = tell(text, false, el("button", { type: "button", onclick: async () => {
      note.remove();
      const done = await run();
      if (done && done.ok === false) tell(done.error, true);
    } }, "Undo"));
  }

  /* ---------- the cards ---------- */

  async function show() {
    $("#menu").hidden = true;
    $("#pages-view").hidden = false;
    dockCall();
    if (!data) box().replaceChildren(el("p", { class: "board-empty" }, "…"));
    await load();
  }
  function hide() {
    lookedAt();
    $("#pages-view").hidden = true;
    dockCall();
  }
  function shut() { close(); hide(); }

  async function load() {
    const mine = (asking += 1);
    try { await kit(); } catch (error) {
      if (mine === asking && !data) box().replaceChildren(el("p", { class: "board-empty" }, "Your pages didn't load. Is your computer on?"), el("button", { class: "pill", type: "button", onclick: load }, "Try again"));
      return;
    }
    const [got, soon] = await Promise.all([P("all"), P("coming")]);
    if (mine !== asking || !got) return;  // asked again meanwhile: that one counts
    if (!got.ok) {
      if (data) tell(got.error, true);
      else box().replaceChildren(el("p", { class: "board-empty" }, got.error), el("button", { class: "pill", type: "button", onclick: load }, "Try again"));
      return;
    }
    data = got;
    due = soon && soon.ok ? soon.items : [];
    draw();
  }
  const soon = () => { clearTimeout(loadTimer); if (listed()) loadTimer = setTimeout(load, 150); else data = null; };

  const sort = () => kept(SORT) || "mine";
  function ordered() {
    const all = [...data.cards];
    if (sort() === "new") all.sort((a, b) => b.updated.localeCompare(a.updated));
    if (sort() === "name") all.sort((a, b) => a.title.localeCompare(b.title, undefined, { sensitivity: "base", numeric: true }));
    return [...all.filter((c) => c.pinned), ...all.filter((c) => !c.pinned)];
  }

  function draw() {
    if (!listed() || !data) return;
    if (!box().querySelector(".yp-ask")) {
      box().replaceChildren(asker(), el("div", { class: "mp-wait", hidden: true }), el("section", { class: "mp-today", hidden: true }), finder(), el("p", { class: "mp-note", hidden: true }), el("div", { class: "mp-grid" }), el("div", { class: "yp-none", hidden: true }));
    }
    drawWaiting();
    drawDue();
    drawCards();
  }

  /* Say or type what you want a page for. */
  function asker() {
    const text = el("textarea", { rows: 1, placeholder: "What should this page be?", "aria-label": "What should this page be?", maxlength: 2000, enterkeyhint: "send" });
    const go = el("button", { class: "pa-go", type: "button", disabled: true, "aria-label": "Make it", html: PageKit.icon("up"), onclick: () => make(text.value) });
    const size = () => { text.style.height = "auto"; text.style.height = `${Math.min(text.scrollHeight, 160)}px`; go.disabled = !text.value.trim(); keep(DRAFT, text.value); };
    text.value = kept(DRAFT) || "";
    text.addEventListener("input", size);
    text.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); make(text.value); } });
    setTimeout(size);
    const from = Math.floor(Math.random() * IDEAS.length), ideas = [0, 1, 2, 3, 4].map((n) => IDEAS[(from + n) % IDEAS.length]);
    return el("div", { class: "yp-ask" },
      el("div", { class: "mp-box" }, el("button", { class: "mp-mic", type: "button", "aria-label": "Say it", html: PageKit.icon("mic"), onclick: talk }), text, go),
      el("div", { class: "yp-ideas" }, el("button", { class: "mp-idea more", type: "button", onclick: (e) => starters(e.currentTarget) }, "Ready-made ones"), el("button", { class: "mp-idea more", type: "button", onclick: () => begin(null) }, "An empty page"),
        ideas.map((idea) => el("button", { class: "mp-idea", type: "button", onclick: () => { text.value = idea; size(); text.focus(); } }, idea))));
  }
  function finder() {
    const search = el("input", { type: "search", placeholder: "Search your pages", "aria-label": "Search your pages", autocomplete: "off", spellcheck: "false", enterkeyhint: "search" });
    let wait = 0;
    search.addEventListener("input", () => { clearTimeout(wait); wait = setTimeout(() => look(search.value), 200); });
    return el("div", { class: "yp-find" }, search, el("button", { class: "icon", type: "button", "aria-label": "Order and more", html: PageKit.icon("dots"), onclick: (e) => more(e.currentTarget) }));
  }
  async function look(text) {
    const mine = (looking += 1);
    find = text.trim();
    if (!find) { found = null; drawCards(); return; }
    const got = await P("find", find);
    if (mine !== looking || !got || !got.ok || !data) return;
    found = got.pages;
    drawCards();
  }
  function more(button) {
    PageKit.menu(button, [...Object.entries(SORTS).map(([name, label]) => ({ label, on: sort() === name, run: () => { keep(SORT, name); drawCards(); } })), null,
      ...(data.cards.some((c) => c.put_away) ? [{ icon: "eye", label: away ? "Back to your pages" : "The ones you put away", run: () => { away = !away; drawCards(); } }] : []),
      { icon: "trash", label: "Deleted pages", hint: data.deleted ? "Kept for 30 days" : "None", off: !data.deleted, run: () => bin(button) }], { label: "Order and more" });
  }
  async function bin(button) {
    const got = await P("deleted");
    if (!got || !got.ok) { if (got) tell(got.error, true); return; }
    if (!got.pages.length) { tell("No deleted pages."); return; }
    PageKit.menu(button, got.pages.map((p) => ({ face: p.icon || "", label: p.title, hint: "Tap to bring it back", run: async () => { const done = await P("restore", p.id); if (done && !done.ok) tell(done.error, true); else if (done) tell(`“${p.title}” is back.`); } })), { label: "Deleted pages", wide: true });
  }

  function drawWaiting() {
    const at = box().querySelector(".mp-wait");
    if (!at) return;
    at.hidden = !waiting;
    at.replaceChildren(...(waiting ? [el("span", { class: "mp-wait-dot", "aria-hidden": "true" }), el("div", { role: "status" }, el("b", {}, waiting.said || "Abdoh is thinking about your page…"), el("small", {}, waiting.text)),
      el("button", { class: "pill", type: "button", onclick: () => { if (!waiting.said) stopIt(); waiting = null; drawWaiting(); } }, waiting.said ? "OK" : "Stop")] : []));
  }

  function drawDue() {
    const at = box().querySelector(".mp-today"), now = PageBook.today(), near = PageBook.iso(PageBook.addDays(PageBook.dayOf(now), 7));
    const list = due.filter((d) => d.day.slice(0, 10) <= near), folded = kept(FOLDED) === "1", most = 4;
    at.hidden = !list.length;
    const late = list.filter((d) => d.day.slice(0, 10) < now).length, today = list.filter((d) => d.day.slice(0, 10) === now).length, rest = list.length - late - today;
    at.replaceChildren(...(list.length ? [
      el("button", { class: "mp-today-head", type: "button", "aria-expanded": String(!folded), onclick: () => { keep(FOLDED, folded ? "" : "1"); drawDue(); } }, el("h2", {}, "Due"), el("span", {}, [late ? `${late} late` : "", today ? `${today} today` : "", rest ? `${rest} this week` : ""].filter(Boolean).join(" · ")), el("span", { class: "mp-fold", html: PageKit.icon("fold") })),
      ...(folded ? [] : [el("ul", {}, (allDue ? list : list.slice(0, most)).map(cards.due))]),
      ...(!folded && list.length > most ? [el("button", { class: "link", type: "button", onclick: () => { allDue = !allDue; drawDue(); } }, allDue ? "Fewer" : `${list.length - most} more`)] : [])] : []));
  }

  function drawCards() {
    const grid = box().querySelector(".mp-grid");
    if (!grid || !data) return;
    const all = ordered();
    if (away && !all.some((c) => c.put_away)) away = false;
    box().querySelector(".yp-find").hidden = !all.length && !data.deleted;
    const note = box().querySelector(".mp-note");
    note.hidden = data.allowed && !away;
    note.textContent = away ? "The ones you put away. They don't remind you." : "Abdoh may not read or change your pages now: allow it in Permissions, on your computer.";
    const hits = found && new Map(found.map((f) => [f.id, f.line]));
    const list = all.filter((c) => Boolean(c.put_away) === away && (!hits || hits.has(c.id)));
    const old = new Map([...grid.children].map((n) => [n.dataset.id, n]));
    grid.replaceChildren(...list.map((c) => {
      const was = JSON.stringify([c, hits && hits.get(c.id), PageBook.today()]), one = old.get(c.id);
      if (one && one.was === was) return one;
      const fresh = cards.card(c, hits && hits.get(c.id));
      fresh.was = was;
      return fresh;
    }));
    const none = box().querySelector(".yp-none");
    none.hidden = Boolean(list.length);
    none.replaceChildren(...(list.length ? [] : all.length ? [el("b", {}, "Nothing found"), el("span", {}, find ? "No page has these words." : "No pages here.")]
      : [el("b", {}, "No pages yet"), el("span", {}, "Say what you want to keep, above. Or start with one of these:"), ...data.starters.slice(0, 6).map((s) => el("button", { class: "yp-starter", type: "button", style: PageKit.paint(s.colour), onclick: () => look(s) }, el("span", { class: "mp-face" }, s.icon), el("span", {}, el("b", {}, s.title), el("small", {}, s.line))))]));
  }

  /* ---------- making one ---------- */

  function asked() {  // like a message in the conversation: its answer may be said here
    silence();
    unlockAudio();
    S.final = false;
    S.live = null;
    hideQuestion();
    render();
  }
  async function ask(text, id = "") {
    asked();
    const done = await P("ask", ...(id ? [text, id] : [text]));
    if (done && done.ok) S.asked += 1; else S.final = true;
    render();
    return done;
  }
  async function stopIt() {
    silence();
    try { await api("POST", "/api/stop"); } catch (error) { if (error instanceof Unpaired) { shut(); unpaired(); } else tell("Can't reach your computer right now.", true); }
  }
  async function make(text) {
    text = text.trim();
    if (!text || waiting) return;
    waiting = { text, said: "" };
    drawWaiting();
    const done = await ask(text);
    if (!done || !done.ok) { waiting = null; drawWaiting(); if (done) tell(done.error, true); return; }
    const field = box().querySelector(".yp-ask textarea");
    if (field && field.value.trim() === text) { field.value = ""; field.dispatchEvent(new Event("input")); field.blur(); }
  }
  let making = false;
  async function begin(name) {  // a ready-made one, or an empty one
    if (making) return;
    making = true;
    const made = await P("make", name);
    making = false;
    if (!made) return;
    if (!made.ok) { tell(made.error, true); return; }
    await open(made.page.id);
  }
  function starters(button) {
    PageKit.menu(button, data.starters.map((s) => ({ face: s.icon, label: s.title, hint: s.line, run: () => look(s) })), { label: "Ready-made pages", wide: true });
  }

  /* A ready-made one as it will be: it's yours only with "Add this page". */
  let sight = null, sightLayer = null;
  async function look(s) {
    const got = await P("sample", s.id);
    if (!got || !listed() || isOpen()) return;
    if (!got.ok) { tell(got.error, true); return; }
    lookedAt();
    sightLayer = el("div", { class: "pg-layer yp-look", role: "dialog", "aria-modal": "true", "aria-label": s.title });
    sight = PageView.open({ host: sightLayer, look: true, phone: true, call: P, toast: tell, link: outside, goTo() {}, back() {}, talk() {}, undo() {}, more: () => [], frame });
    sightLayer.append(el("div", { class: "mp-look-foot" }, el("button", { class: "btn", type: "button", onclick: lookedAt }, "Back"), el("button", { class: "btn primary", type: "button", onclick: () => begin(s.id) }, "Add this page")));
    document.body.append(sightLayer);
    dockCall();
    window.PhoneBack.changed();
    sight.look(got.page);
  }
  function lookedAt() {
    if (!sight) return;
    sight.close();
    sightLayer.remove();
    sight = sightLayer = null;
    dockCall();
    window.PhoneBack.changed();
  }

  /* The microphone: a tap starts it, another one sends what you said. */
  async function talk() {
    if (rec.on) { stopRecording(true); return; }
    if (S.busy || player.playing) { stopIt(); return; }
    await startRecording();
  }
  /* phone.js says when it starts and stops listening. */
  function hears(on, sent = false) {
    for (const mic of document.querySelectorAll("#pages-view .mp-mic, .pg-layer .pa-mic")) mic.classList.toggle("hears", on);
    if (isOpen()) view.event("status", on ? "Listening to you..." : sent ? "Thinking..." : "Listening");
  }

  /* ---------- what's done with a whole page ---------- */

  const set = async (id, changes) => { const done = await P("change", id, [{ op: "page", set: changes }]); if (done && !done.ok) tell(done.error, true); return done; };
  async function remove(c) {
    const done = await P("delete", c.id);
    if (!done) return;
    if (!done.ok) { tell(done.error, true); return; }
    if (isOpen() && view.id() === c.id) close();
    undo(`“${c.title}” deleted.`, () => P("restore", c.id));
  }
  async function copy(c) {
    const done = await P("copy", c.id);
    if (done) tell(done.ok ? `“${done.page.title}” is there.` : done.error, !done.ok);
  }
  async function share(c) {
    const got = await P("text", c.id);
    if (!got || !got.ok) { if (got) tell(got.error, true); return; }
    const text = `# ${got.title}\n\n${got.text}`;
    try {
      if (navigator.share) { await navigator.share({ title: got.title, text }); return; }
      await navigator.clipboard.writeText(text);
      tell("Copied as text.");
    } catch (error) { if (!error || error.name !== "AbortError") tell("It couldn't be shared.", true); }
  }
  async function move(c, by) {
    const ids = ordered().map((x) => x.id), at = ids.indexOf(c.id), to = Math.max(0, Math.min(ids.length - 1, at + by));
    if (at < 0 || to === at) return;
    ids.splice(at, 1);
    ids.splice(to, 0, c.id);
    const done = await P("arrange", ids);
    if (done && !done.ok) tell(done.error, true);
  }
  const after = (c) => [
    { icon: "copy", label: "Duplicate", run: () => copy(c) },
    { icon: "save", label: navigator.share ? "Share as text" : "Copy as text", run: () => share(c) },
    { icon: "eye", label: c.put_away ? "Take it back" : "Put it away", hint: c.put_away ? "" : "Out of sight, not deleted", run: async () => {
      const done = await set(c.id, { put_away: !c.put_away });
      if (!done || !done.ok || c.put_away) return;
      if (isOpen() && view.id() === c.id) close();
      undo(`“${c.title}” is put away.`, () => P("change", c.id, [{ op: "page", set: { put_away: false } }]));
    } },
    null, { icon: "trash", label: "Delete", danger: true, run: () => remove(c) }];
  const menuOf = (c) => [
    { icon: "next", label: "Open", run: () => open(c.id) },
    { icon: "pin", label: c.pinned ? "Unpin" : "Pin it", run: () => set(c.id, { pinned: !c.pinned }) },
    ...(sort() === "mine" && !found ? [{ icon: "up", label: "Move up", run: () => move(c, -1) }, { icon: "fold", label: "Move down", run: () => move(c, 1) }] : []),
    PageKit.swatches(c.colour, (colour) => { PageKit.closeMenu(); set(c.id, { colour }); }, "Abdoh's green"), null, ...after(c)];

  /* ---------- one that's open ---------- */

  const outside = (url) => { if (/^(https?:\/\/|mailto:)/i.test(url)) window.open(url, "_blank", "noopener"); };
  async function frame(html) {  // a page's little app, in a frame with rules of its own
    if (DEMO) return "";
    const got = await P("frame", html);
    if (!got || !got.ok) throw new Error(got ? got.error : "That app didn't load.");
    return got.src;
  }
  async function stage() {
    await kit();
    lookedAt();
    if (!layer) {
      layer = el("div", { class: "pg-layer", role: "region", "aria-label": "Your page" });
      view = PageView.open({ host: layer, phone: true, call: (what, ...args) => (what === "ask" ? ask(...args) : P(what, ...args)), toast: tell, undo, goTo, pick, talk, back: close, more: after,
        link: outside, frame });
    }
    if (!layer.isConnected) {
      document.body.append(layer);
      dockCall();
      window.PhoneBack.changed();
      if (!PageKit.still()) layer.animate([{ opacity: 0, transform: "translateY(26px)" }, { opacity: 1, transform: "none" }], { duration: 190, easing: "ease-out" });
    }
    return view;
  }
  async function open(id) {
    let page;
    try { page = await stage(); } catch (error) { tell("The page didn't load. Is your computer on?", true); return; }
    P("seen", id);
    const there = await page.show(id);
    if (there === false && (!page.id() || page.drafting())) close();
  }
  function close() {
    if (!isOpen()) return;
    if (view.drafting()) hushed = true;  // it's written on, out of sight
    if (rec.on) stopRecording(false);
    view.leave();
    layer.remove();
    dockCall();
    window.PhoneBack.changed();
    P("seen", "");
    if (listed()) { if (data) draw(); soon(); }
  }
  async function goTo(title) {
    const all = data || await P("all"), wanted = title.trim().toLowerCase();
    const one = all && all.ok && all.cards.find((c) => c.title.toLowerCase() === wanted);
    if (one) open(one.id); else tell(`You have no page called “${title}”.`);
  }

  /* A photo of this phone, made smaller first: it's on its way in a moment. */
  function pick() {
    return new Promise((done) => {
      const input = el("input", { type: "file", accept: "image/*" });
      input.addEventListener("cancel", () => done({ ok: false }));
      input.addEventListener("change", async () => {
        const file = input.files[0];
        if (!file) { done({ ok: false }); return; }
        try { done(await P("add_picture", await smaller(file))); } catch (error) { done({ ok: false, error: "That picture couldn't be read." }); }
      });
      input.click();
    });
  }
  const read = (blob) => new Promise((done, failed) => { const r = new FileReader(); r.onload = () => done(r.result); r.onerror = () => failed(r.error); r.readAsDataURL(blob); });
  async function smaller(file) {
    if (file.size < 900000 && /^image\/(png|gif|webp|jpeg)$/.test(file.type)) return read(file);
    const url = URL.createObjectURL(file);
    try {
      const image = new Image();
      image.src = url;
      await image.decode();
      for (let side = 1800, quality = 0.84; ; side *= 0.75, quality -= 0.06) {
        const scale = Math.min(1, side / Math.max(image.naturalWidth, image.naturalHeight, 1)), canvas = document.createElement("canvas");
        canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
        canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
        canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
        const got = canvas.toDataURL("image/jpeg", quality);
        if (got.length < 1700000 || side < 500) return got;
      }
    } finally { URL.revokeObjectURL(url); }
  }

  /* ---------- hearing from the computer ---------- */

  let hushed = false, drafts = Promise.resolve();
  async function draft(value) {  // a page Abdoh is writing for this phone: you see it grow
    if (value.for !== S.me || !(value.show || value.over)) return;
    if (waiting) { waiting = null; drawWaiting(); }
    if (value.over) {
      const seen = isOpen() && view.drafting();
      hushed = false;
      if (!seen) return;
      view.draft(value);
      if (value.id) await open(value.id); else close();
      return;
    }
    if (hushed) return;
    (await stage()).draft(value);
  }
  function event(e) {
    if (e.type === "page_open") { if (e.for !== S.me) return; if (e.id) open(e.id); else close(); return; }
    if (e.type === "page_draft") { drafts = drafts.then(() => draft(e)).catch(() => {}); return; }
    if (e.type === "pages_changed") {
      soon();
      const id = isOpen() && view.id();
      if (id) P("get", id).then((got) => { if (got && !got.ok && isOpen() && view.id() === id && S.online) close(); });
      return;
    }
    if (e.type === "page_changed") {
      const at = data ? data.cards.findIndex((c) => c.id === e.id) : -1;
      if (at >= 0) data.cards[at] = e.card;
      soon();
    }
    if (e.type === "history" && waiting && /^Abdoh: /.test(e.line)) { waiting.said = e.line.slice(7); drawWaiting(); }  // it asks something, or couldn't
    if (e.type === "done" && e.for === S.me && waiting && !waiting.said) { waiting = null; drawWaiting(); }
    if (!isOpen()) return;
    if (e.type === "history") view.event("history", e.line.replace(/^You \(phone\): /, "You: "));
    else if (e.type === "status" || e.type === "activity") view.event(e.type, e.text || "");
    else if (e.type === "page_changed" || e.type === "page_busy") view.event(e.type, e);
  }
  /* This phone missed something, or Abdoh started again: what's shown is asked anew. */
  function again() {
    if (waiting) { waiting = null; drawWaiting(); }
    if (isOpen()) {
      if (view.drafting()) close();
      else if (view.id()) { P("seen", view.id()); view.event("page_changed", { id: view.id(), rev: Infinity }); }
    }
    soon();
  }

  /* In the conversation: which page Abdoh made or changed. */
  function chip(e) {
    const last = $("#messages").lastElementChild, old = last && last.querySelector(".yp-chip");
    if (old && old.dataset.page === e.id) { if (old.dataset.what === "made") return null; last.remove(); }
    const node = el("button", { class: "board-chip yp-chip", type: "button", onclick: () => open(e.id) },
      el("span", { class: "board-chip-icon" }, e.icon || [...(e.title || "?")][0]), el("span", { class: "board-chip-about" }, el("b", {}, e.title || "Your page"), el("small", {}, e.what === "made" ? "Your new page" : "Changed")), el("span", { class: "board-chip-open" }, "Open"));
    node.dataset.page = e.id;
    node.dataset.what = e.what || "";
    return place(node, "msg abdoh media");
  }

  /* For the phone's Back: a menu, then the page, then the cards. */
  const layers = () => [listed() ? { node: $("#pages-view"), close: hide } : null, sight ? { node: sightLayer, close: lookedAt } : null, isOpen() ? { node: layer, close } : null,
    document.querySelector(".pm") ? { node: document.querySelector(".pm"), close: () => PageKit.closeMenu() } : null].filter(Boolean);

  return { show, hide, shut, open, event, again, chip, hears, layers, tell, over: () => listed() || isOpen() };
})();
