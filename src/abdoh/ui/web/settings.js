/* The Settings page: voice, microphone (with a live level meter), wake word and hotkey, speech
   recognition, and general things. Changes save right away; a few need a restart. */
"use strict";

(() => {
  const MODELS = [
    ["base", "Fast", "Quick, but makes more mistakes."],
    ["small", "Balanced (recommended)", "Good accuracy. Downloads about 480 MB the first time."],
    ["medium", "Most accurate", "Slow without a fast computer. Downloads about 1.5 GB the first time."],
  ];
  const LANGUAGES = [["en", "English"], ["ar", "Arabic"], ["fr", "French"], ["de", "German"], ["es", "Spanish"],
    ["it", "Italian"], ["pt", "Portuguese"], ["tr", "Turkish"], ["ur", "Urdu"], ["hi", "Hindi"], ["id", "Indonesian"],
    ["nl", "Dutch"], ["ru", "Russian"], ["zh", "Chinese"], ["ja", "Japanese"], ["ko", "Korean"]];
  const RESTART_LABELS = {
    wake_words: "wake words", wake_word_aliases: "wake word spellings",
    wake_word_model: "wake word model",
    whisper_model: "speech model", languages: "languages", speech_engine: "speech quality", log_file: "log file",
    arabic_speech: "Arabic speech recognition", munsit_api_key: "Munsit key",
  };
  const QUIET = 100; // a mic this quiet for a few seconds is probably muted (of 32768)
  const HEARD = 1500;
  let meter = { timer: null, quietSince: null, heardAt: 0, root: document };

  /* Shared with other pages (e.g. the first-start setup). */
  window.Settings = { micCard, voiceCard, startMeter, stopMeter };

  /* Which Settings cards are open, also after Abdoh starts again.
     AI and General stay open by default at the top; secondary cards start collapsed. */
  const cardOpen = (() => {
    try { return JSON.parse(store("abdoh.cards")) || {}; } catch (e) { return {}; }
  })();
  function keepOpen(key, open) {
    if (cardOpen[key] === open) return;
    cardOpen[key] = open;
    store("abdoh.cards", JSON.stringify(cardOpen));
  }
  const CARD_ICONS = {
    general: "sliders",
    voice: "volume",
    mic: "mic",
    wake: "wake",
    conversation: "say",
    speech: "captions",
    lamps: "lamp",
    shortcuts: "keyboard",
    codoh: "code",
    mail: "mail",
    phone: "phone",
  };

  function makeCollapsible(node, key, defaultOpen = false, fallbackSub = "") {
    if (!node || node.tagName === "DETAILS") return node;
    const box = el("details", { class: "card collapsible", id: node.id || null, "data-section": key, "data-part": key });
    const isOpen = Object.prototype.hasOwnProperty.call(cardOpen, key) ? cardOpen[key] : defaultOpen;
    box.open = isOpen;
    const h2 = node.querySelector(":scope > h2");
    const iconName = CARD_ICONS[key];
    if (h2 && iconName && !h2.querySelector("svg")) {
      h2.prepend(el("span", { html: svg(iconName), style: "display:contents" }));
    }
    const lead = node.querySelector(":scope > p.lead");
    const label = el("div", { class: "label" });
    if (h2) label.append(h2);
    const sub = el("small", {});
    if (lead) {
      while (lead.firstChild) sub.append(lead.firstChild);
      lead.remove();
    } else if (fallbackSub) {
      sub.textContent = fallbackSub;
    }
    if (sub.childNodes.length) label.append(sub);
    box.append(el("summary", {}, label, el("span", { class: "chev", html: svg("down") })));
    while (node.firstChild) box.append(node.firstChild);
    box.addEventListener("toggle", () => keepOpen(key, box.open));
    return box;
  }

  function card(title, lead, ...rows) {
    return el("div", { class: "card" }, el("h2", {}, title), lead ? el("p", { class: "lead" }, brief(lead, title)) : null, rows);
  }

  /* A choice with the value it has now, also when that isn't one of the usual ones (from the phone). */
  const withNow = (options, value, text) => (options.some(([v]) => v === value) ? options : [...options, [value, text]]);

  /* A number with its unit, saved when you're done typing. */
  function number(label, value, low, high, unit, save) {
    const input = el("input", { type: "number", class: "input compact", min: low, max: high, step: 1, value, "aria-label": label, style: "width:5.5em" });
    input.addEventListener("change", () => {
      const n = Math.min(high, Math.max(low, Math.round(Number(input.value)) || low));
      input.value = n;
      save(n);
    });
    return el("span", { class: "lesson-custom" }, input, el("small", {}, unit));
  }

  function select(options, value, onChange, label) {
    const node = el("select", { class: "input compact", "aria-label": label },
      options.map(([v, text]) => el("option", { value: v, selected: v === value }, text)));
    node.addEventListener("change", () => onChange(node.value, node));
    return node;
  }

  function restartBanner() {
    const pending = (App.restart || []).map((k) => RESTART_LABELS[k] || k);
    if (!pending.length) return null;
    return el("div", { class: "banner", "data-kind": "warn" },
      el("span", { html: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/></svg>', style: "display:contents" }),
      el("div", { class: "text" }, `Restart Abdoh to use your new ${pending.join(", ")}.`),
      el("button", { class: "btn small", onclick: () => call("restart") }, "Restart now"));
  }

  /* ---------- voice ---------- */

  const ENGLISH_VOICES = ["en_US-lessac-medium", "en_US-amy-medium", "en_US-ryan-medium", "en_US-joe-medium",
    "en_US-kristin-medium", "en_GB-alan-medium", "en_GB-cori-medium", "en_GB-jenny_dioco-medium"];
  const GERMAN_VOICES = ["de_DE-thorsten-medium", "de_DE-kerstin-medium"];
  /* Kokoro's English voices (speech/kokoro_voice.py): one download of about 330 MB for all. */
  const KOKORO = {
    "kokoro:af_heart": "Heart (American, Kokoro)", "kokoro:af_bella": "Bella (American, Kokoro)",
    "kokoro:am_michael": "Michael (American, Kokoro)", "kokoro:am_fenrir": "Fenrir (American, Kokoro)",
    "kokoro:bf_emma": "Emma (British, Kokoro)", "kokoro:bm_george": "George (British, Kokoro)",
  };
  ENGLISH_VOICES.push(...Object.keys(KOKORO));
  const isKokoro = (name) => typeof name === "string" && name.startsWith("kokoro:");

  /* Arabic: Piper's Kareem here, or one of Munsit's voices (in the cloud, with the Munsit key). */
  const KAREEM = "ar_JO-kareem-medium";

  function arabicVoiceRow(settings, munsit) {
    const current = settings.piper_voice_ar || KAREEM;
    const cloud = current.startsWith("munsit:");
    const list = (munsit && munsit.voices) || [];
    const options = [[KAREEM, "Kareem (this computer)"], ...list.map((v) => [v.name, v.label])];
    if (!options.some(([name]) => name === current)) options.push([current, cloud ? `${current.slice(7)} (Munsit)` : current]);
    const help = !settings.has_munsit_key
      ? "More natural ones come with a Munsit key (Speech recognition, below)."
      : cloud ? "Made in CNTXT AI's cloud. || Each sentence goes there. If it can't be reached, Kareem speaks."
        : munsit && !munsit.ok ? "Couldn't load Munsit's voices just now." : "Or one of Munsit's voices, in the cloud: by dialect.";
    return row("Arabic voice", help, el("div", { class: "btn-row" },
      select(options, current, (value) => saveSettings({ piper_voice_ar: value }), "Arabic voice"),
      testButton("Test", "ar")));
  }

  /* Plays a sample; every Test button waits (dimmed) until it has finished. */
  function testButton(label, language = "") {
    return el("button", { class: "btn small test-voice", onclick: async () => {
      const buttons = [...document.querySelectorAll(".test-voice")];
      buttons.forEach((b) => { b.disabled = true; });
      try { await call("test_voice", language); } finally { buttons.forEach((b) => { b.disabled = false; }); }
    } }, el("span", { html: svg("play") }), label);
  }

  let drawnVoices = null; // what the voice card was last drawn with (refreshModels draws it again)
  let drawnMunsit = null;

  /* `redraw`: whoever shows it draws it again (Setup has it too). */
  function voiceCard(voices, munsit, redraw = render) {
    drawnVoices = voices;
    drawnMunsit = munsit;
    const settings = App.settings;
    const list = (voices && voices.voices) || [];
    const speed = el("input", { type: "range", min: 120, max: 260, step: 5, value: settings.tts_rate, "aria-label": "Voice speed" });
    const speedText = el("small", {});
    const describeSpeed = () => {
      const v = Number(speed.value);
      speedText.textContent = `${v} words a minute${v < 160 ? " (slow)" : v > 205 ? " (fast)" : " (normal)"}`;
    };
    describeSpeed();
    speed.addEventListener("input", describeSpeed);
    speed.addEventListener("change", () => saveSettings({ tts_rate: Number(speed.value) }));
    const voiceOptions = [["", "Windows default voice"], ...list.map((v) => [v, v.replace(/ - .*$/, "")])];
    const natural = (settings.tts_engine || "piper") === "piper";
    const pretty = (name) => {  // "en_GB-jenny_dioco-medium" -> "Jenny Dioco (British)"
      if (isKokoro(name)) return KOKORO[name] || name;
      const [code, who] = name.split("-");
      const accent = { en_US: "American", en_GB: "British", de_DE: "German" }[code] || code;
      return `${who.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase())} (${accent})`;
    };
    const voicePick = (key, names, label, language) => el("div", { class: "btn-row" },
      select(names.map((n) => [n, pretty(n)]), settings[key], (value) => saveSettings({ [key]: value }), label),
      testButton("Test", language));
    const voiceBox = card("Voice", null,
      row("Voice replies", "Speak answers out loud. Turn off to only see them here.",
        toggle($("#voice-toggle").checked, (on) => call("set_voice", on), "Voice replies")),
      row("Kind of voice", natural
        ? "Made on this computer. || The first time Abdoh speaks a new language, its voice downloads (about 60 MB)."
        : "The Windows voice. Natural voices sound much better, especially in German.",
        select([["piper", "Natural (recommended)"], ["windows", "Windows voice"]], natural ? "piper" : "windows",
          (value) => saveSettings({ tts_engine: value }).then(() => redraw()), "Kind of voice")),
      natural ? row("English voice", isKokoro(settings.piper_voice_en) ? "A Kokoro voice: more natural. || The first time, about 330 MB download while the backup voice speaks." : null,
        voicePick("piper_voice_en", ENGLISH_VOICES, "English voice", "en")) : null,
      natural ? row("German voice", null, voicePick("piper_voice_de", GERMAN_VOICES, "German voice", "de")) : null,
      natural && (settings.languages || []).includes("ar") ? arabicVoiceRow(settings, munsit) : null,
      natural ? downloadRow() : null,
      row(natural ? "Backup voice" : "Voice", natural
        ? "Speaks only until a natural voice is ready."
        : list.length ? "For English. || Replies in other languages use a voice for that language, if Windows has one. Add voices in Windows Settings → Time & language → Speech." : "No voices found.",
        select(voiceOptions, settings.tts_voice || "", (value) => saveSettings({ tts_voice: value }), "Voice")),
      row("Speed", speedText, speed),
      natural ? null : row("Hear it", "Play a short sample with this voice and speed.", testButton("Test voice")));
    voiceBox.id = "voice-card";
    return voiceBox;
  }

  /* A natural voice downloading: how far along it is (hidden when nothing downloads). */
  function downloadRow() {
    const bar = el("i", {});
    const text = el("small", {});
    const line = el("div", { class: "row", id: "voice-download" },
      el("div", { class: "label" }, el("b", {}, "Getting a voice ready"), text),
      el("div", { class: "meter download" }, bar));
    line.update = () => {
      const d = App.voiceDownload;
      line.hidden = !d;
      if (!d) return;
      text.textContent = `The natural ${d.language} voice is downloading: ${d.percent}%. The backup voice speaks meanwhile.`;
      bar.style.width = `${d.percent}%`;
    };
    line.update();
    return line;
  }

  /* ---------- microphone ---------- */

  function micCard(mics) {
    const devices = (mics && mics.devices) || [];
    const fallback = devices.find((d) => d.default);
    const options = [["", `Windows default${fallback ? ` (${fallback.name})` : ""}`], ...devices.map((d) => [d.name, d.name])];
    const current = (mics && mics.current) || "";
    if (current && !devices.some((d) => d.name === current)) options.push([current, `${current} (not connected)`]);
    const using = mics && mics.using;
    const windows = el("div", { class: "mic-windows" });
    const card = el("div", { class: "card", id: "mic-card" }, el("h2", {}, "Microphone"),
      el("p", { class: "lead" }, "Abdoh listens with this microphone. Talk to see the level move."),
      row("Microphone", using ? el("span", { class: "warn-text" }, `It isn't connected, so Abdoh listens with ${using} until it's back.`) : null,
        select(options, current, async (value) => {
          if (await saveSettings({ mic_device: value })) showMicVolume(windows);
        }, "Microphone")),
      el("div", { class: "row stack" },
        el("div", { class: "meter", "aria-label": "Microphone level" }, el("i", { id: "mic-level" })),
        el("div", { class: "mic-status" }, el("span", { id: "mic-status" }, "Checking…"), el("div", { class: "spacer" }),
          el("button", { class: "btn small", onclick: () => call("open_sound_settings") }, "Windows sound settings"))),
      windows);
    showMicVolume(windows);
    return card;
  }

  /* The microphone's own volume in Windows: a quiet one makes Abdoh mishear you. */
  async function showMicVolume(box, state) {
    state = state || await call("mic_volume");
    if (!state || !state.ok) return box.replaceChildren();
    const low = state.muted || state.volume < 60;
    const text = state.muted ? "It's muted in Windows, so Abdoh can't hear you."
      : low ? `Its volume in Windows is only ${state.volume}%. Abdoh hears you better when it's higher.`
        : `Its volume in Windows is ${state.volume}%.`;
    box.replaceChildren(row("Windows volume", el("span", { class: low ? "warn-text" : "" }, text),
      low ? el("button", { class: "btn small primary", onclick: async (e) => {
        const button = e.currentTarget;
        button.disabled = true;
        const fixed = await call("fix_mic_volume");
        button.disabled = false;
        if (fixed && fixed.ok) { toast("Microphone turned up."); showMicVolume(box, fixed); }
        else if (fixed) toast(fixed.error, true);
      } }, state.muted ? "Unmute and turn up" : "Turn it up") : el("span", { class: "tag good" }, "Good")));
  }

  async function readMeter() {
    const bar = $("#mic-level", meter.root);
    const status = $("#mic-status", meter.root);
    if (!bar || !status) return stopMeter();
    let level = null;
    try { level = await App.api.mic_level(); } catch (e) { level = null; }
    const now = Date.now();
    if (level == null) {
      bar.style.width = "0%";
      status.textContent = "The microphone isn't open yet (Abdoh is starting, or it can't use it).";
      return;
    }
    const db = 20 * Math.log10(Math.max(level, 1) / 32768);
    bar.style.width = `${Math.max(0, Math.min(100, ((db + 60) / 60) * 100))}%`;
    if (level >= HEARD) meter.heardAt = now;
    if (level < QUIET) meter.quietSince = meter.quietSince || now;
    else meter.quietSince = null;
    if (meter.quietSince && now - meter.quietSince > 3000) {
      status.textContent = "Very quiet. Is the microphone muted? Check it in Windows' sound settings.";
      status.className = "warn-text";
    } else if (now - meter.heardAt < 1500) {
      status.textContent = "Hearing you.";
      if (meter.onHeard) meter.onHeard();
      status.className = "good-text";
    } else {
      status.textContent = "Listening. Say something to test it.";
      status.className = "";
    }
  }

  function startMeter(root = $("#settings-content"), onHeard = null) {
    stopMeter();
    meter = { timer: setInterval(readMeter, 120), quietSince: null, heardAt: 0, root, onHeard };
  }

  function stopMeter() {
    if (meter.timer) clearInterval(meter.timer);
    meter.timer = null;
  }

  /* ---------- wake word and hotkey ---------- */

  function wakeCard() {
    const settings = App.settings;
    const words = chipsInput(settings.wake_words || [], "Add a wake word, then press Enter", (values) => {
      if (values.length) saveSettings({ wake_words: values });
      else toast("Keep at least one wake word.", true);
    });
    const sensitivity = el("input", { type: "range", min: 0.3, max: 0.8, step: 0.05, value: settings.wake_word_threshold, "aria-label": "Wake word sensitivity" });
    sensitivity.addEventListener("change", () => saveSettings({ wake_word_threshold: Number(sensitivity.value) }));
    return card("Wake word and hotkey", null,
      el("div", { class: "row stack" }, el("div", { class: "label" }, el("b", {}, "Wake words"),
        el("small", {}, brief("Abdoh listens for “Hey Abdoh” and “Ya Abdoh”. || The words here are removed from what you say or type, so they never become part of a request.", "Wake words"))), words.box),
      row("Sensitivity", "Left: wakes more easily. Right: fewer false wake-ups.",
        el("div", { class: "range-wrap" }, sensitivity, el("div", { class: "range-ends" }, el("span", {}, "More easily"), el("span", {}, "Fewer mistakes")))),
      row("Only my voice", "Only you can wake it. The recordings stay on this computer. || You say “Hey Abdoh” ten times (some close, some from across the room) and talk for 20 seconds. Then you can move Sensitivity to the left without false wake-ups.", voiceCheck()),
      row("Keep unclear recordings", "For a day, only on this computer, to find out why. || When Abdoh hears you after its name but can't make out the words, it keeps that recording. Only those. Turning it off deletes them.",
        toggle(settings.keep_unclear_clips, (on, input) => saveSettings({ keep_unclear_clips: on }).then((ok) => { if (!ok) input.checked = !on; }), "Keep unclear recordings")),
      row("Longest request", "How long one request may be. It ends by itself when you stop talking.",
        number("Longest request", settings.max_record_seconds ?? 10, 3, 60, "seconds", (n) => saveSettings({ max_record_seconds: n }))),
      row("Hotkey", "Press it anywhere to talk without the wake word, or to stop a reply.", Shortcuts.one("talk")),
      row("Listening with", null, el("span", { class: "tag", id: "wake-engine" }, App.wakeText || "starting…")));
  }

  /* ---------- your voice check ---------- */

  const READ_ALOUD = "This morning was mild, so I walked to the bakery on the corner and bought fresh bread. " +
    "On the way back I called a friend, and we talked about the weekend, a film we both want to see, and where to have dinner. " +
    "Later I made coffee, read a few pages of my book, and answered some emails before lunch.";

  function voiceCheck() {
    const box = el("div", { class: "voice-check" });
    const show = async () => {
      const state = (await call("voice_check")) || {};
      if (state.starting) {  // Abdoh is still loading its models
        box.replaceChildren(el("span", { class: "tag" }, "Starting…"));
        if (box.isConnected || !box.parentNode) setTimeout(show, 1500);
        return;
      }
      if (!state.possible) return box.replaceChildren(el("span", { class: "tag" }, "Needs the wake word model"));
      const note = state.stale ? "It was made for another wake word model: teach it again." : "";
      box.replaceChildren(el("div", { class: "btn-row" },
        el("span", { class: state.active ? "tag good" : "tag" }, state.active ? "On" : "Off"),
        el("button", { class: state.active ? "btn small" : "btn small primary", onclick: () => teachVoice(box, show) },
          state.active ? "Teach it again" : "Teach it your voice"),
        state.active || state.recorded ? el("button", { class: "btn small", onclick: async () => {
          await call("forget_voice");
          toast("Your voice recordings are deleted. Any voice wakes Abdoh again.");
          show();
        } }, "Forget my voice") : null),
        ...(note ? [el("small", { class: "warn-text" }, note)] : []));
    };
    show();
    return box;
  }

  /* Why a recording wasn't taken, from how loud the microphone was meanwhile. */
  const MISSED = {
    silent: "Abdoh hears only silence. Is the microphone muted, or not allowed for apps in Windows? Fix it, then say it again.",
    low: "That was very quiet. Speak up or come closer, or turn the microphone up in Windows.",
    "": "I didn't hear that one. Once more, please.",
  };

  async function teachVoice(box, done) {
    let cancelled = false;
    const title = el("b", {});
    const hint = el("small", {});
    const bar = el("i", {});
    const fix = el("div", { class: "btn-row", hidden: true },
      el("button", { class: "btn small", onclick: () => call("open_mic_privacy") }, "Microphone privacy"),
      el("button", { class: "btn small", onclick: () => call("open_sound_settings") }, "Sound settings"));
    box.replaceChildren(el("div", { class: "voice-teach" }, title, hint, fix,
      el("div", { class: "meter" }, bar),
      el("div", { class: "btn-row" }, el("button", { class: "btn small", onclick: () => { cancelled = true; title.textContent = "Stopping..."; } }, "Cancel"))));
    const say = (text, help) => { title.textContent = text; hint.textContent = help; };
    const timer = setInterval(async () => {
      let level = null;
      try { level = await App.api.mic_level(); } catch (e) { level = null; }
      const db = 20 * Math.log10(Math.max(level || 1, 1) / 32768);
      bar.style.width = `${Math.max(0, Math.min(100, ((db + 60) / 60) * 100))}%`;
    }, 120);
    const record = async (from, to) => {
      let missed = null; // why the last one wasn't taken (MISSED), or null
      for (let n = from; n <= to && !cancelled;) {
        say(`Say “Hey Abdoh” (${n} of ${to})`, missed !== null ? MISSED[missed] || MISSED[""]
          : n <= 5 ? "Close to the laptop, the way you normally talk. Wait for the number to change after each one."
            : "Now from where you usually are: across the room, or a few steps away. Wait for the number to change.");
        fix.hidden = missed !== "silent" && missed !== "low";
        const result = await call("record_voice", "phrase", n);
        if (!result || !result.ok) { if (result) toast(result.error, true); return false; }
        missed = result.heard ? null : result.quiet || "";
        if (result.heard) n++;
      }
      fix.hidden = true;
      return !cancelled;
    };
    try {
      if (!(await record(1, 10))) return;
      say("Now read this aloud in your normal voice (20 seconds)", READ_ALOUD);
      const talk = await call("record_voice", "talk");
      if (cancelled || !talk) return;
      if (!talk.ok || !talk.heard) {
        return toast(talk.error || (talk.quiet === "silent" ? MISSED.silent : "I couldn't hear you talking. Try again."), true);
      }
      say("Learning your voice...", "This takes a few seconds.");
      let result = await call("train_voice");
      if (result && result.ok && result.total && result.passed < result.total - 2) {
        say(`It knew you in ${result.passed} of ${result.total}. Five more, please.`, "");
        if (!(await record(11, 15))) return;
        say("Learning your voice...", "This takes a few seconds.");
        result = await call("train_voice");
      }
      if (result && result.ok) toast("Done. Now only your voice wakes Abdoh.");
      else if (result) toast(result.error, true);
    } finally {
      clearInterval(timer);
      done();
    }
  }

  /* ---------- smart lamps ---------- */

  function lampsCard() {
    const body = el("div", {});
    const draw = (lamps) => {
      loadLamps(true); // the pickers in commands and modes see the change
      const kinds = (Lamps.options && Lamps.options.kinds) || {};
      const rows = lamps.map((lamp) => {
        const name = el("input", { class: "input", value: lamp.name, "aria-label": "Lamp name", style: "width:160px" });
        name.addEventListener("change", async () => {
          const result = await call("rename_lamp", lamp.mac, name.value);
          if (result && !result.ok) toast(result.error, true);
          else if (result) toast(`Say “turn on the ${name.value.trim().toLowerCase()}”.`);
        });
        const does = kinds[lamp.kind] ? `${kinds[lamp.kind][0].toUpperCase()}${kinds[lamp.kind].slice(1)}. ` : "";
        return row(lamp.name, `${does}On your network at ${lamp.ip}.`, el("div", { class: "btn-row" }, name,
          el("button", { class: "btn small", onclick: async () => {
            const result = await call("blink_lamp", lamp.mac);
            if (result && !result.ok) toast(result.error, true);
          } }, "Blink"),
          el("button", { class: "btn small", onclick: async () => {
            const result = await call("forget_lamp", lamp.mac);
            if (result && result.ok) draw(result.lamps);
          } }, "Forget")));
      });
      const find = el("button", { class: "btn small primary", onclick: async (e) => {
        const button = e.currentTarget;
        button.disabled = true;
        button.textContent = "Looking…";
        const result = await call("find_lamps");
        if (result && result.ok) {
          draw(result.lamps);
          if (!result.lamps.length) toast("No lamps answered. Is this computer on the same Wi-Fi as the lamps? In the WiZ app, under Settings → Security, allow all controls.", true);
        } else {
          button.disabled = false;
          button.textContent = "Find lamps";
          if (result) toast(result.error, true);
        }
      } }, "Find lamps");
      body.replaceChildren(...(rows.length ? rows : [el("p", { class: "faint" }, "No lamps yet. Set them up in the WiZ app on your Wi-Fi, then press Find lamps.")]),
        el("div", { class: "btn-row", style: "margin-top:10px" }, find));
    };
    call("lamps").then((state) => draw((state && state.lamps) || []));
    return card("Lamps", "WiZ smart lamps on your Wi-Fi. || Say “turn on the lamp”, “desk lamp blue”, “lights party fast” or “dim the lights to 30 percent”, or use them in your modes and commands.", body);
  }

  /* ---------- conversation ---------- */

  const LESSON_TIMES = [[0, "Off"], [60, "1 minute"], [120, "2 minutes (recommended)"], [300, "5 minutes"], [600, "10 minutes"]];

  /* How long Abdoh keeps listening in a lesson after the last word: a choice, your own number of
     minutes (Custom), or off. */
  function lessonListening(settings) {
    const seconds = Number(settings.lesson_listen_seconds ?? 120);
    const preset = LESSON_TIMES.some(([value]) => value === seconds);
    const minutes = el("input", { type: "number", class: "input compact", min: 1, max: 60, step: 1,
      value: preset ? 3 : Math.round((seconds / 60) * 10) / 10, "aria-label": "Minutes", style: "width:5.5em" });
    const custom = el("span", { class: "lesson-custom", hidden: preset }, minutes, el("small", {}, "minutes"));
    const saveMinutes = () => {
      const value = Math.min(60, Math.max(1, Number(minutes.value) || 1));
      minutes.value = value;
      return saveSettings({ lesson_listen_seconds: Math.round(value * 60) });
    };
    minutes.addEventListener("change", saveMinutes);
    const pick = select([...LESSON_TIMES.map(([value, text]) => [String(value), text]), ["custom", "Custom…"]],
      preset ? String(seconds) : "custom", (value) => {
        custom.hidden = value !== "custom";
        if (value === "custom") {
          saveMinutes();
          minutes.focus();
        } else saveSettings({ lesson_listen_seconds: Number(value) });
      }, "Keep listening in a lesson");
    return el("div", { class: "lesson-listening" }, pick, custom);
  }

  function conversationCard() {
    const settings = App.settings;
    const claude = settings.claude || {};
    const save = (changes, input, on) => saveSettings(changes).then((ok) => { if (!ok) input.checked = !on; });
    return card("Conversation", "How talking with Abdoh flows.",
      row("When it does something for you", "Play a short sound, or say what it did. || For “open Spotify”, “volume 30”, “work mode”. It speaks anyway if something goes wrong.",
        select([["sound", "A short sound"], ["words", "Say what it did"]], settings.confirm_actions || "sound",
          (value) => saveSettings({ confirm_actions: value }), "When it does something for you")),
      row("Keep listening after a reply", `Go on for a few seconds without “Hey Abdoh”. || After ${ai()} answers a question, not after Abdoh did something for you. Say “thanks” or just stay quiet to end.`,
        el("div", { class: "btn-row" },
          settings.follow_up_seconds > 0 ? number("Seconds it keeps listening", settings.follow_up_seconds, 1, 30, "seconds", (n) => saveSettings({ follow_up_seconds: n })) : null,
          toggle(settings.follow_up_seconds > 0, (on, input) => {
            if (!on) store("abdoh.followUp", String(settings.follow_up_seconds));  // back with the switch
            save({ follow_up_seconds: on ? Number(store("abdoh.followUp")) || 6 : 0 }, input, on).then(() => redraw("conversation"));
          }, "Keep listening after a reply"))),
      row("Longest spoken answer", "How many sentences an answer may have, at most.",
        number("Longest spoken answer", claude.voice_reply_max_sentences ?? 4, 1, 20, "sentences", (n) => saveSettings({ claude: { voice_reply_max_sentences: n } }))),
      row("Keep listening in a lesson", "No “Hey Abdoh” needed while a role explains on the board. || With this window open, just talk. It goes back to the wake word after this long without a word from either of you, when you hide the window, or when you tell it to stop listening. Off: always the wake word.",
        lessonListening(settings)),
      row("Watching your screen", "How often it looks while you ask it to watch. Each look uses a little of your plan. || Say “watch me fill this in and tell me if I get it wrong”. It looks at your screen when it changes, and you can talk without “Hey Abdoh”. Live: it checks several times a second and looks as soon as what you did settles, about half a second later. Say “stop watching” to end it; it also ends after 20 quiet minutes.",
        select(withNow([["live", "Live, as soon as it settles"], ["3", "At most every 3 seconds"], ["5", "At most every 5 seconds"], ["10", "At most every 10 seconds"], ["20", "At most every 20 seconds"]],
          settings.watch_live !== false ? "live" : String(Number(settings.watch_seconds ?? 5)), `At most every ${Number(settings.watch_seconds ?? 5)} seconds`),
          settings.watch_live !== false ? "live" : String(Number(settings.watch_seconds ?? 5)),
          (value) => saveSettings(value === "live" ? { watch_live: true } : { watch_live: false, watch_seconds: Number(value) }), "How quickly Abdoh reacts while watching")),
      row("Draw on your screen", `${Ai()} can point, circle and draw arrows right on it. Esc twice clears it. || It shows you where to click and what to read, one step at a time, like a teacher with a pen. Click where it points and it shows you the next step. Only you see the marks: they stay out of screenshots and never block a click.`,
        el("div", { class: "btn-row" },
          el("button", { class: "btn small", onclick: () => call("show_drawing") }, "Show me"),
          toggle(settings.draw_on_screen !== false, (on, input) => save({ draw_on_screen: on }, input, on).then(() => render()), "Draw on your screen"))),
      settings.draw_on_screen !== false ? row("Ink", "The colour, and how long a mark stays.",
        el("div", { class: "btn-row" },
          select([["cyan", "Cyan"], ["violet", "Violet"], ["green", "Green"], ["amber", "Amber"], ["pink", "Pink"], ["white", "White"]],
            settings.ink_color || "cyan", (value) => saveSettings({ ink_color: value }), "Ink colour"),
          select(withNow([["5", "5 seconds"], ["8", "8 seconds"], ["15", "15 seconds"], ["30", "30 seconds"], ["60", "A minute"]],
            String(Number(settings.ink_seconds ?? 15)), `${Number(settings.ink_seconds ?? 15)} seconds`),
            String(Number(settings.ink_seconds ?? 15)), (value) => saveSettings({ ink_seconds: Number(value) }), "How long marks stay"))) : null,
      row(`Answer ${ai()}'s questions right away`, `When ${ai()} asks you something, just answer.`,
        toggle(claude.listen_after_question, (on, input) => save({ claude: { listen_after_question: on } }, input, on), "Answer questions right away")),
      row("Stop when I start talking", App.hearing
        ? `Not available on this computer: ${App.hearing}.`
        : "Abdoh goes quiet as soon as it hears you. || Say “okay” and it goes on; say “wait” and it stops. Works best with headphones or the volume not too loud.",
        App.hearing ? null : toggle(settings.voice_interrupts, (on, input) => save({ voice_interrupts: on }, input, on).then(() => render()), "Stop when I start talking")),
      settings.voice_interrupts && !App.hearing ? row("How easily your voice stops Abdoh", "Higher reacts sooner; lower is for loud rooms, or when Abdoh stops by itself.",
        select([["low", "Low"], ["medium", "Medium (recommended)"], ["high", "High"]], settings.voice_interrupt_sensitivity,
          (value) => saveSettings({ voice_interrupt_sensitivity: value }), "How easily your voice stops Abdoh")) : null,
      row("Music and videos when Abdoh wakes",
        "While Abdoh listens and answers. || Pause stops the player if something is playing, and goes on when Abdoh is done.",
        select([
          ["pause", "Pause playback"],
          ["duck", `Lower volume (${settings.duck_percent}%)`],
          ["nothing", "Keep as is"],
        ], settings.wake_media_action || (settings.duck_others ? "duck" : "nothing"),
          (value) => saveSettings({ wake_media_action: value }).then(() => render()),
          "Music and videos when Abdoh wakes")),
      row("Live calls when Abdoh wakes",
        "Lower their volume, or leave them as they are.",
        select([
          ["duck", `Lower volume (${settings.duck_percent}%)`],
          ["nothing", "Keep as is"],
        ], settings.wake_call_action || (settings.duck_others ? "duck" : "nothing"),
          (value) => saveSettings({ wake_call_action: value }).then(() => render()),
          "Live calls when Abdoh wakes")),
      settings.duck_others !== false ? (() => {
        const duckRange = el("input", { type: "range", min: 0, max: 90, step: 5, value: settings.duck_percent ?? 30, "aria-label": "Lowered volume percent" });
        const duckText = el("small", {}, `Other sounds drop to ${settings.duck_percent ?? 30}% of their volume.`);
        duckRange.addEventListener("input", () => { duckText.textContent = `Other sounds drop to ${duckRange.value}% of their volume.`; });
        duckRange.addEventListener("change", () => saveSettings({ duck_percent: Number(duckRange.value) }));
        return row("Lowered volume limit", duckText, duckRange);
      })() : null,
      row("Wake during calls", "Off: “Hey Abdoh” does nothing in a call. The hotkey still works. || A call or meeting is when another app uses the microphone.",
        toggle(settings.wake_during_calls, (on, input) => save({ wake_during_calls: on }, input, on), "Wake during calls")),
      row("Speak up during calls", "Off: in a call, timers and reminders only ring. || Abdoh says nothing by itself then: no news, no finished work. It shows in the chat, and you hear about it after the call.",
        toggle(settings.speak_during_calls, (on, input) => save({ speak_during_calls: on }, input, on), "Speak up during calls")),
      row("Watching the screen during calls",
        "Whether it listens without “Hey Abdoh” then, too. || While Abdoh watches or controls your screen, it listens without the wake word. During a call it can go on as usual, tell the AI you're in a call, or wait for the wake word.",
        select([["listen", "Listen as usual"], ["warn", "Tell the AI I'm in a call"], ["stop", "Wait for the wake word"]],
          settings.watching_in_calls || "listen", (value) => saveSettings({ watching_in_calls: value }), "Watching the screen during calls")),
      row("When you talk to someone else",
        "How sure it must be that you mean it. || While Abdoh listens without “Hey Abdoh” (a lesson, watching or controlling your screen, right after an answer), it hears what you say to others too. It decides from what the two of you are doing and what was said just before. Alone at home? Choose “Everything is for it”.",
        select([["smart", "Decide from what we're doing"], ["strict", "Only when it's clearly for it"], ["all", "Everything is for it"]],
          settings.side_talk || "smart", (value) => saveSettings({ side_talk: value }), "When you talk to someone else")),
      row("Show what wasn't for Abdoh", "Faintly in the chat, with “It was for you” to put it right. || It's gone when the window is opened again: what you say to others isn't kept.",
        toggle(settings.show_not_for_me !== false, (on, input) => save({ show_not_for_me: on }, input, on), "Show what wasn't for Abdoh")),
      row("Interrupt with the wake word", "Say “Hey Abdoh” while Abdoh is talking to stop it and say something new.",
        toggle(settings.wake_word_interrupts, (on, input) => save({ wake_word_interrupts: on }, input, on), "Interrupt with the wake word")));
  }

  /* ---------- Codoh (standalone coding app connector) ---------- */

  function codohCard() {
    const settings = App.settings;
    const statusBox = el("div", { class: "btn-row" }, el("span", { class: "tag" }, "Checking…"));
    const statusHelp = el("small", {}, "Checking whether standalone Codoh is running on this computer…");
    const draw = (st) => {
      const connected = Boolean(st && (st.connected || st.running));
      const installed = Boolean(st && st.installed);
      const ver = st && st.version ? ` v${st.version}` : "";
      let tag, help;
      if (connected) {
        tag = el("span", { class: "tag good" }, el("span", { html: svg("check"), style: "display:contents" }), `Connected${ver}`);
        const extra = [];
        if (st.running_chats) extra.push(`${st.running_chats} running`);
        if (st.waiting_chats) extra.push(`${st.waiting_chats} waiting`);
        help = extra.length
          ? `Linked (${extra.join(", ")}). Say “what is Codoh doing?” or “tell Codoh …”.`
          : "Linked. Say “what is Codoh doing?” or “tell Codoh …”.";
      } else if (installed) {
        tag = el("span", { class: "tag" }, "Installed (not running)");
        help = "Codoh is installed on this computer. Open it to connect it with Abdoh over localhost.";
      } else {
        tag = el("span", { class: "tag" }, "Not installed");
        help = "Codoh is a separate app for coding with AI agents.";
      }
      statusHelp.textContent = help;
      const buttons = [tag];
      if (connected || installed) {
        buttons.push(el("button", {
          class: connected ? "btn small" : "btn small primary",
          type: "button",
          onclick: async (e) => {
            const btn = e.currentTarget;
            btn.disabled = true;
            const res = await call("open_codoh");
            btn.disabled = false;
            if (res && res.ok) {
              toast(connected ? "Switched to Codoh." : "Opening Codoh…");
              setTimeout(refresh, 1500);
            } else if (res && res.error) {
              toast(res.error, true);
            }
          },
        }, "Open Codoh"));
      }
      statusBox.replaceChildren(...buttons);
    };
    const refresh = async () => {
      const st = await call("codoh_link_state");
      if (statusBox.isConnected || !statusBox.parentNode) draw(st);
    };
    refresh();
    const statusRow = row("Status", null, statusBox);
    statusRow.querySelector(".label").append(statusHelp);
    const box = card(
      "Codoh (Coding App)",
      "Ask Abdoh about your coding chats. || An optional link on this computer to Codoh, the coding app. Codoh tells you itself when a chat is done or needs you.",
      statusRow,
    );
    box.id = "codoh-card";
    return box;
  }

  /* ---------- speech recognition ---------- */

  /* On a suitable graphics card speech recognition runs there: the switch, and how it's going. */
  const GPU_HINT = "Faster, with less memory. Downloads 2.4 GB once. || Needs a graphics card with 4 GB or more of its own.";

  function gpuRow(settings) {
    const line = row("Use the graphics card", App.gpu || GPU_HINT,
      toggle(settings.use_gpu, (on, input) => saveSettings({ use_gpu: on }).then((ok) => { if (!ok) input.checked = !on; }), "Use the graphics card"));
    line.querySelector("small").id = "gpu-status";
    return line;
  }

  function speechCard(models) {
    const settings = App.settings;
    const picked = models && models.speech_model && models.chosen_fits
      ? (models.speech || []).find((m) => m.id === models.speech_model) : null;
    const chosen = new Set(settings.languages || ["en"]);
    /* Arabic can go to Munsit (in the cloud): then the model here only needs the others. */
    const munsit = chosen.has("ar") && settings.arabic_speech === "munsit" && settings.has_munsit_key;
    const local = new Set([...chosen].filter((c) => !(munsit && c === "ar")));
    if (!local.size) local.add("en");
    /* Parakeet (fast, accurate) understands these; anything else is Whisper. */
    const FAST = ["bg", "hr", "cs", "da", "nl", "en", "et", "fi", "fr", "de", "el", "hu", "it", "lv", "lt", "mt", "pl", "pt", "ro", "sk", "sl", "es", "sv", "ru", "uk"];
    const fast = [...local].every((c) => FAST.includes(c)) && (local.size === 1 || [...local].every((c) => c === "en" || c === "de"));
    const picks = el("div", { class: "picks" }, LANGUAGES.map(([code, name]) => {
      const button = el("button", { class: chosen.has(code) ? "pick on" : "pick", "aria-pressed": chosen.has(code) ? "true" : "false" }, name);
      button.addEventListener("click", async () => {
        const next = LANGUAGES.map(([c]) => c).filter((c) => (c === code ? !chosen.has(c) : chosen.has(c)));
        if (!next.length) return toast("Keep at least one language.", true);
        if (await saveSettings({ languages: next })) { refreshModels(); redrawVoice(); }
      });
      return button;
    }));
    const lighter = settings.speech_engine === "whisper";
    const how = munsit ? "Arabic goes to Munsit; the others stay on this computer."
      : !fast ? "These need the Whisper model below, which is slower."
      : lighter ? "The lighter Whisper model: less memory, more mistakes."
        : "English and German always work. || Abdoh hears which one you spoke, with the fastest and most accurate model. Add any other language you speak here.";
    return card("Speech recognition", munsit ? "Arabic is sent to Munsit; everything else runs on this computer."
      : "Everything runs on this computer.",
      el("div", { class: "row stack" }, el("div", { class: "label" }, el("b", {}, "Languages you speak to Abdoh"), el("small", {}, brief(how, "Languages"))), picks),
      ...(chosen.has("ar") ? arabicRows(settings) : []),
      picked ? row("Model", `${picked.name}, chosen in Advanced below.`,
        el("button", { class: "btn small", onclick: openAdvanced }, "Change")) : null,
      fast && !picked ? row("Quality", "Best accuracy uses about 700 MB more memory (less on a graphics card).",
        select([["auto", "Best accuracy (recommended)"], ["whisper", "Lighter"]], lighter ? "whisper" : "auto",
          (value) => saveSettings({ speech_engine: value }).then((ok) => ok && refreshModels()), "Speech quality")) : null,
      fast && !lighter && (!picked || picked.gpu) ? gpuRow(settings) : null,
      picked ? null : !fast || lighter ? row("Whisper model", (MODELS.find(([v]) => v === settings.whisper_model) || ["", "", ""])[2],
        select(MODELS.map(([v, label]) => [v, label]).concat(MODELS.some(([v]) => v === settings.whisper_model) ? [] : [[settings.whisper_model, settings.whisper_model]]),
          settings.whisper_model, (value) => saveSettings({ whisper_model: value }), "Whisper model")) : null);
  }

  /* Arabic: Whisper here, or Munsit (CNTXT AI's Arabic model) in the cloud, with its key. */
  const MUNSIT_URL = "https://app.munsit.com/en/api-keys";

  function arabicRows(settings) {
    const rows = [row("Arabic", settings.arabic_speech === "munsit"
      ? "What you say in Arabic is sent to CNTXT AI's cloud. || Munsit is made for Arabic and its dialects. English and other languages stay on this computer."
      : "Whisper, on this computer. || Munsit (in the cloud) is usually faster and more accurate for Arabic.",
      select([["whisper", "Whisper (this computer)"], ["munsit", "Munsit (cloud)"]], settings.arabic_speech || "whisper",
        (value) => saveSettings({ arabic_speech: value }).then((ok) => ok && refreshModels()), "Arabic speech recognition"))];
    if (settings.arabic_speech !== "munsit") return rows;
    if (!settings.has_munsit_key) {
      const input = el("input", { class: "input", type: "password", placeholder: "Munsit API key", autocomplete: "off", style: "width:220px", "aria-label": "Munsit key" });
      const save = el("button", { class: "btn small", onclick: async (e) => {
        if (!input.value.trim()) return;
        if (await setMunsitKey(e.currentTarget, input.value)) toast("Munsit key saved.");
      } }, "Save key");
      input.addEventListener("keydown", (e) => { if (e.key === "Enter") save.click(); });
      rows.push(row("Munsit key", el("span", {}, "Make one on ", el("a", { href: "#", onclick: (e) => { e.preventDefault(); call("open_link", MUNSIT_URL); } }, "Munsit"),
        ". Until it's saved, Whisper hears Arabic. Stays on this computer. ", window.KeyHelp ? window.KeyHelp.howTo("munsit") : null),
        el("div", { class: "btn-row" }, input, save)));
    } else {
      rows.push(row("Munsit key", "Saved on this computer only.",
        el("button", { class: "btn small danger", onclick: async (e) => {
          if (await setMunsitKey(e.currentTarget, "")) toast("Munsit key removed.");
        } }, "Remove key")));
    }
    return rows;
  }

  async function setMunsitKey(button, key) {
    button.disabled = true;
    const result = await call("set_munsit_key", key);
    button.disabled = false;
    if (!result) return false;
    if (!result.ok) { toast(result.error, true); return false; }
    App.settings = result.settings;
    App.restart = result.restart || [];
    for (const page of Object.values(App.pages)) if (page.settingsChanged) page.settingsChanged();
    refreshModels();
    redrawVoice();  // Munsit's voices come with its key
    return true;
  }

  /* ---------- advanced: choosing the models (abdoh/models.py) ---------- */

  const mb = (n) => (n >= 1000 ? `${(n / 1000).toFixed(1)} GB` : `${n} MB`);

  function openAdvanced() {
    const box = $("#advanced-card");
    if (box) { reveal(box); box.open = true; box.scrollIntoView({ behavior: "smooth", block: "start" }); }
  }

  function advancedCard(models) {
    if (!models) return null;
    const box = el("details", { class: "card advanced", id: "advanced-card", "data-part": "advanced" });
    box.open = !!cardOpen.advanced;
    box.addEventListener("toggle", () => {
      keepOpen("advanced", box.open);
      if (box.open) loadLog();
    });
    const languages = (App.settings.languages || ["en"]).map((c) => (LANGUAGES.find(([code]) => code === c) || [c, c])[1]);
    const custom = !!App.settings.speech_model || (App.settings.tts_engine || "piper") !== "piper" || isKokoro(App.settings.piper_voice_en);
    const unfit = App.settings.speech_model && !models.chosen_fits;
    box.append(...[
      el("summary", {},
        el("div", { class: "label" }, el("h2", {}, el("span", { html: svg("wrench"), style: "display:contents" }), "Advanced"),
          el("small", {}, "The speech and voice models, and Abdoh's log.")),
        el("span", { class: "chev", html: svg("down") })),
      el("div", { class: "advanced-group" }, "Speech recognition"),
      el("p", { class: "advanced-lead" }, brief(`The models that understand ${languages.join(" and ")}. || Choosing one downloads it while Abdoh keeps listening, switches when it's ready, and deletes the one it replaced if that was downloaded.`, "Models")),
      unfit ? el("p", { class: "error-text" }, "The model you chose doesn't understand your languages, so Abdoh uses the recommended one.") : null,
      el("div", { class: "model-list", id: "speech-models" }, (models.speech || []).map((m) => speechItem(m, models))),
      el("div", { class: "advanced-group" }, "Voice"),
      el("div", { class: "model-list" }, voiceItems()),
      custom ? el("div", { class: "advanced-back" },
        el("small", {}, "As Abdoh comes. Downloaded models you no longer use are deleted."),
        el("button", { class: "btn small", onclick: backToRecommended }, "Back to recommended")) : null,
      ...logPart(),
    ].filter(Boolean)); // append() would write out a null
    if (box.open) setTimeout(loadLog, 0);
    return box;
  }

  /* ---------- Advanced → Log: what Abdoh heard, did and why ---------- */

  const logView = { problems: false, search: "", entries: [], timer: null };
  const LEVELS = { DEBUG: "Debug", INFO: "Info", WARNING: "Warning", ERROR: "Error", CRITICAL: "Error" };

  function logPart() {
    const search = el("input", { placeholder: "Search the log", "aria-label": "Search the log", value: logView.search });
    search.addEventListener("input", () => {
      logView.search = search.value;
      clearTimeout(logView.timer);
      logView.timer = setTimeout(loadLog, 250);
    });
    const choice = (problems, text) => el("button", {
      class: logView.problems === problems ? "seg-btn on" : "seg-btn", type: "button",
      onclick: (e) => {
        logView.problems = problems;
        e.currentTarget.parentNode.querySelectorAll(".seg-btn").forEach((b) => b.classList.toggle("on", b === e.currentTarget));
        loadLog();
      },
    }, text);
    return [
      el("div", { class: "advanced-group", id: "log-part" }, "Log"),
      el("p", { class: "advanced-lead" }, brief("What Abdoh heard, did and why, today and yesterday. || Older days are deleted. Abdoh can read it too: ask “why did you stop talking?” or “check your logs”.", "Log")),
      el("div", { class: "log-view" },
        el("div", { class: "log-tools" },
          el("div", { class: "seg", role: "group", "aria-label": "Which entries" },
            choice(false, "Everything"), choice(true, el("span", {}, "Problems ", el("span", { class: "seg-count", id: "log-problems" })))),
          el("label", { class: "search log-search", html: svg("search") }, search),
          el("button", { class: "btn small", type: "button", title: "Read the log again", onclick: loadLog }, "Refresh"),
          el("button", { class: "btn small", type: "button", onclick: copyLog }, "Copy"),
          el("button", { class: "btn small", type: "button", onclick: async () => {
            if (!(await call("open_log"))) toast("There's no log file yet.", true);
          } }, "Open file")),
        el("div", { class: "log-list", id: "log-list", role: "log", "aria-live": "off" }, el("p", { class: "log-empty" }, "Reading the log…")),
        el("div", { class: "log-foot" },
          el("small", { id: "log-count" }),
          el("button", { class: "btn small", type: "button", onclick: askAbout }, "Ask Abdoh what happened"))),
    ];
  }

  async function loadLog() {
    const list = $("#log-list");
    if (!list) return;
    const result = await call("logs", logView.problems, logView.search, 400);
    if (!result || !$("#log-list")) return;
    if (!result.ok) { list.replaceChildren(el("p", { class: "log-empty" }, result.error)); return; }
    logView.entries = result.entries;
    const problems = $("#log-problems");
    if (problems) problems.textContent = result.problems ? String(result.problems) : "";
    $("#log-count").textContent = result.entries.length
      ? (logView.problems || logView.search
        ? `${result.entries.length} of ${result.total} entries, newest first`
        : `${result.entries.length === result.total ? "All" : `The latest ${result.entries.length} of`} ${result.total} entries, newest first`)
      : "";
    if (!result.entries.length) {
      const why = logView.search ? "Nothing matches your search." : logView.problems ? "No problems today or yesterday." : "Nothing in the log yet.";
      list.replaceChildren(el("p", { class: "log-empty" }, why));
      return;
    }
    let day = "";
    const rows = [];
    for (const e of result.entries) {
      if (e.day !== day) {
        day = e.day;
        rows.push(el("div", { class: "log-day" }, day === "today" ? "Today" : day === "yesterday" ? "Yesterday" : day));
      }
      const text = el("div", { class: "log-text" }, e.text);
      if (e.details) text.append(el("details", {}, el("summary", {}, "Details"), el("pre", {}, e.details)));
      rows.push(el("div", { class: "log-row", "data-level": e.level },
        el("span", { class: "log-time" }, e.time),
        el("span", { class: "log-level" }, LEVELS[e.level] || e.level),
        el("span", { class: "log-part" }, e.part),
        text));
    }
    list.replaceChildren(...rows);
  }

  async function copyLog() {
    const lines = logView.entries.slice().reverse().map((e) => `${e.day} ${e.time} ${e.level} ${e.part}: ${e.text}${e.details ? `\n${e.details}` : ""}`);
    if (!lines.length) { toast("Nothing to copy.", true); return; }
    try {
      await navigator.clipboard.writeText(lines.join("\n"));
      toast(`Copied ${lines.length} entries.`);
    } catch (e) {
      toast("Couldn't copy. Use Open file instead.", true);
    }
  }

  async function askAbout() {
    const asked = logView.problems || !logView.search ? "Check your log: did anything go wrong recently, and why?" : `Check your log about “${logView.search}”: what happened?`;
    if (await call("send", asked)) showPage("home");
  }

  /* A model in a line: what it understands and what it downloads; how good and quick, in Details. */
  function modelLine(line) {
    const parts = line.split(/(?<=\.) (?=[A-Z])/);
    const now = parts.filter((p, i) => i === 0 || p.startsWith("Downloads") || p.startsWith("Comes with"));
    const more = parts.filter((p) => !now.includes(p));
    return more.length ? brief(`${now.join(" ")} || ${more.join(" ")}`) : line;
  }

  function speechItem(m, models) {
    const status = models.status || {};
    const mine = status.id === m.id;
    const busy = mine && (status.state === "downloading" || status.state === "switching") && !m.using;
    const failed = mine && status.state === "failed" && !m.using;
    const current = (models.speech || []).find((x) => x.using);
    let action = null;
    if (busy) action = el("button", { class: "btn small", onclick: () => cancel(models) }, "Cancel");
    else if (!m.using) action = el("button", { class: "btn small", onclick: () => choose(m, current) }, m.ready ? "Use" : "Download and use");
    const item = el("div", { class: m.using ? "model-item using" : "model-item", "data-model": m.id },
      el("div", { class: "model-text" },
        el("div", { class: "model-name" }, el("b", {}, m.name),
          m.recommended ? el("span", { class: "tag good" }, "Recommended") : null,
          m.using ? el("span", { class: "tag on" }, "In use") : null),
        el("small", {}, modelLine(m.line))),
      action);
    if (busy) item.append(progressLine(status, m, current));
    if (failed) item.append(el("p", { class: "error-text model-note" }, `${m.name} isn't ready: ${status.error} Abdoh keeps using ${current ? current.name : "the model it has"}. Try again later.`));
    return item;
  }

  function progressLine(status, m, current) {
    const downloading = status.state === "downloading";
    const percent = downloading ? status.percent || 0 : 100;
    const keeps = current ? ` Abdoh keeps using ${current.name} meanwhile.` : "";
    return el("div", { class: "model-progress", id: "model-progress" },
      el("div", { class: "meter download" }, el("i", { style: `width:${percent}%` })),
      el("small", {}, downloading ? `Downloading: ${percent}% of ${mb(m.size_mb)}.${keeps}` : `Loading ${m.name}…${keeps}`));
  }

  async function choose(m, current) {
    if (!m.ready && m.size_mb) {
      const now = current ? ` Abdoh keeps using ${current.name} until it's ready.` : "";
      if (!(await confirmBox(`${m.name} downloads ${mb(m.size_mb)}.${now}`, "Download"))) return;
    }
    if (await saveSettings({ speech_model: m.recommended ? "" : m.id }, true)) refreshModels();
  }

  async function cancel(models) {
    const current = (models.speech || []).find((x) => x.using);
    const back = !current || current.recommended ? "" : current.id;
    if (await saveSettings({ speech_model: back }, true)) { toast("Cancelled."); refreshModels(); }
  }

  async function backToRecommended() {
    const changes = { speech_model: "", tts_engine: "piper" };
    if (isKokoro(App.settings.piper_voice_en)) changes.piper_voice_en = "en_US-lessac-medium";
    if (await saveSettings(changes, true)) { toast("Back to the recommended models."); refreshModels(); }
  }

  /* Piper (recommended), Kokoro for English (with Piper for German), or the Windows voice. */
  function voiceItems() {
    const engine = App.settings.tts_engine || "piper";
    const restart = (App.restart || []).includes("tts_engine");
    const kokoro = engine === "piper" && isKokoro(App.settings.piper_voice_en);
    const now = engine === "windows" ? "windows" : kokoro ? "kokoro" : "piper";
    const VOICES = [
      ["piper", "Natural voices (Piper)", "Made on this computer. || English and German. Another language's voice downloads once, about 60 MB.", true,
        { tts_engine: "piper", piper_voice_en: "en_US-lessac-medium" }],
      ["kokoro", "Kokoro for English", "More natural English voices. Downloads 330 MB once. || American and British: choose one under Voice above. German stays with Piper. Processor only, about as quick as Piper.", false,
        { tts_engine: "piper", piper_voice_en: "kokoro:af_heart" }],
      ["windows", "Windows voice", "Nothing to download, but they sound flat, especially in German.", false,
        { tts_engine: "windows" }],
    ];
    return VOICES.map(([id, name, line, recommended, changes]) => {
      const mine = now === id;
      const later = mine && restart && id !== "kokoro";
      return el("div", { class: mine ? "model-item using" : "model-item" },
        el("div", { class: "model-text" },
          el("div", { class: "model-name" }, el("b", {}, name),
            recommended ? el("span", { class: "tag good" }, "Recommended") : null,
            mine ? el("span", { class: "tag on" }, later ? "After a restart" : "In use") : null),
          el("small", {}, brief(line, name))),
        mine
          ? later ? el("button", { class: "btn small", onclick: () => call("restart") }, "Restart now") : null
          : el("button", { class: "btn small", onclick: () => saveSettings(changes, true).then((ok) => ok && refreshModels()) }, "Use"));
    });
  }

  /* The voice card drawn again in place: its Arabic voice comes and goes with Arabic. */
  async function redrawVoice() {
    const old = $("#voice-card");
    if (!old) return;
    if (!(drawnMunsit && drawnMunsit.ok) && App.settings.has_munsit_key) drawnMunsit = await call("munsit_voices");
    old.replaceWith(makeCollapsible(voiceCard(drawnVoices, drawnMunsit), "voice", false,
      "Voices for each language, speaking speed, and voice replies."));
    pageTools("settings");
  }

  /* The speech card and Advanced drawn again in place (not the whole page): after a model's
     news, or a change to the languages or speech recognition. */
  async function refreshModels() {
    const models = await call("models");
    const old = $("#advanced-card");
    if (models && old) old.replaceWith(advancedCard(models));
    const speech = $("#speech-card");
    if (speech) {
      const next = speechCard(models);
      next.id = "speech-card";
      speech.replaceWith(makeCollapsible(next, "speech", false));
    }
    pageTools("settings");
  }

  /* ---------- updates: found, downloaded and installed right here ---------- */

  function updateRow(settings) {
    const text = el("small", {});
    const notesSlot = el("div", {});
    const controls = el("div", { class: "btn-row update-controls", id: "update-controls" });
    const check = el("button", { class: "btn small", onclick: async (e) => {
      const button = e.currentTarget; // gone from the event once we've awaited
      button.disabled = true;
      const update = await checkUpdate(true);
      button.disabled = false;
      if (update && !update.available) toast("You have the latest version.");
      controls.refresh();
    } }, "Check now");
    const onOff = toggle(settings.check_updates, (on, input) => saveSettings({ check_updates: on }).then((ok) => { if (!ok) input.checked = !on; }), "Check for updates");
    controls.refresh = () => {
      const update = App.update;
      const going = App.updating && App.updating.state;
      notesSlot.replaceChildren();
      if (going === "downloading") {
        const percent = App.updating.percent || 0;
        text.textContent = `Downloading Abdoh ${App.updating.version}: ${percent}%. Abdoh works as usual meanwhile.`;
        controls.replaceChildren(el("div", { class: "update-bar", role: "progressbar", "aria-valuenow": percent, "aria-valuemin": 0, "aria-valuemax": 100 },
          el("i", { style: `width:${percent}%` })));
      } else if (going === "installing") {
        text.textContent = `Installing Abdoh ${App.updating.version}: Abdoh closes now and opens again in a moment.`;
        controls.replaceChildren();
      } else if (update && update.available) {
        text.textContent = going === "failed"
          ? `${App.updating.error} You have ${App.version}.`
          : `Abdoh ${update.version} is out. You have ${App.version}. Installing downloads it here; Abdoh then closes and opens again, updated.`;
        if (update.notes && typeof renderUpdateNotes === "function") {
          notesSlot.append(renderUpdateNotes(update.notes, "update-notes-box"));
        }
        const btns = [
          el("button", { class: "btn small primary", onclick: async (e) => {
            e.currentTarget.disabled = true;
            await installUpdate();
            controls.refresh();
          } }, going === "failed" ? "Try again" : "Install now"),
        ];
        if ((update.notes || update.url) && typeof openUpdateNotes === "function") {
          btns.push(el("button", { class: "btn small", onclick: () => openUpdateNotes(update) }, "What's new"));
        }
        btns.push(onOff);
        controls.replaceChildren(...btns);
      } else {
        text.textContent = `Look for a new version of Abdoh once a day. You have ${App.version}.`;
        controls.replaceChildren(check, onOff);
      }
    };
    controls.refresh();
    const line = row("Updates", null, controls);
    line.querySelector(".label").append(text, notesSlot);
    return line;
  }

  /* ---------- general ---------- */

  function themePicker(current) {
    const choices = [["system", "Same as Windows"], ["light", "Light"], ["dark", "Dark"]];
    const group = el("div", { class: "seg", role: "group", id: "theme-picker", "aria-label": "Appearance" });
    const buttons = choices.map(([value, label]) => {
      const btn = el("button", {
        class: value === current ? "seg-btn on" : "seg-btn",
        type: "button",
        "data-theme-choice": value,
        "aria-pressed": value === current ? "true" : "false",
        onclick: async () => {
          buttons.forEach((b) => {
            const on = b === btn;
            b.classList.toggle("on", on);
            b.setAttribute("aria-pressed", on ? "true" : "false");
          });
          store("abdoh.theme", value);
          applyTheme(value);
          await saveSettings({ theme: value });
        },
      }, label);
      return btn;
    });
    group.append(...buttons);
    return group;
  }

  function generalCard(login) {
    const settings = App.settings;
    const theme = settings.theme || store("abdoh.theme") || "system";
    const box = card("General", "Appearance, startup, updates, and your Abdoh files.",
      row("Appearance", "Switch Abdoh between light, dark, or matching Windows.", themePicker(theme)),
      row("Start Abdoh when I sign in", "Abdoh starts in the tray when you sign in to Windows.",
        toggle(login && login.on, async (on, input) => {
          input.disabled = true;
          const result = await call("set_login_item", on);
          input.disabled = false;
          if (!result || !result.ok) {
            input.checked = !on;
            if (result) toast(result.error, true);
          } else toast(on ? "Abdoh will start when you sign in." : "Abdoh won't start by itself.");
        }, "Start at sign-in")),
      row("Quiet hours", "Routine news waits. Urgent news, timers, reminders and wake-up calls don't.",
        TimeRange.control({ label: "Quiet hours", on: settings.quiet_hours_on, hours: settings.quiet_hours, input: "input compact",
          save: async ({ on, hours }) => {
            const saved = await saveSettings(hours ? { quiet_hours: hours } : { quiet_hours_on: on }, true);
            if (saved) toast(hours ? `Quiet from ${hours.replace("-", " to ")}.` : on ? "Quiet hours are on." : "No quiet hours: routine news comes at any time.");
            return saved;
          } })),
      updateRow(settings),
      row("AI reads unclear dates", "When a date field can't read what you typed, Enter asks the AI. Typing mistakes are understood without it.",
        toggle(settings.dates_with_ai !== false, (on, input) => saveSettings({ dates_with_ai: on }).then((ok) => { if (!ok) input.checked = !on; }), "AI reads unclear dates")),
      row("Your files", "Settings, commands and logs.",
        el("div", { class: "btn-row" },
          el("button", { class: "btn small", onclick: () => call("open_folder", "data") }, "Open data folder"),
          el("button", { class: "btn small", onclick: () => call("open_folder", "logs") }, "Open logs"))),
      row("Backup", "Settings, commands, modes and more in one file. Never keys or passwords.",
        el("div", { class: "btn-row" },
          el("button", { class: "btn small", onclick: () => need("backup.js").then(() => Backup.save()) }, "Save…"),
          el("button", { class: "btn small", onclick: () => need("backup.js").then(() => Backup.load({ loaded: () => settingChanged(null), undo: (id) => id })) }, "Load…"))),
      row("Your layout", "Pages, cards and lists as you arranged and named them (Customize, in the sidebar).",
        el("button", { class: "btn small", disabled: !Arrange.any(), onclick: async (e) => {
          const button = e.currentTarget;
          if (!(await confirmBox("Everything goes back to its usual place, and what you hid shows again.", "Reset everything"))) return;
          Arrange.changed(await call("layout_reset"));
          arrangeSidebar();
          arrangeHome();
          button.disabled = true;
          render();
        } }, "Reset everything")),
      row("First-start setup", "Check the microphone and the voice, and connect your AI, step by step.",
        el("button", { class: "btn small", onclick: () => window.Setup && window.Setup.open() }, "Run setup again")));
    box.id = "general-card";
    return box;
  }

  /* ---------- the page ---------- */

  let usual = [];  // the cards there are, in the usual order
  const titleOf = (card) => [...card.querySelector("summary h2").childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent).join("").trim();

  /* Other names people look for (the names on the page are found by themselves). */
  const ALSO = {
    "Microphone": "mic headset input", "Appearance": "dark light theme mode colours looks", "Updates": "version new", "Quiet hours": "night do not disturb silent sleep routines", "Speed": "faster slower voice",
    "Start Abdoh when I sign in": "startup autostart boot login", "Your files": "data folder logs", "Hotkey": "shortcut keyboard keys",
    "Voice replies": "speak talk sound mute silent", "Wake words": "hey abdoh name", "Languages you speak to Abdoh": "german arabic english",
    "Windows volume": "loud quiet microphone level", "Use the graphics card": "gpu", "Draw on your screen": "ink pen",
    "Use Abdoh from your phone": "mobile iphone android tailscale", "Your email": "mail gmail outlook imap", "Google Calendar": "events appointments",
    "Desk lamp": "light bulb", "First-start setup": "wizard tutorial", "Your layout": "customize arrange reset", "Backup": "export import transfer new computer save load",
  };
  const finder = Find.field({
    label: "Search settings",
    items: (give) => give(Find.rows($("#settings-content"), ALSO)),
    pick: ({ node }) => goTo(node.closest(".row, .ai-account, .model-item, .phone-step") || node.closest(".card") || node),
  });

  Keys.add({ id: "palette", group: "Abdoh", label: "Search everything, or ask Abdoh", keys: "ctrl+k", when: () => !$(".modal-back"),
    run: () => { need("palette.js").then(() => need("everything.js")).then(() => Everything.open()); } });
  Keys.add({ id: "shortcuts", group: "Abdoh", label: "All shortcuts", keys: "ctrl+/", when: () => !$(".modal-back"),
    run: () => { showPage("settings"); setTimeout(() => showSetting("Shortcuts"), 250); } });
  Keys.add({ id: "settings.find", group: "Settings", label: "Search the settings", keys: "ctrl+f",
    when: () => App.current === "settings" && !$(".modal-back"), run: () => finder.querySelector("input").focus() });

  /* One card again with the values as they are now (changed on the phone, by voice, or by another
     row). The one you're typing in waits until you've left the field. */
  let cards = {};
  let drawn = "{}";  // the settings the page shows
  const ONLY_FOR = { mail: ["calendar_heads_up_minutes", "morning_brief", "morning_brief_spoken", "mail_send_without_asking"], phone: ["reminders_to_phone", "phone", "phone_port"] };
  function follow() {
    const was = JSON.parse(drawn), now = App.settings;
    const moved = Object.keys(now).filter((k) => JSON.stringify(now[k]) !== JSON.stringify(was[k]));
    if (!moved.length) return;
    for (const name of Object.keys(cards)) if (!ONLY_FOR[name] || ONLY_FOR[name].some((k) => moved.includes(k))) redraw(name);
    if (moved.includes("claude")) for (const make of window.SettingsExtras || []) if (make.follow) make.follow();
  }

  function redraw(name) {
    const old = $(`#settings-content > [data-part="${name}"]`);
    if (!old || !cards[name]) return;
    const here = old.contains(document.activeElement) ? document.activeElement : null;
    if (here && here.matches("input:not([type=checkbox]):not([type=range]), textarea")) {
      here.addEventListener("blur", () => setTimeout(() => redraw(name)), { once: true });
      return;
    }
    const label = here && here.getAttribute("aria-label");
    const node = cards[name]();
    node.dataset.usual = old.dataset.usual || titleOf(node);
    old.replaceWith(node);
    if (label) { const again = [...node.querySelectorAll("[aria-label]")].find((n) => n.getAttribute("aria-label") === label); if (again) again.focus(); }
    pageTools("settings");
  }

  let drawing = 0;
  async function render() {
    const turn = drawing += 1;
    const [voices, mics, login, models, munsit] = await Promise.all([call("voices"), call("microphones"), call("login_item"), call("models"),
      App.settings.has_munsit_key ? call("munsit_voices") : null, need("shortcuts.js"), need("timerange.js")]);
    if (turn !== drawing) return;  // asked again meanwhile: that one draws
    cards = {
      general: () => makeCollapsible(generalCard(login), "general", true),
      voice: () => makeCollapsible(voiceCard(voices, munsit), "voice", false, "Voices for each language, speaking speed, and voice replies."),
      wake: () => makeCollapsible(wakeCard(), "wake", false),
      conversation: () => makeCollapsible(conversationCard(), "conversation", false),
      ...(window.MailCard ? { mail: () => makeCollapsible(window.MailCard(), "mail", false) } : {}),
      ...(window.PhoneCard ? { phone: () => makeCollapsible(window.PhoneCard(), "phone", false) } : {}),
    };
    const speech = speechCard(models);
    speech.id = "speech-card";
    drawn = JSON.stringify(App.settings);
    const extra = (window.SettingsExtras || []).map((make, i) => {
      const made = make();
      return made ? makeCollapsible(made, make.key || `ai-${i}`, true) : null;
    }).filter(Boolean);
    const scroller = $("#settings-content").closest(".scroll");
    const top = scroller ? scroller.scrollTop : 0;  // drawn again: stays where you were
    $("#settings-content").replaceChildren(...[
      el("div", { class: "page-head" }, el("h1", {}, "Settings"), finder),
      restartBanner(),
      ...extra,
      cards.general(),
      cards.voice(),
      makeCollapsible(micCard(mics), "mic", false),
      cards.wake(),
      cards.conversation(),
      makeCollapsible(speech, "speech", false),
      makeCollapsible(card("Shortcuts", "Every key that does something. Change one by pressing the new keys.", Shortcuts.list()), "shortcuts", false),
      makeCollapsible(lampsCard(), "lamps", false),
      makeCollapsible(codohCard(), "codoh", false),
      window.MailCard ? cards.mail() : null,
      window.PhoneCard ? cards.phone() : null,
      advancedCard(models),
      el("p", { class: "faint", style: "text-align:center;margin:8px 0 0" }, `Abdoh ${App.version}`),
    ].filter(Boolean));
    usual = $$("#settings-content > [data-part]").map((n) => ({
      name: n.dataset.part, label: titleOf(n),
    }));
    for (const n of $$("#settings-content > [data-part]")) n.dataset.usual = titleOf(n);  // links find it, whatever you call it
    pageTools("settings");
    if (scroller) scroller.scrollTop = top;
    if (App.current === "settings") startMeter();  // you may have left while it loaded
  }

  customizable("settings", { hide: true, parts: () => usual, draw: render });

  registerPage("settings", {
    show: render,
    hide: stopMeter,
    async event(kind, value) {
      const tag = $("#wake-engine");
      if (kind === "wake" && tag) tag.textContent = value;
      if (kind === "gpu" && $("#gpu-status")) $("#gpu-status").replaceChildren(brief(value || GPU_HINT, "Use the graphics card"));
      if (kind === "voice_download" && $("#voice-download")) $("#voice-download").update();
      if (kind === "speech_model" && $("#advanced-card")) {  // a model downloading, loading, ready
        const bar = $("#model-progress");
        const item = bar && bar.closest(".model-item");
        if (value && value.state === "downloading" && item && item.dataset.model === value.id) {
          bar.querySelector("i").style.width = `${value.percent || 0}%`;
          const text = bar.querySelector("small");
          text.textContent = text.textContent.replace(/\d+%/, `${value.percent || 0}%`);
        } else refreshModels();
      }
      if (kind === "devices" && $("#mic-card")) {  // a microphone was plugged in or out
        const mics = await call("microphones");
        const old = $("#mic-card");
        if (old) old.replaceWith(makeCollapsible(micCard(mics), "mic", false));
        pageTools("settings");
      }
    },
    settingsChanged(elsewhere = false) {
      if (App.current !== "settings") return;
      if (elsewhere) follow();
      drawn = JSON.stringify(App.settings);
      const picker = $("#theme-picker");
      if (picker && App.settings && App.settings.theme) {
        picker.querySelectorAll("[data-theme-choice]").forEach((b) => {
          const on = b.dataset.themeChoice === App.settings.theme;
          b.classList.toggle("on", on);
          b.setAttribute("aria-pressed", on ? "true" : "false");
        });
      }
      /* The restart banner comes and goes at the top: what you're looking at stays put. */
      const scroller = $("#settings-content").closest(".scroll");
      const height = scroller ? scroller.scrollHeight : 0;
      const banner = restartBanner();
      const old = $("#settings-content > .banner");
      if (old) old.remove();
      if (banner) $("#settings-content .page-head").after(banner);
      if (scroller && scroller.scrollTop > 0) scroller.scrollTop += scroller.scrollHeight - height;
    },
  });
})();
