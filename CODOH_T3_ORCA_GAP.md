# Codoh vs. T3 Code & Orca — Feature Gap Analysis & Roadmap

> Benchmark of **Codoh (`v0.27.0`)** against **T3 Code (`pingdotgg/t3code`)** and **Orca (`stablyai/orca`)**, focusing on high-value capabilities missing or only partially present in Codoh, plus implementation plans designed to keep Codoh's startup speed, low memory footprint, and zero-bloat bundle size intact.

---

## Feature Gap Comparison Table

| Priority | Feature | T3 Code | Orca | Status in Codoh (`v0.27.0`) | Why It Matters |
| :--- | :--- | :---: | :---: | :--- | :--- |
| **High** | **PR / MR Creation & CI Checks Integration** | Yes (1-click PR, custom templates, strip `Co-Authored-By`) | Yes (GitHub/GitLab/Bitbucket PRs + GitHub Actions checks per worktree) | **Missing.** `gitops.py` handles local git, AI commit messages, push/pull, branches, and stashes, but has no PR/MR creation, review status, or CI check tracking. | Closes the last mile of every coding task without leaving Codoh for the browser or `gh` CLI. |
| **High** | **Embedded Browser "Design Mode" (Visual Element Picker)** | No | Yes (click any UI element → captures HTML, computed CSS, selector & cropped screenshot into chat) | **Partial.** `codoh.js` has `openWebPreview` (a plain `<iframe>` for localhost dev servers), with no DOM inspector or click-to-prompt element capture. | Huge UX win for frontend debugging—pointing at a broken element instead of describing CSS/components in text. |
| **High** | **Real Interactive PTY Terminal & Chat ↔ Terminal Toggle** | Yes (live interactive terminal + remote port forwarding) | Yes (WebGL/Ghostty-class PTY + flip any session between Chat UI and raw CLI terminal) | **Partial.** `terminal.py` runs `powershell.exe -NonInteractive -Command` and strips ANSI—cannot run interactive TUIs (`vim`, `git rebase -i`, interactive CLIs) or drop into a chat's raw agent CLI. | Removes the need to open an external terminal for interactive tools or raw CLI controls. |
| **High** | **Inline Diff Review Annotator & Inline Code Editing** | Partial (inline file editing from chat links) | Yes (PR-style line comments on diffs sent as one batch to agent + inline edits) | **Partial.** `codoh.js` supports read-only diffs, hunk staging, and quoting selected file lines ("Add to message"), but no line-anchored multi-comment diff review batching or inline code editing. | Makes reviewing large agent diffs dramatically faster than pasting line ranges or opening an external editor for quick fixes. |
| **High** | **MCP Manager UI & Exposing App as an MCP Server** | Yes (on-demand MCP server UI + `/mcp` endpoint so external agents can drive threads) | Yes (MCP/skills registry + exposes Orca as an MCP server for Claude Desktop/Cursor) | **Missing.** No UI to configure/toggle MCP servers across agents, and no `/mcp` server endpoint (only the local Abdoh IPC bridge). | Lets users manage tools once across all agents, and lets external tools/orchestrators drive Codoh programmatically. |
| **High** | **Issue Tracker Integration (Linear, Jira, GitHub Issues → 1-Click Worktree)** | Partial (source control & issues conventions) | Yes (browse Linear/Jira/GitHub tickets and launch an isolated worktree per ticket) | **Missing.** No Linear, Jira, or GitHub Issues connector. | Turns a ticket board directly into parallel agent runs with zero manual copy-pasting of context. |
| **High** | **Worktree Bootstrap Hooks & Shareable Project Config (`codoh.json` / `t3.json`)** | Yes (`t3.json` for repo setup scripts, dev tasks, icons, team defaults) | Yes (per-worktree setup hooks + optional container/pod isolation) | **Partial.** `copies.py` copies `CLAUDE.md`/`AGENTS.md` and flags missing `.env`, and `project_runs.py` stores custom runs locally—no repo-checked-in config or automatic post-worktree setup scripts (e.g. `pnpm install`). | Worktrees are dramatically more usable when dependencies and env setup run automatically on creation. |
| **Medium** | **Isolated Worktree Fan-Out ("Race" Multiple Models on One Task)** | Partial (manual parallel worktree threads) | Yes (1-click fan-out prompt to N agents in separate worktrees → compare & merge winner) | **Partial.** `steps.py` supports broadcast parallel steps, but parallel workers share one folder instead of spawning isolated worktrees per competing implementation. | Prevents file collisions when comparing multiple models' code implementations side-by-side. |
| **Medium** | **Autonomous Multi-Agent Orchestration & Cross-Agent Delegation** | Yes (Orchestrator V2: cross-agent subtask delegation + `/goal` persistence loops) | Yes (Orchestrator V3: nested workers up to depth 4, task DAG dependencies, decision gates) | **Partial.** `steps.py` runs user-defined sequential/parallel/discussion pipelines, and `digests.py` shares summaries—no autonomous coordinator spawning child worktrees across providers or native `/goal` loop. | Unlocks long-running, self-coordinating tasks where e.g. Claude delegates sub-tasks to Codex automatically. |
| **Medium** | **Broader Agent Ecosystem & Custom ACP/CLI Registry** | Yes (Claude, Codex, Antigravity, OpenCode, Copilot, Cursor, Grok Build, Pi, custom ACP) | Yes (25+ CLI harnesses + custom ACP/CLI registry) | **Partial.** Fixed to 4 backends (`Claude`, `Codex`, `Antigravity`, `OpenCode` + OpenRouter). `acp.py` exists internally, but users can't register custom ACP/CLI agents or use Copilot/Cursor/Grok/Gemini CLI. | Future-proofs Codoh as new coding CLIs launch without waiting for a new Codoh release. |
| **Medium** | **Multi-Repo Workspaces** | Yes (group multiple repos in one project) | Yes (multi-repo workspace support) | **Missing.** Projects are single-folder; `copies.py` blocks worktrees if submodules or nested repos exist. | Essential for teams working across separate frontend/backend/shared repositories in one feature. |
| **Medium** | **Headless Server Mode (`codoh serve`) / SSH Remote Worktrees & Cross-Platform** | Yes (`npx t3`, `t3 service install`, SSH, macOS/Win/Linux) | Yes (`orca serve`, SSH remote worktrees, self-updating Linux daemon, macOS/Win/Linux) | **Partial.** `machines.py` links Windows Codoh desktops over Tailscale, but there is no headless server mode, no direct SSH worktree execution, and no macOS/Linux desktop app. | Lets developers run heavy agent fleets on a Linux VPS or remote machine over SSH without a full GUI. |
| **Medium** | **Masked Secrets Injection (`/secret`)** | Yes (`/secret` attach menu to inject env/secrets without leaking into chat history) | No | **Missing.** Secrets are kept in `.env` and excluded from git commits/parcels, but there is no `/secret` masked prompt/session injection mechanism. | Prevents accidentally pasting tokens/keys into chat logs or model transcripts. |
| **Medium** | **Zero-Config Tunnel Relay & Enhanced Mobile Companion** | Yes (T3 Connect tunnel + native iOS/Android apps with Live Activities & port forwarding) | Yes (E2E mobile pairing + native iOS/Android apps) | **Partial.** `phone/server.py` provides a strong Phone PWA with Web Push, diffs, git, files, and terminal, but requires Tailscale for remote access and lacks port-forward links / interactive PTY terminal on phone. | Lower friction for non-Tailscale users and richer remote debugging from mobile. |
| **Low / Team** | **Chat Bot Integrations & External Triggers (Slack / Discord / Telegram)** | No | Yes (built-in bots + external webhook triggers) | **Missing in Codoh** (Abdoh has WhatsApp/Telegram separately, not native Codoh team-chat bots or webhooks). | Lets teams kick off or approve coding tasks directly from Slack/Discord/Telegram or CI webhooks. |
| **Low / Team** | **Git Attribution & Enterprise Policy Controls** | Yes (auto-strip `Co-Authored-By`, `policy.json` / GPO / registry lockouts) | No | **Missing.** | Matters for corporate/team rollouts and strict repository commit hygiene. |

