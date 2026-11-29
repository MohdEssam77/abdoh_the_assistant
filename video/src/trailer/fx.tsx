import React from "react";
import { AbsoluteFill, Img } from "remotion";
import { footageSrc } from "../Footage";
import { LogoTile } from "../ui";
import { C, F, FPS, GRAD, H, LINES, SC, W, clamp, easeIn, easeOut, easeOut5, hash, lerp, loud, noise1, prog } from "./kit";

/* Recorded footage at footage-time ft (seconds). */
export const Shot: React.FC<{ name: string; ft: number; style?: React.CSSProperties }> = ({ name, ft, style }) => (
  <Img src={footageSrc(name, Math.round(ft * FPS))} style={{ display: "block", width: "100%", height: "100%", ...style }} />
);

/* Film grain: fresh noise every frame. */
export const Grain: React.FC<{ t: number; opacity?: number }> = ({ t, opacity = 0.07 }) => (
  <AbsoluteFill style={{ pointerEvents: "none", mixBlendMode: "overlay", opacity }}>
    <svg width={W} height={H}>
      <filter id="grain">
        <feTurbulence type="fractalNoise" baseFrequency="0.85" numOctaves="2" seed={Math.floor(t * FPS) % 97} stitchTiles="stitch" />
        <feColorMatrix type="saturate" values="0" />
      </filter>
      <rect width={W} height={H} filter="url(#grain)" />
    </svg>
  </AbsoluteFill>
);

export const Vignette: React.FC<{ strength?: number }> = ({ strength = 0.75 }) => (
  <AbsoluteFill style={{ pointerEvents: "none", background: `radial-gradient(ellipse 75% 70% at 50% 50%, transparent 55%, rgba(0,0,0,${strength}) 100%)` }} />
);

/* A white (or coloured) flash that peaks at `at`. */
export const Flash: React.FC<{ t: number; at: number; dur?: number; color?: string; max?: number }> = ({ t, at, dur = 0.35, color = "#fff", max = 0.9 }) => {
  if (t < at - 0.04 || t > at + dur) return null;
  const k = t < at ? prog(t, at - 0.04, 0.04) : 1 - easeOut(prog(t, at, dur));
  return <AbsoluteFill style={{ background: color, opacity: k * max, mixBlendMode: "screen", pointerEvents: "none" }} />;
};

/* A ring that blasts outward from (x, y). */
export const Shockwave: React.FC<{ t: number; at: number; x?: number; y?: number; size?: number; color?: string; dur?: number; width?: number }> = ({
  t, at, x = W / 2, y = H / 2, size = 1800, color = C.teal, dur = 0.9, width = 6,
}) => {
  if (t < at || t > at + dur) return null;
  const k = prog(t, at, dur);
  const r = easeOut(k) * size;
  return (
    <div style={{ position: "absolute", left: x - r / 2, top: y - r / 2, width: r, height: r, borderRadius: "50%", pointerEvents: "none",
      border: `${width * (1 - k) + 1}px solid ${color}`, opacity: (1 - k) * 0.9,
      boxShadow: `0 0 ${60 * (1 - k)}px ${color}, inset 0 0 ${60 * (1 - k)}px ${color}` }} />
  );
};

/* Camera shake that decays after each hit. */
export function shake(t: number, hits: number[], amount = 18, decay = 0.35) {
  let x = 0;
  let y = 0;
  let r = 0;
  for (const h of hits) {
    if (t < h || t > h + decay * 3) continue;
    const k = Math.exp(-(t - h) / decay) * amount;
    x += noise1((t - h) * 38 + h) * k;
    y += noise1((t - h) * 41 + h * 3) * k;
    r += noise1((t - h) * 25 + h * 7) * k * 0.03;
  }
  return `translate(${x}px, ${y}px) rotate(${r}deg)`;
}

/* Text with an RGB split that fades as `split` goes to 0. */
export const Chroma: React.FC<{ split: number; style?: React.CSSProperties; children: React.ReactNode; angle?: number }> = ({ split, style, children, angle = 0 }) => {
  const dx = Math.cos(angle) * split;
  const dy = Math.sin(angle) * split;
  if (Math.abs(split) < 0.3) return <div style={style}>{children}</div>;
  return (
    <div style={{ position: "relative", ...style }}>
      <div style={{ position: "absolute", inset: 0, color: "#ff2d55", transform: `translate(${dx}px, ${dy}px)`, mixBlendMode: "screen", opacity: 0.9, background: "none", WebkitTextFillColor: "#ff2d55" }}>{children}</div>
      <div style={{ position: "absolute", inset: 0, color: "#00e5ff", transform: `translate(${-dx}px, ${-dy}px)`, mixBlendMode: "screen", opacity: 0.9, WebkitTextFillColor: "#00e5ff" }}>{children}</div>
      <div style={{ position: "relative" }}>{children}</div>
    </div>
  );
};

