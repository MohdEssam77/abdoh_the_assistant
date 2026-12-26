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
     `words`: other names people use ({"Microphone": "mic headset"}). */
  const named = (n) => [...n.childNodes].filter((c) => c.nodeType === 3).map((c) => c.textContent).join("").trim() || n.textContent.trim();
  function rows(root, words = {}) {
    const seen = new Map();
    return [...root.querySelectorAll("h2, h3, b, .field > label, .row > label")].map((node) => {
      const title = named(node), box = node.closest(".card"), head = box && box.querySelector("h2, h3");
      const about = node.parentElement.querySelector(":scope > small") || (node === head && box.querySelector("small, .lead"));
      const line = [head && node !== head ? named(head) : "", about ? about.textContent.trim() : ""].filter(Boolean).join(" · ");
      const nth = seen.get(title) || 0;  // the same name can be there twice
      seen.set(title, nth + 1);
      return { title, line, words: words[title] || "", node, nth };
    }).filter((item) => item.title);
  }

  return { plain, score, mark, best, field, rows, named };
})();
