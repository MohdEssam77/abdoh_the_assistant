/* Offline browser demo bridge for standalone Codoh.
   Only attaches when window.pywebview is absent so src/codoh/ui/web/index.html can be previewed
   and visually verified in any browser without pywebview. */
"use strict";

(() => {
  if (window.pywebview && window.pywebview.api) return;

  const demoFolder = "C:\\Projects\\codoh-demo";
  const demoChatId = "demo-chat-1";
  let rev = 2;
  const settings = {
    theme: "system",
    ai_order: ["code", "chatgpt", "gemini", "api", "openrouter", "gemini_key"],
    fallback: true,
    orchestrator_account: "",
    orchestrator_model: "",
    steps_at_once: false,
    default_mode: "ask",
    default_effort: "",
    voice_notify: true,
    tts_engine: "piper",
    piper_voice_en: "en_US-lessac-medium",
    mic_device: "",
    phone: false,
    phone_port: 47821,
    phone_https_port: 8443,
    phone_terminal: false,
    abdoh_bridge: true,
    check_updates: true,
    has_api_key: false,
    has_openrouter_key: false,
    has_gemini_key: false,
    has_munsit_key: false,
    autostart: false,
    app_dir: "~/.codoh",
    version: "0.22.0-demo",
  };

  const chats = [
    {
      id: demoChatId,
      title: "Standalone Codoh Demo",
      folder: demoFolder,
      account: "code",
      model: "claude-sonnet-4-6",
      mode: "ask",
      effort: "medium",
      running: false,
      waiting: false,
      updated: Math.floor(Date.now() / 1000),
    },
  ];

  const items = [
    {
      id: "m1",
      rev: 1,
      kind: "user",
      text: "Summarize how this project is organized.",
    },
    {
      id: "m2",
      rev: 2,
      kind: "assistant",
      by: { agent: "claude", account: "code", model: "claude-sonnet-4-6" },
      text: "This is Codoh running in **offline browser demo mode**.\n\n- `src/abdoh_core/` holds shared infrastructure.\n- `src/codoh/` is the standalone coding workbench.\n- Open **Settings** in the top bar to inspect AI accounts, Voice & Dictation, Phone App, and Abdoh Link.",
    },
  ];

  const models = [
    { id: "claude-sonnet-4-6", name: "Sonnet 4.6", account: "code", agent: "claude", ready: true },
    { id: "claude-opus-4-6", name: "Opus 4.6", account: "code", agent: "claude", ready: true },
    { id: "gpt-5.3-codex", name: "GPT-5.3 Codex", account: "chatgpt", agent: "codex", ready: true },
  ];

  const phoneState = {
    available: true,
    enabled: false,
    running: false,
    port: 47821,
    https_port: 8443,
    phone_terminal: false,
    phones: [],
    tailscale: { installed: true, signed_in: true, shared: false, address: "https://laptop.tailnet.ts.net:8443" },
  };

  let dictating = false;

  const api = {
    async snapshot() {
      return { status: "idle", voice_notify: settings.voice_notify, theme: settings.theme, update: { state: "idle" }, download: { state: "idle" } };
    },
    async poll() { return []; },
    async page_shown() {},
    async window_focused() {},
    async app_info() {
      return { app: "Codoh", version: settings.version, app_dir: settings.app_dir, theme: settings.theme, autostart: settings.autostart, frozen: false };
    },
    async codoh_state() {
      return {
        folders: [{ path: demoFolder, name: "codoh-demo", exists: true, git: true, branch: "main" }],
        chats,
        accounts: {
          code: { ready: true, label: "Claude Code" },
          chatgpt: { ready: true, setup: "ready", label: "ChatGPT" },
          gemini: { ready: false, setup: "missing", label: "Gemini" },
          openrouter: { ready: false, label: "OpenRouter" },
        },
        steps_at_once: settings.steps_at_once,
      };
    },
    async codoh_models() { return { ok: true, models }; },
    async codoh_open_folder(path) {
      return { ok: true, folder: { path: path || demoFolder, name: "codoh-demo", exists: true, git: true, branch: "main" } };
    },
    async codoh_open_folder_dialog() { return api.codoh_open_folder(demoFolder); },
    async codoh_folder(path) { return { ok: true, path, exists: true, git: true, branch: "main" }; },
    async codoh_forget_folder() { return { ok: true }; },
    async codoh_remove_project() { return { ok: true }; },
    async codoh_new_chat(folder, account = "code", model = "claude-sonnet-4-6", mode = "ask") {
      const id = `demo-chat-${chats.length + 1}`;
      const chat = { id, title: "New chat", folder: folder || demoFolder, account, model, mode, effort: "", running: false, waiting: false, updated: Math.floor(Date.now() / 1000) };
      chats.unshift(chat);
      return { ok: true, chat };
    },
    async codoh_chat(chatId, since = 0) {
      const chat = chats.find((c) => c.id === chatId) || chats[0];
      return { ok: true, chat, rev, items: since ? items.filter((i) => i.rev > since) : items, queue: [], running: false, status: "" };
    },
    async codoh_send(_chatId, text) {
      rev += 1;
      items.push({ id: `u-${rev}`, rev, kind: "user", text: String(text || "") });
      rev += 1;
      items.push({ id: `a-${rev}`, rev, kind: "assistant", by: { agent: "claude", account: "code", model: "claude-sonnet-4-6" }, text: `Demo reply to: "${String(text || "")}"` });
      return { ok: true };
    },
    async codoh_reroute() { return { ok: true }; },
    async codoh_side_to_agent() { return { ok: true }; },
    async codoh_queue_edit() { return { ok: true }; },
    async codoh_queue_hold() { return { ok: true }; },
    async codoh_queue_move() { return { ok: true }; },
    async codoh_queue_send_now() { return { ok: true }; },
    async codoh_queue_resume() { return { ok: true }; },
    async codoh_queue_remove() { return { ok: true }; },
    async codoh_queue_clear() { return { ok: true }; },
    async codoh_pick_files() { return { ok: false, cancelled: true }; },
    async codoh_attach_project_file() { return { ok: true }; },
    async codoh_attachment_view() { return { ok: false, error: "Demo mode" }; },
    async codoh_attachment_open() { return { ok: true }; },
    async codoh_attach_data() { return { ok: true }; },
    async codoh_dictate_start() { dictating = true; return { ok: true }; },
    async codoh_dictate_text() { return { ok: dictating, text: dictating ? "Demo dictation text" : "" }; },
    async codoh_dictate_stop(cancel = false) { dictating = false; return { ok: true, text: cancel ? "" : "Demo dictation text" }; },
    async codoh_stop() { return { ok: true }; },
    async codoh_steps_edit() { return { ok: true }; },
    async codoh_steps_action() { return { ok: true }; },
    async codoh_steps_at_once(on) { settings.steps_at_once = Boolean(on); return { ok: true, settings }; },
    async codoh_answer() { return { ok: true }; },
    async codoh_configure(chatId, changes) {
      const chat = chats.find((c) => c.id === chatId);
      if (chat && changes) Object.assign(chat, changes);
      return { ok: true, chat };
    },
    async codoh_set_model(chatId, account, model) { return api.codoh_configure(chatId, { account, model }); },
    async codoh_set_mode(chatId, mode) { return api.codoh_configure(chatId, { mode }); },
    async codoh_set_effort(chatId, effort) { return api.codoh_configure(chatId, { effort }); },
    async codoh_rename(chatId, title) {
      const chat = chats.find((c) => c.id === chatId);
      if (chat) chat.title = String(title || chat.title);
      return { ok: true };
    },
    async codoh_name_with_ai() { return { ok: true, title: "Demo Project Overview" }; },
    async codoh_delete(chatId) {
      const idx = chats.findIndex((c) => c.id === chatId);
      if (idx >= 0) chats.splice(idx, 1);
      return { ok: true };
    },
    async codoh_changes() { return { ok: true, git: true, branch: "main", repos: [], files: [] }; },
    async codoh_diff() { return { ok: true, diff: "" }; },
    async codoh_tree() { return { ok: true, entries: [{ name: "README.md", path: "README.md", dir: false }] }; },
    async codoh_read_doc() { return { ok: true, kind: "markdown", text: "# Codoh Demo\nOffline preview." }; },
    async codoh_read_image() { return { ok: false, error: "No image in demo" }; },
    async codoh_git() { return { ok: true, git: true, branch: "main", staged: [], unstaged: [], untracked: [], commits: [] }; },
    async codoh_paths() { return { ok: true, paths: ["README.md"] }; },
    async codoh_find_files() { return { ok: true, files: ["README.md"] }; },
    async codoh_read_file() { return { ok: true, path: "README.md", text: "# Codoh Demo\n", total: 1 }; },
    async codoh_term_list() { return { ok: true, tabs: [], active: "" }; },
    async codoh_term_new() { return { ok: true, tab: { id: "t1", name: "PowerShell" } }; },
    async codoh_term_close() { return { ok: true }; },
    async codoh_term_run() { return { ok: true }; },
    async codoh_term_poll() { return { ok: true, lines: [], seq: 0, running: false, cwd: demoFolder }; },
    async codoh_term_stop() { return { ok: true }; },
    async codoh_term_clear() { return { ok: true }; },
    async codoh_reveal() { return true; },
    async codoh_open_editor() { return { ok: true }; },
    async ai_accounts_state() {
      return {
        accounts: {
          code: { installed: true, signed_in: true, plan: "Max", ready: true },
          chatgpt: { state: "ready", email: "demo@example.com", ready: true },
          gemini: { state: "missing", ready: false },
          api: { has_key: settings.has_api_key, ready: settings.has_api_key },
          openrouter: { has_key: settings.has_openrouter_key, ready: settings.has_openrouter_key },
          gemini_key: { has_key: settings.has_gemini_key, ready: settings.has_gemini_key },
        },
        ai_order: settings.ai_order,
        fallback: settings.fallback,
        orchestrator_account: settings.orchestrator_account,
        orchestrator_model: settings.orchestrator_model,
        steps_at_once: settings.steps_at_once,
        openrouter_credit: null,
      };
    },
    async claude_install() { return { ok: true }; },
    async claude_sign_in() { return { ok: true }; },
    async claude_sign_out() { return { ok: true }; },
    async codex_status() { return { state: "ready" }; },
    async codex_setup() { return { state: "ready" }; },
    async codex_sign_in() { return { state: "ready" }; },
    async codex_cancel() { return { state: "missing" }; },
    async codex_sign_out() { return { state: "signed_out" }; },
    async gemini_status() { return { state: "missing" }; },
    async gemini_setup() { return { state: "missing" }; },
    async gemini_sign_in() { return { state: "missing" }; },
    async gemini_cancel() { return { state: "missing" }; },
    async gemini_sign_out() { return { state: "signed_out" }; },
    async save_openrouter_key(k) { settings.has_openrouter_key = Boolean((k || "").trim()); return { ok: true, has_key: settings.has_openrouter_key }; },
    async save_anthropic_key(k) { settings.has_api_key = Boolean((k || "").trim()); return { ok: true, has_key: settings.has_api_key }; },
    async save_gemini_key(k) { settings.has_gemini_key = Boolean((k || "").trim()); return { ok: true, has_key: settings.has_gemini_key }; },
    async save_munsit_key(k) { settings.has_munsit_key = Boolean((k || "").trim()); return { ok: true, has_key: settings.has_munsit_key }; },
    async set_orchestrator(account, model) { settings.orchestrator_account = account || ""; settings.orchestrator_model = model || ""; return { ok: true, settings }; },
    async get_settings() { return { ...settings }; },
    async save_settings(patch) { Object.assign(settings, patch || {}); return { ok: true, settings: { ...settings } }; },
    async set_voice_notify(on) { settings.voice_notify = Boolean(on); return { ok: true, settings: { ...settings } }; },
    async microphones() { return [{ name: "Demo Microphone", default: true }]; },
    async voice_models_status() {
      return {
        piper_voice: settings.piper_voice_en,
        piper_ready: true,
        piper_source: "shared",
        piper_shared: true,
        piper_voices: [{ id: "en_US-lessac-medium", ready: true, source: "shared", shared: true }],
        stt_ready: true,
        stt_source: "shared",
        stt_shared: true,
        stt_active_id: "parakeet-v3",
        stt_default_download_id: "parakeet-v2",
        stt_models: [
          { id: "parakeet-v3", name: "Parakeet v3", size_mb: 0, ready: true, downloadable: false, source: "shared", shared: true },
          { id: "parakeet-v2", name: "Parakeet v2", size_mb: 630, ready: false, downloadable: true, source: "", shared: false },
          { id: "whisper-small", name: "Whisper small", size_mb: 490, ready: false, downloadable: true, source: "", shared: false },
        ],
        download: { state: "idle", kind: "", model: "", percent: 0, error: "" },
      };
    },
    async download_voice_model(kind, model_id) {
      return { ok: true, download: { state: "ready", kind, model: model_id || "", percent: 100, error: "" } };
    },
    async test_voice() { return { ok: true }; },
    async phone_state() { return { ...phoneState, tailscale: { ...phoneState.tailscale } }; },
    async phone_toggle(on) { phoneState.enabled = Boolean(on); phoneState.running = Boolean(on); settings.phone = Boolean(on); return { ok: true, phone: await api.phone_state() }; },
    async phone_pair_code() { return { ok: true, code: "482-915", url: phoneState.tailscale.address, qr_svg: "" }; },
    async phone_unpair() { return { ok: true }; },
    async phone_tailscale_share() { phoneState.tailscale.shared = true; return { ok: true, address: phoneState.tailscale.address, phone: await api.phone_state() }; },
    async phone_tailscale_unshare() { phoneState.tailscale.shared = false; return { ok: true, phone: await api.phone_state() }; },
    async abdoh_link_state() { return { enabled: settings.abdoh_bridge, connected: false, running: false, version: "", listening: false, installed: true }; },
    async launch_abdoh() { return { ok: true, launched: true }; },
    async check_update() { return { available: false, current: settings.version }; },
    async install_update() { return { state: "failed", error: "Demo mode" }; },
    async update_status() { return { state: "idle" }; },
    async autostart_set(on) { settings.autostart = Boolean(on); return { ok: true, enabled: settings.autostart }; },
    async restart_app() { return { ok: true }; },
    async quit_app() { return { ok: true }; },
    async hide_window() {},
    async open_link(url) { if (typeof window.open === "function") window.open(url, "_blank", "noopener"); return true; },
  };

  window.pywebview = { api };
  if (typeof CustomEvent === "function" && typeof window.dispatchEvent === "function") {
    setTimeout(() => window.dispatchEvent(new CustomEvent("pywebviewready")), 0);
  }
})();
