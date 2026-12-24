import React from "react";
import {
  AbsoluteFill,
  Audio,
  Sequence,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { StudioBackdrop } from "./components/Backdrop";
import { Scene1Split } from "./scenes/Scene1Split";
import { Scene2Agents } from "./scenes/Scene2Agents";
import { Scene3Orchestrate } from "./scenes/Scene3Orchestrate";
import { Scene4Voice } from "./scenes/Scene4Voice";
import { Scene5CloudPhone } from "./scenes/Scene5CloudPhone";
import { Scene6Craft } from "./scenes/Scene6Craft";
import { Scene7Finale } from "./scenes/Scene7Finale";
import { FPS, SCENES } from "./theme";

export const CodohLaunch: React.FC = () => {
  const rawFrame = useCurrentFrame();
  const { fps } = useVideoConfig();
  // All scene choreography is authored on a 60fps reference timeline (120 BPM = 30f/beat).
  // Scaling by FPS / fps keeps exact beat lock at both 30fps (LinkedIn/YouTube) and 60fps.
  const ratio = FPS / fps;
  const frame = rawFrame * ratio;
  const toComp = (refFrames: number) => Math.round(refFrames / ratio);

  // Dynamic ambient light mood shifts subtly across the 7 acts
  const isOriginAbdoh = frame < 240;
  const isVoiceCall = frame >= 1785 && frame < 2040;
  const isFinaleBridge = frame >= 3120 && frame < 3330;

  const primaryOrb = isOriginAbdoh
    ? "rgba(19, 178, 163, 0.24)"
    : isVoiceCall
      ? "rgba(46, 199, 245, 0.24)"
      : isFinaleBridge
        ? "rgba(19, 178, 163, 0.22)"
        : "rgba(79, 70, 229, 0.26)";

  const secondaryOrb = isOriginAbdoh
    ? "rgba(79, 70, 229, 0.14)"
    : "rgba(46, 199, 245, 0.18)";

  return (
    <AbsoluteFill>
      <StudioBackdrop
        frame={frame}
        primaryOrb={primaryOrb}
        secondaryOrb={secondaryOrb}
      />

      {/* Beat-locked 120 BPM original soundtrack + tactile SFX */}
      <Audio src={staticFile("audio/soundtrack.mp3")} volume={1} />

      <Sequence from={toComp(SCENES.split.start)} durationInFrames={toComp(SCENES.split.duration)}>
        <Scene1Split frame={frame - SCENES.split.start} />
      </Sequence>

      <Sequence from={toComp(SCENES.agents.start)} durationInFrames={toComp(SCENES.agents.duration)}>
        <Scene2Agents frame={frame - SCENES.agents.start} />
      </Sequence>

      <Sequence from={toComp(SCENES.orchestrate.start)} durationInFrames={toComp(SCENES.orchestrate.duration)}>
        <Scene3Orchestrate frame={frame - SCENES.orchestrate.start} />
      </Sequence>

      <Sequence from={toComp(SCENES.voice.start)} durationInFrames={toComp(SCENES.voice.duration)}>
        <Scene4Voice frame={frame - SCENES.voice.start} />
      </Sequence>

      <Sequence from={toComp(SCENES.cloudPhone.start)} durationInFrames={toComp(SCENES.cloudPhone.duration)}>
        <Scene5CloudPhone frame={frame - SCENES.cloudPhone.start} />
      </Sequence>

      <Sequence from={toComp(SCENES.craft.start)} durationInFrames={toComp(SCENES.craft.duration)}>
        <Scene6Craft frame={frame - SCENES.craft.start} />
      </Sequence>

      <Sequence from={toComp(SCENES.finale.start)} durationInFrames={toComp(SCENES.finale.duration)}>
        <Scene7Finale frame={frame - SCENES.finale.start} />
      </Sequence>
    </AbsoluteFill>
  );
};
