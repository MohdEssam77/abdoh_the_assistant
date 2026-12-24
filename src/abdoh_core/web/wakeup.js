/* Wake-up calls (ABDOH_EPIC_26.md, story 344B), the same in the window and on the phone: the ones
   that are set, and the form for one. `go(what, id, fields)` asks Abdoh (WakeCalls.do). */
"use strict";

const WakeUps = (() => {
  const DAYS = [["Mon", "Monday"], ["Tue", "Tuesday"], ["Wed", "Wednesday"], ["Thu", "Thursday"], ["Fri", "Friday"], ["Sat", "Saturday"], ["Sun", "Sunday"]];
  const IDEAS = ["Play some music", "Tell me the weather and my day", "Just talk with me"];
  const STYLE = `
.wk { display: flex; flex-direction: column; gap: 12px; min-width: 0; }
.wk p { margin: 0; color: var(--muted); font-size: 13.5px; line-height: 1.45; }
.wk-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; padding: 12px; border: 1px solid var(--border); border-radius: 12px; }
.wk-row[data-calling] { border-color: var(--accent); background: var(--accent-soft); }
.wk-clock { font-size: 24px; font-weight: 700; font-variant-numeric: tabular-nums; }
.wk-about { flex: 1 1 150px; min-width: 0; display: flex; flex-direction: column; gap: 2px; overflow-wrap: anywhere; }
.wk-about small { color: var(--muted); font-size: 12.5px; }
.wk-buttons { display: flex; gap: 6px; flex-wrap: wrap; }
.wk button { font: inherit; color: var(--text); cursor: pointer; }
.wk-btn, .wk-day, .wk-idea { min-height: 34px; padding: 6px 12px; border-radius: 10px; border: 1px solid var(--border-strong); background: var(--panel); font-size: 13.5px !important; }
.wk-btn:disabled { opacity: .55; }
.wk-btn.primary { background: var(--accent); border-color: var(--accent); color: var(--on-accent); font-weight: 600; }
.wk-day[aria-pressed="true"], .wk-idea[aria-pressed="true"] { background: var(--accent-soft); border-color: var(--accent); color: var(--accent-text); font-weight: 600; }
.wk-day { flex: 1 1 42px; padding: 6px 2px; }
.wk-days, .wk-ideas { display: flex; gap: 6px; flex-wrap: wrap; }
.wk-field { display: flex; flex-direction: column; gap: 6px; min-width: 0; border: 0; margin: 0; padding: 0; }
.wk-field > b, .wk-field > legend { font-size: 13.5px; font-weight: 600; padding: 0; }
.wk input:not([type=checkbox]), .wk select { font: inherit; font-size: 16px; width: 100%; box-sizing: border-box; min-width: 0; padding: 9px 11px;
  border: 1px solid var(--border-strong); border-radius: 10px; background: var(--panel); color: var(--text); }
.wk input[type=time] { font-size: 24px; font-weight: 700; width: auto; align-self: flex-start; }
.wk-check { display: flex; align-items: flex-start; gap: 9px; font-size: 14px; }
.wk-check input { margin: 3px 0 0; accent-color: var(--accent); }
.wk-two { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; }
.wk details summary { cursor: pointer; font-size: 13.5px; font-weight: 600; margin-bottom: 10px; }
.wk-inside { display: flex; flex-direction: column; gap: 12px; }
.wk-note { padding: 9px 12px; border-radius: 10px; background: var(--warn-soft); font-size: 13.5px; line-height: 1.45; }
.wk-error { color: var(--danger) !important; }
.wk :focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }`;

  function make(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(props)) {
      if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else if (value === true) node.setAttribute(key, "");
      else if (value !== false && value != null) node.setAttribute(key, value);
    }
    node.append(...children.filter((c) => c != null));
    return node;
  }

  function daysText(days) {
    const all = (days || []).join("");
    if (!all) return "";
    if (all === "0123456") return "Every day";
    if (all === "01234") return "Weekdays";
    if (all === "56") return "Weekends";
    return days.map((d) => DAYS[d][0]).join(", ");
  }

  const clockText = (hhmm) => {
    const [h, m] = hhmm.split(":").map(Number);
    return new Date(2026, 0, 1, h, m).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  };

  function dayText(item) {
    const at = new Date(`${item.date}T${item.clock}`);
    const today = new Date();
    const days = Math.round((new Date(at).setHours(0, 0, 0, 0) - today.setHours(0, 0, 0, 0)) / 86400000);
    return days === 0 ? "today" : days === 1 ? "tomorrow" : at.toLocaleDateString([], { weekday: "long", month: "short", day: "numeric" });
  }

  function about(item) {
    const state = { calling: "Calling now", checking: "Asks once more soon", snoozed: "Snoozed" }[item.state];
    const day = dayText(item);
    return [state, item.days.length ? `${daysText(item.days)}, next ${day}` : day[0].toUpperCase() + day.slice(1),
      item.where === "both" ? "" : `on the ${item.where} only`, item.snooze ? "" : "no snooze"].filter(Boolean).join(" · ");
  }

  /* The list in `box`, or the form (`add`: at once a new one). `said(text)`: a short message. */
  function mount(box, { go, said }) {
    if (!document.getElementById("wk-style")) document.head.append(make("style", { id: "wk-style" }, STYLE));
    let view = { items: [], usual: null, phones: 0 };
    let editing = false;
    const root = make("div", { class: "wk" });
    box.replaceChildren(root);

    const ask = async (what, id = "", fields = {}) => {
      try {
        return (await go(what, id, fields)) || { ok: false, error: "That didn't work." };
      } catch (error) {
        return { ok: false, error: "Can't reach your computer right now." };
      }
    };

    async function refresh() {
      const got = await ask("list");
      if (got.ok) view = got;
      if (!editing) list(got.ok ? "" : got.error);
    }

    function row(item) {
      const act = (what) => async (e) => {
        e.currentTarget.disabled = true;
        const got = await ask(what, item.id);
        if (got.said || got.error) said(got.said || got.error);
        refresh();
      };
      const name = `${clockText(item.clock)}${item.text ? `, ${item.text}` : ""}`;
      const button = (text, run, primary) => make("button", { class: `wk-btn${primary ? " primary" : ""}`, type: "button", "aria-label": `${text}: ${name}`, onclick: run }, text);
      const calling = item.state === "calling";
      return make("div", { class: "wk-row", "data-calling": calling },
        make("span", { class: "wk-clock" }, clockText(item.clock)),
        make("span", { class: "wk-about" }, make("span", {}, item.text || (item.then.length ? `Then: ${item.then.join("; ")}` : "Wake-up call")), make("small", {}, about(item))),
        make("span", { class: "wk-buttons" }, calling ? button("I'm up", act("up"), true) : null, button("Change", () => form(item)),
          item.days.length ? button("Skip once", act("skip")) : null, button("Delete", act("cancel"))));
    }

    function list(error = "") {
      editing = false;
      root.replaceChildren(
        make("p", {}, "Abdoh rings and speaks, a little louder each time, until you say “I'm up”. By voice: “wake me up at 7 every weekday”."),
        error ? make("p", { class: "wk-error", role: "alert" }, error) : null,
        ...view.items.map(row),
        make("div", { class: "wk-buttons" }, make("button", { class: "wk-btn primary", type: "button", onclick: () => form(null) }, "Add a wake-up call")));
    }

    function form(item) {
      editing = true;
      const now = item || { clock: "07:00", days: [], then: view.usual || [], where: "both", snooze: true, check: false, give_up: 30, pause: 60, text: "", awake: false };
      const clock = make("input", { type: "time", value: now.clock, required: true, "aria-label": "When" });
      const chosen = new Set(now.days);
      const days = DAYS.map(([short, long], i) => make("button", { class: "wk-day", type: "button", "aria-label": long, "aria-pressed": String(chosen.has(i)), onclick: (e) => {
        if (chosen.has(i)) chosen.delete(i); else chosen.add(i);
        e.currentTarget.setAttribute("aria-pressed", String(chosen.has(i)));
      } }, short));
      const then = make("input", { value: now.then.join("; "), maxlength: 600, placeholder: "e.g. play lofi music; the weather", "aria-label": "Once you're up" });
      const steps = () => then.value.split(";").map((s) => s.trim()).filter(Boolean);
      const ideas = IDEAS.map((text) => make("button", { class: "wk-idea", type: "button", onclick: () => {
        const has = steps();
        then.value = (has.includes(text) ? has.filter((s) => s !== text) : [...has, text]).join("; ");
        mark();
      } }, text));
      const mark = () => ideas.forEach((b, i) => b.setAttribute("aria-pressed", String(steps().includes(IDEAS[i]))));
      then.addEventListener("input", mark);
      mark();
      const what = make("input", { value: now.text, maxlength: 200, placeholder: "Getting up", "aria-label": "What it's for" });
      const pick = (options, value, label) => {
        const node = make("select", { "aria-label": label }, ...options.map(([v, text]) => make("option", { value: v }, text)));
        if (!options.some(([v]) => String(v) === String(value))) node.append(make("option", { value }, String(value)));
        node.value = String(value);
        return node;
      };
      const where = pick([["both", "Computer and phone"], ["computer", "Computer"], ["phone", "Phone"]], now.where, "Where it calls");
      const giveUp = pick([[10, "After 10 minutes"], [30, "After 30 minutes"], [60, "After an hour"], [120, "After 2 hours"]], now.give_up, "It gives up");
      const pause = pick([[30, "30 seconds"], [60, "1 minute"], [120, "2 minutes"], [300, "5 minutes"]], now.pause, "Between two calls");
      const check = (on, text) => {
        const input = make("input", { type: "checkbox", checked: on });
        return { input, row: make("label", { class: "wk-check" }, input, make("span", {}, text)) };
      };
      const sure = check(now.check, "Make sure I'm up: ask once more after five minutes");
      const snooze = check(now.snooze, "I may snooze (“ten more minutes”)");
      const awake = check(now.awake, "Keep this computer awake until then");
      const wrong = make("p", { class: "wk-error", role: "alert", hidden: true });
      const field = (label, ...nodes) => make("div", { class: "wk-field", role: "group", "aria-label": label }, make("b", {}, label), ...nodes);
      const save = make("button", { class: "wk-btn primary", type: "button", onclick: async () => {
        wrong.hidden = true;
        if (!clock.value) { wrong.textContent = "Choose a time."; wrong.hidden = false; clock.focus(); return; }
        save.disabled = true;
        const fields = { days: [...chosen], then: steps(), text: what.value.trim(), where: where.value, give_up: Number(giveUp.value),
          pause: Number(pause.value), snooze: snooze.input.checked, check: sure.input.checked, awake: awake.input.checked };
        // the same clock and days: its next time stays as it is (one that was skipped, say)
        if (!item || clock.value !== item.clock || [...chosen].sort().join() !== item.days.join()) fields.clock = clock.value;
        else delete fields.days;
        const got = await ask("save", item ? item.id : "", fields);
        save.disabled = false;
        if (!got.ok) { wrong.textContent = got.error || "That didn't work."; wrong.hidden = false; return; }
        saved(got);
      } }, "Save");
      root.replaceChildren(
        clock, field("Repeat (none: only once)", make("div", { class: "wk-days" }, ...days)),
        field("Once you're up, Abdoh does this", then, make("div", { class: "wk-ideas" }, ...ideas)),
        sure.row, snooze.row,
        make("details", { open: !!item && (!!now.text || now.where !== "both" || now.give_up !== 30 || now.pause !== 60 || now.awake) }, make("summary", {}, "More"),
          make("div", { class: "wk-inside" }, field("What it's for", what),
            make("div", { class: "wk-two" }, field("Where it calls", where), field("Between two calls", pause), field("It gives up", giveUp)), awake.row)),
        wrong, make("div", { class: "wk-buttons" }, save, make("button", { class: "wk-btn", type: "button", onclick: () => { editing = false; refresh(); } }, "Back")));
    }

    /* Saved: what could keep it from being heard, and the offer to keep the computer awake. */
    async function saved(got) {
      said(got.said);
      editing = false;
      await refresh();
      const notes = (got.notes || []).map((text) => make("div", { class: "wk-note" }, text));
      if (got.sleeps) {
        const stay = make("button", { class: "wk-btn primary", type: "button", onclick: async () => {
          stay.disabled = true;
          const done = await ask("save", got.id, { awake: true });
          if (done.ok) offer.replaceChildren("This computer stays awake until then. Leave its lid open.");
          else { stay.disabled = false; said(done.error); }
        } }, "Keep it awake");
        const offer = make("div", { class: "wk-note" }, "It would sleep before then. ", stay);
        notes.push(offer);
      }
      root.prepend(...notes);
    }

    refresh();
    return { refresh, add: () => form(null) };
  }

  return { mount, clockText, daysText };
})();
