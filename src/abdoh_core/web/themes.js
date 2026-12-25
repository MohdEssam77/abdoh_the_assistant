/* Codoh's colour themes, for its window and its phone app. "system", "dark" and "light" are the
   colours in app.css; the others set the same CSS variables. codoh/themes.py knows each one's
   name, whether it's dark and its background (the window's title bar): a test keeps the two in
   step. */
"use strict";

(() => {
  const LIST = [
    {
      id: "dark", name: "Indigo Night", dark: true,
      bg: "#100f1c", panel: "#1a182a", panel2: "#242138", border: "#2a2742", strong: "#454068",
      text: "#f1effc", muted: "#aca7cb", faint: "#817ca2",
      accent: "#8f80ff", accent2: "#3fb6ff", accentText: "#bab0ff", onAccent: "#120a36",
      brand: ["#6748fb", "#0f6cd4"], code: "#0b0a15", tokens: ["#c3a6ff", "#9be8b4", "#ffb27d"],
    },
    {
      id: "abdoh-dark", name: "Abdoh Night", dark: true,
      bg: "#0a1512", panel: "#12211c", panel2: "#1a2d27", border: "#1e322b", strong: "#315046",
      text: "#e9f6f0", muted: "#9dbbaf", faint: "#75958a",
      accent: "#3fe0a5", accent2: "#35c9dc", accentText: "#7cf0c6", onAccent: "#03271a",
      brand: ["#0a8058", "#0a7886"], code: "#060e0b", tokens: ["#5eead4", "#ffc163", "#7dd3fc"],
    },
    {
      id: "neon", name: "Neon Sunset", dark: true,
      bg: "#170f2e", panel: "#20163f", panel2: "#2a1d51", border: "#392866", strong: "#513b8c",
      text: "#f6efff", muted: "#b9a8dc", faint: "#8a78b3",
      accent: "#ff6ec7", accent2: "#ff9f5a", accentText: "#ff9ad8", onAccent: "#330621",
      brand: ["#b3268a", "#c2410c"], code: "#100922", tokens: ["#ff7edb", "#72f1b8", "#fede5d"],
    },
    {
      id: "ocean", name: "Deep Ocean", dark: true,
      bg: "#061923", panel: "#0b2431", panel2: "#103040", border: "#184253", strong: "#245c72",
      text: "#e4f5fa", muted: "#8fb6c4", faint: "#628b9a",
      accent: "#22d3ee", accent2: "#38bdf8", accentText: "#67e8f9", onAccent: "#042430",
      brand: ["#0e7490", "#1d4ed8"], code: "#041219", tokens: ["#7dd3fc", "#5eead4", "#ffb38a"],
    },
    {
      id: "ember", name: "Ember", dark: true,
      bg: "#1b110d", panel: "#261813", panel2: "#32201a", border: "#452d24", strong: "#614134",
      text: "#fbeee6", muted: "#c9a898", faint: "#947463",
      accent: "#ff8f4d", accent2: "#f9556d", accentText: "#ffb085", onAccent: "#351103",
      brand: ["#c2410c", "#be123c"], code: "#130b08", tokens: ["#ff9472", "#ffd166", "#9ad1a3"],
    },
    {
      id: "light", name: "Indigo Day", dark: false,
      bg: "#f8f7fe", panel: "#ffffff", panel2: "#eeebfb", border: "#e2dff4", strong: "#c8c3e8",
      text: "#16132b", muted: "#575279", faint: "#7b76a0",
      accent: "#5a3df0", accent2: "#0a7bdc", accentText: "#4a2fd8", onAccent: "#ffffff",
      brand: ["#5a3df0", "#0f6cd4"], code: "#15122a", tokens: ["#c3a6ff", "#9be8b4", "#ffb27d"],
    },
    {
      id: "abdoh-light", name: "Abdoh Day", dark: false,
      bg: "#f5faf7", panel: "#ffffff", panel2: "#e8f2ed", border: "#dbe8e1", strong: "#bdd3c8",
      text: "#0a2019", muted: "#47635a", faint: "#6b857a",
      accent: "#0a8560", accent2: "#0a93a3", accentText: "#066a4b", onAccent: "#ffffff",
      brand: ["#0a8058", "#0a7886"], code: "#0c1d17", tokens: ["#5eead4", "#ffc163", "#7dd3fc"],
    },
    {
      id: "blossom", name: "Cherry Blossom", dark: false,
      bg: "#fdf0f5", panel: "#fffafc", panel2: "#fae1eb", border: "#f3cfde", strong: "#e5adc4",
      text: "#2d1320", muted: "#7c4b62", faint: "#a97f92",
      accent: "#c2256b", accent2: "#8b3fc4", accentText: "#a31b58", onAccent: "#ffffff",
      brand: ["#c2256b", "#8b3fc4"], code: "#2a1020", tokens: ["#ff9ac8", "#b8e6a3", "#d5b3ff"],
    },
    {
      id: "citrus", name: "Citrus", dark: false,
      bg: "#fdf6e3", panel: "#fffdf6", panel2: "#f8eac4", border: "#eddaa6", strong: "#d9bd74",
      text: "#2a1f08", muted: "#6f5926", faint: "#9c8551",
      accent: "#b4470c", accent2: "#4d7c0f", accentText: "#953a08", onAccent: "#ffffff",
      brand: ["#b4470c", "#a16207"], code: "#241a0a", tokens: ["#ffb454", "#bfe36b", "#ff8f70"],
    },
    {
      id: "lagoon", name: "Lagoon", dark: false,
      bg: "#e8f6f8", panel: "#f9feff", panel2: "#d6edf1", border: "#bfe0e6", strong: "#98c8d1",
      text: "#0a232a", muted: "#3f6570", faint: "#6f939c",
      accent: "#0b7285", accent2: "#d9480f", accentText: "#085d6e", onAccent: "#ffffff",
      brand: ["#0b7285", "#1d5fbf"], code: "#08222a", tokens: ["#67e8f9", "#ffd08a", "#ff9b85"],
    },
  ];
  const BUILT_IN = new Set(["dark", "light"]); // in app.css: nothing to set
  const VARS = {
    "--bg": "bg", "--panel": "panel", "--panel-2": "panel2", "--border": "border",
    "--border-strong": "strong", "--text": "text", "--muted": "muted", "--faint": "faint",
    "--accent": "accent", "--accent-2": "accent2", "--accent-strong": "accent",
    "--accent-text": "accentText", "--on-accent": "onAccent", "--info": "accent2",
  };

  /* The user's own themes (codoh/custom_themes.py): only some colours are given, the rest are
     worked out from the background and accent. Kept here too, so the page opens in one. */
  const STORE = "codoh.customThemes";
  let CUSTOM = [];

  const hex6 = (c) => {
    let h = String(c || "").trim().replace("#", "");
    if (h.length === 3) h = h.split("").map((x) => x + x).join("");
    return /^[0-9a-f]{6}/i.test(h) ? h.slice(0, 6) : "000000";
  };
  const rgb = (c) => { const h = hex6(c); return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16)); };
  const toHex = (v) => "#" + v.map((x) => Math.round(Math.max(0, Math.min(255, x))).toString(16).padStart(2, "0")).join("");
  /* a + (b - a) * w: w of the way from a to b */
  const mix = (a, b, w) => { const x = rgb(a), y = rgb(b); return toHex(x.map((v, i) => v + (y[i] - v) * w)); };
  const luma = (c) => {
    const [r, g, b] = rgb(c).map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };

  function derive(raw) {
    const t = { ...raw };
    const dark = t.dark !== false;
    const bg = t.bg, accent = t.accent;
    const ink = dark ? "#ffffff" : "#000000";
    const keep = (key, value) => { if (!t[key]) t[key] = value; };
    keep("panel", dark ? mix(bg, ink, 0.045) : mix(bg, "#ffffff", 0.65));
    keep("panel2", dark ? mix(bg, ink, 0.085) : mix(bg, ink, 0.035));
    keep("border", dark ? mix(bg, ink, 0.14) : mix(bg, ink, 0.1));
    keep("strong", dark ? mix(bg, ink, 0.22) : mix(bg, ink, 0.18));
    keep("text", dark ? mix(ink, bg, 0.07) : mix(ink, bg, 0.12));
    keep("muted", mix(t.text, bg, 0.36));
    keep("faint", mix(t.text, bg, 0.54));
    keep("accent2", mix(accent, dark ? "#60a5fa" : "#2563eb", 0.35));
    keep("accentText", dark ? mix(accent, "#ffffff", 0.3) : mix(accent, "#000000", 0.18));
    keep("onAccent", luma(accent) > 0.42 ? mix(bg, "#000000", 0.6) : "#ffffff");
    if (!Array.isArray(t.brand)) t.brand = [mix(accent, "#000000", dark ? 0.3 : 0.08), mix(t.accent2, "#000000", dark ? 0.35 : 0.12)];
    keep("code", dark ? mix(bg, "#000000", 0.3) : mix(accent, "#0b0f16", 0.88));
    if (!Array.isArray(t.tokens)) t.tokens = ["#c792ea", "#a5d6a7", "#f7a76c"];
    t.css = String(t.css || "");
    return t;
  }

  function register(list) {
    CUSTOM = (Array.isArray(list) ? list : []).filter((t) => t && t.id && t.bg && t.accent).map(derive);
    try { localStorage.setItem(STORE, JSON.stringify(list || [])); } catch (e) { /* storage optional */ }
    return CUSTOM;
  }
  try { register(JSON.parse(localStorage.getItem(STORE) || "[]")); } catch (e) { CUSTOM = []; }

  const find = (id) => LIST.find((t) => t.id === id) || CUSTOM.find((t) => t.id === id) || null;
  const windowsDark = () => Boolean(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
  /* The colours in use: "system" follows Windows (or the phone). */
  const current = (id) => find(id) || find(windowsDark() ? "dark" : "light");
  const brand = (t) => `linear-gradient(135deg, ${t.brand[0]} 0%, ${t.brand[1]} 100%)`;

  /* The colour around the page's rounded sheets (--frame in Codoh's app.css). */
  const frame = (t) => t.dark ? mix(mix(t.bg, "#000000", 0.3), t.accent, 0.18) : mix(t.bg, t.accent, 0.1);

  function variables(t) {
    const out = {};
    for (const [name, key] of Object.entries(VARS)) out[name] = t[key];
    Object.assign(out, {
      "--accent-soft": `${t.accent}26`, "--info-soft": `${t.accent2}24`,
      "--cx-brand": brand(t), "--pc-brand": brand(t), "--pc-brand-solid": t.brand[0],
      "--cx-code-bg": t.code, "--pc-code": t.dark ? t.code : t.panel2,
      "--tk-k": t.tokens[0], "--tk-s": t.tokens[1], "--tk-n": t.tokens[2],
      "--you": t.dark ? t.panel2 : t.brand[0], "--you-text": t.dark ? t.text : "#ffffff",
    });
    return out;
  }
  const NAMES = Object.keys(variables(LIST[0]));

  /* Colours the page; says which theme it is now. An unknown name is "system". */
  function apply(id, page = document.documentElement) {
    const theme = find(id);
    for (const name of NAMES) page.style.removeProperty(name);
    if (theme) page.setAttribute("data-theme", theme.dark ? "dark" : "light");
    else page.removeAttribute("data-theme");
    if (theme && !BUILT_IN.has(theme.id)) {
      for (const [name, value] of Object.entries(variables(theme))) page.style.setProperty(name, value);
    }
    // a custom theme's own CSS, after every other sheet so it wins
    const css = theme && theme.custom ? theme.css : "";
    if (typeof document === "undefined") return theme ? theme.id : "system";
    let sheet = document.getElementById("codoh-theme-css");
    if (css && !sheet) {
      sheet = document.createElement("style");
      sheet.id = "codoh-theme-css";
      document.head.appendChild(sheet);
    }
    if (sheet && sheet.textContent !== css) sheet.textContent = css;
    return theme ? theme.id : "system";
  }

  /* A small drawing of Codoh in a theme: the chats, a message, some code. */
  function scene(t, key) {
    const [k, s, n] = t.tokens;
    const bar = (x, y, w, fill, h = 5) => `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${h / 2}" fill="${fill}"/>`;
    const plain = "#d7deea";
    const code = [
      [[0, 22, k], [26, 30, plain], [60, 14, n]],
      [[8, 14, k], [26, 40, s]],
      [[8, 26, plain], [38, 10, n], [52, 34, s]],
      [[8, 18, k], [30, 22, plain]],
      [[0, 8, plain]],
    ];
    const lines = code.map((line, i) => line.map(([x, w, fill]) => bar(103 + x, 60 + i * 9, w, fill, 4.5)).join("")).join("");
    const you = mix(t.panel, t.accent, 0.14);
    // the frame with the chats on it, the page, an AI's lane beside its answer, and the message box
    return `<defs><linearGradient id="${key}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${t.brand[0]}"/><stop offset="1" stop-color="${t.brand[1]}"/></linearGradient></defs>
      <rect width="240" height="140" fill="${frame(t)}"/><rect x="66" y="5" width="169" height="130" rx="10" fill="${t.bg}"/>
      <rect x="8" y="10" width="13" height="13" rx="4.5" fill="url(#${key})"/>${bar(26, 14, 26, t.text)}
      <rect x="8" y="31" width="50" height="13" rx="5" fill="url(#${key})"/>
      <rect x="5" y="52" width="56" height="14" rx="5" fill="${t.bg}"/>${bar(11, 56.5, 34, t.text)}
      ${bar(11, 74, 40, t.muted)}${bar(11, 87, 30, t.muted)}${bar(11, 100, 37, t.muted)}
      <rect x="157" y="13" width="68" height="16" rx="7" fill="${you}"/>${bar(165, 18.5, 50, t.text)}
      <path d="M82 38v68" stroke="${t.accent}" stroke-width="1.6" opacity="0.5"/><circle cx="82" cy="38" r="4" fill="${t.accent}"/><circle cx="82" cy="106" r="3.4" fill="${t.accent}"/>
      ${bar(94, 35.5, 92, t.text)}${bar(94, 44, 60, t.muted)}
      <rect x="94" y="53" width="131" height="48" rx="8" fill="${t.code}"/>${lines}
      <rect x="76" y="113" width="149" height="16" rx="8" fill="${t.panel}"/>${bar(85, 118.5, 40, t.faint)}<circle cx="217" cy="121" r="5" fill="${t.accent}"/>`;
  }

  let drawn = 0;
  function picture(id) {
    const key = `theme-${++drawn}`;
    const open = '<svg viewBox="0 0 240 140" preserveAspectRatio="xMidYMid slice" aria-hidden="true">';
    if (id !== "system") return `${open}${scene(find(id), key)}</svg>`;
    // half day, half night
    return `${open}${scene(find("light"), `${key}a`)}<clipPath id="${key}c"><path d="M150 0h90v140H90z"/></clipPath><g clip-path="url(#${key}c)">${scene(find("dark"), `${key}b`)}</g></svg>`;
  }

  window.CodohThemes = { list: LIST, find, current, frame, variables, apply, picture, register, derive, custom: () => CUSTOM };
})();
