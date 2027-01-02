/* Abdoh on your phone (ABDOH_EPIC_10.md, 3.5): pair once, then the conversation with Abdoh on
   your computer. It asks for new events and waits for them (long polling, /api/events), so it
   copes with a flaky mobile network and never misses one. ?demo shows it with made-up data. */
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

const KEY = "abdoh.key";
const SPEAK = "abdoh.speak";
const LOCATE = "abdoh.locate";
const THEME = "abdoh.theme";
const TODAY = "abdoh.today"; // today's conversation, as this phone saw it last
const params = new URLSearchParams(location.search);
const DEMO = params.has("demo");
const WAIT_MS = 35000; // the computer answers within 25 s, even with nothing new
const RETRY_MS = [1000, 2000, 4000, 8000];
const AWAY_MS = 3000; // in the background for longer: what it was waiting for may never come
const MAX_MESSAGES = 300;
const LINE = /^(You|You \(phone\)|Abdoh): ([\s\S]*)$/;
const SHARE_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 15V3M7 8l5-5 5 5"/><path d="M5 12v7a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-7"/></svg>';

const S = {
  key: null, me: "", boot: "", seq: 0, online: null, polling: false, retry: 0, wake: null,
  status: "", activity: "", busy: false, ai: "Claude",
  live: null, // the bubble a reply to this phone is growing in, sentence by sentence
  final: true, // the reply to the last request is shown in full
  pending: [], // what this phone sent, until the computer shows it: [{node, text}]
  attached: null, // a file for the next message: {name, size, id (once on the computer), progress, failed, xhr}
  speak: localStorage.getItem(SPEAK) !== "0",
  steps: null, // the steps of the request being answered: {node, box, title, list, count, done}
  asked: 0, answered: 0, // this phone's requests that reached the computer, and those answered
  cut: 0, // replies to the requests up to this one aren't said (stopped, or the call ended)
  asking: null, // the request that waits for what's new
  again: false, away: 0, // ask again at once; when the app went to the background
};

const $ = (selector) => document.querySelector(selector);

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attrs)) {
    if (value === null || value === undefined || value === false) continue;
    if (name === "html") node.innerHTML = value; // only the page's own icons
    else if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else node.setAttribute(name, value === true ? "" : value);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

/* ---------- talking to Abdoh on your computer ---------- */

class Unpaired extends Error {}

async function api(method, path, body, { timeout = 20000, keepalive = false } = {}) {
  if (DEMO) return window.AbdohDemo.api(method, path, body);
  const headers = {};
  if (S.key) headers.Authorization = `Bearer ${S.key}`;
  let payload;
  if (body instanceof Blob || body instanceof ArrayBuffer) payload = body;
  else if (body !== undefined) {
    payload = JSON.stringify(body);
    headers["Content-Type"] = "application/json";
  }
  const abort = new AbortController();
  const timer = setTimeout(() => abort.abort(), timeout);
  if (path.startsWith("/api/events")) S.asking = abort;
  let response;
  try {
    response = await fetch(path, { method, headers, body: payload, cache: "no-store", signal: abort.signal, keepalive });
  } finally {
    clearTimeout(timer);
    if (S.asking === abort) S.asking = null;
  }
  if (response.status === 401 && path !== "/api/pair") throw new Unpaired();
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(data.error || `Your computer answered ${response.status}.`);
    error.shown = true; // a message for people
    error.status = response.status;
    throw error;
  }
  if (S.online === false && path !== "/api/pair") {
    online(true);
    S.retry = 0;
    if (S.wake) {
      const wake = S.wake;
      S.wake = null;
      wake();
    }
  }
  return data;
}

/* ---------- starting: pairing, or the conversation ---------- */

function pairCode() { return new URLSearchParams(location.hash.slice(1)).get("pair") || ""; }
function forgetCode() { history.replaceState(null, "", location.pathname + location.search); }
function standalone() { return navigator.standalone === true || matchMedia("(display-mode: standalone)").matches; }
function iPhone() { return /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1); }

/* In Safari on an iPhone, the key must be made inside the Home Screen app (it keeps its own
   storage): first say how to add it there. The link keeps its code for the app. */
function needsInstall() {
  if (DEMO) return params.get("demo") === "install";
  return iPhone() && !standalone() && !params.has("browser");
}

function deviceName() {
  const agent = navigator.userAgent;
  if (/iPad/.test(agent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1)) return "iPad";
  if (/iPhone/.test(agent)) return "iPhone";
  if (/Android/.test(agent)) return "Android phone";
  return "Phone";
}

function applyPhoneTheme(theme) {
  if (params.get("theme")) return; // URL override (screenshots / demo)
  if (theme === "light" || theme === "dark") document.documentElement.dataset.theme = theme;
  else delete document.documentElement.dataset.theme;
  try { localStorage.setItem(THEME, theme || "system"); } catch (error) { /* private mode */ }
  wearLook(Looks.options());
}

/* The window's look (looks.js), kept for the next start: the app opens in it at once. The phone's
   own bar at the top gets the frame's colour. */
const LOOK = "abdoh.look";
function wearLook(look) {
  Looks.wear(look);
  try { localStorage.setItem(LOOK, JSON.stringify(look || {})); } catch (error) { /* private mode */ }
  const colour = getComputedStyle(document.documentElement).getPropertyValue("--frame").trim();
  for (const meta of document.querySelectorAll('meta[name="theme-color"]')) meta.setAttribute("content", colour);
}

async function start() {
  try { wearLook(JSON.parse(localStorage.getItem(LOOK)) || {}); } catch (error) { /* private mode, or damaged */ }
  if (params.get("theme")) document.documentElement.dataset.theme = params.get("theme");
  else {
    try { applyPhoneTheme(localStorage.getItem(THEME) || "system"); } catch (error) { /* private mode */ }
  }
  if (DEMO) {
    await loadScript("demo.js");
  }
  fitToScreen();
  S.key = DEMO ? window.AbdohDemo.key() : localStorage.getItem(KEY);
  const code = pairCode() || (DEMO && params.get("demo") === "install" ? "K7MX-2Q9P" : "");
  if (S.key) {
    if (code) forgetCode();
    return openApp();
  }
  if (code && needsInstall()) return installScreen(code);
  if (code) return pair(code);
  pairScreen();
}

function loadScript(src) {
  return new Promise((resolve) => document.head.append(el("script", { src, onload: resolve, onerror: resolve })));
}

async function pair(code) {
  try {
    const data = await api("POST", "/api/pair", { code, name: deviceName() });
    S.key = data.key;
    if (!DEMO) localStorage.setItem(KEY, data.key);
    forgetCode();
    openApp();
  } catch (error) {
    pairScreen(error.shown ? error.message : "Can't reach your computer. Is Tailscale on, here and on the computer?");
  }
}

function screen(title, ...body) {
  $("#app").hidden = true;
  $("#screen").hidden = false;
  $("#screen-title").textContent = title;
  $("#screen-body").replaceChildren(...body.flat().filter(Boolean));
}

function pairScreen(error = "") {
  const input = el("input", { class: "code-input", placeholder: "K7MX-2Q9P", autocapitalize: "characters", autocomplete: "off",
    autocorrect: "off", spellcheck: "false", maxlength: 12, "aria-label": "Pairing code" });
  const button = el("button", { class: "wide" }, "Pair");
  const go = () => {
    const code = input.value.trim();
    if (!code) return input.focus();
    button.disabled = true;
    button.textContent = "Pairing…";
    pair(code);
  };
  button.addEventListener("click", go);
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") go(); });
  screen("Pair this phone",
    el("p", {}, "On your computer, open Abdoh, then Settings → Phone → Pair a phone. Scan the code with this phone's camera, or type the code shown there:"),
    input, error ? el("p", { class: "error", role: "alert" }, error) : null, button);
}

function installScreen(code) {
  screen("Add Abdoh to your Home Screen",
    el("p", {}, "Then it opens like an app, and stays paired with your computer."),
    el("ol", { class: "steps" },
      el("li", {}, el("span", { class: "n" }, "1"), el("span", { html: `Tap ${SHARE_ICON} <b>Share</b> in Safari.` })),
      el("li", {}, el("span", { class: "n" }, "2"), el("span", { html: "Tap <b>Add to Home Screen</b>, then <b>Add</b>." })),
      el("li", {}, el("span", { class: "n" }, "3"), el("span", { html: "Open <b>Abdoh</b> from your Home Screen." }))),
    el("button", { class: "link", onclick: () => pair(code) }, "Use it in Safari instead"));
}

function unpaired(message = "This phone isn't paired any more. Pair it again to use Abdoh.") {
  if (!S.key && !$("#screen").hidden) return; // it's asking for a code already
  S.key = null;
  if (S.asking) S.asking.abort();
  if (live.open) closeLive();
  if (call.on) endCall();
  if (rec.on) stopRecording(false);
  if (camera.on) closeCamera();
  silence();
  clearTimeout(today.timer); // nothing of the conversation stays here
  if (!DEMO) { localStorage.removeItem(KEY); localStorage.removeItem(TODAY); }
  pairScreen(message);
}

/* ---------- the conversation ---------- */

/* What can lie over the conversation, and the button that closes it: for the phone's Back
   (back.js). A call goes to the bar on top; an alarm or someone calling isn't answered by it. */
const LAYERS = { menu: "menu-close", wakeups: "wakeups-close", controls: "controls-close", live: "live-close", viewer: "viewer-close",
  "board-view": "board-close", "settings-view": "settings-close", "siri-view": "siri-close", clip: "clip-close", message: "message-close",
  camera: "camera-close", call: "call-min", "speaker-sheet": "speaker-close", incoming: "", alarm: "" };

const layers = () => Object.entries(LAYERS).map(([id, button]) => ({ node: $(`#${id}`), button }))
  .filter(({ node }) => !node.hidden && !node.classList.contains("docked"))
  .map(({ node, button }) => ({ node, close: button ? () => $(`#${button}`).click() : null }))
  .concat(YourPages.layers())
  .concat(findBar ? [{ node: document.querySelector(".cx-findbar"), close: () => findBar.close() }] : []);

let opened = false; // once for a page, also when this phone is paired again in it
async function openApp() {
  const again = opened;
  opened = true;
  $("#screen").hidden = true;
  $("#app").hidden = false;
  if (!again) window.PhoneBack.start(layers);
  $("#where").textContent = DEMO ? "laptop.tail1234.ts.net" : location.host;
  if (!DEMO) {
    showToday(); // what this phone has already, then what's new
    if (!again && "serviceWorker" in navigator) navigator.serviceWorker.addEventListener("message", (e) => openFrom(e.data || {})); // a notification's tap
    if (!again) KeptPage.start(occupied);
  }
  try {
    await load();
  } catch (error) {
    if (error instanceof Unpaired) return unpaired();
    online(false);
  }
  poll();
  refreshPush();
  sendPlace(true); // where this phone is, if Location is on
  if (!again) setInterval(() => { if (S.key) sendPlace(); }, 60 * 1000);
  openFrom({ open: params.get("open"), chat: params.get("chat"), item: params.get("item") }); // opened by a notification's tap
  takeShared(); // Android's share sheet
  if (DEMO && params.has("menu")) { $("#menu").hidden = false; showPush(); showPlace(); }
  if (DEMO && params.has("siri")) setTimeout(() => { if (SIRI_TITLES[params.get("siri")]) openSiri(params.get("siri")); }); // screenshots
  if (DEMO && params.has("ring")) ringPhone({ text: "Abdoh is looking for your phone.", seconds: 120 });
}

/* A notification was tapped: what it's about (the chat, the alarm). */
function openFrom(data) {
  if (!data.open) return;
  if (params.has("open")) history.replaceState(history.state, "", location.pathname + (DEMO ? "?demo" : ""));
  stopAlarm(); // a timer's notification: it rang there
  if (data.open === "find") toast("Found it");
  for (const sheet of ["#menu", "#controls", "#clip", "#wakeups", "#message"]) $(sheet).hidden = true;
  if (live.open) closeLive();
  if (board.open) closeBoard();
  if (prefs.open) closeSettings();
  if (data.open === "pages") YourPages.show(); // the app's own shortcut
  else YourPages.shut();
  scrollDown(true);
}

/* What a newer page mustn't end: words or a file in the box, talking, a call, an answer on its
   way or being said, or anything open over the conversation. */
function occupied() {
  return Boolean($("#text").value.trim() || S.attached || S.pending.length || S.answered < S.asked
    || rec.on || call.on || camera.on || live.open || player.playing || player.queue.length || incoming.event || wake.call || alarm.again || !$("#alarm").hidden || YourPages.over()
    || document.querySelector(".sheet-back:not([hidden]), .viewer:not([hidden]), .codoh-view:not([hidden]), .board-view:not([hidden]), #question:not([hidden])"));
}

/* Today's conversation stays on this phone, so it's there at once when the app opens, also while
   the computer sleeps. `lines` as the computer sends them. */
const today = { lines: [], timer: 0 };
const dayNow = () => new Date(Date.now() - 4 * 3600 * 1000).toDateString(); // a new one starts at 4 (conversations.py)

function keepToday(lines) {
  today.lines = lines.slice(-100);
  clearTimeout(today.timer);
  today.timer = DEMO ? 0 : setTimeout(() => {
    try { localStorage.setItem(TODAY, JSON.stringify({ day: dayNow(), lines: today.lines })); } catch (error) { /* full, or private mode */ }
  }, 300);
}

function showToday() {
  let was = null;
  try { was = JSON.parse(localStorage.getItem(TODAY) || "null"); } catch (error) { /* nothing to show */ }
  if (!was || was.day !== dayNow()) return;
  was.lines.forEach((line) => addLine(line));
  S.final = true; // nothing is being answered, as far as this phone knows
  render();
  scrollDown(true);
}

/* Everything as it is now: today's conversation, the status, the AI, the mode. */
async function load() {
  const state = await api("GET", "/api/state");
  keepToday(state.history || []);
  S.boot = state.boot;
  S.seq = state.seq;
  S.me = state.phone_id || "";
  S.live = null;
  S.final = true;
  S.pending = [];
  S.steps = null;
  S.answered = S.asked; // what was being answered is over (or Abdoh restarted)
  $("#messages").replaceChildren();
  // Pictures and files sent to this phone, each where it fell in the conversation ("line":
  // how many lines came before it today; the first line shown is number first_line).
  const media = (state.media || []).filter((m) => m.for === S.me || m.type === "board" || (m.type === "file" && !m.for));
  board.cards = state.board || [];
  board.seen = new Set(board.cards.map((c) => c.id));
  App.boardPictures = state.pictures || {};
  if (board.typist && board.cards.length) board.typist.set(board.cards[board.cards.length - 1], false);
  const first = state.first_line || 0;
  let next = 0;
  (state.history || []).forEach((line, i) => {
    for (; next < media.length && media[next].line <= first + i; next += 1) {
      if (media[next].line >= first) addMedia(media[next]);
    }
    addLine(line);
  });
  media.slice(next).forEach((m) => addMedia(m));
  setAi(state.ai || {});
  setMode(state.mode || "");
  setAway(state.away || null);
  wakeCall(state.wake || null);
  if (state.theme) applyPhoneTheme(state.theme);
  if (state.look) wearLook(state.look);
  S.status = state.status || "";
  online(true);
  scrollDown(true);
  turnOver();
}

async function poll() {
  if (S.polling) return;
  S.polling = true;
  while (S.key) {
    try {
      if (!S.boot) await load();
      const hidden = document.hidden ? "&hidden=1" : ""; // in the background: notifications go on
      const data = await api("GET", `/api/events?after=${S.seq}${hidden}`, undefined, { timeout: WAIT_MS });
      online(true);
      S.retry = 0;
      if (data.reset || data.boot !== S.boot) {  // missed some, or Abdoh restarted
        if (data.boot !== S.boot && !DEMO) KeptPage.check(); // maybe a newer one
        await load();
        YourPages.again();
        continue;
      }
      for (const event of data.events || []) {
        S.seq = Math.max(S.seq, event.seq);
        take(event);
      }
    } catch (error) {
      if (error instanceof Unpaired) { unpaired(); break; }
      if (S.again) { S.again = false; continue; } // back in the app: asked again at once
      const forceDemoOffline = DEMO && params.get("demo") === "offline";
      if (forceDemoOffline || S.online !== true || S.retry >= 1) online(false);
      await rest(S.retry === 0 && S.online === true ? 500 : RETRY_MS[Math.min(S.retry, RETRY_MS.length - 1)]);
      S.retry += 1;
    }
  }
  S.polling = false;
}

/* Wait a little before trying again; coming back to the app tries at once. */
function rest(ms) {
  return new Promise((resolve) => {
    S.wake = resolve;
    setTimeout(resolve, ms);
  });
}

function take(event) {
  YourPages.event(event);
  switch (event.type) {
    case "history": addLine(event.line, true); keepToday([...today.lines, event.line]); break;
    case "history_replace": {
      replaceLine(event.line);
      const last = today.lines[today.lines.length - 1] || "";
      keepToday([...(last.startsWith("You") ? today.lines.slice(0, -1) : today.lines), event.line]);
      break;
    }
    case "not_for_me": {  // you said it to someone else
      const at = today.lines.lastIndexOf(event.line), mine = [...document.querySelectorAll("#messages > .msg.you")].reverse();
      if (at >= 0) keepToday(today.lines.filter((_, i) => i !== at));
      const node = mine.find((m) => (m.querySelector(".text") || {}).textContent === event.line.slice(5));
      if (node) node.remove();
      break;
    }
    case "clear": keepToday([]); $("#messages").replaceChildren(); S.live = null; S.steps = null; updateEmpty(); break;
    case "status": S.status = event.text || ""; S.activity = ""; render(); break;
    case "activity":
    case "aside": S.activity = event.text || ""; render(); break;
    case "ai": setAi(event); break;
    case "mode": setMode(event.name || ""); break;
    case "say": addSaid(event); break;
    case "question": askQuestion(event.text || ""); break;
    case "away": setAway(event.away || null); break;
    case "done": if (event.for === S.me) { S.answered += 1; stepsDone(); turnOver(); } break;
    case "step": if (event.for === S.me) addStep(event.text || ""); break;
    case "note": if (event.for === S.me) { note(event.text || ""); scrollDown(); if (board.pdf && /PDF/.test(event.text || "")) board.pdf = false; } break;
    case "image":
    case "file": if (event.for === S.me || !event.for) {  // (no phone named: asked for at the computer)
      addMedia(event); scrollDown(true); boardPdfCame(event); } break;
    case "board": takeBoard(event.card || null); break;
    case "page": YourPages.chip(event); scrollDown(); break;
    case "setting":
      if (event.key === "theme" && event.value) applyPhoneTheme(event.value);
      if (prefs.open) showSettings();
      break;
    case "look": wearLook(event.look || {}); break;
    case "live": if (event.for === S.me) openLive(event.screen || "follow"); break;
    case "alarm": if (event.for === S.me && !event.notified) ringAlarm(event.text || ""); break;
    case "ring": if (event.for === S.me) ringPhone(event); break;
    case "call": if (event.for === S.me) incomingCall(event); break;
    case "wake": wakeCall(event.call || null); break;
    case "remote": if (event.for === S.me && remote.on) controlOff(false, event.text || ""); break;
    case "board_picture": takePicture(event.picture || {}); break;
    default: break;
  }
}

/* ---------- notifications while the app is closed (story 158) ----------
   Web Push: an iPhone gets them from iOS 16.4, in the app added to the Home Screen, once a tap
   allows them. Your computer sends one when this phone's app is closed or in the background
   (it's told when it goes there): an answer, a question, Codoh, a file, a timer. Every time the
   app opens, the subscription is sent again (an iPhone can drop it). */

const notes = { on: false, key: "", busy: false };

/* Why this phone can't get notifications ("" when it can), with where to change that. */
function pushProblem() {
  if (DEMO) return "";
  if (!("serviceWorker" in navigator) || location.protocol !== "https:") return "Notifications need Abdoh opened at its https address (through Tailscale).";
  if (iPhone() && !standalone()) return "Add Abdoh to your Home Screen first (Share → Add to Home Screen), then turn this on in the app.";
  if (!("PushManager" in window) || !("Notification" in window)) {
    return iPhone() ? "This iPhone can't get notifications from Abdoh: it needs iOS 16.4 or newer." : "This browser can't get notifications from Abdoh.";
  }
  if (Notification.permission === "denied") {
    return iPhone() ? "Notifications are off for Abdoh. Allow them in the iPhone's Settings → Notifications → Abdoh, then turn this on again."
      : "Notifications are blocked for Abdoh: allow them in the browser's settings for this site.";
  }
  return "";
}

/* The service worker, once it's running (or null after a few seconds: none here). */
function pushWorker() {
  return Promise.race([navigator.serviceWorker.ready, new Promise((r) => setTimeout(() => r(null), 4000))]);
}

function keyBytes(text) {
  const raw = atob(text.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (text.length % 4)) % 4));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

function sameKey(subscription, key) {
  const had = subscription.options && subscription.options.applicationServerKey;
  if (!had) return true; // older browsers don't say: assume it's this one
  const a = new Uint8Array(had);
  const b = keyBytes(key);
  return a.length === b.length && a.every((x, i) => x === b[i]);
}

