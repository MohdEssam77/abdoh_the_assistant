// Phone: the computer's screen, live, with control on (the taps are drawn in the video).
let tip = null;
window.setup = async () => {
  quiet();
  document.getElementById("controls-button").click();
  await sleep(700);
  document.getElementById("see-screen").click();
  await sleep(3200);
  document.getElementById("live-control").click();
  await sleep(700);
  tip = [...document.querySelectorAll("body *")].find((e) => e.children.length === 0 && /Tap to click/.test(e.textContent));
  return { tip: !!tip };
};
window.renderAt = (t) => {
  if (tip) tip.style.opacity = t < 1.6 ? 1 : 1 - prog(t, 1.6, 0.3);
};
