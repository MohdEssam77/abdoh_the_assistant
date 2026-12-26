/* Choosing a time, the same in both windows: a click on any time field opens a panel with every
   hour and every five minutes to click, instead of the browser's own long lists. Typing in the
   field still works, and the panel follows it. Loaded once; the fields need nothing for it.
   "input" is sent for each choice, "change" once when the panel closes. */
"use strict";

(() => {
  const FIELD = 'input[type="time"]';
  const two = (n) => String(n).padStart(2, "0");
  const half = (pm) => new Intl.DateTimeFormat([], { hour: "numeric", hour12: true })
    .formatToParts(new Date(2026, 0, 1, pm ? 15 : 3)).find((p) => p.type === "dayPeriod").value;
  let open = null;  // { field, panel, was, show, place }

  const make = (tag, className, text = "") => Object.assign(document.createElement(tag), { className, textContent: text });

  /* Whether the fields show AM and PM. The browser decides that by its own language, which can
     differ from the page's, and doesn't say: with them a field is wider. */
  function withHalves() {
    const probe = Object.assign(make("input", "timepick-probe"), { type: "time", value: "00:00" });
    document.body.append(probe);
    const wide = probe.offsetWidth;
    probe.remove();
    return wide > 350;  // letters of 100px: "00:00" is 279 wide, "12:00 AM" 446, in Arabic 417
  }

  function button(className, text, label, run) {
    const node = make("button", className, text);
    node.type = "button";
    node.tabIndex = -1;  // the keyboard types in the field itself
    node.setAttribute("aria-label", label);
    node.addEventListener("click", run);
    return node;
  }

  function show(field) {
    if (open && open.field === field) return;
    close();
    const halves = withHalves();
    const now = () => (field.value ? field.value.split(":").map(Number) : null);
    const set = (h, m) => {
      field.value = `${two(h)}:${two(m)}`;
      field.dispatchEvent(new Event("input", { bubbles: true }));
      mark();
    };
    const panel = make("div", "timepick");
    panel.popover = "manual";  // above every dialog, cut off by none
    panel.setAttribute("role", "group");
    panel.setAttribute("aria-label", "Choose a time");
    // the field keeps the cursor
    panel.addEventListener("mousedown", (e) => e.preventDefault());

    const hours = make("div", "timepick-grid"), minutes = make("div", "timepick-grid");
    const pm = () => (now() || [0])[0] >= 12;
    const hourOf = (n) => (halves ? (n % 12) + (pm() ? 12 : 0) : n);
    const hourButtons = Array.from({ length: halves ? 12 : 24 }, (_, i) => {
      const n = halves ? i + 1 : i;
      return button("timepick-one", halves ? String(n) : two(n), `${n} o'clock`, () => set(hourOf(n), (now() || [0, 0])[1]));
    });
    const minuteButtons = Array.from({ length: 12 }, (_, i) =>
      button("timepick-one", two(i * 5), `${i * 5} minutes`, () => set((now() || [halves ? 0 : 8])[0], i * 5)));
    hours.append(...hourButtons);
    minutes.append(...minuteButtons);
    const step = (by) => () => {
      const [h, m] = now() || [0, 0];
      const all = (h * 60 + m + by + 1440) % 1440;
      set(Math.floor(all / 60), all % 60);
    };
    const halfButtons = halves ? [false, true].map((after) => button("timepick-half", half(after), half(after), () => {
      const [h, m] = now() || [0, 0];
      set((h % 12) + (after ? 12 : 0), m);
    })) : [];

    const head = (text, ...more) => {
      const line = make("div", "timepick-head");
      line.append(make("b", "", text), ...more);
      return line;
    };
    const which = make("span", "timepick-halves");
    which.append(...halfButtons);
    const exact = make("span", "timepick-steps");
    exact.append(button("timepick-step", "−1", "One minute earlier", step(-1)), button("timepick-step", "+1", "One minute later", step(1)));
    panel.append(head("Hour", ...(halves ? [which] : [])), hours, head("Minute", exact), minutes,
      button("timepick-done", "Done", "Done", () => { close(); field.blur(); }));

    const on = (node, yes) => { node.classList.toggle("on", yes); node.setAttribute("aria-pressed", String(yes)); };
    function mark() {
      const at = now();
      hourButtons.forEach((node, i) => on(node, !!at && at[0] === hourOf(halves ? i + 1 : i)));
      minuteButtons.forEach((node, i) => on(node, !!at && at[1] === i * 5));
      halfButtons.forEach((node, i) => on(node, !!at && (at[0] >= 12) === !!i));
    }
    function place() {
      const box = field.getBoundingClientRect();
      if (!field.isConnected || !box.width) return close();
      const { offsetWidth: wide, offsetHeight: tall } = panel;
      const under = box.bottom + 8;
      const top = under + tall <= innerHeight - 8 ? under : box.top - 8 - tall;
      panel.style.left = `${Math.max(8, Math.min(box.left, innerWidth - wide - 8))}px`;
      panel.style.top = `${Math.max(8, Math.min(top, innerHeight - tall - 8))}px`;
    }
    document.body.append(panel);
    panel.showPopover();
    open = { field, panel, was: field.value, mark, place };
    // the page can be redrawn under it
    open.watch = new MutationObserver(() => { if (!field.isConnected) close(); });
    open.watch.observe(document.body, { childList: true, subtree: true });
    mark();
    place();
  }

  function close() {
    if (!open) return;
    const { field, panel, was, watch } = open;
    open = null;
    watch.disconnect();
    panel.remove();
    if (field.isConnected && field.value !== was) field.dispatchEvent(new Event("change", { bubbles: true }));
  }

  const fieldOf = (e) => (e.target instanceof Element ? e.target.closest(FIELD) : null);
  addEventListener("click", (e) => {
    const field = fieldOf(e);
    if (!field || field.disabled || field.readOnly) return;
    e.preventDefault();  // the browser's own lists stay closed
    show(field);
  }, true);
  addEventListener("pointerdown", (e) => {
    if (open && fieldOf(e) !== open.field && !open.panel.contains(e.target)) close();
  }, true);
  addEventListener("focusout", (e) => { if (open && e.target === open.field) close(); }, true);
  addEventListener("input", (e) => { if (open && e.target === open.field) open.mark(); }, true);
  addEventListener("keydown", (e) => {
    const field = fieldOf(e);
    if (field && !field.disabled && !field.readOnly && (e.key === " " || e.key === "F4" || (e.altKey && e.key === "ArrowDown"))) {
      e.preventDefault();
      show(field);
    } else if (open && (e.key === "Escape" || e.key === "Enter")) {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); }  // not the dialog under it
      close();
    }
  }, true);
  addEventListener("scroll", () => { if (open) open.place(); }, true);
  addEventListener("resize", () => { if (open) open.place(); });
})();
