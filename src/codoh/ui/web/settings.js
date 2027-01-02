/* Standalone Codoh Settings drawer: 5 tabs (AI & Orchestrator, Voice & Dictation, Phone App,
   Themes, General, Abdoh). Uses globals from shell.js (el, call, toast, openModal, App, svg). */
"use strict";

(() => {
  const TABS = [
    ["ai", "AI & Orchestrator"],
    ["voice", "Voice & Dictation"],
    ["phone", "Phone App"],
    ["computers", "Computers"],
    ["themes", "Themes"],
    ["customize", "Customize"],
    ["shortcuts", "Shortcuts"],
    ["general", "General"],
    ["abdoh", "Abdoh"],
  ];

  const ACCOUNT_LABELS = {
    code: "Claude Code (plan)",
    chatgpt: "ChatGPT (Codex)",
    gemini: "Gemini (Antigravity)",
    api: "Anthropic API key",
    openrouter: "OpenRouter",
    gemini_key: "Gemini API key",
  };

  let state = {
    dialog: null,
    tab: "ai",
    content: null,
    tabBar: null,
    pollTimer: null,
    pairInfo: null,
    updateInfo: null,
    updating: null,  // the download as it goes: {state, percent, version, error} (story 318)
    data: {},
  };

  function statusTag(ok, yesLabel = "Ready", noLabel = "Not connected", warn = false) {
    const cls = ok ? "tag good" : warn ? "tag warn" : "tag";
    return el("span", { class: cls }, ok ? yesLabel : noLabel);
  }

  /* Abdoh is only mentioned where Codoh runs on its own, until Abdoh is on this computer and
     switched on (its own tab, which is where that's done). */
  const withAbdoh = () => {
    const link = state.data.link || {};
    return Boolean(link.installed && link.enabled);
  };

  function sharedBadge(info) {
    if (!withAbdoh() || !info || !info.shared) return null;
    const text = info.source === "abdoh" ? "Shared from Abdoh" : "Shared with Abdoh";
    return el("span", { class: "tag info" }, text);
  }

  /* A switch or a list in a row is called what the row says, for screen readers. */
  function nameControls(root) {
    for (const control of root.querySelectorAll(".row input, .row select")) {
      const said = control.closest(".row").querySelector("b");
      if (said && !control.labels.length && !control.title && !control.placeholder && !control.hasAttribute("aria-label")) control.setAttribute("aria-label", said.textContent);
    }
  }

  function switchControl(checked, onChange, disabled = false) {
    const input = el("input", { type: "checkbox", class: "switch", disabled });
    input.checked = Boolean(checked);
    input.addEventListener("change", () => onChange(input.checked, input));
    return input;
  }

  /* A row with a switch, saved under its name; on is the usual. */
  function switchRow(key, label, line) {
    const now = (state.data && state.data.settings || App.settings || {})[key] !== false;
    const input = switchControl(now, async (on) => { await call("save_settings", { [key]: on }); await refreshData(); });
    input.setAttribute("aria-label", label);
    return el("div", { class: "row" }, el("div", { class: "label" }, el("b", {}, label), el("small", {}, brief(line, label))), input);
  }

  /* A row with a list to choose from, saved under its name. The first one is the usual. */
  function choiceRow(key, label, line, choices) {
    const now = (state.data && state.data.settings || App.settings || {})[key] || choices[0][0];
    const pick = el("select", { class: "input", style: "width:auto;min-width:160px", "aria-label": label, "data-setting": key },
      choices.map(([v, l]) => el("option", { value: v, selected: now === v }, l)));
    pick.addEventListener("change", async () => { await call("save_settings", { [key]: pick.value }); await refreshData(); });
    return el("div", { class: "row" }, el("div", { class: "label" }, el("b", {}, label), el("small", {}, brief(line, label))), pick);
  }

  async function refreshData() {
    const [settings, accounts, models, voiceModels, mics, phone, link, info, updating] = await Promise.all([
      call("get_settings"),
      call("ai_accounts_state"),
      call("codoh_models"),
      call("voice_models_status"),
      call("microphones"),
      call("phone_state"),
      call("abdoh_link_state"),
      call("app_info"),
      call("update_status"),
      need("timerange.js"),
    ]);
    // opened part-way through a download: the bar shows where it is
    if (updating && updating.state && updating.state !== "idle") state.updating = updating;
    state.data = {
      settings: settings || App.settings || {},
      accounts: accounts || {},
      models: models || { accounts: [] },
      voiceModels: voiceModels || {},
      mics: mics || { devices: [], current: "", connected: true },
      phone: phone || {},
      link: link || {},
      info: info || {},
    };
    if (settings) {
      App.settings = settings;
      window.CodohFold.look();
      App.voiceOn = Boolean(settings.voice_notify);
    }
    if (window.CodohShell) window.CodohShell.refreshStatus();
  }

  function scheduleDownloadPoll() {
    clearTimeout(state.pollTimer);
    const dl = (state.data.voiceModels && state.data.voiceModels.download) || {};
    if (state.dialog && state.tab === "voice" && dl.state === "downloading") {
      state.pollTimer = setTimeout(async () => {
        const vm = await call("voice_models_status");
        if (vm) state.data.voiceModels = vm;
        renderTab();
      }, 600);
    }
  }

  /* ---------- Tab 1: AI & Orchestrator ---------- */

  /* The maker's logo for an account row (story 330). */
  const logo = (key) => (window.Logos ? Logos.mark(key) : null);

  function keyRow(label, desc, hasKey, apiMethod, placeholder, maker = "") {
    const input = el("input", {
      class: "input",
      type: "password",
      placeholder: hasKey ? "Saved (paste a new key to replace, or leave blank to clear)" : placeholder,
      autocomplete: "off",
    });
    const saveBtn = el(
      "button",
      {
        class: "btn small",
        type: "button",
        onclick: async () => {
          saveBtn.disabled = true;
          const res = await call(apiMethod, input.value);
          saveBtn.disabled = false;
          if (!res || !res.ok) {
            toast((res && res.error) || "Couldn't save key.", true);
            return;
          }
          input.value = "";
          toast(res.note || (res.has_key ? `${label} saved.` : `${label} cleared.`));
          await refreshData();
          renderTab();
        },
      },
      "Save"
    );
    return el(
      "div",
      { class: "row stack" },
      el(
        "div",
        { class: "btn-row" },
        maker ? logo(maker) : null,
        el("b", {}, label),
        statusTag(hasKey, "Saved", "Not set"),
        el("span", { class: "muted", style: "font-size:12.5px" }, desc)
      ),
      el("div", { class: "btn-row", style: "flex-wrap:nowrap" }, input, saveBtn)
    );
  }

  /* codoh_models() for the orchestrator's list: the plans that are ready, each with its models
     as {value: "account::model", name}. */
  function modelGroups(found) {
    return ((found && found.accounts) || []).filter((g) => g.ready).map((g) => ({
      label: g.plan ? `${g.name} (${g.plan})` : g.name,
      models: (g.models || []).map((m) => ({ value: `${g.account}::${m.id}`, name: m.name || m.id })),
    }));
  }

  /* Each agent's cloud: can it run there, and where it's set up. Asked once per opening (it
     starts the agents' programs to see what they can do). */
  function cloudCard() {
    const rows = el("div", {}, el("p", { class: "lead" }, "Looking…"));
    const draw = (agents) => rows.replaceChildren(...agents.map((a) => el("div", { class: "row" },
      el("div", { class: "label" }, el("b", {}, a.name), el("small", {}, a.why || a.setup)),
      a.ready ? statusTag(true) : a.why ? statusTag(false, "", "Not available") : el("span", { class: "tag info" }, "Not tried yet"),
      el("button", { class: "btn small", type: "button", onclick: async () => { const r = await call("codoh_cloud_setup", a.agent); if (r && !r.ok) toast(r.error, true); } }, a.ready ? "Open" : "Set up"))));
    if (state.cloudAgents) draw(state.cloudAgents);
    const ask = () => call("codoh_cloud_agents").then((agents) => { if (Array.isArray(agents)) { state.cloudAgents = agents; draw(agents); } });
    if (!state.looking) ask();  // not when it's only drawn to see what's on it
    // back from setting one up in another window: how it is now
    const back = () => { if (rows.isConnected) ask(); else window.removeEventListener("focus", back); };
    if (!state.looking) window.addEventListener("focus", back);
    return el("div", { class: "card" },
      el("h3", {}, "In the cloud"),
      el("p", { class: "lead" }, brief("A chat can run on the agent's own cloud, with the same plan. || It works on a copy of your work, in a temporary GitHub branch. Each needs GitHub connected once.")),
      rows);
  }

  function renderAiTab() {
    const d = state.data;
    const acc = (d.accounts && d.accounts.accounts) || {};
    const settings = d.settings || {};
    const code = acc.code || {};
    const chatgpt = acc.chatgpt || {};
    const gemini = acc.gemini || {};

    // 1. Connected coding accounts
    const accountsCard = el("div", { class: "card" },
      el("h3", {}, "Coding accounts"),
      el("p", { class: "lead" }, "Connect any plan or API key. Codoh can use all of them in one workspace."),

      // Claude Code
      el("div", { class: "row" },
        logo("claude"),
        el("div", { class: "label" },
          el("b", {}, "Claude Code"),
          el("small", {}, code.ready
            ? `Signed in${code.plan ? ` (${code.plan})` : ""}`
            : code.installed ? "Installed — sign in to use your Claude plan." : "Not installed on this computer.")
        ),
        statusTag(code.ready, "Ready", code.installed ? "Signed out" : "Missing", code.installed && !code.ready),
        !code.installed
          ? el("button", { class: "btn small primary", type: "button", onclick: async () => {
              const r = await call("claude_install");
              toast(r && r.ok ? "Claude Code installer started." : ((r && r.error) || "Installer failed."), !(r && r.ok));
            } }, "Install")
          : !code.signed_in
            ? el("button", { class: "btn small primary", type: "button", onclick: async () => {
                const r = await call("claude_sign_in");
                toast(r && r.ok ? "Finish signing in with your browser." : ((r && r.error) || "Sign-in failed."), !(r && r.ok));
              } }, "Sign in")
            : el("button", { class: "btn small", type: "button", onclick: async () => {
                await call("claude_sign_out");
                await refreshData();
                renderTab();
              } }, "Sign out")
      ),

      // ChatGPT (Codex)
      el("div", { class: "row" },
        logo("openai"),
        el("div", { class: "label" },
          el("b", {}, "ChatGPT (Codex)"),
          el("small", {}, chatgpt.ready
            ? `Connected${chatgpt.email ? ` as ${chatgpt.email}` : ""}`
            : `Status: ${chatgpt.state || "missing"}`)
        ),
        statusTag(chatgpt.ready, "Ready", chatgpt.state || "Missing", chatgpt.state === "downloading" || chatgpt.state === "signing_in"),
        chatgpt.ready
          ? el("button", { class: "btn small", type: "button", onclick: async () => {
              await call("codex_sign_out");
              await refreshData();
              renderTab();
            } }, "Sign out")
          : el("button", { class: "btn small primary", type: "button", onclick: async () => {
              const r = await call("codex_setup");
              toast(r && r.error ? r.error : "Codex setup started.", Boolean(r && r.error));
              await refreshData();
              renderTab();
            } }, chatgpt.state === "signed_out" ? "Sign in" : "Set up")
      ),

      // Gemini (Antigravity)
      el("div", { class: "row" },
        logo("gemini"),
        el("div", { class: "label" },
          el("b", {}, "Gemini (Antigravity)"),
          el("small", {}, gemini.ready ? "Connected to your Google plan." : `Status: ${gemini.state || "missing"}`)
        ),
        statusTag(gemini.ready, "Ready", gemini.state || "Missing", gemini.state === "installing" || gemini.state === "signing_in"),
        gemini.ready
          ? el("button", { class: "btn small", type: "button", onclick: async () => {
              await call("gemini_sign_out");
              await refreshData();
              renderTab();
            } }, "Sign out")
          : el("button", { class: "btn small primary", type: "button", onclick: async () => {
              const r = await call("gemini_setup");
              toast(r && r.error ? r.error : "Antigravity setup started.", Boolean(r && r.error));
              await refreshData();
              renderTab();
            } }, gemini.state === "signed_out" ? "Sign in" : "Set up")
      ),

      keyRow(
        "OpenRouter key",
        d.accounts.openrouter_credit != null ? `Credit left: $${Number(d.accounts.openrouter_credit).toFixed(2)}` : "Access models across providers (sk-or-...)",
        Boolean(settings.has_openrouter_key),
        "save_openrouter_key",
        "sk-or-v1-...",
        "openrouter"
      ),
      keyRow("Anthropic API key", "Pay-as-you-go Claude API (sk-ant-...)", Boolean(settings.has_api_key), "save_anthropic_key", "sk-ant-...", "claude"),
      keyRow("Gemini API key", "Google AI Studio key", Boolean(settings.has_gemini_key), "save_gemini_key", "AIza...", "gemini")
    );

    // 2. Orchestrator & Planning
    const groups = modelGroups(d.models);
    /* A button that shows the model picked for something, and lists the others. */
    const modelPick = (name, auto, account, model, save) => {
      const now = account && model ? `${account}::${model}` : "";
      const chosen = groups.flatMap((g) => g.models).find((m) => m.value === now);
      const set = async (value) => {
        const at = value.indexOf("::");
        const r = await save(value.slice(0, Math.max(0, at)), at < 0 ? "" : value.slice(at + 2));
        if (r && r.ok) toast(`${name} updated.`);
        await refreshData();
        if (state.tab === "ai") renderTab();
      };
      const button = el("button", { class: "input st-pick", type: "button", "aria-haspopup": "menu", "aria-label": name,
        onclick: () => window.Codoh.list(button, [
          { options: [{ label: auto, selected: !now, run: () => set("") }] },
          ...groups.map((g) => ({
            title: g.label, options: g.models.map((m) => ({ label: m.name, id: m.value, selected: m.value === now, run: () => set(m.value) })),
            search: g.models.length > 40 ? "Find a model" : "", empty: g.models.length ? "" : "Its models are still loading",
          })),
        ]) },
      el("span", {}, chosen ? chosen.name : now ? `${model} (${account})` : auto), el("span", { class: "st-pick-mark", html: svg("down") }));
      return button;
    };
    const orchPick = modelPick("Orchestrator model", "Auto (follow active chat / account order)",
      settings.orchestrator_account || "", settings.orchestrator_model || "", (account, model) => call("set_orchestrator", account, model));
    const digestPick = modelPick("Summary model", "Auto (the orchestrator)", settings.summary_account || "", settings.summary_model || "",
      (account, model) => call("save_settings", { summary_account: account, summary_model: model }));
    const digestWho = el("div", { class: "field", hidden: !settings.chat_summaries }, el("label", {}, "Who writes the summaries"), digestPick,
      el("small", { class: "muted" }, "It reads what's new in each chat."));
    const digestCard = el("div", { class: "card", id: "set-chats-know" },
      el("h3", {}, "Chats know about each other"),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Tell new chats what happened in the others"),
          el("small", {}, brief("A new chat knows what the latest ones in its project were about. || A very small summary of each chat is kept up to date after its replies, and goes along with your first message. They're in the project's .codoh folder, which Git ignores."))
        ),
        switchControl(settings.chat_summaries, async (on) => {
          digestWho.hidden = !on;
          await call("save_settings", { chat_summaries: Boolean(on) });
          await refreshData();
        })
      ),
      digestWho
    );

    const reactCard = el("div", { class: "card", id: "set-reactions" },
      el("h3", {}, "Reactions"),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Agents react to your messages"),
          el("small", {}, brief("The agent can put an emoji on your message. || When that says enough, like after a “thanks”, it's the whole reply. Answers to your questions stay in words."))
        ),
        switchControl(settings.agent_reactions !== false, async (on) => {
          await call("save_settings", { agent_reactions: Boolean(on) });
          await refreshData();
        })
      )
    );

    const order = Array.isArray(settings.ai_order) ? [...settings.ai_order] : [];
    const moveOrder = async (idx, delta) => {
      const target = idx + delta;
      if (target < 0 || target >= order.length) return;
      [order[idx], order[target]] = [order[target], order[idx]];
      const r = await call("save_settings", { ai_order: order });
      if (r && r.ok) {
        await refreshData();
        renderTab();
      }
    };

    const orchCard = el("div", { class: "card" },
      el("h3", {}, "Orchestrator & fallback"),
      el("p", { class: "lead" }, "Pick which model handles planning, triage, side answers, titles, and commit messages."),
      el("div", { class: "field" },
        el("label", {}, "Orchestrator model"),
        orchPick
      ),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Run multi-agent steps without asking"),
          el("small", {}, "Execute multi-step plans immediately instead of pausing for plan approval.")
        ),
        switchControl(settings.steps_at_once, async (on) => {
          await call("save_settings", { steps_at_once: on });
          await refreshData();
        })
      ),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Stop a command that never ends"),
          el("small", {}, brief("A command that is still going after this long is stopped. || It was likely waiting for input. The agent hears it failed and goes on."))
        ),
        (() => {
          const now = Number(settings.command_limit_minutes ?? 10);
          const pick = el("select", { class: "input", style: "width:auto;min-width:130px", "aria-label": "Command time limit" },
            [[3, "3 minutes"], [5, "5 minutes"], [10, "10 minutes"], [20, "20 minutes"], [30, "30 minutes"], [0, "Never"]].map(([v, label]) =>
              el("option", { value: String(v), selected: v === now }, label)));
          pick.onchange = async () => { await call("save_settings", { command_limit_minutes: Number(pick.value) }); await refreshData(); };
          return pick;
        })()
      ),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Keep the agents up to date"),
          el("small", {}, "Claude Code, Codex and Antigravity update themselves now and then, so new models show up here.")
        ),
        switchControl(settings.update_agents !== false, async (on) => {
          await call("save_settings", { update_agents: on });
          await refreshData();
        })
      ),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Automatic account fallback"),
          el("small", {}, "Hand a chat to the next connected account when a plan hits its rate limit.")
        ),
        switchControl(settings.fallback, async (on) => {
          await call("save_settings", { fallback: on });
          await refreshData();
        })
      ),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Go on when a limit resets"),
          el("small", {}, brief("A chat stopped by a used-up limit goes on by itself once it resets. || When no other account can take over, and the limit resets within 12 hours."))
        ),
        switchControl(settings.go_on_after_limit !== false, async (on) => {
          await call("save_settings", { go_on_after_limit: on });
          await refreshData();
        })
      ),
      el("div", { class: "row stack" },
        el("div", { class: "label" },
          el("b", {}, "Account priority order"),
          el("small", {}, "Order used for automatic fallback and default orchestrator selection.")
        ),
        el("div", { class: "st-order-list" },
          ...order.map((id, idx) =>
            el("div", { class: "st-order-row" },
              el("span", { class: "tag" }, `${idx + 1}`),
              el("span", { style: "flex:1;font-weight:560" }, ACCOUNT_LABELS[id] || id),
              el("button", { class: "icon-btn", type: "button", title: "Move up", disabled: idx === 0, html: svg("up"), onclick: () => moveOrder(idx, -1) }),
              el("button", { class: "icon-btn", type: "button", title: "Move down", disabled: idx === order.length - 1, html: svg("down"), onclick: () => moveOrder(idx, 1) })
            )
          )
        )
      )
    );

    return el("div", {}, accountsCard, cloudCard(), orchCard, digestCard, reactCard);
  }

  /* ---------- Tab 2: Voice & Dictation ---------- */

  function renderVoiceTab() {
    const d = state.data;
    const settings = d.settings || {};
    const vm = d.voiceModels || {};
    const dl = vm.download || { state: "idle", percent: 0 };

    // TTS Engine selector
    const engineSelect = el("select", { class: "input", style: "width:auto;min-width:160px" },
      ...[["piper", "Piper (natural offline)"], ["windows", "Windows SAPI"], ["off", "Off"]].map(([v, lbl]) => {
        const o = el("option", { value: v }, lbl);
        if ((settings.tts_engine || "piper") === v) o.selected = true;
        return o;
      })
    );
    engineSelect.addEventListener("change", async () => {
      await call("save_settings", { tts_engine: engineSelect.value });
      await refreshData();
      renderTab();
    });

    // Piper voice selector
    const voices = vm.piper_voices || [];
    const voiceSelect = el("select", { class: "input" },
      ...voices.map((v) => {
        const label = `${v.id}${v.ready ? " ✓" : ""}`;
        const o = el("option", { value: v.id }, label);
        if (v.id === (settings.piper_voice_en || vm.piper_voice)) o.selected = true;
        return o;
      })
    );
    voiceSelect.addEventListener("change", async () => {
      await call("save_settings", { piper_voice_en: voiceSelect.value });
      await refreshData();
      renderTab();
    });

    const piperCard = el("div", { class: "card" },
      el("h3", {}, "Spoken notices", sharedBadge({ shared: vm.piper_shared, source: vm.piper_source })),
      el("p", { class: "lead" }, "Short spoken alerts when an agent needs approval or finishes work." + (withAbdoh() ? " They wait while Abdoh is talking." : "")),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Spoken alerts"),
          el("small", {}, "Speak approval prompts and run completions out loud.")
        ),
        switchControl(settings.voice_notify, async (on) => {
          await call("set_voice_notify", on);
          await refreshData();
        })
      ),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Speak up during calls"),
          el("small", {}, brief("Off: nothing is said while another app uses the microphone, like a call. || You still get the notification, and hear what happened after the call."))
        ),
        switchControl(settings.speak_during_calls !== false, async (on) => {
          await call("save_settings", { speak_during_calls: on });
          await refreshData();
        })
      ),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Listen during calls"),
          el("small", {}, brief("Codoh hears your answer also while another app uses the microphone, like Discord. || It stops when you talk, too. What you say to the others isn't for Codoh, and it ignores it."))
        ),
        switchControl(settings.listen_during_calls !== false, async (on) => {
          await call("save_settings", { listen_during_calls: on });
          await refreshData();
        })
      ),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Quiet times"),
          el("small", {}, brief("Nothing is said and the phone doesn't ring; the list still shows everything. || A chat you write to then still tells you, and afterwards you hear in one sentence what happened."))
        ),
        TimeRange.control({ label: "Quiet times", on: settings.quiet_on, hours: settings.quiet_hours || "23:00-07:30", input: "input",
          save: async ({ on, hours }) => {
            const saved = await call("save_settings", hours ? { quiet_hours: hours } : { quiet_on: on });
            if (saved && saved.ok) Object.assign(settings, saved.settings);
            return Boolean(saved && saved.ok);
          } })
      ),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Hear your answer"),
          el("small", {}, brief("After a spoken alert Codoh listens for a few seconds. || Say “yes, allow it”, “use Opus” or “now add tests”. You can talk over it too."))
        ),
        (() => {
          const pick = el("select", { class: "input", style: "width:auto;min-width:160px", "aria-label": "Hear your answer" },
            [["always", "After every alert"], ["questions", "When it asks something"], ["off", "Off"]].map(([v, l]) => el("option", { value: v, selected: (settings.listen_after_notice || "always") === v }, l)));
          pick.addEventListener("change", async () => { await call("save_settings", { listen_after_notice: pick.value }); await refreshData(); });
          return pick;
        })()
      ),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Music while Codoh talks"),
          el("small", {}, brief("What happens to music and videos while Codoh talks or you're in a call with it. || They come back after it, and live calls are never paused.") + (withAbdoh() ? " While Abdoh runs, it goes by Abdoh's own setting." : ""))
        ),
        (() => {
          const pick = el("select", { class: "input", style: "width:auto;min-width:160px", "aria-label": "Music while Codoh talks" },
            [["pause", "Pause it"], ["duck", "Lower it"], ["nothing", "Leave it"]].map(([v, l]) => el("option", { value: v, selected: (settings.media_while_talking || "pause") === v }, l)));
          pick.addEventListener("change", async () => { await call("save_settings", { media_while_talking: pick.value }); await refreshData(); });
          return pick;
        })()
      ),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Talk over Codoh on a call"),
          el("small", {}, "Start speaking and it stops to listen. Turn off if it cuts itself off on speakers.")
        ),
        switchControl(settings.call_barge_in !== false, async (on) => {
          await call("save_settings", { call_barge_in: Boolean(on) });
          await refreshData();
        })
      ),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "The chat's own agent answers calls"),
          el("small", {}, brief("It knows everything it did. Uses its plan like a message does. || It answers in about a second and works on meanwhile. Off: Codoh's quick AI answers from what it can read in the chat."))
        ),
        switchControl(settings.call_agent !== false, async (on) => {
          await call("save_settings", { call_agent: Boolean(on) });
          await refreshData();
        })
      ),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Voice engine"),
          el("small", {}, withAbdoh() ? "Piper downloads ~60 MB once and shares models with Abdoh." : "Piper downloads ~60 MB once.")
        ),
        engineSelect
      ),
      el("div", { class: "row stack" },
        el("div", { class: "btn-row" },
          el("b", {}, "English voice"),
          statusTag(vm.piper_ready, "Installed", "Not downloaded")
        ),
        el("div", { class: "btn-row", style: "flex-wrap:nowrap" },
          voiceSelect,
          !vm.piper_ready
            ? el("button", { class: "btn small primary", type: "button", disabled: dl.state === "downloading", onclick: async () => {
                const r = await call("download_voice_model", "piper", voiceSelect.value);
                if (!r || !r.ok) toast((r && r.error) || "Download failed.", true);
                await refreshData();
                renderTab();
              } }, "Download")
            : null,
          el("button", { class: "btn small", type: "button", onclick: async () => {
            const r = await call("test_voice", "Codoh voice is ready.");
            if (!r || !r.ok) toast((r && r.error) || "Couldn't play voice.", true);
          } }, "Test voice")
        )
      )
    );

    // STT Dictation card
    const sttModels = (vm.stt_models || []).filter((m) => m.ready || (m.downloadable && m.fits !== false));
    const recommended = sttModels.find((m) => m.recommended && m.ready) || sttModels.find((m) => m.id === vm.stt_default_download_id);
    const picked = sttModels.find((m) => m.id === vm.stt_chosen_id) || null;
    const shown = picked || recommended || null;  // what the list stands on
    const modelName = (m) => `${m.name}${m.on_gpu ? " on your graphics card" : ""}`;
    const sttSelect = el("select", { class: "input", "aria-label": "Speech-to-text model" },
      recommended ? el("option", { value: "" }, `Recommended: ${modelName(recommended)}${recommended.ready ? "" : ` (${recommended.size_mb} MB)`}`) : null,
      ...sttModels.map((m) => el("option", { value: m.id, selected: Boolean(picked && m.id === picked.id) },
        `${modelName(m)}${m.ready ? " (installed)" : ` (downloads ${m.size_mb} MB)`}`))
    );
    sttSelect.addEventListener("change", async () => {
      const r = await call("save_settings", { speech_model: sttSelect.value });
      if (!r || !r.ok) toast((r && r.error) || "Couldn't save the model.", true);
      await refreshData();
      renderTab();
    });
    const active = sttModels.find((m) => m.id === vm.stt_active_id);

    const mics = d.mics || {};
    const micSelect = el("select", { class: "input", "aria-label": "Microphone" },
      el("option", { value: "" }, "System default microphone"),
      ...(mics.devices || []).map((m) =>
        el("option", { value: m.name, selected: Boolean(m.chosen) }, `${m.name}${m.default ? " (default)" : ""}`)),
      mics.connected === false
        ? el("option", { value: mics.current, selected: true }, `${mics.current} (not connected)`)
        : null
    );
    micSelect.addEventListener("change", async () => {
      await call("save_settings", { mic_device: micSelect.value });
      await refreshData();
      toast("Microphone saved.");
    });

    const dlBox = dl.state === "downloading"
      ? el("div", { class: "row stack" },
          el("div", { class: "btn-row" },
            el("b", {}, `Downloading ${dl.model || dl.kind}…`),
            el("span", { class: "muted" }, `${dl.percent || 0}%`)
          ),
          el("div", { class: "st-progress" },
            el("div", { class: "st-progress-fill", style: `width:${Math.max(4, dl.percent || 0)}%` })
          )
        )
      : dl.state === "failed" && dl.error
        ? el("div", { class: "row" }, el("span", { class: "tag bad" }, `Download failed: ${dl.error}`))
        : null;

    const sttCard = el("div", { class: "card" },
      el("h3", {}, "Live dictation", sharedBadge({ shared: vm.stt_shared, source: vm.stt_source })),
      el("p", { class: "lead" }, withAbdoh()
        ? brief("Speak instead of typing your message. || The models are shared with Abdoh, so they're never downloaded twice.")
        : "Speak instead of typing your message."),
      el("div", { class: "row stack" },
        el("div", { class: "btn-row" },
          el("b", {}, "Speech-to-text model"),
          statusTag(vm.stt_ready, active ? `In use: ${modelName(active)}` : "Ready", "Needs download", !vm.stt_ready)
        ),
        el("div", { class: "btn-row", style: "flex-wrap:nowrap" },
          sttSelect,
          shown && !shown.ready
            ? el("button", { class: "btn small primary", type: "button", disabled: dl.state === "downloading", onclick: async () => {
                const r = await call("download_voice_model", "stt", shown.id);
                if (!r || !r.ok) toast((r && r.error) || "Couldn't start download.", true);
                await refreshData();
                renderTab();
              } }, "Download")
            : null
        ),
        picked && !picked.ready && active
          ? el("small", { class: "muted" }, `${active.name} listens until ${picked.name} is downloaded.`)
          : null
      ),
      dlBox,
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Tidy up voice typing with AI"),
          el("small", {}, brief("When you stop, your orchestrator AI tidies what you said. || It fixes punctuation, paragraphs and lists, and leaves out what you said twice by accident, false starts and “um”. A word that was misheard is corrected when the chat makes clear which one you meant. “As I said it” above the box brings your own words back. While you speak, Shift+Enter starts a new line."))
        ),
        switchControl(settings.tidy_dictation !== false, async (on) => {
          await call("save_settings", { tidy_dictation: Boolean(on) });
          await refreshData();
        })
      ),
      el("div", { class: "row stack" },
        el("label", { style: "font-weight:600;font-size:13px" }, "Microphone"),
        micSelect,
        mics.connected === false
          ? el("small", { class: "muted" }, "It's unplugged, so Codoh listens with the default microphone until it's back.")
          : null
      )
    );

    scheduleDownloadPoll();
    return el("div", {}, piperCard, sttCard);
  }

  /* ---------- Tab 3: Phone App ---------- */

  function renderPhoneTab() {
    const d = state.data;
    const settings = d.settings || {};
    const phone = d.phone || {};
    const ts = phone.tailscale || {};
    const phones = Array.isArray(phone.phones) ? phone.phones : [];

    const mainCard = el("div", { class: "card" },
      el("h3", {}, "Codoh Phone App"),
      el("p", { class: "lead" }, brief(`Your chats on your phone, in an app of its own, separate from Abdoh's. || It runs on port ${phone.port || settings.phone_port || 47821} (Tailscale HTTPS :${phone.https_port || settings.phone_https_port || 8443}).`)),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Enable Codoh Phone App"),
          el("small", phone.error ? { style: "color:var(--danger)", role: "alert" } : {}, phone.error || (phone.running ? `Listening on 127.0.0.1:${phone.port}` : "Start Codoh's local phone server."))
        ),
        switchControl(phone.enabled || settings.phone, async (on) => {
          const r = await call("phone_toggle", on);
          if (!r || !r.ok) toast((r && r.error) || "Couldn't toggle phone server.", true);
          await refreshData();
          renderTab();
        })
      ),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Tailscale HTTPS share"),
          el("small", {}, ts.shared && ts.address
            ? `Live at ${ts.address}`
            : !ts.installed ? "Tailscale not detected on this computer." : !ts.signed_in ? "Sign in to Tailscale first."
              : ts.running === false ? ts.error || "Tailscale is off. Turn it on in the Tailscale app." : `Ready to share on :${phone.https_port || 8443}`)
        ),
        statusTag(Boolean(ts.shared), "Shared", "Local only"),
        ts.shared
          ? el("button", { class: "btn small", type: "button", onclick: async () => {
              const r = await call("phone_tailscale_unshare");
              if (!r || !r.ok) toast((r && r.error) || "Couldn't stop Tailscale share.", true);
              await refreshData();
              renderTab();
            } }, "Stop sharing")
          : el("button", { class: "btn small primary", type: "button", disabled: !ts.installed || !ts.signed_in || ts.running === false, onclick: async () => {
              const r = await call("phone_tailscale_share");
              if (r && r.link) { call("open_link", r.link); toast("Allow HTTPS on the page that opens, then press Share again."); }
              else if (!r || !r.ok) toast((r && r.error) || "Couldn't share via Tailscale.", true);
              await refreshData();
              renderTab();
            } }, "Share")
      ),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Allow terminal from phone"),
          el("small", {}, "Let paired phones run shell commands inside project workspaces.")
        ),
        switchControl(settings.phone_terminal, async (on) => {
          const r = await call("save_settings", { phone_terminal: on });
          if (r && !r.ok) toast(r.error || "Couldn't save it.", true);
          await refreshData();
        })
      )
    );

    const pairCard = el("div", { class: "card" },
      el("h3", {}, "Paired phones"),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Pair a new phone"),
          el("small", {}, "Generate a one-time pairing code and QR code to sign in your phone.")
        ),
        el("button", { class: "btn small primary", type: "button", onclick: async () => {
          const r = await call("phone_pair_code");
          if (!r || !r.ok) {
            toast((r && r.error) || "Couldn't create pairing code.", true);
            return;
          }
          state.pairInfo = r;
          renderTab();
        } }, "Pair phone")
      ),
      state.pairInfo
        ? el("div", { class: "row stack" },
            el("div", { class: "btn-row" },
              state.pairInfo.qr_svg ? el("div", { class: "st-qr", html: state.pairInfo.qr_svg }) : null,
              el("div", {},
                el("div", { class: "muted", style: "margin-bottom:6px" }, "Pairing code"),
                el("div", { class: "st-code" }, state.pairInfo.code || ""),
                state.pairInfo.url ? el("div", { class: "muted", style: "margin-top:8px;font-size:12.5px" }, state.pairInfo.url) : null
              )
            )
          )
        : null,
      phones.length
        ? el("div", {},
            ...phones.map((p) =>
              el("div", { class: "row" },
                el("div", { class: "label" },
                  el("b", {}, p.name || "Phone"),
                  el("small", {}, p.last_seen ? `Last seen ${p.last_seen}` : "Paired")
                ),
                el("button", { class: "btn small danger", type: "button", onclick: async () => {
                  await call("phone_unpair", p.id);
                  await refreshData();
                  renderTab();
                } }, "Unpair")
              )
            )
          )
        : el("div", { class: "row" }, el("span", { class: "muted" }, "No phones paired yet."))
    );

    return el("div", {}, mainCard, pairCard);
  }

  /* ---------- Tab 4: Themes ---------- */

  const THEME_IDEAS = [
    ["Paper", "Warm off-white paper, dark ink text, a deep red accent, serif headings."],
    ["Terminal", "Black background, phosphor green text and accent, monospace everywhere, sharp corners."],
    ["Nord", "Cool arctic blues and greys, soft frosty accent, calm and low contrast but readable."],
    ["Sunset", "Dark plum background, warm orange-to-pink gradient for the logo and buttons."],
  ];

  function renderThemesTab() {
    const now = (state.data.settings || {}).theme || "system";
    const card = (id, name, extra = null) => {
      const chosen = id === now;
      return el("div", { class: `st-theme-wrap${extra ? " mine" : ""}` },
        el("button", { class: `st-theme${chosen ? " on" : ""}`, type: "button", "aria-pressed": String(chosen), onclick: () => pickTheme(id) },
          el("div", { html: CodohThemes.picture(id) }),
          el("span", {}, name, chosen ? el("i", { style: "display:contents", html: svg("check") }) : null)),
        extra);
    };
    const group = (title, lead, cards) => el("div", { class: "card" },
      el("h3", {}, title), lead ? el("p", { class: "lead" }, lead) : null, el("div", { class: "st-themes" }, cards));
    const of = (dark) => CodohThemes.list.filter((t) => t.dark === dark).map((t) => card(t.id, t.name));
    const chats = (typeof App !== "undefined" && App.themeChats) || {};
    const mine = CodohThemes.custom().map((t) => card(t.id, t.name, el("div", { class: "st-theme-tools" },
      el("button", { class: "btn small", type: "button", title: chats[t.id] ? "Open its chat and go on changing it" : "Change it with your AI", onclick: () => editTheme(t.id) }, "Edit with AI"),
      el("button", { class: "btn small danger", type: "button", title: "Delete this theme", onclick: () => deleteTheme(t) }, "Delete"),
      chats[t.id] ? el("small", { class: "st-theme-chat" }, `Chat · ${ago(chats[t.id].updated)}`) : null)));
    return el("div", {}, makeThemeCard(mine), group("Dark themes", null, of(true)), group("Light themes", null, of(false)),
      group("Follow Windows", "Indigo Day or Indigo Night, whichever Windows is set to.", [card("system", "Follow Windows")]));
  }

  /* ---------- Customize: changing Codoh by asking (story 326) ---------- */

  const CUSTOMIZE_IDEAS = [
    ["Hide the Run chip", "Hide the Run chip in the top bar."],
    ["A Fork button", "Add a Fork button to the chat's top bar that forks the chat."],
    ["Terminal → Shell", "Rename the Terminal chip to Shell."],
    ["Taller message box", "Make the message box start taller, about five lines."],
  ];

  function renderCustomizeTab() {
    const wrap = el("div", {}, el("p", { class: "muted" }, "Loading your changes…"));
    call("codoh_mods").then((r) => { if (wrap.isConnected) wrap.replaceChildren(customizeBody((r && r.mods) || [])); });
    return wrap;
  }

  function customizeBody(mods) {
    const box = el("textarea", { class: "input st-theme-wish", rows: "3", maxlength: "2000", "aria-label": "What to change",
      placeholder: "What would you like different? e.g. “Hide the Run chip” or “Add a button that opens the terminal”." });
    const go = el("button", { class: "btn primary", type: "button" }, el("i", { style: "display:contents", html: svg("sparkle") }), "Change it");
    const ideas = el("div", { class: "st-theme-ideas" }, CUSTOMIZE_IDEAS.map(([label, text]) =>
      el("button", { class: "chip", type: "button", onclick: () => { box.value = text; box.focus(); } }, label)));
    go.onclick = () => customize(box.value, go);
    box.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); go.click(); } });
    const safe = window.CodohModsLoader && window.CodohModsLoader.safe();
    const rows = mods.map((m) => {
      const toggle = el("input", { type: "checkbox", class: "switch", checked: m.on, "aria-label": `${m.name} on`, title: m.on ? "On" : "Off" });
      toggle.onchange = async () => {
        const r = await call("codoh_mod_set", m.id, toggle.checked);
        if (!r || !r.ok) { toggle.checked = !toggle.checked; toast((r && r.error) || "Couldn't change it.", true); return; }
        reloadSoon(toggle.checked ? `“${m.name}” is on.` : `“${m.name}” is off.`);
      };
      return el("div", { class: "st-mod" },
        toggle,
        el("div", { class: "st-mod-text" }, el("b", {}, m.name), m.about ? el("small", {}, m.about) : null),
        el("button", { class: "btn small", type: "button", onclick: () => {
          box.value = `Change the mod “${m.name}” (mods/${m.id}/): `;
          box.focus();
          box.setSelectionRange(box.value.length, box.value.length);
        } }, "Ask to change this"),
        el("button", { class: "btn small", type: "button", onclick: () => renameMod(m) }, "Rename"),
        el("button", { class: "btn small danger", type: "button", onclick: () => deleteMod(m) }, "Delete"));
    });
    return el("div", {},
      safe ? el("div", { class: "card st-mods-safe" }, el("b", {}, "Codoh opened without your changes."),
        el("span", {}, " Close and open it again (without Shift) to have them back.")) : null,
      el("div", { class: "card" },
        el("h3", {}, "Do it yourself"),
        el("p", { class: "lead" }, brief("Drag parts of the window, give them your own name, or hide them. || The window stays as it is, with a dashed line around everything you can change: the projects, the chat's buttons, the message box, the right panel, the Codoh menu and these tabs.")),
        el("button", { class: "btn", type: "button", id: "st-arrange", onclick: () => { state.dialog.close(); window.CodohLayout.open(); } }, "Customize the window")),
      el("div", { class: "card" },
        el("h3", {}, "Chats"),
        choiceRow("working_logo", "Working chats", "How the logo of a chat that works moves in the list, here and on the phone.",
          [["breathe", "Breathe"], ["turn", "Turn"], ["bounce", "Bounce"], ["still", "Still"]]),
        switchRow("quotes_lead_back", "Quotes lead back", "Click a quote in a sent message, and Codoh goes to where it's from. || That's a part you replied to, or added from a file; its words are lit up there. Off: a click shows all of the quote."),
        switchRow("fold_prompts", "Fold long prompts", "A long prompt of yours shows its beginning, with Read more under it.")),
      el("div", { class: "card st-theme-make" },
        el("h3", {}, "Ask your AI"),
        el("p", { class: "lead" }, brief("For anything else, say what you'd like different and your AI changes it in a chat. || Rename something, make it bigger, add a menu item or a button for something Codoh already does. Each change is a mod you can switch off here.")),
        el("div", { class: "st-theme-form" }, box, el("div", { class: "st-theme-go" }, ideas, go)),
        el("p", { class: "muted small" }, brief("Only what you see and touch can change. || How Codoh works inside (how it runs the agents, its settings) is part of the app and is replaced by every update, so a mod can't change it."))),
      el("div", { class: "card" },
        el("div", { class: "st-mods-head" }, el("h3", {}, "Your changes"),
          mods.some((m) => m.on) ? el("button", { class: "btn small", type: "button", onclick: allModsOff }, "Turn all off") : null),
        rows.length ? el("div", { class: "st-mods" }, rows) : el("p", { class: "muted" }, "None yet."),
        el("p", { class: "muted small" }, "If a change ever gets in the way, hold Shift while Codoh opens, or use the tray's “Open without mods”.")));
  }

  async function customize(words, button) {
    if (!String(words || "").trim()) { toast("Say what you'd like to change.", true); return; }
    button.disabled = true;
    const r = await call("codoh_customize", words);
    button.disabled = false;
    if (!r || !r.ok) { toast((r && r.error) || "Couldn't start it.", true); return; }
    if (r.said) { toast(r.said); return; }  // hiding a button needs no AI: it's done
    if (state.dialog) state.dialog.close();
    if (window.Codoh && window.Codoh.open) window.Codoh.open(r.chat);
    toast("Your AI is making the change. Codoh reloads when it's done.");
  }

  async function renameMod(m) {
    const name = await promptBox("Rename this change", m.name);
    if (!name || name === m.name) return;
    const r = await call("codoh_mod_rename", m.id, name);
    if (!r || !r.ok) { toast("Couldn't rename it.", true); return; }
    renderTab();
  }

  async function deleteMod(m) {
    if (!(await confirmBox(`Delete “${m.name}”? Its files go too.`, "Delete", true))) return;
    const r = await call("codoh_mod_delete", m.id);
    if (!r || !r.ok) { toast("Couldn't delete it.", true); return; }
    reloadSoon(`“${m.name}” is gone.`);
  }

  async function allModsOff() {
    const r = await call("codoh_mods_all_off");
    if (!r || !r.ok) { toast("Couldn't turn them off.", true); return; }
    reloadSoon("All your changes are off.");
  }

  /* A mod on or off shows after the page loads again: back on this tab. */
  function reloadSoon(note) {
    toast(note);
    sessionStorage.setItem("codoh.settings.reopen", "customize");
    setTimeout(() => window.CodohModsLoader ? window.CodohModsLoader.reload() : location.reload(), 600);
  }

  /* "Make your own": a name and a wish; the user's own AI writes it in a chat, and every change
     shows at once. Only how Codoh looks changes. */
  function makeThemeCard(mine) {
    const name = el("input", { class: "input", type: "text", maxlength: "40", placeholder: "Name (e.g. Midnight Mint)", "aria-label": "Theme name" });
    const wish = el("textarea", { class: "input st-theme-wish", rows: "3", maxlength: "2000", placeholder: "Describe it: colours, mood, fonts, corners… e.g. “Dark forest green, cream text, rounded and soft.”", "aria-label": "Describe the theme" });
    const go = el("button", { class: "btn primary", type: "button" }, el("i", { style: "display:contents", html: svg("sparkle") }), "Create with AI");
    const ideas = el("div", { class: "st-theme-ideas" }, THEME_IDEAS.map(([label, text]) =>
      el("button", { class: "chip", type: "button", onclick: () => { if (!name.value.trim()) name.value = label; wish.value = text; wish.focus(); } }, label)));
    go.onclick = async () => {
      go.disabled = true;
      const start = { ...CodohThemes.current((state.data.settings || {}).theme || "system") };
      const r = await call("theme_create", name.value.trim() || "My theme", wish.value.trim(), start);
      go.disabled = false;
      if (!r || !r.ok) { toast((r && r.error) || "Couldn't make the theme.", true); return; }
      openThemeChat(r, !r.sent);
    };
    wish.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); go.click(); } });
    return el("div", { class: "card st-theme-make" },
      el("h3", {}, "Your themes"),
      el("p", { class: "lead" }, brief("Describe a theme and your AI makes it in a chat. || You see every change as it happens, here and on your phone. Only the look changes, never what Codoh does.")),
      el("div", { class: "st-theme-form" }, name, wish, el("div", { class: "st-theme-go" }, ideas, go)),
      mine.length ? el("div", { class: "st-themes" }, mine) : null);
  }

  function openThemeChat(r, draft) {
    if (r.error) toast(r.error, true);
    if (!r.chat) return;
    if (state.dialog) state.dialog.close();
    if (window.Codoh && window.Codoh.open) window.Codoh.open(r.chat);
    if (draft && window.Codoh && window.Codoh.draft) {
      window.Codoh.draft(`Change my Codoh theme in \`${r.slug}/\` (read AGENTS.md first): `, r.chat);
    }
    toast("Your AI is making the theme: it changes as it goes.");
  }

  async function editTheme(id) {
    const r = await call("theme_edit", id);
    if (!r || !r.ok) { toast((r && r.error) || "Couldn't open the theme.", true); return; }
    openThemeChat(r, !r.reused);
  }

  /* "2 h ago" for a theme's chat. */
  function ago(at) {
    const s = Math.max(0, Date.now() / 1000 - Number(at || 0));
    if (!at || s < 60) return "just now";
    if (s < 3600) return `${Math.round(s / 60)} min ago`;
    if (s < 86400) return `${Math.round(s / 3600)} h ago`;
    return `${Math.round(s / 86400)} d ago`;
  }

  async function deleteTheme(t) {
    if (!(await confirmBox(`Delete the theme “${t.name}”? Its files go too.`, "Delete", true))) return;
    const r = await call("theme_delete", t.id);
    if (!r || !r.ok) { toast((r && r.error) || "Couldn't delete it.", true); return; }
    const mine = await call("themes_custom");
    if (mine && mine.ok && window.CodohShell) window.CodohShell.customThemes(mine.themes);
    state.data.settings = { ...state.data.settings, theme: (App.wanted === t.id ? "system" : (state.data.settings || {}).theme) };
    if (state.tab === "themes") renderTab();
  }

  async function pickTheme(id) {
    const before = (state.data.settings || {}).theme || "system";
    const show = (theme) => {
      state.data.settings = { ...state.data.settings, theme };
      if (window.CodohShell) window.CodohShell.applyTheme(theme);
      if (state.tab === "themes") renderTab();
    };
    show(id);
    const r = await call("save_settings", { theme: id });
    if (!r || !r.ok) {
      show(before);
      toast((r && r.error) || "Couldn't save the theme.", true);
    }
  }

  /* ---------- Tab 5: General, and Tab 6: Abdoh ---------- */

  function renderAbdohTab() {
    const d = state.data;
    const settings = d.settings || {};
    const link = d.link || {};

    const linkLabel = link.connected
      ? `Connected to Abdoh${link.version ? ` v${link.version}` : ""}`
      : link.enabled ? "Running standalone" : "Bridge disabled";

    const linkCard = el("div", { class: "card" },
      el("h3", {}, "Abdoh", link.installed ? statusTag(Boolean(link.connected), linkLabel, linkLabel) : null),
      el("p", { class: "lead" }, link.installed
        ? brief("Your voice assistant for the PC. It can work together with Codoh. || Linked, it can tell you what Codoh is doing, take your orders by voice, say when Codoh needs you, and share one speaker queue and speech models with it.")
        : brief("A separate voice assistant for the PC. It isn't installed on this computer. || Codoh works fine without it; install it and it can link to Codoh here.")),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Link with Abdoh"),
          el("small", {}, "Let Codoh and Abdoh talk to each other on this computer when both are running.")
        ),
        switchControl(settings.abdoh_bridge, async (on) => {
          await call("save_settings", { abdoh_bridge: on });
          await refreshData();
          renderTab();
        })
      ),
      !link.connected && link.installed
        ? el("div", { class: "row" },
            el("div", { class: "label" },
              el("b", {}, "Abdoh is installed"),
              el("small", {}, "Launch Abdoh to connect voice control and shared speech.")
            ),
            el("button", { class: "btn small", type: "button", onclick: async () => {
              const r = await call("launch_abdoh");
              toast(r && r.ok ? "Launching Abdoh…" : ((r && r.error) || "Couldn't launch Abdoh."), !(r && r.ok));
            } }, "Launch Abdoh")
          )
        : null
    );
    return el("div", {}, linkCard);
  }

  function renderGeneralTab() {
    const d = state.data;
    const settings = d.settings || {};
    const info = d.info || {};

    const upd = state.updateInfo;
    const generalCard = el("div", { class: "card" },
      el("h3", {}, "General"),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Where new chats run"),
          el("small", {}, brief("On this computer, in the cloud, or let Codoh choose for each chat. || You can change it per chat. Each agent's cloud is set up in the AI tab."))
        ),
        (() => {
          const pick = el("select", { class: "input", style: "width:auto;min-width:160px", "aria-label": "Where new chats run" },
            [["local", "On this computer"], ["cloud", "In the cloud"], ["auto", "Let Codoh choose"]].map(([v, l]) => el("option", { value: v, selected: (settings.run_where || "local") === v }, l)));
          pick.addEventListener("change", async () => { await call("save_settings", { run_where: pick.value }); await refreshData(); });
          return pick;
        })()
      ),
      choiceRow("after_send", "When I send a message", "Stay: what you're reading further up doesn't move. || Here and on the phone. At the end of a chat it's followed as always.",
        [["end", "Go to the end"], ["stay", "Stay where I am"]]),
      switchRow("dates_with_ai", "AI reads unclear dates", "When a date field can't read what you typed, Enter asks your orchestrator AI. || Typing mistakes are understood without it."),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Start at login"),
          el("small", {}, "Launch Codoh minimized in the system tray when you sign in.")
        ),
        switchControl(settings.autostart, async (on, input) => {
          const r = await call("autostart_set", on);
          if (!r || !r.ok) {
            input.checked = !on;
            toast((r && r.error) || "Couldn't update login startup.", true);
            return;
          }
          toast(r.message || (on ? "Codoh will start at login." : "Start at login turned off."));
          await refreshData();
        })
      ),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "“Open in Codoh” in Explorer"),
          el("small", {}, brief("Right-click a folder and choose it: the project opens with its latest chat. || Windows 11 shows it under “Show more options”."))
        ),
        switchControl(settings.explorer_menu, async (on, input) => {
          const r = await call("explorer_menu_set", on);
          if (!r || !r.ok) { input.checked = !on; toast((r && r.error) || "Couldn't change Explorer's menu.", true); return; }
          toast(on ? "“Open in Codoh” is in Explorer's menu." : "It's out of Explorer's menu.");
          settings.explorer_menu = on;
        })
      ),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Look for updates"),
          el("small", {}, "Codoh says when a newer version is out. It's only installed when you say so.")
        ),
        switchControl(settings.check_updates !== false, async (on) => {
          await call("save_settings", { check_updates: on });
          await refreshData();
        })
      ),
      textSizeRow(),
      backupRow(),
      updateRow(info, settings, upd)
    );

    return el("div", {}, generalCard, copiesCard(), deletedCard());
  }

  /* The text size: the window's zoom, as in a browser (Ctrl and +, − or 0). */
  function textSizeRow() {
    const now = el("b", { class: "st-zoom", "aria-live": "polite" }, `${textPercent()} %`);
    const by = async (step) => { await call("text_size", step); };
    return el("div", { class: "row" },
      el("div", { class: "label" }, el("b", {}, "Text size"), el("small", {}, "How big everything in this window is. Also Ctrl with +, − or the mouse wheel, and Ctrl+0 for the usual size.")),
      el("div", { class: "btn-row" },
        el("button", { class: "btn small", type: "button", "aria-label": "Smaller", onclick: () => by(-1) }, "−"), now,
        el("button", { class: "btn small", type: "button", "aria-label": "Bigger", onclick: () => by(1) }, "+")));
  }
  /* What you set up here, in one file (ABDOH_EPIC_27.md). */
  function backupRow() {
    const loaded = async () => { App.settings = (await call("get_settings")) || App.settings; if (state.dialog) { await refreshData(); renderTab(); } };
    const undo = (id) => async () => { const got = await call("backup_undo", id); await loaded(); return got; };
    return el("div", { class: "row" },
      el("div", { class: "label" }, el("b", {}, "Backup"), el("small", {}, "What you set up here in one file: settings, themes, layout and shortcuts. Never keys, passwords or chats.")),
      el("div", { class: "btn-row" },
        el("button", { class: "btn small", type: "button", onclick: () => need("backup.js").then(() => Backup.save()) }, "Save…"),
        el("button", { class: "btn small", type: "button", onclick: () => need("backup.js").then(() => Backup.load({ loaded, undo })) }, "Load…")));
  }

  function layoutChanged() {
    renderTabsBar();
    for (const now of document.querySelectorAll(".st-zoom")) now.textContent = `${textPercent()} %`;
  }

  /* Chats you deleted lately: back, or gone for good (ABDOH_EPIC_27.md). */
  function copiesCard() {
    const rows = el("div", { "data-yours": "" });
    const about = "A chat can work in its own copy of a project. It's on this computer until you throw it away.";
    const lead = el("p", { class: "lead" }, about);
    const card = el("div", { class: "card", id: "set-copies" }, el("h3", {}, "Copies of projects"), lead, rows);
    const size = (n) => (n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : `${Math.max(1, Math.round(n / 1e6))} MB`);
    const draw = async () => {
      const r = await call("codoh_copies");
      if (!r || !r.ok || !card.isConnected) return;
      lead.textContent = `${about}${r.copies.length ? "" : " There's none now."}`;
      rows.replaceChildren(...r.copies.map((c) => el("div", { class: "row" },
        el("div", { class: "label" }, el("b", {}, c.title), el("small", {}, `${c.project} · ${size(c.bytes)}${c.deleted ? " · the chat is deleted" : ""}`)),
        el("button", { class: "btn small danger", type: "button", "aria-label": `Throw away the copy of “${c.title}”`, onclick: async (e) => {
          const button = e.currentTarget;
          button.disabled = true;
          let done = await call("codoh_copies_remove", c.chat, false);
          if (done && done.unsaved) {
            await need("owncopy.js");
            if (!(await confirmBox(CodohCopy.lost(done.unsaved), "Throw away", true))) { button.disabled = false; return; }
            done = await call("codoh_copies_remove", c.chat, true);
          }
          button.disabled = false;
          if (done && done.ok) toast("The copy is gone."); else toast((done && done.error) || "That didn't work.", true);
          if (window.Codoh) window.Codoh.refresh();
          draw();
        } }, "Throw away"))));
    };
    if (!state.looking) setTimeout(draw, 0);  // sizes take a moment: only once it's on the page
    return card;
  }

  function deletedCard() {
    const lead = el("p", { class: "lead" }, "A chat you delete can be brought back for two weeks.");
    const rows = el("div", { "data-yours": "" });
    const draw = async () => {
      const r = await call("codoh_trash");
      if (!r || !rows.isConnected) return;
      const again = async (name, id, said) => {
        const done = await call(name, id);
        if (done && done.ok) toast(said); else toast((done && done.error) || "That didn't work.", true);
        if (window.Codoh) window.Codoh.refresh();
        draw();
      };
      rows.replaceChildren(...r.chats.map((c) => el("div", { class: "row" },
        el("div", { class: "label" }, el("b", {}, c.title || "New chat"), el("small", {}, `${String(c.folder).split(/[\\/]/).filter(Boolean).pop() || ""} · deleted ${ago(c.at)}`)),
        el("button", { class: "btn small", type: "button", onclick: () => again("codoh_trash_restore", c.id, `“${c.title}” is back.`) }, "Restore"),
        el("button", { class: "btn small danger", type: "button", onclick: async () => {
          if (await confirmBox(`Delete “${c.title}” for good? It can't be brought back then.`, "Delete for good", true)) again("codoh_trash_forget", c.id, "It's gone for good.");
        } }, "Delete for good"))));
      lead.textContent = `A chat you delete can be brought back for two weeks.${r.chats.length ? "" : " There's none now."}`;
    };
    if (!state.looking) setTimeout(draw, 0);  // once it's on the page
    return el("div", { class: "card" }, el("h3", {}, "Recently deleted"), lead, rows);
  }

  /* Render GitHub release notes (Markdown) safely into DOM nodes. */
  function renderReleaseNotes(notes) {
    const box = el("div", { class: "update-notes-body" });
    if (window.AbdohMarkdown && typeof window.AbdohMarkdown.parse === "function" && typeof window.AbdohMarkdown.render === "function") {
      box.append(window.AbdohMarkdown.render(window.AbdohMarkdown.parse(String(notes || ""))));
      return box;
    }
    for (const line of String(notes || "").split(/\r?\n/)) {
      const trimmed = line.trim();
      if (!trimmed) continue;
      if (/^#{1,4}\s+/.test(trimmed)) box.append(el("h4", {}, trimmed.replace(/^#{1,4}\s+/, "")));
      else if (/^[-*•]\s+/.test(trimmed)) box.append(el("p", {}, `• ${trimmed.replace(/^[-*•]\s+/, "")}`));
      else box.append(el("p", {}, trimmed));
    }
    return box;
  }

  function openUpdateNotes(upd, info) {
    if (!upd) return;
    const when = upd.published_at ? new Date(upd.published_at) : null;
    const dateLine = when && !Number.isNaN(when.getTime()) ? `Released ${when.toLocaleDateString()}` : "";
    const meta = [upd.title && upd.title !== `v${upd.version}` ? upd.title : "", `You have v${info.version || App.version || ""}`, dateLine].filter(Boolean).join(" · ");
    const content = el("div", {},
      meta ? el("p", { class: "update-notes-meta" }, meta) : null,
      upd.notes ? renderReleaseNotes(upd.notes)
        : el("p", { class: "update-notes-meta" }, "No release notes were included with this version."));
    const actions = [];
    if (upd.url) {
      actions.push(el("button", { class: "btn", type: "button", onclick: () => call("open_link", upd.url) }, "Open on GitHub"));
    }
    actions.push(el("div", { class: "spacer" }),
      el("button", { class: "btn", type: "button", onclick: () => dialog.close() }, "Close"),
      el("button", { class: "btn primary", type: "button", onclick: async (e) => {
        e.currentTarget.disabled = true;
        const r = await call("install_update");
        if (r && r.state) state.updating = r;
        if (r && r.state === "failed") toast(r.error || "The update didn't work.", true);
        dialog.close();
        redrawUpdate();
      } }, `Install v${upd.version}`));
    const dialog = openModal({ title: `What's new in Codoh v${upd.version}`, wide: true, body: content, actions });
  }

  /* Codoh's version and its update: found, downloaded with a bar and installed here, as in
     Abdoh (story 318). It redraws itself as the download goes (onUpdate). */
  function updateRow(info, settings, upd) {
    const going = state.updating && state.updating.state;
    const version = (state.updating && state.updating.version) || (upd && upd.version) || "";
    const text = el("small", {});
    const controls = el("div", { class: "btn-row" });
    let notesBox = null;
    const check = el("button", { class: "btn small", type: "button", onclick: async (e) => {
      e.currentTarget.disabled = true;
      const r = await call("check_update", true);
      state.updateInfo = r ? { ...r, checked: true } : { available: false, checked: true };
      if (!(r && r.available)) toast("Codoh is up to date.");
      redrawUpdate();
    } }, "Check updates");
    const restart = el("button", { class: "btn small", type: "button", onclick: () => call("restart_app") }, "Restart");
    if (going === "downloading") {
      const percent = Math.max(0, Math.min(100, Math.round(state.updating.percent || 0)));
      text.textContent = `Downloading Codoh ${version}: ${percent}%. Codoh works as usual meanwhile.`;
      controls.append(el("div", { class: "update-bar", role: "progressbar", "aria-label": "Update download", "aria-valuenow": percent, "aria-valuemin": 0, "aria-valuemax": 100 },
        el("i", { style: `width:${percent}%` })));
    } else if (going === "installing") {
      text.textContent = `Installing Codoh ${version}: Codoh closes now and opens again in a moment.`;
      controls.append(el("div", { class: "update-bar busy", role: "progressbar", "aria-label": "Installing", "aria-valuenow": 100, "aria-valuemin": 0, "aria-valuemax": 100 }, el("i", { style: "width:100%" })));
    } else if (upd && upd.available) {
      text.replaceChildren(going === "failed"
        ? `${state.updating.error || "The update didn't work."} You have ${info.version || App.version || ""}.`
        : brief(`Codoh ${upd.version} is out. You have ${info.version || App.version || ""}. || Installing downloads it here; Codoh then closes and opens again, updated.`, "Update"));
      if (upd.notes) {
        notesBox = renderReleaseNotes(upd.notes);
        notesBox.className = "update-notes-box";
      }
      controls.append(el("button", { class: "btn small primary", type: "button", onclick: async (e) => {
        e.currentTarget.disabled = true;
        const r = await call("install_update");
        if (r && r.state) state.updating = r;
        if (r && r.state === "failed") toast(r.error || "The update didn't work.", true);
        redrawUpdate();
      } }, going === "failed" ? "Try again" : `Install v${upd.version}`));
      if (upd.notes || upd.url) {
        controls.append(el("button", { class: "btn small", type: "button", onclick: () => openUpdateNotes(upd, info) }, "What's new"));
      }
      controls.append(check, restart);
    } else {
      text.textContent = upd && upd.checked ? "You're on the latest version." : `Data folder: ${info.app_dir || settings.app_dir || ""}`;
      controls.append(check, restart);
    }
    return el("div", { class: "row", id: "st-update-row" },
      el("div", { class: "label" }, el("b", {}, `Codoh v${info.version || App.version || ""}`), text, notesBox),
      controls);
  }

  function redrawUpdate() {
    const old = document.getElementById("st-update-row");
    if (!old || !state.data) return;
    old.replaceWith(updateRow(state.data.info || {}, state.data.settings || {}, state.updateInfo));
  }

  function renderTabsBar() {
    if (!state.tabBar) return;
    state.tabBar.replaceChildren(
      ...Arrange.list("settings", TABS, ([id]) => id, { all: true }).map(([id, label]) =>
        el(
          "button",
          {
            class: `st-tab${state.tab === id ? " active" : ""}`,
            type: "button",
            "data-item": id,
            onclick: () => {
              state.tab = id;
              renderTabsBar();
              renderTab();
              state.content.scrollTop = 0;
            },
          },
          Arrange.label("settings", id, label)
        )
      )
    );
  }

  function renderShortcutsTab() {
    const box = el("div", {});
    need("shortcuts.js").then(() => box.replaceChildren(el("div", { class: "card" },
      el("h3", {}, "Shortcuts"), el("p", { class: "lead" }, "Every key that does something. Change one by pressing the new keys."), Shortcuts.list())),
    () => toast("Couldn't load the list. Open it again.", true));
    return box;
  }

  const DRAW = {
    ai: renderAiTab, voice: renderVoiceTab, phone: renderPhoneTab, computers: () => window.CodohMachines.settings(),
    themes: renderThemesTab, customize: renderCustomizeTab, shortcuts: renderShortcutsTab, general: renderGeneralTab, abdoh: renderAbdohTab,
  };

  function renderTab() {
    if (state.content) {
      state.content.replaceChildren(DRAW[state.tab]());
      nameControls(state.content);
    }
  }

  /* ---------- the search (ABDOH_EPIC_27.md) ---------- */

  /* Tabs that ask something when they're drawn: what's on them, instead of drawing them to see. */
  const ON_TAB = {
    computers: ["Your computers", "Link a computer", "Show a code here"],
    themes: ["Your themes", "Dark themes", "Light themes", "Follow Windows"],
    customize: ["Arrange it yourself", "Ask your AI", "Your changes"],
  };
  /* Other names people look for (the names on the tabs are found by themselves). */
  const ALSO = {
    "Microphone": "mic headset input", "Speech-to-text model": "whisper parakeet dictation language", "Spoken alerts": "voice sound mute silent notifications", "Quiet times": "night hours do not disturb silent sleep",
    "In the cloud": "claude code codex antigravity github remote", "Account priority order": "fallback first", "Automatic account fallback": "limit switch",
    "Go on when a limit resets": "usage 5 hour continue", "Pair a new phone": "mobile iphone android qr", "Start at login": "startup autostart boot sign in",
    "Look for updates": "version new", "Link a computer": "laptop pc", "Follow Windows": "system light dark", "Voice engine": "piper speak off",
    "Your themes": "colours dark light make", "Ask your AI": "change codoh mods", "Tailscale HTTPS share": "phone network", "Link with Abdoh": "bridge assistant",
    "Shortcuts": "keyboard keys hotkey", "Text size": "zoom font bigger smaller larger letters",
    "Backup": "export import transfer new computer save load", "Copies of projects": "worktree branch disk space size throw away", "Recently deleted": "trash bin restore undo chats back",
  };

  /* Everything there is to find. The open tab first; the others are drawn once, off the page, one
     per idle moment. */
  function findable(give) {
    let all = [];
    ON_TAB.shortcuts = Keys.list().map((s) => s.label);
    const add = (id, label, items) => { all = [...all, ...items.map((i) => ({ ...i, tab: id, line: [label, i.line].filter(Boolean).join(" · ") }))]; };
    const left = [];
    for (const [id, label] of TABS) {
      add(id, "", [{ title: label, line: "", words: "" }]);
      if (id === state.tab && !ON_TAB[id]) add(id, label, Find.rows(state.content, ALSO));
      else if (!ON_TAB[id]) left.push([id, label]);
      else add(id, label, ON_TAB[id].map((title) => ({ title, line: "", words: ALSO[title] || "" })));
    }
    add("themes", "Themes", CodohThemes.list.concat(CodohThemes.custom()).map((t) => ({ title: t.name, line: "", words: "theme" })));
    give(state.found || all);  // what was found last time, until this time is through
    const next = () => {
      const tab = left.shift();
      if (!state.dialog) return;
      if (!tab) { state.found = all; give(all); return; }
      state.looking = true;
      try { add(...tab, Find.rows(DRAW[tab[0]](), ALSO)); } finally { state.looking = false; }
      if (!state.found) give(all);
      (window.requestIdleCallback || setTimeout)(next);
    };
    (window.requestIdleCallback || setTimeout)(next);
  }

  Keys.add({ id: "settings.find", group: "Settings", label: "Search the settings", keys: "ctrl+f",
    when: () => Boolean(state.dialog) && [...document.querySelectorAll(".modal")].pop() === state.dialog.modal,
    run: () => state.dialog.modal.querySelector(".find-input").focus() });

  /* To one of them: its tab, and the row lit once it's there (some tabs ask for theirs first). */
  function goToFound(item) {
    state.tab = item.tab;
    renderTabsBar();
    renderTab();
    state.content.scrollTop = 0;
    const until = Date.now() + 2000;
    const look = () => {
      if (!state.dialog || state.tab !== item.tab) return;
      const same = [...state.content.querySelectorAll("h3, b, .field > label, .row > label, .st-theme > span")].filter((n) => Find.named(n) === item.title);
      const node = same[item.nth || 0] || same[0];
      if (!node) { if (Date.now() < until) setTimeout(look, 60); return; }
      const target = node.closest(".row, .field, .st-theme, .st-mod") || node.closest(".card") || node;
      target.scrollIntoView({ block: "center" });
      target.classList.add("st-lit");
      setTimeout(() => target.classList.remove("st-lit"), 2600);
    };
    if (item.title !== TABS.find(([id]) => id === item.tab)[1]) look();
  }

  async function open(tab = "ai") {
    state.tab = TABS.some(([id]) => id === tab) ? tab : "ai";
    if (state.dialog) {
      renderTabsBar();
      await refreshData();
      renderTab();
      return;
    }
    state.tabBar = el("div", { class: "st-tabs" });
    state.content = el("div", { class: "st-content" }, el("p", { class: "muted" }, "Loading settings…"));
    state.content.addEventListener("wheel", () => window.Codoh && window.Codoh.closeList(), { passive: true });
    const wrap = el("div", { class: "st-page" }, state.tabBar, state.content);
    renderTabsBar();
    state.dialog = openModal({
      title: "Codoh Settings",
      head: Find.field({ label: "Search settings", items: findable, pick: goToFound }),
      wide: true,
      body: wrap,
      actions: [
        el("div", { class: "spacer" }),
        el("button", { class: "btn primary", type: "button", onclick: () => state.dialog && state.dialog.close() }, "Done"),
      ],
      onClose: () => {
        clearTimeout(state.pollTimer);
        state.dialog = null;
        state.content = null;
        state.tabBar = null;
        state.pairInfo = null;
        state.found = null;
      },
    });
    await refreshData();
    renderTab();
  }

  window.CodohSettings = {
    open,
    tabs: TABS,
    tabBar: () => state.tabBar,
    close: () => { if (state.dialog) state.dialog.close(); },
    layoutChanged,
    modelGroups,
    switchControl,
    onDownload(dl) {
      if (state.data.voiceModels && dl) {
        state.data.voiceModels.download = dl;
        if (state.dialog && state.tab === "voice") renderTab();
      }
    },
    /* One was changed by voice: the page shows it now, where it is. */
    async onSettings() {
      if (!state.dialog) return;
      const at = state.content.scrollTop;
      await refreshData();
      if (!state.dialog || state.content.contains(document.activeElement)
          && document.activeElement.matches("input[type=text], input[type=password], textarea")) return;
      renderTab();
      state.content.scrollTop = at;
    },
    /* A microphone was plugged in or out. */
    async onDevices() {
      if (!state.dialog) return;
      const mics = await call("microphones");
      if (!mics) return;
      state.data.mics = mics;
      if (state.dialog && state.tab === "voice") renderTab();
    },
    /* the user's own themes changed: the Themes tab shows them now */
    onThemes() {
      if (state.dialog && state.tab === "themes") {
        const form = state.content && state.content.querySelector(".st-theme-form");
        if (!form || !form.contains(document.activeElement)) renderTab();  // never while they type
      }
    },
    /* A newer Codoh was found meanwhile: General offers it. */
    setUpdate(found) {
      state.updateInfo = found;
      redrawUpdate();
    },
    onUpdate(up) {
      if (!up) return;
      state.updating = up;
      if (up.state === "failed" && up.error) toast(up.error, true);
      redrawUpdate();
    },
  };
})();
