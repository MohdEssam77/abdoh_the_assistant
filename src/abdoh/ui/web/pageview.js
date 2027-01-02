/* One of your pages, open: what's on it is changed right there, a click or a word at a time. Used by
   the window (mypages.js) and the phone; loaded when the first page is opened. What each kind of
   part looks like is in pageparts.js, the steps and the sums in pagebook.js.

   PageView.open(env) -> view. env: {host, call(what, ...args) -> {ok, ...} or null, toast(text, bad),
   undo(text, run): a note with Undo, link(url), phone, back(), goTo(title): opens the page of that name,
   more(page) -> lines for the page's menu, pick() -> {ok, file}: a picture of yours,
   home: {has(page, part), put(page, part)}: its cards on Home; glance: it is one (homepages.js)}.
   view: {node, show(id), draft(value), event(kind, value), leave(), id()}.

   glance: {only: a part's id or "", drawn(page, part, tools), gone(): the page isn't there, open(part),
   off(), whole()}: small, without the frame around it; what you can do in the parts works the same.

   look: true: only to look at (a ready-made page before it's yours): `view.look(page)`. Nothing on it
   can be changed and nothing is asked or kept; a little app on it runs.

   A change is on the page at once and goes to Abdoh one after the other (`act`). What comes from
   somewhere else (Abdoh, the phone) is fetched, and only the parts that changed are drawn again,
   never the one you're typing in. */
"use strict";

