import React from "react";
import { Easing, interpolate, spring } from "remotion";
import { AbdohLogo, CodohLogo, WindowsIcon } from "../components/BrandIcons";
import { LivingWave } from "../components/LivingWave";
import {
  MaskedLine,
  SPRING_HERO,
  SPRING_SMOOTH,
  SPRING_SNAPPY,
  SceneShell,
  clamp01,
} from "../components/MotionPrimitives";
import { COLORS, FONT_MONO, FPS, HEIGHT, WIDTH } from "../theme";

/**
 * Scene 7 (0:52 - 1:00, 480f): Better Together with Abdoh -> Iconic Finale Lockup.
 * Beat 1 (0..205): Abdoh & Codoh linked by the shared pulsing wave ("Better with Abdoh. Powerful on its own.").
 * Beat 2 (205..480): Wave pulls cleanly into center -> Grand { ~ } hero lockup + Free & Open Source CTA.
 */
export const Scene7Finale: React.FC<{ frame: number }> = ({ frame }) => {
  const bridgeIn = spring({ frame: frame - 8, fps: FPS, config: SPRING_SMOOTH });
  const finalePhase = interpolate(frame, [196, 226], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.inOut(Easing.cubic),
  });

  // Grand finale impact at local f=210 (t=55.5s sub-drop + resonant Fmaj9 chord!)
  const heroLockup = spring({ frame: frame - 210, fps: FPS, config: SPRING_HERO });
  const badgesIn = spring({ frame: frame - 252, fps: FPS, config: SPRING_SNAPPY });
  const ctaIn = spring({ frame: frame - 278, fps: FPS, config: SPRING_SMOOTH });

  // Shockwave ring on finale impact
  const ringT = clamp01((frame - 210) / 56);
  const ringScale = interpolate(ringT, [0, 1], [0.4, 4.0], {
    easing: Easing.out(Easing.cubic),
  });
  const ringAlpha = frame >= 210 ? interpolate(ringT, [0, 0.16, 1], [0, 0.55, 0]) : 0;

  return (
    <SceneShell frame={frame} duration={480} fadeIn={16} fadeOut={26}>
      {/* PHASE 1: BETTER WITH ABDOH, POWERFUL ON ITS OWN */}
      {finalePhase < 0.99 && (
        <div
          style={{
            position: "absolute",
            inset: 0,
            opacity: 1 - finalePhase,
            transform: `scale(${interpolate(finalePhase, [0, 1], [1, 0.94])})`,
          }}
        >
          {/* Shared pulsing wave connecting Abdoh <-> Codoh */}
          <LivingWave
            frame={frame}
            yCenter={HEIGHT * 0.45}
            amplitude={28}
            frequency={2.1}
            speed={0.12}
            opacity={0.9 * clamp01(bridgeIn)}
            strokeWidth={4.8}
            colors={[COLORS.abdohEnd, COLORS.waveMid, COLORS.indigoLight]}
            xStart={610}
            xEnd={1310}
            echoes={2}
            envelope
            id="bridge-wave"
          />

          {/* Abdoh Left */}
          <div
            style={{
              position: "absolute",
              left: 440,
              top: HEIGHT * 0.45,
              transform: `translate(-50%, -50%) scale(${interpolate(bridgeIn, [0, 1], [0.82, 1])})`,
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              gap: 16,
            }}
          >
            <div style={{ filter: "drop-shadow(0 18px 46px rgba(19, 178, 163, 0.38))" }}>
              <AbdohLogo size={148} idPrefix="s7-abdoh" />
            </div>
            <div style={{ fontSize: 28, fontWeight: 750, color: "#a7f3d0" }}>Abdoh</div>
          </div>

          {/* Codoh Right */}
          <div
            style={{
              position: "absolute",
              right: 440,
              top: HEIGHT * 0.45,
              transform: `translate(50%, -50%) scale(${interpolate(bridgeIn, [0, 1], [0.82, 1])})`,
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              gap: 16,
            }}
          >
            <CodohLogo size={160} wavePhase={frame * 0.1} glow={0.9} idPrefix="s7-codoh-r" />
            <div style={{ fontSize: 28, fontWeight: 750, color: "#c7d2fe" }}>Codoh</div>
          </div>

          {/* Voice command bridge pill */}
          <div
            style={{
              position: "absolute",
              left: "50%",
              top: 235,
              transform: `translateX(-50%) translate3d(0, ${interpolate(bridgeIn, [0, 1], [18, 0])}px, 0)`,
              padding: "14px 28px",
              borderRadius: 999,
              background: "rgba(19, 25, 39, 0.92)",
              border: "1px solid rgba(46, 199, 245, 0.35)",
              fontSize: 22,
              fontWeight: 600,
              color: "#e2e8f0",
              boxShadow: "0 18px 46px rgba(0,0,0,0.65)",
            }}
          >
            “Hey Abdoh, tell Codoh to run the tests.”
          </div>

          {/* Copy underneath */}
          <div
            style={{
              position: "absolute",
              left: 0,
              right: 0,
              bottom: 165,
              textAlign: "center",
            }}
          >
            <MaskedLine frame={frame} delay={22}>
              <div style={{ fontSize: 56, fontWeight: 800, letterSpacing: "-0.04em" }}>
                Better with Abdoh.{" "}
                <span style={{ color: COLORS.waveMid }}>Powerful on its own.</span>
              </div>
            </MaskedLine>
          </div>
        </div>
      )}

      {/* PHASE 2: GRAND ICONIC FINALE LOCKUP */}
      {finalePhase > 0.01 && (
        <div
          style={{
            position: "absolute",
            inset: 0,
            opacity: finalePhase,
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            justifyContent: "center",
          }}
        >
          {/* Living wave humming gracefully behind the finale */}
          <LivingWave
            frame={frame}
            yCenter={HEIGHT * 0.33}
            amplitude={24}
            frequency={2.1}
            speed={0.075}
            opacity={0.52}
            strokeWidth={3.6}
            colors={[COLORS.indigoLight, COLORS.waveMid, COLORS.waveEnd]}
            xStart={120}
            xEnd={WIDTH - 120}
            echoes={2}
            envelope
            id="finale-wave"
          />

          {/* Subtle shockwave ring on impact */}
          {ringAlpha > 0.01 && (
            <div
              style={{
                position: "absolute",
                left: "50%",
                top: "33%",
                width: 190,
                height: 190,
                marginLeft: -95,
                marginTop: -95,
                borderRadius: "50%",
                border: `2px solid ${COLORS.waveMid}`,
                boxShadow: "0 0 42px rgba(46,199,245,0.45)",
                transform: `scale(${ringScale})`,
                opacity: ringAlpha,
                pointerEvents: "none",
              }}
            />
          )}

          {/* Hero { ~ } mark */}
          <div
            style={{
              transform: `scale(${interpolate(heroLockup, [0, 1], [0.7, 1])})`,
              marginBottom: 24,
            }}
          >
            <CodohLogo
              size={204}
              wavePhase={frame * 0.08}
              glow={1.0}
              idPrefix="s7-hero"
            />
          </div>

          <MaskedLine frame={frame} delay={218}>
            <div
              style={{
                fontSize: 102,
                fontWeight: 800,
                letterSpacing: "-0.045em",
                lineHeight: 1.0,
                background: `linear-gradient(125deg, #ffffff 15%, #c7d2fe 58%, ${COLORS.waveMid} 100%)`,
                WebkitBackgroundClip: "text",
                WebkitTextFillColor: "transparent",
              }}
            >
              Codoh
            </div>
          </MaskedLine>

          <MaskedLine frame={frame} delay={234}>
            <div
              style={{
                fontSize: 34,
                fontWeight: 550,
                letterSpacing: "-0.02em",
                color: COLORS.muted,
                marginTop: 14,
              }}
            >
              All your coding agents. One app.{" "}
              <span style={{ color: "#f1f5f9", fontWeight: 650 }}>Code that listens.</span>
            </div>
          </MaskedLine>

          {/* 3 Clean Trust Badges */}
          <div
            style={{
              display: "flex",
              gap: 16,
              marginTop: 38,
              opacity: clamp01(badgesIn * 1.5),
              transform: `translate3d(0, ${interpolate(badgesIn, [0, 1], [18, 0])}px, 0)`,
            }}
          >
            {[
              "Free & Open Source",
              "Windows 10 & 11",
              "Your Own AI Plans",
            ].map((badge) => (
              <div
                key={badge}
                style={{
                  padding: "11px 22px",
                  borderRadius: 999,
                  background: "rgba(255,255,255,0.06)",
                  border: "1px solid rgba(255,255,255,0.13)",
                  color: "#e2e8f0",
                  fontSize: 18,
                  fontWeight: 600,
                }}
              >
                {badge}
              </div>
            ))}
          </div>

          {/* Download CTA Bar */}
          <div
            style={{
              marginTop: 34,
              padding: "16px 32px",
              borderRadius: 18,
              background: "linear-gradient(135deg, rgba(79, 70, 229, 0.28), rgba(37, 99, 235, 0.28))",
              border: "1.5px solid rgba(129, 140, 248, 0.55)",
              boxShadow: "0 20px 55px -16px rgba(79, 70, 229, 0.45)",
              display: "flex",
              alignItems: "center",
              gap: 14,
              opacity: clamp01(ctaIn * 1.6),
              transform: `translate3d(0, ${interpolate(ctaIn, [0, 1], [16, 0])}px, 0)`,
            }}
          >
            <WindowsIcon size={20} color="#e0e7ff" />
            <span style={{ fontFamily: FONT_MONO, fontSize: 21, fontWeight: 600, color: "#ffffff" }}>
              mohdessam77.github.io/abdoh_the_assistant/codoh
            </span>
          </div>
        </div>
      )}
    </SceneShell>
  );
};
