/* Standalone Codoh desktop shell: shared DOM helpers, theme sync, topbar status, event polling,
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
  const host = $("#toasts");
  if (!host) return;
  const node = el("div", { class: bad ? "toast bad" : "toast" }, text);
  host.append(node);
  setTimeout(() => node.remove(), 3400);
}

function openModal({ title, body, actions = [], wide = false, onClose }) {
  const back = el("div", { class: "modal-back" });
  const onKey = (e) => {
    const top = [...document.querySelectorAll(".modal-back")].pop();
    if (e.key === "Escape" && back === top) close();
  };
  function close() {
    back.remove();
    document.removeEventListener("keydown", onKey);
    if (onClose) onClose();
  }
  const modal = el(
    "div",
    { class: wide ? "modal wide" : "modal", role: "dialog", "aria-modal": "true" },
    el(
      "div",
      { class: "modal-head" },
      el("h2", {}, title),
      el("button", { class: "icon-btn", type: "button", title: "Close", html: svg("x"), onclick: close })
    ),
    el("div", { class: "modal-body" }, body),
    actions.length ? el("div", { class: "modal-foot" }, actions) : null
  );
  back.append(modal);
  back.addEventListener("mousedown", (e) => { if (e.target === back) close(); });
  document.addEventListener("keydown", onKey);
  document.body.append(back);
  const first = modal.querySelector("input, select, textarea");
  if (first) setTimeout(() => first.focus(), 30);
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
  const norm = theme === "light" || theme === "dark" ? theme : "system";
  if (norm === "system") document.documentElement.removeAttribute("data-theme");
  else document.documentElement.setAttribute("data-theme", norm);
  store("codoh.theme", norm);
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

window.Board = {
  async draw(kind, source) {
    if (String(kind).toLowerCase() !== "mermaid") throw new Error("Unsupported diagram kind");
    const m = await _loadMermaid();
    const dark =
      document.documentElement.getAttribute("data-theme") === "dark" ||
      (!document.documentElement.getAttribute("data-theme") &&
        window.matchMedia &&
        window.matchMedia("(prefers-color-scheme: dark)").matches);
    m.initialize({ startOnLoad: false, securityLevel: "strict", theme: dark ? "dark" : "default" });
    const id = `codoh-mmd-${++_mermaidSeq}`;
    const { svg: markup } = await m.render(id, String(source || ""));
    const wrap = el("div", { class: "cx-mermaid-svg", html: markup });
    return wrap.firstElementChild || wrap;
  },
};

/* ----- Top utility rail rendering ----- */

function renderVoicePill() {
  const btn = $("#shell-voice");
  const ico = $("#shell-voice-ico");
  const lbl = $("#shell-voice-label");
  if (!btn || !ico || !lbl) return;
  ico.innerHTML = svg(App.voiceOn ? "volume" : "mute");
  lbl.textContent = App.voiceOn ? "Voice on" : "Muted";
  btn.classList.toggle("on", App.voiceOn);
  btn.classList.toggle("muted-state", !App.voiceOn);
}

function renderAbdohPill() {
  const dot = $("#shell-abdoh-dot");
  const lbl = $("#shell-abdoh-label");
  const btn = $("#shell-abdoh");
  if (!dot || !lbl || !btn) return;
  const info = App.abdohLink || {};
  if (info.connected) {
    dot.className = "shell-dot good";
    lbl.textContent = info.version ? `Abdoh v${info.version}` : "Abdoh linked";
    btn.classList.add("on");
  } else if (info.enabled) {
    dot.className = "shell-dot";
    lbl.textContent = "Standalone";
    btn.classList.remove("on");
  } else {
    dot.className = "shell-dot";
    lbl.textContent = "Bridge off";
    btn.classList.remove("on");
  }
}

function renderPhonePill() {
  const dot = $("#shell-phone-dot");
  const lbl = $("#shell-phone-label");
  const btn = $("#shell-phone");
  if (!dot || !lbl || !btn) return;
  const info = App.phoneState || {};
  const shared = Boolean(info.tailscale && info.tailscale.shared);
  if (info.running && shared) {
    dot.className = "shell-dot good";
    lbl.textContent = "Phone live";
    btn.classList.add("on");
  } else if (info.running || info.enabled) {
    dot.className = "shell-dot warn";
    lbl.textContent = "Phone local";
    btn.classList.remove("on");
  } else {
    dot.className = "shell-dot";
    lbl.textContent = "Phone";
    btn.classList.remove("on");
  }
}

