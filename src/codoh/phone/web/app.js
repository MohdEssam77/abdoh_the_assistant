/* Standalone Codoh Phone PWA shell: pairing, Bearer auth, connection indicator, push toggle,
   long-poll events (/api/events), mic PCM capture helpers, and booting straight into Codoh. */
"use strict";

for (const proto of [Element.prototype, DocumentFragment.prototype]) {
  for (const name of ["append", "prepend", "replaceChildren", "before", "after", "replaceWith"]) {
    const original = proto[name];
    if (typeof original !== "function") continue;
    proto[name] = function (...nodes) {
      return original.apply(this, nodes.filter((n) => n != null && n !== false));
    };
  }
}

const KEY = "codoh.phone.key";
const THEME = "codoh.phone.theme";
const params = new URLSearchParams(location.search);
const DEMO = params.has("demo");
const WAIT_MS = 35000;
const RETRY_MS = [1000, 2000, 4000, 8000];
const SHARE_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 15V3M7 8l5-5 5 5"/><path d="M5 12v7a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-7"/></svg>';
const NO_MIC = { shown: true, message: "The microphone can't be used here. Open Codoh from your Home Screen (or over https)." };

const S = {
  key: null,
  me: "",
  boot: "",
  seq: 0,
  online: null,
  polling: false,
  retry: 0,
  wake: null,
  again: false, // ask again at once
  asking: null, // the request that waits for what's new, and when the app went to the background
  away: 0,
  heard: 0, // when the computer last answered anything
  looking: false,
};
const AWAY_MS = 3000;
/* A phone's connection can die without a word (from Wi-Fi to mobile, a dead spot, a short sleep):
   what it waits for then never comes. While the app is looked at and nothing came for a while, it
   looks for itself; no answer to that soon means the connection is gone, and all is asked anew. */
const QUIET_MS = 5000, LOOK_MS = 4000;

const notes = { key: "", on: false, busy: false };
const audioState = { ctx: null };

const $ = (selector) => document.querySelector(selector);

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attrs)) {
    if (value === null || value === undefined || value === false) continue;
    if (name === "html") node.innerHTML = value;
    else if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else node.setAttribute(name, value === true ? "" : value);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

class Unpaired extends Error {}

function toast(text) {
  const box = $("#toast");
  if (!box) return;
  box.textContent = text;
  box.hidden = false;
  clearTimeout(box.timer);
  box.timer = setTimeout(() => { box.hidden = true; }, 2000);
}

function online(ok) {
  S.online = Boolean(ok);
  const banner = $("#offline");
  if (banner) banner.hidden = Boolean(ok);
  const dot = $("#pc-conn-dot");
  if (dot) dot.className = `dot ${ok ? "on" : "off"}`;
  const lbl = $("#pc-conn-text");
  if (lbl) lbl.textContent = ok ? "Connected to your computer" : "Offline — trying again…";
}

/* `raw`: the answer as a Blob (a file), not as data. `abort`: to end it from outside. */
async function api(method, path, body, { timeout = 20000, keepalive = false, raw = false, abort = new AbortController() } = {}) {
  if (DEMO) return window.CodohDemo.api(method, path, body);
  const headers = {};
  if (S.key) headers.Authorization = `Bearer ${S.key}`;
  let payload;
  if (body instanceof Blob || body instanceof ArrayBuffer) payload = body;
  else if (body !== undefined) {
    payload = JSON.stringify(body);
    headers["Content-Type"] = "application/json";
  }
  const timer = setTimeout(() => abort.abort(), timeout);
  if (path.startsWith("/api/events")) S.asking = abort;
  let response, blob;
  try {
    response = await fetch(path, { method, headers, body: payload, cache: "no-store", signal: abort.signal, keepalive });
    if (raw && response.ok) blob = await response.blob();
  } finally {
    clearTimeout(timer);
    if (S.asking === abort) S.asking = null;
  }
  S.heard = Date.now();
  if (response.status === 401 && path !== "/api/pair") throw new Unpaired();
  const data = blob || await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(data.error || `Your computer answered ${response.status}.`);
    error.shown = true;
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

/* ---------- microphone capture (16 kHz mono int16 PCM for /api/voice) ---------- */

function audioContext() {
  if (!audioState.ctx) {
    const Context = window.AudioContext || window.webkitAudioContext;
    if (Context) audioState.ctx = new Context();
  }
  if (audioState.ctx && audioState.ctx.state === "suspended") audioState.ctx.resume();
  return audioState.ctx;
}

async function openMic() {
  if (DEMO) return null;
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) throw NO_MIC;
  try {
    return await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
  } catch (error) {
    throw {
      shown: true,
      message: error && error.name === "NotAllowedError"
        ? "Codoh may not use the microphone. Allow microphone access in your browser settings, then try again."
        : "The microphone isn't available right now.",
    };
  }
}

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

/* ---------- pairing & theme ---------- */

function pairCode() { return new URLSearchParams(location.hash.slice(1)).get("pair") || ""; }
function forgetCode() { history.replaceState(null, "", location.pathname + location.search); }
function standalone() { return navigator.standalone === true || matchMedia("(display-mode: standalone)").matches; }
function iPhone() { return /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1); }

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

