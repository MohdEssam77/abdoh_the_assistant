import React from "react";
import { Easing, interpolate, spring } from "remotion";
import {
  ClaudeIcon,
  CodohLogo,
  GeminiIcon,
  GitBranchIcon,
  MicIcon,
  OpenAIIcon,
  OpenCodeIcon,
  PhoneHandsetIcon,
  TerminalIcon,
} from "../components/BrandIcons";
import {
  EyebrowBadge,
  MaskedLine,
  SPRING_SMOOTH,
  SPRING_SNAPPY,
  SceneShell,
  clamp01,
} from "../components/MotionPrimitives";
import { COLORS, FONT_MONO, FONT_SANS, FPS, HEIGHT, WIDTH } from "../theme";

const AGENTS = [
  {
    name: "Claude Code",
    plan: "Claude Pro · Max · Team",
    color: "#d97757",
    bg: "rgba(217, 119, 87, 0.14)",
    icon: <ClaudeIcon size={34} />,
  },
  {
    name: "Codex",
    plan: "ChatGPT Plus · Pro",
    color: "#818cf8",
    bg: "rgba(129, 140, 248, 0.14)",
    icon: <OpenAIIcon size={34} color="#f1f4fa" />,
  },
  {
    name: "Antigravity",
    plan: "Your Gemini Plan",
    color: "#60a5fa",
    bg: "rgba(49, 134, 255, 0.14)",
    icon: <GeminiIcon size={34} idPrefix="s2-gem" />,
  },
  {
    name: "OpenCode",
    plan: "OpenRouter · Qwen · DeepSeek",
    color: "#22d3ee",
    bg: "rgba(34, 211, 238, 0.14)",
    icon: <OpenCodeIcon size={32} color="#22d3ee" />,
  },
];

/**
 * Scene 2 (0:08 - 0:16, 480f): All Your Coding Agents, One App.
 * Beat 1 (0..225): Glowing wave splits from { ~ } into 4 real coding agents.
 * Beat 2 (225..480): Converges into authentic Codoh window switching Claude -> Codex mid-chat.
 */
