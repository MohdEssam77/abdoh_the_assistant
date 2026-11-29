import React from "react";
import { AbsoluteFill, Img } from "remotion";
import { footageSrc } from "../Footage";
import { AppWindow, LogoGlyph, LogoTile, Pointer } from "../ui";
import { Aurora, Chip, Chroma, Flash, Glitch, GridFloor, Headline, Kicker, Shockwave, Shot, Streaks, Tilt, Words, sceneMove, shake } from "./fx";
import { Particles, ParticleState } from "./Particles";
import { BEAT, C, F, GRAD, H, MK, SC, W, backOut, clamp, easeIn, easeInOut, easeOut, easeOut5, keys, lerp, loud, prog, pulse, within } from "./kit";

/* ======================= 0-12: the cold open and the drop, one particle world ======================= */

function particlesAt(t: number): ParticleState {
  const amp = loud("p_hey", t);
  const base: ParticleState = {
    t, amp, ripple: 0, ring: 1, ringR: 1.6, logo: 0, burst: 0, collapse: 0, size: 1.3, opacity: 0, logoY: 0,
    cam: [0, 0, 9], look: [0, 0, 0],
  };
  if (t < 8) {
    base.opacity = easeOut(prog(t, 2.9, 0.35));
    base.ring = 1 - easeInOut(prog(t, 3.35, 2.2));
    base.ripple = 0.35 + 1.2 * Math.exp(-Math.max(0, t - MK.untilNow) / 0.6) * (t > MK.untilNow ? 1 : 0);
    const cx = keys(t, [[3.2, 0], [5.6, 0], [7.0, 0]]);
    base.cam = [cx, keys(t, [[3.2, 0], [5.4, 2.6], [6.4, 3.4], [7.3, 0.6]]), keys(t, [[3.2, 9], [5.4, 14], [6.4, 12.5], [7.3, 10]])];
    base.look = [0, keys(t, [[3.2, 0], [5.4, -1.8], [6.4, -2.2], [7.3, 0]]), keys(t, [[3.2, 0], [5.4, -8], [6.4, -9], [7.3, 0]])];
    base.collapse = easeIn(prog(t, MK.vacuum - 0.3, 0.75));
    base.size = keys(t, [[3.0, 1.3], [5.0, 2.6], [7.4, 2.6], [7.9, 0.9]]);
    base.burst = 0;
    return base;
  }
  // the drop: everything flies out of the centre into the logo
  base.ring = 0;
  base.logo = 1;
  base.collapse = 1 - easeOut(prog(t, 8.0, 1.0));
  base.burst = 6;
  base.cam = [0, 0, 20];
  base.look = [0, 0, 0];
  base.size = 2.4;
  base.opacity = 1 - easeIn(prog(t, 9.3, 0.35));
  return base;
}

/* The flat line that hears "Hey Abdoh", then curls into the listening ring. */
const Wave: React.FC<{ t: number }> = ({ t }) => {
  if (t > 3.5) return null;
  const draw = easeOut(prog(t, 0.3, 1.1));
  const curl = easeInOut(prog(t, MK.wake, 0.6));
  const fade = 1 - prog(t, 3.1, 0.35);
  const amp = loud("p_hey", t) + 0.6 * loud("p_hey", t - 0.06);
  const pts: string[] = [];
  const n = 240;
  const R = 264;
  for (let i = 0; i <= n; i++) {
    const u = i / n;
    const span = 600 * draw;
    const lx = 960 + (u - 0.5) * 2 * span;
    const win = Math.sin(u * Math.PI) ** 2;
    const y = (Math.sin(u * 61 + t * 23) * 0.6 + Math.sin(u * 23 - t * 17) * 0.4 + Math.sin(u * 7 + t * 9) * 0.3) * win * (amp * 150 + 2.5);
    const ly = 540 + y;
    const a = Math.PI + u * Math.PI * 2;
    const rx = 960 + Math.cos(a) * R * (1 + y / 900);
    const ry = 540 - Math.sin(a) * R * (1 + y / 900);
    pts.push(`${lerp(lx, rx, curl).toFixed(1)},${lerp(ly, ry, curl).toFixed(1)}`);
  }
  return (
    <svg width={W} height={H} style={{ position: "absolute", inset: 0, opacity: fade }}>
      <defs>
        <linearGradient id="wv" x1="0" x2="1">
          <stop offset="0" stopColor={C.deep} stopOpacity="0" />
          <stop offset="0.5" stopColor={C.mint} />
          <stop offset="1" stopColor={C.deep} stopOpacity={curl > 0.5 ? 1 : 0} />
        </linearGradient>
        <filter id="glow"><feGaussianBlur stdDeviation="6" /></filter>
      </defs>
      <polyline points={pts.join(" ")} fill="none" stroke={C.teal} strokeWidth={10} filter="url(#glow)" opacity={0.7} />
      <polyline points={pts.join(" ")} fill="none" stroke={curl > 0.2 ? C.mint : "url(#wv)"} strokeWidth={3} strokeLinecap="round" />
    </svg>
  );
};

