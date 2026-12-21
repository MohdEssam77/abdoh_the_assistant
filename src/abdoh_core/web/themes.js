/* Codoh's colour themes, for its window and its phone app. "system", "dark" and "light" are the
   colours in app.css; the others set the same CSS variables. codoh/themes.py knows each one's
   name, whether it's dark and its background (the window's title bar): a test keeps the two in
   step. */
"use strict";

(() => {
  const LIST = [
    {
      id: "dark", name: "Indigo Night", dark: true,
      bg: "#0f1117", panel: "#161922", panel2: "#1c202b", border: "#272c38", strong: "#363d4d",
      text: "#eceef5", muted: "#9aa2b4", faint: "#6c7488",
      accent: "#818cf8", accent2: "#60a5fa", accentText: "#a5b4fc", onAccent: "#0e1024",
      brand: ["#4f46e5", "#2563eb"], code: "#0b0f16", tokens: ["#c792ea", "#a5d6a7", "#f7a76c"],
    },
    {
      id: "abdoh-dark", name: "Abdoh Night", dark: true,
      bg: "#0c1311", panel: "#131c19", panel2: "#192521", border: "#23332d", strong: "#32483f",
      text: "#e9f3ee", muted: "#96aca2", faint: "#6a8076",
      accent: "#34d399", accent2: "#2dd4bf", accentText: "#6ee7b7", onAccent: "#05231a",
      brand: ["#0b7a56", "#0e8279"], code: "#080e0c", tokens: ["#5eead4", "#fcd34d", "#7dd3fc"],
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
      bg: "#f4f5f8", panel: "#ffffff", panel2: "#eef0f5", border: "#e1e4ec", strong: "#cdd2df",
      text: "#151722", muted: "#5a6072", faint: "#888fa2",
      accent: "#4f46e5", accent2: "#2563eb", accentText: "#4338ca", onAccent: "#ffffff",
      brand: ["#4f46e5", "#2563eb"], code: "#0f1520", tokens: ["#c792ea", "#a5d6a7", "#f7a76c"],
    },
    {
      id: "abdoh-light", name: "Abdoh Day", dark: false,
      bg: "#eef6f2", panel: "#fbfefc", panel2: "#e2efe9", border: "#cfe2d9", strong: "#b0cdc0",
      text: "#10201a", muted: "#4a6358", faint: "#78907f",
      accent: "#0b7a56", accent2: "#0e8279", accentText: "#086445", onAccent: "#ffffff",
      brand: ["#0b7a56", "#0e8279"], code: "#0c1d17", tokens: ["#5eead4", "#fcd34d", "#7dd3fc"],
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
    const lines = code.map((line, i) => line.map(([x, w, fill]) => bar(93 + x, 62 + i * 10, w, fill)).join("")).join("");
    return `<defs><linearGradient id="${key}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${t.brand[0]}"/><stop offset="1" stop-color="${t.brand[1]}"/></linearGradient></defs>
      <rect width="240" height="140" fill="${t.bg}"/><rect width="66" height="140" fill="${t.panel}"/><path d="M66 0v140" stroke="${t.border}"/>
      <rect x="9" y="10" width="15" height="15" rx="4.5" fill="url(#${key})"/>${bar(29, 15, 26, t.text)}
      <rect x="9" y="33" width="48" height="12" rx="4" fill="url(#${key})"/>
      <rect x="5" y="53" width="56" height="13" rx="4" fill="${t.accent}" opacity="0.2"/>${bar(10, 57, 36, t.accentText)}
      ${bar(10, 74, 42, t.muted)}${bar(10, 88, 30, t.faint)}${bar(10, 102, 38, t.faint)}
      <rect x="152" y="10" width="78" height="17" rx="7" fill="${t.accent}" opacity="0.2"/>${bar(160, 16, 58, t.text)}
      ${bar(80, 36, 96, t.text)}${bar(80, 45, 64, t.muted)}
      <rect x="80" y="54" width="150" height="58" rx="7" fill="${t.code}"/>${lines}
      <rect x="80" y="119" width="150" height="14" rx="7" fill="${t.panel}" stroke="${t.strong}"/>${bar(88, 123.5, 40, t.faint)}<circle cx="222" cy="126" r="5" fill="${t.accent}"/>`;
  }

  let drawn = 0;
  function picture(id) {
    const key = `theme-${++drawn}`;
    const open = '<svg viewBox="0 0 240 140" preserveAspectRatio="xMidYMid slice" aria-hidden="true">';
    if (id !== "system") return `${open}${scene(find(id), key)}</svg>`;
    // half day, half night
    return `${open}${scene(find("light"), `${key}a`)}<clipPath id="${key}c"><path d="M150 0h90v140H90z"/></clipPath><g clip-path="url(#${key}c)">${scene(find("dark"), `${key}b`)}</g></svg>`;
  }

  window.CodohThemes = { list: LIST, find, current, variables, apply, picture, register, derive, custom: () => CUSTOM };
})();