const OWN_THEME = "codoh.phone.ownTheme";  // a theme just for this phone ("": the computer's)
const TEXT_SIZE = "codoh.phone.textSize";
const kept = (key) => { try { return localStorage.getItem(key) || ""; } catch (error) { return ""; } };
const keep = (key, value) => { try { localStorage.setItem(key, value); } catch (error) { /* private mode */ } };

function applyPhoneTheme(theme) {
  const asked = params.get("theme"); // a link's theme stays (the screenshots)
  if (theme !== undefined) S.theme = theme;  // the computer's
  const own = kept(OWN_THEME);
  const mine = own && window.CodohThemes.find(own) ? own : "";
  const id = window.CodohThemes.apply(asked || mine || S.theme || "system");
  if (!asked && S.theme) keep(THEME, S.theme);  // the computer's, for the next start
  for (const meta of document.querySelectorAll('meta[name="theme-color"]')) meta.setAttribute("content", window.CodohThemes.frame(window.CodohThemes.current(id)));
}

function screen(title, ...body) {
  $("#app").hidden = true;
  $("#screen").hidden = false;
  $("#screen-title").textContent = title;
  $("#screen-body").replaceChildren(...body.flat().filter(Boolean));
}

function pairScreen(error = "") {
  const input = el("input", {
    class: "code-input",
    placeholder: "K7MX-2Q9P",
    autocapitalize: "characters",
    autocomplete: "off",
    autocorrect: "off",
    spellcheck: "false",
    maxlength: 12,
    "aria-label": "Pairing code",
  });
  const button = el("button", { class: "wide", type: "button" }, "Pair");
  const go = () => {
    const code = input.value.trim();
    if (!code) return input.focus();
    button.disabled = true;
    button.textContent = "Pairing…";
    pair(code);
  };
  button.addEventListener("click", go);
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") go(); });
  screen(
    "Pair with Codoh",
    el("p", {}, "On your computer, open Codoh, then Settings → Phone App → Pair phone. Scan the QR code or type the pairing code:"),
    input,
    error ? el("p", { class: "error", role: "alert" }, error) : null,
    button
  );
}

function installScreen(code) {
  screen(
    "Add Codoh to your Home Screen",
    el("p", {}, "Then it opens like an app with its own icon, notifications, and pairing."),
    el("ol", { class: "steps" },
      el("li", {}, el("span", { class: "n" }, "1"), el("span", { html: `Tap ${SHARE_ICON} <b>Share</b> in Safari.` })),
      el("li", {}, el("span", { class: "n" }, "2"), el("span", { html: "Tap <b>Add to Home Screen</b>, then <b>Add</b>." })),
      el("li", {}, el("span", { class: "n" }, "3"), el("span", { html: "Open <b>Codoh</b> from your Home Screen." }))
    ),
    el("button", { class: "link", type: "button", onclick: () => pair(code) }, "Use it in Safari instead")
  );
}

