/* Customizing in place, the same in Abdoh's and Codoh's window. The page stays as it is and
   everything you can change gets a dashed line around it: drag it where you want it, hide it with
   its eye (it stays, faded, until you're done), click a name to give it your own. Undo, Reset and
   Done are in the bar under the page, with what each app has of its own (`tools`).

   The lines are in a layer over the page, so nothing on it is changed or can be pressed by
   mistake. The app says what there is (`groups`), and draws a place again when it changed
   (`redraw`); all of it is kept by arrange.js. Loaded when Customize is first opened.

   A group: {place, items: [{name, label, node, title, usual, fixed, still, open, icon}],
     names: all there are, in the usual order (those that aren't on the page keep their place),
     hide, least, newLast: as in arrange.js; cls: on other colours ("on-frame", "on-dark"), or its buttons "inside"; pad: px around;
     zones: [{id, names, menu, rect()}]: parts to move between; `menu`: where hiding moves to;
     tray: {anchor, label}: what's in the menu, shown over `anchor` to be dragged out;
     order(): the names as they are, store(names, the one moved), remove(name) (takes: what its button says), rename(name, text): its own ways}
   An item: own: {away, title, toggle()}: its eye does something of its own; more: [{id, title,
   on, html, run()}]: further buttons on it (what they do can be undone when it's a change());
   title: the element or text with its name, `usual`: that name if you give none; fixed:
   can't be hidden; still: can't be moved; open(): what a click does; fold(): a click beside its
   name; only: just a name; fresh: an empty one, that asks for its words; long: so many letters. */
"use strict";

