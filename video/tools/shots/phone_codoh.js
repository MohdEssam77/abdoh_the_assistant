// Phone: Codoh from the phone. The chat list, then the running chat asking to run the tests;
// you allow it, the tests run and pass. The demo moves on with real timers, so the three states
// are captured once in setup and shown in turn (the taps are drawn in the video).
let snaps = {};
let view = null;
let after = [];
const take = () => document.getElementById("codoh-view").outerHTML;
function show(name) {
  if (view && view.dataset.snap === name) return;
  const holder = document.createElement("div");
  holder.innerHTML = snaps[name];
  const next = holder.firstElementChild;
  // no ids in the copy: the demo finds its elements by id and would keep changing them
  for (const e of [next, ...next.querySelectorAll("[id]")]) { if (e.id) { e.dataset.id = e.id; e.removeAttribute("id"); } }
  next.hidden = false;
  next.dataset.snap = name;
  view.replaceWith(next);
  view = next;
  after = name === "done" ? [...view.querySelector('[data-id="codoh-body"]').children].slice(-2) : [];
}
window.setup = async () => {
  quiet();
  document.getElementById("menu-button").click();
  await sleep(600);
  document.getElementById("open-codoh").click();
  await sleep(1500);
  snaps.list = take();
  [...document.querySelectorAll("#codoh-body .codoh-chat")].find((e) => /Add a dark mode/.test(e.textContent)).click();
  await sleep(1500);
  snaps.waiting = take();
  [...document.querySelectorAll("#codoh-body button")].find((b) => /^Allow/.test(b.textContent.trim())).click();
  await sleep(2600);
  snaps.done = take();
  view = document.getElementById("codoh-view");
  document.querySelectorAll(".sheet, [class*='menu']").forEach((m) => { if (m !== view && !m.contains(view)) m.hidden = true; });
  return { done: /48 tests pass/.test(snaps.done), waiting: /Allow/.test(snaps.waiting) };
};
window.renderAt = (t) => {
  const phase = t < 0.95 ? "list" : t < 2.35 ? "waiting" : "done";
  show(phase);
  const status = view.querySelector('[data-id="codoh-status"]');
  if (status && phase !== "list") status.textContent = phase === "waiting" ? "Waiting for you · 47 s" : `Writing · ${48 + Math.floor(t - 2.35)} s`;
  if (after.length === 2) {
    grow(after[0], t, 2.75, 0.3); // Ran npm test
    grow(after[1], t, 3.35, 0.3); // All 48 tests pass
  }
};