---

## Where Codoh Already Matches (or Leads)

- **Already matched:** Isolated Git worktrees per chat (`copies.py`), per-turn Git-ref checkpoints & rewind (`checkpoints.py`), hunk-level staging & commit graph (`gitops.py`, `gitgraph.py`), thread forking & in-flight steer/queue/side-questions, multi-machine load-balanced spreading (`spread.py`), cloud runs (`cloud.py`), and remote Phone PWA (`phone/`).
- **Unique Codoh advantages:** Hands-free voice calls backed by a forked session of the live agent (`call_agent.py`), AI-tidied dictation (`tidy.py`), inline "Reply here" sub-boxes (`boxes.py`), user-prompted UI mods & live custom themes (`mods.py`, `custom_themes.py`), and a cross-provider token/plan Spending dashboard (`spending.py`).

---

## Implementation Plan (3 Stacked PRs — Zero Heavy Dependencies)

All implementations follow Codoh's strict efficiency and bundle-size principles:
- **Zero new pip dependencies** — built entirely on Python stdlib + existing packages (`cryptography`, `PyYAML`).
- **Zero heavy JS vendor bundles** — lean vanilla JS matching Codoh's zero-build frontend architecture.
- **Lazy initialization** — proxies, ConPTY sessions, MCP endpoints, tunnels, and bot pollers consume zero CPU/RAM until explicitly used.
- **Strict 3-package boundaries** — verified by `tests/test_package_boundaries.py`.

