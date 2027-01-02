/* Codoh's window in your order (ABDOH_EPIC_26.md, stories 342 and 342A): what can be arranged, and
   how: on the window itself, with a dashed line around everything you can move, name or hide
   (web/inplace.js). codoh.js and settings.js show it; codoh/self_layout.py has the same names, for
   your voice. */
"use strict";

window.CodohLayout = (() => {
  // [name, label, icon (codoh.js's), always there]
  const HEAD = [["files", "Files", "file"], ["terminal", "Terminal", "command"], ["run", "Run", "play"], ["branch", "Branch", "branch"], ["changes", "Changed files", "diff"]];
  const PANEL = [["files", "Files", "file"], ["preview", "Preview", "code"], ["changes", "Changes", "diff"], ["history", "History", "clock"], ["side", "Side", "bubble"]];
  const APP = [["phone", "Phone app", "phone"], ["abdoh", "Abdoh", "link"], ["alerts", "Spoken alerts", "volume"], ["tools", "Tools", "wrench"], ["spending", "Spending", "coins"], ["themes", "Themes", "palette"], ["customize", "Customize the window", "arrange", true], ["settings", "Settings", "sliders", true]];
  const BOX = [["model", "Model", "sparkle"], ["access", "Access", "shield"], ["where", "Where it runs", "monitor"], ["effort", "Effort", "gauge"], ["attach", "Attach files", "clip"],
    ["route", "Where a message goes while it works", "sparkle"], ["agents", "Agent map", "agents"], ["context", "Context", "list"], ["improve", "Improve the prompt", "wand"], ["call", "Voice call", "call"], ["mic", "Voice input", "mic"],
    ["usage", "Usage", "gauge"], ["spending", "Spending", "coins"], ["compact", "Compact now", "shrink"], ["skills", "Skills", "sparkle"], ["commands", "Commands", "command"], ["afresh", "Start afresh", "refresh"]];
  // on a message, when the mouse is on it (codoh.js: ON_IT)
  const MINE = [["edit", "Edit from here", "pencil"], ["fork", "Fork from here", "branch"], ["prompt", "Save as a prompt", "bookmark"], ["copy", "Copy", "copy"]];
  const ANSWER = [["reply", "Reply", "quote"], ["here", "Reply here", "bubble"], ["react", "React", "smile"], ["fork", "Fork from here", "branch"], ["copy", "Copy", "copy"]];
  const REPLY_BOX = [["do", "Do this", "check"], ["move", "Move to the chat", "quote"], ["copy", "Copy", "copy"], ["delete", "Delete", "trash"]];
  // what only shows or doesn't, where it is (codoh.js: PARTS)
  const DONE = [["time", "How long it took", "clock"], ["files", "Changed files", "diff"], ["fork", "Fork from here", "branch"]];
  const SAID = [["picture", "Picture", "sparkle"], ["name", "Name", "sparkle"]];
  const CHATS = [["logo", "Logo", "sparkle"], ["time", "Time", "clock"], ["draft", "Draft", "pencil"], ["new", "New chat in a project", "plus"], ["needs", "What needs you", "clock"], ["arrange", "Pin and reorder projects", "arrange"],
    ["line", "Your coding assistant", "sparkle"], ["search", "Search chats", "search"], ["stored", "Archived", "box"], ["open", "Open a folder", "folder"]];
  const TOP = [["folder", "Folder", "folder"], ["find", "Find in this chat", "search"], ["ideas", "Ideas in a new chat", "sparkle"]];
  const SCM = [["repos", "Repositories", "folder"], ["fetch", "Fetch", "refresh"], ["ai", "Write the message with AI", "sparkle"]];
  const SIDES = { left: ["model", "access", "where", "effort", "attach"], right: ["route", "agents", "context", "improve", "call", "mic"], menu: ["usage", "spending", "compact", "skills", "commands", "afresh"] };

  const box = () => Arrange.zones("box", SIDES);
  const names = (items) => items.map(([name]) => name);
  /* A place's names in your order, without the hidden ones. */
  const shown = (place, items) => Arrange.list(place, names(items));

  /* ---------- customizing the window itself ---------- */

  const active = () => Boolean(window.InPlace && window.InPlace.active());
  const RENAMED = { mine: [], answer: [], reply_box: [], done: [], said: [], chats: [], scm: [], top: [], head: ["files", "terminal", "run"], app: ["phone", "abdoh", "tools", "spending", "themes", "customize", "settings"] };  // the others say how something is now

  /* The bar's two sides meet in the middle of the room between them. */
  function side(which) {
    const bar = $("#cx-bar"), gap = bar && bar.querySelector(":scope > .spacer");
    if (!gap) return null;
    const b = bar.getBoundingClientRect(), g = gap.getBoundingClientRect(), middle = (g.left + g.right) / 2;
    return { top: b.top, bottom: b.bottom, left: which === "left" ? b.left : middle, right: which === "left" ? middle : b.right };
  }

  function groups() {
    const { arranging, icon } = window.Codoh, settings = window.CodohSettings.tabBar();
    const items = (place, list, node, more = () => ({})) => list.map(([name, usual, , fixed]) => {
      const there = node(name), named = !RENAMED[place] || RENAMED[place].includes(name);
      return { name, usual, fixed, label: Arrange.label(place, name, usual), node: there, title: named ? there : null, ...more(name, there) };
    });
    const menu = arranging.menu();
    if (settings) return [{ place: "settings", pad: 1, items: items("settings", window.CodohSettings.tabs, (name) => settings.querySelector(`[data-item="${name}"]`), (name, node) => ({ open: () => node.click() })) }];
    if (menu) return [{ place: "app", hide: true, pad: -1, items: items("app", APP, (name) => menu.querySelector(`[data-item="${name}"]`), (name, node) => ({ title: node && RENAMED.app.includes(name) ? node.querySelector("b") : null })) }];
    const simple = (place, list, there = true) => (there ? { place, hide: true, pad: 1, items: items(place, list, (name) => arranging.part(place, name), () => ({ still: true })) } : null);
    return [
      arranging.projects(),
      arranging.hiddenProjects(),
      simple("chats", CHATS),
      simple("top", TOP, arranging.chat()),
      simple("said", SAID, arranging.chat()),
      simple("done", DONE, arranging.chat()),
      simple("scm", SCM, arranging.panel()),
      arranging.chat() ? { place: "head", hide: true, pad: 1, items: items("head", HEAD, (name) => $(`.cx-head [data-part="${name}"]`)) } : null,
      ...[["mine", MINE], ["answer", ANSWER], ["reply_box", REPLY_BOX]].map(([place, list]) => (arranging.chat() ? { place, hide: true, pad: 1, items: items(place, list, (name) => arranging.tool(place, name)) } : null)),
      arranging.panel() ? { place: "panel", hide: true, least: 1, pad: 1, items: items("panel", PANEL, (name) => $(`.cx-insp-tab[data-tab="${name}"]`), (name) => ({ open: () => arranging.openPanel(name) })) } : null,
      arranging.chat() ? { place: "box", pad: 1, items: BOX.map(([name, label, ic]) => ({ name, label, icon: icon(ic).innerHTML, node: arranging.pill(name) })),
        zones: [{ id: "left", names: SIDES.left, rect: () => side("left") }, { id: "right", names: SIDES.right, rect: () => side("right") }, { id: "menu", names: SIDES.menu, menu: true }],
        tray: { anchor: $(".cx-composer .cx-box"), label: "In the ⋯ menu: drag what you want onto the bar, or from the bar in here" } } : null,
    ];
  }
  const KEPT = ["projects"];  // Reset leaves your pins and hidden projects alone

  async function open() {
    if (UP) { UP.CodohLayout.open(); return; }  // the chat beside: the whole window's
    if (active()) { window.InPlace.close(); return; }
    try { await need("inplace.js"); } catch { toast("Couldn't open that. Try again.", true); return; }
    if (active()) return;
    const { arranging } = window.Codoh, settings = () => window.CodohSettings.tabBar();
    const closeSettings = () => window.CodohSettings.close();
    window.InPlace.open({
      title: "Customize Codoh", lock: true, groups,
      redraw: () => { layoutChanged(); if (arranging.menu()) arranging.openMenu(); },
      resets: () => groups().filter((g) => g && !KEPT.includes(g.place)).map((g) => g.place),
      hint: () => (settings() || arranging.chat() ? "Drag to move, click a name to change it" : "Open a chat to change its buttons too"),
      tools: () => [
        arranging.chat() && !settings() ? { id: "panel", icon: iconOf("side"), label: "Right panel", on: arranging.panel(), title: "Open or close the panel, to change its tabs", run: () => { arranging.closeMenu(); arranging.togglePanel(); again(); } } : null,
        settings() ? null : { id: "menu", icon: iconOf("dots"), label: "Codoh menu", on: Boolean(arranging.menu()), run: () => { if (arranging.menu()) arranging.closeMenu(); else arranging.openMenu(); again(); } },
        { id: "settings", icon: iconOf("sliders"), label: "Settings tabs", on: Boolean(settings()), run: async () => { arranging.closeMenu(); if (settings()) closeSettings(); else await openCodohSettings(); again(); } },
        { id: "themes", icon: iconOf("palette"), label: "Themes", title: "Colours: your themes, in Settings", run: () => { window.InPlace.close(); openCodohSettings("themes"); } },
      ],
      over: () => Boolean(settings()),
      back: (click) => {
        const dialog = settings() && settings().closest(".modal"), r = dialog && dialog.getBoundingClientRect();
        if (dialog && click && click.clientX > r.left && click.clientX < r.right && click.clientY > r.top && click.clientY < r.bottom) return true;
        const was = Boolean(dialog || arranging.menu());
        if (dialog) closeSettings();
        arranging.closeMenu();
        if (was) again();
        return was;
      },
      closed: () => { arranging.closeMenu(); layoutChanged(); },
    });
    layoutChanged();
  }
  const iconOf = (name) => window.Codoh.icon(name).innerHTML;
  const again = () => { window.InPlace.look(); window.InPlace.draw(); };

  return { HEAD, PANEL, APP, BOX, MINE, ANSWER, REPLY_BOX, DONE, SAID, CHATS, SCM, TOP, SIDES, box, shown, open, active };
})();
