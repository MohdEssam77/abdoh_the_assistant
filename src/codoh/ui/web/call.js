/* A hands-free voice call with Codoh: one button to start, one to end. */
(function () {
  "use strict";

  const LABELS = {
    listening: "Listening",
    hearing: "Listening",
    thinking: "Thinking",
    speaking: "Speaking",
    muted: "Muted",
    connecting: "Starting…",
  };
  /* Codoh's logo: the brackets stay, the three bars move as it talks (codoh.css .call-logo) */
  const LOGO = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="2.2" aria-hidden="true"><path d="M6.2 7.8 2.6 12l3.6 4.2"/><path d="M17.8 7.8 21.4 12l-3.6 4.2"/><rect class="bar" x="7.9" y="9.5" width="2.2" height="5" rx="1.1" fill="currentColor" stroke="none"/><rect class="bar" x="10.9" y="7.5" width="2.2" height="9" rx="1.1" fill="currentColor" stroke="none"/><rect class="bar" x="13.9" y="9.1" width="2.2" height="5.8" rx="1.1" fill="currentColor" stroke="none"/></svg>';
  const S = { on: false, state: "connecting", muted: false, lines: [], timing: null, error: "", root: null };

  function timingText(t) {
    if (!t) return "";
    return `Answered in ${(t.to_voice / 1000).toFixed(1)} s`;  // from your last word to its first
  }

  function draw() {
    if (!S.root) return;
    const shown = S.muted ? "muted" : S.state;
    S.root.dataset.state = shown;
    S.root.querySelector(".call-logo").dataset.state = S.error ? "muted" : shown;
    S.root.querySelector(".call-state").textContent = S.error || LABELS[shown] || "Listening";
    S.root.querySelector(".call-time").textContent = S.error ? "" : timingText(S.timing);
    const log = S.root.querySelector(".call-lines");
    log.replaceChildren(...S.lines.slice(-6).map((l) => el("p", { class: `call-line call-${l.who}` }, el("b", {}, l.who === "you" ? "You" : "Codoh"), " ", l.text)));
    log.scrollTop = log.scrollHeight;
    const mute = S.root.querySelector(".call-mute");
    mute.textContent = S.muted ? "Unmute" : "Mute";
    mute.classList.toggle("on", S.muted);
  }

  function open() {
    S.root = el("div", { class: "call-overlay", role: "dialog", "aria-label": "Voice call with Codoh" },
      el("div", { class: "call-card" },
        el("div", { class: "call-logo", "data-state": "connecting" }, el("div", { class: "call-logo-mark", html: LOGO })),
        el("div", { class: "call-state" }),
        el("div", { class: "call-time" }),
        el("div", { class: "call-lines" }),
        el("div", { class: "call-buttons" },
          el("button", { class: "call-mute", type: "button", onclick: toggleMute }, "Mute"),
          el("button", { class: "call-end", type: "button", onclick: stop }, "End call")),
        el("div", { class: "call-hint" }, "Just talk. Say “hang up” or press Esc to end.")));
    document.body.appendChild(S.root);
    document.addEventListener("keydown", onKey);
    draw();
  }

  function close() {
    document.removeEventListener("keydown", onKey);
    if (S.root) S.root.remove();
    S.root = null;
  }

  function onKey(e) {
    if (e.key === "Escape") { e.preventDefault(); stop(); }
  }

  async function start() {
    if (S.on) return;
    Object.assign(S, { on: true, state: "connecting", muted: false, lines: [], timing: null, error: "" });
    open();
    const mine = S.run = {};
    const res = await call("call_start");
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

  function onEvent(e) {
    if (!e || !S.on) return;
    S.error = e.error || (e.hearing || e.you || e.codoh ? "" : S.error);
    if (e.state) S.state = e.state;
    if (e.muted !== undefined) S.muted = !!e.muted;
    if (e.hearing) S.state = "listening";
    if (e.you) S.lines.push({ who: "you", text: e.you });
    if (e.codoh) S.lines.push({ who: "codoh", text: e.codoh });
    if (e.codoh_more) {
      const last = S.lines[S.lines.length - 1];
      if (last && last.who === "codoh") last.text += " " + e.codoh_more; else S.lines.push({ who: "codoh", text: e.codoh_more });
    }
    if (e.timing) S.timing = e.timing;
    if (e.ended) { S.on = false; setTimeout(close, e.error ? 3000 : 600); }
    draw();
  }

  window.CodohCall = { start, stop, toggle: () => (S.on ? stop() : start()), onEvent, active: () => S.on };
})();