/* On every open: is it on, here and on the computer? The subscription goes again. */
async function refreshPush() {
  let data;
  try { data = await api("GET", "/api/push"); } catch (error) { return showPush(); }
  notes.key = data.key || "";
  notes.on = !!data.on;
  if (!DEMO && !pushProblem()) {
    try {
      const worker = await pushWorker();
      let subscription = worker && await worker.pushManager.getSubscription();
      if (subscription && !sameKey(subscription, notes.key)) { // the computer's keys are new
        await subscription.unsubscribe();
        subscription = Notification.permission === "granted"
          ? await worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(notes.key) }) : null;
      }
      if (subscription && Notification.permission === "granted") {
        await api("POST", "/api/push", { subscription: subscription.toJSON() });
        notes.on = true;
      } else if (notes.on) { // the computer has one this phone dropped
        await api("POST", "/api/push", { off: true });
        notes.on = false;
      }
    } catch (error) { /* tried again next time */ }
  } else if (!DEMO && notes.on) {
    notes.on = false;
    api("POST", "/api/push", { off: true }).catch(() => {});
  }
  showPush();
}

function showPush(problem = "") {
  $("#notify").checked = notes.on;
  $("#notify").disabled = notes.busy;
  $("#notify-note").textContent = problem || (notes.on ? "On: answers, questions, files and timers come here when the app is closed."
    : "Get answers, questions, files and timers when the app is closed.");
  $("#notify-row").classList.toggle("problem", !!problem);
}

/* The switch (a tap: the phone asks you to allow them right here). */
async function switchPush() {
  const want = $("#notify").checked;
  const problem = want ? pushProblem() : "";
  if (problem) return showPush(problem);
  notes.busy = true;
  showPush();
  try {
    if (DEMO) {
      notes.on = want;
      toast(want ? "Notifications are on" : "Notifications are off");
    } else if (want) {
      const allowed = await Notification.requestPermission(); // first, while it's still the tap
      if (allowed !== "granted") throw { shown: true, message: pushProblem() || "Notifications weren't allowed. Tap the switch again to allow them." };
      if (!notes.key) notes.key = (await api("GET", "/api/push")).key;
      const worker = await pushWorker();
      if (!worker) throw { shown: true, message: "Notifications can't start here: close Abdoh and open it again from the Home Screen." };
      const old = await worker.pushManager.getSubscription();
      if (old && !sameKey(old, notes.key)) await old.unsubscribe();
      const subscription = (old && sameKey(old, notes.key) ? old : null)
        || await worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(notes.key) });
      await api("POST", "/api/push", { subscription: subscription.toJSON() });
      notes.on = true;
      toast("Notifications are on");
    } else {
      const worker = await pushWorker();
      const subscription = worker && await worker.pushManager.getSubscription();
      if (subscription) await subscription.unsubscribe();
      await api("POST", "/api/push", { off: true });
      notes.on = false;
      toast("Notifications are off");
    }
  } catch (error) {
    notes.busy = false;
    if (error instanceof Unpaired) return unpaired();
    return showPush(error.shown ? error.message : "Notifications couldn't be changed right now. Try again.");
  }
  notes.busy = false;
  showPush();
}

/* ---------- where this phone was last (story 176) ----------
   Only with Location on (the menu): when the app opens or comes to the front, and every few
   minutes while it's open, the computer gets where the phone is. It keeps only the latest. */

const spot = { on: localStorage.getItem(LOCATE) === "1", sent: 0, busy: false };
const PLACE_EVERY_MS = 4 * 60 * 1000;

function here() {
  return new Promise((resolve, reject) => {
    if (!("geolocation" in navigator)) return reject({ code: 0 });
    navigator.geolocation.getCurrentPosition(resolve, reject, { enableHighAccuracy: false, maximumAge: 60000, timeout: 20000 });
  });
}

async function sendPlace(force = false) {
  if (DEMO || !spot.on || !S.key || document.hidden || spot.busy) return;
  if (!force && Date.now() - spot.sent < PLACE_EVERY_MS) return;
  spot.busy = true;
  try {
    const at = await here();
    await api("POST", "/api/where", { lat: at.coords.latitude, lon: at.coords.longitude, accuracy: at.coords.accuracy });
    spot.sent = Date.now();
  } catch (error) {
    if (error instanceof Unpaired) unpaired();
    else if (error && error.code === 1) showPlace("Location isn't allowed for Abdoh: allow it in the phone's settings, then turn this on again.");
  } finally {
    spot.busy = false;
  }
}

function showPlace(problem = "") {
  $("#locate").checked = spot.on;
  $("#locate").disabled = spot.busy;
  $("#locate-note").textContent = problem || (spot.on ? "On: Abdoh keeps where this phone was last (only the latest), for “where's my phone?”."
    : "Abdoh keeps where this phone was last, for “where's my phone?”.");
  $("#locate-row").classList.toggle("problem", !!problem);
}

/* The switch: on asks for the phone's location right here (the tap allows it); off forgets. */
async function switchPlace() {
  const want = $("#locate").checked;
  spot.busy = true;
  showPlace();
  try {
    if (DEMO) {
      spot.on = want;
    } else if (want) {
      const at = await here();
      await api("POST", "/api/where", { lat: at.coords.latitude, lon: at.coords.longitude, accuracy: at.coords.accuracy });
      spot.on = true;
      spot.sent = Date.now();
    } else {
      await api("POST", "/api/where", { forget: true });
      spot.on = false;
    }
    localStorage.setItem(LOCATE, spot.on ? "1" : "0");
    toast(spot.on ? "Location is on" : "Location is off, and Abdoh forgot where this phone was");
  } catch (error) {
    spot.busy = false;
    if (error instanceof Unpaired) return unpaired();
    if (!want) return showPlace("Abdoh couldn't forget where this phone was: your computer can't be reached. Try again."); // still on
    spot.on = false;
    localStorage.setItem(LOCATE, "0");
    const why = error && error.code === 1 ? "Location isn't allowed for Abdoh: allow it in the phone's settings (on an iPhone: Settings → Privacy → Location Services → Safari Websites), then try again."
      : error && error.code !== undefined ? "The phone couldn't tell where it is right now. Try again outside or near a window."
      : "Location couldn't be changed right now. Try again.";
    return showPlace(why);
  }
  spot.busy = false;
  showPlace();
}

/* The app went to the background (or came back): your computer sends notifications meanwhile. */
function tellPresence() {
  if (!S.key) return;
  api("POST", "/api/presence", { visible: !document.hidden }, { keepalive: true }).catch(() => {});
}

/* ---------- timers and reminders set from this phone ring here (story 159) ----------
   A card and a sound (a few seconds, loud enough) while the app is open; a notification when
   it's closed. The computer only shows it in its conversation. */

const ALARM_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="13" r="8"/><path d="M12 9v4l2.5 2M9 2h6M4.5 5.5l2-2M19.5 5.5l-2-2"/></svg>';
const alarm = { tones: [], again: null };
const PHONE_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="6.5" y="2.5" width="11" height="19" rx="2.5"/><path d="M11 18.5h2M2.5 8.5a6 6 0 0 0 0 7M21.5 8.5a6 6 0 0 1 0 7"/></svg>';

function ringAlarm(text) {
  const reminder = /^Reminder:/.test(text);
  $("#alarm .alarm-icon").innerHTML = ALARM_ICON;
  $("#alarm-title").textContent = reminder ? "Reminder" : "Timer";
  $("#alarm-text").textContent = reminder ? text.replace(/^Reminder:\s*/, "").replace(/\.$/, "") : text;
  $("#alarm").hidden = false;
  if (navigator.vibrate && (!navigator.userActivation || navigator.userActivation.hasBeenActive)) navigator.vibrate([500, 250, 500, 250, 500]);
  alarmSound();
}

/* Find my phone (story 176): a loud alarm, again and again, until Stop or the time is up. */
function ringPhone(event) {
  $("#alarm .alarm-icon").innerHTML = PHONE_ICON;
  $("#alarm-title").textContent = "Find my phone";
  $("#alarm-text").textContent = event.text || "Abdoh is looking for your phone.";
  $("#alarm").hidden = false;
  stopAlarmSound();
  const until = Date.now() + Math.min(Number(event.seconds) || 120, 300) * 1000;
  const again = () => {
    if (Date.now() >= until || $("#alarm").hidden) return stopAlarm();
    alarmSound(true);
    if (navigator.vibrate && (!navigator.userActivation || navigator.userActivation.hasBeenActive)) navigator.vibrate([700, 300, 700, 300, 700, 300, 700]);
  };
  again();
  alarm.again = setInterval(again, 8000);
}

/* Abdoh calls (story 194): a mode's button found apps already open. Answer: a call, and it
   asks there; Decline, or no answer: it asks in the chat instead. */
const incoming = { event: null, until: 0 };

function incomingCall(event) {
  if (call.on || incoming.event || wake.call) return callAnswer("missed", event); // busy: ask in the chat
  $("#incoming-title").textContent = "Abdoh is calling";
  incoming.event = event;
  incoming.until = Date.now() + Math.min(Number(event.seconds) || 30, 60) * 1000;
  $("#incoming-text").textContent = event.text || "Some apps are already open.";
  $("#incoming").hidden = false;
  stopAlarmSound();
  const again = () => {
    if (!incoming.event) return;
    if (Date.now() >= incoming.until) return endIncoming("missed");
    alarmSound();
    if (navigator.vibrate && (!navigator.userActivation || navigator.userActivation.hasBeenActive)) navigator.vibrate([900, 600, 900]);
  };
  again();
  alarm.again = setInterval(again, 8000);
}

/* A wake-up call (ABDOH_EPIC_26.md, story 344B): every round rings again, until you're up here or
   anywhere else (null). Answer: a call, and you just talk. */
const wake = { call: null, sheet: null };

function wakeCall(event) {
  const was = wake.call;
  wake.call = event;
  for (const [id, off] of [["decline", !!event], ["up", !event], ["snooze", !event || !event.snooze || event.check]]) $(`#incoming-${id}`).hidden = off;
  $("#incoming").toggleAttribute("data-wake", !!event);
  if (!event) {
    if (was) { stopAlarmSound(); $("#incoming").hidden = true; }
    return;
  }
  if (incoming.event) endIncoming("missed"); // someone's question can wait
  $("#incoming-title").textContent = event.check ? "Still up?" : event.title === "Wake-up call" ? "Abdoh is calling" : event.title;
  $("#incoming-text").textContent = event.text || "";
  $("#incoming").hidden = false;
  stopAlarmSound();
  const until = Date.now() + 20000;
  const again = () => {
    if (!wake.call || Date.now() >= until) return stopAlarmSound();
    if (!call.on) alarmSound(event.round > 1);
    if (navigator.vibrate && (!navigator.userActivation || navigator.userActivation.hasBeenActive)) navigator.vibrate([900, 600, 900]);
  };
  again();
  alarm.again = setInterval(again, 8000);
}

async function wakeAnswer(what) {
  const event = wake.call;
  if (!event) return;
  wakeCall(null);
  if (what === "hold") $("#incoming-title").textContent = "Abdoh is calling";
  try {
    const got = await api("POST", "/api/wake", { do: what });
    if (!got.ok) return toast(got.error || "It isn't calling any more.");
  } catch (error) {
    if (error instanceof Unpaired) return unpaired();
    toast("Can't reach your computer right now. It keeps calling.");
    return wakeCall(event);
  }
  if (what === "snooze") toast("10 more minutes");
  if (what === "up") toast("Good morning");
  if (what !== "hold" || call.on) return;
  await startCall();
  if (!call.on) return;
  bubble("abdoh", event.text);
  scrollDown(true);
  call.state = "speaking"; // its words first, then your turn
  play({ text: event.text, audio: event.audio, for: S.me });
}

function openWakeUps() {
  $("#controls").hidden = true;
  $("#wakeups").hidden = false;
  wake.sheet = WakeUps.mount($("#wakeups-body"), {
    go: (what, id, fields) => api("POST", "/api/wake", { do: what, id, fields }), said: (text) => { if (text) toast(text); } });
}

function endIncoming(outcome) {
  const event = incoming.event;
  if (!event) return;
  incoming.event = null;
  stopAlarmSound();
  $("#incoming").hidden = true;
  callAnswer(outcome, event);
}

function callAnswer(outcome, event) {
  api("POST", "/api/call", { id: event.id, outcome }).catch(() => {});
}

async function answerIncoming() {
  if (wake.call) return wakeAnswer("hold");
  const event = incoming.event;
  if (!event) return;
  endIncoming("answered");
  await startCall();
  if (!call.on) return;
  bubble("abdoh", event.text);
  scrollDown(true);
  call.state = "speaking"; // its question first, then your turn
  play({ text: event.text, audio: event.audio, for: S.me });
}

/* Two rising beeps a second, for eight seconds (or until Stop); `loud`: as loud as it goes. */
function alarmSound(loud = false) {
  for (const osc of alarm.tones) {
    try { osc.stop(); } catch (error) { /* already over */ }
  }
  alarm.tones = [];
  const ctx = audioContext();
  if (!ctx || DEMO) return;
  if (ctx.state === "suspended") ctx.resume().catch(() => {});
  const start = ctx.currentTime + 0.05;
  for (let i = 0; i < 8; i++) {
    for (const [offset, freq] of [[0, 880], [0.25, 1320]]) {
      const t = start + i + offset;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = loud ? "square" : "triangle";
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(0.0001, t);
      gain.gain.exponentialRampToValueAtTime(loud ? 1 : 0.9, t + 0.02);
      gain.gain.setValueAtTime(loud ? 1 : 0.9, t + 0.16);
      gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.2);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(t);
      osc.stop(t + 0.22);
      alarm.tones.push(osc);
    }
  }
}

function stopAlarmSound() {
  if (alarm.again) { clearInterval(alarm.again); alarm.again = null; }
  for (const osc of alarm.tones) {
    try { osc.stop(); } catch (error) { /* already over */ }
  }
  alarm.tones = [];
  if (navigator.vibrate && (!navigator.userActivation || navigator.userActivation.hasBeenActive)) navigator.vibrate(0);
}

function stopAlarm() {
  stopAlarmSound();
  $("#alarm").hidden = true;
}

/* The controls' list: what's running, when it rings, and Cancel. */
function alarmRow(item) {
  const ms = item.at * 1000 - Date.now();
  const minutes = Math.max(0, Math.round(ms / 60000));
  const left = ms < 60000 ? "in under a minute" : minutes < 60 ? `in ${minutes} min`
    : `in ${Math.floor(minutes / 60)} h${minutes % 60 ? ` ${minutes % 60} min` : ""}`;
  const at = new Date(item.at * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  const name = { reminder: "Reminder", wakeup: "Wake-up call" }[item.kind] || "Timer";
  const title = item.text ? item.text.charAt(0).toUpperCase() + item.text.slice(1) : name;
  const where = item.kind === "wakeup" ? { both: "computer and phone", computer: "on the computer", phone: "on your phones" }[item.where] : item.phone === S.me ? "rings on this phone" : item.phone ? "rings on another phone" : "rings on the computer";
  const row = el("div", { class: "alarm-row" },
    el("span", { class: "alarm-icon small", html: ALARM_ICON, "aria-hidden": "true" }),
    el("span", { class: "alarm-about" }, el("b", {}, title),
      el("small", {}, `${name} · ${at}, ${left} · ${where}`)));
  const cancel = el("button", { class: "pill", type: "button", "aria-label": `Cancel: ${title}` }, "Cancel");
  cancel.addEventListener("click", async () => {
    cancel.disabled = true;
    try {
      await api("POST", "/api/control", { kind: "cancel", value: item.id });
      toast(`${name} cancelled`);
    } catch (error) {
      if (error instanceof Unpaired) return unpaired();
      cancel.disabled = false; // it still rings
      return toast(error.shown ? error.message : "Can't reach your computer right now.");
    }
    row.remove();
    $("#alarms-group").hidden = !$("#alarms").children.length;
    $("#alarms-count").textContent = `· ${$("#alarms").children.length}`;
  });
  const extra = item.kind === "timer" ? 5 : item.kind === "reminder" && ms < 3600000 ? 10 : 0;
  if (extra) {
    const more = el("button", { class: "pill", type: "button", "aria-label": `${extra} more minutes: ${title}` }, `+${extra}`);
    more.addEventListener("click", async () => {
      more.disabled = true;
      try {
        await api("POST", "/api/control", { kind: "more", value: item.id });
        row.replaceWith(alarmRow({ ...item, at: item.at + extra * 60 }));
        toast(`${extra} minutes more`);
      } catch (error) {
        if (error instanceof Unpaired) return unpaired();
        more.disabled = false;
        toast(error.shown ? error.message : "Can't reach your computer right now.");
      }
    });
    row.append(more);
  }
  row.append(cancel);
  return row;
}

/* ---------- the phone's camera, live (story 164) ----------
   Camera shows it above the conversation: while it's open, each request (typed, said, or on a
   call) takes the camera's picture at that moment along, and Abdoh answers about it ("what am I
   looking at?", "read this label"). One picture per request, not a stream. The camera is asked
   for only when Camera opens, and stops when it closes or the app goes to the background. */

const camera = { on: false, stream: null, facing: "environment" };

async function openCamera() {
  $("#menu").hidden = true;
  camera.on = true;
  $("#camera").hidden = false;
  document.body.classList.add("camera-on");
  cameraNote("");
  dockCall();
  await startCamera();
}

async function startCamera() {
  stopCameraStream();
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    return cameraNote("The camera can't be used here. Open Abdoh from your Home Screen (it needs https).");
  }
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: false,
      video: { facingMode: { ideal: camera.facing }, width: { ideal: 1280 }, height: { ideal: 960 } } });
  } catch (error) {
    return cameraNote(error && error.name === "NotAllowedError"
      ? "Abdoh may not use the camera. Allow it (on an iPhone: Settings → Safari → Camera; the Home Screen app may ask again after a while), then open Camera again."
      : "The camera isn't available right now.");
  }
  if (!camera.on) return stream.getTracks().forEach((track) => track.stop()); // closed meanwhile
  camera.stream = stream;
  const video = $("#camera-video");
  video.srcObject = stream;
  video.play().catch(() => {});
  $("#camera").classList.toggle("selfie", camera.facing === "user");
}

function cameraNote(text) {
  $("#camera-note").textContent = text;
  $("#camera-note").hidden = !text;
}

function stopCameraStream() {
  if (camera.stream) camera.stream.getTracks().forEach((track) => track.stop()); // the camera is free
  camera.stream = null;
  $("#camera-video").srcObject = null;
}

function closeCamera() {
  camera.on = false;
  stopCameraStream();
  $("#camera").hidden = true;
  document.body.classList.remove("camera-on");
  dockCall();
}

function flipCamera() {
  camera.facing = camera.facing === "environment" ? "user" : "environment";
  startCamera();
}

/* What the camera sees now, as a JPEG (1280 px at most), or null. */
async function cameraBlob() {
  const video = $("#camera-video");
  if (!camera.stream) return null;
  if (!video.videoWidth) {
    // Camera just opened: wait briefly for the first decoded frame so the first question sees it
    for (let i = 0; i < 16 && camera.on && camera.stream && !video.videoWidth; i += 1) {
      await new Promise((r) => setTimeout(r, 50));
    }
  }
  if (!camera.stream || !video.videoWidth) return null;
  const scale = Math.min(1, 1280 / Math.max(video.videoWidth, video.videoHeight));
  const canvas = el("canvas", { width: Math.round(video.videoWidth * scale), height: Math.round(video.videoHeight * scale) });
  canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
  return new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.85));
}

/* The camera's picture for the request being sent: its id on the computer ("": no camera). */
async function cameraShot() {
  if (!camera.on) return "";
  if (DEMO) return "demo-camera";
  const blob = await cameraBlob();
  if (!blob) return "";
  return (await api("POST", "/api/camera", blob)).id || "";
}

/* Keep this one: saved on the computer like a photo sent with the paperclip, quietly. */
async function keepPhoto() {
  if (DEMO) return toast("Saved on your computer, in Downloads › From your phone");
  const blob = await cameraBlob();
  if (!blob) return toast("The camera isn't showing anything yet.");
  const name = `Camera ${new Date().toLocaleString("sv").replace(/:/g, ".")}.jpg`;
  try {
    const response = await fetch(`/api/upload?name=${encodeURIComponent(name)}`, { method: "POST", body: blob,
      headers: { Authorization: `Bearer ${S.key}` }, cache: "no-store" });
    if (response.status === 401) throw new Unpaired();
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw { shown: true, message: data.error || "The picture didn't reach the computer." };
    await api("POST", "/api/text", { text: "", files: [data.id] });
    toast("Saved on your computer");
  } catch (error) {
    failed(error);
  }
}

/* ---------- "Hey Siri, ask Abdoh" and the share sheet (story 163) ----------
   Two iPhone Shortcuts: "Ask Abdoh" (Siri: what you say goes to Abdoh, its answer is said) and
   "Send to Abdoh" (in the share sheet: a photo, a file, a link or text, and what to do with it).
   Opening this makes their key: a "Shortcuts" device of this phone's, listed with the phones on
   the computer and removed with it, which may only ask. With an iCloud link to a ready-made
   Shortcut (SIRI_LINKS), Add to Siri opens it and the Shortcut asks once for one pasted text
   (the address and the key); without one, the steps to make it. Android: Abdoh is in the share
   menu by itself once installed (the manifest's share_target). */

