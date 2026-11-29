// Home: the work-mode exchange from the intro is already there; then a reminder, by voice.
let msgs = [];
let typing = null;
window.setup = async () => {
  quiet();
  addHistory("You: Work mode.");
  addHistory("Abdoh: Work mode is on. VS Code is open, and here's some jazz.");
  addHistory("You: Remind me to call mom at six.");
  addHistory("Abdoh: Okay. I'll remind you at six.");
  msgs = [...document.querySelectorAll("#chat-inner .msg")];
  typing = document.createElement("div");
  typing.className = "msg abdoh typing";
  typing.append(avatar());
  const b = document.createElement("div");
  b.className = "bubble";
  for (let i = 0; i < 3; i++) b.append(document.createElement("i"));
  typing.append(b);
  msgs[2].after(typing);
  return msgs.length;
};
window.renderAt = (t) => {
  pop(msgs[2], t, 0.7); // shown as it is heard
  const dots = t >= 2.4 && t < 2.8;
  typing.style.display = dots ? "" : "none";
  [...typing.querySelectorAll("i")].forEach((d, i) => { d.style.opacity = 0.35 + 0.65 * Math.max(0, Math.sin(t * 9 - i * 0.9)); });
  pop(msgs[3], t, 2.8);
};
