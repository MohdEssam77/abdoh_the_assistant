import React from "react";
import { Easing, interpolate, spring } from "remotion";
import { CodohLogo, MicIcon, PhoneHandsetIcon } from "../components/BrandIcons";
import { LivingWave } from "../components/LivingWave";
import {
  EyebrowBadge,
  MaskedLine,
  SPRING_HERO,
  SPRING_SMOOTH,
  SPRING_SNAPPY,
  SceneShell,
  clamp01,
} from "../components/MotionPrimitives";
import { COLORS, FONT_MONO, FPS, HEIGHT, WIDTH } from "../theme";

const TRIAGE_ITEMS = [
  {
    msg: "“Also handle empty arrays safely”",
    badge: "Add to task",
    detail: "Steers the running agent live",
    color: "#60a5fa",
    bg: "rgba(96, 165, 250, 0.14)",
    icon: "→",
    delay: 48,
  },
  {
    msg: "“Which TTL did it pick for the cache?”",
    badge: "Ask on the side",
    detail: "Answered instantly — agent undisturbed",
    color: "#c084fc",
    bg: "rgba(192, 132, 252, 0.14)",
    icon: "?",
    delay: 108,
  },
  {
    msg: "“After that, update the README”",
    badge: "Send after",
    detail: "Queued automatically for next turn",
    color: "#4ade80",
    bg: "rgba(74, 222, 128, 0.14)",
    icon: "⏱",
    delay: 168,
  },
];

const DICTATED_TEXT = "Run the forecast tests and show me what failed in daily summary.";

/**
 * Scene 4 (0:26 - 0:34, 480f): Talk While It Works + Hands-Free Voice Call & Local Dictation.
 * Beat 1 (0..230): Auto-triage mid-flight routing.
 * Beat 2 (230..480): The Wave bursts into a full-width Voice Call + Local Parakeet Dictation.
 */
