/* Your saved prompts (ABDOH_EPIC_27.md): which ones a project has, and the {words in braces} in
   them, the places you fill in. Codoh's window and the phone share it. */
"use strict";

const CodohPrompts = (() => {
  // {the file}: words only, so {"a": 1}, { x } and ${name} in code stay as they are
  const BLANK = /(?<!\$)\{(\p{L}[\p{L}\p{N} _'’-]{0,39})\}/gu;

  const folderKey = (path) => String(path || "").replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase();

  /* This project's, then the ones for everywhere. */
  function forFolder(all, folder) {
    const here = folderKey(folder);
    const own = all.filter((p) => p.project && folderKey(p.project) === here);
    return [...own, ...all.filter((p) => !p.project)];
  }

  /* What there is to fill in, each once. */
  const blanks = (text) => [...new Set([...String(text || "").matchAll(BLANK)].map((m) => m[1]))];

  /* The next of the blanks `names` from `from` on: {start, end}, or null. */
  function next(text, names, from = 0) {
    const m = [...String(text || "").matchAll(BLANK)].find((x) => x.index >= from && names.includes(x[1]));
    return m ? { start: m.index, end: m.index + m[0].length } : null;
  }

  /* The text with the blanks filled in: `values` {name: what}; one that's empty stays. */
  const fill = (text, values) => String(text || "").replace(BLANK, (all, name) => values[name] || all);

  return { forFolder, blanks, next, fill };
})();

if (typeof window !== "undefined") window.CodohPrompts = CodohPrompts;
if (typeof module !== "undefined") module.exports = CodohPrompts;
