/* Back on the phone (Android's button or gesture) closes what's open, the last opened first, and
   only leaves the app when nothing is: each open layer is one step in the page's history. An
   iPhone has no Back; there the edge's swipe is the app's own, so nothing changes. */
"use strict";

window.PhoneBack = (() => {
  let layers = null, open = [], own = false, soon = 0;

  const steps = () => (history.state && history.state.layers) || 0;

  /* What's open now, in the order it came. */
  function look() {
    const now = new Map(layers().map((layer) => [layer.node, layer]));
    open = open.filter((layer) => now.has(layer.node)).map((layer) => now.get(layer.node));
    for (const layer of now.values()) if (!open.includes(layer)) open.push(layer);
  }

  /* As many steps in the history as there are open layers. */
  function match() {
    soon = 0;
    if (own) return;  // our own step back is still on its way
    look();
    for (let n = steps() + 1; n <= open.length; n++) history.pushState({ layers: n }, "");
    if (open.length < steps()) {
      own = true;
      setTimeout(arrived, 400);
      history.go(open.length - steps());
    }
  }

  function arrived() {
    if (!own) return;
    own = false;
    changed();
  }

  function changed() {
    if (layers && !soon) soon = setTimeout(match, 0);
  }

  function back() {
    if (own) return arrived();
    look();
    for (let n = open.length - steps(); n > 0; n--) {
      const top = open.pop();
      if (!top.close) break;  // a call or an alarm: it isn't ended by Back
      top.close();
    }
    changed();
  }

  /* `what()`: the open layers, [{ node, close }], the lower ones first. Something shown or
     hidden is noticed here; for anything else the page says `changed()`. */
  function start(what) {
    if (!/android/i.test(navigator.userAgent)) return;
    layers = what;
    window.addEventListener("popstate", back);
    new MutationObserver(changed).observe(document.body, { subtree: true, attributes: true, attributeFilter: ["hidden"] });
    changed();
  }

  return { start, changed };
})();
