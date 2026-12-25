/* Abdoh's voice, as a string across the page.

   The logo is an A whose crossbar is a sound wave. On Home that wave is a string that goes through
   the whole page: through the big A while nothing was said yet, and along the message box in a
   conversation. It's gold and quick while you talk, a small travelling wave while Abdoh thinks, and
   green and wide while Abdoh talks. Otherwise it's at rest, and so is the window: nothing is drawn
   until something happens (an endless animation would keep the graphics card busy all day).

   app.js says what's going on in <body data-voice>; the colours are the page's own (app.css). */
"use strict";

(() => {
  // How far it swings (of half its height), how fast it goes along, how long its waves are, how
  // much of the page swings (1: all), and in whose colours
  const LOOKS = {
    rest: { swing: 0.34, speed: 0, waves: 3.1, reach: 0.3, voice: "abdoh" },
    off: { swing: 0.05, speed: 0, waves: 3.1, reach: 0.3, voice: "nobody" },
    hearing: { swing: 0.8, speed: 5.4, waves: 4.6, reach: 0.36, voice: "you" },
    thinking: { swing: 0.3, speed: 3.4, waves: 9, reach: 0.12, voice: "abdoh" },
    speaking: { swing: 0.92, speed: 3.6, waves: 3.6, reach: 0.4, voice: "abdoh" },
  };
  const NUMBERS = ["swing", "speed", "waves", "reach"];
  const STRANDS = 6;
  const still = window.matchMedia("(prefers-reduced-motion: reduce)");

  /* "#rgb", "#rrggbb" or "rgb(...)" -> [r, g, b] */
  function rgb(colour) {
    const text = String(colour).trim();
    if (text.startsWith("#")) {
      const hex = text.length < 7 ? [...text.slice(1, 4)].map((c) => c + c).join("") : text.slice(1, 7);
      return [0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16));
    }
    return (text.match(/[\d.]+/g) || [0, 0, 0]).slice(0, 3).map(Number);
  }

  function colours(voice, canvas) {
    const css = getComputedStyle(canvas);  // the frame has other colours than the page
    const of = (name) => rgb(css.getPropertyValue(name));
    if (voice === "you") return [of("--voice"), of("--voice")];
    if (voice === "nobody") return [of("--faint"), of("--faint")];
    return [of("--accent"), of("--accent-2")];
  }

  const strings = [];

  class VoiceString {
    constructor(canvas) {
      this.canvas = canvas;
      this.quiet = Number(canvas.dataset.quiet || 1);  // how much of the swing it has at rest
      this.wide = Number(canvas.dataset.reach || 1);  // how much more of the page swings
      this.along = 0.6;
      this.last = 0;
      this.now = null;
      new ResizeObserver(() => this.draw()).observe(canvas);
    }

    wanted() {
      const name = this.canvas.dataset.voice || document.body.dataset.voice;
      const look = LOOKS[name] || LOOKS.rest;
      const quiet = look.speed ? 1 : this.quiet;
      return { ...look, reach: look.reach * this.wide, swing: look.swing * quiet, ink: colours(look.voice, this.canvas).flat() };
    }

    /* One step towards how it should look; false once it's there and nothing moves. */
    step(seconds) {
      const to = this.wanted();
      if (!this.now || still.matches) this.now = to;
      const pull = 1 - Math.exp(-seconds * 6.5);
      let moving = to.speed > 0;
      for (const key of NUMBERS) {
        const gap = to[key] - this.now[key];
        if (Math.abs(gap) > 0.004) moving = true;
        this.now[key] += gap * pull;
      }
      this.now.ink = this.now.ink.map((v, i) => {
        if (Math.abs(to.ink[i] - v) > 1) moving = true;
        return v + (to.ink[i] - v) * pull;
      });
      this.along += this.now.speed * seconds;
      return moving && !still.matches;
    }

    draw() {
      const { canvas } = this;
      const width = canvas.clientWidth, height = canvas.clientHeight;
      if (!width || !height) return;
      const dots = Math.min(2, window.devicePixelRatio || 1);
      if (canvas.width !== Math.round(width * dots) || canvas.height !== Math.round(height * dots)) {
        canvas.width = Math.round(width * dots);
        canvas.height = Math.round(height * dots);
      }
      if (!this.now) this.now = this.wanted();
      const { swing, waves, reach, ink } = this.now;
      const pen = canvas.getContext("2d");
      pen.setTransform(dots, 0, 0, dots, 0, 0);
      pen.clearRect(0, 0, width, height);
      pen.lineCap = "round";
      const middle = height / 2;
      const turns = waves * Math.PI * 2 * Math.max(0.55, Math.min(1.5, width / 900));
      for (let strand = STRANDS - 1; strand >= 0; strand -= 1) {
        const part = strand / (STRANDS - 1);  // 0: the string itself, 1: its faintest echo
        const from = ink.slice(0, 3), to = ink.slice(3);
        const at = (mix, alpha) => `rgba(${from.map((v, i) => Math.round(v + (to[i] - v) * mix)).join(",")},${alpha})`;
        const alpha = 0.95 * (1 - part) ** 1.5 + 0.1;
        const line = pen.createLinearGradient(0, 0, width, 0);
        line.addColorStop(0, at(0, 0));
        line.addColorStop(0.16, at(0, alpha * 0.55));
        line.addColorStop(0.42, at(0.1, alpha));
        line.addColorStop(0.66, at(0.95, alpha));
        line.addColorStop(0.88, at(1, alpha * 0.5));
        line.addColorStop(1, at(1, 0));
        pen.strokeStyle = line;
        pen.lineWidth = strand ? 1.1 : 2.4;
        pen.beginPath();
        for (let x = 0; x <= width + 4; x += 4) {
          const u = x / width - 0.5;
          const held = Math.exp(-((u / reach) ** 2));  // the ends of a string don't swing
          const wave = Math.sin(u * turns - this.along + part * 1.25) * 0.72
            + Math.sin(u * turns * 0.53 + this.along * 0.62 + part * 2.4) * 0.34;
          const y = middle + wave * held * swing * (middle - 3) * (1 - part * 0.34);
          if (x) pen.lineTo(x, y); else pen.moveTo(x, y);
        }
        pen.stroke();
      }
    }
  }

  let asked = 0, before = 0;
  function frame(time) {
    const seconds = Math.min(0.05, (time - before) / 1000 || 0.016);
    before = time;
    let moving = false;
    for (const string of strings) {
      if (!string.canvas.clientWidth) { string.now = null; continue; }  // not on the page now
      if (string.step(seconds)) moving = true;
      string.draw();
    }
    asked = moving && !document.hidden ? requestAnimationFrame(frame) : 0;
  }
  function go() {
    if (asked) return;
    before = performance.now();
    asked = requestAnimationFrame(frame);
  }

  function add(canvas) {
    strings.push(new VoiceString(canvas));
    new MutationObserver(go).observe(canvas, { attributes: true, attributeFilter: ["data-voice"] });
    go();
  }
  document.querySelectorAll("canvas.voice-string").forEach(add);
  window.VoiceStrings = { add };
  // what's going on, light or dark, and a page that comes back to the front
  new MutationObserver(go).observe(document.body, { attributes: true, attributeFilter: ["data-voice"] });
  new MutationObserver(go).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", go);
  document.addEventListener("visibilitychange", go);
})();
