/* Words inside every chat's messages (ABDOH_EPIC_27.md), as you type: this computer and the linked
   ones are asked at the same time, and each answer shows when it's there, so one that's slow
   never holds up the rest. Codoh's window and the phone share it.

   `ask(typed, before, machine)`: one computer's answer (codoh/engine/search.py), "" is this one;
   `machines()`: the linked ones that can be asked; `show()`: something changed. */
"use strict";

const CodohChatSearch = (() => {
  const LEAST = 3;  // letters: with fewer there's something in every chat
  const WAIT = 200;

  function make({ ask, machines, show }) {
    const me = { typed: "", chats: [], busy: false };
    let run = 0, timer = 0, older = new Map();

    async function look(places) {
      const mine = ++run, typed = me.typed;
      const more = places.size > 0;  // "Search older ones": below what's there
      let fresh = !more, waits = 0;
      const all = more ? [...places] : [["", 0], ...machines().map((id) => [id, 0])];
      older = new Map();
      me.busy = true;
      await Promise.all(all.map(async ([machine, before]) => {
        waits += 1;
        let got = null;
        try { got = await ask(typed, before, machine); } catch (e) { /* that one can't be reached */ }
        waits -= 1;
        if (mine !== run) return;  // you typed on
        if (fresh) { me.chats = []; fresh = false; }
        if (got && got.ok) {
          me.chats = [...me.chats, ...got.chats].sort((a, b) => b.updated - a.updated);
          if (got.older) older.set(machine, got.older);
        }
        me.busy = waits > 0;
        show();
      }));
    }

    me.type = (text) => {
      const typed = String(text || "").trim();
      if (typed === me.typed) return;
      me.typed = typed;
      clearTimeout(timer);
      run += 1;
      if (typed.length < LEAST) { me.chats = []; older = new Map(); me.busy = false; show(); return; }
      me.busy = true;
      timer = setTimeout(() => look(new Map()), WAIT);
    };
    me.on = () => me.typed.length >= LEAST;
    me.older = () => older.size > 0;
    me.more = () => look(older);
    return me;
  }

  return { make, LEAST };
})();

if (typeof window !== "undefined") window.CodohChatSearch = CodohChatSearch;
if (typeof module !== "undefined") module.exports = CodohChatSearch;