const LINES_COLD = [
  { at: 3.6, text: "Your PC" },
  { at: 4.2, text: "has never heard" },
  { at: 4.9, text: "a word you said." },
];

export const ColdAndDrop: React.FC<{ t: number }> = ({ t }) => {
  const s = particlesAt(t);
  const words = t < 6.15;
  const wordsOut = easeIn(prog(t, 5.85, 0.3));
  const until = within(t, [MK.untilNow, 7.55], 0.12, 0.25);
  // the drop's logo: the particles lock into a crisp tile at 9.3, then it settles above the name
  const lock = prog(t, 9.25, 0.12);
  const settle = easeInOut(prog(t, 9.45, 0.55));
  const tile = lerp(356 / 0.72, 230, settle);
  const tileY = lerp(540, 330, settle);
  const name = "Abdoh".split("");
  const out = t > 11.45 ? easeIn(prog(t, 11.45, 0.55)) : 0;
  return (
    <AbsoluteFill style={{ background: C.bg, overflow: "hidden" }}>
      <AbsoluteFill style={{ transform: shake(t, [8.0], 26) }}>
        {t > 7.9 ? <Aurora t={t} strength={easeOut(prog(t, 8.0, 0.6)) * (1 - out)} /> : null}
        {t < 3.0 || t > 9.7 ? null : <AbsoluteFill style={{ opacity: 1 - out }}><Particles s={s} width={W} height={H} /></AbsoluteFill>}
        <Wave t={t} />
        {/* the words over the field */}
        {words ? (
          <AbsoluteFill style={{ display: "grid", placeContent: "center", justifyItems: "center", gap: 0, opacity: 1 - wordsOut,
            transform: `scale(${lerp(1, 1.06, prog(t, 3.6, 2.6))})`, filter: wordsOut > 0 ? `blur(${wordsOut * 14}px)` : undefined }}>
            {LINES_COLD.map((l, i) => (
              <Words key={i} t={t} at={l.at} text={l.text} size={118} weight={700} hi={i === 1 ? [2] : []} stagger={0.07}
                style={{ textAlign: "center", textShadow: "0 10px 60px rgba(0,0,0,0.9)" }} />
            ))}
          </AbsoluteFill>
        ) : null}
        {until > 0 ? (
          <AbsoluteFill style={{ display: "grid", placeContent: "center", opacity: until }}>
            <Chroma split={(1 - easeOut(prog(t, MK.untilNow, 0.5))) * 14} style={{ font: `900 190px ${F.black}`, letterSpacing: "-0.04em", color: "#fff",
              transform: `scale(${lerp(1.25, 1, easeOut5(prog(t, MK.untilNow, 0.5))) * lerp(1, 0.2, easeIn(prog(t, 7.25, 0.35)))})` }}>
              Until now.
            </Chroma>
          </AbsoluteFill>
        ) : null}
        {/* the vacuum: one bright point, then the drop */}
        {t > 7.4 && t < 8.15 ? (
          <div style={{ position: "absolute", left: 960 - 40, top: 540 - 40, width: 80, height: 80, borderRadius: "50%",
            background: "radial-gradient(circle, #fff 0%, rgba(167,243,208,0.8) 25%, transparent 70%)",
            transform: `scale(${lerp(0.2, 1.6, easeIn(prog(t, 7.4, 0.6)))})`, opacity: t < 8 ? 1 : 1 - prog(t, 8, 0.15) }} />
        ) : null}
        {t >= 8 ? (
          <AbsoluteFill style={{ opacity: 1 - out, transform: `scale(${lerp(1, 4, easeIn(out))})`, filter: out > 0 ? `blur(${out * 18}px)` : undefined }}>
            <Shockwave t={t} at={8.0} size={2600} dur={1.1} width={10} />
            <Shockwave t={t} at={8.12} size={1700} dur={0.9} color={C.mint} width={4} />
            <Shockwave t={t} at={9.25} x={960} y={540} size={1300} dur={0.7} color={C.mint} width={5} />
            {lock > 0 ? (
              <div style={{ position: "absolute", left: 960 - tile / 2, top: tileY - tile / 2, width: tile, height: tile, opacity: lock }}>
                <div style={{ position: "absolute", inset: 0, borderRadius: tile * 0.25, background: "linear-gradient(135deg, #0d9668, #13b2a3)", opacity: settle,
                  boxShadow: `0 40px 160px -30px rgba(19,178,163,0.8)` }} />
                <div style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center", filter: `drop-shadow(0 0 ${30 * (1 - settle)}px rgba(167,243,208,0.9))` }}>
                  <LogoGlyph size={tile * 0.72} />
                </div>
              </div>
            ) : null}
            <div style={{ position: "absolute", top: 470, left: 0, width: W, display: "flex", justifyContent: "center" }}>
              {name.map((ch, i) => {
                const at = 9.75 + i * BEAT / 4;
                const k = easeOut5(prog(t, at, 0.3));
                if (t < at) return <span key={i} style={{ font: `700 230px ${F.display}`, opacity: 0, letterSpacing: "-0.045em" }}>{ch}</span>;
                return (
                  <Chroma key={i} split={(1 - k) * 18} style={{ display: "inline-block", font: `700 230px ${F.display}`, letterSpacing: "-0.045em", color: C.ink,
                    transform: `scale(${lerp(2.2, 1, k)}) translateY(${(1 - k) * -30}px)`, opacity: k, filter: k < 1 ? `blur(${(1 - k) * 10}px)` : undefined }}>
                    {ch}
                  </Chroma>
                );
              })}
            </div>
            <div style={{ position: "absolute", top: 770, width: W, textAlign: "center" }}>
              <Words t={t} at={10.45} text="Your PC finally listens." hi={[3]} size={64} weight={600} style={{ color: C.muted }} />
            </div>
          </AbsoluteFill>
        ) : null}
      </AbsoluteFill>
      <Flash t={t} at={8.0} dur={0.5} max={1} />
      <Flash t={t} at={9.27} dur={0.25} max={0.35} color={C.mint} />
      <Streaks t={t} amount={easeIn(prog(t, 11.3, 0.7))} />
      <Flash t={t} at={12.0} dur={0.3} max={0.7} />
    </AbsoluteFill>
  );
};

