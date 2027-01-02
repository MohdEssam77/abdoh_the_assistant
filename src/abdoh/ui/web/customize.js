/* Customizing Abdoh in place. "Customize" (the sidebar, a page's own button, or Ctrl+Shift+E) leaves
   the window as it is and puts a dashed line around everything you can change: the pages in the
   sidebar, and on the page that's open its name, its cards and your lists. The bar under the page
   has what's for all of Abdoh: Look, Pages, and on Home the cards.

   The lines, the dragging and the names are web/inplace.js; the colours web/looks.js; what's kept
   web/arrange.js. This says what there is to change, and has the bar's panels. All of it is kept with your layout (layout.json), except light or dark: a setting. */
"use strict";

(() => {
  const LOOK = "look", CARDS = "cards", PAGES = "pages";
  let panel = null;  // which one is open over the bar
  const active = () => Boolean(window.InPlace && window.InPlace.active());
  const draw = () => { if (active()) window.InPlace.draw(); };
  const did = (undo) => { if (active()) window.InPlace.did(undo); };

  const look = () => Arrange.value(LOOK).options || {};
  const wear = () => window.Looks.wear(look());
  const isDark = () => getComputedStyle(document.documentElement).colorScheme.includes("dark");

  /* One change of the look, that Undo takes back. The usual one isn't kept at all. */
  function change(options) {
    const before = Arrange.value(LOOK);
    const next = { ...look(), ...options };
    for (const [name, usual] of [["colours", "abdoh"], ["corners", "soft"], ["text", "normal"]]) if (next[name] === usual) delete next[name];
    if (next.colours !== "own") delete next.own;
    did(() => put(before.options || {}));
    put(next);
  }
  function put(options) {
    Arrange.set(LOOK, { options: Object.keys(options).length ? options : undefined });
    wear();
    draw();
  }

  /* ---------- the Look panel ---------- */

  /* A look in small: the frame, the page on it, what you said, Abdoh's voice. */
  function picture(options) {
    const colours = window.Looks.small(options, isDark());
    const style = Object.entries(colours).map(([name, colour]) => `${name}:${colour}`).join(";");
    return el("span", { class: "look-pic", style, "aria-hidden": "true" },
      el("i", { class: "lp-side" }), el("i", { class: "lp-page" }, el("i", { class: "lp-you" }), el("i", { class: "lp-says" }),
        el("i", { class: "lp-voice" }), el("i", { class: "lp-box" })));
  }
  function swatch(id, name, options, on, more) {
    return el("button", { class: `look-swatch${on ? " on" : ""}`, type: "button", "aria-pressed": String(on), "data-look": id, ...more },
      picture(options), el("span", {}, name));
  }
  function choice(label, now, choices, pick) {
    return el("div", { class: "look-row" }, el("b", {}, label),
      el("div", { class: "seg", role: "group", "aria-label": label }, choices.map(([value, name]) =>
        el("button", { class: `seg-btn${value === now ? " on" : ""}`, type: "button", "aria-pressed": String(value === now), "data-choice": value,
          onclick: () => { if (value !== now) pick(value); } }, name))));
  }

  function lookPanel() {
    const now = look();
    const colours = now.colours || "abdoh";
    const mine = now.own || "#3a6cf0";
    const input = el("input", { type: "color", value: mine, "aria-label": "Your own colour" });
    const swatches = Object.entries(window.Looks.LOOKS).map(([id, l]) =>
      swatch(id, l.name, { colours: id }, colours === id, { onclick: () => change({ colours: id }) }));
    const own = el("label", { class: `look-swatch look-own${colours === "own" ? " on" : ""}`, "data-look": "own" },
      picture({ colours: "own", own: mine }), el("span", {}, "Your own"), input);
    // while you try colours the window follows; it's kept (one undo) when you let go
    input.addEventListener("input", () => window.Looks.wear({ ...look(), colours: "own", own: input.value }));
    input.addEventListener("change", () => change({ colours: "own", own: input.value }));
    const theme = (App.settings && App.settings.theme) || "system";
    const words = (table) => Object.entries(table).map(([id, [name]]) => [id, name]);
    return el("div", { class: "look-panel", role: "dialog", "aria-label": "Look" },
      el("div", { class: "look-swatches" }, ...swatches, own),
      el("div", { class: "look-rows" }, choice("Light or dark", theme, [["system", "Like Windows"], ["light", "Light"], ["dark", "Dark"]], async (value) => {
        did(() => setTheme(theme));
        await setTheme(value);
      }),
      choice("Corners", now.corners || "soft", words(window.Looks.CORNERS), (corners) => change({ corners })),
      choice("Text", now.text || "normal", words(window.Looks.TEXT), (text) => change({ text }))),
      el("p", { class: "look-hint" }, fitted < wantedText() ? "The window is too small for text this big. Make it bigger, and the text grows with it."
        : "Or just say it: “make yourself ocean blue”, “bigger text”, “round corners”."));
  }
  async function setTheme(theme) {
    applyTheme(theme);
    store("abdoh.theme", theme);
    await saveSettings({ theme }, true);
    draw();
  }

  /* ---------- the Pages panel ---------- */

  const there = () => NAV.filter((name) => !navButton(name).hidden);
  const FIXED = ["home", "settings"];  // always in the sidebar
  function pagesPanel() {
    const away = Arrange.hidden("sidebar");
    const first = Arrange.option("sidebar", "start", "last");
    const pick = el("select", { class: "input", "aria-label": "Open Abdoh on", "data-choice": "start" }, [["last", "The last page"], ...there().map((name) => [name, pageName(name)])]
      .map(([value, label]) => el("option", { value, selected: value === first }, label)));
    pick.addEventListener("change", () => InPlace.change(["sidebar"], () => Arrange.setOption("sidebar", "start", pick.value)));
    const turn = (name) => InPlace.redraw(["sidebar"], () => InPlace.change(["sidebar"], () => {
      if (!away.delete(name)) away.add(name);
      Arrange.set("sidebar", { hidden: [...away] });
    }));
    return el("div", { class: "look-panel", role: "dialog", "aria-label": "Pages" },
      el("div", { class: "card-picks" }, ...Arrange.arranged(Arrange.value("sidebar").order, NAV).filter((name) => there().includes(name) && !FIXED.includes(name)).map((name) =>
        el("button", { class: `card-pick${away.has(name) ? "" : " on"}`, type: "button", "aria-pressed": String(!away.has(name)), "data-choice": name, onclick: () => turn(name) },
          el("span", { class: "card-icon", html: navButton(name).querySelector("svg").outerHTML }), pageName(name)))),
      el("div", { class: "look-rows" }, el("label", { class: "look-row" }, el("b", {}, "Open Abdoh on"), pick)),
      el("p", { class: "look-hint" }, "Tap a page to show or hide it. In the sidebar you drag them into your order, and the pencil gives one your own name."));
  }

  /* ---------- what you can change ---------- */

  const svgOf = (d) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
  const DROP = svgOf('<path d="M12 3c4 4.6 6 7.8 6 10.5a6 6 0 0 1-12 0C6 10.8 8 7.6 12 3z"/><path d="M9.5 14.5a2.8 2.8 0 0 0 2.5 2.5"/>');
  const SIDE = svgOf('<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M9 4v16M5.8 8.5h.4M5.8 12h.4"/>');
  const CARD = svgOf('<rect x="3" y="3" width="8" height="11" rx="2.5"/><rect x="13" y="3" width="8" height="6" rx="2.5"/><rect x="3" y="16.500" width="8" height="4.500" rx="2"/><rect x="13" y="11.500" width="8" height="9.500" rx="2.5"/>');

  /* The usual words of a title that may have your own now (titled() keeps them). */
  const usualOf = (title, or = "") => ((InPlace.words(title) || {}).usual || or).trim();

  function sidebar() {
    return { place: "sidebar", names: NAV, hide: true, cls: "on-frame", pad: -2,
      items: there().map((name) => ({ name, label: pageName(name), node: navButton(name), title: navButton(name).querySelector("span"), usual: PAGE_NAMES[name],
        fixed: FIXED.includes(name), open: () => showPage(name) })) };
  }
  function pageTitle(page) {
    const node = $(`#page-${page} h1`);
    return node && { place: "sidebar", cls: page === "catalog" ? "on-dark" : "", items: [{ name: page, label: `The page's name, ${pageName(page)}`, node, title: node, usual: usualOf(node, PAGE_NAMES[page]), only: true }] };
  }

  function homeGroups() {
    const title = $("#chat-empty h1"), names = Object.fromEntries(TOP), S = "home.suggestions";
    const own = (list) => InPlace.change([S], () => Arrange.set(S, { zones: list.join("\n") === SUGGESTIONS.join("\n") ? undefined : { own: list } }));
    return [
      { place: "home.top", names: TOP.map(([name]) => name), hide: true, items: TOP.map(([name, label]) => {
        const node = $(`.topbar [data-part="${name}"]`);
        return { name, label: Arrange.label("home.top", name, label), node, title: name === "wakeup" ? null : node.querySelector("span"), usual: names[name] };
      }) },
      { place: "home.top", items: [{ name: "title", label: "The greeting", node: title, title, usual: usualOf(title), only: true }] },
      ...Object.entries(ON_MESSAGES).map(([place, list]) => ({ place, hide: true, pad: 1, items: list.map(([name, label]) =>
        ({ name, label, node: $(`#chat-inner [data-place="${place}"] [data-tool="${name}"]`) })) })),
      { place: "home.box", hide: true, pad: 1, items: AT_BOX.map(([name, label]) => ({ name, label, still: true, node: $(name === "hint" ? "#composer-hint" : "#attach") })) },
      { place: "home.cards", items: window.Cards.shown().map((name) => {
        const node = $(`#home-cards [data-card="${name}"]`);
        return { name, label: window.Cards.called(name), node, title: node && node.querySelector("header h3"), usual: window.Cards.usual(name) };
      }), order: window.Cards.shown, store: window.Cards.keep, remove: window.Cards.toggle },
      { place: S, order: suggestions, store: own, remove: (text) => own(suggestions().filter((t) => t !== text)),
        rename: (was, text) => own([...new Set(was ? suggestions().map((t) => (t === was ? text : t)) : [...suggestions(), text])]),
        items: [...suggestions(), ""].map((text) => {
          const node = [...$("#suggestions").children].find((n) => n.dataset.item === text);
          return { name: text, label: text || "Add your own suggestion", node, title: node, long: 120, fresh: !text, still: !text, fixed: !text };
        }) },
    ];
  }

  function pageGroups(page) {
    const spec = Customize[page], content = $(`#page-${page} .content`);
    if (!spec || !content) return [];
    const parts = spec.parts ? spec.parts() : [];
    const partOf = (name) => content.querySelector(`[data-part="${CSS.escape(name)}"]`);
    return [
      parts.length ? { place: page, hide: spec.hide, items: parts.map((p) => {
        const node = partOf(p.name), title = node && partTitle(node);
        return { name: p.name, label: Arrange.label(page, p.name, p.label), node, title, usual: usualOf(title, p.label), fixed: p.fixed, still: parts.length < 2, pad: node && !node.classList.contains("card") ? 9 : 4,
          fold: node && node.tagName === "DETAILS" ? () => { node.open = !node.open; } : null };
      }) } : null,
      ...(spec.lists ? spec.lists() : []).map(({ within, items, ...list }) => ({ ...list, items: items.map((item) => ({ ...item, still: items.length < 2,
        node: (within ? partOf(within) || content : content).querySelector(`[data-item="${CSS.escape(String(item.name))}"]`) })) })),
    ];
  }

  const groups = () => [sidebar(), ...(App.current === "home" ? homeGroups() : [pageTitle(App.current), ...pageGroups(App.current)])];
  const places = () => [...new Set(groups().filter(Boolean).map((g) => g.place))];

  /* ---------- on and off ---------- */

  const show = (name) => { panel = panel === name ? null : name; draw(); };
  const tool = (id, icon, label) => ({ id, icon, label, on: panel === id, run: () => show(id) });

  async function open(first = null) {
    if (active()) return window.InPlace.close();
    try { await need("inplace.js"); } catch { return toast("Couldn't open that. Try again.", "bad"); }
    if (active()) return;
    if (HomeFind.bar) HomeFind.bar.close(false);
    App.revealed.clear();
    panel = typeof first === "string" ? first : null;
    window.InPlace.open({
      title: "Customize Abdoh", buttons: "#side-customize, .arr-start, #home-customize", groups, redraw: drawAgain,
      resets: () => places().filter((p) => p !== "home.cards"), names: () => places().filter((p) => p === "home.cards"),
      hint: () => "Drag to move, click a name to change it",
      tools: () => [tool(LOOK, DROP, "Look"), App.current === "home" ? tool(CARDS, CARD, "Cards") : null, tool(PAGES, SIDE, "Pages")],
      panel: () => {
        if (panel === CARDS && App.current !== "home") panel = null;
        return panel === LOOK ? lookPanel() : panel === CARDS ? window.Cards.panel() : panel === PAGES ? pagesPanel() : null;
      },
      back: () => { const was = panel; panel = null; if (was) draw(); return Boolean(was); },
      closed: () => {
        panel = null;
        arrangeHome();  // without "Add your own"
        if (Arrange.hidden("sidebar").has(App.current)) showPage("home");
      },
    });
    arrangeHome();
    if (App.current === "home") $("#chat").scrollTop = $("#chat").scrollHeight;  // the last messages show their buttons
    if (Customize[App.current]) pageTools(App.current);
  }

  Keys.add({ id: "customize", group: "Abdoh", label: "Make Abdoh yours: pages, cards and looks", keys: "ctrl+shift+e", run: () => { open(); } });
  /* The text size zooms the page, which the styles for a narrow or a low window don't know: they
     begin that much sooner. And the text is never so big that the smallest layout has no room. */
  const SMALLEST = [760, 540];  // the window's own (ui/app.py)
  let rules = null;
  let fitted = 1;
  const wantedText = () => (window.Looks.TEXT[look().text] || window.Looks.TEXT.normal)[1];
  function fit() {
    const root = document.documentElement;
    const room = Math.max(1, Math.min(innerWidth / SMALLEST[0], innerHeight / SMALLEST[1]));
    const size = Math.min(wantedText(), Math.floor(room * 50) / 50);
    root.style.setProperty("--text-size", String(size));
    if (size === fitted) return;
    fitted = size;
    rules = rules || [...document.styleSheets].flatMap((sheet) => [...sheet.cssRules])
      .filter((rule) => rule.media && /(width|height)/.test(rule.media.mediaText)).map((rule) => [rule, rule.media.mediaText]);
    for (const [rule, text] of rules) rule.media.mediaText = text.replace(/([\d.]+)px/g, (_, px) => `${px * size}px`);
    draw();
  }
  /* Ctrl and +, − or 0: through the same text sizes. */
  function textSize(by) {
    const sizes = Object.keys(window.Looks.TEXT), at = Math.max(0, sizes.indexOf(look().text || "normal"));
    const next = by ? sizes[at + by] || sizes[at] : "normal";
    if (next !== sizes[at]) change({ text: next });
    document.querySelectorAll(".toast.zoomed").forEach((n) => n.remove());
    toast(fitted < wantedText() ? "The window is too small for text this big." : `Text size: ${window.Looks.TEXT[next][0].toLowerCase()}`);
    $("#toasts").lastElementChild.classList.add("zoomed");
  }
  Keys.add(
    { id: "text.bigger", group: "Abdoh", label: "Bigger text", keys: ["ctrl++", "ctrl+="], run: () => textSize(1) },
    { id: "text.smaller", group: "Abdoh", label: "Smaller text", keys: "ctrl+-", run: () => textSize(-1) },
    { id: "text.usual", group: "Abdoh", label: "The usual text size", keys: "ctrl+0", run: () => textSize(0) });

  window.addEventListener("resize", fit);
  // the title bar is outside of the page: the window is told
  let framed = "";
  const QUICK = ["--panel", "--panel-2", "--text", "--muted", "--faint", "--accent", "--on-accent", "--border"];
  window.Looks.onWear((root) => {
    fit();
    const worn = getComputedStyle(root);
    // the quick box (quick.html) wears the same, without asking this page
    store("abdoh.quick", JSON.stringify({
      scheme: root.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"),
      colours: Object.fromEntries(QUICK.map((name) => [name, worn.getPropertyValue(name).trim()])) }));
    const colour = worn.getPropertyValue("--frame").trim();
    if (!App.api || colour === framed || !/^#[0-9a-f]{6}$/i.test(colour)) return;
    framed = colour;
    call("frame_colour", colour);
  });
  window.Studio = { open, wear, did, redraw: draw, active };
})();
