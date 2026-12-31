/* Abdoh's window: shows what Abdoh says and does, and forwards what you do. The logic lives in
   Python (AppApi and the daemon); this file only draws and forwards. */
"use strict";

/* A part that isn't there (null, undefined, false) is left out, never shown as the word "null":
   the page's append and replaceChildren would write it out as text. */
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

const App = { api: null, settings: {}, status: "Starting...", version: "", pages: {} };

/* ---------- small helpers ---------- */

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === false || value == null) continue;
    if (key === "class") node.className = value;
    else if (key === "html") node.innerHTML = value; // only ever used with our own markup
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat()) {
    if (child == null || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

const ICON = {
  logo: '<svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-linecap="round" stroke-linejoin="round"><path d="M3.2 21.5 12 2.5l8.8 19" stroke-width="3.7"/><path class="wave" d="M6.6 15.6q2.7-3.8 5.4 0t5.4 0" stroke-width="2.3"/></svg>',
};

/* Line icons (24x24, drawn with the current text color). */
const PATHS = {
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  copy: '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1"/>',
  again: '<path d="M20 11a8 8 0 1 0-2.300 6.300M20 4v7h-7"/>',
  pencil: '<path d="M4 20h4L19 9l-4-4L4 16v4z"/><path d="m13.5 6.5 4 4"/>',
  trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
  play: '<path d="M7 5v14l11-7z"/>',
  up: '<path d="m6 15 6-6 6 6"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  bolt: '<path d="M13 2 4 14h7l-1 8 9-12h-7l1-8z"/>',
  sparkles: '<path d="M12 3l1.8 4.6L18 9l-4.2 1.4L12 15l-1.8-4.6L6 9l4.2-1.4z"/><path d="M19 15l.8 2 2 .8-2 .8-.8 2-.8-2-2-.8 2-.8z"/>',
  say: '<path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
  open_url: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.7 3.8 5.7 3.8 9s-1.3 6.3-3.8 9c-2.5-2.7-3.8-5.7-3.8-9S9.5 5.7 12 3z"/>',
  open_app: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M7 6.5h.01M10 6.5h.01"/>',
  play_youtube: '<rect x="2.5" y="5" width="19" height="14" rx="4"/><path d="m10 9 5 3-5 3z"/>',
  media: '<path d="M9 18V5l11-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="17" cy="16" r="3"/>',
  timer: '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2.5 2M9 2h6"/>',
  volume: '<path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="M16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12"/>',
  brightness: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  type: '<rect x="2.5" y="6" width="19" height="12" rx="2"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10"/>',
  run: '<path d="m5 7 5 5-5 5M12 19h7"/>',
  file: '<path d="M14 3H6v18h12V7l-4-4z"/><path d="M14 3v4h4"/>',
  check: '<path d="m5 12 5 5L20 7"/>',
  // modes
  layers: '<path d="m12 3 9 5-9 5-9-5 9-5z"/><path d="m3 13 9 5 9-5"/>',
  film: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 4v16M17 4v16M3 9h4M3 15h4M17 9h4M17 15h4"/>',
  briefcase: '<rect x="3" y="7" width="18" height="13" rx="2"/><path d="M9 7V4h6v3M3 12h18"/>',
  moon: '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>',
  target: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>',
  presentation: '<path d="M3 4h18M5 4v11h14V4M12 15v5M8 20h8"/>',
  music: '<path d="M9 18V5l11-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="17" cy="16" r="3"/>',
  game: '<rect x="2.5" y="7" width="19" height="11" rx="5"/><path d="M7 11v3M5.5 12.5h3M15.5 12h.01M18 13.5h.01"/>',
  coffee: '<path d="M4 8h13v6a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5V8z"/><path d="M17 10h1.5a2.5 2.5 0 0 1 0 5H17M8 2v3M12 2v3"/>',
  book: '<path d="M4 4h6a2 2 0 0 1 2 2v14a2 2 0 0 0-2-2H4zM20 4h-6a2 2 0 0 0-2 2v14a2 2 0 0 1 2-2h6z"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  home: '<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V20h14V9.5"/>',
  monitor: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
  phone: '<rect x="6" y="2.5" width="12" height="19" rx="2.5"/><path d="M11 18.5h2"/>',
  mail: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3.5 6.5 8.5 6.5 8.5-6.5"/>',
  // the newer actions
  displays: '<rect x="2" y="5" width="11" height="8" rx="1.5"/><rect x="11" y="10" width="11" height="8" rx="1.5"/>',
  app_volume: '<path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="M17 9v6M20 7v10"/>',
  audio_output: '<rect x="6" y="3" width="12" height="18" rx="2"/><circle cx="12" cy="14" r="3"/><path d="M12 7h.01"/>',
  dark_mode: '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>',
  night_light: '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/><path d="M17 3v3M15.5 4.5h3"/>',
  power_mode: '<path d="M13 2 4 14h7l-1 8 9-12h-7l1-8z"/>',
  power: '<path d="M12 3v8M6.3 6.3a8 8 0 1 0 11.4 0"/>',
  keys: '<rect x="2.5" y="6" width="19" height="12" rx="2"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10"/>',
  wait: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  close_app: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="m9 10 6 6M15 10l-6 6"/>',
  focus_app: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M8 12h8M13 9l3 3-3 3"/>',
  window: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M12 9v11"/>',
  mode: '<path d="m12 3 9 5-9 5-9-5 9-5z"/><path d="m3 13 9 5 9-5"/>',
  memory: '<path d="M12 5a3 3 0 0 0-5.9-.8A3 3 0 0 0 4 9.5a3 3 0 0 0 .8 5.3A3.5 3.5 0 0 0 9 20a3 3 0 0 0 3-2.5V5z"/><path d="M12 5a3 3 0 0 1 5.9-.8A3 3 0 0 1 20 9.5a3 3 0 0 1-.8 5.3A3.5 3.5 0 0 1 15 20a3 3 0 0 1-3-2.5"/>',
  lesson: '<path d="M9 18h6M10 21h4"/><path d="M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z"/>',
  role: '<circle cx="12" cy="7.5" r="3.5"/><path d="M5 20.5a7 7 0 0 1 14 0"/><path d="M17.5 3.5l1.2 1.2M20 7h-1.5"/>',
  // settings cards
  sliders: '<path d="M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1"/><circle cx="15" cy="6" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="17" cy="18" r="2"/>',
  keyboard: '<rect x="2.5" y="6" width="19" height="12" rx="2.5"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M8 14h8"/>',
  mic: '<rect x="9" y="3" width="6" height="12" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
  wake: '<path d="M4.9 19.1a10 10 0 0 1 0-14.2M19.1 4.9a10 10 0 0 1 0 14.2M7.8 16.2a6 6 0 0 1 0-8.4M16.2 7.8a6 6 0 0 1 0 8.4"/><circle cx="12" cy="12" r="1.6"/>',
  captions: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 12h4M13 12h4M7 15h6M15 15h2"/>',
  lamp: '<path d="M9 18h6M10 21h4"/><path d="M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z"/>',
  code: '<path d="m8 7-5 5 5 5M16 7l5 5-5 5M13.5 4l-3 16"/>',
  plug: '<path d="M9 2.5v5M15 2.5v5"/><path d="M6 7.5h12V11a6 6 0 0 1-12 0V7.5z"/><path d="M12 17v4.5"/>',
  wrench: '<path d="M14.7 6.3a4 4 0 0 0-5.4 5.4l-5.3 5.3a1.5 1.5 0 0 0 2.1 2.1l5.3-5.3a4 4 0 0 0 5.4-5.4l-2.2 2.2-2.1-2.1 2.2-2.2z"/>',
};

function svg(name) {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${PATHS[name] || ""}</svg>`;
}

/* A dialog over the page. Returns {close}. Escape or a click outside closes it. */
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
  const modal = el("div", { class: wide ? "modal wide" : "modal", role: "dialog", "aria-modal": "true" },
    el("div", { class: "modal-head" }, el("h2", {}, title),
      el("button", { class: "icon-btn", title: "Close", html: svg("x"), onclick: close })),
    el("div", { class: "modal-body" }, body),
    actions.length ? el("div", { class: "modal-foot" }, actions) : null);
  back.append(modal);
  back.addEventListener("mousedown", (e) => { if (e.target === back) close(); });
  document.addEventListener("keydown", onKey);
  document.body.append(back);
  const first = modal.querySelector("input, select, textarea");
  // not when you clicked into another box meanwhile: the cursor stays where you put it
  if (first) setTimeout(() => { if (!modal.contains(document.activeElement)) first.focus(); }, 30);
  return { close, modal };
}

/* Ask yes or no. Resolves to true for yes. */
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
      actions: [el("div", { class: "spacer" }),
        el("button", { class: "btn", onclick: () => answer(false) }, "Cancel"),
        el("button", { class: danger ? "btn danger-fill" : "btn primary", onclick: () => answer(true) }, okLabel)],
      onClose: () => { if (!answered) { answered = true; resolve(false); } },
    });
  });
}

function store(key, value) {
  try {
    if (value === undefined) return localStorage.getItem(key);
    localStorage.setItem(key, value);
  } catch (e) { /* storage can be unavailable; it only remembers small things */ }
  return null;
}

function hotkeyKeys(hotkey) {
  return String(hotkey || "").split("+").map((k) => k.trim()).filter(Boolean)
    .map((k) => (k.length <= 1 ? k.toUpperCase() : k[0].toUpperCase() + k.slice(1)));
}

function hotkeyText(hotkey) { return hotkeyKeys(hotkey).join("+") || "the hotkey"; }

function kbds(hotkey) {
  const keys = hotkeyKeys(hotkey);
  if (!keys.length) return [document.createTextNode("the hotkey")];
  return keys.map((k) => el("kbd", {}, k)).flatMap((k, i) => (i ? [" ", k] : [k]));
}

function toast(text, bad = false) {
  const node = el("div", { class: bad ? "toast bad" : "toast" }, text);
  $("#toasts").append(node);
  setTimeout(() => node.remove(), 3200);
}

/* Something was deleted: an Undo button for a while. `id`: what the delete gave for it (none:
   it can't be taken back); `after`: the page again. */
function undoToast(text, id, after) {
  if (!id) { toast(text); return; }
  const node = el("div", { class: "toast with-action", role: "status" }, el("span", {}, text),
    el("button", { class: "btn small", type: "button", onclick: async () => {
      node.remove();
      const result = await call("undelete", id);
      if (result && !result.ok) toast(result.error, true);
      if (after) after();
    } }, "Undo"));
  $("#toasts").append(node);
  setTimeout(() => node.remove(), 9000);
}

/* Something started by itself: what and why, with a way to stop it. It stays until you've had
   the window in front for a while. */
function startedNote({ id, text }) {
  const node = el("div", { class: "toast with-action", role: "status" }, el("span", {}, text));
  const button = (label, title, forGood) => el("button", { class: "btn small", type: "button", title, onclick: async () => {
    node.remove();
    const result = await call("start_stop", id, forGood);
    if (result) toast(result.ok ? (forGood ? "It won't start by itself any more." : "Not again today.") : result.error, !result.ok);
  } }, label);
  node.append(button("Not today", "Stop it, and not again today", false), button("Turn off", "It doesn't start by itself any more", true));
  $("#toasts").append(node);
  const leave = () => {
    if (document.hidden) return;
    document.removeEventListener("visibilitychange", leave);
    setTimeout(() => node.remove(), 20000);
  };
  document.addEventListener("visibilitychange", leave);
  leave();
}

async function call(name, ...args) {
  /* Call AppApi; on failure show a toast and return null. */
  try {
    return await App.api[name](...args);
  } catch (e) {
    console.error(name, e);
    toast(`Something went wrong (${name}).`, true);
    return null;
  }
}

/* ---------- shared form pieces ---------- */

function phrase(text) {
  /* A phrase with its {slots} highlighted. */
  return String(text).split(/(\{[^{}]*\})/).filter(Boolean)
    .map((part) => (/^\{.*\}$/.test(part) ? el("span", { class: "slot" }, part) : part));
}

/* A box of removable chips with an input to add more. onChange(values) runs after each change. */
function chipsInput(values, placeholder, onChange) {
  const list = [...values];
  const input = el("input", { placeholder, "aria-label": placeholder });
  const box = el("div", { class: "chips-input" });
  const changed = () => { if (onChange) onChange([...list]); };
  const draw = () => {
    box.replaceChildren(...list.map((value, i) => el("span", { class: "chip-x" }, phrase(value),
      el("button", { title: "Remove", html: svg("x"), onclick: () => { list.splice(i, 1); draw(); changed(); input.focus(); } }))), input);
  };
  const add = () => {
    const value = input.value.trim().replace(/,$/, "").trim();
    input.value = "";
    if (value && !list.includes(value)) {
      list.push(value);
      changed();
    }
    draw();
    input.focus();
  };
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === ",") { e.preventDefault(); add(); }
    else if (e.key === "Backspace" && !input.value && list.length) { list.pop(); draw(); changed(); input.focus(); }
  });
  box.addEventListener("click", (e) => { if (e.target === box) input.focus(); });
  draw();
  return { box, values: () => { if (input.value.trim()) add(); return [...list]; } };
}


/* What Abdoh can do: commands and modes use the same actions. */
const ACTIONS = {
  say: { label: "Say something", placeholder: "Good morning! It's {time} on {date}." },
  open_url: { label: "Open a website", placeholder: "https://www.youtube.com" },
  open_app: { label: "Open an app", placeholder: "Spotify" },
  play_youtube: { label: "Play on YouTube", placeholder: "lofi hip hop radio" },
  media: {
    label: "Press a media key",
    options: [["play_pause", "Play / pause"], ["next", "Next track"], ["previous", "Previous track"],
      ["volume_up", "Volume up"], ["volume_down", "Volume down"], ["mute", "Mute"]],
  },
  timer: { label: "Start a timer", placeholder: "25 minutes" },
  volume: { label: "Set the volume", placeholder: "30" },
  app_volume: { label: "Set an app's volume", placeholder: "browser 30" },
  brightness: { label: "Set the brightness", placeholder: "70" },
  displays: { label: "Turn screens on or off", placeholder: "only 2   (or: all, 1 off, 3 on)" },
  audio_output: { label: "Switch the speakers", placeholder: "headphones" },
  dark_mode: { label: "Dark mode", options: [["on", "On"], ["off", "Off"], ["toggle", "Switch it"]] },
  night_light: { label: "Night light", options: [["on", "On"], ["off", "Off"]] },
  lamp: { label: "Set a lamp", editor: (row) => lampAction(row) },
  power_mode: { label: "Power mode", options: [["best_performance", "Best performance"], ["balanced", "Balanced"], ["efficiency", "Best power efficiency"]] },
  power: { label: "Sleep or lock", options: [["screens_off", "Screens off"], ["lock", "Lock the computer"], ["sleep", "Sleep"]] },
  keys: { label: "Press keys", placeholder: "win+d" },
  wait: { label: "Wait", placeholder: "2 seconds" },
  close_app: { label: "Close a program", placeholder: "Spotify" },
  focus_app: { label: "Switch to a program", placeholder: "Chrome" },
  window: { label: "Move a window", placeholder: "Chrome to 2 maximized" },
  mode: { label: "Switch mode", placeholder: "Movie   (or: normal)" },
  role: { label: "Act as", placeholder: "German teacher   (or: off)" },
  type: { label: "Type some text", placeholder: "Best regards, Sam" },
  ask: { label: "Ask Abdoh", placeholder: "What's on my calendar today?", last: true },
  run: { label: "Run a program", placeholder: "notepad.exe" },
};

/* "Say it in your words, and Abdoh fills the editor in" (story 359): on top of the editors for
   commands and modes. `now()` is the form as it is, `fill(form, said)` puts the draft in it.
   Nothing is saved before you press Save. */
function describeBox({ kind, placeholder, now, fill, said = "", left = [], fresh = false }) {
  const text = el("textarea", { class: "input", rows: 2, maxlength: 1500, placeholder, "aria-label": "Describe it in your words" });
  text.value = said;
  const note = el("small", { class: "describe-note", role: "status" });
  const button = el("button", { class: "btn small", type: "button" });
  let turn = 0;  // Cancel, or a newer try: an answer that comes later isn't used
  const look = (busy) => {
    button.replaceChildren(el("span", { html: svg(busy ? "x" : "sparkles") }), busy ? "Cancel" : "Fill in");
    button.disabled = !busy && !text.value.trim();
    text.readOnly = busy;
  };
  const tell = (words, bad = false) => { note.textContent = words; note.classList.toggle("bad", bad); };
  if (left.length) tell(`Left out: ${left.join("; ")}`, true);
  else if (said && !fresh) tell("Filled in. Look it over, then Save.");
  async function go() {
    if (button.textContent === "Cancel") { turn += 1; look(false); tell(""); return; }
    if (!text.value.trim()) return;
    const mine = turn += 1;
    look(true);
    tell("Abdoh is writing it…");
    const got = await call("describe", kind, text.value, now());
    if (mine !== turn || !text.isConnected) return;
    look(false);
    if (!got || !got.ok) { tell((got && got.error) || "That didn't work. Try again.", true); return; }
    fill(got.form, text.value, got.left || []);
  }
  button.addEventListener("click", go);
  text.addEventListener("input", () => look(false));
  text.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (button.textContent !== "Cancel") go(); } });
  look(false);
  return el("div", { class: "describe" }, el("div", { class: "describe-line" }, text, button), note);
}

/* Rows of actions ("what Abdoh does"), for commands and modes. A mode may have none. */
function actionRows(actions, canBeEmpty = false) {
  const rows = actions.length ? actions.map((a) => ({ ...a }))
    : canBeEmpty ? [] : [{ type: "say", value: "" }];
  const box = el("div", { class: "action-rows" });
  const draw = () => {
    box.replaceChildren(...rows.map((row, i) => {
      const type = el("select", { class: "input", "aria-label": "What Abdoh does" },
        Object.entries(ACTIONS).filter(([value]) => value !== "ask" || !canBeEmpty).map(([value, spec]) => el("option", { value, selected: value === row.type }, spec.label)));
      type.addEventListener("change", () => {
        row.type = type.value;
        const options = (ACTIONS[row.type] || {}).options;
        row.value = options ? options[0][0] : "";
        draw();
      });
      const spec = ACTIONS[row.type] || ACTIONS.say;
      let value;
      if (spec.editor) {
        value = spec.editor(row);
      } else if (spec.options) {
        value = el("select", { class: "input", "aria-label": "Which key" },
          spec.options.map(([v, label]) => el("option", { value: v, selected: v === row.value }, label)));
        value.addEventListener("change", () => { row.value = value.value; });
      } else {
        value = el("input", { class: "input", value: row.value || "", placeholder: spec.placeholder, "aria-label": spec.label });
        value.addEventListener("input", () => { row.value = value.value; });
      }
      const move = (by) => {
        const j = i + by;
        if (j < 0 || j >= rows.length) return;
        [rows[i], rows[j]] = [rows[j], rows[i]];
        draw();
      };
      const note = row.type === "run" && !App.settings.allow_run
        ? el("div", { class: "note" }, "Running programs is off. Turn on “Your commands may run programs” in Permissions.")
        : null;
      return el("div", {},
        el("div", { class: "action-row" }, type, value,
          el("div", { class: "moves" },
            el("button", { class: "icon-btn", title: "Move up", html: svg("up"), disabled: i === 0, onclick: () => move(-1) }),
            el("button", { class: "icon-btn", title: "Move down", html: svg("down"), disabled: i === rows.length - 1, onclick: () => move(1) }),
            el("button", { class: "icon-btn", title: "Remove", html: svg("x"), disabled: rows.length === 1 && !canBeEmpty, onclick: () => { rows.splice(i, 1); draw(); } }))),
        note);
    }));
  };
  draw();
  const addButton = el("button", { class: "btn small", onclick: () => { rows.push({ type: "say", value: "" }); draw(); } },
    el("span", { html: svg("plus") }), canBeEmpty ? "Add an action" : "Add another action");
  return { box: el("div", {}, box, el("div", { style: "margin-top:10px" }, addButton)), values: () => rows.map((r) => ({ ...r })) };
}

/* ---------- the board as a PDF ---------- */

/* The board as the page shows it (drawings drawn, pictures in) -> a PDF in
   Documents\Abdoh\Boards (Abdoh prints it with Edge, in the background). `spoken`: asked by
   voice, so Abdoh says where it went. Without Edge, the print dialog. */
async function saveBoardPdf(spoken = false, button = null, phone = false, only = null, newest = false) {
  // In a role: its board. Otherwise what the chat shows (story 206): the card asked for, or
  // the newest one (the analysis just shown) when Abdoh was asked to save it. For the phone:
  // its board, what it shows (Board.pdfCards).
  const items = Board.pdfCards({ board: App.board || [], chat: App.chatCards || [],
    role: App.role, only, phone, newest });
  let title = App.role ? `${App.role} board` : "Board";
  if (!App.role && items.length) title = "Abdoh";
  // Abdoh always hears back (an empty board, or what went wrong): it says so, and logs it.
  if (!items.length) { if (spoken || phone) await call("board_pdf", [], title, spoken, phone); return; }
  let html;
  try {
    const cards = items.map((card) => {
      const node = Board.render(card.text); // all of it, also a card still being written out
      node.querySelectorAll("button").forEach((b) => b.remove());
      return node;
    });
    // drawings and pictures fill in a moment later: wait for them (at most a few seconds)
    const host = el("div", { style: "position:fixed;left:-10000px;top:0;width:900px" }, cards);
    document.body.append(host);
    for (let i = 0; i < 40 && host.querySelector(".board-note"); i += 1) await new Promise((r) => setTimeout(r, 150));
    html = cards.map((node) => new XMLSerializer().serializeToString(node));
    host.remove();
  } catch (e) {
    await call("board_pdf_failed", String((e && e.stack) || e), spoken, phone);
    if (!phone) toast("The board couldn't be saved.", true);
    return;
  }
  if (button) { button.disabled = true; button.textContent = "Saving…"; }
  const result = await call("board_pdf", html, title, spoken, phone);
  if (button) { button.disabled = false; button.textContent = "Save as PDF"; }
  if (!result || phone) return; // for the phone: it gets the PDF (or hears why), nothing here
  if (result.ok) toast("Saved as a PDF in Documents → Abdoh → Boards.");
  else if (result.print) window.print();
  else toast(result.error, true);
}

/* ---------- smart lamps: a dialog of their own, for commands and modes ---------- */

/* Your lamps (with what each can do) and the colours, whites and scenes there are (lights.py). */
const Lamps = { list: [], options: null, loading: null };

function loadLamps(force = false) {
  if (!Lamps.loading || force) {
    Lamps.loading = call("lamps").then((result) => {
      Lamps.list = (result && result.lamps) || [];
      Lamps.options = (result && result.options) || Lamps.options;
      return Lamps;
    });
  }
  return Lamps.loading;
}

const LAMP_WHAT = [["on", "On"], ["off", "Off"], ["colour", "Colour"], ["white", "White"], ["scene", "Scene"]];
const WHITE_PRESETS = [[2200, "Candle"], [2700, "Warm"], [4000, "Neutral"], [6500, "Cool"]];
const WHITE_NAMES = { 2200: "candle white", 2700: "warm white", 4000: "neutral white", 6500: "cool white" };
/* How fast a moving scene goes: 10 to 200, like the WiZ app's slider (100 is normal). */
const NORMAL_SPEED = 100;
function speedName(n) {
  return n <= 30 ? "very slow" : n < 100 ? "slow" : n === 100 ? "normal" : n < 190 ? "fast" : "very fast";
}
/* What the scenes look like, roughly, for the preview: their colours, or the white they are. */
const SCENE_LOOKS = {
  ocean: ["#0047ff", "#00c2d6", "#3a7bff"], romance: ["#ff2d6f", "#ff6fa5", "#c2185b"],
  sunset: ["#ff7a00", "#ff3d6e", "#8e44ff"], party: ["#ff0040", "#ffd000", "#00e676", "#2979ff", "#d500f9"],
  fireplace: ["#ff4500", "#ff8c00", "#ffb347"], cozy: ["#ff9a3c", "#ffb870", "#ff7f2a"],
  forest: ["#1b8a3a", "#7ccf4a", "#2e7d32"], "pastel colors": ["#ffb3c6", "#b5e7ff", "#d7c4ff", "#c8f7c5"],
  "true colors": ["#ff5252", "#69f0ae", "#448aff"], "plant growth": ["#d500f9", "#ff1744"],
  spring: ["#9be15d", "#ffd6e8", "#ffe57f"], summer: ["#ffd000", "#ff6f00", "#00b0ff"],
  fall: ["#d35400", "#e67e22", "#a04000"], "deep dive": ["#001f7a", "#0066cc", "#00bfa5"],
  jungle: ["#00a651", "#c6ff00", "#00796b"], mojito: ["#76ff03", "#00e5ff", "#e0f7fa"],
  club: ["#7c4dff", "#ff4081", "#18ffff"], christmas: ["#e53935", "#43a047", "#ffd54f"],
  halloween: ["#ff6d00", "#7b1fa2", "#76ff03"], steampunk: ["#ff8f00", "#8d6e63", "#ffb300"],
  diwali: ["#ff9100", "#ffd600", "#ff3d00"], "snowy sky": ["#e3f2fd", "#90caf9", "#ffffff"],
};
const SCENE_WHITES = {
  "warm white": 2700, daylight: 6500, "cool white": 6500, "night light": 2200, focus: 5000,
  relax: 2700, "tv time": 3000, candlelight: 2200, "golden white": 3200, bedtime: 2400,
  "wake up": 2700, "dim to warm": 2400, white: 4000, pulse: 2700,
};

function lampWords(name) {
  return name.trim().split(/\s+/).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("[\\s-]+");
}

function defaultLook() {
  return { what: "on", colour: "red", temp: 2700, scene: "cozy", speed: NORMAL_SPEED, level: null };
}

/* "scene party speed 160 60%" -> {what, colour, temp, scene, speed, level}, read the way
   lights.py reads it; null if there's more in it than the dialog can show (it stays as written). */
function lampLookFrom(text, options) {
  let rest = ` ${String(text || "").toLowerCase().replace(/percent/g, "%").replace(/,/g, " ")} `;
  const look = defaultLook();
  const take = (re) => {
    const found = rest.match(re);
    if (found) rest = rest.replace(found[0], " ");
    return found;
  };
  const longestFirst = (names) => [...names].sort((a, b) => b.length - a.length);
  if (take(/\boff\b/)) look.what = "off";
  const level = take(/(\d{1,3})\s*%/);
  if (level) look.level = Math.max(10, Math.min(100, Number(level[1])));
  for (const word of longestFirst(Object.keys(options.scene_words))) {
    const name = options.scene_words[word];
    const w = lampWords(word);
    let found = take(new RegExp(`\\bscene\\s+${w}\\b|\\b${w}\\s+scene\\b`));
    if (!found && !options.white_first.includes(name)) found = take(new RegExp(`\\b${w}\\b`));
    if (found) {
      if (look.what !== "off") look.what = "scene";
      look.scene = name;
      break;
    }
  }
  if (look.what === "scene") {
    const speed = take(/\bspeed\s+(\d{1,3})\b/);
    if (speed) look.speed = Math.max(10, Math.min(200, Number(speed[1])));
    else {
      const word = longestFirst(Object.keys(options.speeds)).find((w) => take(new RegExp(`\\b${w}\\b`)));
      if (word) look.speed = options.speeds[word];
    }
  } else if (look.what !== "off") {
    const kelvin = take(/\b(\d{4})\s*k\b/);
    const hex = take(/#([0-9a-f]{6})\b/);
    if (kelvin) Object.assign(look, { what: "white", temp: Math.max(2200, Math.min(6500, Number(kelvin[1]))) });
    else if (hex) Object.assign(look, { what: "colour", colour: `#${hex[1]}` });
    else {
      const white = longestFirst(Object.keys(options.white_names)).find((n) => take(new RegExp(`\\b${lampWords(n)}\\b`)));
      const colour = white ? null : longestFirst(options.colours.map(([n]) => n)).find((n) => take(new RegExp(`\\b${lampWords(n)}\\b`)));
      if (white) Object.assign(look, { what: "white", temp: options.white_names[white] });
      else if (colour) Object.assign(look, { what: "colour", colour });
    }
  }
  if (take(/\b(?:dim|dimmer|low|darker)\b/) && look.level == null) look.level = 30;
  if (take(/\b(?:bright|brighter|full|max)\b/) && look.level == null) look.level = 100;
  const left = rest.split(/\s+/).filter((w) => w && !options.filler.includes(w));
  return left.length ? null : look;
}

function lampLookText(look) {
  if (look.what === "off") return "off";
  const level = look.level ? ` ${look.level}%` : "";
  if (look.what === "colour") return `${look.colour}${level}`;
  if (look.what === "white") return `${WHITE_NAMES[look.temp] || `${look.temp}k`}${level}`;
  if (look.what === "scene") return `scene ${look.scene}${look.speed !== NORMAL_SPEED ? ` speed ${look.speed}` : ""}${level}`;
  return `on${level}`;
}

const capital = (text) => `${text[0].toUpperCase()}${text.slice(1)}`;

/* "Party scene, fast, 80%", "Sky blue, 30%", "Warm white (2700 K)", "Off". */
function lampSummary(how) {
  const look = Lamps.options ? lampLookFrom(how, Lamps.options) : null;
  if (!look) return String(how || "");
  const level = look.level ? `, ${look.level}%` : "";
  if (look.what === "off") return "Off";
  if (look.what === "colour") return `${look.colour.startsWith("#") ? look.colour.toUpperCase() : capital(look.colour)}${level}`;
  if (look.what === "white") return `${capital(WHITE_NAMES[look.temp] || "white")} (${look.temp} K)${level}`;
  if (look.what === "scene") {
    const speed = look.speed !== NORMAL_SPEED ? `, ${speedName(look.speed)}` : "";
    const named = Lamps.options.scenes.find((s) => s.name.toLowerCase() === look.scene);
    return `${named ? named.name : capital(look.scene)} scene${speed}${level}`;
  }
  return `On${level}`;
}

/* Roughly the colour of a white (Tanner Helland's formula). */
function kelvinColour(kelvin) {
  const t = kelvin / 100;
  const r = t <= 66 ? 255 : 329.7 * (t - 60) ** -0.1332;
  const g = t <= 66 ? 99.47 * Math.log(t) - 161.12 : 288.12 * (t - 60) ** -0.0755;
  const b = t >= 66 ? 255 : t <= 19 ? 0 : 138.52 * Math.log(t - 10) - 305.04;
  const c = (v) => Math.max(0, Math.min(255, Math.round(v)));
  return `rgb(${c(r)}, ${c(g)}, ${c(b)})`;
}

/* How a lamp setting looks, for the dot and the preview bulb. */
function lampPaint(how) {
  const look = Lamps.options ? lampLookFrom(how, Lamps.options) : null;
  if (!look) return { background: "var(--border-strong)", glow: "transparent", moving: false, level: 1 };
  if (look.what === "off") return { background: "#3a3d45", glow: "transparent", moving: false, level: 1 };
  let colours = [kelvinColour(2700)];
  if (look.what === "colour") {
    const named = (Lamps.options.colours.find(([n]) => n === look.colour) || [])[1];
    colours = [look.colour.startsWith("#") ? look.colour : named || "#ffffff"];
  } else if (look.what === "white") colours = [kelvinColour(look.temp)];
  else if (look.what === "scene") colours = SCENE_LOOKS[look.scene] || [kelvinColour(SCENE_WHITES[look.scene] || 2700)];
  const moving = look.what === "scene" && colours.length > 1;
  const background = moving ? `conic-gradient(${[...colours, colours[0]].join(", ")})` : colours[0];
  return { background, glow: colours[0], moving, level: (look.level || 100) / 100, speed: look.speed };
}

function lampDot(how) {
  const paint = lampPaint(how);
  return el("span", { class: "lamp-dot", style: `background:${paint.background}` });
}

/* What the lamps `which` names can do: colour, white, dimmable, plug, or "" (mixed or not known). */
function lampKind(which) {
  const wanted = String(which || "all").toLowerCase();
  const lamps = wanted === "all" ? Lamps.list : Lamps.list.filter((l) => l.name.toLowerCase() === wanted);
  const kinds = new Set(lamps.map((l) => l.kind || ""));
  return kinds.size === 1 ? [...kinds][0] : "";
}

function lampLabel(which) {
  if (String(which).toLowerCase() !== "all") return which;
  return Lamps.list.length > 1 ? "All lamps" : "The lamp";
}

/* The lamp dialog: which lamp (unless `fixed`), and how it should be. Resolves to
   {which, how} on Save, or null. Try shows it on the lamps for 4 seconds. With `live(how)`
   (the Lamps page) every change goes to the lamp at once, and Done closes it. */
function openLampDialog({ title = "Set a lamp", which = "all", how = "on", fixed = false, live = null }) {
  return new Promise((resolve) => {
    const options = Lamps.options;
    let look = lampLookFrom(how, options);
    let written = look ? null : String(how || "");
    look = look || defaultLook();
    let answered = false;
    const finish = (value) => { if (!answered) { answered = true; resolve(value); } };
    const text = () => (written !== null ? written : lampLookText(look));

    const bulb = el("div", { class: "lamp-bulb" });
    const said = el("div", { class: "lamp-said" });
    const body = el("div", { class: "lamp-dialog" });
    const paint = () => {
      const p = lampPaint(text());
      bulb.style.background = p.background;
      bulb.style.setProperty("--glow", p.glow);
      bulb.style.opacity = String(0.35 + 0.65 * p.level);
      bulb.style.setProperty("--spin", `${(1200 / (p.speed || NORMAL_SPEED)).toFixed(1)}s`);
      bulb.classList.toggle("moving", p.moving);
      said.replaceChildren(el("b", {}, lampLabel(which)), el("span", { class: "muted" }, lampSummary(text())));
    };
    let sent = text();
    let sending = null;
    const changed = () => {
      paint();
      if (!live || text() === sent) return;
      clearTimeout(sending); // a slider moves many times a second: the lamp gets the last one
      sending = setTimeout(() => { sent = text(); live(sent); }, 150);
    };
    const pick = (label, on, onclick, extra) => el("button", { type: "button", class: on ? "pick on" : "pick", onclick }, label, extra || null);

    const lampSection = () => {
      const choices = [["all", Lamps.list.length > 1 ? "All lamps" : "The lamp", ""],
        ...Lamps.list.map((l) => [l.name, l.name, (Lamps.options.kinds || {})[l.kind] || ""])];
      if (!choices.some(([v]) => v.toLowerCase() === which.toLowerCase())) choices.push([which, `${which} (not found)`, ""]);
      return el("div", { class: "field" }, el("label", {}, "Lamp"),
        el("div", { class: "picks" }, choices.map(([v, label, kind]) => pick(label, v.toLowerCase() === which.toLowerCase(),
          () => { which = v; draw(); }, kind ? el("small", { class: "pick-note" }, kind) : null))));
    };

    const colourPanel = (kind) => {
      const swatches = el("div", { class: "swatches big" }, options.colours.map(([name, hex]) =>
        el("button", { type: "button", class: `swatch${look.colour === name ? " on" : ""}`, style: `background:${hex}`,
          title: capital(name), "aria-label": name, onclick: () => { look.colour = name; draw(); } })));
      const custom = el("input", { type: "color", class: "swatch-custom", title: "Any colour", "aria-label": "Any colour",
        value: look.colour.startsWith("#") ? look.colour : "#ff8800" });
      custom.addEventListener("input", () => { look.colour = custom.value; changed(); });
      custom.addEventListener("change", () => draw());
      swatches.append(el("label", { class: "swatch-any" }, custom, "Any colour"));
      const some = which.toLowerCase() === "all" && Lamps.list.some((l) => l.kind && l.kind !== "colour");
      const note = kind && kind !== "colour" ? "This lamp does white only: it takes the nearest white."
        : some ? "A lamp that does white only takes the nearest white." : "";
      return [swatches, note ? el("small", { class: "muted" }, note) : null];
    };

    const whitePanel = () => {
      const range = el("input", { type: "range", class: "white-range", min: "2200", max: "6500", step: "100", value: String(look.temp), "aria-label": "White, from warm to cool" });
      const shown = el("span", { class: "value" }, `${look.temp} K`);
      range.addEventListener("input", () => { look.temp = Number(range.value); shown.textContent = `${look.temp} K`; presets.querySelectorAll(".pick").forEach((b, i) => b.classList.toggle("on", WHITE_PRESETS[i][0] === look.temp)); changed(); });
      const presets = el("div", { class: "picks" }, WHITE_PRESETS.map(([k, label]) => pick(label, look.temp === k, () => { look.temp = k; draw(); })));
      return [presets, el("div", { class: "set-control" }, range, shown)];
    };

    const scenePanel = (kind) => {
      const scenes = options.scenes.filter((s) => !kind || s.kinds.includes(kind));
      if (!scenes.some((s) => s.name.toLowerCase() === look.scene)) look.scene = (scenes[0] || { name: "Cozy" }).name.toLowerCase();
      const grid = el("div", { class: "picks scenes" }, scenes.map((s) => {
        const name = s.name.toLowerCase();
        return pick(s.name, name === look.scene, () => { look.scene = name; draw(); }, lampDot(`scene ${name}`));
      }));
      const speed = el("input", { type: "range", class: "speed-range", min: "10", max: "200", step: "10", value: String(look.speed), "aria-label": "Speed" });
      const shown = el("span", { class: "value" });
      const show = () => { shown.textContent = `${capital(speedName(look.speed))} (${look.speed})`; };
      speed.addEventListener("input", () => { look.speed = Number(speed.value); show(); changed(); });
      speed.addEventListener("dblclick", () => { look.speed = NORMAL_SPEED; speed.value = String(NORMAL_SPEED); show(); changed(); });
      show();
      return [grid,
        el("div", { class: "set-control", title: "Double-click for normal speed" }, el("span", { class: "muted" }, "Speed"), speed, shown),
        !kind && Lamps.list.length > 1 ? el("small", { class: "muted" }, "A lamp without this scene stays as it is.") : null];
    };

    const levelSection = () => {
      const change = el("input", { type: "checkbox", class: "switch", checked: look.level != null, "aria-label": "Set the brightness" });
      const range = el("input", { type: "range", min: "10", max: "100", step: "5", value: String(look.level || 100), disabled: look.level == null, "aria-label": "Brightness" });
      const shown = el("span", { class: "value" }, look.level != null ? `${look.level}%` : "As it is");
      const sync = () => {
        range.disabled = !change.checked;
        look.level = change.checked ? Number(range.value) : null;
        shown.textContent = change.checked ? `${look.level}%` : "As it is";
        changed();
      };
      change.addEventListener("change", sync);
      range.addEventListener("input", sync);
      return el("div", { class: "field" }, el("label", {}, "Brightness"), el("div", { class: "set-control" }, change, range, shown));
    };

    function draw() {
      const kind = lampKind(which);
      const whats = LAMP_WHAT.filter(([v]) => (kind === "plug" ? ["on", "off"].includes(v) : kind === "dimmable" ? !["colour", "white"].includes(v) : true));
      const lightPicks = el("div", { class: "picks" }, whats.map(([v, label]) => pick(label, written === null && look.what === v,
        () => { written = null; look.what = v; draw(); })));
      const sections = [el("div", { class: "lamp-preview" }, bulb, said)];
      if (!fixed) sections.push(lampSection());
      sections.push(el("div", { class: "field" }, el("label", {}, "Light"), lightPicks));
      if (written !== null) {
        const input = el("input", { class: "input", value: written, "aria-label": "How the lamp should be" });
        input.addEventListener("input", () => { written = input.value; changed(); });
        sections.push(el("div", { class: "field" }, el("label", {}, "As written"), input,
          el("small", {}, "Pick one above to set it here instead.")));
      } else if (look.what === "colour") sections.push(el("div", { class: "field" }, el("label", {}, "Colour"), ...colourPanel(kind)));
      else if (look.what === "white") sections.push(el("div", { class: "field" }, el("label", {}, "White"), ...whitePanel()));
      else if (look.what === "scene") sections.push(el("div", { class: "field" }, el("label", {}, "Scene"), ...scenePanel(kind)));
      if ((written !== null || look.what !== "off") && kind !== "plug" && written === null) sections.push(levelSection());
      body.replaceChildren(...sections.filter(Boolean));
      changed();
    }
    draw();

    const tryIt = el("button", { class: "btn", type: "button", title: "Shows it on the lamp for 4 seconds", onclick: async () => {
      const result = await call("try_lamp", which, text());
      if (result && !result.ok) toast(result.error, true);
    } }, "Try it");
    const save = el("button", { class: "btn primary", type: "button", onclick: () => { finish({ which, how: text() }); dialog.close(); } }, live ? "Done" : "Save");
    const dialog = openModal({
      title, body, wide: true, onClose: () => finish(live ? { which, how: text() } : null),
      actions: live ? [el("small", { class: "muted" }, "Changes go to the lamp at once."), el("div", { class: "spacer" }), save]
        : [tryIt, el("div", { class: "spacer" }), el("button", { class: "btn", type: "button", onclick: () => dialog.close() }, "Cancel"), save],
    });
  });
}

/* The "Set a lamp" action: a short summary; the lamp dialog to change it. row.value is
   "Desk lamp | scene party speed 160". */
function lampAction(row) {
  if (!row.value) row.value = "all | on";
  const box = el("div", { class: "lamp-pick" });
  const parts = () => {
    const text = String(row.value || "");
    const [left, right] = text.includes("|") ? text.split("|", 2) : ["all", text];
    return { which: left.trim() || "all", how: (right || "").trim() || "on" };
  };
  const draw = () => {
    const { which, how } = parts();
    box.replaceChildren(el("button", { class: "lamp-chip", type: "button", title: "Change it", onclick: async () => {
      await loadLamps();
      const picked = await openLampDialog({ which, how });
      if (picked) { row.value = `${picked.which} | ${picked.how}`; draw(); }
    } }, lampDot(how), el("span", {}, `${lampLabel(which)}: ${lampSummary(how)}`), el("small", { class: "muted" }, "Change")));
  };
  draw();
  loadLamps().then(draw);
  return box;
}

/* A mode's lamps: each lamp (and all of them) as it should be in the mode, or left as it is.
   value() is {"all": "warm white 30%", "Desk lamp": "scene party"}, or undefined. */
function lampsSetting(value) {
  const chosen = new Map(Object.entries(value || {}));
  const box = el("div", { class: "lamp-rows" }, el("small", { class: "muted" }, "Looking for your lamps…"));
  const keyOf = (name) => [...chosen.keys()].find((k) => k.toLowerCase() === name.toLowerCase());
  const draw = () => {
    const names = Lamps.list.map((l) => l.name);
    const order = [...(names.length > 1 ? ["all"] : []), ...names];
    for (const key of chosen.keys()) if (!order.some((n) => n.toLowerCase() === key.toLowerCase())) order.push(key);
    if (!order.length) {
      box.replaceChildren(el("small", { class: "muted" }, "No lamps yet: find them in Settings → Lamps."));
      return;
    }
    box.replaceChildren(...order.map((name) => {
      const key = keyOf(name);
      const how = key !== undefined ? chosen.get(key) : null;
      const known = name === "all" || names.some((n) => n.toLowerCase() === name.toLowerCase());
      const label = `${lampLabel(name)}${known ? "" : " (not found)"}`;
      const edit = async () => {
        await loadLamps();
        const picked = await openLampDialog({ title: label, which: name, how: how || "on", fixed: true });
        if (picked) { chosen.set(key || name, picked.how); draw(); }
      };
      return el("div", { class: "lamp-row" },
        how ? lampDot(how) : el("span", { class: "lamp-dot unset" }),
        el("b", {}, label),
        el("span", { class: how ? "" : "muted" }, how ? lampSummary(how) : "Left as it is"),
        el("div", { class: "btn-row" },
          el("button", { class: "btn small", type: "button", onclick: edit }, how ? "Change" : "Set"),
          how ? el("button", { class: "icon-btn", type: "button", title: "Leave it as it is", "aria-label": "Leave it as it is", html: svg("x"),
            onclick: () => { chosen.delete(key); draw(); } }) : null));
    }));
  };
  loadLamps().then(draw);
  return {
    node: el("div", { style: "width:100%" }, box),
    value: () => {
      if (!chosen.size) return undefined;
      const keys = [...chosen.keys()]; // all lamps first: then one lamp can differ
      const first = [...keys.filter((k) => k.toLowerCase() === "all"), ...keys.filter((k) => k.toLowerCase() !== "all")];
      return Object.fromEntries(first.map((k) => [k, chosen.get(k)]));
    },
  };
}

/* A settings row: title, help text, and a control on the right. */
function row(title, help, control) {
  if (control && control.className === "switch" && control.getAttribute("aria-label") === "On or off") control.setAttribute("aria-label", title);
  return el("div", { class: "row" }, el("div", { class: "label" }, el("b", {}, title), help ? el("small", {}, brief(help, title)) : null), control);
}

function toggle(checked, onChange, label) {
  const input = el("input", { type: "checkbox", class: "switch", checked: !!checked, "aria-label": label || "On or off" });
  input.addEventListener("change", () => onChange(input.checked, input));
  return input;
}

/* Save some settings (shaped like config.yaml). Updates App.settings; returns true if saved. */
async function saveSettings(changes, quiet = false) {
  const result = await call("save_settings", changes);
  if (!result) return false;
  if (!result.ok) {
    toast(result.error, true);
    return false;
  }
  App.settings = result.settings;
  App.restart = result.restart || [];
  if (result.settings && result.settings.theme) {
    const params = new URLSearchParams(location.search);
    if (!params.get("theme")) {
      store("abdoh.theme", result.settings.theme);
      applyTheme(result.settings.theme);
    }
  }
  for (const page of Object.values(App.pages)) if (page.settingsChanged) page.settingsChanged();
  if (!quiet) toast("Saved");
  return true;
}

/* ---------- pages ---------- */

function registerPage(name, page) {
  App.pages[name] = page;
  const button = $(`.nav button[data-page="${name}"]`);
  if (button) button.hidden = false;
}

function showPage(name) {
  if (!$(`#page-${name}`)) name = "home";
  const already = App.current === name && $(`#page-${name}`).classList.contains("active");
  if (already) return;
  Arrange.stop();
  App.revealed.clear();
  const previous = App.pages[App.current];
  if (App.current !== name && previous && previous.hide) previous.hide();
  App.current = name;
  if (HomeFind.bar) HomeFind.bar.close(false);
  $$(".page").forEach((p) => p.classList.toggle("active", p.id === `page-${name}`));
  $$(".nav button").forEach((b) => b.classList.toggle("active", b.dataset.page === name));
  store("abdoh.page", name);
  const page = App.pages[name];
  if (page && page.show) page.show();
  if (window.Studio.active()) window.Studio.redraw();
}

/* ---------- theme ---------- */

function applyTheme(theme) {
  if (theme === "light" || theme === "dark") document.documentElement.dataset.theme = theme;
  else delete document.documentElement.dataset.theme;
}

/* ---------- banner ---------- */

let bannerSource = null;

function showBanner(kind, text, source, action) {
  bannerSource = source;
  const banner = $("#banner");
  banner.dataset.kind = kind;
  $("#banner-text").textContent = text;
  const button = $("#banner-action");
  button.hidden = !action;
  if (action) {
    button.textContent = action.label;
    button.onclick = action.run;
  }
  banner.hidden = false;
}

function hideBanner(source) {
  if (source && source !== bannerSource) return;
  $("#banner").hidden = true;
  bannerSource = null;
}

/* ---------- status ---------- */

const STATUS = {
  "Listening": ["listening", "Listening", () => (App.controlMode
    ? "Just talk: tell me what to click or type (Esc twice or “stop controlling” ends it)"
    : App.watch
      ? "Just talk: no “Hey Abdoh” needed while I watch"
      : App.listening && App.listening.now
        ? $("#wake-call").hidden
          ? "Just talk: no “Hey Abdoh” needed in this lesson"
          : "I keep listening until you answer the call"
        : "")],
  "Paused": ["idle", "Paused", () => "Not listening for the wake word. The hotkey still works."],
  "Hotkey only": ["listening", "Hotkey only", () => `The wake word couldn't start. Press ${hotkeyText(App.settings.hotkey)} to talk.`],
  "Listening to you...": ["hearing", "Listening to you", () => "Go ahead, I'm listening"],
  "Thinking...": ["busy", "Thinking", () => "Working on it"],
  "Speaking": ["busy", "Speaking", () => "Press the stop button to interrupt"],
  "Starting...": ["idle", "Starting", () => "Loading the speech models, this takes a few seconds"],
};

const VOICES = { "Listening to you...": "hearing", "Thinking...": "thinking", "Speaking": "speaking",
  "Paused": "off", "Starting...": "off" };

function explainError(detail) {
  if (/microphone/i.test(detail)) {
    return "Abdoh can't use your microphone. Check that it's connected and not muted. Abdoh keeps trying.";
  }
  return `Voice input isn't working: ${detail}. You can still type requests.`;
}

function setStatus(status) {
  App.status = status;
  const error = status.startsWith("Error");
  const detail = error ? status.replace(/^Error:\s*/, "") : "";
  const [kind, label, hint] = error ? ["error", "Problem", () => detail] : STATUS[status] || ["idle", status, () => ""];
  $("#status").dataset.kind = kind;
  // what Abdoh's voice looks like now (voice.js, app.css)
  document.body.dataset.voice = VOICES[status] || "rest";
  $("#status-text").textContent = label;
  $("#status-hint").textContent = hint();
  const busy = status === "Thinking..." || status === "Speaking";
  const talk = $("#talk");
  talk.dataset.state = status === "Listening to you..." ? "hearing" : busy ? "busy" : "idle";
  talk.title = busy ? "Stop" : `Talk to Abdoh (${hotkeyText(App.settings.hotkey)})`;
  $("#talk-mic").toggleAttribute("hidden", busy);  // an SVG has no .hidden
  $("#talk-stop").toggleAttribute("hidden", !busy);
  if (status === "Listening" || status === "Paused") $("#listen-toggle").checked = status === "Listening";
  showTyping(status === "Thinking...");
  if (error) showBanner("error", explainError(detail), "status");
  else hideBanner("status");
}

/* ---------- conversation ---------- */

const MAX_MESSAGES = 200;

function avatar() {
  return el("span", { class: "logo avatar", html: ICON.logo, "aria-hidden": "true" });
}

/* What the AI shows in the chat outside a role (story 188): tables, math, code, drawings,
   charts and pictures, drawn by board.js under Abdoh's answer; the card grows while it's
   written. In the day's history as NUL "card <id>" NUL <text>. */
const CARD_LINE = /^\u0000card (\d+)\u0000([\s\S]*)$/;
function addChatCard(card) {
  if (!card || typeof Board === "undefined") return;  // board.js comes after app.js
  $("#chat-empty").hidden = true;
  const id = `chat-card-${card.id}`;
  const body = Board.render(card.text || "");
  const cards = (App.chatCards || []).filter((c) => c.id !== card.id);
  App.chatCards = [...cards, card].slice(-30);  // what "save it as a PDF" saves (story 206)
  const existing = document.getElementById(id);
  if (existing) {
    existing.querySelector(".bubble").replaceChildren(body);
  } else {
    const save = el("button", { class: "card-pdf", title: "Save this as a PDF in Documents → Abdoh → Boards",
      onclick: () => saveBoardPdf(false, save, false, (App.chatCards || []).find((c) => c.id === card.id) || card) },
      "Save as PDF");
    const message = el("div", { class: "msg abdoh chat-card", id }, el("span", { class: "avatar-gap", "aria-hidden": "true" }),
      el("div", { class: "card-col" }, el("div", { class: "bubble rich" }, body), el("div", { class: "card-actions" }, save)));
    const inner = $("#chat-inner");
    inner.insertBefore(message, $("#typing") || null);
  }
  scrollChat();
}

/* An email as it looks (story 189): its header, its HTML in a sandboxed frame (no scripts;
   the page's own policy blocks pictures from the web until "Show pictures"), or its text, and
   its attachments with Open and Save (to Downloads). The HTML is asked for when it's drawn
   (api.mail_page); the history has the card as NUL "mail <key>" NUL <json>. */
const MAIL_LINE = /^\u0000mail ([^\u0000]+)\u0000([\s\S]*)$/;
const MAIL_FRAME_MAX = 1400;  // px; a longer email scrolls inside its frame
function fileSize(bytes) {
  if (bytes >= 1e6) return `${(bytes / 1e6).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1e3))} KB`;
}
function mailFrame(card) {
  const frame = el("iframe", { class: "mail-frame", title: card.subject || "Email", referrerpolicy: "no-referrer",
    sandbox: "allow-same-origin" });
  const fit = () => {
    const doc = frame.contentDocument;
    if (!doc || !doc.documentElement) return;
    frame.style.height = `${Math.min(MAIL_FRAME_MAX, doc.documentElement.scrollHeight + 2)}px`;
  };
  frame.addEventListener("load", () => {
    const doc = frame.contentDocument;
    if (!doc) return;
    fit();
    doc.querySelectorAll("img").forEach((img) => img.addEventListener("load", fit));
    doc.addEventListener("click", (event) => {  // links open in the browser, never in the frame
      const link = event.target.closest && event.target.closest("a[href]");
      if (!link) return;
      event.preventDefault();
      call("open_link", link.getAttribute("href"));
    });
  });
  const load = async (pictures) => {
    const page = await call("mail_page", card.key, pictures);
    if (page) frame.srcdoc = page;
    else frame.replaceWith(el("p", { class: "mail-gone" }, "This email isn't kept any more: ask Abdoh to show it again."));
  };
  load(false);
  return { frame, load };
}
function addMailCard(card) {
  if (!card || !card.key) return;
  $("#chat-empty").hidden = true;
  const id = `mail-card-${card.key}`;
  if (document.getElementById(id)) return;
  const head = el("div", { class: "mail-top" },
    el("div", { class: "mail-subject" }, card.subject || "(no subject)"),
    el("div", { class: "mail-meta" }, el("b", {}, card.from || ""), card.date ? ` · ${card.date}` : ""),
    card.to ? el("div", { class: "mail-meta" }, `To: ${card.to}`, card.cc ? ` · Cc: ${card.cc}` : "") : null);
  const parts = [head];
  if (card.html) {
    const { frame, load } = mailFrame(card);
    if (card.remote) {
      const bar = el("div", { class: "mail-pictures" }, "Pictures from the web are off, so the sender can't see that you opened it.",
        el("button", { class: "btn small", type: "button", onclick: () => { bar.remove(); load(true); } }, "Show pictures"));
      parts.push(bar);
    }
    parts.push(frame);
  } else {
    parts.push(el("div", { class: "mail-text" }, card.text || ""));
  }
  if (card.attachments && card.attachments.length) {
    parts.push(el("div", { class: "mail-files" }, card.attachments.map((file) => el("div", { class: "mail-file" },
      el("span", { class: "mail-file-name", title: file.type }, `📎 ${file.name}`),
      el("span", { class: "mail-file-size" }, fileSize(file.size || 0)),
      el("button", { class: "btn small", type: "button", onclick: () => mailFile(card.key, file.index, "open") }, "Open"),
      el("button", { class: "btn small", type: "button", onclick: () => mailFile(card.key, file.index, "save") }, "Save")))));
  }
  const message = el("div", { class: "msg abdoh chat-card mail-card", id }, el("span", { class: "avatar-gap", "aria-hidden": "true" }),
    el("div", { class: "bubble rich" }, el("div", { class: "mail-box" }, parts)));
  $("#chat-inner").insertBefore(message, $("#typing") || null);
  scrollChat();
}
async function mailFile(key, index, how) {
  const result = await call("mail_attachment", key, index, how);
  if (result && !result.ok) toast(result.error, true);
  else if (result && how === "save") toast(`Saved in Downloads as ${result.name}.`);
}

function addHistory(line) {
  const card = CARD_LINE.exec(line);
  if (card) { addChatCard({ id: Number(card[1]), text: card[2] }); return; }
  const mail = MAIL_LINE.exec(line);
  if (mail) { try { addMailCard(JSON.parse(mail[2])); } catch (_) { /* a broken line: left out */ } return; }
  const match = /^(You|You \(phone\)|Abdoh): ([\s\S]*)$/.exec(line);
  const who = match ? (match[1] === "Abdoh" ? "abdoh" : "you") : "note";
  const phone = !!match && match[1] === "You (phone)";  // asked from your phone (abdoh/phone)
  const text = match ? match[2] : line;
  if (!text.trim()) return;
  $("#chat-empty").hidden = true;
  // "... [sent IMG_5632.png]": files the phone sent, on this computer now, or the ones you gave
  // in the message box: open them from here
  const sent = who === "you" ? /^([\s\S]*?)\s*\[sent (.+)\]$/.exec(text) : null;
  if (who === "you" && !phone) Box.heard(sent ? sent[1] : text);
  const open = (name, folder) => (phone ? phoneFile(folder ? "show_phone_file" : "open_phone_file", name) : phoneFile("open_sent", name, folder));
  const bubble = el("div", { class: "bubble" }, sent ? sent[1] : text);
  if (sent) {
    bubble.append(el("div", { class: "sent-files" }, sent[2].split(", ").map((name) => el("span", { class: "sent-file" },
      el("button", { class: "sent-open", type: "button", title: "Open it", onclick: () => open(name, false) }, `📎 ${name}`),
      el("button", { class: "sent-folder", type: "button", onclick: () => open(name, true) }, "Show in folder")))));
  }
  if (phone) bubble.prepend(el("span", { class: "from-phone", title: "Asked from your phone" }, "Phone"));
  const message = el("div", { class: `msg ${who}` }, who === "abdoh" ? avatar() : null, bubble);
  if (who !== "note") MessageBar.on(message, sent ? sent[1] : text, !!sent);
  const inner = $("#chat-inner");
  const typing = $("#typing");
  inner.insertBefore(message, typing || null);
  const messages = $$(".msg:not(#typing)", inner);
  if (messages.length > MAX_MESSAGES) messages[0].remove();
  scrollChat();
}

function replaceHistory(line) {
  const match = /^You: ([\s\S]*)$/.exec(line || "");
  if (!match) return addHistory(line);
  const inner = $("#chat-inner");
  const messages = $$(".msg:not(#typing)", inner);
  const last = messages[messages.length - 1];
  if (last && last.classList.contains("you") && !last.querySelector(".from-phone")) {
    const bubble = last.querySelector(".bubble");
    if (bubble) {
      bubble.textContent = match[1];
      MessageBar.on(last, match[1]);
      Box.said.pop();
      Box.heard(match[1]);
      scrollChat();
      return;
    }
  }
  addHistory(line);
}

/* You said it to someone else: it stays here, faintly, until the window is drawn again (it isn't
   kept anywhere), so a mistake is put right with one click. */
function notForMe(text) {
  const message = $$(".msg.you", $("#chat-inner")).reverse().find((m) => m.said === text && !m.classList.contains("not-mine"));
  if (!message) return;
  Box.said = Box.said.filter((said) => said !== text);
  if ((App.settings || {}).show_not_for_me === false) { message.remove(); return; }
  message.classList.add("not-mine");
  message.append(el("div", { class: "not-mine-line" }, "Not for me, I think. ",
    el("button", { type: "button", title: "Answer it after all", onclick: () => { message.remove(); call("meant_you", text); } }, "It was for you")));
  scrollChat();
}

/* Abdoh changed one of its own settings (you asked it, here or on the phone, or the phone's
   Settings): an open page shows the new value, where it is. */
async function settingChanged() {
  const result = await call("settings");
  if (result) {
    App.settings = result.settings;
    App.restart = result.restart || [];
    if (result.settings && result.settings.theme) {
      const params = new URLSearchParams(location.search);
      if (!params.get("theme")) {
        store("abdoh.theme", result.settings.theme);
        applyTheme(result.settings.theme);
      }
    }
    for (const page of Object.values(App.pages)) if (page.settingsChanged) page.settingsChanged(true);
  }
}

/* To a setting on the page that's open, by its card's title and its own name, and lit. */
function showSetting(section, label) {
  const cards = [...document.querySelectorAll(".page.active .card, .page.active details")];
  const titleOf = (c) => {
    const h2 = c.querySelector("h2");
    if (!h2) return "";
    const text = [...h2.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent).join("").trim();
    return text || h2.textContent.trim();
  };
  const card = cards.find((c) => titleOf(c) === section || c.dataset.usual === section);
  const named = (box) => label && [...box.querySelectorAll(".row")].find((r) => (r.querySelector(".label b") || {}).textContent === label);
  const row = (card && named(card)) || named($(".page.active"));
  if (row || card) goTo(row || card);
}

/* To a part of the page: whatever it's folded or hidden in opens. */
function goTo(target) {
  reveal(target);
  for (let box = target.closest("details"); box; box = box.parentElement.closest("details")) box.open = true;
  target.scrollIntoView({ block: "center", behavior: "smooth" });
  target.classList.add("lit");
  setTimeout(() => target.classList.remove("lit"), 2600);
}

/* A file sent with a message: open it, or show it in its folder. */
async function phoneFile(how, ...what) {
  const result = await call(how, ...what);
  if (result && !result.ok) toast(result.error, true);
}

/* Work going on in the background (story 187): above the chat, each with how long it's been
   at it, its latest step, and Stop; finished ones leave by themselves after a minute
   (Abdoh says so: abdoh/jobs.py), or with ×. */
let jobsShown = [];
let jobsTimer = null;
/* Things Abdoh keeps an eye on (story 191): under the background work, with Stop. */
let watchShown = [];
function renderWatching(items) {
  watchShown = items || [];
  renderJobs();
}
/* An away period (ABDOH_EPIC_25.md, story 323): with the jobs, until it ends. */
let awayShown = null;
function renderAway(view) {
  awayShown = view || null;
  renderJobs();
}
function renderJobs(items) {
  if (items) jobsShown = items.map((j) => ({ ...j, seen: Date.now() }));
  const box = $("#jobs");
  if (!box) return;
  box.hidden = !jobsShown.length && !watchShown.length && !awayShown;
  const long = (seconds) => (seconds < 60 ? "less than a minute" : `${Math.round(seconds / 60)} min`);
  box.replaceChildren(...jobsShown.map((job) => {
    const seconds = job.status === "running" ? job.seconds + (Date.now() - job.seen) / 1000 : job.seconds;
    const state = { running: `Working in the background · ${long(seconds)}`, done: "Done", failed: "Couldn't finish", stopped: "Stopped" }[job.status] || "";
    return el("div", { class: "job", "data-status": job.status },
      el("span", { class: "job-dot", "aria-hidden": "true" }),
      el("div", { class: "job-text" }, el("span", { class: "job-title", title: job.title }, job.title),
        el("span", { class: "job-step" }, job.status === "running" && job.step ? `${state} · ${job.step}` : state)),
      job.status === "running" ? el("button", { class: "btn small", type: "button", onclick: (e) => { e.currentTarget.disabled = true; call("stop_job", job.id); } }, "Stop")
        : el("button", { class: "icon-btn job-remove", type: "button", title: "Remove", "aria-label": `Remove ${job.title}`, html: svg("x"),
          onclick: () => { jobsShown = jobsShown.filter((j) => j.id !== job.id); renderJobs(); call("dismiss_job", job.id); } }));
  }), ...watchShown.map((watch) => el("div", { class: "job", "data-status": "watching" },
    el("span", { class: "job-dot", "aria-hidden": "true" }),
    el("div", { class: "job-text" }, el("span", { class: "job-title", title: watch.what }, watch.what),
      el("span", { class: "job-step", title: watch.last || "" }, `Keeping an eye on it · every ${watch.every}${watch.last ? ` · ${watch.last}` : ""}`)),
    el("button", { class: "btn small", type: "button", onclick: (e) => { e.currentTarget.disabled = true; call("stop_watch_for", watch.id); } }, "Stop"))),
  ...(awayShown ? [el("div", { class: "job", "data-status": "away" },
    el("span", { class: "job-dot", "aria-hidden": "true" }),
    el("div", { class: "job-text" }, el("span", { class: "job-title" }, `Away ${awayShown.when} · ${awayShown.audience === "everyone" ? "everyone" : "contacts only"}`),
      el("span", { class: "job-step", title: awayShown.answered.join(", ") },
        `“${awayShown.text}” · ${awayShown.count} got your reply${awayShown.count ? `: ${awayShown.answered.join(", ")}` : ""}`)),
    el("button", { class: "btn small", type: "button", title: "Who gets it: change it on the Connectors page", onclick: () => showPage("connectors") }, "Change"),
    el("button", { class: "btn small", type: "button", onclick: async (e) => {
      e.currentTarget.disabled = true;
      const r = await call("away_back");
      if (r && r.said) toast(r.said);
    } }, "I'm back"))] : []));
  clearInterval(jobsTimer);
  if (jobsShown.some((j) => j.status === "running")) jobsTimer = setInterval(() => renderJobs(), 30000);
}

/* Wake-up calls (ABDOH_EPIC_26.md, story 344B): the next one on Home's button, the list behind it,
   and the call itself over the page until you're up. */
let wakeList = null;
async function renderWakeUps() {
  const got = await call("wakeup", "list").catch(() => null);
  const next = got && got.ok && got.items[0];
  $("#wakeup-next").textContent = next ? WakeUps.clockText(next.clock) : "Wake-up";
  if (wakeList) wakeList.refresh();
}
function openWakeUps() {
  if (wakeList) return;
  const body = el("div");
  const dialog = openModal({ title: "Wake-up calls", body, onClose: () => { wakeList = null; } });
  wakeList = WakeUps.mount(body, { go: (what, id, fields) => call("wakeup", what, id, fields), said: (text) => toast(text) });
  return dialog;
}
function renderWakeCall(event) {
  const box = $("#wake-call");
  const was = box.hidden;
  box.hidden = !event;
  if (App.status === "Listening") setStatus(App.status);
  if (!event) return;
  $("#wake-call-title").textContent = event.check ? "Still up?" : event.title === "Wake-up call" ? "Time to get up" : event.title;
  $("#wake-call-text").textContent = event.text;
  $("#wake-call-snooze").hidden = !event.snooze || event.check;
  if (was) { showPage("home"); $("#wake-call-up").focus(); }
}
$("#wakeup-quick-btn").addEventListener("click", openWakeUps);
for (const [id, what] of [["up", "up"], ["snooze", "snooze"]]) {
  $(`#wake-call-${id}`).addEventListener("click", () => { $("#wake-call").hidden = true; call("wakeup", what); });
}

/* Buttons on a message (story 357): one bar for the whole conversation, that goes to the message
   under the mouse or with the keyboard focus (Tab reaches the last one, ↑ and ↓ the others). */
const AT_BOX = [["attach", "Files"], ["hint", "The line below"]];  // at the message box: only there or not (Arrange.parts)
Arrange.parts(["home.box"]);
const ON_MESSAGES = {  // the names are self_layout.py's too, for your voice
  "msg.you": [["copy", "Copy"], ["again", "Ask again"], ["edit", "Edit"], ["command", "Make this a command"]],
  "msg.abdoh": [["copy", "Copy"], ["say", "Say it again"]],
};
const MessageBar = {
  bar: null,
  at: null,

  on(message, text, files = false) {
    message.said = text;
    message.withFiles = files;
    $$(".msg[tabindex='0']", $("#chat-inner")).forEach((m) => { m.tabIndex = -1; });
    message.tabIndex = 0;
    if (this.at === message) this.at = null;
  },

  placeOf: (message) => (message.classList.contains("abdoh") ? "msg.abdoh" : "msg.you"),
  choices(message) {
    const text = message.said;
    if (message.classList.contains("abdoh")) return [
      ["copy", "copy", "Copy", () => this.copy(text)],
      ["say", "volume", "Say it again", async () => { if (await call("say_again", text) === false) toast("Abdoh is busy. Try again in a moment.", true); }],
    ];
    return [
      ["copy", "copy", "Copy", () => this.copy(text)],
      message.withFiles ? null : ["again", "again", "Ask again", () => sendText(text)],  // its files may be gone
      ["edit", "pencil", "Edit: put it in the message box", () => { const typed = Box.typed().trim(); Box.put(typed ? `${typed}\n${text}` : text); $("#prompt").focus(); }],
      ["command", "bolt", "Make this a command", () => { showPage("commands"); App.pages.commands.make(text); }],
    ].filter(Boolean);
  },

  async copy(text) {
    try { await navigator.clipboard.writeText(text); toast("Copied."); } catch (e) { toast("It couldn't be copied.", true); }
  },

  show(message) {
    if (!message || message.said === undefined || message === this.at || window.Studio.active()) return;
    this.at = message;
    this.bar = this.bar || el("div", { class: "msg-bar", role: "toolbar", "aria-label": "This message" });
    this.bar.replaceChildren(...this.buttons(message));
    if (this.bar.childNodes.length) message.append(this.bar); else this.bar.remove();
  },
  /* In your order, without what you hid (`all`: with it, while you customize). */
  buttons(message, all = false) {
    return Arrange.list(this.placeOf(message), this.choices(message), ([name]) => name, { all })
      .map(([name, icon, title, run]) => el("button", { class: "icon-btn", type: "button", tabindex: -1, "data-tool": name, title, "aria-label": title, html: svg(icon), onclick: run }));
  },
  /* While you customize: the last message of each kind shows all of its buttons. */
  arrange() {
    this.hide();
    $$(".msg-bar", $("#chat-inner")).forEach((bar) => bar.remove());
    if (!window.Studio.active()) return;
    for (const who of ["you", "abdoh"]) {
      const last = $$(`.msg.${who}`, $("#chat-inner")).filter((m) => m.said !== undefined && !m.withFiles).pop();
      if (last) last.append(el("div", { class: "msg-bar", "data-place": this.placeOf(last) }, this.buttons(last, true)));
    }
  },

  hide() {
    if (this.bar) this.bar.remove();
    this.at = null;
  },

  keys(e) {
    const message = e.target.closest(".msg");
    if (!message || e.ctrlKey || e.altKey || e.metaKey) return;
    const across = { ArrowLeft: -1, ArrowRight: 1 }[e.key], along = { ArrowUp: -1, ArrowDown: 1 }[e.key];
    if (across && this.at === message) {
      const buttons = [...this.bar.children], now = buttons.indexOf(document.activeElement);
      buttons[now < 0 ? (across > 0 ? 0 : buttons.length - 1) : (now + across + buttons.length) % buttons.length].focus();
    } else if (along) {
      const all = $$(".msg", $("#chat-inner")).filter((m) => m.said !== undefined);
      const next = all[all.indexOf(message) + along];
      if (!next) return;
      message.tabIndex = -1;
      next.tabIndex = 0;
      next.focus();
    } else if (e.key === "Escape") $("#prompt").focus();
    else return;
    e.preventDefault();
  },

  bind() {
    const list = $("#chat-inner");
    list.addEventListener("mouseover", (e) => this.show(e.target.closest(".msg")));
    list.addEventListener("mouseleave", () => { if (!list.contains(document.activeElement)) this.hide(); });
    list.addEventListener("focusin", (e) => this.show(e.target.closest(".msg")));
    list.addEventListener("focusout", (e) => { if (!list.contains(e.relatedTarget) && !list.matches(":hover")) this.hide(); });
    list.addEventListener("keydown", (e) => this.keys(e));
  },
};
MessageBar.bind();

/* A search over a page's long list (story 361): it only shows from 8 rows on. */
function listSearch(page, label, rows, more = {}) {
  Find.box(page, { label, rows, drawn: () => pageTools(page),
    place: (box) => { const bar = $(`#page-${page} .toolbar`); bar.insertBefore(box, bar.querySelector(".spacer")); }, ...more });
}

/* Ctrl+F on Home: today's conversation. */
const HomeFind = {
  bar: null, last: "",
  open() {
    this.bar = Find.bar({ label: "Search today's conversation", query: this.bar ? this.bar.query() : this.last, skip: ".msg-bar, .avatar, .empty",
      root: () => $("#chat-inner"), host: () => $("#chat"),
      closed: (back, words) => { this.bar = null; this.last = words; if (back) $("#prompt").focus(); } });
  },
  again() { if (this.bar) this.bar.again(); },
};
Keys.add({ id: "home.find", group: "Abdoh", label: "Search today's conversation", keys: "ctrl+f",
  when: () => App.current === "home" && !$(".modal-back"), run: () => HomeFind.open() });

/* A new day: the conversation starts empty (only today's is kept). */
function clearHistory() {
  $$(".msg:not(#typing)", $("#chat-inner")).forEach((message) => message.remove());
  if (!$("#typing")) $("#chat-empty").hidden = false;
}

function showTyping(on) {
  const existing = $("#typing");
  if (on && !existing) {
    $("#chat-empty").hidden = true;
    const typing = el("div", { class: "msg abdoh typing", id: "typing" }, avatar(), el("div", { class: "bubble" }, el("i"), el("i"), el("i")));
    $("#chat-inner").append(typing);
    scrollChat();
  } else if (!on && existing) {
    existing.remove();
    if (!$$(".msg", $("#chat-inner")).length) $("#chat-empty").hidden = false;
  }
}

function scrollChat() {
  const chat = $("#chat");
  requestAnimationFrame(() => { if (HomeFind.bar) HomeFind.again(); else chat.scrollTop = chat.scrollHeight; });
}

function renderHowToTalk() {
  const words = (App.settings.wake_words || []).filter((w) => w.split(" ").length > 1);
  const wake = words.length ? words.map((w) => `“${w.replace(/\b\w/g, (c) => c.toUpperCase())}”`) : ["“Hey Abdoh”"];
  const p = $("#how-to-talk");
  p.replaceChildren("Say ", el("b", {}, wake.slice(0, 2).join(" or ")), ", press ", ...kbds(App.settings.hotkey), ", or type below.");
  $("#composer-hint").textContent = App.settings.hotkey
    ? `Press ${hotkeyText(App.settings.hotkey)} anywhere to talk to Abdoh, or to stop a reply.`
    : "";
}

/* ---------- side bar ---------- */

/* The AI that answers: {name (in sentences), label (the sidebar's), status} — Claude, ChatGPT,
   OpenRouter's model. An older daemon sent only the status. */
function setClaude(value) {
  const info = typeof value === "string" ? { name: "Claude", label: "Claude", status: value } : (value || {});
  App.aiInfo = info;  // the AI card's "Answering now"
  App.ai = info.name || "Claude";
  showTrouble(info.trouble || "");
  for (const name of document.querySelectorAll(".ai-name")) name.textContent = App.ai;
  document.dispatchEvent(new CustomEvent("ai-changed"));
}
/* What to call the AI that answers, in a sentence ("Claude", "ChatGPT", "the AI"). */
function ai() { return App.ai || "Claude"; }
function Ai() { const name = ai(); return name[0].toUpperCase() + name.slice(1); }
function setWake(text) { App.wakeText = text; }  // Settings → "Listening with"

/* A dot on Settings while the AI can't answer (signed out, none connected), with the reason. */
function showTrouble(text) {
  const button = $('.nav button[data-page="settings"]');
  button.classList.toggle("trouble", !!text);
  button.title = text ? `${pageName("settings")}: ${text}` : pageName("settings");
}

const NAV = $$(".nav button").map((b) => b.dataset.page);  // the usual order of the pages
const navButton = (name) => $(`.nav button[data-page="${name}"]`);
const PAGE_NAMES = Object.fromEntries(NAV.map((name) => [name, navButton(name).querySelector("span").textContent]));
const NAV_TITLES = Object.fromEntries(NAV.map((name) => [name, navButton(name).title]));
const pageName = (name) => Arrange.label("sidebar", name, PAGE_NAMES[name]);  // yours, or the usual one

/* The pages in your order. A hidden one shows while it's open (by voice, from the Catalog). */
function arrangeSidebar() {
  const away = Arrange.hidden("sidebar");
  $(".nav").append(...Arrange.arranged(Arrange.value("sidebar").order, NAV).map(navButton));
  for (const name of NAV) {
    navButton(name).toggleAttribute("data-away", away.has(name));
    titled(navButton(name).querySelector("span"), "sidebar", name);
    navButton(name).title = pageName(name) === PAGE_NAMES[name] ? NAV_TITLES[name] : pageName(name);
  }
}

const titled = Arrange.title;  // (node, place, name): the title in it, as you call it

/* ---------- arranging a page (its parts are [data-part]) and its lists ---------- */

/* spec: parts() -> [{name, label, fixed}] in the usual order, hide (they can be hidden), lists() ->
   your own lists ({place, items}; each row on the page has its name in data-item), must() -> parts
   that show now whatever you hid, draw(): the page again. */
const Customize = {};
function customizable(page, spec) { Customize[page] = spec; }

/* A part's title on the page ("Your sites"), when it has one. */
const partTitle = (node) => node.querySelector(":scope > summary h2") || node.querySelector("h2");

/* After each drawing of a page: its Customize button, its name and its parts as you arranged and
   named them, without the hidden ones, and a line that shows those. */
function pageTools(page) {
  const spec = Customize[page];
  const content = $(`#page-${page} .content`);
  const head = content && content.querySelector(".page-head");
  if (!spec || !head) return;
  let button = head.querySelector(".arr-start");
  if (!button) {
    button = Arrange.button(() => window.Studio.open(), "Customize this page");
    head.append(button);
  }
  titled(head.querySelector("h1"), "sidebar", page);
  if (!spec.parts) return;
  const nodes = [...content.querySelectorAll(":scope > [data-part]")];
  if (!nodes.length) return;
  const by = new Map(nodes.map((n) => [n.dataset.part, n]));
  const order = Arrange.arranged(Arrange.value(page).order, spec.parts().map((p) => p.name)).filter((n) => by.has(n));
  if (order.join() !== nodes.map((n) => n.dataset.part).join()) {
    const before = nodes[0].previousElementSibling;
    before.after(...order.map((n) => by.get(n)));
  }
  const away = Arrange.hidden(page);
  const must = new Set(spec.must ? spec.must() : []);
  const hidden = order.filter((n) => away.has(n) && !must.has(n));
  for (const n of order) {
    by.get(n).toggleAttribute("data-away", hidden.includes(n) && !App.revealed.has(n));
    titled(partTitle(by.get(n)), page, n);
  }
  const old = content.querySelector(":scope > .away-line");
  if (old) old.remove();
  if (!hidden.length) return;
  const all = hidden.every((n) => App.revealed.has(n));
  const names = spec.parts().filter((p) => hidden.includes(p.name)).map((p) => Arrange.label(page, p.name, p.label)).join(", ");
  by.get(order[order.length - 1]).after(el("p", { class: "away-line" }, `${hidden.length} hidden: ${names} `,
    el("button", { class: "link-btn", type: "button", onclick: () => {
      for (const n of hidden) if (all) App.revealed.delete(n); else App.revealed.add(n);
      pageTools(page);
    } }, all ? "Hide" : "Show")));
}
App.revealed = new Set();  // hidden parts shown for now, until you leave the page

/* A link, the Catalog or your voice leads to something in a hidden part: it shows. */
function reveal(node) {
  const part = node && node.closest("[data-part][data-away]");
  if (!part) return;
  App.revealed.add(part.dataset.part);
  part.removeAttribute("data-away");
}

/* The buttons at the top of Home, and your suggestions in an empty chat. */
const TOP = [["control", "Control"], ["browser", "Browser"], ["wakeup", "Wake-up calls"], ["wake", "Wake word"], ["voice", "Voice replies"]];
const SUGGESTIONS = $$("#suggestions .chip").map((c) => c.textContent);
const MOST_SUGGESTIONS = 8;
const suggestions = () => (Arrange.value("home.suggestions").zones || {}).own || SUGGESTIONS;

function arrangeHome() {
  const away = Arrange.hidden("home.top");
  const nodes = Arrange.arranged(Arrange.value("home.top").order, TOP.map(([n]) => n)).map((n) => $(`.topbar [data-part="${n}"]`));
  $("#home-customize").before(...nodes);
  for (const node of nodes) {
    const name = node.dataset.part;
    node.toggleAttribute("data-away", away.has(name));
    if (name !== "wakeup") titled(node.querySelector("span"), "home.top", name);  // that one says when the next is
  }
  titled($("#chat-empty h1"), "home.top", "title");
  MessageBar.arrange();
  Arrange.parts(["home.box"], window.Studio.active());
  const list = suggestions();
  $("#suggestions").replaceChildren(...list.map((text) => el("button", { class: "chip", "data-item": text, onclick: () => sendText(text) }, text)),
    ...(window.Studio.active() && list.length < MOST_SUGGESTIONS ? [el("button", { class: "chip chip-add", "data-item": "" }, "Add your own")] : []));
}

/* These places changed while you customize (null: any): what shows them is drawn again. */
async function drawAgain(places) {
  const has = (...some) => !places || places.some((p) => some.includes(p));
  if (has("sidebar")) arrangeSidebar();
  if (has("home.top", "home.suggestions", "home.box", ...Object.keys(ON_MESSAGES))) arrangeHome();
  if (has("home.cards")) window.Cards.draw();
  const page = App.current, spec = Customize[page];
  if (!spec) { titled($(`#page-${page} h1`), page === "home" ? "home.top" : "sidebar", page === "home" ? "title" : page); return; }
  if (spec.lists && has(...spec.lists().map((l) => l.place))) await spec.draw();
  pageTools(page);
}

/* Your layout changed by voice or in another window: what shows it is drawn again. */
function layoutChanged(view) {
  if (!Arrange.changed(view)) return;
  window.Studio.wear();
  window.Studio.redraw();
  window.Cards.draw();
  arrangeSidebar();
  arrangeHome();
  if (Customize[App.current]) { Customize[App.current].draw(); pageTools(App.current); }
  for (const page of Object.values(App.pages)) if (page.layoutChanged) page.layoutChanged();
}
function setVoice(on) { $("#voice-toggle").checked = !!on; }
// Why Abdoh can't hear you over its own voice ("" when it can).
function setHearing(why) { App.hearing = why || ""; }
// The mode that is on ("" for none): a chip on Home, and the Modes page marks it.
function setMode(name) {
  App.mode = name || "";
  const chip = $("#mode-chip");
  if (!chip) return;
  chip.hidden = !App.mode;
  $("#mode-chip-name").textContent = App.mode ? `${App.mode} mode` : "";
}

/* The board (Act as): a role's code, equations and steps as cards {id, text}, one per answer;
   the newest grows while Claude writes it (same id: replaced). null clears it. */
function addToBoard(card) {
  const board = App.board || [];
  if (card == null) { App.board = []; App.boardPictures = {}; }
  else if (board.length && board[board.length - 1].id === card.id) App.board = [...board.slice(0, -1), card];
  else App.board = [...board, card].slice(-30);
  if (window.Roles) window.Roles.board(card);
}

/* In a lesson Abdoh keeps listening without the wake word: {on: in lessons, now: right now}. */
function setListening(listening) {
  App.listening = listening || { on: false, now: false };
  if (App.status === "Listening") setStatus(App.status);
}

/* Abdoh is watching the screen ({goal, suggest}), or not (null). */
function setWatch(watch) {
  App.watch = watch || null;
  const chip = $("#watch-chip");
  if (!chip) return;
  chip.hidden = !App.watch;
  const tips = Boolean(App.watch && App.watch.suggest);
  $("#watch-chip-name").textContent = tips ? "Watching · suggestions on" : "Watching your screen";
  chip.title = App.watch
    ? `Watching: ${App.watch.goal}. ${tips ? "Mistakes and suggestions (say “stop suggesting” to stop them)" : "Only mistakes (say “you can suggest things too” for tips)"}. Say “stop watching” or press ✕.`
    : "";
  if (App.status === "Listening") setStatus(App.status);
}

/* Live hands-free Control Mode: Abdoh listens without the wake word and acts on your screen. */
function setControlMode(on) {
  App.controlMode = Boolean(on);
  const chip = $("#control-chip");
  const btn = $("#control-quick-btn");
  if (chip) {
    chip.hidden = !App.controlMode;
    chip.title = App.controlMode
      ? "Control mode is on: just talk to tell Abdoh what to click or type. Move your mouse to interrupt a step, or press Esc twice / ✕ to exit."
      : "";
  }
  if (btn) {
    btn.hidden = App.controlMode;
    btn.classList.toggle("active", App.controlMode);
  }
  if (App.status === "Listening") setStatus(App.status);
}

function setRole(name) {
  App.role = name || "";
  const chip = $("#role-chip");
  if (!chip) return;
  chip.hidden = !App.role;
  $("#role-chip-name").textContent = App.role;
  $("#role-chip-name").title = App.role ? `Acting as ${App.role} (Act as)` : "";
}

/* ---------- events from Abdoh ---------- */

function setActivity(text) {
  if (App.status === "Thinking..." || App.status === "Speaking") $("#status-hint").textContent = `${text}…`;
}

const HANDLERS = {
  status: setStatus,
  activity: setActivity,
  history: addHistory,
  history_replace: replaceHistory,
  not_for_me: notForMe,
  jobs: renderJobs,
  watching: renderWatching,
  away: renderAway,
  wake_call: renderWakeCall,
  wakeups: renderWakeUps,
  chat_card: addChatCard,
  mail_view: addMailCard,
  clear: clearHistory,
  chat_back: (lines) => { clearHistory(); lines.forEach(addHistory); },
  claude: setClaude,
  wake: setWake,
  hearing: setHearing,
  mode: setMode,
  role: setRole,
  watch: setWatch,
  listening: setListening,
  board: addToBoard,
  setting_changed: settingChanged,  // Abdoh changed one of its settings (asked, or the phone)
  save_board: (asked) => (asked && asked.phone
    ? saveBoardPdf(false, null, true, null, !!asked.newest) : saveBoardPdf(true)),
  board_picture: (picture) => {
    App.boardPictures = { ...(App.boardPictures || {}), [picture.what]: picture };
    for (const figure of document.querySelectorAll(".board-picture")) {
      if (figure.dataset.what === picture.what && figure.fill) figure.fill(picture);
    }
  },
  voice: setVoice,
  gpu: (text) => { App.gpu = text || ""; },
  voice_download: (value) => { App.voiceDownload = value || null; },
  page: showPage,
  layout: layoutChanged,
  shortcuts: shortcutsChanged,
  started: startedNote,
  update: setUpdate,  // installing an update: how it's going
  remote_control: setRemote,  // the phone uses the mouse and keyboard (story 160)
  ai_control: setAiControl,  // the AI uses the mouse and keyboard (epic 21)
  control_mode: setControlMode,  // live hands-free Control Mode (epic 21)
};

/* Your shortcuts changed (abdoh_core/shortcuts.py): they work at once, and what shows them is right. */
function shortcutsChanged(view) {
  Keys.wear(view);
  const talk = Keys.everywhere().find((s) => s.id === "talk");
  if (talk) App.settings.hotkey = talk.keys[0] || "";
  renderHowToTalk();
  if (typeof Shortcuts !== "undefined") Shortcuts.redraw();
}

/* The keys of one of your commands or modes (story 360): shown on its card, and a field for its
   editor. New ones count from Save on: `keep(name)`. */
const keysOf = (kind, name) => ((Keys.everywhere().find((s) => s.id === `${kind}:${name}`) || {}).keys || [])[0] || "";
function keysChip(kind, name) {
  const keys = keysOf(kind, name);
  return keys ? el("span", { class: "keys", title: "Works in every app" }, Keys.parts(keys).map((k) => el("kbd", {}, k))) : null;
}
function keysField(kind, name, waiting) {
  const had = name ? keysOf(kind, name) : "";
  let now = waiting === undefined ? had : waiting;
  const box = el("div");
  need("shortcuts.js").then(() => box.append(Shortcuts.field({
    label: name || "this", keys: () => [now].filter(Boolean),
    set: async (keys, sure) => {
      const got = keys ? await call("shortcut_set", `${kind}:${name || ""}`, keys, sure, true) : { ok: true };
      if (got && got.ok) now = keys || "";
      return got;
    },
  })));
  return {
    box, now: () => now,
    keep: async (saved) => {
      if (now === had) return;
      const got = await call("shortcut_set", `${kind}:${saved}`, now, true);
      if (got && got.ok) shortcutsChanged(got);
      else if (got) toast(`Saved, but without the keys: ${got.error}`, true);
    },
  };
}

/* When it starts by itself, in the editors (web/starts.js): kept with Save, like the keys. `starts`:
   all of this kind; `waiting`: changed ones of an editor that opens again. */
function startsField(kind, name, starts, waiting, blocked) {
  const box = el("div");
  let made = null;
  need("starts.js").then(() => {
    const has = (starts || []).filter((s) => name && s.name.toLowerCase() === name.toLowerCase());
    made = Starts.field({ kind, starts: waiting || has, blocked });
    box.append(made.box);
  });
  return { box, now: () => (made ? made.now() : waiting), keep: async (saved) => { if (made) await made.keep(saved); } };
}
/* "when Spotify opens" on its card: only what's switched on. */
const startsOf = (starts, name) => (starts || []).filter((s) => s.on && s.name.toLowerCase() === name.toLowerCase());

/* While the phone uses this computer's mouse and keyboard: a banner with Stop, so someone at
   the computer knows. */
function setRemote(value) {
  if (value && value.on) {
    showBanner("info", `${value.phone || "Your phone"} is using this computer: its taps click and its typing types here.`, "remote",
      { label: "Stop", run: () => { call("stop_phone_remote"); hideBanner("remote"); } });
  } else hideBanner("remote");
}

/* While Abdoh's AI uses this computer's mouse and keyboard: a banner with Stop. */
function setAiControl(on) {
  if (on) {
    showBanner("info", "Abdoh is using your mouse and keyboard — move your mouse, press Esc twice, or click Stop.", "ai-control",
      { label: "Stop", run: () => { call("stop_speaking"); hideBanner("ai-control"); } });
  } else hideBanner("ai-control");
}

function handleEvent([kind, value]) {
  const handler = HANDLERS[kind];
  if (handler) handler(value);
  for (const page of Object.values(App.pages)) if (page.event) page.event(kind, value);
}

/* The call waits in Abdoh until something happens: it's here at once, and a quiet Abdoh costs
   nothing. A flood of events (words as they're said) is taken in turns, fewer in the tray. */
const EVENTS_WAIT = 20;  // seconds
let nextPoll = 0;

async function poll() {
  nextPoll = 0;
  let failed = false;
  try {
    for (const event of await App.api.events(EVENTS_WAIT)) {
      try { handleEvent(event); } catch (e) { console.error("event", event && event[0], e); }
    }
  } catch (e) {
    console.error("events", e);
    failed = true;
  }
  nextPoll = setTimeout(poll, failed || document.hidden ? 1000 : 60);
}

document.addEventListener("visibilitychange", () => {  // opened: what came meanwhile, now
  if (!document.hidden && nextPoll) { clearTimeout(nextPoll); poll(); }
});

/* ---------- what you do ---------- */

async function sendText(text, files = []) {
  text = text.trim();
  if (!text) return true;
  return files.length ? call("send", text, files.map((f) => f.path)) : call("send", text);
}

/* The message box (story 353): what you typed and didn't send is there again after a restart,
   and ↑ in the empty box brings back what you asked before. Files go with it: chosen with the
   clip, dropped anywhere in the window, or pasted. */
const Box = {
  MOST: 10,
  BYTES: 25 * 1024 * 1024,  // of a dropped or pasted file; the clip takes any
  files: [],  // [{path, name, size, kind, picture?}]
  drafts: CodohReplies.drafts("abdoh.draft", 1),
  said: [],  // what you asked, the oldest first: typed or said, here
  timer: 0,

  typed: () => $("#prompt").value,

  put(text) {
    const box = $("#prompt");
    box.value = text;
    box.setSelectionRange(text.length, text.length);
    this.changed();
  },

  changed() {
    $("#send").disabled = !this.typed().trim();
    if (!this.timer) this.timer = setTimeout(() => this.keep(), 400);
  },

  keep() {
    clearTimeout(this.timer);
    this.timer = 0;
    this.drafts.keep("home", this.typed(), this.files);
  },

  /* ----- files ----- */

  add(files) {
    const fresh = (files || []).filter((f) => !this.files.some((had) => had.path === f.path));
    if (this.files.length + fresh.length > this.MOST) toast(`At most ${this.MOST} files with one message.`, true);
    this.files = [...this.files, ...fresh].slice(0, this.MOST);
    this.drawFiles();
    this.changed();
  },

  drawFiles() {
    const row = $("#prompt-files");
    row.hidden = !this.files.length;
    row.replaceChildren(...this.files.map((file) => el("div", { class: "box-file", title: file.name },
      file.picture ? el("img", { src: file.picture, alt: "" }) : null,
      el("span", {}, file.name), el("small", {}, fileSize(file.size)),
      el("button", { type: "button", "aria-label": `Leave out ${file.name}`, onclick: () => {
        this.files = this.files.filter((f) => f !== file);
        this.drawFiles();
        this.changed();
        $("#prompt").focus();
      } }, "×"))));
    $("#prompt").placeholder = !this.files.length ? "Type a request…"
      : `What should Abdoh do with ${this.files.length > 1 ? "them" : "it"}?`;
  },

  took(result) {
    if (!result) return;
    this.add(result.files);
    if (result.error) toast(result.error, true);
  },

  async pick() {
    this.took(await call("attach_pick"));
    $("#prompt").focus();
  },

  /* Files that came into the page have no path: Abdoh keeps a copy (abdoh/attach.py). */
  async take(list) {
    for (const file of [...list].slice(0, this.MOST + 1 - this.files.length)) {
      if (file.size > this.BYTES) { toast(`“${file.name}” is too big to drop or paste (25 MB at most). Use the clip for this one.`, true); continue; }
      const data = await new Promise((done) => {
        const reader = new FileReader();
        reader.onload = () => done(reader.result);
        reader.onerror = () => done("");  // a folder, or gone
        reader.readAsDataURL(file);
      });
      if (data) this.took(await call("attach_data", file.name || "pasted", data));
      else toast(`“${file.name}” couldn't be read. A folder can't be dropped: choose the files in it.`, true);
    }
    $("#prompt").focus();
  },

  async send() {
    const text = this.typed(), files = this.files;
    if (!text.trim()) return;
    $("#prompt").value = "";
    this.files = [];
    if (files.length) this.drawFiles();
    this.changed();
    this.keep();
    $("#prompt").focus();
    const sent = await sendText(text, files);
    if (!sent || sent.ok === false) {  // a file is gone, or Abdoh is: nothing is lost
      this.put(this.typed() ? `${text}\n${this.typed()}` : text);
      this.add(files);
      if (sent && sent.error) toast(sent.error, true);
    }
  },

  /* A file over the window: dropped anywhere, it's for Abdoh (it never opens over the page). */
  bindFiles() {
    const inner = $(".composer-inner");
    const mine = (e) => !e.defaultPrevented && e.dataTransfer && [...e.dataTransfer.types].includes("Files");
    addEventListener("dragover", (e) => { if (mine(e)) { e.preventDefault(); inner.classList.add("drop"); } });
    addEventListener("dragleave", (e) => { if (!e.relatedTarget) inner.classList.remove("drop"); });
    addEventListener("drop", (e) => {
      inner.classList.remove("drop");
      if (!mine(e)) return;
      e.preventDefault();
      showPage("home");
      this.take(e.dataTransfer.files);
    });
    $("#prompt").addEventListener("paste", (e) => {
      const files = e.clipboardData ? [...e.clipboardData.files] : [];
      if (!files.length || e.clipboardData.getData("text/plain")) return;  // Word and Excel add a picture of the text
      e.preventDefault();
      this.take(files);
    });
    $("#attach").addEventListener("click", () => this.pick());
  },

  heard(text) {
    this.said.push(text);
    if (this.said.length > 100) this.said.shift();
  },
};
const recall = CodohReplies.recall({ list: () => [...Box.said].reverse(), typed: Box.typed, show: (text) => Box.put(text) });

function bindHome() {
  const prompt = $("#prompt");
  const send = $("#send");
  const draft = Box.drafts.get("home");
  prompt.value = draft.text;
  send.disabled = !prompt.value.trim();
  Box.files = draft.files;
  if (Box.files.length) Box.drawFiles();
  Box.bindFiles();
  prompt.addEventListener("input", () => Box.changed());
  addEventListener("pagehide", () => { if (Box.timer) Box.keep(); });  // closed right after the last word
  prompt.addEventListener("keydown", (e) => {
    if (recall.key(e)) return;
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      send.click();
    }
  });
  send.addEventListener("click", () => Box.send());
  $("#home-customize").innerHTML = Arrange.icon("arrange");
  $("#home-customize").addEventListener("click", () => window.Studio.open());
  $("#talk").addEventListener("click", () => {
    const busy = App.status === "Thinking..." || App.status === "Speaking";
    call(busy ? "stop_speaking" : "talk");
  });
  $("#listen-toggle").addEventListener("change", (e) => call("set_paused", !e.target.checked));
  $("#voice-toggle").addEventListener("change", (e) => call("set_voice", e.target.checked));
  $("#banner-close").addEventListener("click", () => hideBanner());
  $$(".nav button").forEach((b) => b.addEventListener("click", () => showPage(b.dataset.page)));
  $("#side-customize").prepend(el("span", { html: Arrange.icon("arrange"), style: "display:contents" }));
  $("#side-customize").addEventListener("click", () => window.Studio.open());
  Keys.add({ id: "stop", fixed: true, group: "Abdoh", label: "Stop Abdoh talking or thinking", keys: "esc", soft: true,
    when: () => App.status === "Thinking..." || App.status === "Speaking", run: () => { call("stop_speaking"); } });
}

