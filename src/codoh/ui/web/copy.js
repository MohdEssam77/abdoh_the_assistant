/* A chat's own copy of its project (ABDOH_EPIC_27.md, stories 371 and 372): its bar, its card and
   what their buttons do. Loaded with owncopy.js when a chat first has a copy, or gets one.
   `page`: what codoh.js hands over. */
"use strict";

const OwnCopy = (() => {
  let page = null;
  const ICONS = { ready: "copy", needs: "alert", done: "check" };
  const fail = (r) => toast((r && r.error) || "That didn't work.", true);

  async function act(id, action, value) {
    if (action === "look") return look(id);
    if (action === "again") return start(id);
    if (action === "throw") return throwAway(id);
    const r = await call("codoh_copy_do", id, action, value === undefined ? null : value);
    if (action === "bring" || action === "sort") {
      if (r && r.ok && r.files) undoable(id, r.files);
      else if (r && r.ok) toast("The chat is sorting it out.");
      else if (!r || !r.meets) fail(r);  // the same places: its card says so
    } else if (action === "undo") {
      if (r && r.ok) toast("Taken out of your project again. It's still in the copy."); else fail(r);
    } else if (!r || !r.ok) fail(r);
    else if (action === "files") toast(`Copied: ${r.files === 1 ? "1 file" : `${r.files} files`}.`);
    else if (action === "install") page.terminal(r.term_id);
    page.changed(id);
    return r;
  }

  const undoable = (id, n) => page.undoToast(`${n === 1 ? "1 file is" : `${n} files are`} in your project now.`, () => act(id, "undo"));

  async function look(id, item) {
    if (item && item.view) { page.show(item); return; }
    const r = await call("codoh_copy_do", id, "look", null);
    if (!r || !r.ok) { fail(r); return; }
    if (!r.files) { toast("There's nothing new in the copy."); return; }
    page.show({ files: r.files, view: r.view });
  }

  /* True when it's gone. */
  async function throwAway(id) {
    let r = await call("codoh_copy_do", id, "throw", false);
    if (r && r.unsaved) {
      if (!(await page.confirmBox(CodohCopy.lost(r.unsaved), "Throw away"))) return false;
      r = await call("codoh_copy_do", id, "throw", true);
    }
    if (!r || !r.ok) fail(r); else toast("The copy is gone. The chat goes on in your project.");
    page.changed(id);
    return Boolean(r && r.ok);
  }

  async function start(id) {
    const r = await call("codoh_copy_start", id);
    if (!r || !r.ok) fail(r);
    page.changed(id);
  }

  const buttons = (id, list, item) => list.map(([action, label, more]) => {
    if (action === "skip") return el("button", { class: "cx-icon-btn", type: "button", title: "Not needed", "aria-label": "Not needed", onclick: () => act(id, "skip", more) }, page.icon("x", "small"));
    return el("button", { class: `btn small${more === true ? " primary" : ""}`, type: "button", onclick: async (e) => {
      const all = [...e.currentTarget.parentNode.querySelectorAll("button")];
      all.forEach((b) => { b.disabled = true; });  // git takes a moment: not twice
      try { await (action === "look" ? look(id, item) : act(id, action)); } finally { all.forEach((b) => { b.disabled = false; }); }
    } }, label);
  });

  function card(node, item, id, title, open) {
    const said = CodohCopy.card(item, title, item.state === "brought" ? [] : open);
    node.className = `cx-copy ${said.state}`;
    node.replaceChildren(el("div", { class: "cx-copy-head" }, page.icon(ICONS[said.state]), el("b", {}, said.head), page.plusMinus(item.added, item.removed)),
      said.line ? el("p", { title: (item.names || []).join("\n") }, said.line) : "",
      said.buttons.length ? el("div", { class: "cx-copy-buttons" }, buttons(id, said.buttons, item)) : "");
  }

  function bar(node, copy, id) {
    const said = CodohCopy.bar(copy);
    node.hidden = !said;
    if (!said) { node.replaceChildren(); return; }
    node.classList.toggle("bad", Boolean(said.bad));
    node.replaceChildren(page.icon(said.bad ? "alert" : "copy"), el("span", { class: "cx-place-text", role: "status", title: said.title || "" }, said.text),
      ...buttons(id, said.buttons), said.busy ? el("i", { class: "cx-place-bar busy" }) : "");
  }

  return { ready(handed) { page = handed; }, act, start, throwAway, look, card, bar };
})();
window.OwnCopy = OwnCopy;
