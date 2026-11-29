import React from "react";
import { C, FONT, LOGO_PATHS, clamp, easeOut, lerp, prog } from "./theme";

export const LogoGlyph: React.FC<{ size: number; wave?: number }> = ({ size, wave = 1 }) => (
  <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="#fff" strokeLinecap="round" strokeLinejoin="round">
    <path d={LOGO_PATHS.legs} strokeWidth={3.7} />
    <path d={LOGO_PATHS.wave} strokeWidth={2.3} style={{ transformBox: "fill-box", transformOrigin: "center", transform: `scaleY(${wave})` }} />
  </svg>
);

export const LogoTile: React.FC<{ size: number; wave?: number; style?: React.CSSProperties }> = ({ size, wave, style }) => (
  <div style={{ width: size, height: size, borderRadius: size * 0.25, background: "linear-gradient(135deg, #0d9668, #13b2a3)",
    display: "grid", placeItems: "center", ...style }}>
    <LogoGlyph size={size * 0.72} wave={wave} />
  </div>
);

/* A spoken line at the bottom: the person's in white, Abdoh's with its logo and a teal edge. */
export const Subtitle: React.FC<{ t: number; at: number; dur: number; who: string; text: string }> = ({ t, at, dur, who, text }) => {
  const hold = Math.max(dur + 0.5, 1.3);
  if (t < at - 0.1 || t > at + hold + 0.3) return null;
  const k = easeOut(prog(t, at - 0.1, 0.25)) * (1 - prog(t, at + hold, 0.3));
  const abdoh = who === "abdoh";
  return (
    <div style={{ position: "absolute", left: 0, right: 0, bottom: 86, display: "flex", justifyContent: "center", opacity: k,
      transform: `translateY(${(1 - k) * 18}px)` }}>
      <div style={{ display: "flex", alignItems: "center", gap: 18, padding: "16px 30px", borderRadius: 999,
        background: "rgba(10, 12, 16, 0.72)", backdropFilter: "blur(14px)",
        border: `1px solid ${abdoh ? "rgba(52, 211, 153, 0.45)" : "rgba(255,255,255,0.12)"}`,
        font: `600 40px ${FONT.display}`, color: abdoh ? C.text : "#fff", letterSpacing: "-0.01em" }}>
        {abdoh ? <LogoTile size={44} /> : <MicWave t={t} active={t < at + dur} />}
        <span>{abdoh ? text : `“${text}”`}</span>
      </div>
    </div>
  );
};

const MicWave: React.FC<{ t: number; active: boolean }> = ({ t, active }) => (
  <div style={{ display: "flex", alignItems: "center", gap: 4, height: 40 }}>
    {Array.from({ length: 7 }, (_, i) => {
      const v = active ? Math.abs(Math.sin(t * 11 + i * 0.8)) * Math.abs(Math.sin(t * 4.1 + i * 0.4)) : 0;
      return <i key={i} style={{ width: 5, borderRadius: 3, background: C.teal, height: 6 + 30 * v, display: "block" }} />;
    })}
  </div>
);

/* A headline (and a smaller line) that types in word by word at the top left. */
export const Caption: React.FC<{ t: number; at: number; end: number; title: string; hi?: number[]; sub?: string; x?: number; y?: number }> = ({ t, at, end, title, hi = [], sub, x = 120, y = 66 }) => {
  if (t < at || t > end) return null;
  const out = prog(t, end - 0.25, 0.25);
  const words = title.split(" ");
  return (
    <div style={{ position: "absolute", left: x, top: y, opacity: 1 - out }}>
      <div style={{ font: `650 66px ${FONT.display}`, letterSpacing: "-0.025em", color: C.text, whiteSpace: "nowrap" }}>
        {words.map((w, i) => {
          const k = easeOut(prog(t, at + 0.05 + i * 0.05, 0.3));
          return (
            <span key={i} style={{ display: "inline-block", marginRight: "0.24em", opacity: k, transform: `translateY(${(1 - k) * 26}px)`,
              ...(hi.includes(i) ? { background: `linear-gradient(120deg, ${C.teal}, ${C.teal2})`, WebkitBackgroundClip: "text", backgroundClip: "text", color: "transparent" } : {}) }}>
              {w}
            </span>
          );
        })}
      </div>
      {sub ? (
        <div style={{ marginTop: 8, font: `500 30px ${FONT.text}`, color: C.muted, opacity: easeOut(prog(t, at + 0.35, 0.35)),
          transform: `translateY(${(1 - easeOut(prog(t, at + 0.35, 0.35))) * 14}px)` }}>{sub}</div>
      ) : null}
    </div>
  );
};

