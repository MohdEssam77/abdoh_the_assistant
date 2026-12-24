import React from "react";
import { Easing, interpolate, spring } from "remotion";
import { COLORS, FONT_SANS, FPS } from "../theme";

export const SPRING_SNAPPY = { damping: 22, stiffness: 260, mass: 0.85 };
export const SPRING_SMOOTH = { damping: 26, stiffness: 150, mass: 1.0 };
export const SPRING_HERO = { damping: 18, stiffness: 130, mass: 1.1 };

export function clamp01(v: number) {
  return Math.max(0, Math.min(1, v));
}

/**
 * Clean editorial masked title reveal — crisp contrast, zero glow slop.
 */
export const MaskedLine: React.FC<{
  frame: number;
  delay?: number;
  children: React.ReactNode;
  style?: React.CSSProperties;
}> = ({ frame, delay = 0, children, style }) => {
  const p = spring({
    frame: frame - delay,
    fps: FPS,
    config: SPRING_SMOOTH,
  });
  const y = interpolate(p, [0, 1], [54, 0]);
  const opacity = interpolate(p, [0, 0.45], [0, 1], { extrapolateRight: "clamp" });

  return (
    <div style={{ overflow: "hidden", paddingBottom: 6 }}>
      <div
        style={{
          transform: `translate3d(0, ${y}px, 0)`,
          opacity,
          willChange: "transform",
          ...style,
        }}
      >
        {children}
      </div>
    </div>
  );
};

export const EyebrowBadge: React.FC<{
  frame: number;
  delay?: number;
  text: string;
  dotColor?: string;
  accentBg?: string;
  accentText?: string;
}> = ({
  frame,
  delay = 0,
  text,
  dotColor = COLORS.waveMid,
  accentBg = "rgba(129, 140, 248, 0.13)",
  accentText = "#c7d2fe",
}) => {
  const p = spring({
    frame: frame - delay,
    fps: FPS,
    config: SPRING_SNAPPY,
  });
  return (
    <div
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 10,
        padding: "8px 18px",
        borderRadius: 999,
        background: accentBg,
        border: "1px solid rgba(165, 180, 252, 0.22)",
        color: accentText,
        fontFamily: FONT_SANS,
        fontSize: 17,
        fontWeight: 600,
        letterSpacing: "-0.01em",
        transform: `translate3d(0, ${interpolate(p, [0, 1], [14, 0])}px, 0) scale(${interpolate(p, [0, 1], [0.94, 1])})`,
        opacity: clamp01(p * 1.8),
      }}
    >
      <span
        style={{
          width: 8,
          height: 8,
          borderRadius: "50%",
          background: dotColor,
          boxShadow: `0 0 10px ${dotColor}`,
        }}
      />
      {text}
    </div>
  );
};

/**
 * Curved-arc animated pointer cursor with subtle click ripple.
 */
export const AnimatedCursor: React.FC<{
  x: number;
  y: number;
  opacity?: number;
  clickProgress?: number; // 0..1 right after click
}> = ({ x, y, opacity = 1, clickProgress = 0 }) => {
  const pressScale =
    clickProgress > 0 && clickProgress < 0.28
      ? interpolate(clickProgress, [0, 0.14, 0.28], [1, 0.84, 1])
      : 1;
  const rippleScale = interpolate(clickProgress, [0, 0.85], [0.4, 2.5], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.out(Easing.cubic),
  });
  const rippleAlpha = interpolate(clickProgress, [0, 0.15, 0.85], [0, 0.75, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <div
      style={{
        position: "absolute",
        left: 0,
        top: 0,
        transform: `translate3d(${x}px, ${y}px, 0)`,
        opacity,
        pointerEvents: "none",
        zIndex: 50,
      }}
    >
      {clickProgress > 0 && clickProgress < 0.9 && (
        <div
          style={{
            position: "absolute",
            left: -20,
            top: -20,
            width: 40,
            height: 40,
            borderRadius: "50%",
            border: `2.5px solid ${COLORS.waveMid}`,
            boxShadow: `0 0 16px ${COLORS.waveMid}`,
            transform: `scale(${rippleScale})`,
            opacity: rippleAlpha,
          }}
        />
      )}
      <svg
        width="30"
        height="34"
        viewBox="0 0 24 28"
        style={{
          transform: `scale(${pressScale})`,
          transformOrigin: "2px 2px",
          filter: "drop-shadow(0 6px 12px rgba(0,0,0,0.65))",
        }}
      >
        <path
          d="M2.5 1.8L20.5 15.2L12.6 16.3L16.4 24.4L13.1 26L9.3 17.8L3.4 22.8Z"
          fill="#ffffff"
          stroke="#0f1117"
          strokeWidth="2"
          strokeLinejoin="round"
        />
      </svg>
    </div>
  );
};

/**
 * Smooth frame-level enter/exit opacity + depth scaling wrapper for scenes.
 */
export const SceneShell: React.FC<{
  frame: number;
  duration: number;
  fadeIn?: number;
  fadeOut?: number;
  children: React.ReactNode;
}> = ({ frame, duration, fadeIn = 18, fadeOut = 20, children }) => {
  const enter = fadeIn > 0 ? clamp01(frame / fadeIn) : 1;
  const exit = fadeOut > 0 ? clamp01((duration - frame) / fadeOut) : 1;
  const opacity = Math.min(enter, exit);
  const scale =
    frame < fadeIn
      ? interpolate(enter, [0, 1], [0.985, 1], { easing: Easing.out(Easing.cubic) })
      : frame > duration - fadeOut
        ? interpolate(exit, [0, 1], [1.015, 1], { easing: Easing.out(Easing.cubic) })
        : 1;

  return (
    <div
      style={{
        position: "absolute",
        inset: 0,
        opacity,
        transform: `scale(${scale})`,
        fontFamily: FONT_SANS,
        color: COLORS.text,
      }}
    >
      {children}
    </div>
  );
};
