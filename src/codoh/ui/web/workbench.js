/* Codoh High-Priority Workbench features:
   1. PR / MR creation & CI checks in Changes pane
   2. Embedded Browser Design Mode (visual element picker via localhost proxy)
   3. Interactive PTY terminal & Chat <-> Raw Agent CLI toggle
   4. Inline Diff Review Annotator & Inline Code Editing in Preview
   5. MCP Manager UI & Codoh /mcp endpoint panel
   6. Issue Tracker browser (GitHub, Linear, Jira -> 1-click Worktree)
   7. Project Config (codoh.json / t3.json) & Worktree Setup Hooks */
"use strict";

(() => {
  if (typeof window === "undefined" || window.parent !== window) return;

  const state = {
    reviewCount: 0,
    designOn: false,
    pty: null,
    ptyPoll: null,
    prFolder: "",
    prData: null,
  };

  const apiCall = (name, ...args) => (typeof call === "function" ? call(name, ...args) : Promise.resolve(null));
  const curFolder = () => (window.Codoh && window.Codoh.folder ? window.Codoh.folder() : "");
  const curChat = () => (window.Codoh && window.Codoh.chatId ? window.Codoh.chatId() : "");

  /* ---------- Minimal ANSI SGR -> safe DOM spans (zero vendor bloat) ---------- */
  const ANSI_COLORS = {
    30: "#1e293b", 31: "#ef4444", 32: "#22c55e", 33: "#eab308",
    34: "#3b82f6", 35: "#a855f7", 36: "#06b6d4", 37: "#e2e8f0",
    90: "#64748b", 91: "#f87171", 92: "#4ade80", 93: "#facc15",
    94: "#60a5fa", 95: "#c084fc", 96: "#22d3ee", 97: "#ffffff",
  };

  function renderAnsi(text) {
    const frag = document.createDocumentFragment();
    const parts = String(text || "").split(/(\x1b\[[0-9;]*m)/g);
    let color = "", bold = false;
    for (const part of parts) {
      const m = part.match(/^\x1b\[([0-9;]*)m$/);
      if (m) {
        const codes = (m[1] || "0").split(";").map(Number);
        for (const c of codes) {
          if (c === 0) { color = ""; bold = false; }
          else if (c === 1) bold = true;
          else if (ANSI_COLORS[c]) color = ANSI_COLORS[c];
        }
        continue;
      }
      if (!part) continue;
      if (!color && !bold) frag.append(document.createTextNode(part));
      else {
        const span = document.createElement("span");
        if (color) span.style.color = color;
        if (bold) span.style.fontWeight = "600";
        span.textContent = part;
        frag.append(span);
      }
    }
    return frag;
  }

  /* ---------- 1. PR & CI Checks in Changes pane ---------- */
  async function openCreatePrModal() {
    const folder = curFolder();
    if (!folder) { toast("Open a project folder first.", true); return; }
    const draft = (await apiCall("codoh_pr_draft", folder, "")) || { ok: true, title: "", body: "", base: "main", branch: "" };
    const titleIn = el("input", { class: "cx-input-line", type: "text", value: draft.title || "", placeholder: "Pull request title" });
    const baseIn = el("input", { class: "cx-input-line", type: "text", value: draft.base || "main", placeholder: "main" });
    const bodyIn = el("textarea", { class: "cx-input-line mono cx-wb-area", rows: "10" }, draft.body || "");
    const draftChk = el("input", { type: "checkbox" });
    let dialog = null;
    const submit = async () => {
      const res = await apiCall("codoh_pr_create", folder, "", titleIn.value, bodyIn.value, baseIn.value, draftChk.checked);
      if (!res || !res.ok) { toast((res && res.error) || "Couldn't create PR.", true); return; }
      toast(res.url ? `PR created: ${res.url}` : "Pull request created.");
      if (dialog) dialog.close();
      state.prFolder = "";
      refreshPrBar();
    };
    dialog = openModal({
      title: `Create Pull Request${draft.branch ? ` (${draft.branch})` : ""}`,
      wide: true,
      body: el("div", { class: "cx-wb-form" },
        el("label", {}, el("span", {}, "Title"), titleIn),
        el("label", {}, el("span", {}, "Base branch"), baseIn),
        el("label", {}, el("span", {}, "Description"), bodyIn),
        el("label", { class: "cx-wb-check" }, draftChk, el("span", {}, "Open as draft PR"))
      ),
      actions: [
        el("button", { class: "btn", type: "button", onclick: () => dialog && dialog.close() }, "Cancel"),
        el("button", { class: "btn primary", type: "button", onclick: submit }, "Create Pull Request"),
      ],
    });
  }

  async function refreshPrBar() {
    const pane = $("#cx-pane-changes");
    const folder = curFolder();
    if (!pane || pane.hidden || !folder) return;
    if (state.prFolder === folder && pane.querySelector(".cx-wb-pr")) return;
    state.prFolder = folder;
    const res = await apiCall("codoh_pr_status", folder, "");
    if (!res || !res.ok) return;
    state.prData = res;
    const old = pane.querySelector(".cx-wb-pr");
    if (old) old.remove();
    const pr = res.pr;
    const sum = res.summary || { pass: 0, fail: 0, pending: 0 };
    const badges = [];
    if (pr) {
      badges.push(el("span", { class: `cx-wb-badge ${pr.draft ? "muted" : "good"}` }, `#${pr.number} ${pr.draft ? "Draft" : pr.state}`));
      if (sum.pass) badges.push(el("span", { class: "cx-wb-badge good" }, `${sum.pass} passed`));
      if (sum.pending) badges.push(el("span", { class: "cx-wb-badge warn" }, `${sum.pending} running`));
      if (sum.fail) badges.push(el("span", { class: "cx-wb-badge bad" }, `${sum.fail} failed`));
    } else {
      badges.push(el("span", { class: "cx-wb-badge muted" }, res.branch ? `Branch: ${res.branch}` : "No open PR"));
    }
    const checksList = pr && (res.checks || []).length
      ? el("div", { class: "cx-wb-checks" }, res.checks.slice(0, 6).map((c) =>
        el("span", { class: `cx-wb-check-pill ${c.state}`, title: c.detail }, `${c.state === "pass" ? "✓" : c.state === "fail" ? "✕" : "•"} ${c.name}`)))
      : null;
    const bar = el("div", { class: "cx-wb-pr" },
      el("div", { class: "cx-wb-pr-row" },
        el("div", { class: "cx-wb-pr-meta" },
          el("b", {}, pr ? pr.title : "Pull Request"),
          el("div", { class: "cx-wb-badges" }, ...badges)
        ),
        pr
          ? el("button", { class: "btn small", type: "button", onclick: () => pr.url && apiCall("open_link", pr.url) }, "Open PR")
          : el("button", { class: "btn small primary", type: "button", onclick: openCreatePrModal }, "Create PR")
      ),
      checksList
    );
    pane.prepend(bar);
  }

  /* ---------- 2. Inline Diff Review Annotator ---------- */
  async function refreshReviewBar() {
    const pane = $("#cx-pane-changes");
    const cid = curChat();
    if (!pane || !cid) return;
    const res = await apiCall("codoh_review_list", cid);
    const comments = (res && res.comments) || [];
    state.reviewCount = comments.length;
    const old = pane.querySelector(".cx-wb-review-bar");
    if (old) old.remove();
    if (!comments.length) return;
    const bar = el("div", { class: "cx-wb-review-bar" },
      el("span", {}, `${comments.length} pending review ${comments.length === 1 ? "comment" : "comments"}`),
      el("span", { class: "spacer" }),
      el("button", { class: "btn small", type: "button", onclick: () => openReviewListModal(comments) }, "View"),
      el("button", {
        class: "btn small primary", type: "button",
        onclick: async () => {
          const sent = await apiCall("codoh_review_submit", cid, true);
          if (sent && sent.ok) { toast(`Sent ${sent.count} review comments to agent.`); refreshReviewBar(); }
        },
      }, "Send to Agent")
    );
    const prBar = pane.querySelector(".cx-wb-pr");
    if (prBar) prBar.after(bar);
    else pane.prepend(bar);
  }

  function openReviewListModal(comments) {
    const cid = curChat();
    let dialog = null;
    const list = el("div", { class: "cx-wb-list" }, comments.map((c) =>
      el("div", { class: "cx-wb-item" },
        el("div", { class: "cx-wb-item-main" },
          el("b", {}, `${c.path}:${c.line}`),
          c.code ? el("code", { class: "cx-wb-code" }, c.code) : null,
          el("p", {}, c.comment)
        ),
        el("button", {
          class: "btn small", type: "button",
          onclick: async () => {
            await apiCall("codoh_review_delete", cid, c.id);
            if (dialog) dialog.close();
            refreshReviewBar();
          },
        }, "Remove")
      )
    ));
    dialog = openModal({
      title: `Pending Diff Review (${comments.length})`,
      wide: true,
      body: list,
      actions: [
        el("button", { class: "btn", type: "button", onclick: () => dialog && dialog.close() }, "Close"),
        el("button", {
          class: "btn primary", type: "button",
          onclick: async () => {
            const sent = await apiCall("codoh_review_submit", cid, true);
            if (sent && sent.ok) { toast(`Sent ${sent.count} review comments to agent.`); if (dialog) dialog.close(); refreshReviewBar(); }
          },
        }, "Send All to Agent"),
      ],
    });
  }

  function enhanceDiffLines() {
    const pane = $("#cx-pane-changes");
    if (!pane || pane.hidden) return;
    const lines = pane.querySelectorAll(".cx-diff .cx-dl:not(.hunk):not([data-wb-rev])");
    for (const row of lines) {
      row.dataset.wbRev = "1";
      const fileCard = row.closest("[data-path], .cx-chg-file, .cx-diff-wrap");
      const path = (fileCard && (fileCard.dataset.path || (fileCard.querySelector(".cx-chg-path, .cx-diff-path") || {}).textContent)) || "changed-file";
      const nums = row.querySelectorAll(".n");
      const lineNo = Number((nums[1] && nums[1].textContent) || (nums[0] && nums[0].textContent) || 1);
      const codeEl = row.lastElementChild;
      const btn = el("button", {
        class: "cx-wb-add-rev", type: "button", title: "Add diff review comment",
        onclick: (e) => {
          e.stopPropagation();
          openLineCommentModal(String(path).trim(), lineNo || 1, codeEl ? codeEl.textContent : "", row.classList.contains("del") ? "old" : "new");
        },
      }, "+");
      row.prepend(btn);
    }
  }

  function openLineCommentModal(path, line, code, side) {
    const cid = curChat();
    const area = el("textarea", { class: "cx-input-line cx-wb-area", rows: "4", placeholder: "Leave a review note for the agent on this line…" });
    let dialog = null;
    dialog = openModal({
      title: `Comment on ${path}:${line}`,
      body: el("div", { class: "cx-wb-form" },
        code ? el("pre", { class: "cx-wb-snippet" }, code) : null,
        area
      ),
      actions: [
        el("button", { class: "btn", type: "button", onclick: () => dialog && dialog.close() }, "Cancel"),
        el("button", {
          class: "btn primary", type: "button",
          onclick: async () => {
            const res = await apiCall("codoh_review_add", cid, path, line, area.value, side, code);
            if (!res || !res.ok) { toast((res && res.error) || "Enter a comment first.", true); return; }
            toast("Review comment added.");
            if (dialog) dialog.close();
            refreshReviewBar();
          },
        }, "Add Comment"),
      ],
    });
  }

  /* ---------- 3. Preview: Inline Code Editor & Embedded Browser Design Mode ---------- */
  function enhancePreviewPane() {
    const pane = $("#cx-pane-preview");
    if (!pane || pane.hidden) return;
    const webFrame = pane.querySelector("iframe.cx-pv-web");
    if (webFrame && !pane.querySelector(".cx-wb-design-bar")) {
      const origUrl = webFrame.getAttribute("src") || "";
      const toggleBtn = el("button", {
        class: "btn small", type: "button",
        onclick: async () => {
          state.designOn = !state.designOn;
          toggleBtn.classList.toggle("primary", state.designOn);
          toggleBtn.textContent = state.designOn ? "Design Mode: ON (Click element)" : "Design Mode";
          if (state.designOn) {
            const res = await apiCall("codoh_preview_proxy", origUrl);
            if (res && res.ok && res.url) {
              webFrame.src = res.url;
              toast("Design Mode active: click any UI element to capture it into chat.");
            } else {
              toast((res && res.error) || "Design Mode requires a localhost URL.", true);
              state.designOn = false;
              toggleBtn.classList.remove("primary");
              toggleBtn.textContent = "Design Mode";
            }
          } else {
            webFrame.src = origUrl;
          }
        },
      }, "Design Mode");
      const bar = el("div", { class: "cx-wb-design-bar" },
        el("span", { class: "cx-wb-hint" }, "Live Web Preview"),
        el("span", { class: "spacer" }),
        toggleBtn
      );
      webFrame.before(bar);
    }

    const codeBody = pane.querySelector(".cx-prev-body");
    if (codeBody && codeBody._path && !pane.querySelector(".cx-wb-edit-btn")) {
      const head = pane.querySelector(".cx-pv-bar, .cx-prev-head") || codeBody.parentElement;
      const editBtn = el("button", {
        class: "btn small cx-wb-edit-btn", type: "button",
        onclick: () => openInlineEditor(codeBody._path),
      }, "Edit File");
      if (head) head.prepend(editBtn);
    }
  }

  async function openInlineEditor(relPath) {
    const folder = curFolder();
    if (!folder || !relPath) return;
    const read = await apiCall("codoh_read_file", folder, relPath, 1, 2000);
    if (!read || !read.ok || read.binary) { toast("Couldn't open file for inline editing.", true); return; }
    const editor = el("textarea", { class: "cx-input-line mono cx-wb-editor", rows: "22", spellcheck: "false" }, (read.lines || []).join("\n"));
    let dialog = null;
    const save = async () => {
      const res = await apiCall("codoh_write_file", folder, relPath, editor.value);
      if (!res || !res.ok) { toast((res && res.error) || "Couldn't save file.", true); return; }
      toast(`Saved ${relPath} (${res.lines} lines).`);
      if (dialog) dialog.close();
    };
    editor.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); save(); }
    });
    dialog = openModal({
      title: `Edit ${relPath}`,
      wide: true,
      body: editor,
      actions: [
        el("span", { class: "muted", style: "font-size:12px" }, "Ctrl+S to save"),
        el("span", { class: "spacer" }),
        el("button", { class: "btn", type: "button", onclick: () => dialog && dialog.close() }, "Cancel"),
        el("button", { class: "btn primary", type: "button", onclick: save }, "Save File"),
      ],
    });
  }

  window.addEventListener("message", (e) => {
    if (!e.data || e.data.type !== "codoh-design-pick" || !e.data.element) return;
    const info = e.data.element;
    const styles = Object.entries(info.styles || {}).slice(0, 8).map(([k, v]) => `${k}: ${v}`).join(", ");
    const snippet = [
      `Design Mode element \`${info.selector || info.tag}\` on \`${info.url || "/"}\` (${(info.rect && info.rect.w) || 0}x${(info.rect && info.rect.h) || 0}):`,
      info.text ? `- Text: \`${info.text.slice(0, 140)}\`` : "",
      styles ? `- Styles: \`${styles}\`` : "",
      info.html ? `\`\`\`html\n${info.html.slice(0, 500)}\n\`\`\`` : "",
    ].filter(Boolean).join("\n");
    const existing = (window.Codoh && window.Codoh.typed && window.Codoh.typed()) || "";
    const next = existing ? `${existing}\n\n${snippet}\n` : `${snippet}\n`;
    if (window.Codoh && window.Codoh.draft) window.Codoh.draft(next);
    toast(`Picked ${info.selector || info.tag} → added to message.`);
  });

  /* ---------- 4. Interactive PTY Terminal & Raw CLI Toggle ---------- */
  async function openPtyModal(rawCli = false) {
    const cid = curChat();
    if (!cid) { toast("Open a chat first.", true); return; }
    const started = rawCli
      ? await apiCall("codoh_pty_agent_cli", cid, 100, 26)
      : await apiCall("codoh_pty_new", cid, "Interactive PTY", 100, 26);
    if (!started || !started.ok) { toast((started && started.error) || "Couldn't start PTY.", true); return; }
    const tid = started.id;
    let seq = 0;
    const screen = el("pre", { class: "cx-wb-pty-screen" });
    const appendChunks = (chunks) => {
      for (const ch of chunks || []) {
        screen.append(renderAnsi(ch.ansi || ch.text || ""));
        seq = Math.max(seq, ch.n || 0);
      }
      screen.scrollTop = screen.scrollHeight;
    };
    appendChunks(started.chunks);

    const input = el("input", { class: "cx-input-line mono", type: "text", placeholder: "Type command or input and press Enter…" });
    const sendLine = async () => {
      const val = input.value;
      input.value = "";
      await apiCall("codoh_pty_input", cid, tid, val + "\r");
    };
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); sendLine(); } });

    const poll = setInterval(async () => {
      const snap = await apiCall("codoh_pty_poll", cid, tid, seq);
      if (snap && snap.ok && snap.chunks && snap.chunks.length) appendChunks(snap.chunks);
    }, 350);

    const title = rawCli && started.cli ? `Raw Agent CLI — ${started.cli.label} (${started.backend || "pty"})` : `Interactive PTY Terminal (${started.backend || "pty"})`;
    let dialog = null;
    dialog = openModal({
      title,
      wide: true,
      body: el("div", { class: "cx-wb-pty" },
        el("div", { class: "cx-wb-pty-bar" },
          el("span", { class: "cx-wb-badge good" }, started.backend || "pty"),
          started.cli && started.cli.command ? el("code", { class: "cx-wb-code" }, started.cli.command) : null,
          el("span", { class: "spacer" }),
          el("button", { class: "btn small", type: "button", onclick: () => apiCall("codoh_pty_input", cid, tid, "\x03") }, "Ctrl+C"),
          el("button", { class: "btn small", type: "button", onclick: () => { screen.textContent = ""; } }, "Clear")
        ),
        screen,
        el("div", { class: "cx-wb-pty-input" },
          input,
          el("button", { class: "btn small primary", type: "button", onclick: sendLine }, "Send")
        )
      ),
      actions: [
        el("button", { class: "btn", type: "button", onclick: () => dialog && dialog.close() }, "Close Terminal"),
      ],
      onClose: () => { clearInterval(poll); apiCall("codoh_pty_close", cid, tid); },
    });
  }

  function enhanceTerminalHeader() {
    const term = $("#cx-term");
    if (!term || term.querySelector(".cx-wb-term-btns")) return;
    const head = term.querySelector(".cx-term-head, .cx-term-bar");
    if (!head) return;
    const group = el("span", { class: "cx-wb-term-btns" },
      el("button", { class: "btn small", type: "button", title: "Open full interactive PTY shell", onclick: () => openPtyModal(false) }, "PTY"),
      el("button", { class: "btn small", type: "button", title: "Open this chat's agent in raw CLI terminal", onclick: () => openPtyModal(true) }, "Raw CLI")
    );
    head.append(group);
  }

  /* ---------- 5. MCP Manager & Codoh /mcp Server Modal ---------- */
  async function openMcpModal() {
    const folder = curFolder();
    const [listed, ep] = await Promise.all([apiCall("codoh_mcp_list", folder), apiCall("codoh_mcp_endpoint")]);
    const wrap = el("div", { class: "cx-wb-mcp" });
    let dialog = null;

    const render = (data) => {
      const servers = (data && data.servers) || [];
      const epBox = el("div", { class: "cx-wb-card" },
        el("b", {}, "Codoh MCP Server Endpoint"),
        el("p", { class: "muted", style: "margin:4px 0 8px;font-size:12px" }, "Let external agents (Claude Desktop, Cursor, CLIs) inspect and drive Codoh chats."),
        el("div", { class: "cx-wb-kv" },
          el("span", {}, "HTTP JSON-RPC:"), el("code", {}, (ep && ep.http_url) || "http://127.0.0.1:<ipc-port>/mcp"),
          el("span", {}, "Stdio command:"), el("code", {}, (ep && ep.stdio_command) || "python -m codoh mcp-stdio")
        )
      );

      const list = el("div", { class: "cx-wb-list" }, servers.length
        ? servers.map((s) => el("div", { class: "cx-wb-item" },
          el("div", { class: "cx-wb-item-main" },
            el("div", { class: "cx-wb-item-head" },
              el("b", {}, s.name),
              el("span", { class: "cx-wb-badge muted" }, s.scope),
              el("span", { class: `cx-wb-badge ${s.enabled ? "good" : "warn"}` }, s.enabled ? "On" : "Off")
            ),
            el("code", { class: "cx-wb-code" }, s.transport === "http" ? s.url : [s.command, ...(s.args || [])].join(" "))
          ),
          el("button", {
            class: "btn small", type: "button",
            onclick: async () => {
              const r = await apiCall("codoh_mcp_toggle", folder, s.name, !s.enabled, s.scope);
              if (r && r.ok) render(r.servers);
            },
          }, s.enabled ? "Disable" : "Enable"),
          el("button", {
            class: "btn small", type: "button",
            onclick: async () => {
              const r = await apiCall("codoh_mcp_delete", folder, s.name, s.scope);
              if (r && r.ok) render(r.servers);
            },
          }, "Remove")
        ))
        : el("p", { class: "muted" }, "No MCP servers configured yet. Add one below.")
      );

      const nameIn = el("input", { class: "cx-input-line", placeholder: "Name (e.g. github, postgres)" });
      const cmdIn = el("input", { class: "cx-input-line mono", placeholder: "Command (e.g. npx) or leave blank for HTTP URL" });
      const argsIn = el("input", { class: "cx-input-line mono", placeholder: "Args (e.g. -y @modelcontextprotocol/server-github)" });
      const urlIn = el("input", { class: "cx-input-line mono", placeholder: "HTTP URL (optional, for remote MCP)" });
      const scopeSel = el("select", { class: "cx-input-line" },
        ["project", "claude", "codex", "opencode", "antigravity"].map((sc) => el("option", { value: sc }, sc))
      );
      const addForm = el("div", { class: "cx-wb-card cx-wb-form" },
        el("b", {}, "Add MCP Server"),
        el("div", { class: "cx-wb-grid" }, nameIn, scopeSel),
        cmdIn, argsIn, urlIn,
        el("button", {
          class: "btn small primary", type: "button",
          onclick: async () => {
            const r = await apiCall("codoh_mcp_save", folder, {
              name: nameIn.value, scope: scopeSel.value, command: cmdIn.value, args: argsIn.value, url: urlIn.value, enabled: true,
            });
            if (!r || !r.ok) { toast((r && r.error) || "Couldn't save MCP server.", true); return; }
            toast(`Saved MCP server ${r.server}.`);
            render(r.servers);
          },
        }, "Add Server")
      );
      wrap.replaceChildren(epBox, list, addForm);
    };

    render(listed);
    dialog = openModal({
      title: "MCP Servers & Codoh Endpoint",
      wide: true,
      body: wrap,
      actions: [el("button", { class: "btn primary", type: "button", onclick: () => dialog && dialog.close() }, "Done")],
    });
  }

  /* ---------- 6. Issue Tracker Browser (GitHub / Linear / Jira -> Worktree) ---------- */
  async function openIssuesModal() {
    const folder = curFolder();
    if (!folder) { toast("Open a project folder first.", true); return; }
    let provider = "github";
    const queryIn = el("input", { class: "cx-input-line", type: "search", placeholder: "Filter issues…" });
    const listWrap = el("div", { class: "cx-wb-list" }, el("p", { class: "muted" }, "Loading issues…"));
    const copyChk = el("input", { type: "checkbox", checked: true });
    let dialog = null;

    const load = async () => {
      listWrap.replaceChildren(el("p", { class: "muted" }, `Loading ${provider} issues…`));
      const res = await apiCall("codoh_issues_list", folder, provider, queryIn.value);
      if (!res || !res.ok) {
        listWrap.replaceChildren(el("p", { class: "muted" }, (res && res.error) || `Couldn't load ${provider} issues.`));
        return;
      }
      const rows = res.issues || [];
      if (!rows.length) { listWrap.replaceChildren(el("p", { class: "muted" }, "No open issues found.")); return; }
      listWrap.replaceChildren(...rows.map((iss) => el("div", { class: "cx-wb-item" },
        el("div", { class: "cx-wb-item-main" },
          el("div", { class: "cx-wb-item-head" },
            el("span", { class: "cx-wb-badge muted" }, iss.id),
            el("b", {}, iss.title),
            ...(iss.labels || []).slice(0, 3).map((lb) => el("span", { class: "cx-wb-badge info" }, lb))
          ),
          iss.body ? el("p", { class: "muted", style: "font-size:12px;margin:4px 0 0" }, iss.body.slice(0, 140)) : null
        ),
        el("button", {
          class: "btn small primary", type: "button",
          onclick: async () => {
            const started = await apiCall("codoh_issue_start", folder, iss, copyChk.checked);
            if (!started || !started.ok) { toast((started && started.error) || "Couldn't start issue.", true); return; }
            toast(`Started ${iss.id} in ${copyChk.checked ? "isolated worktree" : "project folder"}.`);
            if (dialog) dialog.close();
            if (window.Codoh && started.chat_id) window.Codoh.show(started.chat_id);
          },
        }, "Start in Worktree")
      )));
    };

    const tabs = el("div", { class: "cx-wb-tabs" }, ["github", "linear", "jira"].map((p) => {
      const btn = el("button", {
        class: p === provider ? "btn small primary" : "btn small", type: "button",
        onclick: () => {
          provider = p;
          for (const b of tabs.children) b.classList.toggle("primary", b.dataset.p === p);
          load();
        },
        "data-p": p,
      }, p[0].toUpperCase() + p.slice(1));
      return btn;
    }));
    queryIn.addEventListener("keydown", (e) => { if (e.key === "Enter") load(); });

    dialog = openModal({
      title: "Issues → Worktree",
      wide: true,
      body: el("div", { class: "cx-wb-form" },
        el("div", { class: "cx-wb-row" }, tabs, el("span", { class: "spacer" }), el("label", { class: "cx-wb-check" }, copyChk, el("span", {}, "Isolated worktree"))),
        el("div", { class: "cx-wb-row" }, queryIn, el("button", { class: "btn small", type: "button", onclick: load }, "Search")),
        listWrap
      ),
      actions: [el("button", { class: "btn", type: "button", onclick: () => dialog && dialog.close() }, "Close")],
    });
    load();
  }

  /* ---------- 7. Project Config (codoh.json / Worktree Hooks) Modal ---------- */
  async function openProjectConfigModal() {
    const folder = curFolder();
    if (!folder) { toast("Open a project folder first.", true); return; }
    const cfg = await apiCall("codoh_project_config", folder);
    let dialog = null;
    const body = el("div", { class: "cx-wb-form" });
    const render = (data) => {
      if (!data || !data.found) {
        body.replaceChildren(
          el("p", { class: "muted" }, "No codoh.json (or t3.json) found in this repo yet. Create one to share worktree setup hooks (e.g. pnpm install), team Run buttons, and PR conventions."),
          el("button", {
            class: "btn primary", type: "button",
            onclick: async () => {
              const created = await apiCall("codoh_project_config_init", folder);
              if (created && created.ok) { toast("Created codoh.json."); render(created.config); }
            },
          }, "Create codoh.json")
        );
        return;
      }
      body.replaceChildren(
        el("div", { class: "cx-wb-card" },
          el("div", { class: "cx-wb-item-head" }, el("b", {}, data.source), el("span", { class: "cx-wb-badge good" }, "Active")),
          el("p", { class: "muted", style: "font-size:12px" }, "Runs automatically whenever a chat creates an isolated worktree copy."),
          el("b", {}, "Worktree Setup Hooks"),
          (data.setup || []).length
            ? el("ul", { class: "cx-wb-ul" }, data.setup.map((c) => el("li", {}, el("code", {}, c))))
            : el("p", { class: "muted", style: "font-size:12px" }, "None configured."),
          el("b", {}, "Shared Run Scripts"),
          (data.runs || []).length
            ? el("ul", { class: "cx-wb-ul" }, data.runs.map((r) => el("li", {}, el("b", {}, r.name), " — ", el("code", {}, r.command))))
            : el("p", { class: "muted", style: "font-size:12px" }, "None configured."),
          el("b", {}, "Copy Ignored Files"),
          el("p", { class: "muted", style: "font-size:12px" }, (data.copy_files || []).join(", ") || "None")
        ),
        el("button", {
          class: "btn small", type: "button",
          onclick: () => { if (dialog) dialog.close(); openInlineEditor(data.source); },
        }, `Edit ${data.source}`)
      );
    };
    render(cfg);
    dialog = openModal({
      title: "Project Config & Worktree Hooks",
      wide: true,
      body,
      actions: [el("button", { class: "btn primary", type: "button", onclick: () => dialog && dialog.close() }, "Done")],
    });
  }

  /* ---------- Menu Injection (non-invasive: zero changes to #cx-bar width) ---------- */
  function enhanceMenus() {
    const appMenu = document.querySelector('.cx-menu[data-menu="app"]:not([data-wb-menu])');
    if (appMenu) {
      appMenu.dataset.wbMenu = "1";
      appMenu.append(
        el("div", { class: "cx-menu-sep" }),
        el("button", { class: "cx-menu-item", type: "button", onclick: () => { window.Codoh && window.Codoh.closeList(); openIssuesModal(); } }, "Issues → Worktree…"),
        el("button", { class: "cx-menu-item", type: "button", onclick: () => { window.Codoh && window.Codoh.closeList(); openMcpModal(); } }, "MCP Servers & Endpoint…"),
        el("button", { class: "cx-menu-item", type: "button", onclick: () => { window.Codoh && window.Codoh.closeList(); openProjectConfigModal(); } }, "Project Config (codoh.json)…")
      );
    }
    const chatMenu = document.querySelector('.cx-menu[data-menu="chat"]:not([data-wb-menu])');
    if (chatMenu) {
      chatMenu.dataset.wbMenu = "1";
      chatMenu.append(
        el("div", { class: "cx-menu-sep" }),
        el("button", { class: "cx-menu-item", type: "button", onclick: () => { window.Codoh && window.Codoh.closeList(); openCreatePrModal(); } }, "Create Pull Request…"),
        el("button", { class: "cx-menu-item", type: "button", onclick: () => { window.Codoh && window.Codoh.closeList(); openPtyModal(true); } }, "Open Raw Agent CLI (PTY)"),
        el("button", { class: "cx-menu-item", type: "button", onclick: () => { window.Codoh && window.Codoh.closeList(); openIssuesModal(); } }, "Issues → Worktree…")
      );
    }
  }

  /* ---------- Lightweight Observer ---------- */
  let tick = 0;
  function scan() {
    tick = 0;
    enhanceMenus();
    enhanceTerminalHeader();
    enhancePreviewPane();
    enhanceDiffLines();
    refreshPrBar();
    refreshReviewBar();
  }

  const mo = new MutationObserver(() => {
    if (!tick) tick = setTimeout(scan, 120);
  });

  function boot() {
    const root = document.getElementById("codoh") || document.body;
    mo.observe(root, { childList: true, subtree: true, attributes: true, attributeFilter: ["hidden"] });
    scan();
    // Demo/screenshot deep-link triggers (?wb=issues|mcp|pr|pty|config)
    const wb = new URLSearchParams(location.search).get("wb");
    if (wb) {
      setTimeout(() => {
        if (wb === "issues") openIssuesModal();
        else if (wb === "mcp") openMcpModal();
        else if (wb === "pr") openCreatePrModal();
        else if (wb === "pty") openPtyModal(true);
        else if (wb === "config") openProjectConfigModal();
      }, 600);
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();

  window.CodohWorkbench = {
    openCreatePrModal,
    openIssuesModal,
    openMcpModal,
    openPtyModal,
    openProjectConfigModal,
    openInlineEditor,
    renderAnsi,
  };
})();
