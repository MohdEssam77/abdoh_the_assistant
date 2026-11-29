import timeline from "./timeline.json";

export const TL = timeline;
export const FPS = timeline.fps;
export const sec = (s: number) => Math.round(s * FPS);

export const C = {
  bg: "#0b0d11",
  panel: "#171a20",
  border: "#2b303a",
  text: "#eceef3",
  muted: "#9ca2b0",
  teal: "#34d399",
  teal2: "#2dd4bf",
  deep: "#0d9668",
  danger: "#f87171",
};

export const FONT = {
  display: '"Segoe UI Variable Display", "Segoe UI", system-ui, sans-serif',
  text: '"Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif',
  mono: '"Cascadia Code", Consolas, monospace',
};

export const clamp = (x: number, a = 0, b = 1) => Math.min(b, Math.max(a, x));
export const easeOut = (k: number) => 1 - Math.pow(1 - clamp(k), 3);
export const easeInOut = (k: number) => {
  k = clamp(k);
  return k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2;
};
export const prog = (t: number, a: number, d: number) => clamp((t - a) / d);
export const lerp = (a: number, b: number, k: number) => a + (b - a) * k;

/* Piecewise keyframes: [[time, value], ...], eased between neighbours. */
export function keys(t: number, frames: [number, number][], ease = easeInOut): number {
  if (t <= frames[0][0]) return frames[0][1];
  for (let i = 1; i < frames.length; i++) {
    const [t1, v1] = frames[i];
    const [t0, v0] = frames[i - 1];
    if (t <= t1) return lerp(v0, v1, ease((t - t0) / (t1 - t0)));
  }
  return frames[frames.length - 1][1];
}

export const LOGO_PATHS = {
  legs: "M3.2 21.5 12 2.5l8.8 19",
  wave: "M6.6 15.6q2.7-3.8 5.4 0t5.4 0",
};
