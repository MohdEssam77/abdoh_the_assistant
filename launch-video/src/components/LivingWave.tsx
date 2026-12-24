import React from "react";
import { WIDTH, HEIGHT } from "../theme";

/**
 * The signature living sound wave that unites Abdoh and Codoh, and guides the
 * viewer's eye through every scene of the launch film.
 */
export const LivingWave: React.FC<{
  frame: number;
  yCenter?: number;
  amplitude?: number;
  frequency?: number;
  speed?: number;
  opacity?: number;
  strokeWidth?: number;
  colors?: [string, string, string];
  xStart?: number;
  xEnd?: number;
  echoes?: number;
  envelope?: boolean; // tapered ends like a voice waveform
  id?: string;
}> = ({
  frame,
  yCenter = HEIGHT / 2,
  amplitude = 38,
  frequency = 2.6,
  speed = 0.085,
  opacity = 0.9,
  strokeWidth = 4.5,
  colors = ["#5c9eff", "#2ec7f5", "#1abdc7"],
  xStart = 0,
  xEnd = WIDTH,
  echoes = 2,
  envelope = false,
  id = "living-wave",
}) => {
  const samples = 110;
  const span = Math.max(1, xEnd - xStart);

  const buildPath = (ampScale: number, phaseOffset: number, freqMult: number) => {
    let d = "";
    for (let i = 0; i <= samples; i++) {
      const u = i / samples;
      const x = xStart + u * span;
      const env = envelope ? Math.sin(u * Math.PI) ** 1.35 : 1;
      const primary = Math.sin(u * Math.PI * 2 * frequency * freqMult - frame * speed + phaseOffset);
      const harmonic =
        0.28 * Math.sin(u * Math.PI * 2 * (frequency * 1.9) - frame * speed * 1.45 + phaseOffset * 1.7);
      const y = yCenter + (primary + harmonic) * amplitude * ampScale * env;
      d += i === 0 ? `M ${x.toFixed(1)} ${y.toFixed(1)}` : ` L ${x.toFixed(1)} ${y.toFixed(1)}`;
    }
    return d;
  };

  const mainPath = buildPath(1, 0, 1);

  return (
    <svg
      width={WIDTH}
      height={HEIGHT}
      viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
      style={{
        position: "absolute",
        inset: 0,
        pointerEvents: "none",
        opacity,
      }}
    >
      <defs>
        <linearGradient id={`${id}-grad`} x1={xStart} y1={yCenter} x2={xEnd} y2={yCenter} gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor={colors[0]} stopOpacity="0.1" />
          <stop offset="18%" stopColor={colors[0]} />
          <stop offset="50%" stopColor={colors[1]} />
          <stop offset="82%" stopColor={colors[2]} />
          <stop offset="100%" stopColor={colors[2]} stopOpacity="0.1" />
        </linearGradient>
      </defs>

      {/* Soft echo ribbons */}
      {Array.from({ length: echoes }).map((_, idx) => {
        const k = idx + 1;
        return (
          <path
            key={k}
            d={buildPath(0.65 - idx * 0.18, k * 1.05, 1 + k * 0.14)}
            fill="none"
            stroke={`url(#${id}-grad)`}
            strokeWidth={Math.max(1.5, strokeWidth * (0.55 - idx * 0.15))}
            strokeLinecap="round"
            opacity={0.34 - idx * 0.1}
          />
        );
      })}

      {/* Outer luminous aura (fast layered strokes — avoids full-1080p CPU Gaussian blur) */}
      <path
        d={mainPath}
        fill="none"
        stroke={`url(#${id}-grad)`}
        strokeWidth={strokeWidth * 6.5}
        strokeLinecap="round"
        opacity={0.08}
      />
      <path
        d={mainPath}
        fill="none"
        stroke={`url(#${id}-grad)`}
        strokeWidth={strokeWidth * 3.4}
        strokeLinecap="round"
        opacity={0.18}
      />

      {/* Crisp hero core */}
      <path
        d={mainPath}
        fill="none"
        stroke={`url(#${id}-grad)`}
        strokeWidth={strokeWidth}
        strokeLinecap="round"
      />
    </svg>
  );
};
