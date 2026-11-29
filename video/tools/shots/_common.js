// Shared by every shot: easing, and helpers that put an element in its state at time t.
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const ease = (k) => 1 - Math.pow(1 - clamp(k), 3);
const prog = (t, a, d) => clamp((t - a) / d);

/* No CSS animations or transitions (the recorder sets every frame itself), no caret, no mic banner. */
function quiet() {
  try { if (typeof hideBanner === "function") hideBanner("mic"); } catch (e) {}
  const st = document.createElement("style");
  st.textContent = "*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important}";
  document.head.appendChild(st);
}

/* Hidden before `at`, then rises and fades in over 0.22 s. */
function pop(el, t, at, dur = 0.22) {
  const k = ease(prog(t, at, dur));
  el.style.display = t >= at ? "" : "none";
  el.style.opacity = k;
  el.style.transform = `translateY(${(1 - k) * 14}px) scale(${0.97 + 0.03 * k})`;
  el.style.transformOrigin = el.classList.contains("you") || el.classList.contains("user") ? "100% 100%" : "0 100%";
}

/* Like pop, but its height grows from 0 too, so a list below it slides down smoothly. */
function grow(el, t, at, dur = 0.3) {
  if (el.dataset.h === undefined) el.dataset.h = el.offsetHeight;
  const k = ease(prog(t, at, dur));
  el.style.display = t >= at ? "" : "none";
  el.style.opacity = ease(prog(t, at + dur * 0.3, dur * 0.7));
  el.style.maxHeight = t >= at + dur ? "" : `${k * Number(el.dataset.h)}px`;
  el.style.overflow = t >= at + dur ? "" : "hidden";
}

function byText(selector, re) {
  return [...document.querySelectorAll(selector)].find((e) => re.test(e.textContent));
}
