# Codoh Launch Video

A 60-second, 1920×1080 launch film for **Codoh** built programmatically with [Remotion](https://www.remotion.dev/), guided by the shared sound wave motif (`~`) that connects Abdoh and Codoh, and locked to a custom procedural 120 BPM electronic soundtrack and UI SFX.

## Outputs

- `out/codoh-launch.mp4` — Ready-to-post 1080p 30 fps H.264 MP4 (LinkedIn, X, YouTube) with 256 kbps AAC stereo audio (`npm run render:60` exports 60 fps)
- `out/codoh-poster.png` — 1920×1080 video thumbnail / cover image

## Storyboard (60.0s · 30 bars @ 120 BPM)

1. **The Split (`0:00–0:08`)** — Abdoh's teal `A ~` releases its wave, which stretches across the frame and splits into Codoh's sculpted `{ ~ }`.
2. **All Your Coding Agents (`0:08–0:16`)** — The wave fans into Claude Code, Codex, Antigravity, and OpenCode, then converges into Codoh's window switching models mid-chat without losing context.
3. **Multi-Agent Orchestration (`0:16–0:26`)** — Opus and GPT debate a design across the wave until `AGREED`, then hand off to Sonnet to implement (`182 ms → 21 ms`) with the live Agent Map.
4. **Talk While It Works + Voice Call (`0:26–0:34`)** — Auto-triage (`Add to task`, `Ask on the side`, `Send after`) flows into hands-free Voice Call and local Parakeet v3 dictation.
5. **Cloud Tasks + Private Phone App (`0:34–0:44`)** — Flip `Here → Cloud` to keep shipping with your laptop closed, then approve commands and `Commit & Push` from the Tailscale phone app.
6. **Git, Terminal, AI Themes & Mods (`0:44–0:52`)** — Multi-lane Git Graph, AI commit messages, terminal, checkpoints, live theme wave sweep, and self-customizing Mods.
7. **Better Together & Finale (`0:52–1:00`)** — Abdoh and Codoh linked by the shared wave, resolving back into `{ ~ }` with the download CTA.

## Commands

```bash
cd launch-video
npm install

# Regenerate the 120 BPM soundtrack & SFX (requires ffmpeg)
npm run audio

# Open interactive Remotion Studio preview
npm run studio

# Render 16 QA keyframe stills + poster thumbnail
npm run stills

# Render final 1080p60 MP4
npm run render
```