### PR 1 — High Priority (`feat/codoh-high-priority`)
1. **PR / MR Creation & CI Checks** (`codoh/engine/prs.py`) — GitHub/GitLab/Bitbucket remote detection, `gh` CLI integration, AI PR drafting, PR templates, live CI check badges in Changes pane.
2. **Embedded Browser Design Mode** (`codoh/engine/preview_proxy.py`) — On-demand localhost reverse proxy injecting a <2 KB visual element inspector into Preview web tabs; click any element to capture selector, HTML, computed CSS, and bounds straight into chat.
3. **Interactive PTY Terminal & Chat ↔ CLI Toggle** (`codoh/engine/pty_term.py`) — Pure-Python Win32 ConPTY (`ctypes`) / POSIX `pty` with ANSI color rendering, live stdin/Ctrl+C, and one-click "Open raw CLI" for the active chat's agent session.
4. **Inline Diff Review Annotator & Inline Code Editing** (`codoh/engine/reviews.py`, `workspace.write_file`) — PR-style line comments on diffs batched into a single agent review prompt + inline edit/save in Preview.
5. **MCP Manager UI & Codoh `/mcp` Server Endpoint** (`codoh/engine/mcp.py`) — Unified MCP server manager across Claude Code, Codex, OpenCode, and Antigravity + JSON-RPC 2.0 MCP server endpoint (`/mcp` & `codoh mcp-stdio`).
6. **Issue Tracker Integration** (`codoh/engine/issues.py`) — GitHub Issues, Linear (GraphQL), and Jira (REST) browser with 1-click "Start in Worktree".
7. **Worktree Bootstrap Hooks & Shareable Project Config** (`codoh/engine/project_config.py`) — Repo-checked-in `codoh.json` / `.codoh/project.json` (plus `t3.json` compatibility) for automatic post-worktree setup hooks, shared Run buttons, and git/PR conventions.

### PR 2 — Medium Priority (`feat/codoh-medium-priority`)
1. **Isolated Worktree Fan-Out ("Race" Models)** (`codoh/engine/fanout.py`) — Run one prompt across N models in separate worktrees, compare diffs side-by-side, and merge the winner in one click.
2. **Autonomous Orchestration, Cross-Agent Delegation & `/goal` Loops** (`codoh/engine/goals.py`, `codoh/engine/delegation.py`) — Persistent `/goal` verification loops and coordinator-to-worker cross-provider delegation with parent/child DAG tracking.
3. **Broader Agent Ecosystem & Custom ACP/CLI Registry** (`abdoh_core/ai/agents/custom.py`) — Built-in presets (Copilot CLI, Cursor Agent, Gemini CLI, Grok, Pi, Kimi, Mistral Vibe) + user-registered custom ACP/CLI agents.
4. **Multi-Repo Workspaces** (`codoh/engine/workspaces.py`) — Group multiple Git repos into one coordinated workspace with unified status and multi-repo worktree creation.
5. **Headless Server Mode (`codoh serve`) & SSH Remote Worktrees** (`codoh/headless.py`, `codoh/engine/ssh_remote.py`) — Zero-GUI headless daemon for VPS/remote hosts + SSH worktree management using system `ssh`.
6. **Masked Secrets Injection (`/secret`)** (`codoh/engine/secrets.py`) — Encrypted local secret vault (`AES-GCM`/`Fernet`) + `{{secret:NAME}}` masked composer injection with automatic output redaction.
7. **Zero-Config Tunnel Relay & Enhanced Mobile Companion** (`codoh/phone/tunnel.py`, `codoh/phone/web/`) — Optional `cloudflared` quick-tunnel alongside Tailscale + mobile port-forward preview links & interactive PTY controls.

### PR 3 — Low / Team Priority (`feat/codoh-low-priority`)
1. **Chat Bot Integrations & External Webhook Triggers** (`codoh/engine/bots.py`) — Slack, Discord, and Telegram webhook/bot adapters + HMAC-signed `/hooks/trigger` endpoint.
2. **Git Attribution & Enterprise Policy Controls** (`codoh/engine/policy.py`) — Automatic `Co-Authored-By` trailer stripping, Conventional Commit enforcement, and managed `policy.json` / Windows Registry enterprise lockouts.
