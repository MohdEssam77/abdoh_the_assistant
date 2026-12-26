/* "Save as a document…" in a chat's menu (ABDOH_EPIC_27.md, story 369). Loaded when it's first used. */
"use strict";

const SaveChat = (() => {
  const plain = (text) => toast(text, true);

  function saved(path) {
    const host = $("#toasts");
    const node = el("div", { class: "toast with-action" }, el("span", {}, `Saved: ${path.split(/[\\/]/).pop()}`),
      el("button", { class: "btn small", type: "button", onclick: () => { node.remove(); call("codoh_reveal", path); } }, "Show in folder"));
    host.append(node);
    setTimeout(() => node.remove(), 9000);
  }

  function open(chat) {
    const kinds = [["html", "Web page", "With its pictures inside. Opens anywhere, prints well."], ["md", "Markdown", "Plain text, for notes and other AIs."]];
    const radio = ([value, label, line], n) => el("label", { class: "cx-move-choice" },
      el("input", { type: "radio", name: "save-as", value, checked: n === 0 }), el("span", {}, el("b", {}, label), el("small", {}, line)));
    const steps = el("input", { type: "checkbox" });
    const body = el("div", { class: "cx-save" }, kinds.map(radio),
      el("label", { class: "cx-move-choice" }, steps, el("span", {}, el("b", {}, "Also the steps"), el("small", {}, "The commands, the changes and what came back."))),
      el("p", {}, "Look through it before you share it: it has everything that was said, and the steps can show files and keys."));
    const busy = async (button, run) => {
      button.disabled = true;
      try { await run(); } finally { button.disabled = false; }
    };
    const dialog = openModal({ title: "Save as a document", body, actions: [
      el("button", { class: "btn", type: "button", title: "The whole chat as Markdown", onclick: (e) => busy(e.currentTarget, async () => {
        const got = await call("codoh_export_text", chat.id, steps.checked);
        if (!got || !got.ok) { plain((got && got.error) || "Couldn't copy it."); return; }
        try { await navigator.clipboard.writeText(got.text); toast("Copied as Markdown."); } catch (err) { plain("Couldn't copy it."); return; }
        dialog.close();
      }) }, "Copy all"),
      el("div", { class: "spacer" }),
      el("button", { class: "btn", type: "button", onclick: () => dialog.close() }, "Cancel"),
      el("button", { class: "btn primary", type: "button", onclick: (e) => busy(e.currentTarget, async () => {
        const kind = body.querySelector("[name=save-as]:checked").value;
        const done = await call("codoh_export", chat.id, kind, steps.checked, chat.title);
        if (!done || !done.ok) { if (done && done.error) plain(done.error); return; }
        dialog.close();
        saved(done.path);
      }) }, "Save…"),
    ] });
  }

  return { open };
})();
window.SaveChat = SaveChat;