window.InPlace = (() => {
  const STILL = 5;  // px the mouse moves before it's a drag
  const LIFTED = 170;  // px: what's higher is made smaller while you drag it
  let S = null;  // what's going on, while it's on

  const LINE = (d) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
  const ICONS = {
    pen: LINE('<path d="M4 20l1-4.500L16.500 4a2.100 2.100 0 0 1 3 0l.5.5a2.100 2.100 0 0 1 0 3L8.500 19z"/><path d="M14.500 6l3.500 3.500"/>'),
    out: LINE('<path d="M6 6l12 12M18 6 6 18"/>'),
  };
  const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  const key = (group, item) => `${group.place}|${item.only ? "title|" : ""}${item.name}`;

  /* ---------- names ---------- */

  /* The words of a title: its own text, without the icon or the count beside it. */
  function words(node) {
    if (!node || node.nodeType === 3) return node;
    const walk = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
    while (walk.nextNode()) if (walk.currentNode.data.trim()) return walk.currentNode;
    return null;
  }
  function boxOf(node) {
    if (node.nodeType !== 3) return node.getBoundingClientRect();
    const range = document.createRange();
    range.selectNodeContents(node);
    return range.getBoundingClientRect();
  }

  /* ---------- what there is ---------- */

  const away = (group, item) => (group.zones ? (group.zones.find((z) => z.id === item.zone) || {}).menu : group.hide && Arrange.hidden(group.place).has(item.name));

  function orderOf(group) {
    if (group.order) return group.order();
    if (group.zones) return Object.values(zonesOf(group)).flat();
    return Arrange.arranged(Arrange.value(group.place).order, group.names || group.items.map((i) => i.name), group.newLast);
  }
  const zonesOf = (group) => Arrange.zones(group.place, Object.fromEntries(group.zones.map((z) => [z.id, z.names])));

  /* A frame for each thing that's on the page now. They're kept while the page draws itself
     again, so the one you're on stays yours. */
  function collect() {
    S.dirty = false;
    S.groups = S.opts.groups().filter(Boolean);
    const seen = new Set(), frames = [];
    for (const group of S.groups) {
      if (group.zones) {
        const at = zonesOf(group);
        for (const item of group.items) item.zone = Object.keys(at).find((z) => at[z].includes(item.name));
        drawTray(group, at);
      }
      for (const item of group.items) {
        if (!item.node || !item.node.isConnected || !item.node.getClientRects().length) continue;
        const id = key(group, item);
        if (seen.has(id)) continue;
        seen.add(id);
        const frame = S.frames.get(id) || makeFrame(id);
        dress(frame, group, item);
        frames.push(frame);
      }
    }
    for (const [id, frame] of S.frames) if (!seen.has(id) && !(S.drag && S.drag.frame === frame)) { frame.remove(); S.frames.delete(id); }
    for (const frame of frames) {
      const nested = frames.some((other) => other !== frame && other.item.node.contains(frame.item.node));
      frame.classList.toggle("within", nested || /\bwithin\b/.test(frame.group.cls || ""));
    }
    const held = document.activeElement;
    frames.forEach((frame, i) => { if (S.layer.children[i] !== frame) S.layer.insertBefore(frame, S.layer.children[i] || null); });
    if (held && held !== document.activeElement && held.isConnected) held.focus({ preventScroll: true });
    if (!S.watched) { S.watched = true; watch(); }
  }

  function makeFrame(id) {
    const frame = el("div", { class: "ip-frame", tabindex: "0", role: "group", "aria-roledescription": "can be changed" });
    frame.tools = el("span", { class: "ip-tools" });
    frame.append(frame.tools);
    frame.addEventListener("pointerdown", (e) => press(e, frame));
    frame.addEventListener("keydown", (e) => keys(e, frame));
    frame.addEventListener("dblclick", () => { if (frame.item.title) rename(frame); });
    S.frames.set(id, frame);
    return frame;
  }

  function dress(frame, group, item) {
    const hidden = Boolean(item.own ? item.own.away : away(group, item));
    Object.assign(frame, { group, item, away: hidden, clip: clipsOf(item.node) });
    const canHide = Boolean(!item.fixed && !item.only && (item.own || group.hide || group.remove || group.zones));
    const last = !hidden && group.least && group.items.filter((i) => !away(group, i)).length <= group.least;
    const now = [hidden, canHide, last, Boolean(item.title), item.label, group.cls, item.only, item.still, item.own && item.own.title, ...(item.more || []).map((m) => m.title)].join("|");
    if (frame.dataset.now === now) return;
    frame.dataset.now = now;
    frame.at = "";  // its classes are new: place() adds small, low and gone again
    frame.className = `ip-frame${group.cls ? ` ${group.cls}` : ""}${hidden ? " away" : ""}${item.only ? " only" : ""}${item.still ? " still" : ""}`;
    frame.dataset.place = group.place;
    frame.dataset.name = item.name;
    const can = [item.still ? "" : "the arrows move it", canHide ? `Delete: ${item.own ? item.own.title.toLowerCase() : group.remove ? "takes it away" : hidden ? "shows it" : "hides it"}` : "", item.title ? "F2 renames it" : ""].filter(Boolean).join(", ");
    frame.setAttribute("aria-label", `${item.label}${hidden ? ", hidden" : ""}${can ? `: ${can}` : ""}`);
    const tool = (what, title, html, run, off = false) => el("button", { type: "button", tabindex: "-1", "data-do": what, title, "aria-label": `${title}: ${item.label}`, disabled: off, html, onclick: (e) => { e.stopPropagation(); run(); } });
    frame.tools.replaceChildren(...[
      item.title ? tool("rename", "Give it your own name", ICONS.pen, () => rename(frame)) : null,
      ...(item.more || []).map((m) => { const b = tool(m.id, m.title, m.html, () => redraw([group.place], m.run)); b.setAttribute("aria-pressed", String(Boolean(m.on))); return b; }),
      item.own ? tool("eye", item.own.title, Arrange.icon(hidden ? "off" : "eye"), () => toggle(frame))
        : canHide ? tool("eye", last ? "One always stays" : group.remove ? group.takes || "Take it away" : hidden ? "Show it" : group.zones ? "Hide it in the ⋯ menu" : "Hide it",
        group.remove ? ICONS.out : Arrange.icon(hidden ? "off" : "eye"), () => toggle(frame), last) : null,
    ].filter(Boolean));
    frame.classList.toggle("bare", !frame.tools.children.length);
  }

  /* What's in the ⋯ menu, as things to drag onto the bar. */
  function drawTray(group, at) {
    if (!group.tray) return;
    const menu = group.zones.find((z) => z.menu);
    const names = at[menu.id].join("|");
    if (!S.tray) { S.tray = el("div", { class: "ip-tray" }); S.layer.parentElement.insertBefore(S.tray, S.layer); }
    S.tray.group = group;
    if (S.tray.dataset.names !== names) {
      S.tray.dataset.names = names;
      S.tray.replaceChildren(el("b", {}, group.tray.label), el("div", {}, at[menu.id].map((name) => {
        const item = group.items.find((i) => i.name === name);
        return el("span", { class: "ip-chip", "data-name": name }, item && item.icon ? el("i", { html: item.icon }) : null, item ? item.label : name);
      })));
    }
    for (const item of group.items) if (at[menu.id].includes(item.name)) item.node = S.tray.querySelector(`[data-name="${item.name}"]`);
    menu.rect = () => S.tray.getBoundingClientRect();
    placeTray();
  }
  function placeTray() {
    const anchor = S.tray && S.tray.group.tray.anchor;
    const there = Boolean(anchor && anchor.isConnected && S.groups.includes(S.tray.group));
    if (!S.tray) return;
    S.tray.hidden = !there;
    if (!there) return;
    const r = anchor.getBoundingClientRect();
    Object.assign(S.tray.style, { left: `${r.left}px`, width: `${r.width}px`, bottom: `${innerHeight - r.top + 12}px` });
  }

  /* ---------- the lines, where the things are ---------- */

  function clipsOf(node) {
    const found = [];
    for (let n = node.parentElement; n && n !== document.body; n = n.parentElement) {
      if (/auto|scroll|hidden|clip/.test(getComputedStyle(n).overflow)) found.push(n);
    }
    return found;
  }

  function place(frame) {
    const { item, clip } = frame;
    if (!item.node.isConnected) { S.dirty = true; return; }
    const r = item.only ? boxOf(words(item.node) || item.node) : item.node.getBoundingClientRect();
    const small = r.height < 56;
    const pad = item.pad !== undefined ? item.pad : frame.group.pad !== undefined ? frame.group.pad : item.only ? 7 : small ? 3 : 4;
    const box = { left: r.left - pad, top: r.top - pad, right: r.right + pad, bottom: r.bottom + pad };
    let cut = [-60, -60, -60, -60];
    if (!(S.drag && S.drag.frame === frame && S.drag.on)) {
      for (const n of clip) {
        const c = n.getBoundingClientRect();
        cut = [Math.max(cut[0], c.top - box.top - 2), Math.max(cut[1], box.right - c.right - 2), Math.max(cut[2], box.bottom - c.bottom - 2), Math.max(cut[3], c.left - box.left - 2)];
      }
    }
    const w = box.right - box.left, h = box.bottom - box.top;
    const t = S.over, under = t && !S.tray.contains(item.node) && box.left < t.right && box.right > t.left && box.top < t.bottom && box.bottom > t.top;
    const gone = under || !r.width || !r.height || cut[0] + cut[2] >= h - 4 || cut[1] + cut[3] >= w - 4;
    const now = `${box.left.toFixed(1)} ${box.top.toFixed(1)} ${w.toFixed(1)} ${h.toFixed(1)} ${gone} ${cut.map(Math.round)}`;
    if (frame.at === now) return;
    frame.at = now;
    frame.classList.toggle("small", small);
    frame.classList.toggle("gone", gone);  // scrolled out of sight: the keyboard still gets there
    frame.classList.toggle("low", box.top < 26);
    Object.assign(frame.style, { left: `${box.left}px`, top: `${box.top}px`, width: `${w}px`, height: `${h}px`,
      // (only a side that's really cut: the buttons stand out a little)
      clipPath: cut.some((c) => c > 0) ? `inset(${cut.map((c) => `${c > 0 ? c : -60}px`).join(" ")})` : "" });
    if (frame.classList.contains("inside") && !small && cut[0] > 0) {
      frame.tools.style.top = `${Math.min(cut[0] + 6, Math.max(5, h - 34))}px`;
    } else if (frame.tools.style.top) {
      frame.tools.style.top = "";
    }
    if (!frame.round) frame.round = parseFloat(getComputedStyle(item.node).borderTopLeftRadius) || 8;
    frame.style.borderRadius = `${Math.min(frame.round + pad, 26)}px`;
  }

  function tick() {
    if (!S) return;
    if (S.dirty && !S.drag) collect();
    placeTray();
    S.over = S.tray && !S.tray.hidden ? S.tray.getBoundingClientRect() : null;
    for (const frame of S.frames.values()) place(frame);
    S.frame = requestAnimationFrame(tick);
  }

  /* The page drew something again: the frames look for their things. */
  function watch() {
    S.watcher = new MutationObserver((list) => { if (list.some((m) => !S.root.contains(m.target))) S.dirty = true; });
    S.watcher.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["class", "hidden", "data-away", "open"] });
  }

  /* ---------- changes, and back ---------- */

  function did(undo) { S.undos.push(undo); draw(); }

  /* A change to some places of the layout, as one step to undo. */
  function change(places, how) {
    const were = places.map((p) => [p, Arrange.value(p)]);
    how();
    if (were.every(([p, was]) => JSON.stringify(was) === JSON.stringify(Arrange.value(p)))) return;
    did(() => { were.forEach(([p, was]) => Arrange.put(p, was)); });
  }

  /* `how` changes something: the page is drawn again and what moved slides to its new place. */
  async function redraw(places, how) {
    const was = new Map([...S.frames].map(([id, f]) => [id, f.item.node.getBoundingClientRect()]));
    const tops = new Map([...S.frames.values()].flatMap((f) => f.clip).map((n) => [n, n.scrollTop]));
    how();
    const mine = S;
    await S.opts.redraw(places);
    if (S !== mine) return;
    for (const [n, top] of tops) if (n.isConnected && n.scrollTop !== top) n.scrollTop = top;
    collect();
    draw();
    if (calm()) return;
    for (const [id, frame] of S.frames) {
      const a = was.get(id), node = frame.item.node, b = node.getBoundingClientRect();
      if (!a || !b.width || (Math.abs(a.left - b.left) < 1 && Math.abs(a.top - b.top) < 1)) continue;
      const by = node.currentCSSZoom || 1;
      node.animate([{ transform: `translate(${(a.left - b.left) / by}px, ${(a.top - b.top) / by}px)` }, { transform: "none" }], { duration: 190, easing: "cubic-bezier(0.2, 0.8, 0.2, 1)" });
    }
  }

  const say = (text) => { S.said.textContent = text; };

  function undo() {
    const last = S.undos.pop();
    if (!last) return;
    redraw(null, last);
    say("Undone.");
  }

  function reset() {
    const places = S.opts.resets(), named = S.opts.names();
    redraw(null, () => change([...places, ...named], () => {
      places.forEach((p) => Arrange.put(p, null));
      named.forEach((p) => Arrange.set(p, { names: undefined }));
    }));
    say("Back to the usual order and names, with nothing hidden.");
  }

  function toggle(frame) {
    const { group, item, away: hidden } = frame;
    const next = neighbour(frame);
    if (item.own) {
      redraw([group.place], item.own.toggle);
      say(`${item.label} is ${hidden ? "shown" : "hidden"}.`);
      if (!frame.isConnected && next) next.focus({ preventScroll: true });
      return;
    }
    if (group.remove) { redraw([group.place], () => group.remove(item.name)); say(`${item.label} is gone from here.`); if (next) next.focus({ preventScroll: true }); return; }
    if (group.zones) {
      const at = zonesOf(group), menu = group.zones.find((z) => z.menu);
      const home = hidden ? group.zones.find((z) => !z.menu && z.names.includes(item.name)) || group.zones.find((z) => !z.menu) : menu;
      const rest = at[home.id].filter((n) => n !== item.name);
      const first = rest.findIndex((n) => menu.names.includes(n));  // hidden: before what's always there
      moveInZones(group, item, home.id, home.menu && first >= 0 ? first : rest.length);
      return;
    }
    if (!hidden && group.least && group.items.filter((i) => !away(group, i)).length <= group.least) return;
    const set = Arrange.hidden(group.place);
    if (hidden) set.delete(item.name); else set.add(item.name);
    redraw([group.place], () => change([group.place], () => Arrange.set(group.place, { order: orderOf(group), hidden: [...set] })));
    say(`${item.label} is ${hidden ? "shown" : "hidden"}.`);
  }

  function moveInZones(group, item, zone, index) {
    const at = zonesOf(group);
    for (const names of Object.values(at)) if (names.includes(item.name)) names.splice(names.indexOf(item.name), 1);
    at[zone].splice(index, 0, item.name);
    redraw([group.place], () => change([group.place], () => Arrange.set(group.place, { zones: at })));
    say(`${item.label} moved.`);
  }

  /* `item` before or after `other`. */
  function moveTo(group, item, other, after) {
    if (group.zones) {
      const names = zonesOf(group)[other.zone].filter((n) => n !== item.name);
      moveInZones(group, item, other.zone, names.indexOf(other.name) + (after ? 1 : 0));
      return;
    }
    const was = orderOf(group), names = was.filter((n) => n !== item.name);
    names.splice(names.indexOf(other.name) + (after ? 1 : 0), 0, item.name);
    if (names.join("\n") === was.join("\n")) { redraw([group.place], () => {}); return; }
    redraw([group.place], () => (group.store ? group.store(names, item.name) : change([group.place], () => Arrange.set(group.place, { order: names }))));
    say(`${item.label}: ${names.indexOf(item.name) + 1} of ${names.length}`);
  }

  /* ---------- with the keyboard ---------- */

  const siblings = (frame) => [...S.frames.values()].filter((f) => f.group === frame.group && !f.item.still && !f.item.only)
    .sort((a, b) => (a.item.node.compareDocumentPosition(b.item.node) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1));
  function inOrder(frame) {
    const order = orderOf(frame.group);
    return siblings(frame).sort((a, b) => order.indexOf(a.item.name) - order.indexOf(b.item.name));
  }
  function neighbour(frame) {
    const all = inOrder(frame), at = all.indexOf(frame);
    return all[at + 1] || all[at - 1] || null;
  }

  function keys(e, frame) {
    if (e.target !== frame || e.ctrlKey || e.altKey || e.metaKey) return;
    const by = { ArrowUp: -1, ArrowLeft: -1, ArrowDown: 1, ArrowRight: 1 }[e.key];
    const canHide = frame.tools.querySelector('[data-do="eye"]:not(:disabled)');
    if (by && !frame.item.still) {
      const all = inOrder(frame), other = all[all.indexOf(frame) + by];
      if (other) moveTo(frame.group, frame.item, other.item, by > 0);
      frame.scrolled = true;
      requestAnimationFrame(() => frame.item.node.scrollIntoView({ block: "nearest", inline: "nearest" }));
    } else if ((e.key === "Delete" || e.key === "Backspace") && canHide) toggle(frame);
    else if (e.key === "F2" && frame.item.title) rename(frame);
    else if (e.key === "Enter" || e.key === " ") { const go = frame.item.open || frame.item.fold; if (go) go(); else if (frame.item.title) rename(frame); }
    else return;
    e.preventDefault();
    e.stopPropagation();
  }

  /* ---------- your own name ---------- */

  function rename(frame) {
    stopNaming(true);
    const { group, item } = frame;
    const text = words(item.title) || item.title;
    const host = text.nodeType === 3 ? text.parentElement : text;
    const shown = boxOf(text), r = shown.width ? shown : item.node.getBoundingClientRect(), style = getComputedStyle(host), by = host.currentCSSZoom || 1;
    const was = item.fresh ? "" : text.data !== undefined ? text.data.trim() : text.textContent.trim();
    const input = el("input", { class: "ip-name", value: was, maxlength: item.long || 60, placeholder: item.usual || "", "aria-label": `Your own name for ${item.usual || item.label}`, spellcheck: "false" });
    const wide = Math.min(Math.max(r.width + 46, 170), innerWidth - 24);
    Object.assign(input.style, { left: `${Math.max(8, Math.min(r.left - 11, innerWidth - wide - 12))}px`, top: `${r.top - 7}px`, width: `${wide}px`, height: `${r.height + 14}px`,
      fontFamily: style.fontFamily, fontWeight: style.fontWeight, letterSpacing: style.letterSpacing, fontSize: `${parseFloat(style.fontSize) * by}px` });
    const done = (keep) => {
      if (!S || S.naming !== input) return;
      S.naming = null;
      const own = input.value.replace(/\s+/g, " ").trim();
      input.remove();
      if (frame.isConnected) frame.focus({ preventScroll: true });
      if (!keep || own === was || (group.rename && !own)) return;
      if (group.rename) redraw([group.place], () => group.rename(item.name, own));
      else redraw([group.place], () => change([group.place], () => Arrange.rename(group.place, item.name, own === item.usual ? "" : own)));
      say(own ? `It's ${own} now.` : `It's ${item.usual} again.`);
    };
    input.done = done;
    input.addEventListener("keydown", (e) => {
      e.stopPropagation();
      if (e.key === "Enter") { e.preventDefault(); done(true); } else if (e.key === "Escape") { e.preventDefault(); done(false); }
    });
    input.addEventListener("blur", () => done(true));
    S.naming = input;
    S.root.append(input);
    input.focus();
    input.select();
  }
  function stopNaming(keep) { if (S && S.naming) S.naming.done(keep); }

  /* ---------- with the mouse or a finger ---------- */

  function press(e, frame) {
    if (e.button || e.target.closest("button") || S.drag) return;
    e.preventDefault();
    e.stopPropagation();
    stopNaming(true);
    frame.focus({ preventScroll: true });
    const { item } = frame;
    const from = { x: e.clientX, y: e.clientY };
    const D = S.drag = { id: e.pointerId, frame, on: false, x: from.x, y: from.y, to: null };
    const node = item.node;
    let r, dx = 0, dy = 0, by = 1, scale = 1, raf = 0;

    const lift = () => {
      D.on = true;
      r = node.getBoundingClientRect();
      by = node.currentCSSZoom || 1;
      scale = r.height > LIFTED ? Math.max(0.25, LIFTED / r.height) : 1;
      dx = from.x - r.left; dy = from.y - r.top;
      node.classList.add("ip-lifted");
      node.style.transformOrigin = `${dx / by}px ${dy / by}px`;
      frame.classList.add("dragged");
      S.root.classList.add("dragging");
      S.scroller = scrollerOf(node);
      D.top = S.scroller.scrollTop; D.left = S.scroller.scrollLeft;
      raf = requestAnimationFrame(follow);
    };
    const follow = () => {
      const s = S.scroller, b = s === document.scrollingElement ? { top: 0, bottom: innerHeight, left: 0, right: innerWidth } : s.getBoundingClientRect();
      const near = (at, low, high) => (at < low + 44 ? at - low - 44 : at > high - 44 ? at - high + 44 : 0);
      const down = s.scrollHeight > s.clientHeight + 1 ? near(D.y, b.top, b.bottom) : 0, across = s.scrollWidth > s.clientWidth + 1 ? near(D.x, b.left, b.right) : 0;
      if (down) s.scrollTop += Math.max(-16, Math.min(16, down / 3));
      if (across) s.scrollLeft += Math.max(-16, Math.min(16, across / 3));
      // (in a page with larger text the mouse is measured outside of that)
      node.style.transform = `translate(${(D.x - from.x + s.scrollLeft - D.left) / by}px, ${(D.y - from.y + s.scrollTop - D.top) / by}px)${scale < 1 ? ` scale(${scale})` : ""}`;
      D.to = target(frame, D.x, D.y);
      mark(D.to);
      raf = requestAnimationFrame(follow);
    };
    const move = (ev) => {
      if (ev.pointerId !== D.id) return;
      D.x = ev.clientX; D.y = ev.clientY;
      if (!D.on && !item.still && !item.only && Math.hypot(D.x - from.x, D.y - from.y) > STILL) lift();
      if (D.on) ev.preventDefault();
    };
    const end = (ev) => {
      if (ev.type === "keydown" ? ev.key !== "Escape" : ev.pointerId !== D.id) return;
      if (ev.type === "keydown") { ev.preventDefault(); ev.stopImmediatePropagation(); }
      const dropped = ev.type === "pointerup";
      if (dropped && D.on) { D.x = ev.clientX; D.y = ev.clientY; D.to = target(frame, D.x, D.y); }
      D.finish();
      if (!dropped) return;
      if (!D.on) {
        const t = item.title && boxOf(words(item.title) || item.title);
        if (item.open) item.open();
        else if (t && (item.only || item.fresh || (from.x > t.left - 6 && from.x < t.right + 6 && from.y > t.top - 6 && from.y < t.bottom + 6))) rename(frame);
        else if (item.fold) item.fold();
        else if (item.still && frame.tools.querySelector('[data-do="eye"]:not(:disabled)')) toggle(frame);
      } else if (D.to && D.to.other) moveTo(frame.group, item, D.to.other.item, D.to.after);
      else if (D.to) moveInZones(frame.group, item, D.to.zone.id, zonesOf(frame.group)[D.to.zone.id].filter((n) => n !== item.name).length);
    };
    D.finish = () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("pointermove", move);
      for (const kind of ["pointerup", "pointercancel"]) window.removeEventListener(kind, end);
      window.removeEventListener("keydown", end, true);
      node.classList.remove("ip-lifted");
      node.style.transform = node.style.transformOrigin = "";
      frame.classList.remove("dragged");
      if (!S) return;
      S.root.classList.remove("dragging");
      mark(null);
      S.drag = null;
      S.dirty = true;
    };
    window.addEventListener("pointermove", move, { passive: false });
    for (const kind of ["pointerup", "pointercancel"]) window.addEventListener(kind, end);
    window.addEventListener("keydown", end, true);
  }

  /* Where it goes when it's dropped here: {other, after} or, in an empty part, {zone}. Things
     beside each other: before or after by left and right; under each other: by above and below. */
  function target(frame, x, y) {
    const { group } = frame;
    let all = siblings(frame).filter((f) => f !== frame && !f.classList.contains("gone")).map((f) => ({ f, r: f.item.node.getBoundingClientRect() }));
    if (group.zones) {
      const inside = (r) => r && x >= r.left - 8 && x <= r.right + 8 && y >= r.top - 14 && y <= r.bottom + 14;
      const zone = group.zones.find((z) => z.rect && inside(z.rect()));
      if (!zone) return null;
      all = all.filter(({ f }) => f.item.zone === zone.id);
      if (!all.length) return { zone };
    }
    const far = (r) => Math.hypot(Math.max(r.left - x, 0, x - r.right), Math.max(r.top - y, 0, y - r.bottom));
    const best = all.sort((a, b) => far(a.r) - far(b.r))[0];
    if (!best) return null;
    const { f, r } = best;
    const mine = frame.item.node, home = S.drag.home || (S.drag.home = { height: mine.offsetHeight });
    const beside = [...all.slice(1).map((o) => o.r)].some((o) => Math.min(o.bottom, r.bottom) - Math.max(o.top, r.top) > Math.min(o.height, r.height) / 2)
      || (all.length === 1 && r.width < innerWidth / 3 && besideHome(frame, r, home));
    return { other: f, after: beside ? x > r.left + r.width / 2 : y > r.top + r.height / 2, beside, zone: group.zones && group.zones.find((z) => z.id === f.item.zone) };
  }
  /* Only one other: was the dragged one beside it? */
  function besideHome(frame, r) {
    const node = frame.item.node, was = node.style.transform;
    node.style.transform = "";
    const o = node.getBoundingClientRect();
    node.style.transform = was;
    return Math.min(o.bottom, r.bottom) - Math.max(o.top, r.top) > Math.min(o.height, r.height) / 2;
  }

  /* The line where it would land. */
  function mark(to) {
    const line = S.mark;
    if (S.tray) S.tray.classList.toggle("over", Boolean(to && to.zone && to.zone.menu));
    line.hidden = !to || !to.other;
    if (line.hidden) return;
    const r = to.other.item.node.getBoundingClientRect(), gap = 5;
    Object.assign(line.style, to.beside
      ? { left: `${(to.after ? r.right + gap : r.left - gap) - 2}px`, top: `${r.top - 2}px`, width: "4px", height: `${Math.min(r.height, 400) + 4}px` }
      : { left: `${r.left}px`, top: `${(to.after ? r.bottom + gap : r.top - gap) - 2}px`, width: `${r.width}px`, height: "4px" });
  }

  function scrollerOf(node) {
    for (let n = node.parentElement; n && n !== document.body; n = n.parentElement) {
      const { overflowY, overflowX } = getComputedStyle(n);
      if ((n.scrollHeight > n.clientHeight + 1 && /auto|scroll/.test(overflowY)) || (n.scrollWidth > n.clientWidth + 1 && /auto|scroll/.test(overflowX))) return n;
    }
    return document.scrollingElement;
  }

  /* The layer is over the page: the wheel goes to what's under it. */
  function wheel(e) {
    S.dirty = true;  // another one may be in sight now
    if (e.ctrlKey) return;
    const under = document.elementsFromPoint(e.clientX, e.clientY).find((n) => !S.root.contains(n));
    for (let n = under; n && n !== document.documentElement; n = n.parentElement) {
      const style = getComputedStyle(n);
      const down = /auto|scroll/.test(style.overflowY) && n.scrollHeight > n.clientHeight + 1, across = /auto|scroll/.test(style.overflowX) && n.scrollWidth > n.clientWidth + 1;
      if (!down && !across) continue;
      const step = e.deltaMode === 1 ? 32 : e.deltaMode === 2 ? n.clientHeight : 1;
      if (down) n.scrollTop += e.deltaY * step; else n.scrollLeft += (e.deltaY || e.deltaX) * step;
      return;
    }
  }

  /* ---------- the bar ---------- */

  function draw() {
    if (!S) return;
    const { bar, opts } = S;
    const at = document.activeElement && bar.contains(document.activeElement) ? document.activeElement.dataset : null;
    const held = at && (at.look || at.choice || at.tool);
    const tools = el("div", { class: "studio-bar", role: "toolbar", "aria-label": opts.title },
      el("span", { class: "studio-hint" }, opts.hint()),
      opts.tools().filter(Boolean).map((t) => el("button", { class: `studio-tool${t.on ? " on" : ""}`, type: "button", "data-tool": t.id, title: t.title || null, "aria-expanded": t.on === undefined ? null : String(t.on), onclick: t.run },
        el("span", { html: t.icon, style: "display:contents" }), el("span", {}, t.label))),
      el("span", { class: "studio-gap" }),
      el("button", { class: "studio-btn", type: "button", "data-tool": "undo", disabled: !S.undos.length, title: "Ctrl+Z", onclick: undo }, "Undo"),
      el("button", { class: "studio-btn", type: "button", "data-tool": "reset", disabled: !opts.resets().some((p) => Object.keys(Arrange.value(p)).length) && !opts.names().some((p) => Arrange.value(p).names),
        title: "What's on screen in the usual order, with the usual names and nothing hidden", onclick: reset }, "Reset"),
      el("button", { class: "studio-btn main", type: "button", "data-tool": "done", onclick: close }, "Done"));
    const panel = opts.panel ? opts.panel() : null;
    bar.replaceChildren(...[panel, tools].filter(Boolean));
    const again = held && bar.querySelector(`[data-look="${held}"], [data-choice="${held}"], [data-tool="${held}"]`);
    if (again) again.focus({ preventScroll: true });
  }

  function onKey(e) {
    if (document.querySelector(".modal-back") && !S.opts.over()) return;  // a dialog has the keys
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName);
    if (e.key === "Escape") {
      if (S.naming || (S.drag && S.drag.on)) return;
      if (!S.opts.back()) close();
    } else if (e.key.toLowerCase() === "z" && e.ctrlKey && !e.shiftKey && !typing) undo();
    else if (e.key === "Tab") {  // around the lines and the bar, not through the page under them
      const all = [...S.root.querySelectorAll(".ip-frame, .studio button:not(:disabled), .studio input, .studio select")];
      const at = all.indexOf(document.activeElement);
      const next = all[(at + (e.shiftKey ? -1 : 1) + all.length) % all.length] || all[0];
      if (next) { next.focus({ preventScroll: true }); if (next.item) next.item.node.scrollIntoView({ block: "nearest" }); }
    } else if (S.opts.lock && (e.ctrlKey || e.altKey || e.metaKey) && !typing) { /* nothing else meanwhile */ }
    else return;
    e.preventDefault();
    e.stopImmediatePropagation();
  }

  /* opts: title, groups(), redraw(places or null), resets() -> places,
     names() -> places Reset takes only your names from, tools() -> [{id, icon,
     label, on, run}], panel() -> what's open over the bar, hint(), back(click): Escape, or a
     click beside everything, closed something of it, over(): a dialog is part of it, lock: no other shortcuts meanwhile,
     buttons: the page's Customize buttons (they end it too), closed(). */
  function open(opts) {
    if (S) close();
    if (Arrange.active()) Arrange.stop();
    const quiet = { back: () => false, over: () => false, closed: () => {}, hint: () => "", names: () => [] };
    S = { opts: { ...quiet, ...opts }, undos: [], frames: new Map(), groups: [], drag: null, naming: null, tray: null, dirty: true };
    S.layer = el("div", { class: "ip-layer" });
    S.mark = el("div", { class: "ip-mark", hidden: true });
    S.bar = el("div", { class: "studio" });
    S.said = el("div", { class: "ip-said", "aria-live": "assertive" });
    S.root = el("div", { class: "ip", role: "group", "aria-label": opts.title }, S.layer, S.mark, S.bar, S.said);
    S.root.addEventListener("wheel", (e) => { if (!e.target.closest(".studio")) wheel(e); }, { passive: true });
    for (const kind of ["mousedown", "click", "contextmenu"]) S.root.addEventListener(kind, (e) => { e.stopPropagation(); if (kind === "contextmenu") e.preventDefault(); });
    S.layer.addEventListener("pointerdown", (e) => { if (e.target === S.layer) { stopNaming(true); S.opts.back(e); } });
    S.layer.addEventListener("click", (e) => {
      const again = S.opts.buttons && e.target === S.layer && document.elementsFromPoint(e.clientX, e.clientY).some((n) => n.closest(S.opts.buttons));
      if (again) close();
    });
    document.body.append(S.root);
    document.body.classList.add("customizing");
    window.addEventListener("keydown", onKey, true);
    draw();
    tick();
    S.bar.querySelector('[data-tool="done"]').focus({ preventScroll: true });
  }

  function close() {
    if (!S) return;
    stopNaming(true);
    const was = S;
    if (was.drag) was.drag.finish();
    cancelAnimationFrame(was.frame);
    if (was.watcher) was.watcher.disconnect();
    window.removeEventListener("keydown", onKey, true);
    was.root.remove();
    document.body.classList.remove("customizing");
    S = null;
    was.opts.closed();
  }

  return { open, close, draw, did: (undo) => { if (S) did(undo); }, change, redraw, words, look: () => { if (S) S.dirty = true; }, active: () => !!S };
})();
