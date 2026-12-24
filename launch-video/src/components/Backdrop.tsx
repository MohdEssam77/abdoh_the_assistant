import React from "react";
import { AbsoluteFill, random } from "remotion";
import { BEAT, COLORS, HEIGHT, WIDTH } from "../theme";

const PARTICLES = Array.from({ length: 28 }, (_, i) => ({
  id: i,
  x: random(`px-${i}`) * WIDTH,
  y: random(`py-${i}`) * HEIGHT,
  size: 1.5 + random(`ps-${i}`) * 2.5,
  speedX: (random(`pvx-${i}`) - 0.5) * 0.28,
  speedY: -0.15 - random(`pvy-${i}`) * 0.35,
  alpha: 0.14 + random(`pa-${i}`) * 0.28,
  hue: i % 3 === 0 ? COLORS.waveMid : i % 3 === 1 ? COLORS.accent : COLORS.abdohGlow,
}));

export const StudioBackdrop: React.FC<{
  frame: number;
  primaryOrb?: string;
  secondaryOrb?: string;
  orbShiftX?: number;
  gridOpacity?: number;
}> = ({
  frame,
  primaryOrb = "rgba(79, 70, 229, 0.24)",
  secondaryOrb = "rgba(46, 199, 245, 0.16)",
  orbShiftX = 0,
  gridOpacity = 0.22,
}) => {
  // Subtle beat-locked ambient breath at 120 BPM
  const beatPhase = (frame % BEAT) / BEAT;
  const beatPulse = Math.exp(-beatPhase * 5.2) * 0.08;

  return (
    <AbsoluteFill
      style={{
        background: `radial-gradient(120% 90% at 50% 0%, #101526 0%, ${COLORS.bg} 55%, ${COLORS.bgDeep} 100%)`,
        overflow: "hidden",
      }}
    >
      {/* Primary architectural light orb */}
      <div
        style={{
          position: "absolute",
          width: 1100,
          height: 1100,
          left: WIDTH * 0.5 - 550 + orbShiftX + Math.sin(frame * 0.012) * 45,
          top: -280 + Math.cos(frame * 0.01) * 30,
          borderRadius: "50%",
          background: `radial-gradient(circle, ${primaryOrb} 0%, transparent 68%)`,
          transform: `scale(${1 + beatPulse})`,
          pointerEvents: "none",
        }}
      />

      {/* Secondary cyan wave orb */}
      <div
        style={{
          position: "absolute",
          width: 960,
          height: 960,
          right: -140 - orbShiftX * 0.5 + Math.cos(frame * 0.014) * 40,
          bottom: -360 + Math.sin(frame * 0.011) * 28,
          borderRadius: "50%",
          background: `radial-gradient(circle, ${secondaryOrb} 0%, transparent 68%)`,
          transform: `scale(${1 + beatPulse * 0.8})`,
          pointerEvents: "none",
        }}
      />

      {/* Subtle architectural dot matrix with radial mask */}
      <div
        style={{
          position: "absolute",
          inset: 0,
          opacity: gridOpacity,
          backgroundImage:
            "radial-gradient(rgba(165, 180, 252, 0.32) 1px, transparent 1px)",
          backgroundSize: "42px 42px",
          maskImage:
            "radial-gradient(ellipse 75% 68% at 50% 48%, rgba(0,0,0,0.85) 0%, transparent 100%)",
          WebkitMaskImage:
            "radial-gradient(ellipse 75% 68% at 50% 48%, rgba(0,0,0,0.85) 0%, transparent 100%)",
          pointerEvents: "none",
        }}
      />

      {/* Deterministic subtle ambient light particles */}
      <svg
        width={WIDTH}
        height={HEIGHT}
        style={{ position: "absolute", inset: 0, pointerEvents: "none" }}
      >
        {PARTICLES.map((p) => {
          const x = ((p.x + frame * p.speedX) % WIDTH + WIDTH) % WIDTH;
          const y = ((p.y + frame * p.speedY) % HEIGHT + HEIGHT) % HEIGHT;
          const twinkle = 0.65 + 0.35 * Math.sin(frame * 0.06 + p.id * 1.9);
          return (
            <circle
              key={p.id}
              cx={x}
              cy={y}
              r={p.size}
              fill={p.hue}
              opacity={p.alpha * twinkle}
            />
          );
        })}
      </svg>

      {/* Subtle cinema edge vignette */}
      <div
        style={{
          position: "absolute",
          inset: 0,
          background:
            "radial-gradient(ellipse 85% 82% at 50% 50%, transparent 55%, rgba(3, 5, 10, 0.68) 100%)",
          pointerEvents: "none",
        }}
      />
    </AbsoluteFill>
  );
};
