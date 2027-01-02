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
.cb-head { display: flex; align-items: center; gap: 4px; width: 100%; padding: 3px 6px 3px 4px; color: var(--muted); font-size: 12.5px; }
.cb-head-toggle { flex: 1; min-width: 0; display: flex; align-items: center; gap: 7px; padding: 4px 7px; border: 0; border-radius: 9px; background: none; color: inherit; font: inherit; text-align: left; cursor: pointer; }
.cb-head-toggle b { font-weight: 650; color: var(--accent-text, var(--accent)); white-space: nowrap; }
.cb-head-toggle > span:not([class]) { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.cb-fold { flex: none; transition: transform .15s; }
.cb.open .cb-fold { transform: rotate(180deg); }
.cb-close { flex: none; display: grid; place-items: center; width: 24px; height: 24px; padding: 0; border: 0; border-radius: 8px; background: none; color: var(--muted); cursor: pointer; }
.cb-close:hover { background: var(--hover, var(--panel-2)); color: var(--text); }
.cb:not(.open) > :not(.cb-head) { display: none; }
.cb-talk { display: flex; flex-direction: column; gap: 8px; padding: 0 12px; }
.cb-talk:not(:empty) { padding-top: 2px; padding-bottom: 8px; }
.cb-me { align-self: flex-end; max-width: 86%; padding: 6px 12px; border-radius: 14px 14px 4px 14px; background: var(--accent-soft, var(--panel-2)); white-space: pre-wrap; overflow-wrap: anywhere; }
.cb-me-atts { display: flex; flex-wrap: wrap; gap: 4px; margin-bottom: 4px; }
.cb-att-chip { display: inline-flex; align-items: center; gap: 4px; max-width: 190px; padding: 2px 7px; border-radius: 8px; border: 1px solid var(--border); background: var(--panel); color: var(--text); font-size: 11.5px; }
.cb-att-chip span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.cb-att-chip button { display: grid; place-items: center; width: 16px; height: 16px; padding: 0; border: 0; border-radius: 4px; background: none; color: var(--muted); cursor: pointer; }
.cb-att-chip button:hover { color: var(--text); background: var(--hover, var(--panel-2)); }
.cb-att-chip.clickable { cursor: pointer; }
.cb-att-chip.clickable:hover { border-color: var(--accent); }
.cb-atts { display: flex; flex-wrap: wrap; gap: 5px; padding-bottom: 2px; }
.cb-write.drag { background: color-mix(in srgb, var(--accent) 10%, var(--panel)); box-shadow: inset 0 0 0 1.5px var(--accent); }
.cb-attach { display: grid; place-items: center; width: 28px; height: 28px; flex: none; padding: 0; border: 0; border-radius: 9px; background: none; color: var(--muted); cursor: pointer; }
.cb-attach:hover { background: var(--hover, var(--panel-2)); color: var(--text); }
.cb-attach svg, .cb-att-chip svg { display: block; width: 14px; height: 14px; flex: none; }
.cb-it { min-width: 0; overflow-wrap: anywhere; }
.cb-it.failed { color: var(--muted); }
.cb-wait { color: var(--muted); animation: cb-wait 1.4s ease-in-out infinite; }
@keyframes cb-wait { 50% { opacity: .45; } }
.cb-do { display: flex; flex-wrap: wrap; align-items: center; gap: 4px; padding: 0 8px 6px; }
.cb-do button { display: inline-flex; align-items: center; gap: 5px; min-height: 28px; padding: 0 9px; border: 0; border-radius: 9px; background: none; color: var(--muted); font: inherit; font-size: 12.5px; cursor: pointer; }
.cb-do button:first-child { background: var(--accent-soft, var(--panel-2)); color: var(--accent-text, var(--accent)); font-weight: 650; }
.cb-do button:hover { color: var(--text); background: var(--hover, var(--panel-2)); }
.cb-do button[data-away] { opacity: .42; }
.cb-do svg, .cb-send svg, .cb-head svg, .cb-opt svg { display: block; width: 14px; height: 14px; }
.cb-do button > *, .cb-send > *, .cb-head-toggle > [aria-hidden], .cb-opt > * { width: auto; height: auto; }
.cb-write { scroll-margin: 70px 0 calc(16px + var(--cx-under, 0px)); display: flex; flex-direction: column; gap: 4px; padding: 6px 8px 7px 12px; border-top: 1px solid var(--border); }
.cb-write-row { display: flex; align-items: flex-end; gap: 6px; }
.cb-write textarea { flex: 1; min-width: 0; padding: 4px 0; border: 0; outline: 0; background: none; color: inherit; font: inherit; resize: none; max-height: 160px; field-sizing: content; }
.cb-write:focus-within { box-shadow: inset 0 1px 0 var(--accent); }
.cb-opts { display: flex; flex-wrap: wrap; align-items: center; gap: 4px; }
.cb-opt { display: inline-flex; align-items: center; gap: 4px; height: 24px; padding: 0 8px; border: 1px solid transparent; border-radius: 999px; background: none; color: var(--muted); font: inherit; font-size: 11.5px; cursor: pointer; max-width: 190px; }
.cb-opt span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.cb-opt:hover { background: var(--hover, var(--panel-2)); color: var(--text); }
.cb-opt.on { background: var(--accent-soft, var(--panel-2)); color: var(--accent-text, var(--accent)); border-color: color-mix(in srgb, var(--accent) 28%, transparent); }
.cb-send { display: grid; place-items: center; width: 28px; height: 28px; flex: none; padding: 0; border: 0; border-radius: 9px; background: var(--accent); color: var(--on-accent); cursor: pointer; }
.cb-send:disabled { opacity: .35; cursor: default; }
@media (pointer: coarse) { .cb { font-size: 14.5px; } .cb-write textarea { font-size: 16px; } .cb-send, .cb-attach { width: 38px; height: 38px; } .cb-do button { min-height: 38px; } .cb-head-toggle { min-height: 38px; } .cb-close { width: 34px; height: 34px; } .cb-opt { height: 28px; font-size: 12px; } }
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

  const EFFORT_SHORT = { "": "Default", minimal: "Minimal", low: "Low", medium: "Medium", high: "High", xhigh: "Extra high", max: "Max" };

  function drawOpts(node) {
    const bar = node.querySelector(".cb-opts");
    if (!bar) return;
    if (!K.pickModel && !K.pickEffort) { bar.hidden = true; return; }
    bar.hidden = false;
    const { el, icon } = K, opts = node.box.opts || {};
    const btns = [];
    if (K.pickModel) {
      const label = opts.modelName || opts.model || "Chat's model";
      const on = Boolean(opts.account || opts.model);
      btns.push(el("button", { class: `cb-opt${on ? " on" : ""}`, type: "button", title: "Model for this side reply", onclick: (e) => {
        K.pickModel(node.box, e.currentTarget, (picked) => {
          const next = { ...(node.box.opts || {}) };
          if (!picked || (!picked.account && !picked.model)) { delete next.account; delete next.model; delete next.modelName; }
          else Object.assign(next, { account: picked.account || "", model: picked.model || "", modelName: picked.name || picked.model || "" });
          node.box = { ...node.box, opts: Object.keys(next).length ? next : undefined };
          drawOpts(node);
        });
      } }, icon("sparkle"), el("span", {}, label)));
    }
    if (K.pickEffort) {
      const eff = opts.effort || "";
      const label = eff ? `Effort: ${EFFORT_SHORT[eff] || eff}` : "Effort";
      btns.push(el("button", { class: `cb-opt${eff ? " on" : ""}`, type: "button", title: "How hard this side reply thinks", onclick: (e) => {
        K.pickEffort(node.box, e.currentTarget, (effort) => {
          const next = { ...(node.box.opts || {}) };
          if (!effort) delete next.effort; else next.effort = effort;
          node.box = { ...node.box, opts: Object.keys(next).length ? next : undefined };
          drawOpts(node);
        });
      } }, icon("clock"), el("span", {}, label)));
    }
    bar.replaceChildren(...btns);
  }

  const MAX_FILES = 8;

  function make(box) {
    const { el, icon } = K;
    let pending = [];
    const attsBar = el("div", { class: "cb-atts", hidden: true });
    const syncSend = () => { send.disabled = !field.value.trim() && !pending.length; };
    const drawAtts = () => {
      attsBar.hidden = !pending.length;
      attsBar.replaceChildren(...pending.map((a, idx) => {
        const chip = el("span", { class: `cb-att-chip${K.openAttachment ? " clickable" : ""}`, title: a.name || "Attachment" },
          icon(a.kind === "image" ? "image" : "file"),
          el("span", {}, a.name || "file"),
          el("button", { type: "button", title: `Remove ${a.name || "attachment"}`, "aria-label": `Remove ${a.name || "attachment"}`,
            onclick: (e) => { e.stopPropagation(); pending.splice(idx, 1); drawAtts(); syncSend(); } }, icon("x")));
        if (K.openAttachment) chip.addEventListener("click", () => K.openAttachment(a));
        return chip;
      }));
    };
    const addPending = (files) => {
      if (!files || !files.length) return;
      pending = [...pending, ...files].slice(0, MAX_FILES);
      drawAtts();
      syncSend();
    };
    const field = el("textarea", { rows: "1", placeholder: "Reply here…", "aria-label": "Reply here", oninput: syncSend });
    const attachBtn = (K.pickFiles || K.uploadFiles) ? el("button", {
      class: "cb-attach", type: "button", title: "Attach files or images", "aria-label": "Attach files or images",
      onclick: async () => {
        if (!K.pickFiles) return;
        const got = await K.pickFiles();
        addPending(got);
        field.focus();
      },
    }, icon("clip")) : null;
    const send = el("button", { class: "cb-send", type: "button", title: "Send (Enter)", "aria-label": "Send", disabled: true, onclick: () => go() }, icon("send"));
    const write = el("div", { class: "cb-write" }, attsBar, el("div", { class: "cb-write-row" }, attachBtn, field, send), el("div", { class: "cb-opts", hidden: true }));
    const node = el("section", { class: "cb", role: "group" },
      el("div", { class: "cb-head" },
        el("button", { class: "cb-head-toggle", type: "button", onclick: () => { if (node.box.talk.length) fold(node, node.classList.contains("open")); } }),
        el("button", { class: "cb-close", type: "button", title: "Close (Esc)", "aria-label": "Close", onclick: (e) => { e.stopPropagation(); drop(node); } }, icon("x"))),
      el("div", { class: "cb-talk", role: "log" }), el("div", { class: "cb-do", "data-place": "reply_box", hidden: true }),
      write);
    const go = async () => {
      const text = field.value.trim();
      const files = pending.slice();
      if (!text && !files.length) return;
      field.value = ""; pending = []; drawAtts(); syncSend();
      const { box: now } = node, was = now.talk;
      const shown = text || "Please inspect the attached file(s).";
      const asked = files.length ? { who: "user", text: shown, attachments: files } : { who: "user", text: shown };
      show(node, { ...now, talk: [...was, asked, { who: "agent", text: "", state: "thinking" }] });  // at once
      const r = await K.ask(now, text, files);
      if (r && r.ok) return;
      show(node, { ...node.box, talk: was });
      field.value = text; pending = files; drawAtts(); syncSend();
    };
    field.addEventListener("keydown", (e) => {
      e.stopPropagation();
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); go(); }
      if (e.key !== "Escape") return;
      e.preventDefault();
      if (node.box.talk.length) fold(node, true); else drop(node);
    });
    if (K.uploadFiles) {
      field.addEventListener("paste", async (e) => {
        const items = [...((e.clipboardData && e.clipboardData.files) || [])];
        if (!items.length) return;
        e.preventDefault(); e.stopPropagation();
        addPending(await K.uploadFiles(items));
      });
      write.addEventListener("dragover", (e) => {
        if (e.dataTransfer && [...e.dataTransfer.types].includes("Files")) { e.preventDefault(); write.classList.add("drag"); }
      });
      write.addEventListener("dragleave", () => write.classList.remove("drag"));
      write.addEventListener("drop", async (e) => {
        const items = [...((e.dataTransfer && e.dataTransfer.files) || [])];
        if (!items.length) return;
        e.preventDefault(); e.stopPropagation();
        write.classList.remove("drag");
        addPending(await K.uploadFiles(items));
      });
    }
    node.box = box;
    node.field = field;
    node.addPending = addPending;
    nodes.set(box.id, node);
    drawOpts(node);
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
    const toggle = node.querySelector(".cb-head-toggle");
    const closeBtn = node.querySelector(".cb-close");
    if (closeBtn) closeBtn.hidden = talk.length > 0;
    toggle.setAttribute("aria-expanded", String(open));
    toggle.title = !talk.length ? "On the side" : open ? "Fold it to one line" : "Open it";
    toggle.replaceChildren(icon("bubble"), ...(open || !n ? [el("b", {}, "On the side"), el("span", {}, about)]
      : [el("b", {}, n === 1 ? "1 reply" : `${n} replies`), el("span", {}, bare(last.text))]),
      talk.length ? el("i", { class: "cb-fold" }, icon("down")) : null);
    node.setAttribute("aria-label", `On the side, about ${about}`);
  }

  function drawActions(node) {
    const { el, icon } = K, bar = node.querySelector(".cb-do");
    if (!bar) return;
    const defs = {
      do: ["Do this", "check", "The agent at work gets it as your message", () => K.act(node.box, "do")],
      move: ["Move to the chat", "quote", "What was said here goes into your message", () => { K.quote(asText(node.box)); K.act(node.box, "moved"); }],
      copy: ["Copy", "copy", "Copy the last answer", () => K.copy(node.box.talk[node.box.talk.length - 1].text)],
      delete: ["Delete", "trash", "Take this box away", async () => {
        const { box: mine } = node, r = await K.act(mine, "delete");
        if (r && r.ok) K.undo("The side reply is deleted.", () => K.act(mine, "undelete"));
      }],
    };
    const all = ["do", "move", "copy", "delete"];
    const cfg = K.actions ? K.actions(all) : { list: all, hidden: new Set() };
    const buttons = (cfg.list || all).filter((id) => defs[id]).map((id) => {
      const [name, ic, title, run] = defs[id];
      const b = el("button", { type: "button", "data-tool": id, title, onclick: run }, icon(ic), name);
      if (cfg.hidden && cfg.hidden.has(id)) b.setAttribute("data-away", "");
      return b;
    });
    bar.replaceChildren(...buttons);
  }

  /* What was said in it. Only what's new or still being written is drawn. */
  function show(node, box) {
    const { el } = K, talk = node.querySelector(".cb-talk"), was = node.box;
    // Keep client-side opts (modelName/override) if server hasn't sent them back yet.
    const mergedOpts = box.opts || (was && !box.talk.length ? was.opts : null);
    if (mergedOpts && was && was.opts && was.opts.modelName && mergedOpts.model === was.opts.model && mergedOpts.account === was.opts.account) {
      box = { ...box, opts: { ...mergedOpts, modelName: was.opts.modelName } };
    } else if (mergedOpts && !box.opts) {
      box = { ...box, opts: mergedOpts };
    }
    node.box = box;
    box.talk.forEach((t, i) => {
      const attKey = (t.attachments || []).map((a) => a.id || a.name).join(",");
      const sig = `${t.who}|${t.state || ""}|${t.text}|${attKey}`, old = talk.children[i];
      if (old && old.sig === sig) return;
      let row;
      if (t.who === "user") {
        const atts = (t.attachments || []).length
          ? el("div", { class: "cb-me-atts" }, t.attachments.map((a) => {
            const chip = el("span", { class: `cb-att-chip${K.openAttachment ? " clickable" : ""}`, title: a.name || "Attachment" },
              K.icon(a.kind === "image" ? "image" : "file"), el("span", {}, a.name || "file"));
            if (K.openAttachment) chip.addEventListener("click", () => K.openAttachment(a));
            return chip;
          }))
          : null;
        row = el("div", { class: "cb-me" }, atts, t.text || "");
      } else {
        row = !t.text ? el("div", { class: "cb-wait" }, "Thinking…") : el("div", { class: `cb-it ${t.state || ""}` }, K.markdown(t.text));
      }
      row.sig = sig;
      if (old) old.replaceWith(row); else talk.append(row);
    });
    while (talk.children.length > box.talk.length) talk.lastChild.remove();
    const last = box.talk[box.talk.length - 1], over = Boolean(last && last.who === "agent" && last.state !== "thinking"), bar = node.querySelector(".cb-do");
    bar.hidden = !over;
    if (over && !bar.childNodes.length) drawActions(node);
    if (was !== box || !node.querySelector(".cb-head-toggle").childNodes.length) { head(node); drawOpts(node); }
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
    node.scrollIntoView({ block: "nearest" });
    node.field.focus({ preventScroll: true });
    requestAnimationFrame(() => { if (node.field.isConnected) node.field.focus({ preventScroll: true }); });
    return node;
  }

  function open(id) {
    const node = nodes.get(id);
    if (node) fold(node, false);
    return node || null;
  }

  function refresh() {
    for (const node of nodes.values()) {
      const bar = node.querySelector(".cb-do");
      if (bar && !bar.hidden) drawActions(node);
    }
  }

  return { ready, place, hold, start, open, refresh, spotOf, waiting: (parent) => (fresh.get(parent) || []).length > 0 };
})();
