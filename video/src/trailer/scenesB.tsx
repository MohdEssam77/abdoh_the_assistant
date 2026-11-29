import React from "react";
import { AbsoluteFill } from "remotion";
import { AppWindow, LogoGlyph, LogoTile, Phone, Tap } from "../ui";
import { Aurora, Chip, Chroma, Flash, Glitch, GridFloor, Headline, Kicker, Shockwave, Shot, Streaks, Tilt, Words, sceneMove, shake } from "./fx";
import { Particles, ParticleState } from "./Particles";
import { BEAT, C, F, GRAD, H, MK, SC, W, backOut, clamp, easeIn, easeInOut, easeOut, easeOut5, hash, keys, lerp, line, loud, prog, pulse, within } from "./kit";

/* ======================= 31-40: Codoh ======================= */

const CODE = [
  "export function dailySummary(hours: Hour[]): Day {",
  "  const temps = hours.map((h) => h.temperature);",
  "  if (!temps.length) {",
  "    return { high: null, low: null, rain: 0 };",
  "  }",
  "  const high = Math.max(...temps);",
  "  const low = Math.min(...temps);",
  "  const rain = hours.filter((h) => h.rain > 0.2).length;",
  "  return { high, low, rain };",
  "}",
  "test('a day without hours has no high or low', () => {",
  "  expect(dailySummary([])).toEqual({ high: null, low: null, rain: 0 });",
  "});",
  "✓ forecast › spreads the temperatures",
  "✓ forecast › an empty day",
  "✓ forecast › counts the rainy hours",
];

const CodeRain: React.FC<{ t: number; opacity: number }> = ({ t, opacity }) => (
  <Tilt rx={58} persp={900} style={{ opacity }}>
    <div style={{ position: "absolute", left: -400, top: -1400 + ((t * 140) % 600), width: W + 800, font: `500 30px ${F.mono}`, lineHeight: "50px",
      color: "rgba(52,211,153,0.5)", whiteSpace: "pre", columnCount: 3, columnGap: 120,
      maskImage: "linear-gradient(to bottom, transparent 20%, black 60%, black 80%, transparent)",
      WebkitMaskImage: "linear-gradient(to bottom, transparent 20%, black 60%, black 80%, transparent)" }}>
      {Array.from({ length: 6 }, () => CODE).flat().map((l, i) => (
        <div key={i} style={{ color: l.startsWith("✓") ? C.mint : i % 7 === 3 ? "rgba(167,243,208,0.8)" : undefined }}>{l || " "}</div>
      ))}
    </div>
  </Tilt>
);

const CODOH_STEPS = [
  { at: 34.3, label: "Searched dailySummary" },
  { at: 34.85, label: "Read forecast.ts" },
  { at: 36.0, label: "Edited forecast.ts" },
  { at: 36.35, label: "Ran npm test" },
];

