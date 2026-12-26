/* Every keyboard shortcut of a window in one table (ABDOH_EPIC_27.md). A shortcut is
   {id, group, label, keys, when, run}: `keys` like "ctrl+shift+e" (or several), `when()` says
   whether it means something now, `run(event)` does it, and gives false when it was nothing to do
   (the key then goes on to the page). `soft`: the page gets the key as well.
   One listener for all: the keys pressed are looked up, however many shortcuts there are. */
"use strict";

const Keys = (() => {
  const all = new Map();  // id -> shortcut
  let by = new Map();  // keys -> its shortcuts, in the order they were added

  const NAMED = { " ": "space", Escape: "esc", ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right" };
  const CODES = { Backquote: "`", Backslash: "\\", NumpadAdd: "+", NumpadSubtract: "-", Equal: "=" };

  /* What was pressed, as it may be written: by what the key types here, then by where it is (a
     letter on an Arabic keyboard, ` on a German one). */
  function pressed(e) {
    const ctrl = e.ctrlKey || e.metaKey ? "ctrl+" : "", alt = e.altKey ? "alt+" : "", shift = e.shiftKey ? "shift+" : "";
    const key = String(e.key || ""), code = String(e.code || ""), found = [];
    const add = (name, shifted = shift) => { const keys = ctrl + alt + shifted + name; if (name && !found.includes(keys)) found.push(keys); };
    if (/^[a-z0-9]$/i.test(key)) add(key.toLowerCase());
    else if (key.length === 1 && key !== " ") add(key, "");  // a sign: whether it takes Shift depends on the keyboard
    else if (!["Control", "Shift", "Alt", "AltGraph", "Meta", "Dead", "Unidentified", "Process"].includes(key)) add(NAMED[key] || key.toLowerCase());
    if (CODES[code]) add(CODES[code]);
    else if (/^Key[A-Z]$/.test(code) && !/^[a-z]$/i.test(key)) add(code[3].toLowerCase());
    else if (/^Digit\d$/.test(code)) add(code[5]);
    return found;
  }

  let mine = {}, hotkeys = [];  // yours (wear), and the ones that work in every app
  function sort() {
    by = new Map();
    for (const s of all.values()) s.keys = s.fixed || typeof mine[s.id] !== "string" ? s.usual : [mine[s.id]].filter(Boolean);
    for (const s of all.values()) for (const k of s.keys) { if (!by.has(k)) by.set(k, []); by.get(k).push(s); }
  }

  function add(...shortcuts) {
    for (const s of shortcuts) all.set(s.id, { ...s, usual: [].concat(s.keys || []) });
    sort();
  }

  /* Yours: {own: {id: keys, "" for none}, everywhere: [the ones that work in every app]}, from
     abdoh_core/shortcuts.py. */
  function wear(view) {
    if (!view || !view.own) return;
    mine = view.own;
    hotkeys = view.everywhere || [];
    sort();
  }

  /* Two pages in one window (Codoh's chats side by side): `elsewhere(shortcut)` gives true when the
     other page did it, false when there was nothing to do there, undefined when it's this page's. */
  let elsewhere = null;
  const does = (s, e) => !(s.when && !s.when(e)) && s.run(e) !== false;
  const run = (id, e = {}) => { const s = all.get(id); return Boolean(s) && does(s, e); };

  function onKey(e) {
    if (e.isComposing) return;
    for (const keys of pressed(e)) {
      for (const s of by.get(keys) || []) {
        const there = elsewhere ? elsewhere(s) : undefined;
        if (!(there === undefined ? does(s, e) : there)) continue;
        if (!s.soft) e.preventDefault();
        return;
      }
    }
  }
  if (typeof document !== "undefined") document.addEventListener("keydown", onKey);

  /* "ctrl+shift+e" as it's written on the keys. */
  const WORDS = { ctrl: "Ctrl", alt: "Alt", shift: "Shift", win: "Win", esc: "Esc", space: "Space", up: "↑", down: "↓", left: "←", right: "→", "-": "−" };
  const parts = (keys) => String(keys || "").replace(/\+\+$/, "+plus").split("+").filter(Boolean)
    .map((k) => (k === "plus" ? "+" : WORDS[k] || k[0].toUpperCase() + k.slice(1)));
  const words = (keys) => parts(keys).join("+");

  return { add, wear, run, share: (other) => { elsewhere = other; }, pressed, onKey, parts, words, list: () => [...all.values()], everywhere: () => hotkeys, of: (id) => (all.get(id) || { keys: [] }).keys };
})();