/* Horizontal glitch slices over the children while `amount` > 0. */
export const Glitch: React.FC<{ t: number; amount: number; children: React.ReactNode; style?: React.CSSProperties }> = ({ t, amount, children, style }) => {
  if (amount <= 0.01) return <div style={style}>{children}</div>;
  const f = Math.floor(t * FPS);
  const n = 7;
  return (
    <div style={{ position: "relative", ...style }}>
      {Array.from({ length: n }, (_, i) => {
        const top = (i / n) * 100;
        const off = (hash(f * 13 + i) - 0.5) * 140 * amount * (hash(f + i * 7) > 0.45 ? 1 : 0.1);
        return (
          <div key={i} style={{ position: "absolute", inset: 0, clipPath: `inset(${top}% 0 ${100 - top - 100 / n}% 0)`, transform: `translateX(${off}px)`,
            filter: hash(f * 3 + i) > 0.7 ? `hue-rotate(${hash(f + i) * 180}deg) saturate(2)` : undefined }}>
            {children}
          </div>
        );
      })}
      <div style={{ visibility: "hidden" }}>{children}</div>
    </div>
  );
};

/* Words that rise in one after another. hi: indexes drawn in the teal gradient. */
export const Words: React.FC<{ t: number; at: number; text: string; hi?: number[]; size: number; gap?: number; weight?: number; font?: string; color?: string; style?: React.CSSProperties; stagger?: number; blur?: boolean }> = ({
  t, at, text, hi = [], size, weight = 700, font = F.display, color = C.ink, style, stagger = 0.06, blur = true,
}) => (
  <div style={{ font: `${weight} ${size}px ${font}`, letterSpacing: "-0.03em", lineHeight: 1.02, color, whiteSpace: "nowrap", ...style }}>
    {text.split(" ").map((w, i) => {
      const k = easeOut(prog(t, at + i * stagger, 0.4));
      return (
        <span key={i} style={{ display: "inline-block", marginRight: "0.22em", opacity: k, transform: `translateY(${(1 - k) * size * 0.45}px) scale(${lerp(1.08, 1, k)})`,
          filter: blur && k < 1 ? `blur(${(1 - k) * 12}px)` : undefined,
          ...(hi.includes(i) ? { background: GRAD, WebkitBackgroundClip: "text", backgroundClip: "text", color: "transparent" } : {}) }}>
          {w}
        </span>
      );
    })}
  </div>
);

/* A caption block: a headline and a smaller line, both on the rise. */
export const Headline: React.FC<{ t: number; at: number; end: number; title: string; hi?: number[]; sub?: string; x: number; y: number; size?: number; align?: "left" | "center" }> = ({
  t, at, end, title, hi, sub, x, y, size = 84, align = "left",
}) => {
  if (t < at || t > end) return null;
  const out = easeIn(prog(t, end - 0.25, 0.25));
  return (
    <div style={{ position: "absolute", left: x, top: y, opacity: 1 - out, transform: `translateY(${-out * 20}px)`, textAlign: align,
      ...(align === "center" ? { width: W, left: 0 } : {}) }}>
      <Words t={t} at={at} text={title} hi={hi} size={size} />
      {sub ? (
        <div style={{ marginTop: 14, font: `500 ${Math.round(size * 0.38)}px ${F.text}`, color: C.muted, opacity: easeOut(prog(t, at + 0.3, 0.4)),
          transform: `translateY(${(1 - easeOut(prog(t, at + 0.3, 0.4))) * 16}px)` }}>{sub}</div>
      ) : null}
    </div>
  );
};

/* A small all-caps label with a dot, like a chapter marker. */
export const Kicker: React.FC<{ t: number; at: number; text: string; x: number; y: number; color?: string }> = ({ t, at, text, x, y, color = C.teal }) => {
  const k = easeOut(prog(t, at, 0.35));
  const shown = text.slice(0, Math.round(text.length * prog(t, at, 0.35)));
  return (
    <div style={{ position: "absolute", left: x, top: y, display: "flex", alignItems: "center", gap: 12, opacity: k,
      font: `600 22px ${F.mono}`, letterSpacing: "0.22em", color }}>
      <span style={{ width: 10, height: 10, borderRadius: 5, background: color, boxShadow: `0 0 14px ${color}` }} />
      {shown}
    </div>
  );
};

