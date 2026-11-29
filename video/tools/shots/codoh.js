// Codoh: you ask it to fix a bug; it searches, reads, edits, runs the tests, and the diff opens.
const ASK = "The daily forecast shows NaN for the high and low temperature. Can you find out why and fix it?";
let beats = [];
let box = null;
let scroll = null;
let diff = null;
window.setup = async () => {
  quiet();
  byText(".cx-chat-title", /Fix NaN/).closest(".cx-chat").click();
  await sleep(2000);
  const edited = byText(".cx-tool-head", /Edited/);
  edited.click(); // open the edit's diff now; it stays hidden until its moment
  await sleep(400);
  diff = edited.parentElement.querySelector(".cx-tool-body");
  scroll = document.querySelector(".cx-scroll");
  box = document.querySelector(".cx-composer textarea");
  // the app names the chat's model ("Ask Claude to ..."); people may use another one
  if (box) box.placeholder = "Ask Codoh to build, fix or explain something…";
  const thread = document.querySelector(".cx-thread");
  for (const msg of thread.children) {
    if (msg.classList.contains("user") || !msg.querySelector(".cx-ai-body")) { beats.push(msg); continue; }
    const body = msg.querySelector(".cx-ai-body");
    const kids = [...body.children];
    beats.push({ msg, first: kids[0] });
    kids.slice(1).forEach((k) => beats.push(k));
  }
  for (const b of beats) if (b.msg) b.first.dataset.h = b.first.offsetHeight;
  if (diff) diff.dataset.h = diff.offsetHeight;
  return { beats: beats.length, diff: !!diff, box: !!box };
};
window.renderAt = (t) => {
  // dictating the request into the box, then sending it
  const typed = t < 1.35 ? ASK.slice(0, Math.round(ASK.length * prog(t, 0.05, 1.2))) : "";
  if (box) { box.value = typed; box.dispatchEvent(new Event("input")); }
  const times = [1.4, 1.85, 2.15, 2.4, 2.65, 3.1, 3.55, 3.9, 4.4, 4.6, 4.8, 5.0, 5.2];
  beats.forEach((b, i) => {
    const at = times[Math.min(i, times.length - 1)] + Math.max(0, i - times.length + 1) * 0.15;
    if (b.msg) { // a reply's first part brings its avatar with it
      b.msg.style.display = t >= at ? "" : "none";
      grow(b.first, t, at, 0.3);
    } else if (b.classList && b.classList.contains("user")) pop(b, t, at);
    else grow(b, t, at, 0.3);
  });
  if (diff) grow(diff, t, 5.6, 0.45);
  scroll.scrollTop = scroll.scrollHeight;
};
