/* Settings → Email and calendar. Email (story 183): your own mail over IMAP and SMTP, signed in
   with an app password you make for Abdoh. Calendar (story 177): Connect with Google. Abdoh asks
   each time it needs to: nothing of the mail or the calendar is kept here. */
"use strict";

(() => {
  let waiting = null; // a Google sign-in in the browser: {until}

  const GMAIL_STEPS = [
    ["Turn on 2-Step Verification in your Google account, if it isn't on yet.", ["Open 2-Step Verification", "https://myaccount.google.com/signinoptions/twosv"]],
    ["Open Google's App passwords page, type Abdoh as the name and press Create.", ["Open App passwords", "https://myaccount.google.com/apppasswords"]],
    ["Copy the 16-letter password Google shows, and paste it below."],
  ];

  function steps(list) {
    return el("ol", { class: "key-steps" }, list.map(([text, page]) => el("li", {},
      el("span", {}, text),
      page ? el("button", { class: "btn small", type: "button", onclick: () => call("open_link", page[1]) }, page[0]) : null)));
  }

  /* Connect (or change) the email: the address, the app password, and for a mail Abdoh doesn't
     know, its server. Abdoh signs in to check before it keeps anything. */
  function connectEmail(address, redraw) {
    const addressInput = el("input", { class: "input", type: "email", value: address || "", placeholder: "you@gmail.com", autocomplete: "off", spellcheck: "false", "aria-label": "Your email address" });
    const passwordInput = el("input", { class: "input", type: "password", placeholder: "abcd efgh ijkl mnop", autocomplete: "off", spellcheck: "false", "aria-label": "App password" });
    const serverInput = el("input", { class: "input", placeholder: "imap.example.com", autocomplete: "off", spellcheck: "false", "aria-label": "Mail server (IMAP)" });
    const help = el("div", {});
    const server = el("div", { class: "field", hidden: true }, el("label", {}, "Mail server (IMAP)"), serverInput,
      el("small", {}, "Your mail's help pages name it. Sending uses the same server with smtp in place of imap, unless you add it as imap.example.com, smtp.example.com."));
    const problem = el("div", {});
    const connectButton = el("button", { class: "btn primary", type: "button" }, "Connect");
    let known = null;

    async function update() {
      const typed = addressInput.value.trim();
      const found = /@[^@\s]+\.[^@\s]+$/.test(typed) ? (await call("mail_help", typed)) || {} : null;
      if (addressInput.value.trim() !== typed) return; // typed on meanwhile
      known = found;
      server.hidden = !found || !!found.known;
      if (found && found.name === "Gmail") {
        help.replaceChildren(el("p", { class: "muted" }, "Gmail needs an app password for Abdoh: a separate password just for it, which you can remove any time. Your Google password stays yours."), steps(GMAIL_STEPS));
      } else if (found && found.known) {
        help.replaceChildren(el("p", { class: "muted" }, `${found.name} needs an app password for Abdoh, made in your account's security settings.`),
          el("div", { class: "btn-row", style: "margin-bottom:14px" }, el("button", { class: "btn small", type: "button", onclick: () => call("open_link", found.help) }, `Open ${found.name}'s page`)));
      } else if (found) {
        help.replaceChildren(el("p", { class: "muted" }, "Make an app password for Abdoh in your mail account's security settings (or use your password, if your mail has no app passwords), and type your mail's IMAP server."));
      } else {
        help.replaceChildren(el("p", { class: "muted" }, "Type your email address: Abdoh shows you how to make an app password for it."));
      }
    }
    let timer = null;
    addressInput.addEventListener("input", () => { problem.replaceChildren(); clearTimeout(timer); timer = setTimeout(update, 250); });
    update();

    async function connect() {
      problem.replaceChildren();
      connectButton.disabled = true;
      connectButton.textContent = "Checking…";
      const [imap, smtp] = serverInput.value.split(",").map((s) => s.trim());
      const result = await call("mail_connect", addressInput.value.trim(), passwordInput.value,
        known && !known.known ? imap || "" : "", known && !known.known ? smtp || "" : "");
      connectButton.disabled = false;
      connectButton.textContent = "Connect";
      if (!result) return;
      if (!result.ok) {
        problem.replaceChildren(el("div", { class: "banner", "data-kind": "warn", role: "alert" }, el("div", { class: "text" }, result.error)));
        return;
      }
      dialog.close();
      toast(`Your email is connected: ${result.address}.`);
      redraw();
    }
    connectButton.addEventListener("click", connect);
    passwordInput.addEventListener("keydown", (e) => { if (e.key === "Enter") connect(); });

    const dialog = openModal({
      title: "Connect your email",
      body: el("div", { class: "key-help" },
        el("div", { class: "field" }, el("label", {}, "Your email address"), addressInput),
        help, server,
        el("div", { class: "field" }, el("label", {}, "App password"), passwordInput),
        problem,
        el("p", { class: "fine" }, "Abdoh signs in to check it, then keeps the password encrypted on this computer only. What it reads in your mail goes to the AI that answers you; nothing of it is kept.")),
      actions: [
        el("button", { class: "btn", type: "button", onclick: () => dialog.close() }, "Cancel"),
        el("div", { class: "spacer" }),
        connectButton,
      ],
    });
  }

  /* Before Google's page: why it may say "Google hasn't verified this app", and how to go on. */
  function beforeConnect() {
    return new Promise((resolve) => {
      const dialog = openModal({
        title: "Connect Google Calendar",
        body: el("div", {},
          el("p", {}, "Google's page opens in your browser. Pick your account and tick every box, so Abdoh can see and change your calendar, and find people's addresses in your contacts."),
          el("p", {}, "Google may say ", el("b", {}, "“Google hasn't verified this app”"), ". To go on, click ",
            el("b", {}, "Advanced"), ", then ", el("b", {}, "Go to Abdoh"), "."),
          el("p", { class: "muted" }, "What Abdoh reads in your calendar goes to the AI that answers you, like everything else you ask. Your contact list doesn't: Abdoh looks names up itself. Nothing of either is kept on this computer.")),
        actions: [
          el("button", { class: "btn", type: "button", onclick: () => { dialog.close(); resolve(false); } }, "Cancel"),
          el("div", { class: "spacer" }),
          el("button", { class: "btn primary", type: "button", onclick: () => { resolve(true); dialog.close(); } }, "Open Google"),
        ],
        onClose: () => resolve(false),
      });
    });
  }

  async function connectCalendar(button, redraw) {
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
      if (progress && progress.state === "done") toast(progress.warning || "Google Calendar is connected.", !!progress.warning);
      else if (progress && progress.state === "failed") toast(progress.error, true);
      redraw();
    };
    setTimeout(tick, 2000);
  }

  /* "Tell me before events" (story 186): Abdoh speaks up by itself this many minutes before an
     event: Off, a few usual choices, or any number of minutes. */
  const HEADS_UP = [[0, "Off"], [5, "5 minutes before"], [10, "10 minutes before"], [15, "15 minutes before"],
    [30, "30 minutes before"], [60, "1 hour before"]];

  function headsUpRow() {
    const current = Number((App.settings || {}).calendar_heads_up_minutes ?? 10);
    const usual = HEADS_UP.some(([m]) => m === current);
    const minutes = el("input", { class: "input compact", type: "number", min: "1", max: "1440", step: "1",
      value: String(current || 10), "aria-label": "Minutes before an event", style: "width:90px" });
    const choice = el("select", { class: "input compact", "aria-label": "Tell me before events" },
      HEADS_UP.map(([m, label]) => el("option", { value: String(m), selected: usual && m === current }, label)),
      el("option", { value: "custom", selected: !usual }, "Custom…"));
    const customBox = el("span", { class: "heads-up-custom", hidden: usual }, minutes, " minutes");
    async function save(value) {
      const saved = await saveSettings({ calendar_heads_up_minutes: value }, true);
      if (saved) toast(value ? `Abdoh tells you ${value} minute${value === 1 ? "" : "s"} before your events.` : "Abdoh won't tell you before events.");
    }
    choice.addEventListener("change", () => {
      customBox.hidden = choice.value !== "custom";
      if (choice.value === "custom") { minutes.focus(); return; }
      save(Number(choice.value));
    });
    minutes.addEventListener("change", () => {
      const value = Math.round(Number(minutes.value));
      if (!(value >= 1 && value <= 1440)) { toast("Type a number of minutes from 1 to 1440.", true); return; }
      save(value);
    });
    return row("Tell me before events", "Abdoh speaks up by itself before an event in your calendar, and your phone gets it too.",
      el("div", { class: "btn-row" }, choice, customBox));
  }

  /* "Brief of the day" (story 190): the first time you talk to Abdoh after this time, it
     first tells you about today's events, reminders and new mail; or it speaks up at the time. */
  const BRIEF_TIMES = ["", "07:00", "08:00", "09:00"];

  function briefRows() {
    const settings = App.settings || {};
    const current = settings.morning_brief || "";
    const usual = BRIEF_TIMES.includes(current);
    const at = el("input", { class: "input compact", type: "time", value: current || "08:00", "aria-label": "Time of the brief", style: "width:110px" });
    const choice = el("select", { class: "input compact", "aria-label": "Brief of the day" },
      BRIEF_TIMES.map((t) => el("option", { value: t, selected: usual && t === current }, t ? `From ${t}` : "Off")),
      el("option", { value: "custom", selected: !usual }, "Another time…"));
    const customBox = el("span", { class: "heads-up-custom", hidden: usual }, at);
    const spoken = toggle(!!settings.morning_brief_spoken, async (on, input) => {
      input.disabled = true;
      const saved = await saveSettings({ morning_brief_spoken: on }, true);
      input.disabled = false;
      if (!saved) { input.checked = !on; return; }
      toast(on ? "Abdoh speaks up with the brief at that time." : "Abdoh gives the brief the first time you talk to it.");
    }, "Brief me at that time");
    spoken.disabled = !current;
    async function save(value) {
      const saved = await saveSettings({ morning_brief: value }, true);
      if (!saved) return;
      spoken.disabled = !value;
      toast(value ? `The first time you talk to Abdoh after ${value}, it briefs you on your day.` : "No brief of the day.");
    }
    choice.addEventListener("change", () => {
      customBox.hidden = choice.value !== "custom";
      if (choice.value === "custom") { at.focus(); return; }
      save(choice.value);
    });
    at.addEventListener("change", () => { if (at.value) save(at.value); });
    return [
      row("Brief of the day", "The first time you talk to Abdoh after this time each day, it first tells you about today's events, reminders and new mail.",
        el("div", { class: "btn-row" }, choice, customBox)),
      row("Brief me at that time", "Abdoh speaks up by itself at that time, instead of waiting until you talk to it.", spoken),
    ];
  }

  function heading(text) {
    return el("h3", { class: "mail-head" }, text);
  }

  async function draw(card, body) {
    const [mail, google] = await Promise.all([call("mail_state"), call("google_state")]);
    const state = google || {};
    const box = mail || {};
    const redraw = () => draw(card, body);
    const count = (box.connected ? 1 : 0) + (state.connected ? 1 : 0);
    const host = body.closest(".card") || card;
    const tag = host.querySelector(".mail-tag");
    if (tag) tag.replaceChildren(count === 2 ? el("span", { class: "tag good" }, el("span", { html: svg("check"), style: "display:contents" }), "Connected")
      : count === 1 ? el("span", { class: "tag" }, box.connected ? "Email connected" : "Calendar connected")
        : el("span", { class: "tag" }, "Not connected"));

    const parts = [heading("Email")];
    if (box.connected) {
      parts.push(row("Your email", box.address,
        el("div", { class: "btn-row" },
          el("button", { class: "btn small", onclick: () => connectEmail(box.address, redraw) }, "Change"),
          el("button", { class: "btn small", onclick: async (e) => {
            e.currentTarget.disabled = true;
            await call("mail_disconnect");
            toast("Disconnected: Abdoh forgot the app password. You can also remove it where you made it.");
            redraw();
          } }, "Disconnect"))));
      parts.push(row("Send email without asking", "Off: Abdoh reads the email back and sends it after your yes. On: it sends right away.",
        toggle(box.send_without_asking, async (on, input) => {
          input.disabled = true;
          const done = await call("google_send_without_asking", on);
          input.disabled = false;
          if (!done || !done.ok) { input.checked = !on; return; }
          toast(on ? "Abdoh sends email without asking." : "Abdoh asks before sending email.");
        }, "Send email without asking")));
    } else {
      parts.push(row("Your email", "Gmail, iCloud, Yahoo or any mail with IMAP: ask about your mail, have Abdoh write, reply and send. Signs in with an app password you make for Abdoh.",
        el("button", { class: "btn small primary", onclick: () => connectEmail("", redraw) }, "Connect email")));
    }

    parts.push(heading("Calendar"));
    if (state.connected) {
      parts.push(row("Google Calendar", state.email || "Connected",
        el("div", { class: "btn-row" },
          el("button", { class: "btn small", onclick: (e) => connectCalendar(e.currentTarget, redraw) }, "Reconnect"),
          el("button", { class: "btn small", onclick: async (e) => {
            e.currentTarget.disabled = true;
            const done = await call("google_disconnect");
            toast(done && done.revoked ? "Disconnected. Abdoh can't reach your calendar any more."
              : "Disconnected here. Google didn't confirm it: you can also remove Abdoh at myaccount.google.com/permissions.");
            redraw();
          } }, "Disconnect"))));
      parts.push(headsUpRow());
      if (state.missing) parts.push(el("div", { class: "banner", "data-kind": "warn" }, el("div", { class: "text" },
        `Abdoh doesn't have Google's permission for everything, so ${state.missing} won't work. Press Reconnect and tick every box.`)));
    } else if (waiting) {
      parts.push(row("Waiting for Google", "Finish in your browser: pick your account and allow Abdoh. This page updates by itself.",
        el("span", { class: "cx-orb small" })));
    } else {
      parts.push(row("Google Calendar",
        state.set_up ? "Ask about your day, and have Abdoh put things in your calendar."
          : "Not set up yet in this copy of Abdoh: its Google sign-in needs a one-time setup (GUIDE.md, Email and calendar).",
        el("button", { class: "btn small primary", disabled: !state.set_up, onclick: (e) => connectCalendar(e.currentTarget, redraw) }, "Connect with Google")));
    }
    parts.push(...briefRows());
    parts.push(el("p", { class: "muted small" }, "What Abdoh reads in your mail and calendar goes to the AI that answers you. Nothing of it is kept on this computer: Abdoh asks each time."));
    body.replaceChildren(...parts);
  }

  function mailCard() {
    const body = el("div", {}, el("p", { class: "muted" }, "Checking…"));
    const card = el("div", { class: "card", id: "mail-card" },
      el("h2", {}, el("span", { html: svg("mail"), style: "display:contents" }), "Email and calendar", el("span", { class: "spacer" }), el("span", { class: "mail-tag" })),
      el("p", { class: "lead" }, "Abdoh can read and send your email and look at and change your Google Calendar, when you ask."),
      body);
    draw(card, body);
    return card;
  }

  window.MailCard = mailCard;
})();