/* ======================= 12-16: just say it (the reel) ======================= */

const REEL = ["good morning.", "volume 30.", "play some jazz.", "open Spotify.", "set a timer.", "take a screenshot.", "what's this error?", "movie mode."];

export const SayIt: React.FC<{ t: number }> = ({ t }) => {
  const [a] = SC.say;
  const beats = (t - a) / BEAT;
  const i = Math.floor(beats);
  const pos = Math.min(REEL.length - 1, i + (i < REEL.length - 1 ? easeOut5(prog(beats - i, 0, 0.42)) : 0)) ;
  const landed = prog(t, MK.reelLand, 0.4);
  const darken = easeIn(prog(t, 15.85, 0.15));
  return (
    <AbsoluteFill style={{ ...sceneMove(t, SC.say as [number, number], { in: "zoom" }) }}>
      <Aurora t={t} strength={1} />
      <GridFloor t={t} opacity={0.5} speed={240} />
      {/* a giant outline phrase sliding behind */}
      <div style={{ position: "absolute", top: 760, left: -200 - (t - a) * 160, font: `900 330px ${F.black}`, color: "transparent", WebkitTextStroke: "2px rgba(52,211,153,0.13)", whiteSpace: "nowrap", letterSpacing: "-0.03em" }}>
        JUST SAY IT · JUST SAY IT · JUST SAY IT
      </div>
      <Kicker t={t} at={a + 0.1} text="01 · JUST SAY IT" x={180} y={150} />
      <div style={{ position: "absolute", left: 180, top: 250, display: "flex", alignItems: "center", gap: 30 }}>
        <Words t={t} at={a + 0.05} text="Hey Abdoh," size={96} weight={600} style={{ color: C.muted }} />
      </div>
      <div style={{ position: "absolute", left: 0, top: 380, width: W, height: 440, overflow: "hidden",
        maskImage: "linear-gradient(to bottom, transparent 0%, black 30%, black 70%, transparent 100%)",
        WebkitMaskImage: "linear-gradient(to bottom, transparent 0%, black 30%, black 70%, transparent 100%)", perspective: 1200 }}>
        {REEL.map((item, j) => {
          const d = j - pos;
          if (Math.abs(d) > 2.2) return null;
          const on = Math.abs(d) < 0.5;
          const isLast = j === REEL.length - 1;
          const k = isLast ? landed : 0;
          return (
            <div key={j} style={{ position: "absolute", left: 180, top: 220 - 90 + d * 170, height: 180, display: "flex", alignItems: "center",
              transform: `rotateX(${-d * 28}deg) scale(${1 + k * 0.06})`, transformOrigin: "0 50%", opacity: 1 - Math.min(1, Math.abs(d)) * 0.7,
              filter: Math.abs(d % 1) > 0.05 && Math.abs(d) < 1 ? `blur(${Math.abs(Math.sin(d * Math.PI)) * 6}px)` : undefined }}>
              <Chroma split={isLast ? (1 - easeOut(prog(t, MK.reelLand, 0.35))) * 12 * (t > MK.reelLand ? 1 : 0) : 0} style={{ font: `700 150px ${F.display}`, letterSpacing: "-0.035em", whiteSpace: "nowrap",
                ...(on ? { background: GRAD, WebkitBackgroundClip: "text", backgroundClip: "text", color: "transparent" } : { color: C.ink }),
                textShadow: on && isLast && k > 0 ? `0 0 ${60 * k}px rgba(52,211,153,0.6)` : undefined }}>
                {item}
              </Chroma>
            </div>
          );
        })}
      </div>
      {/* a done tick beside each command as it lands */}
      {t > a + 0.2 ? (
        <div style={{ position: "absolute", left: 180, top: 880, display: "flex", gap: 14 }}>
          {REEL.map((_, j) => {
            const k = backOut(prog(t, a + j * BEAT + 0.2, 0.25));
            return <div key={j} style={{ width: 46, height: 8, borderRadius: 4, background: j <= i ? C.teal : "rgba(255,255,255,0.12)", transform: `scaleX(${j <= i ? k : 1})`, transformOrigin: "0 50%", boxShadow: j <= i ? `0 0 14px ${C.teal}` : undefined }} />;
          })}
        </div>
      ) : null}
      <Shockwave t={t} at={MK.reelLand} x={700} y={600} size={1400} dur={0.6} />
      <AbsoluteFill style={{ background: "#000", opacity: darken }} />
    </AbsoluteFill>
  );
};

