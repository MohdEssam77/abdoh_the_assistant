import React from "react";
import { AbsoluteFill } from "remotion";
import { StudioBackdrop } from "./components/Backdrop";
import {
  ClaudeIcon,
  CodohLogo,
  GeminiIcon,
  OpenAIIcon,
  OpenCodeIcon,
} from "./components/BrandIcons";
import { LivingWave } from "./components/LivingWave";
import { COLORS, FONT_SANS, HEIGHT, WIDTH } from "./theme";

/**
 * Clean 1920x1080 LinkedIn / YouTube thumbnail poster for the Codoh launch video.
 */
export const CodohPoster: React.FC = () => (
  <AbsoluteFill style={{ fontFamily: FONT_SANS, color: COLORS.text }}>
    <StudioBackdrop
      frame={360}
      primaryOrb="rgba(79, 70, 229, 0.3)"
      secondaryOrb="rgba(46, 199, 245, 0.22)"
    />
    <LivingWave
      frame={360}
      yCenter={HEIGHT * 0.36}
      amplitude={34}
      frequency={2.1}
      speed={0}
      opacity={0.72}
      strokeWidth={4.5}
      colors={[COLORS.indigoLight, COLORS.waveMid, COLORS.abdohGlow]}
      xStart={80}
      xEnd={WIDTH - 80}
      echoes={3}
      envelope
      id="poster-wave"
    />

    <div
      style={{
        position: "absolute",
        inset: 0,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        textAlign: "center",
        gap: 20,
      }}
    >
      <div
        style={{
          padding: "9px 22px",
          borderRadius: 999,
          background: "rgba(129, 140, 248, 0.16)",
          border: "1px solid rgba(165, 180, 252, 0.35)",
          color: "#c7d2fe",
          fontSize: 20,
          fontWeight: 700,
        }}
      >
        Now an app of its own · Free &amp; Open Source
      </div>

      <CodohLogo size={210} glow={1.0} idPrefix="poster-logo" />

      <div
        style={{
          fontSize: 112,
          fontWeight: 800,
          letterSpacing: "-0.045em",
          lineHeight: 0.98,
          background: `linear-gradient(125deg, #ffffff 15%, #c7d2fe 58%, ${COLORS.waveMid} 100%)`,
          WebkitBackgroundClip: "text",
          WebkitTextFillColor: "transparent",
        }}
      >
        Meet Codoh
      </div>

      <div style={{ fontSize: 38, fontWeight: 550, color: COLORS.muted, letterSpacing: "-0.02em" }}>
        All your coding agents. One app.{" "}
        <span style={{ color: "#f8fafc", fontWeight: 700 }}>Code that listens.</span>
      </div>

      <div style={{ display: "flex", gap: 18, marginTop: 18 }}>
        {[
          { name: "Claude Code", icon: <ClaudeIcon size={26} /> },
          { name: "Codex", icon: <OpenAIIcon size={26} color="#f1f5f9" /> },
          { name: "Antigravity", icon: <GeminiIcon size={26} idPrefix="p-gem" /> },
          { name: "OpenCode", icon: <OpenCodeIcon size={24} color="#22d3ee" /> },
        ].map((item) => (
          <div
            key={item.name}
            style={{
              padding: "12px 24px",
              borderRadius: 16,
              background: "rgba(18, 22, 34, 0.9)",
              border: "1px solid rgba(255,255,255,0.14)",
              display: "flex",
              alignItems: "center",
              gap: 12,
              fontSize: 22,
              fontWeight: 650,
            }}
          >
            {item.icon}
            {item.name}
          </div>
        ))}
      </div>
    </div>
  </AbsoluteFill>
);
