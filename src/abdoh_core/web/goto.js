/* A quoted part of a sent message, clicked: back to where it's from (Codoh's window and phone).
   The words are found again by their letters and digits only: in the chat they're Markdown, on
   the page they're drawn, and what was selected had its own line breaks. */
"use strict";

const CodohGoTo = (() => {
  const letters = (text) => String(text || "").replace(/[^\p{L}\p{N}]+/gu, "").toLowerCase();
  const numbered = /^[ \t>]*\d+[.)]\s/gm;  // a list's numbers: written in Markdown, not selected
  const plain = (text) => letters(String(text || "").replace(/^\s*```.*$/gm, "").replace(/\]\([^)\s]*\)/g, "]").replace(numbered, ""));
  const whole = (quote) => String(quote || "").replace(/\s*…$/, "");  // … ends a part that was cut
  const longest = (quote) => whole(quote).split("\n").map((l) => l.trim()).sort((a, b) => b.length - a.length)[0] || "";

  /* The latest of `items` (in the chat's order, those before the message) that says `quote`. */
  function itemWith(items, quote) {
    const says = (item) => [item.text, item.answer, ...(Array.isArray(item.talk) ? item.talk.map((t) => t.text) : [])].map(plain).join("\n");
    const all = items.filter((i) => i && i.kind !== "user").reverse();
    for (const words of [plain(whole(quote)), plain(longest(quote))]) {
      if (words.length < 2) continue;
      const found = all.find((i) => says(i).includes(words));
      if (found) return found.id;
    }
    return "";
  }

  /* The words `quote` in what `roots` (nodes, in order) show, as a Range; null when they aren't. */
  function rangeIn(roots, quote) {
    const nodes = [], starts = [];
    let all = "";
    for (const root of roots) {
      const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
      for (let n = walker.nextNode(); n; n = walker.nextNode()) { nodes.push(n); starts.push(all.length); all += letters(n.nodeValue); }
    }
    for (const words of [letters(whole(quote)), plain(whole(quote)), letters(longest(quote))]) {
      const at = words ? all.indexOf(words) : -1;
      if (at < 0) continue;
      const spot = (i) => {  // the node with the letter `i`, and where in it
        let n = nodes.length - 1;
        while (n > 0 && starts[n] > i) n -= 1;
        let left = i - starts[n], offset = 0;
        for (const c of nodes[n].nodeValue) {
          const more = letters(c).length;
          if (more && left < more) break;
          left -= more;
          offset += c.length;
        }
        return [nodes[n], offset];
      };
      const range = document.createRange(), end = spot(at + words.length - 1);
      range.setStart(...spot(at));
      range.setEnd(end[0], end[1] + 1);
      return range;
    }
    return null;
  }

  /* Where a part of a file is now, {from, to}: its lines may have moved since, or been changed
     (then: where they were). `lines`: the file's, the first is number `first`. */
  function linesNow({ from, to, text }, lines, first = 1) {
    const cut = /…$/.test(text), said = whole(text).split("\n").map((l) => l.trim());
    if (cut && said.length > 1) said.pop();
    const fits = (at) => said.every((line, n) => {
      const there = lines[at + n];
      if (there === undefined) return false;
      const now = there.trim();
      if (said.length === 1) return now.includes(line);
      return n === 0 ? now.endsWith(line) : n === said.length - 1 ? now.startsWith(line) : now === line;
    });
    let best = -1;
    if (said.some(Boolean)) {
      for (let at = 0; at + said.length <= lines.length; at += 1) {
        if ((best < 0 || Math.abs(at + first - from) < Math.abs(best + first - from)) && fits(at)) best = at;
      }
    }
    return best < 0 ? { from, to, moved: Boolean(from) } : { from: best + first, to: best + first + said.length - 1, moved: false };
  }

  /* The words lit until you do something else (or a while has gone by). */
  const CAN = typeof CSS !== "undefined" && CSS.highlights && typeof Highlight !== "undefined";
  let timer = 0;
  function dark() {
    clearTimeout(timer);
    if (CAN) CSS.highlights.delete("cx-from");
    removeEventListener("pointerdown", dark, true);
    removeEventListener("keydown", dark, true);
  }
  function light(range, smooth = true) {
    dark();
    const at = range.startContainer.parentElement;
    if (at) at.scrollIntoView({ block: "center", behavior: smooth ? "smooth" : "auto" });
    if (!CAN) return;
    CSS.highlights.set("cx-from", new Highlight(range));
    timer = setTimeout(dark, 12000);
    addEventListener("pointerdown", dark, true);
    addEventListener("keydown", dark, true);
  }

  /* "Back to your message", low in `host`, until it's pressed or no longer of use. */
  function wayBack(host, run) {
    const old = document.getElementById("cx-way-back");
    if (old) old.remove();
    if (!host) return;
    const button = document.createElement("button");
    Object.assign(button, { id: "cx-way-back", className: "cx-way-back", type: "button", textContent: "↓ Back to your message" });
    button.addEventListener("click", () => { button.remove(); dark(); run(); });
    host.append(button);
    setTimeout(() => button.remove(), 15000);
  }

  /* A quote that goes somewhere when clicked; words selected in it are only selected. */
  function clickable(node, go) {
    node.setAttribute("role", "button");
    node.tabIndex = 0;
    node.addEventListener("click", () => {
      const chosen = window.getSelection();
      if (!chosen || chosen.isCollapsed || !node.contains(chosen.anchorNode)) go();
    });
    node.addEventListener("keydown", (e) => { if (e.target === node && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); go(); } });
    return node;
  }

  return { itemWith, rangeIn, linesNow, light, dark, wayBack, clickable };
})();

if (typeof window !== "undefined") window.CodohGoTo = CodohGoTo;
if (typeof module !== "undefined") module.exports = CodohGoTo;