async function pair(code) {
  try {
    const data = await api("POST", "/api/pair", { code, name: deviceName() });
    S.key = data.key;
    if (!DEMO) localStorage.setItem(KEY, data.key);
    forgetCode();
    openApp();
  } catch (error) {
    pairScreen(error.shown ? error.message : "Can't reach Codoh on your computer. Check Tailscale and try again.");
  }
}

function unpaired(message = "This phone isn't paired any more. Pair it again to use Codoh.") {
  S.key = null;
  S.polling = false;
  S.turn = (S.turn || 0) + 1;  // what it still waits for counts no more, also when it pairs again
  if (S.asking) S.asking.abort();
  if (S.wake) S.wake();
  if (!DEMO) localStorage.removeItem(KEY);
  $("#menu").hidden = true;
  if (window.PhoneCodoh) window.PhoneCodoh.forget();
  pairScreen(message);
}

/* ---------- Web Push notifications ---------- */

function keyBytes(b64) {
  const padded = b64 + "=".repeat((4 - (b64.length % 4)) % 4);
  const raw = atob(padded.replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

function sameKey(subscription, expectedB64) {
  try {
    const cur = subscription.options && subscription.options.applicationServerKey;
    if (!cur || !expectedB64) return true;
    const a = new Uint8Array(cur);
    const b = keyBytes(expectedB64);
    if (a.length !== b.length) return false;
    for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return false;
    return true;
  } catch (e) {
    return true;
  }
}

function pushProblem() {
  if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
    return iPhone() && !standalone() ? "Add Codoh to your Home Screen to enable iPhone notifications."
      : "This browser doesn't support web push notifications.";
  }
  if (location.protocol !== "https:") return "Notifications require HTTPS (Tailscale Share).";
  if (iPhone() && !standalone()) return "Add Codoh to your Home Screen to enable iPhone notifications.";
  if (Notification.permission === "denied") {
    return iPhone() ? "Notifications are off for Codoh. Allow them in the iPhone's Settings → Notifications → Codoh, then turn this on again."
      : "Notifications are blocked for Codoh: allow them in the browser's settings for this site.";
  }
  return "";
}

/* The service worker, once it's running, or null after a few seconds. Waiting for it with no
   end left the switch on with nothing saved (the switch then showed off at the next open). */
function pushWorker() {
  if (!("serviceWorker" in navigator)) return Promise.resolve(null);
  return Promise.race([navigator.serviceWorker.ready, new Promise((r) => setTimeout(() => r(null), 4000))]);
}

function showPush(problem = "") {
  const toggle = $("#notify");
  const note = $("#notify-note");
  if (!toggle || !note) return;
  if (!problem && !notes.on && !DEMO) problem = pushProblem();  // why it can't be on, said at once
  toggle.checked = notes.on;
  toggle.disabled = Boolean(notes.busy);
  note.textContent = problem || (notes.on ? "On: approvals, questions and finished work come here when the app is closed."
    : "Get notified when Codoh needs approval, asks a question, or finishes.");
  const row = $("#notify-row");
  if (row) row.classList.toggle("problem", Boolean(problem));
}

/* On every open: is it on, here and on the computer? The subscription goes again. */
async function refreshPush() {
  let data;
  try { data = await api("GET", "/api/push"); } catch (error) { return showPush(); }
  notes.key = data.key || "";
  notes.on = Boolean(data.on);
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
      } else if (worker && notes.on) { // the computer has one this phone dropped
        await api("POST", "/api/push", { off: true });
        notes.on = false;
      }
    } catch (error) { /* tried again next time */ }
  }
  showPush();
}

