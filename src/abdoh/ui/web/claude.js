/* The AI card (top of Settings, and in the first-start setup): your AI accounts (your Claude
   account through Claude Code's own sign-in, your ChatGPT plan, your own keys), which one
   answers now, and which one Abdoh uses. Abdoh never sees passwords. */
"use strict";

(() => {
  const PLANS_URL = "https://claude.com/pricing";
  const CONSOLE_URL = "https://platform.claude.com/";
  const OPENROUTER_URL = "https://openrouter.ai/keys";
  const CHATGPT_USAGE_URL = "https://chatgpt.com/settings/usage";
  const AI_STUDIO_URL = "https://aistudio.google.com/apikey";
  const GEMINI_PLANS_URL = "https://gemini.google/subscriptions/";
  const POLL_MS = 3000;
  let waiting = null; // {kind: "install" | "sign_in", until: time, url: the sign-in page}
  let chatgptWaiting = null; // {url: OpenAI's sign-in page, until: time}

  function link(text, url) {
    return el("a", { href: "#", onclick: (e) => { e.preventDefault(); call("open_link", url); } }, text);
  }

  function stateTag(state) {
    if (state.connected) return el("span", { class: "tag good" }, el("span", { html: svg("check"), style: "display:contents" }), "Connected");
    if (state.backend === "off") return el("span", { class: "tag" }, "Off");
    return el("span", { class: "tag warn" }, "Not connected");
  }

  async function act(button, name, ...args) {
    button.disabled = true;
    const result = await call(name, ...args);
    button.disabled = false;
    if (result && !result.ok) toast(result.error, true);
    return result && result.ok;
  }

  /* ---------- one AI account: its name, what it is, how it is, its buttons, its options ---------- */

  // What went wrong with an account last (abdoh/claude/health.py's kinds), as its status says it.
  const PROBLEM = {
    limit: "Limit reached", credit: "No credit left", key: "Key rejected", unreachable: "Can't reach it",
    signed_out: "Signed out", busy: "Busy right now", model: "Model not available",
  };

  /* "8 PM"; with its day when that's far away (a weekly limit): "Sun 12 PM". */
  function clock(epochSeconds) {
    const t = new Date(epochSeconds * 1000);
    const minutes = t.getMinutes() ? `:${String(t.getMinutes()).padStart(2, "0")}` : "";
    const day = t - Date.now() < 20 * 3600e3 ? "" : `${t.toLocaleDateString("en-US", t - Date.now() < 6 * 86400e3 ? { weekday: "short" } : { month: "short", day: "numeric" })} `;
    return `${day}${t.getHours() % 12 || 12}${minutes} ${t.getHours() < 12 ? "AM" : "PM"}`;
  }

  function chip(text, kind = "") {
    return el("span", { class: kind ? `tag ${kind}` : "tag" }, kind === "good" ? el("span", { html: svg("check"), style: "display:contents" }) : null, text);
  }

  /* The account's status: its last problem if it had one (a limit: until when, if it said), else `normal`. */
  function statusOf(state, id, normal) {
    const problem = (state.health || {})[id];
    if (!problem) return { chip: normal, problem: null };
    const label = PROBLEM[problem.kind] || "Didn't work";
    const until = problem.kind === "limit" && problem.resets_at ? ` until ${clock(problem.resets_at)}` : "";
    const soft = problem.kind === "limit" || problem.kind === "busy";
    return { chip: chip(label + until, soft ? "warn" : "bad"), problem };
  }

  /* Each account's maker, for its logo (story 330). */
  const ACCOUNT_LOGO = { code: "claude", api: "claude", chatgpt: "openai", gemini: "gemini", gemini_key: "gemini", openrouter: "openrouter" };

  function account(state, { id, name, line, status, buttons = [], options = [], extra = null }) {
    const { chip: shown, problem } = statusOf(state, id, status);
    const answering = (App.aiInfo && App.aiInfo.account) || state.using;
    const inUse = state.connected && answering === id;
    const opts = options.filter(Boolean);
    return el("div", { class: inUse ? "ai-account in-use" : "ai-account", "data-account": id },
      el("div", { class: "ai-account-head" },
        window.Logos && ACCOUNT_LOGO[id] ? Logos.mark(ACCOUNT_LOGO[id]) : null,
        el("div", { class: "label" },
          el("b", {}, name, inUse ? el("span", { class: "ai-in-use" }, "Answering") : null),
          line ? el("small", {}, brief(line, name)) : null),
        shown,
        el("div", { class: "btn-row" }, ...buttons.filter(Boolean))),
      problem && problem.message ? el("p", { class: "ai-problem" }, problem.message) : null,
      extra,
      opts.length ? el("details", { class: "ai-options" }, el("summary", {}, "Options"), ...opts) : null);
  }

  function testButton(id, body) {
    return el("button", { class: "btn small", onclick: (e) => runTest(e.currentTarget, id, body) }, "Test");
  }

  /* Your Claude account, through Claude Code (Anthropic's own app and sign-in). */
  function claudeAccount(state, body) {
    const plan = state.plan ? `${state.plan[0].toUpperCase()}${state.plan.slice(1)} plan` : "Claude account";
    let line, status;
    const buttons = [];
    if (waiting) {
      line = waiting.kind === "install"
        ? "Installing Claude Code… This takes a minute or two, and this page updates when it's done."
        : el("span", {}, "Finish signing in in your browser… This page updates when you're signed in. ",
          waiting.url ? link("The browser didn't open?", waiting.url) : null);
      status = chip(waiting.kind === "install" ? "Installing…" : "Signing in…");
    } else if (state.installed && state.signed_in) {
      line = state.method && state.method !== "claude.ai" ? "Your Claude Console account, through Claude Code." : `Your ${plan}, through Claude Code. Its usage limits apply.`;
      status = chip("Connected", "good");
      buttons.push(testButton("code", body), el("button", { class: "btn small", onclick: async (e) => {
        if (await act(e.currentTarget, "claude_sign_out")) { toast("Signed out of Claude."); refresh(body); }
      } }, "Sign out"));
    } else if (state.installed) {
      line = "Sign in with your Claude Pro, Max, Team or Enterprise plan. || On Anthropic's own page, in your browser.";
      status = chip("Not signed in", "warn");
      buttons.push(el("button", { class: "btn primary small", onclick: async (e) => {
        const button = e.currentTarget;
        button.disabled = true;
        const result = await call("claude_sign_in");
        button.disabled = false;
        if (result && !result.ok) toast(result.error, true);
        else if (result) wait("sign_in", body, result.url);
      } }, "Sign in with Claude"));
    } else {
      line = "Your Claude Pro, Max, Team or Enterprise plan. || Abdoh installs Claude Code, Anthropic's free app, for you only (no admin rights).";
      status = chip("Not installed");
      buttons.push(el("button", { class: "btn primary small", onclick: async (e) => {
        if (await act(e.currentTarget, "install_claude")) wait("install", body);
      } }, "Install Claude Code"));
    }
    return account(state, { id: "code", name: "Claude account", line, status, buttons,
      options: state.installed && state.signed_in ? claudeModelPart("code") : [] });
  }
  /* "How do I get a key?": a few short steps, with the pages to open. */
  const KEY_HELP = {
    anthropic: {
      title: "Get an Anthropic API key",
      intro: "You pay Anthropic for what Abdoh uses, from credit you add. It takes about five minutes.",
      steps: [
        ["Open the Claude Console and sign in, or make a free account.", ["Open the Claude Console", CONSOLE_URL]],
        ["Go to Billing and add some credit, for example $5."],
        ["Go to API keys and press Create key. Call it “Abdoh”."],
        ["Copy the key. It starts with sk-ant- and is shown only once."],
        ["Paste it into the box here and press Save key. Done!"],
      ],
      outro: "Keep your key to yourself, like a password. You can delete it in the Console any time, and Abdoh keeps it only on this computer.",
    },
    openrouter: {
      title: "Get an OpenRouter key",
      intro: "OpenRouter gives you Claude, GPT, Gemini and many more models with one key. You pay for what Abdoh uses, from credit you add.",
      steps: [
        ["Open OpenRouter and sign in, with Google or an email address.", ["Open OpenRouter", "https://openrouter.ai/"]],
        ["Open Credits (in the menu at the top right) and add some, for example $5. A few models are free, but most need credit."],
        ["Open Keys and press Create key. Call it “Abdoh”. You can give it a credit limit too.", ["Open Keys", OPENROUTER_URL]],
        ["Copy the key. It starts with sk-or- and is shown only once."],
        ["Paste it into the box here and press Save key, then pick a model. Done!"],
      ],
      outro: "Keep your key to yourself, like a password. You can delete it on OpenRouter any time, and Abdoh keeps it only on this computer.",
    },
    gemini: {
      title: "Get a Gemini API key",
      intro: "Google AI Studio gives you a Gemini key with a free tier: enough for a lot of talking. Beyond it, you pay Google for what Abdoh uses.",
      steps: [
        ["Open Google AI Studio and sign in with your Google account.", ["Open Google AI Studio", AI_STUDIO_URL]],
        ["Press Create API key. Pick or make a project; call it “Abdoh”."],
        ["Copy the key."],
        ["Paste it into the box here and press Save key. Done!"],
      ],
      outro: "Keep your key to yourself, like a password. You can delete it in AI Studio any time, and Abdoh keeps it only on this computer.",
    },
    munsit: {
      title: "Get a Munsit key",
      intro: "Munsit, by CNTXT AI, understands Arabic and its dialects and speaks it with natural voices. New accounts get free credits, no card needed.",
      steps: [
        ["Open Munsit and sign up, or sign in.", ["Open Munsit", "https://app.munsit.com"]],
        ["Open API keys and create a key. Call it “Abdoh”. Choose a Global key, not a UAE one.", ["Open API keys", "https://app.munsit.com/en/api-keys"]],
        ["Copy the key."],
        ["Paste it into the box here and press Save key, then restart Abdoh. Done!"],
      ],
      outro: "Keep your key to yourself, like a password. When the free credits run out, top up under Subscription in Munsit. Abdoh keeps the key only on this computer.",
    },
  };

  function keyHelp(kind) {
    const help = KEY_HELP[kind];
    const steps = el("ol", { class: "key-steps" }, help.steps.map(([text, page]) => el("li", {},
      el("span", {}, text),
      page ? el("button", { class: "btn small", type: "button", onclick: () => call("open_link", page[1]) }, page[0]) : null)));
    const dialog = openModal({
      title: help.title,
      body: el("div", { class: "key-help" }, el("p", { class: "muted" }, help.intro), steps, el("p", { class: "fine" }, help.outro)),
      actions: [el("div", { class: "spacer" }), el("button", { class: "btn primary", type: "button", onclick: () => dialog.close() }, "Got it")],
    });
  }

  function howTo(kind) {
    return el("a", { href: "#", class: "how-to", onclick: (e) => { e.preventDefault(); keyHelp(kind); } }, "How do I get a key?");
  }
  window.KeyHelp = { howTo };  // Settings' Munsit key uses it too

  /* A key of your own (Anthropic's, OpenRouter's, Google's): save it, test it, replace it, remove it. */
  const KEYS = {
    api: { name: "Claude API key", call: "set_api_key", placeholder: "sk-ant-…", help: "anthropic", env: "ANTHROPIC_API_KEY",
      has: "has_api_key", source: "api_key_source",
      what: () => el("span", {}, "Pay as you go, from the ", link("Claude Console", CONSOLE_URL), ". ") },
    openrouter: { name: "OpenRouter key", call: "set_openrouter_key", placeholder: "sk-or-…", help: "openrouter", env: "OPENROUTER_API_KEY",
      has: "has_openrouter_key", source: "openrouter_key_source",
      what: () => el("span", {}, "Claude, GPT, Gemini and many more with one key, from ", link("OpenRouter", OPENROUTER_URL), ". ") },
    gemini_key: { name: "Gemini API key", call: "set_gemini_key", placeholder: "Your Gemini key", help: "gemini", env: "GEMINI_API_KEY",
      has: "has_gemini_key", source: "gemini_key_source",
      what: () => el("span", {}, "Gemini, quick, with a free tier, from ", link("Google AI Studio", AI_STUDIO_URL), ". ") },
  };
  const replacing = new Set(); // the key rows showing a box for a new key

  function keyAccount(state, body, id) {
    const spec = KEYS[id];
    const has = !!state[spec.has];
    const source = state[spec.source] || "";
    if (!has || replacing.has(id)) {
      const input = el("input", { class: "input", type: "password", placeholder: spec.placeholder, autocomplete: "off", spellcheck: "false", style: "width:210px", "aria-label": spec.name });
      const save = el("button", { class: "btn small primary", onclick: async (e) => {
        if (!input.value.trim()) { input.focus(); return; }
        const button = e.currentTarget;
        button.disabled = true;
        button.textContent = "Checking…";
        const result = await call(spec.call, input.value);
        button.disabled = false;
        button.textContent = "Save key";
        if (!result) return;
        if (!result.ok) { toast(result.error, true); input.select(); return; }
        replacing.delete(id);
        toast(result.note || `${spec.name} saved.`, !!result.note);
        refresh(body);
      } }, "Save key");
      input.addEventListener("keydown", (e) => { if (e.key === "Enter") save.click(); if (e.key === "Escape" && has) { replacing.delete(id); refresh(body); } });
      const buttons = [input, save];
      if (has) buttons.push(el("button", { class: "btn small", onclick: () => { replacing.delete(id); refresh(body); } }, "Cancel"));
      if (replacing.has(id)) setTimeout(() => input.focus(), 0);
      return account(state, { id, name: spec.name, line: el("span", {}, spec.what(), "It stays on this computer. ", howTo(spec.help)),
        status: has ? null : chip("No key"), buttons });
    }
    const line = source === "environment"
      ? `From Windows: the ${spec.env} environment variable. Replace or remove it here, and Abdoh uses that instead.`
      : el("span", {}, spec.what(), "Saved on this computer only.");
    const buttons = [
      testButton(id, body),
      el("button", { class: "btn small", onclick: () => { replacing.add(id); refresh(body); } }, "Replace"),
      el("button", { class: "btn small danger", onclick: async (e) => {
        if (await act(e.currentTarget, spec.call, "")) { toast(`${spec.name} removed.`); refresh(body); }
      } }, "Remove"),
    ];
    return account(state, { id, name: spec.name, line, status: chip(source === "environment" ? "From Windows" : "Saved", "good"), buttons,
      options: id === "openrouter" ? [...modelPart(state), picturePart()] : id === "gemini_key" ? geminiModelPart(state, "key") : claudeModelPart("api") });
  }
  /* How hard an account's model thinks (abdoh/claude/effort.py): a row below its model, with
     only what that model offers; without efforts there's no row. show(model, picked) draws it;
     with a model you just picked, an effort it lacks becomes the nearest it has. */
  const EFFORTS = { none: "No thinking first", minimal: "Minimal", low: "Low", medium: "Medium", high: "High", xhigh: "Extra high", max: "Max" };
  const EFFORT_SETTING = { code: "effort", api: "api_effort", chatgpt: "chatgpt_effort", gemini: "gemini_effort", gemini_key: "gemini_key_effort", openrouter: "openrouter_effort" };
  function nearestEffort(effort, efforts) {
    const order = Object.keys(EFFORTS), at = order.indexOf(effort);
    return efforts.slice().sort((a, b) => Math.abs(order.indexOf(a) - at) - Math.abs(order.indexOf(b) - at) || order.indexOf(b) - order.indexOf(a))[0];
  }
  function effortPart(id) {
    const setting = EFFORT_SETTING[id];
    const select = el("select", { class: "input compact", "aria-label": `${ACCOUNT_NAMES[id]}: effort` });
    const box = row("Effort", "Lower answers sooner and uses less.", select);
    box.hidden = true;
    const show = async (model, picked = false) => {
      const efforts = (model && model.efforts) || [];
      box.hidden = !efforts.length;
      if (!efforts.length) return;
      const saved = App.settings.claude[setting] || "";
      // "Gemini Helium (Low)" was picked when each effort was a model of its own
      const fixed = !saved && model.variants ? Object.keys(model.variants).find((e) => model.variants[e] === App.settings.claude.gemini_model) : "";
      const now = saved ? (efforts.includes(saved) ? saved : nearestEffort(saved, efforts)) : fixed || "";
      const own = id === "api" ? "The same as my Claude account" : model.default_effort && EFFORTS[model.default_effort] ? `The model's own (${EFFORTS[model.default_effort].toLowerCase()})` : "The model's own";
      select.replaceChildren(...[["", own], ...efforts.map((e) => [e, EFFORTS[e] || e])].map(([v, text]) => el("option", { value: v, selected: v === now }, text)));
      select.value = now;
      if (picked && saved && now !== saved && await saveSettings({ claude: { [setting]: now } }, true)) {
        toast(`${model.name} has no “${EFFORTS[saved]}” effort: it uses ${EFFORTS[now]}.`);
      }
    };
    select.addEventListener("change", async () => {
      if (await saveSettings({ claude: { [setting]: select.value } }, true)) toast("Effort saved: it counts from the next question.");
    });
    return { row: box, show };
  }

  function modelPart(state) {
    const effort = effortPart("openrouter");
    const current = state.openrouter_model || "openrouter/auto";
    const select = el("select", { class: "input compact", "aria-label": "OpenRouter model", style: "width:340px;max-width:46vw" },
      el("option", { value: current, selected: true }, current));
    const filter = el("input", { class: "input compact", placeholder: "Search models", "aria-label": "Search models", style: "width:160px" });
    const help = el("span", {}, "Any model on OpenRouter. Smaller models may follow Abdoh's actions less well; one that sees images can look at your screen.");
    let all = [];
    const fill = () => {
      const words = filter.value.toLowerCase().split(/\s+/).filter(Boolean);
      const shown = all.filter((m) => m.id === current || words.every((w) => `${m.name} ${m.id}`.toLowerCase().includes(w)));
      select.replaceChildren(...shown.map((m) => el("option", { value: m.id, selected: m.id === select.value || (!select.value && m.id === current) },
        `${m.name}${m.price ? ` · ${m.price}` : ""}${m.images ? " · sees images" : ""}`)));
    };
    filter.addEventListener("input", fill);
    select.addEventListener("change", async () => {
      if (!(await saveSettings({ claude: { openrouter_model: select.value } }, true))) return;
      toast("Model saved.");
      effort.show(all.find((m) => m.id === select.value), true);
    });
    call("openrouter_models").then((result) => {
      if (!result) return;
      if (!result.ok) { help.textContent = result.error; return; }
      all = result.models;
      if (!all.some((m) => m.id === current)) all.unshift({ id: current, name: current, price: "", images: false });
      fill();
      select.value = current;
      effort.show(all.find((m) => m.id === current));
    });
    return [row("OpenRouter model", help, el("div", { class: "btn-row" }, filter, select)), effort.row];
  }

  /* The model that makes pictures on the board ([picture: draw: ...]), its price, the credit. */
  function picturePart() {
    const select = el("select", { class: "input compact", "aria-label": "Picture model", style: "width:340px;max-width:46vw" },
      el("option", {}, "Loading…"));
    const facts = el("small", { class: "muted", style: "display:block;margin-top:2px" });
    const help = el("span", {}, "Makes a picture on the board when a role asks for one made by AI. It's paid from your OpenRouter credit, and Abdoh checks the credit first.", facts);
    const money = (n) => `$${n < 0.1 ? n.toFixed(3) : n.toFixed(2)}`;
    const show = (price, credit) => {
      facts.textContent = [price == null ? "" : price === 0 ? "This model is free." : `About ${money(price)} a picture.`,
        credit == null ? "" : `Credit left: ${money(credit)}.`].filter(Boolean).join(" ");
    };
    call("openrouter_pictures").then((result) => {
      if (!result) return;
      if (!result.ok) { facts.textContent = result.error; return; }
      select.replaceChildren(...result.models.map((m) => el("option", { value: m.id, selected: m.id === result.chosen }, m.name + (m.free && !/free/i.test(m.name) ? " (free)" : ""))));
      select.value = result.chosen;
      show(result.price, result.credit);
    });
    select.addEventListener("change", async () => {
      if (!(await saveSettings({ claude: { openrouter_image_model: select.value } }))) return;
      const result = await call("picture_price", select.value);
      show(result && result.price, null);
      toast("Picture model saved.");
    });
    return row("Picture model", help, select);
  }

  /* Codex, OpenAI's agent, which runs coding and file tasks on your ChatGPT plan: downloaded
     once, and signed in to ChatGPT on its own (Abdoh's sign-in can't be handed to it). It
     redraws itself, and asks again every second while something is going on. */
  const CODEX_BUSY = ["checking", "downloading", "signing_in"];
  function codexPart() {
    const help = el("span", {});
    const control = el("div", { class: "btn-row" });
    const box = row("Codex agent", help, control);
    const button = (text, method, kind = "") => el("button", { class: kind ? `btn small ${kind}` : "btn small", type: "button", onclick: async (e) => {
      e.currentTarget.disabled = true;
      const status = await call(method);
      if (status && status.state === "failed" && status.error) toast(status.error, true);
      draw(status);
    } }, text);
    const draw = (s) => {
      if (!s || !box.isConnected && box.dataset.drawn) return;
      box.dataset.drawn = "1";
      const about = "For coding and file tasks. ||"; // and what it is, in Details
      const agent = "Abdoh runs Codex, OpenAI's agent, on your ChatGPT plan.";
      const who = [s.email, s.plan ? `${s.plan[0].toUpperCase()}${s.plan.slice(1)} plan` : ""].filter(Boolean).join(" · ");
      if (s.state === "ready") {
        help.replaceChildren(brief(`${about} ${agent} Signed in${who ? ` as ${who}` : ""}${s.version ? `. Codex ${s.version}` : ""}.`, "Codex agent"));
        control.replaceChildren(chip("Ready", "good"), button("Sign out", "codex_sign_out"));
      } else if (s.state === "downloading") {
        help.replaceChildren(`Downloading Codex from OpenAI's releases on GitHub… ${Math.round(100 * (s.progress || 0))}%`);
        control.replaceChildren(chip("Downloading"));
      } else if (s.state === "signing_in") {
        help.replaceChildren("Finish signing in to ChatGPT in your browser… ", s.url ? link("The browser didn't open?", s.url) : "");
        control.replaceChildren(chip("Signing in…"), button("Cancel", "codex_cancel"));
      } else if (s.state === "checking") {
        help.replaceChildren("Checking it…");
        control.replaceChildren(chip("Checking"));
      } else if (s.state === "signed_out") {
        help.replaceChildren(brief(`${about} ${agent} Sign it in with your ChatGPT account, on OpenAI's page in your browser.`, "Codex agent"));
        control.replaceChildren(button("Sign in", "codex_sign_in", "primary"));
      } else if (s.state === "failed") {
        help.replaceChildren(s.error || "Setting Codex up didn't work.");
        control.replaceChildren(chip("Didn't work", "bad"), button("Try again", "codex_setup"));
      } else {
        help.replaceChildren(brief(`For coding and file tasks. Downloads about 200 MB once. || ${agent} The download is checked before it's used, then you sign it in with your ChatGPT account.`, "Codex agent"));
        control.replaceChildren(button("Set up Codex", "codex_setup", "primary"));
      }
      clearTimeout(box._timer);
      if (CODEX_BUSY.includes(s.state)) box._timer = setTimeout(async () => { if (box.isConnected) draw(await call("codex_status")); }, 1000);
    };
    call("codex_status").then(draw);
    return box;
  }

  /* Your Gemini plan (Google AI Pro, Ultra), through Antigravity, Google's agent: Abdoh
     installs it with Google's installer, and you sign it in to your Google account in the
     browser. It does Abdoh's requests as an agent, with its own tools. The row asks again every
     second while something is going on, and the whole card redraws when that's over. */
  const GEMINI_BUSY = ["checking", "installing", "signing_in"];
  function geminiAccount(state, body) {
    const s = state.gemini || { state: "missing" };
    const about = "Your Google AI Pro or Ultra plan. || Through Antigravity, Google's agent. It answers your requests and runs file and coding tasks here.";
    const button = (text, method, kind = "") => el("button", { class: kind ? `btn small ${kind}` : "btn small", type: "button", onclick: async (e) => {
      e.currentTarget.disabled = true;
      const status = await call(method);
      if (status && status.state === "failed" && status.error) toast(status.error, true);
      else if (status && status.note) toast(status.note);
      refresh(body);
    } }, text);
    let line, status;
    const buttons = [];
    if (s.state === "ready") {
      line = el("span", {}, "Your Google account's Gemini plan, through Antigravity", s.version ? ` ${s.version}` : "", ". Its limits apply. ", link("Plans", GEMINI_PLANS_URL));
      status = chip("Connected", "good");
      buttons.push(testButton("gemini", body), button("Sign out", "gemini_sign_out"));
    } else if (s.state === "installing") {
      line = "Installing Antigravity with Google's installer… This takes a minute or two.";
      status = chip("Installing…");
    } else if (s.state === "signing_in") {
      line = s.note || "Finish signing in to Google in your browser… This updates when you're signed in.";
      status = chip("Signing in…");
      buttons.push(button("Cancel", "gemini_cancel"));
    } else if (s.state === "checking") {
      line = "Checking Antigravity…";
      status = chip("Checking");
    } else if (s.state === "signed_out") {
      line = `${about} Sign it in with your Google account, on Google's page in your browser.`;
      status = chip("Not signed in", "warn");
      buttons.push(button("Sign in with Google", "gemini_sign_in", "primary"));
    } else if (s.state === "failed") {
      line = s.error || "Setting Antigravity up didn't work.";
      status = chip("Didn't work", "bad");
      buttons.push(button("Try again", "gemini_setup"));
    } else {
      line = `${about} Abdoh installs it for you only (no admin rights), then you sign in with Google.`;
      status = chip("Not installed");
      buttons.push(button("Install Antigravity", "gemini_setup", "primary"));
    }
    if (GEMINI_BUSY.includes(s.state)) {
      clearTimeout(body._geminiTimer);
      body._geminiTimer = setTimeout(async () => {
        if (!body.isConnected) return;
        const now = await call("gemini_status");
        if (now && now.state !== s.state) refresh(body);
        else if (now && body.isConnected) { state.gemini = now; body._geminiTimer = null; geminiAgain(body, state); }
      }, 1000);
    }
    return account(state, { id: "gemini", name: "Gemini plan", line, status, buttons,
      options: s.state === "ready" ? geminiModelPart(state, "plan") : [] });
  }
  function geminiAgain(body, state) {  // still busy: ask again in a second
    const block = body.querySelector('.ai-account[data-account="gemini"]');
    if (block) block.replaceWith(geminiAccount(state, body));
  }

  /* The Gemini model: the plan's (what Antigravity offers) or the key's (what Google lists). */
  function geminiModelPart(state, which) {
    const setting = which === "plan" ? "gemini_model" : "gemini_key_model";
    const effort = effortPart(which === "plan" ? "gemini" : "gemini_key");
    const saved = state[setting] || "";
    let models = [];
    // a model whose efforts are separate models ("Gemini Helium (Low)") is one here
    const find = (id) => models.find((m) => m.id === id || (m.ids || []).includes(id));
    const select = el("select", { class: "input compact", "aria-label": "Gemini model", style: "width:280px;max-width:42vw" },
      el("option", {}, "Loading…"));
    const help = el("span", {}, which === "plan"
      ? "The models your plan has in Antigravity. A faster one starts talking sooner."
      : "The Gemini models your key may use. Flash is quick and cheap; Pro thinks harder.");
    call("gemini_models").then((result) => {
      if (!result) return;
      models = result[which] || [];
      const current = (find(saved) || { id: saved }).id;
      if (!result.ok && !models.length) { help.textContent = result.error; select.replaceChildren(el("option", {}, "Not available")); return; }
      const first = which === "plan" ? [el("option", { value: "", selected: !current }, "Antigravity's default")] : [];
      select.replaceChildren(...first, ...models.map((m) => el("option", { value: m.id, selected: m.id === current }, m.name)));
      if (current && !find(current)) select.append(el("option", { value: current, selected: true }, current));
      effort.show(find(saved));
    });
    select.addEventListener("change", async () => {
      if (!(await saveSettings({ claude: { [setting]: select.value } }, true))) return;
      toast("Model saved.");
      effort.show(find(select.value), true);
    });
    return [row("Gemini model", help, select), effort.row];
  }

  /* Your ChatGPT plan: OpenAI's "Sign in with ChatGPT" for apps on your own computer. */
  function chatgptAccount(state, body) {
    const g = state.chatgpt || {};
    if (chatgptWaiting) {
      return account(state, { id: "chatgpt", name: "ChatGPT plan",
        line: el("span", {}, "Finish signing in in your browser… This page updates when you're connected. ",
          chatgptWaiting.url ? link("The browser didn't open?", chatgptWaiting.url) : null),
        status: chip("Signing in…"),
        buttons: [el("button", { class: "btn small", onclick: () => { chatgptWaiting = null; refresh(body); } }, "Cancel")] });
    }
    if (!g.connected) {
      return account(state, { id: "chatgpt", name: "ChatGPT plan",
        line: "ChatGPT Plus or Pro. || Sign in on OpenAI's page in your browser, and eligible requests use your plan.",
        status: chip("Not connected"),
        buttons: [el("button", { class: "btn small", onclick: (e) => connectChatGPT(e.currentTarget, body) }, "Continue with ChatGPT")],
        options: [codexPart()] });
    }
    const who = g.email || "your ChatGPT account";
    const disconnect = el("button", { class: "btn small danger", onclick: async (e) => {
      const button = e.currentTarget;
      button.disabled = true;
      const result = await call("chatgpt_disconnect");
      button.disabled = false;
      if (result && result.ok) toast(result.revoked ? "ChatGPT disconnected." : "ChatGPT disconnected here; OpenAI didn't confirm it. You can also remove Abdoh in your ChatGPT settings.", !result.revoked);
      refresh(body);
    } }, "Disconnect");
    const reconnect = el("button", { class: "btn small", onclick: (e) => connectChatGPT(e.currentTarget, body) }, "Reconnect");
    if (!g.plan_usage) {
      return account(state, { id: "chatgpt", name: "ChatGPT plan",
        line: `Connected as ${who}, but Abdoh may not use your plan yet: press Reconnect and allow it.`,
        status: chip("Needs your OK", "warn"), buttons: [reconnect, disconnect], options: [codexPart()] });
    }
    return account(state, { id: "chatgpt", name: "ChatGPT plan",
      line: el("span", {}, `Connected as ${who}. Eligible requests use your plan. `, link("Manage usage", CHATGPT_USAGE_URL)),
      status: chip("Connected", "good"), buttons: [testButton("chatgpt", body), reconnect, disconnect],
      options: [...chatgptModelPart(), codexPart()] });
  }
  /* Automatic: when one account can't answer, the next one does (claude.fallback). */
  function fallbackPart(body) {
    return row("Go on to the next one", "When one can't answer, the next in the list does. || At its limit, or when its credit or key doesn't work. Abdoh says so once.",
      toggle(App.settings.claude.fallback !== false, async (on, input) => {
        if (!(await saveSettings({ claude: { fallback: on } }, true))) { input.checked = !on; return; }
        toast(on ? "The next one answers when one can't." : "Only the first one in the list answers.");
        refresh(body);
      }, "Go on to the next account when one can't answer"));
  }

  // The accounts the card lists, by abdoh/claude/health.py's names.
  const ACCOUNT_NAMES = { code: "Claude account", chatgpt: "ChatGPT plan", gemini: "Gemini plan", api: "Claude API key",
    openrouter: "OpenRouter key", gemini_key: "Gemini API key" };

  /* Automatic's order (claude.order): arrows move an account; one that isn't connected is
     greyed, and skipped until it is. */
  function orderPart(state, body) {
    const full = (state.order || Object.keys(ACCOUNT_NAMES)).slice();
    const shown = full.filter((id) => ACCOUNT_NAMES[id]);
    const present = new Set(state.present || []);
    const move = async (id, by) => {
      const other = shown[shown.indexOf(id) + by];
      const a = full.indexOf(id), b = full.indexOf(other);
      [full[a], full[b]] = [full[b], full[a]];
      if (await saveSettings({ claude: { order: full } }, true)) refresh(body);
    };
    let place = 0;
    return el("ol", { class: "ai-order", "aria-label": "The order Automatic uses" }, shown.map((id, i) => {
      const there = present.has(id);
      const { chip: shownChip } = statusOf(state, id, there ? null : el("span", { class: "faint" }, "Not connected: skipped"));
      return el("li", { class: there ? "" : "skipped" },
        el("span", { class: "ai-order-n" }, there ? String(++place) : "·"),
        window.Logos && ACCOUNT_LOGO[id] ? Logos.mark(ACCOUNT_LOGO[id]) : null,
        el("span", { class: "ai-order-name" }, ACCOUNT_NAMES[id]),
        shownChip,
        el("span", { class: "moves" },
          el("button", { class: "icon-btn", type: "button", title: "Move up", "aria-label": `Move ${ACCOUNT_NAMES[id]} up`, html: svg("up"), disabled: i === 0, onclick: () => move(id, -1) }),
          el("button", { class: "icon-btn", type: "button", title: "Move down", "aria-label": `Move ${ACCOUNT_NAMES[id]} down`, html: svg("down"), disabled: i === shown.length - 1, onclick: () => move(id, 1) })));
    }));
  }

  function chatgptModelPart() {
    const effort = effortPart("chatgpt");
    let models = [];
    const find = (id) => models.find((m) => m.id === id) || (id ? null : models[0]);
    const select = el("select", { class: "input compact", "aria-label": "ChatGPT model", style: "width:260px;max-width:42vw" },
      el("option", {}, "Loading…"));
    const help = el("span", {}, "The models your plan may use in Abdoh. One that sees images can look at your screen.");
    call("chatgpt_models").then((result) => {
      if (!result) return;
      if (!result.ok) { help.textContent = result.error; select.replaceChildren(el("option", {}, "Not available")); return; }
      const chosen = result.chosen || "";
      models = result.models;
      const first = result.models[0];
      select.replaceChildren(
        el("option", { value: "", selected: !chosen }, first ? `Automatic (${first.name})` : "Automatic"),
        ...result.models.map((m) => el("option", { value: m.id, selected: m.id === chosen }, m.name)));
      if (chosen && !result.models.some((m) => m.id === chosen)) select.append(el("option", { value: chosen, selected: true }, chosen));
      effort.show(find(chosen));
    });
    select.addEventListener("change", async () => {
      if (!(await saveSettings({ claude: { chatgpt_model: select.value } }, true))) return;
      toast("Model saved.");
      effort.show(find(select.value), true);
    });
    return [row("ChatGPT model", help, select), effort.row];
  }

  async function connectChatGPT(button, body) {
    button.disabled = true;
    const result = await call("chatgpt_connect");
    button.disabled = false;
    if (!result) return;
    if (!result.ok) { toast(result.error, true); return; }
    chatgptWaiting = { url: result.url, until: Date.now() + 10 * 60 * 1000 };
    refresh(body);
    const tick = async () => {
      if (!chatgptWaiting || !body.isConnected) { chatgptWaiting = null; return; }
      const progress = await call("chatgpt_progress");
      if (progress && progress.state === "waiting" && Date.now() < chatgptWaiting.until) { setTimeout(tick, 2000); return; }
      chatgptWaiting = null;
      if (progress && progress.state === "done") {
        await call("refresh_claude");
        if (!progress.plan_usage) toast("ChatGPT is connected, but Abdoh may not use your plan: press Reconnect and allow it.", true);
        else if (progress.first) chatgptWelcome();
        else toast("ChatGPT is connected.");
      } else if (progress && progress.state === "failed") {
        toast(progress.error, true);
      }
      refresh(body);
    };
    setTimeout(tick, 2000);
  }

  /* The first time: what using your plan here means (OpenAI's wording). */
  function chatgptWelcome() {
    const dialog = openModal({
      title: "You're using your ChatGPT plan",
      body: el("div", {},
        el("p", {}, "Eligible usage in this app uses your ChatGPT plan. Manage usage in your ChatGPT settings."),
        el("p", { class: "muted" }, "Abdoh uses it when you choose “Only my ChatGPT plan” under Which one answers, and in Automatic when the accounts before it can't answer (for example when Claude's usage limit runs out).")),
      actions: [
        el("button", { class: "btn", type: "button", onclick: () => call("open_link", CHATGPT_USAGE_URL) }, "Manage usage"),
        el("div", { class: "spacer" }),
        el("button", { class: "btn primary", type: "button", onclick: () => dialog.close() }, "Got it")],
    });
  }

  /* Which account answers: Automatic, only one of them, or none. */
  function backendPart(state, body) {
    const choices = [["auto", "Automatic"], ["code", "Only my Claude account"], ["chatgpt", "Only my ChatGPT plan"],
      ["gemini", "Only my Gemini plan"], ["api", "Only my Claude API key"], ["openrouter", "Only OpenRouter"],
      ["gemini_key", "Only my Gemini API key"], ["off", "Off (no AI)"]];
    const select = el("select", { class: "input compact", "aria-label": "Which AI answers" },
      choices.map(([v, text]) => el("option", { value: v, selected: v === state.backend }, text)));
    select.addEventListener("change", async () => {
      if (await saveSettings({ claude: { backend: select.value } }, true)) { toast("Saved"); refresh(body); }
    });
    const switching = App.settings.claude.fallback !== false;
    const help = state.backend === "auto"
      ? (switching ? "Automatic: the first one in this list that can answer." : "Automatic: the first connected one in this list.")
      : state.backend === "off" ? "Abdoh doesn't ask any AI: your commands, timers, apps and music still work."
        : "Only that one answers, even when it can't.";
    const rows = [row("Which one answers", help, select)];
    if (state.backend === "auto") rows.push(orderPart(state, body), fallbackPart(body));
    return el("div", { class: "ai-use" }, ...rows);
  }

  /* Claude's model and effort: your plan's (which: "code"), or your API key's ("api"). */
  function claudeModelPart(which) {
    const setting = which === "code" ? "code_model" : "model";
    const effort = effortPart(which);
    const current = () => (App.settings.claude || {})[setting] || "";
    const usual = which === "code" ? [["", "Your Claude Code default"], ["haiku", "Fastest answers (Haiku)"], ["sonnet", "Balanced (Sonnet)"], ["opus", "Most capable (Opus)"]] : [];
    let models = [];
    const find = (id) => models.find((m) => m.id === id);
    const select = el("select", { class: "input compact", "aria-label": which === "code" ? "Claude model" : "Claude API model" });
    const fill = () => {
      const more = models.filter((m) => !usual.some(([v]) => v === m.id)).map((m) => [m.id, m.name]);
      const choices = [...usual, ...more];
      if (!choices.some(([v]) => v === current())) choices.push([current(), current()]);
      select.replaceChildren(...choices.map(([v, text]) => el("option", { value: v, selected: v === current() }, text)));
    };
    fill();
    call("claude_models", which).then((result) => {
      if (!result || !result.ok) return;
      models = result.models;
      fill();
      effort.show(find(current()));
    });
    select.addEventListener("change", async () => {
      if (await saveSettings({ claude: { [setting]: select.value } })) effort.show(find(select.value), true);
    });
    return [row("Model", which === "code" ? "A faster model starts talking sooner and uses less of your plan." : "A faster model starts talking sooner and costs less.", select), effort.row];
  }

  /* Test an account (`which`), or the one that answers now (""): one word from it. */
  async function runTest(button, which = "", body = null) {
    button.disabled = true;
    const old = button.textContent;
    button.textContent = "Testing…";
    const result = await call("claude_test", which);
    button.disabled = false;
    button.textContent = old;
    if (!result) return;
    if (result.ok) toast(`${result.via || "The AI"} answered: “${result.reply}”`);
    else toast(result.error, true);
    if (body) refresh(body);  // the account's status shows what happened
  }
  function wait(kind, body, url = "") {
    waiting = { kind, url, until: Date.now() + (kind === "install" ? 15 : 10) * 60 * 1000 };
    refresh(body);
    const tick = async () => {
      if (!waiting || !body.isConnected) { waiting = null; return; }
      const state = await App.api.claude_status().catch(() => null);
      const done = state && (waiting.kind === "install" ? state.installed : state.signed_in);
      if (done || Date.now() > waiting.until) {
        const kind = waiting.kind;
        waiting = null;
        if (done) {
          await call("refresh_claude");
          toast(kind === "install" ? "Claude Code is installed. Now sign in." : "Claude is connected.");
        }
        refresh(body);
        return;
      }
      setTimeout(tick, POLL_MS);
    };
    setTimeout(tick, POLL_MS);
  }

  /* Who answers now (what the sidebar says), with a Test for it. */
  function nowPart(state) {
    const info = App.aiInfo || {};
    let main, more = "";
    if (state.backend === "off") main = "No AI: Abdoh only does your commands and its own skills.";
    else if (!state.connected) main = "No AI is connected yet. Connect one of your accounts below.";
    else if (info.label || info.name) {
      main = info.label || info.name;
      more = info.status && info.status !== main ? info.status : "";
    } else main = state.summary;
    return el("div", { class: "ai-now" },
      el("div", { class: "label" }, el("small", {}, "Answering now"), el("b", {}, main), more ? el("small", {}, more) : null),
      state.connected ? el("button", { class: "btn small", onclick: (e) => runTest(e.currentTarget, "", e.currentTarget.closest(".claude-body")) }, "Test") : null);
  }

  async function refresh(body) {
    if (!body) return;
    const state = await call("claude_status");
    if (!state || !body.isConnected) return;
    const card = body.closest(".card");
    const tag = card && card.querySelector(".claude-tag");
    if (tag) tag.replaceChildren(stateTag(state));
    const open = new Set([...body.querySelectorAll(".ai-options[open]")].map((d) => d.closest(".ai-account").dataset.account));
    body.replaceChildren(
      nowPart(state),
      el("h3", { class: "ai-section" }, "Your AI accounts"),
      el("div", { class: "ai-accounts" },
        claudeAccount(state, body),
        chatgptAccount(state, body),
        geminiAccount(state, body),
        keyAccount(state, body, "api"),
        keyAccount(state, body, "openrouter"),
        keyAccount(state, body, "gemini_key")),
      backendPart(state, body),
      el("p", { class: "fine" },
        brief("Billed to your own plan or key. Abdoh never sees your password. || You sign in on Anthropic's, OpenAI's or Google's own page. Claude's free plan doesn't include Claude Code: use another account, or Abdoh without AI (your commands, timers, apps and music still work).", "Accounts"), " ",
        link("Compare Claude's plans", PLANS_URL)));
    for (const details of body.querySelectorAll(".ai-options")) {
      if (open.has(details.closest(".ai-account").dataset.account)) details.open = true;
    }
    body._state = state;
  }

  /* Who answers changed (the sidebar's "claude" event): the card shows it, without asking again. */
  document.addEventListener("ai-changed", () => {
    for (const body of document.querySelectorAll(".claude-body")) {
      const state = body._state;
      if (!state) continue;
      const now = body.querySelector(".ai-now");
      if (now) now.replaceWith(nowPart(state));
      const answering = (App.aiInfo && App.aiInfo.account) || state.using;
      for (const block of body.querySelectorAll(".ai-account")) {
        const on = state.connected && block.dataset.account === answering;
        block.classList.toggle("in-use", on);
        const badge = block.querySelector(".ai-in-use");
        if (on && !badge) block.querySelector(".label b").append(el("span", { class: "ai-in-use" }, "Answering"));
        if (!on && badge) badge.remove();
      }
    }
  });

  function claudeCard() {
    const body = el("div", { class: "claude-body" }, el("p", { class: "muted" }, "Checking the connection…"));
    const card = el("div", { class: "card" },
      el("h2", {}, el("span", { html: svg("sparkles"), style: "display:contents" }), "AI", el("span", { class: "spacer" }), el("span", { class: "claude-tag" })),
      el("p", { class: "lead" }, brief("Connect the accounts you have, and Abdoh uses them. || It asks an AI about everything your commands don't cover.", "AI")),
      body);
    refresh(body);
    return card;
  }
  claudeCard.key = "ai";
  /* An AI setting was changed on the phone or by voice. */
  claudeCard.follow = () => document.querySelectorAll(".claude-body").forEach(refresh);
  window.ClaudeCard = claudeCard;
  (window.SettingsExtras = window.SettingsExtras || []).push(claudeCard);
})();
