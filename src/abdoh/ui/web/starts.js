/* "Starts by itself" in the editors of commands and modes (ABDOH_EPIC_27.md, story 373): at a time,
   when an app opens, when a screen or headphones are connected or gone. Loaded with the first editor.
   The rules are in Python (abdoh/starts.py). */
"use strict";

const Starts = (() => {
  const DAYS = [["daily", "Every day"], ["weekdays", "Weekdays"], ["weekends", "Weekends"]];
  const HOW = [
    ["time", "At a time"], ["app", "An app opens"],
    ["screen", "A screen is connected"], ["screen-gone", "A screen is disconnected"],
    ["sound", "Headphones or a speaker connect"], ["sound-gone", "Headphones or a speaker disconnect"],
  ];
  const ICON = { time: "timer", app: "open_app", screen: "displays", sound: "audio_output" };
  let choices = null;  // your apps, screens and speakers: asked for when Add is first pressed

  const pick = (options, label) => el("select", { class: "input compact", "aria-label": label },
    options.map(([value, text]) => el("option", { value }, text)));

  /* The details of a new one: {node, value()}, value() is null while something is missing. */
  function details(how) {
    const [kind, gone] = how.split("-");
    if (kind === "time") {
      const at = el("input", { type: "time", class: "input compact", value: "08:00", "aria-label": "At" });
      const days = pick(DAYS, "On which days");
      return { node: [at, days], value: () => (at.value ? { kind, at: `${days.value} ${at.value}` } : null) };
    }
    if (kind === "app") {
      const list = el("datalist", { id: "starts-apps" }, choices.apps.map((name) => el("option", { value: name })));
      const app = el("input", { class: "input compact", list: "starts-apps", placeholder: "e.g. Spotify", "aria-label": "Which app" });
      return { node: [app, list], first: app, value: () => (app.value.trim() ? { kind, app: app.value.trim() } : null) };
    }
    const things = kind === "screen" ? [{ id: "", name: "" }, ...choices.screens] : choices.sounds;
    const which = pick(things.map((t, i) => [i, t.name || "Any screen"]), kind === "screen" ? "Which screen" : "Which headphones or speaker");
    const none = !things.length && el("span", { class: "muted" }, "Connect them first, then they're listed here.");
    return { node: none ? [none] : [which], value: () => {
      const thing = things[which.value];
      return thing ? { kind, id: thing.id, name: thing.name, ...(gone ? { gone: true } : {}) } : null;
    } };
  }

  /* `starts`: the ones it has, from Python; `blocked()`: why it can't start by itself, or "".
     {box, now(), keep(name)}: kept with Save, like the keys. */
  function field({ kind, starts, blocked = () => "" }) {
    let list = starts.map((s) => ({ ...s, when: { ...s.when } })), changed = false;
    const rows = el("div", { class: "starts-rows" }), adding = el("div", { class: "starts-add" });
    const said = el("small", { class: "keys-said bad", role: "status" });
    const box = el("div", { class: "starts" }, rows, adding, said);

    const row = (start) => {
      const on = el("input", { type: "checkbox", class: "switch", checked: start.on, "aria-label": `Starts ${start.text}` });
      on.addEventListener("change", () => { start.on = on.checked; changed = true; });
      const until = kind === "mode" && start.when.kind === "app" && el("label", { class: "starts-until" },
        el("input", { type: "checkbox", checked: !!start.when.until_closed, onchange: (e) => { start.when.until_closed = e.target.checked; changed = true; } }),
        "Switch it off again when the app closes");
      return el("div", { class: "starts-row" },
        el("span", { class: "starts-icon", html: svg(ICON[start.when.kind]) }),
        el("div", { class: "starts-text" }, el("span", {}, start.text.replace(", until it closes", "")), until || null),
        start.id ? el("button", { class: "btn small", type: "button", title: "Start it now, as it would by itself",
          onclick: async () => { const got = await call("start_try", start.id); if (got && !got.ok) toast(got.error, true); } }, "Try it") : null,
        on,
        el("button", { class: "icon-btn", type: "button", title: "Remove", "aria-label": `Remove: ${start.text}`, html: svg("x"),
          onclick: () => { list = list.filter((s) => s !== start); changed = true; draw(); } }));
    };

    function draw() {
      rows.replaceChildren(...list.map(row));
      adding.replaceChildren(el("button", { class: "btn small", type: "button", onclick: add }, el("span", { html: svg("plus") }), "Add"));
    }

    async function add() {
      const why = blocked();
      said.textContent = why;
      if (why) return;
      if (!choices) choices = await call("start_choices");
      if (!choices) return;
      const how = pick(HOW.filter(([value]) => kind !== "mode" || value !== "time"), "When");
      const more = el("span", { class: "starts-more" });
      let now;
      const show = () => { now = details(how.value); more.replaceChildren(...now.node); if (now.first) now.first.focus(); };
      how.addEventListener("change", show);
      const done = async () => {
        const when = now.value();
        if (!when) { if (now.first) now.first.focus(); return; }
        const got = await call("start_check", kind, when);
        if (!got) return;
        said.textContent = got.ok ? "" : got.error;
        if (!got.ok) return;
        if (!list.some((s) => s.text === got.start.text)) list.push(got.start);
        changed = true;
        draw();
      };
      adding.replaceChildren(how, more,
        el("button", { class: "btn small primary", type: "button", onclick: done }, "Add"),
        el("button", { class: "btn small", type: "button", onclick: () => { said.textContent = ""; draw(); } }, "Cancel"));
      adding.onkeydown = (e) => { if (e.key === "Enter" && e.target.matches("input")) { e.preventDefault(); done(); } };
      show();
    }

    draw();
    return {
      box,
      now: () => (changed ? list : null),
      keep: async (name) => {
        const why = list.some((s) => s.on) && blocked();
        if (why) { toast(`Saved, but it doesn't start by itself: ${why}`, true); return; }
        if (!changed) return;
        const got = await call("save_starts", kind, name, list.map(({ id, when, on }) => ({ id, when, on })));
        if (got && !got.ok) toast(got.error, true);
      },
    };
  }

  return { field };
})();
