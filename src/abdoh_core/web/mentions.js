/* @ mentions of the project's files and folders in Codoh's message box (ABDOH_EPIC_17.md,
   story 236): the token being typed, the picker's ranking, and where the mentions are (for the
   highlight behind the box and the chips). Codoh's window and the phone share it. */
"use strict";

const CodohMentions = (() => {
  // "@" at the start or after a space or an opening bracket/quote, then no spaces.
  const TOKEN = /(^|[\s([{"'`])@([^\s@`"'<>|]*)/g;

  /* The @token the caret is in (or right after): {start (of "@"), end, query}, or null. */
  function tokenAt(value, caret) {
    const before = value.slice(0, caret);
    const m = /(?:^|[\s([{"'`])@([^\s@`"'<>|]*)$/.exec(before);
    if (!m) return null;
    const start = caret - m[1].length - 1;
    const after = /^[^\s@`"'<>|]*/.exec(value.slice(caret))[0];
    return { start, end: caret + after.length, query: m[1] };
  }

  /* How well `query` fits `path` (higher is better), or -1. The file's name counts most;
     letters in order with gaps ("gtps" finds gitops.py) count least. */
  function score(query, path) {
    const q = query.toLowerCase().replace(/\\/g, "/");
    const p = path.toLowerCase();
    const bare = p.endsWith("/") ? p.slice(0, -1) : p;
    const base = bare.slice(bare.lastIndexOf("/") + 1);
    if (!q) return 0;
    if (q.includes("/")) {
      if (p.startsWith(q)) return 900 - p.length;
      if (p.includes(q)) return 700 - p.length;
    } else {
      if (base === q || base.split(".")[0] === q) return 1000 - p.length;
      if (base.startsWith(q)) return 950 - p.length;
      if (base.includes(q)) return 800 - p.length;
      if (p.includes(q)) return 600 - p.length;
    }
    // in order, with gaps: fewer, shorter gaps and starts of words score more
    let at = 0, gaps = 0, bonus = 0, last = -2;
    for (const ch of q) {
      const found = p.indexOf(ch, at);
      if (found < 0) return -1;
      if (found !== last + 1) gaps += 1;
      const prev = p[found - 1];
      if (found === 0 || prev === "/" || prev === "_" || prev === "-" || prev === ".") bonus += 6;
      last = found;
      at = found + 1;
    }
    return 300 + bonus - gaps * 12 - p.length / 4;
  }

  /* The picker's list: entries {path, kind, state}; `boost` (path -> points) puts changed and
     recently opened files first. Without a query: the boosted ones, then the top level. */
  function rank(query, entries, boost = {}, limit = 40) {
    const found = [];
    for (const e of entries) {
      let s = score(query, e.path);
      if (s < 0) continue;
      s += boost[e.path] || 0;
      if (!query) s -= (e.path.replace(/\/$/, "").split("/").length - 1) * 20 + (e.kind === "folder" ? 0 : 1);
      found.push([s, e]);
    }
    found.sort((a, b) => b[0] - a[0] || a[1].path.localeCompare(b[1].path));
    return found.slice(0, limit).map((x) => x[1]);
  }

  /* The mentions in `text` that name a known path (`known(path)` says): {start, end, path,
     start/end lines}. A range "@a.py:3-9" names a.py. */
  function spans(text, known) {
    const out = [];
    TOKEN.lastIndex = 0;
    let m;
    while ((m = TOKEN.exec(text))) {
      let raw = m[2].replace(/[.,;!?)\]}]+$/, "");
      const range = /^(.*?):(\d+)(?:-(\d+))?$/.exec(raw);
      const path = range ? range[1] : raw.replace(/:$/, "");
      if (!range) raw = path;
      if (!path || !known(path)) continue;
      const start = m.index + m[1].length;
      out.push({ start, end: start + 1 + raw.length, path,
        from: range ? Number(range[2]) : 0, to: range ? Number(range[3] || range[2]) : 0 });
    }
    return out;
  }

  /* The mention for a path (and lines): "@src/a.py", "@docs/", "@src/a.py:10-40". */
  function token(path, from = 0, to = 0) {
    if (!from) return `@${path}`;
    return `@${path}:${from}${to && to !== from ? `-${to}` : ""}`;
  }

  /* A link in the Markdown file `from` ("docs/guide.md"): {path, hash} of the project file it
     opens ("../README.md#setup" -> README.md, "setup"), {hash} for "#setup" in the same file,
     or null for a link out (https:, mailto:) or one that leaves the project. */
  function resolveLink(from, href) {
    const raw = String(href || "").trim();
    if (!raw || /^[a-z][a-z0-9+.-]*:/i.test(raw) || raw.startsWith("//")) return null;
    const cut = raw.indexOf("#");
    let target = cut < 0 ? raw : raw.slice(0, cut);
    try { target = decodeURI(target); } catch (e) { /* as written */ }
    target = target.split("?")[0];
    const hash = cut < 0 ? "" : raw.slice(cut + 1);
    if (!target) return { path: from, hash };
    const parts = target.startsWith("/") ? [] : String(from || "").split("/").slice(0, -1);
    for (const part of target.split("/")) {
      if (!part || part === ".") continue;
      if (part === "..") { if (!parts.length) return null; parts.pop(); } else parts.push(part);
    }
    return parts.length ? { path: parts.join("/"), hash } : null;
  }

  /* A file as git names it, from its repository's top folder, for a chat in `folder`: from
     there when it's in it, else its full path. No `top`: the repository begins at `folder`. */
  function fromTop(path, top, folder) {
    if (!top) return path;
    const here = `${folder.replace(/\\/g, "/").replace(/\/+$/, "")}/`;
    const full = `${top}/${path}`;
    return full.toLowerCase().startsWith(here.toLowerCase()) ? full.slice(here.length) : full;
  }

  /* A photo or a drawing, by its name: shown as a picture, not as text. */
  const isVideo = (path) => /\.(mp4|m4v|mov|webm|mkv|ogv|avi|wmv|mpe?g|flv|3gp)$/i.test(String(path || ""));  // the last ones only open in their own app
  const isPicture = (path) => /\.(a?png|jpe?g|jfif|gif|webp|avif|svg|bmp|ico|tiff?|tga|psd|p[pgb]m|jp2|dds|icns|hei[cf])$/i.test(String(path || ""));

  /* A diff's lines, without the ones that name the file (--- a/x, +++ b/x, index …). Those only
     stand before a part (@@): inside one, "--- x" is the removed line "-- x" (SQL has many) and
     "+++i;" the new line "++i;". */
  function diffLines(text) {
    const lines = String(text || "").split("\n");
    let head = true;
    return lines.filter((line, i) => {
      if (line.startsWith("@@")) head = false;
      else if (line.startsWith("diff ") || (line.startsWith("--- ") && /^\+\+\+ /.test(lines[i + 1]) && /^@@/.test(lines[i + 2]))) head = true;
      return !head || !/^(---|\+\+\+|diff |index )/.test(line);
    });
  }

  /* [lines added, lines removed] in a diff. */
  const diffCounts = (text) => diffLines(text).reduce(([a, r], line) => [a + (line[0] === "+"), r + (line[0] === "-")], [0, 0]);

  /* A changed picture as it was and as it is; a click shows both as wide as the panel. */
  function beforeNow({ before, now }, { el, cls, size }) {
    const one = (word, p) => (p ? el("figure", {}, el("figcaption", {}, el("b", {}, word), p.size ? ` ${size(p.size)}` : ""),
      p.url ? el("img", { src: p.url, alt: word, draggable: "false" }) : el("p", {}, p.error)) : null);
    const box = el("div", { class: `${cls}-pair`, onclick: () => box.classList.toggle("wide") },
      one(now ? "Before" : "Deleted", before), one(before ? "Now" : "New", now));
    return box;
  }

  return { tokenAt, score, rank, spans, token, resolveLink, fromTop, isPicture, isVideo, diffLines, diffCounts, beforeNow };
})();

if (typeof window !== "undefined") window.CodohMentions = CodohMentions;
if (typeof module !== "undefined") module.exports = CodohMentions;