// The owner's iCloud links to the ready-made Shortcuts ("Share → Copy iCloud Link"): empty
// until they're made; then Add to Siri is one tap. The steps stay in GUIDE.md either way.
const SIRI_LINKS = { ask: "https://www.icloud.com/shortcuts/a9677389d8204000ba521c9a4476684c", share: "https://www.icloud.com/shortcuts/a73292ece7464196b0ea3ec571911436", look: "https://www.icloud.com/shortcuts/073fb24149dd49cbb0223e50f6f9f1fe" };
const SIRI_TITLES = { ask: "Add to Siri", share: "Add to the share sheet", look: "Look at my screen" };
const SHORTCUT_KEY = "abdoh.shortcut";
let cachedShortcutKey = "";

async function shortcutKey(fresh = false) {
  if (DEMO) return "q8Zr1VtM0cX7yKpLw2Hn5BdE9sJf3UaG4iTo6RvYbNk";
  try { localStorage.removeItem(SHORTCUT_KEY); } catch (error) { /* clear legacy storage */ }
  let key = fresh ? "" : cachedShortcutKey;
  const made = key ? (await api("GET", "/api/shortcut")).made : false;
  if (!made) {
    key = (await api("POST", "/api/shortcut")).key;
    cachedShortcutKey = key;
  }
  return key;
}

function copyRow(label, value) {
  const button = el("button", { class: "pill", type: "button" }, "Copy");
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(value);
    } catch (error) {
      const box = el("textarea", {}, value);
      document.body.append(box);
      box.select();
      document.execCommand("copy");
      box.remove();
    }
    button.textContent = "Copied";
    setTimeout(() => { button.textContent = "Copy"; }, 1500);
  });
  return el("div", { class: "copy-row" }, el("span", {}, el("small", {}, label), el("code", {}, value)), button);
}

const step = (n, ...body) => el("li", {}, el("span", { class: "n" }, String(n)), el("div", { class: "siri-step" }, ...body));
const b = (text) => el("b", {}, text);

async function openSiri(kind) {
  $("#menu").hidden = true;
  $("#siri-view").hidden = false;
  $("#siri-title").textContent = SIRI_TITLES[kind];
  dockCall();
  const body = $("#siri-body");
  if (!iPhone() && !DEMO) {
    return body.replaceChildren(el("p", { class: "board-empty" }, {
      share: "On Android, Abdoh is in the share menu by itself once it's installed (Menu → Install app in Chrome): share a photo, a file or a link to Abdoh, then say what to do with it.",
      look: "This is for iPhones, with a Shortcut on the back of the phone. On Android, take a screenshot, share it to Abdoh and say what you want to know.",
      ask: "Siri is on iPhones. Here, tap the microphone or start a call in Abdoh." }[kind]));
  }
  body.replaceChildren(el("p", { class: "board-empty" }, "…"));
  let key;
  try {
    key = await shortcutKey();
  } catch (error) {
    if (error instanceof Unpaired) return unpaired();
    return body.replaceChildren(el("p", { class: "board-empty" }, error.shown ? error.message : "Can't reach your computer right now."));
  }
  const origin = DEMO ? "https://laptop.tail1234.ts.net" : location.origin;
  body.replaceChildren(...siriSteps(kind, origin, key));
}

function closeSiri() {
  $("#siri-view").hidden = true;
  dockCall();
}

/* "Abdoh, look" (story 180): Take Screenshot, Dictate Text, send both, Speak Text; on Back Tap. */
function lookSteps(origin, key, after) {
  const intro = el("p", { class: "siri-intro" }, "Double-tap the back of your iPhone while you shop, read or fill in a form, say what you want to know (“which one is cheaper?”, “what do I put here?”), and hear Abdoh's answer. Abdoh only sees your screen when you double-tap.");
  const backTap = step(0, el("span", {}, "Put it on the back of the phone: in the iPhone's ", b("Settings"), " → ", b("Accessibility"), " → ", b("Touch"), " → ", b("Back Tap"), " → ", b("Double Tap"), ", pick ", b("Abdoh, look"), "."),
    el("small", { class: "siri-tip" }, "An iPhone with an Action button can use that instead: Settings → Action Button → Shortcut."));
  const link = SIRI_LINKS.look;
  const steps = link ? [
    step(1, el("span", {}, "Copy your text first (your computer's address and this phone's key):"), copyRow("Address and key", `${origin} ${key}`)),
    step(2, el("a", { class: "sheet-button primary siri-open", href: link, target: "_blank", rel: "noopener" }, "Get “Abdoh, look”"),
      el("span", {}, "Tap ", b("Add Shortcut"), ". When it asks for the text from Abdoh, paste it.")),
  ] : [
    step(1, el("a", { class: "sheet-button primary siri-open", href: "shortcuts://create-shortcut" }, "Open Shortcuts"),
      el("span", {}, "It opens a new Shortcut. Add the actions below in order: tap ", b("Search Actions"), " and type each one's name.")),
    step(2, b("Take Screenshot")),
    step(3, b("Dictate Text")),
    step(4, el("span", {}, "In ", b("Get Contents of URL"), ": tap URL and paste:"), copyRow("URL", `${origin}/api/look`),
      el("span", {}, "Tap ", b("›"), " (Show More): ", b("Method"), " POST. ", b("Headers"), ": add one, Key ", b("Authorization"), ", Text:"),
      copyRow("Header value", `Bearer ${key}`),
      el("span", {}, b("Request Body"), " Form. Add a ", b("File"), " field, key ", b("screen"), ", value ", b("Screenshot"), "; and a ", b("Text"), " field, key ", b("question"), ", value ", b("Dictated Text"), "."),
      el("small", { class: "siri-tip" }, "A value in bold is a variable: don't type its name. Tap the field, then tap it in the bar above the keyboard; it shows as a coloured bubble.")),
    step(5, el("span", {}, b("Get Dictionary Value"), ": Value for key ", b("text"), " in ", b("Contents of URL"), ".")),
    step(6, el("span", {}, b("Speak Text"), ": ", b("Dictionary Value"), ".")),
    step(7, el("span", {}, "Tap the name at the top, call it ", b("Abdoh, look"), ", and tap ", b("Done"), ".")),
  ];
  backTap.querySelector(".n").textContent = String(steps.length + 1);
  steps.push(backTap);
  return [intro, el("ol", { class: "steps" }, steps), ...after];
}

function siriSteps(kind, origin, key) {
  const share = kind === "share";
  const name = share ? "Send to Abdoh" : "Ask Abdoh";
  const link = SIRI_LINKS[share ? "share" : "ask"];
  const intro = el("p", { class: "siri-intro" }, share
    ? "A Shortcut in your share sheet: share a photo, a file, a link or some text to Abdoh, and say what to do with it (“what plant is this?”, “open this on my laptop”). With nothing to do, it's only saved on the computer."
    : "A Shortcut for Siri: say “Hey Siri, Ask Abdoh”, then what you want. Abdoh answers out loud, like Siri.");
  const after = [
    el("p", { class: "siri-note" }, "It reaches your computer only while Tailscale is on, on this phone and there. The key is this phone's Shortcuts' own: remove it on the computer in Settings → Phone."),
    el("button", { class: "link", type: "button", onclick: async () => {
      if (!confirm("Make a new key? Your Shortcuts stop working until you paste the new one into them.")) return;
      try { siriView(kind, await shortcutKey(true)); } catch (error) { failed(error); }
    } }, "Make a new key"),
  ];
  if (kind === "look") return lookSteps(origin, key, after);
  if (link) {
    return [intro, el("ol", { class: "steps" },
      step(1, el("span", {}, "Copy your text first (your computer's address and this phone's key):"), copyRow("Address and key", `${origin} ${key}`)),
      step(2, el("a", { class: "sheet-button primary siri-open", href: link, target: "_blank", rel: "noopener" }, share ? "Get “Send to Abdoh”" : "Get “Ask Abdoh”"),
        el("span", {}, "Tap ", b("Add Shortcut"), ". When it asks for the text from Abdoh, paste it.")),
      step(3, el("span", {}, share ? "Share something, and pick " : "Try it: “Hey Siri, ", b(name), share ? " in the share sheet." : "”."))), ...after];
  }
  const url = el("span", {}, "In ", b("Get Contents of URL"), ": tap URL and paste:");
  const steps = [
    step(1, el("a", { class: "sheet-button primary siri-open", href: "shortcuts://create-shortcut" }, "Open Shortcuts"),
      el("span", {}, "It opens a new Shortcut. Add the actions below in order: tap ", b("Search Actions"), " and type each one's name.")),
  ];
  if (share) {
    steps.push(step(2, el("span", {}, "Tap ⓘ at the bottom, turn on ", b("Show in Share Sheet"), ", tap ", b("Done"), ". At the top, receive ", b("Any"), " input.")));
    steps.push(step(3, el("span", {}, b("Ask for Input"), ": Text, with the prompt:"), copyRow("Prompt", "What should Abdoh do with it?")));
  } else {
    steps.push(step(2, b("Dictate Text")));
  }
  const at = steps.length + 1;
  steps.push(step(at, url, copyRow("URL", `${origin}/api/${share ? "share" : "ask"}`),
    el("span", {}, "Tap ", b("›"), " (Show More): ", b("Method"), " POST. ", b("Headers"), ": add one, Key ", b("Authorization"), ", Text:"),
    copyRow("Header value", `Bearer ${key}`),
    share
      ? el("span", {}, b("Request Body"), " Form. Add a ", b("File"), " field, key ", b("item"), ", value ", b("Shortcut Input"), "; a ", b("Text"), " field, key ", b("link"), ", value ", b("Shortcut Input"), "; and a ", b("Text"), " field, key ", b("question"), ", value ", b("Provided Input"), ".")
      : el("span", {}, b("Request Body"), " JSON. Add a ", b("Text"), " field, key ", b("text"), ", value ", b("Dictated Text"), "."),
    el("small", { class: "siri-tip" }, "A value in bold is a variable: don't type its name. Tap the field, then tap it in the bar above the keyboard; it shows as a coloured bubble.")));
  steps.push(step(at + 1, el("span", {}, b("Get Dictionary Value"), ": Value for key ", b("text"), " in ", b("Contents of URL"), ".")));
  steps.push(step(at + 2, el("span", {}, b(share ? "Show Notification" : "Speak Text"), ": ", b("Dictionary Value"), ".")));
  steps.push(step(at + 3, el("span", {}, "Tap the name at the top, call it ", b(name), ", and tap ", b("Done"), ". ",
    share ? "Share something and pick Send to Abdoh." : "Try it: “Hey Siri, Ask Abdoh”.")));
  return [intro, el("ol", { class: "steps" }, steps), ...after];
}

function siriView(kind, key) {
  $("#siri-body").replaceChildren(...siriSteps(kind, DEMO ? "https://laptop.tail1234.ts.net" : location.origin, key));
  toast("A new key: paste it into your Shortcuts");
}

/* Android's share sheet: the service worker kept what came (sw.js); it goes into the message
   box and as the next message's file, for you to say what to do with it. */
async function takeShared() {
  const shared = params.get("shared");
  if (!shared) return;
  history.replaceState(history.state, "", location.pathname + (DEMO ? "?demo" : ""));
  if (shared !== "1" || !("caches" in window)) return note("That didn't come through. Open Abdoh once, then share again.");
  const cache = await caches.open("abdoh-share");
  const text = await cache.match("/shared/text");
  const file = await cache.match("/shared/file");
  if (text) $("#text").value = (await text.text()).trim();
  if (file) attach(new File([await file.blob()], decodeURIComponent(file.headers.get("X-Name") || "shared")));
  await cache.delete("/shared/text");
  await cache.delete("/shared/file");
  $("#text").dispatchEvent(new Event("input"));
  $("#text").focus();
}

/* ---------- your commands with one tap (story 162) ----------
   As on the Commands page (its order; a search box when there are many). A tap asks its phrase
   from this phone, exactly as if it was said: its steps show live, the answer in the chat, and
   the screen after an app or a site opened. A command with {blanks} asks for them first.
   Changing commands is done by asking Abdoh ("make a command called good evening that ..."). */

const COMMAND_ICONS = {
  say: '<path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/>',
  open_url: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.7 3.8 5.7 3.8 9s-1.3 6.3-3.8 9c-2.5-2.7-3.8-5.7-3.8-9S9.5 5.7 12 3z"/>',
  open_app: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M7 6.5h.01M10 6.5h.01"/>',
  play_youtube: '<rect x="2.5" y="5" width="19" height="14" rx="4"/><path d="m10 9 5 3-5 3z"/>',
  media: '<path d="M9 18V5l11-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="17" cy="16" r="3"/>',
  timer: '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2.5 2M9 2h6"/>',
  volume: '<path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="M16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12"/>',
  brightness: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  type: '<rect x="2.5" y="6" width="19" height="12" rx="2"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10"/>',
  keys: '<rect x="2.5" y="6" width="19" height="12" rx="2"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10"/>',
  run: '<path d="m5 7 5 5-5 5M12 19h7"/>',
  mode: '<path d="m12 3 9 5-9 5-9-5 9-5z"/><path d="m3 13 9 5 9-5"/>',
  displays: '<rect x="2" y="5" width="11" height="8" rx="1.5"/><rect x="11" y="10" width="11" height="8" rx="1.5"/>',
  lamp: '<path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9V16h7v-2.1A6 6 0 0 0 12 3z"/>',
  bolt: '<path d="M13 2 4 14h7l-1 8 9-12h-7l1-8z"/>',
};
const commands = { list: [], open: "" };
/* A section of the controls that folds (modes, your commands, lamps, timers and reminders): its title says how many,
   and it stays as you last left it on this phone; at first, folded when it holds more than `many`. */
const foldKey = (name) => (name === "commands" ? "abdoh.commands.shown" : `abdoh.fold.${name}`);

function fold(name, count, many) {
  let kept = null;
  try { kept = localStorage.getItem(foldKey(name)); } catch (error) { /* private mode */ }
  const open = kept === null ? count <= many : kept === "1";
  $(`#${name}-count`).textContent = `· ${count}`;
  $(`#${name}-toggle`).setAttribute("aria-expanded", open ? "true" : "false");
  $(`#${name}-body`).hidden = !open;
}

function setupFolds() {
  for (const button of document.querySelectorAll(".group-toggle[data-fold]")) {
    const name = button.dataset.fold;
    button.addEventListener("click", () => {
      const open = $(`#${name}-body`).hidden;
      try { localStorage.setItem(foldKey(name), open ? "1" : "0"); } catch (error) { /* private mode */ }
      button.setAttribute("aria-expanded", open ? "true" : "false");
      $(`#${name}-body`).hidden = !open;
    });
  }
}

async function loadCommands() {
  let data;
  try {
    data = await api("GET", "/api/commands");
  } catch (error) {
    if (error instanceof Unpaired) return unpaired();
    return;
  }
  commands.list = data.commands || [];
  renderCommands();
}

function renderCommands() {
  const list = commands.list;
  $("#commands-group").hidden = !list.length;
  fold("commands", list.length, 6);
  $("#commands").replaceChildren(...list.map(commandRow));
  searchControls();
}

/* One search over the controls (story 361): modes, commands, lamps, timers, and the rest. A folded
   section opens while you search. */
function searchControls() {
  const parts = () => [...$("#controls-parts").children];
  const LISTS = "#modes > button, #commands > *, #lamps > *, #alarms > *, #starts > *";
  Find.box("controls", {
    label: "Search the controls", place: (box) => $("#controls-find").append(box),
    rows: () => parts().flatMap((p) => { const rows = [...p.querySelectorAll(LISTS)]; return rows.length ? rows : [p]; }),
    groups: () => parts().filter((p) => p.querySelector(LISTS)), least: 14,
    drawn: (typed) => $("#controls").classList.toggle("searching", !!typed),
  });
}

