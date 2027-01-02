/* Ctrl+K: one search over everything a window has, in both apps (ABDOH_EPIC_27.md, story 358).
   Loaded when it's first opened. Its styles are in shared.css; the class names begin with cx-
   because Codoh had it first, and people's own changes may use them.

   Palette.open({ placeholder, kinds: { chat: "Chat", ... }, order: ["chat", ...], icon, entries,
   later, last }): an entry is {kind, title, line, also, when, run, typed}. `also`: more words it's
   found by; `when`: newer ones first; `typed`: only shown once something is typed. `later(add)`
   brings more entries as they come; `last(text)` is the line that's always at the end;
   `search(typed, give)` looks elsewhere for what's typed and gives what it found, after the rest. */
"use strict";

const Palette = (() => {
  const make = (tag, cls, attrs = {}, ...inside) => {
    const node = document.createElement(tag);
    node.className = cls;
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    node.append(...inside);
    return node;
  };
  const LENS = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" width="18" height="18" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>';

  function open({ placeholder, kinds, order, icon, entries, later = null, last = null, search = null }) {
    const there = document.querySelector(".cx-palette-box");
    if (there) { there.focus(); return; }
    const box = make("input", "cx-palette-box", { type: "search", placeholder, "aria-label": "Search everything", spellcheck: "false", autocomplete: "off",
      role: "combobox", "aria-expanded": "true", "aria-controls": "cx-palette-list" });
    const list = make("div", "cx-palette-list", { role: "listbox", id: "cx-palette-list" });
    const head = make("div", "cx-palette-head");
    head.innerHTML = `<span class="cx-ico">${LENS}</span>`;
    head.append(box);
    const back = make("div", "cx-palette-back", {}, make("div", "cx-palette", { role: "dialog", "aria-label": "Search everything" }, head, list,
      make("div", "cx-palette-foot", {}, ...["↑↓ to choose", "Enter to open", "Esc to close"].map((t) => make("span", "", {}, t)))));
    const before = document.activeElement;
    const shut = () => { back.remove(); if (before && before.isConnected && before.focus) before.focus(); };
    back.addEventListener("mousedown", (e) => { if (e.target === back) shut(); });
    let all = [...entries], shown = [], at = 0, found = [], asked = "";

    const mark = () => list.querySelectorAll(".cx-palette-row").forEach((n, i) => {
      n.classList.toggle("on", i === at);
      n.setAttribute("aria-selected", String(i === at));
      if (i === at) { n.scrollIntoView({ block: "nearest" }); box.setAttribute("aria-activedescendant", n.id); }
    });
    const go = (i) => { const e = shown[i]; if (!e) return; back.remove(); e.run(); };
    function row(e, i) {
      const text = make("span", "cx-palette-text", {}, make("b", "", {}, e.title));
      if (e.line) text.append(make("small", "", {}, e.line));
      const node = make("button", "cx-palette-row", { type: "button", role: "option", id: `cx-palette-${i}`, tabindex: "-1" }, icon(e.kind, e), text,
        make("span", "cx-palette-kind", {}, kinds[e.kind] || ""));
      node.onmousemove = () => { if (at !== i) { at = i; mark(); } };
      node.onclick = () => go(i);
      return node;
    }
    const give = (more) => { if (back.isConnected) { found = more; draw(); } };
    function draw() {
      const typed = box.value.trim();
      const rank = (e) => order.indexOf(e.kind);
      shown = all.filter((e) => typed || !e.typed)
        .map((e) => ({ e, s: Math.max(Find.score(e.title, typed), e.also ? Math.min(30, Find.score(e.also, typed)) : 0) }))
        .filter((x) => x.s > 0)
        .sort((a, b) => b.s - a.s || rank(a.e) - rank(b.e) || (b.e.when || 0) - (a.e.when || 0))
        .slice(0, typed ? 40 : 14).map((x) => x.e);
      if (typed) shown.push(...found);
      if (last && typed) shown.push(last(typed));
      at = Math.min(at, Math.max(0, shown.length - 1));
      list.replaceChildren(...shown.map(row), ...(shown.length ? [] : [make("p", "cx-palette-empty", {}, "Nothing found.")]));
      mark();
    }
    box.addEventListener("input", () => {
      at = 0;
      const typed = box.value.trim(), other = typed !== asked;
      if (other) found = [];  // those were for what you typed before
      draw();
      if (!search || !other) return;
      asked = typed;
      search(typed, (more) => { if (typed === asked) give(more); });
    });
    box.addEventListener("keydown", (e) => {
      if (e.isComposing) return;
      const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
      if (step) { e.preventDefault(); at = Math.min(shown.length - 1, Math.max(0, at + step)); mark(); }
      else if (e.key === "Enter") { e.preventDefault(); go(at); }
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); shut(); }
    });
    document.body.append(back);
    draw();
    box.focus();
    if (later) later((more) => { if (back.isConnected && more.length) { all = [...all, ...more]; draw(); } });
  }
  return { open };
})();