/* A desktop window around app footage. The camera zooms inside it: `zoom` and the focus point
   (fx, fy) are in the page's CSS pixels; the focus lands in the middle of the window. */
export const AppWindow: React.FC<{
  x: number; y: number; w: number; h: number; cssW: number; cssH: number; zoom?: number; fx?: number; fy?: number;
  title?: string; opacity?: number; children: React.ReactNode; style?: React.CSSProperties;
}> = ({ x, y, w, h, cssW, cssH, zoom = 1, fx, fy, title = "Abdoh", opacity = 1, children, style }) => {
  const bar = 34;
  const viewW = w;
  const viewH = h - bar;
  const base = Math.max(viewW / cssW, viewH / cssH); // the page fills the window at zoom 1
  const s = base * zoom;
  const cx = fx ?? cssW / 2;
  const cy = fy ?? cssH / 2;
  // keep the page covering the window while zoomed in
  let tx = viewW / 2 - cx * s;
  let ty = viewH / 2 - cy * s;
  tx = clamp(tx, viewW - cssW * s, 0);
  ty = clamp(ty, viewH - cssH * s, 0);
  return (
    <div style={{ position: "absolute", left: x, top: y, width: w, height: h, borderRadius: 16, overflow: "hidden", opacity,
      background: "#0f1115", border: `1px solid ${C.border}`, boxShadow: "0 50px 120px -30px rgba(0,0,0,0.85)", ...style }}>
      <div style={{ height: bar, display: "flex", alignItems: "center", gap: 10, padding: "0 0 0 14px", background: "#15181e",
        borderBottom: "1px solid #23272f", font: `13px ${FONT.text}`, color: "#b8bdc8" }}>
        <LogoTile size={18} />
        {title}
        <div style={{ marginLeft: "auto", display: "flex", color: "#8b91a0" }}>
          {["—", "□", "✕"].map((g) => <span key={g} style={{ width: 46, textAlign: "center" }}>{g}</span>)}
        </div>
      </div>
      <div style={{ position: "relative", width: viewW, height: viewH, overflow: "hidden" }}>
        <div style={{ position: "absolute", left: 0, top: 0, width: cssW, height: cssH, transformOrigin: "0 0", transform: `translate(${tx}px, ${ty}px) scale(${s})` }}>
          {children}
        </div>
      </div>
    </div>
  );
};

/* A phone around phone footage (390 x 844 CSS pixels). */
export const Phone: React.FC<{ x: number; y: number; scale?: number; children: React.ReactNode; style?: React.CSSProperties }> = ({ x, y, scale = 1, children, style }) => (
  <div style={{ position: "absolute", left: x, top: y, width: 414, height: 868, borderRadius: 58, padding: 12, background: "#050608",
    boxShadow: "0 0 0 2px #2c313b, 0 60px 140px -30px rgba(0,0,0,0.95)", transform: `scale(${scale})`, transformOrigin: "50% 50%", ...style }}>
    <div style={{ width: 390, height: 844, borderRadius: 46, overflow: "hidden", position: "relative", background: "#0f1115" }}>{children}</div>
  </div>
);

/* A finger's tap: a ring that grows and fades. */
export const Tap: React.FC<{ t: number; at: number; x: number; y: number }> = ({ t, at, x, y }) => {
  if (t < at || t > at + 0.6) return null;
  const k = prog(t, at, 0.6);
  return (
    <div style={{ position: "absolute", left: x, top: y, width: 0, height: 0 }}>
      <div style={{ position: "absolute", left: -24, top: -24, width: 48, height: 48, borderRadius: "50%", background: "rgba(255,255,255,0.55)",
        transform: `scale(${lerp(0.6, 0.9, easeOut(k))})`, opacity: 1 - k }} />
      <div style={{ position: "absolute", left: -24, top: -24, width: 48, height: 48, borderRadius: "50%", border: "3px solid rgba(255,255,255,0.9)",
        transform: `scale(${lerp(0.8, 2.0, easeOut(k))})`, opacity: 1 - k }} />
    </div>
  );
};

/* A mouse pointer. */
export const Pointer: React.FC<{ x: number; y: number; down?: boolean }> = ({ x, y, down }) => (
  <svg width="34" height="34" viewBox="0 0 24 24" style={{ position: "absolute", left: x, top: y, transform: `scale(${down ? 0.88 : 1})`, transformOrigin: "0 0", filter: "drop-shadow(0 2px 4px rgba(0,0,0,0.5))" }}>
    <path d="M4 2l15 11.5-6.6.9 3.9 7.4-2.6 1.3-3.9-7.5L4 20z" fill="#fff" stroke="#111" strokeWidth="1.3" strokeLinejoin="round" />
  </svg>
);
