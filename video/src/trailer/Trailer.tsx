import React from "react";
import { AbsoluteFill, Html5Audio, staticFile, useCurrentFrame } from "remotion";
import { Grain, Subtitles, Vignette } from "./fx";
import { C, F, FPS, SC } from "./kit";
import { ColdAndDrop, Home, MovieMode, SayIt, Watch } from "./scenesA";
import { Codoh, Finale, Interrupt, Memory, PhoneAct, Stats, Teach, Tunnel } from "./scenesB";

/* Abdoh's launch trailer: 80 s. src/trailer.json has every scene, mark and spoken line;
   tools/trailer_voices.py and tools/trailer_music.py make the audio from it. */

const ACTS: [keyof typeof SC | "coldDrop", React.FC<{ t: number }>, [number, number]][] = [
  ["coldDrop", ColdAndDrop, [0, SC.drop[1]]],
  ["say", SayIt, SC.say],
  ["movie", MovieMode, SC.movie],
  ["home", Home, SC.home],
  ["watch", Watch, SC.watch],
  ["codoh", Codoh, SC.codoh],
  ["teach", Teach, SC.teach],
  ["interrupt", Interrupt, SC.interrupt],
  ["memory", Memory, SC.memory],
  ["phone", PhoneAct, SC.phone],
  ["stats", Stats, SC.stats],
  ["tunnel", Tunnel, SC.tunnel],
  ["finale", Finale, SC.finale],
];

export const Trailer: React.FC = () => {
  const frame = useCurrentFrame();
  const t = frame / FPS;
  return (
    <AbsoluteFill style={{ background: C.bg, fontFamily: F.text, overflow: "hidden" }}>
      {ACTS.map(([name, Scene, [a, b]]) => (t >= a && t < b ? <Scene key={name} t={t} /> : null))}
      <Subtitles t={t} skip={["a_long", "p_wait", "a_call"]} bottom={(tt) => (tt >= SC.movie[0] && tt < SC.movie[1] ? 178 : 60)} />
      <Vignette strength={0.55} />
      <Grain t={t} opacity={0.06} />
      <Html5Audio src={staticFile("audio/trailer/mix.wav")} />
    </AbsoluteFill>
  );
};