function commandRow(command) {
  const icon = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${COMMAND_ICONS[command.icon] || COMMAND_ICONS.bolt}</svg>`;
  const button = el("button", { class: "command", type: "button" },
    el("span", { class: "command-icon", html: icon, "aria-hidden": "true" }),
    el("span", { class: "command-about" }, el("b", {}, command.name), el("small", {}, `“${command.phrase}”`)));
  if (!command.slots.length) {
    button.addEventListener("click", () => runCommand(command.phrase));
    return button;
  }
  const open = commands.open === command.name;
  button.setAttribute("aria-expanded", open ? "true" : "false");
  button.addEventListener("click", () => { commands.open = open ? "" : command.name; renderCommands(); });
  if (!open) return button;
  const inputs = command.slots.map((slot) => el("input", { class: "code-input cx-own", placeholder: `What should {${slot}} be?`, "aria-label": slot, "data-slot": slot, maxlength: 200 }));
  const go = () => {
    let phrase = command.phrase;
    for (const input of inputs) {
      if (!input.value.trim()) return input.focus();
      phrase = phrase.replace(`{${input.dataset.slot}}`, input.value.trim());
    }
    commands.open = "";
    runCommand(phrase);
  };
  inputs.forEach((input) => input.addEventListener("keydown", (e) => { if (e.key === "Enter") go(); }));
  return el("div", { class: "command-open" }, button, ...inputs, el("button", { class: "sheet-button primary", type: "button", onclick: go }, "Run it"));
}

/* As if it was said from this phone: the chat shows it, its steps and its answer. */
function runCommand(phrase) {
  $("#controls").hidden = true;
  unlockAudio(); // a tap: the answer may be heard
  send(phrase, { withFile: false });
}

/* ---------- the lamps (story 161) ----------
   Like the window's Lamps page: all lamps and each one, on or off, brightness, and its colours,
   whites and scenes. A change shows at once; the slider sends while it moves, a few times a
   second. Works away from home: the computer at home talks to the lamps. */

const lamps = { list: [], options: {}, open: "", sending: {} };
const LAMP_SEND_MS = 250;

async function loadLamps() {
  let data;
  try {
    data = await api("GET", "/api/lamps", undefined, { timeout: 15000 });
  } catch (error) {
    if (error instanceof Unpaired) return unpaired();
    return;
  }
  lamps.list = data.lamps || [];
  lamps.options = data.options || {};
  renderLamps();
}

function renderLamps() {
  const list = lamps.list;
  $("#lamps-group").hidden = !list.length;
  fold("lamps", list.length, 4);
  const answering = list.filter((l) => l.answers);
  const rows = list.map(lampRow);
  if (list.length > 1 && answering.length) rows.unshift(lampRow(allLamps(answering)));
  $("#lamps").replaceChildren(...rows);
  searchControls();
}

/* All lamps: on only when every lamp that answers is (its switch turns them all on or off). */
function allLamps(answering) {
  const on = answering.filter((l) => l.on);
  const quiet = lamps.list.length - answering.length;
  const about = [on.length === answering.length ? "All on" : on.length ? `${on.length} of ${answering.length} on` : "All off",
    quiet ? `${quiet} not answering` : ""].filter(Boolean).join(" · ");
  return { id: "all", name: "All lamps", kind: "", answers: true, on: on.length === answering.length,
    how: on.length ? on[0].how : "",
    level: on.length ? Math.round(on.reduce((n, l) => n + l.level, 0) / on.length) : 100, about };
}

/* "warm white 60%" -> "Warm white", "#ff0000 40%" -> "Red", "scene ocean 50%" -> "Ocean". */
function lampWords(how) {
  if (!how || how === "off") return "Off";
  let words = how.replace(/\s*\d+%$/, "").replace(/^scene /, "");
  const named = (lamps.options.colours || []).find(([, hex]) => hex === words.toLowerCase());
  if (named) words = named[0];
  if (/^#[0-9a-f]{6}$/i.test(words)) words = "Colour";
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : "On";
}

const WHITE_DOTS = { candle: "#ffb45e", warm: "#ffd27a", neutral: "#fff0d2", cool: "#e6eeff" };

/* The colour a lamp shows: its #rrggbb, a colour's name, or a white ("warm white 60%"). */
function lampColour(how) {
  const text = String(how || "").toLowerCase().replace(/\s*\d+%$/, "").trim();
  const hex = /#[0-9a-f]{6}/.exec(text);
  if (hex) return hex[0];
  const named = (lamps.options.colours || []).find(([name]) => name === text);
  if (named) return named[1];
  const white = /^(candle|warm|neutral|cool)( white)?$/.exec(text);
  return WHITE_DOTS[white ? white[1] : "warm"];
}

function lampDot(lamp) {
  const colour = lamp.on ? lampColour(lamp.how) : ""; // as its switch shows
  return el("i", { class: `lamp-dot${lamp.on ? " on" : ""}`, style: colour ? `--lamp: ${colour}` : null });
}

function lampRow(lamp) {
  if (!lamp.answers) {
    return el("div", { class: "lamp-row off-line" }, lampDot({ on: false }),
      el("span", { class: "lamp-about" }, el("b", {}, lamp.name), el("small", {}, "Not answering. Is it switched on at the wall?")));
  }
  const power = el("input", { type: "checkbox", class: "switch", checked: lamp.on, "aria-label": `${lamp.name}: on or off` });
  power.addEventListener("change", () => setLamp(lamp, { on: power.checked }));
  const row = el("div", { class: `lamp-row${lamp.on ? "" : " is-off"}` }, lampDot(lamp),
    el("span", { class: "lamp-about" }, el("b", {}, lamp.name), el("small", {}, lamp.about || (lamp.on ? lampWords(lamp.how) : "Off"))), power);
  if (lamp.kind === "plug") return el("div", { class: "lamp" }, row);
  const shown = el("span", { class: "prefs-value" }, `${lamp.level}%`);
  const slider = el("input", { type: "range", class: "prefs-range", min: 1, max: 100, step: 1, value: lamp.level, "aria-label": `${lamp.name}: brightness` });
  slider.addEventListener("input", () => { shown.textContent = `${slider.value}%`; lampLevel(lamp, Number(slider.value), false); });
  slider.addEventListener("change", () => lampLevel(lamp, Number(slider.value), true));
  const open = lamps.open === lamp.id;
  const more = el("button", { class: `chip lamp-more${open ? " on" : ""}`, type: "button", "aria-expanded": open ? "true" : "false" }, "Colours and scenes");
  more.addEventListener("click", () => { lamps.open = open ? "" : lamp.id; renderLamps(); });
  return el("div", { class: "lamp" }, row, el("div", { class: "lamp-level" }, slider, shown), more, open ? lampChoices(lamp) : null);
}

/* What this lamp can show: whites, colours, and the scenes its kind has. */
function lampChoices(lamp) {
  const kind = lamp.kind || "";
  const any = lamp.id === "all" || !kind;
  const pick = (change) => () => setLamp(lamp, change);
  const groups = [];
  if (any || kind === "colour" || kind === "white") {
    groups.push(el("div", { class: "chips" }, (lamps.options.whites || []).map(([name]) =>
      el("button", { class: "chip", type: "button", onclick: pick({ color: name }) }, `${name.charAt(0).toUpperCase()}${name.slice(1)} white`))));
  }
  if (any || kind === "colour") {
    groups.push(el("div", { class: "lamp-colours" }, (lamps.options.colours || []).map(([name, hex]) =>
      el("button", { class: "lamp-colour", type: "button", style: `--lamp: ${hex}`, "aria-label": name, title: name, onclick: pick({ color: name }) }))));
  }
  const scenes = (lamps.options.scenes || []).filter((s) => any || s.kinds.includes(kind));
  if (scenes.length) {
    groups.push(el("div", { class: "chips" }, scenes.map((s) => el("button", { class: "chip", type: "button", onclick: pick({ scene: s.name }) }, s.name))));
  }
  return el("div", { class: "lamp-choices" }, groups);
}

/* The slider: while it moves, at most every LAMP_SEND_MS; where it stops, always. */
function lampLevel(lamp, level, last) {
  const sending = lamps.sending[lamp.id] || (lamps.sending[lamp.id] = { at: 0, timer: null });
  clearTimeout(sending.timer);
  const go = () => { sending.at = Date.now(); setLamp(lamp, { brightness: level }, false, last); };
  const wait = LAMP_SEND_MS - (Date.now() - sending.at);
  if (last || wait <= 0) go();
  else sending.timer = setTimeout(go, wait);
}

async function setLamp(lamp, change, redraw = true, settled = redraw) {
  const affected = lamp.id === "all" ? lamps.list.filter((l) => l.answers) : [lamp];
  for (const l of [lamp, ...affected]) { // shown at once
    if ("on" in change) l.on = change.on;
    if ("brightness" in change) { l.level = change.brightness; l.on = true; }
    if (change.scene) l.how = `scene ${change.scene.toLowerCase()}`;
    if (change.color) l.how = (lamps.options.whites || []).some(([w]) => w === change.color) ? `${change.color} white` : change.color;
    if (change.scene || change.color) l.on = true;
  }
  if (lamp.id === "all") Object.assign(lamp, allLamps(lamps.list.filter((l) => l.answers)));
  if (redraw) renderLamps();
  try {
    await api("POST", "/api/lamp", { id: lamp.id, ...change });
  } catch (error) {
    if (error instanceof Unpaired) return unpaired();
    toast(error.shown ? error.message : "Can't reach your computer right now.");
    return loadLamps(); // as they really are
  }
  // then as the lamps really are ("on" brings back what a lamp was; a colour its exact shade),
  // but not while a slider is still moving
  if (settled) {
    clearTimeout(lamps.reread);
    lamps.reread = setTimeout(loadLamps, 1200);
  }
}

/* ---------- the computer's screen, live (story 155) ----------
   Frames come when something changes on that screen (about 5 a second at most), asked for one
   after the other like the conversation's events. "Follow" is the screen of the window you're
   working in; a chip picks one screen. On a call, the call becomes a bar on top: it goes on
   (listening, answering), and the bar brings the call back, mutes or ends it. */

const live = { open: false, which: "follow", id: 0, url: "", turn: 0, frames: [], quiet: 0, label: "", screenId: "" };

async function openLive(which = "follow") {
  if (live.open && live.which === String(which || "follow")) return; // already showing it
  $("#controls").hidden = true;
  $("#viewer").hidden = true;
  live.open = true;
  live.which = String(which || "follow");
  live.id = 0;
  live.frames = [];
  $("#live").hidden = false;
  $("#live-wait").hidden = false;
  $("#live-wait").textContent = "Connecting to your screen…";
  $("#live").classList.remove("bare");
  dockCall();
  showScreens();
  liveLoop(++live.turn);
}

function closeLive() {
  if (remote.on) controlOff();
  zoomReset();
  live.open = false;
  live.turn += 1;
  if (live.asking) live.asking.abort();
  $("#live").hidden = true;
  if (live.url) URL.revokeObjectURL(live.url);
  live.url = "";
  $("#live-img").removeAttribute("src");
  dockCall();
}

async function showScreens() {
  const box = $("#live-screens");
  let screens = [];
  try {
    const data = await api("GET", "/api/live/screens");
    screens = data.screens || [];
    remote.allowed = !!data.control; // the phone may use the mouse and keyboard
  } catch (error) {
    if (error instanceof Unpaired) return unpaired();
  }
  showControl();
  const chip = (id, label) => el("button", { class: `chip${live.which === id ? " on" : ""}`, type: "button",
    onclick: () => { if (live.which !== id) { live.which = id; live.id = 0; zoomReset(); showScreens(); liveLoop(++live.turn); } } }, label);
  box.replaceChildren(chip("follow", "Follow"), ...screens.map((s) => chip(s.id, s.label.replace(/^Screen (\d+) · /, "$1 · "))));
}

async function liveLoop(turn) {
  if (DEMO) return demoLive(turn);
  while (live.open && turn === live.turn) {
    let response;
    const abort = live.asking = new AbortController(); // closing it stops asking
    const timer = setTimeout(() => abort.abort(), 12000);
    try {
      response = await fetch(`/api/live?screen=${encodeURIComponent(live.which)}&after=${live.id}`, {
        headers: { Authorization: `Bearer ${S.key}` }, cache: "no-store", signal: abort.signal });
    } catch (error) {
      if (turn !== live.turn) return;
      $("#live-state").textContent = "Can't reach your computer · trying again…";
      await new Promise((r) => setTimeout(r, 1500));
      continue;
    } finally {
      clearTimeout(timer);
    }
    if (turn !== live.turn) return;
    if (response.status === 401) return unpaired();
    if (response.status === 204) { // nothing changed on the screen
      live.quiet += 1;
      showLiveState();
      continue;
    }
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      $("#live-wait").hidden = false;
      $("#live-wait").textContent = data.error || "The screen can't be shown right now.";
      await new Promise((r) => setTimeout(r, 3000));
      continue;
    }
    const blob = await response.blob();
    if (turn !== live.turn) return;
    const url = URL.createObjectURL(blob);
    $("#live-img").src = url;
    if (live.url) URL.revokeObjectURL(live.url);
    live.url = url;
    live.id = Number(response.headers.get("X-Frame")) || live.id + 1;
    live.label = decodeURIComponent(response.headers.get("X-Screen") || "");
    live.screenId = decodeURIComponent(response.headers.get("X-Screen-Id") || ""); // where taps go
    live.frames.push(Date.now());
    live.quiet = 0;
    $("#live-wait").hidden = true;
    showLiveState();
  }
}

function showLiveState() {
  const now = Date.now();
  live.frames = live.frames.filter((t) => now - t < 3000);
  $("#live-title").textContent = live.label || "Your screen";
  const fps = Math.round(live.frames.length / 3);
  $("#live-state").textContent = !live.frames.length ? "Up to date: nothing is moving on this screen"
    : fps < 1 ? "Up to date" : `${fps} frame${fps === 1 ? "" : "s"} a second`;
}

/* Picture: this screen now, into the conversation (to keep). */
async function livePicture() {
  try {
    await api("POST", "/api/screen", { screen: live.which });
    toast("The picture is in the conversation");
  } catch (error) {
    toast(error.shown ? error.message : "Can't reach your computer right now.");
  }
}

/* The demo: a made-up screen, still. */
function demoLive(turn) {
  $("#live-img").src = window.AbdohDemo.picture();
  live.label = live.which === "follow" ? "Screen 1 · Laptop screen" : `Screen ${live.which} · HP 32f`;
  live.screenId = live.which === "follow" ? "1" : live.which;
  $("#live-wait").hidden = true;
  live.frames = [Date.now(), Date.now(), Date.now(), Date.now(), Date.now(), Date.now(), Date.now(), Date.now(), Date.now(), Date.now(), Date.now(), Date.now()];
  showLiveState();
}

/* ---------- tap and type on the live screen: the phone as a remote control (story 160) ----------
   With Control on: a tap clicks there, a double tap double-clicks, a long press right-clicks, a
   drag with one finger drags, two fingers scroll, and a pinch zooms the picture here only (to
   hit small buttons), never the computer. Keyboard opens the phone's keyboard: what's typed is
   typed on the computer, with a row of the keys a phone keyboard lacks. Needs the permission
   on the computer (Permissions → The phone may use the mouse and keyboard). */

const remote = { on: false, allowed: false, queue: [], sending: false, typed: "", typeTimer: null };
const gesture = { pointers: new Map(), mode: "", start: null, last: null, long: null, tap: null, two: null, scrollAt: 0, scroll: [0, 0] };
const zoom = { scale: 1, x: 0, y: 0 };
const TAP = { move: 12, longMs: 550, doubleMs: 280, near: 40 };
const TYPING = " "; // the box always holds this, so Backspace has something to delete

function showControl() {
  $("#live-control-label").textContent = remote.on ? "Control on" : "Control";
  $("#live-control").classList.toggle("on", remote.on);
  $("#live-control").setAttribute("aria-pressed", remote.on ? "true" : "false");
  $("#live-keyboard").hidden = !remote.on;
  $("#live").classList.toggle("control", remote.on);
}

function liveHint(text) {
  $("#live-hint").textContent = text;
  $("#live-hint").hidden = !text;
}

async function toggleControl() {
  if (remote.on) return controlOff();
  if (!remote.allowed) {
    return liveHint("This phone may not use the computer's mouse and keyboard. To allow it, on the computer: Settings → Permissions → The phone may use the mouse and keyboard.");
  }
  try {
    await api("POST", "/api/input", { kind: "start" });
  } catch (error) {
    if (error instanceof Unpaired) return unpaired();
    return liveHint(error.shown ? error.message : "Can't reach your computer right now.");
  }
  remote.on = true;
  liveHint("");
  $("#live").classList.remove("bare");
  showControl();
  toast("Tap to click · hold to right-click · two fingers scroll");
}

function controlOff(tell = true, why = "") {
  remote.on = false;
  remote.queue = [];
  clearTimeout(gesture.long);
  if (gesture.tap) clearTimeout(gesture.tap.timer);
  gesture.tap = null;
  gesture.pointers.clear();
  gesture.mode = "";
  typingOff();
  showControl();
  if (why) liveHint(why);
  if (tell) api("POST", "/api/input", { kind: "end" }).catch(() => {});
}

/* One input after the other, in order; a newer move replaces one that hasn't gone yet. */
function sendInput(data) {
  if (!remote.on) return;
  const input = { screen: live.screenId, ...data };
  const last = remote.queue[remote.queue.length - 1];
  if (data.kind === "move" && last && last.kind === "move") remote.queue[remote.queue.length - 1] = input;
  else remote.queue.push(input);
  pumpInputs();
}

async function pumpInputs() {
  if (remote.sending) return;
  remote.sending = true;
  while (remote.queue.length && remote.on) {
    const input = remote.queue.shift();
    try {
      await api("POST", "/api/input", input, { timeout: 8000 });
    } catch (error) {
      if (error instanceof Unpaired) { remote.sending = false; return unpaired(); }
      if (error.status === 403) { controlOff(false, error.message); break; }
      toast(error.shown ? error.message : "Can't reach your computer right now.");
      remote.queue = remote.queue.filter((i) => i.kind !== "move");
    }
  }
  remote.sending = false;
}

/* Where on the screen's picture a finger is: fractions (0 to 1), or null outside it. */
function framePoint(clientX, clientY, clamp = false) {
  const img = $("#live-img");
  if (!img.naturalWidth) return null;
  const box = img.getBoundingClientRect();
  const scale = Math.min(box.width / img.naturalWidth, box.height / img.naturalHeight);
  const width = img.naturalWidth * scale;
  const height = img.naturalHeight * scale;
  let x = (clientX - box.left - (box.width - width) / 2) / width;
  let y = (clientY - box.top - (box.height - height) / 2) / height;
  if (clamp) { x = Math.min(1, Math.max(0, x)); y = Math.min(1, Math.max(0, y)); }
  if (x < 0 || x > 1 || y < 0 || y > 1) return null;
  return { x: Math.round(x * 10000) / 10000, y: Math.round(y * 10000) / 10000 };
}

function twoFingers() {
  const [a, b] = [...gesture.pointers.values()];
  return { dist: Math.hypot(a.x - b.x, a.y - b.y), x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
}

function onPointerDown(e) {
  if (!remote.on || e.target.closest("button, .live-hint")) return; // a button is never the screen
  e.preventDefault();
  $("#live-stage").setPointerCapture(e.pointerId);
  gesture.pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
  if (gesture.pointers.size === 1) {
    gesture.mode = "pending";
    gesture.start = { x: e.clientX, y: e.clientY, t: Date.now() };
    gesture.last = gesture.start;
    clearTimeout(gesture.long);
    gesture.long = setTimeout(longPress, TAP.longMs);
  } else if (gesture.pointers.size === 2) {
    clearTimeout(gesture.long);
    if (gesture.mode === "drag") endDrag();
    const two = twoFingers();
    gesture.mode = "two";
    gesture.two = { ...two, startDist: two.dist, startX: two.x, startY: two.y, kind: "", scale: zoom.scale, panX: zoom.x, panY: zoom.y };
    gesture.scroll = [0, 0];
  }
}

function onPointerMove(e) {
  if (!remote.on || !gesture.pointers.has(e.pointerId)) return;
  e.preventDefault();
  gesture.pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
  if (gesture.mode === "pending" && Math.hypot(e.clientX - gesture.start.x, e.clientY - gesture.start.y) > TAP.move) {
    clearTimeout(gesture.long);
    const from = framePoint(gesture.start.x, gesture.start.y);
    if (!from) { gesture.mode = "outside"; return; }
    gesture.mode = "drag";
    sendInput({ kind: "down", ...from });
  }
  if (gesture.mode === "drag") {
    gesture.last = { x: e.clientX, y: e.clientY };
    sendInput({ kind: "move", ...framePoint(e.clientX, e.clientY, true) });
  } else if (gesture.mode === "two" && gesture.pointers.size === 2) twoMove();
}

/* Two fingers: apart or together zooms the picture here; together the same way scrolls there. */
function twoMove() {
  const two = gesture.two;
  const now = twoFingers();
  if (!two.kind) {
    if (Math.abs(now.dist - two.startDist) > 28) two.kind = "pinch";
    else if (Math.hypot(now.x - two.startX, now.y - two.startY) > 14) two.kind = "scroll";
  }
  if (two.kind === "pinch") {
    zoom.scale = Math.min(5, Math.max(1, two.scale * (now.dist / two.startDist)));
    zoom.x = two.panX + (now.x - two.startX);
    zoom.y = two.panY + (now.y - two.startY);
    applyZoom();
  } else if (two.kind === "scroll") {
    gesture.scroll[0] += two.x - now.x; // fingers left: the page goes right
    gesture.scroll[1] += two.y - now.y; // fingers up: the page goes down
    Object.assign(two, { x: now.x, y: now.y });
    if (Date.now() - gesture.scrollAt > 70) {
      const at = framePoint(now.x, now.y, true);
      const [right, down] = gesture.scroll.map((px) => Math.round((px / 45) * 100) / 100);
      if (at && (right || down)) sendInput({ kind: "scroll", ...at, down, right });
      gesture.scroll = [0, 0];
      gesture.scrollAt = Date.now();
    }
  }
}

function onPointerUp(e) {
  if (!gesture.pointers.has(e.pointerId)) return;
  gesture.pointers.delete(e.pointerId);
  if (!remote.on) return;
  clearTimeout(gesture.long);
  if (gesture.mode === "pending" && e.type === "pointerup") tapAt(gesture.start);
  if (gesture.mode === "drag") endDrag();
  if (!gesture.pointers.size) gesture.mode = "";
  else if (gesture.mode === "two") gesture.mode = "done"; // one finger left: nothing more
}

function endDrag() {
  const at = gesture.last || gesture.start;
  sendInput({ kind: "up", ...framePoint(at.x, at.y, true) });
  gesture.mode = "done";
}

/* A tap clicks a moment later, unless a second one comes: then it double-clicks. */
function tapAt(point) {
  const at = framePoint(point.x, point.y);
  if (!at) return;
  const first = gesture.tap;
  if (first && Math.hypot(point.x - first.x, point.y - first.y) < TAP.near) {
    clearTimeout(first.timer);
    gesture.tap = null;
    return sendInput({ kind: "double", ...first.at });
  }
  if (first) { clearTimeout(first.timer); sendInput({ kind: "tap", ...first.at }); }
  const tap = { x: point.x, y: point.y, at };
  tap.timer = setTimeout(() => { if (gesture.tap === tap) gesture.tap = null; sendInput({ kind: "tap", ...at }); }, TAP.doubleMs);
  gesture.tap = tap;
}

function longPress() {
  if (gesture.mode !== "pending") return;
  const at = framePoint(gesture.start.x, gesture.start.y);
  gesture.mode = "done";
  if (!at) return;
  if (navigator.vibrate) navigator.vibrate(12);
  sendInput({ kind: "right", ...at });
}

function applyZoom() {
  if (zoom.scale <= 1.01) Object.assign(zoom, { scale: 1, x: 0, y: 0 });
  const stage = $("#live-stage").getBoundingClientRect();
  const most = [(stage.width * (zoom.scale - 1)) / 2, (stage.height * (zoom.scale - 1)) / 2];
  zoom.x = Math.min(most[0], Math.max(-most[0], zoom.x));
  zoom.y = Math.min(most[1], Math.max(-most[1], zoom.y));
  $("#live-img").style.transform = zoom.scale === 1 ? "" : `translate(${zoom.x}px, ${zoom.y}px) scale(${zoom.scale})`;
  $("#live-fit").hidden = zoom.scale === 1;
}

function zoomReset() {
  Object.assign(zoom, { scale: 1, x: 0, y: 0 });
  applyZoom();
}

/* The phone's keyboard, typing on the computer. */
function typingOn() {
  const box = $("#remote-typing");
  $("#remote-keys").hidden = false; // first: a hidden box can't take the focus
  box.value = TYPING;
  box.focus(); // in the tap: the phone's keyboard opens
  box.setSelectionRange(TYPING.length, TYPING.length);
  placeKeys();
}

function typingOff() {
  flushTyped();
  $("#remote-keys").hidden = true;
  $("#remote-typing").blur();
}

function typed(e) {
  const box = $("#remote-typing");
  if (e.isComposing) return; // a word being put together (some keyboards): when it's done
  const value = box.value;
  if (e.inputType === "deleteContentBackward" || value.length < TYPING.length) pressKey("backspace");
  else {
    const added = value.startsWith(TYPING) ? value.slice(TYPING.length) : value;
    const lines = added.split("\n");
    lines.forEach((line, i) => {
      if (line) typeText(line);
      if (i < lines.length - 1) pressKey("enter");
    });
  }
  box.value = TYPING;
  box.setSelectionRange(TYPING.length, TYPING.length);
}

function typeText(text) {
  remote.typed += text;
  clearTimeout(remote.typeTimer);
  remote.typeTimer = setTimeout(flushTyped, 150); // a few letters at a time, not one request each
}

function flushTyped() {
  clearTimeout(remote.typeTimer);
  if (!remote.typed) return;
  const text = remote.typed;
  remote.typed = "";
  sendInput({ kind: "text", text });
}

function pressKey(key) {
  flushTyped();
  sendInput({ kind: "key", key });
}

/* The key row sits right above the phone's keyboard. */
function placeKeys() {
  const view = window.visualViewport;
  if (!view || $("#remote-keys").hidden) return;
  $("#remote-keys").style.bottom = `${Math.max(0, window.innerHeight - view.height - view.offsetTop)}px`;
}

function setupRemote() {
  const stage = $("#live-stage");
  stage.addEventListener("pointerdown", onPointerDown);
  stage.addEventListener("pointermove", onPointerMove);
  stage.addEventListener("pointerup", onPointerUp);
  stage.addEventListener("pointercancel", onPointerUp);
  $("#live-control").addEventListener("click", toggleControl);
  $("#live-keyboard").addEventListener("click", () => ($("#remote-keys").hidden ? typingOn() : typingOff()));
  $("#live-fit").addEventListener("click", zoomReset);
  $("#remote-done").addEventListener("click", typingOff);
  $("#live-hint").addEventListener("click", () => liveHint(""));
  $("#remote-typing").addEventListener("input", typed);
  $("#remote-typing").addEventListener("compositionend", typed);
  $("#remote-typing").addEventListener("blur", () => { setTimeout(() => { if (document.activeElement !== $("#remote-typing")) { flushTyped(); $("#remote-keys").hidden = true; } }, 50); });
  for (const key of document.querySelectorAll("[data-key]")) {
    const press = (e) => { e.preventDefault(); pressKey(key.dataset.key); }; // the keyboard stays open
    key.addEventListener("touchstart", press, { passive: false });
    key.addEventListener("mousedown", press);
  }
  if (window.visualViewport) {
    window.visualViewport.addEventListener("resize", placeKeys);
    window.visualViewport.addEventListener("scroll", placeKeys);
  }
}

/* A call while the screen is live or the board is up: the call is a bar on top
   (it goes on), and comes back when they close (or with a tap on the bar). */
function dockCall() {
  const docked = call.on && (call.minimized || live.open || board.open || prefs.open || !$("#siri-view").hidden || camera.on || YourPages.over());
  $("#call").classList.toggle("docked", docked);
  $("#call-bar").hidden = !docked;
  document.body.classList.toggle("call-docked", docked);
}

/* The bar's tap: back to the call (what's up over it closes). */
function backToCall() {
  call.minimized = false;
  if (live.open) closeLive();
  if (board.open) closeBoard();
  if (prefs.open) closeSettings();
  if (!$("#siri-view").hidden) closeSiri();
  if (camera.on) closeCamera();
  dockCall();
}

/* ---------- pictures and files from the computer (stories 148, 149) ----------
   Behind secret links (/media/<id>, an hour): an <img> and the phone's own viewer can't send
   the phone's key. */

function mediaSrc(event) {
  return event.src || `/media/${event.id}`; // the demo draws its own
}

function addMedia(event) {
  if (event.type === "file") return place(fileCard(event), "msg abdoh media");
  if (event.type === "board") return boardChip(event.id);
  if (event.type === "page") return YourPages.chip(event);
  const src = mediaSrc(event);
  const figure = el("figure", { class: "shot", onclick: () => openViewer(src, event.caption || "") });
  const img = el("img", { src, alt: event.caption || "The computer's screen", loading: "lazy" });
  img.addEventListener("error", () => figure.replaceChildren(el("span", { class: "gone" }, "This picture has expired.")));
  img.addEventListener("load", () => scrollDown()); // its height is known now
  figure.append(img);
  if (event.caption) figure.append(el("figcaption", {}, event.caption));
  return place(figure, "msg abdoh media");
}

/* A file card: its name, size and kind; Open (the phone's own viewer) and Download. */
function fileCard(event) {
  const src = mediaSrc(event);
  return el("div", { class: "file" },
    el("span", { class: `file-icon ${event.kind || "file"}`, "aria-hidden": "true" }, fileLabel(event)),
    el("div", { class: "file-main" },
      el("span", { class: "file-about" }, el("b", {}, event.name || "A file"), el("small", {}, size(event.size))),
      el("div", { class: "file-buttons" },
        el("a", { class: "file-button", href: src, target: "_blank", rel: "noopener" }, "Open"),
        el("button", { class: "file-button primary", type: "button", onclick: (e) => saveToPhone(event, e.currentTarget) }, "Save to phone"))));
}

/* Save to phone: the file comes to the phone first, then the phone's share sheet opens with it
   (Save to Files, Photos, or an app). The share sheet needs a fresh tap: when getting a big
   file took too long, the button says to tap again. Without a share sheet: a download. */
async function saveToPhone(event, button) {
  const src = mediaSrc(event);
  const link = `${src}${src.includes("?") ? "&" : "?"}download=1`;
  const download = (href) => {
    const a = el("a", { href, download: event.name || "file" });
    document.body.append(a);
    a.click();
    a.remove();
  };
  if (DEMO) return toast("The phone's share sheet opens here: Save to Files");
  if (!navigator.canShare || !window.File) return download(link);
  if (!button.file) {
    button.disabled = true;
    button.textContent = "Getting it…";
    try {
      const response = await fetch(link, { cache: "no-store" });
      if (!response.ok) throw new Error("gone");
      const blob = await response.blob();
      button.file = new File([blob], event.name || "file", { type: blob.type || "application/octet-stream" });
    } catch (error) {
      toast("The file couldn't come: its link may have expired (an hour).");
      button.disabled = false;
      button.textContent = "Save to phone";
      return;
    }
    button.disabled = false;
  }
  if (!navigator.canShare({ files: [button.file] })) {
    const url = URL.createObjectURL(button.file);
    download(url);
    setTimeout(() => URL.revokeObjectURL(url), 60000); // it has been read by then
    return;
  }
  try {
    await navigator.share({ files: [button.file] });
    button.textContent = "Save to phone";
  } catch (error) {
    if (error && error.name === "NotAllowedError") { // getting it took the tap's moment
      button.textContent = "Tap to save";
      toast("It's here: tap Tap to save");
    } else button.textContent = "Save to phone";
  }
}

function fileLabel(event) {
  const dot = String(event.name || "").lastIndexOf(".");
  return dot > 0 ? String(event.name).slice(dot + 1, dot + 5).toUpperCase() : "FILE";
}

function size(bytes) {
  const n = Number(bytes) || 0;
  if (n < 1024) return `${n} bytes`;
  if (n < 1024 * 1024) return `${Math.round(n / 1024)} KB`;
  if (n < 1024 ** 3) return `${(n / 1024 / 1024).toFixed(n < 10 * 1024 * 1024 ? 1 : 0)} MB`;
  return `${(n / 1024 ** 3).toFixed(1)} GB`;
}

function openViewer(src, caption) {
  $("#viewer-img").src = src;
  $("#viewer-caption").textContent = caption;
  $("#viewer-open").href = src;
  $("#viewer-open").hidden = src.startsWith("data:");
  $("#viewer").hidden = false;
}

function closeViewer() {
  $("#viewer").hidden = true;
  $("#viewer-img").removeAttribute("src");
}

/* ---------- Abdoh's own settings (story 157) ----------
   The everyday ones (voice, how it listens and talks, memory), the same as on the computer:
   a change counts at once there. Never permissions or keys (they stay on the computer). */

const prefs = { open: false };

async function openSettings() {
  $("#menu").hidden = true;
  prefs.open = true;
  $("#settings-view").hidden = false;
  dockCall();
  await showSettings();
}

function closeSettings() {
  prefs.open = false;
  $("#settings-view").hidden = true;
  dockCall();
}

async function showSettings() {
  const body = $("#settings-body");
  if (!body.children.length) body.replaceChildren(el("p", { class: "board-empty" }, "…"));
  let data;
  try {
    data = await api("GET", "/api/settings");
  } catch (error) {
    if (error instanceof Unpaired) return unpaired();
    return body.replaceChildren(el("p", { class: "board-empty" }, error.shown ? error.message : "Can't reach your computer right now."));
  }
  const scroll = body.scrollTop;
  body.replaceChildren(...(data.sections || []).map((section) => el("div", { class: "prefs-group" },
    el("h3", {}, section.title), ...section.settings.map(settingRow))));
  body.scrollTop = scroll;
}

function settingRow(s) {
  const save = async (value, undo, key = s.key) => {
    try {
      const result = await api("POST", "/api/settings", { key, value });
      if (!result.ok) { toast(result.error || "That can't be changed."); undo(); return false; }
      toast(result.restart ? `${result.text} · after a restart` : result.text);
      return true;
    } catch (error) {
      toast(error.shown ? error.message : "Can't reach your computer right now.");
      undo();
      return false;
    }
  };
  let control;
  if (s.kind === "bool") {
    control = el("input", { type: "checkbox", class: "switch", checked: !!s.value, "aria-label": s.label });
    control.addEventListener("change", () => save(control.checked, () => { control.checked = !control.checked; }));
  } else if (s.kind === "choice") {
    control = el("select", { class: "prefs-select", "aria-label": s.label },
      s.choices.map(([value, name]) => el("option", { value, selected: value === s.value }, name)));
    let was = s.value;  // what it goes back to: the last one that was saved
    control.addEventListener("change", async () => {
      const now = control.value;
      if (await save(now, () => { control.value = was; })) was = now;
    });
  } else if (s.kind === "hours") {
    control = TimeRange.control({ label: s.label, on: s.on, hours: s.value, input: "prefs-time",
      save: ({ on, hours }) => save(hours || on, () => {}, hours ? s.key : `${s.key}_on`) });
  } else {
    const shown = el("span", { class: "prefs-value" });
    const show = (v) => {
      shown.textContent = v == null || v === "" ? "not set" : s.unit === "%" ? `${v}%` : `${v}${s.unit ? ` ${s.unit}` : ""}`;
    };
    const slider = el("input", { type: "range", class: "prefs-range", min: s.low, max: s.high, step: s.step, value: s.value == null ? s.low : s.value, "aria-label": s.label });
    show(s.value);
    let was = s.value;
    slider.addEventListener("input", () => show(slider.value));
    slider.addEventListener("change", async () => {
      const now = Number(slider.value);
      if (await save(now, () => { slider.value = was; show(was); })) was = now;
    });
    control = el("div", { class: "prefs-number" }, slider, shown);
  }
  const wide = s.kind === "number" || s.kind === "hours";
  return el("div", { class: `prefs-row${wide ? " stacked" : ""}` },
    el("span", { class: "prefs-label" }, el("b", {}, s.label), s.help ? el("small", {}, s.help) : null), control);
}

/* ---------- the board (story 150) ----------
   The window's own board.js draws it (code, math, tables, drawings, pictures), loaded with
   KaTeX the first time it's needed; the newest card is written out the way a teacher writes. */

window.App = { boardPictures: {} }; // board.js finds the board's pictures here
const board = { cards: [], seen: new Set(), typist: null, ready: null, open: false, pdf: false };
const BOARD_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="13" rx="2"/><path d="M7 21l3-4M17 21l-3-4M7 9h6M7 12h9"/></svg>';

function loadBoard() {
  board.ready = board.ready || (async () => {
    document.head.append(el("link", { rel: "stylesheet", href: "vendor/katex/katex.min.css" }));
    await loadScript("vendor/katex/katex.min.js");
    await loadScript("vendor/katex/contrib/mhchem.min.js");
    await loadScript("board.js");
    if (typeof Board === "undefined") throw new Error("The board couldn't load."); // a const, not on window
    board.typist = new Board.Typist((text) => {
      const list = $("#board");
      if (!board.open || !list.lastElementChild || !list.lastElementChild.classList.contains("board-item")) return;
      list.lastElementChild.replaceWith(Board.render(text));
      follow();
    });
    const last = board.cards[board.cards.length - 1];
    if (last) board.typist.set(last, false); // what was there before: whole
  })().catch((error) => { board.ready = null; throw error; }); // the next card, or opening it, tries again
  return board.ready;
}

/* A card grew (or the board was cleared: null). */
function takeBoard(card) {
  if (!card) {
    board.cards = [];
    App.boardPictures = {};
    if (board.typist) board.typist.set(null);
    return renderBoard();
  }
  const last = board.cards[board.cards.length - 1];
  if (last && last.id === card.id) board.cards[board.cards.length - 1] = card;
  else board.cards = [...board.cards, card].slice(-30);
  const fresh = !board.seen.has(card.id);
  board.seen.add(card.id);
  if (fresh) {
    boardChip(card.id);
    scrollDown();
    if (call.on || S.answered < S.asked) openBoard(); // the answer to this phone is on it
  }
  loadBoard().then(() => {
    board.typist.set(card);
    renderBoard();
  }).catch(() => renderBoard());
}

/* The board's PDF came (a file card in the conversation): the board closes to show it. */
function boardPdfCame(event) {
  if (!board.pdf || !/\.pdf$/i.test(event.name || "")) return;
  board.pdf = false;
  if (board.open) closeBoard();
  toast("The board as a PDF: open it, or save it to your phone");
}

function takePicture(picture) {
  if (!picture.what) return;
  App.boardPictures = { ...App.boardPictures, [picture.what]: picture };
  for (const figure of document.querySelectorAll(".board-picture")) {
    if (figure.dataset.what === picture.what && figure.fill) figure.fill(picture);
  }
}

/* In the conversation: "On the board", with its first line, opens it. */
function boardChip(id) {
  const card = board.cards.find((c) => c.id === id);
  if (!card) return null;
  const title = el("small", {}, boardTitle(card.text));
  const chip = el("button", { class: "board-chip", type: "button", onclick: openBoard },
    el("span", { class: "board-chip-icon", html: BOARD_ICON }), el("span", { class: "board-chip-about" }, el("b", {}, "On the board"), title),
    el("span", { class: "board-chip-open" }, "Open"));
  chip.dataset.card = id;
  return place(chip, "msg abdoh media");
}

function boardTitle(text) {
  const line = String(text || "").split("\n").map((l) => l.trim()).find((l) => l && !l.startsWith("```")) || "";
  const plain = line.replace(/^#+\s*|^[-*•]\s+|^\d+[.)]\s+|[*`$|]/g, "").trim();
  return plain.length > 60 ? `${plain.slice(0, 59)}…` : plain || "A drawing";
}

async function openBoard() {
  board.open = true;
  $("#board-view").hidden = false;
  dockCall(); // on a call: the call goes on as a bar on top, and you watch the board
  const ready = loadBoard();
  renderBoard();
  try {
    await ready;
  } catch (error) { /* said on the board */ }
  renderBoard();
}

function closeBoard() {
  board.open = false;
  $("#board-view").hidden = true;
  dockCall();
}

/* Save as PDF: the computer makes it the way its window does, and it comes as a file card. */
async function boardPdf() {
  const button = $("#board-pdf");
  button.disabled = true;
  button.textContent = "Making the PDF…";
  try {
    await api("POST", "/api/board_pdf");
    board.pdf = true; // the next PDF that comes is this one: the board makes way for it
  } catch (error) {
    failed(error);
    if (!(error instanceof Unpaired)) toast(error.shown ? error.message : "Can't reach your computer right now.");
  }
  setTimeout(() => { button.disabled = false; button.textContent = "Save as PDF"; }, board.pdf ? 2500 : 0);
}

function renderBoard() {
  if (!board.open) return;
  const list = $("#board");
  const ready = typeof Board !== "undefined" && board.typist;
  $("#board-note").textContent = board.cards.length ? `${board.cards.length} card${board.cards.length === 1 ? "" : "s"}` : "";
  $("#board-pdf").hidden = !board.cards.length;
  if (!ready) {
    list.replaceChildren(el("p", { class: "board-empty" }, board.ready ? "Getting the board ready…" : "The board couldn't load."));
    return;
  }
  list.replaceChildren(...(board.cards.length ? board.cards.map((card) => Board.render(board.typist.shown(card)))
    : [el("p", { class: "board-empty" }, "Nothing on the board yet. Ask Abdoh to explain something on the board.")]));
  follow();
}

function follow() {
  const list = $("#board");
  requestAnimationFrame(() => { list.scrollTop = list.scrollHeight; });
}

/* ---------- a photo or a file for the computer (story 149) ----------
   Sent as soon as it's picked (with progress), then goes with the next message. */

function pickFile() {
  const input = $("#attach-input");
  input.value = "";
  input.click();
}

function attach(file) {
  if (!file) return;
  if (S.attached && S.attached.xhr) S.attached.xhr.abort();
  const item = { name: file.name || "file", size: file.size, id: null, progress: 0, failed: "", xhr: null };
  S.attached = item;
  if (file.size > 100 * 1024 * 1024) item.failed = "That file is too big for the computer (100 MB at most).";
  if (!file.size) item.failed = "That file is empty.";
  showAttached();
  if (item.failed) return;
  if (DEMO) {
    setTimeout(() => { item.progress = 1; item.id = "demo-file"; showAttached(); }, 900);
    return;
  }
  const xhr = new XMLHttpRequest();
  item.xhr = xhr;
  xhr.open("POST", `/api/upload?name=${encodeURIComponent(item.name)}`);
  xhr.setRequestHeader("Authorization", `Bearer ${S.key}`);
  xhr.upload.onprogress = (e) => { if (e.lengthComputable) { item.progress = e.loaded / e.total; showAttached(); } };
  xhr.onload = () => {
    let data = {};
    try { data = JSON.parse(xhr.responseText || "{}"); } catch (error) { /* not JSON */ }
    if (xhr.status === 401) return unpaired();
    if (xhr.status === 200 && data.id) Object.assign(item, { id: data.id, name: data.name || item.name, progress: 1 });
    else item.failed = data.error || "Your computer couldn't take that file.";
    item.xhr = null;
    showAttached();
  };
  xhr.onerror = () => { item.failed = "Your computer can't be reached right now."; item.xhr = null; showAttached(); };
  xhr.send(file);
}

function showAttached() {
  const item = S.attached;
  $("#attached").hidden = !item;
  if (item) {
    $("#attached-name").textContent = item.name;
    $("#attached-icon").textContent = fileLabel(item);
    $("#attached-state").textContent = item.failed || (item.id ? `${size(item.size)} · ready to send`
      : `Sending to the computer… ${Math.round(item.progress * 100)}%`);
    $("#attached").classList.toggle("failed", !!item.failed);
  }
  render();
}

function dropAttached() {
  if (S.attached && S.attached.xhr) S.attached.xhr.abort();
  S.attached = null;
  showAttached();
}

/* ---------- the computer's clipboard (story 149) ---------- */

async function openClipboard() {
  $("#controls").hidden = true;
  const box = $("#clip-text");
  box.value = "";
  box.placeholder = "Getting the computer's clipboard…";
  $("#clip").hidden = false;
  try {
    const data = await api("GET", "/api/clipboard");
    box.value = data.text || "";
  } catch (error) {
    if (error instanceof Unpaired) return unpaired();
  }
  box.placeholder = "Nothing copied on the computer. Paste here to send it there.";
}

async function copyHere() {
  const text = $("#clip-text").value;
  try {
    await navigator.clipboard.writeText(text);
  } catch (error) { // older phones: the selection
    $("#clip-text").select();
    document.execCommand("copy");
  }
  toast("Copied to this phone");
}

async function sendClipboard() {
  try {
    await api("POST", "/api/clipboard", { text: $("#clip-text").value });
    $("#clip").hidden = true;
    toast("On the computer's clipboard");
  } catch (error) {
    $("#clip").hidden = true;
    failed(error);
  }
}


/* What Abdoh is doing for this phone's request, step by step (story 147): live above its
   answer while it works, then folded into "3 steps". */
function addStep(text) {
  if (!text) return;
  if (!S.steps) {
    const title = el("span", { class: "work-title" });
    const list = el("ol", { class: "work-list" });
    const box = el("details", { class: "work", open: true }, el("summary", {}, el("i", { class: "spin" }), title), list);
    const node = el("div", { class: "msg abdoh work-msg" }, box);
    $("#messages").insertBefore(node, S.live || $("#typing"));
    S.steps = { node, box, title, list, count: 0, done: false };
  }
  S.steps.count += 1;
  S.steps.list.append(el("li", {}, text));
  showSteps();
  scrollDown();
}

function showSteps() {
  const steps = S.steps;
  if (!steps) return;
  const count = `${steps.count} step${steps.count === 1 ? "" : "s"}`;
  steps.title.textContent = steps.done ? count : `Working on it · ${count}`;
  steps.box.classList.toggle("done", steps.done);
}

function stepsDone() {
  if (!S.steps || S.steps.done) return;
  S.steps.done = true;
  S.steps.box.open = false;
  showSteps();
}

function replaceLine(line) {
  const match = /^You: ([\s\S]*)$/.exec(line || "");
  if (!match) return addLine(line, true);
  const items = [...document.querySelectorAll("#messages > .msg:not(#typing)")];
  const last = items[items.length - 1];
  if (last && last.classList.contains("you") && last.querySelector(".from")) {
    const text = last.querySelector(".text");
    if (text) {
      text.textContent = match[1];
      scrollDown();
      return;
    }
  }
  addLine(line, true);
}

function addLine(line, fresh = false) {
  const match = LINE.exec(line || "");
  if (!match) return note(line);
  const [, who, text] = match;
  if (who === "Abdoh") {
    // If a push-notification note with the same text just landed above this chat bubble,
    // drop the duplicate gray background note so the message only appears once.
    const items = [...document.querySelectorAll("#messages > .msg:not(#typing)")].filter(
      (item) => item !== S.live,
    );
    const prev = items[items.length - 1];
    if (prev && prev.classList.contains("note")) {
      const prevText = same(prev.textContent || "");
      const curText = same(text);
      if (prevText && (prevText === curText || prevText.endsWith(`: ${curText}`))) {
        prev.remove();
      }
    }
    if (S.live) {  // the reply grew sentence by sentence: now it's whole
      S.live.querySelector(".text").textContent = text;
      S.live = null;
    } else bubble("abdoh", text);
    if (call.on && call.state === "thinking") call.abdoh = text; // done without words: shown
    S.final = true;
    S.activity = "";
  } else {
    const fromPhone = who === "You (phone)";
    const sent = fresh && fromPhone ? takePending(text) : null;
    if (!sent) bubble("you", text, fromPhone ? null : "On the computer");
    S.live = null;
    S.final = false;
    if (S.steps) stepsDone();
    S.steps = null; // a new request: its own steps
    hideQuestion();
  }
  render();
  scrollDown();
}

/* A sentence of the reply to this phone: shown, and said if this phone asked and speaks (on a
   call, always). Not the rest of a reply that was stopped. */
function addSaid(event) {
  const wanted = call.on ? ANSWERING.includes(call.state) : S.speak;
  if (wanted && event.for === S.me && S.answered >= S.cut) play(event);
  if (S.final) return; // already shown whole (a short reply comes whole, then is said)
  if (!S.live) S.live = bubble("abdoh", "");
  const text = S.live.querySelector(".text");
  text.textContent = text.textContent ? `${text.textContent} ${event.text}` : event.text;
  S.activity = "";
  render();
  scrollDown();
}

function bubble(who, text, label = null) {
  const [words, file] = who === "you" ? withFile(text) : [text, ""];
  return place(el("div", { class: "bubble" }, label ? el("span", { class: "from" }, label) : null,
    file ? el("span", { class: "sent-file" }, `📎 ${file}`) : null,
    el("span", { class: "text" }, words)), `msg ${who}`);
}

/* The words of today's conversation, from the menu. */
let findBar = null;
function findInChat() {
  findBar = Find.bar({ label: "Search the conversation", root: () => $("#messages"), host: () => $("#chat"), closed: () => { findBar = null; } });
}

/* A long press on a message (story 357): Copy, Ask again and Edit; for Abdoh's, Say it again.
   (A mouse: the right button.) */
const HOLD_MS = 450;
function bindMessages() {
  const list = $("#messages");
  let timer = 0, from = null;
  const over = () => { clearTimeout(timer); timer = 0; };
  const held = (target) => target.closest(".msg.you, .msg.abdoh:not(.typing):not(.media):not(.work-msg)");
  list.addEventListener("touchstart", (e) => {
    over();
    const node = held(e.target);
    if (!node || e.touches.length > 1 || e.target.closest("a, button")) return;
    from = e.touches[0];
    timer = setTimeout(() => { timer = 0; openMessage(node); }, HOLD_MS);
  }, { passive: true });
  list.addEventListener("touchmove", (e) => {
    if (timer && Math.hypot(e.touches[0].clientX - from.clientX, e.touches[0].clientY - from.clientY) > 10) over();
  }, { passive: true });
  for (const kind of ["touchend", "touchcancel"]) list.addEventListener(kind, over);
  $("#chat").addEventListener("scroll", over, { passive: true });
  list.addEventListener("contextmenu", (e) => {
    const node = held(e.target);
    if (!node || e.target.closest("a")) return;
    e.preventDefault();
    if ($("#message").hidden) openMessage(node);
  });
  $("#message-close").addEventListener("click", shutMessage);
  $("#message").addEventListener("click", (e) => { if (e.target.id === "message") shutMessage(); });
}
function shutMessage() {
  $("#message").hidden = true;
  if ($("#message .arr")) Arrange.stop();
}

function openMessage(node) {
  const text = (node.querySelector(".text") || {}).textContent || "";
  if (!text.trim()) return;
  const choice = (label, run, name) => el("button", { class: "sheet-button", type: "button", "data-tool": name, onclick: () => { $("#message").hidden = true; run(); } }, label);
  const copy = choice("Copy", async () => {
    try { await navigator.clipboard.writeText(text); toast("Copied"); } catch (error) { toast("It couldn't be copied."); }
  }, "copy");
  const mine = node.classList.contains("you");
  $("#message-words").textContent = text;
  const place = mine ? "msg.you" : "msg.abdoh";
  const all = (mine ? [copy,
    node.querySelector(".sent-file") ? null : choice("Ask again", () => send(text, { withFile: false }), "again"),
    choice("Edit", () => {
      const box = $("#text");
      box.value = box.value.trim() ? `${box.value}\n${text}` : text;
      box.dispatchEvent(new Event("input", { bubbles: true }));
      box.focus();
    }, "edit")] : [copy, choice("Say it again", () => sayAgain(text), "say")]).filter(Boolean);
  $("#message-choices").replaceChildren(...Arrange.list(place, all, (button) => button.dataset.tool),
    el("button", { class: "message-customize", type: "button", onclick: customizeMessages }, "Customize these"));
  $("#message").hidden = false;
}

/* Which of these, and their order; on this phone only, as with the controls. */
const ON_MESSAGES = { "msg.you": ["Your messages", [["copy", "Copy"], ["again", "Ask again"], ["edit", "Edit"]]], "msg.abdoh": ["Abdoh's answers", [["copy", "Copy"], ["say", "Say it again"]]] };
function customizeMessages() {
  $("#message-words").textContent = "";
  $("#message-choices").replaceChildren();
  Arrange.start({
    title: "A long press on a message", into: $("#message-choices"), done: () => { $("#message").hidden = true; },
    lists: Object.entries(ON_MESSAGES).map(([place, [heading, items]]) => ({ place, heading, hide: true, items: items.map(([name, label]) => ({ name, label })) })),
  });
}

async function sayAgain(text) {
  silence();
  audioContext(); // made in the tap: a phone lets no sound start later by itself
  const turn = player.turn;
  let sound = null;
  try { sound = (await api("POST", "/api/sound", { text })).audio; } catch (error) { /* the phone's own voice */ }
  if (turn === player.turn) play({ text, audio: sound });
}

/* "explain this [sent photo.jpg]" -> ["explain this", "photo.jpg"]: what the phone sent with
   a message, shown as a file line above it. */
function withFile(text) {
  const sent = /^([\s\S]*?)\s*\[sent (.+)\]$/.exec(text || "");
  return sent ? [sent[1], sent[2]] : [text, ""];
}

/* A new message at the end of the conversation (above the typing dots). */
function place(content, classes) {
  const node = el("div", { class: classes }, content);
  const list = $("#messages");
  list.insertBefore(node, $("#typing"));
  while (list.children.length > MAX_MESSAGES) list.firstElementChild.remove();
  updateEmpty();
  return node;
}

function note(text) {
  if (!text || !text.trim()) return null;
  if (YourPages.over()) YourPages.tell(text); // the conversation is under it
  const items = [...document.querySelectorAll("#messages > .msg:not(#typing)")];
  const prev = items[items.length - 1];
  if (prev && prev.classList.contains("abdoh")) {
    const prevText = same(prev.querySelector(".text")?.textContent || prev.textContent || "");
    const curText = same(text);
    if (prevText && (curText === prevText || curText.endsWith(`: ${prevText}`))) return null;
  }
  return bubble("note", text);
}

const same = (text) => text.replace(/\s+/g, " ").trim().slice(0, 2000);

function takePending(text) {
  const at = S.pending.findIndex((p) => p.text === same(text) || p.voice);
  if (at < 0) return null;
  const [found] = S.pending.splice(at, 1);
  found.node.classList.remove("pending");
  const [words, file] = withFile(text);
  found.node.querySelector(".text").textContent = words;
  if (file && !found.node.querySelector(".sent-file")) found.node.querySelector(".bubble").prepend(el("span", { class: "sent-file" }, `📎 ${file}`));
  return found.node;
}

/* The header, the typing dots, and the buttons, from the state. */
function render() {
  const offline = S.online === false;
  S.busy = /^(Thinking|Speaking)/.test(S.status);
  $("#dot").className = `dot ${offline ? "off" : S.busy ? "busy" : S.online ? "on" : ""}`;
  $("#status").textContent = offline ? "Can't reach your computer" : S.activity ? `${S.activity}…`.replace(/\.+…$/, "…")
    : S.status.startsWith("Thinking") ? "Thinking…" : S.status.startsWith("Speaking") ? "Answering…"
      : /paus/i.test(S.status) ? "Paused on the computer" : S.online ? `Online · ${S.ai}` : "Connecting…";
  const waiting = !S.final && !S.live && (S.busy || S.pending.length > 0);
  const typing = $("#typing");
  if (waiting && !typing) {
    $("#messages").append(el("div", { class: "msg abdoh typing", id: "typing" }, el("div", { class: "bubble" }, el("i"), el("i"), el("i"))));
    scrollDown();
  } else if (!waiting && typing) typing.remove();
  const typed = !!$("#text").value.trim();
  const talking = S.busy || player.playing;
  $("#form").hidden = rec.on;
  $("#recording").hidden = !rec.on;
  $("#stop").hidden = !(talking && !typed && !S.attached);
  $("#mic").hidden = typed || talking; // with a photo waiting: say what to do with it, or type
  $("#send").hidden = !typed && !S.attached;
  updateEmpty();
}

function updateEmpty() {
  $("#empty").hidden = $("#messages").children.length > 0;
}

function online(on) {
  if (S.online === on) return;
  S.online = on;
  $("#offline").hidden = on;
  render();
}

function setAi(info) {
  S.ai = info.label || info.name || "Claude";
  render();
}

function setMode(name) {
  $("#mode").hidden = !name;
  $("#mode").textContent = name ? `${name} mode` : "";
}

/* An away period: what people get, who gets it (a switch), and I'm back. */
function setAway(away) {
  $("#away").hidden = !away;
  if (!away) return;
  $("#away-title").textContent = `Away ${away.when}`;
  $("#away-line").textContent = `“${away.text}” · ${away.count} got it${away.count ? `: ${away.answered.join(", ")}` : ""}`;
  for (const button of document.querySelectorAll("[data-away]")) {
    const on = button.dataset.away === away.audience;
    button.classList.toggle("on", on);
    button.setAttribute("aria-pressed", String(on));
  }
}

function scrollDown(now = false) {
  const chat = $("#chat");
  const near = chat.scrollHeight - chat.scrollTop - chat.clientHeight < 160;
  if (now || near) requestAnimationFrame(() => { chat.scrollTop = chat.scrollHeight; });
}

/* ---------- asking ---------- */

async function send(text, { withFile = true } = {}) {
  text = text.trim().replace(/\s+/g, " ");
  const file = withFile ? S.attached : null;
  if (file && !file.id) return toast(file.failed ? "That file didn't go: remove it or pick it again." : "The file is still on its way…");
  if (!text && !file) return;
  S.attached = null;
  showAttached();
  const shown = file ? `${text} [sent ${file.name}]`.trim() : text; // as the computer shows it
  silence(); // a new question: the last answer stops
  const node = bubble("you", shown);
  node.classList.add("pending");
  S.pending.push({ node, text: same(shown) });
  S.final = false;
  S.live = null;
  hideQuestion();
  render();
  scrollDown(true);
  try {
    const shot = await cameraShot(); // the camera is open: what it sees goes along
    const data = await api("POST", "/api/text", { text, speak: S.speak, files: file ? [file.id] : [], camera: shot });
    if (data.quiet) S.final = true; // only a file: kept on the computer, nothing to answer
    else S.asked += 1;
    render();
  } catch (error) {
    S.pending = S.pending.filter((p) => p.node !== node);
    node.classList.remove("pending");
    S.final = true;
    if (file && !S.attached) { // it didn't go: the file waits for the next message again
      S.attached = file;
      if (error.status === 410) file.failed = error.message; // gone: pick it again
      showAttached();
    }
    failed(error);
  }
}

function failed(error) {
  if (error instanceof Unpaired) return unpaired();
  note(error.shown ? error.message : "Couldn't send that: your computer can't be reached right now.");
  render();
  scrollDown(true);
}

function askQuestion(text) {
  $("#question-text").textContent = text;
  $("#question").hidden = false;
  scrollDown(true);
}

function hideQuestion() { $("#question").hidden = true; }

async function stop() {
  silence();
  S.cut = S.asked;
  render();
  try { await api("POST", "/api/stop"); } catch (error) { failed(error); }
}

/* ---------- hearing Abdoh's replies ----------
   Its own voice (a WAV from your computer) when it has a natural voice, else the phone's.
   A phone only plays sound after a tap: the first tap (send, talk) unlocks it. */

const player = { ctx: null, queue: [], playing: false, source: null, turn: 0, unlocked: false, gain: null, ducked: false };

function audioContext() {
  if (!player.ctx) {
    const Context = window.AudioContext || window.webkitAudioContext;
    if (Context) {
      player.ctx = new Context();
      let saved = "";
      try { saved = localStorage.getItem("abdoh.speaker") || ""; } catch (error) { /* private mode */ }
      if (saved && typeof player.ctx.setSinkId === "function") player.ctx.setSinkId(saved).catch(() => {}); // the output you chose last time
    }
  }
  return player.ctx;
}

function unlockAudio() {
  const ctx = audioContext();
  if (ctx && ctx.state === "suspended") ctx.resume();
  if (!player.unlocked && "speechSynthesis" in window && !DEMO) speechSynthesis.speak(new SpeechSynthesisUtterance(""));
  player.unlocked = true;
}

function play(event) {
  const sound = event.audio ? fetchSound(event.audio).catch(() => null) : null;
  player.queue.push({ text: event.text, sound });
  if (!player.playing) next(player.turn);
  render();
}

async function fetchSound(id) {
  if (DEMO) throw new Error("no sound in the demo");
  const response = await fetch(`/api/audio/${id}`, { headers: { Authorization: `Bearer ${S.key}` }, cache: "no-store" });
  if (!response.ok) throw new Error("the sound is gone");
  const data = await response.arrayBuffer();
  return new Promise((resolve, reject) => audioContext().decodeAudioData(data, resolve, reject));
}

async function next(turn) {
  const item = player.queue.shift();
  if (!item || turn !== player.turn) {
    player.playing = false;
    render();
    turnOver();
    return;
  }
  player.playing = true;
  if (call.on) callSays(item.text);
  try {
    const buf = item.sound ? await item.sound : null;
    if (buf) await playSound(buf);
    else await speakHere(item.text);
  } catch (error) {
    if (turn === player.turn) await speakHere(item.text); // the sound didn't come: the phone's voice
  }
  next(turn);
}

async function playSound(buffer) {
  const ctx = audioContext();
  if (ctx.state !== "running") {
    try {
      await Promise.race([
        ctx.resume(),
        new Promise((_, reject) => setTimeout(() => reject(new Error("audio suspended")), 1500)),
      ]);
    } catch (e) {
      throw new Error("audio context suspended");
    }
    if (ctx.state !== "running") throw new Error("audio context suspended");
  }
  return new Promise((resolve) => {
    const source = ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(output());
    source.onended = resolve;
    player.source = source;
    source.start();
  });
}

function speakHere(text) {
  return new Promise((resolve) => {
    if (DEMO) return setTimeout(resolve, 500 + text.length * 40); // the demo stays quiet
    if (!("speechSynthesis" in window)) return resolve();
    const line = new SpeechSynthesisUtterance(text);
    line.onend = resolve;
    line.onerror = resolve;
    speechSynthesis.speak(line);
  });
}

/* Abdoh's voice goes through this, so it can be turned down while you talk over it. */
function output() {
  if (!player.gain) {
    player.gain = audioContext().createGain();
    player.gain.connect(audioContext().destination);
  }
  return player.gain;
}

function duck(on) {
  if (player.ducked === on) return;
  player.ducked = on;
  if (player.gain) player.gain.gain.setTargetAtTime(on ? CALL.duck : 1, player.gain.context.currentTime, 0.05);
}

/* ---------- where Abdoh's voice plays ----------
   During a call a phone ties the sound to the microphone in use: on Android the "Speakerphone",
   "Headset earpiece" and Bluetooth entries of the microphone list are the real switch, and on an
   iPhone the phone's own microphone plays on its speaker while a headset's plays in the headset.
   So on a call we offer those and open the microphone again on the one you pick. Where only
   outputs can be picked (a computer's browser) setSinkId does it. Not every phone allows either:
   then the note says where the phone's own switch is. */

const SINK_KEY = "abdoh.speaker";
const CALL_MIC_KEY = "abdoh.callMic";
const ROUTE_NAMES = [[/speaker ?phone/i, "Phone speaker"], [/earpiece/i, "Phone earpiece"], [/bluetooth|airpods|buds/i, ""],
  [/wired|headset|headphone/i, "Headphones"], [/^(iphone|ipad).*mic/i, "Phone speaker"]];

function kept(key) {
  try { return localStorage.getItem(key) || ""; } catch (error) { return ""; }
}
function keep(key, value) {
  try { localStorage.setItem(key, value); } catch (error) { /* private mode */ }
}

function routeName(label) {
  for (const [match, name] of ROUTE_NAMES) if (match.test(label)) return name || label;
  return label;
}

/* What can be picked now: [{kind, id, label, on}]. */
async function soundRoutes() {
  if (DEMO) return [{ kind: "mic", id: "a", label: "Phone speaker", on: true }, { kind: "mic", id: "b", label: "Headphones" }];
  if (!navigator.mediaDevices || !navigator.mediaDevices.enumerateDevices) return [];
  let all = [];
  try { all = await navigator.mediaDevices.enumerateDevices(); } catch (error) { return []; }
  const real = (kind) => all.filter((d) => d.kind === kind && d.label && !["default", "communications"].includes(d.deviceId));
  const mics = real("audioinput");
  if (call.on && call.stream && mics.length > 1 && /android|iphone|ipad|mobile/i.test(navigator.userAgent)) {
    const track = call.stream.getAudioTracks()[0];
    const now = track && track.getSettings ? track.getSettings().deviceId : "";
    return mics.map((d) => ({ kind: "mic", id: d.deviceId, label: routeName(d.label), on: d.deviceId === now }));
  }
  const ctx = audioContext();
  if (!ctx || typeof ctx.setSinkId !== "function") return [];
  const now = typeof ctx.sinkId === "string" ? ctx.sinkId : "";
  return real("audiooutput").map((d) => ({ kind: "output", id: d.deviceId, label: d.label, on: d.deviceId === now }));
}

async function useRoute(route) {
  if (DEMO) return true;
  if (route.kind === "mic") return changeCallMic(route.id);
  try {
    await audioContext().setSinkId(route.id);
    keep(SINK_KEY, route.id);
    return true;
  } catch (error) { return false; }
}

async function openSpeakers() {
  const sheet = $("#speaker-sheet");
  const list = $("#speaker-list");
  const note = $("#speaker-note");
  sheet.hidden = false;
  const routes = await soundRoutes();
  const iphone = /iphone|ipad/i.test(navigator.userAgent);
  const help = iphone
    ? "If the sound doesn't move, open Control Center and choose the speaker or headphones in the sound box."
    : "If the sound doesn't move, choose it in the phone's own sound settings (the volume button's menu).";
  list.replaceChildren(...routes.map((route) => el("button", {
    class: "opt", type: "button", role: "radio", "aria-checked": String(!!route.on),
    onclick: async () => {
      if (!await useRoute(route)) { note.textContent = `The browser wouldn't switch. ${help}`; return; }
      sheet.hidden = true;
      toast(`Sound on ${route.label}`);
    },
  }, el("span", {}, route.label), el("span", {}, route.on ? "✓" : ""))));
  note.textContent = routes.length ? help : `Nothing to choose from here. ${iphone
    ? "Open Control Center and choose the speaker or headphones in the sound box."
    : "Connect headphones, or use the phone's own sound settings."}`;
}

function silence() {
  duck(false);
  player.turn += 1;
  player.queue = [];
  player.playing = false;
  if (player.source) {
    try { player.source.stop(); } catch (error) { /* already over */ }
    player.source = null;
  }
  if ("speechSynthesis" in window) speechSynthesis.cancel();
}

/* ---------- talking: tap the microphone, talk, tap send ----------
   The phone records, turns it into what your computer's speech recognition reads (16 kHz,
   mono, 16-bit) and sends it. A minute at most. */

const rec = { on: false, stream: null, source: null, node: null, chunks: [], rate: 48000, started: 0, timer: null, level: 0 };
const MAX_RECORD_MS = 60000;
const NO_MIC = { shown: true, message: "The microphone can't be used here. Open Abdoh from your Home Screen (or over https)." };

/* The microphone (null in the demo). Throws a message for people.
   On calls (`forCall`), disable browser autoGainControl so distant strangers in public aren't
   boosted during quiet pauses while echoCancellation + noiseSuppression stay on. */
async function openMic({ forCall = false, device = "" } = {}) {
  if (DEMO) return null;
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) throw NO_MIC;
  try {
    return await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: !forCall,
        ...(device ? { deviceId: { ideal: device } } : {}) } });
  } catch (error) {
    throw { shown: true, message: error && error.name === "NotAllowedError"
      ? "Abdoh may not use the microphone. Allow it for Abdoh (Settings → Safari → Microphone on an iPhone), then try again."
      : "The microphone isn't available right now." };
  }
}