/* The switch (a tap: the phone asks to allow them right here). */
async function togglePush(want) {
  const problem = want && !DEMO ? pushProblem() : "";
  if (problem) { notes.on = false; return showPush(problem); }
  notes.busy = true;
  showPush();
  try {
    if (DEMO) {
      await api("POST", "/api/push", want ? { subscription: {} } : { off: true });
      notes.on = want;
    } else if (want) {
      const allowed = await Notification.requestPermission(); // first, while it's still the tap
      if (allowed !== "granted") throw { shown: true, message: pushProblem() || "Notifications weren't allowed. Tap the switch again to allow them." };
      if (!notes.key) notes.key = (await api("GET", "/api/push")).key || "";
      if (!notes.key) throw { shown: true, message: "The computer didn't send its notification key. Try again in a moment." };
      const worker = await pushWorker();
      if (!worker) throw { shown: true, message: "Notifications can't start here: close Codoh and open it again from the Home Screen." };
      const old = await worker.pushManager.getSubscription();
      if (old && !sameKey(old, notes.key)) await old.unsubscribe();
      const subscription = (old && sameKey(old, notes.key) ? old : null)
        || await worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(notes.key) });
      const saved = await api("POST", "/api/push", { subscription: subscription.toJSON() });
      if (!saved || saved.on !== true) throw { shown: true, message: "The computer didn't keep the notifications. Try again." };
      notes.on = true;
    } else {
      const worker = await pushWorker();
      const subscription = worker && await worker.pushManager.getSubscription();
      if (subscription) await subscription.unsubscribe();
      await api("POST", "/api/push", { off: true });
      notes.on = false;
    }
    toast(notes.on ? "Notifications are on" : "Notifications are off");
  } catch (error) {
    notes.busy = false;
    if (error instanceof Unpaired) return unpaired();
    notes.on = want ? false : notes.on;
    return showPush(error.shown ? error.message : (error && error.message) || "Notifications couldn't be changed right now. Try again.");
  }
  notes.busy = false;
  showPush();
}

/* ---------- presence & long-poll event loop ---------- */

function tellPresence() {
  if (!S.key || DEMO) return;
  api("POST", "/api/presence", { visible: !document.hidden }, { timeout: 5000, keepalive: true }).catch(() => {});
}

async function loadState() {
  const state = await api("GET", "/api/state");
  S.boot = state.boot || "";
  S.seq = state.seq || 0;
  S.me = state.phone_id || "";
  if (Array.isArray(state.themes)) window.CodohThemes.register(state.themes);
  if (state.page) S.page = state.page;
  if (state.theme) applyPhoneTheme(state.theme);
  online(true);
}

/* Everything that waits for the computer is asked again, at once. */
function askAnew() {
  if (DEMO || !S.key) return;
  if (S.asking) { S.again = true; S.asking.abort(); }
  if (S.wake) S.wake();
  if (window.PhoneCodoh) window.PhoneCodoh.again();
}

let beat = Date.now();
function keepUp() {
  const slept = Date.now() - beat > AWAY_MS;  // a phone doesn't always say it's back
  beat = Date.now();
  if (DEMO || document.hidden || !S.key || !S.boot) return;
  if (slept) { askAnew(); return; }
  if (S.looking || Date.now() - S.heard < QUIET_MS || !window.PhoneCodoh) return;
  S.looking = true;
  window.PhoneCodoh.look(LOOK_MS).catch((error) => { if (!(error instanceof Unpaired) && !error.shown) askAnew(); })
    .finally(() => { S.looking = false; S.heard = Date.now(); });
}
setInterval(keepUp, 1000);
window.addEventListener("online", askAnew);
window.addEventListener("pageshow", (e) => { if (e.persisted) askAnew(); });

