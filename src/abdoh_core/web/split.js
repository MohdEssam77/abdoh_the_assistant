/* Draggable borders between panes (Codoh's chats list, its inspector, the terminal, the
   Changes list and its diff: ABDOH_EPIC_17.md, story 234). A border is dragged with the mouse
   (or a finger), moved 16 px at a time with the arrow keys, put back by a double-click, and
   may "snap" its pane closed when dragged far enough. The sizes are kept by the caller. */
"use strict";

const Split = (() => {
  const clamp = (value, min, max) => Math.max(min, Math.min(Math.max(min, max), value));

  /* The size after dragging `delta` px from `start`: a pane on the right of (or below) its
     border grows when the border moves left (up), so `grows` is -1 there. */
  function sized(start, delta, { min = 0, max = Infinity, grows = 1 } = {}) {
    return clamp(start + grows * delta, min, max);
  }

  /* opts: axis "x" | "y"; grows 1 | -1; get() the size now; set(px) while dragging; done(px) at
     the end (to keep it); min; max() (it can change with the window); reset() on double-click;
     snap {below, close()}: let go under `below` px and the pane closes. */
  function attach(handle, opts) {
    const axis = opts.axis || "x";
    const grows = opts.grows || 1;
    const max = () => (typeof opts.max === "function" ? opts.max() : opts.max ?? Infinity);
    handle.setAttribute("role", "separator");
    handle.setAttribute("tabindex", "0");
    handle.setAttribute("aria-orientation", axis === "x" ? "vertical" : "horizontal");
    if (opts.label) handle.setAttribute("aria-label", opts.label);
    if (!handle.title) handle.title = "Drag to resize · double-click to reset";
    let start = 0, from = 0, raw = 0, dragging = false;
    const pos = (e) => (axis === "x" ? e.clientX : e.clientY);
    handle.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      e.preventDefault();
      dragging = true;
      start = opts.get();
      raw = start;
      from = pos(e);
      handle.setPointerCapture(e.pointerId);
      handle.classList.add("dragging");
      document.documentElement.classList.add("cx-resizing", axis === "x" ? "cx-resizing-x" : "cx-resizing-y");
    });
    let frame = 0;
    handle.addEventListener("pointermove", (e) => {
      if (!dragging) return;
      raw = start + grows * (pos(e) - from);
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const closing = opts.snap && raw < opts.snap.below;
        handle.classList.toggle("snapping", !!closing);
        opts.set(closing ? Math.max(opts.min || 0, raw) : clamp(raw, opts.min || 0, max()));
      });
    });
    const end = (e) => {
      if (!dragging) return;
      dragging = false;
      cancelAnimationFrame(frame);
      try { handle.releasePointerCapture(e.pointerId); } catch (err) { /* already released */ }
      handle.classList.remove("dragging", "snapping");
      document.documentElement.classList.remove("cx-resizing", "cx-resizing-x", "cx-resizing-y");
      if (opts.snap && raw < opts.snap.below) { opts.set(start); opts.snap.close(); return; }
      const size = clamp(raw, opts.min || 0, max());
      opts.set(size);
      if (opts.done) opts.done(size);
    };
    handle.addEventListener("pointerup", end);
    handle.addEventListener("pointercancel", end);
    handle.addEventListener("dblclick", () => { if (opts.reset) opts.reset(); });
    handle.addEventListener("keydown", (e) => {
      const keys = axis === "x" ? { ArrowLeft: -16, ArrowRight: 16 } : { ArrowUp: -16, ArrowDown: 16 };
      if (!(e.key in keys)) return;
      e.preventDefault();
      const size = clamp(opts.get() + grows * keys[e.key], opts.min || 0, max());
      opts.set(size);
      if (opts.done) opts.done(size);
    });
    return handle;
  }

  return { attach, clamp, sized };
})();

if (typeof module !== "undefined") module.exports = Split;