async function refreshShellStatus() {
  const [link, phone] = await Promise.all([
    call("abdoh_link_state"),
    call("phone_state"),
  ]);
  if (link) App.abdohLink = link;
  if (phone) App.phoneState = phone;
  renderAbdohPill();
  renderPhonePill();
}

function openSettings(tab = "ai") {
  if (window.CodohSettings && typeof window.CodohSettings.open === "function") {
    window.CodohSettings.open(tab);
  } else {
    toast("Settings drawer is loading…");
  }
}
window.openCodohSettings = openSettings;

/* ----- Event polling from Python bus ----- */

async function pollShellEvents() {
  const events = await call("poll");
  if (Array.isArray(events)) {
    for (const entry of events) {
      const [kind, value] = entry || [];
      if (kind === "codoh_open" && window.Codoh && window.Codoh.open) {
        window.Codoh.open(value || "");
      } else if (kind === "voice") {
        App.voiceOn = Boolean(value);
        renderVoicePill();
      } else if (kind === "setting_changed" && value && value.key === "theme") {
        applyTheme(value.value);
      } else if (kind === "download" && window.CodohSettings && window.CodohSettings.onDownload) {
        window.CodohSettings.onDownload(value);
      } else if (kind === "update" && window.CodohSettings && window.CodohSettings.onUpdate) {
        window.CodohSettings.onUpdate(value);
      }
    }
  }
}

/* ----- Boot sequence ----- */

function waitForApi() {
  // pywebview puts its api there empty first, then fills it and says it's ready
  const ready = () => window.pywebview && window.pywebview.api && window.pywebview.api.app_info && window.pywebview.api;
  if (ready()) return Promise.resolve(ready());
  return new Promise((resolve) => {
    const done = () => { if (ready()) { clearInterval(timer); resolve(ready()); } };
    const timer = setInterval(done, 80); // in case it said so before this listened
    window.addEventListener("pywebviewready", done);
  });
}

async function bootShell() {
  applyTheme(store("codoh.theme") || "system");
  const settingsIco = $("#shell-settings-ico");
  if (settingsIco) settingsIco.innerHTML = svg("sliders");

  App.api = await waitForApi();

  const [info, settings] = await Promise.all([
    call("app_info"),
    call("get_settings"),
  ]);
  if (info && info.version) {
    App.version = info.version;
    const v = $("#shell-version");
    if (v) v.textContent = `v${info.version}`;
  }
  if (settings) {
    App.settings = settings;
    App.voiceOn = Boolean(settings.voice_notify);
    applyTheme(settings.theme || "system");
  }
  renderVoicePill();

  const voiceBtn = $("#shell-voice");
  if (voiceBtn) {
    voiceBtn.addEventListener("click", async () => {
      const next = !App.voiceOn;
      App.voiceOn = next;
      renderVoicePill();
      const res = await call("set_voice_notify", next);
      if (!res || !res.ok) {
        App.voiceOn = !next;
        renderVoicePill();
      } else {
        toast(next ? "Spoken notices enabled." : "Spoken notices muted.");
      }
    });
  }
  const phoneBtn = $("#shell-phone");
  if (phoneBtn) phoneBtn.addEventListener("click", () => openSettings("phone"));
  const abdohBtn = $("#shell-abdoh");
  if (abdohBtn) abdohBtn.addEventListener("click", () => openSettings("general"));
  const settingsBtn = $("#shell-settings");
  if (settingsBtn) settingsBtn.addEventListener("click", () => openSettings("ai"));

  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key === ",") {
      e.preventDefault();
      openSettings("ai");
    }
  });

  window.addEventListener("focus", () => { call("window_focused", true); });
  window.addEventListener("blur", () => { call("window_focused", false); });

  await call("page_shown", "codoh");
  showPage("codoh");
  refreshShellStatus();
  setInterval(pollShellEvents, 500);
  setInterval(refreshShellStatus, 10000);
}

window.CodohShell = {
  applyTheme,
  refreshStatus: refreshShellStatus,
  renderVoicePill,
  openSettings,
};

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", bootShell, { once: true });
} else {
  bootShell();
}