async function poll() {
  if (S.polling) return;
  S.polling = true;
  const turn = S.turn = (S.turn || 0) + 1;
  while (turn === S.turn && S.key) {
    try {
      const hidden = document.hidden ? "1" : "0";
      const data = await api("GET", `/api/events?after=${S.seq}&hidden=${hidden}`, undefined, { timeout: WAIT_MS });
      if (turn !== S.turn) return;
      S.retry = 0;
      if (S.online !== true) online(true);
      if (data.reset || (S.boot && data.boot && data.boot !== S.boot)) {
        if (data.boot !== S.boot && !DEMO) window.KeptPage.check();  // Codoh started again: maybe a newer one
        await loadState();
        continue;
      }
      S.seq = data.seq || S.seq;
      for (const ev of data.events || []) {
        if (ev.type === "setting" && ev.key === "theme" && ev.value) applyPhoneTheme(ev.value);
        if (ev.type === "setting" && ev.key === "page") { S.page = ev.value; if (window.CodohFold) window.CodohFold.look(); }
        if (ev.type === "themes") { // the user's own themes changed: one may be worn now
          window.CodohThemes.register(ev.themes);
          applyPhoneTheme(S.theme || "system");
        }
        if (ev.type === "codoh" && window.PhoneCodoh) window.PhoneCodoh.event(ev);
      }
    } catch (error) {
      if (turn !== S.turn) return;  // the pairing before this one
      if (error instanceof Unpaired) return unpaired();
      if (S.again) { S.again = false; continue; }  // back in the app: asked again at once
      online(false);
      const delay = RETRY_MS[Math.min(S.retry++, RETRY_MS.length - 1)];
      await new Promise((resolve) => {
        S.wake = resolve;
        setTimeout(resolve, delay);
      });
    }
  }
}

/* ---------- menu & viewport ---------- */

function openPhoneMenu() {
  $("#menu").hidden = false;
  showPush();
  showThemePicks();
  showTextSize();
  showUsage(true);
}

/* How much of each plan is used (story 293): the cards of the computer's Usage panel. */
let usageTries = 0;
async function showUsage(refresh = false) {
  const host = $("#usage-list");
  if (!host) return;
  if (refresh) usageTries = 0;
  let data;
  try { data = await api("GET", `/api/codoh/usage${refresh ? "?refresh=1" : ""}`); } catch (e) { data = null; }
  if ($("#menu").hidden) return;
  if (!data || !data.ok) { host.replaceChildren(el("small", { class: "usage-note" }, "Couldn't ask your computer.")); return; }
  const soon = (at) => {
    const left = Math.max(0, Number(at || 0) - Date.now() / 1000);
    if (!at) return "";
    if (left < 3600) return `resets in ${Math.max(1, Math.round(left / 60))} min`;
    if (left < 86400) return `resets in ${Math.floor(left / 3600)} h ${Math.round((left % 3600) / 60)} min`;
    return `resets ${new Date(at * 1000).toLocaleDateString(undefined, { weekday: "short" })}`;
  };
  const card = (plan) => el("div", { class: "usage-card" },
    el("div", { class: "usage-head" }, el("b", {}, plan.name), el("small", {}, plan.account === "openrouter" ? "your key" : plan.plan ? `${plan.plan} plan` : "")),
    ...(plan.windows || []).map((w) => {
      const pct = w.used == null ? null : Math.round(w.used * 100);
      const off = w.status === "off";  // Antigravity: this limit doesn't apply now (story 305)
      const level = off ? "off" : w.status === "rejected" || (pct != null && pct >= 100) ? "full" : pct != null && pct >= 80 ? "warn" : "";
      const bar = el("div", { class: "usage-bar" }, el("i", {}));
      bar.firstChild.style.width = `${pct == null ? (w.status === "rejected" ? 100 : 0) : Math.min(100, pct)}%`;
      const words = off ? "Not in use now" : pct != null && pct >= 100 ? "Used up" : pct != null ? `${pct}% used` : w.status === "rejected" ? "Used up" : "Fine so far";
      return el("div", { class: `usage-row ${level}` },
        el("div", { class: "usage-words" }, el("span", {}, w.label), el("small", {}, [words, off ? "" : soon(w.resets_at)].filter(Boolean).join(" · "))),
        bar);
    }),
    plan.credits != null ? el("small", { class: "usage-note" }, `$${Number(plan.credits).toFixed(2)} of credit left`) : null,
    plan.note ? el("small", { class: "usage-note" }, plan.checking ? "Asking…" : plan.note) : null);
  const plans = data.plans || [];
  host.replaceChildren(...(plans.length ? plans.map(card) : [el("small", { class: "usage-note" }, "No plan is connected on your computer yet.")]));
  if (data.checking && usageTries++ < 10) setTimeout(() => { if (!$("#menu").hidden) showUsage(false); }, 1500);
}