export const Scene2Agents: React.FC<{ frame: number }> = ({ frame }) => {
  const phase2 = interpolate(frame, [215, 260], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.inOut(Easing.cubic),
  });

  const phase1Opacity = 1 - phase2;
  const windowEnter = spring({ frame: frame - 232, fps: FPS, config: SPRING_SMOOTH });
  const handoffIn = spring({ frame: frame - 312, fps: FPS, config: SPRING_SNAPPY });
  const gptReplyIn = spring({ frame: frame - 344, fps: FPS, config: SPRING_SMOOTH });

  // Wave rail draw progress
  const railProgress = interpolate(frame, [16, 78], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.out(Easing.cubic),
  });

  return (
    <SceneShell frame={frame} duration={480} fadeIn={16} fadeOut={18}>
      {/* PHASE 1: Wave fanning from { ~ } into 4 real agents */}
      {phase1Opacity > 0.01 && (
        <div
          style={{
            position: "absolute",
            inset: 0,
            opacity: phase1Opacity,
            transform: `scale(${interpolate(phase2, [0, 1], [1, 0.94])})`,
          }}
        >
          {/* Header */}
          <div
            style={{
              position: "absolute",
              top: 78,
              left: 0,
              right: 0,
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              gap: 16,
              textAlign: "center",
            }}
          >
            <EyebrowBadge frame={frame} delay={4} text="Your AI, your own plans" />
            <MaskedLine frame={frame} delay={10}>
              <div
                style={{
                  fontSize: 66,
                  fontWeight: 800,
                  letterSpacing: "-0.04em",
                  lineHeight: 1.06,
                }}
              >
                All your{" "}
                <span
                  style={{
                    background: `linear-gradient(120deg, ${COLORS.accent} 0%, ${COLORS.waveMid} 100%)`,
                    WebkitBackgroundClip: "text",
                    WebkitTextFillColor: "transparent",
                  }}
                >
                  coding agents
                </span>
                , one app.
              </div>
            </MaskedLine>
          </div>

          {/* 4 glowing SVG wave rails radiating from center-left hub to 4 agent cards */}
          <svg
            width={WIDTH}
            height={HEIGHT}
            style={{ position: "absolute", inset: 0, pointerEvents: "none" }}
          >
            <defs>
              <linearGradient id="s2-rail" x1="340" y1="580" x2="1080" y2="580" gradientUnits="userSpaceOnUse">
                <stop offset="0%" stopColor={COLORS.indigoLight} />
                <stop offset="50%" stopColor={COLORS.waveMid} />
                <stop offset="100%" stopColor={COLORS.waveEnd} />
              </linearGradient>
            </defs>
            {[365, 515, 665, 815].map((ty, i) => {
              const startX = 430;
              const startY = 590;
              const endX = 870;
              const cp1x = 610;
              const cp2x = 690;
              const d = `M ${startX} ${startY} C ${cp1x} ${startY}, ${cp2x} ${ty}, ${endX} ${ty}`;
              const pathLen = 580;
              const dashOff = pathLen * (1 - clamp01((railProgress - i * 0.08) * 1.35));
              const pulseOffset = ((frame * 5.5 + i * 70) % 580) - 80;
              return (
                <g key={i}>
                  <path
                    d={d}
                    fill="none"
                    stroke="rgba(129, 140, 248, 0.22)"
                    strokeWidth="2.5"
                    strokeDasharray={pathLen}
                    strokeDashoffset={dashOff}
                  />
                  <path
                    d={d}
                    fill="none"
                    stroke="url(#s2-rail)"
                    strokeWidth="4"
                    strokeLinecap="round"
                    strokeDasharray={`85 ${pathLen}`}
                    strokeDashoffset={-pulseOffset}
                    opacity={clamp01(railProgress * 1.4)}
                  />
                </g>
              );
            })}
          </svg>

          {/* Left { ~ } Hub */}
          <div
            style={{
              position: "absolute",
              left: 225,
              top: 590,
              transform: `translateY(-50%) scale(${spring({ frame: frame - 6, fps: FPS, config: SPRING_SMOOTH })})`,
              width: 210,
              height: 210,
              borderRadius: 42,
              background: "linear-gradient(145deg, rgba(28, 33, 52, 0.92), rgba(14, 17, 27, 0.96))",
              border: "1px solid rgba(129, 140, 248, 0.34)",
              boxShadow:
                "0 28px 70px -16px rgba(0, 0, 0, 0.78), 0 0 60px rgba(79, 70, 229, 0.28), inset 0 1px 0 rgba(255,255,255,0.14)",
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              justifyContent: "center",
              gap: 10,
            }}
          >
            <CodohLogo size={102} wavePhase={frame * 0.1} glow={0.8} idPrefix="s2-hub" />
            <div style={{ fontSize: 20, fontWeight: 700, letterSpacing: "-0.02em" }}>Codoh</div>
          </div>

          {/* 4 Agent Cards stacked crisply on the right */}
          <div
            style={{
              position: "absolute",
              left: 880,
              top: 300,
              width: 780,
              display: "flex",
              flexDirection: "column",
              gap: 24,
            }}
          >
            {AGENTS.map((a, i) => {
              const p = spring({
                frame: frame - (28 + i * 15),
                fps: FPS,
                config: SPRING_SNAPPY,
              });
              return (
                <div
                  key={a.name}
                  style={{
                    height: 126,
                    padding: "0 30px",
                    borderRadius: 24,
                    background: "linear-gradient(135deg, rgba(24, 28, 42, 0.92), rgba(16, 19, 30, 0.92))",
                    border: `1px solid rgba(255, 255, 255, 0.1)`,
                    boxShadow: "0 18px 42px -18px rgba(0,0,0,0.72), inset 0 1px 0 rgba(255,255,255,0.08)",
                    display: "flex",
                    alignItems: "center",
                    gap: 24,
                    transform: `translate3d(${interpolate(p, [0, 1], [60, 0])}px, 0, 0) scale(${interpolate(p, [0, 1], [0.95, 1])})`,
                    opacity: clamp01(p * 1.6),
                  }}
                >
                  <div
                    style={{
                      width: 66,
                      height: 66,
                      borderRadius: 18,
                      background: a.bg,
                      border: `1px solid ${a.color}44`,
                      display: "grid",
                      placeItems: "center",
                      flexShrink: 0,
                    }}
                  >
                    {a.icon}
                  </div>
                  <div style={{ flex: 1 }}>
                    <div
                      style={{
                        fontSize: 28,
                        fontWeight: 750,
                        letterSpacing: "-0.02em",
                        color: COLORS.text,
                      }}
                    >
                      {a.name}
                    </div>
                    <div style={{ fontSize: 18, color: COLORS.muted, marginTop: 3 }}>
                      {a.plan}
                    </div>
                  </div>
                  <div
                    style={{
                      padding: "8px 16px",
                      borderRadius: 999,
                      background: "rgba(34, 197, 94, 0.12)",
                      border: "1px solid rgba(74, 222, 128, 0.28)",
                      color: COLORS.addText,
                      fontSize: 15,
                      fontWeight: 600,
                    }}
                  >
                    Native CLI
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* PHASE 2: Authentic Codoh Desktop Window — Seamless Mid-Chat Switch */}
      {phase2 > 0.01 && (
        <div
          style={{
            position: "absolute",
            inset: 0,
            opacity: phase2,
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            paddingTop: 52,
          }}
        >
          <MaskedLine frame={frame} delay={238}>
            <div
              style={{
                fontSize: 50,
                fontWeight: 800,
                letterSpacing: "-0.035em",
                textAlign: "center",
                marginBottom: 28,
              }}
            >
              Switch models mid-chat.{" "}
              <span style={{ color: COLORS.waveMid }}>Zero context lost.</span>
            </div>
          </MaskedLine>

          {/* Realistic Codoh App Window modeled on docs/codoh/app-dark.png */}
          <div
            style={{
              width: 1540,
              height: 820,
              borderRadius: 22,
              background: "#0f1117",
              border: "1px solid rgba(255,255,255,0.12)",
              boxShadow:
                "0 45px 110px -20px rgba(0,0,0,0.88), 0 0 80px rgba(79, 70, 229, 0.16)",
              display: "grid",
              gridTemplateColumns: "310px 1fr",
              overflow: "hidden",
              transform: `perspective(1600px) rotateX(${interpolate(windowEnter, [0, 1], [6, 0])}deg) translate3d(0, ${interpolate(windowEnter, [0, 1], [48, 0])}px, 0) scale(${interpolate(windowEnter, [0, 1], [0.95, 1])})`,
            }}
          >
            {/* Left Sidebar */}
            <div
              style={{
                background: "#141720",
                borderRight: "1px solid #242936",
                padding: 20,
                display: "flex",
                flexDirection: "column",
                gap: 16,
              }}
            >
              <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                <CodohLogo size={38} glow={0.35} idPrefix="s2-win" />
                <div>
                  <div style={{ fontSize: 19, fontWeight: 750 }}>Codoh</div>
                  <div style={{ fontSize: 13, color: COLORS.muted }}>Your coding assistant</div>
                </div>
              </div>
              <div
                style={{
                  height: 44,
                  borderRadius: 12,
                  background: "linear-gradient(135deg, #4f46e5, #2563eb)",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  fontWeight: 650,
                  fontSize: 16,
                  color: "#fff",
                }}
              >
                + New chat
              </div>
              <div style={{ fontSize: 13, color: COLORS.muted, fontWeight: 600, marginTop: 6 }}>
                weather-app
              </div>
              {[
                { title: "7-day forecast view", dot: COLORS.claude, time: "now", active: false },
                { title: "Fix empty days in forecast", dot: COLORS.claude, time: "5m", active: true },
                { title: "Add a dark mode toggle", dot: COLORS.codex, time: "2h", active: false },
              ].map((c) => (
                <div
                  key={c.title}
                  style={{
                    padding: "11px 12px",
                    borderRadius: 10,
                    background: c.active ? "rgba(129, 140, 248, 0.16)" : "transparent",
                    display: "flex",
                    alignItems: "center",
                    gap: 10,
                    fontSize: 15,
                    color: c.active ? "#fff" : COLORS.muted,
                  }}
                >
                  <span
                    style={{
                      width: 9,
                      height: 9,
                      borderRadius: "50%",
                      background: c.dot,
                      flexShrink: 0,
                    }}
                  />
                  <span style={{ flex: 1, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    {c.title}
                  </span>
                  <span style={{ fontSize: 12, color: COLORS.faint }}>{c.time}</span>
                </div>
              ))}
            </div>

            {/* Main Chat Column */}
            <div style={{ display: "flex", flexDirection: "column", background: "#0f1117" }}>
              {/* Top bar */}
              <div
                style={{
                  height: 60,
                  padding: "0 24px",
                  borderBottom: "1px solid #242936",
                  background: "#141720",
                  display: "flex",
                  alignItems: "center",
                  gap: 12,
                  fontSize: 15,
                  color: COLORS.muted,
                }}
              >
                {["weather-app", "Files", "Terminal", "Run"].map((chip) => (
                  <div
                    key={chip}
                    style={{
                      padding: "6px 14px",
                      borderRadius: 9,
                      background: "#1c202c",
                      border: "1px solid #2a3040",
                      color: "#e2e8f0",
                      display: "flex",
                      alignItems: "center",
                      gap: 7,
                    }}
                  >
                    {chip === "Terminal" && <TerminalIcon size={15} />}
                    {chip}
                  </div>
                ))}
                <div
                  style={{
                    padding: "6px 14px",
                    borderRadius: 9,
                    background: "#1c202c",
                    border: "1px solid #2a3040",
                    color: "#cbd5e1",
                    display: "flex",
                    alignItems: "center",
                    gap: 7,
                  }}
                >
                  <GitBranchIcon size={15} />
                  fix/forecast-nan
                </div>
                <div
                  style={{
                    padding: "6px 14px",
                    borderRadius: 9,
                    background: "rgba(245, 158, 11, 0.14)",
                    border: "1px solid rgba(251, 191, 36, 0.3)",
                    color: "#fbbf24",
                    fontWeight: 600,
                  }}
                >
                  2 changed
                </div>
              </div>

              {/* Conversation Thread */}
              <div
                style={{
                  flex: 1,
                  padding: "28px 46px",
                  display: "flex",
                  flexDirection: "column",
                  gap: 22,
                }}
              >
                {/* Claude Code reply */}
                <div style={{ display: "flex", gap: 16, alignItems: "flex-start" }}>
                  <div style={{ marginTop: 4 }}>
                    <ClaudeIcon size={26} />
                  </div>
                  <div style={{ flex: 1 }}>
                    <div style={{ fontSize: 16, color: COLORS.muted, marginBottom: 8 }}>
                      <strong style={{ color: "#fff" }}>Opus 5.5</strong> · Claude Code · your Claude plan
                    </div>
                    <div style={{ fontSize: 19, lineHeight: 1.5, color: "#e5e9f5" }}>
                      Fixed <code style={{ fontFamily: FONT_MONO, color: "#a5b4fc", background: "#1b2032", padding: "2px 8px", borderRadius: 6 }}>dailySummary</code> in{" "}
                      <code style={{ fontFamily: FONT_MONO, color: "#93c5fd", background: "#1b2032", padding: "2px 8px", borderRadius: 6 }}>forecast.ts:4-9</code>. All 3 forecast tests pass.
                    </div>
                    <div style={{ display: "flex", gap: 14, marginTop: 12, fontSize: 15 }}>
                      <span
                        style={{
                          padding: "5px 14px",
                          borderRadius: 999,
                          background: "#181d2a",
                          border: "1px solid #2b3245",
                          color: "#cbd5e1",
                        }}
                      >
                        2 files changed{" "}
                        <span style={{ color: COLORS.addText, fontWeight: 700 }}>+8</span>{" "}
                        <span style={{ color: COLORS.delText, fontWeight: 700 }}>−3</span>
                      </span>
                      <span style={{ color: COLORS.faint, alignSelf: "center" }}>✓ Done in 48s</span>
                    </div>
                  </div>
                </div>

                {/* Iconic Seamless Handoff Divider */}
                <div
                  style={{
                    alignSelf: "center",
                    padding: "9px 22px",
                    borderRadius: 999,
                    background: "rgba(46, 199, 245, 0.12)",
                    border: "1px solid rgba(46, 199, 245, 0.38)",
                    color: "#bae6fd",
                    fontSize: 16,
                    fontWeight: 600,
                    transform: `scale(${interpolate(handoffIn, [0, 1], [0.88, 1])})`,
                    opacity: clamp01(handoffIn * 1.8),
                    boxShadow: "0 0 28px rgba(46, 199, 245, 0.2)",
                  }}
                >
                  ✦ Now with Codex (ChatGPT). It got a summary of this chat.
                </div>

                {/* User follow-up bubble */}
                <div
                  style={{
                    alignSelf: "flex-end",
                    padding: "13px 22px",
                    borderRadius: 16,
                    background: "#1e2436",
                    border: "1px solid #2f3750",
                    fontSize: 18,
                    color: "#f1f5f9",
                    opacity: clamp01(handoffIn * 1.4),
                  }}
                >
                  Double-check the edge case in{" "}
                  <span style={{ fontFamily: FONT_MONO, color: "#93c5fd" }}>forecast.ts:18-26</span>, please.
                </div>

                {/* Codex reply */}
                <div
                  style={{
                    display: "flex",
                    gap: 16,
                    alignItems: "flex-start",
                    opacity: clamp01(gptReplyIn * 1.6),
                    transform: `translate3d(0, ${interpolate(gptReplyIn, [0, 1], [20, 0])}px, 0)`,
                  }}
                >
                  <div style={{ marginTop: 4 }}>
                    <OpenAIIcon size={26} color="#eceef5" />
                  </div>
                  <div style={{ flex: 1 }}>
                    <div style={{ fontSize: 16, color: COLORS.muted, marginBottom: 8 }}>
                      <strong style={{ color: "#fff" }}>GPT-6.2 Sol</strong> · Codex · your ChatGPT plan
                    </div>
                    <div style={{ fontSize: 19, lineHeight: 1.5, color: "#e5e9f5" }}>
                      The fix is right. One more edge case: a day where <strong>every</strong> hour is missing its temperature — I can add a test for it right now.
                    </div>
                  </div>
                </div>
              </div>

              {/* Composer bar */}
              <div
                style={{
                  margin: "0 36px 26px",
                  padding: "16px 20px",
                  borderRadius: 18,
                  background: "#161a25",
                  border: "1px solid rgba(129, 140, 248, 0.35)",
                  display: "flex",
                  flexDirection: "column",
                  gap: 14,
                }}
              >
                <div style={{ fontSize: 17, color: COLORS.faint }}>
                  Ask Codoh to build, fix or explain something... (@ for files, / for commands)
                </div>
                <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                  {[
                    { label: "GPT-6.2 Sol", dot: COLORS.codex },
                    { label: "Ask first" },
                    { label: "Here" },
                    { label: "Effort: High" },
                  ].map((pill) => (
                    <div
                      key={pill.label}
                      style={{
                        padding: "6px 14px",
                        borderRadius: 999,
                        background: "#1f2433",
                        border: "1px solid #30374c",
                        fontSize: 14,
                        color: "#e2e8f0",
                        display: "flex",
                        alignItems: "center",
                        gap: 8,
                      }}
                    >
                      {pill.dot && (
                        <span
                          style={{
                            width: 8,
                            height: 8,
                            borderRadius: "50%",
                            background: pill.dot,
                          }}
                        />
                      )}
                      {pill.label} ▾
                    </div>
                  ))}
                  <div style={{ marginLeft: "auto", display: "flex", alignItems: "center", gap: 14, color: COLORS.muted }}>
                    <PhoneHandsetIcon size={18} />
                    <MicIcon size={18} />
                    <div
                      style={{
                        width: 36,
                        height: 36,
                        borderRadius: 10,
                        background: "linear-gradient(135deg, #4f46e5, #2563eb)",
                        display: "grid",
                        placeItems: "center",
                        color: "#fff",
                        fontWeight: 700,
                      }}
                    >
                      ↑
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </SceneShell>
  );
};