/* ======================= 16-21: movie mode ======================= */

/* A made-up film: dunes under a setting sun, drawn here (no real film in the shot). */
const Film: React.FC<{ t: number }> = ({ t }) => {
  const k = t - 16.6;
  return (
    <svg viewBox="0 0 760 428" width="100%" height="100%" preserveAspectRatio="none">
      <defs>
        <linearGradient id="sky" x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor="#1e0b3a" />
          <stop offset="0.55" stopColor="#c2410c" />
          <stop offset="0.8" stopColor="#fbbf24" />
        </linearGradient>
        <radialGradient id="sun"><stop offset="0" stopColor="#fff7d6" /><stop offset="0.5" stopColor="#fde68a" /><stop offset="1" stopColor="#fde68a" stopOpacity="0" /></radialGradient>
      </defs>
      <rect width="760" height="428" fill="url(#sky)" />
      <circle cx={380 + k * 6} cy={250 + k * 8} r="140" fill="url(#sun)" />
      {[0, 1, 2].map((l) => {
        const y = 290 + l * 40;
        const sh = (k * (12 + l * 22)) % 760;
        const d = `M ${-sh} ${y} ${Array.from({ length: 8 }, (_, i) => `Q ${-sh + i * 190 + 95} ${y - 50 + l * 8} ${-sh + (i + 1) * 190} ${y}`).join(" ")} V 428 H ${-sh} Z`;
        return <path key={l} d={d} fill={["#4c1d0f", "#2d1209", "#140804"][l]} />;
      })}
      <text x="24" y="40" fill="rgba(255,255,255,0.75)" fontFamily="Segoe UI" fontSize="15" letterSpacing="3">NOW PLAYING</text>
    </svg>
  );
};