const PageView = (() => {
  const B = PageBook, K = PageKit, { h, icon, button } = K;
  const TYPING = 500;  // ms after the last letter
  const SOME = 14;  // parts of a long page that are drawn on Home

  function open(env) {
    const glance = env.glance || null, look = Boolean(env.look);
    const V = { env, page: null, rev: 0, can: {}, busy: new Set(), phone: !!env.phone, draft: false, look };
    let going = [], noted = [];  // the notes with an Undo whose step isn't there yet
    let queue = [], sending = false, stale = false, turn = 0;  // turn: another page was opened meanwhile
    const typing = new Map();  // what's being typed: "block/item/field" -> its step
    let typingTimer = 0;
    const drawn = new Map();  // a part's id -> {node, was}

    /* ---------- the frame around the page ---------- */

    const cover = h("div", { class: "pv-cover", "aria-hidden": "true" });
    const head = h("header", { class: "pv-head" });
    const parts = h("div", { class: "pv-parts" });
    const empty = h("div", { class: "pv-empty", hidden: true });
    const end = h("button", { class: "pv-end", type: "button", onclick: () => addMenu(end, null) }, h("span", { html: icon("plus") }), "Add something");
    const sheet = h("article", { class: "pv-sheet" }, cover, h("div", { class: "pv-inner" }, head, parts, empty, end));
    const scroll = h("div", { class: "pv-scroll", tabindex: "-1" }, sheet);
    const state = h("span", { class: "pv-state", role: "status" });
    const small = h("span", { class: "pv-small" });
    const undoButton = button("pv-tool", "undo", "Undo (Ctrl+Z)", () => back("undo"));
    const redoButton = button("pv-tool", "redo", "Redo (Ctrl+Shift+Z)", () => back("redo"));
    const looksButton = button("pv-tool", "palette", "How this page looks", () => looks());
    const moreButton = button("pv-tool", "dots", "More", () => more());
    const bar = h("div", { class: "pv-bar" }, h("button", { class: "pv-back", type: "button", title: "Back to My pages (Esc)", onclick: () => env.back() }, h("span", { html: icon("back") }), h("span", {}, "My pages")),
      small, h("span", { class: "spacer" }), state, h("div", { class: "pv-tools", role: "group", "aria-label": "This page" }, undoButton, redoButton, h("i"), looksButton, moreButton));
    const ask = look ? { node: null, start() {}, about() {}, private() {}, page() {}, leave() {}, event() {} } : glance ? { node: null, start: () => glance.open(""), about: () => glance.open(""), private() {}, page() {}, leave() {}, event() {} } : PageAsk(V);
    const node = h("div", { class: `pv${V.phone ? " phone" : ""}${glance ? ` glance${glance.only ? " one" : ""}` : ""}${look ? " look" : ""}` }, glance || look ? null : bar, scroll, ask.node);
    if (glance) { for (const one of [cover, head, end]) one.remove(); scroll.removeAttribute("tabindex"); }
    env.host.append(node);
    Object.assign(V, { node, scroll, act, edit, later, flush, reload, redraw, focusOn, askFor: ask.start, part: (id) => (drawn.get(id) || {}).node, menuOf: blockMenu, addMenu });
    scroll.addEventListener("scroll", () => { bar.classList.toggle("low", scroll.scrollTop > 130); }, { passive: true });

    /* ---------- changing it ---------- */

    /* Steps, done here and sent. `focus`: what has the cursor then (see focusOn). */
    function act(ops, { focus = null, quiet = false } = {}) {
      if (!V.page || V.draft) return;
      flush(false);
      ops = [].concat(ops);
      const touched = new Set();
      for (const op of ops) {
        if (!B.apply(V.page, op)) stale = true;  // Abdoh works it out: fetched after it
        for (const id of [op.block && (op.block.id || op.block), op.to]) if (id) touched.add(id);
      }
      queue.push(...ops);
      redraw(quiet ? touched : null);
      if (focus) focusOn(focus);
      send();
    }

    /* Being typed: kept here at once, sent a moment after the last letter. The part isn't drawn again. */
    function later(key, op) {
      if (!V.page || V.draft || !B.apply(V.page, op)) return;
      typing.set(key, op);
      redraw(new Set([op.block]));
      clearTimeout(typingTimer);
      typingTimer = setTimeout(flush, TYPING);
      say("…");
    }
    function flush(now = true) {
      clearTimeout(typingTimer);
      queue.push(...typing.values());
      typing.clear();
      if (now) send();
    }

    async function settled(mine) {
      while (mine === turn && (sending || queue.length)) { if (!sending) send(); await new Promise((next) => setTimeout(next, 15)); }
      return mine === turn;
    }

    async function send() {
      if (sending || !queue.length || !V.page) return;
      const id = V.page.id, mine = turn, ops = queue, notes = going = noted;
      queue = []; noted = [];
      sending = true;
      say("…");
      const done = await env.call("change", id, ops);
      sending = false;
      if (done && done.ok) for (const note of notes) note.step = done.step;
      if (mine !== turn) { send(); return; }
      if (!done || !done.ok) {
        if (done) env.toast(done.error, true);
        queue = [];
        typing.clear();
        say("Not saved");
        reload(true);
        return;
      }
      if (done.rev !== V.rev + 1) stale = true;  // someone else changed it too
      V.rev = done.rev;
      V.can = done.can || V.can;
      tools();
      if (queue.length) { send(); return; }
      say("Saved");
      if (stale) reload();
    }

    /* The page as Abdoh has it. Never over what you did that isn't there yet: after it. */
    async function reload(force = false) {
      if (!V.page || V.draft) return;
      const id = V.page.id, mine = turn;
      if (!force && (sending || queue.length || typing.size)) { stale = true; return; }
      stale = false;
      const got = await env.call("get", id);
      if (mine !== turn) return;
      if (!got || !got.ok) { if (got) lost(got); return; }
      if (!force && (sending || queue.length || typing.size)) { stale = true; return; }
      const before = V.page;
      take(got);
      redraw(null, got.page.by === "abdoh" && before.rev !== got.page.rev);
    }
    function lost(got) { if (glance) glance.gone(); else { env.toast(got.error, true); env.back(); } }
    function take(got) {
      V.page = got.page;
      V.rev = got.page.rev;
      V.can = got.can || {};
      V.busy = new Set(got.busy || []);
      tools();
    }

    async function back(what) {
      if (!V.page || V.draft) return;
      const field = document.activeElement;
      if (field && node.contains(field) && field.blur) field.blur();
      flush();
      const id = V.page.id, mine = turn;
      if (!(await settled(mine))) return;  // what you just did is there first
      const done = await env.call(what, id);
      if (mine !== turn || !done) return;
      if (!done.ok) { env.toast(done.error); return; }
      reload();
    }
    V.back = back;

    /* What you just did, with an Undo that takes back that step and no newer one. */
    function canUndo(text) {
      const id = V.page && V.page.id, note = { step: "" };
      if (!id) return;
      (sending && !queue.length ? going : noted).push(note);  // its step went off just now, or waits
      env.undo(text, async () => {
        for (let n = 0; !note.step && n < 200; n += 1) await new Promise((next) => setTimeout(next, 25));  // it's still on its way
        return note.step ? env.call("undo", id, note.step) : { ok: false, error: "That wasn't saved, so there's nothing to take back." };
      });
    }
    V.canUndo = canUndo;

    let saidTimer = 0;
    function say(text) {
      clearTimeout(saidTimer);
      state.textContent = text === "…" ? "Saving…" : text;
      state.classList.toggle("on", Boolean(text));
      if (text === "Saved") saidTimer = setTimeout(() => state.classList.remove("on"), 1400);
    }
    function tools() {
      undoButton.disabled = !V.can.undo;
      redoButton.disabled = !V.can.redo;
    }

    /* ---------- drawing it ---------- */

    /* `only`: these parts keep their place under your cursor; they are as drawn. */
    let drawing = false;
    function redraw(only = null, shine = false) {
      const page = V.page;
      if (!page || drawing) return;  // (taking a field away blurs it, which asks for this again)
      drawing = true;
      try { drawAll(page, only, shine); } finally { drawing = false; }
    }
    function drawAll(page, only, shine) {
      node.dataset.cover = page.picture ? "photo" : page.cover || "glow";
      for (const name of ["width", "font", "paper", "text"]) { if (page[name]) node.dataset[name] = page[name]; else delete node.dataset[name]; }
      node.style.cssText = K.paint(page.colour);
      small.replaceChildren(page.icon ? h("span", {}, page.icon) : "", h("b", {}, page.title), page.private ? h("span", { class: "pv-lock", title: "Private: Abdoh doesn't read it", html: icon("lock") }) : "");
      if (!glance) { drawCover(page); drawHead(page); }
      ask.private(Boolean(page.private) && !V.draft);
      const blocks = !glance ? page.blocks : glance.only ? page.blocks.filter((b) => b.id === glance.only) : page.blocks.slice(0, SOME);
      const there = new Set(blocks.map((b) => b.id));
      for (const [id, one] of drawn) if (!there.has(id)) { if (one.gone) one.gone(); one.node.remove(); drawn.delete(id); }
      let at = null;
      for (const block of blocks) {
        const one = drawn.get(block.id), is = PageParts.is(block, V);
        if (!one || one.was !== is) {
          const busyHere = one && (only ? only.has(block.id) : one.node.contains(document.activeElement) && (typing.size || document.activeElement.matches(".pp-area")));
          if (busyHere) one.was = only ? is : one.was;
          else {
            const fresh = frame(block);
            const had = one && one.node.contains(document.activeElement) ? focusKey(document.activeElement) : null;
            if (one) { if (one.gone) one.gone(); one.node.replaceWith(fresh.node); } else if (at) at.after(fresh.node); else parts.prepend(fresh.node);
            drawn.set(block.id, { ...fresh, was: is });
            if (had) focusOn(had);
            if (shine) { fresh.node.classList.add("new"); setTimeout(() => fresh.node.classList.remove("new"), 1600); }
          }
        }
        const mine = drawn.get(block.id).node;
        if (at ? at.nextElementSibling !== mine : parts.firstElementChild !== mine) K.move(parts, mine, at ? at.nextSibling : parts.firstChild);
        at = mine;
      }
      if (glance) drawGlance(page, blocks); else drawEmpty(page);
    }

    /* A card on Home: what's said when there's nothing to show, and its own head. */
    function drawGlance(page, blocks) {
      const button = (text, run) => h("button", { class: "link-btn", type: "button", onclick: run }, text), more = page.blocks.length - blocks.length;
      empty.hidden = blocks.length > 0 && (glance.only || !more);
      if (!empty.hidden) empty.replaceChildren(...(blocks.length ? [button(`${more} more ${more === 1 ? "part" : "parts"} on the page`, () => glance.open(""))]
        : glance.only ? [h("p", {}, "This part isn't on the page anymore."), button("Show the whole page", glance.whole), button("Take it off Home", glance.off)]
          : [h("p", {}, "Nothing on this page yet."), button("Open it", () => glance.open(""))]));
      const one = glance.only && blocks[0] ? drawn.get(glance.only) : null;
      glance.drawn(page, glance.only ? blocks[0] || null : null, one ? one.tools : []);
    }

    let coverWas = "";
    async function drawCover(page) {
      const is = page.picture || "";
      if (is === coverWas) return;
      coverWas = is;
      cover.style.backgroundImage = "";
      if (!is) return;
      try {
        const src = await K.picture(env.call, is);
        if (coverWas === is) cover.style.backgroundImage = `url("${src}")`;
      } catch (e) { coverWas = null; }
    }

    let headWas = "";
    function drawHead(page) {
      const is = JSON.stringify([page.icon, page.title, page.about, page.tags, V.draft]);
      if (is === headWas || (head.contains(document.activeElement) && typing.size)) return;
      const had = head.contains(document.activeElement) ? focusKey(document.activeElement) : null;
      headWas = is;
      const set = (name) => (value) => ({ op: "page", set: { [name]: value } });
      const face = h("button", { class: `pv-icon${page.icon ? "" : " none"}`, type: "button", title: look ? null : "Choose an icon", "aria-label": look ? "Its icon" : "Choose an icon", disabled: look, onclick: () => K.pickFace(face, page.icon, (icon) => act({ op: "page", set: { icon } })) }, page.icon || h("span", { html: icon("plus") }));
      const title = edit({ tag: "h1", cls: "pv-title", key: "title", value: page.title === "New page" ? "" : page.title, placeholder: "Name this page", op: set("title"), enter: () => { const first = parts.querySelector(".pe"); if (first) first.focus(); } });
      const about = page.about || !V.draft ? edit({ tag: "p", cls: "pv-about", key: "about", value: page.about || "", placeholder: "What it's for (Abdoh reads this, too)", op: set("about") }) : null;
      const tags = h("div", { class: "pv-tags" }, (page.tags || []).map((t) => h("span", { class: "pv-tag" }, t, V.draft ? null : h("button", { type: "button", "aria-label": `Take the tag ${t} away`, html: icon("x"), onclick: () => act({ op: "page", set: { tags: page.tags.filter((x) => x !== t) } }) }))),
        V.draft ? null : h("button", { class: "pv-tag add", type: "button", onclick: (e) => K.form(e.currentTarget, [{ name: "tag", label: "Tag", placeholder: "work, home…" }], ({ tag }) => { if (tag) act({ op: "page", set: { tags: [...new Set([...(page.tags || []), ...tag.split(",").map((t) => t.trim()).filter(Boolean)])] } }); }, { label: "A tag" }) }, "+ tag"));
      head.replaceChildren(face, title, about || "", tags);
      if (had) focusOn(had);
    }

    function drawEmpty(page) {
      empty.hidden = page.blocks.length > 0 || V.draft;
      end.hidden = V.draft || !page.blocks.length;
      if (empty.hidden || empty.childElementCount) return;
      const quick = [["list", "To-dos"], ["text", "Text"], ["goals", "Goals"], ["habits", "Habits"], ["table", "Table"], ["board", "Board"]];
      empty.append(h("p", {}, "An empty page. Ask Abdoh below for what should be on it, or start with one of these:"),
        h("div", { class: "pv-quick" }, quick.map(([type, label]) => h("button", { class: "pv-quick-one", type: "button", onclick: () => add(type, {}) }, h("span", { html: icon(PageParts.KINDS[type].icon) }), label)),
          h("button", { class: "pv-quick-one", type: "button", onclick: (e) => addMenu(e.currentTarget, null) }, h("span", { html: icon("dots") }), "Everything")));
    }

    /* A part: its handle, its title and what's in it. */
    function frame(block) {
      const kind = PageParts.KINDS[block.type], bare = kind.bare;
      const handle = V.draft ? null : button("pb-grip", "grip", `${kind.label}: move it, or its menu`, (e) => blockMenu(block.id, e.currentTarget), { onpointerdown: (e) => K.drag(e, one, { items: () => [...parts.children], zones: () => [parts], grid: true, scroll, drop: ({ before }) => act({ op: "move", block: block.id, before: before ? before.dataset.b : null }) }) });
      const plus = V.draft ? null : button("pb-plus", "plus", "Add a part under this", (e) => addMenu(e.currentTarget, block.id));
      const made = PageParts.draw(block, V);
      const alone = glance && glance.only, folded = block.folded && !alone;
      const title = bare || alone ? null : h("header", { class: "pb-head" }, block.icon ? h("span", { class: "pb-face" }, block.icon) : null,
        edit({ tag: "h3", cls: "pb-title", key: "title", block: block.id, value: block.title || "", placeholder: kind.label, op: (value) => ({ op: "set", block: block.id, set: { title: value } }) }),
        made.tools ? h("div", { class: "pb-tools" }, made.tools) : null,
        h("button", { class: "pb-fold", type: "button", title: block.folded ? "Open it" : "Fold it", "aria-label": block.folded ? "Open it" : "Fold it", "aria-expanded": String(!block.folded), html: icon("fold"), onclick: () => act({ op: "set", block: block.id, set: { folded: !block.folded } }) }));
      const one = h("section", { class: `pb pb-${block.type}${block.title ? "" : " untitled"}${folded ? " folded" : ""}${bare ? " bare" : ""}${kind.quiet ? " quiet" : ""}`, "data-b": block.id, "data-w": block.width || "full", style: K.paint(block.colour), "aria-label": block.title || kind.label },
        V.draft || glance ? null : h("div", { class: "pb-side" }, plus, handle), title, folded ? null : h("div", { class: "pb-body" }, made.nodes));
      if (block.colour) one.classList.add("coloured");
      one.addEventListener("keydown", (e) => {
        if (!e.altKey || e.ctrlKey || !e.shiftKey || (e.key !== "ArrowUp" && e.key !== "ArrowDown")) return;
        e.preventDefault();
        nudge(block.id, e.key === "ArrowUp" ? -1 : 1);
      });
      return { node: one, gone: made.gone || null, tools: made.tools || [] };
    }

    function nudge(id, by) {
      const all = V.page.blocks, at = all.findIndex((b) => b.id === id), to = at + by;
      if (at < 0 || to < 0 || to >= all.length) return;
      const had = focusKey(document.activeElement), before = by < 0 ? all[to].id : (all[to + 1] || {}).id || null;
      act({ op: "move", block: id, before });
      if (had) focusOn(had);
      const moved = V.part(id);
      if (moved) moved.scrollIntoView({ block: "nearest", behavior: K.still() ? "auto" : "smooth" });
    }

    /* ---------- words you can click into ---------- */

    /* Words that are edited where they stand. `op(value)`: the step that keeps them. `enter(rest)`,
       `gone()` (Backspace in an empty one), `tab(by)`, `lines(list)`: what those do here. `long`: more
       than a line. `show(text)`: how it looks when it isn't being edited. */
    function edit({ tag = "div", cls = "", key, block = "", item = "", value = "", placeholder = "", op, enter, gone, tab, lines, long = false, show = null, smart = null, label = "", mode = null }) {
      const field = h(tag, { class: `pe ${cls}`, "data-f": [block, item, key].join("/"), "data-ph": placeholder, role: "textbox", "aria-label": label || placeholder || key, "aria-multiline": long ? "true" : null, spellcheck: V.phone ? null : "true", inputmode: mode });
      const plain = () => field.textContent.replace(/\u00a0/g, " ");
      const rest = () => { if (show) field.replaceChildren(show(value)); else field.textContent = value; };
      rest();
      if (V.draft) return field;
      field.setAttribute("contenteditable", "plaintext-only");
      if (field.contentEditable !== "plaintext-only") field.setAttribute("contenteditable", "true");
      field.tabIndex = 0;
      const name = [block, item, key].join("/");
      let was = value;
      field.addEventListener("pointerdown", (e) => { if (e.target.closest("a")) e.preventDefault(); });  // a link in it is a link
      field.addEventListener("focus", () => { was = value; if (show && plain() !== value) { field.textContent = value; caret(field, value.length); } });
      field.addEventListener("input", () => {
        const now = long ? plain() : plain().replace(/\s*\n\s*/g, " ");
        if (now === value) return;
        value = now;
        if (!now) field.replaceChildren();
        if (key === "text" && now === "/" && block && !long) { value = ""; field.replaceChildren(); later(name, op("")); addMenu(field, block); return; }
        later(name, op(now.trim() ? now : ""));
      });
      field.addEventListener("blur", () => {
        if (!field.isConnected) return;
        const now = value.trim();
        if (smart && now && now !== was) { const made = smart(now); if (made) { typing.delete(name); act(made); return; } }
        if (typing.size) flush();
        rest();
        if (stale && !sending) reload();
      });
      field.addEventListener("paste", (e) => {
        const text = e.clipboardData ? e.clipboardData.getData("text/plain") : "";
        if (!text) return;
        e.preventDefault();
        const many = text.replace(/\r/g, "").split("\n").map((l) => l.trim()).filter(Boolean);
        if (lines && many.length > 1) { lines(many.map((l) => l.replace(/^(?:[-*•]|\d+[.)])\s+(?:\[[ xX]\]\s*)?/, ""))); return; }
        document.execCommand("insertText", false, long ? text : many.join(" "));
      });
      field.addEventListener("keydown", (e) => {
        if (e.isComposing) return;
        if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); field.blur(); return; }
        if (e.key === "Enter" && !e.shiftKey && !(long && !e.ctrlKey)) {
          e.preventDefault();
          if (!enter) { field.blur(); return; }
          const at = caretAt(field), text = value;
          enter(at > 0 && at < text.length ? [text.slice(0, at).trim(), text.slice(at).trim()] : [text, ""], at === 0 && text);
        } else if (e.key === "Backspace" && gone && !plain()) { e.preventDefault(); gone(); }
        else if (e.key === "Tab" && tab) { if (tab(e.shiftKey ? -1 : 1) !== false) e.preventDefault(); }
        else if ((e.key === "ArrowUp" || e.key === "ArrowDown") && !e.altKey && !e.shiftKey && !e.ctrlKey && !long) {
          const all = [...node.querySelectorAll(".pe")], next = all[all.indexOf(field) + (e.key === "ArrowUp" ? -1 : 1)];
          if (next) { e.preventDefault(); next.focus(); caret(next, next.textContent.length); }
        }
      });
      return field;
    }
    function caret(field, at) {
      const text = field.firstChild, range = document.createRange(), chosen = getSelection();
      if (text && text.nodeType === 3) range.setStart(text, Math.min(at, text.length)); else range.selectNodeContents(field);
      range.collapse(text && text.nodeType === 3 ? true : false);
      chosen.removeAllRanges();
      chosen.addRange(range);
    }
    function caretAt(field) {
      const chosen = getSelection();
      if (!chosen.rangeCount || !field.contains(chosen.anchorNode)) return field.textContent.length;
      const range = chosen.getRangeAt(0).cloneRange();
      range.selectNodeContents(field);
      range.setEnd(chosen.anchorNode, chosen.anchorOffset);
      return range.toString().length;
    }
    const focusKey = (n) => {
      const field = n && n.closest && n.closest("[data-f]");
      return field ? { key: field.dataset.f, at: field.classList.contains("pe") ? caretAt(field) : null } : null;
    };
    function focusOn(where) {
      const { key, at = null } = typeof where === "string" ? { key: where } : where;
      const field = [...node.querySelectorAll("[data-f]")].find((n) => n.dataset.f === key);
      if (!field) return;
      field.focus({ preventScroll: true });
      if (field.classList.contains("pe")) caret(field, at == null ? field.textContent.length : at);
      field.scrollIntoView({ block: "nearest" });
    }

    /* ---------- menus ---------- */

    function add(type, { after = null, before = null, more = {} } = {}) {
      const block = PageParts.fresh(type, more);
      act({ op: "add", block, ...(after ? { after } : before ? { before } : {}) });
      const made = V.part(block.id);
      if (!made) return;
      made.scrollIntoView({ block: "nearest", behavior: K.still() ? "auto" : "smooth" });
      const first = made.querySelector(".pb-body .pe, .pb-body input, .pb-body textarea") || made.querySelector(".pe");
      if (first) first.focus({ preventScroll: true });
    }
    function addMenu(anchor, after) {
      const lines = PageParts.ORDER.map((name) => {
        const [type, more] = name.split("+"), kind = more ? PageParts.EXTRA[more] : PageParts.KINDS[type];
        return { icon: kind.icon, label: kind.label, hint: kind.line, also: kind.also, run: () => add(type, { after, more: kind.more }) };
      });
      const asks = { icon: "spark", label: "Ask Abdoh for a part", hint: "“a packing list for snow”", run: () => ask.start("Add ") };
      K.menu(anchor, [...lines, null, asks], { find: "What should it be?", label: "Add a part", wide: true });
    }

    function blockMenu(id, anchor) {
      const block = B.blockOf(V.page, id);
      if (!block) return;
      const kind = PageParts.KINDS[block.type], all = V.page.blocks, at = all.indexOf(block);
      const set = (changes) => () => act({ op: "set", block: id, set: changes });
      const own = (kind.menu ? kind.menu(block, V, anchor) : []).filter(Boolean);
      K.menu(anchor, [
        ...own, own.length ? null : undefined,
        V.phone ? { icon: "plus", label: "Add a part under this", run: () => addMenu(anchor, id) } : undefined,
        { icon: "spark", label: "Ask Abdoh about it", off: V.page.private, run: () => ask.about(block.title || kind.label) },
        kind.turns ? { icon: "turn", label: "Turn into", more: () => kind.turns.map((t) => ({ icon: PageParts.KINDS[t].icon, label: PageParts.KINDS[t].label, run: () => act({ op: "turn", block: id, type: t }) })) } : undefined,
        { icon: "table", label: "How wide", more: () => [["", "As wide as the page"], ["half", "Half"], ["third", "A third"]].map(([width, label]) => ({ label, on: (block.width || "") === width, run: set({ width }) })) },
        kind.quiet && !block.title ? { icon: "heading", label: "Give it a title", run: () => { const one = V.part(id); if (one) { one.classList.add("naming"); focusOn(`${id}//title`); } } } : undefined,
        kind.bare ? undefined : { icon: "flag", label: "Icon", run: () => K.pickFace(anchor, block.icon, (face) => act({ op: "set", block: id, set: { icon: face } })) },
        K.swatches(block.colour, (colour) => { K.closeMenu(); set({ colour })(); }),
        null,
        { icon: "up", label: "Move up", off: at === 0, keys: "Alt+Shift+↑", run: () => nudge(id, -1) },
        { icon: "fold", label: "Move down", off: at === all.length - 1, keys: "Alt+Shift+↓", run: () => nudge(id, 1) },
        { icon: "copy", label: "Duplicate", run: () => act({ op: "copy", block: id }) },
        env.home ? { icon: "home", label: env.home.has(V.page, block) ? "Take it off Home" : "Put it on Home", hint: env.home.has(V.page, block) ? "" : "This part as a card", run: () => env.home.put(V.page, block) } : undefined,
        { icon: "trash", label: "Delete", danger: true, run: () => { act({ op: "remove", block: id }); canUndo(`${block.title || kind.label} deleted.`); } },
      ].filter((l) => l !== undefined), { label: block.title || kind.label });
    }

    /* How the page looks: everything on one small board, shown on the page as you try it. */
    function looks() {
      const page = V.page;
      if (!page || V.draft) return;
      const set = (name, value) => { act({ op: "page", set: { [name]: value } }); draw(); };
      const body = h("div", { class: "pm-looks" });
      const choice = (name, label, options) => h("div", { class: "pm-choice", role: "group", "aria-label": label }, h("span", {}, label), h("div", {}, options.map(([value, said, cls]) =>
        h("button", { type: "button", class: `${cls || ""}${(V.page[name] || "") === value ? " on" : ""}`, "aria-pressed": String((V.page[name] || "") === value), onclick: () => set(name, value) }, said))));
      const draw = () => body.replaceChildren(
        h("b", {}, "Colour"), K.swatches(V.page.colour, (colour) => set("colour", colour), "Abdoh's green"),
        h("b", {}, "At the top"),
        h("div", { class: "pm-covers", style: K.paint(V.page.colour) }, Object.entries(K.COVERS).map(([name, said]) => h("button", { type: "button", class: !V.page.picture && (V.page.cover || "glow") === name ? "on" : "", onclick: () => { act({ op: "page", set: { cover: name, picture: "" } }); draw(); } }, h("i", { class: "pv-cover", "data-cover": name }), said)),
          h("button", { type: "button", class: V.page.picture ? "on" : "", onclick: () => own() }, h("i", { class: "pm-photo", html: icon("picture") }), "Photo")),
        choice("font", "Letters", [["", "Abdoh's"], ["serif", "Serif", "serif"], ["mono", "Mono", "mono"], ["hand", "Hand", "hand"]]),
        choice("text", "Size", [["small", "Small"], ["", "Normal"], ["big", "Big"]]),
        choice("width", "Width", [["narrow", "Narrow"], ["", "Normal"], ["wide", "Wide"]]),
        choice("paper", "Paper", [["", "Plain"], ["dots", "Dots"], ["lines", "Lines"], ["grid", "Grid"], ["tint", "Tinted"]]),
        V.page.private ? "" : h("button", { class: "btn small ghost", type: "button", onclick: () => { K.closeMenu(); ask.start("Make this page look "); } }, h("span", { html: icon("spark") }), "Ask Abdoh for a look"));
      const own = async () => {
        K.closeMenu();
        const mine = turn, got = await env.pick();
        if (mine !== turn || !got) return;
        if (got.ok) act({ op: "page", set: { picture: got.file } }); else if (got.error) env.toast(got.error, true);
      };
      draw();
      K.menu(looksButton, [body], { label: "How this page looks", wide: true });
    }

    function more() {
      if (!V.page || V.draft) return;
      const page = V.page, set = (changes) => () => act({ op: "page", set: changes });
      K.menu(moreButton, [
        { icon: "pin", label: page.pinned ? "Unpin" : "Pin it", hint: page.pinned ? "" : "At the top of My pages", run: set({ pinned: !page.pinned }) },
        { icon: "lock", label: "Private", hint: "Abdoh doesn't read or change it", on: !!page.private, run: set({ private: !page.private }) },
        { icon: "history", label: "Earlier versions", run: () => versions() },
        null, ...env.more(page),
      ], { label: "More" });
    }

    async function versions() {
      flush();
      const id = V.page.id, mine = turn;
      if (!(await settled(mine))) return;
      const got = await env.call("versions", id);
      if (mine !== turn || !got) return;
      if (!got.ok) { env.toast(got.error, true); return; }
      const who = { you: "You", abdoh: "Abdoh", phone: "Your phone" };
      if (!got.versions.length) { env.toast("No earlier versions yet. Abdoh keeps one now and then while the page changes."); return; }
      K.menu(moreButton, got.versions.map((v) => ({ icon: "history", label: `${B.sayDay(v.at)}`, hint: `${who[v.by] || ""} · ${v.parts} ${v.parts === 1 ? "part" : "parts"}${v.title && v.title !== V.page.title ? ` · ${v.title}` : ""}`, run: async () => {
        const back = await env.call("back_to", id, v.rev);
        if (mine !== turn || !back) return;
        if (!back.ok) { env.toast(back.error, true); return; }
        take(back);
        redraw();
        env.undo("This is how it was then.", () => env.call("undo", id, back.step));
      } })), { label: "Earlier versions", wide: true });
    }

    /* ---------- opening, leaving, hearing from Abdoh ---------- */

    function clear() {
      turn += 1;
      queue = []; typing.clear(); stale = false; clearTimeout(typingTimer);
      for (const one of drawn.values()) if (one.gone) one.gone();
      drawn.clear();
      parts.replaceChildren();
      empty.replaceChildren();
      headWas = ""; coverWas = null;
      K.closeMenu(false);
      V.page = null; V.draft = false; V.view = {};
      node.classList.remove("writing");
      bar.classList.remove("low");  // the next one begins at its top
      say("");
    }
    function leave() {  // what isn't sent yet is sent; nothing of this page goes on
      if (V.page && !V.draft) {
        flush(false);
        const notes = noted;
        if (queue.length) env.call("change", V.page.id, queue).then((done) => { if (done && done.ok) for (const note of notes) note.step = done.step; if (done && !done.ok) env.toast(done.error, true); });
      }
      noted = [];
      clear();
      ask.leave();
    }

    let showing = 0;
    /* true: it's there; false: it couldn't be; null: something else was opened or closed meanwhile. */
    async function show(id) {
      const mine = (showing += 1);
      if (V.page && V.page.id === id && !V.draft) return true;
      const got = await env.call("get", id);  // what's there stays until then
      if (mine !== showing) return null;
      if (!got || !got.ok) { if (got) { if (glance) glance.gone(); else env.toast(got.error, true); } return false; }
      leave();
      take(got);
      scroll.scrollTop = 0;
      redraw();
      ask.page(V.page);
      return true;
    }

    /* A page Abdoh is writing: it fills in. Its things get ids by their place, so what's there
       already stays as it is. */
    function draft(value) {
      if (value.over) { if (V.draft && !value.made) { clear(); ask.leave(); } return; }  // a made one is shown over it
      if (!V.draft) { showing += 1; leave(); V.draft = true; node.classList.add("writing"); scroll.scrollTop = 0; }
      const page = structuredClone(value.page);
      page.id = "";
      page.blocks.forEach((b, n) => {
        b.id = `d${n}`;
        const columns = {};
        (b.columns || []).forEach((c, m) => { columns[c.id] = `c${m}`; c.id = `c${m}`; });
        (b.items || []).forEach((i, m) => {
          i.id = `d${n}i${m}`;
          if (i.column) i.column = columns[i.column];
          if (i.cells) i.cells = Object.fromEntries(Object.entries(i.cells).map(([c, v]) => [columns[c], v]));
        });
      });
      const near = scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 240;
      V.page = page;
      redraw();
      ask.page(page, true);
      if (near) scroll.scrollTo({ top: scroll.scrollHeight, behavior: K.still() ? "auto" : "smooth" });
    }

    /* A page that isn't one of yours (yet): it's shown as it would be. */
    function lookAt(page) {
      leave();
      V.draft = true;
      V.page = page;
      scroll.scrollTop = 0;
      redraw();
    }

    function event(kind, value) {
      if (kind === "page_changed" && V.page && !V.draft && value.id === V.page.id) {
        if (sending || queue.length || typing.size) { if (value.rev > V.rev + 1) stale = true; } else if (value.rev > V.rev) reload();
      } else if (kind === "page_busy" && V.page && value.id === V.page.id) {
        V.busy = new Set(value.busy);
        redraw();
      } else ask.event(kind, value);
    }

    node.addEventListener("keydown", (e) => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey || !["z", "y"].includes(e.key.toLowerCase())) return;
      const field = e.target.closest("textarea, input, .pe");
      if (field && typing.size) return;  // the word being typed first, as anywhere
      e.preventDefault();
      back(e.key.toLowerCase() === "y" || e.shiftKey ? "redo" : "undo");
    });
    const keep = () => flush();
    const hidden = () => { if (document.hidden) flush(); };  // a phone may end the app then
    addEventListener("pagehide", keep);
    document.addEventListener("visibilitychange", hidden);

    /* This part is meant: it's scrolled to and lights up. */
    function point(id) {
      const one = V.part(id);
      if (!one) return;
      one.scrollIntoView({ block: "center" });
      one.classList.add("new");
      setTimeout(() => one.classList.remove("new"), 1600);
    }

    const backTo = (name) => { const b = bar.querySelector(".pv-back"); b.title = `Back to ${name} (Esc)`; b.lastElementChild.textContent = name; };

    return { node, show, look: lookAt, draft, event, point, backTo, reload: () => reload(),
      leave: () => { showing += 1; leave(); }, id: () => (V.page && V.page.id) || "", drafting: () => V.draft, busy: () => Boolean(sending || queue.length || typing.size),
      close: () => { leave(); removeEventListener("pagehide", keep); document.removeEventListener("visibilitychange", hidden); node.remove(); } };
  }

  /* ---------- asking Abdoh, at the bottom of the page ---------- */

  function PageAsk(V) {
    const { env } = V;
    let about = "", waiting = false;
    const box = h("textarea", { rows: 1, placeholder: V.phone ? "Ask, or say what to change…" : "Ask Abdoh, or tell it what to change…", "aria-label": "Ask Abdoh about this page" });
    const chip = h("span", { class: "pa-about", hidden: true });
    const said = h("div", { class: "pa-said", role: "status", "aria-live": "polite", hidden: true });
    const ideas = h("div", { class: "pa-ideas" });
    const go = button("pa-go", "up", "Ask", () => send());
    const mic = button("pa-mic", "mic", "Speak", () => env.talk());
    const node = h("div", { class: "pa" }, said, ideas, h("div", { class: "pa-box" }, mic, chip, box, go));
    const size = () => { box.style.height = "auto"; box.style.height = `${Math.min(box.scrollHeight, 130)}px`; go.disabled = !box.value.trim(); };
    const tell = (text, kind = "") => { said.hidden = !text; said.dataset.kind = kind; said.replaceChildren(h("span", {}, text), text && kind !== "busy" ? button("pa-close", "x", "Close", () => tell("")) : ""); };
    box.addEventListener("input", size);
    box.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); }
      else if (e.key === "Escape" && (box.value || about)) { e.preventDefault(); e.stopPropagation(); box.value = ""; on(""); size(); }
    });
    function on(part) {
      about = part;
      chip.hidden = !part;
      chip.replaceChildren(part, button("", "x", "About the whole page", () => on("")));
    }
    async function send() {
      const text = box.value.trim();
      if (!text || !V.page || V.draft) return;
      V.flush();
      const mine = V.page.id, whole = about ? `On this page, about “${about}”: ${text}` : text;
      go.disabled = true;
      const done = await env.call("ask", whole, mine);
      if (!done || !done.ok) { if (done) tell(done.error, "bad"); size(); return; }  // what you wrote stays
      box.value = "";
      on("");
      size();
      waiting = true;
      tell("Thinking…", "busy");
    }
    function start(text) { box.value = text; size(); box.focus(); box.setSelectionRange(text.length, text.length); }

    /* What fits this page, a tap away. */
    function offer(page) {
      const has = (type) => page.blocks.some((b) => b.type === type && (b.items || []).length);
      const list = [has("list") || has("board") ? "What's next for me here?" : "", has("goals") ? "How far am I?" : "", has("table") ? "Sum this up" : "",
        page.blocks.length ? "What's missing on this page?" : "Fill this page for me", "Make it prettier"].filter(Boolean).slice(0, 3);
      ideas.replaceChildren(...list.map((text) => h("button", { type: "button", onclick: () => { box.value = text; send(); } }, text)));
    }
    return {
      node, start, about: (part) => { on(part); box.focus(); },
      private(on) { if (on !== node.hidden) { node.hidden = on; if (on && node.contains(document.activeElement)) document.activeElement.blur(); } },
      page(page, writing = false) {
        node.classList.toggle("writing", writing);
        if (writing) { ideas.replaceChildren(); tell(page.title ? `Writing ${page.title}…` : "Writing your page…", "busy"); } else { offer(page); if (said.dataset.kind === "busy") tell(""); }
      },
      leave() { box.value = ""; on(""); size(); waiting = false; tell(""); },
      event(kind, value) {
        if (kind === "history" && /^Abdoh: /.test(value)) { if (waiting || !said.hidden || mic.dataset.on) tell(value.slice(7)); }
        else if (kind === "history" && /^You: /.test(value)) { waiting = true; tell("Thinking…", "busy"); }
        else if (kind === "status") {
          const hears = value === "Listening to you...", works = value === "Thinking..." || value === "Speaking";
          if (hears) { mic.dataset.on = "1"; waiting = true; tell("Listening…", "busy"); }
          else if (!works) { delete mic.dataset.on; if (said.dataset.kind === "busy" && !node.classList.contains("writing")) tell(""); waiting = false; }
          mic.classList.toggle("hears", hears);
        } else if (kind === "activity" && value && waiting) tell(`${value}…`, "busy");
      },
    };
  }

  return { open };
})();
