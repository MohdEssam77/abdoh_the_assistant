/* Replying to parts of an answer (story 247), as many as you like in one message. Codoh's window
   and the phone share it.

   In the message a part is lines that start with "> ", and what you say about it comes below:

       > the first part

       your words on it

       > another part

       and on that one

   A part can be of a file too (selected in its Preview, "Add to message"): its first line says
   where it's from, so the agent finds it: "> From the file src/forecast.ts, lines 18-26:".

   `join` writes that and `split` reads it back. `attach` makes a message box of it: each part
   with your words under it, all in the one box. There is one real textarea and it never moves on
   the page: the other parts are drawn around it, and clicking one (or going there with the arrow
   keys) makes it the one being written. So @, /, dictation and pasting work under every part. */
"use strict";

const CodohReplies = (() => {
  const CHARS = 1500;  // of a part; a longer one ends with …
  const FILE_CHARS = 6000;  // of a file's; the agent can read the rest there
  const FILES = 8;  // on one message, at most
  const FROM = /^From the file (.+?)(?:, lines? (\d+)(?:-(\d+))?)?:$/;

  /* A box as high as its words, `most` px at most. To measure it has to shrink for a moment, and
     what's behind it would scroll meanwhile: its place on the page stays as it is until it's done. */
  function fitBox(box, most = Infinity, more = 0) {
    const place = box.parentElement;
    const was = place ? place.style.minHeight : "";
    if (place) place.style.minHeight = `${place.offsetHeight}px`;
    box.style.height = "auto";
    box.style.height = `${Math.min(box.scrollHeight + more, most)}px`;
    if (place) place.style.minHeight = was;
  }

  function clip(text) {
    const t = String(text || "").replace(/\r\n?/g, "\n").trim();
    const most = source(t) ? FILE_CHARS : CHARS;
    return t.length > most ? `${t.slice(0, most).trimEnd()}…` : t;
  }

  /* ----- a part of a file ----- */

  /* The part as it's in the message. `from`, `to`: its lines, 0 when they aren't known. */
  function filePart({ path, from = 0, to = 0, text }) {
    const lines = !from ? "" : to > from ? `, lines ${from}-${to}` : `, line ${from}`;
    return `From the file ${path}${lines}:\n${text}`;
  }

  /* {path, from, to, text} of a part that's of a file, else null. */
  function source(quote) {
    const cut = String(quote || "").indexOf("\n");
    const m = cut > 0 ? FROM.exec(quote.slice(0, cut)) : null;
    return m ? { path: m[1], from: Number(m[2] || 0), to: Number(m[3] || m[2] || 0), text: quote.slice(cut + 1) } : null;
  }

  /* "forecast.ts:18–26", to show. */
  function placeOf({ path, from, to }) {
    return path.split("/").pop() + (from ? `:${from}${to > from ? `–${to}` : ""}` : "");
  }

  /* What a selection covers in a file shown line by line: {from, to, text}, or null. `rows`: its
     lines in order, [{no, code (the node with the line's text)}]. A line it only touches (the
     start of the next one, after three clicks) isn't one of them. */
  function pickedLines(range, rows) {
    const picked = [];
    for (const { no, code } of rows) {
      if (!range.intersectsNode(code)) {
        if (picked.length) break;
        continue;
      }
      const part = code.ownerDocument.createRange();
      part.selectNodeContents(code);
      if (range.compareBoundaryPoints(0, part) > 0) part.setStart(range.startContainer, range.startOffset);
      if (range.compareBoundaryPoints(2, part) < 0) part.setEnd(range.endContainer, range.endOffset);
      picked.push({ no, text: part.toString().trimEnd() });
    }
    while (picked.length && !picked[0].text) picked.shift();
    while (picked.length && !picked[picked.length - 1].text) picked.pop();
    if (!picked.length) return null;
    return { from: picked[0].no, to: picked[picked.length - 1].no, text: picked.map((p) => p.text).join("\n") };
  }

  /* The lines of `doc` (a Markdown file) that words selected in it as a document come from:
     {from, to}, or zeros when they can't be told (they're there twice, or drawn differently). */
  function linesIn(doc, words) {
    const bare = (text) => text.replace(/^[\s>]*\d+[.)]\s/, "").replace(/\]\([^)\s]*\)/g, "").replace(/[\s*_`#>|~[\]!\\-]+/g, "");
    const wanted = String(words || "").split("\n").map(bare).join("");
    if (!wanted) return { from: 0, to: 0 };
    let all = "";
    const starts = String(doc || "").split("\n").map((line) => { const at = all.length; all += bare(line); return at; });
    const at = all.indexOf(wanted);
    if (at < 0 || all.indexOf(wanted, at + 1) >= 0) return { from: 0, to: 0 };
    const lineAt = (spot) => { let n = starts.length; while (n > 1 && starts[n - 1] > spot) n -= 1; return n; };
    return { from: lineAt(at), to: lineAt(at + wanted.length - 1) };
  }

  /* A block from deep inside a file, without the indentation all its lines have. */
  function outdented(text) {
    const lines = text.split("\n");
    const deep = Math.min(...lines.filter((l) => l.trim()).map((l) => l.length - l.trimStart().length));
    return deep > 0 && deep < Infinity ? lines.map((l) => l.slice(deep)).join("\n") : text;
  }

  /* A part, shown: what it is (`words`, a node) and for a file's its name and lines, which open it. */
  function shownPart(quote, { el, cls, open }, words) {
    const from = source(quote);
    if (!from) return words(quote);
    const text = words(outdented(from.text));
    if (!/\.(md|mdx|markdown|txt)$/i.test(from.path)) text.classList.add(`${cls}-part-code`);
    return el("div", { class: `${cls}-part-file` },
      el("button", { type: "button", class: `${cls}-part-where`, title: `Open ${from.path}`, onclick: (e) => { e.stopPropagation(); if (open) open(from); } }, placeOf(from)), text);
  }

  /* The part's lines, each with "> " before it. */
  function quoted(text) {
    return clip(text).split("\n").map((line) => `> ${line}`.trimEnd()).join("\n");
  }

  /* Words without the empty lines around them (the first line keeps its indent). */
  const tidy = (text) => String(text || "").replace(/\r\n?/g, "\n").replace(/^(?:[ \t]*\n)+/, "").trimEnd();

  /* [{quote, text}, ...] as one message. */
  function join(parts) {
    const out = [];
    for (const part of parts) {
      if (part.quote) out.push(quoted(part.quote));
      const text = tidy(part.text);
      if (text) out.push(text);
    }
    return out.join("\n\n");
  }

  /* A message as its parts: [{quote, text, at (where the text starts in the message)}, ...].
     Only the first can be without a quote. A message without any is one part, as it is. */
  function split(message) {
    const all = String(message || "");
    const rows = all.split("\n");
    const isQuote = (row) => row !== undefined && row.startsWith(">");
    const parts = [];
    let open = { quote: "", from: 0 }, at = 0;
    const close = (to) => {
      const raw = all.slice(open.from, to);
      const text = tidy(raw);
      if (open.quote || text) parts.push({ quote: open.quote, text, at: open.from + Math.max(0, text ? raw.indexOf(text) : 0) });
    };
    for (let i = 0; i < rows.length; i++) {
      if (isQuote(rows[i]) && (i === 0 || !rows[i - 1].trim())) {
        close(at);
        const lines = [];
        for (; isQuote(rows[i]); i++) {
          lines.push(rows[i].replace(/^> ?/, "").trimEnd());
          at += rows[i].length + 1;
        }
        open = { quote: lines.join("\n").trim(), from: Math.min(at, all.length) };
        i -= 1;
        continue;
      }
      at += rows[i].length + 1;
    }
    if (!parts.length && !open.quote) return [{ quote: "", text: all, at: 0 }];
    close(all.length);
    return parts.length ? parts : [{ quote: "", text: "", at: 0 }];
  }

  /* For one line (the queue): {quotes: how many parts it answers, words: what you said}. */
  function brief(message) {
    const parts = split(message);
    return { quotes: parts.filter((p) => p.quote).length,
      words: parts.map((p) => p.text.split(/\s+/).filter(Boolean).join(" ")).filter(Boolean).join(" · ") };
  }

  /* Where in `node`'s text a click was. */
  function caretAt(node, e) {
    const doc = node.ownerDocument;
    let spot = null;
    if (doc.caretPositionFromPoint) {
      const p = doc.caretPositionFromPoint(e.clientX, e.clientY);
      spot = p && [p.offsetNode, p.offset];
    } else if (doc.caretRangeFromPoint) {
      const r = doc.caretRangeFromPoint(e.clientX, e.clientY);
      spot = r && [r.startContainer, r.startOffset];
    }
    if (!spot || !node.contains(spot[0])) return node.textContent.length;
    const range = doc.createRange();
    range.selectNodeContents(node);
    range.setEnd(spot[0], spot[1]);
    return range.toString().length;
  }

  /* The message box `box` (a textarea) with parts in it. opts: `before` and `after`, the places
     around it the other parts go in; `el` and `icon`, the page's; `cls`, what its classes start
     with; `changed()`, after another part became the one being written, or its words changed;
     `leave()`, before that; `locked()`, true while it can't (dictating); `paint(text)`, the
     words of a part as nodes; `open({path, from, to})`, shows the file a part is of. */
  function attach(box, opts) {
    const { el, icon, before, after, cls } = opts;
    const paint = opts.paint || ((text) => [text]);
    let parts = [{ quote: "", text: "" }], at = 0;

    const current = () => parts[at];
    const save = () => { parts[at].text = box.value; };
    const any = () => parts.some((p) => p.quote);
    const locked = () => Boolean(opts.locked && opts.locked());

    function quoteNode(part, i) {
      const shown = shownPart(part.quote, opts, (text) => el("span", { class: `${cls}-part-quote-text`, title: "Click to see all of it",
        onclick: () => { part.open = !part.open; node.classList.toggle("open", part.open); } }, text));
      const node = el("div", { class: `${cls}-part-quote${part.open ? " open" : ""}${part.fresh ? " fresh" : ""}` },
        icon(source(part.quote) ? "file" : "quote", "small"), shown,
        el("button", { type: "button", class: `${cls}-part-x`, title: "Take this part out (your words stay)", "aria-label": "Take this part out",
          onmousedown: (e) => e.preventDefault(), onclick: () => drop(i) }, icon("x", "small")));
      part.fresh = false;
      return node;
    }

    function wordsNode(part, i) {
      const none = !part.text.trim();
      const go_ = (caret) => go(i, caret);
      const node = el("div", { class: `${cls}-part-words${none ? " none" : ""}${part.busy ? " busy" : ""}`, role: "button", tabindex: "0",
        "aria-label": none ? "Write about this part" : `Your words: ${part.text}`,
        onclick: (e) => {
          const chosen = window.getSelection();
          if (chosen && !chosen.isCollapsed && node.contains(chosen.anchorNode)) return;  // words selected, to copy
          go_(none ? 0 : caretAt(node, e));
        },
        onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go_(Infinity); } } },
      ...(none ? ["Write about this part…"] : paint(part.text)));
      return node;
    }

    function draw() {
      const nodes = (from, to) => parts.slice(from, to).flatMap((part, n) => {
        const i = from + n;
        return [part.quote ? quoteNode(part, i) : null, i === at ? null : wordsNode(part, i)];
      }).filter(Boolean);
      before.replaceChildren(...nodes(0, at + 1));
      after.replaceChildren(...nodes(at + 1));
      box.classList.toggle("in-parts", any());
    }

    /* The part being written is parts[at]: its words in the box, the others around it. */
    function show(caret = Infinity, focus = true) {
      box.value = parts[at].text;
      draw();
      if (opts.changed) opts.changed();
      if (focus) {
        box.focus({ preventScroll: true });
        const spot = Math.max(0, Math.min(caret, box.value.length));
        box.setSelectionRange(spot, spot);
      }
      if (any() && box.scrollIntoView) box.scrollIntoView({ block: "nearest" });
    }

    function leave() {
      save();
      if (opts.leave) opts.leave();
    }

    function go(i, caret = Infinity) {
      if (i === at || !parts[i] || locked()) return;
      leave();
      at = i;
      if (!parts[0].quote && !parts[0].text.trim()) { parts.shift(); at -= 1; }  // nothing was left above the first part
      show(caret);
    }

    /* Another part of an answer: below everything that's in the box, with the cursor under it.
       One that's there already isn't added again: the cursor goes to it. */
    function add(text) {
      const quote = clip(text);
      if (!quote || locked()) return;
      leave();
      const same = parts.findIndex((p) => p.quote === quote);
      if (same >= 0) at = same;
      else {
        if (parts.length === 1 && !parts[0].quote && !parts[0].text.trim()) parts = [];
        parts.push({ quote, text: "", fresh: true });
        at = parts.length - 1;
      }
      show();
    }

    /* The part's quote goes; your words on it join those above. */
    function drop(i) {
      if (!parts[i] || locked()) return;
      const caret = box.selectionStart, focused = document.activeElement === box;
      leave();
      let spot = caret;
      if (i === 0) {
        parts[0].quote = "";
        if (!parts[0].text.trim() && parts.length > 1) {
          parts.shift();
          if (at > 0) at -= 1;
          else spot = 0;
        }
      } else {
        const above = parts[i - 1], gone = parts[i];
        const head = above.text.trimEnd();
        const start = head.length + (head && gone.text.trim() ? 1 : 0);
        above.text = head + (head && gone.text.trim() ? "\n" : "") + gone.text;
        parts.splice(i, 1);
        if (at === i) spot = start + caret;
        if (at >= i) at -= 1;
      }
      show(spot, focused || !opts.quiet);
    }

    /* A key in the box: Backspace at its start takes the quote away; the arrow keys go on to the
       part above or below when the cursor can't go further. True when it's dealt with. */
    function key(e) {
      if (e.isComposing || e.shiftKey || e.altKey || e.ctrlKey || e.metaKey) return false;
      const caret = box.selectionStart;
      if (caret !== box.selectionEnd) return false;
      if (e.key === "Backspace" && !e.repeat && caret === 0 && parts[at].quote) {
        e.preventDefault();
        drop(at);
        return true;
      }
      const way = { ArrowUp: -1, ArrowLeft: -1, ArrowDown: 1, ArrowRight: 1 }[e.key];
      if (!way || !parts[at + way]) return false;
      const here = at;
      setTimeout(() => {  // the key didn't move the cursor: it's at the edge
        if (at === here && box.selectionStart === caret && box.selectionEnd === caret) go(at + way, way < 0 ? Infinity : 0);
      }, 0);
      return false;
    }

    return {
      add, go, drop, key, any, current,
      /* Every part as it is now ({quote, text}), to give to put(). */
      parts: () => { save(); return [...parts]; },
      /* The whole message, as it's sent. */
      message: () => { save(); return join(parts); },
      /* Your words only, part by part. */
      words: () => { save(); return parts.map((p) => p.text); },
      /* A message in the box: a draft, an earlier one, one to change. */
      set: (message, focus = false) => {
        parts = split(message).map((p) => ({ quote: p.quote, text: p.text }));
        at = parts.length - 1;
        show(Infinity, focus);
      },
      clear: () => { parts = [{ quote: "", text: "" }]; at = 0; show(0, false); },
      /* Words changed from outside: `change(text)` gives a part's new words, or null. */
      edit: (change) => {
        save();
        for (const part of parts) {
          const now = change(part.text);
          if (now === null || now === undefined) continue;
          part.text = now;
          const focused = document.activeElement === box;
          show(box.selectionStart, focused);
          return true;
        }
        return false;
      },
      /* New words for one part (dictated, tidied), wherever the cursor is by now: `change(text)`
         gives them, or null. */
      put: (part, change) => {
        if (!parts.includes(part)) return false;
        const here = part === parts[at];
        if (here) save();
        const now = change(part.text);
        if (now === null || now === undefined) return false;
        part.text = now;
        if (here) show(Infinity, document.activeElement === box);
        else draw();
        return true;
      },
      redraw: () => { save(); draw(); },
    };
  }

  /* The Improve button: `ask(text, quote)` gives {ok, text, error} for one part's words. The same
     button brings your own words back, and then the better ones again, until you change them.
     `reply()`: the box's parts; `changed()`: how the button is now. */
  function improver({ reply, ask, changed, say }) {
    const LEAST = 4;  // words: fewer are said well enough
    let kept = [], better = false, job = null;
    const same = () => {
      const now = reply() ? reply().parts() : [];
      return kept.length > 0 && kept.every((k) => now.includes(k.part) && k.part.text === (better ? k.text : k.raw));
    };
    const state = () => (job ? "busy" : same() ? (better ? "better" : "mine") : "");
    function swap() {
      better = !better;
      for (const k of kept) reply().put(k.part, () => (better ? k.text : k.raw));
    }
    async function press() {
      if (job) { job = null; changed(); return; }  // never mind
      if (same()) { swap(); changed(); return; }
      const box = reply();
      const todo = box.parts().filter((p) => p.text.trim().split(/\s+/).length >= LEAST && !/^\s*\//.test(p.text)).map((part) => ({ part, raw: part.text }));
      if (!todo.length) { say("Write a few words first."); return; }
      const mine = {};
      job = mine;
      changed();
      const got = await Promise.all(todo.map((t) => Promise.resolve(ask(t.raw, t.part.quote)).catch(() => null)));
      if (job !== mine) return;
      job = null;
      if (reply() === box) {
        const there = box.parts();
        kept = todo.map((t, i) => ({ ...t, text: got[i] && got[i].ok ? got[i].text : "" }))
          .filter((t) => t.text && t.text !== t.raw && there.includes(t.part) && t.part.text === t.raw);  // not what you changed meanwhile
        better = false;
        if (kept.length) swap();
        const wrong = got.find((g) => !g || !g.ok);
        if (wrong !== undefined) say((wrong && wrong.error) || "The AI couldn't do it just now. Your prompt is as it was.");
        else if (!kept.length) say("It's already clear: nothing to improve.");
      }
      changed();
    }
    return { press, state };
  }

  /* How the button is, in words. */
  const IMPROVES = { "": "Improve the prompt: clearer and better ordered, nothing left out", busy: "Improving… Click to stop", better: "Back to your own words", mine: "The improved prompt again" };

  /* What each chat's box has that isn't sent yet, its words and its files, kept on this device
     under `key`: there again when the chat is opened, also after the app was closed. */
  function drafts(key, most = 40) {
    const read = () => { try { return JSON.parse(localStorage.getItem(key) || "{}") || {}; } catch { return {}; } };

    function get(id) {
      const kept = read()[id];
      return typeof kept === "string" ? { text: kept, files: [] } : { text: "", files: [], ...kept };
    }

    function keep(id, text = "", files = []) {
      if (!id) return;
      const all = read();
      const now = String(text).trim() || files.length ? { text: String(text), files } : null;
      if (JSON.stringify(now) === JSON.stringify(all[id] || null)) return;
      delete all[id];
      if (now) all[id] = now;  // the newest is last
      try { localStorage.setItem(key, JSON.stringify(Object.fromEntries(Object.entries(all).slice(-most)))); } catch { /* full: not kept */ }
    }

    /* Words said, or files read, for a chat that was left meanwhile: after what it has. */
    function add(id, words, files = []) {
      const had = get(id), parts = split(had.text), last = parts[parts.length - 1];
      last.text = [last.text.trimEnd(), words].filter(Boolean).join(" ");
      keep(id, join(parts), [...had.files, ...files].slice(0, FILES));
    }

    /* A message that couldn't be sent, before what was typed since. */
    function back(id, message, files = []) {
      const had = get(id);
      keep(id, before(message, had.text), [...files, ...had.files].slice(0, FILES));
    }

    return { get, keep, add, back, chats: () => new Set(Object.keys(read())) };
  }

  /* ↑ in an empty box: the message before; ↓: the one after, then the empty box again (story
     313). While a recalled message is in the box as it was, ↑↓ go on through them; typing ends
     it. `list`: the earlier messages, newest first (the same one twice in a row counts once);
     `typed`: what the box has; `show(text)`: puts that in it. */
  function recall({ list, typed, show }) {
    let now = null;
    const go = (all, at) => { show(all[at]); now = { all, at, text: typed() }; };

    /* A key pressed in the box: true when it was for this. */
    function key(e) {
      if ((e.key !== "ArrowUp" && e.key !== "ArrowDown") || e.shiftKey || e.altKey || e.ctrlKey || e.metaKey || e.isComposing) return false;
      const recalling = now !== null && typed() === now.text;
      if (e.key === "ArrowUp") {
        if (!recalling && typed() !== "") return false;  // the caret moves, as in any box
        const all = recalling ? now.all : list().filter((text, n, said) => n === 0 || text !== said[n - 1]);
        const at = recalling ? now.at + 1 : 0;
        e.preventDefault();
        if (at < all.length) go(all, at);
        return true;
      }
      if (!recalling) return false;
      e.preventDefault();
      if (now.at === 0) { now = null; show(""); }
      else go(now.all, now.at - 1);
      return true;
    }

    return { key, stop() { now = null; } };
  }

  /* A message that comes back, and what was typed since, as one. */
  const before = (message, since) => (String(since || "").trim() ? `${message}\n\n${since}` : message);

  return { CHARS, FILE_CHARS, FILES, fitBox, clip, quoted, join, split, brief, attach, improver, IMPROVES, drafts, recall, before,
    filePart, source, placeOf, pickedLines, linesIn, shownPart };
})();

if (typeof window !== "undefined") window.CodohReplies = CodohReplies;
if (typeof module !== "undefined") module.exports = CodohReplies;
