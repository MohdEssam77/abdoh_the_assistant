import React from "react";
import { AbsoluteFill, Html5Audio, Img, Sequence, staticFile, useCurrentFrame } from "remotion";
import { Office3D } from "./Office3D";
import { footageSrc } from "./Footage";
import { AppWindow, Caption, LogoTile, Phone, Pointer, Subtitle, Tap } from "./ui";
import { C, FONT, TL, easeInOut, easeOut, keys, lerp, prog, sec } from "./theme";

const S = TL.scenes;
const W = 1920;
const H = 1080;

/* Recorded footage at time t of a scene that starts at `start`. */
const Shot: React.FC<{ name: string; t: number; start: number; style?: React.CSSProperties }> = ({ name, t, start, style }) => (
  <Img src={footageSrc(name, Math.round((t - start) * TL.fps))} style={{ display: "block", width: "100%", height: "100%", ...style }} />
);

/* How much of a scene is on screen: in over 0.3 s, out over the last 0.2 s. */
const inOut = (t: number, [a, b]: number[], inDur = 0.3, outDur = 0.2) => easeOut(prog(t, a, inDur)) * (1 - prog(t, b - outDur, outDur));

const Backdrop: React.FC = () => (
  <AbsoluteFill style={{ background: `radial-gradient(1300px 760px at 50% 118%, rgba(45, 212, 191, 0.14), transparent 70%),
    radial-gradient(900px 620px at 8% -12%, rgba(52, 211, 153, 0.09), transparent 70%), ${C.bg}` }} />
);

/* ---------- 1. intro: the dark office, the lamps, work mode, into the screen ---------- */
const Intro: React.FC<{ t: number }> = ({ t }) => {
  const toScreen = prog(t, 16.25, 0.25);
  return (
    <AbsoluteFill>
      <Office3D t={t} width={W} height={H} />
      {/* a soft vignette */}
      <AbsoluteFill style={{ background: "radial-gradient(ellipse at center, transparent 55%, rgba(0,0,0,0.55) 100%)", opacity: 1 - toScreen }} />
      {toScreen > 0 ? <AbsoluteFill style={{ opacity: toScreen }}><Shot name="home" t={16.5} start={16.5} /></AbsoluteFill> : null}
    </AbsoluteFill>
  );
};

/* ---------- 2. home: from the monitor into a window; a reminder by voice ---------- */
const Home: React.FC<{ t: number }> = ({ t }) => {
  const k = easeInOut(prog(t, 16.75, 0.6));
  const out = prog(t, S.home[1] - 0.2, 0.2);
  const x = lerp(0, 230, k);
  const y = lerp(-34, 196, k);
  const w = lerp(W, 1460, k);
  const h = lerp(H + 34, 855, k);
  return (
    <AbsoluteFill style={{ opacity: 1 - out }}>
      <Backdrop />
      <AppWindow x={x} y={y + out * 30} w={w} h={h} cssW={1280} cssH={720}
        style={{ borderRadius: lerp(0, 16, k) }}>
        <Shot name="home" t={t} start={16.5} />
      </AppWindow>
      <Caption t={t} at={17.05} end={S.home[1]} title="Just say it." hi={[1, 2]} sub="Reminders, timers, music, apps and questions." x={230} y={56} />
    </AbsoluteFill>
  );
};

