/* The phone apps open from the copy of the page kept on the phone, at once, also when the computer
   is asleep or the connection is slow (each app's sw.js). When the computer has a newer page, it's
   fetched behind the one that's open, and comes in here by itself: right after opening, or when
   you come back to the app, never while you're in the middle of something. */
"use strict";

window.KeptPage = (() => {
  const TURNED = "page.turned", PLACE = "page.place";
  const AGAIN = 60000;  // at most one swap a minute, whatever happens
  let worker = null, fresh = false, touched = false;
  let busy = () => false, place = () => "";

  function turn() {
    if (!fresh || touched || document.hidden || busy()) return;
    try {
      if (Date.now() - Number(sessionStorage.getItem(TURNED) || 0) < AGAIN) return;
      sessionStorage.setItem(TURNED, String(Date.now()));
      sessionStorage.setItem(PLACE, place() || "");
    } catch (error) { return; }  // nothing can be kept here: the next opening has the new page
    location.reload();
  }

  /* `isBusy`: is something going on that a new page would end? `where`: what's open (a chat), to
     be there again in the new page. */
  async function start(isBusy, where = () => "") {
    if (!("serviceWorker" in navigator) || !window.isSecureContext) return;
    busy = isBusy;
    place = where;
    const older = Boolean(navigator.serviceWorker.controller);  // the first time, this page is the newest
    navigator.serviceWorker.addEventListener("controllerchange", () => { if (older) { fresh = true; turn(); } });
    for (const kind of ["pointerdown", "keydown"]) document.addEventListener(kind, () => { touched = true; }, { capture: true, passive: true });
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) return;
      touched = false;
      check();
      setTimeout(turn, 1500);  // a notification's tap says first what to open
    });
    try { worker = await navigator.serviceWorker.register("sw.js"); } catch (error) { return; }  // no copy here: the page comes from the computer
    if (older) check();
  }

  /* Has the computer a newer page? (3 KB. The browser asks by itself too, but only some time later.) */
  function check() { if (worker) worker.update().catch(() => {}); }

  /* What was open when the page was swapped (once). */
  function back() {
    try {
      const was = sessionStorage.getItem(PLACE) || "";
      sessionStorage.removeItem(PLACE);
      return was;
    } catch (error) { return ""; }
  }

  return { start, check, back };
})();