export const Codoh: React.FC<{ t: number }> = ({ t }) => {
  const [a, b] = SC.codoh;
  const ft = t < 33.8 ? keys(t, [[MK.codohFootage, 0], [33.8, 1.35]], (k) => k) : 1.35 + (t - 33.8);
  const title = within(t, [a, 32.35], 0.05, 0.35);
  const slam = easeOut5(prog(t, a, 0.35));
  const win = easeOut5(prog(t, 32.0, 0.5));
  const pass = prog(t, MK.testsPass, 0.35);
  return (
    <AbsoluteFill style={{ ...sceneMove(t, SC.codoh as [number, number], { out: "whip" }) }}>
      <Aurora t={t} />
      <CodeRain t={t} opacity={lerp(0.9, 0.35, win)} />
      <AbsoluteFill style={{ transform: shake(t, [a, MK.testsPass], 20) }}>
        {title > 0 ? (
          <AbsoluteFill style={{ display: "grid", placeContent: "center", justifyItems: "center", opacity: title }}>
            <Chroma split={(1 - slam) * 26} style={{ font: `900 330px ${F.black}`, letterSpacing: "-0.05em", lineHeight: 1,
              transform: `scale(${lerp(1.7, 1, slam) * lerp(1, 0.85, prog(t, 32.0, 0.35))})`, background: GRAD, WebkitBackgroundClip: "text", backgroundClip: "text", color: "transparent" }}>
              Codoh
            </Chroma>
            <Words t={t} at={a + 0.3} text="your coding assistant" size={56} weight={600} style={{ color: C.muted, marginTop: 10, letterSpacing: "0.02em" }} />
          </AbsoluteFill>
        ) : null}
        <Kicker t={t} at={32.2} text="05 · CODOH" x={90} y={110} />
        <Headline t={t} at={32.3} end={b} title="It fixes your code." hi={[1, 2, 3]} sub="Claude or ChatGPT. You just ask." x={90} y={150} size={74} />
        {/* what it did, step by step */}
        {CODOH_STEPS.map((s, i) => {
          const k = backOut(prog(t, s.at, 0.4));
          if (t < s.at) return null;
          return (
            <div key={i} style={{ position: "absolute", left: 90, top: 420 + i * 92, opacity: clamp(k), transform: `translateX(${(1 - k) * -60}px)` }}>
              <Chip label={s.label} size={24} />
            </div>
          );
        })}
        {win > 0 ? (
          <Tilt ry={keys(t, [[32, -18], [40, -6]], easeOut)} rx={3} persp={2400} x={lerp(500, 0, win)} style={{ opacity: win }}>
            <AppWindow x={520} y={290} w={1310} h={720} cssW={1600} cssH={900}
              zoom={keys(t, [[32, 1.9], [33.9, 1.9], [34.5, 1.45], [37.9, 1.45], [38.4, 1.62]])}
              fx={keys(t, [[32, 1050], [38.4, 1050]])} fy={keys(t, [[32, 830], [33.9, 830], [34.5, 420], [37.9, 470], [38.4, 470]])}
              style={{ boxShadow: "0 80px 160px -30px rgba(0,0,0,0.9), 0 0 0 1px rgba(52,211,153,0.3), 0 0 100px -30px rgba(52,211,153,0.5)" }}>
              <Shot name="codoh" ft={ft} />
            </AppWindow>
          </Tilt>
        ) : null}
        {pass > 0 ? (
          <div style={{ position: "absolute", left: 1180, top: 790, transform: `translate(-50%, -50%) scale(${backOut(pass, 2.4)}) rotate(${lerp(-12, -4, easeOut(pass))}deg)`, opacity: clamp(pass * 3) }}>
            <div style={{ display: "flex", alignItems: "center", gap: 20, padding: "22px 40px", borderRadius: 999, background: C.teal, color: "#032019",
              font: `800 46px ${F.display}`, boxShadow: "0 30px 80px -20px rgba(52,211,153,0.8), 0 0 0 6px rgba(52,211,153,0.25)" }}>
              <svg width="44" height="44" viewBox="0 0 24 24"><path d="M4.5 12.5l5 5L19.5 7" stroke="#032019" strokeWidth="3.4" fill="none" strokeLinecap="round" strokeLinejoin="round" /></svg>
              3 tests passed
            </div>
          </div>
        ) : null}
        <Shockwave t={t} at={MK.testsPass} x={1180} y={790} size={1500} dur={0.8} />
      </AbsoluteFill>
      <Flash t={t} at={a} dur={0.35} max={0.6} />
    </AbsoluteFill>
  );
};

/* ======================= 40-45.5: Act as, and the board ======================= */

const ROLES = [
  { name: "German teacher", glyph: "Ä" },
  { name: "Math teacher", glyph: "∑" },
  { name: "Programming teacher", glyph: "{ }" },
  { name: "Friendly chef", glyph: "✦" },
  { name: "Spanish teacher", glyph: "Ñ" },
  { name: "Interview coach", glyph: "?" },
  { name: "Your own role", glyph: "+" },
];

