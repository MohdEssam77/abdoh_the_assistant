/* Your pages as cards on Home: a whole page, or one part of it. It's the page itself in small
   (PageView with `glance`), so a to-do is ticked here as it is there. Put there from My pages, in
   Customize → Cards, or by asking Abdoh.

   cards.js keeps them among its own, by these names: "page:<page>" or "page:<page>/<part>"; the
   option "size:<name>" says how tall one is (abdoh/pages/home.py has the same). The card of a page
   that's deleted or put away waits, out of sight, until the page is back. */
"use strict";

window.HomePages = (() => {
  const PLACE = "home.cards";
  const NAME = /^page:(p[a-z0-9]+)(?:\/([a-z0-9]+))?$/;
  const SIZES = [["short", "Short"], ["normal", "Normal"], ["tall", "Tall"], ["all", "All of it"]];
  const LOOK = 5 * 60 * 1000;  // ms until live parts are looked at again
  const DOTS = '<svg viewBox="0 0 24 24" fill="currentColor"><circle cx="5" cy="12" r="1.800"/><circle cx="12" cy="12" r="1.800"/><circle cx="19" cy="12" r="1.800"/></svg>';
  const there = new Map();  // name -> {name, page, part, node, view, stale, gone, said, title, ...}
  const P = (what, ...args) => call("pages", what, ...args);
  const here = () => App.current === "home" && !document.hidden;

  const is = (name) => NAME.test(name);
  const nameOf = (page, part = "") => `page:${page}${part ? `/${part}` : ""}`;
  const size = (name) => Arrange.option(PLACE, `size:${name}`, "normal");
  const gone = (name) => Boolean(there.get(name) && there.get(name).gone);
  const usual = (name) => (there.get(name) || {}).said || (known.find((c) => c.name === name) || {}).label || "Your page";

  /* ---------- one card ---------- */

  function make(name) {
    const [, page, part = ""] = NAME.exec(name);
    const one = { name, page, part, view: null, stale: true, gone: false, said: "", ready: null };
    one.face = el("span", { class: "card-face", "aria-hidden": "true" });
    one.title = el("button", { class: "card-open", type: "button", title: "Open the page", onclick: () => open(one) }, usual(name));
    one.tools = el("span", { class: "card-tools" });
    one.body = el("div", { class: "card-body" });
    one.node = el("section", { class: "home-card is-page", "data-card": name },
      el("header", {}, one.face, el("h3", {}, one.title), one.tools, el("button", { class: "icon-btn card-dots", type: "button", title: "More", "aria-label": "More", html: DOTS, onclick: (e) => menu(one, e.currentTarget) })), one.body);
    dress(one);
    if (!part) $$(`.chat-home[data-page="${page}"]`).forEach((n) => n.remove());  // the conversation offered it
    return one;
  }
  function dress(one) {
    const label = Arrange.label(PLACE, one.name, usual(one.name));
    if (one.title.textContent !== label) one.title.textContent = label;
    one.node.setAttribute("aria-label", label);
    one.node.dataset.size = size(one.name);
  }
  const open = (one, part = one.part) => window.MyPages.open(one.page, one.node, part);

  function drawn(one, page, block, tools) {
    if (page.put_away) { lost(one); return; }
    one.said = one.part ? (block && (block.title || PageParts.KINDS[block.type].label)) || page.title : page.title;
    one.face.textContent = (block && block.icon) || page.icon || [...page.title][0] || "";
    one.node.style.cssText = PageKit.paint((block && block.colour) || page.colour);
    one.parts = page.blocks.filter((b) => !["heading", "line"].includes(b.type)).map((b) => ({ id: b.id, icon: PageParts.KINDS[b.type].icon, label: b.title || PageParts.KINDS[b.type].label }));
    one.tools.replaceChildren(...[tools].flat(3).filter(Boolean));
    dress(one);
  }
  /* The page isn't there: neither is its card, until it's back. */
  function lost(one) {
    if (one.gone) return;
    one.gone = true;
    setTimeout(window.Cards.draw);  // (not in the middle of drawing it)
  }

  /* What's on it, as it is now. Only while Home is there to be seen: sizes are measured. */
  function fill(one) {
    if (App.current !== "home" || !one.stale || one.ready) return;
    one.stale = false;
    one.ready = work(one).catch(() => {
      if (one.view) one.view.close();
      one.view = null;
      one.stale = true;
      one.body.replaceChildren(el("p", { class: "card-none" }, "This didn't load. ", el("button", { class: "link-btn", type: "button", onclick: () => fill(one) }, "Again")));
    }).finally(() => { one.ready = null; if (one.stale && one.view && there.get(one.name) === one) fill(one); });  // it changed meanwhile
  }
  async function work(one) {
    await window.MyPages.kit();
    if (there.get(one.name) !== one) return;
    if (!one.view) {
      one.body.replaceChildren();
      one.view = PageView.open({ host: one.body, call: P, toast, link: (url) => call("open_link", url), undo: window.MyPages.undoNote, goTo: window.MyPages.goTo, pick: () => call("pages_pick_picture"), back() {}, talk() {}, more: () => [],
        glance: { only: one.part, drawn: (page, block, tools) => drawn(one, page, block, tools), gone: () => lost(one), open: (part) => open(one, part), off: () => put(one.name), whole: () => swap(one, nameOf(one.page)) } });
    }
    if (one.view.id()) await one.view.reload();
    else if ((await one.view.show(one.page)) === false && !one.gone) throw new Error("no answer");
  }
  function drop(one) {
    there.delete(one.name);
    if (one.view) one.view.close();
    one.node.remove();
  }

  /* ---------- all of them ---------- */

  /* The card of this name for the page, and the ones that aren't on Home anymore go (cards.js). */
  function card(name) {
    let one = there.get(name);
    if (!one) { there.set(name, (one = make(name))); looked = 0; clearTimeout(timer); timer = setTimeout(look, 50, true); }
    dress(one);
    return one.node;
  }
  function only(names) { for (const one of [...there.values()]) if (!names.includes(one.name)) drop(one); }
  const all = () => { for (const one of there.values()) fill(one); };

  /* Home is opened, or the pages changed: one that was gone may be back. */
  function show() {
    for (const one of there.values()) { one.stale = true; if (one.gone) again(one); else fill(one); }
    look();
  }
  async function again(one) {
    const got = await P("get", one.page);
    if (!got || !got.ok || got.page.put_away || !one.gone || there.get(one.name) !== one) return;
    one.gone = false;
    one.stale = true;
    window.Cards.draw();
  }

  /* Live parts are brought up to date while you look at Home, now and then (Abdoh knows which ones
     are old enough). It's still starting: once more in a moment. */
  let looked = 0, tries = 0, timer = 0;
  async function look(anyway = false) {
    if (!here() || (anyway !== true && Date.now() - looked < LOOK)) return;
    const cards = [...there.values()].filter((one) => !one.gone).map((one) => [one.page, one.part]);
    if (!cards.length) return;
    looked = Date.now();
    clearTimeout(timer);
    const got = await P("glance", cards);
    if (got && got.ok && got.ready) tries = 0;
    else if (tries < 30) { tries += 1; clearTimeout(timer); timer = setTimeout(look, 4000, true); }
  }
  addEventListener("focus", look);
  document.addEventListener("visibilitychange", look);
  $("#page-home").addEventListener("pointermove", look, { passive: true });

  function event(kind, value) {
    if (!["page_changed", "page_busy", "pages_changed"].includes(kind)) return;
    if (kind === "pages_changed") { forget(); if (App.current === "home") show(); return; }
    for (const one of there.values()) {
      if (one.page !== value.id) continue;
      if (one.gone) { if (kind === "page_changed" && App.current === "home") again(one); } else if (App.current === "home" && one.view && one.view.id()) one.view.event(kind, value);
      else { one.stale = true; fill(one); }
    }
  }

  /* ---------- what you do with one ---------- */

  /* On Home, or off it again: a page, or a part of it. */
  function put(name, label = Arrange.label(PLACE, name, usual(name))) {
    const was = Arrange.value(PLACE), on = has(name), one = there.get(name);
    if (one) one.gone = false;  // (it's back since Home was drawn)
    window.Cards.toggle(name);
    window.MyPages.undoNote(on ? `“${label}” is off Home.` : `“${label}” is on Home.`, () => { Arrange.set(PLACE, { zones: was.zones, options: was.options }); window.Cards.draw(); });
  }
  const has = (name) => ((Arrange.value(PLACE).zones || {}).shown || []).includes(name);
  function swap(one, name) {
    const { [`size:${one.name}`]: tall, ...options } = Arrange.value(PLACE).options || {};
    Arrange.set(PLACE, { options: tall ? { ...options, [`size:${name}`]: tall } : options });
    const shown = window.Cards.shown();
    window.Cards.keep([...new Set(shown.map((n) => (n === one.name ? name : n)))]);
  }
  function resize(one, to) {
    Arrange.setOption(PLACE, `size:${one.name}`, to === "normal" ? undefined : to);
    dress(one);
  }
  async function menu(one, anchor) {
    try { await window.MyPages.kit(); } catch { toast("That didn't load. Try again.", "bad"); return; }
    const parts = (one.parts || []).filter((p) => p.id !== one.part);
    PageKit.menu(anchor, [
      { icon: "next", label: "Open the page", run: () => open(one) },
      { icon: "sort", label: "How tall", more: () => SIZES.map(([to, label]) => ({ label, on: size(one.name) === to, run: () => resize(one, to) })) },
      parts.length ? { icon: "app", label: one.part ? "Show another part" : "Show only one part", more: () => parts.map((p) => ({ icon: p.icon, label: p.label, run: () => swap(one, nameOf(one.page, p.id)) })) } : undefined,
      one.part ? { icon: "note", label: "Show the whole page", run: () => swap(one, nameOf(one.page)) } : undefined,
      null, { icon: "x", label: "Take it off Home", run: () => put(one.name) }].filter((l) => l !== undefined), { label: one.title.textContent });
  }

  /* ---------- Customize → Cards: your pages to choose from ---------- */

  let known = [], asked = false;
  const forget = () => { asked = false; };
  async function ask() {
    asked = true;
    const cards = await window.MyPages.list();
    known = cards.filter((c) => !c.put_away).map((c) => ({ name: nameOf(c.id), label: c.title, icon: c.icon || [...c.title][0] || "", colour: c.colour }));
    window.Studio.redraw();
  }
  function choices() {
    if (!asked) ask();
    const parts = [...there.values()].filter((one) => !one.gone && !known.some((c) => c.name === one.name)).map((one) => ({ name: one.name, label: one.title.textContent, icon: one.face.textContent }));
    return [...known, ...parts];
  }

  return { is, card, only, all, show, event, gone, usual, has, put, nameOf, choices };
})();