/* ---------- 3. watch: a form on the left, Abdoh watching on the right ---------- */
const TAX_ID = "+49 151 2345 6789";
const TaxForm: React.FC<{ t: number }> = ({ t }) => {
  const typed = TAX_ID.slice(0, Math.round(TAX_ID.length * prog(t, 22.2, 1.0)));
  const wrong = prog(t, 23.5, 0.25);
  const focused = t >= 22.05;
  const field = (label: string, value: string, opts: { focus?: boolean; error?: number; caret?: boolean } = {}) => (
    <div style={{ display: "grid", gap: 8 }}>
      <div style={{ font: `600 19px ${FONT.text}`, color: "#3b4250" }}>{label}</div>
      <div style={{ height: 54, borderRadius: 10, padding: "0 18px", display: "flex", alignItems: "center", font: `22px ${FONT.text}`, color: "#151821",
        background: "#fff", border: `2px solid ${opts.error ? `rgba(220, 38, 38, ${0.4 + 0.6 * opts.error})` : opts.focus ? "#2f6fde" : "#d5d9e2"}`,
        boxShadow: opts.error ? `0 0 0 ${6 * opts.error}px rgba(220, 38, 38, 0.15)` : opts.focus ? "0 0 0 4px rgba(47,111,222,0.15)" : "none" }}>
        {value}
        {opts.caret && Math.floor(t * 2.2) % 2 === 0 ? <span style={{ width: 2, height: 26, background: "#151821", marginLeft: 2 }} /> : null}
      </div>
    </div>
  );
  return (
    <div style={{ width: "100%", height: "100%", background: "#f4f6fa", padding: "34px 44px", boxSizing: "border-box", display: "grid", gap: 22, alignContent: "start", position: "relative" }}>
      <div>
        <div style={{ font: `700 32px ${FONT.display}`, color: "#151821" }}>Tax return 2026</div>
        <div style={{ font: `20px ${FONT.text}`, color: "#5b6170", marginTop: 4 }}>Step 1 of 4 · Personal details</div>
      </div>
      {field("Full name", "Alex Morgan")}
      {field("Date of birth", "14 / 03 / 1998")}
      {field("Tax ID (11 digits)", typed, { focus: focused, error: wrong, caret: focused && t < 23.5 })}
      {wrong > 0 ? (
        <div style={{ marginTop: -10, display: "flex", gap: 10, alignItems: "center", font: `600 18px ${FONT.text}`, color: "#b91c1c", opacity: wrong }}>
          <LogoTile size={26} /> Abdoh: that's your phone number, not your tax ID.
        </div>
      ) : null}
      {field("Street and number", "12 Garden Street")}
    </div>
  );
};

const Watch: React.FC<{ t: number }> = ({ t }) => {
  const a = inOut(t, S.watch);
  const px = keys(t, [[21.2, 600], [22.0, 430]]);
  const py = keys(t, [[21.2, 700], [22.0, 402]]);
  return (
    <AbsoluteFill style={{ opacity: a }}>
      <Backdrop />
      <AppWindow x={90} y={210 + (1 - a) * 40} w={860} h={800} cssW={860} cssH={766} title="Tax return 2026">
        <TaxForm t={t} />
        <Pointer x={px} y={py} down={t > 22.0 && t < 22.12} />
      </AppWindow>
      <AppWindow x={990} y={210 + (1 - a) * 40} w={840} h={800} cssW={960} cssH={900} fy={330}>
        <Shot name="watch" t={t} start={S.watch[0]} />
      </AppWindow>
      <Caption t={t} at={21.1} end={S.watch[1]} title="It watches your screen" hi={[2, 3]} sub="and tells you when something's wrong." x={90} y={56} />
    </AbsoluteFill>
  );
};

/* ---------- 4-7. pages in a big window, the camera zooming inside it ---------- */
const PageScene: React.FC<{
  t: number; range: number[]; shot: string; zoom: [number, number][]; fx: [number, number][]; fy: [number, number][];
  title: string; hi: number[]; sub: string;
}> = ({ t, range, shot, zoom, fx, fy, title, hi, sub }) => {
  const a = inOut(t, range);
  return (
    <AbsoluteFill style={{ opacity: a }}>
      <Backdrop />
      <AppWindow x={160} y={186 + (1 - a) * 40} w={1600} h={860} cssW={1600} cssH={900} zoom={keys(t, zoom)} fx={keys(t, fx)} fy={keys(t, fy)}>
        <Shot name={shot} t={t} start={range[0]} />
      </AppWindow>
      <Caption t={t} at={range[0] + 0.1} end={range[1]} title={title} hi={hi} sub={sub} x={160} y={50} />
    </AbsoluteFill>
  );
};