export const Teach: React.FC<{ t: number }> = ({ t }) => {
  const [a, b] = SC.teach;
  const step = (Math.PI * 2) / ROLES.length;
  // spins two and a bit turns, landing with Math teacher (index 1) in front
  const theta = keys(t, [[a, step * 1 + Math.PI * 2 * 2], [40.95, step * 1]], easeOut5);
  const carousel = 1 - easeIn(prog(t, 41.45, 0.3));
  const win = easeOut5(prog(t, MK.boardFootage - 0.1, 0.5));
  return (
    <AbsoluteFill style={{ ...sceneMove(t, SC.teach as [number, number], { in: "whip", out: "zoom" }) }}>
      <Aurora t={t} />
      <GridFloor t={t} opacity={0.4} />
      <Kicker t={t} at={a + 0.1} text="06 · ACT AS" x={110} y={90} />
      {carousel > 0 ? (
        <AbsoluteFill style={{ perspective: 1600, opacity: carousel }}>
          <div style={{ position: "absolute", left: W / 2, top: H / 2 + 20, transformStyle: "preserve-3d",
            transform: `translateZ(${-760 + easeIn(prog(t, 41.45, 0.3)) * 1100}px) rotateX(-8deg) rotateY(${-theta}rad)` }}>
            {ROLES.map((r, i) => {
              const front = i === 1 && t > 40.95;
              const glow = front ? easeOut(prog(t, 40.95, 0.3)) : 0;
              return (
                <div key={i} style={{ position: "absolute", left: -230, top: -150, width: 460, height: 300, borderRadius: 32, transform: `rotateY(${i * step}rad) translateZ(760px)`,
                  background: `linear-gradient(160deg, rgba(23,32,38,0.96), rgba(9,13,17,0.96))`, border: `2px solid ${front ? C.teal : "rgba(255,255,255,0.1)"}`,
                  boxShadow: front ? `0 0 ${80 * glow}px -10px ${C.teal}` : "0 40px 80px -30px rgba(0,0,0,0.9)", display: "grid", alignContent: "center", justifyItems: "center", gap: 16,
                  backfaceVisibility: "hidden" }}>
                  <div style={{ width: 110, height: 110, borderRadius: 30, display: "grid", placeItems: "center", background: front ? GRAD : "rgba(52,211,153,0.12)",
                    font: `700 56px ${F.display}`, color: front ? "#032019" : C.teal }}>{r.glyph}</div>
                  <div style={{ font: `700 40px ${F.display}`, color: C.ink, letterSpacing: "-0.02em" }}>{r.name}</div>
                </div>
              );
            })}
          </div>
        </AbsoluteFill>
      ) : null}
      {win > 0 ? (
        <>
          <Headline t={t} at={MK.boardFootage} end={b} title="It teaches, on a board." hi={[3]} sub="Maths, code, drawings and photos. Saved as a PDF." x={110} y={130} size={74} />
          <Tilt rx={keys(t, [[41.5, 14], [45.5, 4]], easeOut)} persp={2400} style={{ opacity: win, transform: `scale(${lerp(0.7, 1, win)})` }}>
            <AppWindow x={160} y={330} w={1600} h={700} cssW={1600} cssH={900}
              zoom={keys(t, [[41.7, 1], [42.6, 1.3], [45.5, 1.36]])} fx={keys(t, [[41.7, 800], [42.6, 900]])} fy={keys(t, [[41.7, 450], [42.6, 380], [43.9, 470], [45.3, 560]])}
              style={{ boxShadow: "0 80px 160px -30px rgba(0,0,0,0.9), 0 0 0 1px rgba(52,211,153,0.3)" }}>
              <Shot name="board" ft={t - MK.boardFootage} />
            </AppWindow>
          </Tilt>
        </>
      ) : null}
    </AbsoluteFill>
  );
};

/* ======================= 45.5-50.5: talk over it ======================= */

export const Interrupt: React.FC<{ t: number }> = ({ t }) => {
  const [a, b] = SC.interrupt;
  const L = line("a_long");
  const words = L.text.split(" ");
  const chars = words.reduce((n, w) => n + w.length + 1, 0);
  let acc = 0;
  const timed = words.map((w) => {
    const at = L.at + (acc / chars) * L.dur;
    acc += w.length + 1;
    return { w, at };
  });
  const cut = MK.cut;
  const fall = Math.max(0, t - cut - 0.08);
  const level = loud("a_long", t);
  const dead = prog(t, cut, 0.2);
  const wait = within(t, [cut - 0.02, 49.3], 0.06, 0.3);
  return (
    <AbsoluteFill style={{ background: "#030507", ...sceneMove(t, SC.interrupt as [number, number], { in: "fade", out: "zoom" }) }}>
      <Aurora t={t} strength={0.5 * (1 - dead) + 0.15} />
      <Kicker t={t} at={a + 0.1} text="07 · TALK LIKE A PERSON" x={110} y={90} color={dead > 0 ? C.muted : C.teal} />
      {/* Abdoh, talking */}
      <div style={{ position: "absolute", left: 230, top: 400, width: 180, height: 180, transform: `scale(${1 + level * 0.12 - dead * 0.3})`, filter: dead > 0 ? `grayscale(${dead})` : undefined, opacity: 1 - 0.6 * dead }}>
        <div style={{ position: "absolute", inset: -60, borderRadius: "50%", background: `radial-gradient(circle, rgba(52,211,153,${0.35 * level * (1 - dead)}), transparent 70%)` }} />
        <LogoTile size={180} />
      </div>
      <Glitch t={t} amount={t > cut && t < cut + 0.25 ? 1 : 0} style={{ position: "absolute", left: 520, top: 410, width: 1280 }}>
        <div style={{ font: `600 64px ${F.display}`, lineHeight: 1.25, color: C.ink, letterSpacing: "-0.02em" }}>
          {timed.map(({ w, at }, i) => {
            if (t < at || at > cut) return null;
            const k = easeOut(prog(t, at, 0.18));
            const g = fall * fall * (900 + 1400 * hash(i));
            const r = fall * (hash(i + 3) - 0.5) * 220;
            return (
              <span key={i} style={{ display: "inline-block", marginRight: "0.25em", opacity: k * (1 - prog(fall, 0.3, 0.5)), transform: `translateY(${(1 - k) * 20 + g}px) rotate(${r}deg)`,
                color: fall > 0 ? "#6b7280" : i === timed.filter((x) => x.at <= t).length - 1 ? C.mint : C.ink }}>
                {w}
              </span>
            );
          })}
        </div>
      </Glitch>
      {wait > 0 ? (
        <AbsoluteFill style={{ display: "grid", placeContent: "center", opacity: wait }}>
          <Chroma split={(1 - easeOut(prog(t, cut, 0.3))) * 20} style={{ font: `900 260px ${F.black}`, color: "#fff", letterSpacing: "-0.04em",
            transform: `scale(${lerp(1.4, 1, easeOut5(prog(t, cut - 0.02, 0.25)))})` }}>“Wait.”</Chroma>
        </AbsoluteFill>
      ) : null}
      {t > MK.restart - 0.05 ? (
        <AbsoluteFill style={{ display: "grid", placeContent: "center", justifyItems: "center", gap: 0 }}>
          <Words t={t} at={MK.restart} text="Talk over it." size={150} weight={700} stagger={0.08} />
          <Words t={t} at={MK.restart + 0.45} text="It stops." hi={[0, 1]} size={150} weight={700} stagger={0.08} />
        </AbsoluteFill>
      ) : null}
      <Flash t={t} at={cut} dur={0.2} max={0.5} />
    </AbsoluteFill>
  );
};

