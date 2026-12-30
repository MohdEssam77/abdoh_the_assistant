/* The Memory page: what Abdoh remembers about you (facts) and what it learned works on this
   computer (lessons). Add, change and delete entries, or switch memory off (then nothing is kept
   or sent to Claude). Claude adds and forgets entries too; the page refreshes when it does.
   Below them, the days you talked (conversations.py): each with its summary's headline, to open
   (the summary, and the words while they're kept), search or delete. */
"use strict";

(() => {
  const KINDS = [["fact", "About you"], ["lesson", "Lesson (what works on this computer)"]];
  const state = { entries: [], ahead: [], error: null, chars: 0, max_entries: 150, max_chars: 10000 };
  const talks = { days: [], keep_days: 7, since: "" }; // the conversations kept
  const FIRST = 7; // days shown before "Show earlier days"
  let earlier = false; // ... pressed
  let found = null; // what a search gave: a date -> the lines with those words

  async function load() {
    const [result, kept] = await Promise.all([call("memory"), call("conversations")]);
    if (kept) Object.assign(talks, kept);
    if (!result) return;
    Object.assign(state, { entries: result.entries || [], ahead: result.ahead || [], error: result.ok ? null : result.error,
      chars: result.chars || 0, max_entries: result.max_entries, max_chars: result.max_chars });
    render();
  }

  async function loadConversations() {
    const kept = await call("conversations");
    if (!kept) return;
    Object.assign(talks, kept);
    renderConversations();
  }

  const days = (n) => (n === 1 ? "1 day" : `${n} days`);
  // How long the words are kept, and the days' summaries (in days)
  const WORDS_FOR = [[1, "1 day"], [3, "3 days"], [7, "1 week"], [14, "2 weeks"], [30, "1 month"]];
  const SUMMARIES_FOR = [[90, "3 months"], [180, "6 months"], [365, "1 year"], [730, "2 years"], [1825, "5 years"], [3650, "10 years"]];
  const lasting = (n, choices) => (choices.find(([d]) => d === n) || [n, days(n)])[1];

  const active = () => $("#page-memory").classList.contains("active");

  function item(entry) {
    const lesson = entry.kind === "lesson";
    return el("div", { class: "memory-item" },
      el("span", { class: "cmd-icon", html: svg(lesson ? "lesson" : "memory") }),
      el("div", { class: "memory-text" }, el("b", {}, entry.text),
        entry.added ? el("small", {}, `${entry.own ? "Learned by itself" : lesson ? "Learned" : "Added"} ${entry.added}`) : null),
      el("button", { class: "icon-btn", title: "Edit", "aria-label": "Edit", html: svg("pencil"), onclick: () => openEditor(entry) }),
      el("button", { class: "icon-btn", title: "Delete", "aria-label": "Delete", html: svg("trash"), onclick: () => forget(entry) }));
  }

  /* Something on one day that you told Abdoh, kept until it's past (ahead.py). */
  function aheadItem(note) {
    const day = new Date(`${note.date}T12:00`).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
    return el("div", { class: "memory-item" },
      el("span", { class: "cmd-icon", html: svg("calendar") }),
      el("div", { class: "memory-text" }, el("b", {}, note.text), el("small", {}, day)),
      el("button", { class: "icon-btn", title: "Delete", "aria-label": "Delete", html: svg("trash"), onclick: () => forget(note, "forget_ahead") }));
  }

  /* Knowing what's coming, and learning from each finished day. */
  function switchRow(key, label, help, enabled) {
    const input = toggle(enabled && App.settings[key] !== false, (value) => saveSettings({ [key]: value }).then((ok) => { if (!ok) input.checked = !value; render(); }), label);
    input.disabled = !enabled;
    return row(label, help, input);
  }
  const aheadRow = (on) => switchRow("think_ahead", "Bring up what's ahead", !on ? "Off while memory is off."
    : `${Ai()} knows what's coming and mentions it when it matters. || With each new conversation it gets your calendar of the next six weeks, your reminders and the dates you mentioned.`, on);
  function remindedRow(on) {
    const possible = on && App.settings.keep_conversations !== false;
    return switchRow("reminded_by_itself", "Think of earlier talks", !possible ? "Needs your kept conversations."
      : "When what you say was talked about before, Abdoh knows it at once. || It's searched on this computer in a moment. One short note goes along with your request, and only when it really fits.", possible);
  }
  function learnRow(on) {
    const possible = on && App.settings.keep_conversations !== false && App.settings.day_summaries !== false;
    return switchRow("learn_from_days", "Learn about me by itself", !possible ? "Needs the summary of each day."
      : "What matters from each day goes into the list below. || At most three facts a day, only from what you said yourself. Delete what you don't want kept.", possible);
  }

  function render() {
    const on = App.settings.memory !== false;
    $("#memory-switch").replaceChildren(row("Remember things about me",
      on ? `Kept on this computer. ${Ai()} gets it with your requests.`
        : `Off: nothing new is kept, and nothing here is sent to ${ai()}. What's below stays until you delete it.`,
      toggle(on, (value, input) => saveSettings({ memory: value }).then((ok) => { if (!ok) input.checked = !value; render(); }), "Remember things about me")),
      aheadRow(on), keepRow(on), remindedRow(on), summaryRow(on), learnRow(on));
    $("#memory-error").hidden = !state.error;
    $("#memory-error-text").textContent = state.error ? `${state.error} Fix it in memory.yaml (Settings → Your files), then come back.` : "";
    const facts = state.entries.filter((e) => e.kind !== "lesson");
    const lessons = state.entries.filter((e) => e.kind === "lesson");
    $("#memory-list").replaceChildren(
      state.ahead.length ? el("div", { class: "memory-group" }, "Coming up") : null, ...state.ahead.map(aheadItem),
      facts.length ? el("div", { class: "memory-group" }, "About you") : null, ...facts.map(item),
      lessons.length ? el("div", { class: "memory-group" }, "Lessons") : null, ...lessons.map(item));
    $("#memory-empty").hidden = !!state.entries.length || !!state.ahead.length || !!state.error;
    $("#memory-usage").textContent = state.entries.length
      ? `${state.entries.length} of ${state.max_entries} entries, ${Math.round((100 * state.chars) / state.max_chars)}% full`
      : "";
    $("#memory-add").disabled = !!state.error;
    renderConversations();
    listSearch("memory", "Search what Abdoh remembers", () => $$("#memory-list > .memory-item"), { drawn: () => {
      for (const head of $$("#memory-list > .memory-group")) {  // a heading with nothing under it
        let next = head.nextElementSibling;
        while (next && next.hidden) next = next.nextElementSibling;
        head.hidden = !next || next.matches(".memory-group");
      }
      pageTools("memory");
    } });
  }

  /* A switch, and for how long while it's on. */
  function keepSwitch(key, label, on, enabled, lengthKey, choices, n) {
    const input = toggle(on, (value) => saveSettings({ [key]: value }).then((ok) => {
      if (!ok) input.checked = !value;
      render();
    }), label);
    input.disabled = !enabled;
    const all = choices.some(([d]) => d === n) ? choices : [...choices, [n, days(n)]].sort((a, b) => a[0] - b[0]);
    const length = el("select", { class: "input compact", "aria-label": `${label}: for how long` },
      all.map(([d, name]) => el("option", { value: d, selected: d === n }, name)));
    length.addEventListener("change", () => saveSettings({ [lengthKey]: Number(length.value) }).then(render));
    return el("div", { class: "keep-switch" }, on ? length : null, input);
  }

  /* Under the memory switch, and off with it: your words for a week, ... */
  function keepRow(memoryOn) {
    const keep = memoryOn && App.settings.keep_conversations !== false;
    const n = App.settings.conversation_days || talks.keep_days || 7;
    const help = !memoryOn ? "Off while memory is off."
      : keep ? "Word for word, on this computer, so you can ask about them later. || What you say and what Abdoh answers. Ask “what did we talk about yesterday?”, for example."
        : "Off: nothing new is kept. The days below are deleted when their time is up, or delete them now.";
    return row("Keep conversations", help, keepSwitch("keep_conversations", "Keep conversations", keep, memoryOn, "conversation_days", WORDS_FOR, n));
  }

  /* ... and each day's summary, much longer (day_summary.py). */
  function summaryRow(memoryOn) {
    const possible = memoryOn && App.settings.keep_conversations !== false;
    const on = possible && App.settings.day_summaries !== false;
    const help = !possible ? "Off while conversations aren't kept."
      : on ? `Remembered long after the words are gone. || When a day is over, ${ai()} sums it up: what you wanted, what came out, what's still open.`
        : "Off: Abdoh forgets a day when its words are deleted.";
    return row("A summary of each day", help, keepSwitch("day_summaries", "A summary of each day", on, possible, "summary_days", SUMMARIES_FOR, App.settings.summary_days || 365));
  }

  function renderConversations() {
    const list = talks.days || [];
    const keep = App.settings.memory !== false && App.settings.keep_conversations !== false;
    $("#conv-title").textContent = list.length ? `Conversations since ${talks.since}` : "Conversations";
    const words = lasting(talks.keep_days, WORDS_FOR);
    $("#conv-lead").replaceChildren(brief(!list.length && !keep ? "Not kept: switch on “Keep conversations” above."
      : App.settings.day_summaries === false ? `Kept on this computer for ${words}, then deleted. ${Ai()} sees a part only when you ask about it.`
        : `The words stay here for ${words}, the summaries for ${lasting(App.settings.summary_days || 365, SUMMARIES_FOR)}. || They stay on this computer. ${Ai()} gets the notes of the last days with your requests, the rest only when you ask about it.`, "Conversations"));
    $("#conv-forget").hidden = !list.length;
    $("#conv-search").hidden = list.length < 5 && !found;
    const shown = found ? list.filter((d) => found.has(d.date)) : earlier ? list : list.slice(0, FIRST);
    const items = [];
    for (const day of shown) { // the months, once it's a long list
      const before = shown[shown.indexOf(day) - 1];
      if ((earlier || found) && before && before.month !== day.month) items.push(el("div", { class: "memory-group" }, day.month));
      items.push(dayItem(day));
    }
    $("#conv-list").replaceChildren(...items);
    const more = list.length - FIRST;
    $("#conv-more").hidden = earlier || !!found || more <= 0;
    $("#conv-more").textContent = more === 1 ? "Show the day before" : `Show ${more} earlier days`;
    $("#conv-none").hidden = !found || !!shown.length;
    $("#conv-empty").hidden = !!list.length || !keep;
  }

  let typed = 0;
  async function search(text) {
    const mine = ++typed;
    const result = text.trim() ? await call("search_conversations", text) : null;
    if (mine !== typed) return; // more was typed meanwhile
    found = result ? new Map(result.dates.map((date) => [date, (result.lines || {})[date] || []])) : null;
    renderConversations();
  }

  function dayItem(day) {
    const said = day.count === 1 ? "1 exchange" : `${day.count} exchanges`;
    const words = $("#conv-search input").value;
    const lines = ((found && found.get(day.date)) || []).map((line) => el("button", { class: "conv-line", type: "button", onclick: () => openDay(day, line.at) },
      el("small", {}, `${line.time} · ${line.who}`), el("span", {}, Find.mark(line.text, words))));
    return el("div", { class: "memory-item" },
      el("span", { class: "cmd-icon", html: svg(day.count ? "say" : "calendar") }),
      el("div", { class: "memory-text" }, el("b", {}, day.label), day.headline ? el("span", { class: "conv-headline" }, day.headline) : null,
        el("small", {}, !day.count ? "The summary" : day.summary ? `${said} and the summary` : said), lines),
      el("button", { class: "btn small", onclick: () => openDay(day) }, "Open"),
      el("button", { class: "icon-btn", title: "Delete this day", "aria-label": `Delete ${day.label}`, html: svg("trash"), onclick: () => deleteDay(day) }));
  }

  /* One day: its summary, and as it was said: the time, what you said, what Abdoh answered, and
     the board. */
  async function openDay(day, at = -1) {  // `at`: goes to that exchange
    const result = await call("conversation_day", day.date);
    if (!result) return;
    if (!result.ok) { toast(result.error, true); loadConversations(); return; }
    const body = el("div", { class: "conv-day" }, result.summary ? summary(result.summary) : null,
      result.exchanges.length ? result.exchanges.map(exchange) : el("p", { class: "muted conv-gone" }, "What was said word for word is deleted by now."));
    openModal({ title: result.label === "Today" || result.label === "Yesterday" ? `${result.label}'s conversation` : `Conversation, ${result.label}`, body, wide: true });
    const there = body.querySelectorAll(".conv-exchange")[at];
    if (there) goTo(there);
  }

  /* The AI's notes: "- " points as a list, **bold**, other lines as they are. */
  function summary({ headline, text }) {
    const words = (line) => line.split("**").map((part, i) => (i % 2 ? el("b", {}, part) : part));
    const parts = [];
    for (const line of text.split("\n").filter((l) => l.trim())) {
      const point = line.match(/^\s*[-*•]\s+(.*)$/);
      if (!point) { parts.push(el("p", {}, words(line))); continue; }
      if (!parts.length || parts[parts.length - 1].tagName !== "UL") parts.push(el("ul", {}));
      parts[parts.length - 1].append(el("li", {}, words(point[1])));
    }
    return el("div", { class: "conv-summary" }, el("h4", {}, headline), parts);
  }

  function exchange(x) {
    const about = [x.at, x.typed ? "typed" : "", x.role ? `as ${x.role}` : "", x.mode ? `${x.mode} mode` : ""].filter(Boolean).join(" · ");
    return el("div", { class: "conv-exchange" },
      el("div", { class: "conv-time" }, about),
      el("div", { class: "msg you" }, el("div", { class: "bubble" }, x.you)),
      x.abdoh ? el("div", { class: "msg abdoh" }, el("div", { class: "bubble" }, x.abdoh)) : null,
      x.board ? board(x.board) : null);
  }

  /* What the answer put on the board, drawn again when opened (pictures aren't kept). */
  function board(text) {
    const box = el("details", { class: "conv-board" }, el("summary", {}, "On the board"));
    box.addEventListener("toggle", () => {
      if (!box.open || box.querySelector(".board-item")) return;
      const card = Board.render(text);
      card.querySelectorAll(".board-picture").forEach((figure) => {
        if (!figure.querySelector("img") && figure.fill) figure.fill({ ok: false, error: `A picture: ${figure.dataset.what}` });
      });
      box.append(card);
    });
    return box;
  }

  async function deleteDay(day) {
    const ask = day.label === "Today" ? "Delete today's conversation? The chat on the home page is emptied too."
      : `Delete the conversations of ${day.label === "Yesterday" ? "yesterday" : day.label}${day.summary ? ", with the summary" : ""}?`;
    if (!(await confirmBox(ask, "Delete", true))) return;
    const result = await call("delete_conversation_day", day.date);
    if (result && result.ok) { undoToast("Deleted.", result.undo, loadConversations); loadConversations(); }
  }

  async function forgetAll() {
    if (!(await confirmBox("Delete every conversation kept, and today's chat on the home page? What's in your memory above stays.", "Delete all", true))) return;
    const result = await call("forget_conversations");
    if (result && result.ok) { toast("All conversations deleted."); loadConversations(); }
  }

  function openEditor(entry) {
    const text = el("textarea", { class: "input", rows: 3, maxlength: 300, placeholder: "e.g. My sister is called Lina.", "aria-label": "What to remember" });
    text.value = entry ? entry.text : "";
    const kind = select(KINDS, entry ? entry.kind : "fact");
    const error = el("p", { class: "error-text", hidden: true });
    const save = async () => {
      const result = entry ? await call("change_memory", entry.text, text.value, kind.value) : await call("add_memory", text.value, kind.value);
      if (!result) return;
      if (!result.ok) { error.textContent = result.error; error.hidden = false; return; }
      dialog.close();
      toast(entry ? "Saved." : "Abdoh will remember that.");
      load();
    };
    const body = el("div", {},
      el("div", { class: "field" }, el("label", {}, "What to remember"), text,
        el("small", {}, "One short sentence. Never passwords, keys or card numbers.")),
      el("div", { class: "field" }, el("label", {}, "Kind"), kind), error);
    const dialog = openModal({ title: entry ? "Edit memory" : "Remember something", body, actions: [
      el("div", { class: "spacer" }),
      el("button", { class: "btn", onclick: () => dialog.close() }, "Cancel"),
      el("button", { class: "btn primary", onclick: save }, "Save")] });
    text.focus();
  }

  function select(options, value) {
    return el("select", { class: "input", "aria-label": "Kind" },
      options.map(([v, label]) => el("option", { value: v, selected: v === value }, label)));
  }

  async function forget(entry, how = "forget_memory") {
    const result = await call(how, entry.text);
    if (result && result.ok) { undoToast("Forgotten.", result.undo, load); load(); }
    else if (result) toast(result.error, true);
  }

  customizable("memory", {
    draw: render,
    parts: () => [{ name: "facts", label: "What Abdoh remembers" }, { name: "conversations", label: "Conversations" }],
  });

  registerPage("memory", {
    boot() {
      $("#memory-add").addEventListener("click", () => openEditor(null));
      $("#conv-forget").addEventListener("click", forgetAll);
      $("#conv-more").addEventListener("click", () => { earlier = true; renderConversations(); });
      let wait = 0;
      $("#conv-search input").addEventListener("input", (e) => {
        clearTimeout(wait);
        wait = setTimeout(() => search(e.target.value), 180);
      });
    },
    show: load,
    event(kind) {
      if (kind === "memory" && active()) load();
      if (kind === "conversations" && active()) loadConversations();
    },
    settingsChanged() { if (active()) render(); },
  });
})();
