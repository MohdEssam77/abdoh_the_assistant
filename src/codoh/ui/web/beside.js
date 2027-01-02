/* Two chats side by side (ABDOH_EPIC_27.md, story 374). The second one is this same page again, in
   a frame that shows only that chat (?pane=): made when it's opened, gone when it's closed. The
   main one has the list, the side panel and the terminal; the frame asks for them here (inMain).
   Loaded with the first chat that's opened beside another. */
"use strict";

window.CodohBeside = (() => {
  const LEAST = 380, PANEL = 300;  // px a chat keeps, and the side panel at least
  const HALF = "abdoh.codoh.beside";  // how much of the room the second chat has
  const me = window.Codoh;
  const B = { id: "", last: "", box: null, frame: null, tabs: null, front: "main", one: false, wide: 0, part: Number(store(HALF)) || 0.5 };

  const host = () => $(".shell-main");
  const page = () => (B.frame && B.frame.contentWindow && B.frame.contentWindow.Codoh) || null;
  const main = () => me.known().chat;
  const id = () => (B.box ? (page() && page().known().chat) || B.id : "");
  const has = (chat) => Boolean(chat) && id() === chat;
  const front = () => (B.box && B.front === "beside" ? id() : "");
  const titleOf = (chat) => ((me.known().state.chats || []).find((c) => c.id === chat) || {}).title || "New chat";

  /* What's on screen, and which of them you use: [[ids], id]. */
  function shown(chat) {
    const at = front() || chat;
    return [(B.one ? [at] : [chat, id()]).filter(Boolean), at];
  }

  function address(chat) {
    const at = new URLSearchParams({ pane: chat, theme: App.wanted || "system" });
    if (new URLSearchParams(location.search).has("safe")) at.set("safe", "1");
    return `index.html?${at}`;
  }

  function open(chat) {
    if (!chat || chat === main()) return;
    if (!main()) { me.open(chat); return; }
    B.last = B.id = chat;
    if (B.box) {
      if (!page() || !page().known().state) B.frame.src = address(chat);  // it's still loading the last one
      else if (!has(chat)) page().show(chat);
      use("beside", true);
      return;
    }
    B.frame = el("iframe", { class: "cx-beside-frame", title: "The chat beside", src: address(chat) });
    const grip = Split.attach(el("div", { class: "cx-split cx-split-beside" }), {
      axis: "x", grows: -1, label: "Resize the two chats", min: LEAST, max: () => room().most,
      get: () => B.wide, set: widen,
      done: (px) => keepPart(px / room().all), reset: () => keepPart(0.5),
    });
    B.box = el("section", { class: "cx-beside", "aria-label": "The chat beside" }, grip, B.frame);
    B.tabs = el("div", { class: "cx-two-tabs", role: "tablist", "aria-label": "The two chats" });
    host().prepend(B.tabs);
    host().append(B.box);
    host().classList.add("two");
    B.front = "";
    use("beside");
    me.fit();
  }

  function close(focus = true) {
    if (!B.box) return;
    B.last = id() || B.last;
    if (page()) page().leave();
    B.box.remove();
    B.tabs.remove();
    Object.assign(B, { id: "", box: null, frame: null, tabs: null, front: "main", one: false });
    host().classList.remove("two", "one");
    delete host().dataset.front;
    me.fit();
    me.tellShown();
    me.drawList();
    if (focus) me.focus();
  }

  /* Ctrl+\: away with it, or back again. */
  function toggle() {
    if (B.box) { close(); return; }
    if (B.last && B.last !== main() && (me.known().state.chats || []).some((c) => c.id === B.last)) open(B.last);
    else toast("Ctrl+click a chat in the list to open it beside this one.");
  }

  /* ---------- how much room each has ---------- */

  /* `all`: for the two chats, without the list and what the side panel wants (less when it's tight). */
  function room() {
    const { side, panel } = me.sizes(), free = window.innerWidth - side;
    const all = free - (panel ? Math.max(PANEL, Math.min(panel, free - 2 * LEAST)) : 0);
    return { all, most: Math.max(LEAST, all - LEAST) };
  }

  function keepPart(part) {
    B.part = part;
    store(HALF, String(Math.round(part * 1000) / 1000));
    me.fit();
  }

  function widen(px) {
    B.wide = Math.round(px);
    host().style.setProperty("--cx-beside-w", `${B.wide}px`);
  }

  /* Called by the page before it gives its own parts their sizes. No room for two: one shows, and
     the tabs over it change which. */
  function fit() {
    if (!B.box) return;
    const { all, most } = room();
    const one = window.innerWidth <= 1100 || all < 2 * LEAST;
    widen(Split.clamp(all * B.part, LEAST, most));
    host().classList.toggle("one", one);
    if (one !== B.one) { B.one = one; me.tellShown(); }
    drawTabs();
  }

  function drawTabs() {
    if (!B.box) return;
    B.frame.title = titleOf(id());
    const tab = (which, chat) => el("button", { class: "cx-two-tab", type: "button", role: "tab", "aria-selected": String(B.front === which), onclick: () => use(which, true) }, titleOf(chat));
    B.tabs.replaceChildren(...(B.one ? [tab("main", main()), tab("beside", id()),
      B.front === "main" ? el("button", { class: "cx-icon-btn", type: "button", title: "Close the chat beside", "aria-label": "Close the chat beside", html: svg("x"), onclick: () => close() }) : null] : []));
  }

  /* ---------- the one you use ---------- */

  function use(which, focus = false) {
    if (!B.box) return;
    const other = which !== B.front;
    if (other) {
      B.front = which;
      host().dataset.front = which;
      drawTabs();
      me.tellShown();
    }
    if (focus) { if (which === "main") me.focus(); else if (page()) page().focus(); }
  }
  document.addEventListener("pointerdown", (e) => {
    if (B.box && e.target.closest && e.target.closest("#codoh") && !e.target.closest(".cx-side, .cx-split-side")) use("main");
  }, true);
  document.addEventListener("focusin", (e) => { if (B.box && e.target.closest(".cx-main")) use("main"); });

  /* The page where a chat opens: the one that has it, else the one you use. */
  function pageFor(chat) {
    if (!B.box) return me;
    if (chat && (chat === main() || has(chat))) use(has(chat) ? "beside" : "main", true);
    return (B.front === "beside" && page()) || me;
  }

  /* ---------- between the two pages ---------- */

  function chatsChanged(state) {
    if (page()) page().chatsChanged(state);
    drawTabs();
  }

  /* Something for the layout, the theme or the keys changed: over there too. */
  function event(what) {
    const shell = B.frame && B.frame.contentWindow.CodohShell;
    if (shell) shell.onEvent(what);
  }

  /* The chat beside asks for something only the main one has: it becomes the main one. A file of the
     same project opens at once, without that. */
  async function inMain(name, args) {
    const file = name === "openFilePreview" || name === "openPart" || name === "openWebPreview" || name === "showInTree";
    if (!(file && me.folder() && page().folder() === me.folder())) await swap();
    if (B.one || !file) use("main");
    me.parts[name](...args);
  }

  /* The two change places; the one you use stays the one you use. */
  async function swap() {
    const left = main(), right = id(), using = B.front;
    if (!B.box || !left || !right || !page()) return;
    await Promise.all([me.show(right), page().show(left)]);
    B.id = left;
    use(using === "main" ? "beside" : "main", true);
    me.drawList();
  }

  return { open, close, toggle, has, id, front, page, pageFor, shown, fit, use, chatsChanged, event, inMain, swap, on: () => Boolean(B.box) };
})();
