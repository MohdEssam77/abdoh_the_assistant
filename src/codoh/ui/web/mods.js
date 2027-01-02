/* The user's mods (ABDOH_EPIC_25.md, story 325): changes to Codoh's page made by asking an AI in
   Settings → Customize (codoh/mods.py). The mods that are on load last, each in a try/catch: one
   that throws, now or later in something it added, is turned off with a note. ?safe (Shift
   while Codoh opens, or the tray's "Open without mods") loads none.

   window.CodohMods: hide, rename, move, addMenuItem, addButton, on, chat, toast, call. A feature
   is a name from features.json ("box.effort", "item.fork"), a "#id", or any CSS selector. */
"use strict";

(() => {
  const params = new URLSearchParams(location.search);
  const M = {
    features: {},  // name -> {selector, about}
    calls: new Set(),
    loaded: [],  // {id, name}
    hidden: new Map(),  // selector -> the mod
    renames: [],  // {selector, text, mod}
    moves: [],  // {selector, before|after, mod}
    items: [],  // {menu, item, mod}
    buttons: [],  // {place, opts, mod, node}
    style: null,
    safe: params.has("safe"),
    folder: "",
    seen: "",  // the mods' ids, stamps and on/off when the page loaded
  };
  const DRAFT = "codoh.mods.draft";
  const REOPEN = "codoh.settings.reopen";
  const norm = (p) => String(p || "").replace(/[\\/]+$/, "").replace(/\\/g, "/").toLowerCase();
  const signature = (mods) => (mods || []).map((m) => `${m.id}:${m.stamp}:${m.on}`).join("|");

  function selectorOf(feature) {
    const name = String(feature || "").trim();
    if (!name) return "";
    if (M.features[name]) return M.features[name].selector;
    if (/^item\.[a-z0-9-]+$/.test(name)) return `[data-feature="${name}"]`;
    if (/^menu\.[a-z]+$/.test(name)) return `.cx-menu[data-menu="${name.slice(5)}"]`;
    return name;  // "#cx-send", ".cx-chip", ...
  }

  function broke(mod, error) {
    if (mod.off) return;
    mod.off = true;
    console.error(`Codoh mod "${mod.name}" broke:`, error);
    call("codoh_mod_set", mod.id, false);
    toast(`The mod “${mod.name}” broke and was turned off.`, true);
    for (const b of M.buttons.filter((x) => x.mod === mod)) if (b.node) b.node.remove();
    M.buttons = M.buttons.filter((x) => x.mod !== mod);
    M.items = M.items.filter((x) => x.mod !== mod);
    M.renames = M.renames.filter((x) => x.mod !== mod);
    M.moves = M.moves.filter((x) => x.mod !== mod);
    for (const [sel, m] of [...M.hidden]) if (m === mod) M.hidden.delete(sel);
    for (const link of document.querySelectorAll("link[data-mod]")) if (link.dataset.mod === mod.id) link.remove();
    writeStyle();
  }

  const guard = (mod, fn) => (...args) => {
    if (mod.off) return undefined;
    try { return fn(...args); } catch (error) { broke(mod, error); return undefined; }
  };

  function writeStyle() {
    if (!M.style) { M.style = el("style", { id: "codoh-mods-hide" }); document.head.append(M.style); }
    M.style.textContent = [...M.hidden.keys()].map((s) => `${s} { display: none !important; }`).join("\n");
  }

  /* Renames, moves and added buttons are put back after Codoh draws again. Each mod's part on
     its own: one with a bad selector is turned off, the others go on. */
  const each = (list, fn) => { for (const entry of list.slice()) { if (entry.mod.off) continue; try { fn(entry); } catch (error) { broke(entry.mod, error); } } };

  function rename(r) {
    for (const node of document.querySelectorAll(r.selector)) {
      const holder = node.querySelector(".cx-menu-text b") || [...node.childNodes].reverse().find((n) => n.nodeType === 3 && n.textContent.trim()) || node;
      if (holder.textContent !== r.text) holder.textContent = r.text;
    }
  }

  function move(m) {
    const node = document.querySelector(m.selector);
    const other = document.querySelector(m.before || m.after);
    if (!node || !other || node === other || node.contains(other)) return;
    if (m.before && node.nextElementSibling !== other) other.before(node);
    if (m.after && other.nextElementSibling !== node) other.after(node);
  }

  function button(b) {
    const host = document.querySelector(b.place === "top" ? ".cx-head" : ".cx-bar-left");
    if (!host || (b.node && host.contains(b.node))) return;
    const top = b.place === "top";
    b.node = el("button", { class: top ? "cx-chip quiet cx-mod-btn" : "cx-icon-btn cx-mod-btn", type: "button",
      title: b.opts.title || b.opts.label || "", "aria-label": b.opts.label || b.opts.title || "", onclick: guard(b.mod, () => b.opts.run && b.opts.run()) },
    b.opts.icon && PATHS[b.opts.icon] ? el("span", { style: "display:contents", html: svg(b.opts.icon) }) : null,
    top || !b.opts.icon ? String(b.opts.label || "") : "");
    const spacer = host.querySelector(":scope > .spacer");
    if (top && spacer) spacer.before(b.node); else host.append(b.node);
  }

  function menuItems(menu) {
    each(M.items.filter((x) => x.menu === menu.dataset.menu), (it) => {
      if (menu.querySelector(`[data-mod-item="${it.key}"]`)) return;
      menu.append(el("button", { class: "cx-menu-item cx-mod-item", type: "button", role: "menuitem", "data-mod-item": it.key,
        onclick: guard(it.mod, () => { menu.remove(); if (it.item.run) it.item.run(); }) },
      el("span", { class: "cx-ico", html: it.item.icon && PATHS[it.item.icon] ? svg(it.item.icon) : "" }),
      el("span", { class: "cx-menu-text" }, el("b", {}, String(it.item.label || "Mod")), it.item.line ? el("small", {}, String(it.item.line)) : null)));
    });
  }

  let pending = 0;
  function reapply() {
    pending = 0;
    each(M.renames, rename);
    each(M.moves, move);
    each(M.buttons, button);
    if (M.items.length) for (const menu of document.querySelectorAll(".cx-menu[role=menu][data-menu]")) menuItems(menu);
  }
  const ours = (n) => n.nodeType === 1 && n.classList && (n.classList.contains("cx-mod-btn") || n.classList.contains("cx-mod-item"));
  let watching = null;
  /* The page is watched only once a mod changes something on it. */
  function later() {
    if (!watching) {
      watching = new MutationObserver((records) => {
        if (records.every((r) => r.addedNodes.length && [...r.addedNodes].every(ours))) return;
        if (!pending) pending = requestAnimationFrame(reapply);
      });
      watching.observe(document.body, { childList: true, subtree: true });
    }
    if (!pending) pending = requestAnimationFrame(reapply);
  }

  function apiFor(mod) {
    let n = 0;
    return Object.freeze({
      hide: (feature) => { const s = selectorOf(feature); if (s) { M.hidden.set(s, mod); writeStyle(); } },
      rename: (feature, text) => { const s = selectorOf(feature); if (s) { M.renames.push({ selector: s, text: String(text), mod }); later(); } },
      move: (feature, where = {}) => {
        const s = selectorOf(feature);
        const before = where.before ? selectorOf(where.before) : "";
        const after = where.after ? selectorOf(where.after) : "";
        if (s && (before || after)) { M.moves.push({ selector: s, before, after, mod }); later(); }
      },
      addMenuItem: (menu, item = {}) => { M.items.push({ menu: String(menu || "").replace(/^menu\./, ""), item, mod, key: `${mod.id}-${n += 1}` }); later(); },
      addButton: (place, opts = {}) => { M.buttons.push({ place: place === "top" ? "top" : "box", opts, mod, node: null }); later(); },
      on: (event, fn) => window.addEventListener(`codoh:${event}`, guard(mod, (e) => fn(e.detail || {}))),
      chat: () => (window.Codoh && window.Codoh.chatId ? window.Codoh.chatId() : ""),
      toast: (text) => toast(String(text || "")),
      call: (name, ...args) => {
        if (!M.calls.has(name)) return Promise.reject(new Error(`A mod can't call ${name}.`));
        return call(name, ...args);
      },
    });
  }

  async function load() {
    const [list, features] = await Promise.all([call("codoh_mods"), fetch("features.json").then((r) => r.json()).catch(() => ({}))]);
    M.features = features || {};
    M.calls = new Set((list && list.calls) || []);
    M.folder = norm(list && list.folder);
    M.seen = signature(list && list.mods);
    reopen();
    if (M.safe || (list && list.demo)) return;
    for (const info of ((list && list.mods) || []).filter((m) => m.on)) {
      const mod = { id: info.id, name: info.name, off: false };
      if (info.css) document.head.append(el("link", { rel: "stylesheet", href: `mods/${encodeURIComponent(info.id)}/mod.css?v=${info.stamp}`, "data-mod": info.id }));
      if (info.js) {
        try {
          const file = await fetch(`mods/${encodeURIComponent(info.id)}/mod.js?v=${info.stamp}`);
          if (!file.ok) { console.error(`Codoh mod "${info.name}": its mod.js isn't there`); continue; }  // being written: it stays on
          const text = await file.text();
          new Function("CodohMods", `"use strict";\n${text}\n//# sourceURL=mod-${info.id}.js`)(apiFor(mod));
        } catch (error) { broke(mod, error); continue; }
      }
      M.loaded.push({ id: info.id, name: info.name });
    }
    later();
  }

  /* After a reload: Settings back on its tab, the message box as it was. */
  function reopen() {
    const tab = sessionStorage.getItem(REOPEN);
    if (tab) { sessionStorage.removeItem(REOPEN); if (window.openCodohSettings) window.openCodohSettings(tab); }
    const draft = sessionStorage.getItem(DRAFT);
    if (draft) {
      sessionStorage.removeItem(DRAFT);
      try { const d = JSON.parse(draft); if (d.text && window.Codoh && window.Codoh.draft) window.Codoh.draft(d.text, d.chat); } catch (_) { /* not ours */ }
    }
  }

  function reload() {
    if (UP) { UP.CodohModsLoader.reload(); return; }
    const text = window.Codoh && window.Codoh.typed ? window.Codoh.typed() : "";
    if (text.trim()) sessionStorage.setItem(DRAFT, JSON.stringify({ text, chat: window.Codoh.chatId() }));
    location.reload();
  }

  /* A Customize chat's reply changed a mod: the page loads again to show it (story 326). */
  window.addEventListener("codoh:reply-done", async (e) => {
    if (!M.folder || norm(e.detail && e.detail.folder) !== M.folder) return;
    const list = await call("codoh_mods");
    if (!list || signature(list.mods) === M.seen) return;
    toast("Your change is ready: Codoh is reloading.");
    setTimeout(reload, 900);
  });

  window.CodohModsLoader = { loaded: () => M.loaded.slice(), safe: () => M.safe, reload };
  /* After the page is up (Codoh draws first), so a slow mod never holds it, and once Codoh
     answers: asked before that, it said there are none. */
  const start = () => (App.api ? setTimeout(() => load().catch((e) => console.error("Codoh mods", e)), 0) : setTimeout(start, 50));
  if (document.readyState === "complete") start(); else window.addEventListener("load", start);
})();