const clock = (seconds) => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;

let opening = false; // the microphone: a second tap doesn't open a second one
async function startRecording() {
  if (opening || rec.on || call.on) return;
  unlockAudio();
  silence();
  opening = true;
  try {
    rec.stream = await openMic();
  } catch (error) {
    return failed(error);
  } finally {
    opening = false;
  }
  rec.chunks = [];
  if (rec.stream) {
    const ctx = audioContext();
    rec.rate = ctx.sampleRate;
    rec.source = ctx.createMediaStreamSource(rec.stream);
    rec.node = ctx.createScriptProcessor(4096, 1, 1);
    rec.node.onaudioprocess = (e) => {
      const data = e.inputBuffer.getChannelData(0);
      rec.chunks.push(new Float32Array(data));
      let sum = 0;
      for (let i = 0; i < data.length; i += 16) sum += data[i] * data[i];
      rec.level = Math.min(1, Math.sqrt(sum / (data.length / 16)) * 6);
    };
    rec.source.connect(rec.node);
    rec.node.connect(ctx.destination); // silent: it only runs while connected
  }
  rec.on = true;
  YourPages.hears(true);
  rec.started = Date.now();
  rec.timer = setInterval(showRecording, 100);
  showRecording();
  render();
}

function showRecording() {
  const ms = Date.now() - rec.started;
  $("#rec-time").textContent = clock(Math.floor(ms / 1000));
  const level = DEMO ? 0.35 + 0.3 * Math.sin(ms / 180) : rec.level;
  [...document.querySelectorAll(".meter i")].forEach((bar, i) => {
    const wave = 0.55 + 0.45 * Math.sin(ms / 120 + i * 1.3);
    bar.style.height = `${4 + Math.round(18 * level * wave)}px`;
  });
  if (ms >= MAX_RECORD_MS) stopRecording(true);
}

