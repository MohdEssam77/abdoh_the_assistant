/* Markdown for Codoh (the window and the phone), safely: text nodes only, never innerHTML of
   what a model wrote. parse() turns text into a plain tree of blocks (no DOM: Node tests it),
   render() turns the tree into elements. Lists nest by indentation and an ordered list keeps
   its first number (`start`), so sub-points never take the next number (ABDOH_EPIC_17.md,
   story 232). */
"use strict";

(() => {
  const ITEM = /^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$/;
  const FENCE = /^(\s*)(```+|~~~+)\s*([\w+#.-]*)/;
  /* A code block ends with as many marks as it began with, or more: ```` can show a ``` block. */
  const closes = (mark, line) => { const m = /^\s*(`{3,}|~{3,})\s*$/.exec(line); return Boolean(m) && m[1][0] === mark[0] && m[1].length >= mark.length; };
  const MAX_DEPTH = 32;
  const safeHref = (url) => {
    const clean = String(url || "").replace(/[\u0000-\u001f\u007f]+/g, "").trim();
    return /^(?:https?:\/\/|mailto:|#)/i.test(clean) ? clean : "";
  };

  const indentOf = (line) => {
    let n = 0;
    for (const ch of line) {
      if (ch === " ") n += 1;
      else if (ch === "\t") n += 4 - (n % 4);
      else break;
    }
    return n;
  };
  const dedent = (line, by) => {
    let n = 0, i = 0;
    while (i < line.length && n < by && (line[i] === " " || line[i] === "\t")) {
      n += line[i] === "\t" ? 4 - (n % 4) : 1;
      i++;
    }
    return line.slice(i);
  };
  const blank = (line) => !line || !line.trim();
  const isTableRow = (line) => /^\s*\|.*\|\s*$/.test(line);
  const isTableRule = (line) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(line) && line.includes("-");

  /* A list starting at lines[i]: its items, each with its own blocks (parsed again). */
  function parseList(lines, i, depth = 0) {
    const first = ITEM.exec(lines[i]);
    const base = indentOf(first[1]);
    const ordered = /\d/.test(first[2]);
    const list = { type: "list", ordered, start: ordered ? parseInt(first[2], 10) : 1, items: [], tight: true };
    while (i < lines.length) {
      const m = ITEM.exec(lines[i]);
      if (!m || indentOf(m[1]) < base || indentOf(m[1]) > base + 3 || /\d/.test(m[2]) !== ordered) break;
      const contentIndent = indentOf(m[1]) + m[2].length + 1;
      const body = [m[3]];
      i++;
      let inFence = null;  // the ``` or longer that began it
      while (i < lines.length) {
        const line = lines[i];
        if (inFence) {
          body.push(dedent(line, contentIndent));
          if (closes(inFence, line)) inFence = null;
          i++;
          continue;
        }
        if (blank(line)) {
          // A blank line: the item (or the list) goes on only if what comes next belongs to it.
          let j = i + 1;
          while (j < lines.length && blank(lines[j])) j++;
          if (j >= lines.length) { i = j; break; }
          const next = lines[j];
          const ni = indentOf(next);
          const nextItem = ITEM.exec(next);
          const sibling = nextItem && ni >= base && ni <= base + 3 && ni < contentIndent;
          if (sibling) {
            if (/\d/.test(nextItem[2]) === ordered) { list.tight = false; i = j; }
            break;
          }
          if (ni > base) {  // more of this item: a second paragraph, code, a nested list
            body.push("");
            i++;
            continue;
          }
          break;
        }
        const ind = indentOf(line);
        const asItem = ITEM.exec(line);
        if (asItem && ind < contentIndent) break;  // the next item, or another list
        if (ind <= base && !asItem) {
          // a "lazy" line straight after the item's text belongs to its paragraph
          if (body.length && !blank(body[body.length - 1]) && !/^\s*(#{1,6}\s|>|```|~~~|\|)/.test(line)) { body.push(line.trim()); i++; continue; }
          break;
        }
        const began = FENCE.exec(line);
        if (began) inFence = began[2];
        body.push(dedent(line, Math.min(ind, contentIndent)));
        i++;
      }
      let task = null;
      const t = /^\[([ xX])\]\s+(.*)$/.exec(body[0]);
      if (t) { task = t[1] !== " "; body[0] = t[2]; }
      list.items.push({ task, blocks: parseBlocks(body, depth + 1) });
    }
    return [list, i];
  }

  function parseBlocks(lines, depth = 0) {
    if (depth >= MAX_DEPTH) {
      const text = lines.map((l) => String(l || "").trim()).filter(Boolean).join("\n");
      return text ? [{ type: "para", text }] : [];
    }
    const blocks = [];
    let i = 0;
    while (i < lines.length) {
      const line = lines[i];
      if (blank(line)) { i++; continue; }
      const fence = FENCE.exec(line);
      if (fence) {
        const body = [];
        const ind = indentOf(fence[1]);
        i++;
        while (i < lines.length && !closes(fence[2], lines[i])) body.push(dedent(lines[i++], ind));
        i++;
        blocks.push({ type: "code", lang: fence[3] || "", text: body.join("\n") });
        continue;
      }
      if (/^\s*\$\$\s*$/.test(line)) {
        const body = [];
        i++;
        while (i < lines.length && !/^\s*\$\$\s*$/.test(lines[i])) body.push(lines[i++]);
        i++;
        blocks.push({ type: "math", text: body.join("\n") });
        continue;
      }
      const head = /^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$/.exec(line);
      if (head) { blocks.push({ type: "heading", level: head[1].length, text: head[2] }); i++; continue; }
      if (/^\s{0,3}([-*_])(\s*\1){2,}\s*$/.test(line)) { blocks.push({ type: "hr" }); i++; continue; }
      if (/^\s*>/.test(line)) {
        const quote = [];
        while (i < lines.length && /^\s*>/.test(lines[i])) quote.push(lines[i++].replace(/^\s*>\s?/, ""));
        blocks.push({ type: "quote", blocks: parseBlocks(quote, depth + 1) });
        continue;
      }
      if (isTableRow(line) && i + 1 < lines.length && isTableRule(lines[i + 1])) {
        const cells = (row) => row.trim().replace(/^\||\|$/g, "").split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, "|"));
        const header = cells(line);
        const align = cells(lines[i + 1]).map((c) => (/^:-+:$/.test(c) ? "center" : /-+:$/.test(c) ? "right" : /^:-+/.test(c) ? "left" : ""));
        i += 2;
        const rows = [];
        while (i < lines.length && isTableRow(lines[i])) rows.push(cells(lines[i++]));
        blocks.push({ type: "table", header, align, rows });
        continue;
      }
      if (ITEM.test(line)) {
        const [list, next] = parseList(lines, i, depth);
        blocks.push(list);
        i = next;
        continue;
      }
      const para = [];
      while (i < lines.length && !blank(lines[i]) && !(para.length && (FENCE.test(lines[i]) || /^\s{0,3}#{1,6}\s/.test(lines[i]) || /^\s*>/.test(lines[i]) || ITEM.test(lines[i]) || isTableRow(lines[i])))) para.push(lines[i++].trim());
      if (!para.length) para.push(lines[i++].trim());
      blocks.push({ type: "para", text: para.join("\n") });
    }
    return mend(blocks);
  }

  /* "1. Step" then "- a" "- b" written without indenting, then "2. Next": the bullets are the
     step's sub-points, and the numbers go on (models write it that way often). */
  function mend(blocks) {
    const out = [];
    for (let k = 0; k < blocks.length; k++) {
      const b = blocks[k];
      const prev = out[out.length - 1];
      const next = blocks[k + 1];
      if (b.type === "list" && !b.ordered && prev && prev.type === "list" && prev.ordered && next && next.type === "list" && next.ordered && next.start === prev.start + prev.items.length) {
        prev.items[prev.items.length - 1].blocks.push(b);
        prev.items.push(...next.items);
        prev.tight = prev.tight && next.tight;
        k++;
        continue;
      }
      if (b.type === "list" && b.ordered && prev && prev.type === "list" && prev.ordered && b.start === prev.start + prev.items.length) {
        prev.items.push(...b.items);  // the same list, split by a blank line the parser kept apart
        continue;
      }
      out.push(b);
    }
    return out;
  }

  function parse(text) {
    return parseBlocks(String(text || "").replace(/\r\n?/g, "\n").split("\n"));
  }

  /* ---------- drawing ---------- */

  function h(tag, attrs, ...children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "class") node.className = v;
      else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
      else node.setAttribute(k, v === true ? "" : String(v));
    }
    for (const c of children.flat()) if (c !== null && c !== undefined && c !== false) node.append(c.nodeType ? c : String(c));
    return node;
  }

  const KEYWORDS = new Set(("and as async await break case catch class const continue def default del delete do elif else enum except export extends false finally fn for from func function go if impl import in interface is lambda let match mod mut new nil none not null or package pass private protected pub public raise return self static struct super switch this throw true try type typeof use var void while with yield None True False").split(" "));

  function highlight(code, lang) {
    const out = document.createDocumentFragment();
    const hashComments = /^(py|python|sh|bash|shell|ps1|powershell|ruby|rb|yaml|yml|toml|r|perl|dockerfile|make|makefile|ini|cfg|conf)$/i.test(lang || "");
    const re = hashComments
      ? /(#[^\n]*|"""[\s\S]*?"""|'''[\s\S]*?'''|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|\b\d+(?:\.\d+)?\b|\b[A-Za-z_]\w*\b)/g
      : /(\/\/[^\n]*|\/\*[\s\S]*?\*\/|<!--[\s\S]*?-->|`(?:\\.|[^`\\])*`|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|\b\d+(?:\.\d+)?\b|\b[A-Za-z_$][\w$]*\b)/g;
    let at = 0;
    for (const m of String(code).matchAll(re)) {
      if (m.index > at) out.append(code.slice(at, m.index));
      const t = m[0];
      let cls = "";
      if (/^(#|\/\/|\/\*|<!--)/.test(t)) cls = "tk-c";
      else if (/^["'`]/.test(t)) cls = "tk-s";
      else if (/^\d/.test(t)) cls = "tk-n";
      else if (KEYWORDS.has(t)) cls = "tk-k";
      out.append(cls ? h("span", { class: cls }, t) : t);
      at = m.index + t.length;
    }
    if (at < code.length) out.append(code.slice(at));
    return out;
  }

  /* Inline marks: `code`, **bold**, *italic*, ~~gone~~, [links](…), bare https links. */
  function inline(text, opts = {}) {
    const out = document.createDocumentFragment();
    const re = /(`[^`\n]+`|\*\*[^*\n]+\*\*|__[^_\n]+__|~~[^~\n]+~~|(?<![\w*])\*[^*\s][^*\n]*\*|(?<!\w)_[^_\s][^_\n]*_(?!\w)|!?\[[^\]\n]*\]\((<[^>\n]+>|[^)\s]+)(?:\s+"[^"]*")?\)|<https?:\/\/[^\s<>]+>|https?:\/\/[^\s<>()]+[^\s<>().,;:!?'"])/g;
    const plain = opts.plain || ((s) => s);
    let at = 0;
    const src = String(text || "");
    for (const m of src.matchAll(re)) {
      if (m.index > at) out.append(plain(src.slice(at, m.index)));
      const t = m[0], to = (m[2] || "").replace(/^<(.*)>$/, "$1");  // (<a path with spaces.png>)
      if (t.startsWith("`")) out.append(opts.code ? opts.code(t.slice(1, -1)) : h("code", { class: "md-code" }, t.slice(1, -1)));
      else if (t.startsWith("**") || t.startsWith("__")) out.append(h("strong", {}, inline(t.slice(2, -2), opts)));
      else if (t.startsWith("~~")) out.append(h("del", {}, inline(t.slice(2, -2), opts)));
      else if (t.startsWith("*") || t.startsWith("_")) out.append(h("em", {}, inline(t.slice(1, -1), opts)));
      else if (t.startsWith("![")) {
        const alt = t.slice(2, t.indexOf("]"));
        out.append(opts.image ? opts.image(to, alt) : alt);
      } else if (t.startsWith("[")) {
        const label = t.slice(1, t.indexOf("]"));
        if (opts.link) out.append(opts.link(to, label));
        else {
          const href = safeHref(to);
          out.append(href ? h("a", { href, target: "_blank", rel: "noopener" }, label) : h("span", {}, label));
        }
      } else {
        const url = t.startsWith("<") ? t.slice(1, -1) : t;  // <https://…>: an autolink
        if (opts.link) out.append(opts.link(url, url));
        else {
          const href = safeHref(url);
          out.append(href ? h("a", { href, target: "_blank", rel: "noopener" }, url) : h("span", {}, url));
        }
      }
      at = m.index + t.length;
    }
    if (at < src.length) out.append(plain(src.slice(at)));
    return out;
  }

  const slug = (text) => String(text || "").toLowerCase().replace(/[`*_~[\]()]/g, "").trim().replace(/[^\p{L}\p{N}\s-]/gu, "").replace(/\s+/g, "-");

  function defaultCode(text, lang) {
    return h("pre", { class: "md-pre" }, h("code", {}, highlight(text, lang)));
  }

  /* opts: inline(text) for the words, code(text, lang) for code blocks, heading(level) for the
     tag of a heading (the chat starts at h3), math(text, display), doc: a whole document (ids on
     headings). */
  function render(blocks, opts = {}) {
    const frag = document.createDocumentFragment();
    const words = (text) => (opts.inline ? opts.inline(text) : inline(text, opts));
    const tagFor = opts.heading || ((level) => `h${level}`);
    for (const b of blocks) {
      if (b.type === "para") frag.append(h("p", {}, b.text.split("\n").flatMap((part, n) => (n ? [h("br"), words(part)] : [words(part)]))));
      else if (b.type === "heading") {
        const node = h(tagFor(b.level), { class: `md-h${b.level}` }, words(b.text));
        if (opts.doc) node.id = slug(b.text);
        frag.append(node);
      } else if (b.type === "code") frag.append(opts.code ? opts.code(b.text, b.lang) : defaultCode(b.text, b.lang));
      else if (b.type === "math") frag.append(opts.math ? opts.math(b.text, true) : h("pre", { class: "md-pre" }, b.text));
      else if (b.type === "hr") frag.append(h("hr"));
      else if (b.type === "quote") frag.append(h("blockquote", {}, render(b.blocks, opts)));
      else if (b.type === "table") {
        const cell = (tag, text, n) => h(tag, { style: b.align[n] ? `text-align:${b.align[n]}` : null }, words(text));
        frag.append(h("div", { class: opts.tableClass || "md-table" }, h("table", {},
          h("thead", {}, h("tr", {}, b.header.map((c, n) => cell("th", c, n)))),
          h("tbody", {}, b.rows.map((r) => h("tr", {}, r.map((c, n) => cell("td", c, n))))))));
      } else if (b.type === "list") {
        const list = h(b.ordered ? "ol" : "ul", { start: b.ordered && b.start !== 1 ? b.start : null, class: b.tight ? null : "loose" });
        for (const item of b.items) {
          const li = h("li", { class: item.task === null ? null : "task" });
          if (item.task !== null) li.append(h("span", { class: item.task ? "cx-check on md-check on" : "cx-check md-check" }));
          const [lead, ...rest] = item.blocks;
          // a tight item's first paragraph has no <p> around it
          if (lead && lead.type === "para" && b.tight) li.append(...[...render([lead], opts).childNodes[0].childNodes]);
          else if (lead) li.append(render([lead], opts));
          if (rest.length) li.append(render(rest, opts));
          list.append(li);
        }
        frag.append(list);
      }
    }
    return frag;
  }

  /* The headings of a document, for its outline. */
  function outline(blocks) {
    return blocks.filter((b) => b.type === "heading").map((b) => ({ level: b.level, text: b.text, id: slug(b.text) }));
  }

  const api = { parse, render, inline, highlight, outline, slug };
  if (typeof window !== "undefined") window.AbdohMarkdown = api;
  if (typeof module !== "undefined") module.exports = api;
})();
