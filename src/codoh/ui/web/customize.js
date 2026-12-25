/* Codoh's window in your order (ABDOH_EPIC_26.md, stories 342 and 342A): what can be arranged, and
   the dialog for it. codoh.js and settings.js show it; codoh/self_layout.py has the same names,
   for your voice. */
"use strict";

window.CodohLayout = (() => {
  // [name, label, icon (codoh.js's), always there]
  const HEAD = [["files", "Files", "file"], ["terminal", "Terminal", "command"], ["run", "Run", "play"], ["branch", "Branch", "branch"], ["changes", "Changed files", "diff"]];
  const PANEL = [["files", "Files", "file"], ["preview", "Preview", "code"], ["changes", "Changes", "diff"], ["history", "History", "clock"]];
  const APP = [["phone", "Phone app", "phone"], ["abdoh", "Abdoh", "link"], ["alerts", "Spoken alerts", "volume"], ["spending", "Spending", "coins"], ["themes", "Themes", "palette"], ["customize", "Customize the window", "arrange", true], ["settings", "Settings", "sliders", true]];
  const BOX = [["model", "Model", "sparkle"], ["access", "Access", "shield"], ["where", "Where it runs", "monitor"], ["effort", "Effort", "gauge"], ["attach", "Attach files", "clip"],
    ["context", "Context", "list"], ["call", "Voice call", "call"], ["mic", "Voice input", "mic"],
    ["usage", "Usage", "gauge"], ["spending", "Spending", "coins"], ["compact", "Compact now", "shrink"], ["skills", "Skills", "sparkle"], ["commands", "Commands", "command"], ["afresh", "Start afresh", "refresh"]];
  const SIDES = { left: ["model", "access", "where", "effort", "attach"], right: ["context", "call", "mic"], menu: ["usage", "spending", "compact", "skills", "commands", "afresh"] };

  const box = () => Arrange.zones("box", SIDES);
  const names = (items) => items.map(([name]) => name);
  /* A place's names in your order, without the hidden ones. */
  const shown = (place, items) => Arrange.list(place, names(items));

  const PLACES = [
    ["head", "Chat header", "What you hide moves into the chat's ⋯ menu.", () => ({ items: HEAD, hide: true })],
    ["panel", "Right panel", "The first one opens first.", () => ({ items: PANEL, hide: true, least: 1 })],
    ["box", "Message box", "Hidden ones go into the box's ⋯ menu; its lines can stand on the bar too.", () => ({ items: BOX, zones: [
      { id: "left", label: "On the left", names: SIDES.left },
      { id: "right", label: "On the right", names: SIDES.right },
      { id: "menu", label: "In the ⋯ menu", names: SIDES.menu, menu: true }] })],
    ["app", "Codoh menu", "The menu next to Codoh's name.", () => ({ items: APP, hide: true })],
    ["settings", "Settings tabs", "", () => ({ items: window.CodohSettings.tabs })],
  ];

  /* The dialog, on one of the places. Every change shows in the window behind it at once. */
  function open(which = "head") {
    let dialog = null, switching = false;
    const tabs = el("div", { class: "cz-tabs", role: "tablist" });
    const slot = el("div", { class: "cz-rows" });
    const show = (place) => {
      const [name, title, lead, make] = PLACES.find((p) => p[0] === place) || PLACES[0];
      switching = true;
      Arrange.stop();
      switching = false;
      tabs.replaceChildren(...PLACES.map(([id, label]) => el("button", { class: `st-tab${id === name ? " active" : ""}`, type: "button", role: "tab",
        "aria-selected": String(id === name), onclick: () => show(id) }, label)));
      const { items, ...how } = make();
      const icon = window.Codoh.icon;
      Arrange.start({ title, lead, into: slot, changed: layoutChanged, done: () => { if (!switching && dialog) dialog.close(); },
        lists: [{ place: name, ...how, items: items.map(([id, label, ic, fixed]) => ({ name: id, label, icon: ic ? icon(ic).innerHTML : "", fixed })) }] });
    };
    dialog = openModal({ title: "Customize the window", body: el("div", { class: "cz" }, tabs, slot),
      onClose: () => { dialog = null; Arrange.stop(); } });
    show(which);
    return dialog;
  }

  return { HEAD, PANEL, APP, BOX, SIDES, box, shown, open };
})();