/* A soft moving glow behind a scene. */
export const Aurora: React.FC<{ t: number; hue?: "teal" | "violet" | "red"; strength?: number }> = ({ t, hue = "teal", strength = 1 }) => {
  const c1 = hue === "violet" ? "rgba(168,85,247,0.30)" : hue === "red" ? "rgba(244,63,94,0.22)" : "rgba(45,212,191,0.20)";
  const c2 = hue === "violet" ? "rgba(236,72,153,0.20)" : hue === "red" ? "rgba(251,146,60,0.12)" : "rgba(52,211,153,0.14)";
  const x1 = 30 + 12 * Math.sin(t * 0.35);
  const y1 = 20 + 10 * Math.cos(t * 0.27);
  const x2 = 72 + 10 * Math.cos(t * 0.31);
  const y2 = 85 + 8 * Math.sin(t * 0.4);
  return (
    <AbsoluteFill style={{ opacity: strength, background: `radial-gradient(900px 700px at ${x1}% ${y1}%, ${c1}, transparent 70%), radial-gradient(1100px 800px at ${x2}% ${y2}%, ${c2}, transparent 70%), ${C.bg}` }} />
  );
};

/* A perspective floor grid that scrolls towards you. */
export const GridFloor: React.FC<{ t: number; color?: string; opacity?: number; speed?: number }> = ({ t, color = "rgba(52,211,153,0.35)", opacity = 1, speed = 120 }) => (
  <AbsoluteFill style={{ perspective: 700, overflow: "hidden", opacity }}>
    <div style={{ position: "absolute", left: -W, width: W * 3, top: H * 0.55, height: H * 2, transformOrigin: "50% 0",
      transform: "rotateX(72deg)",
      backgroundImage: `linear-gradient(${color} 2px, transparent 2px), linear-gradient(90deg, ${color} 2px, transparent 2px)`,
      backgroundSize: "120px 120px", backgroundPosition: `0 ${(t * speed) % 120}px`,
      maskImage: "linear-gradient(to bottom, transparent 0%, black 25%, black 60%, transparent 100%)",
      WebkitMaskImage: "linear-gradient(to bottom, transparent 0%, black 8%, black 50%, transparent 90%)" }} />
  </AbsoluteFill>
);

/* Light streaks that rush past (for speed). */
export const Streaks: React.FC<{ t: number; amount: number; color?: string }> = ({ t, amount, color = C.teal }) => {
  if (amount <= 0.01) return null;
  return (
    <AbsoluteFill style={{ pointerEvents: "none", opacity: amount }}>
      {Array.from({ length: 40 }, (_, i) => {
        const a = hash(i) * Math.PI * 2;
        const speed = 0.6 + hash(i + 50);
        const d = ((t * speed * 1.4 + hash(i + 9)) % 1);
        const r0 = 80 + d * 1300;
        const len = 60 + d * 600 * amount;
        return (
          <div key={i} style={{ position: "absolute", left: W / 2 + Math.cos(a) * r0, top: H / 2 + Math.sin(a) * r0, width: len, height: 2 + d * 3,
            background: `linear-gradient(90deg, transparent, ${i % 3 ? color : "#fff"})`, opacity: d, transformOrigin: "0 50%",
            transform: `rotate(${a}rad)` }} />
        );
      })}
    </AbsoluteFill>
  );
};

/* A waveform bar meter that follows a loudness value. */
export const Meter: React.FC<{ t: number; level: number; bars?: number; h?: number; color?: string; w?: number; gap?: number }> = ({ t, level, bars = 9, h = 40, color = C.teal, w = 5, gap = 4 }) => (
  <div style={{ display: "flex", alignItems: "center", gap, height: h }}>
    {Array.from({ length: bars }, (_, i) => {
      const shape = Math.sin(((i + 0.5) / bars) * Math.PI);
      const v = clamp(level * (0.55 + 0.45 * Math.abs(Math.sin(t * 13 + i * 1.7))) * shape * 1.3);
      return <i key={i} style={{ display: "block", width: w, borderRadius: w, background: color, height: Math.max(w, h * v) }} />;
    })}
  </div>
);