/* The theme: the computer's (it changes with it), or one of them just for this phone, the
   user's own themes too. */
function showThemePicks() {
  const host = $("#theme-picks");
  if (!host) return;
  const own = kept(OWN_THEME);
  const T = window.CodohThemes;
  const pick = (id, name, colours) => {
    const on = id === own || (!id && !own);
    const dot = el("i", { class: "theme-dot" });
    dot.style.background = colours ? `linear-gradient(135deg, ${colours[0]} 0 50%, ${colours[1]} 50% 100%)` : "conic-gradient(var(--accent), var(--bg), var(--accent))";
    return el("button", { class: `theme-pick${on ? " on" : ""}`, type: "button", role: "radio", "aria-checked": String(on),
      onclick: () => { keep(OWN_THEME, id); applyPhoneTheme(); showThemePicks(); } }, dot, el("span", {}, name));
  };
  host.replaceChildren(
    pick("", "Same as computer"),
    ...[...T.custom(), ...T.list].map((t) => pick(t.id, t.name, [t.bg, t.accent])),
  );
  const chosen = host.querySelector(".theme-pick.on");
  if (chosen) chosen.scrollIntoView({ block: "nearest", inline: "center" });
}

function applyTextSize() {
  const size = kept(TEXT_SIZE) || "normal";
  document.documentElement.dataset.textSize = size;
}

function showTextSize() {
  const now = kept(TEXT_SIZE) || "normal";
  for (const b of document.querySelectorAll("#text-size button")) {
    b.classList.toggle("on", b.dataset.size === now);
    b.setAttribute("aria-checked", String(b.dataset.size === now));
    b.onclick = () => { keep(TEXT_SIZE, b.dataset.size); applyTextSize(); showTextSize(); };
  }
}

function closePhoneMenu() {
  $("#menu").hidden = true;
}

function fitToScreen() {
  const view = window.visualViewport;
  const fit = () => {
    const app = $("#app");
    if (!app) return;
    app.style.setProperty("--app-height", `${view ? view.height : window.innerHeight}px`);
    app.style.top = view ? `${view.offsetTop}px` : "0px";
  };
  fit();
  if (view) {
    view.addEventListener("resize", fit);
    view.addEventListener("scroll", fit);
  } else {
    window.addEventListener("resize", fit);
  }
}

function loadScript(src) {
  return new Promise((resolve) => document.head.append(el("script", { src, onload: resolve, onerror: resolve })));
}

function openFromNotification(data) {
  if (!data || !data.chat) return;
  if (params.has("chat")) history.replaceState(history.state, "", location.pathname + (DEMO ? "?demo" : ""));
  if (window.PhoneCodoh) window.PhoneCodoh.open(String(data.chat), String(data.item || "needs"));
}

