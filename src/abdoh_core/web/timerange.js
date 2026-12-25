/* A time range that's on or off: a switch and two times (quiet hours, in both apps and on the
   phone; ABDOH_EPIC_27.md, story 356). The switch keeps the times.
   TimeRange.control({ label, on, hours: "23:00-07:30", save, input: "input compact" }):
   `save({ on })` or `save({ hours })` gives true when it was saved, else it goes back. */
"use strict";

const TimeRange = (() => {
  const make = (tag, props, ...inside) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...inside);
    return node;
  };

  function control({ label, on, hours, save, input = "" }) {
    let kept = hours.split("-");
    const said = make("small", { className: "time-range-said" });
    said.setAttribute("role", "status");
    const time = (value, name) => {
      const field = make("input", { type: "time", value, className: input, required: true });
      field.setAttribute("aria-label", `${label}: ${name}`);
      return field;
    };
    const from = time(kept[0], "from"), to = time(kept[1], "to");
    const times = make("span", { className: "time-range-times" }, from, make("span", {}, "to"), to);
    const flip = make("input", { type: "checkbox", className: "switch", checked: !!on });
    flip.setAttribute("aria-label", label);
    const look = () => { times.classList.toggle("off", !flip.checked); from.disabled = to.disabled = !flip.checked; };
    const back = () => { [from.value, to.value] = kept; };
    flip.addEventListener("change", async () => {
      look();
      said.textContent = "";
      if (!(await save({ on: flip.checked }))) flip.checked = !flip.checked;
      look();
    });
    /* A time is saved when you're done with it, not while you type its digits. */
    async function changed() {
      const now = [from.value, to.value];
      if (!now[0] || !now[1] || String(now) === String(kept)) return;
      if (now[0] === now[1]) { said.textContent = "Pick two different times."; return; }
      said.textContent = "";
      if (await save({ hours: now.join("-") })) kept = now;
      else back();
    }
    for (const field of [from, to]) {
      field.addEventListener("blur", changed);
      field.addEventListener("keydown", (e) => { if (e.key === "Enter") changed(); });
    }
    look();
    return make("div", { className: "time-range" }, times, flip, said);
  }
  return { control };
})();
