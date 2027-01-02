/* Searching, the same everywhere (ABDOH_EPIC_27.md): how well a text answers what was typed, the
   found words marked, and a search field with its list of answers. */
"use strict";

const Find = (() => {
  /* Without accents and case: "Überblick" is found by "uber", "أحمد" by "احمد". */
  const plain = (text) => String(text == null ? "" : text).normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
  const wordsOf = (typed) => plain(typed).split(/\s+/).filter(Boolean);

  /* The whole of it first, then its start, a word's start, anywhere in it, its letters in order
     (of a longer word); 0: not at all. Both are plain already. */
  function one(t, q) {
    if (t === q) return 100;
    if (t.startsWith(q)) return 80;
    let at = t.indexOf(q);
    if (at >= 0) {
      for (; at >= 0; at = t.indexOf(q, at + 1)) if (/[\s/._-]/.test(t[at - 1])) return 60;
      return 40;
    }
    if (q.length < 3) return 0;
    at = 0;
    for (const ch of q) { at = t.indexOf(ch, at); if (at < 0) return 0; at += 1; }
    return 15;
  }

  /* Several words are found in any order, each somewhere in it. */
  function score(text, typed) {
    const q = plain(typed).trim();
    if (!q) return 1;
    const t = plain(text);
    const whole = one(t, q);
    if (whole >= 40 || !/\s/.test(q)) return whole;
    const each = Math.min(...wordsOf(q).map((w) => one(t, w)));
    return each >= 40 ? Math.min(each, 50) : whole;
  }

  /* The text with what was typed in <mark>: nodes for append(). */
  function mark(text, typed) {
    const words = wordsOf(typed).sort((a, b) => b.length - a.length);
    const chars = [...String(text == null ? "" : text)];
    if (!words.length || !chars.length) return [chars.join("")];
    let flat = "";
    const from = [];  // each letter of `flat`: which character it came from
    chars.forEach((ch, i) => { for (const c of plain(ch)) { flat += c; for (let n = c.length; n; n -= 1) from.push(i); } });
    const on = new Set();
    for (const w of words) {
      for (let at = flat.indexOf(w); at >= 0; at = flat.indexOf(w, at + w.length)) for (let i = at; i < at + w.length; i += 1) on.add(from[i]);
    }
    const parts = [];
    chars.forEach((ch, i) => {
      const last = parts[parts.length - 1];
      if (last && last.on === on.has(i)) last.text += ch; else parts.push({ on: on.has(i), text: ch });
    });
    return parts.map((p) => {
      if (!p.on) return p.text;
      const node = document.createElement("mark");
      node.textContent = p.text;
      return node;
    });
  }

  /* The best answers first: `text(item)` is what counts, `more(item)` counts a little. */
  function best(items, typed, { text = (i) => i.title, more = () => "", most = 12 } = {}) {
    const found = [];
    for (const item of items) {
      const main = score(text(item), typed), also = more(item) ? score(more(item), typed) : 0;
      const s = Math.max(main, also >= 40 ? 30 : 0);
      if (s) found.push({ item, s });
    }
    const good = found.some((f) => f.s >= 30) ? found.filter((f) => f.s >= 30) : found;  // letters in order: only when there's nothing better
    return good.sort((a, b) => b.s - a.s).slice(0, most).map((f) => f.item);
  }

  /* A search field over a page: what fits is listed under it. `items(give)` gives the things to find
     ({title, line, words}), each time you go into the field; `pick(item)` goes there. */
  function field({ label, items, pick, most = 12 }) {
    let all = [], shown = [], at = 0;
    const id = `find-${Math.random().toString(36).slice(2, 8)}`;
    const make = (tag, cls, attrs = {}) => { const n = document.createElement(tag); n.className = cls; for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v); return n; };
    const input = make("input", "find-input", { type: "search", placeholder: label, "aria-label": label, spellcheck: "false", autocomplete: "off",
      role: "combobox", "aria-expanded": "false", "aria-controls": id, "data-later": "" });
    const list = make("div", "find-list", { id, role: "listbox", "aria-label": label });
    list.hidden = true;
    const box = make("div", "find-field", { role: "search" });
    box.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>';
    box.append(input, list);

    const shut = () => { list.hidden = true; input.setAttribute("aria-expanded", "false"); input.removeAttribute("aria-activedescendant"); };
    const light = () => [...list.children].forEach((n, i) => {
      if (n.getAttribute("role") !== "option") return;
      n.classList.toggle("on", i === at);
      n.setAttribute("aria-selected", String(i === at));
      if (i === at) { n.scrollIntoView({ block: "nearest" }); input.setAttribute("aria-activedescendant", n.id); }
    });
    const go = (item) => { if (!item) return; input.value = ""; shut(); input.blur(); pick(item); };
    function draw() {
      const typed = input.value.trim();
      if (!typed) { shut(); return; }
      shown = best(all, typed, { more: (i) => `${i.words || ""} ${i.line || ""}`, most });
      at = 0;
      list.replaceChildren(...shown.map((item, i) => {
        const row = make("button", "find-row", { type: "button", role: "option", id: `${id}-${i}`, tabindex: "-1" });
        const name = document.createElement("b"), line = document.createElement("small");
        name.append(...mark(item.title, typed));
        line.append(...mark(item.line || "", typed));
        row.append(name, line);
        row.onmousemove = () => { if (at !== i) { at = i; light(); } };
        row.onmousedown = (e) => e.preventDefault();  // the cursor stays in the field
        row.onclick = () => go(item);
        return row;
      }));
      if (!shown.length) { const none = make("p", "find-none"); none.textContent = "Nothing found."; list.append(none); }
      list.hidden = false;
      input.setAttribute("aria-expanded", "true");
      light();
    }
    /* What there is may still be coming in while you type: the list grows with it. */
    input.addEventListener("focus", () => items((found) => { all = found; if (input.value.trim() && document.activeElement === input) draw(); }));
    input.addEventListener("blur", shut);
    input.addEventListener("input", draw);
    input.addEventListener("keydown", (e) => {
      if (e.isComposing) return;
      const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
      if (step && shown.length && !list.hidden) { e.preventDefault(); at = (at + step + shown.length) % shown.length; light(); }
      else if (e.key === "Enter") { e.preventDefault(); if (!list.hidden) go(shown[at]); }
      else if (e.key === "Escape" && input.value) { e.preventDefault(); e.stopPropagation(); input.value = ""; shut(); }
    });
    return box;
  }

  /* What a settings page has: every name on it, with its card and what's said about it.
     `words`: other names people use ({"Microphone": "mic headset"}). Lists of what's yours, not
     settings (data-yours), aren't in it. */
  const named = (n) => [...n.childNodes].filter((c) => c.nodeType === 3).map((c) => c.textContent).join("").trim() || n.textContent.trim();
  /* What's said about it, also what's behind its Details, without the buttons in it. */
  function said(node) {
    if (!node.querySelector("button")) return node.textContent.trim();
    const copy = node.cloneNode(true);
    copy.querySelectorAll("button").forEach((button) => button.remove());
    return copy.textContent.replace(/\s+/g, " ").trim();
  }

  function rows(root, words = {}) {
    const seen = new Map();
    return [...root.querySelectorAll("h2, h3, b, .field > label, .row > label")].filter((node) => !node.closest("[data-yours]")).map((node) => {
      const title = named(node), box = node.closest(".card"), head = box && box.querySelector("h2, h3");
      const about = node.parentElement.querySelector(":scope > small") || (node === head && box.querySelector("small, .lead"));
      const line = [head && node !== head ? named(head) : "", about ? said(about) : ""].filter(Boolean).join(" · ");
      const nth = seen.get(title) || 0;  // the same name can be there twice
      seen.set(title, nth + 1);
      return { title, line, words: words[title] || "", node, nth };
    }).filter((item) => item.title);
  }

  /* ----- a field over a list, that hides what doesn't fit (story 361) ----- */

  const LEAST = 8;  // a shorter list needs no search
  const GLASS = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>';
  const boxes = new Map();  // name -> its field: a page may draw its list again and again
  const has = (text, typed) => { const t = plain(text); return wordsOf(typed).every((w) => t.includes(w)); };

  /* Called each time the list was drawn. `rows()`: its nodes; `groups()`: what's hidden when
     nothing in it fits; `more()`: nodes that show only when they're searched for; `place(box)`:
     puts the field on the page; `drawn(typed)`: what else changes. */
  function box(name, { label, rows: list, place, groups = () => [], more = () => [], least = LEAST, drawn = () => {} }) {
    let own = boxes.get(name);
    if (!own) {
      const node = document.createElement("label"), input = document.createElement("input"), none = document.createElement("small");
      node.className = "search find-box";
      node.innerHTML = GLASS;
      Object.assign(input, { type: "search", placeholder: label, autocomplete: "off", spellcheck: false });
      input.setAttribute("aria-label", label);
      none.setAttribute("role", "status");
      node.append(input, none);
      own = { node, input, none, gone: new Set(), left: 0 };
      const now = () => own.look();
      input.addEventListener("input", now);
      input.addEventListener("blur", () => { own.left = performance.now(); });
      input.addEventListener("keydown", (e) => { if (e.key === "Escape" && input.value) { e.preventDefault(); e.stopPropagation(); input.value = ""; now(); } });
      boxes.set(name, own);
    }
    own.look = () => {
      const typed = own.input.value.trim(), all = list();
      const show = (n, on) => {  // what's hidden for another reason stays hidden
        if (!on && !n.hidden) { n.hidden = true; own.gone.add(n); } else if (on && own.gone.delete(n)) n.hidden = false;
      };
      for (const n of own.gone) if (!n.isConnected) own.gone.delete(n);
      own.node.hidden = all.length < least && !typed;
      let some = false;
      for (const n of all) { const fits = !typed || has(n.textContent, typed); show(n, fits); some = some || fits; }
      for (const n of more()) { n.hidden = !typed || !has(n.textContent, typed); some = some || !n.hidden; }
      for (const g of groups()) show(g, !typed || all.some((n) => g.contains(n) && !n.hidden));
      own.none.textContent = typed && !some ? "Nothing found" : "";
      drawn(typed);
    };
    if (!own.node.isConnected) {
      const back = own.left && performance.now() - own.left < 100;  // the page was drawn again while you typed
      place(own.node);
      if (back) own.input.focus({ preventScroll: true });
    }
    own.look();
    return own.node;
  }
  const typed = (name) => (boxes.has(name) ? boxes.get(name).input.value.trim() : "");
  const clear = (name) => { const own = boxes.get(name); if (own && own.input.value) { own.input.value = ""; own.look(); } };

  /* ----- the bar that finds words in what shows (Ctrl+F) ----- */

  const CAN_MARK = typeof CSS !== "undefined" && CSS.highlights && typeof Highlight !== "undefined";
  let open = null;

  /* `root()`: where it looks, but not in `skip` (a selector); `host()`: the part of the window the
     bar sits in the corner of; `exactly`: look for `query`, whatever is selected; `closed(back, query)`: `back`, when you closed it yourself. */
  function bar({ label, query = "", exactly = false, root, host, skip = "", closed = () => {} }) {
    if (open) open.close(false);
    const picked = String((window.getSelection && window.getSelection()) || "");
    const button = (title, path, run, cls = "") => {
      const b = document.createElement("button");
      Object.assign(b, { className: "cx-icon-btn", type: "button", title, onclick: run });
      b.setAttribute("aria-label", title);
      b.innerHTML = `<span class="cx-ico small ${cls}"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${path}</svg></span>`;
      return b;
    };
    const node = document.createElement("div"), input = document.createElement("input"), count = document.createElement("small");
    Object.assign(node, { className: "cx-findbar", id: "cx-find", innerHTML: `<span class="cx-ico small">${GLASS}</span>` });
    node.setAttribute("role", "search");
    Object.assign(input, { className: "cx-find-input", type: "text", spellcheck: false, placeholder: label, enterKeyHint: "search",
      value: !exactly && picked && !picked.includes("\n") && picked.length < 80 ? picked : query });
    input.setAttribute("aria-label", label);
    count.className = "cx-find-count";
    count.setAttribute("aria-live", "polite");
    let at = 0, ranges = [];

    /* A text in small letters, and where each of them begins and ends in it ("İ" becomes two). */
    function small(value) {
      const flat = value.toLowerCase();
      if (flat.length === value.length) return { flat, from: (i) => i, till: (i) => i + 1 };
      const starts = [], ends = [];
      let text = "", i = 0;
      for (const ch of value) {
        for (const c of ch.toLowerCase()) { text += c; for (let n = c.length; n; n -= 1) { starts.push(i); ends.push(i + ch.length); } }
        i += ch.length;
      }
      return { flat: text, from: (k) => starts[k], till: (k) => ends[k] };
    }

    /* Every match in what shows (case doesn't matter; a match may cross the parts a line is made of). */
    function look(go = false) {
      const where = root(), words = input.value.trim().toLowerCase();
      ranges = [];
      if (where && words) {
        const nodes = [], starts = [], parts = [], out = `[hidden], script, style${skip ? `, ${skip}` : ""}`;
        let text = "";
        const walker = document.createTreeWalker(where, NodeFilter.SHOW_TEXT, { acceptNode: (n) => {
          const inside = n.parentElement;
          return !inside || inside.closest(out) || !inside.getClientRects().length ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT;
        } });
        for (let n = walker.nextNode(); n; n = walker.nextNode()) { const p = small(n.nodeValue); nodes.push(n); starts.push(text.length); parts.push(p); text += p.flat; }
        const part = (i) => {  // the text node an index of `text` falls in
          let lo = 0, hi = nodes.length - 1;
          while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (starts[mid] <= i) lo = mid; else hi = mid - 1; }
          return lo;
        };
        const add = (i, length) => {
          const a = part(i), b = part(i + length - 1), range = new Range();
          range.setStart(nodes[a], parts[a].from(i - starts[a]));
          range.setEnd(nodes[b], parts[b].till(i + length - 1 - starts[b]));
          ranges.push(range);
        };
        for (let i = text.indexOf(words); i >= 0 && ranges.length < 5000; i = text.indexOf(words, i + words.length)) add(i, words.length);
        if (!ranges.length && /\s/.test(words)) {  // not together: each word by itself
          const each = new RegExp(words.split(/\s+/).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|"), "g");
          for (const m of text.matchAll(each)) {
            if (ranges.length >= 5000) break;
            add(m.index, m[0].length);
          }
        }
      }
      if (at >= ranges.length) at = Math.max(0, ranges.length - 1);
      paint(go);
    }

    function paint(go) {
      const now = ranges[at], words = input.value.trim();
      if (CAN_MARK) {
        CSS.highlights.set("cx-find", new Highlight(...ranges));
        if (now) CSS.highlights.set("cx-find-now", new Highlight(now)); else CSS.highlights.delete("cx-find-now");
      }
      count.textContent = !words ? "" : ranges.length ? `${at + 1} of ${ranges.length}` : "No results";
      node.classList.toggle("none", !!words && !ranges.length);
      if (go && now && window.CodohFold) window.CodohFold.reveal(now.startContainer);  // in a folded prompt
      if (go && now && now.startContainer.parentElement) now.startContainer.parentElement.scrollIntoView({ block: "center" });
    }

    const me = {
      query: () => input.value,
      step(by) { if (ranges.length) { at = (at + by + ranges.length) % ranges.length; paint(true); } },
      /* To the first match in a part of what shows (a message). */
      within(place) { const i = ranges.findIndex((r) => place.contains(r.startContainer)); if (i >= 0) { at = i; paint(true); } },
      again() { if (input.value.trim()) look(false); },  // what's there changed: at the same place
      place() {
        const there = host();
        if (!there) { me.close(); return; }
        const r = there.getBoundingClientRect();
        node.style.top = `${Math.max(8, r.top + 8)}px`;
        node.style.right = `${Math.max(8, window.innerWidth - r.right + 18)}px`;
      },
      close(back = true) {
        if (open !== me) return;
        open = null;
        removeEventListener("resize", me.place);
        if (CAN_MARK) { CSS.highlights.delete("cx-find"); CSS.highlights.delete("cx-find-now"); }
        node.remove();
        closed(back, input.value);
      },
    };
    node.append(input, count, button("Previous (Shift+Enter)", '<path d="m6 15 6-6 6 6"/>', () => me.step(-1)),
      button("Next (Enter)", '<path d="m6 9 6 6 6-6"/>', () => me.step(1)), button("Close (Esc)", '<path d="M6 6l12 12M18 6 6 18"/>', () => me.close()));
    input.addEventListener("input", () => { at = 0; look(true); });
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); me.step(e.shiftKey ? -1 : 1); }
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); me.close(); }
    });
    open = me;
    document.body.append(node);
    addEventListener("resize", me.place);
    me.place();
    input.focus();
    input.select();
    look(true);
    return me;
  }

  return { plain, score, mark, best, field, rows, named, box, typed, clear, bar };
})();
