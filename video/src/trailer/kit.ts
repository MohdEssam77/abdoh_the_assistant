import trailer from "../trailer.json";
import voices from "../trailer_voices.json";

export const T = trailer;
export const SC = trailer.scenes as unknown as Record<string, [number, number]>;
export const MK = trailer.marks;
export const FPS = trailer.fps;
export const W = 1920;
export const H = 1080;
export const BEAT = 60 / trailer.bpm;

export type VoiceMeta = { who: string; text: string; dur: number; env: number[] };
export const VOICES = voices as Record<string, VoiceMeta>;

/* The lines in the order they're spoken, with their start, length and (if cut off) cut time. */
export const LINES = trailer.voices.map((v) => {
  const meta = VOICES[v.id];
  const cut = (v as { cut?: number }).cut;
  return { ...meta, id: v.id, key: (v as { key?: string }).key ?? v.id, at: v.at, end: cut ?? v.at + meta.dur };
});
export const line = (key: string) => LINES.find((l) => l.key === key)!;

/* How loud a line is at time t (0..1), 0 outside it. */
export function loud(key: string, t: number): number {
  const l = line(key);
  if (t < l.at || t > l.end) return 0;
  const f = (t - l.at) * FPS;
  const i = Math.floor(f);
  const a = l.env[i] ?? 0;
  const b = l.env[i + 1] ?? 0;
  return a + (b - a) * (f - i);
}

/* Whatever anyone is saying at t. */
export const anyLoud = (t: number) => Math.max(0, ...LINES.map((l) => loud(l.key, t)));

export const clamp = (x: number, a = 0, b = 1) => Math.min(b, Math.max(a, x));
export const prog = (t: number, a: number, d: number) => clamp((t - a) / d);
export const lerp = (a: number, b: number, k: number) => a + (b - a) * k;
export const easeOut = (k: number) => 1 - Math.pow(1 - clamp(k), 3);
export const easeOut5 = (k: number) => 1 - Math.pow(1 - clamp(k), 5);
export const easeIn = (k: number) => Math.pow(clamp(k), 3);
export const easeInOut = (k: number) => {
  k = clamp(k);
  return k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2;
};
/* Overshoots a little, then settles: for things that slam in. */
export const backOut = (k: number, s = 1.9) => {
  k = clamp(k) - 1;
  return 1 + (s + 1) * k * k * k + s * k * k;
};
/* A damped spring from 0 to 1. */
export const spring = (k: number, bounce = 0.35) => (k <= 0 ? 0 : 1 - Math.exp(-6 * k) * Math.cos(k * Math.PI * (1 + 4 * bounce)));

export function keys(t: number, frames: [number, number][], ease = easeInOut): number {
  if (t <= frames[0][0]) return frames[0][1];
  for (let i = 1; i < frames.length; i++) {
    const [t1, v1] = frames[i];
    const [t0, v0] = frames[i - 1];
    if (t <= t1) return lerp(v0, v1, ease((t - t0) / (t1 - t0 || 1)));
  }
  return frames[frames.length - 1][1];
}

/* 0..1 while a scene is on, with eased in and out ramps. */
export const within = (t: number, [a, b]: [number, number], inDur = 0.3, outDur = 0.25) =>
  easeOut(prog(t, a, inDur)) * (1 - easeIn(prog(t, b - outDur, outDur)));

/* A beat pulse: 1 on each beat, falling off quickly. */
export const pulse = (t: number, from = 12, every = BEAT, decay = 0.12) => {
  if (t < from) return 0;
  const p = (t - from) % every;
  return Math.exp(-p / decay);
};

/* Deterministic noise. */
export function hash(n: number) {
  const s = Math.sin(n * 127.1 + 311.7) * 43758.5453;
  return s - Math.floor(s);
}
export function noise1(x: number) {
  const i = Math.floor(x);
  const f = x - i;
  const u = f * f * (3 - 2 * f);
  return lerp(hash(i), hash(i + 1), u) * 2 - 1;
}

export const C = {
  bg: "#04060a",
  ink: "#eef1f6",
  muted: "#8d95a6",
  teal: "#34d399",
  teal2: "#2dd4bf",
  deep: "#0d9668",
  mint: "#a7f3d0",
  red: "#f43f5e",
  violet: "#a855f7",
};

export const F = {
  black: '"Segoe UI Black", "Segoe UI Variable Display", "Segoe UI", sans-serif',
  display: '"Segoe UI Variable Display", "Segoe UI", system-ui, sans-serif',
  text: '"Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif',
  num: 'Bahnschrift, "Segoe UI Variable Display", sans-serif',
  mono: '"Cascadia Code", Consolas, monospace',
};

export const GRAD = `linear-gradient(100deg, ${C.teal} 0%, ${C.teal2} 45%, ${C.mint} 100%)`;
