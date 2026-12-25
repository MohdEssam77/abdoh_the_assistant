/* need("palette.js"): a page script that's rarely used is loaded when it's first needed, once
   (ABDOH_EPIC_27.md). Gives a promise; one that failed to load is tried again next time. */
"use strict";

const need = (() => {
  const known = new Map();
  return (file) => {
    if (!known.has(file)) {
      known.set(file, new Promise((resolve, reject) => {
        const script = document.createElement("script");
        script.src = file;
        script.onload = () => resolve();
        script.onerror = () => { known.delete(file); script.remove(); reject(new Error(`Couldn't load ${file}`)); };
        document.head.append(script);
      }));
    }
    return known.get(file);
  };
})();
