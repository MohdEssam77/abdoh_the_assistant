/* The cards of your pages (ABDOH_EPIC_29.md) and a line of what's due on them, in the window and on
   the phone: what's on a card can be ticked there. PageCards(env) -> {card(c, hit), due(d), ago(at)}.
   env: {call(what, ...args) -> {ok, ...} or null, toast(text, bad), open(id, node), menu(card) -> lines,
   undo(text, run)}. */
"use strict";

function PageCards(env) {
  const B = PageBook, K = PageKit, { h } = K;

  /* One line of “Due on your pages”: tick it there and then. */
  function due(d) {
    const now = B.today();
    const day = d.day.slice(0, 10), can = d.kind === "list" || d.kind === "board";
    return h("li", { style: K.paint(d.colour) },
      can ? h("button", { class: "pp-tick", type: "button", role: "checkbox", "aria-checked": "false", "aria-label": `Done: ${d.text}`, html: K.icon("check"), onclick: (e) => tickDue(d, e.currentTarget) }) : h("span", { class: "mp-today-dot", "aria-hidden": "true" }),
      h("button", { class: "mp-today-text", type: "button", onclick: () => env.open(d.page) }, d.text, h("small", {}, `${d.icon || ""} ${d.title}`.trim())), h("span", { class: `pp-chip due${day < now ? " late" : day === now ? " today" : ""}` }, B.sayDay(d.day)));
  }
  async function tickDue(d, button) {
    button.classList.add("on");
    button.disabled = true;
    let op = { op: "item.set", block: d.block, item: d.item, set: { done: true } };
    if (d.kind === "board") {
      const got = await env.call("get", d.page), block = got && got.ok && B.blockOf(got.page, d.block);
      op = block ? { op: "item.move", block: d.block, item: d.item, column: B.lastColumn(block), before: null } : null;
    }
    const done = op && await env.call("change", d.page, [op]);
    if (done && done.ok) { env.undo("Done.", () => env.call("undo", d.page, done.step)); return; }  // the event draws it again
    button.classList.remove("on");
    button.disabled = false;
    if (done) env.toast(done.error, true);
  }

  const number = (n) => B.sayNumber(n);
  function card(c, hit) {
    const bits = [c.late ? [`${c.late} late`, "late"] : null, c.today ? [`${c.today} today`, "today"] : null, c.left || c.done ? [c.left ? `${c.left - (c.late || 0) - (c.today || 0) > 0 || !(c.late || c.today) ? `${c.left} to do` : ""}` : "All done", c.left ? "" : "good"] : null].filter((b) => b && b[0]);
    const node = h("article", { class: `mp-card${c.pinned ? " pinned" : ""}${c.private ? " private" : ""}`, "data-id": c.id, "data-size": c.size || "", style: K.paint(c.colour) },
      h("div", { class: "pv-cover", "data-cover": c.picture ? "photo" : c.cover || "glow" }),
      h("div", { class: "mp-top" }, h("span", { class: "mp-face" }, c.icon || [...c.title][0]), c.ring == null ? null : h("span", { class: "mp-ring", title: `${Math.round(c.ring * 100)}% done`, html: PageParts.ring(c.ring, 46) })),
      h("button", { class: "mp-open", type: "button", onclick: () => env.open(c.id, node) }, h("b", {}, c.title), c.pinned ? h("i", { class: "mp-pin", title: "Pinned", html: K.icon("pin") }) : null, c.private ? h("i", { class: "mp-pin", title: "Private", html: K.icon("lock") }) : null),
      bits.length ? h("p", { class: "mp-bits" }, bits.map(([text, cls]) => h("span", { class: cls }, text))) : null,
      hit ? h("p", { class: "mp-hit" }, hit) : c.private ? h("p", { class: "mp-hit" }, "Private: open it to see it.") : c.peek.length ? h("ul", { class: "mp-peek" }, c.peek.map((p) => peek(c, p))) : h("p", { class: "mp-hit" }, c.about || ""),
      h("footer", {}, (c.tags || []).slice(0, 3).map((t) => h("span", { class: "mp-chip" }, t)), h("span", { class: "spacer" }), h("span", { class: "mp-when" }, `${c.by === "abdoh" ? "Abdoh, " : c.by === "phone" ? "Phone, " : ""}${ago(c.updated)}`),
        h("button", { class: "pp-key", type: "button", "data-k": "menu", title: "Its menu", "aria-label": `The menu of ${c.title}`, html: K.icon("dots"), onclick: (e) => K.menu(e.currentTarget, env.menu(c), { label: c.title }) })));
    if (c.picture) K.picture(env.call, c.picture).then((src) => { node.querySelector(".pv-cover").style.backgroundImage = `url("${src}")`; }, () => {});
    node.addEventListener("click", (e) => { if (!e.target.closest("button, a, input")) env.open(c.id, node); });
    return node;
  }

  function peek(c, p) {
    const change = async (op, e) => {
      const button = e.currentTarget;
      button.disabled = true;
      const done = await env.call("change", c.id, [op]);
      button.disabled = false;
      if (done && !done.ok) env.toast(done.error, true);  // the event draws the card again
    };
    const key = `${p.block}/${p.item || ""}`, where = { block: p.block, item: p.item };
    if (p.kind === "list" && !p.plain) return h("li", { class: p.done ? "done" : "" }, h("button", { class: `pp-tick${p.done ? " on" : ""}`, type: "button", role: "checkbox", "data-k": key, "aria-checked": String(Boolean(p.done)), "aria-label": p.text || "To-do", html: K.icon("check"), onclick: (e) => change({ op: "item.set", ...where, set: { done: !p.done } }, e) }), h("span", {}, p.text || "…"),
      p.due && !p.done ? h("small", { class: p.due.slice(0, 10) < B.today() ? "late" : p.due.slice(0, 10) === B.today() ? "today" : "" }, B.sayDay(p.due)) : null);
    if (p.kind === "goals") return h("li", { class: "goal" }, h("span", {}, p.text || "…"), p.target == null ? null : h("small", {}, `${number(p.now)} / ${number(p.target)} ${p.unit || ""}`), p.target == null ? null : h("i", { class: "pp-bar" }, h("i", { style: `width:${(p.share || 0) * 100}%` })));
    if (p.kind === "habits") { const on = p.week[6]; return h("li", {}, h("button", { class: `pp-tick round${on ? " on" : ""}`, type: "button", role: "checkbox", "data-k": key, "aria-checked": String(on), "aria-label": `${p.text}, today`, html: K.icon("check"), onclick: (e) => change({ op: "mark", ...where, day: B.today(), on: !on }, e) }), h("span", {}, p.text || "…"), h("span", { class: "mp-week", "aria-hidden": "true" }, p.week.map((w) => h("i", { class: w ? "on" : "" })))); }
    if (p.kind === "numbers") return h("li", {}, h("span", {}, p.text || "…"), h("b", {}, `${number(p.value)} ${p.unit || ""}`.trim()));
    if (p.kind === "countdown") return h("li", {}, h("span", {}, p.text || "…"), h("b", {}, p.left === 0 ? "Today" : `${p.left} ${p.left === 1 ? "day" : "days"}`));
    if (p.rows != null) return h("li", { class: "plain" }, h("span", {}, p.text), h("small", {}, `${p.rows} ${p.rows === 1 ? "row" : "rows"}`));
    return h("li", { class: "plain" }, h("span", {}, p.text || "…"), p.due ? h("small", {}, B.sayDay(p.due)) : null);
  }
  function ago(at) {
    const minutes = (Date.now() - new Date(at)) / 60000;
    if (!(minutes >= 0)) return "just now";
    return minutes < 2 ? "just now" : minutes < 60 ? `${Math.round(minutes)} min ago` : minutes < 1440 && B.iso(new Date(at)) === B.today() ? `${String(at).slice(11, 16)}` : B.sayDay(at.slice(0, 10)).toLowerCase() === "yesterday" ? "yesterday" : B.sayDay(at.slice(0, 10));
  }

  return { card, due, ago };
}
