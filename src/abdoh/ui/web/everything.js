/* Ctrl+K in Abdoh (story 358): the pages, your commands, modes, roles and lamps, the settings, and
   always at the end: ask Abdoh what you typed. Loaded with the first Ctrl+K. */
"use strict";

window.Everything = (() => {
  const KINDS = { page: "Page", yours: "My page", command: "Command", mode: "Mode", role: "Act as", lamp: "Lamp", setting: "Setting", ask: "Ask" };
  const ICON = { command: "run", mode: "mode", role: "role", lamp: "lamp", setting: "sliders", ask: "say" };

  function pages() {
    return $$(".nav button[data-page]").map((b) => {
      const name = b.dataset.page, title = (b.querySelector("span") || b).textContent.trim();
      return { kind: "page", title, line: b.title === title ? "" : b.title, picture: b.querySelector("svg").outerHTML, run: () => showPage(name) };
    });
  }

  /* A command with a gap ("search youtube for {query}") needs your words first. */
  function command({ name, trigger }) {
    const gap = trigger.indexOf("{");
    const run = gap < 0 ? () => { showPage("home"); call("run_command", name); }
      : () => { showPage("home"); Box.put(trigger.slice(0, gap)); $("#prompt").focus(); };
    return { kind: "command", title: name, line: `“${trigger}”`, also: trigger, run };
  }

  /* Your pages only once you type: with many, no command would be among the first lines. */
  async function more(add) {
    window.MyPages.list().then((cards) => add(cards.map((c) => ({ kind: "yours", typed: true, title: c.title, line: [c.about, ...(c.tags || [])].filter(Boolean).join(" · "), face: c.icon, run: () => window.MyPages.open(c.id) }))));
    const got = await call("everything");
    if (!got) return;
    add([
      ...got.commands.map(command),
      ...got.modes.map((name) => (name === got.mode
        ? { kind: "mode", title: `${name} off`, line: "It's on now", run: () => call("end_mode") }
        : { kind: "mode", title: name, line: "Switch it on", run: () => call("activate_mode", name) })),
      ...got.roles.map((name) => (name === got.role
        ? { kind: "role", title: `Stop acting as ${name}`, line: "It's on now", run: () => call("stop_role") }
        : { kind: "role", title: name, line: "Act as this", run: () => { showPage("home"); call("start_role", name); } })),
      ...got.lamps.flatMap((name) => ["on", "off"].map((how) => ({ kind: "lamp", title: `${name} ${how}`, typed: true,
        run: async () => { const done = await call("set_lamp", name, how); toast(done && done.ok ? `${name} is ${how}.` : (done && done.error) || "That lamp doesn't answer.", !(done && done.ok)); } }))),
      ...got.settings.map((s) => ({ kind: "setting", title: s.label, line: [s.section, s.help].filter(Boolean).join(" · "), also: s.help, typed: true,
        run: () => { showPage(s.page); setTimeout(() => showSetting(s.section, s.label), 250); } })),
    ]);
  }

  const open = () => Palette.open({
    placeholder: "Search, or ask Abdoh…", kinds: KINDS, order: Object.keys(KINDS), entries: pages(), later: more,
    icon: (kind, one) => el("span", { class: "cx-ico", html: one.face ? null : one.picture || svg(ICON[kind] || "say") }, one.face || null),
    last: (typed) => ({ kind: "ask", title: `Ask Abdoh: “${typed}”`, run: () => { showPage("home"); sendText(typed); } }),
  });
  return { open };
})();
