/* The bridge to Abdoh: pywebview's js_api inside the app, or (with ?demo in the address) a demo
   with made-up data, so the page can be designed and screenshotted in a normal browser. */
"use strict";

const Bridge = (() => {
  const params = new URLSearchParams(location.search);

  function demoApi() {
    const queue = [];
    const push = (kind, value) => queue.push([kind, value]);
    // your layout (abdoh_core/layout.py): ?layout={"place": {...}} starts with one
    const DEMO_WAKE = (() => {
      const soon = new Date(Date.now() + 86400000).toISOString().slice(0, 10);
      const usual = { how: "ring", music: "", say: "", loud: false, days: [], then: [], where: "both", snooze: true, check: false, give_up: 30, pause: 60, awake: false, state: "set", text: "", date: soon };
      let items = [{ ...usual, id: "w1", clock: "07:00", days: [0, 1, 2, 3, 4], how: "music", music: "upbeat jazz", then: ["Tell me the weather and my day"], check: true },
        { ...usual, id: "w2", clock: "21:30", text: "take your pills", snooze: false }];
      return async (what, id = "", fields = {}) => {
        if (what === "list") return { ok: true, items, usual: ["Tell me the weather and my day"], way: { how: "music", music: "upbeat jazz", loud: false }, name: "Mo", trying: false, phones: 1 };
        if (what === "cancel") items = items.filter((i) => i.id !== id);
        if (what === "skip") return { ok: true, said: "Okay, I'll skip that one." };
        if (what === "save") {
          const old = items.find((i) => i.id === id);
          const item = { ...usual, id: `w${Date.now()}`, ...old, ...fields };
          items = [...items.filter((i) => i !== old), item];
          return { ok: true, id: item.id, said: `I'll call you at ${item.clock}.`, notes: old ? [] : ["The sound is off or low: I'll turn it up for the call and back afterwards."], sleeps: !old };
        }
        return { ok: true };
      };
    })();
    let demoTimers = [{ id: "t1", kind: "timer", text: "Pasta", at: Date.now() / 1000 + 512 }, { id: "r1", kind: "reminder", text: "Call Lina", at: Date.now() / 1000 + 5400 }];
    let demoPages = null;  // your pages (demopages.js)
    const demoKeys = { own: {}, everywhere: [{ id: "talk", group: "In every app", label: "Talk to Abdoh, or stop it", keys: ["ctrl+alt+space"], usual: ["ctrl+alt+space"] },
      { id: "quick", group: "In every app", label: "Type to Abdoh, over any app", keys: [], usual: [], suggest: "ctrl+shift+space" }] };
    const keysOf = (s) => (typeof demoKeys.own[s.id] === "string" ? [demoKeys.own[s.id]].filter(Boolean) : s.usual);
    const demoShortcut = (id, keys, sure, fresh) => {  // as abdoh_core/shortcuts.py, in short
      const [kind, name] = id.split(":"), all = [...demoKeys.everywhere, ...Keys.list()];
      const one = all.find((s) => s.id === id) || { id, group: `Your ${kind}s`, label: kind === "mode" ? `${name} mode` : name, keys: [], usual: [] }, wanted = keys === null ? one.usual : [keys].filter(Boolean);
      if (/^ctrl\+[cvxaz]$/.test(keys || "")) return { ok: false, error: `${Keys.words(keys)} is for text: copy, paste, undo.` };
      const other = all.find((s) => s.id !== id && (s.group === "Settings") === (one.group === "Settings") && keysOf(s).some((k) => wanted.includes(k)));
      if (other && !sure) return { ok: false, ask: `${Keys.words(wanted[0])} is “${other.label}”. Use it for this instead?` };
      if (fresh) return { ok: true };
      if (other) demoKeys.own[other.id] = "";
      if (name && !all.includes(one)) demoKeys.everywhere.push(one);
      if (keys === null) delete demoKeys.own[id]; else demoKeys.own[id] = keys;
      for (const s of demoKeys.everywhere) s.keys = keysOf(s);
      demoKeys.everywhere = demoKeys.everywhere.filter((s) => !s.id.includes(":") || s.keys.length);
      return { ok: true, own: { ...demoKeys.own }, everywhere: demoKeys.everywhere };
    };
    let demoLayout = { turn: 0, places: JSON.parse(params.get("layout") || "{}") };
    let paused = false;
    let demoControl = false;
    const settings = {
      wake_words: ["abdoh", "hey abdoh", "ya abdoh"], wake_word_aliases: ["abdo", "abdul"],
      wake_word_model: "models/hey_abdoh.onnx", wake_word_threshold: 0.5, wake_word_voice_threshold: 0.5, hotkey: "ctrl+alt+space",
      whisper_model: "small", languages: ["en"], speech_engine: "auto", arabic_speech: "whisper", has_munsit_key: false, match_threshold: 85,
      silence_seconds: 0.6, max_record_seconds: 10, follow_up_seconds: 6, lesson_listen_seconds: 120, side_talk: "smart", browser_without_asking: true, show_not_for_me: true, watch_seconds: 5, watch_minutes: 20, watch_live: true, draw_on_screen: true, ink_color: "cyan", ink_seconds: 15, speech_model: "", memory: true, keep_conversations: true, conversation_days: 7, day_summaries: true, summary_days: 365, think_ahead: true, reminded_by_itself: true, learn_from_days: true, browser_hand_over: true, use_gpu: true, reminders_to_phone: true, quiet_hours_on: true, quiet_hours: "23:00-07:30", calendar_heads_up_minutes: 10, morning_brief: "08:00", morning_brief_spoken: false, confirm_actions: "sound", wake_word_interrupts: true, wake_during_calls: true, speak_during_calls: true, watching_in_calls: "listen", keep_unclear_clips: false, voice_interrupts: true, voice_interrupt_sensitivity: "medium", duck_others: true, duck_percent: 30, wake_media_action: "pause", wake_call_action: "duck", tts_engine: "piper", piper_voice_en: "en_US-lessac-medium", piper_voice_de: "de_DE-thorsten-medium", piper_voice_ar: "ar_JO-kareem-medium", tts_rate: 175, tts_voice: "", mic_device: "",
      allow_run: false, allow_power: true, phone_control: false, check_updates: true, dates_with_ai: true, theme: "system", setup_done: true, log_file: "~/.abdoh/abdoh.log",
      has_api_key: false,
      claude: {
        backend: "auto", code_path: "", code_model: "", model: "claude-opus-5-5", max_tokens: 4000,
        effort: "low", allow_web: true, allow_files: true, allow_screen: true, allow_control: true, allow_self_edit: true, allow_pages: true, allow_logs: true,
        actions: ["open_url", "open_app", "play_youtube", "media", "timer", "volume", "brightness", "app_volume", "remind", "note", "mode", "displays", "audio_output", "dark_mode", "lamp", "window"], folders: [], connectors: ["Gmail", "Google Calendar"],
        instructions: "", timeout_seconds: 120, followup_seconds: 60, listen_after_question: true,
        translate_target: "English", voice_reply_max_sentences: 4, chatgpt_model: "", gemini_model: "", gemini_key_model: "gemini-flash-latest", fallback: true,
        order: ["code", "chatgpt", "gemini", "api", "openrouter", "gemini_key"],
      },
    };
    // Connectors (story 296)
    const DEMO_CATALOG = [
      { id: "github", name: "GitHub", about: "Commits, issues and pull requests in your repositories.", sign_in: "token", needs_url: false,
        link: "https://github.com/settings/personal-access-tokens/new", link_text: "Make a token on GitHub", example: "What did Sara push to my app repo today?", color: "#24292f",
        steps: ["Open GitHub's page for a new fine-grained token (the button below).", "Name it Abdoh, choose when it expires and which repositories Abdoh may read.",
          "Under Repository permissions, set Contents, Issues, Pull requests and Metadata to Read-only.", "Press Generate token, copy it and paste it here."] },
      { id: "notion", name: "Notion", about: "Your pages, notes, to-do lists and databases.", sign_in: "oauth", example: "Add “call the bank” to my Notion to-dos.", color: "#191919", steps: [] },
      { id: "todoist", name: "Todoist", about: "Your tasks and projects.", sign_in: "oauth", example: "Add milk to my shopping list.", color: "#e44332", steps: [] },
      { id: "linear", name: "Linear", about: "Issues and projects, if you track your work in Linear.", sign_in: "oauth", example: "What's assigned to me this week?", color: "#5e6ad2", steps: [] },
      { id: "home-assistant", name: "Home Assistant", about: "Your whole smart home: lights, heating, locks and scenes.", sign_in: "token", needs_url: true,
        url_hint: "http://homeassistant.local:8123", link: "https://www.home-assistant.io/integrations/mcp_server/", link_text: "Home Assistant's guide", example: "Is the front door locked?", color: "#18bcf2",
        steps: ["In Home Assistant, add the “Model Context Protocol Server” integration (Settings → Devices & services → Add integration).",
          "Open your profile → Security → Long-lived access tokens → Create token, and name it Abdoh.", "Paste your Home Assistant's address and the token here."] },
      { id: "zapier", name: "Zapier", about: "Thousands of apps without a connector of their own (Outlook, Spotify, …), through the actions you pick at Zapier.", sign_in: "oauth",
        link: "https://mcp.zapier.com", link_text: "Choose the actions at Zapier", example: "Add this to my Outlook calendar.", color: "#ff4f00", steps: [] },
      { id: "linkedin", name: "LinkedIn", about: "Post, comment and react as you, through LinkedIn's official API. Reading posts needs Abdoh's browser.", sign_in: "app",
        link: "https://www.linkedin.com/developers/apps/new", link_text: "Make an app on LinkedIn", copy: "http://localhost:47813/callback", example: "Post on LinkedIn that my app is out.", color: "#0a66c2",
        steps: ["Make an app on LinkedIn (the button below) and name it Abdoh. It asks for a LinkedIn Page: pick yours, or create one there.",
          "Under Products, add “Share on LinkedIn” and “Sign In with LinkedIn using OpenID Connect”.", "Under Auth, add the redirect URL below.",
          "Copy the Client ID and the Client Secret from there and paste them here."] },
    ];
    const demoSignIn = {};
    const DEMO_OWNER = { name: "owner", type: "string", needed: true, pick: true, about: "Repository owner." };
    const DEMO_REPO = { name: "repo", type: "string", needed: true, pick: true, about: "Repository name." };
    const DEMO_REPOS = [["sara-dev", "abdoh-app", "The phone app.", true], ["sara-dev", "dotfiles", "", false], ["sara-dev", "thesis", "LaTeX and figures.", true],
      ["sara-dev", "recipes", "Family recipes, as Markdown.", false], ["acme", "website", "acme.com", false]];
    const demoConnector = (id, name, color, tools, changes, more = {}) => ({
      id, kind: DEMO_CATALOG.some((k) => k.id === id) ? id : "custom", name, color, about: "", sign_in: "oauth", host: `mcp.${id}.com`,
      on: true, permission: "ask", status: "connected", status_text: "Connected", error: "", checked_at: Date.now() / 1000 - 1800,
      tools, changes, tool_names: [], waiting: false, readonly_header: false, ...more });
    let demoConnectors = params.get("connectors") === "none" ? [] : [
      demoConnector("github", "GitHub", "#24292f", 31, 0, { sign_in: "token", host: "api.githubcopilot.com", permission: "read only", readonly_header: true,
        watchable: [{ name: "list_commits", description: "Get the list of commits of a branch in a repository.", args: "owner* (string), repo* (string), sha (string), author (string)",
          fields: [DEMO_OWNER, DEMO_REPO, { name: "sha", type: "string", needed: false, about: "Commit SHA, branch or tag name to list commits of." },
            { name: "author", type: "string", needed: false, about: "Author username or email address to filter commits by." }] },
          { name: "list_pull_requests", description: "List pull requests in a repository.", args: "owner* (string), repo* (string), state (string)",
            fields: [DEMO_OWNER, DEMO_REPO, { name: "state", type: "string", needed: false, choices: ["open", "closed", "all"], about: "Filter by state." }] },
          { name: "list_issues", description: "List issues in a repository.", args: "owner* (string), repo* (string), state (string), labels (array)",
            fields: [DEMO_OWNER, DEMO_REPO, { name: "state", type: "string", needed: false, choices: ["OPEN", "CLOSED"] },
              { name: "labels", type: "array", needed: false, about: "Filter by labels." }] }] }),
      demoConnector("notion", "Notion", "#191919", 14, 6, { host: "mcp.notion.com", checked_at: Date.now() / 1000 - 7200 }),
      demoConnector("todoist", "Todoist", "#e44332", 22, 15, { host: "ai.todoist.net", status: "sign in", status_text: "Sign in again", error: "Sign in again.", checked_at: Date.now() / 1000 - 86400 * 2 }),
    ];
    const demoConnectorsView = () => ({
      connected: demoConnectors,
      catalog: DEMO_CATALOG.map((k) => ({ ...k, added: demoConnectors.some((c) => c.kind === k.id) })),
      permissions: { "read only": "Read only", ask: "Ask before changes", allow: "Allow changes" },
    });
    // Work going on in the background (story 187)
    let demoJobs = [{ id: "j1", title: "the SSD analysis", status: "running", step: "Running a command", seconds: 140, phone: "" }];
    // Things Abdoh keeps an eye on (story 191)
    let demoWatching = [{ id: "w1", what: "the RTX 5070 under 500 euros", every: "6 hours", checks: 3, last: "549 euros at Alternate, still too much." }];
    // Chat apps (ABDOH_EPIC_25.md, stories 319-324): ?chats=linking shows WhatsApp's QR, ?away an away period
    const DEMO_QR = "data:image/svg+xml," + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 29 29" shape-rendering="crispEdges"><rect width="29" height="29" fill="#fff"/><path d="M1 1h7v7H1zM21 1h7v7h-7zM1 21h7v7H1z" fill="none" stroke="#111" stroke-width="1"/><path d="M3 3h3v3H3zM23 3h3v3h-3zM3 23h3v3H3zM10 2h2v2h-2zM13 5h3v2h-3zM10 10h4v3h-4zM16 10h2v6h-2zM20 12h4v2h-4zM11 16h3v4h-3zM19 18h3v3h-3zM23 22h3v4h-3zM14 23h4v3h-4z" fill="#111"/></svg>');
    const demoChat = (id, name, linked, status, permission = "ask") => ({ id, name, status, linked, permission, understood: linked,
      words: { off: "Not linked", linking: "Linking…", linked: "Linked", phone: "Needs your phone" }[status],
      permissions: { read: "Read only", ask: "Ask before sending", send: "Send without asking" },
      risk: `Abdoh reads and types in ${name} Web for you, in its own browser. ${name} doesn't allow programs to use its web page, so there's a small risk ${name} limits or bans the account. Abdoh acts like a person would (one message at a time, nothing in bulk), which keeps the risk low, but it isn't zero.`,
      qr: status === "linking" ? DEMO_QR : "", available: true });
    let demoChats = [demoChat("whatsapp", "WhatsApp", params.get("chats") !== "linking", params.get("chats") === "linking" ? "linking" : "linked"),
      demoChat("telegram", "Telegram", false, "off")];
    let demoAway = params.has("away") ? { text: "I'm out, I'll answer later.", until: Date.now() / 1000 + 7200, when: "until 18:00", audience: "contacts",
      audience_words: "only your contacts", apps: ["WhatsApp"], answered: ["Sara", "Omar", "Lina"], count: 3 } : null;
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
      push("claude", params.get("ai") === "none"  // ?ai=none: nobody can answer
        ? { name: "the AI", label: "AI", status: "not connected", trouble: "No AI is connected yet." }
        : params.get("ai") === "chatgpt"  // ?ai=chatgpt: ChatGPT answers
        ? { name: "ChatGPT", label: "ChatGPT", status: "your plan (gpt-5.1)" }
        : { name: "Claude", label: "Claude", status: "Pro subscription (Claude Code)" });
      push("wake", "openWakeWord (hey_abdoh)");
      push("status", "Listening");
      if (params.has("watch")) push("watch", params.get("watch") === "tips"
        ? { goal: "shopping for headphones on Amazon", suggest: true }
        : { goal: "filling in the tax form; tell them when a field is wrong", suggest: false });
    }, 250);
    /* What starts by itself (abdoh/starts.py); ?started: one just did. */
    const startText = (w) => (w.kind === "time" ? `${{ daily: "every day", weekdays: "on weekdays", weekends: "on weekends" }[w.at.split(" ")[0]]} at ${w.at.split(" ")[1]}`
      : w.kind === "app" ? `when ${w.app} opens${w.until_closed ? ", until it closes" : ""}` : `when ${w.name || "another screen"} is ${w.gone ? "disconnected" : "connected"}`);
    let starts = params.has("empty") ? [] : [
      { id: "s1", kind: "mode", name: "Work", on: true, when: { kind: "app", app: "Visual Studio Code", until_closed: true } },
      { id: "s2", kind: "command", name: "Good morning", on: true, when: { kind: "time", at: "weekdays 07:30" } },
      { id: "s3", kind: "mode", name: "Movie", on: false, when: { kind: "screen", id: "tv", name: "TV" } },
    ].map((s) => ({ ...s, text: startText(s.when) }));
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
    let demoAhead = [{ date: new Date(Date.now() + 12 * 86400000).toISOString().slice(0, 10), text: "Their maths exam, in room 204.", from: "2026-11-23" }];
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
      "2026-11-24": { label: "Yesterday", headline: "A DFA for divisibility by 3, and a movie evening", summary: "- You prepared for the exam in theoretical computer science: a **DFA for binary numbers divisible by 3**, whose state is the remainder so far (3 states: 0, 1, 2; 0 accepts).\n- Movie mode in the evening: the lamps dimmed, the music off.\n- Still open: the same for divisible by 5.", exchanges: [
        { at: "20:41", you: "Show me a DFA for binary numbers divisible by 3", abdoh: "The state is the remainder so far: reading a bit doubles it and adds the bit.", role: "Theoretical CS professor",
          board: "## Divisible by 3\n```dot\ndigraph { rankdir=LR; q0 [shape=doublecircle]; q0 -> q0 [label=0]; q0 -> q1 [label=1]; q1 -> q2 [label=0]; q1 -> q0 [label=1]; q2 -> q1 [label=0]; q2 -> q2 [label=1]; }\n```" },
        { at: "21:10", you: "movie mode", abdoh: "Done.", mode: "Movie" },
      ] },
      "2026-11-21": { label: "Saturday 21 November", headline: "Pizza, and a present for Lina", summary: "- A reminder for the pizza.\n- Ideas for Lina's birthday on 2 December: you liked the **pottery class** (45 euros) best.", exchanges: [
        { at: "11:00", you: "Remind me in 20 minutes to take the pizza out", abdoh: "I'll remind you at 11:20." },
      ] },
    };
    // Days whose words are gone by now: only their summaries
    for (const [date, label, headline, summary] of [
      ["2026-11-14", "Saturday 14 November", "Two lamps for the desk", "- You compared Hue and WiZ and picked **two WiZ E27, warm white, 11 euros each**.\n- Still open: one for the hallway."],
      ["2026-11-09", "Monday 9 November", "The photos moved to the new drive", "- 214 GB of photos are on the Samsung T7 now; it took two hours.\n- The folder 2019 had 31 duplicates: deleted."],
      ["2026-10-30", "Friday 30 October", "Flights to Lisbon, and a packing list", "- The cheapest: **TAP on Sunday 3 May at 7:40, 89 euros**, back on 9 May for 74 euros. Ryanair 61 euros, but it lands at night.\n- You wait for your holidays before you book.\n- The packing list is in your notes."],
      ["2026-10-22", "Thursday 22 October", "The seminar talk: outline and slides", "- The outline: motivation, the model, two examples, open questions.\n- 12 slides, saved in Documents."],
      ["2026-10-14", "Wednesday 14 October", "A name for the cat", "- You went through names and picked **Miso**; Olive was second."],
      ["2026-10-03", "Saturday 3 October", "Bread, and the bicycle's brakes", "- Sourdough: 500 g flour, 350 g water, 100 g starter, 10 g salt; 230 degrees for 45 minutes.\n- The brakes: new pads fit, B01S."],
    ]) demoTalks[date] = { label, headline, summary, exchanges: [] };
    /* Settings → Advanced: the speech models (abdoh/models.py) and a pretend download. */
    const demoModels = [
      { id: "parakeet-v3", name: "Parakeet v3", line: "English, German and 23 more European languages. The most accurate for its speed. Comes with the app. On a graphics card with 4 GB or more it runs there (downloads 2.4 GB once), otherwise on the processor.", size_mb: 0, gpu: true, ready: true },
      { id: "parakeet-v2", name: "Parakeet v2", line: "English only. As accurate as v3 in English, a little better on clear speech, and as fast. Processor only. Downloads 630 MB.", size_mb: 630, gpu: false, ready: false },
      { id: "canary-180m-flash", name: "Canary 180M Flash", line: "English, German, Spanish or French, one language at a time (it must be told which). Small and quick, but makes more mistakes than Parakeet. Processor only. Downloads 215 MB.", size_mb: 215, gpu: false, ready: false },
      { id: "canary-1b-v2", name: "Canary 1B v2", line: "One of Parakeet's 25 languages at a time (it must be told which). About as accurate as Parakeet, but half as fast, and it needs about 1.2 GB of memory. Processor only. Downloads 1 GB.", size_mb: 1030, gpu: false, ready: false },
      { id: "whisper-base", name: "Whisper base", line: "Any language. Small and quick, but makes clearly more mistakes than Parakeet. Processor only. Downloads 150 MB.", size_mb: 150, gpu: false, ready: false },
      { id: "whisper-small", name: "Whisper small", line: "Any language. Good accuracy, slower than Parakeet and less accurate in English and German. Processor only. Downloads 490 MB.", size_mb: 490, gpu: false, ready: false },
      { id: "whisper-medium", name: "Whisper medium", line: "Any language, more accurate than small. Slow without a strong processor (a second or more for each request). Processor only. Downloads 1.5 GB.", size_mb: 1530, gpu: false, ready: false },
      { id: "whisper-large-v3-turbo", name: "Whisper large-v3 turbo", line: "Any language, very accurate. Needs a strong computer: on a laptop processor each request takes 5 seconds or more. Processor only. Downloads 1.6 GB.", size_mb: 1620, gpu: false, ready: false },
      { id: "whisper-large-v3", name: "Whisper large-v3", line: "Any language, the most accurate Whisper. Also the slowest: 6 seconds or more for each request on a laptop processor, and about 1.7 GB of memory. Processor only. Downloads 3.1 GB.", size_mb: 3090, gpu: false, ready: false },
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
    const talkList = () => Object.entries(demoTalks).map(([date, d]) => ({ date, label: d.label, count: d.exchanges.length, summary: !!d.summary, headline: d.headline || "",
      month: `${date.startsWith("2026-10") ? "October" : "November"} 2026` }));
    const undos = {};  // what was deleted here, to put back
    const undoable = (put) => { const id = String(Object.keys(undos).length + 1); undos[id] = put; return id; };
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
    // Codex, for file and coding tasks on the ChatGPT plan (?codex=missing, signed_out or failed;
    // set up already otherwise, and not yet in ?demo=empty)
    const demoCodex = { state: params.get("codex") || (params.get("demo") === "empty" ? "missing" : "ready"), progress: 0, timer: 0 };
    const codexWhy = () => ({
      missing: "Set up Codex for your ChatGPT plan: Settings → AI → ChatGPT plan → Codex agent.", checking: "Checking Codex…",
      downloading: `Downloading Codex… ${Math.round(demoCodex.progress * 100)}%`,
      signed_out: "Sign Codex in to your ChatGPT plan: Settings → AI → ChatGPT plan → Codex agent.",
      signing_in: "Finish signing in to ChatGPT in your browser…", failed: "Couldn't find Codex's download (no internet?).",
    }[demoCodex.state] || "");
    const codexStatus = () => {
      const s = demoCodex.state;
      return { state: s, progress: demoCodex.progress, error: s === "failed" ? codexWhy() : "", url: s === "signing_in" ? "https://auth.openai.com/oauth/authorize" : "",
        plan: s === "ready" ? "plus" : "", email: s === "ready" ? "you@example.com" : "", version: s === "missing" || s === "failed" ? "" : "0.174.0" };
    };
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
        plan: demoGemini.state === "ready" ? [
          { id: "gemini-helium-medium", name: "Gemini Helium", line: "", efforts: ["low", "medium"], default_effort: "medium", ids: ["gemini-helium-low", "gemini-helium-medium"], variants: { low: "gemini-helium-low", medium: "gemini-helium-medium" } },
          { id: "gemini-3.8-flash-high", name: "Gemini 3.8 Flash (high)", line: "", efforts: [] }] : [],
        key: demoGeminiKey ? [{ id: "gemini-flash-latest", name: "Gemini Flash (the newest)", efforts: ["low", "medium", "high"] }, { id: "gemini-3.5-pro", name: "Gemini 3.5 Pro" }, { id: "gemini-3.5-flash", name: "Gemini 3.5 Flash" }] : [] }),
      set_gemini_key: async (key) => { demoGeminiKey = !!key; return { ok: true }; },
    };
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
          F("codoh", "codoh", "Codoh, your coding app", "code", "Separate coding app connected to Abdoh.", ["Abdoh, open Codoh"], "on", { where: { page: "settings", label: "Settings" } }),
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
      frame_colour: async () => true,
      timers: async () => demoTimers,
      more_time: async (id) => { demoTimers = demoTimers.map((t) => (t.id === id ? { ...t, at: t.at + (t.kind === "reminder" ? 600 : 300) } : t)); return demoTimers.some((t) => t.id === id); },
      cancel_timer: async (id) => { demoTimers = demoTimers.filter((t) => t.id !== id); return true; },
      media: async () => true,
      layout_reset: async () => { demoLayout = { turn: demoLayout.turn + 1, places: {} }; return demoLayout; },
      layout_save: async (place, value) => {
        const { [place]: _, ...rest } = demoLayout.places;
        demoLayout = { turn: demoLayout.turn + 1, places: value ? { ...rest, [place]: value } : rest };
        push("layout", demoLayout);
        return demoLayout;
      },
      shortcut_set: async (id, keys, sure, fresh) => {
        const got = demoShortcut(id, keys, sure, fresh);
        if (got.ok && !fresh) push("shortcuts", got);
        return got;
      },
      shortcuts_rest: async () => true,
      backup_offer: async () => [
        { id: "settings", title: "Settings", count: 60, ticked: true, note: "", secrets: [] },
        { id: "trust", title: "What Abdoh may do", count: 14, ticked: true, note: "", secrets: [] },
        { id: "commands", title: "Commands", count: 8, ticked: true, note: "", secrets: ["Sign in to the router"] },
        { id: "modes", title: "Modes", count: 4, ticked: true, note: "", secrets: [] },
        { id: "layout", title: "Layout and look", count: 3, ticked: true, note: "", secrets: [] },
        { id: "pages", title: "My pages", count: 8, ticked: false, note: "What you wrote on them: private.", secrets: [] },
        { id: "memory", title: "Memory", count: 12, ticked: false, note: "What Abdoh remembers about you: private.", secrets: [] },
      ],
      backup_save: async () => ({ ok: true, path: "C:\\Users\\you\\Documents\\Abdoh backup 2026-12-25.zip" }),
      backup_look: async () => ({ ok: true, name: "Abdoh backup 2026-12-20.zip", made: "2026-12-20T10:12", version: "0.27.0", parts: [
        { id: "settings", title: "Settings", count: 60, names: [], ticked: true, warn: "" },
        { id: "trust", title: "What Abdoh may do", count: 14, names: [], ticked: false, warn: "Abdoh may then do more: Run programs and commands on this computer: on." },
        { id: "commands", title: "Commands", count: 8, names: ["Good morning", "Work music", "Tidy desk", "Open the mail", "Lights off", "Gym", "Backup"], ticked: true, warn: "3 commands start programs: Good morning, Tidy desk, Backup." },
        { id: "modes", title: "Modes", count: 4, names: ["Work", "Movie", "Sleep", "Gaming"], ticked: true, warn: "" },
      ] }),
      backup_load: async (picked) => ({ ok: true, undo: "demo", problems: [], done: picked.map((id) => ({ id, title: { commands: "Commands", modes: "Modes", settings: "Settings" }[id], count: 3 })) }),
      boot: async () => ({
        shortcuts: demoKeys, layout: demoLayout, version: "0.27.0", platform: "win32", demo: true, settings,
        state: { status: "Starting...", claude: "", wake: "", hearing: "", mode: currentMode, role: currentRole, listening: { on: !!currentRole, now: !!currentRole }, voice: true, history, jobs: params.get("demo") === "empty" ? [] : demoJobs, watching: params.get("demo") === "empty" ? [] : demoWatching, away: demoAway, wake_call: params.get("demo") === "wake" ? { id: "w1", title: "Wake-up call", text: "Good morning! It's 7 AM. Time to get up. Say “I'm up”, or “ten more minutes”.", snooze: true, round: 1, check: false } : null, board: currentRole || params.has("picture") ? demoBoard : [], pictures: demoPictures, gpu: "On your NVIDIA GeForce RTX 3050 6GB Laptop GPU (6 GB): about twice as fast, with less memory." },
      }),
      events: async (wait) => {  // as the app does: it waits until there's something
        for (const end = Date.now() + (wait || 0) * 1000; !queue.length && Date.now() < end;) await new Promise((r) => setTimeout(r, 50));
        return queue.splice(0);
      },
      attach_pick: async () => ({ ok: true, files: [{ path: "C:\\Users\\mo\\Documents\\Offer.pdf", name: "Offer.pdf", size: 284512, kind: "pdf" },
        { path: "C:\\Users\\mo\\Pictures\\receipt.png", name: "receipt.png", size: 912004, kind: "image", picture: MUG }], error: "" }),
      attach_data: async (name, data) => ({ ok: true, files: [{ path: `C:\\Users\\mo\\Downloads\\Sent to Abdoh\\${name}`, name, size: Math.round(data.length * 0.75),
        kind: /^data:image/.test(data) ? "image" : "file", picture: /^data:image/.test(data) ? data : "" }] }),
      open_sent: async () => ({ ok: true }),
      meant_you: async (text) => { push("history", `You: ${text}`); push("history", "Abdoh: Sorry, now I've got it."); return true; },
      send: async (text, files) => {
        if (files && files.length) text += ` [sent ${files.map((f) => f.split("\\").pop()).join(", ")}]`;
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
      wakeup: DEMO_WAKE,
      dismiss_job: async (id) => { demoJobs = demoJobs.filter((j) => j.id !== id); push("jobs", demoJobs); },
      stop_job: async (id) => { demoJobs = demoJobs.map((j) => (j.id === id ? { ...j, status: "stopped" } : j)); push("jobs", demoJobs); setTimeout(() => { demoJobs = demoJobs.filter((j) => j.id !== id); push("jobs", demoJobs); }, 60000); },
      stop_phone_remote: async () => push("remote_control", { on: false }),
      set_paused: async (value) => { paused = value; push("status", value ? "Paused" : "Listening"); },
      set_voice: async (on) => push("voice", on),
      hide: async () => {},
      quit: async () => {},
      open_link: async () => true,
      commands: async () => ({ ok: true, commands, templates, starts: starts.filter((s) => s.kind === "command") }),
      start_choices: async () => ({ apps: ["Excel", "Slack", "Spotify", "Visual Studio Code"], screens: [{ id: "tv", name: "TV" }], sounds: [{ id: "wh", name: "Headphones (WH-1000XM4)" }] }),
      start_check: async (kind, when) => ({ ok: true, start: { id: "", when, on: true, text: startText(when) } }),
      save_starts: async (kind, name, list) => {
        starts = starts.filter((s) => s.kind !== kind || s.name !== name)
          .concat(list.map((s, i) => ({ ...s, id: s.id || `new${i}`, kind, name, text: startText(s.when) })));
        return { ok: true };
      },
      start_try: async (id) => { const s = starts.find((x) => x.id === id); push("started", { id, text: `${s.name}${s.kind === "mode" ? " mode" : ""} started by itself: ${s.when.app} opened.` }); return { ok: true }; },
      start_stop: async (id, forGood) => { if (forGood) starts = starts.map((s) => (s.id === id ? { ...s, on: false } : s)); push("modes"); return { ok: true }; },
      pages: async (what, ...args) => { if (!demoPages) { await need("pagebook.js"); await need("demopages.js"); demoPages = demoPages || DemoPages(push, { empty: params.get("demo") === "empty" }); } return demoPages(what, ...args); },
      pages_pick_picture: async () => ({ ok: false, error: "The demo has no pictures." }), pages_save: async () => ({ ok: true }),
      everything: async () => ({ commands: commands.map((c) => ({ name: c.name, trigger: c.triggers[0] })), modes: modes.map((m) => m.name), mode: currentMode,
        roles: roles.map((r) => r.name), role: currentRole || "", lamps: ["Desk lamp", "Shelf"], settings: [
          { label: "Speed", section: "Voice", help: "How fast Abdoh talks.", page: "settings" }, { label: "Quiet hours", section: "General", help: "Routine news waits until they're over.", page: "settings" },
          { label: "Remember things about me", section: "Memory", help: "Abdoh remembers what you tell it.", page: "memory" }] }),
      when_words: async () => ({ ok: true, value: `${When.iso(new Date(Date.now() + 3 * 86400000), true)}T14:00` }),
      describe: async (kind, text) => {
        await new Promise((r) => setTimeout(r, 500));
        if (/nothing/.test(text)) return { ok: false, error: "Abdoh couldn't make anything of that. Say what it should do, step by step." };
        return { ok: true, left: ["fly to the moon (Abdoh can't do that)"], form: kind === "mode"
          ? { name: "Cinema", icon: "film", phrases: ["film night"], settings: { volume: 40, dark_mode: true }, actions: [{ type: "open_app", value: "Netflix" }], exit_actions: [], schedule: [] }
          : { name: "Work time", triggers: ["work time", "let's work"], actions: [{ type: "open_app", value: "Slack" }, { type: "volume", value: "30" }, { type: "ask", value: "What's on my calendar today?" }] } };
      },
      say_again: async () => true,
      run_command: async (name) => { push("history", `You: ${name}`); push("history", "Abdoh: Done."); },
      save_command: async (command, oldName) => {
        if (!command.name.trim()) return { ok: false, error: "Give the command a name." };
        if (!command.triggers.length) return { ok: false, error: "Add at least one phrase that triggers the command." };
        commands = commands.filter((c) => c.name !== oldName).concat([command]);
        return { ok: true, command };
      },
      delete_command: async (name) => {
        const before = commands;
        commands = commands.filter((c) => c.name !== name);
        return { ok: true, undo: undoable(() => { commands = before; }) };
      },
      open_commands_file: async () => {},
      modes: async () => ({ ok: true, modes, templates: modeTemplates, current: currentMode, displays, outputs: ["Speakers", "C34H89x"], icons: MODE_ICONS, roles: roles.map((r) => r.name), starts: starts.filter((s) => s.kind === "mode") }),
      roles: async () => ({ ok: true, roles, suggestions: roleSuggestions, current: roles.find((r) => r.name === currentRole) || null }),
      save_role: async (role, oldName) => {
        if (!role.name.trim()) return { ok: false, error: "Give the role a name." };
        if (!role.instructions.trim()) return { ok: false, error: "Say how Abdoh should act (instructions)." };
        roles = roles.filter((r) => r.name !== oldName && r.name !== role.name).concat([{ ...role, saved: true }]);
        return { ok: true, role };
      },
      delete_role: async (name) => { const before = roles; roles = roles.filter((r) => r.name !== name); return { ok: true, undo: undoable(() => { roles = before; }) }; },
      undelete: async (id) => { if (!undos[id]) return { ok: false, error: "That can't be taken back any more." }; undos[id](); delete undos[id]; return { ok: true }; },
      start_role: async (name) => { currentRole = name; push("role", name); push("listening", { on: true, now: true }); push("history", `Abdoh: Acting as ${name}.`); },
      stop_role: async () => { currentRole = ""; push("board", null); push("role", ""); push("listening", { on: false, now: false }); push("history", "Abdoh: Stopped acting."); },
      memory: async () => ({ ok: true, entries: memory, max_entries: 150, max_chars: 10000, ahead: demoAhead, chars: memory.reduce((n, e) => n + e.text.length, 0) }),
      forget_ahead: async (text) => { const before = demoAhead; demoAhead = demoAhead.filter((n) => n.text !== text); return { ok: true, undo: undoable(() => { demoAhead = before; }) }; },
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
      conversation_day: async (date) => {
        const d = demoTalks[date];
        return d ? { ok: true, label: d.label, exchanges: d.exchanges, summary: d.summary ? { headline: d.headline, text: d.summary } : null } : { ok: false, error: "That day isn't kept anymore." };
      },
      search_conversations: async (text) => {
        const words = text.toLowerCase().split(/\s+/).filter(Boolean);
        const dates = Object.entries(demoTalks).filter(([, d]) => words.every((w) => JSON.stringify(d).toLowerCase().includes(w))).map(([date]) => date);
        const lines = Object.fromEntries(dates.map((date) => [date, demoTalks[date].exchanges.flatMap((x, at) => [["You", x.you], ["Abdoh", x.abdoh]]
          .filter(([, said]) => words.every((w) => String(said || "").toLowerCase().includes(w))).map(([who, text]) => ({ at, time: x.at, who, text }))).slice(0, 3)]));
        return { ok: true, dates, lines };
      },
      delete_conversation_day: async (date) => { const before = demoTalks; demoTalks = { ...demoTalks }; delete demoTalks[date]; return { ok: true, undo: undoable(() => { demoTalks = before; }) }; },
      forget_conversations: async () => { const n = Object.keys(demoTalks).length; demoTalks = {}; return { ok: true, days: n }; },
      forget_memory: async (text) => {
        const before = memory;
        memory = memory.filter((e) => e.text !== text);
        return memoryChanged({ ok: true, undo: undoable(() => { memory = before; memoryChanged({ ok: true }); }) });
      },
      keep_listening: async (on) => push("listening", { on: !!on, now: !!on }),
      clear_board: async () => push("board", null),
      save_mode: async (mode, oldName) => {
        if (!mode.name.trim()) return { ok: false, error: "Give the mode a name." };
        modes = modes.filter((m) => m.name !== oldName && m.name !== mode.name).concat([mode]);
        return { ok: true, mode };
      },
      delete_mode: async (name) => { const before = modes; modes = modes.filter((m) => m.name !== name); return { ok: true, undo: undoable(() => { modes = before; }) }; },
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
        const restart = ["wake_words", "whisper_model", "languages", "speech_engine", "arabic_speech", "tts_engine"].filter((k) => k in changes);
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
        { id: "gpt-6.2-sol", name: "GPT-6.2 Sol", efforts: ["low", "medium", "high", "xhigh"], default_effort: "medium" },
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
      claude_models: async (which) => ({ ok: true, models: which === "api"
        ? [{ id: "claude-opus-5-5", name: "Claude Opus 5.5", efforts: ["low", "medium", "high", "xhigh", "max"] }, { id: "claude-haiku-4-5", name: "Claude Haiku 4.5", efforts: [] }]
        : [["", "Default (recommended)"], ["opus", "Opus 5.6"], ["sonnet", "Sonnet 5.6"], ["haiku", "Haiku 5.5"]].map(([id, name]) => ({ id, name, efforts: ["low", "medium", "high", "xhigh", "max"] }))
          .concat([{ id: "claude-haiku-4-5-20251001", name: "Haiku 4.5", efforts: [] }, { id: "claude-opus-4-6", name: "Opus 4.6", efforts: ["low", "medium", "high", "max"] }]) }),
      openrouter_models: async () => ({ ok: true, models: [
        { id: "openrouter/auto", name: "Auto Router", images: true, price: "" },
        { id: "anthropic/claude-sonnet-5.5", name: "Anthropic: Claude Sonnet 5.5", images: true, price: "$3 / $15 per million tokens", efforts: ["low", "medium", "high", "max"], default_effort: "high" },
        { id: "google/gemini-3-pro", name: "Google: Gemini 3 Pro", images: true, price: "$2 / $12 per million tokens", efforts: ["low", "high"], default_effort: "high" },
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
      codoh_link_state: async () => {
        const mode = params.get("codoh") || "connected";
        if (mode === "missing") return { installed: false, running: false, connected: false, version: "", running_chats: 0, waiting_chats: 0 };
        if (mode === "stopped") return { installed: true, running: false, connected: false, version: "", running_chats: 0, waiting_chats: 0 };
        return { installed: true, running: true, connected: true, version: "0.27.0", running_chats: 1, waiting_chats: 0 };
      },
      open_codoh: async () => ({ ok: params.get("codoh") !== "missing" }),
      window_focused: async () => {},
      stop_watching: async () => { push("watch", null); return null; },
      toggle_control_mode: async () => { demoControl = !demoControl; push("control_mode", demoControl); return null; },
      stop_control_mode: async () => { demoControl = false; push("control_mode", false); return null; },
      claude_test: async () => ({ ok: true, reply: "OK", via: settings.claude.backend === "chatgpt" ? "ChatGPT" : "Claude Code" }),
      refresh_claude: async () => {},
      check_update: async () => (params.get("update")
        ? {
          available: true,
          current: "0.27.0",
          version: "0.27.0",
          title: "Abdoh v0.27.0",
          published_at: "2026-12-31T15:00:00Z",
          notes: "### What's new\n- **Release notes in updates**: see what changed before installing a new version.\n- **Smarter memory**: holds more permanent entries and remembers upcoming dates.",
          url: "https://github.com/MohdEssam77/abdoh_the_assistant/releases/latest",
          download: "https://github.com/Abdoh-Setup.exe",
        }
        : { available: false, current: "0.27.0" }),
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
      // Connectors (story 296): ?connectors=none for an empty page
      connectors_state: async () => demoConnectorsView(),
      chat_apps_state: async () => ({ apps: demoChats, away: demoAway }),
      chat_app_understood: async (id) => { demoChats = demoChats.map((a) => (a.id === id ? { ...a, understood: true } : a)); return { ok: true }; },
      chat_app_link: async (id) => {
        demoChats = demoChats.map((a) => (a.id === id ? { ...a, status: "linking", words: "Linking…", qr: DEMO_QR } : a));
        setTimeout(() => { demoChats = demoChats.map((a) => (a.id === id ? { ...a, status: "linked", words: "Linked", linked: true, qr: "" } : a)); push("chat_apps", null); }, 6000);
        return { ok: true };
      },
      chat_app_unlink: async (id) => { demoChats = demoChats.map((a) => (a.id === id ? { ...a, status: "off", words: "Not linked", linked: false, qr: "" } : a)); return { ok: true }; },
      chat_app_permission: async (id, permission) => { demoChats = demoChats.map((a) => (a.id === id ? { ...a, permission } : a)); return { ok: true }; },
      away_start: async (form) => {
        demoAway = { text: form.text, until: 0, when: form.until ? `until ${form.until.slice(11)}` : "until you're back", audience: form.audience,
          audience_words: form.audience === "everyone" ? "everyone who writes privately" : "only your contacts", apps: ["WhatsApp"], answered: [], count: 0 };
        push("away", demoAway);
        return { ok: true, said: `Done: ${demoAway.when}, ${demoAway.audience_words} who write to you privately on WhatsApp get: “${form.text}”.` };
      },
      away_audience: async (audience) => { demoAway = { ...demoAway, audience, audience_words: audience === "everyone" ? "everyone who writes privately" : "only your contacts" }; push("away", demoAway); return { ok: true }; },
      away_back: async () => { const n = demoAway ? demoAway.count : 0; demoAway = null; push("away", null); return { ok: true, said: n ? `You're back. ${n} people got your away reply: Sara, Omar and Lina.` : "You're back. Nobody got your away reply." }; },
      connector_add: async (kind, fields = {}) => {
        const entry = DEMO_CATALOG.find((k) => k.id === kind);
        if (entry && entry.sign_in === "token" && !(fields.token || "").trim()) return { ok: false, error: "Paste the token first." };
        if ((fields.token || "").trim() === "wrong") return { ok: false, error: `${entry ? entry.name : "It"} didn't accept this token.` };
        const id = entry ? kind : (fields.name || "custom").toLowerCase().replace(/[^a-z0-9]+/g, "-");
        const item = { ...demoConnector(id, entry ? entry.name : fields.name, entry ? entry.color : "#64748b", 9, 3), sign_in: entry ? entry.sign_in : fields.sign_in || "none" };
        if (["oauth", "app"].includes(item.sign_in)) {
          demoSignIn[id] = Date.now();
          setTimeout(() => { demoConnectors = demoConnectors.filter((c) => c.id !== id).concat(item); push("connectors", null); }, 2500);
          return { ok: true, id, waiting: true, page: "https://example.com/sign-in" };
        }
        demoConnectors = demoConnectors.filter((c) => c.id !== id).concat(item);
        return { ok: true, id };
      },
      connector_reconnect: async (id) => {
        demoConnectors = demoConnectors.map((c) => (c.id === id ? { ...c, status: "connected", status_text: "Connected", error: "", checked_at: Date.now() / 1000 } : c));
        return { ok: true, id };
      },
      connector_progress: async (id) => {
        const started = demoSignIn[id];
        if (!started) return { state: "none", error: "", status: "" };
        const done = Date.now() - started > 2500;
        return { state: done ? "done" : "waiting", error: "", status: done ? "connected" : "" };
      },
      connector_cancel: async (id) => { delete demoSignIn[id]; },
      connector_choices: async (id, field, query = "") => {
        const q = String(query).toLowerCase();
        const items = DEMO_REPOS.filter(([o, n]) => !q || n.includes(q))
          .map(([owner, repo, about, priv]) => ({ label: `${owner}/${repo}`, about: (priv ? "Private · " : "") + about, fill: { owner, repo } }));
        return { ok: true, items };
      },
      connector_check: async (id) => {
        const c = demoConnectors.find((x) => x.id === id);
        if (c && c.status === "sign in") return { ok: false, error: `${c.name} needs you to sign in again: open Connectors.` };
        if (c) c.checked_at = Date.now() / 1000;
        return { ok: true };
      },
      connector_disconnect: async (id) => { demoConnectors = demoConnectors.filter((c) => c.id !== id); return { ok: true }; },
      connector_on: async (id, on) => { demoConnectors = demoConnectors.map((c) => (c.id === id ? { ...c, on } : c)); return { ok: true }; },
      connector_permission: async (id, permission) => { demoConnectors = demoConnectors.map((c) => (c.id === id ? { ...c, permission } : c)); return { ok: true }; },
      phone_forget_where: async (id) => { demoPhone.phones = demoPhone.phones.map((p) => (p.id === id ? { ...p, located: undefined } : p)); return { ok: true, phones: demoPhone.phones }; },
      phone_remove: async (id) => { demoPhone.phones = demoPhone.phones.filter((p) => p.id !== id); return { ok: true, phones: demoPhone.phones }; },
      open_power_settings: async () => {},
      // Abdoh's Private Browser & Routines (?demo)
      browser_status: async () => ({ enabled: true, interactive_open: false, busy: false, channel: "msedge", sites: demoBrowser.sites.length }),
      browser_open: async (url) => {
        if (url && !demoBrowser.sites.some((s) => s.url.includes(url))) {
          demoBrowser.sites.push({ id: `s-${Date.now()}`, name: url.replace(/^https?:\/\//, "").split("/")[0], url: url.startsWith("http") ? url : `https://${url}`, trust: "ask_first", login_status: "ok" });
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
      routine_add: async (what, sources, fields) => {
        const r = { id: `r-${Date.now()}`, mode: "ongoing", schedule: "every 2h", sources: sources || [], status: "active", last_summary: "Scheduled", ...fields, what, name: (fields && fields.name) || what };
        demoBrowser.routines.push(r);
        return { ok: true, routine: r };
      },
      routine_run: async () => ({ ok: true }),
      routine_decide: async (id, approve, which) => {
        const r = demoBrowser.routines.find((x) => x.id === id);
        if (!r || !r.held) return { ok: false, said: "Nothing of it waits for your OK." };
        const picked = (which || []).length ? r.held.filter((_, i) => which.includes(i + 1)) : r.held;
        r.held = r.held.filter((h) => !picked.includes(h));
        return { ok: true, said: approve ? picked.map((h) => (h.kind === "chat" ? "Sent." : "Done.")).join(" ") : "Dropped." };
      },
      routine_open_report: async () => ({ ok: true }),
      routine_schedules: async (connector) => [
        ...(connector ? [["every 5m", "Every 5 minutes"]] : []), ["every 15m", "Every 15 minutes"], ["every 30m", "Every 30 minutes"], ["every 1h", "Every hour"], ["every 2h", "Every 2 hours"],
        ["every 4h", "Every 4 hours"], ["every 6h", "Every 6 hours"], ["every 12h", "Every 12 hours"], ["daily 08:00", "Every day at 08:00"],
        ["daily 20:00", "Every day at 20:00"], ["weekdays 08:00", "Weekdays at 08:00"], ["every 2d", "Every 2 days"], ["every 7d", "Every week"],
        ["mondays 09:00", "Mondays at 09:00"],
      ].map(([value, label]) => ({ value, label })),
      routine_edit: async (id, changes) => {
        const words = { "every 3 hours": ["every 3h", "Every 3 hours"], "twice a day": ["every 12h", "Every 12 hours"] };
        const r = demoBrowser.routines.find((x) => x.id === id);
        if (!r) return { ok: false, error: "No such routine." };
        if (changes.schedule !== undefined) {
          const known = words[String(changes.schedule).toLowerCase()] || [changes.schedule, changes.schedule];
          r.schedule = known[0]; r.schedule_label = known[1];
        }
        for (const k of ["name", "what", "notes", "save_to", "may"]) if (changes[k] !== undefined) r[k] = changes[k];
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
      { id: "linkedin", name: "LinkedIn", url: "https://www.linkedin.com/feed/", trust: "ask_first", login_status: "ok" },
      { id: "moodle", name: "University Moodle", url: "https://moodle.uni-saarland.de/", trust: "ask_first", login_status: "needs_login" },
    ],
    routines: [
      { id: "r-cms", name: "Saarland CMS Deadlines & Sheets", what: "Check all enrolled CMS courses for new exercise sheets, deadlines, and announcements", mode: "ongoing", schedule: "every 2h", schedule_label: "Every 2 hours", sources: ["browser:cms-sic"], status: "active", last_summary: "Checked 14 min ago · 3 upcoming deadlines", notes: "If there's a new exercise sheet, download it.", save_to: "D:\\Uni\\Sheets" },
      { id: "r-push", name: "Pushes to my app repo", what: "Tell me when someone pushes to MohdEssam77/app", mode: "ongoing", schedule: "every 30m", schedule_label: "Every 30 minutes", sources: ["connector:github"], watch: { connector: "github", tool: "list_commits", args: { owner: "MohdEssam77", repo: "app" } }, status: "active", last_run: Date.now() / 1000 - 600, last_summary: "Sara pushed 2 commits to main: “fix login timeout” and “tidy the settings page”." },
      { id: "r-buyers", kind: "task", name: "Find buyers for Abdoh", what: "Find companies that could buy my app (the repo abdoh on my GitHub), who to contact there, and draft each of them a short email about it.", mode: "ongoing", schedule: "mondays 09:00", schedule_label: "Mondays at 09:00", sources: [], may: [], status: "active", last_run: Date.now() / 1000 - 2 * 86400, last_summary: "6 companies found, 4 with a contact. 4 email drafts wait in your mail. 1 thing waits for your OK.",
        last_report: { at: Date.now() / 1000 - 2 * 86400, file: "C:\\Users\\you\\Documents\\Abdoh\\Routines\\Find buyers for Abdoh\\2026-12-21 09.00.md", summary: "6 companies found, 4 with a contact." },
        held: [{ question: "Send to Omar on WhatsApp: “Here's the list of companies for Abdoh, the drafts are in my mail.”", kind: "chat", at: Date.now() / 1000 - 2 * 86400 }] },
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
      everything: async () => ({ commands: [], modes: [], mode: null, roles: [], role: "", lamps: [], settings: [] }),
      modes: async () => ({ ok: true, modes: [], templates: [], current: null, displays: [], outputs: [], icons: {}, roles: [] }),
      roles: async () => ({ ok: true, roles: [], suggestions: [], current: null }),
      memory: async () => ({ ok: true, entries: [], max_entries: 150, max_chars: 10000, chars: 0 }),
      conversations: async () => ({ days: [], keep_days: 7, since: "", since_date: "" }),
      displays: async () => ({ displays: [] }),
      lamps: async () => ({ lamps: [], options: { colours: [], whites: [], scenes: [] } }),
      lamp_states: async () => ({ options: { colours: [], whites: [], scenes: [] }, lamps: [] }),
      mic_volume: async () => ({ ok: false }),
      phone_state: async () => ({ on: false, running: false, port: 47811, error: "", download: "", phones: [], tailscale: { installed: false, running: false, signed_in: false, https: false, shared: false, address: "", error: "" } }),
      logs: async () => ({ ok: true, entries: [], total: 0, problems: 0, path: "" }),
      claude_status: async () => ({ installed: false, signed_in: false, plan: "", method: "", has_api_key: false, api_key_source: "", has_openrouter_key: false,
        openrouter_key_source: "", has_gemini_key: false, gemini_key_source: "", gemini: { state: "missing", error: "", version: "", note: "" },
        gemini_model: "", gemini_key_model: "gemini-flash-latest",
        health: {}, order: null, present: null, openrouter_model: null, backend: "auto", using: null, connected: false,
        chatgpt: { connected: false, email: null, plan_usage: false, model: null }, summary: "Not connected." }),
      connectors: async () => ({ available: false, reason: "Connectors need Claude Code (your Claude account)." }),
      wakeup: async () => ({ ok: true, items: [], usual: null, phones: 0 }),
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