const Monitor: React.FC<{ x: number; y: number; w: number; h: number; ry: number; off?: number; children: React.ReactNode }> = ({ x, y, w, h, ry, off = 0, children }) => {
  // power off like an old tube: squash to a line, then a dot
  const sy = off < 0.5 ? lerp(1, 0.012, easeIn(off * 2)) : 0.012;
  const sx = off < 0.5 ? 1 : lerp(1, 0, easeIn((off - 0.5) * 2));
  return (
    <div style={{ position: "absolute", left: x, top: y, width: w, height: h, transform: `rotateY(${ry}deg)`, transformStyle: "preserve-3d" }}>
      <div style={{ position: "absolute", inset: -10, borderRadius: 14, background: "#0a0b0f", boxShadow: "0 40px 90px -20px rgba(0,0,0,0.9), 0 0 0 1px #262a33" }} />
      <div style={{ position: "absolute", inset: 0, overflow: "hidden", background: "#000", borderRadius: 4 }}>
        <div style={{ position: "absolute", inset: 0, transform: `scale(${sx}, ${sy})`, filter: off > 0 ? `brightness(${1 + off * 3})` : undefined }}>{children}</div>
      </div>
      <div style={{ position: "absolute", left: w / 2 - 30, top: h + 10, width: 60, height: 70, background: "linear-gradient(#15171d, #0b0c10)" }} />
    </div>
  );
};

const Status: React.FC<{ t: number; at: number; label: string; value: string; x: number; children: React.ReactNode }> = ({ t, at, label, value, x, children }) => {
  const k = backOut(prog(t, at, 0.4));
  const done = prog(t, at + 0.25, 0.2);
  return (
    <div style={{ position: "absolute", left: x, top: 190, width: 420, height: 104, borderRadius: 22, padding: "0 22px", boxSizing: "border-box",
      display: "flex", alignItems: "center", gap: 18, background: "rgba(20, 12, 32, 0.72)", border: "1px solid rgba(168,85,247,0.35)",
      backdropFilter: "blur(12px)", opacity: clamp(k), transform: `translateY(${(1 - k) * 40}px) scale(${lerp(0.9, 1, k)})` }}>
      <div style={{ width: 58, height: 58, borderRadius: 16, background: "rgba(168,85,247,0.18)", display: "grid", placeItems: "center" }}>{children}</div>
      <div style={{ flex: 1 }}>
        <div style={{ font: `600 20px ${F.text}`, color: "#c4b5fd", letterSpacing: "0.05em" }}>{label}</div>
        <div style={{ font: `700 30px ${F.display}`, color: C.ink, whiteSpace: "nowrap" }}>{value}</div>
      </div>
      <div style={{ width: 34, height: 34, borderRadius: 17, background: C.teal, display: "grid", placeItems: "center", transform: `scale(${backOut(done)})`, opacity: done }}>
        <svg width="20" height="20" viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5" stroke="#04221a" strokeWidth="3.2" fill="none" strokeLinecap="round" strokeLinejoin="round" /></svg>
      </div>
    </div>
  );
};