function stopRecording(sendIt) {
  if (!rec.on) return;
  rec.on = false;
  YourPages.hears(false, sendIt);
  clearInterval(rec.timer);
  if (rec.node) { rec.node.disconnect(); rec.node.onaudioprocess = null; }
  if (rec.source) rec.source.disconnect();
  if (rec.stream) rec.stream.getTracks().forEach((track) => track.stop()); // the microphone is free again
  rec.node = rec.source = rec.stream = null;
  render();
  if (!sendIt) return;
  const pcm = DEMO ? new ArrayBuffer(32000) : toPcm16k(rec.chunks, rec.rate);
  rec.chunks = [];
  if (pcm.byteLength < 16000 * 2 * 0.4) return note("That was very short. Tap the microphone, talk, then tap send.");
  sendVoice(pcm);
}

/* Float samples at the phone's rate -> 16 kHz 16-bit (averaging each step: no aliasing hiss). */
function toPcm16k(chunks, rate) {
  const total = chunks.reduce((n, c) => n + c.length, 0);
  const all = new Float32Array(total);
  let at = 0;
  for (const chunk of chunks) { all.set(chunk, at); at += chunk.length; }
  const step = rate / 16000;
  const out = new Int16Array(Math.floor(total / step));
  for (let i = 0; i < out.length; i++) {
    const from = Math.floor(i * step);
    const to = Math.max(from + 1, Math.min(total, Math.floor((i + 1) * step)));
    let sum = 0;
    for (let j = from; j < to; j++) sum += all[j];
    out[i] = Math.round(Math.max(-1, Math.min(1, sum / (to - from))) * 32767);
  }
  return out.buffer;
}

