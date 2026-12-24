import React from "react";
import { Easing, interpolate, spring } from "remotion";
import { ClaudeIcon, OpenAIIcon } from "../components/BrandIcons";
import { LivingWave } from "../components/LivingWave";
import {
  EyebrowBadge,
  MaskedLine,
  SPRING_SMOOTH,
  SPRING_SNAPPY,
  SceneShell,
  clamp01,
} from "../components/MotionPrimitives";
import { COLORS, FONT_MONO, FPS, HEIGHT, WIDTH } from "../theme";

const PROMPT_TEXT =
  "Have Opus and GPT agree on the design, then implement it with Sonnet";

/**
 * Scene 3 (0:16 - 0:26, 600f): Multi-Agent Orchestration, Debate & Agent Map.
 * Beat 1 (0..165): Typed multi-model prompt -> Plan card snaps open.
 * Beat 2 (165..365): Opus & GPT live debate with glowing wave arcing between them -> AGREED!
 * Beat 3 (365..600): Sonnet implements live (+42 -11, 182ms -> 21ms) + Agent Map subagents.
 */
export const Scene3Orchestrate: React.FC<{ frame: number }> = ({ frame }) => {
  // Typed prompt chars (f=22..108)
  const typedCount = Math.floor(
    interpolate(frame, [22, 108], [0, PROMPT_TEXT.length], {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    })
  );
  const typedText = PROMPT_TEXT.slice(0, typedCount);

  const planOpen = spring({ frame: frame - 114, fps: FPS, config: SPRING_SNAPPY });

  // Debate cards (f=168..370)
  const debateStage = interpolate(frame, [162, 192], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.inOut(Easing.cubic),
  });
  const opusMsg = spring({ frame: frame - 180, fps: FPS, config: SPRING_SMOOTH });
  const gptMsg = spring({ frame: frame - 240, fps: FPS, config: SPRING_SMOOTH });
  const agreedPop = spring({ frame: frame - 300, fps: FPS, config: SPRING_SNAPPY });

  // Execution & Agent Map stage (f=368..600)
  const buildStage = interpolate(frame, [365, 398], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.inOut(Easing.cubic),
  });
  const diffIn = spring({ frame: frame - 392, fps: FPS, config: SPRING_SMOOTH });
  const agentMapIn = spring({ frame: frame - 442, fps: FPS, config: SPRING_SNAPPY });

  const renderMs = Math.round(
    interpolate(frame, [428, 492], [182, 21], {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: Easing.out(Easing.cubic),
    })
  );

  // Wave traveling back and forth between Opus and GPT during debate
  const debatePulseX =
    frame < 240
      ? interpolate(frame, [180, 238], [580, 1340], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })
      : interpolate(frame, [240, 298], [1340, 960], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });

  return (
    <SceneShell frame={frame} duration={600} fadeIn={16} fadeOut={18}>
      {/* Top Title Block */}
      <div
        style={{
          position: "absolute",
          top: 56,
          left: 0,
          right: 0,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          gap: 14,
          textAlign: "center",
        }}
      >
        <EyebrowBadge frame={frame} delay={4} text="Several models · one task" />
        <MaskedLine frame={frame} delay={10}>
          <div style={{ fontSize: 60, fontWeight: 800, letterSpacing: "-0.04em", lineHeight: 1.05 }}>
            They plan, debate, and{" "}
            <span
              style={{
                background: `linear-gradient(120deg, ${COLORS.claude} 0%, ${COLORS.accent} 52%, ${COLORS.waveMid} 100%)`,
                WebkitBackgroundClip: "text",
                WebkitTextFillColor: "transparent",
              }}
            >
              ship together.
            </span>
          </div>
        </MaskedLine>
      </div>

      {/* Persistent Prompt Pill at top of workspace */}
      <div
        style={{
          position: "absolute",
          left: "50%",
          top: interpolate(debateStage, [0, 1], [340, 218]),
          width: 1320,
          transform: "translateX(-50%)",
          padding: "20px 28px",
          borderRadius: 20,
          background: "linear-gradient(135deg, rgba(24, 29, 44, 0.95), rgba(16, 20, 31, 0.95))",
          border: "1px solid rgba(129, 140, 248, 0.38)",
          boxShadow: "0 20px 50px -18px rgba(0,0,0,0.8)",
          display: "flex",
          alignItems: "center",
          gap: 18,
        }}
      >
        <div
          style={{
            padding: "6px 12px",
            borderRadius: 10,
            background: "rgba(129, 140, 248, 0.16)",
            color: "#c7d2fe",
            fontSize: 14,
            fontWeight: 700,
            flexShrink: 0,
          }}
        >
          PROMPT
        </div>
        <div style={{ fontSize: 25, fontWeight: 600, letterSpacing: "-0.015em", color: "#f8fafc" }}>
          {typedText}
          {frame < 120 && (
            <span
              style={{
                display: "inline-block",
                width: 3,
                height: 26,
                background: COLORS.waveMid,
                marginLeft: 4,
                verticalAlign: "middle",
                opacity: Math.floor(frame / 16) % 2 === 0 ? 1 : 0,
              }}
            />
          )}
        </div>
      </div>

      {/* STAGE 1: Auto-generated Multi-Step Plan Card (f=114..185) */}
      {frame >= 112 && debateStage < 0.98 && (
        <div
          style={{
            position: "absolute",
            left: "50%",
            top: 455,
            width: 1120,
            transform: `translateX(-50%) translate3d(0, ${interpolate(planOpen, [0, 1], [36, 0])}px, 0) scale(${interpolate(debateStage, [0, 1], [1, 0.92])})`,
            opacity: clamp01(planOpen * 1.6) * (1 - debateStage),
            padding: 28,
            borderRadius: 24,
            background: "#151926",
            border: "1px solid rgba(255,255,255,0.12)",
            boxShadow: "0 30px 70px -20px rgba(0,0,0,0.85)",
            display: "flex",
            flexDirection: "column",
            gap: 16,
          }}
        >
          <div style={{ fontSize: 15, fontWeight: 700, color: COLORS.waveMid, letterSpacing: "0.04em" }}>
            MULTI-AGENT PLAN · 2 STEPS
          </div>
          {[
            {
              step: "STEP 1 · DISCUSS (READ-ONLY)",
              models: "Opus 5.5 + GPT-6.2 Sol",
              desc: "Discuss & agree on the hourly chart optimization design",
              color: COLORS.claude,
            },
            {
              step: "STEP 2 · CHANGE",
              models: "Sonnet 5.5",
              desc: "Implement the agreed plan & run the test suite",
              color: COLORS.waveMid,
            },
          ].map((s) => (
            <div
              key={s.step}
              style={{
                padding: "18px 22px",
                borderRadius: 16,
                background: "#1b2030",
                border: "1px solid rgba(255,255,255,0.07)",
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
              }}
            >
              <div>
                <div style={{ fontSize: 13, fontWeight: 700, color: s.color }}>{s.step}</div>
                <div style={{ fontSize: 22, fontWeight: 700, marginTop: 4 }}>{s.models}</div>
                <div style={{ fontSize: 16, color: COLORS.muted, marginTop: 2 }}>{s.desc}</div>
              </div>
              <div
                style={{
                  padding: "8px 18px",
                  borderRadius: 999,
                  background: "rgba(129, 140, 248, 0.16)",
                  color: "#c7d2fe",
                  fontSize: 15,
                  fontWeight: 600,
                }}
              >
                Ready
              </div>
            </div>
          ))}
        </div>
      )}

      {/* STAGE 2: LIVE DEBATE BETWEEN OPUS AND GPT (f=165..390) */}
      {debateStage > 0.01 && buildStage < 0.98 && (
        <div
          style={{
            position: "absolute",
            inset: 0,
            opacity: debateStage * (1 - buildStage),
            transform: `translate3d(0, ${interpolate(buildStage, [0, 1], [0, -34])}px, 0)`,
          }}
        >
          {/* Living wave arcing cleanly through the gap between the two debating models */}
          <LivingWave
            frame={frame}
            yCenter={472}
            amplitude={frame >= 300 ? 12 : 30}
            frequency={2.4}
            speed={0.14}
            opacity={0.85}
            strokeWidth={4.4}
            colors={[COLORS.claude, COLORS.waveMid, COLORS.codex]}
            xStart={775}
            xEnd={1145}
            echoes={2}
            envelope
            id="debate-wave"
          />

          {/* Glowing energy pulse dot riding the debate wave */}
          {frame >= 180 && frame < 305 && (
            <div
              style={{
                position: "absolute",
                left: interpolate(
                  debatePulseX,
                  [580, 1340],
                  [795, 1125],
                  { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
                ) - 12,
                top: 460,
                width: 24,
                height: 24,
                borderRadius: "50%",
                background: "#fff",
                boxShadow: `0 0 26px 8px ${COLORS.waveMid}`,
              }}
            />
          )}

          {/* Left Card: Opus 5.5 */}
          <div
            style={{
              position: "absolute",
              left: 140,
              top: 350,
              width: 635,
              minHeight: 244,
              padding: 32,
              borderRadius: 26,
              background: "linear-gradient(155deg, rgba(28, 24, 34, 0.96), rgba(16, 18, 28, 0.96))",
              border: `1.5px solid rgba(217, 119, 87, 0.45)`,
              boxShadow: "0 28px 70px -20px rgba(0,0,0,0.85)",
              transform: `translate3d(${interpolate(opusMsg, [0, 1], [-45, 0])}px, 0, 0)`,
              opacity: clamp01(opusMsg * 1.5),
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 14, marginBottom: 18 }}>
              <ClaudeIcon size={32} />
              <div>
                <div style={{ fontSize: 24, fontWeight: 750 }}>Opus 5.5</div>
                <div style={{ fontSize: 14, color: COLORS.claude, fontWeight: 600 }}>
                  ROUND 1 · PROPOSES DESIGN
                </div>
              </div>
            </div>
            <div style={{ fontSize: 22, lineHeight: 1.5, color: "#eceef5" }}>
              “Memoize the 24-hour bins and batch all temperature points into a single offscreen canvas path.”
            </div>
          </div>

          {/* Right Card: GPT-6.2 Sol */}
          <div
            style={{
              position: "absolute",
              right: 140,
              top: 350,
              width: 635,
              minHeight: 244,
              padding: 32,
              borderRadius: 26,
              background: "linear-gradient(155deg, rgba(22, 26, 44, 0.96), rgba(15, 18, 28, 0.96))",
              border: `1.5px solid rgba(129, 140, 248, 0.45)`,
              boxShadow: "0 28px 70px -20px rgba(0,0,0,0.85)",
              transform: `translate3d(${interpolate(gptMsg, [0, 1], [45, 0])}px, 0, 0)`,
              opacity: clamp01(gptMsg * 1.5),
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 14, marginBottom: 18 }}>
              <OpenAIIcon size={32} color="#f1f5f9" />
              <div>
                <div style={{ fontSize: 24, fontWeight: 750 }}>GPT-6.2 Sol</div>
                <div style={{ fontSize: 14, color: COLORS.accent, fontWeight: 600 }}>
                  ROUND 2 · REVIEWS & REFINES
                </div>
              </div>
            </div>
            <div style={{ fontSize: 22, lineHeight: 1.5, color: "#eceef5" }}>
              “Solid plan. Also debounce the ResizeObserver so window drags never trigger redundant redraws. Ready to ship.”
            </div>
          </div>

          {/* AGREED Hero Badge */}
          {frame >= 298 && (
            <div
              style={{
                position: "absolute",
                left: "50%",
                top: 660,
                transform: `translateX(-50%) scale(${interpolate(agreedPop, [0, 1], [0.7, 1])})`,
                opacity: clamp01(agreedPop * 1.8),
                padding: "18px 38px",
                borderRadius: 999,
                background: "linear-gradient(135deg, rgba(16, 185, 129, 0.22), rgba(46, 199, 245, 0.22))",
                border: "1.5px solid rgba(74, 222, 128, 0.65)",
                boxShadow: "0 0 50px rgba(46, 199, 245, 0.32)",
                display: "flex",
                alignItems: "center",
                gap: 14,
                fontSize: 26,
                fontWeight: 800,
                color: "#ecfdf5",
              }}
            >
              <span style={{ color: COLORS.addText }}>✓</span>
              AGREED · Handing off to Sonnet 5.5 →
            </div>
          )}
        </div>
      )}

      {/* STAGE 3: SONNET IMPLEMENTS + AGENT MAP SUBAGENTS (f=365..600) */}
      {buildStage > 0.01 && (
        <div
          style={{
            position: "absolute",
            inset: 0,
            opacity: buildStage,
          }}
        >
          {/* Left: Sonnet live diff & benchmark card */}
          <div
            style={{
              position: "absolute",
              left: 140,
              top: 330,
              width: 980,
              padding: 34,
              borderRadius: 26,
              background: "#131722",
              border: "1px solid rgba(255,255,255,0.12)",
              boxShadow: "0 32px 80px -20px rgba(0,0,0,0.88)",
              transform: `translate3d(0, ${interpolate(diffIn, [0, 1], [34, 0])}px, 0)`,
              display: "flex",
              flexDirection: "column",
              gap: 20,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
                <ClaudeIcon size={28} />
                <div>
                  <div style={{ fontSize: 13, fontWeight: 700, color: COLORS.waveMid }}>
                    STEP 2 OF 2 · IMPLEMENTED
                  </div>
                  <div style={{ fontSize: 24, fontWeight: 750 }}>Sonnet 5.5 made the changes</div>
                </div>
              </div>
              <div style={{ display: "flex", gap: 10, fontFamily: FONT_MONO, fontSize: 17 }}>
                <span style={{ color: COLORS.addText, background: COLORS.addBg, padding: "5px 12px", borderRadius: 8 }}>+42</span>
                <span style={{ color: COLORS.delText, background: COLORS.delBg, padding: "5px 12px", borderRadius: 8 }}>−11</span>
              </div>
            </div>

            {/* Crisp Code Diff */}
            <div
              style={{
                borderRadius: 16,
                background: "#0a0e16",
                border: "1px solid #1f2636",
                padding: "18px 22px",
                fontFamily: FONT_MONO,
                fontSize: 17,
                lineHeight: 1.65,
              }}
            >
              <div style={{ color: COLORS.faint, marginBottom: 6 }}>src/chart/hourly.ts</div>
              <div style={{ background: COLORS.delBg, color: "#fca5a5", padding: "2px 10px", borderRadius: 6 }}>
                − points.forEach((p) =&gt; ctx.fillRect(p.x, p.y, 4, p.h));
              </div>
              <div style={{ background: COLORS.addBg, color: "#86efac", padding: "2px 10px", borderRadius: 6, marginTop: 4 }}>
                + const path = memoizeBins(points); // single batched Path2D
              </div>
              <div style={{ background: COLORS.addBg, color: "#86efac", padding: "2px 10px", borderRadius: 6, marginTop: 4 }}>
                + ctx.stroke(path); // debounced ResizeObserver active
              </div>
            </div>

            {/* Live Performance Result */}
            <div
              style={{
                padding: "18px 24px",
                borderRadius: 16,
                background: "linear-gradient(135deg, rgba(79,70,229,0.16), rgba(46,199,245,0.14))",
                border: "1px solid rgba(129, 140, 248, 0.3)",
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
              }}
            >
              <div>
                <div style={{ fontSize: 15, color: COLORS.muted }}>Hourly chart render time</div>
                <div style={{ fontSize: 22, fontWeight: 700, marginTop: 2 }}>
                  All 14 tests passing · <span style={{ color: COLORS.addText }}>8.6× faster</span>
                </div>
              </div>
              <div
                style={{
                  fontFamily: FONT_MONO,
                  fontSize: 44,
                  fontWeight: 800,
                  color: renderMs <= 30 ? COLORS.addText : COLORS.waveMid,
                  letterSpacing: "-0.03em",
                }}
              >
                {renderMs} ms
              </div>
            </div>
          </div>

          {/* Right: Live Agent Map Panel */}
          <div
            style={{
              position: "absolute",
              right: 140,
              top: 330,
              width: 600,
              padding: 30,
              borderRadius: 26,
              background: "linear-gradient(160deg, rgba(22, 26, 40, 0.96), rgba(14, 17, 26, 0.96))",
              border: "1px solid rgba(46, 199, 245, 0.32)",
              boxShadow: "0 32px 80px -20px rgba(0,0,0,0.88)",
              transform: `translate3d(${interpolate(agentMapIn, [0, 1], [50, 0])}px, 0, 0)`,
              opacity: clamp01(agentMapIn * 1.6),
              display: "flex",
              flexDirection: "column",
              gap: 18,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
              <div style={{ fontSize: 22, fontWeight: 750 }}>Agent Map</div>
              <div
                style={{
                  padding: "5px 14px",
                  borderRadius: 999,
                  background: "rgba(46, 199, 245, 0.14)",
                  color: COLORS.waveMid,
                  fontSize: 14,
                  fontWeight: 700,
                }}
              >
                3 agents · 18% context
              </div>
            </div>

            {/* Tree nodes */}
            {[
              { name: "Sonnet 5.5 (Lead)", sub: "Coordinated 2 subagents", status: "Done · 1m 12s", indent: 0, color: COLORS.claude },
              { name: "Subagent · Code Search", sub: "Located all 4 chart callers", status: "Done · 6s", indent: 26, color: COLORS.waveMid },
              { name: "Subagent · Test Runner", sub: "14 / 14 forecast specs green", status: "Done · 9s", indent: 26, color: COLORS.addText },
            ].map((node, idx) => (
              <div
                key={node.name}
                style={{
                  marginLeft: node.indent,
                  padding: "16px 18px",
                  borderRadius: 16,
                  background: "#191e2d",
                  borderLeft: `3.5px solid ${node.color}`,
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  opacity: clamp01(spring({ frame: frame - (454 + idx * 14), fps: FPS, config: SPRING_SNAPPY }) * 1.5),
                }}
              >
                <div>
                  <div style={{ fontSize: 18, fontWeight: 700 }}>{node.name}</div>
                  <div style={{ fontSize: 14, color: COLORS.muted, marginTop: 2 }}>{node.sub}</div>
                </div>
                <div style={{ fontSize: 13, fontWeight: 600, color: node.color }}>{node.status}</div>
              </div>
            ))}
          </div>
        </div>
      )}
    </SceneShell>
  );
};