/* ---------- updates ---------- */

/* Safe Markdown-lite renderer for release notes in Abdoh's update modal and settings card. */
function renderUpdateNotes(notes, cls = "update-notes-body") {
  const box = el("div", { class: cls });
  if (window.AbdohMarkdown && typeof window.AbdohMarkdown.parse === "function" && typeof window.AbdohMarkdown.render === "function") {
    box.append(window.AbdohMarkdown.render(window.AbdohMarkdown.parse(String(notes || ""))));
    return box;
  }
  const inline = (line) => {
    const out = [];
    for (const part of String(line).split(/(`[^`]+`|\*\*[^*]+\*\*)/g)) {
      if (!part) continue;
      if (part.startsWith("`") && part.endsWith("`")) out.push(el("code", {}, part.slice(1, -1)));
      else if (part.startsWith("**") && part.endsWith("**")) out.push(el("strong", {}, part.slice(2, -2)));
      else out.push(part);
    }
    return out;
  };
  let list = null;
  for (const raw of String(notes || "").split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) { list = null; continue; }
    if (/^#{1,4}\s+/.test(line)) {
      list = null;
      box.append(el("h4", {}, ...inline(line.replace(/^#{1,4}\s+/, ""))));
    } else if (/^[-*•]\s+/.test(line)) {
      if (!list) { list = el("ul", {}); box.append(list); }
      list.append(el("li", {}, ...inline(line.replace(/^[-*•]\s+/, ""))));
    } else {
      list = null;
      box.append(el("p", {}, ...inline(line)));
    }
  }
  return box;
}

function openUpdateNotes(update) {
  if (!update) return;
  const when = update.published_at ? new Date(update.published_at) : null;
  const dateLine = when && !Number.isNaN(when.getTime()) ? `Released ${when.toLocaleDateString()}` : "";
  const meta = [update.title && update.title !== `v${update.version}` ? update.title : "", `You have v${update.current || App.version || ""}`, dateLine].filter(Boolean).join(" · ");
  const body = el("div", {},
    meta ? el("p", { class: "update-notes-meta" }, meta) : null,
    update.notes ? renderUpdateNotes(update.notes)
      : el("p", { class: "update-notes-meta" }, "No release notes were included with this version."));
  const actions = [];
  if (update.url) {
    actions.push(el("button", { class: "btn", onclick: () => call("open_link", update.url) }, "Open on GitHub"));
  }
  actions.push(
    el("button", { class: "btn", onclick: () => dialog.close() }, "Close"),
    el("button", { class: "btn primary", onclick: async (e) => {
      e.currentTarget.disabled = true;
      dialog.close();
      await installUpdate();
    } }, `Install v${update.version}`),
  );
  const dialog = openModal({ title: `What's new in Abdoh v${update.version}`, body, actions, wide: true });
}

/* A newer Abdoh: "Install now" downloads it here, then Abdoh closes, installs it quietly and
   opens again. No browser, nothing to click. */
function showUpdate(update) {
  App.update = update;
  const going = update.installing && update.installing.state;
  if (going && going !== "idle") return setUpdate(update.installing);
  showBanner("info", `Abdoh ${update.version} is out (you have ${update.current}).`, "update",
    update.notes ? { label: "What's new", run: () => openUpdateNotes(update) }
      : { label: "Install now", run: installUpdate });
}

async function installUpdate() {
  const status = await call("install_update");
  if (status) setUpdate(status);
  return status;
}

/* How the update is going: {state: downloading | installing | failed, version, percent, error}. */
function setUpdate(status) {
  App.updating = status || null;
  if (!status || status.state === "idle") return;
  if (status.state === "downloading") {
    showBanner("info", `Downloading Abdoh ${status.version}: ${status.percent || 0}%. Abdoh works as usual meanwhile.`, "update");
  } else if (status.state === "installing") {
    showBanner("info", `Installing Abdoh ${status.version}: Abdoh closes now and opens again in a moment.`, "update");
  } else if (status.state === "failed") {
    showBanner("error", status.error || "The update didn't work.", "update", { label: "Try again", run: installUpdate });
  }
  const row = document.getElementById("update-controls");
  if (row && row.refresh) row.refresh();
}

async function checkUpdate(force = false) {
  const update = await call("check_update", force);
  if (update && update.available) showUpdate(update);
  else App.update = null;
  return update;
}

/* ---------- a microphone that's turned down ---------- */

async function checkMicVolume() {
  /* A muted or quiet microphone is the usual reason Abdoh mishears: offer to fix it. */
  const mic = await call("mic_volume");
  if (!mic || !mic.ok || !(mic.muted || mic.volume < 50)) return hideBanner("mic");
  const text = mic.muted ? "Your microphone is muted in Windows, so Abdoh can't hear you."
    : `Your microphone is turned down in Windows (${mic.volume}%), so Abdoh may mishear you.`;
  showBanner("warn", text, "mic", { label: "Turn it up", run: async () => {
    const fixed = await call("fix_mic_volume");
    if (fixed && fixed.ok) { hideBanner("mic"); toast("Microphone turned up."); }
    else if (fixed) toast(fixed.error, true);
  } });
}

/* ---------- start ---------- */

async function start() {
  App.api = await Bridge.ready;
  const boot = (await call("boot")) || {};
  App.settings = boot.settings || {};
  App.restart = boot.restart || [];
  App.version = boot.version || "";
  App.demo = !!boot.demo;
  Arrange.setup({ view: boot.layout, save: (place, value) => call("layout_save", place, value) });
  Keys.wear(boot.shortcuts);
  arrangeSidebar();
  arrangeHome();
  window.Cards.draw();
  const params = new URLSearchParams(location.search);
  const initialTheme = params.get("theme") || (App.settings && App.settings.theme) || store("abdoh.theme") || "system";
  applyTheme(initialTheme);
  if (!params.get("theme") && App.settings && App.settings.theme) store("abdoh.theme", App.settings.theme);
  window.Studio.wear();
  const state = boot.state || {};
  (state.history || []).forEach(addHistory);
  watchShown = state.watching || [];
  awayShown = state.away || null;
  renderJobs(state.jobs || []);
  if (state.claude) setClaude(state.claude);
  if (state.wake) setWake(state.wake);
  setHearing(state.hearing);
  setMode(state.mode);
  setRole(state.role);
  setWatch(state.watch);
  setControlMode(state.control_mode);
  if (state.remote) setRemote(state.remote);
  renderWakeCall(state.wake_call || null);
  renderWakeUps();
  if (state.ai_control) setAiControl(state.ai_control);
  App.listening = state.listening || { on: false, now: false };
  App.board = state.board || [];
  App.boardPictures = state.pictures || {};
  App.gpu = state.gpu || ""; // speech recognition on the graphics card: how it's going
  App.voiceDownload = state.voice_download || null; // a natural voice downloading
  setVoice(state.voice !== false);
  setStatus(state.status || "Starting...");
  renderHowToTalk();
  bindHome();
  $("#watch-chip-end").addEventListener("click", async () => {
    await call("stop_watching");
    setWatch(null);
    toast("Stopped watching your screen.");
  });
  const controlBtn = $("#control-quick-btn");
  if (controlBtn) {
    controlBtn.addEventListener("click", async () => {
      const claude = (App.settings && App.settings.claude) || {};
      if (claude.allow_screen === false || claude.allow_control === false) {
        toast("Turn on “Look at your screen” and “Use your mouse and keyboard” in Permissions first.", true);
        return;
      }
      await call("toggle_control_mode");
    });
  }
  const controlEnd = $("#control-chip-end");
  if (controlEnd) {
    controlEnd.addEventListener("click", async () => {
      await call("stop_control_mode");
      setControlMode(false);
      toast("Control mode is off.");
    });
  }
  loadLamps(); // for the lamp pickers in commands and modes
  for (const page of Object.values(App.pages)) if (page.boot) page.boot(boot);
  const first = Arrange.option("sidebar", "start", "last");
  showPage(params.get("page") || (first === "last" ? store("abdoh.page") : first) || "home");
  const reportFocus = () => call("window_focused", !document.hidden && document.hasFocus());
  window.addEventListener("focus", reportFocus);
  window.addEventListener("blur", reportFocus);
  document.addEventListener("visibilitychange", reportFocus);
  reportFocus();
  poll();
  setTimeout(() => checkUpdate(false), 5000);
  setInterval(async () => {  // Abdoh runs for weeks; one it told you about doesn't come back by itself
    const update = await call("check_update", false);
    if (update && update.available && !(App.update && App.update.version === update.version)) showUpdate(update);
  }, 6 * 3600 * 1000);
  setTimeout(() => { if ($("#banner").hidden) checkMicVolume(); }, 2500);
}

window.addEventListener("DOMContentLoaded", start);
