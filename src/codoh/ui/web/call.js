/* A hands-free voice call with Codoh: one button to start, one to end. */
(function () {
  "use strict";
  if (UP) { window.CodohCall = UP.CodohCall; return; }  // one call, over both chats

  const LABELS = {
    listening: "Listening",
    hearing: "Listening",
    thinking: "Thinking",
    speaking: "Speaking",
    muted: "Muted",
    connecting: "Starting…",
  };
  /* Codoh's logo: the braces stay, the sound wave moves as it talks (codoh.css .call-logo) */
  const LOGO = '<svg viewBox="0 0 24 24" fill="none" stroke-linecap="round" stroke-linejoin="round" stroke-width="2.6" aria-hidden="true"><defs><linearGradient id="callcb" x1="2" y1="3" x2="22" y2="21" gradientUnits="userSpaceOnUse"><stop offset="0%" stop-color="#7a66fa"/><stop offset="52%" stop-color="#4f46e5"/><stop offset="100%" stop-color="#246bf0"/></linearGradient><linearGradient id="callcw" x1="7" y1="12" x2="17" y2="12" gradientUnits="userSpaceOnUse"><stop offset="0%" stop-color="#5c9eff"/><stop offset="50%" stop-color="#2ec7f5"/><stop offset="100%" stop-color="#1abdc7"/></linearGradient></defs><path stroke="url(#callcb)" d="M6.3 3.6A2.2 2.2 0 0 0 4.1 5.8V9.7A2.3 2.3 0 0 1 1.8 12a2.3 2.3 0 0 1 2.3 2.3v3.9a2.2 2.2 0 0 0 2.2 2.2"/><path stroke="url(#callcb)" d="M17.7 3.6a2.2 2.2 0 0 1 2.2 2.2V9.7a2.3 2.3 0 0 0 2.3 2.3 2.3 2.3 0 0 0-2.3 2.3v3.9a2.2 2.2 0 0 1-2.2 2.2"/><path class="wave" stroke="url(#callcw)" stroke-width="2.7" d="M7.4 12q2.3-4.2 4.6 0t4.6 0"/></svg>';
  const S = { on: false, state: "connecting", muted: false, error: "", root: null };

  function draw() {
    if (!S.root) return;
    const shown = S.muted ? "muted" : S.state;
    S.root.dataset.state = shown;
    S.root.querySelector(".call-logo").dataset.state = S.error ? "muted" : shown;
    S.root.querySelector(".call-state").textContent = S.error || LABELS[shown] || "Listening";
    clock();
    const mute = S.root.querySelector(".call-mute");
    mute.textContent = S.muted ? "Unmute" : "Mute";
    mute.classList.toggle("on", S.muted);
  }

  /* Like a phone call: how long it has been on, never a transcript of what was said */
  function clock() {
    const node = S.root && S.root.querySelector(".call-time");
    if (!node) return;
    if (S.error || !S.since) { node.textContent = ""; return; }
    const s = Math.floor((Date.now() - S.since) / 1000);
    node.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  }

  function open() {
    S.root = el("div", { class: "call-overlay", role: "dialog", "aria-label": "Voice call with Codoh" },
      el("div", { class: "call-card" },
        el("div", { class: "call-logo", "data-state": "connecting" }, el("div", { class: "call-logo-mark", html: LOGO })),
        el("div", { class: "call-state" }),
        el("div", { class: "call-time" }),
        el("div", { class: "call-buttons" },
          el("button", { class: "call-mute", type: "button", onclick: toggleMute }, "Mute"),
          el("button", { class: "call-end", type: "button", onclick: stop }, "End call")),
        el("div", { class: "call-hint" }, "Just talk, and talk over Codoh to cut in. Say “hang up” or press Esc to end.")));
    document.body.appendChild(S.root);
    if (document.activeElement.tagName === "IFRAME") document.activeElement.blur();  // asked for in the chat beside: Esc is for here
    document.addEventListener("keydown", onKey);
    S.ticker = setInterval(clock, 1000);
    draw();
  }

  function close() {
    clearInterval(S.ticker);
    document.removeEventListener("keydown", onKey);
    if (S.root) S.root.remove();
    S.root = null;
  }

  function onKey(e) {
    if (e.key === "Escape") { e.preventDefault(); stop(); }
  }

  async function start() {
    if (S.on) return;
    Object.assign(S, { on: true, state: "connecting", muted: false, error: "", since: 0 });
    open();
    const mine = S.run = {};
    const res = await call("call_start", (window.Codoh && window.Codoh.chatId && window.Codoh.chatId()) || "");
    if (S.run !== mine || !S.on) {  // ended while it was starting
      if (S.run === mine) await call("call_stop");
      return;
    }
    if (!res || res.ok === false) {
      S.error = (res && res.error) || "Couldn't start the call.";
      S.on = false;
      draw();
      setTimeout(() => { if (!S.on) close(); }, 4000);
      return;
    }
    S.state = "listening";
    S.since = Date.now();
    draw();
  }

  async function stop() {
    if (!S.on) { close(); return; }
    S.on = false;
    close();
    await call("call_stop");
  }

  async function toggleMute() {
    S.muted = !S.muted;
    draw();
    await call("call_mute", S.muted);
  }

  /* You're not on a call: Codoh said something ("Allow it?") and hears what you answer for a few
     seconds (codoh/call.py). A small sign says the microphone is on; its X ends that. */
  const ANSWER = { listening: "Listening for your answer", thinking: "Thinking…", speaking: "Speaking…" };
  let sign = null;

  function onAnswer(e) {
    if (e.ended) {
      if (sign) sign.remove();
      sign = null;
      return;
    }
    if (!sign) {
      sign = el("div", { class: "call-sign", role: "status" },
        el("div", { class: "call-logo" }, el("div", { class: "call-logo-mark", html: LOGO })),
        el("span", { class: "call-sign-text" }),
        el("button", { class: "call-sign-end", type: "button", title: "Stop listening", "aria-label": "Stop listening", onclick: () => call("call_stop") }, "×"));
      document.body.appendChild(sign);
    }
    sign.querySelector(".call-logo").dataset.state = e.state;
    sign.querySelector(".call-sign-text").textContent = e.hearing ? "Listening…" : ANSWER[e.state] || ANSWER.listening;
  }

  function onEvent(e) {
    if (e && e.short) return onAnswer(e);
    if (!e || !S.on) return;
    S.error = e.error || (e.hearing || e.you || e.codoh ? "" : S.error);
    if (e.state) S.state = e.state;
    if (e.muted !== undefined) S.muted = !!e.muted;
    if (e.hearing) S.state = "listening";
    if (e.ended) { S.on = false; setTimeout(close, e.error ? 3000 : 600); }
    draw();
  }

  window.CodohCall = { start, stop, toggle: () => (S.on ? stop() : start()), onEvent, active: () => S.on };
})();
