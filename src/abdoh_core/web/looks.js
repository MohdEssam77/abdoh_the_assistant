/* Abdoh's looks: ready-made colours or your own, how round the corners are, how big the text is.

   A look isn't a second list of colours. The page's stylesheet has Abdoh's own, and a look turns
   their hue: each keeps its lightness (OKLCH), so what's light stays light and text stays as easy
   to read. Where a turned colour would still be too close to what's behind it, it's moved away
   until it reads. Light and dark both come from the same few numbers.

   The look is the place "look" of the layout (abdoh_core/layout.py), so undo, reset and "make it
   ocean" by voice are the layout's: { options: { colours: "ocean", own: "#3a6cf0", corners:
   "round", text: "large" } }. abdoh/looks.py has the same names; a test compares them. */
"use strict";

(() => {
  // hue: of the frame and the page; tint: how much of it (1: as green as Abdoh); accent, second,
  // voice: the hues of buttons, of the other end of Abdoh's voice, and of yours; strong: how
  // vivid those are beside Abdoh's green; deep: how much darker in dark, where a blue or a red as
  // light as the green would be a pastel
  const LOOKS = {
    abdoh: { name: "Abdoh" },
    ocean: { name: "Ocean", hue: 250, tint: 1.15, accent: 240, second: 205, voice: 48, strong: 1.35, deep: 0.05 },
    twilight: { name: "Twilight", hue: 293, tint: 1.25, accent: 298, second: 340, voice: 85, strong: 1.75, deep: 0.08 },
    raspberry: { name: "Raspberry", hue: 2, tint: 1.05, accent: 6, second: 330, voice: 85, strong: 1.75, deep: 0.08 },
    ember: { name: "Ember", hue: 42, tint: 0.95, accent: 45, second: 20, voice: 230, strong: 1.4, deep: 0.06 },
    honey: { name: "Honey", hue: 82, tint: 0.9, accent: 75, second: 45, voice: 255, strong: 1.2 },
    graphite: { name: "Graphite", hue: 260, tint: 0.16, accent: 255, second: 290, voice: 75, strong: 0.55 },
  };
  const CORNERS = { square: ["Square", 0.3], soft: ["Soft", 1], round: ["Round", 1.45] };
  const TEXT = { small: ["Small", 0.92], normal: ["Normal", 1], large: ["Large", 1.12], larger: ["Larger", 1.25] };

  // Which colours of the page turn with what
  const PAGE = ["--bg", "--panel", "--panel-2", "--field", "--hover", "--border", "--border-strong", "--text", "--muted", "--faint",
    "--frame", "--side-text", "--side-muted", "--side-faint", "--side-line", "--side-panel", "--side-panel-2"];
  const ACCENT = ["--accent", "--accent-text", "--accent-soft", "--accent-strong", "--on-accent", "--side-accent", "--side-accent-text", "--side-on-accent"];
  const SECOND = ["--accent-2", "--side-accent-2"];
  const VOICE = ["--voice", "--voice-text", "--voice-soft", "--you", "--you-text", "--side-voice"];
  const ALL = [...PAGE, ...ACCENT, ...SECOND, ...VOICE];
  // Abdoh's own hues, that the others are measured from
  const BASE = { hue: 165, accent: 163, second: 210, voice: 75 };
  // Text and what's behind it
  const READ = [["--text", "--bg"], ["--muted", "--bg"], ["--muted", "--panel"], ["--accent-text", "--panel"], ["--accent-text", "--panel-2"],
    ["--accent", "--on-accent"], ["--voice-text", "--panel"], ["--you-text", "--you"], ["--side-text", "--frame"], ["--side-muted", "--frame"],
    ["--side-accent", "--side-on-accent"]];

  /* ---------- colours ---------- */

  function parse(text) {
    text = String(text).trim();
    if (text.startsWith("#")) {
      const hex = text.length < 7 ? [...text.slice(1, 4)].map((c) => c + c).join("") : text.slice(1, 7);
      const rgb = [0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16));
      return rgb.some(Number.isNaN) ? null : [...rgb, 1];
    }
    const found = text.startsWith("rgb") ? (text.match(/[\d.]+/g) || []).map(Number) : [];
    return found.length < 3 ? null : [found[0], found[1], found[2], found.length > 3 ? found[3] : 1];
  }
  function write([r, g, b, a]) {
    const whole = [r, g, b].map((v) => Math.max(0, Math.min(255, Math.round(v))));
    return a < 1 ? `rgba(${whole.join(", ")}, ${a})` : `#${whole.map((v) => v.toString(16).padStart(2, "0")).join("")}`;
  }
  const linear = (v) => (v /= 255) <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  const shown = (v) => 255 * (v <= 0.0031308 ? v * 12.92 : 1.055 * v ** (1 / 2.4) - 0.055);

  function toLch([r, g, b]) {
    const [x, y, z] = [r, g, b].map(linear);
    const l = Math.cbrt(0.4122214708 * x + 0.5363325363 * y + 0.0514459929 * z);
    const m = Math.cbrt(0.2119034982 * x + 0.6806995451 * y + 0.1073969566 * z);
    const s = Math.cbrt(0.0883024619 * x + 0.2817188376 * y + 0.6299787005 * z);
    const A = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s;
    const B = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s;
    return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, Math.hypot(A, B), (Math.atan2(B, A) * 180 / Math.PI + 360) % 360];
  }
  function plain(L, C, H) {
    const A = C * Math.cos(H * Math.PI / 180), B = C * Math.sin(H * Math.PI / 180);
    const l = (L + 0.3963377774 * A + 0.2158037573 * B) ** 3;
    const m = (L - 0.1055613458 * A - 0.0638541728 * B) ** 3;
    const s = (L - 0.0894841775 * A - 1.291485548 * B) ** 3;
    return [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
      -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s];
  }
  /* A colour a screen can show: with less and less of the hue until it can. */
  function fromLch([L, C, H]) {
    L = Math.max(0, Math.min(1, L));
    let chroma = C;
    for (let i = 0; i < 40; i += 1) {
      const rgb = plain(L, chroma, H);
      if (rgb.every((v) => v >= -0.0005 && v <= 1.0005)) break;
      chroma *= 0.93;
    }
    return plain(L, chroma, H).map((v) => shown(Math.max(0, Math.min(1, v))));
  }
  const bright = (c) => { const [r, g, b] = c.map(linear); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  function contrast(a, b) {
    const [x, y] = [bright(a), bright(b)];
    return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
  }

  /* ---------- one look ---------- */

  /* Your own colour as a look: its hue everywhere, and a voice for you that can't be taken for
     Abdoh's (gold, or blue when the look itself is warm). */
  function own(colour) {
    const rgb = parse(colour);
    if (!rgb) return null;
    const [, chroma, hue] = toLch(rgb);
    if (chroma < 0.02) return { ...LOOKS.graphite, name: "Your own" };
    const warm = Math.abs(((hue - BASE.voice + 540) % 360) - 180) < 65;
    return { name: "Your own", hue, tint: Math.max(0.35, Math.min(1.35, chroma / 0.13)), accent: hue, second: hue + 32,
      strong: Math.max(0.5, Math.min(1.8, chroma / 0.115)), deep: hue > 90 && hue < 200 ? 0 : 0.06, voice: warm ? 250 : BASE.voice };
  }
  const lookOf = (options) => (options.colours === "own" ? own(options.own) : LOOKS[options.colours]) || LOOKS.abdoh;

  /* The page's own colours (name -> colour, as in the stylesheet) in this look. */
  function turned(colours, look) {
    if (look.hue === undefined) return { ...colours };
    const done = {};
    const turn = (names, from, to, amount, deep = 0) => {
      for (const name of names) {
        const rgb = parse(colours[name] || "");
        if (!rgb) continue;
        const [L, C, H] = toLch(rgb);
        done[name] = [...fromLch([L > 0.7 ? L - deep : L, C * amount, H + to - from]), rgb[3]];
      }
    };
    const strong = look.strong || 1;
    turn(PAGE, BASE.hue, look.hue, look.tint);
    turn(ACCENT, BASE.accent, look.accent, strong, look.deep);
    turn(SECOND, BASE.second, look.second, strong, look.deep);
    turn(VOICE, BASE.voice, look.voice, 1);
    for (const [text, back] of READ) {
      if (!done[text] || !done[back]) continue;
      const behind = done[back].slice(0, 3);
      const away = bright(behind) > 0.18 ? -0.012 : 0.012;
      for (let i = 0; i < 60 && contrast(done[text].slice(0, 3), behind) < 4.6; i += 1) {
        const [L, C, H] = toLch(done[text]);
        done[text] = [...fromLch([L + away, C, H]), done[text][3]];
      }
    }
    return Object.fromEntries(Object.entries(done).map(([name, c]) => [name, write(c)]));
  }

  /* ---------- the page ---------- */

  let now = {};
  let told = null;
  /* The options of the place "look", as the layout has them; each may be missing. */
  function wear(options) {
    now = options || {};
    const root = document.documentElement;
    for (const name of ALL) root.style.removeProperty(name);
    const css = getComputedStyle(root);
    const page = Object.fromEntries(ALL.map((name) => [name, css.getPropertyValue(name).trim()]));
    const look = lookOf(now);
    if (look.hue !== undefined) for (const [name, colour] of Object.entries(turned(page, look))) root.style.setProperty(name, colour);
    root.style.setProperty("--round", String((CORNERS[now.corners] || CORNERS.soft)[1]));
    root.style.setProperty("--text-size", String((TEXT[now.text] || TEXT.normal)[1]));
    if (told) told(root);
  }
  /* A look in small: the few colours of a picture of it, in light or dark. */
  const SMALL = {
    light: { "--frame": "#0b3d2e", "--bg": "#f5faf7", "--panel": "#ffffff", "--border-strong": "#bdd3c8", "--accent": "#0a8560", "--accent-2": "#0a93a3", "--on-accent": "#ffffff", "--voice": "#e08a00", "--you": "#ffe7b8" },
    dark: { "--frame": "#0b2e23", "--bg": "#0a1512", "--panel": "#1a2d27", "--border-strong": "#3a5a4e", "--accent": "#3fe0a5", "--accent-2": "#35c9dc", "--on-accent": "#03271a", "--voice": "#ffc163", "--you": "#39301d" },
  };
  const small = (options, dark) => turned(SMALL[dark ? "dark" : "light"], lookOf(options));

  if (typeof document !== "undefined") {
    // light or dark changed: the page's own colours are others now
    new MutationObserver(() => wear(now)).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => wear(now));
  }
  const Looks = { LOOKS, CORNERS, TEXT, wear, small, turned, own, contrast, parse, onWear: (fn) => { told = fn; }, options: () => now };
  if (typeof window !== "undefined") window.Looks = Looks;
  if (typeof module !== "undefined") module.exports = Looks;
})();
