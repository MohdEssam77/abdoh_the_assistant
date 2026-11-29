// Phone call: Abdoh answers ("Hi! I'm here. What do you need?"), its wave moving while it speaks.
// Once the call screen is open it is swapped for a copy, so the demo's own call loop (which keeps
// moving on: "Searching the web...") no longer changes what we show.
const SAYS = "Hi! I'm here. What do you need?";
let call = null;
window.setup = async () => {
  quiet();
  document.getElementById("call-button").click();
  await sleep(1200);
  const live = document.getElementById("call");
  call = live.cloneNode(true);
  // no ids in the copy: the demo finds its elements by id and would keep changing them
  for (const e of [call, ...call.querySelectorAll("[id]")]) { if (e.id) { e.dataset.id = e.id; e.removeAttribute("id"); } }
  live.replaceWith(call);
  call.hidden = false;
  return { call: !!call };
};
window.renderAt = (t) => {
  const speaking = t >= 0.5 && t < 2.1;
  const state = t < 0.5 ? "thinking" : speaking ? "speaking" : "hearing";
  call.dataset.state = state;
  call.querySelector('[data-id="call-state"]').textContent = { thinking: "Thinking…", speaking: "Speaking", hearing: "Listening…" }[state];
  call.querySelector('[data-id="call-hint"]').textContent = speaking ? "Talk to cut in" : "Pause when you're done";
  call.querySelector('[data-id="call-time"]').textContent = `0:0${Math.min(9, Math.floor(1 + t))}`;
  call.querySelector('[data-id="call-you"]').textContent = "";
  const words = SAYS.split(" ");
  call.querySelector('[data-id="call-abdoh"]').textContent = words.slice(0, Math.ceil(words.length * prog(t, 0.5, 1.4))).join(" ");
  const orb = call.querySelector(".orb");
  if (orb) orb.style.setProperty("--level", speaking ? (0.35 + 0.35 * Math.abs(Math.sin(t * 7.3)) * Math.abs(Math.sin(t * 3.1 + 1))).toFixed(3) : "0.05");
  const wave = call.querySelector(".logo.huge .wave");
  if (wave) {
    wave.style.transformBox = "fill-box";
    wave.style.transformOrigin = "center";
    wave.style.transform = `scaleY(${speaking ? Math.cos((t * Math.PI * 2) / 0.6).toFixed(3) : 1})`;
  }
};
