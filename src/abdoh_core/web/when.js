/* Choosing a day, or a day and a time, the same in both apps: a line you type in as you'd say it
   ("tomorrow 9", "fri 14:30", "3 jan 5pm", "in 2 hours", "morgen 18 Uhr"), what it understood in
   words, and under it the usual picks, a month to click and the time of day to slide.

   const field = When.field({ value, min, max, day: true (no time), inline: true (always open, for
     a dialog), quick: false, past: true (a day without its year is behind us), early and late:
     what's said about one before min and after max, label, placeholder, cls });
   field.value is what a browser's own field would hold ("2027-01-03T09:00", "2027-01-03", or "");
   field.wrong is true while the words make no sense. "input" and "change" events like any field.
   The words are read by read(), which the tests use too; a misspelled one is taken for the word
   it's closest to. What read() can't make out, the app's quick AI may (When.helper, set by the
   app: {on: () => whether the user wants that, ask: async (text, {now, day, past}) => value or
   ""}): on Enter, or when the field is asked for its value and has none. */
"use strict";

const When = (() => {
  const two = (n) => String(n).padStart(2, "0");
  const iso = (d, day) => `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}${day ? "" : `T${two(d.getHours())}:${two(d.getMinutes())}`}`;
  const parse = (value) => {
    const m = String(value || "").match(/^(\d{4})-(\d\d)-(\d\d)(?:[T ](\d\d):(\d\d))?/);
    return m ? new Date(+m[1], m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0)) : null;
  };
  const plus = (d, days) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + days, d.getHours(), d.getMinutes());

  /* ---------- reading what's typed ---------- */

  const DAYS = [["sun", "so"], ["mon", "mo"], ["tue", "di"], ["wed", "mi"], ["thu", "do"], ["fri", "fr"], ["sat", "sa"]];
  const LONG_DAYS = ["sunday sonntag", "monday montag", "tuesday tues dienstag", "wednesday mittwoch", "thursday thur thurs donnerstag", "friday freitag", "saturday samstag"];
  const MONTHS = ["january januar jan jän", "february februar feb", "march märz maerz mar mär mrz", "april apr", "may mai", "june juni jun", "july juli jul", "august aug", "september sept sep", "october oktober oct okt", "november nov", "december dezember dec dez"];
  const dayOf = (w) => DAYS.findIndex((names, i) => names.includes(w) || LONG_DAYS[i].split(" ").includes(w));
  const monthOf = (w) => MONTHS.findIndex((names) => names.split(" ").includes(w));
  const AWAY = { today: 0, heute: 0, tomorrow: 1, tmrw: 1, tmr: 1, morgen: 1, "übermorgen": 2, uebermorgen: 2, yesterday: -1, gestern: -1 };
  const TIMES = { noon: 12, midday: 12, mittag: 12, mittags: 12, midnight: 0, mitternacht: 0, morning: 9, "früh": 9, afternoon: 15, nachmittag: 15, evening: 19, abend: 19, tonight: 20, night: 21, nacht: 21 };
  const UNITS = { m: 1, min: 1, mins: 1, minute: 1, minutes: 1, minuten: 1, h: 60, hr: 60, hrs: 60, hour: 60, hours: 60, stunde: 60, stunden: 60, d: 1440, day: 1440, days: 1440, tag: 1440, tage: 1440, tagen: 1440, week: 10080, weeks: 10080, woche: 10080, wochen: 10080 };
  const FILLER = new Set(["at", "on", "um", "am", "den", "the", "of", "next", "this", "coming", "by", "uhr", "and", "und", "in", "nächsten", "nächste", "nächster", "please", "pls", "bitte", "about", "around", "ca", "gegen", "circa"]);

  /* Misspelled words ("tomorow", "firday", "huors"): each becomes the known word it's closest to,
     when there's only one and the words begin alike. Short ones stay: too many are close. */
  const SAME = { half: 1, halben: 1, halbe: 1, eine: 1, einer: 1, einem: 1 };
  const KNOWN = [...new Set([...DAYS.flat(), ...LONG_DAYS.join(" ").split(" "), ...MONTHS.join(" ").split(" "), ...Object.keys(AWAY), ...Object.keys(TIMES), ...Object.keys(UNITS), ...FILLER, ...Object.keys(SAME)])];
  const means = (w) => (w in SAME ? w : FILLER.has(w) ? "" : [dayOf(w), monthOf(w), AWAY[w], TIMES[w], UNITS[w]].join());
  function apart(a, b) {  // letters to change, add, drop or swap
    const rows = [Array.from({ length: b.length + 1 }, (_, j) => j)];
    for (let i = 1; i <= a.length; i++) {
      rows.push([i]);
      for (let j = 1; j <= b.length; j++) {
        let least = Math.min(rows[i - 1][j] + 1, rows[i][j - 1] + 1, rows[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
        if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) least = Math.min(least, rows[i - 2][j - 2] + 1);
        rows[i].push(least);
      }
    }
    return rows[a.length][b.length];
  }
  function mend(word) {
    if (word.length < 4 || KNOWN.includes(word)) return word;
    let best = [], least = word.length > 5 ? 2 : 1;
    for (const known of KNOWN) {
      if (known.length < 3 || !(known[0] === word[0] || (known[0] === word[1] && known[1] === word[0]))) continue;
      const far = apart(word, known);
      if (far > least) continue;
      if (far < least) best = [];
      least = far;
      best.push(known);
    }
    return new Set(best.map(means)).size === 1 ? best[0] : word;
  }

  /* The Date meant by `text`, or null. `now` and `base` (what's chosen now: its time is kept when
     only a day is said) are Dates. `past`: a day without its year may be behind us. */
  function read(text, { now = new Date(), base = null, day = false, past = false, monthFirst = false } = {}) {
    let s = ` ${String(text || "").toLowerCase().replace(/[,;]/g, " ").replace(/(\d)(st|nd|rd|th)\b/g, "$1").replace(/[a-zäöüß]+/g, mend).trim()} `;
    if (!s.trim()) return null;
    let y = null, mo = null, d = null, h = null, mi = 0, sure = false;  // sure: the half of the day is known
    const take = (pattern, use) => { const m = s.match(pattern); if (!m || use(m) === false) return false; s = `${s.slice(0, m.index)} ${s.slice(m.index + m[0].length)}`; return true; };

    // from now: "in 2 hours", "in 1h 30m", "in einer Stunde"
    const from = s.match(/^ in (.+)$/);
    if (from) {
      let minutes = 0, left = from[1].replace(/\b(an?|one|einer?|einem)\b/g, "1").replace(/\bhalf 1 hour\b|\b1 halben? stunde\b/g, "30 min");
      left = left.replace(/(\d+(?:[.,]\d+)?)\s*([a-zäöü]+)/g, (all, n, unit) => { if (!(unit in UNITS)) return all; minutes += parseFloat(n.replace(",", ".")) * UNITS[unit]; return ""; });
      if (minutes && !left.replace(/\b(and|und)\b/g, "").trim()) {
        const at = new Date(now.getTime() + minutes * 60000);
        at.setSeconds(0, 0);
        return at;
      }
    }

    // the day
    take(/\b(\d{4})-(\d{1,2})-(\d{1,2})(?:t(?=\d))?/, (m) => { [y, mo, d] = [+m[1], m[2] - 1, +m[3]]; })
      || take(/(?<![\d:.])(\d{1,2})\.(\d{1,2})\.(\d{4}|\d{2}(?!\s*[:\d]))?(?=\s)/, (m) => { if (m[2] > 12) return false; [d, mo, y] = [+m[1], m[2] - 1, m[3] ? +m[3] : null]; })
      || take(/(?<![\d:.])(\d{1,2})\/(\d{1,2})(?:\/(\d{4}|\d{2}))?(?=\s)/, (m) => {
        const first = monthFirst ? +m[1] <= 12 : +m[2] > 12;
        [d, mo, y] = first ? [+m[2], m[1] - 1, m[3] ? +m[3] : null] : [+m[1], m[2] - 1, m[3] ? +m[3] : null];
      })
      || take(/\b(\d{1,2})\.?\s*([a-zäöü]{3,})\.?(?:\s+(\d{4}))?(?=\s)/, (m) => { const n = monthOf(m[2]); if (n < 0) return false; [d, mo, y] = [+m[1], n, m[3] ? +m[3] : null]; })
      || take(/\s([a-zäöü]{3,})\.?\s+(\d{1,2})(?![\d:.]|\s*(?:am|pm|uhr|h)\b)(?:\s+(\d{4}))?(?=\s)/, (m) => { const n = monthOf(m[1]); if (n < 0) return false; [d, mo, y] = [+m[2], n, m[3] ? +m[3] : null]; });
    if (y !== null && y < 100) y += 2000;

    // the time
    const time = (hour, minute, half) => {
      if (half) { if (hour < 1 || hour > 12) return false; hour = (hour % 12) + (half[0] === "p" ? 12 : 0); }
      if (hour > 24 || minute > 59 || (hour === 24 && minute)) return false;
      [h, mi, sure] = [hour % 24, minute, Boolean(half)];
      return true;
    };
    if (!day) {
      take(/(?<!\d)(\d{1,2})[:.](\d{2})\s*([ap])?\.?(?:m\b\.?)?(?=\s|uhr)/, (m) => time(+m[1], +m[2], m[3]) && (sure = true))
        || take(/(?<!\d)(\d{1,2})\s*([ap])\.?m?\b\.?/, (m) => time(+m[1], 0, m[2]))
        || take(/(?<!\d)(\d{1,2})\s*(?:h|uhr)\s*(\d{2})?(?=\s)/, (m) => time(+m[1], +(m[2] || 0)) && (sure = true))
        || take(/\s(\d{1,2})(\d{2})(?=\s)/, (m) => time(+m[1], +m[2]) && (sure = true))
        || take(/\s(\d{1,2})(?=\s)/, (m) => { if (!time(+m[1], 0)) return false; sure = m[1].length > 1; });
    }

    // words
    let away = null, weekday = -1, part = null;
    for (const word of s.split(/\s+/).filter(Boolean)) {
      const w = word.replace(/\.$/, "");
      if (w in AWAY && !(w === "morgen" && away !== null)) away = AWAY[w];
      else if (w === "morgen") part = 9;
      else if (w in TIMES && !day) { part = TIMES[w]; if (w === "tonight" && away === null) away = 0; }
      else if (dayOf(w) >= 0) weekday = dayOf(w);
      else if (!FILLER.has(w)) return null;
    }
    if (part !== null) {
      if (h === null) { h = part; sure = true; } else if (!sure && part >= 12 && h < 12) { h += 12; sure = true; } else sure = true;
    }

    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    let on = null;
    if (d !== null) {
      const make = (year) => { const at = new Date(year, mo, d); return at.getMonth() === mo && at.getDate() === d ? at : null; };
      on = make(y === null ? now.getFullYear() : y) || (y === null ? make(now.getFullYear() + 1) : null);
      if (!on) return null;
      if (y === null && !past && on < today) on = make(now.getFullYear() + 1) || on;
      if (y === null && past && on > today) on = make(now.getFullYear() - 1) || on;
    } else if (away !== null) on = plus(today, away);
    else if (weekday >= 0) {
      const ahead = (weekday - today.getDay() + 7) % 7;
      on = plus(today, past ? ahead - (ahead ? 7 : 0) : ahead);
      if (!past && !ahead && (day || h === null || new Date(on.getFullYear(), on.getMonth(), on.getDate(), h, mi) <= now)) on = plus(on, 7);
    }
    if (day) return on;
    if (!on && h === null) return null;
    if (!on) {  // only a time: the next time it's that late ("5" in the afternoon: five in the evening)
      for (const hour of sure || h > 11 || !h ? [h] : [h, h + 12]) {
        const at = new Date(today.getFullYear(), today.getMonth(), today.getDate(), hour, mi);
        if (at > now) return at;
      }
      const at = plus(today, 1);
      at.setHours(h, mi);
      return at;
    }
    if (h === null) [h, mi] = base ? [base.getHours(), base.getMinutes()] : [9, 0];
    return new Date(on.getFullYear(), on.getMonth(), on.getDate(), h, mi);
  }

  /* ---------- saying it ---------- */

  const halves = () => { try { return Boolean(new Intl.DateTimeFormat([], { hour: "numeric" }).resolvedOptions().hour12); } catch (e) { return false; } };
  const clock = (d) => (halves() ? d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" }) : `${two(d.getHours())}:${two(d.getMinutes())}`);
  const dayWords = (d, now = new Date()) => d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", ...(d.getFullYear() === now.getFullYear() ? {} : { year: "numeric" }) }).replace(",", "");
  const words = (d, day) => (day ? dayWords(d) : `${dayWords(d)}, ${clock(d)}`);
  function away(d, day) {
    const now = new Date(), days = Math.round((new Date(d.getFullYear(), d.getMonth(), d.getDate()) - new Date(now.getFullYear(), now.getMonth(), now.getDate())) / 86400000);
    const name = days === 0 ? "today" : days === 1 ? "tomorrow" : days === -1 ? "yesterday" : days > 0 ? `in ${days} days` : `${-days} days ago`;
    if (day || days) return name;
    const minutes = Math.round((d - now) / 60000);
    return minutes < 1 ? "now" : minutes < 60 ? `in ${minutes} min` : `today, in ${Math.floor(minutes / 60)} h${minutes % 60 ? ` ${minutes % 60} min` : ""}`;
  }

  /* ---------- the field ---------- */

  const STYLE = `
.when { display: grid; gap: 6px; min-width: 0; }
.when .when-text { width: 100%; box-sizing: border-box; }
.when-note { color: var(--muted); font-size: 12.5px; padding-left: 4px; }
.when-note button { padding: 0; border: 0; background: none; color: var(--accent-text, var(--accent)); font: inherit; text-decoration: underline; cursor: pointer; }
.when.wrong .when-note { color: var(--danger, var(--red, #c0392b)); }
.when-panel { box-sizing: border-box; color: var(--text); font-size: 14px; user-select: none; -webkit-user-select: none; }
.when-panel.floats { position: fixed; inset: auto; margin: 0; width: 316px; max-width: calc(100vw - 16px); max-height: calc(100vh - 16px); overflow-y: auto; padding: 14px; border: 0; border-radius: calc(20px * var(--round, 1)); background: var(--panel); box-shadow: 0 0 0 1px var(--border), 0 18px 44px rgba(0, 0, 0, .3); }
.when.inline .when-panel { max-width: 340px; width: 100%; margin: 6px auto 0; }
.when-panel button { border: 0; background: none; color: inherit; font: inherit; cursor: pointer; }
.when-quick { display: flex; gap: 5px; margin-bottom: 12px; }
.when-panel .when-pick { flex: 1 1 auto; padding: 6px 4px; white-space: nowrap; border-radius: calc(999px * var(--round, 1)); background: color-mix(in srgb, var(--text) 7%, transparent); font-size: 13px; font-weight: 550; }
.when-head, .when-time { display: flex; align-items: center; justify-content: space-between; }
.when-head b { font-size: 14px; font-weight: 650; }
.when-panel .when-move { width: 34px; height: 34px; border-radius: 50%; font-size: 19px; line-height: 1; }
.when-names, .when-days { display: grid; grid-template-columns: repeat(7, 1fr); justify-items: center; }
.when-names { margin: 4px 0 2px; color: var(--muted); font-size: 11.5px; font-weight: 600; }
.when-panel .when-day { width: 36px; height: 36px; padding: 0; border-radius: 50%; font-variant-numeric: tabular-nums; }
.when-panel .when-day.other { color: var(--muted); opacity: .6; }
.when-panel .when-day.today { box-shadow: inset 0 0 0 1.5px var(--accent); }
.when-panel .when-day:disabled { opacity: .3; cursor: default; }
.when-panel button:hover:not(:disabled) { background: color-mix(in srgb, var(--text) 13%, transparent); }
.when-panel button:focus-visible, .when-slide:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }
.when-panel .when-day.on, .when-panel .when-day.on:hover, .when-panel .when-done, .when-panel .when-done:hover { background: var(--accent); color: var(--on-accent, #fff); opacity: 1; font-weight: 650; }
.when-time { margin-top: 10px; padding-top: 10px; border-top: 1px solid var(--border); }
.when-time b { font-size: 22px; font-weight: 650; font-variant-numeric: tabular-nums; }
.when-panel .when-slide { flex: none; -webkit-appearance: none; appearance: none; display: block; width: 100%; min-width: 0; max-width: none; height: 28px; margin: 2px 0 0; padding: 0; border: 0; background: none; cursor: pointer; touch-action: none; }
.when-slide::-webkit-slider-runnable-track { height: 6px; border-radius: 3px; background: linear-gradient(to right, var(--accent) var(--at, 0%), color-mix(in srgb, var(--text) 14%, transparent) var(--at, 0%)); }
.when-slide::-webkit-slider-thumb { -webkit-appearance: none; width: 22px; height: 22px; margin-top: -8px; border: 3px solid var(--panel); border-radius: 50%; background: var(--accent); box-shadow: 0 1px 4px rgba(0, 0, 0, .35); }
.when-panel .when-done { width: 100%; height: 38px; margin-top: 10px; border-radius: calc(999px * var(--round, 1)); font-weight: 600; }
@media (pointer: coarse) { .when-panel .when-day { width: 42px; height: 40px; border-radius: 14px; } .when-panel .when-pick { padding: 9px 4px; } }`;

  const make = (tag, className, text = "") => Object.assign(document.createElement(tag), { className, textContent: text });
  function button(className, text, label, run) {
    const node = make("button", className, text);
    node.type = "button";
    if (label) node.setAttribute("aria-label", label);
    node.addEventListener("click", run);
    return node;
  }
  const STEP = 15;  // minutes on the slider

  function field({ value = "", min = "", max = "", day = false, inline = false, quick = true, past = false, label = "When", placeholder = "", cls = "", early = "That's already over.", late = "That's too late." } = {}) {
    if (!document.getElementById("when-css")) document.head.append(Object.assign(make("style", ""), { id: "when-css", textContent: STYLE }));
    const node = make("div", `when${inline ? " inline" : ""}`);
    const input = Object.assign(make("input", `${cls} when-text`), { type: "text", placeholder: placeholder || (day ? "3 Jan, Monday…" : "tomorrow 9, fri 14:30…"), autocomplete: "off", spellcheck: false });
    input.setAttribute("aria-label", label);
    const note = make("small", "when-note");
    note.setAttribute("role", "status");
    const panel = make("div", "when-panel");
    panel.setAttribute("role", "group");
    panel.setAttribute("aria-label", "Pick it");
    let asking = "", unclear = "";  // what the AI is reading now, and what it couldn't
    const helps = () => Boolean(When.helper && When.helper.on());
    let at = null, wrong = false, month = null, told = "", watch = null;
    const outside = (d) => { const v = iso(d, day); return (min && v < min) || (max && v > max); };
    const tell = (kind) => node.dispatchEvent(new Event(kind, { bubbles: true }));
    const change = () => { const now = node.value; if (now !== told) { told = now; tell("change"); } };

    /* `typed`: the words stay as they are while you type. */
    function set(d, typed = false) {
      asking = "";
      at = d;
      wrong = Boolean(d && outside(d));
      if (d) month = new Date(d.getFullYear(), d.getMonth(), 1);
      if (!typed) input.value = d ? words(d, day) : "";
      draw();
    }
    function draw() {
      node.classList.toggle("wrong", wrong);
      const said = input.value.trim();
      note.textContent = asking ? "Working out what you mean…" : !at ? (wrong ? `Try “${day ? "3 Jan" : "tomorrow 9"}” or “${day ? "monday" : "3 Jan 14:30"}”.` : "")
        : wrong ? (min && iso(at, day) < min ? early : late) : input.value === words(at, day) ? away(at, day).replace(/^./, (c) => c.toUpperCase()) : `${words(at, day)} (${away(at, day)})`;
      if (!at && wrong && !asking && helps() && said !== unclear) {
        const more = button("", "ask the AI", "", () => { help(); input.focus(); });
        note.replaceChildren("Not clear yet. Press Enter to ", more, " what you mean.");
      }
      note.hidden = !note.textContent;
      if (inline || panel.isConnected) fill();
    }
    /* The app's AI reads what read() couldn't. What you type or pick meanwhile counts more. */
    async function help() {
      const said = input.value.trim();
      if (at || !said || asking || said === unclear || !helps()) return;
      asking = said;
      wrong = false;
      draw();
      let value = "";
      try { value = await When.helper.ask(said, { now: iso(new Date()), day, past }); } catch (e) { /* as if it wasn't clear */ }
      if (asking !== said) return;
      asking = "";
      const d = parse(value);
      if (d) { set(d, true); tell("input"); if (inline) change(); return; }
      unclear = said;
      wrong = true;
      draw();
    }
    const choose = (d) => { set(d); tell("input"); if (inline) change(); };

    function picks() {
      const now = new Date(), hour = (d, h) => new Date(d.getFullYear(), d.getMonth(), d.getDate(), h);
      const monday = plus(now, ((8 - now.getDay()) % 7) || 7);
      const all = day ? [["Today", now], ["Tomorrow", plus(now, 1)], ["Monday", monday]]
        : [["In an hour", new Date(Math.ceil((now.getTime() + 3600000) / 300000) * 300000)], ["Tonight", hour(now, 20)], ["Tomorrow", hour(plus(now, 1), 9)], ["Monday", hour(monday, 9)]];
      return all.filter(([, d]) => !outside(d) && (day || d > now));
    }

    let dayGrid, title, slider, big;
    function build() {
      const head = make("div", "when-head");
      const move = (by) => () => { month = new Date(month.getFullYear(), month.getMonth() + by, 1); fill(); };
      title = make("b", "");
      title.setAttribute("aria-live", "polite");
      head.append(button("when-move", "‹", "The month before", move(-1)), title, button("when-move", "›", "The next month", move(1)));
      const names = make("div", "when-names");
      names.append(...["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"].map((n) => make("span", "", n)));
      dayGrid = make("div", "when-days");
      if (quick) {
        const row = make("div", "when-quick");
        row.append(...picks().map(([name, d]) => button("when-pick", name, `${name}: ${words(d, day)}`, () => { choose(d); if (!inline && day) close(); })));
        panel.append(row);
      }
      panel.append(head, names, dayGrid);
      if (!day) {
        const line = make("div", "when-time");
        big = make("b", "");
        const step = (by) => () => choose(new Date((at || start()).getTime() + by * 60000));
        line.append(button("when-move", "−", "Five minutes earlier", step(-5)), big, button("when-move", "+", "Five minutes later", step(5)));
        slider = Object.assign(make("input", "when-slide"), { type: "range", min: 0, max: 1440 - STEP, step: STEP });
        slider.setAttribute("aria-label", "Time of day");
        slider.addEventListener("input", (e) => {
          e.stopPropagation();
          const d = new Date(at || start());
          d.setHours(0, Number(slider.value), 0, 0);
          choose(d);
        });
        for (const kind of ["change", "touchstart"]) slider.addEventListener(kind, (e) => e.stopPropagation(), { passive: true });  // (a phone's sheet moves with a finger)
        panel.append(line, slider);
      }
      if (!inline) panel.append(button("when-done", "Done", "", () => { close(); }));
    }
    /* Where picking starts when nothing is chosen: nine o'clock tomorrow. */
    const start = () => { const d = plus(new Date(), 1); d.setHours(9, 0, 0, 0); return d; };

    function fill() {
      if (!dayGrid) build();
      const now = new Date();
      if (!month) month = new Date(now.getFullYear(), now.getMonth(), 1);
      title.textContent = month.toLocaleDateString("en-GB", { month: "long", year: "numeric" });
      const first = plus(month, -((month.getDay() + 6) % 7));
      const had = dayGrid.contains(document.activeElement) ? document.activeElement.dataset.day : "";
      dayGrid.replaceChildren(...Array.from({ length: 42 }, (_, i) => {
        const d = plus(first, i), id = iso(d, true);
        const one = button(`when-day${d.getMonth() === month.getMonth() ? "" : " other"}${id === iso(now, true) ? " today" : ""}${at && id === iso(at, true) ? " on" : ""}`, String(d.getDate()),
          d.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" }), () => {
            const from = at || start();
            choose(new Date(d.getFullYear(), d.getMonth(), d.getDate(), day ? 0 : from.getHours(), day ? 0 : from.getMinutes()));
            if (!inline && day) close();
          });
        one.dataset.day = id;
        one.disabled = Boolean((min && id < min.slice(0, 10)) || (max && id > max.slice(0, 10)));
        if (at && id === iso(at, true)) one.setAttribute("aria-current", "date");
        return one;
      }));
      if (had) { const again = dayGrid.querySelector(`[data-day="${had}"]`); if (again) again.focus(); }
      if (!day) {
        const shown = at || start();
        big.textContent = clock(shown);
        slider.value = String(shown.getHours() * 60 + shown.getMinutes());
        slider.setAttribute("aria-valuetext", clock(shown));
        slider.style.setProperty("--at", `${(100 * (shown.getHours() * 60 + shown.getMinutes())) / (1440 - STEP)}%`);
      }
    }

    function place() {
      const box = input.getBoundingClientRect();
      if (!input.isConnected || !box.width) return close();
      const { offsetWidth: wide, offsetHeight: tall } = panel, under = box.bottom + 8;
      const top = under + tall <= innerHeight - 8 ? under : box.top - 8 - tall;
      panel.style.left = `${Math.max(8, Math.min(box.left, innerWidth - wide - 8))}px`;
      panel.style.top = `${Math.max(8, Math.min(top, innerHeight - tall - 8))}px`;
    }
    const outsideClick = (e) => { if (!panel.contains(e.target) && !node.contains(e.target)) close(); };
    function open() {
      if (inline || panel.isConnected || input.disabled) return;
      if (day || !quick) { /* its picks don't grow old */ } else { panel.replaceChildren(); dayGrid = null; }
      panel.popover = "manual";  // above every dialog, cut off by none
      panel.classList.add("floats");
      document.body.append(panel);
      panel.showPopover();
      fill();
      place();
      addEventListener("pointerdown", outsideClick, true);
      addEventListener("scroll", place, true);
      addEventListener("resize", place);
      watch = new MutationObserver(() => { if (!input.isConnected) close(); });
      watch.observe(document.body, { childList: true, subtree: true });
    }
    function close() {
      if (inline || !panel.isConnected) return;
      watch.disconnect();
      removeEventListener("pointerdown", outsideClick, true);
      removeEventListener("scroll", place, true);
      removeEventListener("resize", place);
      panel.remove();
      settle();
    }
    /* What was typed, written out as it's understood. */
    function settle() {
      if (at && !wrong) { input.value = words(at, day); draw(); }
      change();
    }

    input.addEventListener("input", (e) => {
      e.stopPropagation();
      const said = input.value.trim();
      const d = said ? read(said, { base: at || parse(told), day, past, monthFirst: navigator.language === "en-US" }) : null;
      set(d, true);
      if (said && !d) { wrong = true; draw(); }
      tell("input");
    });
    input.addEventListener("change", (e) => e.stopPropagation());
    input.addEventListener("focus", () => { input.select(); open(); });
    input.addEventListener("click", open);
    input.addEventListener("blur", (e) => { if (!panel.contains(e.relatedTarget)) { if (inline) settle(); else if (!panel.matches(":hover")) close(); } });
    for (const part of [input, panel]) part.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !inline && panel.isConnected) { e.preventDefault(); e.stopPropagation(); close(); input.blur(); }
      if (e.key === "Enter" && part === input) { if (!at && helps()) { e.preventDefault(); help(); return; } settle(); close(); }
      if ((e.key === "ArrowDown" || e.key === "ArrowUp") && part === input && at) { e.preventDefault(); choose(plus(at, e.key === "ArrowDown" ? 1 : -1)); }
    });

    Object.defineProperties(node, {
      value: { get: () => (at && !wrong ? iso(at, day) : ""), set: (v) => { set(parse(v)); told = node.value; } },
      min: { get: () => min, set: (v) => { min = v || ""; if (at) set(at); } },
      max: { get: () => max, set: (v) => { max = v || ""; if (at) set(at); } },
      wrong: { get: () => wrong },
      focus: { value: () => { input.focus(); help(); } },
    });
    node.append(input, note);
    if (inline) node.append(panel);
    node.value = value;
    return node;
  }

  return { read, field, iso, helper: null };
})();

if (typeof window !== "undefined") window.When = When;
if (typeof module !== "undefined") module.exports = When;