/* ======================= 50.5-54.5: memory ======================= */

const FACTS = [
  "You start work at 9.",
  "You study with lo-fi on Spotify.",
  "Lesson: maximize WhatsApp before typing.",
  "Sunday: you asked about flights to Lisbon.",
];
const NEW_FACT = "Your sister is called Maya.";

export const Memory: React.FC<{ t: number }> = ({ t }) => {
  const [a, b] = SC.memory;
  const cx = 1180;
  const cy = 600;
  const spin = (t - a) * 0.55;
  const P = line("p_remember");
  const typed = NEW_FACT.slice(0, Math.round(NEW_FACT.length * prog(t, P.at + 0.2, P.dur - 0.2)));
  const join = easeInOut(prog(t, line("a_remember").at, 0.6)); // "Got it": it joins the orbit
  const n = FACTS.length + 1;
  const orbit = (i: number) => {
    const ang = spin + (i / n) * Math.PI * 2;
    const z = Math.cos(ang);
    return { x: cx + Math.sin(ang) * 560, y: cy - 40 + z * 170, s: 0.72 + 0.28 * (z + 1) / 2, z, o: 0.45 + 0.55 * (z + 1) / 2 };
  };
  const card = (text: string, hi: boolean) => (
    <div style={{ padding: "18px 28px", borderRadius: 22, background: hi ? "rgba(13,150,104,0.25)" : "rgba(14,20,26,0.86)", border: `1.5px solid ${hi ? C.teal : "rgba(255,255,255,0.12)"}`,
      font: `600 30px ${F.text}`, color: C.ink, whiteSpace: "nowrap", boxShadow: hi ? `0 0 50px -10px ${C.teal}` : "0 20px 50px -20px rgba(0,0,0,0.9)", display: "flex", alignItems: "center", gap: 14 }}>
      <span style={{ width: 12, height: 12, borderRadius: 6, background: C.teal, boxShadow: `0 0 10px ${C.teal}` }} />
      {text}
    </div>
  );
  const items = FACTS.map((f, i) => ({ f, ...orbit(i), hi: false }));
  const slot = orbit(FACTS.length);
  const typing = { x: cx, y: 850, s: 1.1, z: 1, o: 1 };
  const nf = { f: typed + (t < P.at + P.dur && Math.floor(t * 3) % 2 === 0 ? "|" : ""), x: lerp(typing.x, slot.x, join), y: lerp(typing.y, slot.y, join), s: lerp(typing.s, slot.s, join), z: lerp(typing.z, slot.z, join), o: lerp(1, slot.o, join), hi: true };
  const all = t > P.at ? [...items, nf] : items;
  return (
    <AbsoluteFill style={{ ...sceneMove(t, SC.memory as [number, number], { in: "zoom", out: "whip" }) }}>
      <Aurora t={t} />
      <Kicker t={t} at={a + 0.1} text="08 · MEMORY" x={110} y={90} />
      <Headline t={t} at={a + 0.15} end={b} title="It remembers you." hi={[1]} sub="What you tell it, and what it learns." x={110} y={130} size={84} />
      {/* the orbit's path and the core */}
      <svg width={W} height={H} style={{ position: "absolute", inset: 0 }}>
        <ellipse cx={cx} cy={cy - 40} rx={560} ry={170} fill="none" stroke="rgba(52,211,153,0.25)" strokeWidth={2} strokeDasharray="4 10" />
      </svg>
      {all.filter((c) => c.z < 0).map((c, i) => (
        <div key={`b${i}`} style={{ position: "absolute", left: c.x, top: c.y, transform: `translate(-50%, -50%) scale(${c.s})`, opacity: c.o, filter: "blur(1.5px)" }}>{card(c.f, c.hi)}</div>
      ))}
      <div style={{ position: "absolute", left: cx - 80, top: cy - 120, width: 160, height: 160 }}>
        <div style={{ position: "absolute", inset: -90, borderRadius: "50%", background: "radial-gradient(circle, rgba(52,211,153,0.35), transparent 70%)", transform: `scale(${1 + 0.1 * pulse(t, 12)})` }} />
        <LogoTile size={160} />
      </div>
      {all.filter((c) => c.z >= 0).map((c, i) => (
        <div key={`f${i}`} style={{ position: "absolute", left: c.x, top: c.y, transform: `translate(-50%, -50%) scale(${c.s})`, opacity: c.o }}>{card(c.f, c.hi)}</div>
      ))}
      <Shockwave t={t} at={53.05} x={cx} y={cy - 40} size={1300} dur={0.8} color={C.mint} />
    </AbsoluteFill>
  );
};

