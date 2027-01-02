/* Codoh's tools for a team, in the menu under Tools (workbench.js): news in Slack, Discord or
   Telegram, programs that start chats, how commits are written, and the rules of this computer. */
"use strict";

(() => {
  const W = window.CodohWorkbench;
  const { btn, field, line, check, note, badge, once, fail, ico } = W.kit;
  const logo = (key) => el("span", { class: `cx-chat-logo logo-${key}`, "aria-hidden": "true", html: window.Logos.svg(key) });
  const copy = async (text) => { try { await navigator.clipboard.writeText(text); toast("Copied."); } catch (e) { toast("Couldn't copy.", true); } };

  /* ---------- a team's chat ---------- */

  const PLACES = [
    ["slack", "Slack", "Its address", "https://hooks.slack.com/services/…", "In Slack: make an app with an incoming webhook for the channel, and copy its address."],
    ["discord", "Discord", "Its address", "https://discord.com/api/webhooks/…", "In Discord: the channel's settings, Integrations, Webhooks, New webhook, Copy URL."],
  ];
  const script = (address) => `KEY='the key from Codoh'\nBODY='{"project": "my-app", "prompt": "The build failed: find out why."}'\nNOW=$(date +%s)\nSIGN=$(printf '%s.%s' "$NOW" "$BODY" | openssl dgst -sha256 -hmac "$KEY" | sed 's/^.* //')\ncurl "${address || "https://…/hooks/trigger"}" \\\n  -H "X-Codoh-Timestamp: $NOW" -H "X-Codoh-Signature: sha256=$SIGN" \\\n  --data-raw "$BODY"`;

  async function team() {
    const body = el("div", { class: "cx-wb-stack" }, note("Looking…"));
    openModal({ title: "Team chat and webhooks", wide: true, body });
    const save = (e, patch) => once(e, async () => { const res = await call("bots_save", patch); if (!res || !res.ok) { fail(res, "Couldn't keep it."); return false; } draw(res); return true; });
    const box = (label, name, now) => { const c = check(label, now[name]); c.box.onchange = async (e) => { const on = c.box.checked; if (!await save(e, { [name]: on })) c.box.checked = !on; }; return c.node; };
    const out = (name, patch) => btn("Take out", async (e) => { const at = { currentTarget: e.currentTarget }; if (await confirmBox(`Send nothing to ${name} any more? Codoh forgets its address.`, "Take out")) save(at, patch); });
    const row = (key, name, on, how) => el("div", { class: "cx-wb-item" }, logo(key), el("div", { class: "cx-wb-main" }, el("div", { class: "cx-wb-badges" }, el("b", {}, name), on ? badge("On", "good") : null), on ? null : how), on || null);
    const draw = (now) => {
      const any = now.slack || now.discord || (now.telegram && now.telegram_chat);
      const places = PLACES.map(([key, name, label, example, help]) => {
        const input = line({ type: "password", autocomplete: "new-password", class: "cx-input-line mono", placeholder: example });
        return row(key, name, now[key] ? out(name, { [key]: "" }) : null, el("details", {}, el("summary", {}, "Add"), field(label, input, help), btn("Keep", (e) => save(e, { [key]: input.value }), "primary")));
      });
      const token = line({ type: "password", autocomplete: "new-password", class: "cx-input-line mono", placeholder: now.telegram ? "Kept" : "123456:ABC…" }), chat = line({ class: "cx-input-line mono", value: now.telegram_chat, placeholder: "-1001234567890" });
      const find = (e) => once(e, async () => { const res = await call("bots_find_telegram", token.value); if (!res || !res.ok) { fail(res, "Couldn't look."); return; } chat.value = res.chat; toast(res.name ? `Found ${res.name}.` : "Found it."); });
      const keep = (e) => save(e, { ...(token.value.trim() || !now.telegram ? { telegram: token.value } : {}), telegram_chat: chat.value });
      const telegram = row("telegram", "Telegram", now.telegram && now.telegram_chat ? out("Telegram", { telegram: "", telegram_chat: "" }) : null,
        el("details", { open: now.telegram }, el("summary", {}, "Add"), field("Your bot's token", token, "From @BotFather in Telegram."), field("The chat", chat, "Add the bot to it, write something there, then look for it."), el("div", { class: "cx-wb-row" }, btn("Look for it", find), btn("Keep", keep, "primary"))));
      body.replaceChildren(
        el("p", { class: "cx-use-note" }, "A short line in your team's chat about your chats here, unless you're looking at them: the chat's name, the project and a sentence. Never code."),
        el("div", { class: "cx-wb-card" }, el("div", { class: "cx-wb-list" }, places, telegram)),
        any ? el("div", { class: "cx-wb-card cx-wb-stack" }, box("When a chat is done or stops", "done", now), box("When a chat waits for you", "waiting", now),
          el("div", {}, btn("Send a test", (e) => once(e, async () => { const res = await call("bots_test"); if (res && res.ok) toast(`Sent to ${res.sent.join(" and ")}.`); else fail(res, "Couldn't send it."); })))) : null,
        door(now));
    };
    const door = (now) => el("div", { class: "cx-wb-card cx-wb-stack" }, box("Other programs may start chats here", "hook", now),
      el("p", { class: "cx-use-note" }, "A CI job that failed, for example. Each request is signed with a key. It only reaches projects you have in Codoh, and never gets full access or your secrets."),
      now.key ? el("div", {}, el("b", {}, "The key, shown only now"), el("div", { class: "cx-wb-row" }, el("code", { class: "cx-wb-code" }, now.key), el("span", { class: "spacer" }), btn("Copy", () => copy(now.key), "primary"))) : null,
      !now.hook ? null : el("div", {}, el("b", {}, "The address"), now.address
        ? el("div", { class: "cx-wb-row" }, el("code", { class: "cx-wb-code" }, now.address), el("span", { class: "spacer" }), btn("Copy", () => copy(now.address)))
        : el("p", { class: "cx-use-note cx-wb-bad" }, "Turn on the phone page first (Settings, Phone): programs come in the same way.")),
      !now.hook || !/^http:\/\/(127\.|localhost)/.test(now.address) ? null : el("p", { class: "cx-use-note" }, "That's only for programs on this computer. Others reach it through Tailscale, or Phone without Tailscale."),
      now.hook ? el("details", {}, el("summary", {}, "An example, and a new key"), el("pre", { class: "cx-wb-snippet" }, script(now.address)),
        el("p", { class: "cx-use-note" }, "The body can also have a title, a model, a mode (ask, auto_edit or plan) and copy: true, for its own copy of the project."),
        el("div", { class: "cx-wb-row" }, btn("Copy", () => copy(script(now.address))), btn("Make a new key", async (e) => { const at = { currentTarget: e.currentTarget }; if (await confirmBox("Make a new key? Programs with the old one can't start chats any more.", "Make it") && await save(at, { hook: false })) save(null, { hook: true }); }))) : null);
    const res = await call("bots_get");
    if (res && res.ok) draw(res); else body.replaceChildren(note((res && res.error) || "Couldn't read it."));
  }

  /* ---------- commits and rules ---------- */

  const RULES = [["disallow_full_access", "Full access", "Chats ask, or only edit by themselves."], ["disallow_cloud", "The cloud", "Every chat runs on this computer."],
    ["disallow_phone_terminal", "The terminal on phones", "Chats still work there."], ["disallow_mods", "Mods", "Codoh looks as it was made."]];

  async function rules() {
    const body = el("div", { class: "cx-wb-stack" }, note("Looking…"));
    openModal({ title: "Commits and rules", wide: true, body });
    const save = async (patch) => { const res = await call("conventions_save", patch); if (!res || !res.ok) fail(res, "Couldn't keep it."); else draw(res); };
    const draw = ({ policy, conventions }) => {
      const strip = check("Leave out “Co-Authored-By”", conventions.strip_co_author);
      strip.box.disabled = policy.force_strip_co_author;
      strip.box.onchange = () => save({ strip_co_author: strip.box.checked });
      const style = el("select", { class: "cx-input-line", disabled: Boolean(policy.commit_convention), onchange: () => save({ commit_convention: style.value }) },
        el("option", { value: "none" }, "As you like"), el("option", { value: "conventional" }, "With their kind first (feat: …, fix: …)"));
      style.value = conventions.commit_convention;
      const set = (on) => (on ? badge("Set by a rule", "warn") : null), off = RULES.filter(([key]) => policy[key]);
      body.replaceChildren(
        el("div", { class: "cx-wb-card cx-wb-stack" }, el("div", {}, el("div", { class: "cx-wb-row" }, strip.node, set(policy.force_strip_co_author)),
          el("p", { class: "cx-use-note" }, "In commits and pull requests made in Codoh, and by Claude Code in your chats. Other agents go by their own settings.")),
          el("div", {}, field("Commit messages", style, "A commit in the Changes panel that isn't like that isn't made. Codoh's AI writes them like that too."), set(policy.commit_convention))),
        el("div", { class: "cx-wb-card" }, el("div", { class: "cx-wb-badges" }, el("b", {}, policy.organization ? `Rules of ${policy.organization}` : "Rules of this computer")),
          ...policy.problems.map((text) => el("p", { class: "cx-wb-bad" }, text)),
          off.length ? el("div", { class: "cx-wb-list" }, off.map(([, name, rest]) => el("div", { class: "cx-wb-item" }, ico("shield"), el("div", { class: "cx-wb-main" }, el("b", {}, name), el("small", { class: "muted" }, rest)), badge("Off here", "warn")))) : el("p", { class: "cx-use-note" }, "Nothing is turned off. A team can turn off full access, the cloud, the terminal on phones or mods on its computers; Codoh's guide says how."),
          policy.sources.length ? el("p", { class: "cx-use-note" }, `From ${policy.sources.join(", ")}`) : null));
    };
    const res = await call("rules_get");
    if (res && res.ok) draw(res); else body.replaceChildren(note("Couldn't read them."));
  }

  W.tools.push(
    { label: "Team chat and webhooks", line: "News in Slack, Discord or Telegram", icon: "bell", run: team },
    { label: "Commits and rules", line: "How commits are written, and what's off here", icon: "branch", run: rules },
  );
  Object.assign(W, { team, rules });

  const asked = new URLSearchParams(location.search).get("wb");  // the demo's pages
  const shown = { team, rules };
  if (asked && shown[asked] && window.parent === window) setTimeout(() => shown[asked](), 900);
})();
