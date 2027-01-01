/* Standalone Codoh desktop shell: shared DOM helpers, the theme, the app's status, event polling,
   and immediate boot into window.Codoh (zero Abdoh sidebar). */
"use strict";

/* Omit null/undefined/false children from DOM mutation helpers. */
for (const proto of [Element.prototype, DocumentFragment.prototype]) {
  for (const name of ["append", "prepend", "replaceChildren", "before", "after", "replaceWith"]) {
    const original = proto[name];
    if (typeof original !== "function") continue;
    proto[name] = function (...nodes) {
      return original.apply(this, nodes.filter((n) => n != null && n !== false));
    };
  }
}

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

/* "?pane=<chat>" in a frame: this page is that one chat, beside the window's own (beside.js). It
   talks to Codoh through the page around it (UP), which gets the events and has the rest. */
const PANE = window.parent !== window ? new URLSearchParams(location.search).get("pane") || "" : "";
const UP = PANE ? window.parent : null;

const App = {
  api: null,
  settings: {},
  version: "",
  current: "codoh",
  pages: {},
  voiceOn: true,
  abdohLink: null,
  phoneState: null,
};

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === false || value == null) continue;
    if (key === "class") node.className = value;
    else if (key === "html") node.innerHTML = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat()) {
    if (child == null || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

const PATHS = {
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  check: '<path d="m5 12 5 5L20 7"/>',
  up: '<path d="m6 15 6-6 6 6"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  volume: '<path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="M16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12"/>',
  mute: '<path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="m22 9-6 6M16 9l6 6"/>',
  sliders: '<path d="M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1"/><circle cx="15" cy="6" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="17" cy="18" r="2"/>',
  phone: '<rect x="6" y="2.5" width="12" height="19" rx="2.5"/><path d="M11 18.5h2"/>',
  sparkle: '<path d="M12 3l1.8 4.9L19 9.7l-5.2 1.8L12 16.5l-1.8-5-5.2-1.8 5.2-1.8z"/><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z"/>',
  external: '<path d="M14 4h6v6M20 4l-9 9"/><path d="M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4"/>',
};

function svg(name) {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${PATHS[name] || ""}</svg>`;
}

function store(key, value) {
  try {
    if (value === undefined) return localStorage.getItem(key);
    localStorage.setItem(key, value);
  } catch (e) { /* storage optional */ }
  return null;
}

function toast(text, bad = false) {
  if (UP) { UP.toast(text, bad); return; }
  const host = $("#toasts");
  if (!host) return;
  const node = el("div", { class: bad ? "toast bad" : "toast" }, text);
  host.append(node);
  setTimeout(() => node.remove(), 3400);
}

function openModal({ title, head = null, body, actions = [], wide = false, onClose }) {
  const back = el("div", { class: "modal-back" });
  // the keys come here, not to the chat in the frame that asked for it (beside.js); it gets them back
  const frame = document.activeElement && document.activeElement.tagName === "IFRAME" ? document.activeElement : null;
  if (frame) frame.blur();
  const onKey = (e) => {
    const top = [...document.querySelectorAll(".modal-back")].pop();
    if (e.key === "Escape" && back === top) close();
  };
  function close() {
    back.remove();
    document.removeEventListener("keydown", onKey);
    if (frame && frame.isConnected && document.activeElement === document.body) frame.focus();
    if (onClose) onClose();
  }
  const modal = el(
    "div",
    { class: wide ? "modal wide" : "modal", role: "dialog", "aria-modal": "true" },
    el(
      "div",
      { class: "modal-head" },
      el("h2", {}, title), head,
      el("button", { class: "icon-btn", type: "button", title: "Close", html: svg("x"), onclick: close })
    ),
    el("div", { class: "modal-body" }, body),
    actions.length ? el("div", { class: "modal-foot" }, actions) : null
  );
  back.append(modal);
  back.addEventListener("mousedown", (e) => { if (e.target === back) close(); });
  document.addEventListener("keydown", onKey);
  document.body.append(back);
  const first = modal.querySelector("input:not([data-later]), select, textarea");
  // not when you clicked into another box meanwhile: the cursor stays where you put it
  if (first) setTimeout(() => { if (!modal.contains(document.activeElement)) first.focus(); }, 30);
  return { close, modal };
}

function confirmBox(text, okLabel = "OK", danger = false) {
  return new Promise((resolve) => {
    let answered = false;
    const answer = (value) => {
      if (!answered) { answered = true; resolve(value); }
      dialog.close();
    };
    const dialog = openModal({
      title: "Are you sure?",
      body: el("p", { style: "margin:0" }, text),
      actions: [
        el("div", { class: "spacer" }),
        el("button", { class: "btn", type: "button", onclick: () => answer(false) }, "Cancel"),
        el("button", { class: danger ? "btn danger-fill" : "btn primary", type: "button", onclick: () => answer(true) }, okLabel),
      ],
      onClose: () => { if (!answered) { answered = true; resolve(false); } },
    });
  });
}

/* One line of text (a new name): the text, or null when cancelled. */
function promptBox(title, value = "", okLabel = "Save") {
  return new Promise((resolve) => {
    const input = el("input", { class: "input", type: "text", maxlength: "60", value });
    let done = false;
    const finish = (v) => { if (!done) { done = true; resolve(v); dialog.close(); } };
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") finish(input.value.trim()); });
    const dialog = openModal({ title, body: input,
      actions: [el("div", { class: "spacer" }), el("button", { class: "btn", type: "button", onclick: () => finish(null) }, "Cancel"),
        el("button", { class: "btn primary", type: "button", onclick: () => finish(input.value.trim()) }, okLabel)],
      onClose: () => { if (!done) { done = true; resolve(null); } } });
  });
}

async function call(name, ...args) {
  if (!App.api || typeof App.api[name] !== "function") {
    console.warn("API method unavailable:", name);
    return null;
  }
  try {
    return await App.api[name](...args);
  } catch (e) {
    console.error(name, e);
    toast(`Something went wrong (${name}).`, true);
    return null;
  }
}

function registerPage(name, handlers) {
  App.pages[name] = handlers;
}

function showPage(name) {
  App.current = name;
  const page = App.pages[name];
  if (page && page.show) page.show();
}

function applyTheme(theme) {
  App.wanted = theme || "system";  // a custom theme not known yet is worn once it is
  App.theme = CodohThemes.apply(theme);
  store("codoh.theme", App.wanted);
  if (window.CodohBeside) window.CodohBeside.event(["setting_changed", { key: "theme", value: App.wanted }]);
}

/* The user's own themes changed (an AI is making one): show it now. */
function customThemes(list) {
  App.themeChats = Object.fromEntries((list || []).filter((t) => t && t.chat).map((t) => [t.id, t.chat]));
  CodohThemes.register(list);
  applyTheme(App.wanted);
  if (window.CodohSettings && window.CodohSettings.onThemes) window.CodohSettings.onThemes();
}

/* Lazy Mermaid renderer compatible with codoh.js's Board.draw("mermaid", src) hook. */
let _mermaidPromise = null;
let _mermaidSeq = 0;
function _loadMermaid() {
  if (window.mermaid) return Promise.resolve(window.mermaid);
  if (_mermaidPromise) return _mermaidPromise;
  _mermaidPromise = new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = "vendor/mermaid/mermaid.min.js";
    s.onload = () => (window.mermaid ? resolve(window.mermaid) : reject(new Error("Mermaid unavailable")));
    s.onerror = () => reject(new Error("Couldn't load Mermaid"));
    document.head.append(s);
  });
  return _mermaidPromise;
}

const _SVG_NS = "http://www.w3.org/2000/svg";
const _SVG_TAGS = new Set([
  "svg", "g", "defs", "title", "desc", "path", "rect", "circle", "ellipse", "line", "polyline",
  "polygon", "text", "tspan", "textPath", "marker", "linearGradient", "radialGradient", "stop",
  "clipPath", "mask", "pattern", "symbol", "use", "style",
]);
const _SVG_ATTRS = new Set([
  "id", "class", "x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "rx", "ry", "fx", "fy",
  "width", "height", "viewBox", "preserveAspectRatio", "d", "points", "transform", "fill",
  "fill-opacity", "fill-rule", "stroke", "stroke-width", "stroke-opacity", "stroke-dasharray",
  "stroke-dashoffset", "stroke-linecap", "stroke-linejoin", "stroke-miterlimit", "opacity",
  "font-size", "font-family", "font-weight", "font-style", "text-anchor", "dominant-baseline",
  "alignment-baseline", "baseline-shift", "dx", "dy", "rotate", "letter-spacing", "word-spacing",
  "text-decoration", "marker-start", "marker-mid", "marker-end", "markerWidth", "markerHeight",
  "refX", "refY", "orient", "markerUnits", "offset", "stop-color", "stop-opacity",
  "gradientUnits", "gradientTransform", "spreadMethod", "clip-path", "clipPathUnits",
  "clip-rule", "mask", "maskUnits", "maskContentUnits", "patternUnits", "patternContentUnits",
  "patternTransform", "visibility", "display", "vector-effect", "pathLength", "startOffset",
  "textLength", "lengthAdjust", "style", "href", "xlink:href", "role", "version", "overflow",
  "color", "paint-order", "shape-rendering", "text-rendering",
]);
const _BAD_SVG_VAL = /\\|javascript:|vbscript:|data:|expression\s*\(|@import|url\s*\(\s*(?!['"]?#)/i;

function _cleanMermaidSvg(node) {
  if (!node || !_SVG_TAGS.has(node.localName)) return null;
  if (node.localName === "style") {
    const css = node.textContent || "";
    if (_BAD_SVG_VAL.test(css)) return null;
    const style = document.createElementNS(_SVG_NS, "style");
    style.textContent = css;
    return style;
  }
  const copy = document.createElementNS(_SVG_NS, node.localName);
  for (const a of Array.from(node.attributes || [])) {
    const lower = a.name.toLowerCase();
    if (a.name.startsWith("xmlns") || lower.startsWith("on")) continue;
    if (!_SVG_ATTRS.has(a.name) && !lower.startsWith("aria-")) continue;
    if ((lower === "href" || lower === "xlink:href") && !String(a.value).startsWith("#")) continue;
    if (_BAD_SVG_VAL.test(String(a.value))) continue;
    if (a.name === "xlink:href") copy.setAttributeNS("http://www.w3.org/1999/xlink", "xlink:href", a.value);
    else copy.setAttribute(a.name, a.value);
  }
  for (const child of Array.from(node.childNodes)) {
    if (child.nodeType === 3) copy.append(document.createTextNode(child.nodeValue));
    else if (child.localName === "switch") {  // a journey's words: HTML, or the same as text
      const text = Array.from(child.children).find((c) => c.localName === "text");
      const kept = text && _cleanMermaidSvg(text);
      if (kept) { kept.removeAttribute("class"); copy.append(kept); }  // (its class fills it like the box)
    } else if (child.nodeType === 1) {
      const kept = _cleanMermaidSvg(child);
      if (kept) copy.append(kept);
    }
  }
  return copy;
}

window.Board = {
  async draw(kind, source) {
    if (String(kind).toLowerCase() !== "mermaid") throw new Error("Unsupported diagram kind");
    const m = await _loadMermaid();
    const dark =
      document.documentElement.getAttribute("data-theme") === "dark" ||
      (!document.documentElement.getAttribute("data-theme") &&
        window.matchMedia &&
        window.matchMedia("(prefers-color-scheme: dark)").matches);
    m.initialize({
      startOnLoad: false,
      securityLevel: "strict",
      htmlLabels: false,
      flowchart: { htmlLabels: false },
      secure: ["secure", "securityLevel", "startOnLoad", "maxTextSize", "maxEdges", "themeCSS", "htmlLabels"],
      theme: dark ? "dark" : "default",
    });
    const id = `codoh-mmd-${++_mermaidSeq}`;
    const { svg: markup } = await m.render(id, String(source || ""));
    const parsed = new DOMParser().parseFromString(markup, "image/svg+xml");
    const clean = _cleanMermaidSvg(parsed.documentElement);
    if (!clean) throw new Error("Mermaid produced an unsafe diagram");
    return clean;
  },
};

/* ----- What the menu next to "Codoh" shows (codoh.js appMenu): asked at the start, when the menu
   opens and after Settings, not all the time (asking starts Tailscale's program, twice) ----- */

async function refreshShellStatus() {
  const [link, phone] = await Promise.all([
    call("abdoh_link_state"),
    call("phone_state"),
  ]);
  if (link) App.abdohLink = link;
  if (phone) App.phoneState = phone;
  if (window.Codoh) window.Codoh.statusChanged();
}

async function toggleVoice() {
  const next = !App.voiceOn;
  const res = await call("set_voice_notify", next);
  if (!res || !res.ok) return;
  App.voiceOn = next;
  toast(next ? "Spoken alerts are on." : "Spoken alerts are muted.");
}

function openSettings(tab = "ai") {
  if (UP) { UP.openCodohSettings(tab); return; }
  if (window.CodohSettings && typeof window.CodohSettings.open === "function") {
    window.CodohSettings.open(tab);
  } else {
    toast("Settings drawer is loading…");
  }
}
window.openCodohSettings = openSettings;

/* A toast with Undo, for what can be taken back. */
function undoToast(text, undo) {
  if (UP) { UP.undoToast(text, undo); return; }
  const host = $("#toasts");
  if (!host) return;
  const node = el("div", { class: "toast with-action" }, el("span", {}, text),
    el("button", { class: "btn small", type: "button", onclick: () => { node.remove(); undo(); } }, "Undo"));
  host.append(node);
  setTimeout(() => node.remove(), 9000);
}

/* Your layout changed (arranging, by voice): what shows it is drawn again. */
/* The text size, kept with your layout: the window's own zoom (ABDOH_EPIC_27.md). */
const textPercent = () => Number((Arrange.value("look").options || {}).text) || 100;
async function textSize(by) {
  const percent = await call("text_size", by);
  if (!percent) return;
  document.querySelectorAll(".toast.zoomed").forEach((n) => n.remove());
  toast(`Text size ${percent} %`);
  $("#toasts").lastElementChild.classList.add("zoomed");
}

function layoutChanged() {
  if (window.Codoh && window.Codoh.layoutChanged) window.Codoh.layoutChanged();
  if (window.CodohSettings && window.CodohSettings.layoutChanged) window.CodohSettings.layoutChanged();
}

/* ----- What happens in Codoh ----- */

const FOR_PANE = new Set(["layout", "shortcuts", "themes", "voice", "page_settings"]);  // the list of chats goes with codoh.js

function onShellEvent([kind, value]) {
  if (window.CodohBeside && FOR_PANE.has(kind)) window.CodohBeside.event([kind, value]);
  if (kind === "codoh_open" && window.Codoh && window.Codoh.open) {
    window.Codoh.open(value || "");
  } else if (kind === "codoh_beside" && window.Codoh && window.Codoh.beside) {
    window.Codoh.beside(value);
  } else if (kind === "chats" && window.Codoh && window.Codoh.chatsChanged) {
    window.Codoh.chatsChanged();
  } else if (kind === "call" && window.CodohCall) {
    window.CodohCall.onEvent(value);
  } else if (kind === "voice") {
    App.voiceOn = Boolean(value);
  } else if (kind === "devices" && window.CodohSettings && window.CodohSettings.onDevices) {
    window.CodohSettings.onDevices();
  } else if (kind === "layout") {
    if (Arrange.changed(value)) layoutChanged();
  } else if (kind === "shortcuts") {
    Keys.wear(value);
    if (typeof Shortcuts !== "undefined") Shortcuts.redraw();
  } else if (kind === "themes") {
    customThemes(value);
  } else if (kind === "setting_changed" && value && value.key === "theme") {
    applyTheme(value.value);
  } else if (kind === "say") {
    toast(value);
  } else if (kind === "page_settings") {
    App.settings = { ...App.settings, ...value };
    window.CodohFold.look();
    if (window.Codoh) window.Codoh.settingsChanged();
  } else if (kind === "settings" && window.CodohSettings) {
    window.CodohSettings.onSettings();
  } else if (kind === "download" && window.CodohSettings && window.CodohSettings.onDownload) {
    window.CodohSettings.onDownload(value);
  } else if (kind === "update" && window.CodohSettings && window.CodohSettings.onUpdate) {
    window.CodohSettings.onUpdate(value);
  }
}

/* The call waits in Codoh until something happens: it's here at once, and a quiet Codoh costs
   nothing. */
const EVENTS_WAIT = 20;  // seconds
let nextListen = 0;

async function listen() {
  nextListen = 0;
  let failed = false;
  try {
    for (const event of await App.api.poll(EVENTS_WAIT)) {
      try { onShellEvent(event); } catch (e) { console.error("event", event && event[0], e); }
    }
  } catch (e) {
    console.error("poll", e);
    failed = true;
  }
  nextListen = setTimeout(listen, failed || document.hidden ? 1000 : 60);
}

document.addEventListener("visibilitychange", () => {  // opened: what came meanwhile, now
  if (!document.hidden && nextListen) { clearTimeout(nextListen); listen(); }
});

/* ----- Boot sequence ----- */

function waitForApi() {
  const has = UP || window;
  // pywebview puts its api there empty first, then fills it and says it's ready
  const ready = () => has.pywebview && has.pywebview.api && has.pywebview.api.app_info && has.pywebview.api;
  if (ready()) return Promise.resolve(ready());
  return new Promise((resolve) => {
    const done = () => { if (ready()) { clearInterval(timer); resolve(ready()); } };
    const timer = setInterval(done, 80); // in case it said so before this listened
    window.addEventListener("pywebviewready", done);
  });
}

/* Whether you're in Codoh now, in this page or in the chat beside it: going from one to the other
   takes the focus from the first before the second has it. */
let inFocus = null;
function tellFocus() {
  if (UP) { UP.CodohShell.tellFocus(); return; }
  setTimeout(() => {
    if (document.hasFocus() === inFocus) return;
    inFocus = document.hasFocus();
    call("window_focused", inFocus);
  });
}

async function bootShell() {
  // the window says which theme it is (?theme=), so the page doesn't start in another one
  applyTheme(new URLSearchParams(location.search).get("theme") || store("codoh.theme") || "system");

  App.api = await waitForApi();

  const [info, settings, mine, layout, shortcuts] = await Promise.all([
    call("app_info"),
    call("get_settings"),
    call("themes_custom"),
    call("layout"),
    call("shortcuts"),
  ]);
  Keys.wear(shortcuts);
  Arrange.setup({ view: layout, save: (place, value) => call("layout_save", place, value) });
  if (mine && mine.ok) CodohThemes.register(mine.themes);
  if (info && info.version) {
    App.version = info.version;
  }
  if (settings) {
    App.settings = settings;
    App.voiceOn = Boolean(settings.voice_notify);
    applyTheme(settings.theme || "system");
  }

  Keys.add(
    { id: "text.bigger", group: "Codoh", label: "Bigger text", keys: ["ctrl++", "ctrl+="], run: () => { textSize(1); } },
    { id: "text.smaller", group: "Codoh", label: "Smaller text", keys: "ctrl+-", run: () => { textSize(-1); } },
    { id: "text.usual", group: "Codoh", label: "The usual text size", keys: "ctrl+0", run: () => { textSize(0); } },
    { id: "settings", group: "Codoh", label: "Settings", keys: "ctrl+,", run: () => { openSettings("ai"); } },
    { id: "shortcuts", group: "Codoh", label: "All shortcuts", keys: "ctrl+/", run: () => { openSettings("shortcuts"); } });

  window.addEventListener("focus", tellFocus);
  window.addEventListener("blur", tellFocus);
  if (UP) { showPage("codoh"); return; }  // the rest is the page's around it

  // Codoh stays open for days: it looks for a newer version now and then (GitHub is asked once a day at most)
  setTimeout(lookForUpdate, new URLSearchParams(location.search).has("update") ? 0 : 5000);
  setInterval(lookForUpdate, 6 * 3600 * 1000);

  await call("page_shown", "codoh");
  showPage("codoh");
  refreshShellStatus();
  listen();
}

/* A newer Codoh is out: the line under Codoh's name and its menu say so, and Settings → General
   installs it. */
async function lookForUpdate() {
  const found = await call("check_update", false);
  if (!found || !found.available || (App.update && App.update.version === found.version)) return;
  App.update = found;
  if (window.CodohSettings) window.CodohSettings.setUpdate(found);
  if (window.Codoh) window.Codoh.updateFound();
}

window.CodohShell = {
  tellFocus,
  onEvent: onShellEvent,
  applyTheme,
  customThemes,
  refreshStatus: refreshShellStatus,
  openSettings,
};

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", bootShell, { once: true });
} else {
  bootShell();
}
