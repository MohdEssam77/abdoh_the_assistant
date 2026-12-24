import React from "react";
import { Easing, interpolate, spring } from "remotion";
import { AbdohLogo, CodohLogo } from "../components/BrandIcons";
import { LivingWave } from "../components/LivingWave";
import {
  MaskedLine,
  SPRING_HERO,
  SPRING_SMOOTH,
  SceneShell,
  clamp01,
} from "../components/MotionPrimitives";
import { COLORS, FONT_SANS, FPS, HEIGHT, WIDTH } from "../theme";

/**
 * Scene 1 (0:00 - 0:08, 480f): The Split.
 * Abdoh's teal A + sound wave -> wave detaches & streams across -> splits into Codoh's { ~ }.
 */
export const Scene1Split: React.FC<{ frame: number }> = ({ frame }) => {
  // Phase 1 (0..120): Abdoh enters calmly at center
  const abdohEnter = spring({ frame: frame - 8, fps: FPS, config: SPRING_SMOOTH });
  const bornTextIn = spring({ frame: frame - 26, fps: FPS, config: SPRING_SMOOTH });
  const bornTextOut = interpolate(frame, [118, 150], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  // Phase 2 (120..240): Wave lifts from Abdoh, Abdoh shifts left, glowing ribbon stretches right
  const splitMove = interpolate(frame, [120, 238], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.inOut(Easing.cubic),
  });

  // Abdoh glides left and softens after Codoh is born
  const abdohX = interpolate(splitMove, [0, 1], [0, -370]);
  const abdohFadeAfterSplit = interpolate(frame, [265, 325], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.inOut(Easing.quad),
  });
  const abdohScale =
    interpolate(abdohEnter, [0, 1], [0.8, 1]) *
    interpolate(splitMove, [0, 1], [1, 0.78]);
  const abdohWaveLift = interpolate(frame, [112, 165], [1, 0.25], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  // Flowing energy ribbon connecting Abdoh -> Codoh (f=120..290)
  const ribbonEnd = interpolate(frame, [122, 236], [WIDTH * 0.5 - 20, WIDTH * 0.5 + 370], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.out(Easing.cubic),
  });
  const ribbonStart = interpolate(frame, [122, 250, 315], [WIDTH * 0.5 - 20, WIDTH * 0.5 - 320, WIDTH * 0.5], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.inOut(Easing.cubic),
  });
  const ribbonOpacity =
    interpolate(frame, [120, 145], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }) *
    interpolate(frame, [265, 315], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });

  // Phase 3 (240): HERO SPLIT IMPACT — Codoh { ~ } springs into existence on Bar 3!
  const codohBirth = spring({ frame: frame - 240, fps: FPS, config: SPRING_HERO });
  const codohCentering = interpolate(frame, [268, 330], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.inOut(Easing.cubic),
  });
  const codohX = interpolate(codohCentering, [0, 1], [370, 0]);
  const codohY = interpolate(codohCentering, [0, 1], [0, -108]);
  const codohScale =
    interpolate(codohBirth, [0, 1], [0.35, 1.0]) *
    interpolate(codohCentering, [0, 1], [1.0, 1.18]);

  // Braces spring cleanly outward from center on f=240
  const braceSpread = interpolate(codohBirth, [0, 1], [4.2, 0]);

  // Shockwave ring on f=240
  const ringT = clamp01((frame - 240) / 48);
  const ringScale = interpolate(ringT, [0, 1], [0.35, 3.6], {
    easing: Easing.out(Easing.cubic),
  });
  const ringOpacity = frame >= 240 ? interpolate(ringT, [0, 0.15, 1], [0, 0.65, 0]) : 0;

  // Ambient living wave underneath hero lockup (f=310..480)
  const heroWaveOpacity = interpolate(frame, [315, 355], [0, 0.72], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const heroWaveAmp = interpolate(frame, [315, 445, 480], [20, 26, 56], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <SceneShell frame={frame} duration={480} fadeIn={14} fadeOut={18}>
      {/* Transitioning split ribbon */}
      {ribbonOpacity > 0.01 && (
        <LivingWave
          frame={frame}
          yCenter={HEIGHT * 0.46}
          amplitude={32 * (1 - clamp01((frame - 240) / 70) * 0.4)}
          frequency={1.8}
          speed={0.14}
          opacity={ribbonOpacity}
          strokeWidth={5.5}
          colors={[COLORS.abdohEnd, COLORS.waveMid, COLORS.indigoLight]}
          xStart={Math.min(ribbonStart, ribbonEnd - 2)}
          xEnd={ribbonEnd}
          echoes={2}
          envelope
          id="split-ribbon"
        />
      )}

      {/* Living wave beneath Codoh hero lockup */}
      {heroWaveOpacity > 0.01 && (
        <LivingWave
          frame={frame}
          yCenter={HEIGHT * 0.82}
          amplitude={heroWaveAmp}
          frequency={2.4}
          speed={0.095}
          opacity={heroWaveOpacity}
          strokeWidth={3.8}
          colors={[COLORS.waveStart, COLORS.waveMid, COLORS.waveEnd]}
          xStart={160}
          xEnd={WIDTH - 160}
          echoes={2}
          envelope
          id="hero-wave"
        />
      )}

      {/* Abdoh mark */}
      {abdohFadeAfterSplit > 0.01 && (
        <div
          style={{
            position: "absolute",
            left: "50%",
            top: "46%",
            transform: `translate(-50%, -50%) translate3d(${abdohX}px, 0, 0) scale(${abdohScale})`,
            opacity: clamp01(abdohEnter * 1.4) * abdohFadeAfterSplit,
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            gap: 24,
          }}
        >
          <div
            style={{
              filter: "drop-shadow(0 18px 46px rgba(19, 178, 163, 0.38))",
            }}
          >
            <AbdohLogo
              size={168}
              waveOpacity={abdohWaveLift}
              idPrefix="s1-abdoh"
            />
          </div>
          <div
            style={{
              fontFamily: FONT_SANS,
              fontSize: 30,
              fontWeight: 600,
              letterSpacing: "-0.02em",
              color: "#a7f3d0",
              opacity: clamp01(bornTextIn) * bornTextOut,
              transform: `translate3d(0, ${interpolate(bornTextIn, [0, 1], [16, 0])}px, 0)`,
              whiteSpace: "nowrap",
            }}
          >
            Born inside Abdoh
          </div>
        </div>
      )}

      {/* Shockwave ring at split impact */}
      {ringOpacity > 0.01 && (
        <div
          style={{
            position: "absolute",
            left: "50%",
            top: "46%",
            width: 200,
            height: 200,
            marginLeft: -100 + codohX,
            marginTop: -100 + codohY,
            borderRadius: "50%",
            border: `2.5px solid ${COLORS.waveMid}`,
            boxShadow: `0 0 36px rgba(46, 199, 245, 0.45)`,
            transform: `scale(${ringScale})`,
            opacity: ringOpacity,
            pointerEvents: "none",
          }}
        />
      )}

      {/* Codoh sculpted { ~ } mark */}
      {frame >= 238 && (
        <div
          style={{
            position: "absolute",
            left: "50%",
            top: "46%",
            transform: `translate(-50%, -50%) translate3d(${codohX}px, ${codohY}px, 0) scale(${codohScale})`,
            opacity: clamp01(codohBirth * 2.2),
          }}
        >
          <CodohLogo
            size={188}
            leftBraceOffset={braceSpread}
            rightBraceOffset={-braceSpread}
            waveProgress={clamp01((frame - 238) / 18)}
            wavePhase={(frame - 240) * 0.08}
            glow={0.95}
            idPrefix="s1-codoh"
          />
        </div>
      )}

      {/* Hero typography lockup after Codoh takes center stage */}
      {frame >= 302 && (
        <div
          style={{
            position: "absolute",
            left: 0,
            right: 0,
            top: "52%",
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            textAlign: "center",
            gap: 16,
          }}
        >
          <MaskedLine frame={frame} delay={304}>
            <div
              style={{
                fontSize: 94,
                fontWeight: 800,
                letterSpacing: "-0.045em",
                lineHeight: 1.02,
                color: COLORS.text,
              }}
            >
              Meet{" "}
              <span
                style={{
                  background: `linear-gradient(125deg, ${COLORS.indigoLight} 0%, ${COLORS.waveStart} 52%, ${COLORS.waveMid} 100%)`,
                  WebkitBackgroundClip: "text",
                  WebkitTextFillColor: "transparent",
                }}
              >
                Codoh
              </span>
              .
            </div>
          </MaskedLine>

          <MaskedLine frame={frame} delay={322}>
            <div
              style={{
                fontSize: 32,
                fontWeight: 500,
                letterSpacing: "-0.02em",
                color: COLORS.muted,
              }}
            >
              Now an app of its own —{" "}
              <span style={{ color: "#e2e8f0", fontWeight: 600 }}>
                code that listens.
              </span>
            </div>
          </MaskedLine>
        </div>
      )}
    </SceneShell>
  );
};
