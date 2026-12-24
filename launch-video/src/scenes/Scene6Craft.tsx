import React from "react";
import { Easing, interpolate, spring } from "remotion";
import {
  CodohLogo,
  GitBranchIcon,
  SparklesIcon,
  TerminalIcon,
} from "../components/BrandIcons";
import { LivingWave } from "../components/LivingWave";
import {
  EyebrowBadge,
  MaskedLine,
  SPRING_SMOOTH,
  SPRING_SNAPPY,
  SceneShell,
  clamp01,
} from "../components/MotionPrimitives";
import { CODOH_THEMES, COLORS, FONT_MONO, FPS, HEIGHT, WIDTH } from "../theme";

/**
 * Scene 6 (0:44 - 0:52, 480f): Git Graph, Terminal, Checkpoints + Live Theme Wave & Self-Modding!
 * Beat 1 (0..235): Full developer cockpit (Git Graph + AI commits + Terminal + Checkpoints).
 * Beat 2 (235..480): A glowing wave sweeps across Codoh, morphing themes LIVE + spawning a custom Mod button!
 */
export const Scene6Craft: React.FC<{ frame: number }> = ({ frame }) => {
  const aiCommitReady = frame >= 90;
  const aiCommitPop = spring({ frame: frame - 90, fps: FPS, config: SPRING_SNAPPY });

  // Switch to Themes & Mods showcase at f=232..262
  const modPhase = interpolate(frame, [230, 260], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.inOut(Easing.cubic),
  });

  // Cycle cleanly across 4 real Codoh themes during f=245..455 (synced to wave sweeps)
  const themeIndex =
    frame < 285 ? 0 : frame < 335 ? 1 : frame < 385 ? 2 : frame < 430 ? 3 : 4;
  const activeTheme = CODOH_THEMES[themeIndex];

  // Diagonal shimmer curtain sweeping across the window on theme changes
  const sweepProgress = ((frame - 235) % 50) / 50;
  const sweepX = interpolate(sweepProgress, [0, 1], [-260, 1680]);

  // Live Mod button ("Fork") spawns at local f=378 (t=50.3s audio click!)
  const modApplied = frame >= 378;
  const modBtnPop = spring({ frame: frame - 378, fps: FPS, config: SPRING_SNAPPY });

  return (
    <SceneShell frame={frame} duration={480} fadeIn={16} fadeOut={18}>
      {/* PHASE 1: GIT GRAPH, AI COMMITS, TERMINAL & CHECKPOINTS */}
      {modPhase < 0.99 && (
        <div
          style={{
            position: "absolute",
            inset: 0,
            opacity: 1 - modPhase,
            transform: `scale(${interpolate(modPhase, [0, 1], [1, 0.95])})`,
          }}
        >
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
            <EyebrowBadge frame={frame} delay={4} text="Built-in developer workstation" />
            <MaskedLine frame={frame} delay={10}>
              <div style={{ fontSize: 60, fontWeight: 800, letterSpacing: "-0.04em" }}>
                Source control, terminal,{" "}
                <span style={{ color: COLORS.waveMid }}>and instant rollback.</span>
              </div>
            </MaskedLine>
          </div>

          {/* Left Card: Visual Git Graph + AI Commit Message */}
          <div
            style={{
              position: "absolute",
              left: 130,
              top: 268,
              width: 810,
              height: 690,
              padding: 32,
              borderRadius: 26,
              background: "#131723",
              border: "1px solid rgba(255,255,255,0.11)",
              boxShadow: "0 30px 75px -20px rgba(0,0,0,0.85)",
              display: "flex",
              flexDirection: "column",
              gap: 20,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 10, fontSize: 22, fontWeight: 750 }}>
                <GitBranchIcon size={22} color={COLORS.waveMid} />
                History &amp; Source Control
              </div>
              <span
                style={{
                  padding: "6px 14px",
                  borderRadius: 999,
                  background: "rgba(129, 140, 248, 0.14)",
                  color: "#c7d2fe",
                  fontFamily: FONT_MONO,
                  fontSize: 14,
                }}
              >
                fix/forecast-nan
              </span>
            </div>

            {/* Multi-lane Git Commit Graph */}
            <div style={{ position: "relative", paddingLeft: 62, display: "flex", flexDirection: "column", gap: 18 }}>
              <svg
                width="56"
                height="265"
                style={{ position: "absolute", left: 0, top: 8 }}
              >
                <line x1="16" y1="16" x2="16" y2="245" stroke="#818cf8" strokeWidth="3" />
                <path d="M 16 88 C 16 115, 42 115, 42 145 L 42 205 C 42 225, 16 225, 16 245" fill="none" stroke="#2ec7f5" strokeWidth="3" />
                <circle cx="16" cy="18" r="7" fill="#4ade80" stroke="#131723" strokeWidth="3" />
                <circle cx="16" cy="86" r="7" fill="#818cf8" stroke="#131723" strokeWidth="3" />
                <circle cx="42" cy="154" r="7" fill="#2ec7f5" stroke="#131723" strokeWidth="3" />
                <circle cx="16" cy="228" r="7" fill="#818cf8" stroke="#131723" strokeWidth="3" />
              </svg>
              {[
                { msg: "feat(chart): batch hourly canvas path", hash: "d9fae74", tag: "HEAD", color: COLORS.addText },
                { msg: "fix(forecast): handle empty day arrays", hash: "2394f56", tag: "origin", color: COLORS.accent },
                { msg: "feat(cloud): remote agent snapshot", hash: "9120688", tag: "cloud", color: COLORS.waveMid },
                { msg: "feat(mods): customize Codoh by asking", hash: "846f7a8", tag: "main", color: COLORS.muted },
              ].map((c, idx) => (
                <div
                  key={c.hash}
                  style={{
                    padding: "11px 16px",
                    borderRadius: 12,
                    background: "#1a2030",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    opacity: clamp01(spring({ frame: frame - (16 + idx * 10), fps: FPS, config: SPRING_SNAPPY }) * 1.5),
                  }}
                >
                  <span style={{ fontSize: 16, fontWeight: 600 }}>{c.msg}</span>
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <span
                      style={{
                        padding: "2px 9px",
                        borderRadius: 6,
                        background: "rgba(255,255,255,0.06)",
                        color: c.color,
                        fontSize: 12,
                        fontWeight: 700,
                      }}
                    >
                      {c.tag}
                    </span>
                    <span style={{ fontFamily: FONT_MONO, fontSize: 13, color: COLORS.faint }}>
                      {c.hash}
                    </span>
                  </div>
                </div>
              ))}
            </div>

            {/* AI Commit Generator Box */}
            <div
              style={{
                marginTop: "auto",
                padding: 20,
                borderRadius: 18,
                background: "#0d111b",
                border: aiCommitReady ? `1.5px solid ${COLORS.waveMid}` : "1px solid #262e42",
                display: "flex",
                flexDirection: "column",
                gap: 12,
              }}
            >
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                <span style={{ fontSize: 14, fontWeight: 700, color: COLORS.waveMid, display: "flex", alignItems: "center", gap: 7 }}>
                  <SparklesIcon size={16} color={COLORS.waveMid} />
                  AI Commit Message
                </span>
                <span style={{ fontSize: 13, color: COLORS.addText, fontFamily: FONT_MONO }}>
                  +42 −11 staged
                </span>
              </div>
              <div
                style={{
                  fontFamily: FONT_MONO,
                  fontSize: 17,
                  color: aiCommitReady ? "#ffffff" : COLORS.faint,
                  transform: `translate3d(0, ${interpolate(aiCommitPop, [0, 1], [8, 0])}px, 0)`,
                }}
              >
                {aiCommitReady
                  ? "perf(chart): memoize hourly bins & debounce ResizeObserver"
                  : "Press ✨ to generate commit message from staged diff..."}
              </div>
            </div>
          </div>

          {/* Right Column: Integrated Terminal + Checkpoints */}
          <div
            style={{
              position: "absolute",
              right: 130,
              top: 268,
              width: 810,
              height: 690,
              display: "flex",
              flexDirection: "column",
              gap: 24,
            }}
          >
            {/* Integrated Terminal */}
            <div
              style={{
                flex: 1,
                padding: 28,
                borderRadius: 26,
                background: "#0b0f18",
                border: "1px solid rgba(255,255,255,0.11)",
                boxShadow: "0 30px 75px -20px rgba(0,0,0,0.85)",
                display: "flex",
                flexDirection: "column",
                gap: 14,
              }}
            >
              <div style={{ display: "flex", alignItems: "center", gap: 10, fontSize: 19, fontWeight: 700 }}>
                <TerminalIcon size={20} color={COLORS.accent} />
                Integrated Terminal &amp; Run Scripts
                <span
                  style={{
                    marginLeft: "auto",
                    padding: "4px 12px",
                    borderRadius: 8,
                    background: "rgba(74, 222, 128, 0.14)",
                    color: COLORS.addText,
                    fontSize: 13,
                    fontWeight: 700,
                  }}
                >
                  npm run dev · :5173
                </span>
              </div>
              <div
                style={{
                  fontFamily: FONT_MONO,
                  fontSize: 17,
                  lineHeight: 1.75,
                  color: "#cbd5e1",
                }}
              >
                <div>
                  <span style={{ color: COLORS.waveMid }}>❯</span> pytest -q
                </div>
                <div style={{ color: COLORS.addText }}>
                  .......................................... [100%]
                </div>
                <div style={{ color: COLORS.addText, fontWeight: 700 }}>
                  42 passed in 1.84s
                </div>
                <div style={{ color: COLORS.muted, marginTop: 6 }}>
                  ▸ Open in Preview ready → http://localhost:5173/
                </div>
              </div>
            </div>

            {/* Checkpoints & Forking Card */}
            <div
              style={{
                padding: 28,
                borderRadius: 26,
                background: "linear-gradient(145deg, rgba(24, 29, 44, 0.96), rgba(14, 18, 28, 0.96))",
                border: "1px solid rgba(129, 140, 248, 0.3)",
                boxShadow: "0 26px 65px -20px rgba(0,0,0,0.85)",
                display: "flex",
                flexDirection: "column",
                gap: 12,
              }}
            >
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                <div style={{ fontSize: 23, fontWeight: 750 }}>Checkpoints &amp; Chat Forking</div>
                <span
                  style={{
                    padding: "5px 14px",
                    borderRadius: 999,
                    background: "rgba(129,140,248,0.16)",
                    color: "#c7d2fe",
                    fontSize: 14,
                    fontWeight: 700,
                  }}
                >
                  /fork · Edit from here
                </span>
              </div>
              <div style={{ fontSize: 18, color: COLORS.muted, lineHeight: 1.5 }}>
                Every reply snapshots your files automatically in hidden git refs. Rewind code &amp; chat to any turn — or fork into a parallel experiment with one click.
              </div>
            </div>
          </div>
        </div>
      )}

      {/* PHASE 2: LIVE THEME WAVE SWEEP + SELF-CUSTOMIZING MODS */}
      {modPhase > 0.01 && (
        <div
          style={{
            position: "absolute",
            inset: 0,
            opacity: modPhase,
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            paddingTop: 52,
          }}
        >
          <LivingWave
            frame={frame}
            yCenter={HEIGHT * 0.56}
            amplitude={46}
            frequency={2.5}
            speed={0.16}
            opacity={0.55}
            strokeWidth={4.5}
            colors={[activeTheme.accent, activeTheme.accent2, COLORS.waveMid]}
            xStart={0}
            xEnd={WIDTH}
            echoes={2}
            id="theme-wave"
          />

          <EyebrowBadge
            frame={frame}
            delay={242}
            text="AI Themes & Self-Modding"
            dotColor={activeTheme.accent}
            accentBg={`${activeTheme.accent}24`}
            accentText={activeTheme.text}
          />

          <MaskedLine frame={frame} delay={248}>
            <div
              style={{
                fontSize: 56,
                fontWeight: 800,
                letterSpacing: "-0.04em",
                marginTop: 12,
                marginBottom: 26,
                textAlign: "center",
              }}
            >
              An app you can{" "}
              <span style={{ color: activeTheme.accent }}>reshape just by asking.</span>
            </div>
          </MaskedLine>

          {/* Live Morphing Codoh Window */}
          <div
            style={{
              width: 1460,
              height: 700,
              borderRadius: 24,
              background: activeTheme.bg,
              border: `1.5px solid ${activeTheme.border}`,
              boxShadow: `0 45px 110px -20px rgba(0,0,0,0.9), 0 0 80px ${activeTheme.accent}2e`,
              overflow: "hidden",
              position: "relative",
              display: "grid",
              gridTemplateColumns: "290px 1fr",
            }}
          >
            {/* Glowing diagonal wave sweep curtain */}
            <div
              style={{
                position: "absolute",
                top: -120,
                bottom: -120,
                left: sweepX,
                width: 190,
                transform: "skewX(-18deg)",
                background: `linear-gradient(90deg, transparent, ${activeTheme.accent}40, transparent)`,
                pointerEvents: "none",
                zIndex: 20,
              }}
            />

            {/* Sidebar */}
            <div
              style={{
                background: activeTheme.panel,
                borderRight: `1px solid ${activeTheme.border}`,
                padding: 22,
                display: "flex",
                flexDirection: "column",
                gap: 16,
              }}
            >
              <div style={{ display: "flex", alignItems: "center", gap: 11 }}>
                <CodohLogo
                  size={34}
                  glow={0.5}
                  braceColors={[activeTheme.accent, activeTheme.brand[0], activeTheme.brand[1]]}
                  waveColors={[activeTheme.accent2, activeTheme.accent, activeTheme.accent2]}
                  idPrefix="s6-logo"
                />
                <span style={{ fontSize: 19, fontWeight: 750, color: activeTheme.text }}>
                  Codoh
                </span>
              </div>
              <div
                style={{
                  height: 42,
                  borderRadius: 11,
                  background: `linear-gradient(135deg, ${activeTheme.brand[0]}, ${activeTheme.brand[1]})`,
                  display: "grid",
                  placeItems: "center",
                  color: "#fff",
                  fontWeight: 700,
                  fontSize: 15,
                }}
              >
                + New chat
              </div>

              {/* Theme Swatch List */}
              <div style={{ fontSize: 12, fontWeight: 700, color: activeTheme.muted, marginTop: 10 }}>
                LIVE THEMES
              </div>
              {CODOH_THEMES.map((t, idx) => (
                <div
                  key={t.id}
                  style={{
                    padding: "10px 12px",
                    borderRadius: 10,
                    background: idx === themeIndex ? `${t.accent}24` : "transparent",
                    border: idx === themeIndex ? `1px solid ${t.accent}66` : "1px solid transparent",
                    display: "flex",
                    alignItems: "center",
                    gap: 10,
                    color: idx === themeIndex ? activeTheme.text : activeTheme.muted,
                    fontSize: 15,
                    fontWeight: idx === themeIndex ? 700 : 500,
                  }}
                >
                  <span
                    style={{
                      width: 14,
                      height: 14,
                      borderRadius: "50%",
                      background: `linear-gradient(135deg, ${t.accent}, ${t.accent2})`,
                    }}
                  />
                  {t.name}
                </div>
              ))}
            </div>

            {/* Main Window Area */}
            <div style={{ display: "flex", flexDirection: "column" }}>
              {/* Top Bar where our live Mod button spawns! */}
              <div
                style={{
                  height: 62,
                  padding: "0 24px",
                  background: activeTheme.panel,
                  borderBottom: `1px solid ${activeTheme.border}`,
                  display: "flex",
                  alignItems: "center",
                  gap: 12,
                }}
              >
                {["weather-app", "Files", "Terminal", "Run"].map((c) => (
                  <div
                    key={c}
                    style={{
                      padding: "6px 14px",
                      borderRadius: 9,
                      background: activeTheme.panel2,
                      border: `1px solid ${activeTheme.border}`,
                      color: activeTheme.text,
                      fontSize: 14,
                    }}
                  >
                    {c}
                  </div>
                ))}

                {/* LIVE MOD BUTTON THAT SPAWNS ON f=378 */}
                {modApplied && (
                  <div
                    style={{
                      padding: "7px 16px",
                      borderRadius: 9,
                      background: `linear-gradient(135deg, ${activeTheme.brand[0]}, ${activeTheme.brand[1]})`,
                      color: "#fff",
                      fontSize: 14,
                      fontWeight: 750,
                      boxShadow: `0 0 24px ${activeTheme.accent}88`,
                      transform: `scale(${interpolate(modBtnPop, [0, 1], [0.4, 1])})`,
                      display: "flex",
                      alignItems: "center",
                      gap: 7,
                    }}
                  >
                    ⑂ Fork chat
                    <span
                      style={{
                        fontSize: 11,
                        padding: "1px 6px",
                        borderRadius: 999,
                        background: "rgba(255,255,255,0.22)",
                      }}
                    >
                      MOD
                    </span>
                  </div>
                )}

                <div
                  style={{
                    marginLeft: "auto",
                    padding: "5px 14px",
                    borderRadius: 999,
                    background: `${activeTheme.accent}22`,
                    color: activeTheme.accent,
                    fontSize: 14,
                    fontWeight: 700,
                  }}
                >
                  Theme: {activeTheme.name}
                </div>
              </div>

              {/* Customize / Mod Chat Content */}
              <div
                style={{
                  flex: 1,
                  padding: "36px 48px",
                  display: "flex",
                  flexDirection: "column",
                  justifyContent: "center",
                  gap: 24,
                }}
              >
                <div
                  style={{
                    alignSelf: "flex-end",
                    padding: "16px 24px",
                    borderRadius: 18,
                    background: activeTheme.panel2,
                    border: `1px solid ${activeTheme.border}`,
                    color: activeTheme.text,
                    fontSize: 22,
                    fontWeight: 600,
                  }}
                >
                  “Add a Fork chat button to the top bar, and give me a custom AI theme.”
                </div>

                <div
                  style={{
                    padding: 28,
                    borderRadius: 20,
                    background: activeTheme.panel,
                    border: `1px solid ${activeTheme.accent}55`,
                    display: "flex",
                    flexDirection: "column",
                    gap: 14,
                  }}
                >
                  <div style={{ fontSize: 14, fontWeight: 750, color: activeTheme.accent }}>
                    ✦ SETTINGS → CUSTOMIZE (GIT-BACKED MODS)
                  </div>
                  <div
                    style={{
                      fontFamily: FONT_MONO,
                      fontSize: 18,
                      color: activeTheme.text,
                      background: activeTheme.code,
                      padding: "16px 20px",
                      borderRadius: 14,
                      border: `1px solid ${activeTheme.border}`,
                    }}
                  >
                    CodohMods.addButton(&quot;top&quot;, &#123; label: &quot;Fork chat&quot;, run: () =&gt; fork() &#125;);
                  </div>
                  <div style={{ fontSize: 18, color: activeTheme.muted }}>
                    {modApplied
                      ? "✓ Mod reloaded live in Codoh — safe, sandboxed, and undoable in Git."
                      : "Writing mods/fork-top-button/mod.js…"}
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
