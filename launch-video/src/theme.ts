import { loadFont as loadPlusJakarta } from "@remotion/google-fonts/PlusJakartaSans";
import { loadFont as loadJetBrainsMono } from "@remotion/google-fonts/JetBrainsMono";

const jakarta = loadPlusJakarta("normal", {
  weights: ["400", "500", "600", "700", "800"],
  subsets: ["latin"],
});

const mono = loadJetBrainsMono("normal", {
  weights: ["400", "500", "600"],
  subsets: ["latin"],
});

export const FONT_SANS = `${jakarta.fontFamily}, "Segoe UI", system-ui, sans-serif`;
export const FONT_MONO = `${mono.fontFamily}, "Cascadia Code", Consolas, monospace`;

export const FPS = 60;
export const WIDTH = 1920;
export const HEIGHT = 1080;
export const BEAT = 30; // 120 BPM @ 60fps
export const BAR = 120; // 4 beats = 2.0s
export const TOTAL_FRAMES = 3600; // 30 bars = 60.0s

// Exact scene timeline (beat-locked to 120 BPM bars)
export const SCENES = {
  split: { start: 0, duration: 480 }, // 0:00 - 0:08 (4 bars)
  agents: { start: 480, duration: 480 }, // 0:08 - 0:16 (4 bars)
  orchestrate: { start: 960, duration: 600 }, // 0:16 - 0:26 (5 bars)
  voice: { start: 1560, duration: 480 }, // 0:26 - 0:34 (4 bars)
  cloudPhone: { start: 2040, duration: 600 }, // 0:34 - 0:44 (5 bars)
  craft: { start: 2640, duration: 480 }, // 0:44 - 0:52 (4 bars)
  finale: { start: 3120, duration: 480 }, // 0:52 - 1:00 (4 bars)
} as const;

export const COLORS = {
  bg: "#090b12",
  bgDeep: "#06080e",
  panel: "#141824",
  panel2: "#1b2030",
  panelHover: "#22283a",
  border: "rgba(255, 255, 255, 0.085)",
  borderStrong: "rgba(255, 255, 255, 0.16)",
  text: "#f1f4fa",
  muted: "#9aa3b8",
  faint: "#677087",
  // Codoh authentic sculpted palette (from src/codoh/logo.py)
  indigoLight: "#7a66fa",
  indigo: "#4f46e5",
  cobalt: "#246bf0",
  accent: "#818cf8",
  accent2: "#60a5fa",
  waveStart: "#5c9eff",
  waveMid: "#2ec7f5",
  waveEnd: "#1abdc7",
  // Abdoh authentic palette (from src/abdoh/logo.py)
  abdohStart: "#0d9668",
  abdohEnd: "#13b2a3",
  abdohGlow: "#34d399",
  // AI makers (from src/codoh/ui/web/codoh.css)
  claude: "#d97757",
  openai: "#eceef5",
  codex: "#5b67e8",
  gemini: "#3186ff",
  antigravity: "#1a8f6a",
  opencode: "#0891b2",
  // Diff / status
  addBg: "rgba(34, 197, 94, 0.14)",
  addText: "#4ade80",
  delBg: "rgba(239, 68, 68, 0.14)",
  delText: "#f87171",
  warnBg: "rgba(245, 158, 11, 0.14)",
  warnText: "#fbbf24",
};

export interface CodohTheme {
  id: string;
  name: string;
  bg: string;
  panel: string;
  panel2: string;
  border: string;
  text: string;
  muted: string;
  accent: string;
  accent2: string;
  brand: [string, string];
  code: string;
}

// Authentic Codoh themes directly from src/abdoh_core/web/themes.js
export const CODOH_THEMES: CodohTheme[] = [
  {
    id: "dark",
    name: "Indigo Night",
    bg: "#0f1117",
    panel: "#161922",
    panel2: "#1c202b",
    border: "#272c38",
    text: "#eceef5",
    muted: "#9aa2b4",
    accent: "#818cf8",
    accent2: "#60a5fa",
    brand: ["#4f46e5", "#2563eb"],
    code: "#0b0f16",
  },
  {
    id: "ocean",
    name: "Deep Ocean",
    bg: "#061923",
    panel: "#0b2431",
    panel2: "#103040",
    border: "#184253",
    text: "#e4f5fa",
    muted: "#8fb6c4",
    accent: "#22d3ee",
    accent2: "#38bdf8",
    brand: ["#0e7490", "#1d4ed8"],
    code: "#041219",
  },
  {
    id: "neon",
    name: "Neon Sunset",
    bg: "#170f2e",
    panel: "#20163f",
    panel2: "#2a1d51",
    border: "#392866",
    text: "#f6efff",
    muted: "#b9a8dc",
    accent: "#ff6ec7",
    accent2: "#ff9f5a",
    brand: ["#b3268a", "#c2410c"],
    code: "#100922",
  },
  {
    id: "ember",
    name: "Ember",
    bg: "#1b110d",
    panel: "#261813",
    panel2: "#32201a",
    border: "#452d24",
    text: "#fbeee6",
    muted: "#c9a898",
    accent: "#ff8f4d",
    accent2: "#f9556d",
    brand: ["#c2410c", "#be123c"],
    code: "#130b08",
  },
  {
    id: "abdoh-dark",
    name: "Abdoh Night",
    bg: "#0c1311",
    panel: "#131c19",
    panel2: "#192521",
    border: "#23332d",
    text: "#e9f3ee",
    muted: "#96aca2",
    accent: "#34d399",
    accent2: "#2dd4bf",
    brand: ["#0b7a56", "#0e8279"],
    code: "#080e0c",
  },
];
