/* Standalone Codoh Settings drawer: 4 tabs (AI & Orchestrator, Voice & Dictation, Phone App,
   Abdoh Link & General). Uses globals from shell.js (el, call, toast, openModal, App, svg). */
"use strict";

(() => {
  const TABS = [
    ["ai", "AI & Orchestrator"],
    ["voice", "Voice & Dictation"],
    ["phone", "Phone App"],
    ["general", "Abdoh Link & General"],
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
    data: {},
  };

  function statusTag(ok, yesLabel = "Ready", noLabel = "Not connected", warn = false) {
    const cls = ok ? "tag good" : warn ? "tag warn" : "tag";
    return el("span", { class: cls }, ok ? yesLabel : noLabel);
  }

  function sharedBadge(info) {
    if (!info || !info.shared) return null;
    const text = info.source === "abdoh" ? "Shared from Abdoh" : "Shared with Abdoh";
    return el("span", { class: "tag info" }, text);
  }

  function switchControl(checked, onChange, disabled = false) {
    const input = el("input", { type: "checkbox", class: "switch", disabled });
    input.checked = Boolean(checked);
    input.addEventListener("change", () => onChange(input.checked, input));
    return input;
  }

  async function refreshData() {
    const [settings, accounts, models, voiceModels, mics, phone, link, info] = await Promise.all([
      call("get_settings"),
      call("ai_accounts_state"),
      call("codoh_models"),
      call("voice_models_status"),
      call("microphones"),
      call("phone_state"),
      call("abdoh_link_state"),
      call("app_info"),
    ]);
    state.data = {
      settings: settings || App.settings || {},
      accounts: accounts || {},
      models: models || { models: [] },
      voiceModels: voiceModels || {},
      mics: Array.isArray(mics) ? mics : [],
      phone: phone || {},
      link: link || {},
      info: info || {},
    };
    if (settings) {
      App.settings = settings;
      App.voiceOn = Boolean(settings.voice_notify);
      if (window.CodohShell) window.CodohShell.renderVoicePill();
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

  function keyRow(label, desc, hasKey, apiMethod, placeholder) {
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
        el("b", {}, label),
        statusTag(hasKey, "Saved", "Not set"),
        el("span", { class: "muted", style: "font-size:12.5px" }, desc)
      ),
      el("div", { class: "btn-row", style: "flex-wrap:nowrap" }, input, saveBtn)
    );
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
        "sk-or-v1-..."
      ),
      keyRow("Anthropic API key", "Pay-as-you-go Claude API (sk-ant-...)", Boolean(settings.has_api_key), "save_anthropic_key", "sk-ant-..."),
      keyRow("Gemini API key", "Google AI Studio key", Boolean(settings.has_gemini_key), "save_gemini_key", "AIza...")
    );

    // 2. Orchestrator & Planning
    const modelsList = (d.models && d.models.models) || [];
    const curAcc = settings.orchestrator_account || "";
    const curMod = settings.orchestrator_model || "";
    const curVal = curAcc && curMod ? `${curAcc}::${curMod}` : "";
    const orchSelect = el("select", { class: "input" },
      el("option", { value: "" }, "Auto (follow active chat / account order)"),
      ...modelsList.map((m) => {
        const val = `${m.account}::${m.id || m.name}`;
        const opt = el("option", { value: val }, `${m.name || m.id} (${m.account})`);
        if (val === curVal) opt.selected = true;
        return opt;
      })
    );
    if (curVal && ![...orchSelect.options].some((o) => o.value === curVal)) {
      const custom = el("option", { value: curVal }, `${curMod} (${curAcc})`);
      custom.selected = true;
      orchSelect.append(custom);
    }
    orchSelect.addEventListener("change", async () => {
      const [a, m] = orchSelect.value ? orchSelect.value.split("::") : ["", ""];
      const r = await call("set_orchestrator", a || "", m || "");
      if (r && r.ok) toast("Orchestrator model updated.");
      await refreshData();
    });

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
        orchSelect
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
          el("b", {}, "Automatic account fallback"),
          el("small", {}, "Hand a chat to the next connected account when a plan hits its rate limit.")
        ),
        switchControl(settings.fallback, async (on) => {
          await call("save_settings", { fallback: on });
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

    return el("div", {}, accountsCard, orchCard);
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
      el("p", { class: "lead" }, "Short spoken alerts when an agent needs approval or finishes work. Hands off to Abdoh automatically when linked."),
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
          el("b", {}, "Voice engine"),
          el("small", {}, "Piper downloads ~60 MB once and shares models with Abdoh.")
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
    const sttModels = (vm.stt_models || []).filter((m) => m.downloadable || m.ready);
    const defaultDl = vm.stt_default_download_id || "parakeet-v2";
    const sttSelect = el("select", { class: "input" },
      ...sttModels.map((m) => {
        const suffix = m.ready ? " (Installed)" : m.size_mb ? ` (${m.size_mb} MB)` : "";
        const o = el("option", { value: m.id }, `${m.name}${suffix}`);
        if (m.id === (vm.stt_active_id || defaultDl)) o.selected = true;
        return o;
      })
    );

    const mics = d.mics || [];
    const micSelect = el("select", { class: "input" },
      el("option", { value: "" }, "System default microphone"),
      ...mics.map((m) => {
        const o = el("option", { value: m.name }, `${m.name}${m.default ? " (default)" : ""}`);
        if (m.name === (settings.mic_device || "")) o.selected = true;
        return o;
      })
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
      el("p", { class: "lead" }, "Speak directly into the composer. Models are stored in the shared cache so Abdoh and Codoh never download them twice."),
      el("div", { class: "row stack" },
        el("div", { class: "btn-row" },
          el("b", {}, "Speech-to-text model"),
          statusTag(vm.stt_ready, vm.stt_active_id ? `Ready (${vm.stt_active_id})` : "Ready", "Needs download", !vm.stt_ready)
        ),
        el("div", { class: "btn-row", style: "flex-wrap:nowrap" },
          sttSelect,
          el("button", { class: "btn small primary", type: "button", disabled: dl.state === "downloading", onclick: async () => {
            const r = await call("download_voice_model", "stt", sttSelect.value);
            if (!r || !r.ok) toast((r && r.error) || "Couldn't start download.", true);
            await refreshData();
            renderTab();
          } }, "Download")
        )
      ),
      dlBox,
      el("div", { class: "row stack" },
        el("label", { style: "font-weight:600;font-size:13px" }, "Microphone"),
        micSelect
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
      el("p", { class: "lead" }, `Standalone mobile PWA on port ${phone.port || settings.phone_port || 47821} (Tailscale HTTPS :${phone.https_port || settings.phone_https_port || 8443}). Separate from Abdoh's phone app.`),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Enable Codoh Phone App"),
          el("small", {}, phone.running ? `Listening on 127.0.0.1:${phone.port}` : "Start Codoh's local phone server.")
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
            : ts.installed ? (ts.signed_in ? `Ready to share on :${phone.https_port || 8443}` : "Sign in to Tailscale first.") : "Tailscale not detected on this computer.")
        ),
        statusTag(Boolean(ts.shared), "Shared", "Local only"),
        ts.shared
          ? el("button", { class: "btn small", type: "button", onclick: async () => {
              const r = await call("phone_tailscale_unshare");
              if (!r || !r.ok) toast((r && r.error) || "Couldn't stop Tailscale share.", true);
              await refreshData();
              renderTab();
            } }, "Stop sharing")
          : el("button", { class: "btn small primary", type: "button", disabled: !ts.installed || !ts.signed_in, onclick: async () => {
              const r = await call("phone_tailscale_share");
              if (!r || !r.ok) toast((r && r.error) || "Couldn't share via Tailscale.", true);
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
          await call("save_settings", { phone_terminal: on });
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

  /* ---------- Tab 4: Abdoh Link & General ---------- */

  function renderGeneralTab() {
    const d = state.data;
    const settings = d.settings || {};
    const link = d.link || {};
    const info = d.info || {};

    const linkLabel = link.connected
      ? `Connected to Abdoh${link.version ? ` v${link.version}` : ""}`
      : link.enabled ? "Running standalone" : "Bridge disabled";

    const linkCard = el("div", { class: "card" },
      el("h3", {}, "Abdoh Link", statusTag(Boolean(link.connected), linkLabel, linkLabel)),
      el("p", { class: "lead" }, "Optional authenticated localhost bridge so Abdoh can report on Codoh, share one speaker queue, and pause its wake word while you dictate."),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Enable Abdoh bridge"),
          el("small", {}, "Allow Codoh and Abdoh to coordinate over localhost when both are running.")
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

    const themeSelect = el("select", { class: "input", style: "width:auto;min-width:140px" },
      ...[["system", "System"], ["light", "Light"], ["dark", "Dark"]].map(([v, lbl]) => {
        const o = el("option", { value: v }, lbl);
        if ((settings.theme || "system") === v) o.selected = true;
        return o;
      })
    );
    themeSelect.addEventListener("change", async () => {
      await call("save_settings", { theme: themeSelect.value });
      if (window.CodohShell) window.CodohShell.applyTheme(themeSelect.value);
      await refreshData();
    });

    const upd = state.updateInfo;
    const generalCard = el("div", { class: "card" },
      el("h3", {}, "General"),
      el("div", { class: "row" },
        el("div", { class: "label" },
          el("b", {}, "Theme"),
          el("small", {}, "Follow Windows or pick Light / Dark.")
        ),
        themeSelect
      ),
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
          el("b", {}, `Codoh v${info.version || App.version || ""}`),
          el("small", {}, upd && upd.available
            ? `Update available: v${upd.version}`
            : upd && upd.checked ? "You're on the latest version." : `Data folder: ${info.app_dir || settings.app_dir || ""}`)
        ),
        el("div", { class: "btn-row" },
          upd && upd.available
            ? el("button", { class: "btn small primary", type: "button", onclick: async () => {
                const r = await call("install_update");
                if (r && r.error) toast(r.error, true);
                else toast("Downloading Codoh update…");
              } }, `Install v${upd.version}`)
            : null,
          el("button", { class: "btn small", type: "button", onclick: async () => {
            const r = await call("check_update", true);
            state.updateInfo = r ? { ...r, checked: true } : { available: false, checked: true };
            toast(r && r.available ? `Codoh v${r.version} is available.` : "Codoh is up to date.");
            renderTab();
          } }, "Check updates"),
          el("button", { class: "btn small", type: "button", onclick: () => call("restart_app") }, "Restart")
        )
      )
    );

    return el("div", {}, linkCard, generalCard);
  }

  function renderTabsBar() {
    if (!state.tabBar) return;
    state.tabBar.replaceChildren(
      ...TABS.map(([id, label]) =>
        el(
          "button",
          {
            class: `st-tab${state.tab === id ? " active" : ""}`,
            type: "button",
            onclick: () => {
              state.tab = id;
              renderTabsBar();
              renderTab();
            },
          },
          label
        )
      )
    );
  }

  function renderTab() {
    if (!state.content) return;
    let body;
    if (state.tab === "ai") body = renderAiTab();
    else if (state.tab === "voice") body = renderVoiceTab();
    else if (state.tab === "phone") body = renderPhoneTab();
    else body = renderGeneralTab();
    state.content.replaceChildren(body);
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
    state.content = el("div", {}, el("p", { class: "muted" }, "Loading settings…"));
    const wrap = el("div", {}, state.tabBar, el("div", { style: "padding-top:14px" }, state.content));
    renderTabsBar();
    state.dialog = openModal({
      title: "Codoh Settings",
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
      },
    });
    await refreshData();
    renderTab();
  }

  window.CodohSettings = {
    open,
    onDownload(dl) {
      if (state.data.voiceModels && dl) {
        state.data.voiceModels.download = dl;
        if (state.dialog && state.tab === "voice") renderTab();
      }
    },
    onUpdate(up) {
      if (up && up.state === "failed" && up.error) toast(up.error, true);
    },
  };
})();