/* What you said, sent: returns what Abdoh heard ("" if nothing). On a call (`inCall`), the
   call says what went wrong: errors are thrown. */
async function sendVoice(pcm, { speak = S.speak, inCall = false, handsfree = false } = {}) {
  const file = !inCall && S.attached && S.attached.id ? S.attached : null;
  if (file) {
    S.attached = null;
    showAttached();
  }
  const node = bubble("you", file ? `… [sent ${file.name}]` : "…");
  node.classList.add("pending");
  const pending = { node, text: "", voice: true };
  S.pending.push(pending);
  S.final = false;
  S.live = null;
  hideQuestion();
  render();
  scrollDown(true);
  const drop = () => {
    S.pending = S.pending.filter((p) => p !== pending);
    node.remove();
    S.final = true;
    if (file && !S.attached) { // it didn't go: the file waits for the next message again
      S.attached = file;
      showAttached();
    }
    render();
  };
  let data;
  try {
    const shot = await cameraShot(); // the camera is open: what it sees goes along
    const query = [speak ? "speak=1" : "", inCall ? "call=1" : "", handsfree ? "handsfree=1" : "",
      file ? `files=${encodeURIComponent(file.id)}` : "",
      shot ? `camera=${encodeURIComponent(shot)}` : ""].filter(Boolean).join("&");
    data = await api("POST", `/api/voice${query ? `?${query}` : ""}`, pcm, { timeout: 60000 });
  } catch (error) {
    drop();
    if (inCall) throw error;
    failed(error);
    return "";
  }
  if (data.text) S.asked += 1;
  else if (S.pending.includes(pending)) {
    drop();
    if (!inCall) note("Abdoh didn't catch that. Try again, a little closer to the phone.");
  }
  return data.text || "";
}

/* ---------- a call: back and forth by voice, hands-free (stories 145, 146) ----------
   The phone button in the header starts it. Abdoh listens; when you pause, what you said is
   sent, the reply is said here, and it listens again, until you hang up.

   You can talk over Abdoh, as on a phone call (the phone's echo canceller keeps its own voice
   out of the microphone): at the first sign of you its voice drops, and when you pause, your
   computer decides (hub.hear_over): "okay", a noise or its own voice coming back, and it goes
   on; "wait", and it stops; anything else, and it stops and answers that. Fooled three times
   in a call (a noisy street), it stops listening over itself: tap the circle instead. */

const CALL_MODE_KEY = "abdoh.callMode";
const CALL = {
  frame: 2048,
  preRollMs: 350, // kept from just before you started: the first word isn't cut off
  startMs: 150, // close-mic voice above ambient room hum: you're talking
  endMs: 850, // then this long quiet: your turn is over (shorter: the answer starts sooner)
  minSpeechMs: 420, // less: a knock, cough or distant scrap, not words
  maxTurnMs: 45000,
  graceMs: 450, // after Abdoh's voice (or the microphone opening): its echo dies away
  quietEndMs: 5 * 60000, // nobody talked this long: the call ends
  minRms: 0.024, // minimum voice-band RMS (higher than ambient hum)
  snr: 3.8, // speech must stand clearly above the room floor
  overLevel: 0.055, // over Abdoh's spoken answer: louder close-mic speech required
  overSnr: 5.0,
  overMs: 380, // ... for this long: you're talking over Abdoh
  noisyFloor: 0.022, // ambient floor above this suggests switching to Tap to talk
  duck: 0.15, // Abdoh's voice while you talk over it
  fooledMax: 2, // talking over Abdoh turned out to be noise this often: turn off hands-free barge-in
};
// Turn-lock while thinking: NEVER let nearby bystanders abort your question while Abdoh thinks!
// Voice barge-in only runs while Abdoh is actually speaking; tapping the orb works anytime.
const OVER = ["speaking"];
const ANSWERING = ["sending", "thinking", "speaking", "over", "checking"]; // its answer is said
function savedCallMode() {
  try { return localStorage.getItem(CALL_MODE_KEY) === "ptt" ? "ptt" : "smart"; } catch (e) { return "smart"; }
}
const call = {
  on: false, state: "", mode: savedCallMode(), muted: false, stream: null, source: null, hp: null, lp: null, node: null, rate: 48000,
  ear: newEar(), pre: [], chunks: [], level: 0, fooled: 0, overOff: false, noisy: false,
  minimized: false, armed: 0, idle: 0, started: 0, timer: null, demo: null, lock: null, you: "", abdoh: "", hint: "",
};

/* The call's ear: how loud the room is (`floor`), and your turn so far. */
function newEar(floor = 0.006) {
  return { floor, talking: false, loudMs: 0, speechMs: 0, quietMs: 0, totalMs: 0 };
}

/* One block from the voice-band filtered microphone: "start" when you started talking,
   "end" when you've stopped, "drop" when it was only a knock or distant noise, else null. */
function earStep(ear, rms, ms, over = false) {
  const loud = over ? Math.max(CALL.overLevel, ear.floor * CALL.overSnr) : Math.max(CALL.minRms, ear.floor * CALL.snr);
  if (!ear.talking) {
    // Track room noise floor when ambient, freeze upward drift during speech onset
    const rate = rms < ear.floor ? 0.08 : rms > loud ? 0.002 : 0.025;
    ear.floor += (rms - ear.floor) * rate;
    ear.loudMs = rms > loud ? ear.loudMs + ms : over ? Math.max(0, ear.loudMs - ms / 2) : Math.max(0, ear.loudMs - ms);
    if (ear.loudMs < (over ? CALL.overMs : CALL.startMs)) return null;
    Object.assign(ear, { talking: true, speechMs: ear.loudMs, quietMs: 0, totalMs: ear.loudMs });
    return "start";
  }
  ear.totalMs += ms;
  if (rms > loud * 0.58) {
    ear.quietMs = 0;
    ear.speechMs += ms;
  } else ear.quietMs += ms;
  if (ear.quietMs < CALL.endMs && ear.totalMs < CALL.maxTurnMs) return null;
  ear.talking = false;
  ear.loudMs = 0;
  return ear.speechMs < CALL.minSpeechMs ? "drop" : "end";
}

function setCallMode(mode) {
  call.mode = mode === "ptt" ? "ptt" : "smart";
  try { localStorage.setItem(CALL_MODE_KEY, call.mode); } catch (e) { /* private mode */ }
  call.noisy = false;
  if (call.on) {
    if (call.mode === "ptt") {
      if (["listening", "hearing", "over"].includes(call.state)) {
        duck(false);
        call.chunks = [];
        call.pre = [];
        call.state = player.playing || player.queue.length ? "speaking" : "ptt-ready";
      }
    } else if (call.state === "ptt-ready" || call.state === "ptt-recording") {
      listen(200);
    }
    showCall();
  }
}

async function startCall() {
  if (call.on || opening) return;
  unlockAudio(); // a tap: replies may be heard
  silence();
  if (rec.on) stopRecording(false);
  $("#controls").hidden = true;
  $("#menu").hidden = true;
  let stream;
  opening = true;
  try {
    stream = await openMic({ forCall: true, device: kept(CALL_MIC_KEY) });
  } catch (error) {
    return failed(error);
  } finally {
    opening = false;
  }
  Object.assign(call, { on: true, muted: false, stream, started: Date.now(), ear: newEar(), fooled: 0, overOff: false, noisy: false,
    you: "", abdoh: "", hint: "" });
  S.cut = S.asked; // a reply still coming from before the call isn't said in it
  if (stream) {
    const ctx = audioContext();
    call.rate = ctx.sampleRate;
    call.source = ctx.createMediaStreamSource(stream);
    call.node = ctx.createScriptProcessor(CALL.frame, 1, 1);
    call.node.onaudioprocess = (e) => hearFrame(e.inputBuffer.getChannelData(0));
    // Voice-band filter (180 Hz – 3400 Hz) strips street rumble, wind and hiss before VAD & STT
    if (ctx.createBiquadFilter) {
      call.hp = ctx.createBiquadFilter();
      call.hp.type = "highpass";
      call.hp.frequency.value = 180;
      call.lp = ctx.createBiquadFilter();
      call.lp.type = "lowpass";
      call.lp.frequency.value = 3400;
      call.source.connect(call.hp);
      call.hp.connect(call.lp);
      call.lp.connect(call.node);
    } else {
      call.source.connect(call.node);
    }
    call.node.connect(ctx.destination); // silent: it only runs while connected
    watchMic(stream);
  }
  $("#call").hidden = false;
  dockCall(); // the screen, the board or Codoh is up: the call joins it as a bar
  call.timer = setInterval(showCall, 100);
  keepAwake(true);
  listen();
}

function watchMic(stream) {
  for (const track of stream.getTracks()) {
    track.addEventListener("ended", () => { if (call.stream === stream) endCall("The call ended: the microphone stopped."); });
  }
}

/* The call goes on with another microphone, and the phone's sound follows it. A phone has one
   microphone open at a time, so the old one is let go first; if the new one won't open, the call
   takes the phone's usual one again. */
async function changeCallMic(id) {
  if (!call.on || !call.stream) return false;
  const old = call.stream;
  call.stream = null;
  old.getTracks().forEach((track) => track.stop());
  let stream = null, ok = true;
  try {
    stream = await openMic({ forCall: true, device: id });
  } catch (error) {
    ok = false;
    try { stream = await openMic({ forCall: true }); } catch (again) { /* none at all */ }
  }
  if (!call.on) { // hung up meanwhile
    if (stream) stream.getTracks().forEach((track) => track.stop());
    return ok;
  }
  if (!stream) { endCall("The call ended: the microphone stopped."); return false; }
  const ctx = audioContext();
  if (call.source) call.source.disconnect();
  call.stream = stream;
  call.source = ctx.createMediaStreamSource(stream);
  call.source.connect(call.hp || call.node);
  stream.getAudioTracks().forEach((track) => { track.enabled = !call.muted; });
  if (ctx.state !== "running") ctx.resume().catch(() => {}); // a phone pauses it while the sound moves
  watchMic(stream);
  if (["listening", "hearing"].includes(call.state)) listen();
  if (ok) keep(CALL_MIC_KEY, id);
  return ok;
}

/* Your turn: wait for you to talk (hands-free) or wait for your tap (Public Tap-to-talk). */
function listen(grace = CALL.graceMs) {
  if (!call.on) return;
  clearTimeout(call.demo);
  if (call.mode === "ptt") {
    Object.assign(call, { state: "ptt-ready", ear: newEar(call.ear.floor), pre: [], chunks: [] });
    call.idle = Date.now();
    showCall();
    return;
  }
  Object.assign(call, { state: "listening", ear: newEar(call.ear.floor), pre: [], chunks: [] });
  call.armed = Date.now() + grace;
  call.idle = Date.now();
  if (DEMO && !call.muted) demoTalk();
  showCall();
}

/* Every block from the microphone: did you start talking (also over Abdoh), and have you
   stopped? */
function hearFrame(data) {
  if (!call.on) return;
  let sum = 0;
  for (let i = 0; i < data.length; i += 4) sum += data[i] * data[i];
  const rms = Math.sqrt(sum / Math.ceil(data.length / 4));
  call.level = call.muted ? 0 : Math.min(1, rms * 6);
  if (call.mode === "ptt") {
    if (call.state === "ptt-recording" && !call.muted) {
      call.chunks.push(new Float32Array(data));
      const ms = (call.chunks.length * data.length / call.rate) * 1000;
      if (ms >= CALL.maxTurnMs) finishPtt();
    }
    return;
  }
  const over = OVER.includes(call.state) && !call.overOff;
  if (call.muted || !(over || ["listening", "hearing", "over"].includes(call.state))) return;
  const ear = call.ear;
  if (Date.now() < call.armed) { // not yet: learn how loud the room is meanwhile
    if (call.state === "listening") ear.floor += (rms - ear.floor) * 0.2;
    return;
  }
  if (ear.floor >= CALL.noisyFloor && !call.noisy) call.noisy = true;
  const ms = (data.length / call.rate) * 1000;
  const heard = earStep(ear, rms, ms, over || call.state === "over");
  if (call.state === "listening" || over) {
    call.pre.push(new Float32Array(data));
    while (call.pre.length * ms > CALL.preRollMs) call.pre.shift();
    if (over) duck(ear.loudMs >= CALL.startMs); // the first sign of you: Abdoh's voice drops
    if (heard === "start") Object.assign(call, { state: over ? "over" : "hearing", chunks: call.pre, pre: [], hint: "" });
    if (heard === "start") showCall();
    return;
  }
  call.chunks.push(new Float32Array(data));
  if (heard === "drop") return call.state === "over" ? backToAnswer() : listen(0);
  if (heard !== "end") return;
  const extra = Math.floor(Math.max(0, ear.quietMs - 300) / ms); // most of the quiet at the end
  const chunks = call.chunks.slice(0, call.chunks.length - extra);
  if (call.state === "over") sendOver(chunks);
  else sendTurn(chunks);
}

function finishPtt() {
  if (!call.on || call.state !== "ptt-recording") return;
  const chunks = call.chunks;
  call.chunks = [];
  const ms = (chunks.length * CALL.frame / call.rate) * 1000;
  if (!DEMO && ms < 250) {
    call.hint = "Hold or speak a bit longer, then tap to send.";
    return listen(0);
  }
  sendTurn(chunks);
}

/* What you said over Abdoh's answer: your computer decides what it was (hub.hear_over), while
   Abdoh goes on quietly. Includes the open phone camera picture too! */
async function sendOver(chunks) {
  Object.assign(call, { state: "checking", chunks: [] });
  showCall();
  const cut = S.asked; // the requests being answered now
  const pcm = DEMO ? new ArrayBuffer(32000) : toPcm16k(chunks, call.rate);
  let got;
  try {
    const shot = await cameraShot();
    const query = `speak=1&over=1&handsfree=1${shot ? `&camera=${encodeURIComponent(shot)}` : ""}`;
    got = await api("POST", `/api/voice?${query}`, pcm, { timeout: 60000 });
  } catch (error) {
    if (error instanceof Unpaired) {
      endCall();
      return unpaired();
    }
    return backToAnswer();
  }
  if (!call.on || call.state !== "checking") return;
  if (got.kind === "end") return endCall("You said to stop listening, so the call ended.");
  if (got.kind !== "stop" && got.kind !== "request") {
    if (got.heard === "nothing" || got.heard === "echo") fooled();
    return backToAnswer();
  }
  S.cut = cut; // your computer stopped the answer: the rest of it isn't said
  silence();
  call.abdoh = "";
  if (got.kind === "stop") return listen(250);
  S.asked += 1; // ... and asked what you said instead
  call.you = got.text;
  call.state = "thinking";
  showCall();
  turnOver();
}

/* It wasn't you (a noise, or Abdoh's own voice): the answer goes on, at full volume. */
function backToAnswer() {
  if (!call.on) return;
  duck(false);
  Object.assign(call, { ear: newEar(call.ear.floor), pre: [], chunks: [] });
  call.state = player.playing || player.queue.length ? "speaking" : "thinking";
  showCall();
  turnOver();
}

function fooled() {
  call.fooled += 1;
  if (call.fooled >= CALL.fooledMax) {
    call.overOff = true; // a noisy place: stop auto barge-in and offer Tap to talk
    call.noisy = true;
  }
}

/* What you said goes to your computer; the reply comes as events ("say", then "done"). */
async function sendTurn(chunks) {
  clearTimeout(call.demo);
  Object.assign(call, { state: "sending", chunks: [], hint: "" });
  showCall();
  const pcm = DEMO ? new ArrayBuffer(32000) : toPcm16k(chunks, call.rate);
  let heard;
  try {
    heard = await sendVoice(pcm, { speak: true, inCall: true, handsfree: call.mode === "smart" });
  } catch (error) {
    if (error instanceof Unpaired) {
      endCall();
      return unpaired();
    }
    call.hint = error.shown ? error.message : "Couldn't send that: your computer can't be reached. Say it again?";
    return listen();
  }
  if (!call.on) { // hung up meanwhile: its reply isn't said
    S.cut = S.asked;
    if (heard) api("POST", "/api/stop").catch(() => {});
    return;
  }
  if (!heard) {
    if (call.mode === "ptt") call.hint = "Abdoh didn't catch that. Tap to try again.";
    return listen(0);
  }
  call.you = heard;
  if (call.state === "sending") {
    call.state = "thinking";
    call.abdoh = "";
  }
  showCall();
  turnOver();
}

/* A sentence of the reply starts (quietly, while you talk over it). */
function callSays(text) {
  if (!ANSWERING.includes(call.state)) return;
  if (!["over", "checking"].includes(call.state)) call.state = "speaking";
  call.abdoh = text;
  showCall();
}

/* Abdoh answered everything it was asked, and said it all: your turn again. */
function turnOver() {
  if (!call.on || !["thinking", "speaking"].includes(call.state)) return;
  if (S.answered >= S.asked && !player.playing && !player.queue.length) listen();
}

/* The circle: in Tap-to-talk mode starts/stops recording; otherwise stops Abdoh to cut in, or unmutes. */
function tapOrb() {
  if (!call.on) return;
  if (call.muted) return toggleMute();
  if (call.mode === "ptt") {
    if (call.state === "ptt-recording") return finishPtt();
    if (["thinking", "speaking", "over"].includes(call.state)) {
      S.cut = S.asked;
      silence();
      api("POST", "/api/stop").catch(() => {});
      call.abdoh = "";
    }
    call.chunks = [];
    call.hint = "";
    call.state = "ptt-recording";
    showCall();
    return;
  }
  if (!["thinking", "speaking", "over"].includes(call.state)) return;
  S.cut = S.asked;
  silence();
  api("POST", "/api/stop").catch(() => {});
  call.abdoh = "";
  if (call.state !== "over") return listen(250);
  call.state = "hearing";
  showCall();
}