export const MovieMode: React.FC<{ t: number }> = ({ t }) => {
  const [a, b] = SC.movie;
  const bars = easeOut5(prog(t, a, 0.28)) * (1 - easeInOut(prog(t, b - 0.4, 0.4)));
  const barH = 150 * bars;
  const dim = easeInOut(prog(t, 16.9, 0.8)); // the lamps dim to violet
  const vol = keys(t, [[17.3, 0.35], [17.8, 0.8]]);
  const film = easeOut(prog(t, 16.6, 0.4));
  const cam = keys(t, [[a, 1.08], [b, 1.0]], easeOut);
  return (
    <AbsoluteFill style={{ background: "#07040d", ...sceneMove(t, SC.movie as [number, number], { out: "whip" }) }}>
      <Aurora t={t} hue="violet" strength={0.4 + 0.6 * dim} />
      <AbsoluteFill style={{ background: `radial-gradient(1200px 500px at 50% 75%, rgba(251,146,60,${0.22 * film}), transparent 70%)` }} />
      <AbsoluteFill style={{ transform: `scale(${cam}) ${shake(t, [a], 22)}` }}>
        <Tilt rx={4} persp={2400}>
          <Monitor x={170} y={400} w={520} h={293} ry={28} off={prog(t, 16.35, 0.3)}>
            <Img src={footageSrc("screen_editor", 0)} style={{ width: "100%", height: "100%" }} />
          </Monitor>
          <Monitor x={580} y={340} w={760} h={428} ry={0}>
            <Img src={footageSrc("screen_editor", 0)} style={{ position: "absolute", inset: 0, width: "100%", height: "100%", opacity: 1 - film }} />
            <div style={{ position: "absolute", inset: 0, opacity: film }}><Film t={t} /></div>
          </Monitor>
          <Monitor x={1230} y={400} w={520} h={293} ry={-28} off={prog(t, 16.5, 0.3)}>
            <Img src={footageSrc("screen_music", 0)} style={{ width: "100%", height: "100%" }} />
          </Monitor>
        </Tilt>
      </AbsoluteFill>
      <Status t={t} at={16.45} label="SCREENS" value="Just the big one" x={170}>
        <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="#d8b4fe" strokeWidth="2"><rect x="3" y="4" width="18" height="12" rx="2" /><path d="M8 20h8M12 16v4" /></svg>
      </Status>
      <Status t={t} at={16.95} label="LAMPS" value="Violet, 15%" x={750}>
        <div style={{ width: 26, height: 26, borderRadius: 13, background: `rgb(${lerp(255, 168, dim)}, ${lerp(240, 85, dim)}, ${lerp(200, 247, dim)})`,
          boxShadow: `0 0 ${lerp(30, 12, dim)}px ${lerp(10, 2, dim)}px rgba(${lerp(255, 168, dim)}, ${lerp(220, 85, dim)}, ${lerp(150, 247, dim)}, ${lerp(0.9, 0.5, dim)})` }} />
      </Status>
      <Status t={t} at={17.45} label="VOLUME" value={`${Math.round(vol * 100)}%`} x={1330}>
        <div style={{ width: 34, height: 34, display: "flex", alignItems: "flex-end", gap: 3 }}>
          {[0.3, 0.5, 0.7, 0.9, 1].map((h, i) => <i key={i} style={{ display: "block", width: 5, height: 34 * h, borderRadius: 2, background: i / 5 < vol ? "#d8b4fe" : "rgba(216,180,254,0.2)" }} />)}
        </div>
      </Status>
      {/* the letterbox, with the chapter and the mode in it */}
      <div style={{ position: "absolute", left: 0, top: 0, width: W, height: barH, background: "#000", overflow: "hidden" }}>
        <div style={{ position: "absolute", bottom: 40, left: 170, right: 170, display: "flex", justifyContent: "space-between", font: `600 22px ${F.mono}`, letterSpacing: "0.22em", color: "#c4b5fd" }}>
          <span>02 · MODES</span>
          <span style={{ color: C.teal }}>● MOVIE MODE ON</span>
        </div>
      </div>
      <div style={{ position: "absolute", left: 0, bottom: 0, width: W, height: barH, background: "#000", overflow: "hidden", display: "grid", placeItems: "center" }}>
        <Words t={t} at={18.95} text="One sentence. Your whole room." hi={[2, 3, 4]} size={58} weight={650} />
      </div>
      <Flash t={t} at={a} dur={0.3} max={0.5} color="#a855f7" />
    </AbsoluteFill>
  );
};

/* ======================= 21-25.5: everyday things on the home page ======================= */

const HOME_CHIPS = [
  { at: 21.6, label: "Timer · 10 min", x: 1280, y: 170, z: 120 },
  { at: 22.0, label: "Volume · 30%", x: 1420, y: 440, z: 200 },
  { at: 22.4, label: "Spotify · jazz", x: 1330, y: 740, z: 100 },
  { at: 22.8, label: "Screenshot saved", x: 1000, y: 860, z: 220 },
  { at: 23.9, label: "Reminder · 6:00 PM", x: 1150, y: 300, z: 280 },
];

