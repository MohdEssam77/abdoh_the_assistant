import React from "react";
import { Easing, interpolate, spring } from "remotion";
import {
  ClaudeIcon,
  CloudIcon,
  CodohLogo,
  GeminiIcon,
  GitBranchIcon,
  OpenAIIcon,
  ShieldIcon,
} from "../components/BrandIcons";
import { LivingWave } from "../components/LivingWave";
import {
  AnimatedCursor,
  EyebrowBadge,
  MaskedLine,
  SPRING_SMOOTH,
  SPRING_SNAPPY,
  SceneShell,
  clamp01,
} from "../components/MotionPrimitives";
import { COLORS, FONT_MONO, FPS, HEIGHT, WIDTH } from "../theme";

/**
 * Scene 5 (0:34 - 0:44, 600f): Cloud Tasks + Private Tailscale Phone App.
 * Beat 1 (0..240): Flip Here -> Cloud; wave launches to remote agents (Claude/Codex/Antigravity).
 * Beat 2 (240..600): Wave sweeps into two sleek obsidian phones -> tap Allow -> Commit & Push.
 */
export const Scene5CloudPhone: React.FC<{ frame: number }> = ({ frame }) => {
  // Click "Here -> Cloud" at local f=78 (t=35.3s)
  const isCloud = frame >= 78;
  const cloudLaunch = spring({ frame: frame - 80, fps: FPS, config: SPRING_SMOOTH });

  // Curved cursor path to the Here/Cloud pill (f=14..78)
  const curT = interpolate(frame, [14, 72], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.inOut(Easing.cubic),
  });
  const curX = interpolate(curT, [0, 1], [1160, 815]);
  const curY = interpolate(curT, [0, 1], [860, 742]) - Math.sin(curT * Math.PI) * 58;
  const curClick = frame >= 78 ? clamp01((frame - 78) / 24) : 0;

  // Transition to Phone stage at f=232..268
  const phonePhase = interpolate(frame, [232, 268], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.inOut(Easing.cubic),
  });
  const phoneLeftIn = spring({ frame: frame - 248, fps: FPS, config: SPRING_SMOOTH });
  const phoneRightIn = spring({ frame: frame - 262, fps: FPS, config: SPRING_SMOOTH });

  // Phone tap "Allow" at local f=372 (t=40.2s) and "Commit & Push" at f=492 (t=42.2s)
  const isAllowed = frame >= 372;
  const allowTapRing = frame >= 372 ? clamp01((frame - 372) / 28) : 0;
  const isPushed = frame >= 492;
  const pushTapRing = frame >= 492 ? clamp01((frame - 492) / 28) : 0;

  return (
    <SceneShell frame={frame} duration={600} fadeIn={16} fadeOut={18}>
      {/* PHASE 1: CLOUD TASKS */}
      {phonePhase < 0.99 && (
        <div
          style={{
            position: "absolute",
            inset: 0,
            opacity: 1 - phonePhase,
            transform: `scale(${interpolate(phonePhase, [0, 1], [1, 0.94])})`,
          }}
        >
          <div
            style={{
              position: "absolute",
              top: 60,
              left: 0,
              right: 0,
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              gap: 14,
              textAlign: "center",
            }}
          >
            <EyebrowBadge frame={frame} delay={4} text="Local or Cloud · One toggle" />
            <MaskedLine frame={frame} delay={10}>
              <div style={{ fontSize: 62, fontWeight: 800, letterSpacing: "-0.04em" }}>
                Close your laptop.{" "}
                <span style={{ color: COLORS.waveMid }}>It keeps shipping.</span>
              </div>
            </MaskedLine>
          </div>

          {/* Cloud Uplink Beam connecting Composer -> Cloud Hub */}
          {isCloud && (
            <svg
              width={WIDTH}
              height={HEIGHT}
              style={{ position: "absolute", inset: 0, pointerEvents: "none" }}
            >
              <defs>
                <linearGradient id="s5-beam" x1="960" y1="635" x2="960" y2="395" gradientUnits="userSpaceOnUse">
                  <stop offset="0%" stopColor={COLORS.indigoLight} stopOpacity="0.2" />
                  <stop offset="50%" stopColor={COLORS.waveMid} />
                  <stop offset="100%" stopColor={COLORS.abdohGlow} />
                </linearGradient>
              </defs>
              <line
                x1="960"
                y1="635"
                x2="960"
                y2={interpolate(cloudLaunch, [0, 1], [635, 398])}
                stroke="url(#s5-beam)"
                strokeWidth="4.5"
                strokeLinecap="round"
              />
              <circle
                cx="960"
                cy={interpolate(((frame - 78) % 36) / 36, [0, 1], [625, 405])}
                r="7"
                fill="#ffffff"
                opacity={clamp01(cloudLaunch)}
              />
            </svg>
          )}

          {/* Cloud Execution Card (pops up once Cloud is toggled) */}
          <div
            style={{
              position: "absolute",
              left: "50%",
              top: 255,
              width: 1180,
              transform: `translateX(-50%) translate3d(0, ${interpolate(cloudLaunch, [0, 1], [44, 0])}px, 0) scale(${interpolate(cloudLaunch, [0, 1], [0.92, 1])})`,
              opacity: isCloud ? clamp01(cloudLaunch * 1.6) : 0,
              padding: "30px 36px",
              borderRadius: 26,
              background: "linear-gradient(145deg, rgba(19, 28, 48, 0.96), rgba(12, 16, 28, 0.96))",
              border: "1.5px solid rgba(46, 199, 245, 0.45)",
              boxShadow: "0 30px 80px -18px rgba(0,0,0,0.85), 0 0 60px rgba(46, 199, 245, 0.16)",
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 30,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 22 }}>
              <div
                style={{
                  width: 72,
                  height: 72,
                  borderRadius: 20,
                  background: "rgba(46, 199, 245, 0.14)",
                  border: "1px solid rgba(46, 199, 245, 0.4)",
                  display: "grid",
                  placeItems: "center",
                }}
              >
                <CloudIcon size={36} color={COLORS.waveMid} />
              </div>
              <div>
                <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                  <span style={{ fontSize: 27, fontWeight: 750 }}>Running in the Cloud</span>
                  <span
                    style={{
                      padding: "4px 12px",
                      borderRadius: 999,
                      background: "rgba(74, 222, 128, 0.14)",
                      color: COLORS.addText,
                      fontSize: 14,
                      fontWeight: 700,
                      fontFamily: FONT_MONO,
                    }}
                  >
                    codoh/cloud-ef37b1
                  </span>
                </div>
                <div style={{ fontSize: 18, color: COLORS.muted, marginTop: 6 }}>
                  Snapshot pushed safely (.env excluded) · Turn your PC off · Bring back changes in one click
                </div>
              </div>
            </div>

            <div style={{ display: "flex", gap: 14, flexShrink: 0 }}>
              {[
                { icon: <ClaudeIcon size={24} />, label: "--cloud" },
                { icon: <OpenAIIcon size={24} color="#f1f5f9" />, label: "--cloud" },
                { icon: <GeminiIcon size={24} idPrefix="s5-gem" />, label: "remote" },
              ].map((ag, i) => (
                <div
                  key={i}
                  style={{
                    padding: "10px 16px",
                    borderRadius: 14,
                    background: "#182034",
                    border: "1px solid rgba(255,255,255,0.1)",
                    display: "flex",
                    alignItems: "center",
                    gap: 8,
                    fontFamily: FONT_MONO,
                    fontSize: 14,
                    color: "#cbd5e1",
                  }}
                >
                  {ag.icon}
                  {ag.label}
                </div>
              ))}
            </div>
          </div>

          {/* Composer Pill Dock */}
          <div
            style={{
              position: "absolute",
              left: "50%",
              top: 635,
              width: 1120,
              transform: "translateX(-50%)",
              padding: "26px 32px",
              borderRadius: 24,
              background: "#141824",
              border: "1px solid rgba(255,255,255,0.12)",
              boxShadow: "0 30px 80px -20px rgba(0,0,0,0.88)",
              display: "flex",
              flexDirection: "column",
              gap: 20,
            }}
          >
            <div style={{ fontSize: 22, color: "#e2e8f0", fontWeight: 500 }}>
              Migrate all 18 dashboard pages to the new design system and run full regression tests
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
              <div
                style={{
                  padding: "10px 18px",
                  borderRadius: 999,
                  background: "#1e2436",
                  border: "1px solid #2f3850",
                  fontSize: 16,
                  display: "flex",
                  alignItems: "center",
                  gap: 8,
                }}
              >
                <span style={{ width: 9, height: 9, borderRadius: "50%", background: COLORS.claude }} />
                Opus 5.5 ▾
              </div>
              <div
                style={{
                  padding: "10px 18px",
                  borderRadius: 999,
                  background: "#1e2436",
                  border: "1px solid #2f3850",
                  fontSize: 16,
                }}
              >
                Auto-edit ▾
              </div>
              {/* The Hero Here -> Cloud Pill */}
              <div
                style={{
                  padding: "10px 22px",
                  borderRadius: 999,
                  background: isCloud
                    ? "linear-gradient(135deg, rgba(79, 70, 229, 0.38), rgba(46, 199, 245, 0.34))"
                    : "#1e2436",
                  border: isCloud
                    ? `1.5px solid ${COLORS.waveMid}`
                    : "1px solid #2f3850",
                  boxShadow: isCloud ? "0 0 28px rgba(46, 199, 245, 0.35)" : "none",
                  fontSize: 17,
                  fontWeight: 700,
                  color: isCloud ? "#ffffff" : "#cbd5e1",
                  display: "flex",
                  alignItems: "center",
                  gap: 9,
                }}
              >
                <CloudIcon size={18} color={isCloud ? COLORS.waveMid : COLORS.muted} />
                {isCloud ? "Cloud ▾" : "Here ▾"}
              </div>
              <div
                style={{
                  marginLeft: "auto",
                  padding: "10px 24px",
                  borderRadius: 12,
                  background: "linear-gradient(135deg, #4f46e5, #2563eb)",
                  color: "#fff",
                  fontWeight: 700,
                  fontSize: 16,
                }}
              >
                {isCloud ? "Launch in Cloud ↑" : "Send ↑"}
              </div>
            </div>
          </div>

          <AnimatedCursor
            x={curX}
            y={curY}
            opacity={interpolate(frame, [10, 22, 115, 135], [0, 1, 1, 0], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
            })}
            clickProgress={curClick}
          />
        </div>
      )}

      {/* PHASE 2: PRIVATE PHONE APP VIA TAILSCALE */}
      {phonePhase > 0.01 && (
        <div
          style={{
            position: "absolute",
            inset: 0,
            opacity: phonePhase,
          }}
        >
          {/* Ambient Tailscale wave passing behind both phones */}
          <LivingWave
            frame={frame}
            yCenter={HEIGHT * 0.62}
            amplitude={28}
            frequency={2.2}
            speed={0.11}
            opacity={0.48}
            strokeWidth={3.5}
            colors={[COLORS.indigoLight, COLORS.waveMid, COLORS.abdohGlow]}
            xStart={60}
            xEnd={WIDTH - 60}
            echoes={2}
            envelope
            id="phone-wave"
          />

          {/* Left side editorial copy */}
          <div
            style={{
              position: "absolute",
              left: 120,
              top: 170,
              width: 620,
              display: "flex",
              flexDirection: "column",
              alignItems: "flex-start",
              gap: 22,
            }}
          >
            <EyebrowBadge
              frame={frame}
              delay={246}
              text="Private via Tailscale · Zero open ports"
              dotColor={COLORS.addText}
            />
            <MaskedLine frame={frame} delay={252}>
              <div
                style={{
                  fontSize: 64,
                  fontWeight: 800,
                  letterSpacing: "-0.04em",
                  lineHeight: 1.05,
                }}
              >
                Approve &amp; ship{" "}
                <span
                  style={{
                    background: `linear-gradient(120deg, ${COLORS.accent} 0%, ${COLORS.waveMid} 100%)`,
                    WebkitBackgroundClip: "text",
                    WebkitTextFillColor: "transparent",
                  }}
                >
                  from your pocket.
                </span>
              </div>
            </MaskedLine>
            <div style={{ fontSize: 22, lineHeight: 1.55, color: COLORS.muted }}>
              Codoh has its own phone app. Get push alerts when an agent needs you, review diffs, answer questions, run commands, and commit &amp; push — privately from anywhere.
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 10, marginTop: 8 }}>
              {[
                "Push alerts",
                "Allow / Deny",
                "Live diffs",
                "Dictate & Call",
                "Commit & Push",
              ].map((tag) => (
                <div
                  key={tag}
                  style={{
                    padding: "9px 16px",
                    borderRadius: 999,
                    background: "rgba(255,255,255,0.06)",
                    border: "1px solid rgba(255,255,255,0.11)",
                    fontSize: 15,
                    fontWeight: 600,
                    color: "#e2e8f0",
                  }}
                >
                  {tag}
                </div>
              ))}
            </div>
          </div>

          {/* TWO SLEEK OBSIDIAN IPHONES (faithful to docs/codoh/phone-dark.png) */}
          {/* Phone 1: Approval & Questions */}
          <div
            style={{
              position: "absolute",
              left: 830,
              top: 105,
              width: 455,
              height: 870,
              borderRadius: 52,
              background: "#0b0d13",
              border: "7px solid #262b38",
              boxShadow: "0 44px 100px -18px rgba(0,0,0,0.92), 0 0 50px rgba(79,70,229,0.22)",
              padding: "28px 22px",
              display: "flex",
              flexDirection: "column",
              gap: 15,
              overflow: "hidden",
              transform: `translate3d(0, ${interpolate(phoneLeftIn, [0, 1], [70, 0])}px, 0)`,
            }}
          >
            {/* Dynamic Island */}
            <div
              style={{
                width: 112,
                height: 26,
                borderRadius: 999,
                background: "#000",
                alignSelf: "center",
                marginBottom: 4,
              }}
            />

            {/* Header */}
            <div style={{ display: "flex", alignItems: "center", gap: 11 }}>
              <CodohLogo size={34} glow={0.35} idPrefix="s5-p1" />
              <div>
                <div style={{ fontSize: 18, fontWeight: 750 }}>Codoh</div>
                <div style={{ fontSize: 12.5, color: COLORS.addText, display: "flex", alignItems: "center", gap: 5 }}>
                  <ShieldIcon size={12} color={COLORS.addText} />
                  Connected via Tailscale
                </div>
              </div>
              <div
                style={{
                  marginLeft: "auto",
                  width: 36,
                  height: 36,
                  borderRadius: 11,
                  background: "linear-gradient(135deg, #4f46e5, #2563eb)",
                  display: "grid",
                  placeItems: "center",
                  fontSize: 20,
                  fontWeight: 700,
                }}
              >
                +
              </div>
            </div>

            <div style={{ fontSize: 12, fontWeight: 800, color: COLORS.warnText, letterSpacing: "0.08em", marginTop: 4 }}>
              NEEDS YOU
            </div>

            {/* Approval Card */}
            <div
              style={{
                padding: 18,
                borderRadius: 20,
                background: "#131722",
                border: isAllowed
                  ? "1.5px solid rgba(74, 222, 128, 0.55)"
                  : "1.5px solid rgba(251, 191, 36, 0.45)",
                display: "flex",
                flexDirection: "column",
                gap: 12,
                position: "relative",
              }}
            >
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                <div style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 15, fontWeight: 700 }}>
                  <ClaudeIcon size={18} />
                  Claude Code wants to run
                </div>
                <span
                  style={{
                    padding: "3px 9px",
                    borderRadius: 999,
                    background: isAllowed ? COLORS.addBg : COLORS.warnBg,
                    color: isAllowed ? COLORS.addText : COLORS.warnText,
                    fontSize: 11.5,
                    fontWeight: 700,
                  }}
                >
                  {isAllowed ? "Allowed" : "Needs you"}
                </span>
              </div>
              <div
                style={{
                  padding: "11px 14px",
                  borderRadius: 11,
                  background: "#0a0d14",
                  fontFamily: FONT_MONO,
                  fontSize: 14,
                  color: "#e2e8f0",
                }}
              >
                &gt; npm test -- --watch=false
              </div>

              {/* Allow / Always / Deny */}
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 9, position: "relative" }}>
                <div
                  style={{
                    height: 44,
                    borderRadius: 12,
                    background: isAllowed ? "#16a34a" : "#7c86ff",
                    color: "#fff",
                    display: "grid",
                    placeItems: "center",
                    fontSize: 15,
                    fontWeight: 750,
                    position: "relative",
                  }}
                >
                  {isAllowed ? "✓ Allowed" : "Allow"}
                  {allowTapRing > 0 && allowTapRing < 0.95 && (
                    <div
                      style={{
                        position: "absolute",
                        width: 44,
                        height: 44,
                        borderRadius: "50%",
                        border: "3px solid #fff",
                        transform: `scale(${interpolate(allowTapRing, [0, 1], [0.5, 2.4])})`,
                        opacity: 1 - allowTapRing,
                      }}
                    />
                  )}
                </div>
                <div
                  style={{
                    height: 44,
                    borderRadius: 12,
                    background: "#1c2130",
                    border: "1px solid #2d3448",
                    display: "grid",
                    placeItems: "center",
                    fontSize: 14,
                    color: "#cbd5e1",
                  }}
                >
                  Always
                </div>
                <div
                  style={{
                    height: 44,
                    borderRadius: 12,
                    background: "rgba(239, 68, 68, 0.1)",
                    border: "1px solid rgba(239, 68, 68, 0.3)",
                    display: "grid",
                    placeItems: "center",
                    fontSize: 14,
                    color: "#fca5a5",
                  }}
                >
                  Deny
                </div>
              </div>
            </div>

            {/* Interactive Question Card */}
            <div
              style={{
                padding: 18,
                borderRadius: 20,
                background: "#131722",
                border: "1px solid rgba(255,255,255,0.1)",
                display: "flex",
                flexDirection: "column",
                gap: 10,
              }}
            >
              <div style={{ fontSize: 15, fontWeight: 700 }}>Which test runner should we use?</div>
              <div
                style={{
                  padding: "11px 14px",
                  borderRadius: 12,
                  background: "rgba(129, 140, 248, 0.14)",
                  border: "1px solid rgba(129, 140, 248, 0.45)",
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                }}
              >
                <span style={{ fontWeight: 700, fontSize: 15 }}>pytest</span>
                <span
                  style={{
                    padding: "2px 8px",
                    borderRadius: 6,
                    background: "rgba(129,140,248,0.25)",
                    color: "#c7d2fe",
                    fontSize: 11,
                    fontWeight: 700,
                  }}
                >
                  Recommended
                </span>
              </div>
              <div
                style={{
                  padding: "11px 14px",
                  borderRadius: 12,
                  background: "#191e2c",
                  fontSize: 14,
                  color: COLORS.muted,
                }}
              >
                unittest
              </div>
            </div>

            {/* Working Now Section (matches phone-dark.png) */}
            <div style={{ fontSize: 12, fontWeight: 800, color: COLORS.muted, letterSpacing: "0.08em", marginTop: 4 }}>
              WORKING NOW
            </div>
            <div
              style={{
                padding: "14px 16px",
                borderRadius: 18,
                background: "#131722",
                border: "1px solid rgba(255,255,255,0.08)",
                display: "flex",
                alignItems: "center",
                gap: 12,
              }}
            >
              <OpenAIIcon size={22} color="#eceef5" />
              <div style={{ flex: 1 }}>
                <div style={{ fontSize: 15, fontWeight: 700 }}>Speed up the image loader</div>
                <div style={{ fontSize: 12.5, color: COLORS.muted }}>Codex · GPT-6.2 Sol</div>
              </div>
              <span
                style={{
                  width: 9,
                  height: 9,
                  borderRadius: "50%",
                  background: COLORS.waveMid,
                  boxShadow: `0 0 10px ${COLORS.waveMid}`,
                }}
              />
            </div>
          </div>

          {/* Phone 2: Live Changes & Commit + Push */}
          <div
            style={{
              position: "absolute",
              left: 1335,
              top: 145,
              width: 455,
              height: 830,
              borderRadius: 52,
              background: "#0b0d13",
              border: "7px solid #262b38",
              boxShadow: "0 44px 100px -18px rgba(0,0,0,0.92), 0 0 50px rgba(46,199,245,0.18)",
              padding: "28px 22px",
              display: "flex",
              flexDirection: "column",
              gap: 15,
              overflow: "hidden",
              transform: `translate3d(0, ${interpolate(phoneRightIn, [0, 1], [95, 0])}px, 0)`,
            }}
          >
            <div
              style={{
                width: 112,
                height: 26,
                borderRadius: 999,
                background: "#000",
                alignSelf: "center",
              }}
            />

            <div>
              <div style={{ fontSize: 18, fontWeight: 750 }}>Add a dark mode</div>
              <div style={{ fontSize: 13, color: COLORS.muted, display: "flex", alignItems: "center", gap: 6, marginTop: 2 }}>
                <GitBranchIcon size={13} />
                portfolio · feature/dark-mode
              </div>
            </div>

            {/* Tabs */}
            <div style={{ display: "flex", gap: 8 }}>
              {["Chat", "Changes", "Files", "History"].map((t) => (
                <div
                  key={t}
                  style={{
                    padding: "6px 13px",
                    borderRadius: 999,
                    background: t === "Changes" ? "#fff" : "#171c29",
                    color: t === "Changes" ? "#0f1117" : COLORS.muted,
                    fontSize: 13,
                    fontWeight: 700,
                  }}
                >
                  {t}
                </div>
              ))}
            </div>

            {/* Diff preview 1 */}
            <div
              style={{
                padding: 16,
                borderRadius: 18,
                background: "#121621",
                border: "1px solid #242a3a",
                fontFamily: FONT_MONO,
                fontSize: 13.5,
                lineHeight: 1.65,
                display: "flex",
                flexDirection: "column",
                gap: 6,
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", color: "#cbd5e1", fontFamily: "inherit", fontWeight: 650 }}>
                <span>src/hooks/useTheme.ts</span>
                <span>
                  <span style={{ color: COLORS.addText }}>+24</span>{" "}
                  <span style={{ color: COLORS.delText }}>−4</span>
                </span>
              </div>
              <div style={{ background: COLORS.addBg, color: "#86efac", padding: "3px 8px", borderRadius: 6 }}>
                + const prefersDark = matchMedia(…)
              </div>
              <div style={{ background: COLORS.addBg, color: "#86efac", padding: "3px 8px", borderRadius: 6 }}>
                + document.documentElement.dataset.theme
              </div>
            </div>

            {/* Diff preview 2 */}
            <div
              style={{
                padding: 16,
                borderRadius: 18,
                background: "#121621",
                border: "1px solid #242a3a",
                fontFamily: FONT_MONO,
                fontSize: 13.5,
                lineHeight: 1.65,
                display: "flex",
                flexDirection: "column",
                gap: 6,
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", color: "#cbd5e1", fontFamily: "inherit", fontWeight: 650 }}>
                <span>src/styles/theme.css</span>
                <span>
                  <span style={{ color: COLORS.addText }}>+18</span>{" "}
                  <span style={{ color: COLORS.delText }}>−2</span>
                </span>
              </div>
              <div style={{ background: COLORS.delBg, color: "#fca5a5", padding: "3px 8px", borderRadius: 6 }}>
                − --bg: #ffffff;
              </div>
              <div style={{ background: COLORS.addBg, color: "#86efac", padding: "3px 8px", borderRadius: 6 }}>
                + --bg: #0f1117; --accent: #818cf8;
              </div>
            </div>

            {/* AI commit box */}
            <div
              style={{
                padding: 16,
                borderRadius: 18,
                background: "#141926",
                border: "1px solid #272f42",
                display: "flex",
                flexDirection: "column",
                gap: 12,
                marginTop: "auto",
              }}
            >
              <div style={{ fontSize: 13, color: COLORS.waveMid, fontWeight: 700 }}>
                ✦ AI COMMIT MESSAGE
              </div>
              <div style={{ fontSize: 15, color: "#f1f5f9", fontFamily: FONT_MONO }}>
                feat(ui): follow system dark mode with header toggle
              </div>
              <div
                style={{
                  height: 48,
                  borderRadius: 14,
                  background: isPushed
                    ? "linear-gradient(135deg, #16a34a, #0d9488)"
                    : "linear-gradient(135deg, #4f46e5, #2563eb)",
                  display: "grid",
                  placeItems: "center",
                  fontSize: 16,
                  fontWeight: 750,
                  color: "#fff",
                  position: "relative",
                }}
              >
                {isPushed ? "✓ Pushed to origin" : "Commit & Push ↑"}
                {pushTapRing > 0 && pushTapRing < 0.95 && (
                  <div
                    style={{
                      position: "absolute",
                      width: 48,
                      height: 48,
                      borderRadius: "50%",
                      border: "3px solid #fff",
                      transform: `scale(${interpolate(pushTapRing, [0, 1], [0.5, 2.5])})`,
                      opacity: 1 - pushTapRing,
                    }}
                  />
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </SceneShell>
  );
};
