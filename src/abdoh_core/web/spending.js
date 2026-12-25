/* The Spending page, in Codoh's window and its phone app: what the tokens of each plan are worth
   at API prices, for the last 24 hours, 7 days and 30 days, or the days you pick (codoh/engine/spending.py).

   CodohSpending.panel({ load, pay }): `load(days)` asks for the numbers (`days`: [from, to], or none), `pay(account, price)` keeps
   what a plan costs a month (none on the phone). Gives { node, stop }. */
"use strict";
window.CodohSpending = (() => {
  const SPANS = [["day", "24 hours"], ["week", "7 days"], ["month", "30 days"], ["custom", "Custom"]];
  const ORDER = ["claude", "chatgpt", "gemini", "openrouter"];  // of the parts of a bar, always
  const SPAN = "codoh.spending.span", OPEN = "codoh.spending.open", DAYS = "codoh.spending.days";
  const STYLE = `
.sp { display: grid; gap: 14px; color: var(--text); font-size: 13.5px; }
.sp-seg { display: inline-flex; justify-self: start; padding: 3px; gap: 2px; border-radius: 999px; background: var(--field, var(--panel-2)); }
.sp-body { display: grid; gap: 14px; min-width: 0; }
.sp-pick { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; color: var(--muted); }
.sp-pick[hidden] { display: none; }
.sp-pick label { display: inline-flex; align-items: center; gap: 6px; }
.sp-pick input, .sp-pick button { padding: 7px 12px; border: 0; border-radius: 12px; background: var(--field, var(--panel-2)); color: var(--text); font: inherit; }
.sp-pick button { background: transparent; cursor: pointer; } .sp-pick button:hover { background: var(--panel-2); }
.sp-pick p { flex-basis: 100%; }
.sp-seg button { border: 0; border-radius: 999px; padding: 6px 14px; background: transparent; color: var(--muted); font: inherit; font-weight: 600; cursor: pointer; }
.sp-seg button[aria-checked=true] { background: var(--panel); color: var(--text); box-shadow: 0 1px 2px rgba(0, 0, 0, .25); }
.sp-tiles { display: flex; flex-wrap: wrap; gap: 10px 34px; }
.sp-tile b { display: block; font-size: 28px; font-weight: 650; line-height: 1.2; }
.sp-tile small, .sp small { color: var(--muted); font-size: 12.5px; }
.sp-chart { position: relative; display: grid; grid-template-columns: 1fr auto; column-gap: 8px; }
.sp-plot { position: relative; height: 150px; display: flex; align-items: stretch; border-bottom: 1px solid var(--border-strong); }
.sp-line { position: absolute; left: 0; right: 0; border-top: 1px solid var(--border); pointer-events: none; }
.sp-ticks { position: relative; width: 46px; }
.sp-ticks small { position: absolute; left: 0; transform: translateY(-50%); font-size: 11.5px; }
.sp-bar { position: relative; flex: 1; min-width: 0; display: flex; flex-direction: column; justify-content: flex-end; align-items: center; gap: 2px; border: 0; padding: 0; background: none; outline: none; }
.sp-bar i { width: min(24px, 68%); min-height: 2px; }
.sp-bar i:first-child { border-radius: 4px 4px 0 0; }
.sp-bar:hover, .sp-bar:focus-visible { background: var(--panel-2); }
.sp-days { display: flex; grid-column: 1; padding-top: 4px; }
.sp-days small { flex: 1; min-width: 0; text-align: center; white-space: nowrap; font-size: 11.5px; overflow: visible; display: flex; justify-content: center; }
.sp-tip { position: absolute; bottom: calc(100% - 26px); z-index: 2; pointer-events: none; padding: 10px 14px; border-radius: 15px; background: var(--panel); box-shadow: 0 0 0 1px color-mix(in srgb, var(--text) 9%, transparent), var(--shadow); box-shadow: 0 6px 20px rgba(0, 0, 0, .25); white-space: nowrap; display: grid; gap: 3px; }
.sp-tip div { display: flex; align-items: center; gap: 8px; }
.sp-tip div::before { content: ""; width: 12px; height: 3px; border-radius: 2px; background: var(--sp); }
.sp-claude { --sp: light-dark(#f47230, #e76624); } .sp-chatgpt { --sp: light-dark(#257de0, #338ced); }
.sp-gemini { --sp: light-dark(#00b894, #00a888); } .sp-openrouter { --sp: light-dark(#6a4ce2, #9887ef); }
.sp-bar i, .sp-key { background: var(--sp); }
.sp-key { width: 10px; height: 10px; border-radius: 3px; flex: none; }
.sp-legend { display: flex; flex-wrap: wrap; gap: 4px 16px; }
.sp-legend span { display: inline-flex; align-items: center; gap: 6px; color: var(--muted); font-size: 12.5px; }
.sp h4 { margin: 4px 0 0; font-size: 13.5px; }
.sp-list { display: grid; gap: 6px; }
.sp-plan { border-radius: 18px; background: var(--card, var(--field, var(--panel-2))); overflow: hidden; }
.sp-head { width: 100%; display: flex; align-items: center; gap: 10px; padding: 10px 12px; border: 0; background: transparent; color: inherit; font: inherit; text-align: left; cursor: pointer; }
.sp-head:hover, .sp-head:focus-visible { background: var(--panel-2); outline: none; }
.sp-logo { display: inline-grid; flex: none; width: 20px; height: 20px; } .sp-logo svg { width: 20px; height: 20px; }
.sp-name { flex: 1; min-width: 0; } .sp-name b, .sp-name small { display: block; }
.sp-sum { text-align: right; } .sp-sum b, .sp-sum small { display: block; }
.sp-turn { flex: none; width: 14px; height: 14px; transition: transform .12s; } .sp-head[aria-expanded=true] .sp-turn { transform: rotate(90deg); }
.sp-more { padding: 0 12px 12px; display: grid; gap: 10px; }
.sp-scroll { overflow-x: auto; }
.sp table { width: 100%; border-collapse: collapse; font-size: 12.5px; font-variant-numeric: tabular-nums; }
.sp th { color: var(--muted); font-weight: 500; } .sp th, .sp td { padding: 5px 0 5px 12px; text-align: right; white-space: nowrap; border-bottom: 1px solid var(--border); }
.sp th:first-child, .sp td:first-child { text-align: left; padding-left: 0; } .sp tr:last-child td { border-bottom: 0; }
.sp-pay { display: flex; align-items: center; flex-wrap: wrap; gap: 6px 8px; color: var(--muted); font-size: 12.5px; }
.sp-pay input { width: 74px; padding: 6px 10px; border: 0; border-radius: 11px; background: var(--field, var(--panel-2)); color: var(--text); font: inherit; }
.sp-where { display: grid; grid-template-columns: minmax(80px, 34%) 1fr auto; align-items: center; gap: 10px; }
.sp-where span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.sp-track { height: 8px; } .sp-track i { display: block; height: 100%; min-width: 2px; border-radius: 0 4px 4px 0; background: var(--accent); }
.sp-note { margin: 0; color: var(--muted); font-size: 12.5px; line-height: 1.45; }`;

  const get = (key, other) => { try { return localStorage.getItem(key) || other; } catch (e) { return other; } };
  const keep = (key, value) => { try { localStorage.setItem(key, value); } catch (e) { /* no storage */ } };

  function el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(attrs || {})) {
      if (value === null || value === undefined || value === false) continue;
      if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
      else node.setAttribute(name, value === true ? "" : value);
    }
    node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
    return node;
  }

  const money = (usd) => (usd > 0 && usd < 0.01 ? "under $0.01"
    : `$${usd.toLocaleString("en-US", usd >= 1000 ? { maximumFractionDigits: 0 } : { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`);
  const count = (n) => {
    for (const [size, letter] of [[1e9, "B"], [1e6, "M"], [1e3, "k"]]) if (n >= size * 0.9995) return `${(n / size).toFixed(n / size < 9.95 ? 1 : 0).replace(/\.0$/, "")}${letter}`;
    return String(n);
  };
  const plural = (n, one) => `${n.toLocaleString("en-US")} ${n === 1 ? one : one.endsWith("y") ? `${one.slice(0, -1)}ies` : `${one}s`}`;
  /* claude-opus-5-6 → Claude Opus 5.6, openai/gpt-6.2-sol → GPT 6.2 Sol */
  const model = (id) => String(id || "Unknown model").split("/").pop().replace(/-20\d{6}$/, "").replace(/(\d)-(?=\d)/g, "$1.").replace(/-/g, " ")
    .replace(/\b[a-z]/g, (c) => c.toUpperCase()).replace(/\bGpt\b/, "GPT").replace(/\bGlm\b/, "GLM");
  /* A round number at or above the highest bar, for the lines behind the bars. */
  function top(value) {
    if (!(value > 0)) return 1;
    const step = 10 ** Math.floor(Math.log10(value));
    return [1, 2, 4, 5, 10].map((n) => n * step).find((n) => n >= value * 0.999);
  }
  const axis = (value, usd) => (usd ? (value >= 1000 ? `$${count(value)}` : `$${Number(value.toPrecision(2))}`) : count(value));

  const two = (n) => String(n).padStart(2, "0");
  const iso = (d) => `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
  const dayOf = (text) => { const [y, m, d] = text.split("-").map(Number); return new Date(y, m - 1, d); };
  const short = (d) => d.toLocaleDateString("en-US", { month: "short", day: "numeric" });

  const slot = (at, span) => (span === "day" ? new Date(at) : dayOf(at));
  const longName = (when, span, last) => (span === "weeks" ? `${short(when)} to ${short(new Date(Math.min(+dayOf(last), +new Date(when.getFullYear(), when.getMonth(), when.getDate() + 6))))}`
    : span === "day"
    ? `${when.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" })} to ${new Date(+when + 3600000).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" })}`
    : when.toLocaleDateString("en-US", { weekday: "long", month: "short", day: "numeric" }));
  function shortName(when, span, n, all) {
    if (span === "day") return when.getHours() % 6 === 0 ? when.toLocaleTimeString("en-US", { hour: "numeric" }) : "";
    if (span === "week") return when.toLocaleDateString("en-US", { weekday: "short" });
    if (span === "days" || span === "weeks") return (all - 1 - n) % Math.ceil(all / 6) === 0 ? short(when) : "";
    return (all - 1 - n) % 7 === 0 ? when.toLocaleDateString("en-US", { month: "short", day: "numeric" }) : "";
  }

  function chart(data, span, names, usd) {
    const of = (x) => (x ? (usd ? x.usd : x.tokens) : 0);
    const say = usd ? money : (n) => `${count(n)} tokens`;
    const sums = data.bars.map((bar) => Object.values(bar.by).reduce((sum, x) => sum + of(x), 0));
    const high = top(Math.max(0, ...sums));
    const used = ORDER.filter((a) => data.plans.some((p) => p.account === a));
    const box = el("div", { class: "sp-chart", role: "group", "aria-label": usd ? "What the tokens are worth over time" : "Tokens over time" });
    const plot = el("div", { class: "sp-plot" }), days = el("div", { class: "sp-days" }), ticks = el("div", { class: "sp-ticks" });
    let tip = null;
    const hide = () => { if (tip) tip.remove(); tip = null; };
    for (const part of [0.5, 1]) {
      const line = el("div", { class: "sp-line" }), words = el("small", {}, axis(high * part, usd));
      line.style.bottom = `${part * 92}%`;
      words.style.top = `${100 - part * 92}%`;
      plot.append(line);
      ticks.append(words);
    }
    data.bars.forEach((bar, n) => {
      const when = slot(bar.at, span), there = used.filter((a) => of(bar.by[a]) > 0);
      const show = () => {
        hide();
        tip = el("div", { class: "sp-tip" }, el("small", {}, longName(when, span, data.last)), el("b", {}, sums[n] ? say(sums[n]) : "Nothing"),
          there.length > 1 ? there.map((a) => el("div", { class: `sp-${a}` }, el("b", {}, say(of(bar.by[a]))), el("small", {}, names[a] || a))) : null);
        box.append(tip);
        const wide = plot.offsetWidth, at = column.offsetLeft + column.offsetWidth / 2;
        tip.style.left = `${Math.max(0, Math.min(wide - tip.offsetWidth, at - tip.offsetWidth / 2))}px`;
      };
      const column = el("button", { class: "sp-bar", type: "button", "aria-label": `${longName(when, span, data.last)}: ${sums[n] ? say(sums[n]) : "nothing"}`,
        onpointerenter: show, onpointerleave: hide, onfocus: show, onblur: hide },
      [...there].reverse().map((a) => { const part = el("i", { class: `sp-${a}` }); part.style.height = `${(of(bar.by[a]) / high) * 92}%`; return part; }));
      plot.append(column);
      days.append(el("small", {}, shortName(when, span, n, data.bars.length)));
    });
    box.append(plot, ticks, days);
    return [box, used.length > 1 ? el("div", { class: "sp-legend" }, used.map((a) => el("span", {}, el("i", { class: `sp-key sp-${a}` }), names[a] || a))) : null];
  }

  function panel({ load, pay = null }) {
    if (!document.getElementById("codoh-spending-css")) document.head.append(Object.assign(el("style", { id: "codoh-spending-css" }), { textContent: STYLE }));
    const node = el("div", { class: "sp" });
    let data = null, span = get(SPAN, "month"), timer = 0, asked = 0, stopped = false, drawn = "";
    if (!SPANS.some(([id]) => id === span)) span = "month";
    const daysAgo = (n) => { const d = new Date(); return new Date(d.getFullYear(), d.getMonth(), d.getDate() - n); };
    let days = get(DAYS, "").split("/");
    if (days.length !== 2 || days.some((d) => !/^\d{4}-\d\d-\d\d$/.test(d))) days = [iso(daysAgo(13)), iso(daysAgo(0))];
    const opened = () => get(OPEN, "").split(",").filter(Boolean);

    function planCard(plan, usd) {
      const a = plan.account, open = opened().includes(a), paid = a === "openrouter";
      const month = Number(data.pay[a] || 0);
      const line = paid ? "Your key, paid from your credit" : month ? `You pay ${money(month).replace(".00", "")} a month` : data.plans[a] || "Your plan";
      const times = span === "month" && !paid && month && usd ? plan.usd / month : 0;
      const logo = el("span", { class: "sp-logo", "aria-hidden": "true" });
      logo.innerHTML = window.Logos ? window.Logos.svg(window.Logos.of({ account: a })) : "";
      const turn = el("span", { class: "sp-turn", "aria-hidden": "true" });
      turn.innerHTML = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 6l6 6-6 6"/></svg>';
      const head = el("button", { class: "sp-head", type: "button", "aria-expanded": String(open), "data-plan": a, onclick: () => {
        keep(OPEN, (open ? opened().filter((x) => x !== a) : [...opened(), a]).join(","));
        draw(true);
        const same = node.querySelector(`.sp-head[data-plan="${a}"]`);
        if (same) same.focus();
      } }, turn, logo, el("span", { class: "sp-name" }, el("b", {}, data.names[a] || a), el("small", {}, line)),
      el("span", { class: "sp-sum" }, el("b", {}, usd ? money(plan.usd) : `${count(plan.tokens)} tokens`),
        el("small", {}, times >= 1.05 ? `${times.toFixed(times < 10 ? 1 : 0)}× what you pay` : `${usd ? `${count(plan.tokens)} tokens · ` : ""}${plural(plan.replies, "reply")}`)));
      if (!open) return el("div", { class: "sp-plan" }, head);
      const table = el("table", {}, el("thead", {}, el("tr", {}, ["Model", "In", "Cached", "Out", usd ? (paid ? "Paid" : "Worth") : null].filter(Boolean).map((t) => el("th", { scope: "col" }, t)))),
        el("tbody", {}, plan.models.map((m) => el("tr", {}, el("td", {}, model(m.model)), el("td", {}, count(m.input + m.written)), el("td", {}, count(m.cached)), el("td", {}, count(m.output)),
          usd ? el("td", { title: m.known ? null : "OpenRouter's list has no price for it" }, m.known ? money(m.usd) : "no price") : null))));
      const own = data.openrouter || {};
      const said = [["day", "today"], ["week", "this week"], ["month", "this month"]].filter(([k]) => own[k] != null).map(([k, words]) => `${money(own[k])} ${words}`);
      let price = null;
      if (pay && !paid) {
        const box = el("input", { type: "number", min: "0", step: "any", inputmode: "decimal", placeholder: "0", "aria-label": `What you pay a month for ${data.names[a]}`, onchange: async () => {
          const r = await pay(a, box.value);
          if (r && r.ok !== false) { data.pay[a] = Number(box.value) || 0; draw(true); }
        } });
        if (month) box.value = String(month);
        price = el("label", { class: "sp-pay" }, "You pay $", box, "a month for this plan");
      }
      return el("div", { class: "sp-plan" }, head, el("div", { class: "sp-more" }, el("div", { class: "sp-scroll" }, table), price,
        paid && said.length ? el("p", { class: "sp-note" }, `OpenRouter's own count for your key: ${said.join(", ")} (its days start at midnight UTC).`) : null));
    }

    /* The spans and the days picked stay in place; only the numbers under them are drawn again. */
    const seg = el("div", { class: "sp-seg", role: "radiogroup", "aria-label": "How far back" }, SPANS.map(([id, words]) => el("button", { type: "button", role: "radio", "data-span": id,
      onclick: () => { span = id; keep(SPAN, id); draw(true); if (id === "custom") ask(); } }, words)));
    const [from, to] = ["From", "To"].map((words, n) => el("input", { type: "date", "aria-label": `${words} this day`, onchange: picked, onblur: () => { if (!valid()) say(); }, "data-day": n }));
    const wrong = el("p", { class: "sp-note", role: "alert" });
    const whole = (back) => () => {  // this month so far, or the one before
      const now = new Date(), first = new Date(now.getFullYear(), now.getMonth() - back, 1);
      from.value = iso(first);
      to.value = iso(back ? new Date(now.getFullYear(), now.getMonth(), 0) : now);
      picked();
    };
    const pick = el("div", { class: "sp-pick" }, el("label", {}, "From", from), el("label", {}, "to", to),
      el("button", { type: "button", onclick: whole(0) }, "This month"), el("button", { type: "button", onclick: whole(1) }, "Last month"), wrong);
    const body = el("div", { class: "sp-body" });
    [from.value, to.value] = days;
    node.append(seg, pick, body);

    function valid() { return Boolean(from.value && to.value && from.value >= from.min && to.value <= to.max && from.value <= to.value); }
    function say() {
      wrong.textContent = valid() ? "" : !from.value || !to.value ? "Pick both days." : from.value > to.value ? "The first day is after the last one."
        : to.value > to.max ? "That day hasn't come yet." : "Codoh keeps the numbers for a year.";
      wrong.hidden = !wrong.textContent;
    }
    function picked() {  // (a year being typed is no day yet: said when you leave the box)
      if (valid()) {
        say();
        days = [from.value, to.value];
        keep(DAYS, days.join("/"));
        draw(true);
        ask();
      }
    }

    function draw(force = false) {
      const seen = JSON.stringify([data, span, days]);
      if (!force && (seen === drawn || body.contains(document.activeElement) && document.activeElement.tagName === "INPUT")) return;
      drawn = seen;
      for (const button of seg.children) button.setAttribute("aria-checked", String(button.dataset.span === span));
      pick.hidden = span !== "custom";
      for (const box of [from, to]) { box.min = iso(daysAgo(365)); box.max = iso(daysAgo(0)); }
      if (span === "custom") say();
      let now = data && data[span];
      if (span === "custom" && now && String(now.asked) !== String(days)) now = null;  // on its way
      const unit = span !== "custom" ? span : now ? { hour: "day", day: "days", week: "weeks" }[now.unit] : "";
      const children = [];
      if (data && !now) children.push(el("p", { class: "sp-note" }, "Adding up those days…"));
      else if (!data || (!data.ready && !now.plans.length)) children.push(el("p", { class: "sp-note" }, "Adding up your tokens. The first time takes a few seconds…"));
      else if (!now.plans.length) children.push(el("p", { class: "sp-note" }, `No AI was used in this time.${span === "custom" && data.since && days[1] < data.since ? ` The logs on this computer begin on ${short(dayOf(data.since))}.` : ""}`));
      else {
        const usd = data.priced;
        const plans = now.plans.filter((p) => p.account !== "openrouter"), paid = now.plans.find((p) => p.account === "openrouter");
        const add = (list, key) => list.reduce((sum, p) => sum + p[key], 0);
        const tile = (big, small) => el("div", { class: "sp-tile" }, el("b", {}, big), el("small", {}, small));
        children.push(el("div", { class: "sp-tiles" },
          usd && plans.length ? tile(money(add(plans, "usd")), "Your plans' tokens, at API prices") : null,
          usd && paid ? tile(money(paid.usd), "Paid on OpenRouter") : null,
          tile(count(add(now.plans, "tokens")), `Tokens in ${plural(add(now.plans, "replies"), "reply")}`)));
        children.push(...chart(now, unit, data.names, usd));
        children.push(el("h4", {}, "Plans"), el("div", { class: "sp-list" }, now.plans.map((p) => planCard(p, usd))));
        const size = (p) => (usd ? p.usd : p.tokens), most = Math.max(...now.projects.map(size)) || 1;
        const shown = now.projects.slice(0, 6), rest = now.projects.slice(6);
        if (rest.length) shown.push({ name: `${plural(rest.length, "other project")}`, usd: add(rest, "usd"), tokens: add(rest, "tokens") });
        children.push(el("h4", {}, "Projects"), el("div", { class: "sp-list" }, shown.map((p) => {
          const bar = el("i", {});
          bar.style.width = `${Math.min(100, (size(p) / most) * 100)}%`;
          return el("div", { class: "sp-where" }, el("span", { title: p.name || null }, p.name || "No project"), el("div", { class: "sp-track" }, bar), el("b", {}, usd ? money(p.usd) : `${count(p.tokens)} tokens`));
        })));
        const missing = ["claude", "chatgpt", "gemini", "openrouter"].filter((a) => data.connected.includes(a) && ["gemini", "openrouter"].includes(a) && !data.month.plans.some((p) => p.account === a));
        children.push(el("p", { class: "sp-note" }, [
          usd ? (plans.length ? "You don't pay this for a plan: its price is fixed. It's what the same tokens would cost with an API key, at today's prices on OpenRouter's list." : "") : "Codoh couldn't get the models' prices (no internet?), so it shows the tokens only.",
          "Claude and ChatGPT include what you do outside Codoh on this computer. Tasks in the cloud aren't counted.",
          span === "custom" && data.since && days[0] < data.since ? `The logs on this computer begin on ${dayOf(data.since).toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric" })}.` : "",
          missing.length ? `${missing.map((a) => data.names[a]).join(" and ")} ${missing.length > 1 ? "are" : "is"} counted from the first reply in Codoh on.` : "",
        ].filter(Boolean).join(" ")));
      }
      body.replaceChildren(...children.filter(Boolean));
    }

    async function ask() {
      clearTimeout(timer);
      const mine = ++asked;
      let got = null;
      try { got = await load(span === "custom" ? days : null); } catch (e) { /* asked again */ }
      if (stopped || mine !== asked) return;  // other days were picked meanwhile
      if (got && got.day) { data = got; draw(); }
      else if (!data) body.replaceChildren(el("p", { class: "sp-note" }, "Couldn't get the numbers. Codoh tries again."));
      timer = setTimeout(ask, !got || got.reading || !got.ready ? 1000 : 30000);
    }
    draw();
    ask();
    return { node, stop: () => { stopped = true; clearTimeout(timer); } };
  }

  /* Made-up numbers for the demo pages (?demo). */
  function demo(empty = false, start = "", end = "") {
    const MODELS = [["claude", "claude-opus-5-6", 1, 5e-6], ["claude", "claude-haiku-5-5", 0.2, 3e-7], ["chatgpt", "gpt-6.2-sol", 0.5, 2.4e-6], ["gemini", "gemini-4-neon-high", 0.25, 1.3e-6], ["openrouter", "qwen/qwen4-coder", 0.1, 6e-7]];
    const PLACES = [["weather-app", 0.55], ["portfolio", 0.3], ["notes-api", 0.15]];
    const span = (slots, size) => {
      const plans = {}, projects = PLACES.map(([name]) => ({ name, usd: 0, tokens: 0 }));
      const bars = slots.map((at, n) => {
        const by = {};
        for (const [account, id, share, price] of MODELS) {
          const wave = (Math.sin(n * 1.7 + share * 9) + 1) * (n % 7 === 5 ? 0.1 : 1);
          const tokens = empty || wave < 0.25 ? 0 : Math.round(size * share * wave), usd = tokens * price;
          if (!tokens) continue;
          const plan = plans[account] = plans[account] || { account, usd: 0, tokens: 0, replies: 0, models: {} };
          const one = plan.models[id] = plan.models[id] || { model: id, usd: 0, known: true, tokens: 0, replies: 0, input: 0, cached: 0, written: 0, output: 0 };
          const bar = by[account] = by[account] || { usd: 0, tokens: 0 };
          for (const x of [plan, one, bar]) { x.usd += usd; x.tokens += tokens; }
          const replies = Math.ceil(tokens / 90000);
          plan.replies += replies; one.replies += replies;
          one.input += Math.round(tokens * 0.04); one.cached += Math.round(tokens * 0.93); one.output += Math.round(tokens * 0.03);
          PLACES.forEach(([, part], i) => { projects[i].usd += usd * part; projects[i].tokens += tokens * part; });
        }
        return { at, by };
      });
      return { bars, plans: Object.values(plans).map((p) => ({ ...p, models: Object.values(p.models) })).sort((a, b) => b.usd - a.usd), projects: empty ? [] : projects };
    };
    const now = new Date();
    const days = (n) => Array.from({ length: n }, (_, i) => { return iso(new Date(now.getFullYear(), now.getMonth(), now.getDate() - (n - 1 - i))); });
    const hours = Array.from({ length: 24 }, (_, i) => new Date(now.getFullYear(), now.getMonth(), now.getDate(), now.getHours() - 23 + i).toISOString());
    let custom = null;
    if (start && end) {
      const first = dayOf(start), many = Math.round((dayOf(end) - first) / 864e5) + 1, unit = many === 1 ? "hour" : many <= 62 ? "day" : "week";
      const at = (n) => new Date(first.getFullYear(), first.getMonth(), first.getDate() + n);
      const slots = unit === "hour" ? Array.from({ length: 24 }, (_, i) => new Date(+first + i * 36e5).toISOString())
        : Array.from({ length: Math.ceil(many / (unit === "day" ? 1 : 7)) }, (_, i) => iso(at(i * (unit === "day" ? 1 : 7))));
      custom = { ...span(slots, unit === "hour" ? 4e5 : unit === "day" ? 4e6 : 2.6e7), asked: [start, end], unit, first: start, last: end };
    }
    return { ...(custom ? { custom } : {}), day: span(hours, 4e5), week: span(days(7), 4e6), month: span(days(30), 4e6), names: { claude: "Claude", chatgpt: "ChatGPT", gemini: "Gemini", openrouter: "OpenRouter" },
      plans: { claude: "Claude Pro", chatgpt: "Plus", gemini: "Google AI Pro", openrouter: "your key" }, connected: ["claude", "chatgpt", "gemini", "openrouter"], pay: { claude: 20 },
      reading: false, ready: true, priced: true, openrouter: { day: 0.04, week: 1.1, month: 5.2 } };
  }

  return { panel, money, count, model, top, demo };
})();