/* Spoken lines at the bottom (person: quoted, with a live meter; Abdoh: its logo, teal edge). */
export const Subtitles: React.FC<{ t: number; skip: string[]; bottom: (t: number) => number }> = ({ t, skip, bottom }) => (
  <>
    {LINES.filter((l) => !skip.includes(l.key)).map((l, i, all) => {
      const next = all[i + 1];
      // a line gives way to the next one, and never outlasts its scene
      const scene = Object.values(SC).find(([a, b]) => l.at >= a && l.at < b);
      const hold = Math.min(Math.max(l.dur + 0.45, 1.2), next ? next.at - l.at - 0.3 : 99, scene ? scene[1] - l.at - 0.3 : 99);
      if (t < l.at - 0.1 || t > l.at + hold + 0.25) return null;
      const k = easeOut(prog(t, l.at - 0.1, 0.25)) * (1 - easeIn(prog(t, l.at + hold, 0.25)));
      const abdoh = l.who === "abdoh";
      return (
        <div key={l.key} style={{ position: "absolute", left: 0, right: 0, bottom: bottom(t), display: "flex", justifyContent: "center", opacity: k,
          transform: `translateY(${(1 - k) * 22}px) scale(${lerp(0.96, 1, k)})` }}>
          <div style={{ display: "flex", alignItems: "center", gap: 18, padding: "14px 30px 14px 18px", borderRadius: 999,
            background: "rgba(6, 9, 13, 0.72)", backdropFilter: "blur(16px)",
            border: `1px solid ${abdoh ? "rgba(52, 211, 153, 0.5)" : "rgba(255,255,255,0.14)"}`,
            boxShadow: abdoh ? "0 0 40px -8px rgba(52,211,153,0.45)" : "0 10px 40px -10px rgba(0,0,0,0.6)",
            font: `600 38px ${F.display}`, color: "#fff", letterSpacing: "-0.01em" }}>
            {abdoh ? <LogoTile size={44} /> : <div style={{ width: 44, display: "grid", placeItems: "center" }}><Meter t={t} level={loud(l.key, t)} bars={6} h={34} w={4} gap={3} color="#fff" /></div>}
            <span>{abdoh ? l.text : `“${l.text}”`}</span>
          </div>
        </div>
      );
    })}
  </>
);

/* Puts children on a plane in 3D space, tilted towards the viewer. */
export const Tilt: React.FC<{ rx?: number; ry?: number; rz?: number; z?: number; x?: number; y?: number; persp?: number; children: React.ReactNode; style?: React.CSSProperties }> = ({
  rx = 0, ry = 0, rz = 0, z = 0, x = 0, y = 0, persp = 2200, children, style,
}) => (
  <AbsoluteFill style={{ perspective: persp, ...style }}>
    <AbsoluteFill style={{ transformStyle: "preserve-3d", transform: `translate3d(${x}px, ${y}px, ${z}px) rotateX(${rx}deg) rotateY(${ry}deg) rotateZ(${rz}deg)` }}>
      {children}
    </AbsoluteFill>
  </AbsoluteFill>
);

/* A rounded chip (icon dot + label). */
export const Chip: React.FC<{ label: string; style?: React.CSSProperties; color?: string; size?: number }> = ({ label, style, color = C.teal, size = 26 }) => (
  <div style={{ display: "inline-flex", alignItems: "center", gap: 12, padding: `${size * 0.45}px ${size * 0.9}px`, borderRadius: 999,
    background: "rgba(14, 20, 26, 0.78)", border: `1px solid ${color}55`, color: C.ink, font: `600 ${size}px ${F.text}`, whiteSpace: "nowrap",
    boxShadow: `0 10px 30px -10px rgba(0,0,0,0.7), 0 0 24px -12px ${color}`, ...style }}>
    <span style={{ width: size * 0.36, height: size * 0.36, borderRadius: "50%", background: color, boxShadow: `0 0 10px ${color}` }} />
    {label}
  </div>
);

/* Enter/exit moves for a whole scene: whip (sideways with blur), zoom, or a plain fade. */
export function sceneMove(t: number, [a, b]: [number, number], how: { in?: "whip" | "zoom" | "fade" | "none"; out?: "whip" | "zoom" | "fade" | "none"; dir?: number } = {}) {
  const dir = how.dir ?? 1;
  const kin = prog(t, a, 0.32);
  const kout = prog(t, b - 0.3, 0.3);
  let tx = 0;
  let sc = 1;
  let blur = 0;
  let op = 1;
  if (how.in === "whip" && kin < 1) {
    tx += (1 - easeOut5(kin)) * W * 0.6 * dir;
    blur += (1 - easeOut(kin)) * 30;
  } else if (how.in === "zoom" && kin < 1) {
    sc *= lerp(0.6, 1, easeOut5(kin));
    blur += (1 - easeOut(kin)) * 20;
    op *= easeOut(kin * 1.5);
  } else if (how.in === "fade" && kin < 1) op *= easeOut(kin);
  if (how.out === "whip" && kout > 0) {
    tx -= easeIn(kout) * W * 0.6 * dir;
    blur += easeIn(kout) * 30;
  } else if (how.out === "zoom" && kout > 0) {
    sc *= lerp(1, 3.2, easeIn(kout));
    blur += easeIn(kout) * 24;
    op *= 1 - easeIn(kout);
  } else if (how.out === "fade" && kout > 0) op *= 1 - kout;
  return { transform: `translateX(${tx}px) scale(${sc})`, filter: blur > 0.5 ? `blur(${blur}px)` : undefined, opacity: op } as React.CSSProperties;
}
