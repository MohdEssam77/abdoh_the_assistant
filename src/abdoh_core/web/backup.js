/* Saving your settings to one file, and loading them again (ABDOH_EPIC_27.md, story 352), for both
   windows. Loaded when it's first asked for. What's in a backup, abdoh_core/backup.py says. */
"use strict";

const Backup = (() => {
  const many = (n, one) => `${n} ${n === 1 ? one : `${one}s`}`;

  /* One part with its tick: {id, title, line, ticked, warn}. */
  function part(p, line, more = []) {
    const input = el("input", { type: "checkbox", checked: p.ticked, disabled: !!p.broken, value: p.id });
    return el("label", { class: "bk-part" }, input, el("span", { class: "bk-words" }, el("b", {}, p.title),
      line ? el("small", {}, line) : null, ...more));
  }
  const single = (p) => p.id === "settings" || p.id === "trust";
  const counted = (p) => ({ ...p, title: single(p) || p.broken ? p.title : `${p.title} (${p.count})` });
  const ticked = (box) => [...box.querySelectorAll(".bk-part > input:checked")].map((i) => i.value);
  const guard = (box, button) => {
    const look = () => { button.disabled = !ticked(box).length; };
    box.addEventListener("change", look);
    look();
  };

  async function save() {
    const offer = await call("backup_offer");
    if (!offer) return;
    if (!offer.length) { toast("There's nothing of yours to save yet."); return; }
    const parts = el("div", { class: "bk-parts" }, ...offer.map((p) => (p.broken
      ? part(counted(p), "", [el("small", { class: "bk-warn" }, `It can't be in it: ${p.note}`)]) : part(counted(p), p.note))));
    const secret = offer.flatMap((p) => p.secrets.map((name) => ({ id: `${p.id}/${name}`, title: name, line: p.title, ticked: false })));
    const secrets = el("div", { class: "bk-parts" }, ...secret.map((s) => part(s, s.line)));
    const go = el("button", { class: "btn primary", type: "button", onclick: async () => {
      go.disabled = true;
      const got = await call("backup_save", ticked(parts), ticked(secrets));
      go.disabled = false;
      if (got && got.ok) { dialog.close(); toast(`Saved: ${got.path.split(/[\\/]/).pop()}`); } else if (got && got.error) toast(got.error, true);
    } }, "Save…");
    const dialog = openModal({
      title: "Save a backup",
      body: el("div", {}, el("p", { class: "lead" }, "One file with what you set up here, for another computer or just in case. Keys, passwords you signed in with and paired phones are never in it."),
        parts, secret.length ? el("div", { class: "bk-warn" }, el("p", {}, "These look like they hold a password, so they stay out unless you tick them:"), secrets) : null),
      actions: [el("button", { class: "btn", type: "button", onclick: () => dialog.close() }, "Cancel"), go],
    });
    guard(parts, go);
  }

  /* `loaded()`: the page reads everything again. `undo(id)`: takes it back. */
  async function load({ loaded, undo }) {
    const found = await call("backup_look");
    if (!found || (!found.ok && !found.error)) return;
    if (!found.ok) { toast(found.error, true); return; }
    const parts = el("div", { class: "bk-parts" }, ...found.parts.map((p) => part(counted(p),
      single(p) ? "The ones in it take the place of yours." : p.names.slice(0, 6).join(", ") + (p.count > 6 ? ` and ${p.count - 6} more` : ""),
      p.warn ? [el("small", { class: "bk-warn" }, p.warn)] : [])));
    const how = el("div", { class: "bk-how", role: "radiogroup", "aria-label": "How" }, ...[
      ["add", "Add", "What you have stays; what's missing comes."], ["replace", "Replace", "These become as in the backup."],
    ].map(([id, title, line], i) => el("label", { class: "bk-part" }, el("input", { type: "radio", name: "bk-how", value: id, checked: !i }),
      el("span", { class: "bk-words" }, el("b", {}, title), el("small", {}, line)))));
    const go = el("button", { class: "btn primary", type: "button", onclick: async () => {
      go.disabled = true;
      const got = await call("backup_load", ticked(parts), how.querySelector("[value=replace]").checked);
      go.disabled = false;
      if (!got) return;
      if (!got.ok) { toast(got.error, true); return; }
      dialog.close();
      await loaded();
      const lists = got.done.filter((d) => !single(d) && d.count);
      const said = [got.done.some(single) ? "your settings" : "", ...lists.map((d) => `${d.title.toLowerCase()} (${d.count})`)].filter(Boolean);
      undoToast(said.length ? `Loaded: ${said.join(", ")}.` : "You had all of it already.", undo(got.undo));
      for (const problem of got.problems) toast(problem, true);
    } }, "Load");
    const made = new Date(found.made);
    const when = Number.isNaN(made.getTime()) ? "" : ` from ${made.toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" })}`;
    const dialog = openModal({
      title: "Load a backup",
      body: el("div", {}, el("p", { class: "lead" }, `${found.name}${when}, with ${many(found.parts.length, "part")}. Tick what you want. What's here now is kept first, so you can undo it.`),
        parts, how),
      actions: [el("button", { class: "btn", type: "button", onclick: () => dialog.close() }, "Cancel"), go],
    });
    guard(parts, go);
  }

  return { save, load };
})();