export const Home: React.FC<{ t: number }> = ({ t }) => {
  const [a, b] = SC.home;
  const ry = keys(t, [[a, -22], [b, -9]], easeOut);
  return (
    <AbsoluteFill style={{ ...sceneMove(t, SC.home as [number, number], { in: "whip", out: "zoom" }) }}>
      <Aurora t={t} />
      <GridFloor t={t} opacity={0.35} />
      <Kicker t={t} at={a + 0.15} text="03 · EVERYDAY THINGS" x={120} y={110} />
      <Headline t={t} at={a + 0.2} end={b} title="It just does it." hi={[2, 3]} sub="Timers, reminders, music, apps." x={120} y={160} size={92} />
      <Tilt ry={ry} rx={6} x={120} y={60} persp={2000}>
        <AppWindow x={560} y={300} w={1220} h={720} cssW={1280} cssH={720} style={{ boxShadow: "0 80px 160px -30px rgba(0,0,0,0.9), 0 0 0 1px rgba(52,211,153,0.25), 0 0 80px -20px rgba(52,211,153,0.35)" }}>
          <Shot name="home" ft={t - a} />
        </AppWindow>
        {HOME_CHIPS.map((c, i) => {
          const k = backOut(prog(t, c.at, 0.45));
          if (t < c.at) return null;
          return (
            <div key={i} style={{ position: "absolute", left: c.x, top: c.y + Math.sin(t * 1.3 + i) * 10, transform: `translateZ(${c.z}px) scale(${k})`, opacity: clamp(k) }}>
              <Chip label={c.label} />
            </div>
          );
        })}
      </Tilt>
    </AbsoluteFill>
  );
};

/* ======================= 25.5-31: it watches your screen ======================= */

const TAX_ID = "+49 151 2345 6789";
const TaxForm: React.FC<{ t: number }> = ({ t }) => {
  const [t0, t1] = MK.formTyped;
  const typed = TAX_ID.slice(0, Math.round(TAX_ID.length * prog(t, t0, t1 - t0)));
  const wrong = prog(t, MK.formError, 0.25);
  const focused = t >= t0 - 0.15;
  const field = (label: string, value: string, opts: { focus?: boolean; error?: number; caret?: boolean } = {}) => (
    <div style={{ display: "grid", gap: 8 }}>
      <div style={{ font: `600 19px ${F.text}`, color: "#3b4250" }}>{label}</div>
      <div style={{ height: 54, borderRadius: 10, padding: "0 18px", display: "flex", alignItems: "center", font: `22px ${F.text}`, color: "#151821",
        background: "#fff", border: `2px solid ${opts.error ? `rgba(220, 38, 38, ${0.4 + 0.6 * opts.error})` : opts.focus ? "#2f6fde" : "#d5d9e2"}`,
        boxShadow: opts.error ? `0 0 0 ${6 * opts.error}px rgba(220, 38, 38, 0.15)` : opts.focus ? "0 0 0 4px rgba(47,111,222,0.15)" : "none" }}>
        {value}
        {opts.caret && Math.floor(t * 2.2) % 2 === 0 ? <span style={{ width: 2, height: 26, background: "#151821", marginLeft: 2 }} /> : null}
      </div>
    </div>
  );
  return (
    <div style={{ width: "100%", height: "100%", background: "#f4f6fa", padding: "34px 44px", boxSizing: "border-box", display: "grid", gap: 22, alignContent: "start" }}>
      <div>
        <div style={{ font: `700 32px ${F.display}`, color: "#151821" }}>Tax return 2026</div>
        <div style={{ font: `20px ${F.text}`, color: "#5b6170", marginTop: 4 }}>Step 1 of 4 · Personal details</div>
      </div>
      {field("Full name", "Alex Morgan")}
      {field("Date of birth", "14 / 03 / 1998")}
      {field("Tax ID (11 digits)", typed, { focus: focused, error: wrong, caret: focused && t < MK.formError })}
      {field("Street and number", "12 Garden Street")}
      {field("Postcode and city", "10115 Berlin")}
    </div>
  );
};

/* Corner brackets around a box: a targeting frame. */
const Brackets: React.FC<{ x: number; y: number; w: number; h: number; color: string; len?: number; label?: string; labelColor?: string }> = ({ x, y, w, h, color, len = 34, label, labelColor }) => {
  const s = { position: "absolute" as const, width: len, height: len, borderColor: color, borderStyle: "solid", filter: `drop-shadow(0 0 8px ${color})` };
  return (
    <div style={{ position: "absolute", left: x, top: y, width: w, height: h }}>
      <div style={{ ...s, left: 0, top: 0, borderWidth: "4px 0 0 4px" }} />
      <div style={{ ...s, right: 0, top: 0, borderWidth: "4px 4px 0 0" }} />
      <div style={{ ...s, left: 0, bottom: 0, borderWidth: "0 0 4px 4px" }} />
      <div style={{ ...s, right: 0, bottom: 0, borderWidth: "0 4px 4px 0" }} />
      {label ? <div style={{ position: "absolute", left: 0, top: -40, font: `700 20px ${F.mono}`, letterSpacing: "0.16em", color: labelColor ?? color, whiteSpace: "nowrap" }}>{label}</div> : null}
    </div>
  );
};

