/* A long prompt in a chat shows its beginning, and "Read more" under it (Codoh's window and phone
   app). What you opened stays open while the chat is drawn again. */
"use strict";

window.CodohFold = (() => {
  const SHOWN = 10;   // lines a folded one shows (codoh.css: --fold-lines)
  const LONG = 14;    // from this many it's folded: hiding two lines would be no use
  const WIDE = 72;    // letters in a line, about
  const opened = new Set();

  const linesOf = (text) => String(text || "").split("\n").reduce((n, line) => n + Math.max(1, Math.ceil(line.length / WIDE)), 0);
  const isLong = (text) => linesOf(text) > LONG;

  function set(box, id, open) {
    box.classList.toggle("open", open);
    if (open) opened.add(id); else opened.delete(id);
    const button = box.querySelector(":scope > .fold-more");
    button.textContent = open ? "Show less" : "Read more";
    button.setAttribute("aria-expanded", String(open));
  }

  /* Folding is a setting (`wished`, given by the page). It's the page that shows all of them then,
     so changing it needs nothing drawn again. */
  function look() { document.documentElement.toggleAttribute("data-unfolded", !api.wished()); }

  /* `nodes`, the message's words, as they are or in a box that folds. */
  function wrap(id, text, nodes) {
    if (!isLong(text)) return nodes;
    look();
    const box = document.createElement("div");
    box.className = "fold";
    box.style.setProperty("--fold-lines", String(SHOWN));
    const words = document.createElement("div");
    words.className = "fold-words";
    words.append(...nodes.filter(Boolean));
    const button = document.createElement("button");
    button.type = "button";
    button.className = "fold-more";
    button.addEventListener("click", (e) => {
      e.stopPropagation();
      const open = !box.classList.contains("open");
      set(box, id, open);
      if (!open && box.getBoundingClientRect().top < 0) box.scrollIntoView({ block: "start" });  // you were far down in it
    });
    box.append(words, button);
    box._fold = id;
    set(box, id, opened.has(id));
    return [box];
  }

  /* Something in it is looked for: show all of it. */
  function reveal(node) {
    const from = node && (node.nodeType === 1 ? node : node.parentElement);
    const box = from && (from.closest(".fold") || from.querySelector(".fold"));
    if (box && !box.classList.contains("open")) set(box, box._fold, true);
  }

  const api = { wrap, reveal, isLong, look, wished: () => true };
  return api;
})();