/* ---------- 8. the phone: a call, then the PC's screen under your finger ---------- */
const PhoneScene: React.FC<{ t: number }> = ({ t }) => {
  const a = inOut(t, S.phone, 0.4);
  const second = prog(t, 45.55, 0.15);
  const third = prog(t, 49.45, 0.15); // Codoh on the phone
  return (
    <AbsoluteFill style={{ opacity: a }}>
      <Backdrop />
      <div style={{ position: "absolute", left: 1180, top: 300, width: 560, height: 560, borderRadius: "50%", background: "radial-gradient(circle, rgba(52,211,153,0.22), transparent 65%)" }} />
      <Phone x={1230} y={106 + (1 - a) * 80}>
        <div style={{ position: "absolute", inset: 0, opacity: 1 - second }}><Shot name="phone_call" t={t} start={43.0} /></div>
        {second > 0 ? <div style={{ position: "absolute", inset: 0, opacity: second * (1 - third) }}><Shot name="phone_screen" t={t} start={45.6} /></div> : null}
        {third > 0 ? <div style={{ position: "absolute", inset: 0, opacity: third }}><Shot name="phone_codoh" t={t} start={49.5} /></div> : null}
        <Tap t={t} at={46.6} x={118} y={410} />
        <Tap t={t} at={47.4} x={250} y={455} />
        <Tap t={t} at={48.3} x={185} y={392} />
        <Tap t={t} at={50.3} x={195} y={158} />
        <Tap t={t} at={51.7} x={65} y={485} />
      </Phone>
      <Caption t={t} at={43.1} end={45.6} title="Call it from anywhere." hi={[3]} sub="Your phone talks to your PC, privately." x={160} y={400} />
      <Caption t={t} at={45.65} end={49.5} title="See and control your PC." hi={[4]} sub="Or just say “Hey Siri, ask Abdoh”." x={160} y={400} />
      <Caption t={t} at={49.55} end={S.phone[1]} title="Codoh, in your pocket." hi={[0]} sub="Follow its work and say yes from anywhere." x={160} y={400} />
    </AbsoluteFill>
  );
};