let opened = false;
async function openApp() {
  $("#screen").hidden = true;
  $("#app").hidden = false;
  $("#where").textContent = DEMO ? "laptop.tail1234.ts.net:8443" : location.host;
  // First what this phone kept (the chats, the chat it's opened on), then what's new.
  const initialChat = params.get("chat") || (DEMO ? "" : window.KeptPage.back());
  const initialItem = params.get("item") || (initialChat ? "needs" : "");
  if (window.PhoneCodoh) window.PhoneCodoh.open(initialChat, initialItem);
  const again = opened;  // once for a page, also when this phone is paired again in it
  opened = true;
  if (!again) window.PhoneBack.start(() => [...window.PhoneCodoh.layers(), ...($("#menu").hidden ? [] : [{ node: $("#menu"), close: closePhoneMenu }])]);
  if (!DEMO && !again) {
    if ("serviceWorker" in navigator) navigator.serviceWorker.addEventListener("message", (e) => openFromNotification(e.data || {}));
    window.KeptPage.start(() => window.PhoneCodoh.busy() || !$("#menu").hidden, () => window.PhoneCodoh.leave());
  }
  try {
    await loadState();
  } catch (error) {
    if (error instanceof Unpaired) return unpaired();
    online(false);
  }
  poll();
  refreshPush();
  tellPresence();
}

async function start() {
  applyTextSize();
  try { applyPhoneTheme(localStorage.getItem(THEME) || "system"); } catch (e) { applyPhoneTheme("system"); }
  if (DEMO) {
    await loadScript("demo.js");
    for (const [file, sym] of [
      ["markdown.js", "AbdohMarkdown"],
      ["mentions.js", "CodohMentions"],
      ["replies.js", "CodohReplies"],
      ["prompts.js", "CodohPrompts"],
      ["chatsearch.js", "CodohChatSearch"],
      ["later.js", "CodohLater"],
      ["fold.js", "CodohFold"],
      ["goto.js", "CodohGoTo"],
      ["when.js", "When"],
      ["owncopy.js", "CodohCopy"],
      ["graph.js", "GitGraph"],
      ["logos.js", "Logos"],
      ["themes.js", "CodohThemes"],
      ["spending.js", "CodohSpending"],
    ]) {
      if (!window[sym]) await loadScript(`../../../abdoh_core/web/${file}`);
    }
  }
  fitToScreen();
  S.key = DEMO ? window.CodohDemo.key() : localStorage.getItem(KEY);
  const code = pairCode() || (DEMO && params.get("demo") === "install" ? "K7MX-2Q9P" : "");
  if (S.key) {
    if (code) forgetCode();
    return openApp();
  }
  if (code && needsInstall()) return installScreen(code);
  if (code) return pair(code);
  pairScreen();
}

window.CodohPhoneShell = {
  openMenu: openPhoneMenu,
  closeMenu: closePhoneMenu,
};

document.addEventListener("DOMContentLoaded", () => {
  const menu = $("#menu");
  const menuClose = $("#menu-close");
  const notify = $("#notify");
  $("#open-spending").addEventListener("click", () => { $("#menu").hidden = true; window.openPhoneSpending(); });
  const unpairBtn = $("#unpair");
  if (menu) menu.addEventListener("click", (e) => { if (e.target === menu) closePhoneMenu(); });
  if (menuClose) menuClose.addEventListener("click", closePhoneMenu);
  if (notify) notify.addEventListener("change", () => togglePush(notify.checked));
  if (unpairBtn) {
    unpairBtn.addEventListener("click", async () => {
      try { await api("POST", "/api/forget"); } catch (e) { /* already forgotten */ }
      unpaired("Unpaired this phone. Pair it again whenever you like.");
    });
  }
  start();
});

document.addEventListener("visibilitychange", () => {
  tellPresence();
  if (document.hidden) { S.away = Date.now(); return; }
  if (S.wake) S.wake();
  if (S.away && Date.now() - S.away > AWAY_MS && !DEMO) {  // what it was waiting for may never come
    askAnew();
  }
  if (S.boot) refreshPush();
});
