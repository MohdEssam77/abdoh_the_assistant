// Watch: Abdoh is watching the screen while you fill in a form; it speaks up at a wrong field.
let msgs = [];
window.setup = async () => {
  quiet();
  addHistory("You: Watch me fill in my tax form and tell me if I get something wrong.");
  addHistory("Abdoh: Sure. I'm watching your screen.");
  addHistory("Abdoh: That's your phone number. This field wants your tax ID.");
  msgs = [...document.querySelectorAll("#chat-inner .msg")];
  return msgs.length;
};
window.renderAt = (t) => {
  pop(msgs[2], t, 2.5);
};
