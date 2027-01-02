/* The phone page with made-up data, for checking it in a browser: phone.js loads this file only
   with ?demo. ?demo=pair, ?demo=install, ?demo=offline and ?demo=empty show those states;
   ?demo=alarm rings a timer. &show=call starts a call, &show=screen opens the computer's screen
   with control on (both for screenshots, scripts/take_screenshots.py). */
"use strict";

(() => {
  const kind = new URLSearchParams(location.search).get("demo") || "";
  const events = [];
  let seq = 0;
  // ?away: an away period (ABDOH_EPIC_25.md, story 323)
  let demoAway = { text: "I'm out, I'll answer later.", when: "until 18:00", audience: "contacts", answered: ["Sara", "Omar", "Lina"], count: 3 };
  let waiting = null;
  const history = kind === "empty" ? [] : [
    "You: turn on the desk lamp",
    "Abdoh: The desk lamp is on.",
    "You (phone): what's the weather tomorrow in Berlin?",
    "Abdoh: Tomorrow in Berlin it's cloudy, 4 to 9 degrees, with rain likely in the afternoon. Take an umbrella.",
    "You (phone): play some jazz on the computer",
    "Abdoh: Playing jazz on YouTube.",
  ];

  function push(event) {
    events.push({ seq: ++seq, ...event });
    if (waiting) { const wake = waiting; waiting = null; wake(); }
  }

  const later = (ms, event) => setTimeout(() => push(event), ms);

  function answer(text) {
    const lower = text.toLowerCase();
    push({ type: "history", line: `You (phone): ${text}` });
    push({ type: "status", text: "Thinking..." });
    if (/shut ?down/.test(lower)) {
      later(500, { type: "history", line: "Abdoh: Shut down the computer now?" });
      later(520, { type: "say", text: "Shut down the computer now?", audio: null, for: "demo-phone" });
      later(540, { type: "question", text: "Shut down the computer now?" });
      later(560, { type: "status", text: "Listening" });
      later(580, { type: "done", for: "demo-phone" });
      return;
    }
    if (/board|explain/.test(lower)) { // shown on the board, written out while it's said
      BOARD.forEach((_, i) => later(600 + i * 1500, { type: "board", card: { id: 7, text: BOARD.slice(0, i + 1).join("\n\n") } }));
      ["Merge sort splits the list in half until each piece has one number.", "Then it merges the pieces back, in order.",
        "Each level of merging touches every number once, so it's n log n."]
        .forEach((t, i) => later(900 + i * 1600, { type: "say", text: t, audio: null, for: "demo-phone" }));
      later(5600, { type: "history", line: "Abdoh: Merge sort splits the list in half until each piece has one number. Then it merges the pieces back, in order. Each level of merging touches every number once, so it's n log n." });
      later(5700, { type: "status", text: "Listening" });
      later(5750, { type: "done", for: "demo-phone" });
      return;
    }
    if (/^open/.test(lower)) { // opened on the computer: the screen comes a moment later
      later(300, { type: "step", text: "Opened Music", for: "demo-phone" });
      later(700, { type: "history", line: "Abdoh: Done: open app Music." });
      later(760, { type: "status", text: "Listening" });
      later(800, { type: "done", for: "demo-phone" });
      later(1900, { type: "image", id: "demo-shot", src: picture(), caption: "Opened Music · Screen 2 · HP 32f", for: "demo-phone" });
      later(1950, { type: "live", screen: "2", for: "demo-phone" });
      return;
    }
    const sentences = /lamp|light/.test(lower) ? ["The desk lamp is off now."]
      : /vegetarian/.test(lower) ? ["Good news, it already is.", "Add a handful of spinach at the end if you like."]
      : /dinner|cook/.test(lower) ? ["How about pasta tonight?", "You have spaghetti and garlic, so aglio e olio works.", "Want the steps?"]
        : /steps|quick|yes/.test(lower) ? ["Sure.", "Boil salted water and cook the spaghetti for nine minutes.",
          "Meanwhile, fry sliced garlic in olive oil until it's golden.", "Then toss it all together with a splash of the pasta water."]
          : ["Here's a quick plan for tonight.", "Start the pasta water now, it takes about ten minutes.", "Then chop the garlic while you wait."];
    const steps = /lamp|light/.test(lower) ? ["Lamp: desk | off"]
      : ["Searching the web: quick pasta recipes with garlic", "Reading bbcgoodfood.com", "Looking for *recipes*.pdf"];
    later(400, { type: "aside", text: /lamp|light/.test(lower) ? "" : "Searching the web" });
    steps.forEach((s, i) => later(350 + i * 300, { type: "step", text: s, for: "demo-phone" }));
    sentences.forEach((s, i) => later(1300 + i * 900, { type: "say", text: s, audio: null, for: "demo-phone" }));
    later(1300 + sentences.length * 900, { type: "history", line: `Abdoh: ${sentences.join(" ")}` });
    later(1400 + sentences.length * 900, { type: "status", text: "Listening" });
    later(1450 + sentences.length * 900, { type: "done", for: "demo-phone" });
  }

  const now = Date.now() / 1000;

  // What the demo puts on the board, a part at a time.
  const BOARD = [
    "## Merge sort",
    "Split the list in half, sort each half, then **merge** the two sorted halves.",
    ["```mermaid", "graph TD", "  A[8 3 5 1] --> B[8 3]", "  A --> C[5 1]", "  B --> D[3 8]", "  C --> E[1 5]",
      "  D --> F[1 3 5 8]", "  E --> F", "```"].join("\n"),
    "Time: $O(n \\log n)$, because there are $\\log_2 n$ levels and each one does $n$ work.",
  ];

  // A made-up picture of the computer's screen: a desktop with a music app open.
  function picture() {
    const rows = ["Morning jazz", "Focus beats", "Late night piano", "Coffee house", "Sunday soul", "Rainy day"]
      .map((name, i) => `<rect x='470' y='${330 + i * 74}' width='960' height='62' rx='8' fill='${i === 0 ? "#1f3a2e" : "#181818"}'/>`
        + `<text x='500' y='${369 + i * 74}' fill='${i === 0 ? "#4ade80" : "#e5e5e5"}' font-size='24'>${i + 1}.  ${name}</text>`).join("");
    const svg = `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1600 1000' font-family='Segoe UI, Arial, sans-serif'>`
      + "<rect width='1600' height='1000' fill='#22384d'/><rect x='120' y='60' width='1360' height='850' rx='14' fill='#121212'/>"
      + "<rect x='120' y='60' width='1360' height='46' rx='14' fill='#1f1f1f'/><text x='150' y='91' fill='#ccc' font-size='19'>Music</text>"
      + "<rect x='120' y='106' width='310' height='804' fill='#0a0a0a'/><text x='160' y='170' fill='#fff' font-size='26' font-weight='700'>Home</text>"
      + "<text x='160' y='220' fill='#9ca3af' font-size='22'>Search</text><text x='160' y='265' fill='#9ca3af' font-size='22'>Your library</text>"
      + "<rect x='470' y='140' width='150' height='150' rx='10' fill='#0d9668'/><text x='650' y='200' fill='#fff' font-size='44' font-weight='800'>Jazz for the evening</text>"
      + `<text x='650' y='250' fill='#9ca3af' font-size='22'>Playlist · 6 songs</text>${rows}`
      + "<rect x='0' y='952' width='1600' height='48' fill='#0b1220'/><circle cx='800' cy='976' r='12' fill='#60a5fa'/></svg>";
    return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
  }

  // Abdoh's own settings, as the computer would send them.
  const n = (key, label, value, low, high, step, unit, help = "") => ({ key, label, value, low, high, step, unit, help, kind: "number", choices: [] });
  const b = (key, label, value, help = "") => ({ key, label, value, help, kind: "bool", choices: [] });
  const c = (key, label, value, choices, help = "") => ({ key, label, value, help, kind: "choice", choices });
  const SETTINGS = [
    { title: "Voice", settings: [n("tts_rate", "Speed", 175, 120, 260, 5, "words a minute", "How fast Abdoh talks."),
      c("piper_voice_en", "English voice", "en_US-lessac-medium", [["en_US-lessac-medium", "Lessac (American)"], ["en_GB-jenny_dioco-medium", "Jenny Dioco (British)"]], "Abdoh's voice in English.")] },
    { title: "AI", settings: [c("claude.code_model", "Model", "", [["", "Your Claude Code default"], ["haiku", "Haiku 5.5"], ["sonnet", "Sonnet 5.6"]], "A faster one starts talking sooner."),
      c("claude.effort", "Effort", "low", [["", "The model's own"], ["low", "Low"], ["medium", "Medium"], ["high", "High"]], "Lower answers sooner and uses less.")] },
    { title: "Conversation", settings: [c("confirm_actions", "When it does something for you", "sound", [["sound", "A short sound"], ["words", "Say what it did"]], "After “open Spotify”: a short sound, or it says what it did."),
      n("claude.voice_reply_max_sentences", "Longest spoken answer", 4, 1, 20, 1, "sentences", "How many sentences an answer may have, at most."),
      b("voice_interrupts", "Stop when I start talking", true, "Abdoh goes quiet as soon as it hears you."),
      c("voice_interrupt_sensitivity", "How easily your voice stops Abdoh", "medium", [["low", "Low"], ["medium", "Medium"], ["high", "High"]], "Higher reacts sooner; lower is for loud rooms."),
      b("duck_others", "Lower other sounds while I talk to Abdoh", true, "Music and videos go quieter while Abdoh listens and answers.")] },
    { title: "General", settings: [{ key: "quiet_hours", label: "Quiet hours", help: "Routine news waits until they're over. Urgent news still comes through.", kind: "hours", value: "23:00-07:30", on: true, choices: [] }, b("browser_without_asking", "Don't ask when I say so", true, "“Post it, no need to ask me”: Abdoh's browser does that without your OK. Off: it always asks."), b("browser_hand_over", "Open a site that needs me", true, "When a CAPTCHA or a sign-in stops a task in Abdoh's browser, it opens there for you, and Abdoh goes on by itself afterwards.")] },
    { title: "Memory", settings: [b("memory", "Remember things about me", true, "Abdoh remembers what you tell it."), n("conversation_days", "How long conversations are kept", 7, 1, 30, 1, "days"), b("day_summaries", "A summary of each day", true, "When a day is over, the AI sums it up, so Abdoh remembers it much longer."), b("think_ahead", "Bring up what's ahead", true, "Abdoh knows your coming events, reminders and dates, and mentions them when it matters."), b("reminded_by_itself", "Think of earlier talks", true, "When what you say was talked about before, Abdoh knows it at once."), b("learn_from_days", "Learn about me by itself", true, "When a day is over, Abdoh keeps what it learned about you.")] },
  ];

  // The timers and reminders running (the controls), and one ringing with ?demo=alarm.
  let starts = [
    { id: "s1", name: "Work mode", text: "when Visual Studio Code opens, until it closes", on: true },
    { id: "s2", name: "Good morning", text: "on weekdays at 07:30", on: false }];
  let alarms = [
    { id: "t1", kind: "timer", text: "10 minute timer", at: now + 9 * 60 + 20, phone: "demo-phone" },
    { id: "r1", kind: "reminder", text: "call the dentist", at: now + 2 * 3600 + 25 * 60, phone: "" },
    { id: "w1", kind: "wakeup", text: "", at: now + 9 * 3600, phone: "", where: "both" },
  ];
  if (kind === "alarm") later(1200, { type: "alarm", text: "Your 10 minute timer is done.", for: "demo-phone", notified: false });

  // Wake-up calls, made up; one calls with ?demo=wake.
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
  const WAKING = { id: "w1", title: "Wake-up call", text: "Good morning! It's 7 AM. Time to get up. Say “I'm up”, or “ten more minutes”.", snooze: true, round: 1, check: false, audio: null };
  if (kind === "wake") later(600, { type: "wake", call: WAKING });

  // Your commands (the controls), in the Commands page's order.
  const COMMANDS = [
    { name: "Good morning", phrase: "good morning", icon: "say", slots: [] },
    { name: "Focus time", phrase: "focus time", icon: "mode", slots: [] },
    { name: "Open my email", phrase: "open my email", icon: "open_url", slots: [] },
    { name: "Movie night", phrase: "movie night", icon: "lamp", slots: [] },
    { name: "Search YouTube", phrase: "search youtube for {query}", icon: "play_youtube", slots: ["query"] },
    { name: "Tea timer", phrase: "tea timer", icon: "timer", slots: [] },
  ];

  // The lamps (the controls), as the computer would send them.
  const LAMPS = [
    { id: "a8bb50000001", name: "Desk lamp", kind: "colour", answers: true, how: "warm white 60%", on: true, level: 60 },
    { id: "a8bb50000002", name: "Ceiling light", kind: "white", answers: true, how: "off", on: false, level: 100 },
    { id: "a8bb50000003", name: "Floor lamp", kind: "colour", answers: true, how: "scene ocean 45%", on: true, level: 45 },
    { id: "a8bb50000004", name: "Hall lamp", kind: "dimmable", answers: false, how: "", on: false, level: 100 },
  ];
  const LAMP_OPTIONS = {
    colours: [["red", "#ff0000"], ["orange", "#ff8c00"], ["gold", "#ffd700"], ["green", "#00c853"], ["teal", "#008080"],
      ["sky blue", "#4fc3f7"], ["blue", "#0000ff"], ["purple", "#800080"], ["pink", "#ff69b4"]],
    whites: [["candle", 2200], ["warm", 2700], ["neutral", 4000], ["cool", 6500]],
    scenes: ["Ocean", "Sunset", "Party", "Fireplace", "Cozy", "Forest", "Relax", "Focus", "TV time", "Night light"]
      .map((name, i) => ({ name, kinds: i > 7 ? ["colour", "white", "dimmable"] : ["colour"] })),
  };

  // What "you" say into the demo's microphone, in turn (a call goes on with the next).
  const SAID = ["help me plan dinner tonight", "yes, the quick steps please", "turn off the desk lamp"];
  let said = 0;

  // Your pages: the window's own demo of them (demopages.js), its events as the phone gets them.
  let demoPages = null;
  async function pages(what, args) {
    if (!demoPages) {
      await need("pagebook.js");
      await need("demopages.js");
      demoPages = demoPages || DemoPages((kind, value) => {
        if (kind === "history") push({ type: "history", line: value.replace(/^You: /, "You (phone): ") });
        else if (kind === "status") { const over = /^Waiting/.test(value); push({ type: "status", text: over ? "Listening" : value }); if (over) push({ type: "done", for: "demo-phone" }); }
        else if (kind === "page_did") push({ ...value, type: "page", for: "" });
        else push({ ...(value || {}), type: kind, for: "demo-phone" });
      }, { empty: kind === "empty" });
    }
    return demoPages(what, ...args);
  }

  window.AbdohDemo = {
    key: () => (kind === "pair" || kind === "install" ? null : "demo-key"),
    picture,
    async api(method, path, body) {
      await new Promise((r) => setTimeout(r, 60));
      if (path === "/api/pair") return { key: "demo-key" };
      if (path === "/api/state") {
        return { boot: "demo", seq, history, status: "Listening", phone: "iPhone", phone_id: "demo-phone",
          ai: { name: "Claude", label: "Claude", status: "Pro subscription" }, mode: kind === "empty" ? "" : "Work",
          away: new URLSearchParams(location.search).has("away") ? demoAway : null };
      }
      if (path.startsWith("/api/events")) {
        if (kind === "offline") throw new TypeError("Failed to fetch");
        const after = Number(new URL(path, location.href).searchParams.get("after") || 0);
        if (!events.some((e) => e.seq > after)) await new Promise((r) => { waiting = r; setTimeout(r, 25000); });
        return { boot: "demo", seq, events: events.filter((e) => e.seq > after) };
      }
      if (path === "/api/text") {
        const text = (body.files || []).length ? `${body.text} [sent homework.jpg]`.trim() : body.text;
        answer(text);
        return { ok: true, text };
      }
      if (path === "/api/clipboard") return { ok: true, text: method === "GET" ? "Meeting moved to 3 pm, room 2.14" : "" };
      if (path.includes("over=1")) { // talked over the answer on a call: something new
        const heard = "actually, make it vegetarian";
        setTimeout(() => answer(heard), 700);
        return { ok: true, text: heard, kind: "request", heard: "request" };
      }
      if (path.startsWith("/api/voice")) {
        const heard = SAID[said++ % SAID.length];
        setTimeout(() => answer(heard), 700);
        return { ok: true, text: heard };
      }
      if (path === "/api/screen") return { ok: true, id: "demo" };
      if (path === "/api/camera") return { ok: true, id: "demo-camera" };
      if (path === "/api/pages") return pages(body.do, body.args);
      if (path === "/api/commands") return { ok: true, commands: COMMANDS };
      if (path === "/api/lamps") return { ok: true, lamps: LAMPS, options: LAMP_OPTIONS };
      if (path === "/api/lamp") return { ok: true };
      if (path === "/api/push") return { ok: true, key: "demo", on: method === "POST" ? !body.off : kind === "notify" };
      if (path === "/api/settings" && method === "GET") return { ok: true, sections: SETTINGS };
      if (path === "/api/settings") return { ok: true, text: `${body.key}: ${body.value}`, restart: false };
      if (path === "/api/live/screens") {
        return { ok: true, control: kind !== "nocontrol", screens: [{ id: "1", label: "Screen 1 · Laptop screen", primary: true },
          { id: "2", label: "Screen 2 · HP 32f", primary: false }, { id: "3", label: "Screen 3 · LG Ultrawide", primary: false }] };
      }
      if (path === "/api/board_pdf") {
        later(1600, { type: "file", id: "demo-pdf", src: "#", name: "Board 2026-11-28 21.40.pdf", size: 184320, kind: "pdf", for: "demo-phone" });
        return { ok: true };
      }
      if (path === "/api/stop") { push({ type: "status", text: "Listening" }); return { ok: true }; }
      if (path === "/api/wake") return DEMO_WAKE(body.do, body.id, body.fields);
      if (path === "/api/controls") return { modes: ["Work", "Movie night", "Focus", "Gaming"], mode: kind === "empty" ? "" : "Work", alarms, starts: kind === "empty" ? [] : starts };
      if (path === "/api/control" && /^start_/.test(body.kind)) {
        starts = starts.map((s) => (s.id === body.value ? { ...s, on: body.kind === "start_on" } : s));
        return { ok: true };
      }
      if (path === "/api/control" && body.kind === "more") {
        alarms = alarms.map((a) => (a.id === body.value ? { ...a, at: a.at + (a.kind === "reminder" ? 600 : 300) } : a));
        return { ok: true };
      }
      if (path === "/api/control" && body.kind === "cancel") {
        alarms = alarms.filter((a) => a.id !== body.value);
        return { ok: true };
      }
      if (path === "/api/control" && body.kind === "away") {  // the away banner (story 323)
        demoAway = body.value === "back" ? null : { ...demoAway, audience: body.value };
        push({ type: "away", away: demoAway });
        if (body.value === "back") push({ type: "history", line: "Abdoh: You're back. 3 people got your away reply: Sara, Omar and Lina." });
        return { ok: true };
      }
      if (path === "/api/control" && body.kind === "mode") {
        push({ type: "mode", name: body.value });
        push({ type: "history", line: `Abdoh: ${body.value ? `${body.value} mode is on.` : "Back to normal."}` });
      }
      return { ok: true };
    },
  };

  // &show=call, &show=controls or &show=screen: press the buttons a person would, once the page is up
  const show = new URLSearchParams(location.search).get("show");
  if (show || new URLSearchParams(location.search).has("open")) { // a screenshot: no half-finished fades
    const still = document.createElement("style");
    still.textContent = "*, *::before, *::after { transition: none !important; animation: none !important; }";
    document.head.appendChild(still);
  }
  const press = (id, ms) => new Promise((done) => setTimeout(() => { const b = document.getElementById(id); if (b) b.click(); done(); }, ms));
  const opening = { call: [["call-button", 900]], controls: [["controls-button", 900]],
    screen: [["controls-button", 900], ["see-screen", 500], ["live-control", 2600]] }[show] || [];
  if (opening.length) { // the screenshots wait until it's all open
    document.documentElement.dataset.opening = "1";
    if (show === "screen") opening.push(["", 5000]); // until its hint is gone
    opening.reduce((before, [id, ms]) => before.then(() => press(id, ms)), Promise.resolve())
      .then(() => { delete document.documentElement.dataset.opening; });
  }
})();
