/* Reply here (ABDOH_EPIC_28.md, story 390): small boxes in a chat, each right below the part of an
   answer it's about. You write in it and the answer comes in it; the chat itself doesn't get longer.
   Codoh's window and the phone share it; loaded with the first box.

   A box's node is made once and kept: what you're writing in it stays while the answer around it is
   drawn again. `kit`, the page's own: {el, icon(name), markdown(text), ask(box, text), act(box, op),
   quote(text), copy(text), undo(words, run), items(parent)}. */
"use strict";

const ChatBoxes = (() => {
  const LONG = 2;  // more was said: it opens as one line
  let K = null;  // the kit
  const nodes = new Map();  // a box's id -> its node, with what it shows (`node.box`)
  const fresh = new Map();  // an answer's id -> its boxes in which nothing was sent yet

  const STYLE = `
.cb { margin: 8px 0 10px; border: 1px solid color-mix(in srgb, var(--accent) 32%, var(--border)); border-radius: 14px; background: var(--panel); color: var(--text);
  font-size: 13.5px; line-height: 1.5; font-weight: 400; animation: cb-in .16s ease-out; overflow: hidden; scroll-margin: 70px 0 calc(16px + var(--cx-under, 0px)); }
@keyframes cb-in { from { opacity: 0; transform: translateY(-4px); } }
.cb-head { display: flex; align-items: center; gap: 7px; width: 100%; padding: 7px 11px; border: 0; background: none; color: var(--muted); font: inherit; font-size: 12.5px; text-align: left; cursor: pointer; }
.cb-head b { font-weight: 650; color: var(--accent-text, var(--accent)); white-space: nowrap; }
.cb-head > span:not([class]) { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.cb-fold { flex: none; transition: transform .15s; }
.cb.open .cb-fold { transform: rotate(180deg); }
.cb:not(.open) > :not(.cb-head) { display: none; }
.cb-talk { display: flex; flex-direction: column; gap: 8px; padding: 0 12px; }
.cb-talk:not(:empty) { padding-top: 2px; padding-bottom: 8px; }
.cb-me { align-self: flex-end; max-width: 86%; padding: 6px 12px; border-radius: 14px 14px 4px 14px; background: var(--accent-soft, var(--panel-2)); white-space: pre-wrap; overflow-wrap: anywhere; }
.cb-it { min-width: 0; overflow-wrap: anywhere; }
.cb-it.failed { color: var(--muted); }
.cb-wait { color: var(--muted); animation: cb-wait 1.4s ease-in-out infinite; }
@keyframes cb-wait { 50% { opacity: .45; } }
.cb-do { display: flex; flex-wrap: wrap; align-items: center; gap: 4px; padding: 0 8px 6px; }
.cb-do button { display: inline-flex; align-items: center; gap: 5px; min-height: 28px; padding: 0 9px; border: 0; border-radius: 9px; background: none; color: var(--muted); font: inherit; font-size: 12.5px; cursor: pointer; }
.cb-do button:first-child { background: var(--accent-soft, var(--panel-2)); color: var(--accent-text, var(--accent)); font-weight: 650; }
.cb-do button:hover { color: var(--text); background: var(--hover, var(--panel-2)); }
.cb-do svg, .cb-send svg, .cb-head svg { display: block; width: 14px; height: 14px; }
.cb-do button > *, .cb-send > *, .cb-head > [aria-hidden] { width: auto; height: auto; }
.cb-write { scroll-margin: 70px 0 calc(16px + var(--cx-under, 0px)); display: flex; align-items: flex-end; gap: 6px; padding: 6px 8px 7px 12px; border-top: 1px solid var(--border); }
.cb-write textarea { flex: 1; min-width: 0; padding: 4px 0; border: 0; outline: 0; background: none; color: inherit; font: inherit; resize: none; max-height: 160px; field-sizing: content; }
.cb-write:focus-within { box-shadow: inset 0 1px 0 var(--accent); }
.cb-send { display: grid; place-items: center; width: 28px; height: 28px; flex: none; padding: 0; border: 0; border-radius: 9px; background: var(--accent); color: var(--on-accent); cursor: pointer; }
.cb-send:disabled { opacity: .35; cursor: default; }
@media (pointer: coarse) { .cb { font-size: 14.5px; } .cb-write textarea { font-size: 16px; } .cb-send { width: 38px; height: 38px; } .cb-do button { min-height: 38px; } .cb-head { min-height: 42px; } }
@media (prefers-reduced-motion: reduce) { .cb, .cb-wait { animation: none; } }
`;

  function ready(kit) {
    K = kit;
    if (document.getElementById("cb-css")) return;
    const style = document.createElement("style");
    style.id = "cb-css";
    style.textContent = STYLE;
    document.head.append(style);
  }

  const plain = (text) => String(text || "").replace(/\s+/g, " ").trim();
  const short = (text, chars) => (plain(text).length > chars ? `${plain(text).slice(0, chars).trimEnd()}…` : plain(text));
  const bare = (text) => short(String(text || "").replace(/[*_`#>|]+/g, ""), 90);

  /* ----- where it goes: below the paragraph (or in the point of a list) its words are in ----- */

  const spots = (body) => [...body.querySelectorAll(":scope > * > *, li")].filter((n) => !n.closest(".cb"));

  /* The number of the paragraph the selection ends in, among an answer's. */
  function spotOf(body, range) {
    const end = range.endContainer.nodeType === 1 && range.endOffset === 0 && range.endContainer.previousElementSibling ? range.endContainer.previousElementSibling : range.endContainer;
    const all = spots(body);
    for (let n = end; n && n !== body; n = n.parentNode) if (all.includes(n)) return all.indexOf(n);
    return -1;
  }

  const letters = (text) => String(text || "").replace(/\s+/g, "");

  function below(body, box) {
    const all = spots(body), last = letters(String(box.quote || "").trim().split("\n").pop()).slice(-60);
    if (!last) return null;
    const has = (n) => n && letters(n.textContent).includes(last);
    if (has(all[box.spot])) return all[box.spot];
    return all.filter(has).sort((a, b) => a.textContent.length - b.textContent.length)[0] || null;
  }

  const seen = (node) => { const r = node.getBoundingClientRect(), at = document.elementFromPoint(r.left + r.width / 2, r.bottom - 4); return Boolean(at && node.contains(at)); };

  /* All boxes of an answer into its `body`: those that are there stay as they are. The one you're
     in stays in view while its answer comes; true when that was so. */
  function place(parent, body) {
    const mine = (lost ? lost.field : document.activeElement).closest(".cb"), write = mine && body.contains(mine) && mine.querySelector(".cb-write"), stay = Boolean(write && seen(write));
    const kept = K.items(parent), ids = new Set(kept.map((b) => b.id)), held = lost;
    fresh.set(parent, (fresh.get(parent) || []).filter((b) => !ids.has(b.id)));  // the chat has it now
    const boxes = [...kept.filter((b) => !b.gone), ...fresh.get(parent).map((b) => (nodes.get(b.id) || { box: b }).box)];
    const ends = new Map();  // two at the same place: in the order they were made
    const wanted = new Set();
    const homes = boxes.map((box) => [box, below(body, box)]);  // all before one is put in: its words count as text too
    for (const [box, at] of homes) {
      const node = nodes.get(box.id) || make(box);
      wanted.add(node);
      show(node, box);
      if (!body.contains(node)) {
        const before = ends.get(at);
        if (before) before.after(node);
        else if (!at) body.append(node);
        else if (at.tagName === "LI") at.append(node);
        else at.after(node);
      }
      ends.set(at, node);
    }
    for (const node of body.querySelectorAll(".cb")) if (!wanted.has(node)) { node.remove(); nodes.delete(node.box.id); }
    if (held && held.field.isConnected) { held.field.focus({ preventScroll: true }); held.field.setSelectionRange(held.from, held.to); }
    lost = null;
    if (stay && write.isConnected) write.scrollIntoView({ block: "nearest" });
    return stay;
  }

  /* Before an answer is drawn again: the field you're in gets the cursor back in `place`. */
  let lost = null;
  function hold() {
    const field = document.activeElement;
    lost = field && field.closest(".cb-write") ? { field, from: field.selectionStart, to: field.selectionEnd } : null;
  }

  /* ----- one box ----- */

  function make(box) {
    const { el, icon } = K;
    const field = el("textarea", { rows: "1", placeholder: "Reply here…", "aria-label": "Reply here", oninput: () => { send.disabled = !field.value.trim(); } });
    const send = el("button", { class: "cb-send", type: "button", title: "Send (Enter)", "aria-label": "Send", disabled: true, onclick: () => go() }, icon("send"));
    const node = el("section", { class: "cb", role: "group" },
      el("button", { class: "cb-head", type: "button", onclick: () => fold(node, node.classList.contains("open")) }),
      el("div", { class: "cb-talk", role: "log" }), el("div", { class: "cb-do", hidden: true }),
      el("div", { class: "cb-write" }, field, send));
    const go = async () => {
      const text = field.value.trim();
      if (!text) return;
      field.value = ""; send.disabled = true;
      const { box: now } = node, was = now.talk;
      show(node, { ...now, talk: [...was, { who: "user", text }, { who: "agent", text: "", state: "thinking" }] });  // at once
      const r = await K.ask(now, text);
      if (r && r.ok) return;
      show(node, { ...node.box, talk: was });
      field.value = text; send.disabled = false;
    };
    field.addEventListener("keydown", (e) => {
      e.stopPropagation();
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); go(); }
      if (e.key !== "Escape") return;
      e.preventDefault();
      if (node.box.talk.length) fold(node, true); else drop(node);
    });
    node.box = box;
    node.field = field;
    nodes.set(box.id, node);
    fold(node, box.talk.length > LONG);
    return node;
  }

  /* One in which nothing was sent goes when you leave it. */
  function drop(node) {
    const { id, parent } = node.box;
    fresh.set(parent, (fresh.get(parent) || []).filter((b) => b.id !== id));
    nodes.delete(id);
    node.remove();
  }

  function fold(node, shut) {
    node.classList.toggle("open", !shut);
    head(node);
  }

  function head(node) {
    const { el, icon } = K, { quote, talk } = node.box, open = node.classList.contains("open");
    const n = talk.filter((t) => t.who === "agent" && t.text).length, last = talk.filter((t) => t.text).pop();
    const about = quote ? `“${short(quote, 90)}”` : "this answer";
    const top = node.querySelector(".cb-head");
    top.setAttribute("aria-expanded", String(open));
    top.title = open ? "Fold it to one line" : "Open it";
    top.replaceChildren(icon("bubble"), ...(open || !n ? [el("b", {}, "On the side"), el("span", {}, about)]
      : [el("b", {}, n === 1 ? "1 reply" : `${n} replies`), el("span", {}, bare(last.text))]), el("i", { class: "cb-fold" }, icon("down")));
    node.setAttribute("aria-label", `On the side, about ${about}`);
  }

  /* What was said in it. Only what's new or still being written is drawn. */
  function show(node, box) {
    const { el, icon } = K, talk = node.querySelector(".cb-talk"), was = node.box;
    node.box = box;
    box.talk.forEach((t, i) => {
      const sig = `${t.who}|${t.state || ""}|${t.text}`, old = talk.children[i];
      if (old && old.sig === sig) return;
      const row = t.who === "user" ? el("div", { class: "cb-me" }, t.text)
        : !t.text ? el("div", { class: "cb-wait" }, "Thinking…") : el("div", { class: `cb-it ${t.state || ""}` }, K.markdown(t.text));
      row.sig = sig;
      if (old) old.replaceWith(row); else talk.append(row);
    });
    while (talk.children.length > box.talk.length) talk.lastChild.remove();
    const last = box.talk[box.talk.length - 1], over = Boolean(last && last.who === "agent" && last.state !== "thinking"), bar = node.querySelector(".cb-do");
    bar.hidden = !over;
    if (over && !bar.childNodes.length) {
      const button = (name, ic, title, run) => el("button", { type: "button", title, onclick: run }, icon(ic), name);
      bar.append(
        button("Do this", "check", "The agent at work gets it as your message", () => K.act(node.box, "do")),
        button("Move to the chat", "quote", "What was said here goes into your message", () => { K.quote(asText(node.box)); K.act(node.box, "moved"); }),
        button("Copy", "copy", "Copy the last answer", () => K.copy(node.box.talk[node.box.talk.length - 1].text)),
        button("Delete", "trash", "Take this box away", async () => {
          const { box: mine } = node, r = await K.act(mine, "delete");
          if (r && r.ok) K.undo("The side reply is deleted.", () => K.act(mine, "undelete"));
        }));
    }
    if (was !== box || !node.querySelector(".cb-head").childNodes.length) head(node);
  }

  const asText = ({ quote, talk }) => `${quote ? `On “${short(quote, 200)}”:\n` : ""}${talk.filter((t) => t.text && t.state !== "failed").map((t) => `${t.who === "user" ? "Me" : "You"}: ${t.text.trim()}`).join("\n")}`;

  /* ----- a new one, and one that was looked for ----- */

  function start(parent, body, quote = "", spot = -1) {
    const there = (fresh.get(parent) || []).find((b) => b.quote === quote && b.spot === spot);
    const box = there || { id: crypto.randomUUID(), parent, quote, spot, talk: [] };
    if (!there) fresh.set(parent, [...(fresh.get(parent) || []), box]);
    place(parent, body);
    const node = nodes.get(box.id);
    fold(node, false);
    node.field.focus({ preventScroll: true });
    node.scrollIntoView({ block: "nearest" });
    return node;
  }

  function open(id) {
    const node = nodes.get(id);
    if (node) fold(node, false);
    return node || null;
  }

  return { ready, place, hold, start, open, spotOf, waiting: (parent) => (fresh.get(parent) || []).length > 0 };
})();