function toggleMute() {
  if (!call.on) return;
  call.muted = !call.muted;
  if (call.stream) call.stream.getAudioTracks().forEach((track) => { track.enabled = !call.muted; });
  if (["listening", "hearing", "ptt-recording"].includes(call.state)) listen(0); // what you were saying is dropped
  else if (call.state === "over") backToAnswer();
  showCall();
}

function endCall(why = "") {
  if (!call.on) return;
  const busy = S.answered < S.asked || player.playing || ["sending", "checking"].includes(call.state);
  const seconds = Math.floor((Date.now() - call.started) / 1000);
  call.on = false;
  clearInterval(call.timer);
  clearTimeout(call.demo);
  if (call.node) { call.node.disconnect(); call.node.onaudioprocess = null; }
  if (call.lp) call.lp.disconnect();
  if (call.hp) call.hp.disconnect();
  if (call.source) call.source.disconnect();
  if (call.stream) call.stream.getTracks().forEach((track) => track.stop()); // the microphone is free
  call.node = call.lp = call.hp = call.source = call.stream = null;
  call.state = "";
  keepAwake(false);
  silence();
  S.cut = S.asked;
  if (busy) api("POST", "/api/stop").catch(() => {});
  call.minimized = false;
  $("#speaker-sheet").hidden = true;
  $("#call").hidden = true;
  dockCall();
  note(why || `Call with Abdoh · ${clock(seconds)}`);
  render();
  scrollDown(true);
}

/* The screen stays on during a call where the phone allows it (a locked phone ends the call). */
async function keepAwake(on) {
  try {
    if (!on) {
      if (call.lock) call.lock.release();
      call.lock = null;
    } else if (!call.lock && "wakeLock" in navigator) call.lock = await navigator.wakeLock.request("screen");
  } catch (error) {
    call.lock = null; // not on this phone: it may dim
  }
}

const CALL_STATE = { listening: "Listening…", hearing: "Listening…", sending: "Thinking…", speaking: "Answering",
  over: "Listening…", checking: "One moment…", muted: "Muted", "ptt-ready": "Tap to talk", "ptt-recording": "Listening…" };
const CALL_HINT = { listening: "Talk whenever you like", hearing: "Pause when you're done", over: "Pause when you're done",
  thinking: "Tap the circle to cancel", speaking: "Talk or tap the circle to cut in", muted: "Abdoh can't hear you",
  "ptt-ready": "Public mode: ignores people around you", "ptt-recording": "Tap the circle again to send" };
const NOISY_HINT = "Noisy place: tap the circle to cut in";

function showCall() {
  if (!call.on) return;
  const now = Date.now();
  if ((call.state === "listening" || call.state === "ptt-ready") && now - call.idle > CALL.quietEndMs) return endCall("The call ended after five quiet minutes.");
  const state = call.muted && ["listening", "hearing", "ptt-ready", "ptt-recording"].includes(call.state) ? "muted" : call.state;
  $("#call").dataset.state = state;
  $("#call-time").textContent = clock(Math.floor((now - call.started) / 1000));
  let level = 0;
  if (state === "hearing" || state === "over" || state === "ptt-recording") level = DEMO ? 0.45 + 0.35 * Math.sin(now / 140) : call.level;
  else if (state === "listening") level = DEMO ? 0.04 : call.level;
  $("#orb").style.setProperty("--level", level.toFixed(3));
  const offline = S.online === false;
  const thinking = S.activity ? `${S.activity}…`.replace(/\.+…$/, "…") : "Thinking…";
  $("#call-state").textContent = offline ? "Can't reach your computer" : state === "thinking" ? thinking : CALL_STATE[state] || "";
  const hint = call.overOff && state === "speaking" ? NOISY_HINT : CALL_HINT[state];
  $("#call-hint").textContent = offline ? "Trying again…" : call.hint || hint || "";
  $("#call-noisy-switch").hidden = !(call.mode === "smart" && call.noisy);
  $("#call-mode-smart").setAttribute("aria-pressed", call.mode === "smart" ? "true" : "false");
  $("#call-mode-ptt").setAttribute("aria-pressed", call.mode === "ptt" ? "true" : "false");
  $("#call-you").textContent = call.you ? `“${call.you}”` : "";
  $("#call-abdoh").textContent = call.abdoh;
  $("#call-bar-state").textContent = camera.on ? `${$("#call-state").textContent} · Camera` : $("#call-state").textContent;
  $("#call-bar-time").textContent = `On a call · ${$("#call-time").textContent}`;
  $("#call-bar-mute").setAttribute("aria-pressed", call.muted ? "true" : "false");
  $("#call-bar").dataset.state = state;
  $("#call-mute").setAttribute("aria-pressed", call.muted ? "true" : "false");
  $("#call-mute-label").textContent = call.muted ? "Unmute" : "Mute";
  $("#orb").setAttribute("aria-label", call.muted ? "Unmute" : state === "ptt-recording" ? "Send" : state === "ptt-ready" ? "Tap to talk" : ["thinking", "speaking"].includes(state) ? "Talk now" : "Abdoh is listening");
}

/* The demo has no microphone: "you" talk a moment after Abdoh starts listening. */
function demoTalk() {
  call.demo = setTimeout(() => {
    if (call.state !== "listening" || call.muted) return;
    call.state = "hearing";
    call.demo = setTimeout(() => { if (call.state === "hearing") sendTurn([]); }, 2200);
  }, 1800);
}

/* ---------- the page's controls ---------- */

function setupComposer() {
  const text = $("#text");
  const grow = () => {
    text.style.height = "auto";
    text.style.height = `${Math.min(text.scrollHeight, 140)}px`;
    text.style.overflowY = text.scrollHeight > 140 ? "auto" : "hidden";
    render();
  };
  text.addEventListener("input", grow);
  text.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      $("#form").requestSubmit();
    }
  });
  $("#form").addEventListener("submit", (e) => {
    e.preventDefault();
    unlockAudio(); // a tap: the reply may be heard
    const value = text.value;
    text.value = "";
    grow();
    send(value);
  });
  $("#stop").addEventListener("click", stop);
  $("#mic").addEventListener("click", startRecording);
  $("#rec-send").addEventListener("click", () => stopRecording(true));
  $("#cancel").addEventListener("click", () => stopRecording(false));
  $("#attach").addEventListener("click", pickFile);
  $("#attach-input").addEventListener("change", (e) => attach(e.target.files && e.target.files[0]));
  $("#attached-remove").addEventListener("click", dropAttached);
  $("#call-button").addEventListener("click", startCall);
  $("#orb").addEventListener("click", tapOrb);
  $("#call-mute").addEventListener("click", toggleMute);
  $("#hang-up").addEventListener("click", () => endCall());
  $("#call-mode-smart").addEventListener("click", () => setCallMode("smart"));
  $("#call-mode-ptt").addEventListener("click", () => setCallMode("ptt"));
  $("#call-noisy-switch").addEventListener("click", () => setCallMode("ptt"));
  for (const button of document.querySelectorAll("[data-away]")) button.addEventListener("click", () => control("away", button.dataset.away));
  $("#away-back").addEventListener("click", () => control("away", "back"));
  for (const button of document.querySelectorAll("[data-answer]")) {
    button.addEventListener("click", () => send(button.dataset.answer === "yes" ? "Yes" : "No", { withFile: false }));
  }
}

/* ---------- quick controls: music, volume, modes, locking ---------- */

const MEDIA_DONE = { play_pause: "Play or pause", next: "Next", previous: "Previous", volume_up: "Louder",
  volume_down: "Quieter", mute: "Mute" };

function toast(text) {
  const box = $("#toast");
  box.textContent = text;
  box.hidden = false;
  clearTimeout(box.timer);
  box.timer = setTimeout(() => { box.hidden = true; }, 1600);
}

async function control(kind, value = "") {
  try {
    await api("POST", "/api/control", { kind, value, speak: S.speak });
    return true;
  } catch (error) {
    $("#controls").hidden = true;
    failed(error);
    return false;
  }
}

/* "Work mode, when VS Code opens", with a switch (set up on the computer, or by asking). */
function startRow(start) {
  const on = el("input", { type: "checkbox", class: "switch", "aria-label": `${start.name} ${start.text}` });
  on.checked = start.on;
  on.addEventListener("change", async () => {
    if (!await control(on.checked ? "start_on" : "start_off", start.id)) on.checked = !on.checked;
  });
  return el("label", { class: "alarm-row" }, el("span", { class: "alarm-about" }, el("b", {}, start.name), el("small", {}, start.text)), on);
}

async function openControls() {
  const sheet = $("#controls");
  Arrange.stop();
  sheet.hidden = false;
  const box = $("#modes");
  box.replaceChildren(el("span", { class: "muted" }, "…"));
  let data = { modes: [], mode: "", alarms: [] };
  try { data = await api("GET", "/api/controls"); } catch (error) { if (error instanceof Unpaired) return unpaired(); }
  $("#modes-group").hidden = !(data.modes || []).length;
  fold("modes", (data.modes || []).length, 8);
  $("#alarms").replaceChildren(...(data.alarms || []).map(alarmRow));
  $("#alarms-group").hidden = !(data.alarms || []).length;
  fold("alarms", (data.alarms || []).length, 4);
  $("#starts").replaceChildren(...(data.starts || []).map(startRow));
  $("#starts-group").hidden = !(data.starts || []).length;
  fold("starts", (data.starts || []).length, 4);
  Find.clear("controls");
  searchControls();
  loadLamps(); // they answer over the network: shown when they have
  loadCommands();
  const pick = (name) => async () => {
    if (await control("mode", name)) {
      sheet.hidden = true;
      toast(name ? `${name} mode` : "Back to normal");
    }
  };
  box.replaceChildren(
    el("button", { class: `chip${data.mode ? "" : " on"}`, onclick: pick("") }, "Normal"),
    ...(data.modes || []).map((name) => el("button", { class: `chip${name === data.mode ? " on" : ""}`, onclick: pick(name) }, name)));
}

/* The controls in your order, on this phone only (a phone is used differently from the computer).
   Modes, commands and lamps come in the order you chose on the computer. */
const CONTROLS = [["music", "Music"], ["volume", "Volume"], ["modes", "Modes"], ["commands", "Your commands"], ["lamps", "Lamps"],
  ["alarms", "Timers and reminders"], ["starts", "Starts by itself"], ["wakeup", "Wake-up calls"], ["clipboard", "Clipboard"], ["screen", "See the screen"], ["lock", "Lock the computer"]];

function setupLayout() {
  const key = "abdoh.layout";
  let places = {};
  try { places = JSON.parse(localStorage.getItem(key)) || {}; } catch (error) { /* private mode, or damaged */ }
  Arrange.setup({ view: { places }, save: async (place, value) => {
    places = { ...places, [place]: value || undefined };
    try { localStorage.setItem(key, JSON.stringify(places)); } catch (error) { /* private mode */ }
  } });
  arrangeControls();
  const button = $("#controls-customize");
  button.innerHTML = Arrange.icon("arrange");
  button.addEventListener("click", () => {
    if (Arrange.active()) return Arrange.stop();
    $("#controls .sheet").scrollTop = 0;
    Arrange.start({
      title: "Your controls", host: $("#controls-parts"), changed: arrangeControls, done: arrangeControls,
      lists: [{ place: "controls", hide: true, items: CONTROLS.map(([name, label]) => ({ name, label })) }],
    });
  });
}

function arrangeControls() {
  const away = Arrange.hidden("controls");
  for (const name of Arrange.arranged(Arrange.value("controls").order, CONTROLS.map(([n]) => n))) {
    const part = $(`#controls-parts > [data-part="${name}"]`);
    $("#controls-parts").append(part);
    part.toggleAttribute("data-away", away.has(name));
  }
}

function setupControls() {
  const sheet = $("#controls");
  setupLayout();
  $("#controls-button").addEventListener("click", openControls);
  $("#controls-close").addEventListener("click", () => { sheet.hidden = true; });
  sheet.addEventListener("click", (e) => { if (e.target === sheet) sheet.hidden = true; });
  for (const key of document.querySelectorAll("[data-media]")) {
    key.addEventListener("click", async () => {
      if (await control("media", key.dataset.media)) toast(MEDIA_DONE[key.dataset.media]);
    });
  }
  $("#see-screen").addEventListener("click", () => openLive("follow"));
  $("#viewer-live").addEventListener("click", () => openLive("follow"));
  $("#live-close").addEventListener("click", closeLive);
  $("#live-shot").addEventListener("click", livePicture);
  $("#live-stage").addEventListener("click", () => { if (!remote.on) $("#live").classList.toggle("bare"); });
  $("#call-bar-back").addEventListener("click", backToCall);
  $("#call-bar-mute").addEventListener("click", () => toggleMute());
  $("#call-bar-end").addEventListener("click", () => endCall());
  $("#board-close").addEventListener("click", closeBoard);
  $("#board-pdf").addEventListener("click", boardPdf);
  bindMessages();
  $("#clipboard").addEventListener("click", openClipboard);
  $("#open-find").addEventListener("click", () => { $("#menu").hidden = true; findInChat(); });
  setupFolds();
  $("#clip-copy").addEventListener("click", copyHere);
  $("#clip-send").addEventListener("click", sendClipboard);
  $("#clip-close").addEventListener("click", () => { $("#clip").hidden = true; });
  $("#clip").addEventListener("click", (e) => { if (e.target.id === "clip") $("#clip").hidden = true; });
  $("#viewer-close").addEventListener("click", closeViewer);
  $("#alarm-stop").addEventListener("click", stopAlarm);
  $("#incoming-answer").addEventListener("click", answerIncoming);
  $("#incoming-decline").addEventListener("click", () => endIncoming("declined"));
  $("#incoming-up").addEventListener("click", () => wakeAnswer("up"));
  $("#incoming-snooze").addEventListener("click", () => wakeAnswer("snooze"));
  $("#wakeup").addEventListener("click", openWakeUps);
  $("#wakeups-close").addEventListener("click", () => { $("#wakeups").hidden = true; });
  $("#wakeups").addEventListener("click", (e) => { if (e.target.id === "wakeups") $("#wakeups").hidden = true; });
  $("#viewer").addEventListener("click", (e) => { if (e.target.id === "viewer") closeViewer(); });
  $("#lock").addEventListener("click", async () => {
    if (!confirm("Lock your computer now?")) return;
    if (await control("lock")) { sheet.hidden = true; toast("Locked"); }
  });
}

function setupMenu() {
  const menu = $("#menu");
  const speak = $("#speak");
  speak.checked = S.speak;
  speak.addEventListener("change", () => {
    S.speak = speak.checked;
    localStorage.setItem(SPEAK, S.speak ? "1" : "0");
  });
  $("#menu-button").addEventListener("click", () => { menu.hidden = false; showPush(); showPlace(); });
  $("#notify").addEventListener("change", switchPush);
  $("#locate").addEventListener("change", switchPlace);
  $("#open-settings").addEventListener("click", openSettings);
  $("#open-pages").addEventListener("click", YourPages.show);
  $("#pages-close").addEventListener("click", YourPages.hide);
  $("#open-camera").addEventListener("click", openCamera);
  $("#call-camera").addEventListener("click", openCamera);
  $("#call-min").addEventListener("click", () => { call.minimized = true; dockCall(); });
  $("#call-speaker").addEventListener("click", openSpeakers);
  $("#speaker-close").addEventListener("click", () => { $("#speaker-sheet").hidden = true; });
  $("#speaker-sheet").addEventListener("click", (e) => { if (e.target.id === "speaker-sheet") e.target.hidden = true; });
  $("#camera-close").addEventListener("click", closeCamera);
  $("#camera-flip").addEventListener("click", flipCamera);
  $("#camera-keep").addEventListener("click", keepPhoto);
  $("#open-siri").addEventListener("click", () => openSiri("ask"));
  $("#open-share").addEventListener("click", () => openSiri("share"));
  $("#open-look").addEventListener("click", () => openSiri("look"));
  $("#siri-close").addEventListener("click", closeSiri);
  $("#settings-close").addEventListener("click", closeSettings);
  $("#menu-close").addEventListener("click", () => { menu.hidden = true; });
  menu.addEventListener("click", (e) => { if (e.target === menu) menu.hidden = true; });
  $("#unpair").addEventListener("click", async () => {
    if (!confirm("Unpair this phone? To use Abdoh here again, you'll pair it again from your computer.")) return;
    menu.hidden = true;
    try { await api("POST", "/api/forget"); } catch (error) { /* unpaired anyway */ }
    unpaired("This phone is unpaired.");
  });
}

/* The page fills what's visible, also with the keyboard open (iPhone). */
function fitToScreen() {
  const view = window.visualViewport;
  const fit = () => {
    const app = $("#app");
    app.style.setProperty("--app-height", `${view ? view.height : window.innerHeight}px`);
    app.style.top = view ? `${view.offsetTop}px` : "0px";
    document.documentElement.style.setProperty("--view-height", app.style.getPropertyValue("--app-height")); // a page that's open
    document.documentElement.style.setProperty("--view-top", app.style.top);
  };
  fit();
  if (view) {
    view.addEventListener("resize", fit);
    view.addEventListener("scroll", fit);
  } else window.addEventListener("resize", fit);
}

document.addEventListener("visibilitychange", () => {
  if (document.hidden && call.on) endCall("The call ended when Abdoh went to the background.");
  if (document.hidden && remote.on) controlOff(); // the computer's mouse isn't left to a phone in a pocket
  if (document.hidden && camera.on) closeCamera(); // the camera stops in the background
  tellPresence();
  if (document.hidden) S.away = Date.now();
  else if (S.asking && S.away && Date.now() - S.away > AWAY_MS && !DEMO) { S.again = true; S.asking.abort(); }
  if (!document.hidden && S.wake) S.wake(); // back in the app: try again now
  if (!document.hidden && S.boot) refreshPush();
  if (!document.hidden) sendPlace(true);
});

/* Swipe down from the top header (or body at scrollTop === 0) to close a sheet or dialog. */
function enableSwipeClose(panel, handle, scrollEl, onClose) {
  if (!panel || !handle) return;
  let startY = 0;
  let startX = 0;
  let startT = 0;
  let dy = 0;
  let active = false;
  let fromHandle = false;
  const reset = () => {
    panel.classList.remove("dragging");
    panel.style.transform = "";
    active = false;
    dy = 0;
  };
  const onStart = (e) => {
    const pt = e.touches ? e.touches[0] : e;
    if (e.target && e.target.closest("button, input, select, textarea, a")) return;
    fromHandle = handle.contains(e.target);
    if (!fromHandle && scrollEl && scrollEl.scrollTop > 2) return;
    startY = pt.clientY;
    startX = pt.clientX;
    startT = Date.now();
    dy = 0;
    active = true;
  };
  const onMove = (e) => {
    if (!active) return;
    const pt = e.touches ? e.touches[0] : e;
    const deltaY = pt.clientY - startY;
    const deltaX = pt.clientX - startX;
    if (dy === 0 && (deltaY <= 4 || Math.abs(deltaX) > Math.abs(deltaY))) {
      if (Math.abs(deltaX) > 10 || deltaY < -4) active = false;
      return;
    }
    if (!fromHandle && scrollEl && scrollEl.scrollTop > 2) { active = false; return; }
    dy = Math.max(0, deltaY);
    panel.classList.add("dragging");
    panel.style.transform = `translateY(${dy}px)`;
    if (e.cancelable) e.preventDefault();
  };
  const onEnd = () => {
    if (!active) return;
    const elapsed = Math.max(1, Date.now() - startT);
    const fast = dy > 35 && dy / elapsed > 0.55;
    const shouldClose = dy > 85 || fast;
    reset();
    if (shouldClose) onClose();
  };
  panel.addEventListener("touchstart", onStart, { passive: true });
  panel.addEventListener("touchmove", onMove, { passive: false });
  panel.addEventListener("touchend", onEnd, { passive: true });
  panel.addEventListener("touchcancel", reset, { passive: true });
  handle.addEventListener("pointerdown", (e) => { if (e.pointerType !== "touch") onStart(e); });
  window.addEventListener("pointermove", (e) => { if (active && e.pointerType !== "touch") onMove(e); });
  window.addEventListener("pointerup", (e) => { if (active && e.pointerType !== "touch") onEnd(); });
}

function setupSwipeDismiss() {
  enableSwipeClose($("#menu .sheet"), $("#menu .sheet-head"), $("#menu .sheet"), () => { $("#menu").hidden = true; });
  enableSwipeClose($("#controls .sheet"), $("#controls .sheet-head"), $("#controls .sheet"), () => { $("#controls").hidden = true; });
  enableSwipeClose($("#message .sheet"), $("#message .sheet-head"), $("#message .sheet"), shutMessage);
  enableSwipeClose($("#clip .sheet"), $("#clip .sheet-head"), $("#clip .sheet"), () => { $("#clip").hidden = true; });
  enableSwipeClose($("#settings-view"), $("#settings-head"), $("#settings-body"), closeSettings);
  enableSwipeClose($("#pages-view"), $("#pages-head"), $("#pages-body"), YourPages.hide);
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (!$("#menu").hidden) $("#menu").hidden = true;
    else if (!$("#controls").hidden) $("#controls").hidden = true;
    else if (!$("#clip").hidden) $("#clip").hidden = true;
    else if (prefs.open) closeSettings();
  });
}

setupComposer();
setupControls();
setupRemote();
setupMenu();
setupSwipeDismiss();
start();
