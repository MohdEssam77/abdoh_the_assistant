/* Customizing Abdoh in place. "Customize" (the sidebar, or Ctrl+Shift+E) lifts the page and shows a
   bar under it, on the frame: Look, Pages, and what this page has of its own. You see every change
   on the real window at once, and Undo takes back one after the other.

   The colours are in web/looks.js, the arranging in web/arrange.js; this is the bar and the Look
   panel. All of it is kept with your layout (layout.json), except light or dark: a setting. */
"use strict";

(() => {
  const LOOK = "look", CARDS = "cards";
  let bar = null;
  let panel = null;
  let undos = [];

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
  function did(undo) { undos.push(undo); if (bar) draw(); }
  function undo() {
    const last = undos.pop();
    if (last) last();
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

  /* ---------- the bar ---------- */

  const tool = (name, icon, label, onclick, on = false) =>
    el("button", { class: `studio-tool${on ? " on" : ""}`, type: "button", "data-tool": name, "aria-expanded": name === LOOK || name === CARDS ? String(on) : null, onclick },
      el("span", { html: icon, style: "display:contents" }), label);
  const DROP = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3c4 4.6 6 7.8 6 10.5a6 6 0 0 1-12 0C6 10.8 8 7.6 12 3z"/><path d="M9.5 14.5a2.8 2.8 0 0 0 2.5 2.5"/></svg>';

  const PAGES = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="3"/><path d="M9 4v16M5.8 8.5h.4M5.8 12h.4"/></svg>';

  const CARD = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="8" height="11" rx="2.5"/><rect x="13" y="3" width="8" height="6" rx="2.5"/><rect x="3" y="16.5" width="8" height="4.5" rx="2"/><rect x="13" y="11.5" width="8" height="9.5" rx="2.5"/></svg>';
  const show = (name) => { panel = panel === name ? null : name; draw(); };

  function draw() {
    if (!bar) return;
    const held = document.activeElement && bar.contains(document.activeElement)
      && (document.activeElement.dataset.look || document.activeElement.dataset.choice || document.activeElement.dataset.tool);
    const page = App.current;
    const own = page === "home" || (window.Customizing && window.Customizing.can(page));
    const tools = el("div", { class: "studio-bar", role: "toolbar", "aria-label": "Customize Abdoh" },
      tool(LOOK, DROP, "Look", () => show(LOOK), panel === LOOK),
      page === "home" ? tool(CARDS, CARD, "Cards", () => show(CARDS), panel === CARDS) : null,
      tool("pages", PAGES, "Pages", () => leaveTo(customizeSidebar)),
      own ? tool("page", Arrange.icon("arrange"), page === "home" ? "Home" : pageName(page), () => leaveTo(() => (page === "home" ? customizeHome() : customizePage(page)))) : null,
      el("span", { class: "studio-gap" }),
      el("button", { class: "btn small", type: "button", "data-tool": "undo", disabled: !undos.length, title: "Ctrl+Z", onclick: undo }, "Undo"),
      el("button", { class: "btn small primary", type: "button", "data-tool": "done", onclick: close }, "Done"));
    bar.replaceChildren(...[panel === LOOK ? lookPanel() : panel === CARDS ? window.Cards.panel() : null, tools].filter(Boolean));
    const again = held && bar.querySelector(`[data-look="${held}"], [data-choice="${held}"], [data-tool="${held}"]`);
    if (again) again.focus({ preventScroll: true });
  }

  /* Pages and a page's own parts are arranged where they are: the bar makes room for that. */
  function leaveTo(arrange) { close(); arrange(); }

  function keys(e) {
    if (e.key === "Escape" && !document.querySelector(".modal-back")) {
      e.preventDefault();
      e.stopPropagation();
      if (panel) { panel = null; draw(); } else close();
    } else if (e.key.toLowerCase() === "z" && e.ctrlKey && !e.shiftKey && !/^(INPUT|TEXTAREA)$/.test(e.target.tagName)) {
      e.preventDefault();
      undo();
    }
  }

  function open(first = LOOK) {
    if (bar) return close();
    if (Arrange.active()) Arrange.stop();
    undos = [];
    panel = first;
    bar = el("div", { class: "studio" });
    document.body.append(bar);
    document.body.classList.add("customizing");
    window.Cards.draw();  // with their grips
    document.addEventListener("keydown", keys, true);
    draw();
    bar.querySelector("[data-tool]").focus({ preventScroll: true });
  }
  function close() {
    if (!bar) return;
    bar.remove();
    bar = panel = null;
    document.body.classList.remove("customizing");
    window.Cards.draw();
    document.removeEventListener("keydown", keys, true);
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
  window.Studio = { open, close, wear, did, redraw: draw, active: () => !!bar };
})();