export const Watch: React.FC<{ t: number }> = ({ t }) => {
  const [a, b] = SC.watch;
  const err = easeInOut(prog(t, MK.formError, 0.3));
  // the form's window and the Tax ID box inside it (screen pixels)
  const win = { x: 110, y: 330, w: 900, h: 720 };
  const field = { x: 150, y: 738, w: 820, h: 60 };
  const bx = lerp(win.x - 20, field.x - 14, err);
  const by = lerp(win.y - 20, field.y - 14, err);
  const bw = lerp(win.w + 40, field.w + 28, err);
  const bh = lerp(win.h + 40, field.h + 28, err);
  const scan = t < MK.formError ? ((t - a - 0.3) % 1.1) / 1.1 : -1;
  const px = keys(t, [[a + 0.4, 600], [26.3, 430]]);
  const py = keys(t, [[a + 0.4, 700], [26.3, 360]]);
  const blink = Math.floor(t * 3) % 2 === 0;
  return (
    <AbsoluteFill style={{ ...sceneMove(t, SC.watch as [number, number], { in: "zoom", out: "whip" }) }}>
      <Aurora t={t} hue={err > 0.5 ? "red" : "teal"} />
      <AbsoluteFill style={{ backgroundImage: "radial-gradient(rgba(52,211,153,0.16) 1.5px, transparent 1.5px)", backgroundSize: "36px 36px", opacity: 0.6 }} />
      <Kicker t={t} at={a + 0.1} text="04 · IT SEES YOUR SCREEN" x={110} y={56} />
      <Headline t={t} at={a + 0.15} end={b} title="It watches you work." hi={[1]} sub="And speaks up when something's wrong." x={110} y={96} size={80} />
      <Glitch t={t} amount={t > MK.formError && t < MK.formError + 0.3 ? 1 - prog(t, MK.formError, 0.3) : 0} style={{ position: "absolute", inset: 0 }}>
        <AppWindow x={win.x} y={win.y} w={win.w} h={win.h} cssW={900} cssH={686} title="Tax return 2026">
          <TaxForm t={t} />
          <Pointer x={px} y={py} down={t > 26.3 && t < 26.42} />
        </AppWindow>
      </Glitch>
      {scan >= 0 ? (
        <div style={{ position: "absolute", left: win.x, top: win.y + scan * win.h, width: win.w, height: 3, background: C.teal,
          boxShadow: `0 0 30px 8px rgba(52,211,153,0.45)`, opacity: Math.sin(scan * Math.PI) }} />
      ) : null}
      {scan >= 0 ? (
        <div style={{ position: "absolute", left: win.x, top: win.y, width: win.w, height: scan * win.h, background: "linear-gradient(to bottom, transparent 70%, rgba(52,211,153,0.10))", opacity: Math.sin(scan * Math.PI) }} />
      ) : null}
      <Brackets x={bx} y={by} w={bw} h={bh} color={err > 0.5 ? C.red : C.teal}
        label={err > 0.5 ? undefined : `${blink ? "●" : "○"} WATCHING`} />
      {err > 0 ? (
        <div style={{ position: "absolute", left: field.x, top: field.y + field.h + 24, opacity: err, transform: `translateY(${(1 - err) * -12}px) scale(${lerp(0.9, 1, err)})`, transformOrigin: "0 0",
          display: "flex", alignItems: "center", gap: 12, padding: "12px 22px", borderRadius: 14, background: "#2a0a12", border: `1.5px solid ${C.red}`,
          font: `700 24px ${F.text}`, color: "#fecdd3", boxShadow: `0 0 40px -8px ${C.red}` }}>
          <LogoTile size={30} /> That's a phone number, not a tax ID.
        </div>
      ) : null}
      <Tilt ry={-14} persp={2200}>
        <AppWindow x={1090} y={330} w={720} h={720} cssW={960} cssH={900} fy={330} style={{ boxShadow: "0 60px 140px -30px rgba(0,0,0,0.9), 0 0 0 1px rgba(52,211,153,0.3)" }}>
          <Shot name="watch" ft={t - (a + 0.1)} />
        </AppWindow>
      </Tilt>
      <Flash t={t} at={MK.formError} dur={0.3} max={0.25} color={C.red} />
    </AbsoluteFill>
  );
};

