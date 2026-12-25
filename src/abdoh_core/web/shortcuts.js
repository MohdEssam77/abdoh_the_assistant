/* The list of every shortcut, and changing one by pressing it (ABDOH_EPIC_27.md, story 351), for
   both windows. Loaded when a list is first shown. What may be a shortcut, and whose keys are
   taken, Python knows (abdoh_core/shortcuts.py). */
"use strict";

const Shortcuts = (() => {
  const LONGEST = 15000;  // the hotkeys of Windows rest that long at most
  let stop = null;  // the field that's listening now

  const chips = (keys) => Keys.parts(keys).map((k) => el("kbd", {}, k));
  /* Ctrl+= is Ctrl++ without Shift: said once. */
  const told = (keys) => keys.filter((k) => !(k.endsWith("+=") && keys.includes(k.slice(0, -1) + "+")));

  /* Listens for the next keys: `got("ctrl+j")`, or `got("")` when it was Esc, nothing, or
     another window. The page and Windows' hotkeys rest meanwhile. */
  function press(show, got) {
    if (stop) stop("");
    const done = async (keys) => {
      window.removeEventListener("keydown", down, true);
      window.removeEventListener("keyup", up, true);
      window.removeEventListener("blur", away);
      clearTimeout(timer);
      stop = null;
      await call("shortcuts_rest", false);
      got(keys);
    };
    const held = (e) => [e.ctrlKey && "ctrl", e.altKey && "alt", e.shiftKey && "shift"].filter(Boolean).join("+");
    const down = (e) => {
      e.preventDefault();
      e.stopImmediatePropagation();
      if (e.repeat || e.isComposing) return;
      if (e.key === "Escape" && !held(e)) return done("");
      if (e.metaKey) return show("", "Windows keeps its key for itself.");
      const keys = Keys.pressed(e).pop();  // the key itself, not the sign it types with AltGr
      if (keys) done(keys); else show(held(e));
    };
    const up = (e) => { e.preventDefault(); e.stopImmediatePropagation(); show(held(e)); };
    const away = () => done("");
    const timer = setTimeout(away, LONGEST);
    window.addEventListener("keydown", down, true);
    window.addEventListener("keyup", up, true);
    window.addEventListener("blur", away);
    call("shortcuts_rest", true);
    stop = done;
  }

  /* The keys of one thing, with Change beside them. `keys()`: those it has; `set(keys, sure)`
     gives {ok}, {error} or {ask}; `usual()`: what it has by itself; `suggest`: keys to offer
     when it has none. */
  function field({ label, keys, set, usual, suggest = "" }) {
    const now = el("span", { class: "keys-now" }), said = el("small", { class: "keys-said", role: "status" });
    const buttons = el("span", { class: "keys-buttons" });
    const box = el("div", { class: "keys-field" }, el("div", { class: "keys-line" }, now, buttons), said);
    const button = (text, run, more = {}) => el("button", { class: "btn small", type: "button", onclick: run, ...more }, text);
    const say = (text, bad = false) => { said.textContent = text; said.classList.toggle("bad", bad); };

    function draw() {
      const all = told(keys());
      box.classList.remove("on");
      now.replaceChildren(...(all.length ? all.flatMap((k, i) => [i ? el("i", {}, "or") : "", el("span", { class: "keys" }, ...chips(k))]) : [el("i", {}, "No keys")]));
      const own = usual && String(usual()) !== String(keys());
      buttons.replaceChildren(
        ...(!all.length && suggest ? [button(`Use ${Keys.words(suggest)}`, () => save(suggest))] : []),
        button(all.length ? "Change" : "Set keys", listen, { "aria-label": `Change the keys: ${label}` }),
        ...(all.length ? [button("✕", () => save(""), { class: "btn small ghost keys-x", title: "No keys", "aria-label": `No keys: ${label}` })] : []),
        ...(own ? [button("↺", () => save(null), { class: "btn small ghost keys-x", title: "Back to the usual keys", "aria-label": `The usual keys: ${label}` })] : []));
    }

    function listen() {
      say("Press the new keys, or Esc to leave it.");
      box.classList.add("on");
      buttons.replaceChildren();
      const show = (held, why) => {
        now.replaceChildren(...(held ? chips(held) : []), el("i", {}, held ? "…" : "Press the keys…"));
        if (why) say(why, true);
      };
      show("");
      press(show, (pressed) => { say(""); draw(); if (pressed) save(pressed); else focus(); });
    }
    const focus = () => { const b = buttons.querySelector("button"); if (b) b.focus({ preventScroll: true }); };

    async function save(wanted, sure = false) {
      const got = await set(wanted, sure) || {};
      draw();
      if (got.ask) {
        say(got.ask);
        buttons.replaceChildren(button("Use it", () => save(wanted, true), { class: "btn small primary" }), button("Leave it", () => { say(""); draw(); focus(); }));
      } else say(got.error || "", !!got.error);
      focus();
    }

    box.redraw = () => { if (!box.classList.contains("on") && !said.textContent) draw(); };
    draw();
    return box;
  }

  /* One of the app's shortcuts. */
  const of = (id) => Keys.everywhere().find((s) => s.id === id) || Keys.list().find((s) => s.id === id) || { keys: [], usual: [] };
  function one(id) {
    return field({
      label: of(id).label, keys: () => of(id).keys, usual: of(id).usual.length || of(id).suggest ? () => of(id).usual : null, suggest: of(id).suggest,
      set: async (keys, sure) => {
        const got = await call("shortcut_set", id, keys, sure);
        if (got && got.ok) { Keys.wear(got); redraw(); }
        return got;
      },
    });
  }

  function redraw() {
    for (const box of document.querySelectorAll(".keys-field")) if (box.redraw) box.redraw();
  }

  /* All of them, in their groups, with a search on top. */
  function list() {
    const all = [...Keys.everywhere(), ...Keys.list()];
    const names = [...new Set(all.map((s) => s.group))].sort((a, b) => (a === "Settings") - (b === "Settings"));
    const groups = names.map((group) => el("div", { class: "keys-group" },
      el("div", { class: "keys-name", role: "heading", "aria-level": "4" }, group),
      ...all.filter((s) => s.group === group).map((s) => {
        const row = el("div", { class: "row" }, el("div", { class: "label" }, el("b", {}, s.label)),
          s.fixed ? el("div", { class: "keys-field" }, el("div", { class: "keys-line" }, ...s.keys.map((k) => el("span", { class: "keys" }, ...chips(k))))) : one(s.id));
        row.words = `${s.label} ${s.group}`;
        row.id = "";
        row.dataset.keys = s.id;
        return row;
      })));
    const none = el("p", { class: "keys-none", hidden: true }, "No shortcut like that.");
    const input = el("input", { class: "input keys-search", type: "search", placeholder: "Search the shortcuts", "aria-label": "Search the shortcuts" });
    input.addEventListener("input", () => {
      const typed = input.value.trim();
      let any = false;
      for (const group of groups) {
        let some = false;
        for (const row of group.querySelectorAll(".row")) {
          const keys = (of(row.dataset.keys) || { keys: [] }).keys.map(Keys.words).join(" ");
          row.hidden = !!typed && !Find.score(row.words, typed) && !Find.plain(keys).includes(Find.plain(typed));
          some = some || !row.hidden;
        }
        group.hidden = !some;
        any = any || some;
      }
      none.hidden = any;
    });
    return el("div", { class: "keys-list" }, input, ...groups, none);
  }

  return { list, one, field, press, redraw };
})();
