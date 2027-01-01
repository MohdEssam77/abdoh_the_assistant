/* Codoh Low / Team-Priority Workbench UI:
   1. Chat Bot Integrations (Slack / Discord / Telegram) & Signed External Webhook Triggers
   2. Git Attribution (strip Co-Authored-By, Conventional Commits) & Enterprise Managed Policy */
"use strict";

(() => {
  if (typeof window === "undefined" || window.parent !== window) return;

  const apiCall = (name, ...args) => (typeof call === "function" ? call(name, ...args) : Promise.resolve(null));

  /* ---------- 1. Team Chat Bots & Webhook Triggers ---------- */
  async function openBotsModal() {
    const res = (await apiCall("codoh_bots_get")) || {};
    const wrap = el("div", { class: "cx-wb-bots cx-wb-form" });
    let dialog = null;

    const render = (cfg) => {
      const slackIn = el("input", { class: "cx-input-line mono", type: "password", placeholder: cfg.slack_configured ? `Configured (${cfg.slack_masked})` : "https://hooks.slack.com/services/…" });
      const discordIn = el("input", { class: "cx-input-line mono", type: "password", placeholder: cfg.discord_configured ? `Configured (${cfg.discord_masked})` : "https://discord.com/api/webhooks/…" });
      const tgTokIn = el("input", { class: "cx-input-line mono", type: "password", placeholder: cfg.telegram_configured ? "Bot token saved" : "Telegram Bot Token" });
      const tgChatIn = el("input", { class: "cx-input-line mono", value: cfg.telegram_chat_id || "", placeholder: "Telegram Chat ID" });
      const hookChk = el("input", { type: "checkbox", checked: Boolean(cfg.webhook_enabled) });

      wrap.replaceChildren(
        el("div", { class: "cx-wb-card cx-wb-form" },
          el("div", { class: "cx-wb-item-head" },
            el("b", {}, "Outbound Team Notifications"),
            el("span", { class: `cx-wb-badge ${cfg.slack_configured ? "good" : "muted"}` }, `Slack: ${cfg.slack_configured ? "On" : "Off"}`),
            el("span", { class: `cx-wb-badge ${cfg.discord_configured ? "good" : "muted"}` }, `Discord: ${cfg.discord_configured ? "On" : "Off"}`),
            el("span", { class: `cx-wb-badge ${cfg.telegram_configured ? "good" : "muted"}` }, `Telegram: ${cfg.telegram_configured ? "On" : "Off"}`)
          ),
          el("label", {}, el("span", {}, "Slack Incoming Webhook"), slackIn),
          el("label", {}, el("span", {}, "Discord Webhook URL"), discordIn),
          el("div", { class: "cx-wb-grid" }, tgTokIn, tgChatIn)
        ),
        el("div", { class: "cx-wb-card cx-wb-form" },
          el("div", { class: "cx-wb-item-head" },
            el("b", {}, "Inbound Signed Webhook Trigger"),
            el("span", { class: `cx-wb-badge ${cfg.webhook_enabled ? "good" : "muted"}` }, cfg.webhook_enabled ? "Enabled" : "Off")
          ),
          el("code", { class: "cx-wb-code" }, "POST /hooks/trigger  (Header: X-Codoh-Signature: sha256=…)"),
          el("label", { class: "cx-wb-check" }, hookChk, el("span", {}, "Allow HMAC-SHA256 signed external triggers to start Codoh chats"))
        ),
        el("div", { class: "cx-wb-row" },
          el("button", {
            class: "btn small primary", type: "button",
            onclick: async () => {
              const patch = { webhook_enabled: hookChk.checked };
              if (slackIn.value.trim()) patch.slack_webhook = slackIn.value.trim();
              if (discordIn.value.trim()) patch.discord_webhook = discordIn.value.trim();
              if (tgTokIn.value.trim()) patch.telegram_bot_token = tgTokIn.value.trim();
              if (tgChatIn.value.trim()) patch.telegram_chat_id = tgChatIn.value.trim();
              const saved = await apiCall("codoh_bots_save", patch);
              if (saved && saved.ok) { toast("Saved bot & webhook settings."); render(saved); }
            },
          }, "Save Settings"),
          el("button", {
            class: "btn small", type: "button",
            onclick: async () => {
              const r = await apiCall("codoh_bots_test", "all");
              if (r && r.ok) toast("Test notification sent.");
              else toast((r && r.error) || "Configure at least one channel first.", true);
            },
          }, "Send Test Notification")
        )
      );
    };

    render(res);
    dialog = openModal({
      title: "Team Chat Bots & External Webhooks",
      wide: true,
      body: wrap,
      actions: [el("button", { class: "btn primary", type: "button", onclick: () => dialog && dialog.close() }, "Done")],
    });
  }

  /* ---------- 2. Git Attribution & Enterprise Managed Policy ---------- */
  async function openPolicyModal() {
    const res = (await apiCall("codoh_policy_status")) || {};
    const wrap = el("div", { class: "cx-wb-policy cx-wb-form" });
    let dialog = null;

    const render = (data) => {
      const pol = (data && data.policy) || {};
      const conv = (data && data.conventions) || {};
      const stripChk = el("input", { type: "checkbox", checked: Boolean(conv.strip_co_author), disabled: Boolean(pol.force_strip_co_author) });
      const styleSel = el("select", { class: "cx-input-line", disabled: Boolean(pol.commit_convention) }, [
        el("option", { value: "none", selected: (conv.commit_convention || "none") === "none" }, "Free-form commit messages"),
        el("option", { value: "conventional", selected: conv.commit_convention === "conventional" }, "Conventional Commits (feat:, fix:, chore:…)"),
      ]);

      const locks = [
        ["disallow_full_access", "Full access mode blocked"],
        ["disallow_cloud", "Cloud execution blocked"],
        ["disallow_phone_terminal", "Remote phone terminal blocked"],
        ["disallow_mods", "Custom UI mods blocked"],
        ["force_strip_co_author", "Co-Authored-By stripping enforced"],
      ];

      wrap.replaceChildren(
        el("div", { class: "cx-wb-card cx-wb-form" },
          el("div", { class: "cx-wb-item-head" },
            el("b", {}, "Git Attribution & Commit Conventions"),
            pol.force_strip_co_author ? el("span", { class: "cx-wb-badge warn" }, "Policy Locked") : null
          ),
          el("label", { class: "cx-wb-check" }, stripChk, el("span", {}, "Automatically strip Co-Authored-By trailers on commits & PRs")),
          el("label", {}, el("span", {}, "Commit message convention"), styleSel),
          el("button", {
            class: "btn small primary", type: "button",
            onclick: async () => {
              const r = await apiCall("codoh_git_conventions_save", { strip_co_author: stripChk.checked, commit_convention: styleSel.value });
              if (r && r.ok) { toast("Saved Git attribution conventions."); render(await apiCall("codoh_policy_status")); }
            },
          }, "Save Git Conventions")
        ),
        el("div", { class: "cx-wb-card" },
          el("div", { class: "cx-wb-item-head" },
            el("b", {}, pol.organization ? `Organization Policy — ${pol.organization}` : "Enterprise Managed Policy"),
            el("span", { class: `cx-wb-badge ${pol.managed ? "info" : "muted"}` }, pol.managed ? "Managed" : "Unmanaged")
          ),
          el("p", { class: "muted", style: "font-size:12px;margin:4px 0 8px" }, "Loaded read-only from policy.json (%PROGRAMDATA%/Codoh/policy.json) and Windows Registry (HKLM/HKCU\\Software\\Policies\\Codoh)."),
          el("div", { class: "cx-wb-list" }, locks.map(([key, label]) =>
            el("div", { class: "cx-wb-item" },
              el("div", { class: "cx-wb-item-main" }, el("b", {}, label)),
              el("span", { class: `cx-wb-badge ${pol[key] ? "warn" : "good"}` }, pol[key] ? "Locked by Policy" : "Allowed")
            )
          ))
        )
      );
    };

    render(res);
    dialog = openModal({
      title: "Git Attribution & Enterprise Policy",
      wide: true,
      body: wrap,
      actions: [el("button", { class: "btn primary", type: "button", onclick: () => dialog && dialog.close() }, "Done")],
    });
  }

  /* ---------- Menu Hooks ---------- */
  function enhanceMenus() {
    const appMenu = document.querySelector('.cx-menu[data-menu="app"]:not([data-wb-low])');
    if (appMenu) {
      appMenu.dataset.wbLow = "1";
      appMenu.append(
        el("button", { class: "cx-menu-item", type: "button", onclick: () => { window.Codoh && window.Codoh.closeList(); openBotsModal(); } }, "Team Bots & Webhooks…"),
        el("button", { class: "cx-menu-item", type: "button", onclick: () => { window.Codoh && window.Codoh.closeList(); openPolicyModal(); } }, "Git Attribution & Policy…")
      );
    }
  }

  let tick = 0;
  const mo = new MutationObserver(() => { if (!tick) tick = setTimeout(() => { tick = 0; enhanceMenus(); }, 120); });

  function boot() {
    mo.observe(document.getElementById("codoh") || document.body, { childList: true, subtree: true });
    enhanceMenus();
    const wb = new URLSearchParams(location.search).get("wb");
    if (wb) {
      setTimeout(() => {
        if (wb === "bots") openBotsModal();
        else if (wb === "policy") openPolicyModal();
      }, 600);
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();

  window.CodohWorkbenchLow = { openBotsModal, openPolicyModal };
})();
