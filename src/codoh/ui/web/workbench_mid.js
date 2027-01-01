/* Codoh Medium-Priority Workbench UI:
   1. Isolated Worktree Fan-Out ("Race" multiple models & pick winner)
   2. Autonomous /goal Persistence Loops & Cross-Agent Delegation DAG
   3. Custom ACP/CLI Agent Registry (Copilot, Cursor, Gemini CLI, Grok, Pi, Kimi, Vibe)
   4. Multi-Repo Workspaces
   5. SSH Remote Hosts & Worktrees + Headless `codoh serve` info
   6. Masked Secrets Vault (/secret injection)
   7. Zero-Config Cloudflare Quick Tunnel & Mobile Preview Links */
"use strict";

(() => {
  if (typeof window === "undefined" || window.parent !== window) return;

  const apiCall = (name, ...args) => (typeof call === "function" ? call(name, ...args) : Promise.resolve(null));
  const curFolder = () => (window.Codoh && window.Codoh.folder ? window.Codoh.folder() : "");
  const curChat = () => (window.Codoh && window.Codoh.chatId ? window.Codoh.chatId() : "");

  /* ---------- 1. Isolated Worktree Fan-Out ("Race" Models) ---------- */
  async function openRaceModal() {
    const folder = curFolder();
    const res = await apiCall("codoh_race_list");
    const wrap = el("div", { class: "cx-wb-race cx-wb-form" });
    let dialog = null;

    const render = (races) => {
      const promptIn = el("textarea", { class: "cx-input-line cx-wb-area", rows: "3", placeholder: "Describe the feature or bugfix to race in isolated worktrees…" });
      const picks = [
        { account: "code", model: "claude-opus", label: "Claude Opus", on: true },
        { account: "chatgpt", model: "gpt-6.2", label: "Codex GPT-6.2", on: true },
        { account: "gemini", model: "gemini-neon", label: "Gemini Neon", on: false },
      ];
      const checks = picks.map((p) => {
        const box = el("input", { type: "checkbox", checked: p.on });
        box.addEventListener("change", () => { p.on = box.checked; });
        return el("label", { class: "cx-wb-check" }, box, el("span", {}, p.label));
      });
      const starter = el("div", { class: "cx-wb-card cx-wb-form" },
        el("b", {}, "Launch New Isolated Worktree Race"),
        promptIn,
        el("div", { class: "cx-wb-badges" }, ...checks),
        el("button", {
          class: "btn small primary", type: "button",
          onclick: async () => {
            const chosen = picks.filter((p) => p.on);
            const r = await apiCall("codoh_race_start", folder, promptIn.value, chosen);
            if (!r || !r.ok) { toast((r && r.error) || "Couldn't start race.", true); return; }
            toast(`Started ${chosen.length}-model race in isolated worktrees.`);
            const next = await apiCall("codoh_race_list");
            render((next && next.races) || []);
          },
        }, "Start Race in Worktrees")
      );

      const cards = (races || []).map((race) => el("div", { class: "cx-wb-card" },
        el("div", { class: "cx-wb-item-head" },
          el("b", {}, race.prompt.slice(0, 90)),
          el("span", { class: `cx-wb-badge ${race.state === "merged" ? "good" : "info"}` }, race.state)
        ),
        el("div", { class: "cx-wb-list", style: "margin-top:8px" }, (race.candidates || []).map((c) =>
          el("div", { class: "cx-wb-item" },
            el("div", { class: "cx-wb-item-main" },
              el("div", { class: "cx-wb-item-head" },
                el("b", {}, c.label),
                el("span", { class: "cx-wb-badge muted" }, c.branch),
                el("span", { class: `cx-wb-badge ${c.status === "winner" || c.status === "done" ? "good" : "warn"}` }, c.status),
                el("span", { class: "cx-wb-badge info" }, `${c.files_changed || 0} files (+${c.added || 0} -${c.removed || 0})`)
              ),
              c.summary ? el("p", { class: "muted", style: "font-size:12px;margin:2px 0 0" }, c.summary) : null
            ),
            race.state !== "merged"
              ? el("button", {
                class: "btn small primary", type: "button",
                onclick: async () => {
                  const picked = await apiCall("codoh_race_pick", race.id, c.id);
                  if (picked && picked.ok) {
                    toast(`Merged ${c.label}'s worktree and cleaned up losers.`);
                    const next = await apiCall("codoh_race_list");
                    render((next && next.races) || []);
                  }
                },
              }, "Pick Winner")
              : null
          )
        ))
      ));
      wrap.replaceChildren(starter, ...(cards.length ? cards : [el("p", { class: "muted" }, "No active races yet.")]));
    };

    render((res && res.races) || []);
    dialog = openModal({
      title: "Race Models (Isolated Worktree Fan-Out)",
      wide: true,
      body: wrap,
      actions: [el("button", { class: "btn primary", type: "button", onclick: () => dialog && dialog.close() }, "Done")],
    });
  }

  /* ---------- 2. Autonomous /goal Loops & Cross-Agent Delegation ---------- */
  async function openGoalModal() {
    const cid = curChat();
    const res = await apiCall("codoh_goal_status", cid);
    const wrap = el("div", { class: "cx-wb-goal cx-wb-form" });
    let dialog = null;

    const render = (data) => {
      const g = data && data.goal;
      const dels = (data && data.delegations) || [];
      const objIn = el("input", { class: "cx-input-line", placeholder: "Goal objective (e.g. Fix all failing auth tests)" });
      const verIn = el("input", { class: "cx-input-line mono", placeholder: "Verification command (optional, e.g. pytest -q)" });
      const maxIn = el("input", { class: "cx-input-line", type: "number", value: "6", min: "1", max: "20" });

      const goalCard = g && g.state === "active"
        ? el("div", { class: "cx-wb-card" },
          el("div", { class: "cx-wb-item-head" },
            el("b", {}, g.objective),
            el("span", { class: "cx-wb-badge good" }, `Turn ${g.turn}/${g.max_turns}`),
            g.verify ? el("code", { class: "cx-wb-code" }, g.verify) : null
          ),
          el("button", {
            class: "btn small", type: "button",
            onclick: async () => {
              await apiCall("codoh_goal_stop", cid);
              toast("Goal loop stopped.");
              render(await apiCall("codoh_goal_status", cid));
            },
          }, "Stop Goal Loop")
        )
        : el("div", { class: "cx-wb-card cx-wb-form" },
          el("b", {}, "Start Persistent /goal Loop"),
          objIn,
          el("div", { class: "cx-wb-grid" }, verIn, maxIn),
          el("button", {
            class: "btn small primary", type: "button",
            onclick: async () => {
              const r = await apiCall("codoh_goal_start", cid, objIn.value, Number(maxIn.value || 5), verIn.value);
              if (!r || !r.ok) { toast((r && r.error) || "Enter a goal objective.", true); return; }
              toast("Started persistent /goal loop.");
              render(await apiCall("codoh_goal_status", cid));
            },
          }, "Start /goal Loop")
        );

      const delCard = el("div", { class: "cx-wb-card" },
        el("b", {}, "Cross-Agent Delegation DAG"),
        el("div", { class: "cx-wb-list", style: "margin-top:8px" }, dels.length
          ? dels.map((d) => el("div", { class: "cx-wb-item" },
            el("div", { class: "cx-wb-item-main" },
              el("div", { class: "cx-wb-item-head" },
                el("span", { class: "cx-wb-badge info" }, d.target_model),
                el("b", {}, d.task),
                el("span", { class: `cx-wb-badge ${d.state === "done" ? "good" : "warn"}` }, d.state)
              ),
              d.depends_on && d.depends_on.length ? el("code", { class: "cx-wb-code" }, `depends on: ${d.depends_on.join(", ")}`) : null
            )
          ))
          : el("p", { class: "muted", style: "font-size:12px" }, "No delegated subtasks on this chat yet.")
        )
      );
      wrap.replaceChildren(goalCard, delCard);
    };

    render(res);
    dialog = openModal({
      title: "Autonomous /goal Loop & Delegation DAG",
      wide: true,
      body: wrap,
      actions: [el("button", { class: "btn primary", type: "button", onclick: () => dialog && dialog.close() }, "Done")],
    });
  }

  /* ---------- 3. Custom ACP/CLI Agent Registry ---------- */
  async function openCustomAgentsModal() {
    const res = await apiCall("codoh_custom_agents_list");
    const wrap = el("div", { class: "cx-wb-agents cx-wb-form" });
    let dialog = null;

    const render = (reg) => {
      const presets = (reg && reg.presets) || [];
      const agents = (reg && reg.agents) || [];
      const presetList = el("div", { class: "cx-wb-list" }, presets.map((p) =>
        el("div", { class: "cx-wb-item" },
          el("div", { class: "cx-wb-item-main" },
            el("div", { class: "cx-wb-item-head" },
              el("b", {}, p.name),
              el("span", { class: "cx-wb-badge muted" }, p.protocol.toUpperCase()),
              el("span", { class: `cx-wb-badge ${p.installed ? "good" : "warn"}` }, p.installed ? "Installed" : "Not in PATH"),
              p.enabled ? el("span", { class: "cx-wb-badge info" }, "Enabled") : null
            ),
            el("code", { class: "cx-wb-code" }, `${p.command} ${(p.args || []).join(" ")}`)
          ),
          p.enabled
            ? el("button", {
              class: "btn small", type: "button",
              onclick: async () => {
                const r = await apiCall("codoh_custom_agent_delete", p.id);
                if (r && r.ok) render(r.registry);
              },
            }, "Disable")
            : el("button", {
              class: "btn small primary", type: "button",
              onclick: async () => {
                const r = await apiCall("codoh_custom_agent_preset", p.id);
                if (r && r.ok) { toast(`Enabled ${p.name}.`); render(r.registry); }
              },
            }, "Enable")
        )
      ));

      const idIn = el("input", { class: "cx-input-line", placeholder: "id (e.g. my-agent)" });
      const cmdIn = el("input", { class: "cx-input-line mono", placeholder: "Executable (e.g. my-cli)" });
      const protoSel = el("select", { class: "cx-input-line" }, [el("option", { value: "acp" }, "ACP"), el("option", { value: "cli" }, "CLI")]);
      const argsIn = el("input", { class: "cx-input-line mono", placeholder: "Args (e.g. --acp or -p {prompt})" });
      const addForm = el("div", { class: "cx-wb-card cx-wb-form" },
        el("b", {}, `Register Custom ACP / CLI Agent (${agents.length} active)`),
        el("div", { class: "cx-wb-grid" }, idIn, protoSel),
        cmdIn, argsIn,
        el("button", {
          class: "btn small primary", type: "button",
          onclick: async () => {
            const r = await apiCall("codoh_custom_agent_save", { id: idIn.value, name: idIn.value, protocol: protoSel.value, command: cmdIn.value, args: argsIn.value });
            if (!r || !r.ok) { toast((r && r.error) || "Invalid agent.", true); return; }
            toast(`Saved custom agent ${idIn.value}.`);
            render(r.registry);
          },
        }, "Register Agent")
      );
      wrap.replaceChildren(presetList, addForm);
    };

    render(res);
    dialog = openModal({
      title: "Custom & Community ACP / CLI Agents",
      wide: true,
      body: wrap,
      actions: [el("button", { class: "btn primary", type: "button", onclick: () => dialog && dialog.close() }, "Done")],
    });
  }

  /* ---------- 4. Masked Secrets Vault (/secret) ---------- */
  async function openSecretsModal() {
    const res = await apiCall("codoh_secrets_list");
    const wrap = el("div", { class: "cx-wb-secrets cx-wb-form" });
    let dialog = null;

    const render = (items) => {
      const list = el("div", { class: "cx-wb-list" }, (items || []).length
        ? items.map((s) => el("div", { class: "cx-wb-item" },
          el("div", { class: "cx-wb-item-main" },
            el("div", { class: "cx-wb-item-head" },
              el("b", {}, s.name),
              el("code", { class: "cx-wb-code" }, `$${s.env_var}`),
              el("span", { class: "cx-wb-badge muted" }, `${"•".repeat(Math.min(10, Math.max(4, s.length || 8)))}`)
            )
          ),
          el("button", {
            class: "btn small primary", type: "button",
            onclick: () => {
              const token = `{{secret:${s.name}}}`;
              const prev = (window.Codoh && window.Codoh.typed && window.Codoh.typed()) || "";
              if (window.Codoh && window.Codoh.draft) window.Codoh.draft(prev ? `${prev} ${token}` : token);
              toast(`Inserted masked ${token} into message.`);
              if (dialog) dialog.close();
            },
          }, "Insert /secret"),
          el("button", {
            class: "btn small", type: "button",
            onclick: async () => {
              const r = await apiCall("codoh_secret_delete", s.name);
              if (r && r.ok) render(r.secrets);
            },
          }, "Remove")
        ))
        : el("p", { class: "muted" }, "No secrets stored yet. Values are AES-GCM encrypted locally and never appear in chat logs.")
      );

      const nameIn = el("input", { class: "cx-input-line", placeholder: "Name (e.g. STRIPE_TEST_KEY)" });
      const envIn = el("input", { class: "cx-input-line mono", placeholder: "Env var (optional, defaults to CODOH_SECRET_<NAME>)" });
      const valIn = el("input", { class: "cx-input-line mono", type: "password", placeholder: "Secret value (encrypted at rest)" });
      const form = el("div", { class: "cx-wb-card cx-wb-form" },
        el("b", {}, "Add Encrypted Secret"),
        el("div", { class: "cx-wb-grid" }, nameIn, envIn),
        valIn,
        el("button", {
          class: "btn small primary", type: "button",
          onclick: async () => {
            const r = await apiCall("codoh_secret_save", nameIn.value, valIn.value, envIn.value);
            if (!r || !r.ok) { toast((r && r.error) || "Couldn't save secret.", true); return; }
            toast(`Stored encrypted secret ${r.name}.`);
            render(r.secrets);
          },
        }, "Save Secret")
      );
      wrap.replaceChildren(list, form);
    };

    render((res && res.secrets) || []);
    dialog = openModal({
      title: "Masked Secrets Vault (/secret)",
      wide: true,
      body: wrap,
      actions: [el("button", { class: "btn primary", type: "button", onclick: () => dialog && dialog.close() }, "Done")],
    });
  }

  /* ---------- 5. Multi-Repo Workspaces, SSH Hosts & Quick Tunnel Modal ---------- */
  async function openRemoteWorkspacesModal() {
    const [wsRes, sshRes, tunRes] = await Promise.all([
      apiCall("codoh_workspaces_list"),
      apiCall("codoh_ssh_list"),
      apiCall("codoh_tunnel_status"),
    ]);
    const wrap = el("div", { class: "cx-wb-form" });
    let dialog = null;

    const workspaces = (wsRes && wsRes.workspaces) || [];
    const hosts = (sshRes && sshRes.hosts) || [];
    const tun = (tunRes && tunRes.tunnel) || {};
    const previews = (tunRes && tunRes.previews) || [];

    wrap.append(
      el("div", { class: "cx-wb-card" },
        el("div", { class: "cx-wb-item-head" }, el("b", {}, "Multi-Repo Workspaces"), el("span", { class: "cx-wb-badge info" }, `${workspaces.length} saved`)),
        workspaces.length
          ? el("ul", { class: "cx-wb-ul" }, workspaces.map((w) => el("li", {}, el("b", {}, w.name), ` (${(w.repos || []).map((r) => r.name).join(", ")})`)))
          : el("p", { class: "muted", style: "font-size:12px" }, "Group 2+ Git repositories for unified git status and coordinated worktrees.")
      ),
      el("div", { class: "cx-wb-card" },
        el("div", { class: "cx-wb-item-head" }, el("b", {}, "SSH Remote Hosts & Headless Server"), el("code", { class: "cx-wb-code" }, "python -m codoh serve")),
        hosts.length
          ? el("ul", { class: "cx-wb-ul" }, hosts.map((h) => el("li", {}, el("b", {}, h.name), " — ", el("code", {}, `${h.target}:${h.port}`))))
          : el("p", { class: "muted", style: "font-size:12px" }, "No SSH hosts saved yet.")
      ),
      el("div", { class: "cx-wb-card" },
        el("div", { class: "cx-wb-item-head" },
          el("b", {}, "Zero-Config Cloudflare Tunnel & Mobile Previews"),
          el("span", { class: `cx-wb-badge ${tun.running ? "good" : "muted"}` }, tun.running ? "Live" : "Off")
        ),
        tun.url ? el("code", { class: "cx-wb-code" }, tun.url) : el("p", { class: "muted", style: "font-size:12px" }, "Expose Codoh Phone PWA over HTTPS without Tailscale via cloudflared."),
        previews.length ? el("p", { class: "muted", style: "font-size:12px" }, `Active previews: ${previews.map((p) => p.url).join(", ")}`) : null,
        el("button", {
          class: "btn small primary", type: "button",
          onclick: async () => {
            const r = await apiCall(tun.running ? "codoh_tunnel_stop" : "codoh_tunnel_start");
            if (r && r.ok) { toast(tun.running ? "Tunnel stopped." : `Tunnel live: ${r.url || ""}`); if (dialog) dialog.close(); }
            else toast((r && r.error) || "Tunnel unavailable.", true);
          },
        }, tun.running ? "Stop Quick Tunnel" : "Start Quick Tunnel")
      )
    );

    dialog = openModal({
      title: "Workspaces, SSH & Quick Tunnel",
      wide: true,
      body: wrap,
      actions: [el("button", { class: "btn primary", type: "button", onclick: () => dialog && dialog.close() }, "Done")],
    });
  }

  /* ---------- Menu Hooks ---------- */
  function enhanceMenus() {
    const appMenu = document.querySelector('.cx-menu[data-menu="app"]:not([data-wb-mid])');
    if (appMenu) {
      appMenu.dataset.wbMid = "1";
      appMenu.append(
        el("button", { class: "cx-menu-item", type: "button", onclick: () => { window.Codoh && window.Codoh.closeList(); openRaceModal(); } }, "Race Models (Worktrees)…"),
        el("button", { class: "cx-menu-item", type: "button", onclick: () => { window.Codoh && window.Codoh.closeList(); openCustomAgentsModal(); } }, "Custom ACP / CLI Agents…"),
        el("button", { class: "cx-menu-item", type: "button", onclick: () => { window.Codoh && window.Codoh.closeList(); openSecretsModal(); } }, "Secrets Vault (/secret)…"),
        el("button", { class: "cx-menu-item", type: "button", onclick: () => { window.Codoh && window.Codoh.closeList(); openRemoteWorkspacesModal(); } }, "Workspaces, SSH & Tunnel…")
      );
    }
    const chatMenu = document.querySelector('.cx-menu[data-menu="chat"]:not([data-wb-mid])');
    if (chatMenu) {
      chatMenu.dataset.wbMid = "1";
      chatMenu.append(
        el("button", { class: "cx-menu-item", type: "button", onclick: () => { window.Codoh && window.Codoh.closeList(); openGoalModal(); } }, "Persistent /goal & Delegation…"),
        el("button", { class: "cx-menu-item", type: "button", onclick: () => { window.Codoh && window.Codoh.closeList(); openRaceModal(); } }, "Race Models (Worktrees)…")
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
        if (wb === "race") openRaceModal();
        else if (wb === "goal") openGoalModal();
        else if (wb === "agents") openCustomAgentsModal();
        else if (wb === "secrets") openSecretsModal();
        else if (wb === "remote") openRemoteWorkspacesModal();
      }, 600);
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();

  window.CodohWorkbenchMid = {
    openRaceModal,
    openGoalModal,
    openCustomAgentsModal,
    openSecretsModal,
    openRemoteWorkspacesModal,
  };
})();