/* ======================= 54.5-64: the phone ======================= */

const Globe: React.FC<{ t: number; cx: number; cy: number; r: number }> = ({ t, cx, cy, r }) => {
  const rot = t * 0.22;
  const tilt = 0.35;
  const dots: React.ReactNode[] = [];
  for (let lat = -75; lat <= 75; lat += 9) {
    const la = (lat * Math.PI) / 180;
    const ring = Math.max(6, Math.round(40 * Math.cos(la)));
    for (let j = 0; j < ring; j++) {
      const lo = (j / ring) * Math.PI * 2 + rot;
      let x = Math.cos(la) * Math.sin(lo);
      let y = Math.sin(la);
      let z = Math.cos(la) * Math.cos(lo);
      const y2 = y * Math.cos(tilt) - z * Math.sin(tilt);
      z = y * Math.sin(tilt) + z * Math.cos(tilt);
      y = y2;
      const front = z > 0;
      dots.push(<circle key={`${lat}-${j}`} cx={cx + x * r} cy={cy - y * r} r={front ? 2.6 : 1.4} fill={front ? C.teal : "#1f6b58"} opacity={front ? 0.35 + 0.5 * z : 0.25} />);
      void x;
    }
  }
  return <>{dots}</>;
};

export const PhoneAct: React.FC<{ t: number }> = ({ t }) => {
  const [a, b] = SC.phone;
  const second = prog(t, MK.phoneScreen - 0.05, 0.15);
  const third = prog(t, MK.phoneCodoh - 0.05, 0.15);
  const ry = keys(t, [[a, 38], [56.0, -10], [60.0, -4], [64, -12]], easeInOut);
  const rx = 4 + Math.sin(t * 0.9) * 2;
  const y = 106 + Math.sin(t * 1.1) * 8 + (1 - easeOut5(prog(t, a, 0.6))) * 260;
  const arc = easeOut(prog(t, a + 0.4, 0.8));
  const p0 = [940, 250];
  const p1 = [1290, 150];
  const c = [1110, 20];
  const bez = (k: number) => [
    (1 - k) ** 2 * p0[0] + 2 * (1 - k) * k * c[0] + k * k * p1[0],
    (1 - k) ** 2 * p0[1] + 2 * (1 - k) * k * c[1] + k * k * p1[1],
  ];
  return (
    <AbsoluteFill style={{ ...sceneMove(t, SC.phone as [number, number], { in: "whip", out: "zoom" }) }}>
      <Aurora t={t} />
      <svg width={W} height={H} style={{ position: "absolute", inset: 0 }}>
        <Globe t={t} cx={1290} cy={560} r={470} />
        <path d={`M ${p0[0]} ${p0[1]} Q ${c[0]} ${c[1]} ${p1[0]} ${p1[1]}`} fill="none" stroke={C.teal} strokeWidth={3} strokeDasharray="1400" strokeDashoffset={1400 * (1 - arc)} opacity={0.8} />
        {arc >= 1
          ? [0, 0.33, 0.66].map((o, i) => {
              const k = (t * 0.7 + o) % 1;
              const [x, yy] = bez(k);
              return <circle key={i} cx={x} cy={yy} r={7} fill={C.mint} opacity={Math.sin(k * Math.PI)} style={{ filter: `drop-shadow(0 0 8px ${C.teal})` }} />;
            })
          : null}
      </svg>
      {/* the two ends: your PC and you */}
      <div style={{ position: "absolute", left: p0[0] - 120, top: p0[1] + 18, opacity: arc, font: `600 20px ${F.mono}`, letterSpacing: "0.14em", color: C.teal }}>YOUR PC AT HOME</div>
      <div style={{ position: "absolute", left: 1040, top: 36, opacity: arc, display: "flex", alignItems: "center", gap: 10, padding: "8px 16px", borderRadius: 999,
        background: "rgba(6,20,16,0.85)", border: `1px solid ${C.teal}66`, font: `600 20px ${F.text}`, color: C.mint }}>
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke={C.mint} strokeWidth="2.4"><rect x="5" y="11" width="14" height="10" rx="2" /><path d="M8 11V8a4 4 0 018 0v3" /></svg>
        Private, through Tailscale
      </div>
      <Kicker t={t} at={a + 0.15} text="09 · ON YOUR PHONE" x={140} y={300} />
      <Headline t={t} at={a + 0.2} end={MK.phoneScreen} title="Call it from anywhere." hi={[3]} sub="Your phone talks to your PC." x={140} y={360} size={76} />
      <Headline t={t} at={MK.phoneScreen + 0.05} end={MK.phoneCodoh} title="Your PC, in your hand." hi={[1]} sub="See the screen. Tap, type, take over." x={140} y={360} size={76} />
      <Headline t={t} at={MK.phoneCodoh + 0.05} end={b} title="Codoh asks. You say yes." hi={[0]} sub="Follow its work from anywhere." x={140} y={360} size={76} />
      {t > 58.3 && t < 60.3 ? (
        <div style={{ position: "absolute", left: 140, top: 640, opacity: within(t, [58.3, 60.3], 0.3, 0.3), transform: `translateY(${(1 - easeOut(prog(t, 58.3, 0.4))) * 30}px)` }}>
          <Chip label="“Hey Siri, ask Abdoh …”" size={32} />
        </div>
      ) : null}
      <AbsoluteFill style={{ perspective: 1800 }}>
        <div style={{ position: "absolute", inset: 0, transformStyle: "preserve-3d", transform: `rotateY(${ry}deg) rotateX(${rx}deg)`, transformOrigin: "1297px 540px" }}>
          <Phone x={1090} y={y} style={{ boxShadow: "0 0 0 2px #2c313b, 0 80px 160px -30px rgba(0,0,0,0.95), 0 0 120px -30px rgba(52,211,153,0.5)" }}>
            <div style={{ position: "absolute", inset: 0, opacity: 1 - second }}><Shot name="phone_call" ft={t - MK.phoneCall} /></div>
            {second > 0 ? <div style={{ position: "absolute", inset: 0, opacity: second * (1 - third) }}><Shot name="phone_screen" ft={t - MK.phoneScreen} /></div> : null}
            {third > 0 ? <div style={{ position: "absolute", inset: 0, opacity: third }}><Shot name="phone_codoh" ft={t - MK.phoneCodoh} /></div> : null}
            <Tap t={t} at={58.0} x={118} y={410} />
            <Tap t={t} at={58.8} x={250} y={455} />
            <Tap t={t} at={59.7} x={185} y={392} />
            <Tap t={t} at={61.0} x={195} y={158} />
            <Tap t={t} at={62.4} x={65} y={485} />
            {/* a glare that slides across the glass as it turns */}
            <div style={{ position: "absolute", inset: 0, background: `linear-gradient(115deg, transparent ${30 + ry}%, rgba(255,255,255,0.10) ${38 + ry}%, transparent ${46 + ry}%)` }} />
          </Phone>
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

/* ======================= 64-68: the numbers ======================= */

const STATS = [
  { big: (k: number) => `${(0.25 * k).toFixed(2)} s`, label: "to understand what you said", size: 330 },
  { big: (k: number) => `${Math.round(100 * k)}%`, label: "of speech recognition runs on your PC", size: 330 },
  { big: () => "Free.", label: "And open source.", size: 330 },
  { big: () => "Claude or ChatGPT", label: "on the plan you already have", size: 170 },
];

export const Stats: React.FC<{ t: number }> = ({ t }) => {
  const i = Math.min(STATS.length - 1, Math.floor(t - SC.stats[0]));
  const at = MK.stats[i];
  const s = STATS[i];
  const k = easeOut5(prog(t, at, 0.3));
  const out = easeIn(prog(t, at + 0.85, 0.15));
  const count = easeOut(prog(t, at, 0.45));
  return (
    <AbsoluteFill style={{ background: "#020304", overflow: "hidden" }}>
      <AbsoluteFill style={{ background: `radial-gradient(1000px 600px at 50% 50%, rgba(45,212,191,${0.25 * (1 - prog(t, at, 0.8))}), transparent 70%)` }} />
      {/* light bars sweeping across on each slam */}
      {[0, 1, 2].map((j) => (
        <div key={j} style={{ position: "absolute", top: 200 + j * 300 + (i % 2) * 80, left: -800 + prog(t, at, 0.6) * 3600 - j * 300, width: 700, height: 2,
          background: `linear-gradient(90deg, transparent, ${C.teal}, transparent)`, opacity: 0.7 }} />
      ))}
      {/* a ghost copy, huge, behind */}
      <AbsoluteFill style={{ display: "grid", placeContent: "center" }}>
        <div style={{ font: `900 ${s.size * 1.9}px ${F.black}`, color: "transparent", WebkitTextStroke: "2px rgba(52,211,153,0.15)", whiteSpace: "nowrap",
          transform: `scale(${lerp(1.3, 1.1, k)})`, letterSpacing: "-0.04em" }}>{s.big(1)}</div>
      </AbsoluteFill>
      <AbsoluteFill style={{ display: "grid", placeContent: "center", justifyItems: "center", transform: `${shake(t, [at], 24)} scale(${lerp(1.5, 1, k) * lerp(1, 1.25, out)})`,
        opacity: clamp(k * 2) * (1 - out), filter: out > 0 || k < 1 ? `blur(${(1 - k) * 16 + out * 20}px)` : undefined }}>
        <Chroma split={(1 - k) * 22} style={{ font: `700 ${s.size}px ${F.num}`, letterSpacing: "-0.03em", lineHeight: 1, whiteSpace: "nowrap",
          background: GRAD, WebkitBackgroundClip: "text", backgroundClip: "text", color: "transparent" }}>
          {s.big(count)}
        </Chroma>
        <div style={{ marginTop: 20, font: `600 50px ${F.display}`, color: C.ink, opacity: easeOut(prog(t, at + 0.15, 0.3)), letterSpacing: "-0.01em" }}>{s.label}</div>
      </AbsoluteFill>
      <Flash t={t} at={at} dur={0.18} max={0.35} />
    </AbsoluteFill>
  );
};

/* ======================= 68-72: the tunnel of everything else ======================= */

const FEATURES = [
  "Your own commands", "Modes", "WiZ lamps", "Timers", "Reminders", "Screenshots", "Volume and music", "Opens any app",
  "Act as a teacher", "Draws diagrams", "Maths in LaTeX", "Photos on the board", "The board as a PDF", "Changes its own settings",
  "“Undo that”", "Interrupt it", "Keep talking, no wake word", "“Stop listening”", "Lowers other sounds", "Hears you over itself",
  "Answers in your language", "Natural voices", "Memory", "Learns lessons", "Files both ways", "Phone notifications",
  "Your phone's camera", "“Hey Siri, ask Abdoh”", "Tap and type on your PC", "Codoh in your pocket", "Speech on your graphics card",
  "Ctrl+Alt+Space", "Lives in the tray", "Your mail and calendar", "Searches the web", "A catalog of it all",
];

export const Tunnel: React.FC<{ t: number }> = ({ t }) => {
  const [a] = SC.tunnel;
  const e = t - a;
  const travel = e * 1700 + easeIn(prog(t, 70.6, 1.4)) * 4200;
  const warp = easeIn(prog(t, 70.8, 1.2));
  return (
    <AbsoluteFill style={{ background: "#020406", overflow: "hidden" }}>
      <AbsoluteFill style={{ background: "radial-gradient(circle at 50% 50%, rgba(45,212,191,0.18), transparent 50%)" }} />
      <AbsoluteFill style={{ perspective: 900 }}>
        <div style={{ position: "absolute", left: W / 2, top: H / 2, transformStyle: "preserve-3d" }}>
          {FEATURES.map((f, i) => {
            const ang = i * 2.39996 + 0.4;
            const r = 560 + 260 * hash(i + 2);
            const z = -i * 190 - 500 + travel;
            if (z > 850 || z < -7000) return null;
            const fog = clamp((z + 7000) / 3500) * (1 - prog(z, 500, 350));
            return (
              <div key={i} style={{ position: "absolute", transform: `translate3d(${Math.cos(ang) * r}px, ${Math.sin(ang) * r * 0.6}px, ${z}px) translate(-50%, -50%)`, opacity: fog }}>
                <Chip label={f} size={38} color={i % 4 === 0 ? C.mint : C.teal} />
              </div>
            );
          })}
        </div>
      </AbsoluteFill>
      <Streaks t={t} amount={0.25 + warp * 0.9} />
      <AbsoluteFill style={{ background: "radial-gradient(ellipse 600px 260px at 50% 50%, rgba(2,4,6,0.92), transparent 100%)", opacity: 1 - easeIn(prog(t, 70.9, 0.5)) }} />
      <AbsoluteFill style={{ display: "grid", placeContent: "center", justifyItems: "center", opacity: 1 - easeIn(prog(t, 70.9, 0.5)),
        transform: `scale(${lerp(1, 1.6, easeIn(prog(t, 70.9, 0.6)))})` }}>
        <Words t={t} at={a + 0.15} text="And that's not even" size={96} weight={700} style={{ textShadow: "0 10px 60px #000" }} />
        <Words t={t} at={a + 0.55} text="half of it." size={96} weight={700} hi={[0, 1, 2]} style={{ textShadow: "0 10px 60px #000" }} />
      </AbsoluteFill>
      <AbsoluteFill style={{ background: "#fff", opacity: easeIn(prog(t, 71.6, 0.4)) * 0.95 }} />
    </AbsoluteFill>
  );
};

/* ======================= 72-80: the finale ======================= */

function finaleParticles(t: number): ParticleState {
  const L0 = MK.logo;
  return {
    t, amp: 0, ripple: 0.6 + 1.5 * Math.exp(-Math.max(0, t - L0) / 0.5), ring: 0, ringR: 1.6,
    logo: easeInOut(prog(t, L0 + 0.15, 1.35)), burst: 3.5, collapse: 0, size: 2.2,
    opacity: 1 - easeIn(prog(t, 73.75, 0.3)), logoY: 0,
    cam: [keys(t, [[L0, 4], [73.6, 0]]), keys(t, [[L0, 6], [73.6, 0]]), keys(t, [[L0, 26], [73.6, 20]])], look: [0, keys(t, [[L0, -2], [73.6, 0]]), 0],
  };
}

export const Finale: React.FC<{ t: number }> = ({ t }) => {
  const L0 = MK.logo;
  const lock = prog(t, 73.7, 0.12);
  const settle = easeInOut(prog(t, 73.95, 0.6));
  const tile = lerp(356 / 0.72, 210, settle);
  const tileY = lerp(540, 290, settle);
  const chime = MK.chime;
  // the logo's wave flips on the chime: Abdoh heard you
  const flip = t < chime ? 1 : Math.cos(prog(t, chime, 0.5) * Math.PI * 2);
  const glow = Math.exp(-Math.max(0, t - chime) / 0.6) * (t > chime ? 1 : 0);
  const end = easeIn(prog(t, 79.0, 1.0));
  return (
    <AbsoluteFill style={{ background: C.bg, overflow: "hidden" }}>
      <AbsoluteFill style={{ transform: shake(t, [L0], 30) }}>
        <Aurora t={t} strength={easeOut(prog(t, 73.7, 0.8))} />
        {t < 74.2 ? <Particles s={finaleParticles(t)} width={W} height={H} /> : null}
        <Shockwave t={t} at={L0} size={2800} dur={1.2} width={12} />
        <Shockwave t={t} at={73.72} size={1400} dur={0.7} color={C.mint} width={5} />
        <Shockwave t={t} at={chime} x={960} y={tileY} size={1500} dur={1.0} width={5} />
        <Shockwave t={t} at={chime + 0.18} x={960} y={tileY} size={1000} dur={0.9} color={C.mint} width={3} />
        {lock > 0 ? (
          <div style={{ position: "absolute", left: 960 - tile / 2, top: tileY - tile / 2, width: tile, height: tile, opacity: lock, transform: `scale(${1 + glow * 0.06})` }}>
            <div style={{ position: "absolute", inset: 0, borderRadius: tile * 0.25, background: "linear-gradient(135deg, #0d9668, #13b2a3)", opacity: settle,
              boxShadow: `0 40px 160px -30px rgba(19,178,163,0.8), 0 0 ${120 * glow}px ${20 * glow}px rgba(52,211,153,0.6)` }} />
            <div style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center", filter: `drop-shadow(0 0 ${30 * (1 - settle)}px rgba(167,243,208,0.9))` }}>
              <LogoGlyph size={tile * 0.72} wave={flip} />
            </div>
          </div>
        ) : null}
        <div style={{ position: "absolute", top: 410, width: W, display: "flex", justifyContent: "center" }}>
          {"Abdoh".split("").map((ch, i) => {
            const at = 74.3 + i * BEAT / 4;
            const k = easeOut5(prog(t, at, 0.3));
            return (
              <Chroma key={i} split={t < at ? 0 : (1 - k) * 18} style={{ display: "inline-block", font: `700 210px ${F.display}`, letterSpacing: "-0.045em", color: C.ink,
                transform: `scale(${lerp(2, 1, k)})`, opacity: k, filter: k < 1 ? `blur(${(1 - k) * 10}px)` : undefined }}>
                {ch}
              </Chroma>
            );
          })}
        </div>
        <div style={{ position: "absolute", top: 680, width: W, textAlign: "center" }}>
          <Words t={t} at={74.95} text="Just say it." hi={[0, 1, 2]} size={86} weight={700} stagger={0.1} />
        </div>
        <div style={{ position: "absolute", top: 820, width: W, display: "flex", justifyContent: "center", gap: 20,
          opacity: easeOut(prog(t, 75.45, 0.4)), transform: `translateY(${(1 - easeOut(prog(t, 75.45, 0.4))) * 24}px)` }}>
          <div style={{ padding: "16px 30px", borderRadius: 999, background: GRAD, color: "#032019", font: `700 32px ${F.display}` }}>Free for Windows</div>
          <div style={{ padding: "16px 30px", borderRadius: 999, border: `1px solid ${C.teal}66`, background: "rgba(52,211,153,0.08)", color: C.mint, font: `600 32px ${F.text}` }}>
            mohdessam77.github.io/abdoh_the_assistant
          </div>
        </div>
      </AbsoluteFill>
      <Flash t={t} at={L0} dur={0.6} max={1} />
      <Flash t={t} at={73.72} dur={0.25} max={0.3} color={C.mint} />
      <AbsoluteFill style={{ background: "#000", opacity: end }} />
    </AbsoluteFill>
  );
};