export const Scene4Voice: React.FC<{ frame: number }> = ({ frame }) => {
  const voicePhase = interpolate(frame, [225, 260], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.inOut(Easing.cubic),
  });

  const callOrbPop = spring({ frame: frame - 245, fps: FPS, config: SPRING_HERO });
  const dictatedChars = Math.floor(
    interpolate(frame, [285, 395], [0, DICTATED_TEXT.length], {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    })
  );
  const isTidied = frame >= 402;

  // Dynamic vocal energy modulation for realistic speech waveform
  const speechEnergy =
    0.55 +
    0.45 * Math.abs(Math.sin(frame * 0.15) * Math.cos(frame * 0.09 + 0.7));

  return (
    <SceneShell frame={frame} duration={480} fadeIn={16} fadeOut={18}>
      {/* PHASE 1: TALK WHILE IT WORKS (AUTO-TRIAGE) */}
      {voicePhase < 0.99 && (
        <div
          style={{
            position: "absolute",
            inset: 0,
            opacity: 1 - voicePhase,
            transform: `scale(${interpolate(voicePhase, [0, 1], [1, 0.94])})`,
          }}
        >
          <div
            style={{
              position: "absolute",
              top: 66,
              left: 0,
              right: 0,
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              gap: 14,
              textAlign: "center",
            }}
          >
            <EyebrowBadge frame={frame} delay={4} text="Talk while it works" />
            <MaskedLine frame={frame} delay={10}>
              <div style={{ fontSize: 62, fontWeight: 800, letterSpacing: "-0.04em" }}>
                Steer mid-flight.{" "}
                <span style={{ color: COLORS.waveMid }}>Never break flow.</span>
              </div>
            </MaskedLine>
          </div>

          {/* Left: Live Running Agent Card */}
          <div
            style={{
              position: "absolute",
              left: 140,
              top: 310,
              width: 620,
              padding: 34,
              borderRadius: 26,
              background: "#131723",
              border: "1px solid rgba(129, 140, 248, 0.34)",
              boxShadow: "0 30px 70px -20px rgba(0,0,0,0.85)",
              display: "flex",
              flexDirection: "column",
              gap: 22,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
              <span
                style={{
                  width: 12,
                  height: 12,
                  borderRadius: "50%",
                  background: COLORS.waveMid,
                  boxShadow: `0 0 14px ${COLORS.waveMid}`,
                }}
              />
              <span style={{ fontSize: 16, fontWeight: 700, color: COLORS.waveMid }}>
                WORKING NOW · 0:24
              </span>
            </div>
            <div style={{ fontSize: 28, fontWeight: 750, letterSpacing: "-0.02em" }}>
              Refactoring API cache layer
            </div>
            <div
              style={{
                padding: "16px 18px",
                borderRadius: 14,
                background: "#0b0f18",
                border: "1px solid #202739",
                fontFamily: FONT_MONO,
                fontSize: 16,
                color: "#94a3b8",
                lineHeight: 1.7,
              }}
            >
              <div>▸ Read src/api/cache.ts</div>
              <div>▸ Editing LRU eviction policy…</div>
              <div style={{ color: COLORS.waveMid }}>▸ Running pytest tests/test_cache.py</div>
            </div>
            <div
              style={{
                padding: "12px 16px",
                borderRadius: 12,
                background: "rgba(129, 140, 248, 0.1)",
                color: "#c7d2fe",
                fontSize: 15,
                fontWeight: 600,
              }}
            >
              ✦ Auto-triage decides where each message goes
            </div>
          </div>

          {/* Right: 3 Auto-Routed Messages */}
          <div
            style={{
              position: "absolute",
              right: 140,
              top: 310,
              width: 960,
              display: "flex",
              flexDirection: "column",
              gap: 24,
            }}
          >
            {TRIAGE_ITEMS.map((item) => {
              const p = spring({ frame: frame - item.delay, fps: FPS, config: SPRING_SNAPPY });
              return (
                <div
                  key={item.badge}
                  style={{
                    padding: "24px 30px",
                    borderRadius: 22,
                    background: "linear-gradient(135deg, rgba(24, 29, 44, 0.94), rgba(15, 19, 30, 0.94))",
                    border: `1px solid ${item.color}44`,
                    boxShadow: "0 20px 50px -18px rgba(0,0,0,0.8)",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 20,
                    transform: `translate3d(${interpolate(p, [0, 1], [64, 0])}px, 0, 0)`,
                    opacity: clamp01(p * 1.6),
                  }}
                >
                  <div>
                    <div style={{ fontSize: 23, fontWeight: 650, color: "#f8fafc" }}>
                      {item.msg}
                    </div>
                    <div style={{ fontSize: 16, color: COLORS.muted, marginTop: 5 }}>
                      {item.detail}
                    </div>
                  </div>
                  <div
                    style={{
                      padding: "10px 20px",
                      borderRadius: 999,
                      background: item.bg,
                      border: `1px solid ${item.color}66`,
                      color: item.color,
                      fontSize: 17,
                      fontWeight: 700,
                      whiteSpace: "nowrap",
                    }}
                  >
                    {item.icon} {item.badge}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* PHASE 2: HANDS-FREE VOICE CALL + LOCAL DICTATION */}
      {voicePhase > 0.01 && (
        <div
          style={{
            position: "absolute",
            inset: 0,
            opacity: voicePhase,
          }}
        >
          {/* Full-width luminous vocal waveform */}
          <LivingWave
            frame={frame}
            yCenter={HEIGHT * 0.45}
            amplitude={54 * speechEnergy}
            frequency={3.4}
            speed={0.16}
            opacity={0.92}
            strokeWidth={5.2}
            colors={[COLORS.indigoLight, COLORS.waveMid, COLORS.abdohGlow]}
            xStart={80}
            xEnd={WIDTH - 80}
            echoes={3}
            envelope
            id="voice-call-wave"
          />

          {/* Top headline */}
          <div
            style={{
              position: "absolute",
              top: 66,
              left: 0,
              right: 0,
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              gap: 14,
              textAlign: "center",
            }}
          >
            <EyebrowBadge
              frame={frame}
              delay={240}
              text="Code that listens"
              dotColor={COLORS.abdohGlow}
            />
            <MaskedLine frame={frame} delay={246}>
              <div style={{ fontSize: 64, fontWeight: 800, letterSpacing: "-0.04em" }}>
                Or simply{" "}
                <span
                  style={{
                    background: `linear-gradient(120deg, ${COLORS.waveStart} 0%, ${COLORS.waveMid} 55%, ${COLORS.abdohGlow} 100%)`,
                    WebkitBackgroundClip: "text",
                    WebkitTextFillColor: "transparent",
                  }}
                >
                  call Codoh.
                </span>
              </div>
            </MaskedLine>
          </div>

          {/* Center Hands-Free Call Orb */}
          <div
            style={{
              position: "absolute",
              left: "50%",
              top: "45%",
              transform: `translate(-50%, -50%) scale(${interpolate(callOrbPop, [0, 1], [0.65, 1])})`,
              width: 248,
              height: 248,
              borderRadius: "50%",
              background:
                "radial-gradient(circle at 35% 30%, #1e2438 0%, #101420 72%, #0a0d16 100%)",
              border: "2px solid rgba(46, 199, 245, 0.55)",
              boxShadow: `0 0 ${Math.round(55 + speechEnergy * 45)}px rgba(46, 199, 245, 0.34), 0 30px 70px rgba(0,0,0,0.85)`,
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              justifyContent: "center",
              gap: 10,
            }}
          >
            <CodohLogo size={96} wavePhase={frame * 0.22} glow={0.95} idPrefix="s4-call" />
            <div
              style={{
                display: "flex",
                alignItems: "center",
                gap: 7,
                fontSize: 15,
                fontWeight: 700,
                color: COLORS.abdohGlow,
              }}
            >
              <PhoneHandsetIcon size={15} color={COLORS.abdohGlow} />
              Listening · 01:14
            </div>
          </div>

          {/* Live Local Dictation Bar */}
          <div
            style={{
              position: "absolute",
              left: "50%",
              bottom: 152,
              width: 1180,
              transform: "translateX(-50%)",
              padding: "22px 30px",
              borderRadius: 22,
              background: "rgba(18, 22, 34, 0.92)",
              border: `1px solid ${isTidied ? "rgba(74, 222, 128, 0.45)" : "rgba(46, 199, 245, 0.35)"}`,
              boxShadow: "0 24px 60px -16px rgba(0,0,0,0.85)",
              display: "flex",
              alignItems: "center",
              gap: 18,
            }}
          >
            <div
              style={{
                width: 46,
                height: 46,
                borderRadius: 14,
                background: isTidied ? "rgba(74, 222, 128, 0.16)" : "rgba(46, 199, 245, 0.16)",
                display: "grid",
                placeItems: "center",
                color: isTidied ? COLORS.addText : COLORS.waveMid,
                flexShrink: 0,
              }}
            >
              <MicIcon size={22} />
            </div>
            <div
              style={{
                flex: 1,
                fontSize: 23,
                fontWeight: 550,
                color: isTidied ? "#ffffff" : "#94a3b8",
                letterSpacing: "-0.01em",
              }}
            >
              {DICTATED_TEXT.slice(0, dictatedChars) || "Speak naturally…"}
            </div>
            <div
              style={{
                padding: "7px 14px",
                borderRadius: 999,
                background: isTidied ? "rgba(74, 222, 128, 0.14)" : "rgba(129, 140, 248, 0.14)",
                color: isTidied ? COLORS.addText : "#c7d2fe",
                fontSize: 14,
                fontWeight: 700,
                whiteSpace: "nowrap",
              }}
            >
              {isTidied ? "✓ Tidied by AI" : "Parakeet v3 · On-Device"}
            </div>
          </div>

          {/* Feature pills */}
          <div
            style={{
              position: "absolute",
              left: 0,
              right: 0,
              bottom: 66,
              display: "flex",
              justifyContent: "center",
              gap: 16,
            }}
          >
            {[
              "Local speech recognition on your PC",
              "Echo-cancelled barge-in — talk over it",
              "Knows your open chat & git diff",
            ].map((pill) => (
              <div
                key={pill}
                style={{
                  padding: "10px 20px",
                  borderRadius: 999,
                  background: "rgba(255, 255, 255, 0.05)",
                  border: "1px solid rgba(255, 255, 255, 0.1)",
                  color: "#cbd5e1",
                  fontSize: 16,
                  fontWeight: 550,
                }}
              >
                {pill}
              </div>
            ))}
          </div>
        </div>
      )}
    </SceneShell>
  );
};