/* ---------- 9. outro: the lit office behind the logo ---------- */
const Outro: React.FC<{ t: number }> = ({ t }) => {
  const o = t - S.outro[0];
  const parts = [0.25, 0.4, 0.55, 0.7].map((d) => easeOut(prog(o, d, 0.45)));
  const flipFrom = S.outro[0] + 1; // the logo's wave flips on every beat, a second in
  const beats = Math.max(0, (t - flipFrom) / 0.5);
  const from = Math.floor(beats) % 2 === 0 ? 1 : -1;
  const wave = t < flipFrom ? 1 : from - 2 * from * easeInOut(((beats % 1) - 0.75) / 0.25);
  return (
    <AbsoluteFill>
      <Office3D t={t} outro outroT={o} width={W} height={H} />
      <AbsoluteFill style={{ background: "radial-gradient(ellipse at center, rgba(8,10,14,0.62) 0%, rgba(8,10,14,0.88) 70%)", opacity: easeOut(prog(o, 0, 0.6)) }} />
      <AbsoluteFill style={{ background: "#000", opacity: 1 - easeOut(prog(o, 0, 0.35)) }} />
      <AbsoluteFill style={{ display: "grid", placeContent: "center", justifyItems: "center", gap: 24 }}>
        <div style={{ opacity: parts[0], transform: `scale(${0.75 + 0.25 * parts[0]})` }}>
          <LogoTile size={210} wave={wave} style={{ boxShadow: "0 30px 90px -20px rgba(19, 178, 163, 0.65)" }} />
        </div>
        <div style={{ font: `700 124px ${FONT.display}`, letterSpacing: "-0.035em", color: C.text, lineHeight: 1, marginTop: 8, opacity: parts[1], transform: `translateY(${(1 - parts[1]) * 26}px)` }}>Abdoh</div>
        <div style={{ font: `500 44px ${FONT.display}`, color: C.muted, opacity: parts[2], transform: `translateY(${(1 - parts[2]) * 26}px)` }}>A free voice assistant for your Windows PC</div>
        <div style={{ marginTop: 12, font: `600 32px ${FONT.text}`, color: C.teal, padding: "14px 30px", borderRadius: 999, background: "rgba(52,211,153,0.1)",
          border: "1px solid rgba(52,211,153,0.3)", opacity: parts[3], transform: `translateY(${(1 - parts[3]) * 26}px)` }}>mohdessam77.github.io/abdoh_the_assistant</div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

export const Launch: React.FC = () => {
  const frame = useCurrentFrame();
  const t = frame / TL.fps;
  const span = (r: number[]) => ({ from: sec(r[0]), durationInFrames: sec(r[1]) - sec(r[0]) });
  return (
    <AbsoluteFill style={{ background: C.bg, fontFamily: FONT.text }}>
      <Sequence {...span(S.intro)}><Intro t={t} /></Sequence>
      <Sequence {...span(S.home)}><Home t={t} /></Sequence>
      <Sequence {...span(S.watch)}><Watch t={t} /></Sequence>
      <Sequence {...span(S.board)}>
        <PageScene t={t} range={S.board} shot="board" title="It teaches, on a board." hi={[2]} sub="Equations, code and diagrams, step by step."
          zoom={[[26.4, 1], [27.3, 1.3], [31.5, 1.36]]} fx={[[26.4, 800], [27.3, 900]]} fy={[[26.4, 450], [27.3, 380], [28.6, 470], [30.0, 560]]} />
      </Sequence>
      <Sequence {...span(S.codoh)}>
        <PageScene t={t} range={S.codoh} shot="codoh" title="Codoh: your coding assistant." hi={[0]} sub="It reads, fixes and tests your code. You just ask."
          zoom={[[31.6, 1.0], [32.2, 1.9], [32.9, 1.9], [33.6, 1.45], [36.9, 1.45], [37.6, 1.55]]}
          fx={[[31.6, 800], [32.2, 1050], [37.6, 1050]]} fy={[[31.6, 450], [32.2, 830], [32.9, 830], [33.6, 420], [36.9, 470], [37.6, 470]]} />
      </Sequence>
      <Sequence {...span(S.memory)}>
        <PageScene t={t} range={S.memory} shot="memory" title="It remembers you." hi={[1]} sub="What you tell it, across conversations."
          zoom={[[39, 1.25], [41, 1.38]]} fx={[[39, 910]]} fy={[[39, 560], [41, 600]]} />
      </Sequence>
      <Sequence {...span(S.lamps)}>
        <PageScene t={t} range={S.lamps} shot="lamps" title="Your lamps, by voice." hi={[1]} sub="WiZ colours, brightness and scenes."
          zoom={[[41, 1.7], [43, 1.85]]} fx={[[41, 700]]} fy={[[41, 320]]} />
      </Sequence>
      <Sequence {...span(S.phone)}><PhoneScene t={t} /></Sequence>
      <Sequence {...span(S.outro)}><Outro t={t} /></Sequence>

      {TL.voices.filter((v) => v.id !== "a_call" /* the call screen shows its own captions */).map((v) => (
        <Sequence key={v.id} from={0} durationInFrames={sec(TL.seconds)}>
          <Subtitle t={t} at={v.at} dur={(TL.durations as Record<string, number>)[v.id]} who={v.who} text={v.text} />
        </Sequence>
      ))}
      {TL.voices.map((v) => (
        <Sequence key={`a-${v.id}`} from={sec(v.at)}>
          <Html5Audio src={staticFile(`audio/${v.id}.wav`)} volume={v.who === "person" ? 1.0 : 0.95} />
        </Sequence>
      ))}
      <Html5Audio src={staticFile("audio/music.wav")} volume={0.85} />
    </AbsoluteFill>
  );
};
