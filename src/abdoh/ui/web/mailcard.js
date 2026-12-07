/* Settings → Email and calendar (ABDOH_EPIC_13.md, story 177): Connect with Google, for Gmail
   and Google Calendar. Abdoh asks Google when it needs to: nothing of the mail is kept here. */
"use strict";

(() => {
  let waiting = null; // a sign-in in the browser: {until}

  /* Before Google's page: why it says "Google hasn't verified this app", and how to go on. */
  function beforeConnect() {
    return new Promise((resolve) => {
      const dialog = openModal({
        title: "Connect with Google",
        body: el("div", {},
          el("p", {}, "Google's page opens in your browser. Pick your account and tick every box, so Abdoh can read and send your email and see and change your calendar."),
          el("p", {}, "Google may say ", el("b", {}, "“Google hasn't verified this app”"), ". That's because Abdoh is a small app that hasn't been through Google's paid review. To go on, click ",
            el("b", {}, "Advanced"), ", then ", el("b", {}, "Go to Abdoh"), "."),
          el("p", { class: "muted" }, "What Abdoh reads in your mail and calendar goes to the AI that answers you, like everything else you ask. Nothing of it is kept on this computer.")),
        actions: [
          el("button", { class: "btn", type: "button", onclick: () => { dialog.close(); resolve(false); } }, "Cancel"),
          el("div", { class: "spacer" }),
          el("button", { class: "btn primary", type: "button", onclick: () => { dialog.close(); resolve(true); } }, "Open Google"),
        ],
        onClose: () => resolve(false),
      });
    });
  }

  async function connect(button, redraw) {
    if (!(await beforeConnect())) return;
    button.disabled = true;
    const result = await call("google_connect");
    button.disabled = false;
    if (!result) return;
    if (!result.ok) { toast(result.error, true); return; }
    waiting = { until: Date.now() + 10 * 60 * 1000 };
    redraw();
    const tick = async () => {
      if (!waiting) return;
      const progress = await call("google_progress");
      if (progress && progress.state === "waiting" && Date.now() < waiting.until) { setTimeout(tick, 2000); return; }
      waiting = null;
      if (progress && progress.state === "done") toast(progress.warning || "Gmail and Google Calendar are connected.", !!progress.warning);
      else if (progress && progress.state === "failed") toast(progress.error, true);
      redraw();
    };
    setTimeout(tick, 2000);
  }

  async function draw(card, body) {
    const state = (await call("google_state")) || {};
    const redraw = () => draw(card, body);
    const tag = card.querySelector(".mail-tag");
    tag.replaceChildren(state.connected ? el("span", { class: "tag good" }, el("span", { html: svg("check"), style: "display:contents" }), "Connected")
      : el("span", { class: "tag" }, "Not connected"));
    const parts = [];
    if (state.connected) {
      parts.push(row("Your Google account", state.email || "Connected",
        el("div", { class: "btn-row" },
          el("button", { class: "btn small", onclick: (e) => connect(e.currentTarget, redraw) }, "Reconnect"),
          el("button", { class: "btn small", onclick: async (e) => {
            e.currentTarget.disabled = true;
            const done = await call("google_disconnect");
            toast(done && done.revoked ? "Disconnected. Abdoh can't reach your mail or calendar any more."
              : "Disconnected here. Google didn't confirm it: you can also remove Abdoh at myaccount.google.com/permissions.");
            redraw();
          } }, "Disconnect"))));
      if (state.missing) parts.push(el("div", { class: "banner", "data-kind": "warn" }, el("div", { class: "text" },
        `Google didn't allow everything, so ${state.missing} won't work. Press Reconnect and tick every box.`)));
      parts.push(row("Send email without asking", "Off: Abdoh reads the email back and sends it after your yes. On: it sends right away.",
        toggle(state.send_without_asking, async (on, input) => {
          input.disabled = true;
          const done = await call("google_send_without_asking", on);
          input.disabled = false;
          if (!done || !done.ok) { input.checked = !on; return; }
          toast(on ? "Abdoh sends email without asking." : "Abdoh asks before sending email.");
        }, "Send email without asking")));
    } else if (waiting) {
      parts.push(row("Waiting for Google", "Finish in your browser: pick your account and allow Abdoh. This page updates by itself.",
        el("span", { class: "cx-orb small" })));
    } else {
      parts.push(row("Gmail and Google Calendar",
        state.set_up ? "Ask about your mail and your day, have Abdoh write and send email, and put things in your calendar."
          : "Not set up yet in this copy of Abdoh: its Google sign-in needs a one-time setup (GUIDE.md, Email and calendar).",
        el("button", { class: "btn small primary", disabled: !state.set_up, onclick: (e) => connect(e.currentTarget, redraw) }, "Connect with Google")));
    }
    parts.push(el("p", { class: "muted small" }, "What Abdoh reads in your mail and calendar goes to the AI that answers you. Nothing of it is kept on this computer: Abdoh asks Google each time."));
    body.replaceChildren(...parts);
  }

  function mailCard() {
    const body = el("div", {}, el("p", { class: "muted" }, "Checking…"));
    const card = el("div", { class: "card", id: "mail-card" },
      el("h2", {}, el("span", { html: svg("mail"), style: "display:contents" }), "Email and calendar", el("span", { class: "spacer" }), el("span", { class: "mail-tag" })),
      el("p", { class: "lead" }, "Abdoh can read and send your Gmail and look at and change your Google Calendar, when you ask."),
      body);
    draw(card, body);
    return card;
  }

  window.MailCard = mailCard;
})();
