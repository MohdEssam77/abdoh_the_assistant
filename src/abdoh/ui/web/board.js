/* The board (Act as page): what a role writes instead of only saying it (code, equations,
   worked steps, tables, word lists, drawings). Claude writes a little Markdown with LaTeX math;
   `parse` turns it into plain data and `render` into page elements with text only
   (never innerHTML), so nothing Claude writes can run as HTML. Math goes to KaTeX (vendor/katex,
   `trust` off; \ce{} for chemistry). Drawings (```dot, ```mermaid, ```svg) go to Graphviz,
   Mermaid or the SVG allowlist, built element by element. `Typist` writes the newest card out
   word by word, like a teacher at a whiteboard; a drawing appears whole. */
"use strict";

const Board = (() => {
  const FENCE = /^\s*```\s*([\w+#.-]*)\s*$/;
  const FENCE_END = /^\s*```\s*$/;
  const HEADING = /^\s*(#{1,4})\s+(.*)$/;
  const ITEM = /^\s*(?:([-*•])|(\d+)[.)])\s+(.*)$/;
  const TABLE = /^\s*\|/;
  const RULE = /^:?-{2,}:?$/;
  // A picture: [picture: margherita pizza] or [picture: https://...] (Abdoh finds and fetches it)
  const PICTURE = /^\s*\[picture:\s*(.+?)\s*\]\s*$/i;
  // A formula on a line of its own: $$...$$ or \[...\], or opened on this line, closed later.
  const MATH_LINE = /^\s*(?:\$\$(.+)\$\$|\\\[(.+)\\\])\s*$/;
  const MATH_OPEN = /^\s*(\$\$|\\\[)(.*)$/;
  const MATH_CLOSE = { "$$": "$$", "\\[": "\\]" };
  // Inside a line: `code`, $$display$$, \(math\), $math$ (not "$5 and $10"), **bold**, *italic*.
  const INLINE = /(`[^`]+`|(?<!\\)\$\$[^$]+\$\$|\\\(.+?\\\)|(?<!\\)\$(?!\s)[^$\n]+?(?<!\s)\$(?!\d)|\*\*[^*]+\*\*|\*[^*\s][^*]*\*)/g;

  /* A line that starts a formula of several lines: its opening ($$ or \[), else null. */
  function opensMath(line) {
    const open = MATH_OPEN.exec(line);
    if (!open || MATH_LINE.test(line) || open[2].includes(MATH_CLOSE[open[1]])) return null;
    return open[1];
  }

  /* `code`, math, **bold** and *italic* inside a line -> [{t: "text"|"code"|"math"|"b"|"i", text}] */
  function inline(text) {
    const spans = [];
    const plain = (s) => spans.push({ t: "text", text: s.replace(/\\\$/g, "$") });
    let last = 0;
    for (const found of text.matchAll(INLINE)) {
      if (found.index > last) plain(text.slice(last, found.index));
      const token = found[0];
      if (token.startsWith("`")) spans.push({ t: "code", text: token.slice(1, -1) });
      else if (token.startsWith("$$")) spans.push({ t: "math", text: token.slice(2, -2), display: true });
      else if (token.startsWith("\\(")) spans.push({ t: "math", text: token.slice(2, -2) });
      else if (token.startsWith("$")) spans.push({ t: "math", text: token.slice(1, -1) });
      else if (token.startsWith("**")) spans.push({ t: "b", text: token.slice(2, -2) });
      else spans.push({ t: "i", text: token.slice(1, -1) });
      last = found.index + token.length;
    }
    if (last < text.length) plain(text.slice(last));
    return spans;
  }

  const special = (line) => FENCE.test(line) || HEADING.test(line) || ITEM.test(line) || TABLE.test(line)
    || MATH_LINE.test(line) || opensMath(line) !== null || PICTURE.test(line);

  /* The board's text -> blocks: code, math, heading, list, table, or a paragraph (its line
     breaks kept: worked steps are often one per line). */
  function parse(text) {
    const lines = String(text || "").replace(/\r\n?/g, "\n").split("\n");
    const blocks = [];
    let i = 0;
    while (i < lines.length) {
      const line = lines[i];
      const fence = FENCE.exec(line);
      const formula = MATH_LINE.exec(line);
      const opened = opensMath(line);
      if (fence) {
        const body = [];
        for (i += 1; i < lines.length && !FENCE_END.test(lines[i]); i += 1) body.push(lines[i]);
        i += 1; // past the closing fence
        blocks.push({ type: "code", lang: fence[1] || "", text: body.join("\n") });
      } else if (PICTURE.test(line)) {
        blocks.push({ type: "picture", what: PICTURE.exec(line)[1] });
        i += 1;
      } else if (formula) {
        blocks.push({ type: "math", text: (formula[1] ?? formula[2]).trim() });
        i += 1;
      } else if (opened) {
        const close = MATH_CLOSE[opened];
        const rest = MATH_OPEN.exec(line)[2];
        const body = rest.trim() ? [rest] : [];
        for (i += 1; i < lines.length; i += 1) {
          const at = lines[i].indexOf(close);
          if (at >= 0) {
            body.push(lines[i].slice(0, at));
            break;
          }
          body.push(lines[i]);
        }
        i += 1; // past the closing line
        blocks.push({ type: "math", text: body.join("\n").trim() });
      } else if (!line.trim()) {
        i += 1;
      } else if (HEADING.test(line)) {
        const [, marks, words] = HEADING.exec(line);
        blocks.push({ type: "heading", level: marks.length, spans: inline(words.trim()) });
        i += 1;
      } else if (TABLE.test(line)) {
        const rows = [];
        for (; i < lines.length && TABLE.test(lines[i]); i += 1) {
          const cells = lines[i].trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
          if (!cells.every((c) => RULE.test(c))) rows.push(cells.map(inline));
        }
        blocks.push({ type: "table", rows });
      } else if (ITEM.test(line)) {
        // Indented points go under the item above, and a numbered list keeps its first number,
        // so sub-points never take the next number (ABDOH_EPIC_17.md, story 232).
        const head = ITEM.exec(line);
        const ordered = !head[1];
        const base = line.length - line.trimStart().length;
        const items = [];
        const subs = {};
        for (; i < lines.length; i += 1) {
          const item = ITEM.exec(lines[i]);
          if (!item) break;
          const depth = lines[i].length - lines[i].trimStart().length;
          if (depth > base && items.length) {
            const at = items.length - 1;
            (subs[at] = subs[at] || { ordered: !item[1], items: [] }).items.push(inline(item[3]));
            continue;
          }
          if (depth < base || !item[1] !== ordered) break;
          items.push(inline(item[3]));
        }
        const list = { type: "list", ordered, items };
        if (ordered && Number(head[2]) !== 1) list.start = Number(head[2]);
        if (Object.keys(subs).length) list.subs = subs;
        blocks.push(list);
      } else {
        const para = [];
        for (; i < lines.length && lines[i].trim() && !special(lines[i]); i += 1) para.push(lines[i].trimEnd());
        blocks.push({ type: "para", spans: inline(para.join("\n")) });
      }
    }
    return blocks;
  }

  /* ---------- writing it out, word by word ---------- */

  // How fast the board is written, in characters a second. Abdoh waits about as long before
  // speaking on (daemon.BOARD_CHARS_PER_SECOND), so it talks about a line once it's written.
  const CHARS_PER_SECOND = 40;
  const MAX_PAUSE_MS = 3000; // like daemon.BOARD_WAIT_MAX
  // One step of writing: a line's "## " / "- " / "1. " with its first word, a whole formula,
  // `code`, **bold** or *italic*, otherwise a word.
  const STEP = /^\s*(?:#{1,4}|[-*•]|\d+[.)])\s+\S*|`[^`]*`|(?<!\\)\$\$.+?\$\$|\\\(.+?\\\)|\\\[.+?\\\]|(?<!\\)\$(?!\s)[^$]+?(?<!\s)\$(?!\d)|\*\*[^*]+\*\*|\*[^*\s][^*]*\*|\S+/g;
  const WORD = /\S+/g;

  /* Where writing may pause (offsets into text): after a step, never inside a formula or a
     table row. A formula of several lines appears once it's closed. */
  function stops(text) {
    const cuts = [];
    let offset = 0;
    let fence = false;
    let picture = false; // inside a drawing's fence: it appears whole, once it's closed
    let mathClose = null; // inside a formula of several lines: what closes it
    for (const line of String(text || "").split("\n")) {
      const end = offset + line.length;
      const steps = (pattern) => {
        for (const m of line.matchAll(pattern)) cuts.push(offset + m.index + m[0].length);
      };
      if (mathClose) {
        if (line.includes(mathClose)) {
          mathClose = null;
          cuts.push(end);
        }
      } else if (fence) {
        if (FENCE_END.test(line)) {
          fence = false;
          cuts.push(end);
        } else if (!picture) steps(WORD);
      } else if (FENCE.test(line)) {
        fence = true;
        picture = !!DRAWINGS[FENCE.exec(line)[1].toLowerCase()];
        if (!picture) cuts.push(end); // a drawing shows nothing until it's whole
      } else if (opensMath(line)) {
        mathClose = MATH_CLOSE[opensMath(line)];
      } else if (TABLE.test(line) || MATH_LINE.test(line) || PICTURE.test(line)) {
        if (line.trim()) cuts.push(end); // a table row, a formula or a picture: whole
      } else steps(STEP);
      offset = end + 1;
    }
    return cuts;
  }

  /* Writes the newest card out step by step; draw(text) shows what's written so far. */
  class Typist {
    constructor(draw, speed = CHARS_PER_SECOND) {
      Object.assign(this, { draw, speed, id: null, text: "", at: 0, timer: null });
    }

    /* The newest card ({id, text}; null: none). live: write what's new; otherwise show it all. */
    set(card, live = true) {
      if (!card) {
        this.stop();
        Object.assign(this, { id: null, text: "", at: 0 });
        return;
      }
      if (card.id !== this.id || !card.text.startsWith(this.text.slice(0, this.at))) this.at = 0;
      Object.assign(this, { id: card.id, text: card.text });
      if (!live) {
        this.stop();
        this.at = card.text.length;
      } else if (this.timer === null) {
        this.timer = setTimeout(() => this.step(), 0); // after the page has drawn the card
      }
    }

    /* What to show of a card: all of it, unless it's the one being written. */
    shown(card) {
      return card.id === this.id ? this.text.slice(0, this.at) : card.text;
    }

    step() {
      this.timer = null;
      const next = stops(this.text).find((at) => at > this.at);
      if (next === undefined) return; // all written (or a formula isn't finished yet)
      // A drawing appears whole: then a short pause, not one as long as writing it would take.
      const wait = Math.min(((next - this.at) * 1000) / this.speed, MAX_PAUSE_MS);
      this.at = next;
      this.draw(this.text.slice(0, this.at));
      this.timer = setTimeout(() => this.step(), wait);
    }

    stop() {
      clearTimeout(this.timer);
      this.timer = null;
    }
  }

  /* ---------- on the page (text only) ---------- */

  function math(tex, display) {
    const node = document.createElement("span");
    node.className = display ? "board-math display" : "board-math";
    try {
      // trust off: no links, classes or styles from the formula; errors show in red, no throw.
      katex.render(tex, node, { displayMode: !!display, throwOnError: false, trust: false, strict: "ignore" });
    } catch (e) { // no KaTeX: the LaTeX itself
      node.textContent = tex;
    }
    return node;
  }

  function spans(tag, list) {
    const node = document.createElement(tag);
    for (const s of list) {
      if (s.t === "text") node.append(document.createTextNode(s.text));
      else if (s.t === "math") node.append(math(s.text, s.display));
      else {
        const part = document.createElement({ code: "code", b: "strong", i: "em" }[s.t]);
        part.textContent = s.text;
        node.append(part);
      }
    }
    return node;
  }

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
    } catch (e) { // older webviews: the textarea way
      const area = el("textarea", { style: "position:fixed;opacity:0" }, text);
      document.body.append(area);
      area.select();
      document.execCommand("copy");
      area.remove();
    }
    toast("Copied.");
  }

  /* ---------- drawings: Graphviz (DOT), Mermaid and Claude's own SVG ---------- */

  // Fenced blocks drawn as pictures instead of shown as code.
  const DRAWINGS = { dot: "graphviz", graphviz: "graphviz", mermaid: "mermaid", svg: "svg", chart: "chart" };
  const SVG_NS = "http://www.w3.org/2000/svg";
  // What a drawing may contain. Anything else (script, foreignObject, image, a, iframe, ...) is
  // left out, so nothing Claude writes can run or load from outside.
  const SVG_TAGS = new Set([
    "svg", "g", "defs", "title", "desc", "path", "rect", "circle", "ellipse", "line", "polyline",
    "polygon", "text", "tspan", "textPath", "marker", "linearGradient", "radialGradient", "stop",
    "clipPath", "mask", "pattern", "symbol", "use",
  ]);
  const SVG_ATTRS = new Set([
    "id", "class", "x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "rx", "ry", "fx", "fy",
    "width", "height", "viewBox", "preserveAspectRatio", "d", "points", "transform", "fill",
    "fill-opacity", "fill-rule", "stroke", "stroke-width", "stroke-opacity", "stroke-dasharray",
    "stroke-dashoffset", "stroke-linecap", "stroke-linejoin", "stroke-miterlimit", "opacity",
    "font-size", "font-family", "font-weight", "font-style", "text-anchor", "dominant-baseline",
    "alignment-baseline", "baseline-shift", "dx", "dy", "rotate", "letter-spacing", "word-spacing",
    "text-decoration", "marker-start", "marker-mid", "marker-end", "markerWidth", "markerHeight",
    "refX", "refY", "orient", "markerUnits", "offset", "stop-color", "stop-opacity",
    "gradientUnits", "gradientTransform", "spreadMethod", "clip-path", "clipPathUnits",
    "clip-rule", "mask", "maskUnits", "maskContentUnits", "patternUnits", "patternContentUnits",
    "patternTransform", "visibility", "display", "vector-effect", "pathLength", "startOffset",
    "textLength", "lengthAdjust", "style", "href", "xlink:href", "role", "version", "overflow",
    "color", "paint-order", "shape-rendering", "text-rendering",
  ]);
  const BAD_VALUE = /\\|javascript:|vbscript:|data:|expression\s*\(|@import|url\s*\(\s*(?!['"]?#)/i;

  /* May a drawing have this element? <style> only from Graphviz or Mermaid (they style their
     own drawings), never from Claude's SVG. */
  function svgAllowed(tag, trusted = false) {
    return SVG_TAGS.has(tag) || (trusted && tag === "style");
  }

  /* May this attribute stay? Links only inside the drawing (#id), no events, no outside URLs. */
  function attrAllowed(name, value) {
    const lower = name.toLowerCase();
    if (lower.startsWith("on")) return false;
    if (!SVG_ATTRS.has(name) && !lower.startsWith("aria-")) return false;
    if ((lower === "href" || lower === "xlink:href") && !String(value).startsWith("#")) return false;
    return !BAD_VALUE.test(String(value));
  }

  /* A copy of an SVG tree with only what's allowed, built element by element (never as HTML). */
  function cleanSvg(node, trusted = false) {
    const tag = node.localName;
    if (!svgAllowed(tag, trusted)) return null;
    if (tag === "style") {
      const css = node.textContent || "";
      if (BAD_VALUE.test(css)) return null;
      const style = document.createElementNS(SVG_NS, "style");
      style.textContent = css;
      return style;
    }
    const copy = document.createElementNS(SVG_NS, tag);
    for (const a of Array.from(node.attributes || [])) {
      if (a.name.startsWith("xmlns") || !attrAllowed(a.name, a.value)) continue;
      if (a.name === "xlink:href") copy.setAttributeNS("http://www.w3.org/1999/xlink", "xlink:href", a.value);
      else copy.setAttribute(a.name, a.value);
    }
    for (const child of Array.from(node.childNodes)) {
      if (child.nodeType === 3) copy.append(document.createTextNode(child.nodeValue));
      else if (child.localName === "switch") {  // a journey's words: HTML, or the same as text
        const text = Array.from(child.children).find((c) => c.localName === "text");
        const kept = text && cleanSvg(text, trusted);
        if (kept) { kept.removeAttribute("class"); copy.append(kept); }  // (its class fills it like the box)
      } else if (child.nodeType === 1) {
        const kept = cleanSvg(child, trusted);
        if (kept) copy.append(kept);
      }
    }
    return copy;
  }

  const scripts = {};
  /* Load a library from vendor/ the first time a drawing needs it (they're big). */
  function load(src) {
    scripts[src] = scripts[src] || new Promise((resolve, reject) => {
      const tag = document.createElement("script");
      tag.src = src;
      tag.onload = resolve;
      tag.onerror = () => reject(new Error(`Couldn't load ${src}`));
      document.head.append(tag);
    });
    return scripts[src];
  }

  let viz = null;
  let mermaidReady = null;
  let drawings = 0;

  function parseSvg(text) {
    const doc = new DOMParser().parseFromString(text, "image/svg+xml"); // inert: nothing runs
    const root = doc.documentElement;
    if (!root || root.localName !== "svg" || doc.getElementsByTagName("parsererror").length) {
      throw new Error("That isn't a drawing (SVG).");
    }
    return root;
  }

  /* A drawing's text -> a clean <svg> element. Throws if it can't be drawn. */
  /* ---------- charts: ```chart with a little JSON (story 188) ----------
     {"type": "bar" | "line" | "pie", "title", "labels": [...], "series": [{"name", "values"}],
      "unit"}. `chartModel` is plain data (tested in Node); `chartSvg` builds it element by
     element. Colours: the validated reference palette (light steps: drawings sit on white
     paper), in fixed order; a legend from two series on; each mark has a tooltip (<title>). */
  const CHART_COLOURS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];
  const CHART_TEXT = "#191919";
  const CHART_MUTED = "#666666";
  const CHART_GRID = "#e6e6e6";

  function niceMax(value) {
    if (!(value > 0)) return 1;
    const power = 10 ** Math.floor(Math.log10(value));
    const step = [1, 2, 2.5, 5, 10].find((m) => m * power >= value) || 10;
    return step * power;
  }

  function number(value, unit) {
    const n = Number(value);
    const text = Math.abs(n) >= 1000 ? n.toLocaleString("en-US", { maximumFractionDigits: 1 })
      : String(Math.round(n * 100) / 100);
    return unit ? `${text} ${unit}` : text;
  }

  function cut(text, length) {
    const s = String(text ?? "");
    return s.length > length ? `${s.slice(0, length - 1)}…` : s;
  }

  function chartModel(spec) {
    if (!spec || typeof spec !== "object") throw new Error("A chart needs its data.");
    const type = ["bar", "line", "pie"].includes(spec.type) ? spec.type : "bar";
    const labels = (Array.isArray(spec.labels) ? spec.labels : []).slice(0, 40).map(String);
    let series = (Array.isArray(spec.series) ? spec.series : [])
      .filter((s) => s && Array.isArray(s.values)).slice(0, 8)
      .map((s, i) => ({ name: String(s.name ?? `Series ${i + 1}`), values: s.values.slice(0, labels.length || 40).map(Number), colour: CHART_COLOURS[i] }));
    if (!series.length) throw new Error("A chart needs at least one series of numbers.");
    const count = labels.length || Math.max(...series.map((s) => s.values.length));
    if (!count) throw new Error("A chart needs at least one number.");
    const names = labels.length ? labels : Array.from({ length: count }, (_, i) => String(i + 1));
    const unit = spec.unit ? String(spec.unit) : "";
    const title = spec.title ? String(spec.title) : "";
    const items = [];
    const W = 600;
    let top = title ? 34 : 12;
    if (title) items.push({ tag: "text", attrs: { x: 12, y: 22, "font-size": 15, "font-weight": 600, fill: CHART_TEXT }, text: cut(title, 70) });

    if (type === "pie") {
      const values = series[0].values.map((v) => Math.max(0, v || 0));
      const total = values.reduce((a, b) => a + b, 0) || 1;
      const slices = values.slice(0, 8);
      const cx = 150, cy = top + 120, r = 105, hole = 58;
      let angle = -Math.PI / 2;
      slices.forEach((v, i) => {
        const sweep = (v / total) * Math.PI * 2;
        if (sweep <= 0) return;
        const end = angle + Math.min(sweep, Math.PI * 2 - 0.0001);
        const big = sweep > Math.PI ? 1 : 0;
        const p = (a, rad) => `${(cx + rad * Math.cos(a)).toFixed(2)} ${(cy + rad * Math.sin(a)).toFixed(2)}`;
        const d = `M ${p(angle, r)} A ${r} ${r} 0 ${big} 1 ${p(end, r)} L ${p(end, hole)} A ${hole} ${hole} 0 ${big} 0 ${p(angle, hole)} Z`;
        const share = Math.round((v / total) * 100);
        items.push({ tag: "path", attrs: { d, fill: CHART_COLOURS[i], stroke: "#ffffff", "stroke-width": 2 }, title: `${names[i]}: ${number(v, unit)} (${share}%)` });
        items.push({ tag: "rect", attrs: { x: 300, y: top + 22 + i * 26, width: 12, height: 12, rx: 3, fill: CHART_COLOURS[i] } });
        items.push({ tag: "text", attrs: { x: 320, y: top + 33 + i * 26, "font-size": 13, fill: CHART_TEXT }, text: `${cut(names[i], 28)}  ${share}%` });
        angle += sweep;
      });
      return { width: W, height: top + 250, items };
    }

    if (series.length > 1) {  // the legend, in one row above the plot
      let x = 12;
      series.forEach((s) => {
        items.push({ tag: "rect", attrs: { x, y: top + 2, width: 12, height: 12, rx: 3, fill: s.colour } });
        items.push({ tag: "text", attrs: { x: x + 18, y: top + 12, "font-size": 12.5, fill: CHART_TEXT }, text: cut(s.name, 24) });
        x += 34 + Math.min(24, s.name.length) * 7;
      });
      top += 26;
    }
    if (unit) top += 18;  // the unit gets its own row above the numbers
    const all = series.flatMap((s) => s.values).filter((v) => Number.isFinite(v));
    const high = niceMax(Math.max(0, ...all));
    const low = Math.min(0, ...all) < 0 ? -niceMax(-Math.min(...all)) : 0;
    const left = 56, right = W - 16, bottom = top + 220;
    const y = (v) => bottom - ((v - low) / (high - low)) * (bottom - top - 8);
    for (let i = 0; i <= 4; i += 1) {  // a recessive grid, with its numbers
      const v = low + ((high - low) * i) / 4;
      items.push({ tag: "line", attrs: { x1: left, x2: right, y1: y(v), y2: y(v), stroke: v === 0 ? "#bdbdbd" : CHART_GRID, "stroke-width": 1 } });
      items.push({ tag: "text", attrs: { x: left - 8, y: y(v) + 4, "font-size": 11, fill: CHART_MUTED, "text-anchor": "end" }, text: number(v) });
    }
    const band = (right - left) / count;
    const every = Math.ceil(count / 12);  // at most 12 names under the axis
    names.forEach((name, i) => {
      if (i % every) return;
      items.push({ tag: "text", attrs: { x: left + band * (i + 0.5), y: bottom + 18, "font-size": 11.5, fill: CHART_MUTED, "text-anchor": "middle" }, text: cut(name, Math.max(4, Math.floor((band * every) / 7))) });
    });
    if (type === "bar") {
      const gap = 2;
      const width = Math.max(3, Math.min(32, (band * 0.72) / series.length - gap));
      const group = series.length * (width + gap) - gap;
      series.forEach((s, j) => s.values.forEach((v, i) => {
        if (!Number.isFinite(v)) return;
        const x = left + band * (i + 0.5) - group / 2 + j * (width + gap);
        const y0 = y(0), y1 = y(v);
        const h = Math.abs(y0 - y1);
        const r = Math.min(4, width / 2, h);
        const up = v >= 0;
        const tip = y1;  // the data end is rounded, the baseline end square
        const d = up
          ? `M ${x} ${y0} V ${tip + r} Q ${x} ${tip} ${x + r} ${tip} H ${x + width - r} Q ${x + width} ${tip} ${x + width} ${tip + r} V ${y0} Z`
          : `M ${x} ${y0} V ${tip - r} Q ${x} ${tip} ${x + r} ${tip} H ${x + width - r} Q ${x + width} ${tip} ${x + width} ${tip - r} V ${y0} Z`;
        items.push({ tag: "path", attrs: { d, fill: s.colour }, title: `${series.length > 1 ? `${s.name}, ` : ""}${names[i]}: ${number(v, unit)}` });
      }));
    } else {
      series.forEach((s) => {
        const points = s.values.map((v, i) => (Number.isFinite(v) ? [left + band * (i + 0.5), y(v)] : null)).filter(Boolean);
        items.push({ tag: "polyline", attrs: { points: points.map((p) => p.map((n) => n.toFixed(1)).join(",")).join(" "), fill: "none", stroke: s.colour, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" } });
        s.values.forEach((v, i) => {
          if (!Number.isFinite(v)) return;
          items.push({ tag: "circle", attrs: { cx: left + band * (i + 0.5), cy: y(v), r: 4, fill: s.colour, stroke: "#ffffff", "stroke-width": 2 }, title: `${series.length > 1 ? `${s.name}, ` : ""}${names[i]}: ${number(v, unit)}` });
        });
      });
    }
    if (unit) items.push({ tag: "text", attrs: { x: left - 8, y: top - 8, "font-size": 11, fill: CHART_MUTED, "text-anchor": "end" }, text: unit });
    return { width: W, height: bottom + 30, items };
  }

  function chartSvg(text) {
    let spec;
    try { spec = JSON.parse(text); } catch (e) { throw new Error("That chart's data isn't JSON."); }
    const model = chartModel(spec);
    const root = document.createElementNS(SVG_NS, "svg");
    root.setAttribute("viewBox", `0 0 ${model.width} ${model.height}`);
    root.setAttribute("width", String(model.width));
    root.setAttribute("role", "img");
    root.setAttribute("font-family", "Segoe UI, Arial, sans-serif");
    for (const item of model.items) {
      const node = document.createElementNS(SVG_NS, item.tag);
      for (const [name, value] of Object.entries(item.attrs)) node.setAttribute(name, String(value));
      if (item.text != null) node.textContent = item.text;
      if (item.title) {
        const tip = document.createElementNS(SVG_NS, "title");
        tip.textContent = item.title;
        node.append(tip);
      }
      root.append(node);
    }
    return root;
  }

  async function draw(kind, text) {
    if (kind === "chart") return chartSvg(text);
    if (kind === "graphviz") {
      await load("vendor/viz/viz-global.js");
      viz = viz || Viz.instance();
      const svg = (await viz).renderSVGElement(text);
      return cleanSvg(svg, true);
    }
    if (kind === "mermaid") {
      await load("vendor/mermaid/mermaid.min.js");
      mermaidReady = mermaidReady || Promise.resolve(mermaid.initialize({
        startOnLoad: false, securityLevel: "strict", theme: "default", htmlLabels: false,
        flowchart: { htmlLabels: false }, fontFamily: "Segoe UI, Arial, sans-serif",
      }));
      await mermaidReady;
      drawings += 1;
      const { svg } = await mermaid.render(`board-mermaid-${drawings}`, text);
      return cleanSvg(parseSvg(svg), true);
    }
    const root = cleanSvg(parseSvg(text), false);
    if (!root) throw new Error("That isn't a drawing (SVG).");
    const box = (root.getAttribute("viewBox") || "").split(/[\s,]+/).map(Number);
    if (!root.getAttribute("width") && box.length === 4 && box[2] > 0) {
      // only a viewBox: a size of its own, not the board's whole width
      root.setAttribute("width", String(Math.min(Math.round(box[2] * 1.6), 640)));
    }
    return root;
  }

  // Drawn already (the card is drawn again at every step of writing): text -> <svg> or error.
  const drawn = new Map();

  function drawing(b) {
    const kind = DRAWINGS[b.lang.toLowerCase()];
    const label = { graphviz: "Graphviz", mermaid: "Mermaid", svg: "Drawing", chart: "Chart" }[kind];
    const source = document.createElement("code");
    source.textContent = b.text;
    const pre = el("pre", { hidden: true }, source);
    const paper = el("div", { class: "board-paper" }, el("span", { class: "board-note" }, "Drawing…"));
    const toggle = el("button", { class: "btn small", type: "button", onclick: () => {
      pre.hidden = !pre.hidden;
      toggle.textContent = pre.hidden ? "Show the code" : "Hide the code";
    } }, "Show the code");
    const box = el("div", { class: "board-code board-drawing" },
      el("div", { class: "board-code-head" }, el("span", {}, label), toggle), paper, pre);
    if (!b.text.trim()) return box;
    const key = `${kind}\n${b.text}`;
    const show = (result) => {
      if (result instanceof Error) {
        paper.replaceChildren(el("span", { class: "board-note" }, "Couldn't draw this, so here's its code."));
        pre.hidden = false;
        toggle.textContent = "Hide the code";
      } else paper.replaceChildren(result.cloneNode(true));
    };
    box.dataset.key = key;
    box.fill = show;
    const known = drawn.get(key);
    if (known) show(known);
    else if (!drawn.has(key)) {
      drawn.set(key, null); // being drawn: every copy of the card waits for the same result
      draw(kind, b.text)
        .catch((e) => (e instanceof Error ? e : new Error(String(e))))
        .then((result) => {
          drawn.set(key, result);
          for (const other of document.querySelectorAll(".board-drawing")) {
            if (other.dataset.key === key && other.fill) other.fill(result);
          }
          if (!box.isConnected) show(result);
        });
    }
    return box;
  }

  /* ---------- pictures: found by Abdoh, shown with their credit ---------- */

  function picture(b) {
    const figure = el("figure", { class: "board-picture" });
    figure.dataset.what = b.what;
    const link = /^https?:\/\//i.test(b.what);
    figure.fill = (p) => {
      if (!p) {
        figure.replaceChildren(el("div", { class: "board-note" }, link ? "Getting the picture…" : `Finding a picture of ${b.what}…`));
      } else if (p.ok) {
        // an AI picture's credit says "Made by AI"; it's kept in Pictures › Abdoh, so it can open
        const kept = p.ai && p.saved && typeof call === "function";
        const open = async (name) => {
          const result = await call(name, p.saved);
          if (result && !result.ok) toast(result.error, true);
        };
        figure.replaceChildren(el("img", { src: p.src, alt: p.title || b.what }),
          el("figcaption", {}, p.credit,
            kept ? el("span", { class: "board-picture-actions" },
              el("button", { class: "btn small", type: "button", onclick: () => open("open_ai_picture") }, "Open"),
              el("button", { class: "btn small", type: "button", onclick: () => open("show_ai_picture") }, "Show in folder")) : null));
      } else {
        figure.replaceChildren(el("div", { class: "board-note" }, p.error || "No picture."));
      }
    };
    const known = typeof App !== "undefined" && App.boardPictures ? App.boardPictures[b.what] : null;
    figure.fill(known || null);
    return figure;
  }

  function block(b) {
    if (b.type === "picture") return picture(b);
    if (b.type === "code" && DRAWINGS[b.lang.toLowerCase()]) return drawing(b);
    if (b.type === "code") {
      const code = document.createElement("code");
      code.textContent = b.text;
      return el("div", { class: "board-code" },
        el("div", { class: "board-code-head" }, el("span", {}, b.lang || "code"),
          el("button", { class: "btn small", onclick: () => copyText(b.text) }, "Copy")),
        el("pre", {}, code));
    }
    if (b.type === "math") return math(b.text, true);
    if (b.type === "heading") return spans(b.level <= 2 ? "h3" : "h4", b.spans);
    if (b.type === "list") {
      const list = el(b.ordered ? "ol" : "ul", {}, b.items.map((item, n) => {
        const li = spans("li", item);
        const sub = (b.subs || {})[n];
        if (sub) li.append(el(sub.ordered ? "ol" : "ul", {}, sub.items.map((s) => spans("li", s))));
        return li;
      }));
      if (b.start) list.setAttribute("start", String(b.start));
      return list;
    }
    if (b.type === "table") {
      const [head, ...rows] = b.rows;
      return el("div", { class: "board-table" }, el("table", {},
        head ? el("thead", {}, el("tr", {}, head.map((cell) => spans("th", cell)))) : null,
        el("tbody", {}, rows.map((row) => el("tr", {}, row.map((cell) => spans("td", cell)))))));
    }
    return spans("p", b.spans);
  }

  function render(text) {
    return el("div", { class: "board-item" }, parse(text).map(block));
  }

  /* Which cards a PDF of the board holds. In a role: its board. On the laptop, outside a
     role: the chat's newest card (story 206). For the phone: what the phone shows, its board
     (a reply asked from the phone goes there, never into the laptop's chat): the newest card
     when asked in words, the whole board from its Save as PDF; with nothing on it, the
     chat's newest card (shown on the laptop). */
  function pdfCards({ board = [], chat = [], role = "", only = null, phone = false, newest = false } = {}) {
    if (only) return [only];
    if (role) return board;
    if (phone && board.length) return newest ? [board[board.length - 1]] : board;
    return chat.length ? [chat[chat.length - 1]] : board;
  }

  return { parse, render, pdfCards, stops, Typist, CHARS_PER_SECOND, svgAllowed, attrAllowed, DRAWINGS, chartModel, draw };
})();

if (typeof module !== "undefined") module.exports = Board; // tests run parse() in Node
