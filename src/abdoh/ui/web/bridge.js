/* The bridge to Abdoh: pywebview's js_api inside the app, or (with ?demo in the address) a demo
   with made-up data, so the page can be designed and screenshotted in a normal browser. */
"use strict";

let DEMO_DICTATION = 0;  // the demo's dictation: one more word each time it's asked

const Bridge = (() => {
  const params = new URLSearchParams(location.search);
  // ?demo&chat=demo-1: Codoh opens that chat (for screenshots, scripts/take_screenshots.py)
  if (params.has("demo") && params.get("chat")) {
    try { localStorage.setItem("abdoh.codoh.chat", params.get("chat")); } catch (e) { /* no storage: the list shows */ }
  }

  function demoApi() {
    const queue = [];
    const push = (kind, value) => queue.push([kind, value]);
    let paused = false;
    let demoControl = false;
    const settings = {
      wake_words: ["abdoh", "hey abdoh", "ya abdoh"], wake_word_aliases: ["abdo", "abdul"],
      wake_word_model: "models/hey_abdoh.onnx", wake_word_threshold: 0.5, wake_word_voice_threshold: 0.5, hotkey: "ctrl+alt+space",
      whisper_model: "small", languages: ["en"], speech_engine: "auto", arabic_speech: "whisper", has_munsit_key: false, match_threshold: 85,
      silence_seconds: 0.6, max_record_seconds: 10, follow_up_seconds: 6, lesson_listen_seconds: 120, watch_seconds: 5, watch_minutes: 20, watch_live: true, draw_on_screen: true, ink_color: "cyan", ink_seconds: 15, speech_model: "", memory: true, keep_conversations: true, conversation_days: 7, use_gpu: true, reminders_to_phone: true, calendar_heads_up_minutes: 10, morning_brief: "08:00", morning_brief_spoken: false, confirm_actions: "sound", wake_word_interrupts: true, keep_unclear_clips: false, voice_interrupts: true, voice_interrupt_sensitivity: "medium", duck_others: true, duck_percent: 30, wake_media_action: "pause", wake_call_action: "duck", tts_engine: "piper", piper_voice_en: "en_US-lessac-medium", piper_voice_de: "de_DE-thorsten-medium", piper_voice_ar: "ar_JO-kareem-medium", tts_rate: 175, tts_voice: "", mic_device: "",
      allow_run: false, allow_power: true, phone_control: false, check_updates: true, theme: "system", codoh_notify: true, setup_done: true, log_file: "~/.abdoh/abdoh.log",
      has_api_key: false,
      claude: {
        backend: "auto", code_path: "", code_model: "", model: "claude-opus-5-5", max_tokens: 4000,
        effort: "low", allow_web: true, allow_files: true, allow_screen: true, allow_control: true, allow_self_edit: true, allow_logs: true,
        actions: ["open_url", "open_app", "play_youtube", "media", "timer", "volume", "brightness", "app_volume", "remind", "note", "mode", "displays", "audio_output", "dark_mode", "lamp", "window"], folders: [], connectors: ["Gmail", "Google Calendar"],
        instructions: "", timeout_seconds: 120, followup_seconds: 60, listen_after_question: true,
        translate_target: "English", voice_reply_max_sentences: 4, chatgpt_model: "", gemini_model: "", gemini_key_model: "gemini-flash-latest", fallback: true,
        order: ["code", "chatgpt", "gemini", "api", "openrouter", "gemini_key"],
      },
    };
    // Work going on in the background (story 187)
    let demoJobs = [{ id: "j1", title: "the SSD analysis", status: "running", step: "Running a command", seconds: 140, phone: "" }];
    // Things Abdoh keeps an eye on (story 191)
    let demoWatching = [{ id: "w1", what: "the RTX 5070 under 500 euros", every: "6 hours", checks: 3, last: "549 euros at Alternate, still too much." }];
    const history = params.get("demo") === "empty" ? [] : [
      "You: What time is it?",
      "Abdoh: It is 9:41 AM.",
      "You: Set a timer for 25 minutes and play some lofi",
      "Abdoh: Timer set for 25 minutes. Playing lofi hip hop radio on YouTube.",
      "You: What's a good name for a grey cat?",
      "Abdoh: How about Smokey, Ash, or Pebble? Pebble is short, sweet and easy to call out.",
    ];
    if (params.has("chart")) history.push(  // ?chart: what the AI shows in the chat (story 188)
      "You: What fills my SSD?",
      "\u0000card 1\u0000## What fills the SSD\n\n```chart\n" + JSON.stringify({ type: "bar", title: "Space used, by folder", labels: ["Docker", "Models", "Temp", "Downloads", "Games"], series: [{ name: "GB", values: [91, 38, 15, 12, 64] }], unit: "GB" }) +
        "\n```\n\n| Folder | Size | Safe to clean? |\n|---|---|---|\n| Docker | 91 GB | Old images, yes |\n| Temp | 15 GB | Yes |\n\nFree space after cleaning: $512 - 220 + 106 = 398$ GB",
      "Abdoh: Docker takes the most, 91 GB. Cleaning old images and Temp frees about 106 GB.",
    );
    if (params.has("mail")) history.push(  // ?mail: an email as it looks (story 189)
      "You: Show me the email from TAP",
      "\u0000mail m1\u0000" + JSON.stringify({ key: "m1", id: "1", from: "TAP Air Portugal <booking@flytap.example>", to: "Mo <mo@example.com>", cc: "",
        date: "Tue, 8 Dec 2026 09:12", subject: "Your booking confirmation: Lisbon, Dec 17", html: true, remote: true, text: "",
        attachments: [{ index: 0, name: "boarding-pass.pdf", type: "application/pdf", size: 184000 }] }),
      "Abdoh: It's in the chat: your flight to Lisbon on December 17, with the boarding pass attached.",
    );
    setTimeout(() => {
      push("claude", params.get("ai") === "chatgpt"  // ?ai=chatgpt: ChatGPT answers
        ? { name: "ChatGPT", label: "ChatGPT", status: "your plan (gpt-5.1)" }
        : { name: "Claude", label: "Claude", status: "Pro subscription (Claude Code)" });
      push("wake", "openWakeWord (hey_abdoh)");
      push("status", "Listening");
      if (params.has("watch")) push("watch", params.get("watch") === "tips"
        ? { goal: "shopping for headphones on Amazon", suggest: true }
        : { goal: "filling in the tax form; tell them when a field is wrong", suggest: false });
    }, 250);
    let commands = [
      { name: "Good morning", triggers: ["good morning"], actions: [
        { type: "say", value: "Good morning! Here's your playlist." },
        { type: "open_url", value: "https://www.youtube.com/watch?v=jfKfPfyJRdk" }] },
      { name: "Open my mail", triggers: ["open my mail", "open email"], actions: [{ type: "open_url", value: "https://mail.google.com" }] },
      { name: "YouTube search", triggers: ["search youtube for {query}"], actions: [{ type: "open_url", value: "https://www.youtube.com/results?search_query={query}" }] },
      { name: "Play on YouTube", triggers: ["play {query} on youtube"], actions: [{ type: "play_youtube", value: "{query}" }] },
      { name: "Open VS Code", triggers: ["open code", "open vs code"], actions: [{ type: "open_app", value: "Visual Studio Code" }] },
      { name: "Focus time", triggers: ["focus time"], actions: [{ type: "timer", value: "25 minutes" }, { type: "play_youtube", value: "lofi hip hop radio" }, { type: "media", value: "volume_down" }] },
    ];
    const templates = [
      { name: "Take a break", description: "A 5-minute break timer.", triggers: ["take a break"], actions: [{ type: "timer", value: "5 minutes" }] },
      { name: "Google search", description: "Searches Google for whatever you say.", triggers: ["google {query}"], actions: [{ type: "open_url", value: "https://www.google.com/search?q={query}" }] },
      { name: "Weather", description: "Shows the weather forecast.", triggers: ["what's the weather"], actions: [{ type: "open_url", value: "https://www.google.com/search?q=weather" }] },
      { name: "Focus time", description: "A 25-minute focus timer with calm music.", triggers: ["focus time"], actions: [{ type: "timer", value: "25 minutes" }] },
    ];
    const MODE_ICONS = ["sparkles", "film", "briefcase", "moon", "target", "presentation", "music", "game", "coffee", "book", "sun", "home"];
    let currentMode = params.get("mode") || "";
    let currentRole = params.get("role") || "";
    let roles = [
      { name: "German teacher", phrases: ["german lesson"], instructions: "You are my German teacher, and I'm a beginner. Speak German slowly and simply, explain new words in English, correct my mistakes kindly, and ask me to repeat new phrases.", speed: "slow", answers: "long", board: true, saved: true },
      { name: "Math teacher", phrases: ["math lesson"], instructions: "You are my patient math teacher. Explain step by step and check that I follow before going on. Put the worked steps on the board.", speed: "normal", answers: "long", board: true, saved: true },
    ];
    const demoBoard = [
      { id: 1, text: "### Solving $x^2 - x - 13 = 0$\n$$x = \\frac{-b \\pm \\sqrt{b^2 - 4ac}}{2a}$$\nHere $a = 1$, $b = -1$ and $c = -13$, so $x = \\frac{1 \\pm \\sqrt{53}}{2}$." },
      { id: 2, text: "Binary search keeps halving the list:\n\n```python\ndef binary_search(items, target):\n    low, high = 0, len(items) - 1\n    while low <= high:\n        mid = (low + high) // 2\n```" },
    ];
    // ?picture: the board also has a picture made by AI (Open, Show in folder)
    const MUG = "data:image/svg+xml;utf8," + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 220"><rect width="320" height="220" fill="#1f2a44"/><path d="M95 60h110v95a30 30 0 0 1-30 30h-50a30 30 0 0 1-30-30z" fill="#f4a259"/><path d="M205 80h18a24 24 0 0 1 0 48h-18" fill="none" stroke="#f4a259" stroke-width="12"/><path d="M125 40c-8-12 8-18 0-30M150 40c-8-12 8-18 0-30M175 40c-8-12 8-18 0-30" fill="none" stroke="#e8eef7" stroke-width="5" stroke-linecap="round"/></svg>');
    const demoPictures = params.has("picture") ? { "draw: a really cool coffee mug": {
      what: "draw: a really cool coffee mug", ok: true, src: MUG, title: "a really cool coffee mug", ai: true,
      credit: "Made by AI (flux 3 image klein), $0.009",
      saved: "C:\\Users\\you\\Pictures\\Abdoh\\2026-12-07 a really cool coffee mug.png" } } : {};
    if (params.has("picture")) demoBoard.push({ id: 3, text: "Here's your mug:\n[picture: draw: a really cool coffee mug]" });
    let memory = [
      { text: "Their name is Mo; they study at Saarland University.", kind: "fact", added: "2026-11-20" },
      { text: "Their sister is called Lina.", kind: "fact", added: "2026-11-21" },
      { text: "They like to study with lo-fi music on Spotify.", kind: "fact", added: "2026-11-22" },
      { text: "WhatsApp: maximize its main window; the first window found is a hidden helper.", kind: "lesson", added: "2026-11-22" },
    ];
    let demoTalks = {
      "2026-11-25": { label: "Today", exchanges: [
        { at: "09:12", you: "Hey Abdoh, what's the weather like in Saarbrücken?", abdoh: "It's 4 degrees and cloudy, with rain after 3 pm." },
        { at: "14:03", you: "What does a proper carbonara look like?", abdoh: "Here's the classic from Rome: no cream, only eggs, pecorino and guanciale.", role: "Chef",
          board: "## Carbonara\nThe classic, from Rome:\n| Ingredient | Why |\n|---|---|\n| Guanciale | The soul of the dish |\n| Pecorino | Salty, sharp |\n[picture: spaghetti carbonara]" },
        { at: "14:05", you: "save the board", abdoh: "The board is saved as a PDF in your Documents, Abdoh, Boards.", role: "Chef", typed: true },
      ] },
      "2026-11-24": { label: "Yesterday", exchanges: [
        { at: "20:41", you: "Show me a DFA for binary numbers divisible by 3", abdoh: "The state is the remainder so far: reading a bit doubles it and adds the bit.", role: "Theoretical CS professor",
          board: "## Divisible by 3\n```dot\ndigraph { rankdir=LR; q0 [shape=doublecircle]; q0 -> q0 [label=0]; q0 -> q1 [label=1]; q1 -> q2 [label=0]; q1 -> q0 [label=1]; q2 -> q1 [label=0]; q2 -> q2 [label=1]; }\n```" },
        { at: "21:10", you: "movie mode", abdoh: "Done.", mode: "Movie" },
      ] },
      "2026-11-21": { label: "Saturday 21 November", exchanges: [
        { at: "11:00", you: "Remind me in 20 minutes to take the pizza out", abdoh: "I'll remind you at 11:20." },
      ] },
    };
    /* Settings → Advanced: the speech models (abdoh/models.py) and a pretend download. */
    const demoModels = [
      { id: "parakeet-v3", name: "Parakeet v3", line: "English, German and 23 more European languages, and the most accurate for its speed. Inside the app. On a graphics card with 4 GB or more it runs there (downloads 2.4 GB once), otherwise on the processor.", size_mb: 0, gpu: true, ready: true },
      { id: "parakeet-v2", name: "Parakeet v2", line: "English only. As accurate as v3 in English, a little better on clear speech, and as fast. Processor only. Downloads 630 MB.", size_mb: 630, gpu: false, ready: false },
      { id: "canary-180m-flash", name: "Canary 180M Flash", line: "English, German, Spanish or French, one language at a time (it must be told which). Small and quick, but makes more mistakes than Parakeet. Processor only. Downloads 215 MB.", size_mb: 215, gpu: false, ready: false },
      { id: "canary-1b-v2", name: "Canary 1B v2", line: "One of Parakeet's 25 languages at a time (it must be told which). About as accurate as Parakeet, but half as fast, and it needs about 1.2 GB of memory. Processor only. Downloads 1 GB.", size_mb: 1030, gpu: false, ready: false },
      { id: "whisper-base", name: "Whisper base", line: "Any language. Small and quick, but makes clearly more mistakes than Parakeet. Processor only. Downloads 150 MB.", size_mb: 150, gpu: false, ready: false },
      { id: "whisper-small", name: "Whisper small", line: "Any language. Good accuracy, slower than Parakeet and less accurate in English and German. Processor only. Downloads 490 MB.", size_mb: 490, gpu: false, ready: false },
      { id: "whisper-medium", name: "Whisper medium", line: "Any language, more accurate than small, but slow without a strong processor (a second or more for each request). Processor only. Downloads 1.5 GB.", size_mb: 1530, gpu: false, ready: false },
      { id: "whisper-large-v3-turbo", name: "Whisper large-v3 turbo", line: "Any language, very accurate. Needs a strong computer: on a laptop processor each request takes 5 seconds or more. Processor only. Downloads 1.6 GB.", size_mb: 1620, gpu: false, ready: false },
      { id: "whisper-large-v3", name: "Whisper large-v3", line: "Any language, the most accurate Whisper and the slowest: 6 seconds or more for each request on a laptop processor, and about 1.7 GB of memory. Processor only. Downloads 3.1 GB.", size_mb: 3090, gpu: false, ready: false },
    ];
    let demoUsing = "parakeet-v3";
    let demoStatus = {};
    let demoTimer = null;
    const demoSwitch = (id) => {
      clearInterval(demoTimer);
      const target = id || "parakeet-v3";
      const model = demoModels.find((m) => m.id === target);
      if (target === demoUsing) { demoStatus = { state: "ready", id: target }; push("speech_model", demoStatus); return; }
      let percent = model.ready ? 100 : 0;
      demoTimer = setInterval(() => {
        percent = Math.min(100, percent + 4);
        if (percent < 100) demoStatus = { state: "downloading", id: target, percent };
        else if (demoStatus.state !== "switching") demoStatus = { state: "switching", id: target };
        else { clearInterval(demoTimer); model.ready = true; demoUsing = target; demoStatus = { state: "ready", id: target }; }
        push("speech_model", demoStatus);
      }, window.DEMO_MODEL_TICK || 400);
    };
    const talkList = () => Object.entries(demoTalks).map(([date, d]) => ({ date, label: d.label, count: d.exchanges.length }));
    const memoryChanged = (result) => {
      if (result.ok) push("memory", null);
      return result;
    };
    const roleSuggestions = [
      { name: "German teacher", description: "Teaches you German slowly, in German, and corrects you kindly.", phrases: ["german lesson"], instructions: "You are my German teacher.", speed: "slow", answers: "long", board: true },
      { name: "Programming teacher", description: "Explains ideas simply, and shows the code on the board.", phrases: ["coding lesson"], instructions: "You are my programming teacher.", speed: "normal", answers: "long", board: true },
    ];
    let voiceActive = false;
    let demoOpenRouter = params.get("openrouter") === "1";  // ?openrouter=1: a key is saved
    let demoChatGPT = params.has("chatgpt"); // ?chatgpt: already connected
    // Codex, for Codoh's chats on the ChatGPT plan (?codex=missing, signed_out or failed;
    // set up already otherwise, and not yet in ?demo=empty)
    const demoCodex = { state: params.get("codex") || (params.get("demo") === "empty" ? "missing" : "ready"), progress: 0, timer: 0 };
    const codexWhy = () => ({
      missing: "Set up Codex for your ChatGPT plan: Settings → AI → ChatGPT plan → Coding in Codoh.", checking: "Checking Codex…",
      downloading: `Downloading Codex… ${Math.round(demoCodex.progress * 100)}%`,
      signed_out: "Sign Codex in to your ChatGPT plan: Settings → AI → ChatGPT plan → Coding in Codoh.",
      signing_in: "Finish signing in to ChatGPT in your browser…", failed: "Couldn't find Codex's download (no internet?).",
    }[demoCodex.state] || "");
    const codexStatus = () => {
      const s = demoCodex.state;
      return { state: s, progress: demoCodex.progress, error: s === "failed" ? codexWhy() : "", url: s === "signing_in" ? "https://auth.openai.com/oauth/authorize" : "",
        plan: s === "ready" ? "plus" : "", email: s === "ready" ? "you@example.com" : "", version: s === "missing" || s === "failed" ? "" : "0.174.0" };
    };
    const codexAccount = () => ({ ready: demoCodex.state === "ready", plan: demoCodex.state === "ready" ? "Plus" : "", why: codexWhy(), setup: demoCodex.state });
    const codexSignIn = () => {
      demoCodex.state = "signing_in";
      clearTimeout(demoCodex.timer);
      demoCodex.timer = setTimeout(() => { demoCodex.state = "ready"; }, 2500);
    };
    const codexSetup = () => {
      if (["downloading", "signing_in", "ready"].includes(demoCodex.state)) return;
      if (demoCodex.state === "signed_out") { codexSignIn(); return; }
      demoCodex.state = "downloading";
      demoCodex.progress = 0;
      const step = () => {
        demoCodex.progress = Math.min(1, demoCodex.progress + 0.08);
        if (demoCodex.progress < 1) demoCodex.timer = setTimeout(step, 250);
        else codexSignIn();
      };
      demoCodex.timer = setTimeout(step, 250);
    };
    const codexApi = {
      codex_status: async () => codexStatus(),
      codex_setup: async () => { codexSetup(); return codexStatus(); },
      codex_sign_in: async () => { codexSignIn(); return codexStatus(); },
      codex_cancel: async () => { clearTimeout(demoCodex.timer); demoCodex.state = "signed_out"; return codexStatus(); },
      codex_sign_out: async () => { demoCodex.state = "signed_out"; return codexStatus(); },
    };
    // Antigravity, for the Gemini plan (?gemini=ready, signed_out or failed; not installed otherwise)
    // and a Gemini API key (?geminikey=1)
    const demoGemini = { state: params.get("gemini") || "missing", timer: 0, note: "" };
    let demoGeminiKey = params.get("geminikey") === "1";
    const geminiWhy = () => ({
      missing: "Set up Antigravity for your Gemini plan: Settings → AI → Gemini plan.", checking: "Checking Antigravity…",
      installing: "Installing Antigravity…", signed_out: "Sign Antigravity in to your Google account: Settings → AI → Gemini plan.",
      signing_in: "Finish signing in to Google in your browser…", failed: "Antigravity's installer didn't finish. Try again, or install it yourself.",
    }[demoGemini.state] || "");
    const geminiStatus = () => ({ state: demoGemini.state, error: demoGemini.state === "failed" ? geminiWhy() : "",
      version: ["missing", "installing", "failed"].includes(demoGemini.state) ? "" : "1.5.2", note: demoGemini.note });
    const geminiAccount = () => ({ ready: demoGemini.state === "ready", plan: "", why: demoGemini.state === "ready" ? "" : geminiWhy(), setup: demoGemini.state });
    const geminiSignIn = () => {
      demoGemini.state = "signing_in";
      clearTimeout(demoGemini.timer);
      demoGemini.timer = setTimeout(() => { demoGemini.state = "ready"; }, 2500);
    };
    const geminiApi = {
      gemini_status: async () => geminiStatus(),
      gemini_setup: async () => {
        if (demoGemini.state === "signed_out") geminiSignIn();
        else if (!["installing", "signing_in", "ready"].includes(demoGemini.state)) {
          demoGemini.state = "installing";
          demoGemini.timer = setTimeout(geminiSignIn, 2000);
        }
        return geminiStatus();
      },
      gemini_sign_in: async () => { geminiSignIn(); return geminiStatus(); },
      gemini_cancel: async () => { clearTimeout(demoGemini.timer); demoGemini.state = "signed_out"; return geminiStatus(); },
      gemini_sign_out: async () => ({ ...geminiStatus(), note: "Antigravity opened in a window of its own: type /logout there and press Enter." }),
      gemini_models: async () => ({ ok: true,
        plan: demoGemini.state === "ready" ? [{ id: "gemini-4-neon-high", name: "Gemini 4 Neon (high)", line: "" }, { id: "gemini-3.8-flash-high", name: "Gemini 3.8 Flash (high)", line: "" }] : [],
        key: demoGeminiKey ? [{ id: "gemini-flash-latest", name: "Gemini Flash (the newest)" }, { id: "gemini-3.5-pro", name: "Gemini 3.5 Pro" }, { id: "gemini-3.5-flash", name: "Gemini 3.5 Flash" }] : [] }),
      set_gemini_key: async (key) => { demoGeminiKey = !!key; return { ok: true }; },
    };
    // ----- Codoh (?demo): a weather app project with one finished chat and live replies -----
    const now = Date.now() / 1000;
    const WEATHER = "C:\\Users\\you\\code\\weather-app";
    const codoh = {
      folders: [
        { path: WEATHER, name: "weather-app", opened: now - 60, exists: true },
        { path: "C:\\Users\\you\\code\\portfolio", name: "portfolio", opened: now - 86400 * 2, exists: true },
      ],
      chats: {},
      rev: 0,
      limited: params.has("limit"),
    };
    const PATCH = "--- a/src/forecast.ts\n+++ b/src/forecast.ts\n@@ -18,9 +18,12 @@ export function dailySummary(hours: Hour[]): Day {\n   const temps = hours.map((h) => h.temperature);\n-  const high = Math.max(temps);\n-  const low = Math.min(temps);\n+  if (!temps.length) {\n+    return { high: null, low: null, rain: 0 };\n+  }\n+  const high = Math.max(...temps);\n+  const low = Math.min(...temps);\n   const rain = hours.filter((h) => h.rain > 0.2).length;\n   return { high, low, rain };\n }";
    const TEST_OUT = " PASS  src/forecast.test.ts\n  dailySummary\n    \u2713 finds the highest and lowest temperature (3 ms)\n    \u2713 counts the rainy hours (1 ms)\n    \u2713 copes with a day without data (1 ms)\n\nTest Suites: 1 passed, 1 total\nTests:       3 passed, 3 total\nTime:        1.84 s";
    const item = (kind, fields) => ({ id: `d${++codoh.rev}`, kind, rev: codoh.rev, at: now, ...fields });
    const tool = (kind_of, title, fields = {}) => item("tool", { kind_of, title, detail: "", diff: "", output: "", ok: true, status: "done", tool: kind_of, ...fields });
    // Who made an answer (agent: the program, account: whose plan, model)
    const BY = {
      opus: { agent: "claude", account: "claude", model: "opus" },
      gpt: { agent: "codex", account: "chatgpt", model: "gpt-6.2" },
    };
    const first = {
      id: "demo-1", title: "Fix the empty days in the daily forecast", folder: WEATHER, agent: "claude", account: "claude", model: "opus", mode: "ask", effort: "", created: now - 3600, updated: now - 300,
      items: [
        item("user", { text: "The daily forecast shows NaN for the high and low temperature. Can you find out why and fix it?" }),
        item("assistant", { by: BY.opus, text: "Let me look at how the daily summary is computed." }),
        tool("search", "dailySummary", { detail: "in src" }),
        tool("read", "src/forecast.ts"),
        tool("read", "src/forecast.test.ts"),
        item("assistant", { by: BY.opus, text: "Found it: `Math.max(temps)` gets the **whole array** as one argument, so it returns `NaN`. It needs the spread operator, and a day without hourly data should return `null` instead of crashing:" }),
        tool("edit", "src/forecast.ts", { diff: PATCH }),
        tool("command", "npm test -- forecast", { detail: "Run the forecast tests", output: TEST_OUT }),
        item("assistant", { by: BY.opus, text: "Fixed. The three forecast tests pass now.\n\n### What changed\n1. **`dailySummary`** in `src/forecast.ts:4-9`\n   - spreads the temperatures into `Math.max` and `Math.min`\n   - returns `{ high: null, low: null }` for a day without data\n2. **The day card** shows **\u2013** when a temperature is missing\n3. **A new test** covers the empty day\n\n```ts\nconst high = Math.max(...temps);\n```" }),
        item("done", { seconds: 48 }),
        item("note", { text: "Now with ChatGPT. It got a summary of this chat." }),
        item("user", { text: "Double-check the fix in @src/forecast.ts:18-26, please", mentions: [{ path: "src/forecast.ts", kind: "file", start: 18, end: 26, at: 24, length: 22 }] }),
        item("assistant", { by: BY.gpt, text: "The fix is right: `Math.max(...temps)` is what was meant. One more thing I'd cover: a day where **every** hour is missing its temperature. I can add a test for it if you like." }),
        item("done", { seconds: 14 }),
        item("note", { text: "Now with Claude Code. It got what happened since." }),
      ],
    };
    const second = { id: "demo-2", title: "Add a dark mode toggle", folder: WEATHER, agent: "codex", account: "chatgpt", model: "gpt-6.2", mode: "auto_edit", effort: "high", created: now - 86400, updated: now - 7200, items: [] };
    const third = { id: "demo-3", title: "Explain the project layout", folder: "C:\\Users\\you\\code\\portfolio", agent: "claude", account: "claude", model: "", mode: "plan", effort: "", created: now - 86400 * 2, updated: now - 86400 * 2, items: [] };
    for (const chat of [first, second, third]) codoh.chats[chat.id] = { ...chat, running: false, status: "", started: 0 };
    // Story 240: a chat that works while the user writes to it (?chat=demo-busy): what each
    // message did (added, answered on the side, noted, queued), and a note on an approval.
    {
      const R = (state, reaction) => ({ state, reaction });
      const task = item("user", { text: "Add a 7-day view to the forecast page, with a small chart per day." });
      const steer = item("user", { text: "also keep the units toggle working in the new view", route: "steer", route_by: "auto", ...R("delivered", "👀"), why: "adds to the task" });
      const ask = item("user", { text: "why fetch the hourly data instead of the daily endpoint?", route: "side", route_by: "auto", ...R("answered", "💬") });
      const busyItems = [
        task,
        item("assistant", { by: BY.opus, text: "I'll add a `WeekView` next to `DayView`, reuse the hourly series for the sparklines, and wire it into the tabs." }),
        tool("read", "src/views/DayView.tsx"),
        tool("edit", "src/views/WeekView.tsx", { diff: "--- a/src/views/WeekView.tsx\n+++ b/src/views/WeekView.tsx\n@@ -0,0 +1,3 @@\n+export function WeekView({ days }: Props) {\n+  return <ul className=\"week\">{days.map(Day)}</ul>;\n+}" }),
        steer,
        ask,
        item("side", { parent: ask.id, state: "done", tier: "ai", by: {}, text: "The daily endpoint only has the high and low. The hourly series has every reading, so each day's **sparkline** comes from the same call, with no second request." }),
        item("user", { text: "thanks!", route: "noted", route_by: "auto", ...R("noted", "👍") }),
        tool("command", "npm test -- WeekView", { status: "running" }),
      ];
      const note = item("user", { text: "run only the WeekView tests for now", route: "steer", route_by: "user", ...R("on_card", "⏸") });
      const card = item("approval", { request_id: "r9", tool: "Bash", kind_of: "command", title: "npm run build", detail: "", description: "", diff: "", input: {}, suggestions: [], state: "waiting", notes: [note.id] });
      busyItems.push(card, note);
      codoh.chats["demo-busy"] = { id: "demo-busy", title: "7-day forecast view", title_by: "ai", folder: WEATHER, agent: "claude", account: "claude", model: "opus", mode: "ask", effort: "", created: now - 900, updated: now - 5,
        items: busyItems, running: true, status: "Waiting for you", started: now - 96, ask: card,
        queue: [{ id: "q1", text: "after that, add the 7-day view to the README screenshots", route_by: "auto" }, { id: "q2", text: "bump the version to 2.4.0", route_by: "user" }] };
    }
    // One task, several agents (?steps=planned|running|done|failed): a fourth chat with a run
    const stepsState = params.get("steps") || "";
    const M = {
      opus: { account: "claude", agent: "claude", model: "opus", name: "Opus 5.5" },
      gpt: { account: "chatgpt", agent: "codex", model: "gpt-6.2", name: "GPT-6.2 Sol" },
      sonnet: { account: "claude", agent: "claude", model: "sonnet", name: "Sonnet 5.5" },
    };
    const GOAL = "Plan how to make the hourly chart faster with Opus 5.5, then review the plan with GPT-6.2 Sol, then implement it with Sonnet 5.5";
    const runOf = (state) => {
      const st = { planned: ["waiting", "waiting", "waiting"], running: ["done", "done", "running"], done: ["done", "done", "done"], failed: ["done", "done", "failed"] }[state] || ["done", "done", "done"];
      return { goal: GOAL, state, current: state === "planned" ? 0 : 2, mode: "ask", steps: [
        { model: M.opus, asked: "Opus 5.5", kind: "plan", task: "Plan how to make the hourly chart faster", state: st[0], item: "s1" },
        { model: M.gpt, asked: "GPT-6.2 Sol", kind: "review", task: "Review the plan", state: st[1], item: "s2" },
        { model: M.sonnet, asked: "Sonnet 5.5", kind: "change", task: "Implement it", state: st[2], item: "s3", error: state === "failed" ? "Claude's limit is used up until 8:50 PM, and no other account is ready." : "" },
      ] };
    };
    if (stepsState) {
      const run = runOf(stepsState);
      const head = (id, n, m, kind, task, state, extra = {}) => ({ ...item("step", { n, of: 3, kind_of: kind, task, state, seconds: 0, summary: "", error: "", name: m.name, by: { agent: m.agent, account: m.account, model: m.model }, ...extra }), id });
      const under = (section, it) => ({ ...it, section });
      const items = [item("user", { text: GOAL }), { ...item("steps", { run }), id: "card" }];
      if (stepsState !== "planned") {
        items.push(
          head("s1", 1, M.opus, "plan", run.steps[0].task, "done", { seconds: 74, summary: "Opus 5.5 planned: 4 steps" }),
          under("s1", tool("read", "src/chart/HourlyChart.tsx")), under("s1", tool("search", "useMemo", { detail: "in src/chart" })),
          under("s1", tool("read", "src/chart/scale.ts")), under("s1", tool("command", "npm run bench -- chart", { detail: "Time the chart", output: "hourly chart: 182 ms per render" })),
          under("s1", item("assistant", { by: BY.opus, text: "The chart re-computes every point's scale on each render.\n\n1. Memoize `buildScale` on the hours and the width\n2. Draw the 168 points as one `<path>`, not 168 `<circle>`s\n3. Throttle the hover handler to one frame" })),
          head("s2", 2, M.gpt, "review", run.steps[1].task, "done", { seconds: 31, summary: "GPT-6.2 Sol reviewed: 2 steps" }),
          under("s2", tool("read", "src/chart/HourlyChart.tsx")), under("s2", tool("read", "src/chart/scale.ts")),
          under("s2", item("assistant", { by: BY.gpt, text: "The plan is sound. One catch: `buildScale` also depends on the unit (°C or °F), so memoize on that too." })),
          head("s3", 3, M.sonnet, "change", run.steps[2].task, stepsState === "done" ? "done" : stepsState, stepsState === "done" ? { seconds: 96, summary: "Sonnet 5.5 made the changes: 3 steps, 2 files" } : stepsState === "failed" ? { error: run.steps[2].error } : {}),
          under("s3", tool("edit", "src/chart/scale.ts", { diff: "--- a/src/chart/scale.ts\n+++ b/src/chart/scale.ts\n@@ -1,4 +1,6 @@\n-export function buildScale(hours, width) {\n+import { memo } from \"../util/memo\";\n+\n+export const buildScale = memo((hours, width, unit) => {" })),
          under("s3", tool("edit", "src/chart/HourlyChart.tsx")),
        );
        if (stepsState === "done") items.push(under("s3", tool("command", "npm run bench -- chart", { detail: "Time the chart", output: "hourly chart: 21 ms per render" })),
          under("s3", item("assistant", { by: { agent: "claude", account: "claude", model: "sonnet" }, text: "Done: the hourly chart renders in **21 ms** instead of 182 ms." })), item("done", { seconds: 201, steps: 3 }));
      }
      if (stepsState === "discuss" || stepsState === "talked") {  // story 174: two agents discuss, then one implements
        const talked = stepsState === "talked";
        const TOPIC = "Have Opus 5.5 and GPT-6.2 Sol agree on how to cache the forecast, then implement it with Sonnet 5.5";
        const talk = { model: M.opus, with: [M.opus, M.gpt], rounds: 3, asked: "", kind: "discuss", task: "Have Opus 5.5 and GPT-6.2 Sol agree on how to cache the forecast", state: talked ? "done" : "running", item: "t1" };
        const impl = { model: M.sonnet, asked: "Sonnet 5.5", kind: "change", task: "Implement it", state: talked ? "running" : "waiting", item: "t2" };
        const drun = { goal: TOPIC, state: "running", current: talked ? 1 : 0, mode: "ask", steps: [talk, impl] };
        const gptBy = BY.gpt;
        items.splice(0, items.length, item("user", { text: TOPIC }), { ...item("steps", { run: drun }), id: "card" },
          { ...item("step", { n: 1, of: 2, kind_of: "discuss", task: talk.task, state: talked ? "done" : "running", seconds: 142, summary: "Opus 5.5 & GPT-6.2 Sol agreed on a plan: 4 turns", error: "", name: "Opus 5.5 & GPT-6.2 Sol", round: 2, rounds: 3, speaker: "GPT-6.2 Sol", by: { agent: "claude", account: "claude", model: "opus" } }), id: "t1" },
          under("t1", tool("read", "src/api/forecast.ts")),
          under("t1", item("assistant", { by: BY.opus, text: "Cache each city's forecast in memory for **10 minutes**, keyed by the rounded coordinates, and refresh it in the background when it's older than 8." })),
          under("t1", item("assistant", { by: gptBy, text: "Agreed on the key and the 10 minutes. I'd change one thing: keep the cache in `localStorage` too, so a reload doesn't fetch again. And never serve an entry older than an hour, even offline." })),
          under("t1", item("user", { text: "Keep it simple: no service worker." })),
          under("t1", item("assistant", { by: BY.opus, text: "Revised: memory **and** `localStorage`, 10 minutes fresh, background refresh after 8, never older than an hour. No service worker." })),
          under("t1", item("note", { text: "Opus 5.5 agrees." })));
        if (talked) {
          items.push(under("t1", item("assistant", { by: gptBy, text: "That's it." })), under("t1", item("note", { text: "GPT-6.2 Sol agrees." })),
            (item("plan", { by: BY.opus, agreed: true, text: "1. Add `forecastCache` (memory + `localStorage`), keyed by coordinates rounded to 2 places\n2. Serve entries under 10 minutes old; refresh in the background after 8\n3. Drop entries older than an hour\n4. Tests for fresh, stale and expired entries" })),
            { ...item("step", { n: 2, of: 2, kind_of: "change", task: "Implement it", state: "running", seconds: 0, summary: "", error: "", name: "Sonnet 5.5", by: { agent: "claude", account: "claude", model: "sonnet" } }), id: "t2" },
            under("t2", tool("write", "src/api/forecastCache.ts", { status: "running" })));
        }
      }
      codoh.chats["demo-4"] = { id: "demo-4", title: "Make the hourly chart faster", folder: WEATHER, agent: "claude", account: "claude", model: "sonnet", mode: stepsState === "running" ? "ask" : "ask", effort: "", created: now - 600, updated: now, items, running: ["running", "discuss", "talked"].includes(stepsState), status: { running: "Editing src/chart/HourlyChart.tsx", discuss: "Writing", talked: "Writing src/api/forecastCache.ts" }[stepsState] || "", started: now - 40 };
    }
    // Names "Abdoh's AI" gives in the demo: a few words, by what the message is about.
    const demoName = (text) => {
      const t = String(text || "").toLowerCase();
      if (/forecast|empty day/.test(t)) return "Fix empty days in the forecast";
      if (/dark|theme/.test(t)) return "Add a dark theme toggle";
      if (/test/.test(t)) return "Add tests for the day card";
      const words = t.replace(/[^\w\s]/g, " ").split(/\s+/).filter((w) => w.length > 2).slice(0, 4);
      const name = words.join(" ") || "Quick question";
      return name.charAt(0).toUpperCase() + name.slice(1);
    };
    // The demo's history (story 239): commits with branches and merges, drawn like gitgraph.py.
    const demoHistory = (op, args) => {
      const now = Date.now() / 1000;
      const H = (n) => (n * 2654435761 >>> 0).toString(16).padStart(8, "0") + "c0ffee" + String(n).padStart(4, "0");
      const raw = [
        [1, [2], "fix: an empty day shows a dash, not NaN", "Mohammed", 0.1, ["HEAD -> fix/forecast-nan"], true],
        [2, [3], "test: a day without any temperature", "Mohammed", 0.3, [], true],
        [3, [4, 20], "Merge branch 'main' into fix/forecast-nan", "Mohammed", 2, ["origin/fix/forecast-nan"]],
        [20, [21], "chore(release): 1.4.0", "Sara", 5, ["main", "origin/main", "tag: v1.4.0"]],
        [4, [5], "fix(forecast): spread the temperatures", "Mohammed", 6],
        [21, [22, 30], "Merge pull request #41 from feature/dark-mode", "Sara", 20],
        [30, [31], "feat(theme): follow the system's dark mode", "Lina", 24, ["feature/dark-mode"]],
        [5, [22], "refactor: one dailySummary for the cards", "Mohammed", 26],
        [31, [22], "feat(theme): a dark palette", "Lina", 30],
        [22, [23], "feat: weekly view with rain hours", "Sara", 48],
        [23, [24], "docs: how the forecast is built", "Sara", 70],
        [24, [25], "fix: rain under 0.2 mm isn't rain", "Mohammed", 96],
        [25, [26], "feat: hourly forecast from Open-Meteo", "Sara", 140],
        [26, [], "Initial commit", "Sara", 200, ["tag: v0.1.0"]],
      ];
      const commits = raw.map(([n, ps, subject, author, hours, refs = [], unpushed = false]) => ({
        hash: H(n), short: H(n).slice(0, 7), parents: ps.map(H), subject, author, email: "", time: now - hours * 3600, unpushed, unpulled: false, head: n === 1,
        refs: refs.map((r) => r.startsWith("HEAD -> ") ? { name: r.slice(8), kind: "head" } : r.startsWith("tag: ") ? { name: r.slice(5), kind: "tag" } : r.startsWith("origin/") ? { name: r, kind: "remote" } : { name: r, kind: "branch" }),
      }));
      if (op === "show") {
        const c = commits.find((x) => x.hash.startsWith(args.ref)) || commits[0];
        return { ok: true, ...c, committer: c.author, message: `${c.subject}${c.parents.length > 1 ? "" : "\n\nA day with no readings used to show NaN for its high and low. It's\nnull now, and the card shows a dash."}`,
          files: c.parents.length > 1 ? [] : [{ path: "src/forecast.ts", added: 5, removed: 2, state: "changed" }, { path: "src/components/DayCard.tsx", added: 3, removed: 1, state: "changed" }, { path: "src/forecast.test.ts", added: 24, removed: 0, state: "added" }] };
      }
      if (op === "commit_diff") return { ok: true, text: PATCH };
      // the lanes, as gitgraph.lanes does them
      const active = [], colour = []; let next = 0, width = 0;
      const free = () => { const i = active.indexOf(null); if (i >= 0) return i; active.push(null); colour.push(0); return active.length - 1; };
      for (const c of commits) {
        const mine = active.map((x, i) => (x === c.hash ? i : -1)).filter((i) => i >= 0);
        let lane = mine[0];
        if (lane === undefined) { lane = free(); colour[lane] = next++ % 8; }
        const col = colour[lane];
        const up = mine.map((i) => [i, colour[i]]);
        const through = active.map((x, i) => [x, i]).filter(([x]) => x && x !== c.hash).map(([, i]) => [i, colour[i]]);
        for (const i of mine) active[i] = null;
        const down = [];
        if (c.parents.length) {
          active[lane] = c.parents[0]; down.push([lane, col]);
          for (const ph of c.parents.slice(1)) {
            const w = active.indexOf(ph);
            if (w >= 0) down.push([w, colour[w]]);
            else { const k = free(); active[k] = ph; colour[k] = next++ % 8; down.push([k, colour[k]]); }
          }
        }
        while (active.length && active[active.length - 1] === null) { active.pop(); colour.pop(); }
        width = Math.max(width, lane + 1, ...[...up, ...down, ...through].map((x) => x[0] + 1));
        c.graph = { lane, colour: col, up, down, through };
      }
      const q = String(args.search || "").toLowerCase();
      const found = q ? commits.filter((c) => (c.subject + c.author + c.hash).toLowerCase().includes(q)) : commits;
      const skip = Number(args.skip || 0);
      return { ok: true, commits: skip ? [] : found, width, more: false, head: commits[0].hash, upstream: "origin/fix/forecast-nan" };
    };
    const summaryOf = (c) => ({ id: c.id, title: c.title, title_by: c.title_by, folder: c.folder, agent: c.agent, account: c.account, model: c.model, mode: c.mode, effort: c.effort, created: c.created, updated: c.updated, running: c.running });
    const touch = (c, it) => { codoh.rev += 1; it.rev = codoh.rev; return it; };
    const byOf = (c) => ({ agent: c.agent, account: c.account, model: c.model });
    // Story 240 in the demo: where a message written while it works goes.
    const demoRules = (text) => {
      const t = text.trim();
      if (/^(ok(ay)?|thanks?( you)?|thx|cool|nice|great|perfect|got it|looks good|lgtm|👍)[\s!.]*$/i.test(t)) return "noted";
      if (/^(stop|cancel)[\s!.]*$/i.test(t)) return "stop";
      if (/^(after (that|this)|when you'?re done|next\b|then,)/i.test(t)) return "after";
      if (/\?\s*$/.test(t)) return "side";
      return "steer";
    };
    function demoApply(chat, it, route, by) {
      it.route = route; it.route_by = by;
      const set = (state, reaction) => { it.state = state; it.reaction = reaction; touch(chat, it); };
      if (route === "noted") return set("noted", "👍");
      if (route === "after" || route === "stop") {
        set("queued", "🕒");
        const entry = { id: `q${++codoh.rev}`, text: it.text, route_by: by, now: route === "stop" };
        chat.queue = chat.queue || [];
        if (route === "stop") { chat.queue.unshift(entry); demoStop(chat); } else chat.queue.push(entry);
        return null;
      }
      if (route === "side") {
        set("answering", "💬");
        const card = item("side", { parent: it.id, state: "thinking", tier: "ai", by: {}, text: "" });
        chat.items.push(card);
        setTimeout(() => {
          card.text = "It's reading the hourly series now; the daily view is built from the same data, so nothing extra is fetched.";
          card.state = "done"; touch(chat, card); set("answered", "💬");
        }, 1400);
        return null;
      }
      if (chat.ask && chat.ask.state === "waiting") {
        (chat.ask.notes = chat.ask.notes || []).push(it.id); touch(chat, chat.ask); set("on_card", "⏸");
        return null;
      }
      set("pending", "👀");
      setTimeout(() => set("delivered", "👀"), 900);
      return null;
    }
    function demoSendNow(chat, text) {
      chat.items.push(item("user", { text }));
      chat.updated = Date.now() / 1000;
      demoReply(chat, text);
    }
    function demoStop(chat) {
      chat.running = false; chat.status = "";
      if (chat.ask && chat.ask.state === "waiting") { chat.ask.state = "expired"; touch(chat, chat.ask); }
      const queue = chat.queue || [];
      for (const it of chat.items) if (it.kind === "user" && ["pending", "on_card", "deciding"].includes(it.state)) { it.state = "not_sent"; it.reaction = "✖"; touch(chat, it); }
      chat.items.push(item("note", { text: queue.length && !queue[0].now ? `Stopped. ${queue.length} waiting.` : "Stopped." }));
      if (queue.length && queue[0].now) { const next = queue.shift(); setTimeout(() => demoSendNow(chat, next.text), 50); return; }
      chat.paused = queue.length > 0;
    }
    function demoMockup() {  // the "mockup.png" the demo attached (story 248)
  const days = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"].map((d, i) =>
    `<rect x="${40 + i * 80}" y="140" width="68" height="200" rx="12" fill="#334155"/>`
    + `<text x="${58 + i * 80}" y="180" font-family="Segoe UI" font-size="18" fill="#93c5fd">${d}</text>`
    + `<text x="${52 + i * 80}" y="300" font-family="Segoe UI" font-size="22" fill="#fbbf24">${12 + i}°</text>`).join("");
  return `<svg xmlns="http://www.w3.org/2000/svg" width="640" height="400"><rect width="640" height="400" fill="#0f172a"/>`
    + `<rect x="40" y="40" width="560" height="70" rx="14" fill="#1e293b"/>`
    + `<text x="70" y="85" font-family="Segoe UI" font-size="26" fill="#e2e8f0">Weather · 7-day forecast</text>${days}</svg>`;
}

function demoRoute(chat, text, route) {
      if (route === "after") {
        (chat.queue = chat.queue || []).push({ id: `q${++codoh.rev}`, text, route_by: "user" });
        return { ok: true, queued: true };
      }
      const it = item("user", { text, route: route || "auto", route_by: route ? "user" : "auto" });
      chat.items.push(it);
      if (route) { demoApply(chat, it, route, "user"); return { ok: true, route, item: it.id }; }
      it.state = "deciding"; it.reaction = "…";
      setTimeout(() => demoApply(chat, it, demoRules(text), "auto"), 800);
      return { ok: true, route: "auto", item: it.id };
    }
    // A reply that streams in, with an approval for a change.
    function demoReply(chat, text) {
      chat.running = true; chat.status = "Thinking"; chat.started = Date.now() / 1000;
      const ai = item("assistant", { by: byOf(chat), text: "" });
      const words = `Sure. I'll start by looking at where the settings live, then make the change.`.split(" ");
      let i = 0;
      const step = () => {
        if (!chat.running) return;
        if (i === 0) chat.items.push(ai);
        if (i < words.length) { ai.text += (i ? " " : "") + words[i++]; touch(chat, ai); chat.status = "Writing"; setTimeout(step, 70); return; }
        const read = tool("read", "src/settings.ts", { status: "running" });
        chat.items.push(read); chat.status = "Reading src/settings.ts";
        setTimeout(() => {
          read.status = "done"; touch(chat, read);
          if (/project|portfolio/i.test(text)) {  // Claude asks which one
            const q = item("approval", { request_id: "q1", tool: "AskUserQuestion", kind_of: "question", title: "", detail: "", description: "", diff: "", suggestions: [], state: "waiting",
              input: { questions: [{ question: "Which project should I add to the portfolio?", header: "Project", multiSelect: false, options: [
                { label: "Abdoh (Recommended)", description: "The voice assistant in C:\\codex\\abdoh_the_assistant" },
                { label: "Q-Wordle", description: "The word game, last changed in October" },
                { label: "VoiceOasis", description: "The meditation app" }] }] } });
            chat.items.push(q); chat.status = "Waiting for you"; chat.ask = q;
            return;
          }
          const ask = item("approval", { request_id: "r1", tool: "Edit", kind_of: "edit", title: "src/settings.ts", detail: "", description: "", input: {},
            diff: "--- a/src/settings.ts\n+++ b/src/settings.ts\n@@ -4,6 +4,7 @@ export const defaults = {\n   units: \"metric\",\n   city: \"Berlin\",\n+  theme: \"system\",\n   refreshMinutes: 15,\n };",
            suggestions: [{ type: "setMode", mode: "acceptEdits", label: "Allow changes in this chat" }], state: "waiting" });
          chat.items.push(ask); chat.status = "Waiting for you"; chat.ask = ask;
        }, 900);
      };
      setTimeout(step, 400);
    }

    // The Catalog: a few of each section (the real list is abdoh/catalog.py).
    const demoCatalog = () => {
      const S = (id, title, icon, line) => ({ id, title, icon, line });
      const F = (id, section, title, icon, line, say, state = "on", extra = {}) => ({ id, section, title, icon, line, say,
        what: `${line} Everything about it, in a few sentences, with what to say and where its settings are.`,
        steps: ["Open the page it's on.", "Say one of the phrases.", "It happens."], tips: ["A tip that saves time."],
        where: { page: "settings", label: "Settings" }, status: { state, text: state === "needs" ? "Connect ChatGPT" : state === "off" ? "Off" : "On" }, ...extra });
      return {
        sections: [S("talk", "Talking", "mic", "Waking it, talking, interrupting, quiet"), S("do", "Getting things done", "bolt", "Timers, apps, music, volume, windows"),
          S("claude", "Claude, your AI", "sparkles", "Answers, the web, files, your plans"), S("screen", "Your screen", "eye", "Looking at it, and watching you work"),
          S("codoh", "Codoh", "code", "Your coding assistant"), S("abdoh", "Abdoh itself", "settings", "Settings, logs, updates, privacy")],
        start: [{ title: "Say “Hey Abdoh”", line: "Then ask anything: “what's the weather tomorrow?” Or press Ctrl+Alt+Space, or type on Home.", page: "home" },
          { title: "Connect your AI", line: "With your Claude plan (Claude Code), an API key, OpenRouter or your ChatGPT plan, Abdoh answers everything else.", page: "settings" },
          { title: "Make it yours", line: "Your own commands, modes for movie night or work, roles like a German teacher, and lamps.", page: "commands" }],
        features: [
          F("wake-word", "talk", "Wake word and hotkey", "mic", "Say “Hey Abdoh”, or press Ctrl+Alt+Space, and talk.", ["Hey Abdoh, what time is it?"], "on", { try: "What time is it?" }),
          F("interrupt", "talk", "Talk over a reply", "wave", "Just start talking: Abdoh goes quiet and listens.", ["Wait", "Go on"]),
          F("quiet", "talk", "Shut up, stop or pause listening", "pause", "“Stop listening” ends the conversation; “pause listening” pauses Abdoh.", ["Shut up", "Pause listening"]),
          F("skills", "do", "Everyday things, instantly", "bolt", "Timers, reminders, volume, apps, music, notes: done at once, without Claude.", ["Set a timer for 10 minutes", "Volume 30"], "on", { try: "What's 15 percent of 80?" }),
          F("power", "do", "Sleep, shut down, restart", "power", "“Shut down in 30 minutes”: Abdoh asks first when it's now.", ["Shut down in 30 minutes"], "off"),
          F("claude", "claude", "Ask anything", "sparkles", "Everything your commands don't cover goes to Claude, with your own plan.", ["What's the weather in Cairo tomorrow?"]),
          F("pictures", "claude", "Pictures made by AI", "board", "Ask for a picture: it appears on the board and stays in Pictures › Abdoh.", ["Make me a picture of a really cool coffee mug"], demoOpenRouter ? "on" : "needs"),
          F("fallback", "claude", "The next AI when one runs out", "swap", "When one of your AI accounts can't answer (its limit, credit or key), the next one does.", [], "needs"),
          F("look", "screen", "Look at my screen", "eye", "“What does this error mean?”: Claude looks at the screen you're using.", ["What does this error mean?", "Read this to me"]),
          F("watch", "screen", "Watch me while I work", "eye", "Abdoh watches your screen as you work: it tells you about mistakes, and gives tips if you want.", ["Watch me fill in this form and tell me if I get anything wrong", "Watch while I shop and give me suggestions"]),
          F("codoh", "codoh", "Codoh, your coding assistant", "code", "Open a folder and let Claude or ChatGPT read, change and run your code.", ["Abdoh, open Codoh"], "on", { where: { page: "codoh", label: "Codoh" } }),
          F("logs", "abdoh", "Abdoh reads its own log", "log", "“Why did you stop talking?”: Abdoh checks its log and explains.", ["Why did you stop talking just now?"]),
          F("models", "abdoh", "Choose the models", "chip", "Other speech recognition models and voices, under Settings → Advanced.", []),
        ],
      };
    };
    // Settings → Advanced → Log, newest first.
    const demoLog = () => [
      { time: "09:41:12", day: "today", level: "INFO", part: "Abdoh", text: "Abdoh: It is 9:41 AM.", details: "" },
      { time: "09:41:10", day: "today", level: "INFO", part: "Requests", text: "Local skill: time", details: "" },
      { time: "09:41:09", day: "today", level: "INFO", part: "Abdoh", text: "You: What time is it?", details: "" },
      { time: "09:41:08", day: "today", level: "INFO", part: "Wake word", text: "Wake word (0.93, voice 0.99)", details: "" },
      { time: "09:40:51", day: "today", level: "WARNING", part: "Speech", text: "Slow transcription: 1.84s for 3.2s of speech", details: "" },
      { time: "09:38:02", day: "today", level: "INFO", part: "Hearing", text: "You started talking (medium sensitivity, on the Microphone Array mic; Abdoh's voice reaches the mic at -31 dB, -58 dB of it left once cleaned)", details: "" },
      { time: "09:37:58", day: "today", level: "INFO", part: "Claude", text: "Claude is using WebSearch", details: "" },
      { time: "09:37:55", day: "today", level: "INFO", part: "Abdoh", text: "You: What's the weather like tomorrow?", details: "" },
      { time: "09:12:40", day: "today", level: "ERROR", part: "Abdoh", text: "Error handling 'turn on the desk lamp'", details: "Traceback (most recent call last):\n  File \"lights.py\", line 212, in send\nTimeoutError: the lamp didn't answer" },
      { time: "09:02:11", day: "today", level: "INFO", part: "Abdoh", text: "Abdoh 0.16.2 started", details: "" },
      { time: "20:27:04", day: "yesterday", level: "WARNING", part: "Claude", text: "Claude Code reported an error: You've hit your usage limit. It resets at 8:50 PM.", details: "" },
      { time: "20:27:03", day: "yesterday", level: "INFO", part: "Abdoh", text: "You: Uh okay you can stop now", details: "" },
    ];
    let demoChatGPTAt = 0;
    let demoLamps = [{ name: "Desk lamp", mac: "a8bb5006f1e2", ip: "192.168.1.41", kind: "colour" }];
    const demoLampHow = { "Desk lamp": "scene party speed 160 80%", "Lamp 2": "warm white 60%" };
    // abdoh.lights.options(), as the app gets it
    const demoLampOptions = {"colours":[["red","#ff0000"],["crimson","#dc143c"],["rose","#ff3c6e"],["coral","#ff5f46"],["salmon","#ff826e"],["peach","#ffa06e"],["orange","#ff6e00"],["amber","#ff9600"],["gold","#ffbe00"],["yellow","#ffdc00"],["lime","#aaff00"],["green","#00ff00"],["mint","#50ffaa"],["teal","#00c8a0"],["turquoise","#00e6d2"],["cyan","#00ffff"],["sky blue","#5abeff"],["blue","#0000ff"],["royal blue","#3250ff"],["indigo","#5000ff"],["purple","#8c00ff"],["violet","#aa3cff"],["lavender","#be96ff"],["magenta","#ff00ff"],["pink","#ff3ca0"],["hot pink","#ff148c"]],"whites":[["candle",2200],["warm",2700],["neutral",4000],["cool",6500]],"scenes":[{"id":1,"name":"Ocean","kinds":["colour"]},{"id":2,"name":"Romance","kinds":["colour"]},{"id":3,"name":"Sunset","kinds":["colour"]},{"id":4,"name":"Party","kinds":["colour"]},{"id":5,"name":"Fireplace","kinds":["colour"]},{"id":6,"name":"Cozy","kinds":["colour","white"]},{"id":7,"name":"Forest","kinds":["colour"]},{"id":8,"name":"Pastel colors","kinds":["colour"]},{"id":9,"name":"Wake up","kinds":["colour","white","dimmable"]},{"id":10,"name":"Bedtime","kinds":["colour","white","dimmable"]},{"id":11,"name":"Warm white","kinds":["colour","white"]},{"id":12,"name":"Daylight","kinds":["colour","white"]},{"id":13,"name":"Cool white","kinds":["colour","white"]},{"id":14,"name":"Night light","kinds":["colour","white","dimmable"]},{"id":15,"name":"Focus","kinds":["colour","white"]},{"id":16,"name":"Relax","kinds":["colour","white"]},{"id":17,"name":"True colors","kinds":["colour"]},{"id":18,"name":"TV time","kinds":["colour","white"]},{"id":19,"name":"Plant growth","kinds":["colour"]},{"id":20,"name":"Spring","kinds":["colour"]},{"id":21,"name":"Summer","kinds":["colour"]},{"id":22,"name":"Fall","kinds":["colour"]},{"id":23,"name":"Deep dive","kinds":["colour"]},{"id":24,"name":"Jungle","kinds":["colour"]},{"id":25,"name":"Mojito","kinds":["colour"]},{"id":26,"name":"Club","kinds":["colour"]},{"id":27,"name":"Christmas","kinds":["colour"]},{"id":28,"name":"Halloween","kinds":["colour"]},{"id":29,"name":"Candlelight","kinds":["colour","white","dimmable"]},{"id":30,"name":"Golden white","kinds":["colour","white"]},{"id":31,"name":"Pulse","kinds":["colour","white","dimmable"]},{"id":32,"name":"Steampunk","kinds":["colour","white","dimmable"]},{"id":33,"name":"Diwali","kinds":["colour","white"]},{"id":34,"name":"White","kinds":["colour","dimmable"]},{"id":36,"name":"Snowy sky","kinds":["colour"]},{"id":40,"name":"Dim to warm","kinds":["colour","white"]}],"kinds":{"colour":"colours and whites","white":"whites only","dimmable":"brightness only","plug":"on and off only"},"scene_words":{"ocean":"ocean","romance":"romance","sunset":"sunset","party":"party","fireplace":"fireplace","cozy":"cozy","forest":"forest","pastel colors":"pastel colors","wake up":"wake up","bedtime":"bedtime","warm white":"warm white","daylight":"daylight","cool white":"cool white","night light":"night light","focus":"focus","relax":"relax","true colors":"true colors","tv time":"tv time","plant growth":"plant growth","spring":"spring","summer":"summer","fall":"fall","deep dive":"deep dive","jungle":"jungle","mojito":"mojito","club":"club","christmas":"christmas","halloween":"halloween","candlelight":"candlelight","golden white":"golden white","pulse":"pulse","steampunk":"steampunk","diwali":"diwali","white":"white","snowy sky":"snowy sky","dim to warm":"dim to warm","disco":"party","cosy":"cozy","pastel colours":"pastel colors","autumn":"fall","true colours":"true colors","candle light":"candlelight","plantgrowth":"plant growth","wake-up":"wake up","dim-to-warm":"dim to warm","deepdive":"deep dive"},"white_first":["cool white","daylight","warm white","white"],"white_names":{"warm white":2700,"warm":2700,"soft white":2700,"candle white":2200,"white":4000,"neutral white":4000,"natural white":4000,"cool white":6500,"cool":6500,"cold white":6500,"daylight":6500,"bright white":6500},"speeds":{"very slow":20,"slowly":50,"slow":50,"fast":160,"quick":160,"very fast":200},"filler":["a","and","at","brightness","change","color","colour","in","it","lamp","lamps","light","lights","make","mode","now","of","on","please","put","scene","set","speed","switch","the","to","turn","with"]};
    let displays = [
      { id: "laptop", number: 1, label: "Laptop screen", name: "", nickname: "", active: true, internal: true, primary: false, rect: [-3840, 0, 1920, 1080] },
      { id: "hp", number: 2, label: "TV", name: "HP 32f", nickname: "TV", active: true, internal: false, primary: false, rect: [-1920, 0, 1920, 1080] },
      { id: "wide", number: 3, label: "C34H89x", name: "C34H89x", nickname: "", active: true, internal: false, primary: true, rect: [0, 0, 3440, 1440] },
    ];
    let modes = [
      { name: "Movie", icon: "film", phrases: ["movie night"], settings: { displays: ["2"], volume: 60, dark_mode: true },
        actions: [{ type: "say", value: "Enjoy the movie." }], exit_actions: [], schedule: [] },
      { name: "Work", icon: "briefcase", phrases: [], settings: { displays: "all", brightness: 100, power_mode: "best_performance" },
        actions: [{ type: "play_youtube", value: "jazz music" }, { type: "open_app", value: "Visual Studio Code" }], exit_actions: [], schedule: [] },
      { name: "Night", icon: "moon", phrases: [], settings: { brightness: 30, volume: 30, dark_mode: true }, actions: [], exit_actions: [], schedule: [] },
    ];
    const modeTemplates = [
      { name: "Focus", icon: "target", description: "A 25-minute timer, and Abdoh stops listening for more after replies.", settings: { follow_up: false }, actions: [{ type: "timer", value: "25 minutes" }] },
      { name: "Presentation", icon: "presentation", description: "Light theme, full brightness, and Abdoh stays quiet.", settings: { dark_mode: false, brightness: 100, voice_replies: false }, actions: [] },
    ];
    const replies = {
      time: () => `It is ${new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}.`,
      timer: () => "Timer set for 10 minutes.",
    };
    return {
      demo: true,
      boot: async () => ({
        version: "0.21.0", platform: "win32", demo: true, settings,
        state: { status: "Starting...", claude: "", wake: "", hearing: "", mode: currentMode, role: currentRole, listening: { on: !!currentRole, now: !!currentRole }, voice: true, history, jobs: params.get("demo") === "empty" ? [] : demoJobs, watching: params.get("demo") === "empty" ? [] : demoWatching, board: currentRole || params.has("picture") ? demoBoard : [], pictures: demoPictures, gpu: "Speech recognition runs on your NVIDIA GeForce RTX 3050 6GB Laptop GPU (6 GB): about twice as fast, with less memory." },
      }),
      events: async () => queue.splice(0),
      send: async (text) => {
        push("history", `You: ${text}`);
        push("status", "Thinking...");
        const key = /time/i.test(text) ? "time" : /timer/i.test(text) ? "timer" : null;
        setTimeout(() => {
          push("history", `Abdoh: ${key ? replies[key]() : "This is the demo, so I can't really do that."}`);
          push("status", paused ? "Paused" : "Listening");
        }, 1100);
        return true;
      },
      talk: async () => {
        push("status", "Listening to you...");
        setTimeout(() => push("status", paused ? "Paused" : "Listening"), 2500);
      },
      stop_speaking: async () => push("status", paused ? "Paused" : "Listening"),
      // An email in the chat (story 189): the page the app would make (mailview.page)
      mail_page: async (key, pictures) => key !== "m1" ? "" :
        `<!DOCTYPE html><html><head><meta charset='utf-8'><meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:${pictures ? " https: http:" : ""}; style-src 'unsafe-inline'">` +
        "<style>body{margin:0;padding:16px;font:14px/1.5 'Segoe UI',Arial,sans-serif;color:#202124;background:#fff}</style></head><body>" +
        "<div style='max-width:560px'><div style='background:#1a73e8;color:#fff;padding:18px 20px;border-radius:10px 10px 0 0;font-size:20px;font-weight:600'>Your trip to Lisbon is booked ✈</div>" +
        "<div style='border:1px solid #dadce0;border-top:0;padding:16px 20px;border-radius:0 0 10px 10px'><p>Hi Mo,</p><p>Here are the details of your flight. Your boarding pass is attached.</p>" +
        "<table style='border-collapse:collapse;width:100%'><tr><td style='padding:6px 0;color:#5f6368'>Flight</td><td><b>TP 1351</b></td></tr><tr><td style='padding:6px 0;color:#5f6368'>Leaves</td><td>Thu, Dec 17 · 10:05</td></tr><tr><td style='padding:6px 0;color:#5f6368'>Seat</td><td>14A</td></tr></table>" +
        "<p><img alt='Our logo' src='https://example.com/logo.png' width='120' height='30'></p><a href='https://example.com/booking' style='display:inline-block;background:#1a73e8;color:#fff;padding:9px 16px;border-radius:6px;text-decoration:none'>Manage booking</a></div></div></body></html>",
      mail_attachment: async (key, index, how) => ({ ok: true, name: "boarding-pass.pdf" }),
      stop_watch_for: async (id) => { demoWatching = demoWatching.filter((w) => w.id !== id); push("watching", demoWatching); },
      dismiss_job: async (id) => { demoJobs = demoJobs.filter((j) => j.id !== id); push("jobs", demoJobs); },
      stop_job: async (id) => { demoJobs = demoJobs.map((j) => (j.id === id ? { ...j, status: "stopped" } : j)); push("jobs", demoJobs); },
      stop_phone_remote: async () => push("remote_control", { on: false }),
      set_paused: async (value) => { paused = value; push("status", value ? "Paused" : "Listening"); },
      set_voice: async (on) => push("voice", on),
      hide: async () => {},
      quit: async () => {},
      open_link: async () => true,
      commands: async () => ({ ok: true, commands, templates }),
      save_command: async (command, oldName) => {
        if (!command.name.trim()) return { ok: false, error: "Give the command a name." };
        if (!command.triggers.length) return { ok: false, error: "Add at least one phrase that triggers the command." };
        commands = commands.filter((c) => c.name !== oldName).concat([command]);
        return { ok: true, command };
      },
      delete_command: async (name) => {
        commands = commands.filter((c) => c.name !== name);
        return { ok: true };
      },
      open_commands_file: async () => {},
      modes: async () => ({ ok: true, modes, templates: modeTemplates, current: currentMode, displays, outputs: ["Speakers", "C34H89x"], icons: MODE_ICONS, roles: roles.map((r) => r.name) }),
      roles: async () => ({ ok: true, roles, suggestions: roleSuggestions, current: roles.find((r) => r.name === currentRole) || null }),
      save_role: async (role, oldName) => {
        if (!role.name.trim()) return { ok: false, error: "Give the role a name." };
        if (!role.instructions.trim()) return { ok: false, error: "Say how Abdoh should act (instructions)." };
        roles = roles.filter((r) => r.name !== oldName && r.name !== role.name).concat([{ ...role, saved: true }]);
        return { ok: true, role };
      },
      delete_role: async (name) => { roles = roles.filter((r) => r.name !== name); return { ok: true }; },
      start_role: async (name) => { currentRole = name; push("role", name); push("listening", { on: true, now: true }); push("history", `Abdoh: Acting as ${name}.`); },
      stop_role: async () => { currentRole = ""; push("board", null); push("role", ""); push("listening", { on: false, now: false }); push("history", "Abdoh: Stopped acting."); },
      memory: async () => ({ ok: true, entries: memory, max_entries: 60, max_chars: 4000, chars: memory.reduce((n, e) => n + e.text.length, 0) }),
      add_memory: async (text, kind) => {
        if (!text.trim()) return { ok: false, error: "There's nothing to remember." };
        const entry = { text: text.trim(), kind, added: "2026-11-23" };
        memory = [...memory, entry];
        return memoryChanged({ ok: true, entry });
      },
      change_memory: async (old, text, kind) => {
        memory = memory.map((e) => (e.text === old ? { ...e, text: text.trim(), kind } : e));
        return memoryChanged({ ok: true });
      },
      models: async () => {
        const chosen = settings.speech_model || "";
        return {
          speech: demoModels.map((m) => ({ ...m, recommended: m.id === "parakeet-v3", chosen: m.id === chosen, using: m.id === demoUsing })),
          speech_model: chosen, chosen_fits: true, using: demoUsing, status: demoStatus,
        };
      },
      conversations: async () => {
        const days = talkList();
        return { days, keep_days: settings.conversation_days || 7, since: days.length ? days[days.length - 1].label : "", since_date: days.length ? days[days.length - 1].date : "" };
      },
      conversation_day: async (date) => (demoTalks[date] ? { ok: true, label: demoTalks[date].label, exchanges: demoTalks[date].exchanges } : { ok: false, error: "That day isn't kept anymore." }),
      delete_conversation_day: async (date) => { delete demoTalks[date]; return { ok: true }; },
      forget_conversations: async () => { const n = Object.keys(demoTalks).length; demoTalks = {}; return { ok: true, days: n }; },
      forget_memory: async (text) => {
        memory = memory.filter((e) => e.text !== text);
        return memoryChanged({ ok: true });
      },
      keep_listening: async (on) => push("listening", { on: !!on, now: !!on }),
      clear_board: async () => push("board", null),
      save_mode: async (mode, oldName) => {
        if (!mode.name.trim()) return { ok: false, error: "Give the mode a name." };
        modes = modes.filter((m) => m.name !== oldName && m.name !== mode.name).concat([mode]);
        return { ok: true, mode };
      },
      delete_mode: async (name) => { modes = modes.filter((m) => m.name !== name); return { ok: true }; },
      activate_mode: async (name) => { currentMode = name; push("mode", name); push("history", `Abdoh: ${name} mode.`); },
      end_mode: async () => { currentMode = ""; push("mode", ""); push("history", "Abdoh: Back to normal."); },
      displays: async () => ({ displays }),
      rename_display: async (id, nickname) => { displays.find((d) => d.id === id).nickname = nickname; return { displays }; },
      reorder_displays: async (ids) => {
        displays = ids.map((id, i) => ({ ...displays.find((d) => d.id === id), number: i + 1 }));
        return { displays };
      },
      identify_displays: async () => {},
      settings: async () => ({ settings, restart: [] }),
      save_settings: async (changes) => {
        for (const [key, value] of Object.entries(changes)) {
          if (key === "claude") Object.assign(settings.claude, value);
          else settings[key] = value;
        }
        const restart = ["hotkey", "wake_words", "whisper_model", "languages", "speech_engine", "arabic_speech", "tts_engine"].filter((k) => k in changes);
        if ("speech_model" in changes) demoSwitch(changes.speech_model);
        return { ok: true, settings, restart };
      },
      microphones: async () => ({
        devices: [
          { name: "Microphone (Lenovo FHD Webcam Audio)", default: true },
          { name: "Microphone Array (Realtek(R) Audio)", default: false },
        ],
        current: settings.mic_device,
      }),
      mic_volume: async () => ({ ok: true, name: "Microphone Array", volume: 28, muted: false }),
      fix_mic_volume: async () => ({ ok: true, name: "Microphone Array", volume: 90, muted: false }),
      mic_level: async () => Math.round(400 + Math.random() * 9000),
      voices: async () => ({
        voices: ["Microsoft David Desktop - English (United States)", "Microsoft Zira Desktop - English (United States)"],
        current: settings.tts_voice,
      }),
      test_voice: async () => {},
      show_drawing: async () => true,
      lamps: async () => ({ lamps: demoLamps, options: demoLampOptions }),
      board_pdf: async () => ({ ok: true, path: "C:\\Users\\you\\Documents\\Abdoh\\Boards\\Board.pdf" }),
      board_pdf_failed: async () => null,
      try_lamp: async () => ({ ok: true, lamps: demoLamps, options: demoLampOptions }),
      lamp_states: async () => ({ options: demoLampOptions,
        lamps: demoLamps.map((l) => ({ ...l, how: demoLampHow[l.name] || "warm white 80%", answers: true })) }),
      set_lamp: async (which, how) => {
        for (const l of demoLamps) {
          if (which !== "all" && l.name !== which) continue;
          const now = demoLampHow[l.name] || "warm white 80%";
          const level = /^(\d+)%$/.exec(how);
          demoLampHow[l.name] = how === "on" ? (now === "off" ? "warm white 80%" : now)
            : level ? (now === "off" ? `on ${level[1]}%` : `${now.replace(/\s*\d+%$/, "")} ${level[1]}%`) : how;
        }
        return { ok: true };
      },
      find_lamps: async () => { await new Promise((r) => setTimeout(r, 1200)); demoLamps = [{ name: "Desk lamp", mac: "a8bb5006f1e2", ip: "192.168.1.41", kind: "colour" }, { name: "Lamp 2", mac: "a8bb5006f1e3", ip: "192.168.1.42", kind: "white" }]; return { ok: true, lamps: demoLamps, options: demoLampOptions }; },
      rename_lamp: async (mac, name) => { demoLamps = demoLamps.map((l) => (l.mac === mac ? { ...l, name } : l)); return { ok: true, lamps: demoLamps }; },
      blink_lamp: async () => ({ ok: true, lamps: demoLamps }),
      forget_lamp: async (mac) => { demoLamps = demoLamps.filter((l) => l.mac !== mac); return { ok: true, lamps: demoLamps }; },
      connectors: async () => ({
        available: true, url: "https://claude.ai/settings/connectors",
        connectors: [
          { name: "Gmail", status: "connected", on: (settings.claude.connectors || []).includes("Gmail") },
          { name: "Google Calendar", status: "connected", on: (settings.claude.connectors || []).includes("Google Calendar") },
          { name: "Google Drive", status: "connected", on: (settings.claude.connectors || []).includes("Google Drive") },
        ],
      }),
      voice_check: async () => ({ possible: true, active: voiceActive, stale: false, recorded: voiceActive ? 10 : 0 }),
      record_voice: async (kind) => { await new Promise((r) => setTimeout(r, kind === "talk" ? 2500 : 900)); return { ok: true, heard: true }; },
      train_voice: async () => { voiceActive = true; push("wake", "openWakeWord (hey_abdoh), your voice"); return { ok: true, passed: 10, total: 10, woke: 10, recorded: 10 }; },
      forget_voice: async () => { voiceActive = false; push("wake", "openWakeWord (hey_abdoh)"); return { possible: true, active: false, stale: false, recorded: 0 }; },
      login_item: async () => ({ ok: true, on: true }),
      set_login_item: async (on) => ({ ok: true, on }),
      pick_folder: async () => "C:\\Users\\you\\Documents\\Projects",
      open_folder: async () => true,
      open_sound_settings: async () => {},
      open_mic_privacy: async () => {},
      restart: async () => {},
      claude_status: async () => ({
        installed: true, signed_in: true, plan: "pro", method: "claude.ai", has_api_key: false, api_key_source: "",
        has_openrouter_key: demoOpenRouter, openrouter_key_source: demoOpenRouter ? (params.get("key") === "windows" ? "environment" : "file") : "",
        has_gemini_key: demoGeminiKey, gemini_key_source: demoGeminiKey ? "file" : "", gemini: geminiStatus(),
        gemini_model: settings.claude.gemini_model || "", gemini_key_model: settings.claude.gemini_key_model || "gemini-flash-latest",
        // ?problem=limit: Claude's limit reached until 8 PM (the card's status)
        health: params.get("problem") ? { code: { kind: params.get("problem"), message: "Claude's usage limit is reached. It resets at 8 PM.", until: new Date().setHours(20, 0, 0, 0) / 1000, resets_at: new Date().setHours(20, 0, 0, 0) / 1000 } } : {},
        openrouter_model: settings.claude.openrouter_model || "openrouter/auto",
        order: settings.claude.order, present: ["code", ...(demoChatGPT ? ["chatgpt"] : []), ...(demoGemini.state === "ready" ? ["gemini"] : []),
          ...(demoOpenRouter ? ["openrouter"] : []), ...(demoGeminiKey ? ["gemini_key"] : [])],
        backend: settings.claude.backend, using: settings.claude.backend === "chatgpt" && demoChatGPT ? "chatgpt" : "code", connected: true,
        chatgpt: { connected: demoChatGPT, email: demoChatGPT ? "you@example.com" : "", plan_usage: demoChatGPT, model: settings.claude.chatgpt_model || "" },
        summary: settings.claude.backend === "chatgpt" && demoChatGPT ? "Using your ChatGPT plan." : "Connected with your Pro plan.",
      }),
      chatgpt_connect: async () => { demoChatGPTAt = Date.now(); return { ok: true, url: "https://auth.openai.com/api/accounts/authorize?client_id=dynamic_agent_client" }; },
      chatgpt_progress: async () => {
        if (!demoChatGPTAt) return { state: "none" };
        if (Date.now() - demoChatGPTAt < 3000) return { state: "waiting", error: "" };
        const first = !demoChatGPT;
        demoChatGPT = true;
        return { state: "done", error: "", plan_usage: true, first };
      },
      chatgpt_models: async () => ({ ok: true, chosen: settings.claude.chatgpt_model || "", models: [
        { id: "gpt-6.2-sol", name: "GPT-6.2 Sol" },
        { id: "gpt-6.1-sol", name: "GPT-6.1 Sol" },
        { id: "gpt-6-mini", name: "GPT-6 mini" },
      ] }),
      chatgpt_disconnect: async () => { demoChatGPT = false; demoChatGPTAt = 0; return { ok: true, revoked: true }; },
      install_claude: async () => ({ ok: true }),
      claude_sign_in: async () => ({ ok: true }),
      claude_sign_out: async () => ({ ok: true }),
      set_api_key: async () => ({ ok: true }),
      set_openrouter_key: async (key) => { demoOpenRouter = !!key; return { ok: true }; },
      munsit_voices: async () => ({ ok: true, voices: [{ name: "munsit:ar-najdi-male-2", label: "Fahad (Najdi, male)" }] }),
      set_munsit_key: async (key) => { settings.has_munsit_key = !!key; return { ok: true, settings, restart: [] }; },
      openrouter_pictures: async () => ({ ok: true, chosen: "black-forest-labs/flux-3-image-klein", price: 0.008, credit: 4.37, models: [
        { id: "black-forest-labs/flux-3-image-klein", name: "Black Forest Labs: FLUX 3 Image Klein", free: false },
        { id: "google/gemini-3.1-flash-lite-image", name: "Google: Nano Banana 2 Lite", free: false },
        { id: "recraft/recraft-v4.1-flash-v2:free", name: "Recraft: Recraft V4.1 Flash V2 (free)", free: true },
      ] }),
      picture_price: async (model) => ({ price: model.endsWith(":free") ? 0 : 0.039 }),
      openrouter_models: async () => ({ ok: true, models: [
        { id: "openrouter/auto", name: "Auto Router", images: true, price: "" },
        { id: "anthropic/claude-sonnet-5.5", name: "Anthropic: Claude Sonnet 5.5", images: true, price: "$3 / $15 per million tokens" },
        { id: "google/gemini-3-pro", name: "Google: Gemini 3 Pro", images: true, price: "$2 / $12 per million tokens" },
        { id: "meta-llama/llama-4:free", name: "Meta: Llama 4 (free)", images: false, price: "free" },
      ] }),
      logs: async (problems, search) => {
        const all = demoLog().filter((e) => (!problems || e.level !== "INFO") && (!search || `${e.text} ${e.part}`.toLowerCase().includes(String(search).toLowerCase())));
        return { ok: true, entries: all, total: demoLog().length, problems: demoLog().filter((e) => e.level !== "INFO").length, path: "C:\\Users\\you\\.abdoh\\abdoh.log" };
      },
      open_log: async () => true,
      catalog: async () => demoCatalog(),
      ...codexApi,
      ...geminiApi,
      codoh_state: async () => ({
        folders: codoh.folders,
        chats: Object.values(codoh.chats).map(summaryOf).sort((a, b) => b.updated - a.updated),
        accounts: { claude: { ready: true, plan: "Claude Pro", why: "" }, chatgpt: codexAccount(), gemini: geminiAccount(),
          openrouter: { ready: demoOpenRouter, plan: demoOpenRouter ? "your key" : "", why: demoOpenRouter ? "" : "Add an OpenRouter key in Settings → AI to use OpenRouter's models in Codoh.", setup: "ready" } },
        default_account: codoh.limited && demoCodex.state === "ready" ? "chatgpt" : "claude",
        limited_until: codoh.limited ? now + 5400 : 0, limited_text: codoh.limited ? "until 8:50 PM" : "",
      }),
      codoh_models: async () => ({ accounts: [
        { account: "claude", agent: "claude", name: "Claude", plan: "Claude Pro", ready: true, why: "", error: "", models: [
          { id: "default", name: "Default (recommended)", line: "Opus 5.5 · Best for everyday, complex tasks" },
          { id: "opus", name: "Opus 5.5", line: "For complex work and everyday tasks" },
          { id: "sonnet", name: "Sonnet 5.5", line: "Most efficient for simpler tasks" },
          { id: "fable", name: "Fable 5.2", line: "For your toughest challenges" },
          { id: "haiku", name: "Haiku 5.5", line: "Fastest for quick answers" },
        ] },
        { account: "chatgpt", agent: "codex", name: "ChatGPT", plan: "Plus", ready: true, why: "", error: "", setup: "ready", models: [
          { id: "gpt-6.2", name: "GPT-6.2 Sol", line: "Smart and fast" }, { id: "gpt-6.2-mini", name: "GPT-6.2 mini", line: "For quick jobs" }] },
        { account: "gemini", agent: "antigravity", name: "Gemini", plan: "", ready: true, why: "", error: "", setup: "ready", models: [
          { id: "gemini-4-neon-high", name: "Gemini 4 Neon (high)", line: "The smartest" }, { id: "gemini-3.8-flash-high", name: "Gemini 3.8 Flash (high)", line: "Quick" }] },
        { account: "openrouter", agent: "opencode", name: "OpenRouter", plan: "", ready: demoOpenRouter, search: true, error: "",
          why: demoOpenRouter ? "" : "Add an OpenRouter key in Settings → AI to use OpenRouter's models in Codoh.", models: demoOpenRouter ? [
            { id: "anthropic/claude-sonnet-5.5", name: "Anthropic: Claude Sonnet 5.5", line: "$3 / $15 per million tokens", agent: "claude" },
            { id: "openai/gpt-6.2", name: "OpenAI: GPT-6.2", line: "$1.25 / $10 per million tokens", agent: "codex" },
            { id: "qwen/qwen4-coder", name: "Qwen: Qwen4 Coder", line: "$0.30 / $1.20 per million tokens", agent: "opencode" },
            { id: "z-ai/glm-5", name: "Z.ai: GLM 5", line: "$0.60 / $2.20 per million tokens", agent: "opencode" },
            { id: "moonshotai/kimi-k3", name: "MoonshotAI: Kimi K3", line: "$0.60 / $2.50 per million tokens", agent: "opencode" },
            { id: "deepseek/deepseek-v4", name: "DeepSeek: DeepSeek V4", line: "$0.27 / $1.10 per million tokens", agent: "opencode" }] : [] },
      ].map((g) => (g.account === "chatgpt" && demoCodex.state !== "ready" ? { ...g, ...codexAccount(), plan: "", models: [] }
        : g.account === "gemini" && demoGemini.state !== "ready" ? { ...g, ...geminiAccount(), models: [] } : g)) }),
      codoh_open_folder: async () => ({ ok: true, folder: codoh.folders[0], git: { branch: "main", changed: 2 } }),
      codoh_folder: async (path) => ({ ok: true, git: path === WEATHER ? { branch: "fix/forecast-nan", changed: 2 } : null }),
      codoh_forget_folder: async (path) => { codoh.folders = codoh.folders.filter((f) => f.path !== path); return { ok: true }; },
      codoh_remove_project: async (path) => {
        const gone = Object.values(codoh.chats).filter((c) => c.folder === path);
        for (const c of gone) delete codoh.chats[c.id];
        codoh.folders = codoh.folders.filter((f) => f.path !== path);
        return { ok: true, chats: gone.length, stopped: gone.filter((c) => c.running).length };
      },
      codoh_new_chat: async (folder, account, model, mode) => {
        const id = `demo-${Date.now()}`;
        codoh.chats[id] = { id, title: "New chat", folder, agent: account === "chatgpt" ? "codex" : "claude", account: account || "claude", model: model || "", mode: mode || "ask", effort: "", created: Date.now() / 1000, updated: Date.now() / 1000, items: [], running: false, status: "" };
        return { ok: true, chat: summaryOf(codoh.chats[id]) };
      },
      codoh_chat: async (id, since) => {
        const chat = codoh.chats[id];
        if (!chat) return { ok: false, error: "That chat is gone." };
        return { ok: true, chat: summaryOf(chat), rev: codoh.rev, items: chat.items.filter((i) => !since || i.rev > since).map((i) => ({ ...i })),
          running: chat.running, status: chat.status, seconds: chat.running ? Date.now() / 1000 - chat.started : 0,
          queued: (chat.queue || []).map((q) => q.text), queue_items: (chat.queue || []).map((q) => ({ attachments: [], target: null, ...q })), paused: Boolean(chat.paused && (chat.queue || []).length) };
      },
      codoh_send: async (id, text, attachments, target, route) => {
        const chat = codoh.chats[id];
        const said = text;
        const at = /^\s*@(gpt|gpt-6\.2 sol|gpt-6\.2 mini|opus 5\.5|opus|sonnet 5\.5|sonnet|fable 5\.2|fable|haiku 5\.5|haiku)(?=\s|$)/i.exec(text);
        if (/^\s*@gpt(\s|$)/i.test(text)) {
          return { ok: false, error: "Which one: GPT-6.2 Sol (ChatGPT) or GPT-6.2 mini (ChatGPT)?", typed: "gpt", choices: [
            { account: "chatgpt", agent: "codex", model: "gpt-6.2", name: "GPT-6.2 Sol" }, { account: "chatgpt", agent: "codex", model: "gpt-6.2-mini", name: "GPT-6.2 mini" }] };
        }
        if (/^\s*@/.test(text) && !at) return { ok: false, error: `I don't know a model called ${text.trim().slice(1).split(" ")[0]}. Pick one from the list.`, typed: text.trim().slice(1).split(" ")[0] };
        if (chat.running) return demoRoute(chat, text, route || "");
        if (at) {
          const name = at[1].toLowerCase();
          const account = name.startsWith("gpt") ? "chatgpt" : "claude";
          const model = account === "chatgpt" ? (name.includes("mini") ? "gpt-6.2-mini" : "gpt-6.2") : name.split(" ")[0];
          if (account !== chat.account) chat.items.push(item("note", { text: `Now with ${account === "claude" ? "Claude" : "ChatGPT"}. It got a summary of this chat.` }));
          else if (model !== chat.model) chat.items.push(item("note", { text: `Now with ${at[1]}.` }));
          chat.account = account; chat.agent = account === "chatgpt" ? "codex" : "claude"; chat.model = model;
          text = text.slice(at[0].length).trim();
          if (!text) return { ok: true, chat: summaryOf(chat) };
        }
        chat.items.push(item("user", { text: said }));
        if (chat.title === "New chat") {
          // like Codoh: a quick name at once, then Abdoh's AI names it (story 235)
          chat.title = text.replace(/^(hi|hey|hello)\b[\s,!]*/i, "").replace(/^(can you|could you|please)\b\s*/i, "").slice(0, 48);
          chat.title = chat.title.charAt(0).toUpperCase() + chat.title.slice(1);
          chat.title_by = "quick";
          setTimeout(() => { if (chat.title_by === "quick") { chat.title = demoName(text); chat.title_by = "ai"; chat.updated = Date.now() / 1000; } }, 2200);
        }
        chat.updated = Date.now() / 1000;
        demoReply(chat, text);
        return { ok: true };
      },
      codoh_stop: async (id) => { demoStop(codoh.chats[id]); return { ok: true }; },
      codoh_answer: async (id, itemId, decision, answers) => {
        const chat = codoh.chats[id];
        const ask = chat.items.find((i) => i.id === itemId);
        ask.state = decision === "deny" ? "denied" : decision === "always" ? "always" : "allowed";
        touch(chat, ask);
        if (ask.tool === "AskUserQuestion") {
          ask.answers = answers || {};
          const picked = Object.values(ask.answers)[0] || "";
          chat.items.push(item("assistant", { by: byOf(chat), text: decision === "deny" ? "Okay, I'll pick the newest one myself." : `Got it: **${picked}**. Adding it now, the same way as the others.` }));
          chat.running = false; chat.status = "";
          return { ok: true };
        }
        if (decision !== "deny") {
          chat.status = "Editing src/settings.ts";
          setTimeout(() => {
            chat.items.push(tool("edit", "src/settings.ts", { diff: ask.diff }));
            chat.items.push(item("assistant", { by: byOf(chat), text: "Added a `theme` setting (`system`, `light` or `dark`). The toggle in the header switches it." }));
            chat.items.push(item("done", { seconds: 12 }));
            chat.running = false; chat.status = "";
          }, 700);
        } else {
          chat.items.push(item("assistant", { by: byOf(chat), text: "Okay, I left `settings.ts` as it is. How would you like the theme stored?" }));
          chat.running = false; chat.status = "";
        }
        return { ok: true };
      },
      codoh_configure: async (id, changes) => {
        const chat = codoh.chats[id];
        if (changes.model !== undefined) {
          const text = String(changes.model);
          const [account, model] = text.includes(":") ? [text.slice(0, text.indexOf(":")), text.slice(text.indexOf(":") + 1)] : [chat.account, text];
          const runner = account === "openrouter" ? ({ anthropic: "claude", openai: "codex" }[model.split("/")[0]] || "opencode")
            : { chatgpt: "codex", gemini: "antigravity" }[account] || "claude";
          const names = { claude: "Claude", chatgpt: "ChatGPT", gemini: "Gemini", openrouter: `${model} in ${{ claude: "Claude Code", codex: "Codex", opencode: "OpenCode" }[runner]}` };
          if (account !== chat.account || runner !== chat.agent) chat.items.push(item("note", { text: `Now with ${names[account]}. It got a summary of this chat.` }));
          chat.account = account; chat.agent = runner; chat.model = model;
        }
        if (changes.agent) {
          if (chat.account !== "openrouter") return { ok: false, error: "Only OpenRouter's models can run in another agent." };
          chat.agent = changes.agent;
          chat.items.push(item("note", { text: `Now with ${chat.model} in ${{ claude: "Claude Code", codex: "Codex", opencode: "OpenCode" }[changes.agent]}.` }));
        }
        if (changes.mode) chat.mode = changes.mode;
        if (changes.effort !== undefined) chat.effort = changes.effort;
        return { ok: true, chat: summaryOf(chat) };
      },
      codoh_steps_edit: async (id, n, changes) => {
        const card = codoh.chats[id].items.find((i) => i.kind === "steps");
        const step = card.run.steps[n];
        if (changes.task) step.task = changes.task;
        if (changes.kind) step.kind = changes.kind;
        if (changes.model) { const [account, model] = changes.model.split(":"); step.model = Object.values(M).find((m) => m.account === account && m.model === model) || { account, agent: account === "chatgpt" ? "codex" : "claude", model, name: model }; }
        if (changes.remove) card.run.steps.splice(n, 1);
        touch(codoh.chats[id], card);
        return { ok: true };
      },
      codoh_steps_action: async (id, action) => {
        const card = codoh.chats[id].items.find((i) => i.kind === "steps");
        card.run.state = { run: "running", cancel: "cancelled", stop: "stopped", retry: "running", skip: "running" }[action] || card.run.state;
        touch(codoh.chats[id], card);
        return { ok: true };
      },
      window_focused: async () => {},
      codoh_steps_at_once: async () => ({ ok: true }),
      codoh_rename: async (id, title) => { codoh.chats[id].title = title.trim(); codoh.chats[id].title_by = "user"; return { ok: true }; },
      codoh_name_with_ai: async (id) => {
        await new Promise((r) => setTimeout(r, 900));
        const chat = codoh.chats[id];
        const first = (chat.items.find((i) => i.kind === "user") || {}).text || "";
        chat.title = demoName(first); chat.title_by = "ai";
        return { ok: true, title: chat.title };
      },
      codoh_delete: async (id) => { delete codoh.chats[id]; return { ok: true }; },
      codoh_changes: async (folder, repo = "") => ({ ok: true, git: { branch: "fix/forecast-nan", changed: 2 },
        repo_git: { branch: "fix/forecast-nan", changed: 2 },
        repos: [{ rel: "", name: "weather-app", branch: "fix/forecast-nan", changed: 2 }],
        active_repo: repo || "",
        files: [
          { path: "src/forecast.ts", state: "changed", added: 5, removed: 2 },
          { path: "src/forecast.test.ts", state: "new", added: 24, removed: 0 },
        ] }),
      codoh_git: async (folder, repo, op, args = {}) => {
        // a little repository the operations change (story 238)
        const g = codoh.scm || (codoh.scm = {
          branch: "fix/forecast-nan", upstream: "origin/fix/forecast-nan", ahead: 2, behind: 1, detached: false,
          staged: [{ path: "src/forecast.test.ts", state: "added", code: "A", added: 24, removed: 0, orig: "" }],
          unstaged: [{ path: "src/forecast.ts", state: "changed", code: "M", added: 5, removed: 2, orig: "" },
            { path: "src/components/DayCard.tsx", state: "changed", code: "M", added: 3, removed: 1, orig: "" }],
          untracked: [{ path: "docs/forecast.md", state: "new", code: "U", added: 18, removed: 0 }],
          conflicts: [], remotes: ["origin"], state: "", has_commits: true,
          stashes: [{ ref: "stash@{0}", message: "On main: try a weekly view", time: Date.now() / 1000 - 86400 * 3 }],
          branches: ["fix/forecast-nan", "main", "feature/dark-mode"], kept: {},
        });
        const out = () => ({ ok: true, ...g, staged_total: g.staged.length, unstaged_total: g.unstaged.length, untracked_total: g.untracked.length, conflicts_total: g.conflicts.length });
        const take = (list, paths) => { const keep = []; const took = []; for (const f of list) (paths.includes(f.path) ? took : keep).push(f); list.splice(0, list.length, ...keep); return took; };
        const paths = args.all ? null : (args.paths || []);
        const pick = (list) => take(list, paths || list.map((f) => f.path));
        if (op === "status") return out();
        if (op === "log" || op === "show" || op === "commit_diff") return demoHistory(op, args);
        if (op === "stage") { for (const f of [...pick(g.unstaged), ...pick(g.untracked)]) if (!g.staged.some((x) => x.path === f.path)) g.staged.push({ ...f, state: f.state === "new" ? "added" : f.state, code: f.state === "new" ? "A" : f.code }); return { ok: true }; }
        if (op === "unstage") { for (const f of pick(g.staged)) (f.code === "A" ? g.untracked : g.unstaged).push({ ...f, state: f.code === "A" ? "new" : f.state }); return { ok: true }; }
        if (op === "discard") { const gone = [...pick(g.unstaged), ...pick(g.untracked)]; const key = `d${Date.now()}`; g.kept[key] = gone; return { ok: true, count: gone.length, undo: key }; }
        if (op === "undo_discard") { for (const f of g.kept[args.key] || []) (f.state === "new" ? g.untracked : g.unstaged).push(f); delete g.kept[args.key]; return { ok: true }; }
        if (op === "diff") return { ok: true, path: args.path, staged: !!args.staged, text: PATCH + "\n@@ -40,6 +43,8 @@ export function weekly(days: Day[]) {\n   const out = [];\n   for (const d of days) {\n+    if (d.high === null) continue;\n+    // a day without data stays out of the week's range\n     out.push(d);\n   }\n   return out;\n", hunks: 2 };
        if (op.startsWith("hunk_")) return { ok: true, undo: op === "hunk_discard" ? "h1" : "" };
        if (op === "ai_message") { await new Promise((r) => setTimeout(r, 1200)); return { ok: true, message: "fix(forecast): show empty days instead of NaN\n\nA day without readings gets null highs and lows, and the day card\nshows a dash for them." }; }
        if (op === "commit") { if (!g.staged.length && !args.all && !args.amend) return { ok: false, error: "nothing to commit", hint: "Stage a change first.", code: "empty" }; const n = (args.all ? [...pick(g.staged), ...pick(g.unstaged), ...pick(g.untracked)] : pick(g.staged)).length; if (!args.amend) g.ahead += 1; return { ok: true, commit: "4f9c2ab", subject: (args.message || "").split("\n")[0], files: n }; }
        if (op === "push") { if (g.behind) return { ok: false, error: " ! [rejected]        fix/forecast-nan -> fix/forecast-nan (fetch first)\nerror: failed to push some refs", hint: "Pull first, then push.", code: "behind" }; g.ahead = 0; return { ok: true, published: false, branch: g.branch }; }
        if (op === "pull") { g.behind = 0; return { ok: true }; }
        if (op === "fetch") return { ok: true };
        if (op === "branches") return { ok: true, local: g.branches.map((name, i) => ({ name, current: name === g.branch, upstream: `origin/${name}`, time: Date.now() / 1000 - i * 7200, commit: "4f9c2ab", subject: ["Fix NaN on empty days", "Release 1.4", "Dark mode: first try"][i] || "" })), remote: [{ name: "origin/release/1.5", tracked: false, time: Date.now() / 1000 - 3600, commit: "77aa0c1", subject: "Prepare 1.5" }] };
        if (op === "switch" || op === "create_branch") { const name = String(args.name || "").replace(/^origin\//, ""); if (!g.branches.includes(name)) g.branches.push(name); g.branch = name; return { ok: true, branch: name }; }
        if (op === "delete_branch") { g.branches = g.branches.filter((b) => b !== args.name); return { ok: true }; }
        if (op === "stash") { g.stashes.unshift({ ref: "stash@{0}", message: `On ${g.branch}: ${args.message || "WIP"}`, time: Date.now() / 1000 }); pick(g.unstaged); pick(g.untracked); return { ok: true }; }
        if (op === "stash_drop" || op === "stash_pop") { g.stashes.splice(Number(args.index), 1); return { ok: true }; }
        return { ok: true };
      },
      codoh_diff: async (folder, path) => ({ ok: true, diff: path.endsWith("test.ts")
        ? "--- /dev/null\n+++ b/src/forecast.test.ts\n@@ -0,0 +1,8 @@\n+import { dailySummary } from \"./forecast\";\n+\n+describe(\"dailySummary\", () => {\n+  it(\"copes with a day without data\", () => {\n+    expect(dailySummary([])).toEqual({ high: null, low: null, rain: 0 });\n+  });\n+});\n+"
        : PATCH }),
      codoh_tree: async (folder, rel = "") => {
        if (!rel) return { ok: true, path: "", entries: [
          { name: "src", path: "src", kind: "dir", state: "changed" },
          { name: "package.json", path: "package.json", kind: "file", size: 612, state: "" },
          { name: "README.md", path: "README.md", kind: "file", size: 1240, state: "" },
        ] };
        if (rel === "src") return { ok: true, path: "src", entries: [
          { name: "forecast.ts", path: "src/forecast.ts", kind: "file", size: 1120, state: "changed" },
          { name: "forecast.test.ts", path: "src/forecast.test.ts", kind: "file", size: 420, state: "new" },
        ] };
        return { ok: true, path: rel, entries: [] };
      },
      codoh_paths: async () => ({
        ok: true,
        folders: ["src/", "src/components/", "src/lib/", "tests/", "docs/", "public/"],
        files: ["README.md", "package.json", "tsconfig.json", "vite.config.ts", "src/forecast.ts", "src/forecast.test.ts",
          "src/main.ts", "src/components/DayCard.tsx", "src/components/WeekView.tsx", "src/components/Header.tsx",
          "src/lib/units.ts", "src/lib/fetchWeather.ts", "tests/daycard.test.tsx", "docs/architecture.md", "public/icon.svg"],
        states: { "src/forecast.ts": "changed", "src/forecast.test.ts": "new" },
      }),
      codoh_find_files: async (folder, query = "") => ({
        ok: true, query,
        files: [
          { name: "forecast.ts", path: "src/forecast.ts", kind: "file", state: "changed" },
          { name: "forecast.test.ts", path: "src/forecast.test.ts", kind: "file", state: "new" },
          { name: "package.json", path: "package.json", kind: "file", state: "" },
          { name: "README.md", path: "README.md", kind: "file", state: "" },
        ].filter((f) => !query || f.path.toLowerCase().includes(query.toLowerCase())),
      }),
      codoh_read_doc: async (folder, path) => ({ ok: true, path, truncated: false,
        text: path.toLowerCase().endsWith("readme.md") ? "# Weather app\n\n![Weather app icon](public/icon.svg) A small forecast for the next **seven days**, with hourly rain.\n\n## Getting started\n\n1. Install the packages\n   - `npm install`\n   - copy `.env.example` to `.env`\n2. Start it with `npm run dev`\n3. Open <http://localhost:5173> \u2014 see [the architecture](docs/architecture.md) for more.\n\n## How a day is summed up\n\n```mermaid\nflowchart LR\n  A[Hourly data] --> B{Any temperatures?}\n  B -- yes --> C[High and low]\n  B -- no --> D[Empty day card]\n```\n\nThe daily mean is $\\bar{t} = \\frac{1}{n}\\sum_{i=1}^{n} t_i$ over the hours that have a reading.\n\n| Field | Type | Empty day |\n|:------|:-----|----------:|\n| `high` | number | `null` |\n| `low` | number | `null` |\n| `rain` | hours | `0` |\n\n## To do\n\n- [x] Show empty days\n- [ ] Add a dark theme toggle\n- [ ] Weekly view\n\n> Data comes from Open-Meteo; see [their terms](https://open-meteo.com/en/terms).\n" : "# " + path.split("/").pop() + "\n\nNothing here yet." }),
      codoh_read_image: async () => ({ ok: true, url: "data:image/svg+xml;utf8," + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="22" height="22" viewBox="0 0 24 24"><circle cx="9" cy="9" r="5" fill="#f2a600"/><path d="M7 19h10a4 4 0 0 0 0-8 6 6 0 0 0-11 2 3 3 0 0 0 1 6z" fill="#8ab4f8"/></svg>') }),
      codoh_read_file: async (folder, path, line = 1) => ({
        ok: true, path, name: path.split("/").pop(), lang: path.endsWith(".ts") ? "ts" : "md",
        binary: false, size: 512, truncated: false, start: 1, end: 12, total: 12, focus: line || 1,
        lines: [
          "export interface Hour { temperature: number; rain: number; }",
          "export interface Day { high: number | null; low: number | null; rain: number; }",
          "",
          "export function dailySummary(hours: Hour[]): Day {",
          "  const temps = hours.map((h) => h.temperature);",
          "  if (!temps.length) {",
          "    return { high: null, low: null, rain: 0 };",
          "  }",
          "  const high = Math.max(...temps);",
          "  const low = Math.min(...temps);",
          "  const rain = hours.filter((h) => h.rain > 0.2).length;",
          "  return { high, low, rain };",
        ],
      }),
      codoh_term_list: async () => {
        codoh.terms = codoh.terms || [{ id: "t1", name: "Terminal 1", cwd: "weather-app", cwd_full: WEATHER, running: false, exit_code: 0 }];
        return { ok: true, terminals: codoh.terms, active_id: codoh.terms[0].id };
      },
      codoh_term_new: async (chatId, name) => {
        codoh.terms = codoh.terms || [{ id: "t1", name: "Terminal 1", cwd: "weather-app", cwd_full: WEATHER, running: false, exit_code: 0 }];
        codoh.termN = (codoh.termN || 1) + 1;
        const t = { id: `t${codoh.termN}`, name: name || `Terminal ${codoh.termN}`, cwd: "weather-app", cwd_full: WEATHER, running: false, exit_code: 0 };
        codoh.terms.push(t);
        return { ok: true, terminal: t, terminals: codoh.terms };
      },
      codoh_term_close: async (chatId, termId) => {
        codoh.terms = (codoh.terms || []).filter((t) => t.id !== termId);
        return { ok: true, closed: true, terminals: codoh.terms, active_id: codoh.terms[0] ? codoh.terms[0].id : "" };
      },
      codoh_term_run: async (chatId, command, termId) => ({ ok: true, running: false, term_id: termId || "t1", demoCommand: command }),
      codoh_term_poll: async (chatId, since, termId) => {
        codoh.terms = codoh.terms || [{ id: "t1", name: "Terminal 1", cwd: "weather-app", cwd_full: WEATHER, running: false, exit_code: 0 }];
        const active = codoh.terms.find((t) => t.id === termId) || codoh.terms[0];
        return { ok: true, id: active.id, term_id: active.id, name: active.name, rev: 1, seq: 1, cwd: active.cwd, cwd_full: active.cwd_full, running: false, command: "", exit_code: 0, lines: [], terminals: codoh.terms };
      },
      codoh_term_stop: async () => ({ ok: true, stopped: false }),
      codoh_term_clear: async () => ({ ok: true }),
      codoh_pick_files: async () => ({ ok: true, attachments: [{ id: "att1", name: "mockup.png", rel: "", kind: "image", size: 42000 }] }),
      codoh_attach_project_file: async (chatId, rel) => ({ ok: true, attachment: { id: `att-${Date.now()}`, name: rel.split("/").pop(), rel, path: rel, kind: "file", size: 1024 } }),
      codoh_attachment_view: async (chatId, id) => ({
        ok: true, name: "mockup.png", mime: "image/png", kind: "image", size: 42000,
        data: `data:image/svg+xml;utf8,${encodeURIComponent(demoMockup())}`,
      }),
      codoh_attachment_open: async () => ({ ok: true }),
      codoh_attach_data: async (chatId, name, data, mime) => ({ ok: true, attachment: { id: `att-${Date.now()}`, name: name || "pasted.png", rel: "", path: name || "pasted.png", kind: (mime || "").startsWith("image/") ? "image" : "file", size: Math.round((data || "").length * 0.75) } }),
      codoh_queue_remove: async (id, entry) => { const c = codoh.chats[id]; c.queue = (c.queue || []).filter((q) => q.id !== entry); return { ok: true }; },
      codoh_queue_clear: async (id) => { const c = codoh.chats[id]; c.queue = []; c.paused = false; return { ok: true }; },
      codoh_queue_hold: async (id, entry) => ({ ok: (codoh.chats[id].queue || []).some((x) => x.id === entry) }),
      codoh_queue_edit: async (id, entry, text) => { const q = (codoh.chats[id].queue || []).find((x) => x.id === entry); if (q) q.text = text; return { ok: Boolean(q) }; },
      codoh_queue_move: async (id, entry, index) => {
        const c = codoh.chats[id]; const q = c.queue.find((x) => x.id === entry);
        c.queue = c.queue.filter((x) => x !== q); c.queue.splice(Math.max(0, Math.min(index, c.queue.length)), 0, q); return { ok: true };
      },
      codoh_queue_send_now: async (id, entry) => {
        const c = codoh.chats[id]; const q = c.queue.find((x) => x.id === entry);
        c.queue = c.queue.filter((x) => x !== q); return demoRoute(c, q.text, "steer");
      },
      codoh_queue_resume: async (id) => {
        const c = codoh.chats[id]; c.paused = false;
        if (!c.queue.length) return { ok: true };
        const texts = c.queue.map((q) => q.text); c.queue = [];
        demoSendNow(c, texts.length > 1 ? `Here are my next messages, in order:\n${texts.map((t, n) => `${n + 1}. ${t}`).join("\n")}` : texts[0]);
        return { ok: true };
      },
      codoh_reroute: async (id, itemId, route) => {
        const c = codoh.chats[id]; const it = c.items.find((i) => i.id === itemId);
        if (!it) return { ok: false, error: "That one can't move anymore." };
        if (route === "after") { it.state = "queued"; touch(c, it); (c.queue = c.queue || []).push({ id: `q${++codoh.rev}`, text: it.text, route_by: "user" }); return { ok: true }; }
        if (!c.running) { it.state = "sent"; it.reaction = ""; touch(c, it); demoReply(c, it.text); return { ok: true }; }
        demoApply(c, it, route, "user");
        return { ok: true };
      },
      codoh_side_to_agent: async (id, cardId, how) => {
        const c = codoh.chats[id]; const card = c.items.find((i) => i.id === cardId); const q = c.items.find((i) => i.id === card.parent);
        card.sent = how; touch(c, card);
        return demoRoute(c, how === "tell" ? `(I asked «${q.text}» and was told: «${card.text}»)` : q.text, how === "tell" ? "steer" : "after");
      },
      codoh_dictate_start: async () => ({ ok: true }),
      codoh_dictate_text: async () => {
        const words = "Add unit tests for the forecast helper".split(" ");
        DEMO_DICTATION = Math.min(words.length, DEMO_DICTATION + 1);
        return { ok: true, text: words.slice(0, DEMO_DICTATION).join(" ") };
      },
      codoh_dictate_stop: async (cancel) => { DEMO_DICTATION = 0; return { ok: true, text: cancel ? "" : "Add unit tests for the forecast helper" }; },
      codoh_reveal: async () => true,
      codoh_open_editor: async () => ({ ok: true, editor: "VS Code" }),
      page_shown: async () => null,
      stop_watching: async () => { push("watch", null); return null; },
      toggle_control_mode: async () => { demoControl = !demoControl; push("control_mode", demoControl); return null; },
      stop_control_mode: async () => { demoControl = false; push("control_mode", false); return null; },
      claude_test: async () => ({ ok: true, reply: "OK", via: settings.claude.backend === "chatgpt" ? "ChatGPT" : "Claude Code" }),
      refresh_claude: async () => {},
      check_update: async () => (params.get("update")
        ? { available: true, current: "0.16.2", version: "0.16.3", url: "https://github.com", download: "https://github.com/Abdoh-Setup.exe" }
        : { available: false, current: "0.16.2" }),
      install_update: async () => {  // a download that goes up, then "installing"
        let percent = 0;
        const step = () => {
          percent = Math.min(100, percent + 17);
          push("update", percent < 100 ? { state: "downloading", version: "0.16.2", percent } : { state: "installing", version: "0.16.2", percent: 100 });
          if (percent < 100) setTimeout(step, 600);
        };
        setTimeout(step, 300);
        return { state: "downloading", version: "0.16.2", percent: 0 };
      },
      update_status: async () => ({ state: "idle" }),
      // Settings → Phone: ?phone=off | install | signin | share | https | ready (the default)
      phone_state: async () => demoPhone.state(),
      open_phone_file: async () => ({ ok: true }),
      show_phone_file: async () => ({ ok: true }),
      open_ai_picture: async () => ({ ok: true }),
      show_ai_picture: async () => ({ ok: true }),
      phone_share: async () => demoPhone.share(),
      phone_unshare: async () => ({ ok: true }),
      phone_pair: async () => ({ ok: true, url: "https://laptop.tail1234.ts.net/#pair=K7MX-2Q9P", code: "K7MX-2Q9P", minutes: 30,
        qr: '<svg viewBox="0 0 29 29" xmlns="http://www.w3.org/2000/svg"><rect width="29" height="29" fill="#fff"/><path fill="#111" d="M2 2h7v7H2zM20 2h7v7h-7zM2 20h7v7H2zM4 4v3h3V4zM22 4v3h3V4zM4 22v3h3v-3zM11 2h2v2h-2zM14 4h2v3h-2zM11 8h3v2h-3zM16 10h3v2h-3zM10 12h2v4h-2zM13 13h4v2h-4zM18 14h3v3h-3zM22 12h3v2h-3zM11 17h2v3h-2zM14 18h4v2h-4zM20 19h2v3h-2zM23 21h4v2h-4zM12 22h3v3h-3zM16 23h3v4h-3zM21 25h4v2h-4zM2 11h3v2H2zM6 13h3v3H6zM2 16h2v2H2z"/></svg>' }),
      mail_state: async () => ({ connected: demoMail.connected, address: demoMail.address, server: "imap.gmail.com", send_without_asking: settings.mail_send_without_asking || false }),
      mail_help: async (address) => (/@(gmail|googlemail)\.com$/i.test(address || "") ? { known: true, name: "Gmail", help: "https://myaccount.google.com/apppasswords" }
        : { known: false, name: "", help: "" }),
      mail_connect: async (address, password) => {
        if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(address || "")) return { ok: false, error: "That doesn't look like an email address." };
        if (!password) return { ok: false, error: "Paste the app password." };
        if (password.replace(/\s/g, "") === "wrong") return { ok: false, error: "The mail server didn't accept that. Check the address, and use an app password, not your usual password." };
        Object.assign(demoMail, { connected: true, address });
        return { ok: true, connected: true, address };
      },
      mail_disconnect: async () => { demoMail.connected = false; return { ok: true }; },
      google_state: async () => ({ set_up: true, connected: params.get("google") !== "off", email: "sam.example@gmail.com",
        missing: params.get("google") === "partial" ? "the calendar" : "", send_without_asking: settings.mail_send_without_asking || false }),
      google_connect: async () => ({ ok: true, url: "https://accounts.google.com/o/oauth2/v2/auth" }),
      google_progress: async () => ({ state: "done", error: "", warning: "" }),
      google_disconnect: async () => ({ ok: true, revoked: true }),
      google_send_without_asking: async (on) => { settings.mail_send_without_asking = on; return { ok: true }; },
      phone_forget_where: async (id) => { demoPhone.phones = demoPhone.phones.map((p) => (p.id === id ? { ...p, located: undefined } : p)); return { ok: true, phones: demoPhone.phones }; },
      phone_remove: async (id) => { demoPhone.phones = demoPhone.phones.filter((p) => p.id !== id); return { ok: true, phones: demoPhone.phones }; },
      open_power_settings: async () => {},
      // Abdoh's Private Browser & Routines (?demo)
      browser_status: async () => ({ enabled: true, interactive_open: false, busy: false, channel: "msedge", sites: demoBrowser.sites.length }),
      browser_open: async (url) => {
        if (url && !demoBrowser.sites.some((s) => s.url.includes(url))) {
          demoBrowser.sites.push({ id: `s-${Date.now()}`, name: url.replace(/^https?:\/\//, "").split("/")[0], url: url.startsWith("http") ? url : `https://${url}`, trust: "read_only", login_status: "ok" });
        }
        return { ok: true, status: { enabled: true, interactive_open: true, busy: false, channel: "msedge", sites: demoBrowser.sites.length } };
      },
      browser_sites: async () => demoBrowser.sites.map((s) => ({ ...s })),
      browser_set_trust: async (id, trust) => {
        demoBrowser.sites = demoBrowser.sites.map((s) => (s.id === id ? { ...s, trust } : s));
        return { ok: true };
      },
      browser_clear_session: async (id) => {
        demoBrowser.sites = demoBrowser.sites.map((s) => (s.id === id ? { ...s, login_status: "needs_login" } : s));
        return { ok: true };
      },
      browser_rename_site: async (id, name) => {
        demoBrowser.sites = demoBrowser.sites.map((s) => (s.id === id ? { ...s, name } : s));
        return { ok: true };
      },
      browser_remove_site: async (id) => {
        demoBrowser.sites = demoBrowser.sites.filter((s) => s.id !== id);
        return { ok: true };
      },
      routines_list: async () => demoBrowser.routines.map((r) => ({ ...r })),
      routine_add: async (what, schedule, sources, name) => {
        const r = { id: `r-${Date.now()}`, name: name || what, what, mode: "ongoing", schedule: schedule || "every 2h", sources: sources || [], status: "active", last_summary: "Scheduled" };
        demoBrowser.routines.push(r);
        return { ok: true, routine: r };
      },
      routine_run: async () => ({ ok: true }),
      routine_schedules: async () => [
        ["every 15m", "Every 15 minutes"], ["every 30m", "Every 30 minutes"], ["every 1h", "Every hour"], ["every 2h", "Every 2 hours"],
        ["every 4h", "Every 4 hours"], ["every 6h", "Every 6 hours"], ["every 12h", "Every 12 hours"], ["daily 08:00", "Every day at 08:00"],
        ["daily 20:00", "Every day at 20:00"], ["weekdays 08:00", "Weekdays at 08:00"], ["every 2d", "Every 2 days"], ["every 7d", "Every week"],
      ].map(([value, label]) => ({ value, label })),
      routine_edit: async (id, changes) => {
        const words = { "every 3 hours": ["every 3h", "Every 3 hours"], "twice a day": ["every 12h", "Every 12 hours"] };
        const r = demoBrowser.routines.find((x) => x.id === id);
        if (!r) return { ok: false, error: "No such routine." };
        if (changes.schedule !== undefined) {
          const known = words[String(changes.schedule).toLowerCase()] || [changes.schedule, changes.schedule];
          r.schedule = known[0]; r.schedule_label = known[1];
        }
        for (const k of ["name", "what", "notes", "save_to"]) if (changes[k] !== undefined) r[k] = changes[k];
        return { ok: true, routine: { ...r } };
      },
      routine_pick_folder: async () => "D:\\Uni\\Sheets",
      routine_pause: async (id) => {
        demoBrowser.routines = demoBrowser.routines.map((r) => (r.id === id ? { ...r, status: "paused" } : r));
        return { ok: true };
      },
      routine_resume: async (id) => {
        demoBrowser.routines = demoBrowser.routines.map((r) => (r.id === id ? { ...r, status: "active" } : r));
        return { ok: true };
      },
      routine_delete: async (id) => {
        demoBrowser.routines = demoBrowser.routines.filter((r) => r.id !== id);
        return { ok: true };
      },
      browser_deadlines: async () => demoBrowser.deadlines.map((d) => ({ ...d })),
      browser_pending_approval: async () => null,
      browser_approve: async () => ({ ok: true }),
      browser_install: async () => ({ ok: true, started: false }),
    };
  }

  /* The demo's Browser & Routines page (Epic 16). */
  const demoBrowser = {
    sites: [
      { id: "cms-sic", name: "Saarland CMS (SIC)", url: "https://cms.sic.saarland/", trust: "read_only", login_status: "ok" },
      { id: "cms-cispa", name: "CISPA CMS", url: "https://cms.cispa.saarland/", trust: "read_only", login_status: "ok" },
      { id: "moodle", name: "University Moodle", url: "https://moodle.uni-saarland.de/", trust: "ask_first", login_status: "needs_login" },
    ],
    routines: [
      { id: "r-cms", name: "Saarland CMS Deadlines & Sheets", what: "Check all enrolled CMS courses for new exercise sheets, deadlines, and announcements", mode: "ongoing", schedule: "every 2h", schedule_label: "Every 2 hours", sources: ["browser:cms-sic"], status: "active", last_summary: "Checked 14 min ago · 3 upcoming deadlines", notes: "If there's a new exercise sheet, download it.", save_to: "D:\\Uni\\Sheets" },
      { id: "r-moodle", name: "Moodle Announcements", what: "Watch Moodle forums for exam announcements", mode: "ongoing", schedule: "daily 08:00", schedule_label: "Every day at 08:00", sources: ["browser:moodle"], status: "needs_login", last_summary: "Paused: sign in again" },
    ],
    deadlines: [
      { routine_id: "r-cms", routine_name: "Saarland CMS", id: "d1", course: "Machine Learning", title: "Exercise Sheet 5", due_at: new Date(Date.now() + 18 * 3600e3).toISOString(), hours_left: 18, url: "https://cms.sic.saarland/ml/sheet5" },
      { routine_id: "r-cms", routine_name: "Saarland CMS", id: "d2", course: "Algorithms & Data Structures", title: "Programming Assignment 3", due_at: new Date(Date.now() + 42 * 3600e3).toISOString(), hours_left: 42, url: "https://cms.sic.saarland/ads/pa3" },
      { routine_id: "r-cms", routine_name: "Saarland CMS", id: "d3", course: "Systems Security", title: "Lab Report 2", due_at: new Date(Date.now() + 110 * 3600e3).toISOString(), hours_left: 110, url: "https://cms.cispa.saarland/syssec/lab2" },
    ],
  };

  /* The demo's Settings → Email: ?mail=off. */
  const demoMail = { connected: params.get("mail") !== "off", address: "sam.example@gmail.com" };

  /* The demo's Settings → Phone. */
  const demoPhone = {
    stage: params.get("phone") || "ready",
    phones: [{ id: "a1", name: "iPhone", added: Date.now() / 1000 - 86400 * 3, seen: Date.now() / 1000 - 300, located: Date.now() / 1000 - 7200 }],
    state() {
      const s = this.stage;
      const order = ["off", "install", "signin", "share", "https", "ready"];
      const at = order.indexOf(s);
      return {
        on: s !== "off", running: s !== "off", port: 47811, error: "", download: "https://tailscale.com/download",
        phones: s === "off" || at >= 5 ? this.phones : [],
        tailscale: { installed: at >= 2, running: at >= 3, signed_in: at >= 3, https: at >= 5, shared: at >= 5,
          address: at >= 3 ? "https://laptop.tail1234.ts.net" : "", error: "" },
      };
    },
    share() {
      if (this.stage === "share") { this.stage = "https"; return { ok: false, link: "https://login.tailscale.com/f/serve?node=demo" }; }
      this.stage = "ready";
      return { ok: true };
    },
  };

  /* ?demo=empty: a new install, with nothing made yet and the values Python sends as null
     (scripts/check_pages.py looks for "null" or "undefined" on every page with it). */
  function emptyDemo(api) {
    const none = async () => ({ ok: true });
    return {
      ...api,
      commands: async () => ({ ok: true, commands: [], templates: [] }),
      modes: async () => ({ ok: true, modes: [], templates: [], current: null, displays: [], outputs: [], icons: {}, roles: [] }),
      roles: async () => ({ ok: true, roles: [], suggestions: [], current: null }),
      memory: async () => ({ ok: true, entries: [], max_entries: 60, max_chars: 4000, chars: 0 }),
      conversations: async () => ({ days: [], keep_days: 7, since: "", since_date: "" }),
      displays: async () => ({ displays: [] }),
      lamps: async () => ({ lamps: [], options: { colours: [], whites: [], scenes: [] } }),
      lamp_states: async () => ({ options: { colours: [], whites: [], scenes: [] }, lamps: [] }),
      codoh_state: async () => ({ folders: [], chats: [], accounts: { claude: { ready: false, plan: "", why: "Claude Code isn't installed." }, chatgpt: { ready: false, plan: "", why: "Set up Codex for your ChatGPT plan: Settings → AI → ChatGPT plan → Coding in Codoh.", setup: "missing" },
        gemini: { ready: false, plan: "", why: "Set up Antigravity for your Gemini plan: Settings → AI → Gemini plan.", setup: "missing" } },
        default_account: "claude", limited_until: 0, limited_text: "" }),
      codoh_models: async () => ({ accounts: [
        { account: "claude", agent: "claude", name: "Claude", plan: "", ready: false, why: "Claude Code isn't installed.", error: "", models: [] },
        { account: "chatgpt", agent: "codex", name: "ChatGPT", plan: "", ready: false, why: "Set up Codex for your ChatGPT plan: Settings → AI → ChatGPT plan → Coding in Codoh.", error: "", setup: "missing", models: [] },
        { account: "gemini", agent: "antigravity", name: "Gemini", plan: "", ready: false, why: "Set up Antigravity for your Gemini plan: Settings → AI → Gemini plan.", error: "", setup: "missing", models: [] },
        { account: "openrouter", agent: "opencode", name: "OpenRouter", plan: "", ready: false, why: "Add an OpenRouter key in Settings → AI to use OpenRouter's models in Codoh.", error: "", search: true, models: [] }] }),
      mic_volume: async () => ({ ok: false }),
      phone_state: async () => ({ on: false, running: false, port: 47811, error: "", download: "", phones: [], tailscale: { installed: false, running: false, signed_in: false, https: false, shared: false, address: "", error: "" } }),
      logs: async () => ({ ok: true, entries: [], total: 0, problems: 0, path: "" }),
      claude_status: async () => ({ installed: false, signed_in: false, plan: "", method: "", has_api_key: false, api_key_source: "", has_openrouter_key: false,
        openrouter_key_source: "", has_gemini_key: false, gemini_key_source: "", gemini: { state: "missing", error: "", version: "", note: "" },
        gemini_model: "", gemini_key_model: "gemini-flash-latest",
        health: {}, order: null, present: null, openrouter_model: null, backend: "auto", using: null, connected: false,
        chatgpt: { connected: false, email: null, plan_usage: false, model: null }, summary: "Not connected." }),
      connectors: async () => ({ available: false, reason: "Connectors need Claude Code (your Claude account)." }),
      browser_status: async () => ({ enabled: false, interactive_open: false, busy: false, channel: "msedge", sites: 0 }),
      browser_sites: async () => [],
      routines_list: async () => [],
      browser_deadlines: async () => [],
      stop_watching: none,
      toggle_control_mode: none,
      stop_control_mode: none,
    };
  }

  const ready = new Promise((resolve) => {
    if (params.has("demo")) return resolve(params.get("demo") === "empty" ? emptyDemo(demoApi()) : demoApi());
    const api = () => window.pywebview && window.pywebview.api;
    if (api() && api().boot) return resolve(api());
    window.addEventListener("pywebviewready", () => resolve(api()));
  });

  return { ready };
})();
